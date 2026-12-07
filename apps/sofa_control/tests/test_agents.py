"""K8: the verifier flow (B' dispatcher), the stream parser, report paths, the
read-only diagnosis. claude and merge_reads are stubs; nothing runs on a real day.
The stream fixture is a trimmed real K0 run; the stub's report text and the merge
stub output lines are test data (the 'unchanged' lines copy merge_reads.py:279)."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sofa_control import agents, flows
from sofa_control.app import create_app
from sofa_control.config import Settings, panel_token

from .conftest import HOST, ORIGIN, fixture_text
from .stubs import install_stub

D = "2026-12-06"
UNCHANGED = "  vetoes.json unchanged - not rewritten\n  reads.json unchanged - not rewritten"

# A fake claude: writes the report named in the prompt, prints a stream-json init + result.
CLAUDE_STUB = """#!{py}
import json, re, sys, os
argv = sys.argv[1:]
prompt = argv[argv.index("-p") + 1]
calls = os.path.join({state!r}, "claude_calls.jsonl")
with open(calls, "a") as fh:
    fh.write(json.dumps(argv) + "\\n")
m = re.search(r"write your report to: (\\S+)", prompt)
rel = m.group(1) if m else None
if rel:
    path = os.path.join({repo!r}, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write({report!r})
print(json.dumps({{"type": "system", "subtype": "init", "model": "claude-opus-5-5", "session_id": "s-1", "tools": []}}))
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "num_turns": 3,
                  "total_cost_usd": 0.01, "session_id": "s-1", "result": "raport: " + (rel or "brak")}}))
