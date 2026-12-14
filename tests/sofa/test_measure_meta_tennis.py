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
from bet.sofa import tennis_rating as tr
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


def test_adapter_protocol_and_t1_tau() -> None:
    assert isinstance(mt.TennisAdapter(), mm.SportAdapter)
    assert math.isclose(mt.T1.tau or 0, 0.05)
    assert mt.T4.markets == {"games_won_for": "points"} and mt.T4.mode == "offset"
    assert mt.T2.grid == (0.25, 0.5, 1.0, 2.0) and mt.T3.grid == (1200, 2400, 4800)
    assert mt.T4.grid[-1] == math.inf and len(mt.T4.grid) == 17



# --------------------------------------------------------------------------
# T2-T4: neighbours, decider, pair memory, placebos
def _outcome(rng: np.random.Generator) -> tr.Outcome:
    s1 = ((6, int(rng.integers(0, 5))) if rng.random() < 0.5
          else (int(rng.integers(0, 5)), 6))
    s2 = (7, 6) if rng.random() < 0.2 else (6, int(rng.integers(0, 5)))
    three = (s1[0] > s1[1]) != (s2[0] > s2[1])
    mtb = three and rng.random() < 0.4
    s3 = None if not three or mtb else (6, int(rng.integers(0, 5)))
    sets3 = (1, 0) if mtb else s3
    gf = s1[0] + s2[0] + (sets3[0] if sets3 else 0)
    ga = s1[1] + s2[1] + (sets3[1] if sets3 else 0)
    tb = sum(1 for a, b in (s1, s2) if (a, b) in ((7, 6), (6, 7)))
    return tr.Outcome(float(rng.random()), gf, ga, 3 if three else 2, tb, s1, s2,
                      mtb, "ITF", False, s3)


def _reg(n: int = 300) -> tuple[mt.Registry, list[tr.Outcome]]:
    rng = np.random.default_rng(5)
    reg, outs = mt.Registry(), [_outcome(rng) for _ in range(n)]
    for o in outs:
        reg.add(o, 1.2, "hard")
    return reg, outs


@pytest.mark.parametrize("q", [None, 0.0, 0.35, 1.0])
def test_vectorised_reads_equal_match_forecast_read(q: float | None) -> None:
    reg, outs = _reg()
    a = reg.arrays()
    fw = tuple(np.linspace(1, 2, len(tr.FULL_DECIDER_SCORES)) / 10.5)
    fc = tr.MatchForecast(0.6, tuple(outs[:150]), tuple(outs[150:]), 20, 20)
    if q is not None:
        fc = fc.with_games_decider(q, fw)
    ih, ia = np.arange(150), np.arange(150, 300)
    keys = mt.base_keys(a, ih, ia, q, fw)
    got = mt.read_keys(a, ih, ia, q, fw, keys)
    for ((mk, _, side), ln), g in zip(keys, got, strict=True):
        sd = "side_b" if side == 1 else "side_a"
        want = fc.read(mk, sd, ln, "OVER")
        assert want is not None and g == pytest.approx(want, abs=1e-12), mk
    mean, _ = mt.centre_moments(a, ih, True, q, fw)
    ref = [tr.decider_values(o, "games_total", q, fw) if q is not None
           else [(o.games_for + o.games_against, 1.0)] for o in outs[:150]]
    assert mean == pytest.approx(sum(v * w for r in ref for v, w in r) / 150)


def test_nearest_by_p_matches_the_production_window() -> None:
    rng = np.random.default_rng(1)
    pk = np.sort(rng.random(2000))
    for p in (0.03, 0.5, 0.97):
        got = set(mt.nearest(pk, p).tolist())
        rows = list(range(2000))
        want = set(tr._window(rows, list(pk), p))
        assert got == want


def test_t2_metric_weights_the_hold_sum() -> None:
    pk = np.array([0.50, 0.50, 0.52, 0.60])
    hk = np.array([1.0, 1.6, 1.2, 1.2])
    assert set(mt.nearest(pk, 0.5, n=2).tolist()) == {0, 1}
    near = mt.nearest(pk, 0.5, n=2, hk=hk, h=1.2, w=2.0, sdp=0.05, sdh=0.2)
    assert set(near.tolist()) == {0, 2}


