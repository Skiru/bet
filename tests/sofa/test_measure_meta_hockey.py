"""Offline tests of the hockey adapter of the metadata study (synthetic data)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from scripts.sofa import measure_meta as mm
from scripts.sofa import measure_meta_hockey as hk

DAY = 86400
T0 = mm._ep("2025-01-10") + 18 * 3600  # 18:00Z


def test_build_cutoff_is_05z_of_the_sofa_day() -> None:
    ts = mm._ep("2025-01-10") + 2 * 3600  # 02:00Z belongs to the day before
    assert hk.t_build(ts) == mm._ep("2025-01-09") + 5 * 3600
    assert hk.t_build(T0) == mm._ep("2025-01-10") + 5 * 3600
    assert hk.cutoff(T0) == mm._ep("2025-01-10") + 2 * 3600


def _sched_recs(n: int = 12) -> list[dict[str, Any]]:
    sched = {1: [], 2: [], 3: []}
    recs = []
    for i in range(n):
        ts = T0 + sum(DAY * (1 if k % 3 else 2) for k in range(i))
        eid = 100 + i
        opp = 2 if i % 2 else 3
        sched[1].append((ts, eid))
        sched[opp].append((ts, eid))
        recs.append(
            {
                "eid": eid,
                "ts": ts,
                "team": 1,
                "opp": opp,
                "season": 7,
                "y": float(i % 4),
            }
        )
    for k in sched:
        sched[k].sort()
    for r in recs:
        r["sched"] = sched
    return recs


def test_rest_raw_b2b_and_three_in_four() -> None:
    s = [(T0, 1), (T0 + DAY, 2), (T0 + 2 * DAY, 3)]
    hours, b2b, three = hk.rest_raw(s, T0 + 2 * DAY, 3) or (0, 0, 0)
    assert hours == 24 and b2b == 1.0 and three == 1.0
    assert hk.rest_raw(s, T0, 1) is None
    h2 = hk.rest_raw(s, T0 + 4 * DAY, 9)  # days 1, 2, 4: still 3 in 4
    assert h2 is not None and h2[1] == 0.0 and h2[2] == 1.0
    assert hk.rest_raw(s, T0 + 40 * DAY, 9) is None  # off-season gap
    h3 = hk.rest_raw(s, T0 + 5 * DAY, 9)
    assert h3 is not None and h3[2] == 0.0


def test_rest_features_as_of_and_deviation() -> None:
    recs = _sched_recs()
    out = hk.rest_features(recs)
    assert out[0] is None and out[1] is None  # no earlier same-season game
    for r in range(3, len(recs)):
        assert mm.as_of_invariant(hk.rest_features, recs, r, ["y"])
    # deviation: a constant schedule gives 0
    flat = [dict(r) for r in recs]
    sched = {
        1: [(T0 + i * DAY, 100 + i) for i in range(12)],
        2: [(T0 + i * DAY, 100 + i) for i in range(12)],
    }
    for i, r in enumerate(flat):
        r.update(ts=T0 + i * DAY, opp=2, sched=sched)
    vals = [v for v in hk.rest_features(flat)[4:] if v is not None]
    # hours and b2b are constant -> deviation 0
    assert vals and all(abs(v[j]) < 1e-12 for v in vals for j in (0, 1, 3, 4))


def test_rest_features_have_no_rest_difference_column() -> None:
    """Class (a) fix 2026-12-14 (H2 / B3): rest_diff was exactly own hours -
    opp hours (a singular design, SE ~1.8e4) - the vector is the six own /
    opp columns, the specs name six features, and the design has full rank."""
    from scripts.sofa import measure_meta_basketball as bb

    recs = _sched_recs()
    vals = np.array([v for v in hk.rest_features(recs) if v is not None])
    assert vals.shape[1] == 6
    ad_h, ad_b = hk.HockeyAdapter(prep={}), bb.BasketballAdapter(prep={}, players={})
    for spec in (ad_h.specs["H2"], ad_b.specs["B3"]):
        assert "rest_diff" not in spec.features and len(spec.features) == 6
        assert len(spec.direction) == 6 and spec.direction[1] == -1
    # no column is the hours difference (the dropped, collinear one)
    diff = vals[:, 0] - vals[:, 3]
    assert np.abs(diff).max() > 0
    assert all(not np.allclose(vals[:, j], diff) for j in range(6))


def _players(seed: float) -> dict[int, dict[str, float]]:
    """A box drawn from a numeric outcome (as_of_invariant perturbs floats)."""
    rng = np.random.default_rng(int(abs(seed) * 1000) % 2**32)
    return {
        p: {"toi": float(600 + 60 * p), "points": float(p % 3)}
        for p in range(1, 13)
        if rng.random() > 0.15
    }


def _materialise(recs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in recs:
        players = _players(float(r["box"]))
        out.append(
            {
                **r,
                "players": players,
                "missing": frozenset(p for p in range(1, 13) if p not in players),
                "has_missing": True,
            }
        )
    return out


def _box_games(n: int = 25) -> list[dict[str, Any]]:
    return [{"eid": 500 + i, "ts": T0 + i * DAY, "box": float(i)} for i in range(n)]


def test_absence_k_never_reads_todays_box_or_list() -> None:
    games = _box_games()

    def k_of(recs: list[dict[str, Any]]) -> list[Any]:
        return [f["k"] for f in hk.absence_features(_materialise(recs), "toi")]

    def u_of(recs: list[dict[str, Any]]) -> list[Any]:
        return [f["u"] for f in hk.absence_features(_materialise(recs), "toi")]

    assert any(v is not None for v in k_of(games))
    for r in range(len(games)):
        # K: today's box and missing list (the "box" outcome) and every later
        # game are unreadable (S6)
        assert mm.as_of_invariant(k_of, games, r, ["box"])
    # U reads today's box (an upper bound) but never a later game
    for r in range(len(games) - 1):
        recs = [dict(g) for g in games]
        base = u_of(recs)[r]
        recs[r + 1]["box"] = 999.0
        assert u_of(recs)[r] == base


def test_absence_deviation_zero_when_nobody_ever_missing() -> None:
    games = [
        {
            "eid": i,
            "ts": T0 + i * DAY,
            "players": {p: {"toi": 900.0} for p in range(1, 11)},
            "missing": frozenset(),
            "has_missing": True,
        }
        for i in range(20)
    ]
    feats = hk.absence_features(games, "toi")
    vals = [f["u"] for f in feats if f["u"] is not None]
    assert vals and all(v == 0.0 for v in vals)
    assert all(f["k"] == 0.0 for f in feats if f["k"] is not None)


def test_k_persist_needs_missing_type_in_previous_game() -> None:
    games = _materialise(_box_games())
    for g in games:
        g["missing"] = frozenset()
    feats = hk.absence_features(games, "toi", k_needs_missing=True)
    assert all(f["k_set"] == frozenset() for f in feats)


def _goalie_games(n: int = 20) -> list[dict[str, Any]]:
    return [
        {
            "eid": 900 + i,
            "ts": T0 + i * DAY,
            "comp": hk.NHL,
            "season": 1,
            "nhl": True,
            "saves": 25.0 + i % 4,
            "who": float(i),
        }
        for i in range(n)
    ]


def _goalies(recs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            **r,
            "goalies": {
                70 if int(abs(r["who"])) % 3 else 71: (
                    abs(float(r["saves"])),
                    abs(float(r["saves"])) + 3.0,
                    3600.0,
                )
            },
        }
        for r in recs
    ]


def test_goalie_quality_as_of() -> None:
    games = _goalie_games()
    league = [
        {
            "ts": T0 - 400 * DAY + i,
            "comp": hk.NHL,
            "season": 1,
            "goalies": [{999: (900.0, 1000.0, 3600.0)}],
        }
        for i in range(2)
    ]

    def lag_of(recs: list[dict[str, Any]]) -> list[Any]:
        gs = _goalies(recs)
        bk = hk.GoalieBook.build(
            league
            + [
                {
                    "ts": g["ts"],
                    "comp": g["comp"],
                    "season": g["season"],
                    "goalies": [g["goalies"]],
                }
                for g in gs
            ]
        )
        return [(f["lag"], f.get("sv_mix")) for f in hk.goalie_features(gs, bk)]

    for r in range(1, len(games)):
        # today's (and later) saves and starters never enter sv, sv_mix, lag
        assert mm.as_of_invariant(lag_of, games, r, ["saves", "who"])
    out = lag_of(games)
    assert out[0][0] is None and out[5][0] is not None


def test_goalie_starter_rules() -> None:
    assert hk.starter_of({1: (20, 22, 3000.0), 2: (5, 6, 600.0)}, True) == 1
    assert hk.starter_of({1: (20, 22, math.nan)}, False) == 1
    assert hk.starter_of({1: (20, 22, math.nan), 2: (3, 4, math.nan)}, False) is None


def test_donor_draws_strictly_earlier_same_group() -> None:
    rows = {}
    values = {}
    for i in range(10):
        k = (100 + i, hk.MARKET, 0, 0)
        rows[k] = (T0 + i * DAY, 100 + i, (1, 7))
        values[(100 + i, 1)] = (float(i),)
    for s in range(20):
        d = hk.donor_draws(rows, values, s, "H2")
        for k, dr in d.items():
            ts = rows[k][0]
            assert dr.donor_ts < ts and dr.donor_event_id != k[0]
            back = sum(
                1 for kk in rows if rows[kk][0] < ts and rows[kk][0] > dr.donor_ts
            )
            assert back >= 2  # >= 3 matches back
            assert dr.x == values[(dr.donor_event_id, 1)]
        assert (100, hk.MARKET, 0, 0) not in d and (102, hk.MARKET, 0, 0) not in d


def test_poisson_over_and_lines() -> None:
    assert hk.poisson_over(2.0, 0.5) == pytest.approx(1 - math.exp(-2))
    assert hk.normal_over(100.0, 10.0, 100.0) == pytest.approx(0.5)
    ls = hk.fixed_lines(3.0, math.sqrt(3.0))
    assert all(x % 1 == 0.5 for x in ls) and 3.5 in ls


def _prep() -> dict[str, Any]:
    walk, meta, boxes, sched = [], {}, {}, {1: [], 2: []}
    for i in range(80):
        ts = mm._ep("2024-10-05") + i * 2 * DAY + 18 * 3600
        eid = 10_000 + i
        h, a = (1, 2) if i % 2 else (2, 1)
        walk.append(
            {
                "eid": eid,
                "ts": ts,
                "comp": hk.NHL,
                "season": 5,
                "home": h,
                "away": a,
                "women": False,
                "eh": [1.0, 1.0, 1.0],
                "ea": [0.9, 0.9, 0.9],
                "yh": [1.0, 0.0, 2.0],
                "ya": [0.0, 1.0, 1.0],
                "noise": 1.0,
                "period_sd": 0.0,
                "game_sd": None,
                "team_sd": 0.0,
                "quarter_sd": 0.0,
                "n_home": 30,
                "n_away": 30,
            }
        )
        meta[eid] = {
            "ts": ts,
            "comp": hk.NHL,
            "season": 5,
            "home": h,
            "away": a,
            "status": "finished",
            "hs": {},
            "as": {},
        }
        sched[1].append((ts, eid))
        sched[2].append((ts, eid))
        sides = []
        for t in (h, a):
            sk = {
                t * 100 + p: {"toi": 900.0, "points": 1.0}
                for p in range(12)
                if (p + i) % 7
            }
            gk = {t * 100 + 50 + (i % 2): (25.0, 28.0, 3600.0)}
            sides.append({"skaters": sk, "goalies": gk})
        boxes[eid] = sides
    return {
        "walk": walk,
        "sched": sched,
        "meta": meta,
        "friendly": set(),
        "boxes": boxes,
        "fetched": {},
    }


def test_adapter_rows_features_and_placebo() -> None:
    ad = hk.HockeyAdapter(prep=_prep())
    assert isinstance(ad, mm.SportAdapter)
    for fam in ("H1", "H2", "H3"):
        frame = mm.frame_from_rows(fam, ad.baseline_rows(fam))
        keys = set(frame.keys())
        y = ad.outcomes(fam)
        assert set(y) == keys
        lv = ad.specs[fam].levels[0]
        x = ad.feature_rows(fam, lv, None)
        assert x and set(x) <= keys
        assert all(len(v) == len(ad.specs[fam].features) for v in x.values())
        draws = ad.placebo_draw(fam, lv, 0, None)
        mm.check_draws(frame, draws)  # raises PlaceboLeakError on a later donor
    h2 = ad.feature_rows("H2", "lag", None)
    assert h2
    assert set(ad.strata("H2")["bucket"].values()) <= {"0", "1"}
    # H1 control market carries the own goalie, the primary the opponent's
    h1 = ad.feature_rows("H1", "U", None)
    assert any(k[1] == hk.MARKET_OWN for k in h1)


def _line_frame(
    n: int, split: str, rng: np.random.Generator
) -> tuple[mm.Frame, np.ndarray]:
    centre = rng.uniform(2.0, 4.0, n)
    frame = mm.Frame(
        event_id=np.arange(n, dtype=np.int64),
        ts=np.zeros(n, dtype=np.int64),
        t_b=np.zeros(n, dtype=np.int64),
        competition=np.full(n, hk.NHL, dtype=np.int64),
        market=np.array([hk.MARKET] * n),
        subject=np.zeros(n, dtype=np.int64),
        side=np.ones(n, dtype=np.int64),
        centre=centre,
        dispersion=np.zeros(n),
        n_sample=np.full(n, 30, dtype=np.int64),
        cluster=np.ones(n, dtype=np.int64),
        aux=np.zeros(n),
        split=np.array([split] * n),
    )
    return frame, rng.poisson(centre).astype(float)


def test_line_calibration_frozen_from_dev_and_never_refit() -> None:
    """R2 / R10: the dev-arm recalibration is fitted by line_calibration on
    development rows only; line_probs applies the frozen coefficients, refuses
    without them, and never reads the exam outcomes into a fit."""
    rng = np.random.default_rng(3)
    spec = hk.HockeyAdapter(prep=_prep()).specs["H2"]
    dev, ydev = _line_frame(400, "dev", rng)
    cal = hk.fit_line_calibration(spec, dev, dev.centre, dev.centre * 1.1, ydev)
    assert set(cal) >= {"r", "c"} and len(cal["r"]) == 2
    with pytest.raises(mm.ExamLeakError):
        hk.fit_line_calibration(
            spec, _line_frame(5, "exam", rng)[0], np.ones(5), np.ones(5), np.ones(5)
        )
    ex, yex = _line_frame(50, "exam", rng)
    with pytest.raises(ValueError):
        hk.calibrated_line_probs(spec, ex, ex.centre, ex.centre, yex, None)
    e1, pr1, pc1, y1 = hk.calibrated_line_probs(
        spec, ex, ex.centre, ex.centre, yex, cal
    )
    # other exam outcomes: same probabilities (nothing fitted on exam y)
    e2, pr2, pc2, _ = hk.calibrated_line_probs(
        spec, ex, ex.centre, ex.centre, yex[::-1].copy(), cal
    )
    assert np.array_equal(e1, e2) and np.allclose(pr1, pr2) and np.allclose(pc1, pc2)
    ident = {"r": [0.0, 1.0], "c": [0.0, 1.0]}
    _, pr3, _, _ = hk.calibrated_line_probs(spec, ex, ex.centre, ex.centre, yex, ident)
    raw = [
        hk.poisson_over(float(c), ln)
        for c in ex.centre
        for ln in hk.fixed_lines(float(c), math.sqrt(float(c)))
    ]
    assert np.allclose(pr3, raw)
