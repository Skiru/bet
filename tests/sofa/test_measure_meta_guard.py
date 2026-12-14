"""scripts/sofa/measure_meta.py - the guards of the metadata study
(docs/sofa/evidence/meta_prereg_2026-12-14.md s.13, s.15 G1b-G4): dev stages
refuse exam rows, the seal of exam outcomes, the looks log (max 3 runs), the
global freeze of 25 statuses, and every refusal of `exam`. A throwaway git
repository in tmp_path; synthetic data; no database, no network."""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from scripts.sofa import measure_meta as mm
from tests.sofa.test_measure_meta import SPEC_F1, FakeAdapter, fake_frame


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def commit_all(repo: Path, msg: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def study(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> mm.Study:
    monkeypatch.setattr(mm, "REPS", 100)
    repo = tmp_path / "repo"
    (repo / "scripts/sofa").mkdir(parents=True)
    (repo / "docs/sofa/evidence").mkdir(parents=True)
    (repo / mm.PREREG).write_text("spec\n")
    (repo / "scripts/sofa/measure_meta.py").write_text("# core\n")
    git(repo, "init", "-q")
    sha = commit_all(repo, "spec")
    return mm.Study(
        root=tmp_path / "study",
        repo=repo,
        exam_log=repo / "docs/sofa/evidence/meta_exam_log.md",
        frozen_dir=repo / "docs/sofa/evidence/meta_2026-12-14_frozen",
        spec_sha=sha,
    )


def develop_f1(study: mm.Study, adapter: FakeAdapter) -> dict[str, Any]:
    mm.cmd_baseline(study, adapter, "F1")
    mm.cmd_features(study, adapter, "F1")
    fit = mm.cmd_fit(study, adapter, "F1", "K")
    return mm.write_frozen(study, SPEC_F1, fit, {})


def not_submitted(study: mm.Study, families: list[str]) -> None:
    for f in families:
        mm.write_json(study.path(f, "not_submitted"), {"family": f, "reason": "test"})


def freeze(study: mm.Study, adapter: FakeAdapter) -> str:
    develop_f1(study, adapter)
    not_submitted(study, [f for f in mm.FAMILIES if f not in ("F1", "H1")])
    mm.build_freeze(study)
    return commit_all(study.repo, "freeze")


# --------------------------------------------------------------------------
# G2: development stages never take an exam row
def test_dev_stages_refuse_exam_rows() -> None:
    ad = FakeAdapter(per_month=3)
    frame, x, y = fake_frame(ad)
    assert (frame.split == "exam").any()
    labels = ad.clusters("F1")
    with pytest.raises(mm.ExamLeakError):
        mm.walk_forward(SPEC_F1, frame, x, y)
    with pytest.raises(mm.ExamLeakError):
        mm.final_fit(SPEC_F1, frame, x, y)
    with pytest.raises(mm.ExamLeakError):
        mm.run_dev(SPEC_F1, frame, {None: x}, y)
    with pytest.raises(mm.ExamLeakError):
        mm.dev_delta(SPEC_F1, frame, frame.centre, frame.centre, y, labels)
    with pytest.raises(mm.ExamLeakError):
        mm.placebo_null(SPEC_F1, frame, x, [x], y, labels)


def test_score_stage_refuses_exam_rows(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    mm.cmd_baseline(study, ad, "F1")
    mm.cmd_features(study, ad, "F1")
    mm.cmd_fit(study, ad, "F1", "K")
    full = mm.load_frame(study.path("F1", "baseline", ext="npz"))
    rows = np.arange(len(full))  # every row, exam included
    mm.save_array(
        study.path("F1", "arms", "K", "npz"),
        row=rows,
        c_r=full.centre,
        c_c=full.centre,
        month=np.zeros(len(full), dtype=np.int64),
    )
    with pytest.raises(mm.ExamLeakError):
        mm.cmd_score(study, ad, "F1", "K")


# --------------------------------------------------------------------------
# G2: the seal of exam outcomes
def test_baseline_seals_exam_outcomes_and_never_rewrites_them(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    out = mm.cmd_baseline(study, ad, "F1")
    assert out["outcomes"]["exam"] > 0 and out["outcomes"]["dev"] > 0
    p = study.path("F1", "y_exam", ext="npz")
    assert mm.guard.is_sealed(p)
    assert mm.dev_problems(study) == []
    with np.load(study.path("F1", "y_dev", ext="npz")) as z:
        dev_rows = set(z["row"].tolist())
    frame = mm.load_frame(study.path("F1", "baseline", ext="npz"))
    assert all(frame.split[i] in ("burnin", "dev") for i in dev_rows)
    before = {
        q.name: mm.md5(q)
        for q in (study.root / "football").glob("*_F1.npz")
        if not mm.guard.is_sealed(q)
    }
    with pytest.raises(mm.GuardRefusalError, match="sealed"):
        mm.cmd_baseline(study, ad, "F1")
    after = {
        q.name: mm.md5(q)
        for q in (study.root / "football").glob("*_F1.npz")
        if not mm.guard.is_sealed(q)
    }
    assert before == after  # refused before writing anything


def test_fit_refuses_on_a_broken_seal(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    mm.cmd_baseline(study, ad, "F1")
    mm.cmd_features(study, ad, "F1")
    os.chmod(study.path("F1", "y_exam", ext="npz"), 0o644)
    assert any("seal broken" in p for p in mm.dev_problems(study))
    with pytest.raises(mm.GuardRefusalError):
        mm.cmd_fit(study, ad, "F1", "K")


def test_source_md5_change_is_a_dev_problem(study: mm.Study, tmp_path: Path) -> None:
    src = tmp_path / "marginal.pkl"
    src.write_bytes(b"tape")
    mm.record_sources(study, [src])
    assert mm.dev_problems(study) == []
    src.write_bytes(b"tape2")
    assert mm.dev_problems(study)


# --------------------------------------------------------------------------
# G3: looks, at most three runs
def test_looks_log_allows_three_runs_and_refuses_a_fourth(study: mm.Study) -> None:
    mm.log_look(study, "F1", 1, "U", "boot", 10, -1e-4, [-2e-4, 1e-5])
    mm.log_look(study, "F1", 1, "U", "placebo", 10, -1e-4, None)
    with pytest.raises(mm.GuardRefusalError):  # run 2 needs a classified change
        mm.log_look(study, "F1", 2, "K", "boot", 10, -1e-4, None)
    mm.log_look(study, "F1", 2, "K", "boot", 10, -1e-4, None, "leak fix", "a")
    with pytest.raises(mm.GuardRefusalError):  # going back
        mm.log_look(study, "F1", 1, "K", "boot", 10, -1e-4, None)
    mm.log_look(study, "F1", 3, "K", "boot", 10, -1e-4, None, "grid", "b")
    with pytest.raises(mm.GuardRefusalError):
        mm.log_look(study, "F1", 4, "K", "boot", 10, -1e-4, None, "x", "a")
    with pytest.raises(mm.GuardRefusalError):  # skipping a run number
        mm.log_look(study, "F2", 2, "K", "boot", 10, -1e-4, None, "x", "a")
    recs = mm.read_jsonl(study.looks)
    assert [r["run"] for r in recs] == [1, 1, 2, 3]
    assert all("code_sha" in r and "delta" in r for r in recs)


# --------------------------------------------------------------------------
# G1b: the global freeze
def test_freeze_refuses_without_25_statuses(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    develop_f1(study, ad)
    with pytest.raises(mm.GuardRefusalError):
        mm.build_freeze(study)
    not_submitted(study, [f for f in mm.FAMILIES if f not in ("F1", "H1")])
    doc = mm.build_freeze(study)
    st = doc["families"]
    assert set(st) == set(mm.FAMILIES)
    assert st["F1"]["status"] == "FROZEN" and st["H1"]["status"] == "NO_EXAM"
    assert st["F2"]["status"] == "NOT_SUBMITTED"
    committed = study.frozen_dir / "frozen_F1.json"
    assert mm.md5(committed) == st["F1"]["md5"]


def test_freeze_records_f7_pooled_into_f5(study: mm.Study) -> None:
    for f in ("F5", "F7"):
        mm.write_json(
            study.path(f, "frozen"),
            {"family": f, "pooled_into": "F5" if f == "F7" else None},
        )
    not_submitted(study, [f for f in mm.FAMILIES if f not in ("F5", "F7", "H1")])
    st = mm.build_freeze(study)["families"]
    assert st["F7"]["status"] == "POOLED_INTO_F5" and st["F5"]["pooled_with"] == "F7"


def test_report_pools_only_f7_into_f5(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    ad.specs["F6"] = SPEC_F1
    with pytest.raises(mm.GuardRefusalError, match="only pooling"):
        mm.cmd_report(study, ad, "F6", True, "F5", True)
    assert not study.root.exists()  # refused before reading or writing anything


def test_report_pools_f7_only_when_s5_alone_fails(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=6)
    spec7 = dataclasses.replace(SPEC_F1, family="F7")
    ad.specs = {"F7": spec7}
    mm.cmd_baseline(study, ad, "F7")
    mm.cmd_features(study, ad, "F7")
    mm.cmd_fit(study, ad, "F7", "K")
    mm.cmd_boot(study, ad, "F7", "K", 1, "", "")
    mm.cmd_placebo(study, ad, "F7", 3)  # S1 cannot pass with 3 draws
    with pytest.raises(mm.GuardRefusalError, match="S5 alone"):
        mm.cmd_report(study, ad, "F7", True, "F5", True)
    doc = mm.cmd_report(study, ad, "F7", True, None, True)
    assert doc["gates"]["S1"]["pass"] is False
    assert study.path("F7", "not_submitted").exists()
    assert not study.path("F7", "frozen").exists()
    assert "Rodzina F7" in (study.root / "football/raport_F7.md").read_text()


def test_count_needs_no_outcomes(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    mm.cmd_baseline(study, ad, "F1")
    mm.cmd_features(study, ad, "F1")
    study.path("F1", "y_dev", ext="npz").unlink()
    entry = mm.cmd_count(study, ad, "F1")
    assert entry["r_f"]["exam"] == pytest.approx(3.0)  # two sides + the total
    doc = json.loads((study.root / "counts.json").read_text())
    assert doc["F1"]["cells"]["exam|market:corners_for"]["rows"] > 0
    assert "exposed_exam_primary" not in entry  # no fit yet -> no frozen bucket


def test_cli_runs_the_dev_chain_on_a_study_root(
    study: mm.Study, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ad = FakeAdapter(per_month=4)
    monkeypatch.setattr(mm, "load_adapter", lambda sport: ad)
    root = ["--study-root", str(study.root)]
    common = ["--sport", "football", "--family", "F1", *root]
    for cmd in ("baseline", "features", "fit", "score"):
        assert mm.main([cmd, *common]) == 0
    with pytest.raises(SystemExit):
        mm.main(["boot", *common])  # a look needs its run number (G3)
    assert mm.main(["boot", *common, "--run", "1"]) == 0
    assert mm.main(["count", *common]) == 0
    with pytest.raises(SystemExit):
        mm.main(["fit", "--sport", "hockey", "--family", "F1", *root])
    assert (study.root / "football/score_F1_K.json").exists()
    assert mm.read_jsonl(study.root / "looks.jsonl")[0]["run"] == 1
    capsys.readouterr()


def test_pooled_exam_sums_both_families_rows() -> None:
    parts = []
    for fam, seed in (("F5", 0), ("F7", 1)):
        ad = FakeAdapter(per_month=4, seed=seed)
        spec = dataclasses.replace(SPEC_F1, family=fam)
        full, x, y = fake_frame(ad)
        dev = np.isin(full.split, ("burnin", "dev"))
        fits = mm.final_fit(spec, full.take(dev), x[dev], y[dev])
        ex = full.split == "exam"
        fr = full.take(ex)
        # give the two families disjoint event ids, as two markets of different matches
        fr = dataclasses.replace(
            fr, event_id=fr.event_id + (0 if fam == "F5" else 10_000)
        )
        parts.append(
            (ad, mm.ExamPart(spec, fr, x[ex], fits, 0.5, y[ex], {}, [], [0.1]), fam)
        )
    labels: dict[int, Any] = {}
    for ad, part, fam in parts:
        off = 0 if fam == "F5" else 10_000
        labels.update({e + off: v for e, v in ad.clusters("F1").items()})
    res = mm.evaluate_exam([p for _, p, _ in parts], labels, reps=50)
    n5 = len(set(parts[0][1].frame.event_id.tolist()))
    n7 = len(set(parts[1][1].frame.event_id.tolist()))
    assert res["delta"]["n_events"] == n5 + n7
    assert set(res["parts"]) == {"F5", "F7"}
    assert res["P7"]["pass"] is False  # no placebo draws given


# --------------------------------------------------------------------------
# exam refusals (s.13, s.15)
def test_exam_refuses_without_a_freeze_sha(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    freeze(study, ad)
    with pytest.raises(mm.GuardRefusalError, match="freeze-sha"):
        mm.cmd_exam(study, ad, "F1", "fake", "")
    with pytest.raises(mm.GuardRefusalError, match="holds no"):
        mm.cmd_exam(study, ad, "F1", "fake", study.spec_sha)  # commit without manifest
    with pytest.raises(mm.GuardRefusalError, match="not a commit"):
        mm.cmd_exam(study, ad, "F1", "fake", "deadbeef")


def test_exam_refuses_a_manifest_without_25_statuses(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    freeze(study, ad)
    p = study.frozen_dir / "freeze_manifest.json"
    doc = json.loads(p.read_text())
    del doc["families"]["V2"]
    p.write_text(json.dumps(doc))
    sha = commit_all(study.repo, "broken manifest")
    with pytest.raises(mm.GuardRefusalError, match="25 statuses"):
        mm.cmd_exam(study, ad, "F1", "fake", sha)


def test_exam_fake_then_real_once(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=4)
    sha = freeze(study, ad)
    with pytest.raises(mm.GuardRefusalError, match="NOT_SUBMITTED"):
        mm.cmd_exam(study, ad, "F2", "fake", sha)
    with pytest.raises(mm.GuardRefusalError, match="fake run"):
        mm.cmd_exam(study, ad, "F1", "real", sha)
    fake = mm.cmd_exam(study, ad, "F1", "fake", sha)
    assert fake["mode"] == "fake" and fake["status"] in ("NOT_PASSED", "PASS_EXAM_SEEN")
    assert not study.exam_log.exists()  # a fake run is never logged
    assert mm.guard.is_sealed(study.path("F1", "y_exam", ext="npz"))
    real = mm.cmd_exam(study, ad, "F1", "real", sha)
    assert real["mode"] == "real"
    lines = study.exam_log.read_text().splitlines()
    assert lines[0].startswith("| meta_2026-12-14 | F1 | open | real |")
    assert f"freeze={sha}" in lines[0] and f"spec={study.spec_sha}" in lines[0]
    assert lines[1].startswith("| meta_2026-12-14 | F1 | result |")
    assert mm.guard.is_sealed(study.path("F1", "y_exam", ext="npz"))  # resealed
    with pytest.raises(mm.GuardRefusalError, match="already run"):
        mm.cmd_exam(study, ad, "F1", "real", sha)


def test_exam_refuses_a_dirty_tree(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    sha = freeze(study, ad)
    (study.repo / "scripts/sofa/stray.py").write_text("x = 1\n")
    with pytest.raises(mm.GuardRefusalError, match="dirty"):
        mm.cmd_exam(study, ad, "F1", "fake", sha)


def test_exam_refuses_code_changed_since_the_freeze(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    sha = freeze(study, ad)
    (study.repo / "scripts/sofa/measure_meta.py").write_text("# core v2\n")
    commit_all(study.repo, "after freeze")
    with pytest.raises(mm.GuardRefusalError, match="changed since"):
        mm.cmd_exam(study, ad, "F1", "fake", sha)


def test_exam_refuses_a_changed_prereg(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    sha = freeze(study, ad)
    (study.repo / mm.PREREG).write_text("spec, edited\n")
    commit_all(study.repo, "edit spec")
    with pytest.raises(mm.GuardRefusalError, match="spec_sha"):
        mm.cmd_exam(study, ad, "F1", "fake", sha)


def test_exam_refuses_an_md5_mismatch_of_the_frozen_file(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    sha = freeze(study, ad)
    p = study.path("F1", "frozen")
    doc = json.loads(p.read_text())
    doc["threshold"] = 0.0
    p.write_text(json.dumps(doc))
    with pytest.raises(mm.GuardRefusalError, match="md5"):
        mm.cmd_exam(study, ad, "F1", "fake", sha)


def test_exam_refuses_a_changed_input_file(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    sha = freeze(study, ad)
    p = study.path("F1", "features", "K", "npz")
    with np.load(p) as z:
        x = z["x"] * 2
    mm.save_array(p, x=x)
    with pytest.raises(mm.GuardRefusalError, match="input"):
        mm.cmd_exam(study, ad, "F1", "fake", sha)


def test_exam_refuses_a_family_out_of_order(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    develop_f1(study, ad)
    mm.write_json(study.path("F2", "frozen"), {"family": "F2", "inputs_md5": {}})
    not_submitted(study, [f for f in mm.FAMILIES if f not in ("F1", "F2", "H1")])
    mm.build_freeze(study)
    sha = commit_all(study.repo, "freeze")
    study.fake_runs.parent.mkdir(parents=True, exist_ok=True)
    with study.fake_runs.open("w") as f:
        for fam in ("F1", "F2"):
            f.write(json.dumps({"family": fam, "freeze_sha": sha}) + "\n")
    with pytest.raises(mm.GuardRefusalError, match="out of order"):
        mm.exam_guards(study, "F2", "real", sha)
    mm.exam_guards(study, "F2", "fake", sha)  # fake runs in any order


def test_real_exam_refuses_until_every_frozen_family_had_a_fake(
    study: mm.Study,
) -> None:
    ad = FakeAdapter(per_month=3)
    develop_f1(study, ad)
    mm.write_json(study.path("F2", "frozen"), {"family": "F2", "inputs_md5": {}})
    not_submitted(study, [f for f in mm.FAMILIES if f not in ("F1", "F2", "H1")])
    mm.build_freeze(study)
    sha = commit_all(study.repo, "freeze")
    mm.cmd_exam(study, ad, "F1", "fake", sha)
    with pytest.raises(mm.GuardRefusalError, match="F2"):
        mm.exam_guards(study, "F1", "real", sha)


def test_a_crash_after_opening_is_exam_aborted(
    study: mm.Study, monkeypatch: pytest.MonkeyPatch
) -> None:
    ad = FakeAdapter(per_month=3)
    sha = freeze(study, ad)
    mm.cmd_exam(study, ad, "F1", "fake", sha)

    def boom(*a: Any, **k: Any) -> Any:
        raise RuntimeError("crash")

    monkeypatch.setattr(mm, "evaluate_exam", boom)
    with pytest.raises(RuntimeError):
        mm.cmd_exam(study, ad, "F1", "real", sha)
    log = study.exam_log.read_text()
    assert (
        "| F1 | open | real |" in log and "| F1 | EXAM_ABORTED | RuntimeError |" in log
    )
    assert mm.guard.is_sealed(study.path("F1", "y_exam", ext="npz"))
    with pytest.raises(mm.GuardRefusalError, match="already run"):
        mm.cmd_exam(study, ad, "F1", "real", sha)


def test_exam_refuses_a_broken_seal(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    sha = freeze(study, ad)
    mm.cmd_exam(study, ad, "F1", "fake", sha)
    os.chmod(study.path("F1", "y_exam", ext="npz"), 0o644)
    with pytest.raises(mm.GuardRefusalError, match="seal"):
        mm.cmd_exam(study, ad, "F1", "real", sha)


def test_exam_rows_are_only_the_exam_window(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    sha = freeze(study, ad)
    res = mm.cmd_exam(study, ad, "F1", "fake", sha)
    frame = mm.load_frame(study.path("F1", "baseline", ext="npz"))
    n_exam_events = len(set(frame.event_id[frame.split == "exam"].tolist()))
    assert res["delta"]["n_events"] == n_exam_events


def test_status_names() -> None:
    assert mm.status_of("F2", True) == "PASS"
    assert mm.status_of("F1", True) == "PASS_EXAM_SEEN"
    assert mm.status_of("T3", True) == "PASS_EXAM_SEEN"
    assert mm.status_of("H1", True) == "PASS_K_KICKOFF"
    assert mm.status_of("F2", False) == "NOT_PASSED"
