from __future__ import annotations

import json
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sofa_control import commands, db, jobs, locks
from sofa_control.app import create_app
from sofa_control.config import Settings, panel_token

from .conftest import HOST, ORIGIN, fixture_text
from .stubs import install_stub, wait_child, wait_done

D = "2026-12-06"


def test_read_job_runs_and_logs(settings: Settings) -> None:
    install_stub(settings, "day_status.py", fixture_text("day_status_1206.txt"), code=1)
    started = jobs.start(settings, "day_status", {"date": D})
    job = wait_done(settings, started.job_id)
    assert job["status"] == "DONE" and job["exit_code"] == 1
    log = settings.repo_root / job["log_path"]
    assert "verdict: WARN" in log.read_text(encoding="utf-8")
    assert job["argv"][1:] == ["scripts/sofa/day_status.py", "--date", D]


def test_markers_get_timestamps(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    install_stub(settings, "audit_ledger.py", fixture_text("pipeline_resolve_1206.log"), code=0)
    job = wait_done(settings, jobs.start(settings, "audit_ledger", {"date": D}).job_id)
    log = settings.repo_root / job["log_path"]
    ts = [json.loads(x) for x in log.with_name(log.name + ".ts.jsonl").read_text(encoding="utf-8").splitlines()]
    assert ts[0]["line"] == "--- RESOLVE ---" and ts[0]["at"].endswith("Z")
    assert any(t["line"].startswith("SOFA_SUMMARY: ") for t in ts)


@pytest.fixture
def write_cmd(monkeypatch: pytest.MonkeyPatch) -> commands.Command:
    # a test-only WRITE command holding DZIEŃ(D) (test data; never in the real registry)
    cmd = commands.Command(
        id="test_writer",
        title="Atrapa piszącego",
        effect=commands.WRITE,
        description="test",
        argv=lambda s, p, jd: commands.py(s, "rebuild_day.py", "--date", p["date"]),
        resources=lambda p: {commands.day_res(p["date"]), commands.BRIDGE_DB},
    )
    monkeypatch.setitem(commands.REGISTRY, cmd.id, cmd)
    return cmd


def test_write_refused_when_execute_off(settings: Settings, write_cmd: commands.Command) -> None:
    install_stub(settings, "rebuild_day.py")
    with pytest.raises(jobs.JobRefused, match="wyłączone"):
        jobs.start(settings, "test_writer", {"date": D})


def test_lock_blocks_second_writer_and_no_abort(settings: Settings, write_cmd: commands.Command) -> None:
    on = replace(settings, execute_enabled=True)
    install_stub(on, "rebuild_day.py", "[1/3] BRIDGE ... (x)", sleep=3)
    first = jobs.start(on, "test_writer", {"date": D})
    with pytest.raises(jobs.JobRefused, match=r"Zablokowane: trwa Atrapa piszącego 2026-12-06 \(job"):
        jobs.start(on, "test_writer", {"date": D})
    wait_child(on, first.job_id)
    with pytest.raises(jobs.JobRefused, match="bez guzika Przerwij"):
        jobs.abort(on, first.job_id)
    assert wait_done(on, first.job_id)["exit_code"] == 0
    second = jobs.start(on, "test_writer", {"date": D})  # free again
    wait_done(on, second.job_id)


def test_abort_read_job(settings: Settings) -> None:
    install_stub(settings, "audit_clv.py", "start", sleep=30)
    started = jobs.start(settings, "audit_clv", {"date": D})
    wait_child(settings, started.job_id)
    assert "SIGTERM" in jobs.abort(settings, started.job_id)
    job = wait_done(settings, started.job_id)
    assert job["status"] == "ABORTED" and job["exit_code"] == -15


def test_job_survives_new_app_and_lost_job(settings: Settings) -> None:
    install_stub(settings, "audit_clv.py", "one", sleep=1.0)
    started = jobs.start(settings, "audit_clv", {"date": D})
    # "panel restart": a fresh app on the same state reads the job back
    c = TestClient(create_app(settings, scan_interval=0), base_url=f"http://{HOST}")
    r = c.get(f"/jobs/{started.job_id}")
    assert r.status_code == 200 and "RUNNING" in r.text
    assert wait_done(settings, started.job_id)["status"] == "DONE"
    # a row whose runner died without .exit.json -> LOST, verdict from the log
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    log = settings.state_dir / "lost.log"
    log.write_text(fixture_text("pipeline_board_1206.log"), encoding="utf-8")
    with db.connect(settings) as conn:
        conn.execute(
            "INSERT INTO jobs (id, command_id, title, effect, date, argv, cwd, log_path, runner_pid,"
            " runner_create_time, started_utc, status, resources, origin)"
            " VALUES ('lost1','audit_clv','x','READ',?, '[]', '', ?, ?, 0,"
            " '2026-12-06T08:00:00Z', 'RUNNING', '[]', 'panel')",
            (D, str(log.relative_to(settings.repo_root.parent).as_posix()), dead.pid),
        )
    # log_path is relative to the repo: point it at the file
    with db.connect(settings) as conn:
        conn.execute("UPDATE jobs SET log_path=? WHERE id='lost1'", (f"../state/{log.name}",))
    jobs.refresh(settings)
    job = jobs.get_job(settings, "lost1")
    assert job is not None and job["status"] == "LOST"
    assert "SOFA_SUMMARY PIPELINE: OK" in job["note"]


@pytest.fixture
def outside_rebuild() -> Iterator[subprocess.Popen[bytes]]:
    # a sleeper whose argv looks like /sofa-day's rebuild started outside the panel (test data)
    argv = [sys.executable, "-c", "import time; time.sleep(30)", "scripts/sofa/rebuild_day.py", "--date", D]
    p = subprocess.Popen(argv)
    time.sleep(0.3)
    yield p
    p.kill()
    p.wait()


def test_external_process_recorded_and_blocks(
    settings: Settings, write_cmd: commands.Command, outside_rebuild: subprocess.Popen[bytes]
) -> None:
    on = replace(settings, execute_enabled=True)
    jobs.record_external(on)
    ext = [j for j in jobs.list_jobs(on) if j["origin"] == "external" and j["child_pid"] == outside_rebuild.pid]
    assert ext and set(ext[0]["resources"]) == {f"DZIEŃ({D})", "MOSTEK+DB"}
    with pytest.raises(jobs.JobRefused, match="uruchomiony poza panelem"):
        jobs.start(on, "test_writer", {"date": D})
    outside_rebuild.kill()
    outside_rebuild.wait()
    jobs.refresh(on)
    assert jobs.get_job(on, ext[0]["id"])["status"] == "ENDED"  # type: ignore[index]


def test_loop_child_never_blocks(tmp_path: Path) -> None:
    # a fake loop file named like the real one, spawning a run_pipeline-looking step (test data)
    loop_file = tmp_path / "scripts" / "sofa" / "shadow_daily.py"
    loop_file.parent.mkdir(parents=True)
    loop_file.write_text(
        "import subprocess, sys, time\n"
        "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)', 'scripts/sofa/run_pipeline.py',"
        " '--date', '2026-12-06', '--only', 'SHADOW'])\n"
        "print(c.pid, flush=True)\ntime.sleep(30)\n",
        encoding="utf-8",
    )
    loop = subprocess.Popen(
        [sys.executable, "scripts/sofa/shadow_daily.py", "--date", D], cwd=tmp_path, stdout=subprocess.PIPE
    )
    try:
        assert loop.stdout is not None
        child = int(loop.stdout.readline())
        assert locks.under_loop(child)
        assert all(h.pid != child for h in locks.external_holders(set()))
    finally:
        import psutil

        for p in psutil.Process(loop.pid).children(recursive=True):
            p.kill()
        loop.kill()
        loop.wait()


def test_http_actions(settings: Settings) -> None:
    install_stub(settings, "day_status.py", fixture_text("day_status_1206.txt"), code=1)
    c = TestClient(create_app(settings, scan_interval=0), base_url=f"http://{HOST}")
    token = panel_token(settings)
    c.cookies.set("sofa_token", token)
    h = {"Origin": ORIGIN, "X-Sofa-Token": token, "HX-Request": "true"}
    r = c.post("/actions/day_status", data={"date": D}, headers=h)
    assert r.status_code == 204 and r.headers["HX-Redirect"].startswith("/jobs/")
    job_id = r.headers["HX-Redirect"].rsplit("/", 1)[1]
    wait_done(settings, job_id)
    assert "DONE" in c.get(f"/jobs/{job_id}").text
    assert c.post("/actions/nope", data={"date": D}, headers=h).status_code == 404
    assert "Ledger D-7..D-1" in c.get(f"/day/{D}/actions").text
