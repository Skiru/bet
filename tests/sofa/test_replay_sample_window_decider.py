"""The cache replay carries the two statistics-first rules of 2026-12-04
(the key-limited refit of that day):

* ``--football-sample-window`` (epochs.FOOTBALL_SAMPLE_WINDOW): a listed
  family's centre takes its sample part from the family's window - SHEET's
  estimator (sample_window.pooled_mean / pooled_mean_of) on the side's newest
  ``n`` values strictly before the match, shrunk with the Kish n_eff into
  the family's K, blended with the rating at the family's W
  (run_sheet.sample_centre); the row's sample_* fields and spread keep the
  ten, every other market is unchanged;
* ``--tennis-games-decider`` (epochs.TENNIS_GAMES_DECIDER_FORMAT): a
  best-of-three games_total centre reads its sample with each decider
  counted in the target's format by the as-of match-tiebreak chance
  (tennis_games_decider: build / for_fixture / recount / prior, the book
  strictly before the match's day) and the rating's games_total /
  games_won_for neighbours carry the decider
  (MatchForecast.with_games_decider); every other tennis market unchanged;
* ``--markets`` writes only the listed markets' rows, each equal to the
  unfiltered replay's.

Off (the defaults) = the rows as before. Offline and synthetic.
"""

from __future__ import annotations

import math
import random
import statistics
import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from bet.sofa import centre_replay
from bet.sofa import football_rating as fr
from bet.sofa import sample_window as swin
from bet.sofa import tennis_games_decider as tgd
from bet.sofa.contracts import Observation
from bet.sofa.engine import sheet_count_p_raw, sheet_predictive_sd, winning_boundary
from bet.sofa.tennis_prior import tier_key
from bet.sofa.tennis_rating import FEATURES, W_GAMES_TOTAL_RATING, TennisResult, build_model
from scripts.sofa import calibrate_from_cache as cfc
from scripts.sofa import prepare_refit as pr
from scripts.sofa.calibrate_from_cache import (
    MIN_SAMPLE,
    CentreRules,
    FootballRatingReplay,
    Played,
    RatingReplay,
    TennisContext,
    iter_rows,
    prior_for,
)
from scripts.sofa.run_sheet import sample_centre
from tests.sofa.test_audit_2026_10_13_replay import BASELINES, COMP, DAY, T0, _football
from tests.sofa.test_prepare_refit import _db, _fake_calibrate, _paths
from tests.sofa.test_sheet import make_fixture

WINDOW_CELL = swin.WindowCell("corners_for", 20, 5.0, 12.0, 0.7)
TOTAL_CELL = swin.WindowCell("corners_1h_total", 30, 8.0, 6.0, None)
WINDOW = swin.SampleWindow({"corners_for": WINDOW_CELL,
                            "corners_1h_total": TOTAL_CELL})
FB_BASELINES = {**BASELINES, "corners_1h_total": {"global": {"mean": 4.8, "n": 5000}}}


def _key(r: cfc.SettledRow) -> tuple[int, str, str, float, str]:
    return (r.event_id, r.market, r.subject, r.line, r.direction)


def _obs(pairs: Sequence[tuple[int, int, float]]) -> list[Observation]:
    """Observations (oldest first in, as SHEET's lists come newest first the
    estimator sorts them) from (event id, ts, value)."""
    return [Observation(
        sofascore_event_id=eid, match_date_utc=datetime.fromtimestamp(ts, UTC),
        opponent="x", value=v, competition_id=COMP, season_id=1, venue="home")
        for eid, ts, v in pairs]


def _side_history(played: list[Played], target: Played, team: int,
                  base: str) -> list[tuple[int, int, float]]:
    return [(m.event_id, m.timestamp,
             m.values[base][0 if m.home_id == team else 1])
            for m in played if m.timestamp < target.timestamp
            and team in (m.home_id, m.away_id) and base in m.values]


