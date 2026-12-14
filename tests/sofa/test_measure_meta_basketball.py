"""Offline tests of the basketball adapter of the metadata study (synthetic)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from scripts.sofa import measure_meta as mm
from scripts.sofa import measure_meta_basketball as bb

DAY = 86400
T0 = mm._ep("2025-10-25") + 23 * 3600


def _box(seed: float, i: int) -> dict[str, Any]:
    """Today's box and missing list drawn from a numeric outcome."""
    rng = np.random.default_rng(int(abs(seed) * 1000) % 2**32)
    players = {}
    for p in range(1, 13):
        if rng.random() < 0.2:
            continue
        players[p] = {
            "sec": float(600 + 100 * (p % 5)),
            "pa": float(p % 7 + 2),
            "usage": float(p % 4 + 3),
            "pos": "GFC"[p % 3],
        }
    missing = frozenset(p for p in range(1, 13) if p not in players and p % 2)
    return {"players": players, "missing": missing, "has_missing": i % 9 != 4}


def _materialise(recs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**r, **_box(float(r["box"]), int(r["eid"]) - 700)} for r in recs]


def _team_games(n: int = 22) -> list[dict[str, Any]]:
    return _materialise(
        [{"eid": 700 + i, "ts": T0 + i * DAY, "box": float(i)} for i in range(n)]
    )


def test_rotation_k_persist_never_reads_today() -> None:
    games = [{"eid": 700 + i, "ts": T0 + i * DAY, "box": float(i)} for i in range(16)]

    def k_b1(recs: list[dict[str, Any]]) -> list[Any]:
        m = _materialise(recs)
        return [f["K"] for f in bb.b1_features(m, bb.rotation_states(m))]

    def k_b2(recs: list[dict[str, Any]]) -> list[Any]:
        m = _materialise(recs)
        out = []
        for f in bb.b2_features(m, bb.rotation_states(m)):
            out.append(None if f["K"] is None else tuple(sorted(f["K"].items())))
        return out

    assert any(v is not None for v in k_b1(games))
    for r in range(len(games)):
        # S6: today's box and today's missingPlayers (and later games) unread
        assert mm.as_of_invariant(k_b1, games, r, ["box"])
        assert mm.as_of_invariant(k_b2, games, r, ["box"])


def test_k_set_is_prev_absent_and_typed_missing() -> None:
    games = _team_games()
    st = bb.rotation_states(games)
    for i, s in enumerate(st):
        if not s["ok"]:
            continue
        prev = next(g for g in games if g["eid"] == s["prev_eid"])
        assert s["prev_ts"] < games[i]["ts"]
        for p in s["k_set"]:
            assert p not in prev["players"] and p in prev["missing"]
        if not prev["has_missing"]:
            assert s["k_set"] == frozenset() and s["k_source"] == "none"


def test_b1_zero_when_rotation_never_absent() -> None:
    games = [
        {
            "eid": i,
            "ts": T0 + i * DAY,
            "players": {
                p: {"sec": 1200.0, "pa": 10.0, "usage": 5.0, "pos": "G"}
                for p in range(1, 9)
            },
            "missing": frozenset(),
            "has_missing": True,
        }
        for i in range(25)
    ]
    f = bb.b1_features(games, bb.rotation_states(games))
    vals = [v["U"] for v in f if v["U"] is not None]
    assert vals and all(x == (0.0, 0.0) for x in vals)


