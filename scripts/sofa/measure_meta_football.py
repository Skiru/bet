"""Football adapter of the metadata study (2026-12-14): families F1-F10.

Spec (frozen, Polish): docs/sofa/evidence/meta_prereg_2026-12-14.md s.8.1;
amendments: docs/sofa/evidence/meta_prereg_2026-12-14_poprawki.md (R11 book,
player rate, sample index, K-XI, F6 sv, population, F10 residual);
harness: scripts/sofa/measure_meta.py (``SportAdapter``). Measurement only:
nothing here writes config/, a database or data/cache/.

Baseline (s.6): the Q2 tape (``football/full/tape.pkl``, outcomes row-aligned
in ``y.pkl``) - every side / total centre SHEET prices, replayed with Track
A's flags on the frozen copy. Every key is taped once per rating book
(plain / table); a row takes the book production reads for its
market|direction (ruling R11, ``book_for``), then the harness dedups.

Families implemented here (one pure engine each; every input is known at
the build cut-off t_b = 00:00Z of the match day, aggregates read only
matches starting at or before t_b - 3 h):

* F1 / F4 / F5 / F7 (XI index -> corners / tackles / shots + SOT /
  offsides) and F6 (goalkeeper sv -> saves): ``xi_sweep`` over the Q1 player
  records (``football/q1_players.pkl``): shrunk player rates (m = 8 starts
  toward the position x competition prior of the last 365 d), the index of
  the XI against the mean index of the sample's XIs (same rates), U = the
  actual XI, K = K-XI (last 5 lineup matches, modal formation, minus
  K_persist from the previous match's missingPlayers). Placebo: the XI of a
  random earlier team-season match (>= 3 back) at today's rates and
  denominator.
* F10 (pair residual): ``pair_sweep`` over the tape - mean log residual of
  the side in the pair's last <= 5 meetings (1095 d), feature w(k) r per K
  of the 10-13 grid (offset mode); placebo: k residuals of the side against
  other opponents, drawn without replacement.

F2 (card halves derived like SHEET), F3 (player tape Q3,
``measure_meta_football_players``) and F8 / F9 (style rates Q4) need their
jobs first; they are declared but have no rows until those files exist.
F8 / F9 (``StyleBook``): as-of team rates from Q4's /statistics figures
(``q4_stats.pkl``).

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_meta_football.py prepare
"""

from __future__ import annotations

import argparse
import bisect
import json
import math
import pickle
import sys
import time
from collections import Counter, defaultdict, deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from bet.sofa.epochs import FOOTBALL_FORM_TABLE_FAMILIES
from scripts.sofa import measure_meta as mm
from scripts.sofa.measure_meta import BaselineRow, FamilySpec, PlaceboDraw, RowKey

OUT = mm.STUDY_DIR / "football"
TAPE = OUT / "full" / "tape.pkl"
TAPE_Y = OUT / "full" / "y.pkl"
Q1 = OUT / "q1_players.pkl"
XI_PKL = OUT / "xi.pkl"
PAIR_PKL = OUT / "pairs.pkl"
H = 3600
DAY = 86400
CUT_MARGIN_S = 3 * H  # aggregates read matches starting <= t_b - 3 h (s.7)
YEAR_S = 365 * DAY
PAIR_WINDOW_S = 1095 * DAY
M_SHRINK = 8.0  # player rate shrink, starts (s.18a)
PRIOR_MIN_STARTS = 50  # position x competition prior, else all competitions
GK_K = 60.0  # sv shrink, shots on target faced (s.18a)
GK_PRIOR_MIN_FACED = 1000.0
PROFILE_MIN_STARTS = 5  # profile filter: >= 8 of 11 with >= 5 starts (s.18a)
PROFILE_MIN_PLAYERS = 8
SAMPLE_MIN = 3
K_XI_MATCHES = 5
PAIR_K_MAX = 5
RESID_PAD = 0.5  # log((y + 0.5) / (c + 0.5)) (amendment F10)
K_GRID: tuple[float, ...] = (
    0.5,
    1,
    2,
    3,
    5,
    8,
    12,
    20,
    30,
    50,
    80,
    120,
    200,
    300,
    500,
    1000,
    math.inf,
)
TOP_COMPS = frozenset({17, 8, 23, 35, 34, 7, 679, 17015})  # inventory 1, TOP
POSITIONS = ("G", "D", "M", "F")
BOOKS = ("plain", "table", "single")
SIDE_OF_TAPE = {0: 0, 1: 1, 2: -1}

# player statistics of the XI families: name -> (Q1 column, per 90 minutes)
STATS: dict[str, tuple[str, bool]] = {
    "cross": ("totalCross", True),
    "tackle": ("totalTackle", True),
    "shot": ("totalShots", True),
    "sot": ("onTargetScoringAttempt", True),
    "offside": ("totalOffside", True),
    "card": ("card_points", False),  # per start (F2)
}
STAT_NAMES = tuple(STATS)
# family -> (statistic of the index, primary market whose tape n is the sample)
XI_FAMILY: dict[str, tuple[str, str]] = {
    "F1": ("cross", "corners_for"),
    "F2": ("card", "cards_points_for"),
    "F4": ("tackle", "tackles_for"),
    "F5": ("shot", "shots_for"),
    "F6": ("gk", "saves_for"),
    "F7": ("offside", "offsides_for"),
}
F5_SOT_MARKETS = frozenset(
    {"shots_on_target_for", "shots_on_target_1h_for", "shots_on_target_total"}
)

Rec = dict[str, Any]


def t_build(ts: int) -> int:
    """t_b: 00:00Z of the match day (s.4.2, football)."""
    return int(ts) - int(ts) % DAY


def cutoff(ts: int) -> int:
    return t_build(ts) - CUT_MARGIN_S


def book_for(market: str) -> int:
    """R11: the rating book production reads for a market - table when both
    directions are in FOOTBALL_FORM_TABLE_FAMILIES, plain otherwise (a mixed
    market reads plain - amendment F1-F10)."""
    both = all(
        f"{market}|{d}" in FOOTBALL_FORM_TABLE_FAMILIES for d in ("OVER", "UNDER")
    )
    return BOOKS.index("table") if both else BOOKS.index("plain")


def pos_group(pos: Any) -> int:
    """G / D / M / F index; anything else is M (amendment)."""
    p = str(pos or "")
    if p in POSITIONS:
        return POSITIONS.index(p)
    low = p.lower()
    if "goal" in low or "keeper" in low:
        return 0
    if "defend" in low or "back" in low:
        return 1
    if "striker" in low or "forward" in low or "wing" in low:
        return 3
    return 2


# --------------------------------------------------------------------------
# side records (one team in one lineup match, Q1)
@dataclass
class SideRec:
    eid: int
    ts: int
    team: int
    comp: int
    season: int
    reserve: bool
    formation: str
    has_missing_key: bool
    starters: list[int]  # player ids
    pos: list[int]  # position groups of the starters
    minutes: list[float]
    values: dict[str, list[float]]  # stat -> per starter (nan = gap)
    saves: list[float]
    conceded: list[float]
    squad: frozenset[int]
    missing: frozenset[int]  # missingPlayers of type "missing"


def side_records(q1: Mapping[str, Any]) -> list[SideRec]:
    """SideRec of every side of every Q1 match (sorted by start, event)."""
    ev = q1["events"]
    meta = {
        int(e): (int(t), int(c), int(s), bool(hr), bool(ar))
        for e, t, c, s, hr, ar in zip(
            ev["event_id"],
            ev["ts"],
            ev["competition_id"],
            ev["season_id"],
            ev["home_reserve"],
            ev["away_reserve"],
            strict=True,
        )
    }
    sd = q1["sides"]
    side_meta = {
        (int(e), bool(h)): (int(t), str(f), bool(mk))
        for e, h, t, f, mk in zip(
            sd["event_id"],
            sd["is_home"],
            sd["team_id"],
            sd["formation"],
            sd["has_missing_key"],
            strict=True,
        )
    }
    pl = q1["players"]
    by_side: dict[tuple[int, bool], list[int]] = defaultdict(list)
    for i, (e, h) in enumerate(zip(pl["event_id"], pl["is_home"], strict=True)):
        by_side[(int(e), bool(h))].append(i)
    ms = q1["missing"]
    miss: dict[tuple[int, bool], set[int]] = defaultdict(set)
    for e, h, p, ty in zip(
        ms["event_id"], ms["is_home"], ms["player_id"], ms["type"], strict=True
    ):
        if ty == "missing" and int(p) > 0:
            miss[(int(e), bool(h))].add(int(p))
    cols = {s: pl[c] for s, (c, _) in STATS.items()}
    out: list[SideRec] = []
    for (e, h), (team, formation, has_key) in side_meta.items():
        if e not in meta:
            continue
        ts, comp, season, hr, ar = meta[e]
        idx = by_side.get((e, h), [])
        st = [i for i in idx if not bool(pl["substitute"][i])]
        out.append(
            SideRec(
                eid=e,
                ts=ts,
                team=team,
                comp=comp,
                season=season,
                reserve=hr if h else ar,
                formation=formation,
                has_missing_key=has_key,
                starters=[int(pl["player_id"][i]) for i in st],
                pos=[pos_group(pl["position"][i]) for i in st],
                minutes=[float(pl["minutes"][i]) for i in st],
                values={s: [float(cols[s][i]) for i in st] for s in STATS},
                saves=[float(pl["saves"][i]) for i in st],
                conceded=[float(pl["goalsConceded"][i]) for i in st],
                squad=frozenset(int(pl["player_id"][i]) for i in idx),
                missing=frozenset(miss.get((e, h), set())),
            )
        )
    out.sort(key=lambda r: (r.ts, r.eid, r.team))
    return out


