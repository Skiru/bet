# Rozliczenie: czy liczymy to samo co Superbet (2026-12-04)

Workstream `grading` przebiegu „statystyka najpierw”. Tylko odczyt (`data/sofa.db` w trybie `ro`),
bez Sofascore i mostu. Do Superbetu ~30 zapytań przez `SuperbetClient` (z bezpiecznikiem):
17 list dziennych `events/by-date` i ~10 sond. Skrypty i wyniki: `data/stat_2026-12-04/grading/`.

## Wniosek

- **Rzuty rożne, kartki (punkty 1/2/3), czerwone kartki, gole: ZGODNE, zmierzone** na własnych
  danych Superbetu (Betradar) z zakończonych meczów. Zmienia się 0,05–0,85% wierszy, bez
  systematycznego przesunięcia.
- **Faule, spalone, odbiory, strzały, strzały celne, obrony, rożne 1. połowa: linia Superbetu zgodna
  z rozkładem Sofascore** (reszta w granicach ±2 pp, przedziały obejmują 0). Nie ma śladu różnicy w
  definicji. To zgodność pośrednia, nie porównanie rozliczeń.
- **Wrzuty z autu (i trochę wybicia od bramki): przesunięcie siedzi w pucharach UEFA, nie w ligach.**
  Wrzuty suma: LM/LE/LK −0,147, ligi +0,009, różnica −0,155 [−0,236; −0,074]. W ligach nie ma różnicy,
  a ładunek statystyk Sofascore ma ten sam kształt w LM i w ligach. Definicja, która różniłaby się
  wszędzie, odpada. Zostają dwie możliwości: Superbet źle wycenia puchary albo w pucharach źródło
  liczy inaczej. **NIEZNANE**: potrzebne prawdziwe rozliczenia operatora.
- **Defektu rozliczenia nie udowodniono, poprawki nie ma.**

## 1. Źródło po stronie Superbetu

- `GET /v2/pl-PL/events/{id}` i `events/by-date` zwracają po meczu `metadata` (`bookingStatus:
  Booked`, `betradarId`): wynik, wyniki okresów, `home/awayTeamCorners`, `home/awayTeamYellowCards`,
  `home/awayTeamRedCards`, `status: FINISHED`. Pola `oddsResults`, `matchResults` i `resolvingRules`
  mają wartość null, a `odds` też null. Ścieżki `/statistics` i `/results` zwracają 404.
  **Superbet nie publikuje statusu rozliczenia ani statystyk innych niż rożne i kartki.**
  Te same klucze mają wszystkie sporty (hokej i koszykówka: tylko wynik).
- `events/by-date` dla całego dnia UTC sięga ok. 15 dni wstecz: 2026-11-19..12-03 (11-10..11-18 =
  pusto). 80 973 zakończonych wydarzeń, 4 790 meczów piłki zmapowanych na Sofascore przez
  `02_fixtures.json` (`superbet_event_ids`).
- `closing.jsonl` (`capture_closing.py`) to cena 30..0 min przed startem: bez wyniku.
  `unmapped_prices/`: statusy kursów wyłącznie `active` / `block` (24,3 mln / 0,29 mln linii).

Uwaga: `metadata` to licznik Betradaru na żywo, najbliższy zapis Superbetu, ale nie samo rozliczenie.
Późniejsze korekty Superbetu (Regulamin 5.D.1–5.D.2) nie są tu widoczne.

## 2. Nasza ocena a liczby Superbetu (wiersze `sofa_settled_row`, run_date 11-19..12-03, bez dogrywek)

| rynek | mecze / strony | równe | średnia (Superbet − my) | wiersze | zmieniona ocena |
|---|---|---|---|---|---|
| goals_total | 3 841 | 99,6% | +0,012 | 31 821 | 0,08% |
| corners_total | 1 769 | 96,4% | +0,014 | 22 346 | 0,32% |
| corners_for | 2 049 stron | 98,8% | +0,002 | 22 677 | 0,12% |
| cards_points_total (Ż + 2×Cz) | 759 | 94,5% | −0,022 | 6 391 | 0,63% |
| cards_points_for | 1 385 stron | 96,6% | −0,011 | 5 623 | 0,85% |
| red_cards_total | 766 | 99,5% | −0,007 | 1 503 | 0,27% |

- Konwencja kartek Betradaru: Ż + 2×Cz zgadza się z naszymi punktami 1/2/3 (94,5%). Dla porównania:
  Ż + Cz daje 78,3%, Ż + 3×Cz 78,8%. Druga żółta: 37 z 41 meczów równych, a więc Betradar nie liczy
  jej jako żółtej. Kartki z ławki (`drop_bench_cards`): 13 z 13 równych. Kartki sztabu: 61 z 64.
