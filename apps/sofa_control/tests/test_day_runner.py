"""K9 / K10: the day runner's planner on a replayed real day (12-06 logs) and on stubs.
Logs are the real 12-06 files from tests/fixtures; a FAILED stage, exit codes and the
stub outputs marked "test data" are made up for the rule they test."""

from __future__ import annotations

import json
import os
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from sofa_control import day_runner as dr
from sofa_control import db, flows, jobs
from sofa_control.app import create_app
from sofa_control.config import Settings, panel_token

from .conftest import HOST, ORIGIN, fixture_text
from .stubs import install_stub, wait_done

D = "2026-12-06"
PREV = "2026-12-05"
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)


def _offline(settings: Settings) -> Settings:
    # nothing listens on port 9: the bridge tile reads DOWN, never the real /health
    return replace(settings, bridge_health_url="http://127.0.0.1:9/health")


def _touch(p: Path, text: str, at: float) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    os.utime(p, (at, at))


def _ts(hhmm: str, date: str = D) -> float:
    return datetime.fromisoformat(f"{date}T{hhmm}:00+00:00").timestamp()


def _day(settings: Settings, upto: str) -> None:
    """The real 12-06 morning, step by step (times from the 12-06 artifacts' mtimes, UTC)."""
    runs = settings.runs_dir
    steps = ["settle", "board", "paper", "bridge", "resolve", "fits", "rebuild"]
    for step in steps[: steps.index(upto) + 1]:
        if step == "settle":
            _touch(runs / PREV / "07_settled.json", "{}", _ts("06:10"))
            _touch(runs / PREV / "13_results.json", "{}", _ts("06:32"))
        elif step == "board":
            _touch(runs / D / "pipeline_board.log", fixture_text("pipeline_board_1206.log"), _ts("08:03"))
        elif step == "paper":
            _touch(runs / "paper" / "bb_handicap" / f"{PREV}.json", "{}", _ts("06:44"))
        elif step == "bridge":
            _touch(runs / D / "line_evidence_bridge.log", fixture_text("line_evidence_bridge_1206.log"), _ts("08:30"))
        elif step == "resolve":
            _touch(runs / D / "pipeline_resolve.log", fixture_text("pipeline_resolve_1206.log"), _ts("09:06"))
            _touch(runs / D / "04_offer.json", "{}", _ts("09:15"))
        elif step == "fits":
            _touch(runs / D / "refresh_line_evidence.log", fixture_text("refresh_line_evidence_1206_tail.log"),
                   _ts("09:13"))
        elif step == "rebuild":
            _touch(runs / D / "rebuild_bg.log", fixture_text("rebuild_bg_1206.log"), _ts("09:42"))
            _touch(runs / D / "12_printed.json", "{}", _ts("09:41"))


def _views(settings: Settings, run: dr.Run) -> dict[str, dr.View]:
    o = dr.observe(settings, D, NOW)
    dr.attach_texts(settings, o)
    return {v.id: v for v in dr.evaluate(o, run)}


def test_empty_day_starts_with_the_bridge(settings: Settings) -> None:
    s = _offline(settings)
    v = _views(s, dr.Run(D, "execute"))
    assert v["BRIDGE"].state == "READY" and v["BRIDGE"].actions[0].command_id == "ensure_bridge"
    assert all(v[k].state == "WAITING" for k in ("SETTLE", "BOARD", "RESOLVE", "REBUILD", "VERIFY"))


def test_replay_order_of_the_real_morning(settings: Settings) -> None:
    s = _offline(settings)
    run = dr.Run(D, "shadow")
    run.jobs["BRIDGE"] = _fake_job(s, "ensure_bridge", 0)
    v = _views(s, run)
    assert v["BRIDGE"].state == "DONE"
    assert v["SETTLE"].state == "READY" and v["BOARD"].state == "READY"  # BOARD beside the settler
    assert v["PAPER"].state == "WAITING" and v["RESOLVE"].state == "WAITING"

    _day(s, "board")
    v = _views(s, run)
    assert v["SETTLE"].state == "DONE" and "07_settled.json 06:10Z" in v["SETTLE"].reason
    assert v["BOARD"].state == "DONE" and "3da19bfc7fea" in v["BOARD"].reason
    assert v["PAPER"].state == "READY" and v["RESOLVE"].state == "WAITING"

    _day(s, "paper")
    v = _views(s, run)
    assert v["BRIDGE_PART"].state == "READY"
    assert "BRIDGE_PART_DONE" in v["RESOLVE"].reason  # still waits for the bridge part

    _day(s, "bridge")
    v = _views(s, run)
    assert v["RESOLVE"].state == "READY"
    assert v["RESOLVE"].actions[0].params == {"date": D, "stage": "RESOLVE", "run_id": "3da19bfc7fea"}
    assert v["FITS"].state == "WAITING"  # beside RESOLVE, not before it

    _day(s, "resolve")
    v = _views(s, run)
    assert v["RESOLVE"].state == "DONE" and v["FITS"].state == "READY" and v["COVERAGE"].state == "READY"
    assert v["SP_SHADOW"].state == "WAITING"  # the sports wait for the fits' EXIT

    _day(s, "fits")
    v = _views(s, run)
    assert v["SP_SHADOW"].state == "READY" and v["SP_CS2"].state == "WAITING"
    assert v["REBUILD"].state == "WAITING"


