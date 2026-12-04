"""SHADOW_SETTLE - grade a day's hockey / basketball / volleyball snapshots.

Not in `DEFAULT_SEQUENCE`, for SETTLE's reason: it grades a day that is over.
Run it for D-1, and again later - a game still pending is retried:

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/settle_shadow.py --date 2026-09-29
    PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py \\
        --date 2026-09-29 --only SHADOW_SETTLE

Per game it takes the last price seen before the start (SHADOW's snapshots),
finds the game on Sofascore through RESOLVE's own resolver and cache (search
scoped to the sport, events/last page 0, the gender / squad-level gates and
6 h window, the relaxed opponent check, no virtual games; the orientation
refusal is off and `home_is_team1` reads the orientation instead),
asks /event/{id} fresh, and checks the score adds up before grading a line
(src/bet/sofa/shadow.py, build_result). Nothing it writes is read by a stage
that builds the coupon.

Cost: per game, on a cold cache, a search and one events/last page per
candidate (up to three), for team1 and - when team1 misses - team2, plus the
event: ~3-9 requests. On a warm entity cache one listing plus the event. A
day is ~100-190 games; through the bridge a request takes ~1 s sequentially.

Writes runs/sofa/shadow/<sport>/<date>/settled.json. Exit: 0 OK, 1 PARTIAL
(a request failed; rerun later), 2 FAILED (no snapshots at all, or the bridge
refused everything).
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

_REPO_ROOT = Path(__file__).resolve().parents[2]
for _path in (str(_REPO_ROOT), str(_REPO_ROOT / "src")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from rapidfuzz import fuzz  # noqa: E402

from bet.sofa import coupon_sports, epochs, settle_identity  # noqa: E402
from bet.sofa import shadow as _shadow  # noqa: E402
from bet.sofa.cache import SofaCache  # noqa: E402
from bet.sofa.client import SofascoreClient  # noqa: E402
from bet.sofa.config import SofaConfig  # noqa: E402
from bet.sofa.cs2 import file_lock, write_atomic  # noqa: E402
from bet.sofa.errors import CircuitOpenError  # noqa: E402
from bet.sofa.names import normalize_name  # noqa: E402
from bet.sofa.resolve import (  # noqa: E402
    DEFAULT_LISTING_KINDS,
    DEFAULT_LISTING_PAGES,
    DEFAULT_MATCH_WINDOW_S,
    LISTING_KINDS_BY_SPORT,
    LISTING_PAGES_BY_SPORT,
    MATCH_WINDOW_S,
    SHADOW_EXACT_KICKOFF_S,
    TEAM_SPORTS,
    SofaResolver,
    candidate_fits,
    is_virtual_event,
    mutual_listing_event,
    part_score,
    search_query,
    sofascore_gender,
    superbet_gender,
    tournament_confirmed_event,
)
from bet.sofa.shadow import (  # noqa: E402
    SETTLE_AFTER,
    SETTLED_FILE,
    SNAPSHOTS_FILE,
    SPORTS,
    ShadowSport,
    SnapshotEvent,
    SportKey,
    build_player_box,
    build_result,
    event_state,
    is_no_result,
    is_player_line,
    is_retryable,
    is_terminal,
    latest_pre_kickoff,
    settle_event,
    shadow_day_dir,
)
from bet.sofa.stage import set_stage  # noqa: E402
from bet.sofa.timeutil import now  # noqa: E402

# The event states are one set for every measured sport (bet.sofa.shadow
# TERMINAL / RETRYABLE / EXCLUDED, plan 2026-10-05 B0); re-exported here.
TERMINAL = _shadow.TERMINAL
RETRYABLE = _shadow.RETRYABLE
# RESOLVE's own margin for a clear reversal; the straight reading must win by
# as much before a team-side line is graded.
ORIENTATION_MARGIN = 20.0
GIVE_UP_AFTER = timedelta(days=7)


def home_is_team1(event: dict[str, Any], team1: str, team2: str) -> bool | None:
    """True when Sofascore's home side is Superbet's team1, None if unclear.

    RESOLVE's orientation gate only refuses a clear reversal (a 20-point
    margin), so a game it accepts can still read either way round - and every
    team total and handicap is graded by side. Here the straight reading must
    win outright; a tie is not graded.
    """
    home = normalize_name((event.get("homeTeam") or {}).get("name") or "")
    away = normalize_name((event.get("awayTeam") or {}).get("name") or "")
    a, b = normalize_name(team1), normalize_name(team2)
    if not home or not away:
        return None
    straight = fuzz.ratio(a, home) + fuzz.ratio(b, away)
    crossed = fuzz.ratio(a, away) + fuzz.ratio(b, home)
    if abs(straight - crossed) < ORIENTATION_MARGIN:
        # Word order and club affixes cost the whole-string ratio its margin
        # ("Assat Pori" / "Porin Assat", "Dragons de Rouen" / "Rouen
        # Dragons"); the word-set score, on the marker-free parts with the
        # elisions split, then reads it - with the same margin.
        def split(raw: str) -> str:
            return normalize_name(raw, split_elisions=True)

        h = split(str((event.get("homeTeam") or {}).get("name") or ""))
        w = split(str((event.get("awayTeam") or {}).get("name") or ""))
        sa, sb = split(team1), split(team2)
        straight = part_score(sa, h) + part_score(sb, w)
        crossed = part_score(sa, w) + part_score(sb, h)
        if abs(straight - crossed) < ORIENTATION_MARGIN:
            return None
    return straight > crossed


def orientation_ids_agree(listed: dict[str, Any], detail: dict[str, Any]) -> bool:
    """The listing's event id and team ids are /event's (B6). An id the
    listing did not carry (a record written before 2026-10-05) is not
    checked."""
    if listed.get("id") is not None and detail.get("id") is not None:
        if int(listed["id"]) != int(detail["id"]):
            return False
    for side, key in (("home", "homeTeam"), ("away", "awayTeam")):
        want = listed.get(side)
        got = (detail.get(key) or {}).get("id")
        if want is not None and got is not None and int(want) != int(got):
            return False
    return True


class _SearchRecorder:
    """The resolver's client, keeping what each search answered.

    A miss is explained from answers already paid for (this search, the
    listings now in the cache), never from a request of its own: 30 of 50
    volleyball games of 2026-09-29..30 ended NOT_ON_SOFASCORE and nothing
    said why.
    """

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.searches: dict[str, Any] = {}

    def search(self, q: str, **kwargs: Any) -> Any:
        data = self._inner.search(q, **kwargs)
        self.searches[q] = data
        return data

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def _cached_listing(resolver: SofaResolver, entity_id: int, slug: str) -> list[Any]:
    """The listing the resolver just read, from the cache only (no request)."""
    events: list[Any] = []
    for kind in LISTING_KINDS_BY_SPORT.get(slug, DEFAULT_LISTING_KINDS):
        for page in range(LISTING_PAGES_BY_SPORT.get(slug, DEFAULT_LISTING_PAGES)):
            data = resolver.cache.get_entity_events(entity_id, kind, page)
            if not data or "events" not in data:
                break
            events.extend(e for e in data["events"] if isinstance(e, dict))
            if not data.get("hasNextPage"):
                break
    return events


def _pair(event: dict[str, Any]) -> str:
    return (
        f"{(event.get('homeTeam') or {}).get('name')} - "
        f"{(event.get('awayTeam') or {}).get('name')}"
    )


def side_ids(
    resolver: SofaResolver, slug: str, side: str, searches: dict[str, Any]
) -> tuple[list[int], dict[str, Any]]:
    """The team ids the resolver read listings for, for one board side: its
    verified entity and the search's first three fitting teams of the sport,
    from the search already recorded (no request). Also the search's own
    team names, for the miss explanation."""
    norm = normalize_name(side)
    entity = resolver.cache.get_entity(slug, norm)
    verified = bool(entity and entity.get("status") == "verified")
    ids: list[int] = []
    if verified and entity is not None:
        ids.append(int(entity["sofascore_id"]))
    out: dict[str, Any] = {}
    data = searches.get(search_query(norm))
    results = data.get("results") if isinstance(data, dict) else None
    if isinstance(results, list):
        teams = [
            r["entity"]
            for r in results
            if isinstance(r, dict)
            and r.get("type") == "team"
            and isinstance(r.get("entity"), dict)
            and (r["entity"].get("sport") or {}).get("slug") == slug
        ]
        fits = [e for e in teams if candidate_fits(norm, e, slug)][:3]
        out["search_teams"] = [str(e.get("name")) for e in teams[:3]]
        out["searched"] = True
        ids += [int(e["id"]) for e in fits if int(e["id"]) not in ids]
    return ids, out


def exact_time_events(
    resolver: SofaResolver,
    slug: str,
    ids: list[int],
    kickoff: datetime,
    board: tuple[str, str],
) -> list[tuple[int, dict[str, Any]]]:
    """(team id, event) for every cached game of these teams that starts
    within SHADOW_EXACT_KICKOFF_S of the board's time - real, and of the
    board's gender. Cache only: the listings resolve_entity just read."""
    expected = "W" if "W" in {superbet_gender(b) for b in board} else "M"
    out: list[tuple[int, dict[str, Any]]] = []
    for eid in ids:
        for e in _cached_listing(resolver, eid, slug):
            ts = e.get("startTimestamp")
            if not isinstance(ts, int) or is_virtual_event(e):
                continue
            gap = abs(datetime.fromtimestamp(ts, UTC) - kickoff).total_seconds()
            if gap > SHADOW_EXACT_KICKOFF_S:
                continue
            if slug in TEAM_SPORTS and sofascore_gender(e) != expected:
                continue
            out.append((eid, e))
    return out


