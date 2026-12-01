#!/usr/bin/env python3
"""One status report of a sofa day (plan docs/sofa/PLAN_2026-10-05_PRODUCTION_GRADE.md
F6.2, with F5.2's CLV completeness). Read-only, no network.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/day_status.py --date <d> \\
        [--clv-from 2026-09-19]

Each line is one check, OK / WARN / BROKEN, or NOT_CHECKED for what this
report cannot see without the network (the bridge) - a check it skipped is
named, never shown as passed:

    offer         newest / oldest fetched_at_utc in 04_offer.json
    sport:<s>     newest snapshot in runs/sofa/shadow/<s>/<d>/, runs/sofa/cs2/<d>/
    loop:<name>   capture_closing (its pid file + ps; WARN when it is not
                  running and printed legs are still to close, or - before
                  the day is over - the coupon is not built yet),
                  shadow_daily / cs2_daily
                  (pid file + ps, and the last step time in their log)
    bridge        NOT_CHECKED (no network); the last FIXTURE_CHECK that read
                  through it is shown
    ledger        MISMATCH positions in runs/sofa/ledger/results.jsonl, and
                  whether D-1 is recorded
    clv           printed official legs past their closing window with a
                  close in closing.jsonl (and per day from --clv-from)
    coupon        11_coupon.json / 08_confidence.json against their sources
                  (build_coupon_pdf's own staleness rules)
    icloud        the iCloud Drive copy of KUPON pdf / html
                  (bet.sofa.icloud_sync) equal to the local render, byte
                  for byte; NOT_CHECKED for a scratch runs dir / no iCloud
    fixtures      UNVERIFIED events of fixture_status.json
    identity      sport_fixtures.json: any BRIDGE_ABORTED refusal, or a
                  sport's identified share under its measured floor
                  (IDENTITY_MIN_SHARE, from IDENTITY_MIN_EVENTS events)
    settleability the NOT_SETTLEABLE list the day reads: its own dated fit
                  (config/sofa_settleability.<D>.json, refresh_line_evidence
                  step 3) or WARN naming the older one; NOT_CHECKED before
                  epochs.SETTLEABILITY_DAILY_DATE
    line_evidence the line evidence CONFIDENCE reads
                  (config/sofa_superbet_line_evidence.json): OK when it was
                  fitted for the day (`fitted_from.before` = the day), WARN
                  when for an earlier day (refresh_line_evidence.py --before
                  <D> not run yet - sofa-day 1a), NOT_CHECKED once refitted
                  for a later day (audit 2026-11-07: nothing said so)
    backfill      a backfill driver log (runs/sofa/backfill/*.log) whose last
                  start / STOP line is a STOP of the last 12 h
                  (backfill_driver.py gave up on the bridge; WARN)

Exit 0 all OK, 1 a WARN, 2 a BROKEN.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO), str(_REPO / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa import epochs, timeutil  # noqa: E402
from bet.sofa import fixture_status as fs  # noqa: E402
from bet.sofa import sport_identity as si  # noqa: E402
from bet.sofa.clv import CLOSE_MIN_MINUTES, is_close  # noqa: E402
from bet.sofa.config import SofaConfig, config_path  # noqa: E402
from bet.sofa.epochs import STATS_ONLY_DATE  # noqa: E402
from bet.sofa.icloud_sync import differences as icloud_differences  # noqa: E402
from bet.sofa.settleability import path_for as settleability_path_for  # noqa: E402
from scripts.sofa.audit_clv import closing_rows  # noqa: E402
from scripts.sofa.build_coupon_pdf import (  # noqa: E402
    confidence_older_than_sheet,
    coupon_older_than_sources,
)
from scripts.sofa.capture_closing import (  # noqa: E402
    coupon_built,
    leg_key,
    loop_holder,
    minutes_to,
    printed_legs,
)
from scripts.sofa.cs2_daily import _command_of, already_running  # noqa: E402

OK, WARN, BROKEN, NOT_CHECKED = "OK", "WARN", "BROKEN", "NOT_CHECKED"
RANK = {OK: 0, NOT_CHECKED: 0, WARN: 1, BROKEN: 2}
# The same limit OFFER / CONFIDENCE read (SofaConfig.price_max_age_min):
# an offer older than this empties a rebuild to its locked legs.
OFFER_MAX_AGE = timedelta(minutes=SofaConfig.from_env().price_max_age_min)
# SHADOW's snapshot horizon (plan section 1: a 3 h horizon skipped a 15:30Z
# hockey game on 10-05); a sport snapshot older than this while the day is
# still on is a hole.
SPORT_SNAPSHOT_MAX_AGE = timedelta(hours=3)
LOOP_LOG_MAX_AGE = timedelta(hours=1)
MEASURED = ("hockey", "basketball", "volleyball")
_STEP_TS = re.compile(r"^\[(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[^\]]*)\]")
# backfill_driver.py's log lines: "<ISO Z> <message>"; a STOP is the driver
# giving up (circuit open and the bridge silent past --recover-hours).
_DRIVER_LINE = re.compile(
    r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ) ((?:STOP|driver start)\b.*)$")
BACKFILL_STOP_WINDOW = timedelta(hours=12)


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str


def _utc(raw: str) -> datetime:
    t = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _age(now: datetime, t: datetime) -> str:
    minutes = (now - t).total_seconds() / 60.0
    if abs(minutes) < 120:
        return f"{minutes:.0f} min"
    return f"{minutes / 60:.1f} h"


def _z(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _day_over(date: str, now: datetime) -> bool:
    return now >= datetime.fromisoformat(date).replace(tzinfo=UTC) + timedelta(days=1)


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def last_jsonl_record(path: Path, chunk: int = 1 << 16) -> dict[str, Any] | None:
    """The last complete JSON line of a (possibly large, possibly torn)
    jsonl file, read from its end. The window doubles until it holds a
    complete record: a basketball snapshot line reached 88 KB on 2026-10-21
    and a fixed 64 KB tail read as "no readable record"."""
    with path.open("rb") as fh:
        fh.seek(0, os.SEEK_END)
        size = fh.tell()
        while True:
            start = max(0, size - chunk)
            fh.seek(start)
            tail = fh.read().decode("utf-8", errors="replace")
            lines = tail.splitlines()
            if start > 0:
                lines = lines[1:]  # the first line of a window may be cut
            for line in reversed(lines):
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict):
                    return rec
            if start == 0:
                return None
            chunk *= 2


def offer_check(run: Path, now: datetime) -> Check:
    path = run / "04_offer.json"
    if not path.exists():
        return Check("offer", WARN, "04_offer.json absent")
    try:
        offers = _json(path)
    except ValueError as exc:
        return Check("offer", BROKEN, f"04_offer.json unreadable: {exc}")
    stamps = [_utc(str(r["fetched_at_utc"])) for o in offers
              for r in o.get("rungs") or [] if r.get("fetched_at_utc")]
    if not stamps:
        return Check("offer", WARN, f"{len(offers)} offers, no fetched_at_utc")
    newest, oldest = max(stamps), min(stamps)
    status = OK if now - newest <= OFFER_MAX_AGE or _day_over(run.name, now) else WARN
    return Check("offer", status,
                 f"newest {_z(newest)} ({_age(now, newest)} ago), oldest {_z(oldest)} "
                 f"({_age(now, oldest)} ago), {len(offers)} offers; a rebuild needs "
                 f"<= {OFFER_MAX_AGE.total_seconds() / 60:.0f} min")


def _sport_day_over(date: str, now: datetime) -> bool:
    """The measured sports' day is over at the end of its window
    (sport_identity.day_window: D+1 05:00Z from
    epochs.SPORT_LATE_WINDOW_FROM_UTC, else D+1 00:00Z)."""
    return now >= si.day_window_end(date)


def sport_checks(runs: Path, date: str, now: datetime) -> list[Check]:
    """The newest snapshot of each measured sport for D - and, while D's
    window runs into D+1 (epochs.sport_late_window), of D+1's file too:
    D's late games are snapshotted there."""
    out = []
    days = [date]
    if epochs.sport_late_window(date):
        days.append((datetime.fromisoformat(date) + timedelta(days=1))
                    .strftime("%Y-%m-%d"))
    over = _sport_day_over(date, now)
    for sport in (*MEASURED, "cs2"):
        base = runs / "cs2" if sport == "cs2" else runs / "shadow" / sport
        paths = [base / d / "snapshots.jsonl" for d in days]
        present = [p for p in paths if p.exists()]
        if not present:
            out.append(Check(f"sport:{sport}", WARN, f"no {paths[0]}"))
            continue
        stamps: list[datetime] = []
        broken: list[Path] = []
        for path in present:
            rec = last_jsonl_record(path)
            if not rec or not rec.get("fetched_at_utc"):
                broken.append(path)
                continue
            stamps.append(_utc(str(rec["fetched_at_utc"])))
        if broken:
            out.append(Check(f"sport:{sport}", BROKEN,
                             f"{broken[0]}: no readable record"))
            continue
        t = max(stamps)
        stale = now - t > SPORT_SNAPSHOT_MAX_AGE and not over
        out.append(Check(f"sport:{sport}", WARN if stale else OK,
                         f"newest snapshot {_z(t)} ({_age(now, t)} ago)"))
    return out


