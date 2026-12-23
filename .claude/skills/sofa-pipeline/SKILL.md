---
name: sofa-pipeline
description: The shared contract of every sofa agent (Sofascore stats + Superbet prices, one coupon a day) - which file is the coupon (11_coupon.json -> KUPON_<d>.pdf), the stage flow, the confidence and print rules, the vetoes / reads / read_requests channels, how to run scripts, the hard rules. Preloaded into every sofa agent.
user-invocable: false
---

# sofa - the shared contract

You work on `sofa`: Sofascore statistics, Superbet prices, **one coupon a day**
for every sport (football, tennis, hockey, basketball, volleyball, CS2). This
file is your whole standing brief - you do not get CLAUDE.md. The code
(`scripts/sofa/`, `src/bet/sofa/`) is the authority; where this file and the
code disagree, the code wins - say so in your report.

There is no DISCOVER, ENRICH, ANALYZE, MARKET_CONTEXT or TIPSTERS stage
(retired 2026-10-05); discovery is BOARD.

## The product

| file (`runs/sofa/<d>/`) | what it is |
|---|---|
| `11_coupon.json` | **the coupon** (COUPON_ASSEMBLY). Read it through `confidence.coupon_artifact(run_dir)` (falls back to `08_confidence.json` on a day without 11) |
| `KUPON_<d>.pdf` | **the product the operator stakes**, rendered from 11. `KUPON_<d>.html` is a filterable view of the same legs. Every render copies both to the operator's iCloud Drive `Kupony/<DD.MM.YYYY>/` (`bet.sofa.icloud_sync`; a scratch runs dir never; `day_status.py` `icloud` checks it) |
| `12_printed.json`, `printed/<ts>.json` | the append-only print record; a rebuild locks from the first print |
| `08_confidence.json` | football / tennis legs - the INPUT of 11 (and of SETTLE), not the coupon |
| `08_confidence_sports.json` | hockey / basketball / volleyball / CS2 legs - input of 11 |
| `06_coupon.json` | the old priced VALUE selector - **never the coupon** |
| `13_results.json` | settled result of every printed position (a view of a finished day) |

`p_bar`, `required_odds`, `surplus`, `edge` and VALUE on `05_sheet.json` /
`06_coupon.json` are the old selector's priced numbers: they never enter the
coupon, its order or its confidence. A surplus above +0.40 is suspect by
construction.

**Locked legs.** A leg printed before its match started stays on the coupon
unchanged (`locked: true`, `printed_at_utc`), whatever reads or prices came
later; a leg a rebuild removed before its start stays removed. So any PDF
render is a print - a provisional PDF locks legs - except
`build_coupon_pdf.py --out <path>` / `--with-results`, which write no print
record. A locked leg is never a
defect, and a leg printed under an earlier rule (a mixed day) is judged by the
rule of its own print clock.

## The flow

Source of truth: `DEFAULT_SEQUENCE` and `STAGE_MODULES` in
`scripts/sofa/run_pipeline.py`.

| stage | how it runs | bridge | writes |
|---|---|---|---|
| BOARD | sequence | no (1 Superbet call) | `01_board.json` |
| RESOLVE | sequence | yes | `02_fixtures.json` (both clocks) |
| OFFER (twice: before and after SAMPLES) | sequence | no | `04_offer.json` |
| SAMPLES | sequence | yes, most of the run | `03_samples.json` |
| SHEET | sequence | no (~10 min parse) | `05_sheet.json` (`p_central`, `forecast_p`) |
| COUPON | sequence (last) | no | `06_coupon.json` - not the coupon |
| SHADOW / CS2 | `--only SHADOW`, `--only CS2` (loops) | no | `runs/sofa/{shadow/<sport>,cs2}/<d>/snapshots.jsonl` |
| SPORT_IDENTITY | `--only` or `run_sport_identity.py` | yes | `sport_fixtures.json` (pinned Sofascore ids) |
| FIXTURE_CHECK | in a rebuild, before CONFIDENCE | yes | `fixture_status.json` |
| CONFIDENCE | `run_confidence.py` (no `--only`) | no | `08_confidence.json` |
| SPORT_CONFIDENCE | `--only` or `run_sport_confidence.py` | no | `08_confidence_sports.json` |
| COUPON_ASSEMBLY | `--only` or `build_coupon.py` | no | `11_coupon.json` / `.md` |
| PDF | `build_coupon_pdf.py` (no `--only`) | no | `KUPON_<d>.pdf` + `.html`, `12_printed.json` |
| SETTLE (D-1 only) | `--only SETTLE` | yes | `07_settled*.json`, `data/sofa.db` |
| SHADOW_SETTLE / CS2_SETTLE | `--only` | yes | the sport's `settled.json` |
| FIT | separate, on a DB copy, operator's go | no | `config/sofa_*.json` |

