---
description: "Run one sofa betting day end to end - settle and record D-1 (sofa-settler), refresh the line evidence, build the one coupon of every sport (11_coupon.json -> KUPON_<D>.pdf), print, verify (sofa-verifier), report; analyst reads are on request (/sofa-analyze, /kupon). The only day procedure; sofa-runner follows this file."
argument-hint: "dzisiaj | wczoraj | YYYY-MM-DD"
---

Run one betting day, from nothing to a verified PDF coupon, unattended. Skip a step only
when the operator asked for a bare run, and name the skip in the report.

**Start before the football** (operator 2026-11-29: a 12:31Z start lost 13,987 legs -
73% of the day's football had started at the first print, Everton - Liverpool among
them). Start by ~05:30-06:30Z, never after 09:00Z on a full day; `day_status.py` `start`
WARNs when more than 20% of the day's football fixtures had started at the first print
(or by now, nothing printed), and at 08:00Z on a day not built at all. A late day says so
in its report (the share lost).

`$ARGUMENTS`: `dzisiaj`/`today`, `wczoraj`/`yesterday` or `YYYY-MM-DD`; empty = today
(`date -u +%F`). The betting day is UTC. `<D>` = the date, `<D-1>` the day before.

**The coupon** is `runs/sofa/<D>/KUPON_<D>.pdf`, rendered from `11_coupon.json`;
`12_printed.json` is the print record the next rebuild locks started legs from.
`06_coupon.json` and `08_confidence.json` are inputs, never the coupon.

**Stages** (order: `DEFAULT_SEQUENCE` in `scripts/sofa/run_pipeline.py`):

```
BOARD → RESOLVE → OFFER → SAMPLES → OFFER → SHEET → COUPON
                                          ↘ CONFIDENCE ─────────────┐
   SHADOW / CS2 → SPORT_IDENTITY → SPORT_CONFIDENCE ────────────────┤
                                   COUPON_ASSEMBLY (11_coupon.json) → PDF
   in a rebuild, before CONFIDENCE: FIXTURE_CHECK
   in a live rebuild, first:        LATE_RESOLVE (new fixtures only → OFFER/SAMPLES/SHEET --event-ids)
   in a rebuild, on a sample switch: SAMPLES/SHEET --event-ids for open fixtures (rebuild_plan 1c)
   deliberately separate:           SETTLE → FIT
```

Exit codes: 0 OK, 1 PARTIAL (normal on RESOLVE / OFFER / SAMPLES), 2 FAILED.
Python: `PYTHONPATH=src:. .venv/bin/python`.

## 0. Bridge

```bash
.venv/bin/python scripts/sofa/ensure_bridge.py
```

- Exit 0: up; still read the poll-age line (WARN exits 0). The burst-probe line is INFO;
  only `WARN ... burst probes FAILED` is a fault.
- Exit 1: degraded (a dead tab, or a Chrome without the anti-throttling flags at ~1 req/s).
  Read its lines: a dead tab stops the day (below); otherwise go on and name the degraded
  bridge in STATUS.
- Exit 2: it could not - usually Chrome is open without the flags. The operator quits it
  (Cmd+Q), then you re-run. Never quit or kill the operator's Chrome yourself.
- A dead tab = nothing that asks Sofascore can run: stop and tell the operator.
- Leave `SOFA_TARGET_RPS` (20) and `SOFA_MAX_CONCURRENCY` (5 = the window count) at their
  defaults; never lower `MIN_INTERVAL_MS`.

