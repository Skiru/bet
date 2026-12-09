#!/usr/bin/env python3
"""The between-days refit, one deliberate step at a time.

A refit changes every number the next sheet is built from, and it is the one
operation in this pipeline that breaks comparability with yesterday on
purpose (docs/sofa/CONFIG.md sections 5-6). So it is never one command. Each
step below is its own subcommand, prints what it did, and refuses rather than
guesses:

  backup               config/*.json -> config/backup_<UTC date>/ with sha256s
                       (+ --db: data/sofa.db and its -wal/-shm to a given path)
  rebuild-cache-rows   optional, LONG: delete the run_date='cache-calibration'
                       rows and replay them with calibrate_from_cache.py; live
                       rows are fingerprinted per run_date and must not move
  fit                  fit_constants.py + fit_confidence.py into a scratch copy
                       of config/ (data/refit_<date>/config by default)
  compare              old vs new constants, baselines, reliability and
                       confidence curves, and a replay of CONFIDENCE + PDF on
                       settled days against the new files (scratch runs dir)
  install              --confirm: the fitted files into config/, operator keys
                       kept, tests/sofa run, automatic restore on failure
  restore              --confirm: config/ back from a backup directory
  all-prep             backup, [rebuild-cache-rows], fit, compare

Nothing here edits a constant by hand, and nothing writes config/ except
`install` and `restore`, both behind --confirm. The scratch directory may not
sit under runs/ (a scratch rebuild once overwrote the real coupon, 2026-09-23)
or under config/.

The 09-26 procedure this reproduces: back up DB and config, DELETE the cache
replay rows before re-running calibrate_from_cache (its upsert never removes a
row that has become unknown), diff the live rows per run_date afterwards, fit
to a scratch config dir first, run tests/sofa (TestShippedCurve guards the
installed curve).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import runpy
import shutil
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO), str(_REPO / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa import epochs, timeutil  # noqa: E402
from bet.sofa.atomic import write_atomic, write_bytes_atomic  # noqa: E402
from bet.sofa.confidence import (  # noqa: E402
    CONFIDENCE_ARTIFACT,
    printed_builders,
    printed_singles,
)
from bet.sofa.config import REPO_CONFIG_DIR, SofaConfig  # noqa: E402
from bet.sofa.fit_meta import OPERATOR_KEYS  # noqa: E402
from bet.sofa.market_mapper import is_derived  # noqa: E402

CACHE_RUN_DATE = "cache-calibration"

# What the two fits write. `install` copies these and nothing else.
FIT_OUTPUTS: tuple[str, ...] = (
    "sofa_engine_constants.json",
    "sofa_league_baselines.json",
    "sofa_market_reliability.json",
    "sofa_confidence_calibration.json",
)
CONFIDENCE_FILE = "sofa_confidence_calibration.json"
# Written by the staged fits of the 2026-10-08 packages, not by `fit`: `install`
# carries each only when its flag is given (and then refuses when it is
# missing or unreadable in the staged dir - never a silent drop).
# `per_market_k` has no file of its own: K_CENTRE.by_market lives in
# sofa_engine_constants.json (FIT_OUTPUTS), and the flag checks it is staged.
EXTRA_OUTPUTS: dict[str, str] = {
    "count_dispersion": "sofa_count_dispersion.json",
    "tennis_rating": "tennis_rating.json",
}

# Gitignored secrets: never copied into a backup or a scratch dir, where a
# `git add config/` would then pick them up.
SECRET_FILES = frozenset({"api_keys.json"})

# Files in a real day that something else appends to while we look
# (capture_closing.py's loop, the logs) - excluded from the md5 guard, which
# is about the products a replay could clobber.
VOLATILE_SUFFIXES = (".log", ".pid")
VOLATILE_NAMES = frozenset({"closing.jsonl"})

MANIFEST = "backup_manifest.json"
FIT_MANIFEST = "fit_manifest.json"
# Written by rebuild-cache-rows into the scratch dir, read by `fit` into the
# confidence curves' fitted_from.replay_rules (audit 2026-10-13 A6 / B5).
REPLAY_RULES = "replay_rules.json"
REPLAY_FLAG_KEYS: tuple[str, ...] = (
    "halves", "derived", "tennis_rating", "count_dispersion",
    "cards_correlation", "per_market_k", "tennis_scoped_table",
    "football_rating", "rated_scope", "venue_prior", "game_state",
    "rating_weight", "season_phase", "opponent_correction",
    "tennis_set_ratings", "cup_strength", "sample_cup_strength",
    "tennis_sample_scope", "goals_stretch", "count_stretch", "player_stretch",
    "tennis_aces_opponent", "tennis_serve_markets", "closeness_stretch",
    "player_coverage", "awarded_excluded", "referee", "player_share",
    "tennis_score_winner", "sample_conflict_cut", "form_table",
    "form_table_per_family", "cards_closeness_off",
    # statistics-first 2026-12-04 (REPLAY_FLAG_WARNED_SWITCHES)
    "football_sample_window", "tennis_games_decider",
    # statistics-first 2026-12-07 (REPLAY_FLAG_WARNED_SWITCHES)
    "player_centre_shrink",
)


class RefitError(RuntimeError):
    """A refusal. The message says what was refused and why."""


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------


def utc_today() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def utc_stamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def md5_of(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def config_files(config_dir: Path) -> list[Path]:
    """Every top-level config/*.json except the gitignored secrets."""
    return sorted(
        p
        for p in config_dir.glob("*.json")
        if p.is_file() and p.name not in SECRET_FILES
    )


def hashes(paths: Iterable[Path]) -> dict[str, str]:
    return {p.name: sha256_of(p) for p in paths}


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    loaded = json.loads(path.read_text(encoding="utf-8"))
    return loaded if isinstance(loaded, dict) else {}


def is_within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def say(message: str) -> None:
    print(message, flush=True)


def human_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def processes_holding(path: Path) -> list[str]:
    """`lsof` lines of other processes with the file open (best effort)."""
    try:
        out = subprocess.run(
            ["lsof", "-F", "pc", str(path)],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    found: list[str] = []
    pid = ""
    for line in out.splitlines():
        if line.startswith("p"):
            pid = line[1:]
        elif line.startswith("c") and pid and pid != str(os.getpid()):
            found.append(f"pid {pid} {line[1:]}")
    return found


@dataclass
class Paths:
    """Where every step reads and writes. Tests point all of it at tmp dirs."""

    config_dir: Path
    db_path: Path
    runs_dir: Path
    scratch: Path
    date: str
    repo: Path = _REPO
    python: str = sys.executable

    @property
    def scratch_config(self) -> Path:
        return self.scratch / "config"

    @property
    def backup_dir(self) -> Path:
        return self.config_dir / f"backup_{self.date}"


def check_scratch(paths: Paths) -> None:
    """The scratch dir may not overlap a real day or the live config."""
    scratch = paths.scratch.resolve()
    forbidden = [
        (paths.runs_dir, "the real runs dir"),
        (paths.repo / "runs", "runs/"),
        (paths.config_dir, "the live config dir"),
    ]
    for parent, label in forbidden:
        if is_within(scratch, parent) or is_within(parent, scratch):
            raise RefitError(
                f"scratch {scratch} overlaps {label} ({parent.resolve()}); "
                "use data/refit_<date>/ or another path outside runs/ and config/"
            )


def child_env(**overrides: str | None) -> dict[str, str]:
    """The environment for a child process: PYTHONPATH set, SOFA_CONFIG_DIR
    only where a step sets it on purpose."""
    env = dict(os.environ)
    env.pop("SOFA_CONFIG_DIR", None)
    env["PYTHONPATH"] = os.pathsep.join([str(_REPO / "src"), str(_REPO)])
    for key, value in overrides.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return env


Runner = Callable[[Sequence[str], dict[str, str], Path | None], tuple[int, list[str]]]


def run_logged(
    cmd: Sequence[str], env: dict[str, str], log_path: Path | None
) -> tuple[int, list[str]]:
    """Run, stream every line to stdout (and the log), return (rc, lines)."""
    say(f"$ {' '.join(cmd)}")
    lines: list[str] = []
    log = log_path.open("a", encoding="utf-8") if log_path else None
    try:
        proc = subprocess.Popen(
            list(cmd),
            cwd=str(_REPO),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.rstrip("\n")
            lines.append(line)
            say(f"  | {line}")
            if log:
                log.write(line + "\n")
        rc = proc.wait()
    finally:
        if log:
            log.close()
    return rc, lines


def summaries(lines: Iterable[str]) -> list[dict[str, Any]]:
    """Every SOFA_SUMMARY / bare-JSON stage summary a child printed."""
    out: list[dict[str, Any]] = []
    for line in lines:
        text = line.split("SOFA_SUMMARY:", 1)[1] if "SOFA_SUMMARY:" in line else line
        text = text.strip()
        if not text.startswith("{"):
            continue
        try:
            loaded = json.loads(text)
        except ValueError:
            continue
        if isinstance(loaded, dict) and "stage" in loaded:
            out.append(loaded)
    return out


# --------------------------------------------------------------------------
# 1. backup
# --------------------------------------------------------------------------


def db_files(db_path: Path) -> list[Path]:
    return [
        p
        for p in (db_path, Path(f"{db_path}-wal"), Path(f"{db_path}-shm"))
        if p.exists()
    ]


def checkpoint(db_path: Path) -> dict[str, Any]:
    """PRAGMA wal_checkpoint(TRUNCATE), attempted; never fatal."""
    try:
        conn = sqlite3.connect(str(db_path), timeout=5.0)
        try:
            row = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return {"attempted": True, "error": str(exc)}
    busy, log_frames, done = row or (None, None, None)
    return {
        "attempted": True,
        "busy": busy,
        "log_frames": log_frames,
        "checkpointed": done,
    }


def backup(paths: Paths, db_target: Path | None) -> dict[str, Any]:
    dest = paths.backup_dir
    if dest.exists():
        raise RefitError(f"{dest} exists - refusing to overwrite a backup")
    files = config_files(paths.config_dir)
    if not files:
        raise RefitError(f"no *.json in {paths.config_dir}")

    db_report: dict[str, Any] | None = None
    if db_target is not None:
        if not paths.db_path.exists():
            raise RefitError(f"DB {paths.db_path} does not exist")
        targets = [db_target, Path(f"{db_target}-wal"), Path(f"{db_target}-shm")]
        if any(t.exists() for t in targets):
            raise RefitError(f"{db_target} (or its -wal/-shm) exists - refusing")
        db_target.parent.mkdir(parents=True, exist_ok=True)
        size = sum(p.stat().st_size for p in db_files(paths.db_path))
        free = shutil.disk_usage(db_target.parent).free
        say(
            f"DB {paths.db_path}: {human_bytes(size)} (db+wal+shm); "
            f"free at {db_target.parent}: {human_bytes(free)}"
        )
        if free < 2 * size:
            raise RefitError(
                f"free {human_bytes(free)} < 2 x DB {human_bytes(size)} - refusing"
            )
        db_report = {
            "source": str(paths.db_path),
            "target": str(db_target),
            "size_bytes": size,
            "free_bytes_before": free,
        }

    dest.mkdir(parents=True)
    manifest: dict[str, Any] = {
        "created_at_utc": utc_stamp(),
        "source_dir": str(paths.config_dir.resolve()),
        "excluded": sorted(
            p.name for p in paths.config_dir.glob("*.json") if p.name in SECRET_FILES
        ),
        "files": {},
    }
    for src in files:
        target = dest / src.name
        shutil.copy2(src, target)
        digest = sha256_of(src)
        if sha256_of(target) != digest:
            raise RefitError(f"copy of {src.name} does not match its source")
        manifest["files"][src.name] = {"sha256": digest, "size": src.stat().st_size}
    say(
        f"backup: {len(files)} files -> {dest}"
        + (
            f" (not copied: {', '.join(manifest['excluded'])})"
            if manifest["excluded"]
            else ""
        )
    )

    exit_code = 0
    if db_target is not None and db_report is not None:
        holders = processes_holding(paths.db_path)
        if holders:
            say(
                "DB is open in other processes (a writer there can make the "
                "copy inconsistent): " + "; ".join(holders)
            )
        db_report["other_processes"] = holders
        db_report["checkpoint"] = checkpoint(paths.db_path)
        say(f"checkpoint: {db_report['checkpoint']}")
        before = {
            p.name: (p.stat().st_size, p.stat().st_mtime_ns)
            for p in db_files(paths.db_path)
        }
        started = time.monotonic()
        for src in db_files(paths.db_path):
            suffix = src.name[len(paths.db_path.name) :]
            shutil.copy2(src, Path(f"{db_target}{suffix}"))
        after = {
            p.name: (p.stat().st_size, p.stat().st_mtime_ns)
            for p in db_files(paths.db_path)
        }
        db_report["copy_seconds"] = round(time.monotonic() - started, 1)
        db_report["changed_during_copy"] = before != after
        if before != after:
            exit_code = 1
            say(
                "WARNING: the DB changed while it was being copied - the copy "
                "may be inconsistent; re-run with no writer, or treat it as "
                "best effort"
            )
        say(f"DB copied to {db_target} in {db_report['copy_seconds']} s")
        manifest["db"] = db_report

    write_atomic(dest / MANIFEST, json.dumps(manifest, indent=1) + "\n")
    say(f"manifest: {dest / MANIFEST}")
    return {"exit": exit_code, "backup_dir": str(dest), "manifest": manifest}


# --------------------------------------------------------------------------
# 2. rebuild-cache-rows
# --------------------------------------------------------------------------


def _joint_bases() -> frozenset[str]:
    """The football joint bases calibrate_from_cache can replay (read from it,
    so the two cannot drift)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "calibrate_from_cache", _REPO / "scripts" / "sofa" / "calibrate_from_cache.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("calibrate_from_cache", mod)
    spec.loader.exec_module(mod)
    return frozenset(mod.JOINT_BASES)


def ro_connect(db_path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30.0)


def run_date_counts(conn: sqlite3.Connection) -> dict[str, int]:
    return {
        str(run_date): int(n)
        for run_date, n in conn.execute(
            "SELECT run_date, COUNT(*) FROM sofa_settled_row GROUP BY run_date"
        )
    }


def live_fingerprint(conn: sqlite3.Connection) -> dict[str, tuple[int, int, int]]:
    """(count, sum(id), max(id)) per live run_date.

    A replaced row gets a new id, so sum(id) moves even when the count does
    not - INSERT OR REPLACE swapped 3,154 live rows on 2026-09-26 without
    changing the total.
    """
    return {
        str(run_date): (int(n), int(s or 0), int(m or 0))
        for run_date, n, s, m in conn.execute(
            "SELECT run_date, COUNT(*), SUM(id), MAX(id) FROM sofa_settled_row "
            "WHERE run_date != ? GROUP BY run_date",
            (CACHE_RUN_DATE,),
        )
    }


def count_diff(before: dict[str, int], after: dict[str, int]) -> list[str]:
    lines = [f"{'run_date':<20}{'before':>12}{'after':>12}{'delta':>12}"]
    for key in sorted(set(before) | set(after)):
        b, a = before.get(key, 0), after.get(key, 0)
        lines.append(f"{key:<20}{b:>12,}{a:>12,}{a - b:>+12,}")
    return lines


def delete_cache_rows(db_path: Path, chunk: int) -> int:
    """Delete the replay rows in chunks, committing each, so a writer elsewhere
    (a settle loop) waits seconds, not the whole delete."""
    deleted = 0
    conn = sqlite3.connect(str(db_path), timeout=120.0)
    try:
        while True:
            cur = conn.execute(
                "DELETE FROM sofa_settled_row WHERE id IN ("
                " SELECT id FROM sofa_settled_row WHERE run_date = ? LIMIT ?)",
                (CACHE_RUN_DATE, chunk),
            )
            conn.commit()
            if cur.rowcount <= 0:
                break
            deleted += cur.rowcount
            say(f"  deleted {deleted:,} cache rows")
    finally:
        conn.close()
    return deleted


def verify_db_backup(paths: Paths) -> None:
    """Today's backup manifest names a DB copy that exists and was not
    written to while it was copied; else RefitError."""
    manifest_path = paths.backup_dir / MANIFEST
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RefitError(
            f"no DB backup for {paths.date} ({manifest_path}: {exc}) - run "
            "`backup --db <path>` first, or pass --without-db-backup"
        ) from exc
    db = manifest.get("db") or {}
    target = Path(str(db.get("target") or ""))
    if not db or not target.is_file():
        raise RefitError(
            f"{manifest_path} records no DB copy that exists ({target}) - run "
            "`backup --db <path>`, or pass --without-db-backup"
        )
    if db.get("changed_during_copy"):
        raise RefitError(
            f"the DB backup {target} was written to while it was copied - take "
            "it again with no writer, or pass --without-db-backup"
        )


def rebuild_cache_rows(
    paths: Paths,
    *,
    dry_run: bool,
    confirm: bool,
    chunk: int = 500_000,
    calibrate_out: Path | None = None,
    runner: Runner = run_logged,
    require_db_backup: bool = True,
    allow_other_holders: bool = False,
    halves: bool = False,
    derived: str = "",
    tennis_rating: bool = True,
    count_dispersion: bool = False,
    cards_correlation: bool = False,
    per_market_k: bool = False,
    tennis_scoped_table: bool = False,
    football_rating: bool = False,
    rated_scope: bool = False,
    venue_prior: bool = False,
    game_state: bool = False,
    rating_weight: bool = False,
    season_phase: bool = False,
    opponent_correction: bool = False,
    tennis_set_ratings: bool = False,
    player_starts_only: bool = False,
    cup_strength: bool = False,
    sample_cup_strength: bool = False,
    tennis_sample_scope: bool = False,
    goals_stretch: bool = False,
    count_stretch: bool = False,
    player_stretch: bool = False,
    tennis_aces_opponent: bool = False,
    tennis_serve_markets: bool = False,
    closeness_stretch: bool = False,
    player_coverage: bool = False,
    awarded_excluded: bool = False,
    referee: bool = False,
    player_share: bool = False,
    tennis_score_winner: bool = False,
    sample_conflict_cut: bool = False,
    form_table: bool = False,
    form_table_per_family: bool = False,
    cards_closeness_off: bool = False,
    football_sample_window: bool = False,
    tennis_games_decider: bool = False,
    player_centre_shrink: bool = False,
) -> dict[str, Any]:
    needs_rating = [name for name, on in (
        ("--rated-scope", rated_scope), ("--venue-prior", venue_prior),
        ("--game-state", game_state), ("--goals-stretch", goals_stretch),
        ("--count-stretch", count_stretch), ("--player-stretch", player_stretch),
        ("--closeness-stretch", closeness_stretch),
        ("--cards-closeness-off", cards_closeness_off),
        ("--rating-weight", rating_weight),
        ("--season-phase", season_phase),
        ("--opponent-correction", opponent_correction),
        ("--cup-strength", cup_strength),
        ("--referee", referee),
        ("--player-share", player_share),
        ("--form-table", form_table),
        ("--form-table-per-family", form_table_per_family)) if on]
    if sample_cup_strength and not (opponent_correction and cup_strength):
        raise RefitError("--sample-cup-strength needs --opponent-correction "
                         "and --cup-strength")
    if cards_closeness_off and not closeness_stretch:
        raise RefitError("--cards-closeness-off needs --closeness-stretch")
    if needs_rating and not football_rating:
        # SHEET applies them only through the football rating's forecast
        raise RefitError(f"{', '.join(needs_rating)} need --football-rating")
    if tennis_set_ratings and not tennis_rating:
        raise RefitError("--tennis-set-ratings rides on the tennis rating "
                         "(drop --no-tennis-rating)")
    if tennis_games_decider and not tennis_rating:
        raise RefitError("--tennis-games-decider reads the tennis rating's "
                         "history (drop --no-tennis-rating)")
    if football_sample_window and not (
            paths.config_dir / "sofa_football_sample_window.json").exists():
        raise RefitError(
            f"{paths.config_dir / 'sofa_football_sample_window.json'} is "
            "absent: --football-sample-window cannot be replayed")
    if game_state and not (paths.config_dir / "sofa_game_state.json").exists():
        raise RefitError(
            f"{paths.config_dir / 'sofa_game_state.json'} is absent: "
            "--game-state cannot be replayed (fit_game_state.py first)")
    for on, flag, name, by in (
            (rating_weight, "--rating-weight", "sofa_rating_weight.json",
             "fit_rating_weight.py"),
            (season_phase, "--season-phase", "sofa_season_phase.json",
             "fit_season_phase.py"),
            (goals_stretch, "--goals-stretch", "sofa_goals_stretch.json",
             "fit_goals_stretch.py"),
            (count_stretch, "--count-stretch", "sofa_count_stretch.json",
             "fit_count_stretch.py"),
            (player_stretch, "--player-stretch", "sofa_player_stretch.json",
             "fit_player_stretch.py"),
            (closeness_stretch, "--closeness-stretch",
             "sofa_closeness_stretch.json", "fit_closeness_stretch.py"),
            (cup_strength, "--cup-strength", "sofa_cup_strength.json",
             "the operator's cup list"),
            (referee, "--referee", "sofa_referee_effect.json",
             "measure_referee_effect.py --write-config"),
            (player_share, "--player-share", "sofa_player_share.json",
             "measure_player_share.py")):
        if on and not (paths.config_dir / name).exists():
            raise RefitError(f"{paths.config_dir / name} is absent: {flag} "
                             f"cannot be replayed ({by} first)")
    if count_dispersion != per_market_k:
        # fitted jointly (epochs.require_k_with_dispersion): one without the
        # other would replay a model nobody measured
        raise RefitError(
            "--count-dispersion and --per-market-k go together (they were "
            "fitted jointly); give both or neither")
    if not paths.db_path.exists():
        raise RefitError(f"DB {paths.db_path} does not exist")
    # Pre-flight, BEFORE anything is deleted (review 2026-10-07): the child
    # would exit on these after the 59M-row delete.
    if tennis_rating and not (paths.config_dir / "tennis_rating.json").exists():
        raise RefitError(
            f"{paths.config_dir / 'tennis_rating.json'} is absent: the tennis "
            "rating cannot be replayed (--no-tennis-rating to skip it)")
    bad = sorted(set(filter(None, (b.strip() for b in derived.split(",")))) -
                 set(_joint_bases()))
    if bad:
        raise RefitError(f"--derived: {bad} not in {sorted(_joint_bases())}")
    reliability = (paths.config_dir / "sofa_market_reliability.json").resolve()
    if calibrate_out is not None and (
        calibrate_out.resolve() == reliability
        or is_within(calibrate_out, paths.config_dir)
    ):
        # CONFIG.md hygiene rule 1: one file, one writer.
        raise RefitError(
            "calibrate_from_cache --out may never point into config/ "
            "(sofa_market_reliability.json belongs to fit_constants.py alone)"
        )

    started = time.monotonic()
    conn = ro_connect(paths.db_path)
    try:
        before = run_date_counts(conn)
        fingerprint_before = live_fingerprint(conn)
    finally:
        conn.close()
    count_seconds = round(time.monotonic() - started, 1)
    cache_rows = before.get(CACHE_RUN_DATE, 0)
    live_rows = sum(n for k, n in before.items() if k != CACHE_RUN_DATE)
    say(
        f"sofa_settled_row: {cache_rows:,} {CACHE_RUN_DATE} rows, "
        f"{live_rows:,} live rows over "
        f"{len([k for k in before if k != CACHE_RUN_DATE])} run_dates "
        f"(counted in {count_seconds} s)"
    )
    for key in sorted(before):
        say(f"  {key:<20}{before[key]:>12,}")
    holders = processes_holding(paths.db_path)
    if holders:
        say("DB is open in: " + "; ".join(holders))
    report: dict[str, Any] = {
        "before": before,
        "cache_rows": cache_rows,
        "live_rows": live_rows,
        "count_seconds": count_seconds,
        "other_processes": holders,
    }
    if dry_run:
        say("dry run: nothing deleted, calibrate_from_cache not run")
        report["exit"] = 0
        return report
    if not confirm:
        raise RefitError(
            "rebuild-cache-rows deletes and rewrites "
            f"{cache_rows:,} rows of {paths.db_path}; pass --confirm "
            "(and take `backup --db` first)"
        )
    # Review 2026-10-03: the delete is not undoable without a DB copy, and a
    # writer on the DB (a backfill chunk, a morning settle, SAMPLES) either
    # fails on the ~50M-row insert's lock or makes this step fail after the
    # delete. Both are refused unless asked for by name.
    if require_db_backup:
        verify_db_backup(paths)
    if holders and not allow_other_holders:
        raise RefitError(
            "the DB is open in other processes - wait for them to finish, or "
            "pass --allow-other-holders: " + "; ".join(holders)
        )

    t0 = time.monotonic()
    deleted = delete_cache_rows(paths.db_path, chunk)
    report["deleted"] = deleted
    report["delete_seconds"] = round(time.monotonic() - t0, 1)
    conn = ro_connect(paths.db_path)
    try:
        mid = run_date_counts(conn)
        fingerprint_mid = live_fingerprint(conn)
    finally:
        conn.close()
    if fingerprint_mid != fingerprint_before or mid.get(CACHE_RUN_DATE, 0) != 0:
        for line in count_diff(before, mid):
            say(line)
        raise RefitError(
            "live rows changed during the delete (or cache rows remain) - "
            "calibrate_from_cache NOT run; compare with the DB backup"
        )
    say(
        f"deleted {deleted:,} cache rows in {report['delete_seconds']} s; "
        "live rows unchanged"
    )

    cmd = [
        paths.python,
        str(paths.repo / "scripts/sofa/calibrate_from_cache.py"),
        "--db-path",
        str(paths.db_path),
        # The printed player ladder is read from the real days, never from
        # whatever SOFA_RUNS_DIR the shell carries (review 2026-10-03).
        "--runs-dir",
        str(paths.runs_dir),
    ]
    if calibrate_out is not None:
        cmd += ["--out", str(calibrate_out)]
    if halves:
        # The football per-half markets (calibrate_from_cache --halves):
        # opt-in, see its help for what they change at the fit.
        cmd += ["--halves", "include"]
    report["halves"] = halves
    if player_starts_only:
        # epochs.PLAYER_STARTS_ONLY: a footballer's sample is his starts and
        # only starters' outcomes are rows (Superbet voids a non-starter;
        # calibrate_from_cache --player-starts-only)
        cmd += ["--player-starts-only"]
    report["player_starts_only"] = player_starts_only
    if derived:
        # Football joints (calibrate_from_cache --derived goals,corners,...):
        # opt-in, ~120 rows a match and base.
        cmd += ["--derived", derived]
    if not tennis_rating:
        # The replay as it was before the rating prices (2026-10-07).
        cmd += ["--tennis-rating", "skip"]
    if count_dispersion:
        # The football counts priced with the history's dispersion
        # (epochs.COUNT_DISPERSION; config/sofa_count_dispersion.json of the
        # refit's config dir - the replay reads it through SOFA_CONFIG_DIR).
        cmd += ["--count-dispersion"]
    if cards_correlation:
        # epochs.CARDS_CORRELATION: the cards joints' sides correlated
        cmd += ["--cards-correlation"]
    if per_market_k:
        # epochs.PER_MARKET_K: football centres with K_CENTRE.by_market of the
        # refit's engine constants (read through SOFA_CONFIG_DIR)
        cmd += ["--per-market-k"]
    if tennis_scoped_table:
        # epochs.TENNIS_SCOPED_TABLE: the table cut by tier x gender and the
        # V5 start of the refit's config dir tennis_rating.json
        cmd += ["--tennis-scoped-table"]
    # Audit 2026-10-13 A6 / B1 / B2 / B5 / B14 / C1 / B15: the live centre
    # terms, the opponent correction of the football samples and the
    # tennis set markets (all off = the replay as before)
    new_flags = {
        "football_rating": football_rating,
        "rated_scope": rated_scope,
        "venue_prior": venue_prior,
        "game_state": game_state,
        "rating_weight": rating_weight,
        "season_phase": season_phase,
        "opponent_correction": opponent_correction,
        "tennis_set_ratings": tennis_set_ratings,
        # epochs.FOOTBALL_CUP_STRENGTH (bet.sofa.cup_strength)
        "cup_strength": cup_strength,
        "sample_cup_strength": sample_cup_strength,
        # SAMPLES' tennis format / surface scoping (2026-10-16)
        "tennis_sample_scope": tennis_sample_scope,
        # epochs.FOOTBALL_GOALS_STRETCH (bet.sofa.goals_stretch)
        "goals_stretch": goals_stretch,
        # epochs.FOOTBALL_COUNT_STRETCH (bet.sofa.count_stretch)
        "count_stretch": count_stretch,
        # epochs.FOOTBALL_PLAYER_STRETCH (bet.sofa.player_stretch)
        "player_stretch": player_stretch,
        # epochs.TENNIS_ACES_OPPONENT (bet.sofa.tennis_aces_opponent) and the
        # tennis serve markets replayed (2026-10-17)
        "tennis_aces_opponent": tennis_aces_opponent,
        "tennis_serve_markets": tennis_serve_markets,
        # epochs.FOOTBALL_CLOSENESS_STRETCH (bet.sofa.closeness_stretch)
        "closeness_stretch": closeness_stretch,
        # epochs.FOOTBALL_PLAYER_COVERAGE (calibrate_from_cache
        # --player-coverage: a thin player sampled over the wide window)
        "player_coverage": player_coverage,
        # epochs.AWARDED_EXCLUDED (calibrate_from_cache --awarded-excluded:
        # results awarded at the table out of the team replay, the rating
        # history and the player histories)
        "awarded_excluded": awarded_excluded,
        # epochs.FOOTBALL_REFEREE (calibrate_from_cache --referee: cards /
        # fouls centres x the match referee's as-of term)
        "referee": referee,
        # epochs.FOOTBALL_PLAYER_SHARE (calibrate_from_cache --player-share)
        "player_share": player_share,
        # epochs.TENNIS_RATING_SCORE_WINNER, audit 2026-10-23 P14
        # (calibrate_from_cache --tennis-score-winner)
        "tennis_score_winner": tennis_score_winner,
        # epochs.SAMPLE_CONFLICT_CUT, audit 2026-10-23 P1
        # (calibrate_from_cache --sample-conflict-cut)
        "sample_conflict_cut": sample_conflict_cut,
        # epochs.FOOTBALL_FORM_TABLE, item 5 of the refit 2026-11-05
        # (calibrate_from_cache --form-table)
        "form_table": form_table,
        # ... as SHEET prices it from 2026-11-07: per family (two books)
        "form_table_per_family": form_table_per_family,
        # epochs.CARDS_CLOSENESS_OFF (calibrate_from_cache
        # --cards-closeness-off: the cards markets out of the closeness term)
        "cards_closeness_off": cards_closeness_off,
        # epochs.FOOTBALL_SAMPLE_WINDOW (calibrate_from_cache
        # --football-sample-window: a listed family's centre from its window)
        "football_sample_window": football_sample_window,
        # epochs.TENNIS_GAMES_DECIDER_FORMAT (calibrate_from_cache
        # --tennis-games-decider: the deciding set in the target's format)
        "tennis_games_decider": tennis_games_decider,
        # epochs.PLAYER_CENTRE_SHRINK (calibrate_from_cache
        # --player-centre-shrink: a listed player market's centre shrunk
        # toward the market's pool)
        "player_centre_shrink": player_centre_shrink,
    }
    for name, on in new_flags.items():
        if on:
            cmd += ["--" + name.replace("_", "-")]
    report.update(new_flags)
    report["tennis_scoped_table"] = tennis_scoped_table
    report["derived"] = derived
    report["tennis_rating"] = tennis_rating
    report["count_dispersion"] = count_dispersion
    report["cards_correlation"] = cards_correlation
    report["per_market_k"] = per_market_k
    t1 = time.monotonic()
    # The replay prices with the constants and baselines it is about to be
    # fitted against: the live ones.
    rc, lines = runner(cmd, child_env(SOFA_CONFIG_DIR=str(paths.config_dir)), None)
    report["calibrate_seconds"] = round(time.monotonic() - t1, 1)
    report["calibrate_rc"] = rc
    report["calibrate_summary"] = summaries(lines)

    conn = ro_connect(paths.db_path)
    try:
        after = run_date_counts(conn)
        fingerprint_after = live_fingerprint(conn)
    finally:
        conn.close()
    report["after"] = after
    say("per run_date, before -> after:")
    for line in count_diff(before, after):
        say(line)
    if fingerprint_after != fingerprint_before:
        changed = sorted(
            k
            for k in set(fingerprint_before) | set(fingerprint_after)
            if fingerprint_before.get(k) != fingerprint_after.get(k)
        )
        raise RefitError(
            f"LIVE ROWS CHANGED on {changed} - stop, compare with the DB backup"
        )
    if rc != 0:
        players = [
            (s.get("metrics") or {}).get("player_replay")
            for s in report["calibrate_summary"]
            if s.get("stage") == "CALIBRATE_FROM_CACHE"
        ]
        raise RefitError(
            f"calibrate_from_cache exited {rc} (player_replay: {players}); "
            "the cache rows were deleted and the replay is not complete - "
            "re-run this step or restore the DB"
        )
    checkpoint_result = checkpoint(paths.db_path)
    report["checkpoint_after"] = checkpoint_result
    say(f"live rows unchanged; checkpoint after: {checkpoint_result}")
    # What the rows were replayed under, for `fit` to stamp into fitted_from:
    # a curve fitted on these rows describes these rules and no other.
    rules = write_replay_rules(paths, report)
    say(f"replay rules: {paths.scratch / REPLAY_RULES} {json.dumps(rules)}")
    report["exit"] = 0
    return report


def write_replay_rules(paths: Paths, report: Mapping[str, Any]) -> dict[str, Any]:
    """REPLAY_RULES in the scratch dir: the flags the cache rows of
    ``paths.db_path`` were replayed with (and the replay's own account of
    them, its summary's ``replay_rules``)."""
    replayed = [
        (s.get("metrics") or {}).get("replay_rules")
        for s in report.get("calibrate_summary") or []
        if s.get("stage") == "CALIBRATE_FROM_CACHE"
    ]
    rules = {
        "written_at_utc": utc_stamp(),
        "db_path": str(paths.db_path),
        "flags": {k: report.get(k) for k in REPLAY_FLAG_KEYS},
        "calibrate_from_cache": replayed[-1] if replayed else None,
    }
    paths.scratch.mkdir(parents=True, exist_ok=True)
    write_atomic(paths.scratch / REPLAY_RULES, json.dumps(rules, indent=1) + "\n")
    return rules


def stamp_replay_rules(path: Path, rules: Mapping[str, Any]) -> None:
    """Record the replay rules in a fitted curve file's fitted_from (the
    rows it was fitted on describe them and no other estimator)."""
    if not path.exists():
        return
    doc = json.loads(path.read_text())
    if not isinstance(doc, dict):
        return
    fitted = doc.get("fitted_from")
    fitted = dict(fitted) if isinstance(fitted, dict) else {}
    fitted["replay_rules"] = {"flags": rules.get("flags"),
                              "written_at_utc": rules.get("written_at_utc")}
    doc["fitted_from"] = fitted
    write_atomic(path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def read_replay_rules(paths: Paths) -> dict[str, Any] | None:
    """REPLAY_RULES of the scratch dir when it describes this DB's rows."""
    try:
        rules = json.loads((paths.scratch / REPLAY_RULES).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(rules, dict) or rules.get("db_path") != str(paths.db_path):
        return None
    return rules


# --------------------------------------------------------------------------
# 3. fit
# --------------------------------------------------------------------------


def fit(paths: Paths, *, force: bool, runner: Runner = run_logged) -> dict[str, Any]:
    check_scratch(paths)
    if not paths.db_path.exists():
        raise RefitError(f"DB {paths.db_path} does not exist")
    target = paths.scratch_config
    if target.exists():
        if not force:
            raise RefitError(f"{target} exists - pass --force to refit into it")
        shutil.rmtree(target)
    target.mkdir(parents=True)
    base = config_files(paths.config_dir)
    for src in base:
        shutil.copy2(src, target / src.name)
    live_before = hashes(config_files(paths.config_dir))
    log = paths.scratch / "fit.log"
    env = child_env(SOFA_CONFIG_DIR=str(target))
    steps: list[dict[str, Any]] = []
    plan = [
        (
            "fit_constants",
            [
                paths.python,
                str(paths.repo / "scripts/sofa/fit_constants.py"),
                "--db-path",
                str(paths.db_path),
                "--config-dir",
                str(target),
            ],
            (0, 1),
        ),  # 1 = PARTIAL: K_PRICE NOT_FITTED is the expected shape
        (
            "fit_confidence",
            [
                paths.python,
                str(paths.repo / "scripts/sofa/fit_confidence.py"),
                "--db-path",
                str(paths.db_path),
                "--out",
                str(target / CONFIDENCE_FILE),
            ],
            (0,),
        ),
    ]
    failed: str | None = None
    for name, cmd, ok in plan:
        t0 = time.monotonic()
        rc, lines = runner(cmd, env, log)
        steps.append(
            {
                "step": name,
                "rc": rc,
                "seconds": round(time.monotonic() - t0, 1),
                "summary": summaries(lines),
            }
        )
        say(f"{name}: exit {rc} in {steps[-1]['seconds']} s")
        if rc not in ok:
            failed = name
            break
    replay_rules = read_replay_rules(paths)
    if failed is None and replay_rules is not None:
        stamp_replay_rules(target / CONFIDENCE_FILE, replay_rules)
        say(f"fitted_from.replay_rules stamped from {paths.scratch / REPLAY_RULES}")
    live_after = hashes(config_files(paths.config_dir))
    if live_after != live_before:
        moved = sorted(
            k
            for k in set(live_before) | set(live_after)
            if live_before.get(k) != live_after.get(k)
        )
        raise RefitError(f"LIVE CONFIG CHANGED during the fit: {moved}")
    manifest = {
        "fitted_at_utc": utc_stamp(),
        "db_path": str(paths.db_path),
        "base_config_dir": str(paths.config_dir.resolve()),
        "base_sha256": {p.name: live_before[p.name] for p in base},
        "outputs_sha256": {
            name: sha256_of(target / name)
            for name in FIT_OUTPUTS
            if (target / name).exists()
        },
        "steps": steps,
        "complete": failed is None,
        "replay_rules": replay_rules,
    }
    write_atomic(paths.scratch / FIT_MANIFEST, json.dumps(manifest, indent=1) + "\n")
    if failed:
        raise RefitError(f"{failed} failed - see {log}")
    say(
        f"fit written to {target}; live config unchanged; manifest "
        f"{paths.scratch / FIT_MANIFEST}"
    )
    return {"exit": 0, **manifest}


# --------------------------------------------------------------------------
# 4. compare - the config files
# --------------------------------------------------------------------------

META_KEYS = frozenset({"_doc", "fitted_from", "half_match_coherence", "_fitted_from"})


def _family(doc: dict[str, Any], key: str) -> dict[str, Any]:
    """doc[key] when it is a dict, else an empty one."""
    value = doc.get(key)
    return value if isinstance(value, dict) else {}


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _delta(old: Any, new: Any) -> float | None:
    a, b = _num(old), _num(new)
    return None if a is None or b is None else round(b - a, 6)


def compare_constants(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name in sorted((set(old) | set(new)) - META_KEYS):
        o, n = _family(old, name), _family(new, name)
        rows.append(
            {
                "constant": name,
                "old": o.get("value"),
                "new": n.get("value"),
                "old_status": o.get("status"),
                "new_status": n.get("status"),
            }
        )
        by_old, by_new = _family(o, "by_sport"), _family(n, "by_sport")
        for sport in sorted(set(by_old) | set(by_new)):
            rows.append(
                {
                    "constant": f"{name}.by_sport.{sport}",
                    "old": by_old.get(sport),
                    "new": by_new.get(sport),
                    "old_status": o.get("status"),
                    "new_status": n.get("status"),
                }
            )
    return rows


def compare_baselines(
    old: dict[str, Any], new: dict[str, Any], top: int = 20
) -> dict[str, Any]:
    changed: list[dict[str, Any]] = []
    added = removed = 0
    for market in sorted((set(old) | set(new)) - META_KEYS):
        o, n = _family(old, market), _family(new, market)
        for comp in set(o) | set(n):
            a, b = o.get(comp), n.get(comp)
            if not isinstance(a, dict):
                added += isinstance(b, dict)
                continue
            if not isinstance(b, dict):
                removed += 1
                continue
            d = _delta(a.get("mean"), b.get("mean"))
            if d is None or d == 0:
                continue
            old_mean = _num(a.get("mean")) or 0.0
            changed.append(
                {
                    "market": market,
                    "competition": comp,
                    "old_mean": a.get("mean"),
                    "new_mean": b.get("mean"),
                    "delta": d,
                    "relative": round(d / old_mean, 4) if old_mean else None,
                    "old_n": a.get("n"),
                    "new_n": b.get("n"),
                }
            )
    changed.sort(key=lambda r: -abs(r["delta"]))
    return {
        "top": changed[:top],
        # The derived margins (most_, handicap_) dominate |delta| on small n;
        # the count markets the sheet prices from a prior, ranked apart.
        "top_count_markets": [r for r in changed if not is_derived(r["market"])][:top],
        "changed_entries": len(changed),
        "added_entries": added,
        "removed_entries": removed,
        "half_match_coherence": {
            "old": old.get("half_match_coherence"),
            "new": new.get("half_match_coherence"),
        },
    }


def compare_reliability(
    old: dict[str, Any], new: dict[str, Any], top: int = 30
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    status_changes = 0
    markets_old = {k for k in old if k not in META_KEYS}
    markets_new = {k for k in new if k not in META_KEYS}
    for market in sorted(markets_old | markets_new):
        o, n = _family(old, market), _family(new, market)
        for bucket in sorted(set(o) | set(n)):
            a, b = _family(o, bucket), _family(n, bucket)
            if a.get("status") != b.get("status"):
                status_changes += 1
            dc = _delta(a.get("correction", 0.0), b.get("correction", 0.0))
            dr = _delta(a.get("realised"), b.get("realised"))
            if not dc and not dr and a.get("status") == b.get("status"):
                continue
            rows.append(
                {
                    "market": market,
                    "bucket": bucket,
                    "old_correction": a.get("correction"),
                    "new_correction": b.get("correction"),
                    "delta_correction": dc,
                    "old_realised": a.get("realised"),
                    "new_realised": b.get("realised"),
                    "delta_realised": dr,
                    "old_status": a.get("status"),
                    "new_status": b.get("status"),
                    "old_n": a.get("n"),
                    "new_n": b.get("n"),
                }
            )
    rows.sort(
        key=lambda r: (
            -abs(r["delta_correction"] or 0.0),
            -abs(r["delta_realised"] or 0.0),
        )
    )
    return {
        "top": rows[:top],
        "changed_buckets": len(rows),
        "status_changes": status_changes,
        "markets_added": sorted(markets_new - markets_old),
        "markets_removed": sorted(markets_old - markets_new),
        "fitted_from": {"old": old.get("_fitted_from"), "new": new.get("_fitted_from")},
    }


def curve_deltas(
    family: str, name: str, old: dict[str, Any], new: dict[str, Any]
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for bucket in sorted(set(old) | set(new)):
        a = old.get(bucket) if isinstance(old.get(bucket), dict) else None
        b = new.get(bucket) if isinstance(new.get(bucket), dict) else None
        if a is not None and b is not None:
            d = _delta(a.get("realised_lo95"), b.get("realised_lo95"))
            if not d:
                continue
            change = "moved"
        else:
            d = None
            change = "added" if a is None else "removed"
        rows.append(
            {
                "family": family,
                "curve": name,
                "bucket": bucket,
                "change": change,
                "old_lo95": (a or {}).get("realised_lo95"),
                "new_lo95": (b or {}).get("realised_lo95"),
                "delta_lo95": d,
                "old_n": (a or {}).get("n"),
                "new_n": (b or {}).get("n"),
            }
        )
    return rows


def compare_confidence(
    old: dict[str, Any], new: dict[str, Any], top: int = 30
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    rows += curve_deltas(
        "pooled", "pooled", _family(old, "pooled"), _family(new, "pooled")
    )
    for family in ("pooled_by_sport", "by_market"):
        o, n = _family(old, family), _family(new, family)
        for name in sorted(set(o) | set(n)):
            rows += curve_deltas(family, name, _family(o, name), _family(n, name))
    moved = sorted(
        (r for r in rows if r["change"] == "moved"),
        key=lambda r: -abs(r["delta_lo95"] or 0.0),
    )
    appeared = [r for r in rows if r["change"] != "moved"]

    def coverage(o: dict[str, Any], n: dict[str, Any]) -> dict[str, Any]:
        def size(curve: Any) -> tuple[int, int]:
            if not isinstance(curve, dict):
                return 0, 0
            return len(curve), sum(
                int(b.get("n", 0)) for b in curve.values() if isinstance(b, dict)
            )

        return {
            "old_curves": len(o),
            "new_curves": len(n),
            "added": [
                {"curve": k, "buckets": size(n[k])[0], "n": size(n[k])[1]}
                for k in sorted(set(n) - set(o))
            ],
            "removed": sorted(set(o) - set(n)),
        }

    direction = coverage(
        _family(old, "by_market_direction"), _family(new, "by_market_direction")
    )
    by_class: dict[str, Any] = {}
    old_cls, new_cls = _family(old, "by_class"), _family(new, "by_class")
    for klass in sorted(set(old_cls) | set(new_cls)):
        oc, nc = _family(old_cls, klass), _family(new_cls, klass)
        entry: dict[str, Any] = {}
        class_rows: list[dict[str, Any]] = []
        for family in ("by_market", "by_market_direction", "pooled_by_sport"):
            of, nf = _family(oc, family), _family(nc, family)
            entry[family] = {
                "old": len(of),
                "new": len(nf),
                "added": sorted(set(nf) - set(of)),
                "removed": sorted(set(of) - set(nf)),
            }
            for name in sorted(set(of) | set(nf)):
                class_rows += curve_deltas(
                    f"{klass}.{family}", name, _family(of, name), _family(nf, name)
                )
        entry["top_moves"] = sorted(
            (r for r in class_rows if r["change"] == "moved"),
            key=lambda r: -abs(r["delta_lo95"] or 0.0),
        )[:10]
        by_class[klass] = entry

    players: list[dict[str, Any]] = []
    families: list[tuple[str, dict[str, Any]]] = [
        ("by_market", _family(new, "by_market")),
        ("by_market_direction", _family(new, "by_market_direction")),
    ]
    for klass in sorted(new_cls):
        for fam_key in ("by_market", "by_market_direction"):
            families.append(
                (
                    f"by_class.{klass}.{fam_key}",
                    _family(_family(new_cls, klass), fam_key),
                )
            )
    for fam_name, curves in families:
        for name in sorted(curves):
            if not name.startswith("player_"):
                continue
            for bucket, cell in sorted(_family(curves, name).items()):
                if isinstance(cell, dict):
                    players.append(
                        {
                            "family": fam_name,
                            "curve": name,
                            "bucket": bucket,
                            "n": cell.get("n"),
                            "realised": cell.get("realised"),
                            "realised_lo95": cell.get("realised_lo95"),
                        }
                    )
    return {
        "top_moves": moved[:top],
        "moved_buckets": len(moved),
        "buckets_added_or_removed": appeared,
        "by_market_direction": direction,
        "by_class": by_class,
        "player_curves": players,
        "admitted_player_markets": {
            "old": old.get("admitted_player_markets"),
            "new": new.get("admitted_player_markets"),
        },
        "fitted_from": {"old": old.get("fitted_from"), "new": new.get("fitted_from")},
        "by_class_fitted_from": {
            "old": old.get("by_class_fitted_from"),
            "new": new.get("by_class_fitted_from"),
        },
    }


def _bucket_mid(bucket: str) -> str:
    """'0.700-0.750' -> '0.725'; anything else is shown as given."""
    try:
        lo, hi = (float(x) for x in bucket.split("-"))
    except ValueError:
        return bucket
    return f"{(lo + hi) / 2:.3f}"


def compare_configs(old_dir: Path, new_dir: Path) -> dict[str, Any]:
    old_c = load_json(old_dir / "sofa_engine_constants.json")
    new_c = load_json(new_dir / "sofa_engine_constants.json")
    old_b = load_json(old_dir / "sofa_league_baselines.json")
    new_b = load_json(new_dir / "sofa_league_baselines.json")
    return {
        "old_dir": str(old_dir),
        "new_dir": str(new_dir),
        "fitted_from": {
            "engine_constants": {
                "old": old_c.get("fitted_from"),
                "new": new_c.get("fitted_from"),
            },
            "league_baselines": {
                "old": old_b.get("fitted_from"),
                "new": new_b.get("fitted_from"),
            },
        },
        "constants": compare_constants(old_c, new_c),
        "baselines": compare_baselines(old_b, new_b),
        "reliability": compare_reliability(
            load_json(old_dir / "sofa_market_reliability.json"),
            load_json(new_dir / "sofa_market_reliability.json"),
        ),
        "confidence": compare_confidence(
            load_json(old_dir / CONFIDENCE_FILE), load_json(new_dir / CONFIDENCE_FILE)
        ),
    }


# --------------------------------------------------------------------------
# 4. compare - the coupon replay
# --------------------------------------------------------------------------

LegKey = tuple[int, str, str, float, str]


def leg_key(leg: dict[str, Any]) -> LegKey:
    return (
        int(leg["sofascore_event_id"]),
        str(leg["market"]),
        str(leg.get("subject") or ""),
        float(leg["line"]),
        str(leg["direction"]),
    )


def as_key(raw: Sequence[Any]) -> LegKey:
    return (int(raw[0]), str(raw[1]), str(raw[2]), float(raw[3]), str(raw[4]))


def printed_legs(artifact: dict[str, Any]) -> dict[LegKey, dict[str, Any]]:
    """Every leg the PDF built from this artifact prints: its singles and the
    legs of its printed builders."""
    out: dict[LegKey, dict[str, Any]] = {}
    for single in printed_singles(artifact):
        entry = out.setdefault(leg_key(single), {**_leg_view(single), "as": []})
        entry["as"].append("single")
    for index, builder in enumerate(printed_builders(artifact)):
        for raw in builder.get("legs") or []:
            # A builder leg carries no fixture of its own (the builder does)
            # and names its price `odds`.
            leg = {
                "sofascore_event_id": builder.get("sofascore_event_id"),
                "match": builder.get("match"),
                "offered_odds": raw.get("odds"),
                **raw,
            }
            entry = out.setdefault(leg_key(leg), {**_leg_view(leg), "as": []})
            entry["as"].append(f"builder#{index + 1}")
    return out


def _leg_view(leg: dict[str, Any]) -> dict[str, Any]:
    return {
        k: leg.get(k)
        for k in (
            "match",
            "market",
            "subject",
            "line",
            "direction",
            "confidence",
            "offered_odds",
            "model_p",
            "calibrated_on",
        )
    }


def diff_printed(
    before: dict[LegKey, dict[str, Any]], after: dict[LegKey, dict[str, Any]]
) -> dict[str, list[dict[str, Any]]]:
    dropped = [{"key": list(k), **before[k]} for k in sorted(set(before) - set(after))]
    added = [{"key": list(k), **after[k]} for k in sorted(set(after) - set(before))]
    moved = []
    for k in sorted(set(before) & set(after)):
        a, b = before[k].get("confidence"), after[k].get("confidence")
        if a != b or before[k]["as"] != after[k]["as"]:
            moved.append(
                {
                    "key": list(k),
                    **after[k],
                    "old_confidence": a,
                    "new_confidence": b,
                    "delta": _delta(a, b),
                    "old_as": before[k]["as"],
                }
            )
    return {"dropped": dropped, "added": added, "changed": moved}


def settled_lookup(
    db_path: Path, keys: Iterable[LegKey]
) -> dict[LegKey, dict[str, Any]]:
    out: dict[LegKey, dict[str, Any]] = {}
    if not db_path.exists():
        return out
    conn = ro_connect(db_path)
    try:
        for key in keys:
            row = conn.execute(
                "SELECT run_date, outcome, actual_value FROM sofa_settled_row "
                "WHERE sofascore_event_id = ? AND market = ? AND subject = ? "
                "AND line = ? AND direction = ?",
                key,
            ).fetchone()
            if row is not None:
                out[key] = {"run_date": row[0], "outcome": row[1], "actual": row[2]}
    finally:
        conn.close()
    return out


def _units(leg: dict[str, Any]) -> float | None:
    outcome = (leg.get("settled") or {}).get("outcome")
    odds = _num(leg.get("offered_odds"))
    if outcome == "WIN" and odds is not None:
        return round(odds - 1.0, 4)
    if outcome == "LOSS":
        return -1.0
    if outcome in {"VOID", "PUSH"}:
        return 0.0
    return None


def is_volatile(path: Path) -> bool:
    return path.name in VOLATILE_NAMES or path.name.endswith(VOLATILE_SUFFIXES)


def day_fingerprint(day_dir: Path) -> dict[str, str]:
    """md5 of every top-level product file of a real day."""
    return {
        p.name: md5_of(p)
        for p in sorted(day_dir.iterdir())
        if p.is_file() and not is_volatile(p)
    }


def guard_day(day_dir: Path, expected: dict[str, str]) -> None:
    now_fp = day_fingerprint(day_dir)
    if now_fp != expected:
        moved = sorted(
            k for k in set(expected) | set(now_fp) if expected.get(k) != now_fp.get(k)
        )
        raise RefitError(
            f"THE REAL DAY {day_dir} CHANGED during the replay: {moved} - "
            "stop; a scratch rebuild has written into the real day"
        )


def copy_day(src: Path, dst: Path) -> None:
    """Top-level files only, mtimes preserved (cp -p): the PDF builder refuses
    a confidence artifact older than its sheet, by mtime."""
    dst.mkdir(parents=True, exist_ok=True)
    for p in sorted(src.iterdir()):
        if p.is_file() and not is_volatile(p):
            shutil.copy2(p, dst / p.name)


def frozen_at(artifact: Path) -> str:
    """The clock the real build ran at: its own created_at_utc."""
    doc = load_json(artifact)
    stamp = doc.get("created_at_utc")
    if not isinstance(stamp, str):
        raise RefitError(f"{artifact} has no created_at_utc to replay at")
    return stamp


def settled_days(db_path: Path, runs_dir: Path, count: int = 2) -> list[str]:
    """The newest `count` dated run_dates with a settled row and a day dir."""
    if not db_path.exists():
        return []
    conn = ro_connect(db_path)
    try:
        dates = [
            str(r[0])
            for r in conn.execute(
                "SELECT DISTINCT run_date FROM sofa_settled_row "
                "WHERE run_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' "
                "ORDER BY run_date DESC"
            )
        ]
    finally:
        conn.close()
    return sorted(d for d in dates if (runs_dir / d / "08_confidence.json").exists())[
        -count:
    ]


@dataclass
class ReplayResult:
    day: str
    profiles: dict[str, dict[str, Any]] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def replay_day(
    paths: Paths,
    day: str,
    *,
    with_sheet: bool,
    runner: Runner = run_logged,
) -> ReplayResult:
    real = paths.runs_dir / day
    if not (real / "08_confidence.json").exists():
        raise RefitError(f"{real} has no 08_confidence.json to replay")
    expected = day_fingerprint(real)
    result = ReplayResult(day)
    configs = {"old": paths.scratch / "config_old", "new": paths.scratch_config}
    log = paths.scratch / "replay.log"
    for label, cfg in configs.items():
        runs = paths.scratch / "replay" / label / "runs" / "sofa"
        day_dir = runs / day
        if day_dir.exists():
            shutil.rmtree(day_dir)
        copy_day(real, day_dir)
        guard_day(real, expected)
        env = child_env(SOFA_RUNS_DIR=str(runs), SOFA_CONFIG_DIR=str(cfg))
        stages: list[tuple[str, list[str]]] = []
        built_at = frozen_at(real / "08_confidence.json")
        if with_sheet:
            stages.append(("sheet", ["scripts/sofa/run_sheet.py", "--date", day]))
        for stage, script in (("confidence", "run_confidence.py"),
                              ("pdf", "build_coupon_pdf.py")):
            stages.append((stage, [f"scripts/sofa/{script}", "--date", day,
                                   "--runs-dir", str(runs)]))
        for stage, argv in stages:
            cmd = [
                paths.python,
                str(Path(__file__).resolve()),
                "_frozen",
                "--at",
                built_at,
                "--",
                *argv,
            ]
            rc, _ = runner(cmd, env, log)
            guard_day(real, expected)
            if rc not in (0, 1):
                result.errors.append(f"{label}/{day}/{stage}: exit {rc}")
                break
    artifact = CONFIDENCE_ARTIFACT
    if (real / artifact).exists():
        real_legs = printed_legs(load_json(real / artifact))
        replayed = {
            label: printed_legs(
                load_json(
                    paths.scratch / "replay" / label / "runs" / "sofa" / day / artifact
                )
            )
            for label in configs
        }
        config_effect = diff_printed(replayed["old"], replayed["new"])
        keys = {as_key(r["key"]) for part in config_effect.values() for r in part}
        settled = settled_lookup(paths.db_path, keys)
        for part in config_effect.values():
            for row in part:
                row["settled"] = settled.get(as_key(row["key"]))
                row["units_at_printed_odds"] = _units(row)
        # The real artifact against the old-config replay: what changed in
        # the code since the day was built, not in the config.
        drift = diff_printed(real_legs, replayed["old"])
        result.profiles["standard"] = {
            "printed": {
                "real": len(real_legs),
                "old_config": len(replayed["old"]),
                "new_config": len(replayed["new"]),
            },
            "config_effect": config_effect,
            "code_drift_vs_real": {k: len(v) for k, v in drift.items()},
            "code_drift_detail": drift,
        }
    guard_day(real, expected)
    return result


def compare(
    paths: Paths,
    *,
    days: list[str] | None,
    with_sheet: bool,
    replay: bool = True,
    runner: Runner = run_logged,
) -> dict[str, Any]:
    check_scratch(paths)
    if not paths.scratch_config.exists():
        raise RefitError(f"{paths.scratch_config} missing - run `fit` first")
    old_snapshot = paths.scratch / "config_old"
    if old_snapshot.exists():
        shutil.rmtree(old_snapshot)
    old_snapshot.mkdir(parents=True)
    for src in config_files(paths.config_dir):
        shutil.copy2(src, old_snapshot / src.name)
    report: dict[str, Any] = {
        "created_at_utc": utc_stamp(),
        "configs": compare_configs(old_snapshot, paths.scratch_config),
        "replay": {},
        "replay_note": (
            "CONFIDENCE and the PDF re-run on each day's own artifacts, clock "
            "frozen at the real build's created_at_utc, once on a copy of the "
            "live config (old) and once on the fit (new); the effect of the "
            "fit is old vs new. "
            + (
                "SHEET was re-run too (--with-sheet)."
                if with_sheet
                else "SHEET was NOT re-run: p_bar, the reliability correction, the "
                "league priors and K_CENTRE act in SHEET, so the replay shows "
                "only the confidence curves' effect on legs the old sheet "
                "produced. Pass --with-sheet for the rest (~10 min per day "
                "the first time)."
            )
            + " Settled outcomes are in-sample: these days' rows are in the "
            "fit, so they are information, never evidence for the fit."
        ),
    }
    if replay:
        chosen = days or settled_days(paths.db_path, paths.runs_dir)
        if not chosen:
            say("replay: no settled day with an 08_confidence.json - skipped")
        for day in chosen:
            say(f"replay {day} ...")
            result = replay_day(paths, day, with_sheet=with_sheet, runner=runner)
            report["replay"][day] = {
                "profiles": result.profiles,
                "errors": result.errors,
            }
    write_atomic(
        paths.scratch / "compare_report.json",
        json.dumps(report, indent=1, default=str) + "\n",
    )
    write_atomic(paths.scratch / "compare_report.md", render_markdown(report))
    say(f"report: {paths.scratch / 'compare_report.md'} (+ .json)")
    errors = [e for d in report["replay"].values() for e in d["errors"]]
    report["exit"] = 1 if errors else 0
    return report


def _fmt(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:+.4f}" if abs(value) < 1 and value != 0 else f"{value:.4g}"
    return str(value)


def render_markdown(report: dict[str, Any]) -> str:
    cfg = report["configs"]
    out = [
        f"# Refit comparison - {report['created_at_utc']}",
        "",
        f"old: `{cfg['old_dir']}`  new: `{cfg['new_dir']}`",
        "",
        "## fitted_from",
        "",
    ]
    for name, pair in cfg["fitted_from"].items():
        out.append(f"- {name}: old `{json.dumps(pair['old'])}`")
        out.append(f"  new `{json.dumps(pair['new'])}`")
    conf = cfg["confidence"]
    out.append(
        f"- reliability: old `{json.dumps(cfg['reliability']['fitted_from']['old'])}`"
        f" new `{json.dumps(cfg['reliability']['fitted_from']['new'])}`"
    )
    out.append(
        f"- confidence: old `{json.dumps(conf['fitted_from']['old'])}` "
        f"new `{json.dumps(conf['fitted_from']['new'])}`"
    )
    out += [
        "",
        "## Engine constants",
        "",
        "| constant | old | new | old status | new status |",
        "|---|---|---|---|---|",
    ]
    for r in cfg["constants"]:
        out.append(
            f"| {r['constant']} | {_fmt(r['old'])} | {_fmt(r['new'])} | "
            f"{r['old_status']} | {r['new_status']} |"
        )
    bl = cfg["baselines"]
    out += [
        "",
        "## League baselines",
        "",
        f"changed {bl['changed_entries']}, added {bl['added_entries']}, "
        f"removed {bl['removed_entries']}",
        "",
        f"half_match_coherence old: `{json.dumps(bl['half_match_coherence']['old'])}`",
        f"half_match_coherence new: `{json.dumps(bl['half_match_coherence']['new'])}`",
    ]
    for title, key in (
        ("all markets", "top"),
        ("count markets only (no most_/handicap_/both_over_)", "top_count_markets"),
    ):
        out += [
            "",
            f"Top by |delta|, {title}:",
            "",
            "| market | competition | old mean | new mean | delta | rel "
            "| n old | n new |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for r in bl[key]:
            out.append(
                f"| {r['market']} | {r['competition']} | {r['old_mean']} | "
                f"{r['new_mean']} | {r['delta']:+.4f} | {_fmt(r['relative'])} | "
                f"{r['old_n']} | {r['new_n']} |"
            )
    rel = cfg["reliability"]
    out += [
        "",
        "## Market reliability (SHEET's correction)",
        "",
        f"changed buckets {rel['changed_buckets']}, status changes "
        f"{rel['status_changes']}, markets added {rel['markets_added']}, "
        f"removed {rel['markets_removed']}",
        "",
        "| market | bucket | corr old | corr new | realised old | realised new | "
        "status old/new | n new |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rel["top"]:
        out.append(
            f"| {r['market']} | {r['bucket']} | {r['old_correction']} | "
            f"{r['new_correction']} | {r['old_realised']} | {r['new_realised']} | "
            f"{r['old_status']}/{r['new_status']} | {r['new_n']} |"
        )
    out += [
        "",
        "## Confidence curves (CONFIDENCE ranks on realised_lo95)",
        "",
        f"moved buckets {conf['moved_buckets']}; buckets added/removed "
        f"{len(conf['buckets_added_or_removed'])}",
        "",
        "| family | curve | bucket | lo95 old | lo95 new | delta | n new |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in conf["top_moves"]:
        out.append(
            f"| {r['family']} | {r['curve']} | {r['bucket']} | {r['old_lo95']} | "
            f"{r['new_lo95']} | {r['delta_lo95']:+.4f} | {r['new_n']} |"
        )
    gone = [r for r in conf["buckets_added_or_removed"] if r["change"] == "removed"]
    if gone:
        out += [
            "",
            "Buckets REMOVED (a leg there now falls back to its pool, or is "
            "refused NOT_CALIBRATED):",
            "",
        ]
        out += [
            f"- {r['family']} {r['curve']} {r['bucket']} (n old {r['old_n']})"
            for r in gone
        ]
    dirn = conf["by_market_direction"]
    out += [
        "",
        "### by_market_direction coverage",
        "",
        f"curves old {dirn['old_curves']} -> new {dirn['new_curves']}; "
        f"removed {dirn['removed']}",
        "",
    ]
    out += [
        f"- NEW {a['curve']}: {a['buckets']} buckets, n={a['n']:,}"
        for a in dirn["added"]
    ]
    out += ["", "### by_class", ""]
    for klass, entry in conf["by_class"].items():
        parts = ", ".join(
            f"{fam} {v['old']}->{v['new']}"
            for fam, v in entry.items()
            if fam != "top_moves"
        )
        out.append(f"- **{klass}**: {parts}")
        for r in entry["top_moves"][:5]:
            out.append(
                f"  - {r['family']} {r['curve']} {r['bucket']}: "
                f"{r['old_lo95']} -> {r['new_lo95']} (n {r['new_n']})"
            )
    out += [
        "",
        "### Player-prop curves (decision: admitted_player_markets)",
        "",
        f"admitted_player_markets now: "
        f"`{json.dumps(conf['admitted_player_markets']['old'])}` - a curve is not "
        "an admission; CONFIDENCE refuses a prop until it is named there "
        "(PLAYER_PROP_NOT_ADMITTED).",
        "",
    ]
    if conf["player_curves"]:
        # Superbet quotes player lines OVER only, and CONFIDENCE reads a prop's
        # own direction curve or nothing (review 2026-10-03): the OVER curves
        # are the decision; the combined and UNDER ones look calibrated and
        # are never read.
        over = [r for r in conf["player_curves"]
                if str(r["curve"]).endswith("|OVER")]
        rest = [r for r in conf["player_curves"] if r not in over]
        out += [
            "OVER - what Superbet quotes and the only curve CONFIDENCE reads "
            "for a prop (claimed = bucket midpoint):",
            "",
            "| family | curve | bucket | claimed | n | realised | lo95 |",
            "|---|---|---|---|---|---|---|",
        ]
        out += [
            f"| {r['family']} | {r['curve']} | {r['bucket']} | "
            f"{_bucket_mid(str(r['bucket']))} | {r['n']} | "
            f"{r['realised']} | {r['realised_lo95']} |"
            for r in over
        ] or ["| - | no OVER curve | | | | | |"]
        out += [
            "",
            "Combined and UNDER curves (never read for a prop):",
            "",
            "| family | curve | bucket | n | realised | lo95 |",
            "|---|---|---|---|---|---|",
        ]
        out += [
            f"| {r['family']} | {r['curve']} | {r['bucket']} | {r['n']} | "
            f"{r['realised']} | {r['realised_lo95']} |"
            for r in rest
        ]
    else:
        out.append("No player_* curve in the new fit.")
    out += ["", "## Coupon replay", "", report["replay_note"], ""]
    for day, entry in report["replay"].items():
        out.append(f"### {day}")
        for err in entry["errors"]:
            out.append(f"- ERROR {err}")
        for profile, data in entry["profiles"].items():
            p = data["printed"]
            out.append(
                f"- **{profile}**: printed legs real {p['real']}, replay old "
                f"config {p['old_config']}, new config {p['new_config']}; code "
                f"drift (real vs old-config replay): {data['code_drift_vs_real']}"
            )
            for part in ("dropped", "added", "changed"):
                rows = data["config_effect"][part]
                if not rows:
                    continue
                units = [
                    u for r in rows if (u := r.get("units_at_printed_odds")) is not None
                ]
                out.append(
                    f"  - {part} {len(rows)} (in-sample units at printed odds, "
                    f"settled {len(units)}: {sum(units):+.2f})"
                )
                for r in rows:
                    settled = r.get("settled") or {}
                    conf_txt = (
                        f"{r.get('old_confidence')} -> {r.get('new_confidence')}"
                        if part == "changed"
                        else f"{r.get('confidence')}"
                    )
                    out.append(
                        f"    - {r.get('match')} | {r['market']} "
                        f"{r.get('subject') or ''} "
                        f"{r['direction']} {r['line']} @ {r.get('offered_odds')} | "
                        f"conf {conf_txt} | {'/'.join(r['as'])} | "
                        f"{settled.get('outcome', 'unsettled')}"
                    )
        out.append("")
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# 5. install / 6. restore
# --------------------------------------------------------------------------


def run_tests() -> int:
    """tests/sofa against the installed files (no SOFA_CONFIG_DIR leaks in)."""
    rc, _ = run_logged(
        [sys.executable, "-m", "pytest", "tests/sofa", "-q"], child_env(), None
    )
    return rc


def _serialise_like(name: str, doc: dict[str, Any]) -> str:
    # The writers' own formats: fit_confidence indent=1 + newline,
    # fit_constants indent=2, ensure_ascii=False, no newline.
    if name == CONFIDENCE_FILE:
        return json.dumps(doc, indent=1) + "\n"
    return json.dumps(doc, indent=2, ensure_ascii=False)


def _check_staged_extra(src: Path, name: str) -> None:
    """A flagged extra must be staged and readable by the code that will read it."""
    if not src.exists():
        raise RefitError(f"{src} missing: its flag was given, nothing to install")
    try:
        if name == EXTRA_OUTPUTS["count_dispersion"]:
            from bet.sofa.count_dispersion import parse_table

            table = parse_table(json.loads(src.read_text()), str(src))
            if not table.markets:
                raise ValueError("no markets")
        else:
            from bet.sofa.tennis_rating import load_coefficients

            if load_coefficients(src) is None:
                raise ValueError("no coefficients")
    except (ValueError, KeyError, TypeError) as exc:
        raise RefitError(f"{src} is not installable: {exc}") from exc


def _check_staged_by_market(src: Path) -> None:
    doc = load_json(src)
    by_market = ((doc.get("K_CENTRE") or {}).get("by_market") or {}).get("football")
    if not by_market:
        raise RefitError(
            f"{src}: K_CENTRE.by_market.football missing - --per-market-k was "
            "given, nothing to install")


def dropped_replay_rules(
    live: Mapping[str, Any], staged: Mapping[str, Any]
) -> list[str]:
    """Replay flags a separately installed curve of the live calibration
    needs (its `new_market_curves_fitted_from` entry's
    `requires_replay_flags`, scripts/sofa/fit_tennis_serve_curves.py) that
    the staged fit's replay (`fitted_from.replay_rules.flags`) did not set -
    `key: flag` each. The staged fit writes those keys itself from a replay
    without the rule, and carry_separately_fitted_curves never overwrites a
    key the fit produced, so installing it would silently put the old centre's
    curve back."""
    flags = (((staged.get("fitted_from") or {}).get("replay_rules") or {})
             .get("flags") or {})
    out: list[str] = []
    for key, entry in (live.get("new_market_curves_fitted_from") or {}).items():
        if not isinstance(entry, Mapping):
            continue
        for flag in entry.get("requires_replay_flags") or ():
            if not flags.get(flag):
                out.append(f"{key}: {flag}")
    return sorted(out)


# A switch that changes p and that the cache replay can carry: when it is on
# for the day after an install, the installed curves must have been fitted on
# a replay with its flag (audit 2026-10-21 D5) - else SHEET prices a centre
# the curve never saw. (switch name, its is-on function, the replay flag key)
REPLAYABLE_SWITCHES: tuple[tuple[str, Callable[..., bool], str], ...] = (
    ("FOOTBALL_CLOSENESS_STRETCH", epochs.football_closeness_stretch,
     "closeness_stretch"),
    ("FOOTBALL_PLAYER_COVERAGE", epochs.football_player_coverage,
     "player_coverage"),
    ("AWARDED_EXCLUDED", epochs.awarded_excluded, "awarded_excluded"),
    # replayed from 2026-11-05 (calibrate_from_cache --referee /
    # --player-share / --tennis-score-winner / --sample-conflict-cut)
    ("FOOTBALL_REFEREE", epochs.football_referee, "referee"),
    ("FOOTBALL_PLAYER_SHARE", epochs.football_player_share, "player_share"),
    ("TENNIS_RATING_SCORE_WINNER (P14)", epochs.tennis_rating_score_winner,
     "tennis_score_winner"),
    ("SAMPLE_CONFLICT_CUT (P1)", epochs.sample_conflict_cut,
     "sample_conflict_cut"),
    # item 5 of the refit 2026-11-05, per family from 2026-11-07
    # (calibrate_from_cache --form-table-per-family: two books, a row of
    # epochs.FOOTBALL_FORM_TABLE_FAMILIES from the table book)
    ("FOOTBALL_FORM_TABLE", epochs.football_form_table, "form_table_per_family"),
    # 2026-11-09: the cards markets out of the closeness term from 11-10
    ("CARDS_CLOSENESS_OFF", epochs.cards_closeness_off, "cards_closeness_off"),
)
# Switches the replay cannot carry: an install fits those markets' curves on
# centres without them - warned, never refused. (switch name, its is-on
# function, the config file whose `markets` it moves). Empty since
# 2026-11-05: the referee and the player share are replayed (above).
UNREPLAYABLE_SWITCHES: tuple[tuple[str, Callable[..., bool], str], ...] = ()
# The coverage audit 2026-10-23's switches the cache replay does not carry
# (review R2 #4): a player's sample with no other team (P3) and no slug name
# (P5; the replay matches Sofascore names to Sofascore squads, so the slug
# changes nothing there) - an install while one is on fits the curves it
# names on samples without it. P1 / P14 are replayed from 2026-11-05.
# Warned like UNREPLAYABLE_SWITCHES, never refused. (switch name, its is-on
# function, what the replay lacks)
UNREPLAYED_AUDIT_SWITCHES: tuple[tuple[str, Callable[..., bool], str], ...] = (
    ("PLAYER_HISTORY_ANY_TEAM (P3, football)",
     lambda date, at=None: epochs.player_history_any_team(date, at, "football"),
     "the football player curves: no thin sample is topped up with his "
     "starts for other teams"),
    ("PLAYER_SLUG_NAME (P5)", epochs.player_slug_name,
     "the football player curves: no player is found by his slug"),
)

# Statistics-first switches (2026-12-04) the cache replay carries under its
# own flag (calibrate_from_cache --football-sample-window /
# --tennis-games-decider, since the key-limited refit of 2026-12-04): an
# install while one is on for the day after it, from a fit whose
# `fitted_from.replay_rules.flags` lacks the key, puts the named curves on
# centres without it - warned, never refused (each moves its own families'
# curves only, and a key-limited refit may install some of them; the
# switches' measurements moved the >= 0.70 calibration through the
# installed curves by <= 0.16 pp). (switch name, its is-on function, the
# replay flag key, what a replay without it lacks)
REPLAY_FLAG_WARNED_SWITCHES: tuple[
    tuple[str, Callable[..., bool], str, str], ...] = (
    ("FOOTBALL_SAMPLE_WINDOW", epochs.football_sample_window,
     "football_sample_window",
     "the curves of config/sofa_football_sample_window.json's families: the "
     "replay priced their newest-10 equal-weight sample, SHEET the "
     "half-life-weighted window"),
    ("TENNIS_GAMES_DECIDER_FORMAT", epochs.tennis_games_decider_format,
     "tennis_games_decider",
     "the tennis games_total / games_won_for curves: every deciding set "
     "counted as played (a match tiebreak = 1 game), SHEET recounts it by "
     "the as-of match-tiebreak chance (bet.sofa.tennis_games_decider)"),
    ("PLAYER_CENTRE_SHRINK", epochs.player_centre_shrink,
     "player_centre_shrink",
     "the curves of epochs.PLAYER_CENTRE_SHRINK_MARKETS: the replay priced "
     "the player's raw sample mean, SHEET the mean shrunk toward the "
     "market's pool (bet.sofa.player_centre_shrink)"),
)


def derived_v2_missing(derived: Any) -> list[str]:
    """The bases of epochs.DERIVED_MARGINAL_CENTRES_V2_METRICS a replay's
    `derived` flag (a comma string or a list of bases) does not name."""
    if isinstance(derived, str):
        named = {b.strip() for b in derived.split(",") if b.strip()}
    elif isinstance(derived, (list, tuple)):
        named = {str(b) for b in derived}
    else:
        named = set()
    return sorted(m[: -len("_for")]
                  for m in epochs.DERIVED_MARGINAL_CENTRES_V2_METRICS
                  if m[: -len("_for")] not in named)


def _flag_key(flag: str) -> str:
    """'--closeness-stretch' / 'closeness-stretch' / 'closeness_stretch' ->
    'closeness_stretch'."""
    return flag.strip().lstrip("-").replace("-", "_")


# The fitted files the replay reads under its flag (flag key -> config file),
# each fitted on the football history by its own fit_* script: under
# AWARDED_EXCLUDED a file whose `fitted_from.awarded_excluded` is not true was
# fitted with the forfeits in - warned (the replay itself carries the switch;
# a refit of the file needs its own run and its own go), never refused.
AWARDED_FITTED_CONFIGS: tuple[tuple[str, str, str], ...] = (
    ("goals_stretch", "sofa_goals_stretch.json", "fit_goals_stretch.py"),
    ("count_stretch", "sofa_count_stretch.json", "fit_count_stretch.py"),
    ("player_stretch", "sofa_player_stretch.json", "fit_player_stretch.py"),
    ("closeness_stretch", "sofa_closeness_stretch.json",
     "fit_closeness_stretch.py"),
    ("game_state", "sofa_game_state.json", "fit_game_state.py"),
    ("count_dispersion", "sofa_count_dispersion.json", "fit_count_dispersion.py"),
    ("rating_weight", "sofa_rating_weight.json", "fit_rating_weight.py"),
    ("season_phase", "sofa_season_phase.json", "fit_season_phase.py"),
)


def _on_through_next_day(is_on: Callable[..., bool], at: datetime) -> bool:
    """Is a switch on now or at any moment of the next UTC day (the day the
    installed curves first price whole)?"""
    nxt = (at + timedelta(days=1)).date()
    end = datetime(nxt.year, nxt.month, nxt.day, 23, 59, 59, tzinfo=UTC)
    return bool(is_on(at.strftime("%Y-%m-%d"), at)
                or is_on(nxt.isoformat(), end))


def replay_switch_gaps(
    staged: Mapping[str, Any],
    *,
    at: datetime,
    config_dir: Path,
    allow_missing: Iterable[str] = (),
) -> tuple[list[str], list[str]]:
    """(refusals, warnings) of an install at ``at``: a replayable switch on
    for the day after the install whose flag the staged fit's replay
    (`fitted_from.replay_rules.flags`) did not set is a refusal unless its
    flag is in ``allow_missing``; a switch the replay cannot carry, on for
    that day, is a warning naming the markets whose curves the fit put on
    centres without it."""
    flags = (((staged.get("fitted_from") or {}).get("replay_rules") or {})
             .get("flags") or {})
    allowed = {_flag_key(f) for f in allow_missing}
    refusals: list[str] = []
    for name, is_on, key in REPLAYABLE_SWITCHES:
        if (_on_through_next_day(is_on, at) and not flags.get(key)
                and key not in allowed):
            refusals.append(f"{name} is on, the replay lacks "
                            f"--{key.replace('_', '-')}")
    warnings: list[str] = []
    for name, is_on, cfg in UNREPLAYABLE_SWITCHES:
        if not _on_through_next_day(is_on, at):
            continue
        doc = load_json(config_dir / cfg)
        raw = doc.get("markets") or ()
        markets = sorted(raw.keys() if isinstance(raw, Mapping) else raw)
        warnings.append(
            f"{name} is on and the replay cannot carry it: the curves of "
            f"{', '.join(markets) or '(no markets in ' + cfg + ')'} are "
            f"fitted on centres without it")
    for name, is_on, what in UNREPLAYED_AUDIT_SWITCHES:
        if _on_through_next_day(is_on, at):
            warnings.append(
                f"{name} is on and the replay cannot carry it: {what}")
    for name, is_on, key, what in REPLAY_FLAG_WARNED_SWITCHES:
        if _on_through_next_day(is_on, at) and not flags.get(key):
            warnings.append(
                f"{name} is on and the replay lacks "
                f"--{key.replace('_', '-')} (fitted_from.replay_rules.flags; "
                f"calibrate_from_cache --{key.replace('_', '-')} carries "
                f"it): {what}")
    # epochs.DERIVED_MARGINAL_CENTRES_V2: the `derived` flag is a base list,
    # so the switch is carried only when it names every V2 base
    missing = derived_v2_missing(flags.get("derived"))
    if _on_through_next_day(epochs.derived_marginal_centres_v2, at) and missing:
        warnings.append(
            "DERIVED_MARGINAL_CENTRES_V2 is on and the replay's --derived "
            f"lacks {', '.join(missing)} (fitted_from.replay_rules.flags; "
            "calibrate_from_cache --derived shots,fouls,offsides carries it): "
            "those joints' curves are fitted on the raw samples, SHEET builds "
            "them from the sides' marginal centres")
    if _on_through_next_day(epochs.awarded_excluded, at):
        for key, cfg, by in AWARDED_FITTED_CONFIGS:
            if not flags.get(key) or not (config_dir / cfg).exists():
                continue
            if (load_json(config_dir / cfg).get("fitted_from") or {}).get(
                    "awarded_excluded") is not True:
                warnings.append(
                    f"AWARDED_EXCLUDED is on and {cfg} (read by --"
                    f"{key.replace('_', '-')}) was fitted with results awarded "
                    f"at the table in ({by} --awarded-excluded refits it)")
    return refusals, warnings


def install(
    paths: Paths,
    *,
    confirm: bool,
    backup_dir: Path | None = None,
    tests: Callable[[], int] = run_tests,
    count_dispersion: bool = False,
    tennis_rating: bool = False,
    per_market_k: bool = False,
    allow_missing_replay_flags: Sequence[str] = (),
    at: datetime | None = None,
) -> dict[str, Any]:
    if not confirm:
        raise RefitError("install writes config/ - pass --confirm")
    check_scratch(paths)
    wanted = {"count_dispersion": count_dispersion, "tennis_rating": tennis_rating}
    extras = [EXTRA_OUTPUTS[k] for k, on in wanted.items() if on]
    for name in extras:
        _check_staged_extra(paths.scratch_config / name, name)
    if per_market_k:
        _check_staged_by_market(paths.scratch_config / "sofa_engine_constants.json")
    manifest = load_json(paths.scratch / FIT_MANIFEST)
    if not manifest.get("complete"):
        raise RefitError(
            f"{paths.scratch / FIT_MANIFEST} missing or the fit "
            "did not complete - run `fit`"
        )
    for name in FIT_OUTPUTS:
        src = paths.scratch_config / name
        if not src.exists():
            raise RefitError(f"{src} missing")
        if manifest["outputs_sha256"].get(name) != sha256_of(src):
            raise RefitError(f"{src} differs from what `fit` wrote - refit")
    bdir = backup_dir or paths.backup_dir
    bman = load_json(bdir / MANIFEST)
    if not bman:
        raise RefitError(f"no backup manifest in {bdir} - run `backup` first")
    for name in (*FIT_OUTPUTS, *extras):
        live = paths.config_dir / name
        recorded = (bman.get("files") or {}).get(name, {}).get("sha256")
        if live.exists() and recorded != sha256_of(live):
            raise RefitError(
                f"config/{name} changed since backup {bdir} - back up again "
                "before installing over it"
            )

    dropped = dropped_replay_rules(
        load_json(paths.config_dir / CONFIDENCE_FILE),
        load_json(paths.scratch_config / CONFIDENCE_FILE))
    if dropped:
        raise RefitError(
            "the installed curves were fitted on replay rules this refit's "
            f"replay lacks: {dropped} - their keys would describe a centre "
            "SHEET does not price; rebuild-cache-rows with those flags")
    gaps, switch_warnings = replay_switch_gaps(
        load_json(paths.scratch_config / CONFIDENCE_FILE),
        at=at if at is not None else timeutil.now(),
        config_dir=paths.config_dir,
        allow_missing=allow_missing_replay_flags)
    if gaps:
        raise RefitError(
            f"switches on for the day after the install: {gaps} - the curves "
            "would describe a centre SHEET does not price; rebuild-cache-rows "
            "with those flags, or name each one with "
            "--allow-missing-replay-flag <flag>")
    for line in switch_warnings:
        say(f"WARNING: {line}")

    written: dict[str, str] = {}
    for name in FIT_OUTPUTS:
        src = paths.scratch_config / name
        live = paths.config_dir / name
        data = src.read_bytes()
        doc = json.loads(data)
        live_doc = load_json(live)
        # The operator's keys as they stand in config/ NOW - an admission
        # made after the fit started still wins, and one withdrawn stays out.
        changed = False
        for key in OPERATOR_KEYS:
            if key in live_doc and doc.get(key) != live_doc[key]:
                doc[key] = live_doc[key]
                changed = True
            elif key not in live_doc and key in doc:
                doc.pop(key)
                changed = True
        if changed:
            write_atomic(live, _serialise_like(name, doc))
        else:
            write_bytes_atomic(live, data)
        written[name] = sha256_of(live)
        say(f"installed {name}" + (" (operator keys carried)" if changed else ""))

    created: list[Path] = []
    for name in extras:
        live = paths.config_dir / name
        if not live.exists():
            created.append(live)  # not in the backup: a failed install removes it
        write_bytes_atomic(live, (paths.scratch_config / name).read_bytes())
        written[name] = sha256_of(live)
        say(f"installed {name}")

    rc = tests()
    if rc != 0:
        say(f"tests/sofa FAILED (exit {rc}) - restoring {bdir}")
        restore(paths, confirm=True, backup_dir=bdir, only=(*FIT_OUTPUTS, *extras))
        for gone in created:
            gone.unlink(missing_ok=True)
        raise RefitError(f"tests failed after install; config restored from {bdir}")
    record = {
        "installed_at_utc": utc_stamp(),
        "backup_dir": str(bdir),
        "installed_sha256": written,
        "fit_manifest": manifest.get("fitted_at_utc"),
        "replay_switch_warnings": switch_warnings,
        "allowed_missing_replay_flags": sorted(
            {_flag_key(f) for f in allow_missing_replay_flags}),
    }
    write_atomic(
        paths.scratch / "install_manifest.json", json.dumps(record, indent=1) + "\n"
    )
    files = " ".join(f"config/{n}" for n in (*FIT_OUTPUTS, *extras))
    say("tests/sofa passed. Commit it as one epoch:")
    message = f"refit {paths.date}: new comparability epoch"
    say(f'  git add {files} && git commit -m "{message}"')
    return {"exit": 0, **record}


def restore(
    paths: Paths,
    *,
    confirm: bool,
    backup_dir: Path,
    only: Sequence[str] | None = None,
) -> dict[str, Any]:
    if not confirm:
        raise RefitError("restore writes config/ - pass --confirm")
    manifest = load_json(backup_dir / MANIFEST)
    files = manifest.get("files") or {}
    if not files:
        raise RefitError(f"no backup manifest in {backup_dir}")
    names = [n for n in files if only is None or n in only]
    for name in names:
        src = backup_dir / name
        if sha256_of(src) != files[name]["sha256"]:
            raise RefitError(
                f"backup {src} does not match its manifest - not restoring"
            )
    restored = []
    for name in names:
        target = paths.config_dir / name
        if target.exists() and sha256_of(target) == files[name]["sha256"]:
            continue
        write_bytes_atomic(target, (backup_dir / name).read_bytes())
        if sha256_of(target) != files[name]["sha256"]:
            raise RefitError(f"restored {target} does not match the manifest")
        restored.append(name)
    say(
        f"restore from {backup_dir}: {len(restored)} file(s) rewritten, "
        f"{len(names) - len(restored)} already identical"
    )
    return {"exit": 0, "restored": restored}


# --------------------------------------------------------------------------
# frozen clock for the replay
# --------------------------------------------------------------------------


def run_frozen(at: str, argv: list[str]) -> int:
    """Run one stage script with bet.sofa.timeutil.now fixed at `at`.

    A replay of a past day at today's clock refuses every leg (kickoff passed,
    price older than 45 min); at the real build's clock it answers the
    question asked - what would the new files have printed that day. Patched
    before the script imports anything, so `from ... import now` binds it too.
    """
    from bet.sofa import timeutil

    fixed = datetime.fromisoformat(at.replace("Z", "+00:00"))
    if fixed.tzinfo is None:
        fixed = fixed.replace(tzinfo=UTC)
    setattr(timeutil, "now", lambda: fixed)
    script = argv[0]
    sys.argv = list(argv)
    try:
        runpy.run_path(
            str(_REPO / script) if not Path(script).is_absolute() else script,
            run_name="__main__",
        )
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 1)
    return 0


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--date",
        default=None,
        help="refit label (UTC date): backup_<date>, data/refit_<date>",
    )
    parser.add_argument("--config-dir", default=str(REPO_CONFIG_DIR))
    parser.add_argument("--db-path", default=None)
    parser.add_argument(
        "--runs-dir",
        default=None,
        help="the REAL runs dir the replay reads (never written)",
    )
    parser.add_argument(
        "--scratch",
        default=None,
        help="default data/refit_<date>/ (never under runs/ or config/)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    b = sub.add_parser("backup", help="config/*.json (+ --db) with a sha256 manifest")
    b.add_argument(
        "--db", default=None, help="also copy the DB (+wal/shm) to this path"
    )

    r = sub.add_parser("rebuild-cache-rows", help="LONG: re-run the cache replay rows")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--confirm", action="store_true")
    r.add_argument("--chunk", type=int, default=500_000)
    r.add_argument("--without-db-backup", action="store_true",
                   help="run without today's `backup --db` (the delete is then "
                   "not undoable)")
    r.add_argument("--allow-other-holders", action="store_true",
                   help="run while other processes have the DB open")
    r.add_argument(
        "--calibrate-out",
        default=None,
        help="calibrate_from_cache --out (inspection curve; never config/)",
    )
    r.add_argument(
        "--with-halves", action="store_true",
        help="replay the football per-half markets too (calibrate_from_cache "
        "--halves include; an operator decision - see its help)",
    )
    r.add_argument(
        "--player-starts-only", action="store_true",
        help="replay the football player markets on starts only "
        "(calibrate_from_cache --player-starts-only; "
        "epochs.PLAYER_STARTS_ONLY_FROM_UTC)",
    )
    r.add_argument(
        "--derived", default="",
        help="football bases whose both_over_ / most_ / handicap_ joints are "
        "replayed (calibrate_from_cache --derived, e.g. goals,corners)",
    )
    r.add_argument(
        "--count-dispersion", action="store_true",
        help="replay the football counts with the dispersion fitted on the "
        "history (calibrate_from_cache --count-dispersion; "
        "epochs.COUNT_DISPERSION_FROM_UTC - needs config/"
        "sofa_count_dispersion.json from fit_count_dispersion.py)",
    )
    r.add_argument(
        "--cards-correlation", action="store_true",
        help="replay the football cards joints with the sides correlated "
        "(calibrate_from_cache --cards-correlation; epochs."
        "CARDS_CORRELATION_FROM_UTC; needs --derived with cards_points)",
    )
    r.add_argument(
        "--tennis-scoped-table", action="store_true",
        help="replay the tennis rating with the neighbour table cut by tier x "
        "gender and the V5 start (calibrate_from_cache --tennis-scoped-table; "
        "epochs.TENNIS_SCOPED_TABLE_FROM_UTC - needs the V5 "
        "tennis_rating.json from fit_tennis_rating.py --tier-start in the "
        "refit's config dir; limitation: the tier_start offsets are fitted "
        "from the players' Elo at the cut and applied to every replayed "
        "earlier match - an in-sample look-ahead like the coefficients)",
    )
    r.add_argument(
        "--per-market-k", action="store_true",
        help="replay the football centres with the K of their own market "
        "(calibrate_from_cache --per-market-k; epochs.PER_MARKET_K_FROM_UTC; "
        "needs K_CENTRE.by_market in the config dir's "
        "sofa_engine_constants.json)",
    )
    r.add_argument(
        "--no-tennis-rating", action="store_true",
        help="replay the tennis games rows with the sample estimator, as "
        "before 2026-10-07 (calibrate_from_cache --tennis-rating skip)",
    )
    r.add_argument(
        "--football-rating", action="store_true",
        help="audit 2026-10-13 A6: replay the football centres with the "
        "rating as of each match blended at W_FOOTBALL_RATING, as SHEET "
        "prices them (calibrate_from_cache --football-rating)",
    )
    r.add_argument(
        "--rated-scope", action="store_true",
        help="with --football-rating: epochs.FOOTBALL_RATED_SCOPE (audit B2; "
        "calibrate_from_cache --rated-scope)",
    )
    r.add_argument(
        "--venue-prior", action="store_true",
        help="with --football-rating: epochs.FOOTBALL_VENUE_PRIOR (audit B2; "
        "calibrate_from_cache --venue-prior)",
    )
    r.add_argument(
        "--game-state", action="store_true",
        help="with --football-rating: epochs.GAME_STATE (audit B1; "
        "calibrate_from_cache --game-state; needs sofa_game_state.json in the "
        "refit's config dir)",
    )
    r.add_argument(
        "--goals-stretch", action="store_true",
        help="with --football-rating: epochs.FOOTBALL_GOALS_STRETCH "
        "(calibrate_from_cache --goals-stretch; needs sofa_goals_stretch.json "
        "in the refit's config dir)",
    )
    r.add_argument(
        "--count-stretch", action="store_true",
        help="with --football-rating: epochs.FOOTBALL_COUNT_STRETCH "
        "(calibrate_from_cache --count-stretch; needs sofa_count_stretch.json "
        "in the refit's config dir)",
    )
    r.add_argument(
        "--player-stretch", action="store_true",
        help="with --football-rating: epochs.FOOTBALL_PLAYER_STRETCH "
        "(calibrate_from_cache --player-stretch; needs "
        "sofa_player_stretch.json in the refit's config dir)",
    )
    r.add_argument(
        "--closeness-stretch", action="store_true",
        help="with --football-rating: epochs.FOOTBALL_CLOSENESS_STRETCH "
        "(calibrate_from_cache --closeness-stretch; needs "
        "sofa_closeness_stretch.json in the refit's config dir). A refit "
        "after the switch is on should carry it",
    )
    r.add_argument(
        "--cards-closeness-off", action="store_true",
        help="with --closeness-stretch: epochs.CARDS_CLOSENESS_OFF - the cards "
        "markets out of the closeness term (calibrate_from_cache "
        "--cards-closeness-off). A refit after the switch is on must carry it",
    )
    r.add_argument(
        "--football-sample-window", action="store_true",
        help="epochs.FOOTBALL_SAMPLE_WINDOW (calibrate_from_cache "
        "--football-sample-window; reads sofa_football_sample_window.json of "
        "the refit's config dir). A refit after the switch is on should "
        "carry it",
    )
    r.add_argument(
        "--tennis-games-decider", action="store_true",
        help="epochs.TENNIS_GAMES_DECIDER_FORMAT (calibrate_from_cache "
        "--tennis-games-decider). A refit after the switch is on should "
        "carry it",
    )
    r.add_argument(
        "--player-centre-shrink", action="store_true",
        help="epochs.PLAYER_CENTRE_SHRINK (calibrate_from_cache "
        "--player-centre-shrink). A refit after the switch is on should "
        "carry it",
    )
    r.add_argument(
        "--referee", action="store_true",
        help="with --football-rating: epochs.FOOTBALL_REFEREE "
        "(calibrate_from_cache --referee; needs sofa_referee_effect.json in "
        "the refit's config dir). A refit after the switch is on should "
        "carry it",
    )
    r.add_argument(
        "--player-share", action="store_true",
        help="with --football-rating: epochs.FOOTBALL_PLAYER_SHARE "
        "(calibrate_from_cache --player-share; needs sofa_player_share.json "
        "in the refit's config dir). A refit after the switch is on should "
        "carry it",
    )
    r.add_argument(
        "--tennis-score-winner", action="store_true",
        help="epochs.TENNIS_RATING_SCORE_WINNER, audit 2026-10-23 P14 "
        "(calibrate_from_cache --tennis-score-winner)",
    )
    r.add_argument(
        "--sample-conflict-cut", action="store_true",
        help="epochs.SAMPLE_CONFLICT_CUT, audit 2026-10-23 P1 "
        "(calibrate_from_cache --sample-conflict-cut)",
    )
    r.add_argument(
        "--form-table", action="store_true",
        help="with --football-rating: epochs.FOOTBALL_FORM_TABLE (the goals "
        "step x1.25 and the season table; calibrate_from_cache --form-table)",
    )
    r.add_argument(
        "--form-table-per-family", action="store_true",
        help="with --football-rating: FOOTBALL_FORM_TABLE as SHEET prices it "
        "from 2026-11-07 (calibrate_from_cache --form-table-per-family)",
    )
    r.add_argument(
        "--player-coverage", action="store_true",
        help="epochs.FOOTBALL_PLAYER_COVERAGE (calibrate_from_cache "
        "--player-coverage: a footballer thin in the newest sample_n is "
        "sampled over the newest samples.PLAYER_WIDE_SAMPLE_N). A refit "
        "after the switch is on should carry it",
    )
    r.add_argument(
        "--awarded-excluded", action="store_true",
        help="epochs.AWARDED_EXCLUDED (calibrate_from_cache "
        "--awarded-excluded: football results awarded at the table out of "
        "the replay). Needed by an install while the switch is on",
    )
    r.add_argument(
        "--rating-weight", action="store_true",
        help="with --football-rating: epochs.FOOTBALL_RATING_WEIGHT (audit "
        "B14; calibrate_from_cache --rating-weight; needs sofa_rating_weight."
        "json in the refit's config dir)",
    )
    r.add_argument(
        "--season-phase", action="store_true",
        help="with --football-rating: epochs.SEASON_PHASE (audit C1; "
        "calibrate_from_cache --season-phase; needs sofa_season_phase.json in "
        "the refit's config dir)",
    )
    r.add_argument(
        "--opponent-correction", action="store_true",
        help="with --football-rating: epochs.SAMPLE_OPPONENT_CORRECTION "
        "(audit B15 / A5; calibrate_from_cache --opponent-correction): the "
        "football samples rescaled to a neutral opponent and the match's "
        "domain through the replayed rating book",
    )
    r.add_argument(
        "--tennis-set-ratings", action="store_true",
        help="audit 2026-10-13 B5: replay the tennis per-set games and "
        "sets_total priced off the rating's neighbours (calibrate_from_cache "
        "--tennis-set-ratings; epochs.TENNIS_SET_RATING_PRICES_FROM_UTC)",
    )

    r.add_argument(
        "--cup-strength", action="store_true",
        help="with --football-rating: epochs.FOOTBALL_CUP_STRENGTH "
        "(calibrate_from_cache --cup-strength; needs sofa_cup_strength.json "
        "in the refit's config dir)",
    )

    r.add_argument(
        "--sample-cup-strength", action="store_true",
        help="with --opponent-correction --cup-strength: epochs."
        "SAMPLE_CUP_STRENGTH (calibrate_from_cache --sample-cup-strength)",
    )

    r.add_argument(
        "--tennis-sample-scope", action="store_true",
        help="a tennis side's sample scoped as SAMPLES scopes it - format and "
        "surface (calibrate_from_cache --tennis-sample-scope)",
    )
    r.add_argument(
        "--tennis-aces-opponent", action="store_true",
        help="epochs.TENNIS_ACES_OPPONENT: tennis aces centres x the "
        "returner's factor (calibrate_from_cache --tennis-aces-opponent)",
    )
    r.add_argument(
        "--tennis-serve-markets", action="store_true",
        help="replay the tennis per-set aces / double faults and aces + "
        "double faults (calibrate_from_cache --tennis-serve-markets)",
    )

    f = sub.add_parser("fit", help="fit_constants + fit_confidence into scratch")
    f.add_argument("--force", action="store_true")

    c = sub.add_parser("compare", help="old vs new report + coupon replay")
    c.add_argument("--days", nargs="*", default=None)
    c.add_argument("--with-sheet", action="store_true")
    c.add_argument("--no-replay", action="store_true")

    i = sub.add_parser("install", help="scratch config -> config/, then tests/sofa")
    i.add_argument("--confirm", action="store_true")
    i.add_argument("--backup", default=None)
    i.add_argument("--count-dispersion", action="store_true",
                   help="also install the staged sofa_count_dispersion.json "
                   "(refused if absent)")
    i.add_argument("--tennis-rating", action="store_true",
                   help="also install the staged tennis_rating.json "
                   "(refused if absent)")
    i.add_argument("--per-market-k", action="store_true",
                   help="require K_CENTRE.by_market.football in the staged "
                   "engine constants (installed with them)")
    i.add_argument("--allow-missing-replay-flag", action="append", default=[],
                   metavar="FLAG",
                   help="install although a replayable switch on for the day "
                   "after the install (REPLAYABLE_SWITCHES: --closeness-stretch, "
                   "--player-coverage) was not replayed; repeat per flag, "
                   "e.g. --allow-missing-replay-flag=--player-coverage")

    s = sub.add_parser("restore", help="config/ back from a backup dir")
    s.add_argument("--confirm", action="store_true")
    s.add_argument("--backup", required=True)

    a = sub.add_parser("all-prep", help="backup, [rebuild-cache-rows], fit, compare")
    a.add_argument("--db", default=None)
    a.add_argument("--with-cache-rows", action="store_true")
    a.add_argument("--confirm", action="store_true")
    a.add_argument("--force", action="store_true")
    a.add_argument("--days", nargs="*", default=None)
    a.add_argument("--with-sheet", action="store_true")

    z = sub.add_parser("_frozen", help=argparse.SUPPRESS)
    z.add_argument("--at", required=True)
    z.add_argument("argv", nargs=argparse.REMAINDER)
    return parser


def resolve_paths(args: argparse.Namespace) -> Paths:
    date = args.date or utc_today()
    env = SofaConfig.from_env()

    def repo_rel(raw: str) -> Path:
        p = Path(raw)
        return p if p.is_absolute() else _REPO / p

    # The refit reads the real days (settled rows' replay, the printed player
    # ladder). A SOFA_RUNS_DIR left pointing at a scratch rebuild would fit on
    # a partial ladder and say OK, so anything but runs/sofa must be asked
    # for by name (review 2026-10-03).
    if args.db_path is None:
        resolved_db = repo_rel(env.db_path).resolve()
        if resolved_db != (_REPO / "data" / "sofa.db").resolve():
            raise RefitError(
                f"SOFA_DB_PATH resolves to {resolved_db}, not data/sofa.db - "
                "unset it or pass --db-path explicitly"
            )
    if args.runs_dir is None:
        resolved = repo_rel(env.runs_dir).resolve()
        if resolved != (_REPO / "runs" / "sofa").resolve():
            raise RefitError(
                f"SOFA_RUNS_DIR resolves to {resolved}, not runs/sofa - unset it "
                "or pass --runs-dir explicitly"
            )

    return Paths(
        config_dir=repo_rel(args.config_dir),
        db_path=repo_rel(args.db_path or env.db_path),
        runs_dir=repo_rel(args.runs_dir or env.runs_dir),
        scratch=repo_rel(args.scratch or f"data/refit_{date}"),
        date=date,
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "_frozen":
        rest = (
            [a for a in args.argv if a != "--"]
            if args.argv[:1] == ["--"]
            else args.argv
        )
        return run_frozen(args.at, list(rest))
    if os.environ.get("SOFA_CONFIG_DIR"):
        say(
            f"note: SOFA_CONFIG_DIR={os.environ['SOFA_CONFIG_DIR']} is ignored here; "
            "the live config is --config-dir and children get it set explicitly"
        )
    try:
        paths = resolve_paths(args)
        if args.command == "backup":
            return int(backup(paths, Path(args.db) if args.db else None)["exit"])
        if args.command == "rebuild-cache-rows":
            return int(
                rebuild_cache_rows(
                    paths,
                    dry_run=args.dry_run,
                    confirm=args.confirm,
                    chunk=args.chunk,
                    calibrate_out=Path(args.calibrate_out)
                    if args.calibrate_out
                    else None,
                    require_db_backup=not args.without_db_backup,
                    allow_other_holders=args.allow_other_holders,
                    halves=args.with_halves,
                    derived=args.derived,
                    tennis_rating=not args.no_tennis_rating,
                    count_dispersion=args.count_dispersion,
                    cards_correlation=args.cards_correlation,
                    per_market_k=args.per_market_k,
                    tennis_scoped_table=args.tennis_scoped_table,
                    football_rating=args.football_rating,
                    rated_scope=args.rated_scope,
                    venue_prior=args.venue_prior,
                    game_state=args.game_state,
                    rating_weight=args.rating_weight,
                    season_phase=args.season_phase,
                    opponent_correction=args.opponent_correction,
                    tennis_set_ratings=args.tennis_set_ratings,
                    player_starts_only=args.player_starts_only,
                    cup_strength=args.cup_strength,
                    sample_cup_strength=args.sample_cup_strength,
                    tennis_sample_scope=args.tennis_sample_scope,
                    goals_stretch=args.goals_stretch,
                    count_stretch=args.count_stretch,
                    player_stretch=args.player_stretch,
                    tennis_aces_opponent=args.tennis_aces_opponent,
                    tennis_serve_markets=args.tennis_serve_markets,
                    closeness_stretch=args.closeness_stretch,
                    player_coverage=args.player_coverage,
                    awarded_excluded=args.awarded_excluded,
                    referee=args.referee,
                    player_share=args.player_share,
                    tennis_score_winner=args.tennis_score_winner,
                    sample_conflict_cut=args.sample_conflict_cut,
                    form_table=args.form_table,
                    form_table_per_family=args.form_table_per_family,
                    cards_closeness_off=args.cards_closeness_off,
                    football_sample_window=args.football_sample_window,
                    tennis_games_decider=args.tennis_games_decider,
                    player_centre_shrink=args.player_centre_shrink,
                )["exit"]
            )
        if args.command == "fit":
            return int(fit(paths, force=args.force)["exit"])
        if args.command == "compare":
            return int(
                compare(
                    paths,
                    days=args.days,
                    with_sheet=args.with_sheet,
                    replay=not args.no_replay,
                )["exit"]
            )
        if args.command == "install":
            return int(
                install(
                    paths,
                    confirm=args.confirm,
                    backup_dir=Path(args.backup) if args.backup else None,
                    count_dispersion=args.count_dispersion,
                    tennis_rating=args.tennis_rating,
                    per_market_k=args.per_market_k,
                    allow_missing_replay_flags=args.allow_missing_replay_flag,
                )["exit"]
            )
        if args.command == "restore":
            return int(
                restore(paths, confirm=args.confirm, backup_dir=Path(args.backup))[
                    "exit"
                ]
            )
        if args.command == "all-prep":
            worst = int(backup(paths, Path(args.db) if args.db else None)["exit"])
            if args.with_cache_rows:
                rebuild_cache_rows(paths, dry_run=False, confirm=args.confirm)
            else:
                say("SKIPPED rebuild-cache-rows (pass --with-cache-rows --confirm)")
            fit(paths, force=args.force)
            worst = max(
                worst,
                int(compare(paths, days=args.days, with_sheet=args.with_sheet)["exit"]),
            )
            return worst
    except RefitError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr, flush=True)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
