# Pokrycie rynków statystycznych Superbetu - 2026-12-08

Pytanie operatora (2026-12-08): rynki statystyczne mają być produkcyjne w każdym
sporcie. Audyt tylko do odczytu: które rynki statystyczne Superbet wystawia, a
potok ich nie czyta, czyta źle albo czyta, ale nie może ich wydrukować.

Nic nie zmieniono w `src/`, `config/`, `runs/`, `tests/`. Skrypty i wyniki
pośrednie: `data/stat_audit_2026-12-08/coverage/` (`sport_unmapped.py`,
`sport_calib.py`, `sport_band.py`, `side_check2.py`, `fb_calib.py`,
`sel_calib.py`, `refusals.py`, `c2h.py`).

**Materiał:**
- `runs/sofa/<d>/unmapped_prices/` 2026-11-29..12-07 (9 dni; hokej, kosz,
  siatkówka, CS2 według `marketId`);
- `market_coverage.json` 2026-11-29..12-08 (10 dni; piłka, tenis);
- `07_settled.json` (piłka, tenis) 11-30..12-07 i 11-10..12-07 dla wybranych
  kluczy; `runs/sofa/shadow/<sport>/<d>/settled.json` 11-08..12-07;
  `runs/sofa/cs2/<d>/settled.json` 11-08..12-07;
- `08_refusals.json` / `08_refusals_sports.json` 12-01..12-07;
- `data/sofa.db` tylko do odczytu (lekkie zapytania; kopia
  `data/stat_audit_2026-12-08/sofa.db` nie była gotowa - brak `READY`).

## 0. Odpowiedź wprost

1. **Defektów mapowania na czytanych rynkach statystycznych nie znalazłem.**
   Dwa niezależne testy na wynikach rozliczonych nie pokazały błędu zakresu
   (połowa / mecz, dogrywka, mapa / seria) ani zamiany stron. Są cztery
   podejrzenia, żadne nie jest potwierdzonym defektem (sekcja A).
2. **Największe nieczytane rynki statystyczne** to: siatkówka (handicap punktów
   w secie, punkty drużyny), kosz (statystyki drużyn, propsy NCAA, drabinki
   „N+”), hokej NHL (gole z dogrywką), CS2 (zabójstwa na mapie łącznie,
   zabójstwa zawodnika na mapach 1-2) i tenis (format „N+” asów i podwójnych
   błędów). Kolejność i wysiłek w sekcji B.
3. **Kosz jest czytany, ale strukturalnie nie drukuje.** Przez tydzień
   12-01..12-07 żaden wiersz sumy, handicapu, sumy drużyny, połowy, kwarty ani
   propsa zawodnika nie doszedł do pewności 0,70, a to ~10 tys. wierszy
   dziennie. Krzywe historii kończą się poniżej 0,70. Pojedyncze linie
   statystyczne w piłce (faule, auty, wybicia, odbiory, połowy) też nie
   drukują: Superbet wystawia jedną linię ~1,85 / 1,85 (sekcja C).

## A. Defekty mapowania na czytanych rynkach

### A1. Jak sprawdzone

Surowe nazwy Superbetu dla rynków **czytanych** nie leżą na dysku. `04_offer.json`
trzyma tylko `market` / `subject` / `line`, snapshoty SHADOW trzymają już
sparsowane linie, a `unmapped_prices` ma tylko rynki nieczytane. **Bezpośrednie
porównanie wierszy z nazwami było więc niemożliwe offline (kontrola pominięta).**
Zastąpiły je trzy testy na wynikach:

1. **Kalibracja ceny względem oceny** dla każdego klucza. Średnie `fair_p` /
   `market_p` porównuję z trafieniem według naszej oceny. Błąd zakresu (np.
   połowa oceniana meczem, dogrywka wliczona lub nie) daje przesunięcie rzędu
   10-30 pp na całej rodzinie.
   - piłka / tenis: 101 kluczy, 6 dni;
   - hokej / kosz / siatkówka: 30 dni, ~760 tys. ocenionych linii;
   - CS2: 30 dni.
