"""The "Rynki statystyczne" section (operator 2026-11-29): bet.sofa.stat_section
- families, the frozen band / gap, the control group, the append-only record,
the epoch switch, the HTML tab and its evidence, read_set --stat-section, and
that the coupon is untouched (display only). Pre-registration:
docs/sofa/evidence/sekcja_statystyczna_prereg_2026-11-29.md."""

from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Any

import pytest

from bet.sofa import coupon_html as ch
from bet.sofa import epochs, priced_rows
from bet.sofa import stat_section as ss
from bet.sofa import stat_section_view as sv
from scripts.sofa import measure_stat_section as ms
from scripts.sofa import read_set as rs

UTC = datetime.UTC
AT = datetime.datetime(2026, 11, 30, 9, 0, tzinfo=UTC)


def test_rule_is_frozen() -> None:
    assert (ss.MIN_ODDS, ss.MAX_ODDS, ss.MIN_GAP) == (1.60, 2.60, 0.05)
    assert ss.FAMILIES == ("cards", "corners", "shots", "fouls")
    assert ss.RULE == "stat_section_v1"


@pytest.mark.parametrize("market,fam", [
    ("cards_points_total", "cards"), ("cards_points_1h_for", "cards"),
    ("most_cards_points", "cards"), ("both_over_cards_points", "cards"),
    ("handicap_cards_points_2h", "cards"), ("corners_for", "corners"),
    ("most_corners_1h", "corners"), ("handicap_corners", "corners"),
    ("shots_total", "shots"), ("shots_on_target_1h_for", "shots"),
    ("both_over_shots_on_target", "shots"), ("fouls_total", "fouls"),
    ("both_over_fouls", "fouls"),
    ("goals_total", None), ("player_shots_for", None),
    ("player_fouls_for", None), ("saves_total", None), ("offsides_for", None),
    ("result_1x2", None), ("throw_ins_total", None), ("", None), (None, None),
])
def test_family(market: str | None, fam: str | None) -> None:
    assert ss.family(market) == fam


def test_groups() -> None:
    # 1/2.0 = 0.50: gap 0.051 section, 0.05 exactly neither, 0 control
    assert ss.group_of(2.0, 0.551, "corners_total") == "section"
    assert ss.group_of(2.0, 0.55, "corners_total") is None
    assert ss.group_of(2.0, 0.50, "corners_total") == "control"
    assert ss.group_of(2.0, 0.40, "corners_total") == "control"
    assert ss.group_of(1.59, 0.90, "corners_total") is None   # below the band
    assert ss.group_of(2.61, 0.90, "corners_total") is None   # above it
    assert ss.group_of(1.60, 0.90, "corners_total") == "section"
    assert ss.group_of(2.60, 0.90, "corners_total") == "section"
    assert ss.group_of(2.0, 0.90, "goals_total") is None      # not a family
    assert ss.group_of(None, 0.9, "corners_total") is None


def refusal_doc(rows: list[tuple[Any, ...]], ko: str = "2026-11-30T15:00:00Z"
                ) -> dict[str, Any]:
    rec = priced_rows.RefusalRecord()
    ev = rec.event((1,), {"sport": "football", "sofascore_event_id": 1,
                          "superbet_event_id": "9", "match": "A - B",
                          "competition": "L", "kickoff_utc": ko})
    for market, subject, line, direction, odds, p, reason in rows:
        rec.start(ev, market, None, None, subject, line, direction, odds, p)
        if reason is None:
            rec.passed()
        else:
            rec.refuse(reason)
    return rec.doc("2026-11-30", "2026-11-30T09:00:00Z", "test")


ROWS = [
    ("corners_total", "", 9.5, "UNDER", 2.0, 0.60, "BELOW_CONFIDENCE_FLOOR"),
    ("corners_total", "", 10.5, "UNDER", 1.70, 0.50, "BELOW_CONFIDENCE_FLOOR"),
    ("goals_total", "", 2.5, "OVER", 2.0, 0.70, "BELOW_CONFIDENCE_FLOOR"),
    ("shots_total", "", 25.5, "UNDER", 2.0, 0.70, "KICKED_OFF"),
    ("fouls_total", "", 22.5, "OVER", 2.0, 0.70, "STALE_PRICE"),
    ("cards_points_total", "", 4.5, "UNDER", 1.80, 0.70, None),
]


def test_qualifying_excludes_reasons_families_and_started() -> None:
    doc = refusal_doc(ROWS)
    got = ss.qualifying(priced_rows.rows_as_dicts(doc), AT)
    keys = {(r["market"], r["line"], r["group"]) for r in got}
    assert keys == {("corners_total", 9.5, "section"),
                    ("corners_total", 10.5, "control"),
                    ("cards_points_total", 4.5, "section")}
    later = datetime.datetime(2026, 11, 30, 15, 0, tzinfo=UTC)
    assert ss.qualifying(priced_rows.rows_as_dicts(doc), later) == []


