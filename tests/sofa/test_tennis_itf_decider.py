"""epochs.TENNIS_ITF_DECIDER (statistics-first run 2026-12-04, rule A0 of
docs/sofa/evidence/statystyka_2026-12-04/tennis_itf.md; from 2026-12-05
00:00Z): the tennis point model's decider book is keyed by (tournament,
qualifying round) with the (tier, gender, qualifying) pool as the fallback -
an ITF week's unique tournament holds a qualifying that plays a 10-point
match tiebreak and a main draw that plays a full third set. Off: the book of
the tournament alone, exactly as before. Offline: hand-built histories."""

from __future__ import annotations

import dataclasses
import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from bet.sofa import epochs
from bet.sofa import rebuild_plan as rp
from bet.sofa import tennis_point_sheet as tps
from bet.sofa.config import SofaConfig
from bet.sofa.tennis_point_model import (
    DECIDER_KEY_MIN,
    DECIDER_POOL_MIN,
    DeciderBook,
    PointMatch,
    PointModel,
    SideServe,
    _with_serve,
    is_qualifying,
    point_match_from_event,
)
from scripts.sofa import run_sheet
from scripts.sofa.run_sheet import (
    AUDIT_MARKER_FIELDS,
    process_fixture,
    sheet_row_json,
    stamp_marker,
)
from tests.sofa.test_player_markets import dataclasses_replace_tennis
from tests.sofa.test_tennis_point_wiring import _offer, _samples

ON = datetime(2026, 12, 5, 0, 0, tzinfo=UTC)
LIMIT = timedelta(minutes=45)


# --------------------------------------------------------------------------
# The switch
# --------------------------------------------------------------------------


def test_the_switch_is_from_12_05_and_by_the_build_clock() -> None:
    assert epochs.TENNIS_ITF_DECIDER == "tennis_decider_by_round_v1"
    assert epochs.TENNIS_ITF_DECIDER_FROM_UTC == ON
    assert not epochs.tennis_itf_decider("2026-12-04", ON - timedelta(hours=1))
    # a 12-04 rebuild after midnight stays on the old book (the day's rule)
    assert not epochs.tennis_itf_decider("2026-12-04", ON + timedelta(hours=1))
    assert not epochs.tennis_itf_decider("2026-12-05", ON - timedelta(minutes=1))
    assert epochs.tennis_itf_decider("2026-12-05", ON)
    assert epochs.tennis_itf_decider("2026-12-06", ON + timedelta(days=1))


# --------------------------------------------------------------------------
# Qualifying
# --------------------------------------------------------------------------


def test_qualifying_is_the_round_name_or_the_tournament_name() -> None:
    assert is_qualifying("Qualifications", "ITF M15 Antalya")
    assert is_qualifying(None, "Australian Open, Qualification")
    assert is_qualifying("Round of 32", "ITF W35 Qualifying")
    assert not is_qualifying("Round of 32", "ITF M15 Antalya")
    assert not is_qualifying(None, None)
    # the measured rule: only Sofascore's exact round name, else the name
    assert not is_qualifying("Qualification round 1", "ITF M25 Monastir")


def _event(eid: int, round_name: str | None,
           name: str = "ITF M15") -> dict[str, object]:
    event: dict[str, object] = {
        "id": eid, "startTimestamp": 1000, "status": {"type": "finished",
                                                       "description": "Ended"},
        "winnerCode": 1,
        "tournament": {"name": name, "uniqueTournament": {"id": 99},
                       "category": {"name": "ITF Men",
                                    "sport": {"slug": "tennis"}}},
        "homeTeam": {"id": 1, "type": 1, "name": "A"},
        "awayTeam": {"id": 2, "type": 1, "name": "B"},
        "homeScore": {"period1": 6, "period2": 4, "period3": 10},
        "awayScore": {"period1": 4, "period2": 6, "period3": 7},
        "groundType": "Clay",
    }
    if round_name is not None:
        event["roundInfo"] = {"round": 1, "name": round_name}
    return event


def test_a_history_match_carries_its_round_through_the_serve_counts() -> None:
    q = point_match_from_event(_event(1, "Qualifications"))
    md = point_match_from_event(_event(2, "Round of 32"))
    bare = point_match_from_event(_event(3, None))
    named = point_match_from_event(_event(4, None, "ITF M15 Qualifying"))
    assert q is not None and q.qualifying and q.match_tiebreak_decider
    assert md is not None and not md.qualifying
    assert bare is not None and not bare.qualifying
    assert named is not None and named.qualifying
    serve = SideServe(played=60, won=40, aces=3, dfs=2)
    assert _with_serve(q, (serve, serve)).qualifying