def mutual_orientation(
    event: dict[str, Any],
    team1_events: list[tuple[int, dict[str, Any]]],
    team2_events: list[tuple[int, dict[str, Any]]],
) -> bool | None:
    """Is the mutual game's home team board team1 - read from the candidate
    PAIR that confirmed it, never from "team1's candidates contain home".

    A name-blind search can return both clubs for one side, and then home is
    among team1's candidates whichever way round the game is (night review
    2026-10-04); a flipped orientation misgrades every handicap and team
    total of the game. Both readings possible -> None, and the game is
    refused rather than guessed."""
    home = (event.get("homeTeam") or {}).get("id")
    away = (event.get("awayTeam") or {}).get("id")
    eid = event.get("id")
    t1 = {cand for cand, e in team1_events if e.get("id") == eid}
    t2 = {cand for cand, e in team2_events if e.get("id") == eid}
    straight = home in t1 and away in t2
    swapped = away in t1 and home in t2
    if straight == swapped:
        return None
    return straight


def confirm_from_listings(
    resolver: SofaResolver,
    sport: ShadowSport,
    ev: SnapshotEvent,
    kickoff: datetime,
    searches: dict[str, Any],
) -> dict[str, Any] | None:
    """The second reading, after both sides' name gates refused: the game
    both sides' own listings hold (MUTUAL_LISTING), else the game one side
    found by name and the competition confirms (TOURNAMENT). Read from the
    searches and listings already paid for - never a request. The event
    comes back as a copy carrying `_shadow_match_rule`."""
    slug = sport.sofascore_slug
    board = (ev.team1, ev.team2)
    events = {
        side: exact_time_events(
            resolver, slug, side_ids(resolver, slug, side, searches)[0], kickoff, board
        )
        for side in board
    }
    mutual = mutual_listing_event(events[ev.team1], events[ev.team2])
    if mutual is not None:
        home_is_team1 = mutual_orientation(mutual, events[ev.team1], events[ev.team2])
        if home_is_team1 is None:
            return None
        return {
            **mutual,
            "_shadow_match_rule": "MUTUAL_LISTING",
            "_shadow_home_is_team1": home_is_team1,
        }
    found: dict[int, dict[str, Any]] = {}
    for side, other in ((ev.team1, ev.team2), (ev.team2, ev.team1)):
        hit = tournament_confirmed_event(
            side, other, ev.tournament or "", events[side], events[other]
        )
        if hit is not None:
            found[int(hit["id"])] = hit
    if len(found) == 1:
        return {**next(iter(found.values())), "_shadow_match_rule": "TOURNAMENT"}
    return None


