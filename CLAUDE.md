# Working agreement - `bet`

The main session's working agreement (operator + developer). It describes the
system **as it is now**: one pipeline, `sofa`, and one coupon a day. It is not
a changelog: a rule change edits its section; the story lives in
`docs/sofa/history/` and git. The sofa agents do **not** load this file
(`omitClaudeMd: true`); their contract is the `sofa-pipeline` skill.

**Before proposing or changing a model, curve, switch or refit, read
`.claude/skills/sofa-pipeline/references/model-state.md`** (every switch with
its date, measurement and evidence; installed fits; measured and declined;
open questions; ledger epoch groups). Full command catalogue:
`.claude/skills/sofa-pipeline/references/commands.md`.
The rule sections in full (artifacts, fixtures, confidence, what prints,
measured sports, settlement, every entry-point option):
`.claude/skills/sofa-pipeline/references/coupon-rules.md` - this file keeps
them in short.

## The pipeline: `sofa`

Sofascore statistics, Superbet prices, one coupon a day for every sport -
football, tennis, hockey, basketball, volleyball, CS2. The product of a day is
**`runs/sofa/<date>/KUPON_<date>.pdf`**, rendered from **`11_coupon.json`**.

```
BOARD → RESOLVE → OFFER → SAMPLES → OFFER → SHEET → COUPON
                                          ↘ CONFIDENCE ─────────────┐
   SHADOW / CS2 → SPORT_IDENTITY → SPORT_CONFIDENCE ────────────────┤
                                   COUPON_ASSEMBLY (11_coupon.json) → PDF   ★ the product
   in a rebuild, before CONFIDENCE: FIXTURE_CHECK
   in a live rebuild, first:        LATE_RESOLVE (new fixtures only → OFFER/SAMPLES/SHEET --event-ids)
   in a rebuild, on a sample switch: SAMPLES/SHEET --event-ids for open fixtures (rebuild_plan 1c)
   deliberately separate:           SETTLE → FIT
```

Order: `DEFAULT_SEQUENCE` in `scripts/sofa/run_pipeline.py`. There is no other
pipeline and no other coupon. `DISCOVER`, `ENRICH`, `ANALYZE`,
`MARKET_CONTEXT`, `TIPSTERS` do not exist here; discovery is BOARD, and it asks
the bookmaker.

Reference (Polish): `docs/sofa/PIPELINE.md` every stage, field and gate;
`docs/sofa/RUNBOOK.md` the day's order and "what if"; `docs/sofa/AGENTIC_FLOW.md`
agents and hand-offs; `docs/sofa/CONFIG.md` config files and the refit loop.

### Artifacts of a day (`runs/sofa/<d>/`)

Every file with its fields: `coupon-rules.md` "Artifacts of a day".

| file | what it is |
|---|---|
| `08_confidence.json` / `08_confidence_sports.json` | football / tennis legs (SETTLE's and the refit's input) / hockey, basketball, volleyball, CS2 legs, with confidence and gates |
| `11_coupon.json` | **the coupon**; read it through `confidence.coupon_artifact()` |
| `KUPON_<d>.pdf`, `printed/<ts>.json`, `12_printed.json` | the product and its append-only print record (a rebuild locks from the first print) |
| `KUPON_<d>.html` | the same legs as a filterable page, one collapsible block per match (`bet.sofa.coupon_html`) - a **view**, not a coupon; written after every PDF (HTML failure: PDF kept, exit 1) |
| iCloud `Kupony/<DD.MM.YYYY>/` | the operator's copy of pdf + html, replaced on every render of the day's own coupon (`bet.sofa.icloud_sync`); failed copy = PDF stage PARTIAL; `day_status.py` `icloud` WARNs on a difference |
| `13_results.json` | settled result of every printed position, the ledger's grades (`mark_coupon_results.py`) |
| `reads.json`, `vetoes.json`, `read_requests.json` | analysts' per-leg verdicts, vetoes, the operator's extra positions |
| `analyses.json`, `analyses_slip.json` | match sections of the coupon's / the chat slips' reports - display / process only |
| `read_set/`, `dossier/`, `h2h.json`, `lineups_prematch.json` | the analysts' inputs (`read_set.py` / `build_slip.py`) - **display only**, never a gate, never written to the cache |
| `late_resolve.json`, `fixture_status.json`, `sport_fixtures.json` | late RESOLVE passes, FIXTURE_CHECK's starts, pinned sport ids |
| `unmapped_prices/`, `stat_section.json`, `runs/sofa/paper/` | records read by nothing the coupon reads (unread markets, the "Rynki statystyczne" display section, paper tests) |
| `06_coupon.json` | the priced VALUE selector - **not the coupon** |

