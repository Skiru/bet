#!/usr/bin/env python3
"""Do Superbet's goals-and-corners statements ("Powyżej 1.5 gola w meczu;
Powyżej 7.5 rzutów rożnych") follow the simulator's joint forecast? Curves on
the history, then the recorded Superbet prices as the untouched hold-out.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_corner_combos.py \\
        --out-dir <dir> [--workers 8] [--curves-out f] [--lines-out f]

Stages, each cached in --out-dir:
  centres  the pure rating centres of every wanted match as of its start
           (football_sim.walk_forward_centres on SHEET's rating history with
           SHEET's flags), and its result (goals by half, corners);
  history  matches --from .. --before (default 2026-06-01 .. 2026-10-14: after
           the simulator's constants were fitted, before the first recorded
           price): every (market, subject) of the grid priced with
           football_corner_combos.sim_event and graded with .holds -> curves
           per market|OVER in fit_confidence's format;
  lines    every recorded price of these statements (unmapped_prices, day >=
           --before), the last one fetched before the start, priced and graded
           the same way: calibration of the curve's confidence, log loss
           against the price, ROI of what the print gates would take.

A statement about a lead whose goal order is not read from the score is
graded from the cached incidents, else left out (counted). Read-only on the
database; no network. Intervals: match bootstrap.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import pickle
import random
import sqlite3
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO), str(_REPO / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa import football_corner_combos as fcc  # noqa: E402
from bet.sofa import football_sim_sheet as fss  # noqa: E402
from bet.sofa import unmapped_prices  # noqa: E402
from bet.sofa.atomic import write_atomic  # noqa: E402
from bet.sofa.confidence import CLASS_WOMEN, match_class  # noqa: E402
from bet.sofa.config import config_path  # noqa: E402
from bet.sofa.football_rating import without_awarded  # noqa: E402
from bet.sofa.football_sim import (  # noqa: E402
    Centres,
    MarketSim,
    SimParams,
    simulate,
    walk_forward_centres,
)
from scripts.sofa.fit_confidence import (  # noqa: E402
    EDGES,
    MIN_MARKET_BUCKET,
    MIN_THIN_BUCKET,
    bucket_of,
    wilson_lo,
)
from scripts.sofa.measure_football_sim import (  # noqa: E402
    fresh_book,
    load_football_history,
)

GOAL_LINES = (0.5, 1.5, 2.5, 3.5, 4.5)
CORNER_LINES = (6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5)
TEAM_GOAL_LINES = (0.5, 1.5, 2.5)
TEAM_CORNER_LINES = (1.5, 2.5, 3.5, 4.5, 5.5, 6.5)


def grid() -> list[tuple[str, str]]:
    """The (market, subject) pairs a history match is graded on: the shapes
    and lines Superbet posts."""
    out = [
        (fcc.TOTALS, f"{d}{g}/{d}{c}")
        for d in "OU"
        for g in GOAL_LINES
        for c in CORNER_LINES
    ]
    for s in fcc.SIDES:
        out += [
            (fcc.TEAM_TOTALS, f"{s}:{d}{g}/{d}{c}")
            for d in "OU"
            for g in TEAM_GOAL_LINES
            for c in TEAM_CORNER_LINES
        ]
        out += [
            (fcc.TEAM_GOALS_WIN, f"{s}:O{g}/O{c}")
            for g in TEAM_GOAL_LINES
            for c in TEAM_CORNER_LINES
        ]
        out += [(fcc.TEAM_GOALS_MOST, f"{s}:O{g}") for g in TEAM_GOAL_LINES]
        out += [(m, s) for m in (fcc.WIN_MOST, fcc.WIN_HALVES_MOST, fcc.LEAD_MOST)]
    return out


GRID = grid()
_PARAMS: SimParams | None = None


def _init(params: dict[str, Any]) -> None:
    global _PARAMS
    _PARAMS = SimParams.from_json(params)


def centres_of(values: dict[str, tuple[float, float]]) -> Centres | None:
    """The simulator's centres as SHEET takes them (fss.centres_of with
    corners): goals, the halves' corners, the cards."""
    goals = values.get("goals_for")
    c1, c2 = values.get("corners_1h_for"), values.get("corners_2h_for")
    if (
        goals is None
        or c1 is None
        or c2 is None
        or min(goals) <= 0
        or min(*c1, *c2) <= 0
    ):
        return None
    cards = values.get("cards_points_for")
    return Centres(
        goals=goals,
        halves={"corners": (c1, c2)},
        cards=None if cards is None or min(cards) <= 0 else cards,
    )


