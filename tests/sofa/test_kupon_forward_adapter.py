"""Forward adapter of the frozen /kupon harness
(docs/sofa/evidence/kupon_od_nowa_2026-10-31/forward.py): window, first-N cut in
kickoff order, and that the excess is the frozen bt_lib.leg_cell's. Synthetic
legs.pkl only - offline, fast; the frozen files are imported, never edited."""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

HARNESS = (Path(__file__).resolve().parents[2]
           / "docs" / "sofa" / "evidence" / "kupon_od_nowa_2026-10-31")


def _forward() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kupon_forward",
                                                  HARNESS / "forward.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["kupon_forward"] = mod
    spec.loader.exec_module(mod)
    return mod


fw = _forward()


def _legs(rows: list[dict[str, Any]]) -> pd.DataFrame:
    base = {"dec_src": "legs", "status": "won", "odds": 1.5, "first_odds": 1.5,
            "close_odds": None, "conf": 0.7, "forecast_p": None,
            "forecast_source": None,
            "sample_hit_rate": None, "sample_size": None, "market": "m",
            "subject": "s", "direction": "UNDER", "family": None, "sport": "football"}
    return pd.DataFrame([{**base, **r} for r in rows])


def _write(tmp: Path, rows: list[dict[str, Any]]) -> None:
    _legs(rows).to_pickle(tmp / "legs.pkl")


def test_frozen_rules_sha_is_the_registered_one() -> None:
    got = hashlib.sha256((HARNESS / "frozen_rules.json").read_bytes()).hexdigest()
    assert got == fw.FROZEN_SHA256 == fw.verify_frozen()


def test_window_days_and_out_outside_repo(tmp_path: Path) -> None:
    assert fw.day_range("2026-11-30", "2026-12-02") == [
        "2026-11-30", "2026-12-01", "2026-12-02"]
    with pytest.raises(ValueError):
        fw.day_range("2026-12-02", "2026-12-01")
    with pytest.raises(ValueError):
        fw.check_out(str(HARNESS))
    assert fw.check_out(str(tmp_path / "o")) == str((tmp_path / "o").resolve())


def test_build_legs_patches_frozen_loader_only_for_the_call(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}
    old = (fw.load_legs.DAYS, fw.load_legs.DB, fw.load_legs.HERE)

    def fake_main() -> None:
        seen.update(days=fw.load_legs.DAYS, db=fw.load_legs.DB, here=fw.load_legs.HERE)

    monkeypatch.setattr(fw.load_legs, "main", fake_main)
    db = tmp_path / "x.db"
    db.write_bytes(b"")
    fw.build_legs(["2026-11-02"], str(db), str(tmp_path))
    assert seen == {"days": ["2026-11-02"], "db": str(db), "here": str(tmp_path)}
    assert (fw.load_legs.DAYS, fw.load_legs.DB, fw.load_legs.HERE) == old
    assert fw.legs_current(["2026-11-02"], str(db), str(tmp_path)) is False  # no pkl


def test_first_n_in_kickoff_order_and_frozen_excess(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rows = []
    # league_rate legs listed out of kickoff order; kickoff 100..900; one refund
    for i, ko in enumerate([900, 100, 500, 300, 700, 200, 800, 400, 600]):
        rows.append({"day": "2026-11-02", "key": f"k{i}", "eid": i,
                     "kickoff": float(ko),
                     "forecast_source": "league_rate",
                     "status": "refund" if ko == 200 else ("won" if i % 2 else "lost")})
    for i in range(6):  # other legs of the window (the band reference)
        rows.append({"day": "2026-11-03", "key": f"o{i}", "eid": 100 + i,
                     "kickoff": float(150 + 100 * i),
                     "status": "won" if i % 3 else "lost"})
    rows.append({"day": "2026-10-30", "key": "old", "eid": 999, "kickoff": 50.0,
                 "forecast_source": "league_rate"})  # outside the forward window
    _write(tmp_path, rows)
    days = ["2026-11-02", "2026-11-03"]
    d = fw.load_forward(days, str(tmp_path))
    assert set(d.day) == set(days)  # window applied by the frozen loader
    assert "fwd" not in fw.bt_lib.SPLITS and fw.bt_lib.HERE == str(HARNESS)

    calls: list[tuple[Any, ...]] = []
    frozen = fw.bt_lib.leg_cell

    def spy(df: pd.DataFrame, mask: pd.Series, *a: Any, **k: Any) -> dict[str, Any]:
        calls.append((df, mask, a, k))
        return frozen(df, mask, *a, **k)

    monkeypatch.setattr(fw.bt_lib, "leg_cell", spy)
    res = fw.evaluate(d, "L1", 4)
    # first 4 graded legs by kickoff: 100, 300, 400, 500 (200 is a refund)
    win, cell_mask, a, k = calls[0]
    assert sorted(win[cell_mask].kickoff) == [100.0, 300.0, 400.0, 500.0]
    assert win.kickoff.max() == 500.0  # reference pool closes at the 4th kickoff
    assert a == () and k == {}  # default ref (whole window), coupon price
    assert res["judged"]["n"] == 4
    assert res["judged"]["excess_pp"] == frozen(win, cell_mask)["excess_pp"]
    assert res["all_forward"]["n"] == 8 and len(calls) == 2
    assert fw.evaluate(d, "L1", 9)["verdict"] == "NOT_YET"


def test_verdict_directions() -> None:
    assert fw.verdict("L1", {"n": 600, "excess_lo": 0.1, "excess_hi": 5}) == "PASSED"
    assert fw.verdict("L1", {"n": 600, "excess_lo": -0.1, "excess_hi": 5}) == "FAILED"
    assert fw.verdict("P1", {"n": 1000, "excess_lo": -5, "excess_hi": -0.1}) == "PASSED"
    assert fw.verdict("P1", {"n": 1000, "excess_lo": -5, "excess_hi": 0.1}) == "FAILED"
