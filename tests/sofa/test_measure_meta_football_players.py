"""Offline tests of the F3 part of the metadata study's football adapter
(measure_meta_football_players): the Q3 tap helpers, the redistribution
feature (hand check, as-of invariance with mutations, K-XI) and the placebo
donor rules. Synthetic data only - no database, no tape file."""

from __future__ import annotations

import math
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from scripts.sofa import measure_meta as mm
from scripts.sofa import measure_meta_football as mf
from scripts.sofa import measure_meta_football_players as fp

DAY = 86400
T0 = mm._ep("2026-01-05") + 18 * 3600
POS = [0, 1, 1, 1, 1, 2, 2, 2, 3, 3, 3]  # G D D D D M M M F F F
COMP, SEASON, TEAM = 17, 500, 1


def _rec(eid: int, ts: int, starters: list[int], shots: dict[int, float],
         missing: frozenset[int] = frozenset(), has_key: bool = True,
         pos: list[int] | None = None) -> mf.SideRec:
    n = len(starters)
    vals = {s: [0.0] * n for s in fp.F3_STATS}
    vals["shot"] = [shots.get(p, 0.0) for p in starters]
    return mf.SideRec(
        eid=eid, ts=ts, team=TEAM, comp=COMP, season=SEASON, reserve=False,
        formation="4-3-3", has_missing_key=has_key, starters=list(starters),
        pos=list(pos or POS), minutes=[90.0] * n, values=vals,
        saves=[math.nan] * n, conceded=[math.nan] * n,
        squad=frozenset(starters), missing=missing)


def _history(n: int = 6) -> list[mf.SideRec]:
    """Team 1, players 1..11 every match; F players 9 / 10 one shot, the
    star 11 four shots, everyone else none."""
    xi = list(range(1, 12))
    return [_rec(100 + i, T0 + i * 3 * DAY, xi, {9: 1.0, 10: 1.0, 11: 4.0})
            for i in range(n)]


def _target(hist: list[mf.SideRec], today_xi: list[int],
            players: dict[tuple[int, str], int] | None = None,
            today_shots: dict[int, float] | None = None) -> fp.F3Target:
    ts = hist[-1].ts + 4 * DAY
    today = _rec(999, ts, today_xi, today_shots or {})
    return fp.F3Target(999, ts, TEAM, COMP, SEASON,
                       players or {(10, "player_shots_for"): 5}, today)


def _features(sides: list[mf.SideRec], tgt: fp.F3Target) -> dict[str, Any]:
    out = fp.f3_sweep(sides, [tgt], {})
    return out[(tgt.eid, tgt.team)]


# ---------------------------------------------------------------- Q3 tap helpers


def test_alpha_of_production_sd() -> None:
    assert fp.alpha_of(2.0, math.sqrt(2.0)) == pytest.approx(0.0)
    assert fp.alpha_of(2.0, 2.0) == pytest.approx(0.5)  # 4 = 2 + 0.5 * 4
    assert fp.alpha_of(2.0, 1.0) == 0.0  # below the Poisson floor: Poisson
    assert math.isnan(fp.alpha_of(0.0, 1.0))


def test_argv_is_track_a_with_the_live_player_flags() -> None:
    from scripts.sofa import measure_track_a_residuals as mta

    argv = fp.build_argv("copy.db")
    assert argv[:4] == ["calibrate_from_cache.py", "--db-path", "copy.db",
                        "--no-write"]
    i = argv.index("--players")
    assert argv[i + 1] == "include" and "skip" not in argv
    assert argv[i + 2: i + 2 + len(fp.PLAYER_FLAGS)] == list(fp.PLAYER_FLAGS)
    assert "--markets" not in argv
    rest = argv[4:i] + argv[i + 2 + len(fp.PLAYER_FLAGS):]
    j = rest.index("--derived")
    del rest[j: j + 2]
    team = list(mta.LIVE_FLAGS)
    k = team.index("--players")
    del team[k: k + 2]
    assert rest == team  # every team flag of Track A (Q2), same order


def test_player_tape_refuses_the_window_end() -> None:
    t = fp.PlayerTape()
    kw: dict[str, Any] = dict(ev=1, comp=1, team=1, opp=2, is_home=True,
                              player=7, market="player_shots_for", n=5, mean=1.0,
                              var=1.0, centre=1.2, sd=1.3, actual=2.0)
    t.add(ts=mm.END_TS - 1, **kw)
    with pytest.raises(ValueError):
        t.add(ts=mm.END_TS, **kw)
    cols = t.columns()
    assert len(t) == 1 and cols["alpha"][0] == pytest.approx(
        (1.3**2 - 1.2) / 1.2**2)


def _row(subject: str, market: str, p: float, n: int = 5, mean: float = 1.2,
         line: float = 0.5, direction: str = "OVER") -> SimpleNamespace:
    return SimpleNamespace(event_id=7, subject=subject, market=market, line=line,
                           direction=direction, p_central=p, sample_size=n,
                           sample_mean=mean)


