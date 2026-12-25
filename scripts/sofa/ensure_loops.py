#!/usr/bin/env python3
"""Start again every daily loop of a begun day that is no longer running.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/ensure_loops.py [--dry-run]

Why (2026-12-24): the machine was shut down at 09:14Z, the three loops of the
day got SIGTERM and nothing started them again, so the day lost its evening
snapshots and most of its closing prices - neither can be fetched later.
A machine restart has the same effect. This script is the missing restart: it
is safe to run at any time and as often as wanted.

For the current day (UTC), and for the day before until its loops settle it
(05:15Z), a loop is started when it was started before (its log exists), it
did not end by itself (no .done file) and no live process holds the day. The
loop itself refuses a second copy for one date, resumes where its files stand
and starts the closing-price loop. Nothing is ever stopped here.

A day nobody began is not begun here - that is /sofa-day's job.
Exit: 0 (nothing to do, or everything started), 1 (a start failed).
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO), str(_REPO / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa.config import SofaConfig  # noqa: E402
from bet.sofa.timeutil import now  # noqa: E402
from scripts.sofa import capture_closing  # noqa: E402
from scripts.sofa.cs2_daily import already_running  # noqa: E402

# The day before still belongs to its loops until their morning settle.
SETTLED_BY = timedelta(hours=5, minutes=15)


@dataclass(frozen=True)
class Loop:
    name: str
    folder: str  # under the runs dir


LOOPS = (Loop("cs2_daily", "cs2"), Loop("shadow_daily", "shadow"))


def days(at: datetime) -> list[str]:
    """The dates whose loops may still have work at `at` (UTC)."""
    midnight = at.replace(hour=0, minute=0, second=0, microsecond=0)
    out = [at.strftime("%Y-%m-%d")]
    if at < midnight + SETTLED_BY:
        out.insert(0, (at - timedelta(days=1)).strftime("%Y-%m-%d"))
    return out


def verdict(runs: Path, loop: Loop, date: str,
            holder: Callable[[Path, str, str], int | None]) -> str:
    """START, or why the loop is left alone."""
    base = runs / loop.folder / f"daily_{date}"
    if not base.with_suffix(".log").exists():
        return "never begun"
    if base.with_suffix(".done").exists():
        return "done"
    pid = holder(base.with_suffix(".pid"), date, f"{loop.name}.py")
    return f"running (pid {pid})" if pid is not None else "START"


def live_holder(pid_file: Path, date: str, script: str) -> int | None:
    return already_running(pid_file, date, script=script)


def spawn(runs: Path, loop: Loop, date: str) -> int:
    """The command of sofa-day 1b, detached, appending to the day's log."""
    log = runs / loop.folder / f"daily_{date}.log"
    with log.open("a", encoding="utf-8") as out:
        proc = subprocess.Popen(  # noqa: S603 - our own script
            [sys.executable, f"scripts/sofa/{loop.name}.py", "--date", date, "--chain"],
            cwd=_REPO, stdout=out, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, start_new_session=True,
            env=capture_closing.loop_env())
    return proc.pid


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="say it, start nothing")
    args = ap.parse_args()
    runs = Path(SofaConfig.from_env().runs_dir)
    failed = False
    for date in days(now()):
        for loop in LOOPS:
            what = verdict(runs, loop, date, live_holder)
            if what == "START" and not args.dry_run:
                try:
                    what = f"STARTED pid {spawn(runs, loop, date)}"
                except OSError as exc:
                    what, failed = f"NOT STARTED - {exc}", True
            print(f"{now():%Y-%m-%dT%H:%M:%SZ} {loop.name} {date}: {what}", flush=True)
        # The closing loop: started by the daily loops at their start; it can
        # also die on its own while they live (2026-11-03).
        if (runs / date / "capture_closing.log").exists():
            if args.dry_run:
                pid = capture_closing.loop_holder(runs / date)
                print(f"capture_closing {date}: "
                      + (f"running (pid {pid})" if pid else "not running"))
            else:
                print(capture_closing.ensure_loop(date), flush=True)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
