from __future__ import annotations

from fastapi.testclient import TestClient

from sofa_control.app import create_app
from sofa_control.config import Settings, panel_token

from .conftest import HOST, ORIGIN


def _client_with_post(settings: Settings) -> TestClient:
    app = create_app(settings)

    @app.post("/_probe")
    def _probe() -> dict[str, bool]:
        return {"ok": True}

    return TestClient(app, base_url=f"http://{HOST}")


def test_post_needs_token_and_origin(settings: Settings) -> None:
    c = _client_with_post(settings)
    token = panel_token(settings)
    c.cookies.set("sofa_token", token)
    assert c.post("/_probe").status_code == 403  # no Origin, no header
    assert c.post("/_probe", headers={"Origin": ORIGIN}).status_code == 403  # no header
    assert c.post("/_probe", headers={"Origin": "http://evil.example", "X-Sofa-Token": token}).status_code == 403
    assert c.post("/_probe", headers={"Origin": ORIGIN, "X-Sofa-Token": "wrong"}).status_code == 403
    ok = c.post("/_probe", headers={"Origin": ORIGIN, "X-Sofa-Token": token})
    assert ok.status_code == 200


def test_post_without_cookie_refused(settings: Settings) -> None:
    c = _client_with_post(settings)
    token = panel_token(settings)
    assert c.post("/_probe", headers={"Origin": ORIGIN, "X-Sofa-Token": token}).status_code == 403


def test_foreign_host_refused(settings: Settings) -> None:
    c = TestClient(create_app(settings), base_url="http://evil.example:8790")
    assert c.get("/health").status_code == 403


def test_cookie_set_on_get(client: TestClient, settings: Settings) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert "samesite=strict" in r.headers["set-cookie"].lower()
    assert panel_token(settings) in r.headers["set-cookie"]