# --------------------------------------------------------------------------
# the XI engine (F1, F2, F4-F7): one as-of sweep
@dataclass
class _Ratio:
    num: float = 0.0
    den: float = 0.0
    n: int = 0

    def add(self, num: float, den: float, sign: int = 1) -> None:
        self.num += sign * num
        self.den += sign * den
        self.n += sign


@dataclass
class PlayerBook:
    """As-of player rates: cumulative starts per player (all history before
    the cut), position x competition priors over a rolling 365 d."""

    starts: dict[int, int] = field(default_factory=lambda: defaultdict(int))
    own: dict[tuple[str, int], _Ratio] = field(default_factory=dict)
    prior_pc: dict[tuple[str, int, int], _Ratio] = field(default_factory=dict)
    prior_p: dict[tuple[str, int], _Ratio] = field(default_factory=dict)
    gk_pc: dict[int, _Ratio] = field(default_factory=dict)
    gk_all: _Ratio = field(default_factory=_Ratio)

    @staticmethod
    def contributions(
        rec: SideRec,
    ) -> list[tuple[str, int, int, float, float]]:
        """(stat, player, position, value, denominator) of every valid
        start of one side record; stat "gk" = (saves, faced)."""
        out: list[tuple[str, int, int, float, float]] = []
        for j, pid in enumerate(rec.starters):
            mins = rec.minutes[j]
            if not (math.isfinite(mins) and mins > 0):
                continue
            for s, (_, per90) in STATS.items():
                v = rec.values[s][j]
                if math.isfinite(v):
                    out.append((s, pid, rec.pos[j], v, mins / 90.0 if per90 else 1.0))
            sv, gc = rec.saves[j], rec.conceded[j]
            if rec.pos[j] == 0 and math.isfinite(sv) and math.isfinite(gc):
                out.append(("gk", pid, 0, sv, sv + gc))
        return out

    def add_player(self, rec: SideRec) -> None:
        for j, pid in enumerate(rec.starters):
            if math.isfinite(rec.minutes[j]) and rec.minutes[j] > 0:
                self.starts[pid] += 1
        for s, pid, _p, v, d in self.contributions(rec):
            self.own.setdefault((s, pid), _Ratio()).add(v, d)

    def prior_move(self, rec: SideRec, sign: int) -> None:
        for s, _pid, p, v, d in self.contributions(rec):
            if s == "gk":
                self.gk_pc.setdefault(rec.comp, _Ratio()).add(v, d, sign)
                self.gk_all.add(v, d, sign)
            else:
                self.prior_pc.setdefault((s, p, rec.comp), _Ratio()).add(v, d, sign)
                self.prior_p.setdefault((s, p), _Ratio()).add(v, d, sign)

    def prior(self, stat: str, p: int, comp: int) -> float:
        loc = self.prior_pc.get((stat, p, comp))
        if loc is not None and loc.n >= PRIOR_MIN_STARTS and loc.den > 0:
            return loc.num / loc.den
        g = self.prior_p.get((stat, p))
        return g.num / g.den if g is not None and g.den > 0 else 0.0

    def rate(self, stat: str, pid: int, p: int, comp: int) -> float:
        pr = self.prior(stat, p, comp)
        own = self.own.get((stat, pid))
        if own is None or own.n == 0 or own.den <= 0:
            return pr
        s = own.num / own.den
        return (own.n * s + M_SHRINK * pr) / (own.n + M_SHRINK)

    def sv(self, pid: int, comp: int) -> float | None:
        loc = self.gk_pc.get(comp)
        if loc is not None and loc.den >= GK_PRIOR_MIN_FACED:
            pr = loc.num / loc.den
        elif self.gk_all.den > 0:
            pr = self.gk_all.num / self.gk_all.den
        else:
            return None
        own = self.own.get(("gk", pid))
        sv_, fc = (own.num, own.den) if own is not None else (0.0, 0.0)
        return (sv_ + GK_K * pr) / (fc + GK_K)


def k_persist(prev: SideRec | None) -> tuple[frozenset[int], str]:
    """s.4.3: players absent from the previous match's squad AND listed
    there as missingPlayers type "missing"; none without the key."""
    if prev is None or not prev.has_missing_key:
        return frozenset(), "none"
    return frozenset(p for p in prev.missing if p not in prev.squad), "prev_list"


def k_xi(
    history: Sequence[SideRec], absent: frozenset[int]
) -> list[tuple[int, int]] | None:
    """D-M8 / amendment: (player, position) of the K-XI from the team's last
    5 lineup matches (oldest first in ``history``), or None."""
    last = [r for r in history if len(r.starters) == 11][-K_XI_MATCHES:]
    if not last:
        return None
    forms = Counter(r.formation for r in last)
    top = max(forms.values())
    modal = next(r.formation for r in reversed(last) if forms[r.formation] == top)
    template = next(r for r in reversed(last) if r.formation == modal)
    need = Counter(template.pos)
    count: Counter[int] = Counter()
    last_ts: dict[int, int] = {}
    last_pos: dict[int, int] = {}
    for r in last:
        for pid, p in zip(r.starters, r.pos, strict=True):
            count[pid] += 1
            last_ts[pid] = r.ts
            last_pos[pid] = p
    ranked = sorted(
        (pid for pid in count if pid not in absent),
        key=lambda pid: (-count[pid], -last_ts[pid], pid),
    )
    chosen: list[tuple[int, int]] = []
    used: set[int] = set()
    for g in range(4):
        for pid in ranked:
            if need[g] <= sum(1 for _, q in chosen if q == g):
                break
            if pid not in used and last_pos[pid] == g:
                chosen.append((pid, g))
                used.add(pid)
    for pid in ranked:
        if len(chosen) >= 11:
            break
        if pid not in used:
            chosen.append((pid, last_pos[pid]))
            used.add(pid)
    return chosen if len(chosen) == 11 else None


@dataclass
class XiTarget:
    eid: int
    ts: int
    team: int
    comp: int
    season: int
    n_sample: dict[str, int]  # family -> sample n (tape n of its primary market)
    today: SideRec | None  # the studied side's own lineup (U)


class _Rates:
    """Memoised rates of one evaluation (one studied side, one book state)."""

    def __init__(self, book: PlayerBook, comp: int) -> None:
        self.book, self.comp = book, comp
        self.memo: dict[tuple[str, int, int], float | None] = {}

    def rate(self, stat: str, pid: int, p: int) -> float | None:
        k = (stat, pid, p)
        if k not in self.memo:
            self.memo[k] = (
                self.book.sv(pid, self.comp)
                if stat == "gk"
                else self.book.rate(stat, pid, p, self.comp)
            )
        return self.memo[k]

    def value(self, stat: str, xi: Sequence[tuple[int, int]]) -> float | None:
        """I = sum of the XI's rates; "gk": the sv of the XI's one G."""
        if stat == "gk":
            gks = [pid for pid, p in xi if p == 0]
            return self.rate("gk", gks[0], 0) if len(gks) == 1 else None
        return float(sum(self.rate(stat, pid, p) or 0.0 for pid, p in xi))


def _xi_of(rec: SideRec) -> list[tuple[int, int]]:
    return list(zip(rec.starters, rec.pos, strict=True))


def _profiled(book: PlayerBook, xi: Sequence[tuple[int, int]]) -> bool:
    return (
        sum(1 for pid, _ in xi if book.starts.get(pid, 0) >= PROFILE_MIN_STARTS)
        >= PROFILE_MIN_PLAYERS
    )


def _evaluate(
    book: PlayerBook,
    tgt: XiTarget,
    hist: Sequence[SideRec],
    absent: frozenset[int],
    ksrc: str,
    cut: int,
) -> dict[str, Any]:
    """Per family: x_U, x_K, profile flags and the placebo pool's x of one
    studied side, every rate at the book's state (as of t_b)."""
    rates = _Rates(book, tgt.comp)
    recent = [r for r in hist if r.ts >= cut - YEAR_S and len(r.starters) == 11]
    kxi = k_xi(hist, absent)
    u_xi = (
        _xi_of(tgt.today)
        if tgt.today is not None
        and len(tgt.today.starters) == 11
        and sum(1 for p in tgt.today.pos if p == 0) == 1
        else None
    )
    pool = [r for r in hist if r.season == tgt.season and len(r.starters) == 11]
    out: dict[str, Any] = {
        "ksrc": ksrc,
        "prof_U": _profiled(book, u_xi) if u_xi else False,
        "prof_K": _profiled(book, kxi) if kxi else False,
        "pool": [(r.ts, r.eid) for r in pool],
    }
    stats_needed = [("sot", "F5")] + [(XI_FAMILY[f][0], f) for f in XI_FAMILY]
    for stat, fam in stats_needed:
        key = fam if not (fam == "F5" and stat == "sot") else "F5sot"
        n = tgt.n_sample.get(fam, 0)
        sample = recent[-n:] if n > 0 else []
        if len(sample) < SAMPLE_MIN:
            out[key] = None
            continue
        vals = [rates.value(stat, _xi_of(r)) for r in sample]
        good = [v for v in vals if v is not None and v > 0]
        if len(good) < SAMPLE_MIN:
            out[key] = None
            continue
        den = float(np.mean(good))

        def xval(xi: Sequence[tuple[int, int]] | None, st: str = stat) -> float | None:
            if xi is None:
                return None
            v = rates.value(st, xi)
            return math.log(v / den) if v is not None and v > 0 else None

        out[key] = {
            "U": xval(u_xi),
            "K": xval(kxi),
            "pool_x": [xval(_xi_of(r)) for r in pool],
        }
    return out


