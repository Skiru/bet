"""Read-only measurement: does the line-evidence offset (PRICE_GAP_OFFSET,
K = PRICE_GAP_SHRINK_K) cut confidence too hard, and would another K, a
per-family pool, no offset or no price-band cap forecast the outcome better?

Pre-registration: data/refit_2026-12-07/PREREG.md. Report:
docs/sofa/history/POMIAR_OFFSET_GAP_K_2026-12-07.md.

    # 1. the exact rows today's fit reads (fit_line_evidence.main, dry run,
    #    every line_evidence.fit input captured; writes only --out)
    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_offset_gap_k.py \\
        capture --before 2026-12-07 --out data/refit_2026-12-07/rows.pkl
    # 2. fit on lines < T, judge on lines >= T (variants V0..V5, V4 curves)
    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_offset_gap_k.py \\
        evaluate --rows data/refit_2026-12-07/rows.pkl --split 2026-11-07 \\
        --val-split 2026-10-24 --out data/refit_2026-12-07/result_T1107.json

Never writes config/, data/line_evidence/ or the database; the evidence the
variants read is fitted in memory with line_evidence.fit.
"""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import math
import pickle
import re
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from bet.sofa import epochs
from bet.sofa import line_evidence as le

_REPO = Path(__file__).resolve().parents[2]
FArr = npt.NDArray[np.float64]
IArr = npt.NDArray[np.int64]
BArr = npt.NDArray[np.bool_]

K_GRID = (0, 25, 50, 100, 200, 400, 800)
GAP_SPORTS = frozenset(
    {"football", "tennis", "hockey"}
)  # epochs.PRICE_GAP_OFFSET_SPORTS
FAMILY_POOL_MIN = 200
CLIP = 1e-4
BOOT = 2000
MIN_ODDS = 1.0 / 0.9202  # run_confidence.MIN_ODDS (confidence.MIN_ODDS_FOR_CEILING)
MIN_X = 0.90  # COUPON_PROFILE confidence x odds
CATCH_ALL_TOP = 0.60  # confidence.CATCH_ALL_BUCKET_TOP
PRICE_BANDS_AUC = (0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
COMPONENTS = ("main", "tennis_point", "football_sim", "schedule_term", "sports")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")

# PREREG: the family of a key (V2's pool), fixed before any metric was read.
FAMILY_TOKENS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("cards", ("cards",)),
    ("corners", ("corners",)),
    ("fouls", ("fouls",)),
    ("offsides", ("offsides",)),
    ("shots", ("shots",)),
    ("saves", ("saves",)),
    ("tackles", ("tackles",)),
    ("throw_ins", ("throw_ins", "throwins")),
    ("goal_kicks", ("goal_kicks",)),
    ("aces", ("aces",)),
    ("double_faults", ("double_faults",)),
    ("serve_points", ("serve_points",)),
    ("tiebreak", ("tiebreak",)),
    ("games", ("games",)),
    ("sets", ("sets", "set_")),
    (
        "goals",
        (
            "goals",
            "btts",
            "clean_sheet",
            "result",
            "score",
            "htft",
            "half",
            "first_goal",
            "dnb",
            "double_chance",
            "win",
        ),
    ),
)


def market_of(key: str) -> tuple[str, str]:
    """(market, DIRECTION) of an evidence key "[class:]market|DIR"."""
    bare = key.rpartition(":")[2] if ":" in key.split("|")[0] else key
    market, _, direction = bare.partition("|")
    return market, direction


def family_of(sport: str, key: str) -> str:
    market, _ = market_of(key)
    if sport not in ("football", "tennis"):
        return f"{sport}:{market}"
    for fam, tokens in FAMILY_TOKENS:
        if any(t in market for t in tokens):
            return f"{sport}:{fam}"
    return f"{sport}:other"


def row_date(game: str) -> str:
    m = DATE_RE.search(game)
    if m is None:
        raise ValueError(f"no date in game {game!r}")
    return m.group(0)


# --- capture ------------------------------------------------------------------