## How the coupon is built

**Confidence comes from the statistics; the price is only the condition for
the bet and may only lower a confidence.** Yardstick (operator): the statistics
must tell a good 1.20 from a bad 1.20, in every sport alike, and nothing that
could win is cut by name.

**Core rule (operator, 2026-12-04): the repo exists for the strongest
statistical forecast of every market in every sport** - counts, totals,
trends. An improvement is judged by how well it forecasts the statistic
against the outcome, out of sample (expected count vs actual, calibration,
log loss, discrimination within a price band; per sport and family). Price,
tax and ROI come second, never the headline nor the reason to drop a
statistical improvement. The hard rules stand (the price gates a print, no
parlay price, no stake sizing).

This section is the rules in short. **Before changing, measuring or
explaining one of them, read its section in
`.claude/skills/sofa-pipeline/references/coupon-rules.md`** (grep the switch or
module name) and the switch's entry in `model-state.md`.

### Fixtures (RESOLVE)

A board entry becomes a fixture only when both sides agree with one Sofascore
game (name, opponent, start window, Superbet's side order, gender, squad
level - never reserves / youth for the first team). Football's fallbacks
(reserve / youth retry, searched anchor, squad-level alias, short-name search,
each measured with 0 wrong picks) mark the fixture `identity: FUZZY` and are
never cached as a verified name.

### Confidence

- **Curves are fitted on the history** of events and statistics, replayed as
  of each match with the estimator SHEET prices with today; our settled days
  are an audit of a curve, never its source (`LIVE_ONLY_CURVE_REFUSED`).
- **Curve files:** `config/sofa_confidence_calibration.json` (football /
  tennis), `config/sofa_sport_confidence_calibration.json`; a day reads the
  staged `.next.json` / `.next.<YYYY-MM-DD>.json` with the latest
  `effective_from` <= it and the build clock (`confidence.calibration_path_for`,
  `sport_confidence.calibration_path_for`). **An edit for a coming day goes
  into a new dated staged file (complete on its own, carrying the earlier
  staged keys), never into the installed file or a file a built day reads.**
  Overlays read only under their switch: tennis point / handicap curves,
  football simulator curves, volleyball rally / set1-match curves, the 33
  per-line football curves (`bet.sofa.line_curves`).
- SHEET keeps the price out of `p_central`; the rating's `forecast_p` is shown
  beside it, uncalibrated, never a gate.
- **Line evidence** (`bet.sofa.line_evidence`, refitted every morning by
  `refresh_line_evidence.py`, which never touches a curve): confidence = the
  lowest of the curve lowered by the key's offset (never above 0; football /
  tennis / hockey by the leg's curve - 1/odds bucket, `PRICE_GAP_OFFSET`) and
  the price-band cap. A key without a curve reads the Wilson bound of its own
  lines / design effect, else `NO_LINE_EVIDENCE` - **wait for a measurement,
  not a name.**
