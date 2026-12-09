"""epochs.READ_REMOVALS_ANNOTATE (harness audit 2026-12-01, operator 12-01):
only a read / veto resting on an artifact defect removes a leg; a judgement
WATCH / NO_BET (a web fact, RYNEK:, KRECZ:, a CONTEXT veto) stays on the
printed leg as `read_flag` - shown, graded with the coupon, measured by
T-READ-FLAG-FORWARD. Retro 10-27..11-30: the analysts' judgement removals
realised ROI +9.2% [+0.7, +18.2] (85 legs) against -4.7% of the kept legs."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from bet.sofa import coupon_sports as cs
from bet.sofa import epochs
from bet.sofa.contracts import LegRead, Veto
from bet.sofa.veto import (
    defect_sourced,
    read_flag,
    read_refusal,
    split_vetoes,
)
from scripts.sofa import audit_ledger

WEB = "[WEB: x.pl, publ. 2026-12-02, fetched] kontuzja bramkarza"
DEFECT = "DEFEKT: 03_samples goals_total - mecze innej drużyny o tej nazwie"


def read(reason: str, verdict: str = "WATCH", author: str = "analyst",
         eid: int = 1) -> LegRead:
    return LegRead(sofascore_event_id=eid, market="goals_total", subject="",
                   line=1.5, direction="OVER", verdict=verdict,  # type: ignore[arg-type]
                   author=author, reason=reason)  # type: ignore[arg-type]


def veto(reason_class: str, reason: str) -> Veto:
    return Veto(sofascore_event_id=1, market=None, subject=None, line=None,
                direction=None, reason_class=reason_class,  # type: ignore[arg-type]
                reason=reason)


def test_the_switch_reads_the_day_and_the_build_clock() -> None:
    assert epochs.READ_REMOVALS_ANNOTATE_FROM_UTC == datetime(2026, 12, 2, tzinfo=UTC)
    on = datetime(2026, 12, 2, 0, 0, tzinfo=UTC)
    assert epochs.read_removals_annotate("2026-12-02", on)
    assert not epochs.read_removals_annotate("2026-12-01", on)
    assert not epochs.read_removals_annotate(
        "2026-12-02", datetime(2026, 12, 1, 23, 59, tzinfo=UTC))


def test_only_a_real_defect_tag_is_a_defect() -> None:
    assert defect_sourced(DEFECT)
    assert defect_sourced("DEFEKT : tożsamość - zły zawodnik")
    assert not defect_sourced(WEB)
    assert not defect_sourced("RYNEK: dośrodkowania: 2/10, próg 0.25")
    # a bare word in a narrative is no tag (33 KEEP reasons 10-13..11-30)
    assert not defect_sourced("DEFEKT ratingu zaniża ESMTK")
    # rest / form / h2h / rating "defects" never removed (report_check)
    assert not defect_sourced("DEFEKT: dossier rest_days=1.0, 2. noc")
    assert not defect_sourced("DEFEKT: 05_sheet FOOTBALL_RATING strength gap")
    # a best-of series is a format, not a streak
    assert defect_sourced("DEFEKT: dossier best_of null - seria może być Bo1")
    # the whole rest is read, as the merge reads it (review 12-01: a short
    # tag before ";" must not carry a rating judgement)
    assert not defect_sourced("DEFEKT: dossier lineups - rezerwy po obu "
                              "stronach; rating siły z pierwszych składów")
    assert defect_sourced("DEFEKT PRÓBKI: 4 mecze Copa Uruguay w próbce")


def test_the_merge_and_the_coupon_read_one_defect_rule() -> None:
    from bet.sofa import report_check

    for reason in (DEFECT, "DEFEKT: dossier rest_days=1.0", WEB,
                   "DEFEKT: x; rating siły", "DEFEKT PRÓBKI: puchar"):
        dated = "[WEB" in reason
        assert report_check.fact_sourced(reason) == (defect_sourced(reason) or dated)


def test_a_judgement_read_annotates_and_a_defect_read_removes() -> None:
    judged, broken = [read(WEB)], [read(DEFECT, "NO_BET", "verifier")]
    assert read_refusal(judged) == "WATCHED"  # off the switch, as before
    assert read_refusal(judged, annotate=True) is None
    assert read_flag(judged, True) == "WATCHED"
    assert read_flag(judged, False) is None
    assert read_refusal(broken, annotate=True) == "READ_NO_BET"
    assert read_flag(broken, True) is None
    # a defect read removes the leg whatever else rides on it
    both = [read(WEB, "NO_BET"), read(DEFECT)]
    assert read_refusal(both, annotate=True) == "WATCHED"
    assert read_flag(both, True) is None
    assert read_flag([read("forma 5/5", "KEEP")], True) is None


def test_a_judgement_veto_becomes_a_no_bet_read() -> None:
    vs = [veto("CONTEXT", WEB), veto("SAMPLE_UNINFORMATIVE", "próbka z innej ligi"),
          veto("CONTEXT", DEFECT), veto("OTHER", "pogoda")]
    assert split_vetoes(vs, False) == (vs, [])
    removing, as_reads = split_vetoes(vs, True)
    assert removing == [vs[1], vs[2]]
    assert [(r.verdict, r.author, r.reason) for r in as_reads] == [
        ("NO_BET", "analyst", f"WETO CONTEXT: {WEB}"),
        ("NO_BET", "analyst", "WETO OTHER: pogoda")]
    assert read_flag(as_reads[:1], True) == "READ_NO_BET"


def sport_leg() -> dict[str, Any]:
    return {"sport": "hockey", "sofascore_event_id": 1, "market": "total",
            "period": None, "subject": "", "line": 5.5, "direction": "OVER"}


def sport_read(reason: str, author: str = "analyst") -> LegRead:
    return LegRead(sofascore_event_id=1, market="total", subject=None, line=5.5,
                   direction="OVER", verdict="WATCH", author=author,  # type: ignore[arg-type]
                   reason=reason)


def test_a_sport_leg_keeps_a_judgement_read_as_its_flag() -> None:
    norm = sport_leg()
    kept, removed, _ = cs.apply_reads([norm], [], [sport_read(WEB)], True)
    assert removed == [] and kept[0]["read_flag"] == "WATCHED"
    assert kept[0]["reads"][0]["reason"] == WEB
    kept, removed, _ = cs.apply_reads([norm], [], [sport_read(WEB)])
    assert kept == [] and removed[0]["refusal"] == "WATCHED"
    # removed by the defect read: its author, not the judgement read's
    reads = [sport_read(WEB), sport_read(DEFECT, "verifier")]
    kept, removed, _ = cs.apply_reads([norm], [], reads, True)
    assert kept == [] and removed[0]["reason"] == "verifier"


def test_the_ledger_opens_an_epoch_on_12_02() -> None:
    assert audit_ledger.EPOCH_GROUPS[-6] == "od 12-02"
    assert audit_ledger.READ_ANNOTATE_EPOCH_FROM_DATE == "2026-12-02"
    assert epochs.READ_REMOVALS_ANNOTATE_FROM_UTC is not None
    assert epochs.READ_REMOVALS_ANNOTATE_FROM_UTC.strftime("%Y-%m-%d") == (
        audit_ledger.READ_ANNOTATE_EPOCH_FROM_DATE)
    group = audit_ledger.epoch_group
    assert group({"date": "2026-12-01", "epoch": "stats_only"}) == "od 11-22"
    assert group({"date": "2026-12-02", "epoch": "stats_only"}) == "od 12-02"


def test_confidence_keeps_a_judged_leg_with_its_flag(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.sofa import test_stats_only_confidence as t

    monkeypatch.setattr(epochs, "READ_REMOVALS_ANNOTATE_FROM_UTC",
                        datetime(2026, 10, 7, tzinfo=UTC))
    p = 0.75
    odds = round(0.95 / t._conf(p), 2)
    ko = {**t.KO, 3: "2026-10-07T19:00:00Z"}
    runs = t._day(tmp_path, [t._row(e, p, odds, 0.70) for e in (1, 2, 3)], ko,
                  {e: (odds, t._under(odds)) for e in (1, 2, 3)})
    (runs / t.DAY / "reads.json").write_text(json.dumps([
        {**r.model_dump(), "market": "goals_total"} for r in (
            read(WEB, eid=1), read(DEFECT, "NO_BET", "verifier", eid=2))]))
    (runs / t.DAY / "vetoes.json").write_text(json.dumps([
        {"sofascore_event_id": 3, "market": None, "subject": None, "line": None,
         "direction": None, "reason_class": "CONTEXT", "reason": WEB}]))
    assert t._run(runs, monkeypatch) == 0
    doc = t._doc(runs)
    flags = {s["sofascore_event_id"]: s.get("read_flag") for s in doc["singles"]}
    assert flags == {1: "WATCHED", 3: "READ_NO_BET"}
    assert [(r["sofascore_event_id"], r["refusal"], r["reason"])
            for r in doc["removed_by_reads"]] == [(2, "READ_NO_BET", "verifier")]


def test_off_the_switch_a_judgement_read_still_removes(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.sofa import test_stats_only_confidence as t

    p = 0.75
    odds = round(0.95 / t._conf(p), 2)
    runs = t._day(tmp_path, [t._row(1, p, odds, 0.70)], {1: t.KO[1]},
                  {1: (odds, t._under(odds))})
    (runs / t.DAY / "reads.json").write_text(json.dumps([read(WEB).model_dump()]))
    assert t._run(runs, monkeypatch) == 0
    doc = t._doc(runs)
    assert doc["singles"] == []
    assert doc["removed_by_reads"][0]["refusal"] == "WATCHED"


def test_c3_counts_a_flagged_leg_and_fails_one_without_its_flag(
        tmp_path: Path) -> None:
    from scripts.sofa import audit_variants as av

    leg = {"sofascore_event_id": 1, "market": "goals_total", "subject": "",
           "line": 1.5, "direction": "OVER", "match": "A - B",
           "kickoff_utc": "2026-12-02T18:00:00Z"}
    (tmp_path / "reads.json").write_text(json.dumps([read(WEB).model_dump()]))
    av.notes.clear()
    flagged = {"singles": [{**leg, "read_flag": "WATCHED"}], "builders": []}
    assert av.audit_reads(tmp_path, flagged, "11", annotate=True) == []
    assert any("annotation" in n for n in av.notes)
    bare = {"singles": [dict(leg)], "builders": []}
    assert any("without read_flag" in f
               for f in av.audit_reads(tmp_path, bare, "11", annotate=True))
    assert any("printed despite WATCHED" in f
               for f in av.audit_reads(tmp_path, bare, "11", annotate=False))
    (tmp_path / "reads.json").write_text(json.dumps([read(DEFECT).model_dump()]))
    assert any("printed despite WATCHED" in f
               for f in av.audit_reads(tmp_path, flagged, "11", annotate=True))


def test_the_page_and_the_paper_say_it_is_an_annotation() -> None:
    from scripts.sofa.build_coupon_pdf import read_flag_label

    assert read_flag_label({}) == ""
    assert "adnotacja" in read_flag_label({"read_flag": "WATCHED"})
    template = (Path(__file__).resolve().parents[2] / "src" / "bet" / "sofa"
                / "templates" / "coupon_view.html").read_text(encoding="utf-8")
    assert "r.read_flag?' · adnotacja'" in template


def test_c3_on_a_coupon_without_singles_does_not_crash(tmp_path: Path) -> None:
    """Review 12-01: the C3 call read `built`, set only inside the singles
    loop - an 11 without printed singles raised UnboundLocalError."""
    from scripts.sofa import audit_variants as av

    doc = {"singles": [], "builders": [], "created_at_utc": "2026-12-02T08:00:00Z",
           "epoch": "stats_only"}
    run = tmp_path / "2026-12-02"
    run.mkdir()
    (run / "11_coupon.json").write_text(json.dumps(doc))
    (run / "reads.json").write_text("[]")
    found = av.audit_confidence(str(tmp_path), "2026-12-02")
    assert not any(f.startswith("C3") for f in found)
