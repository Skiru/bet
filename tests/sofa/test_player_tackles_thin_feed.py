"""Player tackles in a match whose team tackles feed is thin are no count
(metrics.OWN_FEED_MARKER; players.THIN_FEED_KEY, 2026-12-07).

The team rule (commit 7cf7af76) refuses a totalTackle pair without
wonTacklePercent; the players' tackles sum to the team's in ~98% of
team-games, so the same match's player figures are thin too (replay: 0.27 a
player against 1.37, OVER 0.5 hit 0.20 against 0.68). SAMPLES, the cache
replay and SETTLE read them through squad_statistics + extract_player_metric,
so the rule lives there: a gap (ZERO_NOT_RECORDED), never a value - SETTLE
leaves the leg ungraded, a sample skips the match.
"""

from __future__ import annotations

from typing import Any

from bet.sofa import metrics, players
from bet.sofa.contracts import GapReason
from bet.sofa.players import extract_player_metric, squad_statistics
from scripts.sofa import calibrate_from_cache as cfc
from scripts.sofa import run_settle


def _stats(marker: bool, tackles: tuple[int, int] = (5, 4)) -> dict[str, Any]:
    items = [{"key": "totalTackle", "homeValue": tackles[0],
              "awayValue": tackles[1]},
             {"key": "fouls", "homeValue": 10, "awayValue": 12}]
    if marker:
        items.append({"key": "wonTacklePercent", "homeValue": 60,
                      "awayValue": 55})
    return {"statistics": [{"period": "ALL",
                            "groups": [{"statisticsItems": items}]}]}


def _lineups(tackles: int | None, fouls: int = 2) -> dict[str, Any]:
    st: dict[str, Any] = {"minutesPlayed": 90, "fouls": fouls}
    if tackles is not None:
        st["totalTackle"] = tackles
    return {"home": {"players": [
        {"player": {"name": "Jan Kowalski"}, "substitute": False,
         "statistics": st}]},
        "away": {"players": []}}


def _squad(marker: bool, tackles: int | None) -> dict[str, dict[str, Any]]:
    sq = squad_statistics(_lineups(tackles), is_home=True,
                          statistics=_stats(marker, (tackles or 0, 4)))
    assert sq is not None
    return sq


def test_the_rule_is_the_metrics_rule() -> None:
    assert metrics.OWN_FEED_MARKER == {"totalTackle": "wonTacklePercent"}
    assert players.thin_own_feed_keys(_stats(False)) == ["totalTackle"]
    assert players.thin_own_feed_keys(_stats(True)) == []
    assert players.thin_own_feed_keys({}) == []   # nothing to judge by
    assert players.thin_own_feed_keys(None) == []
    # no team tackles at all: not judged (metrics clause d needs the pair)
    no_key = _stats(False)
    no_key["statistics"][0]["groups"][0]["statisticsItems"] = [
        {"key": "fouls", "homeValue": 10, "awayValue": 12}]
    assert players.thin_own_feed_keys(no_key) == []


def test_a_thin_feed_player_tackle_is_no_count() -> None:
    thin = _squad(False, 3)["jan kowalski"]
    assert extract_player_metric("player_tackles_for", thin) is (
        GapReason.ZERO_NOT_RECORDED)
    full = _squad(True, 3)["jan kowalski"]
    assert extract_player_metric("player_tackles_for", full) == 3.0
    # another player metric of the same match is untouched
    assert extract_player_metric("player_fouls_for", thin) == 2.0


def test_without_the_match_statistics_nothing_changes() -> None:
    sq = squad_statistics(_lineups(3), is_home=True)
    assert sq is not None
    assert players.THIN_FEED_KEY not in sq["jan kowalski"]
    assert extract_player_metric("player_tackles_for", sq["jan kowalski"]) == 3.0


def test_did_not_play_stays_a_void_before_the_feed_rule() -> None:
    lineups = {"home": {"players": [
        {"player": {"name": "Jan Kowalski"}, "substitute": True,
         "statistics": {"totalTackle": 0}}]}, "away": {"players": []}}
    sq = squad_statistics(lineups, is_home=True, statistics=_stats(False))
    assert sq is not None
    assert extract_player_metric("player_tackles_for", sq["jan kowalski"]) is (
        GapReason.EVENT_NOT_FINISHED)


def test_settle_leaves_the_leg_ungraded_never_a_loss() -> None:
    row = {"market": "player_tackles_for", "subject": "Jan Kowalski",
           "line": 0.5, "direction": "OVER"}
    squads = {True: _squad(False, 0), False: {}}
    graded = run_settle._settle_player(row, squads, True, None, None)
    assert graded == "player_tackles_for:ZERO_NOT_RECORDED"
    squads = {True: _squad(True, 0), False: {}}
    assert run_settle._settle_player(row, squads, True, None, None) == (
        0.0, "LOSS")


def test_the_replay_writes_no_row_for_a_thin_feed_target_or_sample() -> None:
    event = {"id": 999, "tournament": {"uniqueTournament": {"id": 17}}}
    full_history = [_squad(True, v) for v in (3, 2, 4, 1, 3, 2, 5, 2)]
    ladder = {"player_tackles_for": [0.5]}
    rows = cfc.player_rows_for_event(
        event, {True: _squad(True, 2), False: None},
        {True: full_history, False: []}, ladder, 5)
    assert rows and {r.sample_size for r in rows} == {8}
    # a thin-feed target: no outcome
    assert cfc.player_rows_for_event(
        event, {True: _squad(False, 2), False: None},
        {True: full_history, False: []}, ladder, 5) == []
    # thin-feed past matches leave the sample
    mixed = full_history[:6] + [_squad(False, 0), _squad(False, 0)]
    rows = cfc.player_rows_for_event(
        event, {True: _squad(True, 2), False: None},
        {True: mixed, False: []}, ladder, 5)
    assert {r.sample_size for r in rows} == {6}


def test_samples_skip_a_thin_feed_match_with_a_gap() -> None:
    from bet.sofa.samples import build_player_samples
    from tests.sofa.test_player_markets import _result

    sides = {"side_a": [_result(i + 1, _squad(i < 5, v))
                        for i, v in enumerate((3, 2, 4, 1, 3, 0, 0))],
             "side_b": []}
    gaps: list[Any] = []
    sample = build_player_samples(
        {"player_tackles_for": {"Kowalski, Jan"}}, sides, gaps)[
        "player_tackles_for|Kowalski, Jan"]
    assert sorted(o.value for o in sample.observations) == [1, 2, 3, 3, 4]
    assert any("ZERO_NOT_RECORDED" in str(g) for g in gaps)