- **Switches live today** (dates, measurements, flags in `coupon-rules.md` /
  `model-state.md`): football - referee, closeness (cards out of it from
  11-10, refit `--cards-closeness-off`), player share, player coverage
  (10-21); sample integrity per family, conflict cut, awarded results out
  (10-30, refit `--awarded-excluded`); joint side chain (10-28); minute
  simulator (11-06 17:30Z); season table per family (11-07, 35 families);
  schedule term (11-09 11:30Z); per-family sample window for five centres
  (12-04 15:00Z, `FOOTBALL_SAMPLE_WINDOW`; fouls_1h_total from 12-05);
  player tackles centre shrink with its own curves (12-08,
  `PLAYER_CENTRE_SHRINK`).
  Superbet's goals-and-corners ";" statements (one odd, never a product; the
  simulator) and the tennis lead after 2 / 4 / 6 games (point model), each on
  its own curves (12-25 12:30Z, `FOOTBALL_CORNER_COMBOS`, `TENNIS_AFTER_GAMES`).
  Shots / fouls / offsides joints on the marginal centres with their own
  curves (12-10, `DERIVED_MARGINAL_CENTRES_V2`).
  Stat-market audit (12-08 15:00/15:20Z, 12-08 mixed): team shape gates lifted per
  measured key (`TEAM_SHAPE_GATES`), extra-time matches in football samples on their
  90 minutes (`EXTRA_TIME_SAMPLES`).
  Line evidence gap offset K 800 (12-08, `PRICE_GAP_SHRINK_K_800`;
  football / tennis / hockey; K by the day, never by the file); basketball
  on the gap offset and bb / vb / CS2 offset only on curve >= 0.70 (12-08,
  `BB_PRICE_GAP_OFFSET`, `LINE_EVIDENCE_OFFSET_SCOPE`).
  Tennis - rating score winner (10-24), point model (11-06, 20 keys),
  per-set handicap from the point model (11-06 17:30Z), ITF decider format
  by round and its soft format in games totals (12-05). NBA player
  form (12-04 14:45Z), NBA quarter shape (12-04 16:30Z). Coded and off:
  `HK_LATE_GOAL_IN_MEAN`, `CS2_DECIDER_MAP_POSTERIOR`, `FIRST_GOAL_NB_EXACT`.

### What prints

- **A leg prints** when confidence >= 0.70, confidence x odds >= 0.90, ladder
  (group) margin <= 15% (`COUPON_PROFILE`), not ODDS_TOO_LOW, not started,
  fresh price (STALE_PRICE otherwise; a moved price re-prices the leg). Every
  passing single prints - no page limit.
- **Floor 0.60** (`epochs.leg_floor`, leg carries `floor_rule`, never joins a
  builder, C2 audits its own floor): tennis `games_total` / `sets_total`
  (11-05 17:05Z) and four simulator keys (11-06 17:30Z).
- One-sided legs (no overround) print as singles only on their own market's
  history curve with n >= 300; player shape gates need `PLAYER_MIN_SAMPLE`
  (5) and mark `player_sample_rule`.
- **Refusals named on the row:** `CROSS_LEAGUE_UNLINKED`, `NO_CLASS_CURVE`,
  `NOT_SETTLEABLE` (refitted every morning), K13 / K13b, `SAMPLE_CROSSES_SEASON`,
  `LINE_OUTSIDE_FIT`, `BEST_OF_FIVE_NOT_MODELLED`, `NO_LEAGUE_RATE` /
  `FRIENDLY_FIXTURE`.
- **Start clock** = earliest of RESOLVE's and Superbet's clocks, replaced by
  FIXTURE_CHECK's fresh start; Superbet's start signal counts as started; a
  postponed / cancelled printed match is FIXTURE_NOT_AS_SCHEDULED.
- **Annotations only** - shown, never a gate, not in `read_value`: peer
  choice ★, stakes / group stakes, `price_gap` (confidence above the price -
  such legs realise about at their price), `rating_market_gap`,
  `lesser_loss` / `pewna`, the read `stability` label, Superbet's words.
- **Bet Builders:** one per fixture by best `combined_probability`; sofa never
  prices a builder ("kurs buildera: sprawdź na ekranie Superbetu").
