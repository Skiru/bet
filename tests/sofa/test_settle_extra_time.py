"""SETTLE grades a football match that played extra time on its 90 minutes
(operator 2026-12-04), as Superbet settles its statistics markets.

Sofascore splits such a match's /statistics into 1ST, 2ND, ET1 and ET2, ALL
being all four (measured on the 77 cached played-extra-time payloads with
halves: corners 153/154 sides, fouls 154/154, ...). A count is 1ST + 2ND when
the payload names its extra periods and they add up to ALL for that key; card
points, red cards and penalties count the regulation-time cards only
(komunikat 06/2022: no card after regulation time). A payload with ALL only
has no 90-minute count; samples and ratings still refuse these matches. The
payloads are verbatim from the DB (docs/sofa/evidence/extra_time_2026-12-04.json,
data/stat_2026-12-04/extra_time/).
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from bet.sofa.contracts import GapReason
from bet.sofa.metrics import (
    calculate_cards_points,
    extract_flat_statistics,
    extract_metric,
    played_extra_time,
    regulation_statistic,
)
from scripts.sofa.run_settle import _settle_derived

REPO = Path(__file__).resolve().parents[2]
EVIDENCE = REPO / "docs/sofa/evidence/extra_time_2026-12-04.json"
AET = 17469294  # Leverkusen - Leipzig 2026-12-02: ALL / 1ST / 2ND / ET1 / ET2
ALL_ONLY = 17022470  # Austria Wien - Hartberg 2026-10-27, AP: ALL only
SOT_SPLIT_BROKEN = 17410253  # AP; home shotsOnGoal ALL 3 vs periods 4
REGULAR = 17400031  # Royal Francs Borains - Dender, code 100


@cache
def _doc() -> dict[str, Any]:
    return dict(json.loads(EVIDENCE.read_text(encoding="utf-8")))


Case = tuple[dict[str, Any], dict[str, Any], dict[str, Any] | None]


def _case(event_id: int) -> Case:
    for entry in _doc()["events"]:
        if entry["sofascore_event_id"] == event_id:
            flat = extract_flat_statistics(entry["statistics"])
            return entry["event"], flat, entry["incidents"]
    raise KeyError(event_id)


def _grade(metric: str, event_id: int, is_home: bool = True,
           settling: bool = True) -> float | GapReason:
    event, flat, incidents = _case(event_id)
    return extract_metric(metric, "football", flat, incidents, event, is_home,
                          settling=settling)


def test_the_evidence_is_what_the_tests_say() -> None:
    event, flat, _ = _case(AET)
    assert event["status"]["code"] == 110 and played_extra_time(event)
    assert set(flat) == {"ALL", "1ST", "2ND", "ET1", "ET2"}
    assert flat["ALL"]["cornerKicks"] == (11.0, 10.0)
    assert flat["1ST"]["cornerKicks"] == (3.0, 5.0)
    assert flat["2ND"]["cornerKicks"] == (7.0, 3.0)
    event, flat, _ = _case(ALL_ONLY)
    assert played_extra_time(event) and set(flat) == {"ALL"}
    event, _, _ = _case(REGULAR)
    assert event["status"]["code"] == 100


@pytest.mark.parametrize(("metric", "is_home", "value"), [
    ("corners_total", True, 18.0),  # ALL 21: three corners of extra time out
    ("corners_for", True, 10.0),
    ("corners_for", False, 8.0),
    ("corners_1h_total", True, 8.0),
    ("corners_2h_for", True, 7.0),
    ("corners_2h_for", False, 3.0),
    ("shots_total", True, 32.0),  # ALL 39
    ("shots_on_target_for", True, 3.0),
    ("saves_total", True, 1.0),  # ALL 2
    ("offsides_total", True, 2.0),  # ALL 6
    ("fouls_total", True, 19.0),
    ("throw_ins_total", True, 35.0),
    ("goal_kicks_total", True, 16.0),
    ("tackles_total", True, 32.0),
])
def test_counts_after_extra_time_are_the_first_and_second_half(
    metric: str, is_home: bool, value: float
) -> None:
    assert _grade(metric, AET, is_home) == value
    # samples, ratings and replays (no `settling`) still refuse the match
    assert _grade(metric, AET, is_home, settling=False) is GapReason.EVENT_NOT_FINISHED


def test_cards_after_regulation_time_do_not_count() -> None:
    # Cards 26' 56' 61' 90'+1 (home) and 76' (away) count; the yellow at 117'
    # and the two reds at 120'+1 do not.
    _, flat, incidents = _case(AET)
    assert calculate_cards_points(incidents, flat["ALL"]) == (7.0, 3.0)
    assert _grade("cards_points_total", AET) == 5.0
    assert _grade("cards_points_for", AET, True) == 4.0
    assert _grade("cards_points_for", AET, False) == 1.0
    assert _grade("cards_points_2h_total", AET) == 4.0
    assert _grade("red_cards_for", AET, True) == 0.0
    assert _grade("red_cards_for", AET, False) == 0.0
    assert _grade("cards_points_total", AET, settling=False) is (
        GapReason.EVENT_NOT_FINISHED)


def test_goals_stay_on_normaltime_and_xg_stays_out() -> None:
    assert _grade("goals_total", AET) == 6.0  # 3-3 at 90, 4-5 after extra time
    assert _grade("xg_total", AET) is GapReason.EVENT_NOT_FINISHED


def test_a_payload_without_halves_has_no_90_minute_count() -> None:
    assert _grade("corners_total", ALL_ONLY) is GapReason.EVENT_NOT_FINISHED
    assert _grade("corners_1h_total", ALL_ONLY) is GapReason.EVENT_NOT_FINISHED
    # card points read the incidents: 90'+3 counts, 92' 96' 111' do not
    assert _grade("cards_points_total", ALL_ONLY) == 4.0


def test_a_missing_period_stays_ungraded() -> None:
    event, flat, incidents = _case(AET)
    no_second = {p: v for p, v in flat.items() if p != "2ND"}
    assert extract_metric("corners_total", "football", no_second, incidents, event,
                          True, settling=True) is GapReason.EVENT_NOT_FINISHED
    # Without an extra period nothing proves 2ND holds no extra time.
    no_extra = {p: v for p, v in flat.items() if p not in ("ET1", "ET2")}
    assert regulation_statistic(no_extra, "cornerKicks") is (
        GapReason.EVENT_NOT_FINISHED)
    assert extract_metric("corners_for", "football", no_extra, incidents, event,
                          True, settling=True) is GapReason.EVENT_NOT_FINISHED


def test_periods_that_do_not_add_up_refuse_that_key_only() -> None:
    assert _grade("shots_on_target_for", SOT_SPLIT_BROKEN, True) is (
        GapReason.INTERNAL_INCONSISTENT)
    assert _grade("shots_on_target_1h_for", SOT_SPLIT_BROKEN, True) is (
        GapReason.INTERNAL_INCONSISTENT)
    assert _grade("corners_total", SOT_SPLIT_BROKEN) == 11.0


@pytest.mark.parametrize("metric", [
    "corners_total", "corners_for", "corners_1h_total", "shots_on_target_for",
    "saves_total", "fouls_total", "throw_ins_total", "cards_points_total",
    "cards_points_for", "goals_total",
])
@pytest.mark.parametrize("is_home", [True, False])
def test_a_regular_match_is_unchanged(metric: str, is_home: bool) -> None:
    assert _grade(metric, REGULAR, is_home) == _grade(
        metric, REGULAR, is_home, settling=False)
    event, flat, _ = _case(REGULAR)
    assert flat["ALL"]["cornerKicks"] == (5.0, 9.0)
    assert _grade("corners_total", REGULAR) == 14.0


def test_derived_rows_read_the_90_minutes() -> None:
    event, flat, incidents = _case(AET)
    fixture = {"home_name": event["homeTeam"]["name"],
               "away_name": event["awayTeam"]["name"]}
    both = {"market": "both_over_corners", "line": 8.5, "direction": "OVER",
            "subject": ""}
    # 10 and 8 at 90 minutes: a loss (11 and 10 with extra time would win)
    assert _settle_derived(both, "football", flat, incidents, event, fixture) == (
        8.0, "LOSS")


def _sheet_row(
    market: str, subject: str, line: float, direction: str
) -> dict[str, Any]:
    return {
        "sofascore_event_id": AET, "sport": "football", "market": market,
        "subject": subject, "line": line, "direction": direction,
        "sample_size": 10, "sample_mean": 9.0, "sample_sd": 3.0,
        "p_central": 0.6, "p_bar": 0.6, "market_p": 0.55, "offered_odds": 1.8,
        "verdict": "VALUE", "ladder_sigma": None,
    }


def test_regrade_extra_time_inserts_the_rows_settle_left(tmp_path: Path) -> None:
    """regrade_settled.py --extra-time: a sheet row SETTLE skipped as
    EVENT_NOT_FINISHED is graded on the 90 minutes and inserted (DB and
    07_settled.json); a graded row stays; a card row without cached lineups
    is left; nothing is written without --apply."""
    import sqlite3
    from datetime import UTC, datetime

    from bet.sofa.db import migrate
    from scripts.sofa.regrade_settled import _apply_extra_time, extra_time_plan

    entry = next(e for e in _doc()["events"] if e["sofascore_event_id"] == AET)
    db = str(tmp_path / "s.db")
    migrate(db)
    conn = sqlite3.connect(db)
    conn.execute(
        "INSERT INTO sofa_event_detail (sofascore_event_id, fetched_at,"
        " status_type, detail_json) VALUES (?, 'x', 'finished', ?)",
        (AET, json.dumps({"event": entry["event"]})))
    conn.execute(
        "INSERT INTO sofa_event_stats (sofascore_event_id, fetched_at,"
        " statistics_json, incidents_json, status_type) VALUES"
        " (?, 'x', ?, ?, 'finished')",
        (AET, json.dumps(entry["statistics"]), json.dumps(entry["incidents"])))
    conn.execute(
        "INSERT INTO sofa_settled_row (run_date, sofascore_event_id, sport, market,"
        " subject, line, direction, sample_size, sample_mean, sample_sd, p_central,"
        " p_bar, actual_value, outcome, settled_at) VALUES ('2026-12-02', ?,"
        " 'football', 'goals_total', '', 5.5, 'OVER', 10, 3, 1, 0.5, 0.5, 6, 'WIN',"
        " 'x')", (AET,))
    conn.commit()
    day = tmp_path / "runs" / "2026-12-02"
    day.mkdir(parents=True)
    (day / "02_fixtures.json").write_text(json.dumps([{
        "sofascore_event_id": AET, "sport": "football",
        "home_name": "Bayer 04 Leverkusen", "away_name": "RB Leipzig"}]))
    (day / "05_sheet.json").write_text(json.dumps([
        _sheet_row("corners_total", "", 19.5, "UNDER"),
        _sheet_row("goals_total", "", 5.5, "OVER"),
        _sheet_row("cards_points_total", "", 5.5, "UNDER"),
    ]))
    (day / "07_settle_skips.json").write_text(json.dumps({
        "date": "2026-12-02", "skipped_events": [{
            "sofascore_event_id": AET, "skipped": {
                "corners_total:EVENT_NOT_FINISHED": 1,
                "cards_points_total:EVENT_NOT_FINISHED": 1}}]}))
    actions, tally = extra_time_plan(conn, tmp_path / "runs", ["2026-12-02"])
    assert tally == {"already_graded": 1, "graded": 1, "left:NO_LINEUPS": 1}
    (a,) = actions
    # 18 corners at 90 minutes (21 with extra time): UNDER 19.5 wins
    assert (a["market"], a["actual"], a["outcome"]) == ("corners_total", 18.0, "WIN")
    assert not (day / "07_settled.json").exists()
    out = _apply_extra_time(conn, tmp_path / "runs", actions,
                            datetime(2026, 12, 4, tzinfo=UTC))
    assert out["rows_inserted"] == 1
    graded = conn.execute(
        "SELECT actual_value, outcome, offered_odds FROM sofa_settled_row"
        " WHERE market = 'corners_total'").fetchall()
    assert graded == [(18.0, "WIN", 1.8)]
    settled = json.loads((day / "07_settled.json").read_text())
    assert [(r["market"], r["outcome"]) for r in settled] == [("corners_total", "WIN")]
    # a second pass finds it graded
    _, again = extra_time_plan(conn, tmp_path / "runs", ["2026-12-02"])
    assert again["already_graded"] == 2 and "graded" not in again
