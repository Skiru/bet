"""A rating forecast for one tennis match, and every score market read off it.

Why this exists. SHEET priced a tennis game or set market from the two
players' last ten matches, counted as they came: a Grand Slam qualifier, two
Challengers and an ITF week pooled as if they were one quantity, and nobody
asking who the opponents in those ten matches were. On the five settled days
2026-09-18..22 (251 matches, 7,781 priced rows) that estimator scored a Brier
of 0.2552; a rating forecast built from the same Sofascore cache scored 0.2372
on the same rows, and Superbet's devigged price 0.2212. The rating does not
beat the price and is not claimed to; it is the better forecast of the two we
have.

What it is, in order:

  1. A surface-blended Elo (half overall, half the surface family), run in
     time order over every cached singles result, so a match is always rated
     only from the matches before it. K = 250 / (n + 5) ** 0.4, the
     FiveThirtyEight tennis schedule.
  2. A calibration layer per tier group (ITF / CH / TOUR) that re-weights the
     Elo logit and adds the context the Elo cannot see. Each term was measured
     on 30,421 matches with both players rated (z against zero):
       - hours on court in the previous 78 h, relative to the opponent (-6.7);
       - back from more than 21 days without a match (-4.1);
       - matches in the previous 7 days (-2.6);
       - recent Elo change - "form" - which *reverses* slightly once the
         rating is known (-2.0);
       - the difference in the two players' share of matches above ITF and
         at tour level ("dhigh", "dtour"). One Elo pool treats 1,630 earned
         in ITF and 1,740 earned on the WTA tour as the same currency, and
         the pools barely mix, so a player who has only ever beaten ITF
         opposition is rated as if that were tour opposition. Measured on
         the history before 2026-09-17: the lower-tier side of a match whose
         profile gap is 0.7-1.0 was forecast 0.491 and won 0.255 (n=1,303),
         +23.6 pp, and the error grew monotonically with the gap in every
         tier group. Out of sample (2026-09-17..27, 1,933 matches), refitted
         on the same history: 6 features 0.2073, these 8 features 0.1983
         (the 09-23 config scores 0.2081). Found 2026-09-28 on Ruien
         Zhang (55 of 58 matches ITF) v Storm Hunter (30 of 40 WTA): rated
         0.409 to win, Superbet 0.044 devigged.
     Raw Elo is overconfident, least at ITF (slope 0.88) and most at
     Challenger (0.59); this layer is what corrects it. The coefficients are
     fitted by ``scripts/sofa/fit_tennis_rating.py`` into
     ``config/tennis_rating.json`` and never inside a pipeline run.
  3. The score distribution given that probability, read empirically: the
     player-perspective results of the ``NEIGHBOURS`` historical matches whose
     calibrated probability was closest. Games, sets, per-set games and
     tiebreaks all come off the same neighbours, so the markets of one match
     can never contradict each other, and the straight-sets / three-sets
     bimodality is in the data rather than assumed away. The table is
     global (one pool of every tier) by default. A first measurement (five
     days, 251 matches: Brier 0.2372 all / 0.2377 tier / 0.2378 tier +
     surface) saw no gain, but it was too small to see one: on 48.6k matches
     over six months (docs/sofa/evidence/tennis_calibration_2026-10-08.md) a
     table cut by tier x gender beats the pooled one on log-loss - games_total
     -81e-4 [-90, -74], games_won_for -37e-4, handicap -16e-4, sets -23e-4;
     the pooled table is ITF-dominated and biases the games_total ladder
     +5.6 pp for ITF, -7.9 pp for TOUR. That variant lives behind
     ``scoped=True`` (epochs.TENNIS_SCOPED_TABLE_FROM_UTC, off): a (tier,
     gender) cell of at least ``SCOPED_MIN_TABLE`` outcomes, else the tier's
     cell, else the pooled table. The tier-initialised rating start (V5,
     feature ``lp_t``, ``tier_start``) is the same package.

Best-of-five is not modelled - no neighbour is a five-setter - and a player
with fewer than ``MIN_RATED`` rated matches gets no forecast at all.
"""

from __future__ import annotations

import bisect
import json
import math
import re
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bet.sofa.comparability import is_friendly_event
from bet.sofa.config import config_path
from bet.sofa.epochs import TENNIS_GAMES_DECIDER_MARKETS
from bet.sofa.listing_index import iter_indexed_events
from bet.sofa.tennis_score import match_tiebreak_sets, set_games

DEFAULT_CONFIG = config_path("tennis_rating.json")

MIN_RATED = 10
NEIGHBOURS = 600
# Every feature the book can compute. A fitted config names the subset and the
# order its coefficients were fitted on, and is applied by name - so a config
# fitted before a feature existed keeps pricing exactly as it did until it is
# deliberately re-fitted (never mid-day).
FEATURES: tuple[str, ...] = (
    "lp", "lps", "dmin78", "drest", "dn7", "dform", "dhigh", "dtour",
)
# V5 (epochs.TENNIS_SCOPED_TABLE_FROM_UTC): a second overall Elo whose newcomers
# start at 1500 + the offset of the tier they first appear in (``tier_start``,
# fitted by ``fit_tier_start``), read as ``lp_t`` (the logit gap, unclamped),
# in place of ``lp``. Not in FEATURES: a fit that lists FEATURES stays the
# production one; only a config that names it (and ships ``tier_start``) uses it.
TIER_START_FEATURE = "lp_t"
ALL_FEATURES: tuple[str, ...] = (*FEATURES, TIER_START_FEATURE)
V5_FEATURES: tuple[str, ...] = (TIER_START_FEATURE, *FEATURES[1:])
TIERS: tuple[str, ...] = ("ITF", "CH", "TOUR")
_LN10_400 = math.log(10.0) / 400.0
# A scoped cell (tier x gender, then tier) is read only with at least this
# many outcomes (two a match) - the measurement's own floor, 2 x NEIGHBOURS;
# a thinner cell falls to the next wider one, the pooled table last.
SCOPED_MIN_TABLE = 2 * NEIGHBOURS
REST_DAYS = 21.0

# The rating's weight against the devigged price, the same weight the sample
# carried before it (n / (n + K_TENNIS_LADDER_CENTRE) at n = 10). Chosen on
# the five settled days 2026-09-18..22, where Brier was flat from 0.10 to 0.30
# (0.2281-0.2283), so the choice barely matters; it is not fitted and rows
# priced through it say so.
W_TENNIS_RATING = 0.25

