#!/usr/bin/env python3
"""Metadata study (docs/sofa/evidence/meta_prereg_2026-12-14.md): the
volleyball adapter - V1 (side-out per league in the rally model) and V2
(margin spread by context), s.8.6.

Baseline (s.6): the rally-point model exactly as SPORT_CONFIDENCE reads it -
``vb_point_pricer.PARAMS``, the rating walked forward over
``sport_confidence.parse_history(golden_set=True)`` of the frozen copy
(``volleyball_point_model.walk_forward``: each match from the beliefs before
its start). The 4,000-simulation read is replaced by an exact (analytic)
read of the same model, identical in every arm (s.6 allows it): the match
shock d ~ N(mu, var + form_var) on 9 Gauss-Hermite nodes, the set shock
(set_var) on 5, each set the exact Markov set-score table
(``set_score_table``, first server a coin), the match a DP over sets
(best of five, sets to 25, the fifth to 15).

``dump`` (job Q9, heavy-lock) writes ``data/measure_meta_2026-12-14/
volleyball/history.pkl``: every parsed match (plain tuples), its base
forecast, its context (round name, tournament name, season, awarded) and,
for matches from ``LL_FROM``, the exact set-score log likelihood of its
result on ``SO_GRID`` (the side-out likelihood V1 reads as of t_b). The
harness stages read only that pickle.

Rows (matches from 2025-08-01, awarded out):
- V1 (binary line rows, mode ``replace``): ``points_total`` (230060) OVER at
  the base model's 25 / 50 / 75 % quantile lines (floor + 0.5),
  ``set_points_total`` (782) per set 1..5 at the base set quantiles,
  ``set_extra_points`` (100077) YES per set; a set row has an outcome only
  when the set was played (p conditional on it). Feature per grid value
  K_so = logit p_cand - logit p_base at the same line, p_cand = the same
  forecast with the league (competition x gender) side-out as of t_b - 3 h:
  argmax of the summed earlier league log likelihoods (parabolic on the
  grid), shrunk with K_so matches toward the gender target fitted on the
  development matches (2025-08-01..2026-07-31).
- V2 (kind ``spread``): ``points_handicap`` (1069, points margin home - away)
  and ``set_handicap`` (100082, sets margin): centre = the base model's SD of
  the margin, aux = its mean; x = (playoff, cup, congestion).

t_b = 05:00Z of the sofa day; a team / league feature reads matches starting
<= t_b - 3 h. Choices where the spec is silent:
``data/measure_meta_2026-12-14/volleyball/decisions.md``.
"""

from __future__ import annotations

import argparse
import bisect
import math
import pickle
import sys
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import astuple, dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from bet.sofa import vb_point_pricer as vpp
from bet.sofa import volleyball_point_model as vpm
from scripts.sofa import measure_meta as mm

F64 = npt.NDArray[np.float64]

DB = mm.REPO / "data/refit_2026-12-09/sofa.db"
OUT = mm.STUDY_DIR / "volleyball"
HISTORY = OUT / "history.pkl"

DAY_START_H = 5
CUT_H = 3
ROWS_FROM = mm._ep("2025-08-01")
LL_FROM = mm._ep("2024-08-01")  # side-out likelihood memory (decisions.md)
DEV_FROM, DEV_TO = mm._ep("2025-08-01"), mm._ep("2026-08-01")
SO_GRID = tuple(round(0.50 + 0.02 * i, 2) for i in range(14))  # 0.50 .. 0.76
SO_Q = 0.005  # candidate side-out rounded for the node cache
K_SO_GRID = (10.0, 25.0, 50.0, 100.0, 200.0)  # s.18a V1
QUANTILES = (0.25, 0.5, 0.75)
CONGESTION_H, CONGESTION_N = 72, 2  # s.18a V2
PLAYOFF_WORDS = ("PLAYOFF", "PLAY-OFF", "PLAY OFF", "FINAL", "SEMI", "QUARTER")
CUP_WORDS = ("CUP", "COPPA", "COPA", "POKAL", "COUPE", "PUCHAR", "KUPA", "TAÇA",
             "TACA", "CHAMPIONS LEAGUE", "CHALLENGE")
PARAMS = vpp.PARAMS
_GH9 = np.polynomial.hermite_e.hermegauss(9)
_GH5 = np.polynomial.hermite_e.hermegauss(5)
MAXP = 2 * (vpm.SET_TARGET + 80) + 2


