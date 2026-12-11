# Mieszanka „nasza statystyka + cena” w koszykówce, hokeju i siatkówce — pomiar z pre-rejestracją (2026-12-11)

Pytanie: czy reguła z piłki (T-STAT-BLEND-FORWARD, `rynki_statystyczne_ligi_2026-12-04/forward_blend.py`)
działa w koszykówce? Osobno, jako drugi zestaw rodzin, w hokeju i siatkówce. Reguła wygląda tak:
P(OVER) = logistic(a + c·logit(cena bez marży) + b·(logit(nasze p) − logit(cena))), wagi rodzin
z dev, jedna noga na mecz o największym EV > 1, kurs 1,50–2,99.

**Odpowiedź w skrócie: nie.** Wariant pre-rejestrowany w koszykówce na hold-oucie (1 300 meczów):

- log-loss jest **gorszy** od samej ceny: −52,6 na 1000 par [−60,0; −45,0];
- ROI przed podatkiem wynosi −5,1% [−11,9; +1,9], po podatku −16,4%.

Przyczyną jest defekt metody, nie same dane (sekcja 3). Naprawa wybrana na dev to wariant B. Został
wybrany już po obejrzeniu hold-outu, więc to **podejrzenie, nie wynik**. Daje on:

- log-loss +0,86 [−0,20; +1,85], przedział obejmuje zero;
- ROI +3,3% [−7,0; +13,7] na 309 meczach, po podatku −9,1%;
- w kierunku odwrotnym (wagi z hold-outu → dev) log-loss −0,79, ROI +0,8%.

Waga naszej statystyki b w koszykówce wynosi 0,0–0,3 (propsy zawodników do 0,55). Surowe p samo jest
gorsze od ceny (−8,6 na 1000 par [−15,4; −1,4]). Hokej i siatkówka: brak informacji ponad cenę poza
próbą, co potwierdza etap 0. Bramka na skrypt w przód nie jest spełniona, więc **skryptu
`forward_blend_bb.py` ani wpisu do rejestru nie ma**. Kupon bez zmian.

## 1. Dane

**Źródło.** `sofa_settled_row` zawiera tylko piłkę i tenis (sprawdzone 2026-12-11: `GROUP BY sport`),
więc wiersze sportów pochodzą z innego miejsca. Każda wyceniona strona z p modelu i ceną z budowy dnia
jest w `runs/sofa/<d>/08_refusals_sports.json` (kolumna `p`; `reason` null = noga przeszła). Plik
istnieje od 2026-10-21. Ocena pochodzi z kodu pipeline'u: `bet.sofa.sport_day.grade_legs` (grader
nóg kuponu) na wynikach z `runs/sofa/shadow/<sport>/<d>/settled.json`. Linie zawodników są oceniane
tylko wtedy, gdy SHADOW_SETTLE ocenił tę samą stronę. Pomiar tylko odczytuje dane, bez sieci; baza
nie była potrzebna poza sprawdzeniem sportów (`mode=ro`).

**Pułapki, których unikam:**

- p jest per kierunek (OVER + UNDER = 1, sprawdzone asercją), więc P(OVER) = p wiersza OVER, bez
  drugiego odwracania.
- Cena bez marży to proporcjonalne usunięcie marży z pary OVER/UNDER tego samego klucza i tej samej
  budowy.
- Klucz linii to `round(float, 2)`. Rodziny bez linii (zwycięzca, 1X2) są poza zakresem, więc pułapka
  None→NaN nie występuje.
- Mecz liczony jest raz, z pierwszego dnia.
- Odrzucam identyfikator Sofascore inny niż przypięty (4 w siatkówce) oraz pary, w których strony się
  nie zgadzają (0).

**Zakres.** Tylko rynki liczbowe OVER/UNDER. Rodziny koszykówki:

- sumy meczu, drużyny, połowy, połowy drużyny, kwarty i kwarty drużyny;
- każdy props zawodnika osobno (19).

Hokej: sumy, sumy drużyny, sumy tercji i propsy. Siatkówka: punkty, punkty w secie, sety.

| sport | okres | dni | pary OVER/UNDER z wynikiem | mecze |
|---|---|---|---|---|
| koszykówka | dev 10-21..11-16 | 27 | 81 064 | 1 575 |
| koszykówka | hold-out 11-17..12-04 | 18 | 57 331 | 1 300 |
| hokej | dev / hold-out | 27 / 18 | 27 231 / 24 472 | 1 264 / 1 397 |
| siatkówka | dev / hold-out | 27 / 18 | 2 726 / 2 816 | 720 / 691 |