# Markets the rating prices, each measured against the settled record on the
# five days above (price + rating vs price + sample, 179 matches):
#   games_total     0.2418 vs 0.2460     games_won_for  0.2147 vs 0.2175
#   handicap_games  0.2405 vs 0.2501     sets_total     0.2268 vs 0.2309
# Out, and only for want of evidence: tiebreaks_total was WORSE on its 52 rows
# (0.2310 vs 0.2238), and the per-set games and most_games have no settled
# rows yet. ``probability`` can read all of them off the same neighbours; the
# gate is here so that no market is re-priced before it has been measured.
RATED_MARKETS = frozenset(
    {"games_total", "games_won_for", "sets_total", "handicap_games"}
)
_READABLE_MARKETS = RATED_MARKETS | {
    "tiebreaks_total",
    "games_set1_total",
    "games_set2_total",
    "games_won_set1_for",
    "games_won_set2_for",
    "games_won_set3_for",
    "most_games",
}
# Priced by the neighbours alone (no price) once epochs.tennis_rating_prices;
# draw of most_games was not measured and stays on the sample.
RATING_PRICED_MARKETS = frozenset({"games_won_for", "handicap_games", "most_games"})
# Audit 2026-10-13 B5 (epochs.TENNIS_SET_RATING_PRICES_FROM_UTC, on 10-13 18:10Z): the
# per-set games and the number of sets read off the same neighbours instead of
# the players' own samples shrunk to a global prior, with no opponent
# (docs/sofa/evidence/tennis_set_markets_2026-10-13.md). Set three is read
# from the neighbours that played a full third set: Superbet voids the market
# when the set is not played, so its probability is conditional on it.
SET_RATING_PRICED_MARKETS = frozenset(
    {"games_set1_total", "games_set2_total", "games_won_set1_for",
     "games_won_set2_for", "games_won_set3_for", "sets_total"}
)
# games_total: the rating alone ties the NB (dLL -0.0002 [-0.0019, +0.0017]),
# the 50/50 mix beats it (-0.0087 [-0.0099, -0.0075], both windows).
W_GAMES_TOTAL_RATING = 0.5
# Review 2026-10-27 R2 (epochs.TENNIS_SET_HANDICAP_NEIGHBOURS_FROM_UTC, off):
# "N. set - handicap gemy" read from the subject's own set-N margin in the
# rating's neighbours (MatchForecast.read_set_handicap), as handicap_games is
# read from the match margin. The derived joint priced it as two independent
# per-set game counts (rho 0): within a set the winner has 6 / 7 games, so a
# level margin never happens (0.0002 on 60k set-1 scores) where independence
# put 0.256 on it. Market -> set number.
SET_HANDICAP_MARKETS: Mapping[str, int] = {
    "handicap_games_won_set1": 1,
    "handicap_games_won_set2": 2,
}
# The note a row priced so carries (derived.price_derived_rungs).
SET_HANDICAP_NOTE = "SET_HANDICAP_NEIGHBOURS"
# epochs.TENNIS_GAMES_DECIDER_FORMAT (bet.sofa.tennis_games_decider): the
# markets whose neighbours ``MatchForecast.read`` counts with the deciding set
# in the target match's format (a mixture by the as-of chance of a 10-point
# match tiebreak), and the full deciding-set scores a match-tiebreak
# neighbour is spread over (the as-of score shares of its tier and gender).
DECIDER_FORMAT_MARKETS = TENNIS_GAMES_DECIDER_MARKETS
FULL_DECIDER_SCORES: tuple[tuple[int, int], ...] = (
    (6, 0), (6, 1), (6, 2), (6, 3), (6, 4), (7, 5), (7, 6))
# A per-subject market: the probability is read from the subject's side.
_SUBJECT_MARKETS = frozenset(
    {"games_won_for", "games_won_set1_for", "games_won_set2_for",
     "games_won_set3_for", "handicap_games", "most_games"}
)


def blend_with_price(p_rating: float, market_p: float | None) -> float:
    """What SHEET publishes as p_central for a rated row."""
    if market_p is None:
        return p_rating
    return W_TENNIS_RATING * p_rating + (1.0 - W_TENNIS_RATING) * market_p


def tier_group(category_name: str) -> str:
    """ITF / CH / TOUR - the three levels whose Elo calibration differs."""
    name = category_name.strip()
    if name.startswith("ITF") or name.startswith("UTR") or name == "Juniors":
        return "ITF"
    if name in ("Challenger", "WTA 125"):
        return "CH"
    return "TOUR"


def surface_family(ground_type: str | None) -> str:
    """Sofascore labels one surface several ways (Clay / Red clay, Hard /
    Hardcourt outdoor); the rating needs the family, not the label."""
    g = (ground_type or "").lower()
    if "clay" in g:
        return "clay"
    if "grass" in g:
        return "grass"
    return "hard"


@dataclass(frozen=True)
class TennisResult:
    """One finished singles match, as the history carries it."""

    event_id: int
    ts: int
    tier: str
    surface: str
    home_id: int
    away_id: int
    home_won: bool
    sets: tuple[tuple[int, int], ...]
    minutes: float | None
    # Retired matches count as time on court but neither update the rating
    # nor enter the score distribution: their score is not a match score.
    completed: bool
    # The home player's gender in Sofascore's listing ("F"); the scoped
    # neighbour table is cut by it. Default False: a women's match is read
    # as one only from a listing that says so.
    female: bool = False
    # Sofascore's unique tournament id and a qualifying round
    # (is_qualifying): read only by bet.sofa.tennis_games_decider's book
    # under epochs.TENNIS_GAMES_DECIDER_FORMAT (the rating ignores them).
    tournament: int | None = None
    qualifying: bool = False


def is_qualifying(round_name: object, tournament_name: object) -> bool:
    """A qualifying-round match: Sofascore's ``roundInfo.name`` is
    "Qualifications" or the tournament's name holds "qualif" (the rule
    measured in docs/sofa/evidence/statystyka_2026-12-04/tennis_itf.md - an
    ITF week's qualifying plays a 10-point match tiebreak as the decider,
    its main draw a full third set). Re-exported by tennis_point_model
    (epochs.TENNIS_ITF_DECIDER's decider book)."""
    if round_name == "Qualifications":
        return True
    return isinstance(tournament_name, str) and "qualif" in tournament_name.lower()


def _singles_side(team: Mapping[str, Any], score_winner: bool) -> bool:
    """Is this side one player? Sofascore's type 1. With
    epochs.TENNIS_RATING_SCORE_WINNER (audit 2026-10-23 B14 / P14) also a
    type 0 that is not a team: not ``national`` (Davis / Hopman Cup ties are
    type 0 nations), no "/" in the name (a pair), no ``subTeams``. Off: type 1
    only, as before."""
    kind = team.get("type")
    if kind == 1:
        return True
    if not score_winner or kind != 0:
        return False
    return (
        not team.get("national")
        and "/" not in str(team.get("name") or "")
        and not team.get("subTeams")
    )


