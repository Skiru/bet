"""FINAL frozen weights of the basketball player-prop blend (forward test
T-BB-PROP-BLEND-FORWARD, registered 2026-12-11).

    PYTHONPATH=src:. .venv/bin/python \
        docs/sofa/evidence/blend_sporty_2026-12-11/skrypty/fit_nba_props.py

Rules fixed BEFORE this script ran (2026-12-11):
  * data: data/blend_sporty_2026-12-11/pairs.pkl, run dates 2026-10-21..2026-12-04
    (dev + hold-out together); nothing after 2026-12-04 is read.
  * families: every basketball:player_* family with >= 300 graded pairs.
  * model (variant B): logit P(OVER) = a + c lg(fair) + b (lg(ours) - lg(fair)),
    fitted on ALL lines of the family (common.logit, clip 0.02-0.98).
  * c identified = the 95% match-bootstrap interval of c (200 draws) lies inside
    [0.5, 2.0]; otherwise c is fixed at 1 for that family and (a, b) are refitted.
Prints the weight block to paste into forward_blend_nba_props.py.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from blend import ll  # noqa: E402
from blend_v2 import apply, fit_free  # noqa: E402
from common import DEV_END, SCR, boot_diff  # noqa: E402

LAST = "2026-12-04"
MIN_PAIRS = 300
C_LO, C_HI = 0.5, 2.0


def boot(d: pd.DataFrame, fix_c: bool, draws: int = 200, seed: int = 5) -> np.ndarray:
    u, inv = np.unique(d.sb_eid.to_numpy(), return_inverse=True)
    groups = [np.where(inv == k)[0] for k in range(len(u))]
    rng = np.random.default_rng(seed)
    f, o, y = d.fair.to_numpy(), d.ours.to_numpy(), d.y.to_numpy()
    out = []
    for _ in range(draws):
        idx = np.concatenate([groups[k] for k in rng.integers(0, len(u), len(u))])
        out.append(fit_free(f[idx], o[idx], y[idx], fix_c))
    return np.array(out)


def main() -> int:
    df = pd.read_pickle(SCR + "pairs.pkl")
    assert df.run_date.max() <= LAST
    d = df[(df.sport == "basketball") & df.fam.str.startswith("player_")]
    print(
        f"pairs {len(d)}  matches {d.sb_eid.nunique()}  "
        f"run dates {d.run_date.min()}..{d.run_date.max()}"
    )
    block = {}
    for fam, x in sorted(d.groupby("fam")):
        if len(x) < MIN_PAIRS:
            print(f"  {fam:24s} pairs={len(x)} EXCLUDED (< {MIN_PAIRS})")
            continue
        f, o, y = x.fair.to_numpy(), x.ours.to_numpy(), x.y.to_numpy()
        w = fit_free(f, o, y, False)
        bs = boot(x, False)
        clo, chi = np.percentile(bs[:, 1], [2.5, 97.5])
        fix = not (C_LO <= clo and chi <= C_HI)
        if fix:
            w = fit_free(f, o, y, True)
            bs = boot(x, True)
        blo, bhi = np.percentile(bs[:, 2], [2.5, 97.5])
        print(
            f"  {fam:24s} pairs={len(x):5d} matches={x.sb_eid.nunique():4d} "
            f"fair sd={x.fair.std():.3f}  free c 95% [{clo:+.2f},{chi:+.2f}] -> "
            f"{'c FIXED 1' if fix else 'c free   '}  a={w[0]:+.4f} c={w[1]:.4f} "
            f"b={w[2]:+.4f} [{blo:+.2f},{bhi:+.2f}]"
        )
        block[fam] = (
            round(float(w[0]), 6),
            round(float(w[1]), 6),
            round(float(w[2]), 6),
        )
    print("\nWEIGHTS = {")
    for k, v in block.items():
        print(f'    "{k}": ({v[0]}, {v[1]}, {v[2]}),')
    print("}")
    # required_n basis: the study's hold-out on player props alone, variant B
    # weights fitted on dev (weights_v2_basketball.json, blend_v2.py)
    w2 = json.loads(Path(SCR + "weights_v2_basketball.json").read_text())["weights"]
    h = d[d.run_date > DEV_END].assign(fkey="basketball:" + d.fam)
    h = apply(h, {k: v for k, v in w2.items() if ":player_" in k})
    y = h.y.to_numpy()
    h = h.assign(dll=ll(h.fair.to_numpy(), y) - ll(h.pb_over.to_numpy(), y))
    g, lo, hi = boot_diff(h, "dll")
    m, days = h.sb_eid.nunique(), h.run_date.nunique()
    se = (hi - lo) / 3.92
    print(
        f"\nhold-out props (dev B weights): {m} matches on {days} run dates "
        f"({m / days:.1f}/day), {len(h)} pairs, LL gain/1000 {g:+.2f} "
        f"[{lo:+.2f},{hi:+.2f}], SE {se:.3f}"
    )
    print(
        f"n for 95% half-width = effect: {m * (1.96 * se / g) ** 2:.0f} matches; "
        f"80% power: {m * ((1.96 + 0.8416) * se / g) ** 2:.0f} matches"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
