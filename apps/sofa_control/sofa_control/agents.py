"""Agents through ``claude -p`` (plan section 4, variant B' after K0).

K0 measured that ``claude -p --agent X`` runs X as the main thread with CLAUDE.md and
the memory but WITHOUT its preloaded skills (``omitClaudeMd`` / ``skills`` ignored).
So the panel starts a thin dispatcher session (Opus - the verifier has no ``model``
and inherits it) whose only job is one Agent tool call with the prompt verbatim; the
subagent then gets its whole frontmatter. The mechanical steps (merge_reads, rebuild,
day_status) stay with the panel.

Never the bare mode (it skips the report-check hook); stdin is /dev/null (K0: without it
claude waits 3 s and writes a warning into the stream).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import Settings

DISPATCHER_MODEL = "opus"
DEFAULT_BUDGET_USD = {"sofa-verifier": 15.0, "diagnose": 2.0}

DISPATCH_TEMPLATE = (
    "You are a dispatcher for the Sofa Control panel. Call the Agent tool exactly once with "
    'subagent_type "{agent}" and the prompt between the markers below, passed verbatim. Call no other '
    "tool and do nothing else. When the subagent returns, reply with its final message verbatim and "
    "nothing else.\n<<<PROMPT\n{prompt}\nPROMPT>>>"
)


def claude_argv(
    settings: Settings,
    prompt: str,
    *,
    budget_usd: float,
    model: str | None = None,
    tools: str | None = None,
    permission_mode: str = "bypassPermissions",
    session_id: str | None = None,
    resume: str | None = None,
) -> list[str]:
    argv = [str(settings.claude_bin), "-p", prompt, "--output-format", "stream-json", "--verbose",
            "--include-hook-events", "--forward-subagent-text", "--max-budget-usd", f"{budget_usd:.2f}",
            "--permission-mode", permission_mode]
    if model:
        argv += ["--model", model]
    if tools is not None:
        argv += ["--tools", tools]
    if session_id:
        argv += ["--session-id", session_id]
    if resume:
        argv += ["--resume", resume]
    return argv


def dispatcher_argv(settings: Settings, agent: str, prompt: str, budget_usd: float | None = None) -> list[str]:
    return claude_argv(
        settings,
        DISPATCH_TEMPLATE.format(agent=agent, prompt=prompt),
        budget_usd=budget_usd if budget_usd is not None else DEFAULT_BUDGET_USD.get(agent, 10.0),
        model=DISPATCHER_MODEL,
    )


def verification_report_path(settings: Settings, date: str) -> str:
    """sofa-verify.md:17-18: <d>_weryfikacja.md, else the next free _r<n> - never overwrite."""
    day = settings.day_dir(date)
    base = day / f"{date}_weryfikacja.md"
    if not base.exists():
        return str(base.relative_to(settings.repo_root))
    n = 1
    while (day / f"{date}_weryfikacja_r{n}.md").exists():
        n += 1
    return str((day / f"{date}_weryfikacja_r{n}.md").relative_to(settings.repo_root))


def verifier_prompt(date: str, run_id: str | None, report_rel: str, refusal: str | None = None) -> str:
    """sofa-day 8: 'date <D>; run_id <id>; write your report to: <path>' (+ the refusal line on a relaunch)."""
    text = f"date {date}; run_id {run_id or 'unknown'}; write your report to: {report_rel}"
    if refusal:
        text += f"\nmerge_reads refused the previous report - fix this and write a new report: {refusal}"
    return text


@dataclass
class StreamView:
    model: str | None = None
    session_id: str | None = None
    tools: list[str] = field(default_factory=list)
    items: list[tuple[str, str]] = field(default_factory=list)  # (kind, label)
    result: str | None = None
    cost_usd: float | None = None
    is_error: bool | None = None
    num_turns: int | None = None
    bad_lines: int = 0


def parse_stream(text: str) -> StreamView:
    """claude -p --output-format stream-json: one JSON object per line (other lines ignored)."""
    v = StreamView()
    for line in text.splitlines():
        if not line.startswith("{"):
            continue
        try:
            ev: dict[str, Any] = json.loads(line)
        except json.JSONDecodeError:
            v.bad_lines += 1
            continue
        t, sub = ev.get("type"), ev.get("subtype")
        if t == "system" and sub == "init":
            v.model, v.session_id, v.tools = ev.get("model"), ev.get("session_id"), list(ev.get("tools") or [])
            v.items.append(("init", f"model {v.model}"))
        elif t == "system" and sub == "task_started":
            v.items.append(("agent", f"podagent {ev.get('subagent_type')}: {ev.get('description')}"))
        elif t == "system" and sub in ("hook_started", "hook_response"):
            if sub == "hook_response":
                v.items.append(("hook", f"hook {ev.get('hook_name')}"))
        elif t == "assistant":
            sub_agent = ev.get("parent_tool_use_id") is not None
            for c in (ev.get("message") or {}).get("content") or []:
                if c.get("type") == "tool_use":
                    label = _tool_label(c)
                    v.items.append(("tool-sub" if sub_agent else "tool", label))
                elif c.get("type") == "text" and c.get("text"):
                    v.items.append(("text-sub" if sub_agent else "text", str(c["text"])[:400]))
        elif t == "result":
            v.result = ev.get("result")
            v.cost_usd = ev.get("total_cost_usd")
            v.is_error = ev.get("is_error")
            v.num_turns = ev.get("num_turns")
            v.session_id = ev.get("session_id") or v.session_id
    return v


def _tool_label(c: dict[str, Any]) -> str:
    name = str(c.get("name"))
    inp = c.get("input") or {}
    if name == "Bash":
        cmd = str(inp.get("command") or "")
        m = re.search(r"scripts/sofa/(\w+\.py)", cmd)
        return f"skrypt {m.group(1)}" if m else f"Bash: {cmd[:120]}"
    if name in ("Agent", "Task"):
        return f"agent {inp.get('subagent_type')}: {inp.get('description') or ''}"
    if name in ("Read", "Write", "Edit"):
        return f"{name} {inp.get('file_path') or ''}"
    if name in ("Grep", "Glob"):
        return f"{name} {inp.get('pattern') or ''}"
    return name


REPORT_RE = re.compile(r"(runs/sofa/\d{4}-\d{2}-\d{2}/\S+?\.md)")


def report_from_result(result: str | None, date: str, fallback: str | None = None) -> str | None:
    """The report path the agent RETURNED (sofa-day 8 merges that one), else the expected one."""
    if result:
        for m in REPORT_RE.finditer(result):
            if f"/{date}/" in m.group(1):
                return m.group(1).rstrip(".,;:)`'\"")
    return fallback


DIAGNOSE_TEMPLATE = """Read-only diagnosis for the Sofa Control panel (Polish answer, short).
A step of the sofa day failed. Say what happened, the likely cause (with file:line or the
artifact field you read), and what the operator should do according to .claude/commands/sofa-day.md.
You may only read files (Read / Grep / Glob). Never suggest killing a loop, closing Chrome,
running a coupon stage by hand, a refit, or changing the bridge's rate or concurrency settings.

