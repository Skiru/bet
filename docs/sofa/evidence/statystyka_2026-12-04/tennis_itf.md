# Tenis ITF - bias gemów modelu punktowego (2026-12-04, pomiar read-only)

Workstream `tennis_itf` przebiegu "statystyka najpierw" 2026-12-04. Skrypty i wyniki:
`data/stat_2026-12-04/tennis_itf/` (`wf_base.py` -> `diag_base.md`, `wf_fmt.py` + `ana_variants.py`
-> `variants.md`, `ana_calib70.py` -> `calib70.md`, `live_check.py` / `live_ana.py` -> `live_bias.md`,
`live_round.py`). Nic, co czyta pipeline; żadnej zmiany kodu ani konfiguracji.

## Werdykt

Bias +0.67 gema to **nie** siła serwisu ITF ani prior cienkich graczy, tylko **format decydującego seta**.
Od 2026-03 Sofascore ma w cache kwalifikacje ITF; w kwalifikacjach M15 / M25 / W15 / W35 decyduje
super tie-break (98% trzysetówek), w drabince głównej pełny set (~99%; W50+ kwalifikacje też pełne).
`tennis_point_model.DeciderBook` liczy format per `uniqueTournament` (w ITF = jedna edycja tygodniowa)
większością >= 3 wcześniejszych trzysetówek - miesza kwalifikacje z drabinką: trafia format w 24%
(M, kwal.) / 41% (K, kwal.) i 74% / 83% (drabinka). Każdy błąd to ~8.4 gema na trzysetówce.

Poprawka A0 (klucz księgi `(turniej, kwalifikacje)`, poniżej 3 trzysetówek - większość puli as-of
`(tier, płeć, kwalifikacje)` przy >= 20, inaczej pełny set) usuwa większość biasu i przechodzi bramkę na
historii. **Na kupon dziś prawie nie wpływa**: model punktowy nie wycenia live `games_total` ani
`games_won_for` (werdykt 11-05: zostały na obecnym estymatorze), a gemy w secie 1 / 2 i handicapy setowe
nie czytają decydującego seta.

## Liczby (walk-forward as of, test 2026-06-01..12-04, ukończone bo3, bootstrap meczów 95%)

