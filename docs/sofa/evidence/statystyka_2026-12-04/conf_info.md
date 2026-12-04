# Gdzie pewność gubi informację statystyki — warstwa po warstwie (conf_info, 2026-12-04)

Wątek `conf_info` przebiegu „najpierw statystyka” z 2026-12-04. Tylko odczyt: baza `data/sofa.db`
otwarta w trybie `mode=ro`, bez sieci, bez etapów pipeline'u. Skrypty i wyniki leżą w
`data/stat_2026-12-04/conf_info/`. Wiersze z pewnością z `08_confidence*` / `08_refusals*` z dni
10-31..12-03 połączone z wynikiem i ceną bez marży (piłka / tenis z `sofa_settled_row`, sporty z
`settled.json`). Wynik: 1 222 328 wierszy (piłka 595 208, tenis 162 106, koszykówka 286 894,
hokej 119 229, siatkówka 39 985, CS2 18 906).

**Werdykt: nie ma przełącznika na dziś.** Informację gubi krok krzywej historii (`realised_lo95`
kubełka), prawie w całości w kubełku zbiorczym 0,00–0,60. Tam żadna noga nie może się wydrukować.
W strefie druku surowe p nie wnosi nic ponad cenę poza próbą, a pewność jest skalibrowana albo
ostrożna. Żaden kandydat nie przechodzi bramki „lepiej”.

## 0. Poprawka łączenia (sports_data)

Linia `None` w pandas staje się NaN, a NaN ≠ None w kluczu słownika, więc e0 gubił w sportach
wszystkie wiersze bez linii (winner, set_winner, 1X2, DC, exact_sets). Tutaj klucz jest
znormalizowany (`prep.py`). Liczba połączonych wierszy sportów wzrosła z 366 314 do 465 014, w
tym siatkówki z 15 037 do 39 985. Piłka i tenis łączą się przez `merge`, który paruje NaN z NaN.
Artefakty piłki i tenisa nie mają wierszy z pewnością bez linii, więc nic tam nie zginęło
(1X2, DC i DNB są w danych). Glob dni obejmuje 10-31.

## 1. Sprawdzenie liczb etapu 0 (miara e0, w próbie, CI bootstrap meczów, 200 powtórzeń)

| rodzina | surowe p | pewność | e0 (README §9) |
|---|---|---|---|
| piłka faule | 4,45 [0,56; 11,86] | 0,56 [0,01; 2,37] | 3,52 / 0,41 |
| piłka najwięcej kartek | 2,46 [0,50; 5,48] | 0,02 [0,00; 0,83] | 2,71 / 0,02 |
| piłka strzały | 2,65 [0,68; 6,76] | 0,47 [0,05; 1,59] | 2,29 / 0,41 |
| piłka rożne | 0,35 [0,05; 0,94] | 0,04 [0,00; 0,12] | 0,32 / 0,03 |
| kosz suma kwarty | 1,56 [0,02; 5,60] | 0,20 [0,00; 1,04] | 2,13 / 0,37 |
| kosz suma meczu | 1,29 [0,01; 5,10] | 0,00 [0,00; 0,36] | 1,23 / 0,00 |
| kosz suma drużyny | 0,82 [0,02; 3,17] | 0,01 [0,00; 0,15] | 0,94 / 0,00 |
| kosz przechwyty zawodnika | 4,84 [1,11; 11,06] | 1,28 [0,14; 4,45] | 4,66 / 1,20 |

Kierunek się potwierdza. Ale to miara **w próbie** (jeden parametr dopasowany na tych samych
wierszach), a więc ≥ 0 z definicji.

**Poza próbą** (krok po kroku: model cena oraz cena + x dopasowane na wszystkich wcześniejszych
dniach, ocena dnia D, dni testowe 11-10..12-03, `m0b_oos.py`) wynik na 1000 wierszy jest taki:

- **Istotne tylko w dwóch rodzinach:**
  - spalone: surowe +4,77 [+1,26; +7,95], pewność +1,05 [+0,02; +2,08];
  - faule zawodnika NBA: surowe +8,25 [+3,36; +13,32], pewność zachowuje +7,55 [+2,87; +12,13].
