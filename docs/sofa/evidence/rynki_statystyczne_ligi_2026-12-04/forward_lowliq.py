#!/usr/bin/env python3
"""T-LOWLIQ-STAT-FORWARD - frozen evaluation (registered 2026-12-04).

Paper forward test, reads only data/sofa.db (read-only), changes nothing:

    PYTHONPATH=src:. .venv/bin/python \
        docs/sofa/evidence/rynki_statystyczne_ligi_2026-12-04/forward_lowliq.py \
        --from 2026-12-05 [--to YYYY-MM-DD] [--db-path data/sofa.db]

Rule (frozen, coefficients fitted on run dates 2026-09-28..2026-11-10, never refitted):
football rows of sofa_settled_row with a Superbet price and a de-vigged
market_p, families fouls / offsides / goal_kicks / throw_ins / tackles
(team "for" and match "total" lines, any half), odds 1.50-2.99;
p_hat = logistic(frozen features); one leg per match = the row with the
largest p_hat - 1/odds, kept when that edge > 0. Features are as-of the
row's run_date (strictly earlier run dates only):
  f_league  past league x market error of Superbet's fair p at the main line
            (over - fair, summed) / (count + 100), signed to the row's side
  f_team    the same per team ("for" lines), / (count + 20)
  f_lgline  (league mean of the statistic - line) / league sd, signed, if >= 10
  f_model   SHEET p_central - market_p
Reproduces the 2026-12-04 hold-out (11-11..12-03): 135 matches, hit 0.600,
ROI +9.9% before tax, -3.3% after (README.md of this directory).
"""
from __future__ import annotations

import argparse
import sqlite3

import numpy as np
import pandas as pd

HISTORY_FROM = "2026-09-18"
FAMS = ["shots_on_target", "cards_points", "corners", "shots", "fouls", "offsides",
        "saves", "throw_ins", "goal_kicks", "tackles", "red_cards", "penalties"]
LOW = ("fouls", "offsides", "goal_kicks", "throw_ins", "tackles")
COEF = {"intercept": -0.0021, "f_league": 1.674376, "f_team": -0.203793,
        "f_lgline": -0.013948, "f_model": 1.055427, "fam_corners": 0.004171,
        "fam_cards_points": 0.014794, "fam_fouls": 0.002746, "fam_shots": 0.002751,
        "fam_shots_on_target": 0.009887, "fam_offsides": 0.005032, "off": 1.008199}
TAX = 0.12


def parse(m: str) -> tuple[str | None, str | None]:
    if m.startswith("player_"):
        return (None, None)
    scope = "plain"
    for p in ("most_", "handicap_", "both_over_"):
        if m.startswith(p):
            scope, m = p.rstrip("_"), m[len(p):]
            break
    for f in FAMS:
        if m == f or m.startswith(f + "_"):
            rest = m[len(f):]
            kind = "for" if rest.endswith("_for") else ("total" if rest.endswith("_total") else scope)
            return (f, kind if scope == "plain" else scope)
    return (None, None)


def load(db: str) -> pd.DataFrame:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    cols = ("run_date,sofascore_event_id,competition_id,market,subject,line,direction,"
            "p_central,market_p,actual_value,outcome,offered_odds")
    df = pd.read_sql_query(
        f"SELECT {cols} FROM sofa_settled_row WHERE sport='football' AND offered_odds IS NOT NULL "
        f"AND run_date >= '{HISTORY_FROM}' AND run_date < '2100'", con)
    pm = {m: parse(m) for m in df.market.unique()}
    df["fam"] = df.market.map(lambda m: pm[m][0])
    df["kind"] = df.market.map(lambda m: pm[m][1])
    df = df[df.fam.notna() & df.kind.isin(["total", "for"]) & df.market_p.notna()].copy()
    df = df[df.outcome.isin(["WIN", "LOSS"])]
    df["win"] = (df.outcome == "WIN").astype(float)
    return df


