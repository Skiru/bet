"""Every priced row of a day and what the confidence stage did with it.

The operator (2026-10-21): "you compute markets but don't show them - why
compute them?". CONFIDENCE and SPORT_CONFIDENCE refused thousands of rows a
day and kept only a count per reason; this records the reason per row:

    08_refusals.json         football / tennis - one row per 05_sheet.json row
                             (CONFIDENCE, scripts/sofa/run_confidence.py)
    08_refusals_sports.json  hockey / basketball / volleyball / CS2 - one row per
                             priced Superbet side SPORT_CONFIDENCE read
                             (scripts/sofa/run_sport_confidence.py)

Both have the same compact shape: `events` (match, start, sport) and `rows`,
arrays in the order of `COLUMNS`. `reason` None = the row passed every gate
of its stage and became a leg (whether it then printed is COUPON_ASSEMBLY's
and the page's question, read from 11_coupon.json). `p` is the statistics'
probability (football / tennis `p_central`, a sport's model p), `confidence`
the calibrated number where the stage got that far.

**Display only.** The coupon page (bet.sofa.coupon_html, "Wszystkie wyceny")
reads these files; no gate, no stage and no grader does. Recording a row
changes no leg: the counts the stages published before (`refused`) are the
same numbers, kept by the same call.

Both files are rewritten by every build, so a build after a game's start
(the evening rebuild, a loop) leaves its rows KICKED_OFF without p / odds.
The pre-start record beside the sports file keeps them (2026-12-11, for the
paper test T-BB-PROP-BLEND-FORWARD):

    08_refusals_sports_prestart.json  per row key the last version taken by a
                             build whose clock was before the event's start
                             and that carried p and odds; an event not yet
                             started is replaced by each such build, a started
                             one is frozen (`record_prestart`; COLUMNS plus
                             `taken_at_utc`, the clock of the build that took
                             the row)

It is written by SPORT_CONFIDENCE after the sports file, read by no stage,
gate, page or grader (only the paper test's evaluation script), and a
failure to write it is a WARN, never a stage failure.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, MutableMapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bet.sofa.atomic import write_atomic

FILE = "08_refusals.json"
SPORTS_FILE = "08_refusals_sports.json"
PRESTART_SPORTS_FILE = "08_refusals_sports_prestart.json"
COLUMNS = ("event", "market", "market_id", "period", "subject", "line",
           "direction", "odds", "p", "confidence", "reason")
PRESTART_COLUMNS = (*COLUMNS, "taken_at_utc")
EVENT_FIELDS = ("sport", "sofascore_event_id", "superbet_event_id", "match",
                "competition", "kickoff_utc")
NOTE = ("display only - read by the coupon page (bet.sofa.coupon_html), "
        "never by a gate; reason null = the row passed every gate of its stage")
PRESTART_NOTE = (
    "paper-test record (T-BB-PROP-BLEND-FORWARD), read by no stage, gate or "
    "page: per row the last version a build took before the event's start "
    "with p and odds (taken_at_utc = that build's clock); a started event's "
    "rows are frozen")


def _round(value: Any, digits: int = 4) -> float | None:
    try:
        return None if value is None else round(float(value), digits)
    except (TypeError, ValueError):
        return None


class RefusalRecord:
    """The rows of one stage run, each with the reason it stopped at.

    `counts` (optional): the stage's own counter, incremented by `refuse` -
    the one call that counts and records, so the two cannot disagree.
    `start` opens a row, `odds` / `confidence` update it as the stage learns
    them, `refuse` / `passed` close it."""

    def __init__(self, counts: MutableMapping[str, int] | None = None) -> None:
        self.counts = counts
        self.events: list[dict[str, Any]] = []
        self._event_index: dict[tuple[Any, ...], int] = {}
        self.rows: list[list[Any]] = []
        self._row: list[Any] | None = None
        self.odds: float | None = None
        self.confidence: float | None = None
        self._p: float | None = None

    def event(self, key: tuple[Any, ...], info: Mapping[str, Any]) -> int:
        """The index of an event in `events` (added on first sight)."""
        idx = self._event_index.get(key)
        if idx is None:
            idx = len(self.events)
            self._event_index[key] = idx
            self.events.append({k: info.get(k) for k in EVENT_FIELDS})
        return idx

    def start(self, event: int, market: str, market_id: int | None,
              period: int | None, subject: str, line: Any, direction: str,
              odds: Any, p: Any) -> None:
        self._row = [event, market, market_id, period, subject or "",
                     None if line is None else float(line), direction]
        self.odds = None if odds is None else float(odds)
        self.confidence = None
        self._p = _round(p)

    def _close(self, reason: str | None) -> None:
        if self._row is None:
            return
        self.rows.append([*self._row, self.odds, self._p,
                          _round(self.confidence), reason])
        self._row = None

    def refuse(self, reason: str) -> None:
        """Count the refusal (the stage's counter) and record the open row."""
        if self.counts is not None:
            self.counts[reason] = self.counts.get(reason, 0) + 1
        self._close(reason)

    def passed(self, note: str | None = None) -> None:
        """The open row became a leg; `note`: why it still cannot print as a
        single (a ladder too dear), None when nothing in this stage stops it."""
        self._close(note)

    def doc(self, date: str, created_at_utc: str, stage: str) -> dict[str, Any]:
        return {"date": date, "created_at_utc": created_at_utc, "stage": stage,
                "note": NOTE, "columns": list(COLUMNS), "events": self.events,
                "rows": self.rows}


def dumps(doc: Mapping[str, Any]) -> str:
    """One row per line: compact, and a diff still reads row by row."""
    head = {k: v for k, v in doc.items() if k not in ("events", "rows")}
    parts = [json.dumps(head, ensure_ascii=False)[:-1]]
    for key in ("events", "rows"):
        items = doc.get(key) or []
        body = ",\n".join(json.dumps(x, ensure_ascii=False, separators=(",", ":"))
                          for x in items)
        parts.append(f',\n"{key}":[\n{body}\n]')
    return "".join(parts) + "}\n"


def load(path: Path) -> dict[str, Any] | None:
    """A refusal file, or None when absent / unreadable (a day built before
    the record existed)."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("columns") != list(COLUMNS):
        return None
    return doc


def rows_as_dicts(doc: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The rows as dicts with their event's fields (tests, the page). A
    record's own `columns` name them (the pre-start record adds one)."""
    events = doc.get("events") or []
    columns = tuple(doc.get("columns") or COLUMNS)
    out = []
    for raw in doc.get("rows") or []:
        row = dict(zip(columns, raw, strict=True))
        out.append({**events[int(row["event"])], **row})
    return out


# --- the pre-start record (08_refusals_sports_prestart.json) ----------------

EventKey = tuple[str, str]
RowKey = tuple[str, str, str, Any, Any, str, float | None, str]


def _iso(at: datetime) -> str:
    return at.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _when(raw: Any) -> datetime | None:
    try:
        got = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return got if got.tzinfo is not None else got.replace(tzinfo=UTC)


def _event_key(event: Mapping[str, Any]) -> EventKey | None:
    sb = event.get("superbet_event_id")
    return None if sb in (None, "") else (str(event.get("sport") or ""), str(sb))


def _row_key(ek: EventKey, row: Mapping[str, Any]) -> RowKey:
    return (*ek, str(row.get("market") or ""), row.get("market_id"),
            row.get("period"), str(row.get("subject") or ""),
            _round(row.get("line")), str(row.get("direction") or ""))


def load_prestart(path: Path) -> dict[str, Any] | None:
    """The pre-start record, or None when absent / unreadable / not one."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("columns") != list(PRESTART_COLUMNS):
        return None
    return doc


def merge_prestart(prior: Mapping[str, Any] | None, current: Mapping[str, Any],
                   at: datetime, date: str) -> dict[str, Any]:
    """The pre-start record after one build (pure). `current`: the build's
    refusal record (RefusalRecord.doc), `at`: its clock.

    An event has started for this build when `at` >= its kickoff (the one the
    record holds, else this build's): its rows are frozen - never replaced,
    never added. Otherwise each row of this build with p and odds replaces the
    one under its key (taken_at_utc = `at`), and the event's fields become
    this build's; a key this build does not carry with p and odds keeps its
    earlier version. One event per (sport, superbet_event_id)."""
    events: dict[EventKey, dict[str, Any]] = {}
    rows: dict[RowKey, tuple[EventKey, list[Any]]] = {}
    if prior is not None and prior.get("columns") == list(PRESTART_COLUMNS):
        old_events = prior.get("events") or []
        for raw in prior.get("rows") or []:
            ev = old_events[int(raw[0])]
            ek = _event_key(ev)
            if ek is None:
                continue
            events.setdefault(ek, dict(ev))
            row = dict(zip(PRESTART_COLUMNS, raw, strict=True))
            rows[_row_key(ek, row)] = (ek, list(raw[1:]))
    taken = _iso(at)
    for row in rows_as_dicts(current):
        if row.get("p") is None or not row.get("odds"):
            continue
        ek = _event_key(row)
        if ek is None:
            continue
        kickoff = _when((events.get(ek) or row).get("kickoff_utc"))
        if kickoff is None or at >= kickoff:
            continue  # started (or no start to tell): frozen as it was
        events[ek] = {k: row.get(k) for k in EVENT_FIELDS}
        rows[_row_key(ek, row)] = (ek, [row.get(c) for c in COLUMNS[1:]] + [taken])
    index = {ek: i for i, ek in enumerate(events)}
    return {"date": date, "created_at_utc": taken,
            "stage": "SPORT_CONFIDENCE (pre-start)", "note": PRESTART_NOTE,
            "columns": list(PRESTART_COLUMNS), "events": list(events.values()),
            "rows": [[index[ek], *values] for ek, values in rows.values()]}


def record_prestart(run: Path, current: Mapping[str, Any], at: datetime,
                    date: str) -> str | None:
    """Update `run`/08_refusals_sports_prestart.json from this build's sports
    record (atomic). None when written, else the WARN line - a failure here is
    never the stage's failure."""
    path = run / PRESTART_SPORTS_FILE
    try:
        prior = load_prestart(path)
        if prior is None and path.exists():
            # never replace frozen rows by a fresh record: left as it is
            return f"WARN {PRESTART_SPORTS_FILE}: unreadable - not updated"
        doc = merge_prestart(prior, current, at, date)
        write_atomic(path, dumps(doc))
    except Exception as exc:  # noqa: BLE001 - a paper-test record, never a failure
        return f"WARN {PRESTART_SPORTS_FILE}: {type(exc).__name__}: {exc}"
    return None
