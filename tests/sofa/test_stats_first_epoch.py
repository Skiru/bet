"""The statistics-first run of 2026-12-04 opens ledger groups: 12-04 is mixed
(switches moved into the built day at an exact time), 12-05 starts a new epoch."""

from __future__ import annotations

from scripts.sofa import audit_ledger


def test_12_04_is_mixed_and_12_05_opens_an_epoch() -> None:
    group = audit_ledger.epoch_group
    assert audit_ledger.EPOCH_GROUPS[-6:-3] == (
        "od 12-02", "12-04 mieszany", "od 12-05")
    assert group({"date": "2026-12-03", "epoch": "stats_only"}) == "od 12-02"
    assert group({"date": "2026-12-04", "epoch": "stats_only"}) == "12-04 mieszany"
    assert group({"date": "2026-12-05", "epoch": "stats_only"}) == "od 12-05"
    assert group({"date": "2026-12-07", "epoch": "stats_only"}) == "od 12-05"
