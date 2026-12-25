"""scripts/sofa/ensure_loops.py: a day's loop ended from outside (2026-12-24,
the machine shut down at 09:14Z) starts again; nothing else is touched."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from scripts.sofa import ensure_loops as el

DAY = "2026-12-24"
CS2 = el.LOOPS[0]


def _nobody(pid_file: Path, date: str, script: str) -> int | None:
    return None


def test_the_day_before_counts_until_its_settle() -> None:
    assert el.days(datetime(2026, 12, 25, 4, 0, tzinfo=UTC)) == [DAY, "2026-12-25"]
    assert el.days(datetime(2026, 12, 25, 6, 0, tzinfo=UTC)) == ["2026-12-25"]


def test_only_a_begun_unfinished_dead_loop_starts(tmp_path: Path) -> None:
    folder = tmp_path / CS2.folder
    folder.mkdir()
    assert el.verdict(tmp_path, CS2, DAY, _nobody) == "never begun"
    (folder / f"daily_{DAY}.log").write_text("STOPPED cs2_daily: SIGTERM\n")
    assert el.verdict(tmp_path, CS2, DAY, _nobody) == "START"
    assert el.verdict(tmp_path, CS2, DAY, lambda *a: 41) == "running (pid 41)"
    (folder / f"daily_{DAY}.done").write_text("")
    assert el.verdict(tmp_path, CS2, DAY, _nobody) == "done"


@pytest.mark.parametrize("dry", [True, False])
def test_main_starts_each_dead_loop_once(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str], dry: bool) -> None:
    started: list[tuple[str, str]] = []
    for loop in el.LOOPS:
        (tmp_path / loop.folder).mkdir()
        (tmp_path / loop.folder / f"daily_{DAY}.log").write_text("")

    class _Config:
        runs_dir = str(tmp_path)

    monkeypatch.setattr(el.SofaConfig, "from_env", lambda: _Config())
    monkeypatch.setattr(el, "now", lambda: datetime(2026, 12, 24, 10, tzinfo=UTC))
    monkeypatch.setattr(el, "live_holder", _nobody)
    monkeypatch.setattr(
        el, "spawn", lambda runs, loop, date: started.append((loop.name, date)) or 5)
    monkeypatch.setattr("sys.argv", ["ensure_loops.py", *(["--dry-run"] if dry else [])])
    assert el.main() == 0
    want = [] if dry else [("cs2_daily", DAY), ("shadow_daily", DAY)]
    assert started == want
    assert ("START\n" if dry else "STARTED pid 5") in capsys.readouterr().out
