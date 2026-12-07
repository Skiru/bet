"""The coupon card: probes/coupon_summary.py (pipeline interpreter), cached by the
mtimes of the artifacts it reads."""

from __future__ import annotations

import threading
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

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


LOCAL_TZ = ZoneInfo("Europe/Warsaw")  # the /kupon window is local time (kupon.md "Window")


def hour_strip(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The probe's per-hour counts as a continuous strip (empty hours filled), with the
    window value each hour stands for: ``h`` is its start, 0-23 (local)."""
    by_key = {str(r.get("hour")): r for r in rows if r.get("hour")}
    if not by_key:
        return []
    keys = sorted(by_key)
    cur = datetime.strptime(keys[0], "%Y-%m-%dT%H")
    last = datetime.strptime(keys[-1], "%Y-%m-%dT%H")
    top = max(int(r.get("legs") or 0) for r in by_key.values()) or 1
    out: list[dict[str, Any]] = []
    while cur <= last:
        key = cur.strftime("%Y-%m-%dT%H")
        r = by_key.get(key, {})
        legs = int(r.get("legs") or 0)
        out.append({
            "key": key, "h": cur.hour, "next_day": key[:10] != keys[0][:10], "legs": legs,
            "events": int(r.get("events") or 0), "builders": int(r.get("builders") or 0),
            "sports": r.get("sports") or {}, "pct": round(100 * legs / top),
        })
        cur += timedelta(hours=1)
    return out
