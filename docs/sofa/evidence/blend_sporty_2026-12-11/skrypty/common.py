"""Pre-registration and shared helpers - blend of our statistics with the price
in the measured sports (2026-12-11). Written BEFORE any outcome was read.

Design copied from the football rule T-STAT-BLEND-FORWARD
(docs/sofa/evidence/rynki_statystyczne_ligi_2026-12-04/forward_blend.py):

    P(OVER) = logistic(a + c * logit(fair) + b * (logit(ours) - logit(fair)))

fair = de-vigged Superbet price of OVER (proportional, the two sides of the
same key at build time), ours = the model p of OVER SPORT_CONFIDENCE read
(08_refusals_sports.json column `p`; it is per direction, OVER + UNDER = 1,
so P(OVER) is the OVER row's p - never flipped again).

DATA. sofa_settled_row holds football and tennis only (checked 2026-12-11),
so the sports' rows come from runs/sofa/<d>/08_refusals_sports.json (every
priced side with its model p and the build's price; reason null = passed),
graded by the pipeline's own grader bet.sofa.sport_day.grade_legs against
runs/sofa/shadow/<sport>/<date>/settled.json (the result stored by
SHADOW_SETTLE; player lines only where SHADOW_SETTLE graded the same side).
The refusal record exists from run date 2026-10-21.

SPLIT (frozen before outcomes): run dates 2026-10-21..2026-12-04 with a
08_refusals_sports.json = 45 dates. dev = the earliest 27 (60%):
2026-10-21..2026-11-16. hold-out = 2026-11-17..2026-12-04 (18 dates).
2026-12-05 onward is untouched (future forward window).

FAMILIES (OVER / UNDER count markets only; no winner / handicap / 1X2 /
odd-even): see family(). A family gets weights when its dev main lines
>= MIN_DEV_MAIN; thinner families are reported and left out of the rule.
Fit: unpenalised logistic regression (Newton) per family on dev MAIN lines
(per event x market x period x subject, the line whose fair P(OVER) is
nearest 0.5), as b3_blend.py / b4_blend_rule.py did for football.

PRIMARY ENDPOINTS, per sport (basketball = the candidate; hockey + volleyball
= a second, separate family set), evaluated ONCE on the hold-out:
  E1 forecast: log loss and Brier of the blend vs fair alone, every graded
     hold-out pair of a fitted family (one row per pair - OVER and UNDER
     carry the same loss), difference per 1000 pairs with a 95% match
     bootstrap (1000 draws, Poisson weights). Same on main lines (secondary).
  E2 money: one leg per match, odds 1.50-2.99, leg = the largest
     EV = p_blend x odds, kept when EV > 1; ROI before tax, 1000-draw
     bootstrap over legs (= matches), hit vs mean 1/odds, after-tax ROI.
SECONDARY: b per family on dev (CI, 200 match bootstrap draws) and b fitted on
the hold-out (a check, CI); reverse check: weights fitted on the hold-out,
rule applied to dev.
GATE for a forward script: hold-out ROI lower bound > 0 OR the blend's log
loss gain over fair with a CI excluding 0 (basketball).
Variants: one rule per sport set; nothing else is selected after viewing.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

FIRST_DATE = "2026-10-21"
LAST_DATE = "2026-12-04"
DEV_DATES = 27  # of 45 run dates
DEV_END = "2026-11-16"  # last dev run date (asserted by extract.py)
ODDS_LO, ODDS_HI = 1.50, 3.00
MIN_DEV_MAIN = 300
TAX = 0.12
SCR = "data/blend_sporty_2026-12-11/"
SPORT_SETS = {
    "basketball": ("basketball",),
    "hockey_volleyball": ("hockey", "volleyball"),
}

_BB = {
    "total": "total",
    "team_total": "team_total",
    "h1_total": "half_total",
    "h2_total": "half_total",
    "h1_team_total": "half_team_total",
    "h2_team_total": "half_team_total",
    "quarter_total": "quarter_total",
    "quarter_team_total": "quarter_team_total",
}
_HK = {
    "total": "total",
    "team_total": "team_total",
    "period_total": "period_total",
    "period_team_total": "period_team_total",
}
_VB = {
    "points_total": "points_total",
    "set_points_total": "set_points_total",
    "sets_total": "sets_total",
}


def family(sport: str, market: str) -> str | None:
    """The pre-registered family of a market (None = not in the study)."""
    if sport in ("basketball", "hockey") and market.startswith("player_"):
        return market  # each player statistic is its own family
    table = {"basketball": _BB, "hockey": _HK, "volleyball": _VB}.get(sport, {})
    return table.get(market)


def logit(p: np.ndarray) -> np.ndarray:
    q = np.clip(np.asarray(p, dtype=float), 0.02, 0.98)
    return np.log(q / (1 - q))


def fit(fair: np.ndarray, ours: np.ndarray, y: np.ndarray) -> np.ndarray:
    """(a, c, b): logit P(OVER) = a + c lg(fair) + b (lg(ours) - lg(fair))."""
    x0 = logit(fair)
    xm = np.column_stack([np.ones(len(y)), x0, logit(ours) - x0])
    w = np.zeros(3)
    for _ in range(50):
        p = 1 / (1 + np.exp(-xm @ w))
        s = np.linalg.solve(
            (xm * (p * (1 - p))[:, None]).T @ xm + 1e-6 * np.eye(3), xm.T @ (y - p)
        )
        w += s
        if np.abs(s).max() < 1e-9:
            break
    return w


def blend(w: np.ndarray, fair: np.ndarray, ours: np.ndarray) -> np.ndarray:
    x0 = logit(fair)
    return 1 / (
        1 + np.exp(-(w[..., 0] + w[..., 1] * x0 + w[..., 2] * (logit(ours) - x0)))
    )


def main_lines(d: pd.DataFrame) -> pd.DataFrame:
    """One pair per event x market x period x subject: fair P(OVER) nearest 0.5."""
    k = ["sb_eid", "market", "period", "subject"]
    return (
        d.assign(_g=(d.fair - 0.5).abs())
        .sort_values("_g")
        .groupby(k)
        .head(1)
        .drop(columns="_g")
    )


def boot_b(d: pd.DataFrame, draws: int = 200, seed: int = 5) -> tuple[float, float]:
    ev = d.sb_eid.to_numpy()
    u, inv = np.unique(ev, return_inverse=True)
    groups = [np.where(inv == k)[0] for k in range(len(u))]
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(draws):
        idx = np.concatenate([groups[k] for k in rng.integers(0, len(u), len(u))])
        out.append(
            fit(d.fair.to_numpy()[idx], d.ours.to_numpy()[idx], d.y.to_numpy()[idx])[2]
        )
    return float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))


def boot_diff(
    d: pd.DataFrame, col: str, draws: int = 1000, seed: int = 7
) -> tuple[float, float, float]:
    """Mean of `col` per 1000 rows, 95% match (Poisson) bootstrap."""
    g = d.groupby("sb_eid")[col].agg(["sum", "count"])
    rng = np.random.default_rng(seed)
    w = rng.poisson(1.0, size=(draws, len(g)))
    r = (w @ g["sum"].to_numpy()) / np.maximum(w @ g["count"].to_numpy(), 1) * 1000
    return (
        float(g["sum"].sum() / g["count"].sum() * 1000),
        float(np.percentile(r, 2.5)),
        float(np.percentile(r, 97.5)),
    )


def roi_report(
    legs: pd.DataFrame, draws: int = 1000, seed: int = 7
) -> dict[str, object]:
    """forward_blend.report: one leg per match, so a leg bootstrap = a match one."""
    if legs.empty:
        return {"matches": 0}
    o = legs.odds.to_numpy()
    w = legs.win.to_numpy()
    pnl = np.where(w == 1, o - 1, -1.0)
    pnl_tax = np.where(w == 1, (1 - TAX) * o - 1, -1.0)
    idx = np.random.default_rng(seed).integers(0, len(legs), size=(draws, len(legs)))

    def ci(v: np.ndarray) -> tuple[float, float]:
        m = v[idx].mean(1)
        return (
            round(float(np.percentile(m, 2.5)) * 100, 1),
            round(float(np.percentile(m, 97.5)) * 100, 1),
        )

    return {
        "matches": len(legs),
        "hit": round(float(w.mean()), 3),
        "mean_1_over_odds": round(float((1 / o).mean()), 3),
        "mean_pred": round(float(legs.pb.mean()), 3),
        "roi_pct": round(float(pnl.mean()) * 100, 1),
        "roi_ci": ci(pnl),
        "roi_tax_pct": round(float(pnl_tax.mean()) * 100, 1),
        "roi_tax_ci": ci(pnl_tax),
    }


def pick(sides: pd.DataFrame) -> pd.DataFrame:
    """The rule: odds 1.50-2.99, largest EV per match, kept when EV > 1."""
    s = sides[(sides.odds >= ODDS_LO) & (sides.odds < ODDS_HI)]
    best = s.sort_values("ev", ascending=False).groupby("sb_eid").head(1)
    return best[best.ev > 1].sort_values(["run_date", "sb_eid"])
