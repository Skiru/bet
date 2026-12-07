# Skurczenie środka zawodnika i refit krzywej odbiorów - 2026-12-07

**Werdykt: nic nie włączono.** Przełącznik `epochs.PLAYER_CENTRE_SHRINK_FROM_UTC`
zostaje `None`, nie powstał plik staged, kupon jutro jest liczony jak dziś.
Kod jest w repozytorium (wyłączony, wiersze bajt w bajt jak przed zmianą).

Powody, w kolejności wagi:

1. **Klucz drukowany (player_tackles_for OVER) nie przeszedł zamrożonej reguły A/B**
   (warunek 3, luka strefy druku). Prognoza z nową krzywą jest wyraźnie lepsza
   (ΔLL historii −36,2 [−45,3; −26,6] ×1e-4, linii Superbetu −30,1 [−46,7; −13,4]),
   ale luka ≥ 0,70 spadła z +3,3 do +0,9 pp (Superbet +3,0 → +0,5 pp), a reguła
   z 12-04 („luka kandydata ≥ luka zainstalowanej − 1 pp") czyta to jako
   pogorszenie. Ruch jest w stronę zera od niedoszacowania, ale reguła była
   zamrożona przed wynikami i nie zmieniam jej po fakcie.
2. **Niedobór na drukowanych nogach i tak zostaje.** Symulowany druk (pewność
   ≥ 0,70, x ≥ 0,90, bez line evidence) na liniach Superbetu 10-18..12-06:
   stare p + zainstalowana krzywa −10,6 pp [−15,3; −6,1] (420 nóg), nowe p +
   kandydat −8,8 pp [−14,1; −4,2] (356 nóg). Przedziały się nakładają: to
   selekcja względem ceny, której skurczenie z refitem nie usuwa.
3. **player_fouls_for nie wchodzi wcale.** Jego środek na żywo to model udziału
   (`FOOTBALL_PLAYER_SHARE`, 5 500 z 6 207 jednostek arkuszy 11-20..12-06).
   Skurczona średnia wobec tego środka: −8 [−53; +36] ×1e-4, czyli zero.
   Wynik −451 z PREREG był liczony względem surowej średniej, nie środka na żywo.

Zgoda operatora 2026-12-07: „switch it on as soon as it is better" (skurczenie +
refit krzywych ograniczony do klucza + instalacja). Reguła A/B zamrożona w
`data/refit_2026-12-07c/STATE.md` przed uruchomieniem A/B.

## Kod (wyłączony)

- `bet.sofa.player_centre_shrink`: środek = (n · średnia + K · pula) / (n + K).
- `epochs.PLAYER_CENTRE_SHRINK*`: przełącznik (dzień + zegar budowy), znacznik
  `player_shrink_rule`, lista rynków `{player_tackles_for: (K 3, pula 1,0858)}`
  (K i pula z DEV, `data/stat_2026-12-07/results_player.json`).
- SHEET (`run_sheet.process_fixture(player_shrink=...)`): skurczenie po
  `sample_centre`, przed udziałem / stretchem, nota `PLAYER_CENTRE_SHRINK`.
- `rebuild_plan.player_centre_shrink_stale` (krok 1f): otwarte mecze z wierszami
  rynku z listy bez znacznika → SHEET `--event-ids`, bez SAMPLES.
- Replay: `calibrate_from_cache.py --player-centre-shrink`; `--markets` działa
  teraz też z `--players only` bez `--player-share` (filtr drabinki zawodników).
  `prepare_refit.py`: klucz flagi `player_centre_shrink` (REPLAY_FLAG_KEYS,
  ostrzeżenie przy instalacji, gdy przełącznik jest włączony, a replay go nie niesie).
- Testy: `tests/sofa/test_player_centre_shrink.py`; `off_scenarios` zna nowy znacznik.

## Replay i A/B

- Baza: `data/refit_2026-12-07c/sofa_copy.db` (`VACUUM INTO`, 18:08-18:19Z), nigdy
  `data/sofa.db`.
- Replay tylko wierszy zawodników: `--players only --player-starts-only
  --player-coverage --awarded-excluded --sample-conflict-cut
  --player-centre-shrink --markets player_tackles_for`. Daje 1 396 140 wierszy,
  9 min, RSS 2,6 GB. Flagi drużynowe pliku `.next.2026-12-05.json` nie dotykają
  wiersza zawodnika, bo jego p zależy tylko od (n, średnia, sd, linia).
- Wiersze live przeliczone pod nową regułą z ich własnych n / średniej / sd.
  Odtworzenie starego p: mediana |Δ| 2,5e-5 na 38 245 wierszach. Join z replayem
  jest niemożliwy (podmiot replayu to nazwa Sofascore), stąd ta adaptacja reguły
  z 12-04.
- Podział: CUT 2026-10-18, ewaluacja do 2026-12-06. Kandydat = fit hold-out,
  zainstalowana = `.next.2026-12-05.json`, obie czytane na nowym p.