**Run order of steps 1-2** (the sections below are not in run order): settler (1) with
BOARD beside it (main session; a subagent such as `sofa-runner` runs the settler in the
foreground, then BOARD) -> after the settler returns: paper test (1c, ~20 s) -> line evidence's
bridge part (1a, background) and the loops (1b) -> RESOLVE (2) only after
`BRIDGE_PART_DONE` -> line-evidence fits (1a) beside RESOLVE -> step 3 (or, without analysts in this run, step 4's snapshots then step 7) after their `EXIT`.

## 1. Settle D-1 - `sofa-settler`

Launch `sofa-settler` with `D-1 <D-1>; scratch <your scratchpad>/settle_<D-1>`. It owns
every command, in this order (`sofa-settler.md`):

1. SETTLE `<D-1>`; CS2_SETTLE only when the D-1 `cs2_daily` loop is done or dead and no
   `cs2_watchdog` covers D-1; SHADOW_SETTLE only when no D-1 `shadow_daily` loop is alive
   (each loop settles its own day at 05:00Z / 05:15Z);
2. `audit_settle_identity`, the `resettle_sweep` (D-14..D-2 + D-5);
3. `audit_shadow` / `audit_cs2`, `record_results` D-8..D-1, `audit_ledger` D-7..D-1 (per
   variant and epoch, never pooled), `audit_clv` D-2..D-1;
4. `audit_settlement` (7c = the coupon's real result per sport, 7i = legs a read removed,
   apart; refunds at 0 u.).

Relay its result into the report (D-1, POMIAR lines). A ledger `MISMATCH` is a defect.

BOARD asks only Superbet: the main session launches the settler with
`run_in_background: true` (you are notified on completion) and runs BOARD meanwhile; a
subagent (`sofa-runner`) launches it in the foreground and runs BOARD after. RESOLVE waits
for the settler's **return** (its scripts hold the DB - `database is locked`) and step
1a's bridge part.

## 1a. Line evidence

`refresh_line_evidence.py`'s history / statistics part (its docstring's "step 0" - not this
file's step 0, the bridge) asks the bridge and writes `data/sofa.db`; its fits only read the
DB (`mode=ro`). So, after the settler returns and step 1c ran, and before RESOLVE, run that
part by hand as one background Bash call (`run_in_background: true`, 10-30 min):

```bash
mkdir -p runs/sofa/<D>
{ PYTHONPATH=src:. .venv/bin/python scripts/sofa/refresh_sport_history.py --max-minutes 12; echo "history exit $?"
  for s in hockey basketball volleyball; do PYTHONPATH=src:. .venv/bin/python scripts/sofa/backfill_event_stats.py --sport $s --days 7 --with-lineups --max-minutes 6; echo "$s exit $?"; done
  PYTHONPATH=src:. .venv/bin/python scripts/sofa/backfill_referees.py --days 14 --max-minutes 8; echo "referees exit $?"
  echo BRIDGE_PART_DONE; } > runs/sofa/<D>/line_evidence_bridge.log 2>&1
```

Name a non-zero `exit` (no bridge, a refusal); the fits run on what is cached. When
`BRIDGE_PART_DONE` is in the log (never earlier - two writers on the bridge and the DB),
start step 2's RESOLVE.

Then start the fits beside RESOLVE:

```bash
nohup sh -c 'PYTHONPATH=src:. .venv/bin/python scripts/sofa/refresh_line_evidence.py --before <D> --skip-history; echo "EXIT $?"' > runs/sofa/<D>/refresh_line_evidence.log 2>&1 &
```

`EXIT 0` written; 1 = a sport's row fit failed (that sport reuses earlier rows - name it;
a `Traceback` in the log is a crash, also 1) - with `--skip-history` the history /
statistics part is the bridge call above, with its own `exit` lines; 2 =
`fit_line_evidence.py` failed, today builds on the previous file (say so).
`config/sofa_superbet_line_evidence.json` `fitted_from.before` must read `<D>`, and (from
2026-11-03) the log's `settleability: exit 0` wrote `config/sofa_settleability.<D>.json`
(the NOT_SETTLEABLE list the day reads; a non-zero exit = the day reads the latest earlier
list - say so; `day_status.py` `settleability` checks it).
**The first CONFIDENCE (step 3, or step 7 without it) waits for `EXIT`** - a build on yesterday's evidence prices the day on stale offsets.
The read set no longer reshuffles: a started member frees a place (sticky set,
`READ_SET_STICKY_FROM_UTC` 2026-11-25); a member stays until its start.