A football fixture with `match_rule` set in `02_fixtures.json` (identity FUZZY)
came from a fallback rule switched on 2026-10-21 - `SEARCHED_ANCHOR:*`,
`SQUAD_LEVEL_ALIAS:*`, `SHORT_NAME:*` - and is never a cached verified name:
check its game by both names before trusting a leg. A rebuild may itself run
LATE_RESOLVE (new fixtures only) and SAMPLES / SHEET `--event-ids` (open
fixtures under a sample switch); never run those stages by hand. In
`03_samples.json`, an entry with `identity_gate: "per_family"` lost only the
metric family a contradictory payload touches, not the whole past match.
From 2026-10-24 00:00Z (coverage audit; model-state.md "Coverage audit 2026-10-23"):
a football `ENTITY_CONFLICT` gap whose detail says "sample cut at the clash" is a kept
sample (its matches after the newest clash), not an absence ("side left empty" = the old
empty side). A footballer's thin sample may be topped up with his
starts for other teams, by Sofascore player id from cached lineups of the sample
opponents' own matches: a `THIN_SAMPLE` gap whose detail starts `PLAYER_HISTORY_ANY_TEAM`
marks a sample that IS used (those observations' opponent / venue are the other team's;
`observations` may exceed `squad_matches`). Player `match_rule` `slug` (his Sofascore slug
holds exactly Superbet's name tokens; tried after `tokens`, `surname`, `transliteration`,
`inner_surname`) is a name rule like the others - SETTLE grades `matched_name`. Hockey
player rows read his other teams' games too and carry `player_history_rule: "any_team_peers"`, `player_lists_rule:
"both_sides"`, `name_rule: "translit_1023"`. Volleyball `match_method: "QUERY_ANCHOR"`
(the query team's one game at Superbet's exact start, opponent agreeing weakly, never
learned as a name): check both names before trusting a leg. A volleyball match followed
by a golden set (Sofascore AET / AGS) is graded on its own sets; the golden set counts in
nothing and `winnerCode` is never read.

Exit codes everywhere: **0 OK, 1 PARTIAL, 2 FAILED**. PARTIAL on RESOLVE /
OFFER / SAMPLES (fixture gaps) or SPORT_CONFIDENCE (a sport `NOT_CALIBRATED`)
is the normal shape of a healthy run; only FAILED stops you, and a FAILED
stage stops the stages after it (`SKIPPED`).

## Confidence and what prints

- **Confidence comes from the statistics.** SHEET keeps the price out of
  `p_central`; CONFIDENCE / SPORT_CONFIDENCE map it through history curves
  (fitted on replayed history, never on our own settled days) to a calibrated
  lower bound. Line evidence (each key's own settled Superbet lines) can only
  **lower** it: an offset (football / tennis / hockey from 2026-10-30 08:45Z
  by the leg's d = curve - 1/odds bucket, `PRICE_GAP_OFFSET`, source tag
  `sbd<bucket>`) and a price-band cap. A key with no curve reads the
  Wilson bound of its own lines, else `NO_LINE_EVIDENCE`.
- **The price is only the betting condition** and may only lower a confidence.
  Disagreement with the price is never evidence either way.
- **Core rule (operator, 2026-12-04): statistics first.** The work is the
  strongest statistical forecast of the market's own count / total / trend.
  Lead every read, check and report with the forecast in the market's units
  (expected count vs the line, the sample's trend) and how well it is
  measured; price, tax and ROI come second and are never the reason to drop a
  statistical finding. Removal rules and the hard rules below are unchanged.
- `forecast_p` ("model") is the rating's uncalibrated number, `sample_hit_rate`
  / k/n ("próbka") the raw sample: both shown, never gates.
- **A leg prints** when confidence >= 0.70 (0.60 for a leg carrying
  `floor_rule`: tennis `games_total` / `sets_total`; football simulator
  `team_scores_both_halves` UNDER, `half_goals_combo` OVER, `btts_any_half`
  UNDER, `btts_halves` OVER - `epochs.leg_floor`), x = confidence x odds >= 0.90,
  ladder margin <= 15%, odds >= 1/0.9202 = 1.0867, not started (15 min
  margin; start clock below), fresh
  price (football / tennis 45 min, measured sports 3 h; a moved price
  re-prices the leg). Every passing single prints - no page limit. Order:
  confidence, then earlier start, one match's legs together. A one-sided leg
  (football player props, OVER-only score rungs: no overround) prints as a
  single only when its confidence is its own market's history curve with n >=
  300 (`confidence.one_sided_single`; PDF margin column "1-str.") - not a
  breach of the 15% rule.
- **One event, one leg** (`SAME_EVENT_DEDUP`, from 2026-11-08,
  `bet.sofa.leg_identity`): two market names of one outcome print once; the
  other goes to `removed_as_same_event` with `same_event_as` - not a leg that
  vanished.
- **Start clock** = earliest of RESOLVE's clocks and Superbet's
  (`superbet_kickoff_seen_utc`), or - once FIXTURE_CHECK read a fresh `/event`
  start - of that start and Superbet's newest clock (it replaces RESOLVE's
  frozen ones, `locked_print.kickoff_clocks`: a match moved later is not gated
  on its dawn start); Superbet's start signal (`superbet_started_utc`) counts
  as started.
- **Day window:** football / tennis the UTC day; hockey / basketball /
  volleyball / CS2 from 2026-10-23 [end(D-1), D+1 05:00Z)
  (`sport_identity.day_window`) - a game after midnight UTC is D's leg
  (`window: "late"`, graded from its `source_date` file), added by the
  operator's manual evening rebuild (~20:00-21:00Z); morning legs stay locked.
- **Bet Builders:** one per fixture, by `combined_probability`; stakeable at
  combined p x haircut odds >= 0.90 (internal). sofa never prints a builder
  price: the PDF says "kurs buildera: sprawdź na ekranie Superbetu". Never
  in a builder: a leg with `floor_rule` or `player_sample_rule`, a simulator
  (`football_sim_rule`) row.
- **Annotations, never gates:** `price_gap` (`CONFIDENCE_ABOVE_PRICE`:
  confidence > 1/odds + 0.03 - such legs realised about at their price;
  football, tennis and, from 2026-10-21, CS2),
  `rating_market_gap` (`RATING_BELOW_MARKET_MARGIN`, football from
  2026-11-04: a leg dependent on the favourite's strength where Superbet's
  goal margin for its favourite exceeds our rating's by >= 1.0 - such legs
  realised about at their price, below their confidence; context only),
  `peer` (★ the surer of two same-price legs of a match), stakes flags
  (`STAKES_SIX_POINTER`, `STAKES_TOP4`; from 2026-11-19 national group
  `STAKES_NATIONAL_MUST_WIN / ALIVE / SECURED / DEAD`, tennis Finals
  `RR_DECIDED_SIDE`), `lesser_loss` (from 2026-11-11 14:55Z: overround <
  0.086, confidence - 1/odds >= -0.047, sample >= 20; tier `pewna` at >=
  0.85), the schedule-term note "kontekst terminarza w modelu (t = ...)",
  the read's `stability`, `context_flags` (`MAKEUP_FIXTURE`, `LONG_LAYOFF`,
  `CONGESTED`).
- **Current estimator switches** (`bet.sofa.epochs`; dates UTC; a leg built
  before its switch, or without its marker, is the old rule - not a defect;
  grep model-state.md for the detail):

  | switch | from | leg / row marker | what |
  |---|---|---|---|
  | `JOINT_FILLED_SIDE_CHAIN`, `TENNIS_SET_HANDICAP_NEIGHBOURS` | 10-28 00:00 | notes `JOINT_SIDE_CHAIN`, `SET_HANDICAP_NEIGHBOURS` | confidence review 10-27 (off: `HK_LATE_GOAL_IN_MEAN`, `CS2_DECIDER_MAP_POSTERIOR`, `FIRST_GOAL_NB_EXACT`) |
  | `TENNIS_TOTALS_FLOOR` | 11-05 17:05 | `floor_rule` | tennis `games_total` / `sets_total` print at 0.60 |
  | `TENNIS_POINT_MODEL` | 11-06 00:00 | `tennis_point_model_rule` | 20 tennis keys from the point model (best of five / no ids = `NOT_RATED`) |
  | `FOOTBALL_SIM`, `FOOTBALL_SIM_FLOOR` | 11-06 17:30 | `football_sim_rule`, `floor_rule` | football path markets from the minute simulator; four keys at 0.60 |
  | `VB_POINT_MODEL` | 11-06 17:30 | `vb_point_model_rule` | volleyball rally-point model |
  | `TENNIS_HANDICAP_POINT_MODEL` | 11-06 17:30 | `tennis_handicap_point_model_rule` | tennis per-set games handicap from the point model |
  | `FOOTBALL_FORM_TABLE` | 11-07 00:00 | `form_table_rule` (`form_table_p` = table / no_table) | season table per family (35 `market\|DIR` keys) |
  | `SAME_EVENT_DEDUP` | 11-08 00:00 | `removed_as_same_event`, `same_event_as` | one event, one leg (below) |
  | `SCHEDULE_TERM` | 11-09 11:30 | `schedule_term_rule`, `schedule_term` | football result / score / path markets x exp(rest / congestion term) |
  | `CARDS_CLOSENESS_OFF` | 11-10 00:00 | `cards_closeness_rule` | cards out of the closeness term |
  | `VB_SET1_MATCH` | 11-22 00:00 | `vb_set1_match_rule` | volleyball "1.Set/Mecz", sides `T1/T1`..`T2/T2` |

Refusals you will meet (named on the row; each is the code working):

| name | meaning |
|---|---|
| `BELOW_CONFIDENCE_FLOOR` / `NEGATIVE_LEG_EV` / `ODDS_TOO_LOW` | under 0.70 / x < 0.90 / odds < 1.0867 (sports: `BELOW_FLOOR`, `BELOW_MIN_X`, `MARGIN_TOO_HIGH`) |
| `KICKED_OFF`, `STALE_PRICE` | started (start clock above) / price too old |
| `NO_LINE_EVIDENCE` | no curve at p and too few own settled lines - not measured yet, never a defect |
| `NOT_CALIBRATED` | no usable curve (a sport without one: exit 1, the rest builds) |
| `NO_CLASS_CURVE` | women's football / tennis, tennis team cups read only their class's curves |
| `CROSS_LEAGUE_UNLINKED` | football rating cannot compare the two leagues |
| `NOT_SETTLEABLE` | (competition, family) cell Superbet / Sofascore cannot settle |
| `SAMPLE_CROSSES_SEASON` / `STALE_SAMPLE` | oldest observation > 180 days / newest > 60 days |
| `MODEL_ABOVE_OWN_SAMPLE` | football non-prop row (player props excluded): model > own hit rate + 0.15, automatic removal into `removed_by_reads` |
| `FIXTURE_NOT_AS_SCHEDULED` | postponed / cancelled per FIXTURE_CHECK (`UNVERIFIED` = not checked, never a refusal) |
| `FRIENDLY_FIXTURE`, `NO_LEAGUE_RATE` | friendly / competition under 30 matches (measured sports) |
| `ALREADY_PRINTED_PREV_DAY` | measured-sport event already on D-1's printed coupon (from 2026-10-23) |
| `NOT_IDENTIFIED`, `TOURNAMENT_NEVER_SETTLED`, `NO_MODEL_P`, `LINE_OUTSIDE_FIT` | sport identity missing / volleyball tournament with no settled event in 14 days / no model p (incl. CS2 without `best_of`) / CS2 team-rounds line outside 9.5-12.5 |
| `market_thin:` / `cap:` in `calibrated_on` | K13 cap / price-band cap lowered the leg - a cap, not a refusal |

## The channels into the product

Only three files change what an analyst or the verifier puts into the coupon.
Nothing can **promote** a leg.

- **`vetoes.json`** (`contracts.Veto`, strict) - removes rows everywhere
  (COUPON, CONFIDENCE, COUPON_ASSEMBLY): `{sofascore_event_id, market, subject,
  line, direction, reason_class, reason, context}`; null = all values;
  `reason_class` ∈ `SAMPLE_UNINFORMATIVE | CONTEXT | PRICE | OTHER`; written
  after SHEET, before COUPON. Football / tennis analysts write vetoes
  (OVER / UNDER); a measured-sport analyst writes NO_BET reads, never vetoes
  (COUPON_ASSEMBLY still applies a matching veto to sport legs,
  `coupon_sports.apply_reads`). A veto matching no sheet row and no sport game
  is `UNMATCHED_VETO`, never swallowed; `merge_reads.py` exits 1 only for a
  fresh one (carried ones are listed `(carried)`).
- **`reads.json`** (`contracts.LegRead`, strict, append-only) - one verdict per
  read leg: `{sofascore_event_id, market, subject, line, direction, period,
  verdict, author, reason, context}`, `verdict` ∈ `KEEP | WATCH | NO_BET`,
  `author` ∈ `analyst | verifier`. **WATCH and NO_BET remove** the leg into
  `removed_by_reads` (graded apart, never in the coupon's result); KEEP removes
  nothing. From coupons built on 2026-12-02 00:00Z (`epochs.READ_REMOVALS_ANNOTATE`) only a read / veto resting on a real `DEFEKT:` (a veto also as `SAMPLE_UNINFORMATIVE`) removes; a WATCH / NO_BET on a web fact, `RYNEK:` or `KRECZ:` - and a CONTEXT / PRICE / OTHER veto, turned into a NO_BET read - stays on the printed leg as `read_flag` (shown, graded with the coupon, T-READ-FLAG-FORWARD). The sourcing rules are unchanged; a `/kupon` slip still drops a refused leg. A sport leg: `market` = family, `direction` = side
  (`T1|T2|DRAW|ODD|EVEN|YES|NO|1X|X2|12`, volleyball "1.Set/Mecz"
  `T1/T1|T1/T2|T2/T1|T2/T2`, or exact score "3:1"), `period` =
  period / quarter / set / CS2 map; COUPON_ASSEMBLY applies it (`reads_sport`).
  Every read merged from `epochs.STABILITY_LABEL_FROM_UTC` also carries
  `stability` (`STABILNA | CHWIEJNA | BRAK_PODSTAW` - the leg's own variable
  today: `STABILNA` predictable, `CHWIEJNA` a concrete reason it may land
  otherwise - form slump, unsure XI, rotation, motivation, a volatile
  variable, thin data, `BRAK_PODSTAW` the analysis says nothing about this
  leg; CHWIEJNA wins when readers disagree) and a one-sentence
  `stability_reason`; `report_check` / `merge_reads.py` refuse a report without
  them. It removes nothing (`STABILITY_REMOVAL` is off); shown on the PDF /
  HTML / `/kupon` table, measured by T-STABILITY-LABEL-FORWARD.
- **`read_requests.json`** - the operator's extra legs: `{"group_key":
  "sofa:<id>", "market"?, "line"?, "direction"?}` (or `{"position": n}`), each
  with `requested_by`, `at_utc`. Prefer `group_key`: positions shift every rebuild.

**What may remove a leg** (analysts and the verifier alike; `report_check`,
run by the hook on every `_analiza` and `_weryfikacja` report, sends a report
back). A WATCH / NO_BET reason names one of:
- a dated fact newer than the price: `[WEB: <domena>, publ. <data>, fetched <czas>]`;
- an artifact defect: `DEFEKT: <what>` - a value wrong for tonight (identity,
  scope, surface, format, another squad / class, a placeholder, a mis-sided
  subject). A correct value the model does not use (rest, back-to-back, form,
  h2h, table, rating) or a rating one disagrees with is a note, not a defect;
- football only, from reports dated 2026-10-29, for a **WATCH only** (never
  NO_BET, never a veto), a market driver of the leg's family
  (`.claude/skills/sofa-analysis-core/references/market-drivers.md`):
  `RYNEK: <driver>: <numbers with k/n from the dossier>`, read `context: "MARKET"`;
- tennis only, from reports dated 2026-11-02, for a **WATCH only** (never
  NO_BET, never a veto): `KRECZ: <gracz> <data>`, read `context:
  "RETIREMENT"` - the dossier's `sides.<side>.retirement` shows that player's
  singles match lost Retired / Walkover <= 14 days before the start, none
  completed since (`report_check.retirement_findings`).

An unknown publication date (`publ. ?`) is not dated. After `DEFEKT:` never
write forma / seria zwycięstw / h2h / tabela / rating, not even to dismiss
them - the code refuses the report.

`merge_reads.py` refuses a whole report (exit 2, nothing merged) on every
finding marked "blokuje merge: tak" in
`.claude/skills/sofa-analysis-core/references/context-pass.md` ("The check"):
USUNIĘCIE BEZ FAKTU, RYNEK TYLKO WATCH, RYNEK BEZ TAGU, WETO BEZ FAKTU;
KRECZ TYLKO WATCH / BEZ TAGU / BEZ DOSSIER / NIEPOTWIERDZONY; STABILNOŚĆ (a
read without `stability` / `stability_reason`; from 2026-12-16 also STABILNOŚĆ
SPRZECZNA, STABILNA on tennis `games_total` 21.5 / 22.5 or without a line); from reports of 2026-12-02
USUNIĘCIE SZEROKIE (a removal with a null market / subject / direction), FAKT
STARSZY NIŻ CENA (only web facts published before D-1), KEEP ZBIORCZY; and on
a `RYNEK:` WATCH its leg's dossier row does not carry (RYNEK ZAKAZANY - h2h /
form / rating after the mark; RYNEK BEZ LINII; RYNEK BEZ DOSSIER - no schema
>= 3 dossier; RYNEK BEZ WIERSZA; RYNEK PONIŻEJ PROGU - threshold (a) / (b)
recomputed from the row; RYNEK INNE LICZBY - the reason does not quote the
row's k/n; `report_check.market_findings`): the caller relaunches the analyst
with the findings and the next `_r<n>`.

Never a removal on its own: h2h, form / a streak, the table, a model-vs-sample
gap (football `MODEL_ABOVE_OWN_SAMPLE` already removes automatically),
`price_gap`, a cross-league bridge. The football dossier's `style` block
(possession, crosses, box touches, blocked shots, corners by own possession,
league rate; `style.matchup`: each count leg's own k/n vs the opponent's
conceded k/n / both sides' games / league share) is the usual RYNEK source;
KUPON html shows it as a "zestawienie" tag beside every printed football
count leg.

**The read set** (`confidence.legs_requiring_read`, audit C3): every unlocked
leg of the **20 best-value matches** (30 on a coupon built before 2026-10-27; the artifact's `read_events`) (value = best leg's confidence x odds, a
`price_gap` leg's confidence capped at 1/odds + 0.03), every printed builder
leg, every requested leg. Re-read until C3 is clean. **Sticky from
2026-11-25** (`epochs.READ_SET_STICKY_FROM_UTC`, artifact
`read_set_members`): a match once in the set stays in until its start (its
new legs too); only a started member frees a place, and only a match
starting more than 30 min after the build (`READ_SET_ENTRY_CLOSE`) can take
it - a rebuild on fresh prices or a read's removal no longer rotates the set,
and a match inside 30 min of its start never enters (not a C3 unread leg,
nothing to chase). **Reads on request from 2026-11-02** (`epochs.READS_ON_REQUEST_FROM_UTC`,
operator): `/sofa-day` sends no analysts over the read set; reads come only
through `/sofa-analyze` (incl. "okno", "dodatkowo") or `/kupon`, and a read
that is made still removes its leg. On such a day C3 lists unread read-set
legs only as a `notes (not defects)` line ("reads on request - <n> read-set
legs printed unread"; a missing `reads.json` is a note too); a printed leg
carrying WATCH / NO_BET is still a C3 defect, and a read pass ends when
`read_set.py --unread` (same scope args) returns an empty set. Never compute
it by hand:

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/read_set.py --date <d> [--buffer N] [--unread] [--split K]
# -> runs/sofa/<d>/read_set/read_set_<sport>[_<i>].json; --unread for every re-read pass (it leaves out a match starting within 15 min: `started:` line, C3 still lists it); --split K = parts of <= K matches
PYTHONPATH=src:. .venv/bin/python scripts/sofa/window_reads.py --date <d> --start-from 14:00 --start-to 17:00   # /sofa-analyze okno: the window's 20 best-value matches (local time, >= 30 min ahead) -> read_requests.json, every market
PYTHONPATH=src:. .venv/bin/python scripts/sofa/merge_reads.py --date <d> --report <md> [--report <md> ...] [--author analyst|verifier] [--dry-run] [--slip] [--read-set <file> ...]
PYTHONPATH=src:. .venv/bin/python scripts/sofa/verify_legs.py --date <d> [--all] [--live]   # mechanical defect screen per leg; never redo its checks by hand
# exit 0 merged, 1 merged with a fresh UNMATCHED_VETO (--slip --read-set: UNMATCHED_READ / LEG_WITHOUT_READ), 2 refused (nothing written; a removal finding of report_check too)
```

