"""Hockey adapter of the metadata study (2026-12-14): families H1, H2, H3.

Spec (frozen, Polish): docs/sofa/evidence/meta_prereg_2026-12-14.md s.8.2;
harness: scripts/sofa/measure_meta.py (``SportAdapter``). Measurement only:
nothing here writes config/, a database or data/cache/.

Baseline (s.6): the production as-of walk of the hockey score model
(sport_confidence.walk_forward_rows' loop - rebuild every REBUILD_DAYS, the
book updated game by game, games sharing a start forecast before any is
learnt) with today's flags, read at ``ScoreModel.expected`` (the side's
expected regulation goals; Poisson, alpha 0 - the same in every arm). The
walk runs once on the frozen copy ``data/refit_2026-12-09/sofa.db`` (opened
``mode=ro``) and is dumped with the boxes and the schedule to
``data/measure_meta_2026-12-14/hockey/prep.pkl`` (``prepare``, a heavy job:
take ``HEAVY.lock``).

Families (one pure function each; every input of a feature is known at the
build cut-off t_b = 05:00Z of the sofa day, team / player aggregates read
only games starting at or before t_b - 3 h):

* H1 (U only; no exam, D-M6): x = log((1 - sv_start) / (1 - sv_mix)) of the
  OPPONENT's starter on the side's goals; sv = (saves + K sv_league) /
  (shots + K), K = 2000; sv_mix = the TOI-weighted (Europe: game-weighted)
  shrunk save% of the team's goalies over its last 10 box games. Lag control:
  the starter of the opponent's previous box game. Mechanism-free control:
  the own goalie's x on the own goals (market ``hk_reg_for_own``).
* H2 (U = K): own / opponent hours since the previous finished game, b2b
  (< 36 h), third game in 4 days - each a deviation from the team-season mean
  as-of (the rest difference = own - opp hours exactly, so not a column;
  amendment 2026-12-14). Lag: the team's vector at its previous game.
* H3 (U and K): the TOI share (NHL) / points share (Europe) of absent
  regulars (>= 5 of the last 10 box games), minus the mean share of the last
  15 box games. U: absent from today's box; K: absent from the team's
  previous box game (never today's box nor missingPlayers - s.4.3).

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_meta_hockey.py prepare
"""

from __future__ import annotations

import argparse
import bisect
import json
import math
import pickle
import sqlite3
import sys
import time
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from bet.sofa.comparability import is_friendly_event
from bet.sofa.score_model import (
    _rated_values,
    build_model,
    empty_net_params,
    late_goal_in_mean_params,
    load_events,
    overtime_params,
    period_metric,
)
from bet.sofa.shadow import SPORTS
from bet.sofa.sport_confidence import REBUILD_DAYS, parse_history
from scripts.sofa import measure_meta as mm
from scripts.sofa.measure_meta import BaselineRow, FamilySpec, PlaceboDraw, RowKey

COPY_DB = mm.REPO / "data/refit_2026-12-09/sofa.db"
OUT = mm.STUDY_DIR / "hockey"
PREP = OUT / "prep.pkl"
EVENTS_PKL = OUT / "events.pkl"
H = 3600
DAY_START_S = 5 * H  # sofa day of the measured sports starts 05:00Z (s.4.2)
CUT_MARGIN_S = 3 * H  # aggregates read games starting <= t_b - 3 h (s.7)
B2B_S = 36 * H
FOUR_DAYS_S = 96 * H
MAX_REST_S = 30 * 86400  # adapter choice: a longer gap has no rest value
NHL = 234
EURO_SAVES = frozenset({134, 237, 261, 236, 268, 494})  # Liiga .. CHL (inventory)
BOX_COMPS = frozenset({NHL} | EURO_SAVES)
AHL = 844
GOALIE_K = 2000.0  # shots (s.8.2 H1, s.18a)
LEAGUE_MIN_SHOTS = 1000.0
GOALIE_WINDOW = 10
REGULAR_WINDOW = 10
REGULAR_MIN = 5
REF_WINDOW = 15
REF_MIN = 5
MARKET = "hk_reg_for"
MARKET_OWN = "hk_reg_for_own"  # H1 mechanism-free control (own goalie)
Z_LINES = (-1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5)  # 12-04 scheme (s.8.2)

Rec = dict[str, Any]


# --------------------------------------------------------------------------
# clocks
def t_build(ts: int) -> int:
    """05:00Z of the sofa day the start belongs to ([D 05:00Z, D+1 05:00Z))."""
    return (int(ts) - DAY_START_S) // 86400 * 86400 + DAY_START_S


def cutoff(ts: int) -> int:
    """The latest start an as-of aggregate may read for a game at `ts`."""
    return t_build(ts) - CUT_MARGIN_S


