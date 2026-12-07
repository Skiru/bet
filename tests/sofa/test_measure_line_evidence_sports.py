"""scripts/sofa/measure_line_evidence_sports.py - the vectorised variants
reproduce LineEvidence.read (V0 and the d-bucket variants), the scope rule
leaves lines under PRINTABLE_FROM at the curve, and the PREREG verdict
(offline, synthetic rows)."""

from __future__ import annotations

import importlib.util
import math
import random
import sys
from pathlib import Path
from typing import Any

import numpy as np

from bet.sofa import line_evidence as le

_DIR = Path(__file__).resolve().parents[2] / "scripts" / "sofa"


def _load(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, _DIR / f"{name}.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


m = _load("measure_line_evidence_sports")


def _rows(n_games: int = 160, seed: int = 4) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    keys = [
        ("basketball", "total|OVER"),
        ("basketball", "handicap|AWAY"),
        ("volleyball", "points_total|UNDER"),
        ("cs2", "maps_total|OVER"),
        ("hockey", "winner|HOME"),
    ]
    out: list[dict[str, Any]] = []
    for g in range(n_games):
        day = f"2026-11-{1 + g % 28:02d}"
        for sport, key in keys:
            for _ in range(3):
                p = rng.uniform(0.5, 0.97)
                base = (
                    None if rng.random() < 0.1 else min(0.96, p - rng.uniform(0, 0.06))
                )
                odds = rng.choice([None, round(rng.uniform(1.05, 2.4), 2)])
                y = 1 if rng.random() < (base or p) - 0.06 else 0
                out.append({"sport": sport, "key": key, "p": p, "y": y,
                            "game": f"{day}:{g}", "base": base, "odds": odds})
    return out


def _table() -> tuple[Any, dict[str, Any], list[dict[str, Any]]]:
    rows = _rows()
    doc: dict[str, Any] = le.fit(m.split_rows(rows, None, "2026-11-15"))
    test = [r for r in m.split_rows(rows, "2026-11-15", None)
            if r["base"] is not None and r["sport"] in m.SPORTS]
    return m.build_table(test, doc, m.SPORTS), doc, test


def test_v0_and_gap_variants_equal_line_evidence_read() -> None:
    t, doc, test = _table()
    assert len(t) == len(test)
    idx = list(range(len(t)))
    for gs in (m.INSTALLED_GAP, m.INSTALLED_GAP | {"basketball"},
               m.INSTALLED_GAP | {"volleyball", "cs2"}):
        pairs = m.reference_reads(t, doc, gs, idx, test)
        assert pairs and all(math.isclose(a, b, abs_tol=1e-9) for a, b in pairs)


def test_gap_variant_changes_only_its_sport() -> None:
    t, _, _ = _table()
    v0 = m.variant_confidence(t, m.INSTALLED_GAP, frozenset())
    vb = m.variant_confidence(t, m.INSTALLED_GAP | {"basketball"}, frozenset())
    other = np.asarray(t.sport) != "basketball"
    assert np.array_equal(v0[other], vb[other])
    assert not np.array_equal(v0[~other], vb[~other])


def test_scope_keeps_lines_under_printable_at_curve_or_cap() -> None:
    t, _, _ = _table()
    v0 = m.variant_confidence(t, m.INSTALLED_GAP, frozenset())
    vs = m.variant_confidence(t, m.INSTALLED_GAP, frozenset({"volleyball"}))
    sport = np.asarray(t.sport)
    below = (sport == "volleyball") & (t.base < le.PRINTABLE_FROM)
    above = (sport == "volleyball") & ~below
    # below: no offset - the curve, lowered only by a price-band cap
    assert np.all(vs[below] <= np.round(t.base[below], 4) + 1e-9)
    uncapped = below & (t.cap_n == 0)
    assert np.allclose(vs[uncapped], np.round(t.base[uncapped], 4))
    assert np.any(vs[below] != v0[below])
    assert np.array_equal(vs[above], v0[above])
    assert np.array_equal(vs[sport != "volleyball"], v0[sport != "volleyball"])


def test_verdict_rules() -> None:
    v0 = {"printed_realised_minus_conf": [-0.02, -0.05, 0.01]}
    good = {"dlogloss": [-0.01, -0.02, -0.001], "printed_realised_minus_conf":
            [-0.005, -0.03, 0.02], "enter": 3, "enter_realised_minus_conf":
            [-0.02, -0.1, 0.05]}
    ok = m.split_verdict(good, v0, True, True)
    assert ok["ok"]
    bad_enter = {**good, "enter_realised_minus_conf": [-0.04, -0.1, 0.0]}
    assert not m.split_verdict(bad_enter, v0, True, True)["ok"]
    worse_calib = {**good, "printed_realised_minus_conf": [0.03, 0.0, 0.05]}
    assert not m.split_verdict(worse_calib, v0, True, True)["ok"]
    ci_crosses = {**good, "dlogloss": [-0.01, -0.02, 0.001]}
    assert not m.split_verdict(ci_crosses, v0, True, True)["ok"]
    assert m.split_verdict(ci_crosses, v0, False, True)["ok"]
    above = {**good, "dlogloss": [0.01, 0.001, 0.02]}
    assert not m.split_verdict(above, v0, False, True)["ok"]
    s1 = m.split_verdict(good, v0, True, False)
    assert m.final_verdict({"S1": s1, "S2": {"ok": True}}) == "NOT_MEASURABLE"
    fine, bad = {"ok": True}, {"ok": False}
    assert m.final_verdict({"S1": ok, "S2": fine, "S3": fine}) == "PASSED"
    assert m.final_verdict({"S1": ok, "S2": bad, "S3": fine}) == "NOT_PASSED"


def test_evaluate_runs_offline_on_synthetic_rows() -> None:
    rows = _rows()
    splits = {"S1": ("2026-11-10", "2026-11-10", "2026-11-20", True),
              "S2": ("2026-11-20", "2026-11-20", "2026-11-29", False)}
    out = m.evaluate(rows, lambda _: None, splits)
    assert set(out["verdict"]) == set(m.VARIANTS)
    for s in m.SPORTS:
        assert "V0" in out["splits"]["S1"]["sports"][s]
    for diff in out["splits"]["S1"]["max_abs_diff_vs_LineEvidence_read"].values():
        assert diff < 1e-9
    # synthetic: < MIN_PRINTABLE legs -> not measurable
    assert all(v["status"] == "NOT_MEASURABLE" for v in out["verdict"].values())
