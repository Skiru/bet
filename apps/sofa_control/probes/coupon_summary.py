"""Probe: the day's coupon in numbers (read-only, pipeline interpreter).

Reads the coupon through ``confidence.coupon_artifact()`` (CLAUDE.md: "read it through
confidence.coupon_artifact()") and counts what the artifact already holds - the panel
computes nothing that prints. Usage: coupon_summary.py --date YYYY-MM-DD
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _mtime(path: Path) -> str | None:
    if not path.exists():
        return None
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _refusals(path: Path) -> dict[str, int] | None:
    if not path.exists():
        return None
    doc = json.loads(path.read_text(encoding="utf-8"))
    columns = doc.get("columns") or []
    if "reason" not in columns:
        return None
    idx = columns.index("reason")
    counts = Counter(row[idx] for row in doc.get("rows") or [] if row[idx] is not None)
    return dict(counts.most_common())


def summary(run_dir: Path, date: str) -> dict[str, Any]:
    from bet.sofa import confidence

    artifact = confidence.coupon_artifact(run_dir)
    out: dict[str, Any] = {
        "date": date,
        "artifact": str(artifact.relative_to(run_dir.parent.parent.parent)) if artifact.exists() else None,
        "artifact_name": artifact.name,
        "artifact_mtime_utc": _mtime(artifact),
        "is_coupon": artifact.name == "11_coupon.json",
        "pdf_mtime_utc": _mtime(run_dir / f"KUPON_{date}.pdf"),
        "html_mtime_utc": _mtime(run_dir / f"KUPON_{date}.html"),
        "printed_record_mtime_utc": _mtime(run_dir / "12_printed.json"),
        "refusals_football_tennis": _refusals(run_dir / "08_refusals.json"),
    }
    if not artifact.exists():
        return out
    doc = json.loads(artifact.read_text(encoding="utf-8"))
    singles = doc.get("singles") or []
    out.update(
        {
            "created_at_utc": doc.get("created_at_utc"),
            "epoch": doc.get("epoch"),
            "positions": doc.get("positions"),
            "singles": len(singles),
            "singles_by_sport": dict(Counter(str(s.get("sport") or "football") for s in singles).most_common()),
            "locked_singles": doc.get("locked_singles"),
            "locked_builders": doc.get("locked_builders"),
            "builders": len(doc.get("builders") or []),
            "removed_by_reads": len(doc.get("removed_by_reads") or []),
            "removed_as_same_event": len(doc.get("removed_as_same_event") or []),
            "read_requests": len(doc.get("read_requests") or []),
            "read_set_members": len(doc.get("read_set_members") or []),
            "unfitted_constants": len(doc.get("unfitted_constants") or []),
            "fixture_status_unverified": doc.get("fixture_status_unverified"),
            "fixtures_not_as_scheduled": len(doc.get("fixtures_not_as_scheduled") or []),
            "sports": {
                sport: {"status": v.get("status"), "legs": v.get("legs"), "refused": v.get("refused") or {}}
                for sport, v in (doc.get("sports") or {}).items()
                if isinstance(v, dict)
            },
        }
    )
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--runs-dir", default="runs/sofa")
    args = ap.parse_args(argv)
    run_dir = Path(args.runs_dir).resolve() / args.date
    json.dump(summary(run_dir, args.date), sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
