"""epochs.FOOTBALL_SAMPLE_WINDOW (bet.sofa.sample_window): the football
sample window measured 2026-12-04 (trends_football). Off, SAMPLES and SHEET
are byte for byte what they were; on, a listed family's centre reads the
half-life-weighted window while CONFIDENCE's gates keep the newest ten, and a
rebuild re-samples / re-prices the open fixtures priced without it."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from bet.sofa import centre_replay, epochs
from bet.sofa import rebuild_plan as rp
from bet.sofa import sample_window as swin
from bet.sofa import samples as samples_mod
from bet.sofa.config import SofaConfig
from bet.sofa.contracts import (
    FixtureOffer,
    FixtureSamples,
    GapEntry,
    GapReason,
    MetricSample,
    Observation,
    PricedRung,
)
from bet.sofa.opponent_correction import gate_values
from scripts.sofa import prepare_refit
from scripts.sofa.run_samples import absent_fields, carry_over_on_provider_fault
from scripts.sofa.run_sheet import (
    process_fixture,
    sample_centre,
    sheet_row_json,
)
from tests.sofa.test_sheet import make_fixture

FETCHED = datetime(2026, 9, 17, 10, 0, tzinfo=UTC)
CELL = swin.WindowCell("corners_total", 40, 15.0, 40.0, None)
WINDOW = swin.SampleWindow({"corners_total": CELL})
PRIOR = 9.0
BASELINES = {"corners_total": {"17": {"mean": PRIOR}},
             "fouls_total": {"17": {"mean": 22.0}}}


def obs(values: list[float], start_id: int, newest: datetime) -> list[Observation]:
    """Newest first, one a week back from ``newest``."""
    return [Observation(
        sofascore_event_id=start_id + i,
        match_date_utc=newest - timedelta(days=7 * i),
        opponent=f"Opp{i}", value=v, competition_id=17, season_id=1,
        venue="home") for i, v in enumerate(values)]


NEWEST = datetime(2026, 9, 10, tzinfo=UTC)
OLDEST_BASE = NEWEST - timedelta(days=7 * 9)
BASE_A = [10, 12, 9, 11, 8, 13, 10, 9, 12, 11]
BASE_B = [8, 9, 7, 10, 9, 8, 11, 7, 9, 10]
OLD_A = [6.0] * 30
OLD_B = [7.0] * 30


def _metric(name: str, a: list[float], b: list[float], aid: int = 1000,
            bid: int = 2000, newest: datetime = NEWEST) -> MetricSample:
    return MetricSample(metric=name, side_a=obs(a, aid, newest),
                        side_b=obs(b, bid, newest), h2h=[])


def make_samples(window: bool, marked: bool = True) -> FixtureSamples:
    metrics = {"corners_total": _metric("corners_total", BASE_A, BASE_B),
               "fouls_total": _metric("fouls_total", BASE_A, BASE_B, 3000, 4000)}
    older_newest = OLDEST_BASE - timedelta(days=7)
    return FixtureSamples(
        sofascore_event_id=1, readiness="READY", metrics=metrics, gaps=[],
        window_metrics=({"corners_total": _metric(
            "corners_total", OLD_A, OLD_B, 5000, 6000, older_newest)}
            if window else None),
        sample_window=(epochs.FOOTBALL_SAMPLE_WINDOW if window and marked
                       else None))


def offer() -> FixtureOffer:
    return FixtureOffer(sofascore_event_id=1, status="PRICED", unmapped_markets=[],
                        rungs=[PricedRung(market=m, subject="", line=line,
                                          over_odds=1.9, under_odds=1.9,
                                          fetched_at_utc=FETCHED)
                               for m, line in (("corners_total", 9.5),
                                               ("fouls_total", 10.5))])


def rows_of(samples: FixtureSamples,
            window: swin.SampleWindow | None) -> dict[tuple[str, str], dict[str, Any]]:
    rows, _ = process_fixture(
        make_fixture(), samples, offer(), baselines=BASELINES, reliability={},
        engine_constants={}, vetoes=[], config=SofaConfig(),
        sample_window=window)
    return {(r.market, r.direction): sheet_row_json(r) for r in rows}


# --- the config and the estimator -------------------------------------------


FIVE = {"corners_1h_for", "corners_2h_for", "cards_points_for", "shots_for",
        "offsides_for"}


def test_the_installed_config_lists_the_measured_families_only() -> None:
    # fouls_1h_total joined from 12-05 00:00Z (fouls_remeasure, after the
    # partial-feed fouls floor); the other fouls families failed the gate
    window = swin.load()
    assert window.families == FIVE | {"fouls_1h_total"}
    assert not window.families & {"fouls_total", "fouls_for", "fouls_1h_for",
                                  "corners_total", "corners_for",
                                  "shots_on_target_for"}
    assert all(c.prior == "static" for c in window.cells.values())
    assert {f for f, c in window.cells.items() if c.from_utc is not None} == {
        "fouls_1h_total"}
    # the windows reaching past the sample's ten: SAMPLES widens those only
    assert window.wide_families(10) == {"cards_points_for", "corners_2h_for",
                                        "fouls_1h_total"}
    assert window.wide_n(10) == 40
    assert window.sample_metrics(
        {"cards_points_for", "corners_1h_for", "offsides_for", "fouls_for"}, 10
    ) == {"cards_points_for"}
    # a match total widens its _for metric too
    assert window.sample_metrics({"fouls_1h_total", "fouls_1h_for"}, 10) == {
        "fouls_1h_total", "fouls_1h_for"}
    assert window.cell("offsides_for") == swin.WindowCell(
        "offsides_for", 6, None, 60.0, 0.8, "static")
    toy = swin.parse({"families": {"corners_total": {
        "n": 40, "half_life": 15, "k": 40}}})
    assert toy.sample_metrics({"corners_total", "corners_for"}, 10) == {
        "corners_total", "corners_for"}
    with pytest.raises(ValueError):
        swin.parse({"families": {"x": {"n": 0, "half_life": 1, "k": 1}}})


def test_a_family_added_later_is_in_force_from_its_own_day_and_clock() -> None:
    """A recipe measured after the switch went live never moves into a day
    already built: fouls_1h_total is absent from the 12-04 day at any clock
    and present on 12-05 from 00:00Z - epochs._audit_1023_on's reading."""
    window = swin.load()
    start = datetime(2026, 12, 5, 0, 0, tzinfo=UTC)
    assert window.cells["fouls_1h_total"].from_utc == start
    late_12_04 = datetime(2026, 12, 5, 4, 59, tzinfo=UTC)  # the sport day's tail
    assert window.as_of("2026-12-04", late_12_04).families == FIVE
    assert window.as_of("2026-12-05", start - timedelta(seconds=1)).families == FIVE
    assert window.as_of("2026-12-05", start).families == FIVE | {"fouls_1h_total"}
    assert swin.load(date="2026-12-04", at=late_12_04).families == FIVE
    assert swin.load(date="2026-12-06", at=start + timedelta(days=1)
                     ).families == FIVE | {"fouls_1h_total"}
    # the rebuild of the built day plans nothing for the later family
    toy = swin.parse({"families": {
        "shots_for": {"n": 10, "half_life": 3, "k": 40},
        "fouls_1h_total": {"n": 40, "half_life": 10, "k": 8,
                           "from_utc": "2026-12-05T00:00:00Z"}}})
    assert toy.as_of("2026-12-04", late_12_04).families == {"shots_for"}
    with pytest.raises(ValueError):
        swin.parse({"families": {"x": {"n": 10, "k": 1,
                                       "from_utc": "2026-12-05T00:00:00"}}})