2. **Kalibracja w pasmach `fair_p`** dla rynków zależnych od strony
   (handicap, zwycięzca, suma drużyny). Zamiana T1/T2 przerzuca wysokie pasma na
   niskie.
3. **Test strony per drużyna** (`side_check2.py`). Gdy linie obu drużyn różnią
   się wyraźnie, drużyna z wyższą linią powinna zdobyć więcej.

### A2. Wyniki - czyste

- **Strony (hokej, kosz, wszystkie zakresy).** Drużyna z wyższą linią zdobyła
  więcej w 63,6-87,0% przypadków, w każdej rodzinie i lidze:
  - NBA: h1 63,6%, h2 68,1%, kwarta 65,6%, mecz 72,4%;
  - NCAA: mecz 87,0%;
  - pozostałe ligi kosza: 71,9-81,9%;
  - hokej: 69,6-72,8%.

  Zamiana stron dałaby wynik poniżej 50%.
- **Pasma ceny.** Żadnego odwrócenia pasm na handicapach i zwycięzcach w hokeju,
  koszu i siatkówce. Przykład: NBA handicap w paśmie 0,8 trafia 0,796, w paśmie
  0,2 trafia 0,240.
- **Piłka i tenis.** Wszystkie czytane klucze o n ≥ 200 mieszczą się w ±2,6 pp
  od ceny (gole, rożne, kartki, strzały, celne, obrony, gemy, sety). Jest jeden
  wyjątek, rożne w 2. połowie (podejrzenie A3.2).
- **CS2.** Rodziny mapowe i seryjne (rundy mapy, handicap rund, zabójstwa /
  śmierci / HS / asysty zawodnika, parzystość, dokładny wynik) mieszczą się w
  ±1 pp. Dwa wyjątki opisuje podejrzenie A3.3.
- **Połowy i kwarty kosza bez „(z dogrywką)”.** Oceniane na okresach
  regulaminowych (`shadow.py:117-121`, decyzja operatora 2026-10-07), więc to
  nie defekt.

### A3. Podejrzenia (niepotwierdzone, nie defekty)

1. **NBA, połowy.**
   - h1_total: UNDER trafia o +6,0 pp częściej niż cena (n = 1772 linii);
   - h2_total: OVER o +6,8 pp (n = 1760);
   - quarter_total: UNDER o +4,8 pp.

   To ~200 meczów z drabinkami linii, więc efektywne n jest małe (z ≈ 2). Kod
   oceny bierze okresy 1Q-4Q z Sofascore zgodnie z regułą operatora. Wygląda to na
   błąd ceny w tym miesiącu, a nie na zakres oceny.
2. **Piłka, rożne w 2. połowie** (`corners_2h_total`). Na 6 dniach OVER +13,6 pp,
   na 28 dniach (290 meczów) główna linia OVER 0,551 przy cenie 0,500.
   - Ocena jest spójna: 1H + 2H = mecz w 20 / 20 sprawdzonych meczów
     (`c2h.py`).
   - Ceny Superbetu są szablonowe, identyczne w każdym meczu: 2,5 @ 1,10,
     3,5 @ 1,27, 4,5 @ 1,58, 5,5 @ 2,07.

   Wniosek: to cena, nie mapowanie.
3. **CS2, dwie rodziny.**
   - team_kills: OVER +9,9 pp (n = 595);
   - rounds_total serii: OVER +9,6 pp (n = 299).

   Ocenę sprawdziłem ręcznie na 7 seriach: suma zabójstw graczy z
   `cs2_player_map` zgadza się z `actual`, a rundy serii z sumą map. Linia
   team_kills to szablon ~68,5-71,5 niezależnie od drużyny. Wniosek: cena, nie
   ocena.