- **Reszta ma przedziały obejmujące zero:**
  - faule: surowe +3,76 [−4,06; +12,05], pewność −0,07;
  - najwięcej kartek: surowe +2,28 [−1,41; +6,06];
  - strzały: surowe +2,19 [−2,77; +7,10];
  - rożne: surowe −0,18 [−1,15; +0,78];
  - kosz suma meczu: surowe +1,01 [−1,37; +3,37];
  - kosz suma drużyny: surowe +0,67 [−0,59; +1,99];
  - siatkówka zwycięzca: surowe +2,40 [−2,54; +7,65].
- **Przy p ≥ 0,70 (`m0b_oos_p70.txt`):** żadna rodzina nie jest istotna.

## 2. Która warstwa gubi informację (`m1_layers.py`, miara e0, w próbie)

Kolumny:

- **„krzywa”** to wartość krokowa krzywej historii przy p, odtworzona kodem pipeline'u dla pliku
  kalibracji dnia i zegara budowy (`curves.py`). Odtworzone 84% wierszy. Pewność powyżej krzywej
  ma 0,25% wierszy (tenis 2%).
- **„zbiorczy”** to udział wierszy z p < 0,60.

| rodzina | zbiorczy | surowe | krzywa | pewność | surowe p≥0,60 | krzywa p≥0,60 | pewność p≥0,60 | surowe p≥0,70 | pewność p≥0,70 |
|---|---|---|---|---|---|---|---|---|---|
| piłka faule | 84% | 4,45 | 1,04 | 0,56 | 1,08 | 1,50 | 0,84 | – | – |
| piłka najw. kartek | 99% | 2,63 | 0,34 | 0,04 | – | – | – | – | – |
| piłka strzały | 71% | 2,68 | 0,45 | 0,48 | 1,47 | 0,67 | 0,83 | 0,03 | 0,01 |
| piłka rożne | 64% | 0,35 | 0,03 | 0,04 | 0,26 | 0,13 | 0,14 | 0,11 | 0,06 |
| piłka spalone | 71% | 3,46 | 1,21 | 0,79 | 1,45 | 1,26 | 0,04 | 2,95 | 0,54 |
| kosz suma kwarty | 82% | 1,56 | 0,20 | 0,20 | 0,10 | 0,01 | 0,18 | 0,01 | 0,00 |
| kosz suma meczu | 81% | 1,25 | 0,02 | 0,05 | 0,05 | 0,01 | 0,00 | – | – |
| kosz suma drużyny | 79% | 0,83 | 0,04 | 0,01 | 0,20 | 0,18 | 0,14 | 0,12 | 0,53 |
| siatk. zwycięzca | 62% | 3,75 | 0,96 | 0,59 | 4,29 | 3,05 | 1,91 | 2,81 | 1,30 |
| siatk. zwycięzca seta | 70% | 1,84 | 0,76 | 0,65 | 0,81 | 0,72 | 0,55 | 1,18 | 0,90 |

- **Krok krzywej gubi większość informacji.** Krzywa to schodki o krawędziach `EDGES` (0,0 / 0,60
  / 0,70 / 0,75 …, ta sama siatka w `confidence.Calibration._find` i
  `sport_confidence.SportCalibration.lookup`). Kubełek 0,00–0,60 daje jedną liczbę każdemu
  p < 0,60, np. `fouls_total|OVER` 0,3879. Od 62% do 99% wierszy tych rodzin leży w tym kubełku.
- **Dowody linii dokładają niewiele.** Przesunięcie po d i czapka pasma ujmują trochę informacji
  (faule 1,04 → 0,56, spalone 1,21 → 0,79, najwięcej kartek 0,34 → 0,04), a gdzie indziej dodają
  (strzały).
- **Brak krzywej to ten sam krok.** Wiersze bez krzywej (propsy NBA, część CS2) czytają dolną
  granicę Wilsona kubełka własnych linii.
- **Druk nic nie traci.** Kubełek zbiorczy jest i tak odrzucany (`CATCH_ALL_BUCKET`,
  `scripts/sofa/run_confidence.py:860`) i leży poniżej każdego progu (0,70 / 0,60). Sekcja
  „Rynki statystyczne” czyta surowe `p` (`src/bet/sofa/stat_section.py:139`), nie pewność.

## 3. Czy statystyka sama jest skalibrowana (`m4_calib.py`)

Nachylenie logistyczne wyniku względem logit(surowe p), na wszystkich wierszach:

- **Piłka, skalibrowana:**
  - strzały 0,91;
  - rożne 0,96;
  - kartki 0,94;
  - spalone 1,05;
  - strzały celne 0,96;
  - gole 0,98.
- **Za skrajna (zbyt pewna siebie):**
  - faule 0,55 (p 0,73 → trafienie 0,65);
  - kosz suma kwarty 0,64;
  - kosz suma meczu 0,71;
  - kosz suma drużyny 0,36 (p 0,73 → 0,58);
  - tenis gemy 0,71.

Pewność jako prawdopodobieństwo ma gorszy log-loss niż surowe p. Na 1000 wierszy, cena / surowe
p / pewność:

- faule 689 / 690 / 721;
- strzały 646 / 650 / 667;
- rożne 566 / 571 / 591.

Powód: schodki i dolna granica 95% (średnia pewność 0,40–0,44 przy trafieniu 0,50).

**Strefa druku:** wiersze z krzywą ≥ 0,70, wszystkie sporty, 189 304 wiersze.

| zbiór | wiersze | trafienie − pewność | trafienie − krzywa |
|---|---|---|---|
| wszystkie z krzywą ≥ 0,70 | 189 304 | +1,90 pp [+1,62; +2,19] | −1,10 [−1,41; −0,83] |
| zostawione (pewność ≥ 0,70) | 160 868 | +1,76 [+1,48; +2,03] | +0,23 [−0,04; +0,51] |
| ścięte przez dowody linii | 28 436 | +2,71 [+1,91; +3,50] | −8,63 [−9,45; −7,84] |

Krzywa ścinanych wierszy obiecywała 8,6 pp za dużo, więc ścięcie słuszne.

Po kubełkach d (`m5_dbucket.py`, 11-17..12-03, piłka) przesunięcie jest skalibrowane w kubełkach
1–4: trafienie − pewność +0,5 / +0,7 / +1,4 / −0,4 pp, wszystkie przedziały obejmują 0.
Ostrożność siedzi w kubełku 0 (krzywa > 5 pp pod ceną): +4,1 pp [+3,4; +4,7]. Tenis i hokej tak
samo, +4,2 i +3,9 pp. Podniesienie tam pewności znaczyłoby, że cena ją podnosi — reguła na to nie
pozwala.

Rodziny w strefie druku (pewność ≥ 0,70 i x ≥ 0,90, `m7_printed_fam.py`): na 55 rodzin **żadna
nie obiecuje za dużo** poza swoim przedziałem, 6 jest ostrożnych (rożne +1,07 [+0,29; +1,83],
hokej sumy tercji +2,4–2,9 pp).

## 4. Kandydaci (krok po kroku, każdy dzień z krzywą i dowodami, które czytał; hold-out 11-17..12-03)

ΔLL to zmiana log-loss na 1000 wierszy wobec obecnej pewności; ujemna = lepiej. Wiersze druku
liczone przy pewności ≥ 0,70 i x ≥ 0,90; obecnie 68 802.

| kandydat | ΔLL wszystkie [95% CI] | rodziny gorsze poza CI | wiersze druku | bramka |
|---|---|---|---|---|
| CA: p < 0,60 czyta p × v₁/m₁, warstwa dodawana | +20,6 [+17,9; +23,5] | wiele | 68 750 | nie |
| CA_m: jak CA, warstwa jako iloraz | −13,2 [−14,4; −11,9] | kosz +19,6 [+15,0; +24,3] | 68 750 | nie |
| INT60: interpolacja liniowa między środkami kubełków, tylko p ≥ 0,60 | +0,14 [+0,09; +0,20] | – | 68 947 | nie |
| INT_m: INT60 + CA_m | −13,1 [−14,3; −11,8] | kosz | 68 884 | nie |
| CA_wf: CA_m tylko w rodzinie, której nachylenie surowego p na wcześniejszych dniach ≥ 0,80 (≥ 1 000 wierszy) | −14,1 [−14,8; −13,4] | najwięcej kartek +19,4 [+10,0; +28,7] | 68 800 | nie |

- **CA, wersja dodawana:** przesunięcie mierzone na wierszach drukowalnych spycha małe p do 0.
- **CA_m:** iloraz pewności do krzywej z danego dnia.
- **CA_wf:** kryterium jest zmierzone, nie nazwa rodziny. Lepiej w każdym sporcie: piłka −14,7,
  hokej −32,0, tenis −16,4, siatkówka −14,0, kosz −0,7 [−1,2; −0,2].

