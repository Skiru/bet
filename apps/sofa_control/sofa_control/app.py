"""FastAPI application: pages, fragments, actions."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import coupon, dates, daystate, diagram, live, logstream, status
from .config import Settings, load_settings, panel_token
from .security import LocalGuard

PKG_DIR = Path(__file__).resolve().parent
SPORT_PL = {
    "football": "piłka", "tennis": "tenis", "hockey": "hokej", "basketball": "kosz",
    "volleyball": "siatka", "cs2": "CS2",
}

LOOP_LABELS = {
    "ALIVE": "żyje", "QUIET": "cisza > 1 h", "DONE": "zakończona", "DEAD": "martwa",
    "STOPPED": "zatrzymana sygnałem", "ABSENT": "brak",
}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    token = panel_token(settings)
    app = FastAPI(title="Sofa Control", docs_url=None, redoc_url=None, openapi_url=None)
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
    )
    templates.env.filters["utc"] = lambda ts: datetime.fromtimestamp(float(ts), UTC).strftime("%Y-%m-%d %H:%M:%SZ")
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
