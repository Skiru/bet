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
        mm.cmd_score(study, ad, "F1", "K", 1)
    assert mm.read_jsonl(study.looks) == []  # refused before any look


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
    # R14: a rebuild is a development rebuild - the sealed file is kept
    st = p.stat()
    out2 = mm.cmd_baseline(study, ad, "F1")
    assert out2["exam_sealed_kept"] and out2["outcomes"]["exam"] == -1
    assert (p.stat().st_mtime_ns, p.stat().st_ino) == (st.st_mtime_ns, st.st_ino)
    assert mm.guard.is_sealed(p) and mm.dev_problems(study) == []
    after = {
        q.name: mm.md5(q)
        for q in (study.root / "football").glob("*_F1.npz")
        if not mm.guard.is_sealed(q)
    }
    assert before == after  # same adapter, same bytes
    # a broken seal still refuses before anything is written
    os.chmod(p, 0o644)
    with pytest.raises(mm.GuardRefusalError, match="seal broken"):
        mm.cmd_baseline(study, ad, "F1")
    os.chmod(p, 0)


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


def test_void_core_runs_do_not_count_and_allow_class_core(study: mm.Study) -> None:
    # R15: runs looked at on a defective core are listed in void_runs.json;
    # they stay in the log, the cap is 3 counted runs, and the run right
    # after a void one may carry change class "core"
    mm.log_look(study, "C1", 1, "U", "boot", 10, -1e-4, None)
    mm.log_look(study, "C1", 2, "U", "boot", 10, -1e-4, None, "x", "a")
    with pytest.raises(mm.GuardRefusalError):  # "core" needs a void run before
        mm.log_look(study, "C1", 3, "U", "boot", 10, -1e-4, None, "core", "core")
    study.void_runs.write_text(json.dumps({"C1": [1, 2]}))
    mm.log_look(study, "C1", 3, "U", "boot", 10, -1e-4, None, "core fix", "core")
    with pytest.raises(mm.GuardRefusalError):  # run 3 is not void: no "core"
        mm.log_look(study, "C1", 4, "U", "boot", 10, -1e-4, None, "core", "core")
    mm.log_look(study, "C1", 4, "U", "boot", 10, -1e-4, None, "grid", "b")
    mm.log_look(study, "C1", 5, "U", "boot", 10, -1e-4, None, "leak", "a")
    with pytest.raises(mm.GuardRefusalError):  # 3 counted + 2 void = 5 max
        mm.log_look(study, "C1", 6, "U", "boot", 10, -1e-4, None, "x", "a")
    study.void_runs.write_text(json.dumps({"F9": [1]}))  # never looked at
    with pytest.raises(mm.GuardRefusalError):
        mm.log_look(study, "F9", 1, "U", "boot", 10, -1e-4, None)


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
    mm.cmd_placebo(study, ad, "F7", 3, 1)  # S1 cannot pass with 3 draws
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
    for cmd in ("baseline", "features", "fit"):
        assert mm.main([cmd, *common]) == 0
    for cmd in ("score", "boot"):
        with pytest.raises(SystemExit):
            mm.main([cmd, *common])  # a look needs its run number (G3)
        assert mm.main([cmd, *common, "--run", "1"]) == 0
    assert mm.main(["count", *common]) == 0
    with pytest.raises(SystemExit):
        mm.main(["fit", "--sport", "hockey", "--family", "F1", *root])
    assert (study.root / "football/score_F1_K.json").exists()
    looks = mm.read_jsonl(study.root / "looks.jsonl")
    assert [(r["run"], r["stage"]) for r in looks] == [(1, "score"), (1, "boot")]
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


