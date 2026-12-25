"""SAMPLES — build one metric sample per priced market (PLAN §6.1).

Only metrics that Superbet actually prices are sampled (A5): a sample for a
market nobody quotes is a call we paid for and cannot bet.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from bet.sofa import epochs, timeutil
from bet.sofa.cache import PROVISIONAL_FETCH_HOURS, SofaCache
from bet.sofa.client import SofascoreClient
from bet.sofa.comparability import (
    FRIENDLIES_PATH,
    SAME_COMPETITION_METRICS,
    is_awarded_event,
    is_friendly_event,
    is_knockout,
    pick_same_competition,
)
from bet.sofa.comparability import FRIENDLY_COMPETITION_IDS as _FRIENDLY_IDS
from bet.sofa.config import SofaConfig, config_path
from bet.sofa.contracts import (
    Fixture,
    FixtureOffer,
    FixtureSamples,
    GapEntry,
    GapReason,
    MetricSample,
    Observation,
    PlayerSample,
    Readiness,
)
from bet.sofa.epochs import IDENTITY_GATE_MARKER
from bet.sofa.errors import CircuitOpenError, ProviderError
from bet.sofa.market_mapper import (
    classify_market,
    derived_base,
    derived_side_metric,
)
from bet.sofa.men_friendly import (
    MEN_FRIENDLY_COMPETITION_ID,
    MEN_FRIENDLY_GOAL_METRICS,
    is_men_friendly_fixture,
    pick_friendly_window,
)
from bet.sofa.metrics import (
    FOOTBALL_METRICS,
    check_halves_identity,
    extract_flat_statistics,
    extract_metric,
    identity_failures,
    identity_gap_for_metric,
    infer_best_of,
    zero_pair_not_recorded,
)
from bet.sofa.players import (
    extract_player_metric,
    is_player_metric,
    match_player,
    match_player_by_inner_surname,
    match_player_by_slug,
    match_player_by_surname,
    match_player_by_tokens,
    match_player_by_transliteration,
    player_id_of,
    player_sample_key,
    squad_statistics,
    started,
)
from bet.sofa.players import position as squad_position
from bet.sofa.reserve_squads import (
    RESERVE_COMPETITIONS,
    TeamMatch,
    describe,
    reserve_event_ids,
)
from bet.sofa.sample_window import SampleWindow
from bet.sofa.schedule import fixture_schedule
from bet.sofa.settle import is_completed_event, surfaces_comparable
from bet.sofa.shot_detail import METRICS as SHOT_DETAIL_METRICS
from bet.sofa.superbet import SuperbetClient, odds_items
from bet.sofa.tennis_winner import RATING_ONLY_MARKETS

# Metrics whose only source is /event/{id}/incidents.
INCIDENT_METRICS = frozenset({"cards_points_total", "cards_points_for"})


# The friendly list and its reader live in comparability (one predicate for
# every history reader, 2026-10-04); re-exported here for the old importers.
FRIENDLY_COMPETITION_IDS: frozenset[int] = _FRIENDLY_IDS
_FRIENDLIES_PATH = FRIENDLIES_PATH


def _load_conflict_cut_friendly_ids() -> frozenset[int]:
    """The friendly ids the list adds under epochs.SAMPLE_CONFLICT_CUT_FROM_UTC
    (its `excluded_from_sample_conflict_cut`): the comparability list is read
    by every day alike, so an id added for a coming day sits apart and only
    SAMPLES reads it, only under the switch (coverage audit 2026-10-23, B4)."""
    try:
        raw = json.loads(FRIENDLIES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return frozenset()
    entries = raw.get("excluded_from_sample_conflict_cut") if isinstance(
        raw, dict) else None
    return frozenset(
        int(e["competition_id"]) for e in entries or []
        if isinstance(e, dict) and isinstance(e.get("competition_id"), int))


CONFLICT_CUT_FRIENDLY_IDS: frozenset[int] = _load_conflict_cut_friendly_ids()


def player_switches(fixture: Fixture) -> dict[str, bool]:
    """The coverage audit's player switches for a football fixture, by its
    (UTC) day and the build clock: P6 omitted_zero
    (epochs.PLAYER_OMITTED_ZERO_FROM_UTC), P5 slug_name
    (PLAYER_SLUG_NAME_FROM_UTC), P3 player_id (PLAYER_HISTORY_ANY_TEAM_FROM_UTC).
    Every other sport: all off."""
    day = fixture.kickoff_utc.strftime("%Y-%m-%d")
    football = fixture.sport == "football"
    return {
        "omitted_zero": football and epochs.player_omitted_zero(day),
        "slug_name": football and epochs.player_slug_name(day),
        "player_id": football and epochs.player_history_any_team(day),
    }


def conflict_cut_on(fixture: Fixture) -> bool:
    """epochs.sample_conflict_cut for the fixture's (UTC) day at the build
    clock - the day a football fixture is SAMPLES' day."""
    return epochs.sample_conflict_cut(fixture.kickoff_utc.strftime("%Y-%m-%d"))


def awarded_out_on(fixture: Fixture) -> bool:
    """epochs.awarded_excluded for the fixture's (UTC) day at the build
    clock: a result awarded at the table (comparability.is_awarded_event)
    is out of the sample, the pool and the peers' histories."""
    return epochs.awarded_excluded(fixture.kickoff_utc.strftime("%Y-%m-%d"))


def extra_time_samples_on(fixture: Fixture) -> bool:
    """epochs.extra_time_samples for a football fixture's (UTC) day at the
    build clock: the extra-time matches' 90-minute counts join its samples."""
    return fixture.sport == "football" and epochs.extra_time_samples(
        fixture.kickoff_utc.strftime("%Y-%m-%d"))


def _team_id(team: Mapping[str, Any]) -> int | None:
    value = team.get("id")
    return value if isinstance(value, int) else None


def _against(metric: str, sport: str, flat_stats: Any, incidents_json: Any,
             event: dict[str, Any], is_home: bool,
             extra_time: bool = False) -> float | None:
    """The opponent's value of a side metric ("_for") in the same match - the
    observation's "against" (audit 2026-10-13 B13); None for a total, a gap or
    a player metric."""
    if not metric.endswith("_for"):
        return None
    val = extract_metric(metric, sport, flat_stats, incidents_json, event,
                         not is_home, extra_time_regulation=extra_time)
    return None if isinstance(val, GapReason) else float(val)


def is_friendly_fixture(sport: str, competition_id: int | None) -> bool:
    """A football fixture played in an excluded competition (2026-10-01).

    The list kept friendlies out of the SAMPLES only, so a friendly could
    still be the fixture: 15 on 2026-10-01 (Club / U19 / U23 Friendly Games)
    carried 465 sheet rows and 16 VALUE rows, priced from league samples that
    describe a different game. COUPON and CONFIDENCE refuse them.
    """
    return (
        sport == "football"
        and competition_id is not None
        and competition_id in FRIENDLY_COMPETITION_IDS
    )

_NO_STATS_PATH = config_path("sofa_no_stats_tournaments.json")