def test_a_fixture_reads_its_round_from_02_fixtures() -> None:
    kick = datetime(2026, 12, 5, 9, tzinfo=UTC)
    args = (7, kick, 1, 2, "ITF Men", "Clay", 99, 3, {1: False})
    assert tps.fixture_match(*args, round_name="Qualifications",
                             competition_name="ITF M15 Antalya").qualifying
    md = tps.fixture_match(*args, round_name="Round of 32",
                           competition_name="ITF M15 Antalya")
    assert md is not None and not md.qualifying
    # the old call (no round) is main draw
    old = tps.fixture_match(*args)
    assert old is not None and not old.qualifying


# --------------------------------------------------------------------------
# The book
# --------------------------------------------------------------------------


def _m(eid: int, ts: int, *, tournament: int | None = 99, qualifying: bool,
       mtb: bool, tier: str = "ITF", female: bool = False,
       sets: int = 3, completed: bool = True) -> PointMatch:
    three = ((6, 4), (4, 6), (1, 0) if mtb else (6, 3))
    return PointMatch(
        event_id=eid, ts=ts, tier=tier, surface="clay", female=female,
        tournament=tournament, home_id=1000 + eid, away_id=2000 + eid,
        home_won=True, sets=three[:sets], completed=completed, best_of=3,
        match_tiebreak_decider=mtb and sets == 3, qualifying=qualifying)


def _fed(book: DeciderBook, matches: list[PointMatch]) -> DeciderBook:
    for m in matches:
        book.update(m)
    return book


def test_by_round_splits_an_itf_week_the_old_book_pools() -> None:
    # one ITF week: 6 qualifying three-setters (match tiebreak), 4 main-draw
    # three-setters (full set) - the old book's majority says "tiebreak" for
    # the main draw too
    week = ([_m(i, i, qualifying=True, mtb=True) for i in range(6)]
            + [_m(10 + i, 10 + i, qualifying=False, mtb=False) for i in range(4)])
    q = _m(100, 100, qualifying=True, mtb=False)
    md = _m(101, 100, qualifying=False, mtb=False)
    old = _fed(DeciderBook(), week)
    assert old.decider_is_tiebreak(q) and old.decider_is_tiebreak(md)
    new = _fed(DeciderBook(by_round=True), week)
    assert new.decider_is_tiebreak(q)
    assert not new.decider_is_tiebreak(md)


def test_the_key_decides_from_three_three_setters_by_strict_majority() -> None:
    assert DECIDER_KEY_MIN == 3 and DECIDER_POOL_MIN == 20
    probe = _m(100, 100, qualifying=True, mtb=False)
    two = _fed(DeciderBook(by_round=True),
               [_m(i, i, qualifying=True, mtb=True) for i in range(2)])
    assert not two.decider_is_tiebreak(probe)  # 2 < 3, empty pool: full set
    three = _fed(DeciderBook(by_round=True),
                 [_m(i, i, qualifying=True, mtb=True) for i in range(3)])
    assert three.decider_is_tiebreak(probe)
    tie = _fed(DeciderBook(by_round=True),
               [_m(i, i, qualifying=True, mtb=i < 2) for i in range(4)])
    assert not tie.decider_is_tiebreak(probe)  # 2 of 4: no majority


def _pool(n: int, mtb: bool, *, qualifying: bool = True) -> list[PointMatch]:
    # n three-setters of other tournaments of the same (tier, gender, round)
    return [_m(500 + i, i, tournament=500 + i // 2, qualifying=qualifying,
               mtb=mtb) for i in range(n)]


