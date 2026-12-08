#!/usr/bin/env python3
"""Do CONFIDENCE's sample-shape gates LINE_BEYOND_SAMPLE / MODE_LOSES cut
good legs on TEAM statistical markets (football, tennis)? Read-only evidence.

    # 1. history replay (the rows the curves are fitted on), out of sample
    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_shape_gates_team.py \\
        replay --db-path <copy.db> --from 2026-10-17 --to 2026-12-08 \\
        --state data/measure_shape_gates_2026-12-08/replay_state.pkl
    # 2. settled live days (08_refusals.json + 07_settled.json)
    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_shape_gates_team.py \\
        live --from 2026-10-21 --to 2026-12-07 \\
        --state data/measure_shape_gates_2026-12-08/live_state.pkl
    # 3. tables + verdicts from both states
    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_shape_gates_team.py \\
        report --replay-state ... --live-state ... --md-out f --json-out f

The shape gates (confidence.shape_gate_refusal, run_confidence ~937) run
after the confidence floor and confidence x odds >= 0.90, and read the
opponent-corrected sample (opponent_correction.gate_values; MODE_LOSES reads
it rounded, mode_values). Only run_confidence (football / tennis) applies
them; SPORT_CONFIDENCE (hockey, basketball, volleyball, CS2) never does.

Groups. FIRED_LINE: LINE_BEYOND_SAMPLE fires; FIRED_MODE: MODE_LOSES fires
(LINE did not); KEPT: neither. Every group needs >= MIN_BUILDER_SAMPLE values
(else THIN_SAMPLE_FOR_BUILDER refuses it anyway) and must pass
MODEL_ABOVE_OWN_SAMPLE (football; an automatic removal right after the
gates) - so a FIRED leg is one the gate alone keeps off the coupon.

Replay (section 1): calibrate_from_cache.main runs in-process with the replay
flags of the installed curves (fitted_from.replay_rules.flags, + the
awarded exclusion), --no-write, team rows only, rows emitted for matches in
[--from, --to); `_settle_centred` is wrapped to capture each row's sample.
Confidence = the curve the day 2026-12-08 reads (calibration_path_for, K2 /
K13 / K13b as run_confidence sets them), before line evidence; the replay has
no prices, so x >= 0.90, ODDS_TOO_LOW and the margin are not applied.
Kept: confidence >= leg_floor, p above the catch-all bucket, not a friendly.

Live (section 2): every football / tennis team row of a day's last build
(08_refusals.json) with reason null (KEPT) or LINE_BEYOND_SAMPLE /
MODE_LOSES (FIRED), a WIN / LOSS in 07_settled.json and sample_size >= 10.
FIRED also needs its rung's overround (both sides in the same file) <= the
profile's 15% (a null row already passed it). Football FIRED rows are
checked against MODEL_ABOVE_OWN_SAMPLE on the sample the day's
03_samples / 05_sheet hold; a day without them is reported apart
("own check n/a").

Statistic per scope: realised - confidence with a 95% match bootstrap
(1000 draws), the same for KEPT of the same sport / family / direction, the
difference FIRED - KEPT (resampled by match from the union), Brier and log
loss of the confidence, ROI at the row's price (live only).

Nothing is written but --state / --md-out / --json-out. Exit 0; 2 on a crash.
"""

from __future__ import annotations

import argparse
import collections
import functools
import json
import math
import pickle
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

