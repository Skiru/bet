"""scripts/sofa/measure_meta.py - the shared core of the metadata study
(docs/sofa/evidence/meta_prereg_2026-12-14.md s.13): split_of, tape dedup,
the R arm and candidate identities, walk-forward, shrink, scoring, the
two-way cluster bootstrap, halves, Holm over 25 families, placebo draws and
the as-of invariance helper. Synthetic data, no database, no network."""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from bet.sofa import centre_replay
from scripts.sofa import measure_meta as mm
from scripts.sofa import measure_schedule_exam as mse


def ep(s: str) -> int:
    return int(datetime.fromisoformat(s).replace(tzinfo=UTC).timestamp())


# --------------------------------------------------------------------------
# a tiny football-like family and adapter (also used by the guard tests)
SPEC_F1 = mm.FamilySpec(
    family="F1",
    markets={"corners_for": "count", "corners_total": "count"},
    primary_market="corners_for",
    features=("x",),
    direction=(1,),
    c_mat=0.03,
    totals={"corners_total": "corners_for"},
)


def month_starts(start: str, end: str) -> list[int]:
    out, m = [], ep(start)
    while m < ep(end):
        out.append(m)
        m = mm.next_month(m)
    return out


class FakeAdapter:
    """Synthetic F1: side corners with a real effect of x (beta 0.15)."""

    sport = "football"

    def __init__(self, per_month: int = 10, beta: float = 0.15, seed: int = 0) -> None:
        self.specs: dict[str, mm.FamilySpec] = {"F1": SPEC_F1}
        rng = np.random.default_rng(seed)
        self.rows: list[mm.BaselineRow] = []
        self.y: dict[mm.RowKey, float] = {}
        self.x: dict[mm.RowKey, tuple[float, ...]] = {}
        self.teams: dict[int, tuple[int, int]] = {}
        self.event_ts: dict[int, int] = {}
        eid = 0
        for m in month_starts("2025-12-01", "2026-12-09"):
            for j in range(per_month):
                t = m + 86400 * (1 + 2 * j) + 3600 * 15
                if t >= mm.END_TS:
                    continue
                eid += 1
                h, a = (int(v) for v in rng.choice(8, 2, replace=False))
                self.teams[eid], self.event_ts[eid] = (h, a), t
                ys = []
                cs = []
                for side, team in ((0, h), (1, a)):
                    c = float(rng.uniform(3.5, 6.0))
                    x = float(rng.normal())
                    y = float(rng.poisson(c * np.exp(beta * x)))
                    r = mm.BaselineRow(
                        eid,
                        t,
                        t - 15 * 3600,
                        1,
                        "corners_for",
                        0,
                        side,
                        c,
                        0.1,
                        10,
                        team,
                    )
                    self.rows.append(r)
                    self.y[r.key], self.x[r.key] = y, (x,)
                    ys.append(y)
                    cs.append(c)
                tot = mm.BaselineRow(
                    eid,
                    t,
                    t - 15 * 3600,
                    1,
                    "corners_total",
                    0,
                    -1,
                    1.02 * sum(cs),
                    0.08,
                    10,
                    h,
                )
                self.rows.append(tot)
                self.y[tot.key] = sum(ys)

    def baseline_rows(self, family: str) -> list[mm.BaselineRow]:
        return list(self.rows)

    def feature_rows(
        self, family: str, level: str, grid_value: float | None
    ) -> dict[mm.RowKey, tuple[float, ...]]:
        return dict(self.x)

    def outcomes(self, family: str) -> dict[mm.RowKey, float]:
        return dict(self.y)

    def clusters(self, family: str) -> dict[int, tuple[tuple[int, ...], ...]]:
        return {e: ((h,), (a,)) for e, (h, a) in self.teams.items()}

    def strata(self, family: str) -> dict[str, dict[mm.RowKey, str]]:
        return {}

    def placebo_draw(
        self, family: str, level: str, seed: int, grid_value: float | None
    ) -> dict[mm.RowKey, mm.PlaceboDraw]:
        rng = np.random.default_rng(seed)
        out: dict[mm.RowKey, mm.PlaceboDraw] = {}
        for k in self.x:
            e, _, _, side = k
            team = self.teams[e][side]
            pool = [(self.event_ts[f], f) for f, tm in self.teams.items() if team in tm]
            d = mm.draw_earlier(pool, self.event_ts[e], e, rng)
            if d is None:
                continue
            dside = 0 if self.teams[d[1]][0] == team else 1
            out[k] = mm.PlaceboDraw(d[1], d[0], self.x[(d[1], "corners_for", 0, dside)])
        return out


def fake_frame(adapter: FakeAdapter) -> tuple[mm.Frame, np.ndarray, np.ndarray]:
    frame = mm.frame_from_rows("F1", adapter.rows)
    x = mm.align(frame, adapter.x, 1)
    y = mm.align(frame, {k: (v,) for k, v in adapter.y.items()}, 1)[:, 0]
    return frame, x, y


def test_fake_adapter_satisfies_the_protocol() -> None:
    assert isinstance(FakeAdapter(per_month=2), mm.SportAdapter)


# --------------------------------------------------------------------------
# split_of (s.3, s.13)
@pytest.mark.parametrize(
    ("family", "ts", "split"),
    [
        ("F1", "2025-11-30T23:59:59", "warmup"),
        ("F1", "2025-12-01T00:00:00", "burnin"),
        ("F1", "2026-01-31T23:59:59", "burnin"),
        ("F1", "2026-02-01T00:00:00", "dev"),
        ("F1", "2026-07-31T23:59:59", "dev"),
        ("F1", "2026-08-01T00:00:00", "exam"),
        ("F1", "2026-12-08T23:59:59", "exam"),
        ("F2", "2026-08-01T00:00:00", "burned"),
        ("F2", "2026-10-22T23:59:59", "burned"),
        ("F2", "2026-10-23T00:00:00", "exam"),
        ("F3", "2026-10-22T12:00:00", "burned"),
        ("F3", "2026-10-23T12:00:00", "exam"),
        ("F10", "2026-08-01T00:00:00", "burned"),
        ("F10", "2026-10-12T23:59:59", "burned"),
        ("F10", "2026-10-13T00:00:00", "exam"),
        ("T4", "2026-06-30T23:59:59", "dev"),
        ("T4", "2026-07-01T00:00:00", "burned"),
        ("T4", "2026-10-12T23:59:59", "burned"),
        ("T4", "2026-10-13T00:00:00", "exam"),
        ("T1", "2026-07-01T00:00:00", "exam"),
        ("B3", "2026-02-28T23:59:59", "dev"),
        ("B3", "2026-03-01T00:00:00", "burned"),
        ("B3", "2026-09-30T23:59:59", "burned"),
        ("B3", "2026-10-01T00:00:00", "exam"),
        ("B1", "2026-03-01T00:00:00", "exam"),
        ("H2", "2026-02-01T00:00:00", "exam"),
        ("H1", "2026-02-01T00:00:00", "no_exam"),
        ("C1", "2026-08-01T00:00:00", "exam"),
        ("V1", "2026-07-31T23:59:59", "dev"),
    ],
)
def test_split_of_per_family(family: str, ts: str, split: str) -> None:
    assert mm.split_of(family, ep(ts)) == split


def test_split_of_refuses_rows_from_2026_12_09() -> None:
    for fam in mm.FAMILIES:
        with pytest.raises(mm.ExamWindowError):
            mm.split_of(fam, ep("2026-12-09T00:00:00"))
    with pytest.raises(mm.ExamWindowError):
        mm.frame_from_rows(
            "F1",
            [
                mm.BaselineRow(
                    1, ep("2026-12-10"), 0, 1, "corners_for", 0, 0, 4.0, 0.1, 10, 1
                )
            ],
        )


