"""KUPON_<d>.html - the coupon's legs as a page the operator can filter.

The PDF (`scripts/sofa/build_coupon_pdf.py`) is the coupon and keeps its order
(confidence, then start). This is the same legs from the same
`11_coupon.json`, in one self-contained file (data inlined, plain JavaScript,
no server, no network) with filters - a time window, minimum confidence, sport,
competition, market, odds, minimum x - and sortable columns. One page, no
tabs: every match is one collapsible block holding its coupon legs, its Bet
Builder, its "Rynki statystyczne" legs (bet.sofa.stat_section_view, not on
the coupon) and a fold with every row the day priced for it
(bet.sofa.priced_view). Every leg's
figure is a field of the artifact (the operator 2026-10-31 removed the
families' record and its "rodzina na plusie" filter: a leg stands on its own
statistics). It prices no builder and sizes no stake.

`build_view` is the pure part (tested: the HTML must hold exactly the legs of
the artifact); `render_html` only wraps it.
"""

from __future__ import annotations

import copy
import datetime
import json
import os
import sqlite3
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from bet.sofa import analyses as an
from bet.sofa import confidence as cf
from bet.sofa import coupon_results as cr
from bet.sofa import coupon_sports as cs
from bet.sofa import dossier, priced_view, stat_section_view
from bet.sofa import stat_section as ss
from bet.sofa.atomic import tmp_path
from bet.sofa.lesser_loss import label as lesser_loss_label
from bet.sofa.peer_choice import label as peer_label
from bet.sofa.price_gap import label as price_gap_label
from bet.sofa.rating_market_gap import label as rating_market_gap_label
from bet.sofa.schedule_term_view import label as schedule_term_label
from bet.sofa.stakes import label as stakes_label
from bet.sofa.superbet_names import annotate as name_on_superbet
from bet.sofa.superbet_names import board_sides
from bet.sofa.superbet_names import label as superbet_label
from bet.sofa.veto import leg_stability

LOCAL_TZ = ZoneInfo("Europe/Warsaw")
# A fixture-check start that differs from the leg's clock by at least this is
# shown beside it: the day's clocks disagreed (10-08, Darwin: 08:30, 09:30 and
# - on the Superbet screen - 10:55 for one match).
CLOCK_GAP_MIN = 1
_VERDICT_RANK = {"NO_BET": 3, "WATCH": 2, "KEEP": 1}


def _parse(ts: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))


def to_local(ts: str | None) -> datetime.datetime | None:
    """A UTC timestamp string as Europe/Warsaw wall time (None if unparsable)."""
    if not ts:
        return None
    try:
        return _parse(ts).astimezone(LOCAL_TZ)
    except ValueError:
        return None