4. **Piłka: auty, odbiory, wybicia od bramki.** Na 28 dniach główna linia:
   - throw_ins_for OVER 0,429 (259 meczów);
   - tackles_total 0,555 (256 meczów);
   - goal_kicks_total 0,469 (258 meczów).

   Odchylenia mieszczą się w 1,5-2,5 SE. Ryzyko jest takie, że definicje
   Sofascore i dostawcy Superbetu się różnią, a ledger ocenia po Sofascore.
   Tego nie da się sprawdzić bez wyników Superbetu. Na sześciu dniach te same
   klucze wychodziły +11..+13 pp, a na 28 dniach się rozjechały, więc to szum
   albo zmiana definicji. **Zmierzyć ponownie, gdy będzie ≥ 600 meczów.**

Poza zakresem mapowania, w tożsamości: w koszu ciężcy faworyci (fair ≥ 0,93)
przegrali 45 / 804 razy (5,6%). Ogony rezydualne handicapu |rez.| ≥ 30 wynoszą:
- kobiety „(K)”, pozostałe ligi: 3,3%;
- mężczyźni, pozostałe ligi: 2,4%;
- NCAA mężczyzn: 0,9%.

Przykład: 16048027 Virginia (K) - Boston College (K), linia -20,5, wynik -19.
Słabe podejrzenie pojedynczych złych przypięć. Warto przejrzeć
`audit` SPORT_IDENTITY dla „(K)”.

## B. Nieczytane rynki statystyczne, według dziennego wolumenu

Kolumny:
- „wolumen”: średnio dziennie w 9-10 dniach, mecze / linie;
- „Sofascore”: czy jest statystyka;
- „ocena”: czy settle może ją ocenić;
- „wysiłek”: **M** = samo mapowanie (metryka i model istnieją), **W** = nowa
  metryka w SAMPLES / settle, **Mod** = nowy model albo fit kalibracji (fit
  wymaga zgody operatora).

Każde włączenie to przełącznik w `bet.sofa.epochs` od 00:00Z następnego dnia.

