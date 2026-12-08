# Bramki kształtu próbki (LINE_BEYOND_SAMPLE, MODE_LOSES) na rynkach drużynowych - pomiar 2026-12-08

Dowód tylko do odczytu. Nic nie zostało włączone, przefitowane ani zainstalowane.
Skrypt: `scripts/sofa/measure_shape_gates_team.py`. Scratch i stan:
`data/measure_shape_gates_2026-12-08/`.

## 1. Pre-rejestracja (zapisana przed wynikami replayu)

Kryterium przyszło z briefu sesji głównej, zanim policzono jakąkolwiek liczbę.
Sekcja 2 (dni rozliczone) została policzona przed replayem: replay czekał na kopię
bazy. Reguła werdyktu nie zmieniła się po zobaczeniu wyników.

**Pytanie.** Czy `LINE_BEYOND_SAMPLE` i `MODE_LOSES` (`confidence.shape_gate_refusal`,
`scripts/sofa/run_confidence.py` ~937) odcinają nogi drużynowe, które realizują się
co najmniej na poziomie swojej pewności?

**Gdzie działają bramki.** Tylko `run_confidence.py` (piłka, tenis). SPORT_CONFIDENCE
(hokej, koszykówka, siatkówka, CS2) ich nie stosuje: grep po `src/` i `scripts/` znajduje
je wyłącznie w `confidence.py` i `run_confidence.py` (plus skrypty audytowe i pomiarowe).
`08_refusals_sports.json` nie zna tych powodów. Pomiar obejmuje więc piłkę i tenis.

**Populacja.** Wiersze drużynowe (bez propsów zawodników, bez jointów, bez rynków
wyniku), które przeszły każdą wcześniejszą bramkę CONFIDENCE: pewność >= progu nogi
(`epochs.leg_floor`), x >= 0.90, ODDS_TOO_LOW itd. Bramki kształtu działają po nich.

**Grupy** to pełny zbiór bramek, które padają, w kolejności `run_confidence`:
LINE, MODE, THIN. CONFIDENCE odmawia tylko na pierwszej z nich.

| grupa | znaczenie |
|---|---|
| `LINE` | pada tylko LINE_BEYOND_SAMPLE: zdjęcie bramki LINE drukuje nogę |
| `MODE` | pada tylko MODE_LOSES: zdjęcie bramki MODE drukuje nogę |
| `LINE+THIN`, `MODE+THIN` | próbka < 10: THIN_SAMPLE_FOR_BUILDER i tak odmawia (`STAYS_REFUSED`, tylko raportowane) |
| `KEPT` | żadna bramka nie pada (n >= 10) |

Każda grupa musi też przejść MODEL_ABOVE_OWN_SAMPLE (piłka, automatyczne usunięcie
zaraz po bramkach). Wiersz FIRED, który ta reguła i tak by usunęła, nie jest "dobrą
nogą odciętą przez bramkę".

**Metryka główna** (bramka x sport x rodzina, a także bramka x sport x rynek, bo
przełącznik `epochs.TEAM_SHAPE_GATES_LIFTED` jest kluczowany parą (sport, rynek)):
- zrealizowane - pewność na FIRED, z 95% przedziałem bootstrap po meczach (1000 losowań);
- obok to samo dla KEPT tego samego sportu, rodziny / rynku i kierunków;
- różnica FIRED - KEPT, losowana po meczach z sumy obu zbiorów.

**Metryki drugorzędne:** Brier i log loss pewności, ROI po cenie wiersza (tylko dni
rozliczone; zasada "statystyka najpierw").

**Werdykt** (tylko dla `LINE` i `MODE`):
- `PASS` (bramka może zejść w tym zakresie): >= 100 różnych meczów, punkt
  zrealizowane - pewność >= -1 pp, a górna granica CI różnicy FIRED - KEPT >= 0;
- `NOT_PASSED`: CI zrealizowane - pewność w całości poniżej 0;
- `INCONCLUSIVE`: poniżej 100 meczów albo każdy inny przypadek.

Sportów nie łączymy. Każda liczba łączona mówi, co połączyła.

**Rodziny.**
- Piłka: goals, corners, cards, shots (strzały i celne, z połowami), saves, offsides,
  fouls, goal_kicks, throw_ins, tackles. Połowy 1h / 2h należą do rodziny swojej statystyki.
- Tenis: games (`games_total`, `games_won_for`), set_games (`games_set*_total`,
  `games_won_set*_for`), sets, serve (asy, podwójne błędy, punkty serwisowe), tiebreak.

## 2. Dane

### 2.1 Historia - replay, na którym fitowane są krzywe (źródło główne)

`calibrate_from_cache.main` uruchomiony w procesie, w trybie `--no-write`, z flagami
replayu zainstalowanych krzywych (`fitted_from.replay_rules.flags` pliku
`config/sofa_confidence_calibration.json` oraz stagowanych `.next.*`). Do tego
`--awarded-excluded`. Bez `--derived` i bez zawodników: jointy i wiersze zawodników nie
przechodzą przez przechwytywaną funkcję.

Wiersze emitowane są tylko dla meczów z okna `--from 2026-10-17 --to 2026-12-08`.
Krzywe fitowano na historii do 2026-10-16 (`max_settled_run_date`), więc okno leży poza
próbą względem krzywych. `_settle_centred` jest owinięte i przechwytuje próbkę każdego
wiersza: dla piłki skorygowaną o przeciwnika, czyli dokładnie to, co czytają bramki
(`opponent_correction.gate_values`; MODE czyta ją zaokrągloną, jak `mode_values`).

Pewność to krzywa dnia 2026-12-08 (`calibration_path_for`), z ustawieniami
stats-only (K2 wyłączone, K13, K13b), przed line evidence.

Baza: współdzielona kopia `data/stat_audit_2026-12-08/sofa.db`, otwarta tylko do odczytu.

### 2.2 Dni rozliczone - audyt (źródło drugie)

`runs/sofa/<d>/08_refusals.json` (ostatni build dnia; pewność jak wydrukowana, z line
evidence) połączone z `07_settled.json` (WIN / LOSS), dni 2026-10-21..2026-12-07.

- KEPT = powód null.
- FIRED = powód LINE_BEYOND_SAMPLE / MODE_LOSES oraz overround szczebla <= 15% (liczony
  z obu stron w tym samym pliku); wiersz jednostronny jest pominięty.
- THIN liczony z `sample_size` wiersza.
- Piłka: na dniach, które mają na dysku 03 / 05 / 02, próbkę bramki odtworzono
  (`side_observations` + `gate_values`). Na niej sprawdzono MODEL_ABOVE_OWN_SAMPLE oraz
  zgodność powodu z artefaktem.

## 3. Co zostało policzone, a co nie

**Replay historii (źródło główne) NIE został policzony.** Próba (smoke: okno
2026-11-29..12-01, historia ucięta od 2026-09-01) doszła do footprintu 34.9 GB, z czego
32.6 GB było wyswapowane. Swap był pełny w 96% (18.7 / 19.4 GB), a równolegle szedł żywy
`run_sheet.py --date 2026-12-08` i trzy inne agenty pomiarowe na tej samej kopii.
Proces zatrzymałem po ~40 min, zanim wyemitował choć jeden wiersz (to samo ryzyko co OOM
z 11-18). Pełny replay ładuje całą historię piłki i tenisa oraz obie księgi ratingowe,
więc na obciążonej maszynie nie jest bezpieczny. Kod sekcji 1 (`replay`) przeszedł ruff
i mypy, ale **nie został wykonany**: jego poprawność jest nieprzetestowana.

Wszystkie werdykty poniżej pochodzą więc z **audytu dni rozliczonych** (źródło drugie).
Ich pewność to pewność wydrukowana (krzywa + line evidence). Krzywe fitowano na historii
do 2026-10-16, a line evidence refitowano każdego ranka na dniach < D, więc dni
2026-10-21..2026-12-07 leżą poza próbą względem krzywych i line evidence danego dnia.

**Kontrole na danych:**
- Ponowne przeliczenie bramek na próbce dnia (03 / 05 / 02) zgadza się z powodem w
  artefakcie na każdym sprawdzonym wierszu: KEPT 29 311, LINE 2 768, MODE 2 994,
  LINE+THIN 696, MODE+THIN 405 (`live_notes.gate_check:*` w JSON).
- MODEL_ABOVE_OWN_SAMPLE usunąłby i tak 1 261 wierszy piłkarskich MODE (+296 MODE+THIN).
  Nie są liczone jako "dobra noga odcięta przez bramkę".
- 15 wierszy FIRED odpadło na marży > 15% albo jednostronnym szczeblu; 1 852 nie miało
  wyniku w 07.
- 635 wierszy KEPT z `sample_size` 0 to połówkowe kartki (`cards_points_1h/2h_*`), które
  nie mają próbki, więc bramki nie mogą na nich zadziałać - pominięte.

**Dni:** 48 dni (2026-10-21..2026-12-07) ma 08_refusals + 07_settled. 22 z nich
(2026-11-09, 2026-11-16, 2026-11-18..2026-12-07) ma też 03 / 05 / 02, czyli kontrolę
MODEL_ABOVE dla piłki. Tabela 2a / 2c: tenis ze wszystkich 48 dni, piłka z 22 dni.
Tabela 2b: wszystkie dni, piłka bez tej kontroli (wrażliwość).

## 4. Werdykty (tabela 2a rodziny, 2c rynki)

Nic nie jest NOT_PASSED: żadna grupa FIRED nie realizuje się poniżej swojej pewności z
CI wykluczającym 0, ani na poziomie rodziny, ani rynku.

PASS na poziomie rodziny (sport nie łączony; "łączy" = rynki rodziny, oba kierunki, 22
lub 48 dni):

| bramka | sport | rodzina | n / mecze | zreal.-pewn. FIRED (pp) | to samo KEPT | FIRED-KEPT |
|---|---|---|---|---|---|---|
| LINE | piłka | corners | 980 / 490 | +0.1 [-2.9, +2.7] | +0.5 [-0.5, +1.6] | -0.4 [-3.4, +2.5] |
| LINE | piłka | goals | 1363 / 998 | -0.8 [-2.8, +1.5] | +0.8 [+0.1, +1.5] | -1.6 [-3.8, +0.5] |
| LINE | tenis | games | 345 / 297 | +0.3 [-5.0, +5.1] | +0.9 [-1.8, +3.2] | -0.5 [-6.1, +5.4] |
| LINE | tenis | set_games | 1185 / 746 | +1.4 [-0.8, +3.6] | +0.2 [-1.0, +1.5] | +1.1 [-1.4, +3.5] |
| MODE | piłka | corners | 585 / 425 | +2.1 [-1.7, +5.7] | +0.5 [-0.5, +1.6] | +1.6 [-2.4, +5.4] |
| MODE | piłka | goals | 771 / 703 | +0.6 [-2.3, +3.9] | +0.8 [+0.1, +1.6] | -0.2 [-3.4, +3.1] |
| MODE | piłka | shots | 242 / 147 | +6.3 [-0.4, +12.0] | +0.9 [-1.3, +3.2] | +5.3 [-1.5, +11.7] |
| MODE | tenis | games | 412 / 336 | +1.0 [-3.8, +5.5] | +0.9 [-1.6, +3.6] | +0.1 [-5.8, +5.5] |
| MODE | tenis | set_games | 1040 / 693 | +0.8 [-2.0, +3.6] | +0.2 [-0.9, +1.5] | +0.6 [-2.2, +3.6] |

