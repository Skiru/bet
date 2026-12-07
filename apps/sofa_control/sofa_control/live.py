"""Bridge server and loop tiles (K4). Read-only: one GET to the bridge's /health on
127.0.0.1:8787 (no Sofascore request), pid files, psutil, log tails.

Loop liveness follows cs2_daily.already_running (cs2_daily.py:187-218): a pid file
counts only while its process is alive and its command line names the script and
the date. Quiet = the last "[ISO] $" step line older than 1 h (day_status.py:100).
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psutil

from .config import Settings
from .pipeline import read_tail

STALE_POLL_S = 30.0  # ensure_bridge.py:46
LOOP_QUIET = timedelta(hours=1)  # day_status.py:100 LOOP_LOG_MAX_AGE
STEP_TS = re.compile(r"^\[(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[^\]]*)\] \$ (.*)$")
STOPPED = re.compile(r"^\[([^\]]+)\] STOPPED (.*)$")


@dataclass
class BridgeTile:
    state: str  # OK | STALE | NEVER | DOWN
    label: str
    detail: str
    raw: dict[str, object] | None


def bridge(settings: Settings, timeout: float = 1.5) -> BridgeTile:
    try:
        with urllib.request.urlopen(settings.bridge_health_url, timeout=timeout) as resp:  # noqa: S310 - fixed localhost URL
            raw = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return BridgeTile("DOWN", "mostek nie odpowiada", f"GET /health: {exc}", None)
    if not isinstance(raw, dict):
        return BridgeTile("DOWN", "mostek: zła odpowiedź", str(raw)[:200], None)
    age = raw.get("last_pull_age_s")
    detail = f"pending {raw.get('pending')} · in_flight {raw.get('in_flight')} · poll {age} s"
    if age is None:
        return BridgeTile("NEVER", "żadna karta nie odpytała", detail, raw)
    if float(age) > STALE_POLL_S:
        return BridgeTile("STALE", f"karta milczy {float(age):.0f} s", detail, raw)
    return BridgeTile("OK", f"poll {float(age):.1f} s", detail, raw)


@dataclass
class LoopTile:
    name: str
    state: str  # ALIVE | QUIET | DONE | DEAD | STOPPED | ABSENT
    pid: int | None
    last_step: str | None
    last_step_utc: str | None
    age_min: float | None
    detail: str
    log: str | None


def _pid_alive(pid_file: Path, script: str, date: str) -> int | None:
    try:
        pid = int(pid_file.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    try:
        cmd = " ".join(psutil.Process(pid).cmdline())
    except (psutil.Error, OSError):
        return None
    if script not in cmd or date not in cmd:
        return None
    return pid


def _parse_iso(value: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def last_step(text: str) -> tuple[datetime | None, str | None, str | None]:
    """(time of the last "[ISO] $ cmd" line, its command, a STOPPED line after it)."""
    when: datetime | None = None
    cmd: str | None = None
    stopped: str | None = None
    for line in text.splitlines():
        if m := STEP_TS.match(line):
            when, cmd, stopped = _parse_iso(m.group(1)), m.group(2), None
        elif m := STOPPED.match(line):
            stopped = line
    return when, cmd, stopped


def _rel(settings: Settings, p: Path) -> str:
    return str(p.relative_to(settings.repo_root))


def loops(settings: Settings, date: str, now: datetime | None = None) -> list[LoopTile]:
    now = now or datetime.now(UTC)
    runs = settings.runs_dir
    out: list[LoopTile] = []
    for name, script, base in (("shadow", "shadow_daily.py", runs / "shadow"), ("cs2", "cs2_daily.py", runs / "cs2")):
        pid_file, done_file, log = base / f"daily_{date}.pid", base / f"daily_{date}.done", base / f"daily_{date}.log"
        pid = _pid_alive(pid_file, script, date)
        when, cmd, stopped = last_step(read_tail(log, 400_000)) if log.exists() else (None, None, None)
        age = (now - when).total_seconds() / 60 if when else None
        log_rel = _rel(settings, log) if log.exists() else None
        step_utc = when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if when else None
        if pid:
            quiet = when is not None and now - when > LOOP_QUIET
            state = "QUIET" if quiet else "ALIVE"
            detail = f"pid {pid}" + (" · brak kroku od ponad 1 h" if quiet else "")
        elif done_file.exists():
            try:
                done = json.loads(done_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                done = {}
            state, detail = "DONE", f"zakończona exit {done.get('exit')} o {done.get('at')}"
        elif stopped:
            state, detail = "STOPPED", stopped
        elif pid_file.exists() or log.exists():
            state, detail = "DEAD", "nie żyje i nie ma .done (SIGKILL / restart maszyny?)"
        else:
            state, detail = "ABSENT", "nie uruchomiona dla tego dnia"
        out.append(LoopTile(name, state, pid, cmd, step_utc, age, detail, log_rel))

    for name, script, pid_file, log in (
        ("closing", "capture_closing.py", runs / date / "capture_closing.pid", runs / date / "capture_closing.log"),
        (
            "paper",
            "paper_bb_handicap.py",
            runs / "paper" / "bb_handicap" / "prestart" / date / "capture.pid",
            runs / "paper" / "bb_handicap" / "prestart" / date / "capture.log",
        ),
    ):
        pid = _pid_alive(pid_file, script, date)
        mtime = datetime.fromtimestamp(log.stat().st_mtime, UTC) if log.exists() else None
        age = (now - mtime).total_seconds() / 60 if mtime else None
        if pid:
            state, detail = "ALIVE", f"pid {pid}"
        elif log.exists():
            state, detail = "DONE", "nie działa (kończy się sama, gdy nie ma czego łapać)"
        else:
            state, detail = "ABSENT", "nie uruchomiona dla tego dnia"
        out.append(
            LoopTile(
                name,
                state,
                pid,
                None,
                mtime.strftime("%Y-%m-%dT%H:%M:%SZ") if mtime else None,
                age,
                detail,
                _rel(settings, log) if log.exists() else None,
            )
        )
    return out
