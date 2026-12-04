"""A partial feed's half-counted throw-ins and goal kicks are no count (2026-12-04).

Sofascore's partial football feeds (no `passes`) half-count throw-ins and goal
kicks: a negative binomial on both teams' rates in their other matches
(dispersion from the full feed) expects 3.0 genuine throw-in totals of 16 or
less in the 10,587 partial pairs without a zero (871 are there; the full feed's
own tail bounds it at 7.8) and 5.3 genuine goal-kick totals of 4 or less in
10,082 (1,113 are there; bound 3.9). Totals 17 throw-ins and 5 goal kicks are
mixed and kept. shotsOnGoal gets no floor: a partial total of 1 is only 80-87%
placeholder (data/stat_2026-12-04/partial_feed_rest/,
metrics.PARTIAL_FEED_MIN_TOTAL). The payloads below are verbatim from the DB
(docs/sofa/evidence/partial_feed_rest_2026-12-04.json).
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from bet.sofa import football_rating
from bet.sofa.cache import SofaCache
from bet.sofa.config import SofaConfig
from bet.sofa.contracts import GapReason
from bet.sofa.db import migrate
from bet.sofa.metrics import (
    FULL_FEED_MARKER,
    PARTIAL_FEED_MIN_TOTAL,
    extract_flat_statistics,
    extract_metric,
    zero_pair_not_recorded,
)
from bet.sofa.samples import process_historical_event
from scripts.sofa.calibrate_from_cache import match_values
from scripts.sofa.run_settle import STAT_GAP_REASONS

REPO = Path(__file__).resolve().parents[2]
EVIDENCE = REPO / "docs/sofa/evidence/partial_feed_rest_2026-12-04.json"
BOTH = 16384830  # throw-ins 10-2, goal kicks 1-1; corners 3-7, fouls 11-22
GK_FOUR = 17512006  # goal kicks 3-1; throw-ins 17-13
TI_SIXTEEN = 17358992  # throw-ins 8-8; goal kicks 4-6
TI_SEVENTEEN = 17372922  # throw-ins 10-7 (kept)
GK_FIVE = 17599138  # goal kicks 3-2 (kept)


def _case(event_id: int) -> dict[str, Any]:
    doc = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    for entry in doc["events"]:
        if entry["sofascore_event_id"] == event_id:
            return dict(entry)
    raise KeyError(event_id)


def _listing(event_id: int) -> dict[str, Any]:
    return {
        "id": event_id,
        "startTimestamp": 1_762_500_000,
        "status": {"type": "finished", "code": 100},
        "homeTeam": {"id": 1, "name": "Home"},
        "awayTeam": {"id": 2, "name": "Away"},
        "homeScore": {"current": 1, "normaltime": 1},
        "awayScore": {"current": 0, "normaltime": 0},
        "tournament": {
            "id": 5,
            "uniqueTournament": {"id": 224},
            "category": {"sport": {"slug": "football"}},
        },
    }


def _metric(event_id: int, metric: str, is_home: bool = True) -> float | GapReason:
    flat = extract_flat_statistics(_case(event_id)["statistics"])
    return extract_metric(metric, "football", flat, None, _listing(event_id), is_home)


# --- the payloads as stored ---------------------------------------------------


def test_the_stored_payloads_are_partial_feeds() -> None:
    for event_id in (BOTH, GK_FOUR, TI_SIXTEEN, TI_SEVENTEEN, GK_FIVE):
        flat = extract_flat_statistics(_case(event_id)["statistics"])
        assert FULL_FEED_MARKER not in flat["ALL"]


def test_half_counted_throw_ins_and_goal_kicks_are_no_count() -> None:
    metrics = ("throw_ins_total", "throw_ins_for", "goal_kicks_total", "goal_kicks_for")
    for metric in metrics:
        for is_home in (True, False):
            assert _metric(BOTH, metric, is_home) is GapReason.ZERO_NOT_RECORDED


def test_the_same_payload_keeps_its_corners_and_fouls() -> None:
    assert _metric(BOTH, "corners_total") == 10.0
    assert _metric(BOTH, "fouls_total") == 33.0


def test_the_cuts_at_their_edges() -> None:
    assert _metric(TI_SIXTEEN, "throw_ins_total") is GapReason.ZERO_NOT_RECORDED
    assert _metric(TI_SIXTEEN, "goal_kicks_total") == 10.0
    assert _metric(TI_SEVENTEEN, "throw_ins_total") == 17.0
    assert _metric(TI_SEVENTEEN, "throw_ins_for", is_home=False) == 7.0
    assert _metric(GK_FOUR, "goal_kicks_total") is GapReason.ZERO_NOT_RECORDED
    assert _metric(GK_FOUR, "throw_ins_total") == 30.0
    assert _metric(GK_FIVE, "goal_kicks_total") == 5.0
    assert _metric(GK_FIVE, "goal_kicks_for") == 3.0


# --- the rule ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "pair", "full", "refused"),
    [
        ("throwIns", (10.0, 6.0), False, True),
        ("throwIns", (1.0, 1.0), False, True),
        ("throwIns", (10.0, 7.0), False, False),
        ("throwIns", (22.0, 20.0), False, False),
        ("throwIns", (10.0, 6.0), True, False),  # the full feed is untouched
        ("goalKicks", (3.0, 1.0), False, True),
        ("goalKicks", (1.0, 0.0), False, True),
        ("goalKicks", (3.0, 2.0), False, False),
        ("goalKicks", (3.0, 1.0), True, False),
        ("shotsOnGoal", (1.0, 0.0), False, False),  # measured, no floor
        ("totalShotsOnGoal", (2.0, 1.0), False, False),
    ],
)
def test_partial_feed_floors(
    key: str, pair: tuple[float, float], full: bool, refused: bool
) -> None:
    all_stats = {key: pair, "cornerKicks": (5.0, 4.0), "fouls": (12.0, 11.0)}
    if full:
        all_stats[FULL_FEED_MARKER] = (300.0, 250.0)
    assert bool(zero_pair_not_recorded(key, all_stats)) is refused


def test_their_zeros_stay_with_zero_means_untracked() -> None:
    # Clause c only: a throw-in / goal-kick 0-0 is not clause a or b here
    # (stat_is_untracked refuses it first in every caller, as NO_STATISTICS).
    for key in ("throwIns", "goalKicks"):
        stats = {key: (0.0, 0.0), "freeKicks": (0.0, 0.0)}
        assert zero_pair_not_recorded(key, stats) is None


def test_the_floors_are_the_measured_ones() -> None:
    assert PARTIAL_FEED_MIN_TOTAL["throwIns"] == 16.0
    assert PARTIAL_FEED_MIN_TOTAL["goalKicks"] == 4.0
    assert "shotsOnGoal" not in PARTIAL_FEED_MIN_TOTAL
    assert "totalShotsOnGoal" not in PARTIAL_FEED_MIN_TOTAL


def test_the_note_names_the_rule() -> None:
    tail = "in a partial feed (no passes): a total of"
    assert zero_pair_not_recorded("throwIns", {"throwIns": (10.0, 2.0)}) == (
        f"throwIns 10-2 {tail} 16 or less is not a count"
    )
    assert zero_pair_not_recorded("goalKicks", {"goalKicks": (1.0, 1.0)}) == (
        f"goalKicks 1-1 {tail} 4 or less is not a count"
    )


# --- SAMPLES, the history, the cache replay and SETTLE agree ----------------


@pytest.fixture
def cache(tmp_path: Path) -> SofaCache:
    db = str(tmp_path / "sofa.db")
    migrate(db)
    return SofaCache(SofaConfig(db_path=db))


def test_samples_record_the_gap_with_its_note(cache: SofaCache) -> None:
    conn = sqlite3.connect(cache.config.db_path)
    conn.execute(
        "INSERT INTO sofa_event_stats (sofascore_event_id, fetched_at,"
        " statistics_json, incidents_json, status_type)"
        " VALUES (?, '2026-11-08T05:00:15+00:00', ?, NULL, 'finished')",
        (BOTH, json.dumps(_case(BOTH)["statistics"])),
    )
    conn.commit()
    conn.close()
    out = process_historical_event(
        MagicMock(),
        cache,
        _listing(BOTH),
        1,
        "football",
        {"throw_ins_for", "goal_kicks_total", "corners_total"},
        MagicMock(),
    )
    assert out["collected"]["throw_ins_for"] is GapReason.ZERO_NOT_RECORDED
    assert out["collected"]["goal_kicks_total"] is GapReason.ZERO_NOT_RECORDED
    assert out["collected"]["corners_total"].value == 10.0
    notes = out["zero_notes"]
    assert notes["throw_ins_for"].startswith("throwIns 10-2 in a partial feed")
    assert notes["goal_kicks_total"].startswith("goalKicks 1-1 in a partial feed")


def test_the_rating_history_never_read_them() -> None:
    # No re-parse is needed: the rating reads neither key (BASE_METRICS).
    assert not any(
        m.startswith(("throw_ins", "goal_kicks")) for m in football_rating.BASE_METRICS
    )
    stats = _case(BOTH)["statistics"]
    result = football_rating.parse_event(_listing(BOTH), stats, None)
    assert result is not None
    assert result.values["corners_for"] == (3.0, 7.0)


def test_the_cache_replay_drops_the_same_pairs() -> None:
    values = match_values(
        _listing(BOTH), "football", json.dumps(_case(BOTH)["statistics"]), None
    )
    assert "throw_ins" not in values
    assert "goal_kicks" not in values
    assert values["corners"] == (3.0, 7.0)
    kept = match_values(
        _listing(TI_SEVENTEEN),
        "football",
        json.dumps(_case(TI_SEVENTEEN)["statistics"]),
        None,
    )
    assert kept["throw_ins"] == (10.0, 7.0)


def test_settle_skips_them_as_a_gap_the_refetch_re_asks() -> None:
    flat = extract_flat_statistics(_case(BOTH)["statistics"])
    for metric in ("throw_ins_total", "goal_kicks_for"):
        got = extract_metric(
            metric, "football", flat, None, _listing(BOTH), True, settling=True
        )
        assert got is GapReason.ZERO_NOT_RECORDED
        assert got.value in STAT_GAP_REASONS