INCONCLUSIVE na poziomie rodziny:
- LINE piłka shots (151 meczów, -1.8 pp);
- poniżej 100 meczów: LINE piłka cards / saves / offsides, tenis serve / sets; MODE piłka
  cards (-8.6 pp), saves (-9.0 pp), offsides, tenis serve, sets_total (-6.7 pp).

**PASS jako klucze (sport, rynek)** dla `epochs.TEAM_SHAPE_GATES_LIFTED` (tabela 2c,
każdy >= 100 meczów):
- LINE_BEYOND_SAMPLE:
  - football: corners_1h_for, corners_total, goals_2h_total, goals_for, goals_total,
    shots_on_target_for;
  - tennis: games_set1_total, games_won_for, games_won_set1_for, games_won_set2_for.
- MODE_LOSES:
  - football: corners_1h_total, corners_total, goals_1h_total, goals_2h_total,
    goals_for, goals_total;
  - tennis: games_set1_total, games_total, games_won_set1_for.

Rynek, który przechodzi w rodzinie, nie przechodzi sam - ten sam rozmiar, punkt
ujemny albo CI różnicy poniżej 0. Przykłady:
- LINE corners_for: 304 mecze, -1.8 [-6.2, +2.7];
- LINE goals_1h_for: -2.0;
- LINE goals_2h_for: -3.2, FIRED-KEPT -5.4 [-11.5, +0.7];
- LINE games_set2_total: -4.6;
- MODE games_won_for: -1.9;
- MODE games_set2_total: -2.5.

Przypadek z 12-08 (`saves_for` UNDER, Manchester City) należy do rodziny saves, a ta
jest wszędzie INCONCLUSIVE:
- LINE saves_for: 56 meczów, -1.7 [-14.4, +10.0];
- sam wiersz miał też THIN (9 wartości), więc zdjęcie LINE i tak by go nie wydrukowało.

## 5. Zastrzeżenia

1. **Werdykty stoją na źródle drugim** (dni rozliczone), nie na historii. Brief wymagał
   historii jako źródła głównego - nie zostało to zrobione (sekcja 3).
2. **Wielokrotne porównania.** Około 40 rynków testowanych regułą PASS bez poprawki.
   PASS wymaga tylko, żeby CI różnicy sięgało 0, więc szeroki przedział "przechodzi".
   PASS rynku z ~100 meczami ma CI rzędu ±7-10 pp. To brak dowodu szkody, nie dowód
   braku szkody.
3. **Ostatni build dnia.** 08_refusals to stan ostatniej przebudowy. Dzień zbudowany
   wieczorem ma większość meczów jako KICKED_OFF, więc populacja przesuwa się ku
   późnym meczom, różnie w zależności od dnia. Dotyczy jednakowo FIRED i KEPT.
4. **Po bramkach kształtu** działają jeszcze SAMPLE_CROSSES_SEASON i STALE_SAMPLE. Dla
   FIRED nie zostały sprawdzone, więc część FIRED mogłaby odpaść na nich.
   MODEL_ABOVE_OWN_SAMPLE sprawdzono tylko na 22 dniach piłki (2a). 2b pokazuje
   wszystkie dni bez tej kontroli: werdykty rodzin z 2a się nie zmieniają.
   Dochodzi LINE piłka cards: 157 meczów, +0.1 [-5.8, +5.7], PASS tylko w 2b.
   MODE cards (167 meczów) ma tam -4.7 [-11.6, +1.8], INCONCLUSIVE.
5. **THIN liczony z `sample_size` z 07** (na dniach z próbką zgodny z przeliczeniem
   w 100%). Dla tenisa nie ma przeliczenia.
6. **ROI jest drugorzędne.** FIRED nie zarabia więcej niż KEPT. Przykłady:
   - LINE piłka goals: -5.8% vs -4.9%;
   - LINE tenis set_games: -3.5% vs -5.4%;
   - MODE piłka cards: -17.5% vs -5.5% (n = 70 meczów).
7. **Brier / log loss** FIRED LINE są niższe niż KEPT: LINE odcina pewniejsze nogi
   (~0.83), więc niższy Brier wynika z poziomu, a nie z lepszej kalibracji. MODE ma
   Brier wyższy, bo pewność jest ~0.75.
8. **Jedno źródło cen, jedna para krzywych na dzień** (ta, którą dzień czytał). Dni z
   różnych epok są zebrane w jednej tabeli: jest to łączenie po epokach ledgera
   (10-21..12-07) - pytanie dotyczy kalibracji pewności, nie wyniku kuponu.

## 6. Czego NIE testowano

- Replayu historii (sekcja 3).
- Hokeja, koszykówki, siatkówki, CS2: ich ścieżka (SPORT_CONFIDENCE) nie ma tych bramek.
- Propsów zawodników (zdjęte od 10-17, osobny pomiar) i jointów (DERIVED_SAMPLE_GATES).
- THIN_SAMPLE_FOR_BUILDER jako bramki: grupy +THIN są tylko raportowane (`STAYS_REFUSED`).
- Efektu zdjęcia bramki na kupon (ile nóg doszłoby dziennie, ladder / SAME_EVENT_DEDUP).

## 7. Odtworzenie

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_shape_gates_team.py live \
    --from 2026-10-21 --to 2026-12-07 --state data/measure_shape_gates_2026-12-08/live_state.pkl
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_shape_gates_team.py report \
    --live-state data/measure_shape_gates_2026-12-08/live_state.pkl \
    --md-out data/measure_shape_gates_2026-12-08/live.md \
    --json-out data/measure_shape_gates_2026-12-08/live.json
# replay (NIE uruchomiony; tylko na spokojnej maszynie, jeden ciężki job):
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_shape_gates_team.py replay \
    --db-path data/stat_audit_2026-12-08/sofa.db --from 2026-10-17 --to 2026-12-08 \
    --state data/measure_shape_gates_2026-12-08/replay_state.pkl