def test_every_registered_family_has_a_period_and_a_sport() -> None:
    assert len(mm.FAMILIES) == 25 and set(mm.PERIODS) == set(mm.FAMILIES)
    assert {mm.SPORT_OF[f] for f in mm.FAMILIES} == {
        "football",
        "hockey",
        "basketball",
        "tennis",
        "cs2",
        "volleyball",
    }


# --------------------------------------------------------------------------
# tape dedup (s.2, D-M26)
def _row(eid: int, centre: float, side: int = 0, subject: int = 0) -> mm.BaselineRow:
    return mm.BaselineRow(
        eid,
        ep("2026-03-02"),
        ep("2026-03-02"),
        1,
        "corners_for",
        subject,
        side,
        centre,
        0.12,
        10,
        7,
    )


def test_dedup_keeps_one_of_two_identical_rows() -> None:
    out = mm.dedup([_row(1, 4.5), _row(1, 4.5), _row(1, 4.0, side=1)])
    assert len(out) == 2


def test_dedup_refuses_different_centres_of_one_side() -> None:
    with pytest.raises(mm.DuplicateMismatchError):
        mm.dedup([_row(1, 4.5), _row(1, 4.5000001)])


def test_dedup_keeps_players_of_one_side_apart() -> None:
    assert len(mm.dedup([_row(1, 1.1, subject=10), _row(1, 0.9, subject=11)])) == 2


# --------------------------------------------------------------------------
# R arm and candidate identities (s.6, s.7, s.13)
@pytest.mark.parametrize("kind", ["count", "points", "binary", "spread"])
def test_r_arm_at_a0_b1_is_the_baseline(kind: str) -> None:
    c = np.array([0.2, 0.55, 0.9]) if kind == "binary" else np.array([0.7, 4.2, 113.0])
    np.testing.assert_allclose(mm.r_centre(kind, c, 0.0, 1.0), c, rtol=0, atol=1e-12)


@pytest.mark.parametrize("kind", ["count", "binary"])
def test_candidate_at_beta0_is_r(kind: str) -> None:
    c = np.array([0.2, 0.55, 0.9]) if kind == "binary" else np.array([0.7, 4.2, 9.0])
    c_r = mm.r_centre(kind, c, 0.1, 0.9)
    x = np.array([[1.0, -2.0], [0.3, 0.0], [5.0, 1.0]])
    np.testing.assert_allclose(
        mm.candidate_centre(kind, c_r, np.zeros(2), x), c_r, rtol=0, atol=1e-12
    )


def test_fit_with_a_zero_feature_gives_the_r_arm_exactly() -> None:
    ad = FakeAdapter(per_month=6)
    frame, x, y = fake_frame(ad)
    dev = np.isin(frame.split, ("burnin", "dev"))
    fits = mm.fit_fold(SPEC_F1, frame, np.zeros_like(x), y, dev)
    f = fits["corners_for"]
    assert f.cand[:2] == f.r and f.cand[2] == 0.0
    c_r, c_c = mm.predict_fold(
        SPEC_F1, frame, np.zeros_like(x), fits, frame.split == "exam"
    )
    ok = np.isfinite(c_r)
    assert ok.any()
    np.testing.assert_array_equal(c_r[ok], c_c[ok])


def test_total_candidate_equals_r_total_at_x0_to_1e12() -> None:
    # x0 = the centred feature at 0, i.e. x at the fitting rows' mean (R3)
    ad = FakeAdapter(per_month=6)
    frame, x, y = fake_frame(ad)
    dev = np.isin(frame.split, ("burnin", "dev"))
    fits = mm.fit_fold(SPEC_F1, frame, x, y, dev)
    zero = np.where(np.isfinite(x), fits["corners_for"].mean[0], np.nan)
    c_r, c_c = mm.predict_fold(SPEC_F1, frame, zero, fits, frame.split == "exam")
    tot = (frame.market == "corners_total") & np.isfinite(c_r)
    assert tot.sum() > 10
    assert np.max(np.abs(c_c[tot] - c_r[tot])) <= 1e-12
    # with the real feature the total moves by the side factor only
    c_r2, c_c2 = mm.predict_fold(SPEC_F1, frame, x, fits, frame.split == "exam")
    np.testing.assert_allclose(c_r2[tot], c_r[tot], rtol=0, atol=1e-12)


def test_candidate_total_formula() -> None:
    out = mm.candidate_total(
        np.array([10.0]),
        np.array([4.0]),
        np.array([5.0]),
        np.array([4.4]),
        np.array([5.5]),
    )
    assert out[0] == pytest.approx(10.0 * 9.9 / 9.0, abs=1e-12)


def test_fit_glm_recovers_a_poisson_slope_and_shrinks() -> None:
    rng = np.random.default_rng(3)
    n = 4000
    c = rng.uniform(2, 8, n)
    x = rng.normal(size=n)
    y = rng.poisson(c * np.exp(0.2 * x)).astype(float)
    z = np.column_stack([np.ones(n), np.log(c), x])
    th, se = mm.fit_glm("count", y, np.log(c), z, rng.integers(0, 60, n))
    assert th[2] == pytest.approx(0.2, abs=0.03)
    assert np.all(np.isfinite(se)) and np.all(se > 0)
    shr = mm.shrink(th, se, 0.05)
    assert abs(shr[2]) < abs(th[2])


def test_shrink_is_tau2_over_tau2_plus_se2() -> None:
    th = np.array([0.4, -0.2, 0.1])
    se = np.array([0.05, 0.1, np.inf])
    out = mm.shrink(th, se, 0.05)
    np.testing.assert_allclose(out, [0.4 * 0.5, -0.2 * 0.0025 / 0.0125, 0.0])


def test_kind_tau_follows_d_m11() -> None:
    assert mm.TAU == {"count": 0.05, "points": 0.02, "binary": 0.10, "spread": 0.05}


# --------------------------------------------------------------------------
# R15: the R arm keeps the level (centred link, slope shrunk, level refitted)
def _spec_one(kind: str) -> mm.FamilySpec:
    return dataclasses.replace(SPEC_F1, totals={}, markets={"m": kind})


def _old_uncentred_r(kind: str, y: Any, c: Any, cl: Any, tau: float) -> Any:
    """The pre-R15 R arm: (a, b - 1) on (1, link c), shrunk separately."""
    eb = mm.link(kind, c)
    z = np.column_stack([np.ones(len(c)), eb])
    th, se = mm.fit_glm(kind, y, eb, z, cl)
    r = mm.shrink(th, se, tau)
    return mm.inv_link(kind, mm._r_eta(kind, eb, r.tolist()))


@pytest.mark.parametrize("kind", ["count", "points"])
def test_r15_r_arm_on_a_calibrated_base_keeps_the_level(kind: str) -> None:
    rng = np.random.default_rng(11)
    n = 6000
    cl = np.arange(n) % 30
    if kind == "count":
        c = rng.uniform(2.0, 9.0, n)
        y = rng.poisson(c).astype(float)
        sd = np.full(n, 0.05)  # NB alpha
    else:
        c = rng.normal(113.0, 9.0, n)
        y = rng.normal(c, 12.0)
        sd = np.full(n, 12.0)
    f = mm.fit_market(_spec_one(kind), kind, y, c, np.zeros((n, 1)), cl, np.zeros(n))
    assert f.r_link_mean == pytest.approx(float(np.mean(np.log(c))), abs=1e-12)
    c_r = mm.inv_link(kind, mm._r_eta(kind, np.log(c), f.r))
    assert float(c_r.sum() / c.sum()) == pytest.approx(1.0, abs=0.01)
    loss = mm.nb_loss if kind == "count" else mm.normal_loss
    assert float(loss(y, c_r, sd).mean() - loss(y, c, sd).mean()) <= 1e-3


