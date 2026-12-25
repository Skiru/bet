#!/usr/bin/env python3
"""Read the results ledger across days - per variant, never pooled.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_ledger.py \\
        --from 2026-09-19 --to 2026-09-30
    ... --variant official            # one variant

The reader of runs/sofa/ledger/results.jsonl (record_results.py writes it).
Every variant is its own table: the coupon (official, by epoch), the legs
removed by reads, and - on days up to the morning of 2026-10-05 - the
retired variants the ledger still holds; the measurements are a separate
table (price against outcome, two-way favourite side). Nothing here adds one
variant's units to another's. Offline. Exit 0, or 2 on a missing ledger.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
for _p in (str(_REPO), str(_REPO / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa.clv import MIN_CLUSTERS, cluster_ratio_interval  # noqa: E402
from bet.sofa.config import SofaConfig  # noqa: E402
from scripts.sofa.record_results import ledger_path  # noqa: E402


def load(runs_dir: str, start: str, end: str) -> list[dict[str, Any]]:
    path = ledger_path(runs_dir)
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return [r for r in rows if start <= r["date"] <= end]


def totals(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """One variant's days summed - positions graded at their own prices."""
    t: dict[str, Any] = {
        "days": len(rows),
        "positions": 0,
        "settled": 0,
        "won": 0,
        "lost": 0,
        "units": 0.0,
    }
    for r in rows:
        for k in ("positions", "settled", "won", "lost"):
            t[k] += int((r.get("total") or {}).get(k, 0))
        t["units"] += float((r.get("total") or {}).get("units", 0.0))
    t["units"] = round(t["units"], 4)
    t["roi"] = round(t["units"] / t["settled"], 4) if t["settled"] else None
    return t


# Bets for a 3% edge to show at 2 sigma when one bet's return has sd ~1
# (practitioner arithmetic, 2026-10-01 review): (2 / 0.03)^2.
BETS_FOR_3PCT = 4400


def match_clusters(
    rows: list[dict[str, Any]],
) -> dict[str, tuple[float, int]] | None:
    """{match: (units, settled)} over a variant's days, merged by match (a
    leg graded a day late is still its match). None when a day with settled
    positions carries no per-match record (written before 2026-10-01, or a
    rule replay, which records only its totals) - its positions cannot be
    clustered, and dropping them would bias the interval."""
    out: dict[str, tuple[float, int]] = {}
    for r in rows:
        settled = int((r.get("total") or {}).get("settled", 0) or 0)
        matches = r.get("by_match")
        if matches is None:
            if settled:
                return None
            continue
        for key, (units, count) in matches.items():
            u, c = out.get(key, (0.0, 0))
            out[key] = (u + float(units), c + int(count))
    return out


def roi_interval(rows: list[dict[str, Any]], seed: int = 7,
                 n: int = 2000) -> tuple[float, float] | None:
    """95% interval of ROI from resampling whole MATCHES - legs of one match
    share its game script, and a day is not the unit either: with two days
    the old by-day bootstrap could only return the two days' own ROIs.
    None without a per-match record, or under MIN_CLUSTERS matches."""
    clusters = match_clusters(rows)
    if clusters is None:
        return None
    return cluster_ratio_interval(clusters, seed, n)


def interval_text(rows: list[dict[str, Any]]) -> str:
    clusters = match_clusters(rows)
    if clusters is None:
        return "- (no per-match record)"
    ci = cluster_ratio_interval(clusters)
    if ci is None:
        return f"- (<{MIN_CLUSTERS} matches)"
    return f"[{ci[0]:+.1%}, {ci[1]:+.1%}]"


def estimated_text(rows: list[dict[str, Any]]) -> str:
    """Units of the builders graded at the haircut estimate (no screen
    price recorded) - audit_settlement 7c's "(szac.)". "?" counts the days
    whose record predates the field but had builders."""
    units = 0.0
    settled = unknown = 0
    for r in rows:
        est = r.get("estimated_builders")
        if est is None:
            if int((r.get("builders") or {}).get("positions", 0) or 0):
                unknown += 1
            continue
        units += float(est.get("units", 0.0))
        settled += int(est.get("settled", 0))
    text = "-" if not settled else f"{units:+.2f} in {settled}"
    if unknown:
        text += f" (+? on {unknown} unrecorded day{'s' if unknown > 1 else ''})"
    return text


