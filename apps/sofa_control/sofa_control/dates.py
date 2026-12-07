"""Betting-day dates (UTC, YYYY-MM-DD). The panel always passes a date explicitly."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def valid_date(value: str) -> bool:
    if not DATE_RE.match(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def today_utc(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).date().isoformat()


def shift(value: str, days: int) -> str:
    return (date.fromisoformat(value) + timedelta(days=days)).isoformat()


def utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