# --------------------------------------------------------------------------
# the baseline walk (s.6): sport_confidence.walk_forward_rows' loop, read at
# ScoreModel.expected instead of simulated
def walk_expectations(
    history: Sequence[Any],
    sport: Any,
    start_ts: int,
    end_ts: int,
    *,
    freshness: bool,
    strict_league_rate: bool,
    season_restart: bool,
    nba_shape: bool,
    late_in_mean: bool | None,
) -> list[Rec]:
    """Per rated game in [start_ts, end_ts): the as-of expectations per
    period and side, the basketball noise factor and spreads, the outcomes.
    Same rebuild / update order as sport_confidence.walk_forward_rows."""
    ratings = [g.rating for g in history]
    window = [g for g in history if start_ts <= g.rating.ts < end_ts]
    model: Any = None
    next_rebuild = start_ts
    metric = "bb_reg_for" if sport.key == "basketball" else MARKET
    out: list[Rec] = []
    i = 0
    while i < len(window):
        ts = window[i].rating.ts
        j = i
        while j < len(window) and window[j].rating.ts == ts:
            j += 1
        batch = window[i:j]
        if model is None or ts >= next_rebuild:
            params = empty_net_params(
                overtime_params(None, sport.key, False), sport.key, False
            )
            if late_in_mean is not None:
                params = late_goal_in_mean_params(params, sport.key, late_in_mean)
            model = build_model(
                ratings,
                sport,
                ts,
                params,
                strict_league_rate=strict_league_rate,
                season_restart=season_restart,
                nba_shape=nba_shape,
            )
            next_rebuild = ts + REBUILD_DAYS * 86400
            if freshness and model.recent is None:
                model.recent = {}
        for g in batch:
            r = g.rating
            if g.result is None:
                continue
            exp = model.expected(r.competition_id, r.home_id, r.away_id, r.ts)
            if exp is None:
                continue
            noise = (
                model.game_noise(
                    r.competition_id, r.home_id, r.away_id, r.ts, freshness
                )
                if nba_shape
                else (
                    model.noise_mult(r.home_id, r.away_id, r.ts) if freshness else 1.0
                )
            )
            n_per = len(exp[0])
            yh = [
                r.values.get(period_metric(k + 1), (math.nan, math.nan))[0]
                for k in range(n_per)
            ]
            ya = [
                r.values.get(period_metric(k + 1), (math.nan, math.nan))[1]
                for k in range(n_per)
            ]
            prm = model.params
            out.append(
                {
                    "eid": int(r.event_id),
                    "ts": int(r.ts),
                    "comp": int(r.competition_id),
                    "season": r.season_id,
                    "home": int(r.home_id),
                    "away": int(r.away_id),
                    "women": bool(r.women),
                    "eh": [float(x) for x in exp[0]],
                    "ea": [float(x) for x in exp[1]],
                    "yh": [float(x) for x in yh],
                    "ya": [float(x) for x in ya],
                    "noise": float(noise),
                    "period_sd": float(model.period_sd),
                    "game_sd": prm.bb_game_sd if sport.key == "basketball" else None,
                    "team_sd": float(prm.bb_team_sd),
                    "quarter_sd": float(prm.bb_quarter_sd),
                    "n_home": int(model.book.team_matches(r.home_id, metric)),
                    "n_away": int(model.book.team_matches(r.away_id, metric)),
                }
            )
        for g in batch:
            model.book.update(_rated_values(g.rating, sport))
            model.note_game(g.rating)
            if model.last_played is not None:
                model.last_played[g.rating.home_id] = g.rating.ts
                model.last_played[g.rating.away_id] = g.rating.ts
            if freshness and model.recent is not None:
                model.recent.setdefault(g.rating.home_id, []).append(g.rating.ts)
                model.recent.setdefault(g.rating.away_id, []).append(g.rating.ts)
        i = j
    return out


# --------------------------------------------------------------------------
# schedule (H2 / B3): pure, from the listings only
def schedule_of(
    events: Mapping[int, Mapping[str, Any]],
) -> dict[int, list[tuple[int, int]]]:
    """team -> sorted (start, event id) of its finished games, any competition."""
    out: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for eid, e in events.items():
        try:
            if (e.get("status") or {}).get("type") != "finished":
                continue
            ts = int(e["startTimestamp"])
            home, away = int(e["homeTeam"]["id"]), int(e["awayTeam"]["id"])
        except (KeyError, TypeError, ValueError):
            continue
        out[home].append((ts, int(eid)))
        out[away].append((ts, int(eid)))
    return {t: sorted(set(v)) for t, v in out.items()}


def rest_raw(
    sched: Sequence[tuple[int, int]], ts: int, eid: int
) -> tuple[float, float, float] | None:
    """(hours since the previous game, b2b, third game in 4 days) from the
    team's sorted schedule (start, id); None without a previous game."""
    i = bisect.bisect_left(sched, (ts, -(1 << 62)))
    prev = [t for t, e in sched[max(0, i - 3) : i] if e != eid]
    if not prev:
        return None
    gap = ts - prev[-1]
    if gap > MAX_REST_S:  # an off-season / long break is not rest
        return None
    three = sum(1 for t in prev if ts - t < FOUR_DAYS_S) >= 2
    return gap / H, float(gap < B2B_S), float(three)


def rest_features(records: list[Rec]) -> list[tuple[float, ...] | None]:
    """H2 / B3 feature of every side-game record (sorted by start).

    Record keys: eid, ts, team, opp, season, sched (team -> schedule).
    x = (own hours, own b2b, own 3in4, opp hours, opp b2b, opp 3in4), each
    minus the mean of the same raw value over the team's earlier games of the
    same season starting <= t_b - 3 h (the team-season mean as-of). Reads
    only the schedule - never an outcome. The registered "rest difference"
    is not a column: it is exactly own hours - opp hours (raw and as a
    deviation, the same team-season mean), so the design would be singular
    (class (a) fix, amendment 2026-12-14 H2 / B3); the fit's own / opp hours
    carry it."""
    raw: list[tuple[float, ...] | None] = []
    for r in records:
        own = rest_raw(r["sched"].get(r["team"], ()), r["ts"], r["eid"])
        opp = rest_raw(r["sched"].get(r["opp"], ()), r["ts"], r["eid"])
        raw.append(None if own is None or opp is None else (*own, *opp))
    hist: dict[tuple[int, Any], list[tuple[int, tuple[float, ...]]]] = defaultdict(list)
    out: list[tuple[float, ...] | None] = []
    for r, v in zip(records, raw, strict=True):
        key = (r["team"], r["season"])
        cut = cutoff(r["ts"])
        past = [x for t, x in hist[key] if t <= cut]
        if v is None or not past:
            out.append(None)
        else:
            mean = np.mean(np.array(past), axis=0)
            out.append(tuple(float(a - b) for a, b in zip(v, mean, strict=True)))
        if v is not None:
            hist[key].append((r["ts"], v))
    return out


