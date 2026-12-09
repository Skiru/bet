# Tor A - reszty środka SHEET w piłce (2026-12-09)

Pomiar tylko do odczytu. Nic nie zostało włączone, zainstalowane ani przefitowane;
nic pod `src/` ani `config/` nie zmieniono. Skrypt:
`scripts/sofa/measure_track_a_residuals.py` (collect / analyse). Scratch:
`data/track_a_2026-12-09/` (`state.md`, `full/`: `results_h1.json`,
`results_h2_<baza>.json`, `results_slope.json`, `h1_tables.md`, `slope_table.md`).

**Miara (zasada operatora "najpierw statystyka"):** prognoza (środek SHEET) wobec
wyniku meczu, poza próbą (podział po dacie), przedziały 95% bootstrapem po meczu.
Cena / ROI nie jest miarą i nie jest tu raportowana.

## Krótko

- **H2 (joint both_over_* czyta surową próbkę): PASS, duży efekt.** Joint z żywych
  środków brzegowych obu stron zamiast surowej średniej ostatnich 10 obniża log loss
  na linię o 0.058 (strzały), 0.023 (faule), 0.016 (spalone) na hold-out, każdy
  przedział daleko od zera (sekcja H2).
- **H1a (przewaga s): PASS dla rożnych i strzałów, kartki tylko dla wyraźnego słabszego.**
  Mocny faworyt (s > 1) ma zawyżony środek: corners_for -2.7% (fit) / -4.3% (hold-out),
  corners_1h_for -7.9% / -8.9%, corners_2h_for -4.1% / -5.9%, shots_for -2.7% / -2.9%;
  wyraźny słabszy ma zaniżone strzały (s <= -1: +2.3% / +2.9%). Działanie przewagi
  (GAME_STATE + count stretch na dzisiejszym środku) jest **za mocne** dla rożnych i strzałów.
- **H1b (obrona rywala): PASS dla strzałów, rożnych, SOT 1. poł., spalonych - w
  przeciwnych kierunkach.** Strzały / rożne: wpływ obrony rywala **za mocny**;
  spalone: **za słaby** (Q1 -7.2% / -4.6%, Q5 +8.7% / +6.6%). Faule: mnożnik
  pogarsza hold-out.
- **H1c (top vs top, UEFA): NOT_PASSED.** Faule i kartki top-vs-top zaniżone
  (fouls_for +3.7% / +3.5%, cards_points_for +10.5% / +6.6%), ale mnożnik nie
  poprawia hold-out z przedziałem bez zera; koszyki UEFA (200-450 wierszy) - nic.
- **H1d (gospodarz / gość): NOT_PASSED** poza jednym członem (offsides_1h_for gość ×0.958).
- **Po fakcie (trop, nie rejestrowane):** nachylenie wyniku na środku na hold-out
  0.69-0.85 dla rożnych / strzałów / SOT - **środek jest zbyt skrajny w obie strony**;
  to obejmuje H1a i H1b. Ściągnięcie c' = m + b (c - m) (m, b z okna fit) poprawia
  hold-out dla 6 rodzin na obu miarach (shots_for -14.53e-3 [-19.78; -9.66] log loss
  linii). Pasuje do Barcelona - City (środek City shots 11.54 -> 8; rożne 5.07 -> 4).
  Wymaga własnej rejestracji i egzaminu na danych od 2026-12-09.

## Decyzja z 10-07, nigdy nie zmierzona (nie błąd kodu)

Joint `both_over_shots` / `_fouls` / `_offsides` (a także tackles, throw-ins,
goal kicks, saves) bierze średnią i wariancję **surowej** próbki ostatnich 10 - bez
korekty rywala B15, ratingu, prioru ligi, przewagi, sędziego:

- `src/bet/sofa/epochs.py:224` - `DERIVED_MARGINAL_CENTRES_METRICS` to tylko goals /
  corners / shots_on_target / cards_points; `epochs.py:222`: "Fouls / shots / offsides
  were not measured and keep the raw sample".
- `scripts/sofa/run_sheet.py:4085` - środki brzegowe trafiają do jointu tylko dla tego zbioru.
- `src/bet/sofa/derived.py:518` - `_side_stats(sample.side_a)` (surowe obserwacje);
  `derived.py:542` - środki brzegowe, gdy są, zastępują je przez `marginal_centred_stats`.

Stąd w Barcelona - City (16938782, 12-08) wiersz `both_over_shots` ma centre 13.93
(średnia surowa), a brzegowy środek City shots_for 11.54. H2 mierzy właśnie tę różnicę.

## Lista hipotez (zarejestrowana przed wynikiem; kopia z `data/track_a_2026-12-09/state.md`)

Rodziny (strona): corners_for, shots_for, shots_on_target_for, fouls_for,
cards_points_for, offsides_for oraz połowy, które replay emituje: corners_1h_for,
corners_2h_for, shots_1h_for, shots_on_target_1h_for, fouls_1h_for, offsides_1h_for.
Podział po dacie: fit = pierwsze 2/3 dni, hold-out = ostatnia 1/3. Kontrola: wiersze od
2026-10-21 (po oknach fitu każdego zainstalowanego stretcha / closeness / GAME_STATE).

- **H1** reszta strony w koszykach: a) przewaga s strony (książka goli ratingu):
  (-inf,-1], (-1,-0.5], (-0.5,-0.15], (-0.15,0.15], (0.15,0.5], (0.5,1], (1,inf);
  b) współczynnik obrony dzisiejszego rywala na metryce (`book.teams[(opp, metric)].defence`),
  kwintyle z okna fit; c) top vs top: siła goli log(att/def) obu stron w górnym decylu
  (próg z okna fit); osobno UEFA (7, 679, 17015): wszystkie, top-vs-top, top vs słabszy;
  d) gospodarz / gość. Koszyk **przechodzi filtr**, gdy przedział biasu na fit nie
  zawiera 0 **i** hold-out ma ten sam znak.
- **H2** both_over_{shots, fouls, offsides}: log loss / Brier (i) jointu jak SHEET go
  buduje dziś (surowa średnia / wariancja ostatnich 10, rho z `sofa_side_correlations.json`)
  vs (ii) jointu z żywych środków brzegowych obu stron (`derived.marginal_centred_stats`,
  to samo rho). Joint rożnych / SOT czyta środki brzegowe od 10-07 (zmierzone wtedy).
- **Człon dla koszyka, który przeszedł filtr:** jeden mnożnik na koszyk z okna fit,
  oceniany na hold-out: log-wiarygodność liczby pod estymatorem SHEET
  (`engine.sheet_count_p_raw` / `sheet_predictive_sd`, z tabelą dyspersji) i log loss
  na trzech liniach x.5 wokół środka. Lepiej = przedział różnicy nie zawiera 0.

### Poprawka przed pełnymi danymi (po 2-dniowym smoke, przed wynikiem pełnym)

Zarejestrowana statystyka średnia log((y+0.5)/(c+0.5)) jest ujemna przy **każdym**
rozkładzie liczb z poprawną średnią (Jensen): w smoke shots_for średni log stosunek
-0.078 przy sum y / sum c = 0.986 - test względem 0 przepuściłby każdy koszyk.
Zastąpiona przez bias względny **B = sum(y - c) / sum(c)** (bootstrap po meczu, wagi
Poisson(1), 500 losowań); mnożnik kandydata = 1 + B_fit. Reguła bez zmian. Werdykt
członu: LEPIEJ = oba przedziały (−loglik, log loss linii) poniżej 0; GORZEJ =
którykolwiek powyżej 0; częściowo = jeden poniżej 0.

Druga zmiana wykonania (nie metody): H2 liczone na losowej (seed 20261209) próbie
12,000 jointów na bazę (z 89,440 / 100,242 / 108,592), bo `build_joint` kosztuje
~48 ms, a pełny przebieg trwałby ~8 h.

## Dane

- Replay refitu (`scripts/sofa/calibrate_from_cache.py`, ten, którym fitowane są
  krzywe) z flagami piłkarskimi refitu kluczowego 12-04
  (`config/sofa_confidence_calibration.next.2026-12-08.json`,
  `fitted_from.key_limited_refit_2026_12_04.replay_rules.football.flags`), `--no-write`,
  baza `mode=ro`, pickle historii z kopii w scratchu. Trzy podsłuchy tylko do odczytu:
  wyjście `live_centre` (środek wiersza SHEET), cechy strony w chwili meczu, próbki i
  środki jointów. Bazy jointu poszerzone w pamięci procesu o shots / fouls / offsides.
- Mecze z wierszami 2025-12-01 .. 2026-12-08: **81,272** (1,897,984 wierszy strony;
  526,772 jointów). Fit do 2026-08-05, hold-out od **2026-08-06**. 8,376 s, maks. RSS 16.9 GB.
- Wierność replayu: środki replayu vs żywe `05_sheet.json` z 12-01, 12-03, 12-07, 12-08 -
  322 pary stron (mecze obecne w obu): mediana |różnicy względnej| 0.5-5% na rodzinę,
  średnie zgodne do 2.5%. Barcelona - City nie ma wiersza w replayu (przyczyna niesprawdzona).
- Replay nie odtwarza (jak sam refit): schedule term, progi próbki (replay 8, SHEET 5).
  Zainstalowane stretche / closeness / GAME_STATE / referee fitowano na oknach do
  10-13 .. 10-21 - częściowo na tym fit i hold-out; kolumna "od 10-21" jest jedyną w
  pełni poza ich próbą.

## Wyniki H1

Bias = sum(y - c) / sum(c) (ujemny = środek za wysoki). Δ < 0 = mnożnik lepszy od
dzisiejszego środka (×1e3, na wiersz). Hold-out członu: do 8,000 wierszy na koszyk.
Testów jest ~200 (12 rodzin × ~17 koszyków); filtr fit + znak na hold-out i ocena
członu na hold-out to jedyna ochrona przed wielokrotnością.

