# Pomiar: line evidence sportów mierzonych (koszykówka, siatkówka, CS2) - 2026-12-07

Pomiar tylko do odczytu. Nic nie jest zainstalowane ani włączone.
Pre-rejestracja: `data/refit_2026-12-07b/PREREG.md` (kopia 1:1 na końcu).
Skrypt: `scripts/sofa/measure_line_evidence_sports.py`, test:
`tests/sofa/test_measure_line_evidence_sports.py`. Wynik:
`data/refit_2026-12-07b/result.json`, log `eval.log`.

## Werdykt

| wariant | co zmienia | werdykt |
|---|---|---|
| VB | koszykówka: offset gap (K 800) na każdej linii | NOT_PASSED (S1 CI log loss przecina 0; S2, S3 CI > 0 - gorzej) |
| VBs | koszykówka: offset klucza tylko przy krzywej ≥ 0,70 | NOT_PASSED (drukowane nogi bez zmian, −9,9 pp < −1 pp) |
| **VBgs** | **koszykówka: offset gap, tylko przy krzywej ≥ 0,70** | **PASSED** |
| VV1 | siatkówka: offset gap na każdej linii | NOT_PASSED (kalibracja druku gorsza: −0,5 → +3,4 pp) |
| **VV2** | **siatkówka: offset klucza tylko przy krzywej ≥ 0,70** | **PASSED** |
| VV12 | siatkówka: gap + zakres | NOT_PASSED (kalibracja druku gorsza, jak VV1) |
| VC | CS2: offset gap na każdej linii | NOT_PASSED (S1 CI log loss przecina 0; kalibracja druku gorsza) |
| **VCs** | **CS2: offset klucza tylko przy krzywej ≥ 0,70** | **PASSED** |
| VCgs | CS2: gap + zakres | NOT_PASSED (kalibracja druku gorsza: +0,2 → +4,5 pp) |

Wniosek:
- **Zakres offsetu.** Offset jest mierzony na liniach z krzywą ≥ 0,70
  (`PRINTABLE_FROM`). Dziś jest odejmowany od każdej linii. W koszykówce,
  siatkówce i CS2 ograniczenie go do linii ≥ 0,70 poprawia prognozę na
  wszystkich trzech splitach. Największy efekt jest w siatkówce: log loss
  −0,15 do −0,23 na linię. Te trzy sporty mają próg 0,70, więc sam zakres
  nie zmienia ani jednej drukowanej nogi.
- **Koszykówka: offset gap, ale tylko w zakresie ≥ 0,70.** Na teście
  potwierdzającym drukowane nogi przechodzą z −9,9 pp do +5,1 pp
  (realised − pewność). Druk spada ze 170 do 115 nóg. 92 wypadające nogi
  realizowały −20,0 pp pod swoją pewnością. To poprawka kalibracji, a nie
  przewaga nad ceną: ROI drukowanych nóg −14,9 → −1,7%, kolumna drugorzędna.
- **Siatkówka i CS2: offset gap NIE.** Na liniach ≥ 0,70 zaniża pewność
  (drukowane +3,4 pp i +4,5 pp ponad pewność). Kalibracja druku się
  pogarsza, a log loss na ≥ 0,70 jest bez różnicy.

## Dane i splity

Wiersze: komponent `sports` porannego fitu `fit_line_evidence.py --before
2026-12-07` (przechwycone wejścia `line_evidence.fit`,
`data/refit_2026-12-07/rows.pkl` → `sport_rows.pkl`). Baseline V0 = reguły od
2026-12-08 (gap dla piłki / tenisa / hokeja, K = 800). Krzywe sportów są
dopasowane do 2026-10-06, więc każdy test jest poza próbą także dla krzywych.
Wektoryzowana pewność = `LineEvidence.read`: maksymalna różnica 0,0 na 3 000
losowych liniach każdego splitu, dla V0 i dla każdego „+sport” w gapie.

| split | fit | test | rola |
|---|---|---|---|
| S1 | < 10-24 | 10-24..11-06 | potwierdzający (leady go nie widziały) |
| S2 | < 11-07 | 11-07..12-06 | tu znaleziono leady; tylko „nie gorzej” |
| S3 | < 11-21 | 11-21..12-06 | tylko „nie gorzej” |

Mierzalność S1 (≥ 3 000 linii z krzywą, ≥ 150 nóg printable pod V0):
koszykówka 148 262 / 170, siatkówka 21 335 / 1 166, CS2 8 376 / 152 (tuż nad
progiem). Wszystkie trzy są mierzalne.

## Liczby (Δ = wariant − V0, 95% CI bootstrap po meczach, 2000)

### Koszykówka

