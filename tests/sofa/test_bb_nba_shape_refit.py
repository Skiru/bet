"""The sport refit replays epochs.BB_NBA_SHAPE (NBA refit 2026-12-04):
sport_confidence.walk_forward_rows(nba_shape=True) builds every model with
the NBA's own quarter shares and noise factor and an NBA game simulates with
ScoreModel.game_noise; settled_shadow_rows reads it by each day's own rule
(None) or forced; fit_sport_confidence.py --bb-nba-shape auto|on|off carries
it, records fitted_from.bb_nba_shape and drops the switch from
fitted_from.unreplayed_switches when it does. Off: the rows as before, byte
for byte."""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from bet.sofa import epochs
from bet.sofa import score_model as sm
from bet.sofa import sport_confidence as scf
from bet.sofa.shadow import SPORTS
from scripts.sofa import fit_sport_confidence as fsc

BB = SPORTS["basketball"]
NBA = sm.BB_NBA_SHAPE_COMPETITION
OTHER = 5
DAY = 86400
# the history ends the day before 2026-12-06 (a fit for 12-06 reads it all)
END = int(datetime(2026, 12, 6, tzinfo=UTC).timestamp())
DAYS = 240
START = END - DAYS * DAY
SWITCH = datetime(2026, 12, 4, 16, 30, tzinfo=UTC)


def _event(eid: int, ts: int, comp: int, home: int, away: int,
           rng: random.Random) -> dict[str, Any]:
    # the NBA's fourth quarter is short, the third long (its own shares)
    lo = (24, 22, 28, 18) if comp == NBA else (20, 20, 20, 20)
    hp = [rng.randint(q, q + 10) for q in lo]
    ap = [rng.randint(q, q + 10) for q in lo]
    hs, as_ = sum(hp), sum(ap)
    if hs == as_:
        hp[3] += 1
        hs += 1
    return {
        "id": eid, "startTimestamp": ts,
        "tournament": {"id": comp + 1000, "name": f"L{comp}",
                       "uniqueTournament": {"id": comp, "name": f"L{comp}"},
                       "category": {"sport": {"slug": "basketball"}}},
        "status": {"type": "finished", "description": "Ended"},
        "homeTeam": {"id": home, "name": f"T{home}", "gender": "M"},
        "awayTeam": {"id": away, "name": f"T{away}", "gender": "M"},
        "homeScore": {**{f"period{i + 1}": v for i, v in enumerate(hp)},
                      "current": hs, "normaltime": hs},
        "awayScore": {**{f"period{i + 1}": v for i, v in enumerate(ap)},
                      "current": as_, "normaltime": as_},
        "winnerCode": 1 if hs > as_ else 2,
    }


def _events() -> dict[int, dict[str, Any]]:
    """One NBA game a day among ten sides (>= 200 before the last weeks, so
    the NBA's own shares are read) and one game a day of another league."""
    rng = random.Random(11)
    out: dict[int, dict[str, Any]] = {}
    eid = 1
    for d in range(DAYS):
        ts = START + d * DAY
        out[eid] = _event(eid, ts + 3600, NBA, 1 + d % 10, 11 + (d * 3) % 10,
                          rng)
        eid += 1
        out[eid] = _event(eid, ts + 7200, OTHER, 101 + d % 6, 111 + (d * 5) % 6,
                          rng)
        eid += 1
    return out


def _history() -> list[scf.HistoryGame]:
    return scf.parse_history(_events(), BB)


def _wf(nba_shape: bool | None) -> list[scf.Row]:
    history = _history()
    kw: dict[str, Any] = {} if nba_shape is None else {"nba_shape": nba_shape}
    return scf.walk_forward_rows(history, BB, END - 20 * DAY, END, 40, None,
                                 "t", True, strict_league_rate=True, **kw)


def _comp_of(rows: list[scf.Row]) -> dict[str, int]:
    comp = {e["id"]: e["tournament"]["uniqueTournament"]["id"]
            for e in _events().values()}
    return {r["game"]: comp[int(r["game"].split(":")[1])] for r in rows}


def test_off_is_the_replay_as_before() -> None:
    default, off = _wf(None), _wf(False)
    assert default == off
    assert {c for c in _comp_of(default).values()} == {NBA, OTHER}


