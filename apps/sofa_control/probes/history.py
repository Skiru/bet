"""Probe: the ledger per day, per sport and epoch group (read-only, pipeline interpreter).

Reads runs/sofa/ledger/results.jsonl through ``audit_ledger.load`` and labels each row
with ``audit_ledger.epoch_group`` - the panel never sums days or groups (a range goes to
audit_ledger.py itself). Per day: the coupon's ``official`` row by sport (its own
``sections``), the read-removed legs (``removed:reads``) apart.
Usage: history.py --from YYYY-MM-DD --to YYYY-MM-DD
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from scripts.sofa.audit_ledger import epoch_group, load

KEYS = ("positions", "settled", "won", "lost", "not_counted", "units", "roi")


def _cell(d: dict[str, Any] | None) -> dict[str, Any] | None:
    if not d:
        return None
    return {k: d.get(k) for k in KEYS}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", required=True)
    ap.add_argument("--to", dest="end", required=True)
    args = ap.parse_args()
    rows = load("runs/sofa", args.start, args.end)
    days: dict[str, dict[str, Any]] = {}
    for r in rows:
        day = days.setdefault(r["date"], {"date": r["date"], "official": None, "removed_reads": None})
        if r["variant"] == "official":
            day["official"] = {
                "group": epoch_group(r),
                "epoch": r.get("epoch"),
                "total": _cell(r.get("total")),
                "sections": {k: _cell(v) for k, v in (r.get("sections") or {}).items()},
                "pending": r.get("pending"),
                "refunded": r.get("refunded"),
            }
        elif r["variant"] == "removed:reads":
            day["removed_reads"] = {"group": epoch_group(r), "total": _cell(r.get("total"))}
    json.dump({"from": args.start, "to": args.end, "days": sorted(days.values(), key=lambda d: d["date"],
                                                                    reverse=True)}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