def xi_sweep(
    sides: Sequence[SideRec],
    targets: Sequence[XiTarget],
    schedules: Mapping[int, Sequence[tuple[int, int]]],
) -> dict[tuple[int, int], dict[str, Any]]:
    """The as-of sweep: targets in t_b order; before each day every lineup
    match starting <= t_b - 3 h enters the player book (and the 365 d
    priors; older ones leave them). A studied match's own statistics are
    never read (it starts after its cut); its starters are U's XI."""
    srt = sorted(sides, key=lambda r: (r.ts, r.eid, r.team))
    order = sorted(targets, key=lambda t: (t_build(t.ts), t.ts, t.eid, t.team))
    book = PlayerBook()
    team_hist: dict[int, list[SideRec]] = defaultdict(list)
    rec_of = {(r.eid, r.team): r for r in srt}
    window: deque[SideRec] = deque()
    i = 0
    out: dict[tuple[int, int], dict[str, Any]] = {}
    for tgt in order:
        cut = cutoff(tgt.ts)
        while i < len(srt) and srt[i].ts <= cut:
            r = srt[i]
            book.add_player(r)
            book.prior_move(r, +1)
            window.append(r)
            if not r.reserve:
                team_hist[r.team].append(r)
            i += 1
        while window and window[0].ts < cut + CUT_MARGIN_S - YEAR_S:
            book.prior_move(window.popleft(), -1)
        hist = team_hist.get(tgt.team, [])
        prev = _previous(tgt, cut, rec_of, schedules.get(tgt.team))
        absent, ksrc = k_persist(prev)
        out[(tgt.eid, tgt.team)] = _evaluate(book, tgt, hist, absent, ksrc, cut)
    return out


def _previous(
    tgt: XiTarget,
    cut: int,
    rec_of: Mapping[tuple[int, int], SideRec],
    schedule: Sequence[tuple[int, int]] | None,
) -> SideRec | None:
    """The team's previous match (start <= cut) in its schedule; its Q1
    record or None (not a lineup match -> k_absence_source none)."""
    if not schedule:
        return None
    j = bisect.bisect_right(schedule, (cut, 1 << 62)) - 1
    if j < 0:
        return None
    return rec_of.get((schedule[j][1], tgt.team))


# --------------------------------------------------------------------------
# F10: pair memory on the tape (D-M5)
F10_MARKETS = ("goals_for", "shots_for", "cards_points_for", "corners_for")


def residual(y: float, c: float) -> float:
    """Amendment F10: log((y + 0.5) / (c + 0.5))."""
    return math.log((y + RESID_PAD) / (c + RESID_PAD))


@dataclass
class PairRow:
    eid: int
    ts: int
    market: str
    side: int  # 0 home, 1 away
    team: int
    opp: int
    centre: float
    y: float


def pair_sweep(rows: Sequence[PairRow]) -> dict[RowKey, dict[str, Any]]:
    """Per side row with k >= 1: k, the mean residual of the side in the
    pair's last <= 5 meetings starting <= t_b - 3 h (1095 d), and the placebo
    candidates - the side's own residuals of earlier matches (<= t_b - 3 h,
    1095 d) against OTHER opponents, the two latest earlier matches of the
    side out (>= 3 back). A row's own outcome is filed only after every row
    of its day was read."""
    order = sorted(rows, key=lambda r: (t_build(r.ts), r.ts, r.eid, r.side))
    meet: dict[tuple[str, int, int], list[tuple[int, float]]] = defaultdict(list)
    own: dict[tuple[str, int], list[tuple[int, int, int, float]]] = defaultdict(list)
    out: dict[RowKey, dict[str, Any]] = {}
    j = 0
    while j < len(order):
        day = t_build(order[j].ts)
        k = j
        while k < len(order) and t_build(order[k].ts) == day:
            k += 1
        cut = day - CUT_MARGIN_S
        for r in order[j:k]:
            prior = [
                (t, v)
                for t, v in meet.get((r.market, r.team, r.opp), [])
                if t <= cut and r.ts - t <= PAIR_WINDOW_S
            ][-PAIR_K_MAX:]
            if not prior:
                continue
            hist = [h for h in own.get((r.market, r.team), []) if h[0] <= cut]
            cands = [
                (t, e, v)
                for t, e, o, v in hist[: max(0, len(hist) - 2)]
                if o != r.opp and r.ts - t <= PAIR_WINDOW_S
            ]
            out[(r.eid, r.market, 0, r.side)] = {
                "k": len(prior),
                "rbar": float(np.mean([v for _, v in prior])),
                "cand_ts": [c[0] for c in cands],
                "cand_eid": [c[1] for c in cands],
                "cand_r": [c[2] for c in cands],
            }
        for r in order[j:k]:
            if not (math.isfinite(r.y) and math.isfinite(r.centre)):
                continue
            v = residual(r.y, r.centre)
            meet[(r.market, r.team, r.opp)].append((r.ts, v))
            own[(r.market, r.team)].append((r.ts, r.eid, r.opp, v))
        j = k
    for lst in own.values():
        lst.sort()
    return out


def pair_x(k: int, rbar: float, big_k: float) -> float:
    """x = w(k) r, w = k / (k + K); K = inf -> 0 (offset mode)."""
    return 0.0 if math.isinf(big_k) else k / (k + big_k) * rbar


def pair_placebo(
    info: Mapping[str, Any], seed_rng: np.random.Generator
) -> tuple[int, int, float] | None:
    """(donor event, donor ts, mean of k residuals drawn without replacement
    from the side's candidates) or None when fewer than k exist."""
    k = int(info["k"])
    n = len(info["cand_r"])
    if n < k:
        return None
    pick = seed_rng.choice(n, size=k, replace=False)
    j = int(pick[np.argmax(np.asarray(info["cand_ts"])[pick])])
    r = float(np.mean(np.asarray(info["cand_r"], dtype=float)[pick]))
    return int(info["cand_eid"][j]), int(info["cand_ts"][j]), r


# --------------------------------------------------------------------------
# line probabilities (P3 / P4), NB at the installed alpha
Z_LINES = (-1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5)


def nb_over(mu: float, alpha: float, line: float) -> float:
    """P(X > line) of an NB count (variance mu + alpha mu^2); alpha <= 1e-9
    is the Poisson."""
    k_max = math.floor(line)
    if mu <= 0:
        return 0.0
    if alpha <= 1e-9:
        p = math.exp(-mu)
        cdf = p
        for k in range(1, k_max + 1):
            p *= mu / k
            cdf += p
    else:
        r = 1.0 / alpha
        q = mu / (r + mu)
        p = math.exp(r * math.log(r / (r + mu)))
        cdf = p
        for k in range(k_max):
            p *= (k + r) / (k + 1) * q
            cdf += p
    return min(1.0, max(0.0, 1.0 - cdf))


def fixed_lines(centre: float, alpha: float) -> list[float]:
    sd = math.sqrt(max(centre + alpha * centre * centre, 1e-9))
    return sorted(
        {math.floor(centre + z * sd) + 0.5 for z in Z_LINES if centre + z * sd > 0}
    )


def line_rows(
    frame: mm.Frame,
    c_r: np.ndarray,
    c_c: np.ndarray,
    y: np.ndarray,
    rows: np.ndarray,
) -> tuple[list[int], list[float], list[float], list[float]]:
    ri, pr, pc, yl = [], [], [], []
    for i in rows:
        if not (np.isfinite(c_r[i]) and np.isfinite(c_c[i]) and np.isfinite(y[i])):
            continue
        a = float(frame.dispersion[i])
        for ln in fixed_lines(float(frame.centre[i]), a):
            ri.append(int(i))
            pr.append(nb_over(float(c_r[i]), a, ln))
            pc.append(nb_over(float(c_c[i]), a, ln))
            yl.append(float(y[i] > ln))
    return ri, pr, pc, yl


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


# --------------------------------------------------------------------------
# inputs
def load_tape() -> tuple[dict[str, Any], tuple[str, ...], np.ndarray]:
    with TAPE.open("rb") as f:
        doc = pickle.load(f)
    with TAPE_Y.open("rb") as f:
        y = np.asarray(pickle.load(f)["y"], dtype=float)
    return doc["data"], tuple(doc["markets"]), y


def load_q1() -> dict[str, Any]:
    with Q1.open("rb") as f:
        return dict(pickle.load(f))