def t_b_of(ts: int) -> int:
    day = (ts - DAY_START_H * 3600) // 86400
    return int(day * 86400 + DAY_START_H * 3600)


@dataclass(frozen=True)
class Match:
    event_id: int
    ts: int
    competition: int
    home: int
    away: int
    women: bool
    home_sets: tuple[int, ...]
    away_sets: tuple[int, ...]
    round_name: str
    tournament: str
    season: int
    awarded: bool
    mu: float
    var: float
    so_base: float
    ll: tuple[float, ...]  # exact log lik on SO_GRID (empty before LL_FROM)

    @property
    def t_b(self) -> int:
        return t_b_of(self.ts)


# --------------------------------------------------------------------------
# exact read of the rally model
@dataclass(frozen=True)
class SetDist:
    """One set at a fixed d: P(home wins & total t), P(away wins & total t),
    margin distribution (index m + MAXP), P(extra points)."""

    home_tot: F64
    away_tot: F64
    margin: F64
    extra: float


_SET_CACHE: dict[tuple[float, float, int], SetDist] = {}


def set_dist(d: float, so: float, target: int) -> SetDist:
    key = (vpm._q(d), round(so, 4), target)
    hit = _SET_CACHE.get(key)
    if hit is not None:
        return hit
    table = vpm.set_score_table(key[0], key[1], target)
    ht, at, mg = np.zeros(MAXP), np.zeros(MAXP), np.zeros(2 * MAXP + 1)
    extra = 0.0
    for (a, b), p in table.items():
        if a + b >= MAXP:
            continue
        if a > b:
            ht[a + b] += p
        else:
            at[a + b] += p
        mg[a - b + MAXP] += p
        if max(a, b) > target:
            extra += p
    out = SetDist(ht, at, mg, extra)
    _SET_CACHE[key] = out
    if len(_SET_CACHE) % 2000 == 0:
        vpm.set_score_table.cache_clear()
    return out


def mixed_set(d: float, so: float, target: int, set_var: float) -> SetDist:
    """The set averaged over its own shock (set_var), as the model."""
    if set_var <= 0:
        return set_dist(d, so, target)
    nodes, w = _GH5
    sd = math.sqrt(set_var)
    parts = [set_dist(d + sd * float(z), so, target) for z in nodes]
    ws = w / w.sum()

    def avg(get: str) -> F64:
        return np.asarray(
            np.sum([float(q) * getattr(s, get) for q, s in zip(ws, parts, strict=True)],
                   axis=0), dtype=float)

    return SetDist(
        avg("home_tot"), avg("away_tot"), avg("margin"),
        float(sum(float(q) * s.extra for q, s in zip(ws, parts, strict=True))),
    )


@dataclass(frozen=True)
class MatchDist:
    """Predictive distribution of one match (home first)."""

    total: F64  # P(total points = t)
    margin: F64  # P(points margin = m), index m + 5 MAXP
    set_margin: F64  # P(sets margin = s), index s + 3
    played: F64  # P(set k played), k = 1..5
    set_total: list[F64]  # P(set k total = t | played)
    extra: F64  # P(set k extra points | played)


_NODE_CACHE: dict[tuple[float, float], MatchDist] = {}