**Report-file contract.** Write the whole Polish report to the path the
caller gives with ONE Bash heredoc (`cat > <path> <<'MD' ... MD`); a new
round (re-read pass) takes the next free `_r<n>` and never overwrites another
report; rewriting your own report after a hook finding overwrites the same path.

- Analyst: `runs/sofa/<d>/<d>_analiza_<sport>[_<part>].md`, ending with
  ` ```json vetoes ` (football / tennis only) and ` ```json reads `; no other file.
- Verifier: `runs/sofa/<d>/<d>_weryfikacja[_r<n>].md`, one ` ```json reads `
  block (author `verifier`); every match section has a `sofa:<id>` heading
  (SEKCJA BEZ TOKENU otherwise) and opens with `**W skrócie:**` (2-3
  plain sentences), every `[WEB:]` dated, every removal sourced as above (no
  style table, no kill facts); it may also write `read_set.py` /
  `verify_legs.py` outputs under its own scratch `--out-dir`.
- Both: no other ```json array in the report (`merge_reads.py` refuses an
  unclassifiable one); a report without a reads block breaks the contract.
  Return only the path, legs read, KEEP / WATCH / NO_BET counts, the veto
  count and anything the caller must act on (<= 12 lines). The caller runs
  `merge_reads.py` on the path and never re-types a report or an array.

