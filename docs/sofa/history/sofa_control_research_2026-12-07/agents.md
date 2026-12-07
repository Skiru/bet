# Sofa Control - where the model decides today (read-only research, 2026-12-07)

Sources read in full: `.claude/commands/{sofa-rebuild,sofa-analyze,kupon,sofa-settle,sofa-verify,sofa-day}.md`,
`.claude/agents/{sofa-runner,sofa-settler,sofa-verifier}.md`, frontmatter of the analyst agents and
sofa-market-scout, `.claude/settings.json`, `.claude/settings.local.json` (keys only),
`~/.claude/settings.json` (keys only), `.claude/hooks/check_analyst_report.py`,
`.claude/skills/bet-slip-audit/SKILL.md` "Building a slip to a target price" (L58-268),
`.claude/skills/sofa-analysis-core/references/context-pass.md` "The check" (L139+),
`scripts/sofa/merge_reads.py` (L150-200, argparse L387-410), memory notes
`kupon-judge-analyst-reports.md`, `kupon-never-hand-over-unread-leg.md`. `claude --help` (2.1.337).

Classes: **(a)** mechanical, codeable rule; **(b)** needs the model (`claude -p`); **(c)** needs the operator.

---------------------------------------------------------------------------------------------------
## 0. Agents: model / effort / maxTurns / tools

| agent | model | effort | maxTurns | tools | notes |
|---|---|---|---|---|---|
| sofa-runner | (inherits main: user default `opus`) | medium | 220 | Bash, Read, Glob, Grep, Task, Agent | no Edit/Write by design; follows sofa-day.md; "cannot ask the operator" -> stops and puts it first in report |
| sofa-settler | sonnet | medium | 140 | Bash, Read, Glob, Grep | no Write; never refits |
| sofa-verifier | (inherits: opus) | medium | 220 | Read, Glob, Grep, Bash, WebFetch, WebSearch | writes only its report + /tmp/sofa_verify_<d> |
| sofa-analyst-football | sonnet | medium | 160 | Read, Glob, Grep, Bash, WebFetch, WebSearch | skills sofa-pipeline, sofa-analysis-core, football-analysis |
| sofa-analyst-tennis | sonnet | medium | 120 | same | + tennis-analysis |
| sofa-analyst-sport | sonnet | medium | 60 | same | + sport-analysis |
| sofa-market-scout | sonnet | medium | 100 | Read, Glob, Grep, Bash, WebFetch | not used by these commands |

All have `omitClaudeMd: true` (contract = preloaded skills). Cost reference (CLAUDE.md, Nov):
general-purpose subagents 34%, main sessions 24%, football analyst 21%, verifier 7%, tennis analyst 6%
of ~$1,540/month.

