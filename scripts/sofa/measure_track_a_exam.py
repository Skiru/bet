#!/usr/bin/env python3
"""Track A items 2 and 3 (2026-12-09): the pre-registered exam of the team
centre shrink and the offsides opponent-defence term. Read-only evidence for
docs/sofa/evidence/tor_a_prereg_sciagniecie_srodka_2026-12-09.md.

    dev     - on the rows up to 2026-12-08 only (a collect of
              measure_track_a_residuals.py): the recipe fitted on the fit
              window and scored on every hold-out row (effect, match-clustered
              SE -> the pre-registered minimum n per family), the H1a / H1b
              bins before and after the shrink (descriptive), the offsides
              def(opp)^k fit, rows per day in the last 30 days.
    freeze  - fits the parameters on ALL rows before 2026-12-10T00:00Z (the
              collect holds rows to 2026-12-08) and
              writes frozen_params.json (with the minimum n from dev).
    exam    - reads a collect of matches starting >= 2026-12-10T00:00Z and
              scores the frozen parameters against today's centre. Refuses
              when the frozen file's md5 is not FROZEN_MD5 and, per family,
              when n is below the pre-registered minimum; --peek-n-only prints
              the counts and nothing about outcomes.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_track_a_exam.py \\
        dev --marginal data/track_a_2026-12-09/full/marginal.pkl \\
        --out data/track_a_2026-12-09/prereg
    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_track_a_exam.py \\
        freeze --marginal data/track_a_2026-12-09/full/marginal.pkl \\
        --out data/track_a_2026-12-09/prereg
    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_track_a_exam.py \\
        exam --collect data/track_a_exam/<to> [--peek-n-only]

Nothing under src/ or config/ is written; no network. Exit 0 OK, 2 refused
or failed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import pickle
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO / "src"), str(_REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from scripts.sofa.measure_track_a_residuals import (  # noqa: E402
    _frame,
    bins_for,
    boot_bias,
    boot_mean,
    score_rows,
)

Arr = npt.NDArray[np.float64]
Frame = dict[str, npt.NDArray[Any]]

SHRINK_FAMILIES = (
    "corners_for", "corners_1h_for", "corners_2h_for",
    "shots_for", "shots_1h_for",
    "shots_on_target_for", "shots_on_target_1h_for",
)
OFFSIDE_FAMILIES = ("offsides_for", "offsides_1h_for")
EXAM_FROM_UTC = "2026-12-10T00:00:00+00:00"
EXAM_FROM_TS = datetime.fromisoformat(EXAM_FROM_UTC).timestamp()
DEFAULT_FROZEN = _REPO / "data" / "track_a_2026-12-09" / "prereg" / "frozen_params.json"
# md5 of frozen_params.json as written by `freeze` on 2026-12-09 (the doc
# carries the file's content; data/ is not in git)
FROZEN_MD5 = "d94c01b46fb57cc488c5f4da1f801d67"
SEED = 20261209
N_BOOT_EXAM = 2000
Z_POWER = 1.959964 + 0.841621  # two-sided 5%, power 80%
CENTRE_FLOOR = 0.05
K_GRID = np.round(np.arange(-1.0, 3.0001, 0.005), 3)


# ------------------------------------------------------------- the recipe


def fit_shrink(c: Arr, y: Arr) -> tuple[float, float]:
    """OLS y = a + b c, written as c' = m + b (c - m) with m = a / (1 - b),
    the fixed point (the centre the shrink leaves where it is)."""
    b, a = np.polyfit(c, y, 1)
    return float(a / (1.0 - b)), float(b)


def shrink(c: Arr, m: float, b: float) -> Arr:
    return np.maximum(m + b * (c - m), CENTRE_FLOOR)


def fit_def_power(c: Arr, y: Arr, d: Arr) -> tuple[float, float]:
    """Poisson MLE of y ~ g c d^k (k on a 0.005 grid, g closed form):
    k > 0 = today's opponent-defence effect made stronger."""
    ld = np.log(d)
    best = (-math.inf, 1.0, 0.0)
    for k in K_GRID:
        mu0 = c * np.exp(float(k) * ld)
        g = float(y.sum() / mu0.sum())
        ll = float((y * np.log(g * mu0) - g * mu0).sum())
        if ll > best[0]:
            best = (ll, g, float(k))
    return best[1], best[2]


def def_power(c: Arr, d: Arr, g: float, k: float) -> Arr:
    """c' = g c d^k where d is known; the centre as it is otherwise."""
    out = c.copy()
    ok = ~np.isnan(d) & (d > 0)
    out[ok] = np.maximum(g * c[ok] * np.exp(k * np.log(d[ok])), CENTRE_FLOOR)
    return out


