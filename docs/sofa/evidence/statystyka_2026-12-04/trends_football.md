# Długość okna i świeżość próbki - liczby futbolowe (trends_football, 2026-12-04)

Status: **pomiar, nic nie włączone, nic nie zainstalowane.** Baza `data/sofa.db` tylko `mode=ro` (oraz kopia sparsowanej historii `data/cache/football_history.pkl` czytana bez sprawdzania / przepisywania), bez sieci, bez etapów potoku. Skrypty i wyniki: `data/stat_2026-12-04/trends_football/` (`collect_rows.py`, `analyze.py`, `extra.py`, `priced.py`, `report.py`; wyniki `results40/*.json`, `report40.txt`, `results40/extra_summary.json`, `results40/priced_summary.json`, `results40/cap20.txt`, `results_age_le180/`, `results_age_gt180/`). Pamięć: kolektor maks. 2,3 GB RSS, analiza < 1 GB.

## Werdykt

1. **Okno nigdy nie było mierzone dla liczb; jest za krótkie dla sum meczu ciągnących się z próbki** (rzuty rożne suma / 1. / 2. połowa, kartki, spalone suma, strzały celne 1. połowa): dłuższe okno (40 meczów z łagodnym ważeniem, półokres 10-20 meczów) wygrywa na DEV i potwierdza się na HOLD-OUT z przedziałem poza zerem - wobec dzisiejszego estymatora i wobec dzisiejszego okna 10 z K / W dobranymi na nowo. Kalibracja przy >= 0,70 przez **zainstalowaną** krzywą nie zmienia się (|Δ| <= 0,16 pp) - **refit nie jest potrzebny** dla tych kluczy (w granicach tej powtórki).
2. **Świeżość (wagi wykładnicze w oknie 10, półokres 3 / 5 / 8) nie pomaga**: żaden taki wariant nie wygrał DEV; na sumach szkodzi (corners_total X10h3 +8,9 [+4,0; +14,2] x1e-4). Człon trendu (ostatnie 5 vs 10) dobrany na DEV ma beta 0-0,3 i jest zwykle nieistotny.
3. **Faule i strzały (pełny mecz): NIE.** Dłuższe okno wybrane na DEV jest na HOLD-OUT wyraźnie gorsze (fouls_total +57,4 [+33,9; +80,8], shots_total +13,7 [+2,5; +24,3]); rozpad na połówki pokazuje, że to wrzesień-grudzień 2026 (fouls_total VI-VIII -38,4 lepiej, IX-XII +118,9 gorzej) - przesunięcie poziomu (estymator na HOLD-OUT: faule +0,35 / mecz za wysoko, strzały -0,40 za nisko), za którym długie okno nie nadąża. To ostrzeżenie dla każdej rodziny: długie okno = wolniejsza reakcja na zmianę poziomu.
4. **UEFA (prośba koordynatora): brak obciążenia z przedziałem poza zerem w żadnej z 22 rodzin; mnożnik typu rozgrywek dopasowany na DEV nie poprawia HOLD-OUT nigdzie.** Wyrzuty z autu / od bramki nie są w tej powtórce (patrz "Czego nie sprawdzono").

## 1. Metoda

* **Populacja:** mecze z `/statistics` w historii (bez towarzyskich, bez walkowerów - `without_awarded`), ocena od 2025-06-01; DEV = mecze przed 2026-06-01 (faktycznie od ~2025-08, gdy jest pełne okno), **HOLD-OUT = 2026-06-01..2026-12-03** (np. corners_total 49 116 meczów DEV / 34 183 HOLD-OUT; fouls_total 43 290 / 25 740; połówki ~19 tys. / ~10 tys.). Bez podpróbkowania.
* **Powtórka (schemat `centre_replay.walk`):** książka ratingu (`football_rating.RatingBook`, cup strength jak na żywo) czytana ściśle przed meczem, aktualizowana po nim. Dla każdego meczu i metryki zapisane ostatnie 40 obserwacji każdej strony, **korygowanych o przeciwnika** (`opponent_correction.CORRECTED_METRICS`, wzór `SampleCorrector.factors`) książką z chwili obserwacji (na żywo: dzisiejszą; bez luki siły dzisiejszego przeciwnika - przybliżenie), suma meczu = pula obu stron (mecz wspólny raz).
* **Środek:** `próbka = s * średnia_ważona + (1 - s) * prior`, `s = n_eff / (n_eff + K)` (n_eff Kisha), `środek = W * rating + (1 - W) * próbka` tam, gdzie rynek jest w żywym zakresie ratingu (`UNRATED_MARKETS - RATED_SCOPE_MARKETS`). Prior = stawki ligi z książki (SHEET: `sofa_league_baselines.json`). **LIVE** = okno 10, równe wagi, zainstalowane K (`per_market_k`) i W (`sofa_rating_weight.json`). Każdy wariant dostaje K z {1..60} i W z {0..1} dobrane na DEV; **EQ10t** = okno 10 z K / W dobranymi na DEV (oddziela zysk z okna od zysku z samego przestrojenia K / W).
* **Warianty:** EQ6/8/10/15/20/30/40 (równe wagi), X10h3/5/8, X20h3/5/8, X40h10/15/20 (wagi 0,5^(wiek/h)), TREND (EQ10t + beta x (średnia 5 - średnia 10), beta na DEV). Zwycięzca rodziny = najlepszy log score na DEV; HOLD-OUT tylko raportuje.
* **Metryki:** log score NB w zaobserwowanej liczbie (zainstalowana dyspersja `count_dispersion`; fouls_1h_* bez wpisu - alpha momentów na DEV), obciążenie i MAE środka, Brier drabinki 9 połówek wokół środka LIVE, kalibracja przy >= 0,70 przez **zainstalowaną krzywą** (`calibration_path_for("2026-12-04")` = `sofa_confidence_calibration.next.2026-11-09.json`, `Calibration.realised(..., line=)`, realised_lo95), Brier / log loss na **liniach Superbetu** z `sofa_settled_row` (2026-09-18..12-03). 95% CI = bootstrap po meczach (1000 powtórzeń; drabinka / linie 300-500). Jednostka x1e-4 nat na wiersz, ujemne = lepiej.
* **Nie powtórzono pomiaru z 2026-10-08:** "pamięć wykładnicza 180 dni" (`pooling_2026-10-08.md`, `todayD`) dotyczyła komórek ligi / ANOVA (`measure_pooling.py:343`), nie okna próbki zespołu.

