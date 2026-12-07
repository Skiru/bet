# Sofa runtime mechanics — for a read-only "Sofa Control" panel

Read-only research, 2026-12-07. Paths relative to /Users/mkoziol/projects/bet.
Nothing was modified. Ran only: `day_status.py --date 2026-12-06` (offline;
output in /private/tmp/claude-501/s/351946131607/scratchpad/day_status_1206.txt),
`curl http://127.0.0.1:8787/health` (local bridge server, no Sofascore),
`ps`, `crontab -l`, `sqlite3 -readonly PRAGMA journal_mode`.

---------------------------------------------------------------------------
## 1. run_pipeline.py

### Stages
`scripts/sofa/run_pipeline.py:118-126` DEFAULT_SEQUENCE (stage, label):

| # | stage | label | module (STAGE_MODULES :67-115) |
|---|---|---|---|
| 1 | BOARD | BOARD | scripts.sofa.run_board |
| 2 | RESOLVE | RESOLVE | scripts.sofa.run_resolve |
| 3 | OFFER | `OFFER (pre-sample: which markets have a price at all)` | scripts.sofa.run_offer |
| 4 | SAMPLES | SAMPLES | scripts.sofa.run_samples |
| 5 | OFFER | `OFFER (refresh: the price the bar is measured against)` | scripts.sofa.run_offer |
| 6 | SHEET | SHEET | scripts.sofa.run_sheet |
| 7 | COUPON | COUPON (06_coupon.json — NOT the coupon) | scripts.sofa.run_coupon |

Outside the sequence, `--only` accepts (STAGE_MODULES): SETTLE (run_settle), CS2
(run_cs2), CS2_SETTLE (settle_cs2), SHADOW (run_shadow), SHADOW_SETTLE
(settle_shadow), FIXTURE_CHECK (run_fixture_check), SPORT_IDENTITY
(run_sport_identity), SPORT_CONFIDENCE (run_sport_confidence), COUPON_ASSEMBLY
(build_coupon), STAKES_LISTINGS (refresh_stakes_listings).
NOT in run_pipeline: CONFIDENCE (`scripts/sofa/run_confidence.py` directly), PDF
(`build_coupon_pdf.py`), LATE_RESOLVE (`run_late_resolve.py`).

### How a stage runs — NOT a subprocess
`run_stage` (:144-175) does `importlib.import_module(...)`, swaps `sys.argv =
[module, "--date", date]` and calls `module.main()` **in the same Python
process**. Every stage gets only `--date` (no other args). SystemExit codes
are honoured (:155-157); an exception -> prints
`STAGE_EXCEPTION run_id=<id> stage=<S>: <Type>: <msg>` + traceback to stderr,
returns 2 (:158-172). Env: inherits caller's; sets `os.environ["SOFA_RUN_ID"]`
(:220-221; `--run-id` reuses, else uuid4 hex[:12]). Refuses `SOFA_NOW`
(exit 2, :182-185). (The *daily loops* and rebuild_day DO spawn subprocesses —
they call run_pipeline.py / stage scripts as separate processes.)

### Exit codes
Per stage: 0 OK, 1 PARTIAL, >=2 FAILED (:141). A FAILED stage makes later
ones SKIPPED unless `--continue-on-failure` (:240-260). Final: worst code ->
0/1/2 (:262-288). PARTIAL on RESOLVE/OFFER/SAMPLES is normal (12-06: RESOLVE
PARTIAL, both OFFERs PARTIAL).

### stderr/stdout lines run_pipeline itself prints
- `--- <label> ---` before each stage (:250)
- `<label>: <OK|PARTIAL|FAILED> (exit N)` after each (:258)
- `<label>: SKIPPED (upstream <label> FAILED; its artifact on disk is untouched - re-run from <STAGE>)` (:243-248)
- optional fixtures-incomplete marker line (:272-273)
- final `SOFA_SUMMARY: {"stage": "PIPELINE", "verdict", "run_id", "metrics": {"stages": [{stage,label,verdict}], "fixtures_incomplete": str|null}, "output_path"}` (:274-287)

### Options
`--date`, `--only <STAGE>` (any STAGE_MODULES key; unknown -> exit 2),
`--from-stage <STAGE>` (resume; must be in DEFAULT_SEQUENCE, first match, so
`--from-stage OFFER` starts at the pre-sample OFFER), `--stop-on-failure`
(no-op legacy), `--continue-on-failure`, `--run-id` (:186-213).
**No `--from` and no `--event-ids` in run_pipeline.** `--event-ids` exists on
the stage scripts called directly: `run_offer.py:106`, `run_samples.py:261`,
`run_sheet.py:4156`, `read_set.py:381`; used by `run_late_resolve.py:98`.
`run_offer.py` also has `--min-minutes-to-kickoff` (rebuild uses 20,
`rebuild_plan.py:69`).

