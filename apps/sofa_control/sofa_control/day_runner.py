"""The day runner (plan section 2, K9 / K10): sofa-day's run order as a deterministic
state machine over what the day shows - artifacts, logs, the ps scan, the panel's own jobs.

One planner, two modes:
- ``shadow`` (phase B): watches the real day (run by /sofa-day) and records, per step,
  when the panel WOULD have started it and when it really started / ended. It starts
  nothing (day_status is read through the panel's cache, offline).
- ``execute`` (phase C, behind execute_enabled): starts each READY step as a panel job.

``evaluate(obs, run)`` is pure: the same snapshot gives the same decisions, so the tests
replay real 12-06 / 12-07 days. A stop is a ``STOP`` view (the operator's decision);
in shadow it is recorded ("/sofa-day would stop here") and the watch goes on.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import daystate, db, jobs, live, parsers, procs, rebuild_rules, status
from .config import Settings, settings_from_json
from .dates import shift, utc_now_iso

POLL_S = {"shadow": 5.0, "execute": 15.0}
LATE_START_HOUR = 9  # sofa-day: never after 09:00Z on a full day
STEP_IDS = (
    "BRIDGE", "SETTLE", "BOARD", "PAPER", "BRIDGE_PART", "LOOPS", "RESOLVE", "FITS", "COVERAGE",
    "SP_SHADOW", "SP_CS2", "SP_CS2_NEXT", "SP_BRIDGE", "SP_IDENTITY", "REBUILD", "VERIFY", "STATUS",
    "CLOSING", "BOOSTS", "ICLOUD", "REPORT",
)
TITLES = {
    "BRIDGE": "0 Mostek", "SETTLE": "1 Rozliczenie D-1", "BOARD": "2 BOARD", "PAPER": "1c Test papierowy",
    "BRIDGE_PART": "1a Mostek: historia", "LOOPS": "1b Pętle", "RESOLVE": "2 RESOLVE..COUPON", "FITS": "1a Fity",
    "COVERAGE": "2 Pokrycie rynków", "SP_SHADOW": "4 SHADOW", "SP_CS2": "4 CS2", "SP_CS2_NEXT": "4 CS2 (D+1)",
    "SP_BRIDGE": "4 Mostek przed tożsamościami", "SP_IDENTITY": "4 SPORT_IDENTITY", "REBUILD": "7 Przebudowa i druk",
    "VERIFY": "8 Weryfikacja", "STATUS": "9 Status dnia", "CLOSING": "9 capture_closing", "BOOSTS": "9 Boosty",
    "ICLOUD": "9 Kopia iCloud", "REPORT": "Raport",
}
# What the operator does on a stop (sofa-day sections), shown on the failure screen.
HINTS = {
    "BRIDGE": "sofa-day 0: exit 2 = Chrome otwarty bez flag - zamknij go (Cmd+Q), potem Ponów. Martwa karta = "
              "nic, co pyta Sofascore, nie ruszy. Panel nigdy nie zamyka Chrome.",
    "SETTLE": "sofa-settler: MISMATCH w ledgerze to defekt - nigdy nie 'naprawiaj' wiersza; nazwij go w raporcie.",
    "BOARD": "sofa-day 2: BOARD pyta tylko Superbet; FAILED = sprawdź log i ponów.",
    "RESOLVE": "sofa-day 2: FAILED etap pomija resztę; jedno ponowienie --from-stage <etap> z tym samym run_id. "
               "Drugie FAILED = decyzja operatora. Cichy SHEET do 10 min to norma - nigdy kill.",
    "BRIDGE_PART": "sofa-day 1a: brak BRIDGE_PART_DONE i brak procesu = blok przerwany; RESOLVE czeka.",
    "FITS": "sofa-day 1a: EXIT 2 = fit_line_evidence padł, dzień na wczorajszym pliku (powiedz to).",
    "SP_IDENTITY": "sofa-day 4: 403 zatrzymuje krok - NIE ponawiać na odmowę. Odczekaj, sprawdź mostek, potem ponów.",
    "SP_BRIDGE": "sofa-day 4: ensure_bridge exit 2 przed SPORT_IDENTITY = stop, powiedz operatorowi.",
    "REBUILD": "sofa-rebuild: FAILED = zobacz log kroku; nigdy etapy ręcznie. Plan nieważny = odśwież dry-run.",
    "VERIFY": "sofa-day 8: merge odmówił 3 razy albo defekt audytu po dodatkowej przebudowie = poprawka kodu.",
    "STATUS": "sofa-day 9: coupon BROKEN -> rebuild_day.py; ledger MISMATCH -> defekt; clv ABSENT -> capture_closing.",
}
SETTLE_SCRIPTS = {
    "run_settle.py", "settle_shadow.py", "settle_cs2.py", "audit_settle_identity.py", "resettle_sweep.py",
    "regrade_settled.py", "record_results.py", "audit_ledger.py", "audit_clv.py", "audit_settlement.py",
    "audit_day_deep.py", "audit_niches.py", "audit_shadow.py", "audit_cs2.py",
}


# --------------------------------------------------------------------------- snapshot
@dataclass
class Obs:
    date: str
    now: datetime
    day: daystate.DayState
    loops: dict[str, live.LoopTile]
    bridge: live.BridgeTile
    jobs: list[dict[str, Any]]  # panel + external rows of D-1 / D / D+1 / undated, newest first
    scan: list[procs.SofaProc]
    mtime: dict[str, float | None]
    status: parsers.DayStatus | None = None
    report_text: str = ""
    report_rel: str | None = None
    fitted_before: str | None = None

    @property
    def prev(self) -> str:
        return shift(self.date, -1)

    @property
    def day_start(self) -> float:
        return datetime.fromisoformat(f"{self.date}T00:00:00+00:00").timestamp()


WATCHED = {
    "settled_prev": "{prev}/07_settled.json", "results_prev": "{prev}/13_results.json",
    "paper_prev": "paper/bb_handicap/{prev}.json", "offer": "{d}/04_offer.json",
    "coverage": "{d}/market_coverage.json", "sport_fixtures": "{d}/sport_fixtures.json",
    "rebuild_bg": "{d}/rebuild_bg.log", "printed": "{d}/12_printed.json", "boosts": "{d}/10_boosts.json",
    "reads": "{d}/reads.json", "vetoes": "{d}/vetoes.json", "resolve_log": "{d}/pipeline_resolve.log",
}


def _mtime(p: Path) -> float | None:
    try:
        return p.stat().st_mtime
    except OSError:
        return None


_fit_cache: dict[str, tuple[float, str | None]] = {}


def fitted_before(settings: Settings) -> str | None:
    p = settings.repo_root / "config" / "sofa_superbet_line_evidence.json"
    m = _mtime(p)
    if m is None:
        return None
    hit = _fit_cache.get(str(p))
    if hit and hit[0] == m:
        return hit[1]
    try:
        value = (json.loads(p.read_text(encoding="utf-8")).get("fitted_from") or {}).get("before")
    except (OSError, ValueError):
        value = None
    _fit_cache[str(p)] = (m, value)
    return str(value) if value else None


def observe(settings: Settings, date: str, now: datetime | None = None, with_status: bool = True) -> Obs:
    now = now or datetime.now(UTC)
    scan = procs.scan()
    day = daystate.build(settings, date, live=scan)
    prev = shift(date, -1)
    mt = {k: _mtime(settings.runs_dir / v.format(d=date, prev=prev)) for k, v in WATCHED.items()}
    rows: list[dict[str, Any]] = []
    for d in (prev, date, shift(date, 1), None):
        rows += jobs.list_jobs(settings, date=d, limit=400) if d else _undated(settings)
    rows.sort(key=lambda r: str(r.get("started_utc") or ""), reverse=True)
    report = daystate_report(settings, date)
    o = Obs(
        date=date, now=now, day=day, loops={t.name: t for t in live.loops(settings, date, now)},
        bridge=live.bridge(settings), jobs=rows, scan=scan, mtime=mt,
        report_rel=report[0], report_text=report[1], fitted_before=fitted_before(settings),
    )
    o.mtime["report"] = report[2]
    if with_status and day.rebuild and day.rebuild.final:
        o.status = status.day_status(settings, date).status
    return o


def _undated(settings: Settings) -> list[dict[str, Any]]:
    with db.connect(settings) as conn:
        cur = conn.execute("SELECT * FROM jobs WHERE date IS NULL ORDER BY started_utc DESC LIMIT 200")
        return [db.row_dict(r) for r in cur]


def daystate_report(settings: Settings, date: str) -> tuple[str | None, str, float | None]:
    day = settings.day_dir(date)
    found = sorted(day.glob(f"{date}_weryfikacja*.md"), key=lambda p: p.stat().st_mtime) if day.is_dir() else []
    if not found:
        return None, "", None
    p = found[-1]
    return str(p.relative_to(settings.repo_root)), p.read_text(encoding="utf-8", errors="replace"), _mtime(p)


# --------------------------------------------------------------------------- run state
@dataclass
class Run:
    date: str
    mode: str  # shadow | execute
    created_utc: str = field(default_factory=utc_now_iso)
    jobs: dict[str, str] = field(default_factory=dict)  # step -> panel job id (execute)
    retries: dict[str, int] = field(default_factory=dict)
    first: dict[str, dict[str, str]] = field(default_factory=dict)  # step -> {state: first time seen}
    last: dict[str, str] = field(default_factory=dict)  # step -> last state
    decisions: list[dict[str, str]] = field(default_factory=list)
    late_confirmed: bool = False
    ended: str | None = None


@dataclass
class Action:
    command_id: str
    params: dict[str, str]


@dataclass
class View:
    id: str
    state: str  # WAITING | READY | RUNNING | DONE | SKIP | STOP
    reason: str
    actions: list[Action] = field(default_factory=list)
    job_id: str | None = None
    log: str | None = None

    @property
    def title(self) -> str:
        return TITLES[self.id]


def _ts(iso: str | None) -> float:
    if not iso:
        return 0.0
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _hm(ts: float | None) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%H:%MZ") if ts else "?"


def find_job(o: Obs, run: Run, step: str, command_id: str | None = None, script: str | None = None,
             args: tuple[str, ...] = (), date: str | None = None, since: float | None = None) -> dict[str, Any] | None:
    """The step's panel job (execute), else the newest row (panel or ps-scanned) that matches."""
    jid = run.jobs.get(step)
    if jid:
        for r in o.jobs:
            if r["id"] == jid:
                return r
    since = o.day_start if since is None else since
    for r in o.jobs:
        if _ts(r.get("started_utc")) < since:
            continue
        if date is not None and r.get("date") not in (date, None):
            continue
        if command_id and r.get("command_id") == command_id and r.get("origin") == "panel":
            return r
        if script:
            argv = [str(a) for a in (r.get("argv") or [])]
            names = {a.rsplit("/", 1)[-1] for a in argv}
            if script in names and all(a in argv for a in args):
                return r
    return None