def minutes_of_day(ko: datetime.datetime | None, day: str) -> int:
    """Minutes since the coupon day's local midnight (past 1440 after it), so a
    time-window filter never mixes a 00:30 start of the next day with the
    morning; -1 when the start is unknown."""
    if ko is None:
        return -1
    midnight = datetime.datetime.combine(
        datetime.date.fromisoformat(day), datetime.time(), tzinfo=LOCAL_TZ)
    return int((ko - midnight).total_seconds() // 60)


def market_label(leg: Mapping[str, Any]) -> str:
    """Superbet's market name and selection when the leg carries them
    (bet.sofa.superbet_names), else the older label."""
    shown = superbet_label(leg)
    if shown:
        return shown
    if leg.get("display_market"):
        return str(leg["display_market"])
    subject = f" ({leg['subject']})" if leg.get("subject") else ""
    return f"{leg.get('market')}{subject}"


def _verdict(leg: Mapping[str, Any]) -> str:
    verdicts = [str(r.get("verdict")) for r in leg.get("reads") or []]
    return max(verdicts, key=lambda v: _VERDICT_RANK.get(v, 0), default="")


def read_notes(leg: Mapping[str, Any]) -> list[dict[str, str]]:
    """The reads riding on the leg (reads.json merged by CONFIDENCE /
    coupon_sports.apply_reads): verdict, author and the reason as the analyst
    or the verifier wrote it. Display only - the page shows what was read and
    why, so an unread leg is never taken for a read one (2026-10-22: a builder
    staked from four unread ITF legs)."""
    out: list[dict[str, str]] = []
    for r in leg.get("reads") or []:
        if not isinstance(r, Mapping):
            continue
        note = {"verdict": str(r.get("verdict") or ""),
                "author": str(r.get("author") or ""),
                "reason": str(r.get("reason") or "")}
        # epochs.STABILITY_LABEL: the reader's stability of the leg's variable
        if r.get("stability"):
            note["stability"] = str(r["stability"])
            note["stability_reason"] = str(r.get("stability_reason") or "")
        out.append(note)
    return out


def _notes_by_key(doc: Mapping[str, Any]) -> dict[str, list[dict[str, str]]]:
    """Every read leg of the artifact by the graders' key (coupon_results.
    key_of), so a builder's leg - which carries no reads itself - shows the
    read of the same leg."""
    out: dict[str, list[dict[str, str]]] = {}
    for src in ("singles", "legs", "removed_by_reads"):
        for leg in doc.get(src) or []:
            notes = read_notes(leg)
            if not notes:
                continue
            try:
                key = cr.key_of(leg)
            except (KeyError, TypeError, ValueError):
                continue  # a leg without a grader's key: nothing to join on
            out.setdefault(key, notes)
    return out


def _event_of(leg: Mapping[str, Any]) -> str:
    return str(leg.get("group_key") or leg.get("sofascore_event_id"))


def read_events(doc: Mapping[str, Any]) -> list[str]:
    """Matches with any read leg - printed or moved to removed_by_reads, so a
    match whose read legs were all removed is not called unread."""
    return sorted({_event_of(leg) for src in ("singles", "legs", "removed_by_reads")
                   for leg in doc.get(src) or [] if read_notes(leg)})


def _builder_leg_notes(x: Mapping[str, Any], eid: Any,
                       notes_of: Mapping[str, list[dict[str, str]]]
                       ) -> list[dict[str, str]]:
    own = read_notes(x)
    if own:
        return own
    try:
        return notes_of.get(cr.key_of(x, eid), [])
    except (KeyError, TypeError, ValueError):
        return []


def _sample(leg: Mapping[str, Any]) -> str:
    rate, n = leg.get("sample_hit_rate"), leg.get("sample_observations")
    if leg.get("sample_k") is not None and leg.get("sample_n"):
        return f"{leg['sample_k']}/{leg['sample_n']}"
    if rate is not None and n:
        return f"{round(float(rate) * int(n))}/{n}"
    return f"n={leg.get('sample_size', '—')}"


def _num(text: str) -> float | None:
    """A line as a number to sort by ("10.5" after "7.5"); None for no line."""
    try:
        return float(text)
    except ValueError:
        return None


def _rate(sample: str) -> float | None:
    """k/n as a rate to sort the sample column by; None for "n=..." """
    k, sep, n = sample.partition("/")
    try:
        return int(k) / int(n) if sep and int(n) else None
    except ValueError:
        return None


def _clock(
    leg: Mapping[str, Any], fixture_status: Mapping[str, Any]
) -> dict[str, str]:
    """The fresh fixture-check start beside the leg's own clock, when they differ."""
    row = fixture_status.get(str(leg.get("sofascore_event_id")))
    if not isinstance(row, Mapping):
        return {"note": "", "checked": ""}
    start = to_local(row.get("start_utc"))
    ko = to_local(leg.get("kickoff_utc"))
    checked = to_local(row.get("checked_at_utc"))
    note = ""
    if start and ko and abs((start - ko).total_seconds()) >= CLOCK_GAP_MIN * 60:
        note = f"FIXTURE_CHECK: start {start:%H:%M}"
    return {"note": note, "checked": f"{checked:%H:%M}" if checked else ""}


_RES_RANK = {cr.WON: 0, cr.LOST: 1, cr.REFUND: 2, cr.UNKNOWN: 3}


def _result(leg: Mapping[str, Any], entry: Mapping[str, Any]) -> dict[str, Any] | None:
    """A row's settled result as the PDF writes it (bet.sofa.coupon_results)."""
    if not entry:
        return None
    return {"status": entry["status"], "word": cr.outcome_text(entry),
            "claim": cr.claim_text(leg), "actual": cr.actual_text(leg, entry),
            "score": entry.get("score") or ""}


def leg_x(leg: Mapping[str, Any]) -> float | None:
    """x = confidence x odds - the one implementation of the PDF's x column
    (scripts/sofa/build_coupon_pdf.py imports it) and the page's: the leg's
    own `x` when the artifact carries one (sport legs, rounded to 4
    decimals), else confidence x offered_odds, unrounded; None without a
    price."""
    if leg.get("x") is not None:
        return float(leg["x"])
    odds = leg.get("offered_odds")
    return None if odds is None else float(leg["confidence"]) * float(odds)


def build_view(
    doc: Mapping[str, Any],
    day: str,
    fixture_status: Mapping[str, Any] | None = None,
    results: Mapping[str, Any] | None = None,
    analyses: Mapping[str, Any] | None = None,
    matchups: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Rows of the page: the singles the PDF prints and its builders.
    `matchups` is bet.sofa.dossier.matchups_for_legs: a team-side count leg
    shows the side's own hits beside what the opponent conceded (display).
    `analyses` is the day's analyses.json (bet.sofa.analyses): the page
    carries the full match sections of its matches, folded under each leg.
    `results` is the day's 13_results.json
    (bet.sofa.coupon_results; None before the day is settled): each row then
    carries its result and the page ends with the PDF's percent summary."""
    status = (fixture_status or {}).get("events") or {}
    singles = cf.printed_singles(dict(doc))
    read_ids = {id(s) for s in cf.legs_requiring_read(dict(doc))}
    rows: list[dict[str, Any]] = []
    for i, leg in enumerate(singles):
        ko = to_local(leg.get("kickoff_utc"))
        odds = leg.get("offered_odds")
        conf = float(leg["confidence"])
        # the PDF's own x (it imports leg_x): unrounded
        x = leg_x(leg)
        margin = leg.get("overround")
        clock = _clock(leg, status)
        peer = leg.get("peer") or {}
        res = _result(leg, cr.of_leg(results, leg))
        notes = read_notes(leg)
        rows.append({
            "id": i,
            "event": _event_of(leg),
            "event_id": str(leg.get("sofascore_event_id") or ""),
            "match": str(leg.get("match") or ""),
            "competition": str(leg.get("competition") or ""),
            "sport": str(leg.get("sport") or "football"),
            "ko_utc": str(leg.get("kickoff_utc") or ""),
            "ko_local": f"{ko:%Y-%m-%d %H:%M}" if ko else "",
            "ko_min": minutes_of_day(ko, day),
            "market": market_label(leg),
            "family": str(leg.get("family") or leg.get("market") or ""),
            "line": cs.display_line(leg),
            "line_num": _num(cs.display_line(leg)),
            "sample_rate": _rate(_sample(leg)),
            "direction": str(leg.get("direction") or ""),
            "confidence": conf,
            "odds": None if odds is None else float(odds),
            "x": x,
            "margin": margin,
            # the page shows these strings as the PDF writes them (Python's
            # formatting, not the browser's toFixed): the same text, never a
            # rounding that differs by a hundredth
            "confidence_txt": f"{conf:.3f}",
            "odds_txt": "—" if odds is None else str(odds),
            "x_txt": "—" if x is None else f"{x:.2f}",
            "margin_txt": (("jednostr." if leg.get("one_sided_market") else "—")
                           if margin is None else f"{float(margin):.1%}"),
            "sample": _sample(leg),
            "position": leg.get("position"),
            "locked": bool(leg.get("locked")),
            "starred": bool(peer.get("preferred")),
            # the PDF's own sentence (peer_choice.label): the star is per leg,
            # "the surest of the near-priced legs on other variables"
            "peer": peer_label(leg),
            # bet.sofa.price_gap: confidence above the price, the PDF's sentence
            "price_gap": price_gap_label(leg),
            # bet.sofa.rating_market_gap: the market's favourite much stronger
            # than our rating, the PDF's sentence
            "rating_market_gap": rating_market_gap_label(leg),
            # bet.sofa.lesser_loss: low margin, close to the price, long
            # sample - the PDF's sentence; "lesser" drives the page's filter
            "lesser_loss": lesser_loss_label(leg),
            # bet.sofa.stakes / stakes_groups: what the match is played for
            # (the PDF's sentence), display only
            "stakes": stakes_label(leg),
            "lesser": bool(leg.get("lesser_loss")),
            "lesser_strong": (leg.get("lesser_loss") or {}).get("tier") == "pewna",
            # epochs.SCHEDULE_TERM: the term moved the leg's p (both t)
            "schedule_term": schedule_term_label(leg),
            "verdict": _verdict(leg),
            # epochs.READ_REMOVALS_ANNOTATE: a judgement WATCH / NO_BET kept
            # the leg - the tag says it is an annotation
            "read_flag": str(leg.get("read_flag") or ""),
            # the reads' stability (veto.leg_stability: CHWIEJNA wins), "" none
            "stability": "" if (st := leg_stability({"reads": notes})) == "-" else st,
            # in the read set (confidence.legs_requiring_read) ...
            "read": id(leg) in read_ids,
            # ... and what the read said; read_done = a read is on the leg
            "notes": notes,
            "read_done": bool(notes),
            "clock_note": clock["note"],
            "clock_checked": clock["checked"],
            "matchup": (matchups or {}).get(dossier.matchup_key(leg), ""),
            "res": res,
            "res_rank": None if res is None else _RES_RANK[res["status"]],
        })
    builders: list[dict[str, Any]] = []
    notes_of = _notes_by_key(doc)
    printed_builders = cf.printed_builders(dict(doc))
    for b in printed_builders:
        ko = to_local(b.get("kickoff_utc"))
        b_res = cr.of_builder(results, b)
        b_legs = {x["key"]: x for x in b_res.get("legs") or []}
        builders.append({
            "res": None if results is None else {
                "status": b_res["status"], "word": cr.outcome_text(b_res),
                "score": b_res.get("score") or ""},
            "no": str(b.get("builder_no") or ""),
            "event_id": str(b.get("sofascore_event_id") or ""),
            # "" when the builder does not say: its match's legs name it
            "sport": str(b.get("sport") or ""),
            "match": str(b.get("match") or ""),
            "competition": str(b.get("competition") or ""),
            "ko_utc": str(b.get("kickoff_utc") or ""),
            "ko_local": f"{ko:%Y-%m-%d %H:%M}" if ko else "",
            "ko_min": minutes_of_day(ko, day),
            "locked": bool(b.get("locked")),
            "combined_txt": "—" if b.get("combined_probability") is None
            else f"{float(b['combined_probability']):.3f}",
            "legs": [{
                "market": market_label(x),
                "line": cs.display_line(x),
                "direction": str(x.get("direction") or ""),
                "confidence_txt": "—" if x.get("confidence") is None
                else f"{float(x['confidence']):.3f}",
                "odds_txt": "—" if x.get("odds") is None else str(x["odds"]),
                "notes": _builder_leg_notes(x, b.get("sofascore_event_id"),
                                            notes_of),
                "res": None if results is None else _result(x, {
                    **(b_legs.get(cr.key_of(x, b.get("sofascore_event_id")))
                       or {"outcome": "PENDING", "status": cr.UNKNOWN,
                           "actual": None}),
                    "score": b_res.get("score")}),
            } for x in b.get("legs") or []],
        })
    checked = (fixture_status or {}).get("checked_at_utc")
    local_checked = to_local(checked)
    built = to_local(doc.get("created_at_utc"))
    return {
        "rows": rows,
        "builders": builders,
        "meta": {
            "read_events": read_events(doc),
            # only the page's own matches: a section is shown, never searched
            "analyses": an.for_events(
                analyses or {},
                {r["event_id"] for r in rows} | {b["event_id"] for b in builders}),
            "built_local": f"{built:%H:%M}" if built else "",
            "fixture_check_local": f"{local_checked:%H:%M}" if local_checked else "",
            "positions": doc.get("positions"),
            "results": None if results is None else {
                "computed_utc": str(results.get("computed_at_utc") or "")[:16],
                # the same strings as the PDF's closing table
                "summary": cr.summary_lines(cr.summarize(
                    (leg, cr.of_leg(results, leg)) for leg in singles)),
                "builders": cr.builders_summary(
                    cr.of_builder(results, b) for b in printed_builders),
            },
        },
    }


def _stat_with_clock(stat: Mapping[str, Any] | None,
                     day: str) -> Mapping[str, Any] | None:
    """The section's rows with the page's own clock fields (Europe/Warsaw
    start, minutes of the coupon day) - the time-window filter reads them as
    it reads a coupon leg's. A copy; the payload is not edited."""
    if not stat or not isinstance(stat.get("rows"), list):
        return stat
    rows = []
    for r in stat["rows"]:
        ko = to_local(r.get("ko_utc"))
        rows.append({**r, "ko_local": f"{ko:%Y-%m-%d %H:%M}" if ko else "",
                     "ko_min": minutes_of_day(ko, day)})
    return {**stat, "rows": rows}


def _script_json(value: Any) -> str:
    # a JSON string inside <script>: nothing in it may close the element or
    # open a comment ("<\\!--" is no JSON escape - JSON.parse refused the page)
    return json.dumps(value, ensure_ascii=False,
                      separators=(",", ":")).replace("<", "\\u003c")


def render_html(date: str, view: Mapping[str, Any],
                priced: Mapping[str, Any] | None = None,
                stat: Mapping[str, Any] | None = None) -> str:
    """`priced`: every row the day priced (bet.sofa.priced_view; None: no
    match has a "wszystkie wyceny" fold). `stat`: the "Rynki statystyczne"
    legs (bet.sofa.stat_section_view; None: none shown). Both are shown
    inside their match's block, never as a separate view."""
    stat_data = _script_json(_stat_with_clock(stat, date))
    data = _script_json(view)
    # per match: how many priced rows its fold holds (shown before the blob
    # is unpacked) and the header of a match only the priced rows hold
    pmeta = _script_json(priced_view.by_event(priced))
    # base64 holds no "<": safe inside its element as it is
    blob = priced_view.encode(priced) if priced is not None else ""
    return (_TEMPLATE.replace("__DATE__", date).replace("__PRICED__", blob)
            .replace("__PMETA__", pmeta).replace("__STAT__", stat_data)
            .replace("__DATA__", data))


def write_html(run: Path, doc: Mapping[str, Any], day: str,
               results: Mapping[str, Any] | None = None) -> Path:
    """KUPON_<day>.html beside the PDF, from the same artifact and the day's
    fixture_status.json (read if present). Rendered
    aside and moved into place, like the PDF."""
    status_path = run / "fixture_status.json"
    status = (json.loads(status_path.read_text(encoding="utf-8"))
              if status_path.exists() else None)
    store = an.load(run)
    # named in Superbet's words on a copy: the caller's artifact is not edited
    named: dict[str, Any] = copy.deepcopy(dict(doc))
    sides = board_sides(run)
    name_on_superbet(named, sides)
    out = run / f"KUPON_{day}.html"
    tmp = tmp_path(out)
    # `results` only from a results render (build_coupon_pdf.py
    # --with-results): a normal page never carries them
    # every row the day priced, printed or not (a view, never the coupon)
    priced = priced_view.build(run, named, day, sides, to_local,
                               minutes_of_day)
    # read-only and display only: a failed read leaves the tags out
    try:
        matchups = dossier.matchups_for_legs(run, cf.printed_singles(named))
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        matchups = {}
    # bet.sofa.stat_section: the statistics-market section, display only; a
    # failed read leaves the section's legs out, never the page
    try:
        stat = stat_section_view.build(run, ss.load(run))
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        stat = None
    tmp.write_text(render_html(day, build_view(named, day, status, results,
                                               store, matchups), priced, stat),
                   encoding="utf-8")
    os.replace(tmp, out)
    return out


_TEMPLATE = (Path(__file__).parent / "templates" / "coupon_view.html").read_text(
    encoding="utf-8")
