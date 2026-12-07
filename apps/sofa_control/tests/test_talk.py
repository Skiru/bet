"""K12: /kupon and /sofa-analyze as conversations - argument rules, session id, --resume.
claude is the stub from test_agents (writes nothing on a real day)."""

from __future__ import annotations

import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from sofa_control import agents
from sofa_control.app import create_app
from sofa_control.config import Settings, panel_token

from .conftest import HOST, ORIGIN
from .test_agents import D, _calls, _claude


def _client(s: Settings) -> tuple[TestClient, dict[str, str]]:
    c = TestClient(create_app(s, scan_interval=0), base_url=f"http://{HOST}")
    token = panel_token(s)
    c.cookies.set("sofa_token", token)
    return c, {"Origin": ORIGIN, "X-Sofa-Token": token, "HX-Request": "true"}


def test_kupon_args() -> None:
    assert agents.kupon_args({"window": "11-13"}) == "11-13"
    full = {"window": "11:30-14", "target": "4,5", "slips": "2", "max_legs": "3", "builders": "on", "safest": "on",
            "no_shaky": "on"}
    assert agents.kupon_args(full) == "11:30-14 ~4.5 x2 max 3 nogi buildery pewny bez chwiejnych"
    for bad in ({}, {"window": "rano"}, {"window": "11-13", "target": "dużo"}, {"window": "11-13", "slips": "9"},
                {"window": "11-13; rm -rf /"}):
        with pytest.raises(agents.ArgsError):
            agents.kupon_args(bad)


def test_analyze_args() -> None:
    assert agents.analyze_args(D, {}) == D
    assert agents.analyze_args(D, {"window": "14-17", "extra": "12, 40"}) == f"{D} okno 14-17 dodatkowo: 12, 40"
    assert agents.analyze_args(D, {"section": "on", "section_n": "8"}) == f"{D} sekcja 8"
    with pytest.raises(agents.ArgsError):
        agents.analyze_args(D, {"extra": "12; 40"})


def test_conversation_start_and_resume(settings: Settings) -> None:
    on = _claude(settings)
    (on.day_dir(D) / "11_coupon.json").write_text("{}", encoding="utf-8")
    c, h = _client(on)
    r = c.post(f"/day/{D}/talk/kupon", data={"window": "11-13", "target": "~3"}, headers=h)
    assert r.status_code == 204
    url = r.headers["HX-Redirect"]
    session = url.rsplit("/", 1)[1]
    first = _wait(on, 1)
    assert first[first.index("-p") + 1] == "/kupon 11-13 ~3"
    assert first[first.index("--session-id") + 1] == session and "--bare" not in first
    page = _wait_page(c, url)
    assert "raport: brak" in page and "/kupon 11-13 ~3" in page
    r = c.post(f"{url}/reply", data={"text": "biorę nogę 1"}, headers=h)
    assert r.status_code == 204
    second = _wait(on, 2)
    assert second[second.index("--resume") + 1] == session and second[second.index("-p") + 1] == "biorę nogę 1"
    assert "--session-id" not in second
    assert "biorę nogę 1" in c.get(f"/day/{D}/talk").text or "/kupon 11-13 ~3" in c.get(f"/day/{D}/talk").text


def test_conversation_refusals(settings: Settings) -> None:
    on = _claude(settings)
    c, h = _client(on)
    r = c.post(f"/day/{D}/talk/kupon", data={"window": "11-13"}, headers=h)
    assert r.status_code == 409 and "11_coupon.json" in r.text  # no coupon
    (on.day_dir(D) / "11_coupon.json").write_text("{}", encoding="utf-8")
    assert c.post(f"/day/{D}/talk/kupon", data={"window": "x"}, headers=h).status_code == 409
    off = replace(on, execute_enabled=False)
    c2, h2 = _client(off)
    r = c2.post(f"/day/{D}/talk/analyze", data={}, headers=h2)
    assert r.status_code == 409 and "wyłączone" in r.text
    assert _calls(on) == []


def _wait(s: Settings, n: int, timeout: float = 15.0) -> list[str]:
    end = time.time() + timeout
    while time.time() < end:
        calls = _calls(s)
        if len(calls) >= n:
            return calls[n - 1]
        time.sleep(0.1)
    raise AssertionError(f"claude stub not called {n} times")


def _wait_page(c: TestClient, url: str, timeout: float = 15.0) -> str:
    end = time.time() + timeout
    while time.time() < end:
        text = str(c.get(url).text)
        if "Claude pracuje" not in text and "RUNNING" not in text:
            return text
        time.sleep(0.2)
    raise AssertionError("turn still running")


def test_kupon_custom_target() -> None:
    assert agents.kupon_args({"window": "11-13", "target": "inne", "target_custom": "4,5"}) == "11-13 ~4.5"
    assert agents.kupon_args({"window": "11-13", "target": "inne", "target_custom": ""}) == "11-13"
    with pytest.raises(agents.ArgsError):
        agents.kupon_args({"window": "11-13", "target": "inne", "target_custom": "dużo"})


def test_hour_strip_fills_gaps_across_midnight() -> None:
    from sofa_control import coupon

    rows = [{"hour": "2026-12-07T22", "legs": 10, "events": 2, "builders": 1, "sports": {"hockey": 10}},
            {"hour": "2026-12-08T01", "legs": 5, "events": 1, "builders": 0, "sports": {"basketball": 5}}]
    strip = coupon.hour_strip(rows)
    assert [h["h"] for h in strip] == [22, 23, 0, 1]
    assert [h["legs"] for h in strip] == [10, 0, 0, 5] and strip[0]["pct"] == 100 and strip[3]["pct"] == 50
    assert [h["next_day"] for h in strip] == [False, False, True, True]
    assert coupon.hour_strip([]) == []


def test_talk_hours_and_sessions_fragments(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    from sofa_control import coupon

    on = _claude(settings)
    (on.day_dir(D) / "11_coupon.json").write_text("{}", encoding="utf-8")
    probe = {"by_hour_local": [{"hour": f"{D}T11", "legs": 49, "events": 11, "builders": 0, "sports": {"tennis": 49}}]}
    monkeypatch.setattr(coupon, "run_probe", lambda *a, **k: probe)
    coupon._cache.clear()
    c, _ = _client(on)
    r = c.get(f"/day/{D}/talk/hours?target=kupon")
    assert r.status_code == 200 and 'data-legs="49"' in r.text and "tenis 49" in r.text
    assert c.get(f"/day/{D}/talk/hours?target=nope").status_code == 404
    page = c.get(f"/day/{D}/talk").text
    assert 'name="target_custom"' in page and "/talk/sessions" in page and "every 30s" in page
    assert "Dziś jeszcze żadnej rozmowy" in c.get(f"/day/{D}/talk/sessions").text
