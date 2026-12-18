#!/usr/bin/env python3
"""Copy the chat slip handed to the operator to iCloud Drive
(bet.sofa.icloud_sync.sync_slip) - the `/kupon` hand-over step, once per
answered request, never for a draft round.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/sync_slip_icloud.py \\
        --date 2026-12-17 --slip 2026

Copies runs/sofa/<d>/slips/<HHMM>.md and <HHMM>_ocena.md to
Kupony/<DD.MM.YYYY>/czat/ and checks each copy by md5. Prints one JSON line.
Exit 0 OK, 1 SKIPPED (no iCloud Drive / scratch runs dir), 2 FAILED.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from bet.sofa import icloud_sync  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", required=True)
    ap.add_argument("--slip", required=True, help="HHMM of slips/<HHMM>.md")
    real = str(_REPO / "runs" / "sofa")
    ap.add_argument("--runs-dir", default=os.environ.get("SOFA_RUNS_DIR", real))
    args = ap.parse_args(argv)
    res = icloud_sync.sync_slip(args.runs_dir, args.date, args.slip)
    print(json.dumps(res.as_json(), ensure_ascii=False))
    return {icloud_sync.OK: 0, icloud_sync.SKIPPED: 1}.get(res.status, 2)


if __name__ == "__main__":
    raise SystemExit(main())