- **Assembly** (`build_coupon.py`): by confidence, then start; a leg printed
  before its start stays (locked), a removed one stays removed; **one event,
  one leg** (`SAME_EVENT_DEDUP`, 11-08).
- **Reads on request** (11-02): `/sofa-day` prints without analysts; reads come
  from `/sofa-analyze` or `/kupon`. Read set = the 20 best-value matches
  (sticky from 11-25: a member stays until its start; a match nearer than
  `READ_SET_ENTRY_CLOSE` 30 min never enters), every printed builder leg,
  `read_requests.json`. WATCH / NO_BET in `reads.json` or the automatic
  `MODEL_ABOVE_OWN_SAMPLE` moves a leg to `removed_by_reads` (graded apart);
  from 2026-12-02 00:00Z (`READ_REMOVALS_ANNOTATE`, ledger "od 12-02") a read
  or veto removes only on a real `DEFEKT:` (a veto also as
  `SAMPLE_UNINFORMATIVE`) - any other stays printed as `read_flag`, an
  annotation (T-READ-FLAG-FORWARD; judgement removals 10-27..11-30 ROI +9.2%
  vs -4.7% kept). Every sofa agent runs on Opus 5.6 (from 12-23). A
  removal names a dated fact newer than the price (`[WEB: ..., publ. ...]`),
  an artifact defect (`DEFEKT:`), or - a WATCH only, checked by the code - a
  football `RYNEK:` driver row or a tennis `KRECZ:`; h2h, form, table, a
  model-sample gap, `price_gap` never remove a leg. From reports of
  2026-12-02 (`report_check.STRICT_REMOVALS_DATE`, harness audit) a removal
  names its leg (no null market / subject / direction), its web facts are
  published D-1 or later, and a match-wide null KEEP is refused. The hook
  sends a shallow report back; `merge_reads.py` refuses an unchecked one.
- **Day start:** `/sofa-day` by ~05:30-06:30Z (`day_status.py` `start` WARNs).

### Measured sports (hockey, basketball, volleyball, CS2)

SHADOW / CS2 snapshot -> SPORT_IDENTITY pins the Sofascore id before the start
-> SPORT_CONFIDENCE reads the sport calibration (fitted without prices),
corrected by line evidence. A sport's day runs to D+1 05:00Z; legs after
midnight print only through the operator's **manual evening rebuild**
(`rebuild_day.py --date D`, ~20:00-21:00Z). The entity map never overwrites
(conflicts queued; `config/sofa_entity_aliases.json` is manual only). History
stays current through `refresh_sport_history.py`. A sport without a usable
calibration is `NOT_CALIBRATED` (exit 1, the rest builds). Models, markets,
identity rules and grading per sport: `coupon-rules.md` "Measured sports".

## Settlement and the ledger

- **Refunds** (0 u., `settle.REFUND_REASONS`): postponed past 23:59 of the day
  after the offered start, local time at the venue (`settle.void_deadline`),
  brought forward > 48 h, awarded, retired, walkover, cancelled. An abandoned
  match is not graded yet.
- Football: goals on `normaltime`; after extra time (2026-12-04) a count is
  1ST + 2ND where the payload splits ET1 / ET2 and its periods add up
  (`metrics.regulation_statistic`; ALL only stays `EVENT_NOT_FINISHED`), cards
  regulation-time only, player props still the whole match; samples still skip
  these matches; bench cards do not count; a finished `/event` re-fetch
  never degrades a cached score (`bet.sofa.detail_guard`). Player props grade
  from the player's own squad; did-not-play / not-started legs are refunds.
- Sport legs grade at the printed price against the pinned id; statistic gaps
  close later via `resettle_sweep.py` every morning.
- **Results on the coupon** (`record_results.py` -> `mark_coupon_results.py`
  -> `build_coupon_pdf.py --with-results`): display only, the ledger's grades,
  never a print.
