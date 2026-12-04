"""A score model for hockey, basketball and volleyball - the measured sports.

Until 2026-10-01 these sports had no model: SHADOW recorded Superbet's lines,
SHADOW_SETTLE graded them against Superbet's own devigged price. This module
is the first model of the score itself, built on what the pipeline already trusts:

  * the rating is football_rating.RatingBook - opponent-adjusted attack and
    defence ratios per competition, league strength learnt only across
    leagues, ratios shrunk toward 1 outside their league - replayed over the
    cached Sofascore listings, one metric per regulation period (hockey
    period, basketball quarter) or points per set (volleyball);
  * a game is SIMULATED from the per-period expectations, and every simulated
    game is graded by the same shadow.actual_value / shadow.grade that
    SHADOW_SETTLE uses, so a line's probability has exactly the settlement
    semantics of the line (regulation vs overtime, a hockey shootout's
    deciding goal, basketball's ambiguous last quarter, a push);
  * hockey goals per period are Poisson; basketball quarter points are normal
    with a spread measured on the replayed history; a volleyball set is won
    with a probability read off the two sides' points-per-set expectations.

It prices nothing by itself and gates nothing: SPORT_CONFIDENCE reads it only
through a calibration fitted without prices (fit_sport_confidence.py).
"""

from __future__ import annotations

import bisect
import dataclasses
import json
import math
import random
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from bet.sofa import epochs
from bet.sofa.comparability import is_friendly_event
from bet.sofa.football_rating import (
    ALPHA_BY_METRIC,
    LINKED,
    MIN_LEAGUE_MATCHES,
    MIN_TEAM_MATCHES,
    UNLINKED,
    FootballResult,
    RatingBook,
)
from bet.sofa.listing_index import iter_indexed_events
from bet.sofa.resolve import sofascore_gender
from bet.sofa.season_table import SeasonTable, TableScales
from bet.sofa.season_table import adjust as table_adjust
from bet.sofa.shadow import (
    SPORTS,
    GameResult,
    ShadowLine,
    ShadowSport,
    actual_value,
    grade,
    is_player_line,
    spec_of,
)

# Simulated games per forecast. The Monte Carlo error of a probability is at
# most 0.5 / sqrt(N) = 0.008 at 4,000 - below every margin on the board.
N_SIMS = 4000
# The replayed window whose residuals set basketball's per-quarter spread.
SPREAD_WINDOW_S = 90 * 86400
# basketball: how many games each side played in this window sets the noise
# class of a game (SimParams.bb_fresh_mult)
FRESH_WINDOW_S = 120 * 86400
# A volleyball set: target points, and the deciding set's.
SET_TARGET = 25
DECIDER_TARGET = 15


def period_metric(i: int) -> str:
    return f"p{i}_for"


VOLLEYBALL_METRIC = "setpts_for"
# Hockey and basketball are rated on the regulation score of the whole game
# and split into periods by the measured period shares: a single quarter or
# period is mostly noise. Chosen on one-step-ahead squared error of the
# match score (tune 2026-03-01..07-15, test 07-15..09-29, backfilled
# history): basketball full-game 121.19 at alpha 0.06 against 126.45 for the
# sum of per-quarter ratings at their best alpha; hockey flat, 0.02.
REG_METRIC = {"hockey": "hk_reg_for", "basketball": "bb_reg_for"}
# Volleyball 0.04 -> 0.14 on 2026-10-03, on the 730-day backfill (pages +
# listed-event index; measure_score_history.py --union, mean threshold Brier
# over winner / sets total / set margin / points total, 1,160-1,358 games a
# window): chosen on the tune window 2025-10-01..2026-01-01 (0.17706 ->
# 0.16487; 0.14 and 0.20 tied, the smaller taken), then 2026-01-01..04-15
# 0.17831 -> 0.17462, 2026-09-01..10-03 0.18154 -> 0.16857 and
# 2024-11-15..2025-04-15 0.17494 -> 0.16548. 0.02 was worse everywhere
# (0.18870 on the tune window); hockey (0.01-0.05) and basketball
# (0.04-0.09) moved in opposite directions across windows and stay.
SCORE_ALPHA = {"hk_reg_for": 0.02, "bb_reg_for": 0.06, VOLLEYBALL_METRIC: 0.14}
ALPHA_BY_METRIC.update(SCORE_ALPHA)

# The season table's weight and the scales of its three differences, per
# sport (bet.sofa.season_table; item 5 of the refit 2026-11-05, frozen rule
# in docs/sofa/evidence/refit_replay_2026-11-05.md section 6). Empty: no
# sport reads a table; build_model(season_table=True) reads only these.
SEASON_TABLE_W: dict[str, float] = {}
SEASON_TABLE_SCALES: dict[str, TableScales] = {}

# epochs.BB_NBA_SHAPE_FROM_UTC (statistics-first run 2026-12-04,
# sports_models): an NBA game (uniqueTournament 132) splits its regulation
# centre by the NBA's own quarter shares - the NBA games before the cut with
# all four quarters, within BB_NBA_SHAPE_WINDOW_S of the newest of them,
# home and away apart, read only when BB_NBA_SHAPE_MIN_GAMES such games
# precede the cut - and simulates with BB_NBA_SHAPE_NOISE times the
# freshness factor (ScoreModel.game_noise). The spread (period_sd, the bb_*
# sds) stays the one fitted on the pooled shares; every other league is
# untouched. fitted_from: walk-forward 2025-11-01..2026-12-04 (rebuild every
# 30 days, 600 sims), arm `bb_nbak` of data/stat_2026-12-04/sports_models/
# wf_dist.py (--nba-shares --nba-noise 1.1); the noise factor chosen on dev
# < 2026-06-01 from {0.9 .. 1.3} (nba_k.txt); the window and the minimum are
# the replay's, never scanned. Not an installed fitted file.
# docs/sofa/evidence/statystyka_2026-12-04/sports_models.md section 2.
BB_NBA_SHAPE_COMPETITION = 132
BB_NBA_SHAPE_WINDOW_S = 365 * 86400
BB_NBA_SHAPE_MIN_GAMES = 200
BB_NBA_SHAPE_NOISE = 1.1


# Audit 2026-10-13 B7 (epochs.BB_PACE_FROM_UTC): basketball's regulation
# points as pace x efficiency, read off the box score (sofa_event_stats.
# statistics_json) - possessions per game (Oliver: FGA - ORB + TOV + 0.44 FTA,
# the two sides' estimates averaged, scaled to regulation) and points per
# possession, each rated in the same RatingBook as the points (league rate x
# attack x defence). A game with no box score updates only the points rating.
# Evidence: docs/sofa/evidence/basketball_pace_2026-10-13.md.
PACE_POSS = "bb_poss"
PACE_PPP = "bb_ppp"
PACE_METRICS = (PACE_POSS, PACE_PPP)
# a side's pace / efficiency rating is read only when it played a game with a
# box score in this window before the forecast (chosen, not fitted: the box
# score is backfilled by hand, so a rating can go stale while the points
# rating moves on)
PACE_FRESH_S = 60 * 86400
# possessions of a game outside this range: a box score that does not add up
PACE_POSS_RANGE = (40.0, 140.0)
# smoothing of the pace metrics, chosen on one-step squared error of the
# regulation total on the tune window 2025-01-01..2025-06-01 (grid poss
# 0.03 / 0.06 / 0.10 / 0.15 x ppp 0.03 / 0.06 / 0.10; evidence doc)
PACE_ALPHA = {PACE_POSS: 0.10, PACE_PPP: 0.03}
ALPHA_BY_METRIC.update(PACE_ALPHA)


# Audit 2026-10-13 B8 (epochs.HK_SHOTS_FROM_UTC): hockey's regulation goals as
# shots on goal x conversion, read off the box score (sofa_event_stats.
# statistics_json "Shots") - shots per side (attack = own shots, defence =
# shots allowed) and goals per shot (attack = finishing, defence = 1 - the
# save% of the side's goaltending as it played so far: the TEAM's goalie mix,
# since no pre-game starting goalie is known), each rated in the goals'
# RatingBook. A game with no shots updates only the goals rating.
# Evidence: docs/sofa/evidence/hockey_goalie_empty_net_2026-10-13.md.
HK_SHOTS = "hk_shots"
HK_CONV = "hk_conv"
SHOT_METRICS = (HK_SHOTS, HK_CONV)
# a side's shot ratings are read only when it played a game with shots in this
# window before the forecast (chosen, not fitted - as PACE_FRESH_S)
SHOTS_FRESH_S = 60 * 86400
# shots on goal of a side outside this range: a box score that does not add up
SHOTS_RANGE = (5.0, 80.0)
# one five-minute overtime assumed when a game went past regulation
HK_OT_MINUTES = 5.0
# smoothing of the shot metrics, chosen on one-step squared error of a side's
# regulation goals on the tune window 2024-10-01..2025-06-01 (grid shots
# 0.02 / 0.05 / 0.10 x conv 0.01 / 0.02 / 0.05; evidence doc)
SHOTS_ALPHA = {HK_SHOTS: 0.05, HK_CONV: 0.01}
ALPHA_BY_METRIC.update(SHOTS_ALPHA)