Job = tuple[int, Centres, dict[str, Any], list[tuple[str, str]], Any]


def price(job: Job) -> list[tuple[str, str, float, int | None]]:
    """(market, subject, simulator p, outcome) of one match's statements."""
    eid, centres, res, asks, inc = job
    assert _PARAMS is not None
    ms = MarketSim(simulate(_PARAMS, centres, n=fss.SIMS, seed=fss.seed_of(eid)))
    out = []
    for market, subject in asks:
        ev = fcc.sim_event(ms, market, subject)
        if ev is None:
            continue
        held = fcc.holds(market, subject, res["ht"], res["ft"], res["corners"], inc)
        out.append(
            (market, subject, float(ev.mean()), None if held is None else int(held))
        )
    return out


def ts_of(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp())


def result_of(r: Any) -> dict[str, Any] | None:
    v = r.values
    if not {"goals_for", "goals_1h_for", "corners_for"} <= set(v) or r.awarded:
        return None

    def pair(k: str) -> tuple[int, int]:
        return int(v[k][0]), int(v[k][1])

    return {
        "ht": pair("goals_1h_for"),
        "ft": pair("goals_for"),
        "corners": pair("corners_for"),
        "women": bool(r.women),
        "ts": r.ts,
        "comp": r.competition_id,
    }


def stage_centres(args: argparse.Namespace) -> dict[str, Any]:
    cache = Path(args.out_dir) / "centres.pkl"
    if cache.exists():
        doc: dict[str, Any] = pickle.loads(cache.read_bytes())
        return doc
    history = without_awarded(load_football_history(Path(args.history)))
    results = {
        int(r.event_id): got
        for r in history
        if r.ts >= ts_of(args.since) and (got := result_of(r)) is not None
    }
    book = fresh_book(datetime.now(UTC).strftime("%Y-%m-%d"))
    doc = {
        "results": results,
        "centres": walk_forward_centres(history, set(results), book),
    }
    write = cache.with_suffix(".tmp")
    write.write_bytes(pickle.dumps(doc, protocol=pickle.HIGHEST_PROTOCOL))
    write.replace(cache)
    return doc


def run_jobs(jobs: Sequence[Job], workers: int) -> Iterable[tuple[Job, list[Any]]]:
    params = json.loads(config_path(fss.PARAMS_FILE).read_text(encoding="utf-8"))
    with ProcessPoolExecutor(workers, initializer=_init, initargs=(params,)) as ex:
        yield from zip(jobs, ex.map(price, jobs, chunksize=32), strict=True)