def _rows(played: list[Played], history: list[fr.FootballResult],
          monkeypatch: pytest.MonkeyPatch, window: swin.SampleWindow | None,
          markets: frozenset[str] | None = None) -> list[cfc.SettledRow]:
    monkeypatch.setattr(cfc, "SAMPLE_WINDOW", window)
    monkeypatch.setattr(cfc, "EMIT_MARKETS", markets)
    football = FootballRatingReplay(history, CentreRules(football_rating=True))
    return list(iter_rows(played, FB_BASELINES, None, frozenset(), football))


# --------------------------------------------------------------------------
# the shared estimators: one implementation, SHEET's and the replay's
# --------------------------------------------------------------------------


def test_pooled_mean_of_is_pooled_mean_on_pairs() -> None:
    rng = random.Random(3)
    a = _obs([(i, T0 + i * DAY, float(rng.randint(0, 9))) for i in range(25)])
    b = _obs([(i, T0 + i * DAY + 1, float(rng.randint(0, 9)))
              for i in range(10, 45)])
    for cell in (WINDOW_CELL, TOTAL_CELL, swin.WindowCell("x", 6, None, 60.0, 0.8)):
        want = swin.pooled_mean([a, b], cell)
        got = swin.pooled_mean_of(
            [[(o.sofascore_event_id, o.value) for o in reversed(side)]
             for side in (a, b)], cell)
        assert want == got


def test_recount_values_is_recount_on_pairs() -> None:
    fd = tgd.FixtureDecider(q=0.4, key_n=3, pool_n=9, qualifying=False,
                            full_weights=(1 / 7,) * 7, e_full=9.4,
                            splits={1: (13, 1, 14), 2: (15, 0, 15), 3: (12, 10, 22)})
    obs = _obs([(1, T0, 14.0), (2, T0 + 1, 15.0), (3, T0 + 2, 22.0),
                (4, T0 + 3, 19.0), (3, T0 + 4, 21.0)])
    assert fd.recount(obs) == fd.recount_values(
        [(o.sofascore_event_id, o.value) for o in obs])


def test_as_of_decider_is_build_at_every_cut() -> None:
    history = _tennis_history(n_days=30, per_day=10)
    as_of = tgd.AsOfGamesDecider(history)
    for day in range(0, 30, 3):
        cut = T0 + day * DAY
        want = tgd.build(history, cut)
        got = as_of.at(cut)
        assert got.book == want.book
        assert got.splits == want.splits and got.female_of == want.female_of
    with pytest.raises(ValueError):
        as_of.at(T0)  # never backwards


# --------------------------------------------------------------------------
# --football-sample-window
# --------------------------------------------------------------------------


def test_off_by_default() -> None:
    assert cfc.SAMPLE_WINDOW is None and cfc.EMIT_MARKETS is None


def test_a_window_on_unlisted_markets_changes_no_row(
        monkeypatch: pytest.MonkeyPatch) -> None:
    history, played = _football()
    off = _rows(played, history, monkeypatch, None)
    elsewhere = _rows(played, history, monkeypatch, swin.SampleWindow(
        {"shots_for": swin.WindowCell("shots_for", 10, 3.0, 40.0, 0.9)}))
    assert off and elsewhere == off


def test_only_the_listed_families_move(monkeypatch: pytest.MonkeyPatch) -> None:
    history, played = _football()
    off = {_key(r): r for r in _rows(played, history, monkeypatch, None)}
    on = _rows(played, history, monkeypatch, WINDOW)
    moved = {r.market for r in on if off.get(_key(r)) != r}
    assert moved == {"corners_for", "corners_1h_total"}
    for r in on:
        if r.market not in WINDOW.families:
            assert off[_key(r)] == r
        else:
            # the row's sample fields stay the ten's
            twin = off.get(_key(r))
            if twin is not None:
                assert (r.sample_size, r.sample_mean, r.sample_sd) == (
                    twin.sample_size, twin.sample_mean, twin.sample_sd)