def test_r15_b1_like_slope_keeps_the_level_where_the_old_arm_lost_it() -> None:
    # basketball points: log c ~ 4.7, true b - 1 = -0.32 around a calibrated
    # level - the uncentred arm shrank a (huge SE at log c = 0) to ~0 while
    # b - 1 survived: sum c_R / sum c ~ 0.76 (B1, ruling R15)
    rng = np.random.default_rng(5)
    n = 4000
    cl = np.arange(n) % 30
    c = np.exp(rng.normal(np.log(113.0), 0.08, n))
    gm = float(np.exp(np.mean(np.log(c))))
    mu = gm * (c / gm) ** 0.68
    y = rng.normal(mu, 12.0)
    f = mm.fit_market(
        _spec_one("points"), "points", y, c, np.zeros((n, 1)), cl, np.zeros(n)
    )
    assert f.r_raw[0] > 1.0 and f.r_raw[1] < -0.2  # the B1 pattern, uncentred
    c_r = mm.inv_link("points", mm._r_eta("points", np.log(c), f.r))
    assert float(c_r.sum() / y.sum()) == pytest.approx(1.0, abs=0.01)
    old = _old_uncentred_r("points", y, c, cl, mm.TAU["points"])
    assert float(old.sum() / y.sum()) < 0.9  # the defect this test pins
    sd = np.full(n, 12.0)
    assert float(mm.normal_loss(y, c_r, sd).mean()) < float(
        mm.normal_loss(y, old, sd).mean()
    )
    assert (
        float(mm.normal_loss(y, c_r, sd).mean())
        <= float(mm.normal_loss(y, c, sd).mean()) + 1e-3
    )


def test_r15_binary_and_spread_arms_keep_the_level() -> None:
    rng = np.random.default_rng(8)
    n = 6000
    cl = np.arange(n) % 40
    p = rng.uniform(0.55, 0.95, n)
    y = (rng.random(n) < p).astype(float)
    f = mm.fit_market(
        _spec_one("binary"), "binary", y, p, np.zeros((n, 1)), cl, np.zeros(n)
    )
    p_r = mm.inv_link("binary", mm._r_eta("binary", mm.link("binary", p), f.r))
    assert float(p_r.mean()) == pytest.approx(float(y.mean()), abs=0.01)
    s = rng.uniform(4.0, 9.0, n)
    loc = rng.normal(0.0, 3.0, n)
    ys = rng.normal(loc, s)
    g = mm.fit_market(_spec_one("spread"), "spread", ys, s, np.zeros((n, 1)), cl, loc)
    assert len(g.r) == 1 and abs(g.r[0]) < 0.03  # a-only: the level itself


def test_r15_identities_hold_on_the_centred_arm() -> None:
    # a recalibration (a, b) = (0, 1) is the base; candidate at beta 0 is R;
    # stored (a, b - 1) are uncentred and equal the centred fit's line
    rng = np.random.default_rng(2)
    n = 3000
    c = rng.uniform(3.0, 8.0, n)
    y = rng.poisson(1.1 * c**0.9).astype(float)
    cl = np.arange(n) % 30
    spec = dataclasses.replace(_spec_one("count"), tau=10.0)
    f = mm.fit_market(spec, "count", y, c, np.zeros((n, 1)), cl, np.zeros(n))
    m = f.r_link_mean
    eb = np.log(c)
    centred = eb + (f.r[0] + f.r[1] * m) + f.r[1] * (eb - m)
    np.testing.assert_allclose(mm._r_eta("count", eb, f.r), centred, atol=1e-12)
    np.testing.assert_allclose(
        mm._cand_eta(spec, "count", eb, np.zeros((n, 1)), f),
        mm._r_eta("count", eb, f.r),
        atol=1e-12,
    )
    # a single cluster: SE inf -> shrunk to (0, 1) exactly
    g = mm.fit_market(
        spec, "count", y, c, np.zeros((n, 1)), np.zeros(n, np.int64), np.zeros(n)
    )
    assert g.r == [0.0, 0.0]
    # an old frozen file without r_link_mean still loads (0 = uncentred)
    doc = mm.fits_to_json({"m": f})
    doc["m"].pop("r_link_mean")
    doc["m"].pop("cand_link_mean")
    assert mm.fits_from_json(doc)["m"].r_link_mean == 0.0


# --------------------------------------------------------------------------
# R17: thin folds pin beta at 0, z clipped at |z| <= 4
def _thin_sample(n_vary: int, n: int = 3000) -> tuple[Any, Any, Any, Any]:
    rng = np.random.default_rng(13)
    c = rng.uniform(3.0, 8.0, n)
    x = np.zeros((n, 1))
    v = rng.normal(0.0, 1.0, n_vary)
    x[:n_vary, 0] = v - v.mean()  # the rest sit exactly at the mean (0)
    y = rng.poisson(c * np.exp(0.3 * x[:, 0])).astype(float)
    return c, x, y, np.arange(n) % 40


def test_r17_fewer_than_200_varying_rows_pin_beta_at_0() -> None:
    spec = dataclasses.replace(_spec_one("count"), tau=10.0)
    c, x, y, cl = _thin_sample(150)
    f = mm.fit_market(spec, "count", y, c, x, cl, np.zeros(len(c)))
    assert f.thin == [0] and f.cand[-1] == 0.0 and f.cand_raw[-1] == 0.0
    eb = np.log(c)
    np.testing.assert_array_equal(
        mm._cand_eta(spec, "count", eb, x, f), mm._r_eta("count", eb, f.r)
    )
    c2, x2, y2, cl2 = _thin_sample(400)
    g = mm.fit_market(spec, "count", y2, c2, x2, cl2, np.zeros(len(c2)))
    assert g.thin == [] and g.cand_raw[-1] > 0.05


def test_r17_zero_inflated_feature_counts_rows_off_the_mode_not_the_mean() -> None:
    # F6-like: most rows exactly 0, a few nonzero - the mean is above 0, so
    # "off the mean" would count every row; the rule counts rows off the mode
    x = np.zeros((1000, 2))
    x[:150, 0] = np.linspace(0.01, 0.05, 150)  # 150 informative rows
    x[:, 1] = np.arange(1000) % 7  # varying everywhere
    np.testing.assert_array_equal(mm._rows_off_mode(x), [150, 1000 - 143])
    spec = dataclasses.replace(_spec_one("count"), tau=10.0)
    rng = np.random.default_rng(5)
    c = rng.uniform(3.0, 8.0, 1000)
    y = rng.poisson(c).astype(float)
    f = mm.fit_market(
        spec, "count", y, c, x[:, :1], np.arange(1000) % 40, np.zeros(1000)
    )
    assert f.thin == [0] and f.cand[-1] == 0.0


