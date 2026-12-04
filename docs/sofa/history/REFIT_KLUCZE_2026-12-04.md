# Refit kluczy o zmienionym środku - 2026-12-04

Zgoda operatora 2026-12-04: „ZGADZAM SIĘ NA WSZYSTKO - INSTALUJ" - refit i
instalacja krzywych kluczy, których środek SHEET zmienił się dziś
(`epochs.FOOTBALL_SAMPLE_WINDOW`, `epochs.TENNIS_GAMES_DECIDER_FORMAT`);
instalowane tylko klucze, które przejdą A/B. Reguła A/B zamrożona przed
wynikami (`data/refit_2026-12-04/cache/STATE.md`, 18:15Z).

## Faza 1 - replay uczy się obu reguł

`scripts/sofa/calibrate_from_cache.py`:

- `--football-sample-window [CONFIG]` (klucz flagi `football_sample_window`):
  dla rodzin z `config/sofa_football_sample_window.json` część próbkowa
  środka = `sample_window.pooled_mean_of` (ta sama funkcja co SHEET-owe
  `pooled_mean`) na najnowszych `n` meczach strony z historii as-of, po
  korekcie rywala; shrink do priora SHEET z Kish n_eff i K rodziny, blend z
  ratingiem przy W rodziny. Spread i pola `sample_*` dalej z dziesięciu;
  jointy i udział zawodnika czytają zwykły środek (jak SHEET). Bez flagi
  wiersze bajt w bajt jak HEAD.
- `--tennis-games-decider` (klucz `tennis_games_decider`): q z
  `tennis_games_decider.AsOfGamesDecider` (książka budowana przyrostowo,
  tylko mecze sprzed dnia), przeliczenie decydujących setów próbki
  games_total, przesunięcie priora tieru, sąsiedzi ratingu przez
  `MatchForecast.with_games_decider` dla games_total / games_won_for.
  Prior replayu to baseline ligi (`prior_for`), nie prior tieru SHEET -
  przesunięcie nakładane na niego (jak dotąd: replay nie ma priora tieru).
- `--markets` / `--sports`: refit ograniczony do kluczy (wiersze innych
  rynków nie są liczone ani pisane).
- `prepare_refit.py`: `REPLAY_FLAG_KEYS` + oba klucze, `rebuild-cache-rows
  --football-sample-window --tennis-games-decider`; TENNIS_GAMES_DECIDER_FORMAT
  przeniesiony z niereplayowalnych do ostrzeżeń o brakującej fladze.
- Testy: `tests/sofa/test_replay_sample_window_decider.py`.

## Faza 2 - replay i A/B

Baza: `data/refit_2026-12-04/keys_copy.db` (klon APFS kopii `VACUUM INTO`
z 17:59Z; nigdy `data/sofa.db`). Replay z flagami, które niosą zainstalowane
krzywe (`fitted_from.replay_rules.flags` pliku `.next.2026-11-09.json`),
plus dwie nowe flagi, tylko klucze:

| replay | flagi | mecze | wiersze | czas | RSS |
|---|---|---|---|---|---|
| tenis | `cache/tn_flags.txt` (`--tennis-games-decider`, bez `--tennis-serve-markets` / `--tennis-aces-opponent`) | 161 651 | 1 593 077 | 13 min | 6,6 GB |
| piłka | `cache/fb_flags.txt` (`--football-sample-window`, `--form-table-per-family`, ...) | 1 149 226 | 7 625 716 | 24 min | 19,9 GB |

Wiersze starszego replayu tych rynków, których nowy replay nie nadpisał
(1 358 360, zapisane przed `REPLAY_SINCE` 18:43:31Z), są poza fitem i A/B.