def test_a_side_row_is_priced_at_sheets_window_centre(
        monkeypatch: pytest.MonkeyPatch) -> None:
    history, played = _football(days=60)
    rows = _rows(played, history, monkeypatch, WINDOW)
    market = "corners_for"
    checked = 0
    for target in played[-10:]:
        cut = target.timestamp - target.timestamp % DAY
        book = fr.replay(history, cut, shared_league_link=True)
        fc = fr.FootballForecast(book, COMP, target.home_id, target.away_id)
        for side, team, idx in (("side_a", target.home_id, 0),
                                ("side_b", target.away_id, 1)):
            past = _side_history(played, target, team, "corners")
            ten = [v for _, _, v in past][-cfc.SAMPLE_N:]
            if len(ten) < MIN_SAMPLE:
                continue
            # SHEET: the window's weighted mean and n_eff, then sample_centre
            wm = swin.pooled_mean([_obs(past[-WINDOW_CELL.n:])], WINDOW_CELL)
            assert wm is not None
            centre, _, _, rated = sample_centre(
                fixture=make_fixture(competition_id=COMP), market=market,
                subject="", n=wm.n_eff, mean=wm.mean, own_sides=[],
                own_events=set(), own_teams=[], baselines=FB_BASELINES,
                day_obs=None, football=fc, tennis_tiers=None,
                engine_constants=cfc._load_engine_constants(), k_centre=15.0,
                per_market_k_on=False, side=side, window=WINDOW_CELL)
            assert rated is not None
            # the measurement's replay estimator, on the replay's own prior
            prior = prior_for(FB_BASELINES, market, COMP)
            assert prior is not None
            measured = centre_replay.window_sample(
                [[v for _, _, v in reversed(past)]], WINDOW_CELL, prior)
            assert centre == pytest.approx(
                0.7 * rated[0] + 0.3 * measured, abs=1e-12)
            mine = [r for r in rows if r.event_id == target.event_id
                    and r.market == market and r.subject == str(team)]
            assert mine and {r.line for r in mine} <= set(cfc.lines_for(centre))
            sd = sheet_predictive_sd(market, "football", statistics.mean(ten),
                                     statistics.variance(ten), len(ten),
                                     centre, None)
            for r in mine:
                p = sheet_count_p_raw(market, centre, sd,
                                      winning_boundary(r.line, r.direction),
                                      r.direction, None)
                assert r.p_central == pytest.approx(round(p, 6), abs=1e-9)
                assert r.sample_mean == round(statistics.mean(ten), 4)
                assert r.actual == target.values["corners"][idx]
                checked += 1
    assert checked > 30


def test_a_total_row_pools_both_windows_a_shared_match_once(
        monkeypatch: pytest.MonkeyPatch) -> None:
    history, played = _football(days=60)
    rows = _rows(played, history, monkeypatch, WINDOW)
    market = "corners_1h_total"
    checked = 0
    for target in played[-8:]:
        sides = []
        for team in (target.home_id, target.away_id):
            sides.append([(m.event_id, m.timestamp, sum(m.values["corners_1h"]))
                          for m in played if m.timestamp < target.timestamp
                          and team in (m.home_id, m.away_id)][-TOTAL_CELL.n:])
        wm = swin.pooled_mean([_obs(s) for s in sides], TOTAL_CELL)
        assert wm is not None
        prior = prior_for(FB_BASELINES, market, COMP)
        assert prior is not None
        s = wm.n_eff / (wm.n_eff + TOTAL_CELL.k)
        centre = s * wm.mean + (1 - s) * prior  # unrated market: no blend
        mine = [r for r in rows if r.event_id == target.event_id
                and r.market == market]
        assert mine and {r.line for r in mine} <= set(cfc.lines_for(centre))
        shared = {e for e, _, _ in sides[0]} & {e for e, _, _ in sides[1]}
        checked += 1 + bool(shared)
    assert checked > 8


def test_markets_writes_the_listed_markets_only(
        monkeypatch: pytest.MonkeyPatch) -> None:
    history, played = _football()
    every = {_key(r): r for r in _rows(played, history, monkeypatch, WINDOW)}
    listed = frozenset({"corners_for", "goals_total"})
    some = _rows(played, history, monkeypatch, WINDOW, listed)
    assert some and {r.market for r in some} == listed
    assert all(every[_key(r)] == r for r in some)
    assert len(some) == sum(1 for r in every.values() if r.market in listed)