def test_below_the_key_minimum_the_pool_decides_from_twenty() -> None:
    probe = _m(100, 10_000, tournament=7, qualifying=True, mtb=False)
    assert not _fed(DeciderBook(by_round=True),
                    _pool(19, True)).decider_is_tiebreak(probe)
    assert _fed(DeciderBook(by_round=True),
                _pool(20, True)).decider_is_tiebreak(probe)
    # the pool is per round: a qualifying pool says nothing of the main draw
    md = dataclasses.replace(probe, qualifying=False)
    assert not _fed(DeciderBook(by_round=True),
                    _pool(40, True)).decider_is_tiebreak(md)
    # ... per gender and per tier
    women = dataclasses.replace(probe, female=True)
    assert not _fed(DeciderBook(by_round=True),
                    _pool(40, True)).decider_is_tiebreak(women)
    ch = dataclasses.replace(probe, tier="CH")
    assert not _fed(DeciderBook(by_round=True),
                    _pool(40, True)).decider_is_tiebreak(ch)
    # a key of its own (>= 3) overrides the pool
    own = [_m(900 + i, 5000 + i, tournament=7, qualifying=True, mtb=False)
           for i in range(3)]
    assert not _fed(DeciderBook(by_round=True),
                    _pool(40, True) + own).decider_is_tiebreak(probe)
    # a match with no tournament reads the pool (as measured); off: full set
    none = dataclasses.replace(probe, tournament=None)
    assert _fed(DeciderBook(by_round=True),
                _pool(20, True)).decider_is_tiebreak(none)
    assert not _fed(DeciderBook(), _pool(20, True)).decider_is_tiebreak(none)


def test_only_completed_three_setters_with_a_tournament_count() -> None:
    probe = _m(100, 100, qualifying=True, mtb=False)
    noise = ([_m(i, i, qualifying=True, mtb=True, sets=2) for i in range(5)]
             + [_m(10 + i, 10 + i, qualifying=True, mtb=True, completed=False)
                for i in range(5)]
             + [_m(20 + i, 20 + i, tournament=None, qualifying=True, mtb=True)
                for i in range(25)])
    book = _fed(DeciderBook(by_round=True), noise)
    assert not book.key_three_set and not book.pool_three_set
    assert not book.decider_is_tiebreak(probe)


# --------------------------------------------------------------------------
# Off = the old book, byte for byte
# --------------------------------------------------------------------------


@dataclasses.dataclass
class _LegacyBook(DeciderBook):
    """The decider book before 2026-12-04, verbatim (tournament alone)."""

    def decider_is_tiebreak(self, m: PointMatch) -> bool:
        tournament = m.tournament
        if tournament is None:
            return False
        n = self.three_set.get(tournament, 0)
        return n >= 3 and self.match_tb.get(tournament, 0) * 2 > n


def _random_history(seed: int, n: int = 400) -> list[PointMatch]:
    rng = random.Random(seed)
    out: list[PointMatch] = []
    for i in range(n):
        qualifying = rng.random() < 0.4
        mtb = rng.random() < (0.95 if qualifying else 0.05)
        serve = (SideServe(played=70, won=rng.randint(35, 50), aces=rng.randint(0, 8),
                           dfs=rng.randint(0, 5)) if rng.random() < 0.3 else None)
        m = _m(i, 1_000_000 + i * 3600, tournament=rng.choice((1, 2, 3, None)),
               qualifying=qualifying, mtb=mtb, tier=rng.choice(("ITF", "CH")),
               female=rng.random() < 0.5, sets=rng.choice((2, 3, 3)))
        m = dataclasses.replace(m, home_id=rng.randint(1, 30),
                                away_id=rng.randint(31, 60),
                                home=serve, away=serve)
        out.append(m)
    return out


def test_off_forecasts_equal_the_old_book_exactly() -> None:
    hist = _random_history(3)
    fixtures = [dataclasses.replace(m, event_id=10_000 + i, completed=False,
                                    sets=(), match_tiebreak_decider=False)
                for i, m in enumerate(hist[50::7])]
    legacy = tps.forecast_fixtures(hist, fixtures,
                                   PointModel(deciders=_LegacyBook()))
    assert tps.forecast_fixtures(hist, fixtures) == legacy
    assert tps.forecast_fixtures(hist, fixtures, tps.point_model(False)) == legacy
    assert any(f.decider_tiebreak for f in legacy.values())
    # on, the same history moves some deciders (the book's only effect)
    on = tps.forecast_fixtures(hist, fixtures, tps.point_model(True))
    assert on.keys() == legacy.keys()
    moved = [e for e in on if on[e] != legacy[e]]
    assert moved
    assert all(dataclasses.replace(on[e], decider_tiebreak=legacy[e].decider_tiebreak)
               == legacy[e] for e in moved)


