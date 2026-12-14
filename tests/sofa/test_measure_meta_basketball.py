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