## 2. Wynik per rodzina (HOLD-OUT)

| rodzina | zwycięzca DEV (K, W) | vs LIVE | vs EQ10t | połówki vs EQ10t (VI-VIII / IX-XII) | linie Superbetu Brier vs EQ10t | luka kalibracji >= 0,70 (trafienia - conf) LIVE -> nowy, pp |
|---|---|---|---|---|---|---|
| corners_total | X40h15 (40, -) | -28,6 [-37,2; -18,7] | -19,6 [-25,9; -13,3] | -28,5* / -15,9* | -5,5 [-9,3; -2,0] (96 713 linii / 8 101 meczów) | +0,12 -> +0,13 |
| corners_1h_total | X40h20 (40, -) | -46,1 [-64,5; -27,9] | -30,7 [-44,9; -18,1] | -42,6* / -24,9* | -7,7 [-12,5; -3,1] | +0,62 -> +0,55 |
| corners_2h_total | X40h20 (40, -) | -41,2 [-57,9; -22,6] | -16,6 [-29,2; -3,6] | -20,8* / -14,6 [-31,8; +1,6] | -3,4 [-11,8; +6,4] | +0,59 -> +0,54 |
| cards_points_total | X40h15 (8, 0,3) | -17,8 [-26,2; -9,3] | -15,6 [-24,2; -7,2] | -3,7 / -22,8* | -7,4 [-13,5; -0,8] | +1,01 -> +1,17 |
| cards_points_for | X40h20 (5, 0,7) | -16,1 [-20,7; -11,8] | -9,4 [-12,6; -6,3] | -3,4 / -13,0* | -2,2 [-5,3; +1,2] | +0,77 -> +0,85 |
| offsides_total | X40h10 (1, 0,3) | -13,2 [-23,2; -2,8] | -14,3 [-23,0; -5,2] | -29,8* / -7,1 | -3,8 [-15,6; +9,5] | +0,11 -> +0,23 |
| shots_on_target_1h_total | X40h20 (25, 0,0) | -36,1 [-56,3; -15,0] | -25,4 [-41,2; -9,9] | -47,3* / -14,9 | -13,1 [-29,9; +4,8] | +0,56 -> +0,53 |
| fouls_1h_total | X40h10 (3, 0,3) | -29,6 [-43,7; -16,3] | -27,8 [-41,9; -14,6] | -13,5 / -34,7* | -13,7 [-41,8; +16,5] | -0,70 -> -0,67 |
| fouls_total | X40h10 (3, 0,3) | **+57,4 [+33,9; +80,8]** | **+66,2 [+44,6; +88,2]** | -38,4* / **+118,9*** | -14,4 [-34,4; +5,8] | -0,37 -> -0,44 |
| fouls_for | EQ40 (25, 0,6) | +6,1 [-0,9; +12,8] | **+8,6 [+1,6; +15,6]** | -7,7* / **+16,8*** | -6,7 [-16,9; +3,6] | -0,57 -> -0,55 |
| shots_total | X40h10 (5, 0,4) | **+13,7 [+2,5; +24,3]** | **+20,2 [+10,5; +29,5]** | +8,1 / **+27,1*** | +0,1 [-14,3; +13,7] | +0,11 -> -0,49 |
| shots_1h_total | X40h15 (10, 0,3) | **+18,4 [+1,2; +34,3]** | **+20,7 [+4,7; +35,8]** | +27,7* / +17,3 | +1,3 | +0,28 -> -0,07 |
| offsides_for | EQ6 (60, 0,9) | -4,3 [-5,3; -3,4] | -0,65 [-0,9; -0,4] | -0,4* / -0,7* | 0,0 | +0,57 -> +0,55 |
| shots_on_target_total | X40h20 (20, 0,3) | -14,7 [-24,3; -5,2] | -7,4 [-16,0; +1,0] | -24,0* / +0,9 | -1,2 | +0,03 -> -0,13 |
| corners_for, corners_1h_for, corners_2h_for, fouls_1h_for, shots_for, shots_1h_for, shots_on_target_for, shots_on_target_1h_for | - | okno bez znaczenia (vs EQ10t w [-3,4; +3,9], CI przez zero; corners_2h_for EQ30 +3,9 [-0,2; +8,3]) | | | | |

`*` = CI połówki poza zerem. Wiersze rodziny "for" to dwa wiersze na mecz (corners_for 68 366 wierszy / 34 183 meczów).

**Spełnia bramkę** (log score HOLD-OUT lepszy z CI poza zerem wobec LIVE i EQ10t, kalibracja nie gorsza o > 1 pp): corners_total, corners_1h_total, corners_2h_total, cards_points_total, cards_points_for, offsides_total, shots_on_target_1h_total; formalnie też fouls_1h_total (**wstrzymać** - sprzeczne z fouls_total / fouls_for, alpha bez zainstalowanej dyspersji). Słabsze (jedna połówka n.s.): corners_2h_total, cards_points_*, offsides_total, shots_on_target_1h_total. **Zastrzeżenie:** zbiór rodzin do włączenia wynika z HOLD-OUT (DEV wybrał długie okno wszędzie) - to selekcja na HOLD-OUT; zalecany test naprzód.

**Okno <= 20 (ograniczenie kosztu, zwycięzca DEV wśród N <= 20; `results40/cap20.txt`):** corners_total EQ20 -13,4 [-19,7; -6,9] vs EQ10t, corners_1h_total EQ20 -18,8, corners_2h_total EQ20 -13,7, cards_points_total X20h8 -8,4, cards_points_for EQ20 -4,6, offsides_total X20h8 -13,8, shots_on_target_1h_total EQ20 -14,4 [-28,6; -0,2] - ~55-95% zysku okna 40.

**Wiek okna** (`results_age_*`): 80-86% wierszy HOLD-OUT ma okno 20 meczów sięgające > 180 dni. Zysk utrzymuje się w obu grupach (np. corners_total > 180 dni: X20h8 -12,1 [-16,5; -8,0] vs EQ10t; <= 180 dni: n.s. przy 4 861 meczach); fouls_total gorszy w obu.

**Zysk z samego K / W (EQ10t vs LIVE, poza zakresem tego zadania, trop):** corners_1h_for -27,9 [-39,1; -16,1] (W 0,5 -> 0,8), corners_2h_for -21,0 [-29,0; -13,2] (K 15 -> 40, W 0,7), corners_2h_total -24,6, corners_1h_total -15,4, corners_total -9,0 (K 15 -> 40), shots_on_target_total -7,3, offsides_for -3,7. Powtórka nie ma mnożnika boiska (VENUE_PRIOR dla corners_1h/2h_for) - może to być część różnicy.