```

Bootstrap ma stałe ziarna (deterministyczny).

## 8. Tabele (wygenerowane)

Kolumny:
- "zreal.-pewn." = zrealizowane - średnia pewność, w pp, z 95% CI bootstrap po meczach;
- KEPT = ten sam sport, rodzina / rynek i kierunki co FIRED;
- "FIRED-KEPT" = różnica tych luk;
- ROI po cenie z 08_refusals.

### 2a. Dni rozliczone - z kontrolą MODEL_ABOVE_OWN_SAMPLE (tenis: wszystkie dni; piłka: dni z 03/05 na dysku)

| bramka | sport | rodzina | kier. | n / mecze | pewność | zreal. | FIRED zreal.-pewn. (pp) | KEPT n / mecze | KEPT zreal.-pewn. (pp) | FIRED-KEPT (pp) | Brier F / K | LL F / K | ROI F % | ROI K % | werdykt |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| LINE | football | cards | OVER/UNDER | 97 / 92 | 0.820 | 0.845 | +2.6 [-5.2, +8.7] | 1153 / 591 | +0.4 [-2.5, +3.1] | +2.2 [-5.8, +9.2] | 0.123 / 0.164 | 0.404 / 0.507 | -2.4 [-11.9, +5.3] | -5.5 [-9.0, -2.1] | **INCONCLUSIVE** |
| LINE | football | corners | OVER/UNDER | 980 / 490 | 0.830 | 0.831 | +0.1 [-2.9, +2.7] | 9356 / 1295 | +0.5 [-0.5, +1.6] | -0.4 [-3.4, +2.5] | 0.136 / 0.157 | 0.440 / 0.490 | -4.2 [-7.8, -1.0] | -3.7 [-4.9, -2.4] | **PASS** |
| LINE | football | goals | OVER/UNDER | 1363 / 998 | 0.825 | 0.817 | -0.8 [-2.8, +1.5] | 15569 / 3942 | +0.8 [+0.1, +1.5] | -1.6 [-3.8, +0.5] | 0.148 / 0.157 | 0.472 / 0.493 | -5.8 [-8.3, -3.2] | -4.9 [-5.8, -4.1] | **PASS** |
| LINE | football | offsides | OVER/UNDER | 27 / 25 | 0.790 | 0.926 | +13.6 [+2.1, +21.4] | 377 / 260 | +5.9 [+1.6, +9.8] | +7.7 [-4.2, +17.4] | 0.087 / 0.141 | 0.331 / 0.456 | +11.2 [-2.9, +20.9] | +0.5 [-4.9, +5.3] | **INCONCLUSIVE** |
| LINE | football | saves | OVER/UNDER | 63 / 58 | 0.771 | 0.746 | -2.5 [-14.2, +8.7] | 575 / 349 | -1.9 [-6.2, +2.1] | -0.5 [-12.3, +10.3] | 0.195 / 0.194 | 0.585 / 0.578 | -8.6 [-23.2, +5.1] | -8.9 [-14.2, -4.0] | **INCONCLUSIVE** |
| LINE | football | shots | OVER/UNDER | 238 / 151 | 0.796 | 0.777 | -1.8 [-7.4, +3.6] | 2281 / 486 | +0.9 [-1.3, +3.5] | -2.8 [-8.9, +3.3] | 0.169 / 0.169 | 0.519 / 0.519 | -8.2 [-14.7, -1.7] | -4.6 [-7.4, -1.4] | **INCONCLUSIVE** |
| LINE | tennis | games | OVER/UNDER | 345 / 297 | 0.765 | 0.768 | +0.3 [-5.0, +5.1] | 1665 / 956 | +0.9 [-1.8, +3.2] | -0.5 [-6.1, +5.4] | 0.178 / 0.179 | 0.541 / 0.543 | -4.5 [-11.2, +1.3] | -4.0 [-7.4, -0.9] | **PASS** |
| LINE | tennis | serve | OVER/UNDER | 8 / 7 | 0.787 | 0.875 | +8.8 [-19.3, +23.5] | 94 / 19 | -1.4 [-10.5, +6.4] | +10.3 [-21.9, +28.7] | 0.113 / 0.179 | 0.388 / 0.544 | +6.4 [-28.7, +24.4] | -7.1 [-18.0, +2.2] | **INCONCLUSIVE** |
| LINE | tennis | set_games | OVER/UNDER | 1185 / 746 | 0.835 | 0.849 | +1.4 [-0.8, +3.6] | 5399 / 1105 | +0.2 [-1.0, +1.5] | +1.1 [-1.4, +3.5] | 0.126 / 0.153 | 0.417 / 0.483 | -3.5 [-5.9, -0.9] | -5.4 [-6.9, -3.8] | **PASS** |
| LINE | tennis | sets | UNDER | 1 / 1 | 0.709 | 0.000 | -70.9 [-70.9, -70.9] | 484 / 474 | +1.8 [-2.3, +5.9] | -72.7 [-76.6, -68.7] | 0.503 / 0.206 | 1.234 / 0.601 | -100.0 [-100.0, -100.0] | -4.3 [-10.2, +1.4] | **INCONCLUSIVE** |
| LINE+THIN | football | cards | OVER/UNDER | 21 / 21 | 0.801 | 0.952 | +15.1 [+5.1, +21.1] | 1153 / 591 | +0.4 [-2.3, +3.1] | +14.7 [+2.6, +21.7] | 0.067 / 0.164 | 0.281 / 0.507 | +12.8 [+0.4, +20.7] | -5.5 [-8.7, -2.2] | **STAYS_REFUSED** |
| LINE+THIN | football | corners | OVER/UNDER | 472 / 291 | 0.807 | 0.818 | +1.1 [-2.6, +4.9] | 9356 / 1295 | +0.5 [-0.6, +1.6] | +0.6 [-3.3, +4.5] | 0.149 / 0.157 | 0.475 / 0.490 | -3.3 [-7.7, +1.2] | -3.7 [-5.0, -2.4] | **STAYS_REFUSED** |
| LINE+THIN | football | goal_kicks | UNDER | 1 / 1 | 0.721 | 0.000 | -72.0 [-72.0, -72.0] | 0 / 0 | - | - | 0.519 / nan | 1.275 / nan | -100.0 [-100.0, -100.0] | - | **STAYS_REFUSED** |
| LINE+THIN | football | goals | OVER/UNDER | 17 / 15 | 0.799 | 0.941 | +14.2 [+2.1, +21.6] | 15569 / 3942 | +0.8 [+0.1, +1.5] | +13.4 [+0.4, +21.0] | 0.070 / 0.157 | 0.286 / 0.493 | +10.9 [-4.8, +20.1] | -4.9 [-5.8, -4.1] | **STAYS_REFUSED** |
| LINE+THIN | football | offsides | OVER/UNDER | 6 / 6 | 0.792 | 1.000 | +20.8 [+16.8, +25.2] | 377 / 260 | +5.9 [+1.6, +10.0] | +14.9 [+8.3, +20.9] | 0.046 / 0.141 | 0.236 / 0.456 | +22.3 [+13.5, +31.7] | +0.5 [-4.7, +5.6] | **STAYS_REFUSED** |
| LINE+THIN | football | saves | OVER/UNDER | 25 / 24 | 0.761 | 0.600 | -16.1 [-32.8, +3.0] | 575 / 349 | -1.9 [-6.0, +2.2] | -14.2 [-32.4, +4.6] | 0.264 / 0.194 | 0.733 / 0.578 | -25.6 [-46.9, -1.6] | -8.9 [-13.9, -3.6] | **STAYS_REFUSED** |
| LINE+THIN | football | shots | OVER/UNDER | 154 / 90 | 0.786 | 0.851 | +6.4 [-0.2, +12.8] | 2281 / 486 | +0.9 [-1.4, +3.1] | +5.5 [-2.2, +12.2] | 0.134 / 0.169 | 0.440 / 0.519 | +3.3 [-4.6, +11.0] | -4.6 [-7.5, -2.0] | **STAYS_REFUSED** |
| LINE+THIN | tennis | games | OVER/UNDER | 61 / 56 | 0.762 | 0.787 | +2.5 [-8.8, +11.7] | 1665 / 956 | +0.9 [-1.9, +3.2] | +1.6 [-9.9, +12.1] | 0.165 / 0.179 | 0.510 / 0.543 | -2.3 [-16.4, +9.3] | -4.0 [-7.6, -0.9] | **STAYS_REFUSED** |
| LINE+THIN | tennis | serve | OVER/UNDER | 2 / 2 | 0.805 | 0.500 | -30.5 [-76.8, +15.7] | 94 / 19 | -1.4 [-10.5, +6.1] | -29.1 [-81.8, +22.7] | 0.307 / 0.179 | 0.815 / 0.544 | -42.5 [-100.0, +15.0] | -7.1 [-18.2, +2.0] | **STAYS_REFUSED** |
| LINE+THIN | tennis | set_games | OVER/UNDER | 207 / 142 | 0.839 | 0.812 | -2.8 [-8.3, +2.4] | 5399 / 1105 | +0.2 [-0.9, +1.4] | -3.0 [-8.6, +2.6] | 0.153 / 0.153 | 0.484 / 0.483 | -8.0 [-14.2, -2.0] | -5.4 [-6.8, -4.0] | **STAYS_REFUSED** |
| MODE | football | cards | OVER/UNDER | 71 / 70 | 0.748 | 0.662 | -8.6 [-19.9, +2.4] | 1153 / 591 | +0.4 [-2.4, +3.2] | -9.0 [-20.4, +2.4] | 0.222 / 0.164 | 0.635 / 0.507 | -17.5 [-31.7, -3.3] | -5.5 [-8.8, -2.0] | **INCONCLUSIVE** |
| MODE | football | corners | OVER/UNDER | 585 / 425 | 0.763 | 0.785 | +2.1 [-1.7, +5.7] | 9356 / 1295 | +0.5 [-0.5, +1.6] | +1.6 [-2.4, +5.4] | 0.167 / 0.157 | 0.516 / 0.490 | -2.3 [-7.2, +2.3] | -3.7 [-4.9, -2.4] | **PASS** |
| MODE | football | goals | OVER/UNDER | 771 / 703 | 0.756 | 0.763 | +0.6 [-2.3, +3.9] | 15569 / 3942 | +0.8 [+0.1, +1.6] | -0.2 [-3.4, +3.1] | 0.181 / 0.157 | 0.547 / 0.493 | -6.0 [-9.6, -1.9] | -4.9 [-5.7, -4.0] | **PASS** |
| MODE | football | offsides | OVER/UNDER | 18 / 18 | 0.752 | 0.778 | +2.6 [-19.7, +19.5] | 377 / 260 | +5.9 [+1.4, +10.0] | -3.3 [-23.7, +14.1] | 0.171 / 0.141 | 0.527 / 0.456 | -3.2 [-31.5, +18.2] | +0.5 [-5.0, +5.6] | **INCONCLUSIVE** |
| MODE | football | saves | OVER/UNDER | 46 / 45 | 0.742 | 0.652 | -9.0 [-24.2, +4.1] | 575 / 349 | -1.9 [-6.0, +2.1] | -7.0 [-22.5, +8.3] | 0.239 / 0.194 | 0.676 / 0.578 | -18.6 [-37.5, -2.2] | -8.9 [-13.9, -4.0] | **INCONCLUSIVE** |
| MODE | football | shots | OVER/UNDER | 242 / 147 | 0.751 | 0.814 | +6.3 [-0.4, +12.0] | 2281 / 486 | +0.9 [-1.3, +3.2] | +5.3 [-1.5, +11.7] | 0.154 / 0.169 | 0.486 / 0.519 | +2.3 [-6.2, +9.3] | -4.6 [-7.4, -1.8] | **PASS** |
| MODE | tennis | games | OVER/UNDER | 412 / 336 | 0.711 | 0.721 | +1.0 [-3.8, +5.5] | 1665 / 956 | +0.9 [-1.6, +3.6] | +0.1 [-5.8, +5.5] | 0.198 / 0.179 | 0.584 / 0.543 | -4.3 [-10.6, +1.9] | -4.0 [-7.3, -0.5] | **PASS** |
| MODE | tennis | serve | OVER/UNDER | 39 / 18 | 0.773 | 0.872 | +9.8 [-4.0, +19.6] | 94 / 19 | -1.4 [-10.7, +6.0] | +11.3 [-1.8, +22.3] | 0.126 / 0.179 | 0.426 / 0.544 | +7.6 [-9.5, +19.8] | -7.1 [-18.8, +1.9] | **INCONCLUSIVE** |
| MODE | tennis | set_games | OVER/UNDER | 1040 / 693 | 0.784 | 0.792 | +0.8 [-2.0, +3.6] | 5399 / 1105 | +0.2 [-0.9, +1.5] | +0.6 [-2.2, +3.6] | 0.162 / 0.153 | 0.503 / 0.483 | -4.4 [-7.9, -1.1] | -5.4 [-6.8, -3.9] | **PASS** |
| MODE | tennis | sets | UNDER | 51 / 51 | 0.655 | 0.588 | -6.7 [-20.5, +7.1] | 484 / 474 | +1.8 [-2.6, +5.8] | -8.5 [-23.6, +4.8] | 0.243 / 0.206 | 0.679 / 0.601 | -16.4 [-36.2, +3.7] | -4.3 [-10.5, +1.2] | **INCONCLUSIVE** |
| MODE+THIN | football | cards | OVER | 3 / 3 | 0.765 | 0.667 | -9.8 [-77.6, +29.2] | 578 / 401 | +1.3 [-2.9, +4.9] | -11.2 [-80.1, +27.9] | 0.241 / 0.155 | 0.683 / 0.487 | -17.3 [-100.0, +36.0] | -3.8 [-8.9, +0.7] | **STAYS_REFUSED** |
| MODE+THIN | football | corners | OVER/UNDER | 76 / 66 | 0.770 | 0.711 | -5.9 [-17.2, +4.3] | 9356 / 1295 | +0.5 [-0.5, +1.6] | -6.5 [-17.8, +3.8] | 0.208 / 0.157 | 0.613 / 0.490 | -13.3 [-26.6, -0.7] | -3.7 [-5.0, -2.4] | **STAYS_REFUSED** |
| MODE+THIN | football | goals | OVER | 1 / 1 | 0.772 | 0.000 | -77.2 [-77.2, -77.2] | 6123 / 3041 | -0.2 [-1.6, +1.1] | -77.0 [-78.2, -75.6] | 0.596 / 0.171 | 1.480 / 0.523 | -100.0 [-100.0, -100.0] | -6.6 [-8.2, -4.9] | **STAYS_REFUSED** |
| MODE+THIN | football | offsides | OVER | 1 / 1 | 0.734 | 0.000 | -73.4 [-73.4, -73.4] | 142 / 125 | +6.7 [+0.3, +12.6] | -80.1 [-86.4, -74.2] | 0.538 / 0.141 | 1.324 / 0.455 | -100.0 [-100.0, -100.0] | +0.8 [-7.1, +8.3] | **STAYS_REFUSED** |
| MODE+THIN | football | saves | OVER/UNDER | 3 / 3 | 0.716 | 1.000 | +28.4 [+27.2, +29.6] | 575 / 349 | -1.9 [-6.1, +1.7] | +30.4 [+26.1, +34.7] | 0.081 / 0.194 | 0.334 / 0.578 | +27.7 [+25.0, +32.0] | -8.9 [-14.0, -4.4] | **STAYS_REFUSED** |
| MODE+THIN | football | shots | OVER/UNDER | 25 / 23 | 0.751 | 0.640 | -11.1 [-31.8, +8.6] | 2281 / 486 | +0.9 [-1.4, +3.3] | -12.0 [-31.7, +9.2] | 0.243 / 0.169 | 0.691 / 0.519 | -19.8 [-45.4, +4.3] | -4.6 [-7.5, -1.8] | **STAYS_REFUSED** |
| MODE+THIN | tennis | games | OVER/UNDER | 41 / 33 | 0.775 | 0.854 | +7.9 [-5.6, +18.8] | 1665 / 956 | +0.9 [-1.6, +3.3] | +7.0 [-6.7, +19.0] | 0.131 / 0.179 | 0.435 / 0.543 | +4.1 [-12.0, +18.0] | -4.0 [-7.4, -0.8] | **STAYS_REFUSED** |
| MODE+THIN | tennis | serve | UNDER | 1 / 1 | 0.730 | 1.000 | +27.0 [+27.0, +27.0] | 35 / 14 | -12.7 [-26.1, +0.6] | +39.7 [+25.9, +52.9] | 0.073 / 0.246 | 0.315 / 0.703 | +29.0 [+29.0, +29.0] | -20.1 [-36.5, -4.8] | **STAYS_REFUSED** |
| MODE+THIN | tennis | set_games | OVER/UNDER | 78 / 55 | 0.793 | 0.782 | -1.1 [-11.0, +8.4] | 5399 / 1105 | +0.2 [-1.0, +1.4] | -1.3 [-11.3, +8.1] | 0.163 / 0.153 | 0.501 / 0.483 | -6.1 [-18.3, +5.6] | -5.4 [-6.8, -4.0] | **STAYS_REFUSED** |

### 2b. Dni rozliczone - wszystkie dni, piłka bez kontroli MODEL_ABOVE_OWN_SAMPLE (wrażliwość)

| bramka | sport | rodzina | kier. | n / mecze | pewność | zreal. | FIRED zreal.-pewn. (pp) | KEPT n / mecze | KEPT zreal.-pewn. (pp) | FIRED-KEPT (pp) | Brier F / K | LL F / K | ROI F % | ROI K % | werdykt |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| LINE | football | cards | OVER/UNDER | 172 / 157 | 0.819 | 0.820 | +0.1 [-5.8, +5.7] | 2063 / 1049 | -0.3 [-2.4, +1.9] | +0.3 [-5.8, +6.1] | 0.142 / 0.169 | 0.453 / 0.518 | -5.0 [-12.1, +1.6] | -5.7 [-8.4, -3.1] | **PASS** |
| LINE | football | corners | OVER/UNDER | 1666 / 840 | 0.832 | 0.834 | +0.2 [-1.9, +2.3] | 15667 / 2235 | +0.9 [+0.1, +1.8] | -0.7 [-2.7, +1.6] | 0.134 / 0.154 | 0.434 / 0.484 | -3.6 [-6.2, -1.2] | -3.1 [-4.1, -2.0] | **PASS** |
| LINE | football | goal_kicks | UNDER | 1 / 1 | 0.706 | 1.000 | +29.4 [+29.4, +29.4] | 1 / 1 | +29.7 [+29.7, +29.7] | -0.3 [-0.3, -0.3] | 0.086 / 0.088 | 0.348 / 0.352 | +80.0 [+80.0, +80.0] | +78.0 [+78.0, +78.0] | **INCONCLUSIVE** |
| LINE | football | goals | OVER/UNDER | 2339 / 1708 | 0.825 | 0.823 | -0.3 [-2.0, +1.4] | 25025 / 6402 | +0.8 [+0.1, +1.3] | -1.0 [-2.5, +0.7] | 0.144 / 0.158 | 0.461 / 0.494 | -5.0 [-7.0, -3.0] | -4.8 [-5.6, -4.2] | **PASS** |
| LINE | football | offsides | OVER/UNDER | 49 / 45 | 0.787 | 0.837 | +5.0 [-5.1, +13.2] | 568 / 397 | +5.0 [+1.3, +8.4] | -0.0 [-11.4, +9.4] | 0.135 / 0.145 | 0.441 / 0.465 | +0.6 [-11.9, +11.0] | -0.6 [-5.2, +3.4] | **INCONCLUSIVE** |
| LINE | football | saves | OVER/UNDER | 112 / 102 | 0.779 | 0.759 | -2.0 [-10.6, +6.2] | 1033 / 624 | -2.2 [-5.3, +0.9] | +0.2 [-8.8, +7.8] | 0.185 / 0.195 | 0.560 / 0.579 | -7.7 [-18.4, +2.0] | -8.6 [-12.6, -4.8] | **INCONCLUSIVE** |
| LINE | football | shots | OVER/UNDER | 391 / 247 | 0.797 | 0.765 | -3.2 [-8.2, +1.8] | 3649 / 833 | +0.9 [-0.9, +2.7] | -4.1 [-9.2, +0.9] | 0.179 / 0.169 | 0.543 / 0.519 | -9.3 [-15.1, -3.2] | -4.4 [-6.7, -2.2] | **INCONCLUSIVE** |
| LINE | tennis | games | OVER/UNDER | 345 / 297 | 0.765 | 0.768 | +0.3 [-4.9, +5.1] | 1665 / 956 | +0.9 [-1.7, +3.3] | -0.5 [-6.6, +5.1] | 0.178 / 0.179 | 0.541 / 0.543 | -4.5 [-11.1, +1.3] | -4.0 [-7.3, -0.7] | **PASS** |
| LINE | tennis | serve | OVER/UNDER | 8 / 7 | 0.787 | 0.875 | +8.8 [-20.3, +23.5] | 94 / 19 | -1.4 [-10.7, +6.5] | +10.3 [-23.3, +28.7] | 0.113 / 0.179 | 0.388 / 0.544 | +6.4 [-29.9, +24.8] | -7.1 [-18.4, +2.4] | **INCONCLUSIVE** |
| LINE | tennis | set_games | OVER/UNDER | 1185 / 746 | 0.835 | 0.849 | +1.4 [-0.8, +3.5] | 5399 / 1105 | +0.2 [-1.1, +1.4] | +1.1 [-1.3, +3.6] | 0.126 / 0.153 | 0.417 / 0.483 | -3.5 [-6.0, -1.0] | -5.4 [-6.9, -4.0] | **PASS** |
| LINE | tennis | sets | UNDER | 1 / 1 | 0.709 | 0.000 | -70.9 [-70.9, -70.9] | 484 / 474 | +1.8 [-2.6, +6.0] | -72.7 [-76.9, -68.4] | 0.503 / 0.206 | 1.234 / 0.601 | -100.0 [-100.0, -100.0] | -4.3 [-10.6, +1.4] | **INCONCLUSIVE** |
| LINE+THIN | football | cards | OVER/UNDER | 39 / 39 | 0.801 | 0.897 | +9.6 [-0.7, +18.2] | 2063 / 1049 | -0.3 [-2.4, +1.7] | +9.9 [-1.3, +18.9] | 0.104 / 0.169 | 0.369 / 0.518 | +8.3 [-4.2, +18.9] | -5.7 [-8.4, -3.3] | **STAYS_REFUSED** |
| LINE+THIN | football | corners | OVER/UNDER | 804 / 500 | 0.811 | 0.812 | +0.2 [-2.9, +3.2] | 15667 / 2235 | +0.9 [+0.1, +1.8] | -0.8 [-3.8, +2.1] | 0.152 / 0.154 | 0.479 / 0.484 | -4.3 [-8.1, -0.7] | -3.1 [-4.1, -1.9] | **STAYS_REFUSED** |
| LINE+THIN | football | goal_kicks | UNDER | 1 / 1 | 0.721 | 0.000 | -72.0 [-72.0, -72.0] | 1 / 1 | +29.7 [+29.7, +29.7] | -101.7 [-101.7, -101.7] | 0.519 / 0.088 | 1.275 / 0.352 | -100.0 [-100.0, -100.0] | +78.0 [+78.0, +78.0] | **STAYS_REFUSED** |
| LINE+THIN | football | goals | OVER/UNDER | 53 / 47 | 0.812 | 0.830 | +1.8 [-8.8, +10.8] | 25025 / 6402 | +0.8 [+0.2, +1.3] | +1.1 [-9.0, +10.7] | 0.146 / 0.158 | 0.475 / 0.494 | -1.6 [-14.7, +9.3] | -4.8 [-5.5, -4.2] | **STAYS_REFUSED** |
| LINE+THIN | football | offsides | OVER/UNDER | 13 / 13 | 0.797 | 0.769 | -2.8 [-27.3, +19.8] | 568 / 397 | +5.0 [+1.5, +8.1] | -7.9 [-33.2, +16.4] | 0.186 / 0.145 | 0.567 / 0.465 | -6.9 [-36.9, +19.3] | -0.6 [-5.0, +3.3] | **STAYS_REFUSED** |
| LINE+THIN | football | saves | OVER/UNDER | 45 / 41 | 0.769 | 0.711 | -5.8 [-19.6, +6.6] | 1033 / 624 | -2.2 [-5.4, +0.8] | -3.7 [-17.8, +9.7] | 0.206 / 0.195 | 0.601 / 0.579 | -12.4 [-29.2, +3.0] | -8.6 [-12.6, -4.8] | **STAYS_REFUSED** |
| LINE+THIN | football | shots | OVER/UNDER | 268 / 167 | 0.789 | 0.843 | +5.5 [+0.0, +10.1] | 3649 / 833 | +0.9 [-1.1, +2.7] | +4.6 [-0.9, +9.7] | 0.134 / 0.169 | 0.440 / 0.519 | +2.2 [-4.6, +8.1] | -4.4 [-6.9, -2.2] | **STAYS_REFUSED** |
| LINE+THIN | tennis | games | OVER/UNDER | 61 / 56 | 0.762 | 0.787 | +2.5 [-8.2, +11.7] | 1665 / 956 | +0.9 [-1.8, +3.3] | +1.6 [-10.1, +11.6] | 0.165 / 0.179 | 0.510 / 0.543 | -2.3 [-15.6, +9.7] | -4.0 [-7.5, -0.8] | **STAYS_REFUSED** |
| LINE+THIN | tennis | serve | OVER/UNDER | 2 / 2 | 0.805 | 0.500 | -30.5 [-76.8, +15.7] | 94 / 19 | -1.4 [-11.0, +6.1] | -29.1 [-81.5, +22.6] | 0.307 / 0.179 | 0.815 / 0.544 | -42.5 [-100.0, +15.0] | -7.1 [-18.8, +2.2] | **STAYS_REFUSED** |
| LINE+THIN | tennis | set_games | OVER/UNDER | 207 / 142 | 0.839 | 0.812 | -2.8 [-8.2, +2.2] | 5399 / 1105 | +0.2 [-1.0, +1.5] | -3.0 [-8.6, +1.9] | 0.153 / 0.153 | 0.484 / 0.483 | -8.0 [-14.0, -2.3] | -5.4 [-6.8, -3.8] | **STAYS_REFUSED** |
| MODE | football | cards | OVER/UNDER | 181 / 167 | 0.760 | 0.713 | -4.7 [-11.6, +1.8] | 2063 / 1049 | -0.3 [-2.1, +1.8] | -4.4 [-11.6, +2.3] | 0.203 / 0.169 | 0.596 / 0.518 | -11.3 [-20.0, -2.8] | -5.7 [-8.1, -3.2] | **INCONCLUSIVE** |
| MODE | football | corners | OVER/UNDER | 1289 / 834 | 0.767 | 0.794 | +2.8 [+0.2, +5.1] | 15667 / 2235 | +0.9 [+0.1, +1.8] | +1.8 [-0.7, +4.4] | 0.162 / 0.154 | 0.503 / 0.484 | -1.3 [-4.5, +1.6] | -3.1 [-4.1, -2.0] | **PASS** |
| MODE | football | goal_kicks | UNDER | 2 / 2 | 0.709 | 1.000 | +29.1 [+28.6, +29.6] | 1 / 1 | +29.7 [+29.7, +29.7] | -0.6 [-1.1, -0.1] | 0.085 / 0.088 | 0.344 / 0.352 | +74.5 [+72.0, +77.0] | +78.0 [+78.0, +78.0] | **INCONCLUSIVE** |
| MODE | football | goals | OVER/UNDER | 1841 / 1548 | 0.763 | 0.774 | +1.1 [-0.8, +3.2] | 25025 / 6402 | +0.8 [+0.2, +1.3] | +0.4 [-1.8, +2.5] | 0.174 / 0.158 | 0.531 / 0.494 | -4.7 [-7.1, -2.2] | -4.8 [-5.5, -4.2] | **PASS** |
| MODE | football | offsides | OVER/UNDER | 43 / 42 | 0.755 | 0.791 | +3.6 [-11.1, +14.6] | 568 / 397 | +5.0 [+1.6, +8.5] | -1.5 [-14.8, +10.5] | 0.169 / 0.145 | 0.522 / 0.465 | -2.0 [-20.1, +11.5] | -0.6 [-4.8, +3.6] | **INCONCLUSIVE** |
| MODE | football | saves | OVER/UNDER | 92 / 89 | 0.745 | 0.652 | -9.3 [-19.4, -0.1] | 1033 / 624 | -2.2 [-5.1, +1.0] | -7.2 [-17.3, +3.2] | 0.235 / 0.195 | 0.668 / 0.579 | -18.6 [-31.6, -7.2] | -8.6 [-12.3, -4.6] | **INCONCLUSIVE** |
| MODE | football | shots | OVER/UNDER | 504 / 305 | 0.754 | 0.790 | +3.5 [-1.6, +8.1] | 3649 / 833 | +0.9 [-0.9, +2.7] | +2.6 [-2.5, +7.3] | 0.168 / 0.169 | 0.520 / 0.519 | -0.2 [-6.5, +5.7] | -4.4 [-6.7, -2.1] | **PASS** |
| MODE | tennis | games | OVER/UNDER | 412 / 336 | 0.711 | 0.721 | +1.0 [-3.7, +5.9] | 1665 / 956 | +0.9 [-1.7, +3.3] | +0.1 [-5.6, +5.7] | 0.198 / 0.179 | 0.584 / 0.543 | -4.3 [-10.5, +2.3] | -4.0 [-7.5, -1.0] | **PASS** |
| MODE | tennis | serve | OVER/UNDER | 39 / 18 | 0.773 | 0.872 | +9.8 [-4.6, +19.0] | 94 / 19 | -1.4 [-10.6, +6.9] | +11.3 [-2.2, +22.4] | 0.126 / 0.179 | 0.426 / 0.544 | +7.6 [-10.0, +19.1] | -7.1 [-18.6, +3.0] | **INCONCLUSIVE** |
| MODE | tennis | set_games | OVER/UNDER | 1040 / 693 | 0.784 | 0.792 | +0.8 [-1.9, +3.7] | 5399 / 1105 | +0.2 [-1.0, +1.5] | +0.6 [-2.4, +3.5] | 0.162 / 0.153 | 0.503 / 0.483 | -4.4 [-7.9, -1.0] | -5.4 [-6.8, -3.9] | **PASS** |
| MODE | tennis | sets | UNDER | 51 / 51 | 0.655 | 0.588 | -6.7 [-20.4, +5.5] | 484 / 474 | +1.8 [-2.3, +5.7] | -8.5 [-23.3, +5.2] | 0.243 / 0.206 | 0.679 / 0.601 | -16.4 [-35.9, +1.3] | -4.3 [-10.0, +1.2] | **INCONCLUSIVE** |
| MODE+THIN | football | cards | OVER/UNDER | 22 / 22 | 0.771 | 0.773 | +0.2 [-18.0, +15.8] | 2063 / 1049 | -0.3 [-2.4, +1.9] | +0.5 [-19.0, +17.9] | 0.177 / 0.169 | 0.537 / 0.518 | -4.3 [-27.5, +15.4] | -5.7 [-8.4, -3.1] | **STAYS_REFUSED** |
| MODE+THIN | football | corners | OVER/UNDER | 288 / 206 | 0.766 | 0.743 | -2.3 [-8.5, +3.3] | 15667 / 2235 | +0.9 [+0.1, +1.8] | -3.2 [-9.2, +2.6] | 0.189 / 0.154 | 0.566 / 0.484 | -8.0 [-15.9, -0.7] | -3.1 [-4.0, -2.0] | **STAYS_REFUSED** |
| MODE+THIN | football | goals | OVER/UNDER | 30 / 26 | 0.788 | 0.867 | +7.9 [-7.4, +19.4] | 25025 / 6402 | +0.8 [+0.2, +1.4] | +7.1 [-9.0, +18.3] | 0.135 / 0.158 | 0.453 / 0.494 | +6.4 [-11.4, +20.2] | -4.8 [-5.5, -4.1] | **STAYS_REFUSED** |
| MODE+THIN | football | offsides | OVER/UNDER | 9 / 9 | 0.759 | 0.778 | +1.9 [-31.6, +25.0] | 568 / 397 | +5.0 [+1.7, +8.6] | -3.1 [-34.8, +21.3] | 0.177 / 0.145 | 0.541 / 0.465 | -2.3 [-44.2, +28.6] | -0.6 [-4.8, +3.8] | **STAYS_REFUSED** |
| MODE+THIN | football | saves | OVER/UNDER | 20 / 18 | 0.753 | 0.850 | +9.7 [-8.9, +25.0] | 1033 / 624 | -2.2 [-5.4, +0.7] | +11.9 [-8.0, +27.2] | 0.148 / 0.195 | 0.483 / 0.579 | +5.7 [-16.7, +23.7] | -8.6 [-12.6, -5.1] | **STAYS_REFUSED** |
| MODE+THIN | football | shots | OVER/UNDER | 146 / 113 | 0.762 | 0.705 | -5.7 [-13.9, +2.5] | 3649 / 833 | +0.9 [-0.9, +2.8] | -6.6 [-15.6, +2.2] | 0.205 / 0.169 | 0.599 / 0.519 | -11.2 [-22.1, -0.4] | -4.4 [-6.6, -2.0] | **STAYS_REFUSED** |
| MODE+THIN | tennis | games | OVER/UNDER | 41 / 33 | 0.775 | 0.854 | +7.9 [-6.9, +18.9] | 1665 / 956 | +0.9 [-1.6, +3.3] | +7.0 [-6.8, +18.2] | 0.131 / 0.179 | 0.435 / 0.543 | +4.1 [-14.0, +18.3] | -4.0 [-7.1, -0.9] | **STAYS_REFUSED** |
| MODE+THIN | tennis | serve | UNDER | 1 / 1 | 0.730 | 1.000 | +27.0 [+27.0, +27.0] | 35 / 14 | -12.7 [-26.4, +0.2] | +39.7 [+26.8, +54.0] | 0.073 / 0.246 | 0.315 / 0.703 | +29.0 [+29.0, +29.0] | -20.1 [-36.0, -4.6] | **STAYS_REFUSED** |
| MODE+THIN | tennis | set_games | OVER/UNDER | 78 / 55 | 0.793 | 0.782 | -1.1 [-11.2, +7.8] | 5399 / 1105 | +0.2 [-0.9, +1.5] | -1.3 [-11.4, +7.7] | 0.163 / 0.153 | 0.501 / 0.483 | -6.1 [-18.7, +4.8] | -5.4 [-6.8, -3.8] | **STAYS_REFUSED** |

### 2c. Dni rozliczone jak 2a - wg rynku (klucz przełącznika), tylko LINE / MODE jako jedyna bramka

| bramka | sport | rodzina | kier. | n / mecze | pewność | zreal. | FIRED zreal.-pewn. (pp) | KEPT n / mecze | KEPT zreal.-pewn. (pp) | FIRED-KEPT (pp) | Brier F / K | LL F / K | ROI F % | ROI K % | werdykt |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| LINE | football | cards_points_for | OVER/UNDER | 75 / 72 | 0.816 | 0.840 | +2.4 [-6.1, +10.0] | 401 / 298 | -1.0 [-5.0, +3.0] | +3.4 [-5.9, +11.8] | 0.124 / 0.166 | 0.407 / 0.511 | -3.3 [-13.7, +5.7] | -7.1 [-12.1, -2.4] | **INCONCLUSIVE** |
| LINE | football | cards_points_total | OVER/UNDER | 22 / 20 | 0.833 | 0.864 | +3.1 [-14.2, +16.3] | 752 / 560 | +1.1 [-1.9, +4.2] | +2.0 [-17.2, +15.5] | 0.119 / 0.163 | 0.393 / 0.505 | +1.0 [-21.0, +17.0] | -4.6 [-8.3, -0.7] | **INCONCLUSIVE** |
| LINE | football | corners_1h_for | OVER/UNDER | 144 / 124 | 0.808 | 0.819 | +1.2 [-5.3, +6.8] | 609 / 380 | +0.4 [-3.0, +3.6] | +0.8 [-6.0, +7.3] | 0.143 / 0.167 | 0.456 / 0.515 | -3.8 [-11.5, +3.0] | -5.3 [-9.5, -1.3] | **PASS** |
| LINE | football | corners_1h_total | OVER/UNDER | 66 / 62 | 0.826 | 0.848 | +2.2 [-6.4, +10.3] | 1792 / 967 | -0.3 [-2.2, +1.4] | +2.5 [-6.8, +10.4] | 0.126 / 0.165 | 0.417 / 0.511 | -2.3 [-12.3, +7.3] | -5.5 [-7.8, -3.4] | **INCONCLUSIVE** |
| LINE | football | corners_2h_for | OVER/UNDER | 98 / 81 | 0.814 | 0.745 | -7.0 [-16.2, +1.5] | 338 / 173 | -4.0 [-8.6, +0.6] | -3.0 [-13.5, +6.5] | 0.189 / 0.185 | 0.565 / 0.555 | -14.3 [-25.3, -4.3] | -11.2 [-16.9, -5.6] | **INCONCLUSIVE** |
| LINE | football | corners_2h_total | OVER/UNDER | 27 / 25 | 0.858 | 0.926 | +6.8 [-4.7, +14.7] | 806 / 259 | +2.5 [-0.4, +5.3] | +4.3 [-7.6, +13.1] | 0.075 / 0.142 | 0.291 / 0.456 | +4.6 [-8.3, +13.4] | -0.8 [-4.3, +2.5] | **INCONCLUSIVE** |
| LINE | football | corners_for | OVER/UNDER | 437 / 304 | 0.826 | 0.808 | -1.8 [-6.2, +2.7] | 1613 / 632 | -1.2 [-3.4, +1.2] | -0.6 [-5.7, +3.8] | 0.152 / 0.166 | 0.481 / 0.512 | -6.4 [-11.6, -1.1] | -6.6 [-9.3, -3.7] | **INCONCLUSIVE** |
| LINE | football | corners_total | OVER/UNDER | 208 / 167 | 0.858 | 0.909 | +5.1 [+0.9, +9.0] | 4198 / 1242 | +1.5 [-0.0, +2.9] | +3.6 [-1.2, +7.7] | 0.085 / 0.148 | 0.312 / 0.470 | +3.4 [-1.5, +8.2] | -1.6 [-3.5, +0.1] | **PASS** |
| LINE | football | goals_1h_for | OVER/UNDER | 245 / 234 | 0.841 | 0.820 | -2.0 [-7.1, +2.4] | 702 / 634 | +0.4 [-2.2, +3.1] | -2.4 [-7.6, +3.0] | 0.146 / 0.146 | 0.467 / 0.465 | -6.1 [-12.0, -1.1] | -3.8 [-7.0, -0.7] | **INCONCLUSIVE** |
| LINE | football | goals_1h_total | OVER/UNDER | 70 / 70 | 0.860 | 0.786 | -7.4 [-17.3, +1.2] | 2767 / 2128 | +1.1 [-0.2, +2.4] | -8.5 [-18.5, +0.7] | 0.167 / 0.154 | 0.513 / 0.483 | -11.9 [-23.3, -1.9] | -4.2 [-5.9, -2.6] | **INCONCLUSIVE** |
| LINE | football | goals_2h_for | OVER/UNDER | 187 / 179 | 0.818 | 0.786 | -3.2 [-8.7, +2.6] | 835 / 688 | +2.2 [-0.3, +4.6] | -5.4 [-11.5, +0.7] | 0.171 / 0.143 | 0.529 / 0.459 | -8.8 [-15.3, -2.1] | -3.2 [-6.2, -0.4] | **INCONCLUSIVE** |
| LINE | football | goals_2h_total | OVER/UNDER | 106 / 106 | 0.830 | 0.887 | +5.7 [-0.1, +11.3] | 3941 / 2643 | +0.2 [-1.0, +1.3] | +5.5 [-1.5, +11.0] | 0.100 / 0.162 | 0.354 / 0.504 | +1.3 [-5.3, +7.9] | -5.9 [-7.3, -4.6] | **PASS** |
| LINE | football | goals_for | OVER/UNDER | 641 / 606 | 0.814 | 0.816 | +0.2 [-2.8, +3.3] | 2679 / 1817 | +1.0 [-0.6, +2.5] | -0.8 [-4.0, +2.5] | 0.149 / 0.156 | 0.475 / 0.489 | -5.4 [-8.9, -1.8] | -4.8 [-6.6, -3.0] | **PASS** |
| LINE | football | goals_total | OVER/UNDER | 114 / 112 | 0.834 | 0.825 | -1.0 [-8.3, +5.3] | 4645 / 3446 | +0.9 [-0.3, +2.1] | -1.9 [-9.5, +5.1] | 0.142 / 0.161 | 0.453 / 0.503 | -5.9 [-14.2, +1.0] | -5.0 [-6.5, -3.6] | **PASS** |
| LINE | football | offsides_for | OVER/UNDER | 26 / 25 | 0.789 | 0.923 | +13.4 [+1.0, +21.7] | 120 / 95 | +10.1 [+3.7, +15.3] | +3.2 [-10.0, +13.8] | 0.089 / 0.116 | 0.335 / 0.399 | +11.1 [-4.7, +21.7] | +6.0 [-2.2, +12.4] | **INCONCLUSIVE** |
| LINE | football | offsides_total | UNDER | 1 / 1 | 0.798 | 1.000 | +20.2 [+20.2, +20.2] | 152 / 137 | +3.8 [-2.6, +9.7] | +16.4 [+11.0, +22.5] | 0.041 / 0.149 | 0.226 / 0.474 | +14.0 [+14.0, +14.0] | -1.7 [-9.6, +5.5] | **INCONCLUSIVE** |
| LINE | football | saves_1h_total | UNDER | 1 / 1 | 0.750 | 0.000 | -75.0 [-75.0, -75.0] | 56 / 56 | +2.7 [-7.8, +12.5] | -77.7 [-87.9, -68.1] | 0.563 / 0.162 | 1.388 / 0.503 | -100.0 [-100.0, -100.0] | -3.2 [-16.5, +9.0] | **INCONCLUSIVE** |
| LINE | football | saves_for | OVER/UNDER | 61 / 56 | 0.771 | 0.754 | -1.7 [-14.4, +10.0] | 210 / 171 | -0.1 [-6.5, +5.3] | -1.6 [-14.8, +10.9] | 0.191 / 0.188 | 0.577 / 0.566 | -7.6 [-23.7, +6.8] | -6.9 [-14.7, -0.1] | **INCONCLUSIVE** |
| LINE | football | saves_total | OVER | 1 / 1 | 0.760 | 1.000 | +24.0 [+24.0, +24.0] | 103 / 88 | -3.0 [-12.4, +6.2] | +27.0 [+18.5, +37.0] | 0.057 / 0.198 | 0.274 / 0.586 | +22.0 [+22.0, +22.0] | -9.7 [-21.1, +1.7] | **INCONCLUSIVE** |
| LINE | football | shots_for | OVER/UNDER | 90 / 66 | 0.765 | 0.711 | -5.4 [-16.9, +5.0] | 292 / 190 | +0.9 [-4.7, +6.4] | -6.3 [-18.4, +5.5] | 0.210 / 0.182 | 0.615 / 0.551 | -11.7 [-26.2, +1.5] | -4.2 [-11.3, +2.9] | **INCONCLUSIVE** |
| LINE | football | shots_on_target_for | OVER/UNDER | 125 / 105 | 0.809 | 0.824 | +1.5 [-6.0, +8.0] | 462 / 280 | +3.0 [-1.0, +6.6] | -1.5 [-9.6, +5.8] | 0.141 / 0.146 | 0.452 / 0.464 | -5.0 [-13.8, +2.8] | -3.0 [-8.0, +1.3] | **PASS** |
| LINE | football | shots_on_target_total | OVER/UNDER | 21 / 19 | 0.848 | 0.762 | -8.7 [-28.0, +10.0] | 886 / 457 | +1.0 [-2.2, +4.3] | -9.6 [-30.9, +9.2] | 0.175 / 0.161 | 0.525 / 0.501 | -15.0 [-37.5, +6.6] | -4.7 [-8.5, -0.6] | **INCONCLUSIVE** |
| LINE | football | shots_total | OVER | 2 / 2 | 0.768 | 1.000 | +23.2 [+22.3, +24.2] | 371 / 218 | +4.3 [-1.4, +9.4] | +18.9 [+13.6, +25.2] | 0.054 / 0.163 | 0.264 / 0.507 | +22.0 [+22.0, +22.0] | +1.4 [-5.9, +7.9] | **INCONCLUSIVE** |
| LINE | tennis | aces_for | OVER | 3 / 3 | 0.799 | 0.667 | -13.3 [-76.3, +19.4] | 1 / 1 | -70.5 [-70.5, -70.5] | +57.2 [-5.8, +89.9] | 0.217 / 0.497 | 0.615 / 1.220 | -20.7 [-100.0, +21.0] | -100.0 [-100.0, -100.0] | **INCONCLUSIVE** |
| LINE | tennis | double_faults_for | UNDER | 2 / 2 | 0.752 | 1.000 | +24.8 [+24.1, +25.5] | 6 / 6 | -10.8 [-43.5, +21.8] | +35.6 [+3.4, +78.2] | 0.061 / 0.212 | 0.285 / 0.601 | +27.0 [+24.0, +30.0] | -18.8 [-62.0, +23.0] | **INCONCLUSIVE** |
| LINE | tennis | double_faults_set1_for | UNDER | 2 / 2 | 0.838 | 1.000 | +16.2 [+15.7, +16.6] | 4 / 4 | -29.0 [-80.6, +22.6] | +45.1 [-8.0, +98.4] | 0.026 / 0.352 | 0.176 / 0.962 | +15.0 [+14.0, +16.0] | -38.8 [-100.0, +22.5] | **INCONCLUSIVE** |
| LINE | tennis | games_set1_total | OVER/UNDER | 113 / 102 | 0.835 | 0.876 | +4.1 [-2.4, +9.8] | 1525 / 767 | +1.4 [-0.6, +3.4] | +2.7 [-5.2, +9.1] | 0.106 / 0.147 | 0.366 / 0.467 | -0.7 [-8.4, +6.0] | -4.3 [-6.7, -2.0] | **PASS** |
| LINE | tennis | games_set2_total | OVER/UNDER | 117 / 108 | 0.841 | 0.795 | -4.6 [-12.3, +2.6] | 1296 / 771 | +1.2 [-1.0, +3.5] | -5.8 [-14.5, +1.8] | 0.161 / 0.148 | 0.497 / 0.472 | -9.6 [-18.2, -1.1] | -3.9 [-6.5, -1.2] | **INCONCLUSIVE** |
| LINE | tennis | games_total | OVER | 2 / 2 | 0.793 | 0.000 | -79.3 [-80.6, -78.1] | 79 / 70 | +1.6 [-10.2, +12.7] | -81.0 [-92.3, -69.5] | 0.630 / 0.206 | 1.578 / 0.601 | -100.0 [-100.0, -100.0] | -4.3 [-21.0, +11.0] | **INCONCLUSIVE** |
| LINE | tennis | games_won_for | OVER/UNDER | 343 / 295 | 0.765 | 0.773 | +0.8 [-4.4, +6.2] | 1390 / 919 | +0.1 [-2.3, +2.5] | +0.7 [-5.3, +6.0] | 0.175 / 0.174 | 0.535 / 0.531 | -4.0 [-10.4, +2.6] | -5.2 [-8.2, -2.3] | **PASS** |
| LINE | tennis | games_won_set1_for | OVER/UNDER | 529 / 436 | 0.836 | 0.851 | +1.5 [-1.7, +4.4] | 1401 / 717 | -0.1 [-2.4, +2.1] | +1.6 [-2.3, +5.4] | 0.125 / 0.153 | 0.415 / 0.482 | -3.1 [-6.7, +0.2] | -5.4 [-8.1, -2.8] | **PASS** |
| LINE | tennis | games_won_set2_for | OVER/UNDER | 426 / 350 | 0.833 | 0.854 | +2.1 [-1.3, +5.5] | 1177 / 662 | -1.9 [-4.7, +0.6] | +4.1 [-0.0, +8.2] | 0.123 / 0.167 | 0.410 / 0.515 | -2.9 [-6.8, +1.0] | -8.3 [-11.6, -5.3] | **PASS** |
| LINE | tennis | serve_points_set2_for | OVER | 1 / 1 | 0.714 | 1.000 | +28.6 [+28.6, +28.6] | 6 / 5 | -26.8 [-64.3, +24.4] | +55.4 [+3.2, +94.7] | 0.082 / 0.323 | 0.337 / 0.867 | +29.0 [+29.0, +29.0] | -37.8 [-83.9, +25.6] | **INCONCLUSIVE** |
| LINE | tennis | sets_total | UNDER | 1 / 1 | 0.709 | 0.000 | -70.9 [-70.9, -70.9] | 484 / 474 | +1.8 [-2.1, +5.9] | -72.7 [-77.1, -68.7] | 0.503 / 0.206 | 1.234 / 0.601 | -100.0 [-100.0, -100.0] | -4.3 [-9.7, +1.3] | **INCONCLUSIVE** |
| MODE | football | cards_points_for | OVER/UNDER | 23 / 23 | 0.763 | 0.652 | -11.1 [-28.8, +6.9] | 401 / 298 | -1.0 [-5.0, +3.0] | -10.1 [-29.5, +8.9] | 0.223 / 0.166 | 0.633 / 0.511 | -21.3 [-44.4, +1.9] | -7.1 [-11.9, -2.2] | **INCONCLUSIVE** |
| MODE | football | cards_points_total | OVER/UNDER | 48 / 48 | 0.741 | 0.667 | -7.5 [-21.0, +4.4] | 752 / 560 | +1.1 [-2.0, +4.0] | -8.5 [-22.1, +4.5] | 0.222 / 0.163 | 0.635 / 0.505 | -15.7 [-33.0, -0.1] | -4.6 [-8.5, -1.0] | **INCONCLUSIVE** |
| MODE | football | corners_1h_for | OVER/UNDER | 39 / 39 | 0.768 | 0.667 | -10.1 [-24.7, +3.3] | 609 / 380 | +0.4 [-3.4, +4.0] | -10.5 [-26.6, +4.1] | 0.226 / 0.167 | 0.647 / 0.515 | -20.2 [-37.8, -3.7] | -5.3 [-10.0, -1.0] | **INCONCLUSIVE** |
| MODE | football | corners_1h_total | OVER/UNDER | 112 / 110 | 0.770 | 0.848 | +7.8 [+0.2, +14.3] | 1792 / 967 | -0.3 [-2.2, +1.5] | +8.1 [+1.4, +14.9] | 0.138 / 0.165 | 0.453 / 0.511 | +4.6 [-4.6, +12.6] | -5.5 [-7.8, -3.2] | **PASS** |
| MODE | football | corners_2h_for | OVER/UNDER | 18 / 18 | 0.762 | 0.778 | +1.6 [-19.9, +19.3] | 338 / 173 | -4.0 [-8.6, +1.0] | +5.6 [-17.7, +25.3] | 0.178 / 0.185 | 0.543 / 0.555 | -5.2 [-30.9, +16.5] | -11.2 [-16.8, -5.1] | **INCONCLUSIVE** |
| MODE | football | corners_2h_total | OVER/UNDER | 31 / 28 | 0.753 | 0.677 | -7.5 [-23.8, +7.9] | 806 / 259 | +2.5 [-0.6, +5.7] | -10.1 [-28.1, +5.0] | 0.212 / 0.142 | 0.609 / 0.456 | -16.0 [-36.7, +3.4] | -0.8 [-4.6, +2.9] | **INCONCLUSIVE** |
| MODE | football | corners_for | OVER/UNDER | 109 / 94 | 0.770 | 0.752 | -1.8 [-10.5, +6.4] | 1613 / 632 | -1.2 [-3.4, +1.0] | -0.6 [-9.4, +7.8] | 0.181 / 0.166 | 0.543 / 0.512 | -7.8 [-19.0, +2.4] | -6.6 [-9.2, -4.0] | **INCONCLUSIVE** |
| MODE | football | corners_total | OVER/UNDER | 276 / 219 | 0.759 | 0.801 | +4.2 [-1.6, +9.5] | 4198 / 1242 | +1.5 [+0.2, +3.0] | +2.7 [-3.1, +8.1] | 0.160 / 0.148 | 0.501 / 0.470 | +1.3 [-6.1, +7.9] | -1.6 [-3.2, +0.2] | **PASS** |
| MODE | football | goals_1h_for | OVER | 5 / 5 | 0.722 | 0.600 | -12.2 [-52.4, +27.9] | 20 / 20 | -4.5 [-24.8, +14.7] | -7.7 [-67.8, +37.8] | 0.257 / 0.208 | 0.712 / 0.607 | -20.6 [-74.0, +32.8] | -11.5 [-37.3, +13.2] | **INCONCLUSIVE** |
| MODE | football | goals_1h_total | OVER/UNDER | 151 / 151 | 0.736 | 0.795 | +5.9 [-0.1, +12.0] | 2767 / 2128 | +1.1 [-0.3, +2.5] | +4.8 [-2.2, +11.3] | 0.164 / 0.154 | 0.511 / 0.483 | +0.8 [-6.9, +8.5] | -4.2 [-5.9, -2.5] | **PASS** |
| MODE | football | goals_2h_for | OVER/UNDER | 15 / 15 | 0.741 | 0.600 | -14.1 [-39.8, +11.8] | 835 / 688 | +2.2 [-0.3, +4.7] | -16.3 [-41.7, +9.9] | 0.251 / 0.143 | 0.696 / 0.459 | -25.5 [-57.9, +7.1] | -3.2 [-6.2, -0.3] | **INCONCLUSIVE** |
| MODE | football | goals_2h_total | OVER/UNDER | 199 / 199 | 0.767 | 0.759 | -0.8 [-7.2, +5.4] | 3941 / 2643 | +0.2 [-0.9, +1.3] | -1.0 [-7.0, +5.0] | 0.185 / 0.162 | 0.559 / 0.504 | -7.7 [-15.4, -0.2] | -5.9 [-7.3, -4.6] | **PASS** |
| MODE | football | goals_for | OVER/UNDER | 124 / 120 | 0.763 | 0.774 | +1.1 [-6.8, +8.5] | 2679 / 1817 | +1.0 [-0.5, +2.5] | +0.2 [-7.4, +7.3] | 0.175 / 0.156 | 0.535 / 0.489 | -5.3 [-14.8, +3.7] | -4.8 [-6.6, -3.0] | **PASS** |
| MODE | football | goals_total | OVER/UNDER | 277 / 277 | 0.758 | 0.755 | -0.3 [-5.7, +4.5] | 4645 / 3446 | +0.9 [-0.2, +2.0] | -1.2 [-6.6, +3.7] | 0.184 / 0.161 | 0.553 / 0.503 | -7.4 [-13.9, -1.4] | -5.0 [-6.3, -3.7] | **PASS** |
| MODE | football | offsides_for | OVER/UNDER | 8 / 8 | 0.748 | 0.875 | +12.7 [-12.1, +25.9] | 120 / 95 | +10.1 [+3.9, +15.9] | +2.6 [-23.5, +19.5] | 0.121 / 0.116 | 0.414 / 0.399 | +10.9 [-21.2, +27.9] | +6.0 [-1.6, +13.1] | **INCONCLUSIVE** |
| MODE | football | offsides_total | OVER/UNDER | 10 / 10 | 0.755 | 0.700 | -5.5 [-35.7, +22.7] | 257 / 240 | +4.0 [-1.0, +8.4] | -9.5 [-41.0, +20.2] | 0.211 / 0.153 | 0.617 / 0.482 | -14.5 [-51.2, +19.5] | -2.1 [-8.1, +3.5] | **INCONCLUSIVE** |
| MODE | football | saves_1h_total | OVER | 5 / 5 | 0.744 | 1.000 | +25.6 [+24.4, +26.8] | 21 / 21 | -5.0 [-24.5, +13.6] | +30.5 [+11.5, +50.9] | 0.066 / 0.209 | 0.295 / 0.613 | +22.8 [+21.0, +24.6] | -14.0 [-37.0, +8.2] | **INCONCLUSIVE** |
| MODE | football | saves_for | OVER/UNDER | 18 / 18 | 0.743 | 0.667 | -7.7 [-35.0, +14.6] | 210 / 171 | -0.1 [-6.3, +6.0] | -7.5 [-34.0, +15.9] | 0.231 / 0.188 | 0.660 / 0.566 | -16.9 [-51.1, +10.6] | -6.9 [-14.7, +0.5] | **INCONCLUSIVE** |
| MODE | football | saves_total | OVER/UNDER | 23 / 22 | 0.740 | 0.565 | -17.5 [-37.2, +2.2] | 286 / 250 | -3.8 [-9.9, +1.8] | -13.6 [-36.3, +6.6] | 0.282 / 0.203 | 0.773 / 0.598 | -28.9 [-53.7, -4.4] | -10.9 [-18.4, -4.0] | **INCONCLUSIVE** |
| MODE | football | shots_for | OVER/UNDER | 48 / 38 | 0.747 | 0.792 | +4.5 [-9.1, +16.9] | 292 / 190 | +0.9 [-4.9, +6.0] | +3.6 [-11.3, +17.5] | 0.170 / 0.182 | 0.525 / 0.551 | -0.4 [-17.6, +15.3] | -4.2 [-11.5, +2.3] | **INCONCLUSIVE** |
| MODE | football | shots_on_target_1h_total | OVER/UNDER | 7 / 7 | 0.720 | 0.571 | -14.9 [-57.0, +14.2] | 43 / 43 | -12.3 [-28.3, +1.9] | -2.6 [-44.1, +41.2] | 0.269 / 0.253 | 0.737 / 0.704 | -26.9 [-81.6, +10.1] | -23.0 [-43.5, -4.8] | **INCONCLUSIVE** |
| MODE | football | shots_on_target_for | OVER/UNDER | 22 / 20 | 0.775 | 0.864 | +8.8 [-9.4, +21.5] | 462 / 280 | +3.0 [-0.5, +6.7] | +5.8 [-10.4, +18.2] | 0.121 / 0.146 | 0.407 / 0.464 | +4.9 [-17.8, +20.3] | -3.0 [-7.4, +1.4] | **INCONCLUSIVE** |
| MODE | football | shots_on_target_total | OVER/UNDER | 67 / 57 | 0.755 | 0.821 | +6.6 [-4.4, +16.3] | 886 / 457 | +1.0 [-2.3, +4.1] | +5.6 [-5.8, +15.5] | 0.148 / 0.161 | 0.473 / 0.501 | +1.8 [-11.8, +13.9] | -4.7 [-8.6, -0.9] | **INCONCLUSIVE** |
| MODE | football | shots_total | OVER/UNDER | 98 / 64 | 0.748 | 0.827 | +7.8 [-1.9, +16.8] | 598 / 346 | +0.2 [-4.0, +4.7] | +7.6 [-3.5, +17.5] | 0.149 / 0.186 | 0.476 / 0.557 | +5.4 [-7.2, +16.4] | -4.8 [-10.3, +0.7] | **INCONCLUSIVE** |
| MODE | tennis | aces_for | OVER/UNDER | 7 / 5 | 0.785 | 1.000 | +21.5 [+18.6, +26.4] | 2 / 2 | -26.4 [-70.5, +17.8] | +47.8 [+1.9, +96.6] | 0.049 / 0.264 | 0.244 / 0.708 | +25.9 [+16.1, +45.5] | -43.5 [-100.0, +13.0] | **INCONCLUSIVE** |
| MODE | tennis | aces_set1_for | OVER/UNDER | 2 / 2 | 0.762 | 1.000 | +23.8 [+22.3, +25.4] | 8 / 6 | +21.8 [+19.3, +25.0] | +2.0 [-1.7, +5.5] | 0.057 / 0.052 | 0.272 / 0.249 | +25.0 [+24.0, +26.0] | +20.6 [+16.9, +25.4] | **INCONCLUSIVE** |
| MODE | tennis | aces_set1_total | OVER | 1 / 1 | 0.727 | 1.000 | +27.3 [+27.3, +27.3] | 1 / 1 | +28.4 [+28.4, +28.4] | -1.1 [-1.1, -1.1] | 0.074 / 0.081 | 0.319 / 0.335 | +24.0 [+24.0, +24.0] | +29.0 [+29.0, +29.0] | **INCONCLUSIVE** |
| MODE | tennis | aces_set2_for | OVER/UNDER | 8 / 7 | 0.765 | 0.875 | +11.0 [-19.9, +25.3] | 4 / 4 | +23.6 [+18.4, +27.9] | -12.6 [-43.2, +5.9] | 0.124 / 0.058 | 0.421 / 0.271 | +8.0 [-30.0, +26.6] | +23.8 [+15.5, +30.5] | **INCONCLUSIVE** |
| MODE | tennis | aces_set2_total | UNDER | 1 / 1 | 0.716 | 1.000 | +28.4 [+28.4, +28.4] | 0 / 0 | - | - | 0.081 / nan | 0.334 / nan | +29.0 [+29.0, +29.0] | - | **INCONCLUSIVE** |
| MODE | tennis | double_faults_for | OVER | 5 / 5 | 0.779 | 0.600 | -17.9 [-58.7, +22.9] | 7 / 6 | +8.9 [-24.3, +23.9] | -26.8 [-78.3, +31.4] | 0.275 / 0.119 | 0.765 / 0.403 | -26.8 [-76.6, +23.0] | +4.9 [-38.2, +24.1] | **INCONCLUSIVE** |
| MODE | tennis | double_faults_set1_for | OVER/UNDER | 4 / 4 | 0.806 | 1.000 | +19.4 [+16.5, +22.4] | 10 / 9 | -9.8 [-46.7, +19.9] | +29.2 [-0.9, +63.8] | 0.039 / 0.237 | 0.217 / 0.699 | +16.5 [+10.5, +22.5] | -15.2 [-58.9, +18.8] | **INCONCLUSIVE** |
| MODE | tennis | double_faults_set1_total | UNDER | 1 / 1 | 0.838 | 0.000 | -83.8 [-83.8, -83.8] | 1 / 1 | +19.0 [+19.0, +19.0] | -102.9 [-102.9, -102.9] | 0.703 / 0.036 | 1.821 / 0.211 | -100.0 [-100.0, -100.0] | +20.0 [+20.0, +20.0] | **INCONCLUSIVE** |
| MODE | tennis | double_faults_set2_for | OVER | 4 / 4 | 0.767 | 0.750 | -1.7 [-50.3, +26.4] | 5 / 5 | +17.8 [+14.8, +21.0] | -19.5 [-68.3, +9.5] | 0.183 / 0.033 | 0.546 / 0.197 | -9.3 [-69.2, +26.0] | +14.6 [+9.8, +20.0] | **INCONCLUSIVE** |
| MODE | tennis | double_faults_set2_total | OVER | 1 / 1 | 0.734 | 1.000 | +26.6 [+26.6, +26.6] | 3 / 3 | -14.7 [-77.8, +16.9] | +41.3 [+9.7, +104.3] | 0.071 / 0.220 | 0.309 / 0.623 | +29.0 [+29.0, +29.0] | -22.3 [-100.0, +18.0] | **INCONCLUSIVE** |
| MODE | tennis | double_faults_total | OVER | 3 / 3 | 0.761 | 1.000 | +23.9 [+20.6, +27.4] | 1 / 1 | +23.7 [+23.7, +23.7] | +0.3 [-3.1, +3.7] | 0.058 / 0.056 | 0.274 / 0.270 | +24.7 [+22.0, +27.0] | +27.0 [+27.0, +27.0] | **INCONCLUSIVE** |
| MODE | tennis | games_set1_total | OVER/UNDER | 382 / 308 | 0.787 | 0.812 | +2.5 [-2.1, +6.5] | 1525 / 767 | +1.4 [-0.6, +3.3] | +1.1 [-4.0, +5.8] | 0.150 / 0.147 | 0.474 / 0.467 | -2.6 [-8.1, +2.2] | -4.3 [-6.6, -2.1] | **PASS** |
| MODE | tennis | games_set2_total | OVER/UNDER | 323 / 280 | 0.780 | 0.755 | -2.5 [-7.6, +2.5] | 1296 / 771 | +1.2 [-1.0, +3.5] | -3.7 [-9.3, +1.8] | 0.184 / 0.148 | 0.554 / 0.472 | -8.8 [-15.2, -2.6] | -3.9 [-6.6, -1.1] | **INCONCLUSIVE** |
| MODE | tennis | games_total | OVER/UNDER | 156 / 141 | 0.636 | 0.692 | +5.6 [-1.8, +13.6] | 275 / 194 | +4.8 [-2.3, +11.2] | +0.8 [-9.8, +11.7] | 0.212 / 0.205 | 0.615 / 0.601 | +1.3 [-9.7, +13.2] | +2.1 [-8.2, +11.5] | **PASS** |
| MODE | tennis | games_won_for | OVER/UNDER | 256 / 210 | 0.757 | 0.738 | -1.9 [-7.7, +4.1] | 1390 / 919 | +0.1 [-2.5, +2.6] | -2.0 [-8.1, +4.4] | 0.190 / 0.174 | 0.565 / 0.531 | -7.7 [-15.1, -0.1] | -5.2 [-8.4, -2.2] | **INCONCLUSIVE** |
| MODE | tennis | games_won_set1_for | OVER/UNDER | 171 / 133 | 0.784 | 0.848 | +6.4 [+0.4, +12.0] | 1401 / 717 | -0.1 [-2.6, +2.1] | +6.4 [-0.2, +12.6] | 0.133 / 0.153 | 0.439 / 0.482 | +3.2 [-4.2, +10.3] | -5.4 [-8.4, -2.8] | **PASS** |
| MODE | tennis | games_won_set2_for | OVER/UNDER | 164 / 125 | 0.784 | 0.762 | -2.2 [-10.0, +5.6] | 1177 / 662 | -1.9 [-4.5, +0.6] | -0.2 [-9.3, +7.6] | 0.178 / 0.167 | 0.540 / 0.515 | -7.6 [-17.2, +2.1] | -8.3 [-11.4, -5.3] | **INCONCLUSIVE** |
| MODE | tennis | serve_points_set2_for | OVER | 1 / 1 | 0.806 | 1.000 | +19.4 [+19.4, +19.4] | 6 / 5 | -26.8 [-64.3, +24.4] | +46.2 [-5.4, +84.2] | 0.038 / 0.323 | 0.215 / 0.867 | +21.0 [+21.0, +21.0] | -37.8 [-83.9, +25.6] | **INCONCLUSIVE** |
| MODE | tennis | serve_points_set2_total | OVER | 1 / 1 | 0.735 | 1.000 | +26.5 [+26.5, +26.5] | 0 / 0 | - | - | 0.070 / nan | 0.309 / nan | +28.0 [+28.0, +28.0] | - | **INCONCLUSIVE** |
| MODE | tennis | sets_total | UNDER | 51 / 51 | 0.655 | 0.588 | -6.7 [-20.0, +5.9] | 484 / 474 | +1.8 [-2.7, +6.1] | -8.5 [-24.0, +5.9] | 0.243 / 0.206 | 0.679 / 0.601 | -16.4 [-35.9, +2.5] | -4.3 [-10.4, +1.5] | **INCONCLUSIVE** |