ROOT = Path(__file__).resolve().parents[2]
for _p in (str(ROOT), str(ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa.confidence import (  # noqa: E402
    COUPON_PROFILE,
    MIN_BUILDER_SAMPLE,
    Calibration,
    calibration_path_for,
    curve_market,
    line_is_beyond_sample,
    match_class,
    mode_loses,
    model_above_own_sample,
    overround,
    reads_catch_all_bucket,
)
from bet.sofa.epochs import leg_floor  # noqa: E402
from bet.sofa.line_curves import leg_line  # noqa: E402
from bet.sofa.players import is_player_metric  # noqa: E402

Arr = npt.NDArray[np.float64]

FIRED_LINE = "LINE_BEYOND_SAMPLE"
FIRED_MODE = "MODE_LOSES"
KEPT = "KEPT"
BOOT = 1000
MIN_MATCHES = 100
PASS_TOL = -0.01
REPLAY_DAY = "2026-12-08"  # the curve a day built now reads
STORE_FLOOR = 0.60  # lowest leg floor (TENNIS_TOTALS_FLOOR / FOOTBALL_SIM_FLOOR)
BANDS = ((0.60, 0.70), (0.70, 0.80), (0.80, 0.90), (0.90, 0.95), (0.95, 1.01))
# per-match sums: legs, wins, confidence, brier, logloss, priced, profit
NCOL = 7
LL_EPS = 1e-6

# The replay flags of the installed curves (config/sofa_confidence_calibration
# .json fitted_from.replay_rules.flags) as calibrate_from_cache CLI flags,
# plus --awarded-excluded (CLAUDE.md: a refit requires it while
# AWARDED_EXCLUDED is on). --derived and the player flags are left out: the
# joints and the player rows never pass through the captured function.
REPLAY_FLAGS = (
    "--halves", "include", "--tennis-rating", "include", "--players", "skip",
    "--count-dispersion", "--per-market-k", "--cards-correlation",
    "--tennis-scoped-table", "--football-rating", "--rated-scope",
    "--venue-prior", "--game-state", "--rating-weight", "--season-phase",
    "--opponent-correction", "--tennis-set-ratings", "--cup-strength",
    "--sample-cup-strength", "--tennis-sample-scope", "--goals-stretch",
    "--count-stretch", "--awarded-excluded",
)


def family(sport: str, market: str) -> str | None:
    """The market family of a team statistical market; None for a market
    the shape gates do not measure (result / score / player / joint)."""
    if is_player_metric(market) or not market.endswith(("_for", "_total")):
        return None
    if sport == "football":
        for fam in ("corners", "cards", "fouls", "saves", "offsides",
                    "goal_kicks", "throw_ins", "tackles"):
            if market.startswith(fam):
                return fam
        if market.startswith("shots"):
            return "shots"  # shots and shots on target, incl. halves
        if market.startswith("goals"):
            return "goals"
        return None
    if sport == "tennis":
        if market.startswith(("games_set", "games_won_set")):
            return "set_games"
        if market.startswith("games"):
            return "games"
        if market.startswith("sets"):
            return "sets"
        if market.startswith(("aces", "double_faults", "serve_points")):
            return "serve"
        if market.startswith("tiebreak"):
            return "tiebreak"
        return None
    return None


def band_of(conf: float) -> str:
    for lo, hi in BANDS:
        if lo <= conf < hi:
            return f"{lo:.2f}-{min(hi, 1.0):.2f}"
    return "other"


THIN = "THIN_SAMPLE_FOR_BUILDER"
SHORT = {FIRED_LINE: "LINE", FIRED_MODE: "MODE", THIN: "THIN"}


def failing_gates(line: float, direction: str, values: Sequence[float]) -> list[str]:
    """Every shape gate that refuses, in run_confidence's order (values as
    gate_values gives them; MODE_LOSES reads them rounded to counts, as
    opponent_correction.mode_values - a no-op on a raw count sample).
    CONFIDENCE refuses on the first one only (confidence.shape_gates_failing)."""
    vals = [float(v) for v in values]
    out: list[str] = []
    if line_is_beyond_sample(line, direction, vals):
        out.append(FIRED_LINE)
    if mode_loses(line, direction, [float(math.floor(v + 0.5)) for v in vals]):
        out.append(FIRED_MODE)
    if len(vals) < MIN_BUILDER_SAMPLE:
        out.append(THIN)
    return out


def group_of(failing: Sequence[str]) -> str:
    """KEPT, or the failing set joined - LINE / MODE / LINE+THIN / ...; a
    set without LINE or MODE (THIN only) is not this measurement's."""
    return KEPT if not failing else "+".join(SHORT[g] for g in failing)


# the verdict groups: rows whose ONLY failure is the lifted gate
LIFT = {"LINE": FIRED_LINE, "MODE": FIRED_MODE}


class Store:
    """key -> event id -> per-match sums (NCOL); key = (sport, market,
    direction, group, band, tag)."""

    def __init__(self) -> None:
        self.cells: dict[tuple[str, ...], dict[int, list[float]]] = (
            collections.defaultdict(dict))
        self.notes: collections.Counter[str] = collections.Counter()

    def add(self, key: tuple[str, ...], event_id: int, conf: float, won: bool,
            odds: float | None = None) -> None:
        cell = self.cells[key].get(event_id)
        if cell is None:
            cell = [0.0] * NCOL
            self.cells[key][event_id] = cell
        c = min(max(conf, LL_EPS), 1 - LL_EPS)
        cell[0] += 1.0
        cell[1] += 1.0 if won else 0.0
        cell[2] += conf
        cell[3] += (conf - (1.0 if won else 0.0)) ** 2
        cell[4] += -math.log(c if won else 1.0 - c)
        if odds:
            cell[5] += 1.0
            cell[6] += (odds - 1.0) if won else -1.0


# ---------------------------------------------------------------- replay


def replay(args: argparse.Namespace) -> int:
    from bet.sofa.comparability import MatchKind
    from scripts.sofa import calibrate_from_cache as cfc

    cal_path = args.calibration or calibration_path_for(
        REPLAY_DAY, datetime(2026, 12, 8, 12, tzinfo=UTC))
    cal = Calibration.load(Path(cal_path))
    cal = _so_calibration(cal)
    store = Store()
    store.notes[f"calibration:{cal_path}"] += 1
    build_at = datetime(2026, 12, 8, 12, tzinfo=UTC)
    floors: dict[tuple[str, str, str], float] = {}
    orig = cfc._settle_centred

    def capture(match: Any, market: str, subject: str, actual: float,
                sample: list[float], *a: Any, **kw: Any) -> Any:
        rows = orig(match, market, subject, actual, sample, *a, **kw)
        sport = match.sport
        fam = family(sport, market)
        if fam is None or not rows:
            return rows
        if match.kind == MatchKind.FRIENDLY:
            store.notes["friendly_skipped"] += len(rows)
            return rows
        klass = (match_class("tennis", match.tennis.category_name)
                 if sport == "tennis" and match.tennis is not None
                 else match_class(sport, None, None, match.competition_id))
        for row in rows:
            p = float(row.p_central)
            if reads_catch_all_bucket(p):
                continue
            rd = {"sport": sport, "market": market, "subject": subject,
                  "line": row.line, "direction": row.direction}
            hit = cal.realised(curve_market(rd), p, sport, row.direction, klass,
                               line=leg_line(rd, True))
            if hit is None or hit[0] < STORE_FLOOR:
                continue
            fk = (sport, market, row.direction)
            if fk not in floors:
                floors[fk] = leg_floor(rd, REPLAY_DAY, COUPON_PROFILE.floor,
                                       build_at)
            conf = float(hit[0])
            if conf < floors[fk]:
                continue
            if model_above_own_sample(sport, p, list(sample), row.line,
                                      row.direction, market) is not None:
                store.notes["model_above_own_sample"] += 1
                continue
            group = group_of(failing_gates(row.line, row.direction, sample))
            if group == "THIN":
                continue
            store.add((sport, market, row.direction, group, band_of(conf), "replay"),
                      int(row.event_id), conf, row.won)
        return rows

    # measurement only: a read-only DB and a scratch football-history cache
    load_cache_orig = cfc.load_cache
    fh_orig = getattr(cfc, "load_football_history")
    scratch = Path(args.state).parent
    setattr(cfc, "_settle_centred", capture)
    setattr(cfc, "load_cache", functools.partial(load_cache_orig, read_only=True))
    setattr(cfc, "load_football_history",
            lambda db, _cache: fh_orig(db, scratch / "cache"))
    argv = ["calibrate_from_cache", "--db-path", str(args.db_path), "--no-write",
            "--from", args.date_from, "--to", args.date_to,
            "--sports", args.sports, *REPLAY_FLAGS]
    if args.history_from:
        argv += ["--history-from", args.history_from]  # a smoke only
    saved_argv = sys.argv
    sys.argv = argv
    try:
        rc = cfc.main()
    finally:
        sys.argv = saved_argv
        setattr(cfc, "_settle_centred", orig)
        setattr(cfc, "load_cache", load_cache_orig)
        setattr(cfc, "load_football_history", fh_orig)
    store.notes[f"replay_exit:{rc}"] += 1
    _dump(store, Path(args.state), {"argv": argv, "calibration": str(cal_path)})
    print(f"replay done: {sum(len(v) for v in store.cells.values())} cells, "
          f"notes {dict(store.notes)}", file=sys.stderr)
    return 0


def _so_calibration(cal: Calibration) -> Calibration:
    """run_confidence's stats-only settings: K2 off, K13, K13b."""
    import dataclasses
    return dataclasses.replace(cal, gap_shrink_k=0.0, cap_market_by_thin=True,
                               cap_pool_by_neighbour=True)


# ------------------------------------------------------------------ live


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def live(args: argparse.Namespace) -> int:
    from pydantic import RootModel

    from bet.sofa.contracts import Fixture
    from bet.sofa.opponent_correction import gate_values
    from scripts.sofa.run_sheet import determine_side

    store = Store()
    runs = Path(args.runs_dir)
    d0, d1 = date.fromisoformat(args.date_from), date.fromisoformat(args.date_to)
    day = d0
    while day <= d1:
        dd = runs / day.isoformat()
        day += timedelta(days=1)
        try:
            ref = _load(dd / "08_refusals.json")
            settled = _load(dd / "07_settled.json")
        except (OSError, ValueError):
            store.notes[f"day_missing:{dd.name}"] += 1
            continue
        outcome = {
            (int(x["sofascore_event_id"]), x["market"], str(x.get("subject") or ""),
             float(x["line"]), x["direction"]): x
            for x in settled if x.get("outcome") in ("WIN", "LOSS")}
        # the sample the gates read, where the day still holds it
        sheet_rows: dict[tuple[Any, ...], dict[str, Any]] = {}
        samples: dict[int, dict[str, Any]] = {}
        fx_models: dict[int, Any] = {}
        own_ok = all((dd / f).exists() for f in
                     ("05_sheet.json", "03_samples.json", "02_fixtures.json"))
        if own_ok:
            for r in _load(dd / "05_sheet.json"):
                if r.get("sport") == "football":
                    sheet_rows[(int(r["sofascore_event_id"]), r["market"],
                                str(r.get("subject") or ""), float(r["line"]),
                                r["direction"])] = r
            samples = {int(s["sofascore_event_id"]): s
                       for s in _load(dd / "03_samples.json")}
            fx_models = {
                f.sofascore_event_id: f for f in RootModel[list[Fixture]]
                .model_validate_json((dd / "02_fixtures.json").read_bytes()).root}
        cols = ref["columns"]
        ix = {c: i for i, c in enumerate(cols)}
        events = ref["events"]
        odds_of: dict[tuple[Any, ...], float] = {}
        for r in ref["rows"]:
            if r[ix["odds"]]:
                odds_of[(r[ix["event"]], r[ix["market"]],
                         str(r[ix["subject"]] or ""), float(r[ix["line"]]),
                         r[ix["direction"]])] = float(r[ix["odds"]])
        for r in ref["rows"]:
            reason = r[ix["reason"]]
            if reason not in (None, FIRED_LINE, FIRED_MODE):
                continue
            ev = events[r[ix["event"]]]
            sport, market = ev.get("sport"), str(r[ix["market"]])
            fam = family(str(sport), market)
            if fam is None:
                continue
            eid = int(ev["sofascore_event_id"])
            subj = str(r[ix["subject"]] or "")
            line, direction = float(r[ix["line"]]), str(r[ix["direction"]])
            st = outcome.get((eid, market, subj, line, direction))
            if st is None:
                store.notes["no_outcome"] += 1
                continue
            thin = int(st.get("sample_size") or 0) < MIN_BUILDER_SAMPLE
            if reason is None and thin:
                store.notes["kept_thin_sample_size"] += 1
                continue
            conf, odds = r[ix["confidence"]], r[ix["odds"]]
            if conf is None or not odds:
                store.notes[f"no_conf:{reason}"] += 1
                continue
            failing = [] if reason is None else [str(reason)]
            if thin and reason is not None:
                failing.append(THIN)
            group = group_of(failing)
            if group != KEPT:
                other = "UNDER" if direction == "OVER" else "OVER"
                k = (r[ix["event"]], market, str(r[ix["subject"]] or ""), line)
                mo = overround(odds_of.get((*k, "OVER")), odds_of.get((*k, "UNDER")))
                if mo is None or mo > COUPON_PROFILE.max_overround:
                    store.notes[f"margin_or_one_sided:{group}"] += 1
                    continue
                del other
            tag = "own_na"
            if sport == "tennis":
                tag = "own_ok"
            elif own_ok:
                values = _live_values(
                    sheet_rows.get((eid, market, subj, line, direction)),
                    samples.get(eid, {}), fx_models.get(eid), market, subj,
                    determine_side, gate_values)
                if values is None:
                    store.notes[f"values_missing:{group}"] += 1
                else:
                    tag = "own_ok"
                    recomputed = group_of(failing_gates(line, direction, values))
                    # the artifact's reason stays the group; the recount on
                    # the day's sample on disk is a consistency check only
                    store.notes[f"gate_check:{group}->{recomputed}"] += 1
                    if group != KEPT and model_above_own_sample(
                            "football", float(r[ix["p"]]), values, line,
                            direction, market) is not None:
                        store.notes[f"own_gap_removed:{group}"] += 1
                        continue
            store.add((str(sport), market, direction, group, band_of(float(conf)), tag),
                      eid, float(conf), st["outcome"] == "WIN", float(odds))
    _dump(store, Path(args.state), {"from": args.date_from, "to": args.date_to})
    print(f"live done: notes {dict(store.notes)}", file=sys.stderr)
    return 0


def _live_values(
    sheet_row: Mapping[str, Any] | None, fixture_samples: Mapping[str, Any],
    fx_model: Any, market: str, subject: str,
    determine_side: Callable[[str, Any], str | None],
    gate_values: Callable[[Mapping[str, object], list[float]], list[float]],
) -> list[float] | None:
    """run_confidence.side_observations + gate_values for one football row."""
    mv = (fixture_samples.get("metrics") or {}).get(market)
    if not mv or sheet_row is None:
        return None
    if subject:
        side = determine_side(subject, fx_model) if fx_model is not None else None
        if side is None:
            return None
        obs = list(mv.get(side) or [])
    else:
        obs, seen = [], set()
        for side_key in ("side_a", "side_b", "h2h"):
            for o in mv.get(side_key) or []:
                if o["sofascore_event_id"] in seen:
                    continue
                seen.add(o["sofascore_event_id"])
                obs.append(o)
    raw = [float(o["value"]) for o in obs if o.get("value") is not None]
    if not raw:
        return None
    return gate_values(sheet_row, raw)


# ---------------------------------------------------------------- report


def _dump(store: Store, path: Path, meta: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        pickle.dump({"cells": dict(store.cells), "notes": dict(store.notes),
                     "meta": dict(meta)}, fh)


def _matrix(cells: Iterable[dict[int, list[float]]]) -> dict[int, Arr]:
    out: dict[int, Arr] = {}
    for cell in cells:
        for eid, v in cell.items():
            a = out.get(eid)
            arr = np.asarray(v, dtype=np.float64)
            out[eid] = arr if a is None else a + arr
    return out


def _cols(m: Mapping[int, Arr], ids: Sequence[int]) -> Arr:
    z = np.zeros(NCOL)
    return np.stack([m.get(e, z) for e in ids], axis=1) if ids else np.zeros((NCOL, 0))


def _gap(a: Arr) -> Arr:
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.asarray((a[1] - a[2]) / a[0])


def _roi(a: Arr) -> Arr:
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.asarray(a[6] / a[5])


def _ci(point: float, draws: Arr) -> list[float]:
    d = draws[np.isfinite(draws)]
    if d.size == 0:
        return [point, float("nan"), float("nan")]
    return [point, float(np.quantile(d, 0.025)), float(np.quantile(d, 0.975))]


def _weights(n: int, seed: int) -> Arr:
    rng = np.random.default_rng(seed)
    return np.asarray(rng.multinomial(n, np.full(n, 1.0 / n), size=BOOT),
                      dtype=np.float64)


def scope_stats(fired: Mapping[int, Arr], kept: Mapping[int, Arr],
                seed: int = 7) -> dict[str, Any]:
    ids_f = sorted(fired)
    a = _cols(fired, ids_f)
    tot = a.sum(axis=1)
    out: dict[str, Any] = {
        "n": int(tot[0]), "matches": len(ids_f),
        "confidence": float(tot[2] / tot[0]) if tot[0] else float("nan"),
        "realised": float(tot[1] / tot[0]) if tot[0] else float("nan"),
        "brier": float(tot[3] / tot[0]) if tot[0] else float("nan"),
        "logloss": float(tot[4] / tot[0]) if tot[0] else float("nan"),
        "priced": int(tot[5]),
    }
    if not ids_f:
        return out
    w = _weights(len(ids_f), seed)
    out["gap"] = _ci(float(_gap(tot)), _gap(a @ w.T))
    if tot[5]:
        out["roi"] = _ci(float(_roi(tot)), _roi(a @ w.T))
    ids_k = sorted(kept)
    if ids_k:
        k = _cols(kept, ids_k)
        kt = k.sum(axis=1)
        wk = _weights(len(ids_k), seed + 1)
        out["kept"] = {
            "n": int(kt[0]), "matches": len(ids_k),
            "confidence": float(kt[2] / kt[0]), "realised": float(kt[1] / kt[0]),
            "brier": float(kt[3] / kt[0]), "logloss": float(kt[4] / kt[0]),
            "gap": _ci(float(_gap(kt)), _gap(k @ wk.T)),
        }
        if kt[5]:
            out["kept"]["roi"] = _ci(float(_roi(kt)), _roi(k @ wk.T))
        ids = sorted(set(ids_f) | set(ids_k))
        fa, ka = _cols(fired, ids), _cols(kept, ids)
        wu = _weights(len(ids), seed + 2)
        out["diff"] = _ci(float(_gap(fa.sum(axis=1)) - _gap(ka.sum(axis=1))),
                          _gap(fa @ wu.T) - _gap(ka @ wu.T))
    return out


def verdict(s: Mapping[str, Any]) -> str:
    """The pre-registered rule (docs/sofa/evidence/shape_gates_team_2026-12-08.md)."""
    if s.get("matches", 0) < MIN_MATCHES or "gap" not in s:
        return "INCONCLUSIVE"
    g = s["gap"]
    if g[2] < 0:
        return "NOT_PASSED"
    d = s.get("diff")
    if g[0] >= PASS_TOL and d is not None and d[2] >= 0:
        return "PASS"
    return "INCONCLUSIVE"


def build_tables(state: Mapping[str, Any], tags: frozenset[str],
                 bands: frozenset[str] | None, by: str = "family",
                 ) -> list[dict[str, Any]]:
    """One entry per failing set x sport x family (by="family") or market
    (by="market"): FIRED vs KEPT of the same sport, family / market and the
    FIRED rows' directions. A verdict only for LINE / MODE alone (the rows a
    lifted gate would print); a set with THIN stays refused - counted."""
    cells: Mapping[tuple[str, ...], dict[int, list[float]]] = state["cells"]
    keep = [(k, v) for k, v in cells.items()
            if k[5] in tags and (bands is None or k[4] in bands)]

    def unit(k: tuple[str, ...]) -> str | None:
        return family(k[0], k[1]) if by == "family" else k[1]

    scopes: dict[tuple[str, str, str], set[str]] = collections.defaultdict(set)
    for k, _ in keep:
        u = unit(k)
        if k[3] != KEPT and u is not None:
            scopes[(k[3], k[0], u)].add(k[2])
    out: list[dict[str, Any]] = []
    seed = 7
    for (group, sport, u), dirs in sorted(scopes.items()):
        fired = _matrix(v for k, v in keep
                        if k[3] == group and k[0] == sport and unit(k) == u)
        kept = _matrix(v for k, v in keep if k[3] == KEPT and k[0] == sport
                       and unit(k) == u and k[2] in dirs)
        s = scope_stats(fired, kept, seed)
        seed += 3
        s.update({"gate": group, "sport": sport, "family": u,
                  "directions": sorted(dirs)})
        s["verdict"] = verdict(s) if group in LIFT else "STAYS_REFUSED"
        out.append(s)
    return out


def _pp(t: Sequence[float] | None) -> str:
    if t is None or any(isinstance(x, float) and math.isnan(x) for x in t):
        return "-"
    return f"{100 * t[0]:+.1f} [{100 * t[1]:+.1f}, {100 * t[2]:+.1f}]"


def render(title: str, entries: Sequence[Mapping[str, Any]], priced: bool) -> list[str]:
    head = ("| bramka | sport | rodzina | kier. | n / mecze | pewność | zreal. "
            "| FIRED zreal.-pewn. (pp) | KEPT n / mecze | KEPT zreal.-pewn. (pp) "
            "| FIRED-KEPT (pp) | Brier F / K | LL F / K |")
    sep = "|" + "---|" * 13
    if priced:
        head += " ROI F % | ROI K % |"
        sep += "---|---|"
    head += " werdykt |"
    sep += "---|"
    lines = [f"### {title}", "", head, sep]
    for e in entries:
        k = e.get("kept") or {}
        cells = [
            e["gate"], e["sport"], e["family"], "/".join(e["directions"]),
            f"{e['n']} / {e['matches']}", f"{e['confidence']:.3f}",
            f"{e['realised']:.3f}", _pp(e.get("gap")),
            f"{k.get('n', 0)} / {k.get('matches', 0)}", _pp(k.get("gap")),
            _pp(e.get("diff")),
            f"{e['brier']:.3f} / {k.get('brier', float('nan')):.3f}",
            f"{e['logloss']:.3f} / {k.get('logloss', float('nan')):.3f}",
        ]
        if priced:
            cells += [_pp(e.get("roi")), _pp(k.get("roi"))]
        cells.append(f"**{e['verdict']}**")
        lines.append("| " + " | ".join(cells) + " |")
    return lines + [""]


def report(args: argparse.Namespace) -> int:
    md: list[str] = []
    js: dict[str, Any] = {}
    print_bands = frozenset(band_of(x) for x in (0.65, 0.75, 0.85, 0.92, 0.97))
    if args.replay_state:
        with Path(args.replay_state).open("rb") as fh:
            st = pickle.load(fh)
        js["replay_meta"] = st["meta"]
        js["replay_notes"] = st["notes"]
        main = build_tables(st, frozenset({"replay"}), None)
        js["replay"] = main
        js["replay_by_market"] = build_tables(
            st, frozenset({"replay"}), None, by="market")
        md += render("1. Historia (replay) - wszystkie pasma pewności >= progu nogi",
                     main, False)
        md += render("1m. Historia (replay) - wg rynku (klucz przełącznika)",
                     js["replay_by_market"], False)
        for lo, hi in BANDS:
            b = band_of(lo)
            if b not in print_bands:
                continue
            t = build_tables(st, frozenset({"replay"}), frozenset({b}))
            js[f"replay_band_{b}"] = t
            md += render(f"1.{b} Historia - pasmo pewności {b}", t, False)
    if args.live_state:
        with Path(args.live_state).open("rb") as fh:
            st = pickle.load(fh)
        js["live_meta"] = st["meta"]
        js["live_notes"] = st["notes"]
        own = build_tables(st, frozenset({"own_ok"}), None)
        every = build_tables(st, frozenset({"own_ok", "own_na"}), None)
        js["live_own_ok"], js["live_all"] = own, every
        js["live_own_ok_by_market"] = build_tables(
            st, frozenset({"own_ok"}), None, by="market")
        md += render("2a. Dni rozliczone - z kontrolą MODEL_ABOVE_OWN_SAMPLE "
                     "(tenis: wszystkie dni; piłka: dni z 03/05 na dysku)",
                     own, True)
        md += render("2b. Dni rozliczone - wszystkie dni, piłka bez kontroli "
                     "MODEL_ABOVE_OWN_SAMPLE (wrażliwość)", every, True)
        md += render("2c. Dni rozliczone jak 2a - wg rynku (klucz przełącznika), "
                     "tylko LINE / MODE jako jedyna bramka",
                     [e for e in js["live_own_ok_by_market"] if e["gate"] in LIFT],
                     True)
    text = "\n".join(md)
    print(text)
    if args.md_out:
        Path(args.md_out).write_text(text + "\n", encoding="utf-8")
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(js, indent=1, default=str) + "\n", encoding="utf-8")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    doc = __doc__ or ""
    ap = argparse.ArgumentParser(description=doc.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("replay")
    r.add_argument("--db-path", type=Path, required=True)
    r.add_argument("--from", dest="date_from", required=True)
    r.add_argument("--to", dest="date_to", required=True)
    r.add_argument("--sports", default="football,tennis")
    r.add_argument("--calibration", type=Path)
    r.add_argument("--history-from", help="smoke: cut the held history here")
    r.add_argument("--state", required=True)
    lv = sub.add_parser("live")
    lv.add_argument("--runs-dir", default=str(ROOT / "runs" / "sofa"))
    lv.add_argument("--from", dest="date_from", required=True)
    lv.add_argument("--to", dest="date_to", required=True)
    lv.add_argument("--state", required=True)
    rp = sub.add_parser("report")
    rp.add_argument("--replay-state")
    rp.add_argument("--live-state")
    rp.add_argument("--md-out")
    rp.add_argument("--json-out")
    args = ap.parse_args(argv)
    if args.cmd == "replay":
        return replay(args)
    if args.cmd == "live":
        return live(args)
    return report(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"FAILED: {exc!r}", file=sys.stderr)
        sys.exit(2)