# --------------------------------------------------------------------------
# absences (H3; basketball B1 / B2 reuse the pieces)
def regular_shares(
    games: Sequence[Rec], metric: str, window: int, min_apps: int
) -> dict[int, float] | None:
    """player -> share of the team's `metric` over `games` (the last
    `window` box games) for players appearing in >= `min_apps` of them."""
    games = list(games)[-window:]
    if not games:
        return None
    apps: dict[int, int] = defaultdict(int)
    tot: dict[int, float] = defaultdict(float)
    team_total = 0.0
    for g in games:
        for pid, v in g["players"].items():
            apps[pid] += 1
            m = float(v.get(metric, 0.0) or 0.0)
            tot[pid] += m
            team_total += m
    if team_total <= 0:
        return None
    return {p: tot[p] / team_total for p in apps if apps[p] >= min_apps}


def absence_features(
    games: list[Rec],
    metric: str,
    *,
    window: int = REGULAR_WINDOW,
    min_apps: int = REGULAR_MIN,
    ref_window: int = REF_WINDOW,
    ref_min: int = REF_MIN,
    k_needs_missing: bool = False,
) -> list[dict[str, Any]]:
    """Per box game of ONE team (sorted by start; keys eid, ts, players
    {pid: stats}, missing set of pids typed `missing`, has_missing): the
    U and K absent shares minus the mean U share of the last `ref_window`
    box games starting <= t_b - 3 h.

    U: regulars not in today's box (an upper bound - today's box).
    K: regulars not in the previous box game's box (start <= t_b - 3 h);
    with `k_needs_missing` (K_persist, s.4.3) also typed `missing` there.
    K never reads today's players nor today's missing list."""
    u_hist: list[tuple[int, float]] = []
    out: list[dict[str, Any]] = []
    for g in games:
        cut = cutoff(g["ts"])
        prior = [h for h in games if h["ts"] <= cut and h["eid"] != g["eid"]]
        shares = regular_shares(prior, metric, window, min_apps)
        res: dict[str, Any] = {
            "eid": g["eid"],
            "u": None,
            "k": None,
            "u_raw": None,
            "k_raw": None,
            "k_source": "none",
            "u_set": frozenset(),
            "k_set": frozenset(),
        }
        if shares is not None:
            u_set = frozenset(p for p in shares if p not in g["players"])
            prev = prior[-1]
            k_set = frozenset(
                p
                for p in shares
                if p not in prev["players"]
                and (not k_needs_missing or p in prev.get("missing", ()))
            )
            res["k_source"] = (
                "prev_game"
                if (not k_needs_missing or prev.get("has_missing"))
                else "none"
            )
            if k_needs_missing and not prev.get("has_missing"):
                k_set = frozenset()
            u_raw = sum(shares[p] for p in u_set)
            k_raw = sum(shares[p] for p in k_set)
            ref = [v for t, v in u_hist if t <= cut][-ref_window:]
            res.update(
                u_raw=u_raw,
                k_raw=k_raw,
                u_set=u_set,
                k_set=k_set,
                prev_eid=prev["eid"],
                prev_ts=prev["ts"],
            )
            if len(ref) >= ref_min:
                mref = float(np.mean(ref))
                res["u"], res["k"] = u_raw - mref, k_raw - mref
            u_hist.append((g["ts"], u_raw))
        out.append(res)
    return out


# --------------------------------------------------------------------------
# goalies (H1)
@dataclass
class GoalieBook:
    """As-of save% sums per goalie and per competition-season."""

    goalie: dict[int, tuple[list[int], list[float], list[float]]] = field(
        default_factory=dict
    )  # pid -> (ts, cum saves, cum shots)
    league: dict[tuple[int, Any], tuple[list[int], list[float], list[float]]] = field(
        default_factory=dict
    )
    comp: dict[int, tuple[list[int], list[float], list[float]]] = field(
        default_factory=dict
    )

    @staticmethod
    def _cum(
        rows: list[tuple[int, float, float]],
    ) -> tuple[list[int], list[float], list[float]]:
        rows.sort()
        ts, sv, sh, a, b = [], [], [], 0.0, 0.0
        for t, s, n in rows:
            a += s
            b += n
            ts.append(t)
            sv.append(a)
            sh.append(b)
        return ts, sv, sh

    @staticmethod
    def _at(
        cum: tuple[list[int], list[float], list[float]] | None, cut: int
    ) -> tuple[float, float]:
        if cum is None:
            return 0.0, 0.0
        i = bisect.bisect_right(cum[0], cut)
        return (cum[1][i - 1], cum[2][i - 1]) if i else (0.0, 0.0)

    @classmethod
    def build(cls, games: Iterable[Rec]) -> GoalieBook:
        """`games`: box games (ts, comp, season, goalies: [{pid: (saves, shots,
        toi)}])."""
        g: dict[int, list[tuple[int, float, float]]] = defaultdict(list)
        lg: dict[tuple[int, Any], list[tuple[int, float, float]]] = defaultdict(list)
        cp: dict[int, list[tuple[int, float, float]]] = defaultdict(list)
        for gm in games:
            for side in gm["goalies"]:
                for pid, (sv, sh, _toi) in side.items():
                    if sh > 0:
                        g[pid].append((gm["ts"], sv, sh))
                        lg[(gm["comp"], gm["season"])].append((gm["ts"], sv, sh))
                        cp[gm["comp"]].append((gm["ts"], sv, sh))
        return cls(
            {k: cls._cum(v) for k, v in g.items()},
            {k: cls._cum(v) for k, v in lg.items()},
            {k: cls._cum(v) for k, v in cp.items()},
        )

    def league_sv(self, comp: int, season: Any, cut: int) -> float | None:
        s, n = self._at(self.league.get((comp, season)), cut)
        if n < LEAGUE_MIN_SHOTS:
            s, n = self._at(self.comp.get(comp), cut)
        return s / n if n >= LEAGUE_MIN_SHOTS else None

    def sv(self, pid: int, sv_league: float, cut: int) -> float:
        s, n = self._at(self.goalie.get(pid), cut)
        return (s + GOALIE_K * sv_league) / (n + GOALIE_K)