# The comparability groups a variant's days fall in (plan 2026-10-05, K7):
# the rules changed on the morning of 10-05 (official dials) and again at the
# stats-only cutover (bet.sofa.epochs), and again with the refit installed
# 2026-10-08 23:42Z, effective 2026-10-09 00:00Z (COUNT_DISPERSION /
# PER_MARKET_K / TENNIS_SCOPED_TABLE): days from 10-09 are never summed with
# earlier ones; and again from 2026-10-12 00:00Z (football player legs print
# as singles - ONE_SIDED_SINGLES - from starts-only samples and curves,
# PLAYER_STARTS_ONLY, token name match); and again from 2026-10-14 00:00Z
# (audit 2026-10-13: measured-sport friendlies / thin competitions refused -
# LEAGUE_RATE_RULE - and a no-curve key's bucket design effect -
# BUCKET_DESIGN_EFFECT). 2026-10-13 itself is a mixed day: the football /
# tennis refit of the audit (curves on the A6 replay with B1 / B2 / B5 / B14 /
# C1, and the CS2 switches B10 / B12) was installed into it at an exact time,
# so its legs printed before stay locked under the old curves - its own
# group, added to neither neighbour. One table row per (variant, group),
# never summed across groups.
EPOCH_GROUPS = ("do 10-04", "10-05 rano", "stats_only", "od 10-09", "od 10-12",
                "10-13 mieszany", "10-14 mieszany", "od 10-15", "10-16 mieszany",
                "10-17 mieszany", "od 10-18", "10-18 mieszany", "od 10-19",
                "od 10-21", "10-21 mieszany", "od 10-22", "od 10-23", "od 10-24",
                "od 10-27", "od 10-28", "od 10-30", "10-30 mieszany", "od 10-31",
                "od 11-02", "od 11-03", "11-05 mieszany", "od 11-06",
                "11-06 mieszany", "od 11-07", "od 11-08",
                "11-09 mieszany", "od 11-10", "od 11-22", "od 12-02",
                "12-04 mieszany", "od 12-05", "12-08 mieszany", "od 12-09",
                "od 12-10", "12-25 mieszany", "od 12-26")