## 1b. Loops

```bash
PYTHONPATH=src:. nohup .venv/bin/python scripts/sofa/cs2_daily.py --date <D> --chain >> runs/sofa/cs2/daily_<D>.log 2>&1 &
PYTHONPATH=src:. nohup .venv/bin/python scripts/sofa/shadow_daily.py --date <D> --chain >> runs/sofa/shadow/daily_<D>.log 2>&1 &
```

- `cs2_daily`: always safe - a second loop for a date refuses (exit 2).
- `shadow_daily`: always safe, like `cs2_daily` - a second live loop for a date refuses
  (exit 2); the D-1 chain starts D's loop when D-1's snapshots end (~04:30Z) and leaves a
  running one alone.
- `capture_closing`: the daily loops start it (`ensure_loop`); by hand only per step 9.
- A loop reads its plan at start: after a code change, run the new morning steps by hand
  for days old loops cover; say so. Never kill a loop.
- A loop ended by SIGTERM / SIGINT writes `STOPPED <loop> <date>: SIG...` in its log (from
  2026-11-24); a log that just stops without it was SIGKILLed or the machine went down.
  Nothing restarts a stopped loop by itself: after a shutdown run
  `PYTHONPATH=src:. .venv/bin/python scripts/sofa/ensure_loops.py` (starts only a begun,
  unfinished, dead loop of the day), or the commands above.

## 1c. Paper test - basketball handicap (operator 2026-10-31)

After the settler returns (D-1 recorded), before step 1a's bridge part (one bridge user;
~20 s):

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/paper_bb_handicap.py --date <D-1> --pending --report
```

Grades D-1's sport day and re-runs every earlier day file still PARTIAL; writes only
`runs/sofa/paper/bb_handicap/`. Its bet365 comes from the pre-start capture loop
(`paper_bb_handicap.py --capture --date <D> --loop`), which `shadow_daily.py` starts with the
day; `day_status` `loop:paper_capture` WARN = start it by hand (games without a pre-start
capture leave the test, counted "brak bet365 przed startem"). Exit 1 = games pending (late NBA games until D's settle) or
a fetch gap - name it, never retry against a refusal. A pre-registered PAPER test: no stake,
nothing on the coupon, never a reason for a leg; relay the `--report` lines as they are
(evaluation only at n >= 300).

## 2. Build today

BOARD mints the run id (`run_pipeline.py` without `--run-id`); read it back from its
`SOFA_SUMMARY` line and reuse it for the day:

```bash
mkdir -p runs/sofa/<D>
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D> --only BOARD > runs/sofa/<D>/pipeline_board.log 2>&1
grep -o '"run_id": "[0-9a-f]*"' runs/sofa/<D>/pipeline_board.log | tail -1
```

RESOLVE - **only after the settler returned and `BRIDGE_PART_DONE` is in
`runs/sofa/<D>/line_evidence_bridge.log`** (run order above):

```bash
PYTHONPATH=src:. nohup .venv/bin/python scripts/sofa/run_pipeline.py --date <D> --from-stage RESOLVE --run-id <id> > runs/sofa/<D>/pipeline_resolve.log 2>&1 &
```

RESOLVE..COUPON runs 2.5-3 h. Follow it with short Bash calls - never `tail -f`, never a
foreground call near its 600000 ms limit:
`grep -E "^--- |: (OK|PARTIAL|FAILED|SKIPPED)|STAGE_EXCEPTION|Traceback" runs/sofa/<D>/pipeline_resolve.log | tail -5`.
It is over when a `SOFA_SUMMARY: {"stage": "PIPELINE"` line appears.

- A FAILED stage SKIPs the rest; a died RESOLVE leaves `02_fixtures.json.INCOMPLETE`
  (refused downstream as `UPSTREAM_INCOMPLETE`). Re-run `--from-stage <failed>` with the same id.
- A SHEET quiet for 10 min is parsing the history - do not kill it.
- False alarms: `coverage_floor` "matching regression" (RESOLVE 72-90% is healthy);
  board size follows the calendar.

Once `04_offer.json` exists, label what OFFER could not read (report only; exit 1 =
UNCLASSIFIED names, report the count):

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/report_market_coverage.py --date <D>
```

## 3. CONFIDENCE (provisional) - only when this run reads

**Only when the operator asked for analysts in this run's request** (steps 5-6 need an
`11_coupon.json` to read). Otherwise skip step 3 and step 4's last two stages: step 7's
`rebuild_day.py` runs FIXTURE_CHECK, CONFIDENCE, SPORT_CONFIDENCE and COUPON_ASSEMBLY
itself, and a provisional build would be built twice (harness audit 2026-12-01; operator
12-01). Step 7 then waits for step 1a's `EXIT` instead.

