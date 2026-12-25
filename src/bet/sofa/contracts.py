import re
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from bet.sofa.schedule import FixtureSchedule

Sport = Literal["football", "tennis"]
Direction = Literal["OVER", "UNDER"]
Readiness = Literal["READY", "PARTIAL", "BLOCKED"]


class GapReason(StrEnum):
    NO_ENTITY_FOUND = "NO_ENTITY_FOUND"
    AMBIGUOUS_ENTITY = "AMBIGUOUS_ENTITY"
    NO_MATCHING_EVENT = "NO_MATCHING_EVENT"
    EVENT_NOT_FINISHED = "EVENT_NOT_FINISHED"
    NO_STATISTICS = "NO_STATISTICS"
    NO_INCIDENTS = "NO_INCIDENTS"
    STAT_KEY_ABSENT = "STAT_KEY_ABSENT"
    ALL_ZERO_SAMPLE = "ALL_ZERO_SAMPLE"
    OUTSIDE_MODEL_RESOLUTION = "OUTSIDE_MODEL_RESOLUTION"
    INTERNAL_INCONSISTENT = "INTERNAL_INCONSISTENT"
    # One Sofascore entity id carrying two squads (2026-10-01): a side that
    # "played" twice within a day. Its sample describes nobody, so it is empty.
    ENTITY_CONFLICT = "ENTITY_CONFLICT"
    # A club's second squad filed under the first team's id (2026-10-02,
    # reserve_squads): its matches are out of the first team's sample, or the
    # side is empty when the fixture itself is the second squad's.
    RESERVE_SQUAD = "RESERVE_SQUAD"
    # A full-match 0-0 the same payload shows was not counted (2026-10-03,
    # metrics.zero_pair_not_recorded): not an observation, and not a grade.
    ZERO_NOT_RECORDED = "ZERO_NOT_RECORDED"
    # An incident list that is no card record (2026-10-04, metrics.
    # cards_not_recorded): a goals-and-dismissals feed - no substitution, no
    # yellow - read as card points would count the red cards only.
    CARDS_NOT_RECORDED = "CARDS_NOT_RECORDED"
    THIN_SAMPLE = "THIN_SAMPLE"
    # A rating-only market (D2, the tennis match winner) on a fixture the
    # rating gives no forecast for (best of five, a player under MIN_RATED).
    NOT_RATED = "NOT_RATED"
    # A tennis market whose range depends on the match format (sets_total)
    # on a fixture not known to be best of three (2026-10-14): its curve is
    # fitted on best-of-three matches only (calibrate_from_cache.set_values),
    # and an unknown format would be read as best of three.
    BEST_OF_FIVE_NOT_MODELLED = "BEST_OF_FIVE_NOT_MODELLED"
    # A footballer shot-detail row (epochs.SHOT_DETAIL_MARKETS) while the
    # operator has not installed config/sofa_shot_detail.json, or a fitted
    # file without the metric: no estimator, no row.
    NO_SHOT_DETAIL_FIT = "NO_SHOT_DETAIL_FIT"
    SURFACE_UNKNOWN = "SURFACE_UNKNOWN"
    NO_PRICE = "NO_PRICE"
    STALE_PRICE = "STALE_PRICE"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    CIRCUIT_OPEN = "CIRCUIT_OPEN"
    # epochs.FOOTBALL_CARD_HALVES (metrics.CARD_INCIDENT_SCOPES): a counted
    # card with no match time cannot be placed in a half; an incident list
    # that is no record of red cards / penalties (football_incidents).
    CARD_HALF_UNKNOWN = "CARD_HALF_UNKNOWN"
    INCIDENTS_UNREADABLE = "INCIDENTS_UNREADABLE"
    INCIDENTS_PARTIAL_FEED = "INCIDENTS_PARTIAL_FEED"