## 3. Typ rozgrywek (prośba koordynatora, HOLD-OUT, środek - wynik)

UEFA = 7 / 679 / 17015; inne międzynarodowe klubowe = reszta `sofa_cup_strength.json`; puchar / baraż = `FootballResult.knockout`; reszta = liga.

* **UEFA: żadna rodzina z CI poza zerem** (LIVE): corners_total +0,06 [-0,26; +0,39] (440 meczów), corners_for +0,01 [-0,15; +0,17], fouls_for -0,24 [-0,47; +0,03], fouls_total -0,37 [-0,84; +0,17], shots_total -0,61 [-1,24; +0,02]. Zwycięzca okna zmienia to o <= 0,4 (shots_total -1,03 [-1,65; -0,41] - rodzina i tak odrzucona). Mnożnik UEFA dopasowany na DEV (np. corners_total m = 0,967) na HOLD-OUT: +27,5 [-63; +117] x1e-4 - **nie proponuję członu**. Korekta przeciwnika + cup strength już niosą różnicę poziomu (spadek rzutów rożnych ~10% z pomiaru grading nie przekłada się na obciążenie naszego środka).
* **Puchary krajowe / baraże:** fouls_total +1,31 [+0,91; +1,72] przy średniej 22,4 (~6%), fouls_for +0,57 [+0,38; +0,78] - ale na DEV obciążenia nie było (mnożnik 1,002), a na HOLD-OUT mnożnik pogarsza (+18,2 [+12,7; +23,8]): to jesienne przesunięcie poziomu fauli, nie stały efekt pucharu.
* **Inne międzynarodowe klubowe:** cards_points_total +0,40 [+0,12; +0,69] (223 mecze), cards_points_for +0,18 [+0,04; +0,32]; mnożnik z DEV niespójny (suma -23,8 lepiej, "for" +23,0 gorzej). Za mało na człon. Reprezentacji narodowych nie wydzielono (siedzą w lidze / pucharze wg flagi knockout).

## 4. Jak wdrożyć (opis dla architekta; nic nie zmieniono)

* **SAMPLES:** dziś `SofaConfig.sample_n` (= `SOFA_SAMPLE_N` 10, `config.py:151`) jest wspólne dla wszystkich sportów i graczy; `samples.py` ~548-806 wybiera najnowsze `sample_n`. Okno 20 / 40 dla drużyny futbolowej wymaga osobnej szerokości pod przełącznikiem - wzór: `_wide_side_results` / `PLAYER_WIDE_SAMPLE_N = 20` (`samples.py:1496-1520`). Koszt: do 2x / 4x statystyk na stronę przez most (ile z nich już jest w `sofa_event_stats` - niezmierzone). Alternatywa bez mostu: SHEET dociąga obserwacje 11-40 z sparsowanej historii, którą i tak ładuje (`football_rating.load_history`) - wtedy trzeba powtórzyć reguły integralności SAMPLES (rezerwy, walkowery, cięcie konfliktów tożsamości).
* **SHEET:** `scripts/sofa/run_sheet.py` ~3029-3105 (`obs` / `values`, `mean = statistics.mean(values)`, `n`; suma = `deduplicate_observations([side_a, side_b, h2h])`) i ściąganie `w_c = n / (n + k_row)` (`run_sheet.py:1157`): średnia ważona + n_eff, okno i półokres per rodzina, K / W per rodzina z **nowej** sekcji konfiguracji czytanej tylko pod przełącznikiem (nie `K_CENTRE.by_market`, który `PER_MARKET_K` czyta każdego dnia, i nie `sofa_rating_weight.json`).
* **epochs:** `FOOTBALL_SAMPLE_WINDOW_FROM_UTC` + zbiór rodzin `FOOTBALL_SAMPLE_WINDOW_FAMILIES` (jak `FOOTBALL_FORM_TABLE_FAMILIES`); znacznik wiersza np. `sample_window_rule` + notka; `rebuild_plan`: `window_stale` jak `opponent_stale` (`rebuild_plan.py:901`) -> pełny SHEET.
* **Ścieżka 1c:** w `src/bet/sofa/rebuild_plan.py` (856-880) 1c istnieje **tylko** dla `IDENTITY_GATE_PER_FAMILY` (`state.identity_unsampled`). Dla okna > 10 włączonego w zbudowany dzień nie ma ścieżki: potrzebna nowa gałąź (otwarte mecze z próbką < N na stronę -> `SAMPLES --event-ids`, potem `SHEET --event-ids`) z testem. Bez niej wiersz dostałby nowe K / W na starej próbce 10 - wariant niemierzony.
* **Bramki CONFIDENCE czytające próbkę** (`model_above_own_sample` `confidence.py:718`, `line_is_beyond_sample` :1138, `mode_loses` :1158, bramki kształtu, wiek `SAMPLE_CROSSES_SEASON` 180 dni): muszą dalej czytać najnowsze 10 (80-86% okien 20 sięga > 180 dni).
* **Refit:** nie wynika z tego pomiaru (kalibracja >= 0,70 przez zainstalowaną krzywą bez zmiany > 0,16 pp w rodzinach spełniających bramkę). Gdyby był potrzebny: `calibrate_from_cache.py` ma `SAMPLE_N = 10` jako stałą modułu (:377) - wymaga flagi okna; czasu / pamięci takiego refitu nie mierzono (pamiętać OOM 11-18: jeden ciężki proces naraz).

## 5. Czego nie sprawdzono

* goal_kicks / throw_ins / tackles (nie ma ich w sparsowanej historii - wymaga przejścia po `statistics_json` w `sofa_event_stats`), połówki 2. fauli / strzałów, połówki kartek / spalonych;
* łańcuch środka (VENUE_PRIOR, game state, count stretch, sędzia, closeness, faza sezonu, schedule term), prior z `sofa_league_baselines.json`, kubeł h2h, luki SAMPLES (ostatnie N zdarzeń vs ostatnie N z daną statystyką), korekta przeciwnika z dzisiejszą książką;
* shots_total liczony NB (na żywo rodzina normalna); kalibracja na syntetycznej drabince, nie na liniach Superbetu (te tylko Brier); krzywe klas / offsety line evidence / cap pasma - nie czytane;
* E2E: brak przebiegu SHEET / CONFIDENCE z przełącznikiem; brak testu naprzód.