def job_state(row: dict[str, Any]) -> tuple[str, int | None]:
    """RUNNING / ENDED (ps-scanned, exit unknown) / DONE (exit known) / LOST / ABORTED."""
    return str(row["status"]), row.get("exit_code")


def _alive(o: Obs, script: str, date: str | None = None, only: str | None = None) -> bool:
    for p in o.scan:
        if p.script != script or (date and p.date not in (date, None)):
            continue
        if only and (f"--only {only}" if not only.startswith("--") else only) not in p.cmdline:
            continue
        return True
    return False


# --------------------------------------------------------------------------- the planner
def evaluate(o: Obs, run: Run) -> list[View]:
    v: dict[str, View] = {}

    def done(sid: str) -> bool:
        return sid in v and v[sid].state in ("DONE", "SKIP")

    v["BRIDGE"] = _bridge(o, run)
    v["SETTLE"] = _settle(o, run) if done("BRIDGE") else View("SETTLE", "WAITING", "czeka na mostek (krok 0)")
    v["BOARD"] = _board(o, run) if done("BRIDGE") else View("BOARD", "WAITING", "czeka na mostek (krok 0)")
    v["PAPER"] = _paper(o, run) if done("SETTLE") else View("PAPER", "WAITING", "po rozliczeniu D-1 (1c)")
    v["BRIDGE_PART"] = (_bridge_part(o, run) if done("PAPER")
                        else View("BRIDGE_PART", "WAITING", "po teście papierowym (1c -> 1a)"))
    v["LOOPS"] = _loops(o, run) if done("SETTLE") else View("LOOPS", "WAITING", "po rozliczeniu D-1 (1b)")
    if done("SETTLE") and done("BOARD") and done("BRIDGE_PART"):
        v["RESOLVE"] = _resolve(o, run)
    else:
        v["RESOLVE"] = View("RESOLVE", "WAITING", "czeka na: rozliczenie D-1, BOARD (run_id) i BRIDGE_PART_DONE")
    resolve_started = v["RESOLVE"].state in ("RUNNING", "DONE", "STOP")
    v["FITS"] = (_fits(o, run) if done("BRIDGE_PART") and resolve_started
                 else View("FITS", "WAITING", "obok RESOLVE (fity czytają DB mode=ro)"))
    v["COVERAGE"] = _coverage(o, run)
    sports_go = done("RESOLVE") and done("FITS")
    prev_sp: str | None = None
    for sid in ("SP_SHADOW", "SP_CS2", "SP_CS2_NEXT", "SP_BRIDGE", "SP_IDENTITY"):
        if not sports_go:
            v[sid] = View(sid, "WAITING", "po PIPELINE i EXIT fitów (sofa-day 4)")
        elif prev_sp and not done(prev_sp):
            v[sid] = View(sid, "WAITING", f"po {TITLES[prev_sp]}")
        else:
            v[sid] = _sport(o, run, sid)
        prev_sp = sid
    _infer_sports(o, v)
    v["REBUILD"] = (_rebuild(o, run) if done("SP_IDENTITY") and done("FITS")
                    else View("REBUILD", "WAITING", "po SPORT_IDENTITY i EXIT fitów (sofa-day 7)"))
    v["VERIFY"] = _verify(o, run) if done("REBUILD") else View("VERIFY", "WAITING", "po przebudowie (sofa-day 8)")
    after = done("VERIFY")
    v["STATUS"] = _status(o, run) if after else View("STATUS", "WAITING", "po weryfikacji (sofa-day 9)")
    v["CLOSING"] = _closing(o, run) if after else View("CLOSING", "WAITING", "po weryfikacji")
    v["BOOSTS"] = _boosts(o, run) if after else View("BOOSTS", "WAITING", "po weryfikacji")
    v["ICLOUD"] = _icloud(o, run) if after else View("ICLOUD", "WAITING", "po przebudowie / weryfikacji")
    _running_guard(o, run, v)
    rest_done = all(done(s) for s in STEP_IDS if s != "REPORT")
    v["REPORT"] = (View("REPORT", "DONE", "raport zapisany") if run.ended == "REPORT"
                   else View("REPORT", "READY" if rest_done else "WAITING",
                             "wszystkie kroki zakończone" if rest_done else "na końcu"))
    return [v[s] for s in STEP_IDS]


