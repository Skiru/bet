"""FastAPI application: pages, fragments, actions."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import coupon, dates, daystate, diagram, status
from .config import Settings, load_settings, panel_token
from .security import LocalGuard

PKG_DIR = Path(__file__).resolve().parent
SPORT_PL = {
    "football": "piłka", "tennis": "tenis", "hockey": "hokej", "basketball": "kosz",
    "volleyball": "siatka", "cs2": "CS2",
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
    )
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

    return app
