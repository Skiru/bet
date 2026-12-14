#!/usr/bin/env python3
"""Metadata study (pre-registration docs/sofa/evidence/meta_prereg_2026-12-14.md,
s.6 / s.14 job Q2): the football baseline TAPE - every football side / total
centre SHEET would price, replayed as of each match by calibrate_from_cache
with exactly the Track A flags (data/track_a_2026-12-09/full/collect_meta.json;
measure_track_a_residuals.LIVE_FLAGS), on the frozen DB copy, for the markets
the F-families read. Read-only evidence; the Track A script is not touched.

    collect - runs calibrate_from_cache.main (--no-write) with taps:
              * _settle_centred: every tapped market's final centre (the
                live_centre chain when the match has a rating forecast, the
                shrunk sample centre otherwise - ``rated`` says which), the
                centre before the hook, the sample's n / mean / variance,
                the window n_eff and the dispersion alpha SHEET reads. The
                centre is taken from the hook and the row's line grid is
                skipped (nothing of it is used), so no SettledRow is made;
              * _match_rows: which rating book priced the row ("plain" /
                "table", --form-table-per-family runs every match on both
                books and keeps each row from its family's book -
                epochs.FOOTBALL_FORM_TABLE_FAMILIES, by market|direction);
              * football_joint_rows: skipped (joints are not on the tape;
                --derived stays in argv so the flags are Track A's).
              The DB is opened mode=ro, the parsed football history pickle is
              read from / written to the scratch dir only. Outcomes go to a
              separate file (y.pkl); the tape (tape.pkl) carries none.
    check   - the outcome-free tape consistency check of s.6: centres of the
              rows shared with Track A's marginal.pkl (its y column is never
              read), max / median abs diff and the share differing > 1e-9.
    players - job Q1: raw per (player, match) records of every football
              match with lineups (lineups_json + incidents_json +
              statistics_json of the frozen copy, mode=ro): minutes,
              position, substitute flag, crosses / shots / SOT / fouls /
              fouls drawn / tackles / offsides / saves (a missing key is 0
              only where the side's team figure closes), card points from
              incidents (bench cards apart), missingPlayers with reason
              codes. Raw records only - the as-of features are the
              adapter's.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_meta_football_tap.py \\
        collect --db data/refit_2026-12-09/sofa.db \\
        --out data/measure_meta_2026-12-14/football/trial \\
        --from 2026-03-02 --to 2026-03-07
    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_meta_football_tap.py \\
        check --tape data/measure_meta_2026-12-14/football/trial \\
        --marginal data/track_a_2026-12-09/full/marginal.pkl

Nothing under src/, config/ or data/cache is written; no network. Exit 0 OK,
2 failure.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import pickle
import statistics
import subprocess
import sys
from array import array
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO / "src"), str(_REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# s.2: no row of a match starting at or after this instant is ever read
WINDOW_END_UTC = datetime(2026, 12, 9, 0, 0, tzinfo=UTC)
WINDOW_END_TS = int(WINDOW_END_UTC.timestamp())

# the 12 marginal.pkl families (Track A FAMILIES) + what s.14 Q2 adds
FULL_BASES = ("goals", "corners", "shots", "shots_on_target", "fouls",
              "offsides", "cards_points", "saves", "tackles")
HALF_BASES = ("goals_1h", "goals_2h", "corners_1h", "corners_2h",
              "shots_1h", "shots_2h", "shots_on_target_1h",
              "shots_on_target_2h", "fouls_1h", "fouls_2h", "offsides_1h",
              "offsides_2h", "saves_1h")
# asked for by s.14 and not a replay base: why
NOT_TAPPABLE: dict[str, str] = {
    "cards_points_1h_for/_total, cards_points_2h_for/_total":
        "not a replay base (calibrate_from_cache.HALF_BASES has no cards "
        "half); SHEET prices them as the league half share x the side "
        "centre (bet.sofa.football_card_halves) - derivable from the "
        "tape's cards_points_for / _total centre",
    "saves_2h_for/_total": "no such market in metrics.FOOTBALL_METRICS",
    "tackles_1h/_2h": "no such market in metrics.FOOTBALL_METRICS",
    "player_* (F3)": "player tape = job Q3 (--players), not this replay",
}

SIDES = ("home", "away", "total")
BOOKS = ("plain", "table", "single")
TAPE_COLUMNS = ("ev", "ts", "comp", "home_id", "away_id", "market", "side",
                "book", "rated", "n", "mean", "var", "pre_centre", "centre",
                "win_neff", "alpha")


def tap_markets() -> tuple[str, ...]:
    """Every market of the tape: ``<base>_for`` and ``<base>_total`` of the
    full-match and half bases."""
    out: list[str] = []
    for base in (*FULL_BASES, *HALF_BASES):
        out += [f"{base}_for", f"{base}_total"]
    return tuple(out)


def build_argv(db: str, markets: Sequence[str], date_from: str,
               date_to: str) -> list[str]:
    """calibrate_from_cache's argv: Track A's flags (LIVE_FLAGS, --derived)
    with the frozen copy and the tape's markets."""
    from scripts.sofa import measure_track_a_residuals as mta
    return ["calibrate_from_cache.py", "--db-path", db, "--no-write",
            *mta.LIVE_FLAGS, "--markets", ",".join(markets),
            "--derived", ",".join(("corners", "shots_on_target",
                                   *mta.JOINT_EXTRA)),
            "--from", date_from, "--to", date_to]