## Running things

- Interpreter: `PYTHONPATH=src:. .venv/bin/python scripts/sofa/<x>.py`
  (install with `.venv/bin/python -m pip`, never `.venv/bin/pip`).
- **Rebuild only with** `rebuild_day.py --date <d> [--dry-run]`: it refreshes
  stale prices first (a CONFIDENCE on a > 45 min offer empties 08 to the
  locked legs), re-runs SHEET only when a rule marker is missing, then
  FIXTURE_CHECK .. PDF and the audits. Never run the stages by hand except to
  debug. A `CONFIG_CHANGED` note means the sheet was priced on other fitted
  constants: report it, do not re-run SHEET on your own.
- **The bridge** (Sofascore answers 403 to any non-browser client):
  `.venv/bin/python scripts/sofa/ensure_bridge.py` first, always. Never lower
  `MIN_INTERVAL_MS`, never set `SOFA_MAX_CONCURRENCY` below the window count,
  never hammer Sofascore from your own client; a refusal (403 / 429) means stop
  and report, not retry harder.
- **Tool output economy:** never `cat` a large JSON or log; filter with a
  Python one-liner or `jq` to the rows you need, `head` / `tail` logs, send a
  long output to a file and grep it.
- **Git:** never `git stash` (other sessions share the tree), never
  checkout / restore files you do not own, never commit unless told.

