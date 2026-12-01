"""Regression tests of the harness audit 2026-12-01 (report_check, merge,
analyses, the report hook)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from bet.sofa import analyses
from bet.sofa.report_check import (
    STRICT_REMOVALS_DATE,
    findings,
    reads_block,
    stale_web_only,
    vetoes_block,
)
from scripts.sofa import merge_reads

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / ".claude" / "hooks" / "check_analyst_report.py"

LEG = {"sofascore_event_id": 1, "market": "corners_total", "subject": "",
       "line": 7.5, "direction": "OVER", "author": "analyst"}


def watch(reason: str, **over: object) -> dict[str, object]:
    return {**LEG, "verdict": "WATCH", "reason": reason, **over}


def test_a_block_under_another_label_is_still_checked() -> None:
    """merge_reads takes any ```json fence and classifies it by its entries;
    the check read only "```json reads" - another label skipped every rule."""
    bare = watch("forma słaba")
    for fence in ("```json", "```json  reads", "``` json reads", "```json\treads",
                  "  ```json reads (pass 2)"):
        text = f"# r\n\n{fence}\n{json.dumps([bare])}\n```\n"
        assert reads_block(text) == [bare], fence
        assert any(f.startswith("USUNIĘCIE BEZ FAKTU")
                   for f in findings(text, "2026-11-30")), fence
    veto = {"sofascore_event_id": 1, "market": "corners_total",
            "reason_class": "CONTEXT", "reason": "forma"}
    assert vetoes_block(f"```json\n{json.dumps([veto])}\n```\n") == [veto]


def test_a_removal_names_its_leg_from_the_strict_date() -> None:
    """A null market / subject / direction removed every rung of the match
    (22 such reads 10-13..11-30); a null line stays legal (legs carry one)."""
    reason = "[WEB: x.pl, publ. 2026-12-02, fetched] kontuzja bramkarza"
    for key in ("market", "subject", "direction"):
        text = f"```json reads\n{json.dumps([watch(reason, **{key: None})])}\n```\n"
        assert any(f.startswith("USUNIĘCIE SZEROKIE")
                   for f in findings(text, STRICT_REMOVALS_DATE)), key
        assert not any(f.startswith("USUNIĘCIE SZEROKIE")
                       for f in findings(text, "2026-12-01")), key
    text = f"```json reads\n{json.dumps([watch(reason, line=None)])}\n```\n"
    assert not any(f.startswith("USUNIĘCIE SZEROKIE")
                   for f in findings(text, STRICT_REMOVALS_DATE))


def test_a_web_fact_older_than_the_price_removes_nothing() -> None:
    day = "2026-12-05"
    old = "[WEB: x.pl, publ. 2026-11-28, fetched] kontuzja"
    assert stale_web_only(old, day)
    assert not stale_web_only("[WEB: x.pl, publ. 2026-12-04, fetched] kontuzja", day)
    assert not stale_web_only("[WEB: x.pl, publ. dziś, fetched] kontuzja", day)
    assert not stale_web_only(old + "; DEFEKT: zła kadra", day)
    assert not stale_web_only(old + "; [WEB: y.pl, publ. 2026-12-05] skład", day)
    text = f"```json reads\n{json.dumps([watch(old)])}\n```\n"
    assert any(f.startswith("FAKT STARSZY NIŻ CENA") for f in findings(text, day))
    assert not any(f.startswith("FAKT STARSZY NIŻ CENA")
                   for f in findings(text, "2026-11-30"))


def test_merge_refuses_the_new_findings_and_a_match_wide_keep() -> None:
    assert "USUNIĘCIE SZEROKIE".startswith(merge_reads.BLOCKING_FINDINGS)
    assert "FAKT STARSZY NIŻ CENA: x".startswith(merge_reads.BLOCKING_FINDINGS)
    assert "KEEP ZBIORCZY: x".startswith(merge_reads.STRICT_BLOCKING)
    assert not "KEEP ZBIORCZY: x".startswith(merge_reads.BLOCKING_FINDINGS)


def test_a_full_pass_citing_earlier_findings_is_no_delta() -> None:
    full = ("### A - B · sofa:7\n**W skrócie:** gospodarz przy piłce.\n"
            "**Dossier.** forma 3/5.\n**Kontekst (web).** bez zmian "
            "[wcześniej: r1.md, 08:00Z] - kontuzja potwierdzona.\n")
    assert analyses.split_sections(full)[0]["delta"] is False
    delta = ("### A - B · sofa:7\n**W skrócie:** nic nowego.\n"
             "[wcześniej: r1.md, 08:00Z]\n**Kontekst (web).** delta: nic.\n")
    assert analyses.split_sections(delta)[0]["delta"] is True


def run_hook(command: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps({"tool_name": "Bash", "tool_input": {"command": command},
                          "cwd": str(cwd)}),
        capture_output=True, text=True, timeout=30,
        env={"CLAUDE_PROJECT_DIR": str(ROOT), "PATH": "/usr/bin:/bin"},
    )


def test_the_hook_sees_every_way_a_report_is_written(tmp_path: Path) -> None:
    path = tmp_path / "2026-11-30_analiza_football_1.md"
    block = json.dumps([watch("forma słaba")])
    path.write_text(f"# r\n\n```json reads\n{block}\n```\n")
    for command in (
        f"tee -a {path} <<'MD'\nx\nMD",
        f"R={path}; cat > \"$R\" <<'MD'\nx\nMD",
        f"cp /tmp/draft.md {path}",
        f"sed -i '' 's/a/b/' {path}",
        f"python3 - <<'PY'\nopen(p,'w').write(x)  # {path}\nPY",
    ):
        done = run_hook(command, tmp_path)
        assert done.returncode == 2 and "USUNIĘCIE BEZ FAKTU" in done.stderr, command
    # reading it, or the merge reporting its own findings, is no write
    assert run_hook(f"grep -c WATCH {path}", tmp_path).returncode == 0
    merge = f"python scripts/sofa/merge_reads.py --report {path} 2>&1 | tail -3"
    assert run_hook(merge, tmp_path).returncode == 0


def test_the_icloud_warn_names_the_copy_not_a_print(tmp_path: Path) -> None:
    """A WARN that names build_coupon_pdf.py sends the operator to a print by
    hand (a print record, no results colours); the copy is the html script's."""
    import inspect

    from scripts.sofa import day_status

    source = inspect.getsource(day_status.icloud_check)
    assert "build_coupon_html.py --date" in source
    assert "build_coupon_pdf.py" not in source
