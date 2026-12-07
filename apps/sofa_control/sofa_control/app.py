"""FastAPI application: pages, fragments, actions."""

from __future__ import annotations

import asyncio
import contextlib
import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import (
    agents,
    catalogue,
    commands,
    coupon,
    dates,
    day_runner,
    daystate,
    db,
    diagram,
    flows,
    history,
    jobs,
    live,
    logstream,
    parsers,
    rebuild_rules,
    status,
)
from .config import Settings, load_settings, panel_token, settings_to_json
from .pipeline import read_tail
from .security import LocalGuard

PKG_DIR = Path(__file__).resolve().parent
def _ts_iso(iso: str) -> float:
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


SPORT_PL = {
    "football": "piłka", "tennis": "tenis", "hockey": "hokej", "basketball": "kosz",
    "volleyball": "siatka", "cs2": "CS2",
}

LOOP_LABELS = {
    "ALIVE": "żyje", "QUIET": "cisza > 1 h", "DONE": "zakończona", "DEAD": "martwa",
    "STOPPED": "zatrzymana sygnałem", "ABSENT": "brak",
}

DIAGNOSE_SECTIONS = {
    "rebuild": "7.", "rebuild_evening": "7.", "rebuild_dry": "7.", "merge": "8.", "merge_dry": "8.",
    "agent_verifier": "8.", "verify_flow": "8.", "day_status": "9.", "coupon_html": "9.", "boosts": "9.",
    "market_coverage": "2.",
}


def diagnose_section(command_id: str) -> str:
    return DIAGNOSE_SECTIONS.get(command_id, "9.")


