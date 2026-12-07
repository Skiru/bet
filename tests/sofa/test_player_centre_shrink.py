"""A footballer's centre shrunk toward the market's pool (epochs.
PLAYER_CENTRE_SHRINK, bet.sofa.player_centre_shrink; stat_2026-12-07).

SHEET and the cache replay price a listed player market's centre as
(n x mean + K x pool) / (n + K); off, every row is as before. The rows carry
the rule's marker, rebuild_plan re-prices an open fixture whose listed rows
lack it, and a refit install warns while the replay lacks the flag.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from bet.sofa import epochs
from bet.sofa import player_centre_shrink as pcs
from bet.sofa import rebuild_plan as rp
from bet.sofa.config import SofaConfig
from bet.sofa.contracts import FixtureOffer, FixtureSamples
from bet.sofa.engine import sheet_count_p_raw, sheet_predictive_sd
from bet.sofa.players import squad_statistics
from scripts.sofa import calibrate_from_cache as cfc
from scripts.sofa import prepare_refit as pr
from scripts.sofa import run_sheet
from scripts.sofa.run_sheet import process_fixture, sheet_row_json
from tests.sofa.test_player_markets import _fixture, _player_samples, _rung

ON = datetime(2026, 12, 8, 0, 0, tzinfo=UTC)
LIMIT = timedelta(minutes=45)
TACKLES = "player_tackles_for"
SHRINK = {TACKLES: (3.0, 1.0858)}


# --- the formula and the switch ----------------------------------------------


def test_the_formula() -> None:
    assert pcs.shrunk_centre(8, 2.0, 3.0, 1.0858) == pytest.approx(
        (8 * 2.0 + 3 * 1.0858) / 11)
    assert pcs.shrunk_centre(5, 1.0, 0.0, 9.0) == 1.0   # K 0: the mean
    with pytest.raises(ValueError):
        pcs.shrunk_centre(0, 1.0, 0.0, 1.0)
    assert pcs.cell(TACKLES, SHRINK) == (3.0, 1.0858)
    assert pcs.cell("player_fouls_for", SHRINK) is None
    assert pcs.describe(1.5, 8, 2.0, 3.0, 1.0858).startswith(pcs.NOTE)


def test_the_listed_markets_and_their_source() -> None:
    # player_fouls_for is measured and not listed: its live centre is the
    # share model's, which the shrunk mean does not beat
    assert dict(epochs.PLAYER_CENTRE_SHRINK_MARKETS) == {
        TACKLES: (3.0, 1.3652)}
    assert epochs.PLAYER_CENTRE_SHRINK_MARKER == (
        "player_shrink_rule", epochs.PLAYER_CENTRE_SHRINK, "football")


def test_switched_on_from_12_08_with_its_staged_curves() -> None:
    """On from 2026-12-08 00:00Z (A/B round 2 passed), never into 12-07; the
    day reads the key-limited refit staged for it, whose tackles keys carry
    the replay rule of the switch."""
    from bet.sofa import confidence

    assert epochs.PLAYER_CENTRE_SHRINK_FROM_UTC == ON
    clock = datetime(2026, 12, 8, 5, 0, tzinfo=UTC)
    assert epochs.player_centre_shrink("2026-12-08", clock)
    assert not epochs.player_centre_shrink("2026-12-07", clock)
    path = confidence.calibration_path_for("2026-12-08", clock)
    assert path.name == "sofa_confidence_calibration.next.2026-12-08.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    refit = doc["fitted_from"]["key_limited_refit_2026_12_07_player_shrink"]
    assert refit["replay_rules"]["player_centre_shrink"]["markets"] == {
        TACKLES: list(epochs.PLAYER_CENTRE_SHRINK_MARKETS[TACKLES])}
    assert {u["key"] for u in refit["units"]} == {
        f"{TACKLES}|OVER", f"{TACKLES}|UNDER"}
    change = doc["staged_change"]
    carried = change["previous_staged_change"].get("refitted_keys", [])
    assert all(TACKLES in k[1] for k in change["refitted_keys"]
               if k not in carried)


def test_the_switch_judges_the_day_and_the_build_clock(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(epochs, "PLAYER_CENTRE_SHRINK_FROM_UTC", ON)
    assert epochs.player_centre_shrink("2026-12-08", ON)
    assert not epochs.player_centre_shrink("2026-12-07", ON)
    assert not epochs.player_centre_shrink(
        "2026-12-08", ON - timedelta(minutes=1))
    monkeypatch.setattr(epochs, "PLAYER_CENTRE_SHRINK_FROM_UTC", None)
    assert not epochs.player_centre_shrink("2099-01-01", ON)


# --- SHEET -----------------------------------------------------------------


def _samples(values: list[float]) -> FixtureSamples:
    base = _player_samples(values)
    sample = base.players["player_shots_for|Romarinho"]
    return base.model_copy(update={"players": {
        f"{TACKLES}|Romarinho": sample.model_copy(update={"metric": TACKLES})}})


def _offer() -> FixtureOffer:
    return FixtureOffer(sofascore_event_id=1, status="PRICED",
                        rungs=[_rung(TACKLES, "Romarinho", 0.5, over=1.3)],
                        unmapped_markets=[])


def _sheet(shrink: Any) -> list[Any]:
    rows, _ = process_fixture(
        _fixture(), _samples([3, 2, 4, 1, 3, 2, 5, 2]), _offer(),
        baselines={}, reliability={}, engine_constants={}, vetoes=[],
        config=SofaConfig(), stats_only=True, player_shrink=shrink)
    return rows


def test_sheet_off_is_the_raw_mean_and_on_is_the_shrunk_mean() -> None:
    off = {r.direction: r for r in _sheet(None)}
    on = {r.direction: r for r in _sheet(SHRINK)}
    mean = sum([3, 2, 4, 1, 3, 2, 5, 2]) / 8
    assert off["OVER"].centre == pytest.approx(mean, abs=1e-4)
    want = (8 * mean + 3.0 * 1.0858) / 11
    assert on["OVER"].centre == pytest.approx(want, abs=1e-4)
    assert any(n.startswith(pcs.NOTE) for n in on["OVER"].notes)
    assert not any(n.startswith(pcs.NOTE) for n in off["OVER"].notes)
    assert on["OVER"].p_central < off["OVER"].p_central
    # sample fields stay the sample's
    assert on["OVER"].sample_mean == off["OVER"].sample_mean
    # a market not listed is untouched
    assert _sheet({"player_fouls_for": (8.0, 0.9)})[0].centre == (
        off["OVER"].centre)


def test_the_marker_rides_the_listed_rows_only_and_is_absent_when_off() -> None:
    rows = _sheet(SHRINK)
    other = rows[0].model_copy(update={"market": "player_shots_for"})
    field, rule, _ = epochs.PLAYER_CENTRE_SHRINK_MARKER
    on = [sheet_row_json(r) for r in
          run_sheet.stamp_player_shrink([*rows, other], SHRINK)]
    assert [r.get(field) for r in on] == [rule] * len(rows) + [None]
    assert field not in on[-1]
    off = [sheet_row_json(r) for r in run_sheet.stamp_player_shrink(rows, None)]
    assert all(field not in r for r in off)


def test_run_sheet_wiring() -> None:
    src = Path(run_sheet.__file__).read_text(encoding="utf-8")
    assert "epochs.player_centre_shrink(args.date)" in src
    assert "player_shrink=player_shrink" in src
    assert "stamp_player_shrink(all_rows, player_shrink)" in src


# --- the cache replay -------------------------------------------------------


def _squad(tackles: float) -> dict[str, dict[str, Any]]:
    squad = squad_statistics({"home": {"players": [
        {"player": {"name": "Jan Kowalski"}, "substitute": False,
         "statistics": {"minutesPlayed": 90, "totalTackle": tackles}},
    ]}}, is_home=True)
    assert squad is not None
    return squad


def _replay(**kw: Any) -> list[cfc.SettledRow]:
    target = {True: _squad(1), False: None}
    history = {True: [_squad(v) for v in (3, 2, 4, 1, 3, 2, 5, 2)],
               False: []}
    event = {"id": 999, "tournament": {"uniqueTournament": {"id": 17}}}
    return cfc.player_rows_for_event(
        event, target, history, {TACKLES: [0.5, 1.5]}, 5, **kw)


def test_the_replay_off_is_byte_for_byte_and_on_is_sheet_s_centre() -> None:
    assert _replay() == _replay(centre_shrink=None)
    on = _replay(centre_shrink=SHRINK)
    off = _replay()
    assert [(r.line, r.direction) for r in on] == [
        (r.line, r.direction) for r in off]
    mean, n = 22 / 8, 8
    centre = (n * mean + 3.0 * 1.0858) / (n + 3.0)
    by = {(r.line, r.direction): r for r in on}
    row = by[(0.5, "OVER")]
    variance = sum((v - mean) ** 2 for v in (3, 2, 4, 1, 3, 2, 5, 2)) / 7
    sd = sheet_predictive_sd(TACKLES, "football", mean, variance, n, centre)
    assert row.p_central == round(
        sheet_count_p_raw(TACKLES, centre, sd, 0.5, "OVER"), 6)
    assert row.sample_mean == off[0].sample_mean   # the sample's own mean
    # a market not listed: as before
    assert _replay(centre_shrink={"player_fouls_for": (8.0, 0.9)}) == off


def test_the_replay_flag_and_markets_filter_are_wired() -> None:
    src = Path(cfc.__file__).read_text(encoding="utf-8")
    assert '"--player-centre-shrink"' in src
    assert "epochs.PLAYER_CENTRE_SHRINK_MARKETS" in src
    assert 'ladder = {m: lines for m, lines in ladder.items() if m in markets}' in src


# --- rebuild_plan -------------------------------------------------------------


def _write_day(root: Path, date: str, sheet: list[dict[str, Any]],
               kickoff: datetime) -> None:
    run = root / date
    run.mkdir()
    (run / "05_sheet.json").write_text(json.dumps(sheet))
    fixtures = [
        {"sofascore_event_id": eid, "sport": sport,
         "kickoff_utc": (kickoff + timedelta(hours=h)).isoformat()}
        for eid, sport, h in ((1, "football", 4), (2, "football", -2),
                              (3, "tennis", 4))]
    (run / "02_fixtures.json").write_text(json.dumps(fixtures))


def _row(eid: int, market: str, sport: str = "football",
         marked: bool = False) -> dict[str, Any]:
    row: dict[str, Any] = {"sofascore_event_id": eid, "sport": sport,
                           "market": market, "epoch": epochs.STATS_ONLY}
    if marked:
        field, rule, _ = epochs.PLAYER_CENTRE_SHRINK_MARKER
        row[field] = rule
    return row


def test_rebuild_reprices_open_fixtures_lacking_the_marker(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = ON + timedelta(hours=8)
    sheet = [_row(1, TACKLES), _row(1, "player_shots_for"),
             _row(2, TACKLES),   # started: never touched
             _row(3, "games_total", sport="tennis")]
    _write_day(tmp_path, "2026-12-08", sheet, at)
    monkeypatch.setattr(epochs, "PLAYER_CENTRE_SHRINK_FROM_UTC", None)
    assert rp.player_centre_shrink_stale(
        str(tmp_path), "2026-12-08", at, sheet) == ()
    monkeypatch.setattr(epochs, "PLAYER_CENTRE_SHRINK_FROM_UTC", ON)
    assert rp.player_centre_shrink_stale(
        str(tmp_path), "2026-12-08", at, sheet) == (1,)
    assert rp.player_centre_shrink_stale(
        str(tmp_path), "2026-12-07", at, sheet) == ()
    marked = [_row(1, TACKLES, marked=True), _row(1, "player_shots_for")]
    assert rp.player_centre_shrink_stale(
        str(tmp_path), "2026-12-08", at, marked) == ()
    state = rp.observe(str(tmp_path), "2026-12-08", at, LIMIT)
    assert state.player_shrink_reprice == (1,)


def test_the_plan_runs_sheet_by_event_ids_without_samples(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(epochs, "TENNIS_MATCH_WINNER_FROM_UTC", None)
    at = ON + timedelta(hours=8)
    state = rp.DayState("2026-12-08", at, LIMIT,
                        player_shrink_reprice=(21, 22))
    monkeypatch.setattr(epochs, "PLAYER_CENTRE_SHRINK_FROM_UTC", None)
    assert "SHEET" not in rp.build_plan(state).names()
    monkeypatch.setattr(epochs, "PLAYER_CENTRE_SHRINK_FROM_UTC", ON)
    plan = rp.build_plan(state)
    sheet = next(s for s in plan.steps if s.name == "SHEET")
    assert "--event-ids" in sheet.argv and "21,22" in sheet.argv
    assert "player_centre_shrink" in sheet.reason
    assert "SAMPLES" not in plan.names()
    assert rp.state_summary(state)["player_shrink_reprice"] == 2


# --- the refit ------------------------------------------------------------------


def test_a_refit_install_warns_while_the_replay_lacks_the_rule(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    entry = next(e for e in pr.REPLAY_FLAG_WARNED_SWITCHES
                 if e[0] == "PLAYER_CENTRE_SHRINK")
    assert entry[1] is epochs.player_centre_shrink
    assert entry[2] == "player_centre_shrink"
    assert "player_centre_shrink" in pr.REPLAY_FLAG_KEYS
    monkeypatch.setattr(epochs, "PLAYER_CENTRE_SHRINK_FROM_UTC", ON)
    at = ON - timedelta(hours=6)

    def warned(flags: dict[str, bool]) -> bool:
        doc = {"fitted_from": {"replay_rules": {"flags": flags}}}
        _refusals, warnings = pr.replay_switch_gaps(doc, at=at,
                                                    config_dir=tmp_path)
        return any(w.startswith("PLAYER_CENTRE_SHRINK") for w in warnings)

    assert warned({})
    assert not warned({"player_centre_shrink": True})
