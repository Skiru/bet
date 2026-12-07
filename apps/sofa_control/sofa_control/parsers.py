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


# ---------------------------------------------------------------- run_pipeline.py logs
# run_pipeline.py:250 "--- <label> ---", :258 "<label>: VERDICT (exit n)", :243 SKIPPED line.
STAGE_START = re.compile(r"^--- (.+) ---$")
STAGE_END = re.compile(r"^(.+?): (OK|PARTIAL|FAILED|SKIPPED|NOTHING_TO_DO)\b(?: \(exit (\d+)\))?(.*)$")
STAGE_EXCEPTION = re.compile(r"^STAGE_EXCEPTION run_id=(\S+) stage=(\S+): (.*)$")

# Pipeline labels -> panel node ids (run_pipeline.py:118-126 DEFAULT_SEQUENCE labels).
LABEL_NODES = {
    "BOARD": "BOARD",
    "RESOLVE": "RESOLVE",
    "OFFER (pre-sample: which markets have a price at all)": "OFFER_PRE",
    "SAMPLES": "SAMPLES",
    "OFFER (refresh: the price the bar is measured against)": "OFFER_REFRESH",
    "SHEET": "SHEET",
    "COUPON": "COUPON06",
    "COUPON (06_coupon.json — NOT the coupon)": "COUPON06",
}


def label_node(label: str) -> str:
    if label in LABEL_NODES:
        return LABEL_NODES[label]
    if label.startswith("OFFER (pre"):
        return "OFFER_PRE"
    if label.startswith("OFFER (refresh"):
        return "OFFER_REFRESH"
    if label.startswith("COUPON ("):
        return "COUPON06"
    return label.split(" ", 1)[0]


@dataclass
class StageRun:
    label: str
    node: str
    verdict: str | None = None  # None = started, no end line yet
    exit_code: int | None = None
    summary: dict[str, Any] | None = None
    exception: str | None = None
    lines: int = 0


@dataclass
class PipelineLog:
    stages: list[StageRun] = field(default_factory=list)
    final: dict[str, Any] | None = None
    tracebacks: int = 0

    @property
    def run_id(self) -> str | None:
        return str(self.final["run_id"]) if self.final and self.final.get("run_id") else None

    @property
    def current(self) -> StageRun | None:
        if self.final is None and self.stages and self.stages[-1].verdict is None:
            return self.stages[-1]
        return None


def parse_pipeline_log(text: str) -> PipelineLog:
    out = PipelineLog()
    for raw in text.splitlines():
        line = raw.rstrip()
        if m := STAGE_START.match(line):
            out.stages.append(StageRun(label=m.group(1), node=label_node(m.group(1))))
            continue
        summary = parse_summary(line)
        if summary is not None:
            if summary.get("stage") == "PIPELINE":
                out.final = summary
            elif out.stages and out.stages[-1].verdict is None:
                out.stages[-1].summary = summary
            continue
        if line.startswith("Traceback"):
            out.tracebacks += 1
        if m := STAGE_EXCEPTION.match(line):
            if out.stages:
                out.stages[-1].exception = m.group(3)
            continue
        m = STAGE_END.match(line)
        if m and out.stages and m.group(1) == out.stages[-1].label and out.stages[-1].verdict is None:
            st = out.stages[-1]
            st.verdict = m.group(2)
            st.exit_code = int(m.group(3)) if m.group(3) else None
            continue
        if m and m.group(2) == "SKIPPED" and "upstream" in (m.group(4) or ""):
            out.stages.append(StageRun(label=m.group(1), node=label_node(m.group(1)), verdict="SKIPPED"))
            continue
        if out.stages:
            out.stages[-1].lines += 1
    return out


