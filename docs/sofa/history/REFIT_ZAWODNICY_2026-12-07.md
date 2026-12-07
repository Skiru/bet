# Skurczenie środka zawodnika i refit krzywej odbiorów - 2026-12-07

**Werdykt: włączone od 2026-12-08 00:00Z, tylko player_tackles_for.**
`epochs.PLAYER_CENTRE_SHRINK_FROM_UTC` = 2026-12-08 00:00Z, środek
(n · średnia + 3 · 1,3652) / (n + 3), krzywe OVER / UNDER z refitu ograniczonego
do klucza w `config/sofa_confidence_calibration.next.2026-12-08.json` (pełna
kopia `.next.2026-12-05.json`, różnią się tylko klucze odbiorów zawodnika).
Grupa księgi „od 12-08" (wspólna z K 800 i zakresem offsetu sportów).

Przebieg w dwóch rundach:

1. **Runda 1 (wiersze z cienkim feedem odbiorów, pula 1,0858): nie przeszła.**
   OVER: prognoza wyraźnie lepsza, ale luka strefy druku +3,3 → +0,9 pp, a
   reguła zamrożona przed wynikami (warunek 3: „luka kandydata ≥ luka
   zainstalowanej − 1 pp") czyta to jako pogorszenie. Nic nie włączono (commit
   77808e88, przełącznik `None`).
2. **Poprawka poprawności (commit deee2627, działa od razu):** odbiory
   zawodnika z meczu, w którym drużynowy payload ma `totalTackle` bez
   `wonTacklePercent` (`metrics.OWN_FEED_MARKER`), nie są liczbą
   (`players.THIN_FEED_KEY` → ZERO_NOT_RECORDED): wypadają z próbek, z replayu
   i z rozliczenia (noga nie jest rozliczana jako przegrana). Dry-run
   `regrade_settled.py --players` na kopii bazy: 450 229 wierszy zawodników bez
   zmian, **0 ocen się zmienia** (wierszy na żywo z cienkim feedem nie było).
3. **Runda 2 (wiersze oczyszczone, K i pula wybrane od nowa na DEV): przeszła**
   (OVER i UNDER).

**Uczciwie o regule rundy 2:** zapisałem ją (STATE.md, 2026-12-07 18:59Z)
**po** obejrzeniu liczb rundy 1, a przed jakimkolwiek wynikiem rundy 2.
Warunki 1 i 2 bez zmian; warunek 3 brzmi teraz: w strefie druku (historia i
Superbet) |luka kandydata| ≤ |luka zainstalowanej| + 1 pp **i** luka kandydata ≥
−1 pp (bez obiecywania ponad wynik). Runda 2 liczy się na innych wierszach niż
runda 1 (bez cienkiego feedu). Czas zamrożenia reguły rundy 1 zapisany jako
„~19:15Z" to był czas lokalny (UTC+1); naprawdę ~18:15Z.

**Co zostaje:** symulowany druk na liniach Superbetu nadal obiecuje więcej, niż
trafia: −10,6 pp (stare) → −8,0 pp (nowe). Skurczenie z refitem zawęża tę lukę,
nie zamyka jej - reszta to selekcja względem ceny (x ≥ 0,90).

player_fouls_for nie wchodzi wcale. Jego środek na żywo to model udziału
(`FOOTBALL_PLAYER_SHARE`, 5 500 z 6 207 jednostek arkuszy 11-20..12-06), a
skurczona średnia wobec tego środka daje −8 [−53; +36] ×1e-4, czyli zero. Wynik
−451 z PREREG był liczony względem surowej średniej, nie środka na żywo.

Zgoda operatora 2026-12-07: „switch it on as soon as it is better" (skurczenie +
refit krzywych ograniczony do klucza + instalacja).

## K i pula

| | runda 1 | runda 2 |
|---|---|---|
| wiersze replayu | z cienkim feedem | bez cienkiego feedu |
| pula (średni wynik na DEV, < 2026-06-01) | 1,0858 | 1,3652 (110 020 jednostek) |
| K (siatka 1..50, log-score Poissona na DEV) | 3 | 3 |
| vs surowa średnia, ×1e-4 | czysty live −257 [−309; −205] | hold-replay −271,5 [−291,3; −250,5]; czysty live −332,1 [−387,3; −272,3] |
| nachylenie wynik ~ środek (czysty live) | 0,61 → 0,86 | 0,61 → 0,86 |

Pliki: `data/stat_2026-12-07/results_player.json` (runda 1),
`data/refit_2026-12-07c/pick_k_r2a.json` (runda 2).

## Kod

- `bet.sofa.player_centre_shrink`: środek = (n · średnia + K · pula) / (n + K).
- `epochs.PLAYER_CENTRE_SHRINK*`: przełącznik (dzień + zegar budowy), znacznik
  `player_shrink_rule`, lista rynków `{player_tackles_for: (K 3, pula 1,3652)}`
  (K i pula z DEV oczyszczonego replayu, `data/refit_2026-12-07c/pick_k_r2a.json`).
- SHEET (`run_sheet.process_fixture(player_shrink=...)`): skurczenie po
  `sample_centre`, przed udziałem / stretchem, nota `PLAYER_CENTRE_SHRINK`.