class BoardFixture(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    superbet_event_id: str
    sport: Sport
    match_name: str
    side_a: str
    side_b: str
    kickoff_utc: datetime
    # Superbet's own competition ids. It sends no competition *name* at all, so
    # these are the only handle the board has on "which competition is this"
    # before RESOLVE. Kept so the question "is this slate descending into
    # competitions with no data" can be answered from the artifact instead of
    # a live probe, and so BOARD can exclude by id (F12).
    tournament_id: int | None = None
    category_id: int | None = None


class RefereeRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str
    games: int
    yellow_cards: int
    red_cards: int
    yellow_red_cards: int


class Fixture(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sofascore_event_id: int
    superbet_event_ids: list[str]
    sport: Sport
    kickoff_utc: datetime
    home_name: str
    away_name: str
    home_entity_id: int
    away_entity_id: int
    competition_name: str
    competition_id: int
    season_id: int
    category_name: str
    identity: Literal["CONFIRMED", "FUZZY"]
    round_number: int | None
    round_name: str | None
    cup_round_type: int | None
    previous_leg_event_id: int | None
    venue_name: str | None
    referee: RefereeRecord | None
    ground_type: str | None
    # Sofascore's defaultPeriodCount. For tennis this is the real best-of
    # (3 or 5) and is worth having; for football it is the number of halves,
    # which is why the old name `best_of` said something untrue about every
    # football fixture in the artifact. Renamed rather than removed because the
    # tennis value is correct and becomes load-bearing at a Grand Slam.
    #
    # `has_xg` is gone. It read hasXg off a match that had not been played, so
    # it was False for the whole of the Bundesliga, and nothing consumed it —
    # the xG gate lives in metrics.py and asks the right question of each
    # historical match separately. A field that lies and nobody reads is a trap
    # for whoever reads it next.
    default_period_count: int | None
    # Superbet's own kickoff, and how far it is from Sofascore's.
    #
    # The two sources disagree by a whole timezone for ITF tournaments —
    # Sofascore appears to publish the tournament's local time as though it
    # were UTC, a signature confirmed on 12 of 12 cases where the city's offset
    # could be assigned. The error runs the wrong way: a finished match looks
    # upcoming. Superbet's clock is the one that decides whether a market is
    # open, because Superbet is who accepts the bet (F26).
    superbet_kickoff_utc: datetime | None = None
    kickoff_disagreement_h: float | None = None
    # Sofascore's status.type when RESOLVE read /event/{id} (K14, 2026-10-05):
    # "postponed" / "canceled" here refuses the fixture in a stats-only
    # CONFIDENCE as FIXTURE_NOT_AS_SCHEDULED. Absent before 10-05.
    sofascore_status: str | None = None
    # Both sides national teams (Sofascore's homeTeam/awayTeam `national`),
    # read by RESOLVE from 2026-10-06; None when the payload did not say
    # (older days). CONFIDENCE judges such a sample by count, not by age
    # (epochs.NATIONAL_SAMPLE_AGE_FROM_UTC).
    national_teams: bool | None = None
    # How RESOLVE matched a pair the opponent's name did not confirm:
    # "SEARCHED_ANCHOR:<MUTUAL|NAME|SHARED_WORD>" (resolve.searched_anchor_event,
    # epochs.FOOTBALL_SEARCHED_ANCHOR_FROM_UTC; identity is then FUZZY), or
    # "SQUAD_LEVEL_ALIAS:<board level>-><Sofascore level>"
    # (resolve.squad_level_alias_event, epochs.FOOTBALL_SQUAD_LEVEL_ALIAS_FROM_UTC;
    # FUZZY), or "SHORT_NAME:<BOTH|A|B>" (bet.sofa.short_name_search,
    # epochs.FOOTBALL_SHORT_NAME_SEARCH_FROM_UTC; FUZZY). None for every other
    # fixture. Added 2026-10-21 under extra="forbid": a long-lived reader started
    # before it (capture_closing --loop) must be restarted.
    match_rule: str | None = None


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sofascore_event_id: int
    match_date_utc: datetime
    opponent: str
    value: float
    # Minutes the subject was on the pitch, for a per-player observation only
    # (F54); None for every team and tennis metric, where it has no meaning.
    #
    # Carried because a substitute's twelve minutes and a starter's ninety are
    # not the same observation of the same quantity, and the sheet has no
    # other way to say so. It does not filter anything here — Superbet pays a
    # player market out on a cameo — but the row reports the profile so a
    # sample made of cameos cannot look like a sample made of starts.
    minutes: float | None = None
    competition_id: int | None
    season_id: int | None
    venue: Literal["home", "away"] | None
    # Audit 2026-10-13 B13: who the value was earned against and what that
    # opponent did of the same quantity in the same match (a side metric
    # "_for" only). A structure for the opponent / league-strength correction
    # of a sample (B15) and for gates on a corrected sample (A5); nothing
    # reads them to price yet. None in samples written before 2026-10-13.
    opponent_id: int | None = None
    against: float | None = None


class MetricSample(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    metric: str
    side_a: list[Observation]
    side_b: list[Observation]
    h2h: list[Observation]


class PlayerSample(BaseModel):
    """F54. One footballer's own history of one metric.

    A third axis, alongside `_total` and `_for`. It cannot be folded into
    MetricSample: that model's two buckets are the two *sides*, and a fixture
    carries as many player samples as Superbet quotes players — 47 on one
    2026-09-24 MLS fixture.

    `side` is which of the two squads the player was matched in, kept so a row
    can be checked against the side it claims without re-running the name
    match, and so a coupon can say whose player it is.

    `appearances` is len(observations) by construction, but `squad_matches` is
    not: it is how many of the side's sampled matches carried a squad list at
    all. The difference is the honest denominator for "he played 6 of the last
    10", and without it a six-match sample from a ten-match history is
    indistinguishable from a six-match sample from a six-match one.
    """

    model_config = ConfigDict(extra="forbid", strict=True)
    metric: str
    player: str
    matched_name: str
    side: Literal["side_a", "side_b"]
    squad_matches: int
    observations: list[Observation]
    # How `player` was found in the squads: "fuzzy" is players.match_player,
    # "tokens" its fallback players.match_player_by_tokens
    # (epochs.PLAYER_NAME_TOKENS_FROM_UTC). SETTLE grades a "tokens" sample
    # by `matched_name`, so it grades the person SAMPLES sampled.
    # "transliteration" / "inner_surname": the two fallbacks after "surname"
    # (epochs.FOOTBALL_PLAYER_COVERAGE_FROM_UTC); SETTLE grades them by
    # `matched_name` like "tokens". "slug": the last fallback, the squad
    # member whose Sofascore slug holds exactly the name's tokens
    # (epochs.PLAYER_SLUG_NAME_FROM_UTC), graded by `matched_name` too.
    match_rule: Literal[
        "fuzzy", "tokens", "surname", "transliteration", "inner_surname",
        "slug"
    ] = "fuzzy"
    # Which appearances the sample holds: "all" of them, or only his "starts"
    # (epochs.PLAYER_STARTS_ONLY_FROM_UTC) - Superbet voids the market of a
    # player who does not start, so the bet is conditional on the start.
    appearances: Literal["all", "starts"] = "all"
    # His position in the newest sampled match ("G" / "D" / "M" / "F"), which
    # the shot-detail estimator pools by (epochs.SHOT_DETAIL_MARKETS). Written
    # only on a shot-detail sample; absent from the artifact when None, so a
    # sample without it is byte-for-byte what it was.
    position: str | None = None
    # epochs.FOOTBALL_PLAYER_COVERAGE_FROM_UTC: the sample is his newest starts
    # (at most sample_n) in this many of the team's last matches, because the
    # last sample_n held fewer than min_sample of them
    # (samples._widen_thin_players). Absent from the artifact when None.
    wide_window: int | None = None

    @model_serializer(mode="wrap")
    def _drop_absent_position(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, Any]:
        out: dict[str, Any] = handler(self)
        if out.get("position") is None:
            out.pop("position", None)
        if out.get("wide_window") is None:
            out.pop("wide_window", None)
        return out


class GapEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    reason: GapReason
    metric: str
    detail: str


class FixtureSamples(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sofascore_event_id: int
    readiness: Readiness
    metrics: dict[str, MetricSample]
    gaps: list[GapEntry]
    # F54. Keyed "<metric>|<player as Superbet writes him>", which is exactly
    # the (market, subject) pair a rung carries, so SHEET looks a player rung
    # up without re-running the name match SAMPLES already did.
    players: dict[str, PlayerSample] = {}
    # bet.sofa.schedule (2026-10-04): make-up fixture, rest, congestion.
    # Absent on a fixture sampled before that day.
    schedule: FixtureSchedule | None = None
    # epochs.IDENTITY_GATE_MARKER when sampled with each internal identity
    # blocking only its own family (epochs.IDENTITY_GATE_PER_FAMILY); absent
    # (None) before - a rebuild re-samples such an open football fixture.
    identity_gate: str | None = None
    # epochs.FOOTBALL_SAMPLE_WINDOW (bet.sofa.sample_window): each widened
    # metric's observations OLDER than its sample, up to the window
    # (`sample_window` = epochs.FOOTBALL_SAMPLE_WINDOW when sampled under
    # it). Both absent (None, not written) when off - a rebuild re-samples
    # such an open football fixture.
    window_metrics: dict[str, MetricSample] | None = None
    sample_window: str | None = None
    # epochs.EXTRA_TIME_SAMPLES_MARKER when sampled with the extra-time
    # matches' 90-minute counts (epochs.EXTRA_TIME_SAMPLES_FROM_UTC); not
    # written when None - a rebuild re-samples such an open football fixture.
    extra_time_samples: str | None = None


class PricedRung(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    market: str
    subject: str
    line: float
    over_odds: float | None
    under_odds: float | None
    fetched_at_utc: datetime


class FixtureOffer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sofascore_event_id: int
    status: Literal["PRICED", "NO_PRICE"] | None = None
    rungs: list[PricedRung]
    unmapped_markets: list[str]
    # Where two Superbet listings of the same match quoted one rung
    # differently. Empty is the normal case; a non-empty list means the price
    # we used was chosen, not inherited from whichever listing came last (F27).
    price_collisions: list[str] = []
    # When a fetch first found Superbet reporting the match under way or over
    # (superbet.event_started). None = never seen started. A third start
    # signal beside the two clocks, which can both be late (2026-10-04).
    superbet_started_utc: datetime | None = None
    # Superbet's start time as the payload gave it at fetch (`utcDate`, the
    # earliest over the listings that still quote). RESOLVE froze the board's
    # clock in the morning; Superbet moves it, and an earlier move (six
    # fixtures on 2026-10-04, Seggerman - Tajima 08:00 -> 07:20) was invisible
    # to every kickoff gate. A third clock: the gates take the earliest.
    superbet_kickoff_seen_utc: datetime | None = None


class SheetRow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sofascore_event_id: int
    sport: Sport
    market: str
    subject: str
    line: float
    direction: Direction
    sample_size: int
    sample_mean: float
    sample_sd: float
    centre: float
    p_central: float
    market_p: float | None
    ladder_centre: float | None
    ladder_sigma: float | None
    p_bar: float
    bar_reason: str | None
    # F48. The calibration correction subtracted from p_central before the
    # price blend. Without it published, p_bar cannot be re-derived from this
    # row's own fields and audit_coupon reports an arithmetic failure — which
    # is exactly what happened the moment the correction stopped being dead
    # code. A row has to describe its own arithmetic.
    calibration_correction: float = 0.0
    # Age in days of the NEWEST observation behind this row, or None when the
    # sample carried no usable date. The coupon gates on it: until 2026-09-21
    # only the price had a freshness limit, so the day's highest-surplus
    # single rested on a sample whose most recent match was 105 days old, and
    # nothing said so. Staleness and surplus are not independent — a sample
    # that has stopped tracking a player disagrees with the current price more
    # often, and the coupon sorts on exactly that disagreement.
    sample_newest_days: int | None = None
    # The sample's own frequency at this rung (hits/n), for empirical-frequency
    # metrics only. A tennis row is priced 75% from the price at n=10
    # (p_empirical_shrunk_to_price), so p_central - market_p shows a quarter of
    # the disagreement MAX_DISAGREEMENT was measured on; both disagreement
    # gates read this instead. On 2026-09-23 all 13 printed tennis singles
    # passed the gate only because it read p_central.
    sample_frequency: float | None = None
    required_odds: float
    offered_odds: float | None
    edge: float | None
    surplus: float | None
    verdict: Literal["VALUE", "LEAN", "BELOW_BAR", "NO_PRICE", "BLOCKED"]
    notes: list[str]
    # bet.sofa.epochs: "stats_only" on a row built under the 2026-10-05 rule
    # (the price is not in p_central); absent on an older sheet.
    epoch: str | None = None
    # K11: the rating's own forecast (football_rating / tennis_rating), never
    # blended with the price and never calibrated - shown beside the
    # confidence, never a gate. Stats-only rows only.
    forecast_p: float | None = None
    forecast_source: str | None = None
    # bet.sofa.epochs.LINK_SHARED_LEAGUE: the rating linked pairs only through
    # a league both sides call home (epochs.link_shared_league); absent on a
    # sheet built under the old link rule. rebuild_plan re-runs SHEET when a
    # build's rule and the sheet's differ.
    link_rule: str | None = None
    # bet.sofa.epochs.COUNT_DISPERSION: football counts priced with the
    # dispersion fitted on the history (bet.sofa.count_dispersion); absent on a
    # sheet built under the sample variance. rebuild_plan re-runs SHEET when a
    # build's rule and the sheet's differ.
    dispersion_rule: str | None = None
    # bet.sofa.epochs.TENNIS_SCOPED_TABLE: a tennis row priced from the
    # neighbour table cut by tier x gender (and the V5 rating start); absent
    # on a sheet built from the pooled table. rebuild_plan re-runs SHEET when
    # a build's rule and the sheet's differ.
    tennis_table_rule: str | None = None
    # bet.sofa.epochs.CARDS_CORRELATION: the cards joints' sides correlated at
    # the measured residual instead of independent; absent on a sheet built
    # without it. rebuild_plan re-runs SHEET when a build's rule and the
    # sheet's differ.
    cards_rule: str | None = None
    # bet.sofa.epochs.PER_MARKET_K: the football centres shrunk with the K of
    # their own market (bet.sofa.per_market_k); absent on a sheet built with
    # the sport's K. rebuild_plan re-runs SHEET when the rules differ.
    k_rule: str | None = None
    # bet.sofa.epochs.SAMPLE_OPPONENT_CORRECTION (audit 2026-10-13 B15 / A5):
    # the football sample rescaled to a neutral opponent and to today's
    # league domain (bet.sofa.opponent_correction) before the centre, and the
    # values the shape gates and MODEL_ABOVE_OWN_SAMPLE read in CONFIDENCE.
    # Absent on a sheet built from the raw sample; rebuild_plan re-runs SHEET
    # when the rules differ.
    opponent_rule: str | None = None
    corrected_sample: list[float] | None = None
    # bet.sofa.epochs.FOOTBALL_SAMPLE_WINDOW: the window the centre's sample
    # part was read from (bet.sofa.sample_window.rule: family, n_used, n_eff,
    # half_life, k, w, window_mean); the row's sample_* fields and
    # corrected_sample stay the newest-10 sample. Absent when off.
    sample_window_rule: dict[str, Any] | None = None
    # The audit 2026-10-13 switches (bet.sofa.epochs *_MARKER): the rule's
    # name on a football (tennis) row priced with GAME_STATE /
    # FOOTBALL_RATED_SCOPE / FOOTBALL_VENUE_PRIOR / SEASON_PHASE /
    # FOOTBALL_RATING_WEIGHT (TENNIS_SET_RATING_PRICES) on; absent when off.
    # rebuild_plan re-runs SHEET when the rules differ.
    game_state_rule: str | None = None
    rated_scope_rule: str | None = None
    venue_prior_rule: str | None = None
    season_phase_rule: str | None = None
    rating_weight_rule: str | None = None
    tennis_set_rule: str | None = None
    # bet.sofa.epochs.TENNIS_ACES_OPPONENT: the rule's name on every tennis
    # row of a sheet whose aces centres read the returner's factor
    # (bet.sofa.tennis_aces_opponent); absent when off.
    tennis_aces_rule: str | None = None
    # bet.sofa.epochs.TENNIS_POINT_MODEL: the rule's name on every tennis row
    # of a sheet whose per-set games / serve-count rows are priced by the
    # bottom-up point model (bet.sofa.tennis_point_sheet); absent when off.
    tennis_point_model_rule: str | None = None
    # bet.sofa.epochs.TENNIS_HANDICAP_POINT_MODEL: the rule's name on every
    # tennis row of a sheet whose per-set games handicap rows are priced by
    # the point model (bet.sofa.tennis_point_sheet); absent when off.
    tennis_handicap_point_model_rule: str | None = None
    # bet.sofa.epochs.TENNIS_ITF_DECIDER: the rule's name on every tennis row
    # of a sheet whose point model read the decider book by tournament and
    # qualifying round (tennis_point_model.DeciderBook.by_round); absent when
    # off.
    tennis_decider_rule: str | None = None
    # bet.sofa.epochs.TENNIS_GAMES_DECIDER_FORMAT: the rule's name on every
    # tennis games_total / games_won_for row of a sheet priced with each
    # deciding set counted in the fixture's format (bet.sofa.
    # tennis_games_decider); absent when off.
    tennis_games_decider_rule: str | None = None
    # bet.sofa.epochs.PLAYER_CENTRE_SHRINK: the rule's name on every football
    # row of a listed player market (epochs.PLAYER_CENTRE_SHRINK_MARKETS) of
    # a sheet whose centre was shrunk toward the market's pool (bet.sofa.
    # player_centre_shrink); absent when off.
    player_shrink_rule: str | None = None
    # bet.sofa.epochs.DERIVED_MARGINAL_CENTRES_V2: the rule's name on every
    # football joint row (both_over_ / most_ / handicap_) of shots_for,
    # fouls_for, offsides_for of a sheet whose joints read the sides'
    # marginal centres (epochs.DERIVED_MARGINAL_CENTRES_V2_METRICS); absent
    # when off.
    joint_centres_rule: str | None = None
    # bet.sofa.epochs.FOOTBALL_SIM: the rule's name on every football row of
    # a sheet whose path-market rows (HT/FT, half results, ...) are priced by
    # the minute-by-minute simulator (bet.sofa.football_sim_sheet); absent
    # when off.
    football_sim_rule: str | None = None
    # bet.sofa.epochs.FOOTBALL_CORNER_COMBOS / TENNIS_AFTER_GAMES: the rule's
    # name on every football / tennis row of a sheet that also prices
    # Superbet's goals-and-corners statements (bet.sofa.
    # football_corner_combos) / the lead after N games (bet.sofa.
    # tennis_after_games); absent when off.
    football_corner_combo_rule: str | None = None
    tennis_after_games_rule: str | None = None
    # bet.sofa.epochs.SCHEDULE_TERM: the rule's name on every football row of
    # a sheet whose path (ii) rows read the schedule term on the pure rating
    # goals centres (bet.sofa.schedule_term); on such a row (and on the
    # simulator's excluded floor keys, status EXCLUDED_FLOOR) the term
    # (status, t_home / t_away, both sides' features) and, on a corrected row,
    # its p without the term (the inverted shadow); all absent when off.
    schedule_term_rule: str | None = None
    schedule_term: dict[str, Any] | None = None
    p_central_no_schedule_term: float | None = None
    # bet.sofa.epochs.FOOTBALL_CUP_STRENGTH: the rule's name on a football
    # row priced by a rating book carrying the league strength learnt in
    # international club cups (bet.sofa.cup_strength); absent when off.
    cup_strength_rule: str | None = None
    # bet.sofa.epochs.SAMPLE_CUP_STRENGTH: the rule's name on a football row
    # whose sample correction read the cup league strength; absent when off.
    sample_cup_rule: str | None = None
    # bet.sofa.epochs.FOOTBALL_GOALS_STRETCH: the rule's name on a football
    # row priced while the goals centres carry the supremacy stretch
    # (bet.sofa.goals_stretch); absent when off.
    goals_stretch_rule: str | None = None
    # bet.sofa.epochs.FOOTBALL_COUNT_STRETCH: the rule's name on a football
    # row priced while the count centres outside GAME_STATE carry the
    # supremacy stretch (bet.sofa.count_stretch); absent when off.
    count_stretch_rule: str | None = None
    # bet.sofa.epochs.FOOTBALL_CLOSENESS_STRETCH: the rule's name on a
    # football row priced while the count centres of
    # closeness_stretch.CLOSENESS_MARKETS carry the closeness term
    # (bet.sofa.closeness_stretch); absent when off.
    closeness_rule: str | None = None
    # bet.sofa.epochs.CARDS_CLOSENESS_OFF: the rule's name on a football row
    # priced while the cards markets are out of the closeness term; absent
    # when off.
    cards_closeness_rule: str | None = None
    # bet.sofa.epochs.FOOTBALL_PLAYER_STRETCH: the rule's name on a football
    # row priced while a footballer's shots centres carry the supremacy
    # stretch (bet.sofa.player_stretch); absent when off.
    player_stretch_rule: str | None = None
    # bet.sofa.epochs.FOOTBALL_REFEREE: the rule's name on a football row
    # priced while cards / fouls centres carry the referee term
    # (bet.sofa.referees); absent when off.
    referee_rule: str | None = None
    # bet.sofa.epochs.FOOTBALL_FORM_TABLE: the rule's name on a football row
    # priced while the goals rating reads the form step and the season
    # table (football_rating.enable_form_table); absent when off.
    form_table_rule: str | None = None
    # ... and which p the row read under it (epochs.FOOTBALL_FORM_TABLE_FAMILIES):
    # "table" (its family reads the book with the season table) or "no_table"
    # (the book without it); absent when off.
    form_table_p: str | None = None
    # ... and on a cards / fouls row under it, what the term read: status
    # APPLIED (referee_id, n, ratio, multiplier), NO_REFEREE (nobody named
    # yet - multiplier 1) or NO_REFEREE_RECORD; absent when off.
    referee_read: dict[str, Any] | None = None
    # bet.sofa.epochs.FOOTBALL_PLAYER_SHARE: the rule's name on a football
    # row priced while a footballer's centre is his share of his side's team
    # centre (bet.sofa.player_share); absent when off.
    player_share_rule: str | None = None
    # bet.sofa.epochs.FOOTBALL_RESULT_MARKETS (audit D1): the rule's name on a
    # double_chance row (bet.sofa.football_result); absent when off.
    result_rule: str | None = None
    # bet.sofa.epochs.FOOTBALL_RESULT_1X2_DNB: the rule's name on a
    # result_1x2 / draw_no_bet row (bet.sofa.football_1x2_dnb) and the
    # fixture's as-of season phase it was priced in (None: no phase) - the
    # phase picks the row's curve class in CONFIDENCE; both absent when off.
    result_1x2_dnb_rule: str | None = None
    result_phase: str | None = None
    # bet.sofa.epochs.SHOT_DETAIL_MARKETS: the rule's name on a footballer
    # shot-detail row (bet.sofa.shot_detail); absent when off.
    shot_detail_rule: str | None = None
    # bet.sofa.epochs.FOOTBALL_PLAYER_PROPS_V2: the rule's name on a v2
    # footballer prop row (fouls drawn); absent when off.
    player_props_v2_rule: str | None = None
    # bet.sofa.epochs.FOOTBALL_INCIDENT_MARKETS / TENNIS_SET_MARKETS: the
    # rule's name on a first_goal / red_cards_total / penalties_total row
    # (bet.sofa.football_incidents) and on a set1_won_for / set2_won_for /
    # set_score row (bet.sofa.tennis_sets); absent when off.
    incident_rule: str | None = None
    set_market_rule: str | None = None
    # bet.sofa.epochs.FOOTBALL_SCORE_MARKETS / TENNIS_SET_COMPLEMENTS: the
    # rule's name on a football score-market row (bet.sofa.
    # football_score_markets) and on a set_score_not row (bet.sofa.
    # tennis_sets); absent when off.
    score_market_rule: str | None = None
    set_complement_rule: str | None = None
    # bet.sofa.sheet_config.fingerprint(): the SHEET-read config files
    # (constants, baselines, reliability, rating, dispersion, ...) the row was
    # priced on. rebuild_plan names a sheet built on other constants (a refit
    # install); absent on a sheet written before 2026-10-14.
    config_sha: str | None = None


ContextSignal = Literal[
    "MOTIVATION",  # stakes: dead rubber, must-win, relegation, points to defend
    "ROTATION",  # a rested or reserve XI, a cup tie between two league fixtures
    "ABSENCES",  # named starters out, injury or suspension
    "DERBY",  # rivalry, grudge or revenge match
    "SCHEDULE",  # fatigue, travel, back-to-back days, a long previous match
    "CONDITIONS",  # weather, pitch, altitude, indoor/outdoor switch
    "MORALE",  # dressing room, conflict, unpaid wages, a sacked coach, fan protest
    # a market driver read from the dossier with numbers (style.matchup k/n,
    # corners by own possession): a WATCH only, reason "RYNEK: ..."
    # (reports from 2026-10-29)
    "MARKET",
    # a tennis player's retirement / walkover within 14 days, no completed
    # match since (dossier `retirement`): a WATCH only, reason "KRECZ: ..."
    # (reports from 2026-11-02)
    "RETIREMENT",
]


class Veto(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sofascore_event_id: int
    market: str | None
    subject: str | None
    line: float | None
    direction: Direction | None
    reason_class: Literal["SAMPLE_UNINFORMATIVE", "CONTEXT", "PRICE", "OTHER"]
    reason: str
    # Which kind of CONTEXT, so the settlement audit can ask whether one kind
    # of read removes losers and another removes winners. Until 2026-09-23 a
    # "the world has changed" veto carried only free text, and 93 of the 102
    # vetoes of 2026-09-22 were filed as OTHER: nothing could say whether the
    # analysts' context read was worth anything.
    context: ContextSignal | None = None

    @model_validator(mode="after")
    def _context_only_on_context(self) -> "Veto":
        if self.context is not None and self.reason_class != "CONTEXT":
            raise ValueError(
                f"context={self.context!r} needs reason_class='CONTEXT', "
                f"got {self.reason_class!r}"
            )
        return self


LegVerdict = Literal["KEEP", "WATCH", "NO_BET"]
# 1X / X2 / 12: a measured sport's double chance side (shadow.DERIVED_MARKETS,
# 2026-10-15) - before it a read of such a leg could only say direction null,
# which covers every printed side of the market.
READ_SIDES = frozenset(
    {"OVER", "UNDER", "T1", "T2", "DRAW", "ODD", "EVEN", "YES", "NO",
     "1X", "X2", "12",
     # volleyball "1.Set/Mecz" (VB_SET1_MATCH, 2026-11-22; cs2.SET_MATCH_SET):
     # before it a read naming one of the four sides failed validation and
     # refused the whole reads.json merge (audit 2026-11-22)
     "T1/T1", "T1/T2", "T2/T1", "T2/T2"})
_EXACT_SCORE = re.compile(r"^\d+[:-]\d+$")
ReadAuthor = Literal["analyst", "verifier"]
StabilityLabel = Literal["STABILNA", "CHWIEJNA", "BRAK_PODSTAW"]
STABILITY_LABELS: tuple[str, ...] = ("STABILNA", "CHWIEJNA", "BRAK_PODSTAW")


class LegRead(BaseModel):
    """One person's read of a row: what the analyst or the verifier said.

    2026-10-04, SC Farense - Chaves goals_total UNDER 3.5: the analyst read
    the leg as WATCH (Chaves' matches 4/5/4/5 goals, two cup observations)
    and the verifier put it among the rows it would not stake (model 9 pp
    above its own sample's hit rate, 153 days over three competitions). The
    schema had no field for either, so the leg stayed in the PDF and lost.

    A read is persisted in ``runs/sofa/<date>/reads.json`` beside the
    vetoes, matched like a veto (a None field covers every value), and is
    consequential:

    * NO_BET and WATCH remove the row from the coupon (a veto by another
      name); the ledger grades the removed legs apart (removed:reads);
    * KEEP removes nothing; it records that the row was read.
    """

    model_config = ConfigDict(extra="forbid", strict=True)
    sofascore_event_id: int
    # For a measured sport's leg on the coupon (plan 2026-10-05, F7) `market`
    # is the leg's family (total, team_total, handicap, winner, ...).
    market: str | None
    subject: str | None
    line: float | None
    # OVER / UNDER, or a measured sport's side: T1 / T2 / DRAW / ODD / EVEN /
    # YES / NO / an exact score ("3:1"). See READ_SIDES.
    direction: str | None
    verdict: LegVerdict
    author: ReadAuthor
    reason: str = Field(min_length=1)
    context: ContextSignal | None = None
    # A measured sport's period (a hockey period, a quarter, a set, a CS2
    # map); None covers every period, as a None field always does.
    period: int | None = None
    # When the read was merged (ISO UTC) - stamped by `merge_reads.py --slip`
    # so a chat slip tells this request's read from an earlier one's.
    read_at_utc: str | None = None
    # The reader's judgement of the leg's own variable today (operator
    # 2026-11-16; epochs.STABILITY_LABEL_FROM_UTC): STABILNA - predictable,
    # CHWIEJNA - a concrete reason it may land otherwise (form slump, an
    # unsure XI, rotation, motivation, a volatile variable, thin data),
    # BRAK_PODSTAW - the analysis says nothing about this leg. Display and
    # measurement only - it removes nothing (STABILITY_REMOVAL is off).
    stability: StabilityLabel | None = None
    stability_reason: str | None = None

    @model_validator(mode="after")
    def _known_side(self) -> "LegRead":
        d = self.direction
        if d is not None and d not in READ_SIDES and not _EXACT_SCORE.match(d):
            raise ValueError(f"unknown direction {d!r}")
        if self.stability is not None and not (self.stability_reason or "").strip():
            raise ValueError(f"stability={self.stability!r} needs stability_reason")
        if self.stability is None and self.stability_reason is not None:
            raise ValueError("stability_reason without stability")
        return self


class CouponRow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sofascore_event_id: int
    match_name: str
    kickoff_utc: datetime
    sport: Sport
    market: str
    subject: str
    line: float
    direction: Direction
    sample_size: int
    centre: float
    p_central: float
    market_p: float | None
    # Carried through from the sheet so the coupon row describes its own
    # arithmetic. `p_bar = w·(p_central − calibration_correction) + (1−w)·
    # market_p`, and without the correction three of 2026-09-21's 63 rows
    # could not be re-derived from the file the operator actually opens.
    calibration_correction: float = 0.0
    sample_newest_days: int | None = None
    p_bar: float
    offered_odds: float
    required_odds: float
    edge: float | None
    surplus: float


class Coupon(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    created_at_utc: datetime
    singles: list[CouponRow]