| rodzina | wiersze fit / hold-out (mecze) | bias fit | bias hold-out | bias od 10-21 |
|---|---|---|---|---|
| corners_for | 134096 (35148) / 132372 (35676) | -1.0% [-1.4; -0.7] | -0.5% [-0.9; -0.1] | -0.9% [-1.4; -0.2] |
| corners_1h_for | 55794 (14449) / 38534 (10093) | -1.9% [-2.6; -1.1] | -1.5% [-2.4; -0.5] | -1.8% [-3.4; -0.2] |
| corners_2h_for | 55790 (14448) / 38530 (10091) | -1.3% [-2.0; -0.4] | -0.1% [-1.0; +0.9] | -1.1% [-2.7; +0.3] |
| shots_for | 108914 (28074) / 76856 (20091) | -0.5% [-0.8; -0.2] | +0.4% [-0.0; +0.7] | -0.5% [-1.1; -0.1] |
| shots_1h_for | 55708 (14425) / 38598 (10109) | -0.6% [-1.2; -0.1] | +0.6% [-0.0; +1.2] | -0.5% [-1.5; +0.6] |
| shots_on_target_for | 116408 (30027) / 100462 (26578) | -0.7% [-1.1; -0.3] | -0.2% [-0.7; +0.3] | -2.2% [-3.0; -1.4] |
| shots_on_target_1h_for | 54362 (14091) / 37800 (9907) | -1.1% [-2.0; -0.2] | +0.1% [-0.9; +1.1] | -1.0% [-2.6; +0.7] |
| fouls_for | 118448 (30900) / 91952 (24179) | -0.7% [-1.0; -0.5] | +0.4% [+0.1; +0.7] | -0.7% [-1.2; -0.2] |
| fouls_1h_for | 50532 (13295) / 37212 (9776) | -1.0% [-1.5; -0.6] | +0.9% [+0.3; +1.5] | +0.2% [-0.9; +1.1] |
| cards_points_for | 131210 (34097) / 101382 (26967) | -3.1% [-3.7; -2.6] | -0.3% [-1.0; +0.3] | +0.6% [-0.6; +1.8] |
| offsides_for | 121176 (31647) / 108830 (29061) | +0.4% [-0.3; +1.1] | -0.0% [-0.9; +0.8] | -0.6% [-2.4; +1.4] |
| offsides_1h_for | 54898 (14236) / 38120 (9997) | -0.2% [-1.4; +1.0] | -0.4% [-2.2; +1.1] | -0.7% [-3.4; +1.9] |

#### H1a - przewaga s

