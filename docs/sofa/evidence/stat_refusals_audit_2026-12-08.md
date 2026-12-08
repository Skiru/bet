# Odmowy nóg rynków statystycznych - audyt 2026-12-08

**Pytanie (operator 2026-12-08).** Rynki statystyczne (nie gole / 1X2 / wynik; propsy zawodników włącznie) mają być produkcyjne, a „nic, co mogło wygrać, nie jest cięte po nazwie”. Które powody odmowy w CONFIDENCE / SPORT_CONFIDENCE odcinają nogi statystyczne, które poza tym by się wydrukowały, i czy te nogi realizują się na swojej pewności? `LINE_BEYOND_SAMPLE` / `MODE_LOSES` na rynkach drużynowych mierzy osobny pomiar (`shape_gates_team_2026-12-08.md`) - tu tylko w tabeli zbiorczej.

**Metoda.** `scripts/sofa/measure_stat_refusals.py` (tylko odczyt). Wiersze: `08_refusals.json` / `08_refusals_sports.json` każdego dnia (zapis odmów CONFIDENCE). Noga „by się wydrukowała”, gdy pewność - albo p arkusza dla powodów sprzed krzywej - >= 0.70 i x >= 0.90. Wyniki: `07_settled.json` dnia (wiersze arkusza piłki i tenisa), złączenie po (mecz, rynek, podmiot, linia, kierunek); sporty mierzone nie mają tam wyniku. Liczenie odmów: 2026-11-25..12-07 (13 dni z wynikiem) + 12-08 osobno; realizacja: 2026-10-21..12-07. Bootstrap po meczach (2 000). Dla powodów sprzed krzywej porównanie jest z p arkusza, którego punkt odniesienia to nogi przepuszczone: **-1.1 pp [-1.7, -0.5]** względem p.

## Wynik - tabela zbiorcza (nogi statystyczne x >= 0.90, rozliczone)

| powód | nogi (14 dni) | nogi rozl. 10-21..12-07 | mecze | zreal. - pewn. (pp) | ROI | werdykt |
|---|---|---|---|---|---|---|
| przepuszczone (punkt odniesienia) | - | 30 087 | 2 527 | +0.8 [+0.2, +1.4] | -3.7% | - |
| `THIN_SAMPLE_FOR_BUILDER` (drużynowe) | 1 747 (wszystkie) | 3 919 | 1 010 | **+0.0 [-1.5, +1.5]** | -5.1% | **ODCINA DOBRE NOGI** |
| `MODEL_ABOVE_OWN_SAMPLE` (auto-WATCH) | 399 | 1 079 | 590 | **+0.9 [-2.0, +3.5]** | -3.8% | **ODCINA DOBRE NOGI** |
| `ODDS_TOO_LOW` (kurs < 1.0867) | 8 022 | 24 401 | 2 441 | +0.4 [-0.0, +0.8] vs p | -4.4% | reguła ceny, nieaktualne uzasadnienie |
| `NOT_SETTLEABLE` | 904 | 1 008 | 231 | -3.6 [-7.8, +0.3] vs p | -3.1% | zmierzona (24% nierozliczonych) |
| `NO_LINE_EVIDENCE` | 522 | 1 580 | 605 | **-19.4 [-22.8, -16.2]** vs p | -8.7% | CIĘCIE SŁUSZNE |
| `CROSS_LEAGUE_UNLINKED` | 115 | 476 | 103 | **-15.0 [-22.1, -6.2]** vs p | -14.4% | CIĘCIE SŁUSZNE |
| `NO_FETCHED_AT` | 155 | 467 | 242 | -1.6 [-5.9, +2.5] vs p | +2.6% | słuszne (linia zniknęła z oferty), zła nazwa |
| `SAMPLE_CROSSES_SEASON` | 41 | 282 | 84 | -3.7 [-11.0, +2.8] | -9.2% | NIEROZSTRZYGNIĘTE |
| `MARGIN_TOO_HIGH` / `ONE_SIDED_NOT_ADMITTED` | 15 / 15 | 44 / 18 | - | +3.5 [-7.8, +12.7] / -13.0 [-35.9, +9.0] | - | NIEROZSTRZYGNIĘTE (za mało) |
| `KICKED_OFF` | 1 724 | - | - | - | - | słuszne (mecz trwa) |
| `NO_CLASS_CURVE`, `LINE_OUTSIDE_FIT`, K13 / K13b, `NO_LEAGUE_RATE` | 0 nóg statystycznych | - | - | - | - | nie dotyczy rynków statystycznych w tym okresie |
| `CATCH_ALL_BUCKET`, `STALE_SAMPLE` | 0 / 3 | - | - | - | - | marginalne |

## THIN_SAMPLE_FOR_BUILDER na singlach drużynowych

`run_confidence.py:946-962` odcina singla drużynowego, gdy próbka ma < 10 wartości (`confidence.MIN_BUILDER_SAMPLE`, `confidence.py:397`) - stała napisana dla builderów („próbka 10 to centrum dla nogi mnożonej”), nigdy nie mierzona na singlach drużynowych. Wszystkie odcięte nogi to rynki `_for` (jedna strona: 10 ostatnich meczów); totale czytają obie strony i nie spadają pod 10.

