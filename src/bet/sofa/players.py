"""F54 — per-player football markets, from `/event/{id}/lineups`.

Everything else in this pipeline is measured on a *side*: a team's corners, a
player's games in tennis, where the player IS the side. Superbet also prices
the individual footballer — "Zawodnik - liczba strzalow", 283 selections on one
MLS fixture alone — and until now every one of those landed in
`unmapped_markets`.

Three things make this family different from every other one, and each of them
is a way to get it wrong:

**One call serves every player.** `/event/{id}/player/{playerId}/statistics`
would be one request per player per historical match — for a 20-man squad over
a ten-match sample that is 200 requests for one fixture's shot market, on a
bridge whose whole capacity is 11.7 req/s. `/event/{id}/lineups` carries the
same per-player statistics for both squads in a single payload, and SAMPLES
already visits exactly these events for the team metrics. So a player sample
costs one extra request per historical event, not two hundred.

**The sample is the player's appearances, not the team's matches.** A squad
member who did not take the pitch has `totalShots: 0` in the payload and no
`minutesPlayed` at all. Counting that as a zero would be the L1/L2 fabrication
in its purest form, and it would be wrong about the bet too: Superbet voids a
player market when the player does not play, it does not settle it at zero.
`minutesPlayed` is therefore the appearance gate, and it is the only one.

**A missing statistic here sometimes IS a zero, and we have to prove which.**
`goalAssist` is written for all 31 players who appeared in the recorded payload
(`docs/sofa/evidence/event_16363633_lineups.json`), so a missing one is missing
data. `onTargetScoringAttempt` is written for only 6 of those 31 — Sofascore
omits it when the player had none. Defaulting it to zero would normally be the
forbidden move; here it is provable, because the payload carries the
decomposition:

    totalShots == onTargetScoringAttempt + shotOffTarget
                  + blockedScoringAttempt + hitWoodwork

which held for 31 of 31 appearing players. So the zero is taken only when that
identity closes with it, and refused as INTERNAL_INCONSISTENT when it does not.
A metric with no such identity available does not get a defaulted zero at all,
which is why `totalOffside` is not in this table (see the note there).
"""

from __future__ import annotations

import re
from typing import Any

from bet.sofa import shot_detail
from bet.sofa.contracts import GapReason
from bet.sofa.metrics import (
    OMITTED_ZERO_KEYS,
    OWN_FEED_MARKER,
    extract_flat_statistics,
)
from bet.sofa.names import normalize_name

# The per-player quantities Superbet prices as a ladder AND Sofascore reports
# in `/lineups`. Both halves are required: a metric with no market is a call we
# pay for and cannot bet (A5), and a market with no metric is a row with no
# sample behind it.
#
# `zero_when_absent` says whether Sofascore omits the key for a player whose
# value was zero. When it is True, `identity` names the decomposition that must
# close for the zero to be taken.
PLAYER_METRICS: dict[str, dict[str, Any]] = {
    "player_shots_for": {
        "sofascore": "totalShots",
        # Present for every player in the payload, appearing or not — 40 of
        # 40. Nothing to infer.
        "zero_when_absent": False,
    },
    "player_shots_on_target_for": {
        "sofascore": "onTargetScoringAttempt",
        # Present for 6 of the 31 who appeared. The other 25 had no shot on
        # target, and the shots decomposition proves it.
        "zero_when_absent": True,
        "identity": (
            "totalShots",
            (
                "onTargetScoringAttempt",
                "shotOffTarget",
                "blockedScoringAttempt",
                "hitWoodwork",
            ),
        ),
    },
    "player_assists_for": {
        "sofascore": "goalAssist",
        # Present for 31 of the 31 who appeared, including every zero.
        "zero_when_absent": False,
    },
    # 2026-09-29: the four below are omitted on a zero (present for 9-50% of
    # appearing players over 400 cached matches), and no in-player
    # decomposition proves the zero. The TEAM figure does: over ~1,550
    # team-games the appearing players' values summed exactly to the team's
    # `/statistics` value in 97.7% (fouls), 98.0% (tackles), 97.9%
    # (interceptions) and 98.9% (offsides). So a missing key is taken as zero
    # only in a team-game where that sum closes (`team_sum`), and is a gap in
    # the 1-2% where it does not - the offsides note that stood here asked
    # for exactly this measurement.
    #
    # "Zawodnik - liczba fauli na zawodniku" (`wasFouled`) is not a team_sum
    # metric: summed against the opponent's fouls it closed in only 58.1% of
    # team-games. It is proven another way (`opponent_bound`, below). "...
    # odbiorow na zawodniku" has no Sofascore key that means it.
    "player_fouls_for": {
        "sofascore": "fouls",
        "zero_when_absent": True,
        "team_sum": "fouls",
    },
    "player_tackles_for": {
        "sofascore": "totalTackle",
        "zero_when_absent": True,
        "team_sum": "totalTackle",
    },
    "player_interceptions_for": {
        "sofascore": "interceptionWon",
        "zero_when_absent": True,
        "team_sum": "interceptionWon",
    },
    "player_offsides_for": {
        "sofascore": "totalOffside",
        "zero_when_absent": True,
        "team_sum": "offsides",
    },
    # epochs.FOOTBALL_PLAYER_PROPS_V2: "Zawodnik - liczba fauli na
    # zawodniku". The 58% above is right and is not the question: the
    # opponent's fouls include fouls with no fouled player (a handball), so
    # the squad's `wasFouled` sum falls short of them by ~0.6 a team-game
    # and never exceeds them. Measured 2026-10-20 over 25,550 cached
    # team-games (docs/sofa/evidence/football_player_props_v2_2026-10-21.md;
    # scripts/sofa/measure_player_props_v2.py proof): against the opposing
    # players' fouls, in the 2,224 where Sofascore wrote the key for EVERY
    # appearing player (zeros included) the shortfall averages 0.71, in the
    # 23,326 where it omits zeros 0.58 - the omitted keys hide nothing; the
    # bound below holds in 23,077 of the 23,162 omitting team-games with a
    # team fouls figure (99.6%) and 2,134 of 2,146 full ones. So a missing key is
    # a zero only in a team-game where the side's feed writes the key at all
    # and its sum lies within [opponent fouls - OPPONENT_BOUND_MAX_SHORTFALL,
    # opponent fouls] (`opponent_bound`); anywhere else it is a gap.
    "player_fouls_drawn_for": {
        "sofascore": "wasFouled",
        "zero_when_absent": True,
        "opponent_bound": "fouls",
    },
    # epochs.SHOT_DETAIL_MARKETS: a footballer's shots by place / body part,
    # counted from the match's /shotmap (bet.sofa.shot_detail), never from
    # /lineups. `squad_statistics(..., shotmap=...)` writes them under
    # shot_detail.stat_key(metric) only where the player's shotmap shots
    # equal his lineups `totalShots`; anywhere else (no shotmap, a mismatch)
    # the key is absent and the value is a gap, never a zero.
    **{
        metric: {"sofascore": shot_detail.stat_key(metric),
                 "zero_when_absent": False}
        for metric in shot_detail.METRICS
    },
}