def test_record_is_append_only_and_keeps_first_snapshot(tmp_path: Path) -> None:
    run = tmp_path / "2026-11-30"
    run.mkdir()
    (run / priced_rows.FILE).write_text(json.dumps(refusal_doc(ROWS)))
    first = ss.record(run, "2026-11-30", AT)
    assert first is not None
    sec = {r["key"]: r for r in ss.shown(first)}
    assert set(sec) == {"1|corners_total||9.5|UNDER", "1|cards_points_total||4.5|UNDER"}
    # the next build: corners at a shorter price (no longer qualifies), cards
    # re-priced - first snapshot kept, odds_now shown
    moved = [("corners_total", "", 9.5, "UNDER", 1.55, 0.60, "BELOW_CONFIDENCE_FLOOR"),
             ("cards_points_total", "", 4.5, "UNDER", 1.75, 0.70, None)]
    (run / priced_rows.FILE).write_text(json.dumps(refusal_doc(moved)))
    second = ss.record(run, "2026-11-30", AT + datetime.timedelta(hours=2))
    assert second is not None
    sec2 = {r["key"]: r for r in ss.shown(second)}
    corners = sec2["1|corners_total||9.5|UNDER"]
    cards = sec2["1|cards_points_total||4.5|UNDER"]
    assert corners["still"] is False and corners["odds"] == 2.0
    assert cards["still"] is True and cards["odds"] == 1.80
    assert cards["odds_now"] == 1.75
    assert cards["first_seen_utc"] == "2026-11-30T09:00:00Z"
    # the control row dropped out too and stays listed
    assert any(r["group"] == "control" for r in second["rows"])
    assert second["frozen"] == {"min_odds": 1.6, "max_odds": 2.6, "min_gap": 0.05,
                                "families": list(ss.FAMILIES)}


def test_record_without_refusals_is_none(tmp_path: Path) -> None:
    assert ss.record(tmp_path, "2026-11-30", AT) is None


def test_switch_from_next_day() -> None:
    assert epochs.STAT_SECTION_FROM_UTC == datetime.datetime(2026, 11, 30, tzinfo=UTC)
    assert epochs.stat_section("2026-11-30", AT) is True
    assert epochs.stat_section("2026-11-29", AT) is False
    assert epochs.stat_section("2026-11-30", datetime.datetime(
        2026, 11, 29, 23, 59, tzinfo=UTC)) is False


def test_switch_off_from_2026_12_12() -> None:
    """T-STAT-SECTION-FORWARD NOT_PASSED: the section stops on 12-12 00:00Z,
    by the day and the build clock; earlier days keep it on a rebuild."""
    late = datetime.datetime(2026, 12, 12, 6, 0, tzinfo=UTC)
    assert epochs.STAT_SECTION_UNTIL_UTC == datetime.datetime(2026, 12, 12, tzinfo=UTC)
    assert epochs.stat_section("2026-12-12", late) is False
    assert epochs.stat_section("2026-12-13", late) is False
    assert epochs.stat_section("2026-12-11", late) is True
    assert epochs.stat_section("2026-12-12", datetime.datetime(
        2026, 12, 11, 23, 59, tzinfo=UTC)) is True


def test_caption_says_no_edge() -> None:
    text = ss.caption()
    assert "Przewagi nad ceną nie ma" in text and "-3.2%" in text
    assert "po podatku" in text


def test_referee_text() -> None:
    assert sv.referee_text(None).startswith("sędzia: nieznany")
    got = sv.referee_text({"referee": {"name": "X", "games": 10, "yellow_cards": 40,
                                       "red_cards": 1, "yellow_red_cards": 1}})
    assert got == "sędzia X: 4.00 żółtej i 0.20 czerwonej na mecz (kariera, 10 meczów)"


def test_h2h_text_reads_the_leg_metric() -> None:
    leg = {"market": "cards_points_total", "subject": "", "line": 4.5,
           "direction": "UNDER"}
    dos = {"head_to_head": [{"metrics": {"cards_points_total": 3}},
                            {"metrics": {"cards_points_total": 6}}]}
    assert sv.h2h_text(dos, leg) == "h2h cards_points_total: 3, 6 (1/2 poniżej 4.5)"
    assert sv.h2h_text(None, leg) == "h2h: brak dossier meczu"
    joint = {"market": "both_over_cards_points", "subject": "", "line": 1.5,
             "direction": "OVER"}
    dos2 = {"head_to_head": [{"metrics": {"cards_points_for": [2, 3]}},
                             {"metrics": {"cards_points_for": [1, 4]}}]}
    # SETTLE grades the joint on min(own, rival)
    assert sv.h2h_text(dos2, joint) == "h2h cards_points_for: 2, 1 (1/2 powyżej 1.5)"


