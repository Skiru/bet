"""epochs.BB_NBA_SHAPE (statistics-first run 2026-12-04, sports_models): an
NBA game (uniqueTournament 132) splits its regulation centre by the NBA's own
quarter shares (365 days before the cut) and simulates with the freshness
factor x 1.1; the spread and every other league unchanged.

Off (the switch None, build_model's default) is the old model byte for byte;
on is the replay arm `bb_nbak` (data/stat_2026-12-04/sports_models/
wf_dist.py --nba-shares --nba-noise 1.1): a copy of the pooled model with the
NBA's shares (dataclasses.replace) and the noise times 1.1, re-implemented
below as the replay wrote it. Checked against the replay's own output on the
real history before this test was written (data/stat_2026-12-04/
nba_shape_impl/check_replay.py: 326 NBA games 2025-11-01..12-20, p_win,
p_lose, noise and the simulated quarter values identical; 1,141 other
games identical).
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from bet.sofa import epochs
from bet.sofa import score_model as sm
from bet.sofa.shadow import SPORTS, ShadowLine
from scripts.sofa import fit_sport_confidence as fsc
from scripts.sofa import run_sport_confidence as rsc

BB = SPORTS["basketball"]
NBA = sm.BB_NBA_SHAPE_COMPETITION
OTHER = 5
DAY = 86400
T0 = 1_700_000_000
NBA_H = (30.0, 28.0, 27.0, 25.0)
NBA_A = (26.0, 27.0, 28.0, 24.0)


def _game(i: int, ts: int, comp: int, home: int, away: int,
          qh: tuple[float, ...], qa: tuple[float, ...]) -> sm.FootballResult:
    values = {sm.period_metric(k + 1): (qh[k], qa[k]) for k in range(len(qh))}
    values[sm.REG_METRIC["basketball"]] = (sum(qh), sum(qa))
    return sm.FootballResult(i, ts, comp, home, away, values)


def _history(nba_games: int = 250) -> list[sm.FootballResult]:
    out: list[sm.FootballResult] = []
    i = 0
    # NBA games older than 365 days before the newest NBA game: out of the
    # NBA's shares (and of the pooled ones)
    for j in range(40):
        out.append(_game(i, T0 + j * 600, NBA, 1 + j % 10, 11 + j % 10,
                         (40.0, 20.0, 20.0, 20.0), (40.0, 20.0, 20.0, 20.0)))
        i += 1
    start = T0 + 500 * DAY
    for j in range(nba_games):
        ts = start + j * DAY
        out.append(_game(i, ts, NBA, 1 + j % 10, 11 + (j * 3) % 10, NBA_H, NBA_A))
        i += 1
        # an NBA game without its fourth quarter: out of the NBA's shares
        if j % 50 == 0:
            out.append(_game(i, ts + 60, NBA, 1 + j % 10, 11 + j % 10,
                             (31.0, 29.0, 33.0), (25.0, 26.0, 27.0)))
            i += 1
        out.append(_game(i, ts + 120, OTHER, 101 + j % 10, 111 + (j * 7) % 10,
                         (20.0, 21.0, 19.0, 18.0), (19.0, 18.0, 20.0, 17.0)))
        i += 1
    out.sort(key=lambda r: (r.ts, r.event_id))
    return out


def _cut(history: list[sm.FootballResult]) -> int:
    return history[-1].ts + DAY


def test_the_switch_reads_the_day_and_the_clock(
        monkeypatch: pytest.MonkeyPatch) -> None:
    # ON 2026-12-04 16:30Z (operator "włączyć już dzisiaj")
    assert epochs.BB_NBA_SHAPE_FROM_UTC == datetime(2026, 12, 4, 16, 30, tzinfo=UTC)
    assert not epochs.bb_nba_shape("2026-12-04", datetime(2026, 12, 4, 16, 29, tzinfo=UTC))
    assert epochs.bb_nba_shape("2026-12-04", datetime(2026, 12, 4, 16, 30, tzinfo=UTC))
    assert not epochs.bb_nba_shape("2026-12-03", datetime(2026, 12, 4, 17, tzinfo=UTC))
    monkeypatch.setattr(epochs, "BB_NBA_SHAPE_FROM_UTC", None)
    assert not epochs.bb_nba_shape("2026-12-05", datetime(2026, 12, 6, tzinfo=UTC))
    assert epochs.BB_NBA_SHAPE == "bb_nba_shape_v1"
    assert epochs.BB_NBA_SHAPE_LEG_FIELD == "bb_nba_shape_rule"
    sw = datetime(2026, 12, 5, 0, 0, tzinfo=UTC)
    monkeypatch.setattr(epochs, "BB_NBA_SHAPE_FROM_UTC", sw)
    assert epochs.bb_nba_shape("2026-12-05", datetime(2026, 12, 5, 6, tzinfo=UTC))
    # D-1's sport day after the clock (its late window to 05:00Z) stays off
    assert not epochs.bb_nba_shape("2026-12-04", datetime(2026, 12, 5, 1, tzinfo=UTC))
    assert not epochs.bb_nba_shape("2026-12-05", datetime(2026, 12, 4, 23, tzinfo=UTC))


def test_the_constants_are_the_replays() -> None:
    assert (NBA, sm.BB_NBA_SHAPE_WINDOW_S, sm.BB_NBA_SHAPE_MIN_GAMES,
            sm.BB_NBA_SHAPE_NOISE) == (132, 365 * 86400, 200, 1.1)


def test_off_is_the_old_model_byte_for_byte() -> None:
    history = _history()
    cut = _cut(history)
    default = sm.build_model(history, BB, cut, strict_league_rate=True)
    off = sm.build_model(history, BB, cut, strict_league_rate=True,
                         nba_shape=False)
    assert default.comp_shares == {} and default.comp_noise == {}
    assert off.comp_shares == {} and off.comp_noise == {}
    for comp, home, away in ((NBA, 1, 14), (OTHER, 101, 118)):
        exp = default.expected(comp, home, away)
        assert exp is not None and exp == off.expected(comp, home, away)
        for fresh in (True, False):
            want = default.noise_mult(home, away, cut) if fresh else 1.0
            assert default.game_noise(comp, home, away, cut, fresh) == want
        assert default.game_noise(None, home, away, cut, False) == 1.0


def test_on_reads_the_nbas_own_shares_and_noise_only_for_the_nba() -> None:
    history = _history()
    cut = _cut(history)
    off = sm.build_model(history, BB, cut, strict_league_rate=True)
    on = sm.build_model(history, BB, cut, strict_league_rate=True,
                        nba_shape=True)
    # hand-checked: 250 NBA games with all four quarters in the window
    assert on.comp_shares[NBA] == (tuple(x / 110.0 for x in NBA_H),
                                   tuple(x / 105.0 for x in NBA_A))
    assert on.comp_noise == {NBA: 1.1}
    # the pooled shares and the spread are the off model's
    assert on.shares == off.shares
    assert on.period_sd == off.period_sd
    assert on.params == off.params
    assert on.ref_total == off.ref_total
    # another league: as before, byte for byte
    assert on.expected(OTHER, 101, 118) == off.expected(OTHER, 101, 118)
    assert (on.game_noise(OTHER, 101, 118, cut, True)
            == off.game_noise(OTHER, 101, 118, cut, True))
    # the NBA: the same centre, split by its own shares
    e_on, e_off = on.expected(NBA, 1, 14), off.expected(NBA, 1, 14)
    assert e_on is not None and e_off is not None
    for side in (0, 1):
        total = sum(e_off[side]) / sum(off.shares[side])
        assert sum(e_on[side]) == pytest.approx(total, rel=1e-12)
        for got, share in zip(e_on[side], on.comp_shares[NBA][side], strict=True):
            assert got == pytest.approx(total * share, rel=1e-12)
    assert e_on != e_off
    base = off.noise_mult(1, 14, cut)
    assert on.game_noise(NBA, 1, 14, cut, True) == base * 1.1
    assert on.game_noise(NBA, 1, 14, cut, False) == 1.1


def test_below_the_minimum_the_installed_model_stays_whole() -> None:
    """The measurement's arm falls back to the installed model below 200 NBA
    games (wf_dist.nba_variant -> None): no shares, no noise, so no leg
    marker either."""
    history = _history(nba_games=150)
    on = sm.build_model(history, BB, _cut(history), nba_shape=True)
    assert NBA not in on.comp_shares
    assert on.comp_noise == {}
    assert sm.nba_shares(history, 4) is None


def test_other_sports_never_read_it() -> None:
    hk = [sm.FootballResult(
        i, T0 + i * DAY, NBA, 100 + i % 4, 200 + i % 4,
        {**{f"p{k}_for": (1.5, 0.5) for k in (1, 2, 3)},
         sm.REG_METRIC["hockey"]: (4.5, 1.5)}) for i in range(300)]
    model = sm.build_model(hk, SPORTS["hockey"], T0 + 400 * DAY, nba_shape=True)
    assert model.comp_shares == {} and model.comp_noise == {}


def _replay_bb_nbak(model: sm.ScoreModel, history: list[sm.FootballResult],
                    cut: int) -> sm.ScoreModel:
    """wf_dist.nba_variant(..., shares_only=True), as the replay wrote it."""
    k = 4
    nba = [r for r in history if r.ts < cut and r.competition_id == NBA
           and all(sm.period_metric(i + 1) in r.values for i in range(k))]
    last = nba[-1].ts
    th, ta = [0.0] * k, [0.0] * k
    for r in nba:
        if r.ts >= last - 365 * 86400:
            for i in range(k):
                vh, va = r.values[sm.period_metric(i + 1)]
                th[i] += vh
                ta[i] += va
    shares = (tuple(x / sum(th) for x in th), tuple(x / sum(ta) for x in ta))
    return dataclasses.replace(model, shares=shares)


def test_on_is_the_replay_arm_for_a_hand_checked_game() -> None:
    history = _history()
    cut = _cut(history)
    pooled = sm.build_model(history, BB, cut, strict_league_rate=True)
    pooled.recent = pooled.recent or {}
    replay = _replay_bb_nbak(pooled, history, cut)
    on = sm.build_model(history, BB, cut, strict_league_rate=True,
                        nba_shape=True)
    on.recent = on.recent or {}
    home, away, seed = 3, 16, 424242
    exp_r = replay.expected(NBA, home, away, cut)
    exp_on = on.expected(NBA, home, away, cut)
    assert exp_r is not None and exp_r == exp_on
    nm_r = pooled.noise_mult(home, away, cut) * 1.1  # nm *= args.nba_noise
    nm_on = on.game_noise(NBA, home, away, cut, True)
    assert nm_on == nm_r
    sims_r = replay.simulate(exp_r[0], exp_r[1], seed=seed, n=400, noise_mult=nm_r)
    sims_on = on.simulate(exp_on[0], exp_on[1], seed=seed, n=400, noise_mult=nm_on)
    assert [(g.t1_periods, g.t2_periods, g.winner) for g in sims_r] == \
        [(g.t1_periods, g.t2_periods, g.winner) for g in sims_on]
    # and the NBA game's Q4 total line moves off the pooled model's
    q4 = ShadowLine("1", 788, "quarter_total", 4, "", 50.5, "OVER", 1.9)
    exp_off = pooled.expected(NBA, home, away, cut)
    assert exp_off is not None
    sims_off = pooled.simulate(exp_off[0], exp_off[1], seed=seed, n=400,
                               noise_mult=pooled.noise_mult(home, away, cut))
    p_on = sm.line_probability(q4, sims_on, BB)
    p_off = sm.line_probability(q4, sims_off, BB)
    assert p_on is not None and p_off is not None and p_on != p_off


def test_sport_confidence_builds_with_the_rule_of_its_day(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(epochs, "BB_NBA_SHAPE_FROM_UTC", None)  # off first
    seen: list[tuple[str, Any]] = []

    def fake_build_model(history: Any, sport: Any, cut: Any, *_a: Any,
                         **kw: Any) -> Any:
        seen.append((sport.key, kw.get("nba_shape", "absent")))
        return SimpleNamespace()

    monkeypatch.setattr(sm, "build_model", fake_build_model)
    monkeypatch.setattr(sm, "load_events", lambda db, sp: {})
    monkeypatch.setattr(rsc.scf.TeamGames, "build",
                        classmethod(lambda cls, events, sp, **_k: None))
    rsc.DbForecaster("x.db", datetime(2026, 12, 5, 6, tzinfo=UTC),
                     "2026-12-05")._shadow_model("basketball")
    monkeypatch.setattr(epochs, "BB_NBA_SHAPE_FROM_UTC",
                        datetime(2026, 12, 5, tzinfo=UTC))
    for at, day, sport in (
            (datetime(2026, 12, 5, 6, tzinfo=UTC), "2026-12-05", "basketball"),
            (datetime(2026, 12, 5, 1, tzinfo=UTC), "2026-12-04", "basketball"),
            (datetime(2026, 12, 4, 20, tzinfo=UTC), "2026-12-04", "basketball"),
            (datetime(2026, 12, 5, 6, tzinfo=UTC), "2026-12-05", "hockey")):
        rsc.DbForecaster("x.db", at, day)._shadow_model(sport)
    # off: the old call (no keyword at all)
    assert seen == [("basketball", "absent"), ("basketball", True),
                    ("basketball", "absent"), ("basketball", "absent"),
                    ("hockey", "absent")]


def test_the_leg_marker_names_the_nba_score_model_sides() -> None:
    history = _history()
    cut = _cut(history)
    at = datetime(2026, 12, 5, 6, tzinfo=UTC)
    fc = rsc.DbForecaster(db_path="x.db", at=at, date="2026-12-05")
    winner = SimpleNamespace(market_id=759)
    player = SimpleNamespace(market_id=200985)
    nba_fx = {"competition_id": NBA}
    other_fx = {"competition_id": OTHER}
    assert fc.nba_shape_rule("basketball", nba_fx, winner) == {}  # not built
    fc._shadow["basketball"] = (  # type: ignore[assignment]
        sm.build_model(history, BB, cut, nba_shape=True), None)
    assert fc.nba_shape_rule("basketball", nba_fx, winner) == {
        "bb_nba_shape_rule": "bb_nba_shape_v1"}
    assert fc.nba_shape_rule("basketball", other_fx, winner) == {}
    assert fc.nba_shape_rule("basketball", {"competition_id": None}, winner) == {}
    assert fc.nba_shape_rule("basketball", nba_fx, player) == {}
    assert fc.nba_shape_rule("hockey", nba_fx, SimpleNamespace(market_id=623)) == {}
    fc._shadow["basketball"] = (  # type: ignore[assignment]
        sm.build_model(history, BB, cut), None)
    assert fc.nba_shape_rule("basketball", nba_fx, winner) == {}


def test_the_sport_refit_warns_it_does_not_replay_it(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(epochs, "BB_NBA_SHAPE_FROM_UTC", None)  # off first
    assert fsc.unreplayed_switches("basketball", "2026-12-06") == []
    monkeypatch.setattr(epochs, "BB_NBA_SHAPE_FROM_UTC",
                        datetime(2026, 12, 5, tzinfo=UTC))
    (line,) = fsc.unreplayed_switches("basketball", "2026-12-06")
    assert line.startswith("BB_NBA_SHAPE is on for 2026-12-06")
    assert fsc.unreplayed_switches("basketball", "2026-12-04") == []
    assert fsc.unreplayed_switches("hockey", "2026-12-06") == []
