# Tor A, punkty 2-3 - rejestracja: ściągnięcie środka drużyny i obrona rywala w spalonych (2026-12-09)

Rejestracja przed danymi. Zamrożona 2026-12-09, zanim obejrzano jakikolwiek wynik
meczu z 2026-12-09 lub później (dane: `data/track_a_2026-12-09/full/marginal.pkl`,
wiersze 2025-12-01 .. 2026-12-08). Nic nie zostało włączone ani przefitowane; nic pod
`src/` ani `config/` nie zmieniono. Skrypt: `scripts/sofa/measure_track_a_exam.py`
(`dev` / `freeze` / `exam`), test `tests/sofa/test_measure_track_a_exam.py`.
Tło: `docs/sofa/evidence/tor_a_reszty_srodka_2026-12-09.md` (H1a, H1b, nachylenie
po fakcie).

Zgoda operatora (2026-12-09): "Ściągnięcie środka: zapisać plan i hipotezy teraz,
sprawdzić na danych od 12-09. H1a i H1b nie jako mnożniki per przedział, tylko w ramach
punktu 2. Dla spalonych osobno: mocniejszy wpływ obrony rywala."

## Krótko

- **Kandydat 1 (7 rodzin):** c' = max(m + b (c - m), 0.05) - dzisiejszy środek SHEET c
  ściągnięty do stałej rodziny m z nachyleniem b < 1. Rodziny: corners_for,
  corners_1h_for, corners_2h_for, shots_for, shots_1h_for, shots_on_target_for,
  shots_on_target_1h_for.
- **Kandydat 2 (spalone):** c' = max(g c def_opp^k, 0.05), k > 0 = obrona dzisiejszego
  rywala działa mocniej. offsides_for k = 0.22; offsides_1h_for k = 1.03 (wiersz
  połowy pożycza def_opp z wiersza offsides_for tej samej strony - replay nie ma
  obrony rywala dla 1. połowy; **podejrzenie**: dzisiejszy środek offsides_1h_for nie
  ma członu rywala wcale, stąd k bliskie 1 i duży efekt na dev).
- **Egzamin:** mecze od **2026-12-10T00:00Z** (nie od 12-09 - patrz "Okno"), osobno na
  rodzinę, jedno spojrzenie przy minimalnym n; PASS = górne granice 95% obu różnic
  (log-wiarygodność liczby, log loss linii) poniżej 0. Rodzina, która nie przejdzie,
  zostaje wyłączona.
- **Najwcześniej:** offsides_1h_for ~2026-12-19, corners_for ~12-25, shots_for
  ~2027-01-11, corners_1h_for ~01-17, shots_on_target_for ~01-18; reszta wiosną;
  corners_2h_for i shots_1h_for nie zdążą przed końcem okna 2027-06-30 (zamknięte bez
  spojrzenia, jeśli tempo się nie zmieni).
- **H1a / H1b po ściągnięciu (opisowo, stare dane):** H1b (obrona rywala) wchłania się
  - Q5 z -2.6..-5.0% do ok. 0. **H1a (przewaga) nie wchłania się w całości**: gradient
  się odwraca - po ściągnięciu mocny faworyt (s > 1) jest niedoszacowany o +1..+5%, a
  wyraźny słabszy (s <= -1) przeszacowany o -0.4..-2.9% (hold-out), w SOT gradient
  pojawia się tam, gdzie go nie było. Raportowane w egzaminie, poza werdyktem.

## Wybór m (jeden, przed egzaminem)

Trzy kandydaty, porównane **tylko na starych danych** (fit do 2026-08-05, hold-out od
2026-08-06, losowe 8,000 wierszy hold-out na rodzinę, ×1e3 na wiersz, Δ < 0 = lepiej):

- **G** - stała rodziny: m = a / (1 - b) z OLS y = a + b c (punkt stały prostej);
- **L** - średnia ligi as-of: tabela średnich y ligi z okna fit, ściągnięta do średniej
  rodziny z wagą 50 wierszy; b z OLS (y - m_L) na (c - m_L);
- **S** - własna baza strony: m = środek próbki (`sample_centre`, wejście `live_centre`).

| rodzina | G: −loglik / linie | L: −loglik / linie | S: −loglik / linie |
|---|---|---|---|
| corners_for | -4.72 / -7.73 | -5.16 / -8.93 | -4.03 / -6.99 |
| corners_1h_for | -3.49 / -4.26 | -3.06 / -3.97 | -3.60 / -4.84 |
| corners_2h_for | -3.06 / -4.71 | -2.97 / -4.73 | -2.36 / -3.48 |
| shots_for | -3.90 / -10.13 | -4.62 / -12.37 | -4.69 / -12.97 |
| shots_1h_for | -0.66 / -0.62 | -0.41 / -0.36 | -1.09 / -1.70 |
| shots_on_target_for | -1.95 / -4.96 | -1.76 / -4.64 | -1.30 / -3.66 |
| shots_on_target_1h_for | -2.04 / -3.02 | -2.31 / -3.61 | -1.54 / -2.25 |