def _load_fit_module() -> Any:
    path = _REPO / "scripts" / "sofa" / "fit_line_evidence.py"
    spec = importlib.util.spec_from_file_location("fit_line_evidence_measured", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load fit_line_evidence.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def capture(before: str, rows_dir: str, out: Path) -> dict[str, int]:
    """Run fit_line_evidence.main() as the morning refresh does (dry run, its
    --out a scratch file) and keep every line_evidence.fit input, in call order."""
    calls: list[list[dict[str, Any]]] = []
    real_fit = le.fit

    def spy(rows: Iterable[le.Row], seed: int = 7) -> dict[str, Any]:
        kept = [dict(r) for r in rows]
        calls.append(kept)
        got: dict[str, Any] = real_fit(kept, seed)
        return got

    mod = _load_fit_module()
    scratch = out.with_suffix(".evidence_scratch.json")
    argv = sys.argv
    sys.argv = [
        "fit_line_evidence.py",
        "--before",
        before,
        "--sport-rows-dir",
        rows_dir,
        "--dry-run",
        "--out",
        str(scratch),
    ]
    le.fit = spy
    try:
        code = mod.main()
    finally:
        le.fit = real_fit
        sys.argv = argv
    if code != 0:
        raise RuntimeError(f"fit_line_evidence exit {code}")
    names = component_names(before, len(calls))
    doc = {
        "before": before,
        "rows_dir": rows_dir,
        "components": dict(zip(names, calls, strict=True)),
    }
    with out.open("wb") as fh:
        pickle.dump(doc, fh, protocol=pickle.HIGHEST_PROTOCOL)
    return {n: len(c) for n, c in zip(names, calls, strict=True)}


def component_names(before: str, n_calls: int) -> list[str]:
    """fit_line_evidence.main's le.fit calls, in its order, for `before`."""
    names = ["main"]
    if epochs.tennis_point_model(before):
        names.append("tennis_point")
    if epochs.football_sim(before):
        names.append("football_sim")
    if epochs.schedule_term(before):
        names.append("schedule_term")
    names.append("sports")
    if len(names) != n_calls:
        raise RuntimeError(f"expected {names}, saw {n_calls} fit calls")
    return names


# --- the evidence fitted on a window ------------------------------------------------


def window(
    components: Mapping[str, list[dict[str, Any]]], lo: str | None, hi: str | None
) -> dict[str, list[dict[str, Any]]]:
    def keep(r: Mapping[str, Any]) -> bool:
        d = row_date(str(r["game"]))
        return (lo is None or d >= lo) and (hi is None or d < hi)

    return {name: [r for r in rows if keep(r)] for name, rows in components.items()}


def fit_evidence(
    components: Mapping[str, list[dict[str, Any]]], before: str
) -> dict[str, Any]:
    """fit_line_evidence.main's assembly on the given rows (same merges)."""
    from bet.sofa import (
        football_sim_curves,
        schedule_term_evidence,
        tennis_point_curves,
    )

    fitted: dict[str, Any] = le.fit(components["main"])
    if "tennis_point" in components:
        tennis_point_curves.merge_evidence(
            fitted,
            le.fit(components["tennis_point"]),
            markets=tennis_point_curves.markets_for(before),
        )
    if "football_sim" in components:
        football_sim_curves.merge_evidence(fitted, le.fit(components["football_sim"]))
    if "schedule_term" in components:
        schedule_term_evidence.merge_evidence(
            fitted, le.fit(components["schedule_term"])
        )
    sport_fit = le.fit(components["sports"])
    fitted["keys"].update(sport_fit["keys"])
    fitted["bands"].update(sport_fit["bands"])
    fitted["sport_printable"].update(sport_fit["sport_printable"])
    fitted["sport_printable_by_gap"].update(sport_fit["sport_printable_by_gap"])
    fitted["design_effect"].update(sport_fit["design_effect"])
    fitted["price_gap_shrink_k"] = le.PRICE_GAP_SHRINK_K
    return fitted


def eval_rows(components: Mapping[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """The lines a day reads: a key a component owns is read from that
    component's rows (its own p), every other key from the main / sport rows."""
    owned: set[tuple[str, str]] = set()
    out: list[dict[str, Any]] = []
    for name in ("tennis_point", "football_sim", "schedule_term"):
        for r in components.get(name, []):
            owned.add((str(r["sport"]), str(r["key"])))
            out.append({**r, "component": name})
    for name in ("main", "sports"):
        out += [
            {**r, "component": name}
            for r in components.get(name, [])
            if (str(r["sport"]), str(r["key"])) not in owned
        ]
    return out


def family_pools(
    components: Mapping[str, list[dict[str, Any]]],
) -> dict[tuple[str, str], tuple[int, float]]:
    """(family, gap bucket) -> (n, mean gap) of the printable priced lines of
    the pooled fits (main + sports), as sport_printable_by_gap pools them."""
    acc: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0.0])
    for name in ("main", "sports"):
        for r in components.get(name, []):
            base, odds = r.get("base"), r.get("odds")
            if (
                base is None
                or float(base) < le.PRINTABLE_FROM
                or not odds
                or float(odds) <= 1.0
            ):
                continue
            cell = acc[
                (
                    family_of(str(r["sport"]), str(r["key"])),
                    le.price_gap_bucket(float(base), float(odds)),
                )
            ]
            cell[0] += 1
            cell[1] += int(r["y"]) - float(base)
    return {k: (int(v[0]), v[1] / v[0]) for k, v in acc.items() if v[0] > 0}


# --- per-row inputs, then every variant vectorised ------------------------------------


@dataclass
class Table:
    sport: list[str]
    key: list[str]
    family: list[str]
    game: IArr
    date: list[str]
    y: FArr
    p: FArr
    base: FArr
    odds: FArr  # nan = no price
    floor: FArr
    gap_on: BArr  # read by the d bucket (gap sport, priced, pool present)
    label: list[str]
    cell_n: FArr
    cell_sum: FArr
    pool_gap: FArr
    fam_n: FArr
    fam_gap: FArr
    key_offset: FArr
    cap_n: FArr  # 0 = no band cell
    cap_k: FArr

    def __len__(self) -> int:
        return len(self.y)


def build_table(
    rows: Sequence[Mapping[str, Any]],
    doc: dict[str, Any],
    fam: Mapping[tuple[str, str], tuple[int, float]],
) -> Table:
    ev = le.LineEvidence(doc, v2=True, bucket_deff=True, price_gap_sports=GAP_SPORTS)
    games: dict[str, int] = {}
    cols: dict[str, list[Any]] = defaultdict(list)
    for r in rows:
        if r.get("base") is None:
            continue
        sport, key = str(r["sport"]), str(r["key"])
        base, p = float(r["base"]), float(r["p"])
        odds = (
            float(r["odds"]) if r.get("odds") and float(r["odds"]) > 1.0 else math.nan
        )
        d = row_date(str(r["game"]))
        market, direction = market_of(key)
        end = datetime.fromisoformat(d).replace(tzinfo=UTC) + timedelta(hours=23)
        floor = epochs.leg_floor(
            {"sport": sport, "market": market, "direction": direction}, d, 0.70, end
        )
        label, gap_on, cn, cs, pg = "", False, 0.0, 0.0, 0.0
        if sport in GAP_SPORTS and not math.isnan(odds):
            label = le.price_gap_bucket(base, odds)
            pool = ((doc.get("sport_printable_by_gap") or {}).get(sport) or {}).get(
                label
            )
            if pool:
                gap_on, pg = True, float(pool["gap"])
                cell = ((doc["keys"].get(sport) or {}).get(key) or {}).get(
                    "printable_by_gap", {}
                ).get(label) or {}
                cn, cs = float(cell.get("n") or 0), float(cell.get("gap_sum") or 0.0)
        family = family_of(sport, key)
        fn, fg = fam.get((family, label), (0, 0.0)) if gap_on else (0, 0.0)
        band = ev.band_cell(sport, key, p, None if math.isnan(odds) else odds)
        cols["sport"].append(sport)
        cols["key"].append(key)
        cols["family"].append(family)
        cols["game"].append(games.setdefault(str(r["game"]), len(games)))
        cols["date"].append(d)
        cols["y"].append(float(r["y"]))
        cols["p"].append(p)
        cols["base"].append(base)
        cols["odds"].append(odds)
        cols["floor"].append(floor)
        cols["gap_on"].append(gap_on)
        cols["label"].append(label)
        cols["cell_n"].append(cn)
        cols["cell_sum"].append(cs)
        cols["pool_gap"].append(pg)
        cols["fam_n"].append(float(fn))
        cols["fam_gap"].append(fg)
        cols["key_offset"].append(ev.offset(sport, key))
        cols["cap_n"].append(0.0 if band is None else float(band[0]))
        cols["cap_k"].append(0.0 if band is None else float(band[1]))
    f = np.float64
    return Table(
        sport=cols["sport"],
        key=cols["key"],
        family=cols["family"],
        game=np.asarray(cols["game"], dtype=np.int64),
        date=cols["date"],
        y=np.asarray(cols["y"], f),
        p=np.asarray(cols["p"], f),
        base=np.asarray(cols["base"], f),
        odds=np.asarray(cols["odds"], f),
        floor=np.asarray(cols["floor"], f),
        gap_on=np.asarray(cols["gap_on"], dtype=np.bool_),
        label=cols["label"],
        cell_n=np.asarray(cols["cell_n"], f),
        cell_sum=np.asarray(cols["cell_sum"], f),
        pool_gap=np.asarray(cols["pool_gap"], f),
        fam_n=np.asarray(cols["fam_n"], f),
        fam_gap=np.asarray(cols["fam_gap"], f),
        key_offset=np.asarray(cols["key_offset"], f),
        cap_n=np.asarray(cols["cap_n"], f),
        cap_k=np.asarray(cols["cap_k"], f),
    )


def wilson_hi_vec(k: FArr, n: FArr, z: float = 1.959964) -> FArr:
    nn = np.where(n > 0, n, 1.0)
    p = k / nn
    d = 1 + z * z / nn
    c = (p + z * z / (2 * nn)) / d
    m = z * np.sqrt(p * (1 - p) / nn + z * z / (4 * nn * nn)) / d
    return np.minimum(1.0, c + m)


def confidence(
    t: Table,
    k: float | FArr = float(le.PRICE_GAP_SHRINK_K),
    pool: str = "sport",
    offset: bool = True,
    cap: bool = True,
) -> FArr:
    """LineEvidence.read on every row, vectorised. `pool` 'family' pools the
    gap cell toward the key's family (>= FAMILY_POOL_MIN lines) else the sport."""
    kk = np.broadcast_to(np.asarray(k, dtype=np.float64), t.base.shape)
    pg = t.pool_gap
    if pool == "family":
        pg = np.where(t.fam_n >= FAMILY_POOL_MIN, t.fam_gap, t.pool_gap)
    denom = t.cell_n + kk
    gap = np.where(
        denom > 0, (t.cell_sum + kk * pg) / np.where(denom > 0, denom, 1.0), pg
    )
    off = np.where(t.gap_on, np.minimum(np.round(gap, 4), 0.0), t.key_offset)
    if not offset:
        off = np.zeros_like(off)
    value = np.maximum(np.round(t.base + off, 4), 0.0)
    if cap:
        has = t.cap_n > 0
        rate = np.round(t.cap_k / np.where(has, t.cap_n, 1.0), 4)
        lowered = has & (wilson_hi_vec(t.cap_k, t.cap_n) < value) & (rate < value)
        value = np.where(lowered, rate, value)
    return value


def printable(t: Table, conf: FArr) -> BArr:
    odds = np.where(np.isnan(t.odds), 0.0, t.odds)
    return (
        (conf >= t.floor)
        & (t.p >= CATCH_ALL_TOP)
        & (odds >= MIN_ODDS)
        & (conf * odds >= MIN_X)
    )


# --- metrics -------------------------------------------------------------------


def logloss(y: FArr, c: FArr) -> FArr:
    q = np.clip(c, CLIP, 1 - CLIP)
    return np.asarray(-(y * np.log(q) + (1 - y) * np.log(1 - q)), dtype=np.float64)


def brier(y: FArr, c: FArr) -> FArr:
    return np.asarray((c - y) ** 2, dtype=np.float64)


class Boot:
    """Match bootstrap weights, shared by every statistic of one row set."""

    def __init__(self, game: IArr, seed: int = 11, reps: int = BOOT) -> None:
        uniq, self.idx = np.unique(game, return_inverse=True)
        g = len(uniq)
        rng = np.random.default_rng(seed)
        self.w = (
            rng.multinomial(g, np.full(g, 1.0 / g), size=reps).astype(np.float64)
            if g
            else np.zeros((reps, 0))
        )
        self.g = g

    def mean(self, values: FArr, mask: BArr | None = None) -> list[float]:
        """[point, lo95, hi95] of the line-weighted mean of `values`."""
        m = np.ones_like(values, dtype=np.bool_) if mask is None else mask
        if not m.any():
            return [math.nan, math.nan, math.nan]
        s = np.bincount(self.idx[m], weights=values[m], minlength=self.g)
        c = np.bincount(self.idx[m], minlength=self.g).astype(np.float64)
        num, den = self.w @ s, self.w @ c
        stats = np.sort(num[den > 0] / den[den > 0])
        lo, hi = stats[int(0.025 * len(stats))], stats[int(0.975 * len(stats)) - 1]
        return [float(s.sum() / c.sum()), float(lo), float(hi)]


def auc(y: FArr, score: FArr) -> float:
    pos, neg = y == 1, y == 0
    if not pos.any() or not neg.any():
        return math.nan
    order = np.argsort(score, kind="mergesort")
    ranks = np.empty(len(score))
    s = score[order]
    i = 0
    while i < len(s):  # average ranks of ties
        j = i
        while j + 1 < len(s) and s[j + 1] == s[i]:
            j += 1
        ranks[order[i : j + 1]] = (i + j) / 2 + 1
        i = j + 1
    npos, nneg = float(pos.sum()), float(neg.sum())
    return float((ranks[pos].sum() - npos * (npos + 1) / 2) / (npos * nneg))


def choose_k(t: Table, scope: BArr) -> tuple[int, dict[int, float]]:
    losses = {
        k: float(logloss(t.y[scope], confidence(t, k=float(k))[scope]).mean())
        for k in K_GRID
    }
    return min(losses, key=lambda k: losses[k]), losses


def r4(x: Sequence[float]) -> list[float]:
    return [round(v, 5) for v in x]


def evaluate_split(
    components: Mapping[str, list[dict[str, Any]]],
    before: str,
    split: str,
    val_split: str | None,
    log: Callable[[str], None],
) -> dict[str, Any]:
    out: dict[str, Any] = {"split": split, "val_split": val_split}
    # V1 / V2K: K chosen inside the training window only
    k_global, k_sport, k_fam = le.PRICE_GAP_SHRINK_K, {}, le.PRICE_GAP_SHRINK_K
    if val_split is not None:
        log(f"validation fit < {val_split}")
        tr = window(components, None, val_split)
        doc_v = fit_evidence(tr, before)
        tv = build_table(
            eval_rows(window(components, val_split, split)), doc_v, family_pools(tr)
        )
        scope = np.isin(np.asarray(tv.sport), list(GAP_SPORTS))
        k_global, losses = choose_k(tv, scope)
        out["validation"] = {
            "rows": int(scope.sum()),
            "k_global": k_global,
            "loss_by_k": losses,
            "by_sport": {},
        }
        for s in sorted(GAP_SPORTS):
            sc = np.asarray(tv.sport) == s
            if sc.any():
                ks, ls = choose_k(tv, sc)
                k_sport[s] = ks
                out["validation"]["by_sport"][s] = {"k": ks, "loss_by_k": ls}
        fam_losses = {
            k: float(
                logloss(
                    tv.y[scope], confidence(tv, k=float(k), pool="family")[scope]
                ).mean()
            )
            for k in K_GRID
        }
        k_fam = min(fam_losses, key=lambda k: fam_losses[k])
        out["validation"]["k_family"] = k_fam
        out["validation"]["family_loss_by_k"] = fam_losses
    log(f"training fit < {split}")
    train = window(components, None, split)
    doc = fit_evidence(train, before)
    t = build_table(
        eval_rows(window(components, split, None)), doc, family_pools(train)
    )
    log(f"test rows {len(t)}")
    sport = np.asarray(t.sport)
    k_vec = np.asarray([float(k_sport.get(s, le.PRICE_GAP_SHRINK_K)) for s in t.sport])
    variants: dict[str, FArr] = {
        "V0": confidence(t),
        "V1g": confidence(t, k=float(k_global)),
        "V1s": confidence(t, k=k_vec),
        "V2": confidence(t, pool="family"),
        "V2K": confidence(t, k=float(k_fam), pool="family"),
        "V3": confidence(t, offset=False),
        "V5": confidence(t, cap=False),
        "curve": t.base,
    }
    out["k"] = {"V1g": k_global, "V1s": k_sport, "V2K": k_fam}
    boot = Boot(t.game)
    dates = sorted(set(t.date))
    out["test"] = {
        "rows": len(t),
        "games": boot.g,
        "days": len(dates),
        "from": dates[0],
        "to": dates[-1],
    }
    a70 = t.base >= 0.70
    ll0, br0 = logloss(t.y, variants["V0"]), brier(t.y, variants["V0"])
    pr0 = printable(t, variants["V0"])
    res: dict[str, Any] = {}
    for name, c in variants.items():
        ll, br = logloss(t.y, c), brier(t.y, c)
        pr = printable(t, c)
        enter, leave = pr & ~pr0, pr0 & ~pr
        gain = np.where(np.isnan(t.odds), 0.0, t.odds) * t.y - 1.0
        v: dict[str, Any] = {
            "a_logloss": r4(boot.mean(ll)),
            "a_brier": r4(boot.mean(br)),
            "a_dlogloss": r4(boot.mean(ll - ll0)),
            "a_dbrier": r4(boot.mean(br - br0)),
            "a70_dlogloss": r4(boot.mean(ll - ll0, a70)),
            "a70_dbrier": r4(boot.mean(br - br0, a70)),
            "a_calib": r4(boot.mean(t.y - c)),
            "a70_calib": r4(boot.mean(t.y - c, a70)),
            "by_sport": {},
            "b": {
                "legs": int(pr.sum()),
                "games": int(len(np.unique(t.game[pr]))),
                "conf": round(float(c[pr].mean()), 4) if pr.any() else None,
                "realised_minus_conf": r4(boot.mean(t.y - c, pr)),
                "logloss": r4(boot.mean(ll, pr)),
                "roi_secondary": r4(boot.mean(gain, pr)),
                "enter": int(enter.sum()),
                "leave": int(leave.sum()),
                "enter_realised_minus_conf": r4(boot.mean(t.y - c, enter)),
                "leave_realised_minus_conf_v0": r4(
                    boot.mean(t.y - variants["V0"], leave)
                ),
                "enter_roi_secondary": r4(boot.mean(gain, enter)),
                "leave_roi_secondary": r4(boot.mean(gain, leave)),
            },
        }
        for s in sorted(set(t.sport)):
            m = sport == s
            pm = pr & m
            v["by_sport"][s] = {
                "rows": int(m.sum()),
                "dlogloss": r4(boot.mean(ll - ll0, m)),
                "dbrier": r4(boot.mean(br - br0, m)),
                "calib": r4(boot.mean(t.y - c, m)),
                "calib70": r4(boot.mean(t.y - c, m & a70)),
                "b_legs": int(pm.sum()),
                "b_realised_minus_conf": r4(boot.mean(t.y - c, pm)),
                "b_enter": int((enter & m).sum()),
                "b_leave": int((leave & m).sum()),
                "b_enter_realised_minus_conf": r4(boot.mean(t.y - c, enter & m)),
                "b_roi_secondary": r4(boot.mean(gain, pm)),
            }
        v["auc_by_price_band"] = auc_bands(t, c)
        res[name] = v
        log(f"{name}: dlogloss {v['a_dlogloss']} printed {v['b']['legs']}")
    out["variants"] = res
    out["verdict"] = {name: verdict(res[name]) for name in res if name not in ("V0",)}
    out["by_gap_bucket"] = calib_groups(t, variants, boot, t.label, a70)
    out["by_family"] = calib_groups(t, variants, boot, t.family, a70, min_rows=300)
    out["keys"] = key_table(t, variants, boot)
    return out


def verdict(v: Mapping[str, Any]) -> dict[str, Any]:
    """PREREG acceptance: (1) a dlogloss CI < 0, (2) no sport CI > 0,
    (3) printed realised - conf >= -1 pp and entering legs >= -3 pp."""
    c1 = v["a_dlogloss"][2] < 0
    worse = [s for s, x in v["by_sport"].items() if x["dlogloss"][1] > 0]
    b = v["b"]
    rc = b["realised_minus_conf"][0]
    ent = b["enter_realised_minus_conf"][0]
    c3 = (not math.isnan(rc) and rc >= -0.01) and (
        b["enter"] == 0 or (not math.isnan(ent) and ent >= -0.03)
    )
    return {
        "c1_dlogloss_ci_below_0": c1,
        "c2_sports_worse": worse,
        "c3_printed_calibration": c3,
        "status": "PASSED" if c1 and not worse and c3 else "NOT_PASSED",
    }


def calib_groups(
    t: Table,
    variants: Mapping[str, FArr],
    boot: Boot,
    labels: Sequence[str],
    a70: BArr,
    min_rows: int = 0,
) -> dict[str, Any]:
    """realised - confidence per group, on curve >= 0.70 lines and printed by V0."""
    lab = np.asarray(labels)
    sport = np.asarray(t.sport)
    out: dict[str, Any] = {}
    pr0 = printable(t, variants["V0"])
    for s in sorted(set(t.sport)):
        for g in sorted(set(lab[sport == s].tolist())):
            m = (sport == s) & (lab == g) & a70
            if m.sum() < max(min_rows, 1):
                continue
            row: dict[str, Any] = {
                "rows70": int(m.sum()),
                "printed_v0": int((m & pr0).sum()),
            }
            for name in ("curve", "V0", "V1g", "V2", "V3"):
                row[name] = r4(boot.mean(t.y - variants[name], m))
            row["V0_printed"] = r4(boot.mean(t.y - variants["V0"], m & pr0))
            out[f"{s}|{g or '-'}"] = row
    return out


def key_table(
    t: Table, variants: Mapping[str, FArr], boot: Boot
) -> list[dict[str, Any]]:
    """Per key with >= 300 test lines: the curve's and V0's realised - conf on
    curve >= 0.70 lines, the offset's own size, and the 'ideal' offset."""
    keys = np.asarray([f"{s}|{k}" for s, k in zip(t.sport, t.key, strict=True)])
    a70 = t.base >= 0.70
    pr0 = printable(t, variants["V0"])
    out: list[dict[str, Any]] = []
    for key in sorted(set(keys.tolist())):
        m = keys == key
        if m.sum() < 300:
            continue
        m70 = m & a70
        row: dict[str, Any] = {
            "key": key,
            "n": int(m.sum()),
            "n70": int(m70.sum()),
            "games": int(len(np.unique(t.game[m]))),
            "curve_all": r4(boot.mean(t.y - t.base, m)),
        }
        if m70.sum() >= 50:
            off = variants["V0"] - t.base
            row["curve70"] = r4(boot.mean(t.y - t.base, m70))
            row["v0_70"] = r4(boot.mean(t.y - variants["V0"], m70))
            row["offset70_mean"] = round(float(off[m70].mean()), 4)
            row["v3_70"] = r4(boot.mean(t.y - variants["V3"], m70))
            row["printed_v0"] = int((m & pr0).sum())
            row["printed_v3"] = int((m & printable(t, variants["V3"])).sum())
        out.append(row)
    return out


def auc_bands(t: Table, c: FArr) -> dict[str, Any]:
    q = np.where(
        np.isnan(t.odds), math.nan, 1.0 / np.where(np.isnan(t.odds), 1.0, t.odds)
    )
    out: dict[str, Any] = {}
    for lo, hi in zip(PRICE_BANDS_AUC[:-1], PRICE_BANDS_AUC[1:], strict=True):
        m = (q >= lo) & (q < hi)
        if m.sum() >= 200:
            out[f"{lo:.1f}-{hi:.1f}"] = {
                "n": int(m.sum()),
                "auc": round(auc(t.y[m], c[m]), 4),
            }
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture")
    c.add_argument("--before", required=True)
    c.add_argument("--rows-dir", default=None)
    c.add_argument("--out", required=True)
    e = sub.add_parser("evaluate")
    e.add_argument("--rows", required=True)
    e.add_argument("--split", required=True)
    e.add_argument("--val-split", default=None)
    e.add_argument("--out", required=True)
    args = ap.parse_args()

    def log(msg: str) -> None:
        print(f"{datetime.now(UTC):%H:%M:%S} {msg}", file=sys.stderr, flush=True)

    if args.cmd == "capture":
        rows_dir = args.rows_dir or f"data/line_evidence/rows_before_{args.before}"
        counts = capture(args.before, rows_dir, Path(args.out))
        print(json.dumps(counts))
        return 0
    with Path(args.rows).open("rb") as fh:
        doc = pickle.load(fh)  # noqa: S301 - our own capture file
    result = evaluate_split(
        doc["components"], doc["before"], args.split, args.val_split, log
    )
    result["rows_file"] = args.rows
    Path(args.out).write_text(
        json.dumps(copy.deepcopy(result), indent=1, default=float) + "\n",
        encoding="utf-8",
    )
    log(f"written {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