## 6. Faule: środek czy szerokość? (prośba koordynatora po conf_info m4, nachylenie 0,55)

Skrypt `data/stat_2026-12-04/trends_football/fouls_calib.py`, wyniki `results40/fouls_calib.json`, kontrast `results40/calib_contrast.json`. HOLD-OUT jak wyżej; PIT losowany (dyskretny), pokrycie centralnego 80%, nachylenie logitowe kalibracji p.

* **Na całej historii estymator fauli jest skalibrowany:** fouls_total - nachylenie drabinki (szczeble +-1,5 od środka) 0,97, PIT < 0,1: 0,119, > 0,9: 0,104, pokrycie 80%: 0,778 (lekko za wąsko, głównie obciążenie +0,35 / mecz jesienią); fouls_for 0,97 / 0,118 / 0,101 / 0,782; fouls_1h_* 1,00-1,01.
* **Na liniach Superbetu powtórka odtwarza problem conf_info:** nachylenie fouls_total 0,45 (4 388 linii), fouls_for 0,65 (4 242), fouls_1h_total 0,58, fouls_1h_for 0,60 - przy corners_total 0,96, shots_total 0,91, cards_points_total 0,96, corners_for 0,92 (jak conf_info). Brier fauli na liniach Superbetu 0,2508 / 0,2457 - prawie bez informacji (0,25 = rzut monetą). Sama próbka (W = 0) na liniach Superbetu: nachylenie 0,35 (total) / 0,11 (for); sam rating 0,40 / 0,58.
* **Naprawy dopasowane na DEV:** (A) alpha momentów jednym skalarem: log score **+274 [+199; +347]** x1e-4 (fouls_total), +173 (fouls_for) - gorzej (alpha per rozgrywki ma znaczenie); (B) skurczenie odchylenia środka od priora ligi, b = 0,85: fouls_total **-28,8 [-37,4; -19,1]**, fouls_for -0,8 [-2,4; +1,0], luka >= 0,70 przez zainstalowaną krzywą -0,37 -> -0,36 pp - ale nachylenie na liniach Superbetu 0,45 -> 0,44 (bez zmiany); okno 40 / 6, wagi, trend: 0,42-0,47 (bez zmiany).
* **Wniosek:** nadmierna skrajność fauli nie jest wadą środka ani szerokości mierzalną na historii - pojawia się warunkowo na linii, którą Superbet wystawia (linia niesie informację, której nasza próbka i rating nie mają). Krzywa z historii tego nie widzi; w regułach to zadanie line evidence (tylko obniża). B (b = 0,85 dla fouls_total) to osobny, mały zysk log score - nie naprawia problemu conf_info. Następny krok (niezrobiony): czy człon sędziego / składy wyjaśniają różnicę na wierszach z liniami Superbetu.
* **"Most cards" (nachylenie 1,20): niezrobione** - wymaga rozkładu łącznego kartek obu stron tak, jak liczy go SHEET; zakres: ~20 min na wierszach cards_points_for (pary home / away z tej powtórki, niezależne NB) + porównanie z estymatorem SHEET.

## 7. Faule, wariant B - sprawdzenie (pytanie koordynatora)

Skrypt `data/stat_2026-12-04/trends_football/fouls_b.py`, wyniki `results40/fouls_b.json`.