def def_for_halves(f: Frame) -> Arr:
    """def(opp) per row; an offsides_1h_for row (the replay keeps no defence
    for it) borrows the same side's offsides_for row of the same match."""
    d = f["def_opp"].copy()
    full = f["market"] == "offsides_for"
    key = {(float(e), float(h)): float(v) for e, h, v in zip(
        f["ev"][full], f["home"][full], f["def_opp"][full], strict=True)}
    half = np.nonzero(f["market"] == "offsides_1h_for")[0]
    for i in half:
        d[i] = key.get((float(f["ev"][i]), float(f["home"][i])), math.nan)
    return d


def candidate(family: str, f: Frame, idx: npt.NDArray[np.int64],
              params: dict[str, Any], d_all: Arr) -> Arr:
    c = f["centre"][idx]
    p = params[family]
    if family in SHRINK_FAMILIES:
        return shrink(c, float(p["m"]), float(p["b"]))
    return def_power(c, d_all[idx], float(p["g"]), float(p["k"]))


def fit_family(family: str, f: Frame, mask: npt.NDArray[np.bool_],
               d_all: Arr) -> dict[str, Any]:
    c, y = f["centre"][mask], f["y"][mask]
    if family in SHRINK_FAMILIES:
        m, b = fit_shrink(c, y)
        return {"form": "shrink", "m": m, "b": b, "rows": int(mask.sum())}
    d = d_all[mask]
    ok = ~np.isnan(d) & (d > 0)
    g, k = fit_def_power(c[ok], y[ok], d[ok])
    return {"form": "def_power", "g": g, "k": k, "rows": int(ok.sum()),
            "rows_without_def": int((~ok).sum())}


# ---------------------------------------------------------------- scoring


def _disp_reader() -> Callable[[str, int], Any]:
    from bet.sofa.count_dispersion import load_table
    table = load_table(None)

    def read(market: str, comp: int) -> Any:
        return table.read("football", market, comp or None)
    return read


def score_family(family: str, f: Frame, idx: npt.NDArray[np.int64],
                 c1: Arr, disp: Callable[[str, int], Any],
                 rng: np.random.Generator, n_boot: int) -> dict[str, Any]:
    """Candidate minus today's centre per row (negative = candidate better):
    count -loglik and line log loss over three x.5 lines around today's
    centre, with SHEET's estimator; match bootstrap."""
    c0 = f["centre"][idx]

    def disp_of(comp: int) -> Any:
        return disp(family, comp)
    ll0, ll1, lo0, lo1 = score_rows(family, f, idx, c1 / c0, disp_of)
    ev = f["ev"][idx]
    d_nll = -(ll1 - ll0)
    d_line = lo1 - lo0
    out: dict[str, Any] = {
        "rows": int(len(idx)), "matches": int(len(np.unique(ev))),
        "d_neg_loglik": boot_mean(d_nll, ev, rng, n_boot),
        "d_line_logloss": boot_mean(d_line, ev, rng, n_boot)}
    for name, x in (("d_neg_loglik", d_nll), ("d_line_logloss", d_line)):
        _, inv = np.unique(ev, return_inverse=True)
        s = np.bincount(inv, weights=x)
        k = len(s)
        # match-clustered SE of the per-row mean
        out[f"se_{name}"] = float(math.sqrt(k / max(k - 1, 1)) * np.sqrt(
            ((s - x.mean() * np.bincount(inv)) ** 2).sum()) / len(x))
    return out


def min_rows(effect: float, se: float, rows: int) -> int | None:
    """Rows for 80% power (two-sided 5%) at the dev effect, SE scaled as
    1/sqrt(rows); None when the dev effect is not in the candidate's favour."""
    if not effect < 0.0 or se <= 0.0:
        return None
    return int(math.ceil(rows * (Z_POWER * se / abs(effect)) ** 2))


# -------------------------------------------------------------------- dev


def _load(path: str) -> Frame:
    with Path(path).open("rb") as fh:
        rows = pickle.load(fh)
    return _frame(rows)