| split | V0 druk: nogi, realised − pewność | wariant | Δ log loss (wszystkie z krzywą) | Δ log loss ≥ 0,70 | druk: nogi, realised − pewność | wchodzą / wypadają (realised − pewność) |
|---|---|---|---|---|---|---|
| S1 | 170, −9,9 [−18,2; −1,8] | VB | +0,00097 [−0,00000; +0,00203] | −0,0102 [−0,0188; −0,0016] | 115, +5,1 [−4,2; +13,8] | 37 (+9,2) / 92 (−20,0 [−30,8; −8,9]) |
| S1 | | VBs | −0,00031 [−0,00035; −0,00026] | 0 | 170, −9,9 | 0 / 0 |
| S1 | | **VBgs** | **−0,00036 [−0,00043; −0,00030]** | −0,0102 [−0,0188; −0,0016] | 115, +5,1 [−4,2; +13,8] | 37 (+9,2) / 92 (−20,0) |
| S2 | 460, −6,3 [−11,4; −1,3] | VB | +0,00724 [+0,00627; +0,00824] | −0,0065 [−0,0120; −0,0005] | 211, +1,2 [−5,8; +7,7] | 26 (+5,2) / 275 (−10,8 [−17,2; −4,8]) |
| S2 | | VBs | −0,00007 [−0,00008; −0,00006] | 0 | 460, −6,3 | 0 / 0 |
| S2 | | **VBgs** | **−0,00011 [−0,00015; −0,00007]** | −0,0065 [−0,0120; −0,0005] | 211, +1,2 | 26 / 275 |
| S3 | 197, −7,7 [−15,6; +0,2] | VB | +0,00930 [+0,00775; +0,01083] | −0,0022 [−0,0106; +0,0056] | 94, −1,3 [−11,5; +9,1] | 16 (−2,7) / 119 (−11,8 [−21,9; −2,2]) |
| S3 | | VBs | −0,00010 [−0,00011; −0,00008] | 0 | 197, −7,7 | 0 / 0 |
| S3 | | **VBgs** | **−0,00011 [−0,00017; −0,00006]** | −0,0022 [−0,0106; +0,0056] | 94, −1,3 | 16 / 119 |

Gap koszykówki działa na liniach ≥ 0,70: log loss ↓, a nogi drukowane wracają
do kalibracji. Ten sam gap na liniach < 0,70 psuje prognozę (VB: Δ log loss
< 0,70 S2 +0,0073, CI > 0). Pula kubełka jest mierzona na ≥ 0,70 i nie
pasuje do niższych linii. Dlatego przechodzi tylko wariant z zakresem.
Zastrzeżenie: na S1 i S2 log loss VBgs spada głównie dzięki zakresowi
(< 0,70: −0,00031). Sam gap na ≥ 0,70 ma CI < 0 na S1 i S2, a na S3 CI
przecina 0.
Brier drukowanych nóg: S1 0,2417 → 0,1755, S2 0,2281 → 0,1942, S3 0,2337 → 0,2053.

### Siatkówka

| split | V0 druk | wariant | Δ log loss | Δ log loss ≥ 0,70 | druk | wchodzą / wypadają |
|---|---|---|---|---|---|---|
| S1 | 1 166, −0,5 [−3,1; +1,8] | VV1 | −0,1554 [−0,1673; −0,1432] | +0,0033 [−0,0034; +0,0093] | 888, +3,4 [+0,8; +5,8] | 95 (+10,4) / 373 (−4,4) |
| S1 | | **VV2** | **−0,1528 [−0,1641; −0,1420]** | 0 | 1 166, −0,5 | 0 / 0 |
| S1 | | VV12 | −0,1524 [−0,1639; −0,1413] | +0,0033 | 888, +3,4 | 95 / 373 |
| S2 | 4 340, +0,1 [−1,4; +1,6] | VV1 | −0,1958 [−0,2052; −0,1861] | −0,0007 [−0,0041; +0,0026] | 3 522, +3,7 [+2,2; +5,0] | 79 / 897 |
| S2 | | **VV2** | **−0,1908 [−0,2001; −0,1811]** | 0 | 4 340, +0,1 | 0 / 0 |
| S3 | 2 581, +0,3 [−1,4; +2,2] | VV1 | −0,2270 [−0,2419; −0,2121] | +0,0010 [−0,0025; +0,0043] | 2 172, +2,6 [+0,8; +4,5] | 19 / 428 |
| S3 | | **VV2** | **−0,2254 [−0,2401; −0,2109]** | 0 | 2 581, +0,3 | 0 / 0 |

Pod V0 siatkówka na liniach < 0,70 realizuje +13,0 pp ponad pewność (S1).
Klucze `points_handicap` / `points_total` z offsetem −0,22 / −0,27 spychają
tam pewność do zera. Po VV2 zostaje +9,2 pp (S1), +9,4 (S2), +9,8 (S3).
Krzywa siatkówki poniżej 0,70 sama jest zbyt ostrożna - lead, nie mierzony.

