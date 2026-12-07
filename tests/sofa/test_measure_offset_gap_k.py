"""scripts/sofa/measure_offset_gap_k.py - the vectorised variants reproduce
LineEvidence.read, the family rule, the window / ownership split and the
PREREG verdict (offline, synthetic rows)."""

from __future__ import annotations

import importlib.util
import random
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from bet.sofa import line_evidence as le

_PATH = (
    Path(__file__).resolve().parents[2] / "scripts" / "sofa" / "measure_offset_gap_k.py"
)
_SPEC = importlib.util.spec_from_file_location("measure_offset_gap_k", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
m: Any = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = m
_SPEC.loader.exec_module(m)


def _rows(n_games: int = 120, seed: int = 3) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    out: list[dict[str, Any]] = []
    keys = [
        ("football", "cards_points_total|OVER"),
        ("football", "corners_total|UNDER"),
        ("football", "women:goals_total|OVER"),
        ("hockey", "winner|TEAM"),
        ("basketball", "total|OVER"),
    ]
    for g in range(n_games):
        day = f"2026-11-{1 + g % 20:02d}"
        for sport, key in keys:
            for _ in range(3):
                p = rng.uniform(0.55, 0.97)
                base = (
                    None if rng.random() < 0.1 else min(0.95, p - rng.uniform(0, 0.08))
                )
                odds = rng.choice([None, round(rng.uniform(1.05, 2.4), 2)])
                y = 1 if rng.random() < (base or p) - 0.04 else 0
                out.append(
                    {
                        "sport": sport,
                        "key": key,
                        "p": p,
                        "y": y,
                        "game": f"{day}:{g}",
                        "base": base,
                        "odds": odds,
                    }
                )
    return out


def _doc(rows: list[dict[str, Any]]) -> dict[str, Any]:
    doc = le.fit(rows)
    doc["price_gap_shrink_k"] = le.PRICE_GAP_SHRINK_K
    return doc


@pytest.mark.parametrize("k", [0, 25, 200, 800])
def test_vectorised_confidence_equals_line_evidence_read(k: int) -> None:
    rows = _rows()
    doc = _doc(rows)
    doc["price_gap_shrink_k"] = k
    ev = le.LineEvidence(doc, v2=True, bucket_deff=True, price_gap_sports=m.GAP_SPORTS)
    with_base = [r for r in rows if r["base"] is not None]
    t = m.build_table(with_base, doc, {})
    got = m.confidence(t, k=float(k))
    want = [
        ev.read(r["sport"], r["key"], r["p"], (r["base"], "c", 1), r["odds"])
        for r in with_base
    ]
    assert all(w is not None for w in want)
    assert np.allclose(got, [w.value for w in want if w is not None], atol=1e-9)


def test_no_offset_and_no_cap_variants() -> None:
    rows = _rows()
    doc = _doc(rows)
    with_base = [r for r in rows if r["base"] is not None]
    t = m.build_table(with_base, doc, {})
    raw = m.confidence(t, offset=False, cap=False)
    assert np.allclose(raw, np.round(t.base, 4))
    # the offset only lowers (without the cap; the cap may bite deeper on a
    # higher, unlowered value)
    assert (m.confidence(t, cap=False) <= raw + 1e-12).all()
    assert (m.confidence(t) <= m.confidence(t, cap=False) + 1e-12).all()


def test_family_pool_used_only_above_its_minimum() -> None:
    rows = _rows()
    doc = _doc(rows)
    with_base = [r for r in rows if r["base"] is not None]
    fam = {("football:cards", lab): (m.FAMILY_POOL_MIN, -0.5) for lab in "01234"}
    t = m.build_table(with_base, doc, fam)
    sport_pool = m.confidence(t)
    fam_pool = m.confidence(t, pool="family")
    cards = np.asarray([k.startswith("cards") for k in t.key]) & t.gap_on
    assert (fam_pool[cards] <= sport_pool[cards] + 1e-12).all()
    assert np.allclose(fam_pool[~cards], sport_pool[~cards])
    thin = {k: (m.FAMILY_POOL_MIN - 1, -0.5) for k in fam}
    assert np.allclose(
        m.confidence(m.build_table(with_base, doc, thin), pool="family"), sport_pool
    )


def test_family_and_market_rules() -> None:
    assert m.market_of("women:goals_total|OVER") == ("goals_total", "OVER")
    assert m.market_of("cards_points_total|UNDER") == ("cards_points_total", "UNDER")
    assert m.family_of("football", "cards_points_total|OVER") == "football:cards"
    assert m.family_of("football", "shots_on_target_for|OVER") == "football:shots"
    assert m.family_of("tennis", "games_set1_total|OVER") == "tennis:games"
    assert m.family_of("tennis", "aces_total|OVER") == "tennis:aces"
    assert m.family_of("hockey", "winner|TEAM") == "hockey:winner"
    assert m.row_date("s:2026-09-29:14979675") == "2026-09-29"
    with pytest.raises(ValueError):
        m.row_date("no-date")


def test_window_and_owned_keys() -> None:
    comp = {
        "main": [
            {"sport": "football", "key": "a|OVER", "game": "2026-11-01:1"},
            {"sport": "football", "key": "b|OVER", "game": "2026-11-09:2"},
        ],
        "schedule_term": [
            {"sport": "football", "key": "b|OVER", "game": "2026-11-09:2"}
        ],
        "sports": [{"sport": "hockey", "key": "w|TEAM", "game": "s:2026-11-09:3"}],
    }
    w = m.window(comp, "2026-11-07", None)
    assert [len(w[k]) for k in ("main", "schedule_term", "sports")] == [1, 1, 1]
    ev = m.eval_rows(w)
    assert sorted(r["component"] for r in ev) == ["schedule_term", "sports"]


def test_printable_gate() -> None:
    rows = [
        {
            "sport": "hockey",
            "key": "w|TEAM",
            "p": 0.8,
            "y": 1,
            "game": "2026-11-09:1",
            "base": b,
            "odds": o,
        }
        for b, o in ((0.8, 1.2), (0.69, 1.5), (0.8, 1.05), (0.72, 1.2))
    ]
    t = m.build_table(rows, {"keys": {}}, {})
    assert m.printable(t, t.base).tolist() == [True, False, False, False]


def test_bootstrap_and_auc() -> None:
    game = np.repeat(np.arange(50), 4).astype(np.int64)
    vals = np.tile(np.array([0.0, 1.0, 0.0, 1.0]), 50)
    point, lo, hi = m.Boot(game, reps=200).mean(vals)
    assert point == pytest.approx(0.5) and lo <= 0.5 <= hi
    y = np.array([0.0, 0.0, 1.0, 1.0])
    assert m.auc(y, np.array([0.1, 0.2, 0.3, 0.4])) == pytest.approx(1.0)
    assert m.auc(y, np.array([0.5, 0.5, 0.5, 0.5])) == pytest.approx(0.5)


def test_verdict_rule() -> None:
    def v(d: list[float], sport_lo: float, rc: float, ent: float) -> dict[str, Any]:
        return {
            "a_dlogloss": d,
            "by_sport": {"x": {"dlogloss": [0.0, sport_lo, 1.0]}},
            "b": {
                "realised_minus_conf": [rc, 0, 0],
                "enter": 5,
                "enter_realised_minus_conf": [ent, 0, 0],
            },
        }

    assert m.verdict(v([-1.0, -2.0, -0.5], -1.0, 0.0, 0.0))["status"] == "PASSED"
    assert m.verdict(v([-1.0, -2.0, 0.1], -1.0, 0.0, 0.0))["status"] == "NOT_PASSED"
    assert m.verdict(v([-1.0, -2.0, -0.5], 0.1, 0.0, 0.0))["status"] == "NOT_PASSED"
    assert m.verdict(v([-1.0, -2.0, -0.5], -1.0, -0.02, 0.0))["status"] == "NOT_PASSED"
    assert m.verdict(v([-1.0, -2.0, -0.5], -1.0, 0.0, -0.05))["status"] == "NOT_PASSED"