# The metrics OFFER reads only under epochs.FOOTBALL_PLAYER_PROPS_V2
# (market_mapper.PLAYER_PROPS_V2_NAMES); SHEET marks their rows.
PLAYER_PROPS_V2_METRICS = frozenset({"player_fouls_drawn_for"})

# Written by `squad_statistics` into each appearing player's statistics: the
# Sofascore keys whose absence this team-game proves to be zero.
ZERO_PROVEN_KEY = "_zero_proven_by_team_sum"

# Written by `squad_statistics` (given the match's `/statistics`) into each
# appearing player's statistics: the team keys of metrics.OWN_FEED_MARKER
# whose own feed marker the payload lacks (totalTackle without
# wonTacklePercent - the thin tackles feed, ~5.6 a match against 31 with the
# marker). A player metric whose `team_sum` key is listed is no count in that
# match (extract_player_metric: ZERO_NOT_RECORDED), whatever its value: the
# players' figures sum to the team's in ~98% of team-games, so the thin team
# feed is a thin player feed (2026-12-07 replay: player tackles in such
# matches averaged 0.27 against 1.37, OVER 0.5 hit 0.20 against 0.68 -
# docs/sofa/history/REFIT_ZAWODNICY_2026-12-07.md).
THIN_FEED_KEY = "_thin_own_feed_keys"

# The same for the `opponent_bound` metrics (fouls drawn): the Sofascore keys
# whose absence the opponent's team figure proves zero in this team-game. A
# key of its own so the team-sum list above stays what it was.
ZERO_PROVEN_BY_OPPONENT_KEY = "_zero_proven_by_opponent_bound"

# How far a squad's `wasFouled` sum may fall short of the opponent's fouls
# for its missing keys to read as zeros. Where every key is written the
# shortfall is 0-3 in 99.2% of 2,224 team-games and 0-4 in 99.8%; a larger
# one is a feed that dropped fouled players, not fouls without a victim.
OPPONENT_BOUND_MAX_SHORTFALL = 4.0

# Written by `squad_statistics` into each entry that has statistics: did he
# start (the payload's `substitute` false)? Superbet voids a player market on
# a footballer who did not START: Patrik Walemark (Lech, 2026-10-10) came on
# for 30 minutes with 2 shots on target and his "celne strzały powyżej 0.5"
# came back as "Zwrot" on the operator's slip (operator, 2026-10-11: the rule).
STARTED_KEY = "_started"