def test_view_and_page(tmp_path: Path) -> None:
    run = tmp_path / "2026-11-30"
    run.mkdir()
    (run / priced_rows.FILE).write_text(json.dumps(refusal_doc(ROWS)))
    (run / "02_fixtures.json").write_text(json.dumps([{
        "sofascore_event_id": 1, "referee": {"name": "R", "games": 2,
                                             "yellow_cards": 8}}]))
    (run / "reads.json").write_text(json.dumps([{
        "sofascore_event_id": 1, "market": "cards_points_total", "subject": "",
        "line": 4.5, "direction": "UNDER", "verdict": "KEEP", "author": "analyst",
        "reason": "sędzia surowy, ale derby bez stawki"}]))
    doc = ss.record(run, "2026-11-30", AT)
    view = sv.build(run, doc, db_path=tmp_path / "absent.db")
    assert view is not None
    rows = {r["key"]: r for r in view["rows"]}
    cards = rows["1|cards_points_total||4.5|UNDER"]
    assert cards["referee"].startswith("sędzia R: 4.00")
    assert cards["notes"][0]["verdict"] == "KEEP"
    assert rows["1|corners_total||9.5|UNDER"]["referee"] == ""
    assert all(r["key"] != "1|corners_total||10.5|UNDER" for r in view["rows"])
    html = ch.render_html("2026-11-30", {"rows": [], "builders": [], "meta": {}},
                          None, view)
    # no tab: the section's legs are drawn inside their match's block
    assert 'id="seconly"' in html and "sędzia surowy" in html
    assert 'id="tabS"' not in html and 'id="paneS"' not in html
    assert "__STAT__" not in html
    empty = ch.render_html("2026-11-30", {"rows": [], "builders": [], "meta": {}})
    assert '<script id="stat" type="application/json">null</script>' in empty


def test_read_set_stat_section(tmp_path: Path) -> None:
    run = tmp_path / "2026-11-30"
    run.mkdir()
    (run / priced_rows.FILE).write_text(json.dumps(refusal_doc(ROWS)))
    ss.record(run, "2026-11-30", AT)
    got = rs.stat_section_set(run, AT)
    legs = got["football"]
    assert [x["market"] for x in legs] == ["cards_points_total", "corners_total"] or \
        [x["market"] for x in legs] == ["corners_total", "cards_points_total"]
    assert all(x["in_set"] == "stat_section" and x["group_key"] == "sofa:1"
               for x in legs)
    for k in rs.READ_KEY_FIELDS:
        assert all(k in x for x in legs)
    # within MIN_MINUTES_TO_KICKOFF of the start: nothing to read
    late = datetime.datetime(2026, 11, 30, 14, 55, tzinfo=UTC)
    assert rs.stat_section_set(run, late) == {}


def test_forward_first_matches_and_paired() -> None:
    def row(eid: int, group: str, win: bool, ko: str, day: str = "2026-11-30"
            ) -> dict[str, Any]:
        return {"run_date": day, "event": eid, "market": "corners_total",
                "family": "corners", "p": 0.6, "odds": 2.0, "win": win,
                "group": group, "kickoff": ko}
    rows = [row(1, "section", True, "a"), row(2, "section", False, "b"),
            row(3, "section", True, "c"), row(9, "control", False, "a")]
    kept = ms.first_matches(rows, 2)
    assert {(r["event"], r["group"]) for r in kept} == {
        (1, "section"), (2, "section"), (9, "control")}
    s = ms.summary([r for r in kept if r["group"] == "section"], 50)
    assert s["legs"] == 2 and s["roi_pct"] == 0.0
    assert s["roi_after_tax_pct"] == round(100 * ((0.88 * 2 - 1) - 1) / 2, 2)
    d = ms.paired([r for r in kept if r["group"] == "section"],
                  [r for r in kept if r["group"] == "control"], 50)
    assert d["diff_pp"] == 50.0


def test_coupon_assembly_hook_writes_only_the_record(tmp_path: Path,
                                                     capsys: Any) -> None:
    from scripts.sofa.build_coupon import record_stat_section
    run = tmp_path / "2026-11-30"
    run.mkdir()
    (run / priced_rows.FILE).write_text(json.dumps(refusal_doc(ROWS)))
    before = {p.name for p in run.iterdir()}
    assert record_stat_section(run, "2026-11-30", AT, {}) == 2
    assert {p.name for p in run.iterdir()} - before == {ss.FILE}
    # off before the switch: nothing written
    run2 = tmp_path / "2026-11-29"
    run2.mkdir()
    (run2 / priced_rows.FILE).write_text(json.dumps(refusal_doc(ROWS)))
    assert record_stat_section(run2, "2026-11-29", AT, {}) is None
    assert not (run2 / ss.FILE).exists()
    # no refusal record: a WARN, never a failure
    run3 = tmp_path / "2026-12-01"
    run3.mkdir()
    assert record_stat_section(run3, "2026-12-01", AT, {}) is None
    assert "WARN stat_section" in capsys.readouterr().err