def curves(rows: Iterable[tuple[str, float, int]]) -> dict[str, Any]:
    cells: dict[str, dict[int, list[int]]] = defaultdict(
        lambda: defaultdict(lambda: [0, 0])
    )
    for market, p, y in rows:
        cell = cells[market][bucket_of(min(max(p, 0.0), 1.0))]
        cell[0] += y
        cell[1] += 1

    def curve(
        cs: dict[int, list[int]], lo: int, hi: int | None = None
    ) -> dict[str, Any]:
        return {
            f"{EDGES[b]:.3f}-{EDGES[b + 1]:.3f}": {
                "n": n,
                "realised": round(k / n, 4),
                "realised_lo95": round(wilson_lo(k, n), 4),
            }
            for b, (k, n) in sorted(cs.items())
            if n >= lo and (hi is None or n < hi)
        }

    full = {
        m: c for m, cs in sorted(cells.items()) if (c := curve(cs, MIN_MARKET_BUCKET))
    }
    thin = {
        m: c
        for m, cs in sorted(cells.items())
        if (c := curve(cs, MIN_THIN_BUCKET, MIN_MARKET_BUCKET))
    }
    return {
        "by_market": full,
        "by_market_direction": {f"{m}|OVER": c for m, c in full.items()},
        "thin_by_market_direction": {f"{m}|OVER": c for m, c in thin.items()},
    }


def day_lines(job: tuple[str, str]) -> tuple[list[dict[str, Any]], Counter[str]]:
    """One day's statements at the last price fetched before the start."""
    runs, day = job
    run_dir, count = Path(runs) / day, Counter[str]()
    try:
        fixtures = {
            int(f["sofascore_event_id"]): f
            for f in json.loads(
                (run_dir / "02_fixtures.json").read_text(encoding="utf-8")
            )
            if f.get("sport") == "football"
        }
        board = {
            str(b["superbet_event_id"]): (
                str(b.get("side_a") or ""),
                str(b.get("side_b") or ""),
            )
            for b in json.loads((run_dir / "01_board.json").read_text(encoding="utf-8"))
        }
    except OSError:
        return [], Counter({"day_without_fixtures": 1})
    best: dict[tuple[int, str, str], tuple[str, float, str]] = {}
    for path in unmapped_prices.files(run_dir):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                if ";" not in line or "ro\u017cnych" not in line:
                    continue
                d = json.loads(line)
                eid, sb = d.get("sofascore_event_id"), str(d.get("superbet_event_id"))
                fx = fixtures.get(eid)
                if fx is None or sb not in board:
                    continue
                got = fcc.classify(d.get("marketName"), d.get("name"), board[sb])
                if got is None:
                    continue
                odds, at = d.get("price"), str(d.get("fetched_at_utc") or "")
                clocks = [
                    str(c)
                    for c in (fx.get("kickoff_utc"), fx.get("superbet_kickoff_utc"))
                    if c
                ]
                if (
                    d.get("status") not in (None, "active")
                    or d.get("offerStateId") == 2
                    or not isinstance(odds, int | float)
                    or odds <= 1
                    or not clocks
                    or at >= min(clocks)
                ):
                    count["not_prematch_or_inactive"] += 1
                    continue
                key = (int(eid), got[0], got[1])
                if key not in best or best[key][0] <= at:
                    best[key] = (at, float(odds), sb)
    return [
        {
            "day": day,
            "eid": e,
            "market": m,
            "subject": s,
            "odds": o,
            "at": at,
            "klass": match_class(
                "football",
                fixtures[e].get("competition_name"),
                board[sb],
                fixtures[e].get("competition_id"),
            ),
        }
        for (e, m, s), (at, o, sb) in best.items()
    ], count


def load_incidents(db: str, ids: Sequence[int]) -> dict[int, Any]:
    out: dict[int, Any] = {}
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        for i in range(0, len(ids), 500):
            part = ids[i : i + 500]
            for e, j in con.execute(
                "SELECT sofascore_event_id, incidents_json FROM sofa_event_stats WHERE "
                f"sofascore_event_id IN ({','.join('?' * len(part))})",
                list(part),
            ):
                if j:
                    out[int(e)] = json.loads(j)
    finally:
        con.close()
    return out


def boot(
    by_match: dict[int, list[float]], reps: int = 400
) -> tuple[float, float, float]:
    """Mean over rows and its 95% interval, matches resampled."""
    sums = [(sum(v), len(v)) for v in by_match.values()]
    rng = random.Random(7)
    means = sorted(
        sum(s for s, _ in pick) / sum(n for _, n in pick)
        for pick in (rng.choices(sums, k=len(sums)) for _ in range(reps))
    )
    return (
        sum(s for s, _ in sums) / sum(n for _, n in sums),
        means[int(0.025 * reps)],
        means[int(0.975 * reps) - 1],
    )