def test_compare_rows_counts_every_difference() -> None:
    def price(m: str, c: float, sd: float, b: float, d: str) -> float:
        return c / 10 + b / 100 + (0.0 if d == "OVER" else 0.5)

    def boundary(line: float, d: str) -> float:
        return line + 0.5

    s = fp.Sampled(True, "a b", "player_shots_for", 5, 1.2, 1.0, 1.5, 1.4)
    sampled = {("a b", "player_shots_for"): s}
    good = round(price("", 1.5, 1.4, 1.0, "OVER"), 6)
    log = fp.EquivalenceLog()
    fp.compare_rows([_row("a b", "player_shots_for", good),
                     _row("a b", "player_assists_for", 0.3)],  # not F3: skipped
                    sampled, price, boundary, log)
    assert (log.rows, log.differing, log.missing_sample) == (1, 0, 0)
    fp.compare_rows([_row("a b", "player_shots_for", good + 1e-6),
                     _row("a b", "player_shots_for", good, n=6),
                     _row("c d", "player_shots_for", good)], sampled, price,
                    boundary, log)
    assert (log.rows, log.differing, log.missing_sample) == (3, 2, 1)
    assert not log.as_dict()["ok"]


# ---------------------------------------------------------------- the feature


def test_hand_check_star_absent_raises_the_others_share() -> None:
    """Rates (m = 8 toward the F x competition prior 2.0 / 90): players 9 /
    10 (6 starts, 1 shot) 22/14, the star 11 (6 starts, 4) 40/14, the
    replacement 12 (no start) the prior 2.0. S_typ = 6.0, S_today = 72/14:
    x_U = log(7 / 6) for player 10."""
    hist = _history()
    xi = [*range(1, 11), 12]
    f = _features(hist, _target(hist, xi))
    assert f["prof_U"] and f["S_U"]["shot"] == pytest.approx(72 / 14)
    assert f["typ"][(10, "player_shots_for")] == pytest.approx(6.0)
    x = fp.side_x(f, "U", 10, "player_shots_for")
    assert x == pytest.approx(math.log(7 / 6))
    # the typical XI today: x = 0
    f0 = _features(hist, _target(hist, list(range(1, 12))))
    assert fp.side_x(f0, "U", 10, "player_shots_for") == pytest.approx(0.0)


def test_k_is_the_k_xi_and_flags_a_starter_outside_it() -> None:
    hist = _history()
    xi = [*range(1, 11), 12]
    f = _features(hist, _target(hist, xi, {(10, "player_shots_for"): 5,
                                           (12, "player_shots_for"): 5}))
    # no K_persist: K-XI = the typical XI -> x_K = 0, U sees the change
    assert f["kxi"] == frozenset(range(1, 12))
    assert fp.side_x(f, "K", 10, "player_shots_for") == pytest.approx(0.0)
    assert fp.side_x(f, "U", 10, "player_shots_for") > 0
    assert 12 not in f["kxi"]  # stratum k_xi_miss; 12 has no sample: no x
    assert (12, "player_shots_for") not in f["typ"]


def test_k_persist_from_the_previous_match_removes_the_star() -> None:
    hist = _history()
    prev = hist[-1]
    # the star missed the previous match, listed as missing there
    hist[-1] = _rec(prev.eid, prev.ts, [*range(1, 11), 13], {9: 1.0, 10: 1.0},
                    missing=frozenset({11}))
    tgt = _target(hist, [*range(1, 11), 12])
    sch = {TEAM: [(r.ts, r.eid) for r in hist]}
    f = fp.f3_sweep(hist, [tgt], sch)[(tgt.eid, TEAM)]
    assert f["ksrc"] == "prev_list" and 11 not in f["kxi"]
    assert fp.side_x(f, "K", 10, "player_shots_for") > 0


@pytest.mark.parametrize("level", ["U", "K"])
def test_features_as_of_invariant_to_the_studied_and_later_matches(
        level: str) -> None:
    """Mutating the studied match's own statistics / missing list and adding
    a later match changes no feature and no placebo pool (as of t_b)."""
    hist = _history()
    xi = [*range(1, 11), 12]
    tgt = _target(hist, xi)
    base = _features([*hist, tgt.today], tgt)  # type: ignore[list-item]
    assert tgt.today is not None
    today2 = replace(tgt.today, values={**tgt.today.values,
                                        "shot": [99.0] * 11},
                     missing=frozenset({1, 2, 3}))
    later = _rec(5000, tgt.ts + 2 * DAY, list(range(1, 12)), {11: 50.0})
    tgt2 = replace(tgt, today=today2)
    mut = _features([*hist, today2, later], tgt2)
    for key in ("S_U", "S_K", "typ", "pool", "kxi", "c_U", "c_K"):
        assert mut[key] == base[key], key
    assert fp.side_x(mut, level, 10, "player_shots_for") == fp.side_x(
        base, level, 10, "player_shots_for")
    # mutation check: changing an EARLIER match does move the feature
    hist2 = [*hist[:-1], _rec(hist[-1].eid, hist[-1].ts, list(range(1, 12)),
                              {9: 1.0, 10: 1.0, 11: 30.0})]
    moved = _features(hist2, tgt)
    assert moved["typ"] != base["typ"]