### CS2

| split | V0 druk | wariant | Δ log loss | Δ log loss ≥ 0,70 | druk | wchodzą / wypadają |
|---|---|---|---|---|---|---|
| S1 | 152, +0,2 [−9,9; +8,9] | VC | −0,0043 [−0,0111; +0,0028] | −0,0064 [−0,0220; +0,0108] | 172, +4,5 [−5,7; +13,0] | 54 (+4,5) / 34 (−12,5) |
| S1 | | **VCs** | **−0,0059 [−0,0081; −0,0037]** | 0 | 152, +0,2 | 0 / 0 |
| S1 | | VCgs | −0,0064 [−0,0092; −0,0036] | −0,0064 | 172, +4,5 | 54 / 34 |
| S2 | 299, +1,1 [−5,7; +7,6] | VC | −0,0061 [−0,0088; −0,0034] | −0,0084 [−0,0171; −0,0006] | 408, +3,7 [−2,2; +9,4] | 176 (+4,8) / 67 (−3,1) |
| S2 | | **VCs** | **−0,0031 [−0,0038; −0,0023]** | 0 | 299, +1,1 | 0 / 0 |
| S3 | 180, +1,6 [−7,4; +9,6] | VC | −0,0073 [−0,0121; −0,0021] | −0,0091 [−0,0213; +0,0023] | 221, +4,0 [−3,4; +11,5] | 95 / 54 |
| S3 | | **VCs** | **−0,0045 [−0,0057; −0,0033]** | 0 | 180, +1,6 | 0 / 0 |

Gap CS2 na S2 / S3 też poprawia log loss na ≥ 0,70. Na S1 (potwierdzającym)
CI przecina 0, a druk zaniża pewność o ~4 pp. Dlatego NOT_PASSED. CS2 ma mało
danych (S1: 78 meczów z drukiem). Zostaje jako lead.

## Czego pomiar nie sprawdza

- Druk jest symulowany: próg nogi, p ≥ 0,60, pewność × kurs ≥ 0,90, kurs ≥
  1/0,9202. NIE odtwarzam marży drabinki 15%, bramek kształtu / próby gracza,
  startu i świeżości ceny, identyfikacji, odczytów ani SAME_EVENT_DEDUP.
- Fit jest robiony raz na split. Produkcja refituje line evidence co rano.
- Dziewięć wariantów bez poprawki na wielokrotne porównania. Bramka wymaga
  przejścia trzech splitów.
- Nie sprawdzałem, kto czyta pewność < 0,70 sportów (widok HTML, `/kupon`,
  `build_slip`). Zakres zmienia tylko te liczby. To, czy coś jeszcze z nich
  korzysta, jest podejrzeniem, nie sprawdzonym faktem.
- Zakres offsetu gap w piłce / tenisie / hokeju (gap też jest stosowany pod
  0,70, a w piłce / tenisie są klucze z progiem 0,60) - nie mierzony. W
  koszykówce gap pod 0,70 szkodzi (VB), więc to lead.
- Pełne `tests/sofa` nie uruchomione - tylko `-k "measure_line_evidence_sports
  or measure_offset_gap_k"` (16 passed), ruff i mypy --strict na nowym
  skrypcie (czyste).

## Załącznik: PREREG (kopia 1:1 z data/refit_2026-12-07b/PREREG.md)

