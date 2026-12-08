# Tablica jakości prognozy statystyk - każdy sport x rynek (2026-12-08)

Pomiar tylko do odczytu (bez zmian w `src/`, `config/`, `runs/`; bez refitu).
Skrypt: `scripts/sofa/measure_stat_forecast_scoreboard.py`. Okno: dni
rozliczone **2026-11-18..2026-12-07** (20 dni; wszystkie z `05_sheet.json` i
`08_refusals*.json`). Każdy dzień jest poza próbą dla krzywych (krzywe
dopasowane na replayu historii, nigdy na naszych dniach). **Zbiorczo przez
wszystkie przełączniki żywe w oknie** (model-state.md (f) - m.in. 11-25 sticky
read set, 12-04 okno próby, 12-05 ITF decider); nigdy przez sporty.
Bootstrap: 400 losowań Poissona po meczach, ziarno 20261208.

## Wniosek najpierw

1. **Żaden rynek statystyczny nie zawyża `confidence` w strefie druku
   (>= 0.70) o > 3 pp z CI poza zerem** - w żadnym sporcie. Co odbiega w
   strefie druku, odbiega w dół (krzywa zbyt ostrożna, traci nogi).
2. **Wyjątek na zbiorze po bramkach druku (x >= 0.90):** `player_tackles_for`
   OVER -11.6 pp [-20.4, -3.6] (134 wiersze / 95 meczów) i
   `player_shots_for` OVER -9.5 pp [-19.8, -0.1] (97 / 90). Tackles naprawia
   `PLAYER_CENTRE_SHRINK` (żywy od 12-08 00:00Z, poza oknem). Shots - nie
   objęte.
3. **Prognoza statystyki (centre vs wynik) jest zła w rekwizytach zawodników
   piłki**: asysty +75% za wysoko (centre 0.21, wynik 0.12), spalone +19%,
   celne -14%; przyczyna = surowa średnia ~8 startów bez priora
   (regresja do średniej: nachylenie wyniku na centre 0.19 / 0.51 / 0.90).
   To słabość modelu, nie błąd mapowania - zmierzone: `goalAssist` obecny u
   5,715 z 5,718 grających (184 mecze), ten sam ekstraktor w SAMPLES i SETTLE.
4. **Jeden DEFEKT w oknie, już naprawiony:** drużynowe odbiory (`tackles_for`
   +0.72 [+0.21, +1.22], `tackles_total` +1.27 [+0.35, +2.11], prognoza za
   nisko) - cienki feed `totalTackle` bez `wonTacklePercent` (~5.6 na mecz
   zamiast ~31) wchodził do prób; klauzula d w `metrics.zero_pair_not_recorded`
   (`src/bet/sofa/metrics.py:655`, commit 7cf7af76, 2026-12-07 19:21 +01).
   Po naprawie za mało rozliczonych wierszy do ponownego pomiaru (n = 4).
5. **Rozróżnianie w paśmie ceny:** `confidence` rozróżnia **gorzej** niż surowe
   `p_central` w tym samym (rynek, pasmo 1/kurs 0.10): piłka - liczniki AUC
   -0.021 [-0.030, -0.013], piłka - łączone -0.026 [-0.050, -0.002], hokej -
   liczniki -0.021 [-0.030, -0.011], hokej - wynik -0.017 [-0.032, -0.001]
   (CI po dniach, 19-20 dni). To przesunięcie po odległości od ceny
   (`PRICE_GAP_OFFSET`, `bet.sofa.line_evidence.gap_offset`,
   `src/bet/sofa/line_evidence.py:262`) - poprawia kalibrację, ale w paśmie
   ceny ściska ranking. W oknie obowiązywało K sprzed 12-08 (K800 od 12-08 nie
   zmierzone tutaj).

## Metoda

- **Piłka / tenis:** `sofa_settled_row` (tylko wiersze z ceną, WIN/LOSS) +
  `08_refusals.json` (każdy wiersz z `confidence` i powodem bramki; null =
  przeszedł) + `centre` z `05_sheet.json` (strumieniowo), klucz (mecz, rynek,
  podmiot, linia, kierunek). 1,161,754 wierszy, `confidence` przy 991,479 (85%).
- **Hokej / koszykówka / siatkówka / CS2:** `rows_before_2026-12-08/<sport>_superbet_settled.jsonl`
  (p modelu sprzed dnia, wynik y) + `08_refusals_sports.json`; klucz po
  **Superbet event id** (identyfikator gry w line evidence to `s:<data>:<superbet id>`).
  Cena rynkowa bez marży proporcjonalnie z rodzeństwa na tej samej linii.
  Złączono 249,585 z 360,192 wierszy z `confidence` i ceną (69%).
- (1) centre vs wynik: jedna obserwacja na (dzień, mecz, podmiot, rynek);
  wiersze "rating only" (centre == p_central przy próbie 0: połowy kartek,
  rzuty karne, czerwone kartki, stawka ligowa) **wyłączone** - ich `centre`
  to prawdopodobieństwo, nie liczba (`run_sheet` FOOTBALL_CARD_HALVES /
  FOOTBALL_INCIDENT_MARKETS). Flaga: CI poza zerem i |bias| >= 3% średniej.
- (2) kalibracja: luka = zrealizowane - deklarowane, zakres (sport, rynek,
  kierunek); `confidence` oceniane w strefie druku (>= 0.70) i na wierszach,
  które przeszły bramki - na całości `confidence` z założenia zaniża (line
  evidence tylko obniża). Flaga: |luka| > 3 pp, CI poza zerem, >= 30 meczów.
- (3) log loss / Brier vs cena bez marży - tylko odniesienie.
- (4) AUC w paśmie 1/kurs szerokości 0.10 (średnia ważona n po pasmach z oboma
  wynikami i >= 20 wierszami).

## Zakresy oflagowane

Bias = wynik - centre (dodatni = prognoza za niska). Luka kalibracji =
zrealizowane - deklarowane (ujemna = obiecuje za dużo).

| sport | rynek | n wierszy / meczów | bias centre [CI] | luka kalibracji [CI] | rodzaj | przyczyna (plik:linia) | naprawa |
|---|---|---|---|---|---|---|---|
| piłka | player_assists_for | 4,393 obs / 623 | -0.094 [-0.104, -0.083] (-79% wyniku) | p_central OVER -6.4 pp [-7.1, -5.5] (5,267/623); conf >= .70: brak wierszy | MODEL | surowa średnia startów, NO_PRIOR (`scripts/sofa/run_sheet.py:772`); nachylenie 0.19 | dodać do `PLAYER_CENTRE_SHRINK_MARKETS` (`src/bet/sofa/epochs.py:4554` w HEAD 64158aac; drzewo robocze ma niezatwierdzone zmiany innej sesji) z K / pool z DEV + refit kluczowy krzywych |
| piłka | player_offsides_for | 1,975 / 504 | -0.069 [-0.101, -0.044] (-19%) | p_central OVER -14.7 pp [-16.1, -13.4]; >= .70: -28.2 pp [-34.6, -21.6] | MODEL | j.w., nachylenie 0.51 | j.w. |
| piłka | player_shots_on_target_for | 7,787 / 577 | -0.068 [-0.083, -0.053] (-14%) | p_central OVER -2.2 pp; >= .70 -6.3 pp [-12.1, -1.4] | MODEL | j.w. (przesunięcie poziomu we wszystkich kwartylach) | j.w. |
| piłka | player_sot_headed_for | 3,333 / 572 | -0.015 [-0.024, -0.006] (-15%) | p_central OVER -1.5 pp | MODEL | `config/sofa_shot_detail.json` K 10, nachylenie 0.76 (za słabe ściąganie) | refit K shot-detail |
| piłka | player_shots_for | 9,407 / 575 | -0.047 [-0.076, -0.024] (-4%) | **po bramkach druku OVER -9.5 pp [-19.8, -0.1] (97/90)**; conf >= .70 -0.1 pp | MODEL | surowa średnia + selekcja bramki x >= 0.90 (nogi powyżej ceny realizują się po cenie) | dodać do `PLAYER_CENTRE_SHRINK_MARKETS`; pomiar przed włączeniem |
| piłka | player_tackles_for | 4,091 / 241 | +0.040 [-0.011, +0.090] | **po bramkach -11.6 pp [-20.4, -3.6] (134/95)**; p_central OVER -7.2 pp | MODEL | surowa średnia; nachylenie 0.61 | już żywe: `PLAYER_CENTRE_SHRINK` od 12-08 00:00Z - zweryfikować na 12-08+ |
| piłka | player_fouls_for | 6,241 / 368 | +0.021 [-0.005, +0.050] (ok) | p_central OVER -7.8 pp [-8.6, -7.0]; >= .70 -9.9 pp | MODEL | średnia trafna, rozkład za wąski (więcej zer niż Poisson) - `calc_p_central_raw` / `predictive_sd` dla liczników zawodnika | rozkład NB dla rekwizytów zawodnika; krzywa już to łapie (conf >= .70 +3.4 pp n.s.) |
| piłka | player_right_foot_shots_for / player_sot_right_foot_for / player_shots_outside_box_for | 7,532 / 5,646 / 8,111 obs, 575 meczów | +0.051 / +0.038 / +0.019 (za nisko, +8% / +12% / +4%) | p_central OVER +1.3 pp (right foot) | MODEL | za mocne ściąganie do puli pozycji: K 5 / 10 / 5 w `config/sofa_shot_detail.json`, `shot_detail.forecast` (`src/bet/sofa/shot_detail.py:150`); nachylenie 1.18 / 1.36 / 1.01, MAE surowej średniej niższa niż centre | refit K per metryka (mniejsze K dla stopy / spoza pola) |
| piłka | tackles_for / tackles_total | 436 / 240; 238 / 238 | +0.716 [+0.209, +1.223]; +1.271 [+0.347, +2.110] | p_central OVER +6.4 / +9.4 pp | **DEFEKT (naprawiony)** | cienki feed odbiorów w próbach (`src/bet/sofa/metrics.py:655`, 7cf7af76, 12-07 19:21 +01) | brak; ponowny pomiar >= 12-15; krzywe drużynowych odbiorów są z replayu sprzed naprawy - kandydat do refitu kluczowego |
| piłka | saves_for / saves_total | 970 / 525; 524 / 524 | +0.225 [+0.104, +0.343]; +0.272 [+0.025, +0.478] | p_central OVER +5.2 / +4.5 pp; conf >= .70 OVER +5.3 pp [+0.8, +9.2] (zaniża) | MODEL (podejrzenie) | przesunięcie poziomu we wszystkich kwartylach; przyczyna niezweryfikowana (brak członu wolumenu strzałów rywala?) | pomiar członu celnych strzałów rywala przed zmianą |
| piłka | throw_ins_2h_for / throw_ins_2h_total; throw_ins_for | 112 / 67; 65 / 65; 439 / 241 | -0.779 [-1.324, -0.102]; -1.112 [-2.120, -0.004] | throw_ins_for p_central OVER -6.8 pp [-11.5, -2.0] | MODEL (mała próba) | prognoza za wysoko; przyczyna niezweryfikowana | czekać na n; bez zmian |
| tenis | games_won_set1_for / games_won_for | 3,238 / 1,706; 3,343 / 1,772 | -0.164 [-0.216, -0.117]; -0.303 [-0.439, -0.175] | p_central OVER ok (-0.4 pp) - cenę daje rating | MODEL | centre gracza bez przeciwnika: suma centre obu graczy > centre sumy o 0.39 gema (set 1) i 1.21 (mecz), wynik spójny (0.0); prawdopodobnie selekcja zwycięzców w próbie (gracz w drabince wygrał ostatni mecz) | rozkład centre gracza z modelu sumy (rating dzieli sumę); wpływa na wyświetlane centre, nie na cenę |
| tenis | games_total | 1,581 / 1,581 | +0.477 [+0.236, +0.761] (+2.2%) | p_central OVER -3.0 pp [-5.8, -0.7]; >= .70 -13.6 pp [-19.3, -7.1] | MODEL | centre za nisko, a p OVER >= .70 za wysoko: ogon zbyt pewny (format decydującego seta, `TENNIS_GAMES_DECIDER`) | krzywa łapie (conf >= .70 -1.4 pp n.s., 30 wierszy / 24 mecze); bez zmian, obserwować po 12-05 |
| koszykówka | total / team_total / h1_total / h1_team_total / h2_total | 12,275 / 1,371 (total OVER) itd. | - (brak centre w wierszach sportów) | p_central >= .70: -6..-23 pp (np. total OVER -12.6 [-19.6, -6.4], team_total OVER -17.9 [-27.6, -9.8]); całość ~0 | MODEL | rozkład za wąski (ogony zbyt pewne), kalibracja w całości trafna | krzywe tną (brak conf >= .70); zwiększyć wariancję modelu wyniku |
| CS2 | map_rounds_total mapa 1 | 386 / 100 | - | OVER +12.0 pp [+3.5, +20.2], UNDER -12.0 pp | MODEL | p = stała bazowa historii na linii, bez numeru mapy / świeżości (`src/bet/sofa/cs2_engine.py:1586`); mapa 2 +6.3 pp n.s. | bazowa ze świeżego okna / per numer mapy; spójnie z niedoszacowaniem graczy mapy 1 (deaths +10.7, headshots +6.8, assists +7.0 pp OVER, kills UNDER -8.1 pp) |
| siatkówka | set_points_total set 1 | 775 / 600 | - | OVER +12.2 pp [+7.8, +16.4], UNDER -12.2 pp | MODEL | model wymian `simulate` (`src/bet/sofa/volleyball_point_model.py:320`): niezależne wymiany, sety zbyt jednostronne - punkty w secie za nisko | zmierzyć wariancję siły w secie (szok per set) |

Strefa druku zaniżana (krzywa zbyt ostrożna, CI poza zerem, > 3 pp): piłka
shots_total OVER +5.0, shots_on_target_total OVER +4.2, offsides_for OVER
+6.4 / UNDER +8.8, saves_for OVER +5.3, goals_for UNDER +3.4,
both_over_cards_points OVER +6.6, both_over_shots_on_target OVER +7.3; tenis
sets_total UNDER +6.8, handicap_games OVER +6.8, games_won_set2_for OVER +3.2;
hokej team_total OVER +3.7 / UNDER +4.6, period_total (1. tercja) OVER +3.9,
period_team_total (3. tercja) UNDER +6.2; koszykówka winner +9.0; siatkówka
winner +4.0, team_wins_set +4.9. To słabość krzywych (traci nogi), nie
ryzyko - do refitu, gdy operator da zgodę.

Poza statystyką, na wierszach po bramkach druku: koszykówka double_chance
-18.3 pp [-30.3, -5.2] (57 / 57) i result_1x2 -17.6 pp [-35.1, -2.0] (30 / 30) -
rynki wyniku, mała próba; do obserwacji.

## Bez flagi

Piłka: corners (wszystkie okresy, for / total), cards_points (mecz), fouls
(mecz), shots / shots_on_target (drużyna), offsides (drużyna, centre),
goal_kicks, throw_ins (mecz, centre), goals (wszystkie), player_fouls_drawn,
player_headed / left_foot shots; tenis: games_set1/2_total, games_won_set2_for
(centre), tiebreaks, sets_total (p); hokej: total, period_total 2/3,
team_total (p w całości), gracze; siatkówka: points_total, sets_total;
CS2: map_team_rounds, maps / rounds totals. Szczegóły - tabele niżej.

Log loss surowego `p_central` jest gorszy od ceny w większości zakresów
(piłka liczniki +0.008 na wiersz, 18 ze 112 zakresów lepszych od ceny; hokej
liczniki +0.002, 10 z 16 lepszych) - odniesienie, nie bramka.

## Czego nie zmierzono

- Centre vs wynik dla hokeja / koszykówki / siatkówki / CS2: wiersze sportów
  nie niosą oczekiwanej liczby (tylko p) - kierunek widać w kalibracji OVER /
  UNDER.
- Rekwizyty graczy NBA / NHL: brak wyników w `*_superbet_settled.jsonl`
  (31% wierszy sportów niezłączonych).
- K800 i `PLAYER_CENTRE_SHRINK` (od 12-08) - poza oknem.
- AUC ma CI tylko w podsumowaniu grup (po dniach); w tabelach punktowo.
- Zbiór "po bramkach druku" to wiersze z `reason` null w `08_refusals*.json`
  (bez odczytów analityków i blokad), nie wydrukowany kupon.

## Odtworzenie

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_stat_forecast_scoreboard.py \
    collect --from 2026-11-18 --to 2026-12-07 --db data/stat_audit_2026-12-08/sofa.db
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_stat_forecast_scoreboard.py \
    report --from 2026-11-18 --to 2026-12-07
