"""A day's state rebuilt from its logs and artifacts only (plan section 1, "Dzień
niezależny od panelu"): works for days built by /sofa-day by hand just as well.

Node states: PENDING (nothing yet), RUNNING, OK, PARTIAL, FAILED, SKIPPED,
NOTHING_TO_DO, DONE (artifact on disk, no verdict in a log).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import parsers, procs
from .config import Settings
from .dates import shift
from .pipeline import read_tail

LOG_CAP = 2_000_000


@dataclass
class Node:
    id: str
    label: str
    state: str = "PENDING"
    when_utc: str | None = None
    source: str = ""
    detail: str = ""
    summary: dict[str, Any] | None = None
    log: str | None = None  # path relative to the repo, for the stage view

    @property
    def css(self) -> str:
        return self.state


@dataclass
class DayState:
    date: str
    nodes: dict[str, Node] = field(default_factory=dict)
    pipeline: parsers.PipelineLog | None = None
    board: parsers.PipelineLog | None = None
    rebuild: parsers.RebuildLog | None = None
    run_id: str | None = None
    live: list[procs.SofaProc] = field(default_factory=list)
    writing_tmp: list[str] = field(default_factory=list)
    incomplete: bool = False

    def node(self, node_id: str) -> Node:
        return self.nodes[node_id]

    def funnel(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        b = self.nodes["BOARD"].summary
        if b:
            m = b.get("metrics", {})
            out["board"] = m.get("total_fixtures")
            out["board_football"] = m.get("football_fixtures")
            out["board_tennis"] = m.get("tennis_fixtures")
        r = self.nodes["RESOLVE"].summary
        if r:
            out["resolved"] = r.get("metrics", {}).get("output_fixtures")
            out["resolve_gaps"] = r.get("metrics", {}).get("gaps")
        s = self.nodes["SAMPLES"].summary
        if s:
            m = s.get("metrics", {})
            out["ready"] = (m.get("readiness") or {}).get("READY")
            out["readiness"] = m.get("readiness")
            out["ready_by_sport"] = {k: v.get("READY") for k, v in (m.get("readiness_by_sport") or {}).items()}
        sh = self.nodes["SHEET"].summary
        if sh:
            out["sheet_rows"] = sh.get("metrics", {}).get("rows_generated")
            out["sheet_epoch"] = sh.get("metrics", {}).get("epoch")
        return out


# Diagram layout (plan section 7, "Pulpit dnia").
PRE_NODES = [
    ("SETTLE", "D-1 SETTLE"),
    ("BOARD", "BOARD"),
    ("PAPER", "PAPIER 1c"),
    ("BRIDGE_PART", "1a MOSTEK"),
    ("FITS", "1a FITY"),
]
MAIN_NODES = [
    ("RESOLVE", "RESOLVE"),
    ("OFFER_PRE", "OFFER"),
    ("SAMPLES", "SAMPLES"),
    ("OFFER_REFRESH", "OFFER"),
    ("SHEET", "SHEET"),
    ("COUPON06", "COUPON (06)"),
]
SPORT_NODES = [
    ("SHADOW", "SHADOW"),
    ("CS2", "CS2"),
    ("SPORT_IDENTITY", "SPORT_IDENTITY"),
    ("SPORT_CONFIDENCE", "SPORT_CONFIDENCE"),
]
TAIL_NODES = [
    ("FIXTURE_CHECK", "FIXTURE_CHECK"),
    ("CONFIDENCE", "CONFIDENCE"),
    ("COUPON_ASSEMBLY", "COUPON_ASSEMBLY"),
    ("PDF", "PDF"),
    ("VERIFY", "WERYFIKACJA"),
]
ALL_NODES = PRE_NODES + MAIN_NODES + SPORT_NODES + TAIL_NODES

# Artifact that proves a node ran (newest mtime), relative to the day dir.
ARTIFACTS = {
    "BOARD": "01_board.json",
    "RESOLVE": "02_fixtures.json",
    "SAMPLES": "03_samples.json",
    "OFFER_REFRESH": "04_offer.json",
    "SHEET": "05_sheet.json",
    "COUPON06": "06_coupon.json",
    "FIXTURE_CHECK": "fixture_status.json",
    "CONFIDENCE": "08_confidence.json",
    "SPORT_IDENTITY": "sport_fixtures.json",
    "SPORT_CONFIDENCE": "08_confidence_sports.json",
    "COUPON_ASSEMBLY": "11_coupon.json",
}

# rebuild_day step name -> node
REBUILD_NODES = {
    "OFFER": "OFFER_REFRESH",
    "SAMPLES": "SAMPLES",
    "SHEET": "SHEET",
    "COUPON": "COUPON06",
    "FIXTURE_CHECK": "FIXTURE_CHECK",
    "CONFIDENCE": "CONFIDENCE",
    "SHADOW": "SHADOW",
    "CS2": "CS2",
    "SPORT_IDENTITY": "SPORT_IDENTITY",
    "SPORT_CONFIDENCE": "SPORT_CONFIDENCE",
    "COUPON_ASSEMBLY": "COUPON_ASSEMBLY",
    "PDF": "PDF",
}

VERDICT_STATES = {"OK", "PARTIAL", "FAILED", "SKIPPED", "NOTHING_TO_DO"}


def iso_mtime(path: Path) -> str | None:
    try:
        ts = path.stat().st_mtime
    except OSError:
        return None
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(path: Path) -> str | None:
    if not path.is_file():
        return None
    return read_tail(path, LOG_CAP)


def _rel(settings: Settings, path: Path) -> str:
    try:
        return str(path.relative_to(settings.repo_root))
    except ValueError:
        return str(path)


def _newest(paths: list[Path]) -> tuple[str | None, Path | None]:
    best: tuple[float, Path] | None = None
    for p in paths:
        try:
            ts = p.stat().st_mtime
        except OSError:
            continue
        if best is None or ts > best[0]:
            best = (ts, p)
    if best is None:
        return None, None
    return datetime.fromtimestamp(best[0], UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), best[1]


def build(settings: Settings, date: str, live: list[procs.SofaProc] | None = None) -> DayState:
    day = settings.day_dir(date)
    st = DayState(date=date, nodes={nid: Node(nid, label) for nid, label in ALL_NODES})
    st.live = [p for p in (live if live is not None else procs.scan()) if p.date in (date, None)]

    # 1. artifacts (DONE + time); later evidence overrides
    for nid, name in ARTIFACTS.items():
        when = iso_mtime(day / name)
        if when:
            n = st.nodes[nid]
            n.state, n.when_utc, n.source = "DONE", when, f"artefakt {name}"
    if (day / "04_offer.json").exists():
        n = st.nodes["OFFER_PRE"]
        n.state, n.source = "DONE", "artefakt 04_offer.json (nadpisany przez drugi OFFER)"
    pdf = day / f"KUPON_{date}.pdf"
    if pdf.exists():
        st.nodes["PDF"].state, st.nodes["PDF"].when_utc = "DONE", iso_mtime(pdf)
        st.nodes["PDF"].source = f"artefakt KUPON_{date}.pdf"
    st.incomplete = (day / "02_fixtures.json.INCOMPLETE").exists()
    st.writing_tmp = sorted(p.name for p in day.glob("*.tmp")) if day.is_dir() else []

    # sports: snapshots
    shadow_when, shadow_path = _newest(sorted(settings.runs_dir.glob(f"shadow/*/{date}/snapshots.jsonl")))
    if shadow_when and shadow_path:
        n = st.nodes["SHADOW"]
        n.state, n.when_utc, n.source = "DONE", shadow_when, f"najnowszy snapshot {_rel(settings, shadow_path)}"
    cs2_snap = settings.runs_dir / "cs2" / date / "snapshots.jsonl"
    if cs2_snap.exists():
        n = st.nodes["CS2"]
        n.state, n.when_utc, n.source = "DONE", iso_mtime(cs2_snap), f"snapshot {_rel(settings, cs2_snap)}"

    # settle D-1, paper 1c
    prev = shift(date, -1)
    settled = settings.day_dir(prev) / "07_settled.json"
    if settled.exists():
        n = st.nodes["SETTLE"]
        n.state, n.when_utc, n.source = "DONE", iso_mtime(settled), f"artefakt {prev}/07_settled.json"
        results = settings.day_dir(prev) / "13_results.json"
        if results.exists():
            n.detail = f"13_results.json {iso_mtime(results)}"
    paper = settings.runs_dir / "paper" / "bb_handicap" / f"{prev}.json"
    if paper.exists():
        n = st.nodes["PAPER"]
        n.state, n.when_utc, n.source = "DONE", iso_mtime(paper), f"artefakt paper/bb_handicap/{prev}.json"

    # verification reports
    v_when, v_path = _newest(sorted(day.glob(f"{date}_weryfikacja*.md"))) if day.is_dir() else (None, None)
    if v_when and v_path:
        n = st.nodes["VERIFY"]
        n.state, n.when_utc, n.source, n.log = "DONE", v_when, f"raport {v_path.name}", _rel(settings, v_path)

    # 2. pipeline logs
    board_log = day / "pipeline_board.log"
    text = _read(board_log)
    if text is not None:
        st.board = parsers.parse_pipeline_log(text)
        _apply_pipeline(st, st.board, board_log, settings)
        st.run_id = st.board.run_id
    resolve_log = day / "pipeline_resolve.log"
    text = _read(resolve_log)
    if text is not None:
        st.pipeline = parsers.parse_pipeline_log(text)
        _apply_pipeline(st, st.pipeline, resolve_log, settings)
        st.run_id = st.pipeline.run_id or st.run_id

    # 3. sofa-day 1a logs
    bp = day / "line_evidence_bridge.log"
    text = _read(bp)
    if text is not None:
        parsed = parsers.parse_bridge_part_log(text)
        n = st.nodes["BRIDGE_PART"]
        bad = {k: v for k, v in parsed.exits.items() if v != 0}
        n.state = ("PARTIAL" if bad else "OK") if parsed.done else "RUNNING"
        n.when_utc, n.source, n.log = iso_mtime(bp), "line_evidence_bridge.log", _rel(settings, bp)
        n.detail = ", ".join(f"{k} exit {v}" for k, v in parsed.exits.items())
    fl = day / "refresh_line_evidence.log"
    text = _read(fl)
    if text is not None:
        final, settle = parsers.parse_fits_exit(text)
        n = st.nodes["FITS"]
        n.state = "RUNNING" if final is None else {0: "OK", 1: "PARTIAL"}.get(final, "FAILED")
        n.when_utc, n.source, n.log = iso_mtime(fl), "refresh_line_evidence.log", _rel(settings, fl)
        n.detail = f"EXIT {final}" + (f" · settleability exit {settle}" if settle is not None else "")

    # 4. the last rebuild (rebuild_bg.log is rewritten by every rebuild)
    rb = day / "rebuild_bg.log"
    text = _read(rb)
    if text is not None:
        st.rebuild = parsers.parse_rebuild_log(text)
        rb_when = iso_mtime(rb)
        for step in st.rebuild.steps:
            step_node = REBUILD_NODES.get(step.name)
            if not step_node:
                continue
            n = st.nodes[step_node]
            n.state = step.verdict or "RUNNING"
            n.source, n.log = f"przebudowa [{step.index}/{step.total}]", _rel(settings, rb)
            n.detail = step.detail or step.reason
            if step.verdict and step_node in ARTIFACTS:
                n.when_utc = iso_mtime(day / ARTIFACTS[step_node]) or rb_when
            elif step_node == "PDF" and step.verdict:
                n.when_utc = iso_mtime(pdf) or rb_when

    # 5. a node whose log says "started" but no live process: not RUNNING but LOST
    alive_scripts = {p.script for p in st.live}
    for n in st.nodes.values():
        if n.state == "RUNNING" and not _has_writer(n, alive_scripts):
            n.state = "LOST"
            n.detail = (n.detail + " · " if n.detail else "") + "brak żywego procesu - przerwany?"
    return st


def _has_writer(node: Node, alive_scripts: set[str]) -> bool:
    if node.id in ("BRIDGE_PART",):
        return bool(alive_scripts & {"refresh_sport_history.py", "backfill_event_stats.py", "backfill_referees.py"})
    if node.id == "FITS":
        return bool(alive_scripts & {"refresh_line_evidence.py", "fit_line_evidence.py", "fit_settleability.py"})
    return bool(alive_scripts & {"run_pipeline.py", "rebuild_day.py"})


def _apply_pipeline(st: DayState, log: parsers.PipelineLog, path: Path, settings: Settings) -> None:
    for run in log.stages:
        n = st.nodes.get(run.node)
        if n is None:
            continue
        n.state = run.verdict or "RUNNING"
        n.summary = run.summary or n.summary
        n.source = path.name
        n.log = _rel(settings, path)
        if run.exception:
            n.detail = f"STAGE_EXCEPTION: {run.exception}"
        elif run.exit_code is not None:
            n.detail = f"exit {run.exit_code}"
