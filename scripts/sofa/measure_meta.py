"""Shared harness of the pre-registered metadata study (2026-12-14).

Spec (frozen, Polish): docs/sofa/evidence/meta_prereg_2026-12-14.md - periods (s.3),
K tiers (s.4), the R arm (s.6), the candidate form and iterations (s.7), power (s.9),
the pass rule S0-S6 / P1-P7 (s.10), placebos (s.11), the tool (s.13), guards G1-G6
(s.15). Choices where the spec is silent:
data/measure_meta_2026-12-14/harness_decisions.md.

Read-only evidence: nothing in config/ or a database is written. The core is
sport-independent; every sport plugs in through a ``SportAdapter`` living in
``scripts/sofa/measure_meta_<sport>.py`` and exposing ``make_adapter()``.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_meta.py <command> \\
        --sport football --family F1 [--level K] ...

Commands (s.13): count, baseline, features, fit, score, boot, placebo, report,
freeze, exam --family F --mode {fake,real} --freeze-sha SHA.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import math
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple, Protocol, runtime_checkable

import numpy as np
import numpy.typing as npt

from bet.sofa.centre_replay import (  # type: ignore[import-untyped, unused-ignore]
    nb_logloss,
)
from scripts.sofa import stakes_exam_guard as guard
from scripts.sofa.measure_schedule_exam import (
    cluster_boot,
    holm,
    one_sided_p,
    row_bound,
)

REPO = Path(__file__).resolve().parents[2]
STUDY_ID = "meta_2026-12-14"
STUDY_DIR = REPO / "data/measure_meta_2026-12-14"
EXAM_LOG = REPO / "docs/sofa/evidence/meta_exam_log.md"
FROZEN_DIR = REPO / "docs/sofa/evidence/meta_2026-12-14_frozen"
PREREG = "docs/sofa/evidence/meta_prereg_2026-12-14.md"
AMENDMENTS = "docs/sofa/evidence/meta_prereg_2026-12-14_poprawki.md"
SPEC_SHA = "8855152f"
CODE_PATHS = ("scripts/sofa", "src/bet/sofa", PREREG, AMENDMENTS)

F64 = npt.NDArray[np.float64]
I64 = npt.NDArray[np.int64]
B1D = npt.NDArray[np.bool_]
S1D = npt.NDArray[np.str_]
RowKey = tuple[int, str, int, int]  # (event_id, market, subject, side)


def _utc(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def _ep(s: str) -> int:
    return int(_utc(s).timestamp())


# --------------------------------------------------------------------------
# constants (s.10, s.18a)
END_TS = _ep("2026-12-09")  # rows at or after this start never enter (s.2, D-M14)
FAMILIES: tuple[str, ...] = (  # G4 exam order (s.15)
    "F1",
    "F2",
    "F3",
    "F4",
    "F5",
    "F6",
    "F7",
    "F8",
    "F9",
    "F10",
    "H1",
    "H2",
    "H3",
    "B1",
    "B2",
    "B3",
    "B4",
    "T1",
    "T2",
    "T3",
    "T4",
    "C1",
    "C2",
    "V1",
    "V2",
)
SPORT_OF = {
    f: {
        "F": "football",
        "H": "hockey",
        "B": "basketball",
        "T": "tennis",
        "C": "cs2",
        "V": "volleyball",
    }[f[0]]
    for f in FAMILIES
}
EXAM_SEEN = frozenset({"F1", "F4", "F5", "F7", "F8", "T3"})
NO_EXAM = frozenset({"H1"})  # D-M6
K_KICKOFF = frozenset({"H1"})
POOL_CHILD, POOL_PARENT = "F7", "F5"  # S5: the only pooling (D-M10)
TAU = {"count": 0.05, "points": 0.02, "binary": 0.10, "spread": 0.05}  # D-M11
REPS = 2000
SEED = 0
PLACEBO_DEV = 200
PLACEBO_EXAM = 20
MAX_RUNS = 3
ALPHA = 0.05
BONFERRONI = ALPHA / len(FAMILIES)
G_U_CAP = 5e-4
DEFF = 1.75
POWER_K = 7.85
P2_MIN_SHARE = 0.02
P2_BINARY = 0.01
P3_UPPER = 2e-4
P4_SLACK = 0.005
P4_SLOPE_SLACK = 0.02
P5_MARKET_UPPER = 1e-4
P5_STRATUM_UPPER = 5e-4
P5_MIN_STRATUM_ROWS = 2000
BUCKET_Q = 0.70
HOLM_DEADLINE = "2027-02-28"
SPLITS = ("warmup", "burnin", "dev", "burned", "exam", "no_exam")


class ExamWindowError(ValueError):
    """A row starting at or after 2026-12-09T00:00Z (s.2)."""


class ExamLeakError(RuntimeError):
    """A development stage was handed an exam row (G2)."""


class DuplicateMismatchError(ValueError):
    """Two tape rows of one (event, market, subject, side) disagree (s.2)."""


class GuardRefusalError(RuntimeError):
    """An exam / freeze / look guard refused (s.15)."""


class PlaceboLeakError(ValueError):
    """A placebo draw from the studied match or a later one (s.11)."""


# --------------------------------------------------------------------------
# periods (s.3)
@dataclass(frozen=True)
class Period:
    dev_start: int
    dev_end: int  # exclusive
    burned: tuple[int, int] | None
    exam: tuple[int, int] | None


def _period(
    dev: tuple[str, str], burned: tuple[str, str] | None, exam: str | None
) -> Period:
    return Period(
        _ep(dev[0]),
        _ep(dev[1]),
        (_ep(burned[0]), _ep(burned[1])) if burned else None,
        (_ep(exam), END_TS) if exam else None,
    )


_FB = ("2025-12-01", "2026-08-01")
_HK = ("2024-10-01", "2026-02-01")
_BB = ("2025-10-01", "2026-03-01")
_TN = ("2025-01-01", "2026-07-01")
PERIODS: dict[str, Period] = {
    **{
        f: _period(_FB, None, "2026-08-01")
        for f in ("F1", "F4", "F5", "F6", "F7", "F8", "F9")
    },
    "F2": _period(_FB, ("2026-08-01", "2026-10-23"), "2026-10-23"),
    "F3": _period(_FB, ("2026-08-01", "2026-10-23"), "2026-10-23"),
    "F10": _period(_FB, ("2026-08-01", "2026-10-13"), "2026-10-13"),
    "H1": _period(("2024-10-04", "2026-02-01"), None, None),
    "H2": _period(_HK, None, "2026-02-01"),
    "H3": _period(_HK, None, "2026-02-01"),
    **{f: _period(_BB, None, "2026-03-01") for f in ("B1", "B2", "B4")},
    "B3": _period(_BB, ("2026-03-01", "2026-10-01"), "2026-10-01"),
    **{f: _period(_TN, None, "2026-07-01") for f in ("T1", "T2", "T3")},
    "T4": _period(_TN, ("2026-07-01", "2026-10-13"), "2026-10-13"),
    **{
        f: _period(("2026-01-01", "2026-08-01"), None, "2026-08-01")
        for f in ("C1", "C2")
    },
    **{
        f: _period(("2025-08-01", "2026-08-01"), None, "2026-08-01")
        for f in ("V1", "V2")
    },
}


def month_start(ts: int) -> int:
    d = datetime.fromtimestamp(ts, UTC)
    return int(datetime(d.year, d.month, 1, tzinfo=UTC).timestamp())


def next_month(ts: int) -> int:
    d = datetime.fromtimestamp(ts, UTC)
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return int(datetime(y, m, 1, tzinfo=UTC).timestamp())


def dev_months(family: str) -> list[int]:
    """Month starts of the development period (the first two are burn-in)."""
    p = PERIODS[family]
    out, m = [], month_start(p.dev_start)
    while m < p.dev_end:
        out.append(m)
        m = next_month(m)
    return out


def _ts(ts: int | datetime) -> int:
    return int(ts.timestamp()) if isinstance(ts, datetime) else int(ts)


def split_of(family: str, ts: int | datetime) -> str:
    """warmup / burnin / dev / burned / exam / no_exam of one match start (UTC).
    A start at or after 2026-12-09T00:00Z raises (s.2, s.13)."""
    t = _ts(ts)
    if t >= END_TS:
        raise ExamWindowError(
            f"{family}: start {datetime.fromtimestamp(t, UTC)} >= 2026-12-09"
        )
    p = PERIODS[family]
    if t < p.dev_start:
        return "warmup"
    if t < p.dev_end:
        months = dev_months(family)
        return "burnin" if t < months[min(2, len(months) - 1)] else "dev"
    if p.burned and p.burned[0] <= t < p.burned[1]:
        return "burned"
    if p.exam and p.exam[0] <= t < p.exam[1]:
        return "exam"
    return "no_exam"


def split_array(family: str, ts: I64) -> S1D:
    return np.array([split_of(family, int(t)) for t in ts], dtype=str)


# --------------------------------------------------------------------------
# rows
class BaselineRow(NamedTuple):
    """One unit (side-match, player-match, match) of a family: no outcome."""

    event_id: int
    ts: int  # match start, epoch s UTC
    t_b: int  # build cut-off (s.4.2)
    competition: int
    market: str
    subject: int  # player id, 0 for a team row
    side: int  # 0 home, 1 away, -1 match-level
    centre: float  # c, p, mu or s - by the market's kind
    dispersion: float  # NB alpha / normal SD / nan
    n_sample: int
    cluster: int  # fit-SE cluster (the side's team, s.7)
    aux: float = float("nan")  # location of a spread row (V2)

    @property
    def key(self) -> RowKey:
        return (self.event_id, self.market, self.subject, self.side)


class PlaceboDraw(NamedTuple):
    donor_event_id: int
    donor_ts: int
    x: tuple[float, ...]


@dataclass(frozen=True)
class Frame:
    event_id: I64
    ts: I64
    t_b: I64
    competition: I64
    market: S1D
    subject: I64
    side: I64
    centre: F64
    dispersion: F64
    n_sample: I64
    cluster: I64
    aux: F64
    split: S1D

    def __len__(self) -> int:
        return len(self.event_id)

    def take(self, mask: B1D | I64) -> Frame:
        return Frame(**{f.name: getattr(self, f.name)[mask] for f in fields(self)})

    def keys(self) -> list[RowKey]:
        return [
            (int(e), str(m), int(s), int(d))
            for e, m, s, d in zip(
                self.event_id, self.market, self.subject, self.side, strict=True
            )
        ]


def dedup(rows: Iterable[BaselineRow]) -> list[BaselineRow]:
    """One row per (event, market, subject, side). The tape writes full-match
    side rows twice; a duplicate must carry the identical centre and
    dispersion, anything else stops the run (s.2, D-M26)."""
    seen: dict[RowKey, BaselineRow] = {}
    for r in rows:
        k = r.key
        old = seen.get(k)
        if old is None:
            seen[k] = r
            continue
        same = all(
            (a == b) or (isinstance(a, float) and math.isnan(a) and math.isnan(b))
            for a, b in ((old.centre, r.centre), (old.dispersion, r.dispersion))
        )
        if not same:
            raise DuplicateMismatchError(f"{k}: centre {old.centre} vs {r.centre}")
    return list(seen.values())


def frame_from_rows(family: str, rows: Iterable[BaselineRow]) -> Frame:
    rs = sorted(
        dedup(rows), key=lambda r: (r.ts, r.event_id, r.market, r.subject, r.side)
    )

    def col(name: str, dt: type) -> Any:
        return np.array([getattr(r, name) for r in rs], dtype=dt)

    ts = col("ts", np.int64)
    return Frame(
        event_id=col("event_id", np.int64),
        ts=ts,
        t_b=col("t_b", np.int64),
        competition=col("competition", np.int64),
        market=np.array([r.market for r in rs], dtype=str),
        subject=col("subject", np.int64),
        side=col("side", np.int64),
        centre=col("centre", np.float64),
        dispersion=col("dispersion", np.float64),
        n_sample=col("n_sample", np.int64),
        cluster=col("cluster", np.int64),
        aux=col("aux", np.float64),
        split=split_array(family, ts),
    )


def save_frame(path: Path, frame: Frame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        np.savez(f, **{fl.name: getattr(frame, fl.name) for fl in fields(frame)})


def load_frame(path: Path) -> Frame:
    with np.load(path, allow_pickle=False) as z:
        return Frame(**{fl.name: z[fl.name] for fl in fields(Frame)})


def assert_dev_only(frame: Frame, stage: str) -> None:
    """G2: score / boot / placebo / fit in development refuse an exam row."""
    if (frame.split == "exam").any():
        raise ExamLeakError(
            f"{stage}: {(frame.split == 'exam').sum()} exam rows in a dev stage"
        )


def align(frame: Frame, values: Mapping[RowKey, Sequence[float]], width: int) -> F64:
    """(n, width) matrix of per-row values, NaN where a row has none."""
    out = np.full((len(frame), width), np.nan)
    for i, k in enumerate(frame.keys()):
        v = values.get(k)
        if v is not None:
            out[i] = np.asarray(v, dtype=float)
    return out


# --------------------------------------------------------------------------
# family spec + adapter protocol
@dataclass(frozen=True)
class FamilySpec:
    """What the adapter declares about one family (s.8, s.18a)."""

    family: str
    markets: Mapping[
        str, str
    ]  # market -> kind: count | points | binary | spread | custom
    primary_market: str
    features: tuple[str, ...]
    direction: tuple[int, ...]  # +1 / -1 / 0 (no registered direction) per feature
    c_mat: float
    totals: Mapping[str, str] = field(default_factory=dict)  # total -> side market
    inherit: Mapping[str, str] = field(default_factory=dict)  # market -> beta source
    mode: str = (
        "beta"  # beta | offset (fixed coefficient 1, F10 / T4) | replace (T1-T3, V1)
    )
    grid: tuple[float, ...] = ()
    interact_eta: tuple[int, ...] = ()  # features multiplied by eta_R (C1)
    bucket: str = "abs_x"  # abs_x | abs_eta | natural ("bucket" stratum)
    tau: float | None = None
    levels: tuple[str, ...] = ("K",)  # ("U", "K") when U != K
    has_lag: bool = False  # S2 lagged control: feature level "lag"
    control_markets: tuple[str, ...] = ()  # S2 mechanism-free control, outside Delta
    shared_component: bool = True  # P7: placebo shares a component with the feature
    p2_spread_r: float = 1.10  # V2 / C2 materiality ratio


@runtime_checkable
class SportAdapter(Protocol):
    sport: str
    specs: Mapping[str, FamilySpec]

    def baseline_rows(self, family: str) -> Iterable[BaselineRow]: ...

    def feature_rows(
        self, family: str, level: str, grid_value: float | None
    ) -> Mapping[RowKey, Sequence[float]]: ...

    def outcomes(self, family: str) -> Mapping[RowKey, float]: ...

    def clusters(self, family: str) -> Mapping[int, tuple[tuple[int, ...], ...]]: ...

    def strata(self, family: str) -> Mapping[str, Mapping[RowKey, str]]: ...

    def placebo_draw(
        self, family: str, level: str, seed: int, grid_value: float | None
    ) -> Mapping[RowKey, PlaceboDraw]: ...


def load_adapter(sport: str) -> SportAdapter:
    mod = importlib.import_module(f"scripts.sofa.measure_meta_{sport}")
    adapter = mod.make_adapter()
    if not isinstance(adapter, SportAdapter):
        raise TypeError(f"measure_meta_{sport}.make_adapter() is not a SportAdapter")
    return adapter


# --------------------------------------------------------------------------
# links, losses (score)
def link(kind: str, c: F64) -> F64:
    if kind == "binary":
        p = np.clip(c, 1e-12, 1 - 1e-12)
        return np.asarray(np.log(p / (1 - p)), dtype=float)
    return np.asarray(np.log(np.maximum(c, 1e-12)), dtype=float)


def inv_link(kind: str, eta: F64) -> F64:
    if kind == "binary":
        return np.asarray(1.0 / (1.0 + np.exp(-eta)), dtype=float)
    return np.asarray(np.exp(eta), dtype=float)


def nb_loss(y: F64, mu: F64, alpha: F64) -> F64:
    """NB log loss per row with the installed alpha (centre_replay.nb_logloss)."""
    return np.array(
        [
            nb_logloss(float(a), float(b), float(c))
            for a, b, c in zip(y, mu, alpha, strict=True)
        ]
    )


def bernoulli_loss(y: F64, p: F64) -> F64:
    q = np.clip(p, 1e-12, 1 - 1e-12)
    return np.asarray(-(y * np.log(q) + (1 - y) * np.log(1 - q)), dtype=float)


def normal_loss(y: F64, mu: F64, sd: F64) -> F64:
    return np.asarray(
        0.5 * np.log(2 * np.pi * sd**2) + (y - mu) ** 2 / (2 * sd**2), dtype=float
    )


def squared_error(y: F64, c: F64) -> F64:
    return np.asarray((y - c) ** 2, dtype=float)


CustomLoss = Callable[[str, F64, F64, F64], F64]  # (market, eta, aux, y) -> loss


def row_loss(
    kind: str,
    y: F64,
    centre: F64,
    dispersion: F64,
    aux: F64,
    market: str = "",
    custom: CustomLoss | None = None,
) -> F64:
    """Log score of one arm. The dispersion is the frame's own column - the same
    alpha / SD in every arm (s.6); only the centre differs."""
    if kind == "count":
        return nb_loss(y, centre, dispersion)
    if kind == "binary":
        return bernoulli_loss(y, centre)
    if kind == "points":
        return normal_loss(y, centre, dispersion)
    if kind == "spread":
        return normal_loss(y, aux, centre)
    if kind == "custom" and custom is not None:
        return custom(market, link("custom", centre), aux, y)
    raise ValueError(f"unknown kind {kind}")


def calibration(p: F64, y: F64) -> dict[str, float]:
    """Logistic recalibration y ~ a + b logit p: slope b, intercept a."""
    z = link("binary", p)
    theta, _ = fit_glm(
        "binary",
        y,
        np.zeros(len(y)),
        np.column_stack([np.ones(len(y)), z]),
        np.arange(len(y), dtype=np.int64),
    )
    return {"intercept": float(theta[0]), "slope": float(theta[1])}


def ece_high(p: F64, y: F64, lo: float = 0.70, bins: int = 10) -> float:
    """ECE over p >= lo in `bins` equal-width bins of [lo, 1]."""
    sel = p >= lo
    if not sel.any():
        return float("nan")
    edges = np.linspace(lo, 1.0, bins + 1)
    idx = np.clip(np.searchsorted(edges, p[sel], side="right") - 1, 0, bins - 1)
    tot, out = int(sel.sum()), 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            out += (
                m.sum() / tot * abs(float(y[sel][m].mean()) - float(p[sel][m].mean()))
            )
    return out


def ratio_by_decile(x: F64, y: F64, c: F64) -> list[dict[str, float]]:
    """sum y / sum c by decile of the feature."""
    if len(x) == 0:
        return []
    edges = np.quantile(x, np.linspace(0, 1, 11))
    idx = np.clip(np.searchsorted(edges, x, side="right") - 1, 0, 9)
    out = []
    for d in range(10):
        m = idx == d
        if m.any():
            out.append(
                {
                    "decile": d,
                    "n": int(m.sum()),
                    "x_mean": float(x[m].mean()),
                    "ratio": float(y[m].sum() / c[m].sum()),
                }
            )
    return out


# --------------------------------------------------------------------------
# estimation (s.6, s.7)
def _derivs(
    kind: str, y: F64, eta: F64, aux: F64, custom: Callable[[F64], F64] | None
) -> tuple[F64, F64, float]:
    """Per-row first / second derivative of the fitting loss in eta, and the loss.
    counts / points: Poisson pseudo-likelihood; binary: Bernoulli; spread:
    normal on log s (Fisher information 2)."""
    if kind in ("count", "points"):
        mu = np.exp(eta)
        return mu - y, mu, float((mu - y * eta).sum())
    if kind == "binary":
        p = 1.0 / (1.0 + np.exp(-eta))
        return p - y, p * (1 - p), float((np.logaddexp(0, eta) - y * eta).sum())
    if kind == "spread":
        r2 = (y - aux) ** 2 * np.exp(-2 * eta)
        return 1 - r2, np.full(len(y), 2.0), float((eta + r2 / 2).sum())
    if kind == "custom" and custom is not None:
        h = 1e-4
        l0, lp, lm = custom(eta), custom(eta + h), custom(eta - h)
        g = (lp - lm) / (2 * h)
        hh = np.maximum((lp - 2 * l0 + lm) / h**2, 1e-8)
        return g, hh, float(l0.sum())
    raise ValueError(f"unknown kind {kind}")


def fit_glm(
    kind: str,
    y: F64,
    offset: F64,
    z: F64,
    cluster: I64,
    aux: F64 | None = None,
    custom: Callable[[F64], F64] | None = None,
) -> tuple[F64, F64]:
    """Newton on eta = offset + z theta; returns theta and its cluster-robust
    SE (sandwich over `cluster`). All-zero columns are pinned at 0 (SE inf)."""
    n, k = z.shape
    a = np.zeros(n) if aux is None else aux
    live = (
        np.array([bool(np.any(z[:, j] != 0)) for j in range(k)])
        if n
        else np.zeros(k, bool)
    )
    theta, se = np.zeros(k), np.full(k, np.inf)
    if n == 0 or not live.any():
        return theta, se
    zl = z[:, live]
    th = np.zeros(int(live.sum()))

    _, _, loss = _derivs(kind, y, offset + zl @ th, a, custom)
    for _ in range(100):
        g1, g2, _ = _derivs(kind, y, offset + zl @ th, a, custom)
        grad = zl.T @ g1
        hess = (zl * g2[:, None]).T @ zl + 1e-10 * np.eye(len(th))
        step = np.linalg.solve(hess, grad)
        t = 1.0
        while True:
            cand = th - t * step
            _, _, new = _derivs(kind, y, offset + zl @ cand, a, custom)
            if new <= loss + 1e-12 or t < 1e-6:
                break
            t /= 2
        th, loss = cand, new
        if float(np.max(np.abs(t * step))) < 1e-10:
            break
    g1, g2, _ = _derivs(kind, y, offset + zl @ th, a, custom)
    hess = (zl * g2[:, None]).T @ zl + 1e-10 * np.eye(len(th))
    _, inv = np.unique(cluster, return_inverse=True)
    ncl = int(inv.max()) + 1
    u = np.zeros((ncl, len(th)))
    np.add.at(u, inv, zl * g1[:, None])
    hinv = np.linalg.inv(hess)
    cov = hinv @ (u.T @ u) @ hinv if ncl >= 2 else np.full_like(hinv, np.inf)
    theta[live] = th
    se[live] = np.sqrt(np.maximum(np.diag(cov), 0.0))
    return theta, se


def shrink(theta: F64, se: F64, tau: float) -> F64:
    """beta_shr = beta * tau^2 / (tau^2 + SE^2) per coefficient (s.7)."""
    w = np.where(np.isfinite(se), tau**2 / (tau**2 + se**2), 0.0)
    return np.asarray(theta * w, dtype=float)


def r_centre(kind: str, centre: F64, a: float, b: float) -> F64:
    """R arm: link c_R = a + b link c (spread: b = 1, log s_R = a + log s)."""
    return inv_link(kind, a + b * link(kind, centre))


def candidate_centre(kind: str, c_r: F64, beta: F64, x: F64) -> F64:
    """c' = c_R exp(beta . x) (counts, points, spread);
    logit p' = logit p_R + beta . x (binary)."""
    return inv_link(kind, link(kind, c_r) + x @ beta)