### Logs
run_pipeline writes **no log file itself** — stdout/stderr only. The day's
logs are the caller's redirect (`.claude/commands/sofa-day.md:164,172`):
- `runs/sofa/<D>/pipeline_board.log`  (`--only BOARD > ... 2>&1`)
- `runs/sofa/<D>/pipeline_resolve.log` (`nohup ... --from-stage RESOLVE --run-id <id> > ... 2>&1 &`)
These logs carry **no timestamps** (see real 12-06 logs: 4 and 20 lines).
The run_id is recovered with `grep -o '"run_id": "[0-9a-f]*"' pipeline_board.log` (sofa-day.md:165).

### runs/sofa/run.log.jsonl (one row per HTTP request)
Written by `src/bet/sofa/client.py:238-272` (Sofascore) and
`src/bet/sofa/superbet.py:69-109` (Superbet), append under a threading lock.
Path = `$SOFA_RUNS_DIR/run.log.jsonl`. 141 MB, 555k rows, starts 2026-11-18
(older rows rotated away). `tail -2`:
```
{"ts_utc": "2026-12-07T09:05:01.191723Z", "run_id": "21d546e20569", "stage": "SHADOW", "method": "GET", "url": "https://production-superbet-offer-pl.freetls.fastly.net/v2/pl-PL/events/15659766", "status": 200, "elapsed_ms": 34, "cache_hit": false, "breaker_state": "CLOSED"}
```
Schema: ts_utc, run_id, stage, method, url, status (int|null = transport
failure), elapsed_ms, cache_hit (always false — cache hits are never logged:
0 rows with true), breaker_state (CLOSED|OPEN), optional headers (113 rows,
e.g. `{"retry-after":"0"}` on 403). `stage` comes from the contextvar set by
each run_*.py (`src/bet/sofa/stage.py:24-35`); "CLIENT" = undeclared.

### SOFA_SUMMARY
Format: one line `SOFA_SUMMARY: <json>` on stdout (prefix exactly
`"SOFA_SUMMARY: "`). Emitted by ~40 scripts (grep list: run_board:79,
run_resolve:480, run_offer:172/271, run_samples:507, run_sheet:4901,
run_coupon:353, run_pipeline:287, run_fixture_check:371, run_sport_identity:173,
run_sport_confidence:1064, run_shadow:398, run_cs2:207, run_late_resolve:71,
run_settle:1825, settle_shadow:1292-1336, settle_cs2, rebuild_day:189/193/251,
refresh_sport_history:83/106/131, refresh_stakes_listings:46, audit_variants:622,
fit_settleability:181, backfill_cs2:632, run_backfill:428, regrade_settled:1310,
resettle_sweep, report_market_coverage, …).
Common shape: `{"stage", "verdict", "metrics": {...}, "output_path"}`.
Variants: SHADOW/CS2 `{"stage", **result}` (verdict, breaker_open,
board_rows_not_reached, metrics per sport); SPORT_IDENTITY/SPORT_CONFIDENCE
`{"stage","verdict","sports":{<sport>:{events,identified,refused{}}},"aborted"?,"entity_map"}`;
SPORT_HISTORY flat fields; REBUILD `{"stage","date","run_id","epoch","notes","state","output_path","verdict","log","steps":[{step,verdict,exit}],"step_summaries"}` (+"plan" on DRY_RUN, +"refusal" on FAILED).
Verdicts seen in logs: OK 6486, PARTIAL 2360, NOTHING_TO_DO 55, FAILED 6,
SKIPPED 4, DRY_RUN 1.
Steps that print NO summary: ensure_bridge, CONFIDENCE (run_confidence),
COUPON_ASSEMBLY, PDF, AUDIT_COUPON (rebuild log says "no SOFA_SUMMARY").
Backfills print bare JSON lines (`{"run_id":...}` start, `{"final": true, "targets", "done", ...}` end).
Real examples (12-06):
```
SOFA_SUMMARY: {"stage": "BOARD", "verdict": "OK", "metrics": {"total_fixtures": 888, "football_fixtures": 710, "tennis_fixtures": 178, "elapsed_s": 0.42}, "output_path": "runs/sofa/2026-12-06/01_board.json"}
SOFA_SUMMARY: {"stage": "RESOLVE", "verdict": "PARTIAL", "metrics": {"input_board": 888, "breaker_open": false, "output_fixtures": 830, ..., "recall": 0.9381, "gaps": {"NO_MATCHING_EVENT": 55}, ...}, "output_path": ...}
SOFA_SUMMARY: {"stage": "OFFER", "verdict": "PARTIAL", "metrics": {"input_fixtures": 830, "skipped_kicked_off": 0, ..., "offers_written": 830, "empty_offers": 110, "fetch_errors": 0, "breaker_open": false, ...}}
SOFA_SUMMARY: {"stage": "SAMPLES", "verdict": "OK", "metrics": {"input_fixtures": 830, "output_samples": 830, ..., "readiness": {"BLOCKED": 128, "READY": 688, "PARTIAL": 14}, ...}}
SOFA_SUMMARY: {"stage": "SHEET", "verdict": "OK", "metrics": {"rows_generated": 132368, "epoch": "stats_only", ...}}
SOFA_SUMMARY: {"stage": "COUPON", "verdict": "OK", "metrics": {"selected": 2, "value_rows": 368, "dropped": 366, "drop_reasons": {...}}, "output_path": ".../06_coupon.json"}
SOFA_SUMMARY: {"stage": "PIPELINE", "verdict": "PARTIAL", "run_id": "3da19bfc7fea", "metrics": {"stages": [{"stage": "RESOLVE", "label": "RESOLVE", "verdict": "PARTIAL"}, ...], "fixtures_incomplete": null}, "output_path": "runs/sofa/2026-12-06"}
```

