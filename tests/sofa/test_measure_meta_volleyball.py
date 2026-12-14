"""Volleyball adapter of the metadata study (scripts/sofa/measure_meta_volleyball.py):
league side-out as of t_b - 3 h, the gender target from development rows
only, V2 context, the exact read of the rally model, placebo donors strictly
earlier (s.8.6, s.11, s.13). Synthetic, offline."""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from bet.sofa import volleyball_point_model as vpm
from scripts.sofa import measure_meta as mm
from scripts.sofa import measure_meta_volleyball as mv

H = 3600
T0 = mm._ep("2025-09-01") + 5 * H


def _ll(peak: float) -> tuple[float, ...]:
    return tuple(-((so - peak) ** 2) * 100 for so in mv.SO_GRID)


def _match(eid: int, ts: int, comp: int = 1, women: bool = True,
           peak: float = 0.62, home: int = 1, away: int = 2,
           sets: tuple[tuple[int, ...], tuple[int, ...]] = ((25, 25, 25), (20, 21, 22)),
           round_name: str = "", tournament: str = "Liga A") -> mv.Match:
    return mv.Match(eid, ts, comp, home, away, women, sets[0], sets[1], round_name,
                    tournament, 7, False, 0.1, 0.05, 0.60, _ll(peak))


def test_parabolic_argmax_finds_the_peak_between_grid_points() -> None:
    assert mv.parabolic_argmax(mv.SO_GRID, _ll(0.631)) == pytest.approx(0.631, abs=1e-9)


def test_league_sideout_shrinks_toward_the_target() -> None:
    curves = [_ll(0.66)] * 10
    assert mv.league_sideout(curves, 0.60, 10.0) == pytest.approx(0.63, abs=1e-6)
    assert mv.league_sideout([], 0.60, 10.0) == 0.60


def test_league_book_reads_only_matches_by_the_cut() -> None:
    ms = [_match(i, T0 + i * 86400, peak=0.70 if i >= 5 else 0.62) for i in range(10)]
    book = mv.LeagueBook(ms)
    cut = T0 + 4 * 86400
    n, s = book.as_of((1, True), cut, exclude=99)
    assert n == 5
    assert mv.parabolic_argmax(mv.SO_GRID, s.tolist()) == pytest.approx(0.62, abs=1e-6)
    late = mv.LeagueBook([*ms, _match(50, cut + 1, peak=0.9)])
    assert late.as_of((1, True), cut, 99)[0] == 5


def test_league_sideout_as_of_invariant() -> None:
    rng = np.random.default_rng(0)
    ms = [_match(i, T0 + i * 7 * H) for i in range(24)]
    recs: list[dict[str, Any]] = [
        {"m": m, "ts": m.ts, "t_b": m.t_b, "peak": float(rng.uniform(0.55, 0.7))}
        for m in ms
    ]

    def feat(rs: list[dict[str, Any]]) -> list[float]:
        mx = [replace(r["m"], ll=_ll(float(r["peak"]))) for r in rs]
        book = mv.LeagueBook(mx)
        return [book.sideout((1, True), m.t_b - mv.CUT_H * H, m.event_id, 0.6, 25.0)
                for m in mx]

    for r in (5, 11, 19, 23):
        assert mm.as_of_invariant(feat, recs, r, ["peak"], back_h=mv.CUT_H)


def test_same_day_match_inside_3h_of_t_b_is_not_read() -> None:
    m = _match(1, T0 + 12 * H)  # t_b = T0
    early = _match(2, T0 - 2 * H, peak=0.75)  # previous sofa day, but > t_b - 3 h
    book = mv.LeagueBook([early, m])
    assert book.as_of((1, True), m.t_b - mv.CUT_H * H, m.event_id)[0] == 0


def test_gender_target_reads_only_development_matches() -> None:
    dev = [_match(i, mv.DEV_FROM + i * 86400, peak=0.64) for i in range(5)]
    exam = [_match(100 + i, mv.DEV_TO + i * 86400, peak=0.74) for i in range(50)]
    t = mv.gender_targets(dev + exam)
    assert t[True] == pytest.approx(0.64, abs=1e-6)
    assert t[False] == mv.PARAMS.sideout(False)  # no men's dev match


