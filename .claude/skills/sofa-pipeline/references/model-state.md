# Model state - switches, fits, measurements (reference)

Read this before proposing or changing a model, a curve, a switch or a refit.
The archive of record for developers: every switch with its date, measurement
and evidence path; the installed fits and their source DBs; what was measured
and declined; what is open. The code is the authority for dates:
`src/bet/sofa/epochs.py` (every `*_FROM_UTC`; `None` = off). Evidence lives in
`docs/sofa/evidence/`, reports in `docs/sofa/history/`. Intervals are 95%
match-bootstrap unless said otherwise; log-loss deltas are new minus old
(negative = better).

## (a) Switches ON

A day built before a switch's moment, or rebuilt later, keeps the rule it was
printed by (switches are judged on the day built AND the build clock). Where a
switch went into an already built day the day is mixed (section f).

### Foundations (10-05 .. 10-08)

| constant | from (UTC) | what | evidence |
|---|---|---|---|
| `STATS_ONLY_FROM_UTC` | 10-05 07:15 | confidence from the statistics alone; the price only the betting condition | `docs/sofa/PLAN_2026-10-05_PRODUCTION_GRADE.md` |
| `SPORTS_ON_COUPON_FROM_UTC` | 10-05 08:30 | hockey / basketball / volleyball / CS2 print on the one coupon (the separate sport coupons retired 2026-10-05) | same |
| `COUPON_STRUCTURE_FROM_UTC` | 10-06 00:00 | coupon-form dials (ladder `one_rung`, per-match cap - both OFF unless `config/sofa_coupon_form.json` sets them) and the builder screen-price gate (itself off: `BUILDER_SCREEN_PRICE_FROM_UTC` None) | same, F4 |
| `SETTLEABILITY_FROM_UTC` | 10-06 00:00 | `NOT_SETTLEABLE` for (competition, family) cells of `config/sofa_settleability.json` | F0.6 |
| `SETTLEABILITY_DAILY_DATE` | 11-03 00:00 | the list refitted every morning (`refresh_line_evidence.py` step 3, `fit_settleability.py --before D --dated` -> `config/sofa_settleability.<D>.json`, refused into a built day); a day reads the latest dated fit <= it (`settleability.path_for`). The 10-05 fit (09-19..10-01) had never been refreshed: Cyprus 1st Division (171) corners 8 of 30 legs unsettled 10-05..11-01, unlisted. A refit carries the previous list's cells the window cannot judge (< 8 judged legs: a refused cell prints nothing, so dropping it would print it again until it failed again; `settleability.carried_cells`). Dry run --before 11-02: 8 new cells (Liga Portugal 2, Liga II, Beker van Belgie, Oddset Pokalen, Championship [206] corners; Super League 2 [186] reds; Tercera Federación G11 [11360], Liga de Ascenso [28555] goals) + 6 carried | `docs/sofa/evidence/kupon_eksperyment_2026-11-01.md` "Poprawki 02.11" |
| `AMPERSAND_SUBJECTS_FROM_UTC` | 10-06 00:00 | a club with "&" in its name is a subject of its own markets when it equals a listing participant (`market_mapper.subject_is_combination`); 37 occurrences 09-18..10-05 | F1.1 |
| `POOL_NEIGHBOUR_CAP_FROM_UTC` | 10-06 00:00 | K13b: a pooled read capped by the market's nearest own bucket below (goals_1h_total O0.5 printed 0.815 vs own 0.709 / 0.731; 57 rows / 48 matches -12.6 pp [-24.1, -1.2], capped +3.1 [-8.4, +14.4]; a market with no own bucket read off the pool -14.1 pp [-21.0, -7.2], 290 rows, not touched) | `scripts/sofa/measure_pool_holes.py` |
| `NATIONAL_SAMPLE_AGE_FROM_UTC` | 10-06 00:00 | national-team fixtures judged by sample count, not the 180-day `SAMPLE_CROSSES_SEASON` age | - |
| `LINK_SHARED_LEAGUE_FROM_UTC` | 10-07 06:45 | a football pair is LINKED only when both sides' leagues are the competition they share (else `CROSS_LEAGUE_UNLINKED`); the hockey / basketball / volleyball score model reads the same book; rows carry `link_rule`; a promoted side is cross-league until its new league is its modal one (by design: the "league it plays now" rule and the window x memory grid measured worse 2026-10-29, (d)) | - |
| `LINE_EVIDENCE_FROM_UTC` | 10-07 10:55 | line evidence: offset + price-band cap + Wilson bound for keys without a curve (rules: arithmetic.md, Chain 2) | `docs/sofa/evidence/discrimination_within_price_2026-10-07.md` |
| `LINE_EVIDENCE_V2_FROM_UTC` | 10-07 13:42 | `LineEvidence.v2` rules (need the evidence file's `games` field; an older file reads nothing for a key without a curve) | - |
| `TENNIS_RATING_PRICES_FROM_UTC` | 10-07 14:05 | `games_won_for`, `handicap_games`, `most_games` (not its draw) priced by the rating alone, no price; `games_total` = 50/50 mix of NB and rating | `docs/sofa/history/AUDYT_MODELI_2026-10-07.md` |
| `DERIVED_MARGINAL_CENTRES_FROM_UTC` | 10-07 14:05 | football goals / corners / shots-on-target / cards joints built from the marginal rows' centres | same |
| `BB_FRESHNESS_FROM_UTC` | 10-07 14:05 | basketball simulation noise x1.085 when the thinner side has <= 2 games in 120 days, x1.026 for 3..9 (live and history replay) | same |
| `PEER_CHOICE_FROM_UTC` | 10-08 08:10 | peer annotation (★ the surer of two legs of one match within `PEER_BAND` 0.06); annotation only; 10-08 mixed | `docs/sofa/evidence/peer_choice_2026-10-08.md` |

Peer choice measurement: of 57,791 decided pairs (football / tennis, 20 days)
the more confident leg won 53.4% [52.2, 54.7]; no sample statistic (hit rate,
size, near misses, margin, venue, last 5), tournament metadata (popularity,
reserve / women / cup / national) or combination improved the confidence out of
sample; hockey / basketball / volleyball show no measurable edge
(`scripts/sofa/measure_peer_choice.py`; check `T-PEER-CHOICE-edge`). Stakes
flags (`bet.sofa.stakes`, `STAKES_SIX_POINTER`, `STAKES_TOP4`, from the football
history's league table as of kickoff): six-pointer +0.2 cards, +0.9 fouls,
-0.15 goals, -1.0 shots per match (0.08-0.16 sd); top-4 +0.2 cards, -0.2
goals; not corrected for relegation-zone weakness; shown, never gated.

### Refit installed 2026-10-08 23:42Z (commits 5330f357 / fdbe0aae), switches from 10-09 00:00Z

| constant | from | what |
|---|---|---|
| `COUNT_DISPERSION_FROM_UTC` | 10-09 00:00 | football count spread from an alpha fitted on the history, NB per competition (`config/sofa_count_dispersion.json`, `fit_count_dispersion.py`); normal with pooled variance for `shots_total`; log-loss better on 52/52 markets out of sample; rows `dispersion_rule`; replay `--count-dispersion` |
| `TENNIS_SCOPED_TABLE_FROM_UTC` | 10-09 00:00 | rating neighbours from the tier x gender cell, then tier, then pooled when a cell holds < 1200 outcomes, plus tier start `lp_t`; games_total -81e-4 log-loss; `tennis_table_rule`; replay `--tennis-scoped-table`, fit `fit_tennis_rating.py --tier-start` (tier_start offsets look ahead inside the replay - Elo at the cut - like the coefficients) |
| `PER_MARKET_K_FROM_UTC` | 10-09 00:00 | `K_CENTRE.by_market.football` in `config/sofa_engine_constants.json`: cards_points_for 25, fouls_total 2, shots_for 8, shots_total 5; goals stay 15; `k_rule`; `--per-market-k`. Paired with COUNT_DISPERSION: SHEET exits 2 with only one on (`epochs.require_k_with_dispersion`) |
| `READ_EVENTS_FROM_UTC` | 10-09 00:00 | reads by match: every unlocked leg of the first 30 matches (`read_unit: "event"`; operator "30 wydarzeń, nie 30 rynków") |
| `READ_SCOPE_FROM_UTC` | 10-27 00:00 | the read set narrows to the 20 best-value matches (`READ_SCOPE_EVENTS`, artifact `read_events`; 30 before); same moment, `report_check` binds a read removal to a dated fact or `DEFEKT:` (operator's go 10-26, analyst audit: removed minus KEEP ROI -0.9 pp [-5.9, +4.2], 1,104 vs 9,198 legs, 10-13..10-25; ledger group "od 10-27") |
| `READS_ON_REQUEST_FROM_UTC` | 11-02 00:00 | reads on request (`epochs.reads_on_request`): `/sofa-day` sends no analysts over the read set before the print; reads only through `/sofa-analyze` (okno, dodatkowo) or `/kupon`, and a read made still removes its leg; read set, `read_set.py` and the read channel unchanged; audit C3 (`audit_variants.audit_reads`, `on_request`) counts unread read-set legs as one `notes (not defects)` line, a missing `reads.json` a note, a printed WATCH / NO_BET still a defect; the verifier stays (operator decision 11-02; reads showed no measured edge - analyst audit 10-26 removed minus KEEP ROI -0.9 pp [-5.9, +4.2], 7i 11-01 analyst 6/6 legs - and the rounds are the day's biggest cost; fewer legs removed, so what prints changes) |
| `READ_SET_STICKY_FROM_UTC` | 11-25 00:00 | the read set is sticky (`confidence.sticky_read_members`, artifact `read_set_members`, read back from the day's last `11_coupon.json`): a member stays until its start, its new legs too; only a started member frees a place, filled from the best-value matches starting > `READ_SET_ENTRY_CLOSE` 30 min after the build (window_reads' margin); an artifact without the field recomputes the top 20. Process defect of 11-15 (rounds 42 -> 91 -> 7 -> ... -> 0, 56 matches through a set of 20, Leixões - Chaves entered 12 min before its start and printed unread). Replay of 11-15's 19 printed renders: 64 -> 42 match entries, 649 -> 432 legs, renders with entrants 14 -> 9, entrants < 30 min before the start 4 -> 0. Prints nothing differently (reads on request); which legs the analysts are sent to changes, so next day 00:00Z; no ledger group |

A day < 10-09 is the old estimator and is never rebuilt under the new one; a
rebuild of a day >= 10-09 re-runs SHEET on a sheet without the markers
(`rebuild_plan.py`). Preview on 10-07 data: printing legs 572 -> 634 (football
251 -> 269, tennis 321 -> 365; 47 of the 113 new legs tennis `games_won_for`
UNDER), builders 11 -> 8. Line evidence was fitted on the old curves and
applied to the new until refitted (first mornings' offsets noisy:
`games_won_for` UNDER likely over-lowered; `goals_total` / `corners_total`
possibly double-counted). Evidence:
`docs/sofa/evidence/{count_families,tennis_calibration,dependence_goals,pooling,k_under_dispersion}_2026-10-08.md`;
`docs/sofa/history/RAPORT_STAGED_REFIT_2026-10-08.md`,
`docs/sofa/history/RUNBOOK_INSTALL_2026-10-08.md`. A refit carrying these:
`prepare_refit.py rebuild-cache-rows --confirm --without-db-backup
--count-dispersion --per-market-k --cards-correlation --tennis-scoped-table`
on the copy, with `fit_tennis_rating.py --tier-start`.

### Player switches 10-12 (ledger group "od 10-12")

| constant | from | what | evidence |
|---|---|---|---|
| `PLAYER_NAME_TOKENS_FROM_UTC` | 10-12 00:00 | a footballer `players.match_player` misses is looked for by whole name tokens (`match_player_by_tokens`: >= 2 shared, one candidate, one side); 346 of 680 `NO_ENTITY_FOUND` players of 10-08..10-10; sample `match_rule: "tokens"`, row `PLAYER_NAME_TOKENS` | `docs/sofa/evidence/player_name_tokens_2026-10-11.md` |
| `PLAYER_STARTS_ONLY_FROM_UTC` | 10-12 00:00 | player sample = his starts (`appearances: "starts"`, note `PLAYER_STARTS_ONLY`); bucket-calibrated -0.0027 log-loss [-0.0030, -0.0024] vs all appearances; player curves fitted on starters (in the installed calibration since the 10-14 refit, replay `--player-starts-only`) | `docs/sofa/evidence/player_starts_2026-10-11.md` |
| `ONE_SIDED_SINGLES_FROM_UTC` | 10-12 00:00 | a one-sided (OVER-only) player leg prints as a single when its confidence is its own market's history curve with n >= 300 (`confidence.one_sided_single`); measured before: 49 would-print legs 10-05..10-10, ROI -10.3% [-27, +4] vs -3.0% team legs - open check | same |
| `PRICE_GAP_FLAG_FROM_UTC` | 10-12 11:51 | `price_gap` annotation (`CONFIDENCE_ABOVE_PRICE`, `GAP` 0.03), football / tennis; 10-12 mixed | `docs/sofa/evidence/price_gap_2026-10-12.md` |

`regrade_settled.py --player-not-started` deleted 5,215 bench rows of
09-24..10-10 on 2026-10-11 (none printed). Price-gap measurement: printed legs
10-09..10-11, football 458 legs / 269 matches -6.8 pp [-12.0, -2.1], tennis
52 / 35 -18.6 pp [-31.0, -5.9], rest +0.3 pp; same sign every day
10-07..10-11; ROI not measurably worse. Measured sports carry no flag:
hockey's 32 over-price legs -1.2 pp [-15.1, +11.9]; basketball overstated on
both sides of the price alike (-15 / -18 pp on 52 / 50 legs - a curve
question); volleyball / CS2 too few (`scripts/sofa/measure_price_gap.py`;
CS2 measured on settled lines instead and flagged from 10-21, below).
`T-PRICE-GAP-flag` PASSED 2026-10-19: 10-13..10-18 football 2,111 flagged legs
/ 932 matches -10.0 pp [-12.8, -7.4] (hit 0.696 at mean 1/odds 0.734), rest
-0.9 pp; ROI alike (-5.1% / -5.5%). Four other red flags measured the same
week add nothing (`scripts/sofa/measure_red_flags.py`,
`docs/sofa/evidence/red_flags_2026-10-19.md`): a long price at confidence just
above 0.70 is `price_gap` itself; confidence above own k/n and builders
nothing; a leading favourite's shots / corners OVER too few legs
(`T-RED-FLAG-SCRIPT`, from 10-20).

### Audit 2026-10-13: refit 10-13 18:06Z and switches 18:10Z (10-13 mixed)

| constant | from | what | evidence |
|---|---|---|---|
| `GAME_STATE_FROM_UTC` | 10-13 18:10 | B1: side centre x exp(beta x expected goal difference), `config/sofa_game_state.json`; betas refitted on the live centre, installed 10-13 20:57Z (df5323ea): corners_for 0.129 -> 0.0986, shots_for 0.0974 -> 0.0506, cards_points_for -0.0845 -> -0.0664, fouls_for kept (refit +0.000031 worse); marker `game_state_rule` | `docs/sofa/evidence/game_state_2026-10-13.md` |
| `FOOTBALL_RATED_SCOPE_FROM_UTC` | 10-13 18:10 | B2: rating also on `football_rating.RATED_SCOPE_MARKETS` = cards_points_for, corners_1h/2h_for, offsides_total; corners totals unrated (corners_total worse +0.0009 [+0.0003, +0.0015]); `rated_scope_rule` | `docs/sofa/evidence/unrated_markets_2026-10-13.md` |
| `FOOTBALL_VENUE_PRIOR_FROM_UTC` | 10-13 18:10 | B2: league home / away multiplier on a sample-only corners_1h/2h_for centre; `venue_prior_rule` | same |
| `FOOTBALL_RATING_WEIGHT_FROM_UTC` | 10-13 18:10 | B14: rating weight per market from `config/sofa_rating_weight.json`, else `W_FOOTBALL_RATING`; `rating_weight_rule` | `docs/sofa/evidence/rating_weight_2026-10-13.md` |
| `SEASON_PHASE_FROM_UTC` | 10-13 18:10 | C1: goals centre x exp(c[market][phase]), `config/sofa_season_phase.json`; `season_phase_rule` | `docs/sofa/evidence/season_phase_2026-10-13.md` |
| `TENNIS_SET_RATING_PRICES_FROM_UTC` | 10-13 18:10 | B5: per-set games and sets_total from the rating's neighbours; `tennis_set_rule` | `docs/sofa/evidence/tennis_set_markets_2026-10-13.md` |
| `CS2_TEAM_ROUNDS_RACE_FROM_UTC` | 10-13 18:10 | B10: a team's rounds on a map from the round race (`cs2_engine.team_rounds_from_race`), live, at CS2_SETTLE and in the replay; walk-forward log-loss -0.0213 [-0.0237, -0.0188]; CS2 curve refitted on it staged 10-13, promoted 10-14 (bc69b56e). Moved by the operator from 10-14 00:00Z | - |
| `CS2_COUNT_EXPOSURE_FROM_UTC` | 10-13 18:10 | B12: kills / deaths / assists / team kills from the round race's (W, L) x per-round rates (`cs2_engine.ExposureBook`); log-loss -0.0135 / -0.0258 / -0.0099 / -0.0380, every interval below zero; headshots measured worse (+0.188), stay on the sample (outside `EXPOSURE_FAMILIES`) - the +0.188 was 239 impossible rows; headshots join with `CS2_PLAYER_SHARE_FROM_UTC` 10-21; line evidence of these families fitted on the old p, no check on Superbet lines 10-05..10-12 | `docs/sofa/evidence/cs2_kills_exposure_2026-10-13.md`, `docs/sofa/history/RAPORT_B11_B12_2026-10-13.md` |

Refit 10-13: `docs/sofa/history/RAPORT_REFIT_2026-10-13.md`; superseded by the
10-14 refit.

### Switches of 2026-10-14 00:00Z (before 10-14's build; operator 10-13, all markets on; `docs/sofa/history/PLAN_NOC_2026-10-13.md`)

| constant | what | evidence |
|---|---|---|
| `LEAGUE_RATE_RULE_FROM_UTC` | A2 (operator O1, correctness rule): a hockey / basketball / volleyball friendly / pre-season (`comparability.is_friendly_event`) is `FRIENDLY_FIXTURE`; a competition below `MIN_LEAGUE_MATCHES` (30) has no model p (`NO_LEAGUE_RATE`), never the all-league mean (NBA Preseason read 82.8 points a side); no fallback to the home league; line-evidence replay (`settled_shadow_rows`) applies the day's rule; measurement too small (17 would-print lines / 16 games) | `scripts/sofa/measure_league_rate_rule.py` (`T-A2-league-rate-refusals`) |
| `BUCKET_DESIGN_EFFECT_FROM_UTC` | A4: a key without a curve divides its Wilson bound by its p bucket's own `deff` (1 where every game gives one line; an older file reads the sport's); walk-forward log-loss -0.0351 [-0.0409, -0.0292] | `docs/sofa/evidence/bucket_design_effect_2026-10-13.md` (`T-A4-bucket-deff`) |
| `READ_BY_VALUE_FROM_UTC` | the 30 read matches are those of best value: best unlocked leg's confidence x odds, football / tennis confidence capped at 1/odds + `price_gap.GAP` (`confidence.read_value`, `read_order: "value"`) | - |
| `TENNIS_MATCH_WINNER_FROM_UTC` | D2: "Zwycięzca" as one two-sided rung `match_won_for`, priced from the as-of rating alone, own curve only (`bet.sofa.tennis_winner`); skill -0.1263 [-0.1303, -0.1228] log-loss vs class base rate; calibration threshold not met, every miss cautious; >= 0.70 printed 0.802 vs realised 0.828 holdout | `docs/sofa/evidence/tennis_match_winner_2026-10-13.md` |
| `MAPPABLE_FAMILIES_FROM_UTC` | OFFER reads the MAPPABLE families of `bet.sofa.market_coverage` ("<club> strzeli gola" and halves as goals_*_for 0.5, "Zostanie rozegrany N. set" as sets_total N-0.5, half BTTS, both-over saves, half corner / set games handicaps - `market_mapper.classify_mappable_family`); a yes/no answer never adds a second rung where the ladder quotes one; E2E on 10-13 samples clean on / off, the bridge leg untested (Sofascore 403) | `docs/sofa/evidence/mappable_e2e_2026-10-14.md` |
| `MEN_FRIENDLY_SAMPLE_WINDOW_FROM_UTC`, `MEN_FRIENDLY_BASELINE_FROM_UTC` | `bet.sofa.men_friendly`: an 851 fixture's pool also admits the sides' 851 matches; goals_total / goals_for read variant C (every pool match since the oldest of the newest ten 851 matches); SHEET goals prior = as-of mean of 851 matches (2.54 over 2,365; goals_for half; >= 30 matches; note `PRIOR_MEN_FRIENDLY`, no row marker - mid-day re-run SHEET by hand); C-D with as-of prior goals_total -0.0071 [-0.0127, -0.0015], goals_for -0.0140 [-0.0196, -0.0086]; women's 852 unchanged. Curves fitted without 851 (`fit_meta.friendly_exclusion_sql`): an 851 fixture reads competitive curves as an approximation | `docs/sofa/evidence/national_friendly_samples_2026-10-13.md` |
| `PLAYER_TEAM_FROM_SIDE_FROM_UTC` | hockey / basketball player props: a past game's squad is the lineup side the team held in that game (`player_model.appearances_from_lineups(..., side)`, `event_side`), by SHADOW's day key and the computing clock; before it the entry's `teamId` (Carlson model_n 5 of 85, McTavish 6 of 88 on 10-13); SHADOW, SHADOW_SETTLE and `measure_player_props.py` follow the day's rule; `fit_player_model.py --player-team-from-side`; rows `player_team_rule`; off = byte-identical | `docs/sofa/evidence/sport_player_props_2026-10-13.md` |
| `MARKET_POSITIONED_LINES_FROM_UTC` | A7: basketball curve fitted on lines placed where the Sofascore market stood (`data/a7_odds/basketball.jsonl`), staged `config/sofa_sport_confidence_calibration.next.json` (`effective_from` 10-14, bc69b56e); log-loss -0.0622 [-0.0702, -0.0546] on 41,414 Superbet lines / 651 games 10-05..10-12; at the market's line model p up to 0.70 realises 0.47-0.53, so totals / handicaps / team totals (old curve ~0.77, realised 0.618) stop printing (dry run 0 legs) | `docs/sofa/evidence/market_positioned_lines_2026-10-13.md`, `docs/sofa/evidence/basketball_refit_2026-10-13.md` |

Refit of 2026-10-14 (football / tennis) installed 05:31Z: section (c).

| constant | from | what | evidence |
|---|---|---|---|
| `SAMPLE_OPPONENT_CORRECTION_FROM_UTC` | 10-14 05:45 | B15 with A5 (`bet.sofa.opponent_correction`): a football side's sample rescaled to a neutral opponent (x / def(opponent)) and to today's league domain before SHEET's centre (goals and players excluded); CONFIDENCE's shape gates / MODEL_ABOVE_OWN_SAMPLE read the corrected values (`corrected_sample`, `opponent_rule`); calibrated log-loss better on 12 of 18 corners / shots / fouls markets with interval below zero, none worse (shots_for -1.96e-3 [-2.38, -1.56], cross-league pairs 3-4x that). SAMPLES writes `opponent_id` only from 10-13 evening, so B15 acts from 10-14's SAMPLES on | `docs/sofa/evidence/sample_opponent_correction_2026-10-13.md` |

### Identity plan K1-K8, 2026-10-14 11:30Z (10-14 mixed)

| constant | what |
|---|---|
| `ENTITY_MAP_FROM_UTC` | K1 / K4 (`bet.sofa.entity_map`): SPORT_IDENTITY teaches `sofa_entity` once per event (`sofa_entity_taught`); name-confirmed side (`entity_map.NAME_METHODS`, score > 82) = `verified`, `source = identity_names`, `evidence_event_id`; opponent-rule only = candidate (`sofa_entity_candidate`); a held name offered another id is queued (`sofa_entity_conflict`), never overwritten - `SofaCache.save_entity` (`src/bet/sofa/cache.py`; RESOLVE, SHADOW_SETTLE) follows the same rule; tournaments to `sofa_tournament_map` (football / tennis from RESOLVE, key `id:<superbet tournament id>`; read by nothing yet). Learned rows read by `TeamResolver`, `player_model.resolve_team` (`entity_map_rule`) and `SofaCache.get_entity` from the switch; CS2 reads learned rows only (backfill_cs2's "Ninjas in Pyjamas" = NIP Impact 448738 queued). Manual decisions `config/sofa_entity_aliases.json` applied by every SPORT_IDENTITY run (`entity_map.sync_manual`); queue `report_entity_queue.py` (10-14: 55 candidates; conflicts decided NIP = 366560, Golden Horde = 1272785). Backfill `backfill_entity_map.py` 10-14 09:39Z: 477 new names, 0 contradictions, 2 CS2 conflicts, 71 candidates (backup `data/backup_entity_map_20261014T093901Z/`). Direct gain: 32 not-identified events in 10 days. `docs/sofa/history/RAPORT_K1_MAPA_ENCJI_2026-10-14.md` |
| `DAY_ANCHOR_FROM_UTC` | K2 (hockey / basketball / volleyball; not CS2, not tennis): with no listed game on both names, the anchor team's only game within the hour (sport, gender, not postponed) is the event (`match_method: "DAY_ANCHOR"`); two such = AMBIGUOUS; the other side's own id missing = RESOLVED_ID_DISAGREES; opponent's name only a candidate. Backtest (`measure_day_anchor.py`): 1,578 / 1,578 right, 79 settle finds agreed, 0 contradicted; live gain NO_MATCH_IN_LISTING events (12 in 10 days; replay 10-13/14: 8); window 1 h. Open: BC Barcelos (K) - Francisco Franco (K) is Sofascore's BC Barcelos - CAB Madeira. `docs/sofa/history/RAPORT_K2_DAY_ANCHOR_2026-10-14.md` |
| `TOURNAMENT_DAY_FROM_UTC` | K3: an event neither side of which has an id matched by both names inside its tournament's day (`bet.sofa.day_listing`, `unique-tournament/<ut>/scheduled-events/<d>`, cached in `sofa_day_listing`; weaker side >= 60, lead >= 20); 95 tournament-days: 284 / 284 right with ids hidden, 24 of 42 targets, 15 settle-confirmed, 0 contradicted |
| `NOT_ON_SOFASCORE_FROM_UTC` | K5: a `NO_GAME_WITHIN_1H` from a cached page (6 h TTL) within 3 h of start is asked once fresh; only a fresh page of an id-resolved team with no game within 12 h is `reason: "NOT_ON_SOFASCORE"` (still NOT_IDENTIFIED, still re-asked, `absence_evidence`); a game 1-12 h away keeps NO_GAME_WITHIN_1H with `nearest_game_h`. BRIDGE_ABORTED = refusal periods (10-09 504 tab, 10-13/14 night 403), re-asked every 30 min, no code change (K6). `docs/sofa/history/RAPORT_K3_K7_TOZSAMOSC_2026-10-14.md` |
| `PLAYER_NAME_SURNAME_FROM_UTC` | K7: whole surname + first-name prefix >= 3 letters (`players.match_player_by_surname`), one candidate on one side; 10-12..10-14: 1,827 / 1,827 picked the same person (a shared initial only: 6 wrong), 22 new players; `match_rule: "surname"`, note `PLAYER_NAME_SURNAME`; SETTLE grades `matched_name` like a token match |
| `FOOTBALL_DAY_ANCHOR_FROM_UTC` | K8 (operator "Tylko 1. wlacz"): RESOLVE takes a verified side's only football game within 1 h of Superbet's start, in Superbet's order (F25), board's gender, not postponed, the opponent's verified id (if any) in it (`resolve.football_day_anchor_event`); 3,458 / 3,459 bridged fixtures 10-05..10-14 with the opponent hidden, ~11 more fixtures a day; the one miss (Hapoel / Maccabi Petah Tikva U19 10-11) accepted. Tennis never (replaced opponents) |

### New markets 10-14 .. 10-16

| constant | from | what | evidence |
|---|---|---|---|
| `FOOTBALL_RESULT_MARKETS_FROM_UTC` | 10-14 14:20 (operator "WŁĄCZ OD TERAZ", 10-14 mixed) | D1 double chance: "Podwójna szansa" as `double_chance`, the left-out "Mecz" outcome its UNDER; NB goals on pure rating centres, r 7.586 in `config/sofa_football_result.json` (unfitted), OVER only, `result_rule`; 90-minute score (`bet.sofa.football_result`) | `docs/sofa/evidence/football_result_phase_2026-10-13.md` |
| `SHOT_DETAIL_MARKETS_FROM_UTC` | 10-14 14:20 | footballer shots outside the box / headed / left / right foot, all and on target: SAMPLES / SETTLE count from `/shotmap` only where it gives the player his lineups `totalShots`; SHEET `shot_detail.forecast` from `config/sofa_shot_detail.json` (absent: `NO_SHOT_DETAIL_FIT`; fit `data/refit_shot_detail_2026-10-14/`); `shot_detail_rule`; left / right foot curves installed 10-15, other six keys failed the gate | `docs/sofa/evidence/shot_detail_2026-10-14.md`, `docs/sofa/history/RAPORT_LUKI_RYNKOW_2026-10-14.md` |
| `SPORT_DERIVED_MARKETS_FROM_UTC` | 10-14 14:50 (operator "1. 2. tak") | hockey / basketball double chance (regulation) and volleyball team sets / sets count from the score model (`shadow.DERIVED_MARKETS`); log-loss vs base better on every 1X / X2 and volleyball key, none on "12" | `docs/sofa/evidence/sport_derived_2026-10-14.md` |
| `FOOTBALL_INCIDENT_MARKETS_FROM_UTC` | 10-14 14:50 | `bet.sofa.football_incidents`: "1. gol" one-sided `first_goal` (NB goals, pure rating); `red_cards_total` / `penalties_total` O/U 0.5 / 1.5 from the competition's as-of full-feed rate; graded from regular-time incidents; at p >= 0.70 walk-forward 06-09..10-14 first goal +1.0 pp n 1,376, reds +0.7 n 10,152, penalties +1.0 n 9,518; minute bands never reach 0.70, not read | `docs/sofa/evidence/football_incidents_tennis_sets_2026-10-14.md` |
| `TENNIS_SET_MARKETS_FROM_UTC` | 10-14 14:50 | `bet.sofa.tennis_sets`: `set1_won_for` / `set2_won_for`, one-sided `set_score`, from the rating's neighbours; set 1 +1.0 pp n 12,174, set 2 +0.4 n 12,502, exact sets +1.5 n 4,107 | same |
| `FOOTBALL_RESULT_1X2_DNB_FROM_UTC` | 10-15 00:00 | "Mecz" 1 / 2 as `result_1x2`, "Zakład bez remisu" as one `draw_no_bet` rung (OVER home, UNDER away, draw = refund `DNB_DRAW_REFUND`); early-phase men's leg reads class `season_early` (`bet.sofa.football_1x2_dnb`); DNB keys passed the one-sided gate and are installed, every 1X2 key failed (no curve, NO_LINE_EVIDENCE) | `docs/sofa/evidence/football_1x2_dnb_phase_2026-10-15.md` |
| `CS2_SERIES_ROUNDS_FROM_UTC` | 10-15 00:00 | CS2 rounds_total / rounds_handicap / team_rounds over a series (`cs2_engine.series_rounds_side_p`: maps won from the mixed series distribution, rounds per map from the race); curves installed 10-15 00:17Z despite the warning (three keys pass on the history ladder; at Superbet's lines 21 sides / 19 series realised 0.33 at 0.74); round parity unpriced | `docs/sofa/evidence/cs2_series_rounds_2026-10-15.md` (`T-CS2-SERIES-ROUNDS-superbet`) |
| `BASKETBALL_DC_PAIR_FROM_UTC` | 10-16 00:00 (correctness fix) | Superbet quotes basketball DC as 1X / X2 only and `shadow.parse_event` took a group only whole (`cs2.DOUBLE_CHANCE_SET`), so it was never read; now a non-whole basketball group is read as two-way pairs against the regulation 1X2 outcome left out (same scope), fair p and margin of that partition, ids `dc_id x 100 - 1/2/3`, complement a price only (`partner_odds`); `dc_pair_rule`; hockey, volleyball, whole groups unchanged | `tests/sofa/test_basketball_dc_pair.py` |
| `FOOTBALL_CUP_STRENGTH_FROM_UTC` | 10-16 00:00 | `RatingBook.cup_delta` per (domestic competition, metric), learnt from cross-league matches of the nine cups in `config/sofa_cup_strength.json` (UCL / UEL / UECL, AFC Elite / Two, Libertadores, Sudamericana, CAF, CONCACAF), read on top of the domains' sigma (`RatingBook.cup_extra`, `bet.sofa.cup_strength`); steps goals_for 0.05 (1X2 log-loss -0.0285 [-0.0381, -0.0188], 2,194 matches), goals_1h_for 0.05, goals_2h_for 0.02, shots_for 0.02 (1,748 backfilled cup stats, both cuts below zero); corners, SOT, fouls, cards, offsides, halves of corners / shots no step; non-cup 302,635 moved matches goals -0.00003 [-0.00006, -0.000003] (`--spill`); before: 3,740 cross-league cup matches from 2024-07 under-rated the stronger league's side by +5.2 pp P(win) [+3.6, +7.0]; `cup_strength_rule`; the file is an operator list outside `config_sha`; replay `--cup-strength` | `docs/sofa/history/RAPORT_SILA_PUCHAROW_2026-10-16.md` (`measure_cross_league_cups.py --in-book`, TRAIN 2024-07..2025-06, TEST from 2025-07 and from 2026-01) |
| `SAMPLE_CUP_STRENGTH_FROM_UTC` | 10-16 04:10 | B15's gaps read the cup correction with the past match's and the fixture's competition (`SampleCorrector(cup_aware=True)`, `sample_cup_rule`, replay `--sample-cup-strength`); shots_for -0.00006 [-0.00012, -0.000003], -0.00044 on rows with a cup, shots_total zero; 35 cup fixtures on 10-15 | `docs/sofa/evidence/tennis_replay_sample_scope_2026-10-16.md` (refit 10-16b) |
| `FOOTBALL_SCORE_MARKETS_FROM_UTC` | 10-16 07:46 (operator "Włącz od teraz", 10-16 mixed) | `bet.sofa.football_score_markets`: `result_or_over` / `result_or_under` (subject 1 / X / 2), `btts_or_over`, `result_or_btts`, `result_or_clean_sheet`, `result_handicap` (+1.5 / +2.5 / +3.5; +0.5 is the DC; never a `handicap_` prefix - `is_derived` would kill it), `dc_and_over` / `dc_and_under` (12 & over / 1X & under); duplicates merged at the lower price; SHEET prices the OVER from the DC's NB grid (`score_market_rule`, `result_phase`); graded on the 90-minute score at 0.5, never at the goals line; curves per slice `<market>@<subject>@<line>|OVER` (`confidence.curve_market`, also `fit_line_evidence.py`; no pool read); OVER-only rungs print as one-sided singles (slice n >= 300); until own lines settle, line evidence uses football's pooled offset and price band (`cap:*@...`; 1.30-1.60 cell realised ~0.69 at p 0.83, so most legs above 1.30 do not print); PDF / HTML in Superbet's words (`football_score_markets.display_market`) | `docs/sofa/evidence/football_score_markets_2026-10-16.md`, `docs/sofa/history/RAPORT_NOWE_RYNKI_2026-10-16.md` |
| `TENNIS_SET_COMPLEMENTS_FROM_UTC` | 10-16 07:46 | `set_score_not` "<player> 0:2" OVER = he wins a set (one rung for "wygra seta" Tak, "Handicap setowy" (1.5), "liczba setów" over 0.5, the other's "wygra bez straty seta" Nie); 1 - the 0:2 share of the neighbours; `set_complement_rule` | same |

Score markets E2E (10-14 / 10-15 / 10-16, off vs on): SHEET off = on minus the
new rows byte for byte, 0 legs lost or changed, +484 / +536 / +1,068 legs;
settled 10-14..15: 1,018 legs / 233 matches +1.2 pp [-1.8, +4.2] over
confidence, ROI -2.4% [-6.1, +1.2]; `set_score_not` 27 legs -9.8 pp [-27, +7]
(`T-SCORE-MARKETS-superbet`). Rungs of one match are not grouped as a ladder.
A rebuild from 07:46Z re-reads OFFER / re-runs SHEET itself when the rungs /
rows are missing (`rebuild_plan`). Every OFFER reader builds its fetcher from
`offer.day_flags(date)`.

### Player sample gates, stretches, per-line curves (10-17 .. 10-18)

| constant | from | what | evidence |
|---|---|---|---|
| `PLAYER_SAMPLE_GATES_FROM_UTC` | 10-17 00:00 (operator 10-16) | a row on `confidence.PLAYER_SHAPE_GATE_MARKETS` (shots, SOT, fouls, tackles, assists, offsides; not /shotmap shot-detail, not interceptions) needs only `PLAYER_MIN_SAMPLE` (5) values; a leg a shape gate would have refused carries `player_sample_rule` and never joins a builder | `docs/sofa/evidence/player_sample_gates_2026-10-16.md`, `docs/sofa/evidence/player_line_evidence_2026-10-16.md`, `docs/sofa/history/RAPORT_BRAMKI_ZAWODNIKOW_2026-10-16.md` (`T-PLAYER-SAMPLE-GATES`) |
| `FOOTBALL_GOALS_STRETCH_FROM_UTC` | 10-17 13:37 | `goals_stretch_v2`: goals centre x exp(beta s) / exp(g1 abs(s) + g2 s^2); one set per season phase allowed (goals_for early / mid / late / final 0.018 .. 0.064, halves early only; a missing phase or no phase reads the single set); `config/sofa_goals_stretch.json`, `fit_goals_stretch.py --per-phase goals_for:early,mid,late,final goals_1h_for:early goals_2h_for:early`; replay `--goals-stretch` | `docs/sofa/evidence/goals_stretch_2026-10-17.md` |
| `FOOTBALL_COUNT_STRETCH_FROM_UTC` | 10-17 13:37 | `count_stretch_v1`: the 16 markets of `count_stretch.COUNT_STRETCH_MARKETS` outside GAME_STATE (half corners, shots by half, SOT, offsides, saves, throw-ins, goal kicks, SOT / saves / throw-ins totals), after GAME_STATE and venue prior; walk-forward NB and both after-curve checks below zero on all 16; raw NB of a fixed fit not significant for shots_1h_for (pre-2026) and offsides_for (2026-H1); offsides_1h_for left out; `config/sofa_count_stretch.json`, `fit_count_stretch.py` (from 2026-01-01); `--count-stretch` | `docs/sofa/evidence/count_stretch_2026-10-17.md` |
| `FOOTBALL_PLAYER_STRETCH_FROM_UTC` | 10-17 13:37 | `player_stretch_v1`: player_shots_for / player_shots_on_target_for centre x exp(beta s) of his own side, 0.126 / 0.117; `config/sofa_player_stretch.json`, `fit_player_stretch.py`; `--player-stretch` | `docs/sofa/evidence/player_stretch_2026-10-17.md` |
| `LINE_CURVES_FROM_UTC` | 10-18 12:48 (planned 10-19 00:00Z, moved by the operator; 10-18 mixed) | per-line football curves for the 33 keys of `config/sofa_line_curves.json` (`bet.sofa.line_curves`; source `line:<market>|<DIR>@<line>`; < 400 rows reads pooled) | `docs/sofa/evidence/line_curves_2026-10-18.md` (`T-LINE-CURVES`) |

Supremacy stretches (arithmetic `bet.sofa.supremacy_stretch`; s = the rating's
expected goal difference clamped at `MAX_SUPREMACY`, a total the home side's;
each fit on the cup-strength book): switched on (operator "włączaj już teraz")
BEFORE their refitted curves; measured for that combination first (stretched p
through the curve fitted on unstretched p, test 2026): goals_for, goals totals,
all 16 count markets and both player markets better, every CI below zero
except shots_on_target_total pre-2026 (neutral); goals_1h_for / goals_2h_for
better in log-loss but their favourite OVER legs at >= 0.70 overstated with the
old curve (-5.7 / -3.0 pp) - held back until the refit was installed (restored
to `config/sofa_goals_stretch.json` at the install, SHEET re-run by hand). To
watch on live legs: goal_kicks_for UNDER s -1..-0.5, throw_ins_total UNDER
abs(s) >= 1.5 (thin cells), shots_on_target_for / shots_1h_for ~0.5 pp lower at
>= 0.70. MODEL_ABOVE_OWN_SAMPLE removes more legs (E2E 10-17: +27) - the
stretch moves the model away from the opponent-blind sample by design.
Report `docs/sofa/history/RAPORT_DZIEN_2026-10-17.md`.

Player sample gates measurement: a footballer's sample is his starts in the
team's last 10 matches (5-10 values), so THIN_SAMPLE_FOR_BUILDER (< 10)
admitted only 10/10 starters and LINE_BEYOND_SAMPLE refused OVER 0.5 for one
who never blanked (10-15: of 57 player legs clearing curve, line evidence and x
at the sheet's price, 54 refused - 45 on the six markets; 5 printed, 2 clearing
x only at a fresh price). History OVER: refused groups realise on their curve
(+0.5..+1.5 pp; together ~0.4 pp below passing; LINE_BEYOND -0.9 [-1.8,
+0.1], 5 starts -1.9 [-2.9, -0.8] vs PASS). Superbet lines 10-12..10-15 with
line evidence: 55 legs / 37 matches -5.9 pp [-15.9, +4.5], ROI -11.7% [-23.8,
+1.2] (no edge at the price). E2E 10-15 (clock 12:59Z): +40 player singles (22
LINE_BEYOND, 18 THIN), 0 legs lost or changed, builders identical. ~14 player
singles a day expected.

Per-line curves measurement (`scripts/sofa/measure_line_curves.py`, train
2025-07..2026-03, test 2026-04..10-12): replay goals_for UNDER 1.5 -2.4 pp on
305k rows, far UNDER lines +1..+3 pp; keys chosen where the per-line curve
beat the pooled one at Superbet's quoted lines with interval below zero; 6 keys
measured worse and stay pooled (shots totals, goal_kicks_total OVER);
log-loss at p >= 0.70 -6.4e-4 [-7.0, -5.8], mean abs line gap 1.21 -> 0.92 pp;
live offered rows 10-09..10-17 gap -1.09 -> -0.57 pp, ROI unchanged (-4.54% /
-4.53%); E2E 10-18 +57 / -300 legs (player singles 52 -> 41: shots OVER 1.5,
which the pooled curve overstated -1.5 pp; a one-sided single reads `market:` or
`line:`, `confidence.OWN_CURVE_SOURCES`); settled 10-15..10-17 -599.0 ->
-582.9 u. (dropped 167 legs -9.2%). A calibration fix, not an edge. The line
evidence's base follows the --before day's latest build
(`line_curves.day_reads_per_line`), refitted for --before 2026-10-18 at the
switch: football pooled printable gap -0.68 -> -0.45 pp, other sports
unchanged. Installed 10-18 12:04Z by `install_line_curves.py` (inert before the
switch: 320,733 / 320,733 rows read alike without a line); backup
`config/backup_2026-10-18_line_curves/`. A class leg (women, season_early)
unchanged.

### CS2 player share (2026-10-21 00:00Z; operator's go 2026-10-20)

| constant | from | what | evidence |
|---|---|---|---|
| `CS2_PLAYER_SHARE_FROM_UTC` | 10-21 00:00 | the exposure's player share over `cs2_engine.SHARE_WINDOW` 40 maps shrunk with `K_SHARE_BY_STAT` (kills 8, deaths 8, assists 16, headshots 4; walk-forward on history), headshots join the exposure (`ExposureBook.families`); live, at CS2_SETTLE (`model_p`); log-loss at the emulated Superbet line 2026-04..09-27 (100,525 player-maps, 4,477 matches): kills -0.00305 [-0.00357, -0.00253], deaths -0.00111, assists -0.00402, headshots -0.01018; kills slope 0.71 -> 0.87. Calibration fix, not an edge: Superbet 09-28..10-19 blend over the devigged price includes zero in every family (kills +0.00037 [-0.0020, +0.0030]) | `docs/sofa/history/POMIAR_CS2_PLAYER_KILLS_2026-10-20.md` |

Live from 2026-10-20 (correctness, no switch): `cs2_engine.load_history` drops
a row's headshots when headshots > kills (239 rows of 2025-10-27, up to 2030;
they made B12's headshots +0.188). The CS2 player families never had a
history curve: `cs2_walk_forward_rows` carries no player rows, so their
`not_calibrated` reason is `NO_HISTORY_ROWS` from the next fit (the installed
files still say `NO_FIT_BUCKET_WITH_N>=200`); their confidence is line evidence
only. Measured on Superbet's lines 09-28..10-19 (127 series, 9,414 lines):
today's model AUC kills 0.484 vs price 0.516, adds nothing over the price; do
not build player curves on synthetic lines (at our own mean line kills is
calibrated, at Superbet-placed lines overconfident). Line evidence of the
player keys mixes the old and the new p until enough days of the new one.

### CS2 price_gap flag (2026-10-21 00:00Z; operator's go 2026-10-20)

| constant | from | what | evidence |
|---|---|---|---|
| `CS2_PRICE_GAP_FROM_UTC` | 10-21 00:00 | `price_gap` (`CONFIDENCE_ABOVE_PRICE`, `GAP` 0.03) on CS2 legs too (`price_gap.LATER_SPORTS`, `epochs.price_gap_sports`); annotation only, but a flagged CS2 leg is capped at 1/odds + `GAP` in `confidence.read_value` (read order). Measured on settled Superbet CS2 lines 09-28..10-19 whose `model_p` the installed curve puts on the coupon's floor and x, line evidence not applied: flagged 238 lines / 77 series -18.6 pp [-27.1, -10.1] vs confidence, -2.1 pp vs de-margined price; rest 234 +2.2 pp; ROI -8.8% [-23.1, +4.9] vs -0.6%. Series families alone (38 flagged) and "model favourite, market underdog" (55) show nothing. `T-CS2-PRICE-GAP-flag` registered | `docs/sofa/history/POMIAR_CS2_PRICE_GAP_2026-10-20.md` |

### Football statistics night (2026-10-21 00:00Z; standing go of 10-15; ledger group "od 10-21")

Operator 2026-10-20 evening: every Superbet football statistic, cards / fouls /
players / shots in every combination. Report
`docs/sofa/history/RAPORT_NOC_STATYSTYKI_2026-10-21.md`. Log-loss x1e-4 unless
marked, new minus old.

| constant | what | evidence |
|---|---|---|
| `FOOTBALL_REFEREE_FROM_UTC` | `referee_v1` (`bet.sofa.referees`, `config/sofa_referee_effect.json`, fit 2026-01-01..10-16): cards_points_* and fouls_* (incl. halves) centre x the referee's as-of shrunk ratio ** beta (cards 0.59, K 10; fouls 0.70-0.72), after GAME_STATE / count stretch; referee from `sofa_event_referee` (`backfill_referees.py`: 83,872 matches, 2,540 referees, 20-10) or the cached `/event`; none named = x1 (`referee_read.status` NO_REFEREE / NO_REFEREE_RECORD). Test 2026: cards_points_total -28.6 [-35.8, -22.0], cards_points_for -16.1, fouls_total -54.3, fouls_for -27.6, fouls halves -21..-67, every CI below zero, again on the 2026-H1 -> 07.. split; after the curve fouls_1h_total (<2026) / fouls_2h_total (H1) touch zero; calibration at >= 0.70 unchanged (the gain is discrimination). Live: referee named ~48 h before kick-off (0% beyond); 85.9% of cards / fouls events labelled. Not replayable yet (no labels in the replay): the next refit cannot carry it | `docs/sofa/evidence/referee_effect_2026-10-21.md` |
| `FOOTBALL_CLOSENESS_STRETCH_FROM_UTC` | `closeness_stretch_v1` (`bet.sofa.closeness_stretch`, `config/sofa_closeness_stretch.json`): x exp(g1 abs(s) + g2 s^2) after GAME_STATE / count stretch / referee on cards_points_for / _total (x0.84 at abs(s) 2) and shots_total / shots_1h_total (x1.03); walk-forward NB cards_points_total -34.6 [-43.0, -24.7], shots_total -11.2 [-15.5, -6.8]; after the curve significant on one split each, never worse; on top of the referee cards_points_total -33.4 [-47.8, -17.6], together <= 0.2 pp overclaim at >= 0.70. Declined: fouls (H1 fit +33.8 worse), corners, side counts, dispersion(abs(s)) (worse at >= 0.70 through the curves). Replay `--closeness-stretch` | `docs/sofa/evidence/football_closeness_stretch_2026-10-21.md` |
| `FOOTBALL_PLAYER_SHARE_FROM_UTC` | `player_share_v1` (`bet.sofa.player_share`, `config/sofa_player_share.json`): player_shots_for / _shots_on_target_for / _fouls_for centre = his shrunk share of his side's count over his starts (m 40 / 40 / 80, position prior) x the side's team centre today, SOT x shrunk accuracy (m_acc 40); a side without a team row keeps the old centre. Before: the centre was the raw mean of his starts (no prior); our p was right on level, 1/odds of the one-sided OVER ladders carries the margin (shots 0.5: hit 0.537, p 0.505, 1/odds 0.750). History test 2026-04..10-12: shots -235 / -197 / -124 / -76 at 0.5 / 1.5 / 2.5 / 3.5, SOT -228 / -154 / -66, all CIs below zero; Superbet settled lines 10-12..10-19: shots -178 [-240, -104], SOT -168, fouls -239 [-305, -170] (0.5 neutral). Curves fitted on the old p under-claim it by 2-6 pp at >= 0.70 - needs a refit. Fouls legs nearly stop printing (old: 57 legs hit 0.632 at ~0.73). Tackles declined (0.5 +51 worse). Not replayable yet | `docs/sofa/evidence/football_player_share_2026-10-21.md` |
| `FOOTBALL_PLAYER_COVERAGE_FROM_UTC` | SAMPLES: (a) a missing `onTargetScoringAttempt` proven zero by on + off target + blocked (213,047 / 213,047; woodwork is inside them); (b) a player with < 5 starts in the last 10 sampled from his newest <= 10 starts of the last 20 (`PLAYER_WIDE_SAMPLE_N`; history at >= 0.70 recovered rows -0.1 pp [-0.6, +0.5] vs base; vs 3-4 starts -339 [-387, -293]); (c) transliteration and inner-surname name rules (0 wrong of 23,666). SHEET +17-20% player rows, 0-2 legs a day. Replay `--player-coverage` | `docs/sofa/evidence/football_player_coverage_2026-10-21.md` |
| `FOOTBALL_PLAYER_PROPS_V2_FROM_UTC` | "Zawodnik - liczba fauli na zawodniku" as `player_fouls_drawn_for` (OVER only): `wasFouled` from /lineups, a missing key 0 only when the squad sum lies in [opponent fouls - 4, opponent fouls] (99.6%); NB on his starts (-211 [-221, -202] vs normal); curve `player_fouls_drawn_for|OVER` installed (holdout +1.79 pp [+0.32, +3.33], n 3,008). Declined: "otrzyma kartkę" (p never >= 0.70, max 0.536), "Którykolwiek z zawodników ..." (loses to a base rate in 8 of 9), player pairs | `docs/sofa/evidence/football_player_props_v2_2026-10-21.md` |
| `FOOTBALL_STAT_VARIANTS_FROM_UTC` | OFFER reads "Każda drużyna powyżej X rzutów z autu / wybić od bramki", "Każda z drużyn powyżej X odbiorów", "Strzały - Handicap", "1. / 2. połowa - liczba strzałów - handicap" (`market_mapper.classify_stat_variant`) as both_over_* / handicap_shots*; joint of the sides' samples, no curve: NO_LINE_EVIDENCE, one-sided, never a single. Declined (never 0.70 except copies of read rungs): corner parity / ranges, exact cards | `docs/sofa/evidence/football_stat_variants_2026-10-21.md` |
| `FOOTBALL_CARD_HALVES_FROM_UTC` | `bet.sofa.football_card_halves`: card points by half ("1. / 2. połowa - [<TEAM>] liczba kartek", most, handicap), side / half red cards and penalties, both teams red; a card counts in the half it was shown (komunikat 06/2022: shown at the break = 2nd half; a two-yellow dismissal split 1 + 2 is an assumption, 3.1% of matches); half centre = league as-of half share x the full-match centre (beats own half sample by 144 / 138); 20 curves installed, 18 kept (one-sided gate; every OVER of reds / pens, most_*, 2nd-half handicap, 1st-half side OVER failed). Graded 10-14..10-19: would-print 579 rows won 0.810 at 0.827 | `docs/sofa/evidence/football_card_halves_2026-10-21.md` |
| `FOOTBALL_CARD_HALVES_TERMS_FROM_UTC` | `card_halves_terms_v1` (audit 2026-10-21): half card centre = league half share x the side's live `cards_points_for` centre (rating, game state, referee, closeness; no row: rating x the same terms) - 1H side -53 [-65, -39], 2H side -87 [-105, -67], totals -26 / -52; side penalties / reds p = 1 - exp(-lambda_L exp(beta s)), s the side's expected goal difference: penalties_for -36.7 [-43.4, -30.6] (beta 0.276), penalties_1h_for -17.6, red_cards_for -6.7 (beta -0.172); red_cards_1h_for and the 1st-half totals unchanged. On the new p `cards_points_2h_for|UNDER` (-2.12 pp, n 1,261) and women's `handicap_cards_points_1h|OVER` (n 298) failed the gate and were removed 10-20 ~23:10Z (18 card-halves curves stay) | `docs/sofa/evidence/football_card_halves_terms_2026-10-21.md` |
| `DERIVED_CURVES_FROM_UTC`, `CARDS_CORRELATION_FROM_UTC`, `DERIVED_SHEET_MARGINS_FROM_UTC`, `DERIVED_SAMPLE_GATES_FROM_UTC` | operator 2026-10-21 ~04:50Z ("wszystkie rynki to wszystkie"): football joints (both_over / most / handicap of goals, cards, corners, SOT, goals halves) read their 10-17 history curves (a one-sided joint leg prints as a single: source `market:`, n >= 300), cards joints with side correlation +0.126, a joint side without a quoted ladder priced by `run_sheet.sample_centre`; `THIN_SAMPLE_FOR_BUILDER` on a joint reads each side's marginal sample (>= 10 values each; LINE_BEYOND / MODE_LOSES / MODEL_ABOVE_OWN_SAMPLE not applied), the leg carries `derived_side_samples` and never joins a builder. E2E 10-20: +49 legs (both_over_goals U 18, _1h U 12, corners O 10, SOT O 4...), 0 lost / changed, builders identical; with the per-line goals-halves curves and the joints' own line offsets (main code, 10-20 copy): 114 joint legs, every one named in Superbet's words. The joints' offsets are fitted against their curve from the switch on (`fit_line_evidence.reads_derived_curves`; until 7b41d17f the morning refresh never passed `--derived-curves`, so a joint got only the pooled -0.6 pp): both_over_goals U printable 0.836 realised 0.765 on 1,393 lines 10-05..10-19 (-7.1 pp [-9.3, -4.9]), corners O +0.2, goals_1h U -1.1. Measured 10-14: lines admitted realised below price (ROI -1.8% [-4.4, +0.7]) - accepted (operator accepts below price). Installed 2026-10-21 before the day was built (`fit_joint_curves.py`, one-sided gate, per line only - a men's leg reads its own line's curve, a failed line none): stage1 29 line curves (goals halves, saves) + 10 women; stage2 130 line curves (fouls and halves, shots and halves, offsides, throw-ins, goal kicks, tackles, corner halves; handicaps of these) + 12 women. Failed (overstate > 2 pp): both_over_shots U 10.5-14.5, _1h U 6.5, _2h U 6.5 / 7.5, handicap_shots_1h 2.5; never 0.70 on holdout: both_over offsides / throw-ins O, handicap_shots, most_ of every non-goal metric except most_shots@0. E2E 10-20 with stage2: +1 leg (handicap_corners_2h), 0 lost / changed - Superbet priced only the 'tak' side of fouls / shots / offsides 'każda z drużyn' that day | `docs/sofa/evidence/derived_curves_2026-10-14.md`, `docs/sofa/history/RAPORT_NOC_STATYSTYKI_2026-10-21.md` |

Not replayable in a refit yet: referee (labels absent from the replay), player
share (its measurement replays it; calibrate_from_cache does not). The curves of
the moved markets were fitted without them; the next refit must decide
(`prepare_refit.py install` warns for both, and refuses a replay without
`--closeness-stretch` / `--player-coverage` while those switches are on; the
gated card-halves / fouls-drawn / shot-detail curves win over a fit's own).
Morning routine (sofa-day 1a): `backfill_referees.py --days 14 --max-minutes 8` after D-1 is settled
(labels the referees of new matches; the fixture's referee comes from RESOLVE /
FIXTURE_CHECK's `/event`).

### RESOLVE reserve / youth retry and per-day misses (2026-10-21 09:20Z into the built day; operator "rob wszystko zeby zaczelo dzialac od dzisiaj"; ledger group "10-21 mieszany")

| constant | what | evidence |
|---|---|---|
| `SQUAD_SEARCH_RETRY_FROM_UTC` | `resolve.search_query` strips our "(r)", so "Atlas U21" was searched as "atlas" and Atlas FC U21 (1111909) never reached the candidates. On: a side below the senior squad whose marker-free search matched nothing and held no candidate of its level is searched again with Superbet's name (`resolve.squad_retry_queries`: bracketed markers dropped, a name marked only "(R)" + " Reserve") and only candidates of its own level are tried (`resolve.squad_level_candidate`; the senior club never again); opponent / kickoff / orientation gates unchanged. A miss recorded before the switch does not block such a name (`SofaCache.get_entity_miss(recorded_after=)`). SHADOW_SETTLE (`record_miss=False`) reads it at once (grades only the pinned id). Measured live 2026-10-21 on the 168 distinct squad sides of the 138 football board entries RESOLVE lost 10-07..10-21 (of 1,100 with a squad side): plain search held a candidate of the side's level for 71, the retry for 25 more; RESOLVE replayed on a slim DB copy, retry off vs on: +6 fixtures, all right by eye (Reserves / U21 competitions), 0 changed, 0 lost. Not this fix: "U19" sides with no U19 result (29, 23 Italian), MLS "2" sides, "B" in the middle ("Žalgiris B Vilnius") | `scripts/sofa/measure_squad_search.py`, `docs/sofa/history/RAPORT_RESOLVE_REZERWY_2026-10-21.md` |
| `ENTITY_MISS_PER_DAY_FROM_UTC` | an entity miss counts only when recorded on the fixture's kickoff day (UTC), not 7 days (`entity_miss_ttl_min`); the late RESOLVE pass also re-asks a miss older than `late_resolve.LATE_LISTING_TTL_MIN` (`SofaResolver.miss_fresh_min`). Measured 10-21 on the 127 football gaps of 10-13..10-20 with neither side known: 11 blocked by an older miss while Sofascore had the game; the late pass of 10-21 08:48Z could not re-ask Ravasio - Bouchelaghem / Sharma - Aggarwal (misses of 10-20 05:40Z). Cost: one search per unbridged name per day | `docs/sofa/history/RAPORT_RESOLVE_PUDLA_2026-10-21.md` |

### RESOLVE late pass (2026-10-21 08:48Z into the built day; operator "Włączaj od razu!"; ledger group "10-21 mieszany")

| constant | what | evidence |
|---|---|---|
| `LATE_RESOLVE_FROM_UTC` | a rebuild while the day is live (`rebuild_plan` step 0, after ensure_bridge, soft) re-asks RESOLVE for the board entries no fixture bridges whose board start is > 20 min ahead (`bet.sofa.late_resolve.candidates`; 00:00Z placeholders skipped) with `run_resolve._resolve_one`, listings read fresh (`LATE_LISTING_TTL_MIN` 30), entity misses honoured as in RESOLVE; an event the day already holds is never touched; a new open fixture is appended to 02 and only it goes through `run_offer` / `run_samples` / `run_sheet --event-ids` (merged, every other row kept, `late_resolve.merge_by_event`); `late_resolve.json` records passes and carries a half-done event on. Measured 2026-10-21 (read-only): 65 tennis entries never bridged 10-07..10-20 while their game later sat in a known player's listing, 39 with an id above every id their day's RESOLVE bridged (football 4); live replay 08:40Z: 2 of the day's open unbridged tennis entries resolve with today's code and no alias; a lost event ~1.2 printed legs (tennis), ~8.6 (football). Adds fixtures, changes no p | `docs/sofa/history/RAPORT_POZNY_RESOLVE_2026-10-21.md` |

### RESOLVE squad-level alias (2026-10-21 10:30Z, operator "Włączaj od razu!"; 10-21 mixed, ledger group "10-21 mieszany")

| constant | what | evidence |
|---|---|---|
| `FOOTBALL_SQUAD_LEVEL_ALIAS_FROM_UTC` | the last football fallback, after the exact match and the searched anchor (it never changes a fixture they bridge): the searched candidates' listings plus up to 3 search results of an alias level (`resolve.squad_alias_candidate`: same club by level-free name, gender, not simulated) are read for the ONE game within 60 min of Superbet's start whose sides are the board's by name with the level words removed (`resolve.level_free_name`; searched side `part_score` >= 90 `SQUAD_ALIAS_OWN_SCORE`, opponent > 82) and by ONE pair-consistent level shift (`resolve.squad_level_shift` / `squad_level_alias`: same non-senior level, U-bands one year apart, reserve <-> U19..U23 `SQUAD_ALIAS_RESERVE_AGES`; Sofascore's trailing "2" read as reserve by `resolve.football_squad_levels` only - `names.normalize_name` / `team_levels` / cache keys unchanged; never senior <-> anything; both non-senior board sides must share the shift, a senior board side must be senior on Sofascore), F25 order, board gender, not postponed; two such games refuse; vetoed when a team the opponent's own search names (or its verified entity) plays ANOTHER game within 60 min (`resolve.squad_alias_veto`, one search + <= 3 listings, only once a game is found). Fixture FUZZY, `match_rule` "SQUAD_LEVEL_ALIAS:<board>-><Sofascore>", never cached as verified; a miss recorded before the switch does not block. Backtest 10-05..10-20, 6,534 bridged fixtures, each side searched, candidates = true team + every alias namesake of the database's listings: real opponent 0 wrong (as is 1,698 right; board level shifted on both sides 3,429 right, 257 refused, 110 vetoed; one-sided 2,509 right; half-shifted 0 accepted); decoy opponent (another bridged side of the same tournament / day) 10 of 9,022 accepted - 3 fixtures, opponent a token subset of another club (Zurich / Grasshopper Club Zürich, Cavigal Nice / Nice, B36 / HB Tórshavn) - vs the ordinary name gate's 20 of 2,848 on the same decoys. F2 recall (10-21 live search replay): 18 of 23 (12 Primavera 2 U19->U20, 4 Central America / India reserve->U19/U20, 2 MLS Next Pro "2"); refused Pisa - Ascoli and Modena - Cremonese (one side's level differs - pair consistency; the measured loose variant gets both, 0 wrong too, not installed), Mechelen B (Sofascore names the side as the first team), Union SG B (no candidate), Leuven B - KRC Harelbeke (opponent 81.8). Not measured: live search ranking for the bridged set (search not cached); the alias candidates' listing cost on a full day | `scripts/sofa/measure_squad_level_alias.py`, `tests/sofa/test_resolve_squad_level_alias.py`, `docs/sofa/history/RAPORT_RESOLVE_POZIOM_2026-10-21.md` |
| `FOOTBALL_SQUAD_LEVEL_ALIAS_LOOSE_FROM_UTC` (2026-10-21 11:30Z, operator "Włącz!"; 10-21 mixed) | the alias without pair consistency: two non-senior board sides may each shift on their own (`squad_level_shift(..., loose=True)`; Pisa U19 - Ascoli U19 as Sofascore's Pisa U19 - Ascoli U20); never the senior squad. `--loose` on the same backtest: real opponent 0 wrong, the same 10 of 9,022 decoys; F2 recall 20 of 23 | `scripts/sofa/measure_squad_level_alias.py --loose`, `tests/sofa/test_resolve_squad_level_alias.py`, `docs/sofa/history/RAPORT_RESOLVE_POZIOM_2026-10-21.md` |

### RESOLVE short-name search (2026-10-21 11:00Z, operator "Włączaj od razu!"; 10-21 mixed, ledger group "10-21 mieszany")

| constant | what | evidence |
|---|---|---|
| `FOOTBALL_SHORT_NAME_SEARCH_FROM_UTC` | RESOLVE's short-name search (`bet.sofa.short_name_search`, called by `run_resolve._resolve_one` after both sides failed - normal search, reserve retry, searched anchor): each side searched by its 2 longest words of >= 4 letters (resolve stopwords + club words out, a "...spor" word also without "spor"; `short_name_queries`), up to 5 fitting results per query, a result counting only when it holds the query as a whole word, has the side's gender / level / unmarked squad words and the query is not a word of the other side (`short_candidate_fits`); a game is accepted only when side A's candidates (verified entity alone, else normal search + short) hold its HOME team and side B's its AWAY team, within 60 min, gender, levels, squad words, not postponed, neither name contradicted (each name carrying a word of 4+ letters the other lacks: Cheltenham / Swindon Town, Real / Atletico Madrid B, `name_contradicts`), no candidate of the side's own name (`part_score` > 82) playing another game in the window (`named_elsewhere`), the ONE such game, at least one side through a short query (`short_name_pair_event`). FUZZY, `match_rule` "SHORT_NAME:<BOTH\|A\|B>", never cached as verified; a pair that found nothing is a miss for its day (`(short) <a> v <b>`). Backtest 10-05..10-20, 6,534 bridged fixtures, short results stood in by every listed team the rule admits: true pair 5,193 right / 0 wrong (531 none, 810 no short side); short only 3,339 / 0; true team of one or both sides hidden 0 accepted of 6,534 x 3; decoy opponent (another bridged side of the same tournament / day) 17 of 17,504 accepted (Dundee FC / Dundee United, HB / B36 Torshavn, Kuwait SC / Al Arabi Kuwait...); before the contradiction check and the veto 266 decoys, 21 hidden-team accepts (Bedford Town, Plymouth Parkway, Unia Swarzedz) and 1 true-pair wrong (Maccabi for Hapoel Petah Tikva U19). F3 live replay (22 gaps of 10-13..10-18, `_resolve_one` on a DB copy): 8 right, 0 wrong; Modica - Athletic Club Palermo refused only by its hindsight status "interrupted"; lost: 11 one-sided (by design), Avellino / Catanzaro U19 vs Sofascore U20 (F2), MEG & Centre (two Sofascore events of the game), Taipei Xiongzan / Taipei Bravo! (contradiction). Cost: 2.5 extra searches per lost pair (F3 mean), ~31 lost football pairs a day 10-05..10-20 (2-123), so ~80 searches a day + up to 5 listings a query (most cached) | `scripts/sofa/measure_short_name_search.py`, `tests/sofa/test_resolve_short_name.py`, `docs/sofa/history/RAPORT_RESOLVE_KROTKA_NAZWA_2026-10-21.md` |

### RESOLVE searched anchor (2026-10-21 10:00Z, operator "Włączaj od razu!"; 10-21 mixed, ledger group "10-21 mieszany")

| constant | what | evidence |
|---|---|---|
| `FOOTBALL_SEARCHED_ANCHOR_FROM_UTC` | K8's day anchor for a SEARCHED (unverified) football side, tried only when nothing matched by name: a fitting search candidate named as the side (`part_score` >= 90 `SEARCHED_ANCHOR_OWN_SCORE`, same squad level, same unmarked "2 / C" word) has the ONLY game within 60 min of Superbet's start (two games of two candidates refuse), Superbet's order (F25), board gender, not postponed, opponent's squad level (`resolve.searched_anchor_event`); the opponent agrees weakly (`resolve.searched_anchor_agreement`): VETO first - its own search (3 fitting results) or verified entity names ANOTHER team strongly (> 82) - then MUTUAL (one of them is the other side), NAME (`part_score` >= 65 `SEARCHED_ANCHOR_OPPONENT_SCORE`), SHARED_WORD (`shadow_opponent_agrees`, 15 min). Fixture `identity` FUZZY, `match_rule` "SEARCHED_ANCHOR:<how>"; never cached as verified; a miss recorded before the switch does not block. Backtest 10-05..10-20, 6,534 bridged fixtures, each side as the searched one with impostor candidates (every listed team named as the side): true opponent 0 wrong (8,674 right; anchor alone with the name hidden 5 wrong of 11,650, every one refused by the opponent check); decoy opponent (another bridged side of the same tournament / day) 16 of 29,109 accepted with the veto stand-in, 639 without it (16 of the 885 decoys no strong name vetoes = 1.8%); opponent >= 50 measured and rejected (3,237 decoys without veto; Hannoverscher / Karlsruher 62, Chertsey / Yate 64 were real wrong games); own name > 82 rejected (Worcester City for Gloucester City 82.8, Los Angeles FC for LA Galaxy 88.0). F1 (28 entries, live search replay 10-21): 20 identified, Sutton / Kelantan / Karvan / Odysseas refused; lost Gabala (normalize_name folds "Qəbələ" to "qbl"), Jonava - BFA (27), WKS, Pemba, UST, Videoton, Astra (vetoes / names), Levante (postponed). Not measured: the live search ranking on the bridged set (search is not cached) | `scripts/sofa/measure_searched_anchor.py`, `tests/sofa/test_resolve_searched_anchor.py`, `docs/sofa/history/RAPORT_RESOLVE_KOTWICA_WYSZUKANA_2026-10-21.md` |

### SAMPLES identity gate per family (2026-10-21 10:50Z into the built day, operator; 10-21 mixed, ledger group "10-21 mieszany")

| constant | what | evidence |
|---|---|---|
| `IDENTITY_GATE_PER_FAMILY_FROM_UTC` (2026-10-21 10:50Z) | `metrics.check_identities` was one verdict for the whole match and SAMPLES applied it to every metric (Roma - Real 16938872: Real's shots 16 vs 8 + 8 + 1, no woodwork, all 52 of Real's metrics dropped). On (`metrics.identity_failures` + `identity_gap_for_metric`): shots identity -> only `shots_*` / `shots_on_target_*` (halves; shot handicaps / both-over through `shots_for`); goal incidents != score -> only incident metrics (card points incl. halves, reds, penalties); home period sum -> goals and reds / penalties (a subset of `goal_score_inconsistent`); tennis `gamesWon` -> whole match as before; a metric not in `FOOTBALL_METRICS` / `CARD_INCIDENT_SCOPES` -> any failure. Same rule in `settle.historical_sample` / `run_backfill.py` (SETTLE grading never used this gate). `03_samples.json` entries carry `identity_gate: "per_family"`; `rebuild_plan` step 1c re-runs `run_samples.py --event-ids` (bridge, soft) and `run_sheet.py --event-ids` for open football fixtures without the marker and with an `INTERNAL_INCONSISTENT` gap (`identity_unsampled`). Curves: the replay (`calibrate_from_cache` / `prepare_refit`) never called `check_identities` - fitted with no identity gate at all, so this brings SAMPLES closer to the curves' replay, not away; no refit needed for this | `scripts/sofa/measure_identity_gate.py` on 03_samples 10-17..10-21: (fixture, metric, event) gaps INTERNAL_INCONSISTENT 2,708 / 2,091 / 757 / 1,336 / 859, restored 1,677 / 1,090 / 311 / 417 / 335 (goals, corners, cards, saves, offsides, fouls); bias (cache football 07-01..10-21, match bootstrap): shots-only matches (n 253) vs kept (~29k) goals -0.07 [-0.30, +0.17], corners +0.30 [-0.13, +0.72], card points +0.14 [-0.31, +0.60], fouls -0.65 [-1.49, +0.10]; goal-incident matches (n 57) goals +0.83 [+0.34, +1.37] by construction (a placeholder list fails only off 0-0, the old gate kept those feeds' 0-0s); `docs/sofa/history/RAPORT_BRAMKA_TOZSAMOSCI_2026-10-21.md` |

### Basketball player lines v2 (2026-10-23 00:00Z; standing rule: no leg prints before its own lines)

| constant | what | evidence |
|---|---|---|
| `BASKETBALL_PLAYER_V2_FROM_UTC` | SHADOW reads nine more NBA player lines (`shadow.PLAYER_V2_MARKETS`: 231804 FT made, 231805 FT attempts, 231806 / 231807 field goals made / attempted, 231808 / 231809 twos made / attempted, 231810 threes attempted, 231811 personal fouls, 200985 turnovers; one `/lineups` key each), by the record's day and clock; snapshots carry `player_v2_rule`, sport legs too. p = `player_model` (player_rate_v3, installed constants, not fitted on these families); SHADOW_SETTLE grades from the player's own row; no curve, `line_evidence.read` without a base reads only the key's own bucket (no pooled offset), so `NO_LINE_EVIDENCE` until 50 lines / 15 games a bucket - nothing prints on day one, no ledger epoch group. `leg_relations`: shots of one kind linked (`_PLAYER_COMPONENTS`; points vs threes now DEPENDENT too), made shots feed the score. Not read: first-quarter player lines (no per-quarter box), "N+" milestones (one-sided), most / first, double / triple double. A refit of `fit_player_model.py` now includes these nine families in its objective | live probe 2026-10-22 (2 NBA games, ~14 players a game per family, both sides quoted; none on EuroLeague / EuroCup / ABA / ACB); keys on 2,048 stored boxes / 39,088 appearances 99.96% present, points / field-goal identities exact. History replay of the installed model, test split (kickoff >= 2026-07-01, ~47k player-games a family, line = sample median half-integer, not Superbet's): band 0.7-0.8 claimed / hit FT made 0.742 / 0.753, FT att 0.739 / 0.763, FG made 0.735 / 0.723, FG att 0.732 / 0.709, twos made 0.738 / 0.747, twos att 0.735 / 0.730, threes att 0.739 / 0.751, fouls 0.738 / 0.747, turnovers 0.742 / 0.743 (old families: points 0.740 / 0.705, threes 0.743 / 0.759); above 0.8 the FG families over-claim (FG made 0.838 / 0.682, n 768). Registry `T-BB-PLAYER-V2-calibration`; `tests/sofa/test_basketball_player_v2.py` |

### Measured sports: the rolling day window (2026-10-23 00:00Z; operator's decision 2026-10-22; ledger group "od 10-23")

| constant | what | evidence |
|---|---|---|
| `SPORT_LATE_WINDOW_FROM_UTC` (2026-10-23 00:00Z), `LATE_WINDOW_END_H` 5 | A hockey / basketball / volleyball / CS2 game belonged to the UTC day of its start, so NBA / NHL games after 00:00Z fell to the next day's coupon, whose morning build found them under way. On, `sport_identity.day_window(D)` = [end(D-1), end(D)), end(D) = D+1 05:00Z (`epochs.sport_late_window(D)`, read by the DAY alone so the windows partition the timeline: 10-22 = [10-22 00:00Z, 10-23 00:00Z), 10-23 = [10-23 00:00Z, 10-24 05:00Z)). Read by SPORT_IDENTITY, SPORT_CONFIDENCE, `rebuild_plan.observe_sport`, COUPON_ASSEMBLY (`build_coupon.in_day_window`; football / tennis keep the UTC day, builders too) and `day_status` (day over at end(D), D+1's snapshot file read too). SHADOW / CS2 of D fetch a D+1 game starting before end(D) once even beyond the horizon, into D+1's file (`run_shadow.snapshot`, `run_cs2.snapshot`). A leg starting on D+1 carries `window: "late"`; an event on D-1's printed 11_coupon.json (singles + builders) is `ALREADY_PRINTED_PREV_DAY`. The loops' mornings settle D+1's file up to end(D) (`settle_shadow.py` / `settle_cs2.py --date D+1 --kickoff-before`; SETTLE_AFTER 4 h, so only games started by ~01:15Z grade that morning, the rest a day later with D+1's own settle); grading reads each leg's `source_date` file as before. The late games are priced only by the operator's manual evening rebuild (`rebuild_day.py --date D`, ~20:00-21:00Z; morning legs stay locked) - not automated. A scope change, no curve or estimator changes | operator 2026-10-22; 10-22's last SPORT_CONFIDENCE refused 276 hockey and 4,927 basketball sides KICKED_OFF (`runs/sofa/2026-10-22/08_confidence_sports.json`; 3,893 basketball / hockey rows in the planning pass's build); 10-21's files held 38 games starting 10-22 00:00-05:00Z (8 hockey, 18 basketball, 10 volleyball, 2 CS2), none on file by 20:00Z under the old 3 h horizon (read-only replay of `sport_identity.snapshot_events`); `tests/sofa/test_sport_late_window.py`; registered `T-SPORT-LATE-WINDOW` |

### Basketball: the league rate restarts after an off-season (2026-10-23 00:00Z; operator's go 2026-10-22 ~10:21Z; ledger group "od 10-23")

| constant | what | evidence |
|---|---|---|
| `LEAGUE_SEASON_RESTART_FROM_UTC` (2026-10-23 00:00Z), `LEAGUE_SEASON_RESTART_SPORTS` {basketball}; `football_rating.SEASON_GAP_S` 45 d, `SEASON_PRIOR_MATCHES` 10, `SEASON_RESTART_LEVEL_ONLY` True | The score model's league rate (`_League`, `ALPHA_LEAGUE` 0.02, ~ the last 50 games) carried a season's end into the next: the NBA (132) read 218.1 points on 10-21 (its May / June 2026 playoffs 215 / 206) against 228.6 for October's first 14 games; the model sat 13.2 points under Superbet's main total on 13 games and a replay printed 42 NBA legs on 10-21 / 10-22, 36 UNDERs on halves / quarters. On (`RatingBook.season_restart`, set only by `score_model.build_model(season_restart=...)`; football never): a league whose next game comes >= 45 days after its last reads the plain mean of the ended season (playoffs included; `_League.season_mean`, needs >= `MIN_LEAGUE_MATCHES` of it), and from its first new game its LEVEL (home + away) restarts from that mean worth 10 games (step 1/(w+1) down to `ALPHA_LEAGUE`), the home share at `ALPHA_LEAGUE`. The match count `n` (the 30-game gate) is never reset. Read by SPORT_CONFIDENCE (`DbForecaster`), `settled_shadow_rows` (day's rule), `walk_forward_rows(season_restart=)`, `fit_sport_confidence` (`--league-season-restart`, else the `--before` day's rule; `fitted_from.league_season_restart`), `fit_sport_derived` (`estimator_switches`). The installed basketball curve (`.next.json`, fitted 2026-10-14 on the old rule) is NOT refitted: a refit on the rule was measured worse on settled Superbet lines and not installed (2026-10-22, section (d), `REFIT_KOSZ_SEZON_2026-10-22.md`) | Walk-forward A/B on copies of the DB (`data/refit_2026-10-22/league_season/`, `measure_restart.py`; as `walk_forward_rows`: rebuild every 30 days, book updated game by game, live switches; both arms scored on the union of their synthetic lines of every coupon game-line family; 1,000 sims; game bootstrap), 2024-09..2026-10-22, log loss per line new - old: **NBA** 2,644 games -0.0006 [-0.0010, -0.0001], first 30 days of a season (448 games) -0.0030 [-0.0050, -0.0012] (totals -0.0125, team totals -0.0079, halves -0.0034, quarters -0.0014; winner / handicap ~0); level actual - model at season starts 2024 +2.3 -> +1.4, 2025 +1.1 -> +0.6, 2026 (14 games) +10.3 -> +0.6; squared total error -2.84 [-4.60, -1.08] per game. **Other basketball** (1 in 20, 2026-09.. 1 in 4) 4,243 games -0.0001 [-0.0005, +0.0003], no family's interval above 0. Pooled (NBA + thinned other, 6,887 games) -0.0003 [-0.0006, +0.00004] - touches 0; pooled season starts -0.0009 [-0.0018, -0.0001]. Printable rows (curve >= 0.70) realised - confidence unchanged (NBA -2.0 pp both arms; other +1.3 / +1.2). The level-only form was chosen AFTER the pre-registered both-sides form (K 10) measured winner +0.0018 [+0.0003, +0.0031] / handicap +0.0013 [+0.0001, +0.0025] worse outside the NBA (NBA -0.0005 [-0.0010, -0.0001]) - on the same windows, so its margin over that form is in-sample. Replay of 10-21 / 10-22 (`replay_1021.py`, model cut 20 min before each kick-off): 42 NBA legs (36 UNDER, 3 handicap T2, 3 winner / 1X2 T1) -> 14 (6 UNDER, 1 OVER, 3 handicap T2, 4 winner / 1X2 T1); model minus Superbet's main total -13.2 -> -3.8 points. Report `docs/sofa/history/NBA_SEZON_STAWKA_LIGI_2026-10-22.md`; `tests/sofa/test_league_season_restart.py`; registered `T-BB-SEASON-RESTART-superbet` |

### No curve from our settled days alone (2026-10-24 00:00Z; operator's go for fixes 2026-10-23; ledger group "od 10-24")

| constant | what | evidence |
|---|---|---|
| `LIVE_ONLY_CURVE_REFUSED_FROM_UTC` (2026-10-24 00:00Z) | `fit_confidence` read every `sofa_settled_row`, replayed (`run_date` `cache-calibration`) and live alike, so markets the history replay does not price got curves from our settled days alone (found 10-22, `REFIT_PILKA_2026-10-22.md` "Znalezisko"). Tool fix (live at once, no effect on what prints): the fit tracks per key whether a replayed row reached it; a key reached only by live rows gets no curve (by_market, direction, thin, class sections, per-line curves, pools) and is listed under `live_only_refused` (fit output JSON and file; `--classes-only` / `--line-curves-only` in their `*_fitted_from`); a separately fitted curve carried in (`fit_meta.carry_separately_fitted_curves`) is not listed. A table without `run_date` (hand-built fixtures) counts every row as history. Switch (installed curves): the 50 keys of `config/sofa_live_only_curves.json` are stripped by `live_only_curves.for_day` in `run_confidence` and in `fit_line_evidence` (base of the `--before` day); such a key has no curve and no pool stands in (`Calibration.no_pool_keys`), so it reads its own Superbet lines or `NO_LINE_EVIDENCE`; the unproven-market ceiling stays the full file's. By the day and the build clock | Fixed fit re-run on `data/refit_2026-10-17/sofa_replay.db` (the installed curves' DB): 50 keys refused, all installed, none separately fitted; the 283 other top-level curves byte-identical to the installed ones. All tennis: `serve_points_*` (match / set 1 / set 2, for / total), `aces_set1/2_*`, `double_faults_set1/2_*`, `tiebreaks_total`; men 36 (8 `by_market`, 2 direction, 26 thin), `tennis_women` 14 thin; 100-1,167 rows a key, 15,029 in all; **no bucket >= 0.70 in any of them**. Legs 10-13..10-22: 0 printed or gated legs read one of these curves (6 printed `tiebreaks_total` UNDER legs of 10-15 / 10-16 read `sb:` already). Replay of 10-21 / 10-22's refusal rows of these markets (installed line evidence): ~500 rows a day change their read (pool capped by a thin bucket or a sub-0.70 curve -> own lines / NO_LINE_EVIDENCE), 0 change printability. Report `docs/sofa/history/KRZYWE_TYLKO_Z_NASZYCH_DNI_2026-10-23.md`; `tests/sofa/test_live_only_curves.py` |

### Coverage audit 2026-10-23 "ALL IN" (2026-10-24 00:00Z; operator's go 2026-10-23 ~13:50Z; ledger group "od 10-24")

Plan P1-P14 of `docs/sofa/history/AUDYT_POKRYCIA_2026-10-23.md` (section 7);
implementation report `docs/sofa/history/AUDYT_POKRYCIA_WDROZENIE_2026-10-23.md`.
Operator's rule: items without a measurement (P2, P8, P9, P12, P14) on once code
+ tests pass; measured items (P1, P3, P4, P5, P6, P7) on only if better out of
sample (or, for a coverage fix, the added rows calibrated and nothing worse on
the old rows). Every switch is read by the day and the build clock
(`epochs._audit_1023_on`); off = the old call exactly (no new argument passed).
`SAMPLE_CONFLICT_CUT_FROM_UTC` (P1) ON: an ENTITY_CONFLICT side keeps its
newest 10 matches after the newest clash (only when it has 10); football
2025-10-01..10-20, installed curves, match bootstrap: 8,339 sides / 7,709
matches recovered, printable recovered rows 93,631 realised - confidence
+0.51 pp [+0.15, +0.85], minus clean +0.35 [-0.05, +0.75]; shots_for -4.6 pp
[-6.6, -2.6] on 2,144 rows (1 of 23 markets); 2 friendly tournaments in a
switch-only key (`excluded_from_sample_conflict_cut`, categories unverified;
`find_friendly_competitions.py` counts it as reviewed).
Refits: `prepare_refit.py` install warns (`replay_switch_warnings`, never
refuses) while P1 / P3 (football) / P5 / P14 is on - `calibrate_from_cache`
replays none of them; `fit_sport_confidence.py` warns for P7 (CS2) and P13
(volleyball) and records `fitted_from.unreplayed_switches`. `rebuild_plan` has
no marker for P1 / P3 / P5 / P14: a SAMPLES / SHEET built for 10-24 before
00:00Z would stay on the old rules.
Football
(main session, from agent A's measurements 2026-10-23):
- `PLAYER_HISTORY_ANY_TEAM_SPORTS` += football (P3): a thin sample is topped up
  by player id from cached lineups of the peers = the opponents of the side's
  sample proper; each peer's newest 20 matches (`FOREIGN_PEER_GAMES`, listing
  read to `PEER_LISTING_LIMIT` 40) go through the sample proper's acceptance
  (`samples.peer_history`: finished, before kick-off, no friendly, one listing
  per match, RESERVE_SQUAD, one squad per id, P1's cut and
  `excluded_from_sample_conflict_cut` under P1), one row per (match, peer),
  statistics read with the kick-off (a provisional row proves no zero).
  Re-measured 2026-10-23 on this live rule (review R2 #1-#3, #8; target matches
  2026-08-01..10-20, 3,371, installed curves, histories under P1, match
  bootstrap): added printable rows 5,497 (562 matches) realised - confidence
  +0.25 pp [-0.82, +1.28], added minus base +0.07 pp [-1.03, +1.10]; no
  market's added interval excludes zero (shots UNDER -0.94 [-3.24, +1.19],
  1,316 rows); peers reach ~5.3% of thin player cases; old rows unchanged by
  construction -> ON (`scripts/sofa/measure_audit1023_p3_any_team_football.py`).
  Caveat: window = season start; shots / SOT / fouls / tackles centres from
  `player_share` do not see foreign games.
- `PLAYER_SLUG_NAME_FROM_UTC` (P5) ON: slug fallback; false-match test on the
  15,423 newest lineups (600,124 entries): same person 24,321, another 0; live
  10-21..10-23 4 / 4 / 6 names recovered, each one id
  (`scripts/sofa/measure_audit1023_p5_slug.py`); `contracts` + SETTLE
  (`run_settle.player_token_names`) admit "slug".
- `PLAYER_OMITTED_ZERO_FROM_UTC` (P6) stays None, refit not installed: new
  reader + refit curve vs old, out of sample, log loss +0.00030 [-0.00025,
  +0.00086]; on rows the old reader graded +0.00080 [+0.00025, +0.00141]
  (`scripts/sofa/measure_audit1023_p6_offsides.py`).

| constant | what | evidence |
|---|---|---|
| `IDENTITY_FRESH_RECHECK_ALL_FROM_UTC` (P2 / B2) | `sport_identity.identify_event(fresh_all)`: the K5 fresh re-ask fires on ANY refusal read from a cached team page within `FRESH_RECHECK_WITHIN` (3 h) of the start (not only `NO_GAME_WITHIN_1H`), every sport, once per team per run; then the second team's page (its resolved id, else its query id; cache first, fresh in the window). Record fields `second_team_id`, `second_listing_from_cache`, `second_fresh_recheck`, `identified_by_second_team` / `second_team_reason`; `NOT_ON_SOFASCORE` reads the first team's page and needs the second's to agree: a second page that shows the game but refuses it (AMBIGUOUS, START_GAP...) leaves `NO_GAME_WITHIN_1H` with `absence_contradicted_by_second_team: <reason>` (review R1 F4); breaker / `BRIDGE_ABORTED` unchanged. No measurement (operator) | cost upper bound 179 / 123 / 156 extra listing requests on 10-21 / 10-22 / 10-23 (partial), ~15 s of bridge a day (`scripts/sofa/measure_audit1023_p2_recheck_cost.py`); `tests/sofa/test_audit1023_p2_fresh_recheck.py` (5 of 8 fail on HEAD) |
| `SPORT_QUERY_ANCHOR_FROM_UTC` (P4 / B3), `sport_identity.QUERY_ANCHOR_SPORTS` {volleyball} | `sport_identity.match_query_anchor`, after `match_shadow` refuses and no side has a resolved id: the query team's ONE game at Superbet's exact start (`QUERY_ANCHOR_MAX_GAP` 0), gender, not postponed, own name >= 90 (`QUERY_ANCHOR_OWN_SCORE`) and same squad; opponent VETO first (its `TeamResolver.query_ids` non-empty and the game's opponent not among them; `run_sport_identity` passes `anchor_opponents=resolver.query_ids`), then MUTUAL / NAME >= 65 / SHARED_WORD; two games = AMBIGUOUS. `match_method` QUERY_ANCHOR + `query_anchor_rule`; a refusal writes `query_anchor_reason`. Not in `NAME_METHODS` / `OPPONENT_METHODS`: the entity map learns no name from it | backtest 10-05..10-23 on the DB copy, last SPORT_IDENTITY record per event, ids hidden (`scripts/sofa/measure_audit1023_p4_query_anchor.py`): volleyball 1,308 true-team-as-query + 1,172 today's-query-id picks, **0 wrong** (3 impostor ids, all refused); decoy opponent accepted 18 of 15,280; recall 11 of 96 query-only refusals (8 = the settle's event, 0 contradicted, 3 unsettled; OK Maribor - ACH Lublana 10-23). Hockey 0 wrong / 4,985, recall 4; basketball 0 / 5,760, recall 15 - clean but out of scope (adding them is the operator's call). Calibration of added legs not measured (11 events in 19 days). `tests/sofa/test_audit1023_p4_query_anchor.py` |
| `PLAYER_HISTORY_ANY_TEAM_FROM_UTC` (P3 / K7 / B1), `PLAYER_HISTORY_ANY_TEAM_SPORTS` {hockey, football} | `player_model.load_appearances(any_team=True)` (needs `PLAYER_TEAM_FROM_SIDE`): the player's own sample also reads the peers' `last` lists (the two teams' opponents in their loaded games), read by side, marked `Appearance.foreign` - own sample only, never the pool (`line_probability`); `find_player` asks the peers only on NOT_IN_HISTORY, strict rule, two agreeing = NAME_UNCERTAIN; rows `player_history_rule: "any_team_peers"`. Per sport; a call without `sport` is football's (`samples.py`; football in the set from the P3 football measurement, bullet above). SHADOW_SETTLE's settle-time number reads it too by the game's day. Constants resolve per day (`player_model.params_path_for`: a staged `config/sofa_player_model.next.<YYYY-MM-DD>.json` from its day and clock) - none staged | settled Superbet pre-game player lines 09-29..10-22, DB copy, box's player, side rule in both readers, 1,000 game bootstraps (`scripts/sofa/measure_audit1023_p3_player_any_team.py`): **hockey** 24,838 sides / 155 games, p on 22,418 -> 24,294; common sides log loss -0.0018 [-0.0034, -0.0003], Brier -0.0007 [-0.0012, -0.0002] (still worse than the price: +0.0070 [+0.0027, +0.0111] vs +0.0088); 2,240 sides whose p moved -0.0181 [-0.0354, -0.0030]; 938 added favoured sides claim 0.667 hit 0.647, -0.020 [-0.055, +0.013] (calibrated); pre-game name path 6,085 -> 6,205 as the box, 1 new wrong player (0.016%) -> ON. **Basketball** 27,864 sides / 245 games: common -0.0013 [-0.0045, +0.0019]; 2,015 added favoured sides claim 0.627 hit 0.544, -0.083 [-0.115, -0.052] -> OFF (section b). Hockey refit on the new reader (`fit_player_model.py --sport hockey --any-team`: prior_games 2.0, calibration_b 0.930) vs installed constants on it: -0.0003 [-0.0008, +0.0001] -> not installed (`data/refit_2026-10-23_allin/p3/fit_hockey_any.json`). Line evidence of hockey `player_*` keys was built on the old p (~9% of sides move). `tests/sofa/test_audit1023_p3_player_any_team.py` |
| `CS2_LINEUP_ELO_UNRATED_FROM_UTC` (P7 / B8) | `cs2_engine.RatingModel.home_logit`: a pair whose team ids are not both `MIN_MAPS_RATED` reads the lineup gap through its own calibration (`cs2_engine.fit_unrated`: the rated lineup intercept, slope fitted on the unrated pairs' walk-forward points; `u_fit >= MIN_FIT`); rated pairs unchanged. Read by SPORT_CONFIDENCE (`build_ratings(..., lineup_unrated)`) and `settle_cs2.attach_model` (offer day + kickoff). Numbered-map lines of an unrated pair read `p_map_nr` with the rated pairs' order / pool terms. A leg whose side has no number, or another one, without the rule carries `lineup_unrated_rule: "cs2_lineup_unrated_1023"` (`cs2_engine.LINEUP_UNRATED_RULE`, `run_sport_confidence.DbForecaster.unrated_rule`; legs only - the settled CS2 rows carry no marker). No curve refit | walk-forward on the DB copy 2025-10-23..2026-10-22, 7-day refits, evaluated from 02-20, series bootstrap 2,000 (`scripts/sofa/measure_audit1023_p7_cs2_lineup_unrated.py`): 567 series / 1,221 maps gain a number (111 series in the last 30 days), 8,575 rated series 0 rows changed; maps log loss 0.628 vs home share 0.690 (-0.062 [-0.078, -0.046]); realised - claimed home -0.8 pp [-3.6, +2.0], favourite +1.7 pp [-0.9, +4.3], slope 1.12 [0.95, 1.33]; series favourite +2.7 pp [-1.0, +6.3]; from 06-20 only favourite -1.1 pp [-4.4, +2.3]. Variant chosen among three on these data (rated calibration alone: slope 1.83 [1.54, 2.15]; free intercept: home -3.2 pp [-5.9, -0.3]). `p_map_nr` on the unrated group (same walk-forward with `fit_map_terms` per refit, review R1 F2): log loss -0.0017 [-0.0037, +0.0002] vs without the terms, favourite +0.4 pp [-2.2, +2.8], slope 1.08 - calibrated, kept. Not measured on Superbet lines. `tests/sofa/test_audit1023_p7_cs2_lineup_unrated.py`, `test_audit1023_p7_unrated_marker.py` |
| `NAME_RULES_1023_FROM_UTC` (P8) | CS2: `cs2.ROSTER_MARKER_FOLD` ("prospect" = the roster marker "prospects"; Sofascore "Inner Circle Prospect" / Superbet "Inner Circle Prospects") in `esports_score` / `pick_event` / `series_orientation`, read by SPORT_IDENTITY (`match_cs2`, `match_cs2_anchored`, `_cs2_same_roster`) and `settle_cs2`; `cs2_engine.player_id(prefix)`: a nickname found by prefix as settlement does (one roster nick >= `NICK_PREFIX_MIN` 5 letters; two = nobody), via `model_probability(name_rules)`, tried only when neither roster has the exact nickname (settlement's order, `cs2.MapResult.player`; review R1 F1). Hockey: `player_model.names_agree(translit)` folds ue/oe/ae, leading "ye", x -> ks, final -iy/-ij/-y, EQUAL folded tokens only (no prefix / initial), pre-game name finding only, rows `name_rule: "translit_1023"`; basketball never folds. No measurement | hockey 7,271 stored names: 0 new agreements between two ids (basketball 20, e.g. Braeden / Braden Smith - not applied); hockey settled lines name path 6,220 vs 6,205 as the box, 0 more wrong players. `tests/sofa/test_audit1023_p8_cs2_names.py`, `test_audit1023_p8_hockey_translit.py`, `test_audit1023_wiring_cs2_identity.py` (Privateer - Inner Circle Prospects pinned only under the rule) |
| `PLAYER_BOTH_SIDES_LISTED_FROM_UTC` (P9) | A hockey / basketball game seen on one team's `last` page only is written for the other team from its stored payload under its own list kind `last_side` (`sport_history.OPPONENT_KIND`, `list_both_sides`; offline, idempotent; `refresh_sport_history.py` after every refresh, `--both-sides-only` alone). Nothing reading `last` sees it; the player model (SHADOW's pregame number by the game's day and snapshot clock, SHADOW_SETTLE's settle number by the game's day) reads `sport_history.listing_kinds` -> `("last", "last_side")`, one row a game (`listed_rows`); rows `player_lists_rule: "both_sides"`. `fit_player_model.py` still reads `last` only. No measurement (operator) | live repair 2026-10-23 ~15:20Z (main session, `refresh_sport_history.py --both-sides-only`): 42,892 `last_side` rows; games of the last 400 days hockey 1,241 / basketball 7,273; Vancouver @ Florida 16546356 now in 3692's list (`scripts/sofa/measure_audit1023_p9_both_sides.py`). Effect on p / prints not measured. `tests/sofa/test_audit1023_p9_both_sides.py`, `test_audit1023_wiring_both_sides.py`, `test_audit1023_wiring_p9_players.py` |
| `CS2_SERIES_ONLY_MODEL_P_FROM_UTC` (P12 / B12) | `settle_cs2.settle_one`'s series-only path calls `attach_model` (error -> `model_error`, grade kept), read by the SETTLE run's own day and clock (model_p feeds only the next morning's line evidence, never a built coupon); earlier series once through `settle_cs2.py --attach-series-only-model --sweep-from 2026-09-28 --sweep-to <D-1>` (offline, DB read-only, SETTLED `series_only` records, rows without `model_p` only, idempotent, refuses `SWITCH_OFF`) - run on the 10-24 morning before `refresh_line_evidence.py`. A settle writing meanwhile keeps the attached `model_p` (`settle_cs2.keep_attached_models`, re-read under the file lock; review R1 F3). No measurement | dry run on copies (clock 10-24 06:00Z): 116 series, 392 W/L lines, 346 get `model_p` (match_winner 194, team_maps 48, maps_handicap 40, exact_maps 36, maps_total 28), 46 without (unrated pairs; days <= 10-23 read the old estimator), 0 errors. `tests/sofa/test_audit1023_p12_cs2_series_only_model.py` |
| `VB_GOLDEN_SET_FROM_UTC` (P13, model side) | `score_model.parse_event(golden_set=True)`: a volleyball match followed by a golden set (Sofascore AET / AGS) enters the score-model history and sample games on its own sets (complete match to 3, sets equal `current`), via `sport_confidence.parse_history` / `TeamGames.build(golden_set)` from `run_sport_confidence._shadow_model`; fits and `settled_shadow_rows` stay off until a refit. The settlement side is a correctness fix live 2026-10-23 without a switch (`shadow.GOLDEN_SET_DESCRIPTIONS`: FINISHED, winner from the sets, never `winnerCode`; the golden set in `overtime` counts in nothing - Regulamin 5.D.3.a) | cache 90 AET / AGS games: 89 parse (15670573 refused, sets 3-0 vs `current` 3-1); `winnerCode` names the tie's winner on 28 of 90 (12193496: sets 3-1, winnerCode 2); 0 settled records on such a match, nothing to re-settle (`scripts/sofa/measure_audit1023_p13_golden_set.py`); history +89 games, the latest 2026-05-01 (no effect on 10-23's p). `tests/sofa/test_audit1023_p13_golden_set.py`, `test_audit1023_wiring_score_history.py` |
| `TENNIS_RATING_SCORE_WINNER_FROM_UTC` (P14 / B14) | `tennis_rating.parse_event(score_winner=True)` / `load_history(score_winner=)`: an "Ended" match with no `winnerCode` takes its winner from a complete set score (`winner_from_sets`; Retired / Walkover / Defaulted never, winnerCode 3 never), and a type-0 side that is not a team (not national, no "/", no subTeams) is a player; a match is a women's when either side says "F" (review R2 #5). No measurement required; the offline count (`scripts/sofa/measure_audit1023_p14_tennis_rating.py`) and SHEET's wiring (`load_tennis_rating` by the built day and clock) are done: SHEET `run_sheet.load_tennis_rating` reads it by the built day and clock (rating rebuilt per run, no cross-day cache); history 261,184 -> 261,357 matches (+173, 0 lost); 10-23: the same 184 of 187 fixtures rated, largest home-win move 0.018 (one > 0.01). Tennis SHEET rows carry no marker for it. Installed tennis curves fitted on a replay without it; a later refit replays it | 17362029 (ITF M15 Ithaca, 6-0 6-1, winnerCode null) enters the rating only under the switch; `tests/sofa/test_audit1023_p14_tennis_rating.py` |

Wiring smoke (offline, 10-23 inputs copied, DB copy, P7 / P8 / P13 flipped on
10-23 at clocks 08:51Z and 14:00Z): 0 legs and 0 p changed in every sport
(hockey 513 / basketball 58 / volleyball 0 / CS2 6 legs at 08:51Z) - no unrated
CS2 pair among that day's open identified series.

### Confidence review 2026-10-27 (2026-10-28 00:00Z; operator 2026-10-27: fix every defect, refit what is needed, standing go of 10-15; ledger group "od 10-28")

Literature review of every sport's confidence path, three passes each; report
`docs/sofa/history/PRZEGLAD_PEWNOSCI_2026-10-27.md`. On from 10-28 00:00Z:
- `JOINT_FILLED_SIDE_CHAIN` (R1, `bet.sofa.centre_chain`): a football joint's side with no quoted ladder gets the centre chain its marginal row gets (opponent correction, venue prior, GAME_STATE, stretches, referee, season phase) - the chain the joint curves' replay already applied. Our settled days 10-21..10-26, 4,102 filled-side rows / 1,370 matches: log loss -0.0000 [-0.0025, +0.0025] - neutral, a consistency fix; rows carry `JOINT_SIDE_CHAIN`.
- `TENNIS_SET_HANDICAP_NEIGHBOURS` (R2, `tennis_rating.read_set_handicap`): per-set games handicap from the rating neighbours' own set scores, not an independent (rho 0) joint (which put 0.256 on a level set margin, real 0.0002). History 442,470 rows / 14,792 matches log loss 0.5509 -> 0.4863 (+0.0646 [+0.0613, +0.0680]); settled Superbet lines 10-14..10-26 5,260 / 399 matches 0.6657 -> 0.6215 (+0.0442 [+0.0215, +0.0668]). No curve key exists; line evidence reads them. Rows carry `SET_HANDICAP_NEIGHBOURS`.
- Basketball and CS2 curves with a pool-adjacent-violators pass only (no refit; `sport_confidence.monotone_curve`), `config/sofa_sport_confidence_calibration.next.2026-10-28.json`: Superbet lines log loss basketball -0.00012 [-0.00017, -0.00007], CS2 -0.00005 [-0.00009, -0.00001]; hockey / volleyball byte for byte the 10-24 curves.
E2E: SHEET / CONFIDENCE / SPORT_CONFIDENCE / COUPON_ASSEMBLY of a scratch copy of 10-27 with the switches moved to 10-27 - all OK; vs a switches-off control only rows marked R1 (326, mean dp +0.0003) and R2 (1,012, mean dp +0.0008, p5..p95 -0.35..+0.35) move.

### Results awarded at the table out (2026-10-30 00:00Z; verification of 2026-10-29, correctness; ledger group "od 10-30")

`AWARDED_EXCLUDED` (`comparability.is_awarded_event` = Sofascore `isAwarded`
true): a forfeit / walkover after a withdrawal - status 100 "Ended", an
unplayed 3-0 / 0-0, no periods, no statistics - leaves the football samples
(`samples.admit` and `peer_history`, gap EVENT_NOT_FINISHED "awarded") and the
football history SHEET replays (`FootballResult.awarded`,
`football_rating.without_awarded`: rating, referee, incident rates). Case:
Maardu Linnameeskond withdrew from the Esiliiga; 15514355 / 15514366 stood as
0-0 in Tallinna Kalev's and Nomme Kalju U21's goal samples (Kalev's mean 3.20
instead of 3.56). 6,065 such football events in the cached listings on 10-29
(most 3-0 / 0-3). No measurement (a correctness fix); a switch because it moves
samples and centres. SETTLE refused the flag already (`settle.is_settleable`);
the measured sports' score model never read them (no periods; tested); tennis
reads Walkover as not completed. No SHEET marker (built after 00:00Z). The
installed football curves were fitted with them in; the replay carries the
rule (`calibrate_from_cache --awarded-excluded`: load_cache drops an
awarded result of any sport before one listing per match, as SAMPLES' admit
before finish_history; the rating history, a player's history, the team and
player targets) and every football fit takes the same flag and records it
as `fitted_from.awarded_excluded` (goals / count / closeness / player
stretch, game state, joint curves, rating weight, season phase, count
dispersion, 1X2 / DNB, double chance, incident sets; score-market curves copy
their rows' rule; a cache or `--regate` of the other rule is refused).
`prepare_refit install` refuses a replay without it while the switch is on
(`REPLAYABLE_SWITCHES`) and warns on a replayed fitted file whose
`fitted_from.awarded_excluded` is not true (`AWARDED_FITTED_CONFIGS`: today
every one - each needs its own fit and go). No refit for it alone (2026-10-29,
`scripts/sofa/measure_awarded_scale.py`, DB copy, 2025-10-01..10-28): 30,511
of 427,264 matches (7.1%) hold an awarded result in a side's last 10; the
rating's goals_for one step ahead without them +0.00011 [+0.00003, +0.00019]
Poisson log-loss per side (345,861 matches; touched +0.00074 [-0.00015,
+0.00164]) - no better, see (e). The dossier's `team_games` keeps one
listing per match (`samples.one_listing_per_match`; Prat - Sant Rafel listed
twice, 17136469 / 17336477) - display, live at once - and, by the same
switch on the match's day, marks an awarded game `awarded` in `last_games`
and leaves it out of the form summary, `style`, `style.matchup` (what a
`RYNEK:` WATCH is checked against), the league rate, the h2h metrics and
`joint_history`; the rebuilt table keeps its points (dossier schema 3
unchanged; E2E 10-29: Kalev's 2nd-half goals matchup 8/9 -> 9/10).

### Line evidence offset by d = curve - 1/odds (2026-10-30 08:45Z into the built day; operator's go 2026-10-30 "od dzisiaj"; ledger group "10-30 mieszany", then "od 10-31")

`PRICE_GAP_OFFSET` (`LineEvidence.gap_offset`, football / tennis / hockey,
`epochs.PRICE_GAP_OFFSET_SPORTS`): a leg's line-evidence offset is read by
its d = curve - 1/odds bucket (`line_evidence.PRICE_GAP_EDGES` -0.05 / 0 /
0.03 / 0.06) - the key's mean gap on its printable lines (curve >= 0.70) in
that bucket, shrunk toward the sport's (every key pooled) with
`PRICE_GAP_SHRINK_K` 200 lines, never above 0; the price-band cap
unchanged; source tag `sbd<bucket>`. Basketball / volleyball / CS2 and a leg
with no price keep the key's one offset; an evidence file without
`sport_printable_by_gap` too. Why: the key offset was measured over every
printable line, but x >= 0.90 prints mostly d >= -0.05, where the lines
realise below the curve (football 10-05..10-29: +3.0 / -1.4 / -4.9 / -8.2 /
-15.3 pp by bucket); printed goals_for OVER 10-13..10-29 -6.2 pp [-8.9,
-3.5] against the curve, its unprinted lines +0.4. Measured 2026-10-30 out
of sample (`fit_line_evidence`'s own rows, fitted on train, simulated print
gates, game bootstrap paired vs the key offset; train < 10-22 / test
10-22..10-29): printed realised - confidence football +1.31 pp [+1.19,
+1.45], tennis +0.97 [+0.43, +1.51], hockey +1.99 [+1.24, +2.75]; Brier on
every printable test line lower (-1.0e-3 / -1.4e-3 / -1.7e-3); split
< 10-18 alike; ROI unchanged on every sport (football -0.04 pp [-0.22,
+0.13]) - a calibration fix, not an edge. Gate-population offset (one
number on x >= 0.90 lines) no better; cap conf <= 1/odds + k ~85% of the
gain. Basketball too thin (68-259 printed legs), volleyball lost ROI in one
split (-2.95 pp [-5.86, -0.12]), CS2 not measurable. Report
`docs/sofa/history/OFFSET_WG_ODLEGLOSCI_OD_CENY_2026-10-30.md`.

### Rating vs market disagreement annotation (2026-11-04 00:00Z into the built day; operator 2026-11-04 "wdróż od dzisiaj"; display only, no ledger epoch group)

| constant | from | what | evidence |
|---|---|---|---|
| `TENNIS_TOTALS_FLOOR_FROM_UTC` | 11-05 17:05 (operator 11-05: "as good as the price, margin accepted"; moved into the built day by the operator - 11-05 mixed) | tennis `games_total` / `sets_total` pass the floor at `TENNIS_TOTALS_FLOOR` 0.60 (`epochs.leg_floor`); leg carries `floor_rule` (C2 reads it only where the switch admits it), never joins a builder; every other gate unchanged incl. CATCH_ALL_BUCKET and shape gates. Hold-out 10-21..11-04 R1: 2,393 legs / 1,566 matches, realised - confidence +0.8 pp [-1.3, +2.8], - de-vigged price +2.6 [+0.5, +4.6], ROI -4.6% [-7.7, -1.6]; games OVER 0.65-0.70 over-promised -6.5 pp (150). E2E on 11-05 copy at 09:50Z: +37 legs, 0 other legs changed, 0 C2 | `docs/sofa/evidence/tennis_totals_floor_2026-11-05.md`, `tests/sofa/test_tennis_totals_floor.py` |
| `TENNIS_POINT_MODEL_FROM_UTC` | 11-06 00:00 (operator 11-05: "włącz i zweryfikuj e2e głęboko") | tennis rows of `epochs.TENNIS_POINT_MODEL_MARKETS` (20 keys: `games_set1/2_total`; `aces` / `double_faults` / `serve_points` x match / set1 / set2 x `_for` / `_total`) priced by `bet.sofa.tennis_point_model` through `bet.sofa.tennis_point_sheet` (as of the start, 4,000 sims seeded by event id; bo5 / no ids NOT_RATED); marker `tennis_point_model_rule` (rebuild_plan re-runs SHEET); curves only from `config/sofa_tennis_point_curves.json` (`bet.sofa.tennis_point_curves`, overlaid after the live-only strip, keys in `no_pool_keys`), fitted by `fit_tennis_point_curves.py` on the walk-forward 2026-01-01..10-20 (33,216 serve-stat + 20,000 games-only matches, 5.77 M half-line rows); line evidence of these keys refitted from the model's p (backfill `data/line_evidence/tennis_point_model_p.json.gz`, 125,737 rows 09-18..11-05), pools unchanged. Measurement hold-out 10-20..11-04 vs current SHEET: per-set games Brier -0.0021, aces -0.0397, DF -0.0211, serve points -0.0446, serve per set -0.0323 (CI exclude 0); vs price undecided. Wired-chain replay (same hold-out, p -> curves -> line evidence -> gates; p agrees with the measurement: mean |diff| 0.0014, 91% within 0.005): printed 7,009 legs / 1,778 matches, confidence 0.802, realised 0.807 [0.798, 0.818], realised - confidence +0.6 pp [-0.4, +1.6], ROI -5.0% [-6.2, -3.8]; per-set games 6,840 legs +0.7 pp [-0.3, +1.8], ROI -4.9%; serve families 169 legs / 36 matches -3.9 pp [-11.1, +3.1], ROI -10.8% [-19.4, -2.4] (line evidence keeps few). Real coupons of the window printed 2,075 per-set games legs: ~3.3x more. games_total / games_won_for not better: out of scope. E2E on the 11-05 copy at 09:50Z (on vs off, same code): singles +8 / -10, 96 in-scope confidences moved (none locked), +1 tennis builder; every other leg identical apart from position numbers and peer annotations pointing at an in-scope peer; audit findings identical on / off | `docs/sofa/evidence/tennis_point_model_2026-11-05.md`, `tests/sofa/test_tennis_point_wiring.py` |
| `RATING_MARKET_GAP_FROM_UTC` | 11-04 00:00 | `rating_market_gap` annotation (`RATING_BELOW_MARKET_MARGIN`, `bet.sofa.rating_market_gap`, written by CONFIDENCE, carried to `11_coupon.json`, sentence on PDF / HTML / md, read_set leg field): a football leg dependent on the favourite's strength (favourite's `goals_for` UNDER, underdog's `goals_for` OVER, underdog's result - 1X2 underdog or X, DC underdog+X, DNB underdog, `result_handicap` underdog +L - and `result_or_under` underdog / X, `dc_and_under` 1X when home is the underdog; full match only) where D = market's goal margin for its favourite - our rating's for that side >= 1.0 | `docs/sofa/evidence/rating_vs_market_disagreement_2026-11-04.md` |

Ours = the pure rating centres from SHEET's notes (goals_total
`FOOTBALL_RATING` note, else both goals_for notes, else a result note's "pure
rating centres"); market = two independent NB goal counts (r =
`FOOTBALL_RESULT_NB_R`, `sofa_football_result.json`) least-squares on a
0.05..5.0 / 0.025 grid to the devigged 1X2 1 / 2, DC 12, both team-total and
the match-total ladders of 04_offer; a match needs 1X2 1 + 2 or both team
totals, else no entry. Measured (days 09-24..11-03, printed from 10-05, match
bootstrap), printed dependent legs, D >= 1.0 minus D -0.5..0.5: vs price dev
(<= 10-24) -6.1 pp [-11.7, -0.3], hold-out (>= 10-25) +1.8 [-4.3, +7.5]; vs
confidence dev -12.9 [-18.8, -6.9], hold-out -3.4 [-9.3, +2.6], all days -8.6
[-13.0, -4.7] on 963 legs / 360 matches; ROI -3.6 pp [-9.3, +1.8]. Realised
about at the price, below the confidence - the same mechanism as `price_gap`
(D carries about the same; any excess within noise). Market-side legs
(favourite OVER / wins) realised +16.1 pp above their confidence at D >= 1
(whole ladder) and are not flagged. Annotation only: nothing added, removed,
re-ranked; no confidence moves; not in `confidence.read_value`; never a read /
veto ground on its own. Pre-registered: `T-RATING-MARKET-GAP-flag`.

### Lesser-loss mark (2026-11-11 14:55Z - moved by the operator from 11-12 00:00Z, `LESSER_LOSS_MARK_FROM_UTC`; operator 2026-11-11)

`bet.sofa.lesser_loss`, computed in COUPON from the leg's own fields: a
printed single with overround < 0.086, confidence - 1/odds >= -0.047 and
sample_size >= 20 carries `lesser_loss` (tier "pewna" at confidence >= 0.85,
else "mniej_zla"); one-sided legs never. Ten leg fields cut into quintiles on
10-30..11-04 (dev), read on 11-05..11-10 (hold-out), printed singles graded
in 13_results.json, before the 12% tax, match bootstrap: marked dev -3.2%
[-5.9, -0.4], hold-out -1.7% [-4.6, +1.0] vs -5.4% / -5.1% for every leg;
"pewna" dev +0.6% [-3.2, +4.2] 90.1% won, hold-out +0.6% [-3.1, +3.9] 90.4%
won (the 0.85 edge chosen after both halves were seen). Not separating at
one price: star, price_gap, rating_market_gap, odds, line_offset, model or
own sample minus price. After the tax every marked tier loses ~11-14% (every leg ~-16.5%).
Annotation only: nothing added, removed, re-ranked; no confidence moves; no
ledger group. `docs/sofa/evidence/mniej_zle_nogi_2026-11-11.md`;
pre-registered `T-LESSER-LOSS-flag` (`scripts/sofa/measure_lesser_loss.py`).

### Statistics-market section (2026-11-30 00:00Z, `STAT_SECTION_FROM_UTC`; operator 2026-11-29 "ZRÓB WSZYSTKO"; display only, no ledger group) - OFF from 2026-12-12 00:00Z (`STAT_SECTION_UNTIL_UTC`)

`bet.sofa.stat_section`: football cards / corners / shots / fouls (no player
props, no goals) at 1.60-2.60 with p_central - 1/odds > 0.05, recorded by
COUPON_ASSEMBLY in `stat_section.json` with a control (p <= 1/odds), shown on
the KUPON html tab with matchup / referee / h2h / style / reads. Measured on
settled rows 09-18..11-28 (`measure_stat_section.py history`, match
bootstrap): section -3.2% [-5.1, -1.3] before the tax (-14.8% after), control
-11.0%; section minus control (hit - 1/odds) +3.95 pp [+2.8, +5.2], hold-out
>= 11-10 +2.9 [+0.5, +5.7]; families: cards -2.3, corners -5.7 [-8.3, -3.0],
shots -1.6, fouls +1.5 (all intervals cross 0 but corners). The statistics
rank within the price, they do not beat it. A 24-cell grid (gap 0.05-0.15 x
no corners x sample >= 0/10/20) found no cell above 0 in both halves; player
props in the band -26%. `T-STAT-SECTION-FORWARD` (first 150 section matches):
stays only if section - control > 0 AND ROI after tax > 0 - withdrawal
expected. `docs/sofa/evidence/sekcja_statystyczna_prereg_2026-11-29.md`.
**Judged 2026-12-11: NOT_PASSED** - 150 matches / 972 legs, section minus
control +0.52 pp [-5.3, +5.99], section ROI -9.26% [-18.94, +1.76] before the
tax, -20.15% after. Withdrawn per its stop criterion (operator 2026-12-11 "TAK!
RÓB WSZYSTKO!"): `STAT_SECTION_UNTIL_UTC` 2026-12-12 00:00Z, by the day and the
build clock; 11-30..12-11 keep the section on a rebuild.

### Group stakes flags, national football + tennis Finals (2026-11-19 00:00Z, `STAKES_GROUPS_FROM_UTC`; operator 2026-11-18; display only, no ledger group)

`bet.sofa.stakes_groups`, computed in COUPON (build_coupon, read-only DB, no
request), joined to the leg's `stakes` beside `STAKES_SIX_POINTER` / `TOP4`;
shown on PDF / HTML / md, carried in the read set and the dossier
(`stakes` block). National group games (Nations League, EURO / WC UEFA / CAF
/ CONMEBOL qualifiers, AFCON qualifiers, CONCACAF Nations League; section
4.2 boundaries) carry each side's `STAKES_NATIONAL_MUST_WIN` (NEED_POINT
pooled) / `ALIVE` / `SECURED` / `DEAD` ("; tb" = depends on the tiebreak) by
`bet.sofa.stakes_state` - the frozen module of
`docs/sofa/evidence/stakes_prereg_football_2026-11-18.md` (sha 99e81fe7)
carried unchanged (parity test) - on the group's table rebuilt from the
sides' cached listings walked through the group. No flag: AMBIGUOUS, women,
knockout rounds, a group with > 25% meetings inferred, or `STALE` (a group game
started before this kickoff and not finished in the cache). Check
(cached, before round 6 of UNL 2026/27): Wales DEAD, Norway MUST_WIN (tb),
Denmark MUST_WIN, Portugal ALIVE, Austria / Sweden / Bosnia SECURED, Poland
ALIVE - as `sanity_unl.txt`. Tennis: `RR_DECIDED_SIDE` only (singles Finals
group, side 2-0 / 0-2 after two finished group matches; WTA Finals 11-12 /
11-13 replayed: Kostyuk 0-2, Noskova 2-0, Andreeva 2-0, Muchova 0-2). Left
out as not derivable at build time (prereg cs2_tennis section 5's doubts):
every CS2 flag (`cs2_series` and the esports listing hold finished series
only, fetched the next morning - no same-day Swiss / GSL record, no bracket,
no `roundInfo`), tennis `TIE_DEAD_RUBBER` / `TIE_CLINCHER` (no tie id, the
rubber count not in the data, same-day rubbers unsettled at build). No
correction, never a gate, not in `read_value`, no ledger group, no exam (D1).

### Analyst stability label (2026-11-16 17:00Z, `STABILITY_LABEL_FROM_UTC`; operator 2026-11-16; display only, no ledger group)

Every read (`contracts.LegRead`) merged from the clock carries `stability`
STABILNA / CHWIEJNA / BRAK_PODSTAW + `stability_reason` (required by
`report_check.stability_findings`, refused by merge_reads otherwise; a
report of an earlier day keeps its rules). Shown on PDF / HTML / /kupon md,
split in the ledger (`by_stability`) and 7i. Removes nothing. Measured
first (pre-registered, `docs/sofa/evidence/chwiejna_noga_2026-11-16.md`):
blind Sonnet classification of 11,391 archived (section, leg) pairs
10-26..11-15 by the same definition; KEEP pairs, CHWIEJNA - STABILNA
(hit - 1/odds) hold-out 11-06..11-15 **+0.3 pp [-3.0, +3.8]** (1,935 vs
1,762), dev -1.3 [-3.5, +1.1], band-stratified +0.3 [-3.6, +3.8] -
**NOT_PASSED**. Shaky legs sit at longer prices (1/odds 0.80 vs 0.84) and
realise at their price like the stable ones; read-removed legs labelled
shaky realised +2.1 pp above price. Caveat: the classifier judged by
section with per-family rules, not leg by leg. Forward:
`T-STABILITY-LABEL-FORWARD` (from 11-17, the analyst's own label, 300
CHWIEJNA pairs). `STABILITY_REMOVAL_FROM_UTC` = None (see (b)).

### Basketball period curves on market-positioned lines (2026-11-06 00:00Z; operator's install go 2026-11-05; ledger groups "11-06 mieszany", then "od 11-07" - the group "od 11-06" holds no day)

| constant | from | what | evidence |
|---|---|---|---|
| `BB_PERIOD_MARKET_LINES_FROM_UTC` | 11-06 00:00 (a fit switch: what prints changes only through the staged curve file of 11-06) | a basketball fit for a day it is on (`fit_sport_confidence.py`, `--bb-period-market-lines auto/on/off`) scores the period families - h1 / h2 / quarter total, handicap and team totals (`sport_confidence.PERIOD_MARKET_LINE_MARKETS`, 12 market ids) - on lines placed where the market stood (`period_position_lines`: the historical game's Sofascore total T and home spread H from the A7 cache, median when several, divided by the period count - half 2, quarter 4, every quarter alike - team totals at (T -+ H) / 2, each +-0 / 1 / 2 points around the half-point line, `PERIOD_LINE_OFFSETS`; the grid is chosen, not fitted) instead of the model's own quantiles (`LINE_QUANTILES`); p stays the score model's; games without A7 lines give no period row. Off = byte-identical rows. Installed as 15 period keys of `config/sofa_sport_confidence_calibration.next.2026-11-06.json` (every other byte = `.next.2026-10-28`) | cause (subagent study, `data/refit_2026-11-05_replay/drifts/`): Superbet posts period lines at 0.251 x T (quarter) / 0.499 x T (half), spreads ~H / 4, H / 2; a high p at such a line mostly meant disagreeing with the market's centre (history at market-placed lines: raw p >= 0.70 -13.3 pp [-16.6, -9.7]). Settled Superbet lines 10-18..11-04, installed vs staged: >= 0.70 -14.1 [-17.6, -10.6] pp (n 3,632) -> -0.0 [-3.4, +3.6] (n 1,046); 0.60-0.70 -8.8 -> -5.3 [-7.2, -3.4]; log loss on rows >= 0.60 -0.0206 [-0.0250, -0.0159]; every period family lower with the interval off zero, none over-promising more; the same refit on synthetic lines +0.0005 (the lines, not the window); history (fit < 06-01, scored >= 06-01 at market lines) -0.0011 [-0.0041, +0.0019]. Most period legs stop printing. `docs/sofa/evidence/refit_replay_2026-11-05.md` section 5; `tests/sofa/test_bb_period_market_lines.py` |

### Football season table per family (2026-11-07 00:00Z, moved by the operator from 11-09 - "as early as possible", never into 11-06; `FOOTBALL_FORM_TABLE`, `form_table_v2_per_family`; coordinator 11-06; ledger group "od 11-07")

| what | from | rule | evidence |
|---|---|---|---|
| `epochs.FOOTBALL_FORM_TABLE_FROM_UTC` 2026-11-07 00:00Z, `FOOTBALL_FORM_TABLE_FAMILIES` (35 `market|DIR`) | 11-07 00:00Z | SHEET replays two football books - without and with the goals form step x1.25 + season table (w 0.341) - and prices every football fixture on both (`run_sheet.merge_form_table_rows`); a row of a listed family takes the table run's row, every other row the no-table run's (the table reaches cards / shots totals / game state through `FootballForecast.supremacy`, so an unlisted family reads the whole no-table chain); row field `form_table_p` "table" / "no_table", marker `form_table_rule`. Families: both_over_corners / both_over_shots_on_target UNDER, fouls (1h_for UNDER, 1h_total OVER / UNDER, 2h_total OVER, for OVER, total UNDER), every goal_kicks half (8), goal_kicks_for / goal_kicks_total UNDER, goals_2h_for OVER / UNDER, handicap_cards_points OVER, offsides_1h_for UNDER, offsides_1h_total / 2h_total OVER, shots_2h_total OVER, shots_on_target_2h_total UNDER, shots_on_target_total OVER, tackles_for OVER, tackles_total UNDER, throw_ins 1h (4) and 2h_for OVER / UNDER. Curves: `config/sofa_confidence_calibration.next.2026-11-07.json` (the 11-06 17:30Z file + candA full refit of fouls_1h_total / goal_kicks_for / goals_2h_for / tackles_total UNDER). Replay: `calibrate_from_cache --form-table-per-family` (two books); `prepare_refit` requires it while on (`--form-table` alone = every row on the table, a measurement arm) | frozen rule (report section 12, written before the halves): selected on 10-18..10-26, confirmed on 10-27..11-04 (log loss not worse on Superbet and history, no drift >= 0.70 worse by > 1 pp pooled / per group / history, n >= 50 Superbet or 300 history); full gate per-family sheet vs the 11-07 file, same rows, hold-out curves: log loss Superbet -1.8e-4 [-2.8, -0.7] (n 284,340), history -1.0e-4 [-1.3, -0.7] (n 2,729,009), 0 families worse. Curve/p mismatch (log loss better, drift worse - cards_points_for UNDER, goals_for / goals_1h_for OVER, most_* ...) left off the table; their refit on table p is a later item. E2E copy of 11-04 (SHEET both arms on the DB copy): 30,031 no-table football rows identical, 1,126 table rows (810 moved); CONFIDENCE singles 2,105 -> 2,104, 7 confidences moved, all table families. `docs/sofa/evidence/refit_replay_2026-11-05.md` section 12; `tests/sofa/test_football_form_table_per_family.py` |

### Football / tennis replay refit with the live rules (2026-11-06 17:30Z, moved by the operator from 11-07 00:00Z: "WŁĄCZ JAK NAJWIĘCEJ RZECZY OD DZISIAJ"; staged `.next.json`; coordinator 11-06 "rules-only"; ledger groups "11-06 mieszany", "od 11-07")

| constant / file | from | what | evidence |
|---|---|---|---|
| `config/sofa_confidence_calibration.next.json` (`effective_from` 2026-11-06T17:30:00Z, moved by the operator from 2026-11-07T00:00:00Z; `confidence.calibration_path_for`) | 11-06 17:30Z (11-06 built before 17:30Z reads the installed file, after it the staged one: a mixed day) | the installed file byte for byte except `staged_change.refitted_keys` (51 paths): 16 families / 25 curve keys from the 2026-11-05 replay refit that carries the live rules the 10-17 curves lacked (`--referee --player-share --tennis-score-winner --sample-conflict-cut`, plus `--closeness-stretch --player-coverage --awarded-excluded`) - football cards_points_total / cards_points_for / both_over_cards_points UNDER, goals_total UNDER, goals_2h_total OVER / UNDER, corners_2h_total OVER, saves_for OVER, corners_for OVER / UNDER, goals_2h_for / goals_1h_for UNDER, goals_for OVER, shots_on_target_for OVER, shots_on_target_total UNDER, tennis handicap_games OVER (`by_market_direction` + `by_market_direction_line`); plus 13 score-market slices of the 11-05 score refit (`dc_and_under@1X@5.5`, `result_handicap@1@2.5`, `@2@3.5`, `result_or_over@X@2.5`, `result_or_under@1@4.5`, `@1@5.5`, `@2@4.5`, `@2@5.5`, `@X@5.5`, `women:btts_or_over@-@2.5`, `women:result_or_over@1@0.5`, `@2@0.5`, `@2@1.5`); nothing pooled, no `by_market`, no thin cap, no live-only strip; no 1X2, no form table (`FOOTBALL_FORM_TABLE_FROM_UTC` stays None) | frozen per-family verdict (report section 3): (a) history hold-out (cut 10-18) log loss upper CI <= +0.5e-4, point <= 0, >= 0.70 not worse by > 1 pp; (b) settled Superbet lines 10-18..11-04 per ledger group, sum n x abs(drift) shrinks, no group (n >= 50) over-promising > 1 pp more: 17 of 160 passed, tennis games_won_for OVER dropped after composing (102.3 -> 102.5); football sum n x abs(drift) 3,626 -> 3,604; cards UNDER 0.5-1 pp nearer zero per group, the rest < 0.5 pp - a calibration fix, not an edge. Score slices: the score refit's frozen rule (13 "instaluj"). E2E copy of 11-04 (07:00Z): 11-06 reads the installed file at any clock, 11-07 the staged one; 2,844 confidences move, all on refitted keys, 0 elsewhere; legs 2,003 -> 1,998 (-7 / +2). `docs/sofa/evidence/refit_replay_2026-11-05.md` sections 7, 9, 10; `tests/sofa/test_staged_calibration_complete.py` |

### Football minute-by-minute simulator (2026-11-06 17:30Z, moved by the operator from 11-07 00:00Z: "WŁĄCZ JAK NAJWIĘCEJ RZECZY OD DZISIAJ"; operator 2026-11-06 "TEN SYMULATOR MUSI BYĆ JUŻ DZISIAJ"; ledger groups "11-06 mieszany", then "od 11-07", shared with the staged refit)

| constant | from | what | evidence |
|---|---|---|---|
| `FOOTBALL_SIM_FROM_UTC` | 11-06 17:30 (moved by the operator into the built day; 11-06 mixed; a rebuild after it re-reads OFFER - `rebuild_plan` `offer_has_sim` - and re-runs SHEET) | football path markets SHEET never priced - `epochs.FOOTBALL_SIM_MARKETS` (`htft`, `result_1h`, `result_2h`, `higher_scoring_half`, `team_scores_both_halves`, `btts_halves`, `btts_any_half`, `first_goal_1h`, `half_goals_combo` lines 0.5-3.5; `bet.sofa.football_sim_markets`): OFFER maps them (`classify_odd(..., football_sim=True)`, exact names from a real payload); SETTLE / regrade grade them (`run_settle._settle_sim_market`: 90 min + stoppage, `period1`, the 1H first goal from the incidents' running score only when both sides scored in the 1H; contradictions refused: INTERNAL_INCONSISTENT, NO_REGULATION_SCORE, NO_HALF_TIME_SCORE, HALF_ABOVE_MATCH, HALF_TIME_DISAGREES, FIRST_GOAL_UNREADABLE); SHEET prices them with `bet.sofa.football_sim` (`football_sim_sheet.SimPricer`: 4,000 sims seeded by event id on the pure rating goal / card centres, params `config/sofa_football_sim_params.json`; rating-only rows, never in a builder; marker `football_sim_rule`, rebuild_plan re-runs SHEET; note `FOOTBALL_SIM`, `UNFITTED_CONSTANTS: RATING_UNFITTED`); curves only from `config/sofa_football_sim_curves.json` (`bet.sofa.football_sim_curves`, overlaid after the tennis point curves, keys in `no_pool_keys`), fitted by `fit_football_sim_curves.py` on the walk-forward 2026-06-01..10-20 (40,025 matches, 2.68 M rows, class `women`); line evidence of these keys from the backfill `data/line_evidence/football_sim_lines.jsonl.gz` (236,954 graded Superbet lines 10-14..11-05, 8,523 matches) plus their own settled rows from 11-07, pools unchanged. Minute bands and exact half scores not wired (not reliably settleable / incomplete list). Only `team_scores_both_halves|UNDER` (from p 0.70) and `half_goals_combo|OVER` (from p 0.75) reach lo95 0.70; the other 7 never print (best: `btts_any_half` UNDER 0.671, `result_2h` 0.670). Frozen hold-out 10-20..11-05 (168,194 lines; `measure_football_sim_wiring.py`), verdict variant B = curve + today's installed line evidence + every gate: 2,183 legs / 1,791 matches, confidence 0.790, realised 0.810, realised - confidence +2.0 pp [+0.3, +3.6], ROI -4.2% [-6.3, -2.3], after tax -15.7% - stop rule PASS; `team_scores_both_halves` 2,083 legs +2.1 pp, `half_goals_combo` 100 legs +0.0 pp [-8.5, +8.1]. That run omitted ODDS_TOO_LOW (odds < 1/0.9202); re-run with it: 1,971 legs / 1,628 matches, +1.9 pp [+0.2, +3.6], ROI -4.2% [-6.3, -2.1] - PASS. Curve alone (A, with the gate): 2,974 legs -2.4 pp [-4.0, -0.7] - line evidence carries the calibration. Own line evidence fitted on lines before 10-20 only (out of sample): 2,702 legs +1.0 pp [-0.6, +2.5], ROI -4.6%. No edge over the price. E2E on the 11-05 copy at 17:10Z (on = 3,637 path rungs injected from the day's own unmapped prices via OFFER's classify_odd, vs off; same code; SHEET -> COUPON -> CONFIDENCE -> COUPON_ASSEMBLY -> audits, no crash): SHEET +3,246 rows; singles +22 / -0 (21 `team_scores_both_halves` UNDER, 1 `half_goals_combo`), every other leg identical (0 confidence / price / lock changes), builders 54 / 54 identical, 0 sim legs in builders; audit findings identical apart from the C3 unread note (263 vs 261) | `docs/sofa/evidence/football_sim_wiring_2026-11-06.md`, `docs/sofa/evidence/football_sim_2026-11-06.md`, `tests/sofa/test_football_sim_wiring.py` |
| `FOOTBALL_SIM_FLOOR_FROM_UTC` | 11-06 17:30 (operator 11-06 "TAK!", moved into the built day with FOOTBALL_SIM; needs FOOTBALL_SIM) | `epochs.leg_floor`: a football leg of `FOOTBALL_SIM_FLOOR_KEYS` (`team_scores_both_halves` UNDER, `half_goals_combo` OVER, `btts_any_half` UNDER, `btts_halves` OVER) passes at `FOOTBALL_SIM_FLOOR` 0.60; printed below 0.70 it carries `floor_rule` (C2 audits its own floor), never joins a builder; every other gate unchanged. Frozen rule (written before the numbers): backfilled lines 10-20..11-05, variant B confidence in [0.60, 0.70) after every other gate, per key n >= 100 legs / 50 matches, realised - confidence upper 95% >= 0, realised - de-vigged price upper 95% >= 0. Passed: half_goals_combo 1,351 legs +2.9 pp [+0.4, +5.4], ROI -3.2%; team_scores_both_halves UNDER 897 legs -2.3 pp [-5.5, +0.8] (at the edge), ROI -9.9% [-14.5, -5.6]; btts_any_half UNDER 110 +4.4 pp [-4.7, +12.7]; btts_halves 106 +8.8 pp [+0.2, +17.1]. The other 7 keys: under n_min (section d). E2E on the 11-05 copy (sim on, floor on vs off): singles +63 / -0 (49 half_goals_combo, 11 tsbh UNDER, 2 btts_halves, 1 btts_any_half), every one with floor_rule 0.6, other legs identical, builders identical, C2 clean, audit_coupon identical, PDF rendered | `docs/sofa/evidence/football_sim_floor_2026-11-06.md`, `scripts/sofa/measure_football_sim_floor.py`, `tests/sofa/test_football_sim_floor.py` |

### Volleyball rally model and tennis per-set handicap from the point model (2026-11-06 17:30Z by the build clock, moved by the operator from 11-07 00:00Z; operator 2026-11-06 "install what beats the current estimator, the price need not be beaten"; ledger groups "11-06 mieszany", then "od 11-07")

Verdict rule (operator via coordinator, 11-06, after the frozen hold-outs ran): a family is wired when on the hold-out its Brier or log loss point estimate beats the CURRENT estimator and its >= 0.70 calibration after the curve is not worse than the current chain's by more than 1 pp; worse than the price is reported, never a reason to decline.

| constant | from | what | evidence |
|---|---|---|---|
| `VB_POINT_MODEL_FROM_UTC` | 11-06 17:30 by the build clock (moved by the operator from 11-07 00:00 into the built day, "WŁĄCZ JAK NAJWIĘCEJ RZECZY OD DZISIAJ"; 11-06 mixed) | volleyball lines of `epochs.VB_POINT_MODEL_MARKETS` (745 winner, 1069 points handicap, 230060 points total, 100082 set handicap, 785 exact sets, 744 set winner, 782 set points total, 200896 points parity) priced in SPORT_CONFIDENCE (`DbForecaster._vb_probability`) by `bet.sofa.volleyball_point_model` through `bet.sofa.vb_point_pricer`: team rally strength (logit) as of the start - EKF on the match point share (the side-out chain's stationary share), new team = mean of its competition's rated teams, variance drift; P(win rally | serve) = sigmoid(logit(1 - so) + d), receiving sigmoid(logit(so) + d); side-out so men 0.68 / women 0.60, prior_var 0.06, drift 0.0001/day, home 0.04, form 0.01, set shock 0.02 (tuned on history < 2026-03-01 by exact set-score log-likelihood, -12.157 per match vs -12.435 independent rallies; every constant interior of an extended grid); 4,000 rally-by-rally matches seeded by Sofascore id; no side id = NO_MODEL_P (never the score model). Leg field `vb_point_model_rule`, `forecast_source: vb_point_model`. Kept on the score model: sets total (Brier +0.0016), extra points (+0.0008), team_sets_exact (+0.0010), team_wins_set / set points parity / sets count (no rally curve). Curves: the rally walk-forward 2025-10-01..2026-09-28 (25,051 games, 4.10 M quantile-line rows) in `config/sofa_volleyball_point_curves.json` (16 keys), overlaid by `sport_confidence.with_vb_point_curves` onto the day's calibration by the switch's build clock (`calibration_path_for` is by day; 11-06's `.next.2026-11-06.json` - basketball period curves included - untouched; the staged `.next.2026-11-07.json` carries the same keys, a no-op there; also in `fit_line_evidence` and `verify_legs`). On 11-06 the morning's line evidence for these keys was fitted at the score model's p: a `fit_line_evidence.py --before 2026-11-06` re-run after 17:30Z refits them at the rally p. Line evidence at the rally p: `data/line_evidence/volleyball_point_model_p.json.gz` (41,818 lines 09-29..11-05; the pipeline path reproduces the measurement's p exactly on 41,712 of 41,770), kept by `backfill_vb_point_p.py` (refresh step 1b), read by `fit_line_evidence.sport_rows` (a line without a rally p is skipped) | hold-out 10-20..11-05 once (1,062 matches): Brier model - current points_handicap -0.0048 [-0.0135, +0.0038], points_total -0.0052 [-0.0103, -0.0002], set_handicap -0.0057 [-0.0105, -0.0009], exact_sets -0.0014, set_points_total -0.0069, winner -0.0059, set_winner -0.0033, points parity -0.0007; >= 0.70 after the curve points_handicap -19.7 pp (current -22.6; still over-promising - its failure), set_handicap -0.2 (-3.0), winner +2.8 (+0.5), set_winner +1.8; model - price positive in every family (all +0.0040 [+0.0011, +0.0067]). History 03-01..09-28 (1,116 games): Brier -0.0057 all, every family but parity better. E2E copy 11-05 09:00Z on vs off: volleyball legs 23 -> 40 (+18 / -1, 12 set winner), NO_MODEL_P 55 -> 7, 0 out-of-scope legs changed. `docs/sofa/evidence/volleyball_point_model_2026-11-06.md`, `tests/sofa/test_point_model_wiring_1107.py` |
| `TENNIS_HANDICAP_POINT_MODEL_FROM_UTC` | 11-06 17:30 by the build clock (moved by the operator from 11-07 00:00; 11-06 mixed; needs `TENNIS_POINT_MODEL`) | `handicap_games_won_set1/2` join the point model's SHEET scope (`epochs.tennis_point_markets`; margin from `bet.sofa.tennis_handicap_point`, "X (line)" wins when X's set margin > -line, OVER only, push out of the share) instead of the rating neighbours; marker `tennis_handicap_point_model_rule` (rebuild_plan re-runs SHEET); curves `config/sofa_tennis_handicap_point_curves.json` (walk-forward 2026-01-01..10-20, 53,235 matches, class `tennis_women`), overlaid by `tennis_point_curves.for_day` by the build clock and only when every tennis sheet row carries the marker (`handicap_rows_marked`: a sheet built before 17:30Z keeps the neighbours' curves); line evidence from `data/line_evidence/tennis_handicap_point_model_p.json.gz` (11,646 rows 09-18..11-06, `fit_tennis_point_curves.py --handicap --backfill-out`; history pickle of 11-05 18:00) - 11-06 rows backfill only (settled rows carry no marker) - from 11-07 the rows' own p (`tennis_point_curves._first_whole_day`). Full-match `handicap_games` NOT wired | hold-out 10-20..11-05 once: per-set (2,167 pairs / 586 matches) Brier model - neighbours -0.0114 [-0.0185, -0.0040], log loss -0.0311; >= 0.70 after the curve -1.0 pp [-3.8, +1.8] (neighbours, no curve, -6.7); model - price +0.0030 [-0.0006, +0.0070]. handicap_games (5,809 / 1,688): Brier -0.0040 [-0.0097, +0.0015] but >= 0.70 after the curve -8.0 pp vs the current chain's -6.8 - worse by 1.2 pp: fails the rule. `docs/sofa/evidence/tennis_handicap_point_model_2026-11-06.md` |

### Volleyball "1.Set/Mecz" (`VB_SET1_MATCH`, 2026-11-22 00:00Z; operator 2026-11-20 "wykonaj go w całości", plan D of `docs/sofa/history/PLAN_NOWE_RYNKI_2026-11-20.md`; ledger group "od 11-22")

| constant | from | what | evidence |
|---|---|---|---|
| `VB_SET1_MATCH_FROM_UTC` | 11-22 00:00 by the day and the build clock (`_audit_1023_on`; needs `VB_POINT_MODEL`) | Superbet 230059 "1.Set/Mecz": SHADOW reads the four sides "T1/T1" / "T1/T2" / "T2/T1" / "T2/T2" (set 1's winner / the match's) from the outcome's exact name `"{team}/{team}"` (team names hold "/"; a name matching two sides is not read; a known-form `code` must agree), a complete group of four or nothing (`shadow.SET_MATCH_MARKETS`, kind `set_match`, `cs2` shape "joint"; record field `vb_set1_match_rule`); never in `shadow.MARKETS` / `EXTENDED_MARKETS` (a settled-only family would be fitted from our days by `fit_sport_confidence`); allowed by `sport_confidence.VB_SET1_MATCH_ALLOWED` behind the switch in `_allowed`, `family_of` (verify_legs, audit U3), `settled_shadow_rows`, build_slip. p from the rally model (`vb_point_pricer.in_scope` = union): the indicator on the same 4,000 sims as 745 / 744 (four sides sum to 1). Margin of the 4-way group (~13.8% on the fixture, > 15% MARGIN_TOO_HIGH). Graded on set 1's points and the match's own sets (golden set in nothing); correctness: `cs2.grade_side` / `vpm.win_loss` indicator branch (before it "T1/T1" won = LOSS, lost = VOID). Keys `set1_match` SAME / SPLIT (`side_class`), curves `config/sofa_vb_set1_match_curves.json` overlaid by `with_vb_point_curves` only under the switch (the rally file untouched). Leg fields `vb_point_model_rule` + `vb_set1_match_rule`; no SAME_EVENT_DEDUP identity (the intersection of 745 and 744 set 1); leg_relations DEPENDENT with winner / set winner | fit: rally walk-forward on Sofascore history, curves 2025-10-01..2026-09-28 (27,908 best-of-five games, 111,632 rows, MIN_BUCKET 200; SPLIT one bucket < 0.60, never prints); hold-out 2026-09-29..11-20 once (5,952 games): SAME >= 0.70 realised - confidence +0.41 pp [-1.33, +2.17] (1,877 games; rule >= -3 pp: PASSED), all SAME +0.91 pp, SPLIT +0.43; buckets 0.925-0.95 / >= 0.95 over-promise -4.0 / -4.6 pp (n 115 / 126) - the top end to watch. Vs the price (plan measurement, `docs/sofa/evidence/nowe_rynki_2026-11-20.md` section 2, recorded `unmapped_prices` odds vs history results, 286 matches): Brier model - fair +0.0043 [-0.0006, +0.0093], ROI of gated legs +7.6% [-5.3, +20.0] before / -5.3% after the 12% tax - the favourites' surplus, no edge. No 230059 line was ever graded by SHADOW_SETTLE (they sat in `unmapped_prices` only); line evidence through `backfill_vb_point_p.py` from the first settled lines, until then the curve + the volleyball pooled offset. E2E_MS `scripts/sofa/fit_vb_set1_match_curves.py`, `tests/sofa/test_vb_set1_match.py`, `docs/sofa/evidence/vb_set1_match_2026-11-20.md`; forward `T-VB-SET1-MATCH-calibration` |

### Reads annotate, defects remove (`READ_REMOVALS_ANNOTATE`, 2026-12-02 00:00Z; operator 2026-12-01 "WDROŻYĆ WSZYSTKO"; harness audit; ledger group "od 12-02")

| constant | from | what | evidence |
|---|---|---|---|
| `READ_REMOVALS_ANNOTATE_FROM_UTC` | 12-02 00:00 by the day and the build clock (`_audit_1023_on`) | a WATCH / NO_BET read removes a leg only when its reason rests on a real artifact defect (`veto.defect_sourced`: a `DEFEKT` tag with no rest / form / h2h / table / rating "defect" (`FALSE_DEFECT`) anywhere after it - the one rule `report_check.fact_sourced` also calls, so the merge and the coupon never disagree; 166 of 507 refusing reads tagged DEFEKT 10-13..11-30 pass, the rest rest on FOOTBALL_RATING / FOOTBALL_SCORE_MARKETS / a rating); a veto only as `SAMPLE_UNINFORMATIVE` or a defect. A judgement read (dated web fact, `RYNEK:`, `KRECZ:`) stays on the printed leg as `read_flag` (`WATCHED` / `READ_NO_BET`, the refusal it made before), and a CONTEXT / PRICE / OTHER veto becomes an analyst NO_BET read "WETO <class>: ..." riding on its legs (`veto.split_vetoes`) - a veto is no way around the switch. Applied in `run_confidence.py` (football / tennis), `coupon_sports.apply_reads` via `build_coupon.prepare_sports` (sports), `audit_variants` C3 (a flagged single must carry `read_flag`; counted in the notes). Shown on the PDF (`read_flag_label`) and the HTML tag ("WATCH · adnotacja"); graded with the coupon. A flagged leg is a printed leg: it may join a Bet Builder (the builder leg shows its reads through the PDF / HTML lookup). E2E 11-30 replay (one injected web-fact WATCH, one CONTEXT veto): on - 49 legs printed flagged, C3 clean with the note; off - the same 49 removed / vetoed, as before; 11-21 (23 verifier DEFEKT reads): on = off, 228 removed. Unchanged: `MODEL_ABOVE_OWN_SAMPLE`, the merge's sourcing rules, `/kupon` (a chat slip still drops a refused leg) and the 06 selector | retro 10-27..11-30 (`measure_read_value.py` legs split by the removal's basis): analyst judgement removals 85 legs, hit 0.882 vs 1/odds 0.809, ROI +9.2% [+0.7, +18.2]; analyst DEFEKT 20 legs +2.4% [-18.6, +29.7]; verifier DEFEKT 38 legs -11.0% [-22.8, +25.0]; kept read legs 11,409, -4.7%. Forward `T-READ-FLAG-FORWARD` (`measure_read_value.py` rows "kept, read_flag"); `tests/sofa/test_read_flag.py`; `docs/sofa/history/AUDYT_HARNESSU_2026-12-01.md` |

### Statistics-first day (2026-12-04; operator 2026-12-04 "włączyć już dzisiaj" under the core rule "statistics first"; ledger groups "12-04 mieszany", then "od 12-05")

Plan and progress: `docs/sofa/history/PLAN_STATYSTYKA_2026-12-04.md`; evidence
`docs/sofa/evidence/statystyka_2026-12-04/`. Gate of the day: out of sample, match bootstrap 95% CI
excluding zero on the statistic's own score (log score / log loss per row), calibration at >= 0.70
through the installed curve not worse by more than 1 pp, no curve refit that day. With the operator's
go of 12-04 ~17:45Z ("ZGADZAM SIĘ NA WSZYSTKO - INSTALUJ") the keys whose centre changed were refitted
key-limited the same evening and staged for 12-05 00:00Z only where the frozen A/B passed (row below).

| constant | from | what | evidence |
|---|---|---|---|
| `FOOTBALL_SAMPLE_WINDOW_FROM_UTC` (`football_sample_window_v1`) | 12-04 15:00Z by the day and the build clock (`_audit_1023_on`), moved by the operator into the built day - legs printed before stay locked | SHEET's centre of five families reads its own recipe from `config/sofa_football_sample_window.json` (`bet.sofa.sample_window`; window N / half-life / shrink K toward SHEET's static prior / rating weight W): corners_1h_for 10 / 8 / 25 / 0.8, corners_2h_for 30 / - / 60 / 0.6, cards_points_for 40 / 20 / 20 / 0.6, shots_for 10 / 3 / 40 / 0.9, offsides_for 6 / - / 60 / 0.8; from 12-05 00:00Z also fouls_1h_total 40 / 10 / 8 / 0.3 (its own `from_utc`, `WindowCell.in_force`: a family added later never enters a built day; fouls_remeasure after the partial-feed fouls floor, `trends_football.md` section 10: clean -27.0 [-44.1, -10.5], hold-out -13.3 [-24.6, -2.8], gap at >= 0.70 -0.21 -> -0.18 pp, no installed fouls_1h dispersion). SAMPLES stores the longer window (`window_metrics`); CONFIDENCE's gates still read the newest 10. Rows carry `sample_window_rule`; `rebuild_plan` re-runs SAMPLES / SHEET for open fixtures with a family row without it (`sample_window_stale`, step 1d; decided per row since the 12-04 review: an unmarked wide-window row on an unmarked sample re-samples the fixture even when a short-window row is marked); the file is in `sheet_config`. the cache replay carries it from 12-04 (`calibrate_from_cache.py --football-sample-window`, flag key `football_sample_window`); `prepare_refit.py` warns while a staged fit's `replay_rules.flags` lacks the key (the 12-05 key-limited fit records it under `fitted_from.key_limited_refit_2026_12_04` only, not every unit passed) | `trends_football.md` section 9, clean window 10-17..12-03 (after the 10-16 baselines fit), log score per 1000 rows vs live: -31.5 [-51.0, -12.5], -15.2 [-27.4, -2.5], -18.9 [-26.2, -11.2], -5.0 [-9.6, -0.2], -14.6 [-20.4, -9.1]. Mostly K / W re-tuned under SHEET's prior; the window itself counts for cards_points_for -10.1 [-15.3, -4.3] and offsides_for -1.4 [-2.2, -0.6]. Brier on Superbet lines -17.8 / -7.0 / -3.9 / -4.7 / +0.6; calibration gap at >= 0.70 moves <= 0.13 pp. Dropped from the first list of 7 after re-scoring under SHEET's static prior (the first pass used the adaptive book's prior). Forward test `T-SAMPLE-WINDOW-FORWARD` |
| `NBA_PLAYER_FORM_FROM_UTC` (`nba_player_form_v1`) | 12-04 14:45Z by the snapshot clock: the 12-05 game day's NBA rows written before it are off (mixed game day); the settle-time number (`settle_shadow._settle_time_model`) applies it only to a game that tipped off at or after the switch's clock, so a resettle of an earlier game stays off | NBA player model only (uniqueTournament 132; hockey and other basketball leagues unchanged): pace weighted 0.5^(i/20) over the player's games, minutes half-life 3 games (was 5), the family mean multiplied when the player's team played < 36 h before (`nba_back_to_back`, factors in `config/sofa_nba_player_form.json`). Rows carry `nba_player_form_rule`; `fit_player_model.py` warns (`unreplayed_switches`) | `nba_players.md`: trained on NBA 2025-26, tested on 2026-27 (319 games): history log score -7.03e-3 [-8.69, -5.07], Superbet lines -3.02e-3 [-4.10, -1.94] (60,530 lines), every family <= 0; calibration at p >= 0.70 -0.178 -> -0.170. Prints nothing new (player keys read their own lines' Wilson bound, the highest 0.681) - no ledger group. Forward test `T-NBA-PLAYER-FORM-FORWARD` |
| `TENNIS_ITF_DECIDER_FROM_UTC` (`tennis_decider_by_round_v1`) | 12-05 00:00Z by the day and the build clock (`_audit_1023_on`); not moved into 12-04 (on live keys only Monte Carlo noise) | The point model's decider book (`tennis_point_model.DeciderBook(by_round=True)`) is keyed (tournament, qualifying): qualifying = `roundInfo.name == "Qualifications"` or "qualif" in the tournament name (`is_qualifying`; a fixture's `round_name` / `competition_name` from 02_fixtures); a key with < 3 past three-setters reads the as-of (tier, gender, qualifying) pool's majority from 20, else a full set. Only on top of `TENNIS_POINT_MODEL`; rows carry `tennis_decider_rule`, `rebuild_plan` re-runs SHEET without it. No refit: the point curves were fitted without it (`fit_tennis_point_curves.py --decider-by-round` replays it; without the flag the fit warns, `fitted_from.unreplayed_switches`) | `tennis_itf.md`: walk-forward test 06-01..12-04, 35,117 completed bo3: games-total bias +0.32 -> +0.12 (ITF M +0.71 -> +0.17, K +0.65 -> +0.17), log score games total -0.0526 [-0.0571, -0.0485], a player's games -0.0978 [-0.1052, -0.0907]; CH / TOUR / UTR identical. Live keys (per-set games, set handicaps) move only by MC noise on ITF fixtures whose format flips; the value is the prerequisite for games totals from the point model (own curves = operator's go) |
| `TENNIS_GAMES_DECIDER_FORMAT_FROM_UTC` (`games_decider_soft_v1`) | 12-05 00:00Z by the day and the build clock (`_audit_1023_on`), with `TENNIS_ITF_DECIDER` whose qualifying flag it reads; E2E 12-02 / 12-03 off = HEAD byte for byte, on = the measurement's replay (p-shift correlation 0.999 / 0.997; CONFIDENCE: `games_total` legs 23 -> 21, `games_won_for` 194 -> 191, at 0.70 `games_won_for` 9 up / 5 down; `data/stat_2026-12-04/tennis_games_impl/e2e/compare.md`) | tennis `games_total` / `games_won_for` count each deciding set in the priced match's format, a mixture by q = the as-of chance of a 10-point match tiebreak (rule AM: (key_mtb + 2 q_pool) / (key_n + 2), key (unique tournament, qualifying), pool (tier, gender, qualifying), the rating history's three-setters strictly before the day; `bet.sofa.tennis_games_decider`): the games_total sample's centre mean and spread (each decider `(1 - q) x full + q x (base + 1)`, a match tiebreak's full set = the as-of mean of the (tier, gender); the row's sample_* fields and hits stay as played), its static tier prior (`PRIOR_POPULATION` format shares, fitted_from the measurement's `prior_adjust_table`) and the rating's neighbours for games_total and games_won_for (`tennis_rating.decider_values` via `MatchForecast.with_games_decider`); every other market unchanged. `TennisResult` carries `tournament` / `qualifying`; `is_qualifying` moved to `tennis_rating` (re-exported by `tennis_point_model`). Row marker `tennis_games_decider_rule` on every tennis games_total / games_won_for row; `rebuild_plan.tennis_games_decider_stale` re-prices open tennis fixtures lacking it (SHEET --event-ids, no SAMPLES). Not replayed by `calibrate_from_cache` (stderr warning; `prepare_refit` UNREPLAYED_AUDIT_SWITCHES) | `tennis_games.md` (arms A2Rs / Rs; in-tree rule reproduces them: q exact on 100,995 targets, sample centre <= 1e-14, neighbour p <= 3e-6): test 06-01..12-04 games_total log score -0.0249 [-0.0260, -0.0236] (47,699 matches; ITF men -0.0519, ITF women -0.0215, UTR -0.0079, CH +0.0005 [-0.0001, +0.0010]), games_won_for -0.0316 [-0.0332, -0.0301]; confidence >= 0.60 hit - confidence gt +2.25 -> +2.53 pp, gwf +2.83 -> +2.82 pp; Superbet lines ~0 (gt -0.0004 [-0.0018, +0.0010]). The hard A0 variant failed for games_won_for (ITF women +0.063) - not coded. Forward test `T-TENNIS-GAMES-DECIDER-FORWARD` (PROPOSED); ledger group when the time is set |
| `BB_NBA_SHAPE_FROM_UTC` (`bb_nba_shape_v1`) | 12-04 16:30Z by the sport day and the build clock (`_audit_1023_on`), moved by the operator into the built day - legs printed before stay locked (the 12-04 sport day's Mavericks - Spurs "Mecz: 2" leg, printed 08:08Z, whose confidence would fall 0.733 -> 0.691) | basketball score model: an NBA game (competition 132) reads the NBA's own quarter shares (last 365 days, home / away apart, >= 200 games; below that the installed model stays whole - no shares, no noise, no marker - as in the measured arm) and simulates with the freshness factor x 1.1 (`score_model.BB_NBA_SHAPE_*`, `build_model(nba_shape=True)`, `ScoreModel.game_noise`); the spread and every other league unchanged. SPORT_CONFIDENCE stamps `bb_nba_shape_rule` on NBA score-model legs (not player lines); it runs in `run_pipeline.py` / `rebuild_day.py` only (the SHADOW loop has no SPORT_CONFIDENCE step). The sport fit replays it from 12-04 (`fit_sport_confidence.py --bb-nba-shape auto|on|off`, auto = the --before day's rule, one value for the history and every settled day, so the morning line evidence of 12-05 reads NBA lines on the p with the shape; `fitted_from.bb_nba_shape`; off = rows byte for byte as before, checked on 278,713 walk-forward and 25,767 settled rows of the copy). The basketball refit carrying it was measured worse and NOT installed (12-05 keeps `.next.2026-11-07.json`; `docs/sofa/history/REFIT_KOSZ_NBA_2026-12-04.md`, (d)) | `sports_models.md` section 2, walk-forward 2025-11-01..2026-12-04 without prices: all NBA families log loss per line -2.34e-3 [-3.16, -1.52] (1,567 games); test >= 06-01 (factor chosen on dev from 8 values) -2.27e-3 [-3.84, -0.41] (326); Q4 total -11.9 [-16.5, -7.3]; no family worse beyond its CI; through the installed curve NBA `winner` at >= 0.70 realised - confidence -4.6 [-9.2, +0.1] -> +0.7 [-3.8, +5.2] pp (only lowers NBA confidence). Implementation matches the replay arm `bb_nbak` exactly on 326 NBA + 1,141 other games; E2E at 15:26Z: off arm = live legs, 2 NBA games, mean |dp| 0.008. Forward test `T-BB-NBA-SHAPE-FORWARD` |
| key-limited refit of the changed centres (staged `config/sofa_confidence_calibration.next.2026-12-05.json`) | 12-05 00:00Z by the day and the build clock (`confidence.calibration_path_for`; 12-04 at any clock keeps `.next.2026-11-09.json`) | the cache replay learned both rules (`calibrate_from_cache.py --football-sample-window`, `--tennis-games-decider`, `--markets`, `--sports`; tests `test_replay_sample_window_decider.py`); replayed on a clone of the 12-04 `VACUUM INTO` copy with every flag of the 11-09 file plus the two (tennis 1,593,077 rows, football 7,625,716); 16 of 33 units pass the A/B frozen before the results and take the full fit (unclassed corners_1h_for UNDER, corners_2h_for OVER / UNDER, offsides_for OVER, shots_for OVER / UNDER with their per-line curves; class `women` cards_points_for UNDER, corners_1h_for UNDER, corners_2h_for UNDER, fouls_1h_total OVER / UNDER, offsides_for OVER, shots_for UNDER; `tennis_women` games_total UNDER, games_won_for OVER / UNDER); every other key the 11-09 file's | `docs/sofa/history/REFIT_KLUCZE_2026-12-04.md`: history dLL x1e4 e.g. corners_1h_for UNDER -8.5 [-14.8, -1.8], shots_for UNDER -3.5 [-5.9, -1.0], tennis_women games_total UNDER -9.1 [-16.6, -0.8]; declined e.g. cards_points_for UNDER (Superbet +19.1 [+5.7, +32.1], print-zone gap -2.1 -> -3.2 pp), offsides_for UNDER (history +3.3 [+0.5, +6.2]), unclassed tennis games keys (history +0.6..+3.2, CIs include 0), fouls_1h_total |
| extra time on 90 minutes (correctness, no switch; settlement only) | at once (12-04 ~18:10Z; regrade of 2,078 rows, undo `runs/sofa/regrade_20261204T181025Z.json`) | `metrics.regulation_statistic`: a football match after extra time grades a count on 1ST + 2ND where the payload splits ET1 / ET2 and its periods add up to ALL (else `INTERNAL_INCONSISTENT`; ALL only stays `EVENT_NOT_FINISHED`); cards / red cards / penalties from regulation-time incidents; goals on `normaltime`; player props unchanged (whole match); samples and the rating skip these matches as before; `regrade_settled.py --extra-time` | `docs/sofa/evidence/statystyka_2026-12-04/extra_time.md`: coupon +168 settled positions (133 W / 35 L), read-removed +3; `audit_ledger` 09-01..12-03 exit 0. The cache replay still reads ALL for these matches (511 of 49,049 since 06-01, x1.32-1.54) - for the next full refit |
| partial-feed floors (correctness, no switch; commit 238eee92, `HISTORY_PARSER_VERSION` 2026-12-04.1) | at once | `metrics.PARTIAL_FEED_MIN_TOTAL`: on a payload without the full-feed marker a match total of fouls 1-5, throw-ins <= 16, goal kicks <= 4 (corners <= 1 as before) is a provider placeholder - not recorded in SAMPLES, the rating history, the cache replay and SETTLE (`zero_pair_not_recorded` clause c) | fouls 1-5 rose from <= 1.8% of partial payloads before 10-12 to 59-67% in 10-19..11-02 (21 competitions, ~27.5 -> 11.6 a match); negative binomial on both teams' other matches: 953 seen vs 0.8 genuine (fouls), 871 vs 3.0 (throw-ins), 1,113 vs 5.3 (goal kicks), precision >= 99%; shots on target no floor (best cut 80-87%). No settled row since 08-01 and no leg of 12-04 affected. `docs/sofa/evidence/fouls_partial_feed_2026-12-04.json`, `partial_feed_rest_2026-12-04.json` |
| agents' forecast block (display) | reports of 12-05 (`report_check` PROGNOZA) | `bet.sofa.leg_forecast`: every read leg carries a code-computed block (expected count, the sample's distribution, the line's position) in `read_set` / `build_slip`; analysts quote it, never recompute; display only, never a gate (commit eeeab330) | core rule 12-04 |

### Line-evidence gap offset K 800 (2026-12-08 00:00Z; operator's go 2026-12-07 "TAK!!!! WDROZ INSTALUJ"; ledger group "od 12-08")

`PRICE_GAP_SHRINK_K_800_FROM_UTC` (`epochs.price_gap_shrink_k(date, build_at)`): the
gap offset (`LineEvidence.gap_offset`, football / tennis / hockey) shrinks a key's
mean gap in its d bucket toward the sport's with K = 800 lines instead of 200. K is
taken by the day being built and the build clock (`LineEvidence.price_gap_shrink_k`,
passed by every loader: `run_confidence`, `run_sport_confidence`, `verify_legs`,
`audit_variants`) and wins over the file's `price_gap_shrink_k`, which
`fit_line_evidence.py` now writes as a record of the --before day's K - a rebuild of
12-07 after the 12-08 morning fit still reads 200. No refit (K is read, not fitted);
`PRICE_GAP_SHRINK_K` stays in `UNFITTED_CONSTANTS` (grid choice). Evidence: the
pre-registered measurement of 2026-12-07 (section (d), V1g; K chosen inside the
training window, grid edge 0..800): log loss on 1.98 M settled Superbet lines
11-07..12-06 -0.00014 [-0.00017, -0.00012], T2 from 11-21 -0.00013 [-0.00016,
-0.00011]; no sport worse; printed calibration unchanged; ~57 legs a day swapped each
way. Under the operator's rule "better than installed = install" (11-06) and the core
rule "statistics first" (12-04). E2E on a scratch copy of 12-07 at its build clock
(08:51Z), switch moved to 12-07 vs off: CONFIDENCE 1,045 football / tennis
confidences moved (max |d| 3.5 pp), 13 legs out / 9 in; SPORT_CONFIDENCE only hockey
moved (13 legs, 1 out), basketball / volleyball / CS2 identical; the real day's
files unchanged (md5). Test `tests/sofa/test_price_gap_shrink_k800.py`. Report
`docs/sofa/history/POMIAR_OFFSET_GAP_K_2026-12-07.md` ("Wdrożenie").

### Line-evidence offset scope + basketball gap offset (2026-12-08 00:00Z; operator 2026-12-07 "WLACZYC JAK TYLKO BEDZIE LEPIEJ"; ledger group "od 12-08")

`LINE_EVIDENCE_OFFSET_SCOPE_FROM_UTC` (`epochs.line_evidence_offset_scope_sports`:
basketball, volleyball, CS2; `LineEvidence.offset_scope_sports`): the key's (or gap
bucket's) offset touches only a line whose curve is >= `PRINTABLE_FROM` 0.70 - the lines it
is measured on; below, the curve stands (offset 0; the band cap still applies, so a
line whose offset disappears may now meet the cap). `BB_PRICE_GAP_OFFSET_FROM_UTC`:
`price_gap_offset_sports` adds basketball (the fit already writes its gap pools). Both by
the day and the build clock, passed by every loader. Pre-registered measurement
(`data/refit_2026-12-07b/PREREG.md`, `scripts/sofa/measure_line_evidence_sports.py`):
confirmatory split train < 10-24 / test 10-24..11-06 (the leads were found on 11-07..12-06),
not worse on 11-07..12-06 and 11-21..12-06. PASSED: basketball gap + scope (VBgs) log
loss -0.00036 [-0.00043, -0.00030] / -0.00011 / -0.00011, printed realised - confidence
-9.9 -> +5.1 pp (S1; legs it drops realised -20.0 pp [-30.8, -8.9]), S2 -6.3 -> +1.2;
volleyball scope (VV2) -0.153 [-0.164, -0.142], CS2 scope (VCs) -0.0059 [-0.0081, -0.0037],
printed legs unchanged. NOT_PASSED: basketball gap without scope (worse below 0.70),
basketball scope alone (printed -9.9 pp stays), volleyball / CS2 gap offset (printed
calibration worse). E2E on a scratch copy of 12-07 (08:51Z, switches moved to 12-07 vs
off): football / tennis / hockey identical; 5 basketball `quarter_1x2` legs at 0.702 drop;
volleyball / CS2 printed identical; below 0.70 532 sport rows raised (max 0.6991), 32
lowered (band cap or basketball gap). Test `tests/sofa/test_line_evidence_offset_scope.py`.
Open lead: the volleyball curve below 0.70 under-states by ~+9 pp after VV2 (not printable).

### Shots / fouls / offsides joints on the marginal centres (`DERIVED_MARGINAL_CENTRES_V2`, 2026-12-10 00:00Z; operator's go 2026-12-09 track A item 1; ledger group "od 12-10")

Report `docs/sofa/history/TOR_A_H2_PRZELACZNIK_2026-12-09.md`, scratch `data/refit_2026-12-09/` (state.md, ab/).
- `DERIVED_MARGINAL_CENTRES_V2_FROM_UTC` = 2026-12-10 00:00Z (day + build clock, `derived_marginal_centres_metrics`):
  both_over_ / most_ / handicap_ of shots_for, fouls_for, offsides_for read the sides' marginal centres (a side
  without a Superbet ladder: the SHEET formula), like the 10-07 goals / corners / SOT / cards joints. Marker
  `joint_centres_rule`, `rebuild_plan` step 1g (SHEET --event-ids), replay `calibrate_from_cache --derived
  shots,fouls,offsides` (`prepare_refit` warns while a base is missing), `fit_joint_curves --replayed-rows`
  (its raw-sample path refuses the three bases). Halves and shots_on_target unchanged.
- Evidence (history, walk-forward, track A H2, `docs/sofa/evidence/tor_a_reszty_srodka_2026-12-09.md`): hold-out
  line log loss x1e3 marginal minus raw-sample joint: shots -57.77 [-67.04, -48.28], fouls -23.01 [-28.73, -17.62],
  offsides -16.30 [-21.26, -12.23].
- Curves: key-limited refit staged in `config/sofa_confidence_calibration.next.2026-12-10.json` (md5 c7d125f6,
  complete copy of `.next.2026-12-08.json`; `fitted_from.key_limited_refit_2026_12_09_joint_centres`). Replay on
  the copy 5.9 h, 5,616,458 rows. Rule frozen before results: candidate (fit < 10-18) vs installed, both read at
  the new p on 10-18..12-08, replace iff the `fit_joint_curves` gate passes and dLL upper 95% < 0; no new units.
  15 of 35 replaced (both_over_fouls UNDER 10.5-13.5, both_over_offsides UNDER 1.5, handicap_fouls OVER 2.5-6.5,
  handicap_offsides OVER 1.5 / 2.5 / 4.5, most_shots, women both_over_fouls UNDER); 20 kept on raw-p curves, some
  over-promise at the new p in the print zone (handicap_fouls OVER 7.5 -11.5 pp, both_over_fouls OVER 5.5 / 6.5
  -3.6 pp, both_over_shots UNDER 15.5 -3.2 pp). 11 passing units with no installed curve (both_over_shots UNDER
  10.5-14.5 / OVER 6.5-7.5, most_fouls, ...) were not added by the frozen rule; **added on the operator's go
  2026-12-10 ~06:30Z ("DODAJ!") before 12-10's first CONFIDENCE** (same A/B run re-executed with the new units
  staged, verdict byte-identical; `data/refit_2026-12-09/ab_new/`, `stage_add.py`; `fitted_from.
  key_limited_refit_2026_12_09_joint_centres.added_units_2026_12_10`): both_over_offsides OVER 0.5,
  both_over_shots OVER 6.5 / 7.5, UNDER 10.5 / 12.5 / 13.5 / 14.5, handicap_fouls OVER 0.5 / 1.5,
  handicap_offsides OVER 0.5, most_fouls OVER (staged file md5 91a71b5c; 12-10 not mixed - nothing built before).
  Line evidence not restarted (its offset is by the curve - 1/odds gap, not by p; it only lowers).
- Forward test `T-JOINT-CENTRES-V2-FORWARD` (from 12-10).

### Ready-made statements (`FOOTBALL_CORNER_COMBOS`, `TENNIS_AFTER_GAMES`, both 2026-12-25 12:30Z; operator's order 2026-12-25 into the built day; ledger groups "12-25 mieszany", "od 12-26")

Evidence `docs/sofa/evidence/statement_markets_2026-12-25.md`, report `docs/sofa/history/RAPORT_RYNKI_NIEODCZYTANE_2026-12-25.md`.
- Curves: `config/sofa_football_corner_combo_curves.json` (7 keys, 7,063 matches 2026-06-01 .. 10-13),
  `config/sofa_tennis_after_games_curves.json` (6 keys, matches 2025-12-01 .. 2026-10-13, women their own class); history only.
  Evidence backfill `data/line_evidence/{football_corner_combo,tennis_after_games}_lines.jsonl.gz` (not in git, like the simulator's).
- Hold-out, Superbet prices 10-14 .. 12-24: football 81,832 lines / 4,640 matches, over the print gates with evidence of earlier
  days only 1,012 legs, realised - confidence +1.9 pp [-0.8, +4.9], ROI before tax -2.8% [-6.2, +1.1]; tennis 123,594 lines /
  6,706 matches, curve alone 602 legs +2.8 pp [-0.5, +6.3], with evidence 65 legs +1.7 pp [-10.1, +11.2]. Better forecast than the price: no.
- `team_goals_corners` curve alone overstates >= 0.70 by 5.7 pp (n 1,394); the evidence offset repairs it (-1.2 pp [-7.1, +4.3]). Watch it.
- Reach 0.70: goals_corners_total, team_goals_corners, team_goals_win_corners (thin); tennis after 2 (men), after 6, women set 2 after 4. The rest never prints.
- Refit: `measure_corner_combos.py` / `measure_tennis_after_games.py` -> `fit_statement_curves.py --effective-from <UTC>`; `prepare_refit.py` does not touch them.

### Player centre shrink, tackles (`PLAYER_CENTRE_SHRINK`, 2026-12-08 00:00Z; operator's go 2026-12-07 "switch it on as soon as it is better"; ledger group "od 12-08")

Report `docs/sofa/history/REFIT_ZAWODNICY_2026-12-07.md`, scratch `data/refit_2026-12-07c/` (STATE.md, ab/, ab2/).
- `PLAYER_CENTRE_SHRINK_FROM_UTC` = 2026-12-08 00:00Z (`player_centre_shrink_v1`, `bet.sofa.player_centre_shrink`):
  SHEET centre of a listed player market = (n x mean + K x pool) / (n + K) before the share / stretch, marker
  `player_shrink_rule`, `rebuild_plan.player_centre_shrink_stale` (step 1f, SHEET --event-ids), replay
  `calibrate_from_cache.py --player-centre-shrink` (flag key `player_centre_shrink` in `prepare_refit`
  REPLAY_FLAG_KEYS / REPLAY_FLAG_WARNED_SWITCHES - a full refit must pass it while the switch is on).
  Listed: player_tackles_for only, K 3, pool 1.3652 (DEV mean of the cleaned replay, 110,020 units, K picked on DEV;
  vs the raw mean: hold-replay -271.5 [-291.3, -250.5], live clean -332.1 [-387.3, -272.3] x1e-4 Poisson log score,
  slope of actual on centre 0.61 -> 0.86; `pick_k_r2a.json`). player_fouls_for NOT listed: its live centre is the
  share model's (5,500 / 6,207 sheet units 11-20..12-06); shrunk mean vs that centre -8 [-53, +36].
- Curves: key-limited refit of `player_tackles_for` OVER / UNDER (by_market_direction + per-line) staged in
  `config/sofa_confidence_calibration.next.2026-12-08.json` (complete copy of `.next.2026-12-05.json`, only
  tackles keys differ; `fitted_from.key_limited_refit_2026_12_07_player_shrink`).
- Round 1 (rows with the thin tackles feed, pool 1.0858; rule frozen ~18:15Z): OVER history dLL -36.2 [-45.3, -26.6],
  Superbet -30.1 [-46.7, -13.4], zone gap +3.3 -> +0.9 / +3.0 -> +0.5 pp - FAIL by condition 3 as then written;
  UNDER PASS. Nothing staged.
- Thin tackles feed fixed first (correctness, live at once, commit deee2627): a player's tackles in a match whose team
  payload has `totalTackle` without `wonTacklePercent` (`metrics.OWN_FEED_MARKER`) are no count
  (`players.THIN_FEED_KEY`, ZERO_NOT_RECORDED): out of samples, replay and grading. Dry-run regrade: 0 grades change.
- Round 2 (cleaned rows, rule rewritten 18:59Z AFTER round 1's numbers were seen: condition 3 = |cand gap| <=
  |inst gap| + 1 pp and cand gap >= -1 pp): OVER history dLL -39.5 [-48.6, -30.7] (n 37,207), zone gap +2.2 -> +0.6
  pp; Superbet dLL -35.8 [-51.6, -20.3] (n 10,461), zone gap +1.7 -> +0.1 pp - PASS. UNDER -4.0 [-5.6, -2.5], zone
  +0.9 -> +0.5 pp - PASS (never quoted on Superbet). Audit (not a gate): simulated print on Superbet lines
  10-18..12-06 old p + installed -10.6 pp [-15.3, -6.1] (420 legs) -> new p + candidate -8.0 [-12.7, -3.3] (397) -
  the printed shortfall is mostly selection against the price; the switch narrows it, does not close it.

### Stat-market audit (2026-12-08, operator's go ~14:45Z "włącz je od dzisiaj"; ledger groups "12-08 mieszany", then "od 12-09")
- `TEAM_SHAPE_GATES_FROM_UTC` / `TEAM_SHAPE_GATES_LIFTED` (per gate clock; leg marker `team_shape_rule`, never in a
  builder; every other gate stays). THIN_SAMPLE_FOR_BUILDER 15:00Z for football corners_for, corners_1h_for,
  corners_2h_for, shots_on_target_for, shots_for down to `TEAM_THIN_MIN_SAMPLE` 8 - cut team singles realise
  +0.0 pp [-1.5, +1.5] (3,919 legs / 1,010 matches, 10-21..12-07); saves_for -3.4, cards_points_for -2.7 stay gated
  (`docs/sofa/evidence/stat_refusals_audit_2026-12-08.md`). LINE_BEYOND_SAMPLE / MODE_LOSES 15:20Z for 19 football /
  tennis keys passing on their own (>= 100 matches, >= -1 pp, FIRED - KEPT reaching 0; none NOT_PASSED; the history
  replay did not run - 35 GB; `shape_gates_team_2026-12-08.md`). E2E on a 12-08 copy at 07:45Z: THIN +18, LINE /
  MODE +138 legs, 0 lost, 0 confidence changed. Measured sports never pass these gates.
- `EXTRA_TIME_SAMPLES_FROM_UTC` 15:20Z: SAMPLES reads a code 110 / 120 football match as SETTLE does (shootout-only
  whole match, extra time 1ST + 2ND, cards from regulation incidents); ratings / replays still refuse them (a refit
  does not replay it). Entry marker `extra_time_samples`; rebuild_plan re-samples open unmarked fixtures.
- Correctness (live at once): RESOLVE re-asks a cached /event the found event contradicts
  (`resolve.cached_detail_is_stale`; Millwall - Sheffield United 12-08 pinned to an 11-13 payload, 600.75 h gap).
- Data, verified 12-08: refetch of 722 provisional stat rows recovered 10 (0 x 403); live probes of 20 gap events
  (FA Cup, U19, Ligue 2 Gr. 2, county cups) - Sofascore publishes nothing more; the remaining NO_STATISTICS is
  source-limited. Forecast scoreboard / coverage: `stat_forecast_scoreboard_2026-12-08.md`,
  `stat_market_coverage_2026-12-08.md` (open: player assists / offsides / SOT / shots centre shrink, basketball
  counts never reach 0.70, CS2 map-1 rounds base rate, volleyball set-1 points).

### Measured sports - other live facts

- Basketball A7 hybrid (2026-10-15 11:29:38Z, operator "WŁĄCZ JUŻ DZISIAJ",
  not a mixed day: printable lines and 10-15 E2E unchanged): the A7 cache
  (`data/a7_odds/`) covers every target since 10-15 (basketball 26,536 asked:
  5,910 with line markets, 5,943 not on Sofascore; the 10-14 curve was fitted
  on the 40% asked by 10-13). The whole section refitted on the full cache was
  worse (+0.00034 [+0.00001, +0.00068] on 56,740 lines 10-05..10-14, printable
  gap -12.9 -> -16.4 pp) and not installed; its five A7 keys alone (total,
  handicap, team total - 50,360 market-line rows, buckets >= 0.70 realise
  0.56-0.65, never printable) replaced the staged section's
  (`fitted_from.a7_families_refit`): -0.00123 [-0.00151, -0.00096]. Backup
  `config/backup_2026-10-15_bb_a7_hybrid/`;
  `docs/sofa/evidence/basketball_a7_full_2026-10-16.md`.
- Sport history refresh (`refresh_sport_history.py`, `bet.sofa.sport_history`):
  until 10-12 a game's result never entered the hockey / basketball /
  volleyball history (10-07..10-11: 0-30% of settled games; model and line
  evidence stopped on 10-04). A week's ~500 games moved log-loss by nothing
  measurable (hockey -0.45e-3 [-1.86, +0.98], basketball +1.11e-3 [-1.63,
  +3.83]); gain is evidence coverage (volleyball 5,318 -> 8,474 settled lines)
  (`measure_sport_history_ab.py`).
- `final_only` grading (2026-10-12): until then a period-less hockey /
  basketball game stayed DATA_MISMATCH for good (10-22 basketball games a day
  from 10-07). Missing `winnerCode` named from a decided score from 2026-10-17
  (Shumen - Botev 87-84).
- Hockey / basketball player names: football's token and surname rules, then
  tokens without Jr / Sr / II suffixes (`shadow.player_value`, 2026-10-17).

### One event, one leg (`SAME_EVENT_DEDUP`, 2026-11-08 00:00Z; audit 2026-11-07, operator "TAK!"; ledger group "od 11-08")

`bet.sofa.leg_identity.event_key` names the event a leg wins on - football
goal markets graded on every half-time / full-time path (0..6 goals per team
per half, first scorer of the half) with SETTLE's own graders
(`football_score_markets.event_mask`, `football_sim_markets.path_holds`,
plain counts); hockey regulation / periods and basketball halves / quarters
as the set of margins (team1's handicap for both sides; basketball only the
first half and quarters 1-3 - never the full game, whose handicap counts
overtime and whose 1X2 does not, nor the second half / 4th quarter, where
overtime's place in Superbet's handicap is unverified); volleyball and
best-of-3 CS2 as the set of set / map scores (CS2 legs carry `best_of` from
SPORT_IDENTITY, none = no key). `build_coupon.assemble` keeps one fresh leg
per (match, key) after the coupon form: a locked leg stays and its fresh twin
goes; a fresh twin of an event a read refused goes (`same_event_refused`;
the independent review of 11-07 found the twin would otherwise print the
refused outcome unread); a leg already on a printed render stays first (a
price move must not swap the leg the operator saw); else the higher price,
then the lower confidence; the rest go to `removed_as_same_event`. Identities found on the coupons 10-13..11-06:
`goals_for` side O0.5 = `result_or_btts` that side (360 groups); "not 0-0" =
`goals_total` O0.5 = `result_or_over` 1 / 2 @0.5 (= `btts_or_over` @0.5)
(119); hockey (period) handicap +-0.5 = (period) double chance (74);
volleyball set handicap +-2.5 = `team_wins_set` (41); `btts_any_half` UNDER
= `btts_halves` Nie/Nie (2). 667 second legs in all; one leg per event
leaves the coupon's ROI where it was (-5.27% both, `measure_same_event.py`).
The grouping is the same on 0..9-goal paths (checked 11-07). Not a
measurement of an edge: a correctness fix of the count and the exposure.
Not in it (no printed pair): tennis `games_won_setN_for` 5.5 = handicap
+1.5 per set; DNB vs double chance (a draw refunds one) is NOT the same bet.

### Cards out of the closeness term (`CARDS_CLOSENESS_OFF`, 2026-11-10 00:00Z; operator 2026-11-09 "zrób 3 iteracje ... znajdź dziury i błędy i popraw", the 11-06 rule "better than the current one"; ledger group "od 11-10")

From the switch `closeness_stretch.for_day` drops `cards_points_for` /
`cards_points_total` from the closeness table (the card halves lose the
full-match term with them, `run_sheet.card_half_term_mults`); shots keep it.
Found by a three-round audit of the printed legs 10-24..11-08 (95,156 legs
joined to their metadata): since 10-31 no metadata separates hits from misses
beyond the confidence in football / tennis; settlement 0 misgrades; print
gates clean; the PRICE_GAP_OFFSET for basketball / volleyball / CS2
re-measured with the full chain (band cap) - not better, declined again. The
one hole: cards. On every Superbet-settled cards line (`07_settled.json`),
printable at the 11-09 curves, cards were calibrated before 10-21 and from
10-21 (referee + closeness) UNDER over-promises (team 2.5 -12.2 pp, total 4.5
-16.4 pp on 10-31..11-08) and OVER under-promises (total 1.5 +5.9). Cards
alone drift: actual / centre 1.00 -> 1.03 -> 1.08 (every other count
0.96-1.03). The closeness exponent on the live centre (Poisson, free level):
cards_points_for -0.20 [-0.65, +0.40], total -0.15 [-0.75, +0.45], installed
1, each half alike. Simulation (18,542 lines / 1,200 matches; NB at the
sheet's own dispersion, |dp| p95 0.0001): raw log-loss off - on -36e-4
[-76, +1] (10-31..11-08 -55e-4 [-108, -7]), confidence Brier -5.6e-4
[-20.5, +7.6], printed realised - confidence -3.0 -> -2.7 pp, ROI equal;
curves unchanged (the 10-17 cards curves measured no better). Contradicts the
history measurement of 10-21 (every league): the Superbet population decides.
Not a cure: printed cards UNDER still ~-5.6 pp - a cards-only level drift
(referee `ratio` averages 0.98 on the days' matches, varying by league, n
small; season phase for cards; a refit of the cards curves on a replay with
the rule) - open, unmeasured. Report
`docs/sofa/evidence/kartki_bez_closeness_2026-11-09.md`; test
`tests/sofa/test_cards_closeness_off.py`; forward `T-CARDS-CLOSENESS-OFF-forward`.

### Football schedule term (`SCHEDULE_TERM`, 2026-11-09 11:30Z - moved by the operator from 11-10 00:00Z into the built day, 11-09 mixed; the pre-registered exam of 2026-11-09, operator's consent 2026-11-08 to install only groups passing rule (c); ledger groups "11-09 mieszany", then "od 11-10")

Pre-registration `docs/sofa/evidence/schedule_context_prereg_2026-11-09.md` (frozen before any look), plan
`docs/sofa/history/PLAN_KONTEKST_TERMINARZA_PILKA_TENIS_2026-11-08.md`, binding rules `r3_final_review.md`;
dev 2024-07-01..2026-01-01, validate looks (G5, all in `kontekst_terminarza_2026-11-08/dev_results/looks.md`),
ONE exam 2026-01-01..2026-10-20 (`measure_schedule_exam.py`, spec `87a5087f`, log
`docs/sofa/evidence/schedule_context_exam_log.md`, K = 4, Holm one-sided pigeonhole bootstrap home x away):

| group | exam Delta Brier / match [95%] | verdict |
|---|---|---|
| football_result (1X2 from the rating goals centres) | -0.000223 [-0.000340, -0.000101], p 0.0005 <= 0.0125; P1-P6 all met (P3 -0.000155, upper -0.000052) | **PASS - installed** |
| goals (count centres, path i) | +0.000083, p 0.633 | NOT_PASSED |
| tennis_winner | -0.001577, p 0.031 > 0.0167 (also P5) | NOT_PASSED |
| tennis_games_sets | -0.013186, p 0.1175 | NOT_PASSED |

Not submitted (submission gates S1-S5 on dev): corners (S2 lag control), shots / SOT (M4 removed R1, S4),
cards / fouls (S1 p 0.348), offsides (S1 p 0.159), tennis serve (S2). Section (d).

Live (`bet.sofa.schedule_term`, `run_sheet.schedule_term_rows`): for rows of `epochs.SCHEDULE_TERM_MARKETS`
(1X2, DNB, DC, score markets, first goal, simulator path markets except `SCHEDULE_TERM_FLOOR_EXCLUDED`, the
four 0.60-floor keys - D13, re-measure the floor first) the pure rating goals centres
`FootballForecast.centre("goals_for")` x exp(t_side), t from `bet.sofa.schedule_features` (rest buckets,
international break, long break winter / other, continental game 96 h before / after, extra time within 7
days, >= 4 games in 14 days; own and opponent columns) with the frozen dev coefficients
`config/sofa_schedule_terms.json` (= `fr_frozen.json` of the exam; never refitted on full history; the
calendar constants in `unfitted_constants`). National fixtures and sides without calendar coverage: t = 0.
Count centres, game state, card points, samples: uncorrected. Row fields `schedule_term` (status, t, the
features), `p_central_no_schedule_term` (inverted shadow; carried to CONFIDENCE legs `{status, t_home,
t_away}` and `07_settled.json`, not into `sofa_settled_row` - no free column, a migration needs a go);
marker `schedule_term_rule` (`rebuild_plan` re-runs SHEET); `config_sha` includes the config
(`SHEET_OPTIONAL_FILES`). Parity live == replay: 0 mismatches on 200 random October events and one full day.
Display: "kontekst terminarza w modelu (t = ... gosp. / ... gości)" on PDF / HTML / dossier / read set
(`bet.sofa.schedule_term_view`), only when APPLIED with t != 0. Analysts: a WATCH on rest alone double-counts
it for these markets (skills).

Curves (fitters take `--schedule-term`, section (c)): refitted on the DB copy
`data/refit_2026-11-08_schedule/f7/` each with a control run without the term; staged
`config/sofa_confidence_calibration.next.2026-11-09.json` (the 11-07 file + 138 in-scope keys from the term
refit of the same fitter and window as installed; `staged_change.schedule_term_keys`; REMOVED
(`staged_change.removed_keys` / `removed_failing_gate`, operator 11-09 "correct but no value -> clear"):
`draw_no_bet|UNDER` gap -0.0234 [-0.038, -0.0097] and `result_or_over@2@5.5|OVER` -0.0229 [-0.0411, -0.0049]
fail their gate with AND without the term (control -0.0264 / -0.0207) - from 11-09 11:30Z no curve and no
pool (`draw_no_bet` is OWN_CURVE_ONLY, the joint derived): their legs read their own settled lines
(Wilson) or are `NO_LINE_EVIDENCE`; the 11-05 window would pass them, not used - chosen after looking) and `config/sofa_football_sim_curves.next.2026-11-09.json`
(control reproduced the installed file exactly; floor keys identical). Term vs control lo95 moved at most
DC 0.0010, DNB 0.0026, first goal 0.0063, score slices 0.0239, simulator 0.0062 (thin 0.021); no gate flips
on an installed key. Forward test `T-SCHEDULE-TERM-FORWARD` (registered 11-09, window from 11-10 - the mixed day is not in it, ~158,000
matches and >= 6 weeks; withdrawal rule of the pre-registration section 11).

## (b) Switches OFF (`None`)

### Waiting for the operator

| constant | what | state |
|---|---|---|
| `CURVE_STATUS_FROM_UTC` | a curve failing `measure_calibration.py` stops printing | waiting |
| `MODEL_FIXES_FROM_UTC` | tennis NB dispersion | with the next refit |
| `BUILDER_SCREEN_PRICE_FROM_UTC` | a builder prints only with a recorded screen price | switched off 2026-10-05: sofa does not price builders |
| coupon form dials | `ladder_form` / `max_positions_per_match` in `config/sofa_coupon_form.json` | operator's call |
| `STABILITY_REMOVAL_FROM_UTC` | a CHWIEJNA read removes its leg like a WATCH (context "STABILITY") | retro NOT_PASSED 2026-11-16; proposed only if T-STABILITY-LABEL-FORWARD passes, then the operator's go |
| arm A: football goals form step x1.25 + season table w 0.341 (`FOOTBALL_FORM_TABLE`) with its replay refit, the A score slices / DC / DNB refits and `result_1x2|OVER` (operator 11-06 "WPROWADZ!") | declined for 11-07 and 11-08 (report sections 10-11). For 11-08: per family the best of A's refit / the rules-only curve / installed on A's p (same Superbet rows 10-18..11-04, totals from a no-write window replay; not worse than A0 by > 1 pp in any group, log loss not worse) - 12+ families chosen. Then the table-switch gate, the composed 11-08 file on A's p against the 11-07 file on rules p, hold-out curves: overall log loss better (Superbet -5.4e-4 [-10.6, -0.1], n 284k; history -2.6e-4 [-4.4, -0.6], n 2.73M), but families at >= 0.70 worsen by > 1 pp: cards_points_for UNDER -2.1 -> -4.2 pp, cards_points_total UNDER -2.6 -> -4.2, OVER +0.1 -> +2.1, both_over_cards_points OVER +1.7 -> +3.2, goals_for OVER -0.5 -> -1.6 (Superbet); goals_1h_for OVER -4.0 -> -9.1, most_goals OVER -5.8 -> -8.9 (history). FAIL: 11-08 reads the 11-07 file. Then per family (section a, "Football season table per family"): on from 11-07 00:00Z. `result_1x2|OVER` under A alone (hold-out curves): printable legs (>= 0.70, x >= 0.90) n 351 realised - confidence -5.5 pp [-10.3, -1.0] (over-promises), vs 1/odds -1.9 [-6.5, +2.4]; Brier minus de-vigged price +22.9e-3 [+19.9, +25.9] - not staged |

Derived joints: the 10-14 refit replayed them; on Superbet lines 10-09..10-12
(in sample for the curve) the joint curves beat the line-evidence stand-in at
p >= 0.60 by -0.0154 [-0.0309, +0.0004] (touches zero); clearly only where both
sides had a marginal centre (-0.0357 [-0.0585, -0.0135]); on raw samples (B3's
population) the curve alone overstates by 11 pp at >= 0.70; lines it would
admit realised below their price (ROI -1.8% [-4.4, +0.7], `both_over_goals`
-6.2% [-10.6, -2.1]). Re-measure on rows from 10-13 on
(`docs/sofa/evidence/derived_curves_2026-10-14.md`). Switched on 2026-10-21
00:00Z with `DERIVED_SAMPLE_GATES` (section a, "Football statistics night"):
until then `THIN_SAMPLE_FOR_BUILDER` refused every derived football row.

### Measured and not switched on

Verification follow-ups 2026-10-29 (report
`docs/sofa/history/RAPORT_POPRAWKI_2026-10-30.md`):
- `RATING_DOMAIN_CURRENT_LEAGUE` (`RatingBook.current_league_domain`, football):
  a side's domain = the league unit it plays now (most matches of its newest
  season among units played in the last `DOMAIN_ACTIVE_S`, >= 3), else the
  modal rule. Worse: (d).
- Cup knockout supremacy shrink: no switch written; measured, (d).

Confidence review 2026-10-27 (code in, switch `None` / fit option default off;
`docs/sofa/history/PRZEGLAD_PEWNOSCI_2026-10-27.md`):
- `HK_LATE_GOAL_IN_MEAN` (R3): the empty-net late goal was added on top of a P3 mean that holds it (P3 2.189 vs 2.05 simulated). Raw p: P3 better on the 30-day holdout (-0.00169 [-0.00318, -0.00040]), not over 12 months; full winner / handicap +0.0013 / +0.0006 worse on the holdout. The hockey refit with it on was worse than the 10-24 curve (holdout +0.00060 [+0.00030, +0.00092], Superbet +0.00139). Off.
- `CS2_DECIDER_MAP_POSTERIOR` (R4): Bo3 map 3 at p is (pK+1)/(K+2) under the series Beta. Raw p calibrated (map 3 p>=0.65 gap -4.8 -> +0.15 pp; log loss -0.00243 [-0.00449, -0.00040] on 7,174 rows), but the CS2 refit with it on was not better than the 10-24 curve (holdout +0.00019 [-0.00004, +0.00041]); live p is read through a curve fitted on the old p, so off until a CS2 refit carries it and measures better.
- `FIRST_GOAL_NB_EXACT` (R5): the first-goal split exact under NB goals (Poisson ratio overstated the favourite 0.7-0.9 pp). Raw p +1.7e-5 [-9.3e-5, +1.3e-4]; the refitted first_goal curve worse (+1.2e-3 [+0.7e-3, +1.7e-3]). Off.
- Tennis rating fit on best-of-three only (`tennis_rating.fit_coefficients`; the old filter kept bo5 3-0 wins: selection on the outcome): winner log loss -0.9e-5 [-4.5e-5, +2.6e-5] - neutral, nothing staged; applies to the next tennis rating fit. Dated loader `tennis_rating.params_path_for` (`tennis_rating.next.<d>.json`) exists, none staged.
- Sport curves with Kish effective n and PAV (`fit_sport_confidence.py` defaults on) refitted before 2026-10-28: none better than the 10-24 curves (basketball holdout -0.00028 but Superbet +0.00254; volleyball Superbet +0.00158) - not staged. CS2 Elo burn-in 30..150 days: holdout worse (90 d +0.00019 [+0.00006, +0.00031]), default 0.
- Football / tennis curve PAV: -2e-8 [-1.6e-7, +1.3e-7] on 15.86M rows (10 keys non-monotone, 0.001-0.017) - not installed.

| constant | measurement | evidence |
|---|---|---|
| `FOOTBALL_LEAGUE_RATE_RULE_FROM_UTC` | A2's football half: rating at the all-league rate beat the sample alone in thin competitions, squared error -0.58 [-0.62, -0.54] per side in its favour | `docs/sofa/history/RAPORT_IMPLEMENTACJI_AUDYTU_2026-10-13.md` |
| `UNIT_STRENGTH_FROM_PARENT_FROM_UTC` | A1: regional unit's strength from its competition's; goals log-loss -0.0010 [-0.0029, +0.0008] on 7,724 cross-unit matches | `scripts/sofa/measure_unit_strength.py` |
| `CS2_MAP_IDENTITY_FROM_UTC` | B11 map order / pool terms; walk-forward 24,995 maps / 11,217 series, +0.00021 [-0.00022, +0.00064] | `docs/sofa/evidence/cs2_map_identity_2026-10-13.md` |
| `HK_SHOTS_FROM_UTC`, `HK_EMPTY_NET_FROM_UTC` | B8 hockey shots x save%: centre replaced total +0.00126 [+0.00010, +0.00241] worse, blend +0.00025 [-0.00033, +0.00084]; fitted empty net handicap -0.00037 [-0.00074, +0.000006], total +0.00111 worse; shots exist for 6,755 of 29,516 games, none in October 2026 | `docs/sofa/evidence/hockey_goalie_empty_net_2026-10-13.md`, `docs/sofa/history/RAPORT_B8_HOKEJ_2026-10-13.md` |
| `VB_SET_LENGTH_FROM_UTC`, `VB_SET_HISTORY_FROM_UTC` | B9 / C10 volleyball set length, 5,050 matches walk-forward: points_total +0.0025 [-0.0005, +0.0054], points_handicap -0.0011 [-0.0036, +0.0013], set_extra_points -0.0004 [-0.0014, +0.0007]; C9 not measured (depends on B9) | `docs/sofa/evidence/volleyball_set_length_2026-10-13.md`, `docs/sofa/history/RAPORT_B9_C10_C9_2026-10-13.md` |
| `BB_OVERTIME_FROM_UTC` | A3 overtime in the basketball replay: regulation 1X2 -0.00354 [-0.00719, -0.00015], totals / winner no better; as a curve variant +0.00113 [-0.00123, +0.00353] | `docs/sofa/evidence/basketball_refit_2026-10-13.md` |
| `BB_PACE_FROM_UTC`, `BB_PACE_LEVEL_FROM_UTC` | B7 / B7b basketball pace x efficiency (`score_model.PACE_METRICS`; `fit_sport_confidence --bb-pace` / `--bb-pace-level`); live only with a basketball curve refitted on it | `docs/sofa/evidence/basketball_pace_2026-10-13.md`, `docs/sofa/evidence/basketball_pace_level_2026-10-13.md` |
| `PLAYER_HISTORY_ANY_TEAM_SPORTS` without basketball (audit 2026-10-23 P3) | basketball any-team reader on settled Superbet player lines 09-29..10-22: common sides log loss -0.0013 [-0.0045, +0.0019]; 2,015 added favoured sides claim 0.627 hit 0.544, -0.083 [-0.115, -0.052] (over-claim). A basketball refit on the any-team reader not run (one objective > 12 min, ~60 evaluations) - open | `docs/sofa/history/AUDYT_POKRYCIA_WDROZENIE_2026-10-23.md`, `scripts/sofa/measure_audit1023_p3_player_any_team.py` |
| `BB_HALVES_LEAGUES_FROM_UTC` (audit P11) | NCAA basketball in halves (`score_model.BB_HALVES_COMPETITIONS`: 33651 NCAA Men's D-I 5,940 of 5,943 Ended games in 2 periods, 648, 33653, 13434, 33654, 33652, 18640; `basketball_halves`), parsed as the regulation sum only; wired into SPORT_CONFIDENCE. Off: no NCAA basketball in Superbet's offer (SHADOW 09-29..10-24 none; by-date offer to 11-12 on 10-23 none; struct "USA - NCAA" 36 / 2108 / 33447, "(K)" 2175 / 33361, sport unknown), halves not settleable (`shadow.build_result` wants four quarters, `_pair` h1 / h2 read quarters), the installed curve fitted without NCAA and NCAA games move `RatingBook.global_league` (other leagues' expectations; synthetic `period_sd` 0 -> 0.13). Before on: halves settlement, NCAA replay of the curve, the global-rate effect | `tests/sofa/test_audit1023_p11_halves.py` |
| `sport_identity.QUERY_ANCHOR_SPORTS` without hockey / basketball (audit P4) | measured clean (hockey 0 wrong / 4,985, recall 4; basketball 0 / 5,760, recall 15, every known settle agrees) but outside the plan's scope; adding them is the operator's call, from a next day | `scripts/sofa/measure_audit1023_p4_query_anchor.py` |
| `TENNIS_ACES_OPPONENT_FROM_UTC` | aces centre x the returner's conceded aces shrunk to the tier prior (`bet.sofa.tennis_aces_opponent`, marker `tennis_aces_rule`, replay `--tennis-aces-opponent`; double faults worse, never corrected): history test 2026 aces_for +0.0003 [-0.0006, +0.0011], aces_total +0.0124 worse, per-set aces -0.003; Superbet lines with the real SHEET (64 matches, 1,364 lines, 10-06..10-16) +0.0060 [-0.0251, +0.0348] | `docs/sofa/evidence/tennis_aces_opponent_2026-10-17.md`, `docs/sofa/history/RAPORT_TENIS_SERWIS_2026-10-17.md` |

Other measured-and-kept-out curve refits: basketball plain refit with the
league-rate rule (confidence log-loss -0.00042 [-0.00145, +0.00063], printable
gap -16 pp unchanged; `docs/sofa/evidence/basketball_refit_2026-10-13.md`);
2026-10-14 sport refits on Superbet lines 10-05..10-12
(`docs/sofa/evidence/sport_refit_2026-10-13.md`): CS2 -0.00008 [-0.00030,
+0.00015], hockey +0.00151 [+0.00105, +0.00200] worse, volleyball -0.00032
[-0.00175, +0.00120]. Hockey A7 (operator 2026-10-15, not on): `parse_lines`
reads "Match goals" (settles with overtime; only its position read, graded as
regulation total 623); replay puts hockey's total alone on it, handicap / team
totals synthetic; a fit reads the hockey cache only with explicit
`--market-lines` (`sport_confidence.MARKET_LINE_DEFAULT_SPORTS`); log-loss
-0.0055 [-0.0072, -0.0039] vs a synthetic refit (all on totals), but the model
never reaches 0.70 at the market's line: the 382 printable total lines of
10-05..10-14 (calibrated today -0.4 pp [-5.0, +4.0]) would read nothing
(`docs/sofa/evidence/hockey_a7_2026-10-16.md`); hockey's 16,484 games asked
(6,950 with the "Match goals" total, no spread). Identity K7 (players found
only under another team: hockey 25 of 30 / basketball 20 of 48
NOT_IN_HISTORY names; `docs/sofa/history/RAPORT_K7_K8_POMIAR_2026-10-14.md`):
audit P3 - hockey and football on from 2026-10-24, basketball measured worse and off
(section a / b).

### Tennis serve markets (kept off)

Aces / double faults are priced from the server's own scoped sample shrunk to
the tier prior; the returner never enters. Serve markets the replay never read
(per-set aces / double faults, aces + double faults match and per set; replay
`--tennis-serve-markets`) got history curves
(`scripts/sofa/fit_tennis_serve_curves.py`, staged in
`data/refit_tennis_serve_2026-10-17/`, install group `tennis_serve` REPLACES
its markets' curves) that pass the one-sided gate on the history but at
Superbet's lines print far below confidence: per-set double faults / serve
points 12 legs / 4 matches -20.7 pp [-50.8, +5.8]; aces with the correction 20
/ 13 -30.6 pp [-52.2, -4.6] (`scripts/sofa/measure_tennis_serve_market_line.py`)
- not installed (`T-TENNIS-SERVE-MARKET-LINE`). Mechanism: the replay's curve
is fitted on the whole synthetic ladder (`lines_for`), Superbet quotes one line
near the median where p >= 0.70 is a disagreement with the market; on the
history alone a curve fitted on all lines read on market-like lines claims
0.761 and realises 0.668 (aces_for). Installed tennis serve curves: aces /
double faults match only (history curve at >= 0.70 on Superbet's lines -22.6
pp [-33.4, -14.3], 140 lines / 43 matches; line evidence holds back all but
short prices: 14 printed legs settled 0.714 vs 0.759). **Never pass
`--tennis-serve-markets` or `--tennis-aces-opponent` to a refit** before
`T-TENNIS-SERVE-MARKET-LINE` passes; `prepare_refit.py install` refuses a refit
whose replay lacks a flag an installed separately fitted curve requires
(`requires_replay_flags`, `dropped_replay_rules`). Tennis printed legs
10-09..10-16 as a whole -1.0 pp [-3.5, +1.5] (1,473 legs, ROI -5.5%); per-player
set games OVER -7.1 / -6.6 pp, intervals touching zero
(`T-TENNIS-SET-GAMES-OVER`).

Re-measured 2026-10-26 on 20,367 settled Superbet lines (312 matches, 09-18..10-25,
match bootstrap; `docs/sofa/evidence/tennis_serve_markets_2026-10-26.md`, plan
`tennis_serve_markets_plan_2026-10-26.md`): shipping p >= 0.70 -> 2,778 legs at
0.781 claimed, 0.548 realised, ROI -10.1%; Brier worse than the price
(+0.0302 [+0.0205, +0.0401]); a curve fitted on market-like lines never reaches
0.70. Superbet's aces / serve-points lines realise at their price against our
grades; the model's centre is biased for serve points (+5 pp OVER) and double
faults (+7 / +18 pp). Double faults: line 5.79 vs realised 4.97 (OVER 32.5%),
gap narrowing; UNDER +6.8% [+0.9, +13.5] found post hoc among 36 cells - a
lead, forward test `T-TENNIS-DF-UNDER-FORWARD` (from 10-27). Still off; a
bottom-up model (points -> games -> sets) awaits the operator's go.
`T-TENNIS-DF-UNDER-FORWARD` **NOT_PASSED 2026-11-05** (nothing collected it
until then; `scripts/sofa/measure_tennis_df_under_forward.py`): 10-27..11-04,
500 legs / 129 matches, hit 0.542 at mean 1/odds 0.557, ROI -1.6% [-15.9,
+12.5] (total -4.9%, per player +0.0%); the lead did not repeat - double
faults stay off.

Bottom-up point model (plan B, operator's go 2026-11-05; measurement only,
nothing reads it, no switch): `bet.sofa.tennis_point_model` - online
serve / return Gaussian rating per player (score-only pseudo-points where no
statistics), ace / double-fault rates per serve point (server, returner,
tournament), point-by-point simulation, NB counts; constants from the history
before 2026-01-01 only; `scripts/sofa/measure_tennis_point_model.py`.
Hold-out 10-20..11-04 (pre-registered non-inferiority vs the de-vigged price,
margin +0.002 Brier): serve families (aces / double faults / aces+df, match and
sets 1-2; 6,732 lines / 219 matches) Brier vs price -0.0013 [-0.0063, +0.0036]
(not shown non-inferior - too few matches), vs current SHEET -0.0335
[-0.0457, -0.0224], at p >= 0.70 claimed 0.74-0.78 realised 0.62-0.75 (each
interval holds the claim; current 0.78-0.80 -> 0.50-0.63); `sets_total` and
per-set games as good as the price; `games_total` / `games_won_for` worse than
the price, tie with current. History walk-forward 2026-01..09: better than the
replayed current estimator on games / aces / double-fault totals.
`docs/sofa/evidence/tennis_point_model_2026-11-05.md`.

Exposure / tournament / returner centres (2026-10-19, pre-registered,
`scripts/sofa/measure_tennis_serve_exposure.py`, main tour only, tier prior as
SHEET, curves on market-like lines): true match length is the largest missing
factor (oracle aces log-loss -0.014) but the rating's expected games recover
little; on the history only per-set aces pass (x tournament factor -0.0011, +
returner -0.0038), double faults nothing; at the market line no aces-match arm
reaches 0.70. At Superbet's lines 10-06..10-18 the per-set aces arm is no
better (-0.0006 [-0.0078, +0.0069]) and its legs overstate (35 / 15 matches,
-11.3 pp [-26.0, +4.4]) - not in SHEET (`T-TENNIS-ACES-SETS-EXPOSURE`,
`docs/sofa/evidence/tennis_serve_exposure_2026-10-19.md`).

## (c) Installed fits, source DBs, backups

| fit | installed | content | source / backup |
|---|---|---|---|
| refit 2026-10-08 | 10-08 23:42Z (5330f357 / fdbe0aae) | dispersion, scoped tennis table, per-market K (section a) | `data/refit_2026-10-08/` (logs and `replay/` dirs; no `sofa_replay.db` on disk) |
| refit 2026-10-13 | 10-13 18:06Z | football / tennis curves etc.; superseded | `config/backup_2026-10-14` (before it) |
| refit 2026-10-14 | 10-14 05:31Z (`prepare_refit.py install`) | curves, engine constants, league baselines, reliability on 121.9M rows (max settled run date 10-12; 6,688 best-of-five `sets_total` rows deleted from the copy); `K_CENTRE` tennis 8, football 15; replay incl. `--football-rating --rated-scope --venue-prior --game-state --rating-weight --season-phase --tennis-set-ratings --opponent-correction --player-starts-only --derived`; starts-only player curves promoted (`.next.json` removed, copy in backup). Dry run (10-13 artifacts): printed singles 1323 -> 1296; common legs +0.04 pp mean, 0.3 pp abs; basketball totals / handicaps / team totals 0 (A7); hockey, CS2 unchanged; B15 corrected no row | replay DB deleted 10-16 (logs kept); `config/backup_2026-10-15`; `docs/sofa/history/RAPORT_NOC_2026-10-13_14.md` |
| new-market curves | 10-15 00:17Z (`install_new_market_curves.py --dir data/refit_new_markets_2026-10-15 --confirm`) | 29 curves admitted by the one-sided gate (below) | `config/backup_2026-10-15_new_markets/`; `docs/sofa/evidence/new_market_curves_2026-10-15.md`, `docs/sofa/history/RAPORT_KRZYWE_NOWE_RYNKI_2026-10-15.md` |
| basketball A7 hybrid | 10-15 11:29:38Z | five A7 keys (section a) | `config/backup_2026-10-15_bb_a7_hybrid/` |
| cup-strength refit 2026-10-16 | 10-15 23:02Z | football / tennis curves on `data/refit_2026-10-16/sofa_replay.db` (125.4M rows, `--cup-strength`); DC / DNB / first goal refitted on the same book (verdicts unchanged); `fit_constants` K fits skip rating-only markets' sample-less rows (3f77701e); E2E 10-15: 1,238 common legs, none moved > 0.006, cups move 60 legs (59 cup), +65 / -37 (Lech - Leverkusen, Celje - Omonia, CSKA - Monaco, Egnatia - Midtjylland move the way the analysts' vetoes said) | replay DB deleted 10-16; `config/backup_2026-10-16` |
| refit 2026-10-16b | 10-16 04:02Z (standing go of 10-15 evening) | `data/refit_2026-10-16b/sofa_replay.db` (120.3M rows, after `backfill_event_stats.py --competitions` gave 1,748 cup matches statistics), plus `--tennis-sample-scope` (before: 13% of best-of-three rows, 57% ATP, held a Grand Slam five-setter, centre +1.97 games, log-loss +0.0445) and `--sample-cup-strength`; E2E 10-15 vs 10-16: +22 / -6 legs (11 tennis games_won_for), common +0.0001 mean, max 0.050; 13 `tennis_team_cup` class keys (aces, double faults, games_total, set 3, sets_total) lost their curve - NO_CLASS_CURVE until measured | replay DB deleted 2026-10-19; `config/backup_2026-10-16b`; `docs/sofa/evidence/tennis_replay_sample_scope_2026-10-16.md` |
| score-market slice curves | 10-16 (`install_new_market_curves.py --dir data/refit_new_markets_2026-10-17`) | 133 football slice curves (men 50, season_early 40, women 43) + `set_score_not` men and `tennis_women:`; `scripts/sofa/fit_score_market_curves.py` on the 1X2/DNB and tennis set fit rows - no replay; one-sided gate + no slice overstating (one curve per market had hidden -3..-9 pp slices in a -0.5 pp pooled gap) | - |
| refit 2026-10-17 | 10-17 19:13Z (into the mixed day) | football / tennis curves, engine constants, league baselines, reliability on `data/refit_2026-10-17/sofa_replay.db` (1,282,317 matches, 121.9M rows; 10-16b flags + `--goals-stretch --count-stretch --player-stretch`); tests/sofa 5102 passed; line evidence refitted; `fit_confidence` keeps footballer shot-detail rows out (`shot_detail.METRICS`; the first fit had replaced the left / right foot curves). E2E: 10-16 +83 / -44 legs, settled -89.94 -> -90.95 u. (dropped 41 graded -0.51, added 81 -1.52); 10-17 +71 / -28, common abs move 0.002 mean, 0.060 max | **keep this DB** (`fitted_from.db_path`); `config/backup_2026-10-18` |
| per-line curves | 10-18 12:04Z (`install_line_curves.py`) | `by_market_direction_line` only | `config/backup_2026-10-18_line_curves/` |
| hockey refit 2026-10-23 | staged 2026-10-23, read from 2026-10-24 00:00Z (`config/sofa_sport_confidence_calibration.next.2026-10-24.json`, the dated staged chain of `sport_confidence.calibration_path_for`; 10-14..10-23 keep reading `.next.json`) | hockey section only: `fit_sport_confidence.py --sport hockey --before 2026-10-23 --league-rate-rule` (fit 2025-09-23..2026-09-23, 785,934 rows; holdout 09-23..10-23, 647,144 rows / 3,375 games; no season restart, no A7); new-market DC curves carried; basketball / volleyball / CS2 sections byte-identical to `.next.json`. Settled Superbet lines 09-29..10-21 (out of sample for both): log loss -0.00048 [-0.00062, -0.00033] (71,948 lines / 1,788 games; `handicap` alone +0.00224 [+0.00187, +0.00262] worse); confidence >= 0.70 -0.5 pp [-1.5, +0.5] -> -0.2 pp [-1.2, +0.8], difference +0.30 pp [+0.13, +0.49]; history holdout +0.00003 [-0.00002, +0.00008], >= 0.70 +0.8 -> +0.9 pp. Pre-registered `T-HOCKEY-REFIT-1024` (PROPOSED) | DB copy `data/refit_2026-10-23/sp.db` deleted; rows / comparisons kept in `data/refit_2026-10-23/`; `docs/sofa/history/REFIT_HOKEJ_SIATKOWKA_2026-10-23.md` |
| basketball period curves 2026-11-05 | staged 2026-11-05, read from 2026-11-06 00:00Z (`config/sofa_sport_confidence_calibration.next.2026-11-06.json`) | 15 basketball period keys (h1 / h2 / quarter total OVER / UNDER, handicap TEAM, team_total OVER / UNDER) from `fit_sport_confidence.py --sport basketball --before 2026-11-06 --bb-period-market-lines on` (A7 cache, 5,910 games with lines, 1,564,738 fit rows); the rest of the file = `.next.2026-10-28`; keys not admitted (read under line evidence, `require_admitted=False`) | DB copy `data/refit_2026-11-05_replay/sofa_copy.db`; candidate and control arm `data/refit_2026-11-05_replay/bb/`; section (a) "Basketball period curves" |
| football simulator curves 2026-11-06 | written 2026-11-06, read only under `FOOTBALL_SIM` (from 2026-11-06 17:30Z, moved by the operator from 11-07 00:00Z; `football_sim_curves.for_day`) | `config/sofa_football_sim_curves.json`: the 9 simulator keys (11 direction curves + class `women`), `fit_football_sim_curves.py` on the simulator's walk-forward 2026-06-01..10-20 (40,025 matches, 2,681,246 rows; code d16ca339; params `config/sofa_football_sim_params.json`) | new file, nothing replaced; measurement caches `data/football_sim_2026-11-06/`; line backfill `data/line_evidence/football_sim_lines.jsonl.gz` |
| football season table per family 2026-11-06 | staged 2026-11-06, read from 2026-11-07 00:00Z (`config/sofa_confidence_calibration.next.2026-11-07.json`, dated chain) | the 11-06 17:30Z staged file + 4 candA refit curves (6 key paths) of table families; every other key that file's or the installed one's (`staged_change`) | arm A replay (`--form-table`) on `data/refit_2026-11-05_replay/sofa_copy.db`; candidate `candA/full.json`; selection `table_select.json`, gate `cross_perfamily_verdict.txt` |
| football / tennis replay refit 2026-11-05 (rules-only) | staged 2026-11-06, read from 2026-11-06 17:30Z (operator moved it into the built day; `config/sofa_confidence_calibration.next.json`, undated - see "The staged football / tennis chain" below) | 25 curve keys of 16 families + 13 score slices (section a); every other key byte-equal to the installed file (`staged_change`) | replay `data/refit_2026-11-05_replay/sofa_copy.db` (VACUUM INTO copy, 1,457,004 matches, 139.5M rows); candidate `cand/full.json`, verdict `rules_verdict.txt`, composer `compose_staged.py`, plan `plan_rules_score.json`; score slices `data/refit_2026-11-05_score/staged/`; installed file unchanged |
| vb "1.Set/Mecz" curves | 2026-11-20 (in the commit of the switch; read from 11-22 00:00Z only) | `config/sofa_vb_set1_match_curves.json`: `set1_match` SAME / SPLIT, rally walk-forward 2025-10-01..2026-09-28, hold-out in the file (`vb_set1_match_curves.holdout`) | `data/refit_2026-11-22_vb/` (DB copy `VACUUM INTO` 11-20 19:04Z, `fit/` rows, pickled history); new file, no backup needed |
| key-limited refit 2026-12-04 | staged 2026-12-04, read from 2026-12-05 00:00Z (`config/sofa_confidence_calibration.next.2026-12-05.json`, dated chain; base `.next.2026-11-09.json`) | 16 units of the keys whose SHEET centre changed on 12-04 (FOOTBALL_SAMPLE_WINDOW, TENNIS_GAMES_DECIDER_FORMAT), full fit on the new-rule replay; every other key the base file's; `fitted_from.key_limited_refit_2026_12_04` | `data/refit_2026-12-04/keys_copy.db` (APFS clone of `sofa_copy.db`, `VACUUM INTO` 12-04 17:59Z); scripts, A/B and verdict in `data/refit_2026-12-04/cache/`; report `docs/sofa/history/REFIT_KLUCZE_2026-12-04.md` |

**The staged football / tennis chain** (`confidence.calibration_path_for`, dated chain added
2026-11-06): a day reads, among the undated `config/sofa_confidence_calibration.next.json` and every
dated `sofa_confidence_calibration.next.<YYYY-MM-DD>.json` (`confidence.staged_calibration_paths`),
the one with the latest `effective_from` that both the day and the build clock have reached; none =
the installed file. A dated file whose `effective_from` disagrees with its name raises. Each staged
file is complete on its own (`tests/sofa/test_staged_calibration_complete.py`, parametrized over
every staged file: every key path of the installed file present, every key not named in
`staged_change.refitted_keys` / `added_keys` byte-identical) - so a dated file for a later day must
also carry the earlier staged day's changes it keeps. Today: `.next.json` (from 2026-11-06
17:30Z, moved by the operator into the built day) and `.next.2026-11-07.json` (the season table
per family, from 2026-11-07 00:00Z; 11-06 after 17:30Z still reads `.next.json`).
- **Never copy a staged file over the installed file** while a day before its start can still be
  rebuilt: CONFIDENCE re-reads curves on every rebuild, so the copy would re-curve those days.
  `--with-results` renders do not re-run CONFIDENCE. The installed file stays what the days before
  11-07 read; it is never edited for a later day.
- **The next refit for day D**: a new dated `.next.<D>.json` (installed file + 11-07's keys it keeps
  + its own, same completeness test), only for a D not yet built. `prepare_refit.py install` writes
  only the installed file and never looks at a staged file; `install_line_curves.py` refuses beside
  any staged file; `install_new_market_curves.py` merges into the installed file and every staged
  football file (never run it on the real config while a staged file carries keys the installed one
  must not get).
- **Simulator curves** (`config/sofa_football_sim_curves.json`) have their own dated chain
  (`football_sim_curves.path_for`, added 2026-11-09 for the schedule-term refit): a day reads the
  dated `sofa_football_sim_curves.next.<YYYY-MM-DD>.json` with the latest `effective_from` (name
  and field must agree) that the day and the build clock have reached, else the installed file;
  no undated `.next.json`. Staged: `.next.2026-11-09.json` (the schedule term's refit). `fit_football_sim_curves.py` defaults `--out` to the
  installed file - a refit passes `--out` into its scratch dir.
- **`--schedule-term`** (epochs.SCHEDULE_TERM replayed, 2026-11-09): `fit_double_chance_curve.py`,
  `fit_result_1x2_dnb_curve.py` (cache tag `|schedule_term`), `fit_incident_set_curves.py` (group
  `football_incidents`, first_goal only), `fit_football_sim_curves.py` (the 4 floor keys on the
  uncorrected centres) take it with `--db-path <copy>` (one calendar of every listed football
  event, `schedule_term.ReplayTerms` = SHEET's `side_features` + `fixture_term`);
  `fit_score_market_curves.py --schedule-term` refuses rows of the other rule. Recorded as
  `fitted_from.schedule_term` + `replay_rules.flags`; absent without the flag.

New-market curves of 10-15 (operator go 10-14 "zbudować krzywe dla tych
wszystkich rynków"; one-sided holdout gate, operator 10-14 18:55Z,
`scripts/sofa/new_market_gate.py`: fit before 2026-09-01, judged on
09-01..10-13; a key fails only if its curve overstates - n >= 300 holdout
forecasts at curve >= 0.70 and realised - curve >= -2 pp; understatement passes;
every "12" key refused by policy; sports' admission rule unchanged). Football /
tennis: `player_left_foot_shots_for` / `player_right_foot_shots_for` OVER,
`double_chance` OVER (+ `women:`), `first_goal` OVER, `penalties_total` /
`red_cards_total` UNDER, `set1_won_for` / `set2_won_for` OVER and UNDER,
`set_score` OVER (each + `tennis_women:`), `draw_no_bet` OVER / UNDER (+
`season_early:` and `women:` OVER). Sports: hockey `double_chance` /
`period_double_chance` TEAM, basketball `double_chance` TEAM, volleyball
`team_sets_exact` NO / `team_wins_set` YES, CS2 `rounds_handicap` TEAM,
`rounds_total` OVER, `team_rounds` OVER. Every other new key (1X2, "12", shots
outside the box / headed / on target, reds / pens OVER, basketball halves /
quarters, volleyball sets_count) has no curve. E2E copy of 10-14: +110 legs (DC
78, reds UNDER 12, pens UNDER 6, hockey DC 9, set winners 4, first goal 1), 0
lost, no common leg moved; 102 of the 110 at confidence below 1/odds (they pass
x >= 0.90); whether they beat the price is unmeasured.

Carrying separately fitted curves: `match_won_for` and every new-market key are
carried by a refit itself since 2026-10-16 (`fit_meta.carry_separately_fitted_curves`
in `fit_confidence`, `carry_sport_new_market_curves` in `fit_sport_confidence`;
listed in `new_market_curves_fitted_from`); before, a refit dropped them unless
carried by hand.

Sport curves: volleyball / CS2 = the installed sport file's (CS2's
B10 curve promoted 2026-10-14, bc69b56e); basketball = the staged `.next.json`
(A7 + hybrid); hockey = the 10-07 curve through 10-23, from 10-24 the
2026-10-23 refit (`.next.2026-10-24.json`).

Replay contents (`calibrate_from_cache.py`): football rating in the marginal
rows' centres (`--football-rating` with `--rated-scope --venue-prior
--game-state --rating-weight --season-phase`), tennis set ratings
(`--tennis-set-ratings`), B15 (`--opponent-correction`), starts-only players
(`--player-starts-only`), joints of cards_points / goals / corners /
shots_on_target (`--derived`; fitted, not read), cup strength, sample cup
strength, tennis sample scope, the three stretches. Tennis neighbours are
`tennis_rating.AsOfRating` (best-of-five skipped); set bases replayed for
best-of-three only (`calibrate_from_cache.set_values`, `metrics.infer_best_of
== 3`; fix 2026-10-14 after 6,688 Grand Slam `sets_total` 2.5 rows with UNDER
realised ~0); SHEET refuses `sets_total` not known to be best of three
(`BEST_OF_FIVE_NOT_MODELLED`, `run_sheet.format_bound_refusal`). Not replayed:
tennis tier / ladder priors, men's friendlies (851).

Backups: `config/backup_2026-10-05`, `config/backup_2026-10-06_sport_calibration/`,
`config/backup_2026-10-08`, `config/backup_2026-10-09`, `config/backup_2026-10-14`
(before the 10-13 refit), `config/backup_2026-10-15` (before the 10-14 refit,
with the removed `.next.json`), `config/backup_2026-10-15_new_markets/`,
`config/backup_2026-10-15_bb_a7_hybrid/`, `config/backup_2026-10-16` (before the
cup-strength refit), `config/backup_2026-10-16b`, `config/backup_2026-10-18`
(before refit 2026-10-17), `config/backup_2026-10-18_line_curves/`.
`data/refit_2026-10-17/sofa_replay.db` is the DB the installed football /
tennis curves were fitted from (`fitted_from.db_path`) - keep it. There is no
full copy of `data/sofa.db` on disk: the operator deleted
`data/backup_2026-10-05/sofa.db` and the replay DB of `data/refit_2026-10-16b/`
on 2026-10-19 (disk cleanup); the replay DBs of `data/refit_2026-10-16/` and
`data/refit_2026-10-14/` went 2026-10-16 (logs / manifests of all kept). The
day-by-day rows of the fits (`*_history_fit` / `_holdout.jsonl`) are kept only
in the newest two `data/line_evidence/rows_before_<d>` (older ones keep
`*_superbet_settled.jsonl`).

## (d) Measured and declined - do not re-propose without new evidence

- **Stakes term in the model, every sport (pre-registered 2026-11-18, operator
  11-18 "ruszaj ze wszystkimi krokami")**: per-side stakes state (MUST_WIN incl.
  NEED_POINT / ALIVE ref / SECURED / DEAD, rebuilt from results as of the start,
  frozen `stakes_state.py` sha 99e81fe7) as exp(t) on the centres. Football clubs
  (replay 2024-07..2026-11, dev to 2025-12): all 5 groups NOT_SUBMITTED on dev S4
  (S4 = validation log-loss Delta < 0 at the point estimate; the term frozen on
  exploration made validation WORSE in every group - Delta > 0: goals +2.0e-4
  [-10.1, +14.3]e-4, 1X2 +0.8e-4 [-1.5, +3.1]e-4, corners +1.2e-4, shots/SOT
  +12.4e-4, cards/fouls +28.0e-4; the intervals are descriptive, not the
  reason), exam tier never opened; hockey / basketball / volleyball all 6 groups NOT_SUBMITTED
  (after the 22/23 + 23/24 backfill); CS2 / tennis not feasible. K = 0, nothing
  installed. National teams: display flag only (`STAKES_GROUPS_FROM_UTC`).
  `docs/sofa/evidence/stakes_exam_football_2026-11-18.md`,
  `stakes_exam_sports_2026-11-18.md`, `stakes_exam_log.md`.
- **DEAD side -> more goals, football clubs (pre-registered 2026-11-19, spec
  9679350c; a LEAD - direction chosen after the 11-18 exploration, where DEAD
  went against the motivation hypothesis)**: t = own_DEAD + opp_DEAD on the
  goals centres (path i, goals_for / 1H / 2H + totals), K = 1, S5 at the frozen
  coefficient, P2 on touched rows (both written before validation). Validation
  Delta -0.000602 [-0.002420, +0.001172]; frozen goals_for own +0.2147, opp
  +0.1773. Exam 2026 (74,079 matches): **NOT_PASSED** - P1 -0.003482
  [-0.006203, -0.000764] p 0.0065, P2 / P3 / P4 / P6 pass, **P5 fails in the `tb`
  stratum only** (+0.00109 / row, upper +0.00399, 7,272 rows). Nothing
  installed; the 2026 y files are opened (access log). A further step is a new
  forward pre-registration on data from 2026-11-20, operator's call - never a
  re-run on 2026. `docs/sofa/evidence/stakes_exam_dead_goals_2026-11-19.md`.

- **Basketball goals step `alpha` 0.04 instead of 0.06 (item 5, 2026-11-06)**: chosen on raw p (interior optimum of the widened grid, report section 8), then (a) with its own curves on the hold-out 10-07..11-05: log loss +8.7e-4 [+4.3, +13.2], winner +41.7e-4 [+12.2, +70.6]; (b) Superbet lines from 10-18: all -4.4e-4 [-8.0, -0.7] (total -15.8) but winner +48.3e-4 [+1.2, +89.9]. Fails (a); `SCORE_ALPHA["bb_reg_for"]` stays 0.06. `data/refit_2026-11-05_replay/bb_alpha/measure_alpha.json`, `docs/sofa/evidence/refit_replay_2026-11-05.md` section 8.
- **Basketball season table in the score model (item 5, 2026-11-06)**: an as-of
  season-table term (`bet.sofa.season_table`: ppg / position / point-difference
  z-scores, shrunk n/(n+5), centre x exp(+-w d / 2); `score_model.SEASON_TABLE_W`
  stays empty) measured on the 30-day dev hold-out before 2026-10-07 (raw p,
  winner + total + handicap, 80-arm grid alpha x w, ladders read at the base
  arm's lines): every w > 0 is worse at every alpha, monotonically (alpha 0.06:
  w 0.02 +4.8, w 0.06 +23.4 [+12.0, +37.6] x1e-4 log loss; winner / handicap
  worst). Declined; the football table (`FOOTBALL_FORM_TABLE`) is a separate
  measurement. `docs/sofa/evidence/refit_replay_2026-11-05.md` section 8.
- **2026-10-31 second-price backtest -> one forward PAPER test** (operator's
  go 2026-10-31): Superbet price x bet365 fair p (Sofascore
  `/event/{id}/odds/1/all`, power removal) > 1 + t, every sport / family,
  dev 10-13..10-26, hold-out 10-27..10-30. No pre-registered cell held; the
  one dev cell with an untaxed CI above 0 - basketball full-game handicap,
  bet365 OPENING price, t = 0 - n 68 +25.3% [+0.4, +49.4] pre-tax / +10.2%
  [-11.6, +31.5] after tax; its hold-out run post hoc n 24 +36.9% [-5.2,
  +71.9] / +20.5% [-16.5, +51.2] (a suspicion). Frozen as
  `bet.sofa.paper_bb_handicap` (reproduces the backtest's 92 selections
  exactly), paper only - never a curve, a gate or a coupon leg; the forward
  data reads bet365 only as captured before tip-off (the backtest's
  post-match spread line was a look-ahead, its numbers may be optimistic); forward
  from 2026-11-01, judged once on exactly the first 300 selections in kickoff
  order, later ones apart (after-tax CI lower bound > 0, else dropped; the
  newest pre-start capture holding the spread, never an empty one - both
  fixed 2026-10-31 before the window): `T-PAPER-BB-HANDICAP-B365-OPEN`,
  `docs/sofa/evidence/paper_bb_handicap_preregistration_2026-10-31.md`.
- **family_record / family-on-plus selection removed by the operator
  2026-10-31** ("WYWAL TO Z TA RODZINA NA PLUSIE ... PIPELINE POWSTAŁ PO TO
  ABY GŁĘBOKO ANALIZOWAĆ I BAZOWAĆ NA STATYSTYKACH"): `bet.sofa.family_record`,
  `family_record.json`, the KUPON html's "rodzina na plusie" filter / tag / "x
  ≥ 1 i rodzina na plusie" button and the chat slip's tiers and family / sport
  shortfalls are gone (display / selection aid only, never a coupon gate:
  nothing that prints changed, no epoch). A slip leg's measured chance is now
  min(confidence, 1/odds for a `price_gap` leg; a builder leg marked by
  `price_gap.annotate`), one search over every leg. `T-FAMILY-SELECTION`
  WITHDRAWN; `measure_selection_walk_forward.py`, `measure_slip_chance.py`,
  `measure_slip_objective.py` deleted (their evidence docs in
  `docs/sofa/evidence/` stay as history). Do not re-propose a selection by a
  family's past record.

- **A promoted / relegated side's league "now" in the rating** (2026-10-29,
  `scripts/sofa/measure_rating_domain.py`, DB copy, awarded out, walk-forward
  one step ahead, Poisson log-loss per side, match bootstrap; select
  2025-07-01..2026-06-30, test 2026-07-01..10-28; candidate minus the modal
  365 d x 40 rule, + = worse). `RATING_DOMAIN_CURRENT_LEAGUE` (D = 60 d),
  test: goals_for all +0.0063 [+0.0056, +0.0072] (86,042), a side's first 20
  matches after its domain moved +0.0179 [+0.0158, +0.0199] (30,182), domain
  changed +0.0287; 1X2 moved20 +0.0174; corners moved20 +0.012; shots +0.03;
  cards -0.0017 [-0.0029, -0.0004] alone better; D = 30 / 90 alike. LINKED
  pairs rise 62.7k -> 74.5k. The modal grid: 180 d x 20 / 40 +0.0071 /
  +0.0065 (moved20), 365 d x 20 +0.0035, 730 d x 40 +0.0022, 365 d x 80
  -0.0001 [-0.0004, +0.0002]. The current rule is the best of the grid. Why:
  a promoted side's ratios were earned in its old league; the lag prices it
  through the league strength until they adapt (Arka - Stal cross-league is
  the rule working, not a defect). Code kept off (`RATING_DOMAIN_CURRENT_
  LEAGUE_FROM_UTC = None`).
- **A knockout shrink of the favourite's goal supremacy** (2026-10-29,
  `scripts/sofa/measure_cup_supremacy_shrink.py`, DB copy, KNOCKOUT +
  LINKED_BY_STRENGTH rating centres from 2025-07-01, awarded out;
  favourite's goals = underdog + T + k(s - T) above T, fitted to 2026-06-30
  by NB likelihood). Domestic cups: T 2.0, k 0.45 (8,508 train); out of
  sample 2026-07-01..10-28 (4,166 ties) goals_for -0.0020 [-0.0043, +0.0003],
  goals_total -0.0025 [-0.0061, +0.0011], 1X2 -0.0017 [-0.0038, +0.0002],
  favourite -2.5 -0.0011 [-0.0039, +0.0018] - every interval holds 0;
  international club cups (T 0.5, k 0.7, 554 test) worse, +0.0020..+0.0051.
  The bias itself stands out of sample (margin at s >= 2 -0.50 [-0.68,
  -0.30], N 908). Not switched; the price check on settled Superbet lines
  was not run (nothing to switch).

- football cup ties across a large tier gap "rated too shallow" (verifier
  2026-10-29: Prat - Athletic log gap -0.56, Ribadesella - Racing; Superbet's
  ladders steeper): not confirmed (read-only replay of
  `data/cache/football_history.pkl` as SHEET builds its book, KNOCKOUT +
  LINKED_BY_STRENGTH from 2025-07-01, 12,825 domestic cup ties, goals_for
  centre, match bootstrap). Realised minus predicted margin by predicted
  supremacy: 1.5-2 (Prat - Athletic's 1.69) +0.03 [-0.13, +0.19] N 1,204;
  >= 2 -0.46 [-0.58, -0.33] N 2,008 (total -0.56 [-0.67, -0.46]) - at the
  largest gaps the rating is too steep, not too shallow; slope 0.90
  [0.87, 0.94]; Copa del Rey alone N 108 -0.39 [-0.77, -0.01]. Our settled
  knockout legs with a strength gap >= 0.3 (2026 days before 10-29): 738 legs
  / 75 matches, hit minus confidence -0.001 [-0.042, +0.037] (printed 546 /
  55: +0.004 [-0.048, +0.051]); gap < 0.3: -0.058 [-0.090, -0.027]. If
  anything, a cup shrink of supremacy above ~2 goals - measured 10-29, no
  better out of sample (the entry above).

- football team-side legs against the opponent's concede profile (2026-10-29,
  after the operator's slips of 10-28: Panathinaikos corners over 3.5 - own
  9/10, Aris conceded it 3/10 - lost with 2; read-only,
  scratchpad `opp_concede.py`): printed football `corners_for` /
  `corners_1h_for` / `shots_for` / `shots_on_target_for` / `both_over_corners`
  singles 10-13..10-27 with WIN / LOSS, 2,314 legs / 615 matches; opp_rate =
  share of the opponent's last 10 competitive games with stats in which ITS
  opponent reached the leg's line. Flag opp_rate < confidence - 0.15: 411 legs
  (18%, ~27 a day) realised -4.8 pp vs confidence [-10.2, +0.3], -6.1 pp vs
  1/odds [-11.3, -1.2]; flagged minus unflagged -6.5 pp [-12.0, -1.0] vs
  confidence; own-sample control +0.2 [-8.5, +8.3]. **Not robust**: tertiles
  of opp_rate do not rise, the logistic term (logit(conf) + rate - conf) is
  +0.46 [-0.49, +1.31], the pooled effect is carried by `corners_1h_for` (71
  legs, -13.2 pp [-23.9, -2.5], one cell of ~30), `corners_for` -3.3 pp
  [-9.6, +2.8]. A suspicion: no gate, no removal; shown as the dossier's
  `style.matchup` and the KUPON html "zestawienie" tag. Re-measure out of
  sample (from 10-28) before any gate, `corners_1h_for` first. Operator
  2026-10-29: such a signal is never skipped - from reports of 2026-10-29 (moved from 10-30 by the operator) an
  analyst / verifier WATCH may rest on it (`RYNEK: ... k/n`, `context:
  "MARKET"`, share >= 0.25 below confidence or the < 50% possession bucket on
  >= 4 games; never NO_BET; `report_check`). No gate, no confidence change; the
  MARKET-tagged `removed_by_reads` legs graded in the ledger are the
  out-of-sample measurement (a removal of a leg that would have won costs its
  price) - audit them by tag before widening it.
- basketball player model, three corrections measured offline 2026-10-26 (operator: "wazne jest aby rozliczac rynki nba wszystkie"; `docs/sofa/evidence/nba_player_model_2026-10-26.md`): a **form term** (mean model residual of the last 5 games, slope +0.13 [+0.11, +0.14] on 255k test player-games, log-loss -0.0017, but NBA 2026-27 -0.06 [-0.15, +0.04], 41 games, and p >= 0.70 lines 372 -> 337), a **directional calibration** per market and side (test log-loss -0.0010, NBA 2026-27 +0.0026 with the CI off zero, Superbet lines no gain, UNDER >= 0.7 still overconfident) and a **top-up for movers** (own sample < 5 -> up to 20 appearances of the same player id for other teams: 59% of thin player-games priced, 94% in NBA 2026-27, beats the pool mean by -0.132 log-loss, but 0.663 vs 0.645 for normal p, and on settled Superbet lines log-loss 0.719 > 0.693). None installed. Re-measure with the same scripts when NBA 2026-27 has ~200 games (late November 2026), NBA and other basketball apart.
- the football / tennis curves refitted on the fuller history (2026-10-22/23,
  operator's go ~21:30Z "install where measurement shows improvement"; replay
  on the copy `data/refit_2026-10-22c/fb.db` with the installed flags plus
  `--closeness-stretch --player-coverage`: 1,302,366 matches / 127.0M rows vs
  1,282,317 / 121.9M of 10-17 - the backfill added +1.6% matches; no
  football-only fit exists, both sports fitted, tennis history incomplete):
  candidate fitted without matches / live rows from 10-18 vs the installed
  curve, history holdout 10-18..10-22 (1,712 matches, 302 football) log loss
  -0.4e-4 [-1.2, +0.4] (football -0.8 [-2.0, +0.5], tennis +0.3 [+0.0, +0.7],
  tennis_women +1.2 [+0.5, +1.9] worse); >= 0.70 realised - confidence +0.26
  -> +0.31 pp; settled Superbet lines from 10-18 by group: gated gap moves
  <= 0.17 pp, log loss intervals across zero for football. Not installed, no
  staged file, no epoch (`docs/sofa/history/REFIT_PILKA_2026-10-22.md`). The
  per-line curves are refitted by the same fit (43 / 76 keys unchanged) and
  were measured with it - no separate refit. A football / tennis refit is
  worth repeating only when the replay grows materially (the stats backfill
  reaching matches the replay lacks), or with referee / player share
  replayable;
- a goals_for dispersion fix and a refitted double-chance r (2026-10-22,
  pre-registered, history replay with today's centre - rating weight, goals
  stretch v2, season phase, cup strength - TRAIN 2025-07..2026-03, TEST
  2026-04-01..10-21, 164,251 matches): SHEET's goals_for NB is too WIDE, not
  too narrow (variance ratio 0.888 [0.880, 0.897], PIT tail mass 0.191);
  alpha + d (d -0.065) ladder log loss -1.39e-4 [-1.93, -0.86] raw but
  +0.38e-4 [+0.16, +0.64] after a calibration map, second test half +1.39,
  1X2 +1.53e-4 worse; DC r 21.4 -0.76e-4 [-1.69, +0.18], btts +25.7e-4
  worse. DC p on history realises ABOVE p at >= 0.70 (+0.5..+1.2 pp);
  goals_for after a map within ~1 pp (UNDER -0.81 pp). The live
  goals_for / double_chance gaps (DIAGNOZA 2026-10-22) are not the
  distribution's shape. Open suspicion: the goals_for centre under-shrinks
  (low centre sides +0.11 goals, high -0.05). Not installed, no switch
  (`docs/sofa/history/POMIAR_GOLE_DRUZYNY_2026-10-22.md`);

- the basketball curve refitted on the season-restart rule (2026-10-22,
  operator's go ~19:40Z with "install only if not worse"; `fit_sport_confidence.py
  --sport basketball --before 2026-10-23 --bb-freshness on --league-rate-rule
  --league-season-restart --market-lines data/a7_odds/basketball.jsonl` on the
  copy `data/refit_2026-10-22b/bb_refit.db`; fit 2025-09-23..2026-09-23): on
  settled Superbet lines 09-29..10-21 (152,276 / 2,229 games, p with the
  restart for both curves, both out of sample) log loss new - installed
  +0.00078 [+0.00065, +0.00093] (NBA, 8 games, +0.00075 [+0.00019, +0.00132];
  other +0.00078 [+0.00064, +0.00092]; h1_total +0.0068, h1_team_total
  +0.0043 worse, quarter_handicap -0.0012, h2_handicap -0.0010, total -0.0003
  better); confidence >= 0.70 -11.8 pp [-15.2, -8.2] -> -11.9 pp [-15.3, -8.4]
  (NBA +2.4 -> +2.0 pp, 139 lines); history holdout 09-23..10-23 -0.00008
  [-0.00011, -0.00005] (NBA 14 games -0.00001 [-0.0005, +0.0006]). Same
  picture as the 10-16 full-cache refit: a newer window worsens the half /
  team-total families. Not installed, no epoch; a key-subset hybrid would be
  chosen after the result (`docs/sofa/history/REFIT_KOSZ_SEZON_2026-10-22.md`).
  (Since 2026-10-23 a dated staged file `.next.<YYYY-MM-DD>.json` carries a
  later day's sport curves without promoting `.next.json`.);
- the volleyball refit on the fuller history (2026-10-23, `--before
  2026-10-23 --league-rate-rule`): settled Superbet lines 09-29..10-21 log
  loss -0.00080 [-0.00137, -0.00023] (18,210 lines / 922 games), >= 0.70
  -6.9 -> -6.4 pp (+0.56 pp [+0.50, +0.63]), holdout -0.00013 [-0.00028,
  +0.00002] - but the whole gain is `set_winner` (-0.0063), a settled-only
  family (`settled_only_families`) refitted from our settled lines
  09-29..10-09; with the history-fitted families alone -0.00003 [-0.00046,
  +0.00041], and the refit would add three curves from our days alone
  (`set_points_total` OVER, `set_points_odd_even`). Not staged (hard rule:
  our settled days are an audit, never a curve's source). Both curves
  overstate `points_handicap` (-26 pp, 251 lines) and `points_total` (-22 pp,
  53 lines) at >= 0.70 - `measure_sport_curve_swap.py`'s own verdict
  `install: false` (`docs/sofa/history/REFIT_HOKEJ_SIATKOWKA_2026-10-23.md`);
- the league-rate season restart for hockey and volleyball (2026-10-22, both
  sides at the fast step, K 10, the basketball walk-forward's method): hockey
  +0.0005 [+0.0002, +0.0009] log loss per line on 6,169 games (2026-09.. start
  +0.0022 [+0.0013, +0.0032]), volleyball +0.0012 [+0.0005, +0.0020] on 5,373 -
  their league levels do not drift between seasons; the level-only form was
  not measured for them
  (`docs/sofa/history/NBA_SEZON_STAWKA_LIGI_2026-10-22.md`);
- a footballer's line-evidence offset measured only on lines with curve x odds
  >= 0.90 (2026-10-16, walk-forward 10-12..10-15): dropped legs not measurably
  worse (-7.3 pp [-22.2, +7.3] vs -4.1 kept), acted on player_shots_for alone
  and raised tackles - the shape of the 10-12 per-bin offset
  (`docs/sofa/evidence/player_line_evidence_2026-10-16.md`);
- football "&" result markets (result & goals, result & BTTS, goals & BTTS, DC
  & goals other than 12 & over / 1X & under) - overstate or never reach 0.70;
  the favourite's European handicap (-5.2 pp); goals parity, exact goals, a
  side's goal intervals (never 0.70); total goals interval (passes, 0 legs clear
  at Superbet's prices); copies of read markets ("Każdy wygra seta", "Dokładna
  liczba setów", "liczba setów 1.5": same event, 1-3% better price in ~8% of
  pairs, no new leg) (`docs/sofa/evidence/football_score_markets_2026-10-16.md`);
- a second coupon or a variant (operator: one coupon, many sports);
- a 0.80 confidence floor (operator: "many options");
- current-season-only samples (worse on every metric); same-competition
  samples for corners / fouls / shots / cards (no gain) or for knockouts (worse);
- trimming national-team samples to 180 days (worse log-loss);
- blending the price into confidence or gating on disagreement with it
  (disagreement is an anti-signal; every weight moved to the price only copies
  the price) - the price-band cap is not a blend: it only lowers, only where a
  band's settled lines measured below the curve (operator 2026-10-07);
- league selection / gate tuning (anti-selects out of sample);
- (2026-10-08, out of sample on the history) hierarchical / empirical-Bayes
  pooling of team and league effects (+3.1e-4 log-loss vs fixed K); a t copula
  or per-league-class correlation for joints; Dixon-Coles and bivariate Poisson
  for goals (rho -0.013, kappa ~ 0); zero-inflated NB, empirical and mixture
  families and per-team dispersion for counts; beta / isotonic / spline
  calibration instead of buckets (-7e-4, ECE no better); a lower credible bound
  on p; a surface-hierarchy or serve/return tennis model; exponential-decay
  memory (half-life 180 d);
- re-ranking peer legs by own-sample size, hit rate, near misses, venue, recent
  form, tournament popularity / reserve / women / cup flags (2026-10-08: no
  out-of-sample gain on 62k legs);
- (2026-10-12, walk-forward on printed legs 10-09..10-11) a stricter price-band
  cap (to the cell's realised rate whenever lower): dropped 15% of legs which
  had not done worse (ROI -0.6% vs -4.4% kept), barely moved the over-price gap;
  an offset per confidence-minus-price bin: half the correction, dropped legs
  not worse either - flagged instead (`price_gap`);
- (2026-10-12 night, `measure_sport_guard.py`, walk-forward on the measured
  sports' settled lines 10-07..10-11; 1,885 would-print lines / 536 games) a
  per-key p-bucket cap for hockey / basketball / volleyball / CS2: point cap
  dropped 135 lines not worse (ROI -4.7% vs -5.4% kept); Wilson cap dropped 8
  that all won. The sports' overstatement is a curve question (basketball's
  history curve read 0.762 on lines realising 0.615, -14.6 pp [-19.6, -9.6]
  before the offset; hockey calibrated);
- `FOOTBALL_LEAGUE_RATE_RULE`, hockey / volleyball / CS2 / plain-basketball
  refits, full-cache basketball A7, hockey A7, tennis serve curves and aces
  correction, the tennis serve exposure arms - section (b);
- CS2 map total from the round race vs base rate: zero on the history; operator:
  do nothing (2026-10-19, `scripts/sofa/measure_cs2_map_total_race.py`).

### Football simulator keys below 0.70 (measured 2026-11-06, declined)

`htft`, `result_1h`, `result_2h`, `higher_scoring_half`, `team_scores_both_halves` OVER, `btts_any_half` OVER, `first_goal_1h`: a 0.60 floor measured with the frozen rule of `football_sim_floor_2026-11-06.md` - each under n_min (0-18 legs in the 0.60-0.70 band after every gate in 17 days), so no floor. Re-measure only on a longer window of the simulator's own settled rows.

### Line-evidence gap offset: K, family pool, no offset, no band cap (measured 2026-12-07)

Question: do the curves + PRICE_GAP_OFFSET cut good legs? Pre-registered
(`data/refit_2026-12-07/PREREG.md`), read-only, `measure_offset_gap_k.py`: the exact
`line_evidence.fit` inputs of the 12-07 morning fit (reproduced: 650 keys, 0 differences),
fit < 11-07, test 11-07..12-06 (30 days, 1.98 M lines, 22,454 games; curves out of sample),
K chosen on 10-24..11-06; robustness T2 11-21 (16 days) agrees. **The offset does not
over-cut**: football by gap bucket 1-4 after the offset +0.4 / +0.3 / +0.8 / +1.2 pp
(curve alone -1.4 / -5.1 / -7.8 / -15.2); key x bucket 1-4 cells off by CI 11 harsh / 10
lenient of 252; no offset (V3) worse log loss in football / tennis / hockey, entering legs
-6.8 pp [-7.7, -5.9]. The real under-statement is bucket 0 (d < -0.05, offset 0 by rule,
+3.6..+4.2 pp) - raising it would let the price raise a confidence: not proposed. K = 800
(V1, grid edge) PASSED formally, log loss -0.00014 [-0.00017, -0.00012], >= 0.70 lines ~0,
~57 legs a day swapped each way at equal calibration - switched on by the operator's go
from 2026-12-08 00:00Z (section (a), "Line-evidence gap offset K 800"). Family pool (V2 / V2K) worse. Band cap off (V5) NOT_PASSED
(bb / CS2 / vb entering legs -12..-16 pp); in football the capped legs realise at their
confidence (-0.7 [-1.9, +0.6], T2 +0.3 [-1.1, +1.7]; ~200 legs a day) - a lead needing its
own pre-registration. Cards OVER bucket 4 (Barcelona - Celta 12-05): 19 train / 29 test
lines, noise. Side: volleyball key offsets drive low-curve lines to 0; basketball printed
-6.3 pp [-11.2, -1.4]. `docs/sofa/history/POMIAR_OFFSET_GAP_K_2026-12-07.md`,
`tests/sofa/test_measure_offset_gap_k.py`.

### Edge over the de-vigged price and CLV pockets (measured 2026-11-20, none)

Every printed single 10-13..11-19 (13_results grades, taken odds), edge = win - Superbet's
de-vigged p at the taken odds, CLV = taken odds x de-vigged close - 1; cells sport x market|DIR x
competition x band (conf - 1/odds) x hours from first print to start x (conf > fair p); frozen
protocol `264e4521` (f28cd71c), dev 10-13..11-09, hold-out 11-10..11-19, Bonferroni over the dev
candidates. 596 dev cells n >= 300: 20 above zero (chance ~15), none with 300 hold-out legs (the
international break); hold-out scan 110 cells, BH 0. CLV -3..-4% in every cell (= the margin, the
price barely moves: football +0.03%); legs with conf > fair p close WORSE in every sport.
Volleyball +2.7 pp over the fair p, ROI ~0 (a de-vig artefact lead). Two forward tests registered
(`T-PRICE-EDGE-CELLS-FORWARD`, `T-PRICE-EDGE-VB-RAW-FORWARD`, data from 11-21,
`measure_price_edge.py --forward`); nothing changes what prints
(`docs/sofa/evidence/przewaga_nad_cena_2026-11-20.md`).

### Schedule / fatigue context for counts and tennis (exam 2026-11-09, declined)

goals (path i: count centres x exp(t)) +0.000083 p 0.633, tennis_winner -0.001577 p 0.031 (Holm level 0.0167;
P5 failed), tennis_games_sets -0.013186 p 0.1175 - NOT_PASSED in the one exam (spec `87a5087f`); corners,
shots / SOT, cards / fouls, offsides, tennis serve stopped at the submission gates on dev
(`docs/sofa/history/STAN_KONTEKST_TERMINARZA_2026-11-09.md`). Re-propose only as a new pre-registered study
on data after 2026-10-20 (the exam window is spent).

### Neutral ground in football (measured 2026-11-24, declined)

Sofascore's `/event` carries no neutral-ground flag (`neutralGround` absent in all 74,653 cached payloads);
Godoy Cruz - Tristán Suárez (17488518, final in Córdoba, 2026-11-15) had no `event.venue` at all. Proxy
(event venue neither side's ground, other city): home GD +0.153 [-0.013, +0.325] (n 544) vs own ground
+0.311 (n 5,954); difference -0.159 [-0.330, +0.014] - includes zero; history listings carry no venue, so not
replayable. Nothing changed; `docs/sofa/evidence/neutral_venue_2026-11-24.md`.

### Football statistics markets at odds 1.5+ and the league effect (measured 2026-12-04, declined)

Every priced football statistics line 09-18..12-03 (no player props), odds >= 1.5: 530,774 lines / 9,101
matches, hit 0.375 = Superbet's de-vigged price 0.375, ROI -14.9% [-15.4, -14.4] before tax, -25.1% after;
median overround 8.5% (corners) .. 12.1% (saves). Best of ~150 cells: goal kicks total UNDER +5.4% [-1.8,
+12.5] (noise). League x market error of the fair price at the main line: dev -> hold-out persistence corr
0.041 vs permutation 0.031 (p 0.33); interleaved days give a persistent 2.5 pp [1.3, 3.4] (fouls 4.8,
offsides 3.4, cards / shots ~0) - real but priced in: the league mean vs line weighs -0.01 in a combined
logistic model, past league error lifts the hit 2-3 pp over the fair price, ROI -3.5..-6.3% before tax;
the model's top 5% on the hold-out -4.5% [-8.7, -0.2], -16.0% after tax. Our own p_central shows no
persistent league bias (dev -> hold-out 0.01). Only lead, chosen after viewing the hold-out:
fouls / offsides / goal kicks / throw-ins / tackles, one leg per match, hold-out 135 matches +9.9% [-6.1,
+25.6], -3.3% after tax -> paper test `T-LOWLIQ-STAT-FORWARD`, WITHDRAWN the same day before its
window (weaker definition). Follow-up (README section 7): the lead is our statistics, not the league
(league term alone picks nothing). Weight b of p_central next to the fair price at the main line, dev /
hold-out, both intervals above 0: fouls 0.48 / 0.53, cards 0.33 / 0.45, shots 0.28 / 0.35, goal kicks
0.29 / 0.66, red cards 0.62 / 0.70; ~0 tackles, throw-ins, SOT; offsides unstable 0.08 / 0.82. Rule
with dev-only weights (EV = blended p x odds > 1, one leg per match, odds 1.50-2.99): hold-out 434
matches +9.9% [+0.7, +18.9] before tax, -3.3% after; dev in-sample +5.2%; reverse (hold-out weights on
dev) -0.3% - mixed. Paper test `T-STAT-BLEND-FORWARD` from 12-05 (1000 matches, futility at 500,
frozen `forward_blend.py`). Tax is paid once a slip: a 2-/3-leg AKO clears it if the per-leg ROI
before tax is >= +6.6% / +4.4%. Cheap checks (README section 8): weekly walk-forward -3.6% [-7.9, +0.5]
(-7.4% before 11-11, +8.5% from 11-11; edge appears in November in table and non-table markets alike,
cause unknown); goals placebo b ~0, rule -14..-36%; same-day legs independent (ratio 1.02), AKO realises
0.88(1+e)^n - 1 both ways. The coupon's confidence keeps 10-25% of p_central's log-loss gain over the price
in stat families (fouls 0.41 vs 3.52 per 1000 rows, shots 0.41 vs 2.29, corners 0.03 vs 0.32; goal kicks
~90%); conservative at >= 0.70 (hit - conf +1..+4 pp) - a ranking loss, not a safety defect; candidate
measurement: per-family weight instead of the fixed price-gap offset (replay + go). Grading vs Superbet
never verified except cards; goal kicks / throw-ins favour UNDER by 4-7.5 pp (possible counting difference);
the rule without them holds (+12.1% hold-out). Phase 0 across all sports (README section 9, run dates
10-31..12-03, log-loss gain per 1000 rows over the price, raw p vs confidence): information is lost only in
football fouls 3.52 -> 0.41, most cards 2.71 -> 0.02, shots 2.29 -> 0.41, corners 0.32 -> 0.03 and
basketball steals 4.66 -> 1.20, quarter total 2.13 -> 0.37, total 1.23 -> 0.00, team total 0.94 -> 0.00;
hockey, tennis, volleyball, CS2: raw p carries nothing beyond the price in any family. Most of these legs
never reach 0.70 (only shots 2,398 and corners 20,642 rows), so a confidence fix touches the coupon only
there. Correction (same day, `docs/sofa/evidence/statystyka_2026-12-04/conf_info.md`): the phase-0 join lost
every sport row without a line (volleyball winner / set_winner among them) and skipped 10-31; re-joined
and measured out of sample (days 11-10..12-03) only offsides (raw +4.77 [+1.26, +7.95], confidence +1.05)
and NBA player fouls (raw +8.25, confidence keeps +7.55) are significant; volleyball winner raw +2.40
[-2.54, +7.65]; at p >= 0.70 nothing - see "Statistics-first run 2026-12-04" below.
Nothing changed; `docs/sofa/evidence/rynki_statystyczne_ligi_2026-12-04/README.md`.

### Statistics-first run 2026-12-04: measured and declined (or not yet)

Evidence `docs/sofa/evidence/statystyka_2026-12-04/`; gate as in (a) "Statistics-first day".

- **Phase 0 corrected** (`conf_info.md` section 0): the phase-0 join of 12-04 lost every sport row
  without a line (pandas None -> NaN; winner, set_winner, 1X2, DC, exact_sets) and skipped 10-31;
  re-joined 465,014 sport rows (was 366,314; volleyball 39,985, was 15,037). Verdict unchanged:
  the confidence loses the statistic's information at the history curve's `realised_lo95` step,
  almost all of it in the pooled bucket 0.00-0.60, where no leg can print; in the print zone raw p
  adds nothing over the price out of sample and the confidence is calibrated or conservative. No
  candidate (per-family weight, bucket split, raw p blend) passed.
- **Grading vs Superbet** (`grading.md`): corners, cards points, red cards, goals agree on
  Superbet's own settled numbers (0.05-0.85% of rows change, no shift); fouls, offsides, tackles,
  shots, SOT, saves, 1H corners agree indirectly (line vs Sofascore distribution within +-2 pp).
  Throw-ins (and a little goal kicks) shift only in UEFA cups (-0.155 [-0.236, -0.074] vs leagues)
  - unknown which side, needs the operator's real settlements. No defect proven.
- **Football prior: running league rate vs SHEET's static baselines** (`trends_football.md` 8.2):
  better only for fouls (clean window fouls_total -52.1 [-66.5, -36.6]), mostly the partial-feed
  placeholder (fixed at once, (a)); monthly refit mixed. Fouls variant B (slope 0.5 toward the
  prior): with SHEET's prior worse, fouls_total +57.0 [+36.0, +78.1] (clean window +167.5).
- **Fouls re-measured after the partial-feed floor** (`trends_football.md` section 10,
  `data/stat_2026-12-04/fouls_remeasure/`; 953 history matches newly refused, 0 left as targets):
  the floor alone removed the live fouls bias and over-promise - clean window bias fouls_total
  +1.33 -> +0.13, fouls_for +0.67 -> +0.08; gap at >= 0.70 -1.36 -> +0.83 pp and -2.12 -> +0.29 pp.
  The running league prior was the defect's artefact: with live K / W it is now worse in all four
  fouls families (hold-out fouls_total +4.8 [+2.7, +6.9], fouls_for +12.7). Recipes declined:
  fouls_total (clean -17.2 [-37.2, +4.4], hold-out -26.7 - a forward-test candidate once the clean
  window grows), fouls_for (+6.7), fouls_1h_for (-0.6 [-6.7, +5.2]; keeps a -0.59 pp over-promise
  unrelated to the defect). fouls_1h_total passed and joined the window from 12-05 ((a)). Partial-
  feed fouls totals 6-14 stay unrefused (in November 13.7% of the 21 competitions' matches under 15
  fouls vs ~5% elsewhere) - no match-level cut separates them.
- **Window families not taken:** corners totals (full / 1H / 2H), cards_points_total, SOT,
  offsides_total, corners_for (CI includes zero); shots_total worse (+33.4 [+10.2, +57.4]).
- **Basketball** (`sports_models.md` section 2): BB_PACE (box scores) worse (other leagues winner
  +17.7 [+13.4, +22.3], margin +24.6), BB_PACE_LEVEL worse; alpha 0.08 for all - NBA totals
  +4.2 [+2.1, +6.3]; alpha 0.08 others / 0.06 NBA close (others winner -5.2, margin -4.9) but NBA
  Q1 / Q4 margin worse - needs a per-competition alpha (pre-register); NBA own noise moments too
  wide; NBA shares alone fail the test window. The candidate NBA shares + noise x1.1 is
  `BB_NBA_SHAPE` ((a) / (b)).
- **Basketball refit with BB_NBA_SHAPE, 2026-12-04** (`docs/sofa/history/REFIT_KOSZ_NBA_2026-12-04.md`;
  `data/refit_2026-12-04/nba/`): the installed composite (A7 base --before 10-14, totals --before 10-16,
  15 period keys --before 11-06) refitted on the 12-04 copy with the rule on, and a control arm with it
  off, all read on today's p (with the shape). Superbet's settled lines 10-18..12-03 (465,783 lines,
  5,478 games): refit - installed log loss +0.00028 [+0.00022, +0.00034], NBA +0.00029 [+0.00015,
  +0.00042] (314 games); history hold-out +0.00048 [+0.00035, +0.00061]; the control is as worse
  (+0.00027 / +0.00027 / +0.00048) - the loss is the refit of these windows on today's data, not the
  rule (on - off +0.00001 [+0.00001, +0.00002]). At >= 0.70 the installed curve over-promises on NBA
  lines (-7.3 [-14.1, -0.7] pp, 388 lines, before line evidence) - open question (e). Declined, as
  the 10-22 basketball refit was.
- **CS2** team K 48 with player K 24: map -0.37e-3 [-0.68, -0.05], match -0.70e-3 [-1.29, -0.08]
  (5,723 series) but chosen from a 10-arm scan and the early window (06-01..10-27) includes zero -
  pre-register, not today. `CS2_DECIDER_MAP_POSTERIOR` stays off (through the curve
  `map_team_rounds` -10.5 -> -11.5 pp).
- **Tennis** rating K x1.25: overall -8.2e-4 but TOUR men +15.0 [+8.7, +21.6] worse; ITF only
  x1.25 -9.8e-4 with TOUR women +13.2 worse - declined; lead: K by the player's tier profile.
  Aces (`TENNIS_ACES_OPPONENT`) re-measurable on 8,330 lines, not done.
- **Hockey, volleyball:** nothing beat the live estimator (volleyball's 16 pp gap gone; `winner` /
  `team_wins_set` curves' lo95 costs ~5 pp - a curve question, not the model).
- **NBA players:** a per-family calibration term a + b logit p (mixed, threes +6.0, rebounds +2.2
  worse) and a history curve for player keys (+5.4e-3 worse; legs >= 0.70 realise 0.608 at 0.756)
  declined.

### /kupon slip audit 2026-12-12: measured and declined (`docs/sofa/history/AUDYT_KUPON_2026-12-12.md`)

Train < 11-15, test >= 11-15, day-block bootstrap; all epoch groups pooled (a dependence / selection
check, not a ledger result). Nothing installed.
- **Leg correlation:** residual rho same day +0.001, same competition + family +0.003 (265k legs);
  /kupon-like random slips hit = product of confidences (2 legs +0.008 [-0.002, +0.017], 3 legs
  +0.006 [-0.007, +0.016]); product^a fit a = 0.95 / 1.00, test log loss unchanged; diversifying
  families / competitions / directions no gain - declined.
- **Chance rule:** 0.5 conf + 0.5 de-vigged price +0.0003 [-0.0002, +0.0007] log loss, price alone
  worse (+0.0017) - min(confidence, 1/odds) stays. Gates overround < 0.06, sample_hit vs confidence,
  odds band, leg count 2/3/4 for ~2: no pass (2 > 3 < 4 not monotone). Leads only (test split, no
  train check): model_p within 0.10 of sample_hit +0.008 [+0.001, +0.016]; price_gap legs +0.029.
- **Price drifted out > 2% by the close:** hit 0.733 vs confidence 0.782 (train, n 4,330), 0.742 vs
  0.769 (test, n 8,086) - confirms /kupon's existing "fresh price rose > 2% -> out" rule.
- **Confidence 0.70-0.90 / odds 1.12-1.45:** football 0.777 -> 0.782; AUC within odds band 0.51-0.52
  in every sport (the ceiling of leg selection). Basketball over-promises: 0.736 -> 0.660, -7.6 pp
  [-13.6, -3.1] (n 438), side markets (winner T2, double chance, 1x2, h1_dnb); logit offset -0.30
  fitted < 11-20: test log loss -0.017 [-0.039, +0.004] - not passed; re-measure at n >= 300 test
  legs. Hockey period_total_p1 OVER +0.08: -0.0018 [-0.0039, -0.0000] - candidate key for the next
  sport refit. Small player families tackle / assist / foul ECE 0.06-0.08 (n 79-328).

### Metadata / player-impact study 2026-12-14 (measurement only; nothing installed, no switch)

25 pre-registered families (all sports; `docs/sofa/evidence/meta_prereg_2026-12-14.md`, report
`docs/sofa/history/BADANIE_METADANYCH_2026-12-14.md`). Four reached the exam (freeze `539d3ac0`): F8, F10, T2, V1 -
all NOT_PASSED (F8: P1 p .047, P2, P5; F10: P1, P3, P5, P6; T2: P3, P4, P5, P7 though P1 passed; V1: P1, P5). The
other 21 were NOT_SUBMITTED on S-gates. Lineup metadata carries real signal at level U (B2 -1.43, F4 -0.0070 log
loss) that disappears at K (B2 -0.057, F4 -0.0002): the DB has no pre-match lineup / missingPlayers history. Open:
store Sofascore pre-match lineups / missingPlayers daily (measurement table only), re-measure K after ~2-3 months.
Do not re-propose a lineup-metadata or style / rest / pace feature without that history.

## (e) Open questions, not modelled yet, before the next refit

- **Track A items 2-3 pre-registered 2026-12-09** (T-TRACK-A-CENTRE-SHRINK-FORWARD,
  `scripts/sofa/measure_track_a_exam.py`, frozen md5 d94c01b4; `docs/sofa/evidence/tor_a_prereg_sciagniecie_srodka_2026-12-09.md`):
  team centre shrink c' = m + b(c - m) for corners / shots / SOT (7 families) and offsides
  c·def_opp^k (k 0.22 full match, 1.03 first half). Exam from 2026-12-10 per family at its min n:
  offsides_1h ~12-19, corners_for ~12-25, shots_for ~01-11, corners_1h ~01-17, SOT ~01-18.
  Open: the shrink reverses the supremacy (H1a) residual (s > 1 +1..+5%), so shrinking only the
  supremacy / opponent terms is a separate question, and offsides_1h_for's centre seems to have no
  opponent term at all (suspicion, unchecked in code).
- **Statistics-first run 2026-12-04 - open** (`docs/sofa/history/PLAN_STATYSTYKA_2026-12-04.md`,
  section "Zamknięcie"): (1) extra time - settled on 90 minutes from 12-04 ((a), operator); open:
  player props after extra time still grade on the whole match (does Superbet settle them on 90
  minutes? the operator's bet history), 434 ALL-only extra-time payloads stay ungraded (would a
  re-fetch split the halves?), and the cache replay reads ALL for these matches (511 of 49,049
  since 06-01, counts x1.32-1.54) - fix before the next full refit; (2) UEFA-cup throw-ins / goal
  kicks - needs the operator's real Superbet settlements (`grading.md` section 5); (3) the keys
  the day's switches move were refitted 12-04 evening: 16 football / tennis units staged for
  12-05, the other 17 units and the basketball refit declined ((c), (d)); the window families /
  tennis games keys still lack a full refit carrying both flags, and the NBA curve over-promises
  at >= 0.70 on today's p (-7.3 [-14.1, -0.7] pp on 388 Superbet lines before line evidence -
  watch the line evidence's NBA offsets); (4) `player_model.game_form` decides "NBA" before a
  game from both teams' newest non-friendly games - an October preseason game would be priced
  with the form pre-game and settled without it (pass the event's own competition when SHADOW
  has it); (5) `sheet_config` hashes `sofa_football_sample_window.json` on every day, so a
  rebuild of any older day notes `CONFIG_CHANGED` (cosmetic, SHEET kept); (6) the ~-0.3..-0.5
  game undershoot of tennis `games_total` in every tier (CH, TOUR without match tiebreaks) and
  the fouls_total recipe (clean CI crosses zero) - re-measure on a longer clean window.
- **Audit 2026-11-07 of the 11-06 changes - open, need a measurement or the
  operator** (`docs/sofa/history/AUDYT_ZMIAN_2026-11-06.md`): football sim
  multi-way markets (HT/FT, half-goal combos, `btts_halves`) skip the 15%
  margin rule as one-sided although Superbet quotes the whole outcome set
  (39 of 52 `half_goals_combo` legs on 11-06 at 15.2-16.9%); the sim floor
  rule (upper 95% >= 0, no margin) is lenient and measured on the last
  pre-start snapshot, not the print's prices; volleyball rally model: gender
  from history only (a pair with no history gets the men's side-out under a
  Superbet "(K)"), no minimum history (Kagoshima 3 matches, 6 legs on
  11-06), home edge +0.04 at neutral venues, best of 3 priced as best of 5
  (6 of 63.5k games), `points_total|OVER` / `set_points_total|UNDER` too few
  lines for their own offset (read the near-zero pool); line evidence for the
  35 season-table families is fitted on no-table p and applied to table p
  (only lowers); `fitted_from` of the staged `.next*` files does not record
  the flags the replaced keys were fitted with (recorded in
  `refit_replay_2026-11-05.md`); U3 / verify_legs read the line evidence
  installed now, not the build's (older, false findings on a re-audit after
  a morning refit); a per-set tennis leg on a match retired later is refunded
  whole - Superbet may settle a completed set (unverified offline).

- **Continental cups at a big rating-vs-market gap (2026-11-04)**: whole
  ladder, hold-out, D >= 1: 14 matches, -16.8 pp [-29.6, -3.8] against the
  price (printed 10 matches, -16.6 pp [-44.3, +7.9]) - a **suspicion**, not a
  measurement (`docs/sofa/evidence/rating_vs_market_disagreement_2026-11-04.md`);
  domestic cups the other way (printed +7.6 pp [-0.6, +16.3]). Re-measure at
  ~100 hold-out continental matches before anything; the annotation
  (`rating_market_gap`) is the only thing live.
- **Results awarded at the table in the football rating (2026-10-29)**:
  `AWARDED_EXCLUDED` drops them from the rating history too, but the rating
  read without them is no better one step ahead (+0.00011 [+0.00003,
  +0.00019] goals_for log-loss per side, `measure_awarded_scale.py`; a
  withdrawn side's forfeits may say something about it). The samples' part is
  correctness (SETTLE never grades one); whether the rating should keep them
  is open - a measurement on the price, then a decision.

- **NBA player lines (2026-10-26)**: why no leg prints (p sits at the median by the book's construction, new markets have ~25 games of lines, p overconfident in the top buckets) is in `docs/sofa/evidence/nba_player_model_2026-10-26.md`; open: re-measure at ~200 NBA 2026-27 games; NBA-specific calibration term; a box that sums to the score +-1 point (Milwaukee - Chicago 10-23, 494 lines ungraded; today refused by design); `NOT_IN_HISTORY` outside the NBA.
- **Open checks on new data**: `T-PEER-CHOICE-edge`,
  `T-LINE-CURVES`, `T-PLAYER-SAMPLE-GATES`, `T-SCORE-MARKETS-superbet`,
  `T-CS2-SERIES-ROUNDS-superbet`, `T-TENNIS-SERVE-MARKET-LINE`,
  `T-TENNIS-SET-GAMES-OVER`, `T-TENNIS-ACES-SETS-EXPOSURE`, `T-RED-FLAG-SCRIPT`,
  `T-A2-league-rate-refusals`, `T-A4-bucket-deff`, `T-IDENTITY-unexplained`.
- Volleyball overstates ~16 pp at confidence >= 0.70 with either curve (-15.4 pp
  [-24.4, -6.8] new); basketball printable gap -16 pp - curve / line-evidence
  questions.
- Basketball period spread by league (2026-10-22, not switched): NBA
  quarters / halves read 2.5 / 1.4 pp overconfident out of sample at curve
  >= 0.70 while other leagues read +0.9 / +1.2 (NBA quarter-side residual SD
  5.98 vs the pooled 5.20, `bb_sd_level_power` 0); the season restart leaves
  it (NBA printable rows -2.0 pp both arms). A level-scaled spread was
  declined 2026-10-03 on pooled windows; a per-level or per-pace spread
  needs its own measurement and switch
  (`data/refit_2026-10-22/nba_measure/nba_measure.md` section 2).
- A basketball refit on the season-restart rule: done with the operator's go
  2026-10-22 and NOT installed (section (d)); the installed curve (10-14 A7 +
  10-15 hybrid) stays, p moves by the rule from 10-23.
- `fit_confidence` reads every `sofa_settled_row`, live rows included: a market
  the replay never prices (tennis serve points, per-set aces / double faults,
  tiebreaks) gets its curve from our settled days alone - against "curves
  from the history". The installed file carries such keys from earlier
  refits; the 2026-10-22c candidate froze them to the installed values
  (`data/refit_2026-10-22c/freeze_live_only.py`). Hardening item: exclude
  live rows from the fit, or freeze those keys in the tool.
- Football staging exists: `confidence.calibration_path_for` reads the staged
  chain (`.next.json`, dated `.next.<YYYY-MM-DD>.json`) from each file's
  `effective_from` (CONFIDENCE, `fit_line_evidence`); `run_coupon.py` (06) reads
  the installed file; `install_line_curves.py` refuses beside any staged file.
- Superbet's game count of a tennis match tiebreak.
- Line-evidence offsets of repriced families moved <= 1.3 pp a day over
  10-09..10-12 (stable); tennis `games_won_for` OVER offsets (-8.5 men, -12.1
  women) were measured on old-estimator rows while the new rows are calibrated
  (-0.2 pp, n 117) - over-lowered, a candidate once a walk-forward has the days.
- Best-of-five `games_total` / `games_won_for` replay samples are not
  format-scoped (measure before a fix).
- Abandoned match (Regulamin 5.D.5: a market decided at the interruption
  stands, the rest void) not graded yet.
- Football props (2026-10-15, 10-12..10-14): curve calibrated (-2.1 pp [-6.9,
  +2.7], 319 lines / 51 games), ROI -16.5% at Superbet's short prices
  (`docs/sofa/evidence/football_props_2026-10-15.md`).
- **Before the next refit**: measure the tennis games population of replay
  matches without `/statistics`; carry the men's friendlies (851 rows in the
  goals fit, variant C, the as-of 851 prior); every refit replays every rule
  the installed curves carry (`fitted_from.replay_rules.flags` of
  `config/sofa_confidence_calibration.json`: the 10-16b flags `--cup-strength
  --sample-cup-strength --tennis-sample-scope` plus `--goals-stretch
  --count-stretch --player-stretch`); never the serve flags (section b).
- **Measured for the next refit** (2026-10-12 night,
  `docs/sofa/history/RAPORT_NOC_2026-10-12.md`): football DNB / DC / 1X2 from
  the pure rating centre with NB r ~7 (skill 11.7 / 6.2 / 6.4%; a history curve
  over-states the season start by 2.4-4 pp - needs a season-phase term; UNLINKED
  stays refused); football BTTS has no skill vs the league base rate, parity and
  exact score never reach 0.70 (`measure_football_result_model.py`,
  `measure_tennis_outcome_model.py`).
- **Not modelled yet** (operator 10-07: every market that could win, each
  through a curve and its own Superbet lines): BTTS alone, half-time /
  full-time and half-result markets, Superbet's `;` combinations, tennis game
  order / points in a game / games parity (measured: never 0.70), CS2 round
  parity (OFFER's `unmapped_markets`, `market_coverage.md` labels each);
  derived football / tennis joints and women's tennis per-set markets above
  their measured range wait for 50 settled lines a bucket (`NO_LINE_EVIDENCE`).
- Unread markets' prices are recorded (`unmapped_prices/`, from 2026-10-14) for
  a later model's line evidence.
- **Data-coverage audit 2026-10-23** (`docs/sofa/history/AUDYT_POKRYCIA_2026-10-23.md`;
  implemented `AUDYT_POKRYCIA_WDROZENIE_2026-10-23.md`, section (a) "Coverage audit
  2026-10-23"): on from 2026-10-24 00:00Z P1, P2, P3 (hockey, football), P4 (volleyball),
  P5, P7, P8, P9, P12, P13, P14. Still open: P3 basketball (measured worse; a refit on the
  any-team reader not run), P4 hockey / basketball (clean, out of scope - operator's
  call), P6 (measured worse), P11 (no NCAA basketball on Superbet; halves settlement
  missing), the football referee record (~half its matches; incidents backfill run).
  Volleyball QVL 2345 -> 39366: not a defect (no 25/26 season at the source).

## (f) Ledger epoch groups

Source: `audit_ledger.EPOCH_GROUPS`. The current rules apply from 2026-10-06; a
refit install or an epoch switch starts a new epoch; a switch moved into a
built day makes that day mixed - its own group, summed with neither neighbour.
Groups are never pooled.

| group (code) | days | why |
|---|---|---|
| "do 10-04" | < 10-05 | earlier rules; rows of variants retired 2026-10-05 whose code is gone (`wariant`, `multi`, `sport:<sport>`, `rule:<sport>`), kept as recorded, never rebuilt |
| "10-05 rano" | 10-05 rows not of epoch `stats_only` | the morning build before STATS_ONLY 07:15Z |
| "stats_only" | 10-05 (rebuild) .. 10-08 | stats-only coupon; current rules apply from 10-06; 10-08 built under the old estimator, never rebuilt, re-PDF'd or re-read after the 10-08 23:42Z install (PEER_CHOICE 08:10Z is annotation only) |
| "od 10-09" | 10-09 .. 10-11 | refit of 10-08 23:42Z effective 10-09 |
| "od 10-12" | 10-12 | player switches 00:00Z (ONE_SIDED_SINGLES, PLAYER_STARTS_ONLY, PLAYER_NAME_TOKENS, staged player curves); PRICE_GAP_FLAG 11:51Z annotation only |
| "10-13 mieszany" | 10-13 | refit 10-13 18:06Z, its switches and CS2 B10 / B12 from 18:10Z into the built day |
| "10-14 mieszany" | 10-14 | 00:00Z switches, refit 05:31Z and B15 05:45Z before the build; identity switches 11:30Z and new markets 14:20Z / 14:50Z into it |
| "od 10-15" | 10-15 | new-market curves 00:17Z, 1X2 / DNB and CS2 series rounds 00:00Z |
| "10-16 mieszany" | 10-16 | cup-strength refit 10-15 23:02Z, FOOTBALL_CUP_STRENGTH and BASKETBALL_DC_PAIR 00:00Z, refit 10-16b 04:02Z, SAMPLE_CUP_STRENGTH 04:10Z before the build; score markets / set complements 07:46Z into it |
| "10-17 mieszany" | 10-17 | stretches 13:37Z and refit 2026-10-17 19:13Z into it |
| "od 10-18" | none | holds no day |
| "10-18 mieszany" | 10-18 | LINE_CURVES 12:48Z into it |
| "od 10-19" | 10-19 .. 10-20 | LINE_CURVES from 00:00Z |
| "od 10-21" | none | holds no day (CS2_PLAYER_SHARE 00:00Z; CS2_PRICE_GAP 00:00Z annotation (+ read order); the seven football statistics switches 00:00Z and their curves (installed 10-20 ~22Z) - all in "10-21 mieszany") |
| "10-21 mieszany" | 10-21 | the "od 10-21" switches 00:00Z, then LATE_RESOLVE 08:48Z, SQUAD_SEARCH_RETRY (moved from 10-22 00:00Z) and ENTITY_MISS_PER_DAY 09:20Z into the built day (late fixtures reach the coupon after the first print); IDENTITY_GATE_PER_FAMILY 10:50Z (wider football samples, re-sampled open fixtures) |
| "od 10-22" | 10-22 | SQUAD_SEARCH_RETRY 00:00Z (more reserve / youth fixtures) |
| "od 10-23" | 10-23 | SPORT_LATE_WINDOW 00:00Z - a day's measured-sport legs run to D+1 05:00Z (the evening rebuild's), a scope change of the coupon; LEAGUE_SEASON_RESTART 00:00Z - basketball's league rate restarts after an off-season (basketball p moves) |
| "od 10-24" | 10-24 .. 10-26 | LIVE_ONLY_CURVE_REFUSED 00:00Z - 50 installed tennis curve keys fitted from live rows alone are not read (serve points, per-set aces / double faults, tiebreaks); the hockey refit of 2026-10-23 read from 00:00Z (`.next.2026-10-24.json`); the coverage audit's switches 00:00Z (P2 identity re-ask, P3 hockey + football any-team players, P5 football player slug, P1 ENTITY_CONFLICT sample cut, P4 volleyball query anchor, P7 CS2 unrated lineup rating, P8 name rules, P9 both-sides lists, P12 CS2 series-only `model_p` (evidence only), P13 volleyball golden set in the history, P14 tennis rating score winner) |
| "od 10-27" | 10-27 | the analyst audit's read scope (20 matches) and sourced removals |
| "od 10-28" | 10-28, 10-29 | confidence review: JOINT_FILLED_SIDE_CHAIN (R1), TENNIS_SET_HANDICAP_NEIGHBOURS (R2) 00:00Z, monotone basketball / CS2 curves (`.next.2026-10-28.json`) |
| "od 10-30" | none | holds no day (AWARDED_EXCLUDED 00:00Z falls in "10-30 mieszany") |
| "10-30 mieszany" | 10-30 | AWARDED_EXCLUDED 00:00Z - results awarded at the table out of football samples and the rating; PRICE_GAP_OFFSET 08:45Z into the built day (line evidence offset by d, football / tennis / hockey) |
| "od 10-31" | 10-31, 11-01 | PRICE_GAP_OFFSET from the day's start |
| "od 11-02" | 11-02 | READS_ON_REQUEST 00:00Z - /sofa-day prints without the analysts (reads only via /sofa-analyze, /kupon) |
| "od 11-03" | 11-03 .. 11-04 | SETTLEABILITY_DAILY 00:00Z - the NOT_SETTLEABLE list refitted every morning |
| "11-05 mieszany" | 11-05 | TENNIS_TOTALS_FLOOR moved by the operator into the built day at 17:05Z; legs printed before stay locked |
| "od 11-06" | none (11-06 became "11-06 mieszany") | TENNIS_TOTALS_FLOOR 00:00Z - tennis games_total / sets_total print from confidence 0.60 (operator 11-05); TENNIS_POINT_MODEL 00:00Z - tennis per-set games and serve counts priced by the point model with their own history curves (operator 11-05); basketball period curves on market-positioned lines (`BB_PERIOD_MARKET_LINES`, `.next.2026-11-06`: h1 / h2 / quarter totals, handicaps, team totals); all share the group (coordinator 11-05) - a later audit separates them by market family |
| "11-06 mieszany" | 11-06 | switches moved by the operator into the built day at 17:30Z ("WŁĄCZ JAK NAJWIĘCEJ RZECZY OD DZISIAJ"): the staged football / tennis refit (`.next.json` read from 17:30Z) and the other 17:30Z switches (their sections): FOOTBALL_SIM + FOOTBALL_SIM_FLOOR (football path markets from the minute simulator, 0.60 for four keys; line evidence was refitted at 11-06 17:34:29Z, just before the 17:34:52Z rebuild, so the late legs read the simulator keys' OWN offsets - fitted on lines of 10-14..11-05, the floor's hold-out window - not the pooled offset the evidence docs describe; audit 2026-11-07); VB_POINT_MODEL (volleyball rally model, its curves overlaid by the clock) and TENNIS_HANDICAP_POINT_MODEL (per-set handicap from the point model; the rebuild re-runs SHEET on the marker); legs printed before stay locked; summed with neither neighbour |
| "od 11-07" | 11-07 | the staged football / tennis refit (`.next.json`, effective_from 11-06 17:30Z, so from the day's start: 16 replay-refit families with the live rules + 13 score-market slices, no 1X2, no form table) and FOOTBALL_SIM (from 11-06 17:30Z, so from the day's start) - football path markets (HT/FT, half results, both halves, half goal combos ...) priced by the minute simulator with their own history curves (operator 11-06), FOOTBALL_SIM_FLOOR 0.60 for four of its keys (`floor_rule`); VB_POINT_MODEL (from 11-06 17:30Z, so from the day's start) - volleyball winner / handicaps / totals / exact sets / set winner / parity from the rally-point model with its own curves (`.next.2026-11-07`); TENNIS_HANDICAP_POINT_MODEL (from 11-06 17:30Z, so from the day's start) - tennis per-set games handicap from the point model; all share the group - a later audit separates them by market family; FOOTBALL_FORM_TABLE per family 00:00Z (moved by the operator from 11-09) - 35 football families read the goals rating with the season table (`form_table_p` "table"), curves `.next.2026-11-07.json` |
| "od 11-08" | 11-08 | SAME_EVENT_DEDUP 00:00Z - one leg per (match, event), two market names of one outcome print once (audit 2026-11-07); TENNIS_POINT_POOL_SPLIT (line evidence fitted for 11-08 on: the tennis pool without the point model's rows) |
| "11-09 mieszany" | 11-09 | SCHEDULE_TERM moved by the operator into the built day at 11:30Z (legs printed before stay locked; line evidence refitted after 11:30Z with the corrected p) |
| "od 11-10" | 11-10 .. 11-21 | CARDS_CLOSENESS_OFF from 00:00Z (cards out of the closeness term); SCHEDULE_TERM from the day's start - football 1X2 / DNB / DC / score / first goal / simulator path markets (not the 4 floor keys) read the rating goals centres x exp(schedule term), their curves `.next.2026-11-09.json` + simulator `.next.2026-11-09.json` (exam 2026-11-09: football_result PASS) |
| "od 12-26" | 12-26 .. | current; FOOTBALL_CORNER_COMBOS and TENNIS_AFTER_GAMES from the day's start; every other rule as "od 12-10" |
| "12-25 mieszany" | 12-25 | FOOTBALL_CORNER_COMBOS and TENNIS_AFTER_GAMES moved into the built day at 12:30Z by the operator's order (legs printed before stay locked; OFFER and SHEET re-run after it); the other markets' p did not move |
| "od 12-10" | 12-10 .. 12-24 | DERIVED_MARGINAL_CENTRES_V2 00:00Z - shots / fouls / offsides joints on the marginal centres with the key-limited curves of `.next.2026-12-10.json`; every other rule as "od 12-09" |
| "od 12-09" | 12-09 | every rule of "12-08 mieszany" from the day's start |
| "12-08 mieszany" | 12-08 | the "od 12-08" rules from 00:00Z, then the stat-market audit moved into the built day: TEAM_SHAPE_GATES THIN 15:00Z, LINE / MODE 15:20Z, EXTRA_TIME_SAMPLES 15:20Z (open football fixtures re-sampled and re-priced); RESOLVE stale-detail fix (correctness) |
| "od 12-08" | none | holds no day (its rules are in "12-08 mieszany"); PRICE_GAP_SHRINK_K_800, BB_PRICE_GAP_OFFSET and LINE_EVIDENCE_OFFSET_SCOPE 00:00Z (their sections); PLAYER_CENTRE_SHRINK 00:00Z - player_tackles_for centred on the shrunk mean (K 3, pool 1.3652) with its key-limited curves in `.next.2026-12-08.json`; every other rule as "od 12-05" |
| "od 12-05" | 12-05 .. 12-07 | FOOTBALL_SAMPLE_WINDOW from the day's start (five football families' centres from their own recipe, fouls_1h_total joins at 12-05 00:00Z); TENNIS_ITF_DECIDER and TENNIS_GAMES_DECIDER_FORMAT (12-05 00:00Z); the key-limited refit `.next.2026-12-05.json` (16 units, 12-05 00:00Z); BB_NBA_SHAPE (NBA quarter shares + noise x1.1); NBA_PLAYER_FORM (snapshot clock 12-04 14:45Z, no NBA player leg prints); every other rule as "od 12-02" |
| "12-04 mieszany" | 12-04 | FOOTBALL_SAMPLE_WINDOW moved by the operator into the built day at 15:00Z (legs printed before stay locked; open fixtures re-sampled and re-priced by the rebuild); BB_NBA_SHAPE at 16:30Z (NBA score-model legs of the sport day built after it) |
| "od 12-02" | 12-02, 12-03 | READ_REMOVALS_ANNOTATE 00:00Z - only a defect read / veto removes a leg, a judgement read stays printed as `read_flag`; every other rule as "od 11-22" |
| "od 11-22" | 11-22 .. 12-01 | VB_SET1_MATCH 00:00Z - volleyball "1.Set/Mecz" (230059) prints from the rally model with its own history curves (`config/sofa_vb_set1_match_curves.json`); every other rule as "od 11-10" |

There is no group "od 10-17": PLAYER_SAMPLE_GATES 00:00Z falls in "10-17 mieszany".

Boundaries are constants in `scripts/sofa/audit_ledger.py` (`*_MIXED_DATE`,
`*_EPOCH_FROM_DATE`); moving a switch must move its boundary.