After step 2 and step 1a's `EXIT` line:

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_confidence.py --date <D>
```

Exit 2 = refused, nothing written - read the `REFUSED` / stderr line: a frozen
`SOFA_NOW`, `--calibration` on the real runs dir, `02_fixtures.json.INCOMPLETE` (re-run
RESOLVE, step 2), an unreadable previous coupon or print record (stop and report - it is
the record of what was printed). Only `REFUSED: this is a stats-only build and
05_sheet.json was not built under that rule` means re-run SHEET (step 7). Report `refused` counts, every
`UNMATCHED_VETO` / `UNMATCHED_READ` and a `LINE_EVIDENCE_NOT_FITTED` (evidence file missing).

## 4. Measured sports (always) and the coupon (provisional - only when this run reads)

Always - the snapshots and identities (`rebuild_day.py` refreshes SHADOW / CS2 only when an
open price is stale, so a day's first snapshot is taken here):

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D> --only SHADOW
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D> --only CS2
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D+1> --only CS2
.venv/bin/python scripts/sofa/ensure_bridge.py
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D> --only SPORT_IDENTITY
```

Only when step 3 ran (analysts in this run's request):

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D> --only SPORT_CONFIDENCE
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D> --only COUPON_ASSEMBLY
```

- `ensure_bridge.py` right before SPORT_IDENTITY (a dead bridge lost 10 h of identities on
  10-20); exit 2 = stop and tell the operator.
- SPORT_IDENTITY (bridge): exit 1 = an event not identified or a refusal (off the coupon);
  2 = no snapshot of any sport. A 403 stops it - never retry into a refusal.
- SPORT_CONFIDENCE exit 1 = a sport `NOT_CALIBRATED` or without `sport_fixtures.json`; the
  rest still builds. Report each sport's `status` and `refused` from `11_coupon.json` `sports`.
- COUPON_ASSEMBLY exit 1 = `08_confidence_sports.json` absent (football / tennis only - say
  so); exit 2 = `08_confidence.json` not the standard profile, not stats-only or stale.
- **No PDF here** - a provisional PDF would lock every leg whose match starts, read or not;
  the first PDF comes from step 7.

## 5-6. Analysts - on request (from 2026-11-02)

The day prints **without** the analysts' read (operator 2026-11-02,
`epochs.READS_ON_REQUEST_FROM_UTC`; reads showed no measured edge and are the day's biggest
cost). Analyst reads are the operator's: `/sofa-analyze` (the read set, `okno 14-17`,
`dodatkowo`) or `/kupon`. Do not launch analysts here unless the operator asked for them in
this run's request - then Read `.claude/commands/sofa-analyze.md` and follow it after step
4, before step 7. A read made
earlier today (by those commands) stays in `reads.json` and still removes its leg - from
2026-12-02 only on a real `DEFEKT:`; any other WATCH / NO_BET stays on the printed leg as
`read_flag` (`epochs.READ_REMOVALS_ANNOTATE`, C3 counts it in the notes).

## 7. Rebuild and print

Without step 3 (no analysts in this run) this is the day's first CONFIDENCE: start it only
after step 1a's `EXIT` line, and read its CONFIDENCE `refused` counts, `UNMATCHED_VETO` /
`UNMATCHED_READ` and `LINE_EVIDENCE_NOT_FITTED` as step 3 says.

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/rebuild_day.py --date <D> --dry-run
nohup env PYTHONPATH=src:. .venv/bin/python scripts/sofa/rebuild_day.py --date <D> > runs/sofa/<D>/rebuild_bg.log 2>&1 &
PYTHONPATH=src:. .venv/bin/python scripts/sofa/day_status.py --date <D> | grep -i icloud
```

`rebuild_day.py` runs in the background (10-42 min, past a foreground Bash call's 10-min limit; `--dry-run` stays in the foreground): wait for its final line, `grep '^SOFA_SUMMARY: {"stage": "REBUILD"' runs/sofa/<D>/rebuild_bg.log`, checked with short calls spaced by other work (no `sleep`, no `tail -f`); its `verdict` OK / PARTIAL / FAILED is exit 0 / 1 / 2, the step lines stand above it; a line after it in the block runs only once it has ended.

`/sofa-rebuild` owns the plan: follow its sections 0-3 - its hand-off to `/sofa-verify`
is replaced by step 8 here (one verifier pass, not two). After every `rebuild_day.py` (step 7, step 8) the
`icloud` line is read; the last state goes into the report. Never run stage scripts by hand for a rebuild (a CONFIDENCE
on a >45 min offer empties 08 to the locked legs). SHEET re-runs
itself only on the epoch / link rule / a switch's missing marker; after a SHEET code change
or a `CONFIG_CHANGED` note the operator approved, run
`PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D> --only SHEET --run-id <id>`
first and say why. Read the CONFIDENCE `refused` counts; a sport read counts as
`reads_sport` and takes effect in COUPON_ASSEMBLY (confirm in `11_coupon.json`
`removed_by_reads`); every `UNMATCHED_READ` did nothing - report it.

**C3.** The rebuild ends with `audit_variants`. With reads on request a read-set leg printed
unread is one counted line under `notes (not defects):` (`C3 <tag>: reads on request - <n>
read-set legs printed unread`); a printed leg carrying a refusing WATCH / NO_BET (from
2026-12-02 a `DEFEKT:` one; a judgement read is a counted note, `... printed legs under a
judgement read - annotation`) is still a C3 defect (run `rebuild_day.py` again, not a read).
A refusing read on a locked leg is a note.

## 8. Verify - not optional

Launch `sofa-verifier` in the foreground with `date <D>; run_id <id>; write your report to:
runs/sofa/<D>/<D>_weryfikacja[_r<n>].md` (next free). It screens every printed leg
mechanically (`scripts/sofa/verify_legs.py --all`) besides the read set, and returns that
screen's line (legs, DEFECT / NOTE). Then, with the path it **returned**:

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/merge_reads.py --date <D> --report <returned path> --author verifier --dry-run
PYTHONPATH=src:. .venv/bin/python scripts/sofa/merge_reads.py --date <D> --report <returned path> --author verifier
```

Rebuild - **only if the rule below says so** (otherwise skip this block and say so):

```bash
nohup env PYTHONPATH=src:. .venv/bin/python scripts/sofa/rebuild_day.py --date <D> > runs/sofa/<D>/rebuild_bg.log 2>&1 &
PYTHONPATH=src:. .venv/bin/python scripts/sofa/day_status.py --date <D> | grep -i icloud
```

`rebuild_day.py` runs in the background (10-42 min, past a foreground Bash call's 10-min limit; `--dry-run` stays in the foreground): wait for its final line, `grep '^SOFA_SUMMARY: {"stage": "REBUILD"' runs/sofa/<D>/rebuild_bg.log`, checked with short calls spaced by other work (no `sleep`, no `tail -f`); its `verdict` OK / PARTIAL / FAILED is exit 0 / 1 / 2, the step lines stand above it; a line after it in the block runs only once it has ended.

merge_reads: exit 0 merged, 1 merged with an `UNMATCHED_VETO`, 2 refused (nothing written; a
removal without a fact too) = relaunch the verifier with the refusal line / findings and the next `_r<n>` path (at most 2 relaunches,
then report it). **Rebuild when merge_reads wrote anything** (it did not print both
`vetoes.json unchanged - not rewritten` and `reads.json unchanged - not rewritten`) **or the
verifier listed a `kurs zmieniony` (changed price) note** (or `grep -c 'kurs zmieniony' <report>` > 0); otherwise skip the rebuild and say
so. Whatever you decided, run `day_status.py --date <D>`: a `coupon` BROKEN
(STALE_CONFIDENCE / STALE_COUPON / PDF older than 11) is fixed only with
`rebuild_day.py --date <D>` - never `run_confidence.py` or `build_coupon_pdf.py` by hand,
whatever the message says. The rebuild ends with the audits -
do not re-run them. After the rebuild C1 and C3 must be clean (C3's "reads on request"
count is a note). Any other `audit_variants` / `audit_coupon`
finding is a defect to fix before reporting; lines under `notes (not defects):` are
listed, not fixed.

## 9. Status, closing prices, boosts

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/day_status.py --date <D>
PYTHONPATH=src:. nohup .venv/bin/python scripts/sofa/capture_closing.py --date <D> --loop >> runs/sofa/<D>/capture_closing.log 2>&1 &   # only on a day_status loop:capture_closing WARN
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_boosts.py --date <D>
```

- `day_status.py` (no network) = STATUS; its `bridge` is always NOT_CHECKED, never a pass.
  Every BROKEN is dealt with before reporting, by its check:
  - `coupon` (STALE_CONFIDENCE, STALE_COUPON, `KUPON_<D>.pdf is older than 11_coupon.json`,
    11 unreadable) -> `rebuild_day.py --date <D>`, then day_status again; never a stage
    script by hand, whatever the message names;
  - `ledger` (MISMATCH, unreadable line) -> a defect: report it, never "fix" a row;
  - `clv` (`closing.jsonl ABSENT` with legs past their window) -> start `capture_closing.py`
    (command above) and report the CLV hole;
  - `offer` (04_offer.json unreadable), `sport:<sport>` (no readable record) -> report it;
    a rebuild needs a readable offer (`/sofa-rebuild`);
  - `day_status` itself crashed (a BROKEN naming its own exception) -> a defect: report it.
- **iCloud copy (the last step, operator 2026-10-25):** every PDF render (step 7, step 8's
  rebuild, the evening rebuild, a results render) copies `KUPON_<D>.pdf` + `.html` over
  `~/Library/Mobile Documents/com~apple~CloudDocs/Kupony/<DD.MM.YYYY>/` itself
  (`bet.sofa.icloud_sync`; the PDF stage's JSON line carries `icloud`). `day_status.py`
  `icloud` must be OK (byte-equal); a WARN (missing / differs) = re-copy with
  `PYTHONPATH=src:. .venv/bin/python scripts/sofa/build_coupon_html.py --date <D>` (no print
  record; safe on a results day - it keeps `13_results.json`'s colours) and check again; SKIPPED / NOT_CHECKED (no iCloud Drive) is named in the report.
- `capture_closing.py`: a missing close is a CLV hole, not a zero. `run_boosts.py`: a few
  times a day.

## 10. Evening rebuild (from 2026-10-23; the operator's, by hand - not part of this run)

A measured sport's day runs to D+1 05:00Z (`epochs.SPORT_LATE_WINDOW_FROM_UTC`,
`sport_identity.day_window`): hockey / basketball / volleyball / CS2 games after midnight
UTC are D's legs (`window: "late"`). The morning prices only those already fresh and
pinned; the operator runs `/sofa-rebuild <D>` (`rebuild_day.py --date <D>`) at ~20:00-21:00Z,
which refreshes SHADOW / CS2 / SPORT_IDENTITY and appends them - morning legs stay locked;
then `/sofa-analyze` for the new unread legs. Football and tennis keep the UTC day. In the
report, say the evening rebuild is still to come.

## Traps that cost money

- Positions move on every rebuild: name a leg by `group_key`, market, line, direction;
  in chat in Superbet's words (`superbet_market: superbet_selection`).
- Tennis clock gaps up to 11 h (ITF) are structural. Start clock = earliest of RESOLVE's
  clocks and Superbet's (`superbet_kickoff_seen_utc`), or - once FIXTURE_CHECK read a fresh
  `/event` start - of that start and Superbet's newest clock (it replaces RESOLVE's frozen
  ones, `locked_print.kickoff_clocks`: a match moved later is not gated on its dawn start);
  Superbet's start signal (`superbet_started_utc`) counts as started.
- Check a subagent's number locally where you can.
- No curve or constant is refitted or installed from a day's run (operator's go only;
  `refresh_line_evidence.py` never touches a curve).

## Report (short, Polish, opens with the coupon)

```
KUPON:    runs/sofa/<D>/KUPON_<D>.pdf — <n> pozycji (piłka / tenis / hokej / kosz / siatka / CS2), <n> zablokowanych, <n> Bet Builderów
iCloud:   Kupony/<DD.MM.YYYY>/ — pdf + html <OK / WARN / NOT_CHECKED> (day_status icloud)
SPORTY:   hokej / kosz / siatka / CS2 <status, refused> (każdy inny niż OK z powodem)
RUN:      <run_id> · werdykt każdego etapu · <n> na tablicy → <n> dopasowanych → <n> READY
SHEET:    <n> wierszy (<n> piłka / <n> tenis), epoka stats_only
DOWODY:   refresh_line_evidence exit <n> · fitted_from.before <D> (albo: pominięty)
ODCZYTY:  na żądanie - analitycy nie czytali (C3 notatka: <n> nóg zestawu odczytu nieprzeczytanych) · odczyty z /sofa-analyze / /kupon <n>
READS:    weryfikator WATCH/NO_BET <n/n> · UNMATCHED_READ <n> · weta <n> (bez dopasowania <n>)
ZDJĘTE:   removed_by_reads <n> — <mecz, rynek, linia, kierunek, autor, powód>
RAPORTY:  <ścieżki analiz i weryfikacji>
POMIAR:   D-1 CS2 <n> serii / hokej <n> / kosz <n> / siatka <n> rozliczonych — pomiar
D-1:      7c <u> j. per sport · 7i <u> j. osobno · zwroty <n> · tożsamość <n> · MISMATCH <n> · CLV <x%> [lo; hi]
PAPIER:   kosz handicap D-1 <n> typów (<won> trafionych), oczekujące <n> · do przodu n <n>/300 - to nie jest przewaga
STATUS:   day_status <OK/WARN/BROKEN> · pętle · UNVERIFIED <n> · mostek NOT_CHECKED
AUDYT:    audit_coupon <n> · audit_variants <n> (C3 defekty 0)
WERYFIKACJA: <n>/<n> arytmetyka · <n>/<n> ceny na żywo · <n> pozycji odrzuconych (w reads.json i przebudowane: tak/nie) · verify_legs --all: <n> nóg, DEFECT <n>, NOTE <n>
UWAGA:    <największa słabość dnia>
```

Count positions per sport yourself from `11_coupon.json`. Never pool variants or epochs;
no combined / builder price, no stake; never strip `UNFITTED_CONSTANTS`.
