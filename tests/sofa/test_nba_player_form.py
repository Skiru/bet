"""The NBA player form (statistics-first run 2026-12-04, epochs.NBA_PLAYER_FORM,
config/sofa_nba_player_form.json): a recency-weighted rate, the NBA minutes'
half-life and the back-to-back factor in bet.sofa.player_model, only for an
NBA game and only under the switch; the marker on the pre-game row, the
settle-time row and the SPORT_CONFIDENCE leg; hockey and other basketball
leagues untouched; a player refit warns. Offline: a small SQLite file."""

from __future__ import annotations

import json
import math
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from bet.sofa import epochs
from bet.sofa import player_model as pm
from bet.sofa.shadow import SPORTS, ShadowLine
from scripts.sofa import fit_player_model, run_sport_confidence, settle_shadow
from tests.sofa.test_player_model import _record as hockey_record
from tests.sofa.test_player_model import entry, hockey_history, make_db

PTS = 233565  # basketball player_points
HOME, AWAY = 10, 20
KICKOFF = datetime(2026, 11, 20, 1, tzinfo=UTC)
KO_TS = int(KICKOFF.timestamp())
GAME_DAY = "2026-11-20"
NBA, EUROLEAGUE = 132, 138
ON = datetime(2026, 1, 1, tzinfo=UTC)


def add_bb_game(conn: sqlite3.Connection, eid: int, ts: int,
                players: list[dict[str, Any]], comp: int = NBA,
                home: int = HOME, away: int = AWAY) -> None:
    lineups = {
        "home": {"players": [p for p in players if p["teamId"] == home]},
        "away": {"players": [p for p in players if p["teamId"] != home]},
    }
    for team in (home, away):
        conn.execute("INSERT INTO sofa_listing_event VALUES (?, 'last', ?, ?, 'x')",
                     (team, eid, ts))
    conn.execute(
        "INSERT INTO sofa_event_stats VALUES (?, 'x', NULL, NULL, 'finished', ?)",
        (eid, json.dumps(lineups)))
    event = {
        "id": eid, "startTimestamp": ts,
        "homeTeam": {"id": home, "name": "Home"},
        "awayTeam": {"id": away, "name": "Away"},
        "tournament": {"name": "League", "uniqueTournament": {"id": comp}},
    }
    conn.execute("INSERT INTO sofa_listed_event VALUES (?, 'basketball', ?, 'x', ?)",
                 (eid, ts, json.dumps(event)))


def bb_history(conn: sqlite3.Connection, comp: int = NBA,
               back_to_back: bool = False) -> None:
    """Kowalski (home) scores 10..18 in varying minutes over 12 games two days
    apart; a team-mate and an opponent fill the pool. `back_to_back`: one
    more game for both teams 20 h before the kickoff."""
    days = [2 * (i + 1) for i in range(12)]
    games = [(KO_TS - d * 86400, i) for i, d in enumerate(days)]
    if back_to_back:
        games.append((KO_TS - 20 * 3600, 99))
    for ts, i in games:
        add_bb_game(conn, 1000 + i, ts, [
            entry(HOME, 1, "Jan Kowalski",
                  {"secondsPlayed": 1500 + 120 * (i % 5), "points": 10 + 2 * (i % 5)},
                  "G"),
            entry(HOME, 2, "Piotr Nowak", {"secondsPlayed": 1700, "points": 12}, "F"),
            entry(AWAY, 3, "Adam Lis", {"secondsPlayed": 1600, "points": 9}, "C"),
        ], comp)
    conn.commit()


def pts_line(side: str = "OVER", value: float = 13.5) -> ShadowLine:
    return ShadowLine("1", PTS, "player_points", 0, "Kowalski, Jan", value, side, 1.9)


def apps(conn: sqlite3.Connection) -> list[pm.Appearance]:
    return pm.load_appearances(conn, "basketball", [HOME, AWAY], KO_TS - 60, None,
                               team_from_side=True)


# --- the measured replay's formula, verbatim (data/stat_2026-12-04/nba_players/
# replay2.py `dist`, its pm.* names and module globals made arguments) -----