### Locks / guards in run_pipeline
None. No pid file, no lock, no "already running" check (grep fcntl/flock/pid
over run_pipeline.py: nothing). Only guard: SOFA_NOW refusal. Two concurrent
runs would both overwrite artifacts (atomic per-file only).

---------------------------------------------------------------------------
## 2. Progress

**Stage logs have no per-event lines.** pipeline_resolve.log for 12-06 is 20
lines: `--- X ---`, one SOFA_SUMMARY, `X: VERDICT (exit N)` per stage, plus
SAMPLES' single line `offer artifact covers 830 of 830 fixtures`
(run_samples.py:336). Per-item stderr lines exist only on errors:
`OFFER_FETCH_ERROR superbet=<id>: ...` (run_offer.py:242),
`FIXTURE_CHECK: <eid> UNVERIFIED (<reason>)` (run_fixture_check.py:274),
`COVERAGE_FLOOR <sport>: ...` (run_samples.py:430), `DB_COMMIT_BUSY attempt i/6`
(db.py:49), `UNMATCHED_VETO/READ: ...` (run_confidence.py:1398/1422).
LATE_RESOLVE prints `LATE_CANDIDATE <sport> <ISO> <A>·<B> superbet=<id>`,
`LATE_RESOLVED ...`, `LATE_STEP <name>: exit N` (run_late_resolve.py:158,220,255).

**Recommended progress source: run.log.jsonl filtered by run_id + stage.**
Run 3da19bfc7fea (12-06) measured:
| stage | requests | first..last (UTC) | URL patterns | progress proxy |
|---|---|---|---|---|
| BOARD | 1 | 08:03:06 | superbet `/v2/pl-PL/events/by-date` | trivial |
| RESOLVE | 4587 | 08:30:22..08:35:57 | 2741 `/team/N/events/last/N`, 831 `/event/N`, 771 `/team/N/events/next/N`, 244 `/search/all` | distinct `/api/v1/event/(\d+)$` ids ≈ output fixtures (831 vs 830) / board total (01_board.json len, 888) |
| OFFER x2 | 1666 (=2×833) | 08:35:57..08:41:45 | superbet `/v2/pl-PL/events/(\d+)` | **exact**: one GET per fixture per pass; denominator = len(02_fixtures.json) (minus kicked-off); split passes by `--- OFFER` marker time / reset when SAMPLES rows start |
| SAMPLES | 2078 | 08:37:03..08:40:35 | 967 team/last, 565 event/N/statistics, 344 incidents, 125 superbet, 47 shotmap, 30 lineups | weak: cache hits invisible; only "busy / req per minute" |
| SHEET/COUPON | ~0 | offline | — | none; show spinner + elapsed |
Regexes:
```
superbet event:  ^https://production-superbet-offer-pl\.freetls\.fastly\.net/v2/pl-PL/events/(\d+)$
sofa event:      ^https://api\.sofascore\.com/api/v1/event/(\d+)$
team listing:    /api/v1/team/(\d+)/events/(last|next)/(\d+)$
stage markers:   ^--- (.+) ---$      and   ^(.+): (OK|PARTIAL|FAILED|SKIPPED)\b
summary:         ^SOFA_SUMMARY: (\{.*\})$
rebuild steps:   ^\[(\d+)/(\d+)\] (\S+)(?: \.\.\. \((.*)\)|: (OK|PARTIAL|FAILED|SKIPPED)(?: \(exit (\d+)\))? ?(.*))$
loop step start: ^\[(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[^\]]*)\] \$ (.+)$      (same as day_status._STEP_TS :102)
loop failures:   ^STEP_(FAILED|KILLED|NOT_STARTED)\b | ^\[.*\] STOPPED
capture_closing: ^\{"ts_utc": "...", "closes_written": N\}  | {"pass_failed": ...} | {"loop_stopped": ...}
backfill:        bare JSON with "final": true, "targets", "done"; backfill_event_stats prints every 500 done (:606,:659)
```
Tail run.log.jsonl from its end (141 MB) — read new bytes by offset; never
reread whole.