- **Ledger** (`runs/sofa/ledger/results.jsonl`, `audit_ledger.py`): the
  coupon, the read-removed legs and each sport side by side, never pooled;
  re-run after any `regrade_settled.py`; exit 1 on a `MISMATCH`.
- **Comparability:** a refit install or an epoch switch starts a new epoch; a
  switch moved into a built day makes the day mixed (its own group). Groups
  (`audit_ledger.EPOCH_GROUPS`, model-state.md (f)) are never pooled.

Every detail (graders, deadlines by city, NCAA halves, golden sets, players):
`coupon-rules.md` "Settlement and the ledger".

## Changing the pipeline

The shape above stays; it is improved, not rebuilt.

1. **Measure first.** A change comes with a measurement on settled rows or
   history (match bootstrap, out of sample) or it is a suspicion. `measure_*.py`
   scripts are read-only evidence.
2. **Correctness fixes** (a misgrade, a wrong mapping, a crash) go live at once,
   with a test.
3. **Anything that changes what prints** gets a switch in `bet.sofa.epochs`,
   by default effective from the next day's 00:00Z. Only the operator moves it
   earlier, to an exact time (the day is then mixed and says so); never on
   your own mid-day.
4. **Refits and calibration fits** (`prepare_refit.py`, `fit_*`) run on a
   **copy** of the database (SQLite `VACUUM INTO`, then `--db-path <copy>`
   with `--without-db-backup`; scratch in `data/refit_<date>/`), never
   against live rows, so the daily loops stay up. `install` runs
   `tests/sofa` and restores on failure. Installing changes what prints, so
   it needs the operator's go - and no refit without it, mid-day included.
   **Standing go for the 2026-10-13 audit** (operator, 2026-10-13;
   `docs/sofa/history/AUDYT_RYNKOW_KONTEKST_2026-10-13.md`, "Decyzje
   operatora"): while implementing that audit a switch may be turned on by
   the implementing session when the out-of-sample measurement is better with
   an interval excluding zero, `tests/sofa` pass and a report is written; a
   refit carrying the audit's fixes may be installed without a further go,
   also into a day already built - then at an exact UTC time, the day is
   mixed and says so, printed legs stay locked, and the ledger opens a new
   epoch. Nothing else is covered by this go.
5. **Every fix ships a test** in `tests/sofa/` (offline, fast); run the gates.
6. **Update this file's section** (or model-state.md for a switch / fit /
   measurement) and the Polish doc in `docs/sofa/`; a run or a night gets a
   report in `docs/sofa/history/`.

A refit replays every rule the installed curves carry
(`fitted_from.replay_rules.flags` of `config/sofa_confidence_calibration.json`:
today the 10-16b flags plus `--goals-stretch --count-stretch --player-stretch`;
from 2026-10-30 also `--awarded-excluded`, which `install` requires while
`AWARDED_EXCLUDED` is on) and never `--tennis-serve-markets` / `--tennis-aces-opponent` (model-state.md).
Every SHEET row carries `config_sha` (`bet.sofa.sheet_config`, the fitted
files SHEET reads); a sheet priced on other constants gets a `CONFIG_CHANGED`
note but is **not** re-run - an install is undated and never goes into a built
day without a go; with one, `run_pipeline.py --only SHEET` by hand. Curves need
nothing (CONFIDENCE reads them on every rebuild). `rebuild_plan.py` re-runs SHEET
itself when a switch is on for the day and the build clock and a row of its
sport lacks the switch's marker (a sheet without that sport never re-runs).
The coverage audit's P1 / P3 / P5 / P14 carry no such marker: a 10-24
SAMPLES / SHEET built before 00:00Z stays on the old rules, and moving one of
them into a built day needs SAMPLES / SHEET re-run by hand - rebuild_plan
will not see it. Their curves are
not replayed: `prepare_refit.py` warns on install (`replay_switch_warnings`)
while P1 / P3 (football) / P5 / P14 is on, `fit_sport_confidence.py` for P7 /
P13 (`fitted_from.unreplayed_switches`); neither refuses.