Różnice między G, L, S (do ~2e-3) są mniejsze niż szerokość przedziałów (~5-8e-3), a
reszty H1a po ściągnięciu mają we wszystkich trzech ten sam odwrócony gradient
(np. shots_on_target_for s > 1: G +5.0%, L +5.4%, S +3.7%). **Wybór: G (stała
rodziny).** Powody: liczy się w SHEET w chwili meczu bez żadnej tabeli ani
dodatkowych wierszy (dwie liczby na rodzinę, jak pula w `PLAYER_CENTRE_SHRINK`),
egzamin odtwarza ją bit w bit, a L / S nie dają mierzalnie lepszej prognozy.

## Hipotezy

- **H-S (rodzina f z 7):** c' = max(m_f + b_f (c - m_f), 0.05) prognozuje liczbę strony
  lepiej niż dzisiejszy środek c, na meczach od 2026-12-10T00:00Z.
- **H-O (offsides_for, offsides_1h_for):** c' = max(g_f c def_opp^k_f, 0.05) prognozuje
  lepiej niż c; wiersz bez def_opp zostaje z c.
- Faule / kartki **poza** rejestracją: nachylenie na hold-out 0.92-0.94 i ściągnięcie bez
  różnicy (fouls_for linie +0.19 [-1.03; +1.43], fouls_1h_for +0.26 [-1.29; +1.78],
  cards_points_for -0.15 [-1.53; +1.33], ×1e3; raport tła, "Po fakcie") - nie ma czego
  egzaminować; zgoda operatora dotyczy rożnych / strzałów / SOT i spalonych.

## Zamrożone liczby

Dopasowane na **wszystkich** wierszach replayu 2025-12-01 .. 2026-12-08 (`freeze`).
"min n" = minimalna liczba wierszy strony w oknie egzaminu, zanim wolno spojrzeć.

| rodzina | forma | m / g | b / k | wiersze fitu | min n (wiersze) |
|---|---|---|---|---|---|
| corners_for | ściągnięcie | m 4.66532 | b 0.785554 | 266,468 | 11,192 |
| corners_1h_for | ściągnięcie | m 2.19394 | b 0.719218 | 94,328 | 7,920 |
| corners_2h_for | ściągnięcie | m 2.50687 | b 0.769832 | 94,320 | 52,071 |
| shots_for | ściągnięcie | m 12.7127 | b 0.84037 | 185,770 | 12,379 |
| shots_1h_for | ściągnięcie | m 6.0282 | b 0.85768 | 94,306 | 71,069 |
| shots_on_target_for | ściągnięcie | m 4.34936 | b 0.849345 | 216,870 | 20,386 |
| shots_on_target_1h_for | ściągnięcie | m 2.00884 | b 0.791034 | 92,162 | 28,489 |
| offsides_for | obrona^k | g 0.996373 | k 0.22 | 223,136 (+6,870 bez def) | 92,039 |
| offsides_1h_for | obrona^k | g 1.008 | k 1.025 | 92,300 (+718 bez def) | 1,934 |

Plik: `data/track_a_2026-12-09/prereg/frozen_params.json` (`data/` jest w
`.gitignore`, więc treść poniżej). **md5 = `d94c01b46fb57cc488c5f4da1f801d67`**
(pliku = blok poniżej + jeden znak nowej linii na końcu). Ta sama wartość stoi w
`measure_track_a_exam.FROZEN_MD5`; `exam` odmawia (exit 2) przy innej.