**A/B** (`cache/ab.py`, `cache/verdict.py`, reguła zamrożona 18:15Z przed
wynikami): kandydat = fit hold-out (replay meczów sprzed 2026-10-18 + wiersze
live sprzed 10-18, arytmetyka `fit_confidence.py`); zainstalowana =
`.next.2026-11-09.json`; obie czytane na p nowej reguły.
Ewaluacja A = replay meczów 2026-10-18..2026-12-03 (886 313 wierszy);
ewaluacja B = rozliczone linie Superbetu 10-18..12-03 połączone z p nowej
reguły (104 837 z 188 082 połączonych; 76 321 bez wiersza replayu - inne
linie / rodziny poza próbą). Jednostka = (klasa, rynek|kierunek). PASS gdy:
(1) historia ΔLL kandydat - zainstalowana, średnia <= 0 (bootstrap meczów,
1000); (2) Superbet ΔLL - dolna granica CI <= 0 przy n >= 100; (3) strefa
druku (conf >= 0,70; games_total >= 0,60): luka (zrealizowane - conf)
kandydata >= luka zainstalowanej - 1 pp (historia; Superbet przy n >= 50).

ΔLL w jednostkach 1e-4 na wiersz, ujemne = kandydat lepszy.

| klasa | klucz | hist n | hist dLL x1e4 [95%] | hist strefa n i/c: luka i / c (pp) | SB n | SB dLL x1e4 [95%] | SB strefa | werdykt |
|---|---|---|---|---|---|---|---|---|
| - | cards_points_for|OVER | 21849 | +0.1 [-0.9, +1.0] | 16501/16501: +1.2 / +1.2 | 2359 | -0.2 [-2.5, +1.9] | 1381/1381: +2.1 / +2.0 | FAIL: history dLL +0.05e-4 > 0 |
| - | cards_points_for|UNDER | 35578 | -2.0 [-5.7, +2.2] | 29222/29222: +0.7 / -0.1 | 2796 | +19.1 [+5.7, +32.1] | 1513/1513: -2.1 / -3.2 | FAIL: Superbet dLL CI above 0 [19.09, 5.72, 32.09]; Superbet zone worse: gap -0.0208 -> -0.0320 |
| - | corners_1h_for|OVER | 9969 | +0.2 [-1.8, +2.3] | 7546/7546: +0.5 / +0.4 | 3691 | +0.5 [-2.6, +3.2] | 2448/2448: -0.0 / -0.2 | FAIL: history dLL +0.22e-4 > 0 |
| - | corners_1h_for|UNDER | 19702 | -8.5 [-14.8, -1.8] | 16383/15704: +0.9 / +1.0 | 4689 | -9.5 [-21.6, +2.0] | 3062/2714: -0.2 / +0.6 | PASS |
| - | corners_2h_for|OVER | 11357 | -0.1 [-2.2, +1.9] | 8291/8291: +0.9 / +0.9 | 1613 | -2.5 [-8.0, +3.0] | 1153/1153: -0.2 / -0.1 | PASS |
| - | corners_2h_for|UNDER | 22022 | -0.1 [-2.5, +2.1] | 18431/18431: +0.6 / +0.6 | 2059 | -5.3 [-12.9, +2.4] | 1485/1485: +1.1 / +1.1 | PASS |
| - | fouls_1h_total|OVER | 10324 | +1.3 [-2.1, +4.7] | 7506/7506: +3.2 / +3.3 | 0 | - | - | FAIL: history dLL +1.29e-4 > 0 |
| - | fouls_1h_total|UNDER | 10307 | +0.3 [-2.2, +3.0] | 7487/7487: +0.2 / -0.1 | 0 | - | - | FAIL: history dLL +0.31e-4 > 0 |
| - | games_total|OVER | 2271 | +3.2 [-0.1, +6.7] | 2271/2271: +2.6 / +2.9 | 0 | - | - | FAIL: history dLL +3.16e-4 > 0 |
| - | games_total|UNDER | 5114 | +1.6 [-2.4, +6.0] | 5114/5114: -0.2 / -0.5 | 0 | - | - | FAIL: history dLL +1.61e-4 > 0 |
| - | games_won_for|OVER | 16138 | +1.3 [-0.1, +2.7] | 12267/12267: +1.0 / +1.1 | 3558 | -2.2 [-4.8, +0.4] | 2181/2181: -1.1 / -0.9 | FAIL: history dLL +1.33e-4 > 0 |
| - | games_won_for|UNDER | 14967 | +0.6 [-1.4, +2.8] | 12220/12220: -0.4 / -0.7 | 4419 | +0.7 [-1.9, +3.5] | 3135/3135: -0.7 / -1.0 | FAIL: history dLL +0.64e-4 > 0 |
| - | offsides_for|OVER | 19518 | -0.7 [-1.6, +0.3] | 14409/14409: -0.7 / -0.7 | 667 | +0.5 [-3.1, +4.3] | 381/381: +3.2 / +3.2 | PASS |
| - | offsides_for|UNDER | 47314 | +3.3 [+0.5, +6.2] | 38854/38792: +1.3 / +1.3 | 1204 | -15.5 [-28.9, -0.7] | 524/524: +1.6 / +0.9 | FAIL: history dLL +3.32e-4 > 0 |
| - | shots_for|OVER | 30978 | -0.2 [-1.4, +0.8] | 15685/15685: +1.9 / +1.8 | 2908 | -2.7 [-5.8, +0.8] | 915/915: -2.1 / -2.1 | PASS |
| - | shots_for|UNDER | 42135 | -3.5 [-5.9, -1.0] | 26304/26259: +0.9 / +0.9 | 3596 | +0.6 [-3.8, +6.0] | 1610/1566: -2.6 / -2.5 | PASS |
| tennis_team_cup | games_won_for|UNDER | 0 | +nan [+nan, +nan] | 0/0: - / - | 0 | - | - | FAIL: no history rows |
| tennis_women | games_total|OVER | 956 | +1.7 [-4.5, +7.7] | 956/956: +0.0 / +0.4 | 0 | - | - | FAIL: history dLL +1.74e-4 > 0 |
| tennis_women | games_total|UNDER | 2343 | -9.1 [-16.6, -0.8] | 2343/2343: +2.5 / +2.1 | 0 | - | - | PASS |
| tennis_women | games_won_for|OVER | 6644 | -1.7 [-4.0, +0.8] | 4961/4961: +0.5 / +0.6 | 936 | -3.0 [-9.6, +4.5] | 585/585: -6.6 / -6.5 | PASS |
| tennis_women | games_won_for|UNDER | 6854 | -1.6 [-5.0, +1.6] | 5366/5366: +1.2 / +0.9 | 1358 | +4.1 [-2.1, +10.2] | 899/899: -2.6 / -3.0 | PASS |
| women | cards_points_for|OVER | 862 | +8.5 [-19.0, +37.0] | 550/356: -1.4 / +0.9 | 12 | +43.8 [-23.8, +102.7] | 2/0: +29.9 / - | FAIL: history dLL +8.46e-4 > 0 |
| women | cards_points_for|UNDER | 1972 | -5.5 [-17.7, +6.9] | 1410/1615: +2.6 / +1.6 | 15 | +91.1 [-22.1, +174.9] | 0/6: - / -37.3 | PASS |
| women | corners_1h_for|OVER | 691 | -17.2 [-45.8, +14.8] | 446/446: +2.9 / +1.6 | 0 | - | - | FAIL: history zone worse: gap +0.0287 -> +0.0162 |
| women | corners_1h_for|UNDER | 1409 | -2.5 [-15.5, +10.1] | 1166/1166: +2.5 / +2.9 | 3 | +69.2 [-71.6, +139.7] | 3/3: +25.9 / +26.4 | PASS |
| women | corners_2h_for|OVER | 804 | +9.4 [-11.8, +34.8] | 410/410: +1.9 / +1.1 | 0 | - | - | FAIL: history dLL +9.43e-4 > 0 |
| women | corners_2h_for|UNDER | 1570 | -0.1 [-7.9, +8.1] | 1155/1155: +2.6 / +2.7 | 0 | - | - | PASS |
| women | fouls_1h_total|OVER | 737 | -12.1 [-33.0, +10.2] | 451/451: +5.4 / +4.9 | 0 | - | - | PASS |
| women | fouls_1h_total|UNDER | 741 | -1.5 [-12.7, +9.8] | 464/464: +2.2 / +1.9 | 0 | - | - | PASS |
| women | offsides_for|OVER | 1573 | -7.1 [-15.1, +1.0] | 1211/1211: +1.7 / +1.7 | 0 | - | - | PASS |
| women | offsides_for|UNDER | 3760 | +2.7 [-2.8, +8.2] | 3139/2786: +0.9 / +1.3 | 0 | - | - | FAIL: history dLL +2.68e-4 > 0 |
| women | shots_for|OVER | 2190 | +1.2 [-6.3, +9.3] | 1014/1014: +2.3 / +1.7 | 0 | - | - | FAIL: history dLL +1.22e-4 > 0 |
| women | shots_for|UNDER | 3384 | -2.2 [-6.5, +2.1] | 1819/1819: +2.6 / +2.9 | 0 | - | - | PASS |

