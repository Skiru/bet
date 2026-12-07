"""Which sofa scripts are alive right now (also those started outside the panel).

Read-only: psutil lists processes; the panel never signals one it did not start
(plan D5, section 5).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

import psutil

SCRIPT_RE = re.compile(r"scripts/sofa/([A-Za-z0-9_]+\.py)")
DATE_RE = re.compile(r"--date[= ](\d{4}-\d{2}-\d{2})")


@dataclass(frozen=True)
class SofaProc:
    pid: int
    script: str
    cmdline: str
    date: str | None
    started: float  # epoch seconds (psutil create_time)

    @property
    def age_s(self) -> float:
        return max(0.0, time.time() - self.started)


def parse_cmdline(parts: list[str]) -> tuple[str, str | None] | None:
    line = " ".join(parts)
    m = SCRIPT_RE.search(line)
    if not m:
        return None
    d = DATE_RE.search(line)
    return m.group(1), d.group(1) if d else None


def scan() -> list[SofaProc]:
    out: list[SofaProc] = []
    for proc in psutil.process_iter(["pid", "cmdline", "create_time"]):
        try:
            parts = proc.info.get("cmdline") or []
        except (psutil.Error, OSError):
            continue
        if not parts or "python" not in parts[0].rsplit("/", 1)[-1].lower():
            continue
        parsed = parse_cmdline(list(parts))
        if parsed is None:
            continue
        script, date = parsed
        out.append(
            SofaProc(
                pid=int(proc.info["pid"]),
                script=script,
                cmdline=" ".join(parts),
                date=date,
                started=float(proc.info.get("create_time") or 0.0),
            )
        )
    return out


def alive(pid: int, create_time: float | None = None, needle: str | None = None) -> bool:
    """pid alive and (when given) the same process: create_time and a cmdline needle."""
    try:
        p = psutil.Process(pid)
        if create_time is not None and abs(p.create_time() - create_time) > 1.0:
            return False
        if needle is not None and needle not in " ".join(p.cmdline()):
            return False
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
    except (psutil.Error, OSError):
        return False