def _log_last_step(path: Path) -> datetime | None:
    if not path.exists():
        return None
    with path.open("rb") as fh:
        fh.seek(0, os.SEEK_END)
        fh.seek(max(0, fh.tell() - (1 << 16)))
        tail = fh.read().decode("utf-8", errors="replace")
    for line in reversed(tail.splitlines()):
        m = _STEP_TS.match(line)
        if m:
            return _utc(m.group(1))
    return None


def loop_checks(runs: Path, date: str, now: datetime,
                command_of: Callable[[int], str] = _command_of) -> list[Check]:
    out = []
    run = runs / date
    holder = loop_holder(run, command_of)
    legs = printed_legs(run) if (run / "02_fixtures.json").exists() else []
    ahead = [leg for v, leg in legs if v.startswith("official")
             and minutes_to(leg["kickoff_utc"], now) >= CLOSE_MIN_MINUTES]
    if holder is not None:
        out.append(Check("loop:capture_closing", OK,
                         f"pid {holder}; {len(ahead)} printed official leg(s) "
                         "still to close"))
    elif ahead:
        out.append(Check("loop:capture_closing", WARN,
                         f"not running, {len(ahead)} printed official leg(s) "
                         "still to close - "
                         "their CLV will be a hole (start capture_closing.py --loop)"))
    elif not _day_over(date, now) and not coupon_built(run):
        # Before the build: the loop should already be waiting for the
        # coupon (cs2_daily / shadow_daily start it with the day). Without it
        # the legs of every match between the first print and a hand start
        # close with no price (2026-10-15: 85 min of them).
        out.append(Check("loop:capture_closing", WARN,
                         "not running and the coupon is not built yet - the "
                         "first printed legs will have no close (start "
                         "capture_closing.py --loop now; it waits for the coupon)"))
    else:
        out.append(Check("loop:capture_closing", OK,
                         "not running; no printed official leg left to close"))
    out.append(paper_capture_check(runs, date, now, command_of))
    for name, sub in (("shadow_daily", "shadow"), ("cs2_daily", "cs2")):
        state = runs / sub
        pid = already_running(state / f"daily_{date}.pid", date, command_of,
                              f"{name}.py")
        done = (state / f"daily_{date}.done").exists()
        last = _log_last_step(state / f"daily_{date}.log")
        when = "no step logged" if last is None else (
            f"last step {_z(last)} ({_age(now, last)} ago)")
        if pid is not None:
            quiet = last is not None and now - last > LOOP_LOG_MAX_AGE
            out.append(Check(f"loop:{name}", WARN if quiet else OK,
                             f"pid {pid}; {when}"))
        elif done:
            out.append(Check(f"loop:{name}", OK, f"done; {when}"))
        else:
            out.append(Check(f"loop:{name}", WARN, f"not running, not done; {when}"))
    return out