Odpadło (`skrypty/extract_counts.txt`):

- koszykówka: 163 538 stron bez p lub kursu (głównie KICKED_OFF i NO_LEAGUE_RATE) oraz 15 937 par
  UNGRADEABLE (głównie linie zawodników, których nie ma w ostatnim zrzucie);
- hokej: 1 607 par UNGRADEABLE.

## 2. Pre-rejestracja

Plik `skrypty/common.py` powstał 2026-12-11 o 13:43Z, przed odczytem jakiegokolwiek wyniku (sha256
`98e5bb6f…af312`). Ślad jest w `data/blend_sporty_2026-12-11/prereg_stamp.txt`. Późniejsze zmiany to
tylko formatowanie ruff i nazwy zmiennych; wyniki po zmianach są identyczne.

**Podział.** 45 dni z rekordem 10-21..12-04. Dev to najwcześniejsze 27 dni (60%): 10-21..11-16.
Hold-out to 11-17..12-04. Dni od 12-05 są nietknięte i zostają na test w przód.

**Model.** Wagi (a, c, b) dla każdej rodziny z dev, tak jak w piłce: na liniach głównych (para
najbliżej 50/50 na mecz × rynek × okres × podmiot), jeśli rodzina ma ≥ 300 takich linii.

**Punkty końcowe, oceniane raz:**

- **E1 (prognoza, nagłówek).** Log-loss i Brier mieszanki wobec samej ceny, na wszystkich parach
  hold-outu. Wynik na 1000 par, bootstrap po meczach, 1000 losowań.
- **E2 (pieniądze).** Jedna noga na mecz, kurs 1,50–2,99, największe EV > 1. ROI przed podatkiem,
  1000 losowań.
- **Dodatkowo:**
  - b na dev i b dopasowane na hold-oucie, ze 200 losowaniami;
  - kierunek odwrotny (wagi z hold-outu stosowane na dev);
  - E1 na liniach głównych.

**Bramka na skrypt w przód.** Dolna granica ROI przed podatkiem > 0 **albo** zysk log-loss
z przedziałem nad zerem.

## 3. Wynik pre-rejestrowany (wariant A) i jego defekt

| zestaw | E1 log-loss, wszystkie pary (na 1000) | E1 linie główne | E2 hold-out | dev (w próbie) | odwrotnie |
|---|---|---|---|---|---|
| koszykówka | **−52,58 [−59,99; −45,04]** | +1,06 [+0,06; +2,12] | 682 mecze, trafienie 0,557 vs 1/kurs 0,587, **ROI −5,1% [−11,9; +1,9]**, po podatku −16,4% | −2,3% | −11,0% |
| hokej + siatkówka | −1,16 [−2,40; +0,02] | +0,60 [−0,75; +1,91] | 815 meczów, 0,476 vs 0,494, **−3,7% [−10,5; +3,1]**, po podatku −15,3% | +2,0% | −9,9% |

**Defekt.** W koszykówce linia główna Superbetu ma cenę bez marży 0,49–0,51 (dev, percentyle 5–95).
Na samych liniach głównych współczynnik ceny c nie jest więc identyfikowalny: suma meczu dostała
c = 4,76, suma połowy c = −0,52. Reguła czyta też linie alternatywne (cena od 0,29 do 0,71) i tam
mieszanka się rozjeżdża: suma meczu na hold-oucie ma log-loss 0,919 przy cenie 0,654. Widać to było
już na samym dev, w wagach. Liczby A to wynik zgodny z pre-rejestracją, ale mówią o błędzie
dopasowania, nie o statystyce. W piłce problem nie wystąpił, bo tam linie główne mają szerszy
zakres cen.

## 4. Naprawa po obejrzeniu hold-outu (wariant B) — podejrzenie

`skrypty/blend_v2.py`. Dwie naprawy wybierane bez hold-outu, na wewnętrznym podziale dev (dopasowanie
10-21..11-05, ocena 11-06..11-16):

- **B:** ten sam model dopasowany na wszystkich parach dev;
- **C:** c = 1 na sztywno.

Na dev wygrało B w obu zestawach (koszykówka −0,36 vs −0,57 na 1000; hokej + siatkówka −0,98 vs
−1,36). Uwaga: obie naprawy były na wewnętrznym dev nieco **gorsze** od samej ceny. Na hold-oucie
pokazano tylko B.