# Written by `squad_statistics` when it is given a shotmap: the entry's
# position ("G" / "D" / "M" / "F"; the lineups entry's, else the player's),
# which the shot-detail estimator pools by (shot_detail.forecast).
POSITION_KEY = "_position"

# Written by `squad_statistics(..., slug_name=True)` (epochs.
# PLAYER_SLUG_NAME_FROM_UTC): the entry's Sofascore `slug` as a normalised
# name. Sofascore's `name` is sometimes a nickname and the slug the full
# name Superbet writes: "Jeff Chabot", slug "julian-chabot" (Stuttgart).
SLUG_NAME_KEY = "_slug_name"

# Written by `squad_statistics(..., player_id=True)` (epochs.
# PLAYER_HISTORY_ANY_TEAM_FROM_UTC): the entry's Sofascore player id.
PLAYER_ID_KEY = "_player_id"


def player_id_of(stats: dict[str, Any] | None) -> int | None:
    value = (stats or {}).get(PLAYER_ID_KEY)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def position(stats: dict[str, Any] | None) -> str | None:
    value = (stats or {}).get(POSITION_KEY)
    return value if isinstance(value, str) and value else None


def started(stats: dict[str, Any] | None) -> bool | None:
    """Did this squad entry start the match? None when the payload says not."""
    value = (stats or {}).get(STARTED_KEY)
    return value if isinstance(value, bool) else None


def is_player_metric(metric: str) -> bool:
    return metric in PLAYER_METRICS


def _statistic(stats: dict[str, Any], key: str) -> float | None:
    value = stats.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


# epochs.FOOTBALL_PLAYER_COVERAGE_FROM_UTC (fix a): the shots decomposition
# WITHOUT `hitWoodwork`. A shot off the woodwork is already counted in
# `shotOffTarget` (or `onTargetScoringAttempt`), so adding `hitWoodwork` counts
# it twice: over the newest 20,000 cached lineups 213,047 of 213,047 appearing
# footballers closed `totalShots == onTarget + offTarget + blocked`, while the
# four-part identity above failed for exactly the 2,116 whose missing
# `onTargetScoringAttempt` sat beside a `hitWoodwork` - a provable zero
# refused as INTERNAL_INCONSISTENT (scripts/sofa/measure_player_coverage.py
# identity; docs/sofa/evidence/football_player_coverage_2026-10-21.md).
SHOTS_IDENTITY_PARTS = (
    "onTargetScoringAttempt",
    "shotOffTarget",
    "blockedScoringAttempt",
)


def extract_player_metric(
    metric: str, stats: dict[str, Any] | None, *, woodwork_once: bool = False
) -> float | GapReason:
    """One player's value for one metric in one match.

    `stats` is the `statistics` object of one entry of a `/lineups` squad list.
    Returns a GapReason rather than a number whenever the payload does not
    settle the question, including the case where an absent key *might* be a
    zero but the identity that would prove it does not close.

    `woodwork_once` (epochs.FOOTBALL_PLAYER_COVERAGE_FROM_UTC): the shots
    identity is read without `hitWoodwork` (SHOTS_IDENTITY_PARTS), which a
    woodwork shot is already counted in. False: the identity as configured.
    """
    config = PLAYER_METRICS.get(metric)
    if config is None:
        return GapReason.STAT_KEY_ABSENT
    if not stats:
        return GapReason.NO_STATISTICS

    # The appearance gate. A squad member who never came on has no
    # `minutesPlayed`, and Superbet voids his market rather than settling it.
    if _statistic(stats, "minutesPlayed") is None:
        return GapReason.EVENT_NOT_FINISHED

    # metrics.OWN_FEED_MARKER: the team's feed of this key is thin in this
    # match (THIN_FEED_KEY) - no count, a recorded value included
    team_key = config.get("team_sum")
    if team_key and team_key in (stats.get(THIN_FEED_KEY) or ()):
        return GapReason.ZERO_NOT_RECORDED

    key = str(config["sofascore"])
    value = _statistic(stats, key)
    if value is not None:
        return value

    if not config.get("zero_when_absent"):
        return GapReason.STAT_KEY_ABSENT

    if config.get("team_sum"):
        proven = stats.get(ZERO_PROVEN_KEY) or ()
        return 0.0 if key in proven else GapReason.STAT_KEY_ABSENT

    if config.get("opponent_bound"):
        proven = stats.get(ZERO_PROVEN_BY_OPPONENT_KEY) or ()
        return 0.0 if key in proven else GapReason.STAT_KEY_ABSENT

    identity = config.get("identity")
    if not identity:
        return GapReason.STAT_KEY_ABSENT
    whole_key, part_keys = identity
    if woodwork_once and whole_key == "totalShots":
        part_keys = SHOTS_IDENTITY_PARTS
    whole = _statistic(stats, str(whole_key))
    if whole is None:
        # Without the total there is nothing to check the zero against.
        return GapReason.STAT_KEY_ABSENT
    parts = 0.0
    for part_key in part_keys:
        if part_key == key:
            continue
        part = _statistic(stats, str(part_key))
        if part is not None:
            parts += part
    if abs(whole - parts) > 1e-9:
        # The absent key is not zero: the other components do not account for
        # the player's shots. Refuse rather than invent the remainder.
        return GapReason.INTERNAL_INCONSISTENT
    return 0.0


