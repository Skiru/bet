"""RESOLVE re-asks a cached /event payload the found event contradicts.

2026-12-08: Millwall - Sheffield United (Sofascore 16391301) sat in the cache
as finished 1-2 on 11-13 (fetched 11-14); the listing and Sofascore said
12-08 19:45Z, not started. A finished payload is kept for good, so
parse_fixture took the 11-13 clock and status (kickoff gap 600.75 h) and the
whole match went NO_PRICE. The fresh event wins: a cached start more than 15
minutes off, or a cached "finished" beside a found "notstarted", is re-asked.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from bet.sofa.resolve import cached_detail_is_stale, parse_fixture

TODAY = int(datetime(2026, 12, 8, 19, 45, tzinfo=UTC).timestamp())
OLD = int(datetime(2026, 11, 13, 19, 0, tzinfo=UTC).timestamp())


def _event(ts: int, status: str) -> dict[str, Any]:
    return {"id": 16391301, "startTimestamp": ts, "status": {"type": status},
            "homeTeam": {"name": "Millwall", "id": 1},
            "awayTeam": {"name": "Sheffield United", "id": 2},
            "tournament": {"name": "Championship", "uniqueTournament": {"id": 18},
                           "category": {"name": "England"}},
            "season": {"id": 1}, "roundInfo": {"round": 20}}


class _Cache:
    def __init__(self, detail: dict[str, Any]) -> None:
        self.detail: dict[str, Any] | None = detail
        self.saved: list[str | None] = []

    def get_event_detail(self, eid: int) -> dict[str, Any] | None:
        return self.detail

    def save_event_detail(self, eid: int, detail: dict[str, Any],
                          status: str | None) -> dict[str, Any]:
        self.detail = detail
        self.saved.append(status)
        return detail


class _Client:
    def __init__(self, detail: dict[str, Any]) -> None:
        self.detail = detail
        self.asked = 0

    def event(self, eid: int) -> dict[str, Any]:
        self.asked += 1
        return self.detail


def test_the_millwall_case_is_re_asked_and_takes_todays_clock() -> None:
    cache = _Cache({"event": _event(OLD, "finished")})
    client = _Client({"event": _event(TODAY, "notstarted")})
    fx = parse_fixture(_event(TODAY, "notstarted"), "football", ["14919649"],
                       client,  # type: ignore[arg-type]
                       superbet_kickoff_utc=datetime.fromtimestamp(TODAY, UTC),
                       cache=cache)  # type: ignore[arg-type]
    assert client.asked == 1 and cache.saved == ["notstarted"]
    assert fx.kickoff_utc == datetime.fromtimestamp(TODAY, UTC)
    assert fx.kickoff_disagreement_h == 0.0
    assert fx.sofascore_status == "notstarted"


def test_an_agreeing_cached_payload_is_kept() -> None:
    cache = _Cache({"event": _event(TODAY, "notstarted")})
    client = _Client({"event": _event(TODAY, "notstarted")})
    parse_fixture(_event(TODAY + 600, "notstarted"), "football", ["1"],
                  client, cache=cache)  # type: ignore[arg-type]
    assert client.asked == 0


def test_staleness_rules() -> None:
    assert cached_detail_is_stale({"event": _event(OLD, "finished")},
                                  _event(TODAY, "notstarted"))
    # same clock, cached finished, found not started: stale
    assert cached_detail_is_stale({"event": _event(TODAY, "finished")},
                                  _event(TODAY, "notstarted"))
    # a played match found finished on its own clock: kept
    assert not cached_detail_is_stale({"event": _event(OLD, "finished")},
                                      _event(OLD, "finished"))
    # within 15 minutes: kept; a payload without an event: kept
    assert not cached_detail_is_stale({"event": _event(TODAY, "notstarted")},
                                      _event(TODAY + 900, "notstarted"))
    assert cached_detail_is_stale({"event": _event(TODAY, "notstarted")},
                                  _event(TODAY + 901, "notstarted"))
    assert not cached_detail_is_stale({}, _event(TODAY, "notstarted"))
