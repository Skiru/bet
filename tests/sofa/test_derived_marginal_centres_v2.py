"""The shots / fouls / offsides joints on the sides' marginal centres
(epochs.DERIVED_MARGINAL_CENTRES_V2, track A H2, 2026-12-10 00:00Z).

Before the switch a both_over_ / most_ / handicap_ joint of shots_for,
fouls_for, offsides_for read both sides' raw ten (10-07 decision, never
measured); under it the joint reads the marginal rows' centres (and a side
with no quoted ladder the SHEET formula, DERIVED_SHEET_MARGINS), as the
goals / corners / shots-on-target / cards joints do. Its rows carry the
marker, rebuild_plan re-prices an open fixture whose such rows lack it, the
cache replay carries it with --derived shots,fouls,offsides, a refit install
warns while the replay lacks a base, and fit_joint_curves fits the curves
from the replay rows (--replayed-rows).
Evidence: docs/sofa/evidence/tor_a_reszty_srodka_2026-12-09.md (H2).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from bet.sofa import epochs
from bet.sofa import rebuild_plan as rp
from bet.sofa.config import SofaConfig
from bet.sofa.contracts import FixtureSamples, PricedRung, SheetRow
from scripts.sofa import calibrate_from_cache as cfc
from scripts.sofa import fit_joint_curves as fjc
from scripts.sofa import prepare_refit as pr
from scripts.sofa import run_sheet
from scripts.sofa.run_sheet import process_fixture, sheet_row_json
from tests.sofa.test_sheet import FETCHED, make_fixture, make_offer
from tests.sofa.test_sheet_day_priors import _obs, _samples

ON = datetime(2026, 12, 10, 0, 0, tzinfo=UTC)
LIMIT = timedelta(minutes=45)
HOME = [16.0, 12.0, 14.0, 11.0, 18.0, 13.0, 15.0, 12.0, 17.0, 11.0]
AWAY = [7.0, 9.0, 8.0, 6.0, 10.0, 8.0, 7.0, 9.0, 6.0, 8.0]
BASELINES = {"shots_for": {"global": {"mean": 11.0, "n": 50000}}}
V2 = (epochs.DERIVED_MARGINAL_CENTRES_METRICS
      | epochs.DERIVED_MARGINAL_CENTRES_V2_METRICS)


# --- the switch ----------------------------------------------------------------


def test_the_switch_time_and_its_metrics() -> None:
    """On from 2026-12-10 00:00Z (operator go 2026-12-09), never into 12-09;
    the 10-07 set is unchanged and the three bases join it only under it."""
    assert epochs.DERIVED_MARGINAL_CENTRES_V2_FROM_UTC == ON
    assert epochs.DERIVED_MARGINAL_CENTRES_V2_METRICS == {
        "shots_for", "fouls_for", "offsides_for"}
    assert epochs.DERIVED_MARGINAL_CENTRES_METRICS == {
        "goals_for", "corners_for", "shots_on_target_for", "cards_points_for"}
    assert epochs.DERIVED_MARGINAL_CENTRES_V2_MARKER == (
        "joint_centres_rule", epochs.DERIVED_MARGINAL_CENTRES_V2, "football")
    before = ON - timedelta(seconds=1)
    assert not epochs.derived_marginal_centres_v2("2026-12-10", before)
    assert epochs.derived_marginal_centres_metrics(
        "2026-12-10", before) == epochs.DERIVED_MARGINAL_CENTRES_METRICS
    assert epochs.derived_marginal_centres_v2("2026-12-10", ON)
    assert epochs.derived_marginal_centres_metrics("2026-12-10", ON) == V2
    # a rebuild of 12-09 after midnight keeps the rule 12-09 printed under
    assert not epochs.derived_marginal_centres_v2(
        "2026-12-09", ON + timedelta(hours=1))
    assert epochs.derived_marginal_centres_metrics(
        "2026-12-09", ON + timedelta(hours=1)
    ) == epochs.DERIVED_MARGINAL_CENTRES_METRICS


def test_off_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(epochs, "DERIVED_MARGINAL_CENTRES_V2_FROM_UTC", None)
    assert not epochs.derived_marginal_centres_v2("2099-01-01", ON)
    assert epochs.derived_marginal_centres_metrics(
        "2099-01-01", ON) == epochs.DERIVED_MARGINAL_CENTRES_METRICS


# --- SHEET -----------------------------------------------------------------


def _samples_for() -> FixtureSamples:
    a = _obs(range(100, 110), 0.0)
    b = _obs(range(110, 120), 0.0)
    a = [o.model_copy(update={"value": v}) for o, v in zip(a, HOME, strict=True)]
    b = [o.model_copy(update={"value": v}) for o, v in zip(b, AWAY, strict=True)]
    return _samples(1, "shots_for", a, b)


def _rung(market: str, subject: str, line: float, over: float,
          under: float | None) -> PricedRung:
    return PricedRung(market=market, subject=subject, line=line, over_odds=over,
                      under_odds=under, fetched_at_utc=FETCHED)


def _offer(quote_away: bool = True) -> Any:
    rungs = [
        _rung("shots_for", "Arsenal", 12.5, 1.80, 2.00),
        _rung("both_over_shots", "", 6.5, 1.60, 2.20),
        _rung("most_shots", "Arsenal", 0.0, 1.30, None),
        _rung("handicap_shots", "Arsenal", -3.5, 1.90, None),
    ]
    if quote_away:
        rungs.insert(1, _rung("shots_for", "Chelsea", 8.5, 1.85, 1.95))
    return make_offer(rungs)


def _rows(metrics: frozenset[str] | None, quote_away: bool = True,
          sheet_margins_on: bool = False) -> list[SheetRow]:
    kw: dict[str, Any] = {}
    if metrics is not None:
        kw["marginal_centre_metrics"] = metrics
    rows, _ = process_fixture(
        make_fixture(), _samples_for(), _offer(quote_away),
        baselines=BASELINES, reliability={}, engine_constants={}, vetoes=[],
        config=SofaConfig(), stats_only=True, marginal_centres_on=True,
        sheet_margins_on=sheet_margins_on, **kw)
    return rows


def _joints(rows: list[SheetRow]) -> dict[tuple[str, str, float, str], SheetRow]:
    return {(r.market, r.subject or "", r.line, r.direction): r for r in rows
            if r.market.startswith(("handicap_", "most_", "both_over_"))}


def test_off_the_shots_joint_reads_the_raw_sample() -> None:
    """The default (and the 10-07 set) is the raw ten, byte for byte."""
    default = [r.model_dump(mode="json") for r in _rows(None)]
    old = [r.model_dump(mode="json")
           for r in _rows(epochs.DERIVED_MARGINAL_CENTRES_METRICS)]
    assert default == old
    assert _joints(_rows(None))


def test_on_the_joint_is_built_from_the_marginal_rows_centres() -> None:
    """Under the switch the joint equals price_derived_rungs fed the two
    marginal rows' centres; the marginal rows themselves do not move."""
    from bet.sofa.derived import price_derived_rungs

    off = _rows(None)
    on = _rows(V2)
    marg_off = [r.model_dump(mode="json") for r in off if r.market == "shots_for"]
    marg_on = [r.model_dump(mode="json") for r in on if r.market == "shots_for"]
    assert marg_on == marg_off and marg_on
    centres = {}
    for r in on:
        if r.market == "shots_for" and r.centre is not None:
            side = "side_a" if r.subject == "Arsenal" else "side_b"
            centres.setdefault(("shots_for", side), r.centre)
    assert set(centres) == {("shots_for", "side_a"), ("shots_for", "side_b")}
    expected, _ = price_derived_rungs(
        fixture=make_fixture(), samples=_samples_for(), offer=_offer(),
        correlations={}, vetoes=[], min_sample=SofaConfig().min_sample,
        max_ladder_sigma=10.0, k_price=0.0, unfitted=[], stats_only=True,
        marginal_centres=centres)
    want = {(r.market, r.subject or "", r.line, r.direction): r.p_central
            for r in expected}
    got = _joints(on)
    raw = _joints(off)
    assert got.keys() == raw.keys() and got
    moved = 0
    for key, row in got.items():
        assert row.p_central == pytest.approx(want[key], abs=1e-9)
        moved += row.p_central != raw[key].p_central
    assert moved > 0


