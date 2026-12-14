#!/usr/bin/env python3
"""Metadata study (docs/sofa/evidence/meta_prereg_2026-12-14.md): the CS2
adapter - families C1 (roster continuity, s.8.5) and C2 (series lopsidedness
by tier / stage / format / day load, s.8.5).

Baseline (s.6): ``sport_confidence.cs2_walk_forward_rows`` on the frozen copy
``data/refit_2026-12-09/sofa.db`` (mode=ro) - the map / player Elo replayed in
time order with the production flags (map identity and decider posterior off,
as live), its calibration refitted every 7 days on earlier predictions. The
history is dumped once (``dump``) to ``data/measure_meta_2026-12-14/cs2/``;
every harness stage reads that pickle, never the database.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_meta_cs2.py dump
    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_meta.py baseline \\
        --sport cs2 --family C1

Rows. C1: one ``map_winner`` row per played map and one ``match_winner`` row
per series, both from the home side (T1; the T2 row is the complement), p the
baseline's. C2: bo3 / bo5 series only (kappa does not move a bo1), kind
``custom`` - the log score of the final score under
``series_distribution_mixed(p_map, best_of, kappa)``: ``maps_total`` OVER per
line of ``CS2_SERIES_LINES``, ``maps_handicap`` T1 per line, ``exact_maps``
(multinomial); centre = kappa (``SERIES_KAPPA``), aux = best_of x 1000 + line
code + p_map. y of every C2 row = home maps x 10 + away maps.

As-of (s.4.2, s.7): t_b = 05:00Z of the sofa day (start in [D 05:00Z, D+1
05:00Z)); a team feature reads only series starting <= t_b - 4 h (lineups
are post-series facts - ``cs2_player_map``); never the studied series.

C1 K (s.8.5, s.7): L0 = the five of the team's last series <= t_b - 4 h
(players of its last map with >= 4 player rows); n_new = players of L0
absent from the team's k = 3 earlier lineups; dev = n_new - mean(n_new of
the team's 10 series before L0). x0 = chg_any = 1[n_new_home > 0 or n_new_away
> 0] (multiplied by eta_R in the core: the shrink term), x1 = dev_away -
dev_home (home perspective of beta2 (chg_T2 - chg_T1)). U (oracle, screen
only): x0 = 1[an actual series lineup differs from the last fielded one], x1 =
player-Elo gap of the actual lineups - gap of the last lineups (logits).
Lag control (S2): K with L0 two lineups further back.

C2 (s.8.5): x = (tier1 [IEM / PGL / BLAST / ESL Pro League / Major in the
name], playoff [name says playoff / final], bo5, maps the two teams played in
series starting in (t_b - 24 h, t_b - 4 h]).

Adapter choices where the spec is silent are in
``data/measure_meta_2026-12-14/cs2/decisions.md``. Nothing in config/,
data/cache or a database is written; no network.
"""

from __future__ import annotations

import argparse
import math
import pickle
import sqlite3
import sys
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import astuple, dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from bet.sofa import cs2_engine, sport_confidence
from scripts.sofa import measure_meta as mm

F64 = npt.NDArray[np.float64]

DB = mm.REPO / "data/refit_2026-12-09/sofa.db"
OUT = mm.STUDY_DIR / "cs2"
HISTORY = OUT / "history.pkl"

DAY_START_H = 5  # sofa day of the measured sports (CLAUDE.md "Measured sports")
CUT_H = 4  # tennis / CS2: series starting <= t_b - 4 h (s.7)
K_SERIES = 3  # s.18a C1
REF_SERIES = 10
STANDIN_MAPS = 10
LAG_SERIES = 2
LOAD_WINDOW_H = 24
TIER1 = ("IEM", "PGL", "BLAST", "ESL PRO LEAGUE", "MAJOR")  # s.8.5, frozen
PLAYOFF_WORDS = ("PLAYOFF", "PLAY-OFF", "FINAL")
C2_FORMATS = (3, 5)
KAPPA_LOG_MIN, KAPPA_LOG_MAX = math.log(1e-2), math.log(1e5)