def _running_guard(o: Obs, run: Run, v: dict[str, View]) -> None:
    """Never start a step twice: a READY step whose own panel job still runs is RUNNING."""
    running = {r["id"] for r in o.jobs if r.get("status") == "RUNNING"}
    for key, jid in run.jobs.items():
        sid = key.split(":", 1)[0]
        if sid in v and v[sid].state == "READY" and jid in running:
            v[sid] = View(sid, "RUNNING", f"job {jid} trwa", job_id=jid)


def _from_job(sid: str, row: dict[str, Any], ok_codes: tuple[int, ...] = (0,), what: str = "") -> View:
    st, code = job_state(row)
    label = f"{what or row['title']} (job {row['id']}, od {str(row.get('started_utc') or '')[11:16]}Z)"
    if st == "RUNNING":
        return View(sid, "RUNNING", label, job_id=row["id"], log=row.get("log_path"))
    if st == "ENDED":
        return View(sid, "DONE", f"{label} - zakończony poza panelem (exit nieznany)", job_id=row["id"],
                    log=row.get("log_path"))
    if st == "DONE" and code in ok_codes:
        return View(sid, "DONE", f"{label} - exit {code}", job_id=row["id"], log=row.get("log_path"))
    return View(sid, "STOP", f"{label} - {st} exit {code}", job_id=row["id"], log=row.get("log_path"))


def _bridge(o: Obs, run: Run) -> View:
    row = find_job(o, run, "BRIDGE", "ensure_bridge", "ensure_bridge.py")
    if row:
        st, code = job_state(row)
        text = str(row.get("_text") or "")
        if st == "DONE" and code == 1:
            dead = any(ln.startswith("FAIL") or "tab may be closed" in ln for ln in text.splitlines())
            if dead:
                return View("BRIDGE", "STOP", "ensure_bridge exit 1: martwa karta - nic, co pyta Sofascore, nie ruszy",
                            job_id=row["id"], log=row.get("log_path"))
            return View("BRIDGE", "DONE", "ensure_bridge exit 1: mostek zdegradowany (dalej z etykietą)",
                        job_id=row["id"], log=row.get("log_path"))
        if st == "DONE" and code == 2:
            return View("BRIDGE", "STOP", "ensure_bridge exit 2: zamknij Chrome (Cmd+Q) i Ponów", job_id=row["id"],
                        log=row.get("log_path"))
        return _from_job("BRIDGE", row, (0,), "ensure_bridge")
    if run.mode == "shadow" and o.bridge.state == "OK":
        return View("BRIDGE", "DONE", f"/health: {o.bridge.label} {o.bridge.detail}".strip())
    if run.mode == "shadow" and o.day.board and o.day.board.final:
        return View("BRIDGE", "DONE", f"wnioskowane: BOARD już przeszedł (/health teraz: {o.bridge.state})")
    return View("BRIDGE", "READY", "zawsze pierwszy (sofa-day 0)", [Action("ensure_bridge", {"date": o.date})])


