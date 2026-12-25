"""SETTLE — grade a finished day's sheet against Sofascore, with the price.

The stage that was missing (F53). The pipeline ran BOARD -> RESOLVE -> OFFER ->
SAMPLES -> SHEET -> COUPON and then forgot the day: nothing ever compared a
priced row to what happened. `sofa_settled_row` had exactly one writer,
`run_backfill`, which replays cached events and therefore carries
``market_p = NULL`` by construction (PLAN §A9).

`fit_k_price` selects on ``market_p IS NOT NULL``. So its input set was empty,
had always been empty, and could never stop being empty — which is why every
row of every sheet carried ``UNFITTED_CONSTANTS: K_PRICE``. The same held for
MAX_LADDER_SIGMA, whose column carries the comment "live settlement can" beside
a live settlement that did not exist.

This closes the loop. Run it for a past date, once the day's matches are over:

    python scripts/sofa/run_pipeline.py --date 2026-09-18 --only SETTLE

or the stage on its own, with the repository root on the path:

    PYTHONPATH=src:. python scripts/sofa/run_settle.py --date 2026-09-18

It costs three requests per finished fixture and caches all of them
permanently, so a second run over the same day is free.
"""

import argparse
import json
import math
import sys
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple, cast

from bet.sofa import schedule_term_view
from bet.sofa.atomic import write_atomic
from bet.sofa.cache import SofaCache
from bet.sofa.client import SofascoreClient, breaker_tripped
from bet.sofa.confidence import (
    coupon_artifact,
    is_sheet_sport,
    printed_builders,
    printed_singles,
)
from bet.sofa.config import SofaConfig
from bet.sofa.contracts import GapReason
from bet.sofa.db import get_connection, migrate
from bet.sofa.epochs import football_player_coverage
from bet.sofa.errors import CircuitOpenError, ProviderError
from bet.sofa.football_1x2_dnb import DNB_DRAW_REFUND
from bet.sofa.football_1x2_dnb import MARKETS as RESULT_1X2_DNB_MARKETS
from bet.sofa.football_corner_combos import MARKETS as CORNER_COMBO_MARKETS
from bet.sofa.football_corner_combos import combo_value
from bet.sofa.football_incidents import INCIDENT_MARKETS, incident_value
from bet.sofa.football_result import DOUBLE_CHANCE
from bet.sofa.football_score_markets import MARKETS as SCORE_MARKETS
from bet.sofa.football_score_markets import value_line as score_value_line
from bet.sofa.football_sim_markets import MARKETS as SIM_MARKETS
from bet.sofa.football_sim_markets import sim_value
from bet.sofa.locked_print import LegKey, kickoff_clocks, leg_key, printed_leg_keys
from bet.sofa.market_mapper import DERIVED_BASE_TO_SIDE_METRIC, derived_base, is_derived
from bet.sofa.metrics import (
    double_chance_value,
    drop_bench_cards,
    extract_flat_statistics,
    extract_metric,
    result_1x2_dnb_value,
    score_market_value,
)
from bet.sofa.names import normalize_name
from bet.sofa.players import (
    PLAYER_MATCH_MARGIN,
    PLAYER_MATCH_THRESHOLD,
    best_player_score,
    extract_player_metric,
    is_player_metric,
    match_player,
    match_player_by_inner_surname,
    match_player_by_surname,
    match_player_by_tokens,
    match_player_by_transliteration,
    player_sample_key,
    squad_statistics,
    started,
)
from bet.sofa.resolve import NAME_MATCH_THRESHOLD, name_score
from bet.sofa.samples import fetch_lineups, fetch_point_by_point, fetch_shotmap
from bet.sofa.settle import (
    AWARDED,
    CANCELED,
    MOVED_BEYOND_VOID,
    PLAYER_VOID_REASONS,
    POSTPONED_BEYOND_VOID,
    PRINTED_SETTLED_FILE,
    REFUND_REASONS,
    RETIRED,
    VOID_LEGS_KEY,
    WALKOVER,
    SettledRow,
    insert_settled_rows,
    is_completed_event,
    moved_beyond_void,
    not_played_beyond_void,
    settle_completed,
)
from bet.sofa.settle import settle as settle_value
from bet.sofa.shot_detail import METRICS as SHOT_DETAIL_METRICS
from bet.sofa.stage import current_stage, set_stage
from bet.sofa.tennis_after_games import DRAW as AFTER_GAMES_DRAW
from bet.sofa.tennis_after_games import MARKETS as AFTER_GAMES_MARKETS
from bet.sofa.tennis_after_games import POINT_BY_POINT_GAPS, after_games_value
from bet.sofa.tennis_sets import (
    SET_MARKETS,
    SET_SCORE,
    SET_SCORE_NOT,
    set_value,
    split_score_subject,
)
from bet.sofa.timeutil import now

# /statistics is only fetched for a terminal event, so the cache entry is
# immutable and this status set is what "terminal" means.
_CACHEABLE_STATUS = ("finished", "canceled", "abandoned")


# Subjects the derived-market mapper writes instead of a team name: the side
# of a "who takes more" proposition. They name a side, not a squad, and
# `extract_metric` has no reading for them, so they are refused by name here
# rather than falling through into a fuzzy match against a club.
_DERIVED_SUBJECTS = frozenset({"1", "2", "__draw__"})

# Marks a printed leg the final SHEET has no row for (A4): graded into
# 07_settled_printed.json, never into sofa_settled_row.
PRINTED_ONLY = "_printed_only"


def _subject_is_home(subject: str, fixture: dict[str, Any]) -> bool | None:
    """Which side a per-team row is about, or None when it names neither.

    Returning None rather than guessing is the point. `is_home` decides which
    column of a (home, away) statistic the row settles against, so a guess here
    does not degrade the measurement, it inverts it — the settled row would
    then say the wrong team's corners, and be used to fit constants.

    Matched with `name_score`, not `fuzz.ratio`, and for the same reason
    RESOLVE is: Superbet's subject is the bare club and Sofascore's fixture
    name carries the affix. On the 2026-09-18 sheet 738 of 4,492 per-team rows
    scored under 85 on a bare ratio — "verl" against "sc verl" is 72.7 — and a
    strict gate here would have thrown all of them away unsettled.
    """
    if not subject:
        return True  # a total: the flag is unused
    if subject in _DERIVED_SUBJECTS:
        return None
    own = _named_side(subject, fixture["home_name"], fixture["away_name"])
    priced = _priced_side(subject, fixture)
    if own is None:
        # The row that was priced is the row that is graded (review
        # 2026-10-04): SHEET and CONFIDENCE side a subject with
        # run_sheet.determine_side, and this stricter matcher left printed
        # legs ungraded for good - "utsikten" against Utsiktens BK scores 80
        # here (official 10-03), "ny cosmos", "polonia sroda wlkp.", 1-8 such
        # subjects a day.
        return priced
    if priced is not None and priced != own:
        return None  # the two readings disagree: no guess
    return own


def _priced_side(subject: str, fixture: dict[str, Any]) -> bool | None:
    """The side SHEET priced the subject on, or None (a fixture record that
    does not validate gives no reading)."""
    from bet.sofa.contracts import Fixture
    from scripts.sofa.run_sheet import determine_side

    try:
        model = Fixture.model_validate_json(json.dumps(fixture, default=str))
    except ValueError:
        return None
    side = determine_side(subject, model)
    return None if side is None else side == "side_a"


def _named_side(subject: str, home_name: str, away_name: str) -> bool | None:
    """True for home, False for away, None when the subject names neither.

    The subject is normalised the way the fixture names are. Until 2026-09-25
    it was compared raw, so a Polish exonym never had its alias applied:
    "niemcy" scored 46 against "germany" and 100 once normalised. All 740
    SUBJECT_NOT_MATCHED rows of 2026-09-24 were national teams - every
    per-team market on an international was priced by SHEET (whose
    `determine_side` does normalise) and never graded, which is a biased hole
    in the population every fit reads.
    """
    subject = normalize_name(subject)
    home = normalize_name(home_name)
    away = normalize_name(away_name)
    if not subject or not home or not away:
        return None
    if subject == home:
        return True
    if subject == away:
        return False

    score_home = name_score(subject, home)
    score_away = name_score(subject, away)
    # Both a floor and a margin. The floor keeps a subject that names neither
    # side out; the margin keeps a derby of two similarly named clubs from
    # being decided by a rounding difference.
    if max(score_home, score_away) <= NAME_MATCH_THRESHOLD:
        return None
    if abs(score_home - score_away) < 5.0:
        return None
    return score_home > score_away


def unfinished_reason(event: dict[str, Any]) -> str:
    """Why an event that is not a normal finish cannot be settled.

    One label used to cover all of it, so a retirement that will never be
    graded and an interrupted match that resumes tomorrow read the same: on
    2026-09-24 the 859 NOT_FINISHED rows were 305 retirements, 360
    interruptions, 140 not started and 54 abandoned. Only NOT_FINISHED is worth
    re-running SETTLE for.
    """
    status = event.get("status") or {}
    kind = str(status.get("type", "")).lower()
    if kind == "finished":
        # A retirement is a refund (RETIRED); a walkover / awarded is over but
        # not a comparable result.
        description = str(status.get("description") or "").casefold()
        if "retired" in description:
            return RETIRED
        if "walkover" in description:
            return WALKOVER
        return "FINISHED_ABNORMALLY"
    if kind in ("canceled", "cancelled"):
        return CANCELED  # a refund (settle.REFUND_REASONS)
    if kind in ("abandoned", "postponed"):
        return kind.upper()
    return "NOT_FINISHED"