def tape_rows(
    cols: Mapping[str, np.ndarray],
    mnames: Sequence[str],
    markets: Iterable[str],
    events: np.ndarray | None = None,
) -> np.ndarray:
    """Row indices of the markets, each on its R11 book, inside the study
    window (start < 2026-12-09) and, if given, the events."""
    sel = np.zeros(len(cols["ev"]), dtype=bool)
    for m in markets:
        if m not in mnames:
            continue
        sel |= (cols["market"] == mnames.index(m)) & (cols["book"] == book_for(m))
    sel &= cols["ts"] < mm.END_TS
    if events is not None:
        sel &= np.isin(cols["ev"], events)
    return np.flatnonzero(sel)


def schedules(
    cols: Mapping[str, np.ndarray], sides: Sequence[SideRec]
) -> dict[int, list[tuple[int, int]]]:
    """Team -> sorted (start, event) of every match in the tape (goals rows)
    or the Q1 records - the previous match of K_persist."""
    sel = cols["market"] == 0  # goals_for, every replayed match
    sch: dict[int, set[tuple[int, int]]] = defaultdict(set)
    for e, t, h, a in zip(
        cols["ev"][sel],
        cols["ts"][sel],
        cols["home_id"][sel],
        cols["away_id"][sel],
        strict=True,
    ):
        sch[int(h)].add((int(t), int(e)))
        sch[int(a)].add((int(t), int(e)))
    for r in sides:
        sch[r.team].add((r.ts, r.eid))
    return {t: sorted(v) for t, v in sch.items()}


def prepare(out_xi: Path = XI_PKL, out_pair: Path = PAIR_PKL) -> dict[str, Any]:
    """Light job (< 4 GB): the XI sweep over Q1 and the pair sweep over the
    tape, pickled for the adapter (declared sources, md5 in the manifest)."""
    t0 = time.time()
    cols, mnames, y = load_tape()
    q1 = load_q1()
    sides = side_records(q1)
    # studied sides: Q1 lineup matches of the study window, not reserve
    n_of: dict[tuple[int, int, str], int] = {}
    prim = {f: m for f, (_, m) in XI_FAMILY.items()}
    for f, m in prim.items():
        idx = tape_rows(cols, mnames, [m])
        for e, sd, h, a, n in zip(
            cols["ev"][idx],
            cols["side"][idx],
            cols["home_id"][idx],
            cols["away_id"][idx],
            cols["n"][idx],
            strict=True,
        ):
            if sd in (0, 1):
                n_of[(int(e), int(h if sd == 0 else a), f)] = int(n)
    start = mm.PERIODS["F1"].dev_start
    targets = [
        XiTarget(
            eid=r.eid,
            ts=r.ts,
            team=r.team,
            comp=r.comp,
            season=r.season,
            n_sample={f: n_of.get((r.eid, r.team, f), 0) for f in prim},
            today=r,
        )
        for r in sides
        if start <= r.ts < mm.END_TS and not r.reserve
    ]
    xi = xi_sweep(sides, targets, schedules(cols, sides))
    with out_xi.open("wb") as fh:
        pickle.dump(xi, fh, protocol=pickle.HIGHEST_PROTOCOL)
    idx = tape_rows(cols, mnames, F10_MARKETS)
    prs = [
        PairRow(
            eid=int(cols["ev"][i]),
            ts=int(cols["ts"][i]),
            market=mnames[int(cols["market"][i])],
            side=int(cols["side"][i]),
            team=int(
                cols["home_id"][i] if cols["side"][i] == 0 else cols["away_id"][i]
            ),
            opp=int(cols["away_id"][i] if cols["side"][i] == 0 else cols["home_id"][i]),
            centre=float(cols["centre"][i]),
            y=float(y[i]),
        )
        for i in idx
        if cols["side"][i] in (0, 1)
    ]
    pairs = pair_sweep(prs)
    with out_pair.open("wb") as fh:
        pickle.dump(pairs, fh, protocol=pickle.HIGHEST_PROTOCOL)
    return {
        "sides": len(sides),
        "xi_targets": len(targets),
        "pair_rows": len(prs),
        "pair_rows_k1": len(pairs),
        "seconds": round(time.time() - t0, 1),
    }


# --------------------------------------------------------------------------
# Q4 (heavy job): team /statistics rates (F8, F9) and card halves (F2)
COPY_DB = mm.REPO / "data/refit_2026-12-09/sofa.db"
HISTORY_COPY = OUT / "cache" / "football_history.pkl"
Q4_PKL = OUT / "q4_stats.pkl"
Q4_KEYS = (
    "cornerKicks",
    "shotsOnGoal",
    "totalShotsOnGoal",
    "accurateCross",
    "touchesInOppBox",
    "expectedGoals",
    "ballPossession",
    "totalClearance",
    "aerialDuelsPercentage",
    "fouls",
    "offsides",
)
Q4_PERIODS = ("ALL", "1ST", "2ND")


def period_figures(statistics: Any) -> dict[str, float]:
    """ "<period>|<key>|<home|away>_<value|total>" -> figure of Q4_KEYS."""
    out: dict[str, float] = {}
    if not isinstance(statistics, dict):
        return out
    for period in statistics.get("statistics") or []:
        if not isinstance(period, dict) or period.get("period") not in Q4_PERIODS:
            continue
        per = str(period.get("period"))
        for group in period.get("groups") or []:
            for item in (group or {}).get("statisticsItems") or []:
                if not isinstance(item, dict) or item.get("key") not in Q4_KEYS:
                    continue
                for side in ("home", "away"):
                    for fld in ("Value", "Total"):
                        v = item.get(f"{side}{fld}")
                        if isinstance(v, int | float) and not isinstance(v, bool):
                            out[f"{per}|{item['key']}|{side}_{fld.lower()}"] = float(v)
    return out


def prep_stats(
    db: Path = COPY_DB, history: Path = HISTORY_COPY, out: Path = Q4_PKL
) -> dict[str, Any]:
    """Q4: one read-only pass (primary-key lookups, chunks of 500) over the
    frozen copy's sofa_event_stats for every football history match with a
    counting statistic or card points: the Q4_KEYS figures by period and the
    card points by half (metrics.calculate_cards_points_by_half, priced as
    football_card_halves.add_match does). Raw figures only - the as-of rates
    are the adapter's."""
    import sqlite3

    from bet.sofa.contracts import GapReason
    from bet.sofa.metrics import calculate_cards_points_by_half

    t0 = time.time()
    if db.resolve() == (mm.REPO / "data" / "sofa.db").resolve():
        raise SystemExit("the live data/sofa.db is never read here (s.2)")
    with history.open("rb") as fh:
        _fp, hist = pickle.load(fh)
    meta: dict[int, tuple[Any, ...]] = {}
    for r in hist:
        if r.ts >= mm.END_TS:
            continue
        v = r.values
        if not any(
            k in v for k in ("corners_for", "cards_points_for", "shots_on_target_for")
        ):
            continue
        meta[r.event_id] = (
            r.ts,
            r.competition_id,
            r.season_id if r.season_id is not None else -1,
            r.home_id,
            r.away_id,
            bool(r.women),
            bool(r.home_reserve),
            bool(r.away_reserve),
            v.get("cards_points_for"),
            v.get("goals_for"),
            v.get("corners_for"),
        )
    del hist
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only = 1")
    ids = sorted(meta)
    rows: list[dict[str, Any]] = []
    gaps: Counter[str] = Counter()
    for k in range(0, len(ids), 500):
        chunk = ids[k : k + 500]
        marks = ",".join("?" * len(chunk))
        q = (
            "SELECT sofascore_event_id, statistics_json, incidents_json FROM "
            f"sofa_event_stats WHERE sofascore_event_id IN ({marks})"
        )
        for eid, sj, ij in conn.execute(q, chunk):
            m = meta[int(eid)]
            try:
                st = json.loads(sj) if sj else None
            except ValueError:
                st = None
            try:
                inc = json.loads(ij) if ij else None
            except ValueError:
                inc = None
            rec: dict[str, Any] = {
                "event_id": int(eid),
                "ts": m[0],
                "comp": m[1],
                "season": m[2],
                "home_id": m[3],
                "away_id": m[4],
                "women": m[5],
                "home_reserve": m[6],
                "away_reserve": m[7],
                "goals": m[9],
                "corners": m[10],
                "cards": m[8],
                "figures": period_figures(st),
                "card_halves": None,
            }
            if m[8] is not None and isinstance(inc, dict):
                stats = {"yellowCards": (0.0, 0.0) if sum(m[8]) == 0 else (1.0, 0.0)}
                halves = calculate_cards_points_by_half(dict(inc), stats)
                if isinstance(halves, GapReason):
                    gaps[str(getattr(halves, "name", halves))] += 1
                else:
                    rec["card_halves"] = halves
            rows.append(rec)
    conn.close()
    info: dict[str, Any] = {
        "db": str(db),
        "history": str(history),
        "events_wanted": len(ids),
        "events_read": len(rows),
        "card_half_gaps": dict(gaps),
        "keys": Q4_KEYS,
        "seconds": round(time.time() - t0, 1),
    }
    with out.open("wb") as fh:
        pickle.dump({"meta": info, "rows": rows}, fh, protocol=pickle.HIGHEST_PROTOCOL)
    return info


