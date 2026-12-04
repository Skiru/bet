#!/usr/bin/env python3
"""The legs the analysts read, one file per sport - the C3 read set
(`confidence.legs_requiring_read`: the 20 best-value matches' unlocked
legs - 30 on an artifact built before 2026-10-27; from 2026-11-25 the
sticky members the build recorded, `read_set_members`: a match once in
stays in until its start, a free place is filled only from matches
starting more than 30 min after the build -,
every printed builder leg, `read_requests.json`), optionally widened by a
buffer of the next matches in the same order and narrowed to the legs no
analyst has read yet.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/read_set.py --date <d> \\
        [--buffer N] [--unread] [--split K] [--out-dir <dir>]
        [--event-ids ID[,ID...]] [--dossier-dir <dir>] [--no-forecast]

--buffer N   also the next N matches after the required matches, in the order
             legs_requiring_read ranks them (a provisional build reshuffles
             the required ones; a buffer read now saves a C3 round later).
--unread     only legs no analyst read covers (C3's own rule,
             `veto.matching_reads`); a re-read pass after a rebuild gives the
             analysts the new legs only. It also leaves out a match starting
             within confidence.MIN_MINUTES_TO_KICKOFF: its analyst skips it
             at the decision point and a read could not change its legs (a
             locked leg prints as it is, an unlocked one leaves as KICKED_OFF);
             they are printed as `started:` - C3 still lists them (2026-10-27:
             an analyst instance spent on one such match).
--split K    a sport with more than K matches is written in parts of at most
             K whole matches (read_set_<sport>_<i>.json), one analyst each.
--event-ids  only these Sofascore matches: their C3 legs and every other
             unlocked printed single of theirs, all `required` (a re-read of
             chosen matches, a contract test); an id the coupon does not
             print is named and the run exits 1.
--dossier-dir  write the dossiers there instead of runs/sofa/<d>/dossier (a
             scratch read never overwrites the day's dossiers; h2h.json /
             lineups_prematch.json still go to the day, they are its cache).
--stat-section  the legs of the "Rynki statystyczne" section instead
             (bet.sofa.stat_section, stat_section.json: still qualifying,
             starting later than MIN_MINUTES_TO_KICKOFF), `in_set`
             "stat_section", written to runs/sofa/<d>/read_set_stat/
             (never the coupon's read_set/); --max-matches N keeps the N
             matches whose best leg has the largest p - 1/odds. Their reads
             merge into reads.json like any read (merge_reads.py) - display
             only for a leg off the coupon, the coupon's own rule for a leg on
             it. The section changes nothing printed.

The operator's requests are read from runs/sofa/<d>/read_requests.json (the
file the next rebuild applies); audit C3 reads the copy 11_coupon.json
carries - they differ only between an edit of the file and that rebuild.

A leg whose match already has an analyst's section today (analyses.json,
`bet.sofa.analyses`, recorded by merge_reads.py) carries `prior_analysis`
(report, recorded_at_utc, web_tags, context_pass; full_pass_report /
full_pass_at_utc - the newest full context pass, which a delta section never
replaces): the analyst of a re-read
round reads that section and checks only what changed since, instead of
redoing the match's dossier read and web pass (10-13..10-25: 11% of match
readings were a match already read that day).

Each match also gets its dossier (`bet.sofa.dossier`, offline: form, rest,
table, head-to-head, venue and its local hour, referee / ranking / roster,
Superbet line moves, the web checklist) in runs/sofa/<d>/dossier/, and each
leg its path in `dossier` (--no-dossier skips it; --db-path, default
$SOFA_DB_PATH or data/sofa.db). Before the dossiers, every match's
head-to-head is asked of Sofascore through the bridge (`bet.sofa.h2h` ->
runs/sofa/<d>/h2h.json; --no-h2h skips it, a failure is printed and the
dossier says h2h was not answered), and every football / hockey / basketball
match not yet started gets Sofascore's pre-match line-up
(`bet.sofa.prematch_lineups` -> runs/sofa/<d>/lineups_prematch.json, never the
cache; --no-lineups skips it). These two are the only requests it makes.
Each leg also gets its statistical forecast in the market's units
(`bet.sofa.leg_forecast`, field `forecast`: SHEET's centre against the line,
the sample as SHEET priced it with k/n, the trend, the venue split, the
referee term; a measured sport's form graded as SHADOW_SETTLE grades it) -
display only, never a gate; offline (the day's artifacts, data/sofa.db
read-only), so --no-dossier keeps it; --no-forecast skips it.

Writes <out-dir>/read_set_<sport>[_<i>].json (default runs/sofa/<d>/read_set/;
stale sport files of an earlier call are removed) and prints one line per
sport: legs, matches, file. Read-only on the day's artifacts but h2h.json
and lineups_prematch.json.
Exit 0 (an empty set too), 2 when 11_coupon.json is missing or unreadable.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
for _p in (str(_ROOT / "src"), str(_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa import (  # noqa: E402
    analyses,
    dossier,
    h2h,
    leg_forecast,
    prematch_lineups,
    schedule_term_view,
    stat_section,
    timeutil,  # noqa: E402
)
from bet.sofa.atomic import write_atomic  # noqa: E402
from bet.sofa.confidence import (  # noqa: E402
    MIN_MINUTES_TO_KICKOFF,
    READ_SET_MEMBERS,
    group_key,
    legs_requiring_read,
    load_read_requests,
    printed_singles,
    read_required_events,
    read_value,
)
from bet.sofa.contracts import Fixture  # noqa: E402
from bet.sofa.veto import load_reads, matching_reads  # noqa: E402

# What an analyst needs to find the leg in the artifacts and on the screen.
# the fields contracts.LegRead requires a read to copy (no default there)
READ_KEY_FIELDS = ("sofascore_event_id", "market", "subject", "line", "direction")
FIELDS = (
    "position", "group_key", "sport", "match", "competition", "kickoff_utc",
    "sofascore_event_id", "market", "subject", "line", "direction", "period",
    "superbet_market", "superbet_selection", "confidence", "offered_odds",
    "locked", "price_gap", "rating_market_gap", "schedule_term",
    "superbet_event_id",
    "source_date", "model_p",
    "forecast_p", "calibrated_on", "sample_size", "sample_hit_rate",
    "sample_oldest_days", "sample_newest_days", "context_flags",
    # bet.sofa.stakes / stakes_groups: what the match is played for (display)
    "stakes",
    # a builder leg carries `odds`; a measured-sport leg `family` / `side` /
    # `map_nr` beside its market / direction, `market_id` (its spec, the
    # forecast's grading) and its own sample k / n
    "odds", "family", "side", "map_nr", "market_id", "sample_k", "sample_n",
)


# What a re-read needs to find the earlier section (`jq` on analyses.json).
PRIOR_FIELDS = ("report", "recorded_at_utc", "web_tags", "context_pass")


def subject_sides(run: Path) -> leg_forecast.SideOf:
    """(event id, subject) -> side_a / side_b / None as SHEET resolved the
    subject (run_sheet.determine_side on the day's 02_fixtures.json), for
    the forecast's per-side sample."""
    from scripts.sofa.run_sheet import determine_side

    fixtures: dict[int, Fixture] = {}
    raw = run / "02_fixtures.json"
    if raw.exists():
        for f in json.loads(raw.read_text(encoding="utf-8")):
            try:
                fixtures[int(f["sofascore_event_id"])] = Fixture.model_validate_json(
                    json.dumps(f))
            except (ValueError, KeyError, TypeError):
                continue

    def side_of(event_id: int, subject: str) -> str | None:
        fixture = fixtures.get(event_id)
        return determine_side(subject, fixture) if fixture is not None else None
    return side_of


def buffer_legs(doc: dict[str, Any], n: int) -> list[dict[str, Any]]:
    """The unlocked legs of the next `n` matches after the required ones, in
    legs_requiring_read's order (coupon position, re-ranked by read_value
    when the artifact reads by value); on a sticky read set
    (`read_set_members`) the next `n` matches that are not members. Empty on
    an artifact that reads by position rather than by match."""
    if n <= 0 or doc.get("read_unit") != "event":
        return []
    fresh = [s for s in printed_singles(doc) if not s.get("locked")]
    ordered = sorted(fresh, key=lambda s: int(s.get("position") or 0))
    if doc.get("read_order") == "value":
        ordered.sort(key=lambda s: -read_value(s))
    events: list[str] = []
    for s in ordered:
        g = group_key(s)
        if g not in events:
            events.append(g)
    members = doc.get(READ_SET_MEMBERS)
    if isinstance(members, list):
        inside = {str(m.get("group_key")) for m in members if isinstance(m, dict)}
        extra = set([g for g in events if g not in inside][:n])
    else:
        first = read_required_events(doc)
        extra = set(events[first:first + n])
    return [s for s in fresh if group_key(s) in extra]


def leg_key(leg: dict[str, Any]) -> tuple[Any, ...]:
    line = leg.get("line")
    return (int(leg["sofascore_event_id"]), str(leg["market"]),
            str(leg.get("subject") or ""),
            None if line is None else float(line), str(leg["direction"]),
            leg.get("period"))


def analyst_read(leg: dict[str, Any], reads: list[Any]) -> bool:
    """C3's rule: an analyst's read covers the leg (or it carries one)."""
    line = leg.get("line")
    covering = matching_reads(
        reads,
        sofascore_event_id=int(leg["sofascore_event_id"]),
        market=str(leg["market"]),
        subject=str(leg.get("subject") or ""),
        line=None if line is None else float(line),
        direction=str(leg["direction"]),
        period=None if leg.get("period") is None else int(leg["period"]),
    )
    carried = [r for r in leg.get("reads") or [] if isinstance(r, dict)]
    return any(r.author == "analyst" for r in covering) or any(
        r.get("author") == "analyst" for r in carried)


def read_set(run: Path, buffer: int = 0, unread: bool = False,
             now: datetime.datetime | None = None,
             started: list[dict[str, Any]] | None = None,
             events: set[int] | None = None,
             ) -> dict[str, list[dict[str, Any]]]:
    """{sport: [compact leg, ...]} - required legs first, then the buffer.

    With `now`, a leg whose match starts within MIN_MINUTES_TO_KICKOFF of it
    is left out and appended to `started` instead. With `events`, only those
    matches: their C3 legs and every other unlocked printed single, all
    `required` (no buffer)."""
    cutoff = (now + datetime.timedelta(minutes=MIN_MINUTES_TO_KICKOFF)
              if now is not None else None)
    doc = json.loads((run / "11_coupon.json").read_text(encoding="utf-8"))
    requests = load_read_requests(run / "read_requests.json")
    fixtures_path = run / "02_fixtures.json"
    sport_of: dict[int, str] = {}
    if fixtures_path.exists():
        sport_of = {int(f["sofascore_event_id"]): str(f.get("sport") or "")
                    for f in json.loads(fixtures_path.read_text(encoding="utf-8"))}
    builder_of = {int(b["sofascore_event_id"]): b for b in doc.get("builders") or []
                  if b.get("sofascore_event_id") is not None}
    legs = [(x, "required") for x in legs_requiring_read(doc, requests)]
    if events is not None:
        legs = [(x, why) for x, why in legs
                if int(x["sofascore_event_id"]) in events]
        legs += [(x, "required") for x in printed_singles(doc)
                 if not x.get("locked")
                 and int(x["sofascore_event_id"]) in events]
    else:
        legs += [(x, "buffer") for x in buffer_legs(doc, buffer)]
    reads = load_reads(run / "reads.json") if unread else []
    store = analyses.load(run)
    out: dict[str, list[dict[str, Any]]] = {}
    seen: set[tuple[Any, ...]] = set()
    for leg, why in legs:
        key = leg_key(leg)
        if key in seen or (unread and analyst_read(leg, reads)):
            continue
        seen.add(key)
        # a builder leg carries no `sport`: take it from its fixture
        sport = str(leg.get("sport") or sport_of.get(
            int(leg["sofascore_event_id"])) or "football")
        compact = {k: leg[k] for k in FIELDS if leg.get(k) is not None}
        # the key fields a read copies are always present (null = every
        # value): a sport winner leg without `line` made analysts drop the
        # key and contracts.LegRead refused the whole merge (audit 11-22)
        for k in READ_KEY_FIELDS:
            compact.setdefault(k, leg.get(k))
        # a builder leg carries neither its match's clock nor `offered_odds`:
        # one shape for every leg (the analyst's inventory reads both)
        eid = int(leg["sofascore_event_id"])
        for k in ("kickoff_utc", "competition", "match"):
            if k not in compact and builder_of.get(eid, {}).get(k) is not None:
                compact[k] = builder_of[eid][k]
        if "offered_odds" not in compact and compact.get("odds") is not None:
            compact["offered_odds"] = compact["odds"]
        compact.update(sport=sport, group_key=group_key(leg), in_set=why)
        # epochs.SCHEDULE_TERM: congestion / rest is already in the leg's p
        if note := schedule_term_view.label(leg):
            compact["schedule_term_note"] = note
        kickoff = compact.get("kickoff_utc")
        if cutoff is not None and isinstance(kickoff, str) and (
                datetime.datetime.fromisoformat(kickoff.replace("Z", "+00:00"))
                <= cutoff):
            if started is not None:
                started.append(compact)
            continue
        prior = analyses.latest(store, leg["sofascore_event_id"], "analyst")
        if prior is not None:
            full = analyses.full_pass(store, leg["sofascore_event_id"]) or {}
            compact["prior_analysis"] = {
                **{k: prior.get(k) for k in PRIOR_FIELDS},
                "full_pass_report": full.get("report"),
                "full_pass_at_utc": full.get("recorded_at_utc")}
        out.setdefault(sport, []).append(compact)
    return out


def stat_section_set(run: Path, now: datetime.datetime, max_matches: int = 0,
                     unread: bool = False) -> dict[str, list[dict[str, Any]]]:
    """{"football": [compact leg, ...]} of the statistics section's legs
    still qualifying and starting after MIN_MINUTES_TO_KICKOFF, best match
    (largest p - 1/odds) first; `max_matches` > 0 keeps that many."""
    doc = stat_section.load(run)
    cutoff = now + datetime.timedelta(minutes=MIN_MINUTES_TO_KICKOFF)
    reads = load_reads(run / "reads.json") if unread else []
    store = analyses.load(run)
    best: dict[int, float] = {}
    legs: list[dict[str, Any]] = []
    for r in stat_section.shown(doc):
        ko = r.get("kickoff_utc")
        if not r.get("still") or not isinstance(ko, str) or (
                datetime.datetime.fromisoformat(ko.replace("Z", "+00:00")) <= cutoff):
            continue
        eid = int(r["sofascore_event_id"])
        leg = {
            "sport": "football", "sofascore_event_id": eid,
            "group_key": f"sofa:{eid}", "match": r.get("match"),
            "competition": r.get("competition"), "kickoff_utc": ko,
            "market": r.get("market"), "subject": r.get("subject") or "",
            "line": r.get("line"), "direction": r.get("direction"),
            "period": None,
            "superbet_market": r.get("superbet_market"),
            "superbet_selection": r.get("superbet_selection"),
            "offered_odds": r.get("odds"), "model_p": r.get("p"),
            "confidence": r.get("confidence"), "stat_family": r.get("family"),
            "p_minus_price": r.get("gap"), "in_set": "stat_section",
        }
        if unread and analyst_read(leg, reads):
            continue
        prior = analyses.latest(store, eid, "analyst")
        if prior is not None:
            full = analyses.full_pass(store, eid) or {}
            leg["prior_analysis"] = {
                **{k: prior.get(k) for k in PRIOR_FIELDS},
                "full_pass_report": full.get("report"),
                "full_pass_at_utc": full.get("recorded_at_utc")}
        best[eid] = max(best.get(eid, -1.0), float(r.get("gap") or 0.0))
        legs.append(leg)
    order = sorted(best, key=lambda e: -best[e])
    if max_matches > 0:
        order = order[:max_matches]
    rank = {e: i for i, e in enumerate(order)}
    kept = [x for x in legs if x["sofascore_event_id"] in rank]
    kept.sort(key=lambda x: (rank[x["sofascore_event_id"]],
                             -float(x.get("p_minus_price") or 0.0)))
    return {"football": kept} if kept else {}


def parts(legs: list[dict[str, Any]], k: int) -> list[list[dict[str, Any]]]:
    """Whole matches in their read order, at most `k` per part."""
    order: list[str] = []
    for x in legs:
        if x["group_key"] not in order:
            order.append(x["group_key"])
    if k <= 0 or len(order) <= k:
        return [legs]
    chunks = [set(order[i:i + k]) for i in range(0, len(order), k)]
    return [[x for x in legs if x["group_key"] in c] for c in chunks]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--date", required=True)
    ap.add_argument("--buffer", type=int, default=0)
    ap.add_argument("--unread", action="store_true")
    ap.add_argument("--split", type=int, default=0)
    ap.add_argument("--runs-dir", default=os.environ.get("SOFA_RUNS_DIR", "runs/sofa"))
    ap.add_argument("--out-dir")
    ap.add_argument("--db-path", default=None)
    ap.add_argument("--no-dossier", action="store_true")
    ap.add_argument("--no-h2h", action="store_true",
                    help="dossiers from the cache only, no Sofascore h2h request")
    ap.add_argument("--no-lineups", action="store_true",
                    help="no Sofascore pre-match line-up request")
    ap.add_argument("--no-forecast", action="store_true",
                    help="no per-leg statistical forecast (bet.sofa.leg_forecast)")
    ap.add_argument("--event-ids", default=None,
                    help="only these Sofascore event ids (comma-separated)")
    ap.add_argument("--dossier-dir", default=None,
                    help="write dossiers here, not runs/sofa/<d>/dossier")
    ap.add_argument("--stat-section", action="store_true",
                    help="the statistics section's legs (stat_section.json)")
    ap.add_argument("--max-matches", type=int, default=0,
                    help="--stat-section: keep the N best matches")
    args = ap.parse_args(argv)
    try:
        events = ({int(x) for x in args.event_ids.split(",") if x.strip()}
                  if args.event_ids else None)
    except ValueError:
        print(f"read_set: --event-ids {args.event_ids!r}: not ids", file=sys.stderr)
        return 2
    frozen = timeutil.frozen_clock_refusal(args.runs_dir)
    if frozen:
        print(frozen, file=sys.stderr)
        return 2
    run = Path(args.runs_dir) / args.date
    late: list[dict[str, Any]] = []
    try:
        if args.stat_section:
            sets = stat_section_set(run, timeutil.now(), args.max_matches,
                                    args.unread)
        else:
            sets = read_set(run, args.buffer, args.unread,
                            timeutil.now() if args.unread else None, late, events)
    except (OSError, ValueError, KeyError) as exc:
        print(f"read_set: {run}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    out_dir = (Path(args.out_dir) if args.out_dir
               else run / ("read_set_stat" if args.stat_section else "read_set"))
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in out_dir.glob("read_set_*.json"):
        stale.unlink()
    if late:
        names = sorted({str(x.get("match") or x["group_key"]) for x in late})
        print(f"started: {len(late)} legs, {len(names)} matches left out (kickoff "
              f"within {MIN_MINUTES_TO_KICKOFF} min; C3 still lists them, a read "
              f"cannot change them): {', '.join(names)}")
    if not sets:
        print("read set: empty")
    elif not args.no_dossier:
        every = [x for legs in sets.values() for x in legs]
        if not args.no_h2h:
            print(h2h.fetch_for_legs(run, every))
        if not args.no_lineups:
            print(prematch_lineups.fetch_for_legs(run, every))
        print(dossier.attach(
            run, every, args.db_path,
            out_dir=Path(args.dossier_dir) if args.dossier_dir else None))
    if sets and not args.no_forecast:
        print(leg_forecast.attach(
            run, [x for legs in sets.values() for x in legs],
            side_of=subject_sides(run), db_path=args.db_path))
    for sport, all_legs in sorted(sets.items()):
        chunks = parts(all_legs, args.split)
        for i, legs in enumerate(chunks, 1):
            name = f"read_set_{sport}.json" if len(chunks) == 1 else (
                f"read_set_{sport}_{i}.json")
            path = out_dir / name
            write_atomic(path, json.dumps(legs, indent=1, ensure_ascii=False) + "\n")
            why = Counter(x["in_set"] for x in legs)
            matches = len({x["group_key"] for x in legs})
            if args.stat_section:
                print(f"{sport}: {len(legs)} statistics-section legs, {matches} "
                      f"matches -> {path}")
                continue
            print(f"{sport}: {len(legs)} legs, {matches} matches "
                  f"({why['required']} required, {why['buffer']} buffer) -> {path}")
    if events is not None:
        found = {int(x["sofascore_event_id"]) for legs in sets.values() for x in legs}
        found |= {int(x["sofascore_event_id"]) for x in late}
        missing = sorted(events - found)
        if missing:
            print("--event-ids: no unlocked printed leg for "
                  + ", ".join(str(e) for e in missing), file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