def candidate_total(
    total_r: F64, side_r_home: F64, side_r_away: F64, side_c_home: F64, side_c_away: F64
) -> F64:
    """Candidate total = production total after R x (c'_h + c'_a) / (c_R,h + c_R,a)
    (s.6, D-M25). At x = 0 it is the R total exactly."""
    return np.asarray(
        total_r * ((side_c_home + side_c_away) / (side_r_home + side_r_away)),
        dtype=float,
    )


# --------------------------------------------------------------------------
# walk-forward machinery
@dataclass
class MarketFit:
    kind: str
    r: list[float]  # shrunk (a, b - 1)
    cand: list[float]  # shrunk (a', b' - 1, beta...) or (a', b' - 1)
    r_se: list[float]
    cand_se: list[float]
    sd: list[float]  # feature standardisation (s.7, D-M12)
    beta_from: str | None = None  # inherited market
    n_fit: int = 0
    r_raw: list[float] = field(default_factory=list)  # unshrunk
    cand_raw: list[float] = field(default_factory=list)  # unshrunk


def _kind_tau(spec: FamilySpec, kind: str) -> float:
    if spec.tau is not None:
        return spec.tau
    if kind not in TAU:
        raise ValueError(f"{spec.family}: kind {kind} needs an explicit tau")
    return TAU[kind]


def _design_r(kind: str, eta_base: F64) -> tuple[F64, F64]:
    n = len(eta_base)
    if kind == "spread":
        return eta_base, np.ones((n, 1))
    return eta_base, np.column_stack([np.ones(n), eta_base])


def _r_eta(kind: str, eta_base: F64, r: Sequence[float]) -> F64:
    off, z = _design_r(kind, eta_base)
    return np.asarray(off + z @ np.asarray(r[: z.shape[1]]), dtype=float)


def _prep_x(spec: FamilySpec, x: F64, eta_r: F64) -> F64:
    out = x.copy()
    for j in spec.interact_eta:
        out[:, j] = out[:, j] * eta_r
    return out


def _cand_eta(
    spec: FamilySpec,
    kind: str,
    eta_base: F64,
    x: F64,
    fit: MarketFit,
    beta_override: F64 | None = None,
) -> F64:
    """Linear predictor of the candidate arm (s.7): link c' = link c_R + beta . x
    on the R arm's final centre (beta estimated jointly with a', b'); offset
    mode (F10 / T4) c' = c_R exp(x); replace mode (T1-T3, V1) = the
    recalibration (a', b') fitted on the candidate's own forecasts."""
    eta_r = _r_eta(kind, eta_base, fit.r)
    xp = _prep_x(spec, x, eta_r)
    if spec.mode == "replace":
        off, z = _design_r(kind, eta_base + xp[:, 0])
        return np.asarray(off + z @ np.asarray(fit.cand), dtype=float)
    if spec.mode == "offset":
        return np.asarray(eta_r + xp[:, 0], dtype=float)
    k = len(spec.features)
    beta = (
        beta_override
        if beta_override is not None
        else np.asarray(fit.cand[len(fit.cand) - k :])
    )
    return np.asarray(eta_r + (xp / np.asarray(fit.sd)) @ beta, dtype=float)