def _split(f: Frame) -> float:
    days = np.unique((f["ts"] // 86400).astype(np.int64))
    return float(days[int(len(days) * 2 / 3)] * 86400)


def _bins_table(f: Frame, mask: npt.NDArray[np.bool_],
                fitmask: npt.NDArray[np.bool_], c_new: Arr,
                rng: np.random.Generator) -> dict[str, Any]:
    """H1a / H1b bias before / after, on the rows of mask (descriptive)."""
    out: dict[str, Any] = {}
    for name, (hyp, bm) in bins_for(f, fitmask).items():
        if hyp not in ("H1a", "H1b"):
            continue
        sel = mask & bm
        if sel.sum() < 30:
            continue
        y, c, ev = f["y"][sel], f["centre"][sel], f["ev"][sel]
        out[name] = {"n": int(sel.sum()),
                     "bias_before": boot_bias(y, c, ev, rng),
                     "bias_after": boot_bias(y, c_new[sel], ev, rng)}
    return out


def cmd_dev(args: argparse.Namespace) -> int:
    f = _load(args.marginal)
    if float(f["ts"].max()) >= EXAM_FROM_TS:
        print("REFUSED: the dev data holds rows from the exam window",
              file=sys.stderr)
        return 2
    split = _split(f)
    d_all = def_for_halves(f)
    disp = _disp_reader()
    rng = np.random.default_rng(SEED)
    res: dict[str, Any] = {"split_day": datetime.fromtimestamp(
        split, UTC).date().isoformat(), "families": {}}
    last = float(f["ts"].max())
    recent_from = (last // 86400 - 29) * 86400
    for fam in (*SHRINK_FAMILIES, *OFFSIDE_FAMILIES):
        m = f["market"] == fam
        fit, hold = m & (f["ts"] < split), m & (f["ts"] >= split)
        p_fit = {fam: fit_family(fam, f, fit, d_all)}
        p_all = {fam: fit_family(fam, f, m, d_all)}
        idx = np.nonzero(hold)[0]
        c1 = candidate(fam, f, idx, p_fit, d_all)
        sc = score_family(fam, f, idx, c1, disp, rng, 1000)
        need = [min_rows(sc[k][0], sc[f"se_{k}"], sc["rows"])
                for k in ("d_neg_loglik", "d_line_logloss")]
        rec = m & (f["ts"] >= recent_from)
        c_all = np.full(len(f["y"]), np.nan)
        all_idx = np.nonzero(m)[0]
        c_all[all_idx] = candidate(fam, f, all_idx, p_all, d_all)
        c_hold = np.full(len(f["y"]), np.nan)
        c_hold[idx] = c1
        cell = {
            "params_fit_window": p_fit[fam], "params_all": p_all[fam],
            "hold_score": sc,
            "min_rows_80": (None if any(v is None for v in need)
                            else max(v for v in need if v is not None)),
            "min_rows_by_measure": need,
            "rows_per_day_last30": float(rec.sum() / 30.0),
            "matches_per_day_last30": float(
                len(np.unique(f["ev"][rec])) / 30.0),
            "bins_hold_fitwindow_params": _bins_table(f, hold, fit, c_hold, rng),
            "bins_all_allrows_params": _bins_table(f, m, fit, c_all, rng)}
        res["families"][fam] = cell
        print(f"{fam}: hold {sc['d_neg_loglik']} {sc['d_line_logloss']} "
              f"min_rows {cell['min_rows_80']}", file=sys.stderr, flush=True)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "dev_results.json").write_text(json.dumps(res, indent=1))
    print(f"wrote {out / 'dev_results.json'}", file=sys.stderr)
    return 0


# ----------------------------------------------------------------- freeze


def _r(x: float) -> float:
    return float(f"{x:.6g}")


def frozen_document(f: Frame, dev: dict[str, Any]) -> dict[str, Any]:
    pre = f["ts"] < EXAM_FROM_TS
    d_all = def_for_halves(f)
    params: dict[str, Any] = {}
    for fam in (*SHRINK_FAMILIES, *OFFSIDE_FAMILIES):
        p = fit_family(fam, f, pre & (f["market"] == fam), d_all)
        p = {k: (_r(v) if isinstance(v, float) else v) for k, v in p.items()}
        p["min_rows"] = dev["families"][fam]["min_rows_80"]
        params[fam] = p
    return {
        "track": "A items 2-3, 2026-12-09",
        "fitted_on": "marginal.pkl rows with start < " + EXAM_FROM_UTC,
        "fitted_rows_from": datetime.fromtimestamp(
            float(f["ts"][pre].min()), UTC).date().isoformat(),
        "fitted_rows_to": datetime.fromtimestamp(
            float(f["ts"][pre].max()), UTC).date().isoformat(),
        "exam_from_utc": EXAM_FROM_UTC,
        "shrink": "c' = max(m + b (c - m), 0.05)",
        "def_power": "c' = max(g c def_opp^k, 0.05); c when def_opp unknown",
        "params": params}


def dump_frozen(doc: dict[str, Any]) -> bytes:
    return (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode("utf-8")


def cmd_freeze(args: argparse.Namespace) -> int:
    f = _load(args.marginal)
    out = Path(args.out)
    dev = json.loads((out / "dev_results.json").read_text())
    blob = dump_frozen(frozen_document(f, dev))
    target = out / "frozen_params.json"
    if target.exists() and not args.overwrite:
        print(f"REFUSED: {target} exists (frozen); --overwrite only before "
              "the exam window opened", file=sys.stderr)
        return 2
    target.write_bytes(blob)
    print(f"wrote {target} md5 {hashlib.md5(blob).hexdigest()}",
          file=sys.stderr)
    return 0


# ------------------------------------------------------------------- exam


class ExamRefusedError(Exception):
    """The exam refuses to read outcomes."""


def check_frozen(path: Path, expected_md5: str) -> dict[str, Any]:
    blob = path.read_bytes()
    got = hashlib.md5(blob).hexdigest()
    if got != expected_md5:
        raise ExamRefusedError(
            f"frozen file md5 {got} != pre-registered {expected_md5}")
    doc: dict[str, Any] = json.loads(blob)
    return doc


def exam_counts(f: Frame) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for fam in (*SHRINK_FAMILIES, *OFFSIDE_FAMILIES):
        m = (f["market"] == fam) & (f["ts"] >= EXAM_FROM_TS)
        out[fam] = {"rows": int(m.sum()),
                    "matches": int(len(np.unique(f["ev"][m])))}
    return out


def n_gate(counts: dict[str, dict[str, int]],
           params: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(families that may be read, families still waiting). A family with no
    pre-registered minimum (None) is never read."""
    ready, waiting = [], []
    for fam, cnt in counts.items():
        need = params.get(fam, {}).get("min_rows")
        if need is not None and cnt["rows"] >= int(need):
            ready.append(fam)
        else:
            waiting.append(fam)
    return ready, waiting


def _norm(name: str) -> str:
    from bet.sofa.names import normalize_name
    return normalize_name(name)


def superbet_lines(runs: Path, days: list[str]
                   ) -> dict[tuple[float, float, str], list[float]]:
    """(event, home 1/0, family) -> the x.5 lines Superbet offered for that
    side (04_offer.json rungs; side by the board's side_a / side_b)."""
    out: dict[tuple[float, float, str], list[float]] = {}
    fams = set(SHRINK_FAMILIES) | set(OFFSIDE_FAMILIES)
    for day in days:
        d = runs / day
        try:
            offer = json.loads((d / "04_offer.json").read_text())
            fixtures = json.loads((d / "02_fixtures.json").read_text())
            board = json.loads((d / "01_board.json").read_text())
        except (OSError, ValueError):
            continue
        sides = {str(b.get("superbet_event_id")): (
            _norm(str(b.get("side_a") or "")), _norm(str(b.get("side_b") or "")))
            for b in board if isinstance(b, dict)}
        sb_of = {int(x["sofascore_event_id"]): [str(s) for s in
                                                x.get("superbet_event_ids") or []]
                 for x in fixtures if isinstance(x, dict)}
        for x in offer:
            eid = int(x.get("sofascore_event_id") or 0)
            names = next((sides[s] for s in sb_of.get(eid, []) if s in sides),
                         None)
            if names is None:
                continue
            for rung in x.get("rungs") or []:
                fam = rung.get("market")
                line = rung.get("line")
                if fam not in fams or line is None or float(line) % 1 != 0.5:
                    continue
                subj = _norm(str(rung.get("subject") or ""))
                home = 1.0 if subj == names[0] else 0.0 if subj == names[1] \
                    else None
                if home is None:
                    continue
                lst = out.setdefault((float(eid), home, str(fam)), [])
                if float(line) not in lst:
                    lst.append(float(line))
    return out


def superbet_score(family: str, f: Frame, idx: npt.NDArray[np.int64],
                   c1: Arr, lines: dict[tuple[float, float, str], list[float]],
                   disp: Callable[[str, int], Any], rng: np.random.Generator,
                   ) -> dict[str, Any]:
    """Secondary, reported only: line log loss at Superbet's own lines."""
    from bet.sofa.engine import (
        sheet_count_p_raw,
        sheet_predictive_sd,
        winning_boundary,
    )
    ev_l: list[float] = []
    dl: list[float] = []
    for j, i in enumerate(idx):
        key = (float(f["ev"][i]), float(f["home"][i]), family)
        if key not in lines:
            continue
        y = float(f["y"][i])
        dsp = disp(family, int(f["comp"][i]))
        tot = 0.0
        for sign, c in ((-1.0, float(f["centre"][i])), (1.0, float(c1[j]))):
            sd = float(sheet_predictive_sd(
                family, "football", float(f["mean"][i]), float(f["var"][i]),
                int(f["n"][i]), c, dsp))
            for ln in lines[key]:
                p = float(sheet_count_p_raw(family, c, sd, winning_boundary(
                    ln, "OVER"), "OVER", dsp))
                p = min(max(p, 1e-6), 1 - 1e-6)
                tot += sign * -math.log(p if y > ln else 1 - p)
        ev_l.append(key[0])
        dl.append(tot / len(lines[key]))
    if not dl:
        return {"rows_with_superbet_lines": 0}
    return {"rows_with_superbet_lines": len(dl),
            "d_line_logloss_superbet": boot_mean(
                np.asarray(dl), np.asarray(ev_l), rng, N_BOOT_EXAM)}


def run_exam(f: Frame, frozen: dict[str, Any], peek_n_only: bool,
             runs: Path | None) -> tuple[int, dict[str, Any]]:
    params: dict[str, Any] = frozen["params"]
    counts = exam_counts(f)
    ready, waiting = n_gate(counts, params)
    report: dict[str, Any] = {
        "counts": counts,
        "min_rows": {k: params[k].get("min_rows") for k in counts},
        "ready": ready, "waiting": waiting}
    if peek_n_only:
        return 0, report
    if not ready:
        raise ExamRefusedError("no family has reached its pre-registered minimum n")
    d_all = def_for_halves(f)
    disp = _disp_reader()
    rng = np.random.default_rng(SEED)
    lines: dict[tuple[float, float, str], list[float]] = {}
    if runs is not None:
        ts = f["ts"][f["ts"] >= EXAM_FROM_TS]
        days = sorted({datetime.fromtimestamp(float(t), UTC).date().isoformat()
                       for t in ts})
        lines = superbet_lines(runs, days)
    report["results"] = {}
    for fam in ready:
        idx = np.nonzero((f["market"] == fam) & (f["ts"] >= EXAM_FROM_TS))[0]
        c1 = candidate(fam, f, idx, params, d_all)
        sc = score_family(fam, f, idx, c1, disp, rng, N_BOOT_EXAM)
        passed = sc["d_neg_loglik"][2] < 0.0 and sc["d_line_logloss"][2] < 0.0
        sc["verdict"] = "PASSED" if passed else "NOT_PASSED"
        fm = (f["market"] == fam) & (f["ts"] >= EXAM_FROM_TS)
        c_new = np.full(len(f["y"]), np.nan)
        c_new[idx] = c1
        # descriptive only, never part of the verdict
        sc["h1ab_bins_after"] = _bins_table(f, fm, fm, c_new, rng)
        sc.update(superbet_score(fam, f, idx, c1, lines, disp, rng))
        report["results"][fam] = sc
    return 0, report


def cmd_exam(args: argparse.Namespace) -> int:
    try:
        frozen = check_frozen(Path(args.frozen), FROZEN_MD5)
        f = _load(str(Path(args.collect) / "marginal.pkl"))
        early = int((f["ts"] < EXAM_FROM_TS).sum())
        f = {k: v[f["ts"] >= EXAM_FROM_TS] for k, v in f.items()}
        code, report = run_exam(f, frozen, args.peek_n_only,
                                None if args.peek_n_only else Path(args.runs))
    except ExamRefusedError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    report["rows_dropped_before_exam_window"] = early
    text = json.dumps(report, indent=1)
    if args.peek_n_only:
        print(text)
        return code
    target = Path(args.collect) / "exam_result.json"
    target.write_text(text)
    print(text)
    print(f"wrote {target}", file=sys.stderr)
    return code


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dev")
    d.add_argument("--marginal", required=True)
    d.add_argument("--out", required=True)
    fz = sub.add_parser("freeze")
    fz.add_argument("--marginal", required=True)
    fz.add_argument("--out", required=True)
    fz.add_argument("--overwrite", action="store_true")
    e = sub.add_parser("exam")
    e.add_argument("--collect", required=True,
                   help="a measure_track_a_residuals.py collect dir, "
                        "--from 2026-12-10")
    e.add_argument("--frozen", default=str(DEFAULT_FROZEN))
    e.add_argument("--runs", default=str(_REPO / "runs" / "sofa"))
    e.add_argument("--peek-n-only", action="store_true",
                   help="print only row / match counts per family")
    args = ap.parse_args(argv)
    if args.cmd == "dev":
        return cmd_dev(args)
    if args.cmd == "freeze":
        return cmd_freeze(args)
    return cmd_exam(args)


if __name__ == "__main__":
    sys.exit(main())