def t_b_of(ts: int) -> int:
    """05:00Z of the sofa day holding a start (s.4.2)."""
    day = (ts - DAY_START_H * 3600) // 86400
    return int(day * 86400 + DAY_START_H * 3600)


@dataclass(frozen=True)
class Series:
    event_id: int
    ts: int
    t_b: int
    home: int
    away: int
    best_of: int | None
    home_maps: int | None
    away_maps: int | None
    tournament: str
    ut_id: int
    lineup_home: tuple[int, ...]  # post-series
    lineup_away: tuple[int, ...]
    maps: tuple[tuple[int, bool], ...]  # (map order, home won)
    p_maps: tuple[tuple[int, float], ...]  # (map order, baseline p home)
    p_match: float | None
    p_map: float | None  # baseline p of the series' map (C2)
    last_home: tuple[int, ...]  # lineup the player Elo held at the start
    last_away: tuple[int, ...]
    oracle: float | None  # U: actual - last lineup Elo gap, logits
    n_rated: int

    @property
    def complete(self) -> bool:
        if not self.best_of or self.home_maps is None or self.away_maps is None:
            return False
        need = self.best_of // 2 + 1
        return max(self.home_maps, self.away_maps) == need and (
            self.home_maps != self.away_maps
        )


# --------------------------------------------------------------------------
# dump (once): baseline + lineups from the frozen copy
def _lineup(m: cs2_engine.MapRow, team: int) -> tuple[int, ...]:
    return tuple(sorted(pid for t, pid, _, _ in m.players if t == team))


def _series_lineup(maps: Sequence[cs2_engine.MapRow], team: int) -> tuple[int, ...]:
    for m in reversed(maps):
        lu = _lineup(m, team)
        if len(lu) >= cs2_engine.MIN_LINEUP:
            return lu
    return ()


def dump(db: Path = DB, out: Path = HISTORY) -> dict[str, Any]:
    """Every finished series before 2026-12-09 with its baseline p (the
    production walk) and its lineups; LOOKBACK widened so the replay starts
    at the first stored series (2025-10-01), as the walk-forward does."""
    cs2_engine.LOOKBACK_DAYS = 100_000  # in-process: the whole history
    maps, series = sport_confidence.load_cs2(str(db), mm.END_TS)
    rows = sport_confidence.cs2_walk_forward_rows(maps, series, 0, mm.END_TS, "meta")
    p_maps: dict[int, dict[int, float]] = defaultdict(dict)
    p_match: dict[int, float] = {}
    for r in rows:
        if r["side"] != "T1":
            continue
        eid = int(str(r["game"]).split(":")[1])
        if r["family"] == "map_winner":
            p_maps[eid][int(r["period"])] = float(r["p"])
        elif r["family"] == "match_winner":
            p_match[eid] = float(r["p"])
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        meta = {
            int(e): (str(t or ""), int(u or 0))
            for e, t, u in conn.execute(
                "SELECT sofascore_event_id, tournament, unique_tournament_id "
                "FROM cs2_series WHERE start_ts < ?",
                (mm.END_TS,),
            )
        }
    finally:
        conn.close()
    by: dict[int, list[cs2_engine.MapRow]] = {}
    for m in maps:
        by.setdefault(m.event_id, []).append(m)
    players = cs2_engine.PlayerEloBook()
    book = cs2_engine.EloBook()
    out_rows: list[Series] = []
    for eid, smaps in by.items():
        h, a = smaps[0].home_id, smaps[0].away_id
        lh, la = _series_lineup(smaps, h), _series_lineup(smaps, a)
        last_h, last_a = players.lineup.get(h, ()), players.lineup.get(a, ())
        g_last = players.gap(h, a)
        oracle = None
        if g_last is not None and lh and la:
            g_act = (players.mean(lh) - players.mean(la)) * math.log(10.0) / 400.0
            oracle = g_act - g_last
        srow = series.get(eid)
        pm = p_maps.get(eid, {})
        tour, ut = meta.get(eid, ("", 0))
        out_rows.append(
            Series(
                eid,
                smaps[0].start_ts,
                t_b_of(smaps[0].start_ts),
                h,
                a,
                srow.best_of if srow else smaps[0].best_of,
                srow.home_maps if srow else None,
                srow.away_maps if srow else None,
                tour,
                ut,
                lh,
                la,
                tuple((m.order, m.home_won) for m in smaps),
                tuple(sorted(pm.items())),
                p_match.get(eid),
                pm[min(pm)] if pm else None,
                tuple(last_h),
                tuple(last_a),
                oracle,
                min(book.played[h], book.played[a]),
            )
        )
        for m in smaps:
            w, lo = (m.home_id, m.away_id) if m.home_won else (m.away_id, m.home_id)
            book.update(w, lo)
            players.update(m)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as f:
        # plain tuples: the pickle must not name a class of __main__
        pickle.dump([astuple(r) for r in out_rows], f,
                    protocol=pickle.HIGHEST_PROTOCOL)
    return {
        "series": len(out_rows),
        "with_p": sum(1 for s in out_rows if s.p_maps),
        "path": str(out),
    }