def miss_reason(
    resolver: SofaResolver,
    slug: str,
    side: str,
    kickoff: datetime,
    board: tuple[str, str],
    searches: dict[str, Any],
) -> dict[str, Any]:
    """Why one side's lookup found no game - the first gate that emptied it.

    CACHED_MISS (a recorded miss short-circuited it), NO_SEARCH_RESULT,
    NO_CANDIDATE (no team of the sport that fits the name; the search's own
    team names are kept), NO_LISTING, NO_GAME_IN_WINDOW (the nearest game's
    gap in hours), GENDER_REFUSED, OPPONENT_REFUSED (the in-window games are
    kept, so a name the aliases do not bridge is visible). Read from the
    recorded search and the cache, never a new request.
    """
    norm = normalize_name(side)
    entity = resolver.cache.get_entity(slug, norm)
    verified = bool(entity and entity.get("status") == "verified")
    if not verified and resolver.cache.get_entity_miss(slug, norm):
        return {"reason": "CACHED_MISS"}
    ids, found = side_ids(resolver, slug, side, searches)
    searched = bool(found.pop("searched", False))
    out: dict[str, Any] = found
    if not ids:
        reason = "NO_CANDIDATE" if searched else "NO_SEARCH_RESULT"
        return {"reason": reason, **out}
    events = [
        e
        for eid in ids
        for e in _cached_listing(resolver, eid, slug)
        if not is_virtual_event(e) and e.get("startTimestamp")
    ]
    if not events:
        return {"reason": "NO_LISTING", **out}
    window = MATCH_WINDOW_S.get(slug, DEFAULT_MATCH_WINDOW_S)
    gaps = [
        (abs(datetime.fromtimestamp(int(e["startTimestamp"]), UTC) - kickoff), e)
        for e in events
    ]
    in_window = [e for gap, e in gaps if gap.total_seconds() <= window]
    if not in_window:
        nearest = min(gap for gap, _ in gaps)
        return {
            "reason": "NO_GAME_IN_WINDOW",
            "nearest_gap_h": round(nearest.total_seconds() / 3600, 1),
            **out,
        }
    if slug in TEAM_SPORTS:
        expected = "W" if "W" in {superbet_gender(b) for b in board} else "M"
        gendered = [e for e in in_window if sofascore_gender(e) == expected]
        if not gendered:
            return {
                "reason": "GENDER_REFUSED",
                "in_window": [_pair(e) for e in in_window[:3]],
                **out,
            }
        in_window = gendered
    return {
        "reason": "OPPONENT_REFUSED",
        "in_window": [_pair(e) for e in in_window[:3]],
        **out,
    }


def find_event(
    resolver: SofaResolver,
    sport: ShadowSport,
    ev: SnapshotEvent,
    kickoff: datetime,
    explain: dict[str, Any] | None = None,
) -> dict[str, Any] | str:
    """The Sofascore event of this game, or the state that explains why not.

    Team1 first, then team2 with the roles swapped, as RESOLVE does; the
    board's own order goes in both times. RESOLVE's orientation refusal is
    off: a listing that reads the other way round is still this game, and
    `home_is_team1` grades it from team1's side (with the refusal on, a
    reversed game could never be graded at all). The gender, squad-level
    and 6 h window gates stay; the opponent check is the shadow sports'
    relaxed one (resolve.shadow_opponent_agrees) and virtual games are
    refused (resolve.is_virtual_event). A side that is ambiguous does not
    stop the other side from being tried.

    When both name gates refuse and the resolver is RESOLVE's own, the
    searches and listings just read get a second reading
    (`confirm_from_listings`): the event then carries `_shadow_match_rule`
    (MUTUAL_LISTING or TOURNAMENT). Measured offline over 09-29..10-02
    (data/night_2026-10-03/matching/).

    `explain`, when given and the resolver is RESOLVE's own, receives each
    side's `miss_reason` on a NOT_ON_SOFASCORE.
    """
    recorder: _SearchRecorder | None = None
    inner: Any = None
    if isinstance(resolver, SofaResolver):
        inner = resolver.client
        recorder = _SearchRecorder(inner)
        resolver.client = cast(SofascoreClient, recorder)
    try:
        ambiguous_seen = False
        for side, opponent in ((ev.team1, ev.team2), (ev.team2, ev.team1)):
            _, event, ambiguous = resolver.resolve_entity(
                sport.sofascore_slug,
                side,
                kickoff,
                opponent,
                board_side_a=ev.team1,
                board_side_b=ev.team2,
                record_miss=False,
                check_orientation=False,
            )
            if event:
                return event
            ambiguous_seen = ambiguous_seen or ambiguous
    finally:
        if recorder is not None:
            resolver.client = inner
    if ambiguous_seen:
        return "AMBIGUOUS"
    if recorder is not None:
        confirmed = confirm_from_listings(
            resolver, sport, ev, kickoff, recorder.searches
        )
        if confirmed is not None:
            return confirmed
    if recorder is not None and explain is not None:
        for key, side in (("team1", ev.team1), ("team2", ev.team2)):
            try:
                explain[key] = miss_reason(
                    resolver,
                    sport.sofascore_slug,
                    side,
                    kickoff,
                    (ev.team1, ev.team2),
                    recorder.searches,
                )
            except Exception as exc:  # an explanation never fails the game
                explain[key] = {"reason": "UNEXPLAINED", "error": repr(exc)}
    return "NOT_ON_SOFASCORE"