REFIT_EPOCH_FROM_DATE = "2026-10-09"
PLAYER_EPOCH_FROM_DATE = "2026-10-12"
REFIT_1013_MIXED_DATE = "2026-10-13"
AUDIT_EPOCH_FROM_DATE = "2026-10-14"
# The identity plan's switches (entity map, day anchors, tournament day, proven
# absence, player surnames) moved by the operator into 10-14 at 11:30Z: 10-14
# is mixed, and the days after it are their own epoch. "od 10-15" also starts
# the new-market curves (installed 2026-10-15 00:17Z, before 10-15's build)
# and the 1X2 / DNB and CS2 series-rounds switches (2026-10-15 00:00Z).
IDENTITY_1014_MIXED_DATE = "2026-10-14"
IDENTITY_EPOCH_FROM_DATE = "2026-10-15"
# The football refit carrying the league strength learnt in international club
# cups (epochs.FOOTBALL_CUP_STRENGTH_FROM_UTC 2026-10-16 00:00Z), installed
# after 2026-10-15 23:00Z and before 10-16's build - not a mixed day, but a
# refit install starts an epoch; BASKETBALL_DC_PAIR (2026-10-16 00:00Z) too.
# 10-16 itself is the mixed group below (the score markets moved into it).
CUP_STRENGTH_EPOCH_FROM_DATE = "2026-10-16"
# The football score markets and the tennis exact-score complements
# (epochs.FOOTBALL_SCORE_MARKETS / TENNIS_SET_COMPLEMENTS) moved by the
# operator into the built day 2026-10-16 at 07:46Z ("Włącz od teraz"): its
# legs printed before stay locked without them, so 10-16 is mixed - its own
# group, summed with neither "od 10-15" nor "od 10-17"; the days after it
# are the new epoch - which also starts epochs.PLAYER_SAMPLE_GATES
# (2026-10-17 00:00Z: a footballer's lineup-market leg without the sample-
# shape gates); moving either switch must move this boundary.
SCORE_MARKETS_1016_MIXED_DATE = "2026-10-16"
SCORE_MARKETS_EPOCH_FROM_DATE = "2026-10-17"
# The football supremacy stretches (epochs.FOOTBALL_GOALS_STRETCH /
# FOOTBALL_COUNT_STRETCH / FOOTBALL_PLAYER_STRETCH) and the football
# refit carrying them, moved by the operator into the built day
# 2026-10-17 at 13:37Z ("teraz rób wszystko i włączaj"): 10-17 is
# mixed - its own group, summed with neither "od 10-17" (which therefore
# holds no day) nor "od 10-18".
STRETCH_1017_MIXED_DATE = "2026-10-17"
STRETCH_EPOCH_FROM_DATE = "2026-10-18"
# The football history curves per line (epochs.LINE_CURVES_FROM_UTC),
# planned for 2026-10-19 00:00Z and moved by the operator into the built day
# 2026-10-18 at 12:48Z: 10-18 is mixed - its own group, summed with neither
# "od 10-18" (which therefore holds no day) nor "od 10-19".
LINE_CURVES_1018_MIXED_DATE = "2026-10-18"
LINE_CURVES_EPOCH_FROM_DATE = "2026-10-19"
# The CS2 player share (epochs.CS2_PLAYER_SHARE_FROM_UTC, 2026-10-21 00:00Z):
# 40-map share, per-stat shrinkage, headshots from the exposure.
CS2_PLAYER_SHARE_EPOCH_FROM_DATE = "2026-10-21"
# RESOLVE's reserve / youth retry (epochs.SQUAD_SEARCH_RETRY_FROM_UTC) was
# planned for 2026-10-22 00:00Z and moved by the operator into 10-21 09:20Z
# with ENTITY_MISS_PER_DAY (10-21 mixed); "od 10-22" is the first day with
# every switch of 10-21 on from its 00:00Z.
SQUAD_SEARCH_EPOCH_FROM_DATE = "2026-10-22"
# The late RESOLVE pass (epochs.LATE_RESOLVE_FROM_UTC), moved by the operator
# into the built day 2026-10-21 ("Włączaj od razu!"): fixtures RESOLVE missed
# in the morning reach that day's coupon after its first print, so 10-21 is
# mixed - its own group, summed with neither "od 10-21" (which therefore
# holds no day) nor "od 10-22".
LATE_RESOLVE_1021_MIXED_DATE = "2026-10-21"
# The measured sports' rolling day window (epochs.SPORT_LATE_WINDOW_FROM_UTC,
# 2026-10-23 00:00Z, operator 2026-10-22): from 10-23 a day's coupon holds its
# sport games up to D+1 05:00Z (the evening rebuild's), so the coupon's scope
# changes - a new epoch, not a mixed day (the switch is at the day's 00:00Z).
# The same group holds epochs.LEAGUE_SEASON_RESTART_FROM_UTC (2026-10-23
# 00:00Z): basketball's league rate restarts after an off-season, which moves
# basketball p and so what prints.
SPORT_LATE_WINDOW_EPOCH_FROM_DATE = "2026-10-23"
# No installed football / tennis curve fitted from our settled days alone
# (epochs.LIVE_ONLY_CURVE_REFUSED_FROM_UTC, 2026-10-24 00:00Z): the listed
# keys (config/sofa_live_only_curves.json) read as markets without a curve -
# a new epoch, not a mixed day (the switch is at the day's 00:00Z).
# The same group holds the hockey curve refitted 2026-10-23, read from
# 2026-10-24 00:00Z (config/sofa_sport_confidence_calibration.next.2026-10-24
# .json; docs/sofa/history/REFIT_HOKEJ_SIATKOWKA_2026-10-23.md).
# The coverage audit's P-switches (epochs, "Coverage audit 2026-10-23") also
# start 2026-10-24 00:00Z: same group (AUDYT_POKRYCIA_WDROZENIE_2026-10-23.md).
LIVE_ONLY_CURVE_EPOCH_FROM_DATE = "2026-10-24"
# The analyst audit (operator's go 2026-10-26): the read set narrows to 20
# matches (epochs.READ_SCOPE_FROM_UTC, 2026-10-27 00:00Z) and a read removal
# must name a dated fact or an artifact defect (report_check, contract) -
# fewer legs read and fewer removed, so what prints changes: a new epoch.
READ_SCOPE_EPOCH_FROM_DATE = "2026-10-27"
# The confidence review of 2026-10-27 (operator "popraw wszystkie błędy"):
# epochs.JOINT_FILLED_SIDE_CHAIN (R1) and TENNIS_SET_HANDICAP_NEIGHBOURS (R2)
# from 2026-10-28 00:00Z, and the basketball / CS2 curves made monotone
# (config/sofa_sport_confidence_calibration.next.2026-10-28.json) - p and
# confidence move on what prints: a new epoch.
CONFIDENCE_REVIEW_EPOCH_FROM_DATE = "2026-10-28"
# Results awarded at the table out of the football samples and rating
# (epochs.AWARDED_EXCLUDED_FROM_UTC, 2026-10-30 00:00Z; verification of
# 2026-10-29) - football p moves on what prints: a new epoch.
AWARDED_EXCLUDED_EPOCH_FROM_DATE = "2026-10-30"
# Line evidence's offset by d = curve - 1/odds (epochs.PRICE_GAP_OFFSET_FROM_UTC),
# moved by the operator into the built day 2026-10-30 at 08:45Z ("od
# dzisiaj"): its legs printed before stay locked on the key offset, so 10-30
# is mixed - its own group, summed with neither "od 10-30" (which therefore
# holds no day) nor "od 10-31".
PRICE_GAP_OFFSET_1030_MIXED_DATE = "2026-10-30"
PRICE_GAP_OFFSET_EPOCH_FROM_DATE = "2026-10-31"
# Reads on request (epochs.READS_ON_REQUEST_FROM_UTC, 2026-11-02 00:00Z,
# operator 11-02): /sofa-day prints without the analysts - fewer legs read
# and removed, so what prints changes: a new epoch (no read of 11-02 had
# been made when the operator moved it into the day, so not mixed).
READS_ON_REQUEST_EPOCH_FROM_DATE = "2026-11-02"
# The NOT_SETTLEABLE list refitted every morning (epochs.SETTLEABILITY_DAILY_
# DATE, 2026-11-03; it had stood on the 10-05 fit): 8 more (competition,
# family) cells refused on its first fit - what prints changes: a new epoch.
SETTLEABILITY_DAILY_EPOCH_FROM_DATE = "2026-11-03"
# Tennis games / sets total print from confidence 0.60
# (epochs.TENNIS_TOTALS_FLOOR_FROM_UTC, 2026-11-05 17:05Z - moved by the
# operator from 11-06 00:00Z, operator 11-05): more tennis legs print - a new
# epoch.
TENNIS_TOTALS_FLOOR_EPOCH_FROM_DATE = "2026-11-06"
# moved by the operator into the built day 2026-11-05 at 17:05Z: legs
# printed before stay locked, so 11-05 is mixed - its own group.
TENNIS_TOTALS_FLOOR_1105_MIXED_DATE = "2026-11-05"
# The tennis point model (epochs.TENNIS_POINT_MODEL_FROM_UTC, 2026-11-06
# 00:00Z, operator 11-05: per-set games and serve-count rows priced by the
# bottom-up point model, their own history curves) starts the same day: both
# switches would share the group "od 11-06" - but 11-06 became mixed (the
# switches the operator moved to 11-06 17:30Z, below), so "od 11-06" holds
# no day: 11-06 is "11-06 mieszany" and 11-07 on "od 11-07". So do the
# basketball period curves
# fitted on market-positioned lines (epochs.BB_PERIOD_MARKET_LINES_FROM_UTC,
# config/sofa_sport_confidence_calibration.next.2026-11-06.json: h1 / h2 /
# quarter totals, handicaps, team totals) - one group, separated by market
# family when audited.
# The football / tennis curves staged in
# config/sofa_confidence_calibration.next.json (effective_from 2026-11-06
# 17:30Z, moved by the operator from 11-07 00:00Z: the families of the
# 2026-11-05 replay refit that passed the frozen
# verdict, docs/sofa/evidence/refit_replay_2026-11-05.md) change what prints
# from 2026-11-07 - a new epoch (11-06 after 17:30Z: "11-06 mieszany").
# The football minute-by-minute simulator (epochs.FOOTBALL_SIM_FROM_UTC,
# 2026-11-07 00:00Z: HT/FT, half results and the other path markets priced
# by bet.sofa.football_sim, their own history curves; moved by the operator
# to 2026-11-06 17:30Z, so 11-06 is "11-06 mieszany") shares the group
# "od 11-07" (separated by market family when audited);
# so does its 0.60 floor for four of its keys (epochs.FOOTBALL_SIM_FLOOR,
# legs carry "floor_rule").
# So do the volleyball rally-point model (epochs.VB_POINT_MODEL_FROM_UTC:
# winner, points / set handicap, points / set-points totals, exact sets, set
# winner, points parity priced by bet.sofa.volleyball_point_model, their
# curves config/sofa_volleyball_point_curves.json, overlaid by the build
# clock) and the tennis per-set games handicap from the point model
# (epochs.TENNIS_HANDICAP_POINT_MODEL_FROM_UTC), both moved by the operator to
# 2026-11-06 17:30Z: their 11-06 legs are in "11-06 mieszany".
STAGED_REFIT_1107_EPOCH_FROM_DATE = "2026-11-07"
# The operator moved switches into the built day 2026-11-06 ("WŁĄCZ JAK
# NAJWIĘCEJ RZECZY OD DZISIAJ"): FOOTBALL_SIM and FOOTBALL_SIM_FLOOR from
# 17:30Z (and the other 11-07 switches the operator moves), and the staged
# football / tennis refit (config/sofa_confidence_calibration.next.json,
# effective_from 2026-11-06 17:30Z): 11-06 is mixed. The football season
# table per family (epochs.FOOTBALL_FORM_TABLE_FROM_UTC 2026-11-07 00:00Z,
# its curves in config/sofa_confidence_calibration.next.2026-11-07.json)
# shares "od 11-07" (separated by market family when audited).
SWITCHES_1106_MIXED_DATE = "2026-11-06"
# One leg per (match, event) (epochs.SAME_EVENT_DEDUP_FROM_UTC, 2026-11-08
# 00:00Z, audit 2026-11-07, operator "TAK!"): two market names of one
# outcome stop printing twice - fewer positions, each event counted once: a
# new epoch. scripts/sofa/measure_same_event.py shows the earlier days with
# one leg per event beside the official figures (a view, never the ledger).
SAME_EVENT_DEDUP_EPOCH_FROM_DATE = "2026-11-08"
# The schedule term (epochs.SCHEDULE_TERM_FROM_UTC, 2026-11-09 11:30Z, the
# pre-registered exam of 2026-11-09, docs/sofa/evidence/
# schedule_context_exam_log.md: football_result PASS): the 1X2 / DNB / DC /
# score / first goal / simulator path markets read the pure rating goals
# centres x exp(t) and their curves staged in
# config/sofa_confidence_calibration.next.2026-11-09.json and
# config/sofa_football_sim_curves.next.2026-11-09.json - a new epoch. Moved by
# the operator from 2026-11-10 00:00Z into the built day 2026-11-09 at 11:30Z:
# legs printed before stay locked, so 11-09 is mixed - its own group.
SCHEDULE_TERM_EPOCH_FROM_DATE = "2026-11-10"
SCHEDULE_TERM_1109_MIXED_DATE = "2026-11-09"
# The new Superbet markets of the plan docs/sofa/history/
# PLAN_NOWE_RYNKI_2026-11-20.md, one shared day (operator 2026-11-20): first
# volleyball's "1.Set/Mecz" (epochs.VB_SET1_MATCH_FROM_UTC 2026-11-22
# 00:00Z: priced by the rally model, its own history curves
# config/sofa_vb_set1_match_curves.json; legs carry vb_set1_match_rule);
# the plan's hockey and football markets join this group on the same day -
# more legs printed, a new epoch. 11-20 .. 11-21 stay "od 11-10" (no switch
# that changes what prints took effect on them).
NEW_MARKETS_EPOCH_FROM_DATE = "2026-11-22"
# epochs.READ_REMOVALS_ANNOTATE (2026-12-02 00:00Z, harness audit 12-01):
# only a defect read / veto removes a leg, a judgement read stays on the
# printed leg as `read_flag` - more legs print, a new epoch.
READ_ANNOTATE_EPOCH_FROM_DATE = "2026-12-02"
# The statistics-first run of 2026-12-04 (docs/sofa/history/
# PLAN_STATYSTYKA_2026-12-04.md; operator "włączyć już dzisiaj"): the football
# centre recipe for five team families (epochs.FOOTBALL_SAMPLE_WINDOW_FROM_UTC,
# config/sofa_football_sample_window.json; fouls_1h_total joins from 12-05,
# inside the new epoch) and the NBA period shape
# (epochs.BB_NBA_SHAPE_FROM_UTC) moved into the built day at an exact time -
# legs printed before stay locked, so 12-04 is mixed, its own group; from
# 12-05 a new epoch, which also opens TENNIS_ITF_DECIDER and
# TENNIS_GAMES_DECIDER_FORMAT (12-05 00:00Z). (NBA player form, 12-04
# 14:45Z, prints no leg.)
STATS_FIRST_1204_MIXED_DATE = "2026-12-04"
STATS_FIRST_EPOCH_FROM_DATE = "2026-12-05"
# epochs.PRICE_GAP_SHRINK_K_800_FROM_UTC (2026-12-08 00:00Z, measurement
# docs/sofa/history/POMIAR_OFFSET_GAP_K_2026-12-07.md): the line-evidence gap
# offset shrinks a key toward its sport with K 800 instead of 200 - legs of
# football / tennis / hockey enter and leave, a new epoch.
# The same day: basketball joins the gap-bucket offset and basketball /
# volleyball / CS2 read their offset only on lines with a curve >= 0.70
# (epochs.BB_PRICE_GAP_OFFSET_FROM_UTC, LINE_EVIDENCE_OFFSET_SCOPE_FROM_UTC,
# docs/sofa/history/POMIAR_LINE_EVIDENCE_SPORTY_2026-12-07.md) - one group.
# Also from 12-08 00:00Z: epochs.PLAYER_CENTRE_SHRINK (player_tackles_for
# centred on the shrunk mean, key-limited curves in .next.2026-12-08.json,
# docs/sofa/history/REFIT_ZAWODNICY_2026-12-07.md) - the same group.
PRICE_GAP_K800_EPOCH_FROM_DATE = "2026-12-08"
# The stat-market audit of 2026-12-08 (operator go ~14:45Z, "włącz je od
# dzisiaj"): epochs.TEAM_SHAPE_GATES (THIN_SAMPLE_FOR_BUILDER lifted for five
# football team markets from 15:00Z, docs/sofa/evidence/
# stat_refusals_audit_2026-12-08.md; LINE_BEYOND_SAMPLE / MODE_LOSES for 19
# football / tennis keys and epochs.EXTRA_TIME_SAMPLES from 15:20Z,
# shape_gates_team_2026-12-08.md) moved into the built day - legs printed
# before stay locked, so 12-08 is mixed, its own group (K800's first day
# with it); from 12-09 a new epoch.
STAT_AUDIT_1208_MIXED_DATE = "2026-12-08"
STAT_AUDIT_EPOCH_FROM_DATE = "2026-12-09"
# epochs.DERIVED_MARGINAL_CENTRES_V2 (2026-12-10 00:00Z, track A H2,
# docs/sofa/history/TOR_A_H2_PRZELACZNIK_2026-12-09.md): the football shots /
# fouls / offsides joints read the sides' marginal centres, with their
# key-limited curves in .next.2026-12-10.json - a new epoch.
JOINT_CENTRES_V2_EPOCH_FROM_DATE = "2026-12-10"
# epochs.FOOTBALL_CORNER_COMBOS / TENNIS_AFTER_GAMES (2026-12-25 12:30Z, into
# the built day on the operator's order, docs/sofa/history/
# RAPORT_RYNKI_NIEODCZYTANE_2026-12-25.md): Superbet's goals-and-corners
# statements and the tennis lead after N games join the coupon with their own
# curves - 12-25 is mixed (the legs printed before stay locked), from 12-26 a
# new epoch. The other markets' numbers do not move.
STATEMENTS_1225_MIXED_DATE = "2026-12-25"
STATEMENTS_EPOCH_FROM_DATE = "2026-12-26"