def node_dist(d: float, so: float) -> MatchDist:
    """The match at a fixed match-day d: a DP over sets (best of five)."""
    key = (vpm._q(d), round(so, 4))
    hit = _NODE_CACHE.get(key)
    if hit is not None:
        return hit
    s25 = mixed_set(key[0], key[1], vpm.SET_TARGET, PARAMS.set_var)
    s15 = mixed_set(key[0], key[1], vpm.DECIDER_TARGET, PARAMS.set_var)
    mlen = 10 * MAXP + 1
    tot = np.zeros(5 * MAXP)
    mar = np.zeros(mlen)
    smar = np.zeros(7)
    played = np.zeros(5)
    # state (wh, wa) -> (prob mass array over total, over margin)
    state: dict[tuple[int, int], tuple[F64, F64]] = {
        (0, 0): (np.eye(1, 5 * MAXP, 0)[0], np.eye(1, mlen, 5 * MAXP)[0])
    }
    for k in range(5):
        sd = s15 if k == 4 else s25
        nxt: dict[tuple[int, int], tuple[F64, F64]] = {}
        for (wh, wa), (t_arr, m_arr) in state.items():
            mass = float(t_arr.sum())
            played[k] += mass
            ph, pa = float(sd.home_tot.sum()), float(sd.away_tot.sum())
            mh = np.zeros(2 * MAXP + 1)
            ma = np.zeros(2 * MAXP + 1)
            mh[MAXP + 1 :] = sd.margin[MAXP + 1 :]
            ma[:MAXP] = sd.margin[:MAXP]
            for won, tvec, mvec, pw in ((True, sd.home_tot, mh, ph),
                                        (False, sd.away_tot, ma, pa)):
                if pw <= 0:
                    continue
                nt = np.convolve(t_arr, tvec)[: 5 * MAXP]
                nm = np.convolve(m_arr, mvec)[MAXP : MAXP + mlen]
                st = (wh + won, wa + (not won))
                if st in nxt:
                    a0, b0 = nxt[st]
                    nxt[st] = (a0 + nt, b0 + nm)
                else:
                    nxt[st] = (nt, nm)
        state = {}
        for (wh, wa), (t_arr, m_arr) in nxt.items():
            if wh == 3 or wa == 3:
                tot += t_arr
                mar += m_arr
                smar[wh - wa + 3] += float(t_arr.sum())
            else:
                state[(wh, wa)] = (t_arr, m_arr)
    set_total = [s25.home_tot + s25.away_tot] * 4 + [s15.home_tot + s15.away_tot]
    set_total = [v / max(float(v.sum()), 1e-300) for v in set_total]
    ex25 = s25.extra / max(float((s25.home_tot + s25.away_tot).sum()), 1e-300)
    ex15 = s15.extra / max(float((s15.home_tot + s15.away_tot).sum()), 1e-300)
    out = MatchDist(tot, mar, smar, played, set_total,
                    np.array([ex25] * 4 + [ex15]))
    _NODE_CACHE[key] = out
    return out


@dataclass(frozen=True)
class Forecast:
    total: F64
    margin: F64
    set_margin: F64
    played: F64
    set_total: list[F64]  # unconditional on played: sum_w P(played) P(t | d)
    extra: F64  # sum_w P(played) P(extra | d)


def match_dist(mu: float, var: float, so: float) -> Forecast:
    nodes, w = _GH9
    sd = math.sqrt(max(var + PARAMS.form_var, 1e-12))
    ws = w / w.sum()
    parts = [node_dist(mu + sd * float(z), so) for z in nodes]
    tot = sum(float(q) * p.total for q, p in zip(ws, parts, strict=True))
    mar = sum(float(q) * p.margin for q, p in zip(ws, parts, strict=True))
    smar = sum(float(q) * p.set_margin for q, p in zip(ws, parts, strict=True))
    played = sum(float(q) * p.played for q, p in zip(ws, parts, strict=True))
    st = [
        sum(float(q) * p.played[k] * p.set_total[k]
            for q, p in zip(ws, parts, strict=True))
        for k in range(5)
    ]
    ex = sum(float(q) * p.played * p.extra for q, p in zip(ws, parts, strict=True))
    return Forecast(np.asarray(tot), np.asarray(mar), np.asarray(smar),
                    np.asarray(played), [np.asarray(v) for v in st], np.asarray(ex))


def quantile_line(dist: F64, q: float) -> float:
    c = np.cumsum(dist / max(float(dist.sum()), 1e-300))
    return float(int(np.searchsorted(c, q))) + 0.5


def p_over(dist: F64, line: float) -> float:
    tot = float(dist.sum())
    return float(dist[int(math.ceil(line)) :].sum() / tot) if tot > 0 else math.nan


def mean_sd(dist: F64, offset: int) -> tuple[float, float]:
    v = np.arange(len(dist)) - offset
    p = dist / dist.sum()
    m = float((v * p).sum())
    return m, math.sqrt(max(float(((v - m) ** 2 * p).sum()), 1e-12))


# --------------------------------------------------------------------------
# V1: as-of league side-out (pure)
def parabolic_argmax(grid: Sequence[float], ll: Sequence[float]) -> float:
    i = int(np.argmax(ll))
    if 0 < i < len(grid) - 1:
        y0, y1, y2 = ll[i - 1], ll[i], ll[i + 1]
        den = y0 - 2 * y1 + y2
        if den < 0:
            off = 0.5 * (y0 - y2) / den
            return float(grid[i] + max(-1.0, min(1.0, off)) * (grid[1] - grid[0]))
    return float(grid[i])