def paper_capture_check(runs: Path, date: str, now: datetime,
                        command_of: Callable[[int], str] = _command_of) -> Check:
    """The basketball paper test's pre-start bet365 capture loop
    (paper_bb_handicap.py --capture --loop): WARN when the day's window is
    not over, SHADOW snapshotted basketball for it and no loop runs - the
    forward test then loses its games (no bet365 before the start)."""
    from bet.sofa import paper_bb_handicap as pb
    from scripts.sofa.paper_bb_handicap import capture_holder

    name = "loop:paper_capture"
    if not pb.uses_prestart(date):
        return Check(name, OK, f"before {pb.PRESTART_FROM}, no capture")
    pid = capture_holder(str(runs), date, command_of)
    if pid is not None:
        return Check(name, OK, f"pid {pid}")
    _, end = si.day_window(date)
    snaps = runs / "shadow" / "basketball" / date / "snapshots.jsonl"
    if now < end and snaps.exists():
        return Check(name, WARN,
                     "not running - games of the day get no bet365 before the "
                     "start and leave the paper test (start paper_bb_handicap.py "
                     f"--capture --date {date} --loop)")
    return Check(name, OK, "not running; nothing left to capture")


def bridge_check(run: Path) -> Check:
    path = run / fs.FIXTURE_STATUS_FILE
    seen = "no FIXTURE_CHECK on record for the day"
    if path.exists():
        try:
            doc = _json(path)
            events = doc.get("events") or {}
            unverified = sum(1 for e in events.values()
                             if e.get("status") == fs.UNVERIFIED)
            seen = (f"last FIXTURE_CHECK {doc.get('checked_at_utc')}: "
                    f"{len(events) - unverified} read through it, "
                    f"{unverified} UNVERIFIED")
        except ValueError:
            seen = f"{path.name} unreadable"
    return Check("bridge", NOT_CHECKED,
                 f"no network here and no stored check result (check_bridge.py "
                 f"writes none) - {seen}")