| rodzina | koszyk | n fit / hold | bias fit | bias hold-out | bias od 10-21 | filtr | mnożnik | Δ −loglik ×1e3 (hold) | Δ log loss linii ×1e3 (hold) | werdykt członu |
|---|---|---|---|---|---|---|---|---|---|---|
| corners_for | a sup (-inf,-1] | 14536 / 15662 | -1.2% [-2.4; +0.1] | +2.2% [+1.0; +3.5] | +1.4% [-0.8; +3.5] | — | | | | |
| corners_for | a sup (-1,-0.5] | 19487 / 18571 | +0.7% [-0.3; +1.8] | +2.2% [+1.2; +3.3] | +0.7% [-0.9; +2.6] | — | | | | |
| corners_for | a sup (-0.5,-0.15] | 20754 / 19845 | +0.3% [-0.5; +1.3] | +1.5% [+0.5; +2.5] | +1.9% [+0.2; +3.6] | — | | | | |
| corners_for | a sup (-0.15,0.15] | 20449 / 19396 | -0.8% [-1.7; -0.0] | -0.1% [-0.8; +0.9] | -0.7% [-2.5; +0.7] | PASS | ×0.992 | +0.16 [-0.13; +0.47] | +0.55 [-0.14; +1.31] | bez różnicy |
| corners_for | a sup (0.15,0.5] | 20930 / 20162 | -0.7% [-1.6; +0.2] | -0.3% [-1.1; +0.6] | -2.2% [-3.7; -0.7] | — | | | | |
| corners_for | a sup (0.5,1] | 19980 / 19207 | -1.5% [-2.4; -0.6] | -1.4% [-2.2; -0.5] | -0.7% [-2.2; +1.0] | PASS | ×0.985 | -0.09 [-0.74; +0.56] | +0.17 [-1.27; +1.55] | bez różnicy |
| corners_for | a sup (1,inf] | 15612 / 17257 | -2.7% [-3.8; -1.7] | -4.3% [-5.3; -3.4] | -3.9% [-5.5; -2.4] | PASS | ×0.973 | -3.10 [-4.21; -1.92] | -5.68 [-8.40; -3.06] | LEPIEJ (oba <0) |
| corners_1h_for | a sup (-inf,-1] | 6124 / 4508 | +2.5% [-0.6; +5.4] | +7.2% [+3.8; +10.6] | +7.7% [+2.5; +13.2] | — | | | | |
| corners_1h_for | a sup (-1,-0.5] | 8030 / 5526 | +3.0% [+0.6; +5.2] | +4.0% [+1.3; +6.9] | +3.1% [-1.1; +7.6] | PASS | ×1.030 | -1.17 [-2.39; -0.02] | -2.49 [-4.56; -0.33] | LEPIEJ (oba <0) |
| corners_1h_for | a sup (-0.5,-0.15] | 8576 / 5855 | +0.6% [-1.7; +2.7] | +2.9% [+0.4; +5.8] | +2.8% [-1.4; +7.2] | — | | | | |
| corners_1h_for | a sup (-0.15,0.15] | 8620 / 5695 | +0.0% [-1.9; +1.8] | +0.3% [-2.0; +2.5] | +0.5% [-3.8; +4.5] | — | | | | |
| corners_1h_for | a sup (0.15,0.5] | 8733 / 6003 | -2.2% [-3.9; -0.4] | -1.9% [-4.0; +0.3] | -5.0% [-8.7; -1.2] | PASS | ×0.978 | -0.19 [-1.06; +0.65] | -0.04 [-1.93; +1.86] | bez różnicy |
| corners_1h_for | a sup (0.5,1] | 8329 / 5728 | -3.6% [-5.6; -1.9] | -4.6% [-6.8; -2.4] | -4.0% [-8.0; -0.7] | PASS | ×0.964 | -1.64 [-3.30; -0.21] | -1.26 [-4.36; +1.88] | częściowo |
| corners_1h_for | a sup (1,inf] | 6550 / 4915 | -7.9% [-9.9; -6.0] | -8.9% [-11.3; -6.4] | -7.9% [-11.4; -4.1] | PASS | ×0.921 | -7.84 [-11.79; -3.54] | -10.84 [-20.28; -1.78] | LEPIEJ (oba <0) |
| corners_2h_for | a sup (-inf,-1] | 6124 / 4508 | -0.2% [-3.2; +2.6] | +2.9% [-0.7; +6.3] | +3.1% [-2.2; +8.2] | — | | | | |
| corners_2h_for | a sup (-1,-0.5] | 8030 / 5526 | +1.5% [-0.7; +3.8] | +1.9% [-0.6; +4.7] | +0.2% [-3.6; +3.9] | — | | | | |
| corners_2h_for | a sup (-0.5,-0.15] | 8576 / 5855 | +1.1% [-1.0; +3.0] | +1.7% [-0.6; +4.2] | +1.4% [-2.5; +5.3] | — | | | | |
| corners_2h_for | a sup (-0.15,0.15] | 8620 / 5695 | -1.3% [-2.9; +0.5] | -1.1% [-3.2; +0.8] | -2.3% [-5.8; +1.4] | — | | | | |
| corners_2h_for | a sup (0.15,0.5] | 8733 / 6003 | +0.3% [-1.6; +2.2] | +1.4% [-1.0; +3.8] | -2.0% [-6.0; +1.9] | — | | | | |
| corners_2h_for | a sup (0.5,1] | 8329 / 5728 | -3.7% [-5.5; -1.8] | +1.3% [-0.8; +3.3] | +1.1% [-2.4; +5.0] | — | | | | |
| corners_2h_for | a sup (1,inf] | 6550 / 4911 | -4.1% [-6.3; -2.2] | -5.9% [-8.2; -3.6] | -5.9% [-9.5; -2.0] | PASS | ×0.959 | -2.88 [-5.00; -0.90] | -4.98 [-9.28; -0.43] | LEPIEJ (oba <0) |
| shots_for | a sup (-inf,-1] | 11696 / 8917 | +2.3% [+1.2; +3.4] | +2.9% [+1.8; +4.1] | +1.7% [-0.2; +3.6] | PASS | ×1.023 | -2.18 [-3.67; -0.66] | -4.91 [-8.45; -1.39] | LEPIEJ (oba <0) |
| shots_for | a sup (-1,-0.5] | 16081 / 11100 | +1.1% [+0.4; +1.9] | +1.7% [+0.9; +2.6] | +1.6% [-0.1; +3.1] | PASS | ×1.011 | -1.01 [-1.62; -0.27] | -3.14 [-4.68; -1.57] | LEPIEJ (oba <0) |
| shots_for | a sup (-0.5,-0.15] | 17144 / 11980 | +0.6% [-0.1; +1.3] | +1.3% [+0.3; +2.1] | +0.3% [-1.2; +1.6] | — | | | | |
| shots_for | a sup (-0.15,0.15] | 16983 / 11574 | -0.3% [-1.0; +0.3] | +0.6% [-0.2; +1.3] | -1.0% [-2.3; +0.2] | — | | | | |
| shots_for | a sup (0.15,0.5] | 17244 / 12040 | -1.0% [-1.7; -0.4] | +0.7% [-0.1; +1.5] | -0.6% [-2.0; +0.8] | — | | | | |
| shots_for | a sup (0.5,1] | 16379 / 11315 | -1.4% [-2.1; -0.6] | +0.1% [-0.7; +0.9] | +0.1% [-1.3; +1.6] | — | | | | |
| shots_for | a sup (1,inf] | 12385 / 9546 | -2.7% [-3.4; -1.9] | -2.9% [-3.7; -2.0] | -3.7% [-5.1; -2.3] | PASS | ×0.973 | -1.64 [-3.47; +0.25] | -4.88 [-9.65; -0.73] | częściowo |
| shots_1h_for | a sup (-inf,-1] | 6130 / 4511 | -0.4% [-2.4; +1.5] | +2.0% [-0.2; +4.1] | +2.1% [-1.7; +5.8] | — | | | | |
| shots_1h_for | a sup (-1,-0.5] | 8017 / 5536 | -0.7% [-2.0; +0.7] | +0.2% [-1.7; +1.9] | +0.4% [-2.3; +3.3] | — | | | | |
| shots_1h_for | a sup (-0.5,-0.15] | 8567 / 5871 | -0.7% [-2.2; +0.6] | +0.8% [-0.8; +2.4] | -0.2% [-2.7; +2.3] | — | | | | |
| shots_1h_for | a sup (-0.15,0.15] | 8573 / 5700 | +0.3% [-0.9; +1.4] | +0.4% [-1.0; +2.0] | -1.0% [-3.8; +1.2] | — | | | | |
| shots_1h_for | a sup (0.15,0.5] | 8721 / 6017 | -0.7% [-1.9; +0.4] | +0.9% [-0.6; +2.5] | +0.4% [-2.1; +3.0] | — | | | | |
| shots_1h_for | a sup (0.5,1] | 8312 / 5735 | -0.1% [-1.5; +1.1] | +1.2% [-0.3; +2.8] | +0.0% [-2.4; +2.3] | — | | | | |
| shots_1h_for | a sup (1,inf] | 6552 / 4920 | -0.9% [-2.2; +0.5] | -0.5% [-1.9; +1.1] | -3.0% [-5.4; -0.5] | — | | | | |
| shots_on_target_for | a sup (-inf,-1] | 12595 / 11525 | -0.7% [-2.0; +0.8] | +0.4% [-1.1; +2.0] | -0.1% [-2.7; +2.5] | — | | | | |
| shots_on_target_for | a sup (-1,-0.5] | 17215 / 14400 | -0.6% [-1.8; +0.5] | +0.0% [-1.2; +1.2] | -0.8% [-2.7; +1.3] | — | | | | |
| shots_on_target_for | a sup (-0.5,-0.15] | 18313 / 15613 | +0.3% [-0.7; +1.4] | -0.1% [-1.2; +1.0] | -2.4% [-4.2; -0.2] | — | | | | |
| shots_on_target_for | a sup (-0.15,0.15] | 18058 / 15176 | -0.9% [-1.9; +0.1] | -0.9% [-2.0; +0.1] | -3.3% [-5.1; -1.5] | — | | | | |
| shots_on_target_for | a sup (0.15,0.5] | 18392 / 15838 | -1.1% [-2.0; -0.3] | +0.3% [-0.8; +1.3] | -1.1% [-2.8; +0.7] | — | | | | |
| shots_on_target_for | a sup (0.5,1] | 17505 / 14833 | -0.8% [-1.8; +0.0] | -0.3% [-1.4; +0.8] | -2.3% [-3.9; -0.7] | — | | | | |
| shots_on_target_for | a sup (1,inf] | 13290 / 12579 | -0.5% [-1.5; +0.5] | -0.3% [-1.5; +0.8] | -3.6% [-5.6; -1.8] | — | | | | |
| shots_on_target_1h_for | a sup (-inf,-1] | 5994 / 4434 | +0.6% [-2.6; +3.6] | +2.3% [-1.7; +6.1] | +4.4% [-1.6; +9.9] | — | | | | |
| shots_on_target_1h_for | a sup (-1,-0.5] | 7850 / 5396 | -0.7% [-2.9; +1.8] | +1.6% [-1.0; +4.2] | +4.7% [+0.9; +8.8] | — | | | | |
| shots_on_target_1h_for | a sup (-0.5,-0.15] | 8302 / 5738 | -1.4% [-3.6; +0.8] | +1.6% [-1.0; +4.3] | +1.5% [-2.2; +5.4] | — | | | | |
| shots_on_target_1h_for | a sup (-0.15,0.15] | 8364 / 5598 | -1.2% [-3.1; +0.6] | -1.1% [-3.6; +1.6] | -2.0% [-6.3; +2.0] | — | | | | |
| shots_on_target_1h_for | a sup (0.15,0.5] | 8468 / 5889 | -0.3% [-2.0; +1.4] | +0.3% [-2.2; +2.8] | -0.2% [-4.1; +3.7] | — | | | | |
| shots_on_target_1h_for | a sup (0.5,1] | 8136 / 5601 | -1.3% [-3.1; +0.5] | +0.3% [-1.9; +2.8] | -1.1% [-4.2; +2.4] | — | | | | |
| shots_on_target_1h_for | a sup (1,inf] | 6428 / 4836 | -1.9% [-3.9; +0.2] | -2.6% [-4.6; -0.3] | -7.9% [-11.4; -4.2] | — | | | | |
| fouls_for | a sup (-inf,-1] | 12658 / 10494 | -3.8% [-4.5; -3.1] | -2.6% [-3.5; -1.8] | -3.6% [-4.9; -2.3] | PASS | ×0.962 | -2.73 [-6.29; +0.69] | -2.75 [-10.97; +4.54] | bez różnicy |
| fouls_for | a sup (-1,-0.5] | 17312 / 13227 | -0.6% [-1.1; +0.0] | +0.4% [-0.3; +1.1] | -1.1% [-2.2; +0.0] | — | | | | |
| fouls_for | a sup (-0.5,-0.15] | 18471 / 14365 | +0.4% [-0.1; +1.0] | +1.5% [+0.8; +2.1] | +0.9% [-0.2; +2.0] | — | | | | |
| fouls_for | a sup (-0.15,0.15] | 18257 / 13927 | +0.3% [-0.3; +0.9] | +2.1% [+1.4; +2.8] | +1.1% [-0.1; +2.3] | — | | | | |
| fouls_for | a sup (0.15,0.5] | 18595 / 14502 | +0.3% [-0.2; +0.9] | +0.5% [-0.1; +1.1] | +0.0% [-1.1; +1.0] | — | | | | |
| fouls_for | a sup (0.5,1] | 17665 / 13554 | +0.2% [-0.4; +0.7] | +0.5% [-0.2; +1.2] | -0.8% [-1.9; +0.2] | — | | | | |
| fouls_for | a sup (1,inf] | 13524 / 11379 | -2.7% [-3.4; -2.0] | -0.6% [-1.4; +0.1] | -1.9% [-3.1; -0.7] | PASS | ×0.973 | +2.15 [-0.09; +4.60] | +5.12 [+0.08; +9.76] | GORZEJ |
| fouls_1h_for | a sup (-inf,-1] | 5529 / 4380 | -2.9% [-4.4; -1.6] | -0.0% [-1.9; +1.7] | -1.5% [-4.1; +1.1] | PASS | ×0.971 | -0.44 [-3.18; +2.49] | -5.10 [-10.86; +0.10] | bez różnicy |
| fouls_1h_for | a sup (-1,-0.5] | 7234 / 5341 | -0.9% [-2.0; +0.3] | +2.1% [+0.8; +3.4] | +0.9% [-1.4; +3.2] | — | | | | |
| fouls_1h_for | a sup (-0.5,-0.15] | 7784 / 5668 | +0.1% [-1.1; +1.2] | +3.4% [+2.2; +4.8] | +4.2% [+2.1; +6.5] | — | | | | |
| fouls_1h_for | a sup (-0.15,0.15] | 7905 / 5473 | +0.2% [-0.9; +1.2] | +3.2% [+1.9; +4.6] | +2.8% [+0.5; +5.2] | — | | | | |
| fouls_1h_for | a sup (0.15,0.5] | 8061 / 5827 | +0.5% [-0.7; +1.5] | +0.3% [-1.0; +1.5] | +0.4% [-1.7; +2.6] | — | | | | |
| fouls_1h_for | a sup (0.5,1] | 7607 / 5572 | -0.9% [-2.0; +0.3] | -1.7% [-3.1; -0.3] | -3.0% [-5.1; -1.2] | — | | | | |
| fouls_1h_for | a sup (1,inf] | 6092 / 4797 | -4.9% [-6.1; -3.6] | -1.6% [-3.2; -0.1] | -2.8% [-5.3; -0.0] | PASS | ×0.951 | -4.11 [-7.61; +0.21] | -14.57 [-21.80; -6.44] | częściowo |
| cards_points_for | a sup (-inf,-1] | 14789 / 12738 | -10.2% [-11.4; -8.8] | -7.2% [-8.7; -5.8] | -7.5% [-10.0; -4.9] | PASS | ×0.898 | -4.65 [-8.42; -0.81] | -10.41 [-18.36; -3.18] | LEPIEJ (oba <0) |
| cards_points_for | a sup (-1,-0.5] | 19048 / 14254 | -2.3% [-3.6; -1.1] | +0.2% [-1.2; +1.6] | +0.3% [-2.1; +2.5] | — | | | | |
| cards_points_for | a sup (-0.5,-0.15] | 19906 / 15122 | +0.6% [-0.5; +1.9] | +3.4% [+1.9; +4.8] | +4.4% [+2.2; +6.7] | — | | | | |
| cards_points_for | a sup (-0.15,0.15] | 19318 / 14603 | -0.2% [-1.4; +0.9] | +2.9% [+1.2; +4.3] | +2.8% [-0.3; +5.3] | — | | | | |
| cards_points_for | a sup (0.15,0.5] | 20024 / 15285 | +1.7% [+0.5; +3.0] | +2.1% [+0.8; +3.5] | +4.5% [+2.2; +7.2] | PASS | ×1.017 | -0.22 [-0.78; +0.36] | -0.24 [-1.28; +0.80] | bez różnicy |
| cards_points_for | a sup (0.5,1] | 19429 / 14644 | -0.5% [-1.7; +0.7] | +1.2% [-0.3; +2.7] | +1.9% [-0.9; +4.4] | — | | | | |
| cards_points_for | a sup (1,inf] | 15674 / 13638 | -8.0% [-9.5; -6.6] | -2.3% [-4.2; -0.5] | -0.6% [-3.6; +2.4] | PASS | ×0.920 | +2.59 [-0.16; +5.22] | +2.58 [-2.62; +7.37] | bez różnicy |
| offsides_for | a sup (-inf,-1] | 12896 / 12531 | -0.3% [-2.1; +1.6] | -1.5% [-3.6; +0.8] | -4.0% [-7.1; -0.9] | — | | | | |
| offsides_for | a sup (-1,-0.5] | 17651 / 15270 | +1.0% [-0.6; +2.6] | -1.0% [-2.8; +0.8] | -2.5% [-5.2; +0.5] | — | | | | |
| offsides_for | a sup (-0.5,-0.15] | 18914 / 16656 | +1.4% [-0.1; +3.0] | -0.4% [-2.1; +1.1] | -1.2% [-4.2; +1.4] | — | | | | |
| offsides_for | a sup (-0.15,0.15] | 18580 / 16337 | -0.1% [-1.7; +1.4] | -0.8% [-2.5; +0.9] | -1.4% [-4.2; +1.3] | — | | | | |
| offsides_for | a sup (0.15,0.5] | 19026 / 16913 | -1.1% [-2.4; +0.3] | +0.8% [-2.4; +6.0] | +4.1% [-3.3; +15.5] | — | | | | |
| offsides_for | a sup (0.5,1] | 18042 / 15801 | -0.3% [-2.0; +1.0] | +0.4% [-1.4; +2.0] | -1.0% [-3.7; +2.0] | — | | | | |
| offsides_for | a sup (1,inf] | 13827 / 13830 | +1.9% [-0.0; +3.7] | +1.0% [-0.8; +2.9] | -0.0% [-3.1; +3.1] | — | | | | |
| offsides_1h_for | a sup (-inf,-1] | 6021 / 4441 | -4.6% [-8.4; -0.8] | -6.5% [-10.8; -2.0] | -7.2% [-14.2; -0.6] | PASS | ×0.954 | -1.33 [-3.07; +0.43] | -2.10 [-4.17; +0.28] | bez różnicy |
| offsides_1h_for | a sup (-1,-0.5] | 7903 / 5473 | -4.5% [-7.6; -1.0] | -3.2% [-7.0; +1.1] | -0.9% [-6.9; +5.4] | PASS | ×0.955 | -0.24 [-1.63; +0.90] | -0.91 [-2.73; +1.14] | bez różnicy |
| offsides_1h_for | a sup (-0.5,-0.15] | 8459 / 5792 | +1.7% [-1.2; +4.7] | -1.6% [-5.2; +2.4] | -3.0% [-8.5; +2.8] | — | | | | |
| offsides_1h_for | a sup (-0.15,0.15] | 8430 / 5647 | -2.2% [-5.2; +0.8] | -5.2% [-9.2; -1.8] | -5.1% [-11.1; +1.6] | — | | | | |
| offsides_1h_for | a sup (0.15,0.5] | 8621 / 5936 | -0.2% [-3.1; +2.7] | -1.1% [-5.0; +2.5] | -4.0% [-10.0; +1.9] | — | | | | |
| offsides_1h_for | a sup (0.5,1] | 8208 / 5671 | +0.1% [-2.8; +3.2] | +6.8% [+2.6; +10.6] | +3.4% [-3.1; +9.8] | — | | | | |
| offsides_1h_for | a sup (1,inf] | 6430 / 4856 | +7.8% [+4.3; +12.1] | +7.3% [+2.8; +12.0] | +11.3% [+4.7; +17.4] | PASS | ×1.078 | -2.03 [-4.41; +0.48] | -2.27 [-6.06; +1.41] | bez różnicy |