Nawet gdyby CA_wf przeszedł, kupon by się nie zmienił. Wiersze z p < 0,60 i tak są odrzucane jako
`CATCH_ALL_BUCKET`. Druk i kalibracja ≥ 0,70 są te same (+0,81 pp), a zmieniłaby się tylko liczba
pokazywana przy odrzuconym wierszu. Gładka kalibracja zamiast kubełków została już odrzucona
2026-10-08 na historii (model-state (d): „beta / isotonic / spline calibration instead of buckets
(-7e-4, ECE no better)”). INT60 to potwierdza: w strefie druku wynik jest gorszy.

## 5. Jak wyglądałoby wdrożenie (nie rekomendowane)

**Zmiana kodu, CA_m:**

- `Calibration.realised` (`src/bet/sofa/confidence.py`) i `SportCalibration.lookup`
  (`src/bet/sofa/sport_confidence.py`): dla p < 0,60 wartość p × v₁/m₁ zamiast `realised_lo95`
  kubełka zbiorczego.
- `LineEvidence.read` (`src/bet/sofa/line_evidence.py`): przesunięcie przy p < 0,60 stosowane jako
  iloraz.
- Przełącznik `epochs.CATCH_ALL_SCALED_FROM_UTC = None`.

**Co nie jest potrzebne:**

- refit `refresh_line_evidence.py`: przesunięcia są dopasowywane na wierszach z krzywą ≥ 0,70,
  a ich ta zmiana nie dotyczy;
- refit krzywych.

`rebuild_day.py` (CONFIDENCE z dysku) wystarczy. Efekt na kuponie: zero nóg, bo odrzucenie
`CATCH_ALL_BUCKET` zostaje.

**Prawdziwe użycie informacji spod 0,60:**

- drobniejsze dolne krawędzie `EDGES` w `fit_confidence` / `fit_sport_confidence`: refit na
  historii, zgoda operatora, nie dziś; dalej nic nie drukuje;
- osobny wybór, który już czyta p: T-STAT-BLEND-FORWARD, sekcja statystyczna.

## Czego nie sprawdzono

- **Rozbicie przesunięcia i czapki.** Plików dowodów linii dla dni 11-25..12-03 nie ma w git, więc
  ich nie rozdzielano wiersz po wierszu. Warstwa = pewność − krzywa (czapka występuje w 0,6% nóg).
- **Krok w strefie progu 0,60 osobno.** Kubełek 0,60–0,70 przy progu 0,60 (tenis games / sets
  total, 4 klucze symulatora) nie był mierzony osobno.
- **Odtworzenie klasy meczu w tenisie.** Klasa liczona z nazwy rozgrywek, bez nazwy kategorii (2%
  wierszy tenisa ma pewność powyżej odtworzonej krzywej). `handicap_rows` w nakładce punktów
  tenisa = False.
- **CA w sportach z innym `d`.** W sporcie przesunięcie liczone przy nowej krzywej trafiłoby
  w inny kubełek `d`; pomiar trzyma przesunięcie z dnia.
- **Klucze bez krzywej.** Wiersze czytające dolną granicę Wilsona (propsy NBA, część CS2,
  kosz suma meczu 14%) są poza CA / INT.
- **Wspólny zakres dni.** 10-31..12-03, część pierwszej połowy sprzed zmian 11-06..11-09.

## Pliki (`data/stat_2026-12-04/conf_info/`)

- **Dane:**
  - `prep.py`: łączenie z poprawką linii None;
  - `curves.py`: krzywa przy p;
  - `curves2.py`: krzywa w środkach kubełków.
- **Pomiary:**
  - `m0_verify.py`: sprawdzenie e0;
  - `m0b_oos.py`: krok po kroku;
  - `m1_layers.py`: warstwy;
  - `m4_calib.py`: kalibracja;
  - `m5_dbucket.py`: kubełki d;
  - `m7_printed_fam.py`: rodziny w strefie druku.
- **Kandydaci:**
  - `m2_candidates.py`: CA, INT;
  - `m2b_mult.py`: warstwa jako iloraz;
  - `m8_ca_scoped.py`: CA_wf;
  - `m3_eval.py`: ocena.
- **Wyniki:** pliki `*.txt` / `*.csv` obok skryptów; wiersze w `rows*.pkl`.