def _replay_dist(sample: list[tuple[float, float]], pool: pm.Pool,
                 prm: pm.SportParams, rate_hl: float | None, min_hl: float,
                 scale: float = 1.0) -> tuple[list[float], float]:
    n = len(sample); seconds = sum(s for s, _ in sample); total = sum(v for _, v in sample); mean_s = seconds / n  # noqa: E501, E702
    pool_rate = pool.sum_v / pool.sum_s if pool.sum_s > 0 else total / seconds
    k = prm.prior_games * mean_s
    if rate_hl is None: rate = (total + k * pool_rate) / (seconds + k)  # noqa: E701
    else:
        rw = [0.5 ** (i / rate_hl) for i in range(n)]
        sc = n / sum(rw); rw = [w * sc for w in rw]  # noqa: E702
        rate = (sum(w * v for w, (_, v) in zip(rw, sample, strict=True)) + k * pool_rate) / (sum(w * s for w, (s, _) in zip(rw, sample, strict=True)) + k)  # noqa: E501
    weights = [0.5 ** (i / min_hl) for i in range(n)]; wt = sum(weights)  # noqa: E702
    es = sum(w * s for w, (s, _) in zip(weights, sample, strict=True)) / wt
    spread = sum(w * (s - es) ** 2 for w, (s, _) in zip(weights, sample, strict=True)) / wt  # noqa: E501
    cv = math.sqrt(spread) / max(es, 1.0); sigma = math.sqrt(prm.sig_a ** 2 + cv ** 2)  # noqa: E702, E501
    phi_own = pm.pearson_dispersion(sample); parts = [(float(n), phi_own)] if phi_own is not None else []  # noqa: E501, E702
    if pool.phi is not None: parts.append((float(prm.k_phi), pool.phi))  # noqa: E701
    ww = sum(w for w, _ in parts); phi = max(sum(w * v for w, v in parts) / ww if ww > 0 else 1.0, 1.0)  # noqa: E501, E702
    norm = sum(pm._GH_WEIGHTS)
    mus = [scale * rate * es * math.exp(sigma * math.sqrt(2.0) * x - 0.5 * sigma * sigma) for x in pm._GH_NODES]  # noqa: E501
    kmax = int(max(mus) + 12.0 * math.sqrt(max(phi * max(mus), 1.0)) + 12); pmf = [0.0] * (kmax + 1)  # noqa: E501, E702
    for w, mu in zip(pm._GH_WEIGHTS, mus, strict=True):
        for i, v in enumerate(pm.nb_pmf(mu, phi * mu, kmax)): pmf[i] += w / norm * v  # noqa: E701
    return pmf, sum(w / norm * mu for w, mu in zip(pm._GH_WEIGHTS, mus, strict=True))


SAMPLE = [(1500.0 + 97 * (i % 7), float(8 + 3 * (i % 4))) for i in range(30)]
POOL = pm.Pool(sum_v=900.0, sum_s=100_000.0, sum_sq=9000.0, n=80, phi=1.4)


def test_the_defaults_are_the_installed_model_and_the_form_is_the_replay() -> None:
    prm = pm.load_params()["basketball"]
    assert pm.count_distribution(SAMPLE, POOL, prm) == _replay_dist(
        SAMPLE, POOL, prm, None, prm.hl_minutes)
    form = pm.load_form()
    for scale in (1.0, form.back_to_back_factors["player_points"],
                  form.back_to_back_factors["player_blocks"]):
        got = pm.count_distribution(
            SAMPLE, POOL, prm, rate_half_life=form.rate_half_life,
            minutes_half_life=form.minutes_half_life, scale=scale)
        assert got == _replay_dist(SAMPLE, POOL, prm, form.rate_half_life,
                                   form.minutes_half_life, scale)
    # the factor scales the expected count, nothing else
    base = pm.count_distribution(SAMPLE, POOL, prm, rate_half_life=20.0,
                                 minutes_half_life=3.0)[1]
    b2b = pm.count_distribution(SAMPLE, POOL, prm, rate_half_life=20.0,
                                minutes_half_life=3.0, scale=1.059)[1]
    assert b2b / base == pytest.approx(1.059, rel=1e-12)


def test_the_form_file_holds_the_measured_constants_with_provenance() -> None:
    form = pm.load_form()
    assert form.competition_id == NBA
    assert (form.rate_half_life, form.minutes_half_life) == (20.0, 3.0)
    assert form.back_to_back_max_rest_s == 1.5 * 86400
    families = [s.family for s in fit_player_model.family_specs("basketball")]
    assert sorted(form.back_to_back_factors) == sorted(families)
    assert form.back_to_back_factors["player_points"] == 1.059
    assert form.back_to_back_factors["player_blocks"] == 0.9666
    doc = json.loads((pm.config_path(pm.NBA_FORM_FILE)).read_text("utf-8"))
    assert "nba_players.md" in doc["fitted_from"]["evidence"]
    with pytest.raises(ValueError):
        pm.parse_form({**doc, "model": "other"})
    with pytest.raises(ValueError):
        pm.parse_form({k: v for k, v in doc.items() if k != "fitted_from"})