# --------------------------------------------------------------------------
# F2 card halves, derived like SHEET (ruling R11; football_card_halves)
def card_half_shares(matches: Sequence[Mapping[str, Any]]) -> dict[int, float | None]:
    """Event -> the competition's as-of first-half share of card points
    (CardHalfRates.half_share: shrunk toward the gender's with SHARE_M
    matches; None below MIN_GENDER_MATCHES), from the matches starting
    <= t_b - 3 h of each event. ``matches``: event_id, ts, comp, women,
    halves (((h1 home, h1 away), (h2 home, h2 away)) or None)."""
    from bet.sofa.football_card_halves import CardHalfRates

    order = sorted(matches, key=lambda m: (int(m["ts"]), int(m["event_id"])))
    rates = CardHalfRates()
    out: dict[int, float | None] = {}
    j = 0
    for m in sorted(order, key=lambda m: (t_build(int(m["ts"])), int(m["event_id"]))):
        cut = cutoff(int(m["ts"]))
        while j < len(order) and int(order[j]["ts"]) <= cut:
            h = order[j]["halves"]
            if h is not None:
                rates.add_cards(int(order[j]["comp"]), bool(order[j]["women"]), h)
            j += 1
        rates.women_comp.setdefault(int(m["comp"]), bool(m["women"]))
        out[int(m["event_id"])] = rates.half_share(int(m["comp"]), 1)
    return out


def half_rows(
    side_rows: Sequence[tuple[BaselineRow, float, int]],
    share1: float,
    halves: Any,
) -> list[tuple[BaselineRow, float, int]]:
    """The four half rows and two half totals of one match from its two
    cards_points_for side rows: side centre x half share, NB r of the half
    (HALF_NB_R); the total's centre = the sides' sum, alpha matching the
    sum's variance; y from the incidents (nan without them)."""
    from bet.sofa.football_card_halves import HALF_NB_R

    out: list[tuple[BaselineRow, float, int]] = []
    for h, sh in ((1, share1), (2, 1.0 - share1)):
        r = HALF_NB_R[h]
        mus: list[float] = []
        for row, _y, team in sorted(side_rows, key=lambda t: t[0].side):
            mu = row.centre * sh
            mus.append(mu)
            yv = float(halves[h - 1][row.side]) if halves is not None else math.nan
            out.append(
                (
                    row._replace(
                        market=f"cards_points_{h}h_for", centre=mu, dispersion=1.0 / r
                    ),
                    yv,
                    team,
                )
            )
        tot = sum(mus)
        if tot <= 0:
            continue
        row0 = side_rows[0][0]
        yt = float(sum(halves[h - 1])) if halves is not None else math.nan
        out.append(
            (
                row0._replace(
                    market=f"cards_points_{h}h_total",
                    side=-1,
                    centre=tot,
                    dispersion=sum(m * m / r for m in mus) / (tot * tot),
                    cluster=side_rows[0][2],
                ),
                yt,
                side_rows[0][2],
            )
        )
    return out


def load_q4() -> dict[str, Any]:
    with Q4_PKL.open("rb") as fh:
        return dict(pickle.load(fh))


# --------------------------------------------------------------------------
# F8 / F9 style rates from the Q4 /statistics figures, as of t_b - 3 h
STYLE_M = 5.0  # F8 rate shrink toward the comp-season mean, matches (s.18a)
LEAGUE_MIN_SIDES = 60  # 30 matches x 2 sides in the comp-season, else global
F9_WINDOW = 10  # F9: last 10 matches of the team, at least 5 (s.18a)
F9_MIN = 5
STYLE_TRIES = 20  # placebo donor draws before a row has none
GOALS = "goals"
# companion pair -> (market figure, companion figure); "{s}" = home / away
STYLE_PAIRS: dict[str, tuple[str, str]] = {
    "cross_all": ("ALL|cornerKicks|{s}_value", "ALL|accurateCross|{s}_total"),
    "cross_1h": ("1ST|cornerKicks|{s}_value", "1ST|accurateCross|{s}_total"),
    "cross_2h": ("2ND|cornerKicks|{s}_value", "2ND|accurateCross|{s}_total"),
    "sot_touch": ("ALL|shotsOnGoal|{s}_value", "ALL|touchesInOppBox|{s}_value"),
    "sot_xg": ("ALL|shotsOnGoal|{s}_value", "ALL|expectedGoals|{s}_value"),
    "goals_xg": (GOALS, "ALL|expectedGoals|{s}_value"),
}
# F8 market -> the pairs of its two feature columns (None = constant 0,
# pinned by the core's R17 rule); fouls_for is the control and reads the
# corners pair at its own row's n
F8_COLUMNS: dict[str, tuple[str, str | None]] = {
    "corners_for": ("cross_all", None),
    "corners_1h_for": ("cross_1h", None),
    "corners_2h_for": ("cross_2h", None),
    "shots_on_target_for": ("sot_touch", "sot_xg"),
    "goals_for": ("goals_xg", None),
    "fouls_for": ("cross_all", None),
}
F9_QUANT = ("poss", "conc", "cross", "def")


def _fig(figs: Mapping[str, float], key: str, s: str) -> float | None:
    v = figs.get(key.format(s=s))
    return float(v) if v is not None and math.isfinite(float(v)) else None


def side_values(
    rec: Mapping[str, Any], side: int
) -> tuple[dict[str, tuple[float, float]], dict[str, float]]:
    """One side of one Q4 match: (market, companion) of every pair with both
    figures, and the F9 quantities (own possession, possession its opponent
    had = conceded, own crosses attempted, own clearances + aerial duels
    won)."""
    s, o = ("home", "away") if side == 0 else ("away", "home")
    figs: Mapping[str, float] = rec.get("figures") or {}
    pairs: dict[str, tuple[float, float]] = {}
    for p, (mk, ck) in STYLE_PAIRS.items():
        if mk == GOALS:
            g = rec.get("goals")
            mv = (
                float(g[side])
                if g is not None and g[side] is not None and math.isfinite(g[side])
                else None
            )
        else:
            mv = _fig(figs, mk, s)
        cv = _fig(figs, ck, s)
        if mv is not None and cv is not None:
            pairs[p] = (mv, cv)
    q: dict[str, float] = {}
    poss = _fig(figs, "ALL|ballPossession|{s}_value", s)
    conc = _fig(figs, "ALL|ballPossession|{s}_value", o)
    cross = _fig(figs, "ALL|accurateCross|{s}_total", s)
    clr = _fig(figs, "ALL|totalClearance|{s}_value", s)
    aer = _fig(figs, "ALL|aerialDuelsPercentage|{s}_value", s)
    if poss is not None:
        q["poss"] = poss
    if conc is not None:
        q["conc"] = conc
    if cross is not None:
        q["cross"] = cross
    if clr is not None and aer is not None:
        q["def"] = clr + aer
    return pairs, q


class _Cum:
    """Prefix sums over records added in start order: a, b, sum of a^2."""

    __slots__ = ("ts", "a", "b", "aa")

    def __init__(self) -> None:
        self.ts: list[int] = []
        self.a: list[float] = [0.0]
        self.b: list[float] = [0.0]
        self.aa: list[float] = [0.0]

    def add(self, ts: int, a: float, b: float = 0.0) -> None:
        self.ts.append(ts)
        self.a.append(self.a[-1] + a)
        self.b.append(self.b[-1] + b)
        self.aa.append(self.aa[-1] + a * a)

    def upto(self, cut: int) -> int:
        """Records starting <= cut."""
        return bisect.bisect_right(self.ts, cut)

    def window(self, cut: int, n: int) -> tuple[int, int]:
        """(lo, hi): the last <= n records starting in [cut - 365 d, cut]."""
        hi = self.upto(cut)
        return max(hi - n, bisect.bisect_left(self.ts, cut - YEAR_S)), hi


CompSeason = tuple[int, int]


