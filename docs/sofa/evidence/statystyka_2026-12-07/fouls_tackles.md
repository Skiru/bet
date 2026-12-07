# Faule i odbiory: skąd niedobór na drukowanych nogach i czy przepis środka pomaga (2026-12-07)

Pomiar tylko do odczytu (`data/sofa.db` w trybie `mode=ro`, bez sieci, bez etapów pipeline'u). Nic nie zostało włączone ani zmienione w `src/`, `scripts/sofa/`, `config/`, epochs ani testach. Skrypty i wyniki są w `data/stat_2026-12-07/`. Pre-rejestracja to `data/stat_2026-12-07/PREREG.md`, zapisana przed liczeniem kandydatów i przytoczona 1:1 na końcu.

## Werdykt

* **Niedobór na drukowanych nogach nie dotyczy drużynowych fauli ani odbiorów.** W dniach 11-07..12-06 nie wydrukowano żadnej nogi fouls_* / tackles_* drużyny. Wynik „faule −4,9 pp” i „odbiory −10,5 pp” z `POMIAR_OFFSET_GAP_K_2026-12-07` grupuje rynki po tokenie nazwy. Za tymi liczbami stoją **rynki zawodników** (player_tackles_for, player_fouls_for, player_fouls_drawn_for) i both_over_fouls, prawie wyłącznie OVER 0,5.
* **Przyczyna: środek, nie krzywa i nie dyspersja.** Środek rynku zawodnika to surowa średnia jego próbki: n ≈ 8 występów, bez priora (`NO_PRIOR`). Na wszystkich wierszach jest nieobciążony. Bramka druku (pewność ≥ 0,70 i x ≥ 0,90) wybiera jednak zawodników, których średnia jest przypadkiem wysoka, czyli działa przekleństwo zwycięzcy:
  * player_tackles_for: środek − wynik na wszystkich wierszach −0,04, na wierszach ≥ 0,70 **+0,30 [+0,19; +0,40]**, na drukowanych **+0,69 [+0,40; +0,95]**;
  * nachylenie wyniku względem średniej próbki wynosi 0,61 (czyste okno) i 0,58-0,71 w powtórce historii.
  * Krzywa na wszystkich liniach ≥ 0,70 jest skalibrowana: −2,7 [−6,3; +0,6] pp.
* **Drużynowe fouls_total, fouls_for, fouls_1h_for: NOT_PASSED**, także z czystym oknem wydłużonym do 12-06. fouls_1h_total (na żywo od 12-05) nadal spełnia bramkę.
* **Drużynowe tackles_for i tackles_total: bramka formalnie PASSED, ale nie zalecam wdrożenia.** Zysk bierze się z defektu feedu: w ok. 30% meczów historii suma odbiorów jest < 10. Na 20 rozgrywkach, w których Superbet wystawia odbiory (pełny feed), zysk znika. To sprawdzenie dodatkowe, spoza pre-rejestracji.
* **Skurczenie środka zawodnika do puli rynku: NOT_PASSED z jednego warunku, kalibracji przez zainstalowaną krzywą.** Prognoza liczby jest wyraźnie lepsza poza próbą (log score czyste okno −257 / −451 ×1e-4, CI z dala od zera). Zainstalowana krzywa była jednak dopasowana do nieskurczonego p, więc po zmianie zaniża pewność o +3,05 / +6,34 pp. Wymaga to refitu krzywych ograniczonego do tych kluczy, zanim kandydat będzie mógł przejść.

## 1. Diagnoza (11-07..12-06)

Źródła: `printed_legs.py` (11_coupon.json singles + 13_results.json), `diag_collect2.py` (08_refusals.json, wszystkie wiersze z p i pewnością, + `sofa_settled_row`), `diag_analyze.py`, `diag_centre.py`, `diag_sheet_centre.py` (środki z 05_sheet.json). Brak 11_coupon.json dla 11-07, 11-08 i 11-14 (pliki skasowane 11-19).

### 1.1 Które klucze niosą niedobór (wiersze rozliczone WIN / LOSS, luka = trafienie − pewność, CI bootstrap po meczach)

| klucz | wszystkie ≥ 0,70: n / luka pp | drukowane: n / pewność / trafienie / 1/kurs / luka pp | ≥ 0,70 niedrukowane: luka pp |
|---|---|---|---|
| player_tackles_for OVER (185 z 193 przy 0,5) | 756 / −2,7 [−6,3; +0,6] | 141 / 0,771 / 0,660 / 0,842 / **−11,1 [−18,7; −2,7]** | +0,2 [−3,8; +3,8] |
| both_over_fouls OVER (6,5-8,5) | 168 / −0,8 [−7,3; +5,7] | 71 / 0,741 / 0,704 / 0,797 / −3,7 [−14,7; +6,4] | +8,0 |
| player_fouls_for OVER 0,5 | 314 / +3,8 [−1,1; +8,2] | 16 / 0,721 / 0,562 / 0,781 / −15,8 [−40,7; +8,9] | +4,3 |
| player_fouls_drawn_for OVER | 634 / −2,8 [−6,0; +0,5] | 25 / 0,757 / 0,840 / 0,823 / +8,3 [−8,2; +20,3] | −2,5 |
| fouls_* / tackles_* drużyn | ≤ 75 wierszy ≥ 0,70 na klucz | **0** | — |

player_tackles_for OVER 0,5 w kubełkach x = pewność × kurs (wiersze ≥ 0,70):

| x | n | średnia próbki | wynik (średnia) | trafienie |
|---|---|---|---|---|
| < 0,80 | 67 | 1,40 | 1,64 | 0,776 |
| 0,80-0,85 | 279 | 1,56 | 1,49 | 0,724 |
| 0,85-0,90 | 231 | 1,82 | 1,41 | 0,745 |
| 0,90-0,95 (drukowane) | 166 | 2,01 | 1,40 | 0,657 |

Im bardziej nasza średnia przewyższa to, co mówi cena, tym niżej wypada wynik. Wybrani zawodnicy odbierają nie więcej niż przeciętny zawodnik (1,40 wobec 1,48 na wszystkich wierszach).

### 1.2 Środek wobec wyniku

* player_tackles_for: środek = średnia próbki (`NO_PRIOR` na 4 067 / 4 067 jednostkach). Środek − wynik: wszystkie −0,043 [−0,097; +0,007], ≥ 0,70 +0,297 [+0,191; +0,403], drukowane +0,689 [+0,402; +0,954].
* player_fouls_for: ≥ 0,70 +0,477 [+0,324; +0,625], drukowane +1,367 (n = 16). player_fouls_drawn_for: ≥ 0,70 +0,500 [+0,396; +0,601].
* W powtórce historii (`sofa_settled_row` `cache-calibration`, 52 981 linii OVER 0,5) p_central przewyższa trafienie o ok. 10 pp w każdym kubełku p. Krzywa to koryguje. Nachylenie wyniku względem średniej próbki wynosi 0,58 (n 3-5), 0,61 (n 6-8) i 0,71 (n 9-11).
* Drużyny (środek SHEET − wynik, XI): tackles_total −1,32 [−2,27; −0,44], tackles_for −0,74 [−1,27; −0,25], fouls_total −0,44 [−0,94; +0,04], fouls_for −0,20 n.s., both_over_fouls −0,43 [−0,72; −0,15]. Prognozy lekko zaniżają, ale tych nóg się nie drukuje.
* **Czy winna jest krzywa?** Nie. Na wszystkich liniach ≥ 0,70 krzywa trzyma się w ±3 pp z CI przez zero, a niedobór pojawia się dopiero przy selekcji druku.
* **Czy winna jest dyspersja?** Nie dla drużyn: pokrycie centralnych 80% w czystym oknie wynosi fouls_total 0,803, fouls_for 0,806, fouls_1h_* 0,804-0,808, tackles na rozgrywkach wycenianych 0,81. Dla zawodników p liczy rozkład normalny z podłogą (`sheet_count_p_raw` bez dyspersji). Kształt jest więc przybliżony, ale nachylenie 0,61 wskazuje na środek.

## 2. Drużyny: przepis środka (bramka jak w sekcji 10)

Skrypty: `collect_fouls.py` (niezmieniony `collect_rows.py`, okno 40, END 2026-12-07), `collect_tackles.py` (totalTackle z `statistics_json` przez `metrics.extract_metric`; bez korekty przeciwnika i bez ratingu), `score_team.py` (= `remeasure.py` z sekcji 10 plus raport dyspersji). Wyniki: `results_fouls.json`, `results_tackles.json`, `results_tackles_priced.json`. Krzywa: `calibration_path_for("2026-12-08")` = `sofa_confidence_calibration.next.2026-12-05.json`. Okna: DEV < 06-01, HOLD-OUT 06-01..12-06, CZYSTE 10-17..12-06. Wartości to log score ×1e-4 nat na wiersz względem LIVE; ujemne = lepiej.

| rodzina | wybór DEV | czyste (mecze) | czyste vs LIVE | HOLD-OUT vs LIVE | luka ≥ 0,70 czyste LIVE → wybór (pp) | bramka |
|---|---|---|---|---|---|---|
| fouls_total | X40h10, statyczny, K 8, W 0,4 | 8 573 | −13,6 [−33,9; +6,1] | −25,4 [−36,0; −13,9] | +0,88 → +0,69 | NOT_PASSED (CI przez zero) |
| fouls_for | EQ40, statyczny, K 60, W 0,6 | 8 573 | +6,4 [−2,6; +14,9] | +3,0 [−1,7; +7,8] | +0,40 → +0,33 | NOT_PASSED |
| fouls_1h_for | X10h3, statyczny, K 25, W 0,7 | 3 810 | −0,1 [−5,6; +5,5] | −2,0 [−5,4; +1,3] | −0,50 → −0,48 | NOT_PASSED |
| fouls_1h_total (kontrola, na żywo) | X40h10, K 8, W 0,3 (= na żywo) | 3 810 | −24,9 [−41,4; −9,0] | −13,0 [−24,7; −1,9] | −0,23 → −0,19 | trzyma się |
| tackles_for | X10h3, statyczny, K 10 | 5 828 | −921,6 [−1 034,2; −820,4] | −356,9 [−395,0; −317,5] | −3,61 → −1,96 | formalnie PASSED, **wycofane** (2.1) |
| tackles_total | X10h3, statyczny, K 5 | 5 828 | −2 347,5 [−2 620,1; −2 090,7] | −1 041,3 [−1 137,7; −945,3] | −5,45 → +1,86 | formalnie PASSED, **wycofane** (2.1) |

Uwagi:

* fouls_total: czyste okno urosło tylko o 692 mecze (7 881 → 8 573). Statystyki z ostatnich dni dopiero spływają do bazy przez próbki (12-04: 23 mecze, 12-05: 32, 12-06: 50), więc punkt przesunął się z −17,2 na −13,6, a CI nadal obejmuje zero.
* Prior bieżący dla fauli nadal przegrywa ze statycznym (RUN_KW HOLD-OUT +4,7 / +12,3 / +11,6 / +20,8).
* Brier na liniach Superbetu (do 12-03): fouls_total −12,4 [−33,2; +6,6], n.s.
* Dyspersja fauli: alpha momentów na HOLD-OUT jest bliska zainstalowanej (fouls_for 0,0162 wobec 0,0163, fouls_total 0,0129 wobec 0,0105). Pokrycie 80% wynosi 0,80-0,81, więc pre-rejestrowane ramię dyspersji nie zostało uruchomione.

### 2.1 Odbiory: zysk to defekt feedu (sprawdzenie spoza pre-rejestracji)

* W historii odbiory mają rozkład dwumodalny. 24-36% meczów w każdym miesiącu ma sumę < 10 (p10 = 4), choć prawdziwy mecz ma ich ok. 30-35. `ZERO_MEANS_UNTRACKED` odrzuca tylko zero.
* Rozgrywki zmieniają tryb feedu, np. 278: 8,3 → 4,9 na drużynę; 11535: 8,9 → 4,6.
* Statyczny prior z 10-16 tego nie nadąża: RMSE priora wobec wyniku rośnie z 4,06 (DEV) do 5,58 (czyste) dla strony i z 6,1 do 9,67 dla sumy. Krótkie okno z małym K śledzi więc stan feedu drużyny, a nie grę.
* **Rozgrywki wyceniane przez Superbet** (20 rozgrywek z linią odbiorów w `sofa_settled_row`, wybór po rozgrywkach, nie po wyniku; 0% sum < 10), z ponownym wyborem na DEV:
  * tackles_for: czyste +6,4 [−32,2; +44,7], HOLD-OUT −13,1 [−39,0; +12,7];
  * tackles_total: czyste −26,7 [−99,7; +31,7], HOLD-OUT −50,7 [−98,5; −9,2];
  * luka tackles_total −2,52 → −3,06 pp (n = 758);
  * pokrycie 80%: 0,81 / 0,81;
  * obciążenie LIVE: −0,27 [−0,54; −0,02] (strona) i −0,66 [−1,18; −0,15] (suma).
  * Tam, gdzie się gra, przepisu nie da się odróżnić od zera.
* Zalecenie (poprawka poprawności, poza zakresem tego pomiaru): reguła niepełnego feedu odbiorów w `metrics` (np. minimalna suma, jak `PARTIAL_FEED_MIN_TOTAL["fouls"]`), z testem. Potem ponowny pomiar odbiorów drużyn.

## 3. Zawodnicy: skurczenie środka (PREREG sekcja 2)

Skrypt `player_shrink.py`, wyniki `results_player.json`.

* Wzór: środek = (n · m + K · pula) / (n + K), gdzie pula to średnia wyniku na DEV (player_tackles_for 1,086, player_fouls_for 0,933), a K wybrane na DEV.
* Dane:
  * jednostki (mecz, zawodnik) z powtórki `cache-calibration`: DEV < 06-01, część HOLD-OUT do ok. 10-16;
  * wiersze na żywo 10-17..12-06 = CZYSTE.
* p liczone ścieżką SHEET (`sheet_predictive_sd` + `sheet_count_p_raw`). Odtworzenie p_central na 20 000 liniach DEV: mediana |Δ| 0, p90 1e-5.

| | player_tackles_for | player_fouls_for |
|---|---|---|
| K (DEV) | 3 | 8 |
| jednostki DEV / HOLD-OUT z powtórki / czyste | 33 376 / 19 849 / 9 649 | 34 086 / 20 161 / 15 371 |
| log score Poissona, czyste | **−257,1 [−308,6; −204,7]** | **−450,6 [−502,4; −398,8]** |
| log score, HOLD-OUT | −304,3 [−338,8; −270,1] | −448,6 [−486,3; −413,0] |
| błąd kwadratowy, czyste | −0,067 [−0,084; −0,050] | −0,077 [−0,088; −0,065] |
| nachylenie wyniku względem środka, czyste | 0,61 → 0,86 | 0,45 → 0,95 |
| obciążenie, czyste: LIVE → nowy | −0,03 → −0,13 | −0,01 → −0,04 |
| luka ≥ 0,70 przez zainstalowaną krzywą, czyste (pp) | +0,53 [−0,82; +1,79] → **+3,05 [+1,76; +4,48]** | −1,42 [−3,32; +0,39] → **+6,34 [+3,22; +10,09]** |
| bramka | NOT_PASSED (luka pogorszona o 2,5 pp) | NOT_PASSED (luka pogorszona o 4,9 pp) |

* **Symulowany druk** (audyt, nie bramka; pewność z krzywej ≥ 0,70, x ≥ 0,90, kurs ≥ 1,0867, offset line evidence nieodtworzony; czyste okno):
  * player_tackles_for LIVE: 432 nogi, luka **−10,2 [−14,8; −4,9]**, co zgadza się z faktycznym −11,1 na kuponie;
  * player_tackles_for nowy: 189 nóg, −4,7 [−11,1; +1,3];
  * player_fouls_for LIVE: 404 nogi, −12,4 [−17,2; −8,4];
  * player_fouls_for nowy: 16 nóg, −33,0 (za mało, żeby to oceniać).
* **Wniosek:** prognoza liczby jest wyraźnie lepsza. Po skurczeniu zainstalowana krzywa zaniża pewność, bo była dopasowana do zawyżonego p (p_central przewyższa trafienie o ok. 10 pp, sekcja 1.2). Następny krok to refit krzywych `line:player_tackles_for|OVER@*` / `market:player_*` w powtórce ze skurczonym środkiem, potem ponowny pomiar bramki. Wymaga to przełącznika, kodu (gałąź zawodnika w `run_sheet.py` ok. linii 3168 oznacza wiersz `NO_PRIOR`; wzór już istnieje w `shot_detail_shrunk_mean`, ok. linii 2505) oraz zgody operatora.

## 4. Czego nie sprawdzono

* E2E SHEET / CONFIDENCE z którymkolwiek kandydatem i test naprzód.
* Offset line evidence i cap pasma przy symulowanym druku zawodników.
* Kandydat skurczenia z pulą per pozycja zawodnika: nie był pre-rejestrowany, a wiersze rozliczone nie mają pozycji.
* player_fouls_drawn_for: brak wierszy w powtórce, tylko diagnoza.
* both_over_fouls: tylko diagnoza, jest pochodną dwóch próbek drużyn.
* Łańcuch środka SHEET (sędzia, closeness, faza sezonu, schedule term itd.) w powtórce drużyn. Prior powtórki to `get_prior`, a nie `sample_prior` / `resolve_prior` SHEET. Pule h2h.
* Reguła niepełnego feedu odbiorów: niezaimplementowana i niezmierzona. Sumy 6-14 fauli z sekcji 10.1.
* fouls_2h_*, linie odbiorów Superbetu (Brier: brak `priced_rows` dla odbiorów).
* Czyste okno do 12-06 jest niepełne dla ostatnich dni (statystyki spływają z opóźnieniem).

## PREREG (1:1)

```
# PREREG - fouls / tackles forecast (stat_2026-12-07)

Written 2026-12-07 before any candidate below was scored. Read-only measurement:
data/sofa.db only `mode=ro`, no network, no pipeline stage, nothing in src/,
scripts/sofa/, config/, epochs, tests changes.

## 0. What the diagnosis (already run, descriptive) found

Scripts `printed_legs.py`, `diag_collect2.py`, `diag_analyze.py`, `diag_centre.py`,
`diag_sheet_centre.py` (11-07..12-06 live rows: 08_refusals.json + sofa_settled_row +
11_coupon.json singles + 05_sheet.json centres).

* No team fouls_* / tackles_* leg printed 11-07..12-06. The -4.9 pp ("fouls") and
  -10.5 pp ("tackles") of POMIAR_OFFSET_GAP_K are families by token: printed fouls =
  both_over_fouls / player_fouls_drawn_for / player_fouls_for, printed tackles =
  player_tackles_for (all OVER, almost all at 0.5).
* player_tackles_for OVER: all rows >= 0.70 gap -2.7 [-6.3; +0.6] pp, printed -11.1
  [-18.7; -2.7]; centre (= the player's own sample mean, NO_PRIOR) - actual: all rows
  -0.03, rows >= 0.70 +0.30 [+0.19; +0.40], printed +0.69 [+0.40; +0.95]. Same shape in
  player_fouls_for / player_fouls_drawn_for. History replay (cache-calibration):
  slope of actual on the player sample mean 0.58-0.71.
* Team centres in Nov run slightly LOW (tackles_total -1.32 [-2.27; -0.44],
  tackles_for -0.74 [-1.27; -0.25]; fouls n.s.) - not a printed problem.

## 1. Team families - centre recipe (gate exactly as trends_football section 10)

Families: **fouls_total, fouls_for, fouls_1h_for, tackles_for, tackles_total**
(fouls_1h_total is live from 12-05; re-scored as a check only, not gated).

* Rows: `rows_fouls/` = trends_football `collect_rows.py` unchanged, window 40, END
  2026-12-07 (current pickle, parser 2026-12-04.1). `rows_tackles/` =
  `collect_tackles.py`: totalTackle through `metrics.extract_metric` from
  statistics_json, no opponent correction (tackles not in CORRECTED_METRICS), no
  rating (not in BASE_METRICS), window 40, MIN_VALUES 5.
* Arms: LIVE = static prior (`sofa_league_baselines.json`, get_prior), EQ10,
  installed K / W (k_for_market, weight_for). Grid = every window variant of
  analyze.py with TF_EXTRA (EQ6..EQ40, X10h3..X40h20) x prior {static, running} x
  K_GRID x W_GRID, chosen on DEV by NB log score at the installed dispersion (moment
  alpha on DEV where none is installed). **Tackles: static prior only** (the running
  prior falls back to static in SHEET for a metric outside BASE_METRICS, so it is not
  implementable) and no W (unrated).
* Windows: DEV ts < 2026-06-01; HOLD-OUT 2026-06-01..2026-12-06; CLEAN
  2026-10-17..2026-12-06 (now extended from 12-03).
* Score: NB log score x1e-4 per row vs LIVE, match bootstrap 1000; bias; calibration
  gap at >= 0.70 through the installed curve for 2026-12-08
  (`calibration_path_for("2026-12-08")`) on a 9-rung synthetic ladder around LIVE.
* **Gate (all):** DEV choice != LIVE; CLEAN CI upper < 0; HOLD-OUT point < 0;
  |gap >= 0.70| (CLEAN) not worse by > 1 pp; no window (HOLD-OUT, CLEAN,
  CLEAN without the 21 competitions) worse with CI lower bound > 0.
* Dispersion: candidate only if the centre-fixed scoring shows a dispersion problem;
  pre-registered check: the moment alpha of the LIVE centre on HOLD-OUT vs the
  installed alpha, and the PIT coverage of the central 80% on CLEAN (report only).
  No dispersion arm is gated in this round unless coverage on CLEAN is outside
  [0.75, 0.85] - then a scalar alpha multiplier fitted on DEV is scored under the
  same gate.

## 2. Player props - centre shrink (the diagnosis target)

Families: **player_tackles_for, player_fouls_for** (the two with history replay rows;
player_fouls_drawn_for has none in cache-calibration - audit only).

* Data: sofa_settled_row run_date 'cache-calibration' (history replay, SHEET's
  estimator) and live run_dates 2026-10-17..2026-12-06; one unit = (event, player)
  with n, sample mean m, sample sd, actual; lines for the calibration check.
  Timestamps from the parsed history pickle.
* LIVE: centre = m (NO_PRIOR). Candidate: centre = (n m + K pool) / (n + K),
  pool = DEV mean of the actual count of the market (one global number), K in
  {1, 2, 3, 5, 8, 10, 15, 20, 30, 50} chosen on DEV.
* Score: Poisson log score of the actual count x1e-4 per unit vs LIVE (match
  bootstrap 1000), squared error, bias; p at each line by SHEET's own path
  (`sheet_predictive_sd` + `sheet_count_p_raw`, centre moved, variance scaled as SHEET
  does) -> installed curve (`calibration_path_for("2026-12-08")`) -> gap at
  >= 0.70 (hit - confidence).
* Windows: DEV = replay rows ts < 2026-06-01; HOLD-OUT = replay rows
  >= 2026-06-01 plus live rows; CLEAN = live rows 2026-10-17..2026-12-06.
* **Gate:** the same five conditions as section 1.
* Audit, not gated: 11-07..12-06 live rows with Superbet odds - simulated print
  (confidence through the installed curve >= 0.70 and x >= 0.90, line-evidence
  offset NOT replicated) under LIVE vs candidate; printed gap hit - confidence.
* If the candidate passes but its CLEAN calibration gap at >= 0.70 shifts by
  > 1 pp, it is reported as "needs a key-limited curve refit" (not a pass).

## 3. Not in scope

Any switch, refit or config change; both_over_fouls (derived from two team
samples - audit only); fouls_2h_*; the line-evidence offset / band cap.
```

Odstępstwa od PREREG:

1. Sprawdzenie odbiorów na rozgrywkach wycenianych (2.1) nie było pre-rejestrowane. Zmienia zalecenie, nie werdykt bramki.
2. Audyt druku zawodników liczono na czystym oknie 10-17..12-06, a nie tylko na 11-07..12-06.
3. Ramię dyspersji nie zostało uruchomione, bo pokrycie mieści się w [0,75; 0,85]. Wyjątek to tackles na wszystkich rozgrywkach (0,746 / 0,72), czyli artefakt feedu z 2.1. Ramienia dla nich nie liczono.