def _settle(o: Obs, run: Run) -> View:
    row = find_job(o, run, "SETTLE", "settle_flow")
    if row:
        st, code = job_state(row)
        text = str(row.get("_text") or "")
        if st == "DONE" and code == 1 and "FLOW_STOP" in text:
            stop = next((ln for ln in text.splitlines() if ln.startswith("FLOW_STOP")), "FLOW_STOP")
            return View("SETTLE", "STOP", stop, job_id=row["id"], log=row.get("log_path"))
        return _from_job("SETTLE", row, (0,), "lista settlera")
    settled, results = o.mtime.get("settled_prev"), o.mtime.get("results_prev")
    busy = sorted({p.script for p in o.scan if p.script in SETTLE_SCRIPTS
                   or (p.script == "run_pipeline.py" and "SETTLE" in p.cmdline)})
    if busy:
        return View("SETTLE", "RUNNING", "widzę: " + ", ".join(busy) + " (poza panelem)")
    fresh = settled is not None and settled >= o.day_start
    recorded = results is not None and results >= o.day_start and (settled is None or results >= settled)
    if fresh and recorded:
        return View("SETTLE", "DONE", f"{o.prev}/07_settled.json {_hm(settled)}, 13_results.json {_hm(results)}")
    if fresh:
        return View("SETTLE", "RUNNING", f"07_settled.json {_hm(settled)}, bez record_results (13_results starszy)")
    return View("SETTLE", "READY", f"brak rozliczenia {o.prev} z dzisiejszego rana",
                [Action("settle_flow", {"date": o.date})])


def _board(o: Obs, run: Run) -> View:
    b = o.day.board
    if b and b.final:
        verdict = b.final.get("verdict")
        if verdict == "FAILED":
            return View("BOARD", "STOP", "BOARD FAILED", log=f"runs/sofa/{o.date}/pipeline_board.log")
        return View("BOARD", "DONE", f"run_id {b.run_id} · {verdict}", log=f"runs/sofa/{o.date}/pipeline_board.log")
    row = find_job(o, run, "BOARD", "board", "run_pipeline.py", ("--only", "BOARD"), date=o.date)
    if row and row["status"] == "RUNNING" or _alive(o, "run_pipeline.py", o.date, "BOARD"):
        return View("BOARD", "RUNNING", "BOARD w toku", log=f"runs/sofa/{o.date}/pipeline_board.log")
    if row and row["status"] == "DONE" and row.get("exit_code") == 2:
        return _from_job("BOARD", row)
    return View("BOARD", "READY", "po mostku, obok rozliczenia (tylko Superbet)", [Action("board", {"date": o.date})])


def _paper(o: Obs, run: Run) -> View:
    row = find_job(o, run, "PAPER", "paper", "paper_bb_handicap.py", ("--pending",))
    if row:
        v = _from_job("PAPER", row, (0, 1, 2), "paper_bb_handicap")
        if row.get("exit_code") == 1:
            v.reason += " (oczekujące mecze - nazwane, bez ponawiania)"
        return v
    m = o.mtime.get("paper_prev")
    if m and m >= o.day_start:
        return View("PAPER", "DONE", f"paper/bb_handicap/{o.prev}.json {_hm(m)}")
    if _alive(o, "paper_bb_handicap.py", o.prev):
        return View("PAPER", "RUNNING", "paper_bb_handicap w toku")
    return View("PAPER", "READY", "~20 s, przed blokiem mostka 1a", [Action("paper", {"date": o.date})])


def _bridge_part(o: Obs, run: Run) -> View:
    n = o.day.nodes["BRIDGE_PART"]
    if n.state in ("OK", "PARTIAL"):
        return View("BRIDGE_PART", "DONE", "BRIDGE_PART_DONE" + (f" · {n.detail}" if n.detail else ""), log=n.log)
    if n.state == "RUNNING":
        return View("BRIDGE_PART", "RUNNING", n.detail or "w toku", log=n.log)
    if n.state == "LOST":
        return View("BRIDGE_PART", "STOP", "blok przerwany: brak BRIDGE_PART_DONE i brak procesu", log=n.log)
    return View("BRIDGE_PART", "READY", "po 1c, przed RESOLVE (jeden użytkownik mostka)",
                [Action("bridge_part", {"date": o.date})])


def _loops(o: Obs, run: Run) -> View:
    missing = [name for name in ("cs2", "shadow")
               if name in o.loops and o.loops[name].state not in ("ALIVE", "QUIET", "DONE")]
    if not missing:
        return View("LOOPS", "DONE", " · ".join(f"{k}: {o.loops[k].state}" for k in ("cs2", "shadow") if k in o.loops))
    started = [find_job(o, run, "LOOPS:loop_" + m, "loop_" + m) for m in missing]
    if any(r and r["status"] == "RUNNING" for r in started):
        return View("LOOPS", "RUNNING", "pętla uruchomiona, czekam na pid")
    acts = [Action("loop_" + m, {"date": o.date}) for m in missing]
    states = ", ".join(f"{m}: {o.loops[m].state}" for m in missing)
    return View("LOOPS", "READY", f"pętla nie żyje ({states}) - uruchom (druga instancja odmawia exit 2)", acts)