def _set_decided(h: int, a: int, match_tiebreak: bool) -> bool:
    """A set that ended with a winner: 6-0..6-4, 7-5, 7-6, or a match
    tiebreak (set_games has already counted it as 1-0)."""
    if match_tiebreak:
        return h != a
    hi, lo = max(h, a), min(h, a)
    return (hi == 6 and lo <= 4) or (hi == 7 and lo in (5, 6))


def winner_from_sets(
    home_score: Mapping[str, Any], away_score: Mapping[str, Any]
) -> int | None:
    """1 / 2 when the set score alone names the winner of a completed match:
    every set decided, the winner reached two (best of three) or three (best
    of five) sets, won the last one, the loser fewer, and Sofascore's own set
    count (``current``) agrees when it is there. None otherwise - a partial
    or odd score is never read as a win."""
    sets = set_games(home_score, away_score)
    if not sets:
        return None
    tiebreaks = match_tiebreak_sets(home_score, away_score)
    for i, (h, a) in enumerate(sets, start=1):
        if not _set_decided(h, a, i in tiebreaks):
            return None
    home_sets = sum(1 for h, a in sets if h > a)
    away_sets = len(sets) - home_sets
    won, lost = max(home_sets, away_sets), min(home_sets, away_sets)
    if won not in (2, 3) or lost >= won:
        return None
    winner = 1 if home_sets > away_sets else 2
    last_h, last_a = sets[-1]
    if (last_h > last_a) != (winner == 1):
        return None
    current = (home_score.get("current"), away_score.get("current"))
    if all(isinstance(c, int) for c in current) and current != (
        home_sets, away_sets
    ):
        return None
    return winner


def parse_event(
    event: Mapping[str, Any], *, score_winner: bool = False
) -> TennisResult | None:
    """A Sofascore listing event -> TennisResult, or None if it is not a
    finished singles result the model can use.

    ``score_winner`` = epochs.TENNIS_RATING_SCORE_WINNER (audit 2026-10-23
    P14): an "Ended" match whose ``winnerCode`` is absent takes its winner
    from the set score (``winner_from_sets``) and a non-team type-0 side is a
    player (``_singles_side``). A retired / walked-over match never takes a
    winner from its score; a winnerCode 3 is not "absent". Off = as before,
    byte for byte."""
    try:
        if event["tournament"]["category"]["sport"]["slug"] != "tennis":
            return None
        home, away = event["homeTeam"], event["awayTeam"]
    except (KeyError, TypeError):
        return None
    if not (_singles_side(home, score_winner)
            and _singles_side(away, score_winner)):
        return None  # doubles / a team tie
    # An exhibition / legends event is not a match the rating may learn
    # from (comparability, 2026-10-04: only the UTS ones fell out, through
    # their unparseable score; Kooyong Classic and Six Kings Slam did not).
    if is_friendly_event(event, "tennis"):
        return None
    status = event.get("status") or {}
    if status.get("type") != "finished":
        return None
    description = status.get("description")
    if description not in ("Ended", "Retired"):
        return None  # walkovers and removals have no match in them
    winner = event.get("winnerCode")
    hs, as_ = event.get("homeScore") or {}, event.get("awayScore") or {}
    if score_winner and winner is None and description == "Ended":
        winner = winner_from_sets(hs, as_)
    if winner not in (1, 2):
        return None
    # Games per set with a 10-point match tiebreak counted as one game; the
    # raw periods put 10-5 points into the neighbour table's games totals
    # (tennis_score). None = not a set score (UTS exhibitions).
    normalised = set_games(hs, as_)
    if not normalised:
        return None
    sets: list[tuple[int, int]] = normalised
    timing = event.get("time") or {}
    durations = [timing.get(f"period{i}") for i in range(1, len(sets) + 1)]
    seconds = [float(d) for d in durations if isinstance(d, (int, float))]
    minutes = sum(seconds) / 60.0 if len(seconds) == len(durations) else None
    ts = event.get("startTimestamp")
    if not isinstance(ts, int):
        return None
    unique = event["tournament"].get("uniqueTournament")
    unique_id = unique.get("id") if isinstance(unique, Mapping) else None
    round_info = event.get("roundInfo")
    return TennisResult(
        event_id=int(event["id"]),
        ts=ts,
        tier=tier_group(str(event["tournament"]["category"].get("name", ""))),
        surface=surface_family(event.get("groundType")),
        home_id=int(home["id"]),
        away_id=int(away["id"]),
        home_won=winner == 1,
        sets=tuple(sets),
        minutes=minutes,
        completed=description == "Ended" and len(sets) >= 2,
        # P14 (score_winner): a newly admitted type-0 side may carry no
        # gender - either side's "F" makes the match a women's (review R2 #5);
        # off: the home side's, as before.
        female=(home.get("gender") == "F"
                or (score_winner and away.get("gender") == "F")),
        tournament=unique_id if isinstance(unique_id, int) else None,
        qualifying=is_qualifying(
            round_info.get("name") if isinstance(round_info, Mapping) else None,
            event["tournament"].get("name")),
    )


def load_history(
    db_path: str | Path, *, score_winner: bool = False
) -> list[TennisResult]:
    """Every distinct finished singles match in the cached player listings,
    in time order. ``score_winner``: parse_event's (P14), off by default."""

    def parse(event: Mapping[str, Any]) -> TennisResult | None:
        # Off: the one-argument call, as before (a measure script wraps
        # parse_event with a one-argument function).
        if score_winner:
            return parse_event(event, score_winner=True)
        return parse_event(event)

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        seen: dict[int, TennisResult] = {}
        # Which page fetch supplied each event: an indexed copy fetched later
        # (listing_index.py) is the newer one.
        fetched: dict[int, str] = {}
        for events_json, fetched_at in conn.execute(
            "SELECT events_json, fetched_at FROM sofa_entity_events "
            "WHERE kind = 'last' "
            "AND events_json LIKE '%\"slug\": \"tennis\"%'"
        ):
            for event in json.loads(events_json).get("events", []):
                eid = event.get("id") if isinstance(event, dict) else None
                result = parse(event)
                if result is not None:
                    seen[result.event_id] = result
                if isinstance(eid, int):
                    # Every page copy, parsed or not, as football_rating
                    # holds every payload: the stamp decides which is newer.
                    fetched[eid] = str(fetched_at)
        # Matches that slid out of every cached page, and newer copies of
        # those the pages hold; nothing while the index is empty. The newer
        # copy wins even when it no longer parses (football_rating drops such
        # an event the same way): its page result is the stale one (F6).
        for event in iter_indexed_events(conn, fetched, sport="tennis"):
            result = parse(event)
            if result is not None:
                seen[result.event_id] = result
            else:
                seen.pop(event["id"], None)
    finally:
        conn.close()
    return sorted(seen.values(), key=lambda r: (r.ts, r.event_id))


