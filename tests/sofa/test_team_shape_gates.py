"""A team statistic row skips the line / mode shape gates measured for its
(sport, market) (epochs.TEAM_SHAPE_GATES_FROM_UTC, stat-market audit
2026-12-08, docs/sofa/evidence/shape_gates_team_2026-12-08.md).

LINE_BEYOND_SAMPLE / MODE_LOSES were written by hand after one leg and never
measured on team markets; 12-08 they cut Manchester City saves UNDER 6.5
@1.10 at confidence 0.855 because the sample's maximum was 4. With the switch
a row in the measured scope skips only the gates lifted for it: every other
gate still refuses, the leg carries the lifted gates under TEAM_SHAPE_MARKER
and never joins a builder. A row outside the scope, a day before the switch
and a clock before it are unchanged.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from bet.sofa import epochs
from bet.sofa.confidence import shape_gate_refusal, shape_gates_failing
from tests.sofa.confidence_day import (
    DAY,
    ODDS_B,
    P_B,
    UNDER_B,
    _fixture,
    _offer,
    _samples,
    _sheet_row,
)

ON = datetime(2025, 12, 1, tzinfo=UTC)  # before DAY: the switch is on for it
EID = 77
ALWAYS_OVER = [3.0] * 20          # goals_total OVER 1.5: LINE_BEYOND_SAMPLE
# mode 1 loses OVER 1.5, yet 15/20 over: no other gate (own hit rate near p)
MODE_LOSES_ONLY = [1.0] * 5 + [2.0] * 4 + [3.0] * 4 + [4.0] * 4 + [5.0] * 3


def _day(tmp_path: Path, values: list[float]) -> Path:
    run = tmp_path / DAY
    run.mkdir()
    s = _samples(EID)
    obs = s["metrics"]["goals_total"]["side_a"] + s["metrics"]["goals_total"]["side_b"]
    for o, v in zip(obs, values, strict=True):
        o["value"] = v
    (run / "02_fixtures.json").write_text(json.dumps([_fixture(EID)]))
    (run / "03_samples.json").write_text(json.dumps([s]))
    (run / "04_offer.json").write_text(json.dumps([_offer(EID, ODDS_B, UNDER_B)]))
    (run / "05_sheet.json").write_text(json.dumps([_sheet_row(EID, P_B, ODDS_B, 0.80)]))
    (run / "vetoes.json").write_text("[]")
    return tmp_path


def _confidence(runs: Path, monkeypatch: pytest.MonkeyPatch, switch: datetime | None,
                scope: dict[str, frozenset[tuple[str, str]]]) -> dict[str, Any]:
    import scripts.sofa.run_confidence as rc

    monkeypatch.setattr(epochs, "TEAM_SHAPE_GATES_FROM_UTC",
                        {g: switch for g in scope} if switch else {})
    monkeypatch.setattr(epochs, "TEAM_SHAPE_GATES_LIFTED", scope)
    monkeypatch.setattr(sys, "argv", ["run_confidence.py", "--date", DAY,
                                      "--runs-dir", str(runs)])
    assert rc.main() == 0
    return dict(json.loads((runs / DAY / "08_confidence.json").read_text()))


def _reasons(runs: Path) -> list[str | None]:
    doc = json.loads((runs / DAY / "08_refusals.json").read_text())
    cols = doc["columns"]
    m, r = cols.index("market"), cols.index("reason")
    return [row[r] for row in doc["rows"] if row[m] == "goals_total"]


GOALS = ("football", "goals_total")
LIFT_LINE = {"LINE_BEYOND_SAMPLE": frozenset({GOALS})}
LIFT_BOTH = {"LINE_BEYOND_SAMPLE": frozenset({GOALS}),
             "MODE_LOSES": frozenset({GOALS})}


# --- the rule ----------------------------------------------------------------


def test_no_gate_is_lifted_before_its_own_clock() -> None:
    assert not epochs.team_shape_gates_lifted(
        "2026-12-07", "football", "corners_for", datetime(2026, 12, 7, 12, tzinfo=UTC))


def test_the_lift_reads_the_day_the_clock_and_the_scope(
        monkeypatch: pytest.MonkeyPatch) -> None:
    start = datetime(2026, 12, 8, 16, 0, tzinfo=UTC)
    monkeypatch.setattr(epochs, "TEAM_SHAPE_GATES_FROM_UTC",
                        {"LINE_BEYOND_SAMPLE": start})
    monkeypatch.setattr(epochs, "TEAM_SHAPE_GATES_LIFTED", LIFT_LINE)
    after = datetime(2026, 12, 8, 16, 1, tzinfo=UTC)
    assert epochs.team_shape_gates_lifted(
        "2026-12-08", "football", "goals_total", after) == {"LINE_BEYOND_SAMPLE"}
    # before the clock, a day before the switch, another market, another sport
    before = datetime(2026, 12, 8, 15, 59, tzinfo=UTC)
    lifted = epochs.team_shape_gates_lifted
    assert not lifted("2026-12-08", "football", "goals_total", before)
    assert not lifted("2026-12-07", "football", "goals_total", after)
    assert not lifted("2026-12-08", "football", "corners_total", after)
    assert not lifted("2026-12-08", "tennis", "goals_total", after)


def test_failing_lists_every_gate_and_its_head_is_the_refusal() -> None:
    for line, direction, values in [
        (0.5, "OVER", [1.0, 2.0]), (0.5, "OVER", [0.0, 0.0, 1.0]),
        (6.5, "UNDER", [3.0, 1.0, 4.0, 1.0, 3.0, 2.0, 4.0, 2.0, 0.0]),
        (1.5, "OVER", ALWAYS_OVER), (1.5, "OVER", MODE_LOSES_ONLY),
    ]:
        failing = shape_gates_failing(line, direction, values)
        head = failing[0] if failing else None
        assert head == shape_gate_refusal(line, direction, values)
    # the Man City case: beyond the sample AND thin (9 < 10)
    city = [3.0, 1.0, 4.0, 1.0, 3.0, 2.0, 4.0, 2.0, 0.0]
    assert shape_gates_failing(6.5, "UNDER", city) == [
        "LINE_BEYOND_SAMPLE", "THIN_SAMPLE_FOR_BUILDER"]


# --- end to end through CONFIDENCE --------------------------------------------


def test_without_the_switch_the_gate_refuses(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runs = _day(tmp_path, ALWAYS_OVER)
    doc = _confidence(runs, monkeypatch, None, LIFT_LINE)
    assert not [x for x in doc["legs"] if x["market"] == "goals_total"]
    assert "LINE_BEYOND_SAMPLE" in _reasons(runs)


def test_in_scope_the_leg_prints_marked_and_stays_out_of_builders(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runs = _day(tmp_path, ALWAYS_OVER)
    doc = _confidence(runs, monkeypatch, ON, LIFT_LINE)
    legs = [x for x in doc["legs"] if x["market"] == "goals_total"]
    assert len(legs) == 1, _reasons(runs)
    assert legs[0][epochs.TEAM_SHAPE_MARKER] == ["LINE_BEYOND_SAMPLE"]
    assert not [leg for b in doc["builders"] for leg in b["legs"]
                if leg.get(epochs.TEAM_SHAPE_MARKER)]


def test_only_the_lifted_gate_is_skipped(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # MODE_LOSES fails, only LINE_BEYOND is lifted: still refused MODE_LOSES
    runs = _day(tmp_path, MODE_LOSES_ONLY)
    doc = _confidence(runs, monkeypatch, ON, LIFT_LINE)
    assert not [x for x in doc["legs"] if x["market"] == "goals_total"]
    assert "MODE_LOSES" in _reasons(runs)


def test_mode_loses_lifted_in_scope(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runs = _day(tmp_path, MODE_LOSES_ONLY)
    doc = _confidence(runs, monkeypatch, ON, LIFT_BOTH)
    legs = [x for x in doc["legs"] if x["market"] == "goals_total"]
    assert len(legs) == 1, _reasons(runs)
    assert legs[0][epochs.TEAM_SHAPE_MARKER] == ["MODE_LOSES"]


def test_outside_the_scope_nothing_changes(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runs = _day(tmp_path, ALWAYS_OVER)
    other = {"LINE_BEYOND_SAMPLE": frozenset({("football", "corners_total")})}
    doc = _confidence(runs, monkeypatch, ON, other)
    assert not [x for x in doc["legs"] if x["market"] == "goals_total"]
    assert "LINE_BEYOND_SAMPLE" in _reasons(runs)


def test_each_gate_reads_its_own_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    early = datetime(2026, 12, 8, 16, 0, tzinfo=UTC)
    late = datetime(2026, 12, 8, 18, 0, tzinfo=UTC)
    monkeypatch.setattr(epochs, "TEAM_SHAPE_GATES_FROM_UTC",
                        {"THIN_SAMPLE_FOR_BUILDER": early, "LINE_BEYOND_SAMPLE": late})
    monkeypatch.setattr(epochs, "TEAM_SHAPE_GATES_LIFTED", {
        "THIN_SAMPLE_FOR_BUILDER": frozenset({GOALS}), "LINE_BEYOND_SAMPLE": frozenset({GOALS})})
    at = datetime(2026, 12, 8, 17, 0, tzinfo=UTC)
    assert epochs.team_shape_gates_lifted("2026-12-08", *GOALS, at) == {
        "THIN_SAMPLE_FOR_BUILDER"}


def _thin_day(tmp_path: Path, n: int) -> Path:
    """goals_total OVER 1.5 on a side sample of n values (the other side
    empty), every other gate passing."""
    runs = _day(tmp_path, [2.0, 3.0, 2.0, 3.0, 4.0, 2.0, 1.0, 3.0, 2.0, 0.0] * 2)
    path = runs / DAY / "03_samples.json"
    s = json.loads(path.read_text())
    m = s[0]["metrics"]["goals_total"]
    m["side_a"] = m["side_a"][:n]
    m["side_b"] = []
    path.write_text(json.dumps(s))
    return runs


THIN = {"THIN_SAMPLE_FOR_BUILDER": frozenset({GOALS})}


@pytest.mark.parametrize("n, prints", [(9, True), (8, True), (7, False)])
def test_thin_is_lifted_down_to_its_floor(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, n: int, prints: bool) -> None:
    runs = _thin_day(tmp_path, n)
    doc = _confidence(runs, monkeypatch, ON, THIN)
    legs = [x for x in doc["legs"] if x["market"] == "goals_total"]
    reasons = _reasons(runs)
    if prints:
        assert "THIN_SAMPLE_FOR_BUILDER" not in reasons, reasons
        for leg in legs:
            assert leg[epochs.TEAM_SHAPE_MARKER] == ["THIN_SAMPLE_FOR_BUILDER"]
    else:
        assert "THIN_SAMPLE_FOR_BUILDER" in reasons
