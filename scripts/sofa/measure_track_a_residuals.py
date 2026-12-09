#!/usr/bin/env python3
"""Track A (2026-12-09): does the football SHEET centre leave systematic,
predictable error? Read-only evidence for
docs/sofa/evidence/tor_a_reszty_srodka_2026-12-09.md.

    collect  - runs the refit's replay (calibrate_from_cache.main, the live
               football flags of the 12-04 key-limited refit, --no-write) with
               three read-only taps: every football marginal row's SHEET centre
               (live_centre's output) with the side's features as of the match
               (supremacy, today's opponent's defence on the metric, both sides'
               goals strength, venue, competition), the sample's n / mean /
               variance and the row's spread; and every joint's raw last-10
               samples with both sides' live marginal centres (the joint bases
               are widened to shots / fouls / offsides, the bases whose joint
               reads the raw samples in SHEET). The DB is opened mode=ro; the
               parsed football history pickle is read from (and, on a
               fingerprint miss, written to) the scratch dir, never data/cache.
    analyse  - H1 residual bins (match bootstrap, fit / hold-out by date),
               a per-bin multiplier for any passing bin scored on the
               hold-out, H2 joint log loss raw vs marginal centres.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_track_a_residuals.py \\
        collect --db data/sofa.db --out data/track_a_2026-12-09 \\
        --from 2025-12-01 --to 2026-12-09
    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_track_a_residuals.py \\
        analyse --out data/track_a_2026-12-09

Nothing under src/ or config/ is written; no network. Exit 0 OK, 2 failure.
"""

from __future__ import annotations

