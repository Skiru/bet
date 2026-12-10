# Tor A H2: jointy strzałów / fauli / spalonych ze środków brzegowych - 2026-12-09

**Werdykt: przełącznik `epochs.DERIVED_MARGINAL_CENTRES_V2` włączony od
2026-12-10 00:00Z; krzywe jointów z refitu ograniczonego do kluczy
(`config/sofa_confidence_calibration.next.2026-12-10.json`, md5 c7d125f6…): 15 z 35
zainstalowanych jednostek wymienionych, 20 zostaje na krzywych 12-08.**

Zgoda operatora 2026-12-09 ~15:05Z („zacommituj, spushuj i włącz" tor A
punkt 1): shots / fouls / offsides do zbioru jointów czytających środki
brzegowe, przełącznik od 2026-12-10 00:00Z, refit krzywych tych jointów na
kopii bazy i instalacja (tylko te klucze, tylko w dzień 12-10, nigdy w 12-09).
Grupa księgi „od 12-10".

## Co się zmienia

`both_over_` / `most_` / `handicap_` baz shots_for, fouls_for, offsides_for
brały średnią i wariancję surowej próbki 10 meczów stron (decyzja z 10-07,
nigdy niezmierzona). Od przełącznika joint czyta środki wierszy brzegowych
obu stron (`marginal_centred_stats`; strona bez drabinki Superbetu - formuła
SHEET, `DERIVED_SHEET_MARGINS`), jak jointy goli / rożnych / celnych / kartek
od 10-07. Na Superbecie (oferty 12-08 / 12-09) z tych rynków są:
both_over_shots, both_over_fouls, both_over_offsides, most_shots,
handicap_shots; most_ / handicap_ fauli i spalonych także się zmieniają, gdy
się pojawią. Połowy (shots_1h, fouls_2h, ...) i celne (shots_on_target) - bez
zmian (inne bazy).

Pomiar (już w repo, 54f45e15; `docs/sofa/evidence/tor_a_reszty_srodka_2026-12-09.md`,
H2): log loss linii na hold-oucie ×1e3, joint ze środków brzegowych minus
joint z surowej próbki: strzały -57,77 [-67,04; -48,28], faule -23,01
[-28,73; -17,62], spalone -16,30 [-21,26; -12,23]; od 10-21 strzały -65,3
[-84,0; -49,1].

## Kod (commit 26558c0a)

- `epochs.DERIVED_MARGINAL_CENTRES_V2*`: przełącznik (dzień + zegar budowy),
  znacznik `joint_centres_rule`, `derived_marginal_centres_metrics(date, at)`
  (zbiór 10-07 + trzy bazy pod przełącznikiem).
- `run_sheet`: środki brzegowe i `sheet_derived_margins` dla zbioru z
  przełącznika; `stamp_joint_centres_v2` na wierszach dziewięciu rynków.
- `rebuild_plan.joint_centres_v2_stale` (krok 1g): otwarte mecze z jointem
  bez znacznika → SHEET `--event-ids`, bez SAMPLES.
- Replay: `calibrate_from_cache --derived shots,fouls,offsides`
  (`JOINT_BASES`); `prepare_refit` ostrzega przy instalacji, gdy `derived`
  replayu nie zawiera którejś z trzech baz.
- `fit_joint_curves.py --replayed-rows`: krzywe per linia (mężczyźni) i klasy
  `women` z wierszy replayu (ta sama bramka); domyślne bazy bez shots / fouls /
  offsides (surowa ścieżka ich odmawia).
- `audit_ledger`: grupa „od 12-10"; test w przód `T-JOINT-CENTRES-V2-FORWARD`.
- Testy: `tests/sofa/test_derived_marginal_centres_v2.py`.

## Refit

Kopia bazy `data/refit_2026-12-09/sofa.db` (`VACUUM INTO`, 62,5 GB). Z kopii (i tylko z niej)
usunięto 18 212 starych wierszy dziewięciu rynków, potem replay
`calibrate_from_cache` z flagami piłki refitu ograniczonego z 12-04 oraz
`--derived shots,fouls,offsides --markets <9 jointów>` (`replay_cmd.json`): 5,9 h, rc 0,
1 152 216 meczów, 5 616 458 wierszy, przewidziane 0,4957 / zrealizowane 0,4956.