#### H1b - obrona rywala def(opp)

| rodzina | koszyk | n fit / hold | bias fit | bias hold-out | bias od 10-21 | filtr | mnożnik | Δ −loglik ×1e3 (hold) | Δ log loss linii ×1e3 (hold) | werdykt członu |
|---|---|---|---|---|---|---|---|---|---|---|
| corners_for | b def_opp Q1 (-inf,0.892] | 26240 / 26112 | -0.3% [-1.2; +0.7] | -0.2% [-1.1; +0.7] | -1.6% [-3.0; -0.0] | — | | | | |
| corners_for | b def_opp Q2 (0.892,0.961] | 26240 / 25406 | -0.7% [-1.6; +0.2] | +1.7% [+0.7; +2.7] | +1.6% [-0.1; +3.1] | — | | | | |
| corners_for | b def_opp Q3 (0.961,1.016] | 26240 / 24732 | +0.4% [-0.4; +1.4] | -0.5% [-1.4; +0.4] | -1.0% [-2.5; +0.5] | — | | | | |
| corners_for | b def_opp Q4 (1.016,1.082] | 26240 / 24750 | -1.9% [-2.8; -1.0] | -1.3% [-2.2; -0.4] | -1.4% [-3.0; +0.2] | PASS | ×0.981 | +0.05 [-0.78; +0.84] | +0.62 [-1.26; +2.40] | bez różnicy |
| corners_for | b def_opp Q5 (1.082,inf] | 26240 / 25474 | -2.8% [-3.6; -1.9] | -3.6% [-4.5; -2.7] | -2.9% [-4.2; -1.7] | PASS | ×0.972 | -2.42 [-3.47; -1.17] | -3.79 [-6.46; -0.96] | LEPIEJ (oba <0) |
| corners_1h_for | b def_opp Q1 (-inf,0.882] | 10922 / 8936 | +1.4% [-0.9; +3.6] | +1.5% [-0.9; +3.7] | +1.0% [-2.6; +4.6] | — | | | | |
| corners_1h_for | b def_opp Q2 (0.882,0.952] | 10920 / 6524 | -0.7% [-2.7; +1.3] | -2.3% [-4.7; +0.3] | -2.2% [-6.2; +1.8] | — | | | | |
| corners_1h_for | b def_opp Q3 (0.952,1.013] | 10920 / 6578 | -1.3% [-3.4; +0.7] | +1.3% [-1.2; +3.8] | +0.4% [-3.7; +4.7] | — | | | | |
| corners_1h_for | b def_opp Q4 (1.013,1.084] | 10922 / 7238 | -3.5% [-5.3; -1.7] | -2.3% [-4.4; -0.1] | -2.4% [-6.0; +1.5] | PASS | ×0.965 | +0.08 [-1.17; +1.44] | +1.31 [-1.75; +4.29] | bez różnicy |
| corners_1h_for | b def_opp Q5 (1.084,inf] | 10920 / 8096 | -4.6% [-6.4; -3.0] | -5.0% [-7.0; -2.9] | -4.9% [-8.4; -1.5] | PASS | ×0.954 | -1.63 [-3.56; +0.26] | -2.28 [-5.87; +1.49] | bez różnicy |
| corners_2h_for | b def_opp Q1 (-inf,0.901] | 10920 / 8432 | +0.3% [-1.7; +2.4] | -0.8% [-3.1; +1.7] | -1.9% [-5.1; +1.3] | — | | | | |
| corners_2h_for | b def_opp Q2 (0.901,0.962] | 10920 / 6696 | -0.5% [-2.7; +1.7] | +0.9% [-1.8; +3.1] | +0.7% [-3.4; +5.2] | — | | | | |
| corners_2h_for | b def_opp Q3 (0.962,1.013] | 10920 / 6512 | -0.5% [-2.6; +1.2] | +0.8% [-2.0; +3.4] | -1.1% [-5.2; +2.6] | — | | | | |
| corners_2h_for | b def_opp Q4 (1.013,1.074] | 10920 / 7240 | -2.8% [-4.7; -1.1] | -0.9% [-3.1; +1.2] | -2.0% [-5.8; +2.5] | PASS | ×0.972 | +0.38 [-0.73; +1.39] | +1.01 [-1.22; +3.32] | bez różnicy |
| corners_2h_for | b def_opp Q5 (1.074,inf] | 10920 / 8490 | -3.3% [-5.0; -1.5] | -0.8% [-2.7; +1.1] | -1.6% [-5.2; +1.9] | PASS | ×0.967 | +0.79 [-0.47; +2.04] | +2.17 [-0.53; +4.88] | bez różnicy |
| shots_for | b def_opp Q1 (-inf,0.858] | 21380 / 15252 | +1.6% [+0.9; +2.3] | +1.9% [+0.9; +2.7] | -0.2% [-1.5; +1.1] | PASS | ×1.016 | -1.10 [-1.99; -0.20] | -2.90 [-5.02; -0.77] | LEPIEJ (oba <0) |
| shots_for | b def_opp Q2 (0.858,0.943] | 21378 / 14406 | +0.7% [+0.0; +1.4] | +1.6% [+0.8; +2.5] | -0.1% [-1.4; +1.1] | PASS | ×1.007 | -0.90 [-1.39; -0.40] | -2.01 [-3.04; -1.02] | LEPIEJ (oba <0) |
| shots_for | b def_opp Q3 (0.943,1.016] | 21378 / 14232 | -0.9% [-1.7; -0.2] | +0.5% [-0.4; +1.3] | -0.1% [-1.5; +1.2] | — | | | | |
| shots_for | b def_opp Q4 (1.016,1.103] | 21378 / 14474 | -1.4% [-2.0; -0.7] | -0.3% [-1.0; +0.5] | -0.7% [-2.1; +0.5] | PASS | ×0.986 | +0.37 [-0.49; +1.09] | +1.40 [-0.56; +3.56] | bez różnicy |
| shots_for | b def_opp Q5 (1.103,inf] | 21378 / 16148 | -2.8% [-3.4; -2.2] | -2.6% [-3.3; -1.9] | -2.4% [-3.7; -1.3] | PASS | ×0.972 | -1.16 [-2.86; +0.58] | -3.35 [-7.65; +1.06] | bez różnicy |
| shots_1h_for | b def_opp Q1 (-inf,0.868] | 10906 / 7824 | +0.5% [-0.9; +2.0] | +0.5% [-1.0; +1.9] | -0.8% [-3.3; +1.7] | — | | | | |
| shots_1h_for | b def_opp Q2 (0.868,0.946] | 10906 / 7298 | -0.5% [-1.8; +1.0] | +2.3% [+0.6; +3.9] | +2.7% [+0.0; +5.3] | — | | | | |
| shots_1h_for | b def_opp Q3 (0.946,1.013] | 10906 / 6748 | -0.7% [-2.0; +0.4] | -0.4% [-2.0; +1.0] | -0.8% [-3.1; +1.8] | — | | | | |
| shots_1h_for | b def_opp Q4 (1.013,1.093] | 10904 / 7108 | -1.8% [-2.9; -0.6] | -0.2% [-1.7; +1.4] | -2.8% [-4.8; -0.6] | PASS | ×0.982 | +0.69 [-0.39; +1.77] | +2.76 [+0.40; +5.33] | GORZEJ |
| shots_1h_for | b def_opp Q5 (1.093,inf] | 10906 / 8460 | -1.6% [-2.8; -0.5] | -1.3% [-2.6; -0.1] | -1.8% [-3.8; +0.5] | PASS | ×0.984 | -0.04 [-0.90; +0.74] | +0.49 [-1.53; +2.49] | bez różnicy |
| shots_on_target_for | b def_opp Q1 (-inf,0.865] | 22886 / 21130 | -0.1% [-1.2; +1.0] | +0.5% [-0.6; +1.6] | -1.1% [-2.7; +0.6] | — | | | | |
| shots_on_target_for | b def_opp Q2 (0.865,0.943] | 22884 / 18076 | -0.5% [-1.4; +0.5] | -0.1% [-1.1; +1.1] | -2.1% [-4.0; -0.1] | — | | | | |
| shots_on_target_for | b def_opp Q3 (0.943,1.011] | 22884 / 18154 | -1.1% [-2.0; -0.1] | -0.4% [-1.6; +0.7] | -3.7% [-5.7; -1.9] | PASS | ×0.989 | +0.11 [-0.35; +0.61] | +0.73 [-0.26; +1.75] | bez różnicy |
| shots_on_target_for | b def_opp Q4 (1.011,1.093] | 22886 / 19012 | -1.1% [-2.1; -0.3] | -1.3% [-2.2; -0.2] | -2.3% [-4.2; -0.4] | PASS | ×0.989 | -0.34 [-0.85; +0.15] | +0.15 [-0.87; +1.23] | bez różnicy |
| shots_on_target_for | b def_opp Q5 (1.093,inf] | 22884 / 20814 | -1.8% [-2.7; -1.0] | -2.8% [-3.8; -1.9] | -3.7% [-5.3; -2.2] | PASS | ×0.982 | -0.97 [-1.96; -0.15] | -1.78 [-3.62; +0.23] | częściowo |
| shots_on_target_1h_for | b def_opp Q1 (-inf,0.868] | 10636 / 8424 | +1.3% [-0.8; +3.6] | +2.0% [-0.5; +4.3] | +3.0% [-0.9; +6.8] | — | | | | |
| shots_on_target_1h_for | b def_opp Q2 (0.868,0.945] | 10636 / 6576 | +1.1% [-0.9; +3.4] | +1.6% [-0.7; +4.3] | +2.5% [-2.1; +6.4] | — | | | | |
| shots_on_target_1h_for | b def_opp Q3 (0.945,1.011] | 10636 / 6328 | -2.6% [-4.7; -0.9] | +1.4% [-0.9; +4.1] | -0.7% [-4.6; +3.3] | — | | | | |
| shots_on_target_1h_for | b def_opp Q4 (1.011,1.091] | 10634 / 7012 | -2.0% [-4.1; -0.0] | -1.3% [-3.7; +1.0] | -3.3% [-6.9; +0.3] | PASS | ×0.980 | +0.00 [-0.82; +0.91] | +0.22 [-1.64; +2.13] | bez różnicy |
| shots_on_target_1h_for | b def_opp Q5 (1.091,inf] | 10636 / 8312 | -3.3% [-5.1; -1.7] | -4.4% [-6.5; -2.4] | -5.6% [-8.6; -2.3] | PASS | ×0.967 | -1.62 [-2.87; -0.42] | -3.13 [-5.83; -0.72] | LEPIEJ (oba <0) |
| fouls_for | b def_opp Q1 (-inf,0.918] | 23182 / 18130 | -2.3% [-2.9; -1.7] | -0.9% [-1.6; -0.3] | -2.9% [-4.0; -1.7] | PASS | ×0.977 | +0.54 [-1.25; +2.38] | +3.13 [-1.02; +6.91] | bez różnicy |
| fouls_for | b def_opp Q2 (0.918,0.974] | 23180 / 17862 | -1.5% [-2.1; -1.0] | -0.0% [-0.7; +0.6] | -1.3% [-2.5; -0.3] | PASS | ×0.985 | +1.46 [+0.25; +2.59] | +3.42 [+0.83; +6.20] | GORZEJ |
| fouls_for | b def_opp Q3 (0.974,1.022] | 23180 / 17138 | -0.4% [-0.9; +0.2] | +0.0% [-0.6; +0.7] | -0.7% [-1.7; +0.3] | — | | | | |
| fouls_for | b def_opp Q4 (1.022,1.079] | 23182 / 16598 | -0.4% [-0.9; +0.1] | +1.1% [+0.4; +1.7] | -0.5% [-1.6; +0.6] | — | | | | |
| fouls_for | b def_opp Q5 (1.079,inf] | 23180 / 19474 | +0.5% [-0.1; +1.0] | +1.4% [+0.8; +2.0] | +1.2% [+0.2; +2.2] | — | | | | |
| fouls_1h_for | b def_opp Q1 (-inf,0.928] | 9894 / 8350 | -2.9% [-4.0; -1.8] | -0.6% [-2.0; +0.7] | -4.1% [-6.1; -2.0] | PASS | ×0.971 | -2.59 [-4.63; -0.57] | -6.79 [-10.97; -2.83] | LEPIEJ (oba <0) |
| fouls_1h_for | b def_opp Q2 (0.928,0.976] | 9892 / 6416 | -2.3% [-3.4; -1.3] | +1.3% [-0.1; +2.8] | +1.8% [-0.6; +4.2] | — | | | | |
| fouls_1h_for | b def_opp Q3 (0.976,1.019] | 9892 / 5998 | -1.1% [-2.4; +0.1] | +1.0% [-0.6; +2.4] | +0.1% [-2.2; +2.6] | — | | | | |
| fouls_1h_for | b def_opp Q4 (1.019,1.070] | 9892 / 6314 | -1.0% [-2.2; +0.1] | +1.5% [+0.1; +2.9] | +1.9% [-0.1; +4.1] | — | | | | |
| fouls_1h_for | b def_opp Q5 (1.070,inf] | 9892 / 8918 | +1.3% [+0.3; +2.4] | +1.3% [+0.2; +2.5] | +1.0% [-0.7; +2.9] | PASS | ×1.013 | +1.38 [+0.47; +2.30] | +2.85 [+1.10; +4.59] | GORZEJ |
| cards_points_for | b def_opp Q1 (-inf,0.966] | 25660 / 23604 | -7.7% [-8.9; -6.4] | -2.7% [-4.3; -1.5] | -0.9% [-3.1; +1.5] | PASS | ×0.923 | +2.29 [-0.54; +5.09] | +3.02 [-1.79; +8.19] | bez różnicy |
| cards_points_for | b def_opp Q2 (0.966,0.989] | 25660 / 17294 | -4.7% [-6.0; -3.6] | -2.1% [-3.6; -0.6] | -1.5% [-4.0; +1.5] | PASS | ×0.953 | -0.63 [-2.54; +1.09] | -1.03 [-4.39; +1.93] | bez różnicy |
| cards_points_for | b def_opp Q3 (0.989,1.010] | 25660 / 16860 | -3.4% [-4.5; -2.2] | -1.4% [-2.7; +0.3] | -1.0% [-3.5; +1.6] | PASS | ×0.966 | +0.31 [-0.97; +1.68] | -0.76 [-3.29; +1.57] | bez różnicy |
| cards_points_for | b def_opp Q4 (1.010,1.036] | 25660 / 17518 | -0.6% [-1.7; +0.7] | +2.6% [+1.2; +4.0] | +2.6% [+0.1; +5.3] | — | | | | |
| cards_points_for | b def_opp Q5 (1.036,inf] | 25660 / 21838 | +0.8% [-0.3; +2.0] | +2.9% [+1.7; +4.3] | +4.0% [+1.8; +6.3] | — | | | | |
| offsides_for | b def_opp Q1 (-inf,0.791] | 23726 / 21438 | -7.2% [-8.7; -5.5] | -4.6% [-6.4; -2.8] | -6.2% [-9.3; -3.3] | PASS | ×0.928 | -0.09 [-1.90; +1.97] | +1.11 [-2.22; +4.55] | bez różnicy |
| offsides_for | b def_opp Q2 (0.791,0.911] | 23726 / 21128 | -4.6% [-6.1; -3.1] | -5.5% [-6.9; -4.1] | -7.6% [-10.4; -4.8] | PASS | ×0.954 | -2.32 [-3.58; -1.05] | -3.87 [-6.36; -1.51] | LEPIEJ (oba <0) |
| offsides_for | b def_opp Q3 (0.911,1.023] | 23726 / 20496 | -2.0% [-3.5; -0.5] | -3.0% [-4.6; -1.2] | -2.9% [-5.7; +0.2] | PASS | ×0.980 | -0.22 [-0.81; +0.44] | -0.30 [-1.31; +0.88] | bez różnicy |
| offsides_for | b def_opp Q4 (1.023,1.166] | 23726 / 20270 | +1.8% [+0.4; +3.4] | -0.3% [-1.9; +1.4] | -1.3% [-3.9; +1.5] | — | | | | |
| offsides_for | b def_opp Q5 (1.166,inf] | 23726 / 21174 | +8.7% [+7.2; +10.1] | +6.6% [+5.1; +8.1] | +5.6% [+3.4; +8.1] | PASS | ×1.087 | -3.99 [-6.65; -1.34] | -9.42 [-14.69; -5.33] | LEPIEJ (oba <0) |
| offsides_1h_for | b def_opp Q1 (-inf,0.800] | 0 / 0 | — | — | — | brak def | — | — | — | — |
| offsides_1h_for | b def_opp Q2 (0.800,0.950] | 0 / 0 | — | — | — | brak def | — | — | — | — |
| offsides_1h_for | b def_opp Q3 (0.950,1.050] | 0 / 0 | — | — | — | brak def | — | — | — | — |
| offsides_1h_for | b def_opp Q4 (1.050,1.200] | 0 / 0 | — | — | — | brak def | — | — | — | — |
| offsides_1h_for | b def_opp Q5 (1.200,inf] | 0 / 0 | — | — | — | brak def | — | — | — | — |