class StyleBook:
    """As-of team and comp-season sums of the Q4 figures (F8, F9). Every
    query takes the cut-off and reads only matches starting <= cut."""

    def __init__(self, rows: Iterable[Mapping[str, Any]]) -> None:
        self.team_pair: dict[tuple[int, str], _Cum] = {}
        self.cs_pair: dict[tuple[CompSeason, str], _Cum] = {}
        self.all_pair: dict[str, _Cum] = {}
        self.team_q: dict[tuple[int, str], _Cum] = {}
        self.cs_q: dict[tuple[CompSeason, str], _Cum] = {}
        self.all_q: dict[str, _Cum] = {}
        self.pool: dict[CompSeason, list[tuple[int, int, int]]] = defaultdict(list)
        self.pool_ts: dict[CompSeason, list[int]] = defaultdict(list)
        self.event: dict[int, tuple[CompSeason, int, int, bool]] = {}
        self.reserve: set[tuple[int, int]] = set()
        for rec in sorted(rows, key=lambda r: (int(r["ts"]), int(r["event_id"]))):
            ts, eid = int(rec["ts"]), int(rec["event_id"])
            cs = (int(rec["comp"]), int(rec["season"]))
            home, away = int(rec["home_id"]), int(rec["away_id"])
            self.event[eid] = (cs, home, away, bool(rec.get("women")))
            for side, team in ((0, home), (1, away)):
                if rec.get("home_reserve" if side == 0 else "away_reserve"):
                    self.reserve.add((eid, team))
                pairs, q = side_values(rec, side)
                for p, (mv, cv) in pairs.items():
                    self.team_pair.setdefault((team, p), _Cum()).add(ts, mv, cv)
                    self.cs_pair.setdefault((cs, p), _Cum()).add(ts, mv, cv)
                    self.all_pair.setdefault(p, _Cum()).add(ts, mv, cv)
                for k, v in q.items():
                    self.team_q.setdefault((team, k), _Cum()).add(ts, v)
                    self.cs_q.setdefault((cs, k), _Cum()).add(ts, v)
                    self.all_q.setdefault(k, _Cum()).add(ts, v)
                self.pool[cs].append((ts, eid, team))
                self.pool_ts[cs].append(ts)

    # ---- F8
    def league(self, cs: CompSeason, p: str, cut: int) -> tuple[float, float] | None:
        """(companion mean per side-match, conversion sum market / sum
        companion) of the comp-season as of cut; < 60 sides -> global."""
        for cum, need in (
            (self.cs_pair.get((cs, p)), LEAGUE_MIN_SIDES),
            (self.all_pair.get(p), 1),
        ):
            if cum is None:
                continue
            j = cum.upto(cut)
            if j >= need and cum.b[j] > 0:
                return cum.b[j] / j, cum.a[j] / cum.b[j]
        return None

    def rate(
        self, team: int, cs: CompSeason, p: str, cut: int, n: int
    ) -> tuple[float, float] | None:
        """(shrunk companion rate, own market mean) over the team's last n
        matches with the pair (<= 365 d, at least SAMPLE_MIN)."""
        cum = self.team_pair.get((team, p))
        lg = self.league(cs, p, cut)
        if cum is None or lg is None:
            return None
        lo, hi = cum.window(cut, n)
        k = hi - lo
        if k < SAMPLE_MIN:
            return None
        sc = cum.b[hi] - cum.b[lo]
        sm = cum.a[hi] - cum.a[lo]
        return (sc + STYLE_M * lg[0]) / (k + STYLE_M), sm / k

    def f8_column(
        self, team: int, cs: CompSeason, p: str, cut: int, n: int
    ) -> tuple[float, float, float] | None:
        """(x, conversion, own market mean): x = log(rate x conversion /
        own mean); None when the mean or the implied centre is 0."""
        r = self.rate(team, cs, p, cut, n)
        lg = self.league(cs, p, cut)
        if r is None or lg is None:
            return None
        implied, smean = r[0] * lg[1], r[1]
        if implied <= 0 or smean <= 0:
            return None
        return math.log(implied / smean), lg[1], smean

    # ---- F9
    def team_mean(self, team: int, q: str, cut: int) -> float | None:
        cum = self.team_q.get((team, q))
        if cum is None:
            return None
        lo, hi = cum.window(cut, F9_WINDOW)
        if hi - lo < F9_MIN:
            return None
        return (cum.a[hi] - cum.a[lo]) / (hi - lo)

    def zstats(self, cs: CompSeason, q: str, cut: int) -> tuple[float, float] | None:
        for cum, need in (
            (self.cs_q.get((cs, q)), LEAGUE_MIN_SIDES),
            (self.all_q.get(q), 2),
        ):
            if cum is None:
                continue
            j = cum.upto(cut)
            if j >= need:
                mu = cum.a[j] / j
                var = cum.aa[j] / j - mu * mu
                if var > 1e-12:
                    return mu, math.sqrt(var)
        return None

    def z(
        self, team: int, q: str, cs: CompSeason, cut: int, at: int | None = None
    ) -> float | None:
        """z of the team's mean over its last 10 (>= 5) matches as of `at`
        (default cut), against the comp-season's side-match values as of cut."""
        m = self.team_mean(team, q, cut if at is None else at)
        st = self.zstats(cs, q, cut)
        if m is None or st is None:
            return None
        return (m - st[0]) / st[1]

    # ---- placebo donors
    def donor(
        self, cs: CompSeason, cut: int, exclude: Sequence[int], rng: np.random.Generator
    ) -> tuple[int, int, int] | None:
        """A random side-match (ts, event, team) of the comp-season starting
        <= cut (strictly before the row's match), team not in `exclude`."""
        j = bisect.bisect_right(self.pool_ts.get(cs, []), cut)
        if j == 0:
            return None
        pool = self.pool[cs]
        for _ in range(STYLE_TRIES):
            d = pool[int(rng.integers(0, j))]
            if d[2] not in exclude:
                return d
        return None


def style_rows(
    book: StyleBook, family: str, rows: Sequence[tuple[BaselineRow, float, int]]
) -> dict[RowKey, dict[str, Any]]:
    """Feature (and the placebo's fixed parts) of every F8 / F9 side row."""
    out: dict[RowKey, dict[str, Any]] = {}
    for r, _, team in rows:
        ev = book.event.get(r.event_id)
        if r.side < 0 or ev is None:
            continue
        cs, home, away, _w = ev
        opp = away if team == home else home
        cut = cutoff(r.ts)
        if family == "F8":
            if r.market not in F8_COLUMNS:
                continue
            cols: list[tuple[str, float, float] | None] = []
            xs: list[float] = []
            ok = True
            for p in F8_COLUMNS[r.market]:
                if p is None:
                    cols.append(None)
                    xs.append(0.0)
                    continue
                c = book.f8_column(team, cs, p, cut, int(r.n_sample))
                if c is None:
                    ok = False
                    break
                cols.append((p, c[1], c[2]))
                xs.append(c[0])
            if ok:
                out[r.key] = {
                    "x": tuple(xs),
                    "cols": cols,
                    "team": team,
                    "opp": opp,
                    "cs": cs,
                    "cut": cut,
                    "n": int(r.n_sample),
                }
        else:
            zp, zc = book.z(team, "poss", cs, cut), book.z(team, "cross", cs, cut)
            oc, od = book.z(opp, "conc", cs, cut), book.z(opp, "def", cs, cut)
            if None in (zp, zc, oc, od):
                continue
            assert zp is not None and zc is not None
            assert oc is not None and od is not None
            out[r.key] = {
                "x": (zp * oc, zc * od),
                "own": (zp, zc),
                "team": team,
                "opp": opp,
                "cs": cs,
                "cut": cut,
            }
    return out


def style_placebo(
    book: StyleBook,
    family: str,
    info: Mapping[RowKey, Mapping[str, Any]],
    seed: int,
) -> dict[RowKey, PlaceboDraw]:
    """F8: the shrunk companion rates of a random OTHER team of the
    comp-season at an earlier match (as of that match's cut-off, the row's
    n), with the row's conversion and own mean; F9: the opponent profile
    (conceded possession, clearances + aerials) of such a team, z-scored
    against the row's comp-season as of the row's cut-off."""
    rng = np.random.default_rng([seed, sum(map(ord, family)), 89])
    out: dict[RowKey, PlaceboDraw] = {}
    for key in sorted(info):
        f = info[key]
        excl = (int(f["team"]), int(f["opp"]))
        for _ in range(STYLE_TRIES):
            d = book.donor(f["cs"], int(f["cut"]), excl, rng)
            if d is None:
                break
            dcut = cutoff(d[0])
            xs: list[float] = []
            if family == "F8":
                for col in f["cols"]:
                    if col is None:
                        xs.append(0.0)
                        continue
                    p, conv, smean = col
                    rr = book.rate(d[2], f["cs"], p, dcut, int(f["n"]))
                    if rr is None or rr[0] * conv <= 0:
                        break
                    xs.append(math.log(rr[0] * conv / smean))
                if len(xs) != len(f["cols"]):
                    continue
            else:
                oc = book.z(d[2], "conc", f["cs"], int(f["cut"]), at=dcut)
                od = book.z(d[2], "def", f["cs"], int(f["cut"]), at=dcut)
                if oc is None or od is None:
                    continue
                xs = [f["own"][0] * oc, f["own"][1] * od]
            out[key] = PlaceboDraw(d[1], d[0], tuple(xs))
            break
    return out


# --------------------------------------------------------------------------
# the adapter
def _spec(
    family: str,
    markets: Sequence[str],
    primary: str,
    features: tuple[str, ...],
    direction: tuple[int, ...],
    control: str | None,
    totals: Mapping[str, str] | None = None,
    **kw: Any,
) -> FamilySpec:
    ms = {m: "count" for m in markets}
    if control:
        ms[control] = "count"
    return FamilySpec(
        family,
        ms,
        primary,
        features,
        direction,
        0.03,
        totals=dict(totals or {}),
        control_markets=(control,) if control else (),
        **kw,
    )


XI_FAMILIES = ("F1", "F4", "F5", "F6", "F7")
PENDING: dict[str, str] = {}  # family -> the job its rows wait for
# F3 (player props): rows from the Q3 player tape, measure_meta_football_players
Q3_DIR = OUT / "q3"
F3_PKL = OUT / "f3.pkl"
STYLE_FAMILIES = ("F8", "F9")


