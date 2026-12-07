from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sofa_control import coupon, daystate, diagram
from sofa_control.config import Settings

from .conftest import FIXTURES


def make_day(settings: Settings, date: str = "2026-12-06") -> Path:
    """A day dir from the real 12-06 logs; artifacts are empty placeholders (test data)."""
    day = settings.day_dir(date)
    day.mkdir(parents=True)
    shutil.copy(FIXTURES / "pipeline_board_1206.log", day / "pipeline_board.log")
    shutil.copy(FIXTURES / "pipeline_resolve_1206.log", day / "pipeline_resolve.log")
    shutil.copy(FIXTURES / "rebuild_bg_1206.log", day / "rebuild_bg.log")
    shutil.copy(FIXTURES / "line_evidence_bridge_1206.log", day / "line_evidence_bridge.log")
    shutil.copy(FIXTURES / "refresh_line_evidence_1206_tail.log", day / "refresh_line_evidence.log")
    for name in ("01_board.json", "02_fixtures.json", "05_sheet.json", "11_coupon.json", f"KUPON_{date}.pdf"):
        (day / name).write_text("{}", encoding="utf-8")
    return day


def test_build_from_logs(settings: Settings) -> None:
    make_day(settings)
    st = daystate.build(settings, "2026-12-06", live=[])
    assert st.run_id == "3da19bfc7fea"
    assert st.node("RESOLVE").state == "PARTIAL"
    assert st.node("SHEET").state == "OK"
    assert st.node("FIXTURE_CHECK").state == "PARTIAL"
    assert st.node("COUPON_ASSEMBLY").state == "OK"
    assert st.node("BRIDGE_PART").state == "OK" and st.node("FITS").state == "OK"
    assert st.node("SHADOW").state == "PENDING"
    f = st.funnel()
    assert (f["board"], f["resolved"], f["ready"]) == (888, 830, 688)
    assert f["ready_by_sport"] == {"football": 610, "tennis": 78}


def test_running_without_process_is_lost(settings: Settings) -> None:
    day = make_day(settings)
    text = (day / "pipeline_resolve.log").read_text(encoding="utf-8")
    (day / "pipeline_resolve.log").write_text(text[: text.index("--- SHEET ---") + 14], encoding="utf-8")
    (day / "rebuild_bg.log").unlink()
    st = daystate.build(settings, "2026-12-06", live=[])
    assert st.node("SHEET").state == "LOST"


def test_empty_day(settings: Settings) -> None:
    st = daystate.build(settings, "2030-01-01", live=[])
    assert all(n.state == "PENDING" for n in st.nodes.values())
    boxes, edges = diagram.layout(st)
    assert len(boxes) == len(daystate.ALL_NODES) and edges


def test_board_and_coupon_fragments(client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    make_day(settings)
    r = client.get("/day/2026-12-06/board")
    assert r.status_code == 200 and "3da19bfc7fea" in r.text and "<b>888</b>" in r.text
    real = json.loads((FIXTURES / "coupon_summary_1206.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(coupon, "run_probe", lambda *a, **k: real)
    coupon._cache.clear()
    r = client.get("/day/2026-12-06/coupon")
    assert r.status_code == 200 and "<b>8071</b>" in r.text and "hokej 586" in r.text
    r = client.get("/day/2026-12-06/stage/SAMPLES")
    assert r.status_code == 200 and "readiness" in r.text
    assert client.get("/day/2026-12-06/stage/NOPE").status_code == 404