def load_history(path: Path = HISTORY) -> list[Series]:
    with path.open("rb") as f:
        rows = [Series(*t) for t in pickle.load(f)]
    return sorted(rows, key=lambda s: (s.ts, s.event_id))


# --------------------------------------------------------------------------
# features: pure functions of earlier series only (s.4.2, s.7)
Entry = tuple[int, int, tuple[int, ...]]  # (start, event id, lineup)


def timelines(series: Iterable[Series]) -> dict[int, list[Entry]]:
    """team -> its series with a lineup, by start."""
    out: dict[int, list[Entry]] = defaultdict(list)
    for s in series:
        for team, lu in ((s.home, s.lineup_home), (s.away, s.lineup_away)):
            if lu:
                out[team].append((s.ts, s.event_id, lu))
    for v in out.values():
        v.sort()
    return dict(out)


def n_new_series(
    lineups: Sequence[tuple[int, ...]], k: int = K_SERIES
) -> list[int | None]:
    """n_new of each lineup against the k earlier ones (None without k)."""
    out: list[int | None] = []
    for j, lu in enumerate(lineups):
        if j < k:
            out.append(None)
            continue
        seen = set().union(*(set(x) for x in lineups[j - k : j]))
        out.append(len(set(lu) - seen))
    return out


def churn(
    timeline: Sequence[Entry], cut: int, exclude: int, lag: int = 0
) -> tuple[int, float] | None:
    """(n_new, dev) of the team's last lineup starting <= cut (the studied
    series excluded), lag lineups further back for the S2 control."""
    hist = [e for e in timeline if e[0] <= cut and e[1] != exclude]
    if lag:
        hist = hist[: max(0, len(hist) - lag)]
    nn = n_new_series([e[2] for e in hist])
    if not nn or nn[-1] is None:
        return None
    window = nn[max(0, len(nn) - 1 - REF_SERIES) : len(nn) - 1]
    past = [v for v in window if v is not None]
    if not past:
        return None
    today = int(nn[-1])
    return today, today - float(np.mean(past))


def c1_k(
    tl_home: Sequence[Entry],
    tl_away: Sequence[Entry],
    t_b: int,
    exclude: int,
    lag: int = 0,
) -> tuple[float, float] | None:
    """C1 K: (chg_any, dev_away - dev_home) as of t_b - 4 h."""
    cut = t_b - CUT_H * 3600
    h = churn(tl_home, cut, exclude, lag)
    a = churn(tl_away, cut, exclude, lag)
    if h is None or a is None:
        return None
    return float(h[0] > 0 or a[0] > 0), a[1] - h[1]