def test_failed_stage_one_retry_then_stop(settings: Settings) -> None:
    s = _offline(settings)
    _day(s, "fits")
    log = s.runs_dir / D / "pipeline_resolve.log"
    text = log.read_text(encoding="utf-8").replace("SAMPLES: OK (exit 0)", "SAMPLES: FAILED (exit 2)")  # test data
    _touch(log, text, _ts("09:06"))
    run = dr.Run(D, "execute")
    run.jobs["BRIDGE"] = _fake_job(s, "ensure_bridge", 0)
    v = _views(s, run)["RESOLVE"]
    assert v.state == "READY" and v.actions[0].params["stage"] == "SAMPLES"
    assert dr.counts_retry(v, v.actions[0])
    run.retries["RESOLVE"] = 1
    assert _views(s, run)["RESOLVE"].state == "STOP"


def test_bridge_exit_codes(settings: Settings) -> None:
    s = _offline(settings)
    for code, text, state in (
        (2, "STOP  Chrome is running without the bridge's anti-throttling flags.", "STOP"),
        (1, "FAIL  no browser tab has ever polled the bridge", "STOP"),
        (1, "WARN  burst probes FAILED", "DONE"),
    ):
        run = dr.Run(D, "execute")
        run.jobs["BRIDGE"] = _fake_job(s, "ensure_bridge", code, text)
        v = _views(s, run)["BRIDGE"]
        assert v.state == state, (code, text)


def test_running_job_is_never_started_twice(settings: Settings) -> None:
    s = _offline(settings)
    run = dr.Run(D, "execute")
    run.jobs["BRIDGE"] = _fake_job(s, "ensure_bridge", 0)
    run.jobs["SETTLE"] = _fake_job(s, "settle_flow", None)  # still RUNNING
    v = _views(s, run)
    assert v["SETTLE"].state == "RUNNING" and v["BOARD"].state == "READY"


def test_late_start_guard() -> None:
    assert dr.late_start(D, datetime(2026, 12, 6, 9, 1, tzinfo=UTC))
    assert not dr.late_start(D, datetime(2026, 12, 6, 8, 59, tzinfo=UTC))
    assert not dr.late_start(D, datetime(2026, 12, 7, 9, 1, tzinfo=UTC))  # another day: not "today's late start"


def test_shadow_tick_records_and_renders(settings: Settings) -> None:
    s = _offline(settings)
    _day(s, "bridge")
    runner = dr.DayRunner(s, D, "shadow", out=lambda line: None, poll_s=0)
    runner.tick()
    runner.tick()  # no change: no new decisions
    row = dr.latest(s, D)
    assert row is not None and row["mode"] == "shadow"
    steps = [d["step"] for d in row["decisions"]]
    assert steps.count("RESOLVE") == 1 and any(d["decision"] == "uruchomiłbym" for d in row["decisions"])
    assert jobs.list_jobs(s) == []  # shadow starts nothing
    t = {x["id"]: x for x in dr.timeline(row)}
    assert t["RESOLVE"]["ready"] and not t["RESOLVE"]["running"]

    c = TestClient(create_app(s, scan_interval=0), base_url=f"http://{HOST}")
    html = c.get(f"/day/{D}/runner").text
    assert "Oś czasu" in html and "RESOLVE..COUPON" in html and "Start dnia" in html


def test_execute_start_is_gated_and_stop_file(settings: Settings) -> None:
    s = _offline(settings)
    c = TestClient(create_app(s, scan_interval=0), base_url=f"http://{HOST}")
    token = panel_token(s)
    c.cookies.set("sofa_token", token)
    h = {"Origin": ORIGIN, "X-Sofa-Token": token, "HX-Request": "true"}
    r = c.post(f"/day/{D}/runner/start", data={"mode": "execute", "confirm": "1"}, headers=h)
    assert r.status_code == 409 and "wyłączone" in r.text
    assert c.post(f"/day/{D}/runner/retry/RESOLVE", data={"confirm": "1"}, headers=h).status_code == 409
    assert c.post(f"/day/{D}/runner/stop", headers=h).status_code == 200
    assert dr.stop_path(s, D).exists()
    assert c.post("/actions/settle_main", data={"date": D}, headers=h).status_code == 404  # internal