**Artifacts do not grow during a stage**: every stage artifact is written once
at the end via `bet.sofa.atomic.write_atomic` (`src/bet/sofa/atomic.py:17-33`:
`<name>.<pid>.<tid>.tmp` then `os.replace`) — run_resolve:418, run_offer:202,
run_samples:415, run_sheet:4768, run_fixture_check:366. A `*.tmp` sibling
existing = stage writing right now. What does grow: `runs/sofa/run.log.jsonl`;
`data/sofa.db-wal` (cache writes); append-only jsonl: `runs/sofa/shadow/<sport>/<d>/snapshots.jsonl`,
`runs/sofa/cs2/<d>/snapshots.jsonl` (flock appends, cs2.py:1275-1294),
`runs/sofa/<d>/closing.jsonl`, `runs/sofa/<d>/printed/<ts>.json` (one per print),
`runs/sofa/paper/bb_handicap/prestart/<d>/<id>.json`. Artifact mtimes are the
only stage timestamps for SHEET/COUPON/CONFIDENCE.

---------------------------------------------------------------------------
## 3. rebuild_day.py + bet/sofa/rebuild_plan.py
(`rebuild_plan` is `src/bet/sofa/rebuild_plan.py`, 1252 lines; there is no scripts/sofa/rebuild_plan.py.)

- Args: `--date`, `--dry-run`, `--skip-audits` (rebuild_day.py:154-161). Refuses SOFA_NOW (exit 2, :150-153).
- Plan = `rp.observe(...)` + `rp.build_plan(...)` (:168-170), run_id `rebuild-<8hex>` (:167).
- Always prints to **stdout** (caller redirects to `runs/sofa/<d>/rebuild_bg.log`, sofa-rebuild.md:76, sofa-day.md:265):
  ```
  REBUILD 2026-12-06 epoch=stats_only sports_on_coupon=True runs_dir=/…/runs/sofa now=2026-12-06T09:32:23.539053+00:00
    note: OFFER fresh: oldest open price 18 min old <= 30 min
    plan  1. BRIDGE           LATE_RESOLVE asks Sofascore
              $ PYTHON scripts/sofa/ensure_bridge.py
    plan  2. LATE_RESOLVE     15 board entries with no fixture start ...
              $ PYTHON scripts/sofa/run_late_resolve.py --date 2026-12-06
    ...
  log: /…/runs/sofa/2026-12-06/rebuild_20261206T093223Z.log
  [1/10] BRIDGE ... (LATE_RESOLVE asks Sofascore)
  [1/10] BRIDGE: OK (exit 0) no SOFA_SUMMARY
  [2/10] LATE_RESOLVE: PARTIAL (exit 1) candidates=15 already_bridged=833 ...
      + SHEET: <reason>          (step inserted after FIXTURE_CHECK, :249)
      <STEP> FAILED but is soft: the rebuild goes on (PARTIAL)
  [k/N] X: SKIPPED (after Y FAILED)
  SOFA_SUMMARY: {"stage": "REBUILD", ...}
  ```
  (:172-179 plan, :207 log, :217-249 steps, :251 summary). `--dry-run` prints
  the plan + `SOFA_SUMMARY` with `"verdict":"DRY_RUN","plan":[{step,reason,argv,soft}]` and exits 0 (:192-198) — offline (observe reads files + DB read).
