"""A totalTackle pair without wonTacklePercent is no count (2026-12-07).

Sofascore sends football tackles in two feeds, both carrying `passes`, so the
partial-feed floors (clause c) cannot see the thin one. Over the 85,640
cached payloads with totalTackle: 44,014 carry wonTacklePercent and total
31.1 a match (p1 14, no side at zero); 41,626 do not and total 5.6 (p99 17,
max 31, 26% with a side at zero). The thin feed has one low mode: at most
0.29% of it can be genuine counts, so it is refused whatever its size
(docs/sofa/evidence/statystyka_2026-12-07/tackles_feed.md,
metrics.OWN_FEED_MARKER). The payloads below are verbatim from the DB
(docs/sofa/evidence/tackles_feed_2026-12-07.json).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from bet.sofa import football_rating
from bet.sofa.contracts import GapReason
from bet.sofa.metrics import (
    FULL_FEED_MARKER,
    OWN_FEED_MARKER,
    PARTIAL_FEED_MIN_TOTAL,
    extract_flat_statistics,
    extract_metric,
    zero_pair_not_recorded,
)
from scripts.sofa.calibrate_from_cache import match_values
from scripts.sofa.run_settle import STAT_GAP_REASONS

REPO = Path(__file__).resolve().parents[2]
EVIDENCE = REPO / "docs/sofa/evidence/tackles_feed_2026-12-07.json"
THIN_HIGH = 12924890  # tackles 15-8 without wonTacklePercent (the thin feed's tail)
THIN_LOW = 13213644  # tackles 2-4 without wonTacklePercent
MARKED_LOW = 13278721  # tackles 10-4 with wonTacklePercent (kept)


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


def _metric(
    event_id: int, metric: str, is_home: bool = True, settling: bool = False
) -> float | GapReason:
    flat = extract_flat_statistics(_case(event_id)["statistics"])
    return extract_metric(
        metric, "football", flat, None, _listing(event_id), is_home, settling=settling
    )


# --- the payloads as stored ---------------------------------------------------


def test_both_feeds_carry_passes_so_clause_c_cannot_see_them() -> None:
    for event_id in (THIN_HIGH, THIN_LOW, MARKED_LOW):
        flat = extract_flat_statistics(_case(event_id)["statistics"])
        assert FULL_FEED_MARKER in flat["ALL"]
        assert "totalTackle" in flat["ALL"]
    marker = OWN_FEED_MARKER["totalTackle"]
    assert marker == "wonTacklePercent"
    assert marker not in extract_flat_statistics(_case(THIN_HIGH)["statistics"])["ALL"]
    assert marker in extract_flat_statistics(_case(MARKED_LOW)["statistics"])["ALL"]


def test_the_thin_feed_is_no_count_at_any_size() -> None:
    for event_id in (THIN_HIGH, THIN_LOW):
        for metric in ("tackles_total", "tackles_for"):
            for is_home in (True, False):
                got = _metric(event_id, metric, is_home)
                assert got is GapReason.ZERO_NOT_RECORDED


def test_the_marker_feed_is_untouched_even_when_low() -> None:
    assert _metric(MARKED_LOW, "tackles_total") == 14.0
    assert _metric(MARKED_LOW, "tackles_for") == 10.0
    assert _metric(MARKED_LOW, "tackles_for", is_home=False) == 4.0


def test_the_thin_payload_keeps_its_other_counts() -> None:
    flat = extract_flat_statistics(_case(THIN_HIGH)["statistics"])
    corners = flat["ALL"]["cornerKicks"]
    assert _metric(THIN_HIGH, "corners_total") == corners[0] + corners[1]


# --- the rule ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("pair", "marked", "refused"),
    [
        ((15.0, 8.0), False, True),
        ((20.0, 11.0), False, True),  # the thin feed's maximum
        ((3.0, 2.0), False, True),
        ((15.0, 16.0), True, False),
        ((4.0, 3.0), True, False),  # a low marked total is not this rule's
    ],
)
def test_own_feed_marker(
    pair: tuple[float, float], marked: bool, refused: bool
) -> None:
    all_stats = {
        "totalTackle": pair,
        FULL_FEED_MARKER: (300.0, 250.0),
        "cornerKicks": (5.0, 4.0),
    }
    if marked:
        all_stats["wonTacklePercent"] = (55.0, 48.0)
    assert bool(zero_pair_not_recorded("totalTackle", all_stats)) is refused


def test_tackles_have_no_partial_feed_floor() -> None:
    # Clause c reads `passes`, which both tackles feeds carry: a floor there
    # would never fire. The rule is the key's own marker.
    assert "totalTackle" not in PARTIAL_FEED_MIN_TOTAL


def test_the_note_names_the_rule() -> None:
    stats = {"totalTackle": (15.0, 8.0), FULL_FEED_MARKER: (300.0, 250.0)}
    assert zero_pair_not_recorded("totalTackle", stats) == (
        "totalTackle 15-8 without wonTacklePercent: the thin totalTackle feed"
        " is not a count"
    )


# --- the history, the cache replay and SETTLE agree --------------------------


def test_the_rating_history_never_read_tackles() -> None:
    # No HISTORY_PARSER_VERSION bump: the rating reads no tackles metric.
    assert not any("tackle" in m for m in football_rating.BASE_METRICS)


def test_the_cache_replay_drops_the_thin_pair() -> None:
    thin = match_values(
        _listing(THIN_HIGH),
        "football",
        json.dumps(_case(THIN_HIGH)["statistics"]),
        None,
    )
    assert "tackles" not in thin
    kept = match_values(
        _listing(MARKED_LOW),
        "football",
        json.dumps(_case(MARKED_LOW)["statistics"]),
        None,
    )
    assert kept["tackles"] == (10.0, 4.0)


def test_settle_skips_them_as_a_gap() -> None:
    got = _metric(THIN_HIGH, "tackles_total", settling=True)
    assert got is GapReason.ZERO_NOT_RECORDED
    assert got.value in STAT_GAP_REASONS
