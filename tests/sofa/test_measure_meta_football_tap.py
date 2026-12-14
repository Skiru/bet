"""Offline tests of the metadata study's football tape helpers
(scripts/sofa/measure_meta_football_tap.py, prereg 2026-12-14 s.6 / s.14 Q2)."""

from __future__ import annotations

import math

import pytest

from scripts.sofa import measure_meta_football_tap as tap


def test_tap_markets_cover_the_track_a_families_and_q2_additions() -> None:
    from scripts.sofa import measure_track_a_residuals as mta
    markets = set(tap.tap_markets())
    assert set(mta.FAMILIES) <= markets
    for m in ("corners_total", "shots_total", "shots_on_target_total",
              "cards_points_total", "goals_for", "goals_total", "saves_for",
              "saves_total", "tackles_for", "tackles_total",
              "corners_2h_for", "shots_2h_total"):
        assert m in markets
    assert len(markets) == len(tap.tap_markets())


def test_argv_has_exactly_track_a_flags() -> None:
    ref = ["calibrate_from_cache.py", "--db-path", "/live/sofa.db",
           "--no-write"]
    argv = tap.build_argv("/frozen/sofa.db", ["corners_for"], "2026-03-02",
                          "2026-03-07")
    from scripts.sofa import measure_track_a_residuals as mta
    ref = [*ref, *mta.LIVE_FLAGS, "--markets", "a,b", "--derived",
           "corners,shots_on_target,shots,fouls,offsides", "--from",
           "2025-12-01", "--to", "2026-12-09"]
    assert tap.flag_differences(argv, ref) == []
    assert tap.flag_differences([*argv, "--venue-prior"], ref) != []
    dropped = [a for a in argv if a != "--referee"]
    assert any("--referee" in d for d in tap.flag_differences(dropped, ref))


def test_side_of() -> None:
    assert tap.side_of("", 1, 2) == "total"
    assert tap.side_of("1", 1, 2) == "home"
    assert tap.side_of("2", 1, 2) == "away"
    with pytest.raises(ValueError):
        tap.side_of("3", 1, 2)


def test_window_end_refused() -> None:
    tap.check_window(tap.WINDOW_END_TS - 1)
    with pytest.raises(ValueError):
        tap.check_window(tap.WINDOW_END_TS)


def test_tape_columns_and_window_guard() -> None:
    t = tap.Tape(["corners_for", "corners_total"])
    kw = dict(ev=10, ts=1_700_000_000, comp=17, home_id=1, away_id=2,
              market="corners_for", side="home", book="plain", rated=True,
              n=10, mean=5.0, var=4.0, pre_centre=5.1, centre=5.3,
              win_neff=math.nan, alpha=0.01, actual=6.0)
    t.add(**kw)  # type: ignore[arg-type]
    t.add(**{**kw, "market": "corners_total", "side": "total",  # type: ignore[arg-type]
             "book": "table", "rated": False})
    cols = t.columns()
    assert len(t) == 2
    assert list(cols["market"]) == [0, 1]
    assert list(cols["side"]) == [0, 2]
    assert list(cols["book"]) == [0, 1]
    assert list(cols["rated"]) == [1, 0]
    assert cols["centre"][0] == 5.3
    assert list(t.y) == [6.0, 6.0]
    with pytest.raises(ValueError):
        t.add(**{**kw, "ts": tap.WINDOW_END_TS})  # type: ignore[arg-type]


def test_dedup_report() -> None:
    keys = [(1, "m", "home"), (1, "m", "home"), (2, "m", "home"),
            (2, "m", "home"), (3, "m", "away")]
    rep = tap.dedup_report(keys, [1.0, 1.0, 2.0, 2.5, 3.0])
    assert rep == {"keys": 3, "repeated_keys": 2,
                   "repeated_keys_differing": 1}


