"""Tennis games_total / games_won_for with the deciding set counted in the
format of the match being priced (epochs.TENNIS_GAMES_DECIDER_FORMAT).

Why. SHEET counted a deciding set as it was played: a 10-point match
tiebreak (ITF qualifying, part of the UTR / ITF draws) as one game
(``tennis_score.set_games``), a full third set as its 7-13 games. A sample of
an ITF main-draw match mixed qualifying three-setters (one game) with
main-draw ones (~9.4 games), the static tier prior
(config/sofa_tennis_tier_baselines.json) mixed the two populations too, and
so did the rating's neighbours: the main-draw centre came out low, the
qualifying centre high (docs/sofa/evidence/statystyka_2026-12-04/
tennis_games.md, section 1).

What it does (arms A2Rs for games_total, Rs for games_won_for of that
measurement, reproduced here):

  * q = the as-of chance that the TARGET match's decider is a match
    tiebreak - rule AM of docs/sofa/evidence/statystyka_2026-12-04/
    tennis_itf.md: q = (key_mtb + 2 q_pool) / (key_n + 2), key = (unique
    tournament, qualifying), q_pool = the match-tiebreak share of the
    (tier, gender, qualifying) pool (0 while empty); counted over the
    rating history's completed best-of-three three-setters strictly before
    the day (``GamesDeciderBook``);
  * the sample (games_total only): each observation's deciding set
    recounted as ``(1 - q) x full + q x (base + 1)``, ``full`` = its own
    third set, or for a match tiebreak the as-of mean full deciding set of
    the target's (tier, gender) (``e_full``, 9.6 with no history);
  * the static tier prior: ``+ (1 - q) p_mtb (g3 - 1) - q p_full (g3 - 1)``
    from the prior's own population (PRIOR_POPULATION);
  * the rating's neighbours (tennis_rating.MatchForecast.read,
    ``decider_values``): games_total and games_won_for only.

A hard flag (A0's format instead of q) failed for games_won_for (ITF women
+0.063 log score) - only the soft mixture is coded. Nothing here reads a
price; nothing here imports tennis_point_model (tests/sofa/
test_tennis_point_model.py holds who may).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from bet.sofa.contracts import Observation
from bet.sofa.epochs import TENNIS_GAMES_DECIDER_MARKETS
from bet.sofa.tennis_rating import (
    FULL_DECIDER_SCORES,
    TennisResult,
    is_qualifying,
    tier_group,
)

# The markets the rule moves (the row marker goes on every tennis row of
# them); the sample and the prior are recounted for games_total only.
MARKETS = TENNIS_GAMES_DECIDER_MARKETS
SAMPLE_MARKETS = frozenset({"games_total"})
NOTE = "TENNIS_GAMES_DECIDER"
# Rule AM's pseudo-count of the pool share (tennis_itf.md, not tuned).
POOL_PSEUDO = 2.0
# The full deciding set's games when the (tier, gender) has no full decider
# yet (data/stat_2026-12-04/tennis_games/common.py e_full).
E_FULL_DEFAULT = 9.6
_FULL_TOTALS = tuple(a + b for a, b in FULL_DECIDER_SCORES)
_FULL_INDEX = {s: i for i, s in enumerate(FULL_DECIDER_SCORES)}

# The static tier prior's own population (config/sofa_tennis_tier_baselines.
# json games_total, fitted 2026-10-03): per prior key (tennis_prior.tier_key)
# the completed best-of-three matches before 2026-10-03 22:00Z with a known
# category (n), of them decided by a match tiebreak (mtb) and by a full third
# set (full), and the full third sets' summed games (g3_sum) - what the
# static mean mixes. fitted_from: data/stat_2026-12-04/tennis_games/common.py
# prior_adjust_table() on data/stat_2026-12-04/sports_models/tennis/
# history.pkl (tennis_rating.load_history(score_winner=True), 283,668
# results) and meta.pkl (sofa_listed_event category / groundType), run
# 2026-12-04. (n, mtb, full, g3_sum)
PRIOR_POPULATION: Mapping[str, tuple[int, int, int, int]] = {
    "tennis:M:CH:clay": (12400, 0, 4125, 39196),
    "tennis:M:CH:grass": (607, 0, 225, 2185),
    "tennis:M:CH:hard": (12192, 0, 4025, 39003),
    "tennis:M:ITF:clay": (44535, 4404, 7358, 68388),
    "tennis:M:ITF:grass": (746, 40, 173, 1678),
    "tennis:M:ITF:hard": (65611, 4670, 12153, 113731),
    "tennis:M:TOUR:clay": (2533, 9, 911, 8884),
    "tennis:M:TOUR:grass": (894, 0, 325, 3333),
    "tennis:M:TOUR:hard": (6499, 65, 2068, 20442),
    "tennis:W:CH:clay": (2825, 0, 922, 8623),
    "tennis:W:CH:grass": (280, 0, 96, 886),
    "tennis:W:CH:hard": (1725, 0, 551, 5142),
    "tennis:W:ITF:clay": (36449, 2370, 6882, 62801),
    "tennis:W:ITF:grass": (449, 38, 66, 592),
    "tennis:W:ITF:hard": (55956, 2849, 11215, 102424),
    "tennis:W:TOUR:clay": (2268, 0, 734, 6777),
    "tennis:W:TOUR:grass": (1310, 0, 475, 4603),
    "tennis:W:TOUR:hard": (6980, 0, 2219, 20761),
}


def prior_shift(key: str | None, q: float) -> float | None:
    """The static tier prior's move for a target whose decider is a match
    tiebreak with chance ``q``: its population's match tiebreaks counted as
    full sets with weight 1 - q, its full third sets as one game with weight
    q - ``(1 - q) p_mtb (g3 - 1) - q p_full (g3 - 1)``. None for a key
    outside PRIOR_POPULATION (the prior is then read as before)."""
    pop = PRIOR_POPULATION.get(key) if key is not None else None
    if pop is None:
        return None
    n, mtb, full, g3_sum = pop
    p_mtb, p_full = mtb / n, full / n
    g3 = g3_sum / full if full else E_FULL_DEFAULT
    return (1 - q) * p_mtb * (g3 - 1) - q * p_full * (g3 - 1)


def _home_sets(sets: Sequence[tuple[int, int]]) -> int:
    return sum(1 for a, b in sets if a > b)


def best_of_three_split(
    sets: Sequence[tuple[int, int]],
) -> tuple[int, int] | None:
    """(games of sets one and two, decider code) of a best-of-three score:
    code 0 = two sets, 1 = a match tiebreak (set_games' 1-0), else the full
    third set's games. None for anything else (best of five, a partial
    score)."""
    if len(sets) not in (2, 3):
        return None
    won = _home_sets(sets)
    if max(won, len(sets) - won) != 2:
        return None
    base = sets[0][0] + sets[0][1] + sets[1][0] + sets[1][1]
    if len(sets) == 2:
        return base, 0
    third = sets[2]
    if sorted(third) == [0, 1]:
        return base, 1
    return base, third[0] + third[1]


@dataclass
class GamesDeciderBook:
    """As-of counts over the history's completed best-of-three three-setters
    (data/stat_2026-12-04/tennis_games/qsoft.py, wf.py): per (unique
    tournament, qualifying) key and per (tier, female, qualifying) pool the
    three-setters and the match-tiebreak deciders among them; per (tier,
    female) the full deciding-set scores (FULL_DECIDER_SCORES, winner's
    games first)."""

    key_n: dict[tuple[int, bool], int] = field(default_factory=dict)
    key_mtb: dict[tuple[int, bool], int] = field(default_factory=dict)
    pool_n: dict[tuple[str, bool, bool], int] = field(default_factory=dict)
    pool_mtb: dict[tuple[str, bool, bool], int] = field(default_factory=dict)
    full_scores: dict[tuple[str, bool], list[int]] = field(default_factory=dict)

    def update(self, r: TennisResult) -> None:
        if not r.completed or len(r.sets) != 3:
            return
        split = best_of_three_split(r.sets)
        if split is None:
            return
        mtb = split[1] == 1
        pool = (r.tier, r.female, r.qualifying)
        self.pool_n[pool] = self.pool_n.get(pool, 0) + 1
        self.pool_mtb[pool] = self.pool_mtb.get(pool, 0) + mtb
        if r.tournament is not None:
            key = (r.tournament, r.qualifying)
            self.key_n[key] = self.key_n.get(key, 0) + 1
            self.key_mtb[key] = self.key_mtb.get(key, 0) + mtb
        if not mtb:
            third = r.sets[2]
            i = _FULL_INDEX.get((max(third), min(third)))
            if i is not None:
                counts = self.full_scores.setdefault(
                    (r.tier, r.female), [0] * len(FULL_DECIDER_SCORES))
                counts[i] += 1

    def q(self, tournament: int | None, qualifying: bool, tier: str,
          female: bool) -> tuple[float, int, int]:
        """(q, key three-setters, pool three-setters) for a target."""
        pool = (tier, female, qualifying)
        pool_n = self.pool_n.get(pool, 0)
        q_pool = self.pool_mtb.get(pool, 0) / pool_n if pool_n else 0.0
        key_n = key_mtb = 0
        if tournament is not None:
            key = (tournament, qualifying)
            key_n, key_mtb = self.key_n.get(key, 0), self.key_mtb.get(key, 0)
        return ((key_mtb + POOL_PSEUDO * q_pool) / (key_n + POOL_PSEUDO),
                key_n, pool_n)

    def full_counts(self, tier: str, female: bool) -> tuple[int, ...]:
        return tuple(self.full_scores.get(
            (tier, female), [0] * len(FULL_DECIDER_SCORES)))


def full_weights(counts: Sequence[int]) -> tuple[float, ...]:
    """The full deciding-set score shares (uniform with no history)."""
    total = sum(counts)
    if total <= 0:
        return tuple(1.0 / len(FULL_DECIDER_SCORES)
                     for _ in FULL_DECIDER_SCORES)
    return tuple(c / total for c in counts)


def e_full(counts: Sequence[int]) -> float:
    """The mean games of a full deciding set (E_FULL_DEFAULT with none)."""
    total = sum(counts)
    if total <= 0:
        return E_FULL_DEFAULT
    return sum(c * g for c, g in zip(counts, _FULL_TOTALS, strict=True)) / total


@dataclass(frozen=True)
class Recount:
    """A games_total sample with its deciders recounted: the values (in the
    sample's order), how many three-setters were recounted, and how many
    observations the history could not split (kept as played)."""

    values: list[float]
    recounted: int
    unknown: int


@dataclass(frozen=True)
class FixtureDecider:
    """The rule's view of one fixture: q, its evidence, the full deciding-set
    score weights and mean of the fixture's (tier, gender), and the history's
    best-of-three splits for the sample recount."""

    q: float
    key_n: int
    pool_n: int
    qualifying: bool
    full_weights: tuple[float, ...]
    e_full: float
    splits: Mapping[int, tuple[int, int, int]] = field(
        default_factory=dict, repr=False)

    def value(self, base: int, decider: int) -> float:
        """One past match's games total in the target's format."""
        if decider == 0:
            return float(base)
        full = base + (self.e_full if decider == 1 else decider)
        return (1 - self.q) * full + self.q * (base + 1)

    def recount(self, obs: Sequence[Observation]) -> Recount:
        """The sample's games totals in the target's format, by each
        observation's event id in the history; an observation the history
        does not split (absent, or its total disagreeing with the history's
        score) keeps its value."""
        return self.recount_values([(o.sofascore_event_id, o.value) for o in obs])

    def recount_values(self, pairs: Sequence[tuple[int, float]]) -> Recount:
        """recount on ``(event id, value)`` pairs - the one rule, shared by
        SHEET (recount) and the cache replay (calibrate_from_cache
        --tennis-games-decider), whose samples are values."""
        values: list[float] = []
        recounted = unknown = 0
        for event_id, value in pairs:
            split = self.splits.get(event_id)
            if split is None or split[2] != value:
                unknown += 1
                values.append(value)
                continue
            base, decider, _ = split
            if decider:
                recounted += 1
            values.append(self.value(base, decider))
        return Recount(values, recounted, unknown)

    def prior(self, prior: float, key: str | None) -> float | None:
        """The static tier prior recounted (prior_shift); None outside
        PRIOR_POPULATION."""
        shift = prior_shift(key, self.q)
        return None if shift is None else prior + shift

    def describe(self) -> str:
        return (f"q {self.q:.3f} that the deciding set is a match tiebreak "
                f"(key {self.key_n} three-setters of the tournament's "
                f"{'qualifying' if self.qualifying else 'main draw'}, pool "
                f"{self.pool_n}), full decider {self.e_full:.2f} games")


@dataclass
class GamesDecider:
    """The book as of the day's cut, the history's best-of-three splits and
    each player's gender as the newest history match records it."""

    book: GamesDeciderBook
    splits: dict[int, tuple[int, int, int]]
    female_of: dict[int, bool]

    def for_fixture(
        self, *, home_id: int | None, away_id: int | None,
        category_name: str | None, competition_id: int | None,
        round_name: str | None, competition_name: str | None,
    ) -> FixtureDecider:
        """q and the score weights for one fixture: its unique tournament
        (02_fixtures competition_id), qualifying round (is_qualifying on
        round_name / competition_name), tier (tier_group of the category)
        and gender (either player's, as the history last saw them - the
        rule of tennis_point_sheet.fixture_match)."""
        qualifying = is_qualifying(round_name, competition_name)
        tier = tier_group(str(category_name or ""))
        female = bool((home_id is not None and self.female_of.get(home_id))
                      or (away_id is not None and self.female_of.get(away_id)))
        q, key_n, pool_n = self.book.q(
            competition_id if isinstance(competition_id, int) else None,
            qualifying, tier, female)
        counts = self.book.full_counts(tier, female)
        return FixtureDecider(q=q, key_n=key_n, pool_n=pool_n,
                              qualifying=qualifying,
                              full_weights=full_weights(counts),
                              e_full=e_full(counts), splits=self.splits)


def build(history: Iterable[TennisResult], cut_ts: int) -> GamesDecider:
    """The rule's state for a day: the book over the matches strictly before
    ``cut_ts`` (the day's 00:00Z, as the rating's), every completed
    best-of-three match's split (a past match's score is a fact whenever it
    was played - SAMPLES may hold a match of the morning) with its total, and
    each player's newest gender."""
    book = GamesDeciderBook()
    splits: dict[int, tuple[int, int, int]] = {}
    female_of: dict[int, bool] = {}
    for r in history:
        female_of[r.home_id] = r.female
        female_of[r.away_id] = r.female
        if not r.completed:
            continue
        split = best_of_three_split(r.sets)
        if split is not None:
            splits[r.event_id] = (split[0], split[1],
                                  sum(a + b for a, b in r.sets))
        if r.ts < cut_ts:
            book.update(r)
    return GamesDecider(book, splits, female_of)


class AsOfGamesDecider:
    """``build(history, cut_ts)`` for every cut of a replay, one match at a
    time (the cache replay, calibrate_from_cache --tennis-games-decider): the
    book grows as the cut advances and the decider at a cut holds exactly the
    matches ``build`` would count for it - the same order, the same counts.
    The splits and each player's newest gender are read once off the whole
    ``history``, as ``build`` reads them (a past match's score and a
    player's gender are facts, not outcomes of the target). ``history`` is
    tennis_rating.load_history's list (time order); the cuts asked for must
    not decrease."""

    def __init__(self, history: Sequence[TennisResult]) -> None:
        self._history = history
        self._next = 0
        self._cut: int | None = None
        # build() with a cut before every match: an empty book, every split
        self.decider = build(history, cut_ts=_BEFORE_EVERY_MATCH)

    def at(self, cut_ts: int) -> GamesDecider:
        if self._cut is not None and cut_ts < self._cut:
            raise ValueError(f"cut {cut_ts} is before the last cut {self._cut}")
        self._cut = cut_ts
        history, book = self._history, self.decider.book
        while self._next < len(history) and history[self._next].ts < cut_ts:
            book.update(history[self._next])
            self._next += 1
        return self.decider


# A cut no match starts before (unix seconds are non-negative).
_BEFORE_EVERY_MATCH = -(2 ** 62)