| zestaw | E1 wszystkie pary | E1 linie główne | E2 hold-out | dev (w próbie) | odwrotnie: ROI / E1 |
|---|---|---|---|---|---|
| koszykówka | +0,86 [−0,20; +1,85]; Brier +0,40 [−0,09; +0,86] | +0,82 [−0,20; +1,85] | 309 meczów, 0,560 vs 0,543, **+3,3% [−7,0; +13,7]**, po podatku −9,1% [−18,1; 0,0] | +5,7% [−2,6; +13,9] | +0,8% / −0,79 [−3,00; +1,50] |
| hokej + siatkówka | +0,66 [−0,28; +1,62] | +0,82 [−0,41; +1,99] | 557 meczów, 0,488 vs 0,496, **−2,3% [−11,5; +6,7]**, po podatku −14,0% | +13,4% [+4,8; +22,0] | −8,1% / −0,60 |

**Nogi B w koszykówce:**

- 304 z 309 to UNDER;
- 131 to suma kwarty, 37 przechwyty, 36 rzuty za 2 (próby), 32 faule zawodnika;
- tygodnie: +7,8 / −5,8 / +0,8%.

Arytmetyka AKO przy e = +3,3% (estymata punktowa, niepewna): AKO-2 daje −6,1% po podatku, AKO-3
daje −3,0%. Próg opłacalności przy AKO-3 to e ≥ 4,4%.

**Hokej + siatkówka:** +13,4% w próbie spada na hold-oucie do −2,3%. To typowy obraz przeuczenia.

## 5. Waga naszej statystyki b (koszykówka; B, wszystkie pary; propsy mają jedną linię, więc A = B)

| rodzina | b dev [95%] | b dopasowane na hold-oucie [95%] | E1 hold-out na 1000 par |
|---|---|---|---|
| suma meczu | +0,04 [−0,25; +0,27] | +0,34 [+0,04; +0,64] | +0,44 [−2,21; +3,03] |
| suma drużyny | −0,02 [−0,21; +0,15] | +0,23 [+0,06; +0,43] | +0,03 [−0,59; +0,66] |
| suma połowy | +0,12 [−0,10; +0,31] | +0,28 [−0,02; +0,58] | +1,76 [−0,34; +3,67] |
| suma kwarty | +0,14 [−0,27; +0,47] | +0,35 [−0,04; +0,73] | +0,77 [−4,15; +5,71] |
| suma kwarty drużyny | +0,11 [−0,14; +0,33] | +0,24 [−0,01; +0,49] | +0,07 [−1,62; +1,90] |
| przechwyty zawodnika | +0,55 [+0,10; +0,97] | +0,73 [−0,08; +1,43] | +5,96 [−3,47; +14,14] (74 mecze) |
| faule zawodnika | +0,29 [+0,04; +0,57] | +0,47 [+0,15; +0,82] | **+10,32 [+5,34; +15,64]** |
| trójki zawodnika | +0,31 [+0,02; +0,59] | +0,48 [+0,11; +0,87] | +2,18 [−0,11; +4,56] |
| punkty zawodnika | +0,20 [−0,02; +0,41] | +0,26 [−0,09; +0,61] | +2,55 [−0,46; +5,43] |

Pełna tabela 25 rodzin jest w `skrypty/blend_v2_wynik.txt`. Wnioski:

- **Sumy koszykówki** (mecz, drużyna, kwarta) nie wnoszą poza próbą nic ponad cenę. To potwierdza
  poprawkę z `conf_info.md` §1 i obala tę część etapu 0, która widziała tam informację w próbie.
  Waga b rośnie między okresami (dev ≈ 0, hold-out 0,2–0,35); kierunek odwrotny jej nie potwierdza.
- **Faule zawodnika** to jedyna rodzina z przedziałem nad zerem, który przetrwa poprawkę na 25
  rodzin (z ≈ 3,9). Nie jest to jednak nowa wiedza. Etap 0 wskazał ją już 12-04, na dniach częściowo
  tych samych (11-10..12-03), a pewność kuponu zachowuje według `conf_info.md` §1 około 90% tej
  informacji (+7,55 z +8,25).
- **Przechwyty**, wskazane w etapie 0: przedział obejmuje zero (74 mecze). Nie rozstrzygnięte.