#### H1c - top vs top / UEFA

| rodzina | koszyk | n fit / hold | bias fit | bias hold-out | bias od 10-21 | filtr | mnożnik | Δ −loglik ×1e3 (hold) | Δ log loss linii ×1e3 (hold) | werdykt członu |
|---|---|---|---|---|---|---|---|---|---|---|
| corners_for | c top-vs-top (str>=0.761) | 3147 / 4203 | -2.0% [-4.5; +0.4] | -0.9% [-3.2; +1.2] | -3.9% [-7.4; -0.1] | — | | | | |
| corners_for | c top-vs-top outside UEFA | 2929 / 3759 | -2.1% [-4.3; +0.3] | -1.0% [-3.4; +1.3] | -3.6% [-6.9; -0.0] | — | | | | |
| corners_for | c UEFA all | 1272 / 1696 | -1.7% [-6.1; +2.4] | -1.8% [-5.3; +1.8] | -4.7% [-10.3; +0.5] | — | | | | |
| corners_for | c UEFA top-vs-top | 218 / 444 | -1.1% [-10.7; +8.6] | -0.1% [-6.6; +6.7] | -6.6% [-16.8; +3.2] | — | | | | |
| corners_for | c UEFA top own vs weaker | 297 / 422 | -7.9% [-17.1; +1.6] | -6.9% [-14.0; +0.5] | -7.0% [-19.5; +5.4] | — | | | | |
| corners_1h_for | c top-vs-top (str>=0.753) | 1328 / 1188 | -3.2% [-8.2; +2.3] | -6.4% [-12.0; -1.4] | -8.3% [-15.7; -0.5] | — | | | | |
| corners_1h_for | c top-vs-top outside UEFA | 1120 / 883 | -2.7% [-8.6; +3.7] | -4.8% [-10.5; +1.8] | -8.4% [-17.2; -0.3] | — | | | | |
| corners_1h_for | c UEFA all | 1138 / 1156 | -0.8% [-6.5; +4.7] | -6.0% [-11.7; -0.5] | -6.4% [-14.1; +0.8] | — | | | | |
| corners_1h_for | c UEFA top-vs-top | 208 / 305 | -6.3% [-16.8; +4.6] | -11.1% [-21.8; -0.6] | -8.3% [-21.6; +8.0] | — | | | | |
| corners_1h_for | c UEFA top own vs weaker | 244 / 264 | -2.6% [-15.2; +11.9] | +7.0% [-5.1; +18.6] | +3.6% [-10.7; +19.0] | — | | | | |
| corners_2h_for | c top-vs-top (str>=0.753) | 1328 / 1188 | -1.3% [-5.8; +3.6] | -5.4% [-11.0; -0.1] | -8.5% [-16.3; -0.4] | — | | | | |
| corners_2h_for | c top-vs-top outside UEFA | 1120 / 883 | -1.3% [-6.2; +3.8] | -6.2% [-12.1; +0.2] | -8.5% [-17.6; +0.6] | — | | | | |
| corners_2h_for | c UEFA all | 1138 / 1156 | -6.2% [-11.2; -1.2] | -2.1% [-7.0; +3.0] | -3.2% [-10.4; +3.2] | PASS | ×0.938 | +1.62 [-3.68; +7.38] | +5.64 [-5.18; +16.69] | bez różnicy |
| corners_2h_for | c UEFA top-vs-top | 208 / 305 | -1.5% [-14.1; +10.3] | -3.1% [-12.6; +8.8] | -8.5% [-21.7; +4.5] | — | | | | |
| corners_2h_for | c UEFA top own vs weaker | 244 / 264 | -7.0% [-18.7; +6.8] | -12.1% [-22.1; +0.1] | -8.8% [-23.8; +7.5] | — | | | | |
| shots_for | c top-vs-top (str>=0.757) | 2639 / 2387 | +0.4% [-1.5; +2.1] | +3.0% [+1.2; +5.1] | +1.2% [-1.9; +4.0] | — | | | | |
| shots_for | c top-vs-top outside UEFA | 2417 / 2029 | +0.7% [-1.2; +2.7] | +2.7% [+0.6; +5.0] | +1.5% [-1.4; +4.6] | — | | | | |
| shots_for | c UEFA all | 1264 / 1324 | -0.7% [-3.5; +2.3] | +1.1% [-1.4; +3.4] | -2.4% [-5.8; +1.0] | — | | | | |
| shots_for | c UEFA top-vs-top | 222 / 358 | -2.6% [-8.8; +4.4] | +4.5% [-0.0; +9.5] | -0.6% [-6.6; +6.1] | — | | | | |
| shots_for | c UEFA top own vs weaker | 289 / 321 | -3.0% [-9.3; +2.8] | +0.5% [-4.2; +5.7] | -4.4% [-11.1; +2.2] | — | | | | |
| shots_1h_for | c top-vs-top (str>=0.752) | 1321 / 1196 | -3.4% [-6.5; -0.2] | +3.3% [+0.0; +7.1] | +2.5% [-2.5; +7.4] | — | | | | |
| shots_1h_for | c top-vs-top outside UEFA | 1113 / 891 | -3.4% [-7.2; +0.2] | +4.7% [+0.5; +8.7] | +4.1% [-2.1; +10.7] | — | | | | |
| shots_1h_for | c UEFA all | 1134 / 1160 | -0.4% [-3.9; +3.2] | -0.4% [-3.7; +3.3] | -2.7% [-7.6; +2.6] | — | | | | |
| shots_1h_for | c UEFA top-vs-top | 208 / 305 | -3.4% [-10.2; +3.9] | -0.3% [-7.1; +7.5] | -2.2% [-12.9; +8.9] | — | | | | |
| shots_1h_for | c UEFA top own vs weaker | 242 / 266 | +1.9% [-6.4; +10.6] | +3.5% [-4.0; +10.7] | +4.1% [-6.7; +16.3] | — | | | | |
| shots_on_target_for | c top-vs-top (str>=0.760) | 2819 / 3384 | -4.8% [-7.6; -2.2] | +0.8% [-1.7; +3.6] | -3.3% [-6.5; +0.4] | — | | | | |
| shots_on_target_for | c top-vs-top outside UEFA | 2597 / 2940 | -4.7% [-7.6; -2.0] | +1.2% [-1.4; +4.0] | -3.3% [-7.0; +0.7] | — | | | | |
| shots_on_target_for | c UEFA all | 1266 / 1692 | -2.9% [-7.0; +0.8] | -0.6% [-3.6; +2.5] | -3.5% [-8.7; +2.4] | — | | | | |
| shots_on_target_for | c UEFA top-vs-top | 222 / 444 | -5.7% [-14.5; +2.9] | -1.6% [-8.4; +4.4] | -2.7% [-15.1; +9.6] | — | | | | |
| shots_on_target_for | c UEFA top own vs weaker | 289 / 420 | -8.8% [-16.8; +0.9] | -2.1% [-9.0; +4.5] | -2.7% [-14.1; +8.7] | — | | | | |
| shots_on_target_1h_for | c top-vs-top (str>=0.754) | 1281 / 1174 | -7.6% [-12.8; -2.5] | +0.6% [-5.0; +5.9] | -1.5% [-9.0; +5.9] | — | | | | |
| shots_on_target_1h_for | c top-vs-top outside UEFA | 1075 / 874 | -8.9% [-14.0; -3.1] | +3.0% [-3.6; +9.7] | +0.9% [-9.4; +9.5] | — | | | | |
| shots_on_target_1h_for | c UEFA all | 1126 / 1130 | -1.1% [-7.1; +4.3] | -3.3% [-9.0; +2.6] | -4.5% [-12.6; +4.4] | — | | | | |
| shots_on_target_1h_for | c UEFA top-vs-top | 206 / 300 | -1.2% [-12.2; +10.0] | -5.5% [-16.3; +5.6] | -8.0% [-24.7; +10.8] | — | | | | |
| shots_on_target_1h_for | c UEFA top own vs weaker | 240 / 257 | -1.6% [-14.6; +11.3] | +2.0% [-10.0; +13.3] | +6.0% [-11.7; +24.7] | — | | | | |
| fouls_for | c top-vs-top (str>=0.759) | 2832 / 3188 | +3.7% [+2.0; +5.3] | +3.5% [+1.8; +5.3] | +2.7% [-0.2; +5.4] | PASS | ×1.037 | -5.70 [-11.80; +0.40] | -6.73 [-19.21; +6.22] | bez różnicy |
| fouls_for | c top-vs-top outside UEFA | 2614 / 2736 | +4.0% [+2.0; +5.9] | +3.7% [+1.9; +5.5] | +3.3% [+0.4; +6.0] | PASS | ×1.040 | -6.29 [-12.40; +0.51] | -8.37 [-22.18; +5.83] | bez różnicy |
| fouls_for | c UEFA all | 1268 / 1692 | +1.8% [-0.9; +4.4] | +3.0% [+1.0; +5.1] | +0.3% [-2.6; +3.6] | — | | | | |
| fouls_for | c UEFA top-vs-top | 218 / 452 | +0.2% [-6.6; +5.9] | +2.3% [-2.5; +6.5] | -1.3% [-7.9; +5.4] | — | | | | |
| fouls_for | c UEFA top own vs weaker | 295 / 417 | -1.4% [-5.6; +3.3] | +5.1% [+0.7; +9.3] | +3.0% [-3.0; +8.3] | — | | | | |
| fouls_1h_for | c top-vs-top (str>=0.735) | 1125 / 1154 | +2.9% [-0.5; +6.2] | +2.0% [-1.4; +5.7] | +2.4% [-2.0; +7.0] | — | | | | |
| fouls_1h_for | c top-vs-top outside UEFA | 922 / 843 | +4.0% [-0.3; +8.0] | +3.5% [-0.9; +7.6] | +3.1% [-2.6; +8.4] | — | | | | |
| fouls_1h_for | c UEFA all | 1058 / 1130 | +1.5% [-2.0; +4.8] | +2.5% [-0.6; +5.6] | +2.4% [-2.2; +6.7] | — | | | | |
| fouls_1h_for | c UEFA top-vs-top | 203 / 311 | -2.5% [-10.9; +6.0] | -2.1% [-7.6; +3.2] | +0.4% [-7.3; +9.7] | — | | | | |
| fouls_1h_for | c UEFA top own vs weaker | 216 / 259 | -2.4% [-9.4; +4.3] | +5.3% [-1.3; +11.8] | +8.3% [-0.9; +18.4] | — | | | | |
| cards_points_for | c top-vs-top (str>=0.794) | 3361 / 3327 | +10.5% [+6.4; +14.7] | +6.6% [+2.4; +11.0] | +1.6% [-4.3; +7.4] | PASS | ×1.105 | -2.47 [-10.23; +3.65] | -0.63 [-12.68; +10.43] | bez różnicy |
| cards_points_for | c top-vs-top outside UEFA | 3017 / 2925 | +9.9% [+5.9; +14.3] | +7.0% [+2.6; +11.0] | +2.0% [-4.5; +8.6] | PASS | ×1.099 | -3.33 [-10.34; +3.45] | -1.79 [-15.01; +10.94] | bez różnicy |
| cards_points_for | c UEFA all | 1740 / 1704 | +1.5% [-3.8; +6.6] | +3.3% [-1.5; +7.9] | +5.7% [-1.5; +14.3] | — | | | | |
| cards_points_for | c UEFA top-vs-top | 344 / 402 | +16.0% [+2.0; +29.8] | +4.1% [-6.5; +15.9] | -1.6% [-16.8; +13.8] | PASS | ×1.160 | +8.50 [-19.60; +35.72] | +14.16 [-36.57; +62.09] | bez różnicy |
| cards_points_for | c UEFA top own vs weaker | 361 / 407 | +2.7% [-7.1; +13.9] | +8.5% [-1.4; +17.3] | +4.5% [-9.5; +17.6] | — | | | | |
| offsides_for | c top-vs-top (str>=0.758) | 2861 / 3614 | -0.4% [-4.6; +3.9] | -1.1% [-4.7; +2.5] | -3.5% [-8.7; +2.0] | — | | | | |
| offsides_for | c top-vs-top outside UEFA | 2639 / 3158 | -1.5% [-5.5; +3.0] | -1.9% [-6.0; +2.5] | -4.2% [-10.1; +1.3] | — | | | | |
| offsides_for | c UEFA all | 1272 / 1688 | +4.4% [-3.2; +12.2] | +2.0% [-4.0; +7.8] | +1.7% [-6.6; +11.6] | — | | | | |
| offsides_for | c UEFA top-vs-top | 222 / 456 | +15.4% [-0.6; +33.3] | +4.7% [-5.3; +16.4] | +2.5% [-13.0; +19.4] | — | | | | |
| offsides_for | c UEFA top own vs weaker | 296 / 417 | +0.6% [-13.9; +17.4] | -4.4% [-13.8; +5.8] | -4.4% [-19.1; +11.4] | — | | | | |
| offsides_1h_for | c top-vs-top (str>=0.753) | 1305 / 1188 | -5.8% [-14.0; +2.4] | -0.9% [-9.9; +8.3] | -3.8% [-15.0; +7.8] | — | | | | |
| offsides_1h_for | c top-vs-top outside UEFA | 1103 / 887 | -7.4% [-16.5; +0.5] | +2.9% [-7.4; +13.8] | +0.4% [-11.8; +13.7] | — | | | | |
| offsides_1h_for | c UEFA all | 1122 / 1140 | +0.8% [-8.4; +10.2] | -10.3% [-20.2; -0.0] | -17.6% [-30.1; -3.7] | — | | | | |
| offsides_1h_for | c UEFA top-vs-top | 202 / 301 | +3.4% [-17.1; +26.0] | -12.2% [-27.3; +2.2] | -17.6% [-38.6; +3.7] | — | | | | |
| offsides_1h_for | c UEFA top own vs weaker | 240 / 261 | +0.1% [-19.7; +19.8] | -11.9% [-30.5; +6.0] | -12.2% [-34.0; +12.8] | — | | | | |

