#!/usr/bin/env python3
"""COUPON_ASSEMBLY - the one coupon of a stats-only day: runs/sofa/<d>/11_coupon.json.

Plan 2026-10-05 (docs/sofa/history/PLAN_2026-10-05_SETTLE_I_KUPON.md, K3/K4). From
the stats-only epoch (bet.sofa.epochs) the coupon is one artifact for every
sport, ordered by confidence and never by price:

* the singles of 08_confidence.json (football, tennis) and, where it exists,
  of 08_confidence_sports.json (hockey, basketball, volleyball, CS2), in
  `confidence.coupon_order` - one block per match at the place of its best
  leg, the legs of a match together - numbered 1..N;
* the legs already printed whose match has started (bet.sofa.locked_print)
  first, outside the numbering;
* the printed Bet Builders, numbered B1.., each named in its match's block;
* the legs a read removed (removed_by_reads, graded on their own - 7i);
* the operator's extra read requests (read_requests.json), so C3 and the
  analysts read the same set (confidence.legs_requiring_read).

It is a superset of the 08 format - `singles`, `builders`, `legs` and the
dials - so every reader of "what was printed" (confidence.printed_singles /
printed_builders, locked_print, the settlement, the ledger) reads it the way
it read 08. 08_confidence.json stays the football / tennis selection and the
input of SETTLE and the refit; it is not changed.

Reads only files on disk; costs no provider call.

Usage:
    python scripts/sofa/build_coupon.py --date 2026-10-05
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO), str(_REPO / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa import builder_screen as bs  # noqa: E402
from bet.sofa import coupon_form as cf  # noqa: E402
from bet.sofa import coupon_sports as cs  # noqa: E402
from bet.sofa import fixture_status as fs  # noqa: E402
from bet.sofa import leg_identity as li  # noqa: E402
from bet.sofa import leg_relations as lr  # noqa: E402
from bet.sofa import lesser_loss as ll  # noqa: E402
from bet.sofa import locked_print as lp  # noqa: E402
from bet.sofa import peer_choice as pc  # noqa: E402
from bet.sofa import price_gap as pg  # noqa: E402
from bet.sofa import rating_market_gap as rmg  # noqa: E402
from bet.sofa import sport_identity as si  # noqa: E402
from bet.sofa import stakes as stakes_mod  # noqa: E402
from bet.sofa import stakes_groups as sgroups  # noqa: E402
from bet.sofa import stat_section, timeutil  # noqa: E402
from bet.sofa.atomic import write_atomic  # noqa: E402
from bet.sofa.confidence import (  # noqa: E402
    BUILDER_MIN_X,
    COUPON_ARTIFACT,
    READ_REQUIRED_EVENTS,
    READ_SET_MEMBERS,
    coupon_order,
    group_key,
    is_sheet_sport,
    is_stakeable,
    load_read_requests,
    request_covers,
    sticky_read_members,
)
from bet.sofa.config import SofaConfig  # noqa: E402
from bet.sofa.epochs import (  # noqa: E402
    STATS_ONLY,
    artifact_epoch,
    builder_screen_price_required,
    coupon_form_active,
    lesser_loss_mark,
    peer_choice,
    price_gap_flag,
    price_gap_sports,
    read_by_event,
    read_by_value,
    read_removals_annotate,
    read_scope_events,
    read_set_sticky,
    same_event_dedup,
    stakes_groups,
)
from bet.sofa.epochs import stat_section as stat_section_on  # noqa: E402
from bet.sofa.football_score_markets import (  # noqa: E402
    display_market as score_display_market,
)
from bet.sofa.locked_print import first_prints, print_history  # noqa: E402
from bet.sofa.superbet_names import annotate as name_on_superbet  # noqa: E402
from bet.sofa.superbet_names import board_sides  # noqa: E402
from bet.sofa.superbet_names import label as superbet_label  # noqa: E402
from bet.sofa.veto import load_reads, load_vetoes, split_vetoes  # noqa: E402

SPORTS_ARTIFACT = "08_confidence_sports.json"


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def makeup_of(samples: dict[int, dict[str, Any]], eid: int) -> dict[str, Any] | None:
    """The original fixture a make-up fixture replaces (bet.sofa.schedule),
    so an analyst reads it from the coupon instead of guessing (K14)."""
    sched = (samples.get(eid) or {}).get("schedule") or {}
    if sched.get("makeup_of") is None:
        return None
    return {
        "sofascore_event_id": int(sched["makeup_of"]),
        "postponed_utc": sched.get("makeup_postponed_utc"),
    }


def assemble(
    conf: dict[str, Any],
    sports: dict[str, Any] | None,
    requests: list[dict[str, Any]],
    samples: dict[int, dict[str, Any]],
    now_utc: str,
    date: str | None = None,
    form: cf.CouponForm | None = None,
    form_active: bool = False,
    screen_prices: dict[str, bs.ScreenPrice] | None = None,
    screen_required: bool = False,
    peer_active: bool = False,
    read_events: bool = False,
    read_value_order: bool = False,
    read_events_n: int | None = None,
    read_members_prior: list[dict[str, Any]] | None = None,
    stakes_by_event: dict[int, list[str]] | None = None,
    price_gap_active: bool = False,
    price_gap_extra: frozenset[str] = frozenset(),
    same_event_active: bool = False,
    lesser_loss_active: bool = False,
    boards: dict[int, tuple[str, str]] | None = None,
    shown_keys: set[tuple[Any, ...]] | None = None,
) -> dict[str, Any]:
    """11_coupon.json from its sources. Pure, so a test can pin it.

    `date`: the day window (K3) - a fresh leg prints on the coupon of D only
    when its start is in [D 00:00Z, D+1 00:00Z), whatever its sport; a
    locked leg stays where it was printed.

    `form` / `form_active`: the coupon-form dials (bet.sofa.coupon_form,
    F4.2 / F4.3), acting only from epochs.COUPON_STRUCTURE_FROM_UTC.
    `screen_prices` / `screen_required`: the builders' screen prices
    (bet.sofa.builder_screen, F4.4); required from
    epochs.BUILDER_SCREEN_PRICE_FROM_UTC.
    `peer_active` / `stakes_by_event`: which of two near-priced legs of a match
    is the surer one (bet.sofa.peer_choice) and which fixtures are played for
    something (bet.sofa.stakes), from epochs.PEER_CHOICE_FROM_UTC - annotation
    only, nothing is added, removed or re-ranked.
    `price_gap_active`: a football / tennis leg whose confidence sits above
    its price says what such legs realised (bet.sofa.price_gap,
    epochs.PRICE_GAP_FLAG_FROM_UTC) - annotation only as well;
    `price_gap_extra`: the later sports flagged too (CS2,
    epochs.CS2_PRICE_GAP_FROM_UTC).
    `lesser_loss_active`: a low-margin leg close to its price with a long
    sample says what such legs lost (bet.sofa.lesser_loss,
    epochs.LESSER_LOSS_MARK_FROM_UTC) - annotation only.
    `same_event_active` / `boards`: one leg per (match, event) - two market
    names of one outcome print once (bet.sofa.leg_identity,
    epochs.SAME_EVENT_DEDUP_FROM_UTC); `boards` are Superbet's side names
    by Sofascore id (superbet_names.board_sides) for a subject naming a team;
    `shown_keys`: every single of the day's printed renders
    (locked_print.history_keys) - of two twins the one already shown stays.
    `read_members_prior`: the previous build's `read_set_members` ([] on the
    day's first build) when the read set is sticky
    (epochs.READ_SET_STICKY_FROM_UTC, confidence.sticky_read_members); None
    = the read set is recomputed by legs_requiring_read as before."""
    form = form if form is not None else cf.CouponForm()
    singles = list(conf.get("singles") or [])
    # A locked leg was numbered in the build that printed it; it prints
    # outside the numbering now, so its old position / block go.
    locked = [
        {k: v for k, v in s.items() if k not in ("position", "block")}
        for s in singles if s.get("locked")
    ]
    fresh = [s for s in singles if not s.get("locked")]
    legs = list(conf.get("legs") or [])
    if sports:
        for leg in sports.get("legs") or []:
            (locked if leg.get("locked") else fresh).append(leg)
            legs.append(leg)

    builders = [dict(b) for b in conf.get("builders") or []]
    if date is not None:
        # K3's day window for builders too (a locked one stays).
        lo_b, hi_b = f"{date}T00:00:00", f"{day_after(date)}T00:00:00"
        builders = [b for b in builders if b.get("locked")
                    or lo_b <= str(b.get("kickoff_utc") or "") < hi_b]
    builders = bs.apply_screen_prices(
        builders, screen_prices or {}, screen_required, BUILDER_MIN_X)
    printed_by_match: dict[str, list[str]] = {}
    n_builder = 0
    for b in builders:
        if is_stakeable(b):
            n_builder += 1
            b["builder_no"] = f"B{n_builder}"
            printed_by_match.setdefault(group_key(b), []).append(b["builder_no"])

    outside_window = 0
    if date is not None:
        kept = [s for s in fresh if in_day_window(s, date)]
        outside_window = len(fresh) - len(kept)
        fresh = kept
    fresh, removed_by_form = cf.apply_form(fresh, form, form_active)
    removed_same_event: list[dict[str, Any]] = []
    if same_event_active:
        refused = [*(conf.get("removed_by_reads") or []),
                   *((sports or {}).get("removed_by_reads") or [])]
        shown = shown_keys or set()
        fresh, removed_same_event = li.dedupe(
            locked, fresh, boards, refused=refused,
            shown=lambda leg: lp.printed_key(leg) in shown)
    blocks_out: list[dict[str, Any]] = []
    ordered: list[dict[str, Any]] = []
    position = 0
    for i, block in enumerate(coupon_order(fresh), 1):
        positions = []
        for leg in block.legs:
            position += 1
            positions.append(position)
            out = {**leg, "position": position, "block": i,
                   "group_key": block.group_key}
            mk = makeup_of(samples, int(leg["sofascore_event_id"]))
            if mk is not None:
                out["makeup_of"] = mk
            ordered.append(out)
        blocks_out.append({
            "block": i,
            "group_key": block.group_key,
            "match": block.legs[0].get("match", ""),
            "sport": block.legs[0].get("sport"),
            "kickoff_utc": block.legs[0].get("kickoff_utc"),
            "positions": positions,
            "builders": printed_by_match.get(block.group_key, []),
        })
    locked_out = [{**s, "group_key": group_key(s)} for s in locked]

    out_singles = [*locked_out, *ordered]
    peers_marked = 0
    if peer_active:
        for leg in out_singles:
            leg.pop("stakes", None)
            flags = (stakes_by_event or {}).get(int(leg["sofascore_event_id"]))
            if flags:
                leg["stakes"] = {
                    "flags": flags,
                    "effect": stakes_mod.effect_note(
                        flags, str(leg.get("market") or ""),
                        str(leg.get("direction") or "")),
                }
        peers_marked = pc.annotate(out_singles)
    for leg in out_singles:
        leg.pop("price_gap", None)
        if price_gap_active and (gap := pg.annotate(leg, price_gap_extra)) is not None:
            leg["price_gap"] = gap
        leg.pop("lesser_loss", None)
        if lesser_loss_active and (mark := ll.annotate(leg)) is not None:
            leg["lesser_loss"] = mark
    # epochs.FOOTBALL_SCORE_MARKETS / TENNIS_SET_COMPLEMENTS: the leg named in
    # Superbet's words ("Mecz lub liczba goli: <team> lub powyżej 2.5 (Tak)"),
    # not "result_or_over (1) 2.5 OVER"; no other leg is touched
    for leg in out_singles:
        if not leg.get("display_market") and (
                label := score_display_market(leg)) is not None:
            leg["display_market"] = label
    structure = coupon_structure(out_singles, builders, form, form_active,
                                 removed_by_form)
    asked = [
        {**r, "covers": [s.get("position") for s in out_singles
                         if request_covers(r, s)]}
        for r in requests
    ]
    doc = {
        k: v for k, v in conf.items()
        if k not in ("singles", "legs", "builders", "removed_by_reads")
    }
    late_all = [*(conf.get("printed_after_start") or []),
                *((sports or {}).get("printed_after_start") or [])]
    doc.update({
        "created_at_utc": now_utc,
        "coupon": COUPON_ARTIFACT,
        "epoch": STATS_ONLY,
        "built_from": {
            "08_confidence.json": conf.get("created_at_utc"),
            **({SPORTS_ARTIFACT: sports.get("created_at_utc")} if sports else {}),
        },
        # Every single prints (the operator, 2026-10-05).
        "pdf_max_singles": None,
        "prints_builders": True,
        "positions": position,
        "blocks": blocks_out,
        "locked_singles": len(locked_out),
        "singles": out_singles,
        "builders": builders,
        "legs": legs,
        li.REMOVED_FIELD: removed_same_event,
        "same_event_dedup": {"active": same_event_active,
                             "removed": len(removed_same_event)},
        "removed_by_reads": [
            *(conf.get("removed_by_reads") or []),
            *((sports or {}).get("removed_by_reads") or []),
        ],
        "read_requests": asked,
        "outside_day_window": outside_window,
        # Printed after their match had started: never locked (locked_print,
        # coupon_sports.locked_sport_legs). The sports' entries were dropped
        # here until 10-05, so C2 could not tell such a leg from a vanished one.
        **({"printed_after_start": late_all} if late_all else {}),
        **({"sports": sports.get("sports")} if sports else {}),
        **structure,
        # the unit of the analysts' read set (epochs.READ_EVENTS_FROM_UTC)
        "read_unit": "event" if read_events else "position",
        # the order of the read set's matches (epochs.READ_BY_VALUE_FROM_UTC)
        "read_order": "value" if read_events and read_value_order else "coupon",
        # how many matches it reads (epochs.READ_SCOPE_FROM_UTC); absent = 30
        **({"read_events": read_events_n}
           if read_events and read_events_n else {}),
        "peer_choice": {
            "active": peer_active,
            "active_from_utc": "2026-10-08T08:10:00Z",
            "band": pc.PEER_BAND,
            "legs_with_peers": peers_marked,
            "preferred": sum(1 for s in out_singles
                             if (s.get("peer") or {}).get("preferred")),
            "stakes_fixtures": len(stakes_by_event or {}),
        },
        "price_gap": {
            "active": price_gap_active,
            "active_from_utc": "2026-10-12T11:51:00Z",
            "gap": pg.GAP,
            "later_sports": sorted(price_gap_extra) if price_gap_active else [],
            "legs": sum(1 for s in out_singles if s.get("price_gap")),
        },
        "lesser_loss": {
            "active": lesser_loss_active,
            "rule": ll.RULE,
            "legs": sum(1 for s in out_singles if s.get("lesser_loss")),
        },
        "builders_refused": bs.refused_builders(builders),
        "builder_screen_prices": {
            "file": bs.SCREEN_PRICES_FILE,
            "required": screen_required,
            "required_from_utc": "2026-10-06T00:00:00Z",
            "recorded": len(screen_prices or {}),
            "printed_with_screen_price": sum(
                1 for b in builders
                if b.get("builder_no") and b.get("screen_odds") is not None),
        },
    })
    # bet.sofa.rating_market_gap: annotated by CONFIDENCE (it reads the sheet
    # and the offer), carried on the legs as they are; counted here on the
    # coupon's own singles (the day window may drop some)
    if isinstance(doc.get("rating_market_gap"), dict):
        doc["rating_market_gap"] = {
            **doc["rating_market_gap"],
            "legs": sum(1 for s in out_singles if s.get("rating_market_gap")),
        }
    if read_members_prior is not None and read_events:
        doc[READ_SET_MEMBERS] = sticky_read_members(
            read_members_prior, doc,
            datetime.datetime.fromisoformat(now_utc.replace("Z", "+00:00")),
            read_events_n or READ_REQUIRED_EVENTS)
    return doc


def prior_read_members(run: Path) -> list[dict[str, Any]]:
    """The previous build's sticky read set (confidence.READ_SET_MEMBERS) from
    the day's 11_coupon.json, else from its newest printed record; [] on the
    day's first build. Read before the new artifact replaces it."""
    docs: list[Any] = []
    try:
        docs.append(_load(run / COUPON_ARTIFACT))
    except (OSError, ValueError):
        pass
    history = print_history(run)
    if history:
        docs.append(history[-1])
    for doc in docs:
        members = doc.get(READ_SET_MEMBERS) if isinstance(doc, dict) else None
        if isinstance(members, list):
            return [m for m in members
                    if isinstance(m, dict) and m.get("group_key") is not None]
    return []


