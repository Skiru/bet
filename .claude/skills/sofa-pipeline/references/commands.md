# Command catalogue - sofa

Every command once, one comment each. Python runs as
`PYTHONPATH=src:. .venv/bin/python ...` (3.12; install with
`.venv/bin/python -m pip`). Exit codes: 0 OK, 1 PARTIAL, 2 FAILED; PARTIAL on
RESOLVE / OFFER / SAMPLES is the normal shape of a healthy run. Read this when
you need a command beyond those in `SKILL.md`.

## The day

```bash
.venv/bin/python scripts/sofa/ensure_bridge.py                                   # always first: brings the bridge up if down, then check_bridge
.venv/bin/python scripts/sofa/check_bridge.py                                    # the bridge grade alone
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d>        # the full day (DEFAULT_SEQUENCE)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d> --from-stage RESOLVE --run-id <id>   # resume a run from a stage
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d> --only SHEET --run-id <id>   # after a SHEET estimator change (a rebuild re-runs SHEET only on an old-rule sheet); ~10 min parsing when listings changed, ~30 s on a rebuild - do not kill a quiet SHEET
PYTHONPATH=src:. .venv/bin/python scripts/sofa/rebuild_day.py --date <d> [--dry-run] [--skip-audits] [--refresh-prices]   # THE rebuild: stale prices, SPORT_IDENTITY, SHEET if refused, FIXTURE_CHECK .. PDF, audits; a finished day refreshes nothing
PYTHONPATH=src:. .venv/bin/python scripts/sofa/day_status.py --date <d>         # one status report, no network; exit 0 / 1 WARN / 2 broken
PYTHONPATH=src:. nohup .venv/bin/python scripts/sofa/shadow_daily.py --date <d> --chain >> runs/sofa/shadow/daily_<d>.log 2>&1 &   # hockey / basketball / volleyball loop: snapshots + SPORT_IDENTITY for D and D+1, settles D, D-1, D-2
PYTHONPATH=src:. nohup .venv/bin/python scripts/sofa/cs2_daily.py --date <d> --chain >> runs/sofa/cs2/daily_<d>.log 2>&1 &   # the CS2 loop; a second loop for the date refuses
PYTHONPATH=src:. nohup .venv/bin/python scripts/sofa/capture_closing.py --date <d> --loop >> runs/sofa/<d>/capture_closing.log 2>&1 &   # closing prices -> closing.jsonl; normally started by the loops (capture_closing.ensure_loop), not by hand; stops after 12 failed passes; started before the build it waits for 11_coupon.json
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_boosts.py --date <d>         # Superbet boosts snapshot (not the coupon); exit 2 on an open breaker
PYTHONPATH=src:. .venv/bin/python scripts/sofa/read_set.py --date <d> [--buffer N] [--unread] [--split K] [--out-dir <dir>] [--event-ids ID,ID] [--dossier-dir <dir>] [--no-dossier] [--no-h2h] [--no-lineups] [--no-forecast] [--db-path <db>]   # C3's read set as compact per-sport files under runs/sofa/<d>/read_set/ (--split K: parts of <= K matches, every sport; the day's commands use 6); NOT offline: asks Sofascore (bridge) for h2h.json / lineups_prematch.json and writes each match's dossier (runs/sofa/<d>/dossier/) and the leg's `dossier` path - --no-h2h / --no-lineups / --no-dossier skip (all three: no request, nothing under runs/ but --out-dir); --event-ids: only those matches, every unlocked printed leg `required` (exit 1 when an id has none); --dossier-dir: dossiers there, never the day's (a scratch read / contract test); each leg's `forecast` (bet.sofa.leg_forecast, offline, display only; --no-dossier keeps it, --no-forecast skips)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/window_reads.py --date <d> --start-from 14:00 --start-to 17:00 [--top 20] [--dry-run]   # the window's (local time) best-value matches, all when fewer, appended to read_requests.json as whole-match requests (bet.sofa.window_reads; /sofa-analyze okno); exit 1 = none in the window
PYTHONPATH=src:. .venv/bin/python scripts/sofa/check_analyst_report.py --report <md> [--date <d>] [--read-set <file>]   # depth check of an analyst or verifier report (bet.sofa.report_check: Kontekst (web), dossier, sofa:<id> headings, KEEP reasons, sourced removals; a RYNEK WATCH against its dossier row when the run is known - --date, or the report inside runs/sofa/<d>/); exit 1 = rewrite; the PostToolUse hook (.claude/hooks/check_analyst_report.py) runs it on every report written
PYTHONPATH=src:. .venv/bin/python scripts/sofa/merge_reads.py --date <d> --report <md> [--report <md> ...] [--author analyst|verifier] [--dry-run] [--slip] [--read-set <file> ...]   # a report's json vetoes / reads into vetoes.json / reads.json (--slip: *_slip.json); exit 1 = merged with a fresh UNMATCHED_VETO (--read-set: UNMATCHED_READ / LEG_WITHOUT_READ); exit 2 = refused, nothing written - also a report with USUNIĘCIE BEZ FAKTU / RYNEK TYLKO WATCH / RYNEK BEZ TAGU / WETO BEZ FAKTU or a RYNEK WATCH its dossier row does not carry (RYNEK ZAKAZANY / BEZ LINII / BEZ DOSSIER / BEZ WIERSZA / PONIŻEJ PROGU / INNE LICZBY; the read set's `dossier` path first, else runs/sofa/<d>/dossier) (relaunch the analyst with the findings, next _r<n>)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/verify_legs.py --date <d> [--all] [--live [--limit-fixtures N]] [--out-dir <dir>]   # deterministic per-leg defect screen (sheet row, side, notes, own sample, clocks, sport identity, live price); --all = every printed leg; exit 1 = findings
```