def fmt(b: tuple[float, float, float], pct: float = 100) -> str:
    return f"{b[0] * pct:+.1f} [{b[1] * pct:+.1f}, {b[2] * pct:+.1f}]"


def value_of(
    doc: dict[str, Any], market: str, p: float, klass: str | None
) -> float | None:
    """What CONFIDENCE reads off the curves: the bucket's Wilson bound, a
    class leg off its class's own section."""
    src = doc["by_class"].get(klass, {}) if klass else doc
    b = bucket_of(min(max(p, 0.0), 1.0))
    label = f"{EDGES[b]:.3f}-{EDGES[b + 1]:.3f}"
    for name in ("by_market_direction", "thin_by_market_direction"):
        cell = ((src.get(name) or {}).get(f"{market}|OVER") or {}).get(label)
        if cell is not None:
            return float(cell["realised_lo95"])
    return None


def _ll(p: float, y: int) -> float:
    p = min(max(p, 1e-4), 1 - 1e-4)
    return -math.log(p if y else 1 - p)


def table(name: str, rows: list[dict[str, Any]]) -> None:
    """One line: hit rate, confidence, price, the interval of hit - conf, log
    loss against 0.93 / odds (the price less a typical margin) and ROI."""
    if not rows:
        return

    def by(f: Callable[[dict[str, Any]], float]) -> tuple[float, float, float]:
        out: dict[int, list[float]] = defaultdict(list)
        for r in rows:
            out[r["eid"]].append(f(r))
        return boot(out)

    n = len(rows)
    print(
        f"{name:34} n {n:6} m {len({r['eid'] for r in rows}):5} hit "
        f"{sum(r['y'] for r in rows) / n:.3f} "
        f"conf {sum(r['conf'] for r in rows) / n:.3f} "
        f"p {sum(r['p'] for r in rows) / n:.3f} "
        f"1/odds {sum(1 / r['odds'] for r in rows) / n:.3f}"
        f" | hit-conf {fmt(by(lambda r: r['y'] - r['conf']))} | dLL(p, price) "
        f"{fmt(by(lambda r: _ll(r['p'], r['y']) - _ll(0.93 / r['odds'], r['y'])), 1e4)}"
        f" | ROI {fmt(by(lambda r: r['y'] * r['odds'] - 1))}",
        flush=True,
    )