def settle_one(
    ev: SnapshotEvent,
    sport: ShadowSport,
    resolver: SofaResolver,
    client: SofascoreClient,
    cache: SofaCache | None,
    at: datetime,
    raw: list[dict[str, Any]] | None = None,
    db_path: str | None = None,
    forecasts: list[dict[str, Any]] | None = None,
    prev: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One game. `raw` is this game's snapshot records, for re-collapsing
    them on Sofascore's clock when the game began before Superbet's.
    `forecasts` (the day's player_model.jsonl) and `db_path` put the player
    model's number beside each graded player line (attach_player_model); it
    never changes a grade.

    `prev` is the game's earlier record. When it carries a Sofascore id the
    id is PINNED (plan 2026-10-05, B3): /event/{id} is asked directly and the
    game is never searched for again - a search may land on another game.
    Only when the pinned id answers nothing is the game searched; a search
    that finds a different id is ID_CHANGED, never graded."""
    kickoff = datetime.fromisoformat(ev.kickoff_utc.replace("Z", "+00:00"))
    record: dict[str, Any] = {
        "match_name": ev.match_name,
        "team1": ev.team1,
        "team2": ev.team2,
        "kickoff_utc": ev.kickoff_utc,
        "tournament": ev.tournament,
        "priced_sides": len(ev.sides),
    }
    if raw:
        record["last_snapshot_utc"] = max(str(s["fetched_at_utc"]) for s in raw)
    pinned = (prev or {}).get("sofascore_event_id")
    payload: dict[str, Any] = {}
    detail: Any = None
    found: dict[str, Any]
    if isinstance(pinned, int):
        payload = client.event(pinned) or {}
        detail = payload.get("event")
    if isinstance(pinned, int) and isinstance(detail, dict) and detail:
        assert prev is not None
        # The pinned match, as the record that found it described it.
        record.update(
            {
                k: prev[k]
                for k in (
                    "match_rule",
                    "match_method",
                    "matched_at_utc",
                    "sofascore_home_id",
                    "sofascore_away_id",
                )
                if k in prev
            }
        )
        record["pinned_id"] = True
        found = {**detail, "id": detail.get("id", pinned)}
        listed = {
            "id": pinned,
            "home": prev.get("sofascore_home_id"),
            "away": prev.get("sofascore_away_id"),
        }
        orientation = home_is_team1(detail, ev.team1, ev.team2)
        if orientation is None and not prev.get("orientation_unclear"):
            stored = prev.get("home_is_team1")
            orientation = stored if isinstance(stored, bool) else None
    else:
        miss: dict[str, Any] = {}
        searched = find_event(resolver, sport, ev, kickoff, miss)
        if isinstance(searched, str):
            out = {**record, "state": searched, **({"miss": miss} if miss else {})}
            if isinstance(pinned, int):
                # The pinned id answered nothing and no search found the game:
                # asked again next run, the id still pinned.
                out.update({"sofascore_event_id": pinned, "pinned_id_unanswered": True})
            return out
        if isinstance(pinned, int) and int(searched["id"]) != pinned:
            return {
                **record,
                "state": "ID_CHANGED",
                "sofascore_event_id": pinned,
                "searched_sofascore_event_id": int(searched["id"]),
                "matched_at_utc": settle_identity.iso(at),
            }
        found = searched
        rule = found.pop("_shadow_match_rule", None)
        by_id = found.pop("_shadow_home_is_team1", None)
        method = found.pop("_match_method", None)
        if rule is not None:
            # Matched without the opponent's name (confirm_from_listings).
            record["match_rule"] = rule
        record["match_method"] = rule or method
        record["matched_at_utc"] = settle_identity.iso(at)
        listed = {
            "id": found.get("id"),
            "home": (found.get("homeTeam") or {}).get("id"),
            "away": (found.get("awayTeam") or {}).get("id"),
        }
        record["sofascore_home_id"] = listed["home"]
        record["sofascore_away_id"] = listed["away"]
        orientation = home_is_team1(found, ev.team1, ev.team2)
        if orientation is None and isinstance(by_id, bool):
            orientation = by_id
    home_name = str((found.get("homeTeam") or {}).get("name"))
    away_name = str((found.get("awayTeam") or {}).get("name"))
    record.update(
        {
            "sofascore_event_id": found["id"],
            "sofascore_match": f"{home_name} - {away_name}",
            "sofascore_home": home_name,
            "sofascore_away": away_name,
            "sofascore_tournament": (found.get("tournament") or {}).get("name"),
        }
    )
    if not isinstance(detail, dict):
        # Fresh, never the cache: a listing's score can be provisional, and a
        # finished payload cached early would be frozen (2026-09-28).
        payload = client.event(int(found["id"])) or {}
        detail = payload.get("event")
    if not isinstance(detail, dict):
        # Never the listing's score in its place: it may be provisional, and
        # a SETTLED is never asked again. Retried on the next run.
        return {
            **record,
            "home_is_team1": orientation,
            "orientation_unclear": orientation is None,
            "state": "ERROR",
            "error": "no /event payload",
        }
    if not orientation_ids_agree(listed, detail):
        # B6: the event or its teams are not the ones the listing named (a
        # merged event, a swapped listing). Which side is team1 is then not
        # known - only the lines that do not depend on it are graded.
        record["orientation_check"] = "IDS_DIFFER"
        orientation = None
    # Unclear orientation still grades the totals, which do not depend on it;
    # every side-dependent line is left out (counted as needs_orientation).
    record["home_is_team1"] = orientation
    record["orientation_unclear"] = orientation is None
    record["name_scores"] = settle_identity.pair_scores(
        "shadow", ev.team1, ev.team2, home_name, away_name, orientation
    )
    start_ts = detail.get("startTimestamp")
    if isinstance(start_ts, int) and start_ts > 0:
        record["start_gap_h"] = round(
            (datetime.fromtimestamp(start_ts, UTC) - kickoff).total_seconds() / 3600, 2
        )
    if cache is not None:
        cache.save_event_detail(
            int(found["id"]), payload, (detail.get("status") or {}).get("type")
        )
    state = event_state(detail, sport, kickoff, at)
    status_text = (detail.get("status") or {}).get("description")
    if state in ("FINISHED", "UNUSUAL") and is_no_result(detail):
        # Awarded, a walkover, a retirement: no result, never retried.
        return {**record, "state": "AWARDED", "status": status_text}
    if state == "UNUSUAL":
        # A "finished" description the sport does not expect - a status
        # glitch ("Halftime" on hockey 15025409, 10-02) - is graded only when
        # the score adds up; otherwise it is asked again (B5).
        if build_result(detail, sport, True, allow_final_only=True) is None:
            return {**record, "state": "UNUSUAL", "status": status_text}
        record["status_unusual"] = status_text
        state = "FINISHED"
    if state != "FINISHED":
        # Before the clock check: a postponed game's start may still move, and
        # NO_PRE_START_PRICE is final.
        return {**record, "state": state, "status": status_text}
    clock = kickoff
    start_ts = detail.get("startTimestamp")
    if isinstance(start_ts, int) and start_ts > 0:
        sofa_start = datetime.fromtimestamp(start_ts, UTC)
        record["sofascore_start_utc"] = sofa_start.isoformat().replace("+00:00", "Z")
        if sofa_start < kickoff and raw is not None:
            # Superbet's clock was late: only a price taken before the real
            # start is a pre-match price (football's earlier-of-two rule).
            clock = sofa_start
            early = latest_pre_kickoff(raw, {ev.superbet_event_id: sofa_start})
            record["started_before_superbet_min"] = round(
                (kickoff - sofa_start).total_seconds() / 60
            )
            # The earlier snapshot replaces the later one whole, so it can
            # hold more sides as well as fewer: both counts, no difference.
            record["priced_sides_superbet_clock"] = len(ev.sides)
            ev = early.get(ev.superbet_event_id) or SnapshotEvent(
                ev.superbet_event_id,
                ev.match_name,
                ev.team1,
                ev.team2,
                ev.kickoff_utc,
                ev.tournament,
            )
            record["priced_sides"] = len(ev.sides)
            if not ev.sides:
                return {**record, "state": "NO_PRE_START_PRICE"}
    result = build_result(detail, sport, orientation is not False,
                          allow_final_only=True)
    if result is None:
        return {
            **record,
            "state": "DATA_MISMATCH",
            "home_score": detail.get("homeScore"),
            "away_score": detail.get("awayScore"),
            "winner_code": detail.get("winnerCode"),
        }
    box = None
    lineups: Any = None
    if any(is_player_line(sport.key, ln.market_id) for ln in ev.sides.values()):
        # One request serves every player line of the game; asked fresh, like
        # the event, because a provisional box would be frozen by SETTLED.
        lineups = client.event_lineups(int(found["id"]))
        if cache is not None and isinstance(lineups, dict) and lineups:
            # Kept, so a player grade can be audited against the box it was
            # read from (sofa_event_stats.lineups_json was empty for all 3,052
            # graded player sides, 2026-10-01). The game is finished here
            # (event_state); a later retry overwrites it. An empty answer is
            # not saved: `{}` reads "asked, nothing published" as a fact, and
            # a box not published yet is not one.
            cache.save_event_lineups(int(found["id"]), lineups, "finished")
        box = build_player_box(lineups, detail, sport)
        record["player_box"] = (
            "missing" if box is None else ("ok" if box.ok else box.reason)
        )
        # A box not published yet, or still provisional, is not a fact about
        # the game: the game is SETTLED for its team lines, and asked again
        # (up to GIVE_UP_AFTER) for its player lines.
        record["player_retry"] = box is None or not box.ok
    graded, counts = settle_event(
        ev, result, sport, totals_only=orientation is None, clock=clock, box=box
    )
    if (db_path is not None or forecasts) and any(
        is_player_line(sport.key, int(g["market_id"])) for g in graded
    ):
        try:
            attach_player_model(
                graded,
                sport,
                found,
                detail,
                kickoff,
                clock,
                db_path,
                forecasts or [],
                ev.superbet_event_id,
                lineups,
            )
        except Exception as exc:
            # The grade stands without a model number; never the other way
            # round (settle_cs2.attach_model's rule).
            record["player_model_error"] = f"{type(exc).__name__}: {exc}"
    return {
        **record,
        "state": "SETTLED",
        "status": (detail.get("status") or {}).get("description"),
        "t1_periods": list(result.t1_periods),
        "t2_periods": list(result.t2_periods),
        # No period published (shadow.build_result, allow_final_only): only
        # the full game, and regulation where told, is graded (2026-10-12).
        **(
            {"score_source": "final_only",
             "t1_reg": result.reg_score[0] if result.reg_score else None,
             "t2_reg": result.reg_score[1] if result.reg_score else None}
            if result.final_only else {}
        ),
        # Two halves, not four quarters (NCAA, shadow.GameResult.halves):
        # read back by sport_day.grade_legs, so a half is one period.
        **({"score_source": "halves"} if result.halves else {}),
        "t1_full": result.t1_full,
        "t2_full": result.t2_full,
        "overtime": result.overtime,
        # The winner as Sofascore decided it: a shootout's deciding goal is
        # not always in `current`, so the score alone cannot say (read back by
        # sport_day.grade_legs).
        "winner": result.winner,
        **counts,
        "graded": graded,
    }


def attach_player_model(
    graded: list[dict[str, Any]],
    sport: ShadowSport,
    event: dict[str, Any],
    detail: dict[str, Any],
    kickoff: datetime,
    clock: datetime,
    db_path: str | None,
    forecasts: list[dict[str, Any]],
    superbet_event_id: str,
    lineups: Any = None,
) -> None:
    """Put the player model's pre-match probability beside each graded player
    line (bet.sofa.player_model; a measurement, read by nothing that builds a
    coupon).

    The player is the one the GRADE read: the subject matched in this game's
    own box (`lineups`) by the grade's own matcher (player_model.
    match_in_box), and his history read by that player id. A subject the box
    does not resolve gets no number (NOT_IN_BOX); no box, none (NO_BOX).

    The source is the last pre-game forecast SHADOW wrote for the line
    (player_model.jsonl, a snapshot taken before `clock`, the game's
    pre-match clock, both teams resolved) when one carries a p and priced
    that same player id - `model_source: pregame` - else the same model
    computed now from the database - `model_source: settle`. A forecast that
    priced another player is not attached (`model_pregame_rejected`).

    History is cut before the earlier of Superbet's kickoff and Sofascore's
    start and this game is excluded by id: its own box was saved minutes ago,
    and reading it back would be the answer as a forecast. Every number is
    computed before any row is touched, so a failure leaves the rows as the
    grade wrote them. The database is opened read-only.
    """
    # Imported here: a broken model module costs this number, never the grade
    # (the caller records the exception as player_model_error).
    from bet.sofa.player_model import (
        MODEL_KEYS,
        box_player_ids,
        last_pregame,
        line_key,
        match_in_box,
    )

    rows = [g for g in graded if is_player_line(sport.key, int(g["market_id"]))]
    if not rows:
        return
    box_ids = box_player_ids(lineups)
    pregame = last_pregame(forecasts, superbet_event_id, clock)
    updates: list[tuple[dict[str, Any], dict[str, Any]]] = []
    rest: list[dict[str, Any]] = []
    rejected: dict[int, str] = {}
    for row in rows:
        hit = pregame.get(line_key(row))
        if hit is None:
            rest.append(row)
            continue
        pid = (
            None
            if box_ids is None
            else match_in_box(str(row.get("subject") or ""), box_ids)[0]
        )
        if pid is None or hit.get("model_player_id") != pid:
            rejected[id(row)] = "PLAYER_MISMATCH" if pid is not None else "NO_BOX_MATCH"
            rest.append(row)
            continue
        fields = {k: hit.get(k) for k in MODEL_KEYS if k in hit}
        fields["model_source"] = "pregame"
        fields["model_fetched_at_utc"] = hit["fetched_at_utc"]
        fields["model_teams_resolved"] = hit.get("teams_resolved")
        updates.append((row, fields))
    if rest and db_path is not None:
        computed = _settle_time_model(
            rest, sport, event, detail, kickoff, db_path, box_ids
        )
        for row, fields in computed:
            if id(row) in rejected:
                fields["model_pregame_rejected"] = rejected[id(row)]
        updates += computed
    for row, fields in updates:
        row.update(fields)


def _settle_time_model(
    rows: list[dict[str, Any]],
    sport: ShadowSport,
    event: dict[str, Any],
    detail: dict[str, Any],
    kickoff: datetime,
    db_path: str,
    box_ids: dict[str, int | None] | None,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    from bet.sofa.comparability import competition_id
    from bet.sofa.player_model import (
        PLAYER_HISTORY_RULE,
        PLAYER_LISTS_RULE,
        GameForm,
        PlayerProbability,
        game_form,
        history_cutoff,
        load_appearances,
        model_fields,
        score_rows,
    )
    from bet.sofa.sport_history import OPPONENT_KIND
    from bet.sofa.sport_history import listing_kinds as player_listing_kinds

    start = detail.get("startTimestamp") or event.get("startTimestamp")
    before = history_cutoff(
        int(kickoff.timestamp()), int(start) if isinstance(start, int) else None
    )
    teams = [
        int(tid)
        for side in ("homeTeam", "awayTeam")
        if isinstance(tid := (event.get(side) or {}).get("id"), int)
    ]
    # The game's day (SHADOW's day key: the kickoff's UTC date) and the clock
    # now: the squad rule of epochs.player_team_from_side.
    game_day = kickoff.astimezone(UTC).strftime("%Y-%m-%d")
    from_side = epochs.player_team_from_side(game_day)
    # Audit 2026-10-23, by the game's day and the clock now, as SHADOW reads
    # them: P3 the peers' games too (needs the side rule), P9 both sides'
    # lists. Off: the old call (no argument passed).
    any_team = from_side and epochs.player_history_any_team(
        game_day, sport=sport.key)
    kinds = player_listing_kinds(game_day)
    both_sides = OPPONENT_KIND in kinds
    # statistics-first run 2026-12-04: the NBA form, by the game's day and the
    # clock now; the game's own competition decides the scope. A game that
    # tipped off before the switch's clock stays off even when settled after
    # it (a resettle sweep): its pre-game rows were priced without the form.
    form_from = epochs.NBA_PLAYER_FORM_FROM_UTC
    form_on = (sport.key == "basketball" and epochs.nba_player_form(game_day)
               and form_from is not None and kickoff >= form_from)
    extra: dict[str, Any] = {}
    if any_team:
        extra["any_team"] = True
    if both_sides:
        extra["kinds"] = kinds
    if box_ids is None:
        scored = [
            PlayerProbability(None, 0, reason="NO_BOX", match="box") for _ in rows
        ]
    else:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=60)
        try:
            apps = load_appearances(
                conn,
                sport.key,
                teams,
                before,
                int(event["id"]),
                team_from_side=from_side,
                **extra,
            )
            form: GameForm | None = None
            if form_on:
                form = game_form(
                    conn,
                    sport.key,
                    teams,
                    before,
                    int(event["id"]),
                    kinds,
                    competition=competition_id(event),
                )
        finally:
            conn.close()
        scored = score_rows(rows, sport.key, apps, box_ids=box_ids, form=form)
    rule: dict[str, Any] = (
        {"player_team_rule": epochs.PLAYER_TEAM_RULE} if from_side else {})
    if any_team:
        rule["player_history_rule"] = PLAYER_HISTORY_RULE
    if both_sides:
        rule["player_lists_rule"] = PLAYER_LISTS_RULE
    return [
        (
            row,
            {
                "model_source": "settle",
                **model_fields(mp),
                "model_teams_resolved": len(teams),
                **rule,
            },
        )
        for row, mp in zip(rows, scored, strict=True)
    ]


def reconcile_identity(
    runs_dir: str,
    sport: SportKey,
    date: str,
    events: dict[str, Any],
    write: bool = False,
) -> tuple[dict[str, Any], dict[str, int]]:
    """The identity pass over the sport's D-1..D+1 files (bet.sofa.
    settle_identity: MOVED_TO, WITHDRAWN, DUPLICATE_SUPERBET_TEAM,
    DUPLICATE_SOFASCORE_ID). With `write`, the day's settled.json is written
    under its lock, then the neighbours'. Offline: files only."""
    out = shadow_day_dir(runs_dir, sport, date) / SETTLED_FILE

    def day_dir(d: str) -> Path:
        return shadow_day_dir(runs_dir, sport, d)

    snaps = settle_identity.load_snaps(date, day_dir, SNAPSHOTS_FILE)
    today, counts = settle_identity.reconcile(
        "shadow", date, events, day_dir, SETTLED_FILE, snaps
    )
    if not write:
        return today, counts
    with file_lock(out):
        write_atomic(
            out,
            json.dumps(
                {"date": date, "sport": sport, "events": today},
                ensure_ascii=False,
                indent=1,
            ),
        )
    counts.update(
        settle_identity.reconcile_neighbours(
            "shadow", date, today, day_dir, SETTLED_FILE, snaps
        )
    )
    return today, counts


