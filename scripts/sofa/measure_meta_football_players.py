#!/usr/bin/env python3
"""Metadata study (pre-registration docs/sofa/evidence/meta_prereg_2026-12-14.md
s.8.1 F3, s.14 job Q3): football player props after absences.

Q3 - the PLAYER-CENTRE TAPE (``collect``). calibrate_from_cache runs once on
the frozen copy (mode=ro, --no-write) with Track A's team flags
(measure_track_a_residuals.LIVE_FLAGS, as the team tape Q2) and the live
player flags in place of ``--players skip``: ``--players include
--player-starts-only --player-coverage --player-stretch --player-share
--player-centre-shrink`` (epochs PLAYER_STARTS_ONLY 10-12, FOOTBALL_PLAYER_
STRETCH 10-17, FOOTBALL_PLAYER_COVERAGE / _SHARE 10-21, PLAYER_CENTRE_SHRINK
12-08; config/sofa_confidence_calibration.json fitted_from.replay_rules
carries player_stretch - read-only, ruling R26). Taps:

* ``_settle_centred`` (team rows): the hook runs (it is what fills the share
  model's team centres, SHARE_TEAM_CENTRES), then the row's line grid is
  skipped - no team row is made (as Q2);
* ``sheet_predictive_sd`` + ``on_sample`` of ``player_rows_for_event``: every
  priced player sample - his centre (sample mean -> centre shrink -> share
  -> stretch, exactly as the replay prices it), the production predictive
  SD, n, mean, variance and the outcome (outcome to y.pkl only);
* the equivalence check: on every event with ``event_id % CHECK_MOD == 0``
  each SettledRow the replay produced for an F3 market is re-priced from
  the tape (``sheet_count_p_raw`` at the tape's centre / SD, the row's line
  and direction) and compared with the replay's own p_central, n and mean
  (written to ``equivalence.json``; 0 differences required).

The rows the replay makes are dropped after the check (one kept per event
so the replay's summary stays OK); ``played`` is emptied before the player
replay (the team rows are done by then), so the job's peak is the team
replay's.

``live-check`` - descriptive: the tape against the live SETTLE rows of the
copy's ``sofa_settled_row`` (production SHEET's p_central, 10-21..12-08;
tackles from 12-08, the centre-shrink switch), matched by event, market,
subject, line and direction.

``prepare`` - the F3 feature engine (``f3.pkl``): as-of player rates
(totalShots / onTargetScoringAttempt / fouls / totalTackle per 90, shrunk
m = 8 toward the position x competition prior, as F1 / F4), for each side
of each tape match: S = sum of the XI's rates, S_typ = the mean S over the
XIs of the player's last n starts for the team (n = the tape's sample n),
x = log(S_typ / S_today); U = the actual XI, K = the K-XI (K_persist from the
previous match's missingPlayers); placebo donors = earlier team-season
lineup matches (>= 3 back) whose XI differs from the reference XI (K-XI with
no absences) by as many players as today's XI does.

    S=scripts/sofa/measure_meta_football_players.py
    PYTHONPATH=src:. .venv/bin/python $S collect
    PYTHONPATH=src:. .venv/bin/python $S live-check
    PYTHONPATH=src:. .venv/bin/python $S prepare

Nothing under src/, config/ or data/cache is written; no network.
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import math
import pickle
import sqlite3
import subprocess
import sys
import time
from array import array
from collections import defaultdict, deque
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO / "src"), str(_REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from scripts.sofa import measure_meta as mm  # noqa: E402
from scripts.sofa import measure_meta_football as mf  # noqa: E402
from scripts.sofa.measure_meta import (  # noqa: E402
    BaselineRow,
    PlaceboDraw,
    RowKey,
)

OUT = mf.OUT
Q3_DIR = OUT / "q3"
Q3_TAPE = Q3_DIR / "tape.pkl"
Q3_Y = Q3_DIR / "y.pkl"
F3_PKL = OUT / "f3.pkl"
COPY_DB = mf.COPY_DB
HISTORY_CACHE_DIR = OUT / "cache"

F3_MARKETS = (
    "player_shots_for",
    "player_shots_on_target_for",
    "player_fouls_for",
    "player_tackles_for",
)
# market -> (rate name, Q1 column); every one per 90 minutes
F3_STAT: dict[str, tuple[str, str]] = {
    "player_shots_for": ("shot", "totalShots"),
    "player_shots_on_target_for": ("sot", "onTargetScoringAttempt"),
    "player_fouls_for": ("foul", "fouls"),
    "player_tackles_for": ("tackle", "totalTackle"),
}
F3_STATS: dict[str, str] = {s: c for s, c in F3_STAT.values()}
PLAYER_FLAGS = (
    "--player-starts-only",
    "--player-coverage",
    "--player-stretch",
    "--player-share",
    "--player-centre-shrink",
)
TAPE_FROM_TS = int(datetime(2025, 10, 1, tzinfo=UTC).timestamp())
WINDOW_END_TS = mm.END_TS
CHECK_MOD = 7
TAPE_COLUMNS = (
    "ev", "ts", "comp", "team", "opp", "is_home", "player", "market",
    "n", "mean", "var", "centre", "sd", "alpha",
)


def alpha_of(centre: float, sd: float) -> float:
    """NB alpha of the production predictive SD: sd^2 = c + alpha c^2
    (alpha 0 = Poisson when the SD is at or below the Poisson floor)."""
    if not (centre > 0 and math.isfinite(sd)):
        return math.nan
    return max(0.0, (sd * sd - centre) / (centre * centre))


def build_argv(db: str) -> list[str]:
    """calibrate_from_cache's argv: Track A's team flags (the Q2 tape's,
    without --markets, which --players include refuses) with the live
    player flags in place of ``--players skip``."""
    from scripts.sofa import measure_track_a_residuals as mta

    flags = list(mta.LIVE_FLAGS)
    i = flags.index("--players")
    if flags[i + 1] != "skip":
        raise ValueError("Track A flags changed: --players is not skip")
    flags[i : i + 2] = ["--players", "include", *PLAYER_FLAGS]
    return [
        "calibrate_from_cache.py", "--db-path", db, "--no-write", *flags,
        "--derived", ",".join(("corners", "shots_on_target", *mta.JOINT_EXTRA)),
    ]


def live_player_flags() -> dict[str, Any]:
    """The live player switches (bet.sofa.epochs) and the installed
    calibration's replay flags (config read-only, R26): every flag of
    PLAYER_FLAGS must be on in production by the window end."""
    from bet.sofa import epochs

    end = datetime.fromtimestamp(WINDOW_END_TS, UTC)
    switches = {
        "--player-starts-only": epochs.PLAYER_STARTS_ONLY_FROM_UTC,
        "--player-stretch": epochs.FOOTBALL_PLAYER_STRETCH_FROM_UTC,
        "--player-coverage": epochs.FOOTBALL_PLAYER_COVERAGE_FROM_UTC,
        "--player-share": epochs.FOOTBALL_PLAYER_SHARE_FROM_UTC,
        "--player-centre-shrink": epochs.PLAYER_CENTRE_SHRINK_FROM_UTC,
    }
    off = [f for f, at in switches.items() if at is None or at > end]
    if off:
        raise SystemExit(f"player switches not live by the window end: {off}")
    cal = json.loads((_REPO / "config/sofa_confidence_calibration.json").read_text())
    rules = ((cal.get("fitted_from") or {}).get("replay_rules") or {}).get("flags")
    return {
        "epochs": {f: at.isoformat() for f, at in switches.items() if at},
        "installed_replay_rules_player": {
            k: v for k, v in (rules or {}).items() if "player" in k},
        "centre_shrink_markets": {
            k: list(v) for k, v in epochs.PLAYER_CENTRE_SHRINK_MARKETS.items()},
    }


class PlayerTape:
    """Column store of the player tape; outcomes kept apart (y.pkl)."""

    def __init__(self) -> None:
        self.ints: dict[str, array[int]] = {
            k: array("q") for k in ("ev", "ts", "comp", "team", "opp", "is_home",
                                    "player", "market", "n")}
        self.floats: dict[str, array[float]] = {
            k: array("d") for k in ("mean", "var", "centre", "sd", "alpha")}
        self.y: array[float] = array("d")

    def __len__(self) -> int:
        return len(self.ints["ev"])

    def add(self, *, ev: int, ts: int, comp: int, team: int, opp: int,
            is_home: bool, player: int, market: str, n: int, mean: float,
            var: float, centre: float, sd: float, actual: float) -> None:
        if ts >= WINDOW_END_TS:
            raise ValueError(f"row at {ts} is at or after the window end (s.2)")
        for k, v in (("ev", ev), ("ts", ts), ("comp", comp), ("team", team),
                     ("opp", opp), ("is_home", int(is_home)), ("player", player),
                     ("market", F3_MARKETS.index(market)), ("n", n)):
            self.ints[k].append(int(v))
        for k, f in (("mean", mean), ("var", var), ("centre", centre),
                     ("sd", sd), ("alpha", alpha_of(centre, sd))):
            self.floats[k].append(float(f))
        self.y.append(float(actual))

    def columns(self) -> dict[str, np.ndarray]:
        out: dict[str, np.ndarray] = {
            k: np.frombuffer(v, dtype=np.int64).copy() for k, v in self.ints.items()}
        out.update({k: np.frombuffer(v, dtype=np.float64).copy()
                    for k, v in self.floats.items()})
        return out


@dataclass
class Sampled:
    """One priced player sample as the tap saw it."""

    is_home: bool
    name: str
    market: str
    n: int
    mean: float
    var: float
    centre: float
    sd: float


@dataclass
class EquivalenceLog:
    events: int = 0
    rows: int = 0
    differing: int = 0
    missing_sample: int = 0
    examples: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"events_checked": self.events, "rows_compared": self.rows,
                "rows_differing": self.differing,
                "rows_without_tape_sample": self.missing_sample,
                "ok": self.rows >= 1000 and self.differing == 0
                and self.missing_sample == 0,
                "examples": self.examples[:20]}


def compare_rows(
    produced: Iterable[Any],
    sampled: Mapping[tuple[str, str], Sampled],
    price: Callable[..., float],
    boundary: Callable[..., float],
    log: EquivalenceLog,
) -> None:
    """Every produced F3 row against the tape: p_central re-priced from the
    tape's centre / SD (``price(market, centre, sd, boundary, direction)``,
    rounded to 6 like the replay), n and the rounded mean."""
    for r in produced:
        if r.market not in F3_MARKETS:
            continue
        s = sampled.get((str(r.subject), str(r.market)))
        if s is None:
            log.missing_sample += 1
            continue
        log.rows += 1
        p = round(price(r.market, s.centre, s.sd,
                        boundary(r.line, r.direction), r.direction), 6)
        same = (p == r.p_central and s.n == r.sample_size
                and round(s.mean, 4) == r.sample_mean)
        if not same:
            log.differing += 1
            log.examples.append({
                "event": int(r.event_id), "subject": str(r.subject),
                "market": r.market, "line": r.line, "direction": r.direction,
                "p_replay": r.p_central, "p_tape": p, "n": [r.sample_size, s.n],
                "mean": [r.sample_mean, round(s.mean, 4)]})


def _name_ids(conn: sqlite3.Connection, event_id: int) -> dict[tuple[bool, str], int]:
    """(is_home, normalised name) -> Sofascore player id of a match's squads
    (players.squad_statistics, the replay's own name key)."""
    from bet.sofa.players import PLAYER_ID_KEY, squad_statistics

    row = conn.execute(
        "SELECT lineups_json FROM sofa_event_stats WHERE sofascore_event_id = ?",
        (event_id,)).fetchone()
    lineups = json.loads(row[0]) if row and row[0] else None
    out: dict[tuple[bool, str], int] = {}
    for h in (True, False):
        squad = squad_statistics(lineups, is_home=h, player_id=True) or {}
        for name, st in squad.items():
            pid = st.get(PLAYER_ID_KEY)
            if isinstance(pid, int):
                out[(h, name)] = pid
    return out


def install_player_taps(cfc: Any, conn: sqlite3.Connection, tape: PlayerTape,
                        eq: EquivalenceLog, check_mod: int = CHECK_MOD) -> None:
    """Patch calibrate_from_cache's player path: ``sheet_predictive_sd``
    records the last priced sample's centre / SD, ``player_rows_for_event``
    hands an ``on_sample`` that writes the tape row (player id from the
    match's squads), checks the produced rows of every CHECK_MOD-th event
    against the tape and returns one row per event (the rest dropped)."""
    last: dict[str, Any] = {}
    orig_psd = getattr(cfc, "sheet_predictive_sd")
    orig_pre = cfc.player_rows_for_event

    def psd_tap(metric: str, sport: Any, mean: float, variance: float, n: int,
                centre: float, *a: Any, **kw: Any) -> float:
        sd = float(orig_psd(metric, sport, mean, variance, n, centre, *a, **kw))
        last.clear()
        last.update(metric=metric, mean=mean, var=variance, n=n, centre=centre,
                    sd=sd)
        return sd

    def pre_tap(event: dict[str, Any], target: Any, history: Any, ladder: Any,
                min_sample: int, counts: Any = None, **kw: Any) -> list[Any]:
        eid = int(event["id"])
        ts = int(event.get("startTimestamp") or 0)
        keep = TAPE_FROM_TS <= ts < WINDOW_END_TS
        if not keep:
            return list(orig_pre(event, target, history, ladder, min_sample,
                                 counts, **kw))[:1]
        ids = _name_ids(conn, eid)
        home = int(((event.get("homeTeam") or {}).get("id")) or 0)
        away = int(((event.get("awayTeam") or {}).get("id")) or 0)
        comp = int(getattr(cfc, "_competition_id")(event) or 0)
        sampled: dict[tuple[str, str], Sampled] = {}
        user = kw.get("on_sample")

        def on_sample(ev: dict[str, Any], is_home: bool, name: str, metric: str,
                      mean: float, n: int, actual: float) -> None:
            if user is not None:
                user(ev, is_home, name, metric, mean, n, actual)
            if metric not in F3_MARKETS:
                return
            if last.get("metric") != metric or last.get("mean") != mean or \
                    last.get("n") != n:
                raise RuntimeError(f"tap out of step at {eid} {name} {metric}")
            s = Sampled(is_home, name, metric, n, mean, float(last["var"]),
                        float(last["centre"]), float(last["sd"]))
            sampled[(name, metric)] = s
            tape.add(ev=eid, ts=ts, comp=comp, team=home if is_home else away,
                     opp=away if is_home else home, is_home=is_home,
                     player=ids.get((is_home, name), -1), market=metric, n=n,
                     mean=mean, var=s.var, centre=s.centre, sd=s.sd,
                     actual=float(actual))

        kw["on_sample"] = on_sample
        produced = list(orig_pre(event, target, history, ladder, min_sample,
                                 counts, **kw))
        if eid % check_mod == 0:
            eq.events += 1
            compare_rows(produced, sampled, getattr(cfc, "sheet_count_p_raw"),
                         getattr(cfc, "winning_boundary"), eq)
        return produced[:1]

    setattr(cfc, "sheet_predictive_sd", psd_tap)
    setattr(cfc, "player_rows_for_event", pre_tap)


def _git_state() -> dict[str, Any]:
    def run(*cmd: str) -> str:
        try:
            return subprocess.run(cmd, cwd=_REPO, capture_output=True, text=True,
                                  check=False).stdout.strip()
        except OSError:
            return ""

    files = ("scripts/sofa/calibrate_from_cache.py",
             "scripts/sofa/measure_meta_football_players.py")
    return {"head": run("git", "rev-parse", "HEAD"),
            "md5": {f: hashlib.md5((_REPO / f).read_bytes()).hexdigest()
                    for f in files}}


def cmd_collect(db: Path, out_dir: Path, cache_dir: Path) -> int:
    from scripts.sofa import calibrate_from_cache as cfc
    from scripts.sofa import measure_track_a_residuals as mta

    db = db.resolve()
    if db == (_REPO / "data" / "sofa.db").resolve():
        raise SystemExit("the live data/sofa.db is never read here (s.2)")
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    flags_meta = live_player_flags()
    tape = PlayerTape()
    eq = EquivalenceLog()
    held: dict[str, Any] = {"played": None}
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only = 1")

    orig_load_cache = cfc.load_cache
    orig_load_hist = getattr(cfc, "load_football_history")
    orig_settle = cfc._settle_centred
    orig_replay_players = cfc.replay_players

    def load_cache_ro(*a: Any, **kw: Any) -> Any:
        kw["read_only"] = True
        played = orig_load_cache(*a, **kw)
        held["played"] = played
        return played

    def load_hist_scratch(db_path: Any, _cache: Any = None) -> Any:
        return orig_load_hist(db_path, cache_dir)

    class _TappedError(Exception):
        pass

    def settle_tap(match: Any, market: str, subject: str, actual: float,
                   sample: list[float], baselines: Any, engine_constants: Any,
                   rating_p: Any = None, centre_hook: Any = None,
                   window: Any = None, recounted: Any = None,
                   decider: Any = None) -> list[Any]:
        def hook(c: float) -> float:
            if centre_hook is not None:
                centre_hook(c)  # fills SHARE_TEAM_CENTRES (the share model)
            raise _TappedError

        try:
            orig_settle(match, market, subject, actual, sample, baselines,
                        engine_constants, rating_p, hook, window=window,
                        recounted=recounted, decider=decider)
        except _TappedError:
            pass
        return []

    def replay_players_tap(*a: Any, **kw: Any) -> Any:
        played = held["played"]
        if isinstance(played, list):
            played.clear()  # the team rows are done: free the match list
        gc.collect()
        return orig_replay_players(*a, **kw)


    cfc.load_cache = load_cache_ro
    setattr(cfc, "load_football_history", load_hist_scratch)
    setattr(cfc, "_settle_centred", settle_tap)
    install_player_taps(cfc, conn, tape, eq)
    setattr(cfc, "replay_players", replay_players_tap)
    cfc.football_joint_rows = lambda *_a, **_kw: iter(())
    cfc.JOINT_BASES = frozenset({*cfc.JOINT_BASES, *mta.JOINT_EXTRA})
    argv = build_argv(str(db))
    sys.argv = argv
    t0 = time.time()
    code = cfc.main()
    dt = time.time() - t0
    cols = tape.columns()
    with (out_dir / "tape.pkl").open("wb") as fh:
        pickle.dump({"columns": TAPE_COLUMNS, "markets": F3_MARKETS, "data": cols},
                    fh, protocol=pickle.HIGHEST_PROTOCOL)
    with (out_dir / "y.pkl").open("wb") as fh:
        pickle.dump({"y": np.frombuffer(tape.y, dtype=np.float64).copy()}, fh,
                    protocol=pickle.HIGHEST_PROTOCOL)
    equivalence = eq.as_dict()
    (out_dir / "equivalence.json").write_text(json.dumps(equivalence, indent=1))
    meta = {
        "argv": argv, "replay_exit": code, "seconds": round(dt, 1),
        "tape_rows": len(tape),
        "rows_by_market": {m: int((cols["market"] == i).sum())
                           for i, m in enumerate(F3_MARKETS)},
        "rows_without_player_id": int((cols["player"] < 0).sum()),
        "matches": int(len(np.unique(cols["ev"]))),
        "player_flags": flags_meta, "equivalence": {
            k: v for k, v in equivalence.items() if k != "examples"},
        "code": _git_state(), "db": str(db), "history_cache_dir": str(cache_dir),
        "written_at_utc": datetime.now(UTC).isoformat(timespec="seconds")}
    (out_dir / "collect_meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta)[:3000], file=sys.stderr)
    return 0 if code in (0, 1) and equivalence["ok"] else 2


def cmd_smoke(db: Path, out_dir: Path, day: str) -> int:
    """A short check of the player taps before the long job: the player
    replay alone (build_player_rows with starts-only, coverage and the centre
    shrink; no share / stretch - they need the team replay) on one day's
    Q1 matches, every event's rows compared with the tape (0 differences).
    Writes ``smoke.json`` only."""
    from bet.sofa import epochs
    from bet.sofa.config import SofaConfig
    from scripts.sofa import calibrate_from_cache as cfc

    db = db.resolve()
    if db == (_REPO / "data" / "sofa.db").resolve():
        raise SystemExit("the live data/sofa.db is never read here (s.2)")
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = int(datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp())
    ev = mf.load_q1()["events"]
    ids = frozenset(int(e) for e, t in zip(ev["event_id"], ev["ts"], strict=True)
                    if t0 <= int(t) < t0 + mf.DAY)
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    tape = PlayerTape()
    eq = EquivalenceLog()
    install_player_taps(cfc, conn, tape, eq, check_mod=1)
    config = SofaConfig.from_env()
    ladder = cfc.printed_player_ladder(_REPO / "runs" / "sofa")
    _rows, counts = cfc.build_player_rows(
        db, ladder, sample_n=config.sample_n, min_sample=config.min_sample,
        starts_only=True, coverage=True, only_events=ids,
        centre_shrink=epochs.PLAYER_CENTRE_SHRINK_MARKETS)
    res = {"day": day, "events": len(ids), "tape_rows": len(tape),
           "rows_without_player_id": int(sum(1 for v in tape.ints["player"]
                                             if v < 0)),
           "equivalence": eq.as_dict(), "counts": dict(counts)}
    res["ok"] = (eq.rows > 0 and eq.differing == 0 and eq.missing_sample == 0
                 and len(tape) > 0)
    (out_dir / "smoke.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "counts"})[:2000])
    return 0 if res["ok"] else 2


# ---------------------------------------------------------------- live check


def load_q3(tape_dir: Path = Q3_DIR) -> tuple[dict[str, np.ndarray], np.ndarray]:
    with (tape_dir / "tape.pkl").open("rb") as f:
        doc = pickle.load(f)
    with (tape_dir / "y.pkl").open("rb") as f:
        y = np.asarray(pickle.load(f)["y"], dtype=float)
    return doc["data"], y


def cmd_live_check(db: Path, tape_dir: Path) -> dict[str, Any]:
    """Descriptive: tape vs live SETTLE rows (production SHEET p_central) of
    the copy, by event, market, subject (the replay's normalised name vs the
    live subject casefolded), line and direction. Reads no y of the tape."""
    from bet.sofa.engine import sheet_count_p_raw, winning_boundary

    cols, _ = load_q3(tape_dir)
    conn = sqlite3.connect(f"file:{db.resolve()}?mode=ro", uri=True)
    q = ("SELECT sofascore_event_id, market, subject, line, direction, "
         "sample_size, sample_mean, p_central, run_date FROM sofa_settled_row "
         "WHERE run_date >= '2026-10-21' AND run_date <= '2026-12-08' "
         "AND market IN ('player_shots_for','player_shots_on_target_for',"
         "'player_fouls_for','player_tackles_for')")
    live = [r for r in conn.execute(q)
            if r[1] != "player_tackles_for" or r[8] >= "2026-12-08"]
    rows_of: dict[int, dict[tuple[int, int], int]] = defaultdict(dict)
    for i, (e, pl, mk) in enumerate(zip(cols["ev"], cols["player"], cols["market"],
                                        strict=True)):
        rows_of[int(e)][(int(pl), int(mk))] = i
    names: dict[int, dict[str, int]] = {}
    out: dict[str, Any] = {"live_rows": len(live), "matched": 0, "p_equal_1e6": 0,
           "n_equal": 0, "mean_equal": 0, "unmatched_event": 0,
           "unmatched_subject": 0}
    diffs: list[float] = []
    for e, m, subj, line, d, n, mean, p, _rd in live:
        rows = rows_of.get(int(e))
        if not rows:
            out["unmatched_event"] += 1
            continue
        if int(e) not in names:
            names[int(e)] = {name.casefold(): pid
                             for (_h, name), pid in _name_ids(conn, int(e)).items()}
        found = names[int(e)].get(str(subj).casefold())
        j = rows.get((found, F3_MARKETS.index(m))) if found is not None else None
        if j is None:
            out["unmatched_subject"] += 1
            continue
        out["matched"] += 1
        pt = round(sheet_count_p_raw(m, float(cols["centre"][j]),
                                     float(cols["sd"][j]),
                                     winning_boundary(float(line), d), d), 6)
        diffs.append(abs(pt - float(p)))
        out["p_equal_1e6"] += int(abs(pt - float(p)) <= 1e-6)
        out["n_equal"] += int(int(cols["n"][j]) == int(n))
        out["mean_equal"] += int(round(float(cols["mean"][j]), 4) == float(mean))
    if diffs:
        out["p_absdiff_median"] = float(np.median(diffs))
        out["p_absdiff_p95"] = float(np.quantile(diffs, 0.95))
    (tape_dir / "live_check.json").write_text(json.dumps(out, indent=1))
    return out


# ---------------------------------------------------------------- F3 engine


def f3_side_records(q1: Mapping[str, Any]) -> list[mf.SideRec]:
    """mf.SideRec of every Q1 side with the F3 rates' columns in ``values``
    (shot / sot / foul / tackle; nan = gap)."""
    ev = q1["events"]
    meta = {
        int(e): (int(t), int(c), int(s), bool(hr), bool(ar))
        for e, t, c, s, hr, ar in zip(
            ev["event_id"], ev["ts"], ev["competition_id"], ev["season_id"],
            ev["home_reserve"], ev["away_reserve"], strict=True)
    }
    sd = q1["sides"]
    side_meta = {
        (int(e), bool(h)): (int(t), str(f), bool(mk))
        for e, h, t, f, mk in zip(sd["event_id"], sd["is_home"], sd["team_id"],
                                  sd["formation"], sd["has_missing_key"],
                                  strict=True)
    }
    pl = q1["players"]
    by_side: dict[tuple[int, bool], list[int]] = defaultdict(list)
    for i, (e, h) in enumerate(zip(pl["event_id"], pl["is_home"], strict=True)):
        by_side[(int(e), bool(h))].append(i)
    ms = q1["missing"]
    miss: dict[tuple[int, bool], set[int]] = defaultdict(set)
    for e, h, p, ty in zip(ms["event_id"], ms["is_home"], ms["player_id"],
                           ms["type"], strict=True):
        if ty == "missing" and int(p) > 0:
            miss[(int(e), bool(h))].add(int(p))
    out: list[mf.SideRec] = []
    for (e, h), (team, formation, has_key) in side_meta.items():
        if e not in meta:
            continue
        ts, comp, season, hr, ar = meta[e]
        idx = by_side.get((e, h), [])
        st = [i for i in idx if not bool(pl["substitute"][i])]
        out.append(mf.SideRec(
            eid=e, ts=ts, team=team, comp=comp, season=season,
            reserve=hr if h else ar, formation=formation, has_missing_key=has_key,
            starters=[int(pl["player_id"][i]) for i in st],
            pos=[mf.pos_group(pl["position"][i]) for i in st],
            minutes=[float(pl["minutes"][i]) for i in st],
            values={s: [float(pl[c][i]) for i in st] for s, c in F3_STATS.items()},
            saves=[math.nan] * len(st), conceded=[math.nan] * len(st),
            squad=frozenset(int(pl["player_id"][i]) for i in idx),
            missing=frozenset(miss.get((e, h), set()))))
    out.sort(key=lambda r: (r.ts, r.eid, r.team))
    return out


class F3Book(mf.PlayerBook):
    """mf.PlayerBook over the F3 rates (every one per 90 minutes)."""

    @staticmethod
    def contributions(rec: mf.SideRec) -> list[tuple[str, int, int, float, float]]:
        out: list[tuple[str, int, int, float, float]] = []
        for j, pid in enumerate(rec.starters):
            mins = rec.minutes[j]
            if not (math.isfinite(mins) and mins > 0):
                continue
            for s in F3_STATS:
                v = rec.values[s][j]
                if math.isfinite(v):
                    out.append((s, pid, rec.pos[j], v, mins / 90.0))
        return out


@dataclass
class F3Target:
    eid: int
    ts: int
    team: int
    comp: int
    season: int
    players: dict[tuple[int, str], int]  # (player, market) -> tape sample n
    today: mf.SideRec | None


def _sum(book: F3Book, comp: int, stat: str, xi: Sequence[tuple[int, int]]) -> float:
    return float(sum(book.rate(stat, pid, p, comp) for pid, p in xi))


def f3_evaluate(
    book: F3Book,
    tgt: F3Target,
    hist: Sequence[mf.SideRec],
    absent: frozenset[int],
    ksrc: str,
) -> dict[str, Any]:
    """S of today's XI (U), the K-XI (K) and of the placebo pool's XIs, the
    count of players each differs from the reference XI by, and S_typ of
    every tape player of the side - every rate at the book's state (t_b)."""
    kxi = mf.k_xi(hist, absent)
    ref = mf.k_xi(hist, frozenset())
    ref_set = {pid for pid, _ in ref} if ref else None
    u_xi = (
        mf._xi_of(tgt.today)
        if tgt.today is not None and len(tgt.today.starters) == 11
        and sum(1 for p in tgt.today.pos if p == 0) == 1
        else None
    )
    stats = sorted({F3_STAT[m][0] for _, m in tgt.players})

    def diff(xi: Sequence[tuple[int, int]] | None) -> int | None:
        if xi is None or ref_set is None:
            return None
        return len(ref_set - {pid for pid, _ in xi})

    pool = [r for r in hist if r.season == tgt.season and len(r.starters) == 11]
    out: dict[str, Any] = {
        "ksrc": ksrc,
        "prof_U": mf._profiled(book, u_xi) if u_xi else False,
        "prof_K": mf._profiled(book, kxi) if kxi else False,
        "kxi": frozenset(pid for pid, _ in kxi) if kxi else None,
        "c_U": diff(u_xi),
        "c_K": diff(kxi),
        "S_U": {s: _sum(book, tgt.comp, s, u_xi) for s in stats} if u_xi else None,
        "S_K": {s: _sum(book, tgt.comp, s, kxi) for s in stats} if kxi else None,
        "pool": [],
        "typ": {},
    }
    full = [r for r in hist if len(r.starters) == 11]
    memo: dict[tuple[int, str], float] = {}

    def s_of(r: mf.SideRec, stat: str) -> float:
        k = (r.eid, stat)
        if k not in memo:
            memo[k] = _sum(book, tgt.comp, stat, mf._xi_of(r))
        return memo[k]

    out["pool"] = [(r.ts, r.eid, diff(mf._xi_of(r)), {s: s_of(r, s) for s in stats})
                   for r in pool]

    for (pid, market), n in tgt.players.items():
        stat = F3_STAT[market][0]
        his = [r for r in full if pid in r.starters][-n:] if n > 0 else []
        if len(his) < mf.SAMPLE_MIN:
            continue
        vals = [s_of(r, stat) for r in his]
        if min(vals) <= 0:
            continue
        out["typ"][(pid, market)] = float(np.mean(vals))
    return out


def f3_sweep(
    sides: Sequence[mf.SideRec],
    targets: Sequence[F3Target],
    schedules: Mapping[int, Sequence[tuple[int, int]]],
) -> dict[tuple[int, int], dict[str, Any]]:
    """mf.xi_sweep's as-of order: before each target day every lineup match
    starting <= t_b - 3 h enters the book (365 d priors); the studied match's
    own statistics are never read; its starters are U's XI."""
    srt = sorted(sides, key=lambda r: (r.ts, r.eid, r.team))
    order = sorted(targets, key=lambda t: (mf.t_build(t.ts), t.ts, t.eid, t.team))
    book = F3Book()
    team_hist: dict[int, list[mf.SideRec]] = defaultdict(list)
    rec_of = {(r.eid, r.team): r for r in srt}
    window: deque[mf.SideRec] = deque()
    i = 0
    out: dict[tuple[int, int], dict[str, Any]] = {}
    for tgt in order:
        cut = mf.cutoff(tgt.ts)
        while i < len(srt) and srt[i].ts <= cut:
            r = srt[i]
            book.add_player(r)
            book.prior_move(r, +1)
            window.append(r)
            if not r.reserve:
                team_hist[r.team].append(r)
            i += 1
        while window and window[0].ts < cut + mf.CUT_MARGIN_S - mf.YEAR_S:
            book.prior_move(window.popleft(), -1)
        hist = team_hist.get(tgt.team, [])
        x_tgt = mf.XiTarget(tgt.eid, tgt.ts, tgt.team, tgt.comp, tgt.season, {},
                            tgt.today)
        prev = mf._previous(x_tgt, cut, rec_of, schedules.get(tgt.team))
        absent, ksrc = mf.k_persist(prev)
        out[(tgt.eid, tgt.team)] = f3_evaluate(book, tgt, hist, absent, ksrc)
    return out


def f3_targets(
    cols: Mapping[str, np.ndarray],
    sides: Sequence[mf.SideRec],
    q1_events: Mapping[str, np.ndarray],
    start_ts: int,
) -> list[F3Target]:
    """One target per (event, team) of the tape's F3 rows from ``start_ts``
    with a Q1 record (season from Q1's event, today's XI from its side)."""
    season = {int(e): int(s) for e, s in zip(q1_events["event_id"],
                                              q1_events["season_id"], strict=True)}
    today = {(r.eid, r.team): r for r in sides}
    tg: dict[tuple[int, int], F3Target] = {}
    for i in range(len(cols["ev"])):
        ts = int(cols["ts"][i])
        e, team, pid = int(cols["ev"][i]), int(cols["team"][i]), int(cols["player"][i])
        if ts < start_ts or ts >= WINDOW_END_TS or e not in season or pid <= 0:
            continue
        t = tg.get((e, team))
        if t is None:
            t = F3Target(e, ts, team, int(cols["comp"][i]), season[e], {},
                         today.get((e, team)))
            tg[(e, team)] = t
        t.players[(pid, F3_MARKETS[int(cols["market"][i])])] = int(cols["n"][i])
    return list(tg.values())


def prepare(out: Path = F3_PKL) -> dict[str, Any]:
    t0 = time.time()
    cols, _y = load_q3()  # y is not read below
    q1 = mf.load_q1()
    sides = f3_side_records(q1)
    tcols, _mn, _ty = mf.load_tape()
    sch = mf.schedules(tcols, sides)
    del tcols, _ty
    targets = f3_targets(cols, sides, q1["events"], mm.PERIODS["F3"].dev_start)
    feats = f3_sweep(sides, targets, sch)
    with out.open("wb") as f:
        pickle.dump(feats, f, protocol=pickle.HIGHEST_PROTOCOL)
    return {"targets": len(targets), "sides": len(feats),
            "with_typ": sum(len(v["typ"]) for v in feats.values()),
            "seconds": round(time.time() - t0, 1), "out": str(out)}


# ---------------------------------------------------------------- adapter part


def side_x(f: Mapping[str, Any], level: str, pid: int, market: str) -> float | None:
    """x = log(S_typ / S_level) of one player row, or None (no profile, no
    XI, no S_typ)."""
    if not f.get(f"prof_{level}"):
        return None
    s_lvl = f.get(f"S_{level}")
    typ = f["typ"].get((pid, market))
    if s_lvl is None or typ is None:
        return None
    s = s_lvl.get(F3_STAT[market][0])
    if s is None or s <= 0:
        return None
    return math.log(typ / s)


def donor_of(
    f: Mapping[str, Any], level: str, ts: int, eid: int, rng: np.random.Generator
) -> tuple[int, int, dict[str, float]] | None:
    """The placebo donor of one side-match: an earlier team-season lineup
    match (>= 3 back, mm.draw_earlier) whose XI differs from the reference
    XI by as many players as today's XI (U) / the K-XI (K)."""
    c = f.get(f"c_{level}")
    if c is None:
        return None
    pool = [(t, e) for t, e, d, _s in f["pool"] if d == c]
    d = mm.draw_earlier(pool, ts, eid, rng)
    if d is None:
        return None
    sums = next(s for t, e, _d, s in f["pool"] if (t, e) == d)
    return d[0], d[1], sums


class F3Part:
    """The F3 half of FootballAdapter (rows from the Q3 tape)."""

    def __init__(self, adapter: Any,
                 tape: tuple[dict[str, np.ndarray], np.ndarray] | None = None,
                 feats: Mapping[tuple[int, int], Mapping[str, Any]] | None = None,
                 ) -> None:
        self.ad = adapter
        self._tape = tape
        self._feats = feats
        self._rows: list[tuple[BaselineRow, float, int]] | None = None

    @property
    def tape(self) -> tuple[dict[str, np.ndarray], np.ndarray]:
        if self._tape is None:
            if not Q3_TAPE.exists():
                raise RuntimeError("F3: no rows yet - waits for Q3 (q3/tape.pkl)")
            self._tape = load_q3()
        return self._tape

    @property
    def feats(self) -> Mapping[tuple[int, int], Mapping[str, Any]]:
        if self._feats is None:
            with F3_PKL.open("rb") as f:
                self._feats = pickle.load(f)
        return self._feats

    def rows(self) -> list[tuple[BaselineRow, float, int]]:
        """(row, y, team): F3 tape rows of starters of lineup matches (Q1,
        side not reserve) from the development start, finite centre / alpha,
        a known player id."""
        if self._rows is not None:
            return self._rows
        cols, y = self.tape
        ev = self.ad._q1_events()
        reserve: set[tuple[int, int]] = set()
        q1ev: set[int] = set()
        for e, h, a, hr, ar in zip(ev["event_id"], ev["home_id"], ev["away_id"],
                                   ev["home_reserve"], ev["away_reserve"],
                                   strict=True):
            q1ev.add(int(e))
            if hr:
                reserve.add((int(e), int(h)))
            if ar:
                reserve.add((int(e), int(a)))
        start = mm.PERIODS["F3"].dev_start
        out: list[tuple[BaselineRow, float, int]] = []
        for i in range(len(cols["ev"])):
            ts, e = int(cols["ts"][i]), int(cols["ev"][i])
            team, pid = int(cols["team"][i]), int(cols["player"][i])
            c, a = float(cols["centre"][i]), float(cols["alpha"][i])
            if (ts < start or ts >= mm.END_TS or e not in q1ev or pid <= 0
                    or (e, team) in reserve
                    or not (math.isfinite(c) and c > 0 and math.isfinite(a))):
                continue
            side = 0 if int(cols["is_home"][i]) else 1
            out.append((BaselineRow(e, ts, mf.t_build(ts), int(cols["comp"][i]),
                                    F3_MARKETS[int(cols["market"][i])], pid, side,
                                    c, a, int(cols["n"][i]), team),
                        float(y[i]), team))
        self._rows = out
        return out

    def baseline_rows(self) -> list[BaselineRow]:
        return [r for r, _, _ in self.rows()]

    def outcomes(self) -> dict[RowKey, float]:
        return {r.key: y for r, y, _ in self.rows() if math.isfinite(y)}

    def clusters(self) -> dict[int, tuple[tuple[int, ...], ...]]:
        cols, _ = self.tape
        out: dict[int, list[tuple[int, ...]]] = {}
        for i in range(len(cols["ev"])):
            e = int(cols["ev"][i])
            h = int(cols["is_home"][i])
            team, opp = int(cols["team"][i]), int(cols["opp"][i])
            out[e] = [(team,), (opp,)] if h else [(opp,), (team,)]
        keep = {r.event_id for r, _, _ in self.rows()}
        return {e: tuple(v) for e, v in out.items() if e in keep}

    def strata(self, base: Mapping[str, Mapping[RowKey, str]]
               ) -> dict[str, Mapping[RowKey, str]]:
        out = dict(base)
        ksrc: dict[RowKey, str] = {}
        miss: dict[RowKey, str] = {}
        for r, _, team in self.rows():
            f = self.feats.get((r.event_id, team))
            if f is None:
                continue
            ksrc[r.key] = str(f["ksrc"])
            if f["kxi"] is not None:
                miss[r.key] = "k_xi_miss" if r.subject not in f["kxi"] else "in_k_xi"
        out["k_absence_source"] = ksrc
        out["k_xi_miss"] = miss
        return out

    def feature_rows(self, level: str) -> dict[RowKey, tuple[float, ...]]:
        out: dict[RowKey, tuple[float, ...]] = {}
        for r, _, team in self.rows():
            f = self.feats.get((r.event_id, team))
            if f is None:
                continue
            x = side_x(f, level, r.subject, r.market)
            if x is not None:
                out[r.key] = (x,)
        return out

    def placebo_draw(self, level: str, seed: int) -> dict[RowKey, PlaceboDraw]:
        """One donor per side-match (every player row of the side shares it):
        x = log(S_typ / S of the donor's XI at today's rates)."""
        feats = self.feature_rows(level)
        donors: dict[tuple[int, int], tuple[int, int, dict[str, float]] | None] = {}
        out: dict[RowKey, PlaceboDraw] = {}
        for r, _, team in self.rows():
            if r.key not in feats:
                continue
            f = self.feats[(r.event_id, team)]
            sk = (r.event_id, team)
            if sk not in donors:
                rng = np.random.default_rng(
                    [seed, 3, r.event_id % (1 << 31), team % (1 << 31)])
                donors[sk] = donor_of(f, level, r.ts, r.event_id, rng)
            d = donors[sk]
            if d is None:
                continue
            s = d[2].get(F3_STAT[r.market][0])
            typ = f["typ"].get((r.subject, r.market))
            if s is None or s <= 0 or typ is None:
                continue
            out[r.key] = PlaceboDraw(d[1], d[0], (math.log(typ / s),))
        return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("collect")
    sp.add_argument("--db", type=Path, default=COPY_DB)
    sp.add_argument("--out", type=Path, default=Q3_DIR)
    sp.add_argument("--cache", type=Path, default=HISTORY_CACHE_DIR)
    sp = sub.add_parser("smoke")
    sp.add_argument("--db", type=Path, default=COPY_DB)
    sp.add_argument("--out", type=Path, default=Q3_DIR)
    sp.add_argument("--day", default="2026-03-07")
    sp = sub.add_parser("live-check")
    sp.add_argument("--db", type=Path, default=COPY_DB)
    sp.add_argument("--tape", type=Path, default=Q3_DIR)
    sub.add_parser("prepare")
    a = ap.parse_args(argv)
    if a.cmd == "collect":
        return cmd_collect(a.db, a.out, a.cache)
    if a.cmd == "smoke":
        return cmd_smoke(a.db, a.out, a.day)
    if a.cmd == "live-check":
        print(json.dumps(cmd_live_check(a.db, a.tape)))
        return 0
    print(json.dumps(prepare()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