def test_on_changes_the_nba_games_only(monkeypatch: pytest.MonkeyPatch) -> None:
    noise: dict[bool, dict[int, float]] = {False: {}, True: {}}
    arm = [False]
    real = sm.ScoreModel.simulate

    def spy(self: sm.ScoreModel, *a: Any, **k: Any) -> Any:
        noise[arm[0]][int(k["seed"])] = float(k["noise_mult"])
        return real(self, *a, **k)

    monkeypatch.setattr(sm.ScoreModel, "simulate", spy)
    off = _wf(False)
    arm[0] = True
    on = _wf(True)
    comp = _comp_of(off + on)
    split = {c: ([r for r in off if comp[r["game"]] == c],
                 [r for r in on if comp[r["game"]] == c]) for c in (NBA, OTHER)}
    # another league: every row as before
    assert split[OTHER][0] and split[OTHER][0] == split[OTHER][1]
    # the NBA: the same games, priced on its own shares and noise
    a, b = split[NBA]
    assert a and {r["game"] for r in a} == {r["game"] for r in b}
    assert [r["p"] for r in a] != [r["p"] for r in b]
    # noise: an NBA game x1.1 on the freshness factor, another league's as is
    nba_ids = {int(g.split(":")[1]) for g, c in comp.items() if c == NBA}
    assert nba_ids and set(noise[False]) == set(noise[True])
    for seed, base in noise[False].items():
        want = base * sm.BB_NBA_SHAPE_NOISE if seed in nba_ids else base
        assert noise[True][seed] == pytest.approx(want, rel=1e-12)


def _settled_dir(tmp_path: Path, dates: list[str]) -> tuple[str, dict[int, Any]]:
    events = _events()
    last = max(events)
    nba = next(e for k, e in sorted(events.items(), reverse=True)
               if e["tournament"]["uniqueTournament"]["id"] == NBA)
    other = events[last]
    assert other["tournament"]["uniqueTournament"]["id"] == OTHER
    entries = {}
    for i, ev in enumerate((nba, other)):
        entries[str(900 + i)] = {
            "state": "SETTLED", "sofascore_event_id": ev["id"],
            "home_is_team1": True,
            "graded": [
                {"outcome": "WIN", "market_id": 753, "family": "total",
                 "period": 0, "subject": "", "line": 200.5, "side": "OVER"},
                {"outcome": "LOSS", "market_id": 788, "family": "quarter_total",
                 "period": 4, "subject": "", "line": 45.5, "side": "OVER"},
            ]}
    for d in dates:
        path = tmp_path / "shadow" / "basketball" / d / "settled.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"events": entries}), encoding="utf-8")
    return str(tmp_path), events


DATES = ["2026-12-03", "2026-12-04", "2026-12-05"]


@pytest.mark.parametrize(("flag", "want"), [
    (None, [False, True, True]),   # each day's own rule, at its last second
    (True, [True, True, True]),
    (False, [False, False, False]),
])
def test_settled_rows_read_the_days_rule_or_the_flag(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        flag: bool | None, want: list[bool]) -> None:
    monkeypatch.setattr(epochs, "BB_NBA_SHAPE_FROM_UTC", SWITCH)
    runs, events = _settled_dir(tmp_path, DATES)
    seen: list[bool] = []
    real = scf.build_model

    def spy(*a: Any, **k: Any) -> sm.ScoreModel:
        seen.append(bool(k.get("nba_shape")))
        return real(*a, **k)

    monkeypatch.setattr(scf, "build_model", spy)
    kw: dict[str, Any] = {} if flag is None else {"nba_shape": flag}
    rows = scf.settled_shadow_rows(runs, BB, DATES, events, _history(), 40,
                                   True, **kw)
    assert seen == want
    assert rows


def test_settled_rows_change_the_nba_lines_only(tmp_path: Path) -> None:
    runs, events = _settled_dir(tmp_path, ["2026-12-03"])
    off = scf.settled_shadow_rows(runs, BB, ["2026-12-03"], events, _history(),
                                  40, True, nba_shape=False)
    on = scf.settled_shadow_rows(runs, BB, ["2026-12-03"], events, _history(),
                                 40, True, nba_shape=True)
    by = {"900": "nba", "901": "other"}
    pick = {(by[r["game"].rsplit(":", 1)[1]], r["family"]): r["p"]
            for r in off}
    got = {(by[r["game"].rsplit(":", 1)[1]], r["family"]): r["p"] for r in on}
    assert set(pick) == set(got) == {("nba", "total"), ("nba", "quarter_total"),
                                     ("other", "total"),
                                     ("other", "quarter_total")}
    assert pick[("other", "total")] == got[("other", "total")]
    assert pick[("other", "quarter_total")] == got[("other", "quarter_total")]
    assert pick[("nba", "quarter_total")] != got[("nba", "quarter_total")]


