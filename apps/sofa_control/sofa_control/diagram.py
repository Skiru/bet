"""Server-side SVG layout of the stage diagram (plan section 7). Nodes are links to
the stage view; their colour is the node state from daystate."""

from __future__ import annotations

from dataclasses import dataclass

from .daystate import DayState

W, H = 150, 48
COL = 170

# node id -> (x, y)
POSITIONS: dict[str, tuple[int, int]] = {
    "SETTLE": (10, 10), "BOARD": (180, 10), "PAPER": (350, 10), "BRIDGE_PART": (520, 10), "FITS": (690, 10),
    "RESOLVE": (10, 100), "OFFER_PRE": (180, 100), "SAMPLES": (350, 100), "OFFER_REFRESH": (520, 100),
    "SHEET": (690, 100), "COUPON06": (860, 100),
    "FIXTURE_CHECK": (520, 190), "CONFIDENCE": (690, 190), "COUPON_ASSEMBLY": (860, 190), "PDF": (1030, 190),
    "VERIFY": (1200, 190),
    "SHADOW": (350, 280), "CS2": (350, 350), "SPORT_IDENTITY": (520, 280), "SPORT_CONFIDENCE": (860, 280),
}
EDGES: list[tuple[str, str]] = [
    ("RESOLVE", "OFFER_PRE"), ("OFFER_PRE", "SAMPLES"), ("SAMPLES", "OFFER_REFRESH"),
    ("OFFER_REFRESH", "SHEET"), ("SHEET", "COUPON06"), ("SHEET", "CONFIDENCE"),
    ("FIXTURE_CHECK", "CONFIDENCE"), ("CONFIDENCE", "COUPON_ASSEMBLY"), ("COUPON_ASSEMBLY", "PDF"),
    ("PDF", "VERIFY"), ("SHADOW", "SPORT_IDENTITY"), ("CS2", "SPORT_IDENTITY"),
    ("SPORT_IDENTITY", "SPORT_CONFIDENCE"), ("SPORT_CONFIDENCE", "COUPON_ASSEMBLY"),
]
VIEW_W, VIEW_H = 1360, 410

STATE_LABELS = {
    "PENDING": "czeka", "RUNNING": "trwa", "OK": "OK", "PARTIAL": "PARTIAL", "FAILED": "FAILED",
    "SKIPPED": "pominięty", "NOTHING_TO_DO": "nic do zrobienia", "DONE": "jest", "LOST": "zgubiony",
}


@dataclass(frozen=True)
class Box:
    id: str
    x: int
    y: int
    label: str
    state: str
    state_label: str
    time: str
    title: str


@dataclass(frozen=True)
class Edge:
    x1: int
    y1: int
    x2: int
    y2: int


def layout(st: DayState) -> tuple[list[Box], list[Edge]]:
    boxes: list[Box] = []
    for nid, (x, y) in POSITIONS.items():
        n = st.nodes[nid]
        time = n.when_utc[11:16] + "Z" if n.when_utc else ""
        title = " · ".join(t for t in (n.source, n.detail, n.when_utc or "") if t)
        boxes.append(Box(nid, x, y, n.label, n.state, STATE_LABELS.get(n.state, n.state), time, title))
    edges: list[Edge] = []
    for a, b in EDGES:
        (ax, ay), (bx, by) = POSITIONS[a], POSITIONS[b]
        if ay == by:
            edges.append(Edge(ax + W, ay + H // 2, bx, by + H // 2))
        elif ax == bx:
            top, bottom = (a, b) if ay < by else (b, a)
            (tx, ty), (_, uy) = POSITIONS[top], POSITIONS[bottom]
            if ay < by:
                edges.append(Edge(tx + W // 2, ty + H, tx + W // 2, uy))
            else:
                edges.append(Edge(tx + W // 2, uy, tx + W // 2, ty + H))
        else:
            edges.append(Edge(ax + W, ay + H // 2, bx, by + H // 2))
    return boxes, edges