# Audit 2026-10-13 B9 / C10 (epochs.VB_SET_LENGTH_FROM_UTC): the rally
# simulation decides who wins a volleyball set, but its length came out of the
# same i.i.d. rally share - matches 4-6 points too short and too few sets on
# extra points even with the realised share (audit, in sample). From the switch
# the set's loser points are drawn from the history's own distribution
# (SetLengthTable): gender x regular / deciding set x did the favourite win
# the set x the rating's point-share gap, fitted one step ahead on the
# SET_LENGTH_WINDOW_S before the model's cut. Who wins each set - the match
# winner, the sets, the exact score - stays the rally simulation's, bit for
# bit (the draws come from their own generator).
# Evidence: docs/sofa/evidence/volleyball_set_length_2026-10-13.md.
SET_LENGTH_WINDOW_S = 365 * 86400
# quantile bins of the share gap |s - 0.5| in the window (edges from the
# predictor alone, never the outcome)
SET_LENGTH_BINS = 5
# a cell with fewer sets falls back: without the gap bin, then gender x kind
SET_LENGTH_MIN_SETS = 200
SET_LENGTH_UNFITTED = ("SET_LENGTH_WINDOW_S", "SET_LENGTH_BINS",
                       "SET_LENGTH_MIN_SETS")
# (women, deciding set, favourite won the set or None = pooled, gap bin or -1)
SetCell = tuple[bool, bool, bool | None, int]


@dataclass(frozen=True)
class SetLengthTable:
    """The loser's points of a volleyball set by cell (audit B9)."""

    edges: tuple[float, ...]
    # cell -> (loser points, cumulative probability)
    cells: dict[SetCell, tuple[tuple[int, ...], tuple[float, ...]]]

    def gap_bin(self, gap: float) -> int:
        return bisect.bisect_right(self.edges, gap)

    def cell(self, women: bool, decider: bool, fav_won: bool, gap: float
             ) -> tuple[tuple[int, ...], tuple[float, ...]] | None:
        keys: tuple[SetCell, ...] = (
            (women, decider, fav_won, self.gap_bin(gap)),
            (women, decider, fav_won, -1), (women, decider, None, -1))
        for key in keys:
            if key in self.cells:
                return self.cells[key]
        return None

    def draw(self, rng: random.Random, women: bool, decider: bool,
             fav_won: bool, gap: float) -> int | None:
        """A loser's points, or None when no cell holds enough sets."""
        found = self.cell(women, decider, fav_won, gap)
        if found is None:
            return None
        values, cum = found
        i = bisect.bisect_right(cum, rng.random())
        return values[min(i, len(values) - 1)]


def set_format_ok(home: Sequence[int], away: Sequence[int]) -> bool:
    """A best-of-five played to 25 (the fifth set to 15), every set closed
    at the target or by two points past it."""
    if not 3 <= len(home) == len(away) <= 5:
        return False
    won = [0, 0]
    for i, (a, b) in enumerate(zip(home, away, strict=True)):
        target = DECIDER_TARGET if i == 4 else SET_TARGET
        w, lo = max(a, b), min(a, b)
        if not ((w == target and lo <= target - 2) or (w > target and w - lo == 2)):
            return False
        won[0 if a > b else 1] += 1
    return max(won) == 3


def fit_set_length(
    samples: Iterable[tuple[bool, float, Sequence[int], Sequence[int]]],
    bins: int = SET_LENGTH_BINS, min_sets: int = SET_LENGTH_MIN_SETS,
) -> SetLengthTable | None:
    """The table from (women, home's expected point share, home's set points,
    away's set points) per game; games of another format are left out."""
    games = [(w, s, h, a) for w, s, h, a in samples if set_format_ok(h, a)]
    if not games:
        return None
    gaps = sorted(abs(s - 0.5) for _, s, _, _ in games)
    edges = tuple(gaps[int(len(gaps) * k / bins)] for k in range(1, bins))
    counts: dict[SetCell, dict[int, int]] = {}
    for women, share, home, away in games:
        gap = abs(share - 0.5)
        fav_home = share >= 0.5
        b = bisect.bisect_right(edges, gap)
        for i, (x, y) in enumerate(zip(home, away, strict=True)):
            fav_won = (x > y) == fav_home
            loser = min(x, y)
            keys: tuple[SetCell, ...] = (
                (women, i == 4, fav_won, b), (women, i == 4, fav_won, -1),
                (women, i == 4, None, -1))
            for key in keys:
                cell = counts.setdefault(key, {})
                cell[loser] = cell.get(loser, 0) + 1
    cells: dict[SetCell, tuple[tuple[int, ...], tuple[float, ...]]] = {}
    for key, cell in counts.items():
        n = sum(cell.values())
        if n < min_sets:
            continue
        values = tuple(sorted(cell))
        run, cum = 0, []
        for v in values:
            run += cell[v]
            cum.append(run / n)
        cells[key] = (values, tuple(cum))
    return SetLengthTable(edges, cells) if cells else None