def test_the_switch_reads_the_day_and_the_clock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # ON 2026-12-04 15:00Z (operator 2026-12-04, moved into the built day)
    assert epochs.FOOTBALL_SAMPLE_WINDOW_FROM_UTC == datetime(
        2026, 12, 4, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(epochs, "FOOTBALL_SAMPLE_WINDOW_FROM_UTC", None)
    assert not epochs.football_sample_window("2030-01-01")
    on = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(epochs, "FOOTBALL_SAMPLE_WINDOW_FROM_UTC", on)
    assert epochs.football_sample_window("2026-12-04", on)
    assert not epochs.football_sample_window("2026-12-04", on - timedelta(minutes=1))
    assert not epochs.football_sample_window("2026-12-03", on + timedelta(days=1))


def test_pooled_mean_is_the_measured_weighted_mean_with_kish_n() -> None:
    cell = swin.WindowCell("corners_total", 3, 1.0, 0.0, None)
    a = obs([4, 2, 100], 1, NEWEST)  # the 3rd (rank 2) is inside n = 3
    shared = a[0]
    b = [shared, *obs([8, 50, 70], 10, NEWEST - timedelta(days=1))]
    wm = swin.pooled_mean([a, b], cell)
    assert wm is not None
    # a: 4 @1, 2 @0.5, 100 @0.25; b: the shared match skipped (rank 0),
    # 8 @0.5, 50 @0.25 (70 is rank 3, outside n = 3)
    w = [1, 0.5, 0.25, 0.5, 0.25]
    x = [4, 2, 100, 8, 50]
    assert wm.mean == pytest.approx(sum(wi * xi for wi, xi in zip(w, x, strict=True))
                                    / sum(w))
    assert wm.n_eff == pytest.approx(sum(w) ** 2 / sum(wi * wi for wi in w))
    assert wm.n_used == 5


def test_merge_side_puts_the_sample_first_and_cuts_the_window() -> None:
    base = obs([1, 2], 1, NEWEST)
    older = [*obs([3, 4, 5], 10, NEWEST - timedelta(days=30)), base[1]]
    merged = swin.merge_side(base, older, 4)
    assert [o.value for o in merged] == [1, 2, 3, 4]


# --- SHEET ---------------------------------------------------------------------


def test_off_the_sheet_is_byte_for_byte_and_ignores_a_written_window() -> None:
    plain = rows_of(make_samples(window=False), None)
    with_data = rows_of(make_samples(window=True), None)
    assert plain and [(k, json.dumps(v, sort_keys=True))
                      for k, v in sorted(plain.items())] == [
        (k, json.dumps(v, sort_keys=True)) for k, v in sorted(with_data.items())]
    assert all("sample_window_rule" not in r for r in plain.values())


def test_on_a_listed_family_reads_the_window_and_its_gates_the_ten() -> None:
    off = rows_of(make_samples(window=True), None)
    on = rows_of(make_samples(window=True), WINDOW)
    row, base = on[("corners_total", "OVER")], off[("corners_total", "OVER")]
    sides = [swin.merge_side(obs(BASE_A, 1000, NEWEST),
                             obs(OLD_A, 5000, OLDEST_BASE - timedelta(days=7)), 40),
             swin.merge_side(obs(BASE_B, 2000, NEWEST),
                             obs(OLD_B, 6000, OLDEST_BASE - timedelta(days=7)), 40)]
    wm = swin.pooled_mean(sides, CELL)
    assert wm is not None and wm.n_used == 80
    s = wm.n_eff / (wm.n_eff + CELL.k)
    assert row["centre"] == pytest.approx(round(s * wm.mean + (1 - s) * PRIOR, 4))
    assert row["centre"] < base["centre"]  # the older matches are lower
    rule = row["sample_window_rule"]
    assert rule["rule"] == epochs.FOOTBALL_SAMPLE_WINDOW
    assert rule["n_used"] == 80 and rule["k"] == 40.0 and rule["half_life"] == 15.0
    assert rule["prior"] == "static"
    # the shadow: the same chain on the newest ten is the row without the switch
    assert rule["centre_no_window"] == base["centre"]
    assert any(n.startswith("SAMPLE_WINDOW:") for n in row["notes"])
    # what CONFIDENCE's gates and the display read: the newest ten, unchanged
    for key in ("sample_size", "sample_mean", "sample_sd", "sample_frequency",
                "sample_newest_days"):
        assert row[key] == base[key], key
    assert row.get("corrected_sample") == base.get("corrected_sample")
    raw = [o.value for o in obs(BASE_A, 1000, NEWEST)]
    assert gate_values(row, raw) == gate_values(base, raw)
    # a family not listed is the row it was
    assert on[("fouls_total", "OVER")] == off[("fouls_total", "OVER")]


def test_on_without_the_window_in_samples_the_row_is_unchanged() -> None:
    off = rows_of(make_samples(window=False), None)
    for samples in (make_samples(window=False),
                    make_samples(window=True, marked=False)):
        assert rows_of(samples, WINDOW) == off


class _Rated:
    def centre(self, market: str, side: str | None) -> tuple[float, str]:
        return 3.0, "rated"

    def no_league_rate(self, market: str) -> bool:
        return False


class _Book:
    def __init__(self, rates: tuple[float, float] | None) -> None:
        self.rates = rates

    def league_rates(self, competition: int, metric: str) -> tuple[float, float] | None:
        assert metric == "corners_for"
        return self.rates


class _Football(_Rated):
    def __init__(self, rates: tuple[float, float] | None) -> None:
        self.book = _Book(rates)

    def centre(self, market: str, side: str | None) -> None:  # type: ignore[override]
        return None


def test_a_running_recipe_shrinks_toward_the_book_and_falls_back_to_static() -> None:
    running = swin.WindowCell("corners_total", 40, 15.0, 40.0, None, "running")
    args: dict[str, Any] = dict(
        fixture=make_fixture(), subject="", own_sides=[], own_events=set(),
        own_teams=[], baselines=BASELINES, day_obs=None, tennis_tiers=None,
        engine_constants={}, k_centre=15.0, per_market_k_on=False)
    used: list[str] = []
    centre, notes, _, _ = sample_centre(
        n=40.0, mean=12.0, market="corners_total", window=running,
        football=_Football((5.5, 4.5)), prior_used=used, **args)
    assert used == ["running"]
    assert centre == pytest.approx(0.5 * 12.0 + 0.5 * 10.0)  # 5.5 + 4.5
    assert any(n.startswith("PRIOR_RUNNING") for n in notes)
    side = swin.WindowCell("corners_for", 40, 15.0, 40.0, None, "running")
    used = []
    centre, _, _, _ = sample_centre(
        n=40.0, mean=6.0, market="corners_for", window=side,
        football=_Football((5.5, 4.5)), prior_used=used,
        **{**args, "subject": "Arsenal"})
    assert used == ["running"] and centre == pytest.approx(0.5 * 6.0 + 0.5 * 5.0)
    used = []
    centre, _, _, _ = sample_centre(
        n=40.0, mean=12.0, market="corners_total", window=running,
        football=_Football(None), prior_used=used, **args)
    assert used == ["static_fallback"]
    assert centre == pytest.approx(0.5 * 12.0 + 0.5 * PRIOR)
    static = swin.WindowCell("corners_total", 40, 15.0, 40.0, None, "static")
    used = []
    sample_centre(n=40.0, mean=12.0, market="corners_total", window=static,
                  football=_Football((5.5, 4.5)), prior_used=used, **args)
    assert used == ["static"]
    with pytest.raises(ValueError):
        swin.parse({"families": {"x": {"n": 40, "half_life": 15, "k": 1,
                                       "prior": "monthly"}}})


def test_the_window_shrinks_with_its_own_k_and_blends_at_its_own_w() -> None:
    fixture = make_fixture()
    cell = swin.WindowCell("cards_points_total", 40, 15.0, 8.0, 0.3)
    args: dict[str, Any] = dict(
        fixture=fixture, market="cards_points_total", subject="",
        own_sides=[], own_events=set(), own_teams=[],
        baselines={"cards_points_total": {"17": {"mean": 5.0}}}, day_obs=None,
        football=_Rated(), tennis_tiers=None, engine_constants={},
        k_centre=15.0, per_market_k_on=False)
    centre, notes, _, rated = sample_centre(n=20.0, mean=7.0, window=cell, **args)
    shrunk = 20 / 28 * 7.0 + 8 / 28 * 5.0
    assert rated == (3.0, "rated")
    assert centre == pytest.approx(0.3 * 3.0 + 0.7 * shrunk)
    assert any("epochs.FOOTBALL_SAMPLE_WINDOW" in n for n in notes)
    off, _, _, _ = sample_centre(n=20.0, mean=7.0, **args)
    assert off == pytest.approx(0.5 * 3.0 + 0.5 * (20 / 35 * 7.0 + 15 / 35 * 5.0))


# --- SAMPLES -------------------------------------------------------------------


def _result(eid: int, value: float | GapReason) -> dict[str, Any]:
    val: Observation | GapReason = (
        value if isinstance(value, GapReason) else Observation(
            sofascore_event_id=eid, match_date_utc=NEWEST - timedelta(days=eid),
            opponent="X", value=value, competition_id=17, season_id=1,
            venue="home"))
    return {"event_id": eid, "collected": {"corners_total": val, "corners_for": val},
            "is_h2h": False, "zero_notes": {}}


def test_window_metric_samples_reads_the_older_matches_by_the_sample_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[int, set[str]]] = []
    monkeypatch.setattr(samples_mod, "_older_events",
                        lambda *a, **k: [[{"id": 11}, {"id": 12}], [{"id": 21}]])

    def processed(client: Any, cache: Any, e: dict[str, Any], entity: int,
                  sport: str, metrics: set[str], *a: Any) -> dict[str, Any]:
        calls.append((e["id"], set(metrics)))
        return _result(e["id"], GapReason.INTERNAL_INCONSISTENT
                       if e["id"] == 12 else float(e["id"]))

    monkeypatch.setattr(samples_mod, "process_historical_event", processed)
    out = samples_mod.window_metric_samples(
        None, None, make_fixture(), SofaConfig(), WINDOW,  # type: ignore[arg-type]
        {"corners_total", "corners_for", "fouls_total"},
        {"side_a": [], "side_b": []})
    assert set(out) == {"corners_total", "corners_for"}
    assert all(m == {"corners_total", "corners_for"} for _, m in calls)
    assert [o.value for o in out["corners_total"].side_a] == [11.0]  # gap skipped
    assert [o.value for o in out["corners_total"].side_b] == [21.0]
    # nothing widened: no walk at all
    monkeypatch.setattr(samples_mod, "_older_events", None)
    assert samples_mod.window_metric_samples(
        None, None, make_fixture(), SofaConfig(), WINDOW,  # type: ignore[arg-type]
        {"fouls_total"}, {"side_a": [], "side_b": []}) == {}


