"""The "Rynki statystyczne" section of KUPON_<d>.html: football statistics
markets (cards, corners, shots, fouls) at 1.60-2.60 whose statistics' p beats
the price by more than 5 pp.

Operator 2026-11-29: the coupon is goals-heavy and thin on statistics
markets - "chcę na bazie analiz takie perełki". The 0.70 confidence floor
bars almost every leg at 1.60-2.60 (1/odds 0.38-0.63), so the printed coupon
can never hold them. This section shows them beside the coupon with their
evidence (the dossier's matchup, referee, head-to-head cards, style, the
analysts' read) and is judged forward by T-STAT-SECTION-FORWARD.

**Display only.** It prints nothing on the coupon, gates nothing, moves no
confidence and is read by no stage: `11_coupon.json`, the PDF's legs and the
ledger are what they are without it. Not a coupon: no stake, no combined
price. Measured before the start (scripts/sofa/measure_stat_section.py,
settled football rows before the tax): such rows lose about what
`MEASURED_ROI_PCT` says - **there is no edge over the price** and the page says
so.

The record (`stat_section.json`, written by COUPON_ASSEMBLY from
`08_refusals.json`, epochs.STAT_SECTION_FROM_UTC) is append-only per key: a
row enters the first time a build sees it qualify before its start and keeps
that build's odds / p (the forward test reads that snapshot, never a later
price); a row that stops qualifying stays listed, marked `still: false`.
The control group - the same families and price band with p <= 1/odds - is
recorded the same way (never shown as legs) so the test can compare.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bet.sofa import priced_rows
from bet.sofa.superbet_names import Sides, names

RULE = "stat_section_v1"
FILE = "stat_section.json"

# Frozen 2026-11-29 (pre-registration docs/sofa/evidence/
# sekcja_statystyczna_prereg_2026-11-29.md); never tuned on forward data.
MIN_ODDS = 1.60
MAX_ODDS = 2.60
MIN_GAP = 0.05  # p - 1/odds strictly above this
FAMILIES = ("cards", "corners", "shots", "fouls")
# rows that cannot be bet now or cannot be graded - never in either group
EXCLUDED_REASONS = frozenset({
    "KICKED_OFF", "NO_PRICE", "STALE_PRICE", "NO_FETCHED_AT",
    "FIXTURE_NOT_AS_SCHEDULED", "NOT_SETTLEABLE", "NO_FIXTURE",
    "ALREADY_PRINTED_PREV_DAY",
})

# The measurement the page quotes (filled from the pre-registration run).
MEASURED_ROI_PCT = -3.2
MEASURED_ROI_CI_PCT = (-5.1, -1.3)
MEASURED_ROI_AFTER_TAX_PCT = -14.8
MEASURED_WINDOW = "09-18..11-28"
TAX = 0.12


def family(market: str | None) -> str | None:
    """cards / corners / shots / fouls for a team or match statistics market,
    None otherwise (goals, results, player props, saves, offsides ...).
    `shots` includes shots on target."""
    m = str(market or "")
    if m.startswith("player_"):
        return None
    for prefix in ("most_", "handicap_", "both_over_"):
        if m.startswith(prefix):
            m = m[len(prefix):]
            break
    if m.startswith("cards_points"):
        return "cards"
    for fam in ("corners", "shots", "fouls"):
        if m == fam or m.startswith(fam + "_"):
            return fam
    return None


def group_of(odds: Any, p: Any, market: Any) -> str | None:
    """"section" (p - 1/odds > MIN_GAP), "control" (p <= 1/odds) or None
    (out of the families / band, or between the two)."""
    if family(market) is None:
        return None
    try:
        o = float(odds)
        q = float(p)
    except (TypeError, ValueError):
        return None
    if not MIN_ODDS <= o <= MAX_ODDS:
        return None
    gap = round(q - 1.0 / o, 9)  # 0.55 - 1/2.0 is 0.05000000000000004
    if gap > MIN_GAP:
        return "section"
    if gap <= 0.0:
        return "control"
    return None


def row_key(row: Mapping[str, Any]) -> str:
    """event|market|subject|line|direction - the settled row's unique key."""
    line = row.get("line")
    ln = "" if line is None else f"{float(line):g}"
    return "|".join((str(row.get("sofascore_event_id")), str(row.get("market")),
                     str(row.get("subject") or ""), ln,
                     str(row.get("direction") or "")))


def _start(row: Mapping[str, Any]) -> datetime | None:
    raw = row.get("kickoff_utc")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None


