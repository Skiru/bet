"""K11: history from the real ledger rows of 12-04..12-06 (probe output saved as a fixture)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sofa_control import history
from sofa_control.app import create_app
from sofa_control.config import Settings

from .conftest import HOST, fixture_text

DATA = json.loads(fixture_text("history_1204_1206.json"))


def test_page_shows_each_sport_and_group_apart(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger = settings.runs_dir / "ledger" / "results.jsonl"
    ledger.parent.mkdir(parents=True)
    ledger.write_text("{}\n", encoding="utf-8")
    calls: list[list[str]] = []

    def probe(s: Settings, name: str, args: list[str], timeout: float = 0) -> Any:
        calls.append([name, *args])
        return DATA

    monkeypatch.setattr(history, "run_probe", probe)
    c = TestClient(create_app(settings, scan_interval=0), base_url=f"http://{HOST}")
    html = c.get("/history", params={"start": "2026-12-04", "end": "2026-12-06"}).text
    assert calls == [["history", "--from", "2026-12-04", "--to", "2026-12-06"]]
    assert "12-04 mieszany" in html and "od 12-05" in html
    # the real 12-06 tennis cell: +1.37 u., ROI +0.7%, 176 won of 212 settled, 235 positions
    assert "+1.37 j." in html and "+0.7%" in html and "176/212 z 235" in html
    # the day total of units is never shown (sports side by side, never pooled)
    assert "-389.89" not in html
    c.get("/history", params={"start": "2026-12-04", "end": "2026-12-06"})
    assert len(calls) == 1  # cached by the ledger's mtime


def test_no_ledger(settings: Settings) -> None:
    c = TestClient(create_app(settings, scan_interval=0), base_url=f"http://{HOST}")
    assert "brak runs/sofa/ledger/results.jsonl" in c.get("/history").text