- Różnice rożnych to głównie ±1 (48 z 63 meczów) w różnych ligach: szum obu źródeł, bez kierunku.

## 3. Gdzie Superbet stawia linię główną a co liczy Sofascore (09-18..12-03)

Jeden wiersz na (mecz, rynek, podmiot): linia OVER z `market_p` najbliższym 0,5. Reszta =
1{wynik > linia} − market_p. „Przesunięcie” to liczba zdarzeń, którą trzeba dodać do licznika
Sofascore, by częstość OVER zrównała się z ceną. Przedział: bootstrap po meczach.

| rodzina | n | reszta OVER | przedział | przesunięcie |
|---|---|---|---|---|
| corners_total | 8 819 | +0,006 | [−0,003; +0,016] | −0,05 |
| cards_points_total | 3 326 | +0,012 | [−0,006; +0,029] | −0,07 |
| fouls_total | 1 223 | −0,001 | [−0,026; +0,029] | +0,01 |
| offsides_total | 1 505 | −0,005 | [−0,029; +0,023] | +0,02 |
| tackles_total | 663 | +0,017 | [−0,022; +0,056] | −0,30 |
| shots_total | 1 779 | +0,010 | [−0,010; +0,034] | −0,15 |
| shots_on_target_total | 1 930 | +0,015 | [−0,008; +0,035] | −0,13 |
| saves_total | 1 548 | +0,019 | [−0,004; +0,045] | −0,12 |
| **goal_kicks_total** | 678 | **−0,051** | [−0,086; −0,015] | +0,56 |
| goal_kicks_for | 1 254 | −0,027 | [−0,051; +0,001] | +0,22 |
| **throw_ins_total** | 678 | **−0,034** | [−0,069; +0,002] | +0,68 |
| **throw_ins_for** | 1 254 | **−0,037** | [−0,065; −0,012] | +0,38 |

Kontrola: rożne, gdzie liczby są potwierdzone z Superbetem (sekcja 2), dają +0,006. Pełna tabela:
`line_bias_football.txt`.

**Puchary UEFA a ligi** (`uefa_split_football.txt`: reszta OVER i różnica z przedziałem):

| rodzina | LM/LE/LK | ligi | różnica |
|---|---|---|---|
| throw_ins_total | −0,147 (186) | +0,009 (492) | −0,155 [−0,236; −0,074] |
| throw_ins_for | −0,116 (188) | −0,007 (497) | −0,109 [−0,172; −0,049] |
| goal_kicks_total | −0,109 (186) | −0,029 (492) | −0,080 [−0,158; +0,008] |
| corners_total (kontrola) | −0,028 (289) | +0,007 | −0,035 [−0,100; +0,016] |

Wyniki per liga są w `league_table_gk_ti.txt`. Wrzuty suma: Serie A +0,003, Premier League −0,002,
Championship +0,027, LaLiga −0,017, Ligue 1 −0,017, Bundesliga +0,007. LM ma −0,198 (linia 31,7,
Sofascore 30,0), LK −0,200 (linia 33,3, Sofascore 30,4). Rozkład według marży i czasu
(`margin_split_football.txt`): przesunięcie jest w każdej tercji marży i przed 10-31 oraz po 11-01.

Czy w pucharach jest inne źródło po stronie Sofascore (`uefa_source.txt`)? Kształt ładunku jest ten
sam: 1ST/2ND/ALL, `expectedGoals`, `goalsPrevented`, różnią się tylko pola dystansu. Te same drużyny
w pucharach mają u Sofascore ok. 7% mniej wrzutów, ok. 4–6% mniej wybić i ok. 10% mniej rożnych niż w
lidze. To wygląda na zwykły futbol, ale tego nie udowodniono. Superbet dopasowuje rożne do pucharów,
a wrzutów nie.

**Hokej i koszykówka, rynki z box score** (`line_bias_hockey.txt`, `line_bias_basketball.txt`):
OVER w zawodach zawodników pada rzadziej, niż mówi cena:

- koszykówka: punkty −0,026 [−0,035; −0,018], zbiórki −0,019, faule −0,046, rzuty wolne −0,043;
- hokej: strzały celne −0,029 [−0,040; −0,017], obrony bramkarza −0,048, bloki −0,054; uderzenia
  ciałem (hits) +0,030.

Punktów zawodnika nie da się policzyć inaczej, a mają ten sam kierunek. Tak wygląda wycena OVER w
zawodach, nie definicja. Sumy drużyn i meczu są zgodne (od −0,007 do +0,003). Wyniki meczów hokeja i
koszykówki zgadzają się z `metadata` w 98,6% i 99,8% (dogrywki i karne nie są analizowane).