def make_specs() -> dict[str, FamilySpec]:
    uk = {"levels": ("U", "K")}
    return {
        "F1": _spec(
            "F1",
            [
                "corners_for",
                "corners_1h_for",
                "corners_2h_for",
                "corners_total",
                "corners_1h_total",
                "corners_2h_total",
            ],
            "corners_for",
            ("xi_cross",),
            (1,),
            "fouls_for",
            {
                "corners_total": "corners_for",
                "corners_1h_total": "corners_1h_for",
                "corners_2h_total": "corners_2h_for",
            },
            **uk,
        ),
        "F2": FamilySpec(
            "F2",
            {
                m: "count"
                for m in (
                    "cards_points_for",
                    "cards_points_total",
                    "cards_points_1h_for",
                    "cards_points_1h_total",
                    "cards_points_2h_for",
                    "cards_points_2h_total",
                    "offsides_for",
                )
            },
            "cards_points_for",
            ("xi_cards",),
            (1,),
            0.03,
            totals={
                "cards_points_total": "cards_points_for",
                "cards_points_1h_total": "cards_points_1h_for",
                "cards_points_2h_total": "cards_points_2h_for",
            },
            inherit={
                "cards_points_1h_for": "cards_points_for",
                "cards_points_2h_for": "cards_points_for",
            },
            control_markets=("offsides_for",),
            levels=("U", "K"),
        ),
        "F3": FamilySpec(
            "F3",
            {
                m: "count"
                for m in (
                    "player_shots_for",
                    "player_shots_on_target_for",
                    "player_fouls_for",
                    "player_tackles_for",
                )
            },
            "player_shots_for",
            ("redistribution",),
            (1,),
            0.03,
            levels=("U", "K"),
        ),
        "F4": _spec(
            "F4",
            ["tackles_for", "tackles_total"],
            "tackles_for",
            ("xi_tackle",),
            (1,),
            "offsides_for",
            {"tackles_total": "tackles_for"},
            **uk,
        ),
        "F5": _spec(
            "F5",
            [
                "shots_for",
                "shots_1h_for",
                "shots_on_target_for",
                "shots_on_target_1h_for",
                "shots_total",
                "shots_on_target_total",
            ],
            "shots_for",
            ("xi_shot",),
            (1,),
            "fouls_for",
            {
                "shots_total": "shots_for",
                "shots_on_target_total": "shots_on_target_for",
            },
            **uk,
        ),
        "F6": _spec(
            "F6",
            ["saves_for", "saves_total"],
            "saves_for",
            ("gk_sv",),
            (1,),
            "corners_for",
            {"saves_total": "saves_for"},
            **uk,
        ),
        "F7": _spec(
            "F7",
            ["offsides_for", "offsides_1h_for", "offsides_total"],
            "offsides_for",
            ("xi_offside",),
            (1,),
            "cards_points_for",
            {"offsides_total": "offsides_for"},
            **uk,
        ),
        "F8": FamilySpec(
            "F8",
            {
                m: "count"
                for m in (
                    "corners_for",
                    "corners_1h_for",
                    "corners_2h_for",
                    "shots_on_target_for",
                    "goals_for",
                    "fouls_for",
                )
            },
            "corners_for",
            ("style_a", "style_b"),
            (1, 1),
            0.03,
            control_markets=("fouls_for",),
        ),
        "F9": FamilySpec(
            "F9",
            {m: "count" for m in ("corners_for", "corners_1h_for", "shots_for")},
            "corners_for",
            ("poss_match", "cross_match"),
            (1, 0),
            0.03,
            bucket="abs_eta",
        ),
        "F10": FamilySpec(
            "F10",
            {m: "count" for m in F10_MARKETS},
            "goals_for",
            ("pair",),
            (1,),
            0.03,
            mode="offset",
            grid=K_GRID,
        ),
    }