def _box_items(statistics: Any) -> dict[str, dict[str, Any]]:
    """The whole-game ("ALL") statistics items of a Sofascore box score by key."""
    if isinstance(statistics, str):
        try:
            statistics = json.loads(statistics)
        except ValueError:
            return {}
    if not isinstance(statistics, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for block in statistics.get("statistics") or []:
        if not isinstance(block, dict) or block.get("period") != "ALL":
            continue
        for group in block.get("groups") or []:
            for item in (group or {}).get("statisticsItems") or []:
                if isinstance(item, dict) and isinstance(item.get("key"), str):
                    out[item["key"]] = item
    return out


def box_values(statistics: Any, home_full: float, away_full: float,
               overtime: bool, quarter_minutes: float = 10.0,
               ) -> dict[str, tuple[float, float]] | None:
    """(PACE_POSS, PACE_PPP) of one basketball game, or None.

    Possessions of a side = FGA - ORB + TOV + 0.44 FTA (Oliver 2004); the
    game's possessions are the mean of the two, scaled to regulation by
    4Q / (4Q + 5) after an overtime (one overtime assumed). Points per
    possession = the full-game points over the full-game possessions."""
    items = _box_items(statistics)

    def num(key: str, field: str) -> tuple[float, float] | None:
        it = items.get(key)
        if it is None:
            return None
        h, a = it.get(f"home{field}"), it.get(f"away{field}")
        if (not isinstance(h, (int, float)) or not isinstance(a, (int, float))
                or isinstance(h, bool) or isinstance(a, bool)):
            return None
        return float(h), float(a)

    fga, fta = num("fieldGoalsScored", "Total"), num("freeThrowsScored", "Total")
    orb, tov = num("offensiveRebounds", "Value"), num("turnovers", "Value")
    if fga is None or fta is None or orb is None or tov is None:
        return None
    sides = [fga[i] - orb[i] + tov[i] + 0.44 * fta[i] for i in (0, 1)]
    poss = (sides[0] + sides[1]) / 2
    lo, hi = PACE_POSS_RANGE
    if not lo <= poss <= hi:
        return None
    reg = poss * (4 * quarter_minutes / (4 * quarter_minutes + 5)) if overtime else poss
    return {PACE_POSS: (reg, reg),
            PACE_PPP: (home_full / poss, away_full / poss)}


def load_box_scores(db_path: str | Path, event_ids: Iterable[int]
                    ) -> dict[int, str]:
    """event id -> its cached statistics_json (raw text), for the ids that
    have one. Read-only."""
    ids = sorted(set(event_ids))
    out: dict[int, str] = {}
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.execute("PRAGMA busy_timeout = 60000")
    try:
        for i in range(0, len(ids), 900):
            chunk = ids[i:i + 900]
            marks = ",".join("?" * len(chunk))
            for eid, raw in con.execute(
                    "SELECT sofascore_event_id, statistics_json FROM "
                    f"sofa_event_stats WHERE sofascore_event_id IN ({marks})",
                    chunk):
                if raw:
                    out[int(eid)] = str(raw)
    finally:
        con.close()
    return out


def attach_box(r: FootballResult, statistics: Any, home_full: float,
               away_full: float, overtime: bool) -> FootballResult:
    """`r` with the pace metrics of its box score (unchanged without one)."""
    if statistics is None:
        return r
    vals = box_values(statistics, home_full, away_full, overtime,
                      quarter_minutes_for(r.competition_id))
    if vals is None:
        return r
    return dataclasses.replace(r, values={**r.values, **vals})


def hockey_shot_values(statistics: Any, home_reg: float, away_reg: float,
                       overtime: bool) -> dict[str, tuple[float, float]] | None:
    """(HK_SHOTS, HK_CONV) of one hockey game, or None (audit B8).

    Shots = the whole-game "Shots" (shots on goal), scaled to regulation by
    60 / (60 + HK_OT_MINUTES) after an overtime; conversion = regulation
    goals over those shots. A side outside SHOTS_RANGE: None."""
    it = _box_items(statistics).get("Shots")
    if it is None:
        return None
    h, a = it.get("homeValue"), it.get("awayValue")
    if (not isinstance(h, (int, float)) or not isinstance(a, (int, float))
            or isinstance(h, bool) or isinstance(a, bool)):
        return None
    lo, hi = SHOTS_RANGE
    if not (lo <= h <= hi and lo <= a <= hi):
        return None
    f = 60.0 / (60.0 + HK_OT_MINUTES) if overtime else 1.0
    sh, sa = float(h) * f, float(a) * f
    return {HK_SHOTS: (sh, sa), HK_CONV: (home_reg / sh, away_reg / sa)}


def attach_hockey_shots(r: FootballResult, statistics: Any, overtime: bool
                        ) -> FootballResult:
    """`r` with the shot metrics of its box score (unchanged without one)."""
    reg = r.values.get(REG_METRIC["hockey"])
    if statistics is None or reg is None:
        return r
    vals = hockey_shot_values(statistics, reg[0], reg[1], overtime)
    if vals is None:
        return r
    return dataclasses.replace(r, values={**r.values, **vals})


def _is_friendly(event: dict[str, Any]) -> bool:
    """comparability.is_friendly_event: one rule for every history reader
    (2026-10-04; the name test "friendly" missed NHL / AHL / WNBA / NBA
    preseason and every pre-season tournament)."""
    return is_friendly_event(event)


# Audit 2026-10-23 B11 / P11 (epochs.BB_HALVES_LEAGUES_FROM_UTC): basketball
# competitions played in two halves (NCAA men: 2 x 20 min). parse_event wants
# exactly the four quarters, so every game of theirs fell out of the history
# (2,842 games in 365 days). The ids are the Sofascore unique tournaments
# whose "Ended" games in the cache carry two periods (counted 2026-10-23 on
# sofa_listed_event: 33651 NCAA Men's Division I 5,940 of 5,943; 648 NCAA Men
# 664 of 667, labelled "1st half"; 33653 Division III 531; 13434 March Madness
# 139; 33654 Interdivisional 66; 33652 Division II 51; 18640 NIT 49) - no
# other competition has 30 such games. A game whose `periods.period1` label
# says "half" is played in halves too, whatever its competition.
BB_HALVES_COMPETITIONS: frozenset[int] = frozenset(
    {33651, 648, 33653, 13434, 33654, 33652, 18640})


def basketball_halves(event: Mapping[str, Any]) -> bool:
    """A basketball game of a competition played in two halves
    (BB_HALVES_COMPETITIONS, or Sofascore's own "1st half" label)."""
    tournament = event.get("tournament")
    unique = (tournament.get("uniqueTournament")
              if isinstance(tournament, dict) else None)
    if isinstance(unique, dict) and unique.get("id") in BB_HALVES_COMPETITIONS:
        return True
    periods = event.get("periods")
    label = periods.get("period1") if isinstance(periods, dict) else None
    return isinstance(label, str) and "half" in label.lower()


def parse_event(event: dict[str, Any], sport: ShadowSport, *,
                halves: bool = False, golden_set: bool = False
                ) -> FootballResult | None:
    """One finished game as rating input, or None.

    Hockey / basketball: exactly the regulation periods, each a count >= 0.
    Volleyball: every set a clear win; the value is points per set played.
    Friendlies are left out, as in football.

    `halves` (epochs.bb_halves_leagues, audit P11): a basketball game of a
    competition played in halves (basketball_halves) with exactly two periods
    is read on its regulation total alone - no quarter metric, so the period
    shares and the quarter spread stay the quarter leagues'. `golden_set`
    (epochs.vb_golden_set, audit P13): a volleyball match followed by a
    golden set (shadow.GOLDEN_SET_DESCRIPTIONS) is read on its own sets - the
    golden set is under `overtime`, never in a period - once the match is a
    completed best-of-five. Both off: the rule before the audit.
    """
    try:
        if event["tournament"]["category"]["sport"]["slug"] != sport.sofascore_slug:
            return None
        status = event.get("status") or {}
        if status.get("type") != "finished":
            return None
        description = status.get("description")
        golden = (golden_set and sport.regulation_periods is None
                  and description in sport.golden_set_descriptions)
        if description not in sport.finished_descriptions and not golden:
            return None
        unique = event["tournament"].get("uniqueTournament") or {}
        competition = int(unique.get("id", event["tournament"]["id"]))
        home, away = int(event["homeTeam"]["id"]), int(event["awayTeam"]["id"])
        ts = event["startTimestamp"]
    except (KeyError, TypeError, ValueError):
        return None
    if not isinstance(ts, int) or _is_friendly(event):
        return None
    season_raw = (event.get("season") or {}).get("id")
    season = season_raw if isinstance(season_raw, int) else None
    hs, as_ = event.get("homeScore") or {}, event.get("awayScore") or {}
    hc, ac = hs.get("current"), as_.get("current")
    final = ((float(hc), float(ac))
             if isinstance(hc, int) and isinstance(ac, int) else None)
    hp: list[int] = []
    ap: list[int] = []
    for n in range(1, 10):
        h, a = hs.get(f"period{n}"), as_.get(f"period{n}")
        if h is None and a is None:
            break
        if not isinstance(h, int) or not isinstance(a, int) or h < 0 or a < 0:
            return None
        hp.append(h)
        ap.append(a)
    values: dict[str, tuple[float, float]] = {}
    if sport.regulation_periods is not None:
        if (halves and sport.key == "basketball" and len(hp) == 2
                and basketball_halves(event)):
            values[REG_METRIC[sport.key]] = (float(sum(hp)), float(sum(ap)))
            return FootballResult(
                event_id=int(event["id"]), ts=ts, competition_id=competition,
                home_id=home, away_id=away, values=values,
                women=sofascore_gender(event) == "W",
                season_id=season, final=final,
            )
        if len(hp) != sport.regulation_periods:
            return None
        for i, (h, a) in enumerate(zip(hp, ap, strict=True), 1):
            values[period_metric(i)] = (float(h), float(a))
        values[REG_METRIC[sport.key]] = (float(sum(hp)), float(sum(ap)))
    else:
        if len(hp) < 3 or any(h == a for h, a in zip(hp, ap, strict=True)):
            return None
        if golden:
            # A completed best-of-five whose sets are `current` (the golden
            # set is no set of the match; shadow.build_result's own check).
            won = sum(1 for h, a in zip(hp, ap, strict=True) if h > a)
            if (max(won, len(hp) - won) != 3
                    or (hs.get("current"), as_.get("current"))
                    != (won, len(hp) - won)):
                return None
        n_sets = len(hp)
        values[VOLLEYBALL_METRIC] = (sum(hp) / n_sets, sum(ap) / n_sets)
    return FootballResult(
        event_id=int(event["id"]), ts=ts, competition_id=competition,
        home_id=home, away_id=away, values=values,
        women=sofascore_gender(event) == "W",
        season_id=season, final=final,
    )


def load_history(db_path: str | Path, sport: ShadowSport, *,
                 halves: bool = False, golden_set: bool = False
                 ) -> list[FootballResult]:
    """Every distinct finished game of the sport in the cached listings
    (`halves` / `golden_set`: parse_event's)."""
    events = load_events(db_path, sport)
    out = [r for e in events.values()
           if (r := parse_event(e, sport, halves=halves,
                                golden_set=golden_set)) is not None]
    return sorted(out, key=lambda r: (r.ts, r.event_id))


def load_events(db_path: str | Path, sport: ShadowSport) -> dict[int, dict[str, Any]]:
    """Every cached `last` payload of the sport by event id: the pages and the
    listed-event index (listing_index.py), the newest fetch winning."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.execute("PRAGMA busy_timeout = 60000")
    events: dict[int, dict[str, Any]] = {}
    # Which page fetch supplied each payload: an indexed copy fetched later
    # (listing_index.py) is the newer one.
    fetched: dict[int, str] = {}
    try:
        for events_json, fetched_at in con.execute(
            "SELECT events_json, fetched_at FROM sofa_entity_events "
            "WHERE kind = 'last' "
            "AND events_json LIKE ?", (f'%"slug": "{sport.sofascore_slug}"%',)
        ):
            for event in json.loads(events_json).get("events", []):
                if isinstance(event.get("id"), int):
                    events[event["id"]] = event
                    fetched[event["id"]] = str(fetched_at)
        for event in iter_indexed_events(
                con, fetched, sport=sport.sofascore_slug):
            events[event["id"]] = event
    finally:
        con.close()
    return events


def _metrics(sport: ShadowSport) -> tuple[str, ...]:
    """The metrics the rating is kept on."""
    if sport.regulation_periods is None:
        return (VOLLEYBALL_METRIC,)
    return (REG_METRIC[sport.key],)


def _rated_values(r: FootballResult, sport: ShadowSport) -> FootballResult:
    """The values the book learns from: the sport's metrics, and basketball's
    pace metrics when the game carries a box score (attach_box)."""
    keep = set(_metrics(sport))
    if sport.key == "basketball":
        keep.update(PACE_METRICS)
    elif sport.key == "hockey":
        keep.update(SHOT_METRICS)
    return FootballResult(r.event_id, r.ts, r.competition_id, r.home_id, r.away_id,
                          {m: v for m, v in r.values.items() if m in keep}, r.women)


@dataclass(frozen=True)
class SimParams:
    """The simulation's structure beyond the per-period means. Every default
    is the model as first built (2026-10-01); each field is switched on only
    by a measurement (scripts/sofa/measure_score_history.py)."""

    # rating separation: ratios raised to this power for LINKED pairs
    sep_power: float = 1.0
    # basketball: per-quarter points noise = shared game shock (both teams)
    # + team-game shock + independent quarter noise; sds in points/quarter.
    # None = the old independent quarters at ScoreModel.period_sd.
    bb_game_sd: float | None = None
    bb_team_sd: float = 0.0
    bb_quarter_sd: float = 0.0
    # points for a side that played the day before (basketball / hockey)
    b2b_delta: float = 0.0
    # hockey: common per-period Poisson shock (bivariate Poisson, X = A + C)
    hk_common: float = 0.0
    # hockey: an empty-net goal for the leader / a 6-on-5 goal for the
    # trailer, when regulation would end with a 1-2 goal lead
    # Measured 2026-10-01 (measure_score_history.py, mean threshold Brier,
    # tune 03-01..07-15 / test 07-15..09-29): base 0.20558 / 0.20373, with
    # these three 0.20514 / 0.20353 - small, but in both windows (lead 0.1,
    # best on tune, was worse on test and was not taken). The regulation
    # |margin| of 3 is commoner than 2 in the history (0.203 vs 0.188), the
    # empty-net signature a plain Poisson cannot make.
    hk_late_lead: float = 0.2
    hk_late_trail: float = 0.05
    # hockey (audit 2026-10-13 B8, epochs.HK_EMPTY_NET_FROM_UTC): the same two
    # probabilities when the lead is 2 goals; None = hk_late_lead /
    # hk_late_trail at both leads (the model as first built)
    hk_late_lead2: float | None = None
    hk_late_trail2: float | None = None
    # hockey (confidence review 2026-10-27 R3, epochs.HK_LATE_GOAL_IN_MEAN):
    # the late goal's expected mass taken out of the third period's mean
    # before the draw, so the simulated regulation mean stays the rating's
    # (late_goal_mass). None = the switch on the clock alone
    # (epochs.hk_late_goal_in_mean(), read by ScoreModel.simulate); True /
    # False = forced (late_goal_in_mean_params, a caller's day state).
    hk_late_in_mean: bool | None = None
    # hockey: overtime winner pulled toward a coin by this factor (1 = none);
    # 467 overtime games: 0.2500 at 1.0 and 0.0, 0.2485 at 0.5
    hk_ot_strength: float = 0.5
    # volleyball: per-set noise on the point share. Measured 2026-10-01 and
    # NOT switched on: set_sd 0.02 tune 0.18357 / test 0.18499 against base
    # 0.18313 / 0.18499; the serve model (sideout 0.62) improved the sets
    # total but lost the winner (tune 0.18390, test 0.18630).
    vb_set_sd: float = 0.0
    # volleyball: the league side-out rate (P(receiving side wins a rally));
    # 0 = rallies independent of the serve. With it, the serving side keeps
    # serving after a point won, so points come in runs (Ferrante & Fonseca
    # 2014), the strength shift solved so the long-run point share is the
    # rating's.
    vb_sideout: float = 0.0
    # basketball: fit bb_game_sd / bb_team_sd / bb_quarter_sd by moments on
    # the build window's quarter residuals when bb_game_sd is None.
    # Measured 2026-10-01 (scripts/sofa/measure_score_history.py, mean
    # threshold Brier): tune 03-01..07-15 0.18038 -> 0.17972, test
    # 07-15..09-29 0.18450 -> 0.18368; the shared game shock is pace
    # (cross-team covariance 1.57 > within-team 0.73 per quarter).
    bb_fit_moments: bool = True
    # basketball: every noise sd scaled by (the game's expected regulation
    # total / the build window's mean total) ** this. 0 = one spread for
    # every league, the model as first built: a 140-point women's league
    # and a 230-point NBA game then share one per-quarter spread.
    # Measured 2026-10-03 and NOT switched on: 0.5 / 1.0 against none,
    # windows 2025-10..2026-01, 2026-01..04-15, 2026-09: 0.18491 / 0.18506
    # vs 0.18474, 0.17825 / 0.17857 vs 0.17844, 0.19029 / 0.19009 vs 0.19012.
    bb_sd_level_power: float = 0.0
    # basketball: every noise sd times this when the side with fewer games in
    # the last FRESH_WINDOW_S played <= 2 / 3..9 of them (>= 10: 1.0). Rating
    # carried over a season break is stale. Measured 2026-10-07, walk-forward
    # (fitted before 2025-09-01, scored after; 35,534 games from 2024-09, a
    # margin / total ladder, p in 0.70..0.95, bootstrap by game): gap
    # realised - p  <=2 games -0.019 [-0.027,-0.011] -> -0.004 [-0.012,+0.004],
    # Brier 0.1666 -> 0.1589; 3..9 -0.001 -> +0.004; >=10 unchanged +0.012.
    # Hockey has no such gradient (-0.032 / -0.033 / -0.030). Applied only from
    # epochs.BB_FRESHNESS_FROM_UTC.
    bb_fresh_mult: tuple[float, float] = (1.085, 1.026)
    # basketball (audit 2026-10-13 C8, epochs.BB_OVERTIME_FROM_UTC): a
    # regulation result within 1..bb_tie_window points becomes a tie with
    # probability bb_tie_pull - the trailing side's late fouling and threes
    # (the "overtime spike", Ely, Cheap Talk 2009). 0 = off, no draw taken.
    bb_tie_pull: float = 0.0
    bb_tie_window: int = 3
    # basketball (audit 2026-10-13 A8, a candidate): the quarter residuals the
    # noise is fitted on taken one step ahead - each game against the book as
    # it stood before it - instead of against the book after the whole window
    # (what the code did, though its docstring said "one step ahead").
    bb_resid_one_step: bool = False
    # volleyball: the rating's point share moved away from 0.5 by this factor
    # before a set is played (1 = the share as rated). Points per set mixes
    # won and lost sets, so the share it gives is not the rally share.
    # Measured 2026-10-03: 1.2 helped at alpha 0.04 (the sluggish rating's
    # compressed shares) and nothing once alpha was 0.10 (1.0 vs 1.2:
    # 0.16653 / 0.17389 / 0.17036 vs 0.16620 / 0.17445 / 0.17169).
    vb_share_k: float = 1.0
    # volleyball: one shock on the point share per simulated MATCH (form,
    # line-up, the rating's own error), against vb_set_sd's per-set noise.
    # A fixed share makes too many long matches: the history's sets-total
    # curve read 0.43 claimed against 0.28 realised.
    # Measured 2026-10-03 at alpha 0.14 (same windows as SCORE_ALPHA, mean
    # threshold Brier): 0.02 / 0.03 / 0.045 against none - tune
    # 0.16413 / 0.16374 / 0.16567 vs 0.16487, then 0.17306 / 0.17201 /
    # 0.17341 vs 0.17462, 0.16688 / 0.16626 / 0.16639 vs 0.16857 and
    # 0.16459 / 0.16372 / 0.16557 vs 0.16548: 0.03 in all four windows.
    # vb_share_k 1.15 on top won the tune window and lost the other three.
    vb_match_sd: float = 0.03
    # hockey: each side's scoring rate for the game multiplied by a
    # Gamma(mean 1, variance hk_disp) draw - goals per game negative
    # binomial rather than Poisson. The history's top total threshold
    # realised 0.14-0.20 where the model claimed 0.08.
    # Measured 2026-10-03 and NOT switched on: 0.03 / 0.06 / 0.10 against
    # none, windows 2025-10..2026-01, 2026-01..04-15, 2026-09, 2024-11..
    # 2025-04: 0.06 was -0.00024 / -0.00068 / -0.00083 / +0.00095 - small
    # and not of one sign; 0.03 and 0.10 the same shape.
    hk_disp: float = 0.0


@dataclass
class ScoreModel:
    sport: ShadowSport
    book: RatingBook
    # basketball: the per-quarter residual spread; hockey/volleyball: unused
    period_sd: float
    # each regulation period's share of the regulation score, home and away
    shares: tuple[tuple[float, ...], tuple[float, ...]] = ((), ())
    params: SimParams = SimParams()
    # team -> start timestamp of its latest game in the history read
    last_played: dict[int, int] | None = None
    # basketball: mean regulation total (both sides) in the spread window;
    # the reference level of SimParams.bb_sd_level_power
    ref_total: float = 0.0
    # basketball: team -> start timestamps of its games in the last
    # FRESH_WINDOW_S before the cut (SimParams.bb_fresh_mult)
    recent: dict[int, list[int]] | None = None
    # epochs.LEAGUE_RATE_RULE_FROM_UTC: a competition below
    # MIN_LEAGUE_MATCHES has no expectation (NO_LEAGUE_RATE), never the
    # all-league mean (audit 2026-10-13 A2)
    strict_league_rate: bool = False
    # epochs.BB_PACE_FROM_UTC (audit 2026-10-13 B7): basketball's centre as
    # pace x efficiency where both sides' box-score ratings are read
    pace: bool = False
    # team -> start timestamp of its latest game with a box score
    box_last: dict[int, int] | None = None
    # epochs.BB_PACE_LEVEL_FROM_UTC (audit 2026-10-13 B7b): the box-score pace
    # scales the total only (level_factor), the margin kept
    pace_level: bool = False
    # epochs.HK_SHOTS_FROM_UTC (audit 2026-10-13 B8): hockey's centre from
    # shots x conversion where both sides' shot ratings are read; "replace"
    # (the shots centre) or "blend" (the geometric mean with the goals
    # centre); None = off
    shots: str | None = None
    # epochs.VB_SET_LENGTH_FROM_UTC (audit 2026-10-13 B9 / C10): volleyball's
    # set length from the history's table; None = the rally simulation's
    set_length: SetLengthTable | None = None
    # team -> a women's side (volleyball's set-length cell); from the history
    team_women: dict[int, bool] | None = None
    # the season table as of the forecast (bet.sofa.season_table; item 5 of
    # the refit 2026-11-05): None = off; a centre moves by exp(+-w d / 2)
    table: SeasonTable | None = None
    table_w: float = 0.0
    table_scales: TableScales | None = None
    # epochs.BB_NBA_SHAPE_FROM_UTC: competition -> its own period shares
    # (home, away), read by expected() instead of `shares`, and competition
    # -> a noise factor on top of the freshness factor (game_noise). Empty
    # (the default, the switch off): every competition as before.
    comp_shares: dict[int, tuple[tuple[float, ...], tuple[float, ...]]] = \
        field(default_factory=dict)
    comp_noise: dict[int, float] = field(default_factory=dict)

    def note_game(self, r: FootballResult) -> None:
        """Record a learnt game's box score for the pace / shots freshness rule
        and its sides' gender for the set-length table (and, with the
        season table, its final score)."""
        if self.table is not None and r.final is not None:
            self.table.note(r.competition_id, r.season_id, r.home_id,
                            r.away_id, r.final[0], r.final[1], r.ts)
        if self.box_last is not None and (PACE_POSS in r.values
                                          or HK_SHOTS in r.values):
            self.box_last[r.home_id] = r.ts
            self.box_last[r.away_id] = r.ts
        if self.team_women is not None:
            self.team_women[r.home_id] = r.women
            self.team_women[r.away_id] = r.women

    def women_of(self, home: int, away: int) -> bool:
        """Is this a women's game, by its sides' history (False unknown)?"""
        if not self.team_women:
            return False
        got = self.team_women.get(home)
        return bool(self.team_women.get(away, False) if got is None else got)

    def shots_expected(
        self, competition: int, home: int, away: int, at_ts: int | None = None,
    ) -> tuple[float, float] | None:
        """(home, away) regulation goals from shots x conversion (audit B8),
        or None when the model keeps the goals centre: off, not hockey, a
        side with < MIN_TEAM_MATCHES games with shots or none in the last
        SHOTS_FRESH_S, an UNLINKED pair, or a competition with no shot rate
        (never the all-league mean)."""
        if self.shots is None or self.sport.key != "hockey":
            return None
        ref = at_ts if at_ts is not None else self.book.last_ts
        last = self.box_last or {}
        for team in (home, away):
            if any(self.book.team_matches(team, m) < MIN_TEAM_MATCHES
                   for m in SHOT_METRICS):
                return None
            t = last.get(team)
            if t is None or ref - t > SHOTS_FRESH_S:
                return None
        exps: list[tuple[float, float]] = []
        for metric in SHOT_METRICS:
            status, lf = self.book.link(home, away, metric)
            if status == UNLINKED:
                return None
            exp = self.book.expected(competition, home, away, metric, lf,
                                     cross=status != LINKED, strict=True)
            if exp is None:
                return None
            exps.append(exp)
        (sh, sa), (ch, ca) = exps
        return max(sh * ch, 0.0), max(sa * ca, 0.0)

    def pace_expected(
        self, competition: int, home: int, away: int, at_ts: int | None = None,
    ) -> tuple[float, float] | None:
        """(home, away) regulation points from pace x efficiency, or None
        when the model falls back to the points rating: off, not basketball,
        a side with < MIN_TEAM_MATCHES box-score games or none in the last
        PACE_FRESH_S, an UNLINKED pair, or a competition with no box-score
        league rate (never the all-league mean)."""
        if not self.pace or self.sport.key != "basketball":
            return None
        ref = at_ts if at_ts is not None else self.book.last_ts
        last = self.box_last or {}
        for team in (home, away):
            if any(self.book.team_matches(team, m) < MIN_TEAM_MATCHES
                   for m in PACE_METRICS):
                return None
            t = last.get(team)
            if t is None or ref - t > PACE_FRESH_S:
                return None
        exps: list[tuple[float, float]] = []
        for metric in PACE_METRICS:
            status, lf = self.book.link(home, away, metric)
            if status == UNLINKED:
                return None
            exp = self.book.expected(competition, home, away, metric, lf,
                                     cross=status != LINKED, strict=True)
            if exp is None:
                return None
            exps.append(exp)
        (ph, pa), (eh, ea) = exps
        poss = (ph + pa) / 2
        return max(poss * eh, 0.0), max(poss * ea, 0.0)

    def level_factor(
        self, competition: int, home: int, away: int, at_ts: int | None = None,
    ) -> float | None:
        """epochs.BB_PACE_LEVEL_FROM_UTC (audit 2026-10-13 B7b): the game's
        expected possessions (the mean of the two sides' PACE_POSS
        expectations) over the competition's possession rate, or None (the
        total as the points rating has it): off, not basketball, a side with
        < MIN_TEAM_MATCHES box-score games or none in the last PACE_FRESH_S,
        an UNLINKED pair, or no possession rate of the competition (never the
        all-league mean)."""
        if not self.pace_level or self.sport.key != "basketball":
            return None
        ref = at_ts if at_ts is not None else self.book.last_ts
        last = self.box_last or {}
        for team in (home, away):
            if self.book.team_matches(team, PACE_POSS) < MIN_TEAM_MATCHES:
                return None
            t = last.get(team)
            if t is None or ref - t > PACE_FRESH_S:
                return None
        status, lf = self.book.link(home, away, PACE_POSS)
        if status == UNLINKED:
            return None
        exp = self.book.expected(competition, home, away, PACE_POSS, lf,
                                 cross=status != LINKED, strict=True)
        rates = self.book.league_rates(competition, PACE_POSS, strict=True)
        if exp is None or rates is None:
            return None
        league = (rates[0] + rates[1]) / 2
        if league <= 0:
            return None
        return ((exp[0] + exp[1]) / 2) / league

    def no_league_rate(self, competition: int) -> bool:
        """Is this competition's game left unpriced for want of a league rate?"""
        if not self.strict_league_rate:
            return False
        league = self.book.leagues.get((competition, _metrics(self.sport)[0]))
        return league is None or league.n < MIN_LEAGUE_MATCHES

    def noise_mult(self, home: int, away: int, at_ts: int | None) -> float:
        """The noise factor of a game by the games its thinner side played in
        the last FRESH_WINDOW_S; 1.0 outside basketball or without a start
        time. Pure: the caller asks epochs.bb_freshness_enabled(date) and
        passes the result to `simulate`."""
        if self.sport.key != "basketball" or self.recent is None or at_ts is None:
            return 1.0
        lo = at_ts - FRESH_WINDOW_S
        n = min(sum(1 for t in self.recent.get(team, ()) if lo <= t < at_ts)
                for team in (home, away))
        le2, le9 = self.params.bb_fresh_mult
        return le2 if n <= 2 else (le9 if n <= 9 else 1.0)

    def game_noise(self, competition: int | None, home: int, away: int,
                   at_ts: int | None, freshness: bool) -> float:
        """The noise factor `simulate` takes for one game: noise_mult when
        `freshness` (epochs.bb_freshness_enabled), else 1.0, times the
        competition's own factor (comp_noise, epochs.BB_NBA_SHAPE_FROM_UTC;
        none: the factor unchanged)."""
        base = self.noise_mult(home, away, at_ts) if freshness else 1.0
        own = (None if competition is None
               else self.comp_noise.get(competition))
        return base if own is None else base * own

    def expected(
        self, competition: int, home: int, away: int, at_ts: int | None = None,
    ) -> tuple[list[float], list[float]] | None:
        """Per-period (or per-set points) expectations, home and away."""
        metric = _metrics(self.sport)[0]
        if (self.book.team_matches(home, metric) < MIN_TEAM_MATCHES
                or self.book.team_matches(away, metric) < MIN_TEAM_MATCHES):
            return None
        status, lf = self.book.link(home, away, metric)
        exp = self.book.expected(
            competition, home, away, metric, lf, cross=status != LINKED,
            strict=self.strict_league_rate)
        if exp is None:
            return None
        eh, ea = max(exp[0], 0.0), max(exp[1], 0.0)
        paced = self.pace_expected(competition, home, away, at_ts)
        if paced is not None:
            eh, ea = paced
        shot = self.shots_expected(competition, home, away, at_ts)
        if shot is not None:
            if self.shots == "blend":
                eh, ea = math.sqrt(eh * shot[0]), math.sqrt(ea * shot[1])
            else:
                eh, ea = shot
        k = self.params.sep_power
        if k != 1.0 and status == LINKED and paced is None and shot is None:
            rates = self.book.league_rates(competition, metric)
            if rates is not None and rates[0] > 0 and rates[1] > 0:
                eh = rates[0] * (eh / rates[0]) ** k
                ea = rates[1] * (ea / rates[1]) ** k
        if at_ts is not None and self.params.b2b_delta and self.last_played:
            for team, is_home in ((home, True), (away, False)):
                last = self.last_played.get(team)
                if last is not None and 0 < at_ts - last <= 36 * 3600:
                    if is_home:
                        eh = max(eh + self.params.b2b_delta, 0.0)
                    else:
                        ea = max(ea + self.params.b2b_delta, 0.0)
        f = (self.level_factor(competition, home, away, at_ts)
             if paced is None else None)
        if f is not None:
            # the total scaled, the margin the points rating's (audit B7b)
            total, margin = f * (eh + ea), eh - ea
            eh, ea = max((total + margin) / 2, 0.0), max((total - margin) / 2, 0.0)
        if (self.table is not None and self.table_w
                and self.table_scales is not None):
            eh, ea = table_adjust(eh, ea, self.table.d(
                competition, home, away, self.table_scales), self.table_w)
        if self.sport.regulation_periods is None:
            return [eh], [ea]
        sh, sa = self.comp_shares.get(competition, self.shares)
        return [eh * x for x in sh], [ea * x for x in sa]

    def simulate(
        self, mu1: Sequence[float], mu2: Sequence[float], seed: int = 0,
        n: int = N_SIMS, noise_mult: float = 1.0,
        quarter_minutes: float | None = None, women: bool = False,
    ) -> list[GameResult]:
        """Games in team1 / team2 orientation (mu1 is team1's). `women`:
        volleyball's set-length cell (read only with `set_length`)."""
        rng = random.Random(seed)
        prm = self.params
        if self.sport.key == "hockey":
            if prm.hk_late_in_mean is None:
                prm = dataclasses.replace(
                    prm, hk_late_in_mean=epochs.hk_late_goal_in_mean())
            return [_hockey(rng, mu1, mu2, prm) for _ in range(n)]
        if self.sport.key == "basketball":
            sd = self.period_sd * noise_mult
            if noise_mult != 1.0 and prm.bb_game_sd is not None:
                prm = dataclasses.replace(
                    prm, bb_game_sd=prm.bb_game_sd * noise_mult,
                    bb_team_sd=prm.bb_team_sd * noise_mult,
                    bb_quarter_sd=prm.bb_quarter_sd * noise_mult)
            level = sum(mu1) + sum(mu2)
            if prm.bb_sd_level_power and self.ref_total > 0 and level > 0:
                f = (level / self.ref_total) ** prm.bb_sd_level_power
                sd *= f
                if prm.bb_game_sd is not None:
                    prm = dataclasses.replace(
                        prm, bb_game_sd=prm.bb_game_sd * f,
                        bb_team_sd=prm.bb_team_sd * f,
                        bb_quarter_sd=prm.bb_quarter_sd * f)
            return [_basketball(rng, mu1, mu2, sd, prm, quarter_minutes)
                    for _ in range(n)]
        p1, p2 = mu1[0], mu2[0]
        if prm.vb_share_k != 1.0 and p1 + p2 > 0:
            share = 0.5 + prm.vb_share_k * (p1 / (p1 + p2) - 0.5)
            share = min(max(share, 0.05), 0.95)
            p1, p2 = share, 1.0 - share
        if self.set_length is None:
            return [_volleyball(rng, p1, p2, prm.vb_set_sd, prm.vb_sideout,
                                prm.vb_match_sd)
                    for _ in range(n)]
        # B9: the loser's points from their own generator - the rally stream,
        # and so every set's winner, stays the one above
        len_rng = random.Random(f"{seed}/set_length")
        return [_volleyball(rng, p1, p2, prm.vb_set_sd, prm.vb_sideout,
                            prm.vb_match_sd, self.set_length, women, len_rng)
                for _ in range(n)]