def coupon_structure(
    singles: list[dict[str, Any]],
    builders: list[dict[str, Any]],
    form: cf.CouponForm,
    form_active: bool,
    removed_by_form: list[dict[str, Any]],
) -> dict[str, Any]:
    """F4.1-F4.3, annotation of the printed legs: the relation of every pair
    of legs of one match, the ladders (one variable, two or more rungs - a
    single carries its `ladder_no`) and the exposure per match. Selects
    nothing; the coupon form removes only from its epoch (`form_active`)."""
    index = lr.ladder_index(singles)
    for leg in singles:
        # a locked leg carries the ladder_no of its print: a number not
        # re-earned here names another match's ladder on the page
        leg.pop("ladder_no", None)
        if id(leg) in index:
            leg["ladder_no"] = index[id(leg)]
    ladders = lr.ladders(singles)
    for i, lad in enumerate(ladders, 1):
        lad["ladder_no"] = i
    return {
        "relations": lr.match_relations(singles),
        "ladders": ladders,
        "exposure": cf.exposure(
            singles, [b for b in builders if b.get("builder_no")],
            form.max_positions_per_match),
        "coupon_form": {**form.as_dict(), "active": form_active,
                        "applied": form_active and not form.is_default(),
                        "active_from_utc": "2026-10-06T00:00:00Z"},
        "removed_by_coupon_form": removed_by_form,
    }


