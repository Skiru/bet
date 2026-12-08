"""SPORT_IDENTITY asks a pass's BRIDGE_ABORTED events once more after a wait.

2026-12-08 18:02Z: one 403 among 200s aborted the pass and left seven open
events BRIDGE_ABORTED until the loop's next pass (Pinhalense - Flamengo was
then identified by hand). run_sport_identity.run now waits
ABORT_RETRY_WAIT_S and asks the aborted events once more; a second refusal
stands, an event identified in the first pass is not asked again and is not
marked pinned (pinned = carried from an earlier run).
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from bet.sofa import sport_identity as si
from bet.sofa.errors import ProviderError
from scripts.sofa import run_sport_identity as rsi
from tests.sofa.test_sport_identity import AT, TEAMS, _listed, _snapshot

DAY = "2026-10-06"


class FlakyClient:
    """Refuses `refuse_first` once (the first time it is asked), then answers."""

    def __init__(self, listings: dict[int, list[dict[str, Any]]],
                 refuse_first: set[int], refuse_always: set[int] | None = None) -> None:
        self.listings = listings
        self.pending = set(refuse_first)
        self.always = refuse_always or set()
        self.calls: list[int] = []

    def entity_events(self, entity_id: int, kind: Any, page: int) -> Any | None:
        self.calls.append(entity_id)
        if entity_id in self.always:
            raise ProviderError("HTTP 403")
        if entity_id in self.pending:
            self.pending.discard(entity_id)
            raise ProviderError("HTTP 403")
        return {"events": self.listings.get(entity_id, [])}


def _day(tmp_path: Path) -> None:
    day = tmp_path / "shadow" / "hockey" / DAY
    day.mkdir(parents=True)
    rows = [_snapshot("1", "Sparta Praha", "Kometa Brno", "2026-10-06T18:00:00Z"),
            _snapshot("2", "Ocelari Trinec", "Dynamo Pardubice",
                      "2026-10-06T20:00:00Z")]
    (day / "snapshots.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")


def _run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, client: FlakyClient
         ) -> tuple[dict[str, Any], int, list[float]]:
    monkeypatch.setattr(si.TeamResolver, "team_id",
                        lambda self, sport, name: TEAMS.get(name))
    monkeypatch.setattr(rsi, "now", lambda: AT)
    slept: list[float] = []
    doc, code = rsi.run(DAY, ["hockey"], str(tmp_path), client, None,
                        sqlite3.connect(":memory:"), sleep=slept.append)
    return doc, code, slept


LISTINGS = {10: [_listed(9001, (10, "Sparta Praha"), (20, "Kometa Brno"))],
            30: [_listed(9002, (30, "Ocelari Trinec"), (40, "Dynamo Pardubice"),
                         start=AT.replace(hour=20))]}


def test_an_aborted_pass_is_asked_once_more_after_a_wait(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _day(tmp_path)
    client = FlakyClient(LISTINGS, refuse_first={30})
    doc, code, slept = _run(tmp_path, monkeypatch, client)
    assert slept == [rsi.ABORT_RETRY_WAIT_S]
    by_sb = {r["superbet_event_id"]: r for r in doc["fixtures"]}
    assert by_sb["1"]["status"] == by_sb["2"]["status"] == si.IDENTIFIED
    assert client.calls == [10, 30, 30]  # event 1 not asked again
    assert "pinned" not in by_sb["1"]
    assert doc["aborted"] is None and doc["aborted_then_retried"] == "HTTP 403"
    assert code == 0


def test_a_second_refusal_stands(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _day(tmp_path)
    client = FlakyClient(LISTINGS, refuse_first=set(), refuse_always={30})
    doc, code, slept = _run(tmp_path, monkeypatch, client)
    assert slept == [rsi.ABORT_RETRY_WAIT_S]
    by_sb = {r["superbet_event_id"]: r for r in doc["fixtures"]}
    assert by_sb["2"]["reason"] == "BRIDGE_ABORTED" and doc["aborted"] == "HTTP 403"
    assert code == 1


def test_no_abort_no_wait(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _day(tmp_path)
    _, code, slept = _run(tmp_path, monkeypatch, FlakyClient(LISTINGS, set()))
    assert slept == [] and code == 0