def _load_no_stats_tournament_ids() -> frozenset[int]:
    """Tournaments for which /event/{id}/statistics has never answered 200.

    These are not on the board — they are the lower divisions, regional cups
    and friendlies that turn up in an *opponent's historical sample*, which is
    exactly where `board.load_excluded_tournament_ids` predicted they would be
    and why that list correctly ships empty. Measured on 2026-09-22 over one
    run's log: 3,806 of 26,493 live Sofascore requests were a 404 on this
    route, and 1,241 of them sat in tournaments that have never once served
    statistics across 35,815 cached events.

    Skipping is behaviourally identical to the 404 it replaces:
    ``extract_flat_statistics(None)`` returns ``{}`` either way, so the event
    contributes no observation. Nothing is defaulted to zero and nothing is
    written to the cache — a skip must not become a fact we claim to have
    measured.

    A missing or malformed config degrades to "skip nothing": the pipeline
    pays what it pays today, which is the safe direction.
    """
    try:
        raw = json.loads(_NO_STATS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return frozenset()
    entries = raw.get("tournaments", []) if isinstance(raw, dict) else []
    ids: set[int] = set()
    for entry in entries:
        if isinstance(entry, dict) and isinstance(entry.get("id"), int):
            ids.add(entry["id"])
        elif isinstance(entry, int):
            ids.add(entry)
    return frozenset(ids)


NO_STATS_TOURNAMENT_IDS: frozenset[int] = _load_no_stats_tournament_ids()


def statistics_are_hopeless(event: dict[str, Any]) -> bool:
    """True when this event's tournament has never served statistics.

    The event's own payload wins over the list. ``hasEventPlayerStatistics``
    is True for 11,574 cached events and only 20 of those lacked statistics
    (0.2%), and it is True for *none* of the 1,241 events this list skips — so
    honouring it costs nothing today and is the valve that lets a tournament
    which starts publishing back in before the next fit.
    """
    if event.get("hasEventPlayerStatistics") is True:
        return False
    tournament = event.get("tournament") or {}
    unique = tournament.get("uniqueTournament") or {}
    return unique.get("id") in NO_STATS_TOURNAMENT_IDS


def metrics_from_offer(offer: FixtureOffer | None) -> set[str]:
    """Canonical metric names the pre-sample OFFER already found a price for.

    This is what makes the pre-sample OFFER a gate rather than a dead stage
    (F19). The A4 docstring claimed the offer was read twice "so we only pay
    for metrics somebody actually prices", but nothing read the artifact:
    SAMPLES built its own SuperbetClient and asked Superbet again, once per
    fixture, ~600 requests a day to re-learn what 04_offer.json already said.
    """
    if offer is None:
        return set()
    wanted: set[str] = set()
    for rung in offer.rungs:
        # F54. A player metric is not read from /statistics and has no
        # reading in `extract_metric`; asking for it there would return
        # STAT_KEY_ABSENT once per historical event per player and bury the
        # real gaps under thousands of invented ones.
        # `players_from_offer` collects these instead.
        if is_player_metric(rung.market):
            continue
        # D2: the tennis match winner is priced by the rating alone - no
        # sample is built or read for it (bet.sofa.tennis_winner).
        if rung.market in RATING_ONLY_MARKETS:
            continue
        # A derived market is named for the question it asks
        # ("handicap_games"), not for the sample it needs
        # ("games_won_for"). Passing the market name through means SAMPLES
        # never builds the metric, SHEET then reports STAT_KEY_ABSENT, and the
        # whole family goes unpriced while looking like a provider gap. 863
        # tennis rungs were lost exactly this way on 2026-09-18 (F40).
        base = derived_base(rung.market)
        if base is not None:
            wanted.add(derived_side_metric(base))
            continue
        wanted.add(rung.market)
    return wanted


def players_from_offer(offer: FixtureOffer | None) -> dict[str, set[str]]:
    """``{metric: {player as Superbet writes him}}`` for the player rungs.

    The companion to `metrics_from_offer`, and separate from it for the same
    reason the family needed its own classifier: the subject is a person, not
    a side, and a fixture carries as many of them as Superbet chose to quote.

    Only what is priced (A5). A squad list is one request per historical
    event; paying it for players nobody offers a line on would be the whole
    squad's worth of calls for nothing.
    """
    wanted: dict[str, set[str]] = {}
    if offer is None:
        return wanted
    for rung in offer.rungs:
        if is_player_metric(rung.market) and rung.subject:
            wanted.setdefault(rung.market, set()).add(rung.subject)
    return wanted


def fetch_available_metrics(
    fixture: Fixture, superbet_client: SuperbetClient
) -> set[str]:
    """Ask Superbet directly which metrics it prices for this fixture.

    The fallback for a fixture the offer artifact does not cover. Prefer
    metrics_from_offer: it costs nothing.
    """
    available_metrics: set[str] = set()
    failures: list[str] = []
    for s_id in fixture.superbet_event_ids:
        # One listing's error is that listing's, as in OfferFetcher: Superbet
        # raises curl_cffi's HTTPError (not a ProviderError) on a removed
        # event, and escaping here it took the whole SAMPLES stage down after
        # every other fixture had finished (review 2026-10-01).
        try:
            payload = superbet_client.event_odds(s_id)
        except Exception as exc:  # noqa: BLE001 - one listing, not the stage
            failures.append(f"{s_id}: {type(exc).__name__}: {exc}")
            continue
        for item in odds_items(payload):
            classified = classify_market(item.get("marketName"))
            if classified:
                available_metrics.add(classified[0])
    # Every listing raised: Superbet gave no answer, which is not "nothing is
    # priced". Returning the empty set blocked the fixture NO_PRICE, which is
    # not a provider fault, so SAMPLES dropped its previous good sample
    # instead of carrying it over (review 2026-10-02). A ProviderError is
    # blocked PROVIDER_ERROR by process_fixture_samples - still one fixture,
    # never the stage.
    if fixture.superbet_event_ids and len(failures) == len(fixture.superbet_event_ids):
        raise ProviderError(
            "every Superbet listing failed: " + "; ".join(failures)[:500]
        )
    return available_metrics


def fixture_round_event(fixture: Fixture) -> dict[str, Any]:
    """The fixture's round as the event shape comparability.is_knockout reads
    (roundInfo and the stage name the Fixture keeps)."""
    return {
        "roundInfo": {
            "cupRoundType": fixture.cup_round_type,
            "name": fixture.round_name or "",
        },
        "tournament": {"name": fixture.competition_name},
    }


def _competition_id(event: dict[str, Any]) -> int | None:
    value = event.get("tournament", {}).get("uniqueTournament", {}).get("id")
    return int(value) if isinstance(value, int) else None


# Indexed events read per entity (listing_index.py): the reach of the five
# pages the walk below may read (~30 events each), with room for the events a
# surface or format filter refuses.
INDEXED_HISTORY_LIMIT = 200


def get_historical_events(
    client: SofascoreClient,
    cache: SofaCache,
    entity_id: int,
    sport: str,
    fixture: Fixture,
    config: SofaConfig,
    gaps: list[GapEntry] | None = None,
    pool_out: list[dict[str, Any]] | None = None,
    pool_friendly_competition: int | None = None,
    conflict_cut: bool | None = None,
) -> list[dict[str, Any]]:
    """The last ``sample_n`` finished events for ``entity_id`` before kickoff.

    The listing goes through the TTL cache: a second run of the same day must
    not re-fetch pages it already holds (E2/T13).

    ``pool_out``, when given (football), receives every admissible event the
    read pages and the listed-event index hold, newest first and through the
    same finish_history - the pool a goal sample is picked from
    (comparability.SAME_COMPETITION_METRICS). It costs no request: the pages
    are the ones this walk read and the index is local.

    ``pool_friendly_competition`` (epochs.MEN_FRIENDLY_SAMPLE_WINDOW, an 851
    fixture only): the pool - never the sample proper - also admits that
    friendly competition's matches (bet.sofa.men_friendly). None: the pool
    is what it always was.

    ``conflict_cut`` (epochs.SAMPLE_CONFLICT_CUT_FROM_UTC; None: the switch
    at the fixture's day and the build clock): a two-squad clash cuts the
    sample proper at the clash (finish_history ``conflict_cut``) and the
    friendlies of CONFLICT_CUT_FRIENDLY_IDS are out of the sample and the
    pool. False: the old rule exactly.
    """
    if conflict_cut is None:
        conflict_cut = sport == "football" and conflict_cut_on(fixture)
    awarded_out = awarded_out_on(fixture)
    events: list[dict[str, Any]] = []
    # The pool's friendly matches (pool_friendly_competition), kept apart from
    # the sample proper.
    pool_friendlies: list[dict[str, Any]] = []
    page = 0
    # Reported once per entity, not once per rejected event.
    surface_unknown_reported = False
    # Ids of everything the pages listed, admitted or not, and each read
    # page's (newest, oldest) start - the time span it covers.
    page_ids: set[int] = set()
    spans: list[tuple[int, int]] = []

    def admit(event: dict[str, Any], report: bool = True,
              friendly_ok: bool = False) -> bool:
        """Whether one listed event may enter the sample (gaps say why not,
        unless ``report`` is False - the pool's second look at an event).
        ``friendly_ok``: a match of pool_friendly_competition passes the
        friendly exclusion (the pool's look only)."""
        nonlocal surface_unknown_reported
        # A walkover or retirement is `finished` but did not produce a
        # comparable result; it must not enter a sample (L31).
        if not is_completed_event(event):
            # L14: a gate nobody can see looks like missing data. An event
            # dropped because it never produced a comparable result is a
            # known reason, so say so instead of silently shortening the
            # sample.
            if gaps is not None and report:
                status = event.get("status", {}).get("type", "unknown")
                code = event.get("status", {}).get("code")
                # "status=finished" under a reason called NOT_FINISHED read
                # as a contradiction; it is a retirement or walkover.
                what = (
                    f"finished abnormally (status code {code}: retirement, "
                    "walkover or similar)"
                    if str(status).lower() == "finished"
                    else f"status={status}"
                )
                gaps.append(
                    GapEntry(
                        reason=GapReason.EVENT_NOT_FINISHED,
                        metric="all",
                        detail=(
                            f"event {event.get('id')} {what} "
                            f"excluded from entity {entity_id} sample"
                        ),
                    )
                )
            return False
        # epochs.AWARDED_EXCLUDED_FROM_UTC: status 100 "Ended" with a score
        # awarded at the table (Maardu's 0-0 walkovers, 2026-10-29) - no
        # match was played, so it is no observation of either side.
        if awarded_out and is_awarded_event(event):
            if gaps is not None and report:
                gaps.append(
                    GapEntry(
                        reason=GapReason.EVENT_NOT_FINISHED,
                        metric="all",
                        detail=(
                            f"event {event.get('id')} awarded (isAwarded, "
                            "not played) excluded from entity "
                            f"{entity_id} sample"
                        ),
                    )
                )
            return False

        start_ts = event.get("startTimestamp")
        if not start_ts:
            return False
        # T12: an event at or after our kickoff is the future leaking in.
        if datetime.fromtimestamp(start_ts, UTC) >= fixture.kickoff_utc:
            return False

        # A friendly, a pre-season tournament or an exhibition describes a
        # different game in every sport (comparability, 2026-10-04: the
        # Torneio de Verao entered Chaves' sample as a league match).
        if is_friendly_event(event, sport) and not (
            friendly_ok and pool_friendly_competition is not None
            and _competition_id(event) == pool_friendly_competition
        ):
            return False
        # epochs.SAMPLE_CONFLICT_CUT_FROM_UTC: the friendlies added for it
        if (conflict_cut and sport == "football"
                and _competition_id(event) in CONFLICT_CUT_FRIENDLY_IDS):
            return False

        if sport == "tennis":
            # groundType IS on the listing (30/30 in the recorded payload);
            # a clay match does not describe a hard-court match (§5.7).
            #
            # When OUR fixture's surface is unknown the `!=` below is not
            # a surface filter at all — it keeps only past matches whose
            # surface is also unknown, which is almost none, and empties
            # the sample without saying why. That is the L14 failure the
            # block above exists to prevent, so it gets the same
            # treatment: refuse the comparison and record the reason.
            #
            # 2026-09-21, corrected after review: six fixtures had no
            # surface (all UTR Pro Tennis Tour Norfolk). Five were blocked
            # upstream for NO_PRICE, but 17132335 was PRICED and did reach
            # sampling — so the case is live, not hypothetical. It still
            # recorded no SURFACE_UNKNOWN that day, because
            # `is_completed_event` above rejected every candidate first
            # and the loop never got here. The guard is therefore correct
            # but UNPROVEN on live data: a fixture can still report
            # THIN_SAMPLE when the real reason is that its surface is
            # unknown.
            if fixture.ground_type is None:
                if gaps is not None and not surface_unknown_reported:
                    gaps.append(
                        GapEntry(
                            reason=GapReason.SURFACE_UNKNOWN,
                            metric="all",
                            detail=(
                                "fixture has no groundType; a sample "
                                "cannot be checked for surface "
                                "comparability"
                            ),
                        )
                    )
                    surface_unknown_reported = True
                return False
            if not surfaces_comparable(
                event.get("groundType"), fixture.ground_type
            ):
                return False
            # defaultPeriodCount is NOT on the listing, so the format is
            # derived from sets won. None means "cannot tell" — and an
            # unknown format is not a match for a known one.
            if fixture.default_period_count is not None:
                if infer_best_of(event) != fixture.default_period_count:
                    return False

        home_id = event.get("homeTeam", {}).get("id")
        away_id = event.get("awayTeam", {}).get("id")
        if home_id != entity_id and away_id != entity_id:
            return False

        return True

    fixture_competition: int | None = getattr(fixture, "competition_id", None)

    def pool_friendly(event: dict[str, Any]) -> None:
        """An event the sample refused: into the pool when it is a match of
        pool_friendly_competition the pool admits."""
        if (pool_friendly_competition is not None
                and _competition_id(event) == pool_friendly_competition
                and admit(event, report=False, friendly_ok=True)):
            pool_friendlies.append(event)

    def usable(candidates: list[dict[str, Any]]) -> int:
        """Candidates that can enter the sample: one listing per match, and
        in football none a second squad played (reserve_squads)."""
        kept = one_listing_per_match(candidates)
        if sport == "football":
            reserve, _ = second_squad_matches(
                kept, fixture_competition, int(fixture.kickoff_utc.timestamp())
            )
            kept = [e for e in kept if e.get("id") not in reserve]
        return len(kept)

    while len(events) < config.sample_n and page < 5:
        cached = cache.get_entity_events(entity_id, "last", page)
        if cached is not None:
            payload: dict[str, Any] | None = cached
        else:
            fetched = client.entity_events(entity_id, "last", page)
            payload = fetched
            if fetched:
                cache.save_entity_events(entity_id, "last", page, fetched)

        page_events = (payload or {}).get("events") or []
        if not page_events:
            break

        for event in page_events:
            # No early break on len(events). Sofascore returns each page
            # **ascending** — oldest first — measured 296 of 296 cached page-0
            # listings. Taking the first `sample_n` therefore took the ten
            # *oldest* of the thirty most recent, which is how a player was
            # priced off matches from thirteen months earlier while three
            # matches from the same tournament that week sat unread in the
            # same payload (F46). The page is bounded at ~30 events, so
            # scanning all of it costs nothing; the recency cut happens once,
            # after the loop.
            if isinstance(event.get("id"), int):
                page_ids.add(event["id"])
            if admit(event):
                events.append(event)
            else:
                pool_friendly(event)
        starts = [e["startTimestamp"] for e in page_events
                  if isinstance(e, dict) and isinstance(e.get("startTimestamp"), int)]
        if starts:
            spans.append((max(starts), min(starts)))

        # Pages go backwards in time (page 0 is the most recent block), so
        # another page can only add older matches. Stop as soon as this page
        # has produced enough candidates — the request count is unchanged
        # from before the fix.
        page += 1
        if usable(events) >= config.sample_n:
            break

    # The listed-event index (listing_index.py) holds matches that slid out of
    # every cached page when a newer page 0-2 was saved over the old ones.
    # Such a match lies strictly between page k's oldest start and page k+1's
    # newest (the shallower page was re-saved after it slid), or beyond the
    # deepest page read. An indexed event *inside* a read page's own span is
    # one Sofascore no longer lists there - removed, or re-listed under
    # another id - and the index never forgets, so it is not added (F4). Ids
    # the pages listed are never added either: a page inside its TTL is the
    # fresher copy. Beyond the deepest page only tops up a sample the pages
    # left short, without a request.
    #
    # No page read at all (page 0 neither cached nor served): the walk says
    # nothing about this entity's listing today, so the index does not stand
    # in for it - a sample built from the index alone would carry no gap and
    # look like a fresh read (F2). The gap says why the side is empty.
    # Empty index: nothing is added and the sample is what it always was.
    if not spans:
        if gaps is not None:
            gaps.append(
                GapEntry(
                    reason=GapReason.PROVIDER_ERROR,
                    metric="all",
                    detail=(
                        f"entity {entity_id}: listing page 0 unavailable "
                        "(not cached, no events served); the listed-event "
                        "index is not read without a page"
                    ),
                )
            )
    else:
        short = usable(events) < config.sample_n
        deepest_oldest = spans[-1][1]
        windows = [(older[0], newer[1])
                   for newer, older in zip(spans, spans[1:], strict=False)]
        for event in cache.get_listed_events(
            entity_id, "last", int(fixture.kickoff_utc.timestamp()),
            INDEXED_HISTORY_LIMIT,
        ):
            if event["id"] in page_ids:
                continue
            start = event.get("startTimestamp")
            if not isinstance(start, int):
                continue
            in_gap = any(lo < start < hi for lo, hi in windows)
            beyond = start < deepest_oldest
            if not (in_gap or (short and beyond)):
                continue
            page_ids.add(event["id"])
            if admit(event):
                events.append(event)
            else:
                pool_friendly(event)

    if pool_out is not None and sport == "football" and spans:
        # Every admissible match the read pages and the index hold, under the
        # index rule above (an indexed event inside a read page's span is one
        # Sofascore no longer lists there), without the "short" condition.
        pool = list(events) + pool_friendlies
        pooled = {e.get("id") for e in pool}
        deepest_oldest = spans[-1][1]
        windows = [(older[0], newer[1])
                   for newer, older in zip(spans, spans[1:], strict=False)]
        for event in cache.get_listed_events(
            entity_id, "last", int(fixture.kickoff_utc.timestamp()),
            INDEXED_HISTORY_LIMIT,
        ):
            start = event.get("startTimestamp")
            if event.get("id") in pooled or not isinstance(start, int):
                continue
            listed_here = event.get("id") in page_ids
            in_gap = any(lo < start < hi for lo, hi in windows)
            if listed_here or not (in_gap or start < deepest_oldest):
                continue
            if admit(event, report=False,
                     friendly_ok=pool_friendly_competition is not None):
                pool.append(event)
                pooled.add(event.get("id"))
        # cut_at_conflict: the pool reaches years back (five pages and the
        # index), so a two-squad clash long before the newest ten emptied the
        # whole pool and the goal sample fell back to the newest ten without
        # a word (2026-10-05: Eastbourne Borough - Sussex Senior Cup and
        # National League South on one day in February 2026; AS Nestos
        # Chrysoupolis - two matches 23.5 h apart in 2025). The pool keeps
        # the stretch after the newest clash instead; the cache replay the
        # curves are fitted on (calibrate_from_cache.recent_for) runs no
        # two-squad check on a history at all.
        pool_out.extend(
            finish_history(
                pool, entity_id, sport, fixture_competition,
                int(fixture.kickoff_utc.timestamp()), len(pool) + 1, None,
                cut_at_conflict=True,
            )
        )

    return finish_history(
        events, entity_id, sport, fixture_competition,
        int(fixture.kickoff_utc.timestamp()), config.sample_n, gaps,
        conflict_cut=conflict_cut,
    )


def finish_history(
    events: list[dict[str, Any]],
    entity_id: int,
    sport: str,
    fixture_competition: int | None,
    kickoff_ts: int,
    sample_n: int,
    gaps: list[GapEntry] | None = None,
    *,
    cut_at_conflict: bool = False,
    conflict_cut: bool = False,
) -> list[dict[str, Any]]:
    """The admitted events of one side, made into its sample.

    One listing per match; in football the second squad's matches out (or
    no sample at all when the fixture is the second squad's), one squad per
    entity; then the newest `sample_n`, newest first. Its own function so
    the cache replay (calibrate_from_cache, player markets) builds a side's
    history with exactly this code rather than a copy of it.

    ``cut_at_conflict`` (the goal-sample pool only): a two-squad clash keeps
    the matches after the newest clashing pair instead of emptying the side.
    The sample proper keeps the old rule - its candidates are the pages the
    walk read, so a clash there is a clash near the sample.

    ``conflict_cut`` (the sample proper, epochs.SAMPLE_CONFLICT_CUT_FROM_UTC):
    a clash cuts the side at the newest clashing pair, as the pool does, and
    the side keeps its newest ``sample_n`` matches after it - only when there
    are ``sample_n`` of them, so a cut sample is exactly the newest-ten the
    cache replay the curves are fitted on reads (calibrate_from_cache runs no
    two-squad check); fewer, and the side is left empty as before. The
    "near the sample" argument did not hold: 12 fixtures in 3 days, 7 of
    them over a clash older than four months (Bayern U19, Spax Cup
    2016-05-15; docs/sofa/history/AUDYT_POKRYCIA_2026-10-23.md, B4).
    """
    # The sample is the most recent `sample_n`, newest first.
    events = one_listing_per_match(events)
    if sport == "football":
        # Before one_squad_per_entity: a second squad's match a day from the
        # first team's is that guard's "two squads" too, and once the second
        # squad's matches are out the first team's listing is clean.
        reserve, fixture_is_reserve = second_squad_matches(
            events, fixture_competition, kickoff_ts
        )
        if fixture_is_reserve:
            if gaps is not None:
                gaps.append(
                    GapEntry(
                        reason=GapReason.RESERVE_SQUAD,
                        metric="all",
                        detail=(
                            f"entity {entity_id}: the fixture's competition "
                            f"{fixture_competition} is played by its second "
                            "squad under the first team's id; side left empty"
                        ),
                    )
                )
            return []
        if reserve:
            if gaps is not None:
                gaps.append(
                    GapEntry(
                        reason=GapReason.RESERVE_SQUAD,
                        metric="all",
                        detail=(
                            f"entity {entity_id}: matches its second squad "
                            "played under the first team's id excluded ("
                            + describe(_team_matches(events), reserve)
                            + ")"
                        ),
                    )
                )
            events = [e for e in events if e.get("id") not in reserve]
        events, conflict, after = _one_squad(events, entity_id)
        while conflict is not None and cut_at_conflict and after is not None:
            events, conflict, after = _one_squad(
                [e for e in events if int(e.get("startTimestamp") or 0) > after],
                entity_id,
            )
        if conflict is not None and conflict_cut and after is not None:
            cut = events
            left: str | None = conflict
            cut_after: int | None = after
            while left is not None and cut_after is not None:
                cut, left, cut_after = _one_squad(
                    [e for e in cut
                     if int(e.get("startTimestamp") or 0) > cut_after],
                    entity_id,
                )
            if left is None and len(cut) >= sample_n:
                if gaps is not None:
                    gaps.append(
                        GapEntry(
                            reason=GapReason.ENTITY_CONFLICT,
                            metric="all",
                            detail=(
                                f"entity {entity_id}: {conflict}; sample cut "
                                f"at the clash, {len(cut)} matches after it "
                                "(epochs.SAMPLE_CONFLICT_CUT_FROM_UTC)"
                            ),
                        )
                    )
                events, conflict = cut, None
        if conflict is not None:
            if gaps is not None:
                gaps.append(
                    GapEntry(
                        reason=GapReason.ENTITY_CONFLICT,
                        metric="all",
                        detail=f"entity {entity_id}: {conflict}; side left empty",
                    )
                )
            return []
    events.sort(key=lambda e: e.get("startTimestamp") or 0, reverse=True)
    return events[:sample_n]


def _team_matches(events: list[dict[str, Any]]) -> list[TeamMatch]:
    out: list[TeamMatch] = []
    for e in events:
        eid, ts, comp = e.get("id"), e.get("startTimestamp"), _competition_id(e)
        if isinstance(eid, int) and isinstance(ts, int) and comp is not None:
            out.append(TeamMatch(eid, ts, comp))
    return out


def second_squad_matches(
    events: list[dict[str, Any]],
    competition_id: int | None,
    kickoff_ts: int,
    listed: Mapping[int, frozenset[int]] | None = None,
) -> tuple[frozenset[int], bool]:
    """(ids of the side's listed matches its second squad played, whether the
    fixture itself - ``competition_id`` at ``kickoff_ts`` - is the second
    squad's). The rule and its measurement: reserve_squads."""
    matches = _team_matches(events)
    probe = (kickoff_ts, competition_id) if competition_id is not None else None
    found = reserve_event_ids(
        matches, RESERVE_COMPETITIONS if listed is None else listed, probe
    )
    return found - {-1}, -1 in found


# No football side plays two matches inside a day. Two in an entity's listing
# mean one id carries two squads - or one match listed twice against an
# opponent filed under two ids, which one_listing_per_match cannot see.
MIN_HOURS_BETWEEN_MATCHES = 24
# The same result this close is one match re-listed even when the opponent's
# id and name both differ (Naft Masjed Soleyman 1-0 at 10:30 and at 11:30 on
# 2026-01-03, "Arka Alborz" and "Arka City FC").
RELISTED_WITHIN_HOURS = 3


def _goals_for_against(event: dict[str, Any], entity_id: int) -> tuple[Any, Any]:
    home, away = _score(event)
    if event.get("homeTeam", {}).get("id") == entity_id:
        return home, away
    return away, home


def _opponent(event: dict[str, Any], entity_id: int) -> tuple[Any, str]:
    other = (
        event.get("awayTeam", {})
        if event.get("homeTeam", {}).get("id") == entity_id
        else event.get("homeTeam", {})
    )
    return other.get("id"), str(other.get("name") or "").casefold()


def one_squad_per_entity(
    events: list[dict[str, Any]], entity_id: int
) -> tuple[list[dict[str, Any]], str | None]:
    """Collapse a re-listed match; name an entity that is two squads.

    Two matches of one side less than MIN_HOURS_BETWEEN_MATCHES apart are,
    measured on 2026-10-01's 111 football fixtures, one of three things:
    - one match re-listed: the same opponent and the same score a day apart
      (Hapoel Marmorek - FC Tzeirey Tira, 0-0 on 2026-01-09 10:45 and again
      on 01-10 10:00, a postponement kept twice), or the same kick-off and
      the same score against an opponent filed under two ids and two names
      (Hapoel Ironi Karmiel, 2026-09-04 11:45, "Hapoel Bnei Jat United" and
      "Hapoel Ihud Bnei Jatt F.C."), or the same score within
      RELISTED_WITHIN_HOURS - the (day, pair) key of
      one_listing_per_match sees neither. Kept once, the lowest id;
    - the same opponent with two different scores: nothing says which is the
      match, so neither stays (one_listing_per_match's rule);
    - anything else: two squads under one id - France / Slovenia / Türkiye /
      Switzerland / Poland U19 (two qualifiers a day, different opponents),
      Deportivo Santo Domingo 414281 (LigaPro Serie B and the amateur
      Ascenso Nacional, 19:00 and 21:30 on 2026-09-11). The side then has
      no sample, because its listing describes two teams.
    """
    kept, conflict, _ = _one_squad(events, entity_id)
    return kept, conflict


def _one_squad(
    events: list[dict[str, Any]], entity_id: int
) -> tuple[list[dict[str, Any]], str | None, int | None]:
    """one_squad_per_entity, plus on a clash the start of the later match of
    the first clashing pair (walking oldest first); None without a clash."""

    def start(e: dict[str, Any]) -> int:
        return int(e.get("startTimestamp") or 0)

    ordered = sorted(events, key=lambda e: (start(e), e.get("id") or 0))
    kept: list[dict[str, Any]] = []
    dropped: set[int] = set()
    for event in ordered:
        clash = next(
            (
                p
                for p in reversed(kept)
                if (start(event) - start(p)) / 3600 < MIN_HOURS_BETWEEN_MATCHES
            ),
            None,
        )
        if clash is None:
            kept.append(event)
            continue
        same_result = _goals_for_against(event, entity_id) == _goals_for_against(
            clash, entity_id
        )
        opp_a, opp_b = _opponent(event, entity_id), _opponent(clash, entity_id)
        same_opponent = (opp_a[0] is not None and opp_a[0] == opp_b[0]) or (
            bool(opp_a[1]) and opp_a[1] == opp_b[1]
        )
        close = (start(event) - start(clash)) / 3600 <= RELISTED_WITHIN_HOURS
        if same_result and (same_opponent or close):
            continue  # one match re-listed: the lower id stays
        if same_opponent:
            dropped.add(id(clash))  # two scores for one match: neither stays
            continue
        gap_h = (start(event) - start(clash)) / 3600
        return events, (
            f"events {clash.get('id')} and {event.get('id')} are {gap_h:.1f} h "
            "apart against different opponents - one id, two squads"
        ), start(event)
    return [e for e in kept if id(e) not in dropped], None, None


def _match_key(
    event: dict[str, Any], field: str
) -> tuple[str, frozenset[Any]] | None:
    start_ts = event.get("startTimestamp")
    home = event.get("homeTeam", {}).get(field)
    away = event.get("awayTeam", {}).get(field)
    if not start_ts or home is None or away is None:
        return None
    if field == "name":
        home, away = str(home).casefold(), str(away).casefold()
    day = datetime.fromtimestamp(start_ts, UTC).date().isoformat()
    return day, frozenset((home, away))


def _score(event: dict[str, Any]) -> tuple[Any, Any]:
    return (
        event.get("homeScore", {}).get("current"),
        event.get("awayScore", {}).get("current"),
    )


def one_listing_per_match(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One entry per physical match: the same two sides on the same UTC day.

    Sofascore lists some matches twice under two event ids - same teams, same
    kick-off, same tournament, or a cup tie mirrored into a "friendly"
    tournament. Measured 2026-09-26/27: 16 of 1,280 and 12 of 970 sample
    sides carried such a pair (APS Zakynthos - APO Ellas Syrou, 17056234 and
    17079707; the Republika Srpska league; the Japan Regional League), and
    the sample counted the one match twice - a double weight on one result
    and a spread that looks tighter than it is.

    Copies that agree on the score collapse to the lowest event id. Copies
    that DISAGREE (FK Zlatibor Cajetina - Jedinstvo Putevi, 3-0 in the Kup
    OFS Uzice listing, 1-1 in the "Serbia Friendly Games" one, same
    timestamp) cannot both be the match and nothing says which is, so neither
    enters the sample.

    Matched on the two team ids, then on the two team names: the Japan
    Regional League lists one match in two tournaments under two different
    entity ids for the same club (Gakunan F Mosuperio, 16365146 and
    16189754, two hours apart on 2026-05-17), and only the names agree.
    """
    return _collapse(_collapse(events, "id"), "name")


def _collapse(events: list[dict[str, Any]], field: str) -> list[dict[str, Any]]:
    groups: dict[tuple[str, frozenset[Any]], list[dict[str, Any]]] = {}
    keyless: list[dict[str, Any]] = []
    for event in events:
        key = _match_key(event, field)
        if key is None:
            keyless.append(event)
        else:
            groups.setdefault(key, []).append(event)
    kept = list(keyless)
    for copies in groups.values():
        if len({_score(e) for e in copies}) > 1:
            continue
        kept.append(min(copies, key=lambda e: e.get("id") or 0))
    return kept


def fetch_lineups(
    client: SofascoreClient, cache: SofaCache, event: dict[str, Any]
) -> dict[str, Any] | None:
    """Per-player statistics for one historical event, cached forever (F54).

    ``{}`` — asked, nothing there — is cached like any other answer, so a
    tournament that publishes no squads costs one request per event once and
    never again.
    """
    event_id = int(event["id"])
    cached = cache.get_event_lineups(event_id)
    if cached is not None:
        return cached or None
    fetched = client.event_lineups(event_id)
    payload = fetched if isinstance(fetched, dict) else None
    status_type = event.get("status", {}).get("type", "finished")
    if status_type in ("finished", "canceled", "abandoned"):
        cache.save_event_lineups(event_id, payload, status_type)
    return payload


def fetch_shotmap(
    client: SofascoreClient, cache: SofaCache, event: dict[str, Any]
) -> dict[str, Any] | None:
    """Every shot of one historical event (epochs.SHOT_DETAIL_MARKETS), cached
    forever like the lineups: ``{}`` - asked, nothing there - is a fact and is
    not paid for again; a non-terminal event is not saved."""
    event_id = int(event["id"])
    cached = cache.get_event_extra(event_id, "shotmap")
    if cached is not None:
        return cached or None
    fetched = client.event_shotmap(event_id)
    payload = fetched if isinstance(fetched, dict) else None
    status_type = event.get("status", {}).get("type", "finished")
    if status_type in ("finished", "canceled", "abandoned"):
        cache.save_event_extra(event_id, "shotmap", payload, status_type)
    return payload


def fetch_point_by_point(
    client: SofascoreClient, cache: SofaCache, event: dict[str, Any],
    refetch: bool = False,
) -> dict[str, Any] | None:
    """Every game of one finished tennis match (epochs.TENNIS_AFTER_GAMES).
    A payload with games is cached for good; an empty answer only once the
    match is older than PROVISIONAL_FETCH_HOURS - Sofascore may still be
    writing it, and an early ``{}`` would never be asked again. ``refetch``
    (run_settle --refetch-stat-gaps) asks past the cache; an empty answer then
    leaves a cached payload in place."""
    event_id = int(event["id"])
    held = cache.get_event_extra(event_id, "point_by_point")
    cached = None if refetch else held
    if cached is not None:
        return cached or None
    fetched = client.event_point_by_point(event_id)
    payload = fetched if isinstance(fetched, dict) else None
    if not (payload or {}).get("pointByPoint"):
        payload = None
        if held:
            return held
    status_type = event.get("status", {}).get("type", "finished")
    started_at = float(event.get("startTimestamp") or 0)
    age_h = (timeutil.now().timestamp() - started_at) / 3600
    if status_type in ("finished", "canceled", "abandoned") and (
            payload is not None or age_h > PROVISIONAL_FETCH_HOURS):
        cache.save_event_extra(event_id, "point_by_point", payload, status_type)
    return payload


def process_historical_event(
    client: SofascoreClient,
    cache: SofaCache,
    event: dict[str, Any],
    entity_id: int,
    sport: str,
    metrics_to_collect: set[str],
    fixture: Fixture,
    want_lineups: bool = False,
    want_shotmap: bool = False,
    per_family_identity: bool = False,
    omitted_zero: bool = False,
    slug_name: bool = False,
    player_id: bool = False,
) -> dict[str, Any]:
    """One historical match's observations for ``metrics_to_collect``.

    ``per_family_identity`` (epochs.IDENTITY_GATE_PER_FAMILY): an internal
    identity the payload fails blocks only the metrics of its family
    (metrics.identity_gap_for_metric); off, any failure blocks every metric.

    ``omitted_zero`` / ``slug_name`` / ``player_id``
    (epochs.PLAYER_OMITTED_ZERO_FROM_UTC / PLAYER_SLUG_NAME_FROM_UTC /
    PLAYER_HISTORY_ANY_TEAM_FROM_UTC): passed to players.squad_statistics.
    """
    event_id = event["id"]

    # With the kick-off, an early cards-only snapshot is asked again once the
    # match is old enough for Sofascore to have filled it in (see cache.py).
    start = event.get("startTimestamp")
    cached_stats = cache.get_event_stats(
        event_id, kickoff_ts=int(start) if isinstance(start, (int, float)) else None
    )
    needs_incidents = sport == "football" and bool(
        metrics_to_collect & INCIDENT_METRICS
    )
    incidents_faulted = False
    if cached_stats:
        statistics_json, incidents_json, cached_status = cached_stats
        # NULL incidents mean "never asked", not "none": a match first cached
        # for a fixture with no card market has statistics and no incidents,
        # and every later card sample read it as NO_INCIDENTS without asking
        # (2026-10-01: 118 gaps over 59 events, all NULL). Ask once; a 404 is
        # stored as {} so it is a fact and is not paid for again.
        #
        # The ask is the only network call on this cached path, so a provider
        # fault here costs the card metrics only (NO_INCIDENTS), never the
        # match: escaping, it BLOCKED the whole fixture (review 2026-10-01).
        if incidents_json is None and needs_incidents:
            try:
                fetched = client.event_incidents(event_id)
            except (ProviderError, CircuitOpenError):
                fetched = None
                incidents_faulted = True
            else:
                cache.save_event_incidents(
                    event_id, fetched if fetched is not None else {}
                )
            incidents_json = fetched
    else:
        # A 404 we can predict from a payload we already hold. `/incidents` is
        # still asked for, though: 29 of these 1,241 events carry incidents
        # despite having no statistics, and card points have no other source —
        # so the saving stops at the route that was actually measured empty.
        # Not cached as a result either: we did not observe this one, and if
        # the list is ever wrong a later run must be free to ask.
        skipped_statistics = statistics_are_hopeless(event)
        statistics_json = (
            None if skipped_statistics else client.event_statistics(event_id)
        )
        incidents_json = None
        if needs_incidents:
            incidents_json = client.event_incidents(event_id)

        # A row whose statistics are NULL is read back as "asked, got 404", and
        # `get_event_stats` returning it stops the next run from asking at all.
        # A prediction must not be written into the cache wearing that costume:
        # if the list is ever wrong, the only thing that can correct it is a
        # later run still being free to ask.
        if not skipped_statistics or incidents_json is not None:
            status_type = event.get("status", {}).get("type", "finished")
            cache.save_event_stats(
                event_id, statistics_json, incidents_json, status_type
            )

    # {} is the stored fact "asked, got 404" - for every reader below it is
    # "no incidents". Read as a payload, check_identities saw zero goals on a
    # match with goals and marked EVERY metric INTERNAL_INCONSISTENT, for good
    # (review 2026-10-01).
    if not incidents_json:
        incidents_json = None
    flat_stats = extract_flat_statistics(statistics_json)
    failed_identities = identity_failures(flat_stats, incidents_json, event, sport)
    # the whole-match verdict (metrics.check_identities) the switch replaces
    ident_gap = GapReason.INTERNAL_INCONSISTENT if failed_identities else None
    # Reported, not blocking (PLAN §5.5, last row).
    halves_divergences = check_halves_identity(flat_stats)

    home_team = event.get("homeTeam", {})
    away_team = event.get("awayTeam", {})
    is_home = home_team.get("id") == entity_id
    opponent_name = (away_team if is_home else home_team).get("name") or "Unknown"
    opponent_id = _team_id(away_team if is_home else home_team)

    match_dt = datetime.fromtimestamp(event["startTimestamp"], UTC)
    comp_id = _competition_id(event)
    season_id = event.get("season", {}).get("id")

    # Tennis is played on neutral ground; calling slot 1 "home" invents a fact (L7).
    venue: str | None = None if sport == "tennis" else ("home" if is_home else "away")

    # epochs.EXTRA_TIME_SAMPLES_FROM_UTC: a code 110 / 120 match's counts
    extra_time = extra_time_samples_on(fixture)
    collected: dict[str, Observation | GapReason] = {}
    # Why a 0-0 was refused, per metric, for the gap entry (2026-10-03).
    zero_notes: dict[str, str] = {}
    for metric in metrics_to_collect:
        metric_gap = (
            identity_gap_for_metric(metric, sport, failed_identities)
            if per_family_identity else ident_gap)
        if metric_gap:
            collected[metric] = metric_gap
            continue

        val = extract_metric(metric, sport, flat_stats, incidents_json, event,
                             is_home, extra_time_regulation=extra_time)
        if incidents_faulted and metric in INCIDENT_METRICS:
            # Named as the provider fault it was, so SAMPLES' verdict sees it
            # (provider_fault_fixtures), not as a match without incidents.
            val = GapReason.PROVIDER_ERROR
        if isinstance(val, GapReason):
            collected[metric] = val
            if metric in INCIDENT_METRICS and val in (
                GapReason.ZERO_NOT_RECORDED,
                GapReason.CARDS_NOT_RECORDED,
            ):
                zero_notes[metric] = (
                    "incident list without a substitution or a yellow card:"
                    " no card record (metrics.cards_not_recorded)"
                )
            elif val is GapReason.ZERO_NOT_RECORDED:
                key = str(FOOTBALL_METRICS.get(metric, {}).get("sofascore", ""))
                note = zero_pair_not_recorded(key, flat_stats.get("ALL"))
                if note:
                    zero_notes[metric] = note
        else:
            collected[metric] = Observation(
                sofascore_event_id=event_id,
                match_date_utc=match_dt,
                opponent=opponent_name,
                value=val,
                competition_id=comp_id,
                season_id=season_id,
                venue=venue,  # type: ignore[arg-type]
                opponent_id=opponent_id,
                against=_against(metric, sport, flat_stats, incidents_json, event,
                                 is_home, extra_time),
            )

    home_id = home_team.get("id")
    away_id = away_team.get("id")
    is_h2h = {home_id, away_id} == {fixture.home_entity_id, fixture.away_entity_id}

    # F54. One squad list per event serves every player Superbet quotes on
    # this side. Only fetched when a player market asked for it, so a day
    # with no player rungs pays nothing.
    squad: dict[str, dict[str, Any]] | None = None
    if want_lineups:
        lineups = fetch_lineups(client, cache, event)
        if want_shotmap:
            # epochs.SHOT_DETAIL_MARKETS: the shot-detail counts come from
            # the shotmap. A provider error on it costs those metrics only
            # (no shotmap: gaps), never the event's other samples; an open
            # breaker still stops the fixture.
            try:
                shotmap = fetch_shotmap(client, cache, event)
            except ProviderError:
                shotmap = None
            squad = squad_statistics(
                lineups, is_home=is_home, statistics=statistics_json,
                shotmap=shotmap if shotmap is not None else {},
                omitted_zero=omitted_zero, slug_name=slug_name,
                player_id=player_id,
            )
        else:
            squad = squad_statistics(
                lineups,
                is_home=is_home,
                statistics=statistics_json,
                omitted_zero=omitted_zero,
                slug_name=slug_name,
                player_id=player_id,
            )

    result = {
        "event_id": event_id,
        "collected": collected,
        "is_h2h": is_h2h,
        "halves_divergences": halves_divergences,
        "zero_notes": zero_notes,
        "squad": squad,
        "match_date_utc": match_dt,
        "opponent": opponent_name,
        "competition_id": comp_id,
        "season_id": season_id,
        "venue": venue,
    }
    if player_id:
        # epochs.PLAYER_HISTORY_ANY_TEAM_FROM_UTC: the peers the any-team
        # history reads (_foreign_side_results)
        result["opponent_id"] = opponent_id
    return result


def cached_listing(
    cache: SofaCache, entity_id: int, kickoff_ts: int
) -> list[dict[str, Any]]:
    """Every listed event of one side the cache holds - the 'last' pages the
    walk read and the listed-event index - whatever its status, one per id.
    No request (bet.sofa.schedule reads postponed events from it)."""
    seen: dict[Any, dict[str, Any]] = {}
    for page in range(5):
        payload = cache.get_entity_events(entity_id, "last", page)
        if not payload:
            break
        for event in payload.get("events") or []:
            if isinstance(event, dict) and event.get("id") is not None:
                seen.setdefault(event["id"], event)
    for event in cache.get_listed_events(
        entity_id, "last", kickoff_ts, INDEXED_HISTORY_LIMIT
    ):
        seen.setdefault(event.get("id"), event)
    return list(seen.values())


def goal_observations(
    client: SofascoreClient,
    cache: SofaCache,
    event: dict[str, Any],
    entity_id: int,
    metrics: set[str],
    fixture: Fixture,
    per_family_identity: bool = False,
) -> dict[str, Any]:
    """process_historical_event for goal metrics only, and never a request.

    A goal count is read from the listing (homeScore / awayScore), so a match
    picked into a goal sample needs no statistics. With statistics cached the
    usual path runs (its identity check included) - goal metrics alone ask
    for no incidents, so it makes no call. Without them the listing is read
    directly; the identity check, which compares the listing with the
    statistics, has nothing to compare.
    """
    start = event.get("startTimestamp")
    if cache.get_event_stats(
        event["id"], kickoff_ts=int(start) if isinstance(start, (int, float)) else None
    ) is not None:
        return process_historical_event(
            client, cache, event, entity_id, "football", metrics, fixture,
            per_family_identity=per_family_identity,
        )
    home_team = event.get("homeTeam", {})
    away_team = event.get("awayTeam", {})
    is_home = home_team.get("id") == entity_id
    collected: dict[str, Observation | GapReason] = {}
    for metric in metrics:
        val = extract_metric(metric, "football", {}, None, event, is_home)
        if isinstance(val, GapReason):
            collected[metric] = val
        else:
            collected[metric] = Observation(
                sofascore_event_id=int(event["id"]),
                match_date_utc=datetime.fromtimestamp(event["startTimestamp"], UTC),
                opponent=(away_team if is_home else home_team).get("name") or "Unknown",
                value=val,
                competition_id=_competition_id(event),
                season_id=event.get("season", {}).get("id"),
                venue="home" if is_home else "away",
                opponent_id=_team_id(away_team if is_home else home_team),
                against=_against(metric, "football", {}, None, event, is_home),
            )
    return {
        "event_id": event["id"],
        "collected": collected,
        "is_h2h": {home_team.get("id"), away_team.get("id")}
        == {fixture.home_entity_id, fixture.away_entity_id},
        "zero_notes": {},
    }


def build_player_samples(
    wanted: dict[str, set[str]],
    side_results: dict[str, list[dict[str, Any]]],
    gaps: list[GapEntry],
    *,
    token_fallback: bool = False,
    starts_only: bool = False,
    surname_fallback: bool = False,
    coverage: bool = False,
    cap: int | None = None,
    slug_fallback: bool = False,
) -> dict[str, PlayerSample]:
    """One sample per (player metric, player Superbet quoted) — F54.

    `side_results` is ``{"side_a": [...], "side_b": [...]}`` of
    `process_historical_event` results, each carrying that side's squad for
    that match.

    The player is matched **per match**, against that match's squad, not once
    against a current roster. Squads change between a sample's oldest match
    and its newest, and a name matched once and then assumed would follow a
    departed player's number onto his replacement.

    Which side he belongs to is decided by where he was found more often, and
    a tie is refused rather than broken: a name that matches in both squads is
    two different people or one we cannot place, and pricing a shots line
    against the wrong squad is the F31 defect with a smaller subject.

    `token_fallback` (epochs.player_name_tokens): a player `match_player`
    found in NO squad of either side is looked for again with
    `match_player_by_tokens`, and taken only when every squad that answers
    names the same person on the same side - a fallback that may not guess.

    `surname_fallback` (epochs.player_name_surname): a player neither of
    those found is looked for once more with `match_player_by_surname`
    (surname + first-name prefix), on the same every-squad-agrees terms.

    `starts_only` (epochs.player_starts_only): an appearance off the bench is
    not an observation. Superbet voids a player market unless the player
    starts, so the bet is "given that he starts" and the sample is his starts.

    `coverage` (epochs.football_player_coverage): a missing shot on target is
    proven zero without `hitWoodwork` (extract_player_metric woodwork_once),
    and two more fallbacks follow the surname one on the same terms -
    `match_player_by_transliteration`, then `match_player_by_inner_surname`.
    `cap` keeps the newest `cap` observations (coverage_player_samples).

    `slug_fallback` (epochs.PLAYER_SLUG_NAME_FROM_UTC): last of all,
    `match_player_by_slug` (the squads were read with slug_name=True), on the
    same every-squad-agrees terms; `match_rule` "slug".
    """
    samples: dict[str, PlayerSample] = {}
    extra: list[tuple[str, Callable[[str, dict[str, dict[str, Any]]], str | None]]] = (
        [("transliteration", match_player_by_transliteration),
         ("inner_surname", match_player_by_inner_surname)] if coverage else [])
    if slug_fallback:
        extra.append(("slug", match_player_by_slug))
    for metric, players in sorted(wanted.items()):
        for player in sorted(players):
            per_side, per_side_names, named = _player_observations(
                metric, player, side_results, gaps, match_player, starts_only,
                coverage,
            )
            match_rule = "fuzzy"
            matcher: Callable[[str, dict[str, dict[str, Any]]], str | None] = (
                match_player)
            if token_fallback and not named:
                t_gaps: list[GapEntry] = []
                t_side, t_names, t_named = _player_observations(
                    metric, player, side_results, t_gaps, match_player_by_tokens,
                    starts_only, coverage,
                )
                answered = [s for s in ("side_a", "side_b") if t_names[s]]
                if len(answered) == 1 and len(t_names[answered[0]]) == 1:
                    per_side, per_side_names, named = t_side, t_names, t_named
                    gaps.extend(t_gaps)
                    match_rule = "tokens"
                    matcher = match_player_by_tokens
                elif answered:
                    gaps.append(
                        GapEntry(
                            reason=GapReason.AMBIGUOUS_ENTITY,
                            metric=metric,
                            detail=(
                                f"player {player!r} token-matched "
                                f"{sorted(n for s in answered for n in t_names[s])} "
                                f"on {answered}; refusing to guess"
                            ),
                        )
                    )
                    continue
            if surname_fallback and not named:
                s_gaps: list[GapEntry] = []
                s_side, s_names, s_named = _player_observations(
                    metric, player, side_results, s_gaps, match_player_by_surname,
                    starts_only, coverage,
                )
                answered = [s for s in ("side_a", "side_b") if s_names[s]]
                if len(answered) == 1 and len(s_names[answered[0]]) == 1:
                    per_side, per_side_names, named = s_side, s_names, s_named
                    gaps.extend(s_gaps)
                    match_rule = "surname"
                    matcher = match_player_by_surname
            for rule, fallback in extra:
                if named:
                    break
                x_gaps: list[GapEntry] = []
                x_side, x_names, x_named = _player_observations(
                    metric, player, side_results, x_gaps, fallback, starts_only,
                    coverage,
                )
                answered = [s for s in ("side_a", "side_b") if x_names[s]]
                if len(answered) == 1 and len(x_names[answered[0]]) == 1:
                    per_side, per_side_names, named = x_side, x_names, x_named
                    gaps.extend(x_gaps)
                    match_rule = rule
                    matcher = fallback

            n_a, n_b = len(per_side["side_a"]), len(per_side["side_b"])
            if n_a == 0 and n_b == 0:
                gaps.append(
                    GapEntry(
                        reason=GapReason.NO_ENTITY_FOUND,
                        metric=metric,
                        detail=(
                            f"player {player!r} named in {named} squads, "
                            + ("never started" if starts_only else "never came on")
                            if named
                            else f"player {player!r} matched no squad member"
                        ),
                    )
                )
                continue
            if n_a == n_b:
                gaps.append(
                    GapEntry(
                        reason=GapReason.AMBIGUOUS_ENTITY,
                        metric=metric,
                        detail=(
                            f"player {player!r} matched both squads equally "
                            f"({n_a} each); refusing to guess the side"
                        ),
                    )
                )
                continue
            side = "side_a" if n_a > n_b else "side_b"
            observations = sorted(
                per_side[side], key=lambda o: o.match_date_utc, reverse=True
            )
            if cap is not None:
                observations = observations[:cap]
            sample = PlayerSample(
                metric=metric,
                player=player,
                matched_name=per_side_names[side][0],
                side=side,  # type: ignore[arg-type]
                squad_matches=sum(1 for r in side_results[side] if r.get("squad")),
                observations=observations,
                match_rule=match_rule,  # type: ignore[arg-type]
                appearances="starts" if starts_only else "all",
            )
            if metric in SHOT_DETAIL_METRICS:
                # epochs.SHOT_DETAIL_MARKETS: the estimator pools by position
                sample.position = newest_position(
                    player, side_results[side], observations, matcher)
            samples[player_sample_key(metric, player)] = sample
    return samples


# epochs.FOOTBALL_PLAYER_COVERAGE_FROM_UTC (fix b): how many of a team's
# newest matches a thin footballer's sample may reach back over. Measured on
# the history replay 08-01..10-19 (scripts/sofa/measure_player_coverage.py
# window): his newest starts (at most sample_n) in the last 20 realise like
# the rows of today's ten at the installed curve.
PLAYER_WIDE_SAMPLE_N = 20


def _wide_side_results(
    client: SofascoreClient,
    cache: SofaCache,
    fixture: Fixture,
    config: SofaConfig,
    want_shotmap: bool,
    base: dict[str, list[dict[str, Any]]],
    omitted_zero: bool = False,
    slug_name: bool = False,
    player_id: bool = False,
) -> dict[str, list[dict[str, Any]]]:
    """Each side's sampled matches followed by the older ones of its newest
    PLAYER_WIDE_SAMPLE_N (squads only: no team metric is read from them),
    through the same listing walk and finish_history as the sample. A side
    with no older match keeps its sample."""
    out: dict[str, list[dict[str, Any]]] = {}
    for (label, entity), older in zip(
            (("side_a", fixture.home_entity_id),
             ("side_b", fixture.away_entity_id)),
            _older_events(client, cache, fixture, config, base,
                          PLAYER_WIDE_SAMPLE_N),
            strict=True):
        out[label] = base[label] + [
            process_historical_event(
                client, cache, e, entity, fixture.sport, set(), fixture,
                True, want_shotmap, omitted_zero=omitted_zero,
                slug_name=slug_name, player_id=player_id,
            )
            for e in older
        ]
    return out


def _older_events(
    client: SofascoreClient,
    cache: SofaCache,
    fixture: Fixture,
    config: SofaConfig,
    base: Mapping[str, list[dict[str, Any]]],
    wide_n: int,
) -> list[list[dict[str, Any]]]:
    """Per side (side_a, side_b) the events of its newest ``wide_n`` that are
    not in its sampled matches ``base[label]`` and older than the oldest of
    them - through the same listing walk and finish_history as the sample
    (get_historical_events with sample_n = wide_n), so every admission rule
    of the sample holds for them."""
    wide_config = replace(config, sample_n=wide_n)
    out: list[list[dict[str, Any]]] = []
    for label, entity in (("side_a", fixture.home_entity_id),
                          ("side_b", fixture.away_entity_id)):
        results = base[label]
        seen = {r["event_id"] for r in results}
        oldest = min((r["match_date_utc"] for r in results), default=None)
        out.append([
            e for e in get_historical_events(
                client, cache, entity, fixture.sport, fixture, wide_config)
            if e.get("id") not in seen and (
                oldest is None
                or datetime.fromtimestamp(e["startTimestamp"], UTC) < oldest)
        ])
    return out


def window_metric_samples(
    client: SofascoreClient,
    cache: SofaCache,
    fixture: Fixture,
    config: SofaConfig,
    window: SampleWindow,
    collected: set[str],
    base: Mapping[str, list[dict[str, Any]]],
    per_family_identity: bool = False,
) -> dict[str, MetricSample]:
    """epochs.FOOTBALL_SAMPLE_WINDOW: each widened metric's observations
    OLDER than the sample (``base``: the sides' sampled matches), up to the
    longest window past ``config.sample_n`` (a family whose window is the
    sample's own newest matches needs none), read by the sample's own code
    (process_historical_event: the identity gate per family, the same
    extraction) and bucketed by it (_metric_sample, one match once a side).
    Their gaps are not the sample's and are not reported. Empty when no
    collected metric is widened."""
    metrics = window.sample_metrics(collected, config.sample_n)
    if not metrics:
        return {}
    older = _older_events(client, cache, fixture, config, base,
                          window.wide_n(config.sample_n))
    sides = [
        (label, [process_historical_event(
            client, cache, e, entity, fixture.sport, metrics, fixture,
            False, False, per_family_identity) for e in events])
        for (label, entity), events in zip(
            (("Side A", fixture.home_entity_id),
             ("Side B", fixture.away_entity_id)), older, strict=True)
    ]
    return {m: _metric_sample(m, sides, None) for m in sorted(metrics)}


def _metric_sample(
    metric: str,
    sides: list[tuple[str, list[dict[str, Any]]]],
    gaps: list[GapEntry] | None,
) -> MetricSample:
    """One metric's sample from the two sides' processed matches
    ((label, results) for side A, then side B): a gap is reported (when
    ``gaps`` is given) and skipped, one historical event is one observation
    per side (L13), and an h2h match enters the h2h bucket once."""
    obs_a: list[Observation] = []
    obs_b: list[Observation] = []
    obs_h2h: list[Observation] = []
    h2h_event_ids: set[int] = set()
    for (side_label, results), bucket in zip(sides, (obs_a, obs_b), strict=True):
        seen_in_side: set[int] = set()
        for res in results:
            val = res["collected"].get(metric)
            if isinstance(val, GapReason):
                if gaps is not None:
                    detail = f"{side_label} event {res['event_id']} gap"
                    note = (res.get("zero_notes") or {}).get(metric)
                    if note:
                        detail = f"{detail}: {note}"
                    gaps.append(GapEntry(reason=val, metric=metric, detail=detail))
                continue
            if val is None:
                continue
            # L13: one historical event contributes one observation per side.
            if val.sofascore_event_id in seen_in_side:
                continue
            seen_in_side.add(val.sofascore_event_id)
            bucket.append(val)

            # A head-to-head match appears in both histories; it must enter
            # the h2h bucket once, not twice.
            if res["is_h2h"] and val.sofascore_event_id not in h2h_event_ids:
                h2h_event_ids.add(val.sofascore_event_id)
                obs_h2h.append(val)
    return MetricSample(metric=metric, side_a=obs_a, side_b=obs_b, h2h=obs_h2h)


def coverage_player_samples(
    wanted: dict[str, set[str]],
    side_results: dict[str, list[dict[str, Any]]],
    wide_results: Callable[[], dict[str, list[dict[str, Any]]]],
    gaps: list[GapEntry],
    *,
    min_sample: int,
    sample_n: int,
    token_fallback: bool = False,
    starts_only: bool = False,
    surname_fallback: bool = False,
    slug_fallback: bool = False,
    foreign_results: Callable[[], dict[str, list[dict[str, Any]]]] | None = None,
) -> dict[str, PlayerSample]:
    """build_player_samples under epochs.FOOTBALL_PLAYER_COVERAGE_FROM_UTC.

    Each quoted player is sampled as build_player_samples(coverage=True)
    samples him. One with fewer than `min_sample` observations (or none) is
    sampled again over his side's `wide_results()` - the sample's matches and
    the older ones of the team's newest PLAYER_WIDE_SAMPLE_N, fetched once per
    fixture and only when someone needs it - keeping his newest `sample_n`;
    taken when that reaches `min_sample`, with its own gaps in place of the
    first attempt's, and `wide_window` set to the side's history length.

    `foreign_results` (epochs.PLAYER_HISTORY_ANY_TEAM_FROM_UTC, K7): a player
    still under `min_sample` is topped up with his starts for other teams
    (any_team_sample) - the squads `foreign_results()` reads, once per
    fixture and only when someone needs it. None: never."""
    samples: dict[str, PlayerSample] = {}
    wide: dict[str, list[dict[str, Any]]] | None = None
    foreign: dict[str, list[dict[str, Any]]] | None = None
    for metric, players in sorted(wanted.items()):
        for player in sorted(players):
            pair = {metric: {player}}
            key = player_sample_key(metric, player)
            own_gaps: list[GapEntry] = []
            w_got: dict[str, PlayerSample] = {}
            got = build_player_samples(
                pair, side_results, own_gaps, token_fallback=token_fallback,
                starts_only=starts_only, surname_fallback=surname_fallback,
                coverage=True, slug_fallback=slug_fallback)
            sample = got.get(key)
            if sample is None or len(sample.observations) < min_sample:
                if wide is None:
                    wide = wide_results()
                if any(len(wide[s]) > len(side_results[s]) for s in side_results):
                    wide_gaps: list[GapEntry] = []
                    w_got = build_player_samples(
                        pair, wide, wide_gaps, token_fallback=token_fallback,
                        starts_only=starts_only, surname_fallback=surname_fallback,
                        coverage=True, cap=sample_n, slug_fallback=slug_fallback)
                    w_sample = w_got.get(key)
                    if (w_sample is not None
                            and len(w_sample.observations) >= min_sample):
                        w_sample.wide_window = len(wide[w_sample.side])
                        got, own_gaps = w_got, wide_gaps
                if foreign_results is not None:
                    best = got.get(key)
                    used = side_results
                    w_best = w_got.get(key) if wide_used(wide, side_results) else None
                    if w_best is not None and (
                            best is None
                            or len(w_best.observations) > len(best.observations)):
                        best, used = w_best, wide or side_results
                    if best is not None and len(best.observations) < min_sample:
                        if foreign is None:
                            foreign = foreign_results()
                        topped = any_team_sample(
                            best, used, foreign, metric, starts_only=starts_only,
                            sample_n=sample_n, min_sample=min_sample)
                        if topped is not None:
                            sample_topped, n_foreign = topped
                            if used is not side_results and wide is not None:
                                sample_topped.wide_window = len(
                                    wide[sample_topped.side])
                            got = {key: sample_topped}
                            own_gaps.append(GapEntry(
                                reason=GapReason.THIN_SAMPLE, metric=metric,
                                detail=(
                                    f"{ANY_TEAM_NOTE}: player {player!r} "
                                    f"{len(best.observations)} starts for his "
                                    f"side topped up with {n_foreign} for "
                                    "other teams (by player id; "
                                    "epochs.PLAYER_HISTORY_ANY_TEAM_FROM_UTC)"
                                )))
            gaps.extend(own_gaps)
            samples.update(got)
    return samples


def wide_used(wide: dict[str, list[dict[str, Any]]] | None,
              base: dict[str, list[dict[str, Any]]]) -> bool:
    return wide is not None and any(
        len(wide[s]) > len(base[s]) for s in base)


# epochs.PLAYER_HISTORY_ANY_TEAM_FROM_UTC (K7): the marker of a topped-up
# footballer's sample (its THIN_SAMPLE note), and how far back each peer's
# own listing is read for his squads.
ANY_TEAM_NOTE = "PLAYER_HISTORY_ANY_TEAM"
FOREIGN_PEER_GAMES = 20


def any_team_sample(
    sample: PlayerSample,
    results: dict[str, list[dict[str, Any]]],
    foreign: dict[str, list[dict[str, Any]]],
    metric: str,
    *,
    starts_only: bool,
    sample_n: int,
    min_sample: int,
) -> tuple[PlayerSample, int] | None:
    """His thin sample topped up with his starts for other teams, newest
    `sample_n`, when that reaches `min_sample`; with how many came from other
    teams. He is the one Sofascore player id his own side's squads carry
    under `matched_name` (players.PLAYER_ID_KEY); two ids, or none: None. A
    foreign squad counts only when exactly one entry carries that id."""
    ids = {
        player_id_of(res["squad"][sample.matched_name])
        for res in results[sample.side]
        if res.get("squad") and sample.matched_name in res["squad"]
    }
    ids.discard(None)
    if len(ids) != 1:
        return None
    pid = next(iter(ids))
    seen = {o.sofascore_event_id for o in sample.observations}
    seen |= {res["event_id"] for res in results[sample.side]}
    extra: list[Observation] = []
    for res in foreign.get(sample.side) or []:
        if res["event_id"] in seen:
            continue
        hits = [st for st in (res.get("squad") or {}).values()
                if player_id_of(st) == pid]
        if len(hits) != 1:
            continue
        stats = hits[0]
        value = extract_player_metric(metric, stats, woodwork_once=True)
        if isinstance(value, GapReason):
            continue
        if starts_only and started(stats) is False:
            continue
        seen.add(res["event_id"])
        extra.append(Observation(
            sofascore_event_id=res["event_id"],
            match_date_utc=res["match_date_utc"],
            opponent=res["opponent"],
            value=value,
            minutes=stats.get("minutesPlayed"),
            competition_id=res["competition_id"],
            season_id=res["season_id"],
            venue=res["venue"],
        ))
    if not extra:
        return None
    observations = sorted([*sample.observations, *extra],
                          key=lambda o: o.match_date_utc, reverse=True)[:sample_n]
    if len(observations) < min_sample:
        return None
    n_foreign = sum(1 for o in observations
                    if o.sofascore_event_id in {x.sofascore_event_id for x in extra})
    return sample.model_copy(update={"observations": observations}), n_foreign


# How many of a peer's newest listed events are read before its acceptance
# (peer_history): room for what finish_history drops on the way to its
# newest FOREIGN_PEER_GAMES.
PEER_LISTING_LIMIT = 2 * FOREIGN_PEER_GAMES


def peer_history(
    events: list[dict[str, Any]],
    peer: int,
    kickoff_ts: int,
    *,
    conflict_cut: bool,
    awarded_out: bool = False,
) -> list[dict[str, Any]]:
    """One peer's listed events admitted as a football sample proper admits
    them (get_historical_events' `admit`, then finish_history): finished
    normally, before kick-off, the peer one of the sides, no friendly (and,
    under ``conflict_cut``, none of CONFLICT_CUT_FRIENDLY_IDS; under
    ``awarded_out``, no result awarded at the table); then one
    listing per match, the second squad's matches out (RESERVE_SQUAD), one
    squad per id (a clash cuts the peer at the clash under ``conflict_cut``,
    else empties it) - newest FOREIGN_PEER_GAMES. The live any-team top-up
    (_foreign_side_results) and its measurement
    (measure_audit1023_p3_any_team_football.py) both read peers through
    this function."""
    admitted: list[dict[str, Any]] = []
    for event in events:
        start = event.get("startTimestamp")
        if (not isinstance(event.get("id"), int)
                or not isinstance(start, int) or start >= kickoff_ts
                or not is_completed_event(event)
                or is_friendly_event(event, "football")
                or (awarded_out and is_awarded_event(event))):
            continue
        if conflict_cut and _competition_id(event) in CONFLICT_CUT_FRIENDLY_IDS:
            continue
        if peer not in ((event.get("homeTeam") or {}).get("id"),
                        (event.get("awayTeam") or {}).get("id")):
            continue
        admitted.append(event)
    return finish_history(admitted, peer, "football", None, kickoff_ts,
                          FOREIGN_PEER_GAMES, conflict_cut=conflict_cut)


def peers_of(results: list[dict[str, Any]], own: int) -> list[int]:
    """The opponents of a side's sampled matches, first-seen first."""
    peers: list[int] = []
    for res in results:
        peer = res.get("opponent_id")
        if isinstance(peer, int) and peer != own and peer not in peers:
            peers.append(peer)
    return peers


def _foreign_side_results(
    cache: SofaCache,
    fixture: Fixture,
    base: dict[str, list[dict[str, Any]]],
    omitted_zero: bool = False,
    conflict_cut: bool | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Each side's PEERS' own matches as squads with player ids, from the
    cache only (a lineup nobody cached is not asked for): a peer is an
    opponent in the side's sampled matches; its newest FOREIGN_PEER_GAMES
    listed matches before kick-off through the sample proper's acceptance
    (peer_history; ``conflict_cut`` None: the switch at the fixture's day),
    the peer's lineup side. A match between two peers is a row for each of
    them (one per (event, peer)): the player may have played for either. A
    provisional statistics row (cache.is_provisional) is read as none, as
    the sample proper reads it. A player who moved between two teams that
    met keeps his starts for the former one (K7; the hockey / basketball
    reader, player_model.load_appearances any_team, reads its peers the
    same way)."""
    if conflict_cut is None:
        conflict_cut = conflict_cut_on(fixture)
    kickoff_ts = int(fixture.kickoff_utc.timestamp())
    out: dict[str, list[dict[str, Any]]] = {}
    for label, own in (("side_a", fixture.home_entity_id),
                       ("side_b", fixture.away_entity_id)):
        seen: set[tuple[int, int]] = set()
        rows: list[dict[str, Any]] = []
        for peer in peers_of(base.get(label) or [], own):
            listed = cache.get_listed_events(
                peer, "last", kickoff_ts, PEER_LISTING_LIMIT)
            for event in peer_history(listed, peer, kickoff_ts,
                                      conflict_cut=conflict_cut,
                                      awarded_out=awarded_out_on(fixture)):
                eid = int(event["id"])
                start = int(event["startTimestamp"])
                if (eid, peer) in seen:
                    continue
                lineups = cache.get_event_lineups(eid)
                if not lineups:
                    continue
                seen.add((eid, peer))
                is_home = (event.get("homeTeam") or {}).get("id") == peer
                stats = cache.get_event_stats(eid, kickoff_ts=start)
                squad = squad_statistics(
                    lineups, is_home=is_home,
                    statistics=stats[0] if stats else None,
                    omitted_zero=omitted_zero, player_id=True)
                if not squad:
                    continue
                other = (event.get("awayTeam") if is_home
                         else event.get("homeTeam")) or {}
                rows.append({
                    "event_id": eid,
                    "squad": squad,
                    "match_date_utc": datetime.fromtimestamp(start, UTC),
                    "opponent": other.get("name") or "Unknown",
                    "competition_id": _competition_id(event),
                    "season_id": (event.get("season") or {}).get("id"),
                    "venue": "home" if is_home else "away",
                })
        out[label] = rows
    return out


def newest_position(
    player: str,
    results: list[dict[str, Any]],
    observations: list[Observation],
    matcher: Callable[[str, dict[str, dict[str, Any]]], str | None],
) -> str | None:
    """The player's position (players.POSITION_KEY) in the newest sampled
    match that gave an observation, found by the matcher the sample used."""
    observed = {o.sofascore_event_id for o in observations}
    for res in sorted(results, key=lambda r: r["match_date_utc"], reverse=True):
        squad = res.get("squad")
        if not squad or res["event_id"] not in observed:
            continue
        matched = matcher(player, squad)
        if matched is not None:
            return squad_position(squad[matched])
    return None


def _player_observations(
    metric: str,
    player: str,
    side_results: dict[str, list[dict[str, Any]]],
    gaps: list[GapEntry],
    matcher: Callable[[str, dict[str, dict[str, Any]]], str | None],
    starts_only: bool = False,
    woodwork_once: bool = False,
) -> tuple[dict[str, list[Observation]], dict[str, list[str]], int]:
    """One player's appearances per side under one name matcher (his starts
    only, when `starts_only`).

    Returns the observations per side, the distinct squad names the matcher
    picked per side (first-found first), and in how many squads it named
    anyone - an appearance or not.
    """
    per_side: dict[str, list[Observation]] = {"side_a": [], "side_b": []}
    names: dict[str, list[str]] = {"side_a": [], "side_b": []}
    named = 0
    for side, results in side_results.items():
        for res in results:
            squad = res.get("squad")
            if not squad:
                continue
            matched = matcher(player, squad)
            if matched is None:
                continue
            named += 1
            if matched not in names[side]:
                names[side].append(matched)
            value = extract_player_metric(
                metric, squad[matched], woodwork_once=woodwork_once)
            if isinstance(value, GapReason):
                # EVENT_NOT_FINISHED here means "named in the squad, never
                # came on" — the normal case, and not worth a gap entry per
                # player per match. Everything else is.
                if value is not GapReason.EVENT_NOT_FINISHED:
                    gaps.append(
                        GapEntry(
                            reason=value,
                            metric=metric,
                            detail=f"player {player!r} event {res['event_id']} gap",
                        )
                    )
                continue
            if starts_only and started(squad[matched]) is False:
                continue
            per_side[side].append(
                Observation(
                    sofascore_event_id=res["event_id"],
                    match_date_utc=res["match_date_utc"],
                    opponent=res["opponent"],
                    value=value,
                    minutes=squad[matched].get("minutesPlayed"),
                    competition_id=res["competition_id"],
                    season_id=res["season_id"],
                    venue=res["venue"],
                )
            )
    return per_side, names, named


def compute_readiness(
    metric_samples: dict[str, MetricSample], min_sample: int
) -> tuple[Readiness, dict[str, Readiness]]:
    """Readiness per metric, and the fixture's readiness as its best metric.

    §3.3 defines readiness on a metric. Reporting the fixture's *best* metric as
    the headline is only honest alongside the per-metric map, which is why both
    are returned and both are written to the run summary.
    """
    per_metric: dict[str, Readiness] = {}
    for name, sample in metric_samples.items():
        n_a = len(sample.side_a)
        n_b = len(sample.side_b)
        if n_a >= min_sample and n_b >= min_sample:
            per_metric[name] = "READY"
        elif n_a >= 1 or n_b >= 1:
            per_metric[name] = "PARTIAL"
        else:
            per_metric[name] = "BLOCKED"

    if not per_metric:
        return "BLOCKED", per_metric
    if "READY" in per_metric.values():
        return "READY", per_metric
    if "PARTIAL" in per_metric.values():
        return "PARTIAL", per_metric
    return "BLOCKED", per_metric


def process_fixture_samples(
    fixture: Fixture,
    client: SofascoreClient,
    cache: SofaCache,
    superbet_client: SuperbetClient,
    config: SofaConfig,
    offer: FixtureOffer | None = None,
    *,
    token_fallback: bool = False,
    starts_only: bool = False,
    men_friendly_window: bool = False,
    surname_fallback: bool = False,
    shot_detail: bool = False,
    player_coverage: bool = False,
    per_family_identity: bool = False,
    player_omitted_zero: bool | None = None,
    player_slug_name: bool | None = None,
    player_any_team: bool | None = None,
    sample_window: SampleWindow | None = None,
) -> FixtureSamples:
    """Sample one fixture. A provider failure blocks this fixture, not the day.

    An exception escaping here takes down the whole slate over one bad fixture,
    and the operator is left with no artifact at all rather than an artifact
    that names the fixture that failed. The circuit breaker is the mechanism
    that stops a genuinely dead provider; a single error is not that.

    ``player_omitted_zero`` / ``player_slug_name`` / ``player_any_team``
    (coverage audit 2026-10-23 P6 / P5 / P3): None reads the switch
    (epochs.PLAYER_OMITTED_ZERO_FROM_UTC / PLAYER_SLUG_NAME_FROM_UTC /
    PLAYER_HISTORY_ANY_TEAM_FROM_UTC) at the fixture's day and the build
    clock; football only.

    ``sample_window`` (epochs.FOOTBALL_SAMPLE_WINDOW; None = off, the entry
    as it was): a football fixture's widened families also get their older
    matches (FixtureSamples.window_metrics, bet.sofa.sample_window).
    """
    try:
        result = _process_fixture_samples(
            fixture, client, cache, superbet_client, config, offer,
            token_fallback=token_fallback, starts_only=starts_only,
            men_friendly_window=men_friendly_window,
            surname_fallback=surname_fallback,
            shot_detail=shot_detail,
            player_coverage=player_coverage,
            per_family_identity=per_family_identity,
            player_omitted_zero=player_omitted_zero,
            player_slug_name=player_slug_name,
            player_any_team=player_any_team,
            sample_window=sample_window,
        )
    except CircuitOpenError as exc:
        result = _blocked(fixture, GapReason.CIRCUIT_OPEN, str(exc))
    except ProviderError as exc:
        result = _blocked(fixture, GapReason.PROVIDER_ERROR, str(exc))
    if extra_time_samples_on(fixture):
        result = result.model_copy(
            update={"extra_time_samples": epochs.EXTRA_TIME_SAMPLES_MARKER})
    if per_family_identity:
        # epochs.IDENTITY_GATE_MARKER: what rebuild_plan reads to know this
        # fixture was sampled under the switch (a provider-fault entry that
        # run_samples carries over from an earlier run loses it again)
        result = result.model_copy(update={"identity_gate": IDENTITY_GATE_MARKER})
    return result


def _blocked(fixture: Fixture, reason: GapReason, detail: str) -> FixtureSamples:
    return FixtureSamples(
        sofascore_event_id=fixture.sofascore_event_id,
        readiness="BLOCKED",
        metrics={},
        gaps=[GapEntry(reason=reason, metric="all", detail=detail)],
    )


def _process_fixture_samples(
    fixture: Fixture,
    client: SofascoreClient,
    cache: SofaCache,
    superbet_client: SuperbetClient,
    config: SofaConfig,
    offer: FixtureOffer | None = None,
    *,
    token_fallback: bool = False,
    starts_only: bool = False,
    men_friendly_window: bool = False,
    surname_fallback: bool = False,
    shot_detail: bool = False,
    player_coverage: bool = False,
    per_family_identity: bool = False,
    player_omitted_zero: bool | None = None,
    player_slug_name: bool | None = None,
    player_any_team: bool | None = None,
    sample_window: SampleWindow | None = None,
) -> FixtureSamples:
    # The offer artifact if the pre-sample OFFER covered this fixture, and only
    # otherwise a live call. This is the saving A4 always claimed (F19).
    #
    # An offer entry that names NO market is not that saving, though: it is the
    # absence of an answer, and it is only a fact about the moment it was
    # fetched. On 2026-09-21 the morning OFFER (08:05Z) found eight fixtures
    # unpriced, Superbet posted their ladders during the day, and the evening
    # SAMPLES read the stale emptiness and blocked all eight with "No priced
    # markets on Superbet" — 116 rungs, every fixture still hours from
    # kickoff, and not one Superbet request made to check. Same shape as F17:
    # remembering "nothing here" for too long buys requests with a silent hole.
    # So an empty entry falls through to the live call exactly like a missing
    # one; only a live call may conclude NO_PRICE.
    metrics_to_collect: set[str] = set()
    wanted_players: dict[str, set[str]] = {}
    if offer is not None:
        metrics_to_collect = metrics_from_offer(offer)
        wanted_players = players_from_offer(offer)
    if not metrics_to_collect and not wanted_players:
        metrics_to_collect = fetch_available_metrics(fixture, superbet_client)

    # F54. A squad list is only ever fetched for football, and only when the
    # offer already carries a player rung for this fixture. On 2026-09-22 that
    # was 4 of 182 football fixtures, so the whole family costs ~80 extra
    # requests a day rather than the ~3,600 an unconditional fetch would.
    want_lineups = fixture.sport == "football" and bool(wanted_players)
    # epochs.SHOT_DETAIL_MARKETS: each sample match's shotmap too, only when a
    # shot-detail player market is quoted (off: never asked).
    want_shotmap = want_lineups and shot_detail and any(
        metric in SHOT_DETAIL_METRICS for metric in wanted_players)
    on = player_switches(fixture)
    if player_omitted_zero is None:
        player_omitted_zero = on["omitted_zero"]
    if player_slug_name is None:
        player_slug_name = on["slug_name"]
    if player_any_team is None:
        player_any_team = on["player_id"]
    squad_flags = {"omitted_zero": player_omitted_zero,
                   "slug_name": player_slug_name,
                   "player_id": player_any_team}

    if not metrics_to_collect and not wanted_players:
        return FixtureSamples(
            sofascore_event_id=fixture.sofascore_event_id,
            readiness="BLOCKED",
            metrics={},
            gaps=[
                GapEntry(
                    reason=GapReason.NO_PRICE,
                    metric="all",
                    detail="No priced markets on Superbet",
                )
            ],
        )

    sample_gaps: list[GapEntry] = []
    pool_a: list[dict[str, Any]] = []
    pool_b: list[dict[str, Any]] = []
    # epochs.MEN_FRIENDLY_SAMPLE_WINDOW (bet.sofa.men_friendly): an 851
    # fixture's goal pool also holds the sides' 851 matches. Off, or any other
    # fixture (852 included): None, the pool as it always was.
    men_friendly = men_friendly_window and is_men_friendly_fixture(
        fixture.sport, fixture.competition_id)
    friendly_pool = MEN_FRIENDLY_COMPETITION_ID if men_friendly else None
    side_a_events = get_historical_events(
        client,
        cache,
        fixture.home_entity_id,
        fixture.sport,
        fixture,
        config,
        sample_gaps,
        pool_a,
        friendly_pool,
    )
    side_b_events = get_historical_events(
        client,
        cache,
        fixture.away_entity_id,
        fixture.sport,
        fixture,
        config,
        sample_gaps,
        pool_b,
        friendly_pool,
    )

    side_a_results = [
        process_historical_event(
            client,
            cache,
            e,
            fixture.home_entity_id,
            fixture.sport,
            metrics_to_collect,
            fixture,
            want_lineups,
            want_shotmap,
            per_family_identity,
            **squad_flags,
        )
        for e in side_a_events
    ]
    side_b_results = [
        process_historical_event(
            client,
            cache,
            e,
            fixture.away_entity_id,
            fixture.sport,
            metrics_to_collect,
            fixture,
            want_lineups,
            want_shotmap,
            per_family_identity,
            **squad_flags,
        )
        for e in side_b_events
    ]

    # The goal markets' own sample (comparability.SAME_COMPETITION_METRICS):
    # the side's newest REGULAR matches of the fixture's competition, when it
    # has at least SAME_COMPETITION_MIN of them; otherwise the sample above.
    goal_metrics = metrics_to_collect & SAME_COMPETITION_METRICS
    goal_results: dict[str, list[dict[str, Any]] | None] = {
        "Side A": None, "Side B": None,
    }
    # League fixtures only (review 2026-10-04): the rule was measured on
    # REGULAR targets; on 24,777 KNOCKOUT ones (cup rounds, play-offs) it made
    # goals_total worse by +0.00546 [+0.00373; +0.00725] and goals_for by
    # +0.01227 [+0.00951; +0.01526] (data/analysis_2026-10-04_night/
    # composition_knockout.md), reaching back to a tournament's group stage
    # years ago (China U23, Asian Games 2014). A knockout fixture keeps the
    # usual newest-ten sample.
    if men_friendly:
        # epochs.MEN_FRIENDLY_SAMPLE_WINDOW: the measured markets only
        # (goals_total / goals_for); the half-match goals keep the usual
        # sample. Variant C of docs/sofa/evidence/
        # national_friendly_samples_2026-10-13.md: every pool match inside the
        # window of the newest ten 851 matches, else the pool's newest ten.
        goal_metrics = goal_metrics & MEN_FRIENDLY_GOAL_METRICS
        knockout = is_knockout(fixture_round_event(fixture))
        for label, pool, entity in (
            ("Side A", pool_a, fixture.home_entity_id),
            ("Side B", pool_b, fixture.away_entity_id),
        ):
            if not goal_metrics:
                break
            window = pick_friendly_window(
                pool, MEN_FRIENDLY_COMPETITION_ID, config.sample_n,
                _competition_id, lambda e: not is_knockout(e),
                lambda e: int(e.get("startTimestamp") or 0),
                knockout=knockout,
            )
            if not window:
                continue
            goal_results[label] = [
                goal_observations(client, cache, e, entity, goal_metrics, fixture,
                                  per_family_identity)
                for e in window
            ]
    elif (
        fixture.sport == "football"
        and goal_metrics
        and not is_knockout(fixture_round_event(fixture))
    ):
        for label, pool, entity in (
            ("Side A", pool_a, fixture.home_entity_id),
            ("Side B", pool_b, fixture.away_entity_id),
        ):
            picked = pick_same_competition(
                pool, fixture.competition_id, config.sample_n,
                _competition_id, lambda e: not is_knockout(e),
            )
            if picked is None:
                continue
            goal_results[label] = [
                goal_observations(client, cache, e, entity, goal_metrics, fixture,
                                  per_family_identity)
                for e in picked
            ]

    metric_samples: dict[str, MetricSample] = {}
    gaps: list[GapEntry] = list(sample_gaps)

    for metric in sorted(metrics_to_collect):
        sides: list[tuple[str, list[dict[str, Any]]]] = []
        for results, side_label in (
            (side_a_results, "Side A"),
            (side_b_results, "Side B"),
        ):
            if metric in goal_metrics and goal_results[side_label] is not None:
                results = goal_results[side_label] or []
            sides.append((side_label, results))
        metric_samples[metric] = _metric_sample(metric, sides, gaps)

    # epochs.FOOTBALL_SAMPLE_WINDOW (bet.sofa.sample_window): the widened
    # families' older matches beside the sample. A provider fault costs the
    # window only (the fixture keeps its sample, unmarked: a rebuild asks
    # again), never the fixture.
    window_metrics: dict[str, MetricSample] | None = None
    window_marker: str | None = None
    if sample_window is not None and fixture.sport == "football":
        try:
            window_metrics = window_metric_samples(
                client, cache, fixture, config, sample_window,
                metrics_to_collect,
                {"side_a": side_a_results, "side_b": side_b_results},
                per_family_identity)
        except (ProviderError, CircuitOpenError) as exc:
            window_metrics = None
            gaps.append(GapEntry(
                reason=GapReason.PROVIDER_ERROR, metric="sample_window",
                detail=f"the older matches of the sample window were not "
                       f"read ({exc}); the fixture keeps its sample "
                       "(epochs.FOOTBALL_SAMPLE_WINDOW)"))
        else:
            window_marker = epochs.FOOTBALL_SAMPLE_WINDOW

    player_samples: dict[str, PlayerSample] = {}
    if want_lineups and player_coverage:
        # epochs.FOOTBALL_PLAYER_COVERAGE_FROM_UTC
        def wide_results() -> dict[str, list[dict[str, Any]]]:
            return _wide_side_results(
                client, cache, fixture, config, want_shotmap,
                {"side_a": side_a_results, "side_b": side_b_results},
                **squad_flags,
            )

        player_samples = coverage_player_samples(
            wanted_players,
            {"side_a": side_a_results, "side_b": side_b_results},
            wide_results,
            gaps,
            min_sample=config.min_sample,
            sample_n=config.sample_n,
            token_fallback=token_fallback,
            starts_only=starts_only,
            surname_fallback=surname_fallback,
            slug_fallback=player_slug_name,
            foreign_results=(
                (lambda: _foreign_side_results(
                    cache, fixture,
                    {"side_a": side_a_results, "side_b": side_b_results},
                    omitted_zero=player_omitted_zero))
                if player_any_team else None),
        )
    elif want_lineups:
        player_samples = build_player_samples(
            wanted_players,
            {"side_a": side_a_results, "side_b": side_b_results},
            gaps,
            token_fallback=token_fallback,
            starts_only=starts_only,
            surname_fallback=surname_fallback,
            slug_fallback=player_slug_name,
        )
        for key, sample in sorted(player_samples.items()):
            if len(sample.observations) < config.min_sample:
                gaps.append(
                    GapEntry(
                        reason=GapReason.THIN_SAMPLE,
                        metric=sample.metric,
                        detail=(
                            f"player {sample.player!r} appeared in "
                            f"{len(sample.observations)} of "
                            f"{sample.squad_matches} sampled matches, below "
                            f"min_sample={config.min_sample} ({key})"
                        ),
                    )
                )

    readiness, per_metric = compute_readiness(metric_samples, config.min_sample)
    for name, state in sorted(per_metric.items()):
        if state == "BLOCKED":
            gaps.append(
                GapEntry(
                    reason=GapReason.THIN_SAMPLE,
                    metric=name,
                    detail="no observation on either side",
                )
            )
        elif state == "PARTIAL":
            gaps.append(
                GapEntry(
                    reason=GapReason.THIN_SAMPLE,
                    metric=name,
                    detail=(
                        f"side_a={len(metric_samples[name].side_a)} "
                        f"side_b={len(metric_samples[name].side_b)} "
                        f"below min_sample={config.min_sample}"
                    ),
                )
            )

    # A fixture whose only priced family is a player market has no team
    # metric and would otherwise report BLOCKED with a full sample behind it.
    if not metric_samples and player_samples:
        readiness = (
            "READY"
            if any(
                len(sample.observations) >= config.min_sample
                for sample in player_samples.values()
            )
            else "PARTIAL"
        )

    kickoff_ts = int(fixture.kickoff_utc.timestamp())
    schedule = fixture_schedule(
        cached_listing(cache, fixture.home_entity_id, kickoff_ts),
        cached_listing(cache, fixture.away_entity_id, kickoff_ts),
        fixture.home_entity_id,
        fixture.away_entity_id,
        fixture.competition_id,
        kickoff_ts,
        fixture.sofascore_event_id,
        fixture.sport,
        fixture.season_id,
        fixture.category_name,
    )
    return FixtureSamples(
        sofascore_event_id=fixture.sofascore_event_id,
        readiness=readiness,
        metrics=metric_samples,
        gaps=gaps,
        players=player_samples,
        schedule=schedule,
        window_metrics=window_metrics or None,
        sample_window=window_marker,
    )
