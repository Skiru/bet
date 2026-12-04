# Refit koszykówki z kształtem NBA - 2026-12-04 (odrzucony)

**Decyzja: nie instalować.** Przefitowana krzywa koszykówki jest gorsza od
zainstalowanej na rozliczonych liniach Superbetu: ogółem i dla NBA, z
przedziałami powyżej zera. Gorsza jest też na teście historii. 12-05 czyta
dalej `config/sofa_sport_confidence_calibration.next.2026-11-07.json`;
pliku `.next.2026-12-05.json` dla sportów nie ma.

Zgoda operatora 2026-12-04: „ZGADZAM SIĘ NA WSZYSTKO - INSTALUJ”. Obejmuje
refit kluczy, których środek zmienił się dziś, z instalacją tylko po
przejściu A/B. Metoda jak w `REFIT_KOSZ_SEZON_2026-10-22.md`.

## Co zmieniono w kodzie (zostaje)

`fit_sport_confidence.py --bb-nba-shape auto|on|off` odtwarza
`epochs.BB_NBA_SHAPE` w wierszach walk-forward i na każdym rozliczonym dniu
(`sport_confidence.walk_forward_rows` / `settled_shadow_rows` / `score_game`,
`ScoreModel.game_noise`).
- `auto` to reguła dnia `--before`: jedna wartość dla historii i dla linii.
  Od 12-05 poranne line evidence czyta więc linie NBA na p z kształtem, tak jak
  drukuje SPORT_CONFIDENCE.
- Fit zapisuje `fitted_from.bb_nba_shape`. Przełącznik schodzi z
  `unreplayed_switches`, gdy fit go niesie.
- `off` daje wiersze bajt w bajt jak wcześniej. Sprawdzone na kopii: 278 713
  wierszy walk-forward 2025-11-10..11-13 i 25 767 wierszy rozliczonych
  11-20 / 11-21.
- Testy: `tests/sofa/test_bb_nba_shape_refit.py`.

## Dane i fity

- **Baza:** `data/refit_2026-12-04/sofa_copy.db` (`VACUUM INTO` 12-04,
  61,4 GB), tylko do odczytu.
- **Sekcja koszykówki jest kompozytem**, każdy składnik z tymi samymi opcjami
  co zainstalowany:
  - F1: baza A7 `--before 2026-10-14 --bb-freshness on --league-rate-rule
    --market-lines data/a7_odds/basketball.jsonl`;
  - F2: total / handicap / team_total `--before 2026-10-16`;
  - F3: 15 kluczy okresów `--before 2026-11-06 --bb-period-market-lines on`.
- **Ramiona:**
  - „on”: reguła włączona;
  - „off”: kontrola, ta sama kompozycja, mecze NBA bez reguły
    (`control.py` + `merge_control.py`);
  - „installed”: zainstalowana krzywa.
- Wszystkie trzy ramiona czytane na tym samym p (estymator z kształtem NBA,
  czyli to, co 12-05 drukuje).
- Pewność to `lo95` kubełka, bez line evidence i bez wymogu dopuszczenia.
- Każdy fit: ok. 47 min, 9,5 GB RSS.

## A/B (`data/refit_2026-12-04/nba/ab.py`, `ab_summary.txt`)

Różnica log loss na linię, w nawiasach 95% CI z bootstrapu po meczach.
Dodatnia wartość oznacza, że refit jest gorszy.

| zbiór | grupa | linie / mecze | refit - zainstalowana | kontrola - zainstalowana | refit - kontrola |
|---|---|---|---|---|---|
| linie Superbetu 10-18..12-03 | wszystkie | 465 783 / 5 478 | +0,00028 [+0,00022; +0,00034] | +0,00027 [+0,00021; +0,00033] | +0,00001 [+0,00001; +0,00002] |
| | NBA | 116 799 / 314 | +0,00029 [+0,00015; +0,00042] | +0,00027 [+0,00014; +0,00040] | +0,00002 [+0,00001; +0,00003] |
| | inne ligi | 348 984 / 5 164 | +0,00027 [+0,00021; +0,00033] | +0,00027 [+0,00021; +0,00033] | +0,00001 [+0,00000; +0,00001] |
| test historii (hold-out fitów) | wszystkie (bez NBA w oknach) | 187 721 / 3 269 | +0,00048 [+0,00035; +0,00061] | +0,00048 [+0,00036; +0,00061] | -0,00000 |

Kalibracja przy pewności ≥ 0,70 (zrealizowane - pewność, pp):

| grupa | zainstalowana | refit |
|---|---|---|
| Superbet, wszystkie | +1,0 [-1,1; +3,3] (2 648) | -0,7 [-3,6; +2,2] (1 551) |
| Superbet, NBA | -7,3 [-14,1; -0,7] (388) | -7,0 [-15,6; +0,6] (261) |
| Superbet, inne | +2,5 [+0,1; +4,7] (2 260) | +0,6 [-2,4; +3,5] (1 290) |
| historia | +1,9 [-0,2; +4,0] (2 883) | +2,3 [-0,4; +4,9] (1 791) |

Bramka (wszystkie warunki muszą przejść) odrzuca refit pięć razy:
- log loss na liniach Superbetu gorszy dla wszystkich i dla NBA;
- log loss na teście historii gorszy;
- kalibracja ≥ 0,70 na liniach Superbetu traci ponad 1 pp: wszystkie +1,0 → -0,7,
  inne ligi +2,5 → +0,6.

## Wnioski

- **Strata nie pochodzi z reguły NBA.** Kontrola bez reguły jest tak samo gorsza.
  Traci sam refit tych okien na dzisiejszych danych, tak jak 10-22. Różnica
  refit - kontrola jest pomijalna (+0,00001 do +0,00002).
- **Zainstalowana krzywa obiecuje za dużo na liniach NBA przy ≥ 0,70** na
  dzisiejszym p: -7,3 pp na 388 liniach, przed line evidence. Refit tego nie
  naprawia (-7,0). Line evidence obniża te nogi kluczem i ceną. Do obserwacji:
  przesunięcia NBA w porannym line evidence (`model-state.md` (e)).

## Czego nie sprawdzono

- Okna hold-out fitów (przed 10-14 / 10-16 / 11-06) nie mają meczów NBA (koniec
  przerwy między sezonami), więc test historii nie ocenia NBA.
- Krzywe per klucz nie były oceniane osobno dla instalacji. Bramka jest dla
  całej sekcji, jak w precedensie 10-22.