def c1_u(s: Series) -> tuple[float, float] | None:
    """C1 U (oracle, screen only): actual vs last fielded lineups."""
    if s.oracle is None:
        return None
    changed = set(s.lineup_home) != set(s.last_home) or set(s.lineup_away) != set(
        s.last_away
    )
    return float(changed), float(s.oracle)


def is_tier1(name: str) -> bool:
    up = name.upper()
    return any(w in up for w in TIER1)


def is_playoff(name: str) -> bool:
    up = name.upper()
    return any(w in up for w in PLAYOFF_WORDS)


def maps_in_window(
    team_maps: Sequence[tuple[int, int, int]], lo: int, hi: int, exclude: int
) -> int:
    """Maps of a team's series starting in (lo, hi] - (start, event, maps)."""
    return sum(n for t, e, n in team_maps if lo < t <= hi and e != exclude)


def c2_x(
    s: Series, maps_home: Sequence[tuple[int, int, int]],
    maps_away: Sequence[tuple[int, int, int]],
) -> tuple[float, float, float, float]:
    """C2: tier1, playoff, bo5, the two teams' maps in (t_b - 24 h, t_b - 4 h]."""
    hi = s.t_b - CUT_H * 3600
    lo = s.t_b - LOAD_WINDOW_H * 3600
    load = maps_in_window(maps_home, lo, hi, s.event_id) + maps_in_window(
        maps_away, lo, hi, s.event_id
    )
    return (
        float(is_tier1(s.tournament)),
        float(is_playoff(s.tournament)),
        float(s.best_of == 5),
        float(load),
    )


# --------------------------------------------------------------------------
# C2 log score under the Beta-mixed series
def _rising(x: F64, n: int) -> F64:
    """Rising factorial x (x + 1) ... (x + n - 1) = Gamma(x + n) / Gamma(x),
    elementwise (1 for n = 0)."""
    out = np.ones_like(x, dtype=float)
    for j in range(n):
        out = out * (x + j)
    return out


def encode_aux(best_of: int, line: float, p: float) -> float:
    code = int(round(line * 10)) + 100
    return float(best_of * 1000 + code) + min(max(p, 1e-6), 1 - 1e-6)


def decode_aux(aux: F64) -> tuple[npt.NDArray[np.int64], F64, F64]:
    ip = np.floor(aux).astype(np.int64)
    return ip // 1000, ((ip % 1000) - 100) / 10.0, aux - ip


def score_probs(
    p: F64, kappa: F64, best_of: int
) -> dict[tuple[int, int], F64]:
    """series_distribution_mixed, vectorised over rows (one format)."""
    al, be = p * kappa, (1 - p) * kappa
    need = best_of // 2 + 1
    # Beta-binomial cell: B(al + a, be + b) / B(al, be) as rising factorials
    # (exact for the integer a, b <= 3 of a series; no lgamma - compute only)
    out: dict[tuple[int, int], F64] = {}
    for losses in range(need):
        orders = math.comb(need - 1 + losses, losses)
        for sc, (a, b) in (
            ((need, losses), (need, losses)),
            ((losses, need), (losses, need)),
        ):
            out[sc] = orders * (
                _rising(al, a) * _rising(be, b) / _rising(al + be, a + b)
            )
    return out


def event_prob(
    market: str, p: F64, kappa: F64, best_of: int, line: F64, y: F64
) -> F64:
    """P of what happened in one market (binary lines given no push;
    exact_maps the cell)."""
    dist = score_probs(p, kappa, best_of)
    hm, am = np.floor(y / 10), np.mod(y, 10)
    if market == "exact_maps":
        out = np.zeros(len(p))
        for (a, b), q in dist.items():
            out += np.where((hm == a) & (am == b), q, 0.0)
        return out
    if market == "maps_total":
        over = sum(np.where(a + b > line, q, 0.0) for (a, b), q in dist.items())
        under = sum(np.where(a + b < line, q, 0.0) for (a, b), q in dist.items())
        happened = hm + am > line
    else:  # maps_handicap, T1 at `line`
        over = sum(np.where(a - b + line > 0, q, 0.0) for (a, b), q in dist.items())
        under = sum(np.where(a - b + line < 0, q, 0.0) for (a, b), q in dist.items())
        happened = hm - am + line > 0
    p_over = np.asarray(over, dtype=float) / np.asarray(over + under, dtype=float)
    return np.asarray(np.where(happened, p_over, 1 - p_over), dtype=float)


