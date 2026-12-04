"""The statistical forecast of a read leg, in its market's units (2026-12-04).

Operator 2026-12-04 ("statistics first"): an analyst's read of a leg opens
with what the statistics expect - the expected count / total against the
line, the sample as SHEET priced it, its trend, the venue split - computed
here by code, so the analyst cites it instead of re-deriving it from raw
samples (expensive, error-prone). The read-set writers
(`scripts/sofa/read_set.py`, `scripts/sofa/build_slip.py`) put it on each
read leg as `forecast`; the verifier checks a report's numbers against it.

Football / tennis: SHEET's row (05_sheet.json: `centre`, `p_central`,
`sample_mean` / `sample_sd`, `corrected_sample`, `referee_read`, the notes on
the centre) and the observations SAMPLES stored (03_samples.json), read as
CONFIDENCE reads them (run_confidence.side_observations + gate_values): a
total pools both sides' matches and the head-to-head, one observation per
match; a side / player market the subject's own. The corrected values
(epochs.SAMPLE_OPPONENT_CORRECTION) are the ones SHEET priced and the gates
read, so `hits` is the leg's `sample_hit_rate`.

Hockey / basketball / volleyball: the leg's own p and sample k/n, the
player model's mean for a player line (shadow/<sport>/<d>/player_model.jsonl),
and each side's last FORM_N games from the cache (data/sofa.db read-only),
each graded by `shadow.actual_value` - the quantity SHADOW_SETTLE grades -
for the leg's market, period and side. CS2: the engine's p (the dossier's
`cs2` block holds maps and rounds).

Display only: never a gate, never written to the cache, never read by
CONFIDENCE / COUPON. The trend label is an annotation (a `read_flag` at
most), never a removal (epochs.READ_REMOVALS_ANNOTATE).
"""

from __future__ import annotations

import json
import math
import sqlite3
import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bet.sofa import dossier, shadow
from bet.sofa.comparability import is_friendly_event
from bet.sofa.opponent_correction import gate_values
from bet.sofa.players import is_player_metric, player_observations

SCHEMA = 1
SHORT, LONG = 5, 10  # the trend's windows, newest games
# The trend label: last SHORT against last LONG beyond this many standard
# errors of a SHORT-game mean, toward the leg = ZA, away = PRZECIW. A display
# threshold, never fitted (UNFITTED_CONSTANTS on the block).
TREND_SE = 1.0
UNFITTED = ["TREND_SE"]
NOTES_MAX, NOTE_CHARS = 8, 300
FORM_N = dossier.FORM_N
TREND_RULE = (
    f"ostatnie {SHORT} vs ostatnie {LONG} meczów: różnica większa niż "
    f"{TREND_SE:g} błąd standardowy średniej krótkiego okna (sd okna długiego / "
    "√n krótkiego; strony razem) w stronę nogi = ZA, w przeciwną = PRZECIW, "
    "inaczej PŁASKO; tylko opis")
SEASON_OF = ("sides.*.season: obserwacje próbki z sezonu najnowszej (tenis: rok) - "
             "najwyżej tyle meczów, ile zapisał SAMPLES")
USE = ("wyświetlanie - nie zmienia pewności ani bramek; trend przeciw = "
       "read_flag, nigdy usunięcie")
SHEET_SPORTS = frozenset({"football", "tennis"})
# "(event id, subject) -> side_a / side_b / None" (run_sheet.determine_side)
SideOf = Callable[[int, str], str | None]


def _r(x: float | None, nd: int = 2) -> float | None:
    return None if x is None else round(float(x), nd)


def _mean(values: Sequence[float]) -> float | None:
    return round(statistics.fmean(values), 2) if values else None


def _sign(direction: str) -> int | None:
    """+1 when a larger value helps the leg, -1 when a smaller one does."""
    return {"OVER": 1, "UNDER": -1}.get(direction.upper())


