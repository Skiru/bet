"""The line-evidence gap offset's shrink weight K: 200 before, 800 from
epochs.PRICE_GAP_SHRINK_K_800_FROM_UTC (2026-12-08 00:00Z), by the day being
built and the build clock - never by the evidence file the morning wrote
(docs/sofa/history/POMIAR_OFFSET_GAP_K_2026-12-07.md)."""

from __future__ import annotations

import inspect
from datetime import UTC, datetime
from pathlib import Path

from bet.sofa import epochs
from bet.sofa import line_evidence as le
from scripts.sofa import audit_ledger

_REPO = Path(__file__).resolve().parents[2]


def _doc(file_k: int) -> dict:
    return {
        "price_gap_shrink_k": file_k,
        "keys": {"football": {"k|OVER": {"printable_by_gap": {
            "4": {"n": 200, "games": 200, "gap_sum": -40.0}}}}},  # key -0.20
        "sport_printable_by_gap": {"football": {"4": {"gap": -0.04}}},
    }


def test_switch_is_next_day_midnight_and_before_value_matches_module() -> None:
    assert epochs.PRICE_GAP_SHRINK_K_800_FROM_UTC == datetime(2026, 12, 8, tzinfo=UTC)
    assert epochs.PRICE_GAP_SHRINK_K_BEFORE == le.PRICE_GAP_SHRINK_K == 200
    assert epochs.PRICE_GAP_SHRINK_K_800 == 800
    assert "PRICE_GAP_SHRINK_K" in le.UNFITTED_CONSTANTS


def test_k_by_day_and_build_clock() -> None:
    late = datetime(2026, 12, 8, 6, 0, tzinfo=UTC)
    early = datetime(2026, 12, 7, 20, 0, tzinfo=UTC)
    assert epochs.price_gap_shrink_k("2026-12-08", late) == 800
    assert epochs.price_gap_shrink_k("2026-12-20", late) == 800
    # a rebuild of 12-07 after the switch keeps its day's K
    assert epochs.price_gap_shrink_k("2026-12-07", late) == 200
    # a build clock before the switch (replay) stays on 200
    assert epochs.price_gap_shrink_k("2026-12-08", early) == 200
    assert epochs.price_gap_shrink_k("2026-12-07", early) == 200


def test_the_day_k_wins_over_the_file_k() -> None:
    # key mean -0.20 over 200 lines, sport -0.04: K 200 -> -0.12, K 800 -> -0.072
    for file_k in (200, 800):
        ev200 = le.LineEvidence(_doc(file_k), price_gap_shrink_k=200)
        ev800 = le.LineEvidence(_doc(file_k), price_gap_shrink_k=800)
        assert ev200.gap_offset("football", "k|OVER", 0.80, 1.40) == (-0.12, "4")
        assert ev800.gap_offset("football", "k|OVER", 0.80, 1.40) == (-0.072, "4")
    # None: the file's K (older callers, measurements)
    assert le.LineEvidence(_doc(800)).gap_offset(
        "football", "k|OVER", 0.80, 1.40) == (-0.072, "4")
    assert le.LineEvidence(_doc(200)).gap_offset(
        "football", "k|OVER", 0.80, 1.40) == (-0.12, "4")


def test_load_carries_the_day_k(tmp_path: Path) -> None:
    import json
    path = tmp_path / "ev.json"
    path.write_text(json.dumps(_doc(200)), encoding="utf-8")
    ev = le.LineEvidence.load(path, price_gap_sports=frozenset({"football"}),
                              price_gap_shrink_k=800)
    assert ev.price_gap_shrink_k == 800
    assert ev.gap_offset("football", "k|OVER", 0.80, 1.40) == (-0.072, "4")
    missing = le.LineEvidence.load(tmp_path / "none.json", price_gap_shrink_k=800)
    assert missing.price_gap_shrink_k == 800


def test_every_evidence_loader_passes_the_day_k() -> None:
    # every place that loads the evidence for a day passes K with the sports
    for rel in ("scripts/sofa/run_confidence.py", "scripts/sofa/run_sport_confidence.py",
                "scripts/sofa/verify_legs.py", "scripts/sofa/audit_variants.py"):
        text = (_REPO / rel).read_text(encoding="utf-8")
        assert text.count("price_gap_sports=epochs.price_gap_offset_sports(") == \
            text.count("price_gap_shrink_k=epochs.price_gap_shrink_k("), rel
    fit = (_REPO / "scripts/sofa/fit_line_evidence.py").read_text(encoding="utf-8")
    assert "epochs.price_gap_shrink_k(" in fit
    assert "price_gap_shrink_k" in inspect.signature(le.LineEvidence.load).parameters


def test_ledger_opens_an_epoch_on_12_08() -> None:
    group = audit_ledger.epoch_group
    # 12-08 became mixed when the stat-market audit's THIN lift moved into
    # the built day (audit_ledger.STAT_AUDIT_1208_MIXED_DATE); 12-09 opens
    assert audit_ledger.EPOCH_GROUPS[-3:-1] == ("12-08 mieszany", "od 12-09")
    assert audit_ledger.PRICE_GAP_K800_EPOCH_FROM_DATE == (
        epochs.PRICE_GAP_SHRINK_K_800_FROM_UTC.strftime("%Y-%m-%d")
        if epochs.PRICE_GAP_SHRINK_K_800_FROM_UTC else None)
    assert group({"date": "2026-12-07", "epoch": "stats_only"}) == "od 12-05"
    assert group({"date": "2026-12-08", "epoch": "stats_only"}) == "12-08 mieszany"
    assert group({"date": "2026-12-09", "epoch": "stats_only"}) == "od 12-09"