def _poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


# Confidence review 2026-10-27 R3 (epochs.HK_LATE_GOAL_IN_MEAN_FROM_UTC): the
# rating's regulation scores and period shares are fitted on finished games,
# so the third period's mean already holds the empty-net / 6-on-5 goals;
# _hockey added its late goal on top (P3 mean 2.189 against 2.05 expected on
# a seeded 200k run; March 2026 replay, 793 games: P3 2.230 simulated against
# 2.154 realised). With the switch the late goal keeps its probabilities and
# its shape (more 2- and 3-goal margins), and each side's expected late goal
# - P(the regulation lead it would be drawn on) x its probability - leaves
# that side's third period before the draw. The lead's distribution depends
# on the reduced means, so the mass is the fixed point of a few iterations.
LATE_MASS_ITERATIONS = 6
# Skellam terms summed (goals of the trailing side); a game's mean is < 10
_SKELLAM_TERMS = 40

# (leader at 1, trailer at 1, leader at 2, trailer at 2)
LateProbs = tuple[float, float, float, float]


def _late_probs(prm: SimParams) -> LateProbs:
    e, t = prm.hk_late_lead, prm.hk_late_trail
    e2 = e if prm.hk_late_lead2 is None else prm.hk_late_lead2
    t2 = t if prm.hk_late_trail2 is None else prm.hk_late_trail2
    return e, t, e2, t2


