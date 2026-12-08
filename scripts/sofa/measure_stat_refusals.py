#!/usr/bin/env python3
"""Which CONFIDENCE refusals cut statistical-market legs that would otherwise
print, and do the cut legs realise at their confidence? Read-only evidence.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_stat_refusals.py \\
        --from 2026-10-21 --to 2026-12-07 [--count-from 2026-11-25] \\
        [--md-out f] [--json-out f]

Statistical market = not goals / 1X2 / score: football corners, cards, fouls,
offsides, saves, shots, tackles, throw-ins, goal kicks, red cards, penalties
and their halves / joints / handicaps / "most", every player prop; tennis
aces, double faults, serve points; hockey / basketball / CS2 player props and
CS2 team kills (`is_stat_market`).

Rows: each day's `08_refusals.json` (football / tennis) and
`08_refusals_sports.json` (the other sports), the refusal record CONFIDENCE
writes (display only). A row "would otherwise print" when its confidence -
or, for a reason refused before the curve is read, its SHEET p - is >= 0.70
and x = that number x odds >= 0.90 (COUPON_PROFILE). Outcomes: the day's
`07_settled.json` (football / tennis SHEET rows), joined on (event, market,
subject, line, direction); a sport row has no outcome there.

Section 1 counts, per reason, the stat rows and the would-print ones over
`--count-from` .. `--to`. Section 2 groups the settled would-print rows of
`--from` .. `--to` by reason: realised minus confidence (or p) and ROI at the
offered price, match bootstrap (2,000 draws). The rows that passed every gate
(reason null) are the baseline. Section 3 splits THIN_SAMPLE_FOR_BUILDER on
team markets by (sport, market) and by the sample size SETTLE recorded.

Nothing is written but --md-out / --json-out. Exit 0, 2 on a crash.
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "runs" / "sofa"
FLOOR = 0.70
MIN_X = 0.90
BOOT = 2000

_FB_STAT = re.compile(
    r"^(player_|corners|cards_points|fouls|offsides|saves|shots|tackles|"
    r"throw_ins|goal_kicks|red_cards|penalties|handicap_(corners|cards|shots)|"
    r"most_(corners|cards|shots)|both_over_(cards|corners|fouls|goal_kicks|"
    r"offsides|saves|shots|tackles|throw_ins))")
_TN_STAT = re.compile(
    r"^(aces|double_faults|serve_points|most_(aces|double_faults|serve_points)"
    r"|handicap_aces)")

Row = dict[str, Any]
Key = tuple[Any, ...]


def is_stat_market(sport: str, market: str) -> bool:
    """A statistical market (not goals / 1X2 / score) of `sport`."""
    if sport == "football":
        return bool(_FB_STAT.match(market))
    if sport == "tennis":
        return bool(_TN_STAT.match(market))
    if sport in ("hockey", "basketball", "cs2"):
        return market.startswith("player_") or market == "team_kills"
    return False


def leg_number(row: Row) -> float | None:
    """The leg's confidence, else its SHEET p (refused before the curve)."""
    c = row.get("confidence")
    if c is None:
        c = row.get("p")
    return float(c) if c is not None else None


def would_print(row: Row) -> bool:
    c = leg_number(row)
    odds = row.get("odds")
    if c is None or not odds:
        return False
    return c >= FLOOR and c * float(odds) >= MIN_X


def day_dirs(first: str, last: str) -> list[Path]:
    return [d for d in sorted(RUNS.glob("20??-??-??")) if first <= d.name <= last]


def refusal_rows(day: Path) -> Iterable[Row]:
    """Every stat row of the day's two refusal records, with its event."""
    for name in ("08_refusals.json", "08_refusals_sports.json"):
        path = day / name
        if not path.exists():
            continue
        doc = json.loads(path.read_text())
        cols: list[str] = doc["columns"]
        events: list[dict[str, Any]] = doc["events"]
        for raw in doc["rows"]:
            row: Row = dict(zip(cols, raw, strict=True))
            ev = events[row["event"]]
            sport = str(ev.get("sport") or "football")
            if not is_stat_market(sport, str(row["market"])):
                continue
            row.update(day=day.name, sport=sport,
                       eid=ev.get("sofascore_event_id"),
                       match=ev.get("match"), competition=ev.get("competition"))
            yield row


def row_key(row: Row) -> Key:
    return (row["eid"], row["market"], row["subject"], row["line"], row["direction"])


def joined_rows(first: str, last: str) -> list[Row]:
    """Would-print stat rows (any reason, null included) with their settled
    outcome where 07_settled.json has one; one row per key."""
    out: dict[Key, Row] = {}
    for day in day_dirs(first, last):
        want = {row_key(r): r for r in refusal_rows(day) if would_print(r)}
        settled = day / "07_settled.json"
        if settled.exists():
            for s in json.loads(settled.read_text()):
                k = (s["sofascore_event_id"], s["market"], s["subject"],
                     s["line"], s["direction"])
                r = want.get(k)
                if r is not None:
                    r.update(outcome=s["outcome"], n=s["sample_size"])
        out.update(want)
    return list(out.values())