def flag_differences(argv: Sequence[str], reference: Sequence[str],
                     ) -> list[str]:
    """Where two calibrate_from_cache argvs differ in anything but the
    values of --db-path, --markets, --from and --to (the flags themselves
    must be the same, in the same order)."""
    free = {"--db-path", "--markets", "--from", "--to"}

    def norm(a: Sequence[str]) -> list[str]:
        out: list[str] = []
        skip = False
        for tok in a[1:]:
            if skip:
                skip = False
                out.append("<value>")
                continue
            out.append(tok)
            if tok in free:
                skip = True
        return out

    na, nb = norm(argv), norm(reference)
    if na == nb:
        return []
    diff = [f"only here: {t}" for t in na if t not in nb]
    diff += [f"only in reference: {t}" for t in nb if t not in na]
    return diff or ["same flags, different order"]


def side_of(subject: str, home_id: int, away_id: int) -> str:
    """'home' / 'away' / 'total' of a calibrate_from_cache row subject."""
    if subject == "":
        return "total"
    if subject == str(home_id):
        return "home"
    if subject == str(away_id):
        return "away"
    raise ValueError(f"subject {subject!r} is neither side "
                     f"({home_id} / {away_id}) nor a total")


def check_window(ts: int) -> None:
    """s.2: a row of a match kicking off at or after 2026-12-09T00:00Z is
    refused - the study never reads one."""
    if ts >= WINDOW_END_TS:
        raise ValueError(f"row at {ts} is at or after "
                         f"{WINDOW_END_UTC.isoformat()} (s.2 window end)")


class Tape:
    """Column store of the tape (array-backed: ~10M rows stay ~1.3 GB)."""

    def __init__(self, markets: Sequence[str]) -> None:
        self.markets = tuple(markets)
        self._mcode = {m: i for i, m in enumerate(self.markets)}
        self.ints: dict[str, array[int]] = {
            k: array("q") for k in ("ev", "ts", "comp", "home_id", "away_id",
                                    "market", "side", "book", "rated", "n")}
        self.floats: dict[str, array[float]] = {
            k: array("d") for k in ("mean", "var", "pre_centre", "centre",
                                    "win_neff", "alpha")}
        # outcomes, row-aligned, written to their own file (y.pkl)
        self.y: array[float] = array("d")

    def __len__(self) -> int:
        return len(self.ints["ev"])

    def add(self, *, ev: int, ts: int, comp: int, home_id: int, away_id: int,
            market: str, side: str, book: str, rated: bool, n: int,
            mean: float, var: float, pre_centre: float, centre: float,
            win_neff: float, alpha: float, actual: float) -> None:
        check_window(ts)
        for k, v in (("ev", ev), ("ts", ts), ("comp", comp),
                     ("home_id", home_id), ("away_id", away_id),
                     ("market", self._mcode[market]),
                     ("side", SIDES.index(side)), ("book", BOOKS.index(book)),
                     ("rated", int(rated)), ("n", n)):
            self.ints[k].append(int(v))
        for k, f in (("mean", mean), ("var", var), ("pre_centre", pre_centre),
                     ("centre", centre), ("win_neff", win_neff),
                     ("alpha", alpha)):
            self.floats[k].append(float(f))
        self.y.append(float(actual))

    def columns(self) -> dict[str, Any]:
        import numpy as np
        out: dict[str, Any] = {k: np.frombuffer(v, dtype=np.int64).copy()
                               for k, v in self.ints.items()}
        out.update({k: np.frombuffer(v, dtype=np.float64).copy()
                    for k, v in self.floats.items()})
        return out


def dedup_report(keys: Sequence[tuple[Any, ...]], centres: Sequence[float],
                 tol: float = 1e-9) -> dict[str, int]:
    """Rows sharing a key: how many keys repeat and how many of those carry
    centres more than ``tol`` apart."""
    seen: dict[tuple[Any, ...], list[float]] = defaultdict(list)
    for k, c in zip(keys, centres, strict=True):
        seen[k].append(c)
    rep = [v for v in seen.values() if len(v) > 1]
    return {"keys": len(seen), "repeated_keys": len(rep),
            "repeated_keys_differing": sum(
                1 for v in rep if max(v) - min(v) > tol)}