def team_totals(
    statistics: Any, *, is_home: bool, omitted_zero: bool = False
) -> dict[str, float]:
    """One side's whole-match `/statistics` values, by Sofascore key.

    `omitted_zero` (epochs.PLAYER_OMITTED_ZERO_FROM_UTC): a key of
    metrics.OMITTED_ZERO_KEYS the per-half full feed omitted on a 0-0 is the
    team's 0, as the team reader takes it (metrics.fill_omitted_zero_pairs) -
    the 0-0 offsides of 401 in 6,000 recent matches, where the players' sum
    was 0-0 in 397 (docs/sofa/history/AUDYT_POKRYCIA_2026-10-23.md, B6). A key
    the payload sends is never touched. False: the raw payload only."""
    out = _raw_team_totals(statistics, is_home=is_home)
    if omitted_zero and isinstance(statistics, dict):
        whole = extract_flat_statistics(statistics).get("ALL") or {}
        for key in OMITTED_ZERO_KEYS:
            if key not in out and key in whole:
                out[key] = whole[key][0 if is_home else 1]
    return out


def thin_own_feed_keys(statistics: Any) -> list[str]:
    """The team keys of metrics.OWN_FEED_MARKER this match's `/statistics`
    payload carries (ALL period, either side) without the key's own marker -
    sorted; as metrics.zero_pair_not_recorded clause d (a payload without the
    key at all is not judged: its players' missing keys stay gaps)."""
    keys = (set(_raw_team_totals(statistics, is_home=True))
            | set(_raw_team_totals(statistics, is_home=False)))
    return sorted(k for k, marker in OWN_FEED_MARKER.items()
                  if k in keys and marker not in keys)


def _raw_team_totals(statistics: Any, *, is_home: bool) -> dict[str, float]:
    out: dict[str, float] = {}
    if not isinstance(statistics, dict):
        return out
    for period in statistics.get("statistics") or []:
        if not isinstance(period, dict) or period.get("period") != "ALL":
            continue
        for group in period.get("groups") or []:
            for item in (group or {}).get("statisticsItems") or []:
                if not isinstance(item, dict):
                    continue
                key = item.get("key")
                value = item.get("homeValue" if is_home else "awayValue")
                if isinstance(key, str) and isinstance(value, int | float):
                    if not isinstance(value, bool):
                        out[key] = float(value)
    return out


def _zero_proven(
    squad: dict[str, dict[str, Any]], totals: dict[str, float]
) -> list[str]:
    """The team_sum metrics whose missing keys this team-game proves zero."""
    proven: list[str] = []
    appearing = [
        st for st in squad.values() if _statistic(st, "minutesPlayed") is not None
    ]
    for config in PLAYER_METRICS.values():
        team_key = config.get("team_sum")
        if not team_key or team_key not in totals or not appearing:
            continue
        key = str(config["sofascore"])
        summed = sum(_statistic(st, key) or 0.0 for st in appearing)
        if abs(summed - totals[team_key]) < 1e-9:
            proven.append(key)
    return proven


def _zero_proven_by_opponent(
    squad: dict[str, dict[str, Any]], opponent: dict[str, float]
) -> list[str]:
    """The opponent_bound metrics whose missing keys this team-game proves
    zero: the side's feed writes the key for at least one appearing player
    and the side's sum lies within OPPONENT_BOUND_MAX_SHORTFALL below the
    opponent's team figure (never above it)."""
    proven: list[str] = []
    appearing = [
        st for st in squad.values() if _statistic(st, "minutesPlayed") is not None
    ]
    for config in PLAYER_METRICS.values():
        team_key = config.get("opponent_bound")
        if not team_key or team_key not in opponent or not appearing:
            continue
        key = str(config["sofascore"])
        if not any(_statistic(st, key) is not None for st in appearing):
            continue
        summed = sum(_statistic(st, key) or 0.0 for st in appearing)
        shortfall = opponent[team_key] - summed
        if -1e-9 < shortfall < OPPONENT_BOUND_MAX_SHORTFALL + 1e-9:
            proven.append(key)
    return proven