def test_compare_centres() -> None:
    ref = {(1, "m", "home"): [1.0, 1.0], (2, "m", "home"): [2.0, 2.2],
           (3, "m", "away"): [3.0], (4, "m", "away"): [4.0]}
    got = {(1, "m", "home"): [1.0, 1.0], (2, "m", "home"): [2.2, 2.0],
           (3, "m", "away"): [3.5, 3.5], (5, "m", "away"): [5.0]}
    out = tap.compare_centres(ref, got)
    assert out["keys_common"] == 3
    assert out["keys_only_reference"] == 1
    assert out["keys_only_tape"] == 1
    assert out["keys_count_mismatch"] == 1
    assert out["centres_compared"] == 4
    assert out["max_abs_diff"] == pytest.approx(0.0)
    assert out["n_differing"] == 0
    got[(2, "m", "home")] = [2.0, 2.3]
    out = tap.compare_centres(ref, got)
    assert out["n_differing"] == 1
    assert out["max_abs_diff"] == pytest.approx(0.1)
    assert out["share_differing"] == pytest.approx(0.25)


# ---------------------------------------------------------------- Q1 helpers


def _stats(home: dict[str, tuple[float, float | None]]) -> dict[str, object]:
    """/statistics with an ALL period: key -> (homeValue, homeTotal)."""
    items = []
    for key, (value, total) in home.items():
        item: dict[str, object] = {"key": key, "homeValue": value,
                                   "awayValue": 0}
        if total is not None:
            item["homeTotal"] = total
            item["awayTotal"] = 0
        items.append(item)
    return {"statistics": [{"period": "ALL",
                            "groups": [{"statisticsItems": items}]}]}


def test_team_figures_value_and_total() -> None:
    figs = tap.team_figures(_stats({"accurateCross": (3, 12),
                                    "fouls": (11, None)}), True)
    assert figs[("accurateCross", "total")] == 12.0
    assert figs[("accurateCross", "value")] == 3.0
    assert figs[("fouls", "value")] == 11.0
    assert ("fouls", "total") not in figs
    assert tap.team_figures(_stats({"fouls": (11, None)}), False)[
        ("fouls", "value")] == 0.0


def test_zero_fill_only_where_the_sum_closes() -> None:
    a = [{"minutesPlayed": 90, "totalCross": 5, "fouls": 2},
         {"minutesPlayed": 90, "fouls": 1},
         {"minutesPlayed": 30}]
    figs = tap.team_figures(_stats({"accurateCross": (1, 5),
                                    "fouls": (4, None)}), True)
    closed = tap.closed_keys(a, figs)
    assert "totalCross" in closed          # 5 == 5
    assert "fouls" not in closed           # 3 != 4
    assert "saves" not in closed           # no team figure
    assert tap.player_value(a[1], "totalCross", True, True) == 0.0
    assert math.isnan(tap.player_value(a[2], "fouls", True, False))
    assert tap.player_value(a[0], "fouls", True, False) == 2.0
    assert math.isnan(tap.player_value({}, "totalCross", False, True))
    assert tap.closed_keys([], figs) == frozenset()


def test_was_fouled_opponent_bound() -> None:
    a = [{"minutesPlayed": 90, "wasFouled": 3}, {"minutesPlayed": 90}]
    assert tap.was_fouled_closed(a, 5.0)        # shortfall 2
    assert not tap.was_fouled_closed(a, 2.0)    # above the opponent's fouls
    assert not tap.was_fouled_closed(a, 9.0)    # shortfall 6 > 4
    assert not tap.was_fouled_closed([{"minutesPlayed": 90}], 3.0)
    assert not tap.was_fouled_closed(a, None)


def _inc(pid: int | None, cls: str, t: int, **kw: object) -> dict[str, object]:
    out: dict[str, object] = {"incidentType": "card", "incidentClass": cls,
                              "time": t, "isHome": True, **kw}
    if pid is not None:
        out["player"] = {"id": pid}
    return out


