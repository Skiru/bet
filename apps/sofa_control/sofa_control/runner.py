"""Job supervisor: ``python -m sofa_control.runner <spec.json>``, started detached
(own session) by the panel, so a job outlives the browser and a panel restart.

It starts the child in its own process group with PYTHONUNBUFFERED, copies the
child's output into the log path the spec names (the same path sofa-day.md uses
where there is one), timestamps marker lines into ``<log>.ts.jsonl`` (run_pipeline
logs carry no time), and writes ``<log>.exit.json`` {exit, ended_utc} at the end.
``<log>.job.json`` holds the child's pid / pgid / create_time for recovery.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil

MARKER = re.compile(
    r"^--- .+ ---$|^SOFA_SUMMARY: |^\[\d+/\d+\] |^STAGE_EXCEPTION|^Traceback|^EXIT -?\d+$|^\S+ exit -?\d+$"
    r"|^BRIDGE_PART_DONE$|^REFUSED"
)


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def sidecar(log: Path, suffix: str) -> Path:
    return log.with_name(log.name + suffix)


def run(spec: dict[str, Any]) -> int:
    log = Path(spec["log_path"])
    log.parent.mkdir(parents=True, exist_ok=True)
    mode = "ab" if spec.get("append") else "wb"
    env = dict(spec["env"])
    ts_path, exit_path, job_path = sidecar(log, ".ts.jsonl"), sidecar(log, ".exit.json"), sidecar(log, ".job.json")
    for p in (exit_path,):
        if p.exists():
            p.unlink()
    with log.open(mode) as out, ts_path.open("a", encoding="utf-8") as ts:
        try:
            child = subprocess.Popen(
                spec["argv"],
                cwd=spec["cwd"],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except OSError as exc:
            out.write(f"RUNNER: could not start: {exc}\n".encode())
            exit_path.write_text(json.dumps({"exit": 127, "ended_utc": now_iso(), "error": str(exc)}))
            return 127
        try:
            ctime = psutil.Process(child.pid).create_time()
        except psutil.Error:
            ctime = None
        job_path.write_text(
            json.dumps({"pid": child.pid, "pgid": child.pid, "create_time": ctime, "runner_pid": os.getpid()}),
            encoding="utf-8",
        )
        assert child.stdout is not None
        for raw in iter(child.stdout.readline, b""):
            out.write(raw)
            out.flush()
            line = raw.decode("utf-8", errors="replace").rstrip("\n")
            if MARKER.search(line):
                ts.write(json.dumps({"at": now_iso(), "line": line[:300]}) + "\n")
                ts.flush()
        code = child.wait()
    exit_path.write_text(json.dumps({"exit": code, "ended_utc": now_iso()}), encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    spec = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    return run(spec)


if __name__ == "__main__":
    raise SystemExit(main())
