#!/usr/bin/env python3
"""SPORT_CONFIDENCE - the hockey, basketball, volleyball and CS2 legs the
one coupon may print, with a confidence from statistics (plan 2026-10-05,
D1/D2, F3, F7).

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_sport_confidence.py \\
        --date 2026-10-06

Reads runs/sofa/<d>/sport_fixtures.json (SPORT_IDENTITY), the day's SHADOW
and CS2 snapshots, config/sofa_sport_confidence_calibration.json
(fit_sport_confidence.py) and the database read-only; writes
runs/sofa/<d>/08_confidence_sports.json and nothing else - never the
settled table, never a curve.

Per Superbet side of an event whose kickoff is in the day's window
(sport_identity.day_window: [D 00:00Z, D+1 00:00Z), from
epochs.SPORT_LATE_WINDOW_FROM_UTC [end(D-1), D+1 05:00Z) - a leg starting on
D+1 carries `window: "late"`; an event D-1's printed coupon already holds is
ALREADY_PRINTED_PREV_DAY): an identified fixture (else NOT_IDENTIFIED, or
its DUPLICATE_* state), not
postponed / cancelled / interrupted by FIXTURE_CHECK's read of its pinned id
(fixture_status.json; FIXTURE_NOT_AS_SCHEDULED, K14), not
started (KICKED_OFF: inside the coupon's kickoff margin of the earlier of
Superbet's and Sofascore's start - FIXTURE_CHECK's fresh one where read, K12),
the event's newest pre-start snapshot no
older than sport_day.MAX_PRICE_AGE (STALE_PRICE), volleyball's
tournament with a SETTLED event in the last 14 days, an allowed market
(sport_confidence.ALLOWED_MARKETS / CS2_FAMILIES), a whole outcome group.
The model's probability (score_model / cs2_engine, no price) is read
through the admitted curve: confidence = the bucket's Wilson lower bound
(else NOT_CALIBRATED). From epochs.LINE_EVIDENCE_FROM_UTC every fitted key's
curve is read, lowered by the offset its settled Superbet lines measured, and
a p no curve covers reads the key's own settled lines (bet.sofa.line_evidence;
else NO_LINE_EVIDENCE) - no key is refused for being outside `admitted`.
Then the coupon's price filters (D1): confidence >= the official floor,
odds >= 1/0.9202, margin <= 15%, confidence x odds >= 0.90.

Exit: 0 OK; 1 PARTIAL - a sport NOT_CALIBRATED (no calibration file, no
section, nothing admitted) or NOT_IDENTIFIED (no sport_fixtures.json), the
artifact still written; 2 a crash.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO), str(_REPO / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa import (  # noqa: E402
    cs2,
    cs2_engine,
    curve_status,
    epochs,
    priced_rows,  # noqa: E402
    shadow,
    sport_day,
)
from bet.sofa import fixture_status as fs  # noqa: E402
from bet.sofa import sport_confidence as scf  # noqa: E402
from bet.sofa import sport_identity as si  # noqa: E402
from bet.sofa import vb_point_pricer as vpp  # noqa: E402
from bet.sofa.atomic import write_atomic  # noqa: E402
from bet.sofa.comparability import is_friendly_event  # noqa: E402
from bet.sofa.confidence import (  # noqa: E402
    COUPON_ARTIFACT,
    COUPON_PROFILE,
    MIN_ODDS_FOR_CEILING,
    coupon_artifact,
)
from bet.sofa.config import SofaConfig  # noqa: E402
from bet.sofa.line_evidence import (  # noqa: E402
    DEFAULT_EVIDENCE,
    NO_LINE_EVIDENCE,
    LineEvidence,
)
from bet.sofa.priced_rows import RefusalRecord  # noqa: E402
from bet.sofa.timeutil import frozen_clock_refusal, now  # noqa: E402

ARTIFACT = "08_confidence_sports.json"
MIN_X = COUPON_PROFILE.min_ev  # 0.90, the official coupon's
MAX_OVERROUND = COUPON_PROFILE.max_overround  # 0.15
FLOOR = COUPON_PROFILE.floor  # 0.70
MIN_ODDS = MIN_ODDS_FOR_CEILING  # 1/0.9202

OK, NOT_CALIBRATED, NOT_IDENTIFIED = "OK", "NOT_CALIBRATED", "NOT_IDENTIFIED"
FRIENDLY_FIXTURE, NO_LEAGUE_RATE = "FRIENDLY_FIXTURE", "NO_LEAGUE_RATE"
# epochs.SPORT_LATE_WINDOW_FROM_UTC: an event D-1's printed coupon holds
# (a single or a builder) is never priced again for D - a start Superbet moved
# across the window's edge must not put one game on two coupons.
ALREADY_PRINTED_PREV_DAY = "ALREADY_PRINTED_PREV_DAY"
# The sports priced by bet.sofa.score_model (the league-rate rule's scope).
SCORE_MODEL_SPORTS = frozenset({"hockey", "basketball", "volleyball"})


@dataclass(frozen=True)
class PrevPrinted:
    """The measured-sport events D-1's printed coupon (11_coupon.json) holds."""
    sofascore_ids: frozenset[int] = frozenset()
    superbet_ids: frozenset[str] = frozenset()

    def holds(self, superbet_id: str, fixture: Mapping[str, Any] | None) -> bool:
        if str(superbet_id) in self.superbet_ids:
            return True
        sid = (fixture or {}).get("sofascore_event_id")
        return sid is not None and int(sid) in self.sofascore_ids


def prev_printed(runs_dir: str, date: str) -> PrevPrinted:
    """D-1's printed measured-sport events: its 11_coupon.json singles and
    builders (confidence.coupon_artifact; an 08_confidence.json fallback is
    not a print and holds nothing). Empty while epochs.sport_late_window(D)
    is off, or when D-1 has no coupon / an unreadable one."""
    if not epochs.sport_late_window(date):
        return PrevPrinted()
    path = coupon_artifact(Path(runs_dir) / sport_day.prev_date(date))
    if path.name != COUPON_ARTIFACT or not path.exists():
        return PrevPrinted()
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return PrevPrinted()
    sofa: set[int] = set()
    sb: set[str] = set()
    # a builder carries no sport; Sofascore's ids are unique across sports,
    # so a football builder's id can never stand for a sport game
    singles = [s for s in doc.get("singles") or []
               if isinstance(s, dict) and str(s.get("sport") or "") in scf.SPORT_KEYS]
    builders = [b for b in doc.get("builders") or [] if isinstance(b, dict)]
    for item in [*singles, *builders]:
        if item.get("sofascore_event_id") is not None:
            sofa.add(int(item["sofascore_event_id"]))
        if item.get("superbet_event_id") is not None:
            sb.add(str(item["superbet_event_id"]))
    return PrevPrinted(frozenset(sofa), frozenset(sb))


