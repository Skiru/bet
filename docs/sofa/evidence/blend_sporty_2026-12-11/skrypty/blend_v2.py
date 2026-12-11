"""POST-HOC repair of the fit (written AFTER blend.py's hold-out was seen).

    PYTHONPATH=src:. .venv/bin/python \
        docs/sofa/evidence/blend_sporty_2026-12-11/skrypty/blend_v2.py

Why: in basketball Superbet's main line sits at fair 0.49-0.51 (dev, 5-95%),
so on main lines alone the price coefficient c is not identified (dev fit:
total c = 4.76, half_total c = -0.52) and the blend explodes on the
alternative lines the rule also reads. That is visible in dev alone.

Two repairs, chosen WITHOUT the hold-out on an inner dev split (fit on the first
16 dev run dates 2026-10-21..11-05, score on 2026-11-06..11-16, all pairs):
  B: same three-parameter model, fitted on ALL dev pairs (every line);
  C: c fixed at 1 (logit P = a + logit(fair) + b (logit(ours) - logit(fair))),
     fitted on all dev pairs.
The variant with the larger inner log-loss gain is the one evaluated on the
hold-out (once, per sport set); the other is never shown on the hold-out.
Anything here is a suspicion, not a pre-registered result.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from blend import forecast, ll, sides  # noqa: E402
from common import (
    DEV_END,
    MIN_DEV_MAIN,
    SCR,
    SPORT_SETS,
    logit,
    main_lines,  # noqa: E402
    pick,
    roi_report,
)

INNER_END = "2026-11-05"


def fit_free(
    fair: np.ndarray, ours: np.ndarray, y: np.ndarray, fix_c: bool
) -> np.ndarray:
    x0 = logit(fair)
    xm = np.column_stack([np.ones(len(y)), x0, logit(ours) - x0])
    if fix_c:
        xm = xm[:, [0, 2]]
    w = np.zeros(xm.shape[1])
    off = x0 if fix_c else np.zeros(len(y))
    for _ in range(50):
        p = 1 / (1 + np.exp(-(xm @ w + off)))
        s = np.linalg.solve(
            (xm * (p * (1 - p))[:, None]).T @ xm + 1e-6 * np.eye(xm.shape[1]),
            xm.T @ (y - p),
        )
        w += s
        if np.abs(s).max() < 1e-9:
            break
    return np.array([w[0], 1.0, w[1]]) if fix_c else w


def weights(d: pd.DataFrame, fams: list[str], fix_c: bool) -> dict[str, list[float]]:
    return {
        f: fit_free(
            x.fair.to_numpy(), x.ours.to_numpy(), x.y.to_numpy(), fix_c
        ).tolist()
        for f in fams
        for x in [d[d.fkey == f]]
    }


def apply(d: pd.DataFrame, w: dict[str, list[float]]) -> pd.DataFrame:
    d = d[d.fkey.isin(list(w))].copy()
    wm = np.array([w[f] for f in d.fkey])
    x0 = logit(d.fair.to_numpy())
    d["pb_over"] = 1 / (
        1
        + np.exp(-(wm[:, 0] + wm[:, 1] * x0 + wm[:, 2] * (logit(d.ours.to_numpy()) - x0)))  # noqa: E501
    )
    return d


def gain(d: pd.DataFrame) -> float:
    y = d.y.to_numpy()
    return float((ll(d.fair.to_numpy(), y) - ll(d.pb_over.to_numpy(), y)).mean() * 1000)


def boot_b_all(
    d: pd.DataFrame, fix_c: bool, draws: int = 200, seed: int = 5
) -> tuple[float, float]:
    u, inv = np.unique(d.sb_eid.to_numpy(), return_inverse=True)
    groups = [np.where(inv == k)[0] for k in range(len(u))]
    rng = np.random.default_rng(seed)
    f, o, y = d.fair.to_numpy(), d.ours.to_numpy(), d.y.to_numpy()
    out = []
    for _ in range(draws):
        idx = np.concatenate([groups[k] for k in rng.integers(0, len(u), len(u))])
        out.append(fit_free(f[idx], o[idx], y[idx], fix_c)[2])
    return float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))


def main() -> int:
    df = pd.read_pickle(SCR + "pairs.pkl")
    df["fkey"] = df.sport + ":" + df.fam
    for name, sports in SPORT_SETS.items():
        d = df[df.sport.isin(sports)]
        dev, hold = d[d.run_date <= DEV_END], d[d.run_date > DEV_END]
        fams = sorted(
            f
            for f, n in main_lines(dev).fkey.value_counts().items()
            if n >= MIN_DEV_MAIN
        )
        inner_fit, inner_eval = (
            dev[dev.run_date <= INNER_END],
            dev[dev.run_date > INNER_END],
        )
        print(
            f"\n===== {name} (post-hoc) - inner dev choice, fit {inner_fit.run_date.min()}..{INNER_END}, "  # noqa: E501
            f"score {inner_eval.run_date.min()}..{inner_eval.run_date.max()} ({inner_eval.sb_eid.nunique()} matches)"  # noqa: E501
        )
        scores = {}
        for lab, fix_c in (("B", False), ("C", True)):
            w = weights(inner_fit, fams, fix_c)
            scores[lab] = gain(apply(inner_eval, w))
            print(f"  variant {lab}: inner LL gain/1000 all pairs = {scores[lab]:+.2f}")
        lab = max(scores, key=lambda k: scores[k])
        fix_c = lab == "C"
        print(f"  chosen: {lab} (the only variant shown on the hold-out)")
        w = weights(dev, fams, fix_c)
        Path(SCR + f"weights_v2_{name}.json").write_text(
            json.dumps(
                {
                    "variant": lab,
                    "weights": {f: [round(x, 6) for x in v] for f, v in w.items()},
                },
                indent=1,
            )
        )
        print(
            "  family                          b dev (all pairs) [95%]   b hold-fitted [95%]"  # noqa: E501
        )
        for f in fams:
            xd, xh = dev[dev.fkey == f], hold[hold.fkey == f]
            lo, hi = boot_b_all(xd, fix_c)
            s = f"  {f:32s} {w[f][2]:+.2f} [{lo:+.2f},{hi:+.2f}]  c={w[f][1]:.2f}"
            if xh.sb_eid.nunique() >= 50:
                bh = fit_free(
                    xh.fair.to_numpy(), xh.ours.to_numpy(), xh.y.to_numpy(), fix_c
                )[2]
                hlo, hhi = boot_b_all(xh, fix_c)
                s += f"   {bh:+.2f} [{hlo:+.2f},{hhi:+.2f}]"
            print(s)
        hd = apply(hold, w)
        print("E1 forecast, hold-out:")
        forecast(hd, "all pairs, fitted families")
        forecast(main_lines(hd), "main lines")
        for s_ in sports:
            if len(sports) > 1:
                forecast(hd[hd.sport == s_], f"  {s_}")
        for f in fams:
            x = hd[hd.fkey == f]
            if len(x) >= 200:
                forecast(x, f"  {f}")
        legs_h = pick(sides(hd))
        print("E2 HOLD-OUT:", roi_report(legs_h))
        print(
            "   legs by family:",
            legs_h.fkey.value_counts().head(8).to_dict(),
            " OVER/UNDER:",
            legs_h.direction.value_counts().to_dict(),
        )
        wk = legs_h.assign(
            wk=pd.to_datetime(legs_h.run_date).dt.to_period("W").astype(str)
        )
        print(
            "   by week ROI%:",
            {
                k: round(float(np.where(g.win == 1, g.odds - 1, -1).mean() * 100), 1)
                for k, g in wk.groupby("wk")
            },
        )
        print("E2 dev (in-sample):", roi_report(pick(sides(apply(dev, w)))))
        wh = weights(hold, fams, fix_c)
        print(
            "reverse: hold-out weights -> dev:", roi_report(pick(sides(apply(dev, wh))))
        )
        forecast(apply(dev, wh), "reverse E1: hold weights on dev")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