def test_the_artifact_leaves_an_unset_window_out_and_a_carry_over_keeps_it() -> None:
    plain = make_samples(window=False)
    assert absent_fields(plain) == {"identity_gate", "window_metrics", "sample_window",
                                    "extra_time_samples"}
    dumped = plain.model_dump(mode="json", exclude=absent_fields(plain))
    assert "window_metrics" not in dumped and "sample_window" not in dumped
    windowed = make_samples(window=True)
    assert absent_fields(windowed) == {"identity_gate", "extra_time_samples"}
    fresh = FixtureSamples(sofascore_event_id=1, readiness="BLOCKED", metrics={},
                           gaps=[GapEntry(reason=GapReason.PROVIDER_ERROR,
                                          metric="all", detail="x")])
    carried, did = carry_over_on_provider_fault(fresh, windowed)
    assert did and carried.sample_window == epochs.FOOTBALL_SAMPLE_WINDOW
    assert carried.window_metrics == windowed.window_metrics


# --- the rebuild ---------------------------------------------------------------

DATE = "2026-12-04"
SWITCH = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 4, 16, 0, tzinfo=UTC)


def _z(t: datetime) -> str:
    return t.isoformat().replace("+00:00", "Z")


def _write_day(runs: Path) -> None:
    run = runs / DATE
    run.mkdir(parents=True)
    fixtures = [{"sofascore_event_id": i, "sport": sport, "kickoff_utc": _z(k)}
                for i, sport, k in (
                    (1, "football", NOW + timedelta(hours=3)),   # unsampled, wide
                    (2, "football", NOW - timedelta(hours=1)),   # started
                    (3, "football", NOW + timedelta(hours=3)),   # priced on it
                    (4, "football", NOW + timedelta(hours=3)),   # sampled, not priced
                    (5, "football", NOW + timedelta(hours=3)),   # no listed family
                    (6, "tennis", NOW + timedelta(hours=3)),
                    (7, "football", NOW + timedelta(hours=3)))]  # short window only
    (run / "02_fixtures.json").write_text(json.dumps(fixtures))
    (run / "03_samples.json").write_text(json.dumps([
        {"sofascore_event_id": 4, "sample_window": epochs.FOOTBALL_SAMPLE_WINDOW}]))
    sheet = [{"sofascore_event_id": i, "market": "cards_points_for"} for i in (1, 2, 4)]
    sheet += [{"sofascore_event_id": 3, "market": "cards_points_for",
               "sample_window_rule": {"rule": epochs.FOOTBALL_SAMPLE_WINDOW}},
              {"sofascore_event_id": 3, "market": "fouls_total"},
              {"sofascore_event_id": 5, "market": "fouls_total"},
              {"sofascore_event_id": 6, "market": "cards_points_for"},
              {"sofascore_event_id": 7, "market": "offsides_for"}]
    (run / "05_sheet.json").write_text(json.dumps(sheet))