def _tr_history(n_days: int = 70, seed: int = 0) -> list[tr.TennisResult]:
    rng = np.random.default_rng(seed)
    out: list[tr.TennisResult] = []
    eid = 1
    t0 = mm._ep("2024-12-01")
    for d in range(n_days):
        for j in range(12):
            h, a = (int(x) for x in rng.choice(24, 2, replace=False) + 1)
            three = rng.random() < 0.35
            sets: tuple[tuple[int, int], ...] = (
                ((6, 3), (4, 6), (6, 2)) if three else ((6, 3), (7, 6)))
            out.append(tr.TennisResult(eid, t0 + d * 86400 + (6 + j) * 3600, "ITF",
                                       "clay" if d % 3 else "hard", h, a, True,
                                       sets, 90.0, True, False, 10 + d // 7))
            eid += 1
    return out


def _walk(hist: list[tr.TennisResult]) -> dict[str, Any]:
    pts = [tpm.PointMatch(r.event_id, r.ts, r.tier, r.surface, r.female,
                          r.tournament, r.home_id, r.away_id, r.home_won, r.sets,
                          r.completed, 3, False) for r in hist]
    coef = {"ITF": [0.0, 1.0]}
    return mt.neighbour_walk(hist, pts, {}, coef, ("lp",), None,
                             rows_from=mm._ep("2025-01-25"))


def test_neighbour_walk_base_is_production_and_reads_exist() -> None:
    doc = _walk(_tr_history())
    rows = doc["rows"]
    assert rows and doc["memory"]
    r = next(iter(rows.values()))
    assert {k[0] for k in r["keys"]} == {"sets_total", "tiebreaks_total",
                                         "games_total", "games_won_for"}
    assert set(r["t2"]) == set(mt.T2_GRID)
    assert all(0 <= v <= 1 for v in r["base"])


def test_neighbour_walk_is_as_of_t_b_minus_4h() -> None:
    hist = _tr_history(60, seed=3)
    target = max(e for e in _walk(hist)["rows"])
    r_ix = next(i for i, r in enumerate(hist) if r.event_id == target)
    recs = [{"r": r, "ts": r.ts, "t_b": mt.t_b_of(hist[r_ix].ts),
             "w": float(r.sets[0][0] == 6)} for r in hist]

    def feat(rs: list[dict[str, Any]]) -> list[Any]:
        h2 = []
        for q in rs:
            r = q["r"]
            s1 = (6, 3) if q["w"] == 1.0 else (3, 6)
            h2.append(replace(r, sets=(s1, *r.sets[1:]) if len(r.sets) == 3
                              else ((6, 3), (7, 6)) if q["w"] == 1.0
                              else ((6, 3), (4, 6), (6, 1))))
        row = _walk(h2)["rows"].get(target)
        val = (None if row is None else
               (tuple(row["base"]), tuple(row["t2"][0.5]), row["c4"][:3]))
        return [val] * len(rs)

    assert feat(recs)[r_ix] is not None
    assert mm.as_of_invariant(feat, recs, r_ix, ["w"], seeds=(0,),
                              back_h=mt.CUT_H)


def _mem(eid: int, ts: int, h: int, a: int, yh: float, ya: float) -> mt.Mem:
    return (eid, ts, h, a, 10.0, 9.0, 19.0, yh, ya, yh + ya)


def test_t4_pair_reads_meetings_by_the_cut_and_window() -> None:
    ts = mm._ep("2026-03-10") + 15 * H
    mem = [_mem(1, ts - 2000 * 86400, 1, 2, 12, 9),  # outside 1095 d
           _mem(2, ts - 300 * 86400, 2, 1, 7, 13),
           _mem(3, ts - 10 * 3600, 1, 2, 14, 6),  # same day, after t_b - 4 h
           _mem(4, ts - 30 * 86400, 1, 3, 10, 10)]
    pr = mt.T4Index(mem).pair(99, ts, 1, 2)
    assert [e for _, e, _ in pr[0]] == [2]
    assert pr[0][0][2] == pytest.approx(13 - 9.0)  # player 1 was away in 2
    assert pr[1][0][2] == pytest.approx(7 - 10.0)
    assert mt.t4_x(10.0, 1, 4.0, math.inf) == 0.0
    assert mt.t4_x(10.0, 1, 4.0, 1.0) == pytest.approx(math.log(12 / 10))


def test_t4_feature_as_of_invariant() -> None:
    ts0 = mm._ep("2025-02-01") + 12 * H
    recs = [{"i": i, "ts": ts0 + i * 2 * 86400, "y": float(8 + i % 5)}
            for i in range(30)]

    def feat(rs: list[dict[str, Any]]) -> list[Any]:
        mem = [_mem(q["i"], q["ts"], 1, 2, q["y"], 20 - q["y"]) for q in rs]
        ix = mt.T4Index(mem)
        return [tuple(len(v) and float(np.mean([x for _, _, x in v]))
                      for v in ix.pair(q["i"], q["ts"], 1, 2).values()) for q in rs]

    for r in (5, 12, 29):
        assert mm.as_of_invariant(feat, recs, r, ["y"], back_h=mt.CUT_H)


def test_t4_placebo_uses_other_rivals_three_back() -> None:
    ts = mm._ep("2026-03-10") + 15 * H
    mem = [_mem(10 + i, ts - (40 - i) * 86400, 1, 5 + i, 10, 10) for i in range(6)]
    mem.append(_mem(2, ts - 100 * 86400, 1, 2, 12, 9))
    got = mt.T4Index(mem).others(1, 2, ts)
    assert [e for _, e, _ in got] == [10, 11, 12, 13]  # rival 2 out, last two out


def _fake_neigh(n: int = 40) -> dict[str, Any]:
    rows, mem = {}, []
    t0 = mm._ep("2025-03-01") + 12 * H
    keys = [("sets_total", 25, -1), ("games_won_for", 95, 0), ("games_won_for", 95, 1)]
    for i in range(n):
        e = 100 + i
        ts = t0 + i * 86400
        h, a = 1 + i % 4, 5 + i % 3
        rows[e] = {"ts": ts, "tier": "ITF", "female": False,
                   "label": "clay" if i % 2 else "hard", "home": h, "away": a,
                   "tournament": 3, "p": 0.3 + 0.01 * i, "hs": 1.0 + 0.01 * i,
                   "mh": 1.2, "sdh": 0.1, "scope": "tier_gender", "keys": keys,
                   "base": np.array([0.4, 0.5, 0.5]),
                   "t2": {w: np.array([0.45, 0.52, 0.48]) for w in mt.T2_GRID},
                   "t2pl": ({w: np.tile(np.linspace(0.3, 0.6, len(mt.T2_Z))[:, None],
                                        (1, 3)) for w in mt.T2_GRID}
                            if i % 2 == 0 else {}),
                   "t3": {"clay": (3000, np.array([0.47, 0.5, 0.5])),
                          "hard": (1500, np.array([0.38, 0.5, 0.5]))},
                   "y": {k: 1.0 for k in keys}, "c4": (10.0, 9.0, 19.0, 9.0, 9.0, 16.0),
                   "serve": False}
        mem.append((e, ts, h, a, 10.0, 9.0, 19.0, 11.0, 8.0, 19.0))
    return {"rows": rows, "memory": mem}


@pytest.mark.parametrize("family", ["T2", "T3", "T4"])
def test_t234_placebo_donors_strictly_earlier(tmp_path: Any, family: str) -> None:
    ad = mt.TennisAdapter(tmp_path / "h.pkl", tmp_path / "p.pkl", tmp_path / "n.pkl")
    ad.__dict__["neigh"] = _fake_neigh()
    frame = mm.frame_from_rows(family, ad.baseline_rows(family))
    g = mt.T4_GRID[3] if family == "T4" else ad.specs[family].grid[0]
    feats = ad.feature_rows(family, "K", g)
    assert feats
    for seed in range(3):
        draws = ad.placebo_draw(family, "K", seed, g)
        assert draws
        mm.check_draws(frame, draws)
    if family == "T3":
        x = ad.feature_rows("T3", "K", 2400.0)
        hard = next(k for k in x if ad.nrows[k[0]]["label"] == "hard")
        assert x[hard] == (0.0,)  # hard cell 1500 < 2400: today's cell



def test_t1_placebo_probe_reads_other_earlier_tournaments_of_the_cell() -> None:
    ms = [_m(i + 1, T0 + i * 86400 + 12 * H, 1 + i % 3, 4 + i % 2,
             tour=7 if i < 6 else 8) for i in range(12)]
    ms.append(_m(50, T0 + 6 * 86400 + 13 * H, 2, 5, tour=9))  # starts day 6
    ms.sort(key=lambda m: (m.ts, m.event_id))
    first = {7: ms[0].ts, 8: T0 + 6 * 86400 + 12 * H, 9: T0 + 6 * 86400 + 13 * H}
    cell = {t: ("M", "ITF", "hard") for t in first}
    store: dict[int, dict[str, Any]] = {}
    target = ms[-1]
    mt.walk(ms, {target.event_id}, mt.candidate_model(0.05),
            mt.placebo_probe({target.event_id}, first, cell, store))
    pr = store[target.event_id]
    assert set(pr["donor_tid"].tolist()) <= {7, 9} and 8 not in pr["donor_tid"]
    assert all(t < target.ts for t in pr["donor_ts"].tolist())
    assert pr["labels"] == ("hard", "hard_indoor", "hard_unknown")


def test_t1_placebo_draws_are_earlier_and_shift_the_read(tmp_path: Any) -> None:
    ms = [_m(i + 1, T0 + i * 86400 + 12 * H, 1, 2) for i in range(8)]
    hist = [(m, "Hardcourt outdoor") for m in ms]
    e = ms[-1].event_id
    keys = [("games_set1_total", 95, -1)]
    vals = np.tile(np.linspace(0.3, 0.7, len(mt.T1_DELTA))[:, None, None], (1, 3, 1))
    pg = {"label": "hard", "labels": ("hard", "hard_indoor", "hard_unknown"),
          "mu_own": 0.0, "scell": [0.0, 0.0, 0.0], "acell": [0.0] * 3,
          "dcell": [0.0] * 3, "donor_ts": np.array([T0]), "donor_tid": np.array([3]),
          "donor_mu": np.array([0.2]), "vals": vals}
    ad = mt.TennisAdapter(tmp_path / "h.pkl", tmp_path / "p.pkl", tmp_path / "n.pkl")
    ad.__dict__["history"] = hist
    ad.__dict__["matches"] = {m.event_id: m for m in ms}
    ad.__dict__["prices"] = {
        "placebo": {e: {"keys": keys, "base": np.array([0.5]), "g": {0.01: pg}}},
        "meta": {}, "lines": {m.event_id: [] for m in ms},
        "reads": {"base": {m.event_id: ({(*keys[0],): 0.5}, {}, {}) for m in ms}}}
    d = ad.placebo_draw("T1", "K", 0, 0.01)
    k = (e, *keys[0])
    assert d[k].donor_ts < ms[-1].ts
    want = np.interp(0.2, mt.T1_DELTA, np.linspace(0.3, 0.7, len(mt.T1_DELTA)))
    assert d[k].x[0] == pytest.approx(math.log(want / (1 - want)))


def test_draw_sorted_equals_draw_earlier() -> None:
    rng0 = np.random.default_rng(4)
    pool = sorted({(int(t), int(e)) for t, e in zip(rng0.integers(0, 50, 80),
                                                     range(80), strict=True)})
    for ts in (0, 3, 20, 49, 60):
        for seed in range(5):
            a = mm.draw_earlier(pool, ts, -1, np.random.default_rng(seed))
            b = mt.draw_sorted(pool, ts, np.random.default_rng(seed))
            assert a == b
