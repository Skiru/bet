from __future__ import annotations

import json
import subprocess
import sys
import threading
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from sofa_control import live
from sofa_control.config import Settings

from .conftest import fixture_text


def test_last_step_real_loop_log() -> None:
    when, cmd, stopped = live.last_step(fixture_text("cs2_daily_1206_excerpt.log"))
    assert when == datetime(2026, 12, 7, 5, 4, 14, tzinfo=UTC)
    assert cmd is not None and cmd.startswith("scripts/sofa/settle_cs2.py --sweep-from")
    assert stopped is None
    # loop_stop.py:24-41 shape (test data)
    text = "[2026-12-07T05:00:00+00:00] $ x\n[2026-12-07T06:00:00Z] STOPPED cs2_daily: SIGTERM\n"
    _, _, stopped = live.last_step(text)
    assert stopped is not None


@pytest.fixture
def fake_loop() -> Iterator[subprocess.Popen[bytes]]:
    # a harmless sleeper whose argv names the loop script and the date (test data)
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)", "scripts/sofa/shadow_daily.py", "--date", "2030-01-02"]
    )
    yield proc
    proc.kill()
    proc.wait()


def test_loops_states(settings: Settings, fake_loop: subprocess.Popen[bytes]) -> None:
    d = "2030-01-02"
    shadow = settings.runs_dir / "shadow"
    cs2 = settings.runs_dir / "cs2"
    shadow.mkdir(parents=True)
    cs2.mkdir(parents=True)
    (shadow / f"daily_{d}.pid").write_text(str(fake_loop.pid), encoding="utf-8")
    step = "[2030-01-02T08:00:00+00:00] $ scripts/sofa/run_shadow.py\n"
    (shadow / f"daily_{d}.log").write_text(step, encoding="utf-8")
    (cs2 / f"daily_{d}.pid").write_text("999999", encoding="utf-8")  # stale pid file
    (cs2 / f"daily_{d}.log").write_text("x\n", encoding="utf-8")
    now = datetime(2030, 1, 2, 10, 0, tzinfo=UTC)
    tiles = {t.name: t for t in live.loops(settings, d, now=now)}
    assert tiles["shadow"].state == "QUIET" and tiles["shadow"].pid == fake_loop.pid
    assert tiles["cs2"].state == "DEAD"
    assert tiles["closing"].state == "ABSENT" and tiles["paper"].state == "ABSENT"
    (cs2 / f"daily_{d}.done").write_text('{"exit": 0, "at": "x"}', encoding="utf-8")
    assert {t.name: t for t in live.loops(settings, d, now=now)}["cs2"].state == "DONE"
    tiles = {t.name: t for t in live.loops(settings, d, now=datetime(2030, 1, 2, 8, 30, tzinfo=UTC))}
    assert tiles["shadow"].state == "ALIVE"


def _health_server(body: object) -> tuple[HTTPServer, str]:
    class H(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args: object) -> None:
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/health"


def test_bridge_states(settings: Settings) -> None:
    # bodies shaped as bridge_server.py:158-168 answers (test data)
    for body, state in (
        ({"ok": True, "pending": 0, "in_flight": 0, "last_pull_age_s": 0.6}, "OK"),
        ({"ok": True, "pending": 3, "in_flight": 1, "last_pull_age_s": 45.0}, "STALE"),
        ({"ok": True, "pending": 0, "in_flight": 0, "last_pull_age_s": None}, "NEVER"),
    ):
        srv, url = _health_server(body)
        try:
            assert live.bridge(replace(settings, bridge_health_url=url)).state == state
        finally:
            srv.shutdown()
    assert live.bridge(replace(settings, bridge_health_url="http://127.0.0.1:9/health"), timeout=0.5).state == "DOWN"