def test_on_a_side_without_a_ladder_gets_the_sheet_formula() -> None:
    """DERIVED_SHEET_MARGINS fills shots_for's missing side only under V2."""
    off = _joints(_rows(None, quote_away=False, sheet_margins_on=True))
    on = _joints(_rows(V2, quote_away=False, sheet_margins_on=True))
    assert not any(str(n).startswith("SHEET_MARGIN")
                   for r in off.values() for n in r.notes)
    assert all(any(str(n).startswith("SHEET_MARGIN: side_b shots_for")
                   for n in r.notes) for r in on.values())


def test_the_marker_rides_the_v2_joints_only_and_is_absent_when_off() -> None:
    rows = _rows(V2)
    other = rows[0].model_copy(update={"market": "both_over_corners"})
    field, rule, _ = epochs.DERIVED_MARGINAL_CENTRES_V2_MARKER
    on = [sheet_row_json(r) for r in
          run_sheet.stamp_joint_centres_v2([*rows, other], True)]
    for r in on:
        want = rule if rp.joint_centres_v2_market(r["market"]) else None
        assert r.get(field) == want
    assert sum(r.get(field) == rule for r in on) == len(_joints(rows))
    off = [sheet_row_json(r) for r in run_sheet.stamp_joint_centres_v2(rows, False)]
    assert all(field not in r for r in off)