def _k(n: int) -> float:
    return 250.0 / float((n + 5) ** 0.4)


def _logit(p: float) -> float:
    p = min(max(p, 1e-3), 1.0 - 1e-3)
    return math.log(p / (1.0 - p))


def _sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-z))


@dataclass
class _PlayerLog:
    # (ts, elo_before, minutes) of every match, newest last.
    matches: list[tuple[int, float, float | None]] = field(default_factory=list)


class RatingBook:
    """Sequential Elo plus the per-player log the context terms are read from."""

    def __init__(self, tier_start: Mapping[str, float] | None = None) -> None:
        # V5: None = the production book, byte for byte.
        self.tier_start = dict(tier_start) if tier_start is not None else None
        self.overall_t: dict[int, float] = {}
        self.female: dict[int, bool] = {}
        self.overall: dict[int, float] = defaultdict(lambda: 1500.0)
        self.by_surface: dict[tuple[int, str], float] = defaultdict(lambda: 1500.0)
        self.n: dict[int, int] = defaultdict(int)
        self.n_surface: dict[tuple[int, str], int] = defaultdict(int)
        self.log: dict[int, _PlayerLog] = defaultdict(_PlayerLog)
        # Every match played (retirements included), and those above ITF /
        # at tour level: the tier profile the Elo alone cannot see.
        self.played: dict[int, int] = defaultdict(int)
        self.played_high: dict[int, int] = defaultdict(int)
        self.played_tour: dict[int, int] = defaultdict(int)

    def rated(self, player: int) -> int:
        return self.n[player]

    def _shares(self, player: int) -> tuple[float, float]:
        """(share of matches above ITF, share at tour level); 0 if none."""
        total = self.played[player]
        if total == 0:
            return 0.0, 0.0
        return self.played_high[player] / total, self.played_tour[player] / total

    def _context(self, player: int, ts: int) -> tuple[float, float, int, float]:
        """(minutes in 78 h, 1 if back from > REST_DAYS, matches in 7 d, form)."""
        entries = self.log[player].matches
        minutes = 0.0
        recent = 0
        for when, _, mins in reversed(entries):
            age = ts - when
            if age <= 0:
                continue
            if age > 7 * 86400:
                break
            recent += 1
            if age <= 78 * 3600 and mins is not None:
                minutes += mins
        rest = 0.0
        past = [e for e in entries if e[0] < ts]
        if past and (ts - past[-1][0]) / 86400.0 > REST_DAYS:
            rest = 1.0
        form = self.overall[player] - past[-5][1] if len(past) >= 5 else 0.0
        return minutes, rest, recent, form

    def features(self, home: int, away: int, surface: str, ts: int) -> dict[str, float]:
        eh = 0.5 * self.overall[home] + 0.5 * self.by_surface[(home, surface)]
        ea = 0.5 * self.overall[away] + 0.5 * self.by_surface[(away, surface)]
        p_blend = 1.0 / (1.0 + 10 ** ((ea - eh) / 400.0))
        gap = self.overall[away] - self.overall[home]
        p_overall = 1.0 / (1.0 + 10 ** (gap / 400.0))
        mh, rh, nh, fh = self._context(home, ts)
        ma, ra, na, fa = self._context(away, ts)
        hh, th = self._shares(home)
        ha, ta = self._shares(away)
        extra: dict[str, float] = {}
        if self.tier_start is not None:
            extra[TIER_START_FEATURE] = (
                self.overall_t.get(home, 1500.0) - self.overall_t.get(away, 1500.0)
            ) * _LN10_400
        return {
            **extra,
            "lp": _logit(p_overall),
            "lps": _logit(p_blend),
            "dmin78": (mh - ma) / 60.0,
            "drest": rh - ra,
            "dn7": float(nh - na),
            "dform": (fh - fa) / 100.0,
            "dhigh": hh - ha,
            "dtour": th - ta,
        }

    def update(self, r: TennisResult) -> None:
        for player in (r.home_id, r.away_id):
            self.log[player].matches.append((r.ts, self.overall[player], r.minutes))
            self.played[player] += 1
            self.played_high[player] += r.tier != "ITF"
            self.played_tour[player] += r.tier == "TOUR"
            self.female[player] = r.female
            if self.tier_start is not None and player not in self.overall_t:
                self.overall_t[player] = 1500.0 + self.tier_start.get(r.tier, 0.0)
        if not r.completed:
            return
        y = 1.0 if r.home_won else 0.0
        h, a, s = r.home_id, r.away_id, r.surface
        p = 1.0 / (1.0 + 10 ** ((self.overall[a] - self.overall[h]) / 400.0))
        kh, ka = _k(self.n[h]), _k(self.n[a])
        if self.tier_start is not None:
            ot = self.overall_t
            p_t = 1.0 / (1.0 + 10 ** ((ot[a] - ot[h]) / 400.0))
            ot[h] += kh * (y - p_t)
            ot[a] -= ka * (y - p_t)
        self.overall[h] += kh * (y - p)
        self.overall[a] -= ka * (y - p)
        gap = self.by_surface[(a, s)] - self.by_surface[(h, s)]
        ps = 1.0 / (1.0 + 10 ** (gap / 400.0))
        self.by_surface[(h, s)] += _k(self.n_surface[(h, s)]) * (y - ps)
        self.by_surface[(a, s)] -= _k(self.n_surface[(a, s)]) * (y - ps)
        self.n[h] += 1
        self.n[a] += 1
        self.n_surface[(h, s)] += 1
        self.n_surface[(a, s)] += 1


def calibrated_p(
    coefficients: Sequence[float],
    features: Mapping[str, float],
    names: Sequence[str] = FEATURES,
) -> float:
    """Intercept + one coefficient per named feature, in ``names`` order."""
    z = coefficients[0] + sum(
        c * features[name] for c, name in zip(coefficients[1:], names, strict=True)
    )
    return _sigmoid(z)