def qualifying(rows: Iterable[Mapping[str, Any]], at: datetime,
               sides: Mapping[int, Sides] | None = None) -> list[dict[str, Any]]:
    """Football refusal-record rows (priced_rows.rows_as_dicts) in either
    group, not started at `at`; each named in Superbet's words when
    `sides` (superbet_names.board_sides) knows the match."""
    out: list[dict[str, Any]] = []
    for r in rows:
        if r.get("sport") != "football" or r.get("reason") in EXCLUDED_REASONS:
            continue
        g = group_of(r.get("odds"), r.get("p"), r.get("market"))
        if g is None:
            continue
        ko = _start(r)
        if ko is None or ko <= at:
            continue
        o = float(r["odds"])
        q = float(r["p"])
        eid = r.get("sofascore_event_id")
        got = names({"sport": "football", "sofascore_event_id": eid,
                     "match": r.get("match") or "", "market": r.get("market"),
                     "subject": r.get("subject") or "", "line": r.get("line"),
                     "direction": r.get("direction")},
                    (sides or {}).get(eid) if isinstance(eid, int) else None)
        out.append({
            "key": row_key(r), "group": g, "family": family(r.get("market")),
            "sofascore_event_id": r.get("sofascore_event_id"),
            "match": r.get("match") or "", "competition": r.get("competition") or "",
            "kickoff_utc": r.get("kickoff_utc"), "market": r.get("market"),
            "subject": r.get("subject") or "", "line": r.get("line"),
            "direction": r.get("direction"), "odds": o, "p": round(q, 4),
            "gap": round(q - 1.0 / o, 4), "confidence": r.get("confidence"),
            "reason": r.get("reason"),
            "superbet_market": got[0] if got else None,
            "superbet_selection": got[1] if got else None,
        })
    return out


def load(run: Path) -> dict[str, Any] | None:
    try:
        doc = json.loads((run / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def merge(prior: Mapping[str, Any] | None, now_rows: list[dict[str, Any]],
          at: datetime, day: str) -> dict[str, Any]:
    """The record after one build: earlier entries kept as first seen (only
    `still` / `last_seen_utc` move), new keys appended with this build's
    snapshot. Pure."""
    stamp = at.astimezone(UTC).isoformat().replace("+00:00", "Z")
    entries: dict[str, dict[str, Any]] = {}
    for e in (prior or {}).get("rows") or []:
        if isinstance(e, dict) and e.get("key"):
            entries[str(e["key"])] = dict(e)
    seen = set()
    for r in now_rows:
        seen.add(r["key"])
        old = entries.get(r["key"])
        if old is None:
            entries[r["key"]] = {**r, "first_seen_utc": stamp,
                                 "last_seen_utc": stamp, "still": True}
        else:
            old["last_seen_utc"] = stamp
            old["still"] = True
            # the price now, display only (the test reads the first snapshot)
            old["odds_now"] = r["odds"]
            old["p_now"] = r["p"]
    for k, e in entries.items():
        if k in seen:
            continue
        ko = _start(e)
        # a started row is frozen as it was; an open one dropped out
        if ko is not None and ko > at:
            e["still"] = False
    rows = sorted(entries.values(),
                  key=lambda e: (str(e.get("kickoff_utc")), str(e.get("match")),
                                 e["group"], -float(e.get("gap") or 0.0)))
    return {
        "rule": RULE, "date": day, "updated_at_utc": stamp,
        "note": ("display only - not the coupon; read by KUPON html and "
                 "measure_stat_section.py, never by a gate"),
        "frozen": {"min_odds": MIN_ODDS, "max_odds": MAX_ODDS,
                   "min_gap": MIN_GAP, "families": list(FAMILIES)},
        "measured": {"roi_pct": MEASURED_ROI_PCT,
                     "roi_ci_pct": list(MEASURED_ROI_CI_PCT),
                     "roi_after_tax_pct": MEASURED_ROI_AFTER_TAX_PCT,
                     "window": MEASURED_WINDOW, "before_tax": True},
        "rows": rows,
    }


def record(run: Path, day: str, at: datetime,
           sides: Mapping[int, Sides] | None = None) -> dict[str, Any] | None:
    """Update runs/sofa/<d>/stat_section.json from the day's 08_refusals.json
    (None when the record is absent). Written aside and moved into place."""
    doc = priced_rows.load(run / priced_rows.FILE)
    if doc is None:
        return None
    rows = qualifying(priced_rows.rows_as_dicts(doc), at, sides)
    out = merge(load(run), rows, at, day)
    tmp = run / (FILE + ".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=0) + "\n",
                   encoding="utf-8")
    os.replace(tmp, run / FILE)
    return out


def shown(doc: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """The section's legs as the page lists them (control rows never)."""
    return [r for r in (doc or {}).get("rows") or []
            if r.get("group") == "section"]


def caption() -> str:
    lo, hi = MEASURED_ROI_CI_PCT
    return (f"Mierzona strata ok. {MEASURED_ROI_PCT:+.1f}% przed podatkiem "
            f"[{lo:+.1f}; {hi:+.1f}], po podatku 12% ok. "
            f"{MEASURED_ROI_AFTER_TAX_PCT:+.1f}% (rozliczone wiersze "
            f"{MEASURED_WINDOW}). Przewagi nad ceną nie ma.")