def _resolve(o: Obs, run: Run) -> View:
    p = o.day.pipeline
    log = f"runs/sofa/{o.date}/pipeline_resolve.log"
    run_id = (o.day.board.run_id if o.day.board else None) or o.day.run_id
    failed = next((s for s in p.stages if s.verdict == "FAILED"), None) if p else None
    if p and p.final:
        if failed or o.day.incomplete:
            stage = failed.label.split(" (", 1)[0] if failed else "RESOLVE"  # --from-stage takes the stage name
            n = run.retries.get("RESOLVE", 0)
            if n >= 1:
                return View("RESOLVE", "STOP", f"{stage} FAILED drugi raz - decyzja operatora", log=log)
            return View("RESOLVE", "READY", f"{stage} FAILED -> jedno ponowienie --from-stage {stage}",
                        [Action("resolve", {"date": o.date, "stage": stage, "run_id": run_id or ""})], log=log)
        return View("RESOLVE", "DONE", f"PIPELINE {p.final.get('verdict')} · run_id {p.run_id}", log=log)
    alive = _alive(o, "run_pipeline.py", o.date, "--from-stage")
    if p and p.stages or alive:
        cur = p.current.label if p and p.current else "?"
        node = o.day.nodes.get("RESOLVE")
        if node and node.state == "LOST" and not alive:
            return View("RESOLVE", "STOP", f"{cur} bez żywego procesu - przerwany", log=log)
        return View("RESOLVE", "RUNNING", f"etap {cur}", log=log)
    if not run_id:
        return View("RESOLVE", "STOP", "brak run_id z BOARD (SOFA_SUMMARY)")
    return View("RESOLVE", "READY", f"rozliczenie i BRIDGE_PART_DONE są · run_id {run_id}",
                [Action("resolve", {"date": o.date, "stage": "RESOLVE", "run_id": run_id})], log=log)


def _fits(o: Obs, run: Run) -> View:
    n = o.day.nodes["FITS"]
    if n.state in ("OK", "PARTIAL", "FAILED"):
        why = n.detail
        if o.fitted_before and o.fitted_before < o.date:
            why += f" · UWAGA fitted_from.before = {o.fitted_before} (powinno {o.date})"
        if n.state == "FAILED":
            why += " · dzień na poprzednim pliku (powiedz to)"
        return View("FITS", "DONE", why, log=n.log)
    if n.state == "RUNNING":
        return View("FITS", "RUNNING", "fity w toku (bez EXIT)", log=n.log)
    if n.state == "LOST":
        return View("FITS", "STOP", "fity bez EXIT i bez procesu", log=n.log)
    return View("FITS", "READY", "obok RESOLVE", [Action("fits", {"date": o.date})])


def _coverage(o: Obs, run: Run) -> View:
    offer, cov = o.mtime.get("offer"), o.mtime.get("coverage")
    if cov and cov >= o.day_start:
        return View("COVERAGE", "DONE", f"market_coverage.json {_hm(cov)} (exit 1 = liczba UNCLASSIFIED, raport)")
    if not offer:
        return View("COVERAGE", "WAITING", "gdy jest 04_offer.json")
    row = find_job(o, run, "COVERAGE", "market_coverage", "report_market_coverage.py")
    if row:
        return _from_job("COVERAGE", row, (0, 1))
    return View("COVERAGE", "READY", "04_offer.json jest", [Action("market_coverage", {"date": o.date})])


SPORT_STEPS = {
    "SP_SHADOW": ("sport_shadow", "run_pipeline.py", ("--only", "SHADOW"), 0),
    "SP_CS2": ("sport_cs2", "run_pipeline.py", ("--only", "CS2"), 0),
    "SP_CS2_NEXT": ("sport_cs2_next", "run_pipeline.py", ("--only", "CS2"), 1),
    "SP_BRIDGE": ("ensure_bridge", "ensure_bridge.py", (), 0),
    "SP_IDENTITY": ("sport_identity", "run_pipeline.py", ("--only", "SPORT_IDENTITY"), 0),
}


def _pipeline_end(o: Obs) -> float:
    return _mtime_of_final(o) or o.day_start


def _mtime_of_final(o: Obs) -> float | None:
    return o.mtime.get("resolve_log") if o.day.pipeline and o.day.pipeline.final else None


def _sport(o: Obs, run: Run, sid: str) -> View:
    cid, script, args, shift_days = SPORT_STEPS[sid]
    date = shift(o.date, shift_days)
    since = _pipeline_end(o) - 600  # the step may start right as the pipeline ends
    row = find_job(o, run, sid, None if run.mode == "shadow" else cid, script, args,
                   date=None if script == "ensure_bridge.py" else date, since=since)
    if row:
        st, code = job_state(row)
        text = str(row.get("_text") or "")
        if sid == "SP_IDENTITY" and ("403" in text or code == 2):
            return View(sid, "STOP", f"SPORT_IDENTITY exit {code}" + (" · 403 - bez ponowień" if "403" in text else ""),
                        job_id=row["id"], log=row.get("log_path"))
        if sid == "SP_BRIDGE" and code == 2:
            return View(sid, "STOP", "ensure_bridge exit 2 przed SPORT_IDENTITY", job_id=row["id"])
        return _from_job(sid, row, (0, 1))
    return View(sid, "READY", f"run_pipeline {' '.join(args)} --date {date}".strip() if args else "ensure_bridge.py",
                [Action(cid, {"date": o.date})])


def _infer_sports(o: Obs, v: dict[str, View]) -> None:
    """Shadow: a short step the 5 s ps scan missed is inferred from a later one seen."""
    order = ["SP_SHADOW", "SP_CS2", "SP_CS2_NEXT", "SP_BRIDGE", "SP_IDENTITY"]
    seen = [i for i, s in enumerate(order) if v[s].state in ("RUNNING", "DONE", "STOP") and v[s].job_id]
    if not seen:
        sf = o.mtime.get("sport_fixtures")
        end = _mtime_of_final(o)
        if sf and end and sf > end and v["SP_SHADOW"].state != "WAITING":
            for s in order:
                v[s] = View(s, "DONE", f"wnioskowane: sport_fixtures.json {_hm(sf)} po końcu PIPELINE")
        return
    for s in order[: max(seen)]:
        if v[s].state in ("READY", "WAITING"):
            v[s] = View(s, "DONE", f"wnioskowane: późniejszy krok ({TITLES[order[max(seen)]]}) już ruszył")


