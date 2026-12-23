"""scripts/sofa/refresh_line_evidence.py - the morning refresh of the line evidence."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _mod():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location(
        "refresh_line_evidence", REPO / "scripts/sofa/refresh_line_evidence.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["refresh_line_evidence"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_the_sport_fits_never_install_curves(tmp_path: Path) -> None:
    mod = _mod()
    cmds = mod.fit_commands("2026-10-08", tmp_path)
    assert [c[3] for c in cmds] == ["hockey", "basketball", "volleyball", "cs2"]
    for c in cmds:
        assert "--dry-run" in c and "--rows-out" in c
        # --out points into the rows directory, never config/
        assert c[c.index("--out") + 1].startswith(str(tmp_path))


def test_a_failed_sport_keeps_the_newest_earlier_rows(  # type: ignore[no-untyped-def]
        tmp_path: Path, monkeypatch) -> None:
    mod = _mod()
    monkeypatch.setattr(mod, "ROWS_ROOT", tmp_path)
    for d in ("2026-10-06", "2026-10-07", "2026-10-09"):
        (tmp_path / f"rows_before_{d}").mkdir()
    assert mod.previous_rows("2026-10-08").name == "rows_before_2026-10-07"
    assert mod.previous_rows("2026-10-06") is None


def test_a_failed_sport_keeps_this_runs_earlier_rows_not_only_the_day_before(
        tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Review 2026-10-07: the morning refresh unlinked today's rows first, so a
    failing sport fell back to the day before's (older estimator) rows."""
    mod = _mod()
    monkeypatch.setattr(mod, "ROWS_ROOT", tmp_path)
    today = tmp_path / "rows_before_2026-10-08"
    today.mkdir()
    (today / "cs2_superbet_settled.jsonl").write_text("today\n")
    kept = mod.stash_rows(today, ("cs2",))
    assert not (today / "cs2_superbet_settled.jsonl").exists()
    (today / "cs2_superbet_settled.jsonl").write_text("partial\n")  # a failed fit
    mod.restore_rows(today, kept)
    assert (today / "cs2_superbet_settled.jsonl").read_text() == "today\n"


def _rows_dirs(root: Path, *days: str) -> None:
    for d in days:
        (root / f"rows_before_{d}").mkdir()
        (root / f"rows_before_{d}" / "cs2_superbet_settled.jsonl").write_text("x\n")


def test_old_rows_go_but_the_newest_and_the_referenced_stay(
        tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mod = _mod()
    monkeypatch.setattr(mod, "ROWS_ROOT", tmp_path)
    _rows_dirs(tmp_path, "2026-12-07", "2026-12-19", "2026-12-20", "2026-12-21",
               "2026-12-22", "2026-12-23")
    (tmp_path / "rows_before_backup").mkdir()  # not a day's directory
    (tmp_path / "football_sim_lines.jsonl.gz").write_text("x")
    target = tmp_path / "elsewhere"
    target.mkdir()
    (tmp_path / "rows_before_2026-12-01").symlink_to(target)
    assert mod.prune_rows({"rows_before_2026-12-07"}) == [
        "rows_before_2026-12-19", "rows_before_2026-12-20"]
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "elsewhere", "football_sim_lines.jsonl.gz", "rows_before_2026-12-01",
        "rows_before_2026-12-07", "rows_before_2026-12-21", "rows_before_2026-12-22",
        "rows_before_2026-12-23", "rows_before_backup"]
    assert mod.prune_rows(set()) == ["rows_before_2026-12-07"]
    assert mod.prune_rows(set()) == []  # never below the newest three


def test_nothing_is_deleted_when_the_references_are_unknown(
        tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    mod = _mod()
    monkeypatch.setattr(mod, "ROWS_ROOT", tmp_path)
    _rows_dirs(tmp_path, "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04")
    monkeypatch.setattr(mod, "_REPO", tmp_path)  # no git repository here
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    assert mod.referenced_rows_dirs() is None
    assert mod.prune_rows(None) == []
    assert len(list(tmp_path.iterdir())) == 4


def test_a_measurements_default_directory_counts_as_referenced() -> None:
    # the default of measure_stat_forecast_scoreboard.py
    assert "rows_before_2026-12-08" in (_mod().referenced_rows_dirs() or set())