def squad_statistics(
    lineups: dict[str, Any] | None,
    *,
    is_home: bool,
    statistics: Any = None,
    shotmap: dict[str, Any] | None = None,
    omitted_zero: bool = False,
    slug_name: bool = False,
    player_id: bool = False,
) -> dict[str, dict[str, Any]] | None:
    """`{normalised player name: statistics}` for one side of one match.

    None when the payload carries no squad for that side, which is a different
    fact from an empty squad and must not be read as "nobody played".

    `statistics` is the match's `/statistics` payload, when the caller holds
    it: it is what proves a team_sum metric's missing keys zero (each
    appearing player's statistics then carry ZERO_PROVEN_KEY). Without it a
    missing key of such a metric stays a gap.

    `shotmap` is the match's `/shotmap` payload (epochs.SHOT_DETAIL_MARKETS),
    when the caller asked for it: each entry with statistics then carries
    POSITION_KEY and, when the shotmap is a football one with content and
    gives him exactly his lineups `totalShots`, his shot-detail counts under
    shot_detail.stat_key(metric). A starter with no shot in the shotmap and
    `totalShots` 0 counts zero; a mismatch is a gap. None, the default,
    writes neither.

    `omitted_zero` (epochs.PLAYER_OMITTED_ZERO_FROM_UTC): the team figure
    that proves a team_sum zero is team_totals(omitted_zero=True) - a team
    0-0 the feed omitted proves its appearing players' zeros.

    `slug_name` (epochs.PLAYER_SLUG_NAME_FROM_UTC): each entry with
    statistics also carries SLUG_NAME_KEY, its `slug` read as a name
    ("julian-chabot" -> "julian chabot"), what match_player_by_slug reads.

    `player_id` (epochs.PLAYER_HISTORY_ANY_TEAM_FROM_UTC): each entry with
    statistics also carries PLAYER_ID_KEY, his Sofascore player id - what a
    footballer's starts for another team are found by.
    """
    if not lineups:
        return None
    side = lineups.get("home" if is_home else "away")
    if not isinstance(side, dict):
        return None
    players = side.get("players")
    if not isinstance(players, list):
        return None

    out: dict[str, dict[str, Any]] = {}
    homonyms: set[str] = set()
    for entry in players:
        if not isinstance(entry, dict):
            continue
        player = entry.get("player")
        if not isinstance(player, dict):
            continue
        name = player.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        stats = entry.get("statistics")
        key = normalize_name(name)
        record = dict(stats) if isinstance(stats, dict) else {}
        substitute = entry.get("substitute")
        if record and isinstance(substitute, bool):
            record[STARTED_KEY] = not substitute
        if record and shotmap is not None:
            _add_shot_detail(record, entry, player, shotmap)
        if record and player_id:
            pid = player.get("id")
            if isinstance(pid, int) and not isinstance(pid, bool):
                record[PLAYER_ID_KEY] = pid
        if record and slug_name:
            slug = player.get("slug")
            if isinstance(slug, str) and slug.strip():
                record[SLUG_NAME_KEY] = normalize_name(slug.replace("-", " "))
        if key in out:
            # Two squad members with one name (24 of 1,806 cached football
            # squad-sides, 2026-09-29: "ederson", "marcos paulo"): which one
            # Superbet means cannot be told, and the later one used to
            # overwrite the earlier. Neither is a candidate.
            homonyms.add(key)
        out[key] = record
    for key in homonyms:
        del out[key]
    if statistics is not None:
        thin = thin_own_feed_keys(statistics)
        if thin:
            for st in out.values():
                if _statistic(st, "minutesPlayed") is not None:
                    st[THIN_FEED_KEY] = thin
        proven = _zero_proven(out, team_totals(
            statistics, is_home=is_home, omitted_zero=omitted_zero))
        if proven:
            for st in out.values():
                if _statistic(st, "minutesPlayed") is not None:
                    st[ZERO_PROVEN_KEY] = proven
        by_opponent = _zero_proven_by_opponent(
            out, team_totals(statistics, is_home=not is_home))
        if by_opponent:
            for st in out.values():
                if _statistic(st, "minutesPlayed") is not None:
                    st[ZERO_PROVEN_BY_OPPONENT_KEY] = by_opponent
    return out


def _add_shot_detail(
    record: dict[str, Any], entry: dict[str, Any], player: dict[str, Any],
    shotmap: dict[str, Any],
) -> None:
    """POSITION_KEY and the shot-detail counts of one squad entry (see
    squad_statistics); the counts only where the shotmap's total for him is
    his lineups `totalShots`."""
    pos = entry.get("position") or player.get("position")
    if isinstance(pos, str) and pos:
        record[POSITION_KEY] = pos
    pid = player.get("id")
    if not isinstance(pid, int) or isinstance(pid, bool):
        return
    total = shot_detail.player_shot_total(shotmap, pid)
    lineup_total = _statistic(record, "totalShots")
    if total is None or lineup_total is None or abs(lineup_total - total) > 1e-9:
        return
    counts = shot_detail.player_counts(shotmap, pid)
    if counts is None:
        return
    for metric, value in counts.items():
        record[shot_detail.stat_key(metric)] = value