def fit_logistic(rows: Sequence[Sequence[float]], ys: Sequence[float]) -> list[float]:
    """Plain Newton-Raphson logistic regression with an intercept."""
    k = len(rows[0]) + 1
    w = [0.0] * k
    for _ in range(30):
        grad = [0.0] * k
        hess = [[0.0] * k for _ in range(k)]
        for x, y in zip(rows, ys, strict=True):
            xs = (1.0, *x)
            p = _sigmoid(sum(wi * xi for wi, xi in zip(w, xs, strict=True)))
            g = y - p
            v = p * (1.0 - p)
            for i in range(k):
                grad[i] += g * xs[i]
                for j in range(i, k):
                    hess[i][j] += v * xs[i] * xs[j]
        for i in range(k):
            hess[i][i] += 1e-6
            for j in range(i):
                hess[i][j] = hess[j][i]
        step = _solve(hess, grad)
        w = [wi + si for wi, si in zip(w, step, strict=True)]
        if max(abs(s) for s in step) < 1e-9:
            break
    return w


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[piv] = m[piv], m[col]
        for r in range(n):
            if r != col and m[col][col] != 0.0:
                f = m[r][col] / m[col][col]
                for c in range(col, n + 1):
                    m[r][c] -= f * m[col][c]
    return [m[i][n] / m[i][i] for i in range(n)]


@dataclass(frozen=True)
class Outcome:
    """One historical match from one player's side."""

    p: float
    games_for: int
    games_against: int
    sets: int
    tiebreaks: int
    set1: tuple[int, int]
    set2: tuple[int, int]
    # Decided by a 10-point match tiebreak, which set_games counts as a
    # 1-0 third set. Tour and Challenger singles always play a full third
    # set, so such a match is never a neighbour for them (T1, sofa-verifier
    # 2026-10-01: 6.45% of best-of-3 ITF matches; 13-24 of each tour leg's
    # 600 neighbours, and two of the day's nine singles owed their place to
    # them).
    match_tiebreak: bool = False
    # The match's tier group and the home player's gender: the keys of the
    # scoped neighbour table (not read when the table is pooled).
    tier: str = ""
    female: bool = False
    # The third set's games from this player's side when a full third set
    # was played; None for a straight-sets match and for a match tiebreak
    # (which extract_metric reads as no set-three observation either).
    set3: tuple[int, int] | None = None


def _outcomes(r: TennisResult, p_home: float) -> list[Outcome]:
    home_sets = sum(1 for a, b in r.sets if a > b)
    away_sets = sum(1 for a, b in r.sets if b > a)
    if not r.completed or max(home_sets, away_sets) != 2 or len(r.sets) > 3:
        return []  # best-of-three only
    gh = sum(a for a, _ in r.sets)
    ga = sum(b for _, b in r.sets)
    tb = sum(1 for a, b in r.sets if (a, b) in ((7, 6), (6, 7)))
    s1, s2 = r.sets[0], r.sets[1]
    mtb = len(r.sets) == 3 and sorted(r.sets[2]) == [0, 1]
    s3 = r.sets[2] if len(r.sets) == 3 and not mtb else None
    return [
        Outcome(p_home, gh, ga, len(r.sets), tb, s1, s2, mtb, r.tier, r.female,
                s3),
        Outcome(1.0 - p_home, ga, gh, len(r.sets), tb, (s1[1], s1[0]),
                (s2[1], s2[0]), mtb, r.tier, r.female,
                (s3[1], s3[0]) if s3 is not None else None),
    ]


@dataclass(frozen=True)
class MatchForecast:
    """The rating's view of one match from the home player's side."""

    p_home: float
    neighbours_home: tuple[Outcome, ...]
    neighbours_away: tuple[Outcome, ...]
    rated_home: int
    rated_away: int
    # Which neighbour table the two pools were cut from: "pooled" (the one
    # global table), "tier" or "tier_gender" (epochs.TENNIS_SCOPED_TABLE).
    table_scope: str = "pooled"
    # R2 (epochs.tennis_set_handicap_neighbours): SHEET's stats-only rating
    # reader prices SET_HANDICAP_MARKETS through read_set_handicap. False =
    # those rows keep the derived joint, as before.
    set_handicap: bool = False
    # epochs.TENNIS_GAMES_DECIDER_FORMAT (bet.sofa.tennis_games_decider):
    # the as-of chance that this match's deciding set is a 10-point match
    # tiebreak and the weights of FULL_DECIDER_SCORES for a full one, read
    # by ``read`` for DECIDER_FORMAT_MARKETS only (decider_values). None =
    # off: every neighbour counts as it was played, as before.
    decider_q: float | None = None
    decider_full_weights: tuple[float, ...] = ()

    def with_games_decider(
        self, q: float, full_weights: Sequence[float],
    ) -> MatchForecast:
        """This forecast with the deciding-set format's chance (``q``) and
        the full deciding-set score weights set
        (epochs.TENNIS_GAMES_DECIDER_FORMAT)."""
        return replace(self, decider_q=q,
                       decider_full_weights=tuple(full_weights))

    def p_side_wins(self, side: str) -> float:
        return self.p_home if side == "side_a" else 1.0 - self.p_home

    def probability(
        self, market: str, side: str | None, line: float, direction: str
    ) -> float | None:
        """The rating's P(selection wins) for a market SHEET lets it price."""
        if market not in RATED_MARKETS:
            return None
        return self.read(market, side, line, direction)

    def read(
        self, market: str, side: str | None, line: float, direction: str
    ) -> float | None:
        """P(selection wins) read off the neighbours, for any score market -
        including the ones not yet measured well enough to be priced.

        A push (an integer line landing exactly) counts as not winning either
        side, so OVER + UNDER can sum to less than one on an integer line."""
        if market not in _READABLE_MARKETS:
            return None
        if market == "most_games" and side == "draw":
            level = sum(
                1 for o in self.neighbours_home if o.games_for == o.games_against
            )
            return level / len(self.neighbours_home) if self.neighbours_home else None
        if market in _SUBJECT_MARKETS:
            if side not in ("side_a", "side_b"):
                return None
            pool = self.neighbours_home if side == "side_a" else self.neighbours_away
        else:
            pool = self.neighbours_home
        if market == "games_won_set3_for":
            # conditional on a full third set: unplayed, the bet is void
            pool = tuple(o for o in pool if o.set3 is not None)
        if not pool:
            return None
        if self.decider_q is not None and market in DECIDER_FORMAT_MARKETS:
            # epochs.TENNIS_GAMES_DECIDER_FORMAT: each three-setter counted in
            # the target's deciding-set format, a mixture by decider_q
            hit = 0.0
            for o in pool:
                for v, w in decider_values(o, market, self.decider_q,
                                           self.decider_full_weights):
                    if (v > line) if direction == "OVER" else (v < line):
                        hit += w
            return hit / len(pool)

        def value(o: Outcome) -> float:
            if market == "games_total":
                return o.games_for + o.games_against
            if market == "games_won_for":
                return o.games_for
            if market == "sets_total":
                return o.sets
            if market == "tiebreaks_total":
                return o.tiebreaks
            if market == "games_set1_total":
                return sum(o.set1)
            if market == "games_set2_total":
                return sum(o.set2)
            if market == "games_won_set1_for":
                return o.set1[0]
            if market == "games_won_set2_for":
                return o.set2[0]
            if market == "games_won_set3_for":
                return o.set3[0] if o.set3 is not None else 0
            # handicap_games and most_games: the subject's margin.
            return o.games_for - o.games_against

        if market == "handicap_games":
            # "X (+5.5)" wins when X's margin exceeds -5.5 (derived.probability).
            wins = sum(1 for o in pool if value(o) > -line)
            return wins / len(pool) if direction == "OVER" else None
        if market == "most_games":
            wins = sum(1 for o in pool if value(o) > 0)
            return wins / len(pool) if direction == "OVER" else None
        over = sum(1 for o in pool if value(o) > line)
        under = sum(1 for o in pool if value(o) < line)
        return (over if direction == "OVER" else under) / len(pool)

    def with_set_handicap(self, on: bool) -> MatchForecast:
        """This forecast with ``set_handicap`` set (itself when unchanged)."""
        return self if on == self.set_handicap else replace(
            self, set_handicap=on)

    def read_set_handicap(
        self, market: str, side: str | None, line: float, direction: str
    ) -> float | None:
        """P("X (line)" wins) on a per-set games handicap, read off X's own
        neighbours exactly as ``read`` reads handicap_games: the selection
        wins when X's margin in that set exceeds -line (an integer line
        landing exactly is a push, not a win). Only the OVER side exists
        (each player's handicap is its own rung). None for any other market,
        an unknown side or an empty pool."""
        number = SET_HANDICAP_MARKETS.get(market)
        if number is None or direction != "OVER":
            return None
        if side not in ("side_a", "side_b"):
            return None
        pool = self.neighbours_home if side == "side_a" else self.neighbours_away
        if not pool:
            return None
        wins = 0
        for o in pool:
            games_for, games_against = o.set1 if number == 1 else o.set2
            wins += games_for - games_against > -line
        return wins / len(pool)

    def p_side_wins_a_set(self, side: str) -> float:
        pool = self.neighbours_home if side == "side_a" else self.neighbours_away
        return sum(1 for o in pool if won_a_set(o)) / len(pool)