def starter_of(
    goalies: Mapping[int, tuple[float, float, float]], nhl: bool
) -> int | None:
    """NHL: the goalie with the most TOI; Europe: the only goalie who
    played (two -> ambiguous, None; D-M16)."""
    if not goalies:
        return None
    if nhl:
        return max(goalies, key=lambda p: (goalies[p][2], -p))
    return next(iter(goalies)) if len(goalies) == 1 else None


def goalie_features(team_games: list[Rec], book: GoalieBook) -> list[dict[str, Any]]:
    """Per box game of ONE team (sorted; keys eid, ts, comp, season, nhl,
    goalies {pid: (saves, shots, toi)}): the starter's x = log((1 - sv_start)
    / (1 - sv_mix)) (U), the previous box game's starter's x (lag) and the
    starter id. sv as of t_b - 3 h; sv_mix over the last 10 box games."""
    out: list[dict[str, Any]] = []
    for i, g in enumerate(team_games):
        cut = cutoff(g["ts"])
        res: dict[str, Any] = {"eid": g["eid"], "u": None, "lag": None, "starter": None}
        lg = book.league_sv(g["comp"], g["season"], cut)
        prior = [h for h in team_games[:i] if h["ts"] <= cut][-GOALIE_WINDOW:]
        if lg is None or not prior:
            out.append(res)
            continue
        w: dict[int, float] = defaultdict(float)
        for h in prior:
            gs = h["goalies"]
            if h["nhl"]:
                for p, (_s, _n, toi) in gs.items():
                    w[p] += toi
            elif gs:
                for p in gs:
                    w[p] += 1.0 / len(gs)
        wt = sum(w.values())
        if wt <= 0:
            out.append(res)
            continue
        sv_mix = sum(wi * book.sv(p, lg, cut) for p, wi in w.items()) / wt
        st = starter_of(g["goalies"], g["nhl"])
        res["starter"] = st
        if st is not None:
            res["u"] = math.log((1 - book.sv(st, lg, cut)) / (1 - sv_mix))
        lag_st = starter_of(prior[-1]["goalies"], prior[-1]["nhl"])
        if lag_st is not None:
            res["lag"] = math.log((1 - book.sv(lag_st, lg, cut)) / (1 - sv_mix))
        res["sv_mix"] = sv_mix
        res["sv_league"] = lg
        out.append(res)
    return out


# --------------------------------------------------------------------------
# shared adapter pieces
def league_group(comp: int) -> str:
    return (
        "NHL"
        if comp == NHL
        else "AHL"
        if comp == AHL
        else ("EURO_BOX" if comp in BOX_COMPS else "OTHER")
    )


def poisson_over(lam: float, line: float) -> float:
    """P(Y > line) for Poisson(lam), line a half-integer."""
    k = int(math.floor(line))
    term = math.exp(-lam)
    cdf = term
    for i in range(1, k + 1):
        term *= lam / i
        cdf += term
    return float(min(max(1.0 - cdf, 1e-12), 1 - 1e-12))


def normal_over(mu: float, sd: float, line: float) -> float:
    z = (line - mu) / sd
    return float(min(max(0.5 * math.erfc(z / math.sqrt(2)), 1e-12), 1 - 1e-12))


def fixed_lines(centre: float, sd: float) -> list[float]:
    """Half-integer lines at the base centre +- z x SD (the 12-04 scheme)."""
    return sorted(
        {math.floor(centre + z * sd) + 0.5 for z in Z_LINES if centre + z * sd > 0}
    )


def _logit(p: np.ndarray) -> np.ndarray:
    q = np.clip(p, 1e-9, 1 - 1e-9)
    return np.asarray(np.log(q / (1 - q)), dtype=float)


