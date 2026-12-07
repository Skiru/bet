"""History (K11): the ledger per day, each sport and the read-removed legs apart, each row
labelled with its epoch group (probes/history.py through audit_ledger). The panel sums
nothing: a range goes to audit_ledger.py, which splits variants by epoch group itself."""

from __future__ import annotations

import threading
from typing import Any

from .config import Settings
from .pipeline import ProbeError, run_probe

SPORTS = ("football", "tennis", "hockey", "basketball", "volleyball", "cs2")
_cache: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = {}
_lock = threading.Lock()


def ledger_rows(settings: Settings, start: str, end: str) -> dict[str, Any]:
    path = settings.runs_dir / "ledger" / "results.jsonl"
    if not path.exists():
        return {"days": [], "error": "brak runs/sofa/ledger/results.jsonl"}
    stamp = path.stat().st_mtime
    key = (str(settings.repo_root), start, end)
    with _lock:
        hit = _cache.get(key)
        if hit and hit[0] == stamp:
            return hit[1]
    try:
        value = run_probe(settings, "history", ["--from", start, "--to", end], timeout=120)
    except ProbeError as exc:
        return {"days": [], "error": str(exc)}
    out = value if isinstance(value, dict) else {"days": [], "error": "zły wynik sondy"}
    with _lock:
        _cache[key] = (stamp, out)
    return out


def day_reports(settings: Settings, date: str) -> list[str]:
    """Reports of a day (verification, analysts) - names only, newest last."""
    day = settings.day_dir(date)
    if not day.is_dir():
        return []
    return sorted(p.name for p in day.glob(f"{date}_*.md"))