def decider_values(
    o: Outcome, market: str, q: float, full_weights: Sequence[float],
) -> list[tuple[int, float]]:
    """(value, weight) of one neighbour's games_total (``market``
    "games_total") or the subject's games (``games_won_for``) with its
    deciding set counted in the target match's format
    (epochs.TENNIS_GAMES_DECIDER_FORMAT, docs/sofa/evidence/
    statystyka_2026-12-04/tennis_games.md arm Rs): a straight-sets match as
    played (weight 1); a match-tiebreak decider as played (1 game, weight
    ``q``) and, with weight 1 - q, as a full set spread over
    FULL_DECIDER_SCORES by ``full_weights`` (the subject takes the set's
    larger count when he won the tiebreak); a full deciding set as played
    (weight 1 - q) and as a match tiebreak (weight ``q``: the two sets plus
    one game, the set's winner's)."""
    total = market == "games_total"
    value = o.games_for + o.games_against if total else o.games_for
    if o.sets != 3:
        return [(value, 1.0)]
    base = (sum(o.set1) + sum(o.set2)) if total else (o.set1[0] + o.set2[0])
    if o.match_tiebreak:
        won = o.games_for - (o.set1[0] + o.set2[0]) == 1
        out = [(value, q)]
        out.extend(
            (base + (sw + sl if total else (sw if won else sl)), (1.0 - q) * w)
            for (sw, sl), w in zip(FULL_DECIDER_SCORES, full_weights,
                                   strict=True))
        return out
    won = o.set3 is not None and o.set3[0] > o.set3[1]
    return [(value, 1.0 - q), (base + (1 if total else int(won)), q)]


def won_a_set(o: Outcome) -> bool:
    # In best of three a deciding set means both players won one; otherwise
    # the player won a set only by winning set one or set two.
    return o.sets == 3 or o.set1[0] > o.set1[1] or o.set2[0] > o.set2[1]


class _Cell:
    """One scoped neighbour table: outcomes sorted by p, with their keys."""

    __slots__ = ("keys", "rows")

    def __init__(self) -> None:
        self.rows: list[Outcome] = []
        self.keys: list[float] = []

    def insert(self, o: Outcome) -> None:
        i = bisect.bisect_right(self.keys, o.p)
        self.keys.insert(i, o.p)
        self.rows.insert(i, o)


def _window(
    table: Sequence[Outcome], keys: Sequence[float], p: float
) -> tuple[Outcome, ...]:
    """The NEIGHBOURS entries of a sorted table nearest to ``p``."""
    if len(table) < NEIGHBOURS:
        return ()
    i = bisect.bisect_left(keys, p)
    lo, hi = i, i
    while hi - lo < NEIGHBOURS:
        left = p - keys[lo - 1] if lo > 0 else math.inf
        right = keys[hi] - p if hi < len(keys) else math.inf
        if left <= right:
            lo -= 1
        else:
            hi += 1
    return tuple(table[lo:hi])