Reguła zapisana przed wynikiem (`data/refit_2026-12-09/state.md`): jednostka = krzywa per linia
(mężczyźni) albo klucz klasy `women` w `.next.2026-12-08.json`. Kandydat dopasowany na wierszach
replayu przed 2026-10-18; zainstalowana krzywa (dopasowana przed 10-17 na surowym p) - obie czytane
przy NOWYM p na wierszach 2026-10-18..12-08. Wymiana, gdy kandydat przechodzi bramkę
`fit_joint_curves` (`new_market_gate`, jednostronna) i różnica log loss (kandydat − zainstalowana,
bootstrap po meczach 1000) ma górną granicę 95% < 0. Krzywa wstawiona = dopasowanie na wszystkich
wierszach do 12-09. Jednostki bez zainstalowanej krzywej nie są dodawane (tylko raport).

Wymienione (15; ΔLL ×1e3 [95%], luka w strefie druku ≥ 0,70: zainstalowana → nowa, pp):

| jednostka | n bramki | ΔLL | luka zainst. | luka nowa |
|---|---|---|---|---|
| both_over_fouls UNDER 10,5 | 970 | −3,66 [−5,26; −2,28] | +7,6 | +2,3 |
| both_over_fouls UNDER 11,5 | 2 428 | −3,85 [−5,36; −2,16] | +5,1 | +0,9 |
| both_over_fouls UNDER 12,5 | 4 712 | −2,45 [−4,07; −0,84] | +3,0 | +1,0 |
| both_over_fouls UNDER 13,5 | 5 169 | −1,63 [−2,85; −0,37] | +1,7 | +1,2 |
| both_over_offsides UNDER 1,5 | 6 915 | −5,98 [−8,39; −3,45] | +1,8 | +0,9 |
| handicap_fouls OVER 2,5 | 2 286 | −5,50 [−7,48; −3,61] | +2,2 | −0,4 |
| handicap_fouls OVER 3,5 | 2 371 | −7,76 [−10,62; −4,86] | −1,8 | +2,0 |
| handicap_fouls OVER 4,5 | 1 730 | −12,37 [−17,47; −6,60] | −5,4 | −1,8 |
| handicap_fouls OVER 5,5 | 962 | −14,34 [−24,41; −3,94] | −6,5 | +4,2 |
| handicap_fouls OVER 6,5 | 402 | −30,44 [−50,60; −11,47] | −10,5 | −0,5 |
| handicap_offsides OVER 1,5 | 14 227 | −8,34 [−10,31; −6,22] | +2,3 | +1,3 |
| handicap_offsides OVER 2,5 | 14 536 | −3,85 [−5,56; −2,00] | +0,2 | +1,1 |
| handicap_offsides OVER 4,5 | 1 370 | −8,85 [−18,21; −0,29] | −3,0 | +0,4 |
| most_shots OVER (strona) | 2 459 | −8,57 [−10,45; −6,57] | +7,6 | +1,8 |
| women both_over_fouls UNDER | 1 785 | −5,87 [−9,63; −2,21] | +6,1 | +4,2 |

Zostają na krzywych 12-08 (20): przedział ΔLL obejmuje 0 albo kandydat nie przeszedł bramki.
Wśród nich są jednostki, które przy nowym p w strefie druku obiecują za dużo (luka zainstalowanej):
handicap_fouls OVER 7,5 −11,5 pp (kandydat n 137 < 300), both_over_fouls OVER 5,5 / 6,5 −3,6 pp,
both_over_shots UNDER 15,5 −3,2 pp, both_over_shots OVER 5,5 −2,5 pp; jedna jest gorsza u kandydata
(both_over_shots UNDER 17,5: ΔLL +29,7 [+1,9; +50,6], kandydat nie przeszedł bramki). Te jednostki
czyta obniżenie z dowodów linii (tylko obniża). Pełna lista: `data/refit_2026-12-09/ab/verdict.json`.

