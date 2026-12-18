"""The KUPON pdf + html copy on the operator's iCloud Drive
(bet.sofa.icloud_sync): every render replaces it, a scratch runs dir never
reaches it, a failure never raises; day_status compares it byte for byte."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from bet.sofa import icloud_sync as ic
from scripts.sofa import build_coupon_html
from scripts.sofa.day_status import NOT_CHECKED, OK, WARN, icloud_check

D = "2026-10-25"


def _day(runs: Path, pdf: bytes = b"%PDF-1", html: bytes = b"<html>") -> Path:
    run = runs / D
    run.mkdir(parents=True, exist_ok=True)
    (run / f"KUPON_{D}.pdf").write_bytes(pdf)
    (run / f"KUPON_{D}.html").write_bytes(html)
    return run


def test_day_folder_is_the_operators_layout() -> None:
    assert ic.day_folder("2026-10-05") == "05.10.2026"


def test_scratch_runs_dir_never_reaches_icloud(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ic.ENV)
    _day(tmp_path / "runs")
    res = ic.sync_day(tmp_path / "runs", D)
    assert res.status == ic.SKIPPED and "not the real" in res.detail


def test_empty_env_is_off(tmp_path: Path) -> None:  # conftest sets it empty
    _day(tmp_path / "runs")
    assert ic.sync_day(tmp_path / "runs", D).status == ic.SKIPPED


def test_every_render_replaces_the_copy(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cloud = tmp_path / "cloud"
    monkeypatch.setenv(ic.ENV, str(cloud))
    runs = tmp_path / "runs"
    run = _day(runs, b"%PDF-old", b"<old>")
    os.utime(run / f"KUPON_{D}.pdf", (1_700_000_000, 1_700_000_000))
    first = ic.sync_day(runs, D)
    dest = cloud / "25.10.2026"
    assert first.status == ic.OK and set(first.copied) == {
        f"KUPON_{D}.pdf", f"KUPON_{D}.html"}
    assert (dest / f"KUPON_{D}.pdf").read_bytes() == b"%PDF-old"
    assert (dest / f"KUPON_{D}.pdf").stat().st_mtime == 1_700_000_000
    _day(runs, b"%PDF-rebuilt", b"<rebuilt>")
    assert ic.sync_day(runs, D).status == ic.OK
    assert (dest / f"KUPON_{D}.pdf").read_bytes() == b"%PDF-rebuilt"
    assert (dest / f"KUPON_{D}.html").read_bytes() == b"<rebuilt>"
    assert sorted(p.name for p in dest.iterdir()) == [
        f"KUPON_{D}.html", f"KUPON_{D}.pdf"]  # no partial left behind


def test_no_render_no_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ic.ENV, str(tmp_path / "cloud"))
    (tmp_path / "runs" / D).mkdir(parents=True)
    assert ic.sync_day(tmp_path / "runs", D).status == ic.SKIPPED
    assert not (tmp_path / "cloud").exists()


def test_a_failed_copy_is_failed_not_a_crash(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cloud = tmp_path / "cloud"
    cloud.mkdir()
    (cloud / "25.10.2026").write_text("a file where the folder goes")
    monkeypatch.setenv(ic.ENV, str(cloud))
    _day(tmp_path / "runs")
    assert ic.sync_day(tmp_path / "runs", D).status == ic.FAILED


def test_day_status_compares_the_copy(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runs = tmp_path / "runs"
    _day(runs)
    assert icloud_check(runs, D).status == NOT_CHECKED  # env off
    cloud = tmp_path / "cloud"
    monkeypatch.setenv(ic.ENV, str(cloud))
    assert icloud_check(runs, D).status == WARN  # never copied
    ic.sync_day(runs, D)
    assert icloud_check(runs, D).status == OK
    _day(runs, b"%PDF-rebuilt-but-not-copied")
    check = icloud_check(runs, D)
    assert check.status == WARN and f"KUPON_{D}.pdf differs" in check.detail
    (cloud / "25.10.2026" / f"KUPON_{D}.pdf").unlink()
    (cloud / "25.10.2026" / f".KUPON_{D}.pdf.icloud").write_bytes(b"")
    assert "evicted" in icloud_check(runs, D).detail


def test_html_render_alone_refreshes_the_copy(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    cloud = tmp_path / "cloud"
    monkeypatch.setenv(ic.ENV, str(cloud))
    runs = tmp_path / "runs"
    run = _day(runs)
    (run / "11_coupon.json").write_text("{}")

    def page(run_dir: Path, doc: object, date: str, results: object = None) -> Path:
        out = run_dir / f"KUPON_{date}.html"
        out.write_text("<new page>")
        return out

    monkeypatch.setattr(build_coupon_html, "write_html", page)
    monkeypatch.setattr(sys, "argv", ["x", "--date", D, "--runs-dir", str(runs)])
    assert build_coupon_html.main() == 0
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out["icloud"]["status"] == ic.OK
    assert (cloud / "25.10.2026" / f"KUPON_{D}.html").read_text() == "<new page>"
    # a day marked with results keeps them in the page (and in the copy) and
    # keeps the page's mtime - a view, not a print
    seen: list[object] = []

    def marked(run_dir: Path, doc: object, date: str, results: object = None) -> Path:
        seen.append(results)
        return page(run_dir, doc, date)

    monkeypatch.setattr(build_coupon_html, "write_html", marked)
    (run / "13_results.json").write_text(json.dumps({"schema": "CouponResults.v1"}))
    html = run / f"KUPON_{D}.html"
    os.utime(html, (1_000_000, 1_000_000))
    assert build_coupon_html.main() == 0
    assert seen == [{"schema": "CouponResults.v1"}]
    assert html.stat().st_mtime == 1_000_000


# --- the chat slip handed over by /kupon (operator 2026-12-18) -------------

def _slip(runs: Path, hhmm: str = "2026", verdict: bool = True) -> Path:
    slips = runs / D / "slips"
    slips.mkdir(parents=True, exist_ok=True)
    (slips / f"{hhmm}.md").write_text("**Dzień daje 2 z 2 kuponów**\n")
    if verdict:
        (slips / f"{hhmm}_ocena.md").write_text("# Ocena\n- BIORĘ\n")
    (slips / f"{hhmm}.json").write_text("{}")
    return slips


def test_slip_goes_to_the_days_chat_folder(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cloud = tmp_path / "cloud"
    monkeypatch.setenv(ic.ENV, str(cloud))
    slips = _slip(tmp_path / "runs")
    _slip(tmp_path / "runs", "1944")  # a draft round of the same evening
    res = ic.sync_slip(tmp_path / "runs", D, "2026")
    dest = cloud / "25.10.2026" / ic.CHAT_FOLDER
    assert res.status == ic.OK and res.copied == ("2026.md", "2026_ocena.md")
    assert sorted(p.name for p in dest.iterdir()) == ["2026.md", "2026_ocena.md"]
    assert (dest / "2026.md").read_bytes() == (slips / "2026.md").read_bytes()
    assert not (cloud / "25.10.2026" / f"KUPON_{D}.pdf").exists()


def test_slip_without_verdict_still_copies_and_says_so(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ic.ENV, str(tmp_path / "cloud"))
    _slip(tmp_path / "runs", verdict=False)
    res = ic.sync_slip(tmp_path / "runs", D, "2026")
    assert res.status == ic.OK and res.copied == ("2026.md",)
    assert "no 2026_ocena.md" in res.detail


def test_slip_missing_or_bad_id_fails_and_scratch_skips(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ic.ENV)
    _slip(tmp_path / "runs")
    assert ic.sync_slip(tmp_path / "runs", D, "2026").status == ic.SKIPPED
    monkeypatch.setenv(ic.ENV, str(tmp_path / "cloud"))
    assert ic.sync_slip(tmp_path / "runs", D, "0915").status == ic.FAILED
    assert ic.sync_slip(tmp_path / "runs", D, "../x").status == ic.FAILED


def test_slip_copy_that_differs_is_failed(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ic.ENV, str(tmp_path / "cloud"))
    _slip(tmp_path / "runs")
    real = ic._md5
    calls: list[Path] = []

    def flaky(path: Path) -> str:
        calls.append(path)
        return "x" if "cloud" in str(path) else real(path)

    monkeypatch.setattr(ic, "_md5", flaky)
    res = ic.sync_slip(tmp_path / "runs", D, "2026")
    assert res.status == ic.FAILED and "differs" in res.detail and calls


def test_sync_slip_script_exit_codes(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    from scripts.sofa import sync_slip_icloud
    monkeypatch.setenv(ic.ENV, str(tmp_path / "cloud"))
    _slip(tmp_path / "runs")
    argv = ["--date", D, "--runs-dir", str(tmp_path / "runs")]
    assert sync_slip_icloud.main(argv + ["--slip", "2026"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == ic.OK
    assert sync_slip_icloud.main(argv + ["--slip", "1111"]) == 2
    monkeypatch.setenv(ic.ENV, "")
    assert sync_slip_icloud.main(argv + ["--slip", "2026"]) == 1
