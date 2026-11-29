#!/usr/bin/env python3
"""Read-only: the "Rynki statystyczne" section (bet.sofa.stat_section) -
its legs against the control group, before and after the 12% tax.

Two modes, the same statistics:

* `history` - settled football rows of `sofa_settled_row` (WIN / LOSS) at
  1.60-2.60 in the section's families (stat_section.family): the section's
  rule (p_central - 1/odds > 0.05) against the control (p_central <= 1/odds),
  split at --split (dev before, hold-out from it), per family as well. This
  is the pre-registration measurement (2026-11-29). Settled rows carry no
  refusal reason and no start clock: a row's odds are the sheet's last
  pre-match price. `--csv` reads an extract instead of the database (the
  full scan of a 60 GB file takes minutes): columns run_date,
  sofascore_event_id, market, p_central, offered_odds, outcome.
* `forward` - T-STAT-SECTION-FORWARD: every runs/sofa/<d>/stat_section.json
  from --from, each row graded by its key in sofa_settled_row (the first
  snapshot's odds and p, never a later price); rows ungraded / refunded are
  out. The judged population is the section legs of the first
  --first-matches matches in kickoff order (the control: rows of the
  same days with the same rule except p <= 1/odds).

Reported per group: legs, matches, hit - 1/odds and ROI before the tax with
a match-bootstrap 95% interval, ROI after the tax (0.88 x odds on a win);
and the paired section minus control difference of (hit - 1/odds) from one
bootstrap that resamples matches once for both groups.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_stat_section.py \\
        history [--csv <extract>] [--split 2026-11-10]
    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_stat_section.py \\
        forward --from 2026-11-30 [--first-matches 150]

Exit 0; 2 when the database / extract cannot be read.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO), str(_REPO / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa import stat_section as ss  # noqa: E402

TAX = ss.TAX
Row = dict[str, Any]


def _row(run_date: str, eid: Any, market: str, p: float, odds: float,
         win: bool, **extra: Any) -> Row:
    return {"run_date": run_date, "event": int(eid), "market": market,
            "family": ss.family(market), "p": p, "odds": odds, "win": win,
            "group": ss.group_of(odds, p, market), **extra}


def history_rows(db: str | None, extract: str | None) -> list[Row]:
    out: list[Row] = []
    if extract:
        with open(extract, encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r["outcome"] not in ("WIN", "LOSS") or not r["offered_odds"]:
                    continue
                out.append(_row(r["run_date"], r["sofascore_event_id"], r["market"],
                                float(r["p_central"]), float(r["offered_odds"]),
                                r["outcome"] == "WIN"))
        return [x for x in out if x["group"] is not None]
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        cur = con.execute(
            "SELECT run_date, sofascore_event_id, market, p_central, offered_odds, "
            "outcome FROM sofa_settled_row WHERE sport = 'football' AND "
            "offered_odds BETWEEN ? AND ? AND outcome IN ('WIN', 'LOSS')",
            (ss.MIN_ODDS, ss.MAX_ODDS))
        for d, eid, m, p, o, oc in cur:
            out.append(_row(d, eid, m, float(p), float(o), oc == "WIN"))
    finally:
        con.close()
    return [x for x in out if x["group"] is not None]


def forward_rows(runs: Path, db: str, start: str, end: str | None) -> list[Row]:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    out: list[Row] = []
    try:
        for day_dir in sorted(p for p in runs.iterdir() if p.is_dir()):
            day = day_dir.name
            if day < start or (end and day > end):
                continue
            doc = ss.load(day_dir)
            for r in (doc or {}).get("rows") or []:
                got = con.execute(
                    "SELECT outcome FROM sofa_settled_row WHERE sofascore_event_id = ? "
                    "AND market = ? AND subject = ? AND line = ? AND direction = ?",
                    (int(r["sofascore_event_id"]), r["market"], r.get("subject") or "",
                     float(r["line"]) if r.get("line") is not None else 0.0,
                     r["direction"])).fetchone()
                if got is None or got[0] not in ("WIN", "LOSS"):
                    continue
                out.append(_row(day, r["sofascore_event_id"], r["market"],
                                float(r["p"]), float(r["odds"]), got[0] == "WIN",
                                kickoff=str(r.get("kickoff_utc") or ""),
                                confidence=r.get("confidence")))
    finally:
        con.close()
    return out


def first_matches(rows: list[Row], n: int) -> list[Row]:
    """Rows of the first `n` section matches in kickoff order (the control
    kept for the same matches' days)."""
    order: list[int] = []
    for r in sorted((x for x in rows if x["group"] == "section"),
                    key=lambda x: (x.get("kickoff", ""), x["event"])):
        if r["event"] not in order:
            order.append(r["event"])
    keep = set(order[:n])
    days = {r["run_date"] for r in rows if r["event"] in keep}
    return [r for r in rows if (r["group"] == "section" and r["event"] in keep)
            or (r["group"] == "control" and r["run_date"] in days)]


def _sums(rows: list[Row]) -> dict[int, list[float]]:
    """event -> [n, hit - 1/odds, return before tax, return after tax]."""
    by: dict[int, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
    for r in rows:
        s = by[r["event"]]
        s[0] += 1
        s[1] += (1.0 if r["win"] else 0.0) - 1.0 / r["odds"]
        s[2] += (r["odds"] - 1.0) if r["win"] else -1.0
        s[3] += ((1.0 - TAX) * r["odds"] - 1.0) if r["win"] else -1.0
    return by


def summary(rows: list[Row], draws: int = 1000, seed: int = 7) -> dict[str, Any]:
    by = _sums(rows)
    events = list(by)
    if not events:
        return {"legs": 0, "matches": 0}
    tot = [sum(by[e][i] for e in events) for i in range(4)]
    rng = random.Random(seed)
    hm, roi = [], []
    for _ in range(draws):
        pick = [events[rng.randrange(len(events))] for _ in events]
        n = sum(by[e][0] for e in pick)
        hm.append(sum(by[e][1] for e in pick) / n)
        roi.append(sum(by[e][2] for e in pick) / n)
    hm.sort()
    roi.sort()
    lo, hi = int(0.025 * draws), int(0.975 * draws) - 1
    return {"legs": int(tot[0]), "matches": len(events),
            "hit_minus_price_pp": round(100 * tot[1] / tot[0], 2),
            "hit_minus_price_ci_pp": [round(100 * hm[lo], 2), round(100 * hm[hi], 2)],
            "roi_pct": round(100 * tot[2] / tot[0], 2),
            "roi_ci_pct": [round(100 * roi[lo], 2), round(100 * roi[hi], 2)],
            "roi_after_tax_pct": round(100 * tot[3] / tot[0], 2)}


def paired(section: list[Row], control: list[Row], draws: int = 1000,
           seed: int = 11) -> dict[str, Any]:
    """Section minus control (hit - 1/odds), matches resampled once a draw."""
    a, b = _sums(section), _sums(control)
    events = sorted(set(a) | set(b))
    if not a or not b:
        return {}

    def diff(pick: list[int]) -> float | None:
        na = sum(a[e][0] for e in pick if e in a)
        nb = sum(b[e][0] for e in pick if e in b)
        if not na or not nb:
            return None
        return (sum(a[e][1] for e in pick if e in a) / na
                - sum(b[e][1] for e in pick if e in b) / nb)

    rng = random.Random(seed)
    got = [d for _ in range(draws)
           if (d := diff([events[rng.randrange(len(events))] for _ in events]))
           is not None]
    got.sort()
    point = diff(events)
    return {"diff_pp": None if point is None else round(100 * point, 2),
            "ci_pp": [round(100 * got[int(0.025 * len(got))], 2),
                      round(100 * got[int(0.975 * len(got)) - 1], 2)]}


def report(rows: list[Row]) -> dict[str, Any]:
    sec = [r for r in rows if r["group"] == "section"]
    ctl = [r for r in rows if r["group"] == "control"]
    out: dict[str, Any] = {"section": summary(sec), "control": summary(ctl),
                           "section_minus_control": paired(sec, ctl), "families": {}}
    for fam in ss.FAMILIES:
        out["families"][fam] = {
            "section": summary([r for r in sec if r["family"] == fam], 300),
            "control": summary([r for r in ctl if r["family"] == fam], 300)}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    h = sub.add_parser("history")
    h.add_argument("--csv", default=None)
    h.add_argument("--split", default="2026-11-10")
    f = sub.add_parser("forward")
    f.add_argument("--from", dest="start", required=True)
    f.add_argument("--to", dest="end", default=None)
    f.add_argument("--first-matches", type=int, default=0)
    f.add_argument("--runs-dir", default=os.environ.get("SOFA_RUNS_DIR", "runs/sofa"))
    ap.add_argument("--db-path", default=os.environ.get("SOFA_DB_PATH", "data/sofa.db"))
    args = ap.parse_args(argv)
    try:
        if args.mode == "history":
            rows = history_rows(args.db_path, args.csv)
            out = {"mode": "history", "rule": ss.RULE,
                   "all": report(rows),
                   "dev": report([r for r in rows if r["run_date"] < args.split]),
                   "holdout": report([r for r in rows if r["run_date"] >= args.split]),
                   "window": [min((r["run_date"] for r in rows), default=None),
                              max((r["run_date"] for r in rows), default=None)],
                   "split": args.split}
        else:
            rows = forward_rows(Path(args.runs_dir), args.db_path, args.start, args.end)
            if args.first_matches > 0:
                rows = first_matches(rows, args.first_matches)
            sec = [r for r in rows if r["group"] == "section"]
            out = {"mode": "forward", "test": "T-STAT-SECTION-FORWARD",
                   "rule": ss.RULE, **report(rows),
                   "section_confidence_above_price": summary(
                       [r for r in sec if r.get("confidence") is not None
                        and float(r["confidence"]) > 1.0 / r["odds"]], 300)}
    except (OSError, sqlite3.Error, KeyError, ValueError) as exc:
        print(f"measure_stat_section: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
