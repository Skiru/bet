"""epochs.TENNIS_AFTER_GAMES: "1. set - 1X2 po N gemach" - parsed, priced from
the point model's holds, graded from Sofascore's /point-by-point."""

from __future__ import annotations

import itertools
import json
from datetime import timedelta
from typing import Any

import numpy as np
import pytest

from bet.sofa import epochs
from bet.sofa import tennis_after_games as tag
from bet.sofa.offer import classify_odd
from bet.sofa.superbet_names import names as superbet_names
from bet.sofa.timeutil import now as utcnow

NAMES = ("Duje Ajdukovic", "Hugo Dellien")


@pytest.mark.parametrize("set_no", [1, 2])
@pytest.mark.parametrize("games", [2, 4, 6])
def test_both_names_of_the_market_read(set_no: int, games: int) -> None:
    market = f"lead_set{set_no}_after{games}"
    for title in (f"{set_no}. set - 1X2 po {games} gemach",
                  f"{set_no}. set - będzie prowadzić po {games} gemach"):
        assert tag.classify(title, f"po {games} - Hugo Dellien", NAMES) == (
            market, "Hugo Dellien", 0.5, "OVER")
        assert tag.classify(title, f"po {games} - Remis", NAMES) == (
            market, tag.DRAW, 0.5, "OVER")


@pytest.mark.parametrize(("title", "selection"), [
    ("1. set - 1X2 po 2 gemach", "po 4 - Hugo Dellien"),  # another count
    ("1. set - 1X2 po 2 gemach", "po 2 - Carlos Alcaraz"),
    ("1. set - 1X2 po 3 gemach", "po 3 - Remis"),
    ("3. set - 1X2 po 2 gemach", "po 2 - Remis"),
    ("1. set - dokładny wynik po 4 gemach", "2:2"),
])
def test_another_question_is_not_read(title: str, selection: str) -> None:
    assert tag.classify(title, selection, NAMES) is None


def test_offer_reads_them_only_with_the_flag_and_names_them_back() -> None:
    odd = {"marketName": "1. set - 1X2 po 2 gemach", "name": "po 2 - Remis",
           "price": 1.7, "status": "active"}
    off, _ = classify_odd(odd, listing_names=NAMES)
    on, _ = classify_odd(odd, listing_names=NAMES, tennis_after_games=True)
    assert off is None or off[0] not in tag.MARKETS
    assert on == ("lead_set1_after2", tag.DRAW, 0.5, "OVER")
    leg = {"sport": "tennis", "market": on[0], "subject": tag.DRAW, "line": 0.5,
           "direction": "OVER", "home": NAMES[0], "away": NAMES[1]}
    got = superbet_names(leg, NAMES)
    assert got is not None
    assert tuple(got)[:2] == ("1. set - 1X2 po 2 gemach", "po 2 - Remis")


@pytest.mark.parametrize("games", [2, 4, 6])
def test_lead_probabilities_equal_enumeration(
        games: int, monkeypatch: pytest.MonkeyPatch) -> None:
    pa, pb = 0.66, 0.58
    monkeypatch.setattr(tag, "draw_serve_probabilities",
                        lambda f, n, rng: (np.full(n, pa), np.full(n, pb)))
    ha, hb = (float(tag.hold_probabilities(np.array([p]))[0]) for p in (pa, pb))
    want = [0.0, 0.0, 0.0]
    for wins in itertools.product((True, False), repeat=games):
        p, lead = 1.0, 0
        for i, home_won in enumerate(wins):  # the order of serve does not matter
            home = ha if i % 2 == 0 else 1 - hb
            p *= home if home_won else 1 - home
            lead += 1 if home_won else -1
        want[0 if lead > 0 else 1 if lead == 0 else 2] += p
    got = tag.lead_probabilities(None, games, seed=1, sims=10)  # type: ignore[arg-type]
    assert got == pytest.approx(want) and sum(got) == pytest.approx(1.0)


def _pbp(winners: list[int], set_no: int = 1) -> dict[str, Any]:
    """One set's games in Sofascore's newest-first shape."""
    h = a = 0
    out = []
    for i, w in enumerate(winners):
        h, a = h + (w == 1), a + (w == 2)
        out.append({"game": i + 1, "points": [], "score": {
            "homeScore": h, "awayScore": a, "serving": 1 + i % 2, "scoring": w}})
    return {"pointByPoint": [{"set": set_no, "games": out[::-1]}]}


def _event(h: int, a: int) -> dict[str, Any]:
    return {"id": 7, "status": {"type": "finished", "code": 100},
            "startTimestamp": 0, "homeScore": {"period1": h},
            "awayScore": {"period1": a}}


WINNERS = [1, 2, 1, 1, 2, 1, 1, 1]  # 6:2; 1:1, 3:1, 4:2