def compare_centres(reference: Mapping[tuple[Any, ...], Sequence[float]],
                    tape: Mapping[tuple[Any, ...], Sequence[float]],
                    tol: float = 1e-9) -> dict[str, Any]:
    """Outcome-free tape consistency (s.6). Each key's centres (one per
    rating book) compared sorted, on the keys both hold with the same
    number of centres; keys held by one side only or with a different
    count are counted apart."""
    diffs: list[float] = []
    count_mismatch = 0
    common = 0
    for key, ref in reference.items():
        got = tape.get(key)
        if got is None:
            continue
        common += 1
        if len(got) != len(ref):
            count_mismatch += 1
            continue
        for a, b in zip(sorted(ref), sorted(got), strict=True):
            diffs.append(abs(a - b))
    only_ref = sum(1 for k in reference if k not in tape)
    only_tape = sum(1 for k in tape if k not in reference)
    out: dict[str, Any] = {
        "keys_common": common, "keys_only_reference": only_ref,
        "keys_only_tape": only_tape, "keys_count_mismatch": count_mismatch,
        "centres_compared": len(diffs)}
    if diffs:
        out.update(
            max_abs_diff=max(diffs), median_abs_diff=statistics.median(diffs),
            share_differing=sum(1 for d in diffs if d > tol) / len(diffs),
            n_differing=sum(1 for d in diffs if d > tol))
    return out


# ---------------------------------------------------------------- collect


class _TappedError(Exception):
    """Raised by the tap's hook once the centre is read: the row's line grid
    is never built."""


def _git_state() -> dict[str, Any]:
    def run(*cmd: str) -> str:
        try:
            return subprocess.run(cmd, cwd=_REPO, capture_output=True,
                                  text=True, check=False).stdout.strip()
        except OSError:
            return ""
    files = ("scripts/sofa/calibrate_from_cache.py",
             "scripts/sofa/measure_meta_football_tap.py")
    return {"head": run("git", "rev-parse", "HEAD"),
            "dirty_paths_src_scripts_config": run(
                "git", "status", "--porcelain", "--", "src", "scripts/sofa",
                "config").splitlines(),
            "md5": {f: hashlib.md5((_REPO / f).read_bytes()).hexdigest()
                    for f in files}}


def cmd_collect(args: argparse.Namespace) -> int:
    from scripts.sofa import calibrate_from_cache as cfc
    from scripts.sofa import measure_track_a_residuals as mta

    out_dir = Path(args.out)
    cache_dir = out_dir.parent / "cache" if args.shared_cache else out_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    db = Path(args.db).resolve()
    if db == (_REPO / "data" / "sofa.db").resolve():
        raise SystemExit("the live data/sofa.db is never read here (s.2)")
    if datetime.fromisoformat(args.date_to).replace(tzinfo=UTC) > WINDOW_END_UTC:
        raise SystemExit(f"--to after {WINDOW_END_UTC.date()} (s.2)")
    markets = tuple(args.markets.split(",")) if args.markets else tap_markets()
    tap_set = frozenset(markets)
    tape = Tape(markets)
    cur: dict[str, Any] = {"book": "single"}

    orig_load_cache = cfc.load_cache
    orig_load_hist = getattr(cfc, "load_football_history")
    orig_settle = cfc._settle_centred
    orig_match_rows = cfc._match_rows

    def load_cache_ro(*a: Any, **kw: Any) -> Any:
        kw["read_only"] = True
        return orig_load_cache(*a, **kw)

    def load_hist_scratch(db_path: Any, _cache: Any = None) -> Any:
        return orig_load_hist(db_path, cache_dir)

    def match_rows_tap(match: Any, history: Any, baselines: Any,
                       engine_constants: Any, correlations: Any, rating: Any,
                       joint_bases: Any, football: Any) -> Iterator[Any]:
        cur["book"] = ("single" if football is None
                       else "table" if football.rules.form_table_families
                       else "plain")
        return orig_match_rows(match, history, baselines, engine_constants,
                               correlations, rating, joint_bases, football)

    def settle_tap(match: Any, market: str, subject: str, actual: float,
                   sample: list[float], baselines: Any, engine_constants: Any,
                   rating_p: Any = None, centre_hook: Any = None,
                   window: Any = None, recounted: Any = None,
                   decider: Any = None) -> list[Any]:
        if match.sport != "football" or market not in tap_set:
            return list(orig_settle(match, market, subject, actual, sample,
                                    baselines, engine_constants, rating_p,
                                    centre_hook, window=window,
                                    recounted=recounted, decider=decider))
        box: dict[str, float] = {}

        def hook(c: float) -> float:
            box["pre"] = c
            box["c"] = float(centre_hook(c)) if centre_hook is not None else c
            raise _TappedError

        try:
            orig_settle(match, market, subject, actual, sample, baselines,
                        engine_constants, rating_p, hook, window=window,
                        recounted=recounted, decider=decider)
        except _TappedError:
            n = len(sample)
            disp = (cfc.COUNT_DISPERSION.read(match.sport, market,
                                              match.competition_id)
                    if cfc.COUNT_DISPERSION is not None else None)
            tape.add(
                ev=int(match.event_id), ts=int(match.timestamp),
                comp=int(match.competition_id or 0), home_id=int(match.home_id),
                away_id=int(match.away_id), market=market,
                side=side_of(subject, match.home_id, match.away_id),
                book=str(cur["book"]), rated=centre_hook is not None, n=n,
                mean=statistics.mean(sample),
                var=statistics.variance(sample) if n > 1 else 0.0,
                pre_centre=box["pre"], centre=box["c"],
                win_neff=(float(window[1].n_eff) if window is not None
                          else math.nan),
                alpha=(float(disp.alpha) if disp is not None else math.nan),
                actual=float(actual))
        return []

    def joint_skip(*_a: Any, **_kw: Any) -> Iterator[Any]:
        return iter(())

    cfc.load_cache = load_cache_ro
    setattr(cfc, "load_football_history", load_hist_scratch)
    setattr(cfc, "_settle_centred", settle_tap)
    setattr(cfc, "_match_rows", match_rows_tap)
    cfc.football_joint_rows = joint_skip
    # Track A widened the joint bases so its --derived is accepted
    cfc.JOINT_BASES = frozenset({*cfc.JOINT_BASES, *mta.JOINT_EXTRA})
    argv = build_argv(str(db), markets, args.date_from, args.date_to)
    ref_meta = json.loads(Path(args.reference_meta).read_text())
    differences = flag_differences(argv, ref_meta["argv"])
    if differences:
        raise SystemExit(f"flags differ from Track A: {differences}")
    sys.argv = argv
    t0 = datetime.now(UTC)
    code = cfc.main()
    dt = (datetime.now(UTC) - t0).total_seconds()
    cols = tape.columns()
    with (out_dir / "tape.pkl").open("wb") as fh:
        pickle.dump({"columns": TAPE_COLUMNS, "markets": tape.markets,
                     "sides": SIDES, "books": BOOKS, "data": cols}, fh,
                    protocol=pickle.HIGHEST_PROTOCOL)
    import numpy as np
    with (out_dir / "y.pkl").open("wb") as fh:
        # row-aligned with tape.pkl; read only by the baseline stage
        pickle.dump({"y": np.frombuffer(tape.y, dtype=np.float64).copy()},
                    fh, protocol=pickle.HIGHEST_PROTOCOL)
    by_market = {m: {"rows": int((cols["market"] == i).sum()),
                     "matches": int(len(np.unique(
                         cols["ev"][cols["market"] == i])))}
                 for i, m in enumerate(tape.markets)}
    meta = {"argv": argv, "reference_argv_flags_equal": True,
            "replay_exit": code, "seconds": round(dt, 1),
            "tape_rows": len(tape),
            "matches": int(len(np.unique(cols["ev"]))),
            "rows_by_book": {b: int((cols["book"] == i).sum())
                             for i, b in enumerate(BOOKS)},
            "rows_rated": int(cols["rated"].sum()),
            "by_market": by_market, "not_tappable": NOT_TAPPABLE,
            "window_end_utc": WINDOW_END_UTC.isoformat(),
            "code": _git_state(),
            "db": str(db), "history_cache_dir": str(cache_dir),
            "written_at_utc": datetime.now(UTC).isoformat(timespec="seconds")}
    (out_dir / "collect_meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps({k: v for k, v in meta.items() if k != "by_market"}),
          file=sys.stderr)
    return 0 if code == 0 else 2


