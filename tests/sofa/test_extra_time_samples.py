"""epochs.EXTRA_TIME_SAMPLES_FROM_UTC: SAMPLES reads a football match of status
110 / 120 as SETTLE does since 2026-12-04 - a shootout-only match on its
whole-match statistics, a match that played extra time on its 90 minutes. Off,
the non-goal counts stay EVENT_NOT_FINISHED; a rebuild re-samples the open
fixtures whose entry lacks the marker."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from bet.sofa import epochs
from bet.sofa import rebuild_plan as rp
from bet.sofa import samples as samples_mod
from bet.sofa.contracts import FixtureSamples, GapReason
from bet.sofa.metrics import extract_flat_statistics, extract_metric
from tests.sofa.test_settle_extra_time import AET, ALL_ONLY, _case

SWITCH = datetime(2026, 12, 8, 0, 0, tzinfo=UTC)
DATE = "2026-12-08"
NOW = SWITCH + timedelta(hours=1)

SHOOTOUT: dict[str, Any] = {
    "status": {"code": 120},
    "homeScore": {"current": 6, "normaltime": 2, "penalties": 4},
    "awayScore": {"current": 5, "normaltime": 2, "penalties": 3},
}
SHOOTOUT_STATS = {"ALL": {"cornerKicks": (7.0, 3.0),
                          "goalkeeperSaves": (4.0, 6.0)}}


def _val(metric: str, event: dict[str, Any], flat: Any, home: bool = True,
         on: bool = False) -> float | GapReason:
    return extract_metric(metric, "football", flat, None, event, home,
                          extra_time_regulation=on)


def test_off_a_shootout_match_stays_refused() -> None:
    for metric in ("corners_for", "saves_for"):
        assert _val(metric, SHOOTOUT, SHOOTOUT_STATS) == GapReason.EVENT_NOT_FINISHED


def test_on_a_shootout_match_reads_its_whole_match_statistics() -> None:
    assert _val("corners_for", SHOOTOUT, SHOOTOUT_STATS, True, True) == 7.0
    assert _val("corners_for", SHOOTOUT, SHOOTOUT_STATS, False, True) == 3.0
    assert _val("saves_for", SHOOTOUT, SHOOTOUT_STATS, True, True) == 4.0
    assert _val("corners_total", SHOOTOUT, SHOOTOUT_STATS, True, True) == 10.0


def test_on_an_extra_time_match_reads_its_90_minutes() -> None:
    event, flat, incidents = _case(AET)
    off = extract_metric("corners_total", "football", flat, incidents, event, True)
    assert off == GapReason.EVENT_NOT_FINISHED
    on = extract_metric("corners_total", "football", flat, incidents, event, True,
                        extra_time_regulation=True)
    assert on == 18.0  # ALL 21, three corners of extra time out
    assert extract_metric("corners_for", "football", flat, incidents, event, True,
                          extra_time_regulation=True) == 10.0


def test_on_an_extra_time_payload_with_all_only_stays_refused() -> None:
    event, flat, incidents = _case(ALL_ONLY)
    assert extract_metric("corners_total", "football", flat, incidents, event,
                          True, extra_time_regulation=True
                          ) == GapReason.EVENT_NOT_FINISHED


def test_goals_are_unchanged() -> None:
    event, flat, incidents = _case(AET)
    off = extract_metric("goals_total", "football", flat, incidents, event, True)
    on = extract_metric("goals_total", "football", flat, incidents, event, True,
                        extra_time_regulation=True)
    assert off == on and not isinstance(on, GapReason)


def test_the_regular_flag_leaves_settling_alone() -> None:
    assert extract_metric("corners_for", "football", SHOOTOUT_STATS, None,
                          SHOOTOUT, True, settling=True) == 7.0
    event = {"status": {"code": 100}}
    flat = extract_flat_statistics(None)
    assert extract_metric("corners_for", "football", flat, None, event, True,
                          extra_time_regulation=True) == extract_metric(
        "corners_for", "football", flat, None, event, True)


def test_the_switch_is_by_day_and_build_clock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(epochs, "EXTRA_TIME_SAMPLES_FROM_UTC", None)
    assert not epochs.extra_time_samples(DATE, NOW)
    monkeypatch.setattr(epochs, "EXTRA_TIME_SAMPLES_FROM_UTC", SWITCH)
    assert epochs.extra_time_samples(DATE, NOW)
    assert not epochs.extra_time_samples(DATE, SWITCH - timedelta(minutes=1))


def test_the_entry_carries_the_marker(monkeypatch: pytest.MonkeyPatch) -> None:
    fixture: Any = type("F", (), {
        "sport": "football", "sofascore_event_id": 1,
        "kickoff_utc": NOW + timedelta(hours=3)})()
    blank = FixtureSamples(sofascore_event_id=1, readiness="READY", metrics={},
                          gaps=[])
    monkeypatch.setattr(samples_mod, "_process_fixture_samples",
                        lambda *a, **k: blank)
    run = lambda: samples_mod.process_fixture_samples(  # noqa: E731
        fixture, None, None, None, None)  # type: ignore[arg-type]
    monkeypatch.setattr(epochs, "EXTRA_TIME_SAMPLES_FROM_UTC", None)
    assert run().extra_time_samples is None
    monkeypatch.setattr(epochs, "EXTRA_TIME_SAMPLES_FROM_UTC", SWITCH)
    assert run().extra_time_samples == epochs.EXTRA_TIME_SAMPLES_MARKER


def _write_day(runs: Path) -> None:
    run = runs / DATE
    run.mkdir(parents=True)
    z = lambda t: t.isoformat().replace("+00:00", "Z")  # noqa: E731
    later, earlier = z(NOW + timedelta(hours=3)), z(NOW - timedelta(hours=1))
    (run / "02_fixtures.json").write_text(json.dumps([
        {"sofascore_event_id": 1, "sport": "football", "kickoff_utc": later},
        {"sofascore_event_id": 2, "sport": "football", "kickoff_utc": earlier},
        {"sofascore_event_id": 3, "sport": "football", "kickoff_utc": later},
        {"sofascore_event_id": 4, "sport": "tennis", "kickoff_utc": later}]))
    (run / "03_samples.json").write_text(json.dumps([
        {"sofascore_event_id": 1},
        {"sofascore_event_id": 2},
        {"sofascore_event_id": 3,
         "extra_time_samples": epochs.EXTRA_TIME_SAMPLES_MARKER},
        {"sofascore_event_id": 4}]))


def test_rebuild_plan_samples_only_open_unmarked_football(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write_day(tmp_path)
    monkeypatch.setattr(epochs, "EXTRA_TIME_SAMPLES_FROM_UTC", None)
    assert rp.extra_time_unsampled(str(tmp_path), DATE, NOW) == ()
    monkeypatch.setattr(epochs, "EXTRA_TIME_SAMPLES_FROM_UTC", SWITCH)
    assert rp.extra_time_unsampled(str(tmp_path), DATE, NOW) == (1,)
    assert rp.extra_time_unsampled(
        str(tmp_path), DATE, SWITCH - timedelta(minutes=1)) == ()


def test_the_plan_samples_then_prices_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(epochs, "EXTRA_TIME_SAMPLES_FROM_UTC", SWITCH)
    state = rp.DayState(date=DATE, now=NOW, price_max_age=timedelta(minutes=45),
                        open_fixtures=0, extra_time_unsampled=(1,))
    plan = rp.build_plan(state, run_id="t")
    names = plan.names()
    samples = next(s for s in plan.steps if s.name == "SAMPLES")
    sheet = next(s for s in plan.steps if s.name == "SHEET")
    assert samples.argv[-2:] == ("--event-ids", "1")
    assert sheet.argv[-2:] == ("--event-ids", "1")
    assert names.index("SAMPLES") < names.index("SHEET")
    monkeypatch.setattr(epochs, "EXTRA_TIME_SAMPLES_FROM_UTC", None)
    off = rp.build_plan(state, run_id="t")
    assert "SAMPLES" not in off.names()
