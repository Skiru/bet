#!/usr/bin/env python3
"""Fit the statistics-only confidence curves of the hockey, basketball,
volleyball and CS2 coupon legs (plan 2026-10-05, F4-F6).

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/fit_sport_confidence.py \\
        --sport all --before 2026-10-05 [--dry-run] [--rows-out <dir>]

Between days only: a coupon built on one fit and rebuilt on another is two
rules. No price is read anywhere - not by the model, not by the curve.

Per sport:

* history families (hockey / basketball: winner, total, team total, handicap,
  1X2; volleyball: winner, sets total, set handicap, points total, points
  handicap; CS2: map winner, match winner, a team's rounds on a map): a
  walk-forward over the cached results history (bet.sofa.sport_confidence.
  walk_forward_rows / cs2_walk_forward_rows), every game forecast from a
  model built strictly before it. The curve is fitted on
  [before - holdout - fit-days, before - holdout); the last --holdout-days
  are held out;
* period / first-half families: only from settled Superbet SHADOW lines
  (runs/sofa/shadow/<sport>/<d>/settled.json, the model's probability from a
  model built before each day) - the first half of the settled days fits,
  the second half is held out;
* out of sample: the held-out history AND the settled Superbet lines
  (SHADOW: the model's p; CS2: settle_cs2's `model_p`). A key is admitted
  when it has an out-of-sample bucket of >= 200 rows and no such bucket
  prints a confidence more than 3 pp above what it realised
  (sport_confidence.admission); else NOT_CALIBRATED.

Writes config/sofa_sport_confidence_calibration.json (one section per sport
fitted; the other sports' sections are kept), and with --rows-out every
row and the summary, for the report.
"""

from __future__ import annotations