def features(df: pd.DataFrame) -> pd.DataFrame:
    t = df.copy()
    t["pf"] = np.where(t.direction == "OVER", t.market_p, 1 - t.market_p)
    lines = t.groupby(["sofascore_event_id", "market", "subject", "line"], as_index=False).agg(
        run_date=("run_date", "first"), comp=("competition_id", "first"),
        pf=("pf", "mean"), actual=("actual_value", "first"))
    lines["dist"] = (lines.pf - 0.5).abs()
    main = lines.sort_values("dist").groupby(["sofascore_event_id", "market", "subject"],
                                              as_index=False).first()
    main["rb"] = (main.actual > main.line).astype(float) - main.pf

    def asof(keys: list[str], tag: str) -> pd.DataFrame:
        a = main.groupby(keys + ["run_date"]).agg(
            S=("rb", "sum"), N=("rb", "size"), A=("actual", "sum"),
            A2=("actual", lambda v: (v ** 2).sum())).reset_index().sort_values("run_date")
        g = a.groupby(keys)
        for c in ["S", "N", "A", "A2"]:
            a[c + tag] = g[c].cumsum() - a[c]
        return a.set_index(keys + ["run_date"])[[c + tag for c in ["S", "N", "A", "A2"]]]

    r = df.join(asof(["comp", "market"], "L"), on=["competition_id", "market", "run_date"])
    r = r.join(asof(["subject", "market"], "T"), on=["subject", "market", "run_date"])
    for c in ["SL", "NL", "AL", "A2L", "ST", "NT"]:
        r[c] = r[c].fillna(0)
    sg = np.where(r.direction == "OVER", 1, -1)
    r["f_league"] = sg * r.SL / (r.NL + 100)
    r["f_team"] = np.where(r.kind == "for", sg * r.ST / (r.NT + 20), 0)
    lm = r.AL / np.maximum(r.NL, 1)
    lsd = np.sqrt(np.maximum(r.A2L / np.maximum(r.NL, 1) - lm ** 2, 1e-6))
    r["f_lgline"] = np.where(r.NL >= 10, sg * (lm - r.line) / lsd, 0).clip(-3, 3)
    r["f_model"] = (r.p_central - r.market_p).clip(-0.5, 0.5)
    fp = r.market_p.clip(0.02, 0.98)
    r["off"] = np.log(fp / (1 - fp))
    z = COEF["intercept"] + sum(COEF[k] * r[k] for k in ["f_league", "f_team", "f_lgline", "f_model", "off"])
    for f in ["corners", "cards_points", "fouls", "shots", "shots_on_target", "offsides"]:
        z = z + COEF["fam_" + f] * (r.fam == f).astype(float)
    r["p_hat"] = 1 / (1 + np.exp(-z))
    r["edge"] = r.p_hat - 1 / r.offered_odds
    return r


def report(legs: pd.DataFrame, draws: int = 1000, seed: int = 7) -> dict[str, float]:
    o = legs.offered_odds.values
    w = legs.win.values
    pnl = np.where(w == 1, o - 1, -1.0)
    pnl_tax = np.where(w == 1, (1 - TAX) * o - 1, -1.0)
    gap = w - 1 / o
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(legs), size=(draws, len(legs)))   # one leg per match = match bootstrap
    ci = lambda v: (round(float(np.percentile(v[idx].mean(1), 2.5)) * 100, 1),
                    round(float(np.percentile(v[idx].mean(1), 97.5)) * 100, 1))
    return {"matches": len(legs), "hit": round(float(w.mean()), 3),
            "mean_1_over_odds": round(float((1 / o).mean()), 3),
            "hit_minus_price_pp": round(float(gap.mean()) * 100, 2), "hit_minus_price_ci_pp": ci(gap),
            "roi_pct": round(float(pnl.mean()) * 100, 1), "roi_ci_pct": ci(pnl),
            "roi_after_tax_pct": round(float(pnl_tax.mean()) * 100, 1), "roi_after_tax_ci_pct": ci(pnl_tax)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", required=True)
    ap.add_argument("--to", dest="end", default="2100-01-01")
    ap.add_argument("--db-path", default="data/sofa.db")
    ap.add_argument("--first-matches", type=int, default=0)
    a = ap.parse_args()
    r = features(load(a.db_path))
    sel = r[(r.run_date >= a.start) & (r.run_date <= a.end) & r.fam.isin(LOW)
            & (r.offered_odds >= 1.5) & (r.offered_odds < 3.0)]
    best = sel.sort_values("edge", ascending=False).groupby("sofascore_event_id").head(1)
    legs = best[best.edge > 0].sort_values(["run_date", "sofascore_event_id"])
    if a.first_matches:
        legs = legs.head(a.first_matches)
    print({"test": "T-LOWLIQ-STAT-FORWARD", "window": [a.start, a.end], **report(legs)})
    strong = legs[legs.edge > 0.02]
    if len(strong):
        print({"secondary_edge_gt_0.02": report(strong)})
    print("by family:", legs.groupby("fam").size().to_dict())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
