"""epochs.FOOTBALL_CORNER_COMBOS: Superbet's own goals-and-corners statements
(one ";" name, one odd) - read whole or not at all, priced as one joint event,
graded as one yes / no fact."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pytest

from bet.sofa import epochs
from bet.sofa import football_corner_combos as fcc
from bet.sofa import football_sim_sheet as fss
from bet.sofa.contracts import Fixture, PricedRung
from bet.sofa.football_sim import Centres, neutral_params
from bet.sofa.offer import classify_odd
from bet.sofa.superbet_names import names as superbet_names

SIDES = ("Real Madryt", "Osasuna")
R = "rzutów rożnych"
CASES = [
    (f"Powyżej 1.5 gola w meczu; Powyżej 7.5 {R}", fcc.TOTALS, "O1.5/O7.5"),
    (f"Poniżej 3.5 gola w meczu; Poniżej 11.5 {R}", fcc.TOTALS, "U3.5/U11.5"),
    (f"Real Madryt strzeli powyżej 0.5 gola; Real Madryt wykona powyżej 2.5 {R}",
     fcc.TEAM_TOTALS, "1:O0.5/O2.5"),
    (f"Osasuna strzeli poniżej 1.5 gola; Osasuna wykona poniżej 5.5 {R}",
     fcc.TEAM_TOTALS, "2:U1.5/U5.5"),
    (f"Osasuna strzeli powyżej 0.5 gola; Osasuna wykona więcej {R}",
     fcc.TEAM_GOALS_MOST, "2:O0.5"),
    (f"Real Madryt wygra obie połowy; Real Madryt wykona więcej {R}",
     fcc.WIN_HALVES_MOST, "1"),
    (f"Real Madryt wygra mecz; Real Madryt wykona więcej {R}", fcc.WIN_MOST, "1"),
    (f"Real Madryt strzeli powyżej 1.5 gola; Real Madryt wygra mecz; "
     f"Real Madryt wykona powyżej 4.5 {R}", fcc.TEAM_GOALS_WIN, "1:O1.5/O4.5"),
    (f"Osasuna będzie prowadzić w dowolnym momencie meczu; Osasuna wykona "
     f"więcej {R}", fcc.LEAD_MOST, "2"),
]


@pytest.mark.parametrize(("name", "market", "subject"), CASES)
def test_both_spellings_read_and_the_words_round_trip(
        name: str, market: str, subject: str) -> None:
    want = (market, subject, 0.5, "OVER")
    old = name.replace(R, "rz.rożnych")
    assert fcc.classify(name, name, SIDES) == want
    assert fcc.classify(old, old, SIDES) == want
    assert fcc.superbet_words(market, subject, SIDES) == (name, name)


@pytest.mark.parametrize("name", [
    # two different sides: another question, never one side's statement
    f"Real Madryt strzeli powyżej 0.5 gola; Osasuna wykona więcej {R}",
    f"Real Madryt strzeli powyżej 0.5 gola; Barcelona wykona powyżej 2.5 {R}",
    f"Barcelona strzeli powyżej 0.5 gola; Barcelona wykona więcej {R}",
    f"Powyżej 1.5 gola w 1. połowie; Powyżej 7.5 {R}",
    f"Powyżej 1.5 gola w meczu; Powyżej 7.5 {R} w 1. połowie",
    f"Powyżej 1.5 gola w meczu; Powyżej 7.5 {R}; Powyżej 2.5 kartek w meczu",
    f"Powyżej 1.5 gola w meczu; Real Madryt wykona więcej {R}",
    "Powyżej 1.5 gola w meczu",
])
def test_a_statement_that_does_not_read_whole_is_not_read(name: str) -> None:
    assert fcc.classify(name, name, SIDES) is None


def test_a_selection_that_is_not_the_statement_is_not_read() -> None:
    name = CASES[0][0]
    assert fcc.classify(name, "Nie", SIDES) is None


def test_offer_reads_them_only_with_the_flag() -> None:
    name = CASES[0][0]
    odd = {"marketName": name, "name": name, "price": 1.4, "status": "active"}
    off, _ = classify_odd(odd, listing_names=SIDES)
    on, _ = classify_odd(odd, listing_names=SIDES, corner_combos=True)
    assert off is None or off[0] not in fcc.MARKETS
    assert on == (fcc.TOTALS, "O1.5/O7.5", 0.5, "OVER")


def test_the_leg_is_named_in_superbets_words() -> None:
    leg = {"sport": "football", "market": fcc.TEAM_GOALS_MOST, "subject": "2:O0.5",
           "line": 0.5, "direction": "OVER", "home": SIDES[0], "away": SIDES[1]}
    got = superbet_names(leg, SIDES)
    assert got is not None and got[0] == CASES[4][0] and "__" not in got[0]


# --- the price ------------------------------------------------------------------

CENTRES = Centres(goals=(1.7, 1.0), halves={"corners": ((2.6, 1.9), (3.0, 2.3))},
                  cards=None)


def test_the_simulated_event_is_the_joint_not_a_product() -> None:
    pricer = fss.SimPricer(neutral_params(), sims=4000)
    ms = pricer.market_sim(17, CENTRES)
    goals = ms.res.goals.sum(axis=0)
    corners = ms.res.counts["corners"].sum(axis=0)
    halves = ms.res.goals
    brute = {
        (fcc.TOTALS, "O1.5/U9.5"): (goals.sum(0) > 1.5) & (corners.sum(0) < 9.5),
        (fcc.TEAM_TOTALS, "2:O0.5/O3.5"): (goals[1] > 0.5) & (corners[1] > 3.5),
        (fcc.TEAM_GOALS_MOST, "1:O1.5"): (goals[0] > 1.5) & (corners[0] > corners[1]),
        (fcc.TEAM_GOALS_WIN, "1:O1.5/O4.5"):
            (goals[0] > 1.5) & (goals[0] > goals[1]) & (corners[0] > 4.5),
        (fcc.WIN_MOST, "2"): (goals[1] > goals[0]) & (corners[1] > corners[0]),
        (fcc.WIN_HALVES_MOST, "1"): (halves[0, 0] > halves[0, 1])
            & (halves[1, 0] > halves[1, 1]) & (corners[0] > corners[1]),
    }
    for (market, subject), want in brute.items():
        got = fcc.sim_event(ms, market, subject)
        assert got is not None and np.array_equal(got, want), (market, subject)
    lead = fcc.sim_event(ms, fcc.LEAD_MOST, "1")
    win = fcc.sim_event(ms, fcc.WIN_MOST, "1")
    assert lead is not None and win is not None
    # who wins led at some moment, and never the other way round
    assert not (win & ~lead).any() and lead.sum() > win.sum()
    assert not (ms.res.led[0] & (goals[0] == 0)).any()
    assert fcc.sim_event(ms, fcc.TOTALS, "1:O1.5/U9.5") is None


class _Rating:
    def __init__(self, values: dict[tuple[str, str], float]) -> None:
        self.values = values

    def centre(self, market: str, side: str | None) -> tuple[float, str] | None:
        v = self.values.get((market, str(side)))
        return None if v is None else (v, "note")

    def fixture_link(self) -> str:
        return "LINKED"


FULL = {("goals_for", "side_a"): 1.7, ("goals_for", "side_b"): 1.0,
        ("corners_1h_for", "side_a"): 2.6, ("corners_1h_for", "side_b"): 1.9,
        ("corners_2h_for", "side_a"): 3.0, ("corners_2h_for", "side_b"): 2.3}


def _fixture(sport: str = "football") -> Fixture:
    return Fixture(
        sofascore_event_id=123, superbet_event_ids=["9"], sport=sport,  # type: ignore[arg-type]
        kickoff_utc=datetime(2026, 12, 26, 15, tzinfo=UTC), home_name=SIDES[0],
        away_name=SIDES[1], home_entity_id=1, away_entity_id=2,
        competition_name="LaLiga", competition_id=8, season_id=4,
        category_name="Spain", identity="CONFIRMED", round_number=None,
        round_name=None, cup_round_type=None, previous_leg_event_id=None,
        venue_name=None, referee=None, ground_type=None, default_period_count=2)


def test_sheet_row_and_its_refusals() -> None:
    from scripts.sofa.run_sheet import corner_combo_rows

    rung = PricedRung(market=fcc.TOTALS, subject="O1.5/O7.5", line=0.5, over_odds=1.4,
                      under_odds=None,
                      fetched_at_utc=datetime(2026, 12, 26, 9, tzinfo=UTC))
    pricer = fss.SimPricer(neutral_params(), sims=2000)
    rows, skipped = corner_combo_rows(
        _fixture(), rung, _Rating(FULL), pricer, {}, True)  # type: ignore[arg-type]
    assert skipped == [] and [r.direction for r in rows] == ["OVER"]
    assert rows[0].football_corner_combo_rule == epochs.FOOTBALL_CORNER_COMBOS
    assert rows[0].sample_size == 0 and rows[0].market_p is None
    assert any(n.startswith(fcc.NOTE) for n in rows[0].notes)
    # one corners centre missing: no row, never another estimator
    part = {k: v for k, v in FULL.items() if k != ("corners_2h_for", "side_b")}
    rows, skipped = corner_combo_rows(
        _fixture(), rung, _Rating(part), pricer, {}, True)  # type: ignore[arg-type]
    assert rows == [] and skipped[0][1].value == "NOT_RATED"


# --- the grade ------------------------------------------------------------------


def _event(ht: tuple[int, int] | None, ft: tuple[int, int]) -> dict[str, Any]:
    out: dict[str, Any] = {"id": 5, "status": {"code": 100, "type": "finished"}}
    for i, side in enumerate(("homeScore", "awayScore")):
        out[side] = {"current": ft[i], "normaltime": ft[i]}
        if ht is not None:
            out[side].update(period1=ht[i], period2=ft[i] - ht[i])
    return out


def _goals(*goals: tuple[int, int, int]) -> dict[str, Any]:
    """(minute, home, away) running score, newest first like Sofascore."""
    items = []
    prev = (0, 0)
    for minute, h, a in goals:
        items.append({"incidentType": "goal", "incidentClass": "regular",
                      "time": minute, "homeScore": h, "awayScore": a,
                      "isHome": h > prev[0]})
        prev = (h, a)
    return {"incidents": items[::-1]}


def test_grading_every_statement() -> None:
    ev = _event((1, 0), (2, 1))
    c = (6.0, 3.0)
    want = {
        (fcc.TOTALS, "O2.5/O8.5"): 1.0, (fcc.TOTALS, "O2.5/O9.5"): 0.0,
        (fcc.TOTALS, "U3.5/U9.5"): 1.0, (fcc.TEAM_TOTALS, "2:O0.5/U3.5"): 1.0,
        (fcc.TEAM_GOALS_MOST, "1:O1.5"): 1.0, (fcc.TEAM_GOALS_MOST, "2:O0.5"): 0.0,
        (fcc.TEAM_GOALS_WIN, "1:O1.5/O5.5"): 1.0, (fcc.WIN_MOST, "1"): 1.0,
        (fcc.WIN_HALVES_MOST, "1"): 0.0, (fcc.LEAD_MOST, "1"): 1.0,
    }
    for (market, subject), value in want.items():
        assert fcc.combo_value(market, subject, ev, c, None) == value, (market, subject)
    # equal corners: nobody has more
    assert fcc.combo_value(fcc.WIN_MOST, "1", ev, (4.0, 4.0), None) == 0.0


def test_a_lead_is_read_from_the_goal_order_or_not_at_all() -> None:
    ev = _event((1, 1), (1, 2))
    c = (7.0, 2.0)
    first = _goals((10, 1, 0), (30, 1, 1), (80, 1, 2))
    second = _goals((10, 0, 1), (30, 1, 1), (80, 1, 2))
    assert fcc.combo_value(fcc.LEAD_MOST, "1", ev, c, first) == 1.0
    assert fcc.combo_value(fcc.LEAD_MOST, "1", ev, c, second) == 0.0
    assert fcc.combo_value(fcc.LEAD_MOST, "1", ev, c, None) == "GOAL_ORDER_UNREADABLE"
    # a side with no goal never led: no list needed
    assert fcc.combo_value(fcc.LEAD_MOST, "1", _event((0, 1), (0, 2)), c, None) == 0.0


def test_missing_facts_are_no_grade() -> None:
    ev = _event(None, (2, 0))
    assert fcc.combo_value(fcc.WIN_MOST, "1", ev, None, None) == "NO_CORNERS"
    assert fcc.combo_value(
        fcc.WIN_HALVES_MOST, "1", ev, (5.0, 1.0), None) == "NO_HALF_TIME_SCORE"
    assert fcc.combo_value(fcc.WIN_MOST, "1", ev, (5.0, 1.0), None) == 1.0
    assert fcc.combo_value(fcc.WIN_MOST, "3", ev, (5.0, 1.0), None) == "UNKNOWN_SUBJECT"


def test_settle_and_regrade_give_the_same_grade() -> None:
    from scripts.sofa.regrade_settled import grade_live
    from scripts.sofa.run_settle import _settle_corner_combo

    ev = _event((1, 0), (2, 1))
    row = {"market": fcc.TOTALS, "subject": "O2.5/O8.5", "line": 0.5,
           "direction": "OVER", "sport": "football"}
    stats = {"statistics": [
        {"period": p, "groups": [{"statisticsItems": [
            {"key": "cornerKicks", "name": "Corner kicks", "homeValue": h,
             "awayValue": a, "home": str(h), "away": str(a)}]}]}
        for p, h, a in (("ALL", 6, 3), ("1ST", 2, 1), ("2ND", 4, 2))]}
    from bet.sofa.metrics import extract_flat_statistics

    flat = extract_flat_statistics(stats)
    assert isinstance(flat, dict)
    assert _settle_corner_combo(row, ev, flat, None) == (1.0, "WIN")
    assert grade_live(row, ev, None, json.dumps(stats), None) == (1.0, "WIN")
    got = _settle_corner_combo(row, ev, {}, None)
    assert isinstance(got, str) and got.startswith(f"{fcc.TOTALS}:")