def _skellam(lam1: float, lam2: float, k: int) -> float:
    """P(X1 - X2 = k), X1 ~ Poisson(lam1), X2 ~ Poisson(lam2)."""
    if k < 0:
        return _skellam(lam2, lam1, -k)
    if lam1 <= 0:
        return 1.0 if k == 0 and lam2 <= 0 else (
            math.exp(-lam2) if k == 0 else 0.0)
    if lam2 <= 0:
        return math.exp(-lam1 + k * math.log(lam1) - math.lgamma(k + 1))
    total = 0.0
    for n in range(_SKELLAM_TERMS):
        total += math.exp(-lam1 - lam2 + (n + k) * math.log(lam1)
                          - math.lgamma(n + k + 1) + n * math.log(lam2)
                          - math.lgamma(n + 1))
    return total


@lru_cache(maxsize=4096)
def late_goal_mass(mu1: tuple[float, ...], mu2: tuple[float, ...],
                   common: float, probs: LateProbs) -> tuple[float, float]:
    """Each side's expected late goal (R3) when it is drawn on the margin of
    periods whose last one is reduced by that same mass - the fixed point,
    so the simulated regulation mean equals sum(mu). The common shock cancels
    in the margin."""
    e1, t1, e2, t2 = probs
    l1 = l2 = 0.0
    for _ in range(LATE_MASS_ITERATIONS):
        a = sum(max(m - common, 0.0) for m in mu1[:-1]) + max(
            max(mu1[-1] - l1, 0.0) - common, 0.0)
        b = sum(max(m - common, 0.0) for m in mu2[:-1]) + max(
            max(mu2[-1] - l2, 0.0) - common, 0.0)
        p = {k: _skellam(a, b, k) for k in (-2, -1, 1, 2)}
        l1 = p[1] * e1 + p[2] * e2 + p[-1] * t1 + p[-2] * t2
        l2 = p[-1] * e1 + p[-2] * e2 + p[1] * t1 + p[2] * t2
    return l1, l2