Próba: 35 117 meczów (wszystkie CH / TOUR / UTR / ITF z serwisem + 14 000 losowych ITF bez serwisu).
Bias = prognoza - wynik (suma gemów; super tie-break = 1 gem, konwencja pipeline'u).

| grupa | n | bias obecny | bias A0 | log score sumy gemów A0 - obecny | log score gemów zawodnika (oba) A0 - obecny |
|---|---|---|---|---|---|
| wszystko | 35 117 | +0.32 [+0.26, +0.37] | +0.12 [+0.06, +0.17] | -0.0526 [-0.0571, -0.0485] | -0.0978 [-0.1052, -0.0907] |
| ITF M | 7 498 | +0.71 [+0.59, +0.81] | +0.17 [+0.06, +0.27] | -0.1699 [-0.1852, -0.1553] | -0.3178 [-0.3423, -0.2943] |
| ITF K | 6 342 | +0.65 [+0.53, +0.78] | +0.17 [+0.05, +0.29] | -0.0904 [-0.1070, -0.0751] | -0.1659 [-0.1910, -0.1399] |
| ITF M drabinka | 3 717 | -0.71 [-0.89, -0.53] | -0.04 [-0.21, +0.14] | -0.1515 | -0.2865 |
| ITF M kwalifikacje | 3 781 | +2.10 [+2.00, +2.20] | +0.37 [+0.27, +0.46] | -0.1879 | -0.3485 |
| ITF K drabinka | 3 652 | -0.20 [-0.38, -0.01] | +0.19 [+0.02, +0.38] | -0.0973 | -0.1752 |
| ITF K kwalifikacje | 2 690 | +1.80 [+1.65, +1.93] | +0.13 [-0.01, +0.27] | -0.0811 | -0.1531 |
| CH / TOUR / UTR | 15 277 | bez zmian | bez zmian | 0 (identyczne symulacje) | 0 |

Brier na 7 liniach (18.5-24.5) ITF M -0.0198, K -0.0119 (przedziały wykluczają 0). Surowa kalibracja
sumy gemów przy p >= 0.70 (linie połówkowe 16.5-26.5, bez krzywej): ITF trafione - deklarowane +6.4 pp
[+6.0, +6.8] -> +2.5 [+1.9, +3.0], tyle co CH +1.9 / TOUR +2.0 / UTR +1.9 (te bez zmian).
Wariant z mieszanką formatów (AM, q = udział super tie-breaków as of) daje to samo (ITF K kwal. lepiej,
-0.107 vs -0.081) za cenę zmiany `simulate`; A0 jest mniejszy.

Gemy w secie (rynki live modelu): bias ITF set 1 -0.06 / +0.03, set 2 +0.11 / +0.16 (M / K) - mały,
we wszystkich poziomach podobny (CH set 2 +0.09); krzywe per klucz to pokrywają.

## Przyczyny sprawdzone i odrzucone

- **Siła serwisu / hold:** na meczach ze statystykami serwisu przewidywany odsetek wygranych punktów
  serwisowych - rzeczywisty: CH -0.3 / -0.4 pp, TOUR +0.7 / +0.4, UTR -0.1 / -0.1 (M / K). Mecze ITF
  testu nie mają statystyk serwisu (0), więc bezpośredni test ITF niemożliwy; set 1 ITF ma bias ~0,
  więc poziom holdu nie jest istotnie zawyżony.
- **Krecze / walkowery:** mecz nieukończony nie uczy ratingów (`PointModel.update`), księgi formatów
  ani krzywych (`fit_tennis_point_curves.py` bierze `m.completed`), live jest zwrotem (`settle.RETIRED`).
  Pomiar też tylko na ukończonych.
- **Prior cienkich graczy:** gradient (ITF 0 meczów +3.58, 1-9 +1.93) to głównie kwalifikanci, czyli
  format. Po A0 w drabince zostaje mniejszy: 1-9 meczów +0.56 [+0.17, +0.99] (n 566), 10-39 +0.24,
  40+ -0.07 - trop drugiego rzędu, nie mierzony dalej.

## Live (05_sheet 2026-11-20..12-03, ukończone, centrum SHEET - wynik)

- Gemy w secie (model punktowy) ITF drabinka: set 1 -0.13 [-0.29, +0.04], set 2 +0.18 [+0.01, +0.36]
  (511 meczów). Ocenionych wierszy z kwalifikacji ITF: 0 (02_fixtures ma 278 takich meczów w 14 dniach).
- `games_total` (obecny estymator, nie model punktowy): ITF drabinka -0.86 [-1.34, -0.37] (511),
  `sample_mean` ITF M -0.84 / K -0.54. **Podejrzenie, niezmierzone:** próba 20 ostatnich meczów zawiera
  kwalifikacje z super tie-breakiem liczonym jako 1 gem.
- Wiersze serwisowe meczu (asy / pb / punkty) w ITF live: 0 - nic z ITF nie drukuje się z tych kluczy.

## Zmiana na live (jeśli architekt zechce)

1. `PointMatch.qualifying: bool = False`; `point_match_from_event`: `roundInfo.name == "Qualifications"`
   lub "qualif" w nazwie turnieju (wszystkie 283 668 meczów historii są w `sofa_listed_event`; obecność `roundInfo` w każdym nie liczona).
2. `DeciderBook`: liczniki per `(tournament, qualifying)` + pula `(tier, gender, qualifying)`; reguła A0
   jak wyżej; `decider_is_tiebreak` dostaje mecz zamiast samego turnieju.
3. `tennis_point_sheet.fixture_match`: `round_name` z 02_fixtures.
4. Przełącznik `TENNIS_ITF_DECIDER` (np. `TENNIS_ITF_DECIDER_FROM_UTC`, następny dzień 00:00Z), marker
  `("tennis_decider_rule", "decider_by_round_v1", "tennis")` na każdym wierszu tenisa; `rebuild_plan`
  re-runuje SHEET jak przy `TENNIS_POINT_MODEL_MARKER`.
5. Bez refitu dla kluczy live: set 1 / 2 i handicapy setowe nie czytają decydującego seta; serwisowe
  meczu uczone na meczach ze statystykami (CH / TOUR / UTR, 0 super tie-breaków). Tam, gdzie flaga się
  zmienia (ITF), p seta 1 / 2 przesunie się o szum Monte Carlo (strumień RNG, sd ~0.007 przy 4 000) -
  dlatego przełącznik, nie "correctness fix".
6. Właściwa wartość: ponowny pomiar `games_total` / `games_won_for` z modelu punktowego (11-05: remis z
  obecnym, gorszy od ceny, p >= 0.70 zawyżał 0.761 -> 0.632) na liniach Superbetu po 11-05 z A0 i ich
  własne krzywe - to dopasowanie krzywych, wymaga zgody operatora.

## Nie sprawdzone

E2E na kopii dnia (on / off); krzywe punktowe nie refitowane i nie weryfikowane z A0; linie Superbetu
(`games_total` / `games_won_for`) z A0; próba obecnego estymatora a kwalifikacje; UTR +0.3 (format pełny,
źródło niezmierzone); prior cienkich graczy po A0.
