from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from sofa_control import catalogue, commands
from sofa_control.app import create_app
from sofa_control.config import REPO_ROOT, Settings, panel_token

from .conftest import HOST, ORIGIN, fixture_text
from .stubs import install_stub, wait_done


@pytest.fixture
def cat_settings(settings: Settings) -> Settings:
    dst = settings.repo_root / catalogue.CATALOGUE_REL
    dst.parent.mkdir(parents=True)
    shutil.copy(REPO_ROOT / catalogue.CATALOGUE_REL, dst)
    return settings


def test_real_catalogue_classes(cat_settings: Settings) -> None:
    entries = catalogue.load(cat_settings)
    assert len(entries) == 117
    runnable = [e for e in entries if e.runnable]
    assert runnable and all(e.effects == ["READ_ONLY"] and e.by_hand == "ok" for e in runnable)
    names = {e.name for e in runnable}
    assert "day_status.py" in names and "audit_ledger.py" in names
    for forbidden in ("run_confidence.py", "rebuild_day.py", "prepare_refit.py", "read_set.py", "ensure_bridge.py"):
        assert forbidden not in names
    by = {e.name: e for e in entries}
    assert by["prepare_refit.py"].klass == "ZGODA"
    assert by["rebuild_day.py"].klass in ("PISZE", "ZGODA")


# The only scripts the static registry may start (rule guard, plan section 5 / 8).
ALLOWED_SCRIPTS = {
    "day_status.py", "audit_ledger.py", "audit_clv.py", "read_set.py", "rebuild_day.py", "build_coupon_html.py",
    "run_boosts.py", "report_market_coverage.py", "merge_reads.py",
    # the day (plan section 2, sofa-day / sofa-settler order) - internal, started only by day_runner / flows
    "ensure_bridge.py", "audit_settle_identity.py", "resettle_sweep.py", "audit_shadow.py", "audit_cs2.py",
    "record_results.py", "audit_settlement.py", "audit_day_deep.py", "audit_niches.py", "paper_bb_handicap.py",
    "cs2_daily.py", "shadow_daily.py", "capture_closing.py",
}
# The panel's own modules a command may run (cwd apps/sofa_control).
PANEL_MODULES = {"sofa_control.flows", "sofa_control.day_runner"}
DYNAMIC = {
    "agent_verifier", "verify_flow", "diagnose", "talk_kupon", "talk_analyze", "talk_reply",
}  # argv built by agents.py / flows.py (own tests)
# run_pipeline --only values that are coupon stages (never from the panel; SHEET only with a go - not here)
FORBIDDEN_ONLY = {"SHEET", "COUPON", "CONFIDENCE", "COUPON_ASSEMBLY", "PDF", "FIXTURE_CHECK", "SPORT_CONFIDENCE"}


def test_registry_never_holds_coupon_stages_or_refits() -> None:
    """Rule guard (plan section 8): the static registry."""
    dummy = Settings()
    for cmd in commands.REGISTRY.values():
        params = {"date": "2026-12-06", "report": "runs/sofa/2026-12-06/x.md", "run_id": "r", "stage": "RESOLVE"}
        argv = cmd.argv(dummy, params, dummy.state_dir)
        if not argv:
            assert cmd.id in DYNAMIC, cmd.id
            continue
        if argv[1] == "-m":
            assert cmd.cwd_app and argv[2] in PANEL_MODULES, cmd.id
            continue
        script = argv[1].rsplit("/", 1)[-1]
        assert script in ALLOWED_SCRIPTS or script == "run_pipeline.py", (cmd.id, script)
        if "--only" in argv:
            assert argv[argv.index("--only") + 1] not in FORBIDDEN_ONLY, cmd.id
        joined = " ".join(argv)
        for word in ("run_confidence", "build_coupon_pdf", "build_coupon.py", "prepare_refit", "fit_", "SOFA_NOW"):
            assert word not in joined, (cmd.id, word)
        if script == "rebuild_day.py" and "--dry-run" not in argv:
            assert cmd.effect == commands.WRITE and cmd.confirm, cmd.id


def test_build_argv_validation(cat_settings: Settings) -> None:
    e = catalogue.find(cat_settings, "audit_ledger.py")
    assert e is not None
    argv, _ = catalogue.build_argv(cat_settings, e, {"--from": "2026-11-29", "--to": "2026-12-06"})
    assert argv[1:] == ["scripts/sofa/audit_ledger.py", "--from", "2026-11-29", "--to", "2026-12-06"]
    with pytest.raises(catalogue.FormError, match="wymaganego"):
        catalogue.build_argv(cat_settings, e, {"--from": "2026-11-29"})
    with pytest.raises(catalogue.FormError, match="YYYY"):
        catalogue.build_argv(cat_settings, e, {"--from": "x", "--to": "2026-12-06"})
    with pytest.raises(catalogue.FormError, match="znaki"):
        catalogue.build_argv(cat_settings, e, {"--from": "2026-11-29", "--to": "2026-12-06", "--variant": "a;rm -rf"})
    r = catalogue.find(cat_settings, "rebuild_day.py")
    assert r is not None
    with pytest.raises(catalogue.FormError, match="tylko komenda"):
        catalogue.build_argv(cat_settings, r, {"--date": "2026-12-06"})


def test_catalogue_pages_and_run(cat_settings: Settings) -> None:
    install_stub(cat_settings, "audit_ledger.py", fixture_text("pipeline_board_1206.log"))
    c = TestClient(create_app(cat_settings, scan_interval=0), base_url=f"http://{HOST}")
    r = c.get("/catalogue")
    assert r.status_code == 200 and "117 wpisów" in r.text and "audit_ledger.py" in r.text
    assert "Tylko komenda" in c.get("/catalogue/rebuild_day.py").text
    token = panel_token(cat_settings)
    c.cookies.set("sofa_token", token)
    h = {"Origin": ORIGIN, "X-Sofa-Token": token, "HX-Request": "true"}
    r = c.post("/catalogue/audit_ledger.py/run", data={"--from": "2026-11-29", "--to": "2026-12-06"}, headers=h)
    assert r.status_code == 204
    job_id = r.headers["HX-Redirect"].rsplit("/", 1)[1]
    assert wait_done(cat_settings, job_id)["status"] == "DONE"
    assert job_id in c.get("/catalogue/audit_ledger.py").text
    assert c.post("/catalogue/rebuild_day.py/run", data={"--date": "2026-12-06"}, headers=h).status_code == 409
