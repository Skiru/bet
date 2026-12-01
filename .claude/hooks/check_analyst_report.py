#!/usr/bin/env python3
"""PostToolUse hook (Bash): an analyst report just written is checked for
depth (`bet.sofa.report_check`). Findings go back to the agent on stderr with
exit 2, so it rewrites the report in the same turn; anything else exits 0 and
says nothing. Never blocks a command that does not write a report."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
sys.path.insert(0, str(ROOT / "src"))
REPORT = r"([^\s'\"<>|;&()]*_(?:analiza|weryfikacja)[^\s'\"<>|;&()]*\.md)"
# a shell redirect / tee, or a python write (`open(...)`, `Path(...).write_text`)
WRITE = re.compile(
    r"(?:cat\s*>|>\s*|tee\s+(?:-a\s+)?)\s*['\"]?" + REPORT
    + r"|(?:open|Path)\(\s*[rf]?['\"]" + REPORT
)
# A command that names a report and writes something some other way: the path
# in a variable (`R=..._analiza.md; cat > "$R"`), a cp / mv of a draft, a
# `sed -i` / `perl -i` fix, a python write through a variable. Every report
# token of such a command is checked (a check of an unchanged report is
# harmless). Missed before 2026-12-01 (harness audit): a fix after a bounce
# was never re-checked. `2>&1` is no write; the merge / check scripts report
# their own findings.
WRITES_SOMEHOW = re.compile(
    r"(?<![0-9&])>|\btee\b|\b(?:cp|mv)\s|\bsed\s+(?:-\w+\s+)*-i|\bperl\s+-\w*i"
    r"|write_text\(|\.write\(|\bopen\("
)
SELF_CHECKING = re.compile(r"merge_reads\.py|check_analyst_report\.py|build_analyses\.py")


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    if event.get("tool_name") != "Bash":
        return 0
    command = str((event.get("tool_input") or {}).get("command") or "")
    paths = [a or b for a, b in WRITE.findall(command)]
    if WRITES_SOMEHOW.search(command) and not SELF_CHECKING.search(command):
        paths += re.findall(REPORT, command)
    if not paths:
        return 0
    try:
        from bet.sofa.report_check import (
            checked_reads,
            findings,
            load_dossiers,
            reads_block,
            report_day,
            report_kind,
            report_run,
        )
    except ImportError as exc:
        # never block the session, but never fail silent either: a broken
        # src path turned the check off without a word (audit 2026-11-22)
        print(f"check_analyst_report: WARN check not run - {exc}", file=sys.stderr)
        return 0
    problems: list[str] = []
    # a variable assignment or an option names the path after its "="
    for raw in dict.fromkeys(p.rsplit("=", 1)[-1] for p in paths):
        candidates = (
            [Path(raw)] if Path(raw).is_absolute()
            # the event's cwd first; after a `cd` inside the command the path
            # is usually relative to the project root
            else [Path(event.get("cwd") or ROOT) / raw, ROOT / raw]
        )
        text = None
        for path in candidates:
            try:
                text = path.read_text(encoding="utf-8")
                break
            except OSError:
                continue
        if text is None:
            continue
        # a RYNEK WATCH against its dossier row when the report sits in its run
        run = report_run(path)
        dossiers = None if run is None else load_dossiers(
            run, {r.get("sofascore_event_id")
                  for r in checked_reads(reads_block(text))})
        found = findings(text, report_day(path.name), **report_kind(path.name),
                         dossiers=dossiers)
        if found:
            problems.append(f"{raw}:")
            problems += [f"  - {x}" for x in found]
    if not problems:
        return 0
    verifier = any("_weryfikacja" in p for p in paths)
    contract = ("Raport weryfikatora (sofa-verifier.md, Output contract)" if verifier
                else "Raport analityka za płytki (sofa-analysis-core, "
                "references/context-pass.md)")
    print(
        f"{contract} - popraw go i zapisz ponownie pod tą samą ścieżką:\n"
        + "\n".join(problems),
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