def boot(rows: Sequence[Row], seed: int = 7) -> dict[str, float]:
    """Realised minus confidence and ROI, bootstrapped by match."""
    by: dict[Any, list[tuple[float, float, float]]] = collections.defaultdict(list)
    for r in rows:
        c = leg_number(r)
        assert c is not None
        by[r["eid"]].append((1.0 if r["outcome"] == "WIN" else 0.0, c,
                             float(r["odds"])))
    groups = [np.array(v) for v in by.values()]
    wins = np.array([g[:, 0].sum() for g in groups])
    conf = np.array([g[:, 1].sum() for g in groups])
    size = np.array([len(g) for g in groups])
    ret = np.array([(g[:, 0] * g[:, 2]).sum() - len(g) for g in groups])
    idx = np.random.default_rng(seed).integers(0, len(groups), (BOOT, len(groups)))
    gap = (wins[idx].sum(1) - conf[idx].sum(1)) / size[idx].sum(1)
    roi = ret[idx].sum(1) / size[idx].sum(1)
    n = float(size.sum())
    return {
        "n": n, "matches": float(len(groups)), "conf": float(conf.sum() / n),
        "real": float(wins.sum() / n), "gap": float((wins.sum() - conf.sum()) / n),
        "gap_lo": float(np.percentile(gap, 2.5)),
        "gap_hi": float(np.percentile(gap, 97.5)),
        "roi": float(ret.sum() / n), "roi_lo": float(np.percentile(roi, 2.5)),
        "roi_hi": float(np.percentile(roi, 97.5)),
    }


def md_row(name: str, s: dict[str, float]) -> str:
    return (f"| {name} | {int(s['n'])} | {int(s['matches'])} | {s['conf']:.3f} | "
            f"{s['real']:.3f} | {100 * s['gap']:+.1f} [{100 * s['gap_lo']:+.1f}, "
            f"{100 * s['gap_hi']:+.1f}] | {100 * s['roi']:+.1f}% "
            f"[{100 * s['roi_lo']:+.1f}, {100 * s['roi_hi']:+.1f}] |")


HEAD = ("| grupa | nogi | mecze | pewność (lub p) | zrealizowane | "
        "zreal. - pewn. pp [95%] | ROI [95%] |\n|---|---|---|---|---|---|---|")


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--from", dest="first", required=True)
    ap.add_argument("--to", dest="last", required=True)
    ap.add_argument("--count-from", default=None)
    ap.add_argument("--md-out", type=Path, default=None)
    ap.add_argument("--json-out", type=Path, default=None)
    args = ap.parse_args(argv)
    lines: list[str] = []
    report: dict[str, Any] = {}

    # 1. counts
    count_from = args.count_from or args.first
    total: collections.Counter[str] = collections.Counter()
    printable: collections.Counter[str] = collections.Counter()
    for day in day_dirs(count_from, args.last):
        for r in refusal_rows(day):
            reason = str(r["reason"])
            total[reason] += 1
            printable[reason] += would_print(r)
    lines += [f"## 1. Odmowy nóg statystycznych {count_from}..{args.last}", "",
              "| powód | wiersze | x >= 0.90 i >= 0.70 |", "|---|---|---|"]
    lines += [f"| {k} | {v} | {printable[k]} |" for k, v in total.most_common()]
    report["counts"] = {k: [v, printable[k]] for k, v in total.items()}

    # 2. realisation per reason
    rows = [r for r in joined_rows(args.first, args.last)
            if r.get("outcome") in ("WIN", "LOSS")]
    by_reason: dict[str, list[Row]] = collections.defaultdict(list)
    for r in rows:
        by_reason[str(r["reason"])].append(r)
    lines += ["", f"## 2. Realizacja odciętych nóg {args.first}..{args.last}", "", HEAD]
    report["by_reason"] = {}
    for reason, rs in sorted(by_reason.items(), key=lambda kv: -len(kv[1])):
        s = boot(rs)
        basis = "pewn." if rs[0].get("confidence") is not None else "p"
        lines.append(md_row(f"{reason} ({basis})", s))
        report["by_reason"][reason] = s
    passed = by_reason.get("None", [])
    if passed:
        as_p = [{**r, "confidence": None} for r in passed]
        s = boot(as_p)
        lines.append(md_row("None vs p arkusza (punkt odniesienia dla 'p')", s))
        report["by_reason"]["None_vs_p"] = s

    # 3. THIN_SAMPLE_FOR_BUILDER on team markets
    thin = [r for r in by_reason.get("THIN_SAMPLE_FOR_BUILDER", [])
            if not str(r["market"]).startswith("player_")]
    team_pass = [r for r in passed if not str(r["market"]).startswith("player_")]
    lines += ["", "## 3. THIN_SAMPLE_FOR_BUILDER - rynki drużynowe", "", HEAD]
    if team_pass:
        lines.append(md_row("PASS (drużynowe)", boot(team_pass)))
    if thin:
        lines.append(md_row("THIN (drużynowe)", boot(thin)))
        groups: dict[str, list[Row]] = collections.defaultdict(list)
        for r in thin:
            groups[f"{r['sport']} {r['market']}"].append(r)
            groups[f"n = {r.get('n')}"].append(r)
        for name, rs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            if len(rs) >= 10:
                lines.append(md_row(name, boot(rs)))
    text = "\n".join(lines) + "\n"
    if args.md_out:
        args.md_out.write_text(text)
    else:
        print(text)
    if args.json_out:
        args.json_out.write_text(json.dumps(report, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"measure_stat_refusals: {exc!r}", file=sys.stderr)
        sys.exit(2)