1. **Diagnostyka per wariant była liczona na środku wariantu.** Identyczne wiersze fouls_1h_for (log, wiersze 17-20) to identyczne dopasowania: b z DEV = 1,00 i alpha momentów = 1e-4 = zapasowa alpha powtórki dla fouls_1h_* (brak wpisu w `sofa_count_dispersion.json`), więc A / B / C = LIVE (różni się tylko losowa część PIT). Dla fouls_total B przesuwa nachylenie środka 0,753 -> 0,886 i n >= 0,70 81 418 -> 81 222; fouls_1h_total (b 1,15) 1,062 -> 0,923.
2. **`mk.prior` to nie prior SHEET.** W powtórce to bieżąca stawka ligi z książki ratingu (`RatingBook.league_rates(competition, metric)`, wygładzanie `ALPHA_LEAGUE` 0,02, stan sprzed meczu; strona = (dom + wyjazd) / 2, suma = dom + wyjazd). SHEET ściąga próbkę (`w_c = n / (n + K)`, `run_sheet.py:1157`) do `get_prior(baselines, market, competition_id)` (`run_sheet.py:466`) z `config/sofa_league_baselines.json` - statyczna średnia rozgrywek z wierszy powtórki refitu (fit 2026-10-17, dane do 2026-10-16; globalna, gdy brak ligi; osobny prior kobiet). VENUE_PRIOR dotyczy tylko corners_1h/2h_for. Na HOLD-OUT stawka książki jest niższa o 0,24 (fouls_total) / 0,17 (fouls_for).
3. **Z priorem SHEET B nie przechodzi:** b z DEV = 0,80 (fouls_total), 0,90 (fouls_for), 1,00 (fouls_1h_total), 0,90 (fouls_1h_for). HOLD-OUT vs LIVE z priorem SHEET: fouls_total **+57,0 [+36,0; +78,1]**, w czystym oknie 2026-10-17..12-03 (8 530 meczów, bez przecieku bazy) **+167,5 [+109,4; +221,9]**; fouls_for +23,3 / +67,1; fouls_1h_for -5,3 [-9,1; -1,6] (czyste okno -2,4 [-9,1; +4,2]). Z priorem książki B: fouls_total -28,8 (całość), -83,6 [-105,8; -61,1] (czyste okno). Odpowiednik K / W punktu B (W' = b W, K' = mediana n (1 - s') / s'): fouls_total W 0,425 / K ~9,8 (książka) - daje to samo co B (-29,7), czyli B = "W niżej, K wyżej", ale tylko wobec adaptującej się stawki ligi.
4. **Co naprawdę mierzy B:** jesienne przesunięcie poziomu fauli. W czystym oknie LIVE zawyża fouls_total o **+1,31 / mecz** (książka) / +1,33 (prior SHEET), fouls_for +0,60 / +0,67; LIVE z priorem SHEET jest gorszy od LIVE z priorem książki o +52,1 [+35,5; +67,2] (fouls_total, czyste okno). Krzywa zainstalowana przy >= 0,70 w czystym oknie: fouls_total luka -1,36 [-1,97; -0,85] pp, fouls_for -2,12 [-2,51; -1,73] pp (krzywa obiecuje za dużo). **B nie jest wdrażalny w zmierzonej formie;** do zmierzenia jako następny krok: prior faulu jako bieżąca stawka ligi (jak książka) zamiast statycznej bazy - zmienia to, czym SHEET ściąga każdą rodzinę, więc wymaga pomiaru na wszystkich rodzinach i refitu krzywych.

## 8. Cel ściągania (prior) i okno pod priorem SHEET (pytania koordynatora)

Skrypty `static_rescore.py`, `prior_pass.py`, `prior_analyze.py` (`data/stat_2026-12-04/trends_football/`), wyniki `results40/static_rescore.json`, `results40/prior_analyze.json`. **Korekta do sekcji 2-6:** "LIVE" tam ściągał próbkę do bieżącej stawki ligi z książki (replay), a nie do `get_prior()` SHEET. Poniżej LIVE = prior SHEET (`config/sofa_league_baselines.json`, fit 2026-10-17 na danych do 10-16: wiersze przed 10-17 i DEV przeciekają; **czyste okno = 2026-10-17..12-03**, ~8,5 tys. meczów dla sum).

### 8.1 Okno pod priorem SHEET (K / W ponownie na DEV)

| rodzina | wartości na dziś (N / półokres / K / W) | HOLD-OUT vs LIVE | czyste okno vs LIVE | luka >= 0,70 (czyste) LIVE -> nowy |
|---|---|---|---|---|
| cards_points_for | 40 / 20 / 20 / 0,6 | -15,7 [-19,7; -11,9] | **-18,9 [-25,9; -11,2]** | +0,72 -> +0,67 |
| corners_1h_total | 40 / 20 / 60 (brzeg siatki) / - | -36,2 [-54,8; -16,9] | **-30,8 [-61,5; -0,2]** | -0,06 -> -0,12 |
| fouls_1h_total | 40 / 10 / 8 / 0,3 | -13,5 [-25,1; -2,6] | **-27,2 [-45,6; -11,2]** | -0,21 -> -0,17 |
| corners_total | 40 / 15 / 40 / - | -19,8 [-28,2; -10,0] | -2,1 [-16,9; +13,3] | |
| corners_2h_total | 40 / 20 / 60 / - | -34,2 (vs EQ10t +0,2) | -24,5 [-58,0; +10,1] | |
| cards_points_total | 40 / 15 / 10 / 0,3 | -8,1 [-15,6; -1,1] | -7,7 [-19,7; +5,3] | |
| shots_on_target_1h_total | 40 / 20 / 60 / 0,2 | -32,8 (vs EQ10t -4,0 n.s.) | -31,2 [-62,3; +2,1] | |
| offsides_total | 40 / 10 / 8 / 0,2 | +3,1 [-5,6; +12,6] | +12,4 [-5,5; +27,6] | |

Pod priorem SHEET przechodzą (oba okna, CI poza zerem, kalibracja w 1 pp): **cards_points_for, corners_1h_total, fouls_1h_total** (to ostatnie: alpha momentów, brak zainstalowanej dyspersji).

### 8.2 Prior bieżący / miesięczny vs statyczny (live K / W, wszystkie 22 rodziny)

* Bieżąca stawka (pamięć wybrana na DEV spośród książki ALPHA_LEAGUE 0,02 i EWMA 0,01 / 0,02 / 0,05; wygrała książka w 19 rodzinach, EWMA 0,01 w offsides_for, shots_for, shots_1h_for): **lepsza tylko dla fauli** - fouls_total -13,8 [-19,2; -8,5] / czyste **-52,1 [-66,5; -36,6]**, fouls_for -32,8 / czyste **-126,2 [-162,1; -90,8]**. Wszędzie indziej gorsza na HOLD-OUT (+2,1 .. +24,9; cards_points_for / _total -3,6 / -6,6 n.s.; prior statyczny ma tam przewagę przecieku) i w czystym oknie gorsza lub n.s. (np. shots_on_target_total +18,1 [+3,9; +31,9], shots_on_target_1h_total +20,2, corners_for +3,8 [+2,0; +5,4]).
* Miesięczny refit (rozszerzające się średnie rozgrywek zamrożone na początek miesiąca): mieszany; czyste okno lepsze w cards_points_total -11,9 [-24,1; -1,1], cards_points_for -10,5 [-20,4; -1,7], corners_1h_total -9,3 [-20,0; -0,3]; gorsze w faulach (+14,8 [+8,4; +21,6]), offsides_total (+16,2), shots_on_target_total (+20,7), shots_1h_total (+9,8). Nie przechodzi jako reguła.
* Kalibracja przy >= 0,70 przez zainstalowaną krzywą: zmiana luki <= 0,25 pp w każdej rodzinie (bez refitu krzywych); fouls_total -1,36 -> -1,17, fouls_for -2,12 -> -1,90 - **nie zamyka** luki.
* Okno + prior bieżący (K / W na DEV pod nim), czyste okno vs LIVE: corners_total -26,9 [-47,5; -4,8], corners_1h_total -45,9 [-75,4; -15,6], cards_points_for -19,1 [-30,8; -6,5], cards_points_total -15,9 [-31,2; -0,5], fouls_1h_total -33,6 [-55,5; -15,8]; corners_2h_total -29,8 [-59,2; +5,6], shots_on_target_1h_total -20,1 n.s., offsides_total +12,1 n.s. Zysk samego okna pod priorem bieżącym (WIN_RUN - RUN_KWt, czyste): corners_total -11,4 [-22,8; -0,4], corners_1h_total -25,3, cards_points_for -12,9, fouls_1h_total -40,1 - okno przeżywa zmianę priora.

### 8.3 "Przesunięcie poziomu fauli" to w dużej części defekt danych

Od połowy października 2026 w **21 rozgrywkach** (169, 365, 822, 1117, 1191, 1221, 1644, 2060, 2123, 2285, 9386, 9387, 9459, 10665, 11341, 11617, 16601, 17101, 18877, 20052, 23229) liczba fauli w `/statistics` spada z ~27,5 na mecz do 11,6 (np. 9387: 25,2 we IX -> 18,7 w X -> 6,1 w XI; 11617: 25,4 -> 19,0 -> 2,8; 9386 -> 1,0), przy niezmienionych rzutach rożnych (9,6 -> 9,7), strzałach celnych (8,7 -> 9,1), spalonych i kartkach. Udział fouls_total < 15 w czystym oknie 12% vs 4,7% przed IX. To niepełny feed jednej statystyki (jak PARTIAL_FEED_MIN_TOTAL dla rzutów rożnych), nie trend gry. Bez tych rozgrywek: zawyżenie fouls_total w czystym oknie +1,31 -> +0,70, luka >= 0,70 fouls_total -1,36 -> -0,43 [-1,04; +0,07] pp, fouls_for -2,12 -> -1,08 pp; prior bieżący nadal lepszy (fouls_total -20,3 [-33,9; -7,1], fouls_for -40,3 [-74,3; -3,4]). Linie fauli Superbetu (nachylenie 0,45) nie obejmują żadnej z tych rozgrywek - to osobny problem. **Zalecenie: najpierw poprawka poprawności** - reguła integralności próbki dla fauli (niepełny feed: liczba fauli niewiarygodnie niska przy pełnych pozostałych statystykach) w SAMPLES / historii, z testem; potem ponowny pomiar priora i okna dla fauli.

### 8.4 Wdrożenie priora bieżącego (opis; nic nie zmieniono)

SHEET już trzyma książkę: `football_book = _book(False)` (`run_sheet.py:3976`, `RatingBook` z `load_history`, stan na moment budowy; `football_book_table` dla przebiegu z tabelą formy). W `run_sheet.py:1142` zamiast `get_prior(baselines, market, fixture.competition_id)`: `football_book.league_rates(fixture.competition_id, base_metric(market))` -> suma dla `_total`, średnia dla `_for` (jak zmierzono), powrót do `get_prior` gdy None lub metryka spoza `BASE_METRICS` (goal_kicks / throw_ins / tackles, gole zostają). Przełącznik `epochs` z zestawem rodzin, znacznik wiersza (`prior_source`), w `rebuild_plan` flaga jak `opponent_stale` (`rebuild_plan.py:901`) -> pełny SHEET, bez SAMPLES. **Nie sprawdzono:** zysku okna fouls_1h_total bez 21 rozgrywek z defektem feedu (8.3) - do powtórzenia po poprawce. **Nie zalecam włączenia dziś:** jedyny zysk poza oknem jest w faulach i w dużej części wynika z defektu danych.

## 9. Ostateczny przepis środka (bez fauli) - `final_recipe.json`

`final_recipe.py` (+ `final_recipe_split.py`): 18 rodzin bez fauli. Na DEV wybór spośród LIVE (prior statyczny, EQ10, zainstalowane K / W), każdego okna z priorem statycznym i każdego okna z priorem bieżącym (książka, ALPHA_LEAGUE 0,02), K / W na DEV. Na liście: wybór != LIVE, CI log score w czystym oknie 10-17..12-03 poza zerem, luka >= 0,70 przez zainstalowaną krzywą zmienia się <= 1 pp. **Prior bieżący nie wygrał DEV w żadnej rodzinie** (prior statyczny przecieka do DEV - dopasowany do 10-16).

| rodzina | przepis (N / półokres / K / W) | czyste vs LIVE | w tym K / W (EQ10t-LIVE) | samo okno | luka LIVE -> nowy (pp) | Brier na liniach Superbetu |
|---|---|---|---|---|---|---|
| corners_1h_for | 10 / 8 / 25 / 0,8 | -31,5 [-51,0; -12,5] | -31,3 | -0,2 n.s. | +0,36 -> +0,49 | -17,8 [-26,7; -8,7] (20 570 linii) |
| corners_2h_for | 30 / - / 60 / 0,6 | -15,2 [-27,4; -2,5] | -17,2 | +2,0 n.s. | +0,35 -> +0,32 | -7,0 [-16,2; +1,8] |
| cards_points_for | 40 / 20 / 20 / 0,6 | -18,9 [-26,2; -11,2] | -8,8 | **-10,1 [-15,3; -4,3]** | +0,72 -> +0,67 | -3,9 [-8,8; +1,2] |
| shots_for | 10 / 3 / 40 / 0,9 | -5,0 [-9,6; -0,2] | -5,1 | +0,1 n.s. | +1,08 -> +1,09 | -4,7 [-9,2; -0,5] |
| offsides_for | 6 / - / 60 / 0,8 | -14,6 [-20,4; -9,1] | -13,3 | -1,4 [-2,2; -0,6] | +0,73 -> +0,72 | +0,6 [-5,5; +7,4] |

Odpadają (CI w czystym oknie obejmuje zero lub gorzej): sumy rzutów rożnych (całość / 1. / 2. połowa), cards_points_total, shots_on_target_*, offsides_total, corners_for; gorsze w czystym oknie: shots_total +33,4 [+10,2; +57,4] (i luka -1,06 pp), shots_1h_total +29,2, shots_1h_for +5,9. W 4 z 5 rodzin zysk daje samo K / W przy EQ10 (okno nic nie dodaje); tylko cards_points_for ma zysk okna. K = 60 to brzeg siatki (corners_2h_for, offsides_for). Pomiar przez replay, nie przez `bet.sofa.sample_window` - równoważność implementacji nie sprawdzona.

## 10. Faule po poprawce feedu

Skrypty i wyniki: `data/stat_2026-12-04/fouls_remeasure/` (`verify_feed.py` + `refused.json`, `collect_fouls.py` = niezmieniony `collect_rows.py` z oknem 40 tylko dla fauli, `compare_rows.py`, `remeasure.py` -> `results.json` / `recipe.json`, ten sam skrypt na starych wierszach -> `results_prefix.json`, `extra_se.py`, `code_check.py` / `code_check.log`, `code_check_window.py`, `STATE.md`). Schemat, siatka i reguła wyboru jak w sekcji 9 (`final_recipe.py`); zainstalowana krzywa `calibration_path_for("2026-12-04")` = `sofa_confidence_calibration.next.2026-11-09.json`. Baza tylko `mode=ro`, bez sieci, nic nie włączone.

**Werdykt: przechodzi tylko fouls_1h_total** (X40h10, prior statyczny, K 8, W 0,3; `recipe.json`). fouls_total, fouls_for, fouls_1h_for - nie. **Prior bieżący po poprawce jest gorszy od statycznego we wszystkich czterech rodzinach** - przewaga z 8.2 / 8.3 była artefaktem defektu. **Zawyżenie i nadmierna obietnica fouls_total / fouls_for znikają dzięki samej poprawce feedu**, nie dzięki przepisowi.

### 10.1 Czy poprawka działa w powtórce

* Pickle `data/cache/football_history.pkl` jest sparsowany parserem `2026-12-04.1` (odcisk = bieżący odcisk bazy), więc powtórka czyta reguły `metrics.extract_metric` -> `zero_pair_not_recorded` (klauzula c, `PARTIAL_FEED_MIN_TOTAL["fouls"] = 5`; dla połówek sprawdzana para ALL).
* W `sofa_event_stats` jest 24 616 niepełnych payloadów z faulami; odrzuconych dla fauli 1 681: **1 014 z sumą 1-5 (nowa reguła)** i 667 z 0-0 (odrzucane już wcześniej). W historii (mecze zakończone, bez towarzyskich): 953 nowo odrzucone (780 w czystym oknie 10-17..12-03, 25 w HOLD-OUT przed 10-17, 113 na DEV, 35 przed 2025-06) + 473 z 0-0.
* **Żaden odrzucony payload nie ma `fouls_for` / `fouls_1h_for` w `values`.** Okna powtórki i `RatingBook.update` (`football_rating.py:1097-1110`) czytają tylko `r.values`, więc odrzucone pary nie wchodzą do próbek, stawek ligi ani ratingów; **jako cel nie został żaden** (0 w każdej z czterech rodzin, `compare_rows.json`).
* Stare -> nowe wiersze fouls_total: 69 030 -> 68 298 meczów, 763 ubyło (649 w czystym oknie; 672 to odrzucone payloady, reszta to utrata minimum 5 obserwacji strony lub zmiany bazy między pickle'ami - nierozdzielone; 31 nowych meczów to statystyki dopisane do bazy w międzyczasie). fouls_total <= 5 w czystym oknie: 627 -> 4. Stawka ligi z książki w czystym oknie wyżej o +0,37 (fouls_total) / +0,19 (fouls_for). Cele fouls_1h_* bez zmian (niepełny feed nie ma połówek); zmieniły się tylko okna przez rating / korektę przeciwnika.
* **Resztka defektu:** w 21 rozgrywkach z 8.3 średnia po poprawce to 25,2-26,4 na mecz we VII-XI, ale w listopadzie 13,7% meczów ma < 15 fauli (reszta rozgrywek 4,8-5,4%; 131 meczów, 114 z niepełnego feedu: sumy 6-14 nie są odrzucane). Na pomiar wpływa to słabo (czyste okno z nimi i bez nich różni się o <= 1,9 x1e-4 w log score w każdym ramieniu i o 0,04 w obciążeniu fouls_total).

### 10.2 Wynik (x1e-4 nat na wiersz, ujemne = lepiej; 95% CI bootstrap po meczach)

| rodzina | LIVE (K / W) | wybór DEV | czyste vs LIVE | HOLD-OUT vs LIVE | prior bieżący, K / W LIVE: czyste / HOLD-OUT | luka >= 0,70 czyste, LIVE -> wybór (pp) | obciążenie czyste, LIVE -> wybór | bramka |
|---|---|---|---|---|---|---|---|---|
| fouls_total | 2 / 0,5 | X40h10, statyczny, 8 / 0,4 | -17,2 [-37,2; +4,4] | -26,7 [-38,6; -15,9] | +4,1 [-0,3; +8,3] / **+4,8 [+2,7; +6,9]** | +0,83 [+0,33; +1,40] -> +0,66 | +0,127 [-0,008; +0,253] -> +0,043 | nie (CI czystego przez zero) |
| fouls_for | 15 / 0,65 | EQ40, statyczny, 60 / 0,6 | +6,7 [-1,9; +16,0] | +3,2 [-1,9; +8,1] | **+9,2 [+0,7; +18,0]** / **+12,7 [+8,4; +16,7]** | +0,29 [-0,08; +0,61] -> +0,23 | +0,083 [+0,016; +0,144] -> +0,071 | nie |
| **fouls_1h_total** | 15 / 0,5 | **X40h10, statyczny, 8 / 0,3** | **-27,0 [-44,1; -10,5]** | **-13,3 [-24,6; -2,8]** | +12,0 [-2,8; +26,4] / **+21,0 [+13,7; +28,7]** | -0,21 [-0,92; +0,39] -> -0,18 | -0,030 -> -0,049 (oba CI przez zero) | **tak** |
| fouls_1h_for | 15 / 0,7 | X10h3, statyczny, 25 / 0,7 | -0,6 [-6,7; +5,2] | -2,2 [-5,6; +1,1] | **+8,8 [+2,2; +14,8]** / **+11,7 [+8,7; +14,8]** | -0,59 [-1,06; -0,14] -> -0,57 | -0,009 -> -0,010 | nie |

Mecze: fouls_total / fouls_for 25 066 HOLD-OUT, 7 881 czyste (7 672 bez 21 rozgrywek); fouls_1h_* 10 101 / 3 543. Bramka (wszystkie warunki): wybór DEV != LIVE, górna granica CI w czystym oknie < 0, HOLD-OUT tego samego znaku, |luka >= 0,70| nie gorsza o > 1 pp, żadne okno gorsze z CI powyżej zera.

* **fouls_total:** długie okno (X40h10) jest teraz lepsze na HOLD-OUT (-26,7) - "faule: NIE" z sekcji 2 (+57,4) wynikało z defektu. W czystym oknie zysk jest tego samego znaku, ale CI obejmuje zero (-17,2 [-37,2; +4,4]; bez 21 rozgrywek -16,2 [-36,1; +5,4]). Najlepszy wariant z priorem bieżącym (X40h10, K 3, W 0,3) nie wygrał DEV (31 254,5 vs 31 241,1 x1e-4; prior statyczny przecieka do DEV), a w czystym oknie też dotyka zera (-22,5 [-43,7; +0,3]). Błąd kwadratowy (bez dyspersji, `extra_se.json`): HOLD-OUT -0,209 [-0,285; -0,136], czyste -0,145 [-0,281; +0,004]. Wniosek: kandydat do testu naprzód / ponownego pomiaru, gdy czyste okno urośnie; nie na listę dziś.
* **fouls_for:** brak zysku w żadnym oknie; prior bieżący gorszy.
* **fouls_1h_total:** spełnia wszystkie warunki; bez 21 rozgrywek -26,9 [-44,1; -9,3] (to sprawdzenie, którego brakowało w 8.4). Błąd kwadratowy: czyste -0,060 [-0,100; -0,020], HOLD-OUT -0,029 [-0,056; -0,005]. Okno 40 to brzeg siatki. Brier na liniach Superbetu (HOLD-OUT, 666 linii / 325 meczów) -9,1 [-34,2; +19,2], n.s. Wybór DEV i wynik są takie same jak przed poprawką (-27,2 w czystym oknie): połówek defekt nie dotyczył.
* **fouls_1h_for:** zysk w granicach szumu.

### 10.3 Przed / po poprawce (ten sam skrypt na starych wierszach, `results_prefix.json`; odtwarza 8.2 / 8.3 co do cyfry)

| | fouls_total przed -> po | fouls_for przed -> po |
|---|---|---|
| obciążenie LIVE, czyste okno | +1,333 -> **+0,127** | +0,670 -> **+0,083** |
| obciążenie LIVE, czyste bez 21 rozgrywek | +0,697 -> +0,083 | +0,358 -> +0,061 |
| obciążenie LIVE, HOLD-OUT | +0,360 -> -0,048 | +0,203 -> +0,004 |
| luka >= 0,70, czyste (pp) | -1,36 -> **+0,83** | -2,12 -> **+0,29** |
| luka >= 0,70, czyste bez 21 (pp) | -0,43 -> +0,90 | -1,08 -> +0,34 |
| prior bieżący (K / W LIVE) vs LIVE, czyste | -52,1 -> +4,1 | -126,2 -> +9,2 |
| prior bieżący vs LIVE, czyste bez 21 | -20,3 -> +4,6 | -40,3 -> +10,9 |
| wybór DEV vs LIVE, czyste | +103,2 -> -17,2 | +59,2 -> +6,7 |

**Nadmierną obietnicę krzywej przy >= 0,70 zamknęła sama poprawka feedu**: zawyżony środek i placeholdery 1-5 jako cele dawały -1,36 / -2,12 pp; po poprawce krzywa przy >= 0,70 lekko zaniża (fouls_total +0,83 [+0,33; +1,40] pp). Przepis tego nie zmienia (|Δ| <= 0,17 pp). fouls_1h_for ma małą nadmierną obietnicę niezwiązaną z defektem (-0,59 [-1,06; -0,14] czyste, -0,73 HOLD-OUT); przepis jej nie zamyka. **8.4 (prior bieżący dla fauli) nieaktualne**: po poprawce prior bieżący jest gorszy na HOLD-OUT z CI powyżej zera we wszystkich czterech rodzinach.

### 10.4 Czy kod liczy to, co powtórka

* **Prior "running"** (`sample_window.WindowCell.prior == "running"` -> `run_sheet.centre_prior` -> `run_sheet.running_prior`): wywołany na książce zbudowanej tak jak w SHEET (`football_rating.replay` z flagami `epochs` dnia i `cup_book_args`, cięcie o 00:00Z dnia). Dla pierwszego meczu dnia w każdej rozgrywce wynik równy priorowi powtórki co do precyzji float32 (2026-11-25: 28 meczów fouls_total / fouls_for, 14 fouls_1h_*, maks. |Δ| 9,5e-7). Wzór ten sam: suma stawek dla `_total`, średnia dla `_for`, `league_rates` nie-strict, ta sama globalna rezerwa. **Różnica tylko w czasie:** SHEET zamraża książkę o 00:00Z dnia budowy, powtórka aktualizuje ją po każdym meczu, więc późniejsze mecze tego samego dnia różnią się (średnio |Δ| 0,22, maks. 1,68 dla fouls_total; największe tam, gdzie młoda liga przekracza `MIN_LEAGUE_MATCHES` w ciągu dnia i przechodzi z globalnej stawki na własną). 2026-10-20: |Δ| do 0,02 także dla pierwszych meczów, bo `AWARDED_EXCLUDED` był wtedy wyłączony (książka SHEET liczyła walkowery, powtórka zawsze je wyklucza; potwierdzone po 1 walkowerze w 11535 / 11539). Przechodzący przepis używa priora statycznego, więc to go nie dotyczy.
* **Średnia okna:** `sample_window.pooled_mean` = `analyze.wmean` (maks. |Δ| średniej i n_eff 6e-14 na 400 wierszach fouls_for i fouls_1h_total, warianty EQ10 / X10h3 / X40h10 / EQ40) przy tych samych obserwacjach i tym samym oznaczeniu wspólnego meczu. **Różnice wejścia dla sumy** (dotyczą fouls_1h_total): (a) SHEET łączy trzy pule (`correct_total`: side_a, side_b, h2h), a mecz h2h spoza obu okien wchodzi z własną rangą; powtórka nie ma h2h; (b) wspólny mecz: powtórka usuwa go po stronie gości, gdy jest w 40 ostatnich meczach gospodarzy, `pooled_mean` - gdy jest w najnowszych n; przy n = 40 to samo; (c) korekta przeciwnika: SHEET dzisiejszą książką (`SampleCorrector`), powtórka książką z chwili obserwacji; (d) okno SHEET budują reguły SAMPLES (rezerwy, cięcie konfliktów, bramka tożsamości per rodzina), powtórka - historia bez walkowerów.
* **Dyspersja fouls_1h_*:** brak wpisu w `sofa_count_dispersion.json`; SHEET bierze rozrzut z próbki (`sheet_predictive_sd` z dispersion None), powtórka alpha momentów z DEV, która spada do podłogi 1e-4 (praktycznie Poisson). Zysk środka potwierdza błąd kwadratowy (bez założenia o dyspersji); luka kalibracji fouls_1h_* jest liczona z p Poissona, nie z p SHEET - przybliżenie.

### 10.5 Czego nie sprawdzono

* Przebiegu SHEET / CONFIDENCE z fouls_1h_total w `sofa_football_sample_window.json` (E2E) ani testu naprzód. Dopisanie rodziny zmienia to, co drukuje, więc to decyzja operatora (data przełącznika). SAMPLES chodzi już 40 meczów na stronę (`wide_n` = 40 przez cards_points_for), więc okno się nie wydłuża, dochodzą tylko metryki fouls_1h_total / fouls_1h_for.
* Puli h2h, łańcucha priora statycznego SHEET (`sample_prior` / `resolve_prior`, liga drużyn, pula kobiet) wobec `get_prior` powtórki, mnożników łańcucha środka (sędzia, closeness, stan gry, count stretch, faza sezonu, schedule term), książki z tabelą formy dla W.
* Refitu krzywych, dyspersji fouls_total / fouls_for i `sofa_league_baselines.json` na historii po poprawce (czy ich dopasowanie widziało placeholdery z 10-12..10-16 - niesprawdzone).
* Sum 6-14 z niepełnego feedu w 21 rozgrywkach (resztka z 10.1) i nachylenia fauli na liniach Superbetu (0,45, sekcja 6) po poprawce; fouls_2h_*.