Daily loops spawn each step through `run_pipeline.py` (fresh code per step);
only the loop's own orchestration is old code until it ends - a loop started
before a code change runs its old steps until it ends.

## Entry points

Every option of each: `coupon-rules.md` "Entry points (every option)".

| you want | use |
|---|---|
| a full betting day - D-1 settled and recorded, the coupon + PDF, verification (no analysts - on request) | `/sofa-day [dzisiaj\|wczoraj\|YYYY-MM-DD]` |
| the analysts' read of an existing coupon ("dodatkowo: <pozycje>", "okno 14-17", "sekcja") | `/sofa-analyze` |
| coupon + PDF from artifacts on disk (`rebuild_day.py`) | `/sofa-rebuild` |
| adversarial verification of a built day | `/sofa-verify` |
| settle D-1 and decide about constants | `/sofa-settle` |
| price a slip the operator screenshotted | the `bet-slip-audit` skill |
| a chat slip (AKO) to a target price from the day's coupon - the least-loss flow (no flow clears zero after the 12% tax): the fewest legs reaching the target, then the best chance; each leg read, a refused leg replaced and read; money line 0.88 x 0.960^n - 1, never a return from our confidence | `/kupon 11-13 [~4] [x2] [3 nogi] [buildery] [pewny]` |
| check the operator's own Bet Builder from a screenshot | `build_slip.py --date <d> --check "<mecz>\|<rynek>\|<wybór>" [--check ...] [--screen-odds X]` (read-only) |
| the basketball handicap paper test (sofa-day 1c; report only at n >= 300) | `paper_bb_handicap.py --date <D-1> --pending --report` |

## Commands

Python runs as `PYTHONPATH=src:. .venv/bin/python ...` (3.12; `.venv/bin/pip`
belongs to 3.14 - install with `.venv/bin/python -m pip`). Exit codes: **0 OK,
1 PARTIAL, 2 FAILED**; PARTIAL on RESOLVE / OFFER / SAMPLES is a healthy run.
Everything else (single stages, refit, backfill, measurement):
`.claude/skills/sofa-pipeline/references/commands.md`.

```bash
.venv/bin/python scripts/sofa/ensure_bridge.py                                   # always first
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d>        # the day
PYTHONPATH=src:. .venv/bin/python scripts/sofa/rebuild_day.py --date <d> [--dry-run] [--skip-audits]   # THE rebuild, never stage scripts by hand
PYTHONPATH=src:. .venv/bin/python scripts/sofa/day_status.py --date <d>         # status, no network; 0 / 1 WARN / 2 broken
PYTHONPATH=src:. .venv/bin/python scripts/sofa/read_set.py --date <d> --unread  # legs still needing a read
PYTHONPATH=src:. .venv/bin/python scripts/sofa/merge_reads.py --date <d> --report <md>   # merge an analyst / verifier report
PYTHONPATH=src:. .venv/bin/python scripts/sofa/refresh_line_evidence.py --before <D>   # every morning after D-1 is recorded, before D's CONFIDENCE (sofa-day 1a)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/record_results.py --from <D-8> --to <D-1>   # ledger + results on the coupon
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_ledger.py --from <d> --to <d>   # the ledger by epoch group
```

The loops (`shadow_daily.py`, `cs2_daily.py`) run `ensure_bridge.py` before
every SPORT_IDENTITY (`cs2_daily.identity_steps`; 10-20 lost 10 h of
identities to a dead bridge) and start `capture_closing.py` for their date; `day_status.py` WARNs `loop:capture_closing` when it is missing. A
loop step past `cs2_daily.STEP_TIMEOUT_S` (6 h) is killed with its process
group (`STEP_FAILED TIMEOUT`). `day_status.py` also WARNs on sport identity
(any BRIDGE_ABORTED, or below hockey 85% / basketball 75% / CS2 45% /
volleyball 25% with >= 10 events).