def test_r17_z_is_clipped_at_4_in_fit_and_prediction() -> None:
    spec = dataclasses.replace(_spec_one("count"), tau=10.0)
    rng = np.random.default_rng(21)
    n = 3000
    c = rng.uniform(3.0, 8.0, n)
    x = rng.normal(size=(n, 1))
    x[:5, 0] = 60.0  # far outliers
    y = rng.poisson(c * np.exp(0.2 * np.clip(x[:, 0], -3, 3))).astype(float)
    cl = np.arange(n) % 40
    f = mm.fit_market(spec, "count", y, c, x, cl, np.zeros(n))
    eta_r = mm._r_eta("count", np.log(c), f.r)
    z = np.clip((x - f.mean[0]) / f.sd[0], -mm.Z_CLIP, mm.Z_CLIP)
    b, _ = mm.fit_glm("count", y, eta_r, z, cl)
    assert f.cand_raw[-1] == pytest.approx(float(b[0]), abs=1e-9)
    far = np.array([[f.mean[0] + 40 * f.sd[0]], [f.mean[0] - 40 * f.sd[0]]])
    eb = np.log(np.array([5.0, 5.0]))
    got = mm._cand_eta(spec, "count", eb, far, f) - mm._r_eta("count", eb, f.r)
    np.testing.assert_allclose(got, [4 * f.cand[-1], -4 * f.cand[-1]], atol=1e-12)


def test_r17_thin_folds_are_logged_and_the_placebo_follows_the_same_rule() -> None:
    ad = FakeAdapter(per_month=40)  # 80 side rows / month: early folds thin
    frame, x, y = fake_frame(ad)
    keep = np.isin(frame.split, ("burnin", "dev"))
    fr = frame.take(keep)
    res = mm.run_dev(SPEC_F1, fr, {None: x[keep]}, y[keep])
    months = res.thin["None"]
    assert "2026-01" in months and months["2026-01"] == {"corners_for": [0]}
    assert "2026-07" not in months  # enough rows by then
    # the placebo statistic is the same walk-forward: a feature thin in every
    # fold gives Delta 0 for the truth and every draw
    ad2 = FakeAdapter(per_month=3)
    f2, x2, y2 = fake_frame(ad2)
    k2 = np.isin(f2.split, ("burnin", "dev"))
    fr2, xk, yk = f2.take(k2), x2[k2], y2[k2]
    rng = np.random.default_rng(0)
    pl = [rng.permutation(xk) for _ in range(3)]
    out = mm.placebo_null(SPEC_F1, fr2, xk, pl, yk, ad2.clusters("F1"))
    assert out["delta_true"] == 0.0 and all(d == 0.0 for d in out["null"])