def _rebuild(o: Obs, run: Run) -> View:
    rb = o.day.rebuild
    rb_m = o.mtime.get("rebuild_bg")
    end = _pipeline_end(o)
    log = f"runs/sofa/{o.date}/rebuild_bg.log"
    if rb and rb_m and rb_m > end:
        if rb.final:
            verdict = rb.final.get("verdict")
            if verdict == "FAILED":
                return View("REBUILD", "STOP", "przebudowa FAILED", log=log)
            return View("REBUILD", "DONE", f"REBUILD {verdict} · {_hm(rb_m)}", log=log)
        if _alive(o, "rebuild_day.py", o.date):
            cur = rb.current
            return View("REBUILD", "RUNNING", f"[{cur.index}/{cur.total}] {cur.name}" if cur else "w toku", log=log)
        return View("REBUILD", "STOP", "rebuild_bg.log bez SOFA_SUMMARY i bez procesu - przerwana", log=log)
    if _alive(o, "rebuild_day.py", o.date):
        return View("REBUILD", "RUNNING", "rebuild_day w toku", log=log)
    return _dry_then_rebuild(o, run, "REBUILD", end, "najpierw plan (--dry-run), potem przebudowa")


def _dry_then_rebuild(o: Obs, run: Run, sid: str, since: float, why: str) -> View:
    """sofa-rebuild: a fresh dry-run plan (<= 30 min, verdict DRY_RUN), then rebuild_day.py."""
    dry = find_job(o, run, f"{sid}:dry", "rebuild_dry", "rebuild_day.py", ("--dry-run",), date=o.date, since=since)
    if dry and dry["status"] == "RUNNING":
        return View(sid, "RUNNING", "plan przebudowy (dry-run)", job_id=dry["id"])
    if dry and dry["status"] == "DONE":
        summary = next((s for s in parsers.summaries(str(dry.get("_text") or "")) if s.get("stage") == "REBUILD"),
                       None)
        if rebuild_rules.dry_run_ok(dry, summary):
            return View(sid, "READY", f"{why}: plan świeży -> rebuild_day.py > rebuild_bg.log",
                        [Action("rebuild", {"date": o.date})], job_id=dry["id"])
        if summary and summary.get("refusal"):
            return View(sid, "STOP", f"plan odmówił: {summary.get('refusal')}", job_id=dry["id"])
    return View(sid, "READY", why, [Action("rebuild_dry", {"date": o.date})])


def _verify(o: Obs, run: Run) -> View:
    row = find_job(o, run, "VERIFY", "verify_flow")
    if row:
        text = str(row.get("_text") or "")
        if row["status"] == "DONE" and "FLOW_STOP" in text:
            stop = next((ln for ln in text.splitlines() if ln.startswith("FLOW_STOP")), "FLOW_STOP")
            return View("VERIFY", "STOP", stop, job_id=row["id"], log=row.get("log_path"))
        return _from_job("VERIFY", row, (0,), "weryfikacja")
    rep_m = o.mtime.get("report")
    if rep_m and rep_m > _pipeline_end(o):
        wrote = max(o.mtime.get("reads") or 0, o.mtime.get("vetoes") or 0) > rep_m
        changed = o.report_text.count("kurs zmieniony")
        broken = bool(o.status and (c := o.status.check("coupon")) and c.status == "BROKEN")
        need = wrote or changed or broken
        rb_m = o.mtime.get("rebuild_bg") or 0
        why = (f"raport {Path(o.report_rel or '').name} {_hm(rep_m)} · merge zapisał: {'tak' if wrote else 'nie'}"
               f" · 'kurs zmieniony' x{changed}")
        if not need:
            return View("VERIFY", "DONE", why + " · przebudowa pominięta (reguła sofa-day 8)")
        if rb_m > rep_m and o.day.rebuild and o.day.rebuild.final:
            return View("VERIFY", "DONE", why + f" · przebudowa po weryfikacji {_hm(rb_m)}")
        return View("VERIFY", "RUNNING", why + " · reguła: przebudować - czekam na rebuild_bg.log")
    if _alive(o, "merge_reads.py", o.date):
        return View("VERIFY", "RUNNING", "merge_reads w toku")
    return View("VERIFY", "READY", "weryfikator -> merge -> reguła przebudowy",
                [Action("verify_flow", {"date": o.date})])


def _status(o: Obs, run: Run) -> View:
    if o.status is None:
        return View("STATUS", "WAITING", "day_status po przebudowie")
    broken = [c for c in o.status.checks if c.status == "BROKEN"]
    for c in broken:
        if c.name == "coupon":
            if run.retries.get("STATUS", 0) >= 1:
                return View("STATUS", "STOP", f"coupon BROKEN po przebudowie: {c.detail[:200]}")
            if _alive(o, "rebuild_day.py", o.date):
                return View("STATUS", "RUNNING", "przebudowa po coupon BROKEN w toku")
            return _dry_then_rebuild(o, run, "STATUS", o.now.timestamp() - 1800,
                                     "coupon BROKEN -> rebuild_day.py (nigdy etap ręcznie)")
        if c.name == "ledger":
            return View("STATUS", "STOP", f"ledger BROKEN (MISMATCH) - defekt: {c.detail[:200]}")
        if c.name == "day_status":
            return View("STATUS", "STOP", f"day_status padł - defekt: {c.detail[:200]}")
    named = ", ".join(c.name for c in broken if c.name not in ("clv",))
    return View("STATUS", "DONE", f"day_status {o.status.verdict}" + (f" · do raportu: {named}" if named else ""))


def _closing(o: Obs, run: Run) -> View:
    if o.status is None:
        return View("CLOSING", "WAITING", "po day_status")
    warn = o.status.check("loop:capture_closing")
    clv = o.status.check("clv")
    need = (warn and warn.status in ("WARN", "BROKEN")) or (clv and clv.status == "BROKEN")
    if not need:
        return View("CLOSING", "SKIP", "capture_closing żyje (tylko na WARN loop:capture_closing / clv ABSENT)")
    if o.loops.get("closing") and o.loops["closing"].state == "ALIVE":
        return View("CLOSING", "DONE", "capture_closing żyje")
    row = find_job(o, run, "CLOSING", "capture_closing", "capture_closing.py", date=o.date)
    if row and row["status"] == "RUNNING":
        return View("CLOSING", "DONE", "capture_closing uruchomiony", job_id=row["id"])
    return View("CLOSING", "READY", "WARN loop:capture_closing -> capture_closing --loop (dziura CLV do raportu)",
                [Action("capture_closing", {"date": o.date})])