def test_the_fit_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(epochs, "BB_NBA_SHAPE_FROM_UTC", SWITCH)
    on = fsc.bb_nba_shape_on
    assert on("basketball", "2026-12-05", "auto") is True
    assert on("basketball", "2026-12-04", "auto") is False  # 00:00Z < 16:30Z
    assert on("basketball", "2026-12-04", "on") is True
    assert on("basketball", "2026-12-05", "off") is False
    assert on("hockey", "2026-12-05", "on") is False
    monkeypatch.setattr(epochs, "BB_NBA_SHAPE_FROM_UTC", None)
    assert on("basketball", "2026-12-05", "auto") is False


def test_a_fit_that_carries_it_does_not_warn(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(epochs, "BB_NBA_SHAPE_FROM_UTC", SWITCH)
    (line,) = fsc.unreplayed_switches("basketball", "2026-12-05")
    assert line.startswith("BB_NBA_SHAPE is on for 2026-12-05")
    assert fsc.unreplayed_switches("basketball", "2026-12-05",
                                   replayed=("BB_NBA_SHAPE",)) == []


class _Args:
    holdout_days = 5
    fit_days = 15
    sims = 30
    max_games = None
    max_holdout_games = None
    bb_freshness = "on"
    hk_late_in_mean = "off"
    cs2_decider_posterior = "off"
    cs2_burn_in_days = 0
    effective_n = True
    monotone = True
    events_cache = None
    market_lines = None

    def __init__(self, nba: str) -> None:
        self.bb_nba_shape = nba

    def __getattr__(self, name: str) -> object:
        return None


SETTLED_FLAG: list[object] = []
_REAL_SETTLED = scf.settled_shadow_rows


def _fit(nba: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
         ) -> tuple[dict[str, Any], dict[str, list[scf.Row]]]:
    monkeypatch.setattr(epochs, "BB_NBA_SHAPE_FROM_UTC", SWITCH)
    monkeypatch.setattr(fsc, "_events", lambda *a, **k: _events())
    monkeypatch.setattr(fsc, "market_lines_for", lambda *a, **k: None)
    def settled(*a: Any, **k: Any) -> list[scf.Row]:
        SETTLED_FLAG.append(k.get("nba_shape"))
        return _REAL_SETTLED(*a, **k)

    monkeypatch.setattr(fsc.scf, "settled_shadow_rows", settled)
    return fsc.fit_sport("basketball", "2026-12-06", _Args(nba),  # type: ignore[arg-type]
                         "unused.db", str(tmp_path))


def test_the_fit_records_it_and_off_warns(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
        capsys: pytest.CaptureFixture[str]) -> None:
    SETTLED_FLAG.clear()
    auto, rows_auto = _fit("auto", monkeypatch, tmp_path)
    assert auto["fitted_from"]["bb_nba_shape"] is True
    assert "unreplayed_switches" not in auto["fitted_from"]
    assert "BB_NBA_SHAPE" not in capsys.readouterr().err
    on, rows_on = _fit("on", monkeypatch, tmp_path)
    assert on["fitted_from"]["bb_nba_shape"] is True
    assert rows_on == rows_auto
    off, rows_off = _fit("off", monkeypatch, tmp_path)
    assert "bb_nba_shape" not in off["fitted_from"]
    (line,) = off["fitted_from"]["unreplayed_switches"]
    assert line.startswith("BB_NBA_SHAPE is on for 2026-12-06")
    assert "BB_NBA_SHAPE" in capsys.readouterr().err
    assert rows_off["history_fit"] and rows_off["history_holdout"]
    assert rows_off["history_fit"] != rows_on["history_fit"]
    # one value for the settled days too (as --bb-freshness): auto, on, off
    assert SETTLED_FLAG == [True, True, False]
