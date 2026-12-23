"""The harness's cost and determinism guards (audit 2026-12-01).

What a session pays for before it does any work: the main session and every
general-purpose subagent load CLAUDE.md on every turn; a sofa agent loads its
own body plus the full SKILL.md of every preloaded skill. Measured on the
transcripts 11-01..11-30: CLAUDE.md at 82 KB was ~22k tokens of a 69-87k
starting context, and 58% of the month's spend ran in those two session
kinds. These budgets stop the context regrowing unnoticed.

A sofa agent's effort is pinned in its frontmatter: an agent without one
inherits the session's, and the verifier ran 9 of 35 times at `low` because
the operator's session did - an adversarial check whose depth depended on how
the day was started. `maxTurns` is the runaway stop (about twice the longest
run measured), never a work limit.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CLAUDE_DIR = ROOT / ".claude"
AGENTS = sorted((CLAUDE_DIR / "agents").glob("sofa-*.md"))

CLAUDE_MD_MAX_BYTES = 30_000  # 26.2 KB on 2026-12-01 (was 82 KB)
# body + every preloaded SKILL.md; football analyst 77 KB on 2026-12-01
AGENT_PRELOAD_MAX_BYTES = 85_000
AGENT_MODEL = "claude-opus-5-6"  # operator, 2026-12-23
EFFORTS = {"low", "medium", "high", "xhigh", "max"}


def _front(path: Path) -> tuple[dict[str, object], str]:
    text = path.read_text(encoding="utf-8")
    _, head, body = text.split("---\n", 2)
    return yaml.safe_load(head), body


def test_claude_md_stays_inside_its_budget() -> None:
    size = (ROOT / "CLAUDE.md").stat().st_size
    assert size <= CLAUDE_MD_MAX_BYTES, (
        f"CLAUDE.md is {size} bytes (budget {CLAUDE_MD_MAX_BYTES}): it is paid on "
        "every main-session and general-purpose subagent turn. Put the detail in "
        ".claude/skills/sofa-pipeline/references/coupon-rules.md and keep the "
        "rule in one line here."
    )


def test_claude_md_points_to_the_detail_it_was_cut_from() -> None:
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    ref = ".claude/skills/sofa-pipeline/references/coupon-rules.md"
    assert ref in text
    detail = (ROOT / ref).read_text(encoding="utf-8")
    for heading in ("### Confidence", "### What prints", "### Measured sports",
                    "## Settlement and the ledger", "### Artifacts of a day"):
        assert heading in detail, f"{ref} lost its section {heading!r}"


@pytest.mark.parametrize("path", AGENTS, ids=lambda p: p.stem)
def test_a_sofa_agent_pins_its_effort_and_a_turn_stop(path: Path) -> None:
    front, _ = _front(path)
    assert front.get("omitClaudeMd") is True, (
        f"{path.name}: a sofa agent's contract is its skill, not CLAUDE.md "
        "(26 KB more on every turn)"
    )
    assert front.get("effort") in EFFORTS, (
        f"{path.name}: no pinned effort - it inherits the session's, so its "
        "depth depends on how the operator started the session"
    )
    assert front.get("model") == AGENT_MODEL, (
        f"{path.name}: model {front.get('model')!r} - every sofa agent runs on "
        f"{AGENT_MODEL}; without the line it inherits the session's"
    )
    turns = front.get("maxTurns")
    assert isinstance(turns, int) and 40 <= turns <= 400, (
        f"{path.name}: maxTurns {turns!r} - a runaway stop about twice the "
        "longest measured run, never a work limit"
    )


@pytest.mark.parametrize("path", AGENTS, ids=lambda p: p.stem)
def test_a_sofa_agent_starts_inside_its_context_budget(path: Path) -> None:
    front, body = _front(path)
    size = len(body.encode("utf-8"))
    for skill in front.get("skills") or []:
        size += (CLAUDE_DIR / "skills" / str(skill) / "SKILL.md").stat().st_size
    assert size <= AGENT_PRELOAD_MAX_BYTES, (
        f"{path.name} starts with {size} bytes of body + preloaded skills "
        f"(budget {AGENT_PRELOAD_MAX_BYTES}); move detail into references/ "
        "that the agent reads on demand"
    )


def test_the_report_hook_is_wired_and_bounded() -> None:
    settings = json.loads((CLAUDE_DIR / "settings.json").read_text("utf-8"))
    hooks = [
        h
        for entry in settings["hooks"]["PostToolUse"]
        if entry.get("matcher") == "Bash"
        for h in entry["hooks"]
    ]
    assert hooks, "the analyst-report depth check is not wired"
    for hook in hooks:
        assert "check_analyst_report.py" in hook["command"]
        assert 0 < hook.get("timeout", 600) <= 30, (
            "a PostToolUse hook runs after every Bash call; the default "
            "timeout is 600 s"
        )
    assert (CLAUDE_DIR / "hooks" / "check_analyst_report.py").exists()
