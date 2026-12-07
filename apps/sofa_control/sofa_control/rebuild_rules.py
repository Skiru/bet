"""When the panel lets a rebuild start, and what follows it (sofa-day 7-8, plan section 3).

Pure functions on strings and job rows: the decisions the panel takes by rule (R).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

DRY_RUN_MAX_AGE_MIN = 30.0


def age_minutes(iso: str | None, now: datetime | None = None) -> float | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return ((now or datetime.now(UTC)) - dt).total_seconds() / 60


def dry_run_ok(job: dict[str, Any] | None, summary: dict[str, Any] | None, now: datetime | None = None) -> bool:
    """A plan the operator may execute: DONE, exit 0, verdict DRY_RUN, at most 30 min old."""
    if not job or job.get("status") != "DONE" or job.get("exit_code") != 0:
        return False
    if not summary or summary.get("verdict") != "DRY_RUN":
        return False
    age = age_minutes(job.get("ended_utc"), now)
    return age is not None and age <= DRY_RUN_MAX_AGE_MIN


MERGE_UNCHANGED = ("vetoes.json unchanged - not rewritten", "reads.json unchanged - not rewritten")


def rebuild_after_merge(merge_output: str, report_text: str, coupon_broken: bool) -> tuple[bool, str]:
    """sofa-day 8: rebuild when merge_reads wrote anything, or the report lists a
    'kurs zmieniony', or day_status coupon is BROKEN; otherwise skip and say so."""
    wrote = not all(marker in merge_output for marker in MERGE_UNCHANGED)
    changed_price = report_text.count("kurs zmieniony")
    if wrote:
        return True, "merge_reads coś zapisał (nie obie linie 'unchanged - not rewritten')"
    if changed_price:
        return True, f"raport weryfikacji: 'kurs zmieniony' x{changed_price}"
    if coupon_broken:
        return True, "day_status coupon BROKEN - naprawia tylko rebuild_day.py"
    return False, "merge_reads nic nie zapisał, brak 'kurs zmieniony', coupon nie BROKEN - przebudowa pominięta"