def fit_market(
    spec: FamilySpec,
    kind: str,
    y: F64,
    centre: F64,
    x: F64,
    cluster: I64,
    aux: F64,
    custom: Callable[[F64], F64] | None = None,
    inherit_from: MarketFit | None = None,
) -> MarketFit:
    """R arm and candidate on the fitting rows of one market. beta is estimated
    jointly with (a', b') (s.6) and applied on top of c_R (s.7); every
    coefficient is shrunk with the family's tau (D-M11)."""
    tau = _kind_tau(spec, kind)
    eta_base = link(kind, centre)
    off, z = _design_r(kind, eta_base)
    r, r_se = fit_glm(kind, y, off, z, cluster, aux, custom)
    r_s = shrink(r, r_se, tau)
    eta_r = off + z @ r_s
    xp = _prep_x(spec, x, eta_r)
    k = xp.shape[1]
    if spec.mode == "offset":  # no free coefficient: c' = c_R exp(x)
        return MarketFit(
            kind,
            r_s.tolist(),
            r_s.tolist(),
            r_se.tolist(),
            r_se.tolist(),
            [1.0] * k,
            n_fit=len(y),
            r_raw=r.tolist(),
            cand_raw=r.tolist(),
        )
    if spec.mode == "replace":
        sd = [1.0] * k
        off_c, z_c = _design_r(kind, eta_base + xp[:, 0])
        c, c_se = fit_glm(kind, y, off_c, z_c, cluster, aux, custom)
        cand = shrink(c, c_se, tau)
        return MarketFit(
            kind,
            r_s.tolist(),
            cand.tolist(),
            r_se.tolist(),
            c_se.tolist(),
            sd,
            n_fit=len(y),
            r_raw=r.tolist(),
            cand_raw=c.tolist(),
        )
    if inherit_from is not None:
        sd = list(inherit_from.sd)
        beta = np.asarray(inherit_from.cand[len(inherit_from.cand) - k :])
        c, c_se = fit_glm(
            kind, y, off + (xp / np.asarray(sd)) @ beta, z, cluster, aux, custom
        )
        cand = np.concatenate([shrink(c, c_se, tau), beta])
        return MarketFit(
            kind,
            r_s.tolist(),
            cand.tolist(),
            r_se.tolist(),
            c_se.tolist() + [0.0] * k,
            sd,
            beta_from="inherited",
            n_fit=len(y),
            r_raw=r.tolist(),
            cand_raw=[*c.tolist(), *beta.tolist()],
        )
    sdv = np.std(xp, axis=0) if len(xp) else np.ones(k)
    sd = [float(s) if s > 0 else 1.0 for s in sdv]
    zc = np.column_stack([z, xp / np.asarray(sd)])
    c, c_se = fit_glm(kind, y, off, zc, cluster, aux, custom)
    cand = shrink(c, c_se, tau)
    return MarketFit(
        kind,
        r_s.tolist(),
        cand.tolist(),
        r_se.tolist(),
        c_se.tolist(),
        sd,
        n_fit=len(y),
        r_raw=r.tolist(),
        cand_raw=c.tolist(),
    )


# --------------------------------------------------------------------------
# folds and arms
def side_markets(spec: FamilySpec) -> list[str]:
    plain = [m for m in spec.markets if m not in spec.totals and m not in spec.inherit]
    return plain + [
        m for m in spec.markets if m in spec.inherit and m not in spec.totals
    ]


def usable_rows(spec: FamilySpec, frame: Frame, x: F64) -> B1D:
    """A side / player row enters with all its features; a total row when both
    sides of its side market enter in the same match."""
    has_x = np.all(np.isfinite(x), axis=1) if x.shape[1] else np.ones(len(frame), bool)
    ok = has_x & np.isin(frame.market, list(spec.markets))
    ok &= ~np.isin(frame.market, list(spec.totals))
    for tot, side in spec.totals.items():
        both: dict[int, int] = {}
        for e in frame.event_id[ok & (frame.market == side) & (frame.side >= 0)]:
            both[int(e)] = both.get(int(e), 0) + 1
        good = np.array([both.get(int(e), 0) == 2 for e in frame.event_id], dtype=bool)
        ok |= (frame.market == tot) & good
    return np.asarray(ok, dtype=bool)


CustomFor = Callable[[str, F64, F64], Callable[[F64], F64]] | None


def fit_fold(
    spec: FamilySpec,
    frame: Frame,
    x: F64,
    y: F64,
    fit_mask: B1D,
    custom_for: CustomFor = None,
) -> dict[str, MarketFit]:
    """Every market's R arm and candidate on the rows of `fit_mask` (with y)."""
    use = usable_rows(spec, frame, x) & fit_mask & np.isfinite(y)
    fits: dict[str, MarketFit] = {}
    for m in side_markets(spec):
        kind = spec.markets[m]
        sel = use & (frame.market == m)
        cust = custom_for(m, frame.aux[sel], y[sel]) if custom_for else None
        src = fits.get(spec.inherit[m]) if m in spec.inherit else None
        fits[m] = fit_market(
            spec,
            kind,
            y[sel],
            frame.centre[sel],
            x[sel],
            frame.cluster[sel],
            frame.aux[sel],
            cust,
            inherit_from=src,
        )
    for m in spec.totals:
        kind = spec.markets[m]
        sel = use & (frame.market == m)
        off, z = _design_r(kind, link(kind, frame.centre[sel]))
        r, r_se = fit_glm(kind, y[sel], off, z, frame.cluster[sel], frame.aux[sel])
        r_s = shrink(r, r_se, _kind_tau(spec, kind))
        fits[m] = MarketFit(
            kind,
            r_s.tolist(),
            r_s.tolist(),
            r_se.tolist(),
            r_se.tolist(),
            [],
            beta_from="total",
            n_fit=int(sel.sum()),
            r_raw=r.tolist(),
            cand_raw=r.tolist(),
        )
    return fits


def predict_fold(
    spec: FamilySpec,
    frame: Frame,
    x: F64,
    fits: Mapping[str, MarketFit],
    pred_mask: B1D,
    beta_override: Mapping[str, F64] | None = None,
) -> tuple[F64, F64]:
    """(c_R, c') per row of `pred_mask` (NaN elsewhere)."""
    n = len(frame)
    c_r, c_c = np.full(n, np.nan), np.full(n, np.nan)
    use = usable_rows(spec, frame, x) & pred_mask
    for m in side_markets(spec):
        if m not in fits:
            continue
        kind, f = spec.markets[m], fits[m]
        sel = use & (frame.market == m)
        eb = link(kind, frame.centre[sel])
        c_r[sel] = inv_link(kind, _r_eta(kind, eb, f.r))
        bo = beta_override.get(m) if beta_override else None
        c_c[sel] = inv_link(kind, _cand_eta(spec, kind, eb, x[sel], f, bo))
    for tot, side in spec.totals.items():
        if tot not in fits:
            continue
        kind = spec.markets[tot]
        sel = np.flatnonzero(use & (frame.market == tot))
        tr = inv_link(kind, _r_eta(kind, link(kind, frame.centre[sel]), fits[tot].r))
        pos = {
            (int(e), int(s)): i
            for i, (e, s) in enumerate(zip(frame.event_id, frame.side, strict=True))
            if frame.market[i] == side and use[i]
        }
        hr, ar, hc, ac = (np.full(len(sel), np.nan) for _ in range(4))
        for j, i in enumerate(sel):
            e = int(frame.event_id[i])
            if (e, 0) in pos and (e, 1) in pos:
                h, a = pos[(e, 0)], pos[(e, 1)]
                hr[j], ar[j], hc[j], ac[j] = c_r[h], c_r[a], c_c[h], c_c[a]
        c_r[sel] = tr
        c_c[sel] = candidate_total(tr, hr, ar, hc, ac)
    return c_r, c_c


@dataclass
class Folds:
    labels: list[int]  # month start of each predicted dev month
    fits: list[dict[str, MarketFit]]


def walk_forward(
    spec: FamilySpec, frame: Frame, x: F64, y: F64, custom_for: CustomFor = None
) -> tuple[F64, F64, I64, Folds]:
    """Development walk-forward (s.7): month m predicted with coefficients fitted
    on rows starting strictly before the first day of m. The first dev month
    has no history and is never predicted; months 1-2 are burn-in (unscored)."""
    assert_dev_only(frame, "fit")
    n = len(frame)
    c_r, c_c = np.full(n, np.nan), np.full(n, np.nan)
    month = np.full(n, -1, dtype=np.int64)
    in_dev = np.isin(frame.split, ("burnin", "dev"))
    months = dev_months(spec.family)
    folds = Folds([], [])
    for i, m in enumerate(months):
        if i == 0:
            continue
        nxt = months[i + 1] if i + 1 < len(months) else PERIODS[spec.family].dev_end
        fits = fit_fold(spec, frame, x, y, in_dev & (frame.ts < m), custom_for)
        pred = in_dev & (frame.ts >= m) & (frame.ts < nxt)
        r, c = predict_fold(spec, frame, x, fits, pred)
        c_r[pred], c_c[pred], month[pred] = r[pred], c[pred], m
        folds.labels.append(m)
        folds.fits.append(fits)
    return c_r, c_c, month, folds


def final_fit(
    spec: FamilySpec, frame: Frame, x: F64, y: F64, custom_for: CustomFor = None
) -> dict[str, MarketFit]:
    """Coefficients frozen from the whole development (burn-in + dev rows)."""
    assert_dev_only(frame, "fit")
    return fit_fold(
        spec, frame, x, y, np.isin(frame.split, ("burnin", "dev")), custom_for
    )


def choose_grid(
    month: I64,
    scored_delta: Mapping[float, F64],
    grid: Sequence[float],
) -> dict[int, float]:
    """Grid value per predicted month: the value with the lowest summed
    Delta (cand - R) over rows of strictly earlier predicted months; ties and
    a month with no history -> the first grid value. Key -1 = the exam's
    choice (all predicted dev months)."""
    out: dict[int, float] = {}
    labels = sorted({int(m) for m in month if m >= 0})
    for m in [*labels, -1]:
        prior = (month >= 0) & (month < m) if m >= 0 else month >= 0
        best, best_v = grid[0], math.inf
        if prior.any():
            for g in grid:
                v = float(np.nansum(scored_delta[g][prior]))
                if v < best_v - 1e-15:
                    best, best_v = g, v
        out[m] = best
    return out


# --------------------------------------------------------------------------
# scoring, Delta, bootstrap, halves
def arm_losses(
    spec: FamilySpec,
    frame: Frame,
    y: F64,
    c_r: F64,
    c_c: F64,
    custom: Callable[[str, F64, F64, F64], F64] | None = None,
) -> tuple[F64, F64]:
    """Per-row log score of R and candidate; the dispersion column is shared."""
    n = len(frame)
    l_r, l_c = np.full(n, np.nan), np.full(n, np.nan)
    ok = np.isfinite(c_r) & np.isfinite(c_c) & np.isfinite(y)
    for m, kind in spec.markets.items():
        sel = ok & (frame.market == m)
        if not sel.any():
            continue
        cust: CustomLoss | None = None
        if custom is not None:

            def cust(mk: str, eta: F64, aux: F64, yy: F64) -> F64:
                assert custom is not None
                return custom(mk, eta, aux, yy)

        d, a = frame.dispersion[sel], frame.aux[sel]
        l_r[sel] = row_loss(kind, y[sel], c_r[sel], d, a, m, cust)
        l_c[sel] = row_loss(kind, y[sel], c_c[sel], d, a, m, cust)
    return l_r, l_c


def delta_mask(spec: FamilySpec, frame: Frame, l_r: F64, l_c: F64) -> B1D:
    """Rows of Delta_f: scored, not a control market."""
    return np.asarray(
        np.isfinite(l_r)
        & np.isfinite(l_c)
        & ~np.isin(frame.market, list(spec.control_markets)),
        dtype=bool,
    )


@dataclass(frozen=True)
class EventIndex:
    events: I64  # event ids, ordered by (start, id)
    ts: I64
    row_event: I64  # per row: index into events (-1 when absent)


def event_index(event_id: I64, ts: I64) -> EventIndex:
    order: dict[int, int] = {}
    for e, t in zip(event_id, ts, strict=True):
        order.setdefault(int(e), int(t))
    evs = sorted(order, key=lambda e: (order[e], e))
    pos = {e: i for i, e in enumerate(evs)}
    return EventIndex(
        np.array(evs, dtype=np.int64),
        np.array([order[e] for e in evs], dtype=np.int64),
        np.array([pos[int(e)] for e in event_id], dtype=np.int64),
    )