## Hard rules

- The PDF rendered from `11_coupon.json` is the coupon. Reporting
  `06_coupon.json`, `p_bar` or `08_confidence.json` as the coupon inverts the day.
- Never invent a number, a fixture, a price or an availability. Unverifiable =
  say so (`UNVERIFIED`, "nie do zweryfikowania").
- Never print a combined / Bet Builder / parlay price, and never present
  `odds_if_product` (or `ev_if_product_priced`) as one - Superbet does not
  price a slip as the product of its legs (markup 8.8-19.6%). One exception
  (operator, 2026-10-26): a chat slip (`build_slip.py --builders`) shows a
  builder as "<product> iloczyn" and counts its target on that product -
  never called "kurs", never our price. `build_slip.py --check` prints no
  product at all.
- No stake sizing, no automated placement. The stake is the operator's.
- Name a leg shown to the operator in Superbet's words:
  `superbet_market: superbet_selection` from `11_coupon.json`
  (`bet.sofa.superbet_names.names` for a leg of another artifact) - never a
  paraphrase ("Seattle +1.5 w 3. tercji" was misclicked as a period total).
- Never read, echo or log `.env` values.
- Curves are fitted on the history of events and statistics; our own settled
  days are an audit of a curve, never its source. Line evidence only lowers.