class Unsettled(str):
    """A skip reason that still carries the event it was read off, so the
    caller can ask of an unfinished match whether it was moved beyond the
    void window (MOVED_BEYOND_VOID decides before NOT_FINISHED does)."""

    event: dict[str, Any] | None

    def __new__(cls, reason: str, event: dict[str, Any] | None = None) -> "Unsettled":
        obj = super().__new__(cls, reason)
        obj.event = event
        return obj


def _event_payload(
    client: SofascoreClient, cache: SofaCache, event_id: int, refetch: bool = False
) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None] | str:
    """(listing event, statistics, incidents), or a string saying why not.

    An awarded result (settle.settle_completed) is AWARDED - a refund, never
    graded off its score."""
    detail = client.event(event_id)
    event = (detail or {}).get("event")
    if not event:
        return "NO_EVENT"
    # The final score, kept. Statistics and incidents were cached and the
    # event itself was not, so a match Sofascore publishes no statistics for
    # (most of the ITF board) could never be re-graded from anything on disk:
    # on 2026-09-24, 43 of the variant's 91 losses had no source a recount
    # could reach. A finished payload cannot change, and sofa_event_detail
    # already keeps "finished" forever - retirements included, whose status
    # description is the answer to why they went ungraded.
    if detail and (event.get("status") or {}).get("type") == "finished":
        # graded on the payload as cached: a re-fetch carrying Sofascore's
        # after-the-match half rewrite keeps the old score (detail_guard)
        stored = cache.save_event_detail(event_id, detail, "finished")
        if isinstance(stored, dict) and isinstance(stored.get("event"), dict):
            event = stored["event"]
    if not is_completed_event(event):
        return Unsettled(unfinished_reason(event), event)
    if not settle_completed(event):
        return Unsettled(AWARDED, event)

    start = event.get("startTimestamp")
    cached = None if refetch else cache.get_event_stats(
        event_id, kickoff_ts=int(start) if isinstance(start, (int, float)) else None
    )
    if cached:
        statistics, incidents, _ = cached
        return event, statistics, incidents

    statistics = client.event_statistics(event_id)
    incidents = client.event_incidents(event_id)
    status_type = event.get("status", {}).get("type", "finished")
    if status_type in _CACHEABLE_STATUS:
        cache.save_event_stats(event_id, statistics, incidents, status_type)
    return event, statistics, incidents


def _settled(
    row: dict[str, Any],
    run_date: str,
    event_id: int,
    competition_id: int | None,
    value: float,
    outcome: str,
    settled_at: str,
) -> SettledRow:
    return SettledRow(
        run_date=run_date,
        sofascore_event_id=event_id,
        sport=row["sport"],
        competition_id=competition_id,
        market=row["market"],
        subject=row["subject"] or "",
        line=row["line"],
        direction=row["direction"],
        sample_size=row["sample_size"],
        sample_mean=row["sample_mean"],
        sample_sd=row["sample_sd"],
        p_central=row["p_central"],
        p_bar=row["p_bar"],
        market_p=row.get("market_p"),
        actual_value=value,
        outcome=outcome,  # type: ignore[arg-type]
        settled_at=settled_at,
        ladder_sigma=row.get("ladder_sigma"),
        offered_odds=row["offered_odds"],
        verdict=row["verdict"],
    )


def _settle_double_chance(
    row: dict[str, Any], event: dict[str, Any]
) -> tuple[float, str] | str:
    """(actual, outcome) of a football double chance row, or why not (D1,
    epochs.FOOTBALL_RESULT_MARKETS). The subject is the selection, not a
    side; graded on the 90-minute score (metrics.double_chance_value)."""
    value = double_chance_value(row["subject"] or "", event)
    if isinstance(value, GapReason):
        return f"{row['market']}:{value.value}"
    return float(value), settle_value(float(value), row["line"], row["direction"])


def _settle_result_1x2_dnb(
    row: dict[str, Any], event: dict[str, Any]
) -> tuple[float, str] | str:
    """(actual, outcome) of a football 1X2 / draw-no-bet row, or why not
    (epochs.FOOTBALL_RESULT_1X2_DNB): graded on the 90-minute score
    (metrics.result_1x2_dnb_value); a drawn DNB is DNB_DRAW_REFUND - a void
    leg (Superbet refunds the stake), never a loss."""
    value = result_1x2_dnb_value(row["market"], row["subject"] or "", event)
    if value is None:
        return DNB_DRAW_REFUND
    if isinstance(value, GapReason):
        return f"{row['market']}:{value.value}"
    return float(value), settle_value(float(value), row["line"], row["direction"])


def _settle_score_market(
    row: dict[str, Any], event: dict[str, Any]
) -> tuple[float, str] | str:
    """(actual, outcome) of a football score-market row, or why not
    (epochs.FOOTBALL_SCORE_MARKETS): the event on the 90-minute score
    (metrics.score_market_value), an indicator graded at 0.5 - never at the
    rung's goals line, which a 1 / 0 value would always be under."""
    value = score_market_value(row["market"], row["subject"] or "",
                               float(row["line"]), event)
    if isinstance(value, GapReason):
        return f"{row['market']}:{value.value}"
    return float(value), settle_value(float(value), score_value_line(row),
                                      row["direction"])


def _settle_incident(
    row: dict[str, Any], event: dict[str, Any], incidents: dict[str, Any] | None
) -> tuple[float, str] | str:
    """(actual, outcome) of a football first-goal / red-cards / penalties row,
    or why not (epochs.FOOTBALL_INCIDENT_MARKETS): read off the match's
    regular-time incidents (bet.sofa.football_incidents.incident_value); a
    partial feed is no grade."""
    value = incident_value(row["market"], row["subject"] or "", event, incidents)
    if isinstance(value, str):
        return f"{row['market']}:{value}"
    return value, settle_value(value, row["line"], row["direction"])


def _settle_sim_market(
    row: dict[str, Any], event: dict[str, Any], incidents: dict[str, Any] | None
) -> tuple[float, str] | str:
    """(actual, outcome) of a football path-market row (epochs.FOOTBALL_SIM:
    HT/FT, half results, ... - bet.sofa.football_sim_markets.sim_value: the
    half-time and 90-minute score, the goal incidents only for the first goal
    of the first half), or why not; graded at line 0.5."""
    value = sim_value(row["market"], row["subject"] or "", event, incidents)
    if isinstance(value, str):
        return f"{row['market']}:{value}"
    return value, settle_value(value, row["line"], row["direction"])


def _settle_corner_combo(
    row: dict[str, Any], event: dict[str, Any],
    flat: dict[str, dict[str, tuple[float, float]]],
    incidents: dict[str, Any] | None,
) -> tuple[float, str] | str:
    """(actual, outcome) of one of Superbet's goals-and-corners statements
    (epochs.FOOTBALL_CORNER_COMBOS, bet.sofa.football_corner_combos): the
    90-minute score and corners - after extra time 1ST + 2ND, like every
    corners row - and the goal order for a lead; graded at line 0.5."""
    corners: list[float] = []
    for is_home in (True, False):
        got = extract_metric("corners_for", "football", flat, incidents, event,
                             is_home, settling=True)
        if isinstance(got, GapReason):
            return f"{row['market']}:{got.value}"
        corners.append(float(got))
    value = combo_value(row["market"], row["subject"] or "", event,
                        (corners[0], corners[1]), incidents)
    if isinstance(value, str):
        return f"{row['market']}:{value}"
    return value, settle_value(value, row["line"], row["direction"])


def _settle_after_games(
    row: dict[str, Any], event: dict[str, Any], fixture: dict[str, Any] | None,
    payload: dict[str, Any] | None,
) -> tuple[float, str] | str:
    """(actual, outcome) of a tennis lead-after-N-games row (epochs.
    TENNIS_AFTER_GAMES, bet.sofa.tennis_after_games) from the match's
    /point-by-point; graded at line 0.5."""
    subject = row["subject"] or ""
    is_home: bool | None = None
    if subject != AFTER_GAMES_DRAW:
        if fixture is None:
            return "NO_FIXTURE"
        is_home = _subject_is_home(subject, fixture)
        if is_home is None:
            return "SUBJECT_NOT_MATCHED"
    value = after_games_value(row["market"], is_home, event, payload)
    if isinstance(value, str):
        return f"{row['market']}:{value}"
    return value, settle_value(value, row["line"], row["direction"])


def _settle_set_market(
    row: dict[str, Any], event: dict[str, Any], fixture: dict[str, Any] | None
) -> tuple[float, str] | str:
    """(actual, outcome) of a tennis set-winner / exact-sets row, or why not
    (epochs.TENNIS_SET_MARKETS): the subject's side by name, then the
    listing's set scores (bet.sofa.tennis_sets.set_value)."""
    subject = row["subject"] or ""
    score: str | None = None
    if row["market"] in (SET_SCORE, SET_SCORE_NOT):
        parsed = split_score_subject(subject)
        if parsed is None:
            return f"{row['market']}:UNKNOWN_SUBJECT"
        subject, score = parsed
    if fixture is None:
        return "NO_FIXTURE"
    is_home = _subject_is_home(subject, fixture)
    if is_home is None:
        return "SUBJECT_NOT_MATCHED"
    value = set_value(row["market"], is_home, score, event)
    if isinstance(value, str):
        return f"{row['market']}:{value}"
    return value, settle_value(value, row["line"], row["direction"])