def test_player_cards_prices_as_production() -> None:
    lineups = {"home": {"players": [
        {"player": {"id": 1}, "substitute": False,
         "statistics": {"minutesPlayed": 90}},
        {"player": {"id": 2}, "substitute": False,
         "statistics": {"minutesPlayed": 90}},
        {"player": {"id": 3}, "substitute": True, "statistics": {}}]}}
    incidents = {"incidents": [
        _inc(1, "yellow", 20), _inc(1, "yellowRed", 70),
        _inc(2, "red", 95), _inc(2, "yellow", 10, rescinded=True),
        _inc(3, "yellow", -5),
        {"incidentType": "substitution", "playerIn": {"id": 9},
         "playerOut": {"id": 8}, "time": 60},
        {"incidentType": "card", "incidentClass": "yellow", "time": -5,
         "manager": {"id": 77}},
        _inc(None, "yellow", 30)]}
    cards, unmatched = tap.player_cards(incidents, lineups)
    assert unmatched == 1
    assert cards[1]["card_points"] == 3.0            # 1 + (3 - 1)
    assert cards[1]["card_points_1h"] == 1.0
    assert cards[1]["card_points_2h"] == 2.0
    assert cards[1]["card_yellow"] == 1.0 and cards[1]["card_yellowred"] == 1.0
    assert cards[2]["card_points"] == 2.0 and cards[2]["card_points_et"] == 2.0
    assert cards[2]["card_yellow"] == 0.0            # rescinded
    assert cards[3]["card_bench"] == 1.0             # unused substitute
    assert cards[3]["card_points"] == 0.0
    assert cards[3]["card_points_all"] == 1.0
    assert 77 not in cards
    assert tap.player_cards(None, lineups) == ({}, 0)


def test_missing_rows_and_suspension() -> None:
    side = {"missingPlayers": [
        {"player": {"id": 5, "position": "M"}, "type": "missing",
         "reason": 11, "description": "Yellow card accumulation"},
        {"player": {"id": 6}, "type": "doubtful", "reason": 13},
        {"player": {"id": 7}, "type": "missing", "reason": 1}]}
    rows = tap.missing_rows(side)
    assert [r["player_id"] for r in rows] == [5, 6, 7]
    assert [r["suspension"] for r in rows] == [True, False, False]
    assert rows[0]["position"] == "M"
    assert tap.missing_rows({}) == []


def test_side_records_thin_tackles_and_cards_gap() -> None:
    lineups = {"home": {"formation": "4-4-2", "players": [
        {"player": {"id": 1, "position": "D"}, "substitute": False,
         "statistics": {"minutesPlayed": 90, "totalTackle": 2}},
        {"player": {"id": 2, "position": "F"}, "substitute": True,
         "statistics": {}}],
        "missingPlayers": []}}
    stats = _stats({"totalTackle": (2, None)})    # no wonTacklePercent
    prow, srow = tap.side_records(10, True, 100, lineups, stats, None)
    assert srow["thin_tackles"] and srow["n_starters"] == 1
    assert srow["has_missing_key"] and srow["n_appeared"] == 1
    assert math.isnan(prow[0]["totalTackle"])        # thin feed: a gap
    assert math.isnan(prow[0]["card_points"])        # no card record
    assert not prow[1]["appeared"] and math.isnan(prow[1]["minutes"])
    stats = _stats({"totalTackle": (2, None), "wonTacklePercent": (50, None)})
    prow, srow = tap.side_records(10, True, 100, lineups, stats, {})
    assert prow[0]["totalTackle"] == 2.0 and srow["closed_totalTackle"]
    assert prow[0]["card_points"] == 0.0             # record, no card


def test_to_columns() -> None:
    cols = tap.to_columns([{"a": 1, "b": 1.5, "c": "x", "d": True},
                           {"a": 2, "b": math.nan, "c": "y", "d": False}])
    assert cols["a"].dtype.kind == "i" and cols["b"].dtype.kind == "f"
    assert cols["c"].dtype.kind == "O" and cols["d"].dtype.kind == "b"
    assert tap.to_columns([]) == {}