# ---------------------------------------------------------------- placebo donors


def _pool_feature(c: int = 1) -> dict[str, Any]:
    ts = T0 + 100 * DAY
    pool = [(T0 + i * DAY, 10 + i, i % 3, {"shot": 5.0 + i}) for i in range(12)]
    pool.append((ts + DAY, 99, c, {"shot": 1.0}))  # later: never a donor
    return {"c_U": c, "c_K": None, "pool": pool, "ts": ts}


def test_donor_is_earlier_three_back_and_differs_by_the_same_count() -> None:
    f = _pool_feature(c=1)
    ts = int(f["ts"])
    eligible = sorted((t, e) for t, e, d, _ in f["pool"] if d == 1 and t < ts)
    allowed = set(eligible[: len(eligible) - 2])
    seen = set()
    for seed in range(200):
        d = fp.donor_of(f, "U", ts, 777, np.random.default_rng(seed))
        assert d is not None
        assert (d[0], d[1]) in allowed
        seen.add(d[1])
    assert len(seen) == len(allowed)
    assert fp.donor_of(f, "K", ts, 777, np.random.default_rng(0)) is None
    # nobody admissible (count 5 nowhere): no draw
    f["c_U"] = 5
    assert fp.donor_of(f, "U", ts, 777, np.random.default_rng(0)) is None


class _FakeAdapter:
    def __init__(self, events: list[int]) -> None:
        self.events = events

    def _q1_events(self) -> dict[str, np.ndarray]:
        n = len(self.events)
        return {"event_id": np.array(self.events), "home_id": np.ones(n, int),
                "away_id": np.full(n, 2), "home_reserve": np.zeros(n, bool),
                "away_reserve": np.zeros(n, bool)}


def test_placebo_one_donor_per_side_and_strictly_earlier() -> None:
    ts = mm.PERIODS["F3"].dev_start + 50 * DAY
    cols = {
        "ev": np.array([999, 999]), "ts": np.array([ts, ts]),
        "comp": np.array([COMP, COMP]), "team": np.array([1, 1]),
        "opp": np.array([2, 2]), "is_home": np.array([1, 1]),
        "player": np.array([9, 10]), "market": np.array([0, 2]),
        "n": np.array([5, 5]), "mean": np.array([1.0, 1.0]),
        "var": np.array([1.0, 1.0]), "centre": np.array([1.1, 1.3]),
        "sd": np.array([1.2, 1.2]), "alpha": np.array([0.1, 0.1]),
    }
    pool = [(ts - (20 - i) * DAY, 10 + i, 1, {"shot": 4.0 + i, "foul": 9.0 + i})
            for i in range(10)]
    feats = {(999, 1): {"ksrc": "none", "prof_U": True, "prof_K": True,
                        "kxi": frozenset(range(1, 12)), "c_U": 1, "c_K": 0,
                        "S_U": {"shot": 5.0, "foul": 10.0},
                        "S_K": {"shot": 6.0, "foul": 10.0}, "pool": pool,
                        "typ": {(9, "player_shots_for"): 6.0,
                                (10, "player_fouls_for"): 11.0}}}
    part = fp.F3Part(_FakeAdapter([999]), tape=(cols, np.array([1.0, 2.0])),
                     feats=feats)
    rows = part.baseline_rows()
    assert [r.subject for r in rows] == [9, 10] and rows[0].cluster == 1
    x = part.feature_rows("U")
    assert x[rows[0].key] == (pytest.approx(math.log(6.0 / 5.0)),)
    assert x[rows[1].key] == (pytest.approx(math.log(11.0 / 10.0)),)
    draws = part.placebo_draw("U", seed=3)
    assert {d.donor_event_id for d in draws.values()} == {
        next(iter(draws.values())).donor_event_id}
    mm.check_draws(mm.Frame(
        event_id=np.array([r.event_id for r in rows]),
        ts=np.array([r.ts for r in rows]), t_b=np.array([r.t_b for r in rows]),
        competition=np.array([COMP, COMP]),
        market=np.array([r.market for r in rows]),
        subject=np.array([r.subject for r in rows]),
        side=np.array([0, 0]), centre=np.array([1.1, 1.3]),
        dispersion=np.array([0.1, 0.1]), n_sample=np.array([5, 5]),
        cluster=np.array([1, 1]), aux=np.full(2, np.nan),
        split=np.array(["dev", "dev"])), draws)
    d0 = draws[rows[0].key]
    sums = next(s for t, e, _c, s in pool if e == d0.donor_event_id)
    assert d0.x[0] == pytest.approx(math.log(6.0 / sums["shot"]))
    # K: c_K = 0 is nowhere in the pool -> no draw
    assert part.placebo_draw("K", seed=3) == {}
    strata = part.strata({})
    assert strata["k_xi_miss"][rows[0].key] == "in_k_xi"