def c2_loss(market: str, eta: F64, aux: F64, y: F64) -> F64:
    bo, line, p = decode_aux(aux)
    # a numerical guard for Newton's trial steps (a placebo refit reached
    # kappa = 0, lgamma(0) undefined); every fitted kappa lies far inside
    kappa = np.exp(np.clip(eta, KAPPA_LOG_MIN, KAPPA_LOG_MAX))
    out = np.zeros(len(eta))
    for b in C2_FORMATS:
        sel = bo == b
        if sel.any():
            out[sel] = -np.log(
                np.clip(event_prob(market, p[sel], kappa[sel], b, line[sel], y[sel]),
                        1e-12, 1.0)
            )
    return out


# --------------------------------------------------------------------------
# the adapter
C1 = mm.FamilySpec(
    family="C1",
    markets={"map_winner": "binary", "match_winner": "binary"},
    primary_market="map_winner",
    features=("chg_any_x_logit", "chg_dev_away_minus_home"),
    direction=(-1, +1),  # beta1 > 0 (toward 0.5) = negative coefficient on chg x eta
    c_mat=0.02,
    interact_eta=(0,),
    bucket="natural",
    levels=("U", "K"),
    has_lag=True,
    shared_component=False,
)
C2 = mm.FamilySpec(
    family="C2",
    markets={"maps_total": "custom", "maps_handicap": "custom", "exact_maps": "custom"},
    primary_market="maps_total",
    features=("tier1", "playoff", "bo5", "maps_24h"),
    direction=(+1, 0, 0, 0),  # tier 2/3 -> lower kappa = tier 1 -> higher
    # s.9: c_mat of C2 = Delta p 0.02 on maps_total (bo3) with v = p(1-p);
    # P2 is the spread rule |kappa'/kappa_R - 1| >= r - 1 (s.10, r_a_only)
    c_mat=0.02,
    bucket="abs_eta",
    tau=0.05,
    shared_component=False,
    # s.6 "rozrzut (V2, C2) log s_R = a + log s": a only - the base kappa is
    # the constant SERIES_KAPPA, so (1, log kappa) would be collinear (CR-TCV-1)
    r_a_only=True,
)


