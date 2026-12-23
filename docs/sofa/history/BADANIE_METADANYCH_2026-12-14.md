# Badanie metadanych i wpływu zawodników (2026-12-14) - raport końcowy

Pomiar zarejestrowany z góry (`docs/sofa/evidence/meta_prereg_2026-12-14.md`, poprawki w `..._poprawki.md`),
tylko do odczytu: nic nie zmienia tego, co się drukuje (zero zmian w `epochs`, w `config/`, w refitach).
Stan: 25 rodzin, każda ze statusem końcowym; freeze `539d3ac0`; egzaminy z worktree w tym SHA (R9);
dziennik egzaminów `docs/sofa/evidence/meta_exam_log.md`; surowe dane `data/measure_meta_2026-12-14/`.
**Od 2026-12-23 badania nie da się powtórzyć na tych samych danych:** operator zgodził się skasować kopię bazy
`data/refit_2026-12-09/sofa.db` oraz pliki `.pkl` i `.npz` powyżej 1 MB z katalogu badania. Notatki, manifesty i
dzienniki zostały. Skrypty `measure_meta_*.py` nadal wskazują tę kopię, więc bez nowej nie ruszą.
Delta = strata nowa minus stara (ujemna = lepiej), przedziały 95% bootstrap po meczach, rozwój (dev), poziom U (skład
faktyczny) lub K (skład znany przed meczem).

## Wynik w jednej linii

Żaden egzamin nie przeszedł. Zamrożono 4 rodziny (F8, F10, T2, V1), wszystkie cztery dały NOT_PASSED.
Nic nie jest do wdrożenia; przełącznik `epochs` nie jest proponowany.

## Rodziny: wynik na rozwoju, bramki, egzamin

Bramki S0-S6 z `gates_<F>.json` (S0 = bramka U -> K; S1 placebo; S4 połowy; S5 liczność; S6 as-of).
"NS" = NOT_SUBMITTED (nie zamrożona, bez egzaminu).

| rodzina | poziom/run | delta dev [CI] | bramki niezdane | status |
|---|---|---|---|---|
| F1 | U/2 | -0.00077 [-0.0029, +0.0012] | S0 S4 S5 | NS |
| F2 | U/1 | -0.00135 [-0.0045, +0.0018] | S0 S5 | NS |
| F3 | U/1 | -0.00232 [-0.0049, +0.0003] | S0 S5 | NS |
| F4 | K/3 | -0.00021 [-0.0016, +0.0012] (U: -0.0070 [-0.0115, -0.0024]) | S1 S2 S5 | NS |
| F5 | U/2 | -0.0063 [-0.0153, +0.0027] | S0 | NS |
| F6 | U/2 | -0.00003 | S0 S4 S5 | NS |
| F7 | U/2 | -0.00006 | S0 S4 S5 | NS |
| F8 | K/1 | -0.00239 [-0.0037, -0.0011] | - | zamrożona; egzamin NOT_PASSED |
| F9 | K/1 | +0.00035 | S1 S3 S4 S5 | NS |
| F10 | K/2 | -0.00064 [-0.0013, 0.0000] | - | zamrożona; egzamin NOT_PASSED |
| H1 | U/1 | -0.0018 [-0.0037, +0.0002] | S5 | NS (bez egzaminu z założenia, D-M6) |
| H2 | K/1 | -0.00041 | S2 S3 S5 | NS |
| H3 | U/1 | +0.00054 | S0 S1 S4 S5 | NS |
| B1 | U/2 | -0.0158 [-0.0337, +0.0002] | S0 S5 | NS |
| B2 | K/3 | -0.057 [-0.230, +0.127] (U: -1.43 [-2.05, -0.89]) | S1 S4 | NS |
| B3 | K/1 | +0.0013 | S1-S6 | NS |
| B4 | K/1 | +0.0003 | S1 S3 S4 S5 S6 | NS |
| T1 | K/1 | +0.0016 | S4 | NS |
| T2 | K/1 | -0.0114 [-0.0177, -0.0050] | - | zamrożona; egzamin NOT_PASSED |
| T3 | K/1 | +0.0045 (gorzej) | S1 S4 | NS |
| T4 | K/1 | -0.0025 [-0.0062, +0.0010] | S5 | NS |
| C1 | U/3 | -0.00002 | S0 S3 S4 S5 | NS |
| C2 | K/2 | +0.0004 | S1 S3 S4 S5 | NS |
| V1 | K/3 | -0.0205 [-0.0284, -0.0128] | - | zamrożona; egzamin NOT_PASSED |
| V2 | K/2 | +0.00009 | S1 S3 S4 S5 | NS |

Uwagi: B3 i B4 bez zapisanego dowodu S6 (brak pasującego testu as-of); i tak nie spełniają innych bramek.
H1 jest rodziną tylko U (bez egzaminu). Dla rodzin U S0 jest bramką przejścia U -> K (R1): F1-F3, F5-F7, B1, H3, C1
jej nie przeszły, więc K nie uruchamiano; F4 i B2 przeszły S0 i miały K.
R19 (poziom centrum w granicach ~2%) przeszedł dla F3 (cR/y -1 = +0.9%) oraz T2/T3/T4 (+1.4% / +1.4% / +0.0%);
S(R)-S(baza) <= 0 wszędzie, więc R21 nie był potrzebny. Ręczna kontrola wiersza tennisowego na kopii DB
(`refit_2026-12-09`, mode=ro): T4 mecz 13364956, gospodarz 13 gemów = y 13; T2/T3 sets_total mecz 13413435, 2 sety -> y 0
(linia 2.5); granica linii dla games_won_for nie była weryfikowana ręcznie.