def _pace_games(n: int = 40) -> list[dict[str, Any]]:
    out = []
    for i in range(n):
        h, a = (1 + i % 4, 1 + (i + 1) % 4)
        out.append(
            {
                "eid": 3000 + i,
                "ts": T0 + (i // 2) * DAY + (i % 2) * 3600,
                "comp": 5,
                "season": 1,
                "home": h,
                "away": a,
                "pace": 95.0 + (i % 5),
            }
        )
    return out


def test_tempo_as_of() -> None:
    games = _pace_games()

    def xs(recs: list[dict[str, Any]]) -> list[Any]:
        return [f["x"] for f in bb.tempo_features(recs)]

    assert any(v is not None for v in xs(games))
    for r in range(len(games)):
        assert mm.as_of_invariant(xs, games, r, ["pace"])


def test_game_pace_and_sds() -> None:
    side = {"fga": 85.0, "orb": 10.0, "tov": 14.0, "fta": 20.0, "sec": 5 * 48 * 60.0}
    assert bb.game_pace([side, side]) == pytest.approx(85 - 10 + 14 + 8.8)
    assert bb.game_pace([side]) is None
    g = {
        "noise": 1.0,
        "period_sd": 4.0,
        "game_sd": None,
        "team_sd": 0.0,
        "quarter_sd": 0.0,
    }
    s = bb.sds(g)
    assert s["side"] == pytest.approx(8.0) and s["q"] == pytest.approx(4 * math.sqrt(2))
    g2 = {
        "noise": 2.0,
        "period_sd": 0.0,
        "game_sd": 1.0,
        "team_sd": 0.0,
        "quarter_sd": 0.0,
    }
    assert bb.sds(g2)["total"] == pytest.approx(2 * 8.0)


def _prep() -> dict[str, Any]:
    walk, meta, sched, pace, nba = [], {}, {}, {}, {}
    for i in range(120):
        ts = mm._ep("2025-10-05") + (i // 2) * DAY + (i % 2) * 3 * 3600 + 23 * 3600
        eid = 50_000 + i
        h, a = 1 + i % 4, 1 + (i + 2) % 4
        if h == a:
            a = 1 + (a % 4)
        comp = bb.NBA
        walk.append(
            {
                "eid": eid,
                "ts": ts,
                "comp": comp,
                "season": 9,
                "home": h,
                "away": a,
                "women": False,
                "eh": [28.0] * 4,
                "ea": [27.0] * 4,
                "yh": [30.0, 25.0, 28.0, 27.0],
                "ya": [26.0, 29.0, 24.0, 30.0],
                "noise": 1.0,
                "period_sd": 6.0,
                "game_sd": 1.0,
                "team_sd": 1.5,
                "quarter_sd": 5.0,
                "n_home": 30,
                "n_away": 30,
            }
        )
        meta[eid] = {
            "ts": ts,
            "comp": comp,
            "comp_name": "NBA",
            "tour_name": "NBA",
            "season": 9,
            "home": h,
            "away": a,
            "status": "finished",
        }
        for t in (h, a):
            sched.setdefault(t, []).append((ts, eid))
        pace[eid] = 98.0 + i % 7
        sides = []
        for t in (h, a):
            pl = {
                t * 100 + p: {
                    "sec": 900.0 + p,
                    "pa": float(p),
                    "usage": float(p + 1),
                    "pos": "GFC"[p % 3],
                }
                for p in range(10)
                if (p + i) % 6
            }
            sides.append(
                {
                    "players": pl,
                    "missing": frozenset(
                        t * 100 + p for p in range(10) if not (p + i) % 6
                    ),
                    "has_missing": True,
                }
            )
        nba[eid] = sides
    for t in sched:
        sched[t].sort()
    players = {
        "rows": [
            {
                "eid": w["eid"],
                "ts": w["ts"],
                "team": w["home"],
                "pid": w["home"] * 100 + 1,
                "market": m,
                "mean": 10.0,
                "alpha": 0.05,
                "y": 11.0,
                "n": 20,
            }
            for w in walk
            for m in bb.B2_MARKETS
        ]
    }
    return {
        "walk": walk,
        "sched": sched,
        "meta": meta,
        "friendly": set(),
        "pace": pace,
        "pace_box": dict.fromkeys(pace, (80.0, 80.0, 2880.0, 2880.0)),
        "nba": nba,
        "fetched": {},
    }, players


def test_adapter_rows_features_and_placebo() -> None:
    prep, players = _prep()
    ad = bb.BasketballAdapter(prep=prep, players=players)
    assert isinstance(ad, mm.SportAdapter)
    assert bb.NBA in ad._b3_comps()
    for fam in ("B1", "B2", "B3", "B4"):
        frame = mm.frame_from_rows(fam, ad.baseline_rows(fam))
        keys = set(frame.keys())
        assert set(ad.outcomes(fam)) == keys
        lv = ad.specs[fam].levels[-1]
        x = ad.feature_rows(fam, lv, None)
        assert x, fam
        assert set(x) <= keys
        assert all(len(v) == len(ad.specs[fam].features) for v in x.values())
        for s in range(3):
            mm.check_draws(frame, ad.placebo_draw(fam, lv, s, None))
    b4 = mm.frame_from_rows("B4", ad.baseline_rows("B4"))
    assert set(b4.market.tolist()) == {bb.TOTAL, bb.H1_TOTAL, bb.Q_TOTAL}
    assert ad.feature_rows("B3", "lag", None)
    assert set(ad.strata("B1")["k_absence_source"].values()) <= {"prev_game", "none"}


def test_b4_placebo_uses_other_teams_earlier() -> None:
    prep, players = _prep()
    ad = bb.BasketballAdapter(prep=prep, players=players)
    games = {g["eid"]: g for g in ad._games("B4")}
    for s in range(5):
        d = ad.placebo_draw("B4", "K", s, None)
        assert d
        for k, dr in d.items():
            assert dr.donor_ts < games[k[0]]["ts"]


def test_pos_group_is_the_first_letter() -> None:
    """Class (a) fix 2026-12-14 (B2): compound box positions map to the
    group of their first letter; anything else has no group."""
    cases = {"G": "G", "F": "F", "C": "C", "GF": "G", "FC": "F", "CF": "C"}
    cases.update({"FG": "F", "": "", "X": "", "gf": "G"})
    for pos, grp in cases.items():
        assert bb.pos_group(pos) == grp, pos
    assert bb.pos_group(None) == ""


def test_b2_absent_compound_position_enters_its_group() -> None:
    """An absent GF teammate counts in group G's x1 (before the fix he read
    group "GF", which no row reads, so x1 stayed 0)."""
    poss = {1: "GF", 2: "FC", 3: "CF", 4: "FG", 5: "G", 6: "C"}
    games = []
    for i in range(14):
        players = {
            p: {"sec": 600.0 + 10 * p, "pa": 5.0, "usage": 4.0, "pos": poss[p]}
            for p in poss
            if not (i >= 12 and p == 1)
        }
        games.append(
            {
                "eid": 900 + i,
                "ts": T0 + i * DAY,
                "players": players,
                "missing": frozenset({1}) if i >= 12 else frozenset(),
                "has_missing": True,
            }
        )
    st = bb.rotation_states(games)
    assert set(st[12]["pos"].values()) <= {"G", "F", "C"}
    assert st[12]["pos"][1] == "G" and st[12]["pos"][2] == "F"
    assert st[12]["pos"][3] == "C" and st[12]["pos"][4] == "F"
    f = bb.b2_features(games, st)[12]["U"]
    assert f["G"][0] > 0.1 and f["F"][0] == 0.0 and f["C"][0] == 0.0
    assert f[""][0] == 0.0 and f["G"][1] == f["F"][1] > 0


def test_b2_row_reads_the_subjects_mapped_group() -> None:
    prep, players = _prep()
    for sides in prep["nba"].values():
        for side in sides:
            for v in side["players"].values():
                v["pos"] = {"G": "GF", "F": "FC", "C": "CF"}[v["pos"]]
    ad = bb.BasketballAdapter(prep=prep, players=players)
    x = ad.feature_rows("B2", "U", None)
    b2 = ad._cache["b2"]
    assert x
    for k, v in x.items():
        team = next(r["team"] for r in players["rows"] if r["eid"] == k[0])
        pos = prep["nba"][k[0]][k[3]]["players"].get(k[2], {}).get("pos")
        if k[2] not in ad._cache["rot"][(k[0], team)]["u_set"]:
            assert tuple(v) == tuple(b2[(k[0], team)]["U"][bb.pos_group(pos)])
    assert any(
        bb.pos_group(prep["nba"][k[0]][k[3]]["players"].get(k[2], {}).get("pos")) == "F"
        for k in x
    )


def test_box_complete_rule() -> None:
    """Class (a) fix 2026-12-14 (B4): FGA > 0 on both sides, game seconds
    within [R - 180, R + 1320] (NBA exactly [2,700; 4,200])."""
    assert bb.box_complete((80, 75, 2700, 4200), 2880.0)
    assert not bb.box_complete((0, 75, 2880, 2880), 2880.0)
    assert not bb.box_complete((80, 0, 2880, 2880), 2880.0)
    assert not bb.box_complete((80, 75, 2699, 2880), 2880.0)
    assert not bb.box_complete((80, 75, 2880, 4201), 2880.0)
    assert bb.box_complete((70, 70, 2220, 3720), 2400.0)
    assert not bb.box_complete((70, 70, 2219, 2400), 2400.0)
    assert not bb.box_complete((70, 70, 4200, 4200), 2400.0)  # doubled seconds


def test_regulation_seconds_snaps_per_competition() -> None:
    parts = {
        1: (80, 80, 2880, 2875),
        2: (80, 80, 2880, 2880),
        3: (70, 70, 2340, 2335),
        4: (70, 70, 2400, 2400),
        5: (70, 70, 2880, 2880),  # comp 3, late: not read while early exists
        6: (70, 70, 2880, 2880),  # comp 4: only late games -> all of them
    }
    comp = {1: 10, 2: 10, 3: 20, 4: 20, 5: 20, 6: 30}
    ts = {1: 1, 2: 2, 3: 3, 4: 4, 5: 99, 6: 99}
    reg = bb.regulation_seconds(parts, comp, ts, before=50)
    assert reg == {10: 2880.0, 20: 2400.0, 30: 2880.0}


def test_tempo_skips_an_incomplete_box_as_input_only() -> None:
    prep, players = _prep()
    bad = sorted(prep["pace"])[40]

    def feats(pace: float, box: tuple[float, ...]) -> tuple[Any, Any]:
        p2 = dict(prep)
        p2["pace"] = {**prep["pace"], bad: pace}
        p2["pace_box"] = {**prep["pace_box"], bad: box}
        ad = bb.BasketballAdapter(prep=p2, players=players)
        return ad.feature_rows("B4", "K", None), ad.pace_rule

    incomplete = (0.0, 80.0, 2880.0, 2880.0)  # FGA missing on one side
    x_abs, rule = feats(3000.0, incomplete)
    x_norm, _ = feats(prep["pace"][bad], incomplete)
    assert rule["excluded"] == 1 and rule["fga_zero"] == 1
    assert bb.NBA in rule["comps_2880"]
    # the bad game's own rows stay (feature from other games) ...
    assert (bad, bb.TOTAL, 0, -1) in x_abs
    # ... and its pace never enters a later game's tempo, whatever it says
    assert x_abs == x_norm
    # a complete box with that pace would have moved later features
    x_kept, rule2 = feats(3000.0, (80.0, 80.0, 2880.0, 2880.0))
    assert rule2["excluded"] == 0 and x_kept != x_abs
    # doubled seconds (LNB Elite-like) are out too
    _x, rule3 = feats(3000.0, (80.0, 80.0, 4200.0, 4210.0))
    assert rule3["seconds_out"] == 1 and rule3["excluded"] == 1


def test_asof_pos_group_reads_only_earlier_boxes() -> None:
    hist = [
        (T0, 1, "G"),
        (T0 + DAY, 2, "FC"),
        (T0 + 2 * DAY, 3, ""),
        (T0 + 3 * DAY, 4, "C"),
    ]
    assert bb.asof_pos_group(hist, T0 + 2 * DAY, 9) == "F"  # empty box position skipped
    assert (
        bb.asof_pos_group(hist, T0 + 3 * DAY, 4) == "F"
    )  # the game itself is never read
    assert bb.asof_pos_group(hist, T0 + 3 * DAY, 9) == "C"
    assert bb.asof_pos_group(hist, T0 - 1, 9) == ""
    assert bb.asof_pos_group([], T0, 9) == ""


def _k_subject_games() -> list[dict[str, Any]]:
    """Player 1 (G, high usage) missing in game 12 (typed `missing`), back
    in game 13: he is in game 13's K_persist set."""
    poss = {1: "G", 2: "G", 3: "F", 4: "F", 5: "C", 6: "C"}
    games = []
    for i in range(14):
        players = {
            p: {
                "sec": 600.0 + 30 * p,
                "pa": 5.0,
                "usage": 2.0 + 3 * (p == 1),
                "pos": poss[p],
            }
            for p in poss
            if not (i == 12 and p in (1, 4))
        }
        games.append(
            {
                "eid": 900 + i,
                "ts": T0 + i * DAY,
                "players": players,
                "missing": frozenset({1, 4}) if i == 12 else frozenset(),
                "has_missing": True,
            }
        )
    return games


def test_b2_subject_never_in_his_own_k_set() -> None:
    """Class (a) fix 2026-12-14 (review_iter2 X2): a subject missing last
    game and playing today is in the team's K_persist set, but his own
    minutes / usage never enter his own K feature."""
    games = _k_subject_games()
    st = bb.rotation_states(games)
    f2 = bb.b2_features(games, st)
    s, f = st[13], f2[13]
    assert s["k_set"] == frozenset({1, 4})
    team_k = f["K"]["G"]
    mine = bb.b2_subject_x(s, f, "K", 1, "G")
    other = bb.b2_subject_x(s, f, "K", 2, "G")
    assert mine is not None and other is not None
    ref = f["ref"]["G"]
    # without the subject only player 4 (group F) is absent
    assert mine[0] == pytest.approx(0.0 - ref[0])
    assert mine[1] == pytest.approx(s["shares"]["usage"][4] - ref[1])
    # a teammate keeps the team-level value (both absent players count)
    assert other == pytest.approx(team_k)
    assert mine[1] < other[1] and mine[0] < other[0]
    # U: the subject plays today, so the U set never holds him - unchanged
    assert bb.b2_subject_x(s, f, "U", 1, "G") == pytest.approx(f["U"]["G"])


class _TodayBoxMutant(bb.BasketballAdapter):
    """The pre-fix K: the subject's group read from the target game's box."""

    def _b2_group(self, eid: int, side: int, pid: int, ts: int, lvl: str) -> str:
        return super()._b2_group(eid, side, pid, ts, "U")


def _alter_box(prep: dict[str, Any], eid: int) -> None:
    for side in prep["nba"][eid]:
        pl = side["players"]
        for pid in sorted(pl)[:2]:
            if pid % 100 != 1:
                del pl[pid]
        for v in pl.values():
            v["pos"] = {"G": "C", "F": "G", "C": "F"}[v["pos"][0]]
            v["sec"] *= 2.0
            v["usage"] += 7.0
        side["missing"] = frozenset()
        side["has_missing"] = False


def test_b2_k_feature_unchanged_when_the_target_box_is_altered() -> None:
    """S6 for B2 at K, mutation-checked: altering the target game's box
    (positions, minutes, usage, who played, its missing list) leaves every K
    feature of that game's rows unchanged, while U changes and the pre-fix
    K (position from today's box) changes too."""
    prep, players = _prep()
    base = bb.BasketballAdapter(prep=prep, players=players).feature_rows(
        "B2", "K", None
    )
    base_u = bb.BasketballAdapter(prep=prep, players=players).feature_rows(
        "B2", "U", None
    )
    mut0 = _TodayBoxMutant(prep=prep, players=players).feature_rows("B2", "K", None)
    targets = sorted({k[0] for k in base})[20:60:4]
    assert targets
    u_moved = mut_moved = 0
    for eid in targets:
        p2, _ = _prep()
        _alter_box(p2, eid)
        k2 = bb.BasketballAdapter(prep=p2, players=players).feature_rows(
            "B2", "K", None
        )
        u2 = bb.BasketballAdapter(prep=p2, players=players).feature_rows(
            "B2", "U", None
        )
        m2 = _TodayBoxMutant(prep=p2, players=players).feature_rows("B2", "K", None)
        rows = [k for k in base if k[0] == eid]
        assert rows
        for k in rows:
            assert k2.get(k) == base[k], (eid, k)
            u_moved += base_u.get(k) != u2.get(k)
            mut_moved += mut0.get(k) != m2.get(k)
    assert u_moved > 0  # the alteration is real
    assert mut_moved > 0  # the test catches a K that reads today's box