Durations stated in the docs: `rebuild_day.py` 10-42 min; RESOLVE..COUPON 2.5-3 h; line-evidence bridge
part 10-30 min; an analyst part of 86 legs 8.6 min (10-27); a /kupon read round 20-30 min ("~3 min for one
leg" per memory); SHEET by hand ~30 s cached, up to ~10 min.

---------------------------------------------------------------------------------------------------
## 1. /sofa-rebuild  (`.claude/commands/sofa-rebuild.md`) - main session, no subagent

"Do not stop to ask." Steps:
0. Resolve date ($ARGUMENTS dzisiaj/wczoraj/YYYY-MM-DD, empty = today UTC); `ls -la runs/sofa/<date>/`.
1. `rebuild_day.py --date <d> --dry-run` (foreground; prints plan from `bet.sofa.rebuild_plan`, no network).
   Optional before it: `run_pipeline.py --date <d> --only SHEET --run-id <id>` (SHEET by hand).
2. `nohup env PYTHONPATH=src:. .venv/bin/python scripts/sofa/rebuild_day.py --date <d> > runs/sofa/<d>/rebuild_bg.log 2>&1 &`
   wait = poll `grep '^SOFA_SUMMARY: {"stage": "REBUILD"' runs/sofa/<d>/rebuild_bg.log`; verdict OK/PARTIAL/FAILED = 0/1/2.
   Full log `runs/sofa/<d>/rebuild_<ts>.log`.
3. Audits are inside the rebuild (audit_variants C1-C3/U1-U3, audit_coupon). C3 defect -> /sofa-analyze C3 loop
   (only if operator asked for reads). Then hand to /sofa-verify unless bare rebuild or called from sofa-day step 7.
   Last: `day_status.py --date <d>` -> icloud OK; WARN -> `build_coupon_html.py --date <d>`, re-check.
4. Report block (EPOKA/KUPON/SPORTY/START/READS/CENA/iCloud/ZMIANA) - Polish, to chat only (no file).

Decision points:
| # | decision | class | rule / note |
|---|---|---|---|
| R1 | no `05_sheet.json` or `02_fixtures.json` -> stop, "needs /sofa-day" | a | file existence |
| R2 | date == 2026-10-08 -> refuse | a | literal |
| R3 | which stages run | a | computed by `rebuild_plan` (dry-run prints it) |
| R4 | SHEET by hand after a SHEET code change / `CONFIG_CHANGED` note | **c** | needs operator's go (install never enters a built day without it) |
| R5 | wait for SOFA_SUMMARY, read verdict | a | grep loop |
| R6 | FIXTURE_CHECK UNVERIFIED / 403 -> report, never retry | a | |
| R7 | `STALE_CONFIDENCE`/`STALE_COUPON` from PDF -> re-run whole rebuild, never run_confidence by hand | a | |
| R8 | SPORT_CONFIDENCE exit 1 -> name the NOT_CALIBRATED sport | a | parse |
| R9 | thin coupon -> name the gate from `refused` counts | a | parse refused counts |
| R10 | C3: defect (printed leg with WATCH/NO_BET) vs note (unread, reads on request) | a | parse audit_variants `notes (not defects):` |
| R11 | C3 defect -> analyst loop only if operator asked for reads | c (whether) / a (how) | |
| R12 | after rebuild -> /sofa-verify? | a | yes unless "bare" flag / called from sofa-day |
| R13 | iCloud WARN -> re-copy via build_coupon_html.py | a | |
| R14 | ZMIANA line "what moved and why" | a/b | diff of 11_coupon.json before/after is codeable; prose explanation is model-ish but not needed |

Outputs: `11_coupon.json`, `08_confidence*.json`, `KUPON_<d>.pdf/.html`, `printed/<ts>.json`, `12_printed.json`,
iCloud copy, `rebuild_bg.log`, `rebuild_<ts>.log`. No .md report file. Never writes reads/vetoes.
**Fully scriptable - no (b) step.**

---------------------------------------------------------------------------------------------------
## 2. /sofa-analyze  (`.claude/commands/sofa-analyze.md`) - main session orchestrates, analysts judge

"You merge; the analysts judge." Args: `<day> [okno <od>-<do>] [dodatkowo: n, n] [sekcja [N]]`.
Steps:
0. Preconditions: `05_sheet.json` (else /sofa-day), `11_coupon.json` (else /sofa-rebuild first).
1. `dodatkowo` -> inline python appends to `read_requests.json` (group_key/market/line/direction of the position,
   `requested_by: operator`, `at_utc`), validated by `confidence.load_read_requests`; then `build_coupon.py --date <d>`
   (prints `UNMATCHED_READ_REQUEST`).
1a. `okno` -> `ensure_bridge.py`; background `rebuild_day.py` (wait SOFA_SUMMARY); `window_reads.py --date <d>
   --start-from <od> --start-to <do>` (exit 1 = nothing left -> stop); `build_coupon.py`; read set =
   `read_set.py --date <d> --unread --event-ids <ids> --split 5`.
1b. `sekcja [N]` -> `ensure_bridge.py`; `read_set.py --date <d> --stat-section [--max-matches N] --split 6`
   (files in `runs/sofa/<d>/read_set_stat/`), report names `<d>_analiza_sekcja[_<i>].md`; skip C3 loop.
2. Default: `ensure_bridge.py`; `read_set.py --date <d> --buffer 25 --split 6` (`--buffer 0` final; `--unread` re-reads).
   Run id: `grep -ho '"run_id": "[0-9a-f]*"' runs/sofa/<d>/pipeline_board.log runs/sofa/<d>/pipeline_resolve.log | tail -1` or `-`.
3. Spawn one analyst per read_set file, all in one message, foreground:
   football -> sofa-analyst-football, tennis -> sofa-analyst-tennis, hockey/basketball/volleyball/cs2 -> sofa-analyst-sport.
   Exact prompt: `date <d>; run_id <id>; sport <s>; read set: runs/sofa/<d>/read_set/read_set_<s>[_<i>].json;
   write your report to: runs/sofa/<d>/<d>_analiza_<s>[_<i>][_r<n>].md`.
   Re-read round with measured-sport files totalling <= 6 matches -> ONE sofa-analyst-sport instance,
   `sport s1,s2`, report `runs/sofa/<d>/<d>_analiza_sports_r<n>.md`.
4. `merge_reads.py --date <d> --author analyst --report <returned path> [--report ...]` (one call, never two at once);
   `rebuild_day.py --dry-run`; background rebuild; wait SOFA_SUMMARY.
5. C3 loop: `ensure_bridge.py`; `read_set.py --date <d> --unread --split 6` (`--buffer 5` while early kickoffs pull
   new matches); steps 3-4 on those (paths `_r<n>`) until `--unread` returns empty and C3 has no "printed despite";
   max 3 rounds. `day_status.py` icloud check.
6. Report block (ANALIZA/RAPORTY/WETA/READS/KUPON/ZDJĘTE/iCloud/NIE PRZECZYTANO) - chat.

Decision points:
| # | decision | class | rule |
|---|---|---|---|
| A1 | parse args / preconditions | a | regex; file existence |
| A2 | dodatkowo positions -> read_requests entries | a | the inline python as written |
| A3 | which matches/legs to read | a | `read_set.py` / `window_reads.py` choose (20 best-value, sticky set, 30-min entry margin) |
| A4 | buffer 25 vs 0 vs unread | a | first pass 25 (provisional) / 0 final / `--unread` on re-read |
| A5 | which agent per file; combine small sport files (<= 6 matches) into one instance | a | file name -> agent; count matches |
| A6 | report path, next free `_r<n>` | a | |
| A7 | **reading the legs: KEEP / WATCH / NO_BET, vetoes, stability, web context** | **b** | the analyst agents (Sonnet) |
| A8 | accept the analyst's report | a | `merge_reads.py` exit 0/1/2 (report_check blocking findings inside merge) |
| A9 | merge exit 2 -> relaunch that analyst with refusal lines + next `_r<n>`; after 2 relaunches report failure | a (control) + b (re-write) | |
| A10 | report without reads block -> "broke contract", never invent | a | merge prints WARNING |
| A11 | rebuild needed? | a | always after merge in this command (any merge that wrote; "unchanged - not rewritten" twice = no need) |
| A12 | UNMATCHED_READ / UNMATCHED_VETO / NO_SECTIONS reporting | a | grep |
| A13 | C3 loop continue / stop (<= 3 rounds) | a | `read_set --unread` empty AND no "printed despite" line |
| A14 | WATCH/NO_BET on a builder leg -> add to re-read prompt "also read every leg of this fixture's builder candidates in 08_confidence.json builders" | a | detect read on a builder leg |
| A15 | `read set: empty` with C3 red -> rebuild, not a read | a | |
| A16 | `started:` lines -> report, never read | a | |
| A17 | analyst returned as background task -> wait for completion before merge | a | (harness concern; in a panel just wait for the process) |

Outputs: `runs/sofa/<d>/read_set/read_set_<sport>[_<i>].json` (or `read_set_stat/`), `dossier/`, `h2h.json`,
`lineups_prematch.json` (written by read_set.py), analyst reports `runs/sofa/<d>/<d>_analiza_<sport>[_<i>][_r<n>].md`,
`<d>_analiza_sports_r<n>.md`, `<d>_analiza_sekcja[_<i>].md`; JSON changed by merge_reads: `reads.json`,
`vetoes.json`, `analyses.json` (match sections; `read_at_utc` stamps); `read_requests.json` (dodatkowo / okno via
window_reads.py); then rebuild outputs.
**Only A7 (and the re-write in A9) needs a model; the orchestration is (a).**

---------------------------------------------------------------------------------------------------
## 3. /kupon  (`.claude/commands/kupon.md` + bet-slip-audit SKILL.md "Building a slip to a target price")

Args: window (required; `H-H`, `H:MM-H:MM`), target `~X` (default 2), `pewny` -> `--safest`, `xN` -> `--slips N`,
`bez chwiejnych` -> `--no-shaky`, `max N nogi` -> `--max-legs N`, `buildery` -> `--builders`, `inne mecze` -> `--new-matches`.
Date = UTC; no `11_coupon.json` -> "brak kuponu dnia - najpierw /sofa-day", stop.
Loop (main session, "at most 3 rounds"):
1. `ensure_bridge.py`; `mkdir -p runs/sofa/<d>/slips`;
   `build_slip.py --date <d> --start-from HH:MM --start-to HH:MM --target X|--safest [...] --read-set-dir runs/sofa/<d>/read_set_slip
   --md-out runs/sofa/<d>/slips/<HHMM>.md --json-out runs/sofa/<d>/slips/<HHMM>.json` (<HHMM> = now local, each round).
2. Done when it prints "Każda noga kuponów ma KEEP analityka"; "do przeczytania: nic - brak kuponu" -> answer first line, stop.
   Else per `read_set_slip_<sport>.json` spawn that sport's analyst, foreground, prompt exactly:
   `date <d>; run_id -; sport <s>; read set: runs/sofa/<d>/read_set_slip/read_set_slip_<s>.json; write your report to:
   runs/sofa/<d>/<d>_analiza_<s>_kupon_<hhmm>_<round>.md; kupon z czatu - waliduj z --slip; gdy powód dotyczy zmiennej,
   nie progu, daj odczyt dla progu, który czytasz` (<hhmm> = request time, fixed).
3. `merge_reads.py --date <d> --slip --author analyst --report <path> [...] --read-set <read_set_slip_<s>.json> ...`
   exit 1 with UNMATCHED_READ / LEG_WITHOUT_READ -> resend those legs (same round); exit 2 -> relaunch with findings, next `_r<n>`.
4. Back to 1 (refused legs + harder rungs drop out; knapsack prefers kept legs).
Relay: Polish, line 1 = script's first line, line 2 = money line, tables, reads, replacements, md-out path,
"przed postawieniem puść /kupon jeszcze raz" when > ~30 min before first start.

Decision points:
| # | decision | class | rule |
|---|---|---|---|
| K1 | window missing / bad hour (exit 2) -> "ask for the hours" | **c** | panel validates the field before launch |
| K2 | arg parsing (target, pewny, xN, bez chwiejnych, max N, buildery, inne mecze) | a | a form |
| K3 | leg choice | a | `build_slip.py` exact knapsack (fewest legs reaching target, then best min(conf,1/odds)); fresh re-ask, >2% rise drop |
| K4 | **reading each chosen leg** | **b** | analysts |
| K5 | merge acceptance, exit 1/2 handling | a (control) + b (re-read) | |
| K6 | loop stop: "Każda noga ... KEEP" / no slip / round limit | a | BUT memory rule (operator 11-17): never hand over an unread leg while there is time; keep reading past 3 rounds while the leg's start allows -> codeable as "continue while unread legs exist and first unread leg starts > ~45 min away"; else answer "brak kuponu z samymi przeczytanymi nogami" |
| K7 | **main session judges each analyst report, says "biorę / nie biorę" per leg** | **b** (+c) | memory rule 11-19 (`kupon-judge-analyst-reports.md`): read the sections, weigh shaky label, fatigue, line position, price move; a drop without a dated fact cannot be merged -> offer the operator the swap (c) |
| K8 | window starts < 30 min -> warn in line 2; ⚠ legs within 45 min | a | |
| K9 | relay text | a/b | the `--md-out` file already holds the tables + first/money lines; a panel can show it. Prose relay = model |

Outputs: `runs/sofa/<d>/slips/<HHMM>.md`, `.json` (graded next day by `slip_experiment.py settle`),
`runs/sofa/<d>/read_set_slip/read_set_slip_<s>.json`, dossiers (build_slip.py asks Sofascore - not read-only),
analyst reports `runs/sofa/<d>/<d>_analiza_<s>_kupon_<hhmm>_<round>[_r<n>].md`; JSON: `reads_slip.json`,
`vetoes_slip.json` (+ `analyses_slip.json`). Never touches `reads.json` / the coupon.

---------------------------------------------------------------------------------------------------
## 4. /sofa-settle  (`.claude/commands/sofa-settle.md` -> sofa-settler)

Main session: resolve date (`wczoraj`/none = `date -u -v-1d +%F`; refuse today/future); launch `sofa-settler`
foreground with `Settle <date> (D-1 = <date>, D = <date+1>). Scratch dir: <scratchpad>/settle_<date>/. Follow your
procedure end to end and return your Polish report.`; relay (7c first, 7i apart, MISMATCH / identity / FAILED as
defects, refit recommendation); refit/install = operator's go (wait).

Settler procedure (all scripts; S = scratch):
1. `ensure_bridge.py` (exit 2 -> stop, operator quits Chrome)
2. `run_pipeline.py --date <D-1> --only SETTLE > S/settle.txt`
3. CS2_SETTLE only if `runs/sofa/cs2/daily_<D-1>.done` exists or pid dead AND no `cs2_watchdog`; SHADOW_SETTLE only if
   `runs/sofa/shadow/daily_<D-1>.pid` absent/dead.
4. `audit_settle_identity.py --from <D-1> --to <D-1> --sport all`
5. `resettle_sweep.py --from <D-14> --to <D-2> --include-day <D-5>` (if regrade touched a row older than D-8 ->
   `record_results.py --from <that date> --to <D-1>`)
6. `audit_shadow.py`, `audit_cs2.py` (D-1), `record_results.py --from <D-8> --to <D-1>` (marks KUPON, iCloud),
   per marked day `day_status.py --date <d> | grep -i icloud`; `audit_ledger.py --from <D-7> --to <D-1>`;
   `audit_clv.py --from <D-2> --to <D-1>`
7. `audit_settlement.py --date <D-1> --out S/settlement.md` (7c, 7i); `audit_day_deep.py --date <D-1> --out S/deep.md`
8. `audit_niches.py --from 2026-09-17 --to <D-1>`; audit_settlement again
9. refit judgement (default NO)
10. config hygiene: `jq keys` / `jq .fitted_from` on 7 config files.

Decision points:
| # | decision | class | rule |
|---|---|---|---|
| S1 | date resolution; refuse today/future | a | |
| S2 | bridge exit 2 | **c** | operator quits Chrome |
| S3 | run CS2_SETTLE / SHADOW_SETTLE? | a | the pid/.done/pgrep probes as written |
| S4 | re-run record_results from an older date after regrade | a | parse regrade output for dates < D-8 |
| S5 | exit-code interpretation (PARTIAL normal; MISMATCH = defect; NO_BRIDGE = nothing re-settled) | a | |
| S6 | extract 7c / 7i / Suma kuponu / ledger groups / CLV | a | grep sections of settlement.md / ledger.txt (the report is mostly quoting) |
| S7 | RYNKI: systematic vs dispersion; BRAMKI caught/cost/missed | a/b | audit_day_deep computes; summarising = model-light |
| S8 | NISZE verdict | a | "BRAK NISZY" printed by script |
| S9 | **FIT: recommend a refit? (default no; only on estimator change, history grown materially, coherence fail, baseline demonstrably wrong)** | **b** -> **c** | judgement; decision is the operator's |
| S10 | KONFIG: stale fitted_from, NOT_FITTED, half_match_coherence | a (mostly) | compare dates; `calibration_path_for(D)` via python |
| S11 | UWAGA: "one thing that changes tomorrow's run" | b | prose |
| S12 | relay / check numbers locally | a/b | |

Outputs: no repo .md report (Polish report returned in chat). Scratch `<scratch>/settle_<D-1>/{settle,identity,sweep,
shadow,cs2,record,ledger,clv,niches}.txt, settlement.md, deep.md`. Data written by scripts: `data/sofa.db`
(`sofa_settled_row`), `runs/sofa/<D-1>/07_settle*.json` / `07_settle_skips.json`, `runs/sofa/ledger/results.jsonl`,
`runs/sofa/<d>/13_results.json` + re-rendered KUPON pdf/html + iCloud for D-8..D-1. No reads/vetoes.
maxTurns 140, Sonnet. **Everything except S9 / S11 is (a); S9's outcome goes to the operator.**

---------------------------------------------------------------------------------------------------
## 5. /sofa-verify  (`.claude/commands/sofa-verify.md` -> sofa-verifier)

Main session:
1. `<d>` (default today); require `11_coupon.json`. Report path `runs/sofa/<d>/<d>_weryfikacja.md` or next free `_r<n>`.
2. Launch sofa-verifier foreground with `<d>` and path; it returns <= 12 lines with the path actually written.
3. `merge_reads.py --date <d> --report <returned> --author verifier --dry-run`, then without --dry-run.
   exit 2 -> relaunch verifier with refusal lines and next `_r<n>`; max 2 relaunches. Past day with all legs started -> stop.
4. Rebuild iff merge wrote anything (NOT both "vetoes.json unchanged - not rewritten" and "reads.json unchanged - not
   rewritten") OR `grep -c 'kurs zmieniony' <report>` > 0; always if day_status `coupon` BROKEN.
   `rebuild_day.py --dry-run`, background rebuild, wait SOFA_SUMMARY.
5. Audits from the rebuild; C3 unread legs -> /sofa-analyze C3 loop only if operator asked for reads; verifier asked for
   SHEET re-run -> operator's call.
6. `day_status.py` icloud; report.

Verifier procedure (model): audit_coupon, audit_variants, day_status, audit_day_deep (settled day only);
`read_set.py --date <d> --out-dir /tmp/sofa_verify_<d>/read_set --no-dossier --no-h2h --no-lineups`;
`verify_legs.py --date <d> --live --out-dir .../vl` and `--all --out-dir .../vl_all`; by hand: confidence chain
re-derivation (calibrated_on, offset, cap), raw-observation sample rebuild (2a), player identity (2b), live price payloads
(2c), start clocks (2d), sport identity (2e), anti-selection tables (3), web confirmation (4). Writes report with one
heredoc; validates with `check_analyst_report.py --report <report>` and `merge_reads.py ... --dry-run` until clean.

Decision points:
| # | decision | class | rule |
|---|---|---|---|
| V1 | report path / next `_r<n>` | a | |
| V2 | **all verifier judgements: confirm each verify_legs DEFECT vs artifact before NO_BET; WATCH on dated WEB fact; stability label; "would not stake" list; anti-selection reading** | **b** | the whole agent |
| V3 | verify_legs candidate block -> rewrite reasons `DEFEKT: ...` + add stability | b (could be partly a) | |
| V4 | merge acceptance / relaunch (<= 2) | a | merge exit code |
| V5 | rebuild or skip | a | the rule in step 4 (string match) |
| V6 | past day, all legs started -> stop, reads not applied | a | |
| V7 | verifier asks SHEET re-run | **c** | operator |
| V8 | C3 analyst loop | c (whether) / a+b (how) | |
| V9 | iCloud WARN re-copy | a | |

Outputs: `runs/sofa/<d>/<d>_weryfikacja[_r<n>].md`; scratch `/tmp/sofa_verify_<d>/` (deep.md, read_set/, vl/, vl_all/
incl. `verify_legs.md`, live.json); merge writes `reads.json` (author verifier), `vetoes.json`, `analyses.json`;
rebuild outputs. maxTurns 220, inherits main model (opus), effort medium.

---------------------------------------------------------------------------------------------------
## 6. /sofa-day and sofa-runner (the "Start dnia" button) - where the model enters

sofa-day.md steps and their class:
- 0 bridge `ensure_bridge.py`: exit 0 go (read poll-age WARN), 1 degraded: dead tab -> stop (**c**), else continue; 2 -> operator
  quits Chrome (**c**). Lines parseable -> (a).
- 1 settle -> sofa-settler (see 4; **b** only for refit judgement/prose). The settle is script-only otherwise; a panel
  can run the settler's script list directly and call `claude -p` only for the report/refit opinion.
- 1c `paper_bb_handicap.py --date <D-1> --pending --report` (a).
- 1a line-evidence bridge block (background, BRIDGE_PART_DONE) then `refresh_line_evidence.py --before <D> --skip-history`
  (EXIT 0/1/2; check `fitted_from.before == D`, settleability file) (a).
- 1b loops `cs2_daily.py --chain`, `shadow_daily.py --chain` (a; exit 2 = already running, fine).
- 2 BOARD (run id from SOFA_SUMMARY), RESOLVE..COUPON after settler + BRIDGE_PART_DONE (2.5-3 h), `report_market_coverage.py` (a).
  FAILED stage -> `--from-stage <failed> --run-id <id>` (a, retry count is a policy choice).
- 3/4 provisional CONFIDENCE only when analysts requested (a flag). Always SHADOW, CS2 (D and D+1), ensure_bridge, SPORT_IDENTITY (a).
- 5-6 analysts: on request only (button option) -> /sofa-analyze (b).
- 7 `rebuild_day.py` (wait for 1a EXIT first) (a). SHEET by hand only with operator go (**c**).
- 8 verifier (**b**) + merge + rebuild rule (a). Any audit finding other than notes -> "defect to fix before reporting" (**c**/b: needs a human or a code fix).
- 9 `day_status.py`, `capture_closing.py` on WARN, `run_boosts.py`; BROKEN handlers are a lookup table (a); `ledger` MISMATCH -> report (c).
- Report (a: all fields are parseable; UWAGA "biggest weakness" = b).
sofa-runner is just this file inside a subagent (maxTurns 220, effort medium, inherits opus): it cannot ask, so every (c) above
becomes "stop and put it first in the report". It can spawn settler/verifier (has Task/Agent).

---------------------------------------------------------------------------------------------------
## 7. Hooks, settings and report_check

- `.claude/settings.json`: `autoCompactWindow: 400000`; one hook: PostToolUse matcher `Bash` ->
  `"$CLAUDE_PROJECT_DIR"/.venv/bin/python "$CLAUDE_PROJECT_DIR"/.claude/hooks/check_analyst_report.py` (timeout 30).
  It fires when a Bash command writes a path matching `*_(analiza|weryfikacja)*.md` (heredoc `cat >`, `>`, `tee`, cp/mv,
  sed -i, python open/write_text), skips commands naming merge_reads.py / check_analyst_report.py / build_analyses.py,
  runs `bet.sofa.report_check.findings` (with dossier rows for RYNEK) and on findings prints Polish feedback to stderr and
  exits 2 -> the agent must rewrite the report under the same path in the same turn. Hooks apply to subagents' Bash calls.
  Non-blocking for merge except the "tak" rows of context-pass.md "The check".
- `merge_reads.py` imports `report_check` itself (L71-81) and refuses a whole report (exit 2, nothing written) on
  BLOCKING_FINDINGS: USUNIĘCIE BEZ FAKTU, RYNEK TYLKO WATCH, RYNEK BEZ TAGU, WETO BEZ FAKTU, RYNEK * (market), KRECZ *
  (retirement), STABILNOŚĆ, USUNIĘCIE SZEROKIE, FAKT STARSZY NIŻ CENA; plus KEEP ZBIORCZY for report days >= 2026-12-02.
  Options: `--date`, `--report` (repeat), `--author analyst|verifier`, `--runs-dir`, `--dry-run`, `--slip`, `--read-set` (repeat).
  So report acceptance is already code: the panel can treat merge exit code as the gate.
- `scripts/sofa/check_analyst_report.py --report <p> [--date] [--read-set]` = the same check, read-only (verifier self-check).
- `.claude/settings.local.json`: `permissions.defaultMode = "bypassPermissions"`; `permissions.allow` (6 narrow Bash
  entries); `enabledMcpjsonServers: [bzzoiro, bzzoiro-tennis]` (sofa forbids bzzoiro as a data source but the servers load);
  an `env` block holding one API key (value not read here).
- `~/.claude/settings.json`: `permissions.defaultMode = "auto"` (project local overrides to bypass), `model: opus`,
  `effortLevel: medium`, `skipDangerousModePermissionPrompt: true`; hooks on every event (Notification, PermissionRequest,
  Pre/PostToolUse, SessionStart/End, Stop, StopFailure, SubagentStop, UserPromptSubmit) -> `~/.config/iterm2/cc-status`
  (iTerm status integration; harmless but runs on every tool call headless too).

---------------------------------------------------------------------------------------------------
## 8. Headless `claude -p` caveats

1. **No AskUserQuestion anywhere** in these commands/agents. Interactive points are textual: /kupon "ask for the hours"
   (K1), bridge exit 2 / dead tab, SHEET re-run go, refit go. In -p these become a final message and the process exits ->
   the panel must parse the result (e.g. look for "operator", "Cmd+Q", "SHEET", "FIT:") or validate inputs first.
2. **Permissions**: project `settings.local.json` already sets `bypassPermissions`; pass
   `--permission-mode bypassPermissions` (or `--dangerously-skip-permissions`) explicitly anyway, since a panel process may
   not pick the same settings sources (and `auto` from user settings would otherwise apply). WebFetch/WebSearch used by
   analysts/verifier need no prompt under bypass.
3. **Do not use `--bare`**: it skips settings hooks, i.e. the report_check PostToolUse hook (the depth check would only
   happen at merge time, more relaunches). `--disable-slash-commands` must not be used either (it disables skills/commands;
   agents preload skills).
4. **Slash commands in -p**: `claude -p "/sofa-verify 2026-12-07"` should expand the project command (they surface as
   skills); verify once on this version (2.1.337). Fallback: prompt "Read .claude/commands/sofa-verify.md and follow it for <d>".
5. **Subagents**: Agent/Task spawning works in -p (main session). A subagent cannot spawn subagents - so sofa-runner as a
   subagent can't, but `claude -p --agent sofa-runner` runs it as the main thread (flag `--agent <agent>` exists) and it then
   could. Same trick for a single agent: `claude -p --agent sofa-verifier "date <d>; run_id <id>; write your report to: ..."`
   or `--agent sofa-analyst-football "<exact prompt>"` - lets the panel do all (a) orchestration itself and pay only for the
   agent. Check that frontmatter `model`/`skills`/`omitClaudeMd` are honoured under `--agent` (not verified here); else pass
   `--model sonnet --effort medium`.
6. **maxTurns**: `claude --help` (2.1.337) lists no `--max-turns`; use `--max-budget-usd` as a hard cap; agents' frontmatter
   maxTurns apply when spawned via Agent tool.
7. **Background work**: the commands start `rebuild_day.py` with `nohup ... &` and poll the log "with short calls, no sleep";
   sofa-day launches the settler with `run_in_background: true` in a main session. In -p the session ends when the model ends
   its turn - a model that ends "waiting" leaves the job orphaned (nohup survives, but merge/rebuild follow-ups never run);
   polling burns turns/tokens for 10-42 min (rebuild) or 2.5-3 h (RESOLVE..COUPON). Strong recommendation: the panel runs
   every script step (rebuild, pipeline, merge) itself and calls `claude -p` only for the (b) steps.
8. **Stream-json**: `--output-format stream-json` (+ `--verbose` usually required with -p stream-json), `--include-hook-events`
   to see the report_check bounces, `--forward-subagent-text` to see analyst text. The agents' final message is <= 12 lines
   with the report path actually written - parse the path from it (it can re-suffix `_r<n>`), or glob newest
   `<d>_analiza_*` / `<d>_weryfikacja*` by mtime.
9. **Memory**: a `claude -p` main session in the repo loads CLAUDE.md and the auto-memory MEMORY.md (operator rules like
   "/kupon judge each report" and "never hand over an unread leg" live only there - agents with omitClaudeMd do not get them).
10. **Concurrency**: never two merge_reads at once; settle before the build (shared bridge, `database is locked`); one heavy
   job at a time (OOM memory note). The panel must serialise.
11. User-level iTerm hooks fire on every event in headless runs; harmless unless the script assumes iTerm.