def test_execute_tick_starts_bridge_then_settle_and_board(settings: Settings) -> None:
    s = replace(_offline(settings), execute_enabled=True)
    install_stub(s, "ensure_bridge.py", "OK    bridge already up and polling - nothing started")  # test data
    install_stub(s, "run_pipeline.py", fixture_text("pipeline_board_1206.log"), sleep=0.5)
    s.state_dir.mkdir(parents=True, exist_ok=True)
    Path(s.state_dir / "settings.flow.json").write_text("{}", encoding="utf-8")
    runner = dr.DayRunner(s, D, "execute", out=lambda line: None, poll_s=0)
    runner.tick()
    assert list(runner.run.jobs) == ["BRIDGE"]
    wait_done(s, runner.run.jobs["BRIDGE"])
    runner.tick()
    assert {"SETTLE", "BOARD"} <= set(runner.run.jobs)
    board = wait_done(s, runner.run.jobs["BOARD"])
    assert board["log_path"] == f"runs/sofa/{D}/pipeline_board.log"
    before = dict(runner.run.jobs)
    runner.tick()
    assert runner.run.jobs == before  # nothing started twice while the settle flow runs
    _stop_settle(s, runner.run.jobs["SETTLE"])


def test_settle_flow_rules(settings: Settings) -> None:
    s = replace(_offline(settings), execute_enabled=True)
    for name in ("run_pipeline.py", "audit_settle_identity.py", "audit_shadow.py", "audit_cs2.py",
                 "audit_ledger.py", "audit_clv.py", "audit_settlement.py", "audit_day_deep.py", "audit_niches.py"):
        install_stub(s, name, "ok (test data)")
    install_stub(s, "resettle_sweep.py", "PLAN 2026-11-22: 3 printed leg(s) still gradable\n"
                 "regrade 2026-11-25:goals_total 2 rows (test data)")
    install_stub(s, "record_results.py", "MISMATCH: 1 position(s) - two graders disagree (test data)", code=1)
    out: list[str] = []
    flow = flows.Flow(s, out=out.append, poll_s=0.05)
    try:
        flow.settle(D)
        raise AssertionError("MISMATCH must stop the settle")
    except flows.FlowStop as exc:
        assert "MISMATCH" in str(exc)
    rec = [j for j in jobs.list_jobs(s) if j["command_id"] == "settle_record"][0]
    assert rec["argv"][rec["argv"].index("--from") + 1] == "2026-11-25"  # regrade older than D-8
    assert (s.state_dir / "settle" / PREV / "settle.txt").exists()
    assert any("CS2_SETTLE" in line for line in out) and any("SHADOW_SETTLE" in line for line in out)


def test_older_regrade() -> None:
    text = ("PLAN 2026-11-20: 2 printed leg(s)\nREGRADED 2026-11-27 event=1 ...\n"
            'SOFA_SUMMARY: {"from": "2026-11-01"}')
    assert flows.older_regrade(text, "2026-11-28") == "2026-11-27"
    assert flows.older_regrade("PLAN 2026-11-20: x", "2026-11-28") is None


# ------------------------------------------------------------------ helpers
def _fake_job(settings: Settings, command_id: str, code: int | None, text: str = "") -> str:
    """A finished (or running, code None) panel job row with a log - test data."""
    jid = f"fake-{command_id}-{code}-{time.time_ns()}"
    log = settings.state_dir / "jobs" / jid / f"{command_id}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(text, encoding="utf-8")
    with db.connect(settings) as conn:
        conn.execute(
            "INSERT INTO jobs (id, command_id, title, effect, date, argv, cwd, log_path, started_utc, ended_utc,"
            " exit_code, status, resources, origin) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (jid, command_id, command_id, "WRITE", D, json.dumps([command_id]), "", str(log),
             "2026-12-06T06:00:00Z", None if code is None else "2026-12-06T06:01:00Z", code,
             "RUNNING" if code is None else "DONE", "[]", "panel"),
        )
    return jid


def _stop_settle(settings: Settings, job_id: str) -> None:
    job = jobs.get_job(settings, job_id)
    if job and job.get("child_pgid"):
        import signal

        try:
            os.killpg(int(job["child_pgid"]), signal.SIGTERM)  # test cleanup of our own stub flow
        except ProcessLookupError:
            pass