def per_event(ix: EventIndex, values: F64, mask: B1D) -> tuple[F64, F64]:
    """(sum of values, 1 if the event has a row) per event: Delta_f is the mean
    over matches of the summed row differences (s.7)."""
    n = len(ix.events)
    num = np.bincount(ix.row_event[mask], weights=values[mask], minlength=n).astype(
        float
    )
    den = (np.bincount(ix.row_event[mask], minlength=n) > 0).astype(float)
    return num, den


def build_factors(
    events: I64,
    labels: Mapping[int, tuple[tuple[int, ...], ...]],
) -> list[tuple[int, list[I64]]]:
    """cluster_boot factors from per-event labels: factor k has one index
    array per label slot (football (home,), (away,); tennis (p1, p2), (week,))."""
    lab = [labels[int(e)] for e in events]
    nf = len(lab[0]) if lab else 0
    out: list[tuple[int, list[I64]]] = []
    for k in range(nf):
        vals = sorted({v for row in lab for v in row[k]})
        pos = {v: i for i, v in enumerate(vals)}
        width = len(lab[0][k])
        arrs = [
            np.array([pos[row[k][j]] for row in lab], dtype=np.int64)
            for j in range(width)
        ]
        out.append((len(vals), arrs))
    return out


@dataclass(frozen=True)
class DeltaStat:
    point: float
    upper95: float
    lower05: float
    lo025: float
    hi975: float
    p: float
    n_events: int
    n_rows: int


def delta_stat(
    num: F64,
    den: F64,
    factors: list[tuple[int, list[I64]]],
    n_rows: int,
    seed: int = SEED,
    reps: int | None = None,
) -> tuple[DeltaStat, F64]:
    """Two-way cluster bootstrap (measure_schedule_exam.cluster_boot, seed
    passed explicitly), one-sided p = share of replicates >= 0 (min 1/reps)."""
    reps = REPS if reps is None else reps
    d = float(den.sum())
    point = float(num.sum() / d) if d > 0 else float("nan")
    boot = cluster_boot(num, den, factors, reps=reps, seed=seed)
    q = np.quantile(boot, [0.05, 0.95, 0.025, 0.975])
    return DeltaStat(
        point,
        float(q[1]),
        float(q[0]),
        float(q[2]),
        float(q[3]),
        one_sided_p(boot),
        int(d),
        n_rows,
    ), boot


def halves(ix: EventIndex) -> tuple[B1D, B1D]:
    """Split at the median start: the first n // 2 events by (start, id) and
    the rest (equal counts, s.3)."""
    n = len(ix.events)
    first = np.zeros(n, dtype=bool)
    first[: n // 2] = True
    return first, ~first


def halves_delta(num: F64, den: F64, ix: EventIndex) -> tuple[float, float]:
    a, b = halves(ix)
    da, db = float((den * a).sum()), float((den * b).sum())
    return (
        float((num * a).sum() / da) if da else float("nan"),
        float((num * b).sum() / db) if db else float("nan"),
    )


# --------------------------------------------------------------------------
# power, materiality, multiplicity (s.9, s.10)
def g_u(share: float, c_mat: float, v: float) -> float:
    return min(G_U_CAP, share * c_mat**2 / (2 * v))


def n_required(v: float, c: float) -> float:
    return POWER_K * DEFF * v / c**2 if c > 0 else math.inf


def variance_term(kind: str, centre: F64, dispersion: F64) -> float:
    """v of s.9 at the mean: 1/mu + alpha (NB), (sd/mu)^2 (points), p(1-p)."""
    if kind == "count":
        return 1.0 / float(np.mean(centre)) + float(np.mean(dispersion))
    if kind == "points":
        return float(np.mean(dispersion)) ** 2 / float(np.mean(centre)) ** 2
    if kind == "binary":
        p = float(np.mean(centre))
        return p * (1 - p)
    return float("nan")


def effect_size(kind: str, c_r: F64, c_c: F64) -> F64:
    """|c'/c_R - 1| (counts, points, spread) or |p' - p_R| (binary)."""
    if kind == "binary":
        return np.asarray(np.abs(c_c - c_r), dtype=float)
    return np.asarray(np.abs(c_c / c_r - 1), dtype=float)


def bucket_threshold(spec: FamilySpec, x: F64, eta: F64) -> float:
    """Frozen p70 of |x| (one feature) or |eta| from development rows (D-M13)."""
    v = np.abs(x[:, 0]) if spec.bucket == "abs_x" else np.abs(eta)
    v = v[np.isfinite(v)]
    return float(np.quantile(v, BUCKET_Q)) if len(v) else math.inf


def in_bucket(
    spec: FamilySpec, threshold: float, x: F64, eta: F64, natural: B1D | None
) -> B1D:
    if spec.bucket == "natural":
        if natural is None:
            raise ValueError(f"{spec.family}: natural bucket needs a 'bucket' stratum")
        return natural
    v = np.abs(x[:, 0]) if spec.bucket == "abs_x" else np.abs(eta)
    return np.asarray(np.isfinite(v) & (v >= threshold), dtype=bool)


def holm_registered(
    pvals: Mapping[str, float], pooled: bool = False, alpha: float = ALPHA
) -> dict[str, dict[str, Any]]:
    """Holm over all 25 registered families (D-M1): a family without an exam
    enters with p = 1; pooled F5+F7 = one p in F5's place, F7 p = 1."""
    unknown = set(pvals) - set(FAMILIES)
    if unknown:
        raise ValueError(f"not registered: {sorted(unknown)}")
    full = {f: float(pvals.get(f, 1.0)) for f in FAMILIES}
    if pooled:
        full[POOL_CHILD] = 1.0
    for f in NO_EXAM:
        full[f] = 1.0
    return holm(full, alpha)


# --------------------------------------------------------------------------
# placebo (s.11) and the as-of invariance helper (s.13)
def draw_earlier(
    pool: Sequence[tuple[int, int]],
    ts: int,
    event_id: int,
    rng: np.random.Generator,
    min_back: int = 3,
) -> tuple[int, int] | None:
    """One (ts, event_id) of `pool` (the team-season's matches) starting
    strictly before `ts`, not the match itself and at least `min_back`
    matches back; None when nothing is admissible."""
    earlier = sorted((t, e) for t, e in pool if t < ts and e != event_id)
    allowed = earlier[: max(0, len(earlier) - (min_back - 1))]
    if not allowed:
        return None
    return allowed[int(rng.integers(0, len(allowed)))]


def check_draws(frame: Frame, draws: Mapping[RowKey, PlaceboDraw]) -> None:
    """Every placebo draw comes from a strictly earlier match (s.11)."""
    by_key = dict(
        zip(frame.keys(), zip(frame.event_id, frame.ts, strict=True), strict=True)
    )
    for k, d in draws.items():
        if k not in by_key:
            continue
        e, t = by_key[k]
        if d.donor_event_id == int(e) or d.donor_ts >= int(t):
            raise PlaceboLeakError(
                f"{k}: donor {d.donor_event_id} at {d.donor_ts} not before {t}"
            )


def placebo_matrix(
    frame: Frame, draws: Mapping[RowKey, PlaceboDraw], width: int
) -> F64:
    check_draws(frame, draws)
    return align(frame, {k: d.x for k, d in draws.items()}, width)


def as_of_invariant(
    feature_fn: Callable[[list[dict[str, Any]]], Sequence[Any]],
    records: list[dict[str, Any]],
    r: int,
    outcome_keys: Sequence[str],
    seeds: Sequence[int] = (0, 1, 2, 3, 4),
) -> bool:
    """s.13 invariance test for adapters: permuting the outcomes of record r
    and of every later record (records sorted by start) must not change the
    feature of record r. Returns True, raises AssertionError otherwise."""
    base = feature_fn([dict(x) for x in records])[r]
    tail = len(records) - r
    for s in seeds:
        perm = np.random.default_rng(s).permutation(tail)
        recs = [dict(x) for x in records]
        for j in range(tail):
            src = records[r + int(perm[j])]
            for k in outcome_keys:
                recs[r + j][k] = src[k]
        got = feature_fn(recs)[r]
        if not (
            got == base
            or (
                isinstance(got, float)
                and isinstance(base, float)
                and math.isnan(got)
                and math.isnan(base)
            )
        ):
            raise AssertionError(
                f"record {r}: feature {base} -> {got} after permuting y"
            )
    return True


# --------------------------------------------------------------------------
# study files
@dataclass(frozen=True)
class Study:
    root: Path = STUDY_DIR
    repo: Path = REPO
    exam_log: Path = EXAM_LOG
    frozen_dir: Path = FROZEN_DIR
    spec_sha: str = SPEC_SHA

    @property
    def looks(self) -> Path:
        return self.root / "looks.jsonl"

    @property
    def seal_manifest(self) -> Path:
        return self.root / "seal_manifest.json"

    @property
    def source_manifest(self) -> Path:
        return self.root / "source_manifest.json"

    @property
    def freeze_manifest(self) -> Path:
        return self.root / "freeze_manifest.json"

    @property
    def fake_runs(self) -> Path:
        return self.root / "fake_runs.jsonl"

    @property
    def access_log(self) -> Path:
        return self.root / "exam_access.log"

    def path(
        self,
        family: str,
        what: str,
        level: str | None = None,
        ext: str = "json",
        grid_index: int | None = None,
    ) -> Path:
        name = f"{what}_{family}" + (f"_{level}" if level else "")
        name += f"_g{grid_index}" if grid_index is not None else ""
        return self.root / SPORT_OF[family] / f"{name}.{ext}"


def md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, sort_keys=True, default=_jsonable) + "\n")
    tmp.replace(path)


def _jsonable(o: Any) -> Any:
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    if hasattr(o, "_asdict"):
        return o._asdict()
    if hasattr(o, "__dataclass_fields__"):
        return {f.name: getattr(o, f.name) for f in fields(o)}
    raise TypeError(type(o))


def save_array(path: Path, **arrays: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        np.savez(f, **arrays)


def load_y(path: Path, n: int) -> F64:
    out = np.full(n, np.nan)
    with np.load(path, allow_pickle=False) as z:
        out[z["row"]] = z["y"]
    return out


def write_outcomes(
    study: Study, family: str, frame: Frame, y_map: Mapping[RowKey, float]
) -> dict[str, int]:
    """y of burn-in + dev rows to y_dev, exam rows to y_exam (sealed, G2);
    warm-up / burned / no-exam outcomes are not kept."""
    y = align(frame, {k: (v,) for k, v in y_map.items()}, 1)[:, 0]
    has = np.isfinite(y)
    dev = has & np.isin(frame.split, ("burnin", "dev"))
    exam = has & (frame.split == "exam")
    save_array(
        study.path(family, "y_dev", ext="npz"), row=np.flatnonzero(dev), y=y[dev]
    )
    out = {"dev": int(dev.sum()), "exam": int(exam.sum())}
    if PERIODS[family].exam is not None:
        p = study.path(family, "y_exam", ext="npz")
        if p.exists() and guard.is_sealed(p):
            raise GuardRefusalError(f"{p}: already sealed, never rewritten")
        save_array(p, row=np.flatnonzero(exam), y=y[exam])
        guard.seal([p], study.root, study.seal_manifest)
    return out


def record_sources(study: Study, paths: Iterable[Path]) -> dict[str, str]:
    doc = (
        json.loads(study.source_manifest.read_text())
        if study.source_manifest.exists()
        else {}
    )
    for p in paths:
        doc[str(p)] = md5(p)
    write_json(study.source_manifest, doc)
    return dict(doc)


def source_problems(study: Study) -> list[str]:
    if not study.source_manifest.exists():
        return []
    doc = json.loads(study.source_manifest.read_text())
    return [
        f"{p}: md5 changed"
        for p, h in doc.items()
        if not Path(p).exists() or md5(Path(p)) != h
    ]


def dev_problems(study: Study) -> list[str]:
    """G2 before every development run: the seal holds and the sources are
    the recorded bytes."""
    probs = source_problems(study)
    if study.seal_manifest.exists():
        probs += guard.seal_problems(
            study.root, study.seal_manifest, ["*/y_exam_*.npz"]
        )
    return probs


# --------------------------------------------------------------------------
# G3: development looks
def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(ln) for ln in path.read_text().splitlines() if ln.strip()]