# How close a Superbet player name has to come to a Sofascore one.
#
# Higher than the team threshold of 70. A squad is a closed list of ~20 names
# competing for one match, and the failure mode is not "no match" but "the
# wrong team-mate" — two forwards from the same country share more of a name
# than two clubs do.
#
# Neither number is fitted, and both should be said plainly: 85 is chosen
# because a squad is a harder discrimination than a two-club board, and the
# margin of 5.0 is simply the one `run_settle._subject_is_home` already uses.
# That margin was set for a choice between TWO candidates; a squad offers
# twenty, so the maximum of the noise is larger and 5.0 is, if anything,
# generous. It is inherited rather than measured because there is no settled
# player row to measure it on yet — which is exactly what the first settled
# day of this family will provide.
PLAYER_MATCH_THRESHOLD = 85.0
PLAYER_MATCH_MARGIN = 5.0


def match_player(
    superbet_name: str, candidates: dict[str, dict[str, Any]]
) -> str | None:
    """Which squad member Superbet means, or None when it is not clear.

    Superbet writes "Tolo, Nouhou" and "Castan, Luciano"; Sofascore writes
    "Nouhou Tolo". `token_sort_ratio` bridges the inversion — it is the same
    scorer `determine_side` uses on club names — and the comma is dropped by
    the normaliser's non-ASCII pass, so no special case is needed for it.

    Returning None rather than the best guess is the point. A player market
    priced against a team-mate's sample is the F31 defect with a smaller
    subject, and nothing downstream could catch it on merit.
    """
    from rapidfuzz import fuzz

    target = normalize_name(superbet_name.replace(",", " "))
    if not target or not candidates:
        return None

    scored = sorted(
        ((fuzz.token_sort_ratio(target, name), name) for name in candidates),
        reverse=True,
    )
    best_score, best_name = scored[0]
    if best_score < PLAYER_MATCH_THRESHOLD:
        return None
    if len(scored) > 1 and best_score - scored[1][0] < PLAYER_MATCH_MARGIN:
        return None
    return best_name


# The fewest name tokens a token match must share. Measured 2026-10-11 on
# 10-08..10-10 (docs/sofa/evidence/player_name_tokens_2026-10-11.md): against
# the squad members `match_player` already finds, the token rule picked the
# same person in 20,033 of 20,033 squad-matches; on the players it newly finds
# with >= 2 shared tokens, Superbet's own shots-0.5 price ranks their sample hit
# rate like it ranks the fuzzy matches' (Spearman 0.513, n=108, vs 0.506,
# n=1,471; a random team-mate 0.039). With ONE shared token it was 0.292
# (n=23) - not shown to be the same person, so a lone token never matches.
PLAYER_TOKEN_MIN_SHARED = 2


def _name_tokens(name: str) -> frozenset[str]:
    return frozenset(
        t for t in normalize_name(name.replace(",", " ")).split() if len(t) >= 2
    )


def match_player_by_tokens(
    superbet_name: str, candidates: dict[str, dict[str, Any]] | None
) -> str | None:
    """The one squad member whose name is a token subset (or superset) of the
    Superbet name, sharing at least PLAYER_TOKEN_MIN_SHARED tokens; else None.

    Superbet writes many players under their full registered name, Sofascore
    under the name they play by: "Andrade, Matheus Araujo" / "Matheus Araujo",
    "Santos Batista, Joao Gabriel" / "Joao Gabriel". `token_sort_ratio` scores
    those 61-78, under the 85 `match_player` needs, and the player had no
    sample at all. Containment of whole tokens is a different question from
    similarity, so it is asked separately and only where `match_player` found
    nobody (`build_player_samples`). Two contained names - even a one-token
    "carlos" beside "joao carlos" - are no answer.
    """
    target = _name_tokens(superbet_name)
    if len(target) < PLAYER_TOKEN_MIN_SHARED or not candidates:
        return None
    contained = [
        (name, tokens)
        for name in candidates
        if (tokens := _name_tokens(name)) and (tokens <= target or target <= tokens)
    ]
    if len(contained) != 1:
        return None
    name, tokens = contained[0]
    return name if len(tokens & target) >= PLAYER_TOKEN_MIN_SHARED else None


# Surname + first-name prefix (identity plan K7). Measured 2026-10-14 on the
# players match_player / the token rule matched on 10-12..10-14 (starts-only
# samples): 1,827 of 1,827 picked the same person; with a shared first INITIAL
# instead of a prefix 6 of 1,814 were another man (Reina Campos, Alberto ->
# Andres Campos; Brazilian "... Silva" / "... Santos"). On the unmatched it
# finds 22 in three days (Treymaurice Nyoni / Trey Nyoni, Benjamin Joshua
# Chrisene / Ben Chrisene, Evan N Dicka / Evan Ndicka).
# docs/sofa/history/RAPORT_K3_K7_TOZSAMOSC_2026-10-14.md.
PLAYER_FIRST_NAME_PREFIX_MIN = 3