- Its own log `runs/sofa/<d>/rebuild_<YYYYMMDDTHHMMSSZ>.log` (:206) holds each step's full output under `===== <STEP>: <argv>` headers (:134); steps are `subprocess.Popen(..., stdout=PIPE, stderr=STDOUT)` (:136), env = os.environ + SOFA_RUNS_DIR, SOFA_RUN_ID, PYTHONPATH (:200-205). Lines starting REFUSED/STAGE_EXCEPTION are echoed to stdout (:143).
- Possible step names (rebuild_plan.py:837-1226): BRIDGE (ensure_bridge, soft), LATE_RESOLVE (soft), OFFER (run_offer.py --min-minutes-to-kickoff 20), SHADOW (run_shadow.py --horizon-h H, soft), CS2 (soft), SPORT_IDENTITY (soft), SAMPLES (run_samples.py --event-ids), SHEET (run_pipeline --only SHEET, or run_sheet.py --event-ids), COUPON (06; soft), FIXTURE_CHECK (soft), STAKES_LISTINGS, CONFIDENCE (run_confidence.py), SPORT_CONFIDENCE, COUPON_ASSEMBLY (build_coupon.py), PDF (build_coupon_pdf.py), AUDIT_VARIANTS, AUDIT_COUPON. `Step.soft` (:215-223): a soft FAILED -> PARTIAL, not stop.
- Refusals (exit 2, `REFUSED: …` on stderr + FAILED summary): no 02_fixtures.json, no 05_sheet.json, 04_offer.json missing with no open fixture (rebuild_plan.py:843-889).
- Exit: 0 OK / 1 PARTIAL / 2 FAILED (`overall` :119-128; SKIPPED counts 2).
- `--skip-audits`: drops AUDIT_VARIANTS / AUDIT_COUPON, adds note "AUDITS SKIPPED (--skip-audits)..." (rebuild_plan.py:1215-1224).
- **No lock / no "already running" guard** in rebuild_day or rebuild_plan (grep: nothing). Only per-file atomic writes (atomic.py says the tmp name is per pid/thread "a rebuild beside a loop"). Duration 10-42 min (sofa-rebuild.md:79).

---------------------------------------------------------------------------
## 4. day_status.py
`scripts/sofa/day_status.py` — offline, read-only (reads files, `ps -p` via
cs2_daily._command_of, DB `mode=ro`). Args: `--date` (required), `--clv-from`,
`--runs-dir`, `--now` (:716-724). **No --json.**
Output (:725-729): header `# day status <d> at <Z> (read-only, no network)`,
then per check `f"{status:<11} {name:<22} {detail}"`, optional CLV markdown
table, then blank line + `verdict: OK|WARN|BROKEN`. Exit = max rank: OK 0,
NOT_CHECKED 0, WARN 1, BROKEN 2 (:91-92, :749-751); a crash prints
`FAILED: …` to stderr, exit 2 (:754-758).
Parse regex: `^(OK|WARN|BROKEN|NOT_CHECKED)\s+(\S+)\s+(.*)$`.