def valid_result(home_sets: Sequence[int], away_sets: Sequence[int]) -> bool:
    """A result the rally model can read: best of five to 25 (decider 15),
    every set won by 2 at or past its target, no 0-point (forfeit) set.
    Forfeits not flagged ``isAwarded`` (25-0 x3), feed errors (a 1325-point
    set) and other formats (21-point / four-set youth events) are not."""
    n = len(home_sets)
    if n != len(away_sets):
        return False
    wins = sum(1 for a, b in zip(home_sets, away_sets, strict=True) if a > b)
    if max(wins, n - wins) != 3 or n > 5:
        return False
    for k, (a, b) in enumerate(zip(home_sets, away_sets, strict=True)):
        target = vpm.DECIDER_TARGET if k == 4 else vpm.SET_TARGET
        hi, lo = max(a, b), min(a, b)
        if lo == 0:
            return False
        if not ((hi == target and lo <= target - 2) or (hi > target and hi - lo == 2)):
            return False
    return True


def league_sideout(
    earlier_ll: Sequence[Sequence[float]], target: float, k_so: float
) -> float:
    """Shrunk league side-out from the earlier matches' log lik curves."""
    n = len(earlier_ll)
    if n == 0:
        return target
    hat = parabolic_argmax(SO_GRID, np.sum(np.asarray(earlier_ll), axis=0).tolist())
    return (n * hat + k_so * target) / (n + k_so)


def gender_targets(matches: Sequence[Match]) -> dict[bool, float]:
    """s.18a V1: the gender's side-out fitted on development matches only."""
    out: dict[bool, float] = {}
    for women in (False, True):
        lls = [m.ll for m in matches
               if m.ll and m.women == women and DEV_FROM <= m.ts < DEV_TO
               and not m.awarded and valid_result(m.home_sets, m.away_sets)]
        out[women] = (parabolic_argmax(SO_GRID, np.sum(lls, axis=0).tolist())
                      if lls else PARAMS.sideout(women))
    return out


TARGET_MIN_DEV = 50  # dev matches of the gender before the as-of target reads dev only


class GenderTargetBook:
    """R24 (class a): the V1 shrink target AS OF the row's cut. A development
    row reads the gender's side-out fitted on the development matches
    starting <= its cut (t_b - 3 h); with fewer than TARGET_MIN_DEV of them
    (season start), on the gender's matches from LL_FROM starting <= the cut.
    An exam row reads the frozen development target (``gender_targets``,
    s.8.6: fitted on the development rows)."""

    def __init__(self, matches: Sequence[Match]) -> None:
        self.frozen = gender_targets(matches)
        self.ts: dict[tuple[bool, bool], list[int]] = {}
        self.cum: dict[tuple[bool, bool], F64] = {}
        for women in (False, True):
            ok = sorted(
                (m.ts, m.ll) for m in matches
                if m.ll and m.women == women and LL_FROM <= m.ts < DEV_TO
                and not m.awarded and valid_result(m.home_sets, m.away_sets))
            for dev_only in (True, False):
                rows = [(t, ll) for t, ll in ok if not dev_only or t >= DEV_FROM]
                self.ts[(women, dev_only)] = [t for t, _ in rows]
                self.cum[(women, dev_only)] = np.vstack(
                    [np.zeros(len(SO_GRID)),
                     np.cumsum(np.asarray([ll for _, ll in rows], dtype=float)
                               .reshape(-1, len(SO_GRID)), axis=0)])

    def target(self, women: bool, ts: int, cut: int) -> float:
        if ts >= DEV_TO:
            return self.frozen[women]
        for dev_only in (True, False):
            n = bisect.bisect_right(self.ts[(women, dev_only)], cut)
            if n >= (TARGET_MIN_DEV if dev_only else 1):
                s = self.cum[(women, dev_only)][n]
                return parabolic_argmax(SO_GRID, s.tolist())
        return PARAMS.sideout(women)


