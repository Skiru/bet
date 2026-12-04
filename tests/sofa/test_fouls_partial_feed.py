"""A partial feed's placeholder fouls pair is no count (2026-12-04).

From the week of 2026-10-12 Sofascore's partial football feeds (no `passes`)
sent fouls 1-0 / 0-1 on 692 of the 2,146 partial payloads of 10-15..12-03
(a total of 1-5 on 59-67% of them in the weeks of 10-19..11-02) beside
ordinary corners and cards; read as counts, the 21 competitions of
trends_football.md 8.3 fell from ~25 fouls a match to 11.6. A negative
binomial on both teams' fouls rates in their other matches expects 0.8
genuine partial-feed totals of 1-5 in the 22,392 cached partial payloads
(953 are there); bounded by the full feed's own tail, ~6.5
(data/stat_2026-12-04/fouls_feed/, metrics.PARTIAL_FEED_MIN_TOTAL). The
payloads below are verbatim from the DB
(docs/sofa/evidence/fouls_partial_feed_2026-12-04.json).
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
EVIDENCE = REPO / "docs/sofa/evidence/fouls_partial_feed_2026-12-04.json"
PLACEHOLDER = 16413345  # fouls 1-0, corners 7-6
TOTAL_FIVE = 16413386  # fouls 4-1
KEPT = 16413347  # fouls 8-19


def _case(event_id: int) -> dict[str, Any]:
    doc = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    for entry in doc["events"]:
        if entry["sofascore_event_id"] == event_id:
            return dict(entry)
    raise KeyError(event_id)


def _listing(event_id: int) -> dict[str, Any]:
    return {
        "id": event_id,
        "startTimestamp": 1_761_300_000,
        "status": {"type": "finished", "code": 100},
        "homeTeam": {"id": 1, "name": "Home"},
        "awayTeam": {"id": 2, "name": "Away"},
        "homeScore": {"current": 1, "normaltime": 1},
        "awayScore": {"current": 0, "normaltime": 0},
        "tournament": {
            "id": 5,
            "uniqueTournament": {"id": 9387},
            "category": {"sport": {"slug": "football"}},
        },
    }


def _metric(event_id: int, metric: str, is_home: bool = True) -> float | GapReason:
    flat = extract_flat_statistics(_case(event_id)["statistics"])
    return extract_metric(metric, "football", flat, None, _listing(event_id), is_home)


# --- the payloads as stored ---------------------------------------------------


def test_the_placeholder_pair_is_no_count_on_either_reading() -> None:
    for metric in ("fouls_total", "fouls_for"):
        for is_home in (True, False):
            assert _metric(PLACEHOLDER, metric, is_home) is GapReason.ZERO_NOT_RECORDED


def test_the_same_payload_keeps_its_corners() -> None:
    assert _metric(PLACEHOLDER, "corners_total") == 13.0


def test_a_total_of_five_is_refused_and_a_real_count_stays() -> None:
    assert _metric(TOTAL_FIVE, "fouls_total") is GapReason.ZERO_NOT_RECORDED
    assert _metric(KEPT, "fouls_total") == 27.0
    assert _metric(KEPT, "fouls_for", is_home=False) == 19.0


def test_the_stored_payloads_are_partial_feeds() -> None:
    for event_id in (PLACEHOLDER, TOTAL_FIVE, KEPT):
        flat = extract_flat_statistics(_case(event_id)["statistics"])
        assert FULL_FEED_MARKER not in flat["ALL"]


# --- the rule ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("pair", "full", "refused"),
    [
        ((1.0, 0.0), False, True),
        ((0.0, 1.0), False, True),
        ((3.0, 2.0), False, True),
        ((4.0, 2.0), False, False),
        ((12.0, 11.0), False, False),
        ((0.0, 0.0), False, True),  # clause a, unchanged
        ((1.0, 0.0), True, False),  # the full feed is untouched
        ((3.0, 2.0), True, False),
    ],
)
def test_partial_feed_fouls_floor(
    pair: tuple[float, float], full: bool, refused: bool
) -> None:
    all_stats = {"fouls": pair, "cornerKicks": (5.0, 4.0)}
    if full:
        all_stats[FULL_FEED_MARKER] = (300.0, 250.0)
    assert bool(zero_pair_not_recorded("fouls", all_stats)) is refused


def test_the_floors_are_the_measured_ones() -> None:
    # throwIns / goalKicks: tests/sofa/test_partial_feed_rest.py.
    assert PARTIAL_FEED_MIN_TOTAL["cornerKicks"] == 1.0
    assert PARTIAL_FEED_MIN_TOTAL["fouls"] == 5.0
    # Corners keep their own floor: two corners are a count.
    assert zero_pair_not_recorded("cornerKicks", {"cornerKicks": (2.0, 0.0)}) is None


def test_the_note_names_the_rule() -> None:
    note = zero_pair_not_recorded("fouls", {"fouls": (1.0, 0.0)})
    assert note == (
        "fouls 1-0 in a partial feed (no passes): a total of 5 or less is not a count"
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
        " VALUES (?, '2026-10-25T05:00:15+00:00', ?, NULL, 'finished')",
        (PLACEHOLDER, json.dumps(_case(PLACEHOLDER)["statistics"])),
    )
    conn.commit()
    conn.close()
    out = process_historical_event(
        MagicMock(),
        cache,
        _listing(PLACEHOLDER),
        1,
        "football",
        {"fouls_for", "corners_total"},
        MagicMock(),
    )
    assert out["collected"]["fouls_for"] is GapReason.ZERO_NOT_RECORDED
    assert out["collected"]["corners_total"].value == 13.0
    assert out["zero_notes"]["fouls_for"].startswith("fouls 1-0 in a partial feed")


def test_the_rating_history_drops_it_and_is_reparsed() -> None:
    result = football_rating.parse_event(
        _listing(PLACEHOLDER), _case(PLACEHOLDER)["statistics"], None
    )
    assert result is not None
    assert "fouls_for" not in result.values
    assert result.values["corners_for"] == (7.0, 6.0)
    # A pickled history parsed before the rule must not be reused.
    assert football_rating.HISTORY_PARSER_VERSION >= "2026-12-04.1"


def test_the_cache_replay_drops_the_same_pair() -> None:
    values = match_values(
        _listing(PLACEHOLDER),
        "football",
        json.dumps(_case(PLACEHOLDER)["statistics"]),
        None,
    )
    assert "fouls" not in values
    assert values["corners"] == (7.0, 6.0)


def test_settle_skips_it_as_a_gap_the_refetch_re_asks() -> None:
    # run_settle grades through extract_metric with settling=True: the row
    # is skipped "fouls_total:ZERO_NOT_RECORDED", never a WIN or a LOSS.
    flat = extract_flat_statistics(_case(PLACEHOLDER)["statistics"])
    got = extract_metric(
        "fouls_total", "football", flat, None, _listing(PLACEHOLDER), True,
        settling=True,
    )
    assert got is GapReason.ZERO_NOT_RECORDED
    assert got.value in STAT_GAP_REASONS