Loops ended by a shutdown (SIGTERM / reboot) - safe at any time, starts only a begun, unfinished, dead loop:

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/ensure_loops.py [--dry-run]
```

`--refresh-prices` re-reads every open football / tennis price although the offer is inside its age limit.

## Single stages (rebuild_day.py runs them in order; by hand only to debug)

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_fixture_check.py --date <d>   # fresh starts / statuses -> fixture_status.json
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_confidence.py --date <d>      # CONFIDENCE -> 08_confidence.json
PYTHONPATH=src:. .venv/bin/python scripts/sofa/refresh_stakes_listings.py --date <d> [--dry-run]   # STAKES_LISTINGS (bridge): national group teams' last / next page 0 for the stakes flags; no open national fixture = 0 requests
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d> --only SHADOW   # hockey / basketball / volleyball snapshot
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d> --only CS2      # CS2 snapshot
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_sport_identity.py --date <d> [--sport hockey] [--if-snapshot]   # pin Sofascore ids; --if-snapshot: no snapshot = exit 0
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_sport_confidence.py --date <d>   # SPORT_CONFIDENCE -> 08_confidence_sports.json
PYTHONPATH=src:. .venv/bin/python scripts/sofa/build_coupon.py --date <d>        # COUPON_ASSEMBLY -> 11_coupon.json; exit 1 while 08_confidence_sports.json is absent
PYTHONPATH=src:. .venv/bin/python scripts/sofa/build_coupon_pdf.py --date <d>    # KUPON_<d>.pdf + .html
PYTHONPATH=src:. .venv/bin/python scripts/sofa/build_coupon_html.py --date <d>   # the HTML view alone (+ iCloud copy); a finished day keeps its results (13_results.json)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/build_analyses.py --date <d> [--dry-run]   # rebuild analyses.json (the match sections) from the day's reports; then build_coupon_html.py to show them
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_coupon.py --date <d>        # the old VALUE selector (06_coupon.json): structure, arithmetic, anti-selection
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_variants.py --date <d>      # 11_coupon.json: C1-C3, U1-U3
```