def epoch_group(row: dict[str, Any]) -> str:
    if row.get("epoch") == "stats_only":
        if str(row.get("date", "")) >= STATEMENTS_EPOCH_FROM_DATE:
            return "od 12-26"
        if str(row.get("date", "")) == STATEMENTS_1225_MIXED_DATE:
            return "12-25 mieszany"
        if str(row.get("date", "")) >= JOINT_CENTRES_V2_EPOCH_FROM_DATE:
            return "od 12-10"
        if str(row.get("date", "")) >= STAT_AUDIT_EPOCH_FROM_DATE:
            return "od 12-09"
        if str(row.get("date", "")) == STAT_AUDIT_1208_MIXED_DATE:
            return "12-08 mieszany"
        if str(row.get("date", "")) >= STATS_FIRST_EPOCH_FROM_DATE:
            return "od 12-05"
        if str(row.get("date", "")) == STATS_FIRST_1204_MIXED_DATE:
            return "12-04 mieszany"
        if str(row.get("date", "")) >= READ_ANNOTATE_EPOCH_FROM_DATE:
            return "od 12-02"
        if str(row.get("date", "")) >= NEW_MARKETS_EPOCH_FROM_DATE:
            return "od 11-22"
        if str(row.get("date", "")) >= SCHEDULE_TERM_EPOCH_FROM_DATE:
            return "od 11-10"
        if str(row.get("date", "")) == SCHEDULE_TERM_1109_MIXED_DATE:
            return "11-09 mieszany"
        if str(row.get("date", "")) >= SAME_EVENT_DEDUP_EPOCH_FROM_DATE:
            return "od 11-08"
        if str(row.get("date", "")) >= STAGED_REFIT_1107_EPOCH_FROM_DATE:
            return "od 11-07"
        if str(row.get("date", "")) == SWITCHES_1106_MIXED_DATE:
            return "11-06 mieszany"
        if str(row.get("date", "")) >= TENNIS_TOTALS_FLOOR_EPOCH_FROM_DATE:
            return "od 11-06"
        if str(row.get("date", "")) == TENNIS_TOTALS_FLOOR_1105_MIXED_DATE:
            return "11-05 mieszany"
        if str(row.get("date", "")) >= SETTLEABILITY_DAILY_EPOCH_FROM_DATE:
            return "od 11-03"
        if str(row.get("date", "")) >= READS_ON_REQUEST_EPOCH_FROM_DATE:
            return "od 11-02"
        if str(row.get("date", "")) >= PRICE_GAP_OFFSET_EPOCH_FROM_DATE:
            return "od 10-31"
        if str(row.get("date", "")) == PRICE_GAP_OFFSET_1030_MIXED_DATE:
            return "10-30 mieszany"
        if str(row.get("date", "")) >= AWARDED_EXCLUDED_EPOCH_FROM_DATE:
            return "od 10-30"
        if str(row.get("date", "")) >= CONFIDENCE_REVIEW_EPOCH_FROM_DATE:
            return "od 10-28"
        if str(row.get("date", "")) >= READ_SCOPE_EPOCH_FROM_DATE:
            return "od 10-27"
        if str(row.get("date", "")) >= LIVE_ONLY_CURVE_EPOCH_FROM_DATE:
            return "od 10-24"
        if str(row.get("date", "")) >= SPORT_LATE_WINDOW_EPOCH_FROM_DATE:
            return "od 10-23"
        if str(row.get("date", "")) >= SQUAD_SEARCH_EPOCH_FROM_DATE:
            return "od 10-22"
        if str(row.get("date", "")) == LATE_RESOLVE_1021_MIXED_DATE:
            return "10-21 mieszany"
        if str(row.get("date", "")) >= CS2_PLAYER_SHARE_EPOCH_FROM_DATE:
            return "od 10-21"
        if str(row.get("date", "")) >= LINE_CURVES_EPOCH_FROM_DATE:
            return "od 10-19"
        if str(row.get("date", "")) == LINE_CURVES_1018_MIXED_DATE:
            return "10-18 mieszany"
        if str(row.get("date", "")) >= STRETCH_EPOCH_FROM_DATE:
            return "od 10-18"
        if str(row.get("date", "")) == STRETCH_1017_MIXED_DATE:
            return "10-17 mieszany"
        if str(row.get("date", "")) >= SCORE_MARKETS_EPOCH_FROM_DATE:
            return "od 10-17"
        if str(row.get("date", "")) == SCORE_MARKETS_1016_MIXED_DATE:
            return "10-16 mieszany"
        if str(row.get("date", "")) >= IDENTITY_EPOCH_FROM_DATE:
            return "od 10-15"
        if str(row.get("date", "")) == IDENTITY_1014_MIXED_DATE:
            return "10-14 mieszany"
        if str(row.get("date", "")) == REFIT_1013_MIXED_DATE:
            return "10-13 mieszany"
        if str(row.get("date", "")) >= PLAYER_EPOCH_FROM_DATE:
            return "od 10-12"
        if str(row.get("date", "")) >= REFIT_EPOCH_FROM_DATE:
            return "od 10-09"
        return "stats_only"
    if str(row.get("date", "")) < "2026-10-05":
        return "do 10-04"
    return "10-05 rano"