class LeagueBook:
    """league (competition, women) -> earlier matches' ll, by start."""

    def __init__(self, matches: Sequence[Match]) -> None:
        by: dict[tuple[int, bool], list[tuple[int, int, tuple[float, ...]]]] = (
            defaultdict(list))
        for m in matches:
            if m.ll and not m.awarded and valid_result(m.home_sets, m.away_sets):
                by[(m.competition, m.women)].append((m.ts, m.event_id, m.ll))
        self.by = {k: sorted(v) for k, v in by.items()}
        self.ts = {k: [t for t, _, _ in v] for k, v in self.by.items()}
        self.cum = {
            k: np.vstack([np.zeros(len(SO_GRID)),
                          np.cumsum(np.asarray([x for _, _, x in v]), axis=0)])
            for k, v in self.by.items()
        }

    def as_of(self, league: tuple[int, bool], cut: int, exclude: int
              ) -> tuple[int, F64]:
        """(n, summed ll) of the league's matches starting <= cut; the
        studied match (`exclude`) starts after its cut, so it is never read."""
        if league not in self.by:
            return 0, np.zeros(len(SO_GRID))
        j = bisect.bisect_right(self.ts[league], cut)
        if j and self.by[league][j - 1][1] == exclude:
            raise ValueError(f"{exclude}: the studied match is inside its own cut")
        return j, np.asarray(self.cum[league][j], dtype=float)

    def sideout(self, league: tuple[int, bool], cut: int, exclude: int,
                target: float, k_so: float) -> float:
        n, s = self.as_of(league, cut, exclude)
        if n == 0:
            return target
        hat = parabolic_argmax(SO_GRID, s.tolist())
        return (n * hat + k_so * target) / (n + k_so)


# --------------------------------------------------------------------------
# V2 context (pure)
def is_playoff(round_name: str) -> bool:
    up = round_name.upper()
    return any(w in up for w in PLAYOFF_WORDS)


def is_cup(tournament: str) -> bool:
    up = tournament.upper()
    return any(w in up for w in CUP_WORDS)


def congested(starts: Sequence[int], ts: int, t_b: int, exclude_ts: int) -> bool:
    """>= 2 of the team's matches in the 72 h before the match, each starting
    <= t_b - 3 h (known at the build)."""
    lo, hi = ts - CONGESTION_H * 3600, t_b - CUT_H * 3600
    return sum(1 for t in starts if lo <= t <= hi and t != exclude_ts) >= CONGESTION_N


def v2_x(m: Match, starts_home: Sequence[int], starts_away: Sequence[int]
         ) -> tuple[float, float, float]:
    return (
        float(is_playoff(m.round_name)),
        float(is_cup(m.tournament)),
        float(congested(starts_home, m.ts, m.t_b, m.ts)
              or congested(starts_away, m.ts, m.t_b, m.ts)),
    )


# --------------------------------------------------------------------------
# dump (job Q9)
def dump(db: Path = DB, out: Path = HISTORY) -> dict[str, Any]:
    from bet.sofa import shadow
    from bet.sofa import sport_confidence as scf
    from bet.sofa.comparability import is_awarded_event
    from bet.sofa.score_model import load_events

    sp = shadow.SPORTS["volleyball"]
    events = load_events(db, sp)
    games = scf.parse_history(events, sp, golden_set=True)
    raw = {int(g.rating.event_id): g.event for g in games}
    del events
    hist = [m for m in vpp.history_matches(games) if m.ts < mm.END_TS]
    del games
    fc = vpm.walk_forward(hist, [m.event_id for m in hist], PARAMS)
    rows: list[Match] = []
    for m in hist:
        e = raw.get(m.event_id, {})
        f = fc.get(m.event_id)
        if f is None:
            continue
        ll: tuple[float, ...] = ()
        if m.ts >= LL_FROM and 3 <= len(m.home_sets) <= 5:
            ll = tuple(
                vpm.match_loglik(
                    vpm.VbForecast(f.mu, f.var, so, m.women), m.home_sets,
                    m.away_sets, PARAMS)
                for so in SO_GRID
            )
        ut = ((e.get("tournament") or {}).get("uniqueTournament") or {})
        rows.append(Match(
            m.event_id, m.ts, m.competition, m.home, m.away, m.women,
            m.home_sets, m.away_sets,
            str((e.get("roundInfo") or {}).get("name") or ""),
            str(ut.get("name") or (e.get("tournament") or {}).get("name") or ""),
            int((e.get("season") or {}).get("id") or 0),
            bool(is_awarded_event(e)), f.mu, f.var, f.sideout, ll))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as fh:
        pickle.dump([astuple(r) for r in rows], fh, protocol=pickle.HIGHEST_PROTOCOL)
    return {"matches": len(rows), "with_ll": sum(1 for r in rows if r.ll)}