| klucz | hist n | hist ΔLL ×1e4 [95%] | hist strefa n i/c: luka i / c (pp) | SB n | SB ΔLL ×1e4 [95%] | SB strefa | werdykt |
|---|---|---|---|---|---|---|---|
| player_tackles_for OVER | 36 164 | −36,2 [−45,3; −26,6] | 13 789 / 13 862: +3,3 / +0,9 | 9 791 | −30,1 [−46,7; −13,4] | 3 065 / 3 086: +3,0 / +0,5 | FAIL (warunek 3) |
| player_tackles_for UNDER | 56 390 | −1,9 [−5,1; +1,4] | 56 390 / 56 390: −0,6 / +0,4 | 0 | - | - | PASS (Superbet nie wystawia) |

Audyt (nie bramka), linie Superbetu OVER, stare p + zainstalowana wobec nowego p
+ kandydata: ΔLL −2,5 [−17,4; +12,1], luka ≥ 0,70 +0,36 → +0,52 pp. Pliki:
`data/refit_2026-12-07c/ab/verdict.json`, `audit_old_vs_new.json`,
`print_sim.json`.

## Niepełny feed odbiorów (pytanie koordynatora)

`metrics.OWN_FEED_MARKER` (commit 7cf7af76) odrzuca drużynowe `totalTackle` bez
`wonTacklePercent`. Odbiory zawodników z `/lineups` nie są tą regułą objęte.
Podział jednostek replayu (linia OVER 0,5, `feed_audit.json`):

| | jednostki | średni wynik | średnia próbki | trafienie OVER 0,5 |
|---|---|---|---|---|
| replay, pełny feed | 188 950 | 1,370 | 1,374 | 0,676 |
| replay, bez znacznika | 10 857 (5,4%) | 0,273 | 0,528 | 0,204 |
| live (wyceniane), pełny feed | 9 432 | 1,317 | 1,272 | 0,670 |
| live, bez znacznika | 0 | - | - | - |

Odbiory zawodników w meczach bez znacznika to ewidentnie wartości zastępcze.
Na liniach wycenianych przez Superbet ich nie ma, ale siedzą w replayu, w krzywej
i w puli DEV (1,0858). Nie zostały tu poprawione, bo to poza zakresem. Przed
ponownym podejściem trzeba je wyciąć z wyniku i z próbki zawodnika.

## E2E

Kopia 2026-12-07 w `data/refit_2026-12-07c/e2e/` (SOFA_NOW 08:40Z), SHEET
z przełącznikiem przesuniętym na ten dzień i bez niego. CONFIDENCE z
hipotetycznym plikiem krzywych (`e2e/calibration_hypothetical.json`, tylko
scratch, nie staged).

- SHEET bez przełącznika: 32 048 wierszy. Na arkuszu jest tylko 2 mecze z
  odbiorami zawodników (348 wierszy).
- `rebuild_plan.player_centre_shrink_stale` z przełącznikiem przesuniętym na 12-07
  zwraca dokładnie te 2 mecze, SHEET `--event-ids` trwa 8,7 min i zajmuje 3,6 GB.
- Wszystkie 348 wierszy odbiorów niosą znacznik, a poza środkiem, p i notą nie
  zmieniło się w nich żadne pole. Przykład: Walukiewicz OVER 0,5, środek 1,167 →
  1,140, p 0,774 → 0,769.
- 20 skrajnych linii wypadło z rozdzielczości modelu, 10 weszło
  (`outside_model_resolution`).
- Żaden wiersz innego rynku się nie zmienił.
- CONFIDENCE: żadna noga nie weszła ani nie wypadła (1 902 nogi). Zmieniła się
  jedna pewność: Mastantuono OVER 0,5, 0,797 → 0,801.
- Pliki prawdziwego dnia (05_sheet, 08_confidence, 11_coupon, PDF) mają md5 przed
  i po identyczne.
- Pełny SHEET dnia bez przełącznika: 23,5 min, szczyt pamięci 38 GB (footprint).

## Co dalej (do decyzji operatora)

- Regułę strefy oprzeć na |luce| (albo na „nie bardziej obiecującej ponad
  wynik") i zamrozić ją przed nowym A/B.
- Mecze bez znacznika feedu odbiorów usunąć z wyniku i próbek zawodników, potem
  ponowić pomiar puli i K.
- Druk nadal przeszacowuje o ok. 9-11 pp. To selekcja względem ceny (x ≥ 0,90),
  więc następny kandydat powinien celować w tę selekcję, a nie w środek.

## Czego nie sprawdzono

- Offsetu line evidence i capu pasma w symulowanym druku.
- Klasy `women` i innych klas osobno: w danych nie ma jednostek klasowych tego klucza.
- player_fouls_drawn_for: nie ma go w replayu.