def day_after(date: str) -> str:
    return (datetime.date.fromisoformat(date) + datetime.timedelta(days=1)).isoformat()


def in_day_window(leg: dict[str, Any], date: str) -> bool:
    """K3's day window: football / tennis the UTC day; a measured sport's
    leg sport_identity.day_window (to D+1 05:00Z from
    epochs.SPORT_LATE_WINDOW_FROM_UTC)."""
    kickoff = str(leg.get("kickoff_utc") or "")
    if is_sheet_sport(leg):
        return f"{date}T00:00:00" <= kickoff < f"{day_after(date)}T00:00:00"
    try:
        at = datetime.datetime.fromisoformat(kickoff.replace("Z", "+00:00"))
    except ValueError:
        return False
    if at.tzinfo is None:
        at = at.replace(tzinfo=datetime.UTC)
    lo, hi = si.day_window(date)
    return lo <= at < hi


def prepare_sports(
    run: Path, sports: dict[str, Any], at: datetime.datetime
) -> dict[str, Any]:
    """The measured sports' legs as 11 prints them (F7): normalized for the
    readers, vetoes and reads applied (a WATCH / NO_BET goes to
    removed_by_reads), and the sport legs of the last printed coupon whose
    match has started carried over, locked, as printed."""
    # epochs.READ_REMOVALS_ANNOTATE: only a defect read / veto removes; a
    # judgement veto rides on its legs as a NO_BET read (veto.split_vetoes)
    annotate = read_removals_annotate(run.name, at)
    vetoes, veto_reads = split_vetoes(load_vetoes(run / "vetoes.json"), annotate)
    reads = load_reads(run / "reads.json") + veto_reads
    # Only a coupon a PDF was rendered from is "printed" (the print record:
    # every render in printed/ with each leg as first printed - F0.1 - else
    # 12_printed.json; else an 11 whose PDF is at least as new) - a
    # provisional 11 built before the analysts' read never was (review
    # 2026-10-05).
    fresh_clock = cs.fresh_kickoffs(run.parent, run.name, at)
    history = print_history(run)
    printed: dict[str, Any] | None = first_prints(
        history, at, cs.started_by_clock(fresh_clock))
    eleven, pdf = run / COUPON_ARTIFACT, run / f"KUPON_{run.name}.pdf"
    if not history and (eleven.exists() and pdf.exists()
                        and pdf.stat().st_mtime >= eleven.stat().st_mtime):
        printed = _load(eleven)
    late_prints: list[dict[str, Any]] = []
    locked = cs.locked_sport_legs(printed, at, fresh_clock, late_prints)
    locked_keys = {cs.sport_key(x) for x in locked}
    fresh = [cs.normalize(x) for x in sports.get("legs") or []
             if cs.sport_key(cs.normalize(x)) not in locked_keys]
    # A fresh leg whose match has started since SPORT_CONFIDENCE ran is not
    # a bet any more (the artifact is not re-timed by itself).
    started = [x for x in fresh if cs.started(x, at, fresh_clock)]
    fresh = [x for x in fresh if not cs.started(x, at, fresh_clock)]
    # K14 for the sports: a game FIXTURE_CHECK read as postponed / cancelled
    # / interrupted after SPORT_CONFIDENCE ran is not a bet (SPORT_CONFIDENCE
    # refuses it when the check came first). A locked leg stays (SETTLE
    # refunds a game moved > 48 h).
    status = fs.load(run)
    off_schedule = [x for x in fresh if fs.not_as_scheduled(
        status.get(int(x["sofascore_event_id"])))]
    fresh = [x for x in fresh if x not in off_schedule]
    kept, removed, vetoed = cs.apply_reads(fresh, vetoes, reads, annotate)
    # A veto / read covering a locked leg does not remove it (its match is
    # under way): shown, never acted on - like locked_late_refusals.
    _, late, _ = cs.apply_reads(locked, vetoes, reads, annotate)
    return {**sports, "legs": [*locked, *kept], "removed_by_reads": removed,
            "vetoed": vetoed, "started_since_build": len(started),
            "not_as_scheduled_since_build": len(off_schedule),
            # printed after their match had started: never locked (F7, 10-05)
            **({"printed_after_start": late_prints} if late_prints else {}),
            "locked_late_refusals": [
                {"key": list(cs.sport_key(x)), "refusal": x["refusal"]} for x in late]}