# ---------------------------------------------------------------- check


def _reference_centres(path: Path, ts_from: int, ts_to: int,
                       ) -> tuple[dict[tuple[Any, ...], list[float]],
                                  dict[str, int]]:
    """(event, market, side) -> centres of marginal.pkl's rows (Track A
    tuple: ev, ts, comp, market, is_home, y, n, mean, var, centre, ...);
    the y field (index 5) is never read."""
    with path.open("rb") as fh:
        rows = pickle.load(fh)
    ref: dict[tuple[Any, ...], list[float]] = defaultdict(list)
    for r in rows:
        ts = int(r[1])
        if ts < ts_from or ts >= ts_to:
            continue
        ref[(int(r[0]), str(r[3]), "home" if r[4] else "away")].append(
            float(r[9]))
    del rows
    keys: list[tuple[Any, ...]] = []
    cs: list[float] = []
    for k, v in ref.items():
        keys += [k] * len(v)
        cs += v
    return dict(ref), dedup_report(keys, cs)


def cmd_check(args: argparse.Namespace) -> int:
    import numpy as np
    tape_dir = Path(args.tape)
    with (tape_dir / "tape.pkl").open("rb") as fh:
        t = pickle.load(fh)
    d = t["data"]
    markets, sides = t["markets"], t["sides"]
    from scripts.sofa import measure_track_a_residuals as mta
    fam_codes = {i for i, m in enumerate(markets) if m in mta.FAMILIES}
    sel = np.isin(d["market"], list(fam_codes)) & (d["rated"] == 1) & (
        d["side"] != sides.index("total"))
    ts_from = int(d["ts"][sel].min()) if sel.any() else 0
    ts_to = int(d["ts"][sel].max()) + 1 if sel.any() else 0
    if args.date_from:
        ts_from = int(datetime.fromisoformat(args.date_from)
                      .replace(tzinfo=UTC).timestamp())
    if args.date_to:
        ts_to = int(datetime.fromisoformat(args.date_to)
                    .replace(tzinfo=UTC).timestamp())
    tape: dict[tuple[Any, ...], list[float]] = defaultdict(list)
    for i in np.nonzero(sel)[0]:
        if ts_from <= int(d["ts"][i]) < ts_to:
            tape[(int(d["ev"][i]), markets[int(d["market"][i])],
                  sides[int(d["side"][i])])].append(float(d["centre"][i]))
    ref, ref_dedup = _reference_centres(Path(args.marginal), ts_from, ts_to)
    keys: list[tuple[Any, ...]] = []
    cs: list[float] = []
    for k, v in tape.items():
        keys += [k] * len(v)
        cs += v
    result: dict[str, Any] = {
        "window": [datetime.fromtimestamp(ts_from, UTC).isoformat(),
                   datetime.fromtimestamp(ts_to, UTC).isoformat()],
        "reference": str(args.marginal),
        "reference_duplicates": ref_dedup,
        "tape_duplicates": dedup_report(keys, cs),
        "all": compare_centres(ref, tape),
        "by_market": {}}
    # deduplicated: one centre per key where the books agree
    for m in mta.FAMILIES:
        r_m = {k: v for k, v in ref.items() if k[1] == m}
        t_m = {k: v for k, v in tape.items() if k[1] == m}
        result["by_market"][m] = compare_centres(r_m, t_m)
    # deduplicated (s.2): one centre per key - marginal.pkl's first copy of
    # a key is the plain book's (iter_rows runs the plain book first)
    plain = {k: [v[0]] for k, v in ref.items()}
    sides_plain: dict[tuple[Any, ...], list[float]] = defaultdict(list)
    pb = BOOKS.index("plain")
    for i in np.nonzero(sel & (d["book"] == pb))[0]:
        if ts_from <= int(d["ts"][i]) < ts_to:
            sides_plain[(int(d["ev"][i]), markets[int(d["market"][i])],
                         sides[int(d["side"][i])])].append(
                             float(d["centre"][i]))
    result["dedup_plain_book"] = compare_centres(plain, sides_plain)
    target = tape_dir / (args.name or "consistency.json")
    target.write_text(json.dumps(result, indent=1))
    print(json.dumps({"all": result["all"],
                      "dedup_plain_book": result["dedup_plain_book"]}),
          file=sys.stderr)
    print(f"wrote {target}", file=sys.stderr)
    return 0