# --------------------------------------------------------------------------
# regressions of the harness review 2026-12-14 (each probe asserted the defect)
def test_m3_one_look_per_run_level_stage(study: mm.Study) -> None:
    mm.log_look(study, "F1", 1, "K", "boot", 10, -1e-3, [-2e-3, 0.0])
    with pytest.raises(mm.GuardRefusalError, match="already looked"):
        mm.log_look(study, "F1", 1, "K", "boot", 10, -1e-3, [-2e-3, 0.0])
    # a flagged re-run of identical code and inputs that reproduces the number
    mm.log_look(study, "F1", 1, "K", "boot", 10, -1e-3, None, rerun=True)
    with pytest.raises(mm.GuardRefusalError, match="changed the number"):
        mm.log_look(study, "F1", 1, "K", "boot", 10, -2e-3, None, rerun=True)
    with pytest.raises(mm.GuardRefusalError, match="other inputs"):
        mm.log_look(
            study,
            "F1",
            1,
            "K",
            "boot",
            10,
            -1e-3,
            None,
            rerun=True,
            inputs_md5={"x": "y"},
        )
    with pytest.raises(mm.GuardRefusalError, match="no earlier look"):
        mm.log_look(study, "F1", 1, "K", "score", 10, -1e-3, None, rerun=True)
    mm.log_look(study, "F1", 2, "K", "boot", 10, -1e-3, None, "fix", "a")
    with pytest.raises(mm.GuardRefusalError):
        mm.log_look(study, "F1", 2, "K", "boot", 10, -1e-3, None)
    recs = mm.read_jsonl(study.looks)
    ok = [r for r in recs if not r.get("refused")]
    assert len(ok) == 3 and len(recs) == 4  # the changed re-run is logged refused
    assert all({"dirty", "diff_md5", "inputs_md5"} <= set(r) for r in recs)