def hits(values: Sequence[float], line: float, direction: str) -> dict[str, Any]:
    """The share of `values` on the leg's side of the line (k/n)."""
    k = sum((v > line) if direction.upper() == "OVER" else (v < line)
            for v in values)
    n = len(values)
    return {"k": k, "n": n, "rate": round(k / n, 3) if n else None}


def trend(series: Sequence[Sequence[float]], sign: int | None) -> dict[str, Any]:
    """Last SHORT vs last LONG of each series (newest first), pooled, and the
    label toward the leg (`sign`: +1 OVER, -1 UNDER, None: no label)."""
    short = [v for s in series for v in s[:SHORT]]
    long_ = [v for s in series for v in s[:LONG]]
    out: dict[str, Any] = {f"last{SHORT}": _mean(short), f"last{LONG}": _mean(long_),
                           "n_short": len(short), "n_long": len(long_)}
    if sign is None or len(long_) < 2 or len(short) >= len(long_):
        out["vs_leg"] = None
        return out
    se = TREND_SE * statistics.stdev(long_) / math.sqrt(len(short))
    delta = sign * (statistics.fmean(short) - statistics.fmean(long_))
    out["vs_leg"] = "ZA" if delta > se else "PRZECIW" if delta < -se else "PŁASKO"
    return out