def _boosts(o: Obs, run: Run) -> View:
    b, rb = o.mtime.get("boosts"), o.mtime.get("printed")
    if b and rb and b >= rb - 60:
        return View("BOOSTS", "DONE", f"10_boosts.json {_hm(b)}")
    row = find_job(o, run, "BOOSTS", "boosts", "run_boosts.py", date=o.date, since=rb or o.day_start)
    if row:
        return _from_job("BOOSTS", row, (0, 1))
    return View("BOOSTS", "READY", "run_boosts.py po druku", [Action("boosts", {"date": o.date})])


def _icloud(o: Obs, run: Run) -> View:
    if o.status is None:
        return View("ICLOUD", "WAITING", "day_status icloud po przebudowie")
    c = o.status.check("icloud")
    if c is None:
        return View("ICLOUD", "DONE", "brak linii icloud w day_status - do raportu")
    if c.status == "OK":
        return View("ICLOUD", "DONE", "icloud OK (md5 lokalny = iCloud)")
    if c.status in ("SKIPPED", "NOT_CHECKED"):
        return View("ICLOUD", "DONE", f"icloud {c.status} - nazwane w raporcie")
    if run.retries.get("ICLOUD", 0) >= 1:
        return View("ICLOUD", "STOP", f"icloud {c.status} po ponownej kopii: {c.detail[:160]}")
    return View("ICLOUD", "READY", f"icloud {c.status} -> build_coupon_html.py i ponowny check",
                [Action("coupon_html", {"date": o.date})])


# --------------------------------------------------------------------------- the loop
class DayRunner:
    def __init__(self, settings: Settings, date: str, mode: str, out: Any = print,
                 poll_s: float | None = None) -> None:
        self.settings, self.out = settings, out
        self.poll_s = POLL_S[mode] if poll_s is None else poll_s
        self.run = Run(date=date, mode=mode)
        self.stop_file = stop_path(settings, date)
        self.refused: dict[str, str] = {}

    def decide(self, step: str, decision: str, reason: str) -> None:
        d = {"at": utc_now_iso(), "step": step, "decision": decision, "reason": reason}
        self.run.decisions.append(d)
        self.out("DECISION: " + json.dumps(d, ensure_ascii=False))

    def tick(self, now: datetime | None = None) -> list[View]:
        self._operator_retries()
        if self.run.mode == "shadow":
            jobs.record_external(self.settings)
        o = observe(self.settings, self.run.date, now)
        attach_texts(self.settings, o)
        views = evaluate(o, self.run)
        for view in views:
            key = f"{view.state}|{view.reason}" if view.state in ("READY", "STOP") else view.state
            if self.run.last.get(view.id) == key:
                continue
            self.run.last[view.id] = key
            self.run.first.setdefault(view.id, {}).setdefault(view.state, utc_now_iso())
            self.decide(view.id, self._verb(view), view.reason)
        if self.run.mode == "execute" and not self.stop_file.exists():
            self._execute(views)
        save(self.settings, self.run)
        return views

    def _operator_retries(self) -> None:
        """The failure screen's "Ponów krok" drops a file; the step is evaluated afresh."""
        for f in sorted(runs_dir(self.settings, self.run.date).glob("retry_*")):
            sid = f.name.removeprefix("retry_")
            f.unlink(missing_ok=True)
            if sid not in TITLES:
                continue
            for key in [k for k in self.run.jobs if k.split(":", 1)[0] == sid]:
                del self.run.jobs[key]
            self.run.retries.pop(sid, None)
            self.run.last.pop(sid, None)
            self.decide(sid, "ponów (operator)", "krok liczony od nowa")

    def _verb(self, view: View) -> str:
        shadow = self.run.mode == "shadow"
        return {
            "READY": "uruchomiłbym" if shadow else "uruchamiam",
            "RUNNING": "widzę: trwa" if shadow else "trwa",
            "DONE": "zakończone",
            "SKIP": "pomijam",
            "STOP": "STOP (sofa-day zatrzymałby się tu)" if shadow else "STOP - decyzja operatora",
            "WAITING": "czeka",
        }[view.state]

    def _execute(self, views: list[View]) -> None:
        for view in views:
            if view.state != "READY":
                continue
            if view.id == "REPORT":
                write_report(self.settings, self.run, views, final=True)
                self.run.ended = "REPORT"
                continue
            for act in view.actions:
                try:
                    started = jobs.start(self.settings, act.command_id, act.params)
                except jobs.JobRefused as exc:
                    if self.refused.get(view.id) != str(exc):
                        self.refused[view.id] = str(exc)
                        self.decide(view.id, "czekam (blokada)", str(exc))
                    continue
                self.refused.pop(view.id, None)
                self.run.jobs[job_key(view.id, act.command_id)] = started.job_id
                if counts_retry(view, act):
                    self.run.retries[view.id] = self.run.retries.get(view.id, 0) + 1
                self.decide(view.id, "uruchomione", f"{act.command_id} -> job {started.job_id}")

    def loop(self, deadline: datetime) -> int:
        self.decide("START", f"tryb {self.run.mode}", f"dzień {self.run.date}")
        while True:
            views = self.tick()
            if self.stop_file.exists():
                self.decide("KONIEC", "zatrzymany przez operatora", "plik stop")
                break
            report = next(v for v in views if v.id == "REPORT")
            if report.state == "READY" and self.run.mode == "shadow":
                write_report(self.settings, self.run, views, final=False)
                self.run.ended = "REPORT"
                self.decide("REPORT", "zapisany", str(report_path(self.settings, self.run)))
                break
            if self.run.ended == "REPORT":
                break
            if datetime.now(UTC) > deadline:
                self.decide("KONIEC", "termin", f"po {deadline:%Y-%m-%d %H:%MZ}")
                break
            time.sleep(self.poll_s)
        save(self.settings, self.run)
        self.out("FLOW_DONE: przebieg dnia " + self.run.date)
        return 0