```text
# PREREG - line evidence sportów mierzonych (koszykówka, siatkówka, CS2) - 2026-12-07b

Zapisane PRZED liczeniem jakichkolwiek metryk wariantów. Nie zmieniane po
pierwszym przebiegu oceny. Jedyne, co policzono przed zapisem: liczby wierszy
per sport / okno (dostępność danych, bez y vs pewność).

## Dane
- Wiersze = komponent `sports` z `data/refit_2026-12-07/rows.pkl` (dokładne
  wejścia `line_evidence.fit` z porannego `fit_line_evidence.py --before
  2026-12-07`), wycięty do `data/refit_2026-12-07b/sport_rows.pkl`. Komponent
  zawiera tylko hokej / koszykówkę / siatkówkę / CS2 i jest fitowany osobno
  (`le.fit(sports)`) - fit piłki/tenisa nie wpływa na klucze sportów, więc
  nie jest ładowany. `base` = krzywa dnia 2026-12-07 (krzywe sportów
  dopasowane do 2026-10-06 -> każdy test poniżej jest poza próbą krzywych).
- Data linii = data z pola `game`. Baza danych nie jest czytana.

## Baseline V0 (reguły zainstalowane od 2026-12-08)
`LineEvidence(v2=True, bucket_deff=True, price_gap_sports={football, tennis,
hockey}, price_gap_shrink_k=800)`: koszykówka / siatkówka / CS2 czytają jeden
offset klucza (`LineEvidence.offset`: klucz z printable n>=50 / mecze>=30,
inaczej pula sportu z regułą `without`), dodawany do KAŻDEJ linii z krzywą,
`max(.,0)`, potem cap pasma ceny. Offset hokeja bez zmian we wszystkich
wariantach.

## Warianty (każdy zmienia tylko swój sport; reszta = V0)
- VB: koszykówka dodana do offsetu gap (jak piłka/tenis/hokej: kubełek d =
  krzywa - 1/kurs, komórka klucza ściągana do puli sportu w kubełku, K=800,
  <= 0). Linia bez kursu lub bez puli sportu w kubełku -> offset klucza (jak
  `LineEvidence.read`).
- VBs: offset klucza koszykówki (V0) tylko na liniach z krzywą >= 0,70
  (= `PRINTABLE_FROM`, populacja, na której offset jest mierzony w `fit`);
  poniżej offset 0 (sama krzywa + cap).
- VBgs: VB z tym samym zakresem (offset gap / klucza tylko przy krzywej >= 0,70).
- VV1: siatkówka do offsetu gap (jak VB).
- VV2: offset klucza siatkówki tylko na liniach z krzywą >= 0,70 (jak VBs).
- VV12: VV1 + VV2 (offset gap tylko przy krzywej >= 0,70).
- VC: CS2 do offsetu gap (jak VB).
- VCs: zakres >= 0,70 dla CS2 (jak VBs).
- VCgs: VC + zakres (jak VBgs).
Cap pasma ceny niezmieniony we wszystkich wariantach.

## Splity
- S1 POTWIERDZAJĄCY: fit < 2026-10-24 (sporty od 09-28), test 2026-10-24 ..
  2026-11-06. Leady (koszykówka -6,3 pp, zakres siatkówki) znaleziono na
  11-07..12-06 - ten split ich nie widział.
- S2: fit < 2026-11-07, test 2026-11-07 .. 2026-12-06 (tu znaleziono leady -
  tylko warunek "nie gorzej").
- S3: fit < 2026-11-21, test 2026-11-21 .. 2026-12-06 (tylko "nie gorzej").
- Fit raz na split (produkcja refituje co rano - uproszczenie wspólne dla
  wariantów).
- Mierzalność sportu na splicie: >= 3 000 linii testu z krzywą i >= 150 nóg
  printable pod V0 na teście; inaczej NOT_MEASURABLE na tym splicie.

## Populacje
- (a) linie testu sportu z krzywą (base != None); opisowo (a70) krzywa >= 0,70
  i (a<70) krzywa < 0,70.
- (b) printable pod wariantem: pewność >= leg_floor (`epochs.leg_floor`),
  p >= 0,60, pewność x kurs >= 0,90, kurs >= 1/0,9202 - jak w
  `measure_offset_gap_k.printable`. NIE odtwarzam: marży drabinki 15%, bramek
  kształtu / próby gracza, startu / świeżości ceny, identyfikacji, odczytów,
  SAME_EVENT_DEDUP - nazwane w raporcie.

## Metryki
- log loss i Brier (pewność obcięta do [1e-4, 1-1e-4]); różnica sparowana
  V - V0 na tych samych liniach, 95% CI z bootstrapu po meczach (2000,
  seed 11).
- (b): nogi, realised - pewność (CI), nogi wchodzące / wypadające i ich
  realised - pewność, Brier na nogach drukowanych, ROI przy kursie tylko jako
  kolumna drugorzędna.
- Kalibracja per kubełek gap (opis).

## Próg (per wariant, na jego sporcie)
Na S1:
1. Δ log loss (V - V0) na liniach sportu z krzywą: 95% CI całkowicie < 0;
2. nogi drukowane przez V: realised - pewność >= -1 pp (punkt), a nogi
   WCHODZĄCE (drukowane w V, nie w V0; jeśli są): realised - pewność >= -3 pp
   (punkt);
3. kalibracja drukowanych nóg sportu nie gorsza: |realised - pewność| (punkt)
   pod V <= max(|realised - pewność| pod V0, 1 pp).
Na S2 i S3: Δ log loss na liniach sportu z krzywą - CI NIE całkowicie > 0.
PASSED = S1 mierzalny i 1-3 spełnione na S1 i warunek "nie gorzej" na S2 i S3.
S1 niemierzalny -> NOT_MEASURABLE. Inaczej NOT_PASSED.
Gdy zarówno wariant "gap" jak i "gap + zakres" danego sportu przejdą,
rekomendowany jest ten z niższym log loss na S1 (punkt); oba zgłoszone.
ROI / podatek nie są kryterium.
```
