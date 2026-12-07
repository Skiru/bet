"""Jobs: start through the detached runner, recover after a panel restart, abort
(only READ / AGENT jobs - plan D5), and record processes started outside the panel.

Signals are sent only here, and only to the process group of a job this panel
started whose command is abortable (a guard test pins that).
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psutil

from . import commands, db, locks, procs
from .config import APP_DIR, Settings
from .dates import utc_now_iso
from .parsers import parse_summary
from .pipeline import child_env, read_tail

HEAVY_MAX_MEMORY_PERCENT = 80  # memory note 11-18: replay x3 + backfill = 60 GB, OOM killed the bridge


class JobRefused(RuntimeError):
    pass


@dataclass(frozen=True)
class Started:
    job_id: str
    log_path: str


def job_dir(settings: Settings, job_id: str) -> Path:
    return settings.state_dir / "jobs" / job_id


def _rel(settings: Settings, p: Path) -> str:
    try:
        return str(p.resolve().relative_to(settings.repo_root.resolve()))
    except ValueError:
        return str(p)


def panel_holders(settings: Settings) -> list[locks.Holder]:
    out: list[locks.Holder] = []
    for job in list_jobs(settings, status="RUNNING"):
        if job["origin"] != "panel":
            continue  # outside processes come from the live ps scan (locks.external_holders)
        for r in job["resources"]:
            since = (job["started_utc"] or "")[11:16] + "Z"
            who = f"{job['title']} {job['date'] or ''} (job {job['id']}, od {since}, z panelu)".replace("  ", " ")
            out.append(locks.Holder(r, who, job.get("child_pid"), job["id"]))
    return out


def all_holders(settings: Settings) -> list[locks.Holder]:
    refresh(settings)
    mine = panel_holders(settings)
    return mine + locks.external_holders(panel_pids(settings))


def panel_pids(settings: Settings) -> set[int]:
    """Every running panel job's runner and child: their process trees are the panel's own."""
    out: set[int] = set()
    for job in list_jobs(settings, status="RUNNING"):
        if job["origin"] == "panel":
            out |= {int(x) for x in (job.get("runner_pid"), job.get("child_pid")) if x}
    return out


def start(
    settings: Settings,
    command_id: str,
    params: dict[str, str],
    extra_env: dict[str, str] | None = None,
    argv_override: list[str] | None = None,
    command: commands.Command | None = None,
) -> Started:
    cmd = command or commands.get(command_id)
    if cmd is None:
        raise JobRefused(f"Nieznana komenda {command_id}.")
    if cmd.gated and not settings.execute_enabled:
        raise JobRefused(
            "Akcje piszące są wyłączone (state/settings.json execute_enabled=false). Panel jest w Fazie A/B."
        )
    refusal = cmd.precheck(settings, params)
    if refusal:
        raise JobRefused(refusal)
    resources = cmd.resources(params)
    if commands.HEAVY in resources:
        mem = psutil.virtual_memory()
        if mem.percent > HEAVY_MAX_MEMORY_PERCENT:
            raise JobRefused(
                f"Zablokowane: pamięć zajęta w {mem.percent:.0f}% (> {HEAVY_MAX_MEMORY_PERCENT}%). "
                "Ciężki job obok pętli i mostka = ryzyko OOM (11-18)."
            )
    blocking = locks.conflicts(resources, all_holders(settings))
    if blocking:
        raise JobRefused(locks.refusal_text(blocking))
    job_id = f"{utc_now_iso().replace(':', '').replace('-', '')}-{command_id}-{uuid.uuid4().hex[:6]}"
    jd = job_dir(settings, job_id)
    jd.mkdir(parents=True, exist_ok=True)
    argv = argv_override or cmd.argv(settings, params, jd)
    canonical = cmd.log(settings, params)
    log = (settings.repo_root / canonical) if canonical else jd / f"{command_id}.log"
    spec = {
        "argv": argv,
        "cwd": str(APP_DIR if cmd.cwd_app else settings.repo_root),
        "env": child_env(settings, extra_env),
        "log_path": str(log),
        "append": cmd.append_log,
    }
    spec_path = jd / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    runner = subprocess.Popen(
        [sys.executable, "-m", "sofa_control.runner", str(spec_path)],
        cwd=APP_DIR,
        stdin=subprocess.DEVNULL,
        stdout=(jd / "runner.out").open("wb"),
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    threading.Thread(target=runner.wait, daemon=True).start()  # reap: no zombie in the panel
    try:
        rct: float | None = psutil.Process(runner.pid).create_time()
    except psutil.Error:
        rct = None
    with db.connect(settings) as conn:
        conn.execute(
            "INSERT INTO jobs (id, command_id, title, effect, date, argv, cwd, log_path, runner_pid,"
            " runner_create_time, started_utc, status, resources, origin) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                job_id, cmd.id, cmd.title, cmd.effect, params.get("date"), json.dumps(argv),
                str(settings.repo_root), _rel(settings, log), runner.pid, rct, utc_now_iso(), "RUNNING",
                json.dumps(sorted(resources)), "panel",
            ),
        )
    return Started(job_id, _rel(settings, log))


def _sidecar(settings: Settings, job: dict[str, Any], suffix: str) -> Path:
    log = settings.repo_root / str(job["log_path"])
    return Path(log.with_name(log.name + suffix))


def verdict_from_log(path: Path) -> str | None:
    """The last SOFA_SUMMARY verdict or "EXIT n" in a log (for a lost job)."""
    if not path.exists():
        return None
    verdict: str | None = None
    for line in read_tail(path, 200_000).splitlines():
        s = parse_summary(line)
        if s and s.get("verdict"):
            verdict = f"SOFA_SUMMARY {s.get('stage')}: {s.get('verdict')}"
        elif line.startswith("EXIT "):
            verdict = line.strip()
    return verdict


def refresh(settings: Settings) -> None:
    """Settle RUNNING rows: exit.json -> DONE; runner alive -> RUNNING; else LOST."""
    with db.connect(settings) as conn:
        rows = [db.row_dict(r) for r in conn.execute("SELECT * FROM jobs WHERE status='RUNNING'")]
        for job in rows:
            if job["origin"] == "external":
                if not procs.alive(job["child_pid"], job["child_create_time"]):
                    conn.execute(
                        "UPDATE jobs SET status='ENDED', ended_utc=?, note=? WHERE id=?",
                        (utc_now_iso(), "zniknął z ps (kod wyjścia nieznany - proces spoza panelu)", job["id"]),
                    )
                continue
            job_file = _sidecar(settings, job, ".job.json")
            if job_file.exists() and job["child_pid"] is None:
                try:
                    info = json.loads(job_file.read_text(encoding="utf-8"))
                    conn.execute(
                        "UPDATE jobs SET child_pid=?, child_pgid=?, child_create_time=? WHERE id=?",
                        (info.get("pid"), info.get("pgid"), info.get("create_time"), job["id"]),
                    )
                except (OSError, ValueError):
                    pass
            exit_file = _sidecar(settings, job, ".exit.json")
            if exit_file.exists():
                try:
                    info = json.loads(exit_file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    info = {}
                code = info.get("exit")
                aborted = isinstance(code, int) and code < 0
                conn.execute(
                    "UPDATE jobs SET status=?, exit_code=?, ended_utc=? WHERE id=?",
                    ("ABORTED" if aborted else "DONE", code, info.get("ended_utc"), job["id"]),
                )
                continue
            if procs.alive(job["runner_pid"], job["runner_create_time"], "sofa_control.runner"):
                continue
            verdict = verdict_from_log(settings.repo_root / job["log_path"]) if job["log_path"] else None
            conn.execute(
                "UPDATE jobs SET status='LOST', ended_utc=?, note=? WHERE id=?",
                (utc_now_iso(), f"ZGUBIONY: nadzorca nie żyje, brak .exit.json; z logu: {verdict or 'brak werdyktu'}",
                 job["id"]),
            )


def list_jobs(
    settings: Settings, date: str | None = None, status: str | None = None, limit: int = 200
) -> list[dict[str, Any]]:
    q, args = "SELECT * FROM jobs", []
    where = []
    if date:
        where.append("date=?")
        args.append(date)
    if status:
        where.append("status=?")
        args.append(status)
    if where:
        q += " WHERE " + " AND ".join(where)
    q += " ORDER BY started_utc DESC LIMIT ?"
    args.append(str(limit))
    with db.connect(settings) as conn:
        return [db.row_dict(r) for r in conn.execute(q, args)]


def get_job(settings: Settings, job_id: str) -> dict[str, Any] | None:
    with db.connect(settings) as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return db.row_dict(row) if row else None


def abort(settings: Settings, job_id: str) -> str:
    refresh(settings)
    job = get_job(settings, job_id)
    if job is None:
        raise JobRefused("Nie ma takiego joba.")
    if job["origin"] != "panel":
        raise JobRefused("To proces spoza panelu - panel go nie przerywa.")
    cmd = commands.get(job["command_id"])
    if cmd is None or not cmd.abortable:
        raise JobRefused("Job piszący - bez guzika Przerwij. Przerwij z terminala, jeśli musisz (plan D5).")
    if job["status"] != "RUNNING":
        raise JobRefused(f"Job nie trwa ({job['status']}).")
    pgid, ctime = job.get("child_pgid"), job.get("child_create_time")
    if not pgid or not procs.alive(int(pgid), ctime):
        raise JobRefused("Proces dziecka jeszcze nie wystartował albo już nie żyje.")
    os.killpg(int(pgid), signal.SIGTERM)
    with db.connect(settings) as conn:
        conn.execute("UPDATE jobs SET note=? WHERE id=?", (f"przerwany z panelu {utc_now_iso()}", job_id))
    return "Wysłano SIGTERM do grupy procesu joba."


def record_external(settings: Settings) -> None:
    """ps scan: live scripts/sofa processes not started by the panel become rows."""
    refresh(settings)
    mine = panel_pids(settings)
    with db.connect(settings) as conn:
        known = {
            (r["child_pid"], round(r["child_create_time"] or 0))
            for r in conn.execute(
                "SELECT child_pid, child_create_time FROM jobs WHERE origin='external' AND status='RUNNING'"
            )
        }
        for p in procs.scan():
            if locks.descends_from(p.pid, mine) or (p.pid, round(p.started)) in known or locks.under_loop(p.pid):
                continue
            if p.script in locks.LOOP_SCRIPTS or p.script == "bridge_server.py":
                continue
            jid = f"ext-{p.pid}-{int(p.started)}"
            res = sorted(locks.external_resources(p.script, p.date))
            conn.execute(
                "INSERT OR IGNORE INTO jobs (id, command_id, title, effect, date, argv, cwd, child_pid,"
                " child_create_time, started_utc, status, resources, origin) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    jid, p.script.removesuffix(".py"), p.script, "EXTERNAL", p.date, json.dumps(p.cmdline.split()),
                    "", p.pid, p.started, _iso(p.started), "RUNNING", json.dumps(res), "external",
                ),
            )


def _iso(ts: float) -> str:
    from datetime import UTC, datetime

    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