## Egzaminy (freeze 539d3ac0, jednorazowe, 2026-12-14 22:58-23:06Z)

Reguły: P1 Bonferroni (p <= 0.002) z górnym 95% < 0; P2 efekt względem progu; P3 dolna granica na wiersz;
P4 kalibracja; P5 komórki (rynek, klasa ligi, płeć, puchar, wersja statystyk); P6 połowy; P7 placebo.

| rodzina | delta egzamin | p | P1 | P2 | P3 | P4 | P5 | P6 | P7 | werdykt |
|---|---|---|---|---|---|---|---|---|---|---|
| F8 | -0.00121 (up95 -0.00001) | 0.047 | nie | nie | tak | tak | nie | tak | tak | NOT_PASSED |
| F10 | +0.00071 (up95 +0.0023) | 0.75 | nie | tak | nie | tak | nie | nie | tak | NOT_PASSED |
| T2 | -0.0281 (up95 -0.0174) | 0.0005 | tak | tak | nie | nie | nie | tak | nie | NOT_PASSED |
| V1 | -0.0139 (up95 -0.0035) | 0.014 | nie | tak | tak | tak | nie | tak | tak | NOT_PASSED |

- F8 (styl, rzuty rożne / SOT / bramki): kierunek jak na dev, ale p 0.047 > 0.002; komórki rożne 1H/2H, bramki, TOP,
  kobiety nie przechodzą (P5); efekt 0.72 progu (P2).
- F10: na egzaminie znak odwrócony (dev -0.0006, egzamin +0.0007); P1, P3, P5, P6 nie.
- T2: duży efekt, P1 przechodzi (p 0.0005), ale P3, P4 (kalibracja), P7 (placebo) i P5 (komórka indoor:1) nie.
  Efekt nie jest uznany: nie przechodzi kalibracja ani placebo.
- V1: P1 nie (p 0.014); P5 nie w komórkach `set_extra_points` i `gender:M`. Dwie wcześniejsze rundy dev (run 1-2)
  były dotknięte patrzeniem w przyszłość (R24); run 3 z celem as-of daje -0.0205 i jest zamrożony.

## Twarde zera

F1, F2, F6, F7 (liczniki gemów/stat zawodnikowych na poziomie U), F9, H3, B3, B4, T1, T3 (gorzej), C1, C2, V2:
delta w granicach zera lub dodatnia, placebo bez rozróżnienia. F3 (rynki zawodnicze: faule, strzały, SOT, odbiory):
U -0.0023 [-0.0049, +0.0003], 0 na wiersz poniżej progu g_U; nie przechodzi S0.
Placebo S1 na rozwoju nie jest dowodem samo w sobie: `delta_true` w `looks.jsonl` to delta prawdziwej cechy na wierszach
dopuszczalnych, nie placebo (`placebo_investigation.md`).

## Wniosek główny

Metadane składów mają rzeczywisty sygnał na poziomie U (skład faktyczny, znany po ogłoszeniu): B2 (pozycje
nieobecnych, NBA) -1.43 [-2.05, -0.89], F4 (odbiory, skład) -0.0070 [-0.0115, -0.0024]. Ten sygnał znika na poziomie K
(skład znany przed meczem, przed t_b): B2 -0.057, F4 -0.0002. Powód: w bazie nie ma historii składów przedmeczowych
ani `missingPlayers` z chwili przed meczem - są tylko składy po fakcie; K opiera się na składzie poprzedniego
meczu i jest bliski zeru. Efekt U nie jest dostępny w czasie decyzji, więc nie nadaje się do wydruku.

## Propozycje dla operatora (decyzja po stronie operatora)

1. Przełącznik `epochs` tylko dla rodziny, która przejdzie egzamin: dziś nie ma takiej, więc nie ma przełącznika.
2. Codzienne zapisywanie przedmeczowych składów i `missingPlayers` z Sofascore (np. 2-3 odczyty na mecz, z czasem
   odczytu) do osobnej tabeli, tylko do odczytu przez pomiary. Po ~2-3 miesiącach pozwoli to ocenić K na prawdziwych
   danych przedmeczowych (B2, F4, rynki zawodnicze F3) bez zmiany kuponu.

## Technika

Bramki: `pytest tests/sofa/test_measure_meta*.py` 321 zdanych, ruff i mypy --strict czyste, `check_test_registry` 0
uwag. Kod badania: commit `4a1697df`; freeze `539d3ac0`. Egzaminy nie były powtarzane. Worktree z freeze_sha
użyty tylko do egzaminów; dane przez symlink do `data/` (tylko odczyt, poza zapisami badania w
`data/measure_meta_2026-12-14/`).
