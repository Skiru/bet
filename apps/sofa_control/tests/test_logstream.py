from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sofa_control import logstream
from sofa_control.config import Settings

from .conftest import fixture_text


def _events(body: str) -> list[tuple[str | None, str, Any]]:
    out: list[tuple[str | None, str, Any]] = []
    for block in body.split("\n\n"):
        if not block.strip() or block.startswith(":"):
            continue
        fields: dict[str, str] = {}
        for line in block.splitlines():
            k, _, v = line.partition(": ")
            fields[k] = v
        out.append((fields.get("id"), fields["event"], json.loads(fields["data"])))
    return out


def test_resolve_log_guards(settings: Settings) -> None:
    day = settings.day_dir("2026-12-06")
    day.mkdir(parents=True)
    (day / "rebuild_bg.log").write_text("x\n", encoding="utf-8")
    (settings.runs_dir / "run.log.jsonl").write_text("{}\n", encoding="utf-8")
    assert logstream.resolve_log(settings, "runs/sofa/2026-12-06/rebuild_bg.log").name == "rebuild_bg.log"
    bad_paths = ["runs/sofa/../../etc/passwd.log", "/etc/hosts", "runs/sofa/run.log.jsonl"]
    for bad in [*bad_paths, "runs/sofa/2026-12-06/11_coupon.json", ""]:
        with pytest.raises(logstream.LogPathError):
            logstream.resolve_log(settings, bad)


def test_read_batch_partial_line_and_truncation(tmp_path: Path) -> None:
    p = tmp_path / "a.log"
    p.write_text("one\ntwo\nthr", encoding="utf-8")
    lines, off, reset = logstream.read_batch(p, 0)
    assert lines == ["one", "two"] and off == 8 and not reset
    with p.open("a", encoding="utf-8") as fh:
        fh.write("ee\n")
    lines, off, reset = logstream.read_batch(p, off)
    assert lines == ["three"] and off == 14
    p.write_text("new\n", encoding="utf-8")  # rewritten by '>' (rebuild_bg.log)
    lines, off, reset = logstream.read_batch(p, off)
    assert reset and lines == ["new"] and off == 4


def test_classify_real_loop_lines() -> None:
    kinds = [logstream.classify(line) for line in fixture_text("cs2_daily_1206_excerpt.log").splitlines()]
    text = fixture_text("cs2_daily_1206_excerpt.log").splitlines()
    assert kinds[text.index("--- CS2_SETTLE ---")] == "stage"
    assert any(k == "summary" for k in kinds)
    step = next(i for i, t in enumerate(text) if t.startswith("[2026-12-07T05:00:00+00:00] $ "))
    assert kinds[step] == "stage"
    assert logstream.classify("STEP_FAILED TIMEOUT after 21600 s: x") == "error"
    assert logstream.classify('FAIL  Sofascore answered 403: {"error": {"code": 403}}') == "error"


def test_stream_resume_from_last_event_id(client: TestClient, settings: Settings) -> None:
    day = settings.day_dir("2026-12-06")
    day.mkdir(parents=True)
    log = day / "pipeline_resolve.log"
    log.write_text(fixture_text("pipeline_resolve_1206.log"), encoding="utf-8")
    r = client.get("/logs/stream", params={"path": "runs/sofa/2026-12-06/pipeline_resolve.log", "follow": 0})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    ev = _events(r.text)
    assert ev[0][1] == "meta" and ev[-1][1] == "end"
    lines = [x for e in ev if e[1] == "lines" for x in e[2]]
    assert lines[0]["t"] == "--- RESOLVE ---" and any(x["k"] == "summary" for x in lines)
    last_id = [e[0] for e in ev if e[1] == "lines"][-1]
    assert last_id == str(log.stat().st_size)
    with log.open("a", encoding="utf-8") as fh:
        fh.write("--- NEXT ---\n")
    r2 = client.get(
        "/logs/stream",
        params={"path": "runs/sofa/2026-12-06/pipeline_resolve.log", "follow": 0},
        headers={"Last-Event-ID": str(last_id)},
    )
    new = [x for e in _events(r2.text) if e[1] == "lines" for x in e[2]]
    assert [x["t"] for x in new] == ["--- NEXT ---"]


def test_log_pages(client: TestClient, settings: Settings) -> None:
    day = settings.day_dir("2026-12-06")
    day.mkdir(parents=True)
    (day / "rebuild_bg.log").write_text("x\n", encoding="utf-8")
    assert client.get("/logs/view", params={"path": "runs/sofa/2026-12-06/rebuild_bg.log"}).status_code == 200
    assert client.get("/logs/view", params={"path": "../../x.log"}).status_code == 404
    r = client.get("/day/2026-12-06/logs")
    assert "rebuild_bg.log" in r.text
