"""Never two writers (plan section 5). Nothing in the pipeline locks a second
run_pipeline / rebuild_day for a day, so the panel keeps its own register: its own
running jobs plus every live scripts/sofa process from ``ps`` (also /sofa-day in a
Claude session). Loops and their child steps never block (they live beside a build).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import psutil

from . import procs
from .commands import BRIDGE_DB, HEAVY, LEDGER, day_res

LOOP_SCRIPTS = {"shadow_daily.py", "cs2_daily.py", "capture_closing.py", "paper_bb_handicap.py", "cs2_watchdog.py"}
NEVER_BLOCK = LOOP_SCRIPTS | {"bridge_server.py", "day_status.py"}

DAY_WRITERS = {
    "run_pipeline.py", "rebuild_day.py", "merge_reads.py", "read_set.py", "run_confidence.py",
    "build_coupon.py", "build_coupon_pdf.py", "build_coupon_html.py", "run_late_resolve.py", "build_slip.py",
}
BRIDGE_DB_USERS = {
    "run_pipeline.py", "rebuild_day.py", "run_settle.py", "settle_shadow.py", "settle_cs2.py", "resettle_sweep.py",
    "refresh_sport_history.py", "run_late_resolve.py", "run_fixture_check.py", "run_sport_identity.py",
    "audit_settle_identity.py", "refresh_line_evidence.py", "ensure_bridge.py", "read_set.py",
}
HEAVY_PREFIXES = ("backfill_", "replay_", "fit_", "prepare_refit", "run_backfill", "measure_")
LEDGER_WRITERS = {"record_results.py", "regrade_settled.py", "resettle_sweep.py"}
MEASURE_LIGHT = re.compile(r"^measure_bridge_capacity\.py$")


def external_resources(script: str, date: str | None) -> set[str]:
    res: set[str] = set()
    if script in NEVER_BLOCK:
        return res
    if script in DAY_WRITERS and date:
        res.add(day_res(date))
    if script in BRIDGE_DB_USERS or script.startswith("backfill_"):
        res.add(BRIDGE_DB)
    if script.startswith(HEAVY_PREFIXES) and not MEASURE_LIGHT.match(script):
        res.add(HEAVY)
    if script in LEDGER_WRITERS:
        res.add(LEDGER)
    return res


def under_loop(pid: int) -> bool:
    """True when an ancestor is a loop (a loop's own step never blocks)."""
    try:
        for parent in psutil.Process(pid).parents():
            parts = parent.cmdline()
            if not parts or "python" not in parts[0].rsplit("/", 1)[-1].lower():
                continue
            parsed = procs.parse_cmdline(parts)
            if parsed and parsed[0] in LOOP_SCRIPTS:
                return True
    except (psutil.Error, OSError):
        return False
    return False


@dataclass(frozen=True)
class Holder:
    resource: str
    who: str  # "rebuild_day 2026-12-07 (pid 123, od 08:51Z, poza panelem)"
    pid: int | None
    job_id: str | None


def descends_from(pid: int, roots: set[int]) -> bool:
    """True when pid or one of its ancestors is in roots (a panel job's own process tree)."""
    if pid in roots:
        return True
    try:
        return any(parent.pid in roots for parent in psutil.Process(pid).parents())
    except (psutil.Error, OSError):
        return False


def external_holders(skip_pids: set[int]) -> list[Holder]:
    out: list[Holder] = []
    for p in procs.scan():
        if descends_from(p.pid, skip_pids) or p.script in NEVER_BLOCK or under_loop(p.pid):
            continue
        res = external_resources(p.script, p.date)
        if not res:
            continue
        import time as _t

        since = _t.strftime("%H:%M", _t.gmtime(p.started)) + "Z"
        label = f"{p.script.removesuffix('.py')} {p.date or ''}".strip()
        for r in sorted(res):
            out.append(Holder(r, f"{label} (pid {p.pid}, od {since}, uruchomiony poza panelem)", p.pid, None))
    return out


def conflicts(wanted: set[str], holders: list[Holder]) -> list[Holder]:
    return [h for h in holders if h.resource in wanted]


def refusal_text(blocking: list[Holder]) -> str:
    h = blocking[0]
    extra = f" (+{len(blocking) - 1})" if len(blocking) > 1 else ""
    return f"Zablokowane: trwa {h.who}{extra}. Zasób {h.resource}. Dwóch pisarzy na DB = `database is locked`."