def late_goal_in_mean_params(params: SimParams | None, sport_key: str,
                             on: bool) -> SimParams | None:
    """The hockey params with R3 forced to the caller's day state
    (epochs.hk_late_goal_in_mean(date, build_at)); `params` unchanged
    elsewhere. Without it ScoreModel.simulate reads the clock alone."""
    if sport_key != "hockey":
        return params
    return dataclasses.replace(params or SimParams(), hk_late_in_mean=on)


# the marker a hockey row priced under R3 carries (the switch's datetime)
HK_LATE_GOAL_IN_MEAN_RULE = "hk_late_goal_in_mean_rule"


def late_goal_in_mean_marker(params: SimParams) -> dict[str, str]:
    """{HK_LATE_GOAL_IN_MEAN_RULE: the switch} for a row whose model priced
    hockey under R3 (params as simulate resolves them), {} otherwise."""
    on = (params.hk_late_in_mean if params.hk_late_in_mean is not None
          else epochs.hk_late_goal_in_mean())
    sw = epochs.HK_LATE_GOAL_IN_MEAN_FROM_UTC
    if not on or sw is None:
        return {}
    return {HK_LATE_GOAL_IN_MEAN_RULE: sw.strftime("%Y-%m-%dT%H:%M:%SZ")}


def _hockey(
    rng: random.Random, mu1: Sequence[float], mu2: Sequence[float],
    prm: SimParams = SimParams(),
) -> GameResult:
    c = prm.hk_common
    if prm.hk_disp > 0:
        shape = 1.0 / prm.hk_disp
        f1 = rng.gammavariate(shape, prm.hk_disp)
        f2 = rng.gammavariate(shape, prm.hk_disp)
        mu1 = [m * f1 for m in mu1]
        mu2 = [m * f2 for m in mu2]
    d1, d2 = mu1, mu2
    if prm.hk_late_in_mean:
        # R3: the late goal is part of the rating's regulation mean, so its
        # expected mass leaves the third period before the draw
        l1, l2 = late_goal_mass(tuple(mu1), tuple(mu2), c, _late_probs(prm))
        d1 = [*mu1[:-1], max(mu1[-1] - l1, 0.0)]
        d2 = [*mu2[:-1], max(mu2[-1] - l2, 0.0)]
    p1l: list[int] = []
    p2l: list[int] = []
    for m1, m2 in zip(d1, d2, strict=True):
        shared = _poisson(rng, c) if c > 0 else 0
        p1l.append(_poisson(rng, max(m1 - c, 0.0)) + shared)
        p2l.append(_poisson(rng, max(m2 - c, 0.0)) + shared)
    lead = sum(p1l) - sum(p2l)
    e, t = prm.hk_late_lead, prm.hk_late_trail
    if abs(lead) == 2:
        if prm.hk_late_lead2 is not None:
            e = prm.hk_late_lead2
        if prm.hk_late_trail2 is not None:
            t = prm.hk_late_trail2
    if 1 <= abs(lead) <= 2 and (e or t):
        u = rng.random()
        leader_is_1 = lead > 0
        if u < e:
            (p1l if leader_is_1 else p2l)[-1] += 1
        elif u < e + t:
            (p2l if leader_is_1 else p1l)[-1] += 1
    p1, p2 = tuple(p1l), tuple(p2l)
    r1, r2 = sum(p1), sum(p2)
    if r1 != r2:
        return GameResult(p1, p2, r1, r2, "T1" if r1 > r2 else "T2", False)
    # Overtime / shootout: decided in proportion to the sides' scoring
    # rates, pulled toward a coin by hk_ot_strength; the winner's full score
    # counts the deciding goal (shadow.GameResult.t1_full).
    s1, s2 = sum(mu1), sum(mu2)
    p_ot = s1 / (s1 + s2) if s1 + s2 > 0 else 0.5
    p_ot = 0.5 + prm.hk_ot_strength * (p_ot - 0.5)
    t1_wins = rng.random() < p_ot
    return GameResult(p1, p2, r1 + t1_wins, r2 + (not t1_wins),
                      "T1" if t1_wins else "T2", True)


# Audit 2026-10-13 A3: competitions played in 12-minute quarters, whose
# five-minute overtime is 5/12 of a quarter (Sofascore's defaultPeriodLength
# is 12 for NBA Preseason and the PBA cups in the cache; NBA by its rules).
# Every other competition plays 10-minute quarters (FIBA).
TWELVE_MINUTE_QUARTERS: frozenset[int] = frozenset({132, 2329, 1656, 1712, 1956})


