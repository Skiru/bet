#!/usr/bin/env python3
"""Write one statement family's curve file and its backfilled evidence lines
(bet.sofa.statement_curves) from its measurement's outputs.

    # 1. the measurement (walk-forward history before 2026-10-14; the graded
    #    Superbet lines after it are the hold-out AND the evidence backfill)
    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_corner_combos.py \\
        --out-dir <dir> --curves-out <c.json> --lines-out <l.jsonl.gz>
    # 2. install
    PYTHONPATH=src:. .venv/bin/python scripts/sofa/fit_statement_curves.py \\
        --family football_corner_combos --curves <c.json> --lines <l.jsonl.gz>

The same with measure_tennis_after_games.py for --family tennis_after_games.
The curves hold matches of the history alone - never our settled days. A file
that exists is refused without --replace; a curve file for a coming day is
staged with --effective-from (its name carries the date).
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO), str(_REPO / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa import statement_curves as sc  # noqa: E402
from bet.sofa.atomic import write_atomic  # noqa: E402
from bet.sofa.config import config_path  # noqa: E402

LINE_FIELDS = ("day", "eid", "market", "subject", "who", "p", "y", "odds", "klass")
MEASURED_BY = {"football_corner_combos": "scripts/sofa/measure_corner_combos.py",
               "tennis_after_games": "scripts/sofa/measure_tennis_after_games.py"}


def curve_doc(family: sc.Family, curves: Mapping[str, Any], before: str,
              effective_from: str | None) -> dict[str, Any]:
    """The installed form of a measurement's curves; a foreign key is refused."""
    sections = [curves, *(curves.get("by_class") or {}).values()]
    foreign = sorted({k for sec in sections for name in sc.SECTIONS
                      for k in (sec.get(name) or {}) if not family.owns(k)})
    if foreign:
        raise ValueError(f"{family.name}: keys of another family: {foreign}")
    return {
        "_doc": f"History curves of epochs' family {family.name}, the only "
                "curves of these keys; read by CONFIDENCE and "
                "fit_line_evidence.py under the family's switch "
                "(bet.sofa.statement_curves).",
        **({"effective_from": effective_from} if effective_from else {}),
        "fitted_from": {
            "script": MEASURED_BY[family.name],
            "history_before": before,
            "fitted_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        },
        **{k: curves.get(k) or {} for k in (*sc.SECTIONS, "by_class")},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--family", required=True, choices=[f.name for f in sc.FAMILIES])
    ap.add_argument("--curves", required=True)
    ap.add_argument("--lines", required=True)
    ap.add_argument("--before", default="2026-10-14")
    ap.add_argument("--effective-from", default=None, help="ISO UTC: a staged file")
    ap.add_argument("--replace", action="store_true")
    args = ap.parse_args()
    family = next(f for f in sc.FAMILIES if f.name == args.family)
    target = config_path(family.file)
    if args.effective_from:
        day = datetime.fromisoformat(args.effective_from.replace("Z", "+00:00"))
        target = target.with_name(f"{target.stem}.next.{day:%Y-%m-%d}.json")
    if target.exists() and not args.replace:
        print(f"{target} exists; --replace overwrites it", file=sys.stderr)
        return 2
    curves = json.loads(Path(args.curves).read_text(encoding="utf-8"))
    doc = curve_doc(family, curves, args.before, args.effective_from)
    with gzip.open(args.lines, "rt", encoding="utf-8") as fh:
        lines = [json.loads(x) for x in fh if x.strip()]
    family.backfill.parent.mkdir(parents=True, exist_ok=True)
    tmp = family.backfill.with_name(family.backfill.name + ".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as out:
        for r in lines:
            out.write(json.dumps({k: r[k] for k in LINE_FIELDS if k in r}) + "\n")
    os.replace(tmp, family.backfill)
    write_atomic(target, json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    print(f"{target}: {len(doc['by_market_direction'])} keys; "
          f"{family.backfill}: {len(lines)} lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