def test_grading_from_the_games() -> None:
    ev, pbp = _event(6, 2), _pbp(WINNERS)
    value = tag.after_games_value
    assert value("lead_set1_after2", None, ev, pbp) == 1.0
    assert value("lead_set1_after2", True, ev, pbp) == 0.0
    assert value("lead_set1_after4", True, ev, pbp) == 1.0
    assert value("lead_set1_after6", False, ev, pbp) == 0.0


def test_a_feed_that_contradicts_itself_is_no_grade() -> None:
    value = tag.after_games_value
    pbp = _pbp(WINNERS)
    assert value("lead_set1_after2", None, _event(6, 2), None) == "NO_POINT_BY_POINT"
    assert value("lead_set1_after2", None, _event(6, 3), pbp) == (
        "DISAGREES_WITH_SET_SCORE")
    hole = _pbp(WINNERS)
    del hole["pointByPoint"][0]["games"][3]
    assert isinstance(value("lead_set1_after2", None, _event(6, 2), hole), str)
    assert isinstance(value("lead_set2_after2", None, _event(6, 2), pbp), str)


def test_settle_and_regrade_give_the_same_grade() -> None:
    from scripts.sofa.regrade_settled import grade_live
    from scripts.sofa.run_settle import _settle_after_games

    fixture = {"home_name": NAMES[0], "away_name": NAMES[1], "sport": "tennis",
               "sofascore_event_id": 7}
    ev, pbp = _event(6, 2), _pbp(WINNERS)
    for subject, want in ((tag.DRAW, "LOSS"), (NAMES[0], "WIN"), (NAMES[1], "LOSS")):
        row = {"market": "lead_set1_after4", "subject": subject, "line": 0.5,
               "direction": "OVER", "sport": "tennis"}
        got = _settle_after_games(row, ev, fixture, pbp)
        assert not isinstance(got, str) and got[1] == want
        assert grade_live(row, ev, fixture, None, None, None, json.dumps(pbp)) == got


class _Cache:
    def __init__(self) -> None:
        self.saved: dict[int, Any] = {}

    def get_event_extra(self, eid: int, kind: str) -> Any:
        assert kind == "point_by_point"
        return self.saved.get(eid)

    def save_event_extra(self, eid: int, kind: str, payload: Any, status: str) -> None:
        self.saved[eid] = payload or {}


class _Client:
    def __init__(self, payload: Any) -> None:
        self.payload, self.asked = payload, 0

    def event_point_by_point(self, eid: int) -> Any:
        self.asked += 1
        return self.payload


def test_an_early_empty_answer_is_asked_again() -> None:
    from bet.sofa.samples import fetch_point_by_point as fetch

    fresh = {**_event(6, 2), "startTimestamp": (utcnow() - timedelta(hours=5)).timestamp()}
    cache, client = _Cache(), _Client(None)
    assert fetch(client, cache, fresh) is None and cache.saved == {}  # type: ignore[arg-type]
    client.payload = _pbp(WINNERS)
    assert fetch(client, cache, fresh) == client.payload  # type: ignore[arg-type]
    assert fetch(client, cache, fresh) and client.asked == 2  # type: ignore[arg-type]
    # days later an empty answer is the answer
    old_cache, empty = _Cache(), _Client(None)
    assert fetch(empty, old_cache, _event(6, 2)) is None  # type: ignore[arg-type]
    assert old_cache.saved == {7: {}}


def test_no_sample_no_builder() -> None:
    from bet.sofa.tennis_winner import RATING_ONLY_MARKETS

    assert epochs.TENNIS_AFTER_GAMES_MARKETS == tag.MARKETS <= RATING_ONLY_MARKETS
    assert epochs.FOOTBALL_CORNER_COMBO_MARKETS <= RATING_ONLY_MARKETS


def test_a_refetch_asks_past_the_cache_and_never_loses_a_payload() -> None:
    from bet.sofa.samples import fetch_point_by_point as fetch

    ev = _event(6, 2)
    cache, client = _Cache(), _Client(_pbp(WINNERS))
    cache.saved[7] = _pbp(WINNERS[:3])
    assert fetch(client, cache, ev, refetch=True) == client.payload  # type: ignore[arg-type]
    assert cache.saved[7] == client.payload
    empty = _Client(None)
    assert fetch(empty, cache, ev, refetch=True) == client.payload  # type: ignore[arg-type]
    assert cache.saved[7] == client.payload


def test_gaps_belong_to_their_own_settleability_cell() -> None:
    """A league without corners must never cost its goals markets."""
    from bet.sofa.settleability import DATA_GAP, reason_class, settle_family

    for market in epochs.FOOTBALL_CORNER_COMBO_MARKETS:
        assert settle_family(market) == "corners"
    for market in tag.MARKETS:
        assert settle_family(market) == "point_by_point"
    assert settle_family("goals_total") == "goals"
    for gap in tag.POINT_BY_POINT_GAPS:
        assert reason_class(f"lead_set1_after2:{gap}") == DATA_GAP
