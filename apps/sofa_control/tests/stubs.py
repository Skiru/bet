"""Script stubs: a fake repo whose scripts/sofa/<name>.py replay a recorded output
(a real fixture file) and exit with a given code. The interpreter is this test
interpreter, linked as <repo>/.venv/bin/python."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Any

from sofa_control import jobs
from sofa_control.config import Settings

STUB = """import sys, time, os
lines = {lines!r}
for i, line in enumerate(lines):
    print(line, flush=True)
    if {delay}:
        time.sleep({delay})
time.sleep({sleep})
sys.exit({code})
"""


def link_python(settings: Settings) -> None:
    py = settings.pipeline_python
    py.parent.mkdir(parents=True, exist_ok=True)
    if not py.exists():
        os.symlink(sys.executable, py)


def install_stub(
    settings: Settings, script: str, output: str = "", code: int = 0, sleep: float = 0.0, delay: float = 0.0
) -> Path:
    link_python(settings)
    target = settings.repo_root / "scripts" / "sofa" / script
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        STUB.format(lines=output.splitlines(), code=code, sleep=sleep, delay=delay), encoding="utf-8"
    )
    return target


def wait_done(settings: Settings, job_id: str, timeout: float = 15.0) -> dict[str, Any]:
    end = time.time() + timeout
    while time.time() < end:
        jobs.refresh(settings)
        job = jobs.get_job(settings, job_id)
        assert job is not None
        if job["status"] != "RUNNING":
            return job
        time.sleep(0.1)
    raise AssertionError(f"job {job_id} still running")


def wait_child(settings: Settings, job_id: str, timeout: float = 10.0) -> dict[str, Any]:
    end = time.time() + timeout
    while time.time() < end:
        jobs.refresh(settings)
        job = jobs.get_job(settings, job_id)
        assert job is not None
        if job.get("child_pid"):
            return job
        time.sleep(0.05)
    raise AssertionError("child never started")