def test_the_game_form_is_the_nba_only_and_reads_the_teams_newest_game(
        tmp_path: Path) -> None:
    conn = make_db(tmp_path / "db.sqlite")
    bb_history(conn, back_to_back=True)
    form = pm.game_form(conn, "basketball", [HOME, AWAY], KO_TS - 60, None)
    assert form is not None and form.start_ts == KO_TS
    assert form.last_game_ts == {HOME: KO_TS - 20 * 3600, AWAY: KO_TS - 20 * 3600}
    assert form.back_to_back(HOME) and form.back_to_back(AWAY)
    # hockey, one team, another competition (the caller's own, at settle)
    assert pm.game_form(conn, "hockey", [HOME, AWAY], KO_TS - 60, None) is None
    assert pm.game_form(conn, "basketball", [HOME], KO_TS - 60, None) is None
    assert pm.game_form(conn, "basketball", [HOME, AWAY], KO_TS - 60, None,
                        competition=EUROLEAGUE) is None
    assert pm.game_form(conn, "basketball", [HOME, AWAY], KO_TS - 60, None,
                        competition=NBA) is not None
    # the game itself is excluded by id: the team's game before it reads
    rested = pm.game_form(conn, "basketball", [HOME, AWAY], KO_TS - 60, 1099)
    assert rested is not None and not rested.back_to_back(HOME)
    assert rested.last_game_ts[HOME] == KO_TS - 2 * 86400


def test_a_euroleague_game_has_no_form(tmp_path: Path) -> None:
    conn = make_db(tmp_path / "db.sqlite")
    bb_history(conn, comp=EUROLEAGUE, back_to_back=True)
    assert pm.game_form(conn, "basketball", [HOME, AWAY], KO_TS - 60, None) is None


def test_line_probability_under_the_form_marks_and_scales_a_back_to_back(
        tmp_path: Path) -> None:
    rested_db = make_db(tmp_path / "rested.sqlite")
    bb_history(rested_db)
    b2b_db = make_db(tmp_path / "b2b.sqlite")
    bb_history(b2b_db, back_to_back=True)
    prm = pm.load_params()["basketball"]
    rested_form = pm.game_form(rested_db, "basketball", [HOME, AWAY], KO_TS - 60, None)
    assert rested_form is not None and not rested_form.back_to_back(HOME)
    # the same sample, the team's last game moved to 20 h before
    b2b_form = pm.GameForm(rested_form.params, KO_TS,
                           {HOME: KO_TS - 20 * 3600, AWAY: KO_TS - 3 * 86400})
    a = apps(rested_db)
    off = pm.line_probability(pts_line(), "basketball", a, prm)
    rested = pm.line_probability(pts_line(), "basketball", a, prm, form=rested_form)
    b2b = pm.line_probability(pts_line(), "basketball", a, prm, form=b2b_form)
    assert off.form_rule is None and off.back_to_back is None
    assert (rested.form_rule, rested.back_to_back) == (epochs.NBA_PLAYER_FORM, False)
    assert (b2b.form_rule, b2b.back_to_back) == (epochs.NBA_PLAYER_FORM, True)
    assert rested.mean is not None and b2b.mean is not None and off.mean is not None
    assert b2b.mean / rested.mean == pytest.approx(1.059, rel=1e-9)
    assert rested.p != off.p and b2b.p is not None and rested.p is not None
    assert b2b.p > rested.p  # more points expected: OVER more likely
    # the marker goes on the row only under the form
    assert pm.NBA_FORM_RULE_KEY not in pm.model_fields(off)
    fields = pm.model_fields(b2b)
    assert fields[pm.NBA_FORM_RULE_KEY] == epochs.NBA_PLAYER_FORM
    assert fields[pm.NBA_BACK_TO_BACK_KEY] is True
    assert {pm.NBA_FORM_RULE_KEY, pm.NBA_BACK_TO_BACK_KEY} <= set(pm.MODEL_KEYS)
    # the opponent's player reads his own team's rest
    opp = pm.line_probability(
        ShadowLine("1", PTS, "player_points", 0, "Lis, Adam", 8.5, "OVER", 1.9),
        "basketball", a, prm, form=b2b_form)
    assert opp.back_to_back is False


def _bb_record() -> dict[str, Any]:
    return {
        "fetched_at_utc": "2026-11-19T22:00:00Z",
        "superbet_event_id": "1",
        "kickoff_utc": "2026-11-20T01:00:00Z",
        "team1": "Home", "team2": "Away",
        "lines": [pts_line(side).as_dict() for side in ("OVER", "UNDER")],
    }