# --------------------------------------------------------------------------
# --tennis-games-decider
# --------------------------------------------------------------------------


TENNIS_COEF = {"ITF": [0.0, 0.8, 0.2, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
               "TOUR": [0.0, 0.8, 0.2, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]}
PLAYERS = 30
TOURNAMENTS = (501, 502, 503)
TENNIS_BASELINES = {"games_total": {"global": {"mean": 21.0, "n": 5000}}}


def _tennis_history(n_days: int = 80, per_day: int = 24) -> list[TennisResult]:
    """ITF weeks: a qualifying draw deciding by a match tiebreak (1-0 in the
    set score), a main draw by a full third set."""
    rng = random.Random(11)
    strength = {p: rng.gauss(0.0, 1.0) for p in range(1, PLAYERS + 1)}
    out: list[TennisResult] = []
    for d in range(n_days):
        for k in range(per_day):
            h, a = rng.sample(range(1, PLAYERS + 1), 2)
            home_won = rng.random() < 1.0 / (1.0 + math.exp(strength[a] - strength[h]))
            qualifying = rng.random() < 0.35
            sets = [(6, rng.randint(0, 4)), (rng.randint(0, 4), 6)]
            if rng.random() < 0.45:
                sets.append((1, 0) if qualifying else (6, rng.randint(0, 5)))
            else:
                sets[1] = (6, sets[1][0])
            if not home_won:
                sets = [(y, x) for x, y in sets]
            out.append(TennisResult(
                event_id=len(out) + 1, ts=T0 + d * DAY + k * 3000, tier="ITF",
                surface="clay", home_id=h, away_id=a, home_won=home_won,
                sets=tuple(sets), minutes=95.0, completed=True,
                tournament=TOURNAMENTS[(d // 7) % len(TOURNAMENTS)],
                qualifying=qualifying))
    return out


def _tennis_played(history: list[TennisResult]) -> list[Played]:
    return [Played(
        event_id=r.event_id, timestamp=r.ts, home_id=r.home_id,
        away_id=r.away_id, sport="tennis", competition_id=r.tournament,
        values={"games": (float(sum(x for x, _ in r.sets)),
                          float(sum(y for _, y in r.sets)))},
        tennis=TennisContext("ITF Men", "Clay", False, 3,
                             round_name="Qualifications" if r.qualifying
                             else "Round of 32",
                             competition_name="M25 Somewhere"))
        for r in history]


def _tennis_rows(history: list[TennisResult], decider: bool,
                 emit_from: int) -> list[cfc.SettledRow]:
    rating = RatingReplay(history, TENNIS_COEF, tuple(FEATURES),
                          games_decider=decider)
    return list(iter_rows(_tennis_played(history), TENNIS_BASELINES, rating,
                          emit_from=emit_from))


def test_off_the_decider_changes_no_tennis_row() -> None:
    history = _tennis_history(n_days=40)
    start = T0 + 35 * DAY
    plain = list(iter_rows(_tennis_played(history), TENNIS_BASELINES,
                           RatingReplay(history, TENNIS_COEF, tuple(FEATURES)),
                           emit_from=start))
    assert plain and _tennis_rows(history, False, start) == plain


def test_the_decider_moves_games_total_and_games_won_for_only() -> None:
    history = _tennis_history()
    start = T0 + 74 * DAY
    off = {_key(r): r for r in _tennis_rows(history, False, start)}
    on = _tennis_rows(history, True, start)
    moved = {r.market for r in on if off.get(_key(r)) != r}
    assert moved == {"games_total", "games_won_for"}
    assert {r.market for r in on} >= {"handicap_games", "most_games"}
    for r in on:
        if r.market not in ("games_total", "games_won_for"):
            assert off[_key(r)] == r


def test_games_rows_are_priced_as_sheet_prices_them_with_the_decider() -> None:
    history = _tennis_history()
    start = T0 + 74 * DAY
    played = _tennis_played(history)
    rows = _tennis_rows(history, True, start)
    constants = cfc._load_engine_constants()
    k = cfc.k_centre_for("tennis", constants)
    checked = {"games_total": 0, "games_won_for": 0}
    models: dict[int, object] = {}
    for match in [m for m in played if m.timestamp >= start][:60]:
        cut = match.timestamp - match.timestamp % DAY
        # SHEET: the decider built for the day, read for the fixture
        fd = tgd.build(history, cut).for_fixture(
            home_id=match.home_id, away_id=match.away_id,
            category_name="ITF Men", competition_id=match.competition_id,
            round_name=match.tennis.round_name if match.tennis else None,
            competition_name="M25 Somewhere")
        if cut not in models:
            models[cut] = build_model(history, TENNIS_COEF, cut)
        fc = models[cut].forecast(  # type: ignore[attr-defined]
            match.home_id, match.away_id, "ITF Men", "Clay",
            datetime.fromtimestamp(match.timestamp, UTC))
        if fc is None:
            continue
        fc = fc.with_games_decider(fd.q, fd.full_weights)
        mine = [r for r in rows if r.event_id == match.event_id]
        before = [m for m in played if m.timestamp < match.timestamp]
        home = [(m.event_id, m.timestamp, sum(m.values["games"])) for m in before
                if match.home_id in (m.home_id, m.away_id)][-cfc.SAMPLE_N:]
        away = [(m.event_id, m.timestamp, sum(m.values["games"])) for m in before
                if match.away_id in (m.home_id, m.away_id)][-cfc.SAMPLE_N:]
        seen: set[int] = set()
        pool = []
        for e, ts, v in (*home, *away):
            if e not in seen:
                seen.add(e)
                pool.append((e, ts, v))
        for r in mine:
            if r.market == "games_won_for":
                side = "side_a" if r.subject == str(match.home_id) else "side_b"
                want = fc.read("games_won_for", side, r.line, r.direction)
                assert want is not None
                assert r.p_central == pytest.approx(round(want, 6), abs=1e-9)
                checked["games_won_for"] += 1
            elif r.market == "games_total":
                recount = fd.recount(_obs(pool))
                n = len(pool)
                c_mean = statistics.mean(recount.values)
                c_var = statistics.variance(recount.values)
                prior = fd.prior(21.0, tier_key("ITF Men", "Clay"))
                assert prior is not None
                centre = n / (n + k) * c_mean + k / (n + k) * prior
                sd = sheet_predictive_sd("games_total", "tennis", c_mean, c_var,
                                         n, centre, None)
                p_raw = sheet_count_p_raw(
                    "games_total", centre, sd,
                    winning_boundary(r.line, r.direction), r.direction, None)
                p_rating = fc.read("games_total", None, r.line, r.direction)
                assert p_rating is not None
                want = (W_GAMES_TOTAL_RATING * p_rating
                        + (1 - W_GAMES_TOTAL_RATING) * p_raw)
                assert r.p_central == pytest.approx(round(want, 6), abs=1e-9)
                # the row's sample fields stay as played
                assert r.sample_mean == round(
                    statistics.mean(v for _, _, v in pool), 4)
                checked["games_total"] += 1
    assert all(v > 20 for v in checked.values()), checked


def test_the_decider_reads_only_matches_before_the_day() -> None:
    history = _tennis_history(n_days=40)
    target = next(r for r in history if r.ts >= T0 + 35 * DAY + 3 * 3000)
    cut = target.ts - target.ts % DAY
    rating = RatingReplay(history, TENNIS_COEF, tuple(FEATURES),
                          games_decider=True)
    match = next(m for m in _tennis_played(history)
                 if m.event_id == target.event_id)
    got = rating.fixture_decider(match)
    # every match from the day on scrambled into a match tiebreak: no move
    scrambled = [TennisResult(**{**r.__dict__, "sets": ((6, 0), (0, 6), (1, 0))})
                 if r.ts >= cut else r for r in history]
    again = RatingReplay(scrambled, TENNIS_COEF, tuple(FEATURES),
                         games_decider=True).fixture_decider(match)
    assert got is not None and again is not None
    assert (got.q, got.key_n, got.pool_n) == (again.q, again.key_n, again.pool_n)
    assert got.qualifying == (target.qualifying is True)


# --------------------------------------------------------------------------
# the flags: refusals, the record, prepare_refit
# --------------------------------------------------------------------------


@pytest.mark.parametrize(("argv", "message"), [
    (["--markets", "corners_1h_for"], "--markets needs --players skip"),
    (["--tennis-games-decider", "--tennis-rating", "skip"],
     "--tennis-games-decider needs --tennis-rating include"),
    (["--sports", "hockey", "--players", "skip"], "--sports"),
])
def test_the_replay_refuses_a_bad_combination(
        monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
        argv: list[str], message: str) -> None:
    monkeypatch.setattr(sys, "argv", ["calibrate_from_cache.py", *argv])
    with pytest.raises(SystemExit):
        cfc.main()
    assert message in capsys.readouterr().err


def test_rebuild_passes_the_two_flags_and_records_them(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    _db(paths.db_path)
    seen: list[list[str]] = []
    inner = _fake_calibrate(paths.db_path)

    def runner(cmd: Sequence[str], env: dict[str, str], log: Path | None
               ) -> tuple[int, list[str]]:
        seen.append(list(cmd))
        return inner(cmd, env, log)

    with pytest.raises(pr.RefitError, match="sofa_football_sample_window.json"):
        pr.rebuild_cache_rows(paths, dry_run=False, confirm=True, runner=runner,
                              require_db_backup=False, football_sample_window=True)
    with pytest.raises(pr.RefitError, match="--tennis-games-decider"):
        pr.rebuild_cache_rows(paths, dry_run=False, confirm=True, runner=runner,
                              require_db_backup=False, tennis_rating=False,
                              tennis_games_decider=True)
    (paths.config_dir / "sofa_football_sample_window.json").write_text(
        '{"families": {"shots_for": {"n": 10, "half_life": 3, "k": 40}}}')
    report = pr.rebuild_cache_rows(
        paths, dry_run=False, confirm=True, runner=runner,
        require_db_backup=False, football_sample_window=True,
        tennis_games_decider=True)
    assert "--football-sample-window" in seen[-1]
    assert "--tennis-games-decider" in seen[-1]
    assert report["football_sample_window"] and report["tennis_games_decider"]
    rules = pr.read_replay_rules(paths)
    assert rules is not None
    assert rules["flags"]["football_sample_window"] is True
    assert rules["flags"]["tennis_games_decider"] is True


def test_an_install_warns_until_the_staged_fit_carries_both_flags(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from bet.sofa import epochs
    on = datetime(2026, 12, 6, tzinfo=UTC)
    monkeypatch.setattr(epochs, "FOOTBALL_SAMPLE_WINDOW_FROM_UTC", on)
    monkeypatch.setattr(epochs, "TENNIS_GAMES_DECIDER_FORMAT_FROM_UTC", on)
    at = on - timedelta(hours=3)

    def warned(flags: dict[str, bool]) -> set[str]:
        doc = {"fitted_from": {"replay_rules": {"flags": flags}}}
        refusals, warnings = pr.replay_switch_gaps(doc, at=at, config_dir=tmp_path)
        assert not [r for r in refusals if "SAMPLE_WINDOW" in r
                    or "DECIDER" in r]
        return {w.split(" ", 1)[0] for w in warnings} & {
            "FOOTBALL_SAMPLE_WINDOW", "TENNIS_GAMES_DECIDER_FORMAT"}

    assert warned({}) == {"FOOTBALL_SAMPLE_WINDOW", "TENNIS_GAMES_DECIDER_FORMAT"}
    assert warned({"football_sample_window": True}) == {
        "TENNIS_GAMES_DECIDER_FORMAT"}
    assert warned({"football_sample_window": True,
                   "tennis_games_decider": True}) == set()
