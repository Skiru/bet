#!/usr/bin/env python3
"""A chat slip (AKO) to a target price from the day's coupon
(bet.sofa.slip_builder) - outside the pipeline. It prints no price of ours
and sizes no stake. Without --read-set-dir it writes nothing but --md-out;
with it, it asks Sofascore (bridge) for h2h and pre-match lineups and writes
dossiers (--no-h2h / --no-lineups / --no-dossier skip).

Fewest legs that reach the target with the highest measured chance, one leg
per match, one search over every leg of the coupon - each leg on its own
statistics, never above its price (min(confidence, 1/odds)) and the analysts'
reads; the first line says how many of the requested slips the day gives
("say no first": "dzień cienki - masz N" / "dziś żadnego"). No slip price,
no stake.

The least-loss flow (operator 2026-10-31, docs/sofa/evidence/
slip_flow_backtest_2026-10-31.md): the fewest legs whose price product
reaches the target, the best chance among them (no leg limit by default since
2026-11-20, --max-legs lowers the ceiling; a 3+ leg slip lists each extra
leg's measured cost), Bet Builders only with
--builders (the answer names their measured -16.6% / -45.8%), a target the
leg limit cannot reach said in the first line with the closest slip under it
(never a silent extra leg), a leg of a two-sided ladder with overround < 0.08
preferred in a near-tie (column "marża"), and the second line the honest
money line: expected return after tax = 0.88 x 0.960^n - 1 (what the /kupon
pool's legs realised against their price 10-13..10-30, n 36,940).

The redesign (2026-10-31, docs/sofa/evidence/kupon_od_nowa_2026-10-31.md): no
statistic told a good leg from a bad one at the same price, so the evidence
is shown, never ranked; a leg needs its match's own sample (>= 8 games;
--allow-no-sample admits a leg with none, e.g. the league-rate penalty /
red-card unders), and the chosen legs' prices are asked again right before
the answer - football / tennis from Superbet's offer (OfferFetcher, its
breaker respected), the measured sports asked of Superbet's event endpoint
there and then with their loop's own parser (`sport_live`; 11-01: 17 of 21
volleyball places were "nie dopytano" behind the 30-min snapshot), the
loop's newest pre-start snapshot when that ask fails - and a leg priced
more than 2% above the coupon or gone drops out, the
slips rebuilt without it; one request per event answers every pool leg of
that event (11-04 Dragoman: all but the winner pulled), and a chosen leg
still never asked when the rounds run out is dropped, the slips rebuilt over
asked legs only (--no-fresh-price: the coupon's prices, marked "nie
dopytano"). Each leg's row carries its fresh price beside the coupon's, its
own sample, the model, the match-up, the league share, h2h and the referee
(bet.sofa.slip_evidence) next to 1/odds.

--check "<mecz>|<rynek Superbetu>|<wybór>" (repeat per leg) [--screen-odds X]:
the operator's own Bet Builder of one match against our numbers instead
(each leg's measured chance beside 1/odds, match-up, the legs' joint history
in both sides' games, the screen price); read-only.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/build_slip.py \\
        --date 2026-10-20 --target 3 [--slips 2] [--max-legs N] [--builders] \\
        [--min-odds 1.10] [--max-odds 2.00] [--start-from 10:00 --start-to 12:00] \\
        [--reserve 1] [--read-set-dir runs/sofa/<d>/read_set_slip] [--md-out f]

--start-from / --start-to: kickoff window in the operator's local time
(Europe/Warsaw), [from, to).

--safest (`/kupon ... pewny [~X]`, operator 2026-11-01): the slip with the
highest measured chance whose leg price product reaches --target (default
and floor slip_builder.SAFE_TARGET 1.14, below which a win pays back less
than the stake after tax; at 1.14 a win pays back about the stake); read legs
stand only within a point of chance of the whole pool's surest slip, and
each slip header says what a win pays back (0.88 x product - 1).

Analysts' reads: a leg a veto or a WATCH / NO_BET read refuses (vetoes.json,
reads.json, the slip's own vetoes_slip.json / reads_slip.json written by
`merge_reads.py --slip`, or the reads the coupon carries) never enters a
slip, so after the merge a re-run takes the next best leg. --read-set-dir
writes the unread legs of the slips and of the --reserve slips (the next
disjoint ones, the buffer a refusal falls back on) as
read_set_slip_<sport>.json in read_set.py's compact form, for one analyst per
sport; stale files of an earlier call are removed.

--any-family, --allow-rest and --no-refresh-record are accepted and ignored
(the families' record was removed by the operator 2026-10-31; every search
covers every leg and nothing is refreshed).

Exit 0: every requested slip found at the target; 1: fewer, or a slip only
the closest under a target the leg limit cannot reach (the answer says so);
2: no 11_coupon.json or bad arguments. --check: 0 (1 when a leg is not on the
coupon).
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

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
    priced_rows,
    priced_view,
    slip_evidence,
    sport_day,
    timeutil,  # noqa: E402
)
from bet.sofa import slip_builder as sb  # noqa: E402
from bet.sofa.confidence import COUPON_ARTIFACT, coupon_artifact  # noqa: E402
from bet.sofa.superbet_names import board_sides, names  # noqa: E402
from bet.sofa.timeutil import now as utc_now  # noqa: E402
from bet.sofa.veto import load_reads, load_vetoes  # noqa: E402
from scripts.sofa.merge_reads import SLIP_READS, SLIP_VETOES  # noqa: E402
from scripts.sofa.read_set import FIELDS, PRIOR_FIELDS, subject_sides  # noqa: E402

LOCAL = ZoneInfo("Europe/Warsaw")


def not_printed(run: Path, coupon: dict[str, Any]) -> list[dict[str, Any]]:
    """The day's legs that are not on the coupon, each with `why`: removed by
    a read (its reasons), or refused by a gate (08_refusals*.json, named in
    Superbet's words) - `--check` says why a leg of the operator's builder is
    missing instead of only that it is."""
    out: list[dict[str, Any]] = []
    for g in coupon.get("removed_by_reads") or []:
        why = "; ".join(f"{r.get('verdict')} {r.get('author')}: {r.get('reason')}"
                        for r in g.get("reads") or []
                        if r.get("verdict") in ("WATCH", "NO_BET"))
        out.append({**g, "why": "zdjęta odczytem - " + (why or str(g.get("refusal")))})
    sides = board_sides(run)
    for name in (priced_rows.FILE, priced_rows.SPORTS_FILE):
        doc = priced_rows.load(run / name)
        for row in priced_rows.rows_as_dicts(doc) if doc else []:
            if not row.get("reason"):
                continue
            leg = priced_view._named(row, sides)
            eid = row.get("sofascore_event_id")
            got = names(leg, sides.get(eid) if isinstance(eid, int) else None)
            if got is None:
                continue
            out.append({**leg, "superbet_market": got[0], "superbet_selection": got[1],
                        "why": f"odrzucona: {row['reason']} (kurs {row.get('odds')}"
                        + (f", pewność {row['confidence']}"
                           if row.get("confidence") is not None else "") + ")"})
    return out


def parse_hhmm(raw: str) -> tuple[int, int]:
    """'11', '11:30', '9:05' or '24' / '24:00' (the next midnight) -> (h, m)."""
    hh, _, mm = raw.strip().partition(":")
    h, m = int(hh), int(mm or 0)
    if not (0 <= h <= 23 and 0 <= m <= 59) and (h, m) != (24, 0):
        raise ValueError(f"not a time of day: {raw!r}")
    return h, m


def window(
    day: str,
    start_from: str | None,
    start_to: str | None,
    now: datetime.datetime | None = None,
) -> tuple[datetime.datetime, datetime.datetime] | None:
    """The kickoff window [from, to) in local time (Europe/Warsaw), as UTC.
    The hours are read on `day`'s local date; an end at or before the start
    crosses midnight (22-02 ends on the next day); a window whose end is
    already past `now` is the same hours of the next local day (a request
    after midnight local, while the coupon of the UTC date still runs)."""
    if start_from is None and start_to is None:
        return None
    base = datetime.date.fromisoformat(day)

    def at(hhmm: str, d: datetime.date) -> datetime.datetime:
        h, m = parse_hhmm(hhmm)
        extra = datetime.timedelta(days=1) if h == 24 else datetime.timedelta()
        local = datetime.datetime.combine(d, datetime.time(h % 24, m), LOCAL)
        return (local + extra).astimezone(datetime.UTC)

    lo_open = datetime.datetime.min.replace(tzinfo=datetime.UTC)
    hi_open = datetime.datetime.max.replace(tzinfo=datetime.UTC)
    for d in (base, base + datetime.timedelta(days=1)):
        lo = at(start_from, d) if start_from else lo_open
        hi = at(start_to, d) if start_to else hi_open
        if start_from and start_to and hi <= lo:
            hi = at(start_to, d + datetime.timedelta(days=1))
        if now is None or hi > now or not start_to:
            return lo, hi
    return lo, hi


def _utc(raw: Any) -> datetime.datetime | None:
    if not raw:
        return None
    return datetime.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))


def _same_line(leg: dict[str, Any] | Any, row: dict[str, Any]) -> bool:
    """A measured sport's coupon leg against one snapshot line."""
    def num(v: Any) -> float | None:
        return None if v is None else float(v)
    if (leg.get("market_id") is not None and row.get("market_id") is not None
            and int(leg["market_id"]) != int(row["market_id"])):
        return False
    return (str(row.get("family") or "") == str(leg.get("family") or "")
            and str(row.get("subject") or "") == str(leg.get("subject") or "")
            and num(row.get("line")) == num(leg.get("line"))
            and str(row.get("side") or "") == str(leg.get("side") or "")
            and int(row.get("period") or 0) == int(leg.get("period") or 0)
            and int(row.get("map_nr") or 0) == int(leg.get("map_nr") or 0))


MEASURED_SPORTS = ("hockey", "basketball", "volleyball", "cs2")


def sport_live(client: Any, leg: Any, teams: tuple[str, str],
               now: datetime.datetime) -> sb.FreshPrice:
    """One measured sport's leg asked of Superbet now (`sport_live_event`)."""
    return sport_live_event(client, [leg], teams, now)[sb.fresh_key(leg)]


def sport_live_event(client: Any, legs: Sequence[Any], teams: tuple[str, str],
                     now: datetime.datetime) -> dict[tuple[Any, ...], sb.FreshPrice]:
    """One event's legs asked of Superbet now with ONE request - the event
    endpoint and the parser its loop (run_shadow / run_cs2) snapshots with,
    the same day's market switches at this clock: OK with the price, GONE
    when the event no longer quotes the line or Superbet shows it started,
    NOT_ASKED on an error, an open breaker, a started kickoff or no team
    names. The legs share the first one's event, sport and day."""
    from bet.sofa import cs2, epochs, shadow
    from bet.sofa.superbet import event_started, odds_items

    def every(fp: sb.FreshPrice) -> dict[tuple[Any, ...], sb.FreshPrice]:
        return {sb.fresh_key(g): fp for g in legs}

    lead = legs[0]
    sport = str(lead.get("sport"))
    kickoff = _utc(lead.get("kickoff_utc"))
    event_id = str(lead.get("superbet_event_id") or "")
    if (sport not in MEASURED_SPORTS or not event_id or not all(teams)
            or (kickoff is not None and now >= kickoff)):
        return every(sb.FreshPrice(sb.FRESH_NOT_ASKED))
    try:
        payload = client.event_odds(event_id)
    except Exception:  # noqa: BLE001 - network / breaker: the snapshot stands
        return every(sb.FreshPrice(sb.FRESH_NOT_ASKED))
    stamp = now.isoformat().replace("+00:00", "Z")
    if payload is None or event_started(payload):
        return every(sb.FreshPrice(sb.FRESH_GONE, None, stamp))
    items = odds_items(payload)
    if sport == "cs2":
        lines = [ln.as_dict() for ln in cs2.parse_event(items, event_id, *teams)]
    else:
        day = str(lead.get("source_date") or now.strftime("%Y-%m-%d"))
        derived = epochs.sport_derived_markets(day, now)
        lines = [ln.as_dict() for ln in shadow.parse_event(
            items, sport, event_id, *teams,  # type: ignore[arg-type]
            derived,
            derived and sport == "basketball" and epochs.basketball_dc_pair(day, now),
            sport == "basketball" and epochs.basketball_player_v2(day, now),
            sport == "volleyball" and epochs.vb_set1_match(day, now))]
    out: dict[tuple[Any, ...], sb.FreshPrice] = {}
    for g in legs:
        row = next((r for r in lines
                    if _same_line(g, r) and r.get("odds") is not None), None)
        out[sb.fresh_key(g)] = (
            sb.FreshPrice(sb.FRESH_OK, float(row["odds"]), stamp) if row
            else sb.FreshPrice(sb.FRESH_GONE, None, stamp))
    return out


def sport_fresh(runs_dir: str, leg: Any, client: Any = None,
                now: datetime.datetime | None = None) -> sb.FreshPrice:
    """One measured sport's leg re-asked (`sport_fresh_event`)."""
    return sport_fresh_event(runs_dir, [leg], client, now)[sb.fresh_key(leg)]


def sport_fresh_event(runs_dir: str, legs: Sequence[Any], client: Any = None,
                      now: datetime.datetime | None = None
                      ) -> dict[tuple[Any, ...], sb.FreshPrice]:
    """One event's measured sport legs asked of Superbet now
    (`sport_live_event`, with a client - one request for all of them), else
    at its loop's newest snapshot taken before the start (SHADOW / CS2
    snapshots.jsonl of the legs' source day): OK with its price, GONE when
    that snapshot no longer quotes the line, NOT_ASKED when no snapshot is
    newer than the leg's coupon price."""
    lead = legs[0]
    sport = str(lead.get("sport"))
    day = str(lead.get("source_date") or "")
    kickoff = _utc(lead.get("kickoff_utc"))
    if sport not in MEASURED_SPORTS or not day:
        return {sb.fresh_key(g): sb.FreshPrice(sb.FRESH_NOT_ASKED) for g in legs}
    path = sport_day.day_dir(runs_dir, sport, day) / "snapshots.jsonl"  # type: ignore[arg-type]
    newest: dict[str, Any] | None = None
    teams: tuple[str, str] = ("", "")
    for snap in sport_day.load_snapshots(path):
        if str(snap.get("superbet_event_id")) != str(lead.get("superbet_event_id")):
            continue
        teams = (str(snap.get("team1") or ""), str(snap.get("team2") or ""))
        at = _utc(snap.get("fetched_at_utc"))
        if at is None or (kickoff is not None and at >= kickoff):
            continue
        if newest is None or at > (_utc(newest.get("fetched_at_utc")) or at):
            newest = snap
    out: dict[tuple[Any, ...], sb.FreshPrice] = {}
    if client is not None and now is not None:
        live = sport_live_event(client, legs, teams, now)
        out = {k: v for k, v in live.items() if v.status != sb.FRESH_NOT_ASKED}
    for g in legs:
        if sb.fresh_key(g) in out:
            continue
        priced = _utc(g.get("price_fetched_at_utc"))
        if newest is None or (priced is not None and (
                _utc(newest.get("fetched_at_utc")) or priced) <= priced):
            out[sb.fresh_key(g)] = sb.FreshPrice(sb.FRESH_NOT_ASKED)
            continue
        row = next((r for r in newest.get("lines") or []
                    if _same_line(g, r) and r.get("odds") is not None), None)
        out[sb.fresh_key(g)] = (
            sb.FreshPrice(sb.FRESH_OK, float(row["odds"]),
                          str(newest["fetched_at_utc"])) if row
            else sb.FreshPrice(sb.FRESH_GONE, None, str(newest["fetched_at_utc"])))
    return out


def offer_fresh(run: Path, legs: list[Any], fetcher: Any,
                now: datetime.datetime) -> dict[tuple[Any, ...], sb.FreshPrice]:
    """Football / tennis legs re-asked of Superbet's offer one event at a time
    (capture_closing's rung match): OK with the side's price, GONE when the
    fetched offer no longer quotes it or Superbet shows the match started,
    NOT_ASKED on an error or an open breaker (the coupon's price stands)."""
    from pydantic import RootModel

    from bet.sofa.contracts import Fixture
    from scripts.sofa.capture_closing import close_record

    out: dict[tuple[Any, ...], sb.FreshPrice] = {}
    path = run / "02_fixtures.json"
    if not path.exists():
        return out
    fixtures = {f.sofascore_event_id: f for f in RootModel[list[Fixture]]
                .model_validate_json(path.read_bytes()).root}
    by_event: dict[int, list[Any]] = {}
    for g in legs:
        by_event.setdefault(int(g["sofascore_event_id"]), []).append(g)
    for eid, these in by_event.items():
        offer = None
        if eid in fixtures:
            seen = len(getattr(fetcher, "errors", []) or [])
            try:
                got = fetcher.fetch_offers([fixtures[eid]])
            except Exception:  # noqa: BLE001 - network: the leg stays unasked
                got = []
            failed = (getattr(fetcher, "errors", []) or [])[seen:] or (
                eid in (getattr(fetcher, "not_reached", []) or []))
            offer = next((o for o in got if o.sofascore_event_id == eid), None)
            if offer is None and failed:
                continue
        if offer is None:
            continue
        stamp = now.isoformat().replace("+00:00", "Z")
        for g in these:
            leg = {"sofascore_event_id": eid, "market": g["market"],
                   "subject": g.get("subject") or "", "line": g.get("line"),
                   "direction": g.get("direction"),
                   "offered_odds": g.get("offered_odds"),
                   "kickoff_utc": g.get("kickoff_utc")}
            rec = None if offer.superbet_started_utc is not None else close_record(
                "slip", leg, offer, now)
            out[sb.fresh_key(g)] = (
                sb.FreshPrice(sb.FRESH_OK, float(rec["odds_close"]), stamp)
                if rec else sb.FreshPrice(sb.FRESH_GONE, None, stamp))
    return out


def fresh_asker(run: Path, runs_dir: str, date: str,
                now: datetime.datetime) -> Any:
    """The callable build() re-asks the chosen legs' prices with."""
    fetcher: Any = None
    sport_client: Any = None

    def ask(legs: Any) -> dict[tuple[Any, ...], sb.FreshPrice]:
        nonlocal fetcher, sport_client
        out: dict[tuple[Any, ...], sb.FreshPrice] = {}
        sheet = [g for g in legs if not g.get("family")]
        events: dict[tuple[str, str, str], list[Any]] = {}
        for g in legs:  # one request per event, every leg of it answered
            if g.get("family"):
                eid = str(g.get("superbet_event_id") or "")
                events.setdefault(
                    (str(g.get("sport")), eid or repr(sb.fresh_key(g)),
                     str(g.get("source_date") or "")), []).append(g)
        for these in events.values():
            if sport_client is None:
                from bet.sofa.superbet import SuperbetClient
                sport_client = SuperbetClient()
            out.update(sport_fresh_event(runs_dir, these, sport_client, utc_now()))
        if sheet:
            if fetcher is None:
                from bet.sofa.offer import OfferFetcher, day_flags
                from bet.sofa.superbet import SuperbetClient
                fetcher = OfferFetcher(SuperbetClient(
                    base_url="https://production-superbet-offer-pl.freetls.fastly.net"),
                    **day_flags(date))
            out.update(offer_fresh(run, sheet, fetcher, now))
        return out

    return ask


def write_read_set(out_dir: Path, result: sb.Result, run: Path | None = None,
                   db_path: str | None = None,
                   fetch_h2h: bool = True,
                   fetch_lineups: bool = True) -> dict[str, int]:
    """read_set_slip_<sport>.json of the unread slip and reserve legs; with
    `run`, each match's dossier too (`bet.sofa.dossier`, the leg's `dossier`),
    its head-to-head asked of Sofascore first (`bet.sofa.h2h`) unless
    `fetch_h2h` is off, and its pre-match line-up (`bet.sofa.prematch_lineups`)
    unless `fetch_lineups` is off."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in out_dir.glob("read_set_slip_*.json"):
        stale.unlink()
    by_sport: dict[str, list[dict[str, object]]] = {}
    # the coupon's sections and the day's earlier chat slips' (a match read
    # in an earlier /kupon gets a delta pass too)
    store = (analyses.merged(analyses.load(run),
                             analyses.load(run, analyses.SLIP_STORE))
             if run is not None else {})
    for why, slips in (("slip", result.slips), ("slip_reserve", result.reserve)):
        for x, leg in ((x, g) for x in sb.unread_legs(slips) for g in sb.leg_rows(x)):
            compact = {k: leg[k] for k in FIELDS if leg.get(k) is not None}
            sport = str(leg.get("sport") or "football")
            compact.update(sport=sport, in_set=why)
            if not x.leg.get("builder_legs"):
                # the price the slip re-asked: the analyst never tells the
                # operator to check a price this slip already refreshed
                was = x.coupon_odds if x.coupon_odds is not None else x.odds
                compact["slip_price"] = {
                    "coupon_odds": was, "odds": x.odds,
                    "fresh": x.fresh or sb.FRESH_NOT_ASKED,
                    "age_min": None if x.price_age is None
                    else round(x.price_age.total_seconds() / 60)}
            # the match's section of today (read_set.py's field): a delta pass
            prior = analyses.latest(store, leg.get("sofascore_event_id"), "analyst")
            if prior is not None:
                full = analyses.full_pass(store, leg.get("sofascore_event_id")) or {}
                compact["prior_analysis"] = {
                    **{k: prior.get(k) for k in PRIOR_FIELDS},
                    "full_pass_report": full.get("report"),
                    "full_pass_at_utc": full.get("recorded_at_utc")}
            by_sport.setdefault(sport, []).append(compact)
    if run is not None and by_sport:
        every = [x for legs in by_sport.values() for x in legs]
        if fetch_h2h:
            print(h2h.fetch_for_legs(run, every))
        if fetch_lineups:
            print(prematch_lineups.fetch_for_legs(run, every))
        print(dossier.attach(run, every, db_path))
        # each leg's statistical forecast (bet.sofa.leg_forecast), display only
        print(leg_forecast.attach(run, every, side_of=subject_sides(run),
                                  db_path=db_path))
    for sport, legs in by_sport.items():
        (out_dir / f"read_set_slip_{sport}.json").write_text(
            json.dumps(legs, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    return {sport: len(legs) for sport, legs in by_sport.items()}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--date", required=True)
    ap.add_argument("--target", type=float, default=None,
                    help="the slip's target price (required unless --check)")
    ap.add_argument("--safest", action="store_true",
                    help="the safest slip: the highest measured chance at a leg "
                    "price product >= SAFE_TARGET (pays back more than the stake "
                    "after tax), kept legs only within SAFE_KEEP_TOLERANCE of the "
                    "pool's best; --target optional (default and floor "
                    "SAFE_TARGET): the surest slip at that leg price product")
    ap.add_argument("--slips", type=int, default=1)
    ap.add_argument("--max-legs", type=int, default=sb.MAX_LEGS,
                    help=f"ceiling of legs per slip (default {sb.MAX_LEGS}); the "
                    "search "
                    "takes the fewest legs reaching the target, each extra leg "
                    "costs ~4%% of the return, measured")
    ap.add_argument("--min-odds", type=float, default=sb.MIN_LEG_ODDS)
    ap.add_argument("--max-odds", type=float, default=sb.MAX_LEG_ODDS)
    # no-ops kept so an older call (a session that loaded the old /kupon
    # contract) still runs: every search covers every leg (operator
    # 2026-10-31 removed the families on the plus)
    for flag in ("--allow-rest", "--any-family", "--no-refresh-record"):
        ap.add_argument(flag, action="store_true", help=argparse.SUPPRESS)
    ap.add_argument(
        "--builders",
        action="store_true",
        help="add the day's Bet Builders, priced as the product of their legs "
        "(opt-in: measured -16.6%% dev / -45.8%% hold-out after tax)",
    )
    ap.add_argument("--start-from", default=None, help="HH:MM local (Europe/Warsaw)")
    ap.add_argument("--start-to", default=None, help="HH:MM local, exclusive")
    ap.add_argument("--reserve", type=int, default=0)
    ap.add_argument(
        "--competition",
        action="append",
        default=[],
        help="keep only legs whose competition contains this (repeatable)",
    )
    ap.add_argument("--read-set-dir", default=None)
    ap.add_argument("--db-path", default=None, help="dossier source")
    ap.add_argument("--no-dossier", action="store_true")
    ap.add_argument("--no-h2h", action="store_true",
                    help="dossiers from the cache only, no Sofascore h2h request")
    ap.add_argument("--no-lineups", action="store_true",
                    help="no Sofascore pre-match line-up request")
    ap.add_argument("--runs-dir", default=os.environ.get("SOFA_RUNS_DIR", "runs/sofa"))
    ap.add_argument("--md-out", default=None)
    ap.add_argument("--json-out", default=None,
                    help="the slips as data (SlipRecord.v1): legs keyed as "
                         "13_results.json, coupon and fresh price, chance, read")
    ap.add_argument("--no-fresh-price", action="store_true",
                    help="no re-ask of the chosen legs' prices (offline): the "
                    "coupon's prices, marked 'nie dopytano'")
    ap.add_argument("--new-matches", action="store_true",
                    help="leave out every match of the day's earlier slips "
                    "(runs/sofa/<d>/slips/*.json)")
    ap.add_argument("--stat-markets", action="store_true",
                    help="count markets only, every sport (football without goals "
                    "and result markets; tennis games / sets / tie-breaks; volleyball "
                    "sets / points; hockey player props) - operator's choice, "
                    "not an edge")
    ap.add_argument("--sport", action="append", default=[],
                    help="only legs of this sport (repeatable) - the operator's "
                         "choice, not an edge")
    ap.add_argument("--no-shaky", action="store_true",
                    help="bez chwiejnych: refuse legs a read labels CHWIEJNA "
                         "(operator's choice, not an edge)")
    ap.add_argument("--allow-no-sample", action="store_true",
                    help="admit a leg with no own match sample (league rate / "
                    "model only); a 1-7 game sample stays out")
    ap.add_argument("--check", action="append", default=[],
                    help="'<mecz>|<rynek Superbetu>|<wybór>': a leg of the operator's "
                    "own builder (repeat); prints the check instead of a slip")
    ap.add_argument("--screen-odds", type=float, default=None,
                    help="--check: the builder's price on Superbet's screen")
    args = ap.parse_args(argv)
    frozen = timeutil.frozen_clock_refusal(args.runs_dir)
    if frozen:
        print(frozen, file=sys.stderr)
        return 2
    if args.safest:
        if args.check:
            ap.error("--safest takes no --check")
        # a target below the cash floor is raised to it (a win must pay back
        # more than the stake after tax)
        args.target = max(args.target or sb.SAFE_TARGET, sb.SAFE_TARGET)
    if args.target is None and not args.check:
        ap.error("--target is required (unless --check / --safest)")
    if ((args.target is not None and args.target <= 1.0) or args.slips < 1
            or args.max_legs < 1 or args.reserve < 0):
        ap.error("--target > 1, --slips >= 1, --max-legs >= 1, --reserve >= 0")
    if not 1.0 < args.min_odds <= args.max_odds:
        ap.error("1 < --min-odds <= --max-odds")
    now = utc_now()
    try:
        span = window(args.date, args.start_from, args.start_to, now)
    except ValueError as exc:
        ap.error(f"--start-from / --start-to: {exc}")

    run = Path(args.runs_dir) / args.date
    path = coupon_artifact(run)
    if path.name != COUPON_ARTIFACT or not path.exists():
        print(f"FAILED: no {COUPON_ARTIFACT} in {run}", file=sys.stderr)
        return 2
    coupon = json.loads(path.read_text(encoding="utf-8"))
    singles = coupon.get("singles") or []
    if args.check:
        try:
            picked = [g for spec in args.check
                      if (g := sb.find_leg(singles, spec)[0]) is not None]
        except ValueError as exc:
            ap.error(str(exc))
        if len({g.get("sofascore_event_id") for g in picked}) > 1:
            ap.error("--check: nogi z różnych meczów - builder jest z jednego "
                     "meczu; podaj pełną nazwę meczu")
        db = args.db_path or dossier.DB_PATH
        matchups = dossier.matchups_for_legs(run, picked, db_path=db)
        joint = dossier.joint_history(run, picked, db_path=db) if picked else None
        text = sb.render_check(args.check, singles, args.screen_odds,
                               matchups, joint, not_printed(run, coupon))
        if args.md_out:
            Path(args.md_out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.md_out).write_text(text, encoding="utf-8")
        print(text)
        return 0 if len(picked) == len(args.check) else 1
    exposure = sb.earlier_exposure(
        run / "slips", Path(args.json_out) if args.json_out else None)
    singles = coupon.get("singles") or []
    builders = (coupon.get("builders") or []) if args.builders else []
    if args.new_matches:
        def fresh_match(g: dict[str, Any]) -> bool:
            return sb.exposure_match(g) not in exposure.matches
        dropped = len({sb.exposure_match(g) for g in singles if not fresh_match(g)})
        singles = [g for g in singles if fresh_match(g)]
        builders = [b for b in builders if fresh_match(b)]
        print(f"--new-matches: pominięte mecze z wcześniejszych kuponów: {dropped}")
    if args.stat_markets:
        singles = [g for g in singles if sb.is_stat_market(g)]
        builders = []
        print("--stat-markets: tylko rynki statystyczne (piłka bez goli i rynków "
              "wyniku; tenis gemy / sety / tie-breaki; siatkówka sety / punkty; "
              "hokej zawodnicy) - wybór "
              "operatora, nie przewaga: przy tej samej cenie żaden rynek nie "
              "odróżnia dobrej nogi od złej (31.10)")
    if args.sport:
        sports = {x.casefold() for x in args.sport}
        singles = [g for g in singles if str(g.get("sport") or "").casefold() in sports]
        builders = [b for b in builders
                    if str(b.get("sport") or "football").casefold() in sports]
        print(f"--sport {', '.join(sorted(sports))}: tylko ten sport - wybór "
              "operatora, nie przewaga")
    if args.no_shaky:
        print("--no-shaky: bez nóg z odczytem CHWIEJNA - wybór operatora, nie "
              "przewaga (test wsteczny NIE ZDAŁ: chwiejna − stabilna +0,3 pp "
              "[−3,0; +3,8] względem ceny, 16.11)")
    result = sb.build(
        singles,
        now,
        args.target,
        args.slips,
        max_legs=args.max_legs,
        min_odds=args.min_odds,
        max_odds=args.max_odds,
        window=span,
        reads=load_reads(run / "reads.json"),
        slip_reads=load_reads(run / SLIP_READS),
        vetoes=load_vetoes(run / "vetoes.json") + load_vetoes(run / SLIP_VETOES),
        reserve=args.reserve,
        built_at=coupon.get("created_at_utc"),
        competitions=args.competition,
        builders=builders,
        fresh_prices=None if args.no_fresh_price else fresh_asker(
            run, args.runs_dir, args.date, now),
        allow_no_sample=args.allow_no_sample,
        safe=args.safest,
        no_shaky=args.no_shaky,
    )
    shown = [g for s in result.slips + result.reserve for x in s.legs
             for g in sb.leg_rows(x)]
    text = sb.render(
        result,
        day=args.date,
        target=args.target,
        now=now,
        built_at=coupon.get("created_at_utc"),
        matchups=dossier.matchups_for_legs(
            run, shown, db_path=args.db_path or dossier.DB_PATH),
        evidence=slip_evidence.evidence_for_legs(
            run, shown, db_path=args.db_path or dossier.DB_PATH),
    ) + sb.render_exposure(result, exposure)
    if args.md_out:
        Path(args.md_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.md_out).write_text(text, encoding="utf-8")
    print(text)
    if args.json_out:
        params = {k: v for k, v in vars(args).items()
                  if k not in ("check", "screen_odds")}
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_out).write_text(
            json.dumps(sb.record(result, now=now, params=params), indent=1,
                       ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    if args.read_set_dir:
        out_dir = Path(args.read_set_dir)
        written = write_read_set(out_dir, result, None if args.no_dossier else run,
                                 args.db_path, not args.no_h2h,
                                 not args.no_lineups)
        for sport, n in sorted(written.items()):
            path = out_dir / f"read_set_slip_{sport}.json"
            print(f"do przeczytania: {sport} {sb.legs_pl(n)} -> {path}")
        if not written:
            print(
                "do przeczytania: nic - każda noga ma KEEP analityka"
                if result.slips
                else "do przeczytania: nic - brak kuponu"
            )
    return 0 if sum(s.reached for s in result.slips) >= args.slips else 1


if __name__ == "__main__":
    sys.exit(main())
