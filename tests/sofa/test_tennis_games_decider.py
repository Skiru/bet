"""epochs.TENNIS_GAMES_DECIDER_FORMAT (statistics-first run 2026-12-04, arms
A2Rs / Rs of docs/sofa/evidence/statystyka_2026-12-04/tennis_games.md; the
time is the coordinator's, None = off): tennis games_total / games_won_for
count each deciding set in the format of the match being priced - a mixture
by q, the as-of chance of a 10-point match tiebreak (rule AM: (key_mtb + 2
q_pool) / (key_n + 2), key (tournament, qualifying), pool (tier, gender,
qualifying)) - in the games_total sample, its tier prior and the rating's
neighbours. Off: the rows exactly as before. Offline, hand-built inputs."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from bet.sofa import epochs
from bet.sofa import rebuild_plan as rp
from bet.sofa import tennis_games_decider as tgd
from bet.sofa import tennis_point_model as tpm
from bet.sofa import tennis_rating as tr
from bet.sofa.config import SofaConfig
from bet.sofa.contracts import (
    Fixture,
    FixtureOffer,
    FixtureSamples,
    MetricSample,
    Observation,
    PricedRung,
)
from bet.sofa.tennis_rating import MatchForecast, Outcome, TennisResult
from scripts.sofa import prepare_refit as pr
from scripts.sofa import run_sheet
from scripts.sofa.run_sheet import process_fixture, sheet_row_json

ON = datetime(2026, 12, 6, 0, 0, tzinfo=UTC)
LIMIT = timedelta(minutes=45)
DAY = 86400
T0 = int(datetime(2026, 11, 1, tzinfo=UTC).timestamp())


def _result(eid: int, sets: tuple[tuple[int, int], ...], *, ts: int = T0,
            tournament: int | None = 7, qualifying: bool = False,
            tier: str = "ITF", female: bool = False, completed: bool = True,
            home: int = 1, away: int = 2) -> TennisResult:
    return TennisResult(
        event_id=eid, ts=ts, tier=tier, surface="hard", home_id=home,
        away_id=away, home_won=True, sets=sets, minutes=None,
        completed=completed, female=female, tournament=tournament,
        qualifying=qualifying)


TWO = ((6, 3), (6, 4))  # 19 games
MTB = ((6, 3), (4, 6), (1, 0))  # match tiebreak: 19 + 1
FULL = ((6, 3), (4, 6), (6, 2))  # full decider: 19 + 8


# --------------------------------------------------------------------------
# The switch
# --------------------------------------------------------------------------


def test_the_switch_reads_the_day_and_the_clock(
        monkeypatch: pytest.MonkeyPatch) -> None:
    assert epochs.TENNIS_GAMES_DECIDER_FORMAT == "games_decider_soft_v1"
    # installed from the next day's start, never into the built 12-04
    start = datetime(2026, 12, 5, 0, 0, tzinfo=UTC)
    assert epochs.TENNIS_GAMES_DECIDER_FORMAT_FROM_UTC == start
    assert epochs.TENNIS_GAMES_DECIDER_FORMAT_FROM_UTC == (
        epochs.TENNIS_ITF_DECIDER_FROM_UTC)
    assert not epochs.tennis_games_decider_format(
        "2026-12-04", start + timedelta(hours=4))
    assert epochs.tennis_games_decider_format("2026-12-05", start)
    monkeypatch.setattr(epochs, "TENNIS_GAMES_DECIDER_FORMAT_FROM_UTC", None)
    assert not epochs.tennis_games_decider_format("2026-12-30", ON)
    monkeypatch.setattr(epochs, "TENNIS_GAMES_DECIDER_FORMAT_FROM_UTC", ON)
    assert not epochs.tennis_games_decider_format("2026-12-05", ON)
    assert not epochs.tennis_games_decider_format(
        "2026-12-06", ON - timedelta(minutes=1))
    assert epochs.tennis_games_decider_format("2026-12-06", ON)
    assert epochs.TENNIS_GAMES_DECIDER_FORMAT_MARKER == (
        "tennis_games_decider_rule", "games_decider_soft_v1", "tennis")
    assert epochs.TENNIS_GAMES_DECIDER_MARKETS == {"games_total",
                                                   "games_won_for"}


def test_the_history_carries_tournament_and_qualifying() -> None:
    assert tpm.is_qualifying is tr.is_qualifying  # A0's rule, one place
    event: dict[str, Any] = {
        "id": 5, "startTimestamp": T0, "groundType": "Hardcourt outdoor",
        "tournament": {"name": "ITF M15 Antalya",
                       "category": {"name": "ITF Men",
                                    "sport": {"slug": "tennis"}},
                       "uniqueTournament": {"id": 2393}},
        "roundInfo": {"name": "Qualifications"},
        "homeTeam": {"id": 1, "type": 1}, "awayTeam": {"id": 2, "type": 1},
        "status": {"type": "finished", "description": "Ended"},
        "winnerCode": 1,
        "homeScore": {"period1": 6, "period2": 6},
        "awayScore": {"period1": 3, "period2": 4},
    }
    r = tr.parse_event(event)
    assert r is not None and r.tournament == 2393 and r.qualifying
    event["roundInfo"] = {"name": "Round of 32"}
    del event["tournament"]["uniqueTournament"]
    r = tr.parse_event(event)
    assert r is not None and r.tournament is None and not r.qualifying


# --------------------------------------------------------------------------
# q from the book (rule AM, soft, pool fallback)
# --------------------------------------------------------------------------


def test_q_is_the_pool_share_until_the_key_has_three_setters() -> None:
    book = tgd.GamesDeciderBook()
    assert book.q(7, True, "ITF", False) == (0.0, 0, 0)  # nothing known
    # the (ITF, men, qualifying) pool: 6 match tiebreaks of 8 three-setters
    for i in range(8):
        book.update(_result(i, MTB if i < 6 else FULL, tournament=100 + i,
                            qualifying=True))
    q, key_n, pool_n = book.q(7, True, "ITF", False)
    assert (q, key_n, pool_n) == (pytest.approx(0.75), 0, 8)
    assert book.q(None, True, "ITF", False)[0] == pytest.approx(0.75)
    # the main draw and the women's pool are other pools
    assert book.q(7, False, "ITF", False)[0] == 0.0
    assert book.q(7, True, "ITF", True)[0] == 0.0
    # the key's own three-setters: (3 + 2 x 0.75) / (3 + 2)
    for i in range(3):
        book.update(_result(50 + i, MTB, tournament=7, qualifying=True))
    q, key_n, pool_n = book.q(7, True, "ITF", False)
    assert key_n == 3 and pool_n == 11
    assert q == pytest.approx((3 + 2 * 9 / 11) / 5)


def test_the_book_counts_completed_best_of_three_three_setters_only() -> None:
    book = tgd.GamesDeciderBook()
    book.update(_result(1, TWO))
    book.update(_result(2, MTB, completed=False))  # retired
    book.update(_result(3, ((6, 3), (6, 4), (6, 2))))  # best of five 3-0
    book.update(_result(4, FULL, tournament=None))  # pool only
    assert book.pool_n == {("ITF", False, False): 1}
    assert book.key_n == {}
    assert book.full_counts("ITF", False) == (0, 0, 1, 0, 0, 0, 0)  # 6-2


def test_full_decider_weights_and_mean() -> None:
    assert tgd.e_full((0,) * 7) == tgd.E_FULL_DEFAULT == 9.6
    assert tgd.full_weights((0,) * 7) == pytest.approx((1 / 7,) * 7)
    counts = (0, 0, 1, 0, 0, 0, 3)  # one 6-2, three 7-6
    assert tgd.e_full(counts) == pytest.approx((8 + 3 * 13) / 4)
    assert tgd.full_weights(counts) == pytest.approx(
        (0, 0, 0.25, 0, 0, 0, 0.75))


def test_build_counts_strictly_before_the_cut_and_splits_everything() -> None:
    history = [
        _result(1, MTB, ts=T0, qualifying=True),
        _result(2, FULL, ts=T0 + DAY, qualifying=True, female=True,
                tournament=8, home=3, away=4),
        _result(3, MTB, ts=T0 + 2 * DAY, qualifying=True),  # the day itself
    ]
    decider = tgd.build(history, T0 + 2 * DAY)
    assert decider.book.pool_n == {("ITF", False, True): 1,
                                   ("ITF", True, True): 1}
    assert decider.book.key_n == {(7, True): 1, (8, True): 1}
    assert decider.splits == {1: (19, 1, 20), 2: (19, 8, 27), 3: (19, 1, 20)}
    # either player's newest gender (tennis_point_sheet.fixture_match's rule)
    fx = decider.for_fixture(home_id=1, away_id=3, category_name="ITF Women",
                             competition_id=8, round_name="Qualifications",
                             competition_name="ITF W15 Antalya")
    assert fx.qualifying and fx.key_n == 1 and fx.pool_n == 1
    assert fx.q == pytest.approx(0.0)  # (0 + 2 x 0) / (1 + 2): a full set
    assert fx.e_full == pytest.approx(8.0)  # the women's one 6-2
    men = decider.for_fixture(home_id=1, away_id=2, category_name="ITF Men",
                              competition_id=7, round_name=None,
                              competition_name="ITF M15 Antalya Qualifying")
    assert men.qualifying and men.key_n == 1  # (1 + 2 x 1) / (1 + 2)
    assert men.q == pytest.approx(1.0)


# --------------------------------------------------------------------------
# The sample recount and the prior
# --------------------------------------------------------------------------


def _decider(q: float, splits: dict[int, tuple[int, int, int]] | None = None,
             e_full: float = 9.5) -> tgd.FixtureDecider:
    return tgd.FixtureDecider(
        q=q, key_n=3, pool_n=40, qualifying=False,
        full_weights=(0, 0, 0, 0.5, 0, 0, 0.5), e_full=e_full,
        splits=splits or {})


def _obs(eid: int, value: float) -> Observation:
    return Observation(sofascore_event_id=eid,
                       match_date_utc=datetime(2026, 11, 1, tzinfo=UTC),
                       opponent="O", value=value, competition_id=1,
                       season_id=1, venue=None)


def test_a_samples_deciders_are_recounted_in_the_targets_format() -> None:
    splits = {1: (19, 0, 19), 2: (19, 1, 20), 3: (19, 8, 27)}
    fx = _decider(0.25, splits)
    got = fx.recount([_obs(1, 19.0), _obs(2, 20.0), _obs(3, 27.0),
                      _obs(4, 23.0),  # not in the history: as played
                      _obs(3, 26.0)])  # disagrees with the history: as played
    assert got.values == pytest.approx([
        19.0,  # two sets: unchanged
        0.75 * (19 + 9.5) + 0.25 * 20,  # match tiebreak -> full mean
        0.75 * 27 + 0.25 * 20,  # full decider -> one game
        23.0, 26.0])
    assert (got.recounted, got.unknown) == (2, 2)
    # a target certain of a full set (q = 0) / of a match tiebreak (q = 1)
    assert _decider(0.0, splits).recount([_obs(2, 20.0)]).values == [28.5]
    assert _decider(1.0, splits).recount([_obs(3, 27.0)]).values == [20.0]


def test_the_tier_prior_moves_by_its_populations_formats() -> None:
    n, mtb, full, g3 = tgd.PRIOR_POPULATION["tennis:M:ITF:hard"]
    p_mtb, p_full, mean3 = mtb / n, full / n, g3 / full
    assert tgd.prior_shift("tennis:M:ITF:hard", 0.0) == pytest.approx(
        p_mtb * (mean3 - 1))  # main draw: its match tiebreaks were too short
    assert tgd.prior_shift("tennis:M:ITF:hard", 1.0) == pytest.approx(
        -p_full * (mean3 - 1))  # qualifying: its full sets were too long
    assert tgd.prior_shift("tennis:M:CH:hard", 0.0) == 0.0  # no tiebreaks
    assert tgd.prior_shift("tennis:X:ITF:hard", 0.5) is None
    assert tgd.prior_shift(None, 0.5) is None
    assert _decider(0.0).prior(20.11, "tennis:M:ITF:hard") == pytest.approx(
        20.11 + p_mtb * (mean3 - 1))
    # the measurement's prior_adjust_table, 2026-12-04
    assert p_mtb == pytest.approx(0.071177, abs=1e-6)
    assert p_full == pytest.approx(0.185228, abs=1e-6)
    assert mean3 == pytest.approx(9.358265, abs=1e-6)


# --------------------------------------------------------------------------
# The rating's neighbours
# --------------------------------------------------------------------------

N_TWO = Outcome(0.5, 12, 7, 2, 0, (6, 4), (6, 3))  # 19 games, subject 12
# subject won the match tiebreak: 6-4 3-6 [1-0] -> 10 / 10, 20 games
N_MTB = Outcome(0.5, 10, 10, 3, 0, (6, 4), (3, 6), match_tiebreak=True,
                tier="ITF")
# subject lost a full third set 2-6: 6-4 3-6 2-6 -> 11 / 16, 27 games
N_FULL = Outcome(0.5, 11, 16, 3, 0, (6, 4), (3, 6), tier="ITF", set3=(2, 6))
WEIGHTS = (0.0, 0.0, 0.0, 0.5, 0.0, 0.0, 0.5)  # 6-3 or 7-6


def _forecast() -> MatchForecast:
    pool = (N_TWO, N_MTB, N_FULL)
    return MatchForecast(0.5, pool, pool, 50, 50)


def test_decider_values_of_each_kind_of_neighbour() -> None:
    q = 0.3
    assert tr.decider_values(N_TWO, "games_total", q, WEIGHTS) == [(19, 1.0)]
    assert tr.decider_values(N_TWO, "games_won_for", q, WEIGHTS) == [(12, 1.0)]
    mtb = tr.decider_values(N_MTB, "games_total", q, WEIGHTS)
    assert mtb[0] == (20, 0.3)
    assert [(v, w) for v, w in mtb[1:] if w] == [(28, pytest.approx(0.35)),
                                                (32, pytest.approx(0.35))]
    gf = tr.decider_values(N_MTB, "games_won_for", q, WEIGHTS)
    assert gf[0] == (10, 0.3)  # as played
    assert [v for v, w in gf[1:] if w] == [15, 16]  # 9 + 6 (6-3), 9 + 7 (7-6)
    full = tr.decider_values(N_FULL, "games_total", q, WEIGHTS)
    assert full == [(27, pytest.approx(0.7)), (20, pytest.approx(0.3))]
    lost = tr.decider_values(N_FULL, "games_won_for", q, WEIGHTS)
    assert lost == [(11, pytest.approx(0.7)), (9, pytest.approx(0.3))]


def test_the_rating_reads_games_as_a_mixture_and_nothing_else_moves() -> None:
    plain = _forecast()
    soft = plain.with_games_decider(0.3, WEIGHTS)
    assert plain.decider_q is None and soft.decider_q == 0.3
    # games_total over 20.5: as played 1 of 3 (the full decider)
    assert plain.read("games_total", None, 20.5, "OVER") == pytest.approx(1 / 3)
    # soft: the match tiebreak as a full set 0.7, the full set kept 0.7
    assert soft.read("games_total", None, 20.5, "OVER") == pytest.approx(
        (0.7 + 0.7) / 3)
    assert soft.read("games_total", None, 20.5, "UNDER") == pytest.approx(
        (1 + 0.3 + 0.3) / 3)
    assert soft.probability("games_total", None, 20.5, "OVER") == \
        soft.read("games_total", None, 20.5, "OVER")
    # the subject's games over 10.5: as played 12, 10, 11 -> 2 of 3
    assert plain.read("games_won_for", "side_a", 10.5, "OVER") == \
        pytest.approx(2 / 3)
    assert soft.read("games_won_for", "side_a", 10.5, "OVER") == \
        pytest.approx((1 + 0.7 + 0.7) / 3)
    # every other market reads the neighbours as before
    for market, side, line in (("sets_total", None, 2.5),
                               ("handicap_games", "side_a", 1.5),
                               ("most_games", "side_a", 0.5),
                               ("games_set1_total", None, 9.5),
                               ("games_won_set1_for", "side_a", 5.5),
                               ("tiebreaks_total", None, 0.5)):
        for direction in ("OVER", "UNDER"):
            assert soft.read(market, side, line, direction) == plain.read(
                market, side, line, direction), market


# --------------------------------------------------------------------------
# SHEET: off = as before, on = games_total / games_won_for only
# --------------------------------------------------------------------------

KAWADA = "Kenta Kawada"
# config/sofa_engine_constants.json's tennis K_CENTRE
K_TENNIS = {"K_CENTRE": {"value": 15.0, "by_sport": {"tennis": 8.0}}}


def _fixture() -> Fixture:
    return Fixture(
        sofascore_event_id=1, superbet_event_ids=["sb1"], sport="tennis",
        kickoff_utc=datetime(2026, 11, 20, tzinfo=UTC), home_name=KAWADA,
        away_name="Mirgiiaz Mirdzhaliev", home_entity_id=1, away_entity_id=2,
        competition_name="ITF M15 Antalya", competition_id=7, season_id=1,
        category_name="ITF Men", identity="CONFIRMED", round_number=None,
        round_name=None, cup_round_type=None, previous_leg_event_id=None,
        venue_name=None, referee=None, ground_type="Hardcourt outdoor",
        default_period_count=3)


# per side ten past matches: two-setters, match tiebreaks and full deciders
_SIDE_A = [(100 + i, v) for i, v in enumerate(
    [19, 20, 27, 18, 20, 26, 21, 19, 20, 28])]
_SIDE_B = [(200 + i, v) for i, v in enumerate(
    [22, 20, 25, 17, 20, 29, 23, 18, 20, 24])]
_SPLITS = {eid: ((v - 1, 1, v) if v == 20 else (v - 8, 8, v) if v >= 24
                 else (v, 0, v)) for eid, v in _SIDE_A + _SIDE_B}


def _samples() -> FixtureSamples:
    def obs(pairs: list[tuple[int, int]],
            scale: float = 1.0) -> list[Observation]:
        return [_obs(eid, float(round(v * scale))) for eid, v in pairs]

    def ms(metric: str, a: list[Observation],
           b: list[Observation]) -> MetricSample:
        return MetricSample(metric=metric, side_a=a, side_b=b, h2h=[])
    sets = [2.0, 2.0, 3.0, 2.0, 3.0, 3.0, 2.0, 2.0, 3.0, 3.0]
    return FixtureSamples(
        sofascore_event_id=1, readiness="READY", gaps=[],
        metrics={
            "games_total": ms("games_total", obs(_SIDE_A), obs(_SIDE_B)),
            "games_won_for": ms("games_won_for", obs(_SIDE_A, 0.55),
                                obs(_SIDE_B, 0.5)),
            "sets_total": ms(
                "sets_total",
                [_obs(eid, s) for (eid, _), s in zip(_SIDE_A, sets,
                                                     strict=True)],
                [_obs(eid, s) for (eid, _), s in zip(_SIDE_B, sets,
                                                     strict=True)]),
        })


def _offer() -> FixtureOffer:
    fetched = datetime(2026, 11, 19, 20, tzinfo=UTC)
    return FixtureOffer(
        sofascore_event_id=1, status="PRICED", unmapped_markets=[],
        rungs=[PricedRung(market=m, subject=s, line=line, over_odds=1.85,
                          under_odds=1.85, fetched_at_utc=fetched)
               for m, s, line in (("games_total", "", 21.5),
                                  ("games_total", "", 23.5),
                                  ("games_won_for", KAWADA, 10.5),
                                  ("sets_total", "", 2.5),
                                  ("handicap_games", KAWADA, 1.5))])


def _sheet(decider: tgd.FixtureDecider | None,
           **kwargs: Any) -> dict[tuple[str, float, str], dict[str, Any]]:
    rating = _forecast()
    if decider is not None:
        rating = rating.with_games_decider(decider.q, decider.full_weights)
    rows, _ = process_fixture(
        _fixture(), _samples(), _offer(), baselines={}, reliability={},
        engine_constants=K_TENNIS, vetoes=[], config=SofaConfig(),
        rating=rating, stats_only=True, rating_prices=True,
        set_rating_prices=True,
        tennis_tiers={"games_total": {"tennis:M:ITF:hard": {
            "mean": 20.11, "n": 5000}}},
        **({"games_decider": decider} if decider is not None else {}),
        **kwargs)
    return {(r.market, r.line, r.direction): sheet_row_json(r) for r in rows}


def test_off_is_the_sheet_as_before() -> None:
    before = _sheet(None)
    assert before == _sheet(None, games_decider=None)
    assert all("tennis_games_decider_rule" not in r for r in before.values())
    assert not any(n.startswith(tgd.NOTE) for r in before.values()
                   for n in r["notes"])


def test_on_moves_games_total_and_games_won_for_only() -> None:
    before = _sheet(None)
    decider = _decider(0.1, _SPLITS)
    after = _sheet(decider)
    assert before.keys() == after.keys()
    moved = {k[0] for k in before if before[k]["p_central"]
             != after[k]["p_central"]}
    assert moved == {"games_total", "games_won_for"}
    for key, row in before.items():
        if key[0] in ("sets_total", "handicap_games"):
            assert after[key] == row, key
    gt = ("games_total", 21.5, "OVER")
    # a main-draw target (q 0.1): the sample's match tiebreaks lengthen
    assert after[gt]["centre"] > before[gt]["centre"]
    # the row's sample stays as played (CONFIDENCE's gates read it)
    for field in ("sample_mean", "sample_sd", "sample_n", "sample_hit_rate"):
        assert after[gt].get(field) == before[gt].get(field), field
    note = next(n for n in after[gt]["notes"] if n.startswith(tgd.NOTE))
    assert "recounted in this match's format" in note
    prior_note = next(n for n in after[gt]["notes"]
                      if n.startswith("PRIOR_FROM_TENNIS_TIER"))
    assert tgd.NOTE in prior_note


def test_the_centre_is_the_measurements_a2rs_centre() -> None:
    decider = _decider(0.1, _SPLITS)
    row = _sheet(decider)[("games_total", 21.5, "OVER")]
    values = decider.recount(
        [_obs(e, float(v)) for e, v in _SIDE_A + _SIDE_B]).values
    prior = decider.prior(20.11, "tennis:M:ITF:hard")
    assert prior is not None
    n, k = len(values), 8.0
    expected = n / (n + k) * (sum(values) / n) + k / (n + k) * prior
    assert row["centre"] == pytest.approx(expected, abs=1e-3)


# --------------------------------------------------------------------------
# The marker and the rebuild
# --------------------------------------------------------------------------


def test_the_marker_rides_the_games_rows_only_and_is_absent_when_off() -> None:
    rows, _ = process_fixture(
        _fixture(), _samples(), _offer(), baselines={}, reliability={},
        engine_constants={}, vetoes=[], config=SofaConfig(),
        rating=_forecast(), stats_only=True, rating_prices=True,
        set_rating_prices=True)
    field, rule, _ = epochs.TENNIS_GAMES_DECIDER_FORMAT_MARKER
    on = [sheet_row_json(r) for r in run_sheet.stamp_games_decider(rows, True)]
    assert {r["market"] for r in on if r.get(field) == rule} == {
        "games_total", "games_won_for"}
    assert all(field not in r for r in on
               if r["market"] not in ("games_total", "games_won_for"))
    off = [sheet_row_json(r) for r in run_sheet.stamp_games_decider(rows,
                                                                    False)]
    assert all(field not in r for r in off)


def test_run_sheet_wiring() -> None:
    src = Path(run_sheet.__file__).read_text(encoding="utf-8")
    assert "epochs.tennis_games_decider_format(args.date)" in src
    assert "history=tennis_history" in src  # the history is read once
    assert "games_decider=fixture_decider" in src
    assert "forecast.with_games_decider(" in src
    assert ("stamp_games_decider(all_rows, games_decider is not None)"
            in src)


def _write_day(root: Path, date: str, sheet: list[dict[str, Any]],
               kickoff: datetime) -> None:
    run = root / date
    run.mkdir()
    (run / "05_sheet.json").write_text(json.dumps(sheet))
    fixtures = [
        {"sofascore_event_id": eid, "sport": sport,
         "kickoff_utc": (kickoff + timedelta(hours=h)).isoformat()}
        for eid, sport, h in ((1, "tennis", 4), (2, "tennis", -2),
                              (3, "football", 4))]
    (run / "02_fixtures.json").write_text(json.dumps(fixtures))


def _row(eid: int, market: str, sport: str = "tennis",
         marked: bool = False) -> dict[str, Any]:
    row: dict[str, Any] = {"sofascore_event_id": eid, "sport": sport,
                           "market": market, "epoch": epochs.STATS_ONLY}
    if marked:
        field, rule, _ = epochs.TENNIS_GAMES_DECIDER_FORMAT_MARKER
        row[field] = rule
    return row


def test_rebuild_reprices_open_tennis_fixtures_lacking_the_marker(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = ON + timedelta(hours=8)
    sheet = [_row(1, "games_total"), _row(1, "sets_total"),
             _row(2, "games_won_for"),  # started: never touched
             _row(3, "goals_total", sport="football")]
    _write_day(tmp_path, "2026-12-06", sheet, at)
    # off: nothing
    monkeypatch.setattr(epochs, "TENNIS_GAMES_DECIDER_FORMAT_FROM_UTC", None)
    assert rp.tennis_games_decider_stale(
        str(tmp_path), "2026-12-06", at, sheet) == ()
    monkeypatch.setattr(epochs, "TENNIS_GAMES_DECIDER_FORMAT_FROM_UTC", ON)
    assert rp.tennis_games_decider_stale(
        str(tmp_path), "2026-12-06", at, sheet) == (1,)
    # the day before the switch's day is not re-priced, even after 00:00Z
    assert rp.tennis_games_decider_stale(
        str(tmp_path), "2026-12-05", at, sheet) == ()
    # marked rows / a sheet without a tennis games row: nothing to re-price
    marked = [_row(1, "games_total", marked=True), _row(1, "sets_total")]
    assert rp.tennis_games_decider_stale(
        str(tmp_path), "2026-12-06", at, marked) == ()
    football = [_row(3, "goals_total", sport="football")]
    assert rp.tennis_games_decider_stale(
        str(tmp_path), "2026-12-06", at, football) == ()


def test_the_plan_runs_sheet_by_event_ids_without_samples(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(epochs, "TENNIS_MATCH_WINNER_FROM_UTC", None)
    at = ON + timedelta(hours=8)
    state = rp.DayState("2026-12-06", at, LIMIT,
                        games_decider_reprice=(11, 12))
    # off: the observation is ignored
    monkeypatch.setattr(epochs, "TENNIS_GAMES_DECIDER_FORMAT_FROM_UTC", None)
    assert "SHEET" not in rp.build_plan(state).names()
    monkeypatch.setattr(epochs, "TENNIS_GAMES_DECIDER_FORMAT_FROM_UTC", ON)
    plan = rp.build_plan(state)
    sheet = next(s for s in plan.steps if s.name == "SHEET")
    assert "--event-ids" in sheet.argv and "11,12" in sheet.argv
    assert "tennis_games_decider_format" in sheet.reason
    assert "SAMPLES" not in plan.names()
    assert rp.state_summary(state)["games_decider_reprice"] == 2
    # nothing to re-price: SHEET kept
    assert "SHEET" not in rp.build_plan(
        rp.DayState("2026-12-06", at, LIMIT)).names()


def test_observe_sees_the_unmarked_open_fixture(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(epochs, "TENNIS_GAMES_DECIDER_FORMAT_FROM_UTC", ON)
    at = ON + timedelta(hours=8)
    _write_day(tmp_path, "2026-12-06", [_row(1, "games_won_for")], at)
    state = rp.observe(str(tmp_path), "2026-12-06", at, LIMIT)
    assert state.games_decider_reprice == (1,)


def test_a_refit_install_warns_while_the_replay_lacks_the_rule(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The replay carries the rule from the key-limited refit of 2026-12-04
    (calibrate_from_cache --tennis-games-decider): an install warns only
    while the staged fit's replay flags lack ``tennis_games_decider``."""
    assert "TENNIS_GAMES_DECIDER_FORMAT" not in [
        n for n, _, _ in pr.UNREPLAYED_AUDIT_SWITCHES]
    entry = next(e for e in pr.REPLAY_FLAG_WARNED_SWITCHES
                 if e[0] == "TENNIS_GAMES_DECIDER_FORMAT")
    assert entry[1] is epochs.tennis_games_decider_format
    assert entry[2] == "tennis_games_decider"
    assert "tennis_games_decider" in pr.REPLAY_FLAG_KEYS
    monkeypatch.setattr(epochs, "TENNIS_GAMES_DECIDER_FORMAT_FROM_UTC", ON)
    at = ON - timedelta(hours=6)

    def warned(flags: dict[str, bool]) -> bool:
        doc = {"fitted_from": {"replay_rules": {"flags": flags}}}
        refusals, warnings = pr.replay_switch_gaps(doc, at=at,
                                                   config_dir=tmp_path)
        return any(w.startswith("TENNIS_GAMES_DECIDER_FORMAT")
                   for w in warnings)

    assert warned({})
    assert not warned({"tennis_games_decider": True})
    src = Path(pr.__file__).parent.joinpath(
        "calibrate_from_cache.py").read_text(encoding="utf-8")
    assert "epochs.tennis_games_decider_format(" in src