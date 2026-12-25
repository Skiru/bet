# Gotowe zdania Superbetu: gole + rożne i tenis po N gemach (2026-12-25)

Skrypty (tylko odczyt): `scripts/sofa/measure_corner_combos.py`,
`measure_tennis_after_games.py`, `measure_combo_evidence.py`. Krzywe z historii
meczów **przed 2026-10-14**, ceny Superbetu z `unmapped_prices` **od 2026-10-14
do 2026-12-24** jako próba odłożona. Przedziały 95% z bootstrapu po meczach. ROI
przed podatkiem 12%.

## Piłka (gole + rożne w jednym zdaniu)

Historia: 7 063 mecze (2026-06-01 .. 10-13), 1 341 962 wiersze. Wycena:
symulator minutowy z rożnymi, 4 000 symulacji, środki z ratingu na dzień meczu.

Zrealizowane (n) w kubełku prognozy:

| klucz | 0,60 | 0,70 | 0,75 | 0,80 | 0,85 |
|---|---|---|---|---|---|
| goals_corners_total | 0,645 (20 924) | 0,719 (6 689) | 0,769 (4 430) | 0,789 (1 430) | 0,868 (483) |
| team_goals_corners | 0,659 (21 899) | 0,745 (7 525) | 0,779 (5 113) | 0,816 (1 790) | 0,885 (903) |
| team_goals_win_corners | 0,633 (2 655) | 0,710 (614) | - | - | - |
| team_goals_most_corners | 0,687 (473) | - | - | - | - |

Prowadzenie / wygrana / obie połowy + więcej rożnych: żaden kubełek >= 0,60,
więc te zdania są czytane i rozliczane, ale się nie wydrukują.

Próba odłożona: 81 832 rozliczone kursy, 4 640 meczów. Sama krzywa, bramki druku:

| klucz | nogi | trafione | pewność | trafione - pewność (pp) | ROI |
|---|---|---|---|---|---|
| goals_corners_total | 2 019 | 0,754 | 0,734 | +2,0 [-0,1; +4,3] | -0,1% [-2,9; +3,0] |
| team_goals_corners | 1 315 | 0,687 | 0,751 | **-6,4 [-9,1; -3,8]** | -8,4% [-12,1; -5,0] |

`team_goals_corners` sama krzywa przeszacowuje na liniach Superbetu. Z dowodami
z linii, dopasowanymi wyłącznie na dniach wcześniejszych (cięcia 11-20 i 12-07),
czyli tak, jak czyta CONFIDENCE:

| klucz | nogi | trafione | pewność | trafione - pewność (pp) | ROI |
|---|---|---|---|---|---|
| razem | 1 012 | 0,754 | 0,735 | +1,9 [-0,8; +4,9] | -2,8% [-6,2; +1,1] |
| goals_corners_total | 776 | 0,760 | 0,731 | +2,9 [-0,4; +6,2] | -1,3% [-5,7; +3,0] |
| team_goals_corners | 236 | 0,733 | 0,745 | -1,2 [-7,1; +4,3] | -7,7% [-15,2; -0,5] |

Prognoza nie jest lepsza od ceny (różnica log loss na nogach druku -9,3e-4
[-80; +58]e-4). Pewność jest uczciwa, przewagi nad kursem nie ma.

## Tenis („1. / 2. set - 1X2 po 2 / 4 / 6 gemach")

Historia od 2025-12-01, mężczyźni 660 321 i kobiety 496 182 wiersze. Rozliczenie z
`/point-by-point`; 7 033 brakujące mecze z ceną dociągnięte 2026-12-25 (7 014 z
treścią, 0 błędów). Próba odłożona: 123 594 kursy, 6 706 meczów.

| zakres | nogi | trafione | pewność | trafione - pewność (pp) | ROI |
|---|---|---|---|---|---|
| pewność 0,60-0,70 | 3 445 | 0,651 | 0,647 | +0,5 [-1,1; +2,2] | -2,1% [-4,7; +0,6] |
| bramki druku, sama krzywa | 602 | 0,752 | 0,725 | +2,8 [-0,5; +6,3] | +2,2% [-2,3; +6,9] |
| bramki druku, z dowodami | 65 | 0,754 | 0,737 | +1,7 [-10,1; +11,2] | -5,2% [-20,2; +6,8] |

Pomiar z 2026-10-14 („na górze przeszacowuje") dotyczył prostszego modelu
utrzymań; model punktowy na tej próbie nie przeszacowuje. Wiersz z dowodami ma
65 nóg z 41 meczów - to za mało na osąd ROI.

## Czego nie zmierzono

- Zdań z kartkami, wynikiem podwójnym i trzema częściami innymi niż powyższe -
  pozostają COMPUTABLE w raporcie pokrycia, nie są czytane.
- Kobiet w piłce osobno na kursach (6 nóg >= 0,70).

## Zgodność rozliczenia z pomiarem

Ta sama funkcja, której używa SETTLE i `regrade_settled.py` (`grade_live`), na losowych
900 meczach piłki i 900 tenisa z próby odłożonej: **31 691 ocen zgodnych, 0
różnych**; 63 mecze tenisa bez zapisanego wyniku w `sofa_event_detail`.