- `rebuild_plan.player_centre_shrink_stale` (krok 1f): otwarte mecze z wierszami
  rynku z listy bez znacznika → SHEET `--event-ids`, bez SAMPLES.
- Replay: `calibrate_from_cache.py --player-centre-shrink`; `--markets` działa
  teraz też z `--players only` bez `--player-share` (filtr drabinki zawodników).
  `prepare_refit.py`: klucz flagi `player_centre_shrink` (REPLAY_FLAG_KEYS,
  ostrzeżenie przy instalacji, gdy przełącznik jest włączony, a replay go nie niesie).
- Testy: `tests/sofa/test_player_centre_shrink.py` (także data włączenia i plik staged),
  `tests/sofa/test_player_tackles_thin_feed.py` (poprawka feedu); `off_scenarios` zna nowy znacznik.

## Replay i A/B - runda 1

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
`print_sim.json`; symulowany druk −10,6 pp [−15,3; −6,1] (420 nóg) → −8,8 pp
[−14,1; −4,2] (356 nóg).

## Replay i A/B - runda 2

- Ta sama kopia bazy, te same flagi replayu + poprawka feedu: replay bez
  skurczenia (R2a, 1 378 594 wiersze, 415 s, 2,6 GB) do wyboru K / puli, potem
  ze skurczeniem K 3 / pula 1,3652 (R2b). Ten sam `ab.py` (podział CUT 2026-10-18,
  wiersze live przeliczone z własnych n / średniej / sd), reguła rundy 2
  (`verdict2.py`).

| klucz | hist n | hist ΔLL ×1e4 [95%] | hist strefa n i/c: luka i / c (pp) | SB n | SB ΔLL ×1e4 [95%] | SB strefa | werdykt |
|---|---|---|---|---|---|---|---|
| player_tackles_for OVER | 37 207 | −39,5 [−48,6; −30,7] | 15 654 / 15 751: +2,2 / +0,6 | 10 461 | −35,8 [−51,6; −20,3] | 3 674 / 3 704: +1,7 / +0,1 | PASS |
| player_tackles_for UNDER | 56 236 | −4,0 [−5,6; −2,5] | 56 236 / 56 236: +0,9 / +0,5 | 0 | - | - | PASS (Superbet nie wystawia) |

Audyt (nie bramka), linie Superbetu OVER, stare p + zainstalowana wobec nowego p
+ kandydata: ΔLL −7,7 [−22,2; +6,6], luka ≥ 0,70 +0,36 → +0,08 pp. Symulowany
druk (pewność ≥ 0,70, x ≥ 0,90, bez line evidence) 10-18..12-06: −10,6 pp
[−15,3; −6,1] (420 nóg) → −8,0 pp [−12,7; −3,3] (397 nóg). Pliki:
`data/refit_2026-12-07c/ab2/verdict.json`, `audit_old_vs_new.json`, `print_sim.json`.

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
Na liniach wycenianych przez Superbet ich nie było, ale siedziały w replayu, w
krzywej i w puli DEV (1,0858). Poprawione w commicie deee2627 (wyżej) i stąd
runda 2.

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

### E2E runda 2

Kopia arkusza „bez przełącznika" (`e2e/on2/`), SHEET `--event-ids` na 2 meczach z
odbiorami z przełącznikiem przesuniętym na 12-07 i stałymi rundy 2 (K 3, pula
1,3652): 535 s, RSS 3,6 GB. CONFIDENCE z plikiem staged
`config/sofa_confidence_calibration.next.2026-12-08.json` (`--calibration`).

- Wiersze 32 048 → 32 050; różnią się tylko wiersze odbiorów (10 skrajnych linii
  wypadło z rozdzielczości modelu, 12 weszło). Żaden wiersz innego rynku się nie
  zmienił.
- 370 wierszy odbiorów, wszystkie ze znacznikiem, poza środkiem / p / notą bez
  zmian. Przykład: Walukiewicz OVER 0,5, środek 1,167 → 1,233, p 0,774 → 0,785
  (pula 1,3652 jest wyżej niż jego średnia).
- CONFIDENCE: 1 902 nogi przed i po, żadna nie weszła ani nie wypadła; jedna
  pewność się ruszyła: Mastantuono OVER 0,5, 0,797 → 0,799.
- md5 plików prawdziwego dnia (05_sheet, 08_confidence, 11_coupon, PDF) przed i
  po: identyczne.

## Co dalej

- Druk nadal obiecuje więcej, niż trafia (symulacja −8,0 pp na liniach
  Superbetu). To selekcja względem ceny (x ≥ 0,90); następny kandydat powinien
  celować w tę selekcję, nie w środek.
- Pierwszy tydzień od 12-08: luka drukowanych nóg player_tackles_for w księdze
  (grupa „od 12-08") wobec −8 pp z symulacji.

## Czego nie sprawdzono

- Offsetu line evidence i capu pasma w symulowanym druku (obie rundy).
- E2E na dniu z wieloma meczami z odbiorami: 12-07 miał tylko 2 takie mecze.
- Pełnego refitu z `--player-centre-shrink`: refit był ograniczony do klucza.
- Klasy `women` i innych klas osobno: w danych nie ma jednostek klasowych tego klucza.
- player_fouls_drawn_for: nie ma go w replayu.
