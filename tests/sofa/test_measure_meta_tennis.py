"""Tennis adapter of the metadata study (scripts/sofa/measure_meta_tennis.py):
T1 walks as of t_b - 4 h (tournament belief, S / R, cells), the indoor cell,
line / count reads, outcomes (s.8.4, s.13). Synthetic, offline."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from bet.sofa import tennis_point_model as tpm
from scripts.sofa import measure_meta as mm
from scripts.sofa import measure_meta_tennis as mt

H = 3600
T0 = mm._ep("2025-03-03")


def _m(eid: int, ts: int, home: int, away: int, won: int = 40, tour: int = 7,
       sets: tuple[tuple[int, int], ...] = ((6, 4), (7, 6))) -> tpm.PointMatch:
    sv = tpm.SideServe(64, won, 5, 2, (3, 2), (1, 1))
    return tpm.PointMatch(eid, ts, "ITF", "hard", False, tour, home, away, True,
                          sets, True, 3, False, sv, replace(sv, won=60 - won // 2))


def test_t_b_is_midnight_utc() -> None:
    assert mt.t_b_of(T0 + 13 * H) == T0


def test_surface_cell_keeps_indoor_apart_and_bare_hard_unknown() -> None:
    assert mt.surface_cell("hard", "Hardcourt indoor") == "hard_indoor"
    assert mt.surface_cell("hard", "Hard") == "hard_unknown"
    assert mt.surface_cell("clay", "Red clay") == "clay"


def _recs(n: int = 16) -> list[dict[str, Any]]:
    rng = np.random.default_rng(0)
    out = []
    for i in range(n):
        ts = T0 + i * 5 * H  # several matches a day, same tournament
        out.append({"ts": ts, "t_b": mt.t_b_of(ts), "won": float(rng.integers(30, 50)),
                    "eid": i + 1, "home": 1 + i % 3, "away": 10 + i % 4})
    return out


def _feat(tvar: float) -> Any:
    def f(rs: list[dict[str, Any]]) -> list[float]:
        ms = [_m(r["eid"], r["ts"], r["home"], r["away"], int(round(r["won"])) % 64)
              for r in rs]
        fc = mt.walk(ms, {m.event_id for m in ms}, mt.candidate_model(tvar))
        return [fc[m.event_id].home.serve_logit for m in ms]

    return f


@pytest.mark.parametrize("tvar", [0.0, 0.05])
def test_walk_is_as_of_t_b_minus_4h(tvar: float) -> None:
    recs = _recs()
    for r in (3, 7, 11, 15):
        assert mm.as_of_invariant(_feat(tvar), recs, r, ["won"], back_h=mt.CUT_H)


def test_same_day_round_does_not_move_the_tournament_belief() -> None:
    a = _m(1, T0 + 10 * H, 1, 2, won=50)
    b = _m(2, T0 + 15 * H, 3, 4)
    for won in (20, 60):
        fc = mt.walk([replace(a, home=replace(a.home, won=won)), b], {2},  # type: ignore[arg-type]
                     mt.candidate_model(0.05))
        assert fc[2].home.serve_logit == pytest.approx(
            mt.walk([b], {2}, mt.candidate_model(0.05))[2].home.serve_logit)


def test_candidate_at_tvar_zero_without_indoor_is_the_base() -> None:
    ms = [_m(i, T0 + i * 20 * H, 1 + i % 2, 3 + i % 2) for i in range(1, 8)]
    want = {m.event_id for m in ms}
    b = mt.walk(ms, want, mt.base_model())
    c = mt.walk(ms, want, mt.candidate_model(0.0))
    assert all(b[e] == c[e] for e in want)


def test_quantile_lines_totals_and_handicaps() -> None:
    v = np.arange(10, dtype=float)
    mask = np.ones(10)
    assert mt.quantile_lines(v, mask, False) == [2.5, 4.5, 6.5]
    assert mt.quantile_lines(v, mask, True) == [-6.5, -4.5, -2.5]


def test_t1_outcomes_lines_and_counts() -> None:
    m = _m(1, T0, 1, 2)
    lines = [("games_set1_total", 95, 9.5), ("handicap_games_won_set2", -15, -1.5)]
    y = mt.t1_outcomes(m, lines)
    assert y[("games_set1_total", 95, -1)] == 1.0  # 6 + 4 = 10
    assert y[("handicap_games_won_set2", -15, 0)] == 0.0  # 7 - 6 - 1.5 < 0
    assert y[("aces_for", 0, 0)] == 5.0
    assert y[("aces_total", 0, -1)] == 10.0
    assert y[("serve_points_set1_for", 0, 1)] == 4.0  # set aces 3 + set dfs 1
    no_stats = replace(m, home=None, away=None)
    assert not any(k[0] in mt.SERVE_KEYS for k in mt.t1_outcomes(no_stats, lines))


def test_serve_moments_mean_is_points_times_rate() -> None:
    sv = tpm.SideForecast(0.5, 0.01, 0.1, 0.05, 100.0)
    f = tpm.MatchForecast(sv, replace(sv, ace_rate=0.02), False)
    sp = np.full((4, 3, 2), 30, dtype=np.int64)
    sp[:, 2, :] = 0  # the third set not played
    sim = tpm.SimResult(np.zeros((4, 3, 2), np.int64), np.full(4, 2, np.int64), sp,
                        np.ones(4, bool))
    mom = mt.serve_moments(f, sim, slice(0, 4))
    mu, var = mom[("aces_for", 0)]
    assert mu == pytest.approx(60 * 0.1)
    assert var == pytest.approx(6 + 36 / tpm.NB_SHAPE["aces"])
    assert mom[("aces_total", -1)][0] == pytest.approx(60 * 0.12)
    assert ("aces_set1_for", 1) in mom and ("aces_set3_for", 0) not in mom


def test_unimplemented_families_refuse_and_t1_placebo_refuses() -> None:
    ad = mt.TennisAdapter()
    assert isinstance(ad, mm.SportAdapter)
    for fam in mt.NOT_IMPLEMENTED:
        with pytest.raises(NotImplementedError):
            ad.baseline_rows(fam)
    with pytest.raises(NotImplementedError):
        ad.placebo_draw("T1", "K", 0, 0.01)
    assert math.isclose(mt.T1.tau or 0, 0.05)