def backfill_check(runs: Path, now: datetime,
                   chunk: int = 1 << 16) -> Check:
    """A backfill driver that logged STOP in the last 12 h and was not
    started again in that log since (tail of each runs/sofa/backfill/*.log)."""
    stops: list[tuple[datetime, str, str]] = []
    restarted = 0
    for path in sorted((runs / "backfill").glob("*.log")):
        try:
            with path.open("rb") as f:
                f.seek(max(0, path.stat().st_size - chunk))
                tail = f.read().decode("utf-8", errors="replace")
        except OSError:
            continue
        last: tuple[datetime, str, str] | None = None
        for line in tail.splitlines():
            m = _DRIVER_LINE.match(line)
            if not m:
                continue
            t = _utc(m.group(1))
            if m.group(2).startswith("driver start"):
                restarted += last is not None
                last = None
            elif timedelta(0) <= now - t <= BACKFILL_STOP_WINDOW:
                last = (t, path.name, m.group(2))
        if last is not None:
            stops.append(last)
    if not stops:
        return Check("backfill", OK, "no driver left stopped by a STOP in the "
                     "last 12 h" + (f" ({restarted} restarted)" if restarted else ""))
    t, name, msg = max(stops)
    return Check("backfill", WARN,
                 f"{len(stops)} driver log(s) end in a STOP; last {name} {_z(t)} "
                 f"({_age(now, t)} ago): {msg[:160]}")


def ledger_check(runs: Path, date: str) -> Check:
    path = runs / "ledger" / "results.jsonl"
    if not path.exists():
        return Check("ledger", WARN, f"no {path}")
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            return Check("ledger", BROKEN, f"{path}: unreadable line")
    mism: dict[str, int] = {}
    for r in rows:
        n = int((r.get("outcomes") or {}).get("MISMATCH", 0))
        if n:
            key = f"{r['date']} {r['variant']}"
            mism[key] = mism.get(key, 0) + n
    prev = (datetime.fromisoformat(date) - timedelta(days=1)).strftime("%Y-%m-%d")
    recorded = sorted(r["variant"] for r in rows if r.get("date") == prev)
    detail = (f"{len(rows)} rows; MISMATCH {sum(mism.values())}"
              + (f" ({', '.join(f'{k}: {n}' for k, n in sorted(mism.items()))})"
                 if mism else "")
              + f"; D-1 {prev}: "
              + (f"{len(recorded)} variant(s) recorded" if recorded
                 else "NOT recorded"))
    if mism:
        return Check("ledger", BROKEN, detail)
    return Check("ledger", OK if recorded else WARN, detail)


