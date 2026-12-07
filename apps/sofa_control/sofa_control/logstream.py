"""Server-Sent Events over a growing log file.

The event id is the byte offset after the batch, so a browser that reconnects with
``Last-Event-ID`` loses nothing (plan section 1). Only files under runs/sofa or the
panel's own state dir are served, and never run.log.jsonl (141 MB; the panel reads
only its increments elsewhere).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from collections.abc import AsyncIterator
from pathlib import Path

from .config import Settings

INITIAL_TAIL_BYTES = 256_000
MAX_BATCH_BYTES = 256_000
POLL_S = 0.5
HEARTBEAT_S = 15.0
LOG_SUFFIXES = {".log", ".txt", ".md", ".jsonl"}
REFUSED_NAMES = {"run.log.jsonl"}

ERROR_RE = re.compile(
    r"Traceback|STAGE_EXCEPTION|\bFAILED\b|\bERROR\b|STEP_FAILED|STEP_KILLED|STEP_NOT_STARTED|^FAIL\s|^STOP\s"
    r"|^REFUSED|\bHTTP 403\b|\"status\": 403|BRIDGE_ABORTED|DB_COMMIT_BUSY|MISMATCH"
)
STAGE_RE = re.compile(r"^--- .+ ---$|^\[\d+/\d+\] |^\[\d{4}-\d\d-\d\dT[^\]]*\] \$ |^=====")


class LogPathError(ValueError):
    pass


def resolve_log(settings: Settings, rel: str) -> Path:
    """A served log path: inside runs/sofa or the state dir, a text-log suffix."""
    if not rel or "\x00" in rel:
        raise LogPathError("pusta ścieżka")
    candidate = (settings.repo_root / rel).resolve()
    roots = [settings.runs_dir.resolve(), settings.state_dir.resolve()]
    if not any(candidate.is_relative_to(r) for r in roots):
        raise LogPathError("ścieżka poza runs/sofa i state/")
    if candidate.suffix not in LOG_SUFFIXES or candidate.name in REFUSED_NAMES:
        raise LogPathError("to nie jest log, który panel pokazuje")
    return candidate


def classify(line: str) -> str:
    if line.startswith("SOFA_SUMMARY: "):
        return "summary"
    if ERROR_RE.search(line):
        return "error"
    if STAGE_RE.search(line):
        return "stage"
    return "plain"


def start_offset(path: Path, last_event_id: str | None) -> int:
    size = path.stat().st_size if path.exists() else 0
    if last_event_id and last_event_id.isdigit():
        off = int(last_event_id)
        return off if off <= size else 0
    if size <= INITIAL_TAIL_BYTES:
        return 0
    with path.open("rb") as fh:
        fh.seek(size - INITIAL_TAIL_BYTES)
        chunk = fh.read(INITIAL_TAIL_BYTES)
    nl = chunk.find(b"\n")
    return size - INITIAL_TAIL_BYTES + (nl + 1 if nl >= 0 else 0)


def read_batch(path: Path, offset: int) -> tuple[list[str], int, bool]:
    """Complete lines from ``offset``; returns (lines, new offset, reset)."""
    try:
        size = path.stat().st_size
    except OSError:
        return [], offset, False
    reset = False
    if size < offset:  # truncated / rewritten (rebuild_bg.log is rewritten by '>')
        offset, reset = 0, True
    if size == offset:
        return [], offset, reset
    with path.open("rb") as fh:
        fh.seek(offset)
        data = fh.read(min(size - offset, MAX_BATCH_BYTES))
    end = data.rfind(b"\n")
    if end < 0:
        if len(data) < MAX_BATCH_BYTES:
            return [], offset, reset
        end = len(data) - 1
    chunk = data[: end + 1]
    lines = chunk.decode("utf-8", errors="replace").splitlines()
    return lines, offset + len(chunk), reset


def sse(event: str, data: object, event_id: int | None = None) -> str:
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def stream(path: Path, last_event_id: str | None, follow: bool = True) -> AsyncIterator[str]:
    offset = start_offset(path, last_event_id)
    yield sse("meta", {"path": str(path), "offset": offset, "size": path.stat().st_size if path.exists() else 0})
    last_beat = time.monotonic()
    while True:
        lines, offset, reset = read_batch(path, offset)
        if reset:
            yield sse("reset", {"reason": "plik skrócony albo nadpisany - czytam od początku"})
        if lines:
            now = time.strftime("%H:%M:%S", time.gmtime())
            payload = [{"t": line, "k": classify(line), "at": now} for line in lines]
            yield sse("lines", payload, offset)
            last_beat = time.monotonic()
            continue
        if not follow:
            yield sse("end", {"offset": offset})
            return
        if time.monotonic() - last_beat > HEARTBEAT_S:
            yield ": keep-alive\n\n"
            last_beat = time.monotonic()
        await asyncio.sleep(POLL_S)


def day_logs(settings: Settings, date: str) -> list[tuple[str, int, float]]:
    """(relative path, size, mtime) of the day's logs and its loops' logs."""
    day = settings.day_dir(date)
    paths: list[Path] = []
    if day.is_dir():
        paths += sorted(p for p in day.glob("*.log"))
        paths += sorted(day.glob(f"{date}_*.md"))
    for loop in ("shadow", "cs2"):
        p = settings.runs_dir / loop / f"daily_{date}.log"
        if p.exists():
            paths.append(p)
    out: list[tuple[str, int, float]] = []
    for p in paths:
        try:
            stt = p.stat()
        except OSError:
            continue
        out.append((os.path.relpath(p, settings.repo_root), stt.st_size, stt.st_mtime))
    return out