# --------------------------------------------------------------------------
# walk-forward (s.7, s.13)
def test_walk_forward_fits_month_m_only_on_rows_before_its_first_day(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ad = FakeAdapter(per_month=4)
    full, x, y = fake_frame(ad)
    keep = np.isin(full.split, ("burnin", "dev"))
    frame, x, y = full.take(keep), x[keep], y[keep]
    seen: list[np.ndarray] = []
    real = mm.fit_fold

    def spy(
        spec: Any,
        fr: mm.Frame,
        xx: Any,
        yy: Any,
        mask: np.ndarray,
        custom_for: Any = None,
    ) -> Any:
        seen.append(fr.ts[mask])
        return real(spec, fr, xx, yy, mask, custom_for)

    monkeypatch.setattr(mm, "fit_fold", spy)
    _, _, month, folds = mm.walk_forward(SPEC_F1, frame, x, y)
    months = mm.dev_months("F1")
    assert folds.labels == months[1:]
    for m, ts in zip(folds.labels, seen, strict=True):
        assert ts.max() < m
        assert ts.max() >= m - 31 * 86400  # the month before is in
    for m in folds.labels:
        sel = month == m
        assert sel.any() and frame.ts[sel].min() >= m
        assert frame.ts[sel].max() < mm.next_month(m)
    assert not (month == months[0]).any()


def test_scored_dev_months_start_after_two_burn_in_months() -> None:
    months = mm.dev_months("F1")
    assert months[0] == ep("2025-12-01") and months[2] == ep("2026-02-01")
    assert mm.split_of("F1", months[2]) == "dev"
    assert mm.split_of("F1", months[2] - 1) == "burnin"


def test_grid_choice_reads_only_earlier_months() -> None:
    m1, m2, m3 = ep("2026-01-01"), ep("2026-02-01"), ep("2026-03-01")
    month = np.array([m1, m1, m2, m2, m3, m3], dtype=np.int64)
    d = {
        1.0: np.array([-1.0, -1.0, 5.0, 5.0, -9.0, -9.0]),
        2.0: np.array([0.0, 0.0, -1.0, -1.0, 9.0, 9.0]),
    }
    ch = mm.choose_grid(month, d, (1.0, 2.0))
    assert ch[m1] == 1.0  # no history -> first grid value
    assert ch[m2] == 1.0  # only m1: g1 better
    assert ch[m3] == 2.0  # m1 + m2: g1 = 8, g2 = -2
    assert ch[-1] == 1.0  # all months: g1 -10, g2 16


def test_run_dev_finds_a_real_effect() -> None:
    ad = FakeAdapter(per_month=30, beta=0.25)
    full, x, y = fake_frame(ad)
    keep = np.isin(full.split, ("burnin", "dev"))
    frame = full.take(keep)
    res = mm.run_dev(SPEC_F1, frame, {None: x[keep]}, y[keep])
    beta = mm._primary_beta(SPEC_F1, res.final)
    assert beta[0] > 0
    d = mm.dev_delta(
        SPEC_F1, frame, res.c_r, res.c_c, y[keep], ad.clusters("F1"), reps=200
    )
    assert d["point"] < 0 and d["n_events"] > 0


# --------------------------------------------------------------------------
# scoring (s.6, s.13)
def test_nb_loss_is_centre_replay_nb_logloss() -> None:
    y, mu, a = (
        np.array([0.0, 3.0, 11.0]),
        np.array([2.0, 4.5, 9.0]),
        np.array([0.1, 0.0, 0.3]),
    )
    want = [
        centre_replay.nb_logloss(float(i), float(j), float(k))
        for i, j, k in zip(y, mu, a)
    ]
    np.testing.assert_allclose(mm.nb_loss(y, mu, a), want)


def test_same_alpha_in_every_arm(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[float, float]] = []

    def rec(y: float, mu: float, alpha: float) -> float:
        calls.append((mu, alpha))
        return 0.0

    monkeypatch.setattr(mm, "nb_logloss", rec)
    ad = FakeAdapter(per_month=2)
    frame, _, y = fake_frame(ad)
    c_r = frame.centre * 1.1
    c_c = frame.centre * 0.8
    mm.arm_losses(SPEC_F1, frame, y, c_r, c_c)
    n = len(frame)
    r_alpha = [a for _, a in calls[: n // 2]]
    assert len(calls) == 2 * n
    mus = np.array([m for m, _ in calls])
    alphas = np.array([a for _, a in calls])
    # each market: R calls then candidate calls, alphas identical, centres differ
    for m in SPEC_F1.markets:
        sel = frame.market == m
        k = int(sel.sum())
        start = (
            0 if m == "corners_for" else 2 * int((frame.market == "corners_for").sum())
        )
        np.testing.assert_array_equal(alphas[start : start + k], frame.dispersion[sel])
        np.testing.assert_array_equal(
            alphas[start + k : start + 2 * k], frame.dispersion[sel]
        )
        assert not np.array_equal(
            mus[start : start + k], mus[start + k : start + 2 * k]
        )
    assert r_alpha


def test_normal_and_bernoulli_losses() -> None:
    assert mm.normal_loss(np.array([1.0]), np.array([1.0]), np.array([1.0]))[
        0
    ] == pytest.approx(0.5 * np.log(2 * np.pi))
    assert mm.bernoulli_loss(
        np.array([1.0, 0.0]), np.array([0.8, 0.8])
    ).tolist() == pytest.approx([-np.log(0.8), -np.log(0.2)])


def test_calibration_slope_of_a_calibrated_forecast_is_near_one() -> None:
    rng = np.random.default_rng(1)
    p = rng.uniform(0.05, 0.95, 20000)
    y = (rng.random(20000) < p).astype(float)
    cal = mm.calibration(p, y)
    assert cal["slope"] == pytest.approx(1.0, abs=0.08)
    assert cal["intercept"] == pytest.approx(0.0, abs=0.05)
    assert mm.ece_high(p, y) < 0.03


def test_ece_counts_only_rows_at_or_above_070() -> None:
    p = np.array([0.5, 0.75, 0.75, 0.95])
    y = np.array([1.0, 1.0, 0.0, 1.0])
    # bins: 0.75 (2 rows, realised 0.5) gap 0.25; 0.95 (1 row) gap 0.05
    assert mm.ece_high(p, y) == pytest.approx(2 / 3 * 0.25 + 1 / 3 * 0.05)


def test_ratio_by_decile_sums() -> None:
    x = np.arange(100, dtype=float)
    out = mm.ratio_by_decile(x, np.full(100, 2.0), np.full(100, 1.0))
    assert len(out) == 10 and all(r["ratio"] == 2.0 for r in out)


def test_power_numbers_match_the_prereg_table() -> None:
    # F1 corners_for: v 0.325, c 0.03 -> n_wym 4 961, g_U 4.2e-4 at s_f 0.3
    assert mm.n_required(0.325, 0.03) == pytest.approx(4961, abs=1)
    assert mm.g_u(0.3, 0.03, 0.325) == pytest.approx(4.15e-4, rel=0.01)
    assert mm.g_u(0.3, 0.03, 0.01) == mm.G_U_CAP


# --------------------------------------------------------------------------
# bootstrap (s.10 P1, P7; s.13)
def _boot_data(n: int = 300) -> tuple[np.ndarray, list[tuple[int, list[np.ndarray]]]]:
    rng = np.random.default_rng(5)
    num = rng.normal(-0.01, 0.1, n)
    h = rng.integers(0, 20, n).astype(np.int64)
    a = rng.integers(0, 20, n).astype(np.int64)
    return num, [(20, [h]), (20, [a])]


def test_bootstrap_is_seed0_deterministic_and_seed_is_passed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    num, f = _boot_data()
    s1, b1 = mm.delta_stat(num, np.ones(len(num)), f, len(num), reps=200)
    s2, b2 = mm.delta_stat(num, np.ones(len(num)), f, len(num), reps=200)
    np.testing.assert_array_equal(b1, b2)
    seen: list[int] = []
    real = mm.cluster_boot

    def spy(*a: Any, **k: Any) -> Any:
        seen.append(k["seed"])
        return real(*a, **k)

    monkeypatch.setattr(mm, "cluster_boot", spy)
    mm.delta_stat(num, np.ones(len(num)), f, len(num), reps=10)
    assert seen == [0] and mm.SEED == 0 and mm.REPS == 2000


def test_two_way_weight_is_the_product_of_multiplicities() -> None:
    num = np.array([1.0, 2.0, 3.0, 4.0])
    den = np.ones(4)
    h = np.array([0, 0, 1, 2], dtype=np.int64)
    a = np.array([0, 1, 1, 0], dtype=np.int64)
    rep = mse.cluster_boot(num, den, [(3, [h]), (2, [a])], reps=1, seed=0)[0]
    rng = np.random.default_rng(0)
    wh = rng.multinomial(3, np.full(3, 1 / 3))
    wa = rng.multinomial(2, np.full(2, 1 / 2))
    w = wh[h] * wa[a]
    assert rep == pytest.approx(float((w * num).sum() / (w * den).sum()))


def test_p7_uses_the_same_weights_as_p1() -> None:
    num, f = _boot_data()
    plac = num * 0.5 + 0.003
    den = np.ones(len(num))
    b_true = mse.cluster_boot(num, den, f, reps=100, seed=0)
    b_plac = mse.cluster_boot(plac, den, f, reps=100, seed=0)
    b_diff = mse.cluster_boot(num - plac, den, f, reps=100, seed=0)
    np.testing.assert_allclose(b_true - b_plac, b_diff, atol=1e-12)


def test_one_sided_p_floor_is_one_over_2000() -> None:
    num = np.full(50, -1.0)
    f = [(5, [np.arange(50, dtype=np.int64) % 5])]
    st, _ = mm.delta_stat(num, np.ones(50), f, 50)
    assert st.p == pytest.approx(1 / 2000)


def test_build_factors_two_way_and_tennis_shape() -> None:
    ev = np.array([10, 11, 12], dtype=np.int64)
    fb = mm.build_factors(ev, {10: ((1,), (2,)), 11: ((2,), (1,)), 12: ((1,), (3,))})
    assert [n for n, _ in fb] == [2, 3] and len(fb[0][1]) == 1
    tn = mm.build_factors(
        ev, {10: ((1, 2), (7,)), 11: ((2, 3), (7,)), 12: ((1, 3), (8,))}
    )
    assert tn[0][0] == 3 and len(tn[0][1]) == 2 and tn[1][0] == 2


# --------------------------------------------------------------------------
# halves (s.3)
def test_halves_split_at_the_median_start_with_equal_counts() -> None:
    ix = mm.event_index(
        np.array([5, 3, 9, 1, 7, 2], dtype=np.int64),
        np.array([60, 10, 50, 40, 20, 30], dtype=np.int64),
    )
    a, b = mm.halves(ix)
    assert a.sum() == b.sum() == 3
    assert ix.ts[a].max() < ix.ts[b].min()
    odd = mm.event_index(
        np.arange(7, dtype=np.int64), np.arange(7, dtype=np.int64) * 10
    )
    a, b = mm.halves(odd)
    assert (a.sum(), b.sum()) == (3, 4)


def test_delta_is_a_mean_over_matches_of_summed_rows() -> None:
    ev = np.array([1, 1, 2], dtype=np.int64)
    ix = mm.event_index(ev, np.array([10, 10, 20], dtype=np.int64))
    num, den = mm.per_event(ix, np.array([0.1, 0.2, -0.6]), np.ones(3, bool))
    assert num.tolist() == pytest.approx([0.3, -0.6]) and den.tolist() == [1.0, 1.0]


# --------------------------------------------------------------------------
# Holm over the 25 registered families (D-M1, D-M10)
def test_holm_missing_p_is_one_and_matches_schedule_holm() -> None:
    pv = {"F2": 0.0001, "B1": 0.0015, "T1": 0.01}
    out = mm.holm_registered(pv)
    assert len(out) == 25 and out["F1"]["p"] == 1.0
    full = {f: pv.get(f, 1.0) for f in mm.FAMILIES}
    assert out == mse.holm(full)
    assert out["F2"]["reject"] and out["F2"]["level"] == pytest.approx(0.05 / 25)
    assert out["B1"]["reject"] and out["B1"]["level"] == pytest.approx(0.05 / 24)
    assert not out["T1"]["reject"]


def test_holm_pooling_f5_f7_and_no_exam_h1() -> None:
    out = mm.holm_registered({"F5": 0.0005, "F7": 0.0001, "H1": 0.0001}, pooled=True)
    assert out["F7"]["p"] == 1.0 and out["H1"]["p"] == 1.0 and out["F5"]["reject"]
    with pytest.raises(ValueError):
        mm.holm_registered({"X9": 0.1})
    assert mm.BONFERRONI == pytest.approx(0.002)


# --------------------------------------------------------------------------
# placebo draws (s.11, D-M24)
def test_draw_earlier_never_returns_the_match_or_a_later_one() -> None:
    pool = [(t, 100 + t) for t in range(0, 200, 10)]
    rng = np.random.default_rng(0)
    for ts in range(0, 200, 10):
        for _ in range(30):
            d = mm.draw_earlier(pool, ts, 100 + ts, rng)
            if d is None:
                assert ts < 30  # fewer than three matches back
                continue
            assert d[0] < ts and d[1] != 100 + ts
            assert d[0] <= ts - 30  # at least three matches back


def test_check_draws_refuses_same_or_later_donor() -> None:
    ad = FakeAdapter(per_month=3)
    frame, _, _ = fake_frame(ad)
    k = frame.keys()[5]
    e, t = int(frame.event_id[5]), int(frame.ts[5])
    mm.check_draws(frame, {k: mm.PlaceboDraw(999, t - 1, (0.0,))})
    with pytest.raises(mm.PlaceboLeakError):
        mm.check_draws(frame, {k: mm.PlaceboDraw(e, t - 100, (0.0,))})
    with pytest.raises(mm.PlaceboLeakError):
        mm.check_draws(frame, {k: mm.PlaceboDraw(999, t, (0.0,))})


def test_fake_adapter_placebo_keeps_team_and_is_earlier() -> None:
    ad = FakeAdapter(per_month=4)
    frame, _, _ = fake_frame(ad)
    draws = ad.placebo_draw("F1", "K", 0, None)
    assert draws
    mm.check_draws(frame, draws)
    for (e, _, _, side), d in draws.items():
        assert ad.teams[e][side] in ad.teams[d.donor_event_id]


# --------------------------------------------------------------------------
# the as-of invariance helper for adapters (s.13)
def _records(n: int = 12) -> list[dict[str, Any]]:
    rng = np.random.default_rng(2)
    return [{"ts": i, "y": float(rng.poisson(3))} for i in range(n)]


def test_as_of_invariant_accepts_a_feature_of_earlier_outcomes() -> None:
    def clean(recs: Sequence[Mapping[str, Any]]) -> list[float]:
        return [
            float(np.mean([r["y"] for r in recs[:i]])) if i else 0.0
            for i in range(len(recs))
        ]

    assert mm.as_of_invariant(clean, _records(), 6, ["y"])


def test_as_of_invariant_catches_a_feature_reading_its_own_outcome() -> None:
    def leaky(recs: Sequence[Mapping[str, Any]]) -> list[float]:
        return [
            float(np.mean([r["y"] for r in recs[: i + 1]])) for i in range(len(recs))
        ]

    with pytest.raises(AssertionError):
        mm.as_of_invariant(leaky, _records(), 6, ["y"])


# --------------------------------------------------------------------------
# regressions of the harness review 2026-12-14
# (data/measure_meta_2026-12-14/harness_review.md; each probe asserted the defect)
def _corr_sample(
    n: int, rng: np.random.Generator, beta: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    c = rng.uniform(2.0, 9.0, n)
    eb = np.log(c)
    x = (eb - eb.mean()) / eb.std() + 0.5 * rng.normal(size=n)  # corr ~ 0.9
    y = rng.poisson(np.exp(eb + beta * x)).astype(float)
    return c, x[:, None], y


def test_b1_candidate_with_x_correlated_with_link_c_is_not_worse_than_r() -> None:
    # probe_hybrid: R's (a, b) + a jointly fitted beta reported a real effect
    # as harm (+0.053 nats / row); the two-stage model must not be worse than R
    spec = dataclasses.replace(
        SPEC_F1, totals={}, markets={"corners_for": "count"}, tau=10.0
    )
    rng = np.random.default_rng(1)
    c, x, y = _corr_sample(8000, rng, 0.20)
    f = mm.fit_market(spec, "count", y, c, x, np.arange(8000) % 400, np.zeros(8000))
    c2, x2, y2 = _corr_sample(8000, rng, 0.20)
    eb2 = np.log(c2)
    alpha = np.full(8000, 0.05)
    c_r = mm.inv_link("count", mm._r_eta("count", eb2, f.r))
    c_c = mm.inv_link("count", mm._cand_eta(spec, "count", eb2, x2, f))
    delta = float(mm.nb_loss(y2, c_c, alpha).mean() - mm.nb_loss(y2, c_r, alpha).mean())
    assert delta < 0


def test_b1_beta_is_fitted_alone_on_the_r_offset_and_predicted_the_same_way() -> None:
    spec = dataclasses.replace(
        SPEC_F1, totals={}, markets={"corners_for": "count"}, tau=10.0
    )
    rng = np.random.default_rng(4)
    c, x, y = _corr_sample(3000, rng, 0.15)
    cl = np.arange(3000) % 300
    f = mm.fit_market(spec, "count", y, c, x, cl, np.zeros(3000))
    assert f.cand[:2] == f.r  # the candidate's recalibration is R's own
    eta_r = mm._r_eta("count", np.log(c), f.r)
    z = (x - f.mean[0]) / f.sd[0]
    b, se = mm.fit_glm("count", y, eta_r, z, cl)
    assert f.cand_raw[2] == pytest.approx(float(b[0]), abs=1e-9)
    want = eta_r + z[:, 0] * f.cand[2]
    got = mm._cand_eta(spec, "count", np.log(c), x, f)
    np.testing.assert_allclose(got, want, atol=1e-12)


def test_r3_constant_offset_feature_without_effect_gives_beta_and_delta_near_0() -> (
    None
):
    # no intercept in stage 2: an uncentred x ~ 3 would act as a recalibration
    rng = np.random.default_rng(7)
    n = 6000
    c = rng.uniform(2.0, 9.0, n)
    x = 3.0 + 0.3 * rng.normal(size=(n, 1))
    y = rng.poisson(1.15 * c).astype(float)  # baseline off by 15 %, x no effect
    spec = dataclasses.replace(
        SPEC_F1, totals={}, markets={"corners_for": "count"}, tau=10.0
    )
    f = mm.fit_market(spec, "count", y, c, x, np.arange(n) % 300, np.zeros(n))
    assert f.mean[0] == pytest.approx(3.0, abs=0.02)
    assert abs(f.cand_raw[2]) < 0.02
    c_r = mm.inv_link("count", mm._r_eta("count", np.log(c), f.r))
    c_c = mm.inv_link("count", mm._cand_eta(spec, "count", np.log(c), x, f))
    assert abs(float(np.mean(c_c / c_r - 1))) < 0.005
    a = np.full(n, 0.05)
    assert (
        abs(float(mm.nb_loss(y, c_c, a).mean() - mm.nb_loss(y, c_r, a).mean())) < 1e-3
    )


def test_r3_walk_forward_centres_on_the_fold_rows_only() -> None:
    ad = FakeAdapter(per_month=6)
    full, x, y = fake_frame(ad)
    keep = np.isin(full.split, ("burnin", "dev"))
    frame, x, y = full.take(keep), x[keep] + 5.0, y[keep]
    _, _, _, folds = mm.walk_forward(SPEC_F1, frame, x, y)
    for m, fits in zip(folds.labels, folds.fits, strict=True):
        rows = np.isfinite(x[:, 0]) & (frame.ts < m) & (frame.market == "corners_for")
        assert fits["corners_for"].mean[0] == pytest.approx(float(x[rows, 0].mean()))


def test_m2_exam_halves_are_split_over_scored_events_only() -> None:
    ad = FakeAdapter(per_month=20, beta=0.0)
    full, x, y = fake_frame(ad)
    dev = np.isin(full.split, ("burnin", "dev"))
    fits = mm.final_fit(SPEC_F1, full.take(dev), x[dev], y[dev])
    ex = full.split == "exam"
    fr, xe, ye = full.take(ex), x[ex].copy(), y[ex]
    evs = sorted(set(fr.event_id.tolist()))
    xe[fr.event_id < evs[int(0.7 * len(evs))]] = np.nan  # 70 % without a feature
    part = mm.ExamPart(SPEC_F1, fr, xe, fits, 0.5, ye, {}, [], [0.1])
    res = mm.evaluate_exam([part], ad.clusters("F1"), reps=20)
    assert np.all(np.isfinite(res["halves"]))
    c_r, c_c = mm.predict_fold(SPEC_F1, fr, xe, fits, np.ones(len(fr), bool))
    l_r, l_c = mm.arm_losses(SPEC_F1, fr, ye, c_r, c_c)
    dm = mm.delta_mask(SPEC_F1, fr, l_r, l_c)
    sub = fr.take(dm)
    ix = mm.event_index(sub.event_id, sub.ts)
    num, den = mm.per_event(ix, (l_c - l_r)[dm], np.ones(int(dm.sum()), bool))
    a, b = mm.halves(ix)  # equal counts of scored matches
    want = [float(num[a].sum() / a.sum()), float(num[b].sum() / b.sum())]
    np.testing.assert_allclose(res["halves"], want, rtol=1e-12)


def _recs_tb(n_days: int = 5, per_day: int = 3) -> list[dict[str, Any]]:
    rng = np.random.default_rng(0)
    out = []
    for d in range(n_days):
        for k in range(per_day):
            day = ep("2026-03-02") + d * 86400
            out.append(
                {
                    "ts": day + (12 + 3 * k) * 3600,
                    "t_b": day,
                    "y": float(rng.poisson(4)),
                }
            )
    return out


def test_m10_as_of_invariant_catches_a_pooled_future_mean() -> None:
    def leak(recs: list[dict[str, Any]]) -> list[float]:
        m = float(np.mean([r["y"] for r in recs]))
        return [m for _ in recs]

    with pytest.raises(AssertionError):
        mm.as_of_invariant(leak, _records(), 5, ["y"])
    with pytest.raises(AssertionError):
        mm.as_of_invariant(leak, _recs_tb(), 7, ["y"])


def test_m10_as_of_invariant_catches_a_same_day_earlier_record() -> None:
    def leak(rs: list[dict[str, Any]]) -> list[float]:
        return [
            float(sum(q["y"] for q in rs[:i] if q["t_b"] == r["t_b"]))
            for i, r in enumerate(rs)
        ]

    with pytest.raises(AssertionError):
        mm.as_of_invariant(leak, _recs_tb(), 5, ["y"])  # day 1, reads records 3, 4


def test_m10_as_of_invariant_catches_a_single_later_outcome() -> None:
    # reads one row four places later; a permutation of the later rows can
    # leave it unchanged, a fresh value of that single row cannot
    def one(rs: list[dict[str, Any]]) -> list[float]:
        return [float(rs[min(i + 4, len(rs) - 1)]["y"]) for i in range(len(rs))]

    with pytest.raises(AssertionError):
        mm.as_of_invariant(one, _recs_tb(), 5, ["y"], seeds=(0,))


def test_m10_as_of_invariant_accepts_features_of_earlier_days() -> None:
    def clean(rs: list[dict[str, Any]]) -> list[float]:
        return [
            float(sum(q["y"] for q in rs if q["ts"] <= r["t_b"] - 3 * 3600)) for r in rs
        ]

    for r in (3, 7, 14):
        assert mm.as_of_invariant(clean, _recs_tb(), r, ["y"])


GRID_SPEC = mm.FamilySpec(
    family="F10",
    markets={"corners_for": "count"},
    primary_market="corners_for",
    features=("x",),
    direction=(1,),
    c_mat=0.03,
    mode="offset",
    grid=(0.0, 0.1, 0.2),
)


def _grid_data(
    per_month: int = 8,
) -> tuple[mm.Frame, np.ndarray, np.ndarray, FakeAdapter]:
    ad = FakeAdapter(per_month=per_month, beta=0.0, seed=3)
    rows = [r for r in ad.rows if r.market == "corners_for"]
    frame = mm.frame_from_rows("F10", rows)
    z = mm.align(frame, ad.x, 1)
    y = mm.align(frame, {k: (v,) for k, v in ad.y.items()}, 1)[:, 0]
    keep = np.isin(frame.split, ("burnin", "dev"))
    return frame.take(keep), z[keep], y[keep], ad


def test_m9_s1_of_a_grid_family_uses_the_walk_forward_selection() -> None:
    fr, z, y, ad = _grid_data()
    xs = {g: g * z for g in GRID_SPEC.grid}
    labels = ad.clusters("F1")
    with pytest.raises(ValueError, match="grid"):
        mm.placebo_null(GRID_SPEC, fr, xs[0.1], [xs[0.1]], y, labels)
    rng = np.random.default_rng(0)
    pls = []
    for _ in range(2):
        zp = z.copy()
        rng.shuffle(zp)
        pls.append({g: g * zp for g in GRID_SPEC.grid})
    s1 = mm.placebo_null(GRID_SPEC, fr, xs, pls, y, labels)
    res = mm.run_dev(GRID_SPEC, fr, xs, y)
    wf = mm.dev_delta(GRID_SPEC, fr, res.c_r, res.c_c, y, labels, reps=1)["point"]
    assert s1["delta_true"] == pytest.approx(wf, abs=1e-12)  # S4's statistic
    assert s1["n_null"] == 2 and all(np.isfinite(s1["null"]))


def test_cr_tcv2_placebo_without_admissible_rows_is_not_a_pass() -> None:
    ad = FakeAdapter(per_month=4)
    full, x, y = fake_frame(ad)
    keep = np.isin(full.split, ("burnin", "dev"))
    fr = full.take(keep)
    empty = np.full_like(x[keep], np.nan)
    s1 = mm.placebo_null(SPEC_F1, fr, x[keep], [empty, empty], y[keep], {})
    assert math.isnan(s1["p"]) and s1["n_null"] == 0


def test_m13_grid_values_share_one_population() -> None:
    a = np.array([[1.0], [np.nan], [3.0]])
    b = np.array([[1.0], [2.0], [np.nan]])
    out = mm.common_x({0.0: a, 1.0: b})
    assert np.isfinite(out[0.0][:, 0]).tolist() == [True, False, False]
    assert np.isfinite(out[1.0][:, 0]).tolist() == [True, False, False]


def test_m12_walk_forward_cut_is_before_the_months_earliest_t_b(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ad = FakeAdapter(per_month=4)
    full, x, y = fake_frame(ad)
    keep = np.isin(full.split, ("burnin", "dev"))
    frame, x, y = full.take(keep), x[keep], y[keep]
    m = mm.dev_months("F1")[3]
    early = (frame.ts >= m) & (frame.ts < mm.next_month(m))
    first = int(frame.ts[early].min())
    # the month's first match belongs to a build day that began the day before
    t_b = frame.t_b.copy()
    t_b[frame.ts == first] = m - 86400
    # and a match of that build day started late on the month's last day
    ts = frame.ts.copy()
    last = int(ts[ts < m].max())
    ts[ts == last] = m - 6 * 3600
    frame = dataclasses.replace(frame, t_b=t_b, ts=ts)
    seen: dict[int, int] = {}
    real = mm.fit_fold

    def spy(
        spec: Any, fr: mm.Frame, xx: Any, yy: Any, mask: Any, cf: Any = None
    ) -> Any:
        seen[len(seen)] = int(fr.ts[mask].max())
        return real(spec, fr, xx, yy, mask, cf)

    monkeypatch.setattr(mm, "fit_fold", spy)
    _, _, _, folds = mm.walk_forward(SPEC_F1, frame, x, y)
    i = folds.labels.index(m)
    assert seen[i] < m - 86400 - 3 * 3600 + 1


def test_m14_p4_ece_uses_the_candidates_own_p() -> None:
    p_r = np.full(40, 0.8)
    p_c = np.concatenate([np.full(20, 0.4), np.full(20, 0.8)])
    y = np.concatenate([np.ones(20), np.zeros(4), np.ones(16)])
    out = mm.p4(p_r, p_c, y)
    assert out["ece_c"] == pytest.approx(0.5 * 0.6 + 0.5 * 0.0)
    assert out["ece_c_clipped"] != out["ece_c"]


def test_m15_custom_kind_runs_end_to_end() -> None:
    def poisson(market: str, eta: np.ndarray, aux: np.ndarray, y: np.ndarray) -> Any:
        return np.exp(eta) - y * eta

    spec = dataclasses.replace(
        SPEC_F1, totals={}, markets={"corners_for": "custom"}, tau=0.05, r_a_only=True
    )
    ad = FakeAdapter(per_month=5, beta=0.2)
    rows = [r for r in ad.rows if r.market == "corners_for"]
    full = mm.frame_from_rows("F1", rows)
    x = mm.align(full, ad.x, 1)
    y = mm.align(full, {k: (v,) for k, v in ad.y.items()}, 1)[:, 0]
    keep = np.isin(full.split, ("burnin", "dev"))
    fr, xk, yk = full.take(keep), x[keep], y[keep]

    def cf(market: str, aux: np.ndarray, yy: np.ndarray) -> Any:
        return lambda eta: poisson(market, eta, aux, yy)

    res = mm.run_dev(spec, fr, {None: xk}, yk, cf, poisson)
    assert len(res.final["corners_for"].r) == 1  # a-only R arm (CR-TCV-1)
    d = mm.dev_delta(
        spec, fr, res.c_r, res.c_c, yk, ad.clusters("F1"), reps=5, custom=poisson
    )
    assert math.isfinite(d["point"])
    s1 = mm.placebo_null(
        spec, fr, xk, [xk[::-1].copy()], yk, ad.clusters("F1"), cf, poisson
    )
    assert math.isfinite(s1["delta_true"])
    ex = full.split == "exam"
    part = mm.ExamPart(
        spec,
        full.take(ex),
        x[ex],
        res.final,
        0.5,
        y[ex],
        {},
        [],
        [0.1],
        None,
        poisson,
        cf,
    )
    out = mm.evaluate_exam([part], ad.clusters("F1"), reps=5)
    assert math.isfinite(out["delta"]["point"])
    assert out["parts"]["F1"]["P2"]["c_mat"] == pytest.approx(0.10)  # spread rule


def test_cr_tcv1_fake_outcomes_of_a_custom_kind_use_the_adapter_draw() -> None:
    spec = dataclasses.replace(SPEC_F1, totals={}, markets={"corners_for": "custom"})
    frame, _, _ = fake_frame(FakeAdapter(per_month=2))
    with pytest.raises(ValueError):
        mm.fake_outcomes(spec, frame, frame.centre)

    def draw(fam: str, m: str, c: np.ndarray, aux: np.ndarray, rng: Any) -> Any:
        return np.full(len(c), 7.0)

    y = mm.fake_outcomes(spec, frame, frame.centre, draw=draw)
    assert set(y[frame.market == "corners_for"].tolist()) == {7.0}


def test_m17_p2_threshold_by_each_markets_kind() -> None:
    spec = dataclasses.replace(SPEC_F1, p2_spread_r=1.2)
    assert mm.p2_need(spec, "binary") == mm.P2_BINARY
    assert mm.p2_need(spec, "count") == spec.c_mat
    assert mm.p2_need(spec, "spread") == pytest.approx(0.2)


def test_m18_dedup_compares_the_whole_row() -> None:
    a = _row(1, 4.5)
    with pytest.raises(mm.DuplicateMismatchError, match="ts"):
        mm.dedup([a, a._replace(ts=a.ts + 60)])
    with pytest.raises(mm.DuplicateMismatchError, match="cluster"):
        mm.dedup([a, a._replace(cluster=8)])
    assert len(mm.dedup([a, a._replace()])) == 1


def test_m5_import_closure_follows_function_level_imports(tmp_path: Path) -> None:
    (tmp_path / "scripts/sofa").mkdir(parents=True)
    (tmp_path / "src/bet/sofa").mkdir(parents=True)
    (tmp_path / "scripts/sofa/measure_meta.py").write_text(
        "from scripts.sofa import helper\n"
    )
    (tmp_path / "scripts/sofa/helper.py").write_text(
        "def f():\n    from bet.sofa.deep import g\n    return g\n"
    )
    (tmp_path / "src/bet/sofa/deep.py").write_text("from . import leaf\n")
    (tmp_path / "src/bet/sofa/leaf.py").write_text("x = 1\n")
    (tmp_path / "src/bet/sofa/__init__.py").write_text("")
    got = mm.import_closure(tmp_path, [tmp_path / "scripts/sofa/measure_meta.py"])
    assert got == [
        "scripts/sofa/helper.py",
        "scripts/sofa/measure_meta.py",
        "src/bet/sofa/__init__.py",
        "src/bet/sofa/deep.py",
        "src/bet/sofa/leaf.py",
    ]


def test_review_iter2_s3_reads_each_column_where_it_is_fitted() -> None:
    # F8: column 2 exists only in shots_on_target_for; the primary market
    # (corners_for) pins it (R17), so S3 must read its beta there
    spec = mm.FamilySpec(
        family="F8",
        markets={"corners_for": "count", "sot_for": "count", "fouls_for": "count"},
        primary_market="corners_for",
        features=("a", "b"),
        direction=(1, 1),
        c_mat=0.03,
        control_markets=("fouls_for",),
    )

    def fit(
        beta: list[float], thin: list[int], beta_from: str | None = None
    ) -> mm.MarketFit:
        return mm.MarketFit(
            kind="count",
            r=[0.0, 0.0],
            cand=[0.0, 0.0, *beta],
            r_se=[1.0, 1.0],
            cand_se=[1.0] * 4,
            sd=[1.0, 1.0],
            beta_from=beta_from,
            thin=thin,
        )

    fits = {
        "corners_for": fit([0.013, 0.0], [1]),
        "sot_for": fit([0.022, 0.0004], []),
        "fouls_for": fit([-0.002, 0.5], []),  # control: never the source
    }
    assert mm._primary_beta(spec, fits) == [0.013, 0.0]
    assert mm._direction_beta(spec, fits) == [0.013, 0.0004]
    fits["sot_for"] = fit([0.022, 0.0], [1])  # pinned everywhere: no evidence
    assert mm._direction_beta(spec, fits) == [0.013, 0.0]
    fits["sot_for"] = fit([0.022, 0.3], [], beta_from="corners_for")  # inherited
    assert mm._direction_beta(spec, fits) == [0.013, 0.0]
