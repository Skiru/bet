"""Rule guards (plan section 8): tests, not promises."""

from __future__ import annotations

import re
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
CODE = sorted([*(APP / "sofa_control").rglob("*.py"), *(APP / "probes").glob("*.py")])

# Modules allowed to send a signal - only to the panel's own agent / read-only jobs
# (plan D5); never to a loop, Chrome or a writing job.
SIGNAL_ALLOWED: set[str] = {"jobs.py"}


def _texts() -> list[tuple[Path, str]]:
    return [(p, p.read_text(encoding="utf-8")) for p in CODE]


def test_code_exists() -> None:
    assert len(CODE) >= 5


def test_never_reads_env_files() -> None:
    for path, text in _texts():
        assert not re.search(r"""["'][^"']*\.env["']""", text), path
        assert "settings.local.json" not in text, path


def test_never_uses_bare() -> None:
    for path, text in _texts():
        assert "--bare" not in text, path
        assert "--disable-slash-commands" not in text, path


def test_bridge_knobs_only_in_protected_list() -> None:
    for path, text in _texts():
        for knob in ("SOFA_TARGET_RPS", "SOFA_MAX_CONCURRENCY", "SOFA_NOW", "MIN_INTERVAL_MS"):
            for line in text.splitlines():
                if knob in line:
                    assert path.name == "pipeline.py" and "PROTECTED_ENV" in line, (path, line)


def test_signals_only_in_allowed_modules() -> None:
    for path, text in _texts():
        if re.search(r"\bos\.kill\(|\bkillpg\(|send_signal\(|\.terminate\(\)|\.kill\(\)", text):
            assert path.name in SIGNAL_ALLOWED, path


def test_no_database_of_the_pipeline() -> None:
    for path, text in _texts():
        assert "sofa.db" not in text, path
