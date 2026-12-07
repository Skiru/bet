"""How the panel starts the pipeline's own interpreter (scripts and probes).

The child environment is the panel's environment plus PYTHONPATH / PYTHONUNBUFFERED.
The bridge's and the clock's knobs (PROTECTED_ENV below) are never set or changed
here; stdin is always /dev/null.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Settings

# Never set by the panel (plan section 4); a guard test greps the package for them.
PROTECTED_ENV = ("SOFA_TARGET_RPS", "SOFA_MAX_CONCURRENCY", "SOFA_NOW")


def child_env(settings: Settings, extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = "src:."
    env["PYTHONUNBUFFERED"] = "1"
    for key, value in (extra or {}).items():
        if key in PROTECTED_ENV:
            raise ValueError(f"the panel never sets {key}")
        env[key] = value
    return env


@dataclass(frozen=True)
class SyncResult:
    argv: list[str]
    exit_code: int
    stdout: str
    stderr: str


def script_argv(settings: Settings, script: str, args: list[str]) -> list[str]:
    return [str(settings.pipeline_python), f"scripts/sofa/{script}", *args]


def run_sync(settings: Settings, argv: list[str], timeout: float = 120.0) -> SyncResult:
    """Run a short read-only command in the repo and capture it (no log file)."""
    proc = subprocess.run(
        argv,
        cwd=settings.repo_root,
        env=child_env(settings),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    return SyncResult(argv=argv, exit_code=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)


class ProbeError(RuntimeError):
    pass


def run_probe(settings: Settings, name: str, args: list[str], timeout: float = 300.0) -> Any:
    """Run ``probes/<name>.py`` with the pipeline interpreter; it prints one JSON value."""
    probe = settings.probes_dir / f"{name}.py"
    if not probe.exists():
        raise ProbeError(f"no probe {name}")
    result = run_sync(settings, [str(settings.pipeline_python), str(probe), *args], timeout=timeout)
    if result.exit_code != 0:
        tail = "\n".join(result.stderr.strip().splitlines()[-5:])
        raise ProbeError(f"probe {name} exit {result.exit_code}: {tail}")
    return json.loads(result.stdout)


def read_tail(path: Path, max_bytes: int = 64_000) -> str:
    """The last ``max_bytes`` of a text file (never the whole of a big log)."""
    with path.open("rb") as fh:
        fh.seek(0, os.SEEK_END)
        size = fh.tell()
        fh.seek(max(0, size - max_bytes))
        data = fh.read()
    text = data.decode("utf-8", errors="replace")
    if size > max_bytes:
        text = text.split("\n", 1)[-1]
    return text
