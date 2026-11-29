"""day_status `start` (operator 2026-11-29: a 12:31Z start lost the
afternoon's football): WARN when more than LATE_START_SHARE of the day's
football fixtures had started at the first print, or by now while nothing
is printed; WARN on a day still unbuilt at 08:00Z."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from scripts.sofa.day_status import LATE_START_SHARE, NOT_CHECKED, OK, WARN, start_check


def day(tmp_path: Path, kickoffs: list[str], prints: list[str]) -> Path:
    run = tmp_path / "2026-11-30"
    (run / "printed").mkdir(parents=True)
    fx = [{"sofascore_event_id": i, "sport": "football", "kickoff_utc": k}
          for i, k in enumerate(kickoffs)]
    fx.append({"sofascore_event_id": 99, "sport": "tennis",
               "kickoff_utc": "2026-11-30T01:00:00Z"})
    (run / "02_fixtures.json").write_text(json.dumps(fx))
    for ts in prints:
        (run / "printed" / f"{ts}.json").write_text("{}")
    return run


KO = ["2026-11-30T05:00:00Z", "2026-11-30T12:00:00Z", "2026-11-30T15:00:00Z",
      "2026-11-30T17:30:00Z", "2026-11-30T20:00:00Z"]
NOW = datetime(2026, 11, 30, 18, 0, tzinfo=UTC)


def test_early_print_is_ok(tmp_path: Path) -> None:
    run = day(tmp_path, KO, ["20261130T071500.123Z", "20261130T150000Z"])
    c = start_check(run, NOW)
    assert c.status == OK and "1 of 5" in c.detail      # 20% is not above


def test_late_first_print_warns(tmp_path: Path) -> None:
    c = start_check(day(tmp_path, KO, ["20261130T123100.5Z"]), NOW)
    assert c.status == WARN and "2 of 5" in c.detail and "too late" in c.detail
    assert LATE_START_SHARE == 0.20


def test_nothing_printed_counts_by_now(tmp_path: Path) -> None:
    run = day(tmp_path, KO, [])
    assert start_check(run, datetime(2026, 11, 30, 6, 0, tzinfo=UTC)).status == OK
    assert start_check(run, datetime(2026, 11, 30, 16, 0, tzinfo=UTC)).status == WARN


def test_unbuilt_day(tmp_path: Path) -> None:
    run = tmp_path / "2026-11-30"
    run.mkdir()
    def at(*a: int) -> str:
        return start_check(run, datetime(*a, tzinfo=UTC)).status
    assert at(2026, 11, 30, 7, 59) == NOT_CHECKED
    assert at(2026, 11, 30, 8, 0) == WARN
    # another day's directory is never "today"
    assert at(2026, 12, 2, 9, 0) == NOT_CHECKED
