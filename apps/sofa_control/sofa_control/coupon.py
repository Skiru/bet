"""The coupon card: probes/coupon_summary.py (pipeline interpreter), cached by the
mtimes of the artifacts it reads."""

from __future__ import annotations

import threading
from typing import Any

from .config import Settings
from .pipeline import ProbeError, run_probe

_cache: dict[tuple[str, str], tuple[tuple[float, ...], dict[str, Any]]] = {}
_lock = threading.Lock()
WATCHED = ("11_coupon.json", "08_confidence.json", "08_refusals.json")


def _stamp(settings: Settings, date: str) -> tuple[float, ...]:
    day = settings.day_dir(date)
    out: list[float] = []
    for name in (*WATCHED, f"KUPON_{date}.pdf", f"KUPON_{date}.html"):
        p = day / name
        out.append(p.stat().st_mtime if p.exists() else 0.0)
    return tuple(out)


def coupon_summary(settings: Settings, date: str) -> dict[str, Any] | None:
    """None when the day has neither 11_coupon.json nor 08_confidence.json."""
    stamp = _stamp(settings, date)
    if not any(stamp[:2]):
        return None
    key = (str(settings.repo_root), date)
    with _lock:
        hit = _cache.get(key)
        if hit and hit[0] == stamp:
            return hit[1]
    try:
        value = run_probe(settings, "coupon_summary", ["--date", date], timeout=180)
    except ProbeError as exc:
        return {"error": str(exc)}
    if not isinstance(value, dict):
        return {"error": "probe returned no object"}
    with _lock:
        _cache[key] = (stamp, value)
    return value