Bez zainstalowanej krzywej, kandydat przechodzi bramkę - NIE dodane (reguła): both_over_shots
UNDER 10,5 / 12,5 / 13,5 / 14,5 i OVER 6,5 / 7,5, both_over_offsides OVER 0,5, handicap_fouls
OVER 0,5 / 1,5, handicap_offsides OVER 0,5, most_fouls OVER. To osobna decyzja (nowe klucze).

**Dopisek 2026-12-10 ~06:30Z - zgoda operatora („DODAJ!"):** tych 11 jednostek dodano do
`.next.2026-12-10.json` przed pierwszym CONFIDENCE dnia 12-10 (dzień nie jest mieszany - nic
nie było zbudowane). Krzywe z tego samego A/B uruchomionego ponownie z zapisem nowych
jednostek (`data/refit_2026-12-09/ab_new/`, werdykt identyczny bajt w bajt z `ab/`),
`stage_add.py`; md5 pliku 91a71b5c…; test
`test_12_10_carries_the_eleven_new_joint_units`.

Plik: `config/sofa_confidence_calibration.next.2026-12-10.json` = pełna kopia `.next.2026-12-08.json`
z 15 jednostkami wymienionymi, `effective_from` 2026-12-10T00:00:00Z, `fitted_from.
key_limited_refit_2026_12_09_joint_centres`. Sprawdzone: `calibration_path_for("2026-12-09",
12-10 05:00Z)` → `.next.2026-12-08.json`, `("2026-12-10", 12-09 23:00Z)` → `.next.2026-12-08.json`,
`("2026-12-10", 12-10 05:00Z)` → `.next.2026-12-10.json`; różnica plików tylko w 14 krzywych linii
dziewięciu rynków + 1 klasie `women` (test `test_12_10_reads_the_joint_refit_staged_for_it`).

## E2E

Kopia dnia 2026-12-08 (`data/refit_2026-12-09/e2e/`, baza = kopia
`VACUUM INTO`), `run_sheet.main --event-ids 16938782` (Barcelona - Man City)
dwa razy w procesie z przełącznikiem przestawionym na 2026-12-08 00:00Z
(„on") i wyłączonym („off"); nic nie zapisano w `runs/sofa/<dzień>/`.

| wiersz | off: centrum → p | on: centrum → p |
|---|---|---|
| both_over_shots 9,5 OVER | 13,93 → 0,910 | 9,98 → 0,514 |
| both_over_shots 11,5 OVER | 13,93 → 0,764 | 9,98 → 0,330 |
| most_shots Barcelona | 4,70 → 0,726 | 3,37 → 0,622 |
| handicap_shots Barcelona -3,5 | 4,70 → 0,561 | 3,37 → 0,484 |
| both_over_fouls 7,5 OVER | 8,51 → 0,615 | 9,06 → 0,704 |
| both_over_offsides 1,5 OVER | 0,73 → 0,169 | 1,29 → 0,366 |

Środki brzegowe (bez zmian w obu przebiegach): shots_for Barcelona 15,09,
City 11,53. Wiersze brzegowe identyczne; każdy zmieniony wiersz niesie
znacznik, żaden inny wiersz się nie zmienił. Joint strzałów nie liczy już z
surowej średniej 13,93, tylko ze środka City 11,53 (oczekiwane minimum 9,98).

## Czego nie sprawdzono

- Przełącznik nie przeszedł prawdziwej przebudowy dnia (`rebuild_day.py`); E2E tylko na kopii.
- `prepare_refit install` nie był uruchamiany - plik jest datowanym plikiem staged (dzień 12-10 czyta
  go przez `calibration_path_for`), zainstalowany plik się nie zmienił.
- Dowody linii (`line_evidence`) tych kluczy nie są budowane od nowa (precedens
  `PLAYER_CENTRE_SHRINK` 12-07; offset tylko obniża); obecne offsety dopasowano na wierszach
  starego p (np. both_over_fouls OVER −0,049).
- Linii Superbetu (które drabinki naprawdę wystawia) nie sprawdzano.
- 20 jednostek zostaje na krzywych dopasowanych przy surowym p - kilka obiecuje w strefie druku
  za dużo (lista wyżej).
