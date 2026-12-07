"""Basketball on the gap-bucket offset and the offset scope of basketball /
volleyball / CS2 (only lines with a curve >= 0.70), from 2026-12-08 00:00Z
(docs/sofa/history/POMIAR_LINE_EVIDENCE_SPORTY_2026-12-07.md)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from bet.sofa import epochs
from bet.sofa import line_evidence as le

_REPO = Path(__file__).resolve().parents[2]
ON = datetime(2026, 12, 8, 6, 0, tzinfo=UTC)


def _doc() -> dict:
    printable = {"n": 400, "games": 400,
                 "realised_minus_confidence": [-0.10, -0.15, -0.05]}
    return {
        "keys": {
            "volleyball": {"points_total|OVER": {"printable": printable}},
            "basketball": {"total|OVER": {
                "printable": printable,
                "printable_by_gap": {"4": {"n": 200, "games": 200, "gap_sum": -40.0}}}},
        },
        "sport_printable_by_gap": {"basketball": {"4": {"gap": -0.04}}},
    }


def test_switches_by_day_and_clock() -> None:
    assert epochs.BB_PRICE_GAP_OFFSET_FROM_UTC == datetime(2026, 12, 8, tzinfo=UTC)
    assert epochs.LINE_EVIDENCE_OFFSET_SCOPE_FROM_UTC == datetime(
        2026, 12, 8, tzinfo=UTC)
    assert "basketball" in epochs.price_gap_offset_sports("2026-12-08", ON)
    assert "basketball" not in epochs.price_gap_offset_sports("2026-12-07", ON)
    assert epochs.price_gap_offset_sports("2026-12-07", ON) == frozenset(
        {"football", "tennis", "hockey"})
    assert epochs.line_evidence_offset_scope_sports("2026-12-08", ON) == frozenset(
        {"basketball", "volleyball", "cs2"})
    assert epochs.line_evidence_offset_scope_sports("2026-12-07", ON) == frozenset()
    early = datetime(2026, 12, 7, 23, 0, tzinfo=UTC)
    assert epochs.line_evidence_offset_scope_sports("2026-12-08", early) == frozenset()


def test_scope_keeps_the_curve_below_0_70_and_lowers_above() -> None:
    off = le.LineEvidence(_doc(), v2=True)
    on = le.LineEvidence(_doc(), v2=True,
                         offset_scope_sports=frozenset({"volleyball"}))
    key = "points_total|OVER"
    assert off.offset("volleyball", key) == -0.10
    low_off = off.read("volleyball", key, 0.65, (0.65, "c", 500), 1.40)
    low_on = on.read("volleyball", key, 0.65, (0.65, "c", 500), 1.40)
    assert low_off is not None and low_off.value == 0.55
    assert low_on is not None and low_on.value == 0.65 and low_on.offset == 0.0
    high = on.read("volleyball", key, 0.80, (0.80, "c", 500), 1.40)
    assert high is not None and high.value == 0.70 and high.offset == -0.10


def test_basketball_gap_offset_in_scope_only() -> None:
    ev = le.LineEvidence(_doc(), v2=True, price_gap_shrink_k=200,
                         price_gap_sports=frozenset({"basketball"}),
                         offset_scope_sports=frozenset({"basketball"}))
    key = "total|OVER"
    # curve 0.80 at 1.40: d = +0.086 -> bucket 4; (-40 + 200 x -0.04) / 400
    high = ev.read("basketball", key, 0.80, (0.80, "c", 500), 1.40)
    assert high is not None and high.offset == -0.12 and "sbd4" in high.source
    low = ev.read("basketball", key, 0.65, (0.65, "c", 500), 1.70)
    assert low is not None and low.offset == 0.0 and low.value == 0.65


def test_load_carries_the_scope(tmp_path: Path) -> None:
    path = tmp_path / "ev.json"
    path.write_text(json.dumps(_doc()), encoding="utf-8")
    ev = le.LineEvidence.load(path, offset_scope_sports=frozenset({"cs2"}))
    assert ev.offset_scope_sports == frozenset({"cs2"}) and ev.fitted
    gone = le.LineEvidence.load(tmp_path / "x.json",
                                offset_scope_sports=frozenset({"cs2"}))
    assert gone.offset_scope_sports == frozenset({"cs2"}) and not gone.fitted


def test_every_loader_passes_the_scope() -> None:
    for rel in ("scripts/sofa/run_confidence.py", "scripts/sofa/run_sport_confidence.py",
                "scripts/sofa/verify_legs.py", "scripts/sofa/audit_variants.py"):
        text = (_REPO / rel).read_text(encoding="utf-8")
        assert text.count("price_gap_sports=epochs.price_gap_offset_sports(") == \
            text.count("offset_scope_sports=epochs.line_evidence_offset_scope_sports("), rel
