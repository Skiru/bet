import numpy as np
import pandas as pd

import os
SCR = os.environ.get("STAT_SCR", "./")  # scratch dir: fb.pd.pkl, comp_names.json; run the scripts from it
FAMS = ["shots_on_target", "cards_points", "corners", "shots", "fouls", "offsides",
        "saves", "throw_ins", "goal_kicks", "tackles", "red_cards", "penalties"]
SPLIT = "2026-11-11"
TAX = 0.12


def parse(m: str):
    if m.startswith("player_"):
        return ("player", "player", "")
    scope = "plain"
    for p in ("most_", "handicap_", "both_over_"):
        if m.startswith(p):
            scope, m = p.rstrip("_"), m[len(p):]
            break
    for f in FAMS:
        if m == f or m.startswith(f + "_"):
            rest = m[len(f):]
            half = "1h" if "_1h" in rest else ("2h" if "_2h" in rest else "ft")
            kind = "for" if rest.endswith("_for") else ("total" if rest.endswith("_total") else scope)
            return (f, kind if scope == "plain" else scope, half)
    return (None, None, None)


def load(stat_only=True):
    df = pd.read_pickle(SCR + "fb.pd.pkl")
    pm = {m: parse(m) for m in df.market.unique()}
    df["fam"] = df.market.map(lambda m: pm[m][0])
    df["kind"] = df.market.map(lambda m: pm[m][1])
    df["half"] = df.market.map(lambda m: pm[m][2])
    if stat_only:
        df = df[df.fam.notna()].copy()
    df["win"] = (df.outcome == "WIN").astype(float)
    o = df.offered_odds
    df["pnl"] = np.where(df.win == 1, o - 1, -1.0)
    df["pnl_tax"] = np.where(df.win == 1, (1 - TAX) * o - 1, -1.0)
    df["per"] = np.where(df.run_date < SPLIT, "dev", "hold")
    df["band"] = pd.cut(o, [0, 1.5, 1.8, 2.2, 3.0, 100], right=False,
                        labels=["<1.5", "1.5-1.8", "1.8-2.2", "2.2-3.0", "3.0+"])
    return df


def boot_roi(d, col="pnl", B=1000, seed=7):
    """match (event) Poisson bootstrap of ROI = sum pnl / n."""
    g = d.groupby("sofascore_event_id")[col].agg(["sum", "count"])
    if len(g) < 5:
        return (np.nan, np.nan)
    rng = np.random.default_rng(seed)
    w = rng.poisson(1.0, size=(B, len(g)))
    r = (w @ g["sum"].values) / np.maximum(w @ g["count"].values, 1)
    return (np.percentile(r, 2.5) * 100, np.percentile(r, 97.5) * 100)


def summ(d, col="pnl", ci=True):
    n = len(d)
    if n == 0:
        return dict(n=0)
    out = dict(n=n, ev=d.sofascore_event_id.nunique(), hit=d.win.mean(),
               imp=(1 / d.offered_odds).mean(), fair=d.market_p.mean(),
               roi=d[col].mean() * 100, roi_tax=d.pnl_tax.mean() * 100)
    if ci:
        lo, hi = boot_roi(d, col)
        out.update(lo=lo, hi=hi)
    return out