class TennisRatingModel:
    """Ratings and the neighbour table, built from history before a cut.

    ``scoped`` (epochs.TENNIS_SCOPED_TABLE_FROM_UTC, off): the neighbours are
    read from the match's (tier, gender) cell, else its tier's, else the
    pooled table - whichever is the first to hold ``SCOPED_MIN_TABLE``
    outcomes. Off, the model is the pooled one, byte for byte."""

    def __init__(
        self,
        book: RatingBook,
        coefficients: Mapping[str, Sequence[float]],
        table: list[Outcome],
        names: Sequence[str] = FEATURES,
        scoped: bool = False,
    ) -> None:
        self.book = book
        self.scoped = scoped
        self._cells: dict[tuple[str, bool | None], _Cell] = {}
        self.coefficients = coefficients
        self.names = tuple(names)
        self._table = sorted(table, key=lambda o: o.p)
        self._keys = [o.p for o in self._table]
        # The same table without match-tiebreak deciders, for the tiers that
        # never play one (see Outcome.match_tiebreak).
        self._full_third = [o for o in self._table if not o.match_tiebreak]
        self._full_keys = [o.p for o in self._full_third]
        if scoped:
            for o in self._table:  # sorted by p: the cells come out sorted
                self._cell_add(o)

    @property
    def table_size(self) -> int:
        return len(self._table)

    def insert(self, o: Outcome) -> None:
        """One more row of the neighbour table, where ``sorted`` would put it
        (after its equals), so a table grown one match at a time is the table
        ``build_model`` builds in one go (AsOfRating)."""
        i = bisect.bisect_right(self._keys, o.p)
        self._keys.insert(i, o.p)
        self._table.insert(i, o)
        if not o.match_tiebreak:
            j = bisect.bisect_right(self._full_keys, o.p)
            self._full_keys.insert(j, o.p)
            self._full_third.insert(j, o)
        if self.scoped:
            self._cell_add(o, in_order=False)

    def _cell_add(self, o: Outcome, in_order: bool = True) -> None:
        """File an outcome under its tier and its (tier, gender). The tiers
        that never play a match tiebreak never hold one (as _full_third)."""
        if o.match_tiebreak and o.tier != "ITF":
            return
        for key in ((o.tier, o.female), (o.tier, None)):
            cell = self._cells.setdefault(key, _Cell())
            if in_order:
                cell.rows.append(o)
                cell.keys.append(o.p)
            else:
                cell.insert(o)

    def _scoped_cell(self, tier: str, female: bool) -> tuple[str, _Cell] | None:
        for scope, key in (("tier_gender", (tier, female)), ("tier", (tier, None))):
            cell = self._cells.get(key)
            if cell is not None and len(cell.rows) >= SCOPED_MIN_TABLE:
                return scope, cell
        return None

    def _neighbours(
        self, p: float, full_third_set: bool = False
    ) -> tuple[Outcome, ...]:
        table, keys = (
            (self._full_third, self._full_keys) if full_third_set
            else (self._table, self._keys))
        return _window(table, keys, p)

    def forecast(
        self,
        home_id: int,
        away_id: int,
        category_name: str,
        ground_type: str | None,
        kickoff: datetime,
    ) -> MatchForecast | None:
        rh, ra = self.book.rated(home_id), self.book.rated(away_id)
        if rh < MIN_RATED or ra < MIN_RATED:
            return None
        tier = tier_group(category_name)
        coefficients = self.coefficients.get(tier)
        if coefficients is None:
            return None
        full_third = tier != "ITF"
        feats = self.book.features(
            home_id, away_id, surface_family(ground_type), int(kickoff.timestamp())
        )
        p_home = calibrated_p(coefficients, feats, self.names)
        if self.scoped:
            found = self._scoped_cell(tier, self.book.female.get(home_id, False))
            if found is not None:
                scope, cell = found
                return MatchForecast(
                    p_home=p_home,
                    neighbours_home=_window(cell.rows, cell.keys, p_home),
                    neighbours_away=_window(cell.rows, cell.keys, 1.0 - p_home),
                    rated_home=rh,
                    rated_away=ra,
                    table_scope=scope,
                )
        return MatchForecast(
            p_home=p_home,
            neighbours_home=self._neighbours(p_home, full_third),
            neighbours_away=self._neighbours(1.0 - p_home, full_third),
            rated_home=rh,
            rated_away=ra,
        )


def replay(
    history: Iterable[TennisResult],
    cut_ts: int,
    tier_start: Mapping[str, float] | None = None,
) -> tuple[RatingBook, list[tuple[TennisResult, dict[str, float]]]]:
    """Run the ratings over every match before ``cut_ts``; return the book and
    each rated match with the features it had BEFORE it was played."""
    book = RatingBook(tier_start)
    rated: list[tuple[TennisResult, dict[str, float]]] = []
    for r in history:
        if r.ts >= cut_ts:
            break
        if (
            r.completed
            and book.rated(r.home_id) >= MIN_RATED
            and book.rated(r.away_id) >= MIN_RATED
        ):
            rated.append((r, book.features(r.home_id, r.away_id, r.surface, r.ts)))
        book.update(r)
    return book, rated


def fit_tier_start(history: Iterable[TennisResult], cut_ts: int) -> dict[str, float]:
    """The V5 start offsets: the mean production Elo (once a player has >= 30
    completed matches) of the players who first appear in each tier, minus the
    mean over every such player - from matches before ``cut_ts`` only
    (scripts/sofa/measure_tennis_calibration.tier_init_offsets). A tier with
    no such player starts at 0."""
    book = RatingBook()
    first: dict[int, str] = {}
    for r in history:
        if r.ts >= cut_ts:
            break
        first.setdefault(r.home_id, r.tier)
        first.setdefault(r.away_id, r.tier)
        book.update(r)
    by: dict[str, list[float]] = {t: [] for t in TIERS}
    for pid, tier in first.items():
        if book.n[pid] >= 30:
            by[tier].append(book.overall[pid])
    every = [x for v in by.values() for x in v]
    if not every:
        return {t: 0.0 for t in TIERS}
    mean_all = sum(every) / len(every)
    return {t: (sum(v) / len(v) - mean_all) if v else 0.0 for t, v in by.items()}


def best_of(r: TennisResult) -> int | None:
    """The format of a completed match from its own set score, the rule of
    ``metrics.infer_best_of``: the winner's sets 3 -> best of five, 2 -> best
    of three, else None (unknown, never guessed). A match tiebreak counts as
    the set it decided."""
    home_sets = sum(1 for h, a in r.sets if h > a)
    away_sets = sum(1 for h, a in r.sets if a > h)
    won = max(home_sets, away_sets)
    return 5 if won == 3 else 3 if won == 2 else None


def fit_coefficients(
    rated: Sequence[tuple[TennisResult, Mapping[str, float]]],
    names: Sequence[str] = FEATURES,
    legacy_set_filter: bool = False,
) -> dict[str, dict[str, Any]]:
    """One logistic calibration per tier group, with the evidence it came from.

    The calibration is fitted on best-of-three matches only (``best_of`` 3).
    Review 2026-10-27 (T-BO5): the old filter ``len(r.sets) <= 3`` - kept
    for measurement as ``legacy_set_filter`` - dropped a best-of-five match
    by its outcome: a 3-0 stayed in, a 3-1 / 3-2 went out, so the Grand Slam
    favourites the fit saw won 78% where every best-of-five favourite won 63%
    (selection on the dependent variable)."""
    out: dict[str, dict[str, Any]] = {}
    by_tier: dict[str, list[tuple[TennisResult, Mapping[str, float]]]] = (
        defaultdict(list)
    )
    for r, f in rated:
        keep = len(r.sets) <= 3 if legacy_set_filter else best_of(r) == 3
        if keep:
            by_tier[r.tier].append((r, f))
    for tier, rows in sorted(by_tier.items()):
        xs = [[f[name] for name in names] for _, f in rows]
        ys = [1.0 if r.home_won else 0.0 for r, _ in rows]
        out[tier] = {"coefficients": fit_logistic(xs, ys), "n": len(rows)}
    return out


