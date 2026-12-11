"""The pre-start record beside 08_refusals_sports.json
(bet.sofa.priced_rows.record_prestart, 2026-12-11).

SPORT_CONFIDENCE rewrites 08_refusals_sports.json on every build, so a build
after a game's start leaves that game's rows KICKED_OFF without p / odds
(12-08: 3 of 111 basketball prop matches kept p). The sidecar
08_refusals_sports_prestart.json keeps per row key the last version a build
took before the event's start with p and odds; a started event is frozen.
It changes nothing that prints and nothing an existing reader sees; the paper
test T-BB-PROP-BLEND-FORWARD reads it first.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from bet.sofa import priced_rows as pr
from tests.sofa.test_run_sport_confidence import (
    DATE,
    FakeForecaster,
    _build,
    _calibration,
    _fixture,
    _fixtures,
    _snapshot,
    _write,
)

ROOT = Path(__file__).parents[2]
SCRIPT = ROOT / "docs/sofa/evidence/blend_sporty_2026-12-11/forward_blend_nba_props.py"
FROZEN_WEIGHTS_SHA = "afe025694f921f88de43a7f93c5c296e6c44576844714554598655049a6b5955"
KICK = "2026-10-06T18:00:00Z"


def _t(hh: int, mm: int = 0) -> datetime:
    return datetime(2026, 10, 6, hh, mm, tzinfo=UTC)


def _record(rows: list[tuple[str, str, float | None, float | None, str | None]],
            kickoff: str = KICK, sb: str = "1") -> dict[str, Any]:
    """A sports refusal record: (market, direction, odds, p, reason) rows."""
    rec = pr.RefusalRecord()
    ev = rec.event(("basketball", sb), {
        "sport": "basketball", "sofascore_event_id": 9001, "superbet_event_id": sb,
        "match": "A - B", "competition": "NBA", "kickoff_utc": kickoff})
    for market, direction, odds, p, reason in rows:
        rec.start(ev, market, 1, 0, "Player X", 20.5, direction, odds, p)
        if reason is None:
            rec.passed()
        else:
            rec.refuse(reason)
    return rec.doc(DATE, "", "SPORT_CONFIDENCE")


def _by_key(doc: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {(r["market"], r["direction"]): r for r in pr.rows_as_dicts(doc)}


# --- the merge (pure) --------------------------------------------------------


def test_a_started_events_rows_are_frozen_across_a_later_build() -> None:
    first = pr.merge_prestart(None, _record([
        ("player_points", "OVER", 1.90, 0.52, "BELOW_FLOOR"),
        ("player_points", "UNDER", 1.90, 0.48, "BELOW_FLOOR")]), _t(15), DATE)
    # after the start: the stage refuses KICKED_OFF without p ...
    late = pr.merge_prestart(first, _record([
        ("player_points", "OVER", 1.70, None, "KICKED_OFF"),
        ("player_points", "UNDER", 2.10, None, "KICKED_OFF")]), _t(18, 30), DATE)
    assert _by_key(late) == _by_key(first)
    # ... and even a row with p after the start never replaces the frozen one
    odd = pr.merge_prestart(first, _record([
        ("player_points", "OVER", 1.50, 0.70, None),
        ("player_rebounds", "OVER", 1.80, 0.55, None)]), _t(18, 0), DATE)
    assert _by_key(odd) == _by_key(first)
    row = _by_key(odd)[("player_points", "OVER")]
    assert row["p"] == 0.52 and row["odds"] == 1.90
    assert row["taken_at_utc"] == "2026-10-06T15:00:00Z"


def test_a_not_started_row_is_replaced_by_each_build() -> None:
    first = pr.merge_prestart(None, _record([
        ("player_points", "OVER", 1.90, 0.52, "BELOW_FLOOR"),
        ("player_assists", "OVER", 1.80, 0.50, "BELOW_FLOOR")]), _t(15), DATE)
    second = pr.merge_prestart(first, _record([
        ("player_points", "OVER", 1.75, 0.58, "BELOW_FLOOR"),
        # this build has the assists row without p: the earlier one stays
        ("player_assists", "OVER", 1.80, None, "NO_MODEL_P")]), _t(16), DATE)
    rows = _by_key(second)
    assert rows[("player_points", "OVER")]["odds"] == 1.75
    assert rows[("player_points", "OVER")]["p"] == 0.58
    assert rows[("player_points", "OVER")]["taken_at_utc"] == "2026-10-06T16:00:00Z"
    assert rows[("player_assists", "OVER")]["p"] == 0.50
    assert rows[("player_assists", "OVER")]["taken_at_utc"] == "2026-10-06T15:00:00Z"
    assert len(second["events"]) == 1  # one event per (sport, superbet id)


def test_a_row_without_p_or_odds_never_enters() -> None:
    doc = pr.merge_prestart(None, _record([
        ("player_points", "OVER", 1.90, None, "NOT_IDENTIFIED"),
        ("player_points", "UNDER", None, 0.48, "NO_PRICE"),
        ("player_steals", "OVER", 2.10, 0.41, "BELOW_FLOOR")]), _t(15), DATE)
    assert set(_by_key(doc)) == {("player_steals", "OVER")}
    assert doc["columns"] == list(pr.PRESTART_COLUMNS)


def test_the_sidecar_is_not_a_refusal_record_for_existing_readers(
        tmp_path: Path) -> None:
    """priced_rows.load (the page, build_slip) refuses its columns, so no
    existing reader can take it for 08_refusals_sports.json."""
    assert pr.record_prestart(tmp_path, _record([
        ("player_points", "OVER", 1.90, 0.52, None)]), _t(15), DATE) is None
    path = tmp_path / pr.PRESTART_SPORTS_FILE
    assert pr.load(path) is None
    assert pr.load_prestart(path) is not None


# --- the stage -------------------------------------------------------------


def _build_at(tmp: Path, at: datetime, forecaster: Any = None) -> dict[str, Any]:
    doc, _ = _build(tmp, _calibration(tmp), forecaster, at=at)
    return doc


def test_sport_confidence_keeps_the_pre_start_rows_after_a_late_build(
        tmp_path: Path) -> None:
    _write(tmp_path, "hockey", [_snapshot()])
    _fixtures(tmp_path, [_fixture()])
    run = tmp_path / DATE
    _build_at(tmp_path, _t(15))
    early = pr.load_prestart(run / pr.PRESTART_SPORTS_FILE)
    assert early is not None
    priced = [r for r in pr.rows_as_dicts(early)]
    assert priced and all(r["p"] is not None and r["odds"] for r in priced)
    assert {r["taken_at_utc"] for r in priced} == {"2026-10-06T15:00:00Z"}
    # a pre-start build with other p replaces them
    _build_at(tmp_path, _t(16), FakeForecaster({
        (623, "OVER"): 0.83, (623, "UNDER"): 0.17, (630, "T1"): 0.8,
        (630, "T2"): 0.2}))
    mid = pr.load_prestart(run / pr.PRESTART_SPORTS_FILE)
    assert mid is not None
    assert {r["p"] for r in pr.rows_as_dicts(mid)} == {0.83, 0.17, 0.8, 0.2}
    # the evening build after the start: the sports file loses p ...
    _build_at(tmp_path, _t(18, 30))
    last = pr.load(run / pr.SPORTS_FILE)
    assert last is not None
    assert all(r["reason"] == "KICKED_OFF" and r["p"] is None
               for r in pr.rows_as_dicts(last))
    # ... the sidecar keeps the 16:00 version, frozen
    frozen = pr.load_prestart(run / pr.PRESTART_SPORTS_FILE)
    assert frozen is not None
    assert (frozen["events"], frozen["rows"]) == (mid["events"], mid["rows"])
    assert {r["taken_at_utc"] for r in pr.rows_as_dicts(frozen)} == {
        "2026-10-06T16:00:00Z"}


def test_a_failed_sidecar_write_only_warns(tmp_path: Path,
                                           monkeypatch: pytest.MonkeyPatch,
                                           capsys: pytest.CaptureFixture[str]) -> None:
    _write(tmp_path, "hockey", [_snapshot()])
    _fixtures(tmp_path, [_fixture()])

    def boom(path: Path, text: str) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(pr, "write_atomic", boom)
    doc, code = _build(tmp_path, _calibration(tmp_path))
    assert code == 0 and doc["legs"]
    assert (tmp_path / DATE / pr.SPORTS_FILE).exists()
    assert not (tmp_path / DATE / pr.PRESTART_SPORTS_FILE).exists()
    assert "WARN 08_refusals_sports_prestart.json: OSError: disk full" in \
        capsys.readouterr().err


def test_an_unreadable_sidecar_is_left_as_it_is(tmp_path: Path) -> None:
    run = tmp_path / DATE
    run.mkdir(parents=True)
    (run / pr.PRESTART_SPORTS_FILE).write_text("{broken")
    warn = pr.record_prestart(run, _record([
        ("player_points", "OVER", 1.90, 0.52, None)]), _t(15), DATE)
    assert warn is not None and "unreadable" in warn
    assert (run / pr.PRESTART_SPORTS_FILE).read_text() == "{broken"


def test_only_the_record_module_and_the_writer_name_the_sidecar() -> None:
    """No stage, gate, page or grader reads it (the paper test's script lives
    in docs/sofa/evidence)."""
    allowed = {"src/bet/sofa/priced_rows.py", "scripts/sofa/run_sport_confidence.py"}
    hits = set()
    for base in ("src/bet/sofa", "scripts/sofa", "apps"):
        for path in (ROOT / base).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if re.search(r"08_refusals_sports_prestart|PRESTART_(SPORTS_FILE|COLUMNS)"
                         r"|(record|load|merge)_prestart", text):
                hits.add(str(path.relative_to(ROOT)))
    assert hits <= allowed, hits - allowed
    text = (ROOT / "scripts/sofa/run_sport_confidence.py").read_text(encoding="utf-8")
    assert "load_prestart" not in text and "merge_prestart" not in text


# --- the paper test's script --------------------------------------------------


def _script(monkeypatch: pytest.MonkeyPatch, runs: Path) -> ModuleType:
    was = sys.dont_write_bytecode
    spec = importlib.util.spec_from_file_location("forward_blend_nba_props_t", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = was
    monkeypatch.setattr(mod, "RUNS", str(runs))
    return mod


def _sports_file(path: Path, doc: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(pr.dumps(doc))


def test_the_script_prefers_the_sidecar_and_falls_back(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _script(monkeypatch, tmp_path)
    assert mod.weights_sha() == FROZEN_WEIGHTS_SHA
    late = _record([("player_points", "OVER", 1.70, None, "KICKED_OFF")], sb="7")
    pre = pr.merge_prestart(None, _record([
        ("player_points", "OVER", 1.90, 0.52, None)]), _t(15), DATE)
    _sports_file(tmp_path / "2026-12-12" / pr.SPORTS_FILE, late)
    _sports_file(tmp_path / "2026-12-12" / pr.PRESTART_SPORTS_FILE, pre)
    _sports_file(tmp_path / "2026-12-13" / pr.SPORTS_FILE, late)
    assert mod.run_dates("2026-12-12", "2026-12-31") == ["2026-12-12", "2026-12-13"]
    assert mod.source_of("2026-12-12").name == pr.PRESTART_SPORTS_FILE
    assert mod.source_of("2026-12-13").name == pr.SPORTS_FILE
    day = mod.load_day("2026-12-12")
    assert day is not None
    assert day[1][0]["p"] == 0.52
    assert day[1][0]["taken_at_utc"] == "2026-10-06T15:00:00Z"
    fallback = mod.load_day("2026-12-13")
    assert fallback is not None and fallback[1][0]["p"] is None
    # "already in an earlier run date" reads both files' events
    assert mod.event_ids("2026-12-12") == {"1", "7"}


def test_the_script_names_each_run_dates_source(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    mod = _script(monkeypatch, tmp_path)
    _sports_file(tmp_path / "2026-12-12" / pr.PRESTART_SPORTS_FILE,
                 pr.merge_prestart(None, _record([
                     ("player_points", "OVER", 1.90, 0.52, None)]), _t(15), DATE))
    _sports_file(tmp_path / "2026-12-13" / pr.SPORTS_FILE, _record([]))
    monkeypatch.setattr(sys, "argv", ["x", "--from", "2026-12-12", "--counts-only"])
    assert mod.main() == 0
    out = capsys.readouterr().out
    line = next(x for x in out.splitlines() if x.startswith("source per run date:"))
    assert json.loads(line.split(":", 1)[1].strip().replace("'", '"')) == {
        "2026-12-12": pr.PRESTART_SPORTS_FILE, "2026-12-13": pr.SPORTS_FILE}
