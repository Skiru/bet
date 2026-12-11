"""Fit on dev, evaluate the hold-out once (pre-registered in common.py).

    PYTHONPATH=src:. .venv/bin/python \
        docs/sofa/evidence/blend_sporty_2026-12-11/skrypty/blend.py

Reads data/blend_sporty_2026-12-11/pairs.pkl (extract.py); prints the report and
writes weights_<set>.json next to the pickle.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from common import (
    DEV_END,
    MIN_DEV_MAIN,
    SCR,
    SPORT_SETS,
    blend,
    boot_b,
    boot_diff,  # noqa: E402
    fit,
    main_lines,
    pick,
    roi_report,
)


def ll(p: np.ndarray, y: np.ndarray) -> np.ndarray:
    q = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(q) + (1 - y) * np.log(1 - q))


def sides(d: pd.DataFrame) -> pd.DataFrame:
    """Both sides of every pair, with the blended p of the side and its EV."""
    o = d.assign(direction="OVER", odds=d.odds_over, pb=d.pb_over, win=d.y)
    u = d.assign(direction="UNDER", odds=d.odds_under, pb=1 - d.pb_over, win=1 - d.y)
    s = pd.concat([o, u], ignore_index=True)
    s["ev"] = s.pb * s.odds
    return s


def weights(d: pd.DataFrame, fams: list[str]) -> dict[str, list[float]]:
    out = {}
    for f in fams:
        m = main_lines(d[d.fkey == f])
        out[f] = fit(m.fair.to_numpy(), m.ours.to_numpy(), m.y.to_numpy()).tolist()
    return out


def apply(d: pd.DataFrame, w: dict[str, list[float]]) -> pd.DataFrame:
    d = d[d.fkey.isin(list(w))].copy()
    wm = np.array([w[f] for f in d.fkey])
    d["pb_over"] = blend(wm, d.fair.to_numpy(), d.ours.to_numpy())
    return d


def forecast(d: pd.DataFrame, label: str) -> None:
    y = d.y.to_numpy()
    d = d.assign(
        dll=ll(d.fair.to_numpy(), y) - ll(d.pb_over.to_numpy(), y),
        dbr=(d.fair - d.y) ** 2 - (d.pb_over - d.y) ** 2,
        dll_raw=ll(d.fair.to_numpy(), y) - ll(d.ours.to_numpy(), y),
    )
    a, lo, hi = boot_diff(d, "dll")
    b, blo, bhi = boot_diff(d, "dbr")
    r, rlo, rhi = boot_diff(d, "dll_raw")
    print(
        f"  {label:34s} pairs={len(d):6d} matches={d.sb_eid.nunique():5d} "
        f"LL fair={ll(d.fair.to_numpy(), y).mean():.4f} blend={ll(d.pb_over.to_numpy(), y).mean():.4f} "  # noqa: E501
        f"gain/1000={a:+.2f} [{lo:+.2f},{hi:+.2f}]  Brier gain/1000={b:+.3f} [{blo:+.3f},{bhi:+.3f}]  "  # noqa: E501
        f"(raw p alone vs fair {r:+.1f} [{rlo:+.1f},{rhi:+.1f}])"
    )


def main() -> int:
    df = pd.read_pickle(SCR + "pairs.pkl")
    assert (df.ours + df.ours_under - 1).abs().max() < 0.002, "p is not per direction"
    df["per"] = np.where(df.run_date <= DEV_END, "dev", "hold")
    df["fkey"] = df.sport + ":" + df.fam
    for name, sports in SPORT_SETS.items():
        d = df[df.sport.isin(sports)]
        dev, hold = d[d.per == "dev"], d[d.per == "hold"]
        print(
            f"\n===== {name}: dev {dev.run_date.min()}..{dev.run_date.max()} {len(dev)} pairs "  # noqa: E501
            f"{dev.sb_eid.nunique()} matches | hold-out {hold.run_date.min()}..{hold.run_date.max()} "  # noqa: E501
            f"{len(hold)} pairs {hold.sb_eid.nunique()} matches"
        )
        mdev, mhold = main_lines(dev), main_lines(hold)
        fams = sorted(
            f for f, n in mdev.fkey.value_counts().items() if n >= MIN_DEV_MAIN
        )
        print(
            f"families: {d.fkey.nunique()} in data, fitted (dev main lines >= {MIN_DEV_MAIN}): {len(fams)}"  # noqa: E501
        )
        print(
            "  family                         dev main  b dev [95%]              hold main  b hold-fitted [95%] (check)"  # noqa: E501
        )
        for f in sorted(d.fkey.unique()):
            md, mh = mdev[mdev.fkey == f], mhold[mhold.fkey == f]
            s = f"  {f:32s} {len(md):6d}"
            if f in fams:
                b = fit(md.fair.to_numpy(), md.ours.to_numpy(), md.y.to_numpy())[2]
                lo, hi = boot_b(md)
                s += f"  {b:+.2f} [{lo:+.2f},{hi:+.2f}]"
                if len(mh) >= 100:
                    bh = fit(mh.fair.to_numpy(), mh.ours.to_numpy(), mh.y.to_numpy())[2]
                    hlo, hhi = boot_b(mh)
                    s += f"     {len(mh):6d}  {bh:+.2f} [{hlo:+.2f},{hhi:+.2f}]"
                else:
                    s += f"     {len(mh):6d}  (thin)"
            else:
                s += "  not fitted (thin)"
            print(s)
        w = weights(dev, fams)
        Path(SCR + f"weights_{name}.json").write_text(
            json.dumps({f: [round(x, 6) for x in v] for f, v in w.items()}, indent=1)
        )
        hd = apply(hold, w)
        print(
            "E1 forecast, hold-out (dev weights), gain = loss(fair) - loss(blend), > 0 = blend better:"  # noqa: E501
        )
        forecast(hd, "all pairs, fitted families")
        forecast(main_lines(hd), "main lines")
        for s_ in sports:
            if len(sports) > 1:
                forecast(hd[hd.sport == s_], f"  {s_}")
        for f in fams:
            x = hd[hd.fkey == f]
            if len(x) >= 200:
                forecast(x, f"  {f}")
        print("E2 money, one leg per match, odds 1.50-2.99, EV > 1:")
        legs_h = pick(sides(hd))
        print("  HOLD-OUT (out of sample):", roi_report(legs_h))
        print(
            "    legs by family:",
            legs_h.fkey.value_counts().to_dict(),
            " OVER/UNDER:",
            legs_h.direction.value_counts().to_dict(),
        )
        legs_d = pick(sides(apply(dev, w)))
        print("  dev (in-sample weights):  ", roi_report(legs_d))
        wh = weights(hold, [f for f in fams if (mhold.fkey == f).sum() >= 100])
        legs_r = pick(sides(apply(dev, wh)))
        print("  reverse: hold-out weights -> dev:", roi_report(legs_r))
        fd = apply(dev, wh)
        forecast(fd, "reverse E1: hold weights on dev")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