# ---------------------------------------------------------------- players (Q1)

# player key -> (team /statistics key, "value" | "total") whose closure
# (sum over the appearing players == the team's figure) proves a missing
# key zero (players.squad_statistics' team_sum rule, widened to the keys the
# F-families read - inventory_football.md 1.4)
CLOSURE: dict[str, tuple[str, str]] = {
    "totalCross": ("accurateCross", "total"),
    "accurateCross": ("accurateCross", "value"),
    "totalShots": ("totalShotsOnGoal", "value"),
    "onTargetScoringAttempt": ("shotsOnGoal", "value"),
    "shotOffTarget": ("shotsOffGoal", "value"),
    "blockedScoringAttempt": ("blockedScoringAttempt", "value"),
    "fouls": ("fouls", "value"),
    "totalTackle": ("totalTackle", "value"),
    "totalOffside": ("offsides", "value"),
    "saves": ("goalkeeperSaves", "value"),
}
CARD_FIELDS = ("card_yellow", "card_red", "card_yellowred", "card_points",
               "card_points_all", "card_bench", "card_points_1h",
               "card_points_2h", "card_points_et", "card_no_time")
# missingPlayers reason codes (inventory_football.md 1.5)
SUSPENSION_REASONS = frozenset({3, 11, 12, 13})


def team_figures(statistics: Any, is_home: bool) -> dict[tuple[str, str], float]:
    """(key, "value" | "total") -> one side's whole-match (ALL) /statistics
    figure."""
    out: dict[tuple[str, str], float] = {}
    if not isinstance(statistics, dict):
        return out
    pre = "home" if is_home else "away"
    for period in statistics.get("statistics") or []:
        if not isinstance(period, dict) or period.get("period") != "ALL":
            continue
        for group in period.get("groups") or []:
            for item in (group or {}).get("statisticsItems") or []:
                if not isinstance(item, dict):
                    continue
                key = item.get("key")
                if not isinstance(key, str):
                    continue
                for field, name in (("value", f"{pre}Value"),
                                    ("total", f"{pre}Total")):
                    v = item.get(name)
                    if isinstance(v, int | float) and not isinstance(v, bool):
                        out[(key, field)] = float(v)
    return out


def _num(stats: Mapping[str, Any], key: str) -> float | None:
    v = stats.get(key)
    if isinstance(v, int | float) and not isinstance(v, bool):
        return float(v)
    return None


def closed_keys(appearing: Sequence[Mapping[str, Any]],
                figures: Mapping[tuple[str, str], float]) -> frozenset[str]:
    """The CLOSURE player keys whose appearing players' sum equals the
    side's team figure (a missing key is then a zero)."""
    out: set[str] = set()
    if not appearing:
        return frozenset()
    for pkey, team in CLOSURE.items():
        tv = figures.get(team)
        if tv is None:
            continue
        s = sum(_num(st, pkey) or 0.0 for st in appearing)
        if abs(s - tv) < 1e-9:
            out.add(pkey)
    return frozenset(out)