def quarter_minutes_for(competition_id: int | None) -> float:
    """The competition's quarter length in minutes (A3)."""
    return 12.0 if competition_id in TWELVE_MINUTE_QUARTERS else 10.0


# Audit 2026-10-13 C8: SimParams.bb_tie_pull under epochs.BB_OVERTIME_FROM_UTC,
# fitted by moments on the walk-forward 2025-10-01..2026-02-01 (1,951 games:
# history's regulation draw share 0.0267 against the simulation's 0.0226,
# over the simulation's mass within 3 points 0.135). Measured with A3 on
# 2026-02-01..06-01 (3,081 games): regulation 1X2 log-loss -0.0035
# [-0.0072, -0.0001], total incl. overtime Brier unchanged
# (docs/sofa/evidence/basketball_overtime_2026-10-13.md).
BB_TIE_PULL = 0.0299


def overtime_params(params: SimParams | None, sport_key: str, on: bool
                    ) -> SimParams | None:
    """The basketball params under epochs.BB_OVERTIME (the tie pull); `params`
    unchanged elsewhere or when off."""
    if not on or sport_key != "basketball":
        return params
    return dataclasses.replace(params or SimParams(), bb_tie_pull=BB_TIE_PULL)


# Audit 2026-10-13 B8 (epochs.HK_EMPTY_NET_FROM_UTC): hockey's late-game
# probabilities by the lead - (leader's empty-net goal at a 1-goal lead, at a
# 2-goal lead, trailer's goal at either) - fitted by moments on the history's
# final regulation margins (no goal times in the cache) on the tune window
# 2024-10-01..2025-06-01 (scripts/sofa/measure_hockey_goalie_empty_net.py
# --mode fit-empty-net; evidence doc).
HK_EMPTY_NET = (0.2189, 0.2514, 0.1429)


def empty_net_params(params: SimParams | None, sport_key: str, on: bool
                     ) -> SimParams | None:
    """The hockey params under epochs.HK_EMPTY_NET (HK_EMPTY_NET); `params`
    unchanged elsewhere or when off."""
    if not on or sport_key != "hockey":
        return params
    e1, e2, t = HK_EMPTY_NET
    return dataclasses.replace(params or SimParams(), hk_late_lead=e1,
                               hk_late_lead2=e2, hk_late_trail=t,
                               hk_late_trail2=t)


def overtime_minutes(competition_id: int | None, sport_key: str, on: bool
                     ) -> float | None:
    """quarter_minutes for ScoreModel.simulate: the competition's quarter
    under epochs.BB_OVERTIME, None (the rule before A3) otherwise."""
    if not on or sport_key != "basketball":
        return None
    return quarter_minutes_for(competition_id)


def _basketball(
    rng: random.Random, mu1: Sequence[float], mu2: Sequence[float], sd: float,
    prm: SimParams = SimParams(), quarter_minutes: float | None = None,
) -> GameResult:
    """`quarter_minutes` None: the rule before audit A3 (every overtime 5/10
    of a quarter - `mu1` always has four quarters)."""
    if prm.bb_game_sd is None:
        p1 = tuple(max(0, round(rng.gauss(m, sd))) for m in mu1)
        p2 = tuple(max(0, round(rng.gauss(m, sd))) for m in mu2)
        q_sd = sd
    else:
        g = rng.gauss(0.0, prm.bb_game_sd)
        u1 = rng.gauss(0.0, prm.bb_team_sd)
        u2 = rng.gauss(0.0, prm.bb_team_sd)
        q_sd = prm.bb_quarter_sd
        p1 = tuple(max(0, round(m + g + u1 + rng.gauss(0.0, q_sd))) for m in mu1)
        p2 = tuple(max(0, round(m + g + u2 + rng.gauss(0.0, q_sd))) for m in mu2)
    if prm.bb_tie_pull > 0 and 1 <= abs(sum(p1) - sum(p2)) <= prm.bb_tie_window \
            and rng.random() < prm.bb_tie_pull:
        gap = abs(sum(p1) - sum(p2))
        if sum(p1) < sum(p2):
            p1 = (*p1[:-1], p1[-1] + gap)
        else:
            p2 = (*p2[:-1], p2[-1] + gap)
    f1, f2 = sum(p1), sum(p2)
    overtime = False
    # A five-minute overtime is 5/40 or 5/48 of a game: scale one quarter.
    q_len = (10.0 if len(mu1) == 4 else 12.0) if quarter_minutes is None \
        else quarter_minutes
    ot_sd = max(q_sd, 1.0) * 0.6
    while f1 == f2:
        overtime = True
        f1 += max(0, round(rng.gauss(mu1[-1] * 5 / q_len, ot_sd)))
        f2 += max(0, round(rng.gauss(mu2[-1] * 5 / q_len, ot_sd)))
    return GameResult(p1, p2, f1, f2, "T1" if f1 > f2 else "T2", overtime)


def _logit(p: float) -> float:
    return math.log(p / (1.0 - p))


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def serve_probabilities(share: float, sideout: float) -> tuple[float, float]:
    """(P(team1 wins a rally | team1 serves), P(team1 wins | team2 serves))
    whose stationary point share is `share`, at the league side-out rate."""
    def stationary(d: float) -> float:
        pa = _sigmoid(_logit(1.0 - sideout) + d)
        pb = _sigmoid(_logit(sideout) + d)
        pi = pb / (1.0 - pa + pb)  # P(team1 is serving), stationary
        return pi * pa + (1.0 - pi) * pb
    lo, hi = -6.0, 6.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if stationary(mid) < share:
            lo = mid
        else:
            hi = mid
    d = (lo + hi) / 2
    return _sigmoid(_logit(1.0 - sideout) + d), _sigmoid(_logit(sideout) + d)


def _volleyball(
    rng: random.Random, pts1: float, pts2: float, set_sd: float = 0.0,
    sideout: float = 0.0, match_sd: float = 0.0,
    length: SetLengthTable | None = None, women: bool = False,
    len_rng: random.Random | None = None,
) -> GameResult:
    """Best of five. A set goes to team1 with the share of the two sides'
    points-per-set expectations, sharpened by the set's length (a points
    share of 0.52 over ~45 points is a set won ~60% of the time); set_sd
    adds a per-set shock to the share, match_sd one shock for the match.
    `length` (audit B9): the set's winner as above, its loser's points drawn
    from the table with `len_rng` (the rally stream untouched)."""
    base = pts1 / (pts1 + pts2) if pts1 + pts2 > 0 else 0.5
    fav1, gap = base >= 0.5, abs(base - 0.5)
    if match_sd > 0:
        base += rng.gauss(0.0, match_sd)
    s1: list[int] = []
    s2: list[int] = []
    w1 = w2 = 0
    while w1 < 3 and w2 < 3:
        share = base + (rng.gauss(0.0, set_sd) if set_sd > 0 else 0.0)
        share = min(max(share, 0.05), 0.95)
        target = DECIDER_TARGET if w1 == w2 == 2 else SET_TARGET
        pa, pb = serve_probabilities(share, sideout) if sideout else (share, share)
        serving1 = rng.random() < 0.5
        a = b = 0
        while True:
            if rng.random() < (pa if serving1 else pb):
                a += 1
                serving1 = True
            else:
                b += 1
                serving1 = False
            if (a >= target or b >= target) and abs(a - b) >= 2:
                break
        if length is not None and len_rng is not None:
            loser = length.draw(len_rng, women, target == DECIDER_TARGET,
                                (a > b) == fav1, gap)
            if loser is not None:
                won = target if loser <= target - 2 else loser + 2
                a, b = (won, loser) if a > b else (loser, won)
        s1.append(a)
        s2.append(b)
        if a > b:
            w1 += 1
        else:
            w2 += 1
    return GameResult(tuple(s1), tuple(s2), w1, w2, "T1" if w1 > w2 else "T2", False)


def line_probability(
    line: ShadowLine, games: Iterable[GameResult], sport: ShadowSport
) -> float | None:
    """P(this side wins | the line is decided), graded exactly as settled.

    A push (VOID) is left out on both sides, which is also what the devigged
    two-way price describes. Player lines have no model: None.
    """
    if is_player_line(sport.key, line.market_id):
        return None
    spec = spec_of(sport.key, line.market_id)
    if spec is None:
        return None
    three_way = spec.kind == "three_way"
    won = lost = 0
    for game in games:
        actual = actual_value(line, game, sport)
        if actual is None:
            continue
        outcome = grade(line, actual, three_way)
        if outcome == "WIN":
            won += 1
        elif outcome == "LOSS":
            lost += 1
    return won / (won + lost) if won + lost else None