```

(Ten pomiar: `collect` czytał `data/sofa.db` w trybie `mode=ro` zapytaniami
po indeksie `run_date` - kopia współdzielona nie była jeszcze gotowa; wiersze
`sofa_settled_row` dni rozliczonych się nie zmieniają.) Wynik:
`data/stat_audit_2026-12-08/scoreboard/scoreboard_2026-11-18_2026-12-07.{json,md}`.

## Załącznik - pełne tabele

Okno 2026-11-18..2026-12-07; every settled day in the window, across the switches live in it (model-state.md (f)); never across sports; bootstrap 400 Poisson match resamples, seed 20261208.

### Środek (centre SHEET) vs rzeczywista wartość - jedna obserwacja na (mecz, podmiot, rynek)

| sport | rynek | n / mecze | śr. rzecz. | śr. centre | bias [95% CI] | bias wzgl. | MAE centre | MAE śr. próby vs centre (te same) | flaga |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| football | cards_points_for | 1958/1067 | 2.25 | 2.21 | +0.045 [-0.030, +0.117] | +2.0% | 1.186 | 1.253 vs 1.186 |  |
| football | cards_points_total | 1067/1067 | 4.51 | 4.44 | +0.076 [-0.063, +0.214] | +1.7% | 1.846 | 1.870 vs 1.846 |  |
| football | corners_1h_for | 1924/1050 | 2.36 | 2.40 | -0.034 [-0.101, +0.056] | -1.5% | 1.408 | 1.486 vs 1.408 |  |
| football | corners_1h_total | 1385/1385 | 4.63 | 4.60 | +0.032 [-0.085, +0.150] | +0.7% | 1.870 | 1.901 vs 1.870 |  |
| football | corners_2h_for | 502/282 | 2.64 | 2.68 | -0.036 [-0.166, +0.122] | -1.4% | 1.533 | 1.669 vs 1.533 |  |
| football | corners_2h_total | 270/270 | 5.36 | 5.19 | +0.174 [-0.117, +0.442] | +3.3% | 1.830 | 1.833 vs 1.830 |  |
| football | corners_for | 2651/1437 | 4.99 | 5.08 | -0.084 [-0.176, +0.005] | -1.7% | 2.204 | 2.370 vs 2.204 |  |
| football | corners_total | 2535/2535 | 9.79 | 9.64 | +0.154 [+0.015, +0.282] | +1.6% | 2.733 | 2.783 vs 2.733 |  |
| football | fouls_1h_for | 156/89 | 6.01 | 5.64 | +0.370 [-0.020, +0.783] | +6.2% | 2.013 | 2.163 vs 2.013 |  |
| football | fouls_1h_total | 87/87 | 11.82 | 11.25 | +0.562 [-0.092, +1.206] | +4.8% | 2.705 | 2.776 vs 2.705 |  |
| football | fouls_2h_for | 156/89 | 6.29 | 6.24 | +0.049 [-0.338, +0.506] | +0.8% | 2.182 | 2.216 vs 2.182 |  |
| football | fouls_2h_total | 87/87 | 12.59 | 12.52 | +0.065 [-0.771, +0.772] | +0.5% | 2.822 | 2.872 vs 2.822 |  |
| football | fouls_for | 684/368 | 12.03 | 11.81 | +0.220 [-0.000, +0.441] | +1.8% | 2.728 | 2.902 vs 2.728 |  |
| football | fouls_total | 364/364 | 24.01 | 23.53 | +0.483 [-0.044, +1.004] | +2.0% | 3.808 | 3.945 vs 3.808 |  |
| football | goal_kicks_for | 439/241 | 7.61 | 7.63 | -0.014 [-0.263, +0.256] | -0.2% | 2.512 | 2.690 vs 2.512 |  |
| football | goal_kicks_total | 240/240 | 14.92 | 15.15 | -0.230 [-0.696, +0.227] | -1.5% | 3.219 | 3.265 vs 3.219 |  |
| football | goals_1h_for | 6053/3288 | 0.64 | 0.63 | +0.012 [-0.010, +0.033] | +1.8% | 0.659 | 0.678 vs 0.659 |  |
| football | goals_1h_total | 3292/3292 | 1.27 | 1.27 | +0.003 [-0.038, +0.045] | +0.3% | 0.896 | 0.910 vs 0.896 |  |
| football | goals_2h_for | 6076/3291 | 0.81 | 0.82 | -0.007 [-0.031, +0.017] | -0.9% | 0.737 | 0.767 vs 0.737 |  |
| football | goals_2h_total | 3294/3294 | 1.61 | 1.63 | -0.013 [-0.054, +0.030] | -0.8% | 1.018 | 1.041 vs 1.018 |  |
| football | goals_for | 6126/3310 | 1.45 | 1.47 | -0.026 [-0.061, +0.002] | -1.8% | 0.970 | 1.029 vs 0.970 |  |
| football | goals_total | 5899/5899 | 2.90 | 2.88 | +0.015 [-0.026, +0.056] | +0.5% | 1.392 | 1.412 vs 1.392 |  |
| football | offsides_1h_for | 164/93 | 0.91 | 0.84 | +0.074 [-0.067, +0.220] | +8.1% | 0.813 | 0.823 vs 0.813 |  |
| football | offsides_1h_total | 91/91 | 1.81 | 1.67 | +0.142 [-0.106, +0.422] | +7.8% | 1.084 | 1.058 vs 1.084 |  |
| football | offsides_2h_for | 164/93 | 0.87 | 0.83 | +0.044 [-0.089, +0.206] | +5.0% | 0.760 | 0.792 vs 0.760 |  |
| football | offsides_2h_total | 91/91 | 1.70 | 1.69 | +0.016 [-0.245, +0.266] | +0.9% | 1.132 | 1.159 vs 1.132 |  |
| football | offsides_for | 936/511 | 1.73 | 1.71 | +0.018 [-0.070, +0.106] | +1.1% | 1.077 | 1.152 vs 1.077 |  |
| football | offsides_total | 507/507 | 3.43 | 3.39 | +0.035 [-0.137, +0.198] | +1.0% | 1.410 | 1.404 vs 1.410 |  |
| football | player_assists_for | 4393/623 | 0.12 | 0.21 | -0.094 [-0.104, -0.083] | -79.2% | 0.279 | 0.279 vs 0.279 | **TAK** |
| football | player_fouls_drawn_for | 6081/367 | 1.00 | 0.99 | +0.011 [-0.017, +0.036] | +1.1% | 0.830 | 0.830 vs 0.830 |  |
| football | player_fouls_for | 6241/368 | 1.03 | 1.01 | +0.021 [-0.005, +0.050] | +2.0% | 0.820 | 0.849 vs 0.820 |  |
| football | player_headed_shots_for | 6359/575 | 0.26 | 0.26 | +0.001 [-0.013, +0.014] | +0.3% | 0.368 | 0.366 vs 0.368 |  |
| football | player_left_foot_shots_for | 6334/575 | 0.49 | 0.48 | +0.005 [-0.012, +0.025] | +1.1% | 0.527 | 0.521 vs 0.527 |  |
| football | player_offsides_for | 1975/504 | 0.37 | 0.44 | -0.069 [-0.101, -0.044] | -18.6% | 0.519 | 0.519 vs 0.519 | **TAK** |
| football | player_right_foot_shots_for | 7532/575 | 0.67 | 0.62 | +0.051 [+0.030, +0.074] | +7.6% | 0.605 | 0.590 vs 0.605 | **TAK** |
| football | player_shots_for | 9407/575 | 1.24 | 1.28 | -0.047 [-0.076, -0.024] | -3.8% | 0.920 | 0.935 vs 0.920 | **TAK** |
| football | player_shots_on_target_for | 7787/577 | 0.47 | 0.54 | -0.068 [-0.083, -0.053] | -14.4% | 0.554 | 0.550 vs 0.554 | **TAK** |
| football | player_shots_outside_box_for | 8111/575 | 0.47 | 0.45 | +0.019 [+0.003, +0.032] | +4.0% | 0.522 | 0.511 vs 0.522 | **TAK** |
| football | player_sot_headed_for | 3333/572 | 0.10 | 0.12 | -0.015 [-0.024, -0.006] | -14.6% | 0.193 | 0.225 vs 0.193 | **TAK** |
| football | player_sot_left_foot_for | 5081/575 | 0.19 | 0.19 | +0.001 [-0.009, +0.015] | +0.7% | 0.295 | 0.295 vs 0.295 |  |
| football | player_sot_outside_box_for | 5940/575 | 0.16 | 0.15 | +0.009 [-0.001, +0.021] | +5.8% | 0.264 | 0.267 vs 0.264 |  |
| football | player_sot_right_foot_for | 5646/575 | 0.31 | 0.27 | +0.038 [+0.022, +0.054] | +12.4% | 0.397 | 0.385 vs 0.397 | **TAK** |
| football | player_tackles_for | 4091/241 | 1.49 | 1.45 | +0.040 [-0.011, +0.090] | +2.7% | 1.088 | 1.088 vs 1.088 |  |
| football | saves_1h_for | 371/211 | 1.51 | 1.45 | +0.052 [-0.070, +0.189] | +3.5% | 1.044 | 1.131 vs 1.044 |  |
| football | saves_1h_total | 199/199 | 3.02 | 2.97 | +0.044 [-0.202, +0.294] | +1.5% | 1.466 | 1.515 vs 1.466 |  |
| football | saves_for | 970/525 | 3.36 | 3.14 | +0.225 [+0.104, +0.343] | +6.7% | 1.583 | 1.651 vs 1.583 | **TAK** |
| football | saves_total | 524/524 | 6.64 | 6.37 | +0.272 [+0.025, +0.478] | +4.1% | 2.107 | 2.136 vs 2.107 | **TAK** |
| football | shots_1h_for | 489/277 | 6.53 | 6.57 | -0.049 [-0.265, +0.169] | -0.8% | 2.342 | 2.610 vs 2.342 |  |
| football | shots_1h_total | 506/506 | 12.95 | 12.78 | +0.173 [-0.169, +0.520] | +1.3% | 2.924 | 2.933 vs 2.924 |  |
| football | shots_2h_for | 190/108 | 7.27 | 7.57 | -0.302 [-0.685, +0.185] | -4.2% | 2.770 | 3.260 vs 2.770 |  |
| football | shots_2h_total | 106/106 | 15.06 | 14.97 | +0.087 [-0.731, +0.949] | +0.6% | 3.254 | 3.347 vs 3.254 |  |
| football | shots_for | 1061/580 | 14.04 | 14.19 | -0.153 [-0.448, +0.093] | -1.1% | 3.866 | 4.461 vs 3.866 |  |
| football | shots_on_target_1h_for | 533/302 | 2.14 | 2.19 | -0.055 [-0.192, +0.067] | -2.6% | 1.186 | 1.245 vs 1.186 |  |
| football | shots_on_target_1h_total | 529/529 | 4.27 | 4.19 | +0.077 [-0.110, +0.241] | +1.8% | 1.635 | 1.674 vs 1.635 |  |
| football | shots_on_target_2h_for | 234/133 | 2.67 | 2.62 | +0.050 [-0.165, +0.273] | +1.9% | 1.361 | 1.475 vs 1.361 |  |
| football | shots_on_target_2h_total | 131/131 | 5.40 | 5.16 | +0.236 [-0.164, +0.662] | +4.4% | 1.895 | 1.906 vs 1.895 |  |
| football | shots_on_target_for | 1069/584 | 4.71 | 4.77 | -0.067 [-0.188, +0.051] | -1.4% | 1.865 | 1.983 vs 1.865 |  |
| football | shots_on_target_total | 581/581 | 9.52 | 9.51 | +0.011 [-0.261, +0.245] | +0.1% | 2.390 | 2.408 vs 2.390 |  |
| football | shots_total | 577/577 | 28.36 | 28.25 | +0.111 [-0.357, +0.632] | +0.4% | 4.796 | 4.802 vs 4.796 |  |
| football | tackles_for | 436/240 | 16.77 | 16.05 | +0.716 [+0.209, +1.223] | +4.3% | 3.992 | 4.091 vs 3.992 | **TAK** |
| football | tackles_total | 238/238 | 33.50 | 32.23 | +1.271 [+0.347, +2.110] | +3.8% | 5.873 | 5.700 vs 5.873 | **TAK** |
| football | throw_ins_1h_for | 112/67 | 8.27 | 8.76 | -0.497 [-1.107, +0.144] | -6.0% | 2.474 | 2.676 vs 2.474 |  |
| football | throw_ins_1h_total | 65/65 | 16.66 | 17.25 | -0.593 [-1.572, +0.445] | -3.6% | 3.410 | 3.481 vs 3.410 |  |
| football | throw_ins_2h_for | 112/67 | 7.95 | 8.73 | -0.779 [-1.324, -0.102] | -9.8% | 2.697 | 2.844 vs 2.697 | **TAK** |
| football | throw_ins_2h_total | 65/65 | 16.08 | 17.19 | -1.112 [-2.120, -0.004] | -6.9% | 3.812 | 3.799 vs 3.812 | **TAK** |
| football | throw_ins_for | 439/241 | 17.65 | 18.13 | -0.480 [-0.957, +0.031] | -2.7% | 4.117 | 4.454 vs 4.117 |  |
| football | throw_ins_total | 240/240 | 35.33 | 36.01 | -0.673 [-1.534, +0.185] | -1.9% | 5.584 | 5.451 vs 5.584 |  |
| tennis | aces_for | 29/17 | 6.10 | 6.72 | -0.617 [-1.936, +0.801] | -10.1% | 2.472 | 2.743 vs 2.472 |  |
| tennis | double_faults_for | 29/17 | 1.83 | 2.08 | -0.253 [-0.707, +0.227] | -13.9% | 1.009 | 1.114 vs 1.009 |  |
| tennis | games_set1_total | 1576/1576 | 9.33 | 9.32 | +0.007 [-0.084, +0.095] | +0.1% | 1.543 | 1.595 vs 1.543 |  |
| tennis | games_set2_total | 1577/1577 | 9.27 | 9.33 | -0.054 [-0.147, +0.054] | -0.6% | 1.606 | 1.648 vs 1.606 |  |
| tennis | games_total | 1581/1581 | 21.36 | 20.88 | +0.477 [+0.236, +0.761] | +2.2% | 4.662 | 4.684 vs 4.662 |  |
| tennis | games_won_for | 3343/1772 | 10.72 | 11.02 | -0.303 [-0.439, -0.175] | -2.8% | 3.264 | 3.307 vs 3.264 |  |
| tennis | games_won_set1_for | 3238/1706 | 4.69 | 4.85 | -0.164 [-0.216, -0.117] | -3.5% | 1.638 | 1.616 vs 1.638 | **TAK** |
| tennis | games_won_set2_for | 3232/1702 | 4.67 | 4.77 | -0.099 [-0.153, -0.048] | -2.1% | 1.695 | 1.682 vs 1.695 |  |
| tennis | serve_points_for | 29/17 | 7.93 | 8.80 | -0.870 [-2.285, +0.658] | -11.0% | 3.057 | 3.203 vs 3.057 |  |
| tennis | sets_total | 1783/1783 | 2.28 | 2.29 | -0.003 [-0.026, +0.019] | -0.2% | 0.407 | 0.408 vs 0.407 |  |
| tennis | tiebreaks_total | 455/455 | 0.35 | 0.31 | +0.042 [-0.006, +0.099] | +12.0% | 0.465 | 0.463 vs 0.465 |  |

### Kalibracja, log loss, AUC w paśmie ceny - zakres (sport, rynek, kierunek)

Luka = zrealizowane - deklarowane (ujemna = model obiecuje za dużo); (n/mecze).

| sport | rynek | kier. | grupa | conf >= 0.70 | conf, przeszły bramki | p_central (wszystkie) | p_central >= 0.70 | LL p_c / conf / rynek | AUC w paśmie conf / p_c | flagi |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| basketball | h1_team_total | OVER | count | - | - | -0.028 [-0.053, -0.002] (3779/1034) | -0.234 [-0.333, -0.124] (198/125) | 0.708 / 0.693 / 0.688 | 0.493 / 0.509 (3779) | **1** |
| basketball | h1_team_total | UNDER | count | - | - | +0.029 [+0.002, +0.057] (3786/1033) | -0.114 [-0.238, -0.002] (94/70) | 0.707 / 0.695 / 0.687 | 0.518 / 0.513 (3786) | **1** |
| basketball | h1_total | OVER | count | - | - | -0.030 [-0.071, +0.011] (3069/967) | -0.131 [-0.264, -0.015] (155/82) | 0.697 / 0.688 / 0.685 | 0.511 / 0.538 (3067) | **1** |
| basketball | h1_total | UNDER | count | - | - | +0.032 [-0.002, +0.067] (3072/968) | -0.129 [-0.263, -0.002] (128/68) | 0.695 / 0.693 / 0.685 | 0.519 / 0.546 (3067) | **1** |
| basketball | h2_team_total | OVER | count | - | - | +0.020 [-0.022, +0.059] (2058/289) | -0.167 [-0.343, -0.012] (69/42) | 0.702 / 0.702 / 0.688 | 0.496 / 0.517 (2058) | **1** |
| basketball | h2_team_total | UNDER | count | - | - | -0.019 [-0.059, +0.024] (2063/289) | -0.135 [-0.309, +0.046] (54/36) | 0.703 / 0.689 / 0.688 | 0.528 / 0.515 (2063) |  |
| basketball | h2_total | OVER | count | - | - | +0.023 [-0.031, +0.088] (1530/276) | -0.224 [-0.417, -0.036] (63/32) | 0.710 / 0.705 / 0.688 | 0.510 / 0.518 (1528) | **1** |
| basketball | h2_total | UNDER | count | - | - | -0.017 [-0.078, +0.053] (1529/277) | -0.180 [-0.340, -0.017] (87/42) | 0.709 / 0.692 / 0.688 | 0.502 / 0.511 (1524) | **1** |
| basketball | quarter_team_total#p1 | OVER | count | - | - | -0.010 [-0.036, +0.015] (3051/1153) | -0.049 [-0.178, +0.067] (63/54) | 0.689 / 0.696 / 0.687 | 0.506 / 0.522 (3040) |  |
| basketball | quarter_team_total#p1 | UNDER | count | +0.286 [+0.286, +0.286] (1/1) | +0.286 [+0.286, +0.286] (1/1) | +0.010 [-0.016, +0.035] (3051/1153) | -0.019 [-0.119, +0.094] (86/61) | 0.689 / 0.705 / 0.687 | 0.541 / 0.526 (3041) |  |
| basketball | quarter_team_total#p2 | OVER | count | - | - | +0.008 [-0.040, +0.061] (327/198) | -0.074 [-0.786, +0.292] (3/3) | 0.695 / 0.705 / 0.694 | 0.509 / 0.537 (327) |  |
| basketball | quarter_team_total#p2 | UNDER | count | - | - | -0.008 [-0.060, +0.040] (327/198) | - | 0.695 / 0.712 / 0.694 | 0.534 / 0.537 (327) |  |
| basketball | quarter_team_total#p3 | OVER | count | - | - | +0.023 [-0.027, +0.075] (287/173) | - | 0.706 / 0.715 / 0.691 | 0.493 / 0.473 (287) |  |
| basketball | quarter_team_total#p3 | UNDER | count | - | - | -0.023 [-0.079, +0.036] (287/173) | - | 0.706 / 0.707 / 0.691 | 0.515 / 0.473 (287) |  |
| basketball | quarter_team_total#p4 | OVER | count | - | - | +0.035 [-0.017, +0.090] (276/182) | - | 0.717 / 0.715 / 0.694 | 0.447 / 0.448 (276) |  |
| basketball | quarter_team_total#p4 | UNDER | count | - | - | -0.035 [-0.088, +0.020] (276/182) | - | 0.717 / 0.705 / 0.694 | 0.503 / 0.448 (276) |  |
| basketball | quarter_total#p1 | OVER | count | - | - | -0.016 [-0.055, +0.022] (2629/1041) | -0.028 [-0.147, +0.088] (101/68) | 0.687 / 0.684 / 0.682 | 0.520 / 0.532 (2629) |  |
| basketball | quarter_total#p1 | UNDER | count | - | - | +0.018 [-0.020, +0.054] (2612/1041) | -0.087 [-0.206, +0.004] (134/80) | 0.685 / 0.688 / 0.682 | 0.510 / 0.542 (2612) |  |
| basketball | quarter_total#p2 | OVER | count | - | - | -0.008 [-0.062, +0.050] (329/328) | -0.739 [-0.739, -0.739] (1/1) | 0.705 / 0.700 / 0.694 | 0.488 / 0.496 (329) |  |
| basketball | quarter_total#p2 | UNDER | count | - | - | +0.008 [-0.044, +0.060] (329/328) | - | 0.705 / 0.692 / 0.694 | 0.507 / 0.496 (329) |  |
| basketball | quarter_total#p3 | OVER | count | - | - | -0.037 [-0.099, +0.025] (284/283) | -0.706 [-0.706, -0.706] (1/1) | 0.716 / 0.700 / 0.694 | 0.469 / 0.462 (283) |  |
| basketball | quarter_total#p3 | UNDER | count | - | - | +0.037 [-0.022, +0.092] (284/283) | - | 0.716 / 0.695 / 0.694 | 0.503 / 0.462 (283) |  |
| basketball | quarter_total#p4 | OVER | count | - | - | +0.005 [-0.056, +0.060] (313/312) | - | 0.692 / 0.694 / 0.693 | 0.523 / 0.538 (313) |  |
| basketball | quarter_total#p4 | UNDER | count | - | - | -0.005 [-0.059, +0.047] (313/312) | - | 0.692 / 0.693 / 0.693 | 0.513 / 0.539 (312) |  |
| basketball | team_total | OVER | count | - | - | -0.006 [-0.034, +0.021] (7061/1238) | -0.179 [-0.276, -0.098] (342/158) | 0.705 / 0.691 / 0.689 | 0.509 / 0.526 (7049) | **1** |
| basketball | team_total | UNDER | count | - | - | +0.008 [-0.023, +0.034] (7080/1240) | -0.154 [-0.233, -0.081] (347/179) | 0.707 / 0.694 / 0.689 | 0.521 / 0.525 (7075) | **1** |
| basketball | total | OVER | count | - | - | +0.006 [-0.027, +0.036] (12275/1371) | -0.126 [-0.196, -0.064] (1349/290) | 0.680 / 0.673 / 0.661 | 0.491 / 0.517 (12275) | **1** |
| basketball | total | UNDER | count | -0.202 [-0.702, +0.298] (8/5) | -0.502 [-0.702, +0.298] (5/3) | -0.006 [-0.036, +0.023] (12282/1371) | -0.062 [-0.125, -0.005] (1691/321) | 0.679 / 0.672 / 0.660 | 0.511 / 0.522 (12282) | **1** |
| basketball | double_chance | SIDE | result | -0.034 [-0.109, +0.049] (135/135) | -0.183 [-0.303, -0.052] (57/57) | +0.003 [-0.006, +0.012] (1180/626) | -0.047 [-0.115, +0.015] (182/182) | 0.659 / 0.664 / 0.623 | 0.508 / 0.452 (1162) |  |
| basketball | h1_1x2 | SIDE | result | +0.033 [-0.057, +0.116] (95/95) | -0.081 [-0.243, +0.079] (34/34) | +0.000 [-0.001, +0.001] (3994/1342) | -0.018 [-0.073, +0.036] (236/236) | 0.476 / 0.485 / 0.466 | 0.510 / 0.521 (3994) |  |
| basketball | h1_dnb | SIDE | result | -0.082 [-0.242, +0.079] (38/38) | -0.246 [-0.499, +0.001] (15/15) | +0.002 [-0.001, +0.006] (978/497) | -0.096 [-0.186, -0.009] (110/110) | 0.661 / 0.661 / 0.636 | 0.490 / 0.455 (977) | **1** |
| basketball | h1_handicap | SIDE | result | - | - | +0.000 [-0.000, +0.001] (6161/1029) | -0.137 [-0.237, -0.029] (171/108) | 0.697 / 0.690 / 0.685 | 0.506 / 0.507 (6161) | **1** |
| basketball | h2_1x2 | SIDE | result | - | - | -0.000 [-0.002, +0.002] (863/290) | -0.052 [-0.212, +0.099] (32/32) | 0.503 / 0.505 / 0.494 | 0.510 / 0.512 (845) |  |
| basketball | h2_dnb | SIDE | result | - | - | +0.000 [-0.005, +0.006] (545/280) | -0.052 [-0.195, +0.109] (38/38) | 0.683 / 0.688 / 0.665 | 0.482 / 0.451 (522) |  |
| basketball | h2_double_chance | SIDE | result | - | - | +0.001 [-0.010, +0.014] (563/290) | -0.066 [-0.204, +0.056] (48/48) | 0.682 / 0.690 / 0.666 | 0.453 / 0.483 (526) |  |
| basketball | h2_handicap | SIDE | result | - | - | -0.000 [-0.000, -0.000] (3181/278) | -0.025 [-0.152, +0.089] (84/55) | 0.688 / 0.683 / 0.676 | 0.514 / 0.484 (3181) |  |
| basketball | handicap | SIDE | result | - | - | -0.000 [-0.000, -0.000] (13258/1199) | -0.082 [-0.129, -0.031] (1355/344) | 0.679 / 0.674 / 0.653 | 0.503 / 0.496 (13258) | **1** |
| basketball | odd_even | SIDE | result | - | - | -0.000 [-0.000, -0.000] (3368/1684) | - | 0.693 / 0.694 / 0.693 | 0.508 / 0.513 (3368) |  |
| basketball | quarter_1x2#p1 | SIDE | result | +0.098 [-0.063, +0.235] (30/30) | +0.048 [-0.202, +0.298] (12/12) | +0.001 [-0.000, +0.002] (3519/1177) | +0.053 [-0.041, +0.139] (83/83) | 0.506 / 0.508 / 0.497 | 0.529 / 0.516 (3506) |  |
| basketball | quarter_1x2#p2 | SIDE | result | +0.227 [+0.048, +0.298] (14/14) | +0.298 [+0.298, +0.299] (9/9) | -0.001 [-0.001, -0.000] (1457/488) | +0.088 [-0.051, +0.199] (33/33) | 0.519 / 0.528 / 0.516 | 0.508 / 0.534 (1454) |  |
| basketball | quarter_1x2#p3 | SIDE | result | +0.048 [-0.249, +0.298] (12/12) | -0.035 [-0.452, +0.298] (6/6) | -0.000 [-0.001, -0.000] (1349/451) | +0.070 [-0.090, +0.206] (26/26) | 0.520 / 0.525 / 0.514 | 0.502 / 0.504 (1346) |  |
| basketball | quarter_1x2#p4 | SIDE | result | -0.369 [-0.702, +0.048] (6/6) | -0.702 [-0.704, -0.701] (3/3) | +0.000 [-0.001, +0.001] (1348/451) | -0.266 [-0.483, -0.032] (21/21) | 0.537 / 0.531 / 0.528 | 0.527 / 0.524 (1338) |  |
| basketball | quarter_dnb#p1 | SIDE | result | - | - | -0.000 [-0.001, +0.000] (521/261) | +0.040 [-0.150, +0.203] (23/23) | 0.683 / 0.733 / 0.657 | 0.458 / 0.443 (488) |  |
| basketball | quarter_dnb#p2 | SIDE | result | - | - | -0.000 [-0.000, +0.000] (288/144) | -0.109 [-0.479, +0.261] (8/8) | 0.689 / 0.748 / 0.683 | 0.478 / 0.562 (256) |  |
| basketball | quarter_dnb#p3 | SIDE | result | - | - | -0.000 [-0.000, +0.000] (276/138) | -0.007 [-0.288, +0.222] (14/14) | 0.666 / 0.731 / 0.669 | 0.533 / 0.549 (242) |  |
| basketball | quarter_dnb#p4 | SIDE | result | - | - | +0.000 [-0.000, +0.000] (282/141) | -0.002 [-0.390, +0.291] (7/7) | 0.707 / 0.746 / 0.683 | 0.511 / 0.447 (273) |  |
| basketball | quarter_handicap#p1 | SIDE | result | -0.225 [-0.722, +0.273] (6/5) | -0.225 [-0.724, +0.273] (6/5) | -0.000 [-0.000, -0.000] (5440/1065) | -0.127 [-0.220, -0.046] (179/135) | 0.692 / 0.687 / 0.680 | 0.498 / 0.493 (5440) | **1** |
| basketball | quarter_handicap#p2 | SIDE | result | - | - | -0.000 [-0.000, -0.000] (724/362) | -0.283 [-0.604, +0.081] (9/9) | 0.697 / 0.696 / 0.693 | 0.499 / 0.538 (722) |  |
| basketball | quarter_handicap#p3 | SIDE | result | - | - | -0.000 [-0.000, -0.000] (676/338) | -0.348 [-0.720, +0.021] (8/8) | 0.710 / 0.698 / 0.695 | 0.482 / 0.471 (676) |  |
| basketball | quarter_handicap#p4 | SIDE | result | - | - | -0.000 [-0.000, -0.000] (740/370) | -0.205 [-0.709, +0.298] (2/2) | 0.714 / 0.696 / 0.694 | 0.498 / 0.440 (740) |  |
| basketball | result_1x2 | SIDE | result | -0.017 [-0.110, +0.067] (80/80) | -0.176 [-0.351, -0.020] (30/30) | +0.000 [-0.001, +0.002] (1938/652) | -0.003 [-0.062, +0.056] (205/205) | 0.474 / 0.486 / 0.446 | 0.503 / 0.491 (1938) |  |
| basketball | team_odd_even | SIDE | result | - | - | -0.000 [-0.000, -0.000] (2510/629) | - | 0.693 / 0.693 / 0.693 | 0.504 / 0.513 (2510) |  |
| basketball | winner | SIDE | result | +0.090 [+0.054, +0.120] (482/482) | -0.081 [-0.179, +0.024] (75/75) | -0.000 [-0.000, -0.000] (3181/1591) | -0.010 [-0.042, +0.021] (633/633) | 0.609 / 0.619 / 0.571 | 0.497 / 0.514 (3181) | **1** |
| cs2 | map_rounds_total#p1 | OVER | count | +0.091 [-0.036, +0.199] (58/32) | -0.010 [-0.190, +0.152] (25/21) | +0.120 [+0.035, +0.202] (386/100) | +0.082 [-0.050, +0.187] (58/32) | 0.649 / 0.689 / 0.634 | 0.436 / 0.543 (372) | **1** |
| cs2 | map_rounds_total#p1 | UNDER | count | -0.133 [-0.271, +0.005] (59/33) | +0.015 [-0.144, +0.155] (17/12) | -0.120 [-0.207, -0.022] (386/100) | -0.172 [-0.326, -0.048] (60/33) | 0.649 / 0.637 / 0.634 | 0.443 / 0.536 (372) | **2** |
| cs2 | map_rounds_total#p2 | OVER | count | +0.091 [-0.060, +0.207] (44/25) | +0.034 [-0.143, +0.199] (24/18) | +0.063 [-0.031, +0.157] (327/92) | +0.087 [-0.069, +0.201] (44/25) | 0.640 / 0.647 / 0.630 | 0.462 / 0.476 (302) |  |
| cs2 | map_rounds_total#p2 | UNDER | count | -0.115 [-0.296, +0.058] (48/25) | -0.088 [-0.417, +0.181] (15/11) | -0.063 [-0.162, +0.028] (327/92) | -0.153 [-0.308, +0.008] (49/25) | 0.640 / 0.650 / 0.630 | 0.499 / 0.503 (298) |  |
| cs2 | map_rounds_total#p3 | OVER | count | +0.089 [-0.119, +0.229] (22/12) | +0.203 [+0.182, +0.216] (13/9) | +0.035 [-0.088, +0.155] (159/45) | +0.085 [-0.142, +0.225] (22/12) | 0.592 / 0.639 / 0.591 | 0.426 / 0.489 (94) |  |
| cs2 | map_rounds_total#p3 | UNDER | count | +0.135 [+0.014, +0.225] (24/13) | +0.182 [+0.137, +0.215] (7/5) | -0.035 [-0.144, +0.106] (159/45) | +0.094 [-0.031, +0.177] (25/13) | 0.592 / 0.609 / 0.591 | 0.460 / 0.476 (98) |  |
| cs2 | map_team_rounds#p1 | OVER | count | +0.269 [+0.258, +0.280] (11/7) | +0.278 [+0.278, +0.278] (1/1) | +0.041 [-0.003, +0.088] (359/68) | +0.040 [-0.090, +0.167] (59/32) | 0.669 / 0.674 / 0.663 | 0.536 / 0.540 (355) |  |
| cs2 | map_team_rounds#p1 | UNDER | count | -0.701 [-0.701, -0.701] (2/1) | -0.701 [-0.701, -0.701] (2/1) | -0.041 [-0.093, +0.009] (359/68) | -0.254 [-0.746, +0.237] (4/2) | 0.669 / 0.676 / 0.663 | 0.478 / 0.546 (357) |  |
| cs2 | map_team_rounds#p2 | OVER | count | +0.009 [-0.299, +0.263] (12/6) | +0.229 [+0.229, +0.229] (2/1) | +0.047 [+0.000, +0.106] (300/61) | -0.065 [-0.240, +0.097] (48/27) | 0.677 / 0.680 / 0.664 | 0.537 / 0.519 (291) | **1** |
| cs2 | map_team_rounds#p2 | UNDER | count | - | - | -0.047 [-0.097, +0.003] (300/61) | -0.737 [-0.737, -0.737] (1/1) | 0.677 / 0.659 / 0.664 | 0.412 / 0.511 (291) |  |
| cs2 | map_team_rounds#p3 | OVER | count | +0.267 [+0.264, +0.278] (4/2) | - | -0.010 [-0.058, +0.050] (141/28) | -0.206 [-0.476, +0.034] (17/11) | 0.755 / 0.725 / 0.729 | 0.367 / 0.340 (100) |  |
| cs2 | map_team_rounds#p3 | UNDER | count | - | - | +0.010 [-0.054, +0.053] (141/28) | - | 0.755 / 0.711 / 0.729 | 0.471 / 0.338 (99) |  |
| cs2 | maps_total | OVER | count | - | - | +0.073 [-0.025, +0.163] (111/111) | - | 0.692 / 0.706 / 0.693 | 0.532 / 0.498 (103) |  |
| cs2 | maps_total | UNDER | count | - | - | -0.092 [-0.187, +0.005] (105/105) | - | 0.713 / 0.697 / 0.706 | 0.502 / 0.468 (100) |  |
| cs2 | player_assists#p1 | OVER | count | - | - | +0.070 [+0.006, +0.142] (454/47) | - | 0.708 / 0.710 / 0.703 | 0.454 / 0.509 (454) | **1** |
| cs2 | player_assists#p1 | UNDER | count | - | - | -0.065 [-0.142, +0.001] (452/47) | -0.117 [-0.510, +0.275] (5/4) | 0.702 / 0.694 / 0.702 | 0.488 / 0.521 (452) |  |
| cs2 | player_assists#p2 | OVER | count | - | - | +0.071 [-0.013, +0.150] (382/39) | - | 0.693 / 0.709 / 0.695 | 0.494 / 0.554 (382) |  |
| cs2 | player_assists#p2 | UNDER | count | - | - | -0.070 [-0.156, +0.014] (381/39) | +0.083 [-0.560, +0.292] (5/4) | 0.692 / 0.693 / 0.695 | 0.529 / 0.557 (381) |  |
| cs2 | player_deaths#p1 | OVER | count | - | - | +0.107 [+0.008, +0.191] (468/48) | - | 0.715 / 0.711 / 0.692 | 0.469 / 0.520 (468) | **1** |
| cs2 | player_deaths#p1 | UNDER | count | - | - | -0.100 [-0.195, -0.002] (462/48) | -0.548 [-0.730, +0.294] (6/4) | 0.708 / 0.690 / 0.691 | 0.535 / 0.536 (462) | **1** |
| cs2 | player_deaths#p2 | OVER | count | - | - | +0.077 [-0.028, +0.204] (395/40) | - | 0.713 / 0.706 / 0.696 | 0.533 / 0.510 (395) |  |
| cs2 | player_deaths#p2 | UNDER | count | - | - | -0.077 [-0.183, +0.032] (395/40) | -0.203 [-0.703, +0.298] (2/2) | 0.713 / 0.696 / 0.696 | 0.410 / 0.509 (394) |  |
| cs2 | player_headshots#p1 | OVER | count | - | - | +0.068 [+0.011, +0.128] (466/48) | - | 0.698 / 0.712 / 0.699 | 0.457 / 0.552 (448) | **1** |
| cs2 | player_headshots#p1 | UNDER | count | - | - | -0.068 [-0.122, -0.013] (466/48) | -0.118 [-0.585, +0.281] (5/5) | 0.698 / 0.697 / 0.699 | 0.461 / 0.551 (466) | **1** |
| cs2 | player_headshots#p2 | OVER | count | - | - | +0.034 [-0.031, +0.095] (393/40) | - | 0.688 / 0.705 / 0.691 | 0.453 / 0.564 (393) |  |
| cs2 | player_headshots#p2 | UNDER | count | - | - | -0.034 [-0.103, +0.037] (393/40) | -0.216 [-0.708, +0.281] (4/4) | 0.688 / 0.695 / 0.691 | 0.448 / 0.562 (393) |  |
| cs2 | player_kills#p1 | OVER | count | - | - | +0.084 [-0.000, +0.151] (511/48) | - | 0.707 / 0.707 / 0.691 | 0.443 / 0.509 (509) |  |
| cs2 | player_kills#p1 | UNDER | count | - | - | -0.081 [-0.152, -0.010] (507/48) | -0.701 [-0.701, -0.701] (1/1) | 0.704 / 0.690 / 0.691 | 0.473 / 0.512 (504) | **1** |
| cs2 | player_kills#p2 | OVER | count | - | - | +0.078 [-0.005, +0.176] (439/40) | - | 0.718 / 0.704 / 0.693 | 0.513 / 0.470 (410) |  |
| cs2 | player_kills#p2 | UNDER | count | - | - | -0.078 [-0.165, +0.019] (439/40) | -0.705 [-0.710, -0.701] (2/2) | 0.718 / 0.694 / 0.693 | 0.456 / 0.452 (437) |  |
| cs2 | team_maps | OVER | count | +0.050 [-0.060, +0.142] (66/55) | +0.087 [-0.035, +0.198] (40/35) | +0.009 [-0.019, +0.041] (258/70) | +0.029 [-0.068, +0.116] (74/62) | 0.623 / 0.626 / 0.625 | 0.598 / 0.575 (223) |  |
| cs2 | team_maps | UNDER | count | +0.182 [-0.052, +0.279] (11/11) | +0.288 [+0.273, +0.292] (4/4) | -0.008 [-0.039, +0.024] (255/70) | +0.172 [-0.043, +0.263] (12/12) | 0.622 / 0.641 / 0.623 | 0.480 / 0.582 (225) |  |
| cs2 | team_rounds | OVER | count | -0.206 [-0.708, +0.296] (2/2) | -0.206 [-0.708, +0.296] (2/2) | +0.079 [-0.024, +0.172] (121/68) | -0.059 [-0.494, +0.251] (7/7) | 0.712 / 0.720 / 0.706 | 0.569 / 0.482 (89) |  |
| cs2 | team_rounds | UNDER | count | - | - | -0.058 [-0.169, +0.052] (110/67) | - | 0.701 / 0.701 / 0.708 | 0.361 / 0.459 (84) |  |
| cs2 | exact_maps | SIDE | result | - | - | -0.004 [-0.007, -0.001] (439/111) | - | 0.540 / 0.556 / 0.535 | 0.464 / 0.533 (398) |  |
| cs2 | map_rounds_handicap#p1 | SIDE | result | +0.075 [-0.004, +0.150] (164/34) | +0.025 [-0.119, +0.139] (83/32) | -0.000 [-0.001, -0.000] (936/97) | +0.024 [-0.066, +0.101] (219/42) | 0.554 / 0.580 / 0.542 | 0.496 / 0.523 (936) |  |
| cs2 | map_rounds_handicap#p2 | SIDE | result | +0.083 [-0.012, +0.157] (124/26) | +0.029 [-0.151, +0.143] (65/25) | +0.001 [-0.000, +0.004] (785/90) | +0.010 [-0.086, +0.085] (169/35) | 0.584 / 0.606 / 0.569 | 0.486 / 0.543 (785) |  |
| cs2 | map_rounds_handicap#p3 | SIDE | result | +0.014 [-0.161, +0.163] (60/12) | -0.005 [-0.220, +0.201] (33/12) | -0.000 [-0.000, +0.000] (389/43) | -0.024 [-0.175, +0.088] (91/20) | 0.614 / 0.634 / 0.594 | 0.543 / 0.534 (389) |  |
| cs2 | map_winner#p1 | SIDE | result | - | - | +0.003 [-0.002, +0.010] (392/199) | -0.122 [-0.381, +0.086] (18/18) | 0.691 / 0.698 / 0.686 | 0.482 / 0.504 (373) |  |
| cs2 | map_winner#p2 | SIDE | result | - | - | -0.002 [-0.004, -0.000] (379/192) | +0.101 [-0.117, +0.267] (18/18) | 0.624 / 0.642 / 0.625 | 0.492 / 0.578 (376) |  |
| cs2 | map_winner#p3 | SIDE | result | - | - | -0.002 [-0.005, +0.000] (182/92) | +0.018 [-0.393, +0.276] (8/8) | 0.685 / 0.683 / 0.700 | 0.511 / 0.551 (144) |  |
| cs2 | maps_handicap | SIDE | result | -0.027 [-0.149, +0.084] (54/52) | -0.010 [-0.150, +0.106] (36/36) | -0.000 [-0.001, +0.000] (330/109) | -0.004 [-0.112, +0.093] (66/63) | 0.600 / 0.631 / 0.603 | 0.471 / 0.564 (316) |  |
| cs2 | match_winner | SIDE | result | +0.143 [-0.004, +0.268] (24/24) | +0.197 [+0.030, +0.268] (14/14) | -0.002 [-0.008, +0.005] (545/287) | -0.027 [-0.164, +0.078] (49/49) | 0.654 / 0.669 / 0.651 | 0.503 / 0.574 (535) |  |
| cs2 | rounds_handicap | SIDE | result | - | - | +0.000 [-0.000, +0.000] (138/69) | -0.408 [-0.739, -0.019] (9/9) | 0.727 / 0.937 / 0.696 | 0.519 / 0.544 (136) |  |
| football | cards_points_1h_for | OVER | count | - | - | +0.022 [-0.002, +0.049] (1738/934) | +0.282 [+0.272, +0.290] (7/7) | 0.679 / 0.685 / 0.677 | 0.497 / 0.524 (1661) |  |
| football | cards_points_1h_for | UNDER | count | +0.287 [+0.272, +0.299] (6/6) | +0.293 [+0.280, +0.299] (5/5) | -0.022 [-0.048, +0.005] (1738/934) | +0.059 [-0.172, +0.251] (16/14) | 0.678 / 0.683 / 0.676 | 0.512 / 0.531 (1666) |  |
| football | cards_points_1h_total | OVER | count | +0.064 [-0.016, +0.142] (83/83) | +0.058 [-0.060, +0.161] (50/50) | -0.001 [-0.028, +0.026] (1487/1056) | -0.051 [-0.109, +0.014] (191/191) | 0.634 / 0.678 / 0.630 | 0.515 / 0.508 (1422) |  |
| football | cards_points_1h_total | UNDER | count | +0.028 [-0.032, +0.081] (174/174) | +0.022 [-0.040, +0.089] (145/145) | +0.001 [-0.026, +0.026] (1487/1056) | -0.015 [-0.061, +0.031] (269/241) | 0.640 / 0.667 / 0.636 | 0.526 / 0.533 (1387) |  |
| football | cards_points_2h_for | OVER | count | -0.051 [-0.718, +0.284] (3/3) | -0.051 [-0.718, +0.284] (3/3) | +0.019 [-0.027, +0.066] (500/276) | +0.000 [-0.163, +0.157] (26/26) | 0.676 / 0.683 / 0.674 | 0.507 / 0.541 (478) |  |
| football | cards_points_2h_for | UNDER | count | - | - | -0.019 [-0.060, +0.024] (500/276) | +0.058 [-0.222, +0.288] (9/8) | 0.679 / 0.691 / 0.676 | 0.518 / 0.552 (469) |  |
| football | cards_points_2h_total | OVER | count | +0.047 [-0.034, +0.123] (88/88) | +0.044 [-0.042, +0.119] (76/76) | +0.020 [-0.028, +0.071] (709/279) | -0.018 [-0.087, +0.034] (162/158) | 0.624 / 0.665 / 0.622 | 0.501 / 0.543 (662) |  |
| football | cards_points_2h_total | UNDER | count | +0.011 [-0.106, +0.110] (63/63) | -0.050 [-0.193, +0.067] (48/48) | -0.020 [-0.063, +0.027] (709/279) | -0.028 [-0.125, +0.061] (99/98) | 0.622 / 0.640 / 0.620 | 0.520 / 0.535 (675) |  |
| football | cards_points_for | OVER | count | +0.028 [-0.010, +0.066] (425/330) | -0.005 [-0.061, +0.051] (199/176) | +0.016 [-0.004, +0.035] (3935/1067) | +0.012 [-0.018, +0.042] (665/443) | 0.623 / 0.691 / 0.617 | 0.520 / 0.526 (3578) |  |
| football | cards_points_for | UNDER | count | -0.003 [-0.038, +0.034] (472/361) | -0.016 [-0.083, +0.046] (200/171) | -0.016 [-0.034, +0.004] (3929/1067) | -0.030 [-0.066, +0.003] (718/475) | 0.614 / 0.651 / 0.609 | 0.513 / 0.533 (3731) |  |
| football | cards_points_total | OVER | count | +0.018 [-0.014, +0.057] (614/572) | +0.020 [-0.023, +0.062] (373/342) | +0.017 [-0.006, +0.041] (4454/1067) | +0.015 [-0.013, +0.043] (926/651) | 0.593 / 0.644 / 0.591 | 0.525 / 0.558 (4063) |  |
| football | cards_points_total | UNDER | count | +0.009 [-0.023, +0.047] (620/517) | -0.003 [-0.049, +0.042] (372/299) | -0.018 [-0.040, +0.006] (4428/1067) | -0.017 [-0.047, +0.010] (1176/679) | 0.598 / 0.631 / 0.596 | 0.522 / 0.557 (4008) |  |
| football | corners_1h_for | OVER | count | +0.023 [-0.003, +0.049] (879/673) | +0.034 [-0.012, +0.078] (240/222) | +0.000 [-0.015, +0.016] (6293/1050) | -0.017 [-0.038, +0.004] (1324/819) | 0.594 / 0.640 / 0.591 | 0.529 / 0.548 (5681) |  |
| football | corners_1h_for | UNDER | count | +0.017 [-0.009, +0.043] (1105/678) | -0.012 [-0.064, +0.036] (366/282) | -0.000 [-0.017, +0.017] (6293/1050) | -0.011 [-0.032, +0.012] (1639/833) | 0.598 / 0.604 / 0.595 | 0.540 / 0.543 (5623) |  |
| football | corners_1h_total | OVER | count | +0.006 [-0.019, +0.029] (920/898) | -0.014 [-0.041, +0.018] (730/715) | +0.011 [-0.008, +0.030] (6649/1385) | -0.016 [-0.039, +0.006] (1517/1054) | 0.594 / 0.598 / 0.589 | 0.525 / 0.535 (5882) |  |
| football | corners_1h_total | UNDER | count | +0.006 [-0.019, +0.033] (1229/931) | +0.007 [-0.021, +0.038] (1040/796) | -0.011 [-0.030, +0.007] (6649/1385) | -0.036 [-0.059, -0.013] (1867/1120) | 0.590 / 0.622 / 0.586 | 0.519 / 0.535 (5941) | **1** |
| football | corners_2h_for | OVER | count | -0.015 [-0.055, +0.028] (332/228) | -0.074 [-0.144, +0.008] (116/103) | +0.001 [-0.022, +0.027] (2346/282) | -0.017 [-0.052, +0.012] (579/269) | 0.582 / 0.627 / 0.578 | 0.531 / 0.536 (2022) |  |
| football | corners_2h_for | UNDER | count | -0.009 [-0.043, +0.028] (496/241) | -0.023 [-0.087, +0.043] (221/141) | -0.001 [-0.029, +0.024] (2346/282) | -0.009 [-0.040, +0.025] (741/273) | 0.584 / 0.591 / 0.582 | 0.541 / 0.530 (2076) |  |
| football | corners_2h_total | OVER | count | +0.043 [-0.001, +0.085] (393/255) | +0.049 [+0.002, +0.093] (345/228) | +0.029 [-0.004, +0.062] (1955/270) | +0.036 [-0.003, +0.065] (539/267) | 0.524 / 0.541 / 0.519 | 0.511 / 0.522 (1754) |  |
| football | corners_2h_total | UNDER | count | +0.008 [-0.037, +0.051] (502/257) | +0.004 [-0.042, +0.047] (455/248) | -0.029 [-0.063, +0.008] (1955/270) | -0.013 [-0.053, +0.024] (752/269) | 0.529 / 0.546 / 0.523 | 0.557 / 0.541 (1680) |  |
| football | corners_for | OVER | count | +0.000 [-0.021, +0.020] (1941/942) | -0.018 [-0.047, +0.015] (683/482) | -0.005 [-0.016, +0.007] (14938/1437) | -0.019 [-0.033, -0.005] (3707/1132) | 0.580 / 0.590 / 0.568 | 0.511 / 0.528 (12315) |  |
| football | corners_for | UNDER | count | +0.013 [-0.004, +0.033] (2716/941) | -0.007 [-0.036, +0.023] (922/493) | +0.005 [-0.007, +0.017] (14951/1437) | -0.010 [-0.027, +0.005] (4398/1144) | 0.577 / 0.581 / 0.566 | 0.516 / 0.524 (12499) |  |
| football | corners_total | OVER | count | +0.021 [-0.000, +0.042] (2194/1175) | +0.014 [-0.005, +0.036] (1814/1013) | +0.016 [+0.001, +0.028] (15365/2535) | +0.008 [-0.009, +0.023] (3528/1434) | 0.569 / 0.601 / 0.566 | 0.521 / 0.549 (12438) |  |
| football | corners_total | UNDER | count | +0.014 [-0.009, +0.036] (2701/1139) | +0.015 [-0.010, +0.040] (2344/1068) | -0.016 [-0.031, -0.001] (15365/2535) | -0.013 [-0.033, +0.006] (4366/1502) | 0.566 / 0.596 / 0.562 | 0.529 / 0.546 (12676) |  |
| football | fouls_1h_for | OVER | count | - | - | +0.048 [-0.029, +0.129] (156/89) | -0.105 [-0.707, +0.299] (5/5) | 0.676 / 0.865 / 0.682 | 0.519 / 0.572 (137) |  |
| football | fouls_1h_for | UNDER | count | - | - | -0.048 [-0.119, +0.029] (156/89) | -0.080 [-0.733, +0.283] (3/3) | 0.676 / 0.693 / 0.682 | 0.489 / 0.570 (143) |  |
| football | fouls_2h_for | OVER | count | - | - | -0.065 [-0.133, +0.014] (156/89) | -0.486 [-0.794, +0.298] (4/4) | 0.713 / 0.706 / 0.696 | 0.486 / 0.522 (144) |  |
| football | fouls_2h_for | UNDER | count | - | - | +0.065 [-0.001, +0.136] (156/89) | +0.124 [+0.124, +0.124] (1/1) | 0.713 / 0.800 / 0.696 | 0.533 / 0.465 (143) |  |
| football | fouls_for | OVER | count | - | - | +0.039 [+0.001, +0.074] (712/368) | -0.277 [-0.563, -0.004] (13/13) | 0.686 / 0.714 / 0.690 | 0.522 / 0.596 (668) | **1** |
| football | fouls_for | UNDER | count | - | - | -0.039 [-0.074, -0.007] (712/368) | -0.127 [-0.288, +0.066] (34/28) | 0.686 / 0.711 / 0.690 | 0.553 / 0.592 (670) | **1** |
| football | fouls_total | OVER | count | - | - | +0.037 [-0.015, +0.090] (694/364) | -0.272 [-0.604, +0.126] (9/9) | 0.680 / 0.713 / 0.686 | 0.505 / 0.599 (653) |  |
| football | fouls_total | UNDER | count | - | - | -0.037 [-0.091, +0.015] (694/364) | -0.053 [-0.194, +0.082] (54/46) | 0.679 / 0.683 / 0.685 | 0.556 / 0.595 (651) |  |
| football | goal_kicks_for | OVER | count | - | - | +0.008 [-0.037, +0.053] (439/241) | +0.017 [-0.752, +0.296] (4/4) | 0.694 / 0.721 / 0.687 | 0.537 / 0.541 (420) |  |
| football | goal_kicks_for | UNDER | count | -0.721 [-0.721, -0.721] (1/1) | - | -0.004 [-0.052, +0.043] (439/241) | -0.242 [-0.421, -0.042] (26/26) | 0.696 / 0.730 / 0.687 | 0.515 / 0.535 (420) |  |
| football | goal_kicks_total | OVER | count | - | - | -0.005 [-0.089, +0.063] (320/240) | -0.393 [-0.768, +0.296] (3/3) | 0.707 / 0.731 / 0.691 | 0.474 / 0.512 (308) |  |
| football | goal_kicks_total | UNDER | count | - | - | +0.005 [-0.065, +0.071] (320/240) | -0.137 [-0.412, +0.118] (18/16) | 0.707 / 0.735 / 0.691 | 0.502 / 0.491 (308) |  |
| football | goals_1h_for | OVER | count | -0.063 [-0.169, +0.037] (65/65) | -0.045 [-0.246, +0.158] (20/20) | +0.020 [+0.010, +0.030] (8980/3288) | -0.057 [-0.142, +0.019] (122/122) | 0.587 / 0.643 / 0.569 | 0.504 / 0.523 (8441) |  |
| football | goals_1h_for | UNDER | count | +0.015 [-0.005, +0.035] (1288/1073) | +0.004 [-0.025, +0.032] (675/617) | -0.021 [-0.031, -0.012] (8925/3288) | -0.014 [-0.025, -0.000] (3444/1795) | 0.648 / 0.638 / 0.628 | 0.518 / 0.510 (7103) |  |
| football | goals_1h_total | OVER | count | +0.019 [-0.003, +0.041] (1542/1542) | -0.001 [-0.026, +0.026] (936/936) | +0.004 [-0.007, +0.017] (10263/3292) | +0.000 [-0.021, +0.020] (1776/1776) | 0.532 / 0.554 / 0.528 | 0.530 / 0.534 (9624) |  |
| football | goals_1h_total | UNDER | count | +0.021 [+0.005, +0.034] (2235/2230) | +0.018 [-0.000, +0.033] (1800/1795) | -0.004 [-0.014, +0.008] (10242/3292) | -0.003 [-0.014, +0.008] (4447/3264) | 0.575 / 0.576 / 0.569 | 0.523 / 0.521 (8149) |  |
| football | goals_2h_for | OVER | count | +0.025 [-0.028, +0.079] (206/206) | +0.024 [-0.075, +0.122] (71/71) | +0.013 [+0.003, +0.024] (9983/3291) | -0.061 [-0.106, -0.024] (515/512) | 0.594 / 0.656 / 0.581 | 0.514 / 0.517 (9358) | **1** |
| football | goals_2h_for | UNDER | count | +0.013 [-0.006, +0.033] (1396/970) | +0.022 [-0.005, +0.048] (757/627) | -0.014 [-0.023, -0.003] (9954/3291) | -0.009 [-0.023, +0.004] (3316/1509) | 0.645 / 0.640 / 0.631 | 0.524 / 0.517 (8063) |  |
| football | goals_2h_total | OVER | count | +0.008 [-0.007, +0.023] (2660/2660) | -0.003 [-0.020, +0.014] (1938/1938) | +0.002 [-0.008, +0.014] (11159/3294) | -0.003 [-0.018, +0.010] (3040/3027) | 0.543 / 0.547 / 0.537 | 0.523 / 0.520 (10318) |  |
| football | goals_2h_total | UNDER | count | +0.014 [-0.002, +0.031] (2443/2429) | +0.007 [-0.013, +0.024] (1947/1936) | -0.002 [-0.015, +0.008] (11158/3294) | -0.008 [-0.021, +0.006] (4195/3041) | 0.573 / 0.573 / 0.566 | 0.524 / 0.518 (9330) |  |
| football | goals_for | OVER | count | -0.001 [-0.017, +0.015] (2320/1910) | -0.008 [-0.032, +0.016] (1151/1028) | -0.001 [-0.009, +0.007] (20128/3310) | -0.010 [-0.024, +0.003] (3777/2764) | 0.543 / 0.573 / 0.524 | 0.520 / 0.519 (18162) |  |
| football | goals_for | UNDER | count | +0.034 [+0.024, +0.046] (3332/2468) | +0.024 [+0.000, +0.041] (1498/1304) | -0.000 [-0.009, +0.008] (19899/3310) | +0.001 [-0.008, +0.010] (8090/3259) | 0.585 / 0.584 / 0.567 | 0.522 / 0.518 (15807) | **1** |
| football | goals_total | OVER | count | +0.006 [-0.011, +0.018] (3329/3302) | -0.000 [-0.019, +0.019] (1932/1915) | +0.005 [-0.002, +0.014] (23801/5899) | -0.003 [-0.014, +0.007] (5894/4480) | 0.566 / 0.573 / 0.560 | 0.527 / 0.534 (20061) |  |
| football | goals_total | UNDER | count | +0.022 [+0.010, +0.035] (4045/3745) | +0.015 [-0.001, +0.031] (2661/2447) | -0.005 [-0.014, +0.003] (24052/5899) | -0.007 [-0.017, +0.004] (7703/4589) | 0.569 / 0.581 / 0.565 | 0.523 / 0.534 (20235) |  |
| football | offsides_1h_for | OVER | count | - | - | +0.016 [-0.056, +0.081] (164/93) | - | 0.673 / 0.792 / 0.665 | 0.520 / 0.534 (146) |  |
| football | offsides_1h_for | UNDER | count | - | - | -0.016 [-0.086, +0.049] (164/93) | -0.068 [-0.279, +0.140] (17/17) | 0.673 / 0.682 / 0.665 | 0.497 / 0.518 (147) |  |
| football | offsides_2h_for | OVER | count | - | - | +0.031 [-0.058, +0.122] (164/93) | - | 0.703 / 0.801 / 0.687 | 0.511 / 0.498 (145) |  |
| football | offsides_2h_for | UNDER | count | - | - | -0.031 [-0.121, +0.060] (164/93) | -0.192 [-0.409, +0.001] (22/21) | 0.703 / 0.692 / 0.687 | 0.522 / 0.481 (147) |  |
| football | offsides_for | OVER | count | +0.064 [+0.001, +0.116] (152/122) | +0.136 [+0.034, +0.215] (37/35) | +0.018 [-0.007, +0.044] (1549/511) | +0.056 [-0.004, +0.104] (194/147) | 0.605 / 0.681 / 0.612 | 0.554 / 0.592 (1461) | **1** |
| football | offsides_for | UNDER | count | +0.088 [+0.035, +0.137] (192/138) | +0.086 [+0.002, +0.166] (83/73) | -0.018 [-0.048, +0.005] (1549/511) | +0.028 [-0.015, +0.066] (334/204) | 0.605 / 0.620 / 0.611 | 0.562 / 0.591 (1459) | **1** |
| football | offsides_total | OVER | count | +0.033 [-0.020, +0.090] (196/196) | +0.042 [-0.038, +0.118] (105/105) | +0.004 [-0.028, +0.037] (1577/507) | +0.034 [-0.009, +0.076] (295/262) | 0.585 / 0.637 / 0.597 | 0.552 / 0.609 (1433) |  |
| football | offsides_total | UNDER | count | +0.040 [-0.008, +0.083] (250/232) | +0.038 [-0.023, +0.096] (152/137) | -0.004 [-0.033, +0.030] (1601/507) | +0.017 [-0.027, +0.057] (372/277) | 0.577 / 0.620 / 0.588 | 0.535 / 0.618 (1495) |  |
| football | penalties_1h_for | OVER | count | - | - | +0.000 [-0.032, +0.032] (264/187) | - | 0.246 / 0.261 / 0.241 | 0.447 / 0.698 (243) |  |
| football | penalties_1h_for | UNDER | count | -0.032 [-0.144, +0.062] (48/48) | -0.022 [-0.151, +0.076] (46/46) | -0.000 [-0.035, +0.030] (264/187) | -0.000 [-0.033, +0.033] (264/187) | - | 0.533 / 0.537 (29) |  |
| football | penalties_1h_total | OVER | count | - | - | +0.039 [-0.006, +0.082] (218/218) | - | 0.395 / 0.401 / 0.389 | 0.520 / 0.490 (209) |  |
| football | penalties_1h_total | UNDER | count | +0.014 [-0.040, +0.058] (191/191) | +0.014 [-0.038, +0.062] (191/191) | -0.039 [-0.085, +0.012] (218/218) | -0.039 [-0.089, +0.009] (218/218) | 0.389 / 0.382 / 0.380 | 0.559 / 0.490 (190) |  |
| football | penalties_for | OVER | count | - | - | +0.018 [-0.020, +0.053] (393/216) | - | 0.409 / 0.421 / 0.411 | 0.478 / 0.546 (374) |  |
| football | penalties_for | UNDER | count | +0.012 [-0.030, +0.051] (269/175) | +0.014 [-0.033, +0.057] (267/175) | -0.018 [-0.054, +0.014] (393/216) | -0.018 [-0.057, +0.017] (393/216) | 0.440 / 0.432 / 0.437 | 0.634 / 0.568 (284) |  |
| football | penalties_total | OVER | count | - | - | +0.012 [-0.011, +0.035] (1335/1233) | - | 0.544 / 0.558 / 0.548 | 0.493 / 0.529 (1268) |  |
| football | penalties_total | UNDER | count | +0.017 [-0.013, +0.045] (933/933) | +0.018 [-0.010, +0.046] (862/862) | -0.012 [-0.036, +0.011] (1335/1233) | -0.012 [-0.035, +0.014] (1186/1127) | 0.569 / 0.568 / 0.572 | 0.547 / 0.551 (1171) |  |
| football | player_assists_for | OVER | count | - | - | -0.064 [-0.071, -0.055] (5267/623) | - | - | 0.576 / 0.517 (5076) | **1** |
| football | player_fouls_drawn_for | OVER | count | -0.018 [-0.059, +0.015] (520/272) | +0.083 [-0.068, +0.206] (25/24) | +0.008 [+0.000, +0.016] (18199/367) | -0.054 [-0.077, -0.031] (1412/360) | - | 0.523 / 0.567 (16912) | **1** |
| football | player_fouls_for | OVER | count | +0.034 [-0.019, +0.084] (269/187) | -0.157 [-0.408, +0.095] (16/16) | -0.078 [-0.086, -0.070] (18433/368) | -0.099 [-0.114, -0.084] (4316/368) | - | 0.531 / 0.554 (17324) | **2** |
| football | player_headed_shots_for | OVER | count | - | - | -0.008 [-0.017, +0.001] (8044/575) | -0.029 [-0.300, +0.184] (17/17) | - | 0.479 / 0.557 (7734) |  |
| football | player_left_foot_shots_for | OVER | count | -0.015 [-0.097, +0.071] (92/84) | +0.130 [-0.119, +0.270] (8/8) | -0.006 [-0.016, +0.003] (10318/575) | -0.030 [-0.077, +0.018] (300/236) | - | 0.515 / 0.556 (9804) |  |
| football | player_offsides_for | OVER | count | - | - | -0.147 [-0.161, -0.134] (3225/504) | -0.282 [-0.346, -0.216] (204/167) | - | 0.528 / 0.542 (3070) | **2** |
| football | player_right_foot_shots_for | OVER | count | +0.013 [-0.032, +0.057] (389/262) | +0.000 [-0.294, +0.247] (8/8) | +0.013 [+0.003, +0.022] (14290/575) | +0.037 [+0.008, +0.064] (688/380) | - | 0.517 / 0.555 (13350) | **1** |
| football | player_shots_for | OVER | count | -0.001 [-0.034, +0.032] (657/383) | -0.095 [-0.198, -0.001] (97/90) | -0.010 [-0.016, -0.002] (32864/575) | -0.014 [-0.031, +0.002] (2447/562) | - | 0.533 / 0.571 (29888) |  |
| football | player_shots_on_target_for | OVER | count | - | - | -0.022 [-0.030, -0.015] (16137/577) | -0.063 [-0.121, -0.014] (260/196) | - | 0.514 / 0.547 (15553) | **1** |
| football | player_shots_outside_box_for | OVER | count | - | - | +0.004 [-0.003, +0.012] (13770/575) | -0.012 [-0.088, +0.060] (130/116) | - | 0.506 / 0.574 (13183) |  |
| football | player_sot_headed_for | OVER | count | - | - | -0.015 [-0.024, -0.006] (3362/572) | - | - | 0.453 / 0.566 (3245) |  |
| football | player_sot_left_foot_for | OVER | count | - | - | -0.004 [-0.014, +0.006] (5746/575) | -0.233 [-0.722, +0.287] (4/3) | - | 0.479 / 0.549 (5530) |  |
| football | player_sot_outside_box_for | OVER | count | - | - | +0.002 [-0.006, +0.011] (6068/575) | - | - | 0.480 / 0.554 (5848) |  |
| football | player_sot_right_foot_for | OVER | count | - | - | +0.020 [+0.010, +0.029] (7096/575) | - | - | 0.476 / 0.508 (6820) |  |
| football | player_tackles_for | OVER | count | -0.022 [-0.055, +0.013] (615/217) | -0.116 [-0.204, -0.036] (134/95) | -0.072 [-0.084, -0.060] (14165/241) | -0.108 [-0.125, -0.093] (3253/241) | - | 0.528 / 0.541 (12444) | **2** |
| football | red_cards_1h_total | OVER | count | - | - | -0.001 [-0.022, +0.021] (504/504) | - | 0.262 / 0.275 / 0.302 | 0.378 / 0.566 (484) |  |
| football | red_cards_1h_total | UNDER | count | - | - | -0.019 [-0.064, +0.024] (138/138) | -0.019 [-0.069, +0.022] (138/138) | - | - |  |
| football | red_cards_for | OVER | count | - | - | +0.003 [-0.011, +0.017] (1705/944) | - | 0.327 / 0.335 / 0.343 | 0.450 / 0.581 (1632) |  |
| football | red_cards_for | UNDER | count | +0.002 [-0.048, +0.048] (226/170) | +0.004 [-0.051, +0.054] (193/151) | -0.002 [-0.017, +0.013] (1567/904) | -0.002 [-0.020, +0.013] (1567/904) | 0.412 / 0.415 / 0.427 | 0.553 / 0.604 (226) |  |
| football | red_cards_total | OVER | count | - | - | +0.003 [-0.019, +0.025] (1094/1092) | - | 0.481 / 0.490 / 0.485 | 0.486 / 0.549 (1021) |  |
| football | red_cards_total | UNDER | count | +0.013 [-0.015, +0.036] (868/868) | +0.007 [-0.022, +0.035] (778/778) | -0.002 [-0.029, +0.021] (1049/1049) | +0.001 [-0.022, +0.022] (993/993) | 0.482 / 0.484 / 0.486 | 0.548 / 0.552 (925) |  |
| football | saves_1h_for | OVER | count | - | - | +0.039 [-0.011, +0.093] (371/211) | -0.041 [-0.437, +0.263] (7/7) | 0.688 / 0.792 / 0.676 | 0.519 / 0.503 (342) |  |
| football | saves_1h_for | UNDER | count | -0.202 [-0.703, +0.298] (2/2) | -0.202 [-0.703, +0.298] (2/2) | -0.039 [-0.091, +0.008] (371/211) | -0.225 [-0.389, -0.069] (37/37) | 0.688 / 0.702 / 0.676 | 0.497 / 0.523 (340) | **1** |
| football | saves_1h_total | OVER | count | +0.020 [-0.064, +0.107] (99/99) | -0.050 [-0.260, +0.154] (21/21) | +0.015 [-0.036, +0.072] (595/199) | +0.001 [-0.073, +0.080] (122/122) | 0.643 / 0.709 / 0.625 | 0.465 / 0.433 (541) |  |
| football | saves_1h_total | UNDER | count | -0.014 [-0.102, +0.078] (75/75) | +0.024 [-0.098, +0.121] (55/55) | -0.015 [-0.076, +0.040] (595/199) | -0.067 [-0.148, +0.010] (121/117) | 0.643 / 0.667 / 0.625 | 0.456 / 0.430 (549) |  |
| football | saves_for | OVER | count | +0.053 [+0.008, +0.092] (346/280) | +0.061 [-0.018, +0.128] (101/92) | +0.052 [+0.030, +0.075] (3091/525) | +0.034 [-0.000, +0.066] (485/362) | 0.646 / 0.666 / 0.633 | 0.534 / 0.532 (2848) | **2** |
| football | saves_for | UNDER | count | -0.026 [-0.071, +0.019] (365/283) | -0.059 [-0.134, +0.031] (109/99) | -0.052 [-0.074, -0.030] (3110/525) | -0.084 [-0.121, -0.047] (706/426) | 0.641 / 0.631 / 0.628 | 0.527 / 0.528 (2898) | **2** |
| football | saves_total | OVER | count | +0.025 [-0.028, +0.071] (270/244) | -0.030 [-0.123, +0.061] (103/88) | +0.045 [+0.008, +0.078] (2127/524) | -0.001 [-0.047, +0.048] (332/271) | 0.643 / 0.715 / 0.625 | 0.480 / 0.476 (1989) | **1** |
| football | saves_total | UNDER | count | -0.037 [-0.094, +0.016] (300/271) | -0.046 [-0.119, +0.024] (181/160) | -0.045 [-0.079, -0.008] (2127/524) | -0.068 [-0.118, -0.019] (410/325) | 0.640 / 0.654 / 0.623 | 0.526 / 0.488 (2014) | **2** |
| football | shots_1h_for | OVER | count | - | - | +0.028 [-0.011, +0.072] (489/277) | -0.026 [-0.405, +0.272] (7/7) | 0.692 / 0.785 / 0.691 | 0.519 / 0.542 (441) |  |
| football | shots_1h_for | UNDER | count | - | - | -0.028 [-0.063, +0.014] (489/277) | -0.128 [-0.433, +0.156] (13/13) | 0.692 / 0.695 / 0.691 | 0.554 / 0.555 (424) |  |
| football | shots_1h_total | OVER | count | - | - | +0.052 [+0.007, +0.096] (804/506) | +0.029 [-0.243, +0.264] (13/13) | 0.688 / 0.760 / 0.686 | 0.518 / 0.539 (729) | **1** |
| football | shots_1h_total | UNDER | count | - | - | -0.052 [-0.092, -0.006] (804/506) | -0.149 [-0.413, +0.068] (19/17) | 0.688 / 0.709 / 0.686 | 0.512 / 0.549 (732) | **1** |
| football | shots_2h_for | OVER | count | - | - | -0.014 [-0.086, +0.062] (190/108) | -0.504 [-0.769, -0.070] (8/8) | 0.726 / 0.764 / 0.699 | 0.494 / 0.508 (161) |  |
| football | shots_2h_for | UNDER | count | - | - | +0.014 [-0.050, +0.090] (190/108) | -0.131 [-0.727, +0.284] (5/5) | 0.726 / 0.734 / 0.699 | 0.476 / 0.498 (157) |  |
| football | shots_2h_total | OVER | count | - | - | +0.023 [-0.067, +0.123] (106/106) | - | 0.692 / 0.722 / 0.689 | 0.550 / 0.534 (101) |  |
| football | shots_2h_total | UNDER | count | - | - | -0.023 [-0.128, +0.068] (106/106) | -0.215 [-0.727, +0.296] (2/2) | 0.692 / 0.691 / 0.689 | 0.535 / 0.540 (103) |  |
| football | shots_for | OVER | count | +0.032 [-0.014, +0.078] (519/340) | +0.034 [-0.034, +0.112] (154/122) | +0.011 [-0.011, +0.033] (6020/580) | -0.016 [-0.060, +0.023] (807/379) | 0.647 / 0.671 / 0.637 | 0.517 / 0.549 (5709) |  |
| football | shots_for | UNDER | count | +0.046 [-0.001, +0.089] (479/309) | -0.020 [-0.109, +0.060] (138/106) | -0.011 [-0.034, +0.015] (6020/580) | -0.023 [-0.063, +0.019] (825/377) | 0.647 / 0.646 / 0.636 | 0.526 / 0.549 (5721) |  |
| football | shots_on_target_1h_for | OVER | count | - | - | -0.003 [-0.048, +0.038] (533/302) | -0.080 [-0.303, +0.131] (15/15) | 0.686 / 0.785 / 0.680 | 0.511 / 0.536 (491) |  |
| football | shots_on_target_1h_for | UNDER | count | - | - | +0.003 [-0.034, +0.042] (533/302) | -0.117 [-0.325, +0.082] (21/21) | 0.686 / 0.691 / 0.680 | 0.512 / 0.524 (490) |  |
| football | shots_on_target_1h_total | OVER | count | -0.037 [-0.209, +0.137] (29/29) | -0.034 [-0.299, +0.195] (13/13) | +0.038 [-0.002, +0.084] (829/529) | -0.031 [-0.162, +0.102] (46/45) | 0.672 / 0.765 / 0.659 | 0.496 / 0.497 (783) |  |
| football | shots_on_target_1h_total | UNDER | count | -0.097 [-0.262, +0.066] (35/35) | -0.161 [-0.322, +0.025] (30/30) | -0.038 [-0.078, +0.004] (829/529) | -0.088 [-0.184, +0.017] (92/86) | 0.672 / 0.710 / 0.659 | 0.504 / 0.514 (759) |  |
| football | shots_on_target_2h_for | OVER | count | - | - | +0.018 [-0.044, +0.083] (234/133) | -0.314 [-0.712, +0.268] (5/5) | 0.690 / 0.798 / 0.683 | 0.527 / 0.555 (226) |  |
| football | shots_on_target_2h_for | UNDER | count | - | - | -0.018 [-0.076, +0.044] (234/133) | +0.010 [-0.362, +0.270] (8/8) | 0.690 / 0.707 / 0.683 | 0.488 / 0.542 (226) |  |
| football | shots_on_target_2h_total | OVER | count | - | - | +0.047 [-0.051, +0.140] (131/131) | - | 0.702 / 0.811 / 0.682 | 0.523 / 0.466 (125) |  |
| football | shots_on_target_2h_total | UNDER | count | - | - | -0.047 [-0.145, +0.048] (131/131) | -0.228 [-0.712, +0.245] (6/6) | 0.702 / 0.714 / 0.682 | 0.381 / 0.473 (125) |  |
| football | shots_on_target_for | OVER | count | +0.024 [-0.002, +0.051] (707/425) | +0.032 [-0.022, +0.079] (242/194) | +0.006 [-0.012, +0.025] (5578/584) | +0.016 [-0.008, +0.039] (1391/476) | 0.575 / 0.609 / 0.567 | 0.531 / 0.547 (4829) |  |
| football | shots_on_target_for | UNDER | count | +0.031 [+0.001, +0.060] (884/422) | +0.031 [-0.029, +0.089] (218/169) | -0.008 [-0.025, +0.012] (5696/584) | -0.012 [-0.033, +0.014] (1735/477) | 0.568 / 0.573 / 0.557 | 0.538 / 0.543 (4906) | **1** |
| football | shots_on_target_total | OVER | count | +0.042 [+0.006, +0.079] (664/452) | +0.006 [-0.043, +0.054] (387/257) | +0.014 [-0.013, +0.038] (4355/581) | +0.030 [+0.004, +0.054] (1209/496) | 0.570 / 0.603 / 0.561 | 0.526 / 0.522 (3720) | **1** |
| football | shots_on_target_total | UNDER | count | +0.022 [-0.023, +0.055] (782/454) | +0.013 [-0.037, +0.056] (490/285) | -0.018 [-0.041, +0.007] (4398/581) | +0.007 [-0.023, +0.037] (1253/487) | 0.555 / 0.581 / 0.545 | 0.521 / 0.535 (3869) |  |
| football | shots_total | OVER | count | +0.050 [+0.009, +0.091] (577/339) | +0.041 [-0.025, +0.091] (367/216) | +0.015 [-0.017, +0.048] (4410/577) | +0.017 [-0.027, +0.059] (747/372) | 0.642 / 0.655 / 0.639 | 0.532 / 0.543 (4183) | **1** |
| football | shots_total | UNDER | count | -0.021 [-0.083, +0.038] (325/239) | -0.058 [-0.144, +0.019] (225/150) | -0.015 [-0.045, +0.021] (4410/577) | -0.032 [-0.087, +0.019] (486/284) | 0.642 / 0.651 / 0.640 | 0.521 / 0.545 (4179) |  |
| football | tackles_for | OVER | count | - | - | +0.064 [+0.015, +0.114] (436/240) | -0.209 [-0.701, +0.282] (2/2) | 0.730 / 0.780 / 0.691 | 0.490 / 0.468 (420) | **1** |
| football | tackles_for | UNDER | count | - | - | -0.064 [-0.117, -0.018] (436/240) | -0.524 [-0.734, -0.307] (14/14) | 0.730 / 0.709 / 0.691 | 0.506 / 0.468 (420) | **1** |
| football | tackles_total | OVER | count | - | - | +0.094 [+0.036, +0.157] (238/238) | - | 0.703 / 0.764 / 0.695 | 0.506 / 0.547 (227) | **1** |
| football | tackles_total | UNDER | count | - | - | -0.094 [-0.161, -0.032] (238/238) | - | 0.703 / 0.688 / 0.695 | 0.477 / 0.547 (227) | **1** |
| football | throw_ins_1h_for | OVER | count | - | - | -0.052 [-0.141, +0.046] (112/67) | +0.078 [-0.370, +0.283] (5/5) | 0.724 / 0.731 / 0.696 | 0.480 / 0.435 (88) |  |
| football | throw_ins_1h_for | UNDER | count | - | - | +0.052 [-0.053, +0.154] (112/67) | +0.273 [+0.273, +0.273] (1/1) | 0.724 / 0.762 / 0.696 | 0.479 / 0.441 (91) |  |
| football | throw_ins_2h_for | OVER | count | - | - | -0.079 [-0.171, +0.021] (112/67) | -0.408 [-0.799, +0.287] (3/3) | 0.762 / 0.737 / 0.701 | 0.406 / 0.316 (77) |  |
| football | throw_ins_2h_for | UNDER | count | - | - | +0.079 [-0.012, +0.170] (112/67) | -0.748 [-0.748, -0.748] (1/1) | 0.762 / 0.774 / 0.701 | 0.475 / 0.320 (81) |  |
| football | throw_ins_for | OVER | count | - | - | -0.068 [-0.115, -0.020] (439/241) | -0.214 [-0.496, +0.016] (15/15) | 0.705 / 0.681 / 0.686 | 0.532 / 0.531 (417) | **1** |
| football | throw_ins_for | UNDER | count | - | - | +0.068 [+0.022, +0.109] (439/241) | -0.073 [-0.385, +0.234] (9/9) | 0.708 / 0.725 / 0.686 | 0.512 / 0.526 (416) | **1** |
| football | throw_ins_total | OVER | count | - | - | -0.022 [-0.093, +0.051] (320/240) | -0.043 [-0.703, +0.300] (3/3) | 0.707 / 0.695 / 0.692 | 0.484 / 0.493 (308) |  |
| football | throw_ins_total | UNDER | count | - | - | +0.022 [-0.038, +0.092] (320/240) | -0.231 [-0.747, +0.284] (2/2) | 0.707 / 0.703 / 0.692 | 0.499 / 0.484 (308) |  |
| football | both_over_cards_points | OVER | joint | +0.066 [+0.024, +0.111] (252/252) | +0.055 [+0.005, +0.110] (173/173) | +0.040 [+0.015, +0.060] (1815/987) | +0.077 [+0.039, +0.109] (368/368) | 0.590 / 0.624 / 0.577 | 0.533 / 0.523 (1655) | **3** |
| football | both_over_cards_points | UNDER | joint | +0.007 [-0.054, +0.060] (190/190) | -0.010 [-0.072, +0.046] (159/159) | -0.041 [-0.066, -0.018] (1806/987) | -0.032 [-0.072, +0.006] (460/424) | 0.600 / 0.621 / 0.587 | 0.515 / 0.528 (1574) | **1** |
| football | both_over_corners | OVER | joint | +0.008 [-0.025, +0.039] (560/550) | -0.003 [-0.043, +0.041] (411/401) | +0.006 [-0.010, +0.023] (6494/1276) | +0.003 [-0.018, +0.021] (1636/1125) | - | 0.515 / 0.554 (4907) |  |
| football | both_over_fouls | OVER | joint | +0.018 [-0.057, +0.086] (128/123) | -0.026 [-0.134, +0.073] (74/70) | +0.071 [+0.026, +0.112] (1069/364) | -0.004 [-0.071, +0.055] (204/156) | - | 0.481 / 0.508 (957) | **1** |
| football | both_over_goal_kicks | OVER | joint | -0.073 [-0.233, +0.088] (36/35) | -0.165 [-0.379, +0.036] (24/23) | +0.002 [-0.071, +0.083] (359/109) | -0.165 [-0.330, -0.018] (39/32) | - | 0.502 / 0.492 (329) | **1** |
| football | both_over_goals | OVER | joint | +0.118 [-0.072, +0.284] (18/18) | +0.097 [-0.096, +0.282] (16/16) | +0.040 [+0.029, +0.052] (7531/5866) | -0.016 [-0.097, +0.062] (122/122) | 0.638 / 0.727 / 0.628 | 0.507 / 0.525 (6942) | **1** |
| football | both_over_goals | UNDER | joint | +0.024 [+0.003, +0.046] (1196/1196) | +0.020 [-0.004, +0.045] (1012/1012) | -0.040 [-0.052, -0.029] (7530/5866) | -0.020 [-0.038, -0.001] (1793/1792) | 0.648 / 0.643 / 0.638 | 0.512 / 0.523 (6681) | **1** |
| football | both_over_goals_1h | OVER | joint | - | - | +0.008 [-0.006, +0.022] (3095/3095) | - | 0.532 / 0.511 / 0.501 | 0.478 / 0.515 (2905) |  |
| football | both_over_goals_1h | UNDER | joint | +0.016 [+0.001, +0.032] (2605/2605) | +0.005 [-0.014, +0.023] (2040/2040) | -0.008 [-0.022, +0.006] (3095/3095) | -0.034 [-0.049, -0.019] (2627/2627) | 0.541 / 0.513 / 0.509 | 0.534 / 0.509 (2672) | **1** |
| football | both_over_goals_2h | OVER | joint | - | - | +0.006 [-0.009, +0.020] (3253/3253) | -0.241 [-0.773, +0.290] (2/2) | 0.609 / 0.586 / 0.583 | 0.487 / 0.519 (3018) |  |
| football | both_over_goals_2h | UNDER | joint | +0.029 [+0.006, +0.050] (1595/1595) | +0.018 [-0.007, +0.044] (1203/1203) | -0.006 [-0.021, +0.010] (3253/3253) | -0.056 [-0.073, -0.039] (2071/2071) | 0.613 / 0.590 / 0.585 | 0.525 / 0.523 (2916) | **1** |
| football | both_over_offsides | OVER | joint | - | - | +0.005 [-0.026, +0.035] (1050/476) | -0.049 [-0.145, +0.049] (74/74) | - | 0.490 / 0.493 (973) |  |
| football | both_over_saves | OVER | joint | -0.086 [-0.195, +0.020] (67/66) | -0.047 [-0.158, +0.061] (49/49) | +0.030 [+0.003, +0.056] (2069/522) | +0.022 [-0.010, +0.052] (524/448) | - | 0.469 / 0.540 (1592) | **1** |
| football | both_over_saves_1h | OVER | joint | - | - | +0.021 [-0.036, +0.075] (388/199) | +0.050 [-0.230, +0.278] (9/9) | - | 0.411 / 0.420 (318) |  |
| football | both_over_shots | OVER | joint | -0.782 [-0.785, -0.779] (2/2) | -0.779 [-0.779, -0.779] (1/1) | -0.002 [-0.043, +0.038] (2136/550) | -0.162 [-0.207, -0.112] (699/334) | - | 0.467 / 0.448 (2050) | **1** |
| football | both_over_shots_on_target | OVER | joint | +0.073 [+0.024, +0.119] (214/214) | +0.056 [-0.006, +0.113] (142/142) | +0.018 [-0.008, +0.045] (2045/581) | +0.038 [-0.002, +0.080] (436/405) | - | 0.533 / 0.540 (1779) | **1** |
| football | both_over_tackles | OVER | joint | - | - | +0.040 [-0.072, +0.143] (282/69) | -0.020 [-0.192, +0.159] (24/16) | - | 0.425 / 0.461 (248) |  |
| football | both_over_throw_ins | OVER | joint | - | - | -0.085 [-0.166, +0.013] (334/109) | -0.284 [-0.470, -0.116] (52/39) | - | 0.466 / 0.482 (256) | **1** |
| football | handicap_cards_points | OVER | joint | -0.047 [-0.115, +0.035] (133/121) | -0.034 [-0.112, +0.050] (112/105) | -0.001 [-0.016, +0.013] (1134/215) | -0.051 [-0.114, +0.015] (198/180) | 0.626 / 0.674 / 0.626 | 0.527 / 0.565 (1059) |  |
| football | handicap_cards_points_1h | OVER | joint | - | - | +0.004 [-0.012, +0.020] (391/215) | +0.045 [-0.099, +0.169] (38/38) | - | 0.520 / 0.568 (350) |  |
| football | handicap_cards_points_2h | OVER | joint | - | - | +0.006 [-0.008, +0.022] (391/215) | - | - | 0.500 / 0.564 (369) |  |
| football | handicap_corners | OVER | joint | - | - | -0.002 [-0.012, +0.005] (2710/1013) | -0.214 [-0.327, -0.100] (103/84) | 0.711 / 0.714 / 0.689 | 0.496 / 0.500 (2453) | **1** |
| football | handicap_corners_1h | OVER | joint | - | - | -0.003 [-0.025, +0.018] (351/201) | -0.257 [-0.378, -0.142] (61/61) | 0.802 / 0.701 / 0.692 | 0.465 / 0.454 (311) | **1** |
| football | handicap_corners_2h | OVER | joint | - | - | +0.005 [-0.020, +0.030] (351/201) | -0.284 [-0.417, -0.149] (56/56) | 0.768 / 0.705 / 0.688 | 0.455 / 0.461 (314) | **1** |
| football | handicap_shots | OVER | joint | - | - | -0.048 [-0.099, -0.002] (104/62) | -0.294 [-0.476, -0.115] (32/32) | 0.799 / 0.703 / 0.694 | 0.475 / 0.535 (54) | **2** |
| football | handicap_shots_1h | OVER | joint | - | - | -0.033 [-0.081, +0.013] (101/61) | -0.281 [-0.455, -0.105] (32/32) | 0.876 / 0.715 / 0.696 | 0.484 / 0.448 (70) | **1** |
| football | handicap_shots_2h | OVER | joint | - | - | -0.032 [-0.080, +0.010] (106/63) | -0.405 [-0.595, -0.238] (27/27) | 0.873 / 0.715 / 0.700 | 0.450 / 0.418 (76) |  |
| football | handicap_shots_on_target | OVER | joint | - | - | -0.008 [-0.055, +0.031] (111/66) | -0.223 [-0.742, +0.285] (4/4) | 0.751 / 0.745 / 0.701 | 0.463 / 0.454 (94) |  |
| football | most_cards_points | OVER | joint | - | - | +0.000 [-0.000, +0.000] (3105/1035) | +0.284 [+0.283, +0.286] (2/2) | 0.600 / 0.616 / 0.601 | 0.517 / 0.568 (2981) |  |
| football | most_cards_points_1h | OVER | joint | - | - | +0.000 [-0.000, +0.000] (648/216) | - | - | 0.496 / 0.585 (617) |  |
| football | most_cards_points_2h | OVER | joint | - | - | +0.000 [-0.000, +0.000] (648/216) | - | - | 0.494 / 0.556 (620) |  |
| football | most_corners | OVER | joint | +0.068 [-0.025, +0.148] (68/68) | -0.068 [-0.305, +0.144] (18/18) | -0.002 [-0.006, +0.002] (3908/1423) | -0.065 [-0.115, -0.014] (283/283) | 0.523 / 0.544 / 0.510 | 0.485 / 0.530 (3283) | **1** |
| football | most_corners_1h | OVER | joint | - | - | +0.000 [-0.000, +0.000] (2832/944) | -0.057 [-0.191, +0.062] (51/51) | 0.593 / 0.614 / 0.553 | 0.497 / 0.508 (2629) |  |
| football | most_corners_2h | OVER | joint | - | - | +0.000 [-0.000, +0.000] (810/270) | -0.139 [-0.362, +0.089] (16/16) | 0.607 / 0.623 / 0.573 | 0.486 / 0.520 (757) |  |
| football | most_shots | OVER | joint | +0.172 [-0.107, +0.289] (9/9) | -0.225 [-0.707, +0.258] (2/2) | -0.013 [-0.023, -0.005] (1202/545) | -0.039 [-0.137, +0.051] (92/92) | 0.552 / 0.541 / 0.472 | 0.479 / 0.508 (1084) |  |
| football | most_shots_1h | OVER | joint | - | - | +0.001 [+0.000, +0.002] (190/65) | -0.005 [-0.286, +0.230] (10/10) | 0.527 / 0.581 / 0.432 | 0.557 / 0.594 (68) |  |
| football | most_shots_2h | OVER | joint | - | - | +0.001 [+0.000, +0.002] (191/65) | -0.310 [-0.730, +0.058] (9/9) | 0.558 / 0.599 / 0.465 | 0.410 / 0.372 (67) |  |
| football | most_shots_on_target | OVER | joint | +0.012 [-0.110, +0.118] (50/50) | +0.031 [-0.117, +0.184] (28/28) | -0.003 [-0.009, +0.003] (1561/572) | -0.049 [-0.117, +0.023] (144/144) | 0.504 / 0.531 / 0.499 | 0.479 / 0.563 (1438) |  |
| football | btts_any_half | OVER | result | - | - | -0.006 [-0.026, +0.019] (1698/1698) | -0.159 [-0.517, +0.259] (7/7) | 0.683 / 0.679 / 0.674 | 0.521 / 0.517 (1595) |  |
| football | btts_any_half | UNDER | result | - | +0.004 [-0.096, +0.095] (106/106) | +0.006 [-0.017, +0.029] (1698/1698) | -0.045 [-0.124, +0.033] (120/120) | 0.683 / 0.680 / 0.675 | 0.516 / 0.512 (1593) |  |
| football | btts_halves | OVER | result | - | +0.010 [-0.091, +0.103] (105/105) | -0.001 [-0.003, +0.000] (6231/1698) | -0.045 [-0.128, +0.041] (120/120) | - | 0.523 / 0.549 (5873) |  |
| football | btts_or_over | OVER | result | +0.019 [-0.012, +0.048] (833/785) | +0.012 [-0.021, +0.042] (700/661) | +0.044 [+0.031, +0.056] (7502/5804) | -0.003 [-0.028, +0.021] (1402/1276) | 0.648 / 0.640 / 0.636 | 0.525 / 0.530 (6918) | **1** |
| football | dc_and_over | OVER | result | +0.014 [-0.050, +0.074] (206/195) | +0.022 [-0.057, +0.085] (142/135) | -0.008 [-0.019, +0.003] (15425/3338) | -0.032 [-0.084, +0.016] (390/351) | - | 0.498 / 0.513 (14442) |  |
| football | dc_and_under | OVER | result | +0.063 [+0.032, +0.096] (675/545) | +0.033 [-0.030, +0.090] (199/176) | +0.007 [-0.005, +0.018] (16445/3338) | +0.015 [-0.016, +0.049] (1044/730) | - | 0.501 / 0.515 (15321) | **1** |
| football | double_chance | OVER | result | +0.009 [-0.000, +0.017] (6679/4832) | -0.002 [-0.014, +0.007] (5130/4040) | -0.002 [-0.002, -0.001] (17471/5933) | -0.005 [-0.013, +0.002] (9039/5713) | 0.606 / 0.603 / 0.591 | 0.530 / 0.527 (15011) |  |
| football | draw_no_bet | OVER | result | +0.028 [-0.006, +0.060] (540/540) | -0.005 [-0.046, +0.031] (398/398) | +0.011 [-0.004, +0.026] (4298/4298) | +0.022 [-0.002, +0.047] (1046/1046) | 0.635 / 0.633 / 0.603 | 0.524 / 0.527 (3678) |  |
| football | draw_no_bet | UNDER | result | +0.090 [-0.001, +0.176] (72/72) | +0.083 [-0.099, +0.241] (20/20) | -0.015 [-0.030, -0.002] (4358/4358) | -0.030 [-0.074, +0.009] (386/386) | 0.615 / 0.635 / 0.581 | 0.483 / 0.523 (3825) |  |
| football | first_goal | OVER | result | +0.061 [-0.008, +0.137] (120/120) | +0.062 [-0.032, +0.150] (86/86) | +0.001 [+0.000, +0.002] (9266/3324) | -0.020 [-0.079, +0.035] (240/240) | - | 0.491 / 0.510 (8664) |  |
| football | first_goal_1h | OVER | result | - | - | +0.000 [+0.000, +0.000] (5094/1698) | -0.162 [-0.416, +0.064] (16/16) | - | 0.516 / 0.508 (4781) |  |
| football | half_goals_combo | OVER | result | +0.030 [-0.013, +0.081] (294/290) | +0.007 [-0.018, +0.032] (1436/1175) | -0.000 [-0.001, +0.000] (56391/1698) | -0.074 [-0.112, -0.042] (810/754) | - | 0.534 / 0.537 (53168) | **1** |
| football | higher_scoring_half | OVER | result | - | - | +0.000 [+0.000, +0.000] (9801/3267) | - | - | 0.500 / 0.526 (9176) |  |
| football | htft | OVER | result | - | - | -0.003 [-0.005, -0.001] (30735/5749) | -0.025 [-0.209, +0.157] (23/23) | - | 0.539 / 0.544 (28216) |  |
| football | result_1h | OVER | result | - | - | +0.000 [+0.000, +0.000] (9959/3321) | -0.142 [-0.393, +0.074] (17/17) | - | 0.524 / 0.506 (9308) |  |
| football | result_1x2 | OVER | result | +0.016 [-0.080, +0.099] (107/107) | -0.029 [-0.157, +0.074] (62/62) | -0.003 [-0.009, +0.002] (11833/5933) | +0.007 [-0.036, +0.049] (377/377) | 0.614 / 0.637 / 0.592 | 0.511 / 0.525 (10739) |  |
| football | result_2h | OVER | result | - | - | -0.000 [-0.000, +0.000] (9961/3323) | -0.298 [-0.441, -0.149] (44/44) | - | 0.514 / 0.528 (9290) | **1** |
| football | result_handicap | OVER | result | +0.034 [+0.020, +0.046] (2682/2216) | +0.020 [+0.003, +0.035] (2090/1832) | +0.001 [-0.010, +0.012] (7002/3286) | -0.007 [-0.017, +0.004] (5509/2867) | 0.559 / 0.548 / 0.529 | 0.541 / 0.516 (4873) | **1** |
| football | result_or_btts | OVER | result | +0.012 [-0.014, +0.038] (1007/788) | -0.002 [-0.033, +0.028] (723/595) | +0.032 [+0.017, +0.050] (3743/1250) | -0.001 [-0.023, +0.020] (1487/1105) | 0.613 / 0.607 / 0.599 | 0.515 / 0.503 (3268) | **1** |
| football | result_or_clean_sheet | OVER | result | +0.067 [+0.027, +0.103] (352/322) | +0.042 [-0.010, +0.091] (229/208) | -0.032 [-0.052, -0.014] (3750/1250) | -0.045 [-0.073, -0.014] (1162/784) | 0.656 / 0.650 / 0.645 | 0.521 / 0.519 (3530) | **3** |
| football | result_or_over | OVER | result | +0.016 [+0.008, +0.025] (14058/4935) | +0.006 [-0.003, +0.016] (10953/4191) | +0.010 [+0.004, +0.016] (66228/5804) | +0.013 [+0.005, +0.020] (27344/5533) | 0.618 / 0.613 / 0.607 | 0.527 / 0.521 (51621) |  |
| football | result_or_under | OVER | result | +0.023 [+0.015, +0.032] (15501/5011) | +0.008 [-0.002, +0.019] (10499/4382) | -0.010 [-0.016, -0.004] (65512/5804) | -0.009 [-0.017, -0.002] (31640/5726) | 0.612 / 0.608 / 0.596 | 0.525 / 0.523 (51336) |  |
| football | team_scores_both_halves | OVER | result | +0.278 [+0.278, +0.278] (1/1) | - | -0.009 [-0.019, +0.001] (6506/3267) | -0.201 [-0.431, +0.048] (17/17) | 0.552 / 0.557 / 0.533 | 0.503 / 0.514 (6082) |  |
| football | team_scores_both_halves | UNDER | result | +0.032 [+0.016, +0.049] (2677/2164) | +0.013 [-0.004, +0.028] (2664/2055) | +0.009 [-0.002, +0.020] (6502/3267) | -0.003 [-0.014, +0.008] (4254/3029) | 0.579 / 0.570 / 0.560 | 0.525 / 0.505 (5526) | **1** |
| hockey | period_team_total#p1 | OVER | count | -0.230 [-0.550, +0.099] (10/10) | -0.727 [-0.727, -0.727] (2/2) | +0.008 [-0.010, +0.027] (2921/751) | -0.013 [-0.136, +0.100] (58/58) | 0.585 / 0.707 / 0.586 | 0.524 / 0.551 (2908) |  |
| hockey | period_team_total#p1 | UNDER | count | +0.024 [+0.003, +0.045] (1298/698) | +0.006 [-0.017, +0.028] (1038/662) | -0.008 [-0.027, +0.011] (2922/751) | +0.005 [-0.018, +0.027] (1309/703) | 0.585 / 0.591 / 0.586 | 0.531 / 0.547 (2906) |  |
| hockey | period_team_total#p2 | OVER | count | +0.022 [-0.353, +0.273] (8/8) | +0.022 [-0.353, +0.273] (8/8) | -0.009 [-0.047, +0.038] (570/131) | -0.063 [-0.177, +0.058] (63/59) | 0.607 / 0.648 / 0.606 | 0.511 / 0.524 (554) |  |
| hockey | period_team_total#p2 | UNDER | count | -0.016 [-0.075, +0.041] (181/114) | +0.007 [-0.063, +0.073] (130/100) | +0.009 [-0.037, +0.054] (570/131) | -0.028 [-0.089, +0.031] (184/117) | 0.607 / 0.612 / 0.606 | 0.534 / 0.539 (547) |  |
| hockey | period_team_total#p3 | OVER | count | +0.098 [-0.061, +0.227] (23/23) | +0.090 [-0.082, +0.237] (22/22) | -0.023 [-0.069, +0.021] (625/131) | -0.030 [-0.118, +0.060] (102/88) | 0.578 / 0.610 / 0.580 | 0.530 / 0.544 (618) |  |
| hockey | period_team_total#p3 | UNDER | count | +0.062 [+0.006, +0.108] (186/121) | +0.058 [+0.002, +0.115] (137/105) | +0.023 [-0.021, +0.071] (625/131) | +0.039 [-0.017, +0.089] (188/122) | 0.578 / 0.587 / 0.580 | 0.542 / 0.545 (611) | **1** |
| hockey | period_total#p1 | OVER | count | +0.039 [+0.013, +0.060] (902/902) | +0.030 [+0.007, +0.056] (724/724) | +0.019 [+0.003, +0.039] (3445/1552) | +0.021 [-0.005, +0.044] (938/938) | 0.578 / 0.702 / 0.581 | 0.515 / 0.547 (3445) | **1** |
| hockey | period_total#p1 | UNDER | count | +0.017 [-0.013, +0.046] (836/836) | +0.007 [-0.025, +0.037] (721/721) | -0.019 [-0.038, +0.001] (3445/1552) | +0.009 [-0.017, +0.034] (823/823) | 0.578 / 0.600 / 0.581 | 0.524 / 0.548 (3414) |  |
| hockey | period_total#p2 | OVER | count | +0.036 [-0.022, +0.084] (109/109) | +0.036 [-0.018, +0.092] (109/109) | -0.005 [-0.060, +0.053] (385/131) | +0.005 [-0.053, +0.059] (121/119) | 0.540 / 0.608 / 0.543 | 0.472 / 0.516 (338) |  |
| hockey | period_total#p2 | UNDER | count | +0.237 [+0.222, +0.250] (15/15) | +0.227 [+0.222, +0.238] (12/12) | +0.005 [-0.051, +0.061] (385/131) | +0.162 [+0.031, +0.257] (22/22) | 0.540 / 0.578 / 0.543 | 0.450 / 0.568 (352) |  |
| hockey | period_total#p3 | OVER | count | +0.017 [-0.290, +0.204] (6/6) | +0.017 [-0.290, +0.215] (6/6) | -0.045 [-0.102, +0.022] (382/131) | +0.006 [-0.110, +0.117] (51/51) | 0.582 / 0.614 / 0.588 | 0.527 / 0.618 (364) |  |
| hockey | period_total#p3 | UNDER | count | +0.074 [-0.005, +0.135] (114/114) | +0.062 [-0.024, +0.135] (88/88) | +0.045 [-0.025, +0.103] (382/131) | +0.061 [-0.009, +0.119] (113/113) | 0.582 / 0.640 / 0.588 | 0.503 / 0.598 (368) |  |
| hockey | team_total | OVER | count | +0.037 [+0.016, +0.056] (988/511) | +0.016 [-0.021, +0.054] (476/397) | -0.018 [-0.034, -0.001] (6114/1409) | -0.027 [-0.049, -0.006] (1420/664) | 0.587 / 0.665 / 0.581 | 0.519 / 0.548 (6091) | **1** |
| hockey | team_total | UNDER | count | +0.046 [+0.019, +0.073] (926/434) | +0.020 [-0.020, +0.053] (458/355) | +0.018 [+0.004, +0.032] (6114/1409) | +0.011 [-0.016, +0.035] (1140/556) | 0.587 / 0.623 / 0.581 | 0.525 / 0.552 (6114) | **1** |
| hockey | total | OVER | count | +0.031 [-0.003, +0.064] (723/604) | +0.021 [-0.010, +0.055] (632/543) | -0.018 [-0.039, +0.001] (4743/1423) | -0.021 [-0.046, +0.008] (930/759) | 0.634 / 0.707 / 0.631 | 0.518 / 0.535 (4743) |  |
| hockey | total | UNDER | count | +0.021 [-0.024, +0.064] (432/380) | +0.004 [-0.044, +0.053] (340/306) | +0.018 [-0.001, +0.042] (4746/1423) | -0.013 [-0.054, +0.030] (520/458) | 0.634 / 0.680 / 0.631 | 0.523 / 0.542 (4725) |  |
| hockey | double_chance | SIDE | result | +0.024 [+0.009, +0.040] (2029/1594) | +0.013 [-0.013, +0.035] (1086/999) | -0.000 [-0.000, -0.000] (4774/1597) | -0.024 [-0.040, -0.009] (2377/1594) | 0.596 / 0.597 / 0.835 | 0.514 / 0.535 (4774) |  |
| hockey | handicap | SIDE | result | +0.019 [-0.017, +0.057] (489/304) | -0.013 [-0.062, +0.037] (312/265) | -0.000 [-0.000, -0.000] (4674/620) | -0.034 [-0.063, -0.005] (868/466) | 0.628 / 0.677 / 0.620 | 0.518 / 0.541 (4674) | **1** |
| hockey | period_1x2#p1 | SIDE | result | - | - | +0.000 [-0.000, +0.001] (4659/1554) | - | 0.627 / 0.632 / 0.622 | 0.506 / 0.519 (4643) |  |
| hockey | period_1x2#p2 | SIDE | result | - | - | +0.000 [-0.000, +0.000] (393/131) | - | 0.622 / 0.634 / 0.623 | 0.537 / 0.533 (384) |  |
| hockey | period_1x2#p3 | SIDE | result | - | - | -0.000 [-0.000, +0.000] (393/131) | - | 0.627 / 0.639 / 0.626 | 0.508 / 0.532 (374) |  |
| hockey | period_dnb#p1 | SIDE | result | +0.052 [-0.034, +0.134] (87/87) | +0.052 [-0.060, +0.151] (61/61) | +0.002 [-0.000, +0.005] (2044/1035) | +0.005 [-0.070, +0.071] (133/133) | 0.667 / 0.669 / 0.655 | 0.513 / 0.521 (2038) |  |
| hockey | period_dnb#p2 | SIDE | result | - | - | -0.000 [-0.000, +0.000] (184/92) | -0.089 [-0.506, +0.284] (8/8) | 0.666 / 0.677 / 0.662 | 0.550 / 0.542 (168) |  |
| hockey | period_dnb#p3 | SIDE | result | -0.714 [-0.714, -0.714] (1/1) | -0.714 [-0.714, -0.714] (1/1) | +0.000 [-0.000, +0.000] (194/97) | -0.072 [-0.534, +0.270] (6/6) | 0.683 / 0.687 / 0.680 | 0.564 / 0.558 (175) |  |
| hockey | period_double_chance#p1 | SIDE | result | +0.006 [-0.032, +0.044] (460/460) | -0.015 [-0.073, +0.034] (252/252) | +0.001 [-0.001, +0.002] (4226/1420) | -0.013 [-0.035, +0.009] (1325/1128) | 0.627 / 0.628 / 0.859 | 0.503 / 0.525 (4215) |  |
| hockey | period_handicap#p1 | SIDE | result | +0.011 [-0.020, +0.041] (568/354) | +0.001 [-0.029, +0.042] (432/308) | +0.000 [-0.000, +0.000] (2174/371) | -0.002 [-0.030, +0.030] (611/357) | 0.560 / 0.593 / 0.558 | 0.523 / 0.541 (2174) |  |
| hockey | period_handicap#p2 | SIDE | result | -0.019 [-0.076, +0.038] (164/125) | -0.013 [-0.079, +0.050] (137/117) | +0.000 [-0.000, +0.000] (774/131) | -0.030 [-0.082, +0.030] (183/127) | 0.599 / 0.643 / 0.598 | 0.495 / 0.529 (774) |  |
| hockey | period_handicap#p3 | SIDE | result | +0.013 [-0.054, +0.073] (151/122) | +0.020 [-0.053, +0.089] (126/113) | -0.000 [-0.000, -0.000] (770/131) | +0.011 [-0.045, +0.067] (171/126) | 0.603 / 0.655 / 0.605 | 0.554 / 0.579 (768) |  |
| hockey | result_1x2 | SIDE | result | +0.160 [+0.003, +0.261] (21/21) | +0.057 [-0.227, +0.267] (10/10) | +0.000 [-0.001, +0.001] (4924/1652) | -0.086 [-0.154, -0.021] (159/159) | 0.587 / 0.598 / 0.578 | 0.514 / 0.533 (4909) | **1** |
| hockey | winner | SIDE | result | +0.021 [-0.070, +0.096] (119/119) | -0.112 [-0.253, +0.036] (46/46) | +0.000 [-0.001, +0.002] (3048/1535) | -0.049 [-0.089, -0.001] (370/370) | 0.653 / 0.660 / 0.640 | 0.512 / 0.538 (3042) | **1** |
| tennis | games_set1_total | OVER | count | +0.016 [-0.007, +0.039] (1017/1009) | +0.021 [-0.025, +0.064] (312/310) | +0.001 [-0.013, +0.016] (8831/1576) | +0.004 [-0.012, +0.020] (2748/1573) | 0.530 / 0.554 / 0.530 | 0.529 / 0.542 (5346) |  |
| tennis | games_set1_total | UNDER | count | +0.015 [-0.009, +0.036] (1565/1093) | +0.028 [-0.013, +0.061] (541/401) | -0.002 [-0.016, +0.014] (8833/1576) | +0.000 [-0.016, +0.017] (3139/1571) | 0.513 / 0.543 / 0.517 | 0.498 / 0.553 (5568) |  |
| tennis | games_set2_total | OVER | count | +0.011 [-0.013, +0.036] (1026/997) | +0.018 [-0.037, +0.071] (205/197) | -0.008 [-0.024, +0.007] (8826/1577) | -0.014 [-0.029, +0.001] (2760/1577) | 0.539 / 0.567 / 0.543 | 0.531 / 0.550 (5349) |  |
| tennis | games_set2_total | UNDER | count | +0.019 [-0.003, +0.045] (1406/1077) | +0.018 [-0.020, +0.050] (508/411) | +0.008 [-0.006, +0.022] (8827/1577) | +0.003 [-0.014, +0.019] (3118/1568) | 0.528 / 0.557 / 0.535 | 0.525 / 0.562 (5447) |  |
| tennis | games_total | OVER | count | -0.014 [-0.171, +0.119] (30/24) | +0.026 [-0.111, +0.148] (44/41) | -0.030 [-0.058, -0.007] (5803/1581) | -0.136 [-0.193, -0.071] (345/219) | 0.684 / 0.685 / 0.669 | 0.514 / 0.510 (4116) | **1** |
| tennis | games_total | UNDER | count | +0.113 [-0.253, +0.274] (20/8) | +0.019 [-0.080, +0.119] (102/92) | +0.030 [+0.006, +0.055] (5806/1581) | +0.056 [-0.056, +0.134] (112/65) | 0.687 / 0.692 / 0.671 | 0.502 / 0.502 (4146) |  |
| tennis | games_won_for | OVER | count | +0.021 [-0.016, +0.058] (652/490) | +0.014 [-0.044, +0.073] (214/168) | -0.004 [-0.018, +0.009] (11782/1772) | -0.041 [-0.063, -0.016] (2003/1266) | 0.639 / 0.653 / 0.618 | 0.512 / 0.508 (8067) | **1** |
| tennis | games_won_for | UNDER | count | +0.022 [-0.006, +0.047] (1421/1108) | +0.027 [-0.004, +0.064] (584/501) | +0.003 [-0.011, +0.019] (11816/1772) | -0.026 [-0.048, -0.006] (3006/1687) | 0.629 / 0.656 / 0.607 | 0.521 / 0.512 (8424) |  |
| tennis | games_won_set1_for | OVER | count | +0.019 [-0.005, +0.040] (1546/723) | +0.024 [-0.015, +0.065] (616/360) | -0.004 [-0.013, +0.005] (11441/1706) | -0.012 [-0.028, +0.004] (3686/1315) | 0.565 / 0.586 / 0.553 | 0.521 / 0.524 (7649) |  |
| tennis | games_won_set1_for | UNDER | count | +0.006 [-0.022, +0.035] (619/529) | +0.010 [-0.038, +0.050] (223/213) | +0.004 [-0.007, +0.013] (11447/1706) | -0.001 [-0.015, +0.012] (2488/1653) | 0.575 / 0.618 / 0.562 | 0.502 / 0.535 (7185) |  |
| tennis | games_won_set2_for | OVER | count | +0.032 [+0.010, +0.055] (1436/691) | -0.019 [-0.066, +0.023] (536/335) | +0.010 [+0.000, +0.020] (11447/1702) | +0.002 [-0.014, +0.018] (3552/1248) | 0.567 / 0.590 / 0.552 | 0.517 / 0.523 (7598) | **1** |
| tennis | games_won_set2_for | UNDER | count | -0.024 [-0.059, +0.006] (505/407) | -0.028 [-0.095, +0.025] (162/150) | -0.010 [-0.020, -0.001] (11457/1702) | -0.016 [-0.030, -0.003] (2450/1640) | 0.582 / 0.617 / 0.562 | 0.512 / 0.520 (7106) |  |
| tennis | sets_total | OVER | count | - | - | -0.015 [-0.035, +0.002] (1783/1783) | - | 0.587 / 0.585 / 0.581 | 0.514 / 0.512 (1275) |  |
| tennis | sets_total | UNDER | count | +0.068 [+0.022, +0.105] (319/319) | +0.032 [-0.018, +0.076] (335/335) | +0.015 [-0.006, +0.035] (1783/1783) | +0.002 [-0.027, +0.034] (764/764) | 0.589 / 0.591 / 0.583 | 0.524 / 0.520 (1241) | **1** |
| tennis | tiebreaks_total | OVER | count | - | - | -0.034 [-0.068, +0.004] (535/455) | - | 0.593 / 0.603 / 0.575 | 0.501 / 0.474 (415) |  |
| tennis | tiebreaks_total | UNDER | count | +0.007 [-0.148, +0.147] (35/35) | -0.042 [-0.269, +0.175] (18/18) | +0.033 [-0.007, +0.071] (532/455) | -0.022 [-0.079, +0.025] (209/209) | 0.635 / 0.642 / 0.604 | 0.486 / 0.490 (340) |  |
| tennis | handicap_games | OVER | joint | +0.068 [+0.003, +0.138] (117/96) | - | +0.001 [-0.000, +0.003] (11371/1582) | -0.123 [-0.163, -0.086] (1107/693) | 0.695 / 0.706 / 0.662 | 0.508 / 0.495 (7966) | **2** |
| tennis | handicap_games_won_set1 | OVER | joint | +0.030 [-0.033, +0.087] (156/149) | - | +0.002 [+0.000, +0.004] (2764/457) | -0.039 [-0.089, +0.006] (377/332) | 0.653 / 0.674 / 0.641 | 0.518 / 0.504 (2131) |  |
| tennis | handicap_games_won_set2 | OVER | joint | +0.058 [-0.008, +0.110] (190/181) | - | +0.001 [-0.001, +0.003] (2758/457) | -0.028 [-0.080, +0.021] (383/336) | 0.643 / 0.663 / 0.626 | 0.523 / 0.501 (2142) |  |
| tennis | most_games | OVER | joint | +0.112 [-0.020, +0.209] (32/32) | - | -0.014 [-0.016, -0.013] (1361/461) | +0.064 [+0.004, +0.115] (166/166) | 0.435 / 0.486 / 0.408 | 0.548 / 0.493 (1037) | **1** |
| tennis | match_won_for | OVER | result | +0.012 [-0.052, +0.080] (154/154) | +0.000 [-0.083, +0.075] (105/105) | -0.001 [-0.021, +0.018] (1958/1958) | +0.024 [-0.014, +0.057] (465/465) | 0.604 / 0.623 / 0.580 | 0.502 / 0.518 (1255) |  |
| tennis | match_won_for | UNDER | result | +0.032 [-0.048, +0.101] (131/131) | +0.046 [-0.051, +0.124] (74/74) | +0.000 [-0.016, +0.020] (1969/1969) | +0.024 [-0.013, +0.058] (409/409) | 0.602 / 0.612 / 0.576 | 0.490 / 0.506 (1273) |  |
| tennis | set1_won_for | OVER | result | +0.077 [+0.020, +0.128] (160/160) | +0.060 [-0.014, +0.121] (109/109) | -0.001 [-0.022, +0.018] (2006/2006) | +0.011 [-0.031, +0.050] (397/397) | 0.614 / 0.631 / 0.606 | 0.520 / 0.538 (1359) | **1** |
| tennis | set1_won_for | UNDER | result | +0.043 [-0.010, +0.095] (160/160) | +0.011 [-0.073, +0.078] (111/111) | +0.001 [-0.022, +0.019] (2007/2007) | +0.018 [-0.023, +0.062] (329/329) | 0.611 / 0.619 / 0.597 | 0.516 / 0.532 (1365) |  |
| tennis | set2_won_for | OVER | result | +0.078 [+0.017, +0.134] (143/143) | +0.088 [+0.008, +0.160] (80/80) | +0.015 [-0.004, +0.037] (2000/2000) | +0.021 [-0.017, +0.060] (398/398) | 0.612 / 0.637 / 0.597 | 0.491 / 0.518 (1337) | **1** |
| tennis | set2_won_for | UNDER | result | +0.004 [-0.064, +0.077] (159/159) | -0.034 [-0.112, +0.050] (97/97) | -0.016 [-0.034, +0.008] (2001/2001) | +0.012 [-0.026, +0.055] (348/348) | 0.609 / 0.618 / 0.593 | 0.506 / 0.522 (1343) |  |
| tennis | set_score | OVER | result | +0.115 [+0.012, +0.189] (59/59) | +0.070 [-0.088, +0.203] (28/28) | +0.000 [-0.000, +0.001] (6928/1776) | +0.055 [-0.018, +0.118] (148/148) | - | 0.515 / 0.539 (4940) | **1** |
| tennis | set_score_not | OVER | result | +0.030 [-0.002, +0.061] (560/560) | -0.006 [-0.045, +0.034] (373/373) | -0.011 [-0.022, -0.000] (3642/1907) | -0.007 [-0.025, +0.011] (1583/1578) | 0.610 / 0.611 / 0.592 | 0.509 / 0.532 (2202) |  |
| volleyball | points_total | OVER | count | -0.248 [-0.711, +0.233] (6/6) | -0.248 [-0.725, +0.233] (6/6) | +0.034 [-0.019, +0.087] (1011/507) | -0.481 [-0.620, -0.248] (26/15) | 0.719 / 1.519 / 0.691 | 0.529 / 0.511 (1010) |  |
| volleyball | points_total | UNDER | count | +0.297 [+0.297, +0.297] (2/1) | +0.297 [+0.297, +0.297] (2/1) | -0.034 [-0.088, +0.017] (1011/507) | -0.190 [-0.401, +0.022] (51/27) | 0.719 / 1.049 / 0.691 | 0.530 / 0.514 (1010) |  |
| volleyball | set_points_total#p1 | OVER | count | - | - | +0.122 [+0.078, +0.164] (775/600) | - | 0.715 / 0.869 / 0.687 | 0.540 / 0.536 (764) | **1** |
| volleyball | set_points_total#p1 | UNDER | count | -0.106 [-0.714, +0.298] (5/5) | -0.106 [-0.705, +0.298] (5/5) | -0.122 [-0.172, -0.079] (775/600) | -0.092 [-0.228, +0.038] (49/47) | 0.715 / 0.773 / 0.687 | 0.506 / 0.533 (764) | **1** |
| volleyball | sets_total | OVER | count | - | - | -0.007 [-0.037, +0.029] (987/495) | -0.202 [-0.705, +0.300] (4/4) | 0.618 / 0.642 / 0.620 | 0.526 / 0.549 (955) |  |
| volleyball | sets_total | UNDER | count | +0.015 [-0.031, +0.060] (316/316) | +0.018 [-0.034, +0.072] (245/245) | +0.007 [-0.030, +0.040] (962/494) | +0.003 [-0.049, +0.048] (342/342) | 0.625 / 0.626 / 0.627 | 0.497 / 0.544 (949) |  |
| volleyball | exact_sets | SIDE | result | -0.078 [-0.275, +0.116] (24/24) | - | +0.000 [-0.001, +0.001] (4716/789) | -0.172 [-0.497, +0.109] (12/12) | 0.398 / 0.433 / 0.393 | 0.503 / 0.594 (4714) |  |
| volleyball | points_handicap | SIDE | result | - | - | -0.000 [-0.000, +0.000] (1588/336) | -0.263 [-0.381, -0.125] (126/78) | 0.716 / 2.806 / 0.682 | 0.517 / 0.530 (1588) | **1** |
| volleyball | points_odd_even | SIDE | result | - | - | -0.000 [-0.000, -0.000] (1634/817) | - | 0.694 / 0.693 / 0.693 | 0.507 / 0.495 (1634) |  |
| volleyball | set1_match | SIDE | result | +0.078 [-0.020, +0.158] (61/61) | +0.067 [-0.030, +0.158] (53/53) | -0.000 [-0.000, -0.000] (936/234) | +0.075 [-0.021, +0.165] (45/45) | 0.440 / 0.464 / 0.436 | 0.507 / 0.547 (936) |  |
| volleyball | set_handicap | SIDE | result | +0.001 [-0.031, +0.033] (512/281) | -0.038 [-0.086, +0.017] (250/229) | +0.000 [-0.000, +0.000] (2298/588) | -0.034 [-0.067, -0.001] (547/295) | 0.582 / 0.617 / 0.574 | 0.556 / 0.580 (2298) | **1** |
| volleyball | set_points_odd_even#p1 | SIDE | result | - | - | +0.000 [+0.000, +0.000] (1642/821) | - | 0.682 / 0.685 / 0.682 | 0.493 / 0.515 (1632) |  |
| volleyball | set_winner#p1 | SIDE | result | +0.020 [-0.025, +0.063] (294/294) | +0.024 [-0.022, +0.074] (273/273) | +0.000 [-0.000, +0.000] (1618/809) | +0.010 [-0.037, +0.055] (287/287) | 0.605 / 0.621 / 0.600 | 0.510 / 0.553 (1597) |  |
| volleyball | set_winner#p2 | SIDE | result | -0.000 [-0.046, +0.045] (276/276) | -0.008 [-0.066, +0.042] (246/246) | -0.000 [-0.000, +0.000] (1540/770) | +0.010 [-0.038, +0.056] (266/266) | 0.608 / 0.625 / 0.602 | 0.521 / 0.561 (1540) |  |
| volleyball | set_winner#p3 | SIDE | result | -0.007 [-0.056, +0.039] (278/278) | +0.005 [-0.043, +0.060] (218/218) | -0.000 [-0.000, +0.000] (1532/766) | +0.023 [-0.021, +0.067] (275/275) | 0.603 / 0.619 / 0.601 | 0.511 / 0.577 (1531) |  |
| volleyball | set_winner#p4 | SIDE | result | +0.058 [-0.035, +0.133] (86/86) | +0.071 [+0.000, +0.143] (77/77) | -0.000 [-0.000, +0.000] (862/431) | +0.021 [-0.069, +0.106] (83/83) | 0.628 / 0.647 / 0.620 | 0.525 / 0.554 (859) |  |
| volleyball | set_winner#p5 | SIDE | result | +0.276 [+0.256, +0.286] (9/9) | +0.276 [+0.256, +0.286] (9/9) | +0.000 [-0.000, +0.000] (370/185) | +0.168 [-0.041, +0.273] (11/11) | 0.673 / 0.696 / 0.653 | 0.486 / 0.471 (369) |  |
| volleyball | sets_count | SIDE | result | - | - | +0.003 [-0.002, +0.009] (842/287) | - | 0.608 / 0.622 / 0.601 | 0.503 / 0.544 (812) |  |
| volleyball | team_sets_exact | SIDE | result | +0.017 [-0.006, +0.041] (400/101) | +0.001 [-0.043, +0.038] (245/100) | +0.000 [+0.000, +0.000] (800/101) | +0.009 [-0.016, +0.038] (400/101) | 0.393 / 0.401 / 0.397 | 0.551 / 0.563 (750) |  |
| volleyball | team_wins_set | SIDE | result | +0.049 [+0.015, +0.080] (313/226) | -0.009 [-0.113, +0.092] (53/53) | +0.000 [-0.001, +0.002] (902/226) | -0.003 [-0.032, +0.029] (370/226) | 0.425 / 0.462 / 0.427 | 0.557 / 0.637 (889) | **1** |
| volleyball | winner | SIDE | result | +0.040 [+0.014, +0.069] (516/516) | -0.011 [-0.063, +0.031] (249/249) | -0.000 [-0.000, +0.000] (1810/905) | +0.037 [+0.005, +0.064] (499/499) | 0.483 / 0.517 / 0.472 | 0.568 / 0.647 (1768) | **2** |
