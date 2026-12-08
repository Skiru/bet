"""A rebuild re-asks the offer right before CONFIDENCE when its own steps aged it.

2026-12-08 15:33Z: the plan saw an offer 12 minutes old and kept it; the
rebuild's SAMPLES + SHEET over 89 fixtures (epochs.EXTRA_TIME_SAMPLES) ran
35 minutes, CONFIDENCE at 16:11Z refused 29,531 rows STALE_PRICE and only 7
fixtures kept legs. rebuild_plan.offer_before_confidence inserts OFFER before
FIXTURE_CHECK / CONFIDENCE when the open prices are past the plan's trigger
at that moment.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from bet.sofa import rebuild_plan as rp
from scripts.sofa import rebuild_day
from tests.sofa.test_rebuild_plan import DATE, LIMIT, NOW, write_day


def _rest(*names: str) -> list[rp.Step]:
    return [rp.Step(n, ("PYTHON", n), "test") for n in names]


REST = _rest("FIXTURE_CHECK", "CONFIDENCE", "SPORT_CONFIDENCE", "COUPON_ASSEMBLY")


def test_prices_aged_by_the_rebuild_are_re_asked(tmp_path: Path) -> None:
    # fresh when the plan was made (12 min), 50 min old when CONFIDENCE comes
    write_day(tmp_path, kickoff=NOW + timedelta(hours=3),
              fetched=NOW - timedelta(minutes=12))
    plan = rp.build_plan(rp.observe(str(tmp_path), DATE, NOW, LIMIT), run_id="t")
    assert "OFFER" not in [s.name for s in plan.steps]
    later = NOW + timedelta(minutes=38)
    added = rp.offer_before_confidence(str(tmp_path), DATE, later, LIMIT, REST)
    assert [s.name for s in added] == ["OFFER"]
    assert "--min-minutes-to-kickoff" in added[0].argv
    assert "after the rebuild's own steps" in added[0].reason


def test_fresh_prices_are_kept(tmp_path: Path) -> None:
    write_day(tmp_path, kickoff=NOW + timedelta(hours=3),
              fetched=NOW - timedelta(minutes=12))
    later = NOW + timedelta(minutes=10)  # 22 min old <= 30
    assert rp.offer_before_confidence(str(tmp_path), DATE, later, LIMIT, REST) == []


def test_nothing_without_confidence_ahead_or_with_an_offer_still_to_run(
        tmp_path: Path) -> None:
    write_day(tmp_path, kickoff=NOW + timedelta(hours=3),
              fetched=NOW - timedelta(minutes=60))
    assert rp.offer_before_confidence(
        str(tmp_path), DATE, NOW, LIMIT, _rest("PDF")) == []
    assert rp.offer_before_confidence(
        str(tmp_path), DATE, NOW, LIMIT, _rest("OFFER", *[s.name for s in REST])) == []


def test_no_open_fixture_no_offer(tmp_path: Path) -> None:
    write_day(tmp_path, kickoff=NOW + timedelta(minutes=10),
              fetched=NOW - timedelta(minutes=60))
    assert rp.offer_before_confidence(str(tmp_path), DATE, NOW, LIMIT, REST) == []


def test_rebuild_day_inserts_offer_before_fixture_check_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / DATE).mkdir()
    ran: list[str] = []
    calls: list[list[str]] = []
    plan = rp.Plan(DATE, "stats_only", False, steps=[
        *_rest("SAMPLES", "SHEET", "FIXTURE_CHECK", "CONFIDENCE", "PDF")])

    def again(runs_dir: str, date: str, now: datetime, limit: timedelta,
              remaining: list[rp.Step]) -> list[rp.Step]:
        calls.append([s.name for s in remaining])
        return _rest("OFFER")

    monkeypatch.setenv("SOFA_RUNS_DIR", str(tmp_path))
    monkeypatch.setenv("SOFA_DB_PATH", str(tmp_path / "sofa.db"))
    monkeypatch.delenv("SOFA_NOW", raising=False)
    monkeypatch.setattr(sys, "argv", ["rebuild_day.py", "--date", DATE])
    monkeypatch.setattr(rp, "observe", lambda *a, **k: rp.DayState(DATE, NOW, LIMIT))
    monkeypatch.setattr(rp, "build_plan", lambda *a, **k: plan)
    monkeypatch.setattr(rp, "after_fixture_check", lambda *a, **k: [])
    monkeypatch.setattr(rp, "offer_before_confidence", again)
    monkeypatch.setattr(rebuild_day, "run_step",
                        lambda step, env, log: (ran.append(step.name), (0, []))[1])
    assert rebuild_day.main() == 0
    assert ran == ["SAMPLES", "SHEET", "OFFER", "FIXTURE_CHECK", "CONFIDENCE", "PDF"]
    assert calls == [["FIXTURE_CHECK", "CONFIDENCE", "PDF"]]