def build_model(history: Sequence[FootballResult], sport: ShadowSport,
                cut_ts: int, params: SimParams | None = None,
                shared_league_link: bool | None = None,
                strict_league_rate: bool = False,
                pace: bool = False, pace_level: bool = False,
                shots: str | None = None,
                set_length: bool = False,
                set_scores: Mapping[int, tuple[Sequence[int], Sequence[int]]]
                | None = None,
                season_restart: bool = False,
                season_table: bool = False,
                nba_shape: bool = False) -> ScoreModel:
    """The rating before the cut; the period shares and, for basketball, the
    quarter spread (one step ahead, before each game updates the book) from
    the last SPREAD_WINDOW_S before it. `shared_league_link` None = the
    epoch's rule on the wall clock (epochs.link_shared_league). `pace`
    (epochs.BB_PACE_FROM_UTC, basketball): the centre from pace x efficiency
    where the history carries box scores (attach_box), the spread fitted
    around that centre. `pace_level` (epochs.BB_PACE_LEVEL_FROM_UTC,
    basketball): the box-score pace scales the total only, switched on after
    the spread is fitted - the spread stays the points centre's. `shots`
    (epochs.HK_SHOTS_FROM_UTC, hockey, audit B8): "replace" / "blend" - the
    centre from shots x conversion where the history carries shots
    (attach_hockey_shots).
    `set_length` (epochs.VB_SET_LENGTH_FROM_UTC, volleyball, audit B9): the
    set-length table from `set_scores` (event id -> home's and away's set
    points) of the SET_LENGTH_WINDOW_S before the cut, each game against the
    book as it stood before it.
    `season_restart` (epochs.LEAGUE_SEASON_RESTART_FROM_UTC): a league's rate
    restarts after an off-season gap from the ended season's mean
    (football_rating.SEASON_GAP_S / SEASON_PRIOR_MATCHES).
    `season_table` (basketball, item 5 of the refit 2026-11-05): the centres
    move by the season table as of the cut (SEASON_TABLE_W / _SCALES, set
    before the spread is fitted, so the spread is the adjusted centre's);
    the model's note_game keeps the table current between rebuilds.
    `nba_shape` (epochs.BB_NBA_SHAPE_FROM_UTC, basketball): an NBA game reads
    the NBA's own period shares (nba_shares) and BB_NBA_SHAPE_NOISE on top
    of the freshness factor (ScoreModel.game_noise), set after the spread is
    fitted - the spread stays the pooled shares'. False: as before."""
    book = (RatingBook() if shared_league_link is None
            else RatingBook(shared_league_link=shared_league_link))
    book.season_restart = season_restart
    k = sport.regulation_periods or 0
    tot_h = [0.0] * k
    tot_a = [0.0] * k
    sq, n = 0.0, 0
    window: list[FootballResult] = []
    before = [r for r in history if r.ts < cut_ts]
    last_ts = before[-1].ts if before else cut_ts
    prm0 = params if params is not None else SimParams()
    one_step = sport.key == "basketball" and prm0.bb_resid_one_step
    for r in before:
        if k and r.ts >= last_ts - 365 * 86400:
            for i in range(k):
                vh, va = r.values.get(period_metric(i + 1), (0.0, 0.0))
                tot_h[i] += vh
                tot_a[i] += va
    shares: tuple[tuple[float, ...], tuple[float, ...]] = ((), ())
    if k:
        th, ta = sum(tot_h) or 1.0, sum(tot_a) or 1.0
        shares = (tuple(x / th for x in tot_h), tuple(x / ta for x in tot_a))
    # A8 candidate: each window game's residuals against the book before it
    early: list[tuple[list[float], list[float]]] = []
    probe = ScoreModel(sport, book, 6.0, shares, prm0) if one_step else None
    # B9: (women, home's expected share, set points) one step ahead
    vb_len = set_length and sport.key == "volleyball" and set_scores is not None
    length_probe = (ScoreModel(sport, book, 6.0, shares, prm0,
                               strict_league_rate=strict_league_rate)
                    if vb_len else None)
    length_rows: list[tuple[bool, float, Sequence[int], Sequence[int]]] = []
    for r in before:
        if (length_probe is not None and set_scores is not None
                and r.ts >= cut_ts - SET_LENGTH_WINDOW_S
                and r.event_id in set_scores):
            exp_v = length_probe.expected(r.competition_id, r.home_id, r.away_id)
            if exp_v is not None and exp_v[0][0] + exp_v[1][0] > 0:
                sh, sa = set_scores[r.event_id]
                length_rows.append(
                    (r.women, exp_v[0][0] / (exp_v[0][0] + exp_v[1][0]), sh, sa))
        if sport.key == "basketball" and r.ts >= last_ts - SPREAD_WINDOW_S:
            window.append(r)
            if probe is not None:
                exp0 = probe.expected(r.competition_id, r.home_id, r.away_id)
                pairs0 = [r.values.get(period_metric(i + 1)) for i in range(k)]
                if exp0 is not None and all(pp is not None for pp in pairs0):
                    early.append(
                        ([pp[0] - exp0[0][i] for i, pp in enumerate(pairs0) if pp],
                         [pp[1] - exp0[1][i] for i, pp in enumerate(pairs0) if pp]))
        book.update(_rated_values(r, sport))
    last: dict[int, int] = {}
    recent: dict[int, list[int]] = {}
    box_last: dict[int, int] = {}
    for r in before:
        last[r.home_id] = r.ts
        last[r.away_id] = r.ts
        if PACE_POSS in r.values or HK_SHOTS in r.values:
            box_last[r.home_id] = r.ts
            box_last[r.away_id] = r.ts
        if sport.key == "basketball" and r.ts >= cut_ts - FRESH_WINDOW_S:
            recent.setdefault(r.home_id, []).append(r.ts)
            recent.setdefault(r.away_id, []).append(r.ts)
    model = ScoreModel(sport, book, 6.0, shares,
                       params if params is not None else SimParams(), last,
                       recent=recent or None,
                       strict_league_rate=strict_league_rate)
    w = SEASON_TABLE_W.get(sport.key, 0.0)
    scales = SEASON_TABLE_SCALES.get(sport.key)
    if season_table and w and scales is not None:
        table = SeasonTable(win_points=1.0, draw_points=0.5)
        for r in before:
            if r.final is not None:
                table.note(r.competition_id, r.season_id, r.home_id,
                           r.away_id, r.final[0], r.final[1], r.ts)
        model.table, model.table_w, model.table_scales = table, w, scales
    if pace and sport.key == "basketball":
        model.pace = True
        model.box_last = box_last
    if shots is not None and sport.key == "hockey":
        if shots not in ("replace", "blend"):
            raise ValueError(f"shots must be 'replace' or 'blend', not {shots!r}")
        model.shots = shots
        model.box_last = box_last
    if window:
        regs = [sum(r.values[REG_METRIC[sport.key]]) for r in window
                if REG_METRIC[sport.key] in r.values]
        model.ref_total = sum(regs) / len(regs) if regs else 0.0
        # the spread around today's expectation split by the shares - an
        # approximation (the book has moved on since), measured not assumed
        within = cross = 0.0
        n_within = n_cross = 0
        residuals: list[tuple[list[float], list[float]]] = early if one_step else []
        if not one_step:
            for r in window:
                exp = model.expected(r.competition_id, r.home_id, r.away_id)
                if exp is None:
                    continue
                pairs = [r.values.get(period_metric(i + 1)) for i in range(k)]
                if any(pp is None for pp in pairs):
                    continue
                residuals.append(
                    ([pp[0] - exp[0][i] for i, pp in enumerate(pairs) if pp],
                     [pp[1] - exp[1][i] for i, pp in enumerate(pairs) if pp]))
        for res1, res2 in residuals:
            for res in (res1, res2):
                sq += sum(x * x for x in res)
                n += len(res)
                for i in range(k):
                    for j in range(i + 1, k):
                        within += res[i] * res[j]
                        n_within += 1
            for a in res1:
                for b in res2:
                    cross += a * b
                    n_cross += 1
        if n:
            model.period_sd = math.sqrt(sq / n)
            prm = model.params
            if (sport.key == "basketball" and prm.bb_game_sd is None
                    and prm.bb_fit_moments and n_within and n_cross):
                v, cw, cx = sq / n, within / n_within, cross / n_cross
                g2, u2, e2 = max(cx, 0.0), max(cw - cx, 0.0), max(v - cw, 0.0)
                model.params = dataclasses.replace(
                    prm, bb_game_sd=math.sqrt(g2), bb_team_sd=math.sqrt(u2),
                    bb_quarter_sd=math.sqrt(e2))
    if pace_level and sport.key == "basketball":
        model.pace_level = True
        model.box_last = box_last
    if vb_len:
        model.set_length = fit_set_length(length_rows)
        model.team_women = {}
        for r in before:
            model.team_women[r.home_id] = r.women
            model.team_women[r.away_id] = r.women
    if nba_shape and sport.key == "basketball" and k:
        # after the spread is fitted: the spread stays the pooled shares'
        # below the minimum the installed model stays whole - no shares, no
        # noise, no leg marker - as in the measurement (wf_dist.nba_variant
        # returns None there)
        own = nba_shares(before, k)
        if own is not None:
            model.comp_shares[BB_NBA_SHAPE_COMPETITION] = own
            model.comp_noise[BB_NBA_SHAPE_COMPETITION] = BB_NBA_SHAPE_NOISE
    return model


def nba_shares(before: Sequence[FootballResult], k: int
               ) -> tuple[tuple[float, ...], tuple[float, ...]] | None:
    """epochs.BB_NBA_SHAPE_FROM_UTC: the NBA's own period shares (home,
    away) from the NBA games of `before` (the history before the cut, in its
    order) with all `k` periods, within BB_NBA_SHAPE_WINDOW_S of the newest
    of them; None below BB_NBA_SHAPE_MIN_GAMES such games (the pooled shares
    then stay)."""
    nba = [r for r in before if r.competition_id == BB_NBA_SHAPE_COMPETITION
           and all(period_metric(i + 1) in r.values for i in range(k))]
    if len(nba) < BB_NBA_SHAPE_MIN_GAMES:
        return None
    last = nba[-1].ts
    th, ta = [0.0] * k, [0.0] * k
    for r in nba:
        if r.ts >= last - BB_NBA_SHAPE_WINDOW_S:
            for i in range(k):
                vh, va = r.values[period_metric(i + 1)]
                th[i] += vh
                ta[i] += va
    sh, sa = sum(th) or 1.0, sum(ta) or 1.0
    return tuple(x / sh for x in th), tuple(x / sa for x in ta)


SPORT_KEYS = tuple(SPORTS)
