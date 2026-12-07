"""day_status.py through the pipeline's interpreter, cached briefly (it takes ~3 s)."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from .config import Settings
from .parsers import DayStatus, parse_day_status
from .pipeline import run_sync, script_argv

CACHE_SECONDS = 60.0

STATUS_LABELS = {
    "OK": "OK",
    "WARN": "UWAGA",
    "BROKEN": "ZEPSUTE",
    "NOT_CHECKED": "NIESPRAWDZONE",
}

# Tile groups on the dashboard (names as day_status.py checks() prints them).
GROUPS: list[tuple[str, tuple[str, ...]]] = [
    ("Kupon", ("coupon", "start", "icloud", "offer", "fixtures")),
    ("Sporty", ("sport:hockey", "sport:basketball", "sport:volleyball", "sport:cs2", "identity", "sport_history")),
    ("Pętle", ("loop:shadow_daily", "loop:cs2_daily", "loop:capture_closing", "loop:paper_capture")),
    ("Rozliczenie i dowody", ("ledger", "clv", "settleability", "line_evidence", "backfill", "bridge")),
]


@dataclass
class StatusResult:
    status: DayStatus
    exit_code: int
    fetched_at: float
    stderr: str


_cache: dict[tuple[str, str], StatusResult] = {}
_lock = threading.Lock()


def day_status(settings: Settings, date: str, fresh: bool = False) -> StatusResult:
    key = (str(settings.repo_root), date)
    with _lock:
        hit = _cache.get(key)
        if hit and not fresh and time.time() - hit.fetched_at < CACHE_SECONDS:
            return hit
    result = run_sync(settings, script_argv(settings, "day_status.py", ["--date", date]), timeout=120)
    parsed = parse_day_status(result.stdout)
    out = StatusResult(parsed, result.exit_code, time.time(), result.stderr)
    with _lock:
        _cache[key] = out
    return out


def grouped(status: DayStatus) -> list[tuple[str, list[object]]]:
    seen: set[str] = set()
    groups: list[tuple[str, list[object]]] = []
    for title, names in GROUPS:
        items: list[object] = []
        for name in names:
            check = status.check(name)
            if check:
                items.append(check)
                seen.add(name)
        if items:
            groups.append((title, items))
    rest: list[object] = [c for c in status.checks if c.name not in seen]
    if rest:
        groups.append(("Inne", rest))
    return groups