def test_off_pricer_prices_identically_and_on_moves_only_the_decider() -> None:
    hist = _random_history(5)
    kick = datetime.fromtimestamp(hist[-1].ts + 60, UTC)
    fx = tps.fixture_match(77, kick, 5, 40, "ITF Men", "Clay", 1, 3, {},
                           round_name="Round of 32",
                           competition_name="ITF M15 Antalya")
    assert fx is not None
    old = tps.PointPricer(tps.forecast_fixtures(
        hist, [fx], PointModel(deciders=_LegacyBook())), sims=1000)
    off = tps.PointPricer(tps.forecast_fixtures(hist, [fx]), sims=1000)
    for market, side, line in (("games_set1_total", None, 9.5),
                               ("aces_total", None, 5.5),
                               ("double_faults_for", 0, 2.5)):
        assert off.p(77, market, side, line, "OVER") == old.p(
            77, market, side, line, "OVER")
        assert off.centre(77, market, side) == old.centre(77, market, side)


# --------------------------------------------------------------------------
# On: an ITF qualifying and a main-draw match of one week
# --------------------------------------------------------------------------


def _itf_week() -> list[PointMatch]:
    serve = SideServe(played=70, won=42, aces=3, dfs=2)
    out = []
    for i in range(12):
        qualifying = i % 2 == 0
        m = _m(i, 1_000_000 + i * 3600, qualifying=qualifying,
               mtb=qualifying if i < 10 else True)
        out.append(dataclasses.replace(m, home_id=1 + i % 3, away_id=4 + i % 3,
                                       home=serve, away=serve))
    return out  # 6 qualifying TB, main draw 5 full + 1 TB: old majority TB


def test_on_the_qualifying_plays_a_tiebreak_and_the_main_draw_a_full_set() -> None:
    hist = _itf_week()
    kick = datetime.fromtimestamp(hist[-1].ts + 3600, UTC)
    q = tps.fixture_match(101, kick, 1, 4, "ITF Men", "Clay", 99, 3, {},
                          round_name="Qualifications",
                          competition_name="ITF M15 Antalya")
    md = tps.fixture_match(102, kick, 2, 5, "ITF Men", "Clay", 99, 3, {},
                           round_name="Round of 16",
                           competition_name="ITF M15 Antalya")
    assert q is not None and md is not None
    off = tps.forecast_fixtures(hist, [q, md])
    on = tps.forecast_fixtures(hist, [q, md], tps.point_model(True))
    assert off[101].decider_tiebreak and off[102].decider_tiebreak  # 7 of 12
    assert on[101].decider_tiebreak  # 6 of 6 qualifying
    assert not on[102].decider_tiebreak  # 1 of 6 main draw
    # the main draw's third set is a full set again: more games in it
    ms_off = tps.PointPricer(off, sims=2000).market_sim(102)
    ms_on = tps.PointPricer(on, sims=2000).market_sim(102)
    assert ms_off is not None and ms_on is not None
    third = 2
    assert (ms_on.sim.games[ms_on.sim.sets_played == 3, third].sum(axis=1).mean()
            > ms_off.sim.games[ms_off.sim.sets_played == 3, third].sum(axis=1).mean())


def test_sheet_load_point_pricer_reads_the_round_under_the_switch(
        monkeypatch: pytest.MonkeyPatch) -> None:
    hist = _itf_week()
    monkeypatch.setattr(run_sheet, "load_point_history", lambda _db: hist)
    kick = datetime.fromtimestamp(hist[-1].ts + 3600, UTC)
    base = dataclasses_replace_tennis()
    fixtures = {
        101: base.model_copy(update={
            "sofascore_event_id": 101, "kickoff_utc": kick, "home_entity_id": 1,
            "away_entity_id": 4, "competition_id": 99,
            "competition_name": "ITF M15 Antalya",
            "round_name": "Qualifications"}),
        102: base.model_copy(update={
            "sofascore_event_id": 102, "kickoff_utc": kick, "home_entity_id": 2,
            "away_entity_id": 5, "competition_id": 99,
            "competition_name": "ITF M15 Antalya", "round_name": "Round of 16"}),
    }
    offers = [_offer().model_copy(update={"sofascore_event_id": e})
              for e in (101, 102)]
    off = run_sheet.load_point_pricer("unused.db", fixtures, offers, None)
    on = run_sheet.load_point_pricer("unused.db", fixtures, offers, None,
                                     decider_by_round=True)
    assert off is not None and on is not None
    assert off.forecasts[101].decider_tiebreak
    assert off.forecasts[102].decider_tiebreak
    assert on.forecasts[101].decider_tiebreak
    assert not on.forecasts[102].decider_tiebreak


