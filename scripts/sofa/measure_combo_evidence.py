#!/usr/bin/env python3
"""Out of sample: does the line evidence correct the new one-statement markets
(epochs.FOOTBALL_CORNER_COMBOS, epochs.TENNIS_AFTER_GAMES)?

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_combo_evidence.py \\
        --curves <json> --lines <jsonl.gz> --sport football|tennis \\
        [--cut 2026-11-20 --cut 2026-12-07]

For each --cut the keys' evidence entries are fitted (line_evidence.fit) on the
graded lines of days before the cut and put into the installed evidence file,
whose sport pools stay; the lines of the days from the cut to the next one are
then read exactly as CONFIDENCE reads a leg (LineEvidence.read with the day's
switches) and what the print gates take (confidence >= 0.70, confidence x odds
>= 0.90) is reported. Read-only.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO), str(_REPO / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa import epochs  # noqa: E402
from bet.sofa import line_evidence as le  # noqa: E402
from bet.sofa.confidence import direction_key  # noqa: E402
from scripts.sofa.measure_corner_combos import table, value_of  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--curves", required=True)
    ap.add_argument("--lines", required=True)
    ap.add_argument("--sport", required=True)
    ap.add_argument("--cut", action="append", default=[])
    ap.add_argument("--day", default="2026-12-25", help="whose switches are read")
    args = ap.parse_args()
    curves = json.loads(Path(args.curves).read_text(encoding="utf-8"))
    with gzip.open(args.lines, "rt", encoding="utf-8") as fh:
        lines = [json.loads(x) for x in fh]
    rows: list[dict[str, Any]] = []
    for r in lines:
        base = value_of(curves, r["market"], r["p"], r["klass"])
        key = le.evidence_key(direction_key(r["market"], "OVER"), r["klass"])
        rows.append(
            {**r, "sport": args.sport, "key": key, "base": base, "game": str(r["eid"])}
        )
    cuts = [*(args.cut or ["2026-11-20", "2026-12-07"]), "9999"]
    printed: list[dict[str, Any]] = []
    for lo, hi in zip(cuts, cuts[1:], strict=False):
        evidence = le.LineEvidence.load(
            v2=True,
            bucket_deff=epochs.bucket_design_effect(args.day),
            price_gap_sports=epochs.price_gap_offset_sports(args.day),
            price_gap_shrink_k=epochs.price_gap_shrink_k(args.day),
            offset_scope_sports=epochs.line_evidence_offset_scope_sports(args.day),
        )
        fitted = le.fit([r for r in rows if r["day"] < lo])
        for part in ("keys", "bands"):
            evidence.doc[part][args.sport].update(
                {
                    k: v
                    for k, v in fitted[part].get(args.sport, {}).items()
                    if k != le.SPORT_SCOPE
                }
            )
        test = []
        for r in rows:
            if not lo <= r["day"] < hi or r["base"] is None:
                continue
            got = evidence.read(
                args.sport, r["key"], r["p"], (r["base"], "curve", 1000), r["odds"]
            )
            if got is not None:
                test.append({**r, "conf": got.value})
        mine = [r for r in test if r["conf"] >= 0.7 and r["conf"] * r["odds"] >= 0.9]
        printed += mine
        print(f"== evidence before {lo}, read {lo} .. {hi}: {len(test)} lines")
        table("print, all", mine)
    print("== every cut together")
    table("print, all", printed)
    for market in sorted({r["market"] for r in printed}):
        table("  " + market, [r for r in printed if r["market"] == market])
    on = len({r["day"] for r in printed})
    print("legs per day", round(len(printed) / max(1, on), 1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