```json
{
 "def_power": "c' = max(g c def_opp^k, 0.05); c when def_opp unknown",
 "exam_from_utc": "2026-12-10T00:00:00+00:00",
 "fitted_on": "marginal.pkl rows with start < 2026-12-10T00:00:00+00:00",
 "fitted_rows_from": "2025-12-01",
 "fitted_rows_to": "2026-12-08",
 "params": {
  "corners_1h_for": {
   "b": 0.719218,
   "form": "shrink",
   "m": 2.19394,
   "min_rows": 7920,
   "rows": 94328
  },
  "corners_2h_for": {
   "b": 0.769832,
   "form": "shrink",
   "m": 2.50687,
   "min_rows": 52071,
   "rows": 94320
  },
  "corners_for": {
   "b": 0.785554,
   "form": "shrink",
   "m": 4.66532,
   "min_rows": 11192,
   "rows": 266468
  },
  "offsides_1h_for": {
   "form": "def_power",
   "g": 1.008,
   "k": 1.025,
   "min_rows": 1934,
   "rows": 92300,
   "rows_without_def": 718
  },
  "offsides_for": {
   "form": "def_power",
   "g": 0.996373,
   "k": 0.22,
   "min_rows": 92039,
   "rows": 223136,
   "rows_without_def": 6870
  },
  "shots_1h_for": {
   "b": 0.85768,
   "form": "shrink",
   "m": 6.0282,
   "min_rows": 71069,
   "rows": 94306
  },
  "shots_for": {
   "b": 0.84037,
   "form": "shrink",
   "m": 12.7127,
   "min_rows": 12379,
   "rows": 185770
  },
  "shots_on_target_1h_for": {
   "b": 0.791034,
   "form": "shrink",
   "m": 2.00884,
   "min_rows": 28489,
   "rows": 92162
  },
  "shots_on_target_for": {
   "b": 0.849345,
   "form": "shrink",
   "m": 4.34936,
   "min_rows": 20386,
   "rows": 216870
  }
 },
 "shrink": "c' = max(m + b (c - m), 0.05)",
 "track": "A items 2-3, 2026-12-09"
}
```

## Okno egzaminu

Od **2026-12-10T00:00Z** (start meczu), nie od 12-09: rejestr testów
(`scripts/sofa/check_test_registry.py`) wymaga, by okno danych zaczynało się ściśle po
dniu rejestracji, a w chwili zamrożenia część meczów 12-09 była już rozegrana. Mecze
12-09 nie są ani w ficie, ani w egzaminie (`exam` je odrzuca i liczy w
`rows_dropped_before_exam_window`). Koniec okna: 2027-06-30.

Dane egzaminu: ten sam `collect` (replay refitu z `LIVE_FLAGS` z tego commita,
baza `mode=ro`), `--from 2026-12-10 --to <dzień po ostatnim>`. Środek c to środek
replayu, nie żywego `05_sheet.json` (wierność replayu: mediana |różnicy| 0.5-5%,
raport tła). Przełącznik, który po 12-09 zmieni żywy środek tych rodzin, nie trafi do
replayu - egzamin mierzy kandydata wobec reguł z 12-08; jeśli taki przełącznik wejdzie,
raport egzaminu to nazwie.

## Miara i reguła

Na rodzinę osobno, każdy wiersz strony w oknie:

1. **Δ −loglik** = −log P(y | c') − (−log P(y | c)), P z estymatora SHEET
   (`engine.sheet_count_p_raw` / `sheet_predictive_sd`, tabela dyspersji
   `count_dispersion`; sd liczone od nowego środka).
2. **Δ log loss linii** = suma log loss na trzech liniach x.5 wokół dzisiejszego środka
   (floor(c) − 0.5, + 0.5, + 1.5; linie < 0 pominięte), c' minus c.

Średnia na wiersz, przedział 95% bootstrapem po meczu (wagi Poisson(1), 2,000
losowań, ziarno 20261209). **PASSED** rodziny = górna granica przedziału **obu** miar
< 0. W przeciwnym razie **NOT_PASSED** i rodzina zostaje wyłączona.

Wtórne, raportowane, **nigdy** nie rozstrzygają: (a) log loss linii na **liniach
Superbetu** - wszystkie linie x.5 rodziny i strony z `runs/sofa/<dzień>/04_offer.json`
(strona przez `01_board.json` side_a / side_b, nazwy `names.normalize_name`; tylko
mecze, które miały wiersz OFFER); (b) koszyki H1a / H1b po kandydacie (bias
sum(y − c') / sum(c')).

Wielokrotność: 9 rodzin, każda z regułą dwóch miar; bez poprawki - rodzina jest
oceniana i włączana osobno, a każda z osobna musi przejść.

## Minimalne n i data

Moc 80% (dwustronnie 5%) przy efekcie z dev: kandydat dopasowany na oknie fit (do
2026-08-05), oceniony na **wszystkich** wierszach hold-out (od 2026-08-06), SE z
klastrów po meczu skalowane jak 1/sqrt(wiersze); min n = wiersze × (2.80 × SE / |Δ|)²,
większa z dwóch miar. Tempo = wiersze replayu na dzień 2026-11-09..12-08.

| rodzina | parametry dev | wiersze hold (mecze) | Δ −loglik ×1e3 | Δ log loss linii ×1e3 |
|---|---|---|---|---|
| corners_for | m 4.537, b 0.818 | 132,372 (35,676) | -3.57 [-4.17; -2.97] | -6.06 [-7.28; -4.84] |
| corners_1h_for | m 2.152, b 0.738 | 38,534 (10,093) | -5.03 [-6.33; -3.63] | -8.64 [-11.21; -5.86] |
| corners_2h_for | m 2.423, b 0.780 | 38,530 (10,091) | -1.69 [-2.62; -0.79] | -2.29 [-4.11; -0.39] |
| shots_for | m 12.053, b 0.844 | 76,856 (20,091) | -3.35 [-4.27; -2.38] | -7.69 [-9.92; -5.54] |
| shots_1h_for | m 5.655, b 0.856 | 38,598 (10,109) | -1.66 [-2.54; -0.77] | -2.17 [-4.21; -0.20] |
| shots_on_target_for | m 4.157, b 0.858 | 100,462 (26,578) | -2.04 [-2.60; -1.49] | -3.77 [-5.01; -2.53] |
| shots_on_target_1h_for | m 1.921, b 0.798 | 37,800 (9,907) | -2.14 [-3.06; -1.19] | -3.22 [-5.26; -1.27] |
| offsides_for | g 1.000, k 0.255 | 108,830 (29,061) | -0.89 [-1.47; -0.35] | -1.81 [-2.84; -0.79] |
| offsides_1h_for | g 1.005, k 1.085 | 38,120 (9,997) | -22.35 [-25.61; -19.05] | -31.88 [-37.24; -27.05] |

| rodzina | min n −loglik / linie | **min n** | wiersze / dzień | dni | szacowana data (od 12-10) |
|---|---|---|---|---|---|
| corners_for | 7,122 / 11,192 | **11,192** | 730 (194 mecze) | 16 | 2026-12-25 |
| corners_1h_for | 5,801 / 7,920 | **7,920** | 204 (54) | 39 | 2027-01-17 |
| corners_2h_for | 23,453 / 52,071 | **52,071** | 204 (54) | 256 | 2027-08-22 |
| shots_for | 11,708 / 12,379 | **12,379** | 381 (99) | 33 | 2027-01-11 |
| shots_1h_for | 22,573 / 71,069 | **71,069** | 204 (54) | 349 | 2027-11-23 |
| shots_on_target_for | 15,187 / 20,386 | **20,386** | 520 (137) | 40 | 2027-01-18 |
| shots_on_target_1h_for | 16,514 / 28,489 | **28,489** | 203 (53) | 141 | 2027-04-29 |
| offsides_for | 92,039 / 79,365 | **92,039** | 591 (158) | 156 | 2027-05-14 |
| offsides_1h_for | 1,859 / 1,934 | **1,934** | 204 (54) | 10 | 2026-12-19 |

Daty są dolną granicą: przerwa zimowa lig obniża tempo, a wiersz istnieje dopiero, gdy
statystyki meczu są w bazie. Efekt dev może być zawyżony (parametry z tego samego
roku); przy efekcie o połowę mniejszym min n rośnie 4×.

## Kolejność egzaminu (jedno spojrzenie na rodzinę)

1. `collect --from 2026-12-10 --to <D>` do nowego katalogu (`data/track_a_exam/<D>/`).
2. `exam --collect <katalog> --peek-n-only` - tylko liczby wierszy / meczów, bez wyniku.
3. Gdy rodzina ma min n: `exam --collect <katalog>` czyta **tylko** rodziny, które
   osiągnęły min n (reszta `waiting`, bez wyniku); werdykt rodziny jest ostateczny i
   trafia do raportu w `docs/sofa/history/`. Kolejne uruchomienia nie zmieniają
   werdyktu rodziny już przeczytanej.
4. Rodzina bez min n do 2027-06-30: zamknięta NOT_PASSED (za mało danych), bez
   spojrzenia, zostaje wyłączona.

## Opisowo: H1a / H1b po ściągnięciu (stare dane)

Bias sum(y − c) / sum(c) przed / po; hold-out z parametrami z okna fit (wszystkie
wiersze w nawiasie: parametry ze wszystkich wierszy, na wszystkich wierszach).

| rodzina | s <= -1 | s > 1 | def_opp Q1 | def_opp Q5 |
|---|---|---|---|---|
| corners_for | +2.2% → -2.7% (-5.8%) | -4.3% → +1.3% (+2.6%) | -0.2% → -1.6% (-2.9%) | -3.6% → -0.3% (+0.3%) |
| corners_1h_for | +7.2% → -2.9% (-6.7%) | -8.9% → +1.1% (+1.8%) | +1.5% → -0.9% (-2.5%) | -5.0% → +0.6% (+0.9%) |
| shots_for | +2.9% → -0.4% (-2.5%) | -2.9% → +2.4% (+1.5%) | +1.9% → +0.5% (-1.5%) | -2.6% → +1.0% (-0.1%) |
| shots_on_target_for | +0.4% → -2.5% (-4.4%) | -0.3% → +5.0% (+4.4%) | +0.5% → -0.3% (-2.0%) | -2.8% → +0.4% (+0.3%) |
| shots_on_target_1h_for | +2.3% → -2.7% (-5.3%) | -2.6% → +5.1% (+4.6%) | +2.0% → +0.7% (-1.5%) | -4.4% → -0.2% (-0.4%) |

Spalone, def_opp (offsides_for, hold-out): Q1 -4.6% → +4.9%, Q2 -5.5% → -1.7%,
Q5 +6.6% → -1.4% (parametry z fitu k 0.255; na wszystkich wierszach k 0.22: Q1 +2.4%,
Q5 +1.1%) - człon prostuje skrajne kwintyle, na dolnym lekko przestrzela.

Wniosek: zgodnie z poleceniem H1a / H1b nie dostają własnych mnożników. H1b mieści się
w punkcie 2. H1a **nie w pełni**: ściągnięcie całego środka zbiera rozrzut, którego
źródłem w większości nie jest przewaga, więc na osi przewagi przestrzela (dla SOT
tworzy gradient, którego przed nim nie było). To pytanie otwarte (np. ściągnięcie
tylko członu przewagi / rywala zamiast całego środka) - poza tą rejestracją, osobna
rejestracja na danych po 2026-12-10.

## Jak wyglądałby przełącznik (niezaimplementowany)

- `bet.sofa.epochs`: `TEAM_CENTRE_SHRINK_FROM_UTC` (i osobno
  `OFFSIDES_DEF_POWER_FROM_UTC`), od następnego dnia 00:00Z, tylko dla rodzin
  PASSED, za zgodą operatora.
- SHEET (`run_sheet`, po `live_centre`): c' = max(m + b (c − m), 0.05) z zamrożonym
  m, b rodziny; spalone c' = max(g c def_opp^k, 0.05) (offsides_1h_for z def_opp
  offsides_for). Znacznik na wierszu (`team_centre_shrink_rule`), jak
  `PLAYER_CENTRE_SHRINK`. Parametry w pliku konfiguracyjnym z datą, bez zmian w
  trakcie.