step: {step}
argv: {argv}
exit: {exit}
log: {log}
--- last lines of the log ---
{tail}
--- day_status --date {date} ---
{day_status}
--- sofa-day.md section ---
{section}
"""


def diagnose_argv(settings: Settings, context: dict[str, str]) -> list[str]:
    return claude_argv(
        settings,
        DIAGNOSE_TEMPLATE.format(**context),
        budget_usd=DEFAULT_BUDGET_USD["diagnose"],
        model="sonnet",
        tools="Read,Grep,Glob",
        permission_mode="dontAsk",
    )


def sofa_day_section(settings: Settings, heading_prefix: str) -> str:
    """One '## ' section of sofa-day.md (for the diagnosis context)."""
    path = settings.repo_root / ".claude" / "commands" / "sofa-day.md"
    if not path.exists():
        return ""
    out: list[str] = []
    on = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            on = line[3:].startswith(heading_prefix)
        if on:
            out.append(line)
    return "\n".join(out)[:6000]


def read_report(settings: Settings, rel: str) -> str | None:
    p = (settings.repo_root / rel).resolve()
    roots = [settings.runs_dir, settings.state_dir / "day_runs", settings.state_dir / "settle"]
    if not any(p.is_relative_to(r.resolve()) for r in roots) or p.suffix != ".md" or not p.exists():
        return None
    return p.read_text(encoding="utf-8", errors="replace")


def render_markdown(text: str) -> str:
    from markdown_it import MarkdownIt

    md = MarkdownIt("commonmark", {"html": False}).enable("table")
    return str(md.render(text))


def newest_report(settings: Settings, date: str) -> Path | None:
    day = settings.day_dir(date)
    found = sorted(day.glob(f"{date}_weryfikacja*.md"), key=lambda p: p.stat().st_mtime) if day.is_dir() else []
    return found[-1] if found else None


# ---------------------------------------------------------------- K12: conversations
# /kupon and /sofa-analyze run as a main session (`claude -p "/command args"`), as the
# operator runs them in chat today: the command owns its own steps (read_set, the
# analysts, merge_reads, the rebuild). The panel validates the arguments, holds the day's
# lock while a turn runs, shows the stream and the reports, and sends the operator's
# answers with --resume <session id> (plan section 4, "/kupon to rozmowa").
CONVERSATION_BUDGET_USD = {"kupon": 15.0, "sofa-analyze": 30.0}

WINDOW_RE = re.compile(r"^\d{1,2}(:\d{2})?-\d{1,2}(:\d{2})?$")
TARGET_RE = re.compile(r"^~?\d+(\.\d+)?$")
POSITIONS_RE = re.compile(r"^\d+(\s*,\s*\d+)*$")


class ArgsError(ValueError):
    pass


def kupon_args(form: dict[str, str]) -> str:
    """kupon.md "Arguments": window (required), ~target, xN slips, max N nogi, flags."""
    window = (form.get("window") or "").strip()
    if not WINDOW_RE.match(window):
        raise ArgsError("Okno godzin: H-H albo H:MM-H:MM (czas lokalny), np. 11-13.")
    parts = [window]
    target = (form.get("target") or "").strip()
    if target == "inne":  # the form's "other" chip carries its value in target_custom
        target = (form.get("target_custom") or "").strip()
    target = target.replace(",", ".")
    if target:
        if not TARGET_RE.match(target):
            raise ArgsError("Cel: liczba, np. ~4 albo 5.5.")
        parts.append(target if target.startswith("~") else f"~{target}")
    slips = (form.get("slips") or "").strip()
    if slips and slips != "1":
        if not slips.isdigit() or not 1 <= int(slips) <= 5:
            raise ArgsError("Liczba kuponów: 1-5.")
        parts.append(f"x{int(slips)}")
    max_legs = (form.get("max_legs") or "").strip()
    if max_legs:
        if not max_legs.isdigit() or not 1 <= int(max_legs) <= 20:
            raise ArgsError("Limit nóg: 1-20.")
        parts.append(f"max {int(max_legs)} nogi")
    for flag, word in (("builders", "buildery"), ("safest", "pewny"), ("no_shaky", "bez chwiejnych")):
        if form.get(flag) in ("on", "1", "true"):
            parts.append(word)
    return " ".join(parts)


def analyze_args(date: str, form: dict[str, str]) -> str:
    """sofa-analyze.md 0: <day> [okno <od>-<do>] [dodatkowo: <n>, ...] [sekcja [N]]."""
    parts = [date]
    window = (form.get("window") or "").strip()
    if window:
        if not WINDOW_RE.match(window):
            raise ArgsError("Okno: H-H albo H:MM-H:MM (czas lokalny), np. 14-17.")
        parts.append(f"okno {window}")
    extra = (form.get("extra") or "").strip()
    if extra:
        if not POSITIONS_RE.match(extra):
            raise ArgsError("Dodatkowo: numery pozycji kuponu po przecinku, np. 12, 40.")
        parts.append(f"dodatkowo: {extra}")
    if form.get("section") in ("on", "1", "true"):
        n = (form.get("section_n") or "").strip()
        if n and not n.isdigit():
            raise ArgsError("Sekcja: liczba meczów.")
        parts.append(f"sekcja {n}".strip())
    return " ".join(parts)


def conversation_argv(settings: Settings, command: str, args: str, session_id: str) -> list[str]:
    return claude_argv(settings, f"/{command} {args}".strip(), budget_usd=CONVERSATION_BUDGET_USD[command],
                       session_id=session_id)


def reply_argv(settings: Settings, command: str, text: str, session_id: str) -> list[str]:
    return claude_argv(settings, text, budget_usd=CONVERSATION_BUDGET_USD[command], resume=session_id)


def reports_since(settings: Settings, date: str, since: float) -> list[str]:
    """The day's .md reports written during a conversation (analysts' / verifier's)."""
    day = settings.day_dir(date)
    if not day.is_dir():
        return []
    found = [p for p in day.glob(f"{date}_*.md") if p.stat().st_mtime >= since - 60]
    return [str(p.relative_to(settings.repo_root)) for p in sorted(found, key=lambda p: p.stat().st_mtime)]