def error_keeps_prev(
    prev: dict[str, Any], record: dict[str, Any]
) -> dict[str, Any]:
    """A failed retry (a bridge 504, an empty /event) keeps what the earlier
    record knew - above all its pinned Sofascore id, which the next run asks
    directly instead of searching again (B3) - and the first state it
    retried. Before 2026-11-24 the exception branch replaced the record with
    four keys: the pin and the tournament were lost (the settler listed the
    11-02 outage's hockey ERRORs under tournament "?"), as settle_cs2 fixed
    for CS2 on 2026-10-04. Grades are never carried: a retried record has
    none."""
    kept = {k: v for k, v in prev.items() if k != "graded"}
    first = prev.get("previous_state", prev.get("state"))
    return {**kept, **record, "previous_state": first}


def settle_sport(
    sport: ShadowSport,
    date: str,
    resolver: SofaResolver,
    client: SofascoreClient,
    cache: SofaCache | None,
    runs_dir: str,
    at: datetime,
    db_path: str | None = None,
    kickoff_before: datetime | None = None,
) -> dict[str, Any]:
    """`kickoff_before`: only the games starting before it are settled (the
    previous day's loop grading the early games its coupon printed from
    this file, epochs.SPORT_LATE_WINDOW_FROM_UTC); the rest are left as
    they are, counted `after_cutoff`."""
    day = shadow_day_dir(runs_dir, sport.key, date)
    snaps_path = day / SNAPSHOTS_FILE
    if not snaps_path.exists():
        return {"verdict": "NO_SNAPSHOTS", "metrics": {}}
    snapshots: list[dict[str, Any]] = []
    unreadable = 0
    for line in snaps_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            snap = json.loads(line)
        except ValueError:
            # One torn line (a crash mid-append) must not take the sport's
            # whole day down; it is counted, not guessed at.
            unreadable += 1
            continue
        if isinstance(snap, dict) and "superbet_event_id" in snap:
            snapshots.append(snap)
        else:
            unreadable += 1
    events = latest_pre_kickoff(snapshots)
    # An event whose last pre-start record quotes nothing (run_shadow's empty
    # record) is still settled: its result grades the coupon's sport legs,
    # and settle_one may re-cut at Sofascore's earlier start and find the
    # last real pre-start price (review round 2, 2026-10-04: Kuanysh (K) -
    # Karaganda (K), a printed leg, would have been dropped). Counted only.
    no_lines = [eid for eid, ev in events.items() if not ev.sides]
    # SHADOW's pre-game player forecasts; an unreadable file is no forecast.
    try:
        from bet.sofa.player_model import PLAYER_MODEL_FILE, read_forecasts

        forecasts = read_forecasts(day / PLAYER_MODEL_FILE)
    except Exception:
        forecasts = []
    raw_by_event: dict[str, list[dict[str, Any]]] = {}
    for snap in snapshots:
        raw_by_event.setdefault(str(snap["superbet_event_id"]), []).append(snap)
    out = day / SETTLED_FILE
    done: dict[str, Any] = (
        json.loads(out.read_text(encoding="utf-8")).get("events", {})
        if out.exists()
        else {}
    )
    metrics: dict[str, Any] = {
        "events": len(events),
        "too_early": 0,
        "kept": 0,
        "errors": 0,
        "graded_sides": 0,
        "settled_now": 0,
        "unreadable_snapshot_lines": unreadable,
        "no_lines_at_last_record": len(no_lines),
        "after_cutoff": 0,
    }
    breaker_open = False
    seeds = coupon_sports.pinned_seed(runs_dir, sport.key, date)
    for eid, ev in sorted(events.items(), key=lambda kv: kv[1].kickoff_utc):
        # F7: the id SPORT_IDENTITY pinned before the match, where the
        # record has none yet.
        prev = coupon_sports.seeded(done.get(eid), seeds.get(str(eid)))
        kickoff = datetime.fromisoformat(ev.kickoff_utc.replace("Z", "+00:00"))
        if kickoff_before is not None and kickoff >= kickoff_before:
            metrics["after_cutoff"] += 1
            continue
        retry_players = bool(
            prev
            and prev["state"] == "SETTLED"
            and prev.get("player_retry")
            and at - kickoff <= GIVE_UP_AFTER
        )
        if prev and is_terminal(prev["state"]) and not retry_players:
            metrics["kept"] += 1
            continue
        if at - kickoff < SETTLE_AFTER:
            metrics["too_early"] += 1
            continue
        if breaker_open:
            metrics["errors"] += 1
            continue
        try:
            record = settle_one(
                ev,
                sport,
                resolver,
                client,
                cache,
                at,
                raw_by_event.get(eid),
                db_path=db_path,
                forecasts=forecasts,
                prev=prev,
            )
        except CircuitOpenError:
            breaker_open = True
            metrics["errors"] += 1
            continue
        except Exception as exc:
            record = {
                "match_name": ev.match_name,
                "team1": ev.team1,
                "team2": ev.team2,
                "kickoff_utc": ev.kickoff_utc,
                "tournament": ev.tournament,
                "priced_sides": len(ev.sides),
                "state": "ERROR",
                "error": f"{type(exc).__name__}: {exc}",
            }
        if record["state"] == "ERROR":
            # An exception or an empty /event alike: the run was not clean.
            metrics["errors"] += 1
            if prev and not retry_players:
                record = error_keeps_prev(prev, record)
        if retry_players and record["state"] != "SETTLED":
            # A retry for the player lines only: a failed attempt (a 403, the
            # game no longer in a listing) must never replace the graded
            # team lines already on file (review round 4, 2026-09-29).
            assert prev is not None
            done[eid] = {**prev, "player_retry_last_error": record["state"]}
            if record["state"] == "ID_CHANGED":
                # The old grades stay; the player lines are not asked again
                # against another match (B3), and the audit names it.
                done[eid]["id_changed_to"] = record.get("searched_sofascore_event_id")
                done[eid]["player_retry"] = False
            continue
        if is_retryable(record["state"]) and at - kickoff > GIVE_UP_AFTER:
            record = {**record, "state": "GAVE_UP", "gave_up_on": record["state"]}
        done[eid] = record
        metrics["graded_sides"] += len(record.get("graded") or [])
        if record["state"] == "SETTLED":
            metrics["settled_now"] += 1
    done, identity = reconcile_identity(runs_dir, sport.key, date, done, write=True)
    if identity:
        metrics["identity_changes"] = identity
    states: dict[str, int] = {}
    for rec in done.values():
        states[rec["state"]] = states.get(rec["state"], 0) + 1
    attempted = (metrics["events"] - metrics["kept"] - metrics["too_early"]
                 - metrics["after_cutoff"])
    # This run's, not the file's: games settled by an earlier run are "kept".
    settled_now = metrics["settled_now"]
    if breaker_open and attempted and metrics["errors"] >= attempted:
        verdict = "FAILED"
    elif metrics["errors"] or unreadable or (attempted and not settled_now):
        # Every game tried and none graded is not a clean day, whatever the
        # reason each one gives.
        verdict = "PARTIAL"
    else:
        verdict = "OK"
    return {
        "verdict": verdict,
        "metrics": {**metrics, "states": states},
        "output_path": str(out),
    }