def clv_coverage(runs: Path, date: str, now: datetime) -> dict[str, Any]:
    """Printed official legs (football / tennis singles and builder legs, as
    capture_closing reads them) whose closing window has passed, and how many
    of them have a usable close (audit_clv.closing_rows)."""
    run = runs / date
    closing = run / "closing.jsonl"
    if not (run / "02_fixtures.json").exists():
        return {"date": date, "built": False, "closing_file": closing.exists()}
    legs = [(v, leg) for v, leg in printed_legs(run) if v.startswith("official")]
    past = {(v, leg_key(leg)) for v, leg in legs
            if minutes_to(leg["kickoff_utc"], now) < CLOSE_MIN_MINUTES}
    closed = {(r.variant, r.leg) for r in closing_rows(runs, date)}
    # A one-sided rung (score-market OVER-only rungs, player props) is priced
    # at the close with no partner: there is nothing to devig, so it never
    # has a usable close and is not a capture hole (10-27: 854 of 886).
    one_sided = (past - closed) & one_sided_closes(closing)
    return {"date": date, "built": True, "closing_file": closing.exists(),
            "printed": len({(v, leg_key(leg)) for v, leg in legs}),
            "past_window": len(past - one_sided), "with_close": len(past & closed),
            "one_sided": len(one_sided)}


def one_sided_closes(closing: Path) -> set[tuple[str, str]]:
    """(variant, leg key) of closing.jsonl legs priced inside the window and
    never with a partner price."""
    priced: set[tuple[str, str]] = set()
    paired: set[tuple[str, str]] = set()
    if not closing.exists():
        return priced
    for line in closing.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if (not is_close(rec.get("minutes_before")) or rec.get("missing")
                or rec.get("error") or rec.get("odds_close") is None):
            continue
        key = (rec["variant"], rec["leg_key"])
        priced.add(key)
        if rec.get("partner_close") is not None:
            paired.add(key)
    return priced - paired


def clv_check(runs: Path, date: str, now: datetime) -> Check:
    c = clv_coverage(runs, date, now)
    if not c["built"]:
        return Check("clv", WARN, "day not built (no 02_fixtures.json)")
    detail = (f"{c['with_close']}/{c['past_window']} printed official legs past their "
              f"window have a close ({c['printed']} printed"
              + (f"; {c['one_sided']} one-sided, no devig" if c["one_sided"] else "")
              + "); closing.jsonl "
              + ("present" if c["closing_file"] else "ABSENT"))
    if c["past_window"] and not c["closing_file"]:
        return Check("clv", BROKEN, detail)
    if c["past_window"] and c["with_close"] < c["past_window"]:
        return Check("clv", WARN, detail)
    return Check("clv", OK, detail)


def coupon_check(run: Path, now: datetime) -> Check:
    eleven = run / "11_coupon.json"
    stats_only_day = run.name >= STATS_ONLY_DATE
    stale = coupon_older_than_sources(run) or confidence_older_than_sheet(
        run, "08_confidence.json")
    if stale:
        return Check("coupon", BROKEN, stale)
    if not eleven.exists():
        if stats_only_day:
            return Check("coupon", WARN, "11_coupon.json absent")
        return Check("coupon", OK,
                     "a day before the stats-only epoch: 08_confidence.json")
    try:
        doc = _json(eleven)
    except ValueError as exc:
        return Check("coupon", BROKEN, f"11_coupon.json unreadable: {exc}")
    created = doc.get("created_at_utc")
    age = f" ({_age(now, _utc(created))} ago)" if created else ""
    built = ", ".join(f"{k} {v}" for k, v in (doc.get("built_from") or {}).items())
    pdf = run / f"KUPON_{run.name}.pdf"
    if pdf.exists() and pdf.stat().st_mtime < eleven.stat().st_mtime:
        return Check("coupon", BROKEN,
                     f"KUPON_{run.name}.pdf is older than 11_coupon.json - re-render")
    return Check("coupon", OK if pdf.exists() else WARN,
                 f"11_coupon.json {created}{age}, not older than its sources ({built})"
                 + ("" if pdf.exists() else f"; KUPON_{run.name}.pdf absent"))


