#!/usr/bin/env python3
"""T-STAT-BLEND-FORWARD - frozen evaluation (registered 2026-12-04).

Paper forward test, reads only data/sofa.db (read-only), changes nothing:

    PYTHONPATH=src:. .venv/bin/python \
        docs/sofa/evidence/rynki_statystyczne_ligi_2026-12-04/forward_blend.py \
        --from 2026-12-05 [--to YYYY-MM-DD] [--first-matches 1000]

Rule (frozen; weights fitted on the main lines of run dates 2026-09-18..
2026-11-10, never refitted): football statistics rows of sofa_settled_row
(team "for" / match "total" lines of the 12 families below, any half) with a
Superbet price, a de-vigged market_p and SHEET's p_central, odds 1.50-2.99.
Per family, the chance of OVER is
    logistic(a + c * logit(fair) + b * (logit(ours) - logit(fair)))
with fair = market_p and ours = p_central of OVER (UNDER = 1 - it); the leg's
EV = p * odds. One leg per match: the largest EV, kept when EV > 1.
Reproduces the 2026-12-04 measurement: hold-out 2026-11-11..12-03
434 matches, hit 0.606 vs 1/odds 0.551, ROI +9.9% [+1.5, +18.0] before tax,
-3.3% after; dev (in-sample weights) 2026-09-28..11-10 1,030 matches +5.2%.
"""
from __future__ import annotations

import argparse
import sqlite3

import numpy as np
import pandas as pd

FAMS = ["shots_on_target", "cards_points", "corners", "shots", "fouls", "offsides",
        "saves", "throw_ins", "goal_kicks", "tackles", "red_cards", "penalties"]
# family: (a, c, b) - b is the weight of our statistics next to the price
WEIGHTS = {
    "cards_points": (0.064865, 0.992172, 0.327602),
    "corners": (0.003549, 1.040949, 0.116289),
    "fouls": (-0.00047, 0.988094, 0.476645),
    "goal_kicks": (-0.108794, 0.965209, 0.28875),
    "offsides": (-0.020154, 0.989248, 0.077403),
    "penalties": (-0.151479, 0.979705, 0.608894),
    "red_cards": (-0.216973, 0.881434, 0.622359),
    "saves": (0.007195, 1.087417, 0.187311),
    "shots": (0.020586, 1.005833, 0.281662),
    "shots_on_target": (0.031766, 0.923853, 0.151067),
    "tackles": (-0.025998, -0.018865, -0.110045),
    "throw_ins": (-0.142189, 0.575901, -0.026633),
}
TAX = 0.12
HISTORY_FROM = "2026-09-18"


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


def logit(p: np.ndarray) -> np.ndarray:
    q = np.clip(p, 0.02, 0.98)
    return np.log(q / (1 - q))


def rows(db: str, start: str, end: str) -> pd.DataFrame:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    df = pd.read_sql_query(
        "SELECT run_date, sofascore_event_id, competition_id, market, subject, line, direction, "
        "p_central, market_p, outcome, offered_odds FROM sofa_settled_row "
        "WHERE sport='football' AND offered_odds IS NOT NULL AND run_date >= ? AND run_date <= ?",
        con, params=(max(start, HISTORY_FROM), end))
    pm = {m: parse(m) for m in df.market.unique()}
    df["fam"] = df.market.map(lambda m: pm[m][0])
    df["kind"] = df.market.map(lambda m: pm[m][1])
    df = df[df.fam.isin(list(WEIGHTS)) & df.kind.isin(["total", "for"]) & df.market_p.notna()
            & df.p_central.notna() & df.outcome.isin(["WIN", "LOSS"])
            & (df.offered_odds >= 1.5) & (df.offered_odds < 3.0)].copy()
    over = df.direction == "OVER"
    fair = np.where(over, df.market_p, 1 - df.market_p)
    ours = np.where(over, df.p_central, 1 - df.p_central)
    w = np.array([WEIGHTS[f] for f in df.fam])
    p_over = 1 / (1 + np.exp(-(w[:, 0] + w[:, 1] * logit(fair) + w[:, 2] * (logit(ours) - logit(fair)))))
    df["p"] = np.where(over, p_over, 1 - p_over)
    df["ev"] = df.p * df.offered_odds
    df["win"] = (df.outcome == "WIN").astype(float)
    return df


def report(legs: pd.DataFrame, draws: int = 1000, seed: int = 7) -> dict[str, object]:
    o = legs.offered_odds.to_numpy()
    w = legs.win.to_numpy()
    pnl = np.where(w == 1, o - 1, -1.0)
    pnl_tax = np.where(w == 1, (1 - TAX) * o - 1, -1.0)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(legs), size=(draws, len(legs)))   # one leg per match = match bootstrap

    def ci(v: np.ndarray) -> tuple[float, float]:
        m = v[idx].mean(1)
        return (round(float(np.percentile(m, 2.5)) * 100, 1), round(float(np.percentile(m, 97.5)) * 100, 1))

    roi = float(pnl.mean())
    return {"matches": len(legs), "hit": round(float(w.mean()), 3),
            "mean_1_over_odds": round(float((1 / o).mean()), 3),
            "mean_predicted_p": round(float(legs.p.mean()), 3),
            "roi_pct": round(roi * 100, 1), "roi_ci_pct": ci(pnl),
            "roi_after_tax_pct": round(float(pnl_tax.mean()) * 100, 1), "roi_after_tax_ci_pct": ci(pnl_tax),
            # tax is paid once a slip: n independent legs of this ROI each, at the point estimate
            "implied_ako2_after_tax_pct": round(((1 - TAX) * (1 + roi) ** 2 - 1) * 100, 1),
            "implied_ako3_after_tax_pct": round(((1 - TAX) * (1 + roi) ** 3 - 1) * 100, 1)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", required=True)
    ap.add_argument("--to", dest="end", default="2100-01-01")
    ap.add_argument("--db-path", default="data/sofa.db")
    ap.add_argument("--first-matches", type=int, default=0)
    a = ap.parse_args()
    df = rows(a.db_path, a.start, a.end)
    best = df.sort_values("ev", ascending=False).groupby("sofascore_event_id").head(1)
    legs = best[best.ev > 1].sort_values(["run_date", "sofascore_event_id"])
    if a.first_matches:
        legs = legs.head(a.first_matches)
    print({"test": "T-STAT-BLEND-FORWARD", "window": [a.start, a.end], **report(legs)})
    print("by family:", legs.groupby("fam").size().to_dict())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