| # | sport | rynek (słowa Superbetu) | marketId | wolumen / dzień | Sofascore | ocena | wysiłek |
|---|---|---|---|---|---|---|---|
| 1 | siatkówka | „1. set - handicap punkty” | 786 | 23,0 meczu / 38,6 linii | tak (wyniki setów) | tak, z wyników setów | M + Mod: spec `period`/`handicap` w `shadow.MARKETS["volleyball"]`; sbv „-5.5-1” = linia-set; model punktowy siatkówki już wycenia `points_handicap`; brak krzywej → fit |
| 2 | siatkówka | „<drużyna> - liczba punktów” (T1 / T2) | 100080 (T1) / 100081 (T2) | 17,7 / ~29 linii każdy | tak | tak (`_pair` scope `full` = suma setów) | M + Mod: `_m("team_points_total","team_total","full",team=...)`; fit krzywej |
| 3 | kosz | drabinki „Punkty / Zbiórki / Asysty / Punkty + zbiórki + asysty / Trafione rzuty za 3pkt zawodnika (z dogrywką)” „N+” (NBA) | 235311-235315 | 8,0 / 240-493 linii każdy | tak (lineups NBA) | tak (jak propsy NBA) | M (N+ = OVER N-0,5 czytanych kluczy) - **ale jednostronne** (bramka n ≥ 300 własnej krzywej) i propsy kosza nie dochodzą do 0,70 (C1) → dziś zero druku |
| 4 | kosz | to samo „N+” w innych ligach | 238440 / 238442 / 238444 / 238446 | 9,1 / 496 (pkt); 4,1-4,2 / 51-61 | lineups lig innych niż NBA - nie sprawdzone (8 / 220 meczów 12-06 ma lineups w cache) | niepewna | W + Mod |
| 5 | kosz | propsy NCAA „Zawodnik - liczba punktów / asyst / zbiórek / punktów + asyst / punktów + zbiórek / punktów + zbiórek + asyst / zbiórek + asyst / trafionych rzutów za 3pkt / przechwytów / strat / bloków (z dogrywką)” | 234446-234456 | 7,4 / 37-59 linii każdy (bloki 12,7) | nie sprawdzone (0 / 81 meczów NCAA 12-06 z lineups w cache) | niepewna (`player_no_box`) | M (nazwy identyczne z `PLAYER_MARKETS`, inne id) + W (lineups NCAA) + Mod |
| 6 | hokej | NHL „Liczba goli / Handicap / <drużyna> - liczba goli (z dogrywką i rzutami karnymi)” | 617 / 613 / 621 (T1) / 653 (T2) | 7,3 / 52,8 + 51,8 + 22,3 + 22,3 | tak (wynik końcowy) | tak: `t1_full` (6289 / 6290 meczów NHL wg 11-20) | Mod: rozkład regulaminowy + przejście remisu; `leg_identity` (sumy x,5 nieparzyste i \|h\| ≥ 1,5 = zdarzenia regulaminowe); refit (raport 11-20, kandydat nr 1) |
| 7 | CS2 | „Liczba zabójstw zawodnika (z dogrywką) [1.&2. mapa]” | 231204 | 5,6 / 55 | tak (`cs2_player_map.kills`) | tak (suma map 1 i 2) | M + W (suma dwóch map z modelu `player_kills`) + fit |
| 8 | CS2 | „1.mapa -  liczba zabójstw (z dogrywką)” / „2.mapa - …” (podwójna spacja, obie drużyny, linie 134,5-137,5) | 235657 / 235658 | 7,3 / ~7 każdy | tak | tak (suma zabójstw 10 graczy na mapie) | M + W (suma `team_kills` obu stron) + fit |
| 9 | CS2 | „Nieparzysta/parzysta liczba rund (z dogrywką)” (seria); „Drużyna - najwięcej wygranych rund w meczu (z dogrywką)”; „N.mapa - Margines zwycięstwa (rundy)” | 231533 / 231535 / 233690 | 11,0 / 10,6 / 5,3 meczu | tak (`cs2_map` rundy) | tak | W + Mod (silnik CS2 ma rozkład rund mapy) |
| 10 | tenis | format „N+”: „asy”, „podwójne błędy”, „asy + podwójne błędy” - mecz / 1. set / 2. set, łącznie i {gracz}; „Podwójne błędy” | (OFFER, nazwy) | 33 mecze / 27 szablonów (UNCLASSIFIED w `market_coverage`) | tak | tak (639 / 696 wg 11-20) | M (N+ = OVER N-0,5 istniejących `aces_*` / `double_faults_*` / `serve_points_*`) - jednostronne: bramka n ≥ 300; 11-20: 85 nóg / 26 dni |
| 11 | kosz | statystyki drużyn NBA „Liczba asyst / przechwytów / strat / bloków / trafionych rzutów za 3 pkt (z dogrywką)” - suma + T1 + T2 | 231812-231829 | 5,3 / 6-9 linii każdy | **tak** (`/statistics` ALL: assists, steals, turnovers, blocks, threePointersScored, rebounds, freeThrowsScored, totalFouls - sprawdzone 16824844, 17227070) | dopiero po pobraniu: SHADOW nie trzyma `/statistics` kosza (0 / 307 meczów 12-06 ze statystykami w cache) | W (pobranie w settle + historia) + Mod |
| 12 | kosz | to samo NCAA (2344 58-75) i Europa / FIBA (2383 84-2384 38, też „defensywnych / ofensywnych zbiórek”, „trafionych rzutów wolnych”) | j.w. | 2-4 meczu każdy | tak (j.w.) | j.w. | W + Mod |
| 13 | piłka | rozkład rożnych: „1.połowa - nieparzysta/parzysta liczba rzutów rożnych”, „… przedział rzutów rożnych”, „<drużyna> - przedział rzutów rożnych” | (OFFER) | 331 wystąpień / ~55 meczów | tak | tak | Mod (rozkład z istniejącego modelu rożnych, `count_dispersion`) |
| 14 | piłka | „Liczba strzałów w obramowanie bramki” (mecz / drużyna / 1.połowa) | (OFFER) | 77 + 3 + 2 wystąpień | `hitWoodwork` w 44% meczów (600 najnowszych); brak klucza ≠ 0 nie ustalone | niepewna (brak klucza) | W (reguła zero / brak jak `metrics.OWN_FEED_MARKER`) + Mod |
| 15 | piłka | „Którykolwiek z zawodników odda powyżej X (celnych) strzałów / …” | (OFFER) | 126 wystąpień | tak (lineups) | tak | Mod (maksimum po zawodnikach) |
| 16 | piłka | „Zawodnik - otrzyma kartkę / 1. kartkę / czerwoną kartkę” | (OFFER) | 91 | tak (incydenty) | tak | W + Mod |
| 17 | piłka | „1. / 2. połowa - liczba celnych strzałów - handicap” | (OFFER) | 7,2 | tak | tak | **M**: `market_mapper.py:1002-1004` `_STAT_VARIANT_HANDICAP` zna tylko „liczba strzalow”; dopisać „liczba celnych strzalow” → `handicap_shots_on_target_1h/_2h` (+ `STAT_VARIANT_MARKETS`, przełącznik). Wartość mała: pojedyncza linia, nie dojdzie do 0,70 (C2) |
| 18 | siatkówka | „N set - <drużyna> liczba punktów” | 234857 (T1) / 234858 (T2) | 3,6 / ~4 | tak | tak | M + Mod; sbv „1-24.5” = set-linia |
| 19 | hokej | „Wszystkie tercje powyżej X goli” | 633 | 11,2 | tak | tak | Mod - 11-20: w górnym paśmie model przeszacowuje (0,704 → 0,628), odrzucone |