## Settle and record

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D-1> --only SHADOW_SETTLE   # settle the hockey / basketball / volleyball day
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D-1> --only CS2_SETTLE      # settle the CS2 day
PYTHONPATH=src:. .venv/bin/python scripts/sofa/settle_cs2.py --sweep-from <D-7> --sweep-to <D-2>   # CS2 re-settle sweep
PYTHONPATH=src:. .venv/bin/python scripts/sofa/settle_cs2.py --attach-series-only-model --sweep-from <d> --sweep-to <d> [--dry-run]   # offline, P12: model_p onto SETTLED series-only rows without one; refuses SWITCH_OFF; once 2026-10-24 before refresh_line_evidence.py
PYTHONPATH=src:. .venv/bin/python scripts/sofa/settle_shadow.py --date <D+1> --kickoff-before <D+1>T05:00:00Z   # D's late games (SPORT_LATE_WINDOW; the loops do it; settle_cs2.py alike)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/refresh_sport_history.py [--days 14] [--sport hockey|basketball|volleyball] [--dry-run] [--both-sides-only]   # bridge; the sports' finished games enter the history (run first by refresh_line_evidence.py); --both-sides-only offline: only the P9 last_side lists (every refresh writes them too)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/refresh_line_evidence.py --before <D> [--dry-run] [--skip-sport-rows] [--skip-history]   # every morning, bridge up first (step 0 refreshes the sports' history), after D-1 is recorded, before D's CONFIDENCE (sofa-day 1a: bridge part first, fits with --skip-history beside RESOLVE); ~15-20 min, the sport fits in parallel; a run without a failure then deletes old data/line_evidence/rows_before_<d> (kept: the 3 newest and every one a repository file names); exit 1 = a sport's row fit failed, earlier rows reused
PYTHONPATH=src:. .venv/bin/python scripts/sofa/resettle_sweep.py --from <D-14> --to <D-2> --include-day <D-5>   # every morning; statistic gaps close days later; no bridge = exit 1
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_settle_identity.py --from <d> --to <d> [--sport all]   # after D-1's settle; exit 1 on a finding
PYTHONPATH=src:. .venv/bin/python scripts/sofa/record_results.py --from <D-8> --to <D-1>   # the ledger; also marks each day's KUPON pdf / html (--no-mark: not); exit 1 = MISMATCH
PYTHONPATH=src:. .venv/bin/python scripts/sofa/mark_coupon_results.py --from <d> --to <d> [--force] [--no-render]   # 13_results.json + KUPON coloured by result; offline
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_ledger.py --from <d> --to <d> [--variant official]   # read the ledger by epoch group
PYTHONPATH=src:. .venv/bin/python scripts/sofa/regrade_settled.py --moved-void --dry-run   # then --apply; --players regrades props from the own squad; --cards-bench, --player-not-started; --extra-time [--from --to] grades rows SETTLE left EVENT_NOT_FINISHED after extra time (2026-12-04)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/repair_half_regrades.py   # dry run: regrade flips made off Sofascore's rewritten first half (2026-11-24); --apply writes the undo log, then record_results.py
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_shadow.py --from <d> --to <d> [--sport hockey]   # measured sports' settle audit
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_cs2.py --from <d> --to <d> [--history]   # CS2 audit
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_clv.py --from <d> --to <d>   # closing-line value
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_price_edge.py --forward cells|volleyball [--to <d>]   # the 2026-11-20 forward edge tests (data from 11-21); without --forward: the frozen run, --out-dir
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_boosts.py --from <d> --to <d>   # boosts audit
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_niches.py --from <d> --to <d> [--min-matches N]   # evidence, never a bet list
PYTHONPATH=src:. .venv/bin/python scripts/sofa/purge_entity_alias.py --dry-run   # a wrongly verified team alias; --list-suspects
PYTHONPATH=src:. .venv/bin/python scripts/sofa/backfill_entity_map.py [--dry-run] [--reteach]   # identity K1: entity map learns from every day on disk; --apply backs up sofa_entity first
PYTHONPATH=src:. .venv/bin/python scripts/sofa/report_entity_queue.py --date <d>   # identity K4: NEEDS_ALIAS queue -> runs/sofa/<d>/entity_queue.md; no network
```

## Refit (on a copy of the DB; install only with the operator's go)

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/prepare_refit.py --date <d> [--db-path <copy>] {backup [--db <path>]|rebuild-cache-rows [--dry-run|--confirm] [--without-db-backup] [--derived ...] [--no-tennis-rating]|fit|compare [--days <d> <d2>] [--with-sheet]|install --confirm|restore --confirm --backup <dir>}   # the refit driver; install runs tests/sofa and restores on failure
#   rebuild-cache-rows [--football-sample-window] [--tennis-games-decider]: replay epochs.FOOTBALL_SAMPLE_WINDOW / TENNIS_GAMES_DECIDER_FORMAT (flag keys football_sample_window / tennis_games_decider; install warns while a live switch's key is missing)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/calibrate_from_cache.py --db-path <copy> <replay flags> [--football-sample-window [CONFIG]] [--tennis-games-decider] [--sports football,tennis] [--markets m1,m2 --players skip] [--from <d> --to <d>] [--no-write]   # the cache replay; --markets / --sports write only those rows (a key-limited refit: delete those markets' cache-calibration rows first, the line set follows the centre)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/fit_confidence.py --classes-only   # only the by_class curves
PYTHONPATH=src:. .venv/bin/python scripts/sofa/fit_confidence.py --db-path <replay copy> --out <staged copy of the installed calibration> --line-curves-only   # only the per-line curves; every other key byte for byte
PYTHONPATH=src:. .venv/bin/python scripts/sofa/install_line_curves.py --staged <staged file> (--dry-run | --confirm) [--backup-dir config/backup_<d>_line_curves]   # installs only by_market_direction_line; backup, tests, restore on failure
PYTHONPATH=src:. .venv/bin/python scripts/sofa/fit_tennis_serve_curves.py --before <d> --out-dir data/refit_tennis_serve_<d> [--played-cache f.pkl]   # tennis serve curves, staged; NOT installed (model-state.md)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/fit_score_market_curves.py --out-dir data/refit_new_markets_<d> --football-rows <1x2/dnb fit rows.csv.gz> --tennis-rows <tennis_sets rows.csv>   # score-market slice curves + set_score_not, staged
PYTHONPATH=src:. .venv/bin/python scripts/sofa/install_new_market_curves.py --dir data/refit_new_markets_<d> --confirm   # install staged new-market curves (sport target: installed file + .next.json + every dated .next.<d>.json)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/fit_sport_confidence.py --sport {hockey|basketball|volleyball|cs2|all} --before <d> [--dry-run] [--rows-out <dir>] [--bb-freshness auto|on|off] [--bb-nba-shape auto|on|off]   # sport curves; --bb-nba-shape replays epochs.BB_NBA_SHAPE in the history and on every settled day (auto: the --before day's rule, as --bb-freshness; fitted_from.bb_nba_shape)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/fit_sport_confidence.py --sport all --before <d> --dry-run --rows-out <dir> --out <dir>/cal.json   # ~15 min a sport: the Superbet rows line evidence reads
PYTHONPATH=src:. .venv/bin/python scripts/sofa/fit_settleability.py --before <d> [--dated] [--dry-run] [--no-carry]   # config/sofa_settleability[.<d>].json; --dated is refresh_line_evidence step 3 (refuses a built day)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/fit_player_model.py --out <f> --db <copy> --player-team-from-side [--any-team] [--sport hockey|basketball] [--effective-from <d>]   # player constants; --any-team = P3 reader; --effective-from writes effective_from into --out (a staged sofa_player_model.next.<d>.json, player_model.params_path_for)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/fit_line_evidence.py --before <d> --sport-rows-dir <dir> [--dry-run]   # after every curve refit; without the dir no price-band cap for the sports
PYTHONPATH=src:. .venv/bin/python scripts/sofa/fit_count_dispersion.py --before <d> --cases <dir> [--write]   # without --write a dry run
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_calibration.py --from <d> --to <d> [--epoch stats_only] [--write-config --before <d>]   # PASS n >= 300 and abs gap <= 2 pp
PYTHONPATH=src:. .venv/bin/python scripts/sofa/find_women_competitions.py   # candidates for the women's class
PYTHONPATH=src:. .venv/bin/python scripts/sofa/find_friendly_competitions.py --out docs/sofa/evidence/friendly_candidates_<d>.json   # candidates; a person decides
```