def create_app(settings: Settings | None = None, scan_interval: float = 5.0) -> FastAPI:
    settings = settings or load_settings()
    token = panel_token(settings)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        task = asyncio.create_task(scan_loop()) if scan_interval > 0 else None
        yield
        if task:
            task.cancel()

    async def scan_loop() -> None:
        while True:
            with contextlib.suppress(Exception):
                await asyncio.to_thread(jobs.record_external, settings)
            await asyncio.sleep(scan_interval)

    app = FastAPI(title="Sofa Control", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(LocalGuard, settings=settings, token=token)
    app.mount("/static", StaticFiles(directory=PKG_DIR / "static"), name="static")
    templates = Jinja2Templates(directory=PKG_DIR / "templates")
    templates.env.globals.update(
        panel_token=token,
        execute_enabled=settings.execute_enabled,
        status_labels=status.STATUS_LABELS,
        sport_pl=SPORT_PL,
        state_labels=diagram.STATE_LABELS,
        loop_labels=LOOP_LABELS,
        repo_prefix=str(settings.repo_root) + "/",
    )
    templates.env.filters["utc"] = lambda ts: datetime.fromtimestamp(float(ts), UTC).strftime("%Y-%m-%d %H:%M:%SZ")
    templates.env.filters["md"] = agents.render_markdown
    templates.env.filters["hm"] = lambda iso: (str(iso)[11:19] + "Z") if iso else ""
    templates.env.globals["settings_execute"] = settings.execute_enabled
    templates.env.globals["state_pl"] = {
        "WAITING": "czeka", "READY": "gotowy", "RUNNING": "trwa", "DONE": "zrobione", "SKIP": "pominięty",
        "STOP": "STOP",
    }
    app.state.settings = settings
    app.state.templates = templates

    def page(request: Request, name: str, **ctx: Any) -> HTMLResponse:
        return templates.TemplateResponse(request, name, ctx)

    def check_date(date: str) -> str:
        if not dates.valid_date(date):
            raise HTTPException(status_code=404, detail="Zła data (YYYY-MM-DD).")
        return date

    @app.get("/")
    def root() -> RedirectResponse:
        return RedirectResponse(f"/day/{dates.today_utc()}", status_code=307)

    @app.get("/health")
    def health() -> JSONResponse:
        return JSONResponse({"ok": True, "execute_enabled": settings.execute_enabled})

    @app.get("/day/{date}", response_class=HTMLResponse)
    def day_page(request: Request, date: str) -> HTMLResponse:
        check_date(date)
        return page(
            request,
            "day.html",
            date=date,
            prev=dates.shift(date, -1),
            next=dates.shift(date, 1),
            today=dates.today_utc(),
            day_exists=settings.day_dir(date).is_dir(),
        )

    @app.get("/day/{date}/status", response_class=HTMLResponse)
    def day_status_fragment(request: Request, date: str, fresh: int = 0) -> Response:
        check_date(date)
        result = status.day_status(settings, date, fresh=bool(fresh))
        return page(
            request,
            "_status.html",
            date=date,
            result=result,
            groups=status.grouped(result.status),
        )

    @app.get("/day/{date}/board", response_class=HTMLResponse)
    def day_board(request: Request, date: str) -> HTMLResponse:
        check_date(date)
        st = daystate.build(settings, date)
        boxes, edges = diagram.layout(st)
        return page(
            request, "_board.html", st=st, boxes=boxes, edges=edges, view_w=diagram.VIEW_W, view_h=diagram.VIEW_H
        )

    @app.get("/day/{date}/coupon", response_class=HTMLResponse)
    def day_coupon(request: Request, date: str) -> HTMLResponse:
        check_date(date)
        return page(request, "_coupon.html", c=coupon.coupon_summary(settings, date))

    @app.get("/day/{date}/stage/{node_id}", response_class=HTMLResponse)
    def stage_page(request: Request, date: str, node_id: str) -> HTMLResponse:
        check_date(date)
        st = daystate.build(settings, date)
        if node_id not in st.nodes:
            raise HTTPException(status_code=404, detail="Nie ma takiego etapu.")
        return page(request, "stage.html", date=date, st=st, n=st.nodes[node_id])

    @app.get("/day/{date}/live", response_class=HTMLResponse)
    def day_live(request: Request, date: str) -> HTMLResponse:
        check_date(date)
        return page(request, "_live.html", date=date, bridge=live.bridge(settings), loops=live.loops(settings, date))

    def redirect(request: Request, url: str) -> Response:
        if request.headers.get("hx-request"):
            return Response(status_code=204, headers={"HX-Redirect": url})
        return RedirectResponse(url, status_code=303)

    @app.get("/day/{date}/actions", response_class=HTMLResponse)
    def day_actions(request: Request, date: str) -> HTMLResponse:
        check_date(date)
        holders = jobs.all_holders(settings)
        rows = []
        for cmd in commands.REGISTRY.values():
            if cmd.internal:
                continue
            blocked = commands_blocked(cmd, {"date": date}, holders)
            rows.append({"cmd": cmd, "blocked": blocked})
        recent = jobs.list_jobs(settings, date=date, limit=12)
        return page(request, "_actions.html", date=date, rows=rows, recent=recent, holders=holders)

    def commands_blocked(cmd: commands.Command, params: dict[str, str], holders: list[Any]) -> str | None:
        if cmd.gated and not settings.execute_enabled:
            return "Akcje piszące wyłączone (execute_enabled=false)."
        from .locks import conflicts, refusal_text

        hit = conflicts(cmd.resources(params), holders)
        return refusal_text(hit) if hit else None

    @app.post("/actions/{command_id}")
    def start_action(request: Request, command_id: str, date: str = Form(""), confirm: str = Form("")) -> Response:
        cmd = commands.get(command_id)
        if cmd is None or cmd.internal:
            raise HTTPException(status_code=404, detail="Nieznana komenda.")
        if cmd.needs_date:
            check_date(date)
        if command_id in ("rebuild", "rebuild_evening"):
            return HTMLResponse('<p class="err">Przebudowa tylko przez ekran planu (dry-run → Wykonaj).</p>', 409)
        if cmd.confirm and confirm != "1":
            return HTMLResponse(f'<p class="err">Wymaga potwierdzenia: {cmd.confirm}</p>', status_code=409)
        try:
            started = jobs.start(settings, command_id, {"date": date})
        except jobs.JobRefused as exc:
            return HTMLResponse(f'<p class="err">{exc}</p>', status_code=409)
        return redirect(request, f"/jobs/{started.job_id}")

    def latest_job(date: str, command_id: str) -> dict[str, Any] | None:
        found = [j for j in jobs.list_jobs(settings, date=date, limit=100) if j["command_id"] == command_id]
        return found[0] if found else None

    def dry_run_view(job: dict[str, Any] | None) -> dict[str, Any] | None:
        if job is None or not job.get("log_path"):
            return None
        path = settings.repo_root / job["log_path"]
        text = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
        rb = parsers.parse_rebuild_log(text)
        summary = next((x for x in parsers.summaries(text) if x.get("stage") == "REBUILD"), None)
        refused = [line for line in text.splitlines() if line.startswith("REFUSED")]
        age = rebuild_rules.age_minutes(job.get("ended_utc"))
        return {"job": job, "rb": rb, "summary": summary, "refused": refused, "age_min": age,
                "fresh": rebuild_rules.dry_run_ok(job, summary)}

    @app.get("/day/{date}/rebuild", response_class=HTMLResponse)
    def rebuild_page(request: Request, date: str) -> HTMLResponse:
        check_date(date)
        jobs.refresh(settings)
        refusal = commands.rebuild_refusal(settings, {"date": date})
        dry = dry_run_view(latest_job(date, "rebuild_dry"))
        holders = jobs.all_holders(settings)
        blocked = {cid: commands_blocked(commands.REGISTRY[cid], {"date": date}, holders)
                   for cid in ("rebuild", "rebuild_evening", "coupon_html", "boosts", "market_coverage", "rebuild_dry")}
        return page(request, "rebuild.html", date=date, refusal=refusal, dry=dry, blocked=blocked,
                    confirm_text=commands.REBUILD_CONFIRM, cmds=commands.REGISTRY,
                    max_age=rebuild_rules.DRY_RUN_MAX_AGE_MIN)

    @app.get("/day/{date}/rebuild/state", response_class=HTMLResponse)
    def rebuild_state(request: Request, date: str) -> HTMLResponse:
        check_date(date)
        path = settings.day_dir(date) / "rebuild_bg.log"
        rb = parsers.parse_rebuild_log(path.read_text(encoding="utf-8", errors="replace")) if path.exists() else None
        mtime = daystate.iso_mtime(path) if path.exists() else None
        return page(request, "_rebuild_state.html", date=date, rb=rb, mtime=mtime)

    @app.post("/day/{date}/rebuild/execute")
    def rebuild_execute(
        request: Request, date: str, dry_job: str = Form(""), kind: str = Form("rebuild"), confirm: str = Form("")
    ) -> Response:
        check_date(date)
        if kind not in ("rebuild", "rebuild_evening"):
            raise HTTPException(status_code=400)
        if confirm != "1":
            return HTMLResponse('<p class="err">Wymaga potwierdzenia.</p>', status_code=409)
        jobs.refresh(settings)
        job = jobs.get_job(settings, dry_job) if dry_job else None
        view = dry_run_view(job) if job and job["command_id"] == "rebuild_dry" and job["date"] == date else None
        if not view or not view["fresh"]:
            return HTMLResponse(
                f'<p class="err">Najpierw świeży plan: dry-run tego dnia zakończony DRY_RUN, nie starszy niż '
                f'{rebuild_rules.DRY_RUN_MAX_AGE_MIN} min.</p>', status_code=409)
        try:
            started = jobs.start(settings, kind, {"date": date})
        except jobs.JobRefused as exc:
            return HTMLResponse(f'<p class="err">{exc}</p>', status_code=409)
        return redirect(request, f"/jobs/{started.job_id}")

    def decisions_of(text: str) -> list[dict[str, Any]]:
        out = []
        for line in text.splitlines():
            if line.startswith("DECISION: "):
                with contextlib.suppress(ValueError):
                    out.append(json.loads(line[len("DECISION: "):]))
            elif line.startswith(("FLOW_STOP: ", "FLOW_DONE: ")):
                kind, _, msg = line.partition(": ")
                out.append({"at": "", "step": kind, "decision": "", "reason": msg})
        return out

    def job_text(job: dict[str, Any]) -> str:
        if not job.get("log_path"):
            return ""
        p = settings.repo_root / str(job["log_path"])
        return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""

    def write_flow_settings() -> Path:
        settings.state_dir.mkdir(parents=True, exist_ok=True)
        spath = Path(commands.flow_settings(settings))
        spath.write_text(settings_to_json(settings), encoding="utf-8")
        return spath

    # ------------------------------------------------------------ K9 / K10: the day runner
    def runner_job(date: str) -> dict[str, Any] | None:
        a, b = latest_job(date, "day_runner"), latest_job(date, "day_runner_shadow")
        found = [j for j in (a, b) if j]
        return max(found, key=lambda j: str(j["started_utc"])) if found else None

    @app.get("/day/{date}/runner", response_class=HTMLResponse)
    def runner_fragment(request: Request, date: str) -> HTMLResponse:
        check_date(date)
        jobs.refresh(settings)
        job = runner_job(date)
        row = day_runner.latest(settings, date)
        live_run = day_runner.Run(date=date, mode="shadow")
        if row:
            live_run.jobs = dict(row["state"].get("jobs") or {})
            live_run.retries = dict(row["state"].get("retries") or {})
            live_run.mode = row["mode"]
        obs = day_runner.observe(settings, date)
        day_runner.attach_texts(settings, obs)
        views = day_runner.evaluate(obs, live_run)
        stops = []
        for v in views:
            if v.state != "STOP":
                continue
            tail = ""
            if v.log:
                with contextlib.suppress(OSError):
                    tail = "\n".join(read_tail(settings.repo_root / v.log, 40_000).splitlines()[-30:])
            stops.append({"view": v, "tail": tail, "hint": day_runner.HINTS.get(v.id, "")})
        running = bool(job and job["status"] == "RUNNING")
        executing = running and job is not None and job["command_id"] == "day_runner"
        built = (settings.day_dir(date) / "11_coupon.json").exists()
        late = day_runner.late_start(date) and not built
        report = None
        if row:
            rp = day_runner.report_path(settings, day_runner.Run(date=date, mode=row["mode"]))
            report = str(rp) if rp.exists() else None
        return page(request, "_runner.html", date=date, job=job, row=row, views=views, stops=stops,
                    running=running, executing=executing, late=late, report=report,
                    timeline=day_runner.timeline(row) if row else [],
                    decisions=(row["decisions"][-40:][::-1] if row else []))

    @app.post("/day/{date}/runner/start")
    def runner_start(request: Request, date: str, mode: str = Form("shadow"), confirm: str = Form(""),
                     late_ok: str = Form("")) -> Response:
        check_date(date)
        if mode not in ("shadow", "execute"):
            raise HTTPException(status_code=400)
        if mode == "execute":
            if confirm != "1":
                return HTMLResponse('<p class="err">Wymaga potwierdzenia.</p>', status_code=409)
            built = (settings.day_dir(date) / "11_coupon.json").exists()
            if day_runner.late_start(date) and not built and late_ok != "1":
                return HTMLResponse(
                    '<p class="err">Po 09:00Z na dzień pełny (sofa-day: "nigdy po 09:00Z") - zaznacz, że świadomie '
                    "startujesz późno; raport poda udział meczów już rozpoczętych.</p>", status_code=409)
        write_flow_settings()
        cid = "day_runner" if mode == "execute" else "day_runner_shadow"
        try:
            started = jobs.start(settings, cid, {"date": date})
        except jobs.JobRefused as exc:
            return HTMLResponse(f'<p class="err">{exc}</p>', status_code=409)
        return redirect(request, f"/jobs/{started.job_id}")

    @app.post("/day/{date}/runner/stop")
    def runner_stop(request: Request, date: str) -> Response:
        check_date(date)
        p = day_runner.stop_path(settings, date)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(dates.utc_now_iso(), encoding="utf-8")
        return HTMLResponse('<p class="ok">Zatrzymanie po bieżącym kroku - trwające joby kończą się same.</p>')

    @app.post("/day/{date}/runner/retry/{step}")
    def runner_retry(request: Request, date: str, step: str, confirm: str = Form("")) -> Response:
        check_date(date)
        if step not in day_runner.TITLES:
            raise HTTPException(status_code=404)
        job = runner_job(date)
        if not (job and job["status"] == "RUNNING" and job["command_id"] == "day_runner"):
            return HTMLResponse('<p class="err">Ponowienie tylko przy przebiegu w trybie wykonania.</p>', 409)
        if confirm != "1":
            return HTMLResponse('<p class="err">Wymaga potwierdzenia.</p>', status_code=409)
        p = day_runner.runs_dir(settings, date) / f"retry_{step}"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(dates.utc_now_iso(), encoding="utf-8")
        return HTMLResponse(f'<p class="ok">{day_runner.TITLES[step]}: ponowienie przy następnym kroku przebiegu.</p>')

    # ------------------------------------------------------------ K12: conversations
    def talk_turns(session_id: str) -> list[dict[str, Any]]:
        with db.connect(settings) as conn:
            rows = [dict(r) for r in conn.execute(
                "SELECT * FROM agent_runs WHERE session_id=? ORDER BY created_utc", (session_id,))]
        jobs.refresh(settings)
        out = []
        for r in rows:
            job = jobs.get_job(settings, r["job_id"])
            view = agents.parse_stream(job_text(job)) if job else agents.StreamView()
            if job and job["status"] != "RUNNING" and r.get("cost_usd") is None and view.result is not None:
                with db.connect(settings) as conn:
                    conn.execute("UPDATE agent_runs SET cost_usd=?, result=? WHERE job_id=?",
                                 (view.cost_usd, view.result, r["job_id"]))
            out.append({"row": r, "job": job, "view": view})
        return out

    def start_turn(request: Request, date: str, agent: str, command_id: str, argv: list[str], session_id: str,
                   prompt: str) -> Response:
        try:
            started = jobs.start(settings, command_id, {"date": date}, argv_override=argv)
        except jobs.JobRefused as exc:
            return HTMLResponse(f'<p class="err">{exc}</p>', status_code=409)
        with db.connect(settings) as conn:
            conn.execute(
                "INSERT INTO agent_runs (job_id, agent, session_id, date, prompt, created_utc) VALUES (?,?,?,?,?,?)",
                (started.job_id, agent, session_id, date, prompt, dates.utc_now_iso()))
        return redirect(request, f"/talk/{session_id}")

    def talk_session_rows(date: str) -> list[dict[str, Any]]:
        with db.connect(settings) as conn:
            return [dict(r) for r in conn.execute(
                "SELECT session_id, agent, MIN(created_utc) AS started, COUNT(*) AS turns, MIN(prompt) AS first"
                " FROM agent_runs WHERE date=? AND agent IN ('kupon', 'sofa-analyze') GROUP BY session_id"
                " ORDER BY started DESC", (date,))]

    @app.get("/day/{date}/talk", response_class=HTMLResponse)
    def talk_fragment(request: Request, date: str) -> HTMLResponse:
        check_date(date)
        sessions = talk_session_rows(date)
        built = (settings.day_dir(date) / "11_coupon.json").exists()
        blocked = commands_blocked(commands.REGISTRY["talk_kupon"], {"date": date}, jobs.all_holders(settings))
        return page(request, "_talk.html", date=date, sessions=sessions, built=built, blocked=blocked,
                    budget=agents.CONVERSATION_BUDGET_USD)

    @app.get("/day/{date}/talk/sessions", response_class=HTMLResponse)
    def talk_sessions(request: Request, date: str) -> HTMLResponse:
        check_date(date)
        return page(request, "_talk_sessions.html", date=date, sessions=talk_session_rows(date))

    @app.get("/day/{date}/talk/hours", response_class=HTMLResponse)
    def talk_hours(request: Request, date: str, target: str = "kupon") -> HTMLResponse:
        """The coupon's printed legs per local kickoff hour, as a clickable strip for the window field."""
        check_date(date)
        if target not in ("kupon", "analyze"):
            raise HTTPException(status_code=404)
        c = coupon.coupon_summary(settings, date)
        rows = (c or {}).get("by_hour_local") if isinstance(c, dict) else None
        error = c.get("error") if isinstance(c, dict) else None
        now_key = datetime.now(coupon.LOCAL_TZ).strftime("%Y-%m-%dT%H")
        return page(request, "_hours.html", date=date, hours=coupon.hour_strip(rows or []), now_key=now_key,
                    target=target, error=error)

    @app.post("/day/{date}/talk/{kind}")
    async def talk_start(request: Request, date: str, kind: str) -> Response:
        check_date(date)
        if kind not in ("kupon", "analyze"):
            raise HTTPException(status_code=404)
        form = {k: str(v) for k, v in (await request.form()).items()}
        if not (settings.day_dir(date) / "11_coupon.json").exists():
            msg = "Brak 11_coupon.json - najpierw zbudowany dzień (/sofa-day lub przebudowa)."
            return HTMLResponse(f'<p class="err">{msg}</p>', 409)
        try:
            if kind == "kupon":
                command, args = "kupon", agents.kupon_args(form)
            else:
                command, args = "sofa-analyze", agents.analyze_args(date, form)
        except agents.ArgsError as exc:
            return HTMLResponse(f'<p class="err">{exc}</p>', status_code=409)
        session_id = str(uuid.uuid4())
        argv = agents.conversation_argv(settings, command, args, session_id)
        cid = "talk_kupon" if kind == "kupon" else "talk_analyze"
        return start_turn(request, date, command, cid, argv, session_id, f"/{command} {args}")

    @app.get("/talk/{session_id}", response_class=HTMLResponse)
    def talk_page(request: Request, session_id: str) -> HTMLResponse:
        turns = talk_turns(session_id)
        if not turns:
            raise HTTPException(status_code=404, detail="Nie ma takiej rozmowy.")
        first = turns[0]["row"]
        date = str(first["date"])
        busy = any(t["job"] and t["job"]["status"] == "RUNNING" for t in turns)
        slips: list[str] = []
        if first["agent"] == "kupon":
            since = _ts_iso(str(first["created_utc"]))
            sd = settings.day_dir(date) / "slips"
            if sd.is_dir():
                slips = [str(p.relative_to(settings.repo_root)) for p in sorted(sd.glob("*.md"))
                         if p.stat().st_mtime >= since - 60]
        reports = agents.reports_since(settings, date, _ts_iso(str(first["created_utc"])))
        return page(request, "talk.html", session_id=session_id, turns=turns, first=first, date=date, busy=busy,
                    slips=slips, reports=reports)

    @app.get("/talk/{session_id}/turns", response_class=HTMLResponse)
    def talk_turns_fragment(request: Request, session_id: str) -> HTMLResponse:
        turns = talk_turns(session_id)
        busy = any(t["job"] and t["job"]["status"] == "RUNNING" for t in turns)
        return page(request, "_talk_turns.html", turns=turns, busy=busy)

    @app.post("/talk/{session_id}/reply")
    def talk_reply(request: Request, session_id: str, text: str = Form("")) -> Response:
        turns = talk_turns(session_id)
        if not turns:
            raise HTTPException(status_code=404)
        if any(t["job"] and t["job"]["status"] == "RUNNING" for t in turns):
            return HTMLResponse('<p class="err">Poprzednia tura jeszcze trwa.</p>', status_code=409)
        text = text.strip()
        if not text or len(text) > 4000:
            return HTMLResponse('<p class="err">Pusta albo za długa odpowiedź (do 4000 znaków).</p>', 409)
        first = turns[0]["row"]
        argv = agents.reply_argv(settings, str(first["agent"]), text, session_id)
        return start_turn(request, str(first["date"]), str(first["agent"]), "talk_reply", argv, session_id, text)

    # ------------------------------------------------------------ K11: history
    @app.get("/history", response_class=HTMLResponse)
    def history_page(request: Request, start: str = "", end: str = "") -> HTMLResponse:
        end = end if dates.valid_date(end) else dates.shift(dates.today_utc(), -1)
        start = start if dates.valid_date(start) else dates.shift(end, -13)
        if start > end:
            start, end = end, start
        data = history.ledger_rows(settings, start, end)
        days = data.get("days") or []
        for d in days:
            d["reports"] = history.day_reports(settings, d["date"])
        return page(request, "history.html", start=start, end=end, days=days, error=data.get("error"),
                    sports=history.SPORTS, sport_pl=SPORT_PL)

    @app.get("/history/verdict/{date}", response_class=HTMLResponse)
    def history_verdict(request: Request, date: str) -> HTMLResponse:
        check_date(date)
        res = status.day_status(settings, date)
        verdict = res.status.verdict or f"exit {res.exit_code}"
        return HTMLResponse(f'<span class="pill pill-{verdict.lower()}">{verdict}</span>')

    @app.get("/day/{date}/verify", response_class=HTMLResponse)
    def verify_fragment(request: Request, date: str) -> HTMLResponse:
        check_date(date)
        jobs.refresh(settings)
        flow = latest_job(date, "verify_flow")
        decisions = decisions_of(job_text(flow)) if flow else []
        day = settings.day_dir(date)
        found = list(day.glob(f"{date}_*.md")) if day.is_dir() else []
        reports = sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)
        blocked = commands_blocked(commands.REGISTRY["verify_flow"], {"date": date}, jobs.all_holders(settings))
        return page(request, "_verify.html", date=date, flow=flow, decisions=decisions, blocked=blocked,
                    reports=[(str(p.relative_to(settings.repo_root)), daystate.iso_mtime(p)) for p in reports],
                    cmd=commands.REGISTRY["verify_flow"])

    @app.post("/day/{date}/verify")
    def verify_start(request: Request, date: str, confirm: str = Form("")) -> Response:
        check_date(date)
        if confirm != "1":
            return HTMLResponse('<p class="err">Wymaga potwierdzenia.</p>', status_code=409)
        st = daystate.build(settings, date)
        spath = write_flow_settings()
        try:
            started = jobs.start(settings, "verify_flow", {"date": date},
                                 argv_override=flows.flow_argv(settings, "verify", date, spath, st.run_id))
        except jobs.JobRefused as exc:
            return HTMLResponse(f'<p class="err">{exc}</p>', status_code=409)
        return redirect(request, f"/jobs/{started.job_id}")

    @app.get("/reports/view", response_class=HTMLResponse)
    def report_view(request: Request, path: str) -> HTMLResponse:
        text = agents.read_report(settings, path)
        if text is None:
            raise HTTPException(status_code=404, detail="Nie ma takiego raportu.")
        return page(request, "report.html", path=path, html=agents.render_markdown(text))

    @app.post("/jobs/{job_id}/diagnose")
    def job_diagnose(request: Request, job_id: str, confirm: str = Form("")) -> Response:
        job = jobs.get_job(settings, job_id)
        if job is None:
            raise HTTPException(status_code=404)
        if confirm != "1":
            return HTMLResponse('<p class="err">Wymaga potwierdzenia.</p>', status_code=409)
        text = job_text(job)
        ds = status.day_status(settings, job["date"]).status if job.get("date") else None
        ds_text = ""
        if ds:
            ds_text = "\n".join(f"{c.status} {c.name} {c.detail}" for c in ds.checks) + f"\nverdict: {ds.verdict}"
        context = {
            "step": job["title"], "argv": " ".join(job["argv"]), "exit": str(job["exit_code"]),
            "log": str(job["log_path"]), "tail": "\n".join(text.splitlines()[-200:]), "date": job.get("date") or "",
            "day_status": ds_text, "section": agents.sofa_day_section(settings, diagnose_section(job["command_id"])),
        }
        try:
            started = jobs.start(settings, "diagnose", {"date": job.get("date") or ""},
                                 argv_override=agents.diagnose_argv(settings, context))
        except jobs.JobRefused as exc:
            return HTMLResponse(f'<p class="err">{exc}</p>', status_code=409)
        return redirect(request, f"/jobs/{started.job_id}")

    @app.get("/jobs", response_class=HTMLResponse)
    def jobs_page(request: Request, date: str = "") -> HTMLResponse:
        jobs.refresh(settings)
        items = jobs.list_jobs(settings, date=date or None)
        return page(request, "jobs.html", items=items, holders=jobs.all_holders(settings), date=date)

    @app.get("/jobs/{job_id}", response_class=HTMLResponse)
    def job_page(request: Request, job_id: str) -> HTMLResponse:
        jobs.refresh(settings)
        job = jobs.get_job(settings, job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Nie ma takiego joba.")
        cmd = commands.get(job["command_id"])
        text = job_text(job)
        stream = agents.parse_stream(text) if job["effect"] == "AGENT" else None
        report = None
        if stream and job.get("date"):
            report = agents.report_from_result(stream.result, job["date"])
        return page(request, "job.html", job=job, cmd=cmd, stream=stream, report=report,
                    decisions=decisions_of(text) if job["command_id"] == "verify_flow" else [],
                    can_diagnose=job["status"] in ("DONE", "LOST") and job["exit_code"] not in (0, None)
                    or job["status"] == "LOST")

    @app.get("/jobs/{job_id}/state", response_class=HTMLResponse)
    def job_state(request: Request, job_id: str) -> HTMLResponse:
        jobs.refresh(settings)
        job = jobs.get_job(settings, job_id)
        if job is None:
            raise HTTPException(status_code=404)
        return page(request, "_jobstate.html", job=job, cmd=commands.get(job["command_id"]))

    @app.post("/jobs/{job_id}/abort")
    def job_abort(request: Request, job_id: str) -> Response:
        try:
            msg = jobs.abort(settings, job_id)
        except jobs.JobRefused as exc:
            return HTMLResponse(f'<p class="err">{exc}</p>', status_code=409)
        return HTMLResponse(f'<p class="muted">{msg}</p>')

    @app.get("/catalogue", response_class=HTMLResponse)
    def catalogue_page(request: Request) -> HTMLResponse:
        entries = catalogue.load(settings)
        sections: dict[str, list[catalogue.Entry]] = {}
        for e in entries:
            sections.setdefault(e.section, []).append(e)
        return page(request, "catalogue.html", sections=sections, total=len(entries),
                    runnable=sum(1 for e in entries if e.runnable))

    @app.get("/catalogue/{name}", response_class=HTMLResponse)
    def catalogue_entry(request: Request, name: str, date: str = "") -> HTMLResponse:
        entry = catalogue.find(settings, name)
        if entry is None:
            raise HTTPException(status_code=404, detail="Nie ma takiego skryptu w katalogu.")
        history = [j for j in jobs.list_jobs(settings, limit=500) if j["command_id"] == f"cat:{name}"
                   or (j["argv"] and len(j["argv"]) > 1 and str(j["argv"][1]).endswith("/" + name))][:30]
        return page(request, "catalogue_entry.html", e=entry, history=history,
                    default_date=date if dates.valid_date(date) else dates.today_utc())

    @app.post("/catalogue/{name}/run")
    async def catalogue_run(request: Request, name: str) -> Response:
        entry = catalogue.find(settings, name)
        if entry is None:
            raise HTTPException(status_code=404)
        form = {k: str(v) for k, v in (await request.form()).items()}
        try:
            argv, date = catalogue.build_argv(settings, entry, form)
            started = jobs.start(
                settings, f"cat:{name}", {"date": date or ""}, argv_override=argv, command=catalogue.command_for(entry)
            )
        except (catalogue.FormError, jobs.JobRefused) as exc:
            return HTMLResponse(f'<p class="err">{exc}</p>', status_code=409)
        return redirect(request, f"/jobs/{started.job_id}")

    def log_path_or_404(path: str) -> str:
        try:
            logstream.resolve_log(settings, path)
        except logstream.LogPathError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return path

    @app.get("/day/{date}/logs", response_class=HTMLResponse)
    def day_logs(request: Request, date: str) -> HTMLResponse:
        check_date(date)
        return page(request, "_daylogs.html", date=date, logs=logstream.day_logs(settings, date))

    @app.get("/logs/view", response_class=HTMLResponse)
    def log_view(request: Request, path: str, back: str = "") -> HTMLResponse:
        log_path_or_404(path)
        safe_back = back if back.startswith("/") and not back.startswith("//") else ""
        return page(request, "log.html", log_path=path, follow=True, back=safe_back)

    @app.get("/logs/stream")
    def log_stream(request: Request, path: str, follow: int = 1) -> StreamingResponse:
        target = logstream.resolve_log(settings, log_path_or_404(path))
        last = request.headers.get("last-event-id")
        return StreamingResponse(
            logstream.stream(target, last, follow=bool(follow)),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return app
