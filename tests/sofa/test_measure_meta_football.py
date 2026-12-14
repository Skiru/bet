"""Offline tests of the football adapter of the metadata study (synthetic
data, no database, no tape file): s.13 football items."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from scripts.sofa import measure_meta as mm
from scripts.sofa import measure_meta_football as fb
from scripts.sofa import measure_meta_football_tap as tap

DAY = 86400
T0 = mm._ep("2026-01-05") + 18 * 3600  # 18:00Z
POS = ["G", "D", "D", "D", "D", "M", "M", "M", "F", "F", "F"]


def _squad(team: int) -> list[tuple[int, str]]:
    """14 players: the 11 above plus a spare D, M, F."""
    base = [(team * 100 + i, p) for i, p in enumerate(POS)]
    return base + [
        (team * 100 + 11, "D"),
        (team * 100 + 12, "M"),
        (team * 100 + 13, "F"),
    ]


def _records(
    n_matches: int = 10, seed: int = 0, rotate: bool = True
) -> list[dict[str, Any]]:
    """Flat player-start records of team 1 (and its opponents' ids), one
    match every 3 days; the spare players rotate in when ``rotate``."""
    rng = np.random.default_rng(seed)
    recs: list[dict[str, Any]] = []
    sq = _squad(1)
    for i in range(n_matches):
        ts = T0 + i * 3 * DAY
        xi = list(sq[:11])
        if rotate and i % 4 == 2:
            xi[0] = (900 + i % 2, "G")  # a second / third goalkeeper starts
        if rotate and i % 3 == 1:
            xi[1] = sq[11]  # spare D in
            xi[6] = sq[12]  # spare M in
        for pid, p in xi:
            recs.append(
                {
                    "eid": 1000 + i,
                    "ts": ts,
                    "t_b": fb.t_build(ts),
                    "team": 1,
                    "pid": pid,
                    "pos": p,
                    "minutes": 90.0,
                    "cross": float(rng.poisson(2.0)),
                    "tackle": float(rng.poisson(2.0)),
                    "shot": float(rng.poisson(1.0)),
                    "sot": float(rng.poisson(0.4)),
                    "offside": float(rng.poisson(0.2)),
                    "card": float(rng.poisson(0.2)),
                    "saves": float(rng.poisson(3.0)) if p == "G" else math.nan,
                    "conceded": float(rng.poisson(1.0)) if p == "G" else math.nan,
                }
            )
    return recs


OUTCOMES = ("cross", "tackle", "shot", "sot", "offside", "card", "saves", "conceded")


def _sides(
    recs: list[dict[str, Any]], missing: dict[int, set[int]] | None = None
) -> list[fb.SideRec]:
    by: dict[int, list[dict[str, Any]]] = {}
    for r in recs:
        by.setdefault(int(r["eid"]), []).append(r)
    out = []
    for eid, rs in sorted(by.items()):
        out.append(
            fb.SideRec(
                eid=eid,
                ts=int(rs[0]["ts"]),
                team=int(rs[0]["team"]),
                comp=17,
                season=5,
                reserve=False,
                formation="4-3-3",
                has_missing_key=True,
                starters=[int(r["pid"]) for r in rs],
                pos=[fb.pos_group(r["pos"]) for r in rs],
                minutes=[float(r["minutes"]) for r in rs],
                values={s: [float(r[s]) for r in rs] for s in fb.STATS},
                saves=[float(r["saves"]) for r in rs],
                conceded=[float(r["conceded"]) for r in rs],
                squad=frozenset(int(r["pid"]) for r in rs),
                missing=frozenset((missing or {}).get(eid, set())),
            )
        )
    return out


def _sweep(
    recs: list[dict[str, Any]], missing: dict[int, set[int]] | None = None
) -> dict[tuple[int, int], dict[str, Any]]:
    sides = _sides(recs, missing)
    targets = [
        fb.XiTarget(
            r.eid, r.ts, r.team, r.comp, r.season, dict.fromkeys(fb.XI_FAMILY, 10), r
        )
        for r in sides
    ]
    sched = {1: sorted((r.ts, r.eid) for r in sides)}
    return fb.xi_sweep(sides, targets, sched)


def _xi_feature(fam: str, level: str):  # type: ignore[no-untyped-def]
    def fn(records: list[dict[str, Any]]) -> list[Any]:
        res = _sweep(records)
        out = []
        for r in records:
            v = res[(int(r["eid"]), 1)].get(fam)
            out.append(None if v is None else v[level])
        return out

    return fn


@pytest.mark.parametrize("fam", ["F1", "F2", "F4", "F5", "F5sot", "F6", "F7"])
@pytest.mark.parametrize("level", ["U", "K"])
def test_xi_features_as_of_invariant(fam: str, level: str) -> None:
    """s.13: the feature of a row never changes when the statistics of
    matches starting after t_b - 3 h (the studied one included) change."""
    recs = _records(10)
    r = next(i for i, q in enumerate(recs) if q["eid"] == 1007)
    assert mm.as_of_invariant(_xi_feature(fam, level), recs, r, OUTCOMES, seeds=(0, 1))


def test_xi_index_zero_when_today_equals_the_sample() -> None:
    """s.13: XI deviation = 0 when today's XI = every sample XI."""
    res = _sweep(_records(8, rotate=False))
    for fam in ("F1", "F2", "F4", "F5", "F5sot", "F6", "F7"):
        v = res[(1007, 1)][fam]
        assert v is not None and v["U"] == pytest.approx(0.0, abs=1e-12)
        assert v["K"] == pytest.approx(0.0, abs=1e-12)


def test_k_never_reads_the_studied_match_missing_players() -> None:
    """S6: K is the same whatever today's missingPlayers say."""
    recs = _records(8)
    a = _sweep(recs, {1007: set()})
    b = _sweep(recs, {1007: {100, 101, 105}})
    assert a[(1007, 1)]["F1"]["K"] == b[(1007, 1)]["F1"]["K"]
    assert a[(1007, 1)]["ksrc"] == b[(1007, 1)]["ksrc"]


def test_k_persist_from_the_previous_match_only() -> None:
    """K_persist: missing type "missing" in the PREVIOUS match and not in its
    squad; a list two matches back is never read; no key = none."""
    recs = _records(8, rotate=False)
    sides = _sides(recs, {1005: {101}, 1006: {999}})
    prev = next(s for s in sides if s.eid == 1006)
    assert fb.k_persist(prev) == (frozenset({999}), "prev_list")
    in_squad = fb.SideRec(**{**prev.__dict__, "missing": frozenset({101})})
    assert fb.k_persist(in_squad)[0] == frozenset()  # listed AND in the squad: no
    nokey = fb.SideRec(**{**prev.__dict__, "has_missing_key": False})
    assert fb.k_persist(nokey) == (frozenset(), "none")
    assert fb.k_persist(None) == (frozenset(), "none")
    tgt = fb.XiTarget(1007, prev.ts + 3 * DAY, 1, 17, 5, {}, None)
    rec_of = {(s.eid, s.team): s for s in sides}
    sched = sorted((s.ts, s.eid) for s in sides)
    got = fb._previous(tgt, fb.cutoff(tgt.ts), rec_of, sched)
    assert got is not None and got.eid == 1006
    # a match of the same day after the cut is not "previous"
    late = [*sched, (fb.cutoff(tgt.ts) + 3600, 4242)]
    assert fb._previous(tgt, fb.cutoff(tgt.ts), rec_of, late).eid == 1006  # type: ignore[union-attr]


def test_k_xi_replaces_from_the_same_position_group() -> None:
    """K-XI: a K_persist D leaves, the next D of the ranking comes in."""
    sides = _sides(_records(6))  # spare D 111 started match 1001 and 1004
    xi = fb.k_xi(sides, frozenset({101}))
    assert xi is not None and len(xi) == 11
    pids = {p for p, _ in xi}
    assert 101 not in pids and 111 in pids
    assert dict(xi)[111] == 1  # D
    assert sum(1 for _, g in xi if g == 1) == 4
    full = fb.k_xi(sides, frozenset())
    assert full is not None and 111 not in {p for p, _ in full}


def test_k_xi_none_without_eleven() -> None:
    sides = _sides(_records(3, rotate=False))
    absent = frozenset(s for s in sides[-1].starters[:5])
    assert fb.k_xi(sides, absent) is None
    assert fb.k_xi([], frozenset()) is None


def test_zero_fill_only_on_closed_sums() -> None:
    """Q1 zero-fill: a missing key of an appearing player is 0 only when the
    side's team figure closes; a gap never enters a player rate."""
    assert tap.player_value({}, "totalCross", True, True) == 0.0
    assert math.isnan(tap.player_value({}, "totalCross", True, False))
    assert math.isnan(tap.player_value({"totalCross": 3}, "totalCross", False, True))
    figs = {("accurateCross", "total"): 5.0, ("fouls", "value"): 9.0}
    app = [{"totalCross": 2, "fouls": 3}, {"totalCross": 3, "fouls": 1}]
    assert tap.closed_keys(app, figs) == frozenset({"totalCross"})
    recs = _records(4, rotate=False)
    sides = _sides(recs)
    sides[0].values["cross"][3] = math.nan
    book = fb.PlayerBook()
    book.add_player(sides[0])
    pid = sides[0].starters[3]
    assert ("cross", pid) not in book.own  # the gap is not a zero
    assert book.own[("tackle", pid)].n == 1


def test_book_selection_r11() -> None:
    """R11: table only when both directions read it; a mixed market plain."""
    plain, table = fb.BOOKS.index("plain"), fb.BOOKS.index("table")
    assert fb.book_for("corners_for") == plain
    assert fb.book_for("fouls_1h_total") == table  # OVER and UNDER listed
    assert fb.book_for("shots_on_target_total") == plain  # OVER only
    assert fb.book_for("tackles_for") == plain
    cols = {
        "ev": np.array([1, 1, 1, 1]),
        "market": np.array([0, 0, 1, 1]),
        "book": np.array([plain, table, plain, table]),
        "ts": np.array([T0] * 4),
    }
    idx = fb.tape_rows(
        cols, ("corners_for", "fouls_1h_total"), ["corners_for", "fouls_1h_total"]
    )
    assert idx.tolist() == [0, 3]


def test_dedup_after_book_choice() -> None:
    """One key per book; identical duplicates collapse, different raise."""
    row = mm.BaselineRow(
        1, T0, fb.t_build(T0), 17, "corners_for", 0, 0, 4.8, 0.12, 10, 7
    )
    assert len(mm.dedup([row, row])) == 1
    with pytest.raises(mm.DuplicateMismatchError):
        mm.dedup([row, row._replace(centre=5.1)])


def test_placebo_pool_strictly_earlier_same_team_season() -> None:
    """Placebo: the donor XI is from the team-season's earlier lineup
    matches (>= 3 back), never the studied one or a later one."""
    res = _sweep(_records(10))
    v = res[(1009, 1)]
    pool = v["pool"]
    assert all(t < fb.cutoff(T0 + 9 * 3 * DAY) + 1 for t, _ in pool)
    assert 1009 not in {e for _, e in pool}
    rng = np.random.default_rng(0)
    for _ in range(50):
        d = mm.draw_earlier(pool, T0 + 9 * 3 * DAY, 1009, rng)
        assert d is not None and d[1] <= 1006


def _pair_rows() -> list[dict[str, Any]]:
    out = []
    for i in range(14):
        opp = 2 if i % 2 == 0 else 3 + i
        for side, team, o in ((0, 1, opp), (1, opp, 1)):
            out.append(
                {
                    "eid": 500 + i,
                    "ts": T0 + i * 4 * DAY,
                    "t_b": fb.t_build(T0 + i * 4 * DAY),
                    "market": "goals_for",
                    "side": side,
                    "team": team,
                    "opp": o,
                    "centre": 1.4,
                    "y": float(i % 3),
                }
            )
    return out


def _pair_fn(records: list[dict[str, Any]]) -> list[Any]:
    rows = [
        fb.PairRow(
            r["eid"],
            r["ts"],
            r["market"],
            r["side"],
            r["team"],
            r["opp"],
            r["centre"],
            r["y"],
        )
        for r in records
    ]
    res = fb.pair_sweep(rows)
    out = []
    for r in records:
        p = res.get((r["eid"], r["market"], 0, r["side"]))
        out.append(None if p is None else (p["k"], p["rbar"], tuple(p["cand_r"])))
    return out


def test_pair_feature_as_of_invariant() -> None:
    recs = _pair_rows()
    r = next(i for i, q in enumerate(recs) if q["eid"] == 512 and q["side"] == 0)
    assert mm.as_of_invariant(_pair_fn, recs, r, ("y",), seeds=(0, 1, 2))


def test_pair_memory_and_placebo_candidates() -> None:
    res = fb.pair_sweep(
        [
            fb.PairRow(
                r["eid"],
                r["ts"],
                r["market"],
                r["side"],
                r["team"],
                r["opp"],
                r["centre"],
                r["y"],
            )
            for r in _pair_rows()
        ]
    )
    p = res[(512, "goals_for", 0, 0)]  # team 1 vs 2: met at 500..510 (6 times)
    assert p["k"] == 5
    want = np.mean([fb.residual(float(i % 3), 1.4) for i in (2, 4, 6, 8, 10)])
    assert p["rbar"] == pytest.approx(want)
    # candidates: other opponents only, the two latest earlier matches out
    assert set(p["cand_eid"]) == {501, 503, 505, 507, 509}  # 511: 2nd latest
    assert max(p["cand_ts"]) < T0 + 12 * 4 * DAY
    d = fb.pair_placebo({**p, "k": 2}, np.random.default_rng(3))
    assert d is not None and d[0] in p["cand_eid"] and d[1] < T0 + 12 * 4 * DAY
    assert fb.pair_placebo({**p, "k": 9}, np.random.default_rng(3)) is None
    assert fb.pair_x(5, 0.2, math.inf) == 0.0
    assert fb.pair_x(5, 0.2, 5.0) == pytest.approx(0.1)


def test_nb_over_matches_the_poisson_and_nb_sums() -> None:
    lam = 2.3
    pois = 1 - sum(math.exp(-lam) * lam**k / math.factorial(k) for k in range(3))
    assert fb.nb_over(lam, 0.0, 2.5) == pytest.approx(pois)
    r = 5.0
    q = lam / (r + lam)
    pmf = [math.comb(k + 4, k) * (r / (r + lam)) ** r * q**k for k in range(3)]
    assert fb.nb_over(lam, 1 / r, 2.5) == pytest.approx(1 - sum(pmf))


def test_xi_families_split_windows() -> None:
    assert mm.split_of("F1", mm._ep("2026-08-02")) == "exam"
    assert mm.split_of("F2", mm._ep("2026-09-01")) == "burned"
    assert mm.split_of("F10", mm._ep("2026-10-12")) == "burned"
    assert mm.split_of("F10", mm._ep("2026-10-13")) == "exam"
    with pytest.raises(mm.ExamWindowError):
        mm.split_of("F1", mm._ep("2026-12-09"))


def _card_matches(n: int = 260) -> list[dict[str, Any]]:
    rng = np.random.default_rng(5)
    out = []
    for i in range(n):
        h1 = (float(rng.poisson(0.8)), float(rng.poisson(0.8)))
        h2 = (float(rng.poisson(1.3)), float(rng.poisson(1.3)))
        out.append(
            {
                "event_id": 7000 + i,
                "ts": T0 + i * 6 * 3600,
                "comp": 17 if i % 2 else 8,
                "women": False,
                "halves": (h1, h2),
                "y": float(sum(h1) + sum(h2)),
            }
        )
    return out


def test_card_half_share_as_of_invariant() -> None:
    """F2 halves: the competition share of a match reads only matches
    starting <= t_b - 3 h (its own halves and later ones never)."""
    recs = _card_matches()

    def fn(records: list[dict[str, Any]]) -> list[Any]:
        rs = [
            {**r, "halves": ((r["y"] * 0.4, 0.0), (r["y"] * 0.6, 0.0))} for r in records
        ]
        sh = fb.card_half_shares(rs)
        return [sh[int(r["event_id"])] for r in records]

    r = 250
    assert fn(recs)[r] is not None
    assert mm.as_of_invariant(fn, recs, r, ("y",), seeds=(0, 1))


def test_half_rows_split_the_side_centre() -> None:
    from bet.sofa.football_card_halves import HALF_NB_R

    rows = [
        (
            mm.BaselineRow(
                9, T0, fb.t_build(T0), 17, "cards_points_for", 0, s, c, 0.04, 10, t
            ),
            2.0,
            t,
        )
        for s, c, t in ((0, 2.0, 11), (1, 3.0, 12))
    ]
    out = fb.half_rows(rows, 0.4, ((1.0, 0.0), (1.0, 2.0)))
    by = {(r.market, r.side): (r, y) for r, y, _ in out}
    assert by[("cards_points_1h_for", 0)][0].centre == pytest.approx(0.8)
    assert by[("cards_points_2h_for", 1)][0].centre == pytest.approx(1.8)
    tot = by[("cards_points_2h_total", -1)][0]
    assert tot.centre == pytest.approx(3.0)
    r2 = HALF_NB_R[2]
    var = sum(m + m * m / r2 for m in (1.2, 1.8))
    assert tot.centre + tot.dispersion * tot.centre**2 == pytest.approx(var)
    assert by[("cards_points_2h_total", -1)][1] == 3.0
    assert by[("cards_points_1h_for", 1)][1] == 0.0
    none = fb.half_rows(rows, 0.4, None)
    assert all(math.isnan(y) for _, y, _ in none)