def icloud_check(runs: Path, date: str) -> Check:
    dest, diffs = icloud_differences(runs, date)
    if dest is None:
        return Check("icloud", NOT_CHECKED, "no iCloud copy for this runs dir")
    if not (runs / date / f"KUPON_{date}.pdf").exists():
        return Check("icloud", NOT_CHECKED, f"KUPON_{date}.pdf not rendered yet")
    if diffs:
        # the html script renders the view and copies both files; the PDF
        # script run by hand is a print (harness audit 2026-12-01)
        return Check("icloud", WARN, f"{dest}: {', '.join(diffs)} - "
                     f"re-copy (build_coupon_html.py --date {date})")
    return Check("icloud", OK, f"{dest}: pdf + html equal to the local render")


def line_evidence_check(date: str, path: Path | None = None) -> Check:
    path = path if path is not None else config_path("sofa_superbet_line_evidence.json")
    try:
        fitted = json.loads(path.read_text(encoding="utf-8")).get("fitted_from") or {}
    except (OSError, ValueError) as exc:
        return Check("line_evidence", WARN, f"{path.name} unreadable: {exc}")
    before = str(fitted.get("before") or "")
    at = str(fitted.get("fitted_at_utc") or "?")
    if before == date:
        return Check("line_evidence", OK, f"fitted for {date} at {at}")
    if before > date:
        return Check("line_evidence", NOT_CHECKED,
                     f"refitted since for {before} (at {at})")
    return Check("line_evidence", WARN,
                 f"fitted for {before or '?'} (at {at}), not for {date} - "
                 f"refresh_line_evidence.py --before {date} before CONFIDENCE")


def settleability_check(date: str, config: Path | None = None) -> Check:
    if date < epochs.SETTLEABILITY_DAILY_DATE:
        return Check("settleability", NOT_CHECKED,
                     f"daily fit from {epochs.SETTLEABILITY_DAILY_DATE}")
    read = settleability_path_for(date, config)
    if read.name == f"sofa_settleability.{date}.json":
        return Check("settleability", OK, f"{read.name}")
    return Check("settleability", WARN,
                 f"no fit for {date}; the day reads {read.name} - "
                 f"fit_settleability.py --before {date} --dated before the build")


# The share of the day's football fixtures already started at the first print
# above which the day began too late (operator 2026-11-29: a 12:31Z start
# lost 13,987 legs, Everton - Liverpool among them). First prints of
# 10-27..11-28: 2-17% on a day started 06:39-09:20Z, 26% / 46% on the
# 10:41Z / 13:44Z starts; 11-29 (14:37Z) 73%.
LATE_START_SHARE = 0.20
# with no build yet, a day still unbuilt at this UTC hour is a WARN
LATE_START_NO_BUILD_HOUR = 8


def _print_times(run: Path) -> list[datetime]:
    out = []
    for p in (run / "printed").glob("*.json") if (run / "printed").is_dir() else []:
        try:
            out.append(datetime.strptime(p.stem[:15], "%Y%m%dT%H%M%S").replace(
                tzinfo=UTC))
        except ValueError:
            continue
    return sorted(out)