def _surname_given(name: str) -> tuple[list[str], list[str]] | None:
    """(surname tokens, given-name tokens) of a Superbet name: "Surname,
    Given" when it has a comma, else the last token is the surname (two when
    the one before it is a lone letter: "Evan N Dicka"). A one-word name has
    no surname to anchor on: None."""
    if "," in name:
        sur, given = name.split(",", 1)
        st, gt = normalize_name(sur).split(), normalize_name(given).split()
    else:
        tokens = normalize_name(name).split()
        if len(tokens) < 2:
            return None
        st, gt = tokens[-1:], tokens[:-1]
        if len(tokens) >= 3 and len(tokens[-2]) == 1:
            st, gt = tokens[-2:], tokens[:-2]
    return (st, gt) if st and gt else None


def match_player_by_surname(
    superbet_name: str, candidates: dict[str, dict[str, Any]] | None
) -> str | None:
    """The one squad member with this surname whose first name and
    Superbet's share a prefix of at least PLAYER_FIRST_NAME_PREFIX_MIN
    letters ("ben" / "benjamin", "trey" / "treymaurice"); else None.

    Superbet registers the full name, Sofascore the one a player plays by:
    "Benjamin Anthony Brereton Diaz" / "Ben Brereton Diaz", "Samuel Edward
    Field" / "Sam Field". Neither `match_player` (similarity) nor the token
    rule (containment) bridges a short first name. The surname is compared
    whole - a substring would read "Berg, Patrick" as Nicolai Remberg - and
    two candidates are no answer. Asked only where both other matchers found
    nobody (`build_player_samples`)."""
    parts = _surname_given(superbet_name)
    if parts is None or not candidates:
        return None
    st, gt = parts
    keys = {st[-1], "".join(st)} | ({"".join(st[-2:])} if len(st) >= 2 else set())
    first = gt[0]
    hits = []
    for name in candidates:
        tokens = normalize_name(name).split()
        if len(tokens) < 2:
            continue
        if not keys & {tokens[-1], "".join(tokens[-2:])}:
            continue
        short, long_ = sorted((first, tokens[0]), key=len)
        if len(short) >= PLAYER_FIRST_NAME_PREFIX_MIN and long_.startswith(short):
            hits.append(name)
    return hits[0] if len(hits) == 1 else None


# epochs.FOOTBALL_PLAYER_COVERAGE_FROM_UTC (fix c): Superbet writes a
# Cyrillic name in the Polish transliteration, Sofascore in the English one -
# "Jehor Macenko" / "Yegor Matsenko", "Wiktor Cyhankow" / "Viktor Tsygankov",
# "Wladislaw Krasowskij" / "Vladislav Krasovskiy", "Bohdan Wjunnyk" / "Bogdan
# Viunnyk" - and an elision mark differently ("N`Lundulu" / "N'Lundulu").
# No similarity threshold bridges them without also bridging two team-mates
# ("Kirian" / "Adrian Rodriguez" scored over 85 once the letters were folded),
# so the folded names are compared only by the two rules that ask for whole
# tokens: match_player_by_tokens and match_player_by_surname.
_TRANSLIT_FOLD = (
    ("szcz", "shch"), ("sz", "sh"), ("cz", "ch"), ("x", "ks"), ("w", "v"),
    ("tz", "c"), ("ts", "c"), ("y", "i"), ("j", "i"), ("kh", "h"),
    ("g", "h"),
)


def _fold_part(part: str) -> str:
    s = normalize_name(part)
    s = re.sub(r"\s*\(r\)$", "", s)  # a Sofascore "II" suffix, not a reserve
    s = re.sub(r"[`'’.]", "", s)
    for old, new in _TRANSLIT_FOLD:
        s = s.replace(old, new)
    return re.sub(r"\s+", " ", s).strip()


def transliteration_key(name: str) -> str:
    """`name` folded across the Polish / English transliteration of Cyrillic
    and elision marks; a comma ("Surname, Given") is kept for the surname
    rule."""
    if "," in name:
        sur, given = name.split(",", 1)
        return f"{_fold_part(sur)}, {_fold_part(given)}"
    return _fold_part(name)


def match_player_by_transliteration(
    superbet_name: str, candidates: dict[str, dict[str, Any]] | None
) -> str | None:
    """The one squad member the token or the surname rule finds once both
    names are folded by transliteration_key; else None (two folded
    candidates under one key are no answer either)."""
    if not candidates:
        return None
    folded: dict[str, str] = {}
    clash: set[str] = set()
    for name in candidates:
        key = transliteration_key(name)
        if key in folded:
            clash.add(key)
        folded[key] = name
    for key in clash:
        del folded[key]
    target = transliteration_key(superbet_name)
    stub: dict[str, dict[str, Any]] = {key: {} for key in folded}
    hit = match_player_by_tokens(target, stub)
    if hit is None:
        hit = match_player_by_surname(target, stub)
        parts = _surname_given(target)
        if hit is not None and parts is not None and not _given_names_agree(
                parts[1][0], hit.split()[0]):
            hit = None
    return folded[hit] if hit is not None else None