- Never refit or install constants or calibrations without the operator's go,
  and never into a day already built; a refit runs on a copy of the DB.
- Never strip `UNFITTED_CONSTANTS` from a row or a report.
- **Sofascore and Superbet only** - no other provider (bzzoiro included) enters
  a read, a number or a source. Superbet sport ids `190` (virtual football),
  `75` (e-football), `157` (e-hockey), `70` (e-basketball) are simulations -
  never add them.
- A settled result is a fact about the day, not about the decision that made
  it: "it won" never enters the reasoning for the next one.
- Epochs are never pooled: compare days only inside one ledger group
  (`audit_ledger.py` groups them).
- Every claim names its file and field; a skipped check is named, never "it works".
- **Measure first.** A claim about the pipeline needs an out-of-sample
  measurement on settled rows or history, else call it a suspicion. Anything that changes what prints needs a switch in
  `bet.sofa.epochs`, and only the operator moves one. You never change code,
  config or what prints.
- A pooled number must say what it pooled across. Friendlies are out of
  samples and ratings (`bet.sofa.comparability`). "History is thin" is not an
  argument before `backfill_listings.py` has run.
- **A slip assembled in chat is not a coupon and has no gates - so say no
  first.** When the operator asks for N slips, a target price or disjoint
  slips and the day supports fewer, say so in the first line ("dzień cienki -
  masz jeden kupon" / "dziś żadnego") instead of filling the request with
  weaker legs. "Supports" = legs standing on their own statistics and the
  analysts' reads: each leg's measured chance is min(confidence, 1/odds), a
  leg of any sport, `price_gap` or not; a leg a read refuses is out. No market
  family is preferred or counted. Every table the operator may stake from
  carries that measured chance with 1/odds beside it - in every re-summary -
  and no "na minusie" label. The product of confidences is never the
  headline.

## Language

Instructions and code are English. Everything the operator reads - reports,
reasons in `vetoes.json` / `reads.json`, summaries - is **Polish**.

## References (read on demand)

- `references/stages.md` - when you run, debug or explain one stage: inputs,
  flags, refusal vocabulary, failure shapes, the audits.
- `references/artifacts.md` - when you read or check a field of any artifact
  (01..13, fixture_status, sport_fixtures, shadow / CS2 files, ledger).
- `references/arithmetic.md` - when you re-derive a number: the sheet chain,
  the confidence chain, builders, the constants table.
- `references/traps.md` - before a rebuild, a re-read, a settle or a
  report: the mistakes that have already cost money.
- `references/model-state.md` (~200 KB - **never Read it whole; grep the
  switch / key / date you need** and read those lines) - when a leg's market,
  switch, curve or epoch matters: which model packages and switches are on, mixed days, what is
  measured and not switched on.
- `references/commands.md` - when you need a command line beyond those above
  (settle, ledger, audits, refit, measurement, backfill).