def test_the_v2_markets() -> None:
    for m in ("both_over_shots", "most_shots", "handicap_shots",
              "both_over_fouls", "most_fouls", "handicap_fouls",
              "both_over_offsides", "most_offsides", "handicap_offsides"):
        assert rp.joint_centres_v2_market(m), m
    for m in ("shots_for", "both_over_shots_1h", "both_over_shots_on_target",
              "both_over_corners", "handicap_fouls_2h", None):
        assert not rp.joint_centres_v2_market(m), m


def test_run_sheet_wiring() -> None:
    src = Path(run_sheet.__file__).read_text(encoding="utf-8")
    assert "epochs.derived_marginal_centres_metrics(args.date)" in src
    assert "marginal_centre_metrics=marginal_centre_metrics" in src
    assert "stamp_joint_centres_v2(all_rows, joint_centres_v2_on)" in src
    assert "metrics=marginal_centre_metrics" in src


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
        field, rule, _ = epochs.DERIVED_MARGINAL_CENTRES_V2_MARKER
        row[field] = rule
    return row


def test_rebuild_reprices_open_fixtures_lacking_the_marker(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = ON + timedelta(hours=8)
    sheet = [_row(1, "both_over_fouls"), _row(1, "fouls_for"),
             _row(2, "most_shots"),   # started: never touched
             _row(3, "games_total", sport="tennis")]
    _write_day(tmp_path, "2026-12-10", sheet, at)
    monkeypatch.setattr(epochs, "DERIVED_MARGINAL_CENTRES_V2_FROM_UTC", None)
    assert rp.joint_centres_v2_stale(
        str(tmp_path), "2026-12-10", at, sheet) == ()
    monkeypatch.setattr(epochs, "DERIVED_MARGINAL_CENTRES_V2_FROM_UTC", ON)
    assert rp.joint_centres_v2_stale(
        str(tmp_path), "2026-12-10", at, sheet) == (1,)
    assert rp.joint_centres_v2_stale(
        str(tmp_path), "2026-12-09", at, sheet) == ()
    marked = [_row(1, "both_over_fouls", marked=True), _row(1, "fouls_for")]
    assert rp.joint_centres_v2_stale(
        str(tmp_path), "2026-12-10", at, marked) == ()
    state = rp.observe(str(tmp_path), "2026-12-10", at, LIMIT)
    assert state.joint_centres_reprice == (1,)


def test_the_plan_runs_sheet_by_event_ids_without_samples(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(epochs, "TENNIS_MATCH_WINNER_FROM_UTC", None)
    at = ON + timedelta(hours=8)
    state = rp.DayState("2026-12-10", at, LIMIT,
                        joint_centres_reprice=(31, 32))
    monkeypatch.setattr(epochs, "DERIVED_MARGINAL_CENTRES_V2_FROM_UTC", None)
    assert "SHEET" not in rp.build_plan(state).names()
    monkeypatch.setattr(epochs, "DERIVED_MARGINAL_CENTRES_V2_FROM_UTC", ON)
    plan = rp.build_plan(state)
    sheet = next(s for s in plan.steps if s.name == "SHEET")
    assert "--event-ids" in sheet.argv and "31,32" in sheet.argv
    assert "derived_marginal_centres_v2" in sheet.reason
    assert "SAMPLES" not in plan.names()
    assert rp.state_summary(state)["joint_centres_reprice"] == 2


# --- the replay and the refit ---------------------------------------------------


def test_the_replay_accepts_the_v2_bases() -> None:
    assert {"shots", "fouls", "offsides"} <= cfc.JOINT_BASES
    assert {"goals", "corners", "shots_on_target", "cards_points"} <= cfc.JOINT_BASES


def test_a_refit_install_warns_while_the_replay_lacks_a_v2_base(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(epochs, "DERIVED_MARGINAL_CENTRES_V2_FROM_UTC", ON)
    at = ON - timedelta(hours=6)

    def warned(flags: dict[str, Any]) -> bool:
        doc = {"fitted_from": {"replay_rules": {"flags": flags}}}
        _refusals, warnings = pr.replay_switch_gaps(doc, at=at,
                                                    config_dir=tmp_path)
        return any(w.startswith("DERIVED_MARGINAL_CENTRES_V2") for w in warnings)

    assert warned({})
    assert warned({"derived": "cards_points,goals,corners,shots_on_target"})
    assert warned({"derived": "goals,shots,fouls"})
    assert not warned({"derived": "goals,shots,fouls,offsides"})
    assert not warned({"derived": ["shots", "fouls", "offsides"]})
    monkeypatch.setattr(epochs, "DERIVED_MARGINAL_CENTRES_V2_FROM_UTC", None)
    assert not warned({})


def test_the_ledger_opens_an_epoch_on_12_10() -> None:
    from scripts.sofa import audit_ledger

    group = audit_ledger.epoch_group
    assert audit_ledger.EPOCH_GROUPS[-1] == "od 12-10"
    assert audit_ledger.JOINT_CENTRES_V2_EPOCH_FROM_DATE == (
        epochs.DERIVED_MARGINAL_CENTRES_V2_FROM_UTC.strftime("%Y-%m-%d")
        if epochs.DERIVED_MARGINAL_CENTRES_V2_FROM_UTC else None)
    assert group({"date": "2026-12-09", "epoch": "stats_only"}) == "od 12-09"
    assert group({"date": "2026-12-10", "epoch": "stats_only"}) == "od 12-10"
    assert group({"date": "2026-12-20", "epoch": "stats_only"}) == "od 12-10"


def test_fit_joint_curves_reads_the_replay_rows(tmp_path: Path) -> None:
    """--replayed-rows: men's rows into the unclassed key (holdout only of
    men's matches), a women's match also into its class key, friendlies and
    matches from the cut out; the raw path refuses the V2 bases."""
    h0, h1, cut = 1000, 2000, 3000
    csv = tmp_path / "rows.csv"
    friendly = next(iter(fjc.FRIENDLY_COMPETITION_IDS))
    csv.write_text("\n".join([
        "1,17,both_over_shots,6.5,OVER,0.7,WIN",      # men, train
        "2,17,both_over_shots,6.5,OVER,0.6,LOSS",     # men, holdout
        "3,17,both_over_shots,6.5,OVER,0.8,WIN",      # women, holdout
        f"4,{friendly},both_over_shots,6.5,OVER,0.8,WIN",  # friendly
        "5,17,both_over_shots,6.5,OVER,0.8,WIN",      # after the cut
        "2,17,most_shots,0,OVER,0.55,VOID",           # not graded
    ]) + "\n")
    ts = {1: 500, 2: 1500, 3: 1600, 4: 600, 5: 3500}
    res = fjc.rows_from_replay(csv, ts, frozenset({3}), h0, h1, cut)
    key = "both_over_shots|OVER"
    assert res.train[key] == [(0.7, 1, "6.5")]
    assert res.holdout[key] == [(0.6, 0, 2, "6.5")]
    assert sorted(res.final[key]) == [(0.6, 0, "6.5"), (0.7, 1, "6.5"),
                                      (0.8, 1, "6.5")]
    assert res.holdout[f"women:{key}"] == [(0.8, 1, 3, "6.5")]
    assert "shots" not in fjc.DEFAULT_BASES
    with pytest.raises(SystemExit):
        fjc.main(["--db-path", str(tmp_path / "none.db"), "--out-dir",
                  str(tmp_path / "out"), "--bases", "shots"])


def test_12_10_reads_the_joint_refit_staged_for_it() -> None:
    """From 2026-12-10 the day reads the key-limited joint refit staged for
    it; 12-09 (and 12-10 built before midnight) keep the 12-08 file. Only
    the nine joint markets' units were replaced, each with the V2 replay."""
    from bet.sofa import confidence

    late = datetime(2026, 12, 10, 5, 0, tzinfo=UTC)
    early = datetime(2026, 12, 9, 23, 0, tzinfo=UTC)
    old = "sofa_confidence_calibration.next.2026-12-08.json"
    new = "sofa_confidence_calibration.next.2026-12-10.json"
    assert confidence.calibration_path_for("2026-12-09", late).name == old
    assert confidence.calibration_path_for("2026-12-10", early).name == old
    path = confidence.calibration_path_for("2026-12-10", late)
    assert path.name == new
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert doc["effective_from"] == "2026-12-10T00:00:00Z"
    refit = doc["fitted_from"]["key_limited_refit_2026_12_09_joint_centres"]
    assert refit["units"]
    assert all(u["key"].split("|")[0] in fjc_markets() for u in refit["units"])
    base = json.loads(path.with_name(old).read_text(encoding="utf-8"))
    for key, labels in doc["by_market_direction_line"].items():
        for label, curve in labels.items():
            if curve != base["by_market_direction_line"].get(key, {}).get(label):
                assert key.split("|")[0] in fjc_markets(), (key, label)


def fjc_markets() -> set[str]:
    return {f"{p}_{b}" for p in ("both_over", "most", "handicap")
            for b in ("shots", "fouls", "offsides")}


def test_12_10_carries_the_eleven_new_joint_units() -> None:
    """Operator go 2026-12-10: the 11 joint units with no curve in the 12-08
    file whose candidate passed the gate are in the 12-10 file, each with its
    own fitted_from entry; every curve of the 12-08 file it did not replace
    is unchanged."""
    from bet.sofa import confidence

    late = datetime(2026, 12, 10, 6, 0, tzinfo=UTC)
    path = confidence.calibration_path_for("2026-12-10", late)
    doc = json.loads(path.read_text(encoding="utf-8"))
    base = json.loads(path.with_name(
        "sofa_confidence_calibration.next.2026-12-08.json").read_text(encoding="utf-8"))
    added = doc["fitted_from"]["key_limited_refit_2026_12_09_joint_centres"][
        "added_units_2026_12_10"]["units"]
    expected = {
        ("both_over_offsides|OVER", "0.5"), ("both_over_shots|OVER", "6.5"),
        ("both_over_shots|OVER", "7.5"), ("both_over_shots|UNDER", "10.5"),
        ("both_over_shots|UNDER", "12.5"), ("both_over_shots|UNDER", "13.5"),
        ("both_over_shots|UNDER", "14.5"), ("handicap_fouls|OVER", "0.5"),
        ("handicap_fouls|OVER", "1.5"), ("handicap_offsides|OVER", "0.5"),
        ("most_fouls|OVER", "0")}
    assert {(u["key"], u["line"]) for u in added} == expected
    for key, label in expected:
        assert label not in base["by_market_direction_line"].get(key, {})
        assert doc["by_market_direction_line"][key][label]
        assert f"{key}@{label}" in doc["new_market_curves_fitted_from"]
    for key, labels in base["by_market_direction_line"].items():
        for label in labels:
            assert label in doc["by_market_direction_line"][key]