def settle(
    date: str,
    resolver: SofaResolver,
    client: SofascoreClient,
    cache: SofaCache | None,
    runs_dir: str,
    at: datetime,
    sports: tuple[SportKey, ...] = tuple(SPORTS),
    db_path: str | None = None,
    kickoff_before: datetime | None = None,
) -> dict[str, Any]:
    per_sport = {
        key: settle_sport(
            SPORTS[key], date, resolver, client, cache, runs_dir, at, db_path,
            kickoff_before,
        )
        for key in sports
    }
    # A sport with no snapshots is a quiet day for that sport, not a fault;
    # nothing settled anywhere is.
    verdicts = [r["verdict"] for r in per_sport.values()]
    if all(v in ("FAILED", "NO_SNAPSHOTS") for v in verdicts):
        verdict = "FAILED"
    elif any(v in ("FAILED", "PARTIAL") for v in verdicts):
        verdict = "PARTIAL"
    else:
        verdict = "OK"
    return {"verdict": verdict, "metrics": per_sport}


def is_waiting(rec: dict[str, Any] | None) -> bool:
    """SHADOW_SETTLE will ask about this game again: no record yet, a
    retryable state, or a SETTLED game whose player lines wait for a box."""
    if rec is None:
        return True
    if is_retryable(rec.get("state")):
        return True
    return rec.get("state") == "SETTLED" and bool(rec.get("player_retry"))


