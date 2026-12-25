#!/usr/bin/env python3
"""Tennis "1. set - 1X2 po N gemach": the point model's forecast of who leads
sets 1 / 2 after 2 / 4 / 6 games against Sofascore's point-by-point - curves on
the history, then Superbet's recorded prices.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_tennis_after_games.py \\
        --out-dir <dir> [--workers 8] [--curves-out f] [--lines-out f]

  forecasts  tennis_point_model.walk_forward over load_point_history (cached
             in --out-dir): each wanted match from the beliefs before it;
  history    matches --from .. --before with a point-by-point: every market
             and selection priced (tennis_after_games.lead_probabilities) and
             graded (.set_lead) -> curves per market|OVER, women's apart;
  lines      recorded Superbet prices from --before on (last before the
             start) whose match has a point-by-point in the cache.

A match whose point-by-point does not reproduce the set score is left out and
counted. Read-only on the database; no network. Intervals: match bootstrap.
"""

from __future__ import annotations

import argparse
import gzip
import json
import pickle
import sqlite3
import sys
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO), str(_REPO / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa import tennis_after_games as tag  # noqa: E402
from bet.sofa import tennis_point_sheet as tps  # noqa: E402
from bet.sofa import unmapped_prices  # noqa: E402
from bet.sofa.atomic import write_atomic  # noqa: E402
from bet.sofa.confidence import CLASS_TENNIS_WOMEN  # noqa: E402
from bet.sofa.tennis_point_model import (  # noqa: E402
    MatchForecast,
    PointMatch,
    load_point_history,
    walk_forward,
)
from scripts.sofa.measure_corner_combos import (  # noqa: E402
    curves,
    table,
    ts_of,
    value_of,
)

Row = tuple[str, str, float, int]


def price(job: tuple[int, MatchForecast]) -> dict[int, tuple[float, float, float]]:
    eid, f = job
    return {n: tag.lead_probabilities(f, n, tps.seed_of(eid)) for n in tag.AFTER}


def grade_chunk(
    job: tuple[str, list[tuple[int, tuple[tuple[int, int], ...]]]],
) -> tuple[dict[int, dict[str, int]], Counter[str]]:
    """{event: {market: lead}} of one chunk of events with a cached payload."""
    db, events = job
    sets_of = dict(events)
    out: dict[int, dict[str, int]] = {}
    why: Counter[str] = Counter()
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        for eid, raw in con.execute(
            "SELECT sofascore_event_id, payload_json FROM sofa_event_extra WHERE "
            "kind = 'point_by_point' AND sofascore_event_id IN "
            f"({','.join('?' * len(events))})",
            [e for e, _ in events],
        ):
            doc = json.loads(raw)
            if not doc:
                why["EMPTY_PAYLOAD"] += 1
                continue
            sets, got = sets_of[eid], {}
            for set_no in tag.SETS:
                if len(sets) < set_no:
                    continue
                for n in tag.AFTER:
                    lead = tag.set_lead(doc, set_no, n, sets[set_no - 1])
                    if isinstance(lead, str):
                        why[lead] += 1
                    else:
                        got[tag.market_of(set_no, n)] = lead
            if got:
                out[int(eid)] = got
    finally:
        con.close()
    return out, why


def day_lines(job: tuple[str, str]) -> list[dict[str, Any]]:
    run_dir = Path(job[0]) / job[1]
    try:
        fixtures = {
            int(f["sofascore_event_id"]): f
            for f in json.loads(
                (run_dir / "02_fixtures.json").read_text(encoding="utf-8")
            )
            if f.get("sport") == "tennis"
        }
        board = {
            str(b["superbet_event_id"]): (
                str(b.get("side_a") or ""),
                str(b.get("side_b") or ""),
            )
            for b in json.loads((run_dir / "01_board.json").read_text(encoding="utf-8"))
        }
    except OSError:
        return []
    best: dict[tuple[int, str, str], dict[str, Any]] = {}
    for path in unmapped_prices.files(run_dir):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                if "gemach" not in line:
                    continue
                d = json.loads(line)
                fx, names = (
                    fixtures.get(d.get("sofascore_event_id")),
                    board.get(str(d.get("superbet_event_id"))),
                )
                if fx is None or names is None:
                    continue
                got = tag.classify(d.get("marketName"), d.get("name"), names)
                clocks = [
                    str(c)
                    for c in (fx.get("kickoff_utc"), fx.get("superbet_kickoff_utc"))
                    if c
                ]
                at, odds = str(d.get("fetched_at_utc") or ""), d.get("price")
                if (
                    got is None
                    or not clocks
                    or at >= min(clocks)
                    or d.get("offerStateId") == 2
                    or d.get("status") not in (None, "active")
                    or not isinstance(odds, int | float)
                    or odds <= 1
                ):
                    continue
                who = 0 if got[1] == tag.DRAW else 1 if got[1] == names[0] else -1
                eid = int(d["sofascore_event_id"])
                key = (eid, got[0], str(who))
                if key not in best or best[key]["at"] <= at:
                    best[key] = {
                        "day": job[1],
                        "eid": eid,
                        "market": got[0],
                        "who": who,
                        "odds": float(odds),
                        "at": at,
                        "names": names,
                        "home_name": fx.get("home_name"),
                        "away_name": fx.get("away_name"),
                    }
    return list(best.values())


def chunks(items: Sequence[Any], n: int) -> list[Sequence[Any]]:
    return [items[i : i + n] for i in range(0, len(items), n)]


def _cached(path: Path, make: Any) -> Any:
    if path.exists():
        return pickle.loads(path.read_bytes())
    got = make()
    path.write_bytes(pickle.dumps(got, protocol=pickle.HIGHEST_PROTOCOL))
    return got


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--db", default=str(_REPO / "data" / "sofa.db"))
    ap.add_argument("--runs-dir", default=str(_REPO / "runs" / "sofa"))
    ap.add_argument("--from", dest="since", default="2025-12-01")
    ap.add_argument("--before", default="2026-10-14")
    ap.add_argument("--to", default="2026-12-24")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--curves-out")
    ap.add_argument("--lines-out")
    args = ap.parse_args()
    out = Path(args.out_dir)
    history: list[PointMatch] = _cached(
        out / "tennis_history.pkl", lambda: load_point_history(args.db)
    )
    by_id = {
        m.event_id: m for m in history if m.ts >= ts_of(args.since) and m.completed
    }
    print(f"history {len(history)} matches, {len(by_id)} completed from {args.since}")
    days = [
        d.name
        for d in sorted(Path(args.runs_dir).glob("20??-??-??"))
        if args.before <= d.name <= args.to and (d / "unmapped_prices").is_dir()
    ]

    def read_lines() -> list[dict[str, Any]]:
        with ProcessPoolExecutor(args.workers) as ex:
            return [
                r
                for rows in ex.map(day_lines, [(args.runs_dir, d) for d in days])
                for r in rows
            ]

    lines = _cached(out / "tennis_lines.pkl", read_lines)
    with ProcessPoolExecutor(args.workers) as ex:
        graded: dict[int, dict[str, int]] = {}
        why: Counter[str] = Counter()
        jobs = [
            (args.db, [(e, by_id[e].sets) for e in c])
            for c in chunks(sorted(by_id), 500)
        ]
        for got, w in ex.map(grade_chunk, jobs):
            graded.update(got)
            why += w
        print(f"graded {len(graded)} matches; not graded: {dict(why)}")
        fc_path = out / "tennis_forecasts.pkl"
        forecasts = _cached(
            fc_path,
            lambda: walk_forward(
                history, set(by_id), tps.point_model(decider_by_round=True)
            ),
        )
        ids = [e for e in graded if e in forecasts]
        probs = dict(
            zip(
                ids,
                ex.map(price, [(e, forecasts[e]) for e in ids], chunksize=200),
                strict=True,
            )
        )
    cut = ts_of(args.before)
    rows: list[Row] = []
    women: list[Row] = []
    for e in ids:
        if by_id[e].ts >= cut:
            continue
        for market, lead in graded[e].items():
            _, n = tag.key_of(market) or (0, 0)
            for who, p in zip((1, 0, -1), probs[e][n], strict=True):
                row = (market, str(who), p, int(who == lead))
                (women if by_id[e].female else rows).append(row)
    doc = curves((m, p, y) for m, _, p, y in rows)
    doc["by_class"] = {CLASS_TENNIS_WOMEN: curves((m, p, y) for m, _, p, y in women)}
    print(f"history rows men {len(rows)} women {len(women)}")
    for name, sec in (("men", doc), ("women", doc["by_class"][CLASS_TENNIS_WOMEN])):
        for key, c in sec["by_market_direction"].items():
            print(
                name,
                key,
                {
                    b[:5]: (v["realised"], v["realised_lo95"], v["n"])
                    for b, v in c.items()
                    if float(b[:5]) >= 0.6
                },
            )
    priced = []
    count: Counter[str] = Counter()
    for r in lines:
        e = r["eid"]
        if e not in by_id or r["market"] not in graded.get(e, {}) or e not in probs:
            count["no_grade_or_forecast"] += 1
            continue
        # RESOLVE keeps Superbet's side order: names[0] is the home player
        n = (tag.key_of(r["market"]) or (0, 0))[1]
        p = dict(zip((1, 0, -1), probs[e][n], strict=True))[r["who"]]
        klass = CLASS_TENNIS_WOMEN if by_id[e].female else None
        priced.append(
            {
                **r,
                "p": p,
                "y": int(graded[e][r["market"]] == r["who"]),
                "klass": klass,
                "conf": value_of(doc, r["market"], p, klass),
            }
        )
    print(f"lines {len(lines)}, graded {len(priced)} {dict(count)}")
    has = [r for r in priced if r["conf"] is not None]
    for label, pick in (
        ("ALL", has),
        ("draw", [r for r in has if r["who"] == 0]),
        ("player", [r for r in has if r["who"] != 0]),
    ):
        table(label, pick)
        for market in sorted(tag.MARKETS):
            table("  " + market, [r for r in pick if r["market"] == market])
        for lo, hi in ((0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 1.01)):
            table(
                f"  conf {lo:.2f}-{hi:.2f}", [r for r in pick if lo <= r["conf"] < hi]
            )
        table(
            "  PRINT conf>=.70 x>=.90",
            [r for r in pick if r["conf"] >= 0.7 and r["conf"] * r["odds"] >= 0.9],
        )
    if args.curves_out:
        write_atomic(Path(args.curves_out), json.dumps(doc, indent=1) + "\n")
    if args.lines_out:
        with gzip.open(args.lines_out, "wt", encoding="utf-8") as fh:
            fh.writelines(
                json.dumps({k: v for k, v in r.items() if k != "conf"}) + "\n"
                for r in priced
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
