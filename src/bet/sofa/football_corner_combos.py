"""Superbet's own goals-and-corners combinations, read as ONE selection each -
behind ``epochs.FOOTBALL_CORNER_COMBOS_FROM_UTC``
(``epochs.football_corner_combos``); off, nothing here is reached.

Superbet posts, per match, a list of ready-made statements joined with ";"
("Powyżej 1.5 gola w meczu; Powyżej 7.5 rzutów rożnych"). Each is one odd with
one price of Superbet's own - it is never the product of two legs, and
nothing here multiplies a price or a probability: SHEET reads the JOINT event
off the minute-by-minute simulator (bet.sofa.football_sim), whose corners are
drawn from the same simulated goal paths, and SETTLE grades the statement on
the finished match as one yes / no fact.

Seven statement shapes, all of one market name = one selection, OVER only
(Superbet quotes no complement), line 0.5; "1" / "2" is the listing's first /
second side, both parts must name the same team:

    goals_corners_total           "O1.5/O7.5": match goals / match corners
    team_goals_corners            "1:O0.5/O2.5": the team's goals / corners
    team_goals_most_corners       "1:O0.5": its goals and more corners than
                                  the opponent
    team_goals_win_corners        "1:O1.5/O4.5": its goals, its win, its corners
    team_win_most_corners         "1": its win and more corners
    team_win_halves_most_corners  "1": wins both halves and more corners
    team_lead_most_corners        "1": leads at any moment and more corners

Superbet wrote the corners part "rz.rożnych" until 2026-12-07 and "rzutów
rożnych" from 2026-11-22 (both for two weeks); the same statement either way.
Any other statement (a third part, cards, shots, two different teams) is not
read: another question, not measured.

Settlement: the 90 minutes plus added time, like every football market
(goals ``metrics.regulation_score``; corners the match count, after extra time
1ST + 2ND - the caller passes them). "Leads at any moment" is a fact of the
goal order: a side that won, or led at half time, led; a side that never
scored did not; anything else is read from the timed goal incidents, and
incidents that do not add up to the score are no grade.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from bet.sofa.epochs import FOOTBALL_CORNER_COMBO_MARKETS
from bet.sofa.football_sim import BoolArray, IntArray, MarketSim
from bet.sofa.football_sim_markets import listing_side
from bet.sofa.market_mapper import fold
from bet.sofa.metrics import (
    goal_score_inconsistent,
    half_time_disagrees,
    regulation_score,
)

TOTALS = "goals_corners_total"
TEAM_TOTALS = "team_goals_corners"
TEAM_GOALS_MOST = "team_goals_most_corners"
TEAM_GOALS_WIN = "team_goals_win_corners"
WIN_MOST = "team_win_most_corners"
WIN_HALVES_MOST = "team_win_halves_most_corners"
LEAD_MOST = "team_lead_most_corners"
MARKETS = FOOTBALL_CORNER_COMBO_MARKETS
assert MARKETS == frozenset({
    TOTALS, TEAM_TOTALS, TEAM_GOALS_MOST, TEAM_GOALS_WIN, WIN_MOST,
    WIN_HALVES_MOST, LEAD_MOST})

LINE = 0.5
SIDES = ("1", "2")
NOTE = "FOOTBALL_CORNER_COMBO"

_OU = r"(powyzej|ponizej) (\d+\.5)"
_CORNERS = r"(?:rzutow roznych|rz\.roznych)"
_GOALS = re.compile(rf"^{_OU} gol[ai] w meczu$")
_MATCH_CORNERS = re.compile(rf"^{_OU} {_CORNERS}(?: w meczu)?$")
_T_GOALS = re.compile(rf"^(.+) strzeli {_OU} gol[ai]$")
_T_CORNERS = re.compile(rf"^(.+) wykona {_OU} {_CORNERS}$")
_T_MOST = re.compile(rf"^(.+) wykona wiecej {_CORNERS}$")
_T_WIN = re.compile(r"^(.+) wygra mecz$")
_T_HALVES = re.compile(r"^(.+) wygra obie polowy$")
_T_LEAD = re.compile(r"^(.+) bedzie prowadzic w dowolnym momencie meczu$")

_PAIR = re.compile(r"^(?:([12]):)?([OU])(\d+\.5)/([OU])(\d+\.5)$")
_ONE = re.compile(r"^([12]):([OU])(\d+\.5)$")


def _ou(word: str) -> str:
    return "O" if word == "powyzej" else "U"


def _text(name: str | None) -> str:
    return " ".join(fold(name).split())


def classify(
    market_name: str | None,
    selection_name: str | None,
    listing_names: Sequence[str],
) -> tuple[str, str, float, str] | None:
    """(market, subject, line, "OVER") of one Superbet odd, or None (another
    market, or a statement that does not read whole)."""
    if ";" not in (market_name or ""):
        return None
    text = _text(market_name)
    if _text(selection_name) != text:
        return None  # the statement is its own selection; anything else is new
    parts = [p.strip() for p in text.split(";")]
    if len(parts) == 2:
        goals, corners = _GOALS.match(parts[0]), _MATCH_CORNERS.match(parts[1])
        if goals and corners:
            return (TOTALS, f"{_ou(goals[1])}{goals[2]}/{_ou(corners[1])}{corners[2]}",
                    LINE, "OVER")
    # team statements: every part names one and the same side
    shapes = (_T_GOALS, _T_WIN, _T_HALVES, _T_LEAD, _T_CORNERS, _T_MOST)
    read: list[tuple[re.Pattern[str], re.Match[str]]] = []
    for part in parts:
        hit = next(((s, m) for s in shapes if (m := s.match(part))), None)
        if hit is None:
            return None
        read.append(hit)
    sides = {listing_side(m[1], listing_names) for _, m in read}
    side = sides.pop()
    if sides or side is None:
        return None
    got = tuple(s for s, _ in read)
    if got == (_T_GOALS, _T_CORNERS) or got == (_T_GOALS, _T_WIN, _T_CORNERS):
        g, c = read[0][1], read[-1][1]
        market = TEAM_TOTALS if len(got) == 2 else TEAM_GOALS_WIN
        return market, f"{side}:{_ou(g[2])}{g[3]}/{_ou(c[2])}{c[3]}", LINE, "OVER"
    if got == (_T_GOALS, _T_MOST):
        g = read[0][1]
        return TEAM_GOALS_MOST, f"{side}:{_ou(g[2])}{g[3]}", LINE, "OVER"
    simple: dict[tuple[re.Pattern[str], ...], str] = {
        (_T_WIN, _T_MOST): WIN_MOST, (_T_HALVES, _T_MOST): WIN_HALVES_MOST,
        (_T_LEAD, _T_MOST): LEAD_MOST}
    named = simple.get(got)
    return None if named is None else (named, side, LINE, "OVER")


Parsed = tuple[int | None, tuple[str, float] | None, tuple[str, float] | None]


def parse_subject(market: str, subject: str) -> Parsed | None:
    """(side 0 / 1 or None, goals bound, corners bound) of a row's subject;
    None when it is not a subject of ``market``."""
    if market in (TOTALS, TEAM_TOTALS, TEAM_GOALS_WIN):
        m = _PAIR.match(subject)
        if m is None or (m[1] is None) != (market == TOTALS):
            return None
        side = None if m[1] is None else int(m[1]) - 1
        return side, (m[2], float(m[3])), (m[4], float(m[5]))
    if market == TEAM_GOALS_MOST:
        m = _ONE.match(subject)
        return None if m is None else (int(m[1]) - 1, (m[2], float(m[3])), None)
    if market in (WIN_MOST, WIN_HALVES_MOST, LEAD_MOST) and subject in SIDES:
        return int(subject) - 1, None, None
    return None


def _bound(values: IntArray, bound: tuple[str, float]) -> BoolArray:
    over = values > bound[1]
    return np.asarray(over if bound[0] == "O" else ~over, dtype=np.bool_)


def _holds(
    market: str, parsed: Parsed,
    goals: IntArray, corners: IntArray, led: BoolArray,
) -> BoolArray:
    """The statement on arrays: goals (2 halves, 2 sides, N), the match's
    corners (2 sides, N), led (2 sides, N). One rule for a simulated and a
    finished match."""
    side, g_bound, c_bound = parsed
    full = goals[0] + goals[1]
    if side is None:
        assert g_bound is not None and c_bound is not None
        return _bound(full[0] + full[1], g_bound) & _bound(
            corners[0] + corners[1], c_bound)
    own, opp = side, 1 - side
    out = (_bound(corners[own], c_bound) if c_bound is not None
           else np.asarray(corners[own] > corners[opp], dtype=np.bool_))
    if g_bound is not None:
        out = out & _bound(full[own], g_bound)
    if market in (TEAM_GOALS_WIN, WIN_MOST):
        out = out & (full[own] > full[opp])
    elif market == WIN_HALVES_MOST:
        out = out & (goals[0, own] > goals[0, opp]) & (goals[1, own] > goals[1, opp])
    elif market == LEAD_MOST:
        out = out & led[own]
    return np.asarray(out, dtype=np.bool_)


def sim_event(ms: MarketSim, market: str, subject: str) -> BoolArray | None:
    """The statement's event over the simulated matches; None when it does
    not read or the simulation carries no corners (no corner centres)."""
    parsed = parse_subject(market, subject)
    corners = ms.res.counts.get("corners")
    if parsed is None or corners is None:
        return None
    return _holds(market, parsed, ms.res.goals, corners[0] + corners[1], ms.res.led)


def ever_led(side: int, ht: tuple[int, int], ft: tuple[int, int],
             incidents: Mapping[str, Any] | None) -> bool | None:
    """Did side 0 / 1 lead at any moment of the 90 minutes? None: cannot tell."""
    own, opp = side, 1 - side
    if ft[own] > ft[opp] or ht[own] > ht[opp]:
        return True
    if ft[own] == 0:
        return False
    from bet.sofa.football_sim import read_timed_goals

    timed = read_timed_goals(incidents, ft) if incidents else None
    if timed is None:
        return None
    diff = 0
    for _, _, who in timed:
        diff += 1 if who == own else -1
        if diff > 0:
            return True
    return False


def holds(market: str, subject: str, ht: tuple[int, int], ft: tuple[int, int],
          corners: tuple[int, int], incidents: Mapping[str, Any] | None = None,
          ) -> bool | None:
    """Did the statement happen on a finished match? None: cannot tell."""
    parsed = parse_subject(market, subject)
    if parsed is None:
        return None
    led = np.zeros((2, 1), dtype=np.bool_)
    if market == LEAD_MOST:
        assert parsed[0] is not None
        got = ever_led(parsed[0], ht, ft, incidents)
        if got is None:
            return None
        led[parsed[0], 0] = got
    goals = np.array([[[ht[0]], [ht[1]]], [[ft[0] - ht[0]], [ft[1] - ht[1]]]],
                     dtype=np.int64)
    c = np.array([[corners[0]], [corners[1]]], dtype=np.int64)
    return bool(_holds(market, parsed, goals, c, led)[0])


# The statements that read the half-time score.
NEEDS_HALF_TIME = frozenset({WIN_HALVES_MOST})


def combo_value(market: str, subject: str, event: Mapping[str, Any],
                corners: tuple[float, float] | None,
                incidents: Mapping[str, Any] | None) -> float | str:
    """1.0 / 0.0 of the row on a finished event (graded at line 0.5), or the
    reason it cannot be graded. ``corners`` is the 90-minute count."""
    if parse_subject(market, subject) is None:
        return "UNKNOWN_SUBJECT"
    ev = dict(event)
    if goal_score_inconsistent(ev):
        return "INTERNAL_INCONSISTENT"
    score = regulation_score(ev)
    if score is None:
        return "NO_REGULATION_SCORE"
    if corners is None:
        return "NO_CORNERS"
    ft = (int(score[0]), int(score[1]))
    h1 = (ev.get("homeScore") or {}).get("period1")
    a1 = (ev.get("awayScore") or {}).get("period1")
    ht = ((int(h1), int(a1)) if isinstance(h1, int | float)
          and isinstance(a1, int | float) else None)
    bad = (ht is None or min(ht) < 0 or ht[0] > ft[0] or ht[1] > ft[1]
           or half_time_disagrees(ev, dict(incidents) if incidents else None))
    if bad:
        if market in NEEDS_HALF_TIME:
            return "NO_HALF_TIME_SCORE"
        ht = (0, 0)  # no other statement reads the halves; a lead at half
        # time is then found by the goal order alone
    assert ht is not None
    held = holds(market, subject, ht, ft, (int(corners[0]), int(corners[1])),
                 incidents)
    return "GOAL_ORDER_UNREADABLE" if held is None else 1.0 if held else 0.0


_WHAT = {"O": "over", "U": "under"}


def describe(market: str, subject: str) -> str:
    parsed = parse_subject(market, subject)
    if parsed is None:
        return f"{market} {subject}"
    side, g, c = parsed
    who = "match" if side is None else f"side {side + 1}"
    bits = [] if g is None else [f"{who} goals {_WHAT[g[0]]} {g[1]:g}"]
    if market in (TEAM_GOALS_WIN, WIN_MOST):
        bits.append(f"{who} wins")
    elif market == WIN_HALVES_MOST:
        bits.append(f"{who} wins both halves")
    elif market == LEAD_MOST:
        bits.append(f"{who} leads at some moment")
    bits.append(f"{who} has more corners" if c is None
                else f"{who} corners {_WHAT[c[0]]} {c[1]:g}")
    return " and ".join(bits)


def superbet_words(market: str, subject: str,
                   sides: tuple[str, str] | None) -> tuple[str, str] | None:
    """(market name, selection) as Superbet writes the statement today (the
    selection repeats the name); None when a team name is needed and unknown."""
    parsed = parse_subject(market, subject)
    if parsed is None or (parsed[0] is not None and sides is None):
        return None
    side, g, c = parsed

    def ou(b: tuple[str, float]) -> str:
        return f"{'owyżej' if b[0] == 'O' else 'oniżej'} {b[1]:g}"

    if side is None:
        assert g is not None and c is not None
        text = f"P{ou(g)} gola w meczu; P{ou(c)} rzutów rożnych"
        return text, text
    assert sides is not None
    who = sides[side]
    bits = [] if g is None else [f"{who} strzeli p{ou(g)} gola"]
    if market in (TEAM_GOALS_WIN, WIN_MOST):
        bits.append(f"{who} wygra mecz")
    elif market == WIN_HALVES_MOST:
        bits.append(f"{who} wygra obie połowy")
    elif market == LEAD_MOST:
        bits.append(f"{who} będzie prowadzić w dowolnym momencie meczu")
    bits.append(f"{who} wykona więcej rzutów rożnych" if c is None
                else f"{who} wykona p{ou(c)} rzutów rożnych")
    text = "; ".join(bits)
    return text, text