def load_history(path: Path = HISTORY) -> list[Match]:
    with path.open("rb") as fh:
        rows = [Match(*t) for t in pickle.load(fh)]
    return sorted(rows, key=lambda m: (m.ts, m.event_id))


# --------------------------------------------------------------------------
# the adapter
V1 = mm.FamilySpec(
    family="V1",
    markets={"points_total": "binary", "set_points_total": "binary",
             "set_extra_points": "binary"},
    primary_market="points_total",
    features=("logit_cand_minus_base",),
    direction=(0,),
    c_mat=0.01,
    mode="replace",
    grid=K_SO_GRID,
    bucket="abs_x",
)
V2 = mm.FamilySpec(
    family="V2",
    markets={"points_handicap": "spread", "set_handicap": "spread"},
    primary_market="points_handicap",
    features=("playoff", "cup", "congestion"),
    direction=(0, 0, 0),
    c_mat=0.10,
    bucket="natural",
    shared_component=False,
)
SET_K = 10_000  # subject of a set row: k x SET_K + line code


def line_code(line: float) -> int:
    return int(round(line * 10))


class VolleyballAdapter:
    sport = "volleyball"

    def __init__(self, history: Path = HISTORY) -> None:
        self.specs: dict[str, mm.FamilySpec] = {"V1": V1, "V2": V2}
        self.history_path = history
        self.sources = (history,)

    @cached_property
    def matches(self) -> list[Match]:
        return load_history(self.history_path)

    @cached_property
    def rows_matches(self) -> list[Match]:
        # R16: valid_result decides a ROW only on development matches; an exam
        # match's own result is never read before unsealing (R14 exam hook).
        return [m for m in self.matches
                if ROWS_FROM <= m.ts < mm.END_TS and not m.awarded
                and (m.ts >= DEV_TO or valid_result(m.home_sets, m.away_sets))]

    @cached_property
    def by_id(self) -> dict[int, Match]:
        return {m.event_id: m for m in self.matches}

    @cached_property
    def base(self) -> dict[int, Forecast]:
        return {m.event_id: match_dist(m.mu, m.var, m.so_base)
                for m in self.rows_matches}

    @cached_property
    def lines(self) -> dict[int, list[tuple[str, int, float]]]:
        """event -> (market, subject, line) of its V1 rows (base quantiles)."""
        out: dict[int, list[tuple[str, int, float]]] = {}
        for m in self.rows_matches:
            f = self.base[m.event_id]
            rs = [("points_total", line_code(ln), ln)
                  for ln in sorted({quantile_line(f.total, q) for q in QUANTILES})]
            for k in range(5):
                for ln in sorted({quantile_line(f.set_total[k], q) for q in QUANTILES}):
                    rs.append(("set_points_total", (k + 1) * SET_K + line_code(ln), ln))
                rs.append(("set_extra_points", k + 1, math.nan))
            out[m.event_id] = rs
        return out

    @cached_property
    def targets(self) -> GenderTargetBook:
        return GenderTargetBook(self.matches)

    @cached_property
    def leagues(self) -> LeagueBook:
        return LeagueBook(self.matches)

    @cached_property
    def starts(self) -> dict[int, list[int]]:
        out: dict[int, list[int]] = defaultdict(list)
        for m in self.matches:
            out[m.home].append(m.ts)
            out[m.away].append(m.ts)
        return {k: sorted(v) for k, v in out.items()}

    # ----- pricing
    @staticmethod
    def line_ps(f: Forecast, rows: Sequence[tuple[str, int, float]]) -> list[float]:
        out = []
        for market, subject, ln in rows:
            if market == "points_total":
                out.append(p_over(f.total, ln))
            elif market == "set_points_total":
                out.append(p_over(f.set_total[subject // SET_K - 1], ln))
            else:
                k = subject - 1
                pl = float(f.played[k])
                out.append(float(f.extra[k]) / pl if pl > 0 else math.nan)
        return out

    @cached_property
    def _x_memo(self) -> dict[tuple[int, int], tuple[float, ...]]:
        return {}

    @cached_property
    def _base_link(self) -> dict[int, F64]:
        return {}

    def _cand_x(self, m: Match, so: float) -> list[float]:
        """x of the match's V1 rows at side-out ``so`` (rounded to SO_Q).
        A pure function of (match, rounded side-out): memoised, so the
        placebo's 200 draws x 5 grid values reuse earlier reads (compute
        only, the numbers are unchanged)."""
        q = int(round(so / SO_Q))
        key = (m.event_id, q)
        hit = self._x_memo.get(key)
        if hit is not None:
            return list(hit)
        rows = self.lines[m.event_id]
        lb = self._base_link.get(m.event_id)
        if lb is None:
            pb = self.line_ps(self.base[m.event_id], rows)
            lb = mm.link("binary", np.asarray(pb, dtype=float))
            self._base_link[m.event_id] = lb
        f = match_dist(m.mu, m.var, q * SO_Q)
        pc = self.line_ps(f, rows)
        lc = mm.link("binary", np.asarray(pc, dtype=float))
        out = tuple(float(v) for v in lc - lb)
        self._x_memo[key] = out
        return list(out)

    # ----- protocol
    def baseline_rows(self, family: str) -> list[mm.BaselineRow]:
        rows: list[mm.BaselineRow] = []
        for m in self.rows_matches:
            f = self.base[m.event_id]
            if family == "V1":
                ps = self.line_ps(f, self.lines[m.event_id])
                for (market, subject, _), p in zip(self.lines[m.event_id], ps,
                                                   strict=True):
                    if math.isfinite(p):
                        rows.append(mm.BaselineRow(
                            m.event_id, m.ts, m.t_b, m.competition, market, subject,
                            -1, min(max(p, 1e-6), 1 - 1e-6), math.nan, 0, m.home))
                continue
            for market, dist, off in (("points_handicap", f.margin, 5 * MAXP),
                                      ("set_handicap", f.set_margin, 3)):
                mu, sd = mean_sd(dist, off)
                rows.append(mm.BaselineRow(m.event_id, m.ts, m.t_b, m.competition,
                                           market, 0, -1, sd, math.nan, 0, m.home,
                                           mu))
        return rows

    def _row_keys(self, family: str, m: Match) -> list[mm.RowKey]:
        if family == "V1":
            return [(m.event_id, mk, s, -1) for mk, s, _ in self.lines[m.event_id]]
        return [(m.event_id, "points_handicap", 0, -1),
                (m.event_id, "set_handicap", 0, -1)]

    def feature_rows(
        self, family: str, level: str, grid_value: float | None
    ) -> dict[mm.RowKey, tuple[float, ...]]:
        out: dict[mm.RowKey, tuple[float, ...]] = {}
        for m in self.rows_matches:
            if family == "V2":
                x = v2_x(m, self.starts.get(m.home, []), self.starts.get(m.away, []))
                for k in self._row_keys(family, m):
                    out[k] = x
                continue
            assert grid_value is not None
            cut = m.t_b - CUT_H * 3600
            so = self.leagues.sideout((m.competition, m.women), cut, m.event_id,
                                      self.targets.target(m.women, m.ts, cut),
                                      grid_value)
            for k, v in zip(self._row_keys(family, m), self._cand_x(m, so),
                            strict=True):
                if math.isfinite(v):
                    out[k] = (v,)
        return out

    def outcomes(self, family: str) -> dict[mm.RowKey, float]:
        out: dict[mm.RowKey, float] = {}
        for m in self.rows_matches:
            hs, as_ = m.home_sets, m.away_sets
            if family == "V2":
                out[(m.event_id, "points_handicap", 0, -1)] = float(sum(hs) - sum(as_))
                wh = sum(1 for a, b in zip(hs, as_, strict=True) if a > b)
                out[(m.event_id, "set_handicap", 0, -1)] = float(2 * wh - len(hs))
                continue
            for market, subject, ln in self.lines[m.event_id]:
                key = (m.event_id, market, subject, -1)
                if market == "points_total":
                    out[key] = float(sum(hs) + sum(as_) > ln)
                    continue
                k = (subject // SET_K if market == "set_points_total" else subject) - 1
                if k >= len(hs):
                    continue  # set not played: the row is void
                if market == "set_points_total":
                    out[key] = float(hs[k] + as_[k] > ln)
                else:
                    target = vpm.DECIDER_TARGET if k == 4 else vpm.SET_TARGET
                    out[key] = float(max(hs[k], as_[k]) > target)
        return out

    def exam_row_filter(
        self, family: str, frame: mm.Frame, y: F64
    ) -> npt.NDArray[np.bool_]:
        """R14 / R16: the development data-quality filter ``valid_result``
        for the EXAM rows - called by the core only inside ``exam`` (frozen
        code, at unsealing); True = keep. A row is dropped when its match's
        result is one the rally model cannot read (unflagged forfeit, feed
        error, another format). ``y`` is not used: the decision is the
        match's set scores, the same rule as the development rows."""
        by = self.by_id
        ok: dict[int, bool] = {}
        keep = np.empty(len(frame), dtype=bool)
        for i, e in enumerate(frame.event_id.tolist()):
            eid = int(e)
            if eid not in ok:
                m = by[eid]
                ok[eid] = valid_result(m.home_sets, m.away_sets)
            keep[i] = ok[eid]
        return keep

    def clusters(self, family: str) -> dict[int, tuple[tuple[int, ...], ...]]:
        return {m.event_id: ((m.home,), (m.away,)) for m in self.matches}

    def strata(self, family: str) -> dict[str, dict[mm.RowKey, str]]:
        gender: dict[mm.RowKey, str] = {}
        region: dict[mm.RowKey, str] = {}
        fmt: dict[mm.RowKey, str] = {}
        bucket: dict[mm.RowKey, str] = {}
        for m in self.rows_matches:
            x = (v2_x(m, self.starts.get(m.home, []), self.starts.get(m.away, []))
                 if family == "V2" else None)
            wins = max(sum(1 for a, b in zip(m.home_sets, m.away_sets, strict=True)
                           if a > b),
                       sum(1 for a, b in zip(m.home_sets, m.away_sets, strict=True)
                           if b > a))
            for k in self._row_keys(family, m):
                gender[k] = "W" if m.women else "M"
                region[k] = "NCAA" if "NCAA" in m.tournament.upper() else "other"
                fmt[k] = "bo3" if wins == 2 else "bo5"
                if x is not None:
                    bucket[k] = "1" if any(v > 0 for v in x) else "0"
        out = {"gender": gender, "region": region, "format": fmt}
        if family == "V2":
            out["bucket"] = bucket
        return out

    def placebo_draw(
        self, family: str, level: str, seed: int, grid_value: float | None
    ) -> dict[mm.RowKey, mm.PlaceboDraw]:
        rng = np.random.default_rng(seed)
        out: dict[mm.RowKey, mm.PlaceboDraw] = {}
        if family == "V2":
            pools: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
            for m in self.matches:
                pools[(m.home, m.season)].append((m.ts, m.event_id))
                pools[(m.away, m.season)].append((m.ts, m.event_id))
            for m in self.rows_matches:
                d = mm.draw_earlier(pools[(m.home, m.season)], m.ts, m.event_id, rng)
                if d is None:
                    continue
                dm = self.by_id[d[1]]
                x = v2_x(dm, self.starts.get(dm.home, []), self.starts.get(dm.away, []))
                for k in self._row_keys(family, m):
                    out[k] = mm.PlaceboDraw(d[1], d[0], x)
            return out
        # V1: the side-out of a random other league of the same gender, as of
        # this match's cut; donor = that league's last match before the cut
        assert grid_value is not None
        by_gender: dict[bool, list[tuple[int, bool]]] = defaultdict(list)
        for lg in sorted(self.leagues.by):
            by_gender[lg[1]].append(lg)
        for m in self.rows_matches:
            cut = m.t_b - CUT_H * 3600
            own = (m.competition, m.women)
            cands = [lg for lg in by_gender[m.women]
                     if lg != own and self.leagues.ts[lg]
                     and self.leagues.ts[lg][0] <= cut]
            if not cands:
                continue
            lg = cands[int(rng.integers(0, len(cands)))]
            j = bisect.bisect_right(self.leagues.ts[lg], cut)
            dts, deid, _ = self.leagues.by[lg][j - 1]
            so = self.leagues.sideout(lg, cut, m.event_id,
                                      self.targets.target(m.women, m.ts, cut),
                                      grid_value)
            for k, v in zip(self._row_keys(family, m), self._cand_x(m, so),
                            strict=True):
                if math.isfinite(v):
                    out[k] = mm.PlaceboDraw(deid, dts, (v,))
        return out


def make_adapter() -> VolleyballAdapter:
    return VolleyballAdapter()


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="volleyball adapter, metadata study")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dump")
    d.add_argument("--db", type=Path, default=DB)
    d.add_argument("--out", type=Path, default=HISTORY)
    a = ap.parse_args(argv)
    print(dump(a.db, a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())