**Hokej i siatkówka (B):**

- hokej +0,83 [−0,22; +1,76], siatkówka −0,78 [−4,95; +3,21];
- pojedyncze rodziny hokeja z przedziałem nad zerem: strzały celne zawodnika +3,63 [+0,64; +6,49]
  i suma drużyny +0,70 [+0,16; +1,20]; po poprawce na 14 rodzin to szum;
- suma meczu hokeja wychodzi gorzej niż cena: −1,83 [−3,44; −0,20].

**Etap 0 potwierdzony:** brak trwałej informacji ponad cenę.

## 6. Ile wariantów obejrzałem

- **Zestawy sportów:** 2.
- **Warianty reguły:**
  - A (pre-rejestrowany) i B (naprawa po obejrzeniu hold-outu): oba pokazane na hold-oucie, czyli
    **4 oceny reguły na hold-oucie**;
  - C: oceniany tylko na wewnętrznym dev.
- **Rodziny w podziale opisowym:** 25 (koszykówka) + 14 (hokej / siatkówka), × 2 warianty.

Żadnego progu EV, pasma kursów ani podzbioru rodzin nie wybierałem na hold-oucie. Wszystko z sekcji
4–5 to podejrzenia.

## 7. Decyzja

**Bramka nie spełniona:**

- E1 wariantu A (wszystkie pary) jest pod zerem;
- dolna granica ROI jest ujemna w każdym wariancie;
- jedynym przedziałem nad zerem jest drugorzędny E1 wariantu A na liniach głównych:
  +1,06 [+0,06; +2,12]. To nie jest punkt końcowy bramki, a ten sam pomiar dla B obejmuje zero.

Dlatego **nie ma `forward_blend_bb.py` ani projektu wpisu T-BB-STAT-BLEND-FORWARD**.

Gdyby operator chciał mimo to sprawdzić B w przód, potrzebna jest moc testu. Przy prawdziwym zysku
+0,86 na 1000 par i obecnym rozrzucie (błąd standardowy ≈ 0,52 na 1 300 meczach) moc 80% dla dolnej
granicy nad zerem wymaga ok. 3 700 meczów. Przy ~72 meczach koszykówki dziennie to około dwóch
miesięcy. Po stronie pieniędzy (ROI ≥ 4,4% potrzebne do AKO-3) moc przy 1 000
meczów jest niska. Nie rekomenduję.

## Czego nie sprawdzono

- **Cena.** Pomiar bierze cenę ostatniej budowy dnia (wieczorna przebudowa nadpisuje plik). Nie
  sprawdzałem, czy poranna cena byłaby lepsza.
- **Cena po starcie.** Wiersze odmów nie mają czasu pobrania ceny. Wiersze po starcie nie mają p,
  więc wypadają same, ale cena pobrana tuż po prawdziwym starcie (gdy Sofascore ma wcześniejszy
  start niż Superbet) nie jest wykluczona.
- **Propsy zawodników.** Oceniane są tylko linie obecne w ostatnim zrzucie. Linia, która się
  przesunęła, wypada (UNGRADEABLE).
- **Inne rynki.** Rynki zwycięzcy i handicapu (m.in. zwycięzca siatkówki, +2,40 w `conf_info`) oraz
  CS2 są poza zakresem.
- **Okres przed 10-21.** Dni sprzed 10-21 nie mają rekordu wszystkich stron. Plik
  `data/line_evidence/*_superbet_settled.jsonl` ma p od 09-29, ale bez kursu budowy.

## Pliki

- `skrypty/common.py` — pre-rejestracja (podział, rodziny, model, punkty końcowe, bramka) i funkcje
  pomocnicze.
- `skrypty/extract.py` — pary z wynikiem; zapisuje `data/blend_sporty_2026-12-11/pairs.pkl` (kilka
  minut). Liczniki odrzuceń są w `skrypty/extract_counts.txt`.
- `skrypty/blend.py` — wariant A; wynik w `skrypty/blend_wynik.txt`.
- `skrypty/blend_v2.py` — wariant B / C (po obejrzeniu hold-outu); wynik w
  `skrypty/blend_v2_wynik.txt`.

Uruchamianie z katalogu repozytorium:
`PYTHONPATH=src:. .venv/bin/python docs/sofa/evidence/blend_sporty_2026-12-11/skrypty/<skrypt>.py`.
Wyniki odtwarzają się co do liczby (sprawdzone ponownym uruchomieniem).