def fit_recal(p: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """logit p_cal = a + b logit p, maximum likelihood (Newton)."""
    z = _logit(p)
    a, b = 0.0, 1.0
    for _ in range(50):
        q = 1 / (1 + np.exp(-(a + b * z)))
        w = q * (1 - q)
        g = np.array([np.sum(y - q), np.sum((y - q) * z)])
        hm = np.array([[np.sum(w), np.sum(w * z)], [np.sum(w * z), np.sum(w * z * z)]])
        try:
            step = np.linalg.solve(hm + 1e-9 * np.eye(2), g)
        except np.linalg.LinAlgError:
            break
        a, b = a + float(step[0]), b + float(step[1])
        if float(np.max(np.abs(step))) < 1e-10:
            break
    return a, b


def apply_recal(p: np.ndarray, ab: tuple[float, float]) -> np.ndarray:
    return np.asarray(1 / (1 + np.exp(-(ab[0] + ab[1] * _logit(p)))), dtype=float)


def line_rows(
    kind: str,
    centre: np.ndarray,
    disp: np.ndarray,
    c_r: np.ndarray,
    c_c: np.ndarray,
    y: np.ndarray,
    rows: np.ndarray,
) -> tuple[list[int], list[float], list[float], list[float]]:
    """(row index, p_R, p_cand, y_line) of the fixed lines of each row."""
    ri, pr, pc, yl = [], [], [], []
    for i in rows:
        if not (np.isfinite(c_r[i]) and np.isfinite(c_c[i]) and np.isfinite(y[i])):
            continue
        sd = math.sqrt(max(centre[i], 1e-9)) if kind == "count" else float(disp[i])
        for ln in fixed_lines(float(centre[i]), sd):
            if kind == "count":
                a, b = poisson_over(float(c_r[i]), ln), poisson_over(float(c_c[i]), ln)
            else:
                a, b = (
                    normal_over(float(c_r[i]), sd, ln),
                    normal_over(float(c_c[i]), sd, ln),
                )
            ri.append(int(i))
            pr.append(a)
            pc.append(b)
            yl.append(float(y[i] > ln))
    return ri, pr, pc, yl


def fit_line_calibration(
    spec: FamilySpec,
    frame: mm.Frame,
    c_r: np.ndarray,
    c_c: np.ndarray,
    y: np.ndarray,
) -> dict[str, list[float]]:
    """R2 / R10 line calibration (D26), fitted by the core's ``report --final``
    on DEVELOPMENT arms only (``frame`` = the family's dev rows of its arms
    file, ``y`` = y_dev): fixed lines of the primary market at the base centre
    +- z SD, each arm's line probabilities recalibrated logit a + b on the
    ``dev`` split rows (burn-in out). Frozen into frozen_<F>.json; the exam
    never refits it."""
    if (frame.split == "exam").any():
        raise mm.ExamLeakError("line_calibration: exam rows handed to the fit")
    kind = spec.markets[spec.primary_market]
    dsel = np.flatnonzero(
        (frame.market == spec.primary_market) & (frame.split == "dev")
    )
    _, pr, pc, yl = line_rows(kind, frame.centre, frame.dispersion, c_r, c_c, y, dsel)
    if not yl:
        raise ValueError(f"line_calibration {spec.family}: no development line rows")
    ab_r = fit_recal(np.array(pr), np.array(yl))
    ab_c = fit_recal(np.array(pc), np.array(yl))
    return {
        "r": [ab_r[0], ab_r[1]],
        "c": [ab_c[0], ab_c[1]],
        "n_lines": [float(len(yl))],
    }


def calibrated_line_probs(
    spec: FamilySpec,
    frame: mm.Frame,
    c_r: np.ndarray,
    c_c: np.ndarray,
    y: np.ndarray,
    calibration: Mapping[str, Sequence[float]] | None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """P3 / P4 hook (D26): fixed lines of the primary market at the base
    centre +- z SD, each arm's probabilities mapped through the FROZEN
    development calibration (``fit_line_calibration``). Nothing is fitted
    here (R2: the exam never refits); without a calibration it refuses."""
    if calibration is None:
        raise ValueError(
            f"line_probs {spec.family}: no frozen line calibration (R2 - never refit)"
        )
    ab_r = (float(calibration["r"][0]), float(calibration["r"][1]))
    ab_c = (float(calibration["c"][0]), float(calibration["c"][1]))
    kind = spec.markets[spec.primary_market]
    sel = np.flatnonzero(frame.market == spec.primary_market)
    ri, pr2, pc2, yl2 = line_rows(
        kind, frame.centre, frame.dispersion, c_r, c_c, y, sel
    )
    return (
        frame.event_id[np.array(ri, dtype=np.int64)],
        apply_recal(np.array(pr2), ab_r),
        apply_recal(np.array(pc2), ab_c),
        np.array(yl2),
    )


def donor_draws(
    rows: Mapping[RowKey, tuple[int, int, tuple[Any, ...]]],
    values: Mapping[tuple[int, int], tuple[float, ...]],
    seed: int,
    family: str,
) -> dict[RowKey, PlaceboDraw]:
    """s.11 placebo: each row's feature replaced by the feature of a random
    earlier game (>= 3 back) of the same group. `rows`: key -> (ts, event,
    group key); `values`: (group-member event, team) -> feature. Groups are
    (team, season); the donor's value is the same team's feature there."""
    pools: dict[tuple[Any, ...], list[tuple[int, int]]] = defaultdict(list)
    for _k, (ts, eid, grp) in rows.items():
        pools[grp].append((ts, eid))
    for g in pools:
        pools[g] = sorted(set(pools[g]))
    rng = np.random.default_rng([seed, sum(map(ord, family))])
    out: dict[RowKey, PlaceboDraw] = {}
    for k in sorted(rows):
        ts, eid, grp = rows[k]
        d = mm.draw_earlier(pools[grp], ts, eid, rng)
        if d is None:
            continue
        v = values.get((d[1], int(grp[0])))
        if v is None:
            continue
        out[k] = PlaceboDraw(d[1], d[0], tuple(v))
    return out


# --------------------------------------------------------------------------
# prepare (heavy job, Q5)
def read_box(con: sqlite3.Connection, eid: int) -> tuple[Any, str | None]:
    row = con.execute(
        "SELECT lineups_json, fetched_at FROM sofa_event_stats "
        "WHERE sofascore_event_id = ?",
        (eid,),
    ).fetchone()
    if not row or not row[0]:
        return None, None
    try:
        return json.loads(row[0]), row[1]
    except ValueError:
        return None, row[1]


def _num(st: Mapping[str, Any], key: str) -> float | None:
    v = st.get(key)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def parse_hockey_box(payload: Any, nhl: bool) -> list[dict[str, Any]] | None:
    """Per side: skaters {pid: {toi, points}} and goalies {pid: (saves,
    shots, toi)}; Europe's goalie shots = saves + goals against (filled by
    the caller). None when the box lists no player."""
    if not isinstance(payload, dict):
        return None
    sides = []
    for side in ("home", "away"):
        sk: dict[int, dict[str, float]] = {}
        gk: dict[int, tuple[float, float, float]] = {}
        for p in (payload.get(side) or {}).get("players") or []:
            pl = p.get("player") or {}
            pid = pl.get("id")
            st = p.get("statistics") or {}
            if not isinstance(pid, int) or not st:
                continue
            pos = p.get("position") or pl.get("position")
            toi = _num(st, "secondsPlayed")
            if pos == "G":
                sv = _num(st, "saves")
                if nhl:
                    sa = _num(st, "shotsAgainst")
                    if toi and toi > 0 and sv is not None and sa is not None:
                        gk[pid] = (sv, sa, toi)
                elif sv is not None:
                    gk[pid] = (sv, math.nan, math.nan)
                continue
            if nhl and not (toi and toi > 0):
                continue
            pts = _num(st, "points")
            if pts is None:
                pts = (_num(st, "goals") or 0.0) + (_num(st, "assists") or 0.0)
            sk[pid] = {"toi": toi or 0.0, "points": pts}
        sides.append({"skaters": sk, "goalies": gk})
    if not any(s["skaters"] for s in sides):
        return None
    return sides


def prepare(db: Path, out: Path) -> dict[str, Any]:
    t0 = time.time()
    sport = SPORTS["hockey"]
    events = load_events(str(db), sport)
    print(f"events {len(events)} {time.time() - t0:.0f}s", file=sys.stderr, flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    history = parse_history(events, sport, None)
    walk = walk_expectations(
        history,
        sport,
        mm._ep("2024-10-01"),
        mm.END_TS,
        freshness=False,
        strict_league_rate=True,
        season_restart=True,
        nba_shape=False,
        late_in_mean=False,
    )
    print(f"walk {len(walk)} {time.time() - t0:.0f}s", file=sys.stderr, flush=True)
    sched = schedule_of(events)
    meta: dict[int, dict[str, Any]] = {}
    friendly: set[int] = set()
    for eid, e in events.items():
        try:
            tour = e.get("tournament") or {}
            meta[int(eid)] = {
                "ts": int(e["startTimestamp"]),
                "comp": int(
                    (tour.get("uniqueTournament") or {}).get("id", tour.get("id"))  # type: ignore[arg-type]
                ),
                "season": (e.get("season") or {}).get("id"),
                "home": int(e["homeTeam"]["id"]),
                "away": int(e["awayTeam"]["id"]),
                "status": (e.get("status") or {}).get("type"),
                "hs": e.get("homeScore") or {},
                "as": e.get("awayScore") or {},
            }
        except (KeyError, TypeError, ValueError):
            continue
        if is_friendly_event(e):
            friendly.add(int(eid))
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.execute("PRAGMA busy_timeout = 60000")
    boxes: dict[int, Any] = {}
    fetched: dict[int, str | None] = {}
    want = [
        e
        for e, m in meta.items()
        if m["comp"] in BOX_COMPS
        and m["status"] == "finished"
        and e not in friendly
        and m["ts"] >= mm._ep("2024-07-01")
    ]
    for n, eid in enumerate(want):
        payload, fa = read_box(con, eid)
        sides = parse_hockey_box(payload, meta[eid]["comp"] == NHL)
        if sides is not None:
            boxes[eid] = sides
            fetched[eid] = fa
        if n % 2000 == 0:
            print(
                f"box {n}/{len(want)} {time.time() - t0:.0f}s",
                file=sys.stderr,
                flush=True,
            )
    con.close()
    doc = {
        "walk": walk,
        "sched": sched,
        "meta": meta,
        "friendly": friendly,
        "boxes": boxes,
        "fetched": fetched,
        "db": str(db),
        "flags": {
            "freshness": False,
            "strict_league_rate": True,
            "season_restart": True,
            "late_in_mean": False,
            "hk_shots": None,
            "hk_empty_net": False,
        },
        "code_sha": mm.git_head(mm.REPO),
    }
    with out.open("wb") as f:
        pickle.dump(doc, f, protocol=pickle.HIGHEST_PROTOCOL)
    return {
        "walk": len(walk),
        "boxes": len(boxes),
        "events": len(events),
        "secs": round(time.time() - t0),
    }


# --------------------------------------------------------------------------
# the adapter
def _goals(score: Mapping[str, Any]) -> float:
    """Regulation + overtime goals (no shootout) from a Sofascore score."""
    tot = 0.0
    for k in ("period1", "period2", "period3", "overtime"):
        v = score.get(k)
        if isinstance(v, int):
            tot += v
    return tot


class HockeyAdapter:
    sport = "hockey"

    def __init__(
        self, prep: Mapping[str, Any] | None = None, study: mm.Study | None = None
    ) -> None:
        self._prep = prep
        self.study = study or mm.Study()
        self.sources = (str(PREP),) if prep is None else ()
        self.specs: dict[str, FamilySpec] = {
            "H1": FamilySpec(
                "H1",
                {MARKET: "count", MARKET_OWN: "count"},
                MARKET,
                ("goalie_opp",),
                (1,),
                0.03,
                levels=("U",),
                has_lag=True,
                control_markets=(MARKET_OWN,),
            ),
            "H2": FamilySpec(
                "H2",
                {MARKET: "count"},
                MARKET,
                (
                    "own_hours",
                    "own_b2b",
                    "own_3in4",
                    "opp_hours",
                    "opp_b2b",
                    "opp_3in4",
                ),
                (0, -1, 0, 0, 1, 0),
                0.03,
                bucket="natural",
                has_lag=True,
                shared_component=False,
            ),
            "H3": FamilySpec(
                "H3",
                {MARKET: "count"},
                MARKET,
                ("absent_share",),
                (-1,),
                0.03,
                levels=("U", "K"),
            ),
        }
        self._cache: dict[str, Any] = {}

    # ---- data
    @property
    def prep(self) -> Mapping[str, Any]:
        if self._prep is None:
            with PREP.open("rb") as f:
                self._prep = pickle.load(f)
        return self._prep

    def _games(self, family: str) -> list[Rec]:
        start = mm.PERIODS[family].dev_start
        end = mm.PERIODS[family].dev_end if family == "H1" else mm.END_TS
        fr = self.prep["friendly"]
        out = []
        for g in self.prep["walk"]:
            if not (start <= g["ts"] < end) or g["eid"] in fr:
                continue
            if family in ("H1", "H3") and g["comp"] not in BOX_COMPS:
                continue
            out.append(g)
        return out

    # ---- protocol
    def baseline_rows(self, family: str) -> Iterable[BaselineRow]:
        markets = [MARKET] + ([MARKET_OWN] if family == "H1" else [])
        for g in self._games(family):
            tb = t_build(g["ts"])
            for side, team, exp, n in (
                (0, g["home"], g["eh"], g["n_home"]),
                (1, g["away"], g["ea"], g["n_away"]),
            ):
                for m in markets:
                    yield BaselineRow(
                        g["eid"],
                        g["ts"],
                        tb,
                        g["comp"],
                        m,
                        0,
                        side,
                        float(sum(exp)),
                        0.0,
                        n,
                        team,
                    )

    def outcomes(self, family: str) -> Mapping[RowKey, float]:
        out: dict[RowKey, float] = {}
        markets = [MARKET] + ([MARKET_OWN] if family == "H1" else [])
        for g in self._games(family):
            for side, ys in ((0, g["yh"]), (1, g["ya"])):
                if all(np.isfinite(ys)):
                    for m in markets:
                        out[(g["eid"], m, 0, side)] = float(sum(ys))
        return out

    def clusters(self, family: str) -> Mapping[int, tuple[tuple[int, ...], ...]]:
        return {g["eid"]: ((g["home"],), (g["away"],)) for g in self._games(family)}

    def strata(self, family: str) -> Mapping[str, Mapping[RowKey, str]]:
        lg: dict[RowKey, str] = {}
        bk: dict[RowKey, str] = {}
        markets = [MARKET] + ([MARKET_OWN] if family == "H1" else [])
        for g in self._games(family):
            for side, team in ((0, g["home"]), (1, g["away"])):
                for m in markets:
                    lg[(g["eid"], m, 0, side)] = league_group(g["comp"])
                if family == "H2":
                    raw = rest_raw(self.prep["sched"].get(team, ()), g["ts"], g["eid"])
                    bk[(g["eid"], MARKET, 0, side)] = (
                        "1" if raw is not None and raw[1] == 1.0 else "0"
                    )
        out: dict[str, Mapping[RowKey, str]] = {"league": lg}
        if family == "H2":
            out["bucket"] = bk
        return out

    # ---- features
    def _rest(self) -> dict[tuple[int, int], tuple[float, ...] | None]:
        if "rest" in self._cache:
            return dict(self._cache["rest"])
        recs: list[Rec] = []
        for g in self._games("H2"):
            for team, opp in ((g["home"], g["away"]), (g["away"], g["home"])):
                recs.append(
                    {
                        "eid": g["eid"],
                        "ts": g["ts"],
                        "team": team,
                        "opp": opp,
                        "season": g["season"],
                        "sched": self.prep["sched"],
                    }
                )
        recs.sort(key=lambda r: (r["ts"], r["eid"], r["team"]))
        vals = rest_features(recs)
        res = {(r["eid"], r["team"]): v for r, v in zip(recs, vals, strict=True)}
        self._cache["rest"] = res
        self._cache["rest_recs"] = recs
        return res

    def _team_box_games(self) -> dict[int, list[Rec]]:
        if "tbg" in self._cache:
            return dict(self._cache["tbg"])
        meta, boxes = self.prep["meta"], self.prep["boxes"]
        by_team: dict[int, list[Rec]] = defaultdict(list)
        for eid, sides in boxes.items():
            m = meta.get(eid)
            if m is None:
                continue
            nhl = m["comp"] == NHL
            for s, team, opp_score in (
                (0, m["home"], m["as"]),
                (1, m["away"], m["hs"]),
            ):
                gk = dict(sides[s]["goalies"])
                if not nhl and gk:
                    ga = _goals(opp_score)
                    gk = {
                        p: (sv, sv + ga / len(gk), math.nan)
                        for p, (sv, _a, _b) in gk.items()
                    }
                by_team[team].append(
                    {
                        "eid": eid,
                        "ts": m["ts"],
                        "comp": m["comp"],
                        "season": m["season"],
                        "nhl": nhl,
                        "goalies": gk,
                        "players": {p: v for p, v in sides[s]["skaters"].items()},
                    }
                )
        for t in by_team:
            by_team[t].sort(key=lambda r: (r["ts"], r["eid"]))
        self._cache["tbg"] = dict(by_team)
        return dict(by_team)

    def _goalie(self) -> dict[tuple[int, int], dict[str, Any]]:
        if "goalie" in self._cache:
            return dict(self._cache["goalie"])
        tbg = self._team_box_games()
        book = GoalieBook.build(
            {
                "ts": g["ts"],
                "comp": g["comp"],
                "season": g["season"],
                "goalies": [
                    {
                        p: (sv, sh, toi)
                        for p, (sv, sh, toi) in g["goalies"].items()
                        if not (len(g["goalies"]) > 1 and not g["nhl"])
                    }
                ],
            }
            for games in tbg.values()
            for g in games
        )
        res: dict[tuple[int, int], dict[str, Any]] = {}
        for team, games in tbg.items():
            for g, f in zip(games, goalie_features(games, book), strict=True):
                res[(g["eid"], team)] = f
        self._cache["goalie"] = res
        return res

    def _absence(self) -> dict[tuple[int, int], dict[str, Any]]:
        if "absence" in self._cache:
            return dict(self._cache["absence"])
        res: dict[tuple[int, int], dict[str, Any]] = {}
        for team, games in self._team_box_games().items():
            nhl = [g for g in games if g["nhl"]]
            euro = [g for g in games if not g["nhl"]]
            for sub, metric in ((nhl, "toi"), (euro, "points")):
                for g, f in zip(sub, absence_features(sub, metric), strict=True):
                    res[(g["eid"], team)] = f
        self._cache["absence"] = res
        return res

    def feature_rows(
        self, family: str, level: str, grid_value: float | None
    ) -> Mapping[RowKey, Sequence[float]]:
        out: dict[RowKey, Sequence[float]] = {}
        games = self._games(family)
        if family == "H2":
            rest = self._rest()
            prev = self._prev_row_game(games)
            for g in games:
                for side, team in ((0, g["home"]), (1, g["away"])):
                    if level == "lag":
                        p = prev.get((g["eid"], team))
                        v = rest.get(p) if p is not None else None
                    else:
                        v = rest.get((g["eid"], team))
                    if v is not None:
                        out[(g["eid"], MARKET, 0, side)] = v
        elif family == "H3":
            ab = self._absence()
            for g in games:
                for side, team in ((0, g["home"]), (1, g["away"])):
                    f = ab.get((g["eid"], team))
                    v = None if f is None else f["u" if level == "U" else "k"]
                    if v is not None:
                        out[(g["eid"], MARKET, 0, side)] = (float(v),)
        elif family == "H1":
            gl = self._goalie()
            for g in games:
                for side, team, opp in (
                    (0, g["home"], g["away"]),
                    (1, g["away"], g["home"]),
                ):
                    fo = gl.get((g["eid"], opp))
                    fs = gl.get((g["eid"], team))
                    key = "lag" if level == "lag" else "u"
                    if fo is not None and fo[key] is not None:
                        out[(g["eid"], MARKET, 0, side)] = (float(fo[key]),)
                    if fs is not None and fs[key] is not None:
                        out[(g["eid"], MARKET_OWN, 0, side)] = (float(fs[key]),)
        return out

    def _prev_row_game(
        self, games: Sequence[Rec]
    ) -> dict[tuple[int, int], tuple[int, int]]:
        """(event, team) -> (the team's previous row game, team) - the lag."""
        last: dict[int, int] = {}
        out: dict[tuple[int, int], tuple[int, int]] = {}
        for g in sorted(games, key=lambda r: (r["ts"], r["eid"])):
            for team in (g["home"], g["away"]):
                if team in last:
                    out[(g["eid"], team)] = (last[team], team)
            for team in (g["home"], g["away"]):
                last[team] = g["eid"]
        return out

    def placebo_draw(
        self, family: str, level: str, seed: int, grid_value: float | None
    ) -> Mapping[RowKey, PlaceboDraw]:
        """s.11: the row's feature replaced by the same team-season's feature
        at a random earlier game (>= 3 back). H1: the team is the goalie's
        (the opponent of the row's side) - its starter at an earlier game."""
        feats = self.feature_rows(family, level, grid_value)
        rows: dict[RowKey, tuple[int, int, tuple[Any, ...]]] = {}
        values: dict[tuple[int, int], tuple[float, ...]] = {}
        for g in self._games(family):
            for side, team, opp in (
                (0, g["home"], g["away"]),
                (1, g["away"], g["home"]),
            ):
                k = (g["eid"], MARKET, 0, side)
                owner = opp if family == "H1" else team
                if k in feats:
                    rows[k] = (g["ts"], g["eid"], (owner, g["season"]))
                    values[(g["eid"], owner)] = tuple(feats[k])
        return donor_draws(rows, values, seed, family)

    def line_calibration(
        self,
        family: str,
        frame: mm.Frame,
        c_r: np.ndarray,
        c_c: np.ndarray,
        y: np.ndarray,
    ) -> dict[str, list[float]]:
        return fit_line_calibration(self.specs[family], frame, c_r, c_c, y)

    def line_probs(
        self,
        family: str,
        frame: mm.Frame,
        c_r: np.ndarray,
        c_c: np.ndarray,
        y: np.ndarray,
        calibration: Mapping[str, Sequence[float]] | None = None,
    ) -> tuple[Any, Any, Any, Any]:
        return calibrated_line_probs(
            self.specs[family], frame, c_r, c_c, y, calibration
        )


def make_adapter() -> HockeyAdapter:
    return HockeyAdapter()


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("prepare")
    sp.add_argument("--db", type=Path, default=COPY_DB)
    sp.add_argument("--out", type=Path, default=PREP)
    a = ap.parse_args(argv)
    if a.cmd == "prepare":
        print(json.dumps(prepare(a.db, a.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