## History backfill (bridge; short chunks, resumable)

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/backfill_listings.py --sport {football|tennis|hockey|basketball|volleyball} --days 730 --max-minutes 7   # listings history
# Opponents are queued only from pages cached before the sport's seed (runs/sofa/backfill/listings_seed.json): one hop at a time.
# The seed moves to a run's start when that run walks its whole queue (not cut by --limit / --max-minutes / the breaker),
# or at once when the queue at the recorded seed is empty (dry-run prints "seed_advanced", writes nothing). --seed-before overrides.
PYTHONPATH=src:. .venv/bin/python scripts/sofa/backfill_event_stats.py --sport {football|tennis} --days 365 [--board-days 7] --max-minutes 7   # event statistics (tennis never cut by the barren rule)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/backfill_event_stats.py --incidents-only --days 365 --max-minutes 8   # football /incidents for rows with statistics and no incidents (referee record, card points)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/backfill_football_lineups.py --days 365 --max-minutes 7   # football lineups
PYTHONPATH=src:. .venv/bin/python scripts/sofa/backfill_cs2.py --days 180       # CS2 history
PYTHONPATH=src:. .venv/bin/python scripts/sofa/backfill_event_extra.py --kind {shotmap|point_by_point|incidents} --sport {football|tennis|hockey|basketball|volleyball} --days 120 --max-minutes 7   # sofa_event_extra
```

A long backfill runs through the driver, never a shell loop (data only - it never rebuilds, refits or changes what prints):

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/backfill_driver.py --preset {listings|stats|night} --log runs/sofa/backfill/<name>.log [--yield-to-build] [--dry-run]
PYTHONPATH=src:. .venv/bin/python scripts/sofa/backfill_driver.py --plan <plan.json> --log <log>   # {"chunk_minutes": 7, "stages": [{"name", "args": ["scripts/sofa/backfill_*.py", ...], "left_key"?, "max_hops"?}]}
# Chunks of --chunk-minutes (7); a stage ends at 0 left, after --max-hops (2) seed hops (listings: the seed moves after every
# completed run; once the limit is reached a --dry-run plan is read before each chunk and the hop past it is never walked -
# "DONE (2 hops, N at the next hop, not walked)" names the real queue), after 3 chunks without progress, or SKIPPED after 3 crashes. Waits while rebuild / settle / record /
# line-evidence / regrade runs; --yield-to-build also while today's run_pipeline.py BOARD..SHEET runs.
# Circuit open: retry after 15 min; 3 in a row (a 403 "challenge" on 2026-10-22) -> probe the bridge (one live request)
# every --probe-every-min 15 for up to --recover-hours 6, resume on 200; only then "STOP:" and exit 2.
# <log>.lock refuses a second driver; --after-log <log> waits for "driver end" there; --start-at <stage> resumes.
# day_status.py WARNs `backfill` when a driver log's last start / STOP line is a STOP of the last 12 h.

## Measurement (read-only evidence, never a gate)

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_count_families.py        # distribution family per count market (flags: evidence doc)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_pooling.py               # pooling / per-market K / league effect
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_k_under_dispersion.py    # per-market K under the fitted dispersion
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_dependence_goals.py      # copulas, side correlations, goals model
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_tennis_calibration.py    # tennis rating scopes, calibration method
PYTHONPATH=src:. .venv/bin/python scripts/sofa/report_market_coverage.py --date <d> [--sports|--sports-only] [--sports-raw-dir <dir>] [--sports-out-dir <dir>]   # unread market names; --sports probes Superbet live
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_settleability.py --from <d> --to <d> [--with-fit] [--json-out f] [--md-out f]   # settleability cells
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_blocked_families.py [--from <d>] [--to <d>]   # blocked families
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_sport_identity.py --from <d> --to <d> [--sport hockey]   # sport identity rates
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_model_defects.py [--start <d>] [--end <d>]   # model defects
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_own_sample_gap.py --from <d> --to <d> [--sport football|tennis]   # model vs own sample
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_sample_composition.py [--start <d>] [--end <d>] --metrics goals_for corners_total   # sample composition
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_schedule_context.py [--start <d>] [--end <d>]   # schedule context flags
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_score_model.py --sport {hockey|basketball|volleyball} --date <d> [--date <d2>] [--rows-out f]   # score model on a day
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_score_history.py --sport <s> --start <d> --end <d> [--params '{...}']   # score model on the history
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_model_information.py --rows <rows.jsonl>   # information in the model's p
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_player_props.py --sport {basketball|hockey} [--date <d>] [--rows-out f]   # sport player props
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_devig.py --from <d> --to <d>   # devig methods
PYTHONPATH=src:. .venv/bin/python scripts/sofa/probe_lineup_availability.py --date <d> [--dry-run] [--summary]   # not yet run
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_league_rate_rule.py [--from <d>] [--to <d>] [--skip-football]   # audit A2 (T-A2-league-rate-refusals)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_bucket_design_effect.py --rows-dir <dir> --days <d>...   # audit A4 walk-forward
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_unit_strength.py [--from <d>] [--to <d>]   # audit A1
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_sport_derived.py --sport all --start <d> --end <d> [--max-games 4000] [--json-out f] [--md-out f]   # sport DC / volleyball sets keys walk-forward
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_settled_by_market.py --from <d> --to <d> [--p-min 0.70] [--min-n 20] [--md-out f] [--json-out f]   # every market x direction: hit, p, 1/odds, ROI; sports never pooled
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_team_identity.py [--from <d>] [--to <d>] [--sport all|football|...] [--md-out f] [--json-out f]   # identity K0 (T-IDENTITY-unexplained)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_day_anchor.py [--from <d>] [--to <d>] [--md-out f] [--json-out f]   # identity K2 precision
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_tournament_day.py --from <d> --to <d> [--precision-days 60] [--offline]   # identity K3; ASKS THE BRIDGE once per uncached (tournament, day)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_sport_incidents.py --sport {hockey|basketball} [--json-out f] [--md-out f]   # "1. gol" / race to X walk-forward
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_tennis_aces_opponent.py --cut 2026-01-01 [--played-cache f.pkl] [--md-out f]   # TENNIS_ACES_OPPONENT replay; ~25 min
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_line_curves.py --db data/refit_2026-10-17/sofa_replay.db [--md-out f] [--json-out f]   # per-line vs pooled curve (~3 min)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_read_value.py --from <d> --to <d> [--md-out f]   # do analyst / verifier reads improve the coupon: KEEP vs removed legs, match bootstrap
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_red_flags.py --from <d> --to <d> [--md-out f]   # red flags on printed legs; offline, ~20 s (T-RED-FLAG-SCRIPT)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_tennis_serve_market_line.py --from <d> --to <d> --staged data/refit_tennis_serve_2026-10-17 [--md-out f]   # T-TENNIS-SERVE-MARKET-LINE
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_audit1023_p1_conflict_cut.py --db-path <copy> [--from <d>] [--to <d>]   # coverage audit P1 (read-only; DB copy)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_audit1023_p2_recheck_cost.py [--from <d>] [--to <d>]   # coverage audit P2 (read-only; DB copy)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_audit1023_p3_any_team_football.py --db-path <copy> [--from <d>] [--to <d>]   # coverage audit P3 football (read-only; DB copy)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_audit1023_p3_player_any_team.py [--sport hockey|basketball] [--db <copy>]   # coverage audit P3 hockey / basketball (read-only; DB copy)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_audit1023_p4_query_anchor.py [--db-path <copy>] [--from <d>] [--to <d>]   # coverage audit P4 (read-only; DB copy)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_audit1023_p5_slug.py --db-path <copy> [--days N]   # coverage audit P5 (read-only; DB copy)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_audit1023_p6_offsides.py [--db-path <copy>]   # coverage audit P6 (read-only; DB copy)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_audit1023_p7_cs2_lineup_unrated.py --db-path <copy> [--before <d>]   # coverage audit P7 (read-only; DB copy)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_audit1023_p9_both_sides.py [--db-path <copy>] [--days N]   # coverage audit P9 (read-only; DB copy)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_audit1023_p13_golden_set.py [--db-path <copy>]   # coverage audit P13 (read-only; DB copy)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_audit1023_p14_tennis_rating.py --db-path <copy> --date <d>   # coverage audit P14 (read-only; DB copy)
```