def render(rows: list[dict[str, Any]], variant: str | None) -> list[str]:
    out: list[str] = []
    by_variant: dict[str, list[dict[str, Any]]] = {}
    grouped: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_variant.setdefault(r["variant"], []).append(r)
        if not str(r["variant"]).startswith("measure:"):
            grouped.setdefault(f"{r['variant']} [{epoch_group(r)}]", []).append(r)
    bets = sorted(
        grouped,
        key=lambda k: (k.rsplit(" [", 1)[0],
                       EPOCH_GROUPS.index(k.rsplit(" [", 1)[1].rstrip("]"))),
    )
    out += [
        "| variant | days | positions | settled | won | lost | units "
        "| of which estimated builders | ROI | ROI 95% (by match) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for v in bets:
        if variant and v.rsplit(" [", 1)[0] != variant:
            continue
        t = totals(grouped[v])
        roi = "-" if t["roi"] is None else f"{t['roi']:+.1%}"
        out.append(
            f"| {v} | {t['days']} | {t['positions']} | {t['settled']} | "
            f"{t['won']} | {t['lost']} | {t['units']:+.2f} | "
            f"{estimated_text(grouped[v])} | {roi} | "
            f"{interval_text(grouped[v])} |"
        )
    out += ["", f"Each variant is split by rule epoch ({' / '.join(EPOCH_GROUPS)}): "
            "the coupon before and after each cutover is not one experiment, "
            "so the groups are never added."]
    out += ["", f"A 3% edge needs ~{BETS_FOR_3PCT} settled positions to show at "
            "2 sigma; a ROI over a few dozen is noise until its interval says "
            "otherwise. CLV (audit_clv.py) answers sooner. An estimated builder "
            "is graded "
            "at odds_if_product x the haircut (no screen price recorded) - "
            "its units are not a price Superbet printed."]
    if variant and variant in by_variant:
        fams: dict[str, dict[str, float]] = {}
        for r in by_variant[variant]:
            for fam, f in (r.get("by_family") or {}).items():
                if not f:
                    continue
                acc = fams.setdefault(fam, {"settled": 0, "won": 0, "units": 0.0})
                acc["settled"] += int(f.get("settled", f.get("n", 0)) or 0)
                acc["won"] += int(f.get("won", f.get("wins", 0)) or 0)
                if "units" in f:
                    acc["units"] += float(f["units"])
                elif "roi" in f and f.get("n"):
                    acc["units"] += float(f["roi"]) * int(f["n"])
        if fams:
            out += [
                "",
                f"## {variant} by family",
                "",
                "| family | settled | won | units | ROI |",
                "|---|---|---|---|---|",
            ]
            for fam, a in sorted(fams.items(), key=lambda kv: -kv[1]["settled"]):
                roi = f"{a['units'] / a['settled']:+.1%}" if a["settled"] else "-"
                out.append(
                    f"| {fam} | {int(a['settled'])} | {int(a['won'])} | "
                    f"{a['units']:+.2f} | {roi} |"
                )
    measures = sorted(v for v in by_variant if v.startswith("measure:"))
    if measures and not variant:
        out += [
            "",
            "| measurement | days | sides | mean fair p | hit | gap pp |",
            "|---|---|---|---|---|---|",
        ]
        for v in measures:
            sides = hit_w = fair_w = 0.0
            days = 0
            for r in by_variant[v]:
                f = r.get("favourite_side") or {}
                n = float(f.get("sides", 0) or 0)
                if n:
                    days += 1
                    sides += n
                    hit_w += n * float(f["hit"])
                    fair_w += n * float(f["mean_fair_p"])
            if sides:
                out.append(
                    f"| {v} | {days} | {int(sides)} | {fair_w / sides:.3f} | "
                    f"{hit_w / sides:.3f} | {100 * (hit_w - fair_w) / sides:+.1f} |"
                )
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--from", dest="start", required=True)
    parser.add_argument("--to", dest="end", required=True)
    parser.add_argument("--variant")
    args = parser.parse_args()
    runs_dir = SofaConfig.from_env().runs_dir
    if not ledger_path(runs_dir).exists():
        print(f"no ledger at {ledger_path(runs_dir)} - run record_results.py first")
        return 2
    rows = load(runs_dir, args.start, args.end)
    print(f"# Ledger {args.start}..{args.end} (each variant alone; never pooled)\n")
    print("\n".join(render(rows, args.variant)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