## 8. Test papierowy w przód: T-BB-PROP-BLEND-FORWARD (zgoda operatora 2026-12-11)

Mimo decyzji z sekcji 7 operator zlecił **test papierowy** samych propsów zawodników koszykówki:
nic nie drukuje, bez odczytów analityków, bez zmian w `src/`. Dane od 2026-12-12.

- **Wagi zamrożone** (`skrypty/fit_nba_props.py`, wynik w `skrypty/fit_nba_props_wynik.txt`):
  wszystkie pary 10-21..12-04 (dev + hold-out razem), 19 rodzin `player_*` z ≥ 300 parami,
  wariant B (wszystkie linie). c ustalone na 1 tam, gdzie 95% przedział bootstrapowy c (200
  losowań po meczach) wychodzi poza [0,5; 2,0] — 6 rodzin z wąskim zakresem ceny: fg_attempts,
  points, pts_ast, pts_reb, pts_reb_ast, reb_ast. sha256 bloku wag (`json.dumps(WEIGHTS,
  sort_keys=True)`): `afe025694f921f88de43a7f93c5c296e6c44576844714554598655049a6b5955`.
- **Dni 12-05..12-11** nie były ani dopasowane, ani oceniane. Kontrola tylko licznikami
  (`--counts-only`, 12-05..12-10): 60 meczów, 5 429 par, 57 typów, 5 meczów bez wyniku.
- **Skrypt** `forward_blend_nba_props.py` (tylko odczyt, nic nie zapisuje). Ekstrakcja odtwarza
  `pairs.pkl` co do pary (11-20..11-26: 73 mecze, 7 329 par). Dodatkowo odrzuca mecze obecne
  już w dniu przed `--from` i ze startem przed `--from`.
- **Punkt główny (statystyka):** log-loss mieszanki wobec samej ceny, wszystkie ocenione pary
  pierwszych N meczów według startu, na 1000 par, bootstrap po meczach (1000 losowań).
  **PASSED**, gdy dolna granica > 0 przy wymaganym n; **STOPPED_FUTILE** przy połowie n, gdy
  górna granica < 0. PASS to rozmowa z operatorem, nigdy przełącznik.
- **Drugorzędnie (tylko raport):** jedna noga na mecz o największym EV, kurs 1,50–2,99, EV > 1;
  trafienie vs 1/kurs, ROI przed podatkiem, po podatku 0,88 × (1 + ROI) − 1, AKO-2
  0,88 × (1 + ROI)² − 1; podział OVER / UNDER i ROI każdej strony osobno.
- **Liczebność:** na hold-oucie same propsy (wagi B z dev, sekcja 4) dają +1,77 na 1000 par
  [+0,28; +3,28] na 185 meczach (SE ≈ 0,76). Połowa szerokości przedziału równa temu efektowi
  wymaga ok. 133 meczów, więc **n = 150 meczów**, próba daremności przy 75. Propsy to ok. 10–11
  meczów dziennie (hold-out 10,9; 12-05..12-10 10,0), czyli ok. 15 dni (koniec ok. 12-27, plus
  rozliczenie). Moc przy 150 meczach i efekcie +1,77 to tylko ok. 50% (80% wymagałoby ok. 270
  meczów). Efekt z hold-outu jest zawyżony, bo rodziny wybrano po obejrzeniu wyników.
- **Podejrzenia do obserwacji:** wyraz wolny a < 0 w 16 z 19 rodzin, więc mieszanka przechyla
  się ku UNDER niezależnie od b (sekcja 4: 304 z 309 typów to UNDER). pts_reb_ast ma b ≈ 0,
  czyli to sama cena przesunięta o a. W oknie kontrolnym typ ma 57 z 60 meczów.
- **Pułapka danych:** skrypt czyta ostatnią budowę dnia. Przebudowa po starcie meczu zostawia
  wiersze bez p i mecz wypada (12-08: 1 mecz). Przed oceną `pending_before_cutoff` musi być 0.
- Projekt wpisu do rejestru: `registry_entry_T-BB-PROP-BLEND-FORWARD.json` (jeszcze nie
  w `config/sofa_test_registry.json`).

Ocena: `PYTHONPATH=src:. .venv/bin/python docs/sofa/evidence/blend_sporty_2026-12-11/forward_blend_nba_props.py --from 2026-12-12 --to <ostatni rozliczony dzień> --first-matches 150`.
