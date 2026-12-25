"""bet.sofa.statement_curves: the goals-and-corners statements and the tennis
lead after N games read their own curve files and their own evidence, only
under their switches; the rebuild re-reads what a switch into a built day needs."""

from __future__ import annotations

import gzip
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from bet.sofa import epochs
from bet.sofa import statement_curves as sc
from bet.sofa.confidence import Calibration

START = datetime(2027, 1, 10, 12, 0, tzinfo=UTC)
AFTER = START + timedelta(minutes=10)
BEFORE = START - timedelta(minutes=10)
DAY = "2027-01-10"
FOOTBALL, TENNIS = sc.FAMILIES
BUCKET = {"0.700-0.750": {"n": 900, "realised": 0.74, "realised_lo95": 0.71}}


def _doc(market: str) -> dict[str, Any]:
    return {"by_market": {market: BUCKET}, "by_market_direction": {
        f"{market}|OVER": BUCKET, "goals_total|OVER": {}}}


@pytest.fixture
def switched(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setattr(epochs, "FOOTBALL_CORNER_COMBOS_FROM_UTC", START)
    monkeypatch.setattr(epochs, "TENNIS_AFTER_GAMES_FROM_UTC", START)
    monkeypatch.setattr(sc, "config_path", lambda name: tmp_path / name)
    (tmp_path / FOOTBALL.file).write_text(json.dumps(_doc("goals_corners_total")))
    (tmp_path / TENNIS.file).write_text(json.dumps(_doc("lead_set1_after2")))
    return tmp_path


def test_off_and_before_the_clock_nothing_moves(switched: Path) -> None:
    cal = Calibration.load()
    assert sc.for_day(cal, "2027-01-09", AFTER) is cal
    assert sc.for_day(cal, DAY, BEFORE) is cal


def test_on_only_the_familys_keys_are_read(switched: Path) -> None:
    cal = Calibration.load()
    on = sc.for_day(cal, DAY, AFTER)
    hit = on.realised("goals_corners_total", 0.72, "football", "OVER")
    assert hit is not None and hit[0] == 0.71 and hit[1].startswith("market:")
    assert on.realised("lead_set1_after2", 0.72, "tennis", "OVER") is not None
    # a hole is a hole: no pool, no neighbour, no class curve
    assert on.realised("goals_corners_total", 0.78, "football", "OVER") is None
    assert on.realised("team_goals_corners", 0.72, "football", "OVER") is None
    assert on.realised("goals_corners_total", 0.72, "football", "OVER", "women") is None
    # another market's section in the file is ignored
    assert on.by_market_direction.get("goals_total|OVER") == (
        cal.by_market_direction.get("goals_total|OVER"))


def test_without_a_file_there_is_no_curve(switched: Path) -> None:
    (switched / FOOTBALL.file).unlink()
    on = sc.for_day(Calibration.load(), DAY, AFTER)
    assert on.realised("goals_corners_total", 0.72, "football", "OVER") is None


def test_a_staged_refit_waits_for_its_clock(switched: Path) -> None:
    staged = switched / "sofa_tennis_after_games_curves.next.2027-01-12.json"
    staged.write_text(json.dumps({"effective_from": "2027-01-12T00:00:00Z"}))
    late = datetime(2027, 1, 12, 1, tzinfo=UTC)
    assert sc.path_for(TENNIS, DAY, late).name == TENNIS.file
    assert sc.path_for(TENNIS, "2027-01-12", late) == staged
    staged.rename(switched / "sofa_tennis_after_games_curves.next.2027-01-13.json")
    with pytest.raises(ValueError, match="disagrees"):
        sc.path_for(TENNIS, "2027-01-12", late)


def test_evidence_reads_the_backfill_then_the_days_own_rows(
        switched: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sc.timeutil, "now", lambda: AFTER + timedelta(days=5))
    back = switched / "lines.jsonl.gz"
    with gzip.open(back, "wt") as fh:
        for i in range(40):
            fh.write(json.dumps({"day": "2027-01-05", "eid": i, "p": 0.72, "y": i % 2,
                                 "market": "goals_corners_total", "odds": 1.4,
                                 "klass": None}) + "\n")
        fh.write(json.dumps({"day": DAY, "eid": 99, "p": 0.72, "y": 1, "odds": 1.4,
                             "market": "goals_corners_total", "klass": None}) + "\n")
    monkeypatch.setattr(sc, "FAMILIES", (
        sc.dataclasses.replace(FOOTBALL, backfill=back),))
    asked: list[list[str]] = []

    def rows(days: list[str], cal: Calibration) -> list[dict[str, Any]]:
        asked.append(days)
        return [{"sport": "football", "key": key, "p": 0.72, "y": 1, "base": 0.71,
                 "game": "g", "odds": 1.4}
                for key in ("goals_corners_total|OVER", "goals_total|OVER")]

    fitted: dict[str, Any] = {
        "keys": {"football": {"goals_total|OVER": {"n": 7}}},
        "bands": {"football": {}}, "sport_printable": {"football": {"n": 7}}}
    used = sc.add_evidence(
        fitted, Calibration.load(), "2027-01-14", ["2027-01-09", DAY, "2027-01-11"], rows)
    assert used == {"football_corner_combos": 41}
    assert asked == [[DAY, "2027-01-11"]]  # settled rows from the switch day on
    entry = fitted["keys"]["football"]["goals_corners_total|OVER"]
    assert entry["n"] == 41  # 40 before the switch + the day's own row
    assert fitted["keys"]["football"]["goals_total|OVER"] == {"n": 7}
    assert fitted["sport_printable"] == {"football": {"n": 7}}


def test_a_foreign_key_is_never_installed() -> None:
    from scripts.sofa.fit_statement_curves import curve_doc

    with pytest.raises(ValueError, match="another family"):
        curve_doc(FOOTBALL, _doc("goals_corners_total"), "2026-10-14", None)
    good = {"by_market_direction": {"goals_corners_total|OVER": BUCKET}}
    doc = curve_doc(FOOTBALL, good, "2026-10-14", "2027-01-12T00:00:00Z")
    assert doc["effective_from"] == "2027-01-12T00:00:00Z"


def _state(now: datetime, rung: datetime, **kw: Any) -> Any:
    from bet.sofa import rebuild_plan as rp

    base: dict[str, Any] = dict(
        offer_fixtures=2, open_fixtures=2, oldest_open_rung=rung, newest_rung=rung,
        offer_has_football=True, offer_has_tennis=True)
    return rp.DayState(DAY, now, timedelta(minutes=45), **{**base, **kw})


def test_a_rebuild_after_the_switch_rereads_offer_then_sheet(switched: Path) -> None:
    from bet.sofa import rebuild_plan as rp

    old = {"sheet_corner_combos": False, "sheet_after_games": False}
    names = rp.build_plan(_state(AFTER, BEFORE, **old)).names()
    assert names.index("OFFER") < names.index("SHEET") < names.index("CONFIDENCE")
    # prices read after the switch carry the markets already
    fresh = rp.build_plan(_state(AFTER, START + timedelta(minutes=1))).names()
    assert "OFFER" not in fresh and "SHEET" not in fresh
    early = rp.build_plan(_state(BEFORE, BEFORE - timedelta(minutes=5), **old)).names()
    assert "OFFER" not in early and "SHEET" not in early


def test_refresh_prices_rereads_a_fresh_offer() -> None:
    from bet.sofa import rebuild_plan as rp

    now = datetime(2026, 12, 20, 12, tzinfo=UTC)
    quiet = _state(now, now - timedelta(minutes=5))
    assert "OFFER" not in rp.build_plan(quiet).names()
    forced = sc.dataclasses.replace(quiet, force_offer=True)
    assert "OFFER" in rp.build_plan(forced).names()
    over = sc.dataclasses.replace(forced, open_fixtures=0)
    assert "OFFER" not in rp.build_plan(over).names()  # nothing left to bet


def test_the_switches_and_their_ledger_groups() -> None:
    from scripts.sofa import audit_ledger

    at = datetime(2026, 12, 25, 12, 30, tzinfo=UTC)
    assert at == epochs.FOOTBALL_CORNER_COMBOS_FROM_UTC
    assert at == epochs.TENNIS_AFTER_GAMES_FROM_UTC
    for on in (epochs.football_corner_combos, epochs.tennis_after_games):
        assert not on("2026-12-25", at - timedelta(seconds=1))
        assert on("2026-12-25", at) and not on("2026-12-24", at)
    assert audit_ledger.EPOCH_GROUPS[-2:] == ("12-25 mieszany", "od 12-26")
    group = audit_ledger.epoch_group
    assert group({"date": "2026-12-24", "epoch": "stats_only"}) == "od 12-10"
    assert group({"date": "2026-12-25", "epoch": "stats_only"}) == "12-25 mieszany"
    assert group({"date": "2026-12-26", "epoch": "stats_only"}) == "od 12-26"


def test_the_installed_curves_hold_every_key_that_can_print() -> None:
    """The shipped files: history-only, every section the family's own keys."""
    for family in sc.FAMILIES:
        doc = json.loads((Path(__file__).resolve().parents[2] / "config"
                          / family.file).read_text(encoding="utf-8"))
        assert doc["fitted_from"]["history_before"] == "2026-10-14"
        for name in sc.SECTIONS:
            assert all(family.owns(k) for k in doc[name])
        assert {k.partition("|")[0] for k in doc["by_market_direction"]} == (
            set(family.markets))
