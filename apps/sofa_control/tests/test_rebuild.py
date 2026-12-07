from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from sofa_control import db, jobs, rebuild_rules
from sofa_control.app import create_app
from sofa_control.config import Settings, panel_token

from .conftest import HOST, ORIGIN, fixture_text
from .stubs import install_stub, wait_done

D = "2026-12-06"
# The real 12-06 plan head + a DRY_RUN summary shaped as rebuild_day.py:192-198 prints it (test data).
DRY_OUT = fixture_text("rebuild_dry_1206_head.log") + "\nSOFA_SUMMARY: " + json.dumps(
    {"stage": "REBUILD", "date": D, "run_id": "rebuild-test", "verdict": "DRY_RUN", "plan": []}
)


def _client(settings: Settings) -> tuple[TestClient, dict[str, str]]:
    c = TestClient(create_app(settings, scan_interval=0), base_url=f"http://{HOST}")
    token = panel_token(settings)
    c.cookies.set("sofa_token", token)
    return c, {"Origin": ORIGIN, "X-Sofa-Token": token, "HX-Request": "true"}


def _day(settings: Settings) -> None:
    day = settings.day_dir(D)
    day.mkdir(parents=True, exist_ok=True)
    for n in ("02_fixtures.json", "05_sheet.json"):
        (day / n).write_text("{}", encoding="utf-8")


def test_prechecks(settings: Settings) -> None:
    install_stub(settings, "rebuild_day.py", DRY_OUT)
    with pytest.raises(jobs.JobRefused, match="05_sheet.json, 02_fixtures.json"):
        jobs.start(settings, "rebuild_dry", {"date": D})
    with pytest.raises(jobs.JobRefused, match="nigdy"):
        jobs.start(settings, "rebuild_dry", {"date": "2026-10-08"})


def test_dry_run_then_execute(settings: Settings) -> None:
    _day(settings)
    install_stub(settings, "rebuild_day.py", DRY_OUT)
    c, h = _client(settings)
    assert c.post("/actions/rebuild", data={"date": D, "confirm": "1"}, headers=h).status_code == 409
    r = c.post(f"/day/{D}/rebuild/execute", data={"dry_job": "", "confirm": "1"}, headers=h)
    assert r.status_code == 409 and "świeży plan" in r.text
    r = c.post("/actions/rebuild_dry", data={"date": D}, headers=h)
    dry_id = r.headers["HX-Redirect"].rsplit("/", 1)[1]
    assert wait_done(settings, dry_id)["exit_code"] == 0
    page = c.get(f"/day/{D}/rebuild").text
    assert "plan świeży" in page and "LATE_RESOLVE" in page and "OFFER fresh" in page
    # execute is off by default
    r = c.post(f"/day/{D}/rebuild/execute", data={"dry_job": dry_id, "confirm": "1"}, headers=h)
    assert r.status_code == 409 and "wyłączone" in r.text
    # with execute on: the rebuild writes runs/sofa/D/rebuild_bg.log
    on = replace(settings, execute_enabled=True)
    install_stub(on, "rebuild_day.py", fixture_text("rebuild_bg_1206.log"))
    c2, h2 = _client(on)
    assert c2.post(f"/day/{D}/rebuild/execute", data={"dry_job": dry_id}, headers=h2).status_code == 409  # no confirm
    r = c2.post(f"/day/{D}/rebuild/execute", data={"dry_job": dry_id, "confirm": "1"}, headers=h2)
    assert r.status_code == 204
    job = wait_done(on, r.headers["HX-Redirect"].rsplit("/", 1)[1])
    assert job["log_path"] == f"runs/sofa/{D}/rebuild_bg.log" and job["resources"] == [f"DZIEŃ({D})", "MOSTEK+DB"]
    state = c2.get(f"/day/{D}/rebuild/state").text
    assert "rebuild-c8b0c8e1" in state and "10/10" in state


def test_stale_dry_run_refused(settings: Settings) -> None:
    _day(settings)
    install_stub(settings, "rebuild_day.py", DRY_OUT)
    dry_id = jobs.start(settings, "rebuild_dry", {"date": D}).job_id
    wait_done(settings, dry_id)
    old = (datetime.now(UTC) - timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with db.connect(settings) as conn:
        conn.execute("UPDATE jobs SET ended_utc=? WHERE id=?", (old, dry_id))
    on = replace(settings, execute_enabled=True)
    c, h = _client(on)
    r = c.post(f"/day/{D}/rebuild/execute", data={"dry_job": dry_id, "confirm": "1"}, headers=h)
    assert r.status_code == 409


def test_dry_run_ok_rule() -> None:
    now = datetime(2026, 12, 6, 10, 0, tzinfo=UTC)
    job = {"status": "DONE", "exit_code": 0, "ended_utc": "2026-12-06T09:45:00Z"}
    assert rebuild_rules.dry_run_ok(job, {"verdict": "DRY_RUN"}, now)
    assert not rebuild_rules.dry_run_ok(job, {"verdict": "FAILED"}, now)
    assert not rebuild_rules.dry_run_ok({**job, "ended_utc": "2026-12-06T09:00:00Z"}, {"verdict": "DRY_RUN"}, now)
    assert not rebuild_rules.dry_run_ok({**job, "exit_code": 2}, {"verdict": "DRY_RUN"}, now)


def test_rebuild_after_merge_rule() -> None:
    both = "vetoes.json unchanged - not rewritten\nreads.json unchanged - not rewritten\n"
    assert rebuild_rules.rebuild_after_merge(both, "", False)[0] is False
    assert rebuild_rules.rebuild_after_merge("vetoes.json unchanged - not rewritten\nreads.json: 3 reads", "", False)[0]
    assert rebuild_rules.rebuild_after_merge(both, "noga X: kurs zmieniony 1.40 -> 1.33", False)[0]
    assert rebuild_rules.rebuild_after_merge(both, "", True)[0]