import argparse
import json
import math
import pickle
import statistics
import sys
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO / "src"), str(_REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

Arr = npt.NDArray[np.float64]

FAMILIES = (
    "corners_for", "corners_1h_for", "corners_2h_for",
    "shots_for", "shots_1h_for",
    "shots_on_target_for", "shots_on_target_1h_for",
    "fouls_for", "fouls_1h_for",
    "cards_points_for",
    "offsides_for", "offsides_1h_for",
)
JOINT_EXTRA = ("shots", "fouls", "offsides")
UEFA = frozenset({7, 679, 17015})
# the 12-04 key-limited refit's football replay flags (config/sofa_confidence_
# calibration.next.2026-12-08.json), --markets / --derived replaced
LIVE_FLAGS = (
    "--halves", "include", "--count-dispersion", "--per-market-k",
    "--cards-correlation", "--football-rating", "--rated-scope",
    "--venue-prior", "--game-state", "--rating-weight", "--season-phase",
    "--opponent-correction", "--cup-strength", "--sample-cup-strength",
    "--goals-stretch", "--count-stretch", "--closeness-stretch",
    "--cards-closeness-off", "--awarded-excluded", "--referee",
    "--sample-conflict-cut", "--form-table-per-family",
    "--football-sample-window", "--players", "skip", "--sports", "football",
)
SUP_EDGES = (-1.0, -0.5, -0.15, 0.15, 0.5, 1.0)
N_BOOT = 500
POST_FIT_FROM = "2026-10-21"


# ---------------------------------------------------------------- collect


def cmd_collect(args: argparse.Namespace) -> int:
    from bet.sofa import football_rating as fr
    from scripts.sofa import calibrate_from_cache as cfc

    out_dir = Path(args.out)
    cache_dir = out_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    db = Path(args.db).resolve()

    marg: list[tuple[Any, ...]] = []
    joints: list[tuple[Any, ...]] = []
    cur: dict[str, Any] = {}

    orig_load_cache = cfc.load_cache
    orig_load_hist = getattr(cfc, "load_football_history")
    orig_settle = cfc._settle_centred
    orig_live = cfc.live_centre
    orig_joint = cfc.football_joint_rows

    def load_cache_ro(*a: Any, **kw: Any) -> Any:
        kw["read_only"] = True
        return orig_load_cache(*a, **kw)

    def load_hist_scratch(db_path: Any, _cache: Any = None) -> Any:
        return orig_load_hist(db_path, cache_dir)

    def strength(book: Any, team: int) -> float | None:
        t = book.teams.get((team, "goals_for"))
        if t is None or t.n < fr.MIN_TEAM_MATCHES:
            return None
        return math.log(max(t.attack, 1e-6)) - math.log(max(t.defence, 1e-6))

    def live_tap(match: Any, market: str, side: str | None,
                 sample_centre: float, forecast: Any, *a: Any,
                 **kw: Any) -> float:
        centre: float = orig_live(match, market, side, sample_centre,
                                  forecast, *a, **kw)
        if (cur.get("active") and cur.get("market") == market
                and side in ("side_a", "side_b") and forecast is not None):
            book = forecast.book
            team = match.home_id if side == "side_a" else match.away_id
            opp = match.away_id if side == "side_a" else match.home_id
            metric = fr.base_metric(market)
            ot = book.teams.get((opp, metric)) if metric else None
            rated = forecast.centre(market, side)
            cur["feat"] = (
                centre, sample_centre, forecast.supremacy(side),
                None if ot is None or ot.n < fr.MIN_TEAM_MATCHES
                else float(ot.defence),
                strength(book, team), strength(book, opp),
                None if rated is None else float(rated[0]),
            )
        return centre

    def settle_tap(match: Any, market: str, subject: str, actual: float,
                   sample: list[float], *a: Any, **kw: Any) -> Any:
        if match.sport != "football" or market not in FAMILIES:
            return orig_settle(match, market, subject, actual, sample, *a, **kw)
        cur.clear()
        cur.update(active=True, market=market)
        try:
            rows = orig_settle(match, market, subject, actual, sample, *a, **kw)
        finally:
            cur["active"] = False
        feat = cur.get("feat")
        n = len(sample)
        if feat is not None and n >= cfc.MIN_SAMPLE and not all(
                v == 0.0 for v in sample):
            side = "side_a" if str(match.home_id) == subject else "side_b"
            marg.append((
                match.event_id, match.timestamp, match.competition_id or 0,
                market, side == "side_a", float(actual), n,
                statistics.mean(sample),
                statistics.variance(sample) if n > 1 else 0.0, *feat))
        return rows

    def joint_tap(match: Any, base: str, home_sample: list[float],
                  away_sample: list[float],
                  centres: tuple[float | None, float | None],
                  rho: float) -> Iterator[Any]:
        home, away = match.values[base]
        joints.append((match.event_id, match.timestamp,
                       match.competition_id or 0, base, float(home),
                       float(away), tuple(home_sample), tuple(away_sample),
                       centres[0], centres[1], rho))
        if base in JOINT_EXTRA:
            return iter(())
        return orig_joint(match, base, home_sample, away_sample, centres, rho)

    cfc.load_cache = load_cache_ro
    setattr(cfc, "load_football_history", load_hist_scratch)
    cfc._settle_centred = settle_tap
    cfc.live_centre = live_tap
    cfc.football_joint_rows = joint_tap
    cfc.JOINT_BASES = frozenset({*cfc.JOINT_BASES, *JOINT_EXTRA})
    argv = ["calibrate_from_cache.py", "--db-path", str(db), "--no-write",
            *LIVE_FLAGS, "--markets", ",".join(FAMILIES),
            "--derived", ",".join(("corners", "shots_on_target", *JOINT_EXTRA)),
            "--from", args.date_from, "--to", args.date_to]
    if args.history_from:
        argv += ["--history-from", args.history_from]
    sys.argv = argv
    t0 = datetime.now(UTC)
    code = cfc.main()
    dt = (datetime.now(UTC) - t0).total_seconds()
    with (out_dir / "marginal.pkl").open("wb") as fh:
        pickle.dump(marg, fh, protocol=pickle.HIGHEST_PROTOCOL)
    with (out_dir / "joints.pkl").open("wb") as fh:
        pickle.dump(joints, fh, protocol=pickle.HIGHEST_PROTOCOL)
    meta = {"argv": argv, "replay_exit": code, "seconds": round(dt, 1),
            "marginal_rows": len(marg), "joint_rows": len(joints),
            "written_at_utc": datetime.now(UTC).isoformat(timespec="seconds")}
    (out_dir / "collect_meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta), file=sys.stderr)
    return 0 if code == 0 else 2


# ---------------------------------------------------------------- analyse

MCOLS = ("ev", "ts", "comp", "market", "home", "y", "n", "mean", "var",
         "centre", "sample_centre", "sup", "def_opp", "str_own", "str_opp",
         "rated")


def _frame(rows: Sequence[tuple[Any, ...]]) -> dict[str, npt.NDArray[Any]]:
    cols: list[Sequence[Any]] = (list(zip(*rows, strict=True)) if rows
                                 else [() for _ in MCOLS])
    out: dict[str, npt.NDArray[Any]] = {}
    for name, col in zip(MCOLS, cols, strict=True):
        if name == "market":
            out[name] = np.asarray(col, dtype=object)
        else:
            out[name] = np.asarray(
                [np.nan if v is None else v for v in col], dtype=np.float64)
    return out


def boot_ratio(num: Arr, den: Arr, ev: Arr, rng: np.random.Generator,
               n_boot: int = N_BOOT) -> tuple[float, float, float]:
    """sum(num) / sum(den) and its 95% interval, resampling matches
    (clusters) with Poisson(1) weights, in chunks."""
    if len(num) == 0 or float(den.sum()) == 0.0:
        return (math.nan, math.nan, math.nan)
    _, inv = np.unique(ev, return_inverse=True)
    s_num = np.bincount(inv, weights=num)
    s_den = np.bincount(inv, weights=den)
    k = len(s_num)
    stats: list[Arr] = []
    chunk = max(1, min(n_boot, int(2e7 // max(k, 1))))
    done = 0
    while done < n_boot:
        b = min(chunk, n_boot - done)
        w = rng.poisson(1.0, (b, k)).astype(np.float64)
        stats.append((w @ s_num) / (w @ s_den))
        done += b
    st = np.concatenate(stats)
    return (float(num.sum() / den.sum()), float(np.quantile(st, 0.025)),
            float(np.quantile(st, 0.975)))


def boot_mean(x: Arr, ev: Arr, rng: np.random.Generator,
              n_boot: int = N_BOOT) -> tuple[float, float, float]:
    """Mean of x and its 95% interval, resampling matches (clusters)."""
    return boot_ratio(x, np.ones(len(x)), ev, rng, n_boot)


def boot_bias(y: Arr, c: Arr, ev: Arr, rng: np.random.Generator,
              ) -> tuple[float, float, float]:
    """Relative bias sum(y - c) / sum(c): 0 when the centre is right on
    average (unlike a mean log ratio, which is negative under any count
    distribution by Jensen)."""
    return boot_ratio(y - c, c, ev, rng)


def bins_for(f: dict[str, npt.NDArray[Any]], fit: npt.NDArray[np.bool_],
             ) -> dict[str, tuple[str, npt.NDArray[np.bool_]]]:
    """bin id -> (hypothesis, mask). Cutpoints from the fit window only."""
    out: dict[str, tuple[str, npt.NDArray[np.bool_]]] = {}
    s = f["sup"]
    edges = (-math.inf, *SUP_EDGES, math.inf)
    for lo, hi in zip(edges[:-1], edges[1:], strict=True):
        out[f"a sup ({lo:g},{hi:g}]"] = ("H1a", (s > lo) & (s <= hi))
    d = f["def_opp"]
    ok = ~np.isnan(d)
    q = np.nanquantile(d[fit & ok], [0.2, 0.4, 0.6, 0.8]) if (fit & ok).any() \
        else np.array([0.8, 0.95, 1.05, 1.2])
    qe = (-math.inf, *q.tolist(), math.inf)
    for i in range(5):
        out[f"b def_opp Q{i + 1} ({qe[i]:.3f},{qe[i + 1]:.3f}]"] = (
            "H1b", ok & (d > qe[i]) & (d <= qe[i + 1]))
    so, sp = f["str_own"], f["str_opp"]
    both = ~np.isnan(so) & ~np.isnan(sp)
    allst = np.concatenate([so[fit & both], sp[fit & both]])
    cut = float(np.quantile(allst, 0.9)) if len(allst) else math.inf
    tvt = both & (so >= cut) & (sp >= cut)
    uefa = np.isin(f["comp"], list(UEFA))
    out[f"c top-vs-top (str>={cut:.3f})"] = ("H1c", tvt)
    out["c top-vs-top outside UEFA"] = ("H1c", tvt & ~uefa)
    out["c UEFA all"] = ("H1c", uefa)
    out["c UEFA top-vs-top"] = ("H1c", uefa & tvt)
    out["c UEFA top own vs weaker"] = ("H1c", uefa & both & (so >= cut)
                                       & (sp < cut))
    out["d home"] = ("H1d", f["home"] == 1.0)
    out["d away"] = ("H1d", f["home"] == 0.0)
    return out


def _sd(market: str, mean: float, var: float, n: int, centre: float,
        disp: Any) -> float:
    from bet.sofa.engine import sheet_predictive_sd
    return float(sheet_predictive_sd(market, "football", mean, var, n, centre,
                                     disp))


def _p_over(market: str, centre: float, sd: float, line: float,
            disp: Any) -> float:
    from bet.sofa.engine import sheet_count_p_raw, winning_boundary
    return float(sheet_count_p_raw(market, centre, sd,
                                   winning_boundary(line, "OVER"), "OVER",
                                   disp))


def score_rows(market: str, f: dict[str, npt.NDArray[Any]],
               idx: npt.NDArray[np.int64], mult: Arr,
               disp_of: Callable[[int], Any]) -> tuple[Arr, Arr, Arr, Arr]:
    """Per row: count log-lik (base, candidate) and line log loss summed over
    three x.5 lines around the base centre (base, candidate)."""
    ll0 = np.empty(len(idx))
    ll1 = np.empty(len(idx))
    lo0 = np.empty(len(idx))
    lo1 = np.empty(len(idx))
    for j, i in enumerate(idx):
        c0 = float(f["centre"][i])
        c1 = c0 * float(mult[j])
        y = float(f["y"][i])
        n, mean, var = int(f["n"][i]), float(f["mean"][i]), float(f["var"][i])
        disp = disp_of(int(f["comp"][i]))
        base_line = math.floor(c0) + 0.5
        lines = (base_line - 1.0, base_line, base_line + 1.0)
        for c, ll_arr, lo_arr in ((c0, ll0, lo0), (c1, ll1, lo1)):
            sd = _sd(market, mean, var, n, c, disp)
            p_hi = _p_over(market, c, sd, y - 0.5, disp) if y > 0 else 1.0
            p_lo = _p_over(market, c, sd, y + 0.5, disp)
            ll_arr[j] = math.log(max(p_hi - p_lo, 1e-9))
            tot = 0.0
            for ln in lines:
                if ln < 0:
                    continue
                p = min(max(_p_over(market, c, sd, ln, disp), 1e-6), 1 - 1e-6)
                tot += -math.log(p if y > ln else 1 - p)
            lo_arr[j] = tot
    return ll0, ll1, lo0, lo1


def analyse_h1(f: dict[str, npt.NDArray[Any]], rng: np.random.Generator,
               split_ts: float, post_ts: float, disp_reader: Any,
               ) -> dict[str, Any]:
    res: dict[str, Any] = {}
    y_all, c_all, e_all = f["y"], f["centre"], f["ev"]
    r_all = np.log((y_all + 0.5) / (c_all + 0.5))
    for market in FAMILIES:
        m = f["market"] == market
        if not m.any():
            continue
        fit = m & (f["ts"] < split_ts)
        hold = m & (f["ts"] >= split_ts)
        post = m & (f["ts"] >= post_ts)
        cell: dict[str, Any] = {
            "n_fit": int(fit.sum()), "n_hold": int(hold.sum()),
            "matches_fit": int(len(np.unique(f["ev"][fit]))),
            "matches_hold": int(len(np.unique(f["ev"][hold]))),
            "overall_fit": boot_bias(y_all[fit], c_all[fit], e_all[fit], rng),
            "overall_hold": boot_bias(y_all[hold], c_all[hold], e_all[hold],
                                      rng),
            "overall_post": boot_bias(y_all[post], c_all[post], e_all[post],
                                      rng),
            "logratio_fit": float(r_all[fit].mean()),
            "ratio_fit": float(f["y"][fit].sum() / f["centre"][fit].sum()),
            "ratio_hold": float(f["y"][hold].sum() / f["centre"][hold].sum()),
            "bins": {}}
        for name, (hyp, mask) in bins_for(
                {k: v for k, v in f.items()}, fit).items():
            bf, bh, bp = fit & mask, hold & mask, post & mask
            if bf.sum() < 30:
                cell["bins"][name] = {"hyp": hyp, "n_fit": int(bf.sum()),
                                      "n_hold": int(bh.sum()), "skipped": True}
                continue
            mf = boot_bias(y_all[bf], c_all[bf], e_all[bf], rng)
            mh = boot_bias(y_all[bh], c_all[bh], e_all[bh], rng)
            mp = boot_bias(y_all[bp], c_all[bp], e_all[bp], rng)
            passed = (not (mf[1] <= 0.0 <= mf[2])) and bh.sum() > 0 and (
                np.sign(mh[0]) == np.sign(mf[0]))
            entry: dict[str, Any] = {
                "hyp": hyp, "n_fit": int(bf.sum()), "n_hold": int(bh.sum()),
                "n_post": int(bp.sum()),
                "matches_fit": int(len(np.unique(f["ev"][bf]))),
                "matches_hold": int(len(np.unique(f["ev"][bh]))),
                "bias_fit": mf, "bias_hold": mh, "bias_post": mp,
                "ratio_fit": float(f["y"][bf].sum() / f["centre"][bf].sum()),
                "ratio_hold": (float(f["y"][bh].sum() / f["centre"][bh].sum())
                               if bh.any() else math.nan),
                "mean_centre_fit": float(f["centre"][bf].mean()),
                "mean_y_fit": float(f["y"][bf].mean()),
                "pass": bool(passed)}
            if passed and bh.any():
                mult_v = 1.0 + mf[0]
                idx = np.nonzero(bh)[0]
                if len(idx) > 8000:
                    idx = np.sort(rng.choice(idx, 8000, replace=False))
                def disp_of(comp: int, mk: str = market) -> Any:
                    return disp_reader(mk, comp)

                ll0, ll1, lo0, lo1 = score_rows(
                    market, f, idx, np.full(len(idx), mult_v), disp_of)
                ev = f["ev"][idx]
                entry["term"] = {
                    "multiplier": mult_v, "rows_scored": int(len(idx)),
                    # negative = the candidate is better
                    "d_neg_loglik": boot_mean(-(ll1 - ll0), ev, rng),
                    "d_line_logloss": boot_mean(lo1 - lo0, ev, rng)}
            cell["bins"][name] = entry
        res[market] = cell
    return res


def joint_p_both(stats_a: Any, stats_b: Any, rho: float,
                 thresholds: Sequence[int]) -> list[float]:
    from bet.sofa.joint import build_joint
    j = build_joint(stats_a.mean, stats_a.variance, stats_b.mean,
                    stats_b.variance, rho)
    return [float(j.p_both_at_least(t, t)) for t in thresholds]


def analyse_h2(joints: Sequence[tuple[Any, ...]], rng: np.random.Generator,
               split_ts: float, post_ts: float, disp_reader: Any,
               bases: Sequence[str] = JOINT_EXTRA, per_base: int = 0,
               ) -> dict[str, Any]:
    from bet.sofa.derived import SideStats, marginal_centred_stats
    out: dict[str, Any] = {}
    for base in bases:
        rows = [j for j in joints if j[3] == base
                and j[8] is not None and j[9] is not None]
        n_all = len(rows)
        if per_base and n_all > per_base:
            # build_joint costs ~50 ms: a seeded uniform sample of matches
            pick = np.sort(rng.choice(n_all, per_base, replace=False))
            rows = [rows[int(i)] for i in pick]
        print(f"h2 {base}: {len(rows)} of {n_all} joints", file=sys.stderr,
              flush=True)
        ev, ts, ll_raw, ll_mc, br_raw, br_mc = [], [], [], [], [], []
        metric = f"{base}_for"
        for (eid, t, comp, _b, yh, ya, hs, as_, ch, ca, rho) in rows:
            raw = []
            for s in (hs, as_):
                n = len(s)
                var = statistics.variance(s) if n > 1 else 0.0
                raw.append(SideStats(n=n, mean=max(1e-6, statistics.mean(s)),
                                     variance=var, sd=math.sqrt(var)))
            disp = disp_reader(metric, comp)
            mc = [marginal_centred_stats(raw[0], metric, ch, disp),
                  marginal_centred_stats(raw[1], metric, ca, disp)]
            low = min(ch, ca)
            base_line = math.floor(low) + 0.5
            lines = [ln for ln in (base_line - 1.5, base_line - 0.5,
                                   base_line + 0.5, base_line + 1.5) if ln > 0]
            thr = [math.floor(ln) + 1 for ln in lines]
            p_raw = joint_p_both(raw[0], raw[1], rho, thr)
            p_mc = joint_p_both(mc[0], mc[1], rho, thr)
            act = min(yh, ya)
            for th, pr, pm in zip(thr, p_raw, p_mc, strict=True):
                won = 1.0 if act >= th else 0.0
                pr = min(max(pr, 1e-6), 1 - 1e-6)
                pm = min(max(pm, 1e-6), 1 - 1e-6)
                ev.append(eid)
                ts.append(t)
                ll_raw.append(-(won * math.log(pr) + (1 - won) * math.log(1 - pr)))
                ll_mc.append(-(won * math.log(pm) + (1 - won) * math.log(1 - pm)))
                br_raw.append((pr - won) ** 2)
                br_mc.append((pm - won) ** 2)
        if not ev:
            continue
        e, tt = np.asarray(ev, dtype=np.float64), np.asarray(ts, dtype=np.float64)
        a_raw, a_mc = np.asarray(ll_raw), np.asarray(ll_mc)
        b_raw, b_mc = np.asarray(br_raw), np.asarray(br_mc)
        cell: dict[str, Any] = {"joints_available": n_all,
                                "joints_scored": len(rows)}
        for label, mask in (("all", np.ones(len(e), dtype=bool)),
                            ("fit", tt < split_ts), ("hold", tt >= split_ts),
                            ("post_2026-10-21", tt >= post_ts)):
            if not mask.any():
                continue
            cell[label] = {
                "lines": int(mask.sum()),
                "matches": int(len(np.unique(e[mask]))),
                "logloss_raw": float(a_raw[mask].mean()),
                "logloss_marginal": float(a_mc[mask].mean()),
                "d_logloss_marg_minus_raw": boot_mean(
                    a_mc[mask] - a_raw[mask], e[mask], rng),
                "d_brier_marg_minus_raw": boot_mean(
                    b_mc[mask] - b_raw[mask], e[mask], rng)}
        out[base] = cell
    return out


def calibration_table(f: dict[str, npt.NDArray[Any]],
                      split_ts: float) -> dict[str, Any]:
    """Mean centre vs mean actual by deciles of the centre (hold-out)."""
    out: dict[str, Any] = {}
    for market in FAMILIES:
        m = (f["market"] == market) & (f["ts"] >= split_ts)
        if m.sum() < 100:
            continue
        c, y = f["centre"][m], f["y"][m]
        qs = np.quantile(c, np.linspace(0, 1, 11))
        rows = []
        for i in range(10):
            mm = (c >= qs[i]) & (c <= qs[i + 1] if i == 9 else c < qs[i + 1])
            if mm.any():
                rows.append([float(c[mm].mean()), float(y[mm].mean()),
                             int(mm.sum())])
        slope = float(np.polyfit(c, y, 1)[0])
        out[market] = {"deciles": rows, "ols_slope_y_on_centre": slope}
    return out


def analyse_slope(f: dict[str, npt.NDArray[Any]], rng: np.random.Generator,
                  split_ts: float, disp_reader: Any) -> dict[str, Any]:
    """POST-HOC (written after the H1 results, a lead only): the centre
    shrunk toward its family's fit-window mean, c' = m + b (c - m), with m
    and b the OLS of y on c on the fit window; scored on the hold-out as the
    H1 terms are."""
    out: dict[str, Any] = {}
    for market in FAMILIES:
        fit = (f["market"] == market) & (f["ts"] < split_ts)
        hold = (f["market"] == market) & (f["ts"] >= split_ts)
        if fit.sum() < 1000 or hold.sum() < 1000:
            continue
        b, a = np.polyfit(f["centre"][fit], f["y"][fit], 1)
        m = float(f["centre"][fit].mean())
        bb = float(b)
        idx = np.nonzero(hold)[0]
        if len(idx) > 8000:
            idx = np.sort(rng.choice(idx, 8000, replace=False))
        c0 = f["centre"][idx]
        c1 = np.maximum(m + bb * (c0 - m), 0.05)

        def disp_of(comp: int, mk: str = market) -> Any:
            return disp_reader(mk, comp)

        ll0, ll1, lo0, lo1 = score_rows(market, f, idx, c1 / c0, disp_of)
        ev = f["ev"][idx]
        out[market] = {
            "slope_fit": bb, "intercept_fit": float(a), "mean_centre_fit": m,
            "rows_scored": int(len(idx)),
            "d_neg_loglik": boot_mean(-(ll1 - ll0), ev, rng),
            "d_line_logloss": boot_mean(lo1 - lo0, ev, rng)}
    return out


def cmd_analyse(args: argparse.Namespace) -> int:
    from bet.sofa.count_dispersion import load_table as load_dispersion_table
    out_dir = Path(args.out)
    with (out_dir / "marginal.pkl").open("rb") as fh:
        marg = pickle.load(fh)
    with (out_dir / "joints.pkl").open("rb") as fh:
        joints = pickle.load(fh)
    f = _frame(marg)
    del marg
    days = np.unique((f["ts"] // 86400).astype(np.int64))
    split_day = int(days[int(len(days) * 2 / 3)])
    split_ts = float(split_day * 86400)
    post_ts = datetime.fromisoformat(POST_FIT_FROM).replace(
        tzinfo=UTC).timestamp()
    # SHEET's dispersion table, as the replay read it
    disp_table = load_dispersion_table(None)

    def disp_reader(market: str, comp: int) -> Any:
        return disp_table.read("football", market, comp or None)

    rng = np.random.default_rng(20261209)
    result: dict[str, Any] = {
        "rows": int(len(f["y"])),
        "matches": int(len(np.unique(f["ev"]))),
        "from": datetime.fromtimestamp(float(f["ts"].min()), UTC).date().isoformat(),
        "to": datetime.fromtimestamp(float(f["ts"].max()), UTC).date().isoformat(),
        "split_day": datetime.fromtimestamp(split_ts, UTC).date().isoformat(),
        "post_fit_from": POST_FIT_FROM,
    }
    if args.only in (None, "h1"):
        result["h1"] = analyse_h1(f, rng, split_ts, post_ts, disp_reader)
        result["calibration_hold"] = calibration_table(f, split_ts)
    if args.only == "slope":
        result["slope_posthoc"] = analyse_slope(f, rng, split_ts, disp_reader)
    if args.only in (None, "h2"):
        result["h2"] = analyse_h2(
            joints, rng, split_ts, post_ts, disp_reader,
            bases=tuple(args.bases.split(",")), per_base=args.per_base)
    tag = f"_{args.only}" if args.only else ""
    if args.only == "h2":
        tag += "_" + args.bases.replace(",", "_")
    target = out_dir / f"results{tag}.json"
    target.write_text(json.dumps(result, indent=1))
    print(f"wrote {target}", file=sys.stderr)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--db", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--from", dest="date_from", required=True)
    c.add_argument("--to", dest="date_to", required=True)
    c.add_argument("--history-from", default=None,
                   help="smoke only: hold history from this day")
    a = sub.add_parser("analyse")
    a.add_argument("--out", required=True)
    a.add_argument("--only", choices=("h1", "h2", "slope"), default=None)
    a.add_argument("--bases", default=",".join(JOINT_EXTRA),
                   help="h2: joint bases (default shots,fouls,offsides)")
    a.add_argument("--per-base", type=int, default=0,
                   help="h2: at most this many joints per base (0 = all)")
    args = ap.parse_args()
    try:
        return cmd_collect(args) if args.cmd == "collect" else cmd_analyse(args)
    except Exception as exc:  # noqa: BLE001 - a measurement reports, never hides
        print(f"FAILED: {exc!r}", file=sys.stderr)
        raise


if __name__ == "__main__":
    sys.exit(main())