def report(lines: list[dict[str, Any]], doc: dict[str, Any]) -> None:
    for row in lines:
        row["conf"] = value_of(doc, row["market"], row["p"], row["klass"])
    rows = [r for r in lines if r["conf"] is not None]
    print(f"lines with a curve value: {len(rows)} of {len(lines)}")
    for market in (None, *sorted(fcc.MARKETS)):
        mine = [r for r in rows if market in (None, r["market"])]
        table(market or "ALL", mine)
        for lo, hi in ((0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 1.01)):
            table(
                f"  conf {lo:.2f}-{hi:.2f}", [r for r in mine if lo <= r["conf"] < hi]
            )
        table(
            "  PRINT conf>=.70 x>=.90",
            [r for r in mine if r["conf"] >= 0.7 and r["conf"] * r["odds"] >= 0.9],
        )


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--db", default=str(_REPO / "data" / "sofa.db"))
    ap.add_argument("--runs-dir", default=str(_REPO / "runs" / "sofa"))
    ap.add_argument(
        "--history", default=str(_REPO / "data" / "cache" / "football_history.pkl")
    )
    ap.add_argument("--since", dest="since", default="2026-06-01")
    ap.add_argument("--before", default="2026-10-14")
    ap.add_argument("--to", default="2026-12-24", help="last day of the hold-out")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--curves-out")
    ap.add_argument("--lines-out")
    args = ap.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    doc = stage_centres(args)
    centres = {e: c for e, v in doc["centres"].items() if (c := centres_of(v))}
    results = doc["results"]
    print(f"matches with goals and corners {len(results)}, with centres {len(centres)}")

    cut = ts_of(args.before)
    hist_path = out / "history.pkl"
    if hist_path.exists():
        hist = pickle.loads(hist_path.read_bytes())
    else:
        ids = sorted(e for e in centres if results[e]["ts"] < cut)
        need = [e for e in ids if (lambda r: r["ft"][0] and r["ft"][1])(results[e])]
        inc = load_incidents(args.db, need)
        hist = []
        for job, got in run_jobs(
            [(e, centres[e], results[e], GRID, inc.get(e)) for e in ids], args.workers
        ):
            women = job[2]["women"]
            hist += [(m, p, y, women, job[0]) for m, _, p, y in got if y is not None]
        hist_path.write_bytes(pickle.dumps(hist))
    curve_doc: dict[str, Any] = curves((m, p, y) for m, p, y, _, _ in hist)
    curve_doc["by_class"] = {
        CLASS_WOMEN: curves((m, p, y) for m, p, y, w, _ in hist if w)
    }
    print(f"history rows {len(hist)}, matches {len({r[4] for r in hist})}")
    for key, c in curve_doc["by_market_direction"].items():
        print(
            key,
            {
                b.split("-")[0]: (v["realised"], v["n"])
                for b, v in c.items()
                if float(b.split("-")[0]) >= 0.6
            },
        )

    days = [
        d.name
        for d in sorted(Path(args.runs_dir).glob("20??-??-??"))
        if args.before <= d.name <= args.to and (d / "unmapped_prices").is_dir()
    ]
    lines_path = out / "lines.pkl"
    if lines_path.exists():
        lines, counts = pickle.loads(lines_path.read_bytes())
    else:
        lines, counts = [], Counter()
        with ProcessPoolExecutor(args.workers) as ex:
            for rows, tally in ex.map(day_lines, [(args.runs_dir, d) for d in days]):
                lines += rows
                counts += tally
        lines_path.write_bytes(pickle.dumps((lines, counts)))
    seen: dict[tuple[int, str, str], dict[str, Any]] = {}
    for r in sorted(lines, key=lambda r: r["at"]):
        seen[r["eid"], r["market"], r["subject"]] = r  # a moved match: its last day
    by_eid: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in seen.values():
        counts["priced"] += 1
        if r["eid"] not in results:
            counts["no_result_with_corners"] += 1
        elif r["eid"] not in centres:
            counts["no_centres"] += 1
        else:
            by_eid[r["eid"]].append(r)
    inc = load_incidents(args.db, sorted(by_eid))
    graded: list[dict[str, Any]] = []
    jobs: list[Job] = [
        (
            e,
            centres[e],
            results[e],
            [(r["market"], r["subject"]) for r in rs],
            inc.get(e),
        )
        for e, rs in by_eid.items()
    ]
    for job, got in run_jobs(jobs, args.workers):
        by_key = {(m, s): (p, y) for m, s, p, y in got}
        for r in by_eid[job[0]]:
            p, y = by_key.get((r["market"], r["subject"]), (None, None))
            if p is None or y is None:
                counts["not_graded"] += 1
                continue
            graded.append({**r, "p": p, "y": y})
    print("lines:", dict(counts), "graded", len(graded))
    report(graded, curve_doc)
    if args.curves_out:
        write_atomic(Path(args.curves_out), json.dumps(curve_doc, indent=1) + "\n")
    if args.lines_out:
        with gzip.open(args.lines_out, "wt", encoding="utf-8") as fh:
            for r in graded:
                fh.write(json.dumps({k: v for k, v in r.items() if k != "conf"}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
