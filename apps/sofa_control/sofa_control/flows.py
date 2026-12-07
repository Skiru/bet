"""Flows: detached processes that run several jobs by rule and print their decisions.

``python -m sofa_control.flows verify --date D --settings <json>`` - sofa-day step 8:
the verifier (B' dispatcher) -> merge_reads --dry-run -> merge_reads -> the rebuild rule
-> (rebuild) -> day_status. merge exit 2 relaunches the verifier with the refusal line,
at most 2 times, then stops for the operator. Each decision is one
``DECISION: {"at", "step", "decision", "reason"}`` line in the flow's log; a stop is
``FLOW_STOP: <reason>``, the end ``FLOW_DONE: <summary>``.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import agents, jobs, parsers, rebuild_rules
from .config import Settings, settings_from_json
from .dates import utc_now_iso

POLL_S = 2.0
MAX_RELAUNCHES = 2


class FlowStop(RuntimeError):
    pass


class Flow:
    def __init__(self, settings: Settings, out: Callable[[str], None] = print, poll_s: float = POLL_S) -> None:
        self.settings = settings
        self.out = out
        self.poll_s = poll_s

    def decide(self, step: str, decision: str, reason: str) -> None:
        self.out("DECISION: " + json.dumps(
            {"at": utc_now_iso(), "step": step, "decision": decision, "reason": reason}, ensure_ascii=False))

    def run_job(self, command_id: str, params: dict[str, str], argv: list[str] | None = None) -> dict[str, Any]:
        try:
            started = jobs.start(self.settings, command_id, params, argv_override=argv)
        except jobs.JobRefused as exc:
            raise FlowStop(f"{command_id}: {exc}") from exc
        self.out(f"JOB {command_id}: {started.job_id} -> {started.log_path}")
        while True:
            jobs.refresh(self.settings)
            job = jobs.get_job(self.settings, started.job_id)
            assert job is not None
            if job["status"] != "RUNNING":
                self.out(f"JOB {command_id}: {job['status']} exit {job['exit_code']}")
                return job
            time.sleep(self.poll_s)

    def log_text(self, job: dict[str, Any]) -> str:
        p = self.settings.repo_root / str(job["log_path"])
        return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""

    # ------------------------------------------------------------ sofa-day 8
    def verify(self, date: str, run_id: str | None) -> None:
        refusal: str | None = None
        relaunches = 0
        while True:
            report_rel = agents.verification_report_path(self.settings, date)
            prompt = agents.verifier_prompt(date, run_id, report_rel, refusal)
            self.decide("WERYFIKATOR", "uruchamiam", f"raport -> {report_rel}" + (" (ponowienie)" if refusal else ""))
            job = self.run_job("agent_verifier", {"date": date},
                               agents.dispatcher_argv(self.settings, "sofa-verifier", prompt))
            view = agents.parse_stream(self.log_text(job))
            if job["exit_code"] != 0 or view.is_error:
                tail = (view.result or "")[:300]
                raise FlowStop(f"weryfikator: exit {job['exit_code']}, is_error {view.is_error}: {tail}")
            expected = report_rel if (self.settings.repo_root / report_rel).exists() else None
            report = agents.report_from_result(view.result, date, expected)
            if not report or not (self.settings.repo_root / report).exists():
                raise FlowStop(f"weryfikator nie zwrócił istniejącego raportu (wynik: {(view.result or '')[:200]})")
            self.decide("WERYFIKATOR", "raport", f"{report} · koszt {view.cost_usd} USD")
            params = {"date": date, "report": report}
            dry = self.run_job("merge_dry", params)
            if dry["exit_code"] == 2:
                refusal = _refusal_line(self.log_text(dry))
            else:
                merge = self.run_job("merge", params)
                if merge["exit_code"] != 2:
                    break
                refusal = _refusal_line(self.log_text(merge))
            relaunches += 1
            self.decide("MERGE", "odmowa (exit 2)", refusal or "?")
            if relaunches > MAX_RELAUNCHES:
                raise FlowStop(f"merge_reads odmówił {relaunches} razy - decyzja operatora: {refusal}")
        merge_out = self.log_text(merge)
        report_text = (self.settings.repo_root / report).read_text(encoding="utf-8", errors="replace")
        coupon_broken = self._coupon_broken(date)
        do, why = rebuild_rules.rebuild_after_merge(merge_out, report_text, coupon_broken)
        self.decide("PRZEBUDOWA", "tak" if do else "nie", why)
        if do:
            self.rebuild(date)
        final = self.run_job("day_status", {"date": date})
        ds = parsers.parse_day_status(self.log_text(final))
        self.out(f"FLOW_DONE: weryfikacja {report} · day_status {ds.verdict}")

    def rebuild(self, date: str, extra_allowed: int = 1) -> None:
        for attempt in range(extra_allowed + 1):
            dry = self.run_job("rebuild_dry", {"date": date})
            summary = next((s for s in parsers.summaries(self.log_text(dry)) if s.get("stage") == "REBUILD"), None)
            if not rebuild_rules.dry_run_ok(dry, summary):
                raise FlowStop(f"plan przebudowy nieważny: {summary.get('refusal') if summary else 'brak DRY_RUN'}")
            job = self.run_job("rebuild", {"date": date})
            rb = parsers.parse_rebuild_log(self.log_text(job))
            verdict = rb.final.get("verdict") if rb.final else None
            findings = _audit_findings(rb)
            self.decide("PRZEBUDOWA", f"{verdict}", f"exit {job['exit_code']} · AUDIT_VARIANTS findings={findings}")
            if job["exit_code"] == 2:
                raise FlowStop(f"przebudowa FAILED (exit 2) - zobacz {job['log_path']}")
            if not findings:
                return
            if attempt < extra_allowed:
                self.decide("AUDYT", "jeszcze jedna przebudowa", f"findings={findings} (plan pkt 3, sofa-day 8)")
        raise FlowStop(f"defekt audytu utrzymuje się po przebudowie (findings={findings}) - potrzebna poprawka kodu")

    def _coupon_broken(self, date: str) -> bool:
        job = self.run_job("day_status", {"date": date})
        c = parsers.parse_day_status(self.log_text(job)).check("coupon")
        return bool(c and c.status == "BROKEN")


def _refusal_line(text: str) -> str | None:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    for ln in reversed(lines):
        if "REFUS" in ln or "refus" in ln or ln.startswith(("ERROR", "error")):
            return ln.strip()[:500]
    return lines[-1][:500] if lines else None


def _audit_findings(rb: parsers.RebuildLog) -> int:
    step = rb.step("AUDIT_VARIANTS")
    if not step or not step.detail:
        return 0
    for part in step.detail.split():
        if part.startswith("findings="):
            try:
                return int(part.split("=", 1)[1])
            except ValueError:
                return 0
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("flow", choices=["verify"])
    ap.add_argument("--date", required=True)
    ap.add_argument("--run-id")
    ap.add_argument("--settings", required=True)
    args = ap.parse_args(argv)
    settings = settings_from_json(Path(args.settings).read_text(encoding="utf-8"))
    flow = Flow(settings, out=lambda s: print(s, flush=True))
    try:
        flow.verify(args.date, args.run_id)
    except FlowStop as exc:
        print(f"FLOW_STOP: {exc}", flush=True)
        return 1
    return 0


def flow_argv(settings: Settings, flow: str, date: str, settings_path: Path, run_id: str | None) -> list[str]:
    argv = [sys.executable, "-m", "sofa_control.flows", flow, "--date", date, "--settings", str(settings_path)]
    if run_id:
        argv += ["--run-id", run_id]
    return argv


if __name__ == "__main__":
    sys.exit(main())