def _forecast(conn: sqlite3.Connection, switch: datetime | None,
              monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    monkeypatch.setattr(epochs, "NBA_PLAYER_FORM_FROM_UTC", switch)
    now = int(datetime(2026, 11, 19, 22, tzinfo=UTC).timestamp())
    return pm.forecast_records(conn, "basketball", "basketball", [_bb_record()],
                               "x", set(), now, {}, {"1": (HOME, AWAY)})


def test_forecast_records_off_is_the_model_as_installed_and_on_marks_the_nba(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    conn = make_db(tmp_path / "db.sqlite")
    bb_history(conn, back_to_back=True)
    off = _forecast(conn, None, monkeypatch)
    assert len(off) == 2 and all(r["model_p"] is not None for r in off)
    assert not any(pm.NBA_FORM_RULE_KEY in r or pm.NBA_BACK_TO_BACK_KEY in r
                   for r in off)
    plain = pm.line_probability(pts_line(), "basketball", apps(conn),
                                pm.load_params()["basketball"])
    assert off[0]["model_p"] == round(plain.p or 0.0, 4)
    # the switch reads the game's day and the snapshot clock
    later = _forecast(conn, datetime(2026, 11, 21, tzinfo=UTC), monkeypatch)
    assert later == off
    on = _forecast(conn, ON, monkeypatch)
    assert [r[pm.NBA_FORM_RULE_KEY] for r in on] == [epochs.NBA_PLAYER_FORM] * 2
    assert [r[pm.NBA_BACK_TO_BACK_KEY] for r in on] == [True, True]
    assert on[0]["model_p"] != off[0]["model_p"]
    assert on[0]["model_p"] + on[1]["model_p"] == pytest.approx(1.0, abs=2e-4)
    # an unchanged number under a new marker is written again
    sig_off, sig_on = pm.forecast_signature(off[0]), pm.forecast_signature(
        {**off[0], pm.NBA_FORM_RULE_KEY: epochs.NBA_PLAYER_FORM})
    assert sig_off != sig_on


def test_other_leagues_and_hockey_are_byte_identical_under_the_switch(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    euro = make_db(tmp_path / "euro.sqlite")
    bb_history(euro, comp=EUROLEAGUE, back_to_back=True)
    assert json.dumps(_forecast(euro, ON, monkeypatch)) == json.dumps(
        _forecast(euro, None, monkeypatch))
    hockey = make_db(tmp_path / "hockey.sqlite")
    hockey_history(hockey)
    hockey.commit()
    ko = int(datetime(2026, 9, 28, 16, tzinfo=UTC).timestamp())
    rows = {}
    for label, switch in (("off", None), ("on", ON)):
        monkeypatch.setattr(epochs, "NBA_PLAYER_FORM_FROM_UTC", switch)
        rows[label] = pm.forecast_records(hockey, "hockey", "ice-hockey",
                                          [hockey_record(hockey_team2())], "x",
                                          set(), ko)
    assert rows["off"] and any(r["model_p"] is not None for r in rows["off"])
    assert json.dumps(rows["on"]) == json.dumps(rows["off"])


def hockey_team2() -> str:
    from tests.sofa.test_shadow import T2

    return T2


def _settled(lineups: dict[str, Any]) -> list[dict[str, Any]]:
    return [{
        "superbet_event_id": "1", "market_id": PTS, "family": "player_points",
        "period": 0, "subject": "Kowalski, Jan", "line": 13.5, "side": "OVER",
        "odds": 1.9,
    }]


def test_the_settle_time_number_reads_the_games_own_competition(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "db.sqlite"
    conn = make_db(path)
    bb_history(conn, back_to_back=True)
    conn.close()
    box = {"home": {"players": [entry(HOME, 1, "Jan Kowalski",
                                      {"secondsPlayed": 1800, "points": 15}, "G")]},
           "away": {"players": [entry(AWAY, 3, "Adam Lis",
                                      {"secondsPlayed": 1800, "points": 9}, "C")]}}
    box_ids = pm.box_player_ids(box)

    def settle(comp: int, switch: datetime | None) -> dict[str, Any]:
        monkeypatch.setattr(epochs, "NBA_PLAYER_FORM_FROM_UTC", switch)
        event = {"id": 5000, "startTimestamp": KO_TS,
                 "homeTeam": {"id": HOME}, "awayTeam": {"id": AWAY},
                 "tournament": {"uniqueTournament": {"id": comp}}}
        out = settle_shadow._settle_time_model(
            _settled(box), SPORTS["basketball"], event, {}, KICKOFF, str(path),
            box_ids)
        return out[0][1]

    off = settle(NBA, None)
    assert off["model_p"] is not None and pm.NBA_FORM_RULE_KEY not in off
    on = settle(NBA, ON)
    assert on[pm.NBA_FORM_RULE_KEY] == epochs.NBA_PLAYER_FORM
    assert on[pm.NBA_BACK_TO_BACK_KEY] is True and on["model_p"] != off["model_p"]
    # the listing says NBA, the game's own payload another league: no form
    assert settle(EUROLEAGUE, ON) == off
    # tipped off before the switch's clock, settled after it (a resettle
    # sweep on the game's own day): priced without the form, settled so
    assert settle(NBA, KICKOFF + timedelta(hours=1)) == off


def test_the_sport_leg_carries_the_marker_of_its_pregame_row(tmp_path: Path) -> None:
    day = "2026-11-20"
    folder = tmp_path / "shadow" / "basketball" / day
    folder.mkdir(parents=True)
    base = {"superbet_event_id": "1", "market_id": PTS, "subject": "Kowalski, Jan",
            "line": 13.5, "model_p": 0.6}
    rows = [
        {**base, "side": "OVER", "fetched_at_utc": "2026-11-19T21:00:00Z"},
        {**base, "side": "OVER", "fetched_at_utc": "2026-11-19T22:00:00Z",
         "model_p": 0.62, pm.NBA_FORM_RULE_KEY: epochs.NBA_PLAYER_FORM},
        {**base, "side": "UNDER", "fetched_at_utc": "2026-11-19T21:00:00Z",
         pm.NBA_FORM_RULE_KEY: epochs.NBA_PLAYER_FORM},
        {**base, "side": "UNDER", "fetched_at_utc": "2026-11-19T22:00:00Z",
         "model_p": 0.38},
    ]
    (folder / pm.PLAYER_MODEL_FILE).write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    at = datetime(2026, 11, 19, 23, tzinfo=UTC)
    rules: dict[tuple[Any, ...], str] = {}
    ps = run_sport_confidence.pregame_player_p(str(tmp_path), "basketball", day, at,
                                               rules)
    over = ("1", PTS, "Kowalski, Jan", 13.5, "OVER")
    under = over[:4] + ("UNDER",)
    assert ps == {over: 0.62, under: 0.38}
    assert rules == {over: epochs.NBA_PLAYER_FORM}  # the newest row's marker only
    fc = run_sport_confidence.DbForecaster(db_path="unused", at=at, date=day,
                                           runs_dir=str(tmp_path))
    ev = SimpleNamespace(superbet_event_id="1", source_date=day)
    for side, want in (("OVER", {pm.NBA_FORM_RULE_KEY: epochs.NBA_PLAYER_FORM}),
                       ("UNDER", {})):
        ln = SimpleNamespace(market_id=PTS, subject="Kowalski, Jan", line=13.5,
                             side=side)
        assert fc._player_p("basketball", ev, ln) is not None
        assert fc.player_form_rule("basketball", ev, ln) == want
    hockey_ln = SimpleNamespace(market_id=230023, subject="x", line=1.5, side="OVER")
    assert fc.player_form_rule("hockey", ev, hockey_ln) == {}


def test_the_switch_reads_the_day_and_the_clock(
        monkeypatch: pytest.MonkeyPatch) -> None:
    at = datetime(2026, 12, 5, 5, tzinfo=UTC)
    monkeypatch.setattr(epochs, "NBA_PLAYER_FORM_FROM_UTC", None)
    assert not epochs.nba_player_form("2026-12-31", at + timedelta(days=30))
    monkeypatch.setattr(epochs, "NBA_PLAYER_FORM_FROM_UTC", at)
    assert epochs.nba_player_form("2026-12-06", at)
    assert not epochs.nba_player_form("2026-12-06", at - timedelta(minutes=1))
    assert not epochs.nba_player_form("2026-12-04", at + timedelta(days=1))


def test_a_player_refit_warns_while_the_form_is_set(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(epochs, "NBA_PLAYER_FORM_FROM_UTC", None)
    assert fit_player_model.unreplayed_switches(("basketball", "hockey")) == []
    monkeypatch.setattr(epochs, "NBA_PLAYER_FORM_FROM_UTC", ON)
    assert fit_player_model.unreplayed_switches(("hockey",)) == []
    warned = fit_player_model.unreplayed_switches(("basketball", "hockey"))
    assert len(warned) == 1 and "NBA_PLAYER_FORM" in warned[0]
    assert pm.NBA_FORM_FILE in warned[0]
    src = (Path(fit_player_model.__file__)).read_text(encoding="utf-8")
    assert '{"unreplayed_switches": unreplayed}' in src
