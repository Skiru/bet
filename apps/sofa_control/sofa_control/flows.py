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
import re
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import agents, jobs, live, parsers, pipeline, procs, rebuild_rules
from .config import Settings, settings_from_json
from .dates import shift, utc_now_iso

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

    # ------------------------------------------------------------ sofa-day 1 / plan 2a
    def settle(self, date: str) -> None:
        """sofa-settler's list without the model (plan 2a); outputs in state/settle/<D-1>/."""
        prev = shift(date, -1)
        p = {"date": date}
        self.decide("SETTLE", "mostek", "ensure_bridge zrobiony w kroku 0 przebiegu dnia - settler go nie powtarza")
        main = self.run_job("settle_main", p)
        if main["exit_code"] == 2:
            raise FlowStop(f"SETTLE {prev} FAILED (exit 2) - zobacz {main['log_path']}")
        for name, cid, run, why in self._sport_settles(prev):
            self.decide(name, "uruchamiam" if run else "pomijam", why)
            if run:
                job = self.run_job(cid, p)
                if job["exit_code"] == 1:
                    self.decide(name, "exit 1", "ponowić później (sofa-settler 3); nie blokuje SETTLE")
        ident = self.run_job("settle_identity", p)
        if ident["exit_code"]:
            self.decide("TOŻSAMOŚCI", f"exit {ident['exit_code']}", "znalezisko = defekt do nazwania, nie wynik")
        sweep = self.run_job("settle_sweep", p)
        older = older_regrade(self.log_text(sweep), shift(date, -8))
        self.decide("SWEEP", f"exit {sweep['exit_code']}",
                    f"regrade starszy niż D-8 od {older} -> record_results od {older}" if older
                    else "brak regrade starszego niż D-8")
        self.run_job("settle_audit_shadow", p)
        self.run_job("settle_audit_cs2", p)
        rec = self.run_job("settle_record", {**p, "from": older or shift(date, -8)})
        if rec["exit_code"] == 1 and "MISMATCH" in self.log_text(rec):
            raise FlowStop(f"record_results: MISMATCH - defekt, nigdy 'naprawiaj' wiersza ({rec['log_path']})")
        if rec["exit_code"] == 2:
            raise FlowStop(f"record_results exit 2 (crash / brak DB) - {rec['log_path']}")
        ledger = self.run_job("settle_ledger", p)
        if "MISMATCH" in self.log_text(ledger):
            raise FlowStop(f"audit_ledger: MISMATCH - defekt ({ledger['log_path']})")
        self.run_job("settle_clv", p)
        self.run_job("settle_settlement", p)
        self.run_job("settle_deep", p)
        self.run_job("settle_niches", p)
        self.run_job("settle_settlement", p)  # so 7h reads the new niche verdict (sofa-settler 8)
        self.out(f"FLOW_DONE: rozliczenie {prev} · wyniki w state/settle/{prev}/")

    def _sport_settles(self, prev: str) -> list[tuple[str, str, bool, str]]:
        tiles = {t.name: t for t in live.loops(self.settings, prev)}
        watchdog = any(p.script == "cs2_watchdog.py" for p in procs.scan())
        cs2, shadow = tiles.get("cs2"), tiles.get("shadow")
        cs2_alive = bool(cs2 and cs2.pid)
        cs2_done = bool(cs2 and cs2.state == "DONE")
        run_cs2 = (cs2_done or not cs2_alive) and not watchdog
        why_cs2 = ("pętla CS2 D-1: " + (cs2.state if cs2 else "brak") + ("; cs2_watchdog żyje" if watchdog else ""))
        shadow_alive = bool(shadow and shadow.pid)
        why_shadow = "pętla sportów D-1: " + (shadow.state if shadow else "brak")
        return [
            ("CS2_SETTLE", "settle_cs2", run_cs2, why_cs2),
            ("SHADOW_SETTLE", "settle_shadow", not shadow_alive, why_shadow),
        ]

    def _coupon_broken(self, date: str) -> bool:
        job = self.run_job("day_status", {"date": date})
        c = parsers.parse_day_status(self.log_text(job)).check("coupon")
        return bool(c and c.status == "BROKEN")


DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def older_regrade(sweep_output: str, d_minus_8: str) -> str | None:
    """A regrade that changed a row older than D-8 needs record_results from that date
    (sofa-settler 5). Every date outside the PLAN / SOFA_SUMMARY lines counts - over-reading
    only re-records more days, which replaces rows (idempotent)."""
    found: list[str] = []
    for line in sweep_output.splitlines():
        if line.startswith(("PLAN", "SOFA_SUMMARY")):
            continue
        found += [d for d in DATE_RE.findall(line) if d < d_minus_8]
    return min(found) if found else None


def run_block(settings: Settings, steps: list[tuple[str, list[str]]], done_line: str | None,
              exit_label: str = "{name} exit {code}") -> int:
    """sofa-day 1a's shell blocks without a shell: each step's output, then its exit line."""
    env = pipeline.child_env(settings)
    last = 0
    for name, argv in steps:
        proc = subprocess.run(argv, cwd=settings.repo_root, env=env, stdin=subprocess.DEVNULL, check=False)
        last = proc.returncode
        print(exit_label.format(name=name, code=last), flush=True)
    if done_line:
        print(done_line, flush=True)
    return last


def bridge_part(settings: Settings, date: str) -> int:
    py = str(settings.pipeline_python)
    steps = [("history", [py, "scripts/sofa/refresh_sport_history.py", "--max-minutes", "12"])]
    for sport in ("hockey", "basketball", "volleyball"):
        steps.append((sport, [py, "scripts/sofa/backfill_event_stats.py", "--sport", sport, "--days", "7",
                              "--with-lineups", "--max-minutes", "6"]))
    steps.append(("referees", [py, "scripts/sofa/backfill_referees.py", "--days", "14", "--max-minutes", "8"]))
    run_block(settings, steps, "BRIDGE_PART_DONE")
    return 0


def fits(settings: Settings, date: str) -> int:
    py = str(settings.pipeline_python)
    argv = [py, "scripts/sofa/refresh_line_evidence.py", "--before", date, "--skip-history"]
    return run_block(settings, [("fits", argv)], None, exit_label="EXIT {code}")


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
    ap.add_argument("flow", choices=["verify", "settle", "bridge-part", "fits"])
    ap.add_argument("--date", required=True)
    ap.add_argument("--run-id")
    ap.add_argument("--settings", required=True)
    args = ap.parse_args(argv)
    settings = settings_from_json(Path(args.settings).read_text(encoding="utf-8"))
    if args.flow == "bridge-part":
        return bridge_part(settings, args.date)
    if args.flow == "fits":
        return fits(settings, args.date)
    flow = Flow(settings, out=lambda s: print(s, flush=True))
    try:
        if args.flow == "settle":
            flow.settle(args.date)
        else:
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