def _settle_derived(
    row: dict[str, Any],
    sport: str,
    flat: dict[str, Any],
    incidents: dict[str, Any] | None,
    event: dict[str, Any],
    fixture: dict[str, Any] | None = None,
) -> tuple[float, str] | str:
    """Grade a both-teams / most / handicap row, or say why it cannot be.

    These are functions of the same two per-side counts the marginal path
    already reads, so nothing new is fetched and nothing is modelled — the
    outcome is arithmetic on (home, away).

    Without this they are silently unsettleable, which is not a small corner:
    on 2026-09-18 five of the coupon's 33 singles were derived rows, so 15% of
    what was actually staked could never be measured, and none of it could
    reach the fitter.

    Returns ``(actual_value, outcome)`` where ``actual_value`` is the quantity
    the market is about — min(a, b) for both_over, a - b for a handicap — so a
    settled derived row reads like any other.
    """
    base = derived_base(row["market"])
    if base is None:
        return "NOT_DERIVED"
    side_metric = DERIVED_BASE_TO_SIDE_METRIC.get(base, f"{base}_for")

    home = extract_metric(
        side_metric, sport, flat, incidents, event, True, settling=True)
    away = extract_metric(
        side_metric, sport, flat, incidents, event, False, settling=True)
    if isinstance(home, GapReason):
        return f"{side_metric}:{home.value}"
    if isinstance(away, GapReason):
        return f"{side_metric}:{away.value}"

    line = row["line"]
    subject = (row["subject"] or "").strip()

    if row["market"].startswith("both_over_"):
        # `probability` reads "powyżej 3.5" on a count as ">= 4"; settlement
        # has to read it the same way or the two disagree at every integer.
        threshold = math.floor(line) + 1
        both = min(home, away) >= threshold
        won = both if row["direction"] == "OVER" else not both
        return float(min(home, away)), ("WIN" if won else "LOSS")

    if row["market"].startswith("most_"):
        if subject == "__draw__":
            won = home == away
        elif subject == "1":
            won = home > away
        elif subject == "2":
            won = away > home
        else:
            # SHEET prices a named side too (derived.resolve_subject): tennis
            # most_games/most_aces with a player, football most_corners with a
            # club. Only "1"/"2" were read here, so 412 named rows of
            # 2026-09-24 went unsettled while their `__draw__` leg settled.
            side = _handicap_side(subject, row, event, fixture)
            if side is None:
                return "DERIVED_SUBJECT"
            won = home > away if side == "home" else away > home
        return float(home - away), ("WIN" if won else "LOSS")

    if row["market"].startswith("handicap_"):
        # The selection's own line already carries the sign, and the side it
        # belongs to wins when its own count beats the opponent's by more than
        # -line. Mirrors `probability`'s two branches exactly.
        side = _handicap_side(subject, row, event, fixture)
        if side is None:
            return "DERIVED_SUBJECT"
        margin = (home - away) if side == "home" else (away - home)
        if margin == -line:
            # A whole-number handicap landing on its line: the stake comes
            # back. Like the marginal path's push (settle_value -> None,
            # skip reason "PUSH") it is a skip reason, not a row: no reader
            # of sofa_settled_row expects an outcome other than WIN / LOSS
            # (several score "not WIN" as a loss), and a missing row grades
            # as not counted in 7c and the ledger - 0 units, as a push
            # pays.
            return "PUSH"
        return float(margin), ("WIN" if margin > -line else "LOSS")

    return "NOT_DERIVED"


def value_rows_return(rows: list[Any]) -> tuple[list[Any], float]:
    """The VALUE rows with a price that were decided, and their flat return.

    Only WIN and LOSS are decided: a PUSH returns the stake (0 units) and is
    not a bet that was won or lost, so it is neither counted as -1 nor in the
    denominator. SETTLE writes no PUSH row today (a push is a skip reason,
    exactly as on the marginal path), so this guards the metric rather than
    changing any number it has printed.
    """
    staked = [
        r for r in rows
        if r.verdict == "VALUE" and r.offered_odds and r.outcome in ("WIN", "LOSS")
    ]
    value_return = sum(
        (cast(float, r.offered_odds) - 1.0) if r.outcome == "WIN" else -1.0
        for r in staked
    )
    return staked, value_return


def _settle_player(
    row: dict[str, Any],
    squads: dict[bool, dict[str, Any] | None] | None,
    own_home: bool | None = None,
    token_name: str | None = None,
    sample_name: str | None = None,
    coverage: bool = False,
) -> tuple[float, str] | str:
    """Grade one player row against the fixture's own squad lists (F54).

    Returns (value, outcome) or a skip reason. The player is matched the way
    SAMPLES matched him against the historical squads - same function, same
    threshold - so a row that could be sampled and a row that can be settled
    are the same set.

    `own_home` is the squad SAMPLES found him in (03_samples.json
    `players[..].side`, side_a = home) read onto this event's home / away.
    Since 2026-10-05 he is matched in that squad only: home used to be
    searched first, so an away "Weverson" could be graded off a home
    "Reverson" (token_sort 87.5, over the 85 threshold). A candidate in the
    OTHER squad within the matcher's margin of the one found is
    PLAYER_AMBIGUOUS, never a guess. Without a side (no sample record) both
    squads are searched, and a hit in both is PLAYER_AMBIGUOUS too.

    `token_name` is the squad name SAMPLES found him under when it matched
    him by tokens (03_samples.json `match_rule` "tokens", `matched_name`):
    where `match_player` finds nobody in his own squad that exact name is
    graded, provided the other squad holds no candidate of either matcher.

    `coverage` (epochs.FOOTBALL_PLAYER_COVERAGE_FROM_UTC, judged on the day):
    a missing shot on target is proven zero by the shots identity without
    `hitWoodwork`, as SAMPLES proves it (players.SHOTS_IDENTITY_PARTS), and
    the other squad is searched by SAMPLES' two extra name rules too.

    `sample_name` is the squad name SAMPLES sampled him under (any rule).
    When his own match squad lists neither it nor anyone either matcher
    finds, he was not in the matchday squad: PLAYER_NOT_IN_SQUAD, a void
    like PLAYER_DID_NOT_PLAY (Evander, Cincinnati 2026-10-10).

    A player who did not take the pitch is PLAYER_DID_NOT_PLAY, not a zero:
    Superbet voids that bet, so settling it as a loss would invent a result
    the operator never had. One who came off the bench is PLAYER_NOT_STARTED
    for the same reason: Superbet voids a player market unless he started.
    """
    if not squads:
        return "PLAYER_NO_LINEUPS"
    subject = (row["subject"] or "").strip()
    if not subject:
        return "SUBJECT_NOT_MATCHED"

    order = (True, False) if own_home is None else (own_home,)
    found: list[tuple[bool, str]] = []
    for home in order:
        squad = squads.get(home)
        if not squad:
            continue
        matched = match_player(subject, squad)
        if matched is not None:
            found.append((home, matched))
    if (
        not found
        and token_name is not None
        and own_home is not None
        and token_name in (squads.get(own_home) or {})
    ):
        other = squads.get(not own_home)
        if (
            match_player_by_tokens(subject, other) is not None
            or match_player_by_surname(subject, other) is not None
            or (coverage and (
                match_player_by_transliteration(subject, other) is not None
                or match_player_by_inner_surname(subject, other) is not None))
            or best_player_score(subject, other) >= PLAYER_MATCH_THRESHOLD
        ):
            return "PLAYER_AMBIGUOUS"
        home, matched = own_home, token_name
    else:
        if not found:
            own_squad = squads.get(own_home) if own_home is not None else None
            if (
                own_squad
                and sample_name
                and sample_name not in own_squad
                and match_player_by_tokens(subject, own_squad) is None
                and match_player_by_surname(subject, own_squad) is None
            ):
                return "PLAYER_NOT_IN_SQUAD"
            return "PLAYER_NOT_MATCHED"
        if len(found) > 1:
            return "PLAYER_AMBIGUOUS"
        home, matched = found[0]
        own_score = best_player_score(
            subject, {matched: (squads.get(home) or {})[matched]})
        other_score = best_player_score(subject, squads.get(not home))
        if (
            other_score >= PLAYER_MATCH_THRESHOLD
            and other_score > own_score - PLAYER_MATCH_MARGIN
        ):
            return "PLAYER_AMBIGUOUS"
    squad = squads.get(home) or {}
    value = extract_player_metric(
        row["market"], squad[matched], woodwork_once=coverage)
    if value is GapReason.EVENT_NOT_FINISHED:
        return "PLAYER_DID_NOT_PLAY"
    if started(squad[matched]) is False:
        # Superbet voids a player market on a footballer who did not start
        # (Walemark, 2026-10-10: on for 30', 2 shots on target, "Zwrot").
        return "PLAYER_NOT_STARTED"
    if isinstance(value, GapReason):
        return f"{row['market']}:{value.value}"
    return float(value), settle_value(float(value), row["line"], row["direction"])