_DATED_CONFIG = re.compile(r"^tennis_rating\.next\.(\d{4}-\d{2}-\d{2})\.json$")


def params_path_for(
    date: str, at: datetime | None = None, config_dir: Path | None = None
) -> Path:
    """The calibration file a day's SHEET reads: the staged
    ``tennis_rating.next.<YYYY-MM-DD>.json`` with the latest
    ``effective_from`` at or before ``date`` whose day has begun on the clock
    ``at`` (default now; a 10-28 sheet built on 10-27 still reads the
    installed file), else the installed ``tennis_rating.json`` - the rule of
    ``player_model.params_path_for``. A staged file whose ``effective_from``
    disagrees with its name raises."""
    from bet.sofa import timeutil

    main = (config_dir / DEFAULT_CONFIG.name) if config_dir else config_path(
        DEFAULT_CONFIG.name)
    clock = (at or timeutil.now()).astimezone(UTC).strftime("%Y-%m-%d")
    best: tuple[str, Path] | None = None
    for path in sorted(main.parent.glob("tennis_rating.next.*.json")):
        named = _DATED_CONFIG.match(path.name)
        if not named:
            continue
        eff = json.loads(path.read_text(encoding="utf-8")).get("effective_from")
        if eff != named.group(1):
            raise ValueError(
                f"{path.name}: effective_from {eff!r} disagrees with the file name")
        if date >= eff and clock >= eff and (best is None or eff > best[0]):
            best = (eff, path)
    return best[1] if best else main


def load_coefficients(
    path: Path = DEFAULT_CONFIG,
) -> tuple[dict[str, list[float]], dict[str, Any]] | None:
    """(coefficients by tier group, metadata) or None if never fitted."""
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    # The config is applied by name, so it may name any subset of FEATURES -
    # but a name the book cannot compute, a repeated name, or a coefficient
    # count that does not match would put a weight on the wrong column
    # without a word.
    names = data.get("features")
    if (
        not isinstance(names, list)
        or not names
        or len(set(names)) != len(names)
        or any(name not in ALL_FEATURES for name in names)
    ):
        raise ValueError(
            f"{path}: features {names} not a subset of {list(ALL_FEATURES)}")
    coefficients = {
        tier: [float(c) for c in entry["coefficients"]]
        for tier, entry in data["tiers"].items()
    }
    for tier, c in coefficients.items():
        if len(c) != len(names) + 1:
            raise ValueError(
                f"{path}: tier {tier} has {len(c)} coefficients "
                f"for {len(names)} features"
            )
    return coefficients, {k: v for k, v in data.items() if k != "tiers"}


def check_start(names: Sequence[str], tier_start: Mapping[str, float] | None) -> None:
    """A config that names ``lp_t`` cannot be priced without ``tier_start``."""
    if TIER_START_FEATURE in names and tier_start is None:
        raise ValueError(
            f"features name {TIER_START_FEATURE} but no tier_start was given "
            "(the V5 config goes live with epochs.TENNIS_SCOPED_TABLE_FROM_UTC)")


def start_for_rule(
    names: Sequence[str], tier_start: Mapping[str, float] | None, scoped: bool
) -> Mapping[str, float] | None:
    """The ``tier_start`` a rule passes to the book. Scoped: the config's, as
    it is. Pooled (old rule): none, unless the features name ``lp_t`` - a V5
    config staged while the switch is off still loads and prices the pooled
    table with the coefficients it was fitted with (they read ``lp_t``); a
    config without ``lp_t`` never sees its ``tier_start`` (output unchanged).
    ``lp_t`` without ``tier_start`` still raises in ``check_start``."""
    if scoped or TIER_START_FEATURE in names:
        return tier_start
    return None


def build_model(
    history: Sequence[TennisResult],
    coefficients: Mapping[str, Sequence[float]],
    cut_ts: int,
    names: Sequence[str] = FEATURES,
    scoped: bool = False,
    tier_start: Mapping[str, float] | None = None,
) -> TennisRatingModel:
    """Ratings before the cut and the neighbour table from rated matches.
    ``names`` is the feature list the coefficients were fitted on; ``scoped``
    and ``tier_start`` are epochs.TENNIS_SCOPED_TABLE (off: both None / False
    and the model is the pooled one, as before)."""
    check_start(names, tier_start)
    book, rated = replay(history, cut_ts, tier_start)
    table: list[Outcome] = []
    for r, feats in rated:
        c = coefficients.get(r.tier)
        if c is None:
            continue
        table.extend(_outcomes(r, calibrated_p(c, feats, names)))
    return TennisRatingModel(book, coefficients, table, names, scoped)


class AsOfRating:
    """``build_model(history, coefficients, cut_ts)`` for every cut of a
    replay, one match at a time: the book and the neighbour table grow as the
    cut advances and a model at a cut sees only matches that started before it
    - the same ratings, the same table, the same neighbours as the sheet
    builds on the day (pinned by tests/sofa/test_replay_tennis_rating.py).

    ``history`` is ``load_history``'s list (time order); the cuts asked for
    must not decrease. The coefficients are the live config's: fitted on a
    history that includes the replayed matches (8 parameters a tier), the one
    look-ahead this replay keeps - see calibrate_from_cache.
    """

    def __init__(
        self,
        history: Sequence[TennisResult],
        coefficients: Mapping[str, Sequence[float]],
        names: Sequence[str] = FEATURES,
        scoped: bool = False,
        tier_start: Mapping[str, float] | None = None,
    ) -> None:
        check_start(names, tier_start)
        self._history = history
        self._next = 0
        self._cut = 0
        self._coefficients = coefficients
        self._names = tuple(names)
        self.book = RatingBook(tier_start)
        self.model = TennisRatingModel(self.book, coefficients, [], names, scoped)

    def model_at(self, cut_ts: int) -> TennisRatingModel:
        if cut_ts < self._cut:
            raise ValueError(f"cut {cut_ts} is before the last cut {self._cut}")
        self._cut = cut_ts
        history = self._history
        while self._next < len(history) and history[self._next].ts < cut_ts:
            self._add(history[self._next])
            self._next += 1
        return self.model

    def _add(self, r: TennisResult) -> None:
        book = self.book
        if (
            r.completed
            and book.rated(r.home_id) >= MIN_RATED
            and book.rated(r.away_id) >= MIN_RATED
        ):
            c = self._coefficients.get(r.tier)
            if c is not None:
                feats = book.features(r.home_id, r.away_id, r.surface, r.ts)
                for o in _outcomes(r, calibrated_p(c, feats, self._names)):
                    self.model.insert(o)
        book.update(r)