## 4. Reguły Superbetu a nasze rozliczanie

- Regulamin Zakładów Online (support.superbet.pl): wynik z „oficjalnych źródeł” w ciągu 3 dni
  (5.D.1), źródło bez nazwy; regulaminowy czas gry z doliczonym (5.D.3a, 5.D.4); wynik ogłoszony
  przez komisję nie jest uznawany (5.D.3b), zgodnie z naszym zwrotem dla meczu przyznanego
  walkowerem (AWARDED). **Mecz przerwany (5.D.5): zakład już rozstrzygnięty w chwili przerwania
  rozlicza się, pozostałe są anulowane, jeśli mecz nie zostanie dokończony do 23:59 następnego
  dnia (5.E.1a).** U nas mecz przerwany nie jest rozliczany (`settle.REFUND_REASONS`
  `src/bet/sofa/settle.py:258` nie ma przerwania). To znana, odłożona decyzja operatora z 10-13,
  rzadki przypadek, a nie nowy defekt.
- Komunikat 06/2022: rożne przyznane, ale niewykonane, nie liczą się (sekcja 3; liczby zgodne w
  96–99%); faule tylko odgwizdane, korzyść się nie liczy (sekcja 7; linia fauli bez przesunięcia);
  kartki 1/2/3, bez sztabu i ławki, bez kartek po regulaminowym czasie (sekcje 2 i 4; zgodne).
  **Wybić od bramki, wrzutów, strzałów, odbiorów i obron żaden dokument Superbetu nie definiuje.**
- Dogrywka: Superbet rozlicza statystyki za 90 minut. My mecz z dogrywką pomijamy
  (EVENT_NOT_FINISHED), choć Sofascore ma okresy 1ST+2ND. To luka pokrycia, nie zła ocena.
  Niezmierzona: dotyczy ok. 1,2% zmapowanych meczów, a ile wydrukowanych nóg, nie policzono.

## 5. O co poprosić operatora

Eksport „Historia zakładów” Superbetu (zrzuty albo CSV), tylko rozliczone zakłady, od 2026-09-18:

- Rynki „Wrzuty z autu” i „Rzuty od bramki” (suma i drużyna), najpierw mecze LM/LE/LK, potem ligi.
  Cel: ≥ 30 rozliczonych zakładów na rodzinę.
- Dodatkowo, jeśli były: „Faule”, „Spalone”, „Odbiory”, „Strzały”, „Strzały celne”, „Obrony” oraz
  zawody zawodników NBA i NHL (punkty, strzały celne, obrony bramkarza, bloki).
- Pola na każdą nogę: data, mecz, nazwa rynku dokładnie jak na kuponie, wybór z linią, kurs,
  status (Wygrana / Przegrana / Zwrot); jeśli Superbet pokazuje wynik nogi, także wynik.
- Informacyjne są tylko nogi, gdzie nasz licznik Sofascore leży o ±1 od linii. Jedna rozbieżność
  statusu z naszą oceną przesądza sprawę, jeśli to nie była korekta. Przy przesunięciu ok. 0,5
  spodziewamy się 1–3 rozbieżności na 30 zakładów.

Alternatywa, tylko za zgodą operatora (reguła „Sofascore i Superbet”): `betradarId` z `metadata`
prowadzi do publicznego kanału statystyk Sportradaru (Betradar). To jest źródło Superbetu, które ma
wybicia i wrzuty, ale to trzeci dostawca. Nie użyto.

## Czego nie sprawdzono

- Samego rozliczenia Superbetu: `metadata` to licznik na żywo, nie status zakładu, a korekt po meczu
  nie widać.
- Rożnych i kartek w połowach (Superbet nie podaje połów); mają tylko kontrolę linii, która jest
  zgodna.
- Statystyk przed 11-19 (Superbet ich nie trzyma); sekcja 3 obejmuje 09-18..12-03.
- Rynków drużynowych strzałów w hokeju: brak w `shadow`.
- Tenisa (asy, podwójne błędy): poza zakresem.
- Liczby nóg z dogrywką, które zostały bez oceny.

## Pliki

`data/stat_2026-12-04/grading/`: `fetch_bydate.py` (pobranie), `superbet/bydate_*.json.gz`,
`load_map.py` → `sb_map.jsonl`, `compare_football.py` → `football_compare.jsonl`,
`agree_graded.py` / `flip_rows.py` (sekcja 2), `line_bias.py`, `uefa_split.py`,
`league_table.py`, `margin_split.py`, `uefa_source.py`, `shadow_rows.py` (sekcja 3) oraz wyjścia `*.txt` / `*.json`.