Checks, in order (`checks()` :687-707):
| name | function | OK / WARN / BROKEN |
|---|---|---|
| offer | offer_check :168 | 04_offer.json fetched_at newest/oldest vs 45 min; WARN absent/no timestamps; BROKEN unreadable |
| sport:hockey/basketball/volleyball/cs2 | sport_checks :195 | newest snapshot in shadow/<s>/<d>/ or cs2/<d>/; WARN missing or older than 3 h while day live; BROKEN unreadable |
| loop:capture_closing | loop_checks :245 | pid file `runs/sofa/<d>/capture_closing.pid` + ps command check; WARN not running while printed legs still to close, or before build |
| loop:paper_capture | paper_capture_check :294 | `paper/bb_handicap/prestart/<d>/capture.pid`; WARN if needed and not running |
| loop:shadow_daily / loop:cs2_daily | loop_checks :277-292 | pid `runs/sofa/{shadow,cs2}/daily_<d>.pid` + ps; OK `pid N; last step …`; WARN if running but last `[ISO] $` step line > 1 h old (LOOP_LOG_MAX_AGE :100); OK `done` if `daily_<d>.done`; WARN not running, not done |
| bridge | bridge_check :319 | always NOT_CHECKED; shows last FIXTURE_CHECK |
| backfill | backfill_check :338 | WARN if a runs/sofa/backfill/*.log ends with a driver STOP in last 12 h |
| ledger | ledger_check :373 | BROKEN on MISMATCH>0 or unreadable; WARN D-1 not recorded |
| clv | clv_check :448 | BROKEN/WARN on missing closes; WARN not built |
| coupon | coupon_check :464 | BROKEN when 11_coupon older than sources/unreadable; WARN no PDF/absent |
| start | start_check :557 | WARN when >20% football started at first print (LATE_START_SHARE :541) |
| icloud | icloud_check :492 | WARN md5/size differs or missing; NOT_CHECKED scratch dir / not rendered |
| settleability | settleability_check :524 | OK own dated file; WARN older |
| line_evidence | line_evidence_check :506 | OK `fitted_from.before == date`; NOT_CHECKED if later; WARN earlier |
| fixtures | fixtures_check :588 | WARN UNVERIFIED in fixture_status.json, or no file |
| identity | identity_check :613 | WARN any BRIDGE_ABORTED or share below hockey .85 / basketball .75 / cs2 .45 / volleyball .25 (:604) with >=10 events |
| sport_history | history_check :661 | WARN <80% of D-1 pinned games finished in DB |
Real output saved: /private/tmp/claude-501/s/351946131607/scratchpad/day_status_1206.txt (exit 1, verdict WARN: clv + fixtures).

---------------------------------------------------------------------------
## 5. Loops, bridge

**Nothing scheduled by the OS**: `crontab -l` -> "no crontab"; ~/Library/LaunchAgents has nothing bet-related. All loops are `nohup … &` started by a session (/sofa-day) and then **self-chain** (D starts D+1 detached, `start_new_session=True`). (Memory: a "session cron 06:23" existed in a Claude session; it dies with the session.)

Live now (`ps`): bridge_server.py (pid 2660), Chrome with flags, cs2_daily --date 2026-12-07 --chain, capture_closing --date 2026-12-07 --loop, shadow_daily --date 2026-12-07 --chain, paper_bb_handicap --capture --date 2026-12-07 --loop.

| loop | start | pid file | done marker | log |
|---|---|---|---|---|
| shadow_daily.py --date D --chain | `nohup … >> runs/sofa/shadow/daily_<D>.log 2>&1 &` (commands.md:19); D+1 spawned when snapshots end (shadow_daily.py:166-180) | `runs/sofa/shadow/daily_<D>.pid` (:223-232, unlinked in finally :263) | `daily_<D>.done` `{"exit","at"}` (:264-267) | same log |
| cs2_daily.py --date D --chain | `nohup … >> runs/sofa/cs2/daily_<D>.log` (commands.md:20); D+1 at 23:30Z (cs2_daily.py:343-356) | `runs/sofa/cs2/daily_<D>.pid` (:62-64, :493-502, :533) | `daily_<D>.done` (:67-70) | same |
| capture_closing.py --date D --loop | started by either loop via `ensure_closing`/`ensure_loop` (cs2_daily.py:359-372, capture_closing.py:267-311) | `runs/sofa/<D>/capture_closing.pid` (:213, :231-233) | none (exits when last leg in window) | `runs/sofa/<D>/capture_closing.log` (JSON lines per 5-min pass) |
| paper_bb_handicap.py --capture --date D --loop | started by shadow_daily `ensure_paper_capture` (shadow_daily.py:136-144; paper_bb_handicap.py:540-565) | `runs/sofa/paper/bb_handicap/prestart/<D>/capture.pid` (:71, :676-683) | none | `…/prestart/<D>/capture.log` |
| cs2_watchdog.py (legacy, not running) | nohup by hand | — | — | `runs/sofa/cs2/watchdog.log`, lines `WATCHDOG <ISO> HEARTBEAT|RESTART_BRIDGE|RELAUNCH|RESETTLE|ALERT` |

**Liveness detection** (shared `cs2_daily.already_running` :187-218): read pid
file -> `os.kill(pid, 0)` -> `ps -p <pid> -o command=` must contain the script
name AND the date; stale pid file ≠ alive. day_status adds staleness from the
last `[ISO] $ <cmd>` step line in the loop log (> 1 h = WARN). No heartbeat
file. A second loop for the same date refuses (exit 2). SIGTERM/SIGINT write
`[ISO] STOPPED <name>: SIGTERM (pid N) - ended from outside, not a crash`
(`src/bet/sofa/loop_stop.py:24-41`); a log that just stops = SIGKILL / machine down.
Loop log line types: `[ISO] $ scripts/sofa/... args` (cs2_daily.py:109-112),
step's own output + SOFA_SUMMARY, `STEP_FAILED TIMEOUT after N s: …` (:139),
`STEP_KILLED by signal N` (:159), `STEP_NOT_STARTED` (:119), `STEP_FAILED <cmd>: <exc>` (:170),
`chained <D+1>: started pid N …`, `capture_closing <D>: already running (pid N)`.
Each step its own process group; timeout 6 h (`STEP_TIMEOUT_S` :88) kills the group.
Loop cadence: snapshot every 30 min, then ensure_bridge + SPORT_IDENTITY D and D+1 `--if-snapshot` (identity_steps :279-304); morning settles 05:00Z (cs2) / 05:15Z (shadow), retries every 30 min up to 4 h (:427-430).

**ensure_bridge.py**: exit 0 OK, 1 up but degraded (check_bridge WARN/FAIL),
2 could not bring up (Chrome without flags / port busy / server not answering)
(docstring :24-25, :195-248). Output lines prefixed `OK    `, `WARN  `,
`FAIL  `, `STOP  `, `INFO  `. Starts `bridge_server.py` detached logging to
`runs/sofa/bridge_server.log` (:155-170). It is NOT offline: check_bridge
asks Sofascore through the bridge (live events + a 4-request burst).
Cheap offline health: `GET http://127.0.0.1:8787/health` ->
`{"ok": true, "pending": 0, "in_flight": 0, "last_pull_age_s": 0.6}`
(bridge_server.py:158-168); `last_pull_age_s` > 30 s = stale tab (STALE_POLL_S
ensure_bridge.py:46); null = no tab ever polled.
launch_bridge_browser.py: opens N Chrome windows with
`--disable-background-timer-throttling` etc; refuses if Chrome running.

**Failure signatures** (counts over loop/day logs):
- `FAIL  Sofascore answered 403: {"error": {"code": 403, "reason": "challenge" }}` + `the tab's x-captcha is stale — reload sofascore.com` (47)
- `bridge HTTP 504: bridge timeout — is the sofascore.com …` (467)
- `STOP  Chrome is running without the bridge's anti-throttling flags` (119)
- SPORT_IDENTITY summary `"refused": {"BRIDGE_ABORTED": n}` and `"aborted": "HTTP 403"` (3224 mentions)
- run.log.jsonl: `"status": 403` (last on 2026-11-19), `"status": null` + `"breaker_state": "OPEN"` (e.g. 12-04: 68 CLOSED/34 OPEN null rows)
- summaries: `"breaker_open": true`, FIXTURE_CHECK `"provider_refused": true`, `CircuitOpenError("Circuit breaker is open")` (client.py:286)

---------------------------------------------------------------------------
## 6. Concurrency guards that exist
- pid-file + ps-command guards: shadow_daily, cs2_daily, capture_closing, paper capture (above).
- fcntl.flock:
  - `cs2.append_records` exclusive flock on the jsonl itself (cs2.py:1275-1294); readers LOCK_SH (sport_day.py:60).
  - `cs2.file_lock(path)` -> sidecar `<path>.lock` for settled.json RMW (cs2.py:1302-1317); used by settle_cs2.py:711/814/893, settle_shadow.py:956, settle_identity.py:578. Files: `runs/sofa/{cs2/<d>,shadow/<sport>/<d>}/settled.json.lock`.
  - `sport_day.dir_lock(dir)` -> `<dir>/.lock` (sport_day.py:89-99); used by record_results.py:408 -> `runs/sofa/ledger/.lock`. (`ledger/.sport_coupon.lock` is stale, Sep 30, no current writer.)
  - backfill_driver.py:502-507: `<log>.lock` with LOCK_NB -> "another driver holds … - exiting" exit 1.
- SQLite: `data/sofa.db` (63 GB) is in WAL mode (verified `PRAGMA journal_mode` = wal); `db.get_connection` timeout 30 s + `RetryingConnection.commit` 6 attempts with 5·n s backoff printing `DB_COMMIT_BUSY attempt i/6` (src/bet/sofa/db.py:24-66); `enable_wal` (:69-94). dossier uses `busy_timeout 60000` (dossier.py:112).
- Atomic artifact writes per pid/thread (atomic.py).
- NO lock on run_pipeline, rebuild_day, run_confidence, build_coupon, build_coupon_pdf, refresh_line_evidence, prepare_refit.
- "One heavy job" / memory watchdog: a **practice, not code** (memory note memory-oom-killed-bridge-2026-11-18: never more than one replay worker beside loops+bridge; kill above ~8 GB). Only artefact: `runs/sofa/backfill/stakes_2022_23.memwatch.log` ("KILL group 63244: max 7.6 GB, memory level 88%") from an ad-hoc watcher; no watchdog script in scripts/sofa (grep). cs2_watchdog.py is a loop relauncher, not memory.
- Operator rule from sofa-day.md:96-99: bridge part (refresh_sport_history, backfill_event_stats ×3, backfill_referees) must finish (`BRIDGE_PART_DONE` in `runs/sofa/<D>/line_evidence_bridge.log`) before RESOLVE — "two writers on the bridge and the DB".
- DB writers (scripts using SofaCache/get_connection/INSERT): run_resolve, run_samples, run_fixture_check, run_sport_identity, run_settle, run_late_resolve, settle_cs2, settle_shadow, refresh_sport_history, refresh_stakes_listings, refetch_provisional_stats, run_backfill, backfill_* (cs2, entity_map, event_extra, event_stats, football_lineups, listings, referees), index_listing_events, calibrate_from_cache, fit_constants, audit_cs2/audit_sample_bias/audit_day_deep and some measure_* (cache writes through the client). Tables: sofa_event_stats, sofa_event_extra, sofa_entity_events, sofa_event_detail (cache.py:146-523), sofa_settled_row, cs2_*, sofa_entity*…

---------------------------------------------------------------------------
## 7. iCloud, line evidence, settleability
- iCloud (`src/bet/sofa/icloud_sync.py`): dest `~/Library/Mobile Documents/com~apple~CloudDocs/Kupony/<DD.MM.YYYY>/KUPON_<d>.pdf` + `.html` (:31-33, :49-56); override env `SOFA_ICLOUD_KUPONY_DIR` (empty = off); only when runs dir is the real `runs/sofa` (:58-69, REAL_RUNS_DIR :30). Called by build_coupon_pdf.py:884 and build_coupon_html.py:44. Check: `differences()` (:105-125) compares size+md5; `.<name>.icloud` placeholder = evicted.
- Line evidence: `config/sofa_superbet_line_evidence.json` (line_evidence.py:63, resolved via `config_path`, SOFA_CONFIG_DIR override config.py:23). Freshness = `.fitted_from.before` (== day -> OK) and `.fitted_from.fitted_at_utc` (day_status.py:506-521). Now: before = 2026-12-07. Written by refresh_line_evidence.py (log `runs/sofa/<D>/refresh_line_evidence.log`, ends `EXIT N`).
- Settleability: `settleability.path_for(day)` (settleability.py:644-657) = latest `config/sofa_settleability.YYYY-MM-DD.json` with SETTLEABILITY_DAILY_DATE (2026-11-03, epochs.py:159) <= name <= day, else the base file. File keys: `_doc`, `fitted_from` {before, days, legs_judged, fitted_at_utc, …}, `refused`. OK when the file for the day itself exists (day_status.py:524-533).

---------------------------------------------------------------------------
## 8. Ledger
`runs/sofa/ledger/results.jsonl` (491 rows; written by record_results.py under dir_lock). One row per (date, variant). Variants: `official`, `removed:reads`, `measure:{cs2,basketball,hockey,volleyball}`, older `rule:*`, `sport:*`, `wariant`, `multi`, `official:pre_stats_only`.
- coupon rows (`official`, `removed:reads`) keys: builders, by_context (removed only), by_match {"sofa:<eid>": [units, n]}, by_reason (removed only), date, epoch, estimated_builders, outcomes, pending, refunded, sections {<sport>: totals}, settled_rows_in_db, singles, total, variant. Totals object: {positions, settled, won, lost, not_counted, units, roi}. `outcomes.MISMATCH` = graders disagree (day_status ledger_check :387).
- measure rows keys: by_family, by_shape, date, events {SETTLED, PENDING, NOT_ON_SOFASCORE…}, excluded, favourite_side {events, sides, mean_fair_p, hit, gap_pp, brier, roi, median_margin}, pending, players, retryable, variant.
- audit_ledger.py: groups non-measure rows by `f"{variant} [{epoch_group(row)}]"` (:430-441); `epoch_group` maps epoch + date thresholds to EPOCH_GROUPS labels (:148-155, :354-427; current group "od 12-05", "12-04 mieszany"…). Sport is not a grouping key in audit_ledger — per-sport numbers live in each row's `sections`. measure:* rows are a separate table. Args `--from --to [--variant]`; exit 0, or 2 when no ledger (:521-534). NB: CLAUDE.md says "exit 1 on MISMATCH" — audit_ledger.py has no MISMATCH logic; MISMATCH is reported by record_results.py:473-500 and day_status.
- "7c" = section `## 7c. KUPON Z PDF — to, co naprawdę poszło na typ` of `scripts/sofa/audit_settlement.py` (:1118), the coupon's real result; per sport and per rule epoch via `render_stats_only_split` (:330-380, groups by (sport, _leg_epoch) :310-314, measured sports graded by coupon_sports :384). 7i = read-removed legs (:416-421). Report written to `reports/sofa_audyt_rozliczenia_<d>.md` or `--out` (:1278-1280). Offline, no DB writes.