## Paper test (pre-registered, no stake, nothing on the coupon)

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/paper_bb_handicap.py --date <D-1> --pending --report   # sofa-day 1c: basketball handicap, Superbet price x bet365 OPENING fair p (power) > 1 (bet.sofa.paper_bb_handicap, frozen 2026-10-31, T-PAPER-BB-HANDICAP-B365-OPEN); sport day window; from 10-31 bet365 = the newest pre-start capture only (no capture = excluded, `no_b365_prestart`), before it (backtest) asked once per SETTLED game after the game (look-ahead), cached runs/sofa/paper/bb_handicap/odds/<id>.json; writes <D>.json + ledger.json there only (forward from 2026-11-01 vs backtest, never pooled); --no-fetch cache only; --odds-cache DIR; --report alone = summary, no network; exit 0 / 1 pending or fetch gap / 2 failed. Judged once at n >= 300 (after-tax CI lower bound > 0), docs/sofa/evidence/paper_bb_handicap_preregistration_2026-10-31.md
PYTHONPATH=src:. .venv/bin/python scripts/sofa/paper_bb_handicap.py --capture --date <D> [--loop]   # the forward data: bet365 for D's pinned basketball games (sport_fixtures.json D, D+1) not started and starting within 3 h; --loop every 15 min until end(D), one per day (prestart/<D>/capture.pid, log capture.log); shadow_daily.py starts it (ensure_paper_capture); every capture kept in prestart/<D>/<id>.json, trimmed to Point spread / Full time / Game total, stamped at its answer; day_status loop:paper_capture WARNs when missing
```

## Chat slip to a target price (outside the pipeline; NOT read-only)

A slip build with `--read-set-dir` asks Sofascore through the bridge (h2h, pre-match lineups) and writes
dossiers (`--no-h2h` / `--no-lineups` / `--no-dossier` skip) - run `ensure_bridge.py`
first. Always pass `--md-out` so a staked slip can be traced.

```bash
mkdir -p runs/sofa/<d>/slips
PYTHONPATH=src:. .venv/bin/python scripts/sofa/build_slip.py --date <d> --target 4 [--safest] [--start-from 10:00 --start-to 12:00] [--slips N] [--competition "Champions League"] [--max-legs N] [--builders] [--reserve 1] [--new-matches] [--no-shaky] [--allow-no-sample] [--no-fresh-price] --read-set-dir runs/sofa/<d>/read_set_slip --md-out runs/sofa/<d>/slips/<HHMM>.md   # bet.sofa.slip_builder, the least-loss flow (operator 2026-10-31, docs/sofa/evidence/slip_flow_backtest_2026-10-31.md): exact knapsack over every leg, the fewest legs reaching the target, then the best chance among them; measured chance = min(confidence, 1/odds) for every leg of every sport; pool = legs with the match's own sample >= 8 (MIN_SAMPLE; --allow-no-sample admits a leg with none); refused reads drop out; --max-legs default 10 (MAX_LEGS, a ceiling - operator 2026-11-20, a 3+ leg slip lists each leg's measured cost); --safest = the highest measured chance at a leg price product >= the target (/kupon "pewny"); --new-matches leaves out every match of the day's earlier slips; --no-shaky refuses legs a read labels CHWIEJNA (operator's choice, not an edge); chosen legs re-asked and dropped when the price rose > 2% (PRICE_RISE_DROP) or left the offer (--no-fresh-price: offline, marked "nie dopytano"); --builders opt-in (measured -16.6% / -45.8% after tax); a target the limit cannot reach = first line "Na ~X trzeba N nóg ..." + the closest slip under it; overround < 0.08 legs win a near-tie (column "marża"); money line 0.88 x 0.960^n - 1 (REALISED_PER_LEG, TAX); loop: bet-slip-audit skill; exit 0 all requested slips found at the target / 1 fewer or only the closest under it / 2 no coupon or bad arguments (--any-family / --allow-rest / --no-refresh-record: accepted no-ops since 2026-10-31)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/build_slip.py --date <d> --check "<mecz>|<superbet_market>|<superbet_selection>" [--check ...] [--screen-odds 2.25] --md-out runs/sofa/<d>/slips/<HHMM>_check.md   # the operator's OWN Bet Builder from a screenshot (one match; more = error): each leg looked up in 11_coupon.json singles, then removed_by_reads, then 08_confidence*.json (a refused / removed leg prints its refusal or read reason); per leg measured chance vs 1/odds, the legs' joint k/n in both sides' games (a frequency, never a probability), the screen price's 1/kurs; no product of chances; no --target; read-only (writes only --md-out); exit 0 all legs found, 1 some leg not found, 2 failure
PYTHONPATH=src:. .venv/bin/python scripts/sofa/slip_experiment.py run|control|settle --date <d> --out-dir runs/sofa/<d>/slip_experiment [--plan docs/sofa/evidence/kupon_eksperyment_2026-11-01/plan.json --round N]   # the /kupon experiment (docs/sofa/evidence/kupon_eksperyment_2026-11-01.md): run = build_slip.py per plan config with --json-out (SlipRecord.v1) + the union read set per sport in chunks (r<N>/union/, one analyst each, merge_reads --slip --read-set <chunk>); control = a random slip of the same pool less the prompt's legs, each leg within 5/10/20% of the prompt leg's price; settle (next day, after record_results) = W/L/refund from 13_results.json, CLV from closing.jsonl, prompt vs control vs round 1 -> settled.json + rozliczenie.md; settle --out-dir runs/sofa/<d>/slips grades the operator's own /kupon slips (--json-out); exit 0 / 1 legs ungraded / 2 bad plan
```

## Gates before a commit

```bash
.venv/bin/python -m pytest tests/sofa -q                                          # offline tests
.venv/bin/python -m ruff check src/bet/sofa scripts/sofa                          # lint
.venv/bin/python -m mypy --strict --no-incremental src/bet/sofa scripts/sofa      # types; a stale cache gives false errors
PYTHONPATH=src:. .venv/bin/python scripts/sofa/check_test_registry.py             # test registry
```