| grupa | nogi | mecze | pewność | zreal. | zreal. - pewn. (pp) |
|---|---|---|---|---|---|
| przepuszczone drużynowe | 29 595 | 2 527 | 0.789 | 0.798 | +0.9 [+0.3, +1.5] |
| THIN drużynowe | 3 919 | 1 010 | 0.782 | 0.782 | +0.0 [-1.5, +1.5] |
| n = 9 | 3 092 | 862 | 0.783 | 0.777 | -0.6 [-2.4, +1.2] |
| n = 8 | 744 | 325 | 0.779 | 0.801 | +2.2 [-1.0, +5.1] |
| n = 7 | 72 | 46 | 0.773 | 0.792 | +1.9 [-8.1, +10.4] |
| n = 5-6 | 11 | 8 | 0.779 | 0.909 | za mało |
| od 11-20 (THIN / przepuszczone) | 2 210 / 17 370 | - | - | - | +1.1 [-0.9, +3.0] / +0.7 [-0.1, +1.5] |

Per rynek (piłka; THIN vs przepuszczone tego rynku): corners_for -0.3 [-2.7, +1.9] (1 519) vs -0.6; corners_1h_for +2.0 [-0.5, +4.7] (921) vs +0.3; corners_2h_for +1.6 [-3.5, +6.2] (250) vs -3.9; shots_on_target_for -0.9 [-5.0, +2.9] (470) vs +1.5; shots_for -0.6 [-6.3, +4.9] (322) vs +0.7; saves_for -3.4 [-9.4, +2.4] (202) vs -0.1; cards_points_for -2.7 [-8.9, +3.4] (175) vs -1.1; offsides_for +5.7 [-5.9, +15.6] (45, nierozstrzygnięte). Tenis (asy / podwójne błędy per set): < 10 nóg.

**Zakres PASS** (>= 50 nóg, przedział obejmuje zero lub wyżej): `("football", "corners_for")`, `("football", "corners_1h_for")`, `("football", "corners_2h_for")`, `("football", "shots_on_target_for")`, `("football", "shots_for")`, `("football", "saves_for")`, `("football", "cards_points_for")`. **Minimalna próbka, która trzyma: 8** (n = 8: +2.2 [-1.0, +5.1], 744 nogi); n = 7 bez sygnału przeciw, ale 72 nogi; 5-6 niezmierzone.

**Dlaczego tak często 9 wartości (Manchester City, obrony, 12-08).** Okno to 10 ostatnich meczów; brakujący mecz nie jest dociągany z 11. Na 1 763 odciętych nogach THIN (dni z `03_samples.json`) brakująca wartość to: brak statystyk meczu / klucza / niespójny feed (1 273 nóg ma taki brak), mecz po dogrywce lub karnych (331 nóg tylko z tego powodu) i **mecz zakończony karnymi bez dogrywki - 159 nóg tylko z tego powodu**. Man City: brakuje EFL Cup Man City - Brighton (17124624, 2026-10-28, status 120 AP, 2:2, karne 4:3, bez klucza extra1/extra2 - `played_extra_time` = False; obrony ALL 4:1 = 1ST 3:1 + 2ND 1:0). Mecz trwał 90 minut, a próbka go odrzuca: `metrics.py:1755-1762` - warunek `(not settling or played_extra_time(listing_event))` przy `settling=False` odrzuca każdy kod 110/120, także karne bez dogrywki (SETTLE takiego meczu nie odrzuca). `FOOTBALL_SAMPLE_WINDOW` nie ma tu udziału.

## Inne ustalenia

