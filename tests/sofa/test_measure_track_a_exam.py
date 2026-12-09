"""scripts/sofa/measure_track_a_exam.py - the pre-registered exam refuses a
frozen file whose md5 differs, gates each family on its pre-registered
minimum n, prints counts only with --peek-n-only, and the recipe's fits
recover known parameters (offline, synthetic rows)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import pickle
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

_PATH = (
    Path(__file__).resolve().parents[2] / "scripts" / "sofa" / "measure_track_a_exam.py"
)
_SPEC = importlib.util.spec_from_file_location("measure_track_a_exam", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
m: Any = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = m
_SPEC.loader.exec_module(m)

DAY = 86400.0


def _frozen(min_rows: int | None = 5) -> dict[str, Any]:
    params: dict[str, Any] = {
        fam: {"form": "shrink", "m": 4.0, "b": 0.8, "min_rows": min_rows}
        for fam in m.SHRINK_FAMILIES}
    for fam in m.OFFSIDE_FAMILIES:
        params[fam] = {"form": "def_power", "g": 1.0, "k": 0.2,
                       "min_rows": min_rows}
    return {"params": params}


def _row(ev: int, ts: float, market: str, home: bool, y: float,
         centre: float, def_opp: float | None = 1.0) -> tuple[Any, ...]:
    # MCOLS: ev ts comp market home y n mean var centre sample_centre sup
    #        def_opp str_own str_opp rated
    return (ev, ts, 17, market, home, y, 10, centre, centre, centre, centre,
            0.0, def_opp, 0.0, 0.0, None)


def test_md5_mismatch_refuses(tmp_path: Path) -> None:
    p = tmp_path / "frozen_params.json"
    blob = m.dump_frozen(_frozen())
    p.write_bytes(blob)
    good = hashlib.md5(blob).hexdigest()
    assert m.check_frozen(p, good)["params"]["shots_for"]["b"] == 0.8
    p.write_bytes(blob.replace(b"0.8", b"0.81", 1))
    with pytest.raises(m.ExamRefusedError, match="md5"):
        m.check_frozen(p, good)


def test_exam_cli_refuses_a_changed_frozen_file(tmp_path: Path) -> None:
    p = tmp_path / "frozen_params.json"
    p.write_bytes(m.dump_frozen(_frozen()))
    assert hashlib.md5(p.read_bytes()).hexdigest() != m.FROZEN_MD5
    code = m.main(["exam", "--collect", str(tmp_path), "--frozen", str(p),
                   "--peek-n-only"])
    assert code == 2


def test_n_gate_per_family() -> None:
    counts = {fam: {"rows": 4, "matches": 2}
              for fam in (*m.SHRINK_FAMILIES, *m.OFFSIDE_FAMILIES)}
    counts["shots_for"]["rows"] = 5
    params = _frozen(5)["params"]
    params["corners_for"]["min_rows"] = None  # no minimum: never read
    counts["corners_for"]["rows"] = 10**6
    ready, waiting = m.n_gate(counts, params)
    assert ready == ["shots_for"]
    assert "corners_for" in waiting and "offsides_for" in waiting


def test_run_exam_refuses_below_minimum_and_peek_reads_no_outcome() -> None:
    t0 = m.EXAM_FROM_TS + DAY
    rows = [_row(i, t0, "shots_for", True, 9.0, 12.0) for i in range(3)]
    rows.append(_row(99, m.EXAM_FROM_TS - DAY, "shots_for", True, 9.0, 12.0))
    f = m._frame(rows)
    code, rep = m.run_exam(f, _frozen(10), True, None)
    assert code == 0
    assert rep["counts"]["shots_for"] == {"rows": 3, "matches": 3}
    assert "results" not in rep and rep["ready"] == []
    with pytest.raises(m.ExamRefusedError, match="minimum"):
        m.run_exam(f, _frozen(10), False, None)


def test_peek_cli_prints_counts_only(tmp_path: Path, capsys: Any,
                                     monkeypatch: Any) -> None:
    p = tmp_path / "frozen_params.json"
    blob = m.dump_frozen(_frozen(10))
    p.write_bytes(blob)
    monkeypatch.setattr(m, "FROZEN_MD5", hashlib.md5(blob).hexdigest())
    t0 = m.EXAM_FROM_TS + DAY
    rows = [_row(i, t0, "corners_for", i % 2 == 0, 5.0, 4.0) for i in range(4)]
    with (tmp_path / "marginal.pkl").open("wb") as fh:
        pickle.dump(rows, fh)
    code = m.main(["exam", "--collect", str(tmp_path), "--frozen", str(p),
                   "--peek-n-only"])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["counts"]["corners_for"]["rows"] == 4
    assert "results" not in out
    assert not (tmp_path / "exam_result.json").exists()


def test_fits_recover_known_parameters() -> None:
    rng = np.random.default_rng(1)
    c = rng.uniform(2.0, 8.0, 20000)
    y = 4.0 + 0.8 * (c - 4.0)
    mm, b = m.fit_shrink(c, y)
    assert mm == pytest.approx(4.0, abs=1e-6) and b == pytest.approx(0.8, abs=1e-6)
    d = rng.uniform(0.6, 1.4, 20000)
    yy = rng.poisson(1.0 * c * d ** 0.5).astype(float)
    g, k = m.fit_def_power(c, yy, d)
    assert k == pytest.approx(0.5, abs=0.05) and g == pytest.approx(1.0, abs=0.03)
    out = m.def_power(np.array([2.0, 2.0]), np.array([np.nan, 2.0]), 1.0, 1.0)
    assert out.tolist() == [2.0, 4.0]


def test_half_rows_borrow_the_full_match_defence() -> None:
    rows = [_row(1, 0.0, "offsides_for", True, 1.0, 1.5, 0.7),
            _row(1, 0.0, "offsides_for", False, 1.0, 1.5, 1.3),
            _row(1, 0.0, "offsides_1h_for", True, 0.0, 0.7, None),
            _row(2, 0.0, "offsides_1h_for", False, 0.0, 0.7, None)]
    d = m.def_for_halves(m._frame(rows))
    assert d[2] == pytest.approx(0.7)
    assert np.isnan(d[3])


def test_run_exam_scores_a_ready_family_only() -> None:
    t0 = m.EXAM_FROM_TS + DAY
    rows = [_row(i, t0, "shots_for", i % 2 == 0, float(8 + i % 5), 13.0)
            for i in range(40)]
    rows += [_row(100 + i, t0, "corners_for", True, 4.0, 5.0) for i in range(3)]
    code, rep = m.run_exam(m._frame(rows), _frozen(20), False, None)
    assert code == 0 and rep["ready"] == ["shots_for"]
    res = rep["results"]["shots_for"]
    assert res["rows"] == 40 and res["verdict"] in ("PASSED", "NOT_PASSED")
    assert "corners_for" not in rep["results"]