def waiting_sports(
    runs_dir: str, date: str, sports: tuple[SportKey, ...] = tuple(SPORTS)
) -> list[SportKey]:
    """The sports of `date` SHADOW_SETTLE still has work on: snapshots, and a
    settled.json that is missing, unreadable or holds a game `is_waiting`.
    Offline - files only - so the morning sweep (B7) asks the bridge about
    nothing that is final."""
    out: list[SportKey] = []
    for key in sports:
        day = shadow_day_dir(runs_dir, key, date)
        if not (day / SNAPSHOTS_FILE).exists():
            continue
        path = day / SETTLED_FILE
        if not path.exists():
            out.append(key)
            continue
        try:
            events = json.loads(path.read_text(encoding="utf-8")).get("events", {})
        except (OSError, ValueError):
            out.append(key)
            continue
        if any(is_waiting(rec) for rec in events.values()):
            out.append(key)
    return out


def date_range(first: str, last: str) -> list[str]:
    day = datetime.strptime(first, "%Y-%m-%d")
    end = datetime.strptime(last, "%Y-%m-%d")
    out = []
    while day <= end:
        out.append(day.strftime("%Y-%m-%d"))
        day += timedelta(days=1)
    return out


def identity_only(
    runs_dir: str, date: str, sports: tuple[SportKey, ...] = tuple(SPORTS)
) -> dict[str, Any]:
    """The identity pass alone over a settled day's files - offline, no
    bridge (the D-c regrade of days settled before 2026-10-05)."""
    out: dict[str, Any] = {}
    for key in sports:
        path = shadow_day_dir(runs_dir, key, date) / SETTLED_FILE
        if not path.exists():
            continue
        events = json.loads(path.read_text(encoding="utf-8")).get("events", {})
        _, counts = reconcile_identity(runs_dir, key, date, events, write=True)
        out[key] = counts
    return out