def start_check(run: Path, now: datetime) -> Check:
    """Did the day start before its football? The share of 02_fixtures.json's
    football fixtures that had started at the first print (printed/<ts>.json),
    or by now while nothing is printed."""
    try:
        fixtures = [f for f in _json(run / "02_fixtures.json")
                    if f.get("sport") == "football" and f.get("kickoff_utc")]
    except (OSError, ValueError):
        fixtures = None
    if fixtures is None:
        if (run.name == now.strftime("%Y-%m-%d")
                and now.hour >= LATE_START_NO_BUILD_HOUR):
            return Check("start", WARN,
                         f"no 02_fixtures.json at {_z(now)} - the day is not built; "
                         "start /sofa-day before the afternoon football")
        return Check("start", NOT_CHECKED, "no 02_fixtures.json")
    if not fixtures:
        return Check("start", NOT_CHECKED, "no football fixtures")
    prints = _print_times(run)
    at = prints[0] if prints else now
    started = sum(1 for f in fixtures if _utc(str(f["kickoff_utc"])) <= at)
    share = started / len(fixtures)
    what = f"first print {_z(at)}" if prints else f"nothing printed yet ({_z(now)})"
    detail = (f"{what}: {started} of {len(fixtures)} football fixtures "
              f"({share:.0%}) had started")
    if share > LATE_START_SHARE:
        return Check("start", WARN, detail + f" - above {LATE_START_SHARE:.0%}: "
                     "the day started too late (sofa-day before ~07:00Z)")
    return Check("start", OK, detail)


def fixtures_check(run: Path) -> Check:
    status = fs.load(run)
    if not status:
        return Check("fixtures", WARN, "no fixture_status.json (FIXTURE_CHECK not run)")
    unverified = sorted(e for e, v in status.items()
                        if v.get("status") == fs.UNVERIFIED)
    detail = f"{len(status)} checked, UNVERIFIED {len(unverified)}" + (
        f" ({', '.join(str(e) for e in unverified[:10])})" if unverified else "")
    return Check("fixtures", WARN if unverified else OK, detail)


# SPORT_IDENTITY's identified share below which a day is a WARN (A6), once a
# sport has IDENTITY_MIN_EVENTS countable events. Measured on the
# sport_fixtures.json of 10-06..10-12: hockey 91-97%, basketball 81-96%,
# CS2 52-90% (its DUPLICATE_SUPERBET_TEAM 1x1 refusals left out),
# volleyball 29-58% - each limit sits under the lowest healthy day.
IDENTITY_MIN_SHARE = {"hockey": 0.85, "basketball": 0.75, "cs2": 0.45,
                      "volleyball": 0.25}
IDENTITY_MIN_EVENTS = 10
# sport_identity.py's names (not imported: the report stays light)
_BRIDGE_ABORTED = "BRIDGE_ABORTED"
_DUPLICATE_TEAM = "DUPLICATE_SUPERBET_TEAM"
_IDENTIFIED = "IDENTIFIED"


def identity_check(run: Path) -> Check:
    """sport_fixtures.json: a bridge-aborted identity run, or a sport whose
    identified share fell below its measured floor."""
    path = run / "sport_fixtures.json"
    if not path.exists():
        return Check("identity", WARN,
                     "no sport_fixtures.json (SPORT_IDENTITY not run)")
    try:
        records = _json(path).get("fixtures") or []
    except (OSError, ValueError, AttributeError) as exc:
        return Check("identity", WARN, f"sport_fixtures.json unreadable: {exc}")
    aborted: dict[str, int] = {}
    counted: dict[str, int] = {}
    identified: dict[str, int] = {}
    for r in records:
        if not isinstance(r, dict):
            continue
        sport = str(r.get("sport") or "?")
        if _BRIDGE_ABORTED in (r.get("reason"), r.get("status")):
            aborted[sport] = aborted.get(sport, 0) + 1
        if sport == "cs2" and r.get("status") == _DUPLICATE_TEAM:
            continue  # the board's 1x1 loop: never identifiable, not a miss
        counted[sport] = counted.get(sport, 0) + 1
        if r.get("status") == _IDENTIFIED:
            identified[sport] = identified.get(sport, 0) + 1
    problems: list[str] = []
    parts: list[str] = []
    for sport in sorted(counted):
        n, ok = counted[sport], identified.get(sport, 0)
        floor = IDENTITY_MIN_SHARE.get(sport)
        parts.append(f"{sport} {ok}/{n} ({ok / n:.0%})")
        if floor is not None and n >= IDENTITY_MIN_EVENTS and ok / n < floor:
            problems.append(f"{sport} below {floor:.0%}")
    if aborted:
        problems.append("BRIDGE_ABORTED " + ", ".join(
            f"{sp} {k}" for sp, k in sorted(aborted.items())))
    detail = "; ".join(parts) or "no sport events"
    if problems:
        detail += " - " + "; ".join(problems)
    return Check("identity", WARN if problems else OK, detail)