def job_key(sid: str, command_id: str) -> str:
    if command_id == "rebuild_dry":
        return f"{sid}:dry"
    if sid == "LOOPS":
        return f"LOOPS:{command_id}"
    return sid


def counts_retry(view: View, act: Action) -> bool:
    """The rules' one retry: RESOLVE --from-stage after a FAILED stage, the coupon-BROKEN
    rebuild, the iCloud re-copy (plan 2 / 2b)."""
    if view.id == "RESOLVE":
        return act.params.get("stage") not in (None, "", "RESOLVE") or "FAILED" in view.reason
    if view.id == "STATUS":
        return act.command_id == "rebuild"
    return view.id == "ICLOUD"


def attach_texts(settings: Settings, o: Obs) -> None:
    """Log tails of the jobs the planner reads (exit-line and refusal rules)."""
    for r in o.jobs[:200]:
        if r.get("status") == "RUNNING" or not r.get("log_path"):
            continue
        p = settings.repo_root / str(r["log_path"])
        if r.get("command_id") in ("ensure_bridge", "settle_flow", "verify_flow", "sport_identity", "rebuild_dry") \
                or "run_pipeline.py" in " ".join(str(a) for a in r.get("argv") or []):
            try:
                r["_text"] = p.read_text(encoding="utf-8", errors="replace")[-200_000:]
            except OSError:
                r["_text"] = ""


def runs_dir(settings: Settings, date: str) -> Path:
    return settings.state_dir / "day_runs" / date


def stop_path(settings: Settings, date: str) -> Path:
    return runs_dir(settings, date) / "stop"


def save(settings: Settings, run: Run) -> None:
    state = {k: v for k, v in asdict(run).items() if k != "decisions"}
    with db.connect(settings) as conn:
        conn.execute(
            "INSERT INTO day_runs (date, mode, created_utc, updated_utc, state, decisions) VALUES (?,?,?,?,?,?)"
            " ON CONFLICT(date, mode, created_utc) DO UPDATE SET updated_utc=excluded.updated_utc,"
            " state=excluded.state, decisions=excluded.decisions",
            (run.date, run.mode, run.created_utc, utc_now_iso(), json.dumps(state), json.dumps(run.decisions)),
        )


def latest(settings: Settings, date: str) -> dict[str, Any] | None:
    with db.connect(settings) as conn:
        row = conn.execute("SELECT * FROM day_runs WHERE date=? ORDER BY updated_utc DESC LIMIT 1", (date,)).fetchone()
    if row is None:
        return None
    d = dict(row)
    d["state"] = json.loads(d["state"])
    d["decisions"] = json.loads(d["decisions"])
    return d


def timeline(run_row: dict[str, Any]) -> list[dict[str, str]]:
    """Per step: when the panel saw it READY ("would start"), RUNNING and DONE - the phase-B comparison."""
    first = run_row["state"].get("first") or {}
    out = []
    for sid in STEP_IDS:
        f = first.get(sid) or {}
        ready, running, done_at = f.get("READY"), f.get("RUNNING"), f.get("DONE") or f.get("SKIP")
        lag = ""
        if ready and (running or done_at):
            seconds = _ts(running or done_at) - _ts(ready)
            lag = f"{seconds / 60:+.0f} min"
        out.append({"id": sid, "title": TITLES[sid], "ready": ready or "", "running": running or "",
                    "done": done_at or "", "stop": f.get("STOP") or "", "lag": lag,
                    "last": (run_row["state"].get("last") or {}).get(sid, "")})
    return out


def report_path(settings: Settings, run: Run) -> Path:
    if run.mode == "execute":
        return settings.day_dir(run.date) / f"{run.date}_panel_raport.md"
    return runs_dir(settings, run.date) / f"{run.date}_raport_cien.md"


def write_report(settings: Settings, run: Run, views: list[View], final: bool) -> Path:
    """The day's report from the artifacts and the decisions (numbers only from files)."""
    o = observe(settings, run.date, with_status=True)
    lines = [f"# Dzień {run.date} - raport panelu ({'wykonanie' if run.mode == 'execute' else 'cień'})", ""]
    st = o.status
    lines.append(f"**STATUS:** day_status {st.verdict if st else 'brak'}")
    if st:
        for c in st.checks:
            if c.status not in ("OK",):
                lines.append(f"- {c.status} `{c.name}` {c.detail}")
    lines += ["", "## Kroki", "", "| krok | stan | powód |", "|---|---|---|"]
    for v in views:
        lines.append(f"| {v.title} | {v.state} | {v.reason.replace('|', '/')} |")
    lines += ["", "## Decyzje", ""]
    lines += [f"- {d['at']} **{d['step']}** {d['decision']}: {d['reason']}" for d in run.decisions[-200:]]
    path = report_path(settings, run)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def late_start(date: str, now: datetime | None = None) -> bool:
    """sofa-day: never after 09:00Z on a full day (only for today's date)."""
    now = now or datetime.now(UTC)
    start = datetime.fromisoformat(f"{date}T00:00:00+00:00")
    return now >= start + timedelta(hours=LATE_START_HOUR) and now < start + timedelta(days=1)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--mode", choices=["shadow", "execute"], required=True)
    ap.add_argument("--settings", required=True)
    args = ap.parse_args(argv)
    settings = settings_from_json(Path(args.settings).read_text(encoding="utf-8"))
    if args.mode == "execute" and not settings.execute_enabled:
        print("FLOW_STOP: execute_enabled=false", flush=True)
        return 1
    stop_path(settings, args.date).unlink(missing_ok=True)
    runner = DayRunner(settings, args.date, args.mode, out=lambda s: print(s, flush=True))
    deadline = datetime.fromisoformat(f"{args.date}T00:00:00+00:00") + timedelta(days=1, hours=5)
    return runner.loop(deadline)


if __name__ == "__main__":
    sys.exit(main())
