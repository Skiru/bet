#!/usr/bin/env python3
"""Refresh config/sofa_superbet_line_evidence.json between days - one command.

The morning after D-1 is settled (SETTLE, SHADOW_SETTLE, CS2_SETTLE), before
D's first build: the settled Superbet lines of D-1 join the evidence every
leg's confidence is read through (bet.sofa.line_evidence). Three steps:

0. refresh_sport_history.py (bridge): the hockey / basketball / volleyball
   games of the last 14 days that should have ended are asked once and
   indexed, so the score model the rows are priced with knows D-1's results
   (2026-10-12: the history had stopped on 10-04 - bet.sofa.sport_history).
   No bridge or a refusal: the fits run on what is cached, exit 1.
   Then (2026-10-13) backfill_event_stats.py --sport <s> --with-lineups for
   the last STATS_DAYS days of hockey, basketball and volleyball: their
   /statistics and /lineups were fetched only by one-off backfills, so
   October 2026 had none (basketball 4 of 1,519 games) - the box score the
   pace / goalie / player models read. A failure is named and exits 1.
   --dry-run skips both (no bridge, no database write).
1. fit_sport_confidence.py --sport <s> --before <d> --dry-run --rows-out <dir>
   for hockey, basketball, volleyball and CS2, in parallel (~15 min a sport):
   only for its `<sport>_superbet_settled.jsonl` rows (the model's p on every
   settled Superbet line, the model built on the line's own day). --dry-run:
   the installed sport curves are NOT touched - a curve refit is a separate,
   deliberate step (prepare_refit / fit_sport_confidence without --dry-run).
1b. backfill_vb_point_p.py --before <d> while epochs.VB_POINT_MODEL is on for
   <d>: the volleyball rally model's p of every settled Superbet line of its
   markets not priced yet (vb_point_pricer.BACKFILL), which step 2 reads for
   those keys. A failure exits 1 (step 2 then reads the table as it was).
   --dry-run skips it.
1c. backfill_schedule_term_p.py --before <d> while epochs.SCHEDULE_TERM is on
   for <d>: the schedule term's corrected p of every settled Superbet line of
   its keys before the switch not priced yet (schedule_term_evidence.
   BACKFILL), which step 2 reads for those keys (from the switch on the rows'
   own p). A failure exits 1 (step 2 then reads the table as it was).
   --dry-run skips it.
2. fit_line_evidence.py --before <d> --sport-rows-dir <dir>, read against the
   curves the day <d> reads (sport_confidence.calibration_path_for).
3. fit_settleability.py --before <d> --dated (from
   epochs.SETTLEABILITY_DAILY_DATE): the (competition, family) cells whose
   printed legs go ungraded for want of the statistic, refitted on the last
   28 closed days into config/sofa_settleability.<d>.json, the file day <d>
   reads (the list had been fitted once, 10-05; /kupon experiment 11-01).
   It refuses a built day; a failure exits 1 and the day reads the latest
   earlier list. --dry-run skips it.

The rows are kept in data/line_evidence/rows_before_<d> (the evidence file
names that directory, so the fit can be reproduced). A directory is ~1.5 GB,
so after a run without a failure prune_rows deletes the old ones: the
KEEP_ROWS_DIRS newest stay, and every one a file of the repository names
(operator 2026-12-23). When git cannot answer that, nothing is deleted.

Usage:
    PYTHONPATH=src:. .venv/bin/python scripts/sofa/refresh_line_evidence.py \\
        --before <d> [--dry-run] [--skip-sport-rows] [--skip-history]
Exit 0 written, 1 a sport's row fit or the history / statistics step failed
(evidence still written from the others' rows plus the earlier day's rows of
that sport) - an uncaught exception also exits 1 (Python), 2
fit_line_evidence.py failed (no evidence written).
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO), str(_REPO / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa import epochs  # noqa: E402
from bet.sofa.epochs import SETTLEABILITY_DAILY_DATE  # noqa: E402

SPORTS = ("hockey", "basketball", "volleyball", "cs2")
ROWS_ROOT = _REPO / "data" / "line_evidence"


def rows_dir(before: str) -> Path:
    return ROWS_ROOT / f"rows_before_{before}"


def previous_rows(before: str) -> Path | None:
    """The newest earlier rows directory (a sport whose fit fails keeps it)."""
    if not ROWS_ROOT.exists():
        return None
    older = sorted(p for p in ROWS_ROOT.iterdir()
                   if p.is_dir() and p.name.startswith("rows_before_")
                   and p.name < f"rows_before_{before}")
    return older[-1] if older else None


KEEP_ROWS_DIRS = 3
ROWS_DIR_NAME = re.compile(r"rows_before_\d{4}-\d{2}-\d{2}")


def referenced_rows_dirs() -> set[str] | None:
    """The rows directories a tracked or new file of the repository names (a
    measurement's default, a report); None when git could not tell."""
    try:
        got = subprocess.run(
            ["git", "grep", "--untracked", "-hoE",
             "rows_before_[0-9]{4}-[0-9]{2}-[0-9]{2}"],
            cwd=_REPO, capture_output=True, text=True)
    except OSError:
        return None
    if got.returncode not in (0, 1):  # 1 = no match
        return None
    return set(got.stdout.split())


def prune_rows(referenced: set[str] | None) -> list[str]:
    """Delete the rows directories neither among the KEEP_ROWS_DIRS newest nor
    referenced; only real directories named rows_before_<date>."""
    if referenced is None or not ROWS_ROOT.exists():
        return []
    dirs = sorted(p for p in ROWS_ROOT.iterdir()
                  if ROWS_DIR_NAME.fullmatch(p.name)
                  and p.is_dir() and not p.is_symlink())
    gone: list[str] = []
    for path in dirs[:-KEEP_ROWS_DIRS]:
        if path.name in referenced:
            continue
        try:
            shutil.rmtree(path)
        except OSError as exc:  # the evidence is written; space is not its verdict
            print(f"old rows: {path.name} not deleted ({exc})", flush=True)
            continue
        gone.append(path.name)
    return gone


def stash_rows(out: Path, sports: tuple[str, ...] = SPORTS) -> dict[str, Path]:
    """Move this directory's rows of an earlier run aside (`.prev`), so a fit
    that fails can put them back instead of falling to an older day's."""
    kept: dict[str, Path] = {}
    for sport in sports:
        rows = out / f"{sport}_superbet_settled.jsonl"
        if rows.exists():
            kept[sport] = rows.with_suffix(".jsonl.prev")
            rows.replace(kept[sport])
    return kept


def restore_rows(
    out: Path, kept: dict[str, Path], only: tuple[str, ...] | None = None
) -> None:
    for sport, prev in kept.items():
        if only is not None and sport not in only:
            continue
        rows = out / f"{sport}_superbet_settled.jsonl"
        rows.unlink(missing_ok=True)
        prev.replace(rows)


def history_command() -> list[str]:
    return [sys.executable, "scripts/sofa/refresh_sport_history.py",
            "--max-minutes", "12"]


STATS_SPORTS = ("hockey", "basketball", "volleyball")
STATS_DAYS = 7


def stats_commands() -> list[list[str]]:
    """The measured sports' /statistics + /lineups of the last STATS_DAYS
    days (resumable: a game already asked is never asked again)."""
    return [[sys.executable, "scripts/sofa/backfill_event_stats.py", "--sport", s,
             "--days", str(STATS_DAYS), "--with-lineups", "--max-minutes", "6"]
            for s in STATS_SPORTS]


def fit_commands(before: str, out: Path) -> list[list[str]]:
    return [[sys.executable, "scripts/sofa/fit_sport_confidence.py", "--sport", s,
             "--before", before, "--dry-run", "--rows-out", str(out),
             "--out", str(out / f"cal_{s}.json")] for s in SPORTS]


def vb_point_command(before: str) -> list[str]:
    """epochs.VB_POINT_MODEL: the rally model's p of the settled lines."""
    return [sys.executable, "scripts/sofa/backfill_vb_point_p.py", "--before",
            before]


def schedule_term_command(before: str) -> list[str]:
    """epochs.SCHEDULE_TERM: the corrected p of the settled lines."""
    return [sys.executable, "scripts/sofa/backfill_schedule_term_p.py",
            "--before", before]


def schedule_term_step(before: str, dry_run: bool) -> bool:
    """Step 1c runs while epochs.SCHEDULE_TERM is on for the day (never in
    a dry run)."""
    return not dry_run and epochs.schedule_term(before)


def settleability_command(before: str) -> list[str]:
    return [sys.executable, "scripts/sofa/fit_settleability.py", "--before",
            before, "--dated"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--before", required=True,
                    help="the day about to be built (its D-1 must be settled)")
    ap.add_argument("--dry-run", action="store_true",
                    help="fit and print, write no evidence file")
    ap.add_argument("--skip-sport-rows", action="store_true",
                    help="reuse data/line_evidence/rows_before_<d> as it is")
    ap.add_argument("--skip-history", action="store_true",
                    help="do not refresh the sports' game history first")
    args = ap.parse_args()
    out = rows_dir(args.before)
    out.mkdir(parents=True, exist_ok=True)
    failed: list[str] = []
    if not args.skip_sport_rows and not args.skip_history and not args.dry_run:
        hist = subprocess.run(history_command(), cwd=_REPO)
        print(f"sport history: exit {hist.returncode}", flush=True)
        if hist.returncode != 0:
            failed.append("history")
        for cmd in stats_commands():
            done_stats = subprocess.run(cmd, cwd=_REPO)
            print(f"{cmd[3]} statistics: exit {done_stats.returncode}", flush=True)
            if done_stats.returncode != 0:
                failed.append(f"statistics:{cmd[3]}")
    if not args.skip_sport_rows:
        kept = stash_rows(out)  # a file of an earlier run today is not this run's
        logs = {s: (out / f"log_{s}.txt").open("w") for s in SPORTS}
        try:
            procs = [(cmd[3], subprocess.Popen(
                cmd, cwd=_REPO, stdout=logs[cmd[3]], stderr=subprocess.STDOUT))
                for cmd in fit_commands(args.before, out)]
            codes = [(sport, proc.wait()) for sport, proc in procs]
        finally:
            for fh in logs.values():
                fh.close()
        for sport, code in codes:
            rows = out / f"{sport}_superbet_settled.jsonl"
            state = "present" if rows.exists() else "MISSING"
            print(f"{sport}: exit {code}, rows {state}", flush=True)
            if code != 0 or not rows.exists():
                failed.append(sport)
                rows.unlink(missing_ok=True)  # never a partial file
                if sport in kept:  # this run's earlier rows first
                    restore_rows(out, kept, (sport,))
                    print(f"  {sport}: kept this directory's earlier rows", flush=True)
                    continue
                prev = previous_rows(args.before)
                if prev is not None and (prev / rows.name).exists():
                    shutil.copy(prev / rows.name, rows)
                    print(f"  {sport}: kept {prev.name}/{rows.name}", flush=True)
    if not args.dry_run and epochs.vb_point_model(args.before):
        vb = subprocess.run(vb_point_command(args.before), cwd=_REPO)
        print(f"volleyball rally model p: exit {vb.returncode}", flush=True)
        if vb.returncode != 0:
            failed.append("vb_point_p")
    if schedule_term_step(args.before, args.dry_run):
        stp = subprocess.run(schedule_term_command(args.before), cwd=_REPO)
        print(f"schedule term corrected p: exit {stp.returncode}", flush=True)
        if stp.returncode != 0:
            failed.append("schedule_term_p")
    cmd = [sys.executable, "scripts/sofa/fit_line_evidence.py", "--before",
           args.before, "--sport-rows-dir", str(out.relative_to(_REPO))]
    if args.dry_run:
        cmd.append("--dry-run")
    done = subprocess.run(cmd, cwd=_REPO)
    if done.returncode != 0:
        return 2
    if not args.dry_run and args.before >= SETTLEABILITY_DAILY_DATE:
        fit = subprocess.run(settleability_command(args.before), cwd=_REPO)
        print(f"settleability: exit {fit.returncode}", flush=True)
        if fit.returncode != 0:
            failed.append("settleability")
    if not args.dry_run and not failed:
        referenced = referenced_rows_dirs()
        if referenced is None:
            print("old rows: git grep failed, nothing deleted", flush=True)
        gone = prune_rows(referenced)
        print(f"old rows deleted: {', '.join(gone) or 'none'}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
