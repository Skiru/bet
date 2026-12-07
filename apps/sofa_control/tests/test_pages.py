from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from sofa_control import status
from sofa_control.pipeline import SyncResult

from .conftest import fixture_text


def test_root_redirects_to_today(client: TestClient) -> None:
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"].startswith("/day/")


def test_bad_date_404(client: TestClient) -> None:
    assert client.get("/day/2026-13-01").status_code == 404
    assert client.get("/day/../etc").status_code == 404


def test_day_page_has_status_loader(client: TestClient) -> None:
    r = client.get("/day/2026-12-06")
    assert r.status_code == 200
    assert 'hx-get="/day/2026-12-06/status"' in r.text
    assert "/day/2026-12-05" in r.text and "/day/2026-12-07" in r.text


def test_status_fragment_renders_real_checks(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(settings: object, argv: list[str], timeout: float = 0) -> SyncResult:
        calls.append(argv)
        return SyncResult(argv, 1, fixture_text("day_status_1206.txt"), "")

    monkeypatch.setattr(status, "run_sync", fake_run)
    status._cache.clear()
    r = client.get("/day/2026-12-06/status?fresh=1")
    assert r.status_code == 200
    assert "UWAGA" in r.text and "clv" in r.text and "NIESPRAWDZONE" in r.text
    assert calls[0][1:] == ["scripts/sofa/day_status.py", "--date", "2026-12-06"]