**Gates before a commit**
```bash
.venv/bin/python -m pytest tests/sofa -q
.venv/bin/python -m ruff check src/bet/sofa scripts/sofa
.venv/bin/python -m mypy --strict --no-incremental src/bet/sofa scripts/sofa   # a stale mypy cache gives false errors
PYTHONPATH=src:. .venv/bin/python scripts/sofa/check_test_registry.py
```

## Hard rules

- **The PDF rendered from `11_coupon.json` is the coupon.** Reporting
  `06_coupon.json`, `p_bar` or `08_confidence.json` as the coupon inverts the day.
- **Never invent** a number, a fixture, a price or an availability.
- **Never print a combined / Bet Builder / parlay price**, and never present
  `odds_if_product` as one - Superbet does not price a slip as the product of
  its legs (measured markup 8.8-19.6%).
- **No stake sizing, no automated placement.** The stake is the operator's.
- **A slip assembled in chat is not a coupon and has no gates - so say no
  first.** When the operator asks for N slips, a target price or disjoint
  slips and the day supports fewer, say so in the first line ("dzień cienki -
  masz jeden kupon" / "dziś żadnego") instead of filling the request with
  weaker legs. "Supports" = legs standing on their own statistics and the
  analysts' reads: each leg's measured chance is its confidence (which carries
  its line evidence), never above its price: min(confidence, 1/odds), a leg of
  any sport (`price_gap` or not); a leg a read refuses is out. No market family is preferred or counted - the
  families' record "on the plus" was removed by the operator 2026-10-31 ("the
  pipeline exists to analyse deeply and stand on statistics"). Every table the
  operator may stake from carries that measured chance with 1/odds beside it -
  in **every** re-summary - and no "na minusie" label (operator 2026-10-15: a
  leg below its price is by design). The product of confidences is never the
  headline.
- **A leg proposed in chat is named in Superbet's words** - its
  `superbet_market: superbet_selection` from `11_coupon.json`
  (`bet.sofa.superbet_names.names` for a leg of another artifact), never a
  paraphrase like "Seattle +1.5 w 3. tercji" ("+1.5" beside "Poniżej 1.5" is a
  misclick).
- **Never read, echo or log `.env` values.**
- **Curves are fitted on the history of events and statistics** (operator:
  "nasze źródło to historia statystyk"), replayed as of each match with the
  estimator the sheet uses today. Our settled days are an audit of a curve,
  never its source; line evidence only lowers, and any number it holds is
  reported as measured on N days.
- **Never re-fit or install constants or calibrations without the operator's
  go**, and never into a day already built (except the 2026-10-13 audit's
  standing go, "Changing the pipeline" 4): a refit runs on a copy of the DB,
  installs only after `tests/sofa` pass.
- **A pooled number must say what it pooled across.** Friendlies are out of
  samples and ratings (`bet.sofa.comparability` is the one "does this past
  match count" rule). "History is thin" is not an argument before
  `backfill_listings.py` has run.
- **Never strip `UNFITTED_CONSTANTS`** from a row or a report.
- **Sofascore and Superbet only** - no other data provider in the pipeline.
  Superbet `190` (virtual football), `75` (e-football), `157` (e-hockey) and
  `70` (e-basketball) are simulations - never add them.
- A settled result is a fact about the day, **not about the decision that made
  it**. "It won" never enters the reasoning for the next one.

## The bridge (Sofascore through a real browser)

- **`MIN_INTERVAL_MS = 350` in the userscript is the safety mechanism and is
  never lowered.** It paces each connection; capacity comes from more tabs,
  never a faster tab.
- **Open the windows with `launch_bridge_browser.py`;** they may be minimised.
  Its launch flags stop Chrome clamping a hidden page's timers to >= 1000 ms
  (~1 req/s a tab). They are process-creation flags: Chrome must be fully quit
  first; the script refuses otherwise.
- **`SOFA_MAX_CONCURRENCY` is the window count - never below it.** Measured
  2026-09-22, five windows:

  | `SOFA_MAX_CONCURRENCY` | achieved | p50 | p90 |
  |---|---|---|---|
  | 3 | 0.15 req/s | 20,138 ms | 20,162 ms |
  | **5** | **11.67 req/s** | **354 ms** | **620 ms** |
  | 8 | 11.72 req/s | 668 ms | 704 ms |
  | 12 | 11.66 req/s | 1,010 ms | 1,056 ms |

  Above the window count only latency grows (queue depth -> `STALE_PRICE`);
  below it the bridge collapses. Change it together with `--windows` and
  re-run `measure_bridge_capacity.py`.
- **`SOFA_TARGET_RPS` sits above what the tabs serve** (5 x 2.86 = 14.3 req/s,
  so 20). A starved bucket idles the tabs.
- **Measure the round trip, not the wall clock around the client** - the token
  bucket is inside the client; use `p50 net` from `measure_bridge_capacity.py`.
- **Refusals happen** (403 bursts during long runs at full width). Backfills
  run short and resume; a refusal means slow down - never refresh tokens
  pre-emptively to outrun it.
- **Superbet has a breaker too:** 3 failures (403 / 429 / 5xx / timeout; a 404
  is an answer) open it (`SOFA_BREAKER_*`). OFFER keeps the unasked fixtures'
  old entries (CONFIDENCE refuses them STALE_PRICE); an all-refused SHADOW /
  CS2 snapshot is FAILED.
- `SOFA_NOW` freezes `timeutil.now()` for as-of replays only; `run_pipeline.py`
  refuses it.

## Session economy

Cost = context x turns. Measured 11-01..11-30 (Opus 5.5 list prices, cache
included, ~$1,540): general-purpose subagents 34%, main sessions 24%, football
analyst 21%, verifier 7%, tennis analyst 6%, the rest 8%. Keep them small:

- **Delegate** multi-file reading, measurement and verification to a subagent;
  only its conclusion comes back. Do not re-read what it read.
- **Never `cat` a big JSON or log.** Filter with `jq` or a Python one-liner,
  `head` / `tail` logs, write big outputs to a file and `grep` it; read only the
  rows of the legs in question.
- **One task per session.** Start a fresh session for the next task rather than
  carrying a long context into it.
- **One phase per subagent.** A delegated job longer than ~150 turns is split:
  the agent writes its state to a file in the scratch dir and a fresh agent
  continues from it (one refit agent ran 1,209 turns on a growing context,
  ~$99, 6% of November). A long run (refit, replay, backfill) goes to the
  background and is waited on with Monitor, never polled turn by turn.
- Every sofa agent pins `effort` and `maxTurns` in its frontmatter
  (`tests/sofa/test_harness_budget.py`); CLAUDE.md stays under 30 KB - the
  detail goes to `coupon-rules.md`.
- `.claude/settings.json` caps auto-compaction at 400k tokens
  (`autoCompactWindow`).
- **Agents do not load this file.** A rule an agent must obey goes into the
  `sofa-pipeline` skill (or the agent's own file) too.

## Working style

- **Evidence or it did not happen.** A claim about the pipeline names the file
  and line, or the artifact and field. An unmeasured statement is marked as a
  suspicion.
- **A skipped check is named.** If a run went clean, a guard was *not tested* -
  never "it works".
- **Check a subagent's numbers** when you can check them locally.
- Live runs are deliberate: hours of bridge time, visible to a third party's
  production API.

## Language and repository

Operator-facing documentation in `docs/sofa/` is **Polish** (so are the
analysts' reports). Code, tests, this file and the `.claude/` contracts are
**English**. `data/sofa.db` is the only working database. The slip calculator
is `scripts/sofa/audit_slip.py` (`bet.sofa.slip_audit`); the operator's builder
method is `docs/sofa/SUPERBET_BET_BUILDER_METHOD_v3.md`.
