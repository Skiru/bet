"""Pairs of the measured sports with model p, build price and the pipeline's grade.

    PYTHONPATH=src:. .venv/bin/python \
        docs/sofa/evidence/blend_sporty_2026-12-11/skrypty/extract.py

Reads runs/sofa/<d>/08_refusals_sports.json (2026-10-21..2026-12-04) and the
shadow settled.json files; grades every OVER / UNDER side with
bet.sofa.sport_day.grade_legs (the coupon's own sport grader). Read-only;
writes data/blend_sporty_2026-12-11/pairs.pkl and extract_counts.txt.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from common import DEV_DATES, DEV_END, FIRST_DATE, LAST_DATE, SCR, family  # noqa: E402

from bet.sofa import shadow  # noqa: E402
from bet.sofa import sport_day as sd  # noqa: E402

RUNS = "runs/sofa"
SPORTS = ("basketball", "hockey", "volleyball")


def run_dates() -> list[str]:
    out = sorted(
        p.parent.name for p in Path(RUNS).glob("2026-*/08_refusals_sports.json")
    )
    return [d for d in out if FIRST_DATE <= d <= LAST_DATE]


def shift(d: str, k: int) -> str:
    return (date.fromisoformat(d) + timedelta(days=k)).isoformat()


_cache: dict[tuple[str, str], dict[str, Any] | None] = {}


def settled(sport: str, d: str) -> dict[str, Any] | None:
    if (sport, d) not in _cache:
        _cache[(sport, d)] = sd.load_settled(RUNS, sport, d)  # type: ignore[arg-type]
    return _cache[(sport, d)]


def settled_around(sport: str, d: str) -> dict[str, dict[str, Any] | None]:
    out: dict[str, dict[str, Any] | None] = {}
    todo = {shift(d, -1), d, shift(d, 1)}
    while todo:
        x = todo.pop()
        if x in out:
            continue
        out[x] = doc = settled(sport, x)
        for ev in ((doc or {}).get("events") or {}).values():
            t = shadow.moved_to_date(ev.get("state"))
            if t is not None and t not in out:
                todo.add(t)
    return out


def main() -> int:
    dates = run_dates()
    assert len(dates) == 45 and dates[DEV_DATES - 1] == DEV_END, (
        len(dates),
        dates[DEV_DATES - 1],
    )
    seen: set[str] = set()
    pairs: list[dict[str, Any]] = []
    cnt: Counter[str] = Counter()
    for d in dates:
        doc = json.loads(Path(f"{RUNS}/{d}/08_refusals_sports.json").read_text())
        evs = doc["events"]
        groups: dict[tuple[Any, ...], dict[str, list[Any]]] = {}
        for r in doc["rows"]:
            e = evs[r[0]]
            sp = e["sport"]
            if (
                sp not in SPORTS
                or r[6] not in ("OVER", "UNDER")
                or family(sp, r[1]) is None
            ):
                continue
            cnt[f"{sp}:side_rows"] += 1
            if r[8] is None or not r[7] or r[5] is None:
                cnt[f"{sp}:no_p_or_odds"] += 1
                continue
            key = (
                r[0],
                r[1],
                int(r[2]),
                int(r[3] or 0),
                str(r[4] or ""),
                round(float(r[5]), 2),
            )
            groups.setdefault(key, {})[r[6]] = r
        by_sport: dict[str, list[tuple[tuple[Any, ...], dict[str, list[Any]]]]] = {}
        for key, g in groups.items():
            sp = evs[key[0]]["sport"]
            if set(g) != {"OVER", "UNDER"}:
                cnt[f"{sp}:unpaired"] += 1
                continue
            by_sport.setdefault(sp, []).append((key, g))
        for sp, items in by_sport.items():
            st = settled_around(sp, d)
            legs: list[dict[str, Any]] = []
            meta: list[tuple[tuple[Any, ...], dict[str, list[Any]], str]] = []
            for key, g in items:
                e = evs[key[0]]
                sb = str(e.get("superbet_event_id") or "")
                if not sb or sb in seen:
                    cnt[f"{sp}:event_seen_earlier_day"] += 1
                    continue
                src = next(
                    (
                        x
                        for x in (d, shift(d, 1), shift(d, -1))
                        if sb in ((st.get(x) or {}).get("events") or {})
                    ),
                    None,
                )
                if src is None:
                    cnt[f"{sp}:no_settled_record"] += 1
                    continue
                rec = st[src]["events"][sb]  # type: ignore[index]
                if (
                    rec.get("sofascore_event_id") is not None
                    and e.get("sofascore_event_id") is not None
                    and int(rec["sofascore_event_id"]) != int(e["sofascore_event_id"])
                ):
                    cnt[f"{sp}:id_changed"] += 1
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
                            "line": float(r[5]),
                            "side": side,
                            "odds": float(r[7]),
                            "kickoff_utc": e["kickoff_utc"],
                            "source_date": src,
                        }
                    )
                meta.append((key, g, src))
            graded = sd.grade_legs({"sport": sp, "date": d, "legs": legs}, st)
            for i, (key, g, _src) in enumerate(meta):
                o_over, o_under = graded[2 * i]["outcome"], graded[2 * i + 1]["outcome"]
                cnt[f"{sp}:outcome:{o_over}"] += 1
                if o_over not in ("WIN", "LOSS"):
                    continue
                if {o_over, o_under} != {"WIN", "LOSS"}:
                    cnt[f"{sp}:sides_disagree"] += 1
                    continue
                e = evs[key[0]]
                ro, ru = g["OVER"], g["UNDER"]
                io, iu = 1 / float(ro[7]), 1 / float(ru[7])
                pairs.append(
                    {
                        "run_date": d,
                        "sport": sp,
                        "fam": family(sp, key[1]),
                        "market": key[1],
                        "market_id": key[2],
                        "period": key[3],
                        "subject": key[4],
                        "line": key[5],
                        "sb_eid": str(e["superbet_event_id"]),
                        "sofa_eid": e.get("sofascore_event_id"),
                        "competition": e.get("competition"),
                        "odds_over": float(ro[7]),
                        "odds_under": float(ru[7]),
                        "fair": io / (io + iu),
                        "ours": float(ro[8]),
                        "ours_under": float(ru[8]),
                        "y": 1.0 if o_over == "WIN" else 0.0,
                    }
                )
        for p in pairs:
            if p["run_date"] == d:
                seen.add(p["sb_eid"])
        print(d, len(pairs), flush=True)
    df = pd.DataFrame(pairs)
    Path(SCR).mkdir(parents=True, exist_ok=True)
    df.to_pickle(SCR + "pairs.pkl")
    with open(SCR + "extract_counts.txt", "w") as fh:
        for k, v in sorted(cnt.items()):
            fh.write(f"{k}\t{v}\n")
        fh.write(f"pairs\t{len(df)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