#### H1d - gospodarz / gość

| rodzina | koszyk | n fit / hold | bias fit | bias hold-out | bias od 10-21 | filtr | mnożnik | Δ −loglik ×1e3 (hold) | Δ log loss linii ×1e3 (hold) | werdykt członu |
|---|---|---|---|---|---|---|---|---|---|---|
| corners_for | d home | 67332 / 66544 | -1.7% [-2.3; -1.2] | -1.8% [-2.3; -1.2] | -2.2% [-3.1; -1.2] | PASS | ×0.983 | -0.37 [-1.10; +0.36] | -0.42 [-1.83; +1.08] | bez różnicy |
| corners_for | d away | 66764 / 65828 | -0.1% [-0.7; +0.5] | +1.0% [+0.4; +1.6] | +0.8% [-0.2; +1.9] | — | | | | |
| corners_1h_for | d home | 27904 / 19298 | -3.3% [-4.5; -2.2] | -4.3% [-5.7; -3.0] | -3.5% [-6.0; -1.4] | PASS | ×0.967 | -1.06 [-2.28; -0.06] | -0.67 [-3.08; +1.78] | częściowo |
| corners_1h_for | d away | 27890 / 19236 | +0.1% [-1.2; +1.4] | +2.2% [+0.6; +3.8] | +0.3% [-2.1; +2.9] | — | | | | |
| corners_2h_for | d home | 27902 / 19294 | -1.2% [-2.5; -0.1] | -0.2% [-1.6; +1.2] | -0.5% [-2.8; +1.8] | PASS | ×0.988 | +0.35 [-0.06; +0.77] | +0.76 [-0.11; +1.65] | bez różnicy |
| corners_2h_for | d away | 27888 / 19236 | -1.3% [-2.6; +0.0] | +0.1% [-1.5; +1.6] | -1.9% [-4.3; +0.8] | — | | | | |
| shots_for | d home | 54426 / 38506 | -0.9% [-1.3; -0.5] | -0.1% [-0.7; +0.4] | -0.8% [-1.6; +0.1] | PASS | ×0.991 | +0.38 [-0.16; +0.92] | +1.29 [+0.02; +2.44] | GORZEJ |
| shots_for | d away | 54488 / 38350 | -0.1% [-0.6; +0.3] | +0.9% [+0.4; +1.5] | -0.2% [-1.2; +0.6] | — | | | | |
| shots_1h_for | d home | 27864 / 19338 | -0.3% [-1.0; +0.6] | +0.1% [-0.9; +1.1] | -0.3% [-1.8; +1.1] | — | | | | |
| shots_1h_for | d away | 27844 / 19260 | -1.1% [-2.0; -0.2] | +1.2% [+0.1; +2.1] | -0.7% [-2.3; +1.0] | — | | | | |
| shots_on_target_for | d home | 58166 / 50270 | -0.6% [-1.2; -0.0] | -0.4% [-1.0; +0.2] | -2.0% [-3.0; -0.8] | PASS | ×0.994 | +0.08 [-0.16; +0.34] | +0.11 [-0.48; +0.60] | bez różnicy |
| shots_on_target_for | d away | 58242 / 50192 | -0.8% [-1.5; -0.2] | +0.1% [-0.6; +0.8] | -2.4% [-3.6; -1.3] | — | | | | |
| shots_on_target_1h_for | d home | 27184 / 18938 | -0.6% [-1.5; +0.6] | -0.0% [-1.4; +1.4] | -1.0% [-3.2; +1.2] | — | | | | |
| shots_on_target_1h_for | d away | 27178 / 18862 | -1.7% [-2.9; -0.4] | +0.2% [-1.5; +1.9] | -0.9% [-3.7; +1.4] | — | | | | |
| fouls_for | d home | 59362 / 45990 | -0.6% [-1.0; -0.3] | +0.4% [-0.0; +0.8] | -0.7% [-1.3; +0.0] | — | | | | |
| fouls_for | d away | 59086 / 45962 | -0.8% [-1.1; -0.5] | +0.3% [-0.0; +0.7] | -0.7% [-1.4; +0.0] | — | | | | |
| fouls_1h_for | d home | 25246 / 18632 | -1.1% [-1.9; -0.5] | +0.4% [-0.5; +1.2] | -0.5% [-1.8; +1.0] | — | | | | |
| fouls_1h_for | d away | 25286 / 18580 | -0.9% [-1.6; -0.3] | +1.4% [+0.5; +2.2] | +0.8% [-0.6; +2.2] | — | | | | |
| cards_points_for | d home | 65622 / 50652 | -3.7% [-4.4; -2.9] | -0.4% [-1.2; +0.6] | +1.0% [-0.6; +2.8] | PASS | ×0.963 | +0.73 [-0.53; +1.92] | +0.74 [-1.55; +3.18] | bez różnicy |
| cards_points_for | d away | 65588 / 50730 | -2.6% [-3.3; -1.9] | -0.3% [-1.1; +0.6] | +0.3% [-1.0; +1.8] | PASS | ×0.974 | +0.07 [-0.75; +0.88] | +0.51 [-1.13; +2.20] | bez różnicy |
| offsides_for | d home | 60772 / 54558 | +0.3% [-0.7; +1.1] | -0.1% [-1.5; +1.7] | +0.2% [-2.9; +4.1] | — | | | | |
| offsides_for | d away | 60404 / 54272 | +0.6% [-0.3; +1.6] | +0.0% [-1.0; +1.1] | -1.4% [-3.2; +0.2] | — | | | | |
| offsides_1h_for | d home | 27458 / 19094 | +3.8% [+1.6; +5.7] | +4.0% [+1.6; +6.4] | +3.3% [-0.6; +6.9] | PASS | ×1.038 | -0.73 [-1.66; +0.15] | -0.77 [-2.04; +0.47] | bez różnicy |
| offsides_1h_for | d away | 27440 / 19026 | -4.2% [-6.0; -2.2] | -4.8% [-7.1; -2.5] | -4.7% [-8.4; -0.4] | PASS | ×0.958 | -1.00 [-1.92; -0.03] | -1.79 [-3.14; -0.35] | LEPIEJ (oba <0) |