def main() -> int:
    set_stage("SHADOW_SETTLE")
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--date")
    group.add_argument(
        "--sweep-from",
        help="with --sweep-to: settle every date in the range whose sports still "
        "have waiting games (shadow_daily's morning sweep of D-7..D-3)",
    )
    parser.add_argument("--sweep-to")
    parser.add_argument("--sport", choices=list(SPORTS), action="append")
    parser.add_argument(
        "--kickoff-before",
        help="with --date: settle only the games starting before this UTC "
        "time (ISO, e.g. 2026-10-24T05:00:00Z) - the previous day's loop "
        "grading the early games its coupon printed (epochs.SPORT_LATE_WINDOW)",
    )
    parser.add_argument(
        "--identity-only",
        action="store_true",
        help="offline: only the identity pass (MOVED_TO, DUPLICATE_*, WITHDRAWN) "
        "over the dates' settled files - no bridge, nothing re-settled",
    )
    args = parser.parse_args()
    if args.sweep_from and not args.sweep_to:
        parser.error("--sweep-from needs --sweep-to")
    if args.kickoff_before and not args.date:
        parser.error("--kickoff-before needs --date")
    kickoff_before = (
        datetime.fromisoformat(args.kickoff_before.replace("Z", "+00:00"))
        if args.kickoff_before else None
    )
    if kickoff_before is not None and kickoff_before.tzinfo is None:
        kickoff_before = kickoff_before.replace(tzinfo=UTC)
    config = SofaConfig.from_env()
    sports = tuple(args.sport) if args.sport else tuple(SPORTS)
    dates = [args.date] if args.date else date_range(args.sweep_from, args.sweep_to)
    if args.identity_only:
        for date in dates:
            print(
                "SOFA_SUMMARY: "
                + json.dumps(
                    {
                        "stage": "SHADOW_IDENTITY",
                        "date": date,
                        "changes": identity_only(config.runs_dir, date, sports),
                    }
                ),
                flush=True,
            )
        return 0
    plan_by_date: dict[str, tuple[SportKey, ...]] = {d: sports for d in dates}
    if not args.date:
        plan_by_date = {}
        for d in dates:
            waiting = waiting_sports(config.runs_dir, d, sports)
            if waiting:
                plan_by_date[d] = tuple(waiting)
        print(
            "SOFA_SUMMARY: "
            + json.dumps(
                {"stage": "SHADOW_SETTLE_SWEEP", "waiting": plan_by_date}
            ),
            flush=True,
        )
        if not plan_by_date:
            return 0
    client = SofascoreClient(config)
    cache = SofaCache(config)
    resolver = SofaResolver(config, client, cache)
    worst = 0
    for date, todo in plan_by_date.items():
        result = settle(
            date,
            resolver,
            client,
            cache,
            config.runs_dir,
            now(),
            todo,
            db_path=config.db_path,
            kickoff_before=kickoff_before,
        )
        print(
            "SOFA_SUMMARY: "
            + json.dumps({"stage": "SHADOW_SETTLE", "date": date, **result}),
            flush=True,
        )
        worst = max(worst, {"OK": 0, "PARTIAL": 1}.get(str(result["verdict"]), 2))
    return worst


if __name__ == "__main__":
    sys.exit(main())