def test_run_sheet_reads_the_switch_only_on_top_of_the_point_model() -> None:
    src = Path(run_sheet.__file__).read_text(encoding="utf-8")
    assert ("itf_decider_on = point_model_on and "
            "epochs.tennis_itf_decider(args.date)") in src
    assert "decider_by_round=itf_decider_on" in src
    assert "(epochs.TENNIS_ITF_DECIDER_MARKER, itf_decider_on)" in src


# --------------------------------------------------------------------------
# The marker and the rebuild
# --------------------------------------------------------------------------


def test_the_marker_rides_every_tennis_row_and_is_absent_when_off() -> None:
    field, rule, sport = epochs.TENNIS_ITF_DECIDER_MARKER
    assert (field, rule, sport) == ("tennis_decider_rule",
                                    "tennis_decider_by_round_v1", "tennis")
    assert field in AUDIT_MARKER_FIELDS
    assert epochs.TENNIS_ITF_DECIDER_MARKER in rp.AUDIT_MARKERS
    rows, _ = process_fixture(
        dataclasses_replace_tennis(), _samples(), _offer(),
        baselines={}, reliability={}, engine_constants={}, vetoes=[],
        config=SofaConfig(), stats_only=True)
    assert rows
    stamped = [sheet_row_json(r) for r in stamp_marker(
        rows, epochs.TENNIS_ITF_DECIDER_MARKER, True)]
    assert all(r[field] == rule for r in stamped)
    assert epochs.sheet_has_marker(stamped, epochs.TENNIS_ITF_DECIDER_MARKER)
    plain = [sheet_row_json(r) for r in stamp_marker(
        rows, epochs.TENNIS_ITF_DECIDER_MARKER, False)]
    assert all(field not in r for r in plain)  # off: the row as before
    assert not epochs.sheet_has_marker(plain, epochs.TENNIS_ITF_DECIDER_MARKER)


def test_rebuild_plan_reruns_sheet_on_12_05_rows_lacking_the_marker(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(epochs, "TENNIS_MATCH_WINNER_FROM_UTC", None)
    at = ON + timedelta(hours=8)
    stale = rp.DayState("2026-12-05", at, LIMIT, sheet_tennis_decider=False)
    assert "SHEET" in rp.build_plan(stale).names()
    assert any("tennis_itf_decider" in why for why in rp.audit_sheet_stale(stale))
    fresh = rp.DayState("2026-12-05", at, LIMIT)
    assert "SHEET" not in rp.build_plan(fresh).names()
    # 12-04 (the switch is not on for the day) - not even rebuilt after 00:00Z
    for clock in (ON - timedelta(hours=2), ON + timedelta(hours=2)):
        before = rp.DayState("2026-12-04", clock, LIMIT,
                             sheet_tennis_decider=False)
        assert not any("tennis_itf_decider" in why
                       for why in rp.audit_sheet_stale(before))


def _tennis_row(marked: bool) -> dict[str, object]:
    row: dict[str, object] = {"sport": "tennis", "market": "games_set1_total",
                              "sofascore_event_id": 1, "epoch": epochs.STATS_ONLY}
    if marked:
        row[epochs.TENNIS_ITF_DECIDER_MARKER[0]] = epochs.TENNIS_ITF_DECIDER
    return row


@pytest.mark.parametrize(("date", "at", "marked", "rerun"), [
    ("2026-12-05", ON + timedelta(hours=7), False, True),
    ("2026-12-05", ON + timedelta(hours=7), True, False),
    ("2026-12-04", ON - timedelta(hours=7), False, False),
])
def test_observed_sheet_schedules_the_decider_rerun(
        tmp_path: Path, date: str, at: datetime, marked: bool,
        rerun: bool) -> None:
    run = tmp_path / date
    run.mkdir()
    (run / "05_sheet.json").write_text(json.dumps([_tennis_row(marked)]))
    state = rp.observe(str(tmp_path), date, at, LIMIT)
    assert state.sheet_tennis_decider is marked
    reasons = rp.audit_sheet_stale(state)
    assert any("tennis_itf_decider" in why for why in reasons) is rerun
