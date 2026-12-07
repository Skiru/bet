from __future__ import annotations

from sofa_control.parsers import (
    parse_bridge_part_log,
    parse_fits_exit,
    parse_pipeline_log,
    parse_rebuild_log,
)

from .conftest import fixture_text


def test_pipeline_resolve_1206() -> None:
    log = parse_pipeline_log(fixture_text("pipeline_resolve_1206.log"))
    assert [s.node for s in log.stages] == ["RESOLVE", "OFFER_PRE", "SAMPLES", "OFFER_REFRESH", "SHEET", "COUPON06"]
    assert [s.verdict for s in log.stages] == ["PARTIAL", "PARTIAL", "OK", "PARTIAL", "OK", "OK"]
    assert [s.exit_code for s in log.stages] == [1, 1, 0, 1, 0, 0]
    assert log.run_id == "3da19bfc7fea"
    assert log.final is not None and log.final["verdict"] == "PARTIAL"
    samples = log.stages[2].summary
    assert samples is not None and samples["metrics"]["readiness"]["READY"] == 688
    assert log.current is None and log.tracebacks == 0


def test_pipeline_log_cut_mid_stage_is_running() -> None:
    text = fixture_text("pipeline_resolve_1206.log")
    cut = text[: text.index("--- SHEET ---") + len("--- SHEET ---\n")]
    log = parse_pipeline_log(cut)
    assert log.current is not None and log.current.node == "SHEET"
    assert log.final is None


def test_pipeline_failed_and_skipped() -> None:
    # test data, shaped as run_pipeline.py:243-258 prints it
    text = (
        "--- SAMPLES ---\n"
        "STAGE_EXCEPTION run_id=abc stage=SAMPLES: RuntimeError: boom\n"
        "Traceback (most recent call last):\n"
        "SAMPLES: FAILED (exit 2)\n"
        "OFFER (refresh: the price the bar is measured against): SKIPPED (upstream SAMPLES FAILED; its artifact"
        " on disk is untouched - re-run from SAMPLES)\n"
    )
    log = parse_pipeline_log(text)
    assert log.stages[0].verdict == "FAILED" and log.stages[0].exception == "RuntimeError: boom"
    assert log.stages[1].node == "OFFER_REFRESH" and log.stages[1].verdict == "SKIPPED"
    assert log.tracebacks == 1


def test_rebuild_bg_1206() -> None:
    rb = parse_rebuild_log(fixture_text("rebuild_bg_1206.log"))
    assert rb.date == "2026-12-06"
    assert len(rb.plan) == 10 and rb.plan[0][1] == "BRIDGE"
    assert [s.name for s in rb.steps][:3] == ["BRIDGE", "LATE_RESOLVE", "COUPON"]
    assert all(s.verdict for s in rb.steps) and len(rb.steps) == 10
    fc = rb.step("FIXTURE_CHECK")
    assert fc is not None and fc.verdict == "PARTIAL" and fc.exit_code == 1 and "unverified=47" in fc.detail
    assert rb.final is not None and rb.final["stage"] == "REBUILD" and rb.final["run_id"] == "rebuild-c8b0c8e1"
    assert rb.notes[0].startswith("OFFER fresh")
    assert rb.step_log is not None and rb.step_log.endswith("rebuild_20261206T093223Z.log")


def test_rebuild_running_step() -> None:
    text = fixture_text("rebuild_bg_1206.log")
    cut = text[: text.index("[5/10] CONFIDENCE ...")] + "[5/10] CONFIDENCE ... (football / tennis -> 08)\n"
    rb = parse_rebuild_log(cut)
    assert rb.current is not None and rb.current.name == "CONFIDENCE" and rb.final is None


def test_bridge_part_and_fits() -> None:
    bp = parse_bridge_part_log(fixture_text("line_evidence_bridge_1206.log"))
    assert bp.done and bp.exits == {"history": 0, "hockey": 0, "basketball": 0, "volleyball": 0, "referees": 0}
    assert parse_fits_exit(fixture_text("refresh_line_evidence_1206_tail.log")) == (0, 0)
    assert parse_fits_exit("settleability: exit 1\n") == (None, 1)