def test_v2_context_and_congestion_cut() -> None:
    m = _match(1, T0 + 20 * H, round_name="Playoffs - Semifinal", tournament="CEV Cup")
    starts_h = [T0 - 40 * H, T0 - 10 * H]  # both within 72 h and <= t_b - 3 h
    assert mv.v2_x(m, starts_h, []) == (1.0, 1.0, 1.0)
    late = [T0 - 40 * H, T0 - 2 * H]  # the second is inside t_b - 3 h
    assert mv.v2_x(m, late, [])[2] == 0.0
    assert mv.v2_x(_match(2, T0), [], []) == (0.0, 0.0, 0.0)


def test_exact_match_read_is_a_proper_best_of_five(monkeypatch: pytest.MonkeyPatch
                                                   ) -> None:
    monkeypatch.setattr(mv, "PARAMS", replace(mv.PARAMS, set_var=0.0))
    mv._NODE_CACHE.clear()
    d, so = 0.2, 0.62
    nd = mv.node_dist(d, so)
    t25 = vpm.set_score_table(vpm._q(d), so, 25)
    p = sum(q for (a, b), q in t25.items() if a > b)
    assert nd.set_margin.sum() == pytest.approx(1.0, abs=1e-9)
    assert nd.total.sum() == pytest.approx(1.0, abs=1e-9)
    assert nd.margin.sum() == pytest.approx(1.0, abs=1e-9)
    assert nd.played[:3] == pytest.approx([1.0, 1.0, 1.0])
    assert nd.played[3] == pytest.approx(1 - p**3 - (1 - p) ** 3, abs=1e-9)
    assert nd.set_margin[6] == pytest.approx(p**3, abs=1e-9)  # 3:0
    assert nd.extra[0] == pytest.approx(
        sum(q for (a, b), q in t25.items() if max(a, b) > 25), abs=1e-9)
    mv._NODE_CACHE.clear()


def test_quantile_line_and_p_over() -> None:
    dist = np.zeros(10)
    dist[[3, 4, 5]] = [0.2, 0.5, 0.3]
    assert mv.quantile_line(dist, 0.5) == 4.5
    assert mv.p_over(dist, 4.5) == pytest.approx(0.3)


def _adapter(tmp: Path, ms: list[mv.Match]) -> mv.VolleyballAdapter:
    ad = mv.VolleyballAdapter(tmp / "h.pkl")
    ad.__dict__["matches"] = ms
    return ad


def test_unplayed_set_row_has_no_outcome(tmp_path: Path) -> None:
    ad = _adapter(tmp_path, [_match(1, T0)])
    ad.__dict__["lines"] = {1: [("points_total", 1305, 130.5),
                                ("set_points_total", 4 * mv.SET_K + 455, 45.5),
                                ("set_extra_points", 1, math.nan)]}
    y = ad.outcomes("V1")
    assert y[(1, "points_total", 1305, -1)] == 1.0  # 75 + 63 = 138 > 130.5
    assert (1, "set_points_total", 4 * mv.SET_K + 455, -1) not in y
    assert y[(1, "set_extra_points", 1, -1)] == 0.0