#### Kalibracja środka na hold-out (nachylenie OLS y na środku; 1 = idealnie)

| rodzina | nachylenie | decyl 1 (środek / wynik) | decyl 10 (środek / wynik) |
|---|---|---|---|
| corners_for | 0.754 | 3.11 / 3.36 | 7.34 / 6.62 |
| corners_1h_for | 0.694 | 1.36 / 1.52 | 3.86 / 3.31 |
| corners_2h_for | 0.754 | 1.73 / 1.86 | 3.88 / 3.48 |
| shots_for | 0.825 | 8.37 / 8.90 | 20.29 / 18.76 |
| shots_1h_for | 0.847 | 3.99 / 4.25 | 9.54 / 9.00 |
| shots_on_target_for | 0.836 | 2.85 / 3.04 | 7.22 / 6.77 |
| shots_on_target_1h_for | 0.776 | 1.29 / 1.42 | 3.38 / 3.10 |
| fouls_for | 0.935 | 8.98 / 9.16 | 16.07 / 15.70 |
| fouls_1h_for | 0.916 | 4.27 / 4.46 | 7.45 / 7.36 |
| cards_points_for | 0.917 | 1.21 / 1.21 | 3.13 / 2.97 |
| offsides_for | 0.911 | 1.03 / 1.10 | 2.82 / 2.70 |
| offsides_1h_for | 0.557 | 0.59 / 0.67 | 1.19 / 1.01 |

## Po fakcie (trop): ściągnięcie środka do średniej rodziny

Dopisane po wynikach H1 (nachylenie < 1 w tabeli kalibracji). c' = m + b (c - m), m i b = OLS wyniku na środku na oknie fit, ocena na hold-out (do 8,000 wierszy). Nie jest częścią rejestracji - to trop do własnej rejestracji.