"""


def _claude(settings: Settings, report: str = "# Weryfikacja (dane testowe)\n") -> Settings:
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    stub = settings.state_dir / "claude"
    stub.write_text(
        CLAUDE_STUB.format(py=sys.executable, state=str(settings.state_dir), repo=str(settings.repo_root),
                           report=report),
        encoding="utf-8",
    )
    os.chmod(stub, 0o755)
    on = replace(settings, execute_enabled=True, claude_bin=stub)
    on.day_dir(D).mkdir(parents=True, exist_ok=True)
    install_stub(on, "day_status.py", fixture_text("day_status_1206.txt"))
    return on


def _calls(settings: Settings) -> list[list[str]]:
    p = settings.state_dir / "claude_calls.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def _flow(settings: Settings) -> tuple[flows.Flow, list[str]]:
    out: list[str] = []
    return flows.Flow(settings, out=out.append, poll_s=0.05), out


def test_parse_stream_real_k0() -> None:
    v = agents.parse_stream(fixture_text("claude_stream_k0_subagent.jsonl"))
    assert v.model == "claude-opus-5-5" and v.is_error is False and v.num_turns == 2
    assert ("agent", "podagent sofa-analyst-tennis: Spike test tennis analyst") in v.items
    assert v.result and v.result.endswith("claude-sonnet-5-5")


def test_report_path_never_overwrites(settings: Settings) -> None:
    day = settings.day_dir(D)
    day.mkdir(parents=True)
    assert agents.verification_report_path(settings, D) == f"runs/sofa/{D}/{D}_weryfikacja.md"
    (day / f"{D}_weryfikacja.md").write_text("x")
    (day / f"{D}_weryfikacja_r1.md").write_text("x")
    assert agents.verification_report_path(settings, D) == f"runs/sofa/{D}/{D}_weryfikacja_r2.md"


def test_report_from_result() -> None:
    text = f"Gotowe, raport: runs/sofa/{D}/{D}_weryfikacja_r1.md."
    assert agents.report_from_result(text, D) == f"runs/sofa/{D}/{D}_weryfikacja_r1.md"
    assert agents.report_from_result("runs/sofa/2026-12-05/x.md", D, "fb") == "fb"
    assert agents.report_from_result(None, D) is None


def test_dispatcher_argv_never_bare(settings: Settings) -> None:
    argv = agents.dispatcher_argv(settings, "sofa-verifier", "date X")
    assert "--bare" not in argv and argv[argv.index("--model") + 1] == "opus"
    assert 'subagent_type "sofa-verifier"' in argv[argv.index("-p") + 1]
    assert argv[argv.index("--max-budget-usd") + 1] == "15.00"


def test_diagnose_argv_read_only(settings: Settings) -> None:
    ctx = {k: "" for k in ("step", "argv", "exit", "log", "tail", "date", "day_status", "section")}
    argv = agents.diagnose_argv(settings, ctx)
    assert argv[argv.index("--tools") + 1] == "Read,Grep,Glob"
    assert argv[argv.index("--permission-mode") + 1] == "dontAsk"
    assert "--bare" not in argv


def test_flow_verify_no_rebuild(settings: Settings) -> None:
    on = _claude(settings)
    install_stub(on, "merge_reads.py", UNCHANGED)
    flow, out = _flow(on)
    flow.verify(D, "run-test")
    decisions = [json.loads(x.split(": ", 1)[1]) for x in out if x.startswith("DECISION: ")]
    assert [d["step"] for d in decisions] == ["WERYFIKATOR", "WERYFIKATOR", "PRZEBUDOWA"]
    assert decisions[-1]["decision"] == "nie"
    assert out[-1] == f"FLOW_DONE: weryfikacja runs/sofa/{D}/{D}_weryfikacja.md · day_status WARN"
    prompt = _calls(on)[0][_calls(on)[0].index("-p") + 1]
    assert f"date {D}; run_id run-test; write your report to: runs/sofa/{D}/{D}_weryfikacja.md" in prompt


REBUILD_STUB = """import sys
text = {dry!r} if "--dry-run" in sys.argv else {real!r}
print(text, flush=True)
sys.exit(0)
"""


def _rebuild_stub(settings: Settings, real: str) -> None:
    from .test_rebuild import DRY_OUT

    for n in ("02_fixtures.json", "05_sheet.json"):
        (settings.day_dir(D) / n).write_text("{}", encoding="utf-8")
    target = install_stub(settings, "rebuild_day.py")
    target.write_text(REBUILD_STUB.format(dry=DRY_OUT, real=real), encoding="utf-8")


def test_flow_changed_price_rebuilds(settings: Settings) -> None:
    on = _claude(settings, report="# Weryfikacja (dane testowe)\nkurs zmieniony\n")
    install_stub(on, "merge_reads.py", UNCHANGED)
    _rebuild_stub(on, fixture_text("rebuild_bg_1206.log"))
    flow, out = _flow(on)
    flow.verify(D, None)
    decisions = [json.loads(x.split(": ", 1)[1]) for x in out if x.startswith("DECISION: ")]
    assert decisions[-2]["decision"] == "tak" and "kurs zmieniony" in decisions[-2]["reason"]
    assert decisions[-1]["step"] == "PRZEBUDOWA" and "findings=0" in decisions[-1]["reason"]
    assert out[-1].startswith("FLOW_DONE")


def test_flow_audit_findings_stop_after_one_extra(settings: Settings) -> None:
    on = _claude(settings, report="# Weryfikacja (dane testowe)\nkurs zmieniony\n")
    install_stub(on, "merge_reads.py", UNCHANGED)
    real = fixture_text("rebuild_bg_1206.log").replace("AUDIT_VARIANTS: OK (exit 0) findings=0",
                                                       "AUDIT_VARIANTS: OK (exit 0) findings=2")  # test data
    _rebuild_stub(on, real)
    flow, out = _flow(on)
    with pytest.raises(flows.FlowStop, match="findings=2"):
        flow.verify(D, None)
    assert sum(1 for x in out if x.startswith("JOB rebuild: ") and "->" in x) == 2


def test_flow_rebuild_refused_without_artifacts(settings: Settings) -> None:
    on = _claude(settings, report="# Weryfikacja (dane testowe)\nkurs zmieniony\n")
    install_stub(on, "merge_reads.py", UNCHANGED)
    flow, _ = _flow(on)
    with pytest.raises(flows.FlowStop, match="Brak 05_sheet.json"):
        flow.verify(D, None)


def test_flow_merge_refused_relaunches_then_stops(settings: Settings) -> None:
    on = _claude(settings)
    install_stub(on, "merge_reads.py", "REFUSED: report_check: removal names no leg", code=2)
    flow, out = _flow(on)
    with pytest.raises(flows.FlowStop, match="odmówił 3 razy"):
        flow.verify(D, None)
    calls = _calls(on)
    assert len(calls) == 3  # first run + MAX_RELAUNCHES
    assert "removal names no leg" in calls[1][calls[1].index("-p") + 1]
    reports = sorted(p.name for p in on.day_dir(D).glob("*.md"))
    assert reports == [f"{D}_weryfikacja.md", f"{D}_weryfikacja_r1.md", f"{D}_weryfikacja_r2.md"]


def test_flow_refused_without_execute(settings: Settings) -> None:
    on = replace(_claude(settings), execute_enabled=False)
    flow, _ = _flow(on)
    with pytest.raises(flows.FlowStop, match="agent_verifier"):
        flow.verify(D, None)
    assert _calls(on) == []


def test_report_view_path_guard(settings: Settings) -> None:
    day = settings.day_dir(D)
    day.mkdir(parents=True)
    (day / f"{D}_weryfikacja.md").write_text("# Raport\n\n| a | b |\n|---|---|\n| 1 | 2 |\n<script>x</script>\n")
    (settings.repo_root / "secret.md").write_text("nie")
    c = TestClient(create_app(settings, scan_interval=0), base_url=f"http://{HOST}")
    r = c.get("/reports/view", params={"path": f"runs/sofa/{D}/{D}_weryfikacja.md"})
    assert r.status_code == 200 and "<table>" in r.text and "<script>x" not in r.text
    assert c.get("/reports/view", params={"path": "secret.md"}).status_code == 404
    assert c.get("/reports/view", params={"path": f"runs/sofa/{D}/../../../secret.md"}).status_code == 404


def test_verify_post_needs_confirm(settings: Settings) -> None:
    c = TestClient(create_app(settings, scan_interval=0), base_url=f"http://{HOST}")
    token = panel_token(settings)
    c.cookies.set("sofa_token", token)
    h = {"Origin": ORIGIN, "X-Sofa-Token": token, "HX-Request": "true"}
    assert c.post(f"/day/{D}/verify", data={}, headers=h).status_code == 409
    r = c.post(f"/day/{D}/verify", data={"confirm": "1"}, headers=h)
    assert r.status_code == 409 and "wyłączone" in r.text  # execute flag off by default
    assert not Path(settings.state_dir / "claude_calls.jsonl").exists()