def was_fouled_closed(appearing: Sequence[Mapping[str, Any]],
                      opponent_fouls: float | None) -> bool:
    """players._zero_proven_by_opponent for wasFouled: the side writes the
    key for someone and its sum is within OPPONENT_BOUND_MAX_SHORTFALL below
    the opponent's fouls (never above)."""
    from bet.sofa.players import OPPONENT_BOUND_MAX_SHORTFALL
    if opponent_fouls is None or not appearing or not any(
            _num(st, "wasFouled") is not None for st in appearing):
        return False
    short = opponent_fouls - sum(_num(st, "wasFouled") or 0.0
                                 for st in appearing)
    return -1e-9 < short < OPPONENT_BOUND_MAX_SHORTFALL + 1e-9


def player_value(stats: Mapping[str, Any], key: str, appeared: bool,
                 closed: bool) -> float:
    """The key's value; a missing key of an appearing player is 0 only when
    the side's figure closes, else a gap (nan); a player who did not appear
    has no value (nan)."""
    if not appeared:
        return math.nan
    v = _num(stats, key)
    if v is not None:
        return v
    return 0.0 if closed else math.nan


def player_cards(incidents: Mapping[str, Any] | None,
                 lineups: Mapping[str, Any] | None,
                 ) -> tuple[dict[int, dict[str, float]], int]:
    """player id -> card fields (CARD_FIELDS) from one match's incidents,
    priced as metrics.calculate_cards_points (yellow 1, red 2, yellowRed the
    rest up to 3; rescinded and staff cards out); ``card_points`` without
    the cards metrics.drop_bench_cards drops, ``card_points_all`` with them;
    the half of metrics.card_half (et = extra time). Also the number of
    counted cards with no player id."""
    from bet.sofa.metrics import _is_staff_card, card_half, drop_bench_cards
    if not incidents:
        return {}, 0
    listed = [inc for inc in incidents.get("incidents") or []
              if isinstance(inc, dict) and inc.get("incidentType") == "card"
              and not inc.get("rescinded", False)
              and not _is_staff_card(inc)]
    kept_payload = drop_bench_cards(dict(incidents), dict(lineups or {}))
    kept_ids = {id(inc) for inc in (kept_payload or {}).get("incidents") or []}
    yellows: dict[int, int] = defaultdict(int)
    out: dict[int, dict[str, float]] = {}
    unmatched = 0
    for inc in listed:
        pid = (inc.get("player") or {}).get("id")
        if inc.get("incidentClass") == "yellow" and isinstance(pid, int):
            yellows[pid] += 1
    for inc in listed:
        pid = (inc.get("player") or {}).get("id")
        cls = inc.get("incidentClass")
        if cls == "yellow":
            pts = 1.0
        elif cls == "red":
            pts = 2.0
        elif cls == "yellowRed":
            pts = float(max(0, 3 - (yellows.get(pid, 0)
                                    if isinstance(pid, int) else 0)))
        else:
            continue
        if not isinstance(pid, int):
            unmatched += 1
            continue
        rec = out.setdefault(pid, dict.fromkeys(CARD_FIELDS, 0.0))
        rec["card_yellow"] += cls == "yellow"
        rec["card_red"] += cls == "red"
        rec["card_yellowred"] += cls == "yellowRed"
        rec["card_points_all"] += pts
        bench = kept_payload is not incidents and id(inc) not in kept_ids
        if bench:
            rec["card_bench"] += 1
            continue
        rec["card_points"] += pts
        half = card_half(inc)
        if half is None:
            rec["card_no_time"] += 1
        else:
            rec[("card_points_et", "card_points_1h",
                 "card_points_2h")[half]] += pts
    return out, unmatched


def missing_rows(side: Mapping[str, Any]) -> list[dict[str, Any]]:
    """One row per missingPlayers entry of a side block."""
    rows: list[dict[str, Any]] = []
    for m in side.get("missingPlayers") or []:
        if not isinstance(m, dict):
            continue
        pl = m.get("player") or {}
        reason = m.get("reason")
        rows.append({
            "player_id": pl.get("id") if isinstance(pl.get("id"), int) else -1,
            "position": pl.get("position") or "",
            "type": m.get("type") or "",
            "reason": reason if isinstance(reason, int) else -1,
            "suspension": (m.get("type") == "missing"
                           and reason in SUSPENSION_REASONS),
            "description": str(m.get("description") or "")[:60]})
    return rows