**Nieobliczalne ze źródła (Sofascore nie ma danych):**
- piłka: kolejność zdarzeń innych niż gole i kartki („Kto pierwszy wykona X
  rzutów rożnych”, ~475 wystąpień dziennie), VAR, „sfaulują się nawzajem”,
  „liczba odbiorów na zawodniku”;
- CS2: zabójstwa z AWP, zabójstwa otwierające (jest tylko `first_kills_diff`),
  rundy z multi-zabójstwem, eliminacje nożem / granatem / mołotowem, rundy
  pistoletowe i N. runda (brak danych na poziomie rundy);
- hokej i kosz: kolejność goli / punktów (wyścig do X, N. gol, pierwsze
  punkty), bo w cache nie ma incydentów.

**Kombinacje** (`;`, buildery Superbetu, np. hokejowe pary zawodników NHL
232044-232084 i 2386xx) są poza zakresem: sofa nigdy nie wycenia buildera.

## C. Czytane, ale strukturalnie nie mogą wydrukować (12-01..12-07)

Źródło: `08_refusals*.json` (każdy wiersz CONFIDENCE, `reason` null = przeszedł).

1. **Kosz, cała część statystyczna: zero wierszy z pewnością ≥ 0,70 w 7 dni.**
   - Rodziny: suma (2632 wierszy dziennie), handicap (1848), suma drużyny (1316),
     h1 / h2 / kwarty, parzystość, wszystkie propsy zawodników (punkty, zbiórki,
     asysty, kombinacje, 3PM, rzuty wolne, z gry, za 2, faule, straty, bloki,
     przechwyty).
   - Powód: krzywe historii w
     `config/sofa_sport_confidence_calibration.next.2026-11-07.json`
     (`sports.basketball.curves`) kończą się poniżej 0,70.
     - `total|OVER`: kubełki tylko do 0,60-0,70, realizacja 0,549;
     - `team_total|OVER`: 0,75-0,80 realizuje 0,650, a 0,70-0,75 tylko 0,563.
   - Przykład z 12-06: team_total @ 1,43 przy forecast_p 0,72-0,75 dostaje
     pewność 0,507. Maksymalna pewność w tym dniu:
     - total 0,685;
     - handicap 0,621;
     - team_total 0,573;
     - player_points 0,519.
   - Dodatkowo `NO_LEAGUE_RATE` odrzuca ~5,9 tys. wierszy sumy i ~5,9 tys.
     handicapu tygodniowo.
   - Drukuje się tylko zwycięzca (24 / tydz.), quarter_1x2 (22) i h1_1x2 (9).

   Nowe rynki kosza z sekcji B (3, 4, 5, 11, 12) też nie wydrukują, dopóki model
   kosza nie dyskryminuje lepiej. Kolejność pracy: najpierw model, potem
   pokrycie.