| rodzina | b (fit) | średni środek fit | wiersze hold | Δ −loglik ×1e3 | Δ log loss linii ×1e3 |
|---|---|---|---|---|---|
| corners_for | 0.818 | 4.80 | 8000 | -4.78 [-6.49; -2.98] | -7.90 [-11.68; -4.26] |
| corners_1h_for | 0.738 | 2.32 | 8000 | -4.93 [-7.40; -2.56] | -9.71 [-13.84; -4.97] |
| corners_2h_for | 0.780 | 2.57 | 8000 | -2.51 [-4.15; -0.98] | -4.46 [-7.91; -1.12] |
| shots_for | 0.844 | 12.47 | 8000 | -6.36 [-8.47; -4.21] | -14.53 [-19.78; -9.66] |
| shots_1h_for | 0.856 | 5.91 | 8000 | -3.46 [-5.12; -1.92] | -5.34 [-8.92; -2.13] |
| shots_on_target_for | 0.858 | 4.37 | 8000 | -2.13 [-3.46; -0.81] | -4.75 [-7.71; -1.59] |
| shots_on_target_1h_for | 0.798 | 2.03 | 8000 | -2.10 [-3.90; -0.41] | -2.97 [-5.83; +0.33] |
| fouls_for | 0.951 | 12.39 | 8000 | +0.01 [-0.51; +0.66] | +0.19 [-1.03; +1.43] |
| fouls_1h_for | 0.913 | 5.80 | 8000 | -0.01 [-0.71; +0.72] | +0.26 [-1.29; +1.78] |
| cards_points_for | 0.907 | 2.27 | 8000 | -0.13 [-0.95; +0.72] | -0.15 [-1.53; +1.33] |
| offsides_for | 0.984 | 1.76 | 8000 | -0.14 [-0.26; -0.01] | -0.26 [-0.47; -0.03] |
| offsides_1h_for | 0.600 | 0.86 | 8000 | -1.95 [-3.60; -0.00] | -3.30 [-6.02; -0.82] |

## Wyniki H2

Linie x.5 wokół mniejszego z dwóch środków brzegowych (floor(min)+0.5 -1.5 .. +1.5), wygrana gdy min(y_dom, y_wyj) >= floor(linia)+1. Δ = joint ze środków brzegowych minus joint z surowej próbki, ×1e3 na linię. Brak dopasowanego parametru, więc fit i hold-out są oba poza próbą.

| baza | jointy (z dostępnych) | okno | linie | mecze | log loss surowy | log loss brzegowy | Δ log loss | Δ Brier |
|---|---|---|---|---|---|---|---|---|
| both_over_shots | 12000 (89440) | fit | 28484 | 6646 | 0.6021 | 0.5496 | -52.56 [-60.58; -45.05] | -19.87 [-22.59; -16.89] |
| both_over_shots | 12000 (89440) | hold | 19516 | 4541 | 0.6277 | 0.5699 | -57.77 [-67.04; -48.28] | -20.50 [-24.58; -16.74] |
| both_over_shots | 12000 (89440) | post_2026-10-21 | 6872 | 1597 | 0.6388 | 0.5735 | -65.31 [-83.96; -49.09] | -23.37 [-30.76; -16.88] |
| both_over_shots | 12000 (89440) | all | 48000 | 11187 | 0.6125 | 0.5578 | -54.68 [-60.33; -48.46] | -20.12 [-22.22; -17.88] |
| both_over_fouls | 12000 (100242) | fit | 27248 | 6382 | 0.5640 | 0.5393 | -24.72 [-29.15; -20.34] | -8.65 [-10.17; -6.97] |
| both_over_fouls | 12000 (100242) | hold | 20752 | 4889 | 0.5752 | 0.5522 | -23.01 [-28.73; -17.62] | -7.35 [-9.40; -5.53] |
| both_over_fouls | 12000 (100242) | post_2026-10-21 | 7180 | 1697 | 0.5647 | 0.5425 | -22.22 [-31.44; -13.17] | -7.39 [-10.52; -4.30] |
| both_over_fouls | 12000 (100242) | all | 48000 | 11271 | 0.5689 | 0.5449 | -23.98 [-27.35; -20.10] | -8.09 [-9.31; -6.84] |
| both_over_offsides | 12000 (108592) | fit | 19196 | 6080 | 0.3047 | 0.2808 | -23.87 [-28.33; -19.36] | -5.13 [-6.05; -4.21] |
| both_over_offsides | 12000 (108592) | hold | 16825 | 5248 | 0.3042 | 0.2880 | -16.30 [-21.26; -12.23] | -3.43 [-4.42; -2.50] |
| both_over_offsides | 12000 (108592) | post_2026-10-21 | 6143 | 1905 | 0.3085 | 0.2927 | -15.83 [-24.34; -8.39] | -3.45 [-5.12; -1.70] |
| both_over_offsides | 12000 (108592) | all | 36021 | 11328 | 0.3045 | 0.2842 | -20.33 [-23.71; -17.23] | -4.34 [-4.95; -3.68] |

Zastrzeżenie: linie wybierane są wokół środków brzegowych (wariant ii), co może mu
nieco sprzyjać; przy różnicy 16-58e-3 na linię i przedziałach daleko od zera nie
zmienia to kierunku, ale wariant z liniami Superbetu (`MARKET_MARGINAL_JOINT`) nie
był liczony - **niezmierzone**.

## Werdykty

| hipoteza | werdykt | kluczowe liczby (hold-out) |
|---|---|---|
| H1a przewaga s | **PASS** (rożne, strzały; kartki tylko s <= -1) | corners_for s>1 ×0.973: −loglik -3.10 [-4.21; -1.92], linie -5.68 [-8.40; -3.06]; corners_1h_for s>1 ×0.921: -7.84 [-11.79; -3.54], -10.84 [-20.28; -1.78]; corners_2h_for s>1 ×0.959: -2.88 [-5.00; -0.90], -4.98 [-9.28; -0.43]; shots_for s<=-1 ×1.023: -2.18 [-3.67; -0.66], -4.91 [-8.45; -1.39]; shots_for (-1,-0.5] ×1.011: -1.01 [-1.62; -0.27], -3.14 [-4.68; -1.57]; cards_points_for s<=-1 ×0.898: -4.65 [-8.42; -0.81], -10.41 [-18.36; -3.18]; GORZEJ: fouls_for s>1 |
| H1b obrona rywala | **PASS** (strzały, rożne, SOT 1. poł., spalone; faule nie) | shots_for Q1 ×1.016: -1.10 [-1.99; -0.20], -2.90 [-5.02; -0.77]; Q2 ×1.007: -0.90 [-1.39; -0.40], -2.01 [-3.04; -1.02]; corners_for Q5 ×0.972: -2.42 [-3.47; -1.17], -3.79 [-6.46; -0.96]; shots_on_target_1h_for Q5 ×0.967: -1.62 [-2.87; -0.42], -3.13 [-5.83; -0.72]; offsides_for Q5 ×1.087: -3.99 [-6.65; -1.34], -9.42 [-14.69; -5.33]; Q2 ×0.954: -2.32 [-3.58; -1.05], -3.87 [-6.36; -1.51]; fouls_1h_for Q1 lepiej, ale Q5 i fouls_for Q2 GORZEJ |
| H1c top vs top / UEFA | **NOT_PASSED** | fouls_for top-vs-top ×1.037: -5.7 [-11.8; +0.4], -6.7 [-19.2; +6.2]; cards_points_for ×1.105: -2.5 [-10.2; +3.7]; UEFA: żaden koszyk |
| H1d gospodarz / gość | **NOT_PASSED** (poza offsides_1h_for gość ×0.958: -1.00 [-1.92; -0.03], -1.79 [-3.14; -0.35]) | corners_for home ×0.983: -0.4 [-1.1; +0.4]; shots_for home GORZEJ (linie +1.29 [+0.02; +2.44]) |
| H2 both_over raw vs brzegowe | **PASS** | shots -57.77 [-67.04; -48.28], fouls -23.01 [-28.73; -17.62], offsides -16.30 [-21.26; -12.23] (log loss ×1e3/linię) |
| Ściągnięcie środka (po fakcie) | **trop** (nie werdykt) | 6 rodzin lepiej na obu miarach; faule / kartki bez różnicy |

Nic z tej listy nie było wcześniej zmierzone w tej formie: model-state (d) ma
ściągnięcie przewagi w pucharach (10-29, gole, odrzucone), szerokość NB goli (10-22)
i podejrzenie "goals_for centre under-shrinks", ściągnięcie środka zawodnika
(tackles, `PLAYER_CENTRE_SHRINK`, nachylenie 0.61 -> 0.86) - ale nie środka drużyny w
liczbach ani jointów shots / fouls / offsides.

## Jak wyglądałby przełącznik (nie zaimplementowany)

1. **H2 - najprostszy i największy:** dopisać `shots_for`, `fouls_for`, `offsides_for`
   (i do zmierzenia: tackles, throw-ins, goal kicks, saves) do
   `epochs.DERIVED_MARGINAL_CENTRES_METRICS` pod nowym przełącznikiem z datą
   (np. `DERIVED_MARGINAL_CENTRES_STATS`), replay `--derived` z tymi bazami,
   `JOINT_BASES` w `calibrate_from_cache.py` poszerzone; krzywe both_over_* tych baz
   do przefitowania (zmieniają p), line evidence startuje od nowa. Wymaga zgody operatora.
2. **H1a / H1b / ściągnięcie:** nie dokładać mnożników na koszyki. Jedno spójne
   wyjaśnienie: środek drużyny dla rożnych / strzałów / SOT jest zbyt rozciągnięty
   (przewaga i obrona rywala działają za mocno). Kandydat do własnej rejestracji:
   (a) refit `count_stretch` / `GAME_STATE` na dzisiejszym pełnym środku (offset =
   `live_centre`), lub (b) ściągnięcie środka drużyny c' = m_ligi + b (c - m_ligi) na
   rodzinę (jak `PLAYER_CENTRE_SHRINK`), b fitowane na DEV, egzamin na danych od
   2026-12-09; spalone osobno (tam obrona rywala za słaba - wykładnik na def(opp) > 1).
   Oba zmieniają to, co się drukuje: przełącznik w `bet.sofa.epochs`, od następnego
   dnia 00:00Z, za zgodą operatora.

## Odtworzenie

```bash
# collect (~2.3 h, maks. RSS ~17 GB; baza tylko do odczytu; jeden ciężki proces naraz)
mkdir -p data/track_a_2026-12-09/full/cache && cp data/cache/football_history.pkl data/track_a_2026-12-09/full/cache/
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_track_a_residuals.py collect \
    --db data/sofa.db --out data/track_a_2026-12-09/full --from 2025-12-01 --to 2026-12-09
# H1, ściągnięcie po fakcie, H2 (po jednej bazie; build_joint ~48 ms na joint)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_track_a_residuals.py analyse --out data/track_a_2026-12-09/full --only h1
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_track_a_residuals.py analyse --out data/track_a_2026-12-09/full --only slope
for b in shots fouls offsides; do
  PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_track_a_residuals.py analyse \
      --out data/track_a_2026-12-09/full --only h2 --bases $b --per-base 12000
done
```

Uwaga: baza jest żywa, więc powtórzony collect da nieco inne wiersze (nowe mecze, uzupełnione statystyki).
