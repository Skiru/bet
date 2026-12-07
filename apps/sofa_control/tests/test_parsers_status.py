from __future__ import annotations

from sofa_control.parsers import parse_day_status, parse_summary, summaries

from .conftest import fixture_text


def test_day_status_1206_real_output() -> None:
    s = parse_day_status(fixture_text("day_status_1206.txt"))
    assert s.date == "2026-12-06"
    assert s.at_utc == "2026-12-07T09:15:14Z"
    assert s.verdict == "WARN"
    assert len(s.checks) == 21
    assert {c.status for c in s.checks} == {"OK", "WARN", "NOT_CHECKED"}
    assert [c.name for c in s.checks if c.status == "WARN"] == ["clv", "fixtures"]
    bridge = s.check("bridge")
    assert bridge is not None and bridge.status == "NOT_CHECKED"
    assert s.other_lines == []


def test_day_status_broken_and_garbage() -> None:
    s = parse_day_status("FAILED: boom\nBROKEN      coupon                 STALE_COUPON x\n\nverdict: BROKEN\n")
    assert s.verdict == "BROKEN"
    assert s.checks[0].name == "coupon"
    assert s.other_lines == ["FAILED: boom"]


def test_summary_line() -> None:
    line = fixture_text("pipeline_board_1206.log").splitlines()[1]
    s = parse_summary(line)
    assert s is not None and s["stage"] == "BOARD" and s["metrics"]["total_fixtures"] == 888
    assert parse_summary("SOFA_SUMMARY: {broken") is None
    assert parse_summary("BOARD: OK (exit 0)") is None
    assert [x["stage"] for x in summaries(fixture_text("pipeline_board_1206.log"))] == ["BOARD", "PIPELINE"]