def is_friendly_fixture_entry(sport: str, fixture: Mapping[str, Any]) -> bool:
    """comparability.is_friendly_event on a pinned sport_fixtures.json entry:
    its competition id and Sofascore's tournament name ("NBA Preseason",
    "Club Friendlies") are the event fields that rule reads."""
    comp = fixture.get("competition_id")
    event = {"tournament": {
        "name": str(fixture.get("sofascore_tournament") or ""),
        "uniqueTournament": {"id": int(comp) if comp is not None else None,
                             "name": ""}}}
    slug = shadow.SPORTS[sport].sofascore_slug  # type: ignore[index]
    return is_friendly_event(event, slug)
FIXTURE_NOT_AS_SCHEDULED = "FIXTURE_NOT_AS_SCHEDULED"


class Forecaster(Protocol):
    def probability(self, sport: str, fixture: Mapping[str, Any], ev: Any,
                    line: Any) -> float | None: ...

    def sample(self, sport: str, fixture: Mapping[str, Any], ev: Any,
               line: Any) -> tuple[int, int]: ...


def _utc(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def _cs2_side_key(ev: Any, line: Any) -> tuple[Any, ...]:
    return (str(ev.superbet_event_id), line.family, line.map_nr, line.subject,
            line.line, line.side)


@dataclass
class DbForecaster:
    """The score model / CS2 engine as of `at`, from the database read-only.
    Each sport's history is read once, on its first leg."""

    db_path: str
    at: datetime
    # the day being built: the rating's link rule is that day's
    # (epochs.link_shared_league); None = the rule on the wall clock
    date: str | None = None
    # where SHADOW wrote player_model.jsonl (a player line's pre-game p)
    runs_dir: str | None = None
    _pregame: dict[tuple[str, str], dict[tuple[Any, ...], float]] = field(
        default_factory=dict)
    # epochs.NBA_PLAYER_FORM: the marker of the pre-game row each p came from
    _pregame_rules: dict[tuple[str, str], dict[tuple[Any, ...], str]] = field(
        default_factory=dict)
    _shadow: dict[str, tuple[Any, scf.TeamGames]] = field(default_factory=dict)
    _sims: dict[tuple[str, str], list[shadow.GameResult] | None] = field(
        default_factory=dict)
    # epochs.VB_POINT_MODEL: the rally model's walk over the volleyball
    # history (bet.sofa.vb_point_pricer), built with the score model's history
    _vb_walker: vpp.Walker | None = None
    _vb_women: dict[int, bool] = field(default_factory=dict)
    _vb_pricer: vpp.VbPricer = field(
        default_factory=lambda: vpp.VbPricer(forecasts={}))
    _cs2: tuple[list[cs2_engine.MapRow], dict[int, scf.SeriesRow],
                cs2_engine.RatingModel] | None = None
    _cs2_exposure: cs2_engine.ExposureBook | None = None
    # (superbet event, family, map, subject, line, side) of the CS2 sides
    # whose p came from the unrated pairs' calibration (P7, unrated_rule)
    _cs2_unrated: set[tuple[Any, ...]] = field(default_factory=set)

    @property
    def _day(self) -> str:
        """The day the audit 2026-10-23 switches read: the built day, else
        the build clock's (str(None) would compare above every date)."""
        return self.date or self.at.strftime("%Y-%m-%d")

    def _shadow_model(self, sport: str) -> tuple[Any, scf.TeamGames]:
        if sport not in self._shadow:
            from bet.sofa.score_model import (
                build_model,
                empty_net_params,
                late_goal_in_mean_params,
                load_box_scores,
                load_events,
                overtime_params,
            )

            sp = shadow.SPORTS[sport]  # type: ignore[index]
            cut = int(self.at.timestamp())
            events = {k: e for k, e in load_events(self.db_path, sp).items()
                      if isinstance(e.get("startTimestamp"), int)
                      and e["startTimestamp"] < cut}
            # audit B7: basketball's centre from pace x efficiency (box scores)
            pace = sport == "basketball" and epochs.bb_pace(self.date, self.at)
            # audit B7b: the box-score pace scales the total only
            level = (sport == "basketball"
                     and epochs.bb_pace_level(self.date, self.at))
            # audit B8: hockey's centre from shots x conversion, the fitted
            # empty net
            hk_shots = (epochs.hk_shots(self.date, self.at)
                        if sport == "hockey" else None)
            hk_en = sport == "hockey" and epochs.hk_empty_net(self.date, self.at)
            box = (load_box_scores(self.db_path, events)
                   if pace or level or hk_shots else None)
            # audit 2026-10-23 P11 / P13: basketball halves leagues, a
            # volleyball match followed by a golden set read on its own sets
            # (only a switch that is on is passed: off = the old calls)
            parse_flags: dict[str, bool] = {}
            if sport == "basketball" and epochs.bb_halves_leagues(self._day, self.at):
                parse_flags["halves"] = True
            if sport == "volleyball" and epochs.vb_golden_set(self._day, self.at):
                parse_flags["golden_set"] = True
            history = scf.parse_history(events, sp, box, **parse_flags)
            if sport == "volleyball" and self.vb_point_model():
                matches = vpp.history_matches(history)
                self._vb_walker = vpp.Walker(matches)
                self._vb_women = vpp.women_by_team(matches)
            # audit B9 / C10: volleyball's set length from the history's table
            vb_length = (sport == "volleyball"
                         and epochs.vb_set_length(self.date, self.at))
            vb_extra: dict[str, Any] = {}
            if vb_length:
                vb_extra.update(set_length=True,
                                set_scores=scf.set_scores_of(history))
            params = empty_net_params(
                overtime_params(
                    None, sport, epochs.bb_overtime(self.date, self.at)),
                sport, hk_en)
            if sport == "hockey":
                # review 2026-10-27 R3: the late goal inside the third
                # period's mean, by the built day and the build clock (forced
                # either way: ScoreModel.simulate would read the clock alone)
                params = late_goal_in_mean_params(
                    params, sport,
                    epochs.hk_late_goal_in_mean(self._day, self.at))
            # epochs.BB_NBA_SHAPE (statistics-first run 2026-12-04): an NBA
            # game's own quarter shares and noise (passed only when on: off =
            # the old call)
            nba_shape: dict[str, Any] = (
                {"nba_shape": True} if sport == "basketball"
                and epochs.bb_nba_shape(self._day, self.at) else {})
            model = build_model(
                [g.rating for g in history], sp, cut, params,
                shared_league_link=epochs.link_shared_league(self.date),
                strict_league_rate=epochs.league_rate_rule(self.date, self.at),
                pace=pace, pace_level=level, shots=hk_shots,
                # the league rate restarts after an off-season gap
                season_restart=epochs.league_season_restart(
                    sport, self.date, self.at),
                **vb_extra, **nba_shape)
            self._shadow[sport] = (model, scf.TeamGames.build(
                events.values(), sp, **parse_flags))
        return self._shadow[sport]

    def vb_point_model(self) -> bool:
        """epochs.VB_POINT_MODEL on the built day and the build clock."""
        return epochs.vb_point_model(self._day, self.at)

    def vb_point_rule(self, sport: str, line: Any) -> dict[str, str]:
        """{epochs.VB_POINT_MODEL_LEG_FIELD: the switch} for a volleyball
        line the rally model priced, else {}; a "1.Set/Mecz" line
        (epochs.VB_SET1_MATCH) carries VB_SET1_MATCH_LEG_FIELD too."""
        if (sport == "volleyball" and self.vb_point_model()
                and vpp.in_scope(sport, int(line.market_id))):
            out = {epochs.VB_POINT_MODEL_LEG_FIELD: epochs.VB_POINT_MODEL}
            if int(line.market_id) in epochs.VB_SET1_MATCH_MARKETS:
                out[epochs.VB_SET1_MATCH_LEG_FIELD] = epochs.VB_SET1_MATCH
            return out
        return {}

    def _vb_probability(self, fixture: Mapping[str, Any], ev: Any,
                        line: Any) -> float | None:
        """epochs.VB_POINT_MODEL: the rally model's p of an in-scope line,
        as of the fixture's start (None: no forecast - never the score
        model's, these keys' curves describe the rally model only)."""
        self._shadow_model("volleyball")
        if self._vb_walker is None:
            return None
        sid = int(fixture["sofascore_event_id"])
        if sid not in self._vb_pricer.forecasts:
            start = fixture.get("sofascore_start_utc") or ev.kickoff_utc
            m = vpp.fixture_match(sid, _utc(str(start)), fixture.get("home_id"),
                                  fixture.get("away_id"),
                                  fixture.get("competition_id"), self._vb_women)
            if m is None:
                return None
            self._vb_pricer.forecasts[sid] = self._vb_walker.forecast(m)  # type: ignore[index]
        return self._vb_pricer.p(sid, bool(fixture["home_is_team1"]),
                                 int(line.market_id), int(line.period),
                                 str(line.subject or ""), line.line, str(line.side))

    def _cs2_model(self) -> tuple[list[cs2_engine.MapRow], dict[int, scf.SeriesRow],
                                  cs2_engine.RatingModel]:
        if self._cs2 is None:
            maps, series = scf.load_cs2(self.db_path, int(self.at.timestamp()))
            # epochs.CS2_MAP_IDENTITY: the order / pool terms fitted too
            terms = (cs2_engine.MAP_TERMS
                     if epochs.cs2_map_identity(str(self.date), self.at) else ())
            # epochs.CS2_LINEUP_ELO_UNRATED (audit 2026-10-23 P7): a pair not
            # both rated reads the lineup gap through its own calibration
            if epochs.cs2_lineup_elo_unrated(self._day, self.at):
                ratings = cs2_engine.build_ratings(maps, terms, True)
            else:
                ratings = cs2_engine.build_ratings(maps, terms)
            self._cs2 = (maps, series, ratings)
        return self._cs2

    def _cs2_counts(self, maps: list[cs2_engine.MapRow]
                    ) -> cs2_engine.ExposureBook | None:
        """epochs.CS2_COUNT_EXPOSURE: the rounds' exposure book, else None
        (epochs.CS2_PLAYER_SHARE: the 40-map share, headshots too)."""
        if not epochs.cs2_count_exposure(str(self.date), self.at):
            return None
        if self._cs2_exposure is None:
            self._cs2_exposure = cs2_engine.build_exposure(
                maps, epochs.cs2_player_share(str(self.date), self.at))
        return self._cs2_exposure

    @staticmethod
    def _teams(fixture: Mapping[str, Any]) -> tuple[int, int]:
        home, away = int(fixture["home_id"]), int(fixture["away_id"])
        return (home, away) if fixture["home_is_team1"] else (away, home)

    def _player_p(self, sport: str, ev: Any, line: Any) -> float | None:
        """The newest pre-game player_model p SHADOW wrote for this side at or
        before `at` (player_model.jsonl of the snapshot's day)."""
        if self.runs_dir is None:
            return None
        day = str(getattr(ev, "source_date", None) or self.date)
        if (sport, day) not in self._pregame:
            rules: dict[tuple[Any, ...], str] = {}
            self._pregame[(sport, day)] = pregame_player_p(
                self.runs_dir, sport, day, self.at, rules)
            self._pregame_rules[(sport, day)] = rules
        return self._pregame[(sport, day)].get(
            (str(ev.superbet_event_id), int(line.market_id), str(line.subject),
             line.line, str(line.side)))

    def player_form_rule(self, sport: str, ev: Any, line: Any) -> dict[str, str]:
        """{nba_player_form_rule: the marker} for a player side whose p came
        from a pre-game row priced under epochs.NBA_PLAYER_FORM; {} otherwise.
        Read after probability()."""
        if sport != "basketball":
            return {}
        if not shadow.is_player_line(sport, int(line.market_id)):  # type: ignore[arg-type]
            return {}
        day = str(getattr(ev, "source_date", None) or self.date)
        rule = self._pregame_rules.get((sport, day), {}).get(
            (str(ev.superbet_event_id), int(line.market_id), str(line.subject),
             line.line, str(line.side)))
        from bet.sofa.player_model import NBA_FORM_RULE_KEY

        return {NBA_FORM_RULE_KEY: rule} if rule else {}

    def nba_shape_rule(self, sport: str, fixture: Mapping[str, Any],
                       line: Any) -> dict[str, str]:
        """{epochs.BB_NBA_SHAPE_LEG_FIELD: the switch} for a basketball
        score-model side of an NBA game priced under epochs.BB_NBA_SHAPE (the
        model built with nba_shape), {} otherwise. Read after probability()."""
        if (sport != "basketball"
                or shadow.is_player_line("basketball", int(line.market_id))):
            return {}
        comp = fixture.get("competition_id")
        if comp is None or sport not in self._shadow:
            return {}
        model, _ = self._shadow[sport]
        if int(comp) not in getattr(model, "comp_noise", {}):
            return {}
        return {epochs.BB_NBA_SHAPE_LEG_FIELD: epochs.BB_NBA_SHAPE}

    def late_goal_rule(self, sport: str, line: Any) -> dict[str, str]:
        """{score_model.HK_LATE_GOAL_IN_MEAN_RULE: the switch} for a hockey
        score-model side priced under review R3, {} otherwise."""
        if sport != "hockey" or shadow.is_player_line(sport, int(line.market_id)):  # type: ignore[arg-type]
            return {}
        from bet.sofa.score_model import late_goal_in_mean_marker

        model, _ = self._shadow_model(sport)
        return late_goal_in_mean_marker(model.params)

    def unrated_rule(self, sport: str, ev: Any, line: Any) -> bool:
        """True when this CS2 side's p was priced through the unrated pairs'
        lineup calibration (epochs.CS2_LINEUP_ELO_UNRATED, audit 2026-10-23
        P7); read after probability()."""
        return sport == "cs2" and _cs2_side_key(ev, line) in self._cs2_unrated

    def refusal(self, sport: str, fixture: Mapping[str, Any]) -> str | None:
        """NO_LEAGUE_RATE: a score-model game whose competition has no rate
        of its own (epochs.LEAGUE_RATE_RULE_FROM_UTC); else None."""
        if sport == "cs2" or fixture.get("competition_id") is None:
            return None
        model, _ = self._shadow_model(sport)
        return (NO_LEAGUE_RATE
                if model.no_league_rate(int(fixture["competition_id"])) else None)

    def probability(self, sport: str, fixture: Mapping[str, Any], ev: Any,
                    line: Any) -> float | None:
        if sport != "cs2" and shadow.is_player_line(sport, int(line.market_id)):  # type: ignore[arg-type]
            return self._player_p(sport, ev, line)
        if sport == "cs2":
            maps, _, ratings = self._cs2_model()
            t1, t2 = self._teams(fixture)
            best_of = fixture.get("best_of")
            if not best_of and epochs.line_evidence_v2(str(self.date), self.at):
                return None  # v2: a format nobody told us is not guessed as bo3
            # epochs.NAME_RULES_1023 (audit 2026-10-23 P8): a player's
            # nickname by prefix too (passed only when on: off = the old call)
            name_rules = ({"name_rules": True}
                          if epochs.name_rules_1023(self._day, self.at) else {})
            # review 2026-10-27 R4: the decider map's posterior (passed only
            # when on: off = the old call)
            decider = ({"decider_posterior": True}
                       if epochs.cs2_decider_map_posterior(str(self.date), self.at)
                       else {})
            mp = cs2_engine.model_probability(
                line, t1, t2, ev.team1, ev.team2, int(best_of or 3),
                maps, ratings, bool(fixture["home_is_team1"]),
                team_rounds_race=epochs.cs2_team_rounds_race(str(self.date), self.at),
                map_identity=epochs.cs2_map_identity(str(self.date), self.at),
                exposure=self._cs2_counts(maps),
                series_rounds=epochs.cs2_series_rounds(str(self.date), self.at),
                **name_rules, **decider)
            if (mp is not None and getattr(ratings, "lineup_unrated", False)
                    and not ratings.book.rated(t1, t2)):
                # audit 2026-10-23 P7: the side's number differs from (or does
                # not exist under) the model without the unrated calibration -
                # the leg is P7's and says so (review R3 F10)
                off = cs2_engine.model_probability(
                    line, t1, t2, ev.team1, ev.team2, int(best_of or 3),
                    maps, replace(ratings, lineup_unrated=False),
                    bool(fixture["home_is_team1"]),
                    team_rounds_race=epochs.cs2_team_rounds_race(
                        str(self.date), self.at),
                    map_identity=epochs.cs2_map_identity(str(self.date), self.at),
                    exposure=self._cs2_counts(maps),
                    series_rounds=epochs.cs2_series_rounds(str(self.date), self.at),
                    **name_rules, **decider)
                if off is None or off.p != mp.p:
                    self._cs2_unrated.add(_cs2_side_key(ev, line))
            return None if mp is None else mp.p
        if (sport == "volleyball" and self.vb_point_model()
                and vpp.in_scope(sport, int(line.market_id))):
            return self._vb_probability(fixture, ev, line)
        from bet.sofa.score_model import line_probability, overtime_minutes

        sp = shadow.SPORTS[sport]  # type: ignore[index]
        key = (sport, str(fixture["superbet_event_id"]))
        if key not in self._sims:
            model, _ = self._shadow_model(sport)
            comp = fixture.get("competition_id")
            kick_ts = int(_utc(ev.kickoff_utc).timestamp())
            exp = None if comp is None else model.expected(
                int(comp), int(fixture["home_id"]), int(fixture["away_id"]),
                kick_ts)
            if exp is None:
                self._sims[key] = None
            else:
                mh, ma = exp
                mu1, mu2 = (mh, ma) if fixture["home_is_team1"] else (ma, mh)
                # Basketball noise by the games each side played in the last
                # 120 days (epochs.BB_FRESHNESS_FROM_UTC); 1.0 elsewhere. The
                # history replays (sport_confidence, freshness=...) pass it
                # with a `recent` book that grows as the replay advances.
                # epochs.BB_NBA_SHAPE: an NBA game's own factor on top
                # (ScoreModel.game_noise; off: noise_mult or 1.0 as before)
                fresh = epochs.bb_freshness_enabled(str(self.date), self.at)
                self._sims[key] = model.simulate(
                    mu1, mu2, seed=int(fixture["sofascore_event_id"]),
                    noise_mult=model.game_noise(
                        None if comp is None else int(comp),
                        int(fixture["home_id"]), int(fixture["away_id"]),
                        kick_ts, fresh),
                    quarter_minutes=overtime_minutes(
                        None if comp is None else int(comp), sport,
                        epochs.bb_overtime(str(self.date), self.at)),
                    **({"women": model.women_of(int(fixture["home_id"]),
                                                int(fixture["away_id"]))}
                       if model.set_length is not None else {}))
        games = self._sims[key]
        return None if games is None else line_probability(line, games, sp)

    def sample(self, sport: str, fixture: Mapping[str, Any], ev: Any,
               line: Any) -> tuple[int, int]:
        if sport != "cs2" and shadow.is_player_line(sport, int(line.market_id)):  # type: ignore[arg-type]
            return 0, 0  # the player model's own sample is not a k of n
        t1, t2 = self._teams(fixture)
        if sport == "cs2":
            maps, series, _ = self._cs2_model()
            return scf.cs2_sample_hit_rate(
                line, cs2.team_of(line.subject, ev.team1, ev.team2), t1, t2,
                maps, series)
        _, games = self._shadow_model(sport)
        return scf.sample_hit_rate(line, shadow.SPORTS[sport], t1, t2,  # type: ignore[index]
                                   games, int(_utc(ev.kickoff_utc).timestamp()))


def pregame_player_p(runs_dir: str, sport: str, day: str, at: datetime,
                     rules: dict[tuple[Any, ...], str] | None = None
                     ) -> dict[tuple[Any, ...], float]:
    """(superbet event, market id, subject, line, side) -> the newest
    model_p written at or before `at`, from runs/sofa/shadow/<sport>/<day>/
    player_model.jsonl (bet.sofa.player_model.PLAYER_MODEL_FILE). `rules`,
    when given, gets the same key -> that row's nba_player_form_rule
    (epochs.NBA_PLAYER_FORM), for the rows that carry one."""
    from bet.sofa import player_model as pm
    from bet.sofa.player_model import PLAYER_MODEL_FILE

    path = shadow.shadow_day_dir(runs_dir, sport, day) / PLAYER_MODEL_FILE  # type: ignore[arg-type]
    out: dict[tuple[Any, ...], tuple[str, float]] = {}
    marks: dict[tuple[Any, ...], str | None] = {}
    if not path.exists():
        return {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(raw)
        except json.JSONDecodeError:
            continue
        p = r.get("model_p")
        stamp = str(r.get("fetched_at_utc") or "")
        if p is None or not stamp or _utc(stamp) > at:
            continue
        key = (str(r["superbet_event_id"]), int(r["market_id"]),
               str(r.get("subject") or ""), r.get("line"), str(r["side"]))
        if key not in out or stamp >= out[key][0]:
            out[key] = (stamp, float(p))
            marks[key] = r.get(pm.NBA_FORM_RULE_KEY)
    if rules is not None:
        rules.update({k: str(v) for k, v in marks.items() if v})
    return {k: v[1] for k, v in out.items()}


def _bump(counts: dict[str, int], key: str, n: int = 1) -> None:
    counts[key] = counts.get(key, 0) + n


def _group_key(sport: str, key: tuple[Any, ...]) -> tuple[Any, ...]:
    return key[:4]


def _shape(sport: str, line: Any) -> str:
    if sport == "cs2":
        return cs2.group_shape(line.family)
    return shadow.group_shape(sport, line.market_id)  # type: ignore[arg-type]


def _allowed(sport: str, line: Any, extended: bool = False,
             derived: bool = False, series_rounds: bool = False,
             set1_match: bool = False) -> str | None:
    """`extended` (epochs.line_evidence): EXTENDED_MARKETS too; `derived`
    (epochs.sport_derived_markets): the derived markets too; `series_rounds`
    (epochs.cs2_series_rounds): CS2's series rounds too; `set1_match`
    (epochs.vb_set1_match): volleyball's "1.Set/Mecz" too."""
    if sport == "cs2":
        return scf.family_of("cs2", None, line.family, extended,
                             series_rounds=series_rounds)
    return scf.family_of(sport, line.market_id, line.family, extended, derived,
                         set1_match=set1_match)


def sport_status(sport: str, fixtures_doc: Mapping[str, Any] | None,
                 calibration: scf.SportCalibration | None,
                 evidence: LineEvidence | None = None) -> str:
    """`evidence` (epochs.line_evidence): a sport with any fitted curve is
    read - its keys are corrected by their settled Superbet lines, none is
    refused for being outside `admitted`."""
    if fixtures_doc is None:
        return NOT_IDENTIFIED
    run = fixtures_doc.get("sports_run")
    if run is not None and sport not in run:
        return NOT_IDENTIFIED
    if calibration is None or not calibration.has_sport(sport):
        return NOT_CALIBRATED
    if evidence is not None:
        return OK if calibration.has_curves(sport) else NOT_CALIBRATED
    if not calibration.admitted(sport):
        return NOT_CALIBRATED
    return OK


def build_sport(sport: str, date: str, runs_dir: str,
                fixtures_doc: Mapping[str, Any] | None,
                calibration: scf.SportCalibration | None,
                forecaster: Forecaster, at: datetime,
                fixture_status: Mapping[int, Mapping[str, Any]] | None = None,
                evidence: LineEvidence | None = None,
                record: RefusalRecord | None = None,
                printed_before: PrevPrinted | None = None,
                ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """`fixture_status` (fixture_status.json by Sofascore id, FIXTURE_CHECK):
    a pinned game postponed / cancelled / interrupted ... is refused
    FIXTURE_NOT_AS_SCHEDULED (K14, as CONFIDENCE refuses a football / tennis
    match; a locked leg is COUPON_ASSEMBLY's and stays), and a fresh
    Sofascore start replaces SPORT_IDENTITY's pinned one in the kickoff gate
    (K12). None / no entry: exactly as before (UNVERIFIED refuses nothing).
    `evidence` (epochs.line_evidence; None = the admission rule as before):
    every fitted key's curve, read through bet.sofa.line_evidence.
    `record` (bet.sofa.priced_rows, display only): each priced side's
    reason is added to it; the counts are the same either way.
    `printed_before` (prev_printed): D-1's printed events, refused
    ALREADY_PRINTED_PREV_DAY."""
    printed_before = printed_before or PrevPrinted()
    rec = record if record is not None else RefusalRecord()
    status = sport_status(sport, fixtures_doc, calibration, evidence)
    league_rule = epochs.league_rate_rule(date, at)
    # epochs.SPORT_DERIVED_MARKETS: the derived markets' lines are allowed
    # (read through the line evidence only - they have no curve)
    derived = evidence is not None and epochs.sport_derived_markets(date, at)
    # epochs.CS2_SERIES_ROUNDS_FROM_UTC: CS2's series rounds allowed and priced
    series_rounds = sport == "cs2" and epochs.cs2_series_rounds(date, at)
    # epochs.VB_SET1_MATCH: volleyball's "1.Set/Mecz" allowed (rally p, its
    # own history curves; the line evidence corrects it like every key)
    set1_match = (sport == "volleyball" and evidence is not None
                  and epochs.vb_set1_match(date, at))
    fixture_status = fixture_status or {}
    not_scheduled: list[dict[str, Any]] = []
    fixtures = si.fixtures_by_event(fixtures_doc)
    start, end = si.day_window(date)
    events = si.snapshot_events(runs_dir, sport, date, at)
    settled_tournaments = (
        sport_day.settled_tournaments(runs_dir, sport, date)
        if sport in sport_day.SETTLED_TOURNAMENT_SPORTS else None)
    refused: dict[str, int] = {}
    # Plan PRODUCTION_GRADE F2.1 (bet.sofa.curve_status): off until the
    # operator sets epochs.CURVE_STATUS_FROM_UTC.
    failed_curves = curve_status.for_build(date, at)
    legs: list[dict[str, Any]] = []
    for ev in sorted(events.values(), key=lambda e: (e.kickoff_utc,
                                                     str(e.superbet_event_id))):
        sb_kickoff = _utc(ev.kickoff_utc)
        if not (start <= sb_kickoff < end) or not ev.fetched_at:
            continue
        newest = max(ev.fetched_at.values(), key=_utc)
        current = {k: ln for k, ln in ev.sides.items() if ev.fetched_at[k] == newest}
        allowed = {k: ln for k, ln in current.items()
                   if _allowed(sport, ln, evidence is not None, derived,
                               series_rounds, set1_match)}
        _bump(refused, "MARKET_NOT_ALLOWED", len(current) - len(allowed))
        if not allowed:
            continue
        # a basketball double chance pair's 1X2 outcome (shadow.is_pair_partner,
        # epochs.BASKETBALL_DC_PAIR) is its group's price, never a leg
        n_sides = sum(1 for ln in allowed.values()
                      if sport == "cs2" or not shadow.is_pair_partner(ln))
        fixture = fixtures.get((sport, str(ev.superbet_event_id)))
        ev_idx = rec.event((sport, str(ev.superbet_event_id)), {
            "sport": sport,
            "sofascore_event_id": (
                int(fixture["sofascore_event_id"])
                if fixture is not None and fixture.get("status") == si.IDENTIFIED
                else None),
            "superbet_event_id": str(ev.superbet_event_id),
            "match": f"{ev.team1} - {ev.team2}",
            "competition": ev.tournament,
            "kickoff_utc": ev.kickoff_utc,
        })

        def open_side(ln: Any, p: float | None = None) -> None:
            fam = _allowed(sport, ln, evidence is not None, derived, series_rounds,
                           set1_match)
            rec.start(ev_idx, str(fam), None if sport == "cs2" else int(ln.market_id),
                      int(ln.map_nr if sport == "cs2" else ln.period), ln.subject,
                      ln.line, ln.side, ln.odds, p)

        def refuse_event(reason: str) -> None:
            _bump(refused, reason, n_sides)
            for _, side_ln in sorted(allowed.items(), key=lambda kv: repr(kv[0])):
                if sport == "cs2" or not shadow.is_pair_partner(side_ln):
                    open_side(side_ln)
                    rec.refuse(reason)

        if printed_before.holds(str(ev.superbet_event_id), fixture):
            refuse_event(ALREADY_PRINTED_PREV_DAY)
            continue
        # A game Superbet itself has started is KICKED_OFF whatever its
        # identity: Sofascore's events/next never lists a started game, so
        # SPORT_IDENTITY cannot pin it, and on 2026-10-05 339 of the legs
        # counted NOT_IDENTIFIED were games already under way - a counter
        # that sent the diagnosis the wrong way.
        if (fixture is None or fixture.get("status") != si.IDENTIFIED) \
                and sb_kickoff - at < sport_day.KICKOFF_MARGIN:
            refuse_event("KICKED_OFF")
            continue
        if status == NOT_IDENTIFIED or fixture is None:
            refuse_event(NOT_IDENTIFIED)
            continue
        if fixture.get("status") != si.IDENTIFIED:
            state = str(fixture.get("status"))
            refuse_event(NOT_IDENTIFIED if state == si.NOT_IDENTIFIED else state)
            continue
        entry = fixture_status.get(int(fixture["sofascore_event_id"]))
        off_schedule = fs.not_as_scheduled(entry)
        if off_schedule is not None:
            refuse_event(FIXTURE_NOT_AS_SCHEDULED)
            not_scheduled.append({
                "sofascore_event_id": int(fixture["sofascore_event_id"]),
                "superbet_event_id": str(ev.superbet_event_id),
                "status": off_schedule, "match": f"{ev.team1} - {ev.team2}"})
            continue
        kickoff = sb_kickoff
        sofa_start = fs.refreshed_start(entry) or fixture.get("sofascore_start_utc")
        if sofa_start:
            kickoff = min(kickoff, _utc(str(sofa_start)))
        if kickoff - at < sport_day.KICKOFF_MARGIN:
            refuse_event("KICKED_OFF")
            continue
        if at - _utc(newest) > sport_day.MAX_PRICE_AGE:
            refuse_event("STALE_PRICE")
            continue
        if settled_tournaments is not None and ev.tournament not in settled_tournaments:
            refuse_event("TOURNAMENT_NEVER_SETTLED")
            continue
        if status == NOT_CALIBRATED:
            refuse_event(NOT_CALIBRATED)
            continue
        # epochs.LEAGUE_RATE_RULE (audit 2026-10-13 A2, operator O1): a
        # friendly / pre-season game is not a fixture to price - football's
        # FRIENDLY_FIXTURE, by comparability.is_friendly_event - and a game
        # in a competition with no rate of its own is NO_LEAGUE_RATE.
        if league_rule and sport in SCORE_MODEL_SPORTS:
            if is_friendly_fixture_entry(sport, fixture):
                refuse_event(FRIENDLY_FIXTURE)
                continue
            refusal = getattr(forecaster, "refusal", None)
            why_league = refusal(sport, fixture) if refusal is not None else None
            if why_league is not None:
                refuse_event(why_league)
                continue
        assert calibration is not None
        groups: dict[tuple[Any, ...], dict[str, float]] = defaultdict(dict)
        for key, ln in allowed.items():
            groups[_group_key(sport, key)][ln.side] = ln.odds
        for key, ln in sorted(allowed.items(), key=lambda kv: repr(kv[0])):
            if sport != "cs2" and shadow.is_pair_partner(ln):
                continue
            group_odds = groups[_group_key(sport, key)]
            open_side(ln)
            if cs2.group_fair(group_odds, _shape(sport, ln)) is None:  # type: ignore[arg-type]
                _bump(refused, "INCOMPLETE_GROUP")
                rec.refuse("INCOMPLETE_GROUP")
                continue
            family = _allowed(sport, ln, evidence is not None, derived,
                              series_rounds, set1_match)
            assert family is not None
            p = forecaster.probability(sport, fixture, ev, ln)
            open_side(ln, p)
            if p is None:
                _bump(refused, "NO_MODEL_P")
                rec.refuse("NO_MODEL_P")
                continue
            if not scf.line_in_fit(sport, family, ln.line):
                _bump(refused, scf.LINE_OUTSIDE_FIT)
                rec.refuse(scf.LINE_OUTSIDE_FIT)
                continue
            conf, offset, band_cap, why_not = read_confidence(
                calibration, evidence, sport, family, ln.side, p, ln.odds)
            if conf is not None:
                rec.confidence = conf.value
            if conf is None:
                _bump(refused, why_not or NOT_CALIBRATED)
                rec.refuse(why_not or NOT_CALIBRATED)
                continue
            if failed_curves.refuses(conf.calibrated_on, date):
                _bump(refused, curve_status.CURVE_FAILED_CALIBRATION)
                rec.refuse(curve_status.CURVE_FAILED_CALIBRATION)
                continue
            margin = cs2.group_overround(group_odds)
            why = price_filter(conf.value, ln.odds, margin)
            if why is not None:
                _bump(refused, why)
                rec.refuse(why)
                continue
            k, n = forecaster.sample(sport, fixture, ev, ln)
            legs.append(leg_dict(sport, ev, fixture, ln, family, conf, p, k, n,
                                 margin, kickoff, newest))
            rec.passed()
            if si.late_window(date, sb_kickoff):
                # epochs.SPORT_LATE_WINDOW_FROM_UTC: a D+1 start on D's coupon
                legs[-1]["window"] = epochs.LATE_WINDOW_MARKER
            if offset:
                legs[-1]["line_offset"] = offset
            if band_cap is not None:
                legs[-1]["price_band_cap"] = band_cap
            # CLAUDE.md: never strip UNFITTED_CONSTANTS - a sport leg stands on
            # the curve fit's, the rating's (score model) or the engine's
            # (CS2), and on the line evidence's (verifier, 2026-10-07: all 221
            # sport legs carried an empty list).
            legs[-1]["unfitted_constants"] = sport_unfitted(
                sport, evidence is not None,
                sport == "volleyball" and epochs.vb_set_length(date, at))
            if derived and sport != "cs2" and int(ln.market_id) in \
                    scf.DERIVED_ALLOWED.get(sport, {}):
                legs[-1]["derived_rule"] = epochs.SPORT_DERIVED_MARKETS
            if sport != "cs2" and int(ln.market_id) in \
                    shadow.DC_PAIR_MARKETS.get(sport, {}):  # type: ignore[call-overload]
                legs[-1]["dc_pair_rule"] = epochs.BASKETBALL_DC_PAIR
            vb_rule = getattr(forecaster, "vb_point_rule", None)
            if vb_rule is not None and (marker := vb_rule(sport, ln)):
                # epochs.VB_POINT_MODEL: p from the rally-point model
                legs[-1].update(marker)
                legs[-1]["forecast_source"] = "vb_point_model"
            late_rule = getattr(forecaster, "late_goal_rule", None)
            if late_rule is not None:
                # review 2026-10-27 R3: hockey's late goal inside the mean
                legs[-1].update(late_rule(sport, ln))
            form_rule = getattr(forecaster, "player_form_rule", None)
            if form_rule is not None:
                # statistics-first run 2026-12-04: an NBA player side priced
                # pre-game under epochs.NBA_PLAYER_FORM
                legs[-1].update(form_rule(sport, ev, ln))
            shape_rule = getattr(forecaster, "nba_shape_rule", None)
            if shape_rule is not None:
                # statistics-first run 2026-12-04: an NBA game's side priced
                # with the NBA's own quarter shares and noise (BB_NBA_SHAPE)
                legs[-1].update(shape_rule(sport, fixture, ln))
            unrated = getattr(forecaster, "unrated_rule", None)
            if unrated is not None and unrated(sport, ev, ln):
                # audit 2026-10-23 P7: priced through the unrated pairs'
                # lineup calibration (review R3 F10)
                legs[-1]["lineup_unrated_rule"] = cs2_engine.LINEUP_UNRATED_RULE
            if sport == "cs2" and fixture.get("best_of"):
                # the series' format as SPORT_IDENTITY knows it - read by
                # bet.sofa.leg_identity (a maps handicap and "maps over 0.5"
                # are one event only in a best of 3); a label, never guessed
                legs[-1]["best_of"] = int(fixture["best_of"])
            if (sport == "cs2" and epochs.cs2_decider_map_posterior(date, at)
                    and getattr(ln, "map_nr", None) is not None
                    and cs2_engine.decider_map(
                        int(fixture.get("best_of") or 0), int(ln.map_nr))):
                # review 2026-10-27 R4: a map played only from a level series,
                # priced with the series Beta's posterior
                legs[-1]["decider_map_rule"] = cs2_engine.DECIDER_MAP_RULE
            if sport != "cs2" and int(ln.market_id) in \
                    shadow.PLAYER_V2_MARKETS.get(sport, frozenset()):  # type: ignore[call-overload]
                legs[-1]["player_v2_rule"] = epochs.BASKETBALL_PLAYER_V2
    entry_out: dict[str, Any] = {"status": status,
                                 "refused": dict(sorted(refused.items())),
                                 "legs": len(legs)}
    if not_scheduled:
        entry_out["fixtures_not_as_scheduled"] = not_scheduled
    return entry_out, legs


def read_confidence(calibration: scf.SportCalibration,
                    evidence: LineEvidence | None, sport: str, family: str,
                    side: str, p: float, odds: float | None
                    ) -> tuple[scf.Confidence | None, float, float | None, str | None]:
    """(confidence, line offset, price-band cap, refusal) of one side - the
    one reading SPORT_CONFIDENCE prints and audit_variants U3 re-derives.
    `evidence` None: the admitted curve alone (before epochs.line_evidence)."""
    conf = calibration.lookup(sport, family, side, p,
                              require_admitted=evidence is None)
    if evidence is None:
        return conf, 0.0, None, None if conf is not None else NOT_CALIBRATED
    read = evidence.read(
        sport, scf.curve_key(family, side), p,
        None if conf is None else (conf.value, conf.calibrated_on, conf.n), odds)
    if read is None:
        return None, 0.0, None, NO_LINE_EVIDENCE if conf is None else NOT_CALIBRATED
    return (scf.Confidence(read.value, read.n, read.source), read.offset,
            read.band_cap, None)


def sport_unfitted(sport: str, with_evidence: bool,
                   set_length: bool = False) -> list[str]:
    """The chosen-not-fitted constants a sport leg's number stands on;
    `set_length`: volleyball's set-length table's (audit B9)."""
    from bet.sofa import line_evidence
    from bet.sofa.football_rating import RATING_UNFITTED
    from bet.sofa.score_model import SET_LENGTH_UNFITTED

    out = set(scf.UNFITTED_CONSTANTS)
    out |= set(cs2_engine.UNFITTED) if sport == "cs2" else set(RATING_UNFITTED)
    if set_length:
        out |= set(SET_LENGTH_UNFITTED)
    if with_evidence:
        out |= set(line_evidence.UNFITTED_CONSTANTS)
    return sorted(out)


def price_filter(confidence: float, odds: float, margin: float) -> str | None:
    """D1's price conditions, the official coupon's numbers; None = passes."""
    if confidence < FLOOR:
        return "BELOW_FLOOR"
    if odds < MIN_ODDS:
        return "ODDS_TOO_LOW"
    if margin > MAX_OVERROUND:
        return "MARGIN_TOO_HIGH"
    if margin < 0:
        return "NEGATIVE_MARGIN"
    if MIN_X is not None and round(confidence * odds, 9) < MIN_X:
        return "BELOW_MIN_X"
    return None


def leg_dict(sport: str, ev: Any, fixture: Mapping[str, Any], ln: Any,
             family: str, conf: scf.Confidence, p: float, k: int, n: int,
             margin: float, kickoff: datetime, fetched: str) -> dict[str, Any]:
    sid = int(fixture["sofascore_event_id"])
    leg: dict[str, Any] = {
        "sport": sport,
        "group_key": f"sofa:{sid}",
        "sofascore_event_id": sid,
        "superbet_event_id": str(ev.superbet_event_id),
        "market_id": None if sport == "cs2" else int(ln.market_id),
        "family": family,
        "period": int(ln.map_nr if sport == "cs2" else ln.period),
        "subject": ln.subject,
        "line": ln.line,
        "side": ln.side,
        "confidence": round(conf.value, 4),
        "calibrated_on": conf.calibrated_on,
        "calibration_n": conf.n,
        "sample_hit_rate": round(k / n, 4) if n else None,
        "sample_k": k,
        "sample_n": n,
        "forecast_p": round(p, 4),
        # a hockey / basketball player line's p is player_model's (SHADOW's
        # player_model.jsonl), never the score model's - a label only
        "forecast_source": "cs2_engine" if sport == "cs2" else (
            "player_model" if shadow.is_player_line(sport, int(ln.market_id))  # type: ignore[arg-type]
            else "score_model"),
        "odds": ln.odds,
        "x": round(conf.value * ln.odds, 4),
        "overround": round(margin, 4),
        "kickoff_utc": si.iso(kickoff),
        "source_date": getattr(ev, "source_date", None),
        "price_fetched_at_utc": fetched,
        "match": f"{ev.team1} - {ev.team2}",
        "competition": ev.tournament,
    }
    if sport == "cs2":
        leg.update({"team1": ev.team1, "team2": ev.team2, "map_nr": int(ln.map_nr)})
    return leg


def day_calibration(calibration_path: Path, date: str,
                    at: datetime) -> scf.SportCalibration | None:
    """The sport calibration a build of `date` at `at` reads: the file, with
    the volleyball rally keys overlaid while epochs.VB_POINT_MODEL is on for
    the day and the clock (sport_confidence.with_vb_point_curves). The one
    reader for SPORT_CONFIDENCE and its audits (audit_variants U3,
    verify_legs)."""
    return scf.with_vb_point_curves(
        scf.SportCalibration.load(calibration_path), date, at)


def build(date: str, runs_dir: str, calibration_path: Path, forecaster: Forecaster,
          at: datetime, sports: tuple[str, ...] = scf.SPORT_KEYS,
          evidence_path: Path | None = None,
          ) -> tuple[dict[str, Any], int]:
    """`evidence_path`: the line-evidence file read from
    epochs.LINE_EVIDENCE_FROM_UTC (default: the installed one)."""
    fixtures_doc = si.load_fixtures(Path(runs_dir) / date / si.FIXTURES_FILE)
    # epochs.VB_POINT_MODEL: the rally keys by the build clock (a mixed day)
    calibration = day_calibration(calibration_path, date, at)
    v2 = epochs.line_evidence_v2(date, at)
    path = evidence_path if evidence_path is not None else DEFAULT_EVIDENCE
    evidence = (LineEvidence.load(path, v2=v2,
                                  bucket_deff=epochs.bucket_design_effect(date, at),
                                  price_gap_sports=epochs.price_gap_offset_sports(
                                      date, at),
                                  price_gap_shrink_k=epochs.price_gap_shrink_k(
                                      date, at),
                                  offset_scope_sports=epochs.line_evidence_offset_scope_sports(
                                      date, at))
                if epochs.line_evidence(date, at) else None)
    fixture_status = fs.load(Path(runs_dir) / date)
    doc: dict[str, Any] = {
        "created_at_utc": si.iso(at),
        "date": date,
        "calibration_fitted_from": None if calibration is None
        else calibration.fitted_from,
        "rule": {"floor": FLOOR, "min_x": MIN_X, "max_overround": MAX_OVERROUND,
                 "min_odds": round(MIN_ODDS, 4),
                 "kickoff_margin_min": int(
                     sport_day.KICKOFF_MARGIN.total_seconds() // 60),
                 "max_price_age_min": int(
                     sport_day.MAX_PRICE_AGE.total_seconds() // 60),
                 "day_window_utc": [si.iso(t) for t in si.day_window(date)]},
        "sports": {},
        "legs": [],
    }
    if evidence is not None:
        doc["line_evidence_fitted_from"] = evidence.doc.get("fitted_from")
    if scf.is_staged_calibration(calibration_path):
        doc["calibration_file"] = calibration_path.name  # a staged refit
    if epochs.vb_point_model(date, at):
        doc["vb_point_curves_file"] = scf.VB_POINT_CURVES_FILE
    if epochs.vb_set1_match(date, at):
        doc["vb_set1_match_curves_file"] = scf.VB_SET1_MATCH_CURVES_FILE
    record = RefusalRecord()
    printed_before = prev_printed(runs_dir, date)
    for sport in sports:
        entry, legs = build_sport(sport, date, runs_dir, fixtures_doc, calibration,
                                  forecaster, at, fixture_status, evidence, record,
                                  printed_before)
        doc["sports"][sport] = entry
        doc["legs"] += legs
    doc["legs"].sort(key=lambda g: (-g["confidence"], g["kickoff_utc"],
                                    g["group_key"], g["family"], str(g["line"]),
                                    g["side"]))
    write_atomic(Path(runs_dir) / date / ARTIFACT,
                 json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    # display only (bet.sofa.priced_rows): every priced side and its reason
    record_doc = record.doc(date, doc["created_at_utc"], "SPORT_CONFIDENCE")
    write_atomic(Path(runs_dir) / date / priced_rows.SPORTS_FILE,
                 priced_rows.dumps(record_doc))
    # the paper test's pre-start record (T-BB-PROP-BLEND-FORWARD): read by no
    # stage; a failure to write it is a WARN, never this stage's failure
    warn = priced_rows.record_prestart(Path(runs_dir) / date, record_doc, at, date)
    if warn is not None:
        print(warn, file=sys.stderr)
    code = 0 if all(s["status"] == OK for s in doc["sports"].values()) else 1
    return doc, code


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--date", required=True)
    args = ap.parse_args()
    config = SofaConfig.from_env()
    frozen = frozen_clock_refusal(config.runs_dir)
    if frozen:
        print(frozen, file=sys.stderr)
        return 2
    at = now()
    # read-only from the first byte: a probe that the file opens mode=ro
    sqlite3.connect(f"file:{config.db_path}?mode=ro", uri=True).close()
    forecaster = DbForecaster(config.db_path, at, args.date, config.runs_dir)
    doc, code = build(args.date, config.runs_dir,
                      scf.calibration_path_for(args.date), forecaster, at)
    print("SOFA_SUMMARY: " + json.dumps({
        "stage": "SPORT_CONFIDENCE", "verdict": "OK" if code == 0 else "PARTIAL",
        "sports": doc["sports"], "legs": len(doc["legs"]),
        "output_path": str(Path(config.runs_dir) / args.date / ARTIFACT),
    }), flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