def _note(leg: dict[str, Any]) -> str:
    """The peer proposal, the stakes, the price gap and the rating-vs-market
    gap and the lesser-loss mark of a leg, as plain text."""
    parts = [pc.label(leg), pg.label(leg), rmg.label(leg), ll.label(leg)]
    st = leg.get("stakes")
    if st:
        parts.append(", ".join(st["flags"])
                     + (f" ({st['effect']} tej nogi)" if st.get("effect") else ""))
    return "; ".join(p for p in parts if p).replace("|", "/")


def render_md(doc: dict[str, Any], date: str) -> str:
    lines = [
        f"# Kupon {date} - 11_coupon.json",
        "",
        f"Zbudowany {doc['created_at_utc']}; epoka {doc['epoch']}; "
        f"{doc['positions']} pozycji, {doc['locked_singles']} w grze, "
        f"{sum(1 for b in doc['builders'] if b.get('builder_no'))} Bet Builderów, "
        f"{len(doc['removed_by_reads'])} zdjętych przez odczyt"
        # epochs.READ_REMOVALS_ANNOTATE: judgement reads stay as an annotation
        + (f", {n} z adnotacją odczytu" if (n := sum(
            1 for s in doc["singles"] if s.get("read_flag"))) else "") + ".",
        "",
        "| # | mecz | rynek | linia | pewność | model | kurs | x | start | uwagi |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in doc["singles"]:
        pos = s.get("position") or "w grze"
        model = s.get("forecast_p")
        odds = s.get("offered_odds")
        x = round(float(s["confidence"]) * float(odds), 3) if odds else None
        subj = f" {s['subject']}" if s.get("subject") else ""
        shown = superbet_label(s)
        market = (f"{shown} ({s.get('market')}{subj})" if shown
                  else f"{s.get('market')}{subj}")
        lines.append(
            f"| {pos} | {s.get('match', '')} | {market} | "
            f"{s.get('line')} {s.get('direction')} | {s['confidence']:.3f} | "
            f"{'—' if model is None else f'{model:.3f}'} | {odds} | {x} | "
            f"{str(s.get('kickoff_utc') or '')[11:16]}Z | {_note(s)} |")
    return "\n".join(lines) + "\n"


def record_stat_section(run: Path, date: str, at: datetime.datetime,
                        boards: dict[int, tuple[str, str]]) -> int | None:
    """epochs.STAT_SECTION_FROM_UTC: stat_section.json beside the coupon
    (display only - bet.sofa.stat_section). The section's legs open now, or
    None when off / no refusal record; a failure is a WARN on stderr and
    never stops the coupon."""
    if not stat_section_on(date, at):
        return None
    try:
        got = stat_section.record(run, date, at, boards)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"WARN stat_section: {type(exc).__name__}: {exc}", file=sys.stderr)
        return None
    if got is None:
        print("WARN stat_section: no refusal record - section not recorded",
              file=sys.stderr)
        return None
    return sum(1 for r in stat_section.shown(got) if r.get("still"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--date", required=True)
    ap.add_argument(
        "--runs-dir", default=os.environ.get("SOFA_RUNS_DIR", "runs/sofa")
    )
    args = ap.parse_args()
    run = Path(args.runs_dir) / args.date
    frozen = timeutil.frozen_clock_refusal(args.runs_dir)
    if frozen:
        print(frozen, file=sys.stderr)
        return 2
    conf_path = run / "08_confidence.json"
    if not conf_path.exists():
        print(f"REFUSED: {conf_path} is missing - run run_confidence.py first",
              file=sys.stderr)
        return 2
    conf = _load(conf_path)
    if conf.get("profile", "standard") != "standard":
        print("REFUSED: 08_confidence.json is not the standard profile",
              file=sys.stderr)
        return 2
    # 11 replaces 08 as the coupon for every reader; a day before the
    # stats-only epoch keeps 08.
    if artifact_epoch(conf) != STATS_ONLY:
        print(
            "REFUSED: 08_confidence.json was not built under the stats-only "
            "rule (bet.sofa.epochs) - an older day's coupon is its 08",
            file=sys.stderr,
        )
        return 2
    # The same staleness guard the PDF has: a coupon assembled from a
    # CONFIDENCE older than its sheet, vetoes or reads prints stale legs.
    from scripts.sofa.build_coupon_pdf import confidence_older_than_sheet

    stale = confidence_older_than_sheet(run, "08_confidence.json")
    if stale:
        print(stale, file=sys.stderr)
        return 2
    sports_path = run / SPORTS_ARTIFACT
    sports = _load(sports_path) if sports_path.exists() else None
    at = timeutil.now()
    if sports is not None:
        sports = prepare_sports(run, sports, at)
    try:
        requests = load_read_requests(run / "read_requests.json")
    except ValueError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    samples_path = run / "03_samples.json"
    samples = (
        {int(s["sofascore_event_id"]): s for s in _load(samples_path)}
        if samples_path.exists() else {}
    )
    try:
        form = cf.load_coupon_form()
        screen = bs.load_screen_prices(run / bs.SCREEN_PRICES_FILE)
    except ValueError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    now = at.isoformat().replace("+00:00", "Z")
    peer_on = peer_choice(args.date, at)
    stakes_by_event: dict[int, list[str]] = {}
    if peer_on:
        # The football history SHEET parsed (bet.sofa.stakes.load_tables); a
        # day without it prints without the flags, never refused for want of it.
        cache = Path(SofaConfig.from_env().db_path).parent / "cache"
        tables = stakes_mod.load_tables(cache / "football_history.pkl")
        fixtures_path = run / "02_fixtures.json"
        if tables is not None and fixtures_path.exists():
            stakes_by_event = stakes_mod.for_day(_load(fixtures_path), tables)
        elif tables is None:
            print("STAKES_NOT_SHOWN: football_history.pkl is absent or unreadable",
                  file=sys.stderr)
        if stakes_groups(args.date, at) and fixtures_path.exists():
            # epochs.STAKES_GROUPS_FROM_UTC: national groups / tennis Finals
            # groups, display only; read-only, never refused for want of it
            got = sgroups.from_db(SofaConfig.from_env().db_path,
                                  _load(fixtures_path))
            if isinstance(got, str):
                print(f"STAKES_GROUPS_NOT_SHOWN: {got}", file=sys.stderr)
            else:
                stakes_by_event = sgroups.merge(stakes_by_event, got)
    boards = board_sides(run)
    doc = assemble(conf, sports, requests, samples, now, args.date,
                   form=form, form_active=coupon_form_active(args.date, at),
                   screen_prices=screen,
                   screen_required=builder_screen_price_required(args.date, at),
                   peer_active=peer_on, read_events=read_by_event(args.date, at),
                   read_value_order=read_by_value(args.date, at),
                   read_events_n=read_scope_events(args.date, at),
                   read_members_prior=(prior_read_members(run)
                                       if read_set_sticky(args.date, at)
                                       else None),
                   stakes_by_event=stakes_by_event,
                   price_gap_active=price_gap_flag(args.date, at),
                   price_gap_extra=price_gap_sports(args.date, at),
                   same_event_active=same_event_dedup(args.date, at),
                   lesser_loss_active=lesser_loss_mark(args.date, at),
                   boards=boards,
                   shown_keys=lp.history_keys(lp.print_history(run)))
    # every leg named as Superbet's screen names it (superbet_market /
    # superbet_selection) - what the operator looks for before he clicks
    name_on_superbet(doc, boards)
    write_atomic(run / COUPON_ARTIFACT,
                 json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    write_atomic(run / COUPON_ARTIFACT.replace(".json", ".md"),
                 render_md(doc, args.date))
    section = record_stat_section(run, args.date, at, boards)
    unmatched = [r for r in doc["read_requests"] if not r["covers"]]
    for r in unmatched:
        print(f"UNMATCHED_READ_REQUEST: {json.dumps(r)}", file=sys.stderr)
    print(json.dumps({
        "stage": "COUPON_ASSEMBLY",
        "verdict": "OK" if sports_path.exists() else "PARTIAL",
        "metrics": {
            "positions": doc["positions"], "blocks": len(doc["blocks"]),
            "locked_singles": doc["locked_singles"],
            "builders": sum(1 for b in doc["builders"] if b.get("builder_no")),
            "removed_by_reads": len(doc["removed_by_reads"]),
            "read_flagged": sum(1 for s in doc["singles"] if s.get("read_flag")),
            "read_requests": len(doc["read_requests"]),
            "read_requests_unmatched": len(unmatched),
            "outside_day_window": doc["outside_day_window"],
            "sports_artifact": sports_path.exists(),
            "ladders": len(doc["ladders"]),
            "legs_on_ladders": sum(x["n_rungs"] for x in doc["ladders"]),
            "top_positions_matches": doc["exposure"]["top_positions_matches"],
            "removed_by_coupon_form": len(doc["removed_by_coupon_form"]),
            "builders_refused": len(doc["builders_refused"]),
            "legs_with_peers": doc["peer_choice"]["legs_with_peers"],
            "stakes_fixtures": doc["peer_choice"]["stakes_fixtures"],
            "price_gap_legs": doc["price_gap"]["legs"],
            "stat_section_legs": section,
        },
        "output_path": str(run / COUPON_ARTIFACT),
    }))
    return 0 if sports_path.exists() else 1


if __name__ == "__main__":
    raise SystemExit(main())
