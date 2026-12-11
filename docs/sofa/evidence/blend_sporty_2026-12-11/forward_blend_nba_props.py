#!/usr/bin/env python3
"""T-BB-PROP-BLEND-FORWARD - frozen evaluation (registered 2026-12-11).

PAPER forward test: nothing prints, no analyst read, no change in src/.
Reads runs/sofa/<d>/08_refusals_sports_prestart.json when the day has it, else
runs/sofa/<d>/08_refusals_sports.json, and the shadow settled.json files
read-only; writes nothing:

    PYTHONPATH=src:. .venv/bin/python \
        docs/sofa/evidence/blend_sporty_2026-12-11/forward_blend_nba_props.py \
        --from 2026-12-12 [--to YYYY-MM-DD] [--first-matches 150] [--counts-only]

Population: every basketball player-prop OVER / UNDER pair (the 19 families of
WEIGHTS, any competition - about two thirds of the matches are NBA) priced in a
day's SPORT_CONFIDENCE with the model p and both sides' Superbet odds, graded
WIN / LOSS by the pipeline's own grader bet.sofa.sport_day.grade_legs against
runs/sofa/shadow/basketball/<d>/settled.json (as extract.py of the
2026-12-11 study did). A match counts once, from the first run date it is in;
a match already in the run date before --from, or kicking off before --from
00:00Z, is out. fair = proportionally de-vigged OVER price, ours = model p of
OVER (the row's p; OVER + UNDER = 1).

Source (amended 2026-12-11, before any forward data existed): the day's
pre-start record 08_refusals_sports_prestart.json (bet.sofa.priced_rows
.record_prestart - per row the last version a build took before the event's
start, with its own build clock `taken_at_utc`) when present, else the day's
last 08_refusals_sports.json (a build after a start leaves that event's rows
without p). "Already in an earlier run date" reads both files' events. The
output names the file each run date used.

Rule (frozen; weights fitted 2026-12-11 by skrypty/fit_nba_props.py on ALL
pairs of run dates 2026-10-21..2026-12-04, variant B = every line of the
family; c fixed at 1 where its 95% match-bootstrap interval left [0.5, 2.0];
never refitted):
    P(OVER) = logistic(a + c * logit(fair) + b * (logit(ours) - logit(fair)))
logit clipped at 0.02 / 0.98 as in the study.

Matches are ordered by kickoff; --first-matches N keeps the first N matches with
at least one graded pair (0 = all). Evaluate only when `pending_before_cutoff`
is 0 (otherwise a later match would stand in for an unsettled earlier one).

PRIMARY (statistics first): log loss of the blend vs fair alone on every
graded pair of those matches, gain per 1000 pairs, 95% match (Poisson)
bootstrap, 1000 draws. PASSED when the lower bound > 0 at the required n;
STOPPED_FUTILE at the half look when the upper bound < 0.
SECONDARY (reported, never the verdict): per match the single side with the
largest EV = p_blend x odds, odds 1.50-2.99, kept when EV > 1; hit vs 1/odds,
ROI before tax (leg = match bootstrap), after tax 0.88 x (1 + ROI) - 1, implied
AKO-2 0.88 x (1 + ROI)^2 - 1; OVER / UNDER split and ROI of each (descriptive).
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True  # writes nothing into the repo

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
from collections import Counter  # noqa: E402
from datetime import date, timedelta  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from bet.sofa import priced_rows as pr  # noqa: E402
from bet.sofa import sport_day as sd  # noqa: E402

TEST_ID = "T-BB-PROP-BLEND-FORWARD"
REGISTERED_ON = "2026-12-11"
RUNS = "runs/sofa"
SPORT = "basketball"
# family: (a, c, b) - b is the weight of our model p beyond the de-vigged price
# --- weight block (sha256 of json.dumps(WEIGHTS, sort_keys=True)) ---
WEIGHTS: dict[str, tuple[float, float, float]] = {
    "player_assists": (-0.004574, 1.213813, 0.302985),
    "player_blocks": (-0.234271, 1.07255, 0.578975),
    "player_fg_attempts": (-0.004555, 1.0, 0.178937),
    "player_fg_made": (-0.018758, 0.834709, 0.143523),
    "player_fouls": (-0.130662, 1.070902, 0.305082),
    "player_ft_attempts": (-0.185419, 1.353182, 0.070666),
    "player_ft_made": (-0.153807, 1.24626, 0.091455),
    "player_points": (-0.077349, 1.0, 0.220407),
    "player_pts_ast": (-0.083558, 1.0, 0.111225),
    "player_pts_reb": (-0.074697, 1.0, 0.206898),
    "player_pts_reb_ast": (-0.105411, 1.0, -1.4e-05),
    "player_reb_ast": (-0.063634, 1.0, 0.144532),
    "player_rebounds": (-0.052372, 1.124924, 0.241457),
    "player_steals": (-0.071458, 1.268178, 0.602254),
    "player_threes": (0.007429, 1.001124, 0.367421),
    "player_threes_attempts": (0.04941, 1.117534, 0.233863),
    "player_turnovers": (0.042225, 1.100425, 0.187624),
    "player_twos_attempts": (-0.138494, 1.037532, 0.155788),
    "player_twos_made": (-0.051928, 0.78805, 0.07189),
}
# --- end of weight block ---
ODDS_LO, ODDS_HI = 1.50, 3.00
TAX = 0.12
DRAWS = 1000
SEED = 7


def weights_sha() -> str:
    return hashlib.sha256(json.dumps(WEIGHTS, sort_keys=True).encode()).hexdigest()


def logit(p: np.ndarray) -> np.ndarray:
    q = np.clip(np.asarray(p, dtype=float), 0.02, 0.98)
    return np.asarray(np.log(q / (1 - q)))


def ll(p: np.ndarray, y: np.ndarray) -> np.ndarray:
    q = np.clip(p, 1e-6, 1 - 1e-6)
    return np.asarray(-(y * np.log(q) + (1 - y) * np.log(1 - q)))


def shift(d: str, k: int) -> str:
    return (date.fromisoformat(d) + timedelta(days=k)).isoformat()


# the pre-start record first (amended 2026-12-11), else the last build's file
SOURCES = (pr.PRESTART_SPORTS_FILE, pr.SPORTS_FILE)


def run_dates(start: str, end: str) -> list[str]:
    out = sorted(
        {p.parent.name for name in SOURCES for p in Path(RUNS).glob(f"20*/{name}")}
    )
    return [d for d in out if len(d) == 10 and start <= d <= end]


def source_of(d: str) -> Path | None:
    """The file a run date is read from: the pre-start record when present."""
    for name in SOURCES:
        path = Path(f"{RUNS}/{d}/{name}")
        if path.exists():
            return path
    return None


def _read(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    doc: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    cols = doc["columns"]
    rows = [dict(zip(cols, r, strict=True)) for r in doc["rows"]]
    return doc, rows


def load_day(d: str) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    path = source_of(d)
    return None if path is None else _read(path)


def event_ids(d: str) -> set[str]:
    """Every basketball event of run date `d` in either file."""
    out: set[str] = set()
    for name in SOURCES:
        path = Path(f"{RUNS}/{d}/{name}")
        if not path.exists():
            continue
        out |= {
            str(e.get("superbet_event_id"))
            for e in _read(path)[0]["events"]
            if e.get("sport") == SPORT and e.get("superbet_event_id")
        }
    return out


def extract(start: str, end: str) -> tuple[pd.DataFrame, pd.DataFrame, Counter[str]]:
    """Graded pairs and the pending ones, every match from its first run date."""
    seen = event_ids(shift(start, -1))
    pairs: list[dict[str, Any]] = []
    pend: list[dict[str, Any]] = []
    cnt: Counter[str] = Counter()
    for d in run_dates(start, end):
        day = load_day(d)
        assert day is not None
        doc, rows = day
        evs = doc["events"]
        built = str(doc.get("created_at_utc") or "")
        groups: dict[tuple[Any, ...], dict[str, dict[str, Any]]] = {}
        for r in rows:
            e = evs[r["event"]]
            if (
                e.get("sport") != SPORT
                or r["market"] not in WEIGHTS
                or r["direction"] not in ("OVER", "UNDER")
            ):
                continue
            if r["p"] is None or not r["odds"] or r["line"] is None:
                cnt["side_no_p_or_odds"] += 1
                continue
            key = (
                r["event"],
                r["market"],
                int(r["market_id"]),
                int(r["period"] or 0),
                str(r["subject"] or ""),
                round(float(r["line"]), 2),
            )
            groups.setdefault(key, {})[r["direction"]] = r
        items = [(k, g) for k, g in groups.items() if set(g) == {"OVER", "UNDER"}]
        cnt["unpaired"] += len(groups) - len(items)
        st = sd.settled_for(RUNS, SPORT, {shift(d, -1), d, shift(d, 1)})
        legs: list[dict[str, Any]] = []
        meta: list[tuple[tuple[Any, ...], dict[str, dict[str, Any]], str]] = []
        day_events: set[str] = set()
        for key, g in items:
            e = evs[key[0]]
            sb = str(e.get("superbet_event_id") or "")
            if not sb or sb in seen:
                cnt["pair_event_seen_earlier"] += 1
                continue
            if str(e.get("kickoff_utc") or "") < f"{start}T00:00:00Z":
                cnt["pair_kickoff_before_from"] += 1
                continue
            day_events.add(sb)
            src = next(
                (
                    x
                    for x in (d, shift(d, 1), shift(d, -1))
                    if sb in ((st.get(x) or {}).get("events") or {})
                ),
                None,
            )
            if src is None:
                pend.append(
                    {
                        "sb_eid": sb,
                        "kickoff": e["kickoff_utc"],
                        "why": "NO_SETTLED_RECORD",
                    }
                )
                continue
            rec = st[src]["events"][sb]  # type: ignore[index]
            if (
                rec.get("sofascore_event_id") is not None
                and e.get("sofascore_event_id") is not None
                and int(rec["sofascore_event_id"]) != int(e["sofascore_event_id"])
            ):
                cnt["pair_id_changed"] += 1
                continue
            for side in ("OVER", "UNDER"):
                r = g[side]
                legs.append(
                    {
                        "superbet_event_id": sb,
                        "market_id": key[2],
                        "family": key[1],
                        "period": key[3],
                        "subject": key[4],
                        "line": float(r["line"]),
                        "side": side,
                        "odds": float(r["odds"]),
                        "kickoff_utc": e["kickoff_utc"],
                        "source_date": src,
                        # the pre-start record's own clock of the row
                        "price_fetched_at_utc": str(r.get("taken_at_utc") or built)
                        or None,
                    }
                )
            meta.append((key, g, src))
        graded = sd.grade_legs({"sport": SPORT, "date": d, "legs": legs}, st)
        for i, (key, g, _src) in enumerate(meta):
            e = evs[key[0]]
            o_over, o_under = graded[2 * i]["outcome"], graded[2 * i + 1]["outcome"]
            if str(o_over).startswith("PENDING"):
                pend.append(
                    {
                        "sb_eid": str(e["superbet_event_id"]),
                        "kickoff": e["kickoff_utc"],
                        "why": str(o_over),
                    }
                )
                continue
            if o_over not in ("WIN", "LOSS"):
                cnt[f"pair_outcome:{o_over}"] += 1
                continue
            if {o_over, o_under} != {"WIN", "LOSS"}:
                cnt["pair_sides_disagree"] += 1
                continue
            ro, ru = g["OVER"], g["UNDER"]
            io, iu = 1 / float(ro["odds"]), 1 / float(ru["odds"])
            pairs.append(
                {
                    "run_date": d,
                    "sb_eid": str(e["superbet_event_id"]),
                    "kickoff": e["kickoff_utc"],
                    "competition": e.get("competition"),
                    "fam": key[1],
                    "subject": key[4],
                    "line": key[5],
                    "odds_over": float(ro["odds"]),
                    "odds_under": float(ru["odds"]),
                    "fair": io / (io + iu),
                    "ours": float(ro["p"]),
                    "y": 1.0 if o_over == "WIN" else 0.0,
                }
            )
        seen |= day_events
    cols = [
        "run_date",
        "sb_eid",
        "kickoff",
        "competition",
        "fam",
        "subject",
        "line",
        "odds_over",
        "odds_under",
        "fair",
        "ours",
        "y",
    ]
    return (
        pd.DataFrame(pairs, columns=cols),
        pd.DataFrame(pend, columns=["sb_eid", "kickoff", "why"]),
        cnt,
    )


def blend(d: pd.DataFrame) -> np.ndarray:
    w = np.array([WEIGHTS[f] for f in d.fam]).reshape(-1, 3)
    x0 = logit(d.fair.to_numpy())
    z = w[:, 0] + w[:, 1] * x0 + w[:, 2] * (logit(d.ours.to_numpy()) - x0)
    return np.asarray(1 / (1 + np.exp(-z)))


def picks(d: pd.DataFrame) -> pd.DataFrame:
    """One side per match: the largest EV = p_blend x odds, odds 1.50-2.99, EV > 1."""
    o = d.assign(direction="OVER", odds=d.odds_over, pb=d.pb_over, win=d.y)
    u = d.assign(direction="UNDER", odds=d.odds_under, pb=1 - d.pb_over, win=1 - d.y)
    s = pd.concat([o, u], ignore_index=True)
    s["ev"] = s.pb * s.odds
    s = s[(s.odds >= ODDS_LO) & (s.odds < ODDS_HI)]
    best = (
        s.sort_values(["ev", "sb_eid"], ascending=[False, True])
        .groupby("sb_eid")
        .head(1)
    )
    return best[best.ev > 1].sort_values(["kickoff", "sb_eid"])


def boot_gain(d: pd.DataFrame, col: str) -> tuple[float, float, float]:
    """Mean of `col` per 1000 pairs, 95% match (Poisson) bootstrap."""
    g = d.groupby("sb_eid")[col].agg(["sum", "count"])
    w = np.random.default_rng(SEED).poisson(1.0, size=(DRAWS, len(g)))
    r = (w @ g["sum"].to_numpy()) / np.maximum(w @ g["count"].to_numpy(), 1) * 1000
    return (
        float(g["sum"].sum() / g["count"].sum() * 1000),
        float(np.percentile(r, 2.5)),
        float(np.percentile(r, 97.5)),
    )


def roi(legs: pd.DataFrame) -> dict[str, object]:
    if legs.empty:
        return {"picks": 0}
    o = legs.odds.to_numpy()
    w = legs.win.to_numpy()
    pnl = np.where(w == 1, o - 1, -1.0)
    idx = np.random.default_rng(SEED).integers(0, len(legs), size=(DRAWS, len(legs)))
    m = pnl[idx].mean(1)
    r = float(pnl.mean())
    lo, hi = float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))

    def pct(x: float) -> float:
        return round(x * 100, 1)

    return {
        "picks": len(legs),
        "hit": round(float(w.mean()), 3),
        "mean_1_over_odds": round(float((1 / o).mean()), 3),
        "mean_p_blend": round(float(legs.pb.mean()), 3),
        "roi_pct": pct(r),
        "roi_ci_pct": (pct(lo), pct(hi)),
        "roi_after_tax_pct": pct((1 - TAX) * (1 + r) - 1),
        "roi_after_tax_ci_pct": (
            pct((1 - TAX) * (1 + lo) - 1),
            pct((1 - TAX) * (1 + hi) - 1),
        ),
        "implied_ako2_after_tax_pct": pct((1 - TAX) * (1 + r) ** 2 - 1),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", required=True)
    ap.add_argument("--to", dest="end", default="2100-01-01")
    ap.add_argument("--first-matches", type=int, default=0)
    ap.add_argument(
        "--counts-only",
        action="store_true",
        help="matches / pairs / picks only, no outcome-based number",
    )
    a = ap.parse_args()
    if a.start <= REGISTERED_ON and not a.counts_only:
        print(
            f"refused: data from or before the registration day {REGISTERED_ON} "
            "is not forward data (use --counts-only for a sanity count)"
        )
        return 2
    df, pend, cnt = extract(a.start, a.end)
    order = (
        df.groupby("sb_eid")
        .kickoff.min()
        .reset_index()
        .sort_values(["kickoff", "sb_eid"])
        .reset_index(drop=True)
    )
    if a.first_matches:
        order_kept = order.head(a.first_matches)
        pend_m = (
            pend[pend.kickoff <= order_kept.kickoff.max()] if len(order_kept) else pend
        )
    else:
        order_kept, pend_m = order, pend
    d = df[df.sb_eid.isin(set(order_kept.sb_eid))].copy()
    d["pb_over"] = blend(d) if len(d) else np.array([])
    legs = picks(d) if len(d) else d
    head = {
        "test": TEST_ID,
        "weights_sha256": weights_sha(),
        "window": [a.start, a.end],
        "run_dates": d.run_date.nunique(),
        "matches": int(d.sb_eid.nunique()),
        "pairs": len(d),
        "picks": len(legs),
        "matches_available": len(order),
        "pending_matches_total": int(pend.sb_eid.nunique()),
        "pending_before_cutoff": int(pend_m.sb_eid.nunique()),
    }
    print(head)
    print("matches per run date:", d.groupby("run_date").sb_eid.nunique().to_dict())
    print(
        "source per run date:",
        {x: p.name for x in run_dates(a.start, a.end) if (p := source_of(x))},
    )
    print("excluded:", dict(sorted(cnt.items())))
    if a.counts_only or d.empty:
        return 0
    y = d.y.to_numpy()
    d["dll"] = ll(d.fair.to_numpy(), y) - ll(d.pb_over.to_numpy(), y)
    d["dbr"] = (d.fair - d.y) ** 2 - (d.pb_over - d.y) ** 2
    g, lo, hi = boot_gain(d, "dll")
    b, blo, bhi = boot_gain(d, "dbr")
    print(
        f"PRIMARY log-loss gain of the blend over the price per 1000 pairs: {g:+.2f} "
        f"[{lo:+.2f}, {hi:+.2f}]  (LL price {ll(d.fair.to_numpy(), y).mean():.4f}, "
        f"blend {ll(d.pb_over.to_numpy(), y).mean():.4f}; {len(d)} pairs, "
        f"{d.sb_eid.nunique()} matches)"
    )
    print(
        f"  Brier gain per 1000 pairs (descriptive): {b:+.3f} [{blo:+.3f}, {bhi:+.3f}]"
    )
    print(
        "  by family, gain per 1000 (descriptive):",
        {
            f: (len(x), round(float(x.dll.mean() * 1000), 2))
            for f, x in d.groupby("fam")
        },
    )
    print("SECONDARY selection rule (reported, never the verdict):", roi(legs))
    print("  OVER / UNDER picks:", legs.direction.value_counts().to_dict())
    for side in ("UNDER", "OVER"):
        print(f"  {side} picks only (descriptive):", roi(legs[legs.direction == side]))
    print("  picks by family:", legs.fam.value_counts().to_dict())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