def player_sides(samples: list[Any]) -> dict[tuple[int, str], str]:
    """{(event id, "<market>|<subject>"): "side_a" | "side_b"} from a day's
    03_samples.json - the squad SAMPLES matched each priced player in."""
    out: dict[tuple[int, str], str] = {}
    for fixture in samples:
        if not isinstance(fixture, dict):
            continue
        eid = fixture.get("sofascore_event_id")
        for key, sample in (fixture.get("players") or {}).items():
            side = sample.get("side") if isinstance(sample, dict) else None
            if isinstance(eid, int) and side in ("side_a", "side_b"):
                out[(eid, str(key))] = str(side)
    return out


def player_own_home(
    side: str | None, fixture: dict[str, Any] | None, event: dict[str, Any]
) -> bool | None:
    """The sample's side_a / side_b read onto this event's home (True) / away.

    side_a is the fixture's home entity (samples.py samples side_a from
    home_entity_id). If the event lists the fixture's sides the other way
    round the reading flips; if it lists neither entity no side is claimed.
    """
    if side not in ("side_a", "side_b"):
        return None
    sample_home = side == "side_a"
    if fixture is None:
        return sample_home
    event_home = (event.get("homeTeam") or {}).get("id")
    if event_home is None or event_home == fixture.get("home_entity_id"):
        return sample_home
    if event_home == fixture.get("away_entity_id"):
        return not sample_home
    return None


def player_sample_names(samples: list[Any]) -> dict[tuple[int, str], str]:
    """{(event id, "<market>|<subject>"): matched_name} of every sampled
    player - the squad name SETTLE looks for in his own match squad."""
    out: dict[tuple[int, str], str] = {}
    for fixture in samples:
        if not isinstance(fixture, dict):
            continue
        eid = fixture.get("sofascore_event_id")
        for key, sample in (fixture.get("players") or {}).items():
            name = sample.get("matched_name") if isinstance(sample, dict) else None
            if isinstance(eid, int) and isinstance(name, str) and name:
                out[(eid, str(key))] = name
    return out


def player_token_names(samples: list[Any]) -> dict[tuple[int, str], str]:
    """{(event id, "<market>|<subject>"): matched_name} of the players SAMPLES
    matched by a fallback (`match_rule` "tokens", "surname",
    "transliteration", "inner_surname" or "slug") - the name SETTLE grades."""
    out: dict[tuple[int, str], str] = {}
    for fixture in samples:
        if not isinstance(fixture, dict):
            continue
        eid = fixture.get("sofascore_event_id")
        for key, sample in (fixture.get("players") or {}).items():
            if not isinstance(sample, dict) or sample.get("match_rule") not in (
                    "tokens", "surname", "transliteration", "inner_surname",
                    "slug"):
                continue
            name = sample.get("matched_name")
            if isinstance(eid, int) and isinstance(name, str) and name:
                out[(eid, str(key))] = name
    return out


def _samples_doc(run_dir: Path) -> list[Any]:
    path = run_dir / "03_samples.json"
    if not path.exists():
        return []
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return []
    return doc if isinstance(doc, list) else []


def load_player_sides(run_dir: Path) -> dict[tuple[int, str], str]:
    return player_sides(_samples_doc(run_dir))


def load_player_token_names(run_dir: Path) -> dict[tuple[int, str], str]:
    return player_token_names(_samples_doc(run_dir))


def load_player_sample_names(run_dir: Path) -> dict[tuple[int, str], str]:
    return player_sample_names(_samples_doc(run_dir))


def _handicap_side(
    subject: str,
    row: dict[str, Any],
    event: dict[str, Any],
    fixture: dict[str, Any] | None = None,
) -> str | None:
    if subject == "1":
        return "home"
    if subject == "2":
        return "away"
    is_home = _named_side(
        subject,
        (event.get("homeTeam") or {}).get("name", ""),
        (event.get("awayTeam") or {}).get("name", ""),
    )
    if fixture is not None:
        # The side SHEET priced, as _subject_is_home (review round 2: 30
        # derived rows 09-19..09-25, "athletic bilbao", "cetate suceava").
        priced = _priced_side(subject, fixture)
        if is_home is None:
            is_home = priced
        elif priced is not None and priced != is_home:
            return None
    if is_home is None:
        return None
    return "home" if is_home else "away"


# (listing event, statistics, incidents) - what `_event_payload` returns when
# it could read the event at all.
EventPayload = tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None]


class EventFetch(NamedTuple):
    """One event's fetch outcome, separated from grading it.

    Grading is pure arithmetic over a payload; fetching is three bridge
    requests. Keeping them in one loop is what made SETTLE serial, so the two
    phases are now distinct types rather than two halves of one body.

    Exactly one of ``payload`` and ``reason`` is set. ``circuit_open`` is not
    a reason of its own: it means the breaker tripped, which ends the stage,
    where a plain ``PROVIDER_ERROR`` skips one event and carries on.
    """

    event_id: int
    payload: EventPayload | None = None
    reason: str | None = None
    circuit_open: bool = False
    error: str | None = None
    # The event a skip reason was read off (Unsettled.event), when there was
    # one: MOVED_BEYOND_VOID is decided on it before NOT_FINISHED is.
    event: dict[str, Any] | None = None


def _fetch_one(
    event_id: int,
    client: SofascoreClient,
    cache: SofaCache,
    stage: str,
    refetch: frozenset[int] = frozenset(),
) -> EventFetch:
    # `stage` is a ContextVar and a fresh thread starts from the default, so
    # without this every request a worker makes would be billed to stage
    # "CLIENT" and the per-stage cost accounting would stop working silently.
    set_stage(stage)
    try:
        payload = (
            _event_payload(client, cache, event_id, True)
            if event_id in refetch
            else _event_payload(client, cache, event_id)
        )
    except CircuitOpenError:
        return EventFetch(event_id, reason="PROVIDER_ERROR", circuit_open=True)
    except ProviderError as exc:
        return EventFetch(event_id, reason="PROVIDER_ERROR", error=str(exc))
    if isinstance(payload, str):
        return EventFetch(
            event_id, reason=str(payload), event=getattr(payload, "event", None)
        )
    return EventFetch(event_id, payload=payload)


def fetch_events_concurrently(
    event_ids: list[int],
    client: SofascoreClient,
    cache: SofaCache,
    config: SofaConfig,
    refetch: frozenset[int] = frozenset(),
) -> Iterator[EventFetch]:
    """One EventFetch per event, in the input's order, yielded as it lands.

    Why a pool: the browser bridge serves K tabs at once - the queue in
    `bridge_server.claim()` is not bound to a tab - and each tab paces itself
    at MIN_INTERVAL_MS. A serial caller therefore has at most one job in
    flight, so every tab goes idle between jobs and roughly half the requests
    pay a full /pull poll cycle (20 s then; 1 s since 663e7102) to be claimed again.
    Measured on
    2026-09-22: SETTLE ran at 0.094 req/s with p50 latency 20,020 ms - the
    poll window, not the network - against a bridge measured at 8.64 req/s,
    and the bridge reported in_flight 1, pending 0 for all 272 requests with
    zero non-200s. Nothing was being refused; the work never queued deep
    enough to keep one tab busy.

    Order is part of the contract, not a nicety: 07_settled.json is read by a
    human and diffed between runs, so the artifact must not depend on which
    worker finished first. `ThreadPoolExecutor.map` yields in submission
    order, which gives us that for free.

    All events are submitted, including the ones after a breaker trip. That
    costs nothing: once the breaker is open `SofascoreClient` raises
    CircuitOpenError without a request, and the caller still stops at the
    first `circuit_open` it reaches in order, exactly as the serial loop did.

    A generator, not a list, and that is the F15 guarantee rather than a
    style choice: the caller grades each event as it lands and inserts what
    it has in a `finally`. Materialising the whole fetch first would mean an
    unexpected exception anywhere in it threw away every row already graded
    and left the day looking unsettled rather than partly settled - which is
    the exact defect F15 was raised for. `Executor.map` cancels the
    not-yet-started futures when this generator is closed, so a crash still
    only waits out the handful of requests already in flight.
    """
    workers = max(1, config.max_concurrency)
    stage = current_stage()
    if workers == 1 or len(event_ids) < 2:
        for event_id in event_ids:
            yield _fetch_one(event_id, client, cache, stage, refetch)
        return

    with ThreadPoolExecutor(max_workers=workers) as pool:
        yield from pool.map(
            lambda e: _fetch_one(e, client, cache, stage, refetch), event_ids
        )