import argparse
import json
import pickle
import sys
import time
from collections.abc import Callable, Collection
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO), str(_REPO / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa import epochs  # noqa: E402
from bet.sofa import sport_confidence as scf  # noqa: E402
from bet.sofa.atomic import write_atomic  # noqa: E402
from bet.sofa.config import SofaConfig, config_path  # noqa: E402
from bet.sofa.fit_meta import carry_sport_new_market_curves  # noqa: E402
from bet.sofa.market_lines import MarketLines, load_market_lines  # noqa: E402
from bet.sofa.score_model import N_SIMS, load_box_scores, load_events  # noqa: E402
from bet.sofa.shadow import MARKETS, SPORTS  # noqa: E402

DOC = (
    "Statistics-only confidence of the hockey / basketball / volleyball / CS2 "
    "coupon legs, fitted by scripts/sofa/fit_sport_confidence.py. A leg's "
    "confidence is the realised_lo95 of the bucket its model probability "
    "(score_model / cs2_engine) falls in, for an ADMITTED key "
    "(family|OVER/UNDER/DRAW/TEAM) only; a key in not_calibrated, a bucket "
    "absent from the curve (n < min_bucket) or a sport absent from this file "
    "is NOT_CALIBRATED. No price is an input."
)


def settled_dates(runs_dir: str, sport: str, before: str) -> list[str]:
    base = (Path(runs_dir) / "cs2" if sport == "cs2"
            else Path(runs_dir) / "shadow" / sport)
    if not base.exists():
        return []
    return sorted(p.name for p in base.iterdir()
                  if p.is_dir() and len(p.name) == 10 and p.name < before
                  and (p / "settled.json").exists())


def _events(db_path: str, sport: str, cache_dir: str | None) -> dict[int, Any]:
    if cache_dir:
        path = Path(cache_dir) / f"{sport}.pkl"
        if path.exists():
            data: dict[int, Any] = pickle.loads(path.read_bytes())
            return data
    return load_events(db_path, SPORTS[sport])  # type: ignore[index]


def bb_freshness_on(before: str, mode: str) -> bool:
    """Basketball's noise by freshness in the replay: `auto` = the live rule on
    the first build of the day the fit is for (epochs.bb_freshness_enabled at
    `before` 00:00Z), so a fit for 2026-10-08 on replays what 10-08 simulates
    and one for 2026-10-07 what 10-07's morning did."""
    if mode != "auto":
        return mode == "on"
    return epochs.bb_freshness_enabled(
        before, datetime.strptime(before, "%Y-%m-%d").replace(tzinfo=UTC))


def market_lines_for(sport: str, before: str, path: str | None
                     ) -> dict[int, MarketLines] | None:
    """The market-positioned lines of the history replay (audit A7): the
    --market-lines cache, or the default cache when the --before day's rule
    (epochs.MARKET_POSITIONED_LINES) is on for a sport of
    MARKET_LINE_DEFAULT_SPORTS; None = synthetic lines. A sport without
    MARKET_LINE_MARKETS never reads one."""
    if sport not in scf.MARKET_LINE_MARKETS:
        return None
    first = datetime.strptime(before, "%Y-%m-%d").replace(tzinfo=UTC)
    if path is None and (sport not in scf.MARKET_LINE_DEFAULT_SPORTS
                         or not epochs.market_positioned_lines(before, first)):
        return None
    cache = Path(path or epochs.MARKET_LINES_CACHE.format(sport=sport))
    if not cache.exists():
        raise SystemExit(f"market lines cache {cache} not found "
                         "(scripts/sofa/backfill_event_odds.py)")
    return load_market_lines(cache)


def no_curve_reason(key: str, fitted_keys: set[str]) -> str:
    """Why a key seen in the rows has no curve: a key no fit row carries (CS2
    player families: no history rows) is not a thin bucket."""
    if key in fitted_keys:
        return f"NO_FIT_BUCKET_WITH_N>={scf.MIN_BUCKET}"
    return "NO_HISTORY_ROWS"


# The coverage audit 2026-10-23's switches this history replay does not carry
# (review R2 #4): a fit for a day they are on fits the curves on histories /
# ratings without them - warned on stderr and named in fitted_from
# (`unreplayed_switches`), never refused. (sport, switch, is-on, what is lacking)
UNREPLAYED_AUDIT_SWITCHES: tuple[tuple[str, str, Callable[..., bool], str], ...] = (
    ("cs2", "CS2_LINEUP_ELO_UNRATED (P7)", epochs.cs2_lineup_elo_unrated,
     "the walk-forward rows read no lineup rating for unrated team ids "
     "(cs2_engine.fit_unrated)"),
    # statistics-first run 2026-12-04 (sports_models): replayed from the NBA
    # refit 2026-12-04 by --bb-nba-shape (auto: the --before day's rule); a
    # fit that does not carry it (--bb-nba-shape off on a day it is on) warns
    ("basketball", "BB_NBA_SHAPE", epochs.bb_nba_shape,
     "the walk-forward and settled rows simulate an NBA game with the pooled "
     "quarter shares and the freshness noise alone (--bb-nba-shape off; "
     "score_model.build_model nba_shape)"),
)
# VB_GOLDEN_SET (P13) is replayed from 2026-11-05: parse_history(golden_set=)
# by the fit's day (fitted_from.vb_golden_set).


# Review 2026-10-27 F3: the CS2 replay's Elo starts every team at ELO_START on
# the first map of the LOOKBACK_DAYS history, while a live day's book has had
# the whole lookback; --cs2-burn-in-days N fits nothing from the series of
# the first N days (fitted_from.cs2_burn_in). Measured 2026-10-27 (fit for
# 2026-10-28, DB copy, R4 off, series bootstrap): favourite map / match
# winner realised - p over the first 90 days -1.8 / +1.4 / -2.9 pp per 30-day
# block (each interval but one holding 0; later blocks -0.7..+1.5), no trend
# by the pair's rated maps (10-20 -0.5, 20-40 +1.7, 40-80 -0.9, 80+ -0.7 pp);
# a curve fitted after a burn-in reads the 30-day holdout worse - log loss
# vs none +0.00006 (30 d) / +0.00019 [+0.00006, +0.00031] (90 d) / +0.00041
# (150 d), printable gap +3.39 -> +3.30 pp. So the default stays 0 (off).
CS2_BURN_IN_DAYS = 0


def switch_mode(mode: str, sport: str, owner: str, before: str,
                is_on: Callable[..., bool]) -> bool:
    """A review-2026-10-27 replay switch (R3 / R4): `on` / `off` forced,
    `auto` = the switch on `before`'s first build (00:00Z); False for any
    sport but `owner`."""
    if sport != owner:
        return False
    if mode != "auto":
        return mode == "on"
    return bool(is_on(before, datetime.strptime(before, "%Y-%m-%d").replace(
        tzinfo=UTC)))


def burn_in_start(fit_start: int, first_map_ts: int | None, days: int) -> int:
    """F3: the CS2 fit window's start moved past the replay's Elo burn-in -
    `days` after the history's first map (0 = unchanged)."""
    if days <= 0 or first_map_ts is None:
        return fit_start
    return max(fit_start, first_map_ts + days * 86400)


def unreplayed_switches(sport: str, before: str,
                        replayed: Collection[str] = ()) -> list[str]:
    """The UNREPLAYED_AUDIT_SWITCHES of `sport` on for `before` (its first
    build, 00:00Z) that this fit does not carry (`replayed`: the names it
    does, e.g. BB_NBA_SHAPE under --bb-nba-shape), each as a warning line."""
    first = datetime.strptime(before, "%Y-%m-%d").replace(tzinfo=UTC)
    return [f"{name} is on for {before} and the replay does not carry it: "
            f"{what}"
            for s, name, is_on, what in UNREPLAYED_AUDIT_SWITCHES
            if s == sport and name not in replayed and is_on(before, first)]


def bb_nba_shape_on(sport: str, before: str, mode: str) -> bool:
    """epochs.BB_NBA_SHAPE in the replay (NBA refit 2026-12-04): `auto` =
    the rule of the --before day's first build (00:00Z), `on` / `off`
    forced; one value for the walk-forward and every settled day (as
    --bb-freshness), so the curve - and the line evidence's rows - are read
    on the p the day being fitted for prices with. False for any sport but
    basketball."""
    return switch_mode(mode, sport, "basketball", before, epochs.bb_nba_shape)


def fit_sport(sport: str, before: str, args: argparse.Namespace,
              db_path: str, runs_dir: str) -> tuple[dict[str, Any],
                                                     dict[str, list[scf.Row]]]:
    before_ts = scf.day_ts(before)
    # epochs.BB_NBA_SHAPE: the NBA's own quarter shares and noise factor
    nba = bb_nba_shape_on(sport, before, args.bb_nba_shape)
    unreplayed = unreplayed_switches(
        sport, before, replayed=("BB_NBA_SHAPE",) if nba else ())
    for line in unreplayed:
        print(f"WARNING: {sport}: {line}", file=sys.stderr)
    fresh = sport == "basketball" and bb_freshness_on(before, args.bb_freshness)
    # the rules of the day the fit is for (its first build, 00:00Z): audit
    # 2026-10-13 A2 (league rate) and A3 + C8 (basketball overtime)
    first = datetime.strptime(before, "%Y-%m-%d").replace(tzinfo=UTC)
    overtime = args.bb_overtime or epochs.bb_overtime(before, first)
    strict = args.league_rate_rule or epochs.league_rate_rule(before, first)
    # the league rate restarts after an off-season gap (LEAGUE_SEASON_RESTART)
    restart = sport != "cs2" and (
        args.league_season_restart
        or epochs.league_season_restart(sport, before, first))
    # audit 2026-10-13 B7: basketball's centre from pace x efficiency
    pace = sport == "basketball" and (
        args.bb_pace or epochs.bb_pace(before, first))
    # audit 2026-10-13 B7b: the box-score pace scales basketball's total only
    level = sport == "basketball" and (
        args.bb_pace_level or epochs.bb_pace_level(before, first))
    # audit 2026-10-13 B8: hockey's centre from shots x conversion, and the
    # fitted empty-net probabilities
    hk_shots = (None if sport != "hockey"
                else (args.hk_shots or epochs.hk_shots(before, first)))
    hk_en = sport == "hockey" and (
        args.hk_empty_net or epochs.hk_empty_net(before, first))
    # audit 2026-10-13 B9 / C10: volleyball's set length from the history's
    # table; C9: the set markets scored on the history too
    vb_length = sport == "volleyball" and (
        args.vb_set_length or epochs.vb_set_length(before, first))
    vb_sets = sport == "volleyball" and (
        args.vb_set_history or epochs.vb_set_history(before, first))
    hold_ts = before_ts - args.holdout_days * 86400
    fit_start = hold_ts - args.fit_days * 86400
    # review 2026-10-27 R3 / R4: the switch of the day the fit is for, or forced
    hk_late = switch_mode(args.hk_late_in_mean, sport, "hockey", before,
                          epochs.hk_late_goal_in_mean)
    decider = switch_mode(args.cs2_decider_posterior, sport, "cs2", before,
                          epochs.cs2_decider_map_posterior)
    burn_in: dict[str, Any] = {}
    dates = settled_dates(runs_dir, sport, before)
    rows: dict[str, list[scf.Row]] = {}
    market: dict[int, MarketLines] | None = None
    golden = False
    period_lines = False
    if sport == "cs2":
        maps, series = scf.load_cs2(db_path, before_ts)
        # epochs.CS2_TEAM_ROUNDS_RACE: the estimator of the day the fit is for
        race = args.cs2_team_rounds_race or epochs.cs2_team_rounds_race(
            before, datetime.strptime(before, "%Y-%m-%d").replace(tzinfo=UTC))
        # epochs.CS2_SERIES_ROUNDS: the series rounds replayed for a day >= it
        series_rounds = epochs.cs2_series_rounds(
            before, datetime.strptime(before, "%Y-%m-%d").replace(tzinfo=UTC))
        # F3: no fit row from the replay's Elo burn-in
        first_map = maps[0].start_ts if maps else None
        start = burn_in_start(fit_start, first_map, args.cs2_burn_in_days)
        burn_in = {"cs2_burn_in": {
            "days": args.cs2_burn_in_days,
            "history_first_map_utc": None if first_map is None else _iso(first_map),
            "fit_start_utc": _iso(start)}}
        fit_start = start
        rows["history_fit"] = scf.cs2_walk_forward_rows(
            maps, series, fit_start, hold_ts, "history_fit", race,
            series_rounds=series_rounds, decider_posterior=decider)
        rows["history_holdout"] = scf.cs2_walk_forward_rows(
            maps, series, hold_ts, before_ts, "history_holdout", race,
            series_rounds=series_rounds, decider_posterior=decider)
        rows["superbet_settled"] = scf.cs2_settled_rows(
            runs_dir, dates, decider_posterior=decider)
        fit_dates: list[str] = []
        oos_dates = dates
        history_n = len({m.event_id for m in maps})
    else:
        shadow_sport = SPORTS[sport]  # type: ignore[index]
        events = _events(db_path, sport, args.events_cache)
        # box scores whenever a replayed day may read them (the flag, or the
        # switch set: the settled days follow their own rule)
        box = (load_box_scores(db_path, events)
               if sport == "basketball" and (
                   args.bb_pace or epochs.BB_PACE_FROM_UTC is not None
                   or args.bb_pace_level
                   or epochs.BB_PACE_LEVEL_FROM_UTC is not None)
               or sport == "hockey" and (
                   args.hk_shots is not None
                   or epochs.HK_SHOTS_FROM_UTC is not None)
               else None)
        # epochs.VB_GOLDEN_SET (audit 2026-10-23 P13), replayed from
        # 2026-11-05: an AET / AGS volleyball match read on its own sets, as
        # SPORT_CONFIDENCE's history reads it on the fit's day
        golden = sport == "volleyball" and epochs.vb_golden_set(before, first)
        history = scf.parse_history(events, shadow_sport, box,
                                    golden_set=golden)
        history = [g for g in history if g.rating.ts < before_ts]
        history_n = len(history)
        market = market_lines_for(sport, before, args.market_lines)
        # epochs.BB_PERIOD_MARKET_LINES (study 2026-11-05): the period
        # families on market-positioned lines too, by the --before day's rule
        # or --bb-period-market-lines on / off
        period_lines = market is not None and switch_mode(
            args.bb_period_market_lines or "auto", sport, "basketball", before,
            epochs.bb_period_market_lines)
        rows["history_fit"] = scf.walk_forward_rows(
            history, shadow_sport, fit_start, hold_ts, args.sims, args.max_games,
            "history_fit", fresh, overtime, strict, pace, level, hk_shots, hk_en,
            vb_length, vb_sets, market, season_restart=restart,
            late_in_mean=hk_late if sport == "hockey" else None,
            period_market_lines=period_lines, nba_shape=nba)
        rows["history_holdout"] = scf.walk_forward_rows(
            history, shadow_sport, hold_ts, before_ts, args.sims,
            args.max_holdout_games, "history_holdout", fresh, overtime, strict,
            pace, level, hk_shots, hk_en, vb_length, vb_sets, market,
            season_restart=restart,
            late_in_mean=hk_late if sport == "hockey" else None,
            period_market_lines=period_lines, nba_shape=nba)
        # an explicit flag: the fit's estimator on every settled day too, so the
        # curve is checked on the p it was fitted for (else the day's rule)
        settled = scf.settled_shadow_rows(
            runs_dir, shadow_sport, dates, events, history, args.sims, fresh,
            overtime=True if args.bb_overtime else None,
            strict_league_rate=True if args.league_rate_rule else None,
            pace=True if args.bb_pace else None,
            pace_level=True if args.bb_pace_level else None,
            hk_shots=args.hk_shots,
            hk_empty_net=True if args.hk_empty_net else None,
            set_length=True if args.vb_set_length else None,
            season_restart=True if args.league_season_restart else None,
            # R3 forced by the flag on every settled day, else the day's own
            late_in_mean={"on": True, "off": False}.get(args.hk_late_in_mean),
            nba_shape=nba)
        only = scf.settled_only_families(sport, vb_sets)
        half = len(dates) // 2
        fit_dates, oos_dates = dates[:half], dates[half:]
        rows["settled_fit"] = [r for r in settled
                               if r["family"] in only and r["date"] in fit_dates]
        rows["superbet_settled"] = [
            r for r in settled
            if r["family"] not in only or r["date"] in oos_dates]
    fit_rows = rows["history_fit"] + rows.get("settled_fit", [])
    curves = scf.fit_curves(fit_rows, effective_n=args.effective_n,
                            monotone=args.monotone)
    only_now = (scf.settled_only_families(sport, vb_sets)
                if sport in scf.ALLOWED_MARKETS else frozenset())
    source = {key: ("superbet_settled" if key.split("|")[0] in only_now
                    else "history") for key in curves}
    checks = {
        "history_holdout": scf.evaluate(curves, rows["history_holdout"]),
        "superbet_settled": scf.evaluate(curves, rows["superbet_settled"]),
    }
    admitted, refused = scf.admission(curves, checks)
    seen = {r["key"] for rs in rows.values() for r in rs}
    fitted = {r["key"] for r in fit_rows}
    for key in sorted(seen - set(curves)):
        refused[key] = no_curve_reason(key, fitted)
    section = {
        "fitted_from": {
            "before": before,
            "holdout_days": args.holdout_days,
            "fit_window_utc": [_iso(fit_start), _iso(hold_ts)],
            "holdout_window_utc": [_iso(hold_ts), _iso(before_ts)],
            "history_games_before": history_n,
            "settled_dates_fit": fit_dates,
            "settled_dates_oos": oos_dates,
            "rows": {k: len(v) for k, v in rows.items()},
            "games": {k: len({r["game"] for r in v}) for k, v in rows.items()},
            "sims": None if sport == "cs2" else args.sims,
            "max_games": None if sport == "cs2" else args.max_games,
            "forecast_source": "cs2_engine" if sport == "cs2" else "score_model",
            "bb_freshness": fresh,
            "bb_overtime": overtime,
            "league_rate_rule": strict,
            # review 2026-10-27 F1 / F2: how a bucket's confidence is read
            "curve_rules": {"effective_n": bool(args.effective_n),
                            "monotone": bool(args.monotone)},
            **({"hk_late_goal_in_mean": True} if hk_late else {}),
            **({"cs2_decider_map_posterior": True} if decider else {}),
            **burn_in,
            **({"unreplayed_switches": unreplayed} if unreplayed else {}),
            **({"league_season_restart": True} if restart else {}),
            # epochs.BB_NBA_SHAPE carried (the history and every settled day)
            **({"bb_nba_shape": True} if nba else {}),
            **({"bb_pace": True} if pace else {}),
            **({"bb_pace_level": True} if level else {}),
            **({"hk_shots": hk_shots} if hk_shots else {}),
            **({"hk_empty_net": True} if hk_en else {}),
            **({"vb_golden_set": True} if golden else {}),
            **({"vb_set_length": True} if vb_length else {}),
            **({"vb_set_history": True} if vb_sets else {}),
            **({"market_positioned_lines": {
                "cache": args.market_lines or epochs.MARKET_LINES_CACHE.format(
                    sport=sport),
                "families": sorted({MARKETS[sport][m].family  # type: ignore[index]
                                    for m in scf.MARKET_LINE_MARKETS[sport]
                                    | (scf.PERIOD_MARKET_LINE_MARKETS.get(
                                        sport, frozenset())
                                       if period_lines else frozenset())}),
                **({"period_families": True} if period_lines else {}),
                "games_with_lines": len(market),
                "rows": {k: sum(1 for r in v
                                if r.get("line_source") == "market")
                         for k, v in rows.items()},
            }} if market is not None else {}),
        },
        "curves": curves,
        "curve_source": source,
        "admitted": admitted,
        "not_calibrated": dict(sorted(refused.items())),
        "oos": checks,
    }
    return section, rows


def _f(v: Any, nd: int = 3) -> str:
    return "-" if v is None else f"{v:.{nd}f}"


def _k(key: str) -> str:
    """A curve key in a Markdown cell: its "|" escaped."""
    return key.replace("|", "\\|")


def tables_markdown(doc: dict[str, Any]) -> str:
    """The calibration file's per-sport results as Markdown (report F5)."""
    out: list[str] = []
    for sport, sec in (doc.get("sports") or {}).items():
        ff = sec["fitted_from"]
        out.append(f"### {sport}\n")
        fit_w = ff["fit_window_utc"]
        out.append(f"fit {fit_w[0][:10]}..{fit_w[1][:10]}, "
                   f"holdout {ff['holdout_window_utc'][0][:10]}.."
                   f"{ff['holdout_window_utc'][1][:10]}; rows {ff['rows']}; "
                   f"games {ff['games']}\n")
        out.append("| key | status | population | n | games | conf. | realised | "
                   "realised-conf. [95%] | log-loss conf. | log-loss model | "
                   "printable n | printable conf. | printable realised | "
                   "printable gap [95%] |")
        out.append("|" + "---|" * 14)
        keys = sorted(set(sec["curves"]) | set(sec["not_calibrated"]))
        for key in keys:
            status = ("ADMITTED" if key in sec["admitted"]
                      else "NOT_CALIBRATED: " + sec["not_calibrated"].get(key, ""))
            for pop, res in sec["oos"].items():
                r = res.get(key)
                if not r or not r.get("n"):
                    out.append(f"| {_k(key)} | {status} | {pop} | 0 |"
                               + " |" * 10)
                    continue
                gap = r["realised_minus_confidence"]
                pr = r.get("printable") or {}
                pgap = pr.get("realised_minus_confidence")
                out.append(
                    f"| {_k(key)} | {status} | {pop} | {r['n']} | {r['games']} | "
                    f"{_f(r['confidence'])} | {_f(r['realised'])} | "
                    f"{gap[0]:+.3f} [{gap[1]:+.3f}; {gap[2]:+.3f}] | "
                    f"{_f(r['logloss_confidence'], 4)} | {_f(r['logloss_model'], 4)} | "
                    f"{pr.get('n', 0)} | {_f(pr.get('confidence'))} | "
                    f"{_f(pr.get('realised'))} | "
                    + (f"{pgap[0]:+.3f} [{pgap[1]:+.3f}; {pgap[2]:+.3f}]"
                       if pgap else "-") + " |")
        out.append("\nBuckets (out of sample, n >= 200 only; conf. = curve lo95):\n")
        out.append("| key | population | bucket | n | conf. | realised | gap |")
        out.append("|---|---|---|---|---|---|---|")
        for key in keys:
            for pop, res in sec["oos"].items():
                for label, b in ((res.get(key) or {}).get("buckets") or {}).items():
                    if b["n"] >= scf.MIN_BUCKET:
                        out.append(f"| {_k(key)} | {pop} | {label} | {b['n']} | "
                                   f"{_f(b['confidence'])} | {_f(b['realised'])} | "
                                   f"{b['gap']:+.3f} |")
        out.append("")
    return "\n".join(out)


def _iso(ts: int) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat().replace("+00:00", "Z")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sport", choices=[*scf.SPORT_KEYS, "all"])
    ap.add_argument("--before",
                    help="fit on history strictly before this date (UTC)")
    ap.add_argument("--tables", action="store_true",
                    help="fit nothing: print --out's curves, admission and "
                    "out-of-sample checks as Markdown tables")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the summary, write no config")
    ap.add_argument("--holdout-days", type=int, default=30)
    ap.add_argument("--bb-overtime", action="store_true",
                    help="replay basketball overtime by the league's quarter and "
                    "the tie pull (audit A3 + C8; default: the --before day's rule)")
    ap.add_argument("--league-rate-rule", action="store_true",
                    help="replay with no all-league rate for a thin competition "
                    "(audit A2; default: the --before day's rule)")
    ap.add_argument("--league-season-restart", action="store_true",
                    help="replay with the league rate restarted after an "
                    "off-season gap (LEAGUE_SEASON_RESTART; default: the "
                    "--before day's rule)")
    ap.add_argument("--bb-pace", action="store_true",
                    help="replay basketball's centre as pace x efficiency from "
                    "the box scores (audit B7; default: the --before day's rule)")
    ap.add_argument("--bb-pace-level", action="store_true",
                    help="replay basketball's total scaled by the box-score pace, "
                    "the margin kept (audit B7b; default: the --before day's rule)")
    ap.add_argument("--hk-shots", choices=("replace", "blend"), default=None,
                    help="replay hockey's centre from shots x conversion "
                    "(audit B8; default: the --before day's rule)")
    ap.add_argument("--hk-empty-net", action="store_true",
                    help="replay hockey with the fitted empty-net probabilities "
                    "(audit B8; default: the --before day's rule)")
    ap.add_argument("--vb-set-length", action="store_true",
                    help="replay volleyball's set length from the history's table "
                    "(audit B9 / C10; default: the --before day's rule)")
    ap.add_argument("--vb-set-history", action="store_true",
                    help="score volleyball's set markets on the history's sets "
                    "(audit C9; default: the --before day's rule)")
    ap.add_argument("--cs2-team-rounds-race", action="store_true",
                    help="replay CS2 team rounds from the round race (audit B10; "
                    "default: the rule of the --before day)")
    ap.add_argument("--bb-period-market-lines", choices=("auto", "on", "off"),
                    default="auto",
                    help="basketball: the h1 / h2 / quarter totals, handicaps "
                    "and team totals on market-positioned lines too (study "
                    "2026-11-05; needs the market lines); auto = the --before "
                    "day's rule (epochs.BB_PERIOD_MARKET_LINES)")
    ap.add_argument("--market-lines", default=None, metavar="CACHE",
                    help="basketball: fit the total / handicap / team total "
                    "history on lines placed where the market stood (audit "
                    "A7; backfill_event_odds.py cache); hockey: the regulation "
                    "total only; default: the --before day's rule "
                    "(epochs.MARKET_POSITIONED_LINES), basketball only")
    ap.add_argument("--no-effective-n", dest="effective_n",
                    action="store_false",
                    help="read a bucket's Wilson bound and min_bucket on its "
                    "rows, not the Kish effective n = n / deff by game "
                    "(review 2026-10-27 F2; default: effective n)")
    ap.add_argument("--no-monotone", dest="monotone", action="store_false",
                    help="no pool-adjacent-violators pass over each key's "
                    "buckets (review 2026-10-27 F1; default: monotone)")
    ap.add_argument("--cs2-burn-in-days", type=int, default=CS2_BURN_IN_DAYS,
                    help="CS2: no fit row from the first N days of the "
                    "replayed Elo history (review 2026-10-27 F3; 0 = off)")
    ap.add_argument("--hk-late-in-mean", choices=("auto", "on", "off"),
                    default="auto",
                    help="hockey: the late goal inside the third period's "
                    "mean (review R3, epochs.HK_LATE_GOAL_IN_MEAN); auto = "
                    "the --before day's rule (settled days: their own)")
    ap.add_argument("--cs2-decider-posterior", choices=("auto", "on", "off"),
                    default="auto",
                    help="CS2: a decider map's p from the series Beta's "
                    "posterior (review R4, epochs.CS2_DECIDER_MAP_POSTERIOR); "
                    "auto = the --before day's rule")
    ap.add_argument("--fit-days", type=int, default=365)
    ap.add_argument("--sims", type=int, default=1000,
                    help=f"simulated games per forecast (pipeline: {N_SIMS})")
    ap.add_argument("--max-games", type=int, default=4000,
                    help="games scored in the fit window (evenly thinned)")
    ap.add_argument("--max-holdout-games", type=int, default=3000)
    ap.add_argument("--out", default=None,
                    help="default: config/" + scf.CALIBRATION_FILE)
    ap.add_argument("--rows-out", default=None,
                    help="directory for every row (JSONL) and the summary")
    ap.add_argument("--bb-nba-shape", choices=("auto", "on", "off"),
                    default="auto",
                    help="basketball: replay epochs.BB_NBA_SHAPE (an NBA game "
                    "with the NBA's own quarter shares and noise x1.1) in "
                    "the history and on every settled day; auto = as live on "
                    "--before's first build")
    ap.add_argument("--bb-freshness", choices=("auto", "on", "off"),
                    default="auto",
                    help="basketball: replay the noise by games played in the "
                    "last 120 days (epochs.BB_FRESHNESS_FROM_UTC); auto = as "
                    "live on --before's first build")
    ap.add_argument("--events-cache", default=None,
                    help="directory of <sport>.pkl score_model.load_events dumps")
    args = ap.parse_args()
    if args.tables:
        path = Path(args.out) if args.out else config_path(scf.CALIBRATION_FILE)
        print(tables_markdown(json.loads(path.read_text(encoding="utf-8"))))
        return 0
    if not args.sport or not args.before:
        ap.error("--sport and --before are required (or --tables)")
    config = SofaConfig.from_env()
    sports = list(scf.SPORT_KEYS) if args.sport == "all" else [args.sport]
    out_path = Path(args.out) if args.out else config_path(scf.CALIBRATION_FILE)
    doc: dict[str, Any] = (json.loads(out_path.read_text(encoding="utf-8"))
                           if out_path.exists() else {})
    doc.setdefault("sports", {})
    # the installed new-market curves are not refitted here (their own
    # scripts, install_new_market_curves.py): a refit keeps them
    prior = json.loads(json.dumps(doc))
    summary: dict[str, Any] = {}
    for sport in sports:
        t0 = time.monotonic()
        section, rows = fit_sport(sport, args.before, args, config.db_path,
                                  config.runs_dir)
        print(f"{sport}: {section['fitted_from']['rows']} in "
              f"{time.monotonic() - t0:.0f} s", file=sys.stderr, flush=True)
        carried = carry_sport_new_market_curves(section, sport, prior)
        if carried:
            print(f"{sport}: kept {len(carried)} new-market curves", file=sys.stderr)
        doc["sports"][sport] = section
        summary[sport] = {"admitted": section["admitted"],
                          "not_calibrated": section["not_calibrated"],
                          "rows": section["fitted_from"]["rows"]}
        if args.rows_out:
            out_dir = Path(args.rows_out)
            out_dir.mkdir(parents=True, exist_ok=True)
            for name, rs in rows.items():
                (out_dir / f"{sport}_{name}.jsonl").write_text(
                    "".join(json.dumps(r) + "\n" for r in rs), encoding="utf-8")
            (out_dir / f"{sport}_section.json").write_text(
                json.dumps(section, indent=1) + "\n", encoding="utf-8")
    doc.update({
        "_doc": DOC,
        "edges": scf.EDGES,
        "min_bucket": scf.MIN_BUCKET,
        "max_overstatement": scf.MAX_OVERSTATEMENT,
        "unfitted_constants": list(scf.UNFITTED_CONSTANTS),
        "fitted_from": {
            "before": args.before,
            "fitted_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "db_path": config.db_path,
            "sports": sorted(doc["sports"]),
            "never_mid_day": True,
        },
    })
    stamp_day = (datetime.strptime(args.before, "%Y-%m-%d")
                 - timedelta(days=1)).strftime("%Y-%m-%d")
    doc["fitted_from"]["max_history_date"] = stamp_day
    if not args.dry_run:
        write_atomic(out_path, json.dumps(doc, indent=1, sort_keys=False) + "\n")
    print(json.dumps({"stage": "FIT_SPORT_CONFIDENCE", "verdict": "OK",
                      "dry_run": args.dry_run, "output_path": str(out_path),
                      "sports": summary}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
