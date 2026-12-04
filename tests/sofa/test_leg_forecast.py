"""The read leg's statistical forecast (bet.sofa.leg_forecast, 2026-12-04).

Display only: the block repeats SHEET's centre and the sample CONFIDENCE's
gates read (so `hits` is the leg's own k/n), adds the trend and the venue
split, and is never read by CONFIDENCE / COUPON. The report check asks every
read section for its `**Prognoza:**` line from 2026-12-05 - a hook finding,
never a merge refusal.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from bet.sofa import leg_forecast as lf
from bet.sofa.report_check import FORECAST_LINE_DATE, findings
from scripts.sofa import merge_reads
from scripts.sofa import read_set as rs

ROOT = Path(__file__).resolve().parents[2]


def obs(eid: int, day: int, value: float, venue: str | None,
        season: int = 1) -> dict[str, Any]:
    return {"sofascore_event_id": eid, "match_date_utc": f"2026-11-{day:02d}T18:00:00Z",
            "value": value, "venue": venue, "season_id": season}


def corners_sample() -> dict[str, Any]:
    # newest first by date; side_a rising, side_b flat
    side_a = [obs(100 + i, 30 - i, v, "home" if i % 2 == 0 else "away")
              for i, v in enumerate([14, 13, 12, 13, 12, 8, 7, 8, 7, 8])]
    side_b = [obs(200 + i, 29 - i, v, "away" if i % 2 == 0 else "home",
                  season=1 if i < 6 else 0)
              for i, v in enumerate([9, 9, 10, 9, 9, 10, 9, 9, 10, 9])]
    return {"sofascore_event_id": 1, "metrics": {
        "corners_total": {"side_a": side_a, "side_b": side_b, "h2h": []},
        "corners_for": {"side_a": side_a[:], "side_b": side_b[:], "h2h": []}}}


def row(**kw: Any) -> dict[str, Any]:
    base = {"sofascore_event_id": 1, "sport": "football", "market": "corners_total",
            "subject": "", "line": 9.5, "direction": "OVER", "sample_size": 20,
            "sample_mean": 9.95, "sample_sd": 2.2, "centre": 10.4, "p_central": 0.62,
            "forecast_p": None, "offered_odds": 1.6,
            "notes": ["FOOTBALL_RATING: centre 10.4 from the rating " + "x" * 400,
                      "UNFITTED_CONSTANTS: " + ", ".join(f"C{i}" for i in range(60))]}
    return base | kw


def leg(**kw: Any) -> dict[str, Any]:
    return {"sofascore_event_id": 1, "sport": "football", "market": "corners_total",
            "subject": "", "line": 9.5, "direction": "OVER", "confidence": 0.71} | kw


def test_a_total_reads_the_pooled_sample_as_sheet_priced_it() -> None:
    f = lf.sheet_forecast(leg(), row(), corners_sample(), None)
    assert f["kind"] == "count" and f["centre"] == 10.4
    assert f["centre_minus_line"] == 0.9 and f["centre_vs_leg"] == "ZA"
    assert f["values_from"] == "raw"
    # 20 pooled matches: side_a 5 over 9.5, side_b 3 over
    assert f["hits"] == {"k": 8, "n": 20, "rate": 0.4}
    assert f["sides"]["side_a"]["values"][:3] == [14.0, 13.0, 12.0]
    assert f["sides"]["side_a"]["venue"] == {"dom": {"n": 5, "mean": 10.4},
                                             "wyjazd": {"n": 5, "mean": 10.0}}
    # side_b: 6 games of the newest season
    assert f["sides"]["side_b"]["season"] == {"mean": 9.33, "n": 6}
    # last 5 of each side (12.8, 9.2) against last 10 (10.2, 9.3): toward OVER
    assert f["trend"]["last5"] == 11.0 and f["trend"]["last10"] == 9.75
    assert f["trend"]["vs_leg"] == "ZA"
    assert f["tonight_venues"]["n"] == 10
    # UNFITTED_CONSTANTS is never cut; other notes are
    assert any(n.endswith("C59") for n in f["sheet_notes"])
    assert all(len(n) <= lf.NOTE_CHARS for n in f["sheet_notes"]
               if not n.startswith("UNFITTED"))
    assert f["unfitted_constants"] == ["TREND_SE"]


def test_the_trend_turns_against_an_under_leg() -> None:
    f = lf.sheet_forecast(leg(direction="UNDER"), row(direction="UNDER"),
                          corners_sample(), None)
    assert f["trend"]["vs_leg"] == "PRZECIW"
    assert f["centre_vs_leg"] == "PRZECIW"
    assert f["hits"]["k"] == 12


def test_a_corrected_sample_is_what_hits_count_as_the_gates_do() -> None:
    corrected = [10.0] * 10 + [9.0] * 10
    referee = {"status": "APPLIED", "multiplier": 0.95}
    f = lf.sheet_forecast(leg(), row(corrected_sample=corrected, referee_read=referee),
                          corners_sample(), None)
    assert f["values_from"] == "corrected_sample"
    assert f["hits"] == {"k": 10, "n": 20, "rate": 0.5}
    assert f["hits_raw"]["k"] == 8
    assert f["sides"]["side_a"]["values"] == [10.0] * 10
    assert f["sides"]["side_a"]["raw_values"][0] == 14.0
    assert f["referee"] == {"status": "APPLIED", "multiplier": 0.95}


def test_a_side_leg_reads_its_own_side_only() -> None:
    f = lf.sheet_forecast(leg(market="corners_for", subject="Away FC", line=8.5),
                          row(market="corners_for", subject="Away FC", line=8.5),
                          corners_sample(), "side_b")
    assert set(f["sides"]) == {"side_b"}
    assert f["hits"] == {"k": 10, "n": 10, "rate": 1.0}
    assert "tonight_venues" not in f


def test_no_sample_is_a_probability_and_no_row_says_so() -> None:
    f = lf.sheet_forecast(leg(market="result_or_under"),
                          row(market="result_or_under", sample_size=0),
                          corners_sample(), None)
    assert f["kind"] == "probability" and "centre" not in f
    missing = lf.sheet_forecast(leg(), None, corners_sample(), None)
    assert missing["kind"] == "missing"


def test_a_player_line_reads_the_player_model_mean() -> None:
    f = lf.score_forecast(
        {"sport": "hockey", "market": "player_shots_on_goal", "line": 2.5,
         "direction": "UNDER", "sample_k": 0, "sample_n": 0},
        None, None, {"model_mean": 1.148, "model_n": 6, "model": "player_rate_v3"})
    assert f["kind"] == "count" and f["expected"] == 1.15
    assert f["expected_minus_line"] == -1.35 and f["model_n"] == 6


def hockey_game(eid: int, ts: int, home: int, away: int,
                hp: list[int], ap: list[int]) -> dict[str, Any]:
    def score(p: list[int]) -> dict[str, Any]:
        return {"current": sum(p), "normaltime": sum(p),
                **{f"period{i + 1}": v for i, v in enumerate(p)}}
    h, a = sum(hp), sum(ap)
    return {"id": eid, "startTimestamp": ts, "status": {"type": "finished",
            "description": "Ended"}, "homeTeam": {"id": home},
            "awayTeam": {"id": away}, "homeScore": score(hp), "awayScore": score(ap),
            "winnerCode": 1 if h > a else 2 if a > h else 3,
            "tournament": {"uniqueTournament": {"id": 1}}}


def test_a_hockey_leg_is_graded_on_past_games_as_settle_grades_it(
        monkeypatch: pytest.MonkeyPatch) -> None:
    games = {
        10: [hockey_game(1, 900, 10, 99, [1, 1, 1], [0, 1, 0]),   # 3-1
             hockey_game(2, 800, 98, 10, [2, 0, 0], [1, 0, 1])],  # 2-2 away
        20: [hockey_game(3, 950, 20, 97, [0, 0, 1], [1, 2, 0])],  # 1-3
    }
    monkeypatch.setattr(lf.dossier, "team_games",
                        lambda con, team, before, limit: games.get(team, []))
    con = sqlite3.connect(":memory:")
    base = {"sport": "hockey", "kickoff_utc": "2026-12-04T19:00:00Z",
            "sample_k": 1, "sample_n": 3, "superbet_event_id": "1"}
    total = lf.score_forecast(base | {"market": "total", "market_id": 623,
                                      "line": 4.5, "direction": "UNDER", "period": 0},
                              con, {"t1": 10, "t2": 20}, None)
    assert total["kind"] == "count"
    assert total["sides"]["T1"]["values"] == [4.0, 4.0]
    assert total["sides"]["T2"]["values"] == [4.0]
    assert total["form_hits"]["k"] == 3 and total["expected"] == 4.0
    assert total["form_median"] == 4.0
    assert total["sample"] == {"k": 1, "n": 3, "rate": None}
    team = lf.score_forecast(base | {"market": "team_total", "market_id": 658,
                                     "subject": "T1", "line": 2.5,
                                     "direction": "OVER", "period": 0},
                             con, {"t1": 10, "t2": 20}, None)
    assert team["sides"]["own"]["values"] == [3.0, 2.0]
    assert team["sides"]["opponent_allowed"]["values"] == [3.0]
    p1 = lf.score_forecast(base | {"market": "period_handicap", "market_id": 678,
                                   "line": -0.5, "direction": "T1", "period": 1},
                           con, {"t1": 10, "t2": 20}, None)
    assert p1["kind"] == "margin"
    assert p1["sides"]["T1"]["margins"] == [1.0, -1.0]
    assert p1["sides"]["T2"]["margins"] == [-1.0]
    assert p1["form_hits"]["k"] == 2  # 1, -1, and team 2's -1 turned round = +1


def write_run(tmp_path: Path) -> Path:
    run = tmp_path / "runs" / "2026-12-04"
    run.mkdir(parents=True)
    (run / "05_sheet.json").write_text(json.dumps([row(), row(line=10.5)]))
    (run / "03_samples.json").write_text(json.dumps([corners_sample()]))
    return run


def test_attach_sets_the_block_and_writes_nothing(tmp_path: Path) -> None:
    run = write_run(tmp_path)
    before = sorted(p.name for p in run.iterdir())
    legs = [leg(), leg(sofascore_event_id=2), {"sofascore_event_id": 3,
            "sport": "cs2", "market": "map_winner", "direction": "T1"}]
    line = lf.attach(run, legs, db_path=tmp_path / "none.db")
    assert line.startswith("forecast: 3 nóg")
    assert legs[0]["forecast"]["hits"]["n"] == 20
    assert legs[1]["forecast"]["kind"] == "missing"
    assert legs[2]["forecast"]["kind"] == "probability"
    assert sorted(p.name for p in run.iterdir()) == before


def test_the_read_set_carries_what_a_sport_forecast_needs() -> None:
    for field in ("market_id", "sample_k", "sample_n"):
        assert field in rs.FIELDS


def test_nothing_that_prints_reads_the_forecast() -> None:
    for path in ("scripts/sofa/run_confidence.py", "scripts/sofa/build_coupon.py",
                 "scripts/sofa/run_sport_confidence.py", "src/bet/sofa/confidence.py",
                 "src/bet/sofa/sport_confidence.py", "scripts/sofa/run_sheet.py"):
        p = ROOT / path
        if p.exists():
            assert "leg_forecast" not in p.read_text(encoding="utf-8"), path


def section_report(line: str) -> str:
    reads = [{"sofascore_event_id": 1, "market": "corners_total", "subject": "",
              "line": 9.5, "direction": "OVER", "verdict": "KEEP",
              "author": "analyst", "reason": "rożne: 10.4 przy linii 9.5, "
              "próbka 8/20, trend ZA [dossier]"}]
    return ("Dossier przeczytane.\n\n### A – B — Liga · sofa:1\n"
            "**W skrócie:** A faworytem.\n" + line
            + "**Fakty zabójcze (przed siecią):** deszcz\n"
            "Kontekst (web): nic.\n\n```json reads\n" + json.dumps(reads) + "\n```\n")


def test_a_section_without_its_forecast_line_is_a_hook_finding_only() -> None:
    bare = section_report("")
    found = findings(bare, FORECAST_LINE_DATE, sport="tennis")
    assert any(f.startswith("PROGNOZA: mecze 1") for f in found)
    # before the rule's day: nothing
    assert not any(f.startswith("PROGNOZA") for f in findings(bare, "2026-12-04",
                                                              sport="tennis"))
    ok = section_report("**Prognoza:** rożne 10.4 vs 9.5 (ZA), 8/20, trend ZA.\n")
    assert not any(f.startswith("PROGNOZA")
                   for f in findings(ok, FORECAST_LINE_DATE, sport="tennis"))
    # never a merge refusal: a missing line is no removal without a fact
    assert not any(f.startswith(merge_reads.BLOCKING_FINDINGS) for f in found
                   if f.startswith("PROGNOZA"))