class SkipLedger:
    """Why rows went ungraded, counted and attributed to their event.

    The counter alone said "305 FINISHED_ABNORMALLY" and not which matches:
    on 2026-09-24 three of the variant's fixtures had no settled row and no
    way to tell a retirement from an interruption, and five that looked the
    same were postponed to the next day. The per-event list is what lets a
    reader re-run SETTLE for the ones that will still be played.
    """

    def __init__(self) -> None:
        self.counts: Counter[str] = Counter()
        self.by_event: dict[int, Counter[str]] = {}
        # Legs Superbet voids though the match was played (settle.
        # PLAYER_VOID_REASONS): keyed, so a printed one reads as a refund.
        self.void_legs: list[dict[str, Any]] = []

    def void(self, row: dict[str, Any], reason: str) -> None:
        self.void_legs.append({
            "sofascore_event_id": int(row["sofascore_event_id"]),
            "market": row["market"], "subject": row.get("subject") or "",
            "line": float(row["line"]), "direction": row["direction"],
            "reason": reason,
        })

    def add(self, event_id: int, reason: str, n: int = 1) -> None:
        if n <= 0:
            return
        self.counts[reason] += n
        self.by_event.setdefault(event_id, Counter())[reason] += n

    def events(self, fixtures: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
        """One entry per event with a skip, in event-id order."""
        out: list[dict[str, Any]] = []
        for event_id in sorted(self.by_event):
            fixture = fixtures.get(event_id) or {}
            out.append(
                {
                    "sofascore_event_id": event_id,
                    "sport": fixture.get("sport"),
                    "home_name": fixture.get("home_name"),
                    "away_name": fixture.get("away_name"),
                    "kickoff_utc": fixture.get("kickoff_utc"),
                    "skipped": dict(
                        sorted(self.by_event[event_id].items(), key=lambda kv: -kv[1])
                    ),
                }
            )
        return out


# The skips a fresh /statistics can answer: Sofascore publishes a lower
# league's full statistics days after the cards (bet.sofa.cache). A 0-0 the
# payload shows was not counted (ZERO_NOT_RECORDED, 2026-10-03) is one of
# them: graded, it would be a misgrade at zero; re-asked, the full feed may
# have arrived. So may a detailed incident list in place of a goals-and-
# dismissals one (CARDS_NOT_RECORDED, 2026-10-04).
STAT_GAP_REASONS = (
    "NO_STATISTICS",
    "STAT_KEY_ABSENT",
    "ZERO_NOT_RECORDED",
    "CARDS_NOT_RECORDED",
    # epochs.TENNIS_AFTER_GAMES: a missing or contradictory /point-by-point
    *sorted(POINT_BY_POINT_GAPS),
)


def stat_gap_events(skips_path: Path) -> frozenset[int]:
    """Events a previous SETTLE of the day left ungraded for want of a
    statistic, read from its 07_settle_skips.json (empty if there is none).

    2026-10-01: the 09-30 coupon's 4 unsettled legs and the WARIANT's 10 were
    all corners on three such matches, cached at 05:58Z with no statistics or
    cards only. The cache re-asks a row like that only once the match is
    REFETCH_AFTER_DAYS old, and nothing settled the date again by then.
    """
    if not skips_path.exists():
        return frozenset()
    doc = json.loads(skips_path.read_text(encoding="utf-8"))
    return frozenset(
        int(entry["sofascore_event_id"])
        for entry in doc.get("skipped_events") or []
        if any(
            str(reason).split(":")[-1] in STAT_GAP_REASONS
            for reason in (entry.get("skipped") or {})
        )
    )


def _row_key(row: dict[str, Any]) -> tuple[Any, ...]:
    """The settled table's natural key (UNIQUE in sofa_settled_row)."""
    return (
        int(row["sofascore_event_id"]),
        row["market"],
        row.get("subject") or "",
        float(row["line"]),
        row["direction"],
    )


def merge_settled(
    previous: list[dict[str, Any]], current: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """07_settled.json after a re-settle: this run's rows replace the ones they
    re-graded, every other row the day already had stays.

    2026-10-02: a D-5 `--refetch-stat-gaps` re-settle wrote only its own rows,
    so 09-29 (settled --include-unpriced) shrank to its priced rows while the
    DB - which never deletes - still held them all.
    """
    fresh = {_row_key(r): r for r in current}
    out: list[dict[str, Any]] = []
    for row in previous:
        key = _row_key(row)
        out.append(fresh.pop(key) if key in fresh else row)
    out.extend(fresh.values())
    return out


def merge_skipped_events(
    previous: list[dict[str, Any]],
    current: list[dict[str, Any]],
    processed: set[int],
) -> list[dict[str, Any]]:
    """skipped_events after a re-settle, per event: an event this run graded
    or skipped carries this run's reasons (none if it is now fully graded); an
    event it never reached keeps the earlier run's."""
    merged = {
        int(e["sofascore_event_id"]): e
        for e in previous
        if int(e["sofascore_event_id"]) not in processed
    }
    for entry in current:
        merged[int(entry["sofascore_event_id"])] = entry
    return [merged[k] for k in sorted(merged)]


def skip_totals(events: list[dict[str, Any]]) -> dict[str, int]:
    totals: Counter[str] = Counter()
    for entry in events:
        for reason, n in (entry.get("skipped") or {}).items():
            totals[str(reason)] += int(n)
    return dict(sorted(totals.items(), key=lambda kv: -kv[1]))


def rows_to_consider(
    sheet: list[dict[str, Any]],
    *,
    include_unpriced: bool,
    printed: frozenset[LegKey] | set[LegKey] = frozenset(),
) -> list[dict[str, Any]]:
    """Which sheet rows this run will try to grade.

    Priced-only by default: a row with no price cannot answer the question
    this stage exists for, since K_PRICE is fitted on ``market_p`` and
    ``market_p`` comes from the offer. ``include_unpriced`` widens it to the
    whole board — those rows are real forecasts we made and stand behind, and
    grading them is the only way a backfill can account for every market
    considered rather than only the part that carried a price.

    ``printed`` - the rungs the day's PDFs printed (locked_print.
    printed_leg_keys) - are graded whatever the final sheet says about their
    price: since 2026-10-05 a leg printed before its match started stays on
    the coupon, and a SHEET re-run after the start may have stripped its rung
    to NO_PRICE (an in-play price), which would leave 7c and the ledger
    with a printed leg nobody graded.
    """
    if include_unpriced:
        return list(sheet)
    return [
        r for r in sheet
        if r.get("offered_odds") or (printed and _sheet_key(r) in printed)
    ]


def _sheet_key(row: dict[str, Any]) -> LegKey | None:
    try:
        return leg_key(row)
    except (KeyError, TypeError, ValueError):
        return None


def printed_keys(run_dir: Path) -> set[LegKey]:
    """Every rung the coupon's PDF prints for the day."""
    # The coupon artifact (11_coupon.json on a stats-only day, K3).
    path = coupon_artifact(run_dir)
    if not path.exists():
        return set()
    return printed_leg_keys(
        json.loads(path.read_text(encoding="utf-8")), sheet_sports_only=True)


def printed_legs(run_dir: Path) -> dict[LegKey, dict[str, Any]]:
    """Every rung the coupon's PDF prints, with what grading it needs
    (sport, market, subject, line, direction; the price where printed).

    A builder leg carries no sport of its own; the artifact's `legs` row of
    the same key does."""
    out: dict[LegKey, dict[str, Any]] = {}
    # The coupon artifact (11_coupon.json on a stats-only day, K3).
    path = coupon_artifact(run_dir)
    if not path.exists():
        return out
    doc = json.loads(path.read_text(encoding="utf-8"))
    by_key = {}
    for x in doc.get("legs") or []:
        k = _sheet_key(x)
        if k is not None:
            by_key[k] = x
    # The same two lists printed_leg_keys reads.
    for s in printed_singles(doc):
        # The measured sports' legs are graded by coupon_sports (F7).
        if not is_sheet_sport(s):
            continue
        k = leg_key(s)
        out.setdefault(k, {**by_key.get(k, {}), **s})
    for b in printed_builders(doc):
        eid = int(b["sofascore_event_id"])
        for x in b.get("legs") or []:
            k = leg_key(x, eid)
            out.setdefault(
                k, {**by_key.get(k, {}), **x, "sofascore_event_id": eid}
            )
    return out


# What a 07_settled.json row must carry to stand in for its SHEET row: every
# field _settled copies into sofa_settled_row (its NOT NULL forecast columns
# included) and the grader reads.
RECONSTRUCTED_ROW_FIELDS = (
    "sofascore_event_id", "sport", "market", "subject", "line", "direction",
    "sample_size", "sample_mean", "sample_sd", "p_central", "p_bar",
    "offered_odds", "verdict",
)
SHEET_RECONSTRUCTED = "SHEET_RECONSTRUCTED"


def sheet_from_settled(run_dir: Path) -> list[dict[str, Any]] | None:
    """The day's sheet rows SETTLE already graded, read back from
    07_settled.json, for a day whose 05_sheet.json is gone (2026-11-19: most
    sheets since 10-10 were deleted by accident). None when the day has no
    07_settled.json either.

    A 07_settled.json row is vars(SettledRow) plus the schedule-term fields:
    exactly what SETTLE copied from the SHEET row, so re-grading it inserts
    nothing new (a live row is never replaced) and writes the same forecast
    columns back. A row missing one of RECONSTRUCTED_ROW_FIELDS is left out -
    never filled in. Sheet rows that were never graded are not here, and
    nothing on disk holds their forecast columns: printed and read-removed
    legs among them are graded beside it (A4, reconstructed_extra_legs) into
    07_settled_printed.json; every other ungraded row is lost to the DB."""
    path = run_dir / "07_settled.json"
    if not path.exists():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    if not isinstance(doc, list):
        return None
    return [
        r for r in doc
        if isinstance(r, dict) and all(f in r for f in RECONSTRUCTED_ROW_FIELDS)
        and all(r[f] is not None for f in RECONSTRUCTED_ROW_FIELDS
                if f not in ("subject", "offered_odds", "verdict"))
    ]


def reconstructed_extra_legs(run_dir: Path) -> dict[LegKey, dict[str, Any]]:
    """With no 05_sheet.json: the coupon artifact's read-removed football /
    tennis legs (removed_by_reads, graded in 7i and the ledger by key like a
    printed leg). On a day with its sheet they are sheet rows; without it
    they join the printed legs in the A4 path, never sofa_settled_row."""
    out: dict[LegKey, dict[str, Any]] = {}
    path = coupon_artifact(run_dir)
    if not path.exists():
        return out
    doc = json.loads(path.read_text(encoding="utf-8"))
    for x in doc.get("removed_by_reads") or []:
        if not isinstance(x, dict) or not is_sheet_sport(x):
            continue
        k = _sheet_key(x)
        if k is not None:
            out.setdefault(k, x)
    return out


def printed_without_sheet_row(
    legs: dict[LegKey, dict[str, Any]],
    sheet: list[dict[str, Any]],
    fixtures: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    """A4 (2026-10-05): printed rungs the final SHEET holds no row for.

    A leg printed before its start stays on the coupon (locked_print), but an
    OFFER re-run after the start drops the started match (run_sheet) and a
    SHEET re-run then has no row for it - rows_to_consider grades only sheet
    keys, so 7c and the ledger kept a printed leg nobody graded. These
    rows are graded from the /event payload like any other and written to
    07_settled_printed.json, never to sofa_settled_row: the forecast columns
    (sample_mean, sample_sd, p_bar) are NOT NULL and unknown here, and a row
    without them must not feed a curve.
    """
    in_sheet = {k for k in (_sheet_key(r) for r in sheet) if k is not None}
    out: list[dict[str, Any]] = []
    for key in sorted(legs):
        if key in in_sheet:
            continue
        leg = legs[key]
        eid, market, subject, line, direction = key
        sport = leg.get("sport") or (fixtures.get(eid) or {}).get("sport")
        out.append(
            {
                "sofascore_event_id": eid,
                "sport": sport,
                "market": market,
                "subject": subject,
                "line": line,
                "direction": direction,
                "offered_odds": leg.get("offered_odds", leg.get("odds")),
                PRINTED_ONLY: True,
            }
        )
    return out


def seen_kickoffs(run_dir: Path) -> dict[int, str]:
    """Superbet's start as OFFER last saw it, per fixture (04_offer.json)."""
    path = run_dir / "04_offer.json"
    if not path.exists():
        return {}
    try:
        offers = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return {
        int(o["sofascore_event_id"]): str(o["superbet_kickoff_seen_utc"])
        for o in offers if isinstance(o, dict) and o.get("superbet_kickoff_seen_utc")
    }


def printed_settled_row(
    row: dict[str, Any],
    run_date: str,
    competition_id: int | None,
    value: float,
    outcome: str,
    settled_at: str,
) -> dict[str, Any]:
    """One A4 row of 07_settled_printed.json: the leg's key, the grade, and
    where it came from - no forecast columns."""
    return {
        "run_date": run_date,
        "sofascore_event_id": int(row["sofascore_event_id"]),
        "sport": row.get("sport"),
        "competition_id": competition_id,
        "market": row["market"],
        "subject": row.get("subject") or "",
        "line": float(row["line"]),
        "direction": row["direction"],
        "actual_value": value,
        "outcome": outcome,
        "settled_at": settled_at,
        "offered_odds": row.get("offered_odds"),
        "source": "event_payload",
    }


def main() -> int:
    set_stage("SETTLE")
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", help="YYYY-MM-DD", default=now().strftime("%Y-%m-%d"))
    parser.add_argument(
        "--include-unpriced",
        action="store_true",
        help=(
            "Also settle rows Superbet never quoted (verdict NO_PRICE). They "
            "cannot reach the K_PRICE fitter — market_p is NULL for them by "
            "construction — but they are real forecasts we made, and grading "
            "them is the only way a backfill can say what the day's whole "
            "board did rather than just the part that carried a price."
        ),
    )
    parser.add_argument(
        "--refetch-stat-gaps",
        action="store_true",
        help=(
            "Ask Sofascore again, past the cache, for the statistics of every "
            "event the day's previous SETTLE skipped as NO_STATISTICS / "
            "STAT_KEY_ABSENT (07_settle_skips.json). Rows already settled are "
            "never inserted twice; regrade_settled.py --apply then corrects "
            "any whose data changed."
        ),
    )
    args = parser.parse_args()

    config = SofaConfig.from_env()
    migrate(config.db_path)
    client = SofascoreClient(config)
    cache = SofaCache(config)

    run_dir = Path(config.runs_dir) / args.date
    sheet_path = run_dir / "05_sheet.json"
    fixtures_path = run_dir / "02_fixtures.json"
    if not fixtures_path.exists():
        print(f"{fixtures_path} missing", file=sys.stderr)
        return 2
    reconstructed = not sheet_path.exists()
    if reconstructed:
        rebuilt = sheet_from_settled(run_dir)
        if rebuilt is None:
            print(f"{sheet_path} and {run_dir / '07_settled.json'} missing",
                  file=sys.stderr)
            return 2
        sheet = rebuilt
    else:
        with open(sheet_path, encoding="utf-8") as f:
            sheet = json.load(f)
    with open(fixtures_path, encoding="utf-8") as f:
        fixtures = {x["sofascore_event_id"]: x for x in json.load(f)}

    # A re-settle keeps the day's scope. The skips file says whether the day
    # was settled --include-unpriced; a narrower re-run (the morning D-5
    # --refetch-stat-gaps) would otherwise never re-grade the unpriced rows
    # whose statistics it re-asks for, and its skips could not be merged
    # event by event into the wider run's.
    skips_path = run_dir / "07_settle_skips.json"
    previous_skips: dict[str, Any] = {}
    if skips_path.exists():
        try:
            loaded = json.loads(skips_path.read_text(encoding="utf-8"))
        except ValueError:
            loaded = {}
        previous_skips = loaded if isinstance(loaded, dict) else {}
    if previous_skips.get("include_unpriced") and not args.include_unpriced:
        print(
            "INCLUDE_UNPRICED inherited from the day's previous SETTLE",
            file=sys.stderr,
        )
        args.include_unpriced = True

    # A row with no price cannot answer the question this stage exists for —
    # K_PRICE needs market_p, and market_p comes from the offer. So the
    # default is priced-only. --include-unpriced widens it to the whole
    # board, for a backfill that has to account for every market considered.
    considered = rows_to_consider(
        sheet, include_unpriced=args.include_unpriced, printed=printed_keys(run_dir)
    )
    # A4: printed legs the final sheet holds no row for, graded beside it.
    a4_legs = printed_legs(run_dir)
    if reconstructed:
        for key, leg in reconstructed_extra_legs(run_dir).items():
            a4_legs.setdefault(key, leg)
    printed_only = printed_without_sheet_row(a4_legs, sheet, fixtures)
    if reconstructed:
        print(
            f"{SHEET_RECONSTRUCTED}: {len(sheet)} rows from 07_settled + "
            f"{len(printed_only)} from {coupon_artifact(run_dir).name} "
            "(printed / read-removed legs never graded: A4, "
            f"{PRINTED_SETTLED_FILE} only); 05_sheet.json missing - sheet "
            "rows never graded and neither printed nor removed are lost",
            file=sys.stderr,
        )
    by_event: dict[int, list[dict[str, Any]]] = {}
    for row in considered + printed_only:
        by_event.setdefault(row["sofascore_event_id"], []).append(row)
    # The clocks a fixture was printed under (locked_print.kickoff_clocks):
    # a match Sofascore now starts more than VOID_AFTER from the earliest of
    # them is void at Superbet - MOVED_BEYOND_VOID, a refund, no row.
    seen = seen_kickoffs(run_dir)
    sides = load_player_sides(run_dir)
    token_names = load_player_token_names(run_dir)
    sample_names = load_player_sample_names(run_dir)
    # epochs.FOOTBALL_PLAYER_COVERAGE (off: byte-identical)
    player_coverage = football_player_coverage(args.date)

    settled_at = datetime.now(UTC).isoformat()
    rows: list[SettledRow] = []
    # rows[i]'s schedule-term fields from its SHEET row (bet.sofa.
    # schedule_term_view): 07_settled.json only - sofa_settled_row has no
    # column for them and is not migrated; {} for every other row.
    row_extras: list[dict[str, Any]] = []
    # A4 grades: 07_settled_printed.json, never sofa_settled_row.
    printed_rows: list[dict[str, Any]] = []
    skips = SkipLedger()
    events_settled = 0
    breaker_open = False

    # F15, applied here: the insert used to sit after the loop, so any
    # unexpected failure — one malformed payload, a sqlite lock — threw away
    # every row already graded and left the day looking unsettled. A partial
    # settlement is worth exactly as much as it says it is; none is worth
    # nothing, and costs the fetches again.
    inserted = 0
    # An event with no fixture is never fetched: the skip is decided from
    # local state, and asking the bridge for it would spend a request to
    # learn nothing.
    to_fetch: list[int] = []
    for event_id, event_rows in sorted(by_event.items()):
        if event_id in fixtures:
            to_fetch.append(event_id)
        else:
            skips.add(event_id, "NO_FIXTURE", len(event_rows))

    refetch = (
        stat_gap_events(skips_path)
        if args.refetch_stat_gaps
        else frozenset()
    )
    if args.refetch_stat_gaps:
        print(f"REFETCH_STAT_GAPS {len(refetch)} event(s)", file=sys.stderr)

    def emit(
        row: dict[str, Any],
        event_id: int,
        competition_id: int | None,
        value: float,
        outcome: str,
    ) -> None:
        """A graded row: the DB for a sheet row, 07_settled_printed.json for a
        printed leg the sheet has no row for (A4)."""
        if row.get(PRINTED_ONLY):
            printed_rows.append(
                printed_settled_row(
                    row, args.date, competition_id, value, outcome, settled_at
                )
            )
            return
        rows.append(
            _settled(
                row, args.date, event_id, competition_id, value, outcome, settled_at
            )
        )
        row_extras.append(schedule_term_view.leg_fields(row))

    reached: set[int] = set()
    try:
        for fetched in fetch_events_concurrently(
            to_fetch, client, cache, config, refetch
        ):
            event_id = fetched.event_id
            reached.add(event_id)
            event_rows = by_event[event_id]
            fixture = fixtures[event_id]
            if fetched.circuit_open:
                skips.add(event_id, "PROVIDER_ERROR", len(event_rows))
                breaker_open = True
                break
            read_event = (
                fetched.payload[0] if fetched.payload is not None else fetched.event
            )
            if read_event is not None and moved_beyond_void(
                read_event, kickoff_clocks(fixture, seen.get(event_id))
            ):
                # Before NOT_FINISHED and before any grade: Superbet voids a
                # match not played within 48 h of the start it was offered at,
                # whatever it then did (Everton 2026-09-24, moved 66 h, had
                # been graded LOSS). No row: a VOID outcome would read as a
                # loss in 7c, and fit_confidence does not read `outcome`.
                skips.add(event_id, MOVED_BEYOND_VOID, len(event_rows))
                continue
            if read_event is not None and not_played_beyond_void(
                read_event, kickoff_clocks(fixture, seen.get(event_id)), now()
            ):
                # Still postponed / delayed 48 h after the start it was
                # offered at: not played within VOID_AFTER, void at Superbet
                # (2026-10-12: 21 printed legs of 10-08..10-11 sat POSTPONED,
                # never refunded). Within the 48 h it stays POSTPONED.
                skips.add(event_id, POSTPONED_BEYOND_VOID, len(event_rows))
                continue
            if fetched.reason is not None:
                if fetched.error:
                    print(
                        f"PROVIDER_ERROR event={event_id}: {fetched.error}",
                        file=sys.stderr,
                    )
                skips.add(event_id, fetched.reason, len(event_rows))
                continue
            assert fetched.payload is not None
            event, statistics, incidents = fetched.payload
            # Superbet does not count a card shown to a player on the bench
            # (komunikat 06/2022): a card row reads the incidents without
            # them, which needs the lineups (metrics.drop_bench_cards). If
            # they cannot be asked, the card rows wait (PROVIDER_ERROR)
            # rather than count a bench card.
            cards_failed = False
            if incidents and any("cards" in r["market"] for r in event_rows):
                try:
                    incidents = drop_bench_cards(
                        incidents, fetch_lineups(client, cache, event))
                except CircuitOpenError:
                    breaker_open = True
                    cards_failed = True
                except ProviderError as exc:
                    print(
                        f"PROVIDER_ERROR event={event_id} lineups (cards): {exc}",
                        file=sys.stderr,
                    )
                    cards_failed = True
            flat = extract_flat_statistics(statistics) if statistics else {}
            if isinstance(flat, GapReason):
                flat = {}
            competition_id = (
                (event.get("tournament") or {}).get("uniqueTournament") or {}
            ).get("id")
            events_settled += 1

            # F54. One squad list grades every player row on this fixture.
            # Fetched lazily, and only when the sheet actually carries one:
            # on 2026-09-22 that was 4 fixtures of 270, so SETTLE's cost per
            # day is four requests, not one per event.
            #
            # The /lineups request is the one fetch outside _fetch_one, so its
            # errors are caught here (2026-10-02): one ProviderError on it used
            # to end the whole SETTLE FAILED with neither file written. Now the
            # event's player rows are PROVIDER_ERROR skips and the rest of the
            # event, and of the day, is still graded.
            squads: dict[bool, dict[str, Any] | None] | None = None
            lineups_failed = False
            if any(is_player_metric(r["market"]) for r in event_rows):
                # epochs.SHOT_DETAIL_MARKETS: a shot-detail row is graded from
                # the match's shotmap (players.squad_statistics); asked only
                # when the sheet carries one, so an off day asks nothing more.
                shotmap: dict[str, Any] | None = None
                try:
                    lineups = fetch_lineups(client, cache, event)
                    if any(r["market"] in SHOT_DETAIL_METRICS for r in event_rows):
                        shotmap = fetch_shotmap(client, cache, event) or {}
                except CircuitOpenError:
                    breaker_open = True
                    lineups_failed = True
                except ProviderError as exc:
                    print(
                        f"PROVIDER_ERROR event={event_id} lineups: {exc}",
                        file=sys.stderr,
                    )
                    lineups_failed = True
                else:
                    squads = {
                        True: squad_statistics(
                            lineups, is_home=True, statistics=statistics,
                            shotmap=shotmap,
                        ),
                        False: squad_statistics(
                            lineups, is_home=False, statistics=statistics,
                            shotmap=shotmap,
                        ),
                    }

            # epochs.TENNIS_AFTER_GAMES: the lead after N games is graded from
            # the match's /point-by-point, asked only when the sheet carries
            # such a row (one request an event, cached for good).
            points: dict[str, Any] | None = None
            points_failed = False
            if any(r["market"] in AFTER_GAMES_MARKETS for r in event_rows):
                try:
                    points = fetch_point_by_point(
                        client, cache, event, refetch=event_id in refetch)
                except CircuitOpenError:
                    breaker_open = True
                    points_failed = True
                except ProviderError as exc:
                    print(
                        f"PROVIDER_ERROR event={event_id} point-by-point: {exc}",
                        file=sys.stderr,
                    )
                    points_failed = True

            value: float | GapReason
            for row in event_rows:
                if cards_failed and "cards" in row["market"]:
                    skips.add(event_id, "PROVIDER_ERROR")
                    continue
                if is_player_metric(row["market"]):
                    if lineups_failed:
                        skips.add(event_id, "PROVIDER_ERROR")
                        continue
                    sample_key = player_sample_key(row["market"], row["subject"] or "")
                    side = sides.get((event_id, sample_key))
                    graded = _settle_player(
                        row, squads, player_own_home(side, fixture, event),
                        token_names.get((event_id, sample_key)),
                        sample_names.get((event_id, sample_key)),
                        coverage=player_coverage,
                    )
                    if isinstance(graded, str):
                        skips.add(event_id, graded)
                        if graded in PLAYER_VOID_REASONS:
                            skips.void(row, graded)
                        continue
                    value, outcome = graded
                    if outcome == "PUSH":
                        # Never a PUSH row (review round 2: the guard below
                        # covered the marginal path only).
                        skips.add(event_id, "PUSH")
                        continue
                    emit(row, event_id, competition_id, value, outcome)
                    continue

                if is_derived(row["market"]):
                    graded = _settle_derived(
                        row, row["sport"], flat, incidents, event, fixture
                    )
                    if isinstance(graded, str):
                        skips.add(event_id, graded)
                        continue
                    value, outcome = graded
                    emit(row, event_id, competition_id, value, outcome)
                    continue

                if row["market"] == DOUBLE_CHANCE:
                    # D1 (epochs.FOOTBALL_RESULT_MARKETS): the subject is the
                    # selection, not a side; graded on the 90-minute score.
                    graded = _settle_double_chance(row, event)
                    if isinstance(graded, str):
                        skips.add(event_id, graded)
                        continue
                    value, outcome = graded
                    if outcome == "PUSH":
                        skips.add(event_id, "PUSH")
                        continue
                    emit(row, event_id, competition_id, float(value), outcome)
                    continue

                if row["market"] in RESULT_1X2_DNB_MARKETS:
                    # epochs.FOOTBALL_RESULT_1X2_DNB: the 90-minute score; a
                    # drawn DNB leg is void (a refund, like a non-starter's)
                    graded = _settle_result_1x2_dnb(row, event)
                    if isinstance(graded, str):
                        skips.add(event_id, graded)
                        if graded == DNB_DRAW_REFUND:
                            skips.void(row, graded)
                        continue
                    value, outcome = graded
                    if outcome == "PUSH":
                        skips.add(event_id, "PUSH")
                        continue
                    emit(row, event_id, competition_id, float(value), outcome)
                    continue

                if row["market"] in SCORE_MARKETS:
                    # epochs.FOOTBALL_SCORE_MARKETS: the 90-minute score
                    graded = _settle_score_market(row, event)
                    if isinstance(graded, str):
                        skips.add(event_id, graded)
                        continue
                    value, outcome = graded
                    emit(row, event_id, competition_id, float(value), outcome)
                    continue

                if row["market"] in SIM_MARKETS:
                    # epochs.FOOTBALL_SIM: the match's path (half-time and
                    # 90-minute score, the goal incidents)
                    graded = _settle_sim_market(row, event, incidents)
                    if isinstance(graded, str):
                        skips.add(event_id, graded)
                        continue
                    value, outcome = graded
                    if outcome == "PUSH":
                        skips.add(event_id, "PUSH")
                        continue
                    emit(row, event_id, competition_id, float(value), outcome)
                    continue

                if (row["market"] in CORNER_COMBO_MARKETS
                        or row["market"] in AFTER_GAMES_MARKETS):
                    # epochs.FOOTBALL_CORNER_COMBOS / TENNIS_AFTER_GAMES
                    if row["market"] in AFTER_GAMES_MARKETS and points_failed:
                        skips.add(event_id, "PROVIDER_ERROR")
                        continue
                    graded = (
                        _settle_corner_combo(row, event, flat, incidents)
                        if row["market"] in CORNER_COMBO_MARKETS
                        else _settle_after_games(row, event, fixture, points))
                    if isinstance(graded, str):
                        skips.add(event_id, graded)
                        continue
                    value, outcome = graded
                    emit(row, event_id, competition_id, float(value), outcome)
                    continue

                if row["market"] in INCIDENT_MARKETS or row["market"] in SET_MARKETS:
                    # epochs.FOOTBALL_INCIDENT_MARKETS / TENNIS_SET_MARKETS:
                    # the match's incidents / the listing's set scores
                    graded = (
                        _settle_incident(row, event, incidents)
                        if row["market"] in INCIDENT_MARKETS
                        else _settle_set_market(row, event, fixture))
                    if isinstance(graded, str):
                        skips.add(event_id, graded)
                        continue
                    value, outcome = graded
                    if outcome == "PUSH":
                        skips.add(event_id, "PUSH")
                        continue
                    emit(row, event_id, competition_id, float(value), outcome)
                    continue

                is_home = _subject_is_home(row["subject"] or "", fixture)
                if is_home is None:
                    reason = (
                        "DERIVED_SUBJECT"
                        if (row["subject"] or "") in _DERIVED_SUBJECTS
                        else "SUBJECT_NOT_MATCHED"
                    )
                    skips.add(event_id, reason)
                    continue
                value = extract_metric(
                    row["market"], row["sport"], flat, incidents, event, is_home,
                    settling=True,
                )
                if isinstance(value, GapReason):
                    skips.add(event_id, f"{row['market']}:{value.value}")
                    continue
                outcome = settle_value(float(value), row["line"], row["direction"])
                # settle() returns "PUSH", never None: the old `is None` test
                # could not fire, and an integer line landing exactly would
                # have written a PUSH row the readers count as a loss
                # (review 2026-10-04).
                if outcome == "PUSH":
                    skips.add(event_id, "PUSH")
                    continue
                emit(row, event_id, competition_id, float(value), outcome)
            if breaker_open:
                # The breaker opened on this event's /lineups: every later
                # request would be refused without being sent.
                break

    finally:
        with get_connection(config.db_path) as conn:
            inserted = insert_settled_rows(conn, rows)

    # The refusals that open the breaker are ProviderErrors: when they are the
    # day's last events no later fetch meets the open breaker, and the run said
    # breaker_open False - so resettle_sweep.py went on to the next day and
    # into the next refusals (F6.1).
    breaker_open = breaker_open or breaker_tripped(client)
    if breaker_open:
        # The events the breaker kept this run from asking for, on the record:
        # PROVIDER_ERROR-only, so a merge keeps an earlier run's reasons.
        for event_id in to_fetch:
            if event_id not in reached:
                skips.add(event_id, "PROVIDER_ERROR", len(by_event[event_id]))

    with_price = sum(1 for r in rows if r.market_p is not None)
    won = sum(1 for r in rows if r.outcome == "WIN")
    staked, value_return = value_rows_return(rows)

    metrics = {
        "rows_in_sheet": len(sheet),
        "sheet_reconstructed": reconstructed,
        "rows_considered": len(considered),
        "include_unpriced": args.include_unpriced,
        "priced_rows_in_sheet": sum(1 for r in sheet if r.get("offered_odds")),
        "events_settled": events_settled,
        "events_in_sheet": len(by_event),
        "rows_settled": len(rows),
        "rows_inserted": inserted,
        "rows_with_market_price": with_price,
        "win_rate": round(won / len(rows), 4) if rows else None,
        "value_rows_settled": len(staked),
        "value_roi": round(value_return / len(staked), 4) if staked else None,
        "breaker_open": breaker_open,
        "refetched_stat_gaps": len(refetch),
        "printed_without_sheet_row": len(printed_only),
        "printed_without_sheet_row_settled": len(printed_rows),
        "skipped": dict(skips.counts.most_common(12)),
    }

    if not rows and not printed_rows:
        # Nothing graded is a failure whatever the cause - the breaker
        # included (2026-10-02: a tripped run reported PARTIAL with zero rows).
        verdict = "FAILED" if by_event else "PARTIAL"
    elif breaker_open or skips.counts:
        verdict = "PARTIAL"
    else:
        verdict = "OK"

    # The skip counter, in full and on disk. SOFA_SUMMARY carries the top
    # twelve, which is enough to see whether the stage worked and not enough
    # to audit it: the reason a row went ungraded is the whole answer to "why
    # did it not come in", and reconstructing it later from the artifacts
    # means guessing. A guess collapses "the match was postponed" and "the
    # provider has no reading of that statistic" into one bucket, and those
    # two are not the same fact about the day.
    #
    # A re-settle of a day MERGES into both files (merge_settled,
    # merge_skipped_events): rows and skips of events this run did not reach
    # stay. An event whose only skip is the breaker's PROVIDER_ERROR was not
    # reached either - its earlier reasons (a stat gap the next refetch needs)
    # are the better record.
    out_path = run_dir / "07_settled.json"
    previous_rows: list[dict[str, Any]] = []
    if out_path.exists():
        try:
            loaded_rows = json.loads(out_path.read_text(encoding="utf-8"))
        except ValueError:
            loaded_rows = []
        if isinstance(loaded_rows, list):
            previous_rows = [r for r in loaded_rows if isinstance(r, dict)]
    # An event this run found void (moved beyond 48 h, awarded) keeps no
    # earlier grade in the artifact: it is a refund now.
    refunded = {
        event_id
        for event_id, reasons in skips.by_event.items()
        if REFUND_REASONS & set(reasons)
    }
    previous_rows = [
        r for r in previous_rows if int(r["sofascore_event_id"]) not in refunded
    ]
    current_rows = [{**vars(r), **extra} for r, extra in zip(rows, row_extras,
                                                              strict=True)]
    merged_rows = merge_settled(previous_rows, current_rows)

    printed_path = run_dir / PRINTED_SETTLED_FILE
    previous_printed: list[dict[str, Any]] = []
    if printed_path.exists():
        try:
            loaded_printed = json.loads(printed_path.read_text(encoding="utf-8"))
        except ValueError:
            loaded_printed = []
        if isinstance(loaded_printed, list):
            previous_printed = [
                r for r in loaded_printed
                if isinstance(r, dict)
                and int(r["sofascore_event_id"]) not in refunded
            ]
    if printed_rows or previous_printed or printed_path.exists():
        # Written only on a day that has such legs (or had): every other
        # day's directory stays exactly as it was.
        write_atomic(
            printed_path,
            json.dumps(merge_settled(previous_printed, printed_rows), indent=2),
        )

    processed = {r.sofascore_event_id for r in rows} | {
        int(r["sofascore_event_id"]) for r in printed_rows
    } | {
        event_id
        for event_id, reasons in skips.by_event.items()
        if set(reasons) != {"PROVIDER_ERROR"}
    }
    previous_events = [
        e for e in previous_skips.get("skipped_events") or [] if isinstance(e, dict)
    ]
    previous_ids = {int(e["sofascore_event_id"]) for e in previous_events}
    current_events = [
        e for e in skips.events(fixtures)
        if int(e["sofascore_event_id"]) in processed
        or int(e["sofascore_event_id"]) not in previous_ids
    ]
    merged_events = merge_skipped_events(previous_events, current_events, processed)
    # The void legs of events this run did not reach stay; the rest are this
    # run's (same rule as merge_skipped_events).
    merged_void = [
        v for v in previous_skips.get(VOID_LEGS_KEY) or []
        if isinstance(v, dict)
        and int(v.get("sofascore_event_id") or 0) not in processed
    ] + skips.void_legs
    write_atomic(
        skips_path,
        json.dumps(
            {
                "date": args.date,
                "include_unpriced": args.include_unpriced,
                "rows_considered": len(considered),
                "rows_settled": len(merged_rows),
                "rows_settled_this_run": len(rows),
                "merged_with_previous": bool(previous_rows or previous_skips),
                "events_in_sheet": len(by_event),
                "events_settled": events_settled,
                "breaker_open": breaker_open,
                "skipped": skip_totals(merged_events),
                "skipped_events": merged_events,
                VOID_LEGS_KEY: sorted(
                    merged_void,
                    key=lambda v: (v["sofascore_event_id"], v["market"],
                                   v["subject"], v["line"], v["direction"])),
            },
            indent=2,
        ),
    )

    write_atomic(out_path, json.dumps(merged_rows, indent=2))

    print(
        "SOFA_SUMMARY: "
        + json.dumps(
            {
                "stage": "SETTLE",
                "verdict": verdict,
                "metrics": metrics,
                "output_path": str(out_path),
                "skips_path": str(skips_path),
            }
        ),
        flush=True,
    )
    return {"OK": 0, "PARTIAL": 1, "FAILED": 2}[verdict]


if __name__ == "__main__":
    sys.exit(main())