def side_records(event_id: int, is_home: bool, team_id: int,
                 lineups: Mapping[str, Any], statistics: Any,
                 cards: Mapping[int, Mapping[str, float]] | None,
                 ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """(player rows, side row) of one side of one match."""
    from bet.sofa.players import thin_own_feed_keys
    side = lineups.get("home" if is_home else "away") or {}
    players = [p for p in side.get("players") or [] if isinstance(p, dict)]
    stats_of: list[dict[str, Any]] = []
    for p in players:
        st = p.get("statistics")
        stats_of.append(st if isinstance(st, dict) else {})
    appearing = [s for s in stats_of if _num(s, "minutesPlayed") is not None]
    figs = team_figures(statistics, is_home)
    opp = team_figures(statistics, not is_home)
    closed = closed_keys(appearing, figs)
    thin = "totalTackle" in thin_own_feed_keys(statistics) if isinstance(
        statistics, dict) else False
    wf_closed = was_fouled_closed(appearing, opp.get(("fouls", "value")))
    rows: list[dict[str, Any]] = []
    for p, st in zip(players, stats_of, strict=True):
        pl = p.get("player") or {}
        pid = pl.get("id")
        if not isinstance(pid, int):
            continue
        appeared = _num(st, "minutesPlayed") is not None
        row: dict[str, Any] = {
            "event_id": event_id, "is_home": is_home, "team_id": team_id,
            "player_id": pid,
            "position": p.get("position") or pl.get("position") or "",
            "substitute": bool(p.get("substitute")),
            "captain": bool(p.get("captain")), "appeared": appeared,
            "minutes": _num(st, "minutesPlayed") if appeared else math.nan}
        for key in CLOSURE:
            ok = key in closed and not (key == "totalTackle" and thin)
            v = player_value(st, key, appeared, ok)
            if key == "totalTackle" and thin:
                v = math.nan
            row[key] = v
        row["wasFouled"] = player_value(st, "wasFouled", appeared, wf_closed)
        for key in ("wonTackle", "goalsConceded"):
            raw = _num(st, key)
            row[key] = raw if (appeared and raw is not None) else math.nan
        c = (cards or {}).get(pid) if cards is not None else None
        for f in CARD_FIELDS:
            row[f] = (math.nan if cards is None
                      else (c[f] if c is not None else 0.0))
        rows.append(row)
    side_row: dict[str, Any] = {
        "event_id": event_id, "is_home": is_home, "team_id": team_id,
        "formation": str(side.get("formation") or ""),
        "n_listed": len(players),
        "n_starters": sum(1 for p in players if p.get("substitute") is False),
        "n_appeared": len(appearing),
        "has_team_stats": bool(figs), "thin_tackles": thin,
        "wasFouled_closed": wf_closed,
        "has_missing_key": "missingPlayers" in side,
        **{f"closed_{k}": k in closed for k in CLOSURE},
        **{f"team_{k}_{f}": figs.get((k, f), math.nan)
           for k, f in sorted(set(CLOSURE.values()))},
        "opp_shotsOnGoal": opp.get(("shotsOnGoal", "value"), math.nan)}
    return rows, side_row


def to_columns(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Rows (same keys) -> {key: numpy array} (object arrays for text)."""
    import numpy as np
    if not rows:
        return {}
    out: dict[str, Any] = {}
    for key in rows[0]:
        vals = [r[key] for r in rows]
        if all(isinstance(v, bool) for v in vals):
            out[key] = np.asarray(vals, dtype=bool)
        elif all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
            out[key] = np.asarray(vals, dtype=np.int64)
        elif all(isinstance(v, int | float) and not isinstance(v, bool)
                 for v in vals):
            out[key] = np.asarray(vals, dtype=np.float64)
        else:
            out[key] = np.asarray(vals, dtype=object)
    return out


def cmd_players(args: argparse.Namespace) -> int:
    import sqlite3

    from bet.sofa.comparability import is_awarded_event, is_friendly_event
    from bet.sofa.metrics import calculate_cards_points, extract_flat_statistics
    t0 = datetime.now(UTC)
    db = Path(args.db).resolve()
    if db == (_REPO / "data" / "sofa.db").resolve():
        raise SystemExit("the live data/sofa.db is never read here (s.2)")
    with Path(args.history).open("rb") as fh:
        _fp, history = pickle.load(fh)
    since = int(datetime.fromisoformat(args.since).replace(tzinfo=UTC)
                .timestamp())
    # every parsed match of the window (a match whose counts the history
    # drops - extra time - keeps its lineups)
    cands = [r for r in history if since <= r.ts < WINDOW_END_TS]
    by_id = {r.event_id: r for r in cands}
    del history
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only = 1")
    with_lineups: list[int] = []
    for eid in sorted(by_id):
        row = conn.execute(
            "SELECT octet_length(lineups_json) FROM sofa_event_stats "
            "WHERE sofascore_event_id = ?", (eid,)).fetchone()
        if row and row[0] is not None and row[0] > 2:
            with_lineups.append(eid)
    players: list[dict[str, Any]] = []
    sides: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    skipped: dict[str, int] = defaultdict(int)
    for eid in with_lineups:
        r = by_id[eid]
        check_window(r.ts)
        lj, sj, ij = conn.execute(
            "SELECT lineups_json, statistics_json, incidents_json FROM "
            "sofa_event_stats WHERE sofascore_event_id = ?", (eid,)).fetchone()
        try:
            lineups = json.loads(lj)
        except (TypeError, ValueError):
            skipped["bad_lineups_json"] += 1
            continue
        if not isinstance(lineups, dict) or not lineups.get("home"):
            skipped["no_home_block"] += 1
            continue
        try:
            statistics = json.loads(sj) if sj else None
        except ValueError:
            statistics = None
        try:
            incidents = json.loads(ij) if ij else None
        except ValueError:
            incidents = None
        ev_row = conn.execute(
            "SELECT event_json FROM sofa_listed_event WHERE event_id = ?",
            (eid,)).fetchone()
        event = json.loads(ev_row[0]) if ev_row and ev_row[0] else {}
        flat_all = (extract_flat_statistics(statistics).get("ALL", {})
                    if isinstance(statistics, dict) else {})
        cp = calculate_cards_points(incidents, flat_all)
        cards_ok = not hasattr(cp, "name")
        cards = player_cards(incidents, lineups) if cards_ok else ({}, 0)
        for is_home, team in ((True, r.home_id), (False, r.away_id)):
            prow, srow = side_records(eid, is_home, team, lineups, statistics,
                                      cards[0] if cards_ok else None)
            srow["cards_status"] = "OK" if cards_ok else str(
                getattr(cp, "name", cp))
            srow["cards_unmatched"] = cards[1]
            players += prow
            sides.append(srow)
            for m in missing_rows(lineups.get("home" if is_home else "away")
                                  or {}):
                missing.append({"event_id": eid, "is_home": is_home,
                                "team_id": team, **m})
        status = (event.get("status") or {}) if event else {}
        events.append({
            "event_id": eid, "ts": r.ts, "competition_id": r.competition_id,
            "season_id": r.season_id if r.season_id is not None else -1,
            "home_id": r.home_id, "away_id": r.away_id,
            "status_code": status.get("code", -1) if status else -1,
            "has_event_json": bool(event),
            "friendly": bool(event) and is_friendly_event(event, "football"),
            "awarded": r.awarded or (bool(event) and is_awarded_event(event)),
            "women": r.women, "knockout": r.knockout,
            "home_reserve": r.home_reserve, "away_reserve": r.away_reserve,
            "confirmed": bool(lineups.get("confirmed")),
            "statistical_version": lineups.get("statisticalVersion", -1)
            if isinstance(lineups.get("statisticalVersion"), int) else -1,
            "has_statistics": isinstance(statistics, dict),
            "has_incidents": bool(incidents)})
    conn.close()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    frames = {"events": to_columns(events), "sides": to_columns(sides),
              "players": to_columns(players), "missing": to_columns(missing)}
    meta = {"db": str(db), "history": str(args.history), "since": args.since,
            "window_end_utc": WINDOW_END_UTC.isoformat(),
            "candidates": len(cands),
            "matches_with_lineups": len(with_lineups),
            "records": {"events": len(events), "sides": len(sides),
                        "players": len(players), "missing": len(missing)},
            "skipped": dict(skipped),
            "zero_fill": "a missing key of an appearing player is 0 only "
                         "where the side's team figure closes (CLOSURE); "
                         "tackles a gap in a thin feed (no wonTacklePercent); "
                         "wasFouled by the opponent bound; cards 0 only where "
                         "metrics.calculate_cards_points reads a card record",
            "code": _git_state(),
            "seconds": round((datetime.now(UTC) - t0).total_seconds(), 1),
            "written_at_utc": datetime.now(UTC).isoformat(timespec="seconds")}
    with (out / "q1_players.pkl").open("wb") as fh:
        pickle.dump({"meta": meta, **frames}, fh,
                    protocol=pickle.HIGHEST_PROTOCOL)
    (out / "q1_meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps({k: meta[k] for k in ("matches_with_lineups", "records",
                                           "skipped", "seconds")}),
          file=sys.stderr)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--db", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--from", dest="date_from", required=True)
    c.add_argument("--to", dest="date_to", required=True)
    c.add_argument("--markets", default=None,
                   help="comma list (default: tap_markets())")
    c.add_argument("--reference-meta",
                   default="data/track_a_2026-12-09/full/collect_meta.json")
    c.add_argument("--shared-cache", action="store_true",
                   help="history pickle in <out>/../cache (shared by runs)")
    k = sub.add_parser("check")
    k.add_argument("--tape", required=True)
    k.add_argument("--marginal", required=True)
    k.add_argument("--from", dest="date_from", default=None)
    k.add_argument("--to", dest="date_to", default=None)
    k.add_argument("--name", default=None)
    q = sub.add_parser("players")
    q.add_argument("--db", required=True)
    q.add_argument("--history", required=True,
                   help="football_history.pkl of the same DB copy")
    q.add_argument("--out", required=True)
    q.add_argument("--since", default="2024-01-01")
    args = ap.parse_args()
    cmds = {"collect": cmd_collect, "check": cmd_check, "players": cmd_players}
    try:
        return cmds[args.cmd](args)
    except Exception as exc:  # noqa: BLE001 - a measurement reports, never hides
        print(f"FAILED: {exc!r}", file=sys.stderr)
        raise


if __name__ == "__main__":
    sys.exit(main())