def _ordered(obs: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Observations with a value, newest first."""
    return sorted((o for o in obs if isinstance(o.get("value"), int | float)),
                  key=lambda o: str(o.get("match_date_utc") or ""), reverse=True)


def _season_key(o: Mapping[str, Any], sport: str) -> object:
    # a tennis "season" is a tournament's: the calendar year is the season
    if sport == "tennis" or o.get("season_id") is None:
        return str(o.get("match_date_utc") or "")[:4] or None
    return o.get("season_id")


def _side_block(obs: list[Mapping[str, Any]], values: list[float], sport: str,
                line: float, direction: str) -> dict[str, Any]:
    """One side's sample (values aligned with `obs`, newest first)."""
    out: dict[str, Any] = {"values": [_r(v) for v in values], "mean": _mean(values),
                           "hits": hits(values, line, direction)}
    if obs:
        season = _season_key(obs[0], sport)
        in_season = [v for o, v in zip(obs, values, strict=True)
                     if _season_key(o, sport) == season]
        out["season"] = {"mean": _mean(in_season), "n": len(in_season)}
    venue: dict[str, Any] = {}
    for where, label in (("home", "dom"), ("away", "wyjazd")):
        part = [v for o, v in zip(obs, values, strict=True) if o.get("venue") == where]
        if part:
            venue[label] = {"n": len(part), "mean": _mean(part)}
    if venue:
        out["venue"] = venue
    return out


def _notes(row: Mapping[str, Any]) -> list[str]:
    """SHEET's notes on the row; UNFITTED_CONSTANTS kept whole."""
    out: list[str] = []
    for note in row.get("notes") or []:
        text = str(note)
        out.append(text if text.startswith("UNFITTED_CONSTANTS")
                   else text[:NOTE_CHARS])
    return out[:NOTES_MAX]


def sheet_forecast(leg: Mapping[str, Any], row: Mapping[str, Any] | None,
                   sample: Mapping[str, Any] | None,
                   side: str | None) -> dict[str, Any]:
    """A football / tennis leg's block from its SHEET row and SAMPLES entry;
    `side` is the subject's side (side_a / side_b, None for a total)."""
    sport = str(leg.get("sport") or "football")
    out: dict[str, Any] = {
        "schema": SCHEMA, "use": USE,
        "source": "05_sheet.json (centrum, p_central) + 03_samples.json "
                  "(próbka tak, jak ją wycenił SHEET i czytają bramki CONFIDENCE)",
        "line": leg.get("line"), "direction": leg.get("direction"),
        "confidence": leg.get("confidence"),
        "unfitted_constants": UNFITTED,
    }
    if row is None:
        out["kind"] = "missing"
        out["missing"] = "brak wiersza w 05_sheet.json dla klucza nogi"
        return out
    out.update(p_central=row.get("p_central"), forecast_p=row.get("forecast_p"),
               sample_size=row.get("sample_size"))
    market, subject = str(leg.get("market")), str(leg.get("subject") or "")
    raw_line, direction = leg.get("line"), str(leg.get("direction") or "")
    sign = _sign(direction)
    fx = sample or {}
    sides: dict[str, list[Mapping[str, Any]]] = {}
    pooled: list[Mapping[str, Any]] = []
    if is_player_metric(market):
        pooled = list(player_observations(dict(fx), market, subject))
        sides = {"player": _ordered(pooled)}
    else:
        mv = (fx.get("metrics") or {}).get(market) or {}
        if subject:
            pooled = list(mv.get(side) or []) if side else []
            if side:
                sides = {side: _ordered(pooled)}
        else:
            seen: set[Any] = set()
            for key in ("side_a", "side_b", "h2h"):
                for o in mv.get(key) or []:
                    if o.get("sofascore_event_id") not in seen:
                        seen.add(o.get("sofascore_event_id"))
                        pooled.append(o)
            sides = {k: _ordered(mv.get(k) or []) for k in ("side_a", "side_b")
                     if mv.get(k)}
    pooled = [o for o in pooled if isinstance(o.get("value"), int | float)]
    if raw_line is None or sign is None or not pooled:
        out["kind"] = "probability"
        out["note"] = ("rynek bez próbki jednej liczby (wynik / pochodny / "
                       "rating) - liczy się p_central; forma w dossier")
        if row.get("centre") is not None and row.get("sample_size"):
            out["centre"] = _r(row.get("centre"), 3)
        out["sheet_notes"] = _notes(row)
        return out
    line = float(raw_line)
    raw = [float(o["value"]) for o in pooled]
    gate = gate_values(row, raw)
    corrected = gate is not raw
    by_event = {o.get("sofascore_event_id"): v
                for o, v in zip(pooled, gate, strict=True)}
    centre = row.get("centre")
    out.update(
        kind="count",
        centre=_r(centre),
        centre_minus_line=_r(float(centre) - line) if centre is not None else None,
        centre_vs_leg=(None if centre is None else
                       "ZA" if sign * (float(centre) - line) > 0 else "PRZECIW"),
        sample_mean=_r(row.get("sample_mean")), sample_sd=_r(row.get("sample_sd")),
        values_from="corrected_sample" if corrected else "raw",
        hits=hits(gate, line, direction),
    )
    if corrected:
        out["hits_raw"] = hits(raw, line, direction)
    blocks: dict[str, Any] = {}
    series: list[list[float]] = []
    for name, obs in sides.items():
        vals = [float(by_event.get(o.get("sofascore_event_id"), o["value"]))
                for o in obs]
        blocks[name] = _side_block(obs, vals, sport, line, direction)
        if corrected:
            blocks[name]["raw_values"] = [_r(float(o["value"])) for o in obs]
        series.append(vals)
    out["sides"] = blocks
    out["season_of"] = SEASON_OF
    out["trend"] = {**trend(series, sign), "rule": TREND_RULE}
    if not subject and {"side_a", "side_b"} <= set(sides):
        # tonight's venues: the home side's home games, the away side's away
        today = [by_event.get(o.get("sofascore_event_id"), float(o["value"]))
                 for key, where in (("side_a", "home"), ("side_b", "away"))
                 for o in sides[key] if o.get("venue") == where]
        if today:
            out["tonight_venues"] = {"n": len(today), "mean": _mean(today),
                                     "of": "gospodarz u siebie + gość na wyjeździe"}
    if isinstance(row.get("referee_read"), Mapping):
        out["referee"] = dict(row["referee_read"])
    out["sheet_notes"] = _notes(row)
    return out


# --- hockey / basketball / volleyball ----------------------------------------

def _graded(event: Mapping[str, Any], team: int, sport: shadow.ShadowSport,
            line: shadow.ShadowLine) -> float | None:
    """The leg's quantity in one past game of `team`, oriented to it as T1."""
    home = (event.get("homeTeam") or {}).get("id") == team
    result = shadow.build_result(dict(event), sport, home)
    return None if result is None else shadow.actual_value(line, result, sport)


def _series(con: sqlite3.Connection, team: int, before_ts: int,
            sport: shadow.ShadowSport, line: shadow.ShadowLine) -> list[float]:
    """The quantity over the team's last FORM_N graded games, newest first
    (friendlies out, as the samples keep them out)."""
    out: list[float] = []
    for event in dossier.team_games(con, team, before_ts, FORM_N * 2):
        if len(out) >= FORM_N:
            break
        if is_friendly_event(event):
            continue
        v = _graded(event, team, sport, line)
        if v is not None:
            out.append(v)
    return out


def _line(leg: Mapping[str, Any], subject: str, side: str) -> shadow.ShadowLine:
    raw = leg.get("line")
    return shadow.ShadowLine(
        superbet_event_id=str(leg.get("superbet_event_id") or ""),
        market_id=int(leg.get("market_id") or 0), family=str(leg.get("market")),
        period=int(leg.get("period") or 0), subject=subject,
        line=None if raw is None else float(raw), side=side, odds=1.0)


def score_forecast(leg: Mapping[str, Any], con: sqlite3.Connection | None,
                   teams: Mapping[str, Any] | None,
                   player: Mapping[str, Any] | None) -> dict[str, Any]:
    """A hockey / basketball / volleyball / CS2 leg's block. `teams`:
    {t1, t2: Sofascore team id} (sport_fixtures.json, home_is_team1);
    `player`: the leg's player_model.jsonl row."""
    sport_key = str(leg.get("sport") or "")
    direction = str(leg.get("direction") or "")
    out: dict[str, Any] = {
        "schema": SCHEMA, "use": USE,
        "line": leg.get("line"), "direction": direction,
        "period": leg.get("period"), "confidence": leg.get("confidence"),
        "forecast_p": leg.get("forecast_p"),
        "sample": {"k": leg.get("sample_k"), "n": leg.get("sample_n")
                   if leg.get("sample_n") is not None else leg.get("sample_size"),
                   "rate": leg.get("sample_hit_rate")},
        "unfitted_constants": UNFITTED,
    }
    if player is not None:
        mean = player.get("model_mean")
        raw_line = leg.get("line")
        out.update(
            kind="count", source="player_model.jsonl (model gracza)",
            expected=_r(mean),
            expected_minus_line=(_r(float(mean) - float(raw_line))
                                 if isinstance(mean, int | float)
                                 and raw_line is not None else None),
            model=player.get("model"), model_n=player.get("model_n"))
        return out
    sport = next((s for k, s in shadow.SPORTS.items() if k == sport_key), None)
    market_id = leg.get("market_id")
    spec = (shadow.spec_of(sport_key, int(market_id))
            if sport is not None and isinstance(market_id, int) else None)
    if spec is None or sport is None or con is None or not teams:
        out["kind"] = "probability"
        out["source"] = ("08_confidence_sports.json (p modelu, próbka k/n)"
                         + (" - mapy i rundy: blok `cs2` dossier"
                            if sport_key == "cs2" else ""))
        return out
    t1, t2 = teams.get("t1"), teams.get("t2")
    kickoff = str(leg.get("kickoff_utc") or "")
    try:
        before = int(datetime.fromisoformat(kickoff.replace("Z", "+00:00")).timestamp())
    except ValueError:
        before = int(datetime.now(UTC).timestamp())
    if not isinstance(t1, int) or not isinstance(t2, int):
        out["kind"] = "probability"
        out["missing"] = "brak przypiętych id drużyn (sport_fixtures.json)"
        return out
    out["source"] = (f"ostatnie {FORM_N} meczów każdej drużyny z cache (bez "
                     "towarzyskich), liczone jak SHADOW_SETTLE (shadow.actual_value)"
                     " dla rynku, okresu i strony nogi; oczekiwanie = średnia z "
                     "formy, nie model wyceny")
    raw_line = leg.get("line")
    sign = _sign(direction)
    if spec.kind in ("total", "sets_count"):
        both = [_series(con, t, before, sport, _line(leg, "", direction))
                for t in (t1, t2)]
        expected = (_mean([statistics.fmean(s) for s in both if s])
                    if any(both) else None)
        values = [v for s in both for v in s]
        out.update(kind="count", expected=expected,
                   sides={"T1": {"values": both[0], "mean": _mean(both[0])},
                          "T2": {"values": both[1], "mean": _mean(both[1])}})
    elif spec.kind == "team_total":
        own_t = t1 if str(leg.get("subject")) == "T1" else t2
        opp_t = t2 if own_t == t1 else t1
        own = _series(con, own_t, before, sport, _line(leg, "T1", direction))
        allowed = _series(con, opp_t, before, sport, _line(leg, "T2", direction))
        expected = (_mean([statistics.fmean(s) for s in (own, allowed) if s])
                    if own or allowed else None)
        values, both = own, [own]
        out.update(kind="count", expected=expected,
                   sides={"own": {"values": own, "mean": _mean(own)},
                          "opponent_allowed": {"values": allowed,
                                               "mean": _mean(allowed)}})
    elif spec.kind in ("handicap", "dnb"):
        m1 = _series(con, t1, before, sport, _line(leg, "", "T1"))
        m2 = _series(con, t2, before, sport, _line(leg, "", "T1"))
        expected = (_r((statistics.fmean(m1) - statistics.fmean(m2)) / 2)
                    if m1 and m2 else None)
        # team1's margin: its own games, and team2's games turned round
        values = m1 + [-v for v in m2]
        both = [m1, [-v for v in m2]]
        sign = {"T1": 1, "T2": -1}.get(direction)
        out.update(kind="margin", expected_margin_t1=expected,
                   sides={"T1": {"margins": m1, "mean": _mean(m1)},
                          "T2": {"margins": m2, "mean": _mean(m2)}})
        if raw_line is not None and sign is not None:
            ln = float(raw_line)
            k = sum((v + ln > 0) if sign > 0 else (v + ln < 0) for v in values)
            out["form_hits"] = {
                "k": k, "n": len(values),
                "rate": round(k / len(values), 3) if values else None,
                "of": "marża drużyny 1 (jej mecze i mecze drużyny 2 odwrócone) "
                      "+ linia; `sample` to próbka SPORT_CONFIDENCE"}
        out["trend"] = {**trend(both, sign), "rule": TREND_RULE}
        return out
    else:
        out["kind"] = "probability"
        return out
    if raw_line is not None and sign is not None and values:
        out["form_hits"] = {**hits(values, float(raw_line), direction),
                            "of": "mecze formy wyżej; `sample` to próbka "
                                  "SPORT_CONFIDENCE"}
        # a mean hides a two-humped total (volleyball 3 vs 5 sets)
        out["form_median"] = _r(statistics.median(values))
        out["expected_minus_line"] = (_r(float(expected) - float(raw_line))
                                      if expected is not None else None)
    out["trend"] = {**trend(both, sign), "rule": TREND_RULE}
    return out


# --- the writers' entry point ------------------------------------------------

def _load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _key(x: Mapping[str, Any]) -> tuple[Any, ...]:
    line = x.get("line")
    return (int(x["sofascore_event_id"]), str(x.get("market")),
            str(x.get("subject") or ""), None if line is None else float(line),
            str(x.get("direction") or "").upper())


def _player_rows(runs_dir: Path, legs: Sequence[Mapping[str, Any]]
                 ) -> dict[tuple[Any, ...], Mapping[str, Any]]:
    """player_model.jsonl rows of the legs' (sport, source_date) loops, by
    (superbet event, family, subject, line, side)."""
    out: dict[tuple[Any, ...], Mapping[str, Any]] = {}
    for sport, day in {(str(x.get("sport")), str(x.get("source_date")))
                       for x in legs if x.get("source_date")}:
        path = runs_dir / "shadow" / sport / day / "player_model.jsonl"
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for raw in lines:
            try:
                r = json.loads(raw)
            except ValueError:
                continue
            line = r.get("line")
            out[(str(r.get("superbet_event_id")), str(r.get("family")),
                 str(r.get("subject") or ""), None if line is None else float(line),
                 str(r.get("side")))] = r
    return out


def attach(run: Path, legs: Iterable[dict[str, Any]], *,
           side_of: SideOf | None = None,
           db_path: str | Path | None = None) -> str:
    """Set each leg's `forecast`; one line for the writer's output. A failure
    is reported, never raised - a leg without the block says "brak prognozy"
    to its analyst, nothing more."""
    legs = [x for x in legs if isinstance(x.get("sofascore_event_id"), int)]
    if not legs:
        return "forecast: brak nóg"
    sheet_legs = [x for x in legs if str(x.get("sport") or "football") in SHEET_SPORTS]
    other = [x for x in legs if x not in sheet_legs]
    done = 0
    try:
        if sheet_legs:
            events = {int(x["sofascore_event_id"]) for x in sheet_legs}
            rows: dict[tuple[Any, ...], Mapping[str, Any]] = {}
            for r in _load(run / "05_sheet.json") or []:
                if r.get("sofascore_event_id") in events:
                    # the priced rung first (a row with a price wins a tie)
                    k = _key(r)
                    if k not in rows or (r.get("offered_odds")
                                         and not rows[k].get("offered_odds")):
                        rows[k] = r
            samples = {s["sofascore_event_id"]: s
                       for s in _load(run / "03_samples.json") or []
                       if s.get("sofascore_event_id") in events}
            for leg in sheet_legs:
                eid = int(leg["sofascore_event_id"])
                subject = str(leg.get("subject") or "")
                side = (side_of(eid, subject) if side_of is not None and subject
                        and not is_player_metric(str(leg.get("market"))) else None)
                leg["forecast"] = sheet_forecast(leg, rows.get(_key(leg)),
                                                 samples.get(eid), side)
                done += 1
        if other:
            pinned = {int(f["sofascore_event_id"]): f
                      for f in (_load(run / "sport_fixtures.json") or {}).get(
                          "fixtures") or []
                      if isinstance(f.get("sofascore_event_id"), int)}
            players = _player_rows(run.parent, other)
            path = Path(db_path or dossier.DB_PATH)
            con = dossier.connect(path) if path.exists() else None
            try:
                for leg in other:
                    f = pinned.get(int(leg["sofascore_event_id"])) or {}
                    t1_home = f.get("home_is_team1")
                    teams = ({"t1": f.get("home_id"), "t2": f.get("away_id")}
                             if t1_home is True else
                             {"t1": f.get("away_id"), "t2": f.get("home_id")}
                             if t1_home is False else None)
                    line = leg.get("line")
                    player = players.get((
                        str(leg.get("superbet_event_id")), str(leg.get("market")),
                        str(leg.get("subject") or ""),
                        None if line is None else float(line),
                        str(leg.get("direction"))))
                    leg["forecast"] = score_forecast(leg, con, teams, player)
                    done += 1
            finally:
                if con is not None:
                    con.close()
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError) as exc:
        return f"forecast: BŁĄD {type(exc).__name__}: {exc} - {done} nóg z prognozą"
    return f"forecast: {done} nóg z prognozą (pole `forecast`)"