@pytest.mark.parametrize("family", ["V1", "V2"])
def test_placebo_donors_strictly_earlier(tmp_path: Path, family: str,
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    ms = [_match(i, T0 + i * 86400, comp=1 + i % 3, home=1 + i % 4,
                 away=5 + i % 3) for i in range(30)]
    ad = _adapter(tmp_path, ms)
    ad.__dict__["lines"] = {m.event_id: [("points_total", 1305, 130.5)] for m in ms}
    monkeypatch.setattr(ad, "_cand_x", lambda m, so: [so - 0.6])
    ts = {m.event_id: m.ts for m in ms}
    for seed in range(3):
        draws = ad.placebo_draw(family, "K", seed, 25.0)
        assert draws
        for (e, _, _, _), d in draws.items():
            assert d.donor_ts < ts[e] and d.donor_event_id != e


@pytest.mark.parametrize(("home", "away", "ok"), [
    ((25, 25, 25), (20, 23, 18), True),
    ((25, 22, 26, 13, 15), (21, 25, 24, 25, 12), True),
    ((25, 25, 25), (0, 0, 0), False),  # forfeit not flagged isAwarded
    ((25, 25, 1325), (17, 17, 20), False),  # feed error
    ((21, 21, 21), (19, 14, 19), False),  # 21-point format
    ((15, 15, 15, 15), (7, 8, 7, 10), False),  # four-set youth format
    ((25, 25, 25), (24, 20, 20), False),  # a set won by one point
])
def test_valid_result(home: tuple[int, ...], away: tuple[int, ...], ok: bool) -> None:
    assert mv.valid_result(home, away) is ok


def test_invalid_results_leave_rows_league_book_and_targets() -> None:
    good = [_match(i, T0 + i * 86400, peak=0.62) for i in range(6)]
    bad = replace(_match(90, T0 + 2 * 86400 + 60, peak=0.76),
                  home_sets=(25, 25, 25), away_sets=(0, 0, 0))
    book = mv.LeagueBook([*good, bad])
    n, s = book.as_of((1, True), T0 + 5 * 86400, exclude=99)
    assert n == 6
    assert mv.parabolic_argmax(mv.SO_GRID, s.tolist()) == pytest.approx(0.62, abs=1e-6)


def test_valid_result_never_drops_an_exam_row() -> None:
    """R16: an exam match's own result is not read to decide its row."""
    for fam in ("V1", "V2"):
        assert mm.split_of(fam, mv.DEV_TO - 1) != "exam"
        assert mm.split_of(fam, mv.DEV_TO) == "exam"
    forfeit = ((25, 25, 25), (0, 0, 0))
    dev_bad = _match(1, mv.DEV_TO - 10 * 86400, sets=forfeit)
    exam_bad = _match(2, mv.DEV_TO + 10 * 86400, sets=forfeit)
    ad = mv.VolleyballAdapter()
    ad.__dict__["matches"] = [dev_bad, exam_bad]
    ids = {m.event_id for m in ad.rows_matches}
    assert ids == {2}


def test_exam_row_filter_drops_only_invalid_exam_matches_inside_exam() -> None:
    """R14 / R16: valid_result reaches the exam rows only through the
    adapter's exam_row_filter hook, and the core calls that hook only in
    ``exam``; every other adapter path keeps an invalid exam match."""
    forfeit = ((25, 25, 25), (0, 0, 0))
    good = _match(1, mv.DEV_TO + 5 * 86400)
    bad = _match(2, mv.DEV_TO + 6 * 86400, sets=forfeit)
    ad = mv.VolleyballAdapter()
    ad.__dict__["matches"] = [good, bad]
    for fam in ("V1", "V2"):
        rows = ad.baseline_rows(fam)
        assert {r.event_id for r in rows} == {1, 2}  # nothing dropped before exam
        y = ad.outcomes(fam)
        assert {k[0] for k in y} == {1, 2}
        frame = mm.frame_from_rows(fam, rows)
        assert set(frame.split.tolist()) == {"exam"}
        keep = ad.exam_row_filter(fam, frame, np.zeros(len(frame)))
        assert keep.dtype == bool and keep.shape == (len(frame),)
        assert bool(np.all(keep[frame.event_id == 1]))
        assert not bool(np.any(keep[frame.event_id == 2]))
        mask = mm.exam_filter_mask(ad, fam, frame, np.zeros(len(frame)))
        assert mask is not None and np.array_equal(mask, keep)
    assert mm.exam_filter_md5(ad) is not None
    # the core's only caller of the hook is cmd_exam
    import inspect
    src = inspect.getsource(mm)
    callers = [ln for ln in src.splitlines()
               if "exam_filter_mask(" in ln and not ln.lstrip().startswith("def ")]
    assert len(callers) == 1
    assert "exam_filter_mask(" in inspect.getsource(mm.cmd_exam)
    # the adapter never calls its own hook
    vsrc = inspect.getsource(mv)
    assert vsrc.count("exam_row_filter(") == 1  # its definition


def test_cand_x_memo_returns_the_uncached_read(tmp_path: Path) -> None:
    """The (match, rounded side-out) memo of _cand_x is compute only."""
    four = ((25, 23, 25, 27), (20, 25, 18, 25))
    ms = [_match(1, T0), _match(2, T0 + 86400, sets=four)]
    ad = _adapter(tmp_path, ms)
    for m in ms:
        for so in (0.551, 0.6012, 0.6489):
            f = mv.match_dist(m.mu, m.var, round(so / mv.SO_Q) * mv.SO_Q)
            rows = ad.lines[m.event_id]
            lc = mm.link("binary", np.asarray(ad.line_ps(f, rows), dtype=float))
            lb = mm.link("binary", np.asarray(ad.line_ps(ad.base[m.event_id], rows),
                                              dtype=float))
            want = (lc - lb).tolist()
            for _ in range(2):  # miss, then hit
                got = ad._cand_x(m, so)
                assert len(got) == len(want)
                for a, b in zip(got, want, strict=True):
                    assert a == b or (math.isnan(a) and math.isnan(b))
    assert len(ad._x_memo) == 6


def test_gender_target_book_is_as_of_the_cut_in_development() -> None:
    """R24 (class a): a development row's shrink target reads only matches
    starting <= its cut; an exam row reads the frozen development target."""
    early = [_match(i, mv.DEV_FROM + i * H, peak=0.60) for i in range(60)]
    late = [_match(500 + i, mv.DEV_FROM + 40 * 86400 + i * H, peak=0.70)
            for i in range(200)]
    book = mv.GenderTargetBook(early + late)
    cut_early = mv.DEV_FROM + 30 * 86400
    t_early = book.target(True, cut_early + 4 * H, cut_early)
    assert t_early == pytest.approx(0.60, abs=1e-6)
    # changing every later match leaves the early target unchanged
    late2 = [replace(m, ll=_ll(0.52)) for m in late]
    assert mv.GenderTargetBook(early + late2).target(
        True, cut_early + 4 * H, cut_early) == pytest.approx(0.60, abs=1e-6)
    cut_late = mv.DEV_FROM + 60 * 86400
    t_late = book.target(True, cut_late + 4 * H, cut_late)
    assert 0.60 < t_late < 0.70
    assert book.target(True, mv.DEV_TO + 86400, mv.DEV_TO) == pytest.approx(
        mv.gender_targets(early + late)[True], abs=1e-12)


def test_gender_target_book_season_start_reads_earlier_history() -> None:
    pre = [_match(i, mv.LL_FROM + i * 86400, peak=0.58) for i in range(20)]
    few_dev = [_match(100 + i, mv.DEV_FROM + i * H, peak=0.66) for i in range(5)]
    book = mv.GenderTargetBook(pre + few_dev)
    cut = mv.DEV_FROM + 10 * H
    t = book.target(True, cut + 4 * H, cut)  # < TARGET_MIN_DEV dev matches
    assert 0.58 < t < 0.66
    assert book.target(False, cut + 4 * H, cut) == mv.PARAMS.sideout(False)
    with_late = book.target(True, cut + 4 * H, mv.LL_FROM + 5 * 86400)
    assert with_late == pytest.approx(0.58, abs=1e-6)


def test_v1_feature_target_as_of_invariant() -> None:
    """The V1 feature (league side-out shrunk to the as-of gender target)
    reads nothing starting after t_b - 3 h."""
    rng = np.random.default_rng(5)
    ms = [_match(i, mv.DEV_FROM + 3 * 86400 + i * 7 * H, comp=1 + i % 2)
          for i in range(70)]
    recs: list[dict[str, Any]] = [
        {"m": m, "ts": m.ts, "t_b": m.t_b, "peak": float(rng.uniform(0.55, 0.7))}
        for m in ms
    ]

    def feat(rs: list[dict[str, Any]]) -> list[float]:
        mx = [replace(r["m"], ll=_ll(float(r["peak"]))) for r in rs]
        book, tg = mv.LeagueBook(mx), mv.GenderTargetBook(mx)
        out = []
        for m in mx:
            cut = m.t_b - mv.CUT_H * H
            out.append(book.sideout((m.competition, True), cut, m.event_id,
                                    tg.target(True, m.ts, cut), 25.0))
        return out

    for r in (10, 40, 55, 69):
        assert mm.as_of_invariant(feat, recs, r, ["peak"], back_h=mv.CUT_H)