def log_look(
    study: Study,
    family: str,
    run: int,
    level: str,
    stage: str,
    n: int,
    delta: float | None,
    ci: Sequence[float] | None,
    change: str = "",
    change_class: str = "",
    code_sha: str = "",
) -> dict[str, Any]:
    """Append one development look; a fourth run, a run going back or a
    skipped run number is refused (s.7, D-M23)."""
    prior = [r for r in read_jsonl(study.looks) if r["family"] == family]
    last = max((int(r["run"]) for r in prior), default=0)
    if run > MAX_RUNS:
        raise GuardRefusalError(
            f"{family}: run {run} > {MAX_RUNS} (a fourth run is forbidden)"
        )
    if run < last:
        raise GuardRefusalError(f"{family}: run {run} after run {last}")
    if run > last + 1:
        raise GuardRefusalError(f"{family}: run {run} skips run {last + 1}")
    if run > 1 and run == last + 1 and change_class not in ("a", "b"):
        raise GuardRefusalError(
            f"{family}: run {run} needs a change of class (a) or (b)"
        )
    rec = {
        "family": family,
        "run": run,
        "level": level,
        "stage": stage,
        "n": n,
        "delta": delta,
        "ci": list(ci) if ci is not None else None,
        "change": change,
        "change_class": change_class,
        "code_sha": code_sha or git_head(study.repo),
        "utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    study.looks.parent.mkdir(parents=True, exist_ok=True)
    with study.looks.open("a") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")
    return rec


# --------------------------------------------------------------------------
# git
def _git(
    repo: Path, *args: str, check: bool = True
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=check
    )


def git_head(repo: Path) -> str:
    r = _git(repo, "rev-parse", "HEAD", check=False)
    return r.stdout.strip() if r.returncode == 0 else ""


def dirty_paths(repo: Path, paths: Sequence[str]) -> list[str]:
    r = _git(repo, "status", "--porcelain", "--", *paths, check=False)
    return [ln for ln in r.stdout.splitlines() if ln.strip()]


# --------------------------------------------------------------------------
# S0-S6 (s.10) and the frozen file
def submission_gates(
    spec: FamilySpec,
    *,
    k: Mapping[str, float],
    u: Mapping[str, float] | None,
    r_f: float,
    g_u_value: float,
    s1_p: float | None,
    beta: Sequence[float],
    beta_lag: Sequence[float] | None,
    control_ci: Sequence[tuple[float, float]] | None,
    n_exposed: float | None,
    n_req: float | None,
    s6_ok: bool,
) -> dict[str, dict[str, Any]]:
    """Gates of submission, all against R. `k` / `u`: point, upper95, half1,
    half2 of Delta_f. Returns gate -> {pass, note}; pass None = not applicable."""
    g: dict[str, dict[str, Any]] = {}
    if u is not None:
        ok = (
            u["point"] / r_f <= -g_u_value
            and u["upper95"] < 0
            and u["half1"] < 0
            and u["half2"] < 0
        )
        g["S0"] = {
            "pass": ok,
            "note": f"U {u['point'] / r_f:.2e}/row vs -g_U {g_u_value:.1e}",
        }
    else:
        g["S0"] = {"pass": None, "note": "U = K"}
    g["S1"] = {"pass": None if s1_p is None else s1_p < 0.05, "note": f"p {s1_p}"}
    s2: bool | None = None
    notes = []
    if beta_lag is not None:
        s2 = all(abs(bl) < 0.5 * abs(b) for bl, b in zip(beta_lag, beta, strict=True))
        notes.append(f"lag {list(beta_lag)} vs {list(beta)}")
    if control_ci is not None:
        c_ok = all(lo <= 0 <= hi for lo, hi in control_ci)
        s2 = c_ok if s2 is None else (s2 and c_ok)
        notes.append(f"control CI {list(control_ci)}")
    g["S2"] = {"pass": s2, "note": "; ".join(notes) or "n/d"}
    directed = [(b, d) for b, d in zip(beta, spec.direction, strict=True) if d != 0]
    s3 = all(b * d > 0 for b, d in directed)
    if any(d == 0 for d in spec.direction):
        s3 = s3 and g["S1"]["pass"] is True and g["S2"]["pass"] is not False
    g["S3"] = {
        "pass": s3,
        "note": f"beta {list(beta)} direction {list(spec.direction)}",
    }
    g["S4"] = {
        "pass": k["point"] < 0 and k["half1"] < 0 and k["half2"] < 0,
        "note": f"Delta {k['point']:.3e} halves {k['half1']:.3e} / {k['half2']:.3e}",
    }
    if n_exposed is None or n_req is None:
        g["S5"] = {"pass": False, "note": "no counts.json exposure"}
    else:
        g["S5"] = {
            "pass": n_exposed >= n_req,
            "note": f"N exposed {n_exposed} vs {n_req:.0f}",
        }
    g["S6"] = {"pass": s6_ok, "note": "K reads nothing after t_b"}
    return g


def gates_pass(gates: Mapping[str, Mapping[str, Any]]) -> bool:
    return all(v["pass"] is not False for v in gates.values())


def fits_to_json(fits: Mapping[str, MarketFit]) -> dict[str, Any]:
    return {m: _jsonable(f) for m, f in fits.items()}


def fits_from_json(doc: Mapping[str, Any]) -> dict[str, MarketFit]:
    return {m: MarketFit(**v) for m, v in doc.items()}


def build_freeze(study: Study) -> dict[str, Any]:
    """G1b: a status for all 25 families or a refusal; written to the study
    dir and copied (with every frozen file) to the committed frozen dir."""
    statuses: dict[str, dict[str, Any]] = {}
    missing = []
    for f in FAMILIES:
        frz, ns = study.path(f, "frozen"), study.path(f, "not_submitted")
        if frz.exists():
            doc = json.loads(frz.read_text())
            st = (
                "NO_EXAM"
                if f in NO_EXAM
                else f"POOLED_INTO_{doc['pooled_into']}"
                if doc.get("pooled_into")
                else "FROZEN"
            )
            statuses[f] = {"status": st, "md5": md5(frz)}
        elif ns.exists():
            statuses[f] = {
                "status": "NOT_SUBMITTED",
                "reason": json.loads(ns.read_text()).get("reason", ""),
            }
        elif f in NO_EXAM:
            statuses[f] = {"status": "NO_EXAM", "reason": "D-M6"}
        else:
            missing.append(f)
    if missing:
        raise GuardRefusalError(f"freeze: no development status for {missing}")
    if statuses[POOL_CHILD]["status"] == f"POOLED_INTO_{POOL_PARENT}":
        if statuses[POOL_PARENT]["status"] != "FROZEN":
            raise GuardRefusalError("freeze: F7 pooled into F5, but F5 is not frozen")
        statuses[POOL_PARENT]["pooled_with"] = POOL_CHILD
    doc = {
        "study": STUDY_ID,
        "spec_sha": study.spec_sha,
        "families": statuses,
        "utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    write_json(study.freeze_manifest, doc)
    study.frozen_dir.mkdir(parents=True, exist_ok=True)
    write_json(study.frozen_dir / "freeze_manifest.json", doc)
    for f, entry in statuses.items():
        if "md5" in entry:
            (study.frozen_dir / f"frozen_{f}.json").write_bytes(
                study.path(f, "frozen").read_bytes()
            )
    return doc


# --------------------------------------------------------------------------
# the exam (s.10 P1-P7, s.15 G1b / G2 / G4)
def _log_line(*cells: str) -> str:
    return "| " + " | ".join([STUDY_ID, *cells]) + " |"


def exam_lines(study: Study, family: str, what: str) -> list[str]:
    if not study.exam_log.exists():
        return []
    head = _log_line(family, what)[:-2]
    return [ln for ln in study.exam_log.read_text().splitlines() if ln.startswith(head)]


def exam_already_run(study: Study, family: str) -> bool:
    return bool(exam_lines(study, family, "open"))


def append_exam_log(study: Study, line: str) -> None:
    study.exam_log.parent.mkdir(parents=True, exist_ok=True)
    with study.exam_log.open("a") as f:
        f.write(line + "\n")


def committed_manifest(study: Study, freeze_sha: str) -> dict[str, Any]:
    if not freeze_sha:
        raise GuardRefusalError("exam: no --freeze-sha")
    if _git(
        study.repo, "cat-file", "-e", f"{freeze_sha}^{{commit}}", check=False
    ).returncode:
        raise GuardRefusalError(f"exam: {freeze_sha} is not a commit")
    rel = (study.frozen_dir / "freeze_manifest.json").relative_to(study.repo).as_posix()
    r = _git(study.repo, "show", f"{freeze_sha}:{rel}", check=False)
    if r.returncode:
        raise GuardRefusalError(f"exam: {freeze_sha} holds no {rel}")
    doc: dict[str, Any] = json.loads(r.stdout)
    if set(doc.get("families", {})) != set(FAMILIES):
        raise GuardRefusalError(
            f"exam: {freeze_sha} freeze manifest lacks the 25 statuses"
        )
    return doc


def exam_guards(
    study: Study, family: str, mode: str, freeze_sha: str
) -> dict[str, Any]:
    """Every refusal of s.13 / s.15 before an outcome is read."""
    if mode not in ("fake", "real"):
        raise GuardRefusalError(f"exam: mode {mode}")
    man = committed_manifest(study, freeze_sha)
    st = man["families"][family]
    if st["status"] != "FROZEN":
        raise GuardRefusalError(f"exam: {family} status {st['status']} - no exam")
    code = [*CODE_PATHS, study.frozen_dir.relative_to(study.repo).as_posix()]
    dirty = dirty_paths(study.repo, code)
    if dirty:
        raise GuardRefusalError(f"exam: dirty tree {dirty[:5]}")
    for pat in ("scripts/sofa/measure_meta*.py",):
        if _git(
            study.repo, "diff", "--quiet", freeze_sha, "--", pat, check=False
        ).returncode:
            raise GuardRefusalError(f"exam: {pat} changed since {freeze_sha}")
    spec_ok = _git(
        study.repo, "diff", "--quiet", study.spec_sha, "--", PREREG, check=False
    )
    if spec_ok.returncode:
        raise GuardRefusalError(
            f"exam: {PREREG} differs from spec_sha {study.spec_sha}"
        )
    frz = study.path(family, "frozen")
    if not frz.exists() or md5(frz) != st["md5"]:
        raise GuardRefusalError(
            f"exam: {frz.name} md5 differs from the freeze manifest"
        )
    doc = json.loads(frz.read_text())
    for p, h in doc.get("inputs_md5", {}).items():
        if not (study.root / p).exists() or md5(study.root / p) != h:
            raise GuardRefusalError(f"exam: input {p} md5 differs from {frz.name}")
    if mode == "real":
        if exam_already_run(study, family):
            raise GuardRefusalError(f"exam: {family} already run (exam_already_run)")
        faked = {
            r["family"]
            for r in read_jsonl(study.fake_runs)
            if r["freeze_sha"] == freeze_sha
        }
        unfaked = [
            f
            for f in FAMILIES
            if man["families"][f]["status"] == "FROZEN" and f not in faked
        ]
        if unfaked:
            raise GuardRefusalError(
                f"exam: real before the fake run of every family "
                f"at {freeze_sha}: {unfaked}"
            )
        for prev in FAMILIES[: FAMILIES.index(family)]:
            if man["families"][prev]["status"] == "FROZEN" and not exam_already_run(
                study, prev
            ):
                raise GuardRefusalError(
                    f"exam: {family} out of order - {prev} not examined (G4)"
                )
        probs = guard.seal_problems(study.root, study.seal_manifest, ["*/y_exam_*.npz"])
        if probs:
            raise GuardRefusalError(f"exam: seal problems {probs[:3]}")
    return man


@dataclass
class ExamPart:
    spec: FamilySpec
    frame: Frame  # exam rows only
    x: F64
    fits: dict[str, MarketFit]
    threshold: float
    y: F64
    strata: Mapping[str, Mapping[RowKey, str]]
    placebo: list[F64]  # 20 placebo feature matrices (seeds 0..19)
    dev_beta: list[float]
    line: tuple[I64, F64, F64, F64] | None = None  # (event, p_R, p_cand, y_line)


def fake_outcomes(spec: FamilySpec, frame: Frame, c_r: F64, seed: int = SEED) -> F64:
    """Exam outcomes drawn from the R arm (the fake run, G4)."""
    rng = np.random.default_rng(seed)
    y = np.full(len(frame), np.nan)
    for m, kind in spec.markets.items():
        sel = (frame.market == m) & np.isfinite(c_r)
        if not sel.any():
            continue
        c, d = c_r[sel], frame.dispersion[sel]
        if kind == "count":
            lam = np.where(
                d > 1e-9, rng.gamma(1 / np.maximum(d, 1e-9), np.maximum(d, 1e-9) * c), c
            )
            y[sel] = rng.poisson(lam)
        elif kind == "binary":
            y[sel] = (rng.random(int(sel.sum())) < c).astype(float)
        elif kind == "points":
            y[sel] = rng.normal(c, d)
        elif kind == "spread":
            y[sel] = rng.normal(frame.aux[sel], c)
        else:
            raise ValueError(f"{spec.family}: no fake draw for kind {kind}")
    return y


def _primary_beta(spec: FamilySpec, fits: Mapping[str, MarketFit]) -> list[float]:
    f = fits[spec.primary_market]
    return [float(b) for b in f.cand[len(f.cand) - len(spec.features) :]]


def _eta(spec: FamilySpec, fits: Mapping[str, MarketFit], x: F64) -> F64:
    f = fits[spec.primary_market]
    if spec.mode != "beta":
        return np.asarray(x[:, 0], dtype=float)
    return np.asarray(
        (x / np.asarray(f.sd)) @ np.asarray(_primary_beta(spec, fits)), dtype=float
    )


def evaluate_exam(
    parts: Sequence[ExamPart],
    labels: Mapping[int, tuple[tuple[int, ...], ...]],
    seed: int = SEED,
    reps: int | None = None,
    natural: Mapping[str, B1D] | None = None,
) -> dict[str, Any]:
    """P1-P7 on frozen coefficients; pooled parts (F5+F7) share P1, P6, P7."""
    reps = REPS if reps is None else reps
    ev = np.concatenate([p.frame.event_id for p in parts])
    ts = np.concatenate([p.frame.ts for p in parts])
    ix = event_index(ev, ts)
    factors = build_factors(ix.events, labels)
    offs = np.cumsum([0] + [len(p.frame) for p in parts])
    vals, mask, out_parts = [], [], {}
    plac_vals, plac_ok = [], []
    for j, p in enumerate(parts):
        sp, fr = p.spec, p.frame
        c_r, c_c = predict_fold(sp, fr, p.x, p.fits, np.ones(len(fr), bool))
        l_r, l_c = arm_losses(sp, fr, p.y, c_r, c_c)
        dm = delta_mask(sp, fr, l_r, l_c)
        vals.append(np.where(dm, l_c - l_r, 0.0))
        mask.append(dm)
        rows = np.arange(offs[j], offs[j + 1])
        rev = ix.row_event[rows]
        res: dict[str, Any] = {"rows": int(dm.sum())}
        # P2 materiality in the frozen bucket
        side = dm & ~np.isin(fr.market, list(sp.totals))
        eta = _eta(sp, p.fits, p.x)
        nat = natural.get(sp.family) if natural else None
        bk = in_bucket(sp, p.threshold, p.x, eta, nat) & side
        share = float(bk.sum() / max(side.sum(), 1))
        kind = sp.markets[sp.primary_market]
        eff = float(np.mean(effect_size(kind, c_r[bk], c_c[bk]))) if bk.any() else 0.0
        need = (
            P2_BINARY
            if kind == "binary"
            else sp.p2_spread_r - 1
            if kind == "spread"
            else sp.c_mat
        )
        res["P2"] = {
            "pass": share >= P2_MIN_SHARE and eff >= need,
            "share": share,
            "c_bucket": eff,
            "c_mat": need,
        }
        # P3 / P4 at the calibrated line level
        line = p.line
        if line is None and kind == "binary":
            sel = dm & (fr.market == sp.primary_market)
            line = (fr.event_id[sel], c_r[sel], c_c[sel], p.y[sel])
        if line is None:
            res["P3"] = {"pass": False, "note": "no line_probs hook"}
            res["P4"] = {"pass": False, "note": "no line_probs hook"}
        else:
            le, pr, pc, yl = line
            pos = {int(e): i for i, e in enumerate(ix.events)}
            lrow = np.array([pos[int(e)] for e in le], dtype=np.int64)
            dl = bernoulli_loss(yl, pc) - bernoulli_loss(yl, pr)
            evn = np.bincount(lrow, minlength=len(ix.events))
            ev_num = np.bincount(lrow, weights=dl, minlength=len(ix.events)).astype(
                float
            )
            st, _ = delta_stat(
                ev_num, (evn > 0).astype(float), factors, len(dl), seed, reps
            )
            r_line = len(dl) / max(int((evn > 0).sum()), 1)
            res["P3"] = {
                "pass": st.point <= 0 and st.upper95 / r_line < P3_UPPER,
                "delta": st.point,
                "upper95_per_row": st.upper95 / r_line,
            }
            res["P4"] = p4(pr, pc, yl)
        # P5 non-inferiority: other markets and strata
        p5: dict[str, Any] = {}
        diff = l_c - l_r
        for m in sp.markets:
            if m == sp.primary_market or m in sp.control_markets:
                continue
            mm = dm & (fr.market == m)
            if mm.any():
                b = row_bound(rev, diff, mm, len(ix.events), factors, seed)
                p5[f"market:{m}"] = {
                    "upper95": b.upper95,
                    "n": b.n,
                    "pass": b.upper95 < P5_MARKET_UPPER,
                }
        keys = fr.keys()
        for dim, lab in p.strata.items():
            lv = np.array([lab.get(k, "") for k in keys], dtype=str)
            for level in sorted(set(lv) - {""}):
                mm = dm & (lv == level)
                if mm.sum() >= P5_MIN_STRATUM_ROWS:
                    b = row_bound(rev, diff, mm, len(ix.events), factors, seed)
                    p5[f"{dim}:{level}"] = {
                        "upper95": b.upper95,
                        "n": b.n,
                        "pass": b.upper95 < P5_STRATUM_UPPER,
                    }
        res["P5"] = {"pass": all(v["pass"] for v in p5.values()), "cells": p5}
        # P6 (refit sign, descriptive coefficient)
        if sp.mode == "beta":
            pm = dm & (fr.market == sp.primary_market)
            refit = fit_market(
                sp, kind, p.y[pm], fr.centre[pm], p.x[pm], fr.cluster[pm], fr.aux[pm]
            )
            nb = len(sp.features)
            rb = [float(b) for b in refit.cand_raw[len(refit.cand_raw) - nb :]]
            sign_ok = all(
                np.sign(r) == np.sign(d)
                for r, d in zip(rb, p.dev_beta, strict=True)
                if d != 0
            )
            res["P6_refit"] = {
                "beta_exam": rb,
                "beta_dev": p.dev_beta,
                "same_sign": sign_ok,
            }
        else:
            res["P6_refit"] = {
                "same_sign": True,
                "note": "no free beta (offset / replace)",
            }
        # P7 placebo arms with the frozen beta
        if p.placebo:
            adm = np.all([np.all(np.isfinite(xp), axis=1) for xp in p.placebo], axis=0)
            adm = adm | np.isin(fr.market, list(sp.totals))
            lp = []
            for xp in p.placebo:
                xq = np.where(np.isfinite(xp), xp, 0.0)
                _, c_p = predict_fold(sp, fr, xq, p.fits, adm)
                _, l_p = arm_losses(sp, fr, p.y, c_r, c_p)
                lp.append(l_p)
            plac = np.mean(lp, axis=0)
            ok = dm & adm & np.isfinite(plac)
            plac_vals.append(
                (np.where(ok, l_c - plac, 0.0), np.where(ok, plac - l_r, 0.0))
            )
            plac_ok.append(ok)
            res["P7_admissible_share"] = float(ok.sum() / max(dm.sum(), 1))
        out_parts[sp.family] = res
    v, mk = np.concatenate(vals), np.concatenate(mask)
    num, den = per_event(ix, v, mk)
    stat, _ = delta_stat(num, den, factors, int(mk.sum()), seed, reps)
    h1, h2 = halves_delta(num, den, ix)
    out: dict[str, Any] = {
        "delta": _jsonable(stat),
        "halves": [h1, h2],
        "parts": out_parts,
        "r_f": float(mk.sum() / max(den.sum(), 1)),
    }
    out["P1"] = {
        "pass_bonferroni": stat.upper95 < 0 and stat.p <= BONFERRONI,
        "p": stat.p,
        "upper95": stat.upper95,
        "level_provisional": BONFERRONI,
    }
    out["P6"] = {
        "pass": h1 < 0
        and h2 < 0
        and all(r["P6_refit"]["same_sign"] for r in out_parts.values()),
        "halves": [h1, h2],
    }
    if plac_vals and len(plac_vals) == len(parts):
        okc = np.concatenate(plac_ok)
        dif = np.concatenate([a for a, _ in plac_vals])
        pdl = np.concatenate([b for _, b in plac_vals])
        dn, dd = per_event(ix, dif, okc)
        pn, _ = per_event(ix, pdl, okc)
        sd, _ = delta_stat(dn, dd, factors, int(okc.sum()), seed, reps)
        sp_, _ = delta_stat(pn, dd, factors, int(okc.sum()), seed, reps)
        shared = all(p.spec.shared_component for p in parts)
        ok7 = sd.upper95 < 0 and (shared or sp_.lo025 <= 0 <= sp_.hi975)
        out["P7"] = {
            "pass": ok7,
            "diff": _jsonable(sd),
            "placebo_delta": _jsonable(sp_),
            "placebo_ci_checked": not shared,
        }
    else:
        out["P7"] = {"pass": False, "note": "no placebo draws"}
    ps = {
        f"P{i}": all(r[f"P{i}"]["pass"] for r in out_parts.values())
        for i in (2, 3, 4, 5)
    }
    every = (
        out["P1"]["pass_bonferroni"]
        and ps["P2"]
        and ps["P3"]
        and ps["P4"]
        and ps["P5"]
        and out["P6"]["pass"]
        and out["P7"]["pass"]
    )
    fam = parts[0].spec.family
    out["gates"] = {
        "P1": out["P1"]["pass_bonferroni"],
        **ps,
        "P6": out["P6"]["pass"],
        "P7": out["P7"]["pass"],
    }
    out["status"] = status_of(fam, bool(every))
    return out


def status_of(family: str, passed: bool) -> str:
    if not passed:
        return "NOT_PASSED"
    if family in K_KICKOFF:
        return "PASS_K_KICKOFF"
    return "PASS_EXAM_SEEN" if family in EXAM_SEEN else "PASS"


def p4(p_r: F64, p_c: F64, y: F64) -> dict[str, Any]:
    """Calibration at >= 0.70 on rows selected by the R arm's p (s.10 P4)."""
    sel = p_r >= 0.70
    if not sel.any():
        return {"pass": False, "rows": 0, "note": "no R row >= 0.70"}
    r = float(y[sel].mean())
    gap_r, gap_c = abs(r - float(p_r[sel].mean())), abs(r - float(p_c[sel].mean()))
    e_r = ece_high(p_r[sel], y[sel])
    e_c = ece_high(np.clip(p_c[sel], 0.70, 1.0), y[sel])
    if len(set(y[sel].tolist())) > 1:
        cr, cc = calibration(p_r[sel], y[sel]), calibration(p_c[sel], y[sel])
    else:
        cr = cc = {"slope": float("nan"), "intercept": float("nan")}
    slope_ok = (
        bool(abs(1 - cc["slope"]) <= abs(1 - cr["slope"]) + P4_SLOPE_SLACK)
        if math.isfinite(cr["slope"]) and math.isfinite(cc["slope"])
        else False
    )
    ok = gap_c <= gap_r + P4_SLACK and e_c <= e_r + P4_SLACK and slope_ok
    return {
        "pass": ok,
        "rows": int(sel.sum()),
        "gap_r": gap_r,
        "gap_c": gap_c,
        "ece_r": e_r,
        "ece_c": e_c,
        "slope_r": cr["slope"],
        "slope_c": cc["slope"],
        "intercept_r": cr["intercept"],
        "intercept_c": cc["intercept"],
    }


# --------------------------------------------------------------------------
# development driver
def grid_values(spec: FamilySpec) -> list[float | None]:
    return list(spec.grid) if spec.grid else [None]


@dataclass
class DevResult:
    c_r: F64
    c_c: F64
    month: I64
    choice: dict[int, float | None]
    g_star: float | None
    final: dict[str, MarketFit]


def run_dev(
    spec: FamilySpec,
    frame: Frame,
    xs: Mapping[float | None, F64],
    y: F64,
    custom_for: CustomFor = None,
) -> DevResult:
    """Walk-forward for every grid value, the grid choice per month from
    earlier months only, and the coefficients frozen from the whole dev."""
    assert_dev_only(frame, "fit")
    gv = grid_values(spec)
    per: dict[float | None, tuple[F64, F64, I64]] = {}
    for g in gv:
        c_r, c_c, month, _ = walk_forward(spec, frame, xs[g], y, custom_for)
        per[g] = (c_r, c_c, month)
    month = per[gv[0]][2]
    if spec.grid:
        deltas: dict[float, F64] = {}
        for g in spec.grid:
            l_r, l_c = arm_losses(spec, frame, y, per[g][0], per[g][1])
            deltas[g] = np.where(delta_mask(spec, frame, l_r, l_c), l_c - l_r, np.nan)
        chosen = choose_grid(month, deltas, spec.grid)
        choice: dict[int, float | None] = dict(chosen.items())
    else:
        choice = {int(m): None for m in sorted(set(month.tolist())) if m >= 0}
        choice[-1] = None
    c_r = per[gv[0]][0]
    c_c = np.full(len(frame), np.nan)
    for m, g in choice.items():
        if m >= 0:
            sel = month == m
            c_c[sel] = per[g][1][sel]
    g_star = choice[-1]
    return DevResult(
        c_r,
        c_c,
        month,
        choice,
        g_star,
        final_fit(spec, frame, xs[g_star], y, custom_for),
    )


def dev_delta(
    spec: FamilySpec,
    frame: Frame,
    c_r: F64,
    c_c: F64,
    y: F64,
    labels: Mapping[int, tuple[tuple[int, ...], ...]],
    seed: int = SEED,
    reps: int | None = None,
) -> dict[str, Any]:
    """Delta_f over the scored development months (S0 / S4), halves, p."""
    reps = REPS if reps is None else reps
    assert_dev_only(frame, "score")
    l_r, l_c = arm_losses(spec, frame, y, c_r, c_c)
    dm = delta_mask(spec, frame, l_r, l_c) & (frame.split == "dev")
    if not dm.any():
        return {
            "point": float("nan"),
            "upper95": float("nan"),
            "half1": float("nan"),
            "half2": float("nan"),
            "n_events": 0,
            "n_rows": 0,
            "r_f": float("nan"),
        }
    sub = frame.take(dm)
    ix = event_index(sub.event_id, sub.ts)
    num, den = per_event(ix, (l_c - l_r)[dm], np.ones(int(dm.sum()), bool))
    st, _ = delta_stat(
        num, den, build_factors(ix.events, labels), int(dm.sum()), seed, reps
    )
    h1, h2 = halves_delta(num, den, ix)
    return {
        "point": st.point,
        "upper95": st.upper95,
        "lower05": st.lower05,
        "p": st.p,
        "half1": h1,
        "half2": h2,
        "n_events": st.n_events,
        "n_rows": st.n_rows,
        "r_f": st.n_rows / max(st.n_events, 1),
    }


def placebo_null(
    spec: FamilySpec,
    frame: Frame,
    x_true: F64,
    placebos: Sequence[F64],
    y: F64,
    labels: Mapping[int, tuple[tuple[int, ...], ...]],
) -> dict[str, Any]:
    """S1: beta refitted on every placebo draw (walk-forward); the true
    feature's Delta ranked against the null on the rows with an admissible
    draw in every draw. p = (1 + #{Delta_placebo <= Delta_true}) / (1 + n)."""
    assert_dev_only(frame, "placebo")
    adm = np.all([np.all(np.isfinite(xp), axis=1) for xp in placebos], axis=0)
    adm |= np.isin(frame.market, list(spec.totals))
    keep = np.flatnonzero(adm)
    fr = frame.take(keep)

    def delta_of(x: F64) -> float:
        c_r, c_c, _, _ = walk_forward(spec, fr, x[keep], y[keep])
        return float(dev_delta(spec, fr, c_r, c_c, y[keep], labels, reps=1)["point"])

    true = delta_of(x_true)
    null = [delta_of(xp) for xp in placebos]
    p = (1 + sum(d <= true for d in null)) / (1 + len(null))
    return {
        "delta_true": true,
        "null": null,
        "p": p,
        "admissible_share": float(adm.mean()) if len(adm) else 0.0,
    }


# --------------------------------------------------------------------------
# CLI
def _dev_rows(frame: Frame) -> B1D:
    return np.asarray(np.isin(frame.split, ("burnin", "dev")), dtype=bool)


def _load_x(study: Study, spec: FamilySpec, level: str, g_index: int | None) -> F64:
    p = study.path(spec.family, "features", level, "npz", g_index)
    with np.load(p, allow_pickle=False) as z:
        return np.asarray(z["x"], dtype=float)


def _xs(study: Study, spec: FamilySpec, level: str) -> dict[float | None, F64]:
    gv = grid_values(spec)
    return {
        g: _load_x(study, spec, level, i if spec.grid else None)
        for i, g in enumerate(gv)
    }


def _custom_for(adapter: SportAdapter, family: str) -> CustomFor:
    fn = getattr(adapter, "custom_loss", None)
    if fn is None:
        return None

    def make(market: str, aux: F64, y: F64) -> Callable[[F64], F64]:
        return lambda eta: np.asarray(fn(family, market, eta, aux, y), dtype=float)

    return make


def cmd_baseline(study: Study, adapter: SportAdapter, family: str) -> dict[str, Any]:
    sealed = study.path(family, "y_exam", ext="npz")
    if sealed.exists() and guard.is_sealed(sealed):
        raise GuardRefusalError(
            f"baseline: {sealed.name} is sealed - never rebuilt (G2)"
        )
    frame = frame_from_rows(family, adapter.baseline_rows(family))
    save_frame(study.path(family, "baseline", ext="npz"), frame)
    counts = write_outcomes(study, family, frame, adapter.outcomes(family))
    srcs = [Path(p) for p in getattr(adapter, "sources", ())]
    if srcs:
        record_sources(study, srcs)
    splits = {s: int((frame.split == s).sum()) for s in SPLITS}
    return {"rows": len(frame), "splits": splits, "outcomes": counts}


def cmd_features(study: Study, adapter: SportAdapter, family: str) -> dict[str, Any]:
    spec = adapter.specs[family]
    frame = load_frame(study.path(family, "baseline", ext="npz"))
    levels = [*spec.levels, *(["lag"] if spec.has_lag else [])]
    out = {}
    for level in levels:
        for i, g in enumerate(grid_values(spec)):
            x = align(frame, adapter.feature_rows(family, level, g), len(spec.features))
            save_array(
                study.path(family, "features", level, "npz", i if spec.grid else None),
                x=x,
            )
            out[f"{level}/{g}"] = int(np.all(np.isfinite(x), axis=1).sum())
    return out


def cmd_fit(
    study: Study, adapter: SportAdapter, family: str, level: str
) -> dict[str, Any]:
    probs = dev_problems(study)
    if probs:
        raise GuardRefusalError(f"fit: {probs[:3]}")
    spec = adapter.specs[family]
    full = load_frame(study.path(family, "baseline", ext="npz"))
    keep = np.flatnonzero(_dev_rows(full))
    frame = full.take(keep)
    y = load_y(study.path(family, "y_dev", ext="npz"), len(full))[keep]
    xs = {g: x[keep] for g, x in _xs(study, spec, level).items()}
    res = run_dev(spec, frame, xs, y, _custom_for(adapter, family))
    xg = xs[res.g_star]
    use = usable_rows(spec, frame, xg) & ~np.isin(frame.market, list(spec.totals))
    eta = _eta(spec, res.final, xg[use])
    thr = bucket_threshold(spec, xg[use], eta)
    save_array(
        study.path(family, "arms", level, "npz"),
        row=keep,
        c_r=res.c_r,
        c_c=res.c_c,
        month=res.month,
    )
    doc = {
        "family": family,
        "level": level,
        "g_star": res.g_star,
        "choice": {str(k): v for k, v in res.choice.items()},
        "fits": fits_to_json(res.final),
        "threshold": thr,
        "dev_beta": _primary_beta(spec, res.final) if spec.mode == "beta" else [],
    }
    write_json(study.path(family, "fit", level), doc)
    return doc


def _arms(study: Study, family: str, level: str, n_full: int) -> tuple[I64, F64, F64]:
    with np.load(study.path(family, "arms", level, "npz"), allow_pickle=False) as z:
        return z["row"], z["c_r"], z["c_c"]


def cmd_score(
    study: Study, adapter: SportAdapter, family: str, level: str
) -> dict[str, Any]:
    spec = adapter.specs[family]
    full = load_frame(study.path(family, "baseline", ext="npz"))
    row, c_r, c_c = _arms(study, family, level, len(full))
    frame = full.take(row)
    assert_dev_only(frame, "score")
    y = load_y(study.path(family, "y_dev", ext="npz"), len(full))[row]
    x = _xs(study, spec, level)[
        json.loads(study.path(family, "fit", level).read_text())["g_star"]
    ]
    x = x[row]
    l_r, l_c = arm_losses(spec, frame, y, c_r, c_c)
    base = frame.centre
    l_b, _ = arm_losses(spec, frame, y, base, base)
    dm = delta_mask(spec, frame, l_r, l_c) & (frame.split == "dev")
    out: dict[str, Any] = {
        "S_R": float(l_r[dm].sum()),
        "S_cand": float(l_c[dm].sum()),
        "S_base": float(l_b[dm].sum()),
        "rows": int(dm.sum()),
        "markets": {},
    }
    for m, kind in spec.markets.items():
        mm = dm & (frame.market == m)
        if not mm.any():
            continue
        cell: dict[str, Any] = {
            "rows": int(mm.sum()),
            "loss_R": float(l_r[mm].mean()),
            "loss_cand": float(l_c[mm].mean()),
            "loss_base": float(l_b[mm].mean()),
            "se_R": float(squared_error(y[mm], c_r[mm]).mean()),
            "se_cand": float(squared_error(y[mm], c_c[mm]).mean()),
        }
        if m not in spec.totals and x.shape[1]:
            cell["ratio_by_decile_R"] = ratio_by_decile(x[mm, 0], y[mm], c_r[mm])
            cell["ratio_by_decile_cand"] = ratio_by_decile(x[mm, 0], y[mm], c_c[mm])
        if kind == "binary":
            cell["calibration_R"] = calibration(c_r[mm], y[mm])
            cell["calibration_cand"] = calibration(c_c[mm], y[mm])
            cell["ece70_R"], cell["ece70_cand"] = (
                ece_high(c_r[mm], y[mm]),
                ece_high(c_c[mm], y[mm]),
            )
        out["markets"][m] = cell
    write_json(study.path(family, "score", level), out)
    return out


def cmd_boot(
    study: Study,
    adapter: SportAdapter,
    family: str,
    level: str,
    run: int,
    change: str,
    change_class: str,
) -> dict[str, Any]:
    spec = adapter.specs[family]
    full = load_frame(study.path(family, "baseline", ext="npz"))
    row, c_r, c_c = _arms(study, family, level, len(full))
    frame = full.take(row)
    y = load_y(study.path(family, "y_dev", ext="npz"), len(full))[row]
    d = dev_delta(spec, frame, c_r, c_c, y, adapter.clusters(family))
    log_look(
        study,
        family,
        run,
        level,
        "boot",
        int(d["n_rows"]),
        d["point"],
        [d.get("lower05", float("nan")), d["upper95"]],
        change,
        change_class,
    )
    write_json(study.path(family, "boot", level), d)
    return d


def cmd_placebo(
    study: Study, adapter: SportAdapter, family: str, draws: int
) -> dict[str, Any]:
    spec = adapter.specs[family]
    full = load_frame(study.path(family, "baseline", ext="npz"))
    keep = np.flatnonzero(_dev_rows(full))
    frame = full.take(keep)
    y = load_y(study.path(family, "y_dev", ext="npz"), len(full))[keep]
    fit = json.loads(study.path(family, "fit", "K").read_text())
    g = fit["g_star"]
    x = _xs(study, spec, "K")[g][keep]
    pl = [
        placebo_matrix(
            frame, adapter.placebo_draw(family, "K", s, g), len(spec.features)
        )
        for s in range(draws)
    ]
    out: dict[str, Any] = {
        "S1": placebo_null(spec, frame, x, pl, y, adapter.clusters(family))
    }
    beta = fit["dev_beta"]
    if spec.has_lag:
        xl = _xs(study, spec, "lag")[g][keep]
        out["beta_lag"] = _primary_beta(spec, final_fit(spec, frame, xl, y))
    if spec.control_markets:
        fits = fits_from_json(fit["fits"])
        cis = []
        for m in spec.control_markets:
            f, k = fits[m], len(spec.features)
            for raw, se in zip(
                f.cand_raw[len(f.cand_raw) - k :],
                f.cand_se[len(f.cand_se) - k :],
                strict=True,
            ):
                cis.append((raw - 1.96 * se, raw + 1.96 * se))
        out["control_ci"] = cis
    out["dev_beta"] = beta
    write_json(study.path(family, "placebo"), out)
    return out


def _counts_entry(study: Study, family: str) -> dict[str, Any]:
    p = study.root / "counts.json"
    doc = json.loads(p.read_text()) if p.exists() else {}
    entry: dict[str, Any] = doc.get(family, {})
    return entry


def cmd_count(study: Study, adapter: SportAdapter, family: str) -> dict[str, Any]:
    """Counts without outcomes (s.3, s.9): rows / matches per split x quarter x
    market x stratum, r_f, and the exposed rows of the frozen bucket when a
    fit exists."""
    spec = adapter.specs[family]
    frame = load_frame(study.path(family, "baseline", ext="npz"))
    x = _xs(study, spec, "K")
    fitp = study.path(family, "fit", "K")
    fit = json.loads(fitp.read_text()) if fitp.exists() else None
    xg = x[fit["g_star"]] if fit else x[grid_values(spec)[0]]
    use = usable_rows(spec, frame, xg) & ~np.isin(
        frame.market, list(spec.control_markets)
    )
    quarter = np.array(
        [
            f"{datetime.fromtimestamp(int(t), UTC).year}Q"
            f"{(datetime.fromtimestamp(int(t), UTC).month - 1) // 3 + 1}"
            for t in frame.ts
        ],
        dtype=str,
    )
    strata = adapter.strata(family)
    keys = frame.keys()
    cells: dict[str, dict[str, int]] = {}

    def add(key: str, mask: B1D) -> None:
        cells[key] = {
            "rows": int(mask.sum()),
            "events": len(set(frame.event_id[mask].tolist())),
        }

    for s in SPLITS:
        sm = use & (frame.split == s)
        if not sm.any():
            continue
        add(s, sm)
        for q in sorted(set(quarter[sm])):
            add(f"{s}|{q}", sm & (quarter == q))
        for m in spec.markets:
            if (sm & (frame.market == m)).any():
                add(f"{s}|market:{m}", sm & (frame.market == m))
        for dim, lab in strata.items():
            lv = np.array([lab.get(k, "") for k in keys], dtype=str)
            for level in sorted(set(lv[sm]) - {""}):
                add(f"{s}|{dim}:{level}", sm & (lv == level))
    r_f = {
        s: cells[s]["rows"] / max(cells[s]["events"], 1) for s in SPLITS if s in cells
    }
    entry: dict[str, Any] = {"cells": cells, "r_f": r_f}
    kind = spec.markets[spec.primary_market]
    pm = use & (frame.market == spec.primary_market)
    entry["v_primary_exam"] = (
        variance_term(
            kind,
            frame.centre[pm & (frame.split == "exam")],
            frame.dispersion[pm & (frame.split == "exam")],
        )
        if (pm & (frame.split == "exam")).any()
        else None
    )
    if fit:
        fits = fits_from_json(fit["fits"])
        side = use & ~np.isin(frame.market, list(spec.totals))
        eta = _eta(spec, fits, np.where(np.isfinite(xg), xg, 0.0))
        nat = None
        if spec.bucket == "natural":
            lab = strata.get("bucket", {})
            nat = np.array([lab.get(k, "") == "1" for k in keys], dtype=bool)
        bk = in_bucket(spec, float(fit["threshold"]), xg, eta, nat) & side
        ex = frame.split == "exam"
        entry["exposed_exam_primary"] = int((bk & ex & pm).sum())
        entry["bucket_share_dev"] = float(
            (bk & side & _dev_rows(frame)).sum()
            / max((side & _dev_rows(frame)).sum(), 1)
        )
        c_r, c_c = predict_fold(
            spec, frame, np.where(np.isfinite(xg), xg, 0.0), fits, bk & ex & pm
        )
        sel = bk & ex & pm
        entry["c_star"] = (
            float(np.mean(effect_size(kind, c_r[sel], c_c[sel]))) if sel.any() else 0.0
        )
    p = study.root / "counts.json"
    doc = json.loads(p.read_text()) if p.exists() else {}
    doc[family] = entry
    write_json(p, doc)
    return entry


def cmd_report(
    study: Study,
    adapter: SportAdapter,
    family: str,
    final: bool,
    pool_into: str | None,
    s6_ok: bool,
) -> dict[str, Any]:
    if pool_into and (family, pool_into) != (POOL_CHILD, POOL_PARENT):
        raise GuardRefusalError("report: the only pooling is F7 -> F5 (D-M10)")
    spec = adapter.specs[family]

    def rd(what: str, level: str | None = None) -> dict[str, Any] | None:
        p = study.path(family, what, level)
        return dict(json.loads(p.read_text())) if p.exists() else None

    k, fit, pl = rd("boot", "K"), rd("fit", "K"), rd("placebo")
    if k is None or fit is None:
        raise GuardRefusalError(f"report: {family} lacks boot / fit of level K")
    u = rd("boot", "U") if "U" in spec.levels else None
    cnt = _counts_entry(study, family)
    kind = spec.markets[spec.primary_market]
    v = cnt.get("v_primary_exam")
    share = cnt.get("bucket_share_dev", 1 - BUCKET_Q)
    gu = g_u(float(share), spec.c_mat, float(v)) if v else G_U_CAP
    c_star = cnt.get("c_star")
    n_req = n_required(float(v), float(c_star)) if v and c_star else None
    beta = fit["dev_beta"] or [0.0] * len(spec.features)
    gates = submission_gates(
        spec,
        k=k,
        u=u,
        r_f=float(k.get("r_f") or 1.0),
        g_u_value=gu,
        s1_p=pl["S1"]["p"] if pl else None,
        beta=beta,
        beta_lag=pl.get("beta_lag") if pl else None,
        control_ci=[tuple(c) for c in pl["control_ci"]]
        if pl and "control_ci" in pl
        else None,
        n_exposed=cnt.get("exposed_exam_primary"),
        n_req=n_req,
        s6_ok=s6_ok,
    )
    if spec.mode != "beta":
        gates["S3"] = {"pass": True, "note": "no free beta (offset / replace)"}
    doc = {
        "family": family,
        "gates": gates,
        "g_u": gu,
        "kind": kind,
        "delta_K": k,
        "delta_U": u,
        "placebo": pl,
        "counts": cnt,
    }
    write_json(study.path(family, "gates"), doc)
    (study.root / SPORT_OF[family] / f"raport_{family}.md").write_text(
        polish_report(doc)
    )
    if final:
        failing = [g for g, r in gates.items() if r["pass"] is False]
        if pool_into and failing != ["S5"]:
            raise GuardRefusalError(
                f"report: pooling only when S5 alone fails ({failing})"
            )
        if failing and not pool_into:
            write_json(
                study.path(family, "not_submitted"),
                {"family": family, "reason": f"gates {failing}", "gates": gates},
            )
        else:
            write_frozen(study, spec, fit, gates, pool_into)
    return doc


def write_frozen(
    study: Study,
    spec: FamilySpec,
    fit: Mapping[str, Any],
    gates: Mapping[str, Any],
    pool_into: str | None = None,
) -> dict[str, Any]:
    """frozen_<family>.json: the coefficients frozen from the whole dev, the
    grid choice, the bucket threshold, and the md5 of the inputs the exam
    reads (s.7 "Ostatnia iteracja")."""
    family = spec.family
    rels = [
        study.path(family, "baseline", ext="npz"),
        *[
            study.path(family, "features", "K", "npz", i if spec.grid else None)
            for i, _ in enumerate(grid_values(spec))
        ],
    ]
    frozen = {
        "family": family,
        "level": "K",
        "g_star": fit["g_star"],
        "fits": fit["fits"],
        "threshold": fit["threshold"],
        "dev_beta": fit["dev_beta"],
        "gates": dict(gates),
        "pooled_into": pool_into,
        "inputs_md5": {p.relative_to(study.root).as_posix(): md5(p) for p in rels},
        "spec_sha": study.spec_sha,
        "code_sha": git_head(study.repo),
        "utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    write_json(study.path(family, "frozen"), frozen)
    return frozen


def polish_report(doc: Mapping[str, Any]) -> str:
    """Short Polish report; every number comes from the JSON beside it."""
    lines = [
        f"# Rodzina {doc['family']} - bramki zgłoszenia (rozwój, wobec ramienia R)",
        "",
        "| bramka | wynik | uwaga |",
        "|---|---|---|",
    ]
    for g, r in doc["gates"].items():
        res = {True: "zdana", False: "NIEZDANA", None: "n/d"}[r["pass"]]
        lines.append(f"| {g} | {res} | {r['note']} |")
    k = doc["delta_K"]
    lines += [
        "",
        f"Delta_f (K, rozwój): {k['point']:.3e}, górna 95% {k['upper95']:.3e}, "
        f"połowy {k['half1']:.3e} / {k['half2']:.3e}, mecze {k['n_events']}.",
        "Liczby z pliku `gates_" + doc["family"] + ".json`.",
        "",
    ]
    return "\n".join(lines)


def cmd_exam(
    study: Study, adapter: SportAdapter, family: str, mode: str, freeze_sha: str
) -> dict[str, Any]:
    man = exam_guards(study, family, mode, freeze_sha)
    fams = [family] + (
        [man["families"][family]["pooled_with"]]
        if man["families"][family].get("pooled_with")
        else []
    )
    frz_md5 = man["families"][family]["md5"]
    code_sha = git_head(study.repo)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    if mode == "real":
        append_exam_log(
            study,
            _log_line(
                family,
                "open",
                "real",
                f"spec={study.spec_sha}",
                f"freeze={freeze_sha}",
                f"code={code_sha}",
                f"frozen_md5={frz_md5}",
                now,
            ),
        )
    try:
        parts: list[ExamPart] = []
        labels: dict[int, tuple[tuple[int, ...], ...]] = {}
        natural: dict[str, B1D] = {}
        with guard.unsealing(study.root, study.seal_manifest, study.access_log) as uns:
            for f in fams:
                spec = adapter.specs[f]
                frozen = json.loads(study.path(f, "frozen").read_text())
                fits = fits_from_json(frozen["fits"])
                full = load_frame(study.path(f, "baseline", ext="npz"))
                ex = np.flatnonzero(full.split == "exam")
                frame = full.take(ex)
                g = frozen["g_star"]
                xg = _xs(study, spec, "K")[g][ex]
                if mode == "real":
                    p = uns.open(study.path(f, "y_exam", ext="npz"))
                    y = load_y(p, len(full))[ex]
                else:
                    c_r, _ = predict_fold(
                        spec, frame, xg, fits, np.ones(len(frame), bool)
                    )
                    y = fake_outcomes(spec, frame, c_r)
                plac = [
                    placebo_matrix(
                        frame, adapter.placebo_draw(f, "K", s, g), len(spec.features)
                    )
                    for s in range(PLACEBO_EXAM)
                ]
                strata = adapter.strata(f)
                hook = getattr(adapter, "line_probs", None)
                line = None
                if hook is not None:
                    c_r, c_c = predict_fold(
                        spec, frame, xg, fits, np.ones(len(frame), bool)
                    )
                    line = hook(f, frame, c_r, c_c, y)
                if spec.bucket == "natural":
                    lab = strata.get("bucket", {})
                    natural[f] = np.array(
                        [lab.get(k_, "") == "1" for k_ in frame.keys()], dtype=bool
                    )
                labels.update(adapter.clusters(f))
                parts.append(
                    ExamPart(
                        spec,
                        frame,
                        xg,
                        fits,
                        float(frozen["threshold"]),
                        y,
                        strata,
                        plac,
                        list(frozen["dev_beta"]),
                        line,
                    )
                )
        res = evaluate_exam(parts, labels, natural=natural)
    except Exception as exc:
        if mode == "real":
            append_exam_log(
                study,
                _log_line(
                    family,
                    "EXAM_ABORTED",
                    type(exc).__name__,
                    datetime.now(UTC).isoformat(timespec="seconds"),
                ),
            )
        raise
    res.update(
        {
            "family": family,
            "mode": mode,
            "freeze_sha": freeze_sha,
            "code_sha": code_sha,
            "pooled": fams[1:],
        }
    )
    out = study.path(family, "exam", mode)
    write_json(out, res)
    if mode == "real":
        d = res["delta"]
        append_exam_log(
            study,
            _log_line(
                family,
                "result",
                res["status"],
                f"delta={d['point']:.4e}",
                f"upper95={d['upper95']:.4e}",
                f"p={d['p']:.4g}",
                datetime.now(UTC).isoformat(timespec="seconds"),
            ),
        )
    else:
        study.fake_runs.parent.mkdir(parents=True, exist_ok=True)
        with study.fake_runs.open("a") as fh:
            fh.write(
                json.dumps(
                    {
                        "family": family,
                        "freeze_sha": freeze_sha,
                        "md5": md5(out),
                        "utc": now,
                    }
                )
                + "\n"
            )
    return res


def cmd_holm(study: Study) -> dict[str, Any]:
    """Final Holm over the 25 families from the real exam results."""
    pv: dict[str, float] = {}
    pooled = False
    for f in FAMILIES:
        p = study.path(f, "exam", "real")
        if p.exists():
            doc = json.loads(p.read_text())
            pv[f] = float(doc["delta"]["p"])
            pooled = pooled or POOL_CHILD in doc.get("pooled", [])
    out = holm_registered(pv, pooled)
    write_json(study.root / "holm.json", {"deadline": HOLM_DEADLINE, "holm": out})
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0] if __doc__ else None
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in (
        "count",
        "baseline",
        "features",
        "fit",
        "score",
        "boot",
        "placebo",
        "report",
        "exam",
    ):
        sp = sub.add_parser(name)
        sp.add_argument("--sport", required=name != "boot")
        sp.add_argument("--family", required=name != "boot")
        sp.add_argument("--level", default="K")
        if name == "boot":
            sp.add_argument("--run", type=int, default=0)
            sp.add_argument("--change", default="")
            sp.add_argument("--change-class", default="")
            sp.add_argument("--holm", action="store_true")
        if name == "placebo":
            sp.add_argument("--draws", type=int, default=PLACEBO_DEV)
        if name == "report":
            sp.add_argument("--final", action="store_true")
            sp.add_argument("--pool-into")
            sp.add_argument("--s6-ok", action="store_true")
        if name == "exam":
            sp.add_argument("--mode", choices=("fake", "real"), required=True)
            sp.add_argument("--freeze-sha", default="")
    sub.add_parser("freeze")
    for sp_ in sub.choices.values():
        sp_.add_argument("--study-root", type=Path, default=STUDY_DIR)
    a = ap.parse_args(argv)
    study = Study(root=a.study_root)
    if a.cmd == "freeze":
        out: Any = build_freeze(study)
    elif a.cmd == "boot" and a.holm:
        out = cmd_holm(study)
    else:
        if a.family not in FAMILIES or SPORT_OF[a.family] != a.sport:
            raise SystemExit(f"{a.family} is not a {a.sport} family")
        ad = load_adapter(a.sport)
        if a.cmd == "count":
            out = cmd_count(study, ad, a.family)
        elif a.cmd == "baseline":
            out = cmd_baseline(study, ad, a.family)
        elif a.cmd == "features":
            out = cmd_features(study, ad, a.family)
        elif a.cmd == "fit":
            out = cmd_fit(study, ad, a.family, a.level)
        elif a.cmd == "score":
            out = cmd_score(study, ad, a.family, a.level)
        elif a.cmd == "boot":
            if a.run < 1:
                raise SystemExit("boot: --run 1..3 (G3)")
            out = cmd_boot(
                study, ad, a.family, a.level, a.run, a.change, a.change_class
            )
        elif a.cmd == "placebo":
            out = cmd_placebo(study, ad, a.family, a.draws)
        elif a.cmd == "report":
            out = cmd_report(study, ad, a.family, a.final, a.pool_into, a.s6_ok)
        else:
            out = cmd_exam(study, ad, a.family, a.mode, a.freeze_sha)
    print(json.dumps(out, indent=1, default=_jsonable)[:4000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
