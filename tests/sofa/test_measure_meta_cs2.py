"""CS2 adapter of the metadata study (scripts/sofa/measure_meta_cs2.py):
as-of invariance, the 4 h cut, placebo donors strictly earlier, C1 / C2
feature definitions (s.8.5, s.13). Synthetic, offline."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from bet.sofa import cs2_engine
from scripts.sofa import measure_meta as mm
from scripts.sofa import measure_meta_cs2 as mc

H = 3600
T0 = mm._ep("2026-02-02") + 5 * H


def _series(
    eid: int, ts: int, home: int, away: int, lh: Sequence[int], la: Sequence[int],
    tournament: str = "CCT Europe Group Stage", best_of: int = 3,
    score: tuple[int, int] = (2, 1),
) -> mc.Series:
    return mc.Series(
        eid, ts, mc.t_b_of(ts), home, away, best_of, score[0], score[1], tournament,
        1, tuple(lh), tuple(la), ((1, True), (2, False), (3, True)),
        ((1, 0.55), (2, 0.55), (3, 0.55)), 0.6, 0.55, tuple(lh), tuple(la), 0.0, 20,
    )


def _history(n: int = 30, seed: int = 0) -> list[mc.Series]:
    """Teams 1 and 2 meet others daily; team 1 swaps a player at random."""
    rng = np.random.default_rng(seed)
    out: list[mc.Series] = []
    five1, five2 = [10, 11, 12, 13, 14], [20, 21, 22, 23, 24]
    nxt = 100
    for i in range(n):
        if rng.random() < 0.3:
            five1[int(rng.integers(0, 5))] = nxt
            nxt += 1
        out.append(_series(i + 1, T0 + i * 86400, 1, 2, five1, five2))
    return out


def _adapter(tmp: Path, series: list[mc.Series]) -> mc.Cs2Adapter:
    ad = mc.Cs2Adapter(tmp / "h.pkl")
    ad.__dict__["series"] = series
    return ad


def test_t_b_is_0500z_of_the_sofa_day() -> None:
    assert mc.t_b_of(T0 + 2 * H) == T0
    assert mc.t_b_of(T0 - 1) == T0 - 86400  # 04:59:59Z belongs to the day before
    assert mc.t_b_of(T0 + 23 * H) == T0


def test_n_new_against_k_earlier_lineups() -> None:
    lus = [(1, 2, 3, 4, 5)] * 3 + [(1, 2, 3, 4, 9), (1, 2, 3, 4, 5)]
    assert mc.n_new_series(lus) == [None, None, None, 1, 0]


def test_churn_reads_only_series_starting_by_the_cut() -> None:
    tl = [(T0 + i * H, i, (1, 2, 3, 4, 5 + (i == 6))) for i in range(8)]
    before = mc.churn(tl, T0 + 5 * H, exclude=99)
    after = mc.churn(tl, T0 + 6 * H, exclude=99)
    assert before == (0, 0.0)
    assert after is not None and after[0] == 1
    # the studied series is never read even when it starts before the cut
    assert mc.churn(tl, T0 + 6 * H, exclude=6) == before


def test_c1_k_ignores_series_inside_the_4h_before_t_b() -> None:
    hist = _history()
    s = hist[-1]
    tl = mc.timelines(hist[:-1])
    base = mc.c1_k(tl[1], tl[2], s.t_b, s.event_id)
    late = _series(999, s.t_b - 3 * H, 1, 3, [90, 91, 92, 93, 94], [30, 31, 32, 33])
    tl2 = mc.timelines([*hist[:-1], late])
    assert mc.c1_k(tl2[1], tl2[2], s.t_b, s.event_id) == base


def test_c1_k_as_of_invariant() -> None:
    hist = [
        _series(i + 1, T0 + i * 9 * H, 1, 2, [10, 11, 12, 13, 14], [20, 21, 22, 23, 24])
        for i in range(30)
    ]
    rng = np.random.default_rng(3)
    recs: list[dict[str, Any]] = [
        {"s": s, "ts": s.ts, "t_b": s.t_b,
         "p0": float(10 if rng.random() < 0.7 else 100 + i)}
        for i, s in enumerate(hist)
    ]

    def feat(rs: list[dict[str, Any]]) -> list[Any]:
        ss = [
            replace(r["s"], lineup_home=(r["p0"], 11.0, 12.0, 13.0, 14.0))
            for r in rs
        ]
        tl = mc.timelines(ss)  # type: ignore[arg-type]
        return [mc.c1_k(tl[1], tl[2], s.t_b, s.event_id) for s in ss]

    for r in (12, 18, 24, 29):
        assert mm.as_of_invariant(feat, recs, r, ["p0"], back_h=mc.CUT_H)


def test_c1_k_deviation_is_zero_for_a_stable_team() -> None:
    tl = [(T0 + i * 86400, i, (1, 2, 3, 4, 5)) for i in range(15)]
    assert mc.churn(tl, T0 + 20 * 86400, exclude=-1) == (0, 0.0)


def test_c2_tier_stage_and_load() -> None:
    s = _series(5, T0 + 10 * H, 1, 2, [1] * 5, [2] * 5, "IEM Cologne Playoffs", 5)
    maps = [(s.t_b - 10 * H, 1, 3), (s.t_b - 3 * H, 2, 2), (s.t_b - 30 * H, 3, 2)]
    x = mc.c2_x(s, maps, [])
    assert x == (1.0, 1.0, 1.0, 3.0)  # only the series 10 h before t_b counts
    assert mc.c2_x(_series(6, T0, 1, 2, [1] * 5, [2] * 5), [], [])[:3] == (0, 0, 0)


def test_c2_loss_matches_series_distribution_mixed() -> None:
    p, kappa = 0.62, 6.0
    dist = cs2_engine.series_distribution_mixed(p, 3, kappa)
    aux = np.array([mc.encode_aux(3, 2.5, p), mc.encode_aux(3, 0.0, p)])
    y = np.array([21.0, 21.0])
    tot = mc.c2_loss("maps_total", np.log([kappa]), aux[:1], y[:1])
    exact = mc.c2_loss("exact_maps", np.log([kappa]), aux[1:], y[1:])
    assert tot[0] == pytest.approx(-math.log(dist[(2, 1)] + dist[(1, 2)]), abs=1e-9)
    assert exact[0] == pytest.approx(-math.log(dist[(2, 1)]), abs=1e-9)
    hcp = mc.c2_loss("maps_handicap", np.log([kappa]),
                     np.array([mc.encode_aux(3, -1.5, p)]), np.array([21.0]))
    assert hcp[0] == pytest.approx(-math.log(1 - dist[(2, 0)]), abs=1e-9)


def test_aux_round_trip() -> None:
    bo, line, p = mc.decode_aux(np.array([mc.encode_aux(5, -2.5, 0.3141)]))
    assert (int(bo[0]), float(line[0])) == (5, -2.5)
    assert float(p[0]) == pytest.approx(0.3141, abs=1e-9)


@pytest.mark.parametrize("family", ["C1", "C2"])
def test_placebo_donors_strictly_earlier(tmp_path: Path, family: str) -> None:
    hist = _history(40, seed=1)
    ad = _adapter(tmp_path, hist)
    frame = mm.frame_from_rows(family, ad.baseline_rows(family))
    for seed in range(3):
        draws = ad.placebo_draw(family, "K", seed, None)
        assert draws
        mm.check_draws(frame, draws)  # raises on a same / later donor
        ts = {s.event_id: s.ts for s in hist}
        for (e, _, _, _), d in draws.items():
            assert d.donor_ts < ts[e] and d.donor_event_id != e


def test_c1_placebo_admissibility_does_not_depend_on_the_seed(tmp_path: Path) -> None:
    ad = _adapter(tmp_path, _history(40, seed=2))
    keys = [set(ad.placebo_draw("C1", "K", s, None)) for s in range(4)]
    assert all(k == keys[0] for k in keys)


def test_adapter_rows_features_outcomes_line_up(tmp_path: Path) -> None:
    ad = _adapter(tmp_path, _history(30))
    assert isinstance(ad, mm.SportAdapter)
    rows = ad.baseline_rows("C1")
    y = ad.outcomes("C1")
    assert {r.key for r in rows} == set(y)
    x = ad.feature_rows("C1", "K", None)
    assert set(x) <= set(y)
    assert all(len(v) == 2 for v in x.values())
    c2 = ad.baseline_rows("C2")
    assert {r.market for r in c2} == {"maps_total", "maps_handicap", "exact_maps"}
    assert all(math.isclose(r.centre, cs2_engine.SERIES_KAPPA) for r in c2)


def test_c2_spec_is_a_only_spread_with_s9_c_mat() -> None:
    assert mc.C2.r_a_only and mm.spread_like(mc.C2, "custom")
    assert mm.p2_need(mc.C2, "custom") == pytest.approx(0.10)  # r - 1, s.10
    assert mc.C2.c_mat == 0.02  # s.9 Delta p of maps_total


def test_c2_variance_is_p_one_minus_p_of_over_2_5(tmp_path: Path) -> None:
    ad = _adapter(tmp_path, _history(10))
    frame = mm.frame_from_rows("C2", ad.baseline_rows("C2"))
    v = ad.variance("C2", frame, np.ones(len(frame), bool))
    dist = cs2_engine.series_distribution_mixed(0.55, 3, cs2_engine.SERIES_KAPPA)
    q = dist[(2, 1)] + dist[(1, 2)]
    assert v == pytest.approx(q * (1 - q), abs=1e-9)


def test_c2_fake_draw_matches_the_series_distribution() -> None:
    n = 40_000
    aux = np.full(n, mc.encode_aux(3, 2.5, 0.62))
    y = mc.Cs2Adapter().fake_draw("C2", "maps_total", np.full(n, 6.0), aux,
                                  np.random.default_rng(0))
    dist = cs2_engine.series_distribution_mixed(0.62, 3, 6.0)
    for (a, b), q in dist.items():
        assert float(np.mean(y == a * 10 + b)) == pytest.approx(q, abs=0.01)
    assert set(np.unique(y)) <= {20.0, 21.0, 2.0, 12.0}


def test_c2_loss_is_finite_at_extreme_kappa() -> None:
    aux = np.array([mc.encode_aux(3, 2.5, 0.6)] * 3)
    loss = mc.c2_loss("maps_total", np.array([-800.0, 0.0, 800.0]), aux,
                      np.array([21.0, 21.0, 20.0]))
    assert np.all(np.isfinite(loss))


def test_c2_effect_is_the_over_2_5_probability_shift(tmp_path: Path) -> None:
    """CR-TCV-3: c* of C2 in Delta-p units of maps_total OVER, like v."""
    ad = _adapter(tmp_path, _history(10))
    frame = mm.frame_from_rows("C2", ad.baseline_rows("C2"))
    c_r = np.full(len(frame), 6.0)
    c_c = np.full(len(frame), 12.0)
    eff = ad.effect("C2", frame, c_r, c_c)
    q_r = cs2_engine.series_distribution_mixed(0.55, 3, 6.0)
    q_c = cs2_engine.series_distribution_mixed(0.55, 3, 12.0)
    over_r = q_r[(2, 1)] + q_r[(1, 2)]
    over_c = q_c[(2, 1)] + q_c[(1, 2)]
    assert eff == pytest.approx(abs(over_c - over_r), abs=1e-9)
    assert ad.effect("C2", frame, c_r, c_r) == pytest.approx(0.0, abs=1e-12)
    none = np.zeros(len(frame), bool)
    assert ad.effect("C2", frame.take(none), c_r[none], c_c[none]) == 0.0


def test_score_probs_rising_factorials_equal_the_lgamma_form() -> None:
    """The rising-factorial Beta-binomial cells are the lgamma form (compute only)."""
    rng = np.random.default_rng(3)
    p = rng.uniform(0.02, 0.98, 400)
    kappa = np.exp(rng.uniform(math.log(0.01), math.log(1e5), 400))
    for bo in (3, 5):
        got = mc.score_probs(p, kappa, bo)
        need = bo // 2 + 1
        al, be = p * kappa, (1 - p) * kappa
        for (a, b), q in got.items():
            orders = math.comb(need - 1 + min(a, b), min(a, b))
            want = [orders * math.exp(
                math.lgamma(x + a) + math.lgamma(z + b) - math.lgamma(x + z + a + b)
                + math.lgamma(x + z) - math.lgamma(x) - math.lgamma(z))
                for x, z in zip(al, be, strict=True)]
            np.testing.assert_allclose(q, want, rtol=1e-9, atol=1e-15)
        np.testing.assert_allclose(sum(got.values()), 1.0, rtol=1e-12)