- **`MODEL_ABOVE_OWN_SAMPLE`** (`confidence.py:705`, auto-WATCH, wciąż usuwa nogę - `READ_REMOVALS_ANNOTATE` dotyczy tylko odczytów analityków). Zmierzony 2026-10-04 na `p_central` przed krzywymi i względem ceny (ROI -8.2%); dziś odcięte nogi realizują się na swojej pewności (+0.9 [-2.0, +3.5], 1 079 nóg), ROI jak przepuszczone. Pomiar z 10-04 nie opisuje już dzisiejszej pewności.
- **`ODDS_TOO_LOW`** (`run_confidence.py:212`, `MIN_ODDS = 1/0.9202`): uzasadnienie „poniżej 1.0867 noga nie ma dodatniego EV” pochodzi sprzed reguły x >= 0.90 (10-05); pod x >= 0.90 próg wynikający z sufitu krzywej to 0.978, czyli żaden. Nogi realizują się na p (+0.4 [-0.0, +0.8]). To reguła ceny - decyzja operatora, nie usterka.
- **`NO_FETCHED_AT`** to w praktyce „linia arkusza zniknęła ze świeżej oferty” (`run_confidence.py:680`: klucz nieobecny w `fetched`), nie brak znacznika czasu. Cięcie słuszne; nazwa myląca.
- **`NO_PRICE` (Barcelona - Manchester City, 682 wiersze)**: wszystkie to UNDER propsów zawodników, których Superbet nie wystawia (rynek jednostronny, tylko „N+”). Na 12-07: 5 013 z 5 018 wierszy statystycznych `NO_PRICE` to brak drugiej strony; 0 dziur w mapowaniu. Na 12-08: 910 wierszy statystycznych `NO_PRICE` ma w ofercie wycenioną stronę; wszystkich rynków takich wierszy jest 1 391, z czego 1 094 to jeden mecz (Millwall - Sheffield United, niżej), reszta 4 mecze tenisa z ceną z 06:08Z i 3 pojedyncze.
- **Zawodnicy Barcelona - Manchester City (Adeyemi, Enzo Fernandez, Anderson, Ndiaye, Semenyo, Gordon, Bouaddi)**: każda z 2 866 obserwacji próbek zawodników tego meczu jest w składzie tego meczu w cache (`sofa_event_stats.lineups_json`); Adeyemi i Gordon grają w Barcelonie (Barcelona - Celta 12-05), Enzo, Anderson, Ndiaye, Semenyo, Bouaddi w Man City (Brentford - Man City 12-05). Nie usterka.
- **Rodziny, które się nie drukują**: faule, auty, wybicia od bramki, odbiory drużynowe, połowy spalonych / strzałów, większość propsów zawodników piłki i koszykówki - prawie wszystko to `BELOW_CONFIDENCE_FLOOR` / `BELOW_FLOOR`: Superbet wystawia linie przy medianie (p arkusza <= 0.84, pewność <= 0.68), więc żadna nie dochodzi do 0.70. Nie usterka bramki. Niezmapowane rynki statystyczne Superbetu (tenis „Asy N+”, „N. set - asy”, piłka okna minutowe, „którykolwiek zawodnik”) - przegląd `nowe_rynki_2026-11-20.md`.
- **Sporty**: `NO_MODEL_P` koszykówka - mecze spoza NBA (model zawodników tylko NBA) i 15 zawodnik-meczów NBA (m.in. Brandon Ingram 4 razy, Ja Morant, Haliburton - podejrzenie: brak historii zawodnika w nowym klubie; niezbadane). `NOT_IDENTIFIED` CS2: 900 wierszy PGL Major Singapore (tożsamość zdarzenia, nie rynek).

## Usterki

1. **Mecz zakończony karnymi bez dogrywki wypada z próbek** (`src/bet/sofa/metrics.py:1755-1762`, także karty `metrics.py:1735`). 90 minut liczników jest w payloadzie; próbka traci wartość, a 159 nóg drużynowych w ~3 tygodniach spadło przez to tylko na THIN. Poprawka: w `extract_metric` warunek odrzucenia dla próbek `is_extra_time_event(ev) and played_extra_time(ev)` (jak przy SETTLE); dla meczów z dogrywką i podziałem ET1/ET2 - `regulation_statistic` (1ST + 2ND) także w próbkach. Zmienia to, co się drukuje -> przełącznik w `bet.sofa.epochs` (komentarz w `metrics.py:1720-1722` tak każe).
2. **Millwall - Sheffield United 12-08 przypięty do meczu z 11-13.** `02_fixtures.json`: Sofascore 16391301 (Championship, runda 20, kickoff 2026-11-13, status w cache `finished` 1:2, `statistics_json` NULL, pobrany 11-14) dla Superbet 14919649 (12-08 19:45Z); `kickoff_disagreement_h` = 600.75, `identity` CONFIRMED. Na 11-13 ten sam event był przypięty do wpisu Superbetu „Millwall - Sheffield United U21”. Skutek: cały mecz `NO_PRICE` (1 094 wiersze) - nic nie wydrukowane, ale noga z takiej pary byłaby liczona z próbek na 11-13 i rozliczona wynikiem z 11-13. `resolve.py:1905` liczy `kickoff_disagreement_h` i nic go nie bramkuje. Poprawka: RESOLVE (i LATE_RESOLVE) odrzuca dopasowanie, gdy `kickoff_disagreement_h` przekracza okno sportu (`MATCH_WINDOW_S`) albo zbuforowany event ma status `finished` przed zegarem Superbetu - z testem. Jedyny taki przypadek 11-10..12-08.

## Zastrzeżenia

- Pewność odciętej nogi to liczba zapisana w `08_refusals.json` ostatniej przebudowy dnia; noga musiałaby jeszcze przejść bramki stojące po danym powodzie (dla THIN: wiek próbki, `MODEL_ABOVE_OWN_SAMPLE`).
- Wyniki tylko dla piłki i tenisa (`07_settled.json`); nogi sportów mierzonych bez wyniku w tym pomiarze.
- Wiersze bez wyniku (`NOT_SETTLEABLE` 24%, `NO_FETCHED_AT` 35%) wypadają z realizacji.
- Pomiar na liniach Superbetu z 7 tygodni, nie na historii; jedna krzywa w okresie zmieniała się (refity, przełączniki) - pomieszane epoki.