class FootballAdapter:
    sport = "football"

    def __init__(
        self,
        xi: Mapping[tuple[int, int], Mapping[str, Any]] | None = None,
        pairs: Mapping[RowKey, Mapping[str, Any]] | None = None,
        study: mm.Study | None = None,
    ) -> None:
        self._xi = xi
        self._pairs = pairs
        self.study = study or mm.Study()
        self.sources = (
            (str(TAPE), str(TAPE_Y), str(Q1), str(XI_PKL), str(PAIR_PKL))
            + ((str(Q4_PKL),) if Q4_PKL.exists() else ())
            + tuple(
                str(p)
                for p in (Q3_DIR / "tape.pkl", Q3_DIR / "y.pkl", F3_PKL)
                if p.exists()
            )
            if xi is None
            else ()
        )
        self.specs = make_specs()
        self._cache: dict[str, Any] = {}
        self._f3_part: Any = None

    def f3(self) -> Any:
        """The F3 half (measure_meta_football_players.F3Part)."""
        if self._f3_part is None:
            from scripts.sofa import measure_meta_football_players as fp

            self._f3_part = fp.F3Part(self)
        return self._f3_part

    def _family_rows(self, family: str) -> list[tuple[BaselineRow, float, int]]:
        if family == "F3":
            return self.f3().rows()  # type: ignore[no-any-return]
        return self._rows(family)

    # ---- data
    @property
    def xi(self) -> Mapping[tuple[int, int], Mapping[str, Any]]:
        if self._xi is None:
            with XI_PKL.open("rb") as f:
                self._xi = pickle.load(f)
        return self._xi

    @property
    def pairs(self) -> Mapping[RowKey, Mapping[str, Any]]:
        if self._pairs is None:
            with PAIR_PKL.open("rb") as f:
                self._pairs = pickle.load(f)
        return self._pairs

    @property
    def style_book(self) -> StyleBook:
        if "style_book" not in self._cache:
            self._cache["style_book"] = StyleBook(load_q4()["rows"])
        return self._cache["style_book"]  # type: ignore[no-any-return]

    def _style(self, family: str) -> dict[RowKey, dict[str, Any]]:
        ck = f"style_{family}"
        if ck not in self._cache:
            self._cache[ck] = style_rows(self.style_book, family, self._rows(family))
        return self._cache[ck]  # type: ignore[no-any-return]

    def _tape(self) -> tuple[dict[str, Any], tuple[str, ...], np.ndarray]:
        if "tape" not in self._cache:
            self._cache["tape"] = load_tape()
        return self._cache["tape"]  # type: ignore[no-any-return]

    def _q1_events(self) -> dict[str, np.ndarray]:
        if "q1ev" not in self._cache:
            q1 = load_q1()
            self._cache["q1ev"] = q1["events"]
        return self._cache["q1ev"]  # type: ignore[no-any-return]

    def _rows(self, family: str) -> list[tuple[BaselineRow, float, int]]:
        """(row, y, team) of the family: XI families on the Q1 lineup matches
        (side not reserve) from the development start; F10 the side rows with
        k >= 1 (its population)."""
        if family in ("F2", *STYLE_FAMILIES) and not Q4_PKL.exists():
            raise RuntimeError(f"{family}: no rows yet - waits for Q4 (q4_stats.pkl)")
        if family in PENDING:
            raise RuntimeError(f"{family}: no rows yet - waits for {PENDING[family]}")
        ck = f"rows_{family}"
        if ck in self._cache:
            return self._cache[ck]  # type: ignore[no-any-return]
        cols, mnames, y = self._tape()
        spec = self.specs[family]
        events: np.ndarray | None = None
        reserve: set[tuple[int, int]] = set()
        if family in STYLE_FAMILIES:
            reserve = set(self.style_book.reserve)
        elif family != "F10":
            ev = self._q1_events()
            events = np.asarray(ev["event_id"], dtype=np.int64)
            for e, h, a, hr, ar in zip(
                ev["event_id"],
                ev["home_id"],
                ev["away_id"],
                ev["home_reserve"],
                ev["away_reserve"],
                strict=True,
            ):
                if hr:
                    reserve.add((int(e), int(h)))
                if ar:
                    reserve.add((int(e), int(a)))
        idx = tape_rows(cols, mnames, spec.markets, events)
        start = mm.PERIODS[family].dev_start
        out: list[tuple[BaselineRow, float, int]] = []
        for i in idx:
            ts = int(cols["ts"][i])
            if ts < start:
                continue
            side = SIDE_OF_TAPE[int(cols["side"][i])]
            home, away = int(cols["home_id"][i]), int(cols["away_id"][i])
            team = away if side == 1 else home
            m = mnames[int(cols["market"][i])]
            c, a = float(cols["centre"][i]), float(cols["alpha"][i])
            if not (math.isfinite(c) and c > 0 and math.isfinite(a)):
                continue
            eid = int(cols["ev"][i])
            if side >= 0 and (eid, team) in reserve:
                continue
            if family == "F10" and (eid, m, 0, side) not in self.pairs:
                continue
            row = BaselineRow(
                eid,
                ts,
                t_build(ts),
                int(cols["comp"][i]),
                m,
                0,
                side,
                c,
                a,
                int(cols["n"][i]),
                team,
            )
            out.append((row, float(y[i]), team))
        if family == "F2":
            out = [
                t
                for t in out
                if not t[0].market.startswith("cards_points_")
                or t[0].market in ("cards_points_for", "cards_points_total")
            ]
            out += self._f2_halves(out)
        self._cache[ck] = out
        return out

    def _f2_halves(
        self, rows: Sequence[tuple[BaselineRow, float, int]]
    ) -> list[tuple[BaselineRow, float, int]]:
        q4 = load_q4()["rows"]
        shares = card_half_shares(
            [
                {
                    "event_id": r["event_id"],
                    "ts": r["ts"],
                    "comp": r["comp"],
                    "women": r["women"],
                    "halves": r["card_halves"],
                }
                for r in q4
            ]
        )
        halves = {int(r["event_id"]): r["card_halves"] for r in q4}
        by_ev: dict[int, list[tuple[BaselineRow, float, int]]] = defaultdict(list)
        for t in rows:
            if t[0].market == "cards_points_for" and t[0].side >= 0:
                by_ev[t[0].event_id].append(t)
        out: list[tuple[BaselineRow, float, int]] = []
        for eid, sides in by_ev.items():
            s1 = shares.get(eid)
            if len(sides) != 2 or s1 is None:
                continue
            out += half_rows(sides, s1, halves.get(eid))
        return out

    # ---- protocol
    def baseline_rows(self, family: str) -> Iterable[BaselineRow]:
        return [r for r, _, _ in self._family_rows(family)]

    def outcomes(self, family: str) -> Mapping[RowKey, float]:
        return {r.key: y for r, y, _ in self._family_rows(family) if math.isfinite(y)}

    def clusters(self, family: str) -> Mapping[int, tuple[tuple[int, ...], ...]]:
        if family == "F3":
            return self.f3().clusters()  # type: ignore[no-any-return]
        cols, _, _ = self._tape()
        out: dict[int, tuple[tuple[int, ...], ...]] = {}
        for r, _, _ in self._rows(family):
            if r.event_id not in out:
                out[r.event_id] = ((0,), (0,))
        sel = np.isin(cols["ev"], np.fromiter(out, dtype=np.int64)) & (
            cols["market"] == 0
        )
        for e, h, a in zip(
            cols["ev"][sel], cols["home_id"][sel], cols["away_id"][sel], strict=True
        ):
            out[int(e)] = ((int(h),), (int(a),))
        return out

    def strata(self, family: str) -> Mapping[str, Mapping[RowKey, str]]:
        ev = self._q1_events()
        q1meta = {
            int(e): (bool(w), bool(k), int(v))
            for e, w, k, v in zip(
                ev["event_id"],
                ev["women"],
                ev["knockout"],
                ev["statistical_version"],
                strict=True,
            )
        }
        comp: dict[RowKey, str] = {}
        women: dict[RowKey, str] = {}
        cup: dict[RowKey, str] = {}
        ver: dict[RowKey, str] = {}
        ksrc: dict[RowKey, str] = {}
        for r, _, team in self._family_rows(family):
            k = r.key
            comp[k] = "TOP" if r.competition in TOP_COMPS else "REST"
            meta = q1meta.get(r.event_id)
            if meta is None and family in STYLE_FAMILIES:
                sev = self.style_book.event.get(r.event_id)
                if sev is not None:
                    women[k] = "women" if sev[3] else "men"
            if meta is not None:
                women[k] = "women" if meta[0] else "men"
                cup[k] = "cup" if meta[1] else "league"
                ver[k] = f"v{meta[2]}"
            if family in XI_FAMILIES and r.side >= 0:
                f = self.xi.get((r.event_id, team))
                if f is not None:
                    ksrc[k] = str(f["ksrc"])
        out: dict[str, Mapping[RowKey, str]] = {"comp_class": comp}
        if women:
            out.update({"women": women, "cup": cup, "statistical_version": ver})
        if ksrc:
            out["k_absence_source"] = ksrc
        if family == "F3":
            return self.f3().strata(out)  # type: ignore[no-any-return]
        return out

    def _xi_key(self, family: str, market: str) -> str:
        if family == "F5" and market in F5_SOT_MARKETS:
            return "F5sot"
        return family

    def feature_rows(
        self, family: str, level: str, grid_value: float | None
    ) -> Mapping[RowKey, Sequence[float]]:
        out: dict[RowKey, Sequence[float]] = {}
        spec = self.specs[family]
        if family == "F3":
            return self.f3().feature_rows(level)  # type: ignore[no-any-return]
        if family in STYLE_FAMILIES:
            return {k: tuple(v["x"]) for k, v in self._style(family).items()}
        if family == "F10":
            gv = math.inf if grid_value is None else float(grid_value)
            for r, _, _ in self._rows(family):
                p = self.pairs.get(r.key)
                if p is not None:
                    out[r.key] = (pair_x(int(p["k"]), float(p["rbar"]), gv),)
            return out
        for r, _, team in self._rows(family):
            if r.side < 0 or r.market in spec.totals:
                continue
            f = self.xi.get((r.event_id, team))
            if f is None or not f[f"prof_{level}"]:
                continue
            v = f.get(self._xi_key(family, r.market))
            if v is None or v.get(level) is None:
                continue
            out[r.key] = (float(v[level]),)
        return out

    def placebo_draw(
        self, family: str, level: str, seed: int, grid_value: float | None
    ) -> Mapping[RowKey, PlaceboDraw]:
        """s.11 (amendments): XI families - the index of a random earlier
        team-season lineup match's XI (>= 3 back) at today's rates and
        denominator; F10 - k residuals of the side against other opponents
        drawn without replacement (same draw at every grid value)."""
        if family == "F10":
            return self._pair_placebo(seed, grid_value)
        if family == "F3":
            return self.f3().placebo_draw(level, seed)  # type: ignore[no-any-return]
        if family in STYLE_FAMILIES:
            return style_placebo(self.style_book, family, self._style(family), seed)
        feats = self.feature_rows(family, level, grid_value)
        out: dict[RowKey, PlaceboDraw] = {}
        rng = np.random.default_rng([seed, sum(map(ord, family)), 11])
        for r, _, team in self._rows(family):
            if r.key not in feats:
                continue
            f = self.xi[(r.event_id, team)]
            v = f[self._xi_key(family, r.market)]
            pool = list(f["pool"])
            d = mm.draw_earlier(pool, r.ts, r.event_id, rng)
            if d is None:
                continue
            x = v["pool_x"][pool.index(d)]
            if x is None:
                continue
            out[r.key] = PlaceboDraw(d[1], d[0], (float(x),))
        return out

    def _pair_placebo(
        self, seed: int, grid_value: float | None
    ) -> Mapping[RowKey, PlaceboDraw]:
        ck = self._cache.get("pair_draw")
        if ck is None or ck[0] != seed:
            draws: dict[RowKey, tuple[int, int, float, int]] = {}
            for r, _, _ in self._rows("F10"):
                p = self.pairs.get(r.key)
                if p is None:
                    continue
                rng = np.random.default_rng(
                    [seed, r.event_id % (1 << 31), sum(map(ord, r.market)), r.side + 1]
                )
                d = pair_placebo(p, rng)
                if d is not None:
                    draws[r.key] = (d[0], d[1], d[2], int(p["k"]))
            ck = (seed, draws)
            self._cache["pair_draw"] = ck
        gv = math.inf if grid_value is None else float(grid_value)
        return {
            k: PlaceboDraw(e, t, (pair_x(kk, rb, gv),))
            for k, (e, t, rb, kk) in ck[1].items()
        }

    def line_calibration(
        self,
        family: str,
        frame: mm.Frame,
        c_r: np.ndarray,
        c_c: np.ndarray,
        y: np.ndarray,
    ) -> dict[str, list[float]]:
        """R2: fixed lines of the primary market (base centre +- z SD at the
        row's alpha), each arm recalibrated logit a + b on DEVELOPMENT rows
        (split dev) - frozen; the exam never refits."""
        if (frame.split == "exam").any():
            raise mm.ExamLeakError("line_calibration: exam rows handed to the fit")
        spec = self.specs[family]
        dsel = np.flatnonzero(
            (frame.market == spec.primary_market) & (frame.split == "dev")
        )
        _, pr, pc, yl = line_rows(frame, c_r, c_c, y, dsel)
        if not yl:
            raise ValueError(f"line_calibration {family}: no development line rows")
        ab_r = fit_recal(np.array(pr), np.array(yl))
        ab_c = fit_recal(np.array(pc), np.array(yl))
        return {
            "r": [ab_r[0], ab_r[1]],
            "c": [ab_c[0], ab_c[1]],
            "n_lines": [float(len(yl))],
        }

    def line_probs(
        self,
        family: str,
        frame: mm.Frame,
        c_r: np.ndarray,
        c_c: np.ndarray,
        y: np.ndarray,
        calibration: Mapping[str, Sequence[float]] | None = None,
    ) -> tuple[Any, Any, Any, Any]:
        if calibration is None:
            raise ValueError(f"line_probs {family}: no frozen line calibration (R2)")
        ab_r = (float(calibration["r"][0]), float(calibration["r"][1]))
        ab_c = (float(calibration["c"][0]), float(calibration["c"][1]))
        sel = np.flatnonzero(frame.market == self.specs[family].primary_market)
        ri, pr, pc, yl = line_rows(frame, c_r, c_c, y, sel)
        return (
            frame.event_id[np.array(ri, dtype=np.int64)],
            apply_recal(np.array(pr), ab_r),
            apply_recal(np.array(pc), ab_c),
            np.array(yl),
        )


def make_adapter() -> FootballAdapter:
    return FootballAdapter()


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prepare")
    sp = sub.add_parser("prep-stats")
    sp.add_argument("--db", type=Path, default=COPY_DB)
    sp.add_argument("--history", type=Path, default=HISTORY_COPY)
    sp.add_argument("--out", type=Path, default=Q4_PKL)
    a = ap.parse_args(argv)
    if a.cmd == "prepare":
        print(json.dumps(prepare()))
    elif a.cmd == "prep-stats":
        print(json.dumps(prep_stats(a.db, a.history, a.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