def test_m3_score_and_placebo_are_looks(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    mm.cmd_baseline(study, ad, "F1")
    mm.cmd_features(study, ad, "F1")
    mm.cmd_fit(study, ad, "F1", "K")
    mm.cmd_score(study, ad, "F1", "K", 1)
    mm.cmd_placebo(study, ad, "F1", 2, 1)
    stages = [(r["run"], r["stage"]) for r in mm.read_jsonl(study.looks)]
    assert stages == [(1, "score"), (1, "placebo")]
    with pytest.raises(mm.GuardRefusalError, match="already looked"):
        mm.cmd_score(study, ad, "F1", "K", 1)
    mm.cmd_score(study, ad, "F1", "K", 1, rerun=True)  # identical code and data
    with pytest.raises(mm.GuardRefusalError, match="change of class"):
        mm.cmd_placebo(study, ad, "F1", 2, 2)


def test_m4_missing_placebo_or_control_fails_submission() -> None:
    kw: dict[str, Any] = dict(
        k={"point": -1e-3, "upper95": 1e-3, "half1": -1e-3, "half2": -1e-3},
        u=None,
        r_f=1.0,
        g_u_value=1e-4,
        beta=[0.1],
        beta_lag=None,
        control_ci=None,
        n_exposed=10_000,
        n_req=100.0,
        s6_ok=True,
    )
    g = mm.submission_gates(SPEC_F1, s1_p=None, **kw)
    assert g["S1"]["pass"] is False and not mm.gates_pass(g)
    g = mm.submission_gates(SPEC_F1, s1_p=0.001, s1_draws=19, **kw)
    assert g["S1"]["pass"] is False
    assert mm.submission_gates(SPEC_F1, s1_p=0.001, **kw)["S1"]["pass"] is True
    lag = dataclasses.replace(SPEC_F1, has_lag=True)
    assert mm.submission_gates(lag, s1_p=0.001, **kw)["S2"]["pass"] is False
    ctl = dataclasses.replace(SPEC_F1, control_markets=("corners_total",))
    assert mm.submission_gates(ctl, s1_p=0.001, **kw)["S2"]["pass"] is False
    assert mm.submission_gates(SPEC_F1, s1_p=0.001, **kw)["S2"]["pass"] is None


def test_m11_dev_problems_not_silent_without_manifests(study: mm.Study) -> None:
    p = study.path("F1", "y_exam", ext="npz")
    mm.save_array(p, row=np.arange(3), y=np.ones(3))  # readable, unsealed exam y
    assert any("seal manifest" in q for q in mm.dev_problems(study))

    class WithSources:
        sources = [study.root / "marginal.pkl"]

    assert any("declared source" in q for q in mm.dev_problems(study, WithSources()))


def test_m11_score_boot_placebo_check_the_seal(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    mm.cmd_baseline(study, ad, "F1")
    mm.cmd_features(study, ad, "F1")
    mm.cmd_fit(study, ad, "F1", "K")
    os.chmod(study.path("F1", "y_exam", ext="npz"), 0o644)
    with pytest.raises(mm.GuardRefusalError, match="seal"):
        mm.cmd_score(study, ad, "F1", "K", 1)
    with pytest.raises(mm.GuardRefusalError, match="seal"):
        mm.cmd_boot(study, ad, "F1", "K", 1, "", "")
    with pytest.raises(mm.GuardRefusalError, match="seal"):
        mm.cmd_placebo(study, ad, "F1", 2, 1)
    assert mm.read_jsonl(study.looks) == []


def test_m5_exam_refuses_a_committed_change_to_scoring_helpers(
    study: mm.Study,
) -> None:
    (study.repo / "scripts/sofa/measure_schedule_exam.py").write_text("# boot v1\n")
    (study.repo / "src/bet/sofa").mkdir(parents=True)
    (study.repo / "src/bet/sofa/centre_replay.py").write_text("# nb v1\n")
    commit_all(study.repo, "helpers")
    ad = FakeAdapter(per_month=3)
    sha = freeze(study, ad)
    (study.repo / "src/bet/sofa/centre_replay.py").write_text("# nb v2\n")
    commit_all(study.repo, "change scoring after freeze")
    with pytest.raises(mm.GuardRefusalError, match="code changed"):
        mm.exam_guards(study, "F1", "fake", sha)


def test_m5_exam_refuses_a_changed_module_of_an_adapters_closure(
    study: mm.Study,
) -> None:
    (study.repo / "scripts/sofa/measure_meta_football.py").write_text(
        "from scripts.sofa import zz_helper_only_here\n"
    )
    (study.repo / "scripts/sofa/zz_helper_only_here.py").write_text("v = 1\n")
    commit_all(study.repo, "adapter")
    ad = FakeAdapter(per_month=3)
    sha = freeze(study, ad)
    mm.exam_guards(study, "F1", "fake", sha)
    (study.repo / "scripts/sofa/zz_helper_only_here.py").write_text("v = 2\n")
    commit_all(study.repo, "helper after freeze")
    with pytest.raises(mm.GuardRefusalError, match="zz_helper_only_here"):
        mm.exam_guards(study, "F1", "fake", sha)


def _develop_pooled(study: mm.Study, ad: FakeAdapter) -> str:
    spec5 = dataclasses.replace(SPEC_F1, family="F5")
    spec7 = dataclasses.replace(SPEC_F1, family="F7")
    ad.specs = {"F5": spec5, "F7": spec7}
    for f, sp in (("F5", spec5), ("F7", spec7)):
        mm.cmd_baseline(study, ad, f)
        mm.cmd_features(study, ad, f)
        fit = mm.cmd_fit(study, ad, f, "K")
        mm.write_frozen(study, sp, fit, {}, "F5" if f == "F7" else None)
    not_submitted(study, [f for f in mm.FAMILIES if f not in ("F5", "F7", "H1")])
    mm.build_freeze(study)
    return commit_all(study.repo, "freeze")


def test_m6_pooled_child_frozen_file_is_checked(study: mm.Study) -> None:
    sha = _develop_pooled(study, FakeAdapter(per_month=3))
    man = mm.exam_guards(study, "F5", "fake", sha)
    assert man["families"]["F5"]["pooled_with"] == "F7"
    p7 = study.path("F7", "frozen")
    doc = json.loads(p7.read_text())
    doc["fits"]["corners_for"]["cand"][-1] = 5.0  # tamper F7's beta
    p7.write_text(json.dumps(doc))
    with pytest.raises(mm.GuardRefusalError, match="frozen_F7"):
        mm.exam_guards(study, "F5", "fake", sha)


def test_m6_pooled_child_inputs_are_checked(study: mm.Study) -> None:
    sha = _develop_pooled(study, FakeAdapter(per_month=3))
    p = study.path("F7", "features", "K", "npz")
    with np.load(p) as z:
        x = z["x"] * 2
    mm.save_array(p, x=x)
    with pytest.raises(mm.GuardRefusalError, match="input"):
        mm.exam_guards(study, "F5", "fake", sha)


def test_m7_no_second_freeze_after_a_real_exam(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    a = freeze(study, ad)
    mm.cmd_exam(study, ad, "F1", "fake", a)
    mm.cmd_exam(study, ad, "F1", "real", a)
    with pytest.raises(mm.GuardRefusalError, match="one global freeze"):
        mm.build_freeze(study)
    # a second manifest committed by hand is refused at the exam too
    p = study.frozen_dir / "freeze_manifest.json"
    doc = json.loads(p.read_text())
    doc["utc"] = "later"
    p.write_text(json.dumps(doc))
    b = commit_all(study.repo, "freeze B")
    with pytest.raises(mm.GuardRefusalError, match="another freeze"):
        mm.exam_guards(study, "F1", "fake", b)


def test_m8_both_final_statuses_refuse_the_freeze(study: mm.Study) -> None:
    mm.write_json(study.path("F1", "frozen"), {"family": "F1", "fits": {}})
    mm.write_json(study.path("F1", "not_submitted"), {"family": "F1", "reason": "S4"})
    not_submitted(study, [f for f in mm.FAMILIES if f not in ("F1", "H1")])
    with pytest.raises(mm.GuardRefusalError, match="one final status"):
        mm.build_freeze(study)


def _dev_chain(study: mm.Study, ad: FakeAdapter, fam: str, draws: int = 2) -> None:
    mm.cmd_baseline(study, ad, fam)
    mm.cmd_features(study, ad, fam)
    mm.cmd_fit(study, ad, fam, ad.specs[fam].levels[-1])
    mm.cmd_count(study, ad, fam)
    mm.cmd_boot(study, ad, fam, ad.specs[fam].levels[-1], 1, "", "")
    mm.cmd_placebo(study, ad, fam, draws, 1)


def test_m8_the_latest_final_status_wins(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    _dev_chain(study, ad, "F1")
    mm.write_frozen(
        study, SPEC_F1, json.loads(study.path("F1", "fit", "K").read_text()), {}
    )
    mm.cmd_report(study, ad, "F1", True, None)  # S1 (2 draws), S6 fail
    assert study.path("F1", "not_submitted").exists()
    assert not study.path("F1", "frozen").exists()


def test_m16_s0_uses_counts_r_f(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    spec = dataclasses.replace(SPEC_F1, levels=("U", "K"))
    ad.specs = {"F1": spec}
    mm.cmd_baseline(study, ad, "F1")
    mm.cmd_features(study, ad, "F1")
    for lv in ("U", "K"):
        mm.cmd_fit(study, ad, "F1", lv)
    mm.cmd_boot(study, ad, "F1", "U", 1, "", "")
    mm.cmd_boot(study, ad, "F1", "K", 2, "K level", "a")
    mm.cmd_placebo(study, ad, "F1", 2, 2)
    doc = mm.cmd_report(study, ad, "F1", False, None)
    assert doc["gates"]["S0"]["pass"] is False and "r_f" in doc["gates"]["S0"]["note"]
    cnt = mm.cmd_count(study, ad, "F1")
    doc = mm.cmd_report(study, ad, "F1", False, None)
    u = doc["delta_U"]
    want = f"U {u['point'] / cnt['r_f']['dev']:.2e}/row"
    assert doc["gates"]["S0"]["note"].startswith(want)


def test_cr_fb4_u_report_of_a_u_k_family_gates_s0_on_its_own_boot(
    study: mm.Study,
) -> None:
    # R1: run 1 is U only; its report must gate S0 on the U boot and say "U"
    ad = FakeAdapter(per_month=3)
    spec = dataclasses.replace(SPEC_F1, levels=("U", "K"))
    ad.specs = {"F1": spec}
    mm.cmd_baseline(study, ad, "F1")
    mm.cmd_features(study, ad, "F1")
    mm.cmd_fit(study, ad, "F1", "U")
    cnt = mm.cmd_count(study, ad, "F1")
    mm.cmd_boot(study, ad, "F1", "U", 1, "", "")
    mm.cmd_placebo(study, ad, "F1", 2, 1, level="U")
    doc = mm.cmd_report(study, ad, "F1", False, None, level="U")
    assert doc["level"] == "U" and doc["delta_U"] == doc["delta_K"]
    s0 = doc["gates"]["S0"]
    assert s0["pass"] is not None
    assert s0["note"].startswith(
        f"U {doc['delta_U']['point'] / cnt['r_f']['dev']:.2e}/row"
    )
    raport = (study.root / "football" / "raport_F1.md").read_text()
    assert "Delta_f (U, rozwój)" in raport


def test_report_refuses_a_boot_or_placebo_of_an_earlier_run(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    _dev_chain(study, ad, "F1")
    mm.cmd_boot(study, ad, "F1", "K", 2, "fix", "a")  # placebo still run 1
    with pytest.raises(mm.GuardRefusalError, match="latest run"):
        mm.cmd_report(study, ad, "F1", False, None)


def test_m19_freeze_carries_the_sealed_y_exam_hash(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    sha = freeze(study, ad)
    man = json.loads((study.frozen_dir / "freeze_manifest.json").read_text())
    seals = mm.guard.load_manifest(study.seal_manifest)
    assert (
        man["families"]["F1"]["y_exam_sha256"]
        == seals["football/y_exam_F1.npz"]["sha256"]
    )
    doc = json.loads(study.seal_manifest.read_text())
    doc["files"][0]["sha256"] = "0" * 64
    study.seal_manifest.write_text(json.dumps(doc))
    with pytest.raises(mm.GuardRefusalError, match="sha256"):
        mm.exam_guards(study, "F1", "fake", sha)


def test_m19_real_exam_refuses_after_an_access_log_open(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    sha = freeze(study, ad)
    mm.cmd_exam(study, ad, "F1", "fake", sha)
    study.access_log.write_text(
        "2026-12-14T00:00:00+00:00\topen\tfootball/y_exam_F1.npz\tx\n"
    )
    with pytest.raises(mm.GuardRefusalError, match="access log"):
        mm.exam_guards(study, "F1", "real", sha)


def test_m21_s6_needs_evidence_not_a_flag(
    study: mm.Study, monkeypatch: pytest.MonkeyPatch
) -> None:
    ad = FakeAdapter(per_month=3)
    _dev_chain(study, ad, "F1")
    doc = mm.cmd_report(study, ad, "F1", False, None, s6_ok=True)
    assert (
        doc["gates"]["S6"]["pass"] is False
        and "not evidence" in doc["gates"]["S6"]["note"]
    )
    with pytest.raises(mm.GuardRefusalError):
        mm.cmd_s6(study, "F1", "scripts/x.py")
    monkeypatch.setattr(mm, "_run_pytest", lambda test, repo: 0)
    rec = mm.cmd_s6(study, "F1", "tests/sofa/test_measure_meta_x.py::test_s6")
    assert rec["ok"] is True
    doc = mm.cmd_report(study, ad, "F1", False, None)
    assert doc["gates"]["S6"]["pass"] is True
    assert doc["gates"]["S6"]["source"].startswith("test tests/sofa/")


def test_m22_final_holm_waits_for_every_exam_and_recomputes_status(
    study: mm.Study,
) -> None:
    ad = FakeAdapter(per_month=3)
    develop_f1(study, ad)
    for f in ("F2", "F3"):
        mm.write_json(study.path(f, "frozen"), {"family": f, "inputs_md5": {}})
    not_submitted(study, [f for f in mm.FAMILIES if f not in ("F1", "F2", "F3", "H1")])
    mm.build_freeze(study)
    gates = {f"P{i}": True for i in range(1, 8)}
    for f, p in (("F1", 0.0001), ("F2", 0.00205)):  # F2: > 0.05/25, < 0.05/24
        mm.write_json(
            study.path(f, "exam", "real"),
            {
                "delta": {"p": p, "upper95": -1e-4},
                "gates": {**gates, "P1": p <= mm.BONFERRONI},
                "status": "NOT_PASSED" if p > mm.BONFERRONI else "PASS",
                "pooled": [],
            },
        )
    with pytest.raises(mm.GuardRefusalError, match="final Holm"):
        mm.cmd_holm(study, final=True, today="2027-01-10")  # F3 pending
    out = mm.cmd_holm(study, final=True, today=mm.HOLM_DEADLINE)
    assert out["pending"] == ["F3"]
    assert out["statuses"] == {"F1": "PASS_EXAM_SEEN", "F2": "PASS"}  # Holm adds F2


def test_cr_hb1_u_only_family_runs_placebo_count_report_on_u(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=3)
    spec = dataclasses.replace(SPEC_F1, family="H1", levels=("U",))
    ad.specs = {"H1": spec}
    ad.sport = "hockey"
    _dev_chain(study, ad, "H1")
    assert study.path("H1", "placebo", "U").exists()
    doc = mm.cmd_report(study, ad, "H1", False, None)
    assert doc["level"] == "U" and doc["gates"]["S0"]["pass"] is None
    with pytest.raises(mm.GuardRefusalError, match="level K"):
        mm.cmd_count(study, ad, "H1", "K")


class LineAdapter(FakeAdapter):
    """F1 with a fitted line calibration (R2): line_probs must use the frozen
    coefficients, never refit."""

    def __init__(self) -> None:
        super().__init__(per_month=3)
        self.seen: list[Any] = []

    def line_calibration(
        self, family: str, frame: mm.Frame, c_r: Any, c_c: Any, y: Any
    ) -> dict[str, float]:
        assert not (frame.split == "exam").any()
        return {"a": 0.25, "n": float(np.isfinite(c_r).sum())}

    def line_probs(
        self,
        family: str,
        frame: mm.Frame,
        c_r: Any,
        c_c: Any,
        y: Any,
        calibration: Any = None,
    ) -> Any:
        self.seen.append(calibration)
        sel = frame.market == "corners_for"
        p_r = np.clip(1 / (1 + np.exp(-(c_r[sel] - 4.5))), 0.01, 0.99)
        p_c = np.clip(1 / (1 + np.exp(-(c_c[sel] - 4.5))), 0.01, 0.99)
        return frame.event_id[sel], p_r, p_c, (y[sel] > 4.5).astype(float)


def test_r2_line_calibration_is_frozen_and_handed_to_the_exam(study: mm.Study) -> None:
    ad = LineAdapter()
    _dev_chain(study, ad, "F1")
    fit = json.loads(study.path("F1", "fit", "K").read_text())
    # what report --final does once the gates pass: freeze the calibration
    cal = mm.line_calibration(study, ad, "F1", "K")
    mm.write_frozen(study, SPEC_F1, fit, {}, None, "K", cal)
    frozen = json.loads(study.path("F1", "frozen").read_text())
    assert frozen["line_calibration"]["a"] == 0.25
    not_submitted(study, [f for f in mm.FAMILIES if f not in ("F1", "H1")])
    mm.build_freeze(study)
    sha = commit_all(study.repo, "freeze")
    mm.cmd_exam(study, ad, "F1", "fake", sha)
    assert ad.seen == [frozen["line_calibration"]]


def test_r2_exam_refuses_a_frozen_file_without_the_line_calibration(
    study: mm.Study,
) -> None:
    ad = LineAdapter()
    sha = freeze(study, ad)  # develop_f1 -> write_frozen without a calibration
    with pytest.raises(mm.GuardRefusalError, match="line calibration"):
        mm.cmd_exam(study, ad, "F1", "fake", sha)
    assert not study.exam_log.exists()


# --------------------------------------------------------------------------
# R14 / R16: development rebuild beside a sealed exam; the exam's row filter
def _sealed_sha(study: mm.Study, p: Path) -> str:
    """sha256 of a sealed file, read by the test only (0400 then 000)."""
    os.chmod(p, 0o400)
    try:
        return mm.guard.sha256_stream(p)
    finally:
        os.chmod(p, 0)


class DevDropAdapter(FakeAdapter):
    """A data-quality filter fixed in development: drops events from the
    rows - here only development events (R16)."""

    def __init__(self, drop: set[int], **kw: Any) -> None:
        super().__init__(**kw)
        self.drop = drop

    def baseline_rows(self, family: str) -> list[mm.BaselineRow]:
        return [r for r in self.rows if r.event_id not in self.drop]


def _dev_events(ad: FakeAdapter, family: str = "F1") -> list[int]:
    return sorted(
        e for e, t in ad.event_ts.items() if mm.split_of(family, t) in ("burnin", "dev")
    )


def _exam_events(ad: FakeAdapter, family: str = "F1") -> list[int]:
    return sorted(e for e, t in ad.event_ts.items() if mm.split_of(family, t) == "exam")


def test_r14_dev_rebuild_leaves_the_sealed_exam_file_byte_identical(
    study: mm.Study,
) -> None:
    ad = FakeAdapter(per_month=4)
    mm.cmd_baseline(study, ad, "F1")
    p = study.path("F1", "y_exam", ext="npz")
    sha0 = _sealed_sha(study, p)
    st = p.stat()
    old = mm.load_frame(study.path("F1", "baseline", ext="npz"))
    ydev0 = mm.md5(study.path("F1", "y_dev", ext="npz"))
    drop = set(_dev_events(ad)[::3])
    ad2 = DevDropAdapter(drop, per_month=4)
    out = mm.cmd_baseline(study, ad2, "F1")
    assert out["exam_sealed_kept"]
    assert _sealed_sha(study, p) == sha0  # byte-identical
    assert (p.stat().st_mtime_ns, p.stat().st_ino) == (st.st_mtime_ns, st.st_ino)
    assert (
        mm.guard.load_manifest(study.seal_manifest)[
            p.relative_to(study.root).as_posix()
        ]["sha256"]
        == sha0
    )
    assert mm.dev_problems(study) == []
    # the dev side changed, the exam rows did not
    new = mm.load_frame(study.path("F1", "baseline", ext="npz"))
    assert mm.md5(study.path("F1", "y_dev", ext="npz")) != ydev0
    assert not set(new.event_id.tolist()) & drop
    oe, ne = old.take(old.split == "exam"), new.take(new.split == "exam")
    for f in dataclasses.fields(mm.Frame):
        np.testing.assert_array_equal(getattr(oe, f.name), getattr(ne, f.name))
    idx = json.loads(study.path("F1", "exam_index").read_text())
    assert idx["first_exam_row"] == int(np.flatnonzero(old.split == "exam")[0])
    # y_exam (unsealed here by the test only) maps onto the rebuilt frame
    os.chmod(p, 0o400)
    try:
        y = mm.load_y_exam(study, "F1", p, new)
    finally:
        os.chmod(p, 0)
    ex = np.flatnonzero(new.split == "exam")
    want = np.array([ad.y[k] for k in new.take(ex).keys()])
    np.testing.assert_array_equal(y[ex], want)
    assert np.isnan(np.delete(y, ex)).all()
    # a second rebuild keeps the first index (the sealing-time frame)
    mm.cmd_baseline(
        study, DevDropAdapter(drop | {_dev_events(ad)[1]}, per_month=4), "F1"
    )
    assert json.loads(study.path("F1", "exam_index").read_text()) == idx
    assert not study.access_log.exists()  # nothing was unsealed by the core


def test_r14_r16_rebuild_refuses_changed_exam_rows(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=4)
    mm.cmd_baseline(study, ad, "F1")
    files = {
        q.name: mm.md5(q)
        for q in (study.root / "football").glob("*")
        if q.is_file() and not mm.guard.is_sealed(q)
    }
    bad = DevDropAdapter({_exam_events(ad)[0]}, per_month=4)  # an exam match
    with pytest.raises(mm.GuardRefusalError, match="exam_row_filter"):
        mm.cmd_baseline(study, bad, "F1")
    assert files == {
        q.name: mm.md5(q)
        for q in (study.root / "football").glob("*")
        if q.is_file() and not mm.guard.is_sealed(q)
    }  # refused before a byte was written


def test_r14_dev_rebuild_with_a_changed_filter_changes_dev_rows_only(
    study: mm.Study,
) -> None:
    ad = DevDropAdapter(set(_dev_events(FakeAdapter(per_month=4))[:4]), per_month=4)
    mm.cmd_baseline(study, ad, "F1")
    mm.cmd_features(study, ad, "F1")
    a = mm.load_frame(study.path("F1", "baseline", ext="npz"))
    ad.drop = set(_dev_events(ad)[4:9])  # the filter changed in development
    mm.cmd_baseline(study, ad, "F1")
    mm.cmd_features(study, ad, "F1")
    mm.cmd_fit(study, ad, "F1", "K")  # G2 passes on the rebuilt files
    b = mm.load_frame(study.path("F1", "baseline", ext="npz"))
    da, db = a.take(a.split != "exam"), b.take(b.split != "exam")
    assert set(da.event_id.tolist()) != set(db.event_id.tolist())
    ea, eb = a.take(a.split == "exam"), b.take(b.split == "exam")
    assert ea.keys() == eb.keys()
    np.testing.assert_array_equal(ea.centre, eb.centre)


class FilterAdapter(FakeAdapter):
    """The adapter's registered exam row filter (R14): drops every third
    exam event, records every call (stage, y)."""

    def __init__(self, **kw: Any) -> None:
        super().__init__(**kw)
        self.calls: list[tuple[int, Any]] = []

    def exam_row_filter(self, family: str, frame: mm.Frame, y: Any) -> Any:
        self.calls.append((len(frame), np.array(y)))
        return frame.event_id % 3 != 0


def _freeze_with(study: mm.Study, ad: FakeAdapter) -> str:
    mm.cmd_baseline(study, ad, "F1")
    mm.cmd_features(study, ad, "F1")
    fit = mm.cmd_fit(study, ad, "F1", "K")
    mm.write_frozen(study, SPEC_F1, fit, {}, None, "K", None, mm.exam_filter_md5(ad))
    not_submitted(study, [f for f in mm.FAMILIES if f not in ("F1", "H1")])
    mm.build_freeze(study)
    return commit_all(study.repo, "freeze")


def test_r14_exam_applies_the_registered_filter_fake_and_real(study: mm.Study) -> None:
    ad = FilterAdapter(per_month=4)
    sha = _freeze_with(study, ad)
    frozen = json.loads(study.path("F1", "frozen").read_text())
    assert frozen["exam_row_filter_md5"] == mm.exam_filter_md5(ad) is not None
    assert "football/exam_index_F1.json" in frozen["inputs_md5"]
    assert ad.calls == []  # never called by baseline / features / fit
    fake = mm.cmd_exam(study, ad, "F1", "fake", sha)
    full = mm.load_frame(study.path("F1", "baseline", ext="npz"))
    exf = full.take(full.split == "exam")
    n_drop = int((exf.event_id % 3 == 0).sum())
    assert n_drop > 0
    assert fake["exam_row_filter"]["F1"] == {
        "rows": len(exf),
        "kept": len(exf) - n_drop,
        "events_dropped": len({int(e) for e in exf.event_id if e % 3 == 0}),
    }
    assert len(ad.calls) == 1
    real = mm.cmd_exam(study, ad, "F1", "real", sha)
    assert real["exam_row_filter"]["F1"]["kept"] == len(exf) - n_drop
    # real mode hands the filter the sealed y, aligned to the exam rows
    want = np.array([ad.y[k] for k in exf.keys()])
    np.testing.assert_array_equal(ad.calls[1][1], want)


def test_r14_exam_refuses_a_filter_other_than_the_frozen_one(study: mm.Study) -> None:
    ad = FakeAdapter(per_month=4)
    sha = freeze(study, ad)  # frozen without a filter
    with pytest.raises(mm.GuardRefusalError, match="exam_row_filter"):
        mm.cmd_exam(study, FilterAdapter(per_month=4), "F1", "fake", sha)
    assert not study.exam_log.exists() and not study.access_log.exists()


def test_r14_no_path_reads_y_exam_outside_exam() -> None:
    import ast

    root = Path(mm.__file__).parent
    allowed = {  # functions that may name y_exam: write / seal / hashes / the exam
        "write_outcomes",
        "cmd_baseline",
        "_sealed_exam_index",
        "build_freeze",
        "exam_guards",
        "y_exam_opened",
        "cmd_exam",
    }
    tree = ast.parse((root / "measure_meta.py").read_text())
    seen: dict[str, set[str]] = {"y_exam": set(), "open": set(), "load_y_exam": set()}
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef):
            continue
        for node in ast.walk(fn):
            if isinstance(node, ast.Constant) and node.value == "y_exam":
                seen["y_exam"].add(fn.name)
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "open"
                and getattr(func.value, "id", "") == "uns"
            ):
                seen["open"].add(fn.name)
            if getattr(func, "id", "") == "load_y_exam":
                seen["load_y_exam"].add(fn.name)
    assert seen["y_exam"] <= allowed
    assert seen["open"] == {"cmd_exam"} and seen["load_y_exam"] == {"cmd_exam"}
    for ad_file in root.glob("measure_meta_*.py"):  # adapters never name it
        assert "y_exam" not in ad_file.read_text(), ad_file.name


class EffectAdapter(FakeAdapter):
    def effect(self, family: str, frame: mm.Frame, c_r: Any, c_c: Any) -> float:
        assert len(frame) == len(c_r) == len(c_c) > 0
        assert (frame.split == "exam").all()
        return 0.0123


def test_cr_tcv3_count_takes_c_star_from_the_adapter_effect(study: mm.Study) -> None:
    ad = EffectAdapter(per_month=30)
    mm.cmd_baseline(study, ad, "F1")
    mm.cmd_features(study, ad, "F1")
    mm.cmd_fit(study, ad, "F1", "K")
    e = mm.cmd_count(study, ad, "F1")
    assert e["c_star"] == 0.0123 and e["c_star_from"] == "adapter effect"
    e2 = mm.cmd_count(study, FakeAdapter(per_month=30), "F1")
    assert e2["c_star"] != 0.0123 and "c_star_from" not in e2