# ---------------------------------------------------------------- rebuild_day.py (rebuild_bg.log)
REBUILD_HEADER = re.compile(r"^REBUILD (\S+) (.*)$")
REBUILD_NOTE = re.compile(r"^\s+note: (.*)$")
REBUILD_PLAN = re.compile(r"^\s+plan\s+(\d+)\. (\S+)\s+(.*)$")
REBUILD_STEP = re.compile(
    r"^\[(\d+)/(\d+)\] (\S+)(?: \.\.\. \((.*)\)|: (OK|PARTIAL|FAILED|SKIPPED|NOTHING_TO_DO)(?: \(exit (\d+)\))? ?(.*))$"
)
REBUILD_INSERTED = re.compile(r"^\s+\+ (\S+): (.*)$")
REBUILD_LOG = re.compile(r"^log: (.*)$")


@dataclass
class RebuildStep:
    index: int
    total: int
    name: str
    reason: str = ""
    verdict: str | None = None
    exit_code: int | None = None
    detail: str = ""


@dataclass
class RebuildLog:
    date: str | None = None
    header: str = ""
    notes: list[str] = field(default_factory=list)
    plan: list[tuple[int, str, str]] = field(default_factory=list)
    steps: list[RebuildStep] = field(default_factory=list)
    inserted: list[tuple[str, str]] = field(default_factory=list)
    step_log: str | None = None
    final: dict[str, Any] | None = None

    @property
    def current(self) -> RebuildStep | None:
        if self.final is None and self.steps and self.steps[-1].verdict is None:
            return self.steps[-1]
        return None

    def step(self, name: str) -> RebuildStep | None:
        found = [s for s in self.steps if s.name == name]
        return found[-1] if found else None


def parse_rebuild_log(text: str) -> RebuildLog:
    out = RebuildLog()
    for raw in text.splitlines():
        line = raw.rstrip()
        if m := REBUILD_HEADER.match(line):
            out.date, out.header = m.group(1), m.group(2)
        elif m := REBUILD_NOTE.match(line):
            out.notes.append(m.group(1))
        elif m := REBUILD_PLAN.match(line):
            out.plan.append((int(m.group(1)), m.group(2), m.group(3)))
        elif m := REBUILD_LOG.match(line):
            out.step_log = m.group(1)
        elif m := REBUILD_STEP.match(line):
            idx, total, name = int(m.group(1)), int(m.group(2)), m.group(3)
            if m.group(5):
                prev = out.steps[-1] if out.steps and out.steps[-1].name == name else None
                step = prev or RebuildStep(idx, total, name)
                if prev is None:
                    out.steps.append(step)
                step.verdict = m.group(5)
                step.exit_code = int(m.group(6)) if m.group(6) else None
                step.detail = (m.group(7) or "").strip()
            else:
                out.steps.append(RebuildStep(idx, total, name, reason=m.group(4) or ""))
        elif m := REBUILD_INSERTED.match(line):
            out.inserted.append((m.group(1), m.group(2)))
        else:
            s = parse_summary(line)
            if s is not None and s.get("stage") == "REBUILD":
                out.final = s
    return out


# ---------------------------------------------------------------- sofa-day 1a logs
EXIT_LINE = re.compile(r"^(\S+) exit (-?\d+)$")
FITS_EXIT = re.compile(r"^EXIT (-?\d+)$")


@dataclass
class BridgePartLog:
    exits: dict[str, int] = field(default_factory=dict)
    done: bool = False


def parse_bridge_part_log(text: str) -> BridgePartLog:
    """line_evidence_bridge.log: "<part> exit n" per part, then BRIDGE_PART_DONE."""
    out = BridgePartLog()
    for line in text.splitlines():
        if m := EXIT_LINE.match(line.strip()):
            out.exits[m.group(1)] = int(m.group(2))
        elif line.strip() == "BRIDGE_PART_DONE":
            out.done = True
    return out


def parse_fits_exit(text: str) -> tuple[int | None, int | None]:
    """refresh_line_evidence.log: (EXIT n, settleability exit n)."""
    final: int | None = None
    settle: int | None = None
    for line in text.splitlines():
        s = line.strip()
        if m := FITS_EXIT.match(s):
            final = int(m.group(1))
        elif s.startswith("settleability: exit "):
            try:
                settle = int(s.rsplit(" ", 1)[1])
            except ValueError:
                settle = None
    return final, settle