2. **Piłka, pojedyncze linie statystyczne.**
   - Rodziny: faule (mecz / drużyna / połowy), auty, wybicia od bramki, odbiory,
     strzały i celne w połowach, spalone w połowach, `most_*` połów, handicapy
     rożnych / kartek / strzałów w połowach, both_over auty / odbiory / spalone.
   - Wynik: 0 wierszy ≥ 0,70 w 7 dni.
   - Powód: Superbet wystawia jedną linię ~1,85 / 1,85 (p ≈ 0,5), bez drabinki.
     Przy progu 0,70 model musiałby różnić się od ceny o 20 pp.
   - Wniosek: pokrycie tych rynków nie zwiększy druku. Wartość mają tylko jako
     sekcja „Rynki statystyczne” (`stat_section.json`).
3. **Piłka, propsy jednostronne.**
   - Rodziny: `player_shots_on_target_for`, `player_assists_for`,
     `player_offsides_for`, `player_*_shots_*` (strzały wg części ciała /
     miejsca).
   - Wynik: 0 wierszy ≥ 0,70.
   - Powód: Superbet wystawia tylko „powyżej”, więc strona UNDER to `NO_PRICE`,
     a OVER 0,5 stoi przy p ~ 0,5.
   - Drukują się tylko `player_shots_for` (43), `player_tackles_for` (54),
     `player_fouls_for` (7), `player_fouls_drawn_for` (11).
4. **CS2.**
   - Rodziny: player_kills / deaths / headshots / assists, team_kills,
     rounds_total / rounds_handicap serii, maps_total, exact_maps.
   - Wynik: 0 wierszy ≥ 0,70 (BELOW_FLOOR).
   - Drukują się tylko map_rounds_handicap (72 / tydz.), map_rounds_total (64)
     i map_team_rounds (8).
5. **Hokej, propsy.**
   - Rodziny: player_shots_on_goal (212 wierszy dziennie), plus_minus, points,
     blocked_shots, hits, faceoff_wins, goalie_saves.
   - Wynik: 0 wierszy ≥ 0,70.
   - Drukuje się tylko player_pp_points (252 / tydz.).
6. **Siatkówka.**
   - points_total: 3 przejścia na tydzień;
   - points_handicap: 0;
   - parzystości (points_odd_even, set_points_odd_even): 0 - z natury rzut
     monetą;
   - sets_count: 0.

## D. Kontrole pominięte (nie „działa”, tylko „nie sprawdzone”)

- Bezpośrednie porównanie wierszy `04_offer.json` z surowymi nazwami Superbetu
  dla rynków czytanych. Surowych nazw nie ma na dysku, a sieci nie wolno było
  użyć. Zastąpiły je testy na wynikach (A1).
- Dostępność lineups NCAA w koszu i lineups lig innych niż NBA w Sofascore.
  W cache ich nie ma, nie zostały pobrane. Potrzebna sonda.
- Czy brak `hitWoodwork` oznacza 0.
- Reguły Superbetu dla nowych rynków (regulaminu nie czytałem): kosz
  statystyki drużyn, siatkówka punkty drużyny (czy złoty set się liczy),
  CS2 „[1.&2. mapa]”.
- Wielkość ogonów kobiecych „(K)” w koszu: zmierzona na rezydualnych
  handicapu, bez sprawdzenia płci w Sofascore.