def test_only_open_football_fixtures_priced_without_the_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write_day(tmp_path)
    sheet = json.loads((tmp_path / DATE / "05_sheet.json").read_text())
    monkeypatch.setattr(epochs, "FOOTBALL_SAMPLE_WINDOW_FROM_UTC", None)
    assert rp.sample_window_stale(str(tmp_path), DATE, NOW, sheet) == ((), ())
    monkeypatch.setattr(epochs, "FOOTBALL_SAMPLE_WINDOW_FROM_UTC", SWITCH)
    # 7's offsides_for window (n 6) is the sample's own: re-priced, not re-sampled
    assert rp.sample_window_stale(str(tmp_path), DATE, NOW, sheet,
                                  sample_n=10) == ((1,), (1, 4, 7))
    assert rp.sample_window_stale(str(tmp_path), DATE,
                                  SWITCH - timedelta(minutes=1), sheet) == ((), ())
    state = rp.observe(str(tmp_path), DATE, NOW, timedelta(minutes=45))
    assert (state.window_resample, state.window_reprice) == ((1,), (1, 4, 7))


def test_a_marked_short_family_does_not_hide_an_unsampled_wide_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SHEET ran under the switch without the widened sample (soft SAMPLES
    failed, a provider fault on the older matches, SHEET by hand): the short
    window (shots_for, n 10) carries the rule, the wide one
    (cards_points_for, n 40) is still on the old recipe. The fixture is
    sampled and priced again. A wide row left unmarked on a sample that IS
    widened (its window had no value) is not asked again on every rebuild."""
    run = tmp_path / DATE
    run.mkdir(parents=True)
    later = _z(NOW + timedelta(hours=3))
    (run / "02_fixtures.json").write_text(json.dumps([
        {"sofascore_event_id": i, "sport": "football", "kickoff_utc": later}
        for i in (8, 9)]))
    (run / "03_samples.json").write_text(json.dumps([
        {"sofascore_event_id": 8},
        {"sofascore_event_id": 9, "sample_window": epochs.FOOTBALL_SAMPLE_WINDOW}]))
    rule = {"rule": epochs.FOOTBALL_SAMPLE_WINDOW}
    sheet = [row for i in (8, 9) for row in (
        {"sofascore_event_id": i, "market": "shots_for", "sample_window_rule": rule},
        {"sofascore_event_id": i, "market": "cards_points_for"})]
    monkeypatch.setattr(epochs, "FOOTBALL_SAMPLE_WINDOW_FROM_UTC", SWITCH)
    assert rp.sample_window_stale(str(tmp_path), DATE, NOW, sheet,
                                  sample_n=10) == ((8,), (8,))
    # every family row stamped: nothing left to do
    done = [dict(r, sample_window_rule=rule) for r in sheet]
    assert rp.sample_window_stale(str(tmp_path), DATE, NOW, done,
                                  sample_n=10) == ((), ())


def _plan(state_kw: dict[str, Any]) -> rp.Plan:
    state = rp.DayState(date=DATE, now=NOW, price_max_age=timedelta(minutes=45),
                        open_fixtures=0, **state_kw)
    return rp.build_plan(state, run_id="t")


def test_the_plan_samples_then_prices_the_fixtures_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(epochs, "FOOTBALL_SAMPLE_WINDOW_FROM_UTC", SWITCH)
    plan = _plan({"window_resample": (1,), "window_reprice": (1, 4)})
    names = plan.names()
    i_samples, i_sheet = names.index("SAMPLES"), names.index("SHEET")
    assert "BRIDGE" in names[:i_samples]
    assert i_samples < i_sheet < names.index("CONFIDENCE")
    assert plan.steps[i_samples].argv[-2:] == ("--event-ids", "1")
    assert plan.steps[i_sheet].argv[1] == "scripts/sofa/run_sheet.py"
    assert plan.steps[i_sheet].argv[-2:] == ("--event-ids", "1,4")
    assert "COUPON" in names
    # priced only (already sampled under the window): no SAMPLES step
    only = _plan({"window_reprice": (4,)})
    assert "SAMPLES" not in only.names()
    assert step_argv(only, "SHEET")[-2:] == ("--event-ids", "4")
    # off: the state is not read
    monkeypatch.setattr(epochs, "FOOTBALL_SAMPLE_WINDOW_FROM_UTC", None)
    off = _plan({"window_resample": (1,), "window_reprice": (1, 4)})
    assert "SAMPLES" not in off.names()
    assert all(s.argv[1] != "scripts/sofa/run_sheet.py" for s in off.steps)


def step_argv(plan: rp.Plan, name: str) -> tuple[str, ...]:
    return next(s for s in plan.steps if s.name == name).argv


# --- the refit replay ----------------------------------------------------------


def test_the_install_warns_while_the_switch_is_on_and_the_replay_lacks_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
    staged: dict[str, Any] = {"fitted_from": {"replay_rules": {"flags": {}}}}

    def warned(doc: dict[str, Any]) -> bool:
        _, warnings = prepare_refit.replay_switch_gaps(doc, at=at, config_dir=tmp_path)
        return any(w.startswith("FOOTBALL_SAMPLE_WINDOW") for w in warnings)

    monkeypatch.setattr(epochs, "FOOTBALL_SAMPLE_WINDOW_FROM_UTC", None)
    assert not warned(staged)
    monkeypatch.setattr(epochs, "FOOTBALL_SAMPLE_WINDOW_FROM_UTC",
                        datetime(2026, 12, 5, tzinfo=UTC))
    assert warned(staged)
    replayed = {"fitted_from": {"replay_rules": {"flags": {
        "football_sample_window": True}}}}
    assert not warned(replayed)


def test_centre_replay_carries_the_window_for_a_listed_family_only() -> None:
    from bet.sofa.football_rating import FootballResult

    # a league rate needs MIN_LEAGUE_MATCHES (30) matches in the book
    values = [1.0, 5.0, 2.0, 7.0, 3.0, 4.0, 6.0] * 6
    history = [FootballResult(
        event_id=t + 1, ts=(t + 1) * 86400, competition_id=17, home_id=1,
        away_id=2, values={"corners_for": (v, 1.0)})
        for t, v in enumerate(values)]

    def walk(window: swin.SampleWindow | None) -> list[centre_replay.CentreRow]:
        return list(centre_replay.walk(
            history, 0, 10**12, ["corners_total", "corners_for"], sample_n=3,
            min_values=1, sample_window=window))

    plain = walk(None)
    # equal weights over the same three matches at the sport's K: the
    # window estimator is the newest-n one, row for row
    flat = walk(swin.SampleWindow({"corners_total": swin.WindowCell(
        "corners_total", 3, 1e12, centre_replay.SPORT_K, None)}))
    assert [r.sample for r in flat] == pytest.approx([r.sample for r in plain])
    windowed = walk(swin.SampleWindow({"corners_total": swin.WindowCell(
        "corners_total", 5, 2.0, 3.0, 0.4)}))
    total = [r for r in windowed if r.market == "corners_total"]
    side = [r for r in windowed if r.market == "corners_for"]
    assert all(r.w == 0.4 for r in total) and all(r.w is None for r in side)
    assert [r.sample for r in side] == [r.sample for r in plain
                                        if r.market == "corners_for"]
    assert total[-1].sample != [r for r in plain
                                if r.market == "corners_total"][-1].sample
    assert math.isfinite(total[-1].sample)


# --- the final recipe: short windows, and the replay's own arithmetic ----------


def _side_samples(metric: str, a: list[float], b: list[float]) -> FixtureSamples:
    return FixtureSamples(sofascore_event_id=1, readiness="READY", gaps=[],
                          metrics={metric: _metric(metric, a, b)})


def _side_offer(metric: str, line: float) -> FixtureOffer:
    return FixtureOffer(sofascore_event_id=1, status="PRICED", unmapped_markets=[],
                        rungs=[PricedRung(market=metric, subject="Arsenal", line=line,
                                          over_odds=1.9, under_odds=1.9,
                                          fetched_at_utc=FETCHED)])


def _side_rows(samples: FixtureSamples, offer: FixtureOffer,
               window: swin.SampleWindow | None,
               baselines: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows, _ = process_fixture(
        make_fixture(), samples, offer, baselines=baselines, reliability={},
        engine_constants={}, vetoes=[], config=SofaConfig(), sample_window=window)
    return {r.direction: sheet_row_json(r) for r in rows}


def test_a_window_shorter_than_the_sample_reads_its_newest_n() -> None:
    a = [3, 1, 2, 0, 4, 2, 1, 3, 5, 6]  # newest first
    samples = _side_samples("offsides_for", a, [1] * 10)
    base_l = {"offsides_for": {"17": {"mean": 1.5}}}
    window = swin.load()
    assert samples.sample_window is None  # SAMPLES never widened it
    off = _side_rows(samples, _side_offer("offsides_for", 2.5), None, base_l)
    on = _side_rows(samples, _side_offer("offsides_for", 2.5), window, base_l)
    row, base = on["OVER"], off["OVER"]
    rule = row["sample_window_rule"]
    assert rule["n_used"] == 6 and rule["half_life"] is None and rule["k"] == 60.0
    mean6 = sum(a[:6]) / 6
    s = 6 / (6 + 60)
    assert row["centre"] == pytest.approx(round(s * mean6 + (1 - s) * 1.5, 4))
    assert rule["centre_no_window"] == base["centre"]
    # CONFIDENCE's gates and the display read all ten
    assert row["sample_size"] == base["sample_size"] == 10
    for key in ("sample_mean", "sample_sd", "sample_frequency"):
        assert row[key] == base[key], key
    raw = [float(v) for v in a]
    assert gate_values(row, raw) == gate_values(base, raw) == raw


def test_a_window_past_the_sample_needs_the_widened_samples() -> None:
    samples = _side_samples("cards_points_for", [2.0] * 10, [3.0] * 10)
    base_l = {"cards_points_for": {"17": {"mean": 2.5}}}
    offer = _side_offer("cards_points_for", 1.5)
    assert (_side_rows(samples, offer, swin.load(), base_l)
            == _side_rows(samples, offer, None, base_l))


def _replay_centre(newest_last: list[float], cell: swin.WindowCell,
                   prior: float, rated: float | None) -> float:
    """trends_football analyze.py, written out: wmean (the newest n columns,
    rank n-1..0 oldest to newest, weight 0.5^(rank / h) or 1), Kish n_eff,
    Market.centre (s = n_eff / (n_eff + K), the sample floored at 0.05, W x
    rating + (1 - W) x sample on a rated row)."""
    cols = newest_last[-cell.n:]
    ranks = list(range(len(cols) - 1, -1, -1))
    w = [1.0 if cell.half_life is None else 0.5 ** (r / cell.half_life)
         for r in ranks]
    sw, sw2 = sum(w), sum(x * x for x in w)
    mean = sum(wi * v for wi, v in zip(w, cols, strict=True)) / sw
    neff = sw * sw / sw2
    s = neff / (neff + cell.k)
    sample = max(s * mean + (1 - s) * prior, 0.05)
    if rated is None or cell.w is None:
        return sample
    return cell.w * rated + (1 - cell.w) * sample


@pytest.mark.parametrize("family", sorted(swin.load().families))
def test_each_installed_recipe_computes_what_the_replay_computed(family: str) -> None:
    cell = swin.load().cell(family)
    assert cell is not None
    newest_first = [float((7 * i + 3) % 11) / 2 for i in range(40)]
    base = obs(newest_first[:10], 1000, NEWEST)
    older = obs(newest_first[10:], 1010, NEWEST - timedelta(days=70))
    window_side = swin.merge_side(base, older, cell.n)
    assert [o.value for o in window_side] == newest_first[:cell.n]
    wm = swin.pooled_mean([window_side], cell)
    assert wm is not None
    prior, rated = 2.25, 3.0
    centre, _, _, got_rated = sample_centre(
        fixture=make_fixture(), market=family, subject="Arsenal",
        n=wm.n_eff, mean=wm.mean, own_sides=[], own_events=set(), own_teams=[],
        baselines={family: {"17": {"mean": prior}}}, day_obs=None,
        football=_Rated(), tennis_tiers=None, engine_constants={},
        k_centre=15.0, per_market_k_on=False, window=cell)
    assert got_rated == (rated, "rated")
    assert centre == pytest.approx(
        _replay_centre(newest_first[::-1], cell, prior, rated), rel=1e-12)


def test_the_rows_fed_by_a_window_row_read_its_newest_ten_centre() -> None:
    # epochs.FOOTBALL_PLAYER_SHARE: a footballer's shots centre is his share
    # of his side's shots_for centre - the window is measured on the team
    # row only, so the player row keeps reading the newest-ten team centre
    from tests.sofa.test_player_share import TABLE, _over
    from tests.sofa.test_player_share import _rows as share_rows
    window = swin.SampleWindow(
        {"shots_for": swin.WindowCell("shots_for", 10, 3.0, 40.0, 0.9)})
    off, _ = share_rows(player_share=TABLE)
    on, _ = share_rows(player_share=TABLE, sample_window=window)
    team_off, team_on = _over(off, "shots_for"), _over(on, "shots_for")
    rule = team_on["sample_window_rule"]
    assert isinstance(rule, dict) and rule["family"] == "shots_for"
    assert team_on["centre"] != team_off["centre"]
    assert rule["centre_no_window"] == team_off["centre"]
    player_off, player_on = (_over(off, "player_shots_for"),
                             _over(on, "player_shots_for"))
    assert "sample_window_rule" not in player_on
    assert player_on == player_off


def test_the_derived_joints_read_the_marginal_centre_of_the_newest_ten() -> None:
    # a joint (both_over_* / most_* / handicap_*) priced from its sides'
    # marginal rows keeps the newest-ten centre: the window is measured on
    # the side's own count, not on the joints built from it
    from tests.sofa.test_audit_2026_10_13_b3 import (
        BASELINES as JB,
    )
    from tests.sofa.test_audit_2026_10_13_b3 import (
        _derived,
        _offer,
        _samples_for,
    )
    window = swin.SampleWindow(
        {"corners_for": swin.WindowCell("corners_for", 10, 3.0, 40.0, None)})

    def rows(w: swin.SampleWindow | None) -> list[Any]:
        out, _ = process_fixture(
            make_fixture(), _samples_for(), _offer(True), baselines=JB,
            reliability={}, engine_constants={}, vetoes=[], config=SofaConfig(),
            stats_only=True, marginal_centres_on=True, sample_window=w)
        return out

    off, on = rows(None), rows(window)
    marg_off = {(r.subject, r.direction): r for r in off if r.market == "corners_for"}
    marg_on = {(r.subject, r.direction): r for r in on if r.market == "corners_for"}
    assert marg_on and all(r.sample_window_rule for r in marg_on.values())
    assert all(marg_on[k].centre != marg_off[k].centre for k in marg_off)
    d_off, d_on = _derived(off), _derived(on)
    assert d_off and set(d_on) == set(d_off)
    for k, row in d_off.items():
        assert json.dumps(sheet_row_json(d_on[k]), sort_keys=True) == json.dumps(
            sheet_row_json(row), sort_keys=True), k