# epochs.FOOTBALL_PLAYER_COVERAGE_FROM_UTC (fix c): Superbet's full Spanish /
# Portuguese registered name puts the surname Sofascore keeps in the middle:
# "Javier Martinez Calvo" / "Javi Martinez", "Juan Jose Sanchez Romero" /
# "Juanjo Sanchez", "Santiago Garcia Gonzalez" / "Santi Garcia". The surname
# rule takes Superbet's LAST token as the surname and misses them. An Arabic
# "Abdul..." given name is no prefix ("Abdulelah" / "Abdul Rahman Al
# Khaibari" are two men), so there the first names must be equal.
_GIVEN_NAME_NO_PREFIX = ("abd", "abdul", "abu")


def _given_names_agree(first: str, other: str) -> bool:
    """One first name is a prefix of the other (PLAYER_FIRST_NAME_PREFIX_MIN
    letters at least), never through an "Abdul..." prefix."""
    short, long_ = sorted((first, other), key=len)
    if short in _GIVEN_NAME_NO_PREFIX and short != long_:
        return False
    return len(short) >= PLAYER_FIRST_NAME_PREFIX_MIN and long_.startswith(short)


def match_player_by_inner_surname(
    superbet_name: str, candidates: dict[str, dict[str, Any]] | None
) -> str | None:
    """The one squad member whose LAST name token is one of the later tokens
    of a three-or-more-token Superbet name (no comma), the first names
    sharing a prefix of PLAYER_FIRST_NAME_PREFIX_MIN letters; else None."""
    if "," in superbet_name or not candidates:
        return None
    tokens = normalize_name(superbet_name).split()
    if len(tokens) < 3:
        return None
    first, later = tokens[0], set(tokens[1:])
    hits = []
    for name in candidates:
        cand = normalize_name(name).split()
        if len(cand) < 2 or cand[-1] not in later or len(cand[-1]) < 3:
            continue
        if _given_names_agree(first, cand[0]):
            hits.append(name)
    return hits[0] if len(hits) == 1 else None


def match_player_by_slug(
    superbet_name: str, candidates: dict[str, dict[str, Any]] | None
) -> str | None:
    """epochs.PLAYER_SLUG_NAME_FROM_UTC: the one squad member whose slug
    (SLUG_NAME_KEY, squad_statistics(slug_name=True)) holds exactly the
    Superbet name's tokens, in any order ("Chabot, Julian" too), at least
    PLAYER_TOKEN_MIN_SHARED of them; the squad key (his Sofascore name) or
    None. Two members with that slug: None."""
    if not candidates:
        return None
    target = _name_tokens(superbet_name)
    if len(target) < PLAYER_TOKEN_MIN_SHARED:
        return None
    hits = [
        name for name, stats in candidates.items()
        if isinstance(slug := (stats or {}).get(SLUG_NAME_KEY), str)
        and _name_tokens(slug) == target
    ]
    return hits[0] if len(hits) == 1 else None


def best_player_score(
    superbet_name: str, candidates: dict[str, dict[str, Any]] | None
) -> float:
    """The best `match_player` score of `superbet_name` in one squad (0 when
    the squad or the name is empty). SETTLE uses it to ask whether the OTHER
    squad holds a candidate as good as the one matched in the player's own."""
    from rapidfuzz import fuzz

    target = normalize_name(superbet_name.replace(",", " "))
    if not target or not candidates:
        return 0.0
    return max(float(fuzz.token_sort_ratio(target, name)) for name in candidates)


def player_sample_key(market: str, subject: str) -> str:
    """How a player sample is keyed in `FixtureSamples.players`.

    Exactly the (market, subject) pair a rung carries, so nothing downstream
    has to re-run the name match SAMPLES already did — and so the sheet, the
    confidence view and any audit all look the sample up the same way.
    """
    return f"{market}|{subject}"


def player_observations(
    fixture_samples: dict[str, Any], market: str, subject: str
) -> list[Any]:
    """This player row's own observations out of a raw 03_samples.json entry.

    Takes the JSON dict rather than the model because that is what the
    artifact-reading stages hold. Returns [] when the player has no sample,
    which is the same answer the metrics axis gives for a missing metric.
    """
    entry = (fixture_samples.get("players") or {}).get(
        player_sample_key(market, subject)
    )
    if not isinstance(entry, dict):
        return []
    observations = entry.get("observations")
    return list(observations) if isinstance(observations, list) else []