# Below this share of D-1's pinned hockey / basketball / volleyball games
# finished in the history the score model has not seen yesterday
# (2026-10-12: 0-30% for a week; refresh_sport_history.py).
MIN_HISTORY_SHARE = 0.80


def history_check(runs: Path, date: str, db_path: str | None) -> Check:
    """D-1's pinned sport games present as finished in the sports' history."""
    if not db_path or not Path(db_path).exists():
        return Check("sport_history", NOT_CHECKED, "no database")
    import sqlite3

    from bet.sofa import sport_history as sh

    prev = (datetime.fromisoformat(date) - timedelta(days=1)).strftime("%Y-%m-%d")
    ids: set[int] = set()
    for sport in sh.SLUGS:
        ids |= set(sh.pinned_ids(runs, sport, [prev]))
    if not ids:
        return Check("sport_history", NOT_CHECKED, f"{prev}: no pinned sport game")
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        done, asked = sh.coverage(con, ids)
    finally:
        con.close()
    share = done / asked
    detail = (f"{prev}: {done}/{asked} pinned games finished in the history "
              f"({share:.0%}); below {MIN_HISTORY_SHARE:.0%} run "
              "refresh_sport_history.py")
    return Check("sport_history", OK if share >= MIN_HISTORY_SHARE else WARN, detail)


def checks(runs: Path, date: str, now: datetime,
           command_of: Callable[[int], str] = _command_of,
           db_path: str | None = None) -> list[Check]:
    run = runs / date
    return [
        offer_check(run, now),
        *sport_checks(runs, date, now),
        *loop_checks(runs, date, now, command_of),
        bridge_check(run),
        backfill_check(runs, now),
        ledger_check(runs, date),
        clv_check(runs, date, now),
        coupon_check(run, now),
        start_check(run, now),
        icloud_check(runs, date),
        settleability_check(date),
        line_evidence_check(date),
        fixtures_check(run),
        identity_check(run),
        history_check(runs, date, db_path),
    ]


def _days(a: str, b: str) -> list[str]:
    d0, d1 = datetime.fromisoformat(a), datetime.fromisoformat(b)
    return [(d0 + timedelta(days=i)).strftime("%Y-%m-%d")
            for i in range((d1 - d0).days + 1)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--date", required=True)
    ap.add_argument("--clv-from", default=None,
                    help="also list CLV completeness per day from this date to --date")
    ap.add_argument("--runs-dir", default=os.environ.get("SOFA_RUNS_DIR", "runs/sofa"))
    ap.add_argument("--now", default=None, help="the clock (ISO UTC); default now")
    args = ap.parse_args()
    runs = Path(args.runs_dir)
    now = _utc(args.now) if args.now else timeutil.now()
    print(f"# day status {args.date} at {_z(now)} (read-only, no network)")
    found = checks(runs, args.date, now,
                   db_path=SofaConfig.from_env().db_path)
    for c in found:
        print(f"{c.status:<11} {c.name:<22} {c.detail}")
    if args.clv_from:
        print(f"\n# CLV completeness {args.clv_from}..{args.date} (official, F5.2)")
        print("| day | closing.jsonl | printed | past window | with close |")
        print("|---|---|---|---|---|")
        days_with = days_built = 0
        for d in _days(args.clv_from, args.date):
            cov = clv_coverage(runs, d, now)
            if not cov["built"]:
                print(f"| {d} | {'yes' if cov['closing_file'] else 'no'} | - | - | - |")
                continue
            days_built += 1
            days_with += int(cov["closing_file"])
            print(f"| {d} | {'yes' if cov['closing_file'] else 'NO'} | "
                  f"{cov['printed']} | {cov['past_window']} | {cov['with_close']} |")
        print(f"\ndays with closing.jsonl: {days_with}/{days_built} built days")
    worst = max((RANK[c.status] for c in found), default=0)
    print(f"\nverdict: {['OK', 'WARN', 'BROKEN'][worst]}")
    return worst


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - a crash is BROKEN
        print(f"FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(2)
