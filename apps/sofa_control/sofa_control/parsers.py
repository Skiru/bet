"""Parsers of what the pipeline prints. Formats: research runtime.md (file:line there).

Pure functions on text: no I/O, so every shape is tested on real excerpts of 12-06.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------- day_status.py
# day_status.py:725-729 - f"{status:<11} {name:<22} {detail}", then "verdict: X".
DAY_STATUS_LINE = re.compile(r"^(OK|WARN|BROKEN|NOT_CHECKED)\s+(\S+)\s+(.*)$")
DAY_STATUS_HEADER = re.compile(r"^# day status (\S+) at (\S+)")
DAY_STATUS_VERDICT = re.compile(r"^verdict: (OK|WARN|BROKEN)\s*$")


@dataclass(frozen=True)
class StatusCheck:
    status: str
    name: str
    detail: str


@dataclass
class DayStatus:
    date: str | None = None
    at_utc: str | None = None
    checks: list[StatusCheck] = field(default_factory=list)
    verdict: str | None = None
    other_lines: list[str] = field(default_factory=list)

    def check(self, name: str) -> StatusCheck | None:
        return next((c for c in self.checks if c.name == name), None)


def parse_day_status(text: str) -> DayStatus:
    out = DayStatus()
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line:
            continue
        if m := DAY_STATUS_HEADER.match(line):
            out.date, out.at_utc = m.group(1), m.group(2)
        elif m := DAY_STATUS_VERDICT.match(line):
            out.verdict = m.group(1)
        elif m := DAY_STATUS_LINE.match(line):
            out.checks.append(StatusCheck(m.group(1), m.group(2), m.group(3)))
        else:
            out.other_lines.append(line)
    return out


# ---------------------------------------------------------------- SOFA_SUMMARY
SUMMARY_PREFIX = "SOFA_SUMMARY: "


def parse_summary(line: str) -> dict[str, Any] | None:
    """One ``SOFA_SUMMARY: {json}`` line -> dict; anything else -> None."""
    line = line.strip()
    if not line.startswith(SUMMARY_PREFIX):
        return None
    try:
        value = json.loads(line[len(SUMMARY_PREFIX):])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def summaries(text: str) -> list[dict[str, Any]]:
    return [s for s in (parse_summary(line) for line in text.splitlines()) if s is not None]