class Cs2Adapter:
    sport = "cs2"

    def __init__(self, history: Path = HISTORY) -> None:
        self.specs: dict[str, mm.FamilySpec] = {"C1": C1, "C2": C2}
        self.history_path = history
        self.sources = (history,)

    @cached_property
    def series(self) -> list[Series]:
        return [s for s in load_history(self.history_path) if s.ts < mm.END_TS]

    @cached_property
    def by_id(self) -> dict[int, Series]:
        return {s.event_id: s for s in self.series}

    @cached_property
    def tl(self) -> dict[int, list[Entry]]:
        return timelines(self.series)

    @cached_property
    def team_maps(self) -> dict[int, list[tuple[int, int, int]]]:
        out: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
        for s in self.series:
            for t in (s.home, s.away):
                out[t].append((s.ts, s.event_id, len(s.maps)))
        return dict(out)

    @cached_property
    def churn_cache(self) -> dict[tuple[int, int, int], tuple[int, float] | None]:
        """(team, event, lag) -> churn as of that series' cut (memo)."""
        return {}

    def _churn(self, team: int, s: Series, lag: int = 0) -> tuple[int, float] | None:
        key = (team, s.event_id, lag)
        if key not in self.churn_cache:
            self.churn_cache[key] = churn(
                self.tl.get(team, []), s.t_b - CUT_H * 3600, s.event_id, lag
            )
        return self.churn_cache[key]

    def _c1_k(self, s: Series, lag: int = 0) -> tuple[float, float] | None:
        h, a = self._churn(s.home, s, lag), self._churn(s.away, s, lag)
        if h is None or a is None:
            return None
        return float(h[0] > 0 or a[0] > 0), a[1] - h[1]

    def _c2_series(self) -> list[Series]:
        return [
            s
            for s in self.series
            if s.best_of in C2_FORMATS and s.complete and s.p_map is not None
        ]

    # ----- protocol
    def baseline_rows(self, family: str) -> list[mm.BaselineRow]:
        rows: list[mm.BaselineRow] = []
        if family == "C1":
            for s in self.series:
                for order, p in s.p_maps:
                    rows.append(
                        mm.BaselineRow(s.event_id, s.ts, s.t_b, s.ut_id, "map_winner",
                                       order, 0, p, math.nan, s.n_rated, s.home)
                    )
                if s.p_match is not None and s.complete:
                    rows.append(
                        mm.BaselineRow(s.event_id, s.ts, s.t_b, s.ut_id,
                                       "match_winner", 0, 0, s.p_match, math.nan,
                                       s.n_rated, s.home)
                    )
            return rows
        for s in self._c2_series():
            assert s.best_of is not None and s.p_map is not None
            lines = sport_confidence.CS2_SERIES_LINES.get(s.best_of, {})
            for market in ("maps_total", "maps_handicap"):
                for ln in lines.get(market, ()):
                    rows.append(
                        mm.BaselineRow(s.event_id, s.ts, s.t_b, s.ut_id, market,
                                       int(round(ln * 10)), -1,
                                       cs2_engine.SERIES_KAPPA, math.nan, s.n_rated,
                                       s.home, encode_aux(s.best_of, ln, s.p_map))
                    )
            rows.append(
                mm.BaselineRow(s.event_id, s.ts, s.t_b, s.ut_id, "exact_maps", 0, -1,
                               cs2_engine.SERIES_KAPPA, math.nan, s.n_rated, s.home,
                               encode_aux(s.best_of, 0.0, s.p_map))
            )
        return rows

    def _keys(self, family: str, s: Series) -> list[mm.RowKey]:
        if family == "C1":
            ks: list[mm.RowKey] = [
                (s.event_id, "map_winner", o, 0) for o, _ in s.p_maps
            ]
            if s.p_match is not None and s.complete:
                ks.append((s.event_id, "match_winner", 0, 0))
            return ks
        assert s.best_of is not None
        lines = sport_confidence.CS2_SERIES_LINES.get(s.best_of, {})
        ks = [
            (s.event_id, m, int(round(ln * 10)), -1)
            for m in ("maps_total", "maps_handicap")
            for ln in lines.get(m, ())
        ]
        return [*ks, (s.event_id, "exact_maps", 0, -1)]

    def _family_series(self, family: str) -> list[Series]:
        return list(self.series) if family == "C1" else self._c2_series()

    def _x(self, family: str, level: str, s: Series) -> tuple[float, ...] | None:
        if family == "C1":
            if level == "U":
                return c1_u(s)
            return self._c1_k(s, LAG_SERIES if level == "lag" else 0)
        return c2_x(s, self.team_maps.get(s.home, []), self.team_maps.get(s.away, []))

    def feature_rows(
        self, family: str, level: str, grid_value: float | None
    ) -> dict[mm.RowKey, tuple[float, ...]]:
        out: dict[mm.RowKey, tuple[float, ...]] = {}
        for s in self._family_series(family):
            x = self._x(family, level, s)
            if x is None:
                continue
            for k in self._keys(family, s):
                out[k] = x
        return out

    def outcomes(self, family: str) -> dict[mm.RowKey, float]:
        out: dict[mm.RowKey, float] = {}
        for s in self._family_series(family):
            if family == "C1":
                won = dict(s.maps)
                for o, _ in s.p_maps:
                    if o in won:
                        out[(s.event_id, "map_winner", o, 0)] = float(won[o])
                if s.p_match is not None and s.complete:
                    assert s.home_maps is not None and s.away_maps is not None
                    out[(s.event_id, "match_winner", 0, 0)] = float(
                        s.home_maps > s.away_maps
                    )
                continue
            assert s.home_maps is not None and s.away_maps is not None
            y = float(s.home_maps * 10 + s.away_maps)
            for k in self._keys(family, s):
                out[k] = y
        return out

    def clusters(self, family: str) -> dict[int, tuple[tuple[int, ...], ...]]:
        return {s.event_id: ((s.home,), (s.away,)) for s in self.series}

    def strata(self, family: str) -> dict[str, dict[mm.RowKey, str]]:
        fmt: dict[mm.RowKey, str] = {}
        tier: dict[mm.RowKey, str] = {}
        bucket: dict[mm.RowKey, str] = {}
        for s in self._family_series(family):
            x = self._c1_k(s) if family == "C1" else None
            for k in self._keys(family, s):
                fmt[k] = f"bo{s.best_of}"
                tier[k] = "1" if is_tier1(s.tournament) else "23"
                if x is not None:
                    bucket[k] = "1" if x[0] > 0 else "0"
        out = {"format": fmt, "tier": tier}
        if family == "C1":
            out["bucket"] = bucket
        return out

    def placebo_draw(
        self, family: str, level: str, seed: int, grid_value: float | None
    ) -> dict[mm.RowKey, mm.PlaceboDraw]:
        rng = np.random.default_rng(seed)
        out: dict[mm.RowKey, mm.PlaceboDraw] = {}
        if family == "C1":
            # donors: the team's series whose own churn is defined, so a
            # row's admissibility does not depend on the seed (S1 keeps the
            # rows admissible in every draw)
            pools: dict[int, list[tuple[int, int]]] = {
                t: [
                    (ts, e)
                    for ts, e, _ in v
                    if self._churn(t, self.by_id[e]) is not None
                ]
                for t, v in self.tl.items()
            }
            for s in self.series:
                keys = self._keys("C1", s)
                if not keys:
                    continue
                dh = mm.draw_earlier(pools.get(s.home, []), s.ts, s.event_id, rng)
                da = mm.draw_earlier(pools.get(s.away, []), s.ts, s.event_id, rng)
                if dh is None or da is None:
                    continue
                sh, sa = self.by_id[dh[1]], self.by_id[da[1]]
                ch = self._churn(s.home, sh)
                ca = self._churn(s.away, sa)
                if ch is None or ca is None:
                    continue
                x = (float(ch[0] > 0 or ca[0] > 0), ca[1] - ch[1])
                donor = max(dh, da)
                for k in keys:
                    out[k] = mm.PlaceboDraw(donor[1], donor[0], x)
            return out
        fam = self._c2_series()
        months: dict[int, list[tuple[int, int]]] = defaultdict(list)
        for s in fam:
            months[mm.month_start(s.ts)].append((s.ts, s.event_id))
        for s in fam:
            d = mm.draw_earlier(months[mm.month_start(s.ts)], s.ts, s.event_id, rng)
            if d is None:
                continue
            ds = self.by_id[d[1]]
            x2 = c2_x(ds, self.team_maps.get(ds.home, []),
                      self.team_maps.get(ds.away, []))
            for k in self._keys("C2", s):
                out[k] = mm.PlaceboDraw(d[1], d[0], x2)
        return out

    # ----- optional hooks
    def custom_loss(
        self, family: str, market: str, eta: F64, aux: F64, y: F64
    ) -> F64:
        return c2_loss(market, eta, aux, y)

    def variance(self, family: str, frame: mm.Frame, mask: npt.NDArray[np.bool_]
                 ) -> float:
        """s.9 v of C2: p(1-p) of maps_total OVER 2.5 (bo3) at the mean p
        under the base kappa."""
        sel = mask & (frame.market == "maps_total")
        bo, line, p = decode_aux(frame.aux[sel])
        keep = (bo == 3) & (np.abs(line - 2.5) < 1e-9)
        if not keep.any():
            return float("nan")
        ones = np.full(int(keep.sum()), 99.0)
        q = event_prob("maps_total", p[keep], frame.centre[sel][keep], 3,
                       line[keep], ones)
        pm = float(np.mean(q))
        return pm * (1 - pm)

    def effect(self, family: str, frame: mm.Frame, c_r: F64, c_c: F64) -> float:
        """s.9 c* of C2 in the units of ``variance`` (CR-TCV-3): the mean
        |P_over(kappa') - P_over(kappa_R)| over the maps_total rows given
        (the core passes the exam primary rows of the frozen bucket)."""
        sel = (frame.market == "maps_total") & np.isfinite(c_r) & np.isfinite(c_c)
        if not sel.any():
            return 0.0
        bo, line, p = decode_aux(frame.aux[sel])
        diff = np.zeros(int(sel.sum()))
        for b in C2_FORMATS:
            m = bo == b
            if not m.any():
                continue
            ones = np.full(int(m.sum()), 99.0)  # a 'score' whose total beats any line
            pr = event_prob("maps_total", p[m], c_r[sel][m], b, line[m], ones)
            pc = event_prob("maps_total", p[m], c_c[sel][m], b, line[m], ones)
            diff[m] = np.abs(pc - pr)
        return float(np.mean(diff))

    def fake_draw(
        self, family: str, market: str, c_r: F64, aux: F64,
        rng: np.random.Generator,
    ) -> F64:
        """Fake-exam y of a C2 row: a final score drawn from the Beta-mixed
        series under kappa_R (y = home maps x 10 + away maps)."""
        bo, _, p = decode_aux(aux)
        y = np.full(len(c_r), np.nan)
        for b in C2_FORMATS:
            sel = np.flatnonzero(bo == b)
            if not len(sel):
                continue
            dist = score_probs(p[sel], c_r[sel], b)
            cells = sorted(dist)
            probs = np.stack([dist[c] for c in cells], axis=1)
            probs = probs / probs.sum(axis=1, keepdims=True)
            cum = np.cumsum(probs, axis=1)
            u = rng.random(len(sel))[:, None]
            pick = np.minimum((u > cum).sum(axis=1), len(cells) - 1)
            y[sel] = [cells[i][0] * 10 + cells[i][1] for i in pick]
        return y

    def line_probs(
        self, family: str, frame: mm.Frame, c_r: F64, c_c: F64, y: F64
    ) -> tuple[npt.NDArray[np.int64], F64, F64, F64]:
        """C2: P(OVER) of maps_total at its lines under kappa_R and kappa'."""
        sel = (frame.market == "maps_total") & np.isfinite(c_r) & np.isfinite(c_c)
        sel &= np.isfinite(y)
        bo, line, p = decode_aux(frame.aux[sel])
        yy = y[sel]
        pr, pc = np.zeros(int(sel.sum())), np.zeros(int(sel.sum()))
        over_y = (np.floor(yy / 10) + np.mod(yy, 10) > line).astype(float)
        for b in C2_FORMATS:
            m = bo == b
            if not m.any():
                continue
            ones = np.full(int(m.sum()), 99.0)  # a 'score' whose total beats any line
            pr[m] = event_prob("maps_total", p[m], c_r[sel][m], b, line[m], ones)
            pc[m] = event_prob("maps_total", p[m], c_c[sel][m], b, line[m], ones)
        return frame.event_id[sel], pr, pc, over_y


def make_adapter() -> Cs2Adapter:
    return Cs2Adapter()


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="CS2 adapter of the metadata study")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dump")
    d.add_argument("--db", type=Path, default=DB)
    d.add_argument("--out", type=Path, default=HISTORY)
    a = ap.parse_args(argv)
    if a.cmd == "dump":
        print(dump(a.db, a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