Wynik: **16 jednostek PASS, 17 FAIL.** Bez klasy przechodzą corners_1h_for
UNDER (ΔLL -8,5 [-14,8; -1,8]), corners_2h_for OVER / UNDER, offsides_for
OVER, shots_for OVER / UNDER (-3,5 [-5,9; -1,0]); klasa `women` (piłka
kobiet) 7 jednostek, `tennis_women` games_total UNDER (-9,1 [-16,6; -0,8])
i games_won_for OVER / UNDER. Nie przechodzą m.in. cards_points_for UNDER
(Superbet ΔLL +19,1 [+5,7; +32,1], strefa -2,1 -> -3,2 pp), offsides_for
UNDER (historia +3,3 [+0,5; +6,2]), fouls_1h_total i tenisowe games_total /
games_won_for bez klasy - zostają na zainstalowanych krzywych, które na p
nowej reguły nie są gorsze.

## Faza 3 - plik staged

`config/sofa_confidence_calibration.next.2026-12-05.json`
(`cache/make_staged.py`): bajt w bajt `.next.2026-11-09.json` poza sekcjami
16 jednostek (pełny fit na wszystkich wierszach: `by_market_direction`,
`thin_by_market_direction`, `by_market_direction_line` dla kluczy z krzywymi
per linia, `by_class[c]`), `effective_from` 2026-12-05T00:00:00Z,
`fitted_from.key_limited_refit_2026_12_04` (flagi replayu, jednostki,
werdykt) i `staged_change` (z poprzednim `staged_change` w środku).
`confidence.calibration_path_for`: 2026-12-04 o każdej godzinie czyta dalej
`.next.2026-11-09.json`; 2026-12-05 od 00:00Z czyta nowy plik (sprawdzone).
Poranny `fit_line_evidence.py --before 2026-12-05` czyta krzywe dnia
(`calibration_path_for(before)` z zegarem przebiegu), więc po 00:00Z nowy
plik.

Flagi `football_sample_window` / `tennis_games_decider` **nie** weszły do
`fitted_from.replay_rules.flags` (nie przeszły wszystkie jednostki reguły):
`prepare_refit.py install` dalej ostrzega, a pełny refit musi je nieść.

Bramki po zapisaniu pliku: pytest tests/sofa 7270 passed / 3 skipped, ruff,
mypy --strict (417 plików), rejestr testów - czysto.

Nie sprawdzone: ewaluacja B dla tenisowego games_total (0 połączonych linii
Superbetu - klucz subject / linia replayu nie łączy się z wierszami live tego
rynku) i dla fouls_1h_total (brak rozliczonych linii w oknie); jednostki
klasy z n Superbetu < 100 oceniane tylko historią.