- Pochodne czytające środki brzegowe (jointy both_over_* / most_* / handicap_*, sumy z
  dwóch stron) czytają środek po ściągnięciu - ich krzywe trzeba przefitować w
  replayu z tą regułą; `calibrate_from_cache.py` dostaje flagę replayu; line evidence
  kluczy tych rodzin zaczyna od nowa; nowa epoka w ledgerze.

## Rejestr testów

Wpis `T-TRACK-A-CENTRE-SHRINK-FORWARD` przygotowany w
`data/track_a_2026-12-09/prereg/registry_entry.json` (sprawdzony
`check_test_registry.py --registry <kopia z wpisem>`: 0 uwag). Nie dopisany do
`config/sofa_test_registry.json` w tym commicie - `config/` edytuje równolegle inna
sesja; do dopisania przez sesję główną.

## Odtworzenie

```bash
# dev (stare dane): efekt na hold-out, min n, koszyki H1a / H1b, tempo
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_track_a_exam.py dev \
    --marginal data/track_a_2026-12-09/full/marginal.pkl --out data/track_a_2026-12-09/prereg
# zamrożenie (odmawia nadpisania bez --overwrite)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_track_a_exam.py freeze \
    --marginal data/track_a_2026-12-09/full/marginal.pkl --out data/track_a_2026-12-09/prereg
md5 data/track_a_2026-12-09/prereg/frozen_params.json   # d94c01b46fb57cc488c5f4da1f801d67
# egzamin (~2.3 h collect, RSS do ~17 GB; jeden ciężki proces naraz)
mkdir -p data/track_a_exam/<D>/cache && cp data/cache/football_history.pkl data/track_a_exam/<D>/cache/
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_track_a_residuals.py collect \
    --db data/sofa.db --out data/track_a_exam/<D> --from 2026-12-10 --to <D>
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_track_a_exam.py exam \
    --collect data/track_a_exam/<D> --peek-n-only
PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_track_a_exam.py exam \
    --collect data/track_a_exam/<D>
```
