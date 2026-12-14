# Pre-rejestracja: metadane ponad zainstalowane modele - wszystkie sporty (2026-12-14)

GO operatora 2026-12-14. **Wyłącznie pomiar:** nic w tym badaniu nie zmienia tego, co się drukuje. Rodzina, która
zaliczy egzamin, staje się co najwyżej **propozycją** przełącznika w `bet.sofa.epochs` (tylko status `PASS`, sekcja 10);
statusy `PASS_EXAM_SEEN` i `PASS_K_KICKOFF` dają wyłącznie propozycję testu wprzód. Instalacja wymaga osobnej zgody
operatora (CLAUDE.md "Changing the pipeline" 3-4). Brak zaliczonej rodziny = raport zerowy jest produktem.

Wejścia (napisane 2026-12-14 przez agentów inwentaryzacji; liczby traktowane jako twierdzenia, sprawdzenia w sekcji 19):
`data/measure_meta_2026-12-14/methodology.md`, `inventory_football.md`, `inventory_bb_hockey.md`,
`inventory_vb_cs2_tennis.md`. Przegląd adwersarialny przed zamrożeniem: `data/measure_meta_2026-12-14/prereg_review.md`
(4 BLOCKER, 15 MAJOR, 12 MINOR; rozstrzygnięcia w sekcji 20). Wzorce: `schedule_context_prereg_2026-11-09.md` (forma,
reguła (c), stan na 00:00Z D5), `pair_h2h_2026-10-13.md` (projekt H2H i placebo),
`tor_a_prereg_sciagniecie_srodka_2026-12-09.md` (zamrożenie md5).

**Zamrożenie - dwa commity.**
1. **`spec_sha`** = commit, w którym ten plik trafia do repozytorium (jeszcze nie zacommitowany). Od `spec_sha`
   niezmienne są: lista 25 rodzin i ich rynki, ramię R i metryka pierwotna, reguła S0-S6 / P1-P7, m = 25 w Holmie,
   okresy i okna spalone, definicje K i ich poziomy czasu, reguła as-of, kubły ekspozycji, placebo i kontrole, stałe
   i siatki z sekcji 18a, kolejność egzaminów (sekcja 15, G4). W rozwoju wolno zmienić **wyłącznie** to, co wymienia
   sekcja 7 "Iteracje" (poprawki poprawności, wybór z zamrożonych siatek); każde inne odstępstwo = poprawka do
   prerejestracji (sekcja 15, G6) zapisana przed `freeze_sha`.
2. **`freeze_sha`** = jeden globalny commit zamrożenia po rozwoju **wszystkich** 25 rodzin (sekcja 15, G1b). Żaden
   egzamin żadnej rodziny nie otwiera się przed nim; po nim kod cech, baz, ramienia R i bety są niezmienne dla
   wszystkich rodzin.

**Stan wiedzy w chwili zamrożenia.** W tym badaniu nie policzono żadnej reszty (y - środek) z żadną nową cechą i nie
odczytano żadnego wyniku okresu egzaminu. Przy pisaniu i rewizji czytano wyłącznie dane bez wyników: liczności meczów i
wierszy, obecność składów, listy graczy (kadry meczowe, `missingPlayers`, migawki przedmeczowe) z czasami pobrania,
identyfikatory drużyn i terminarz NBA, średnie **środków** bazowych (nie y) z `marginal.pkl`, alfy rozrzutu z configu.
Jedyny wyjątek, ujawniony w sekcji 12: diagnostyka "stage E" inwentaryzacji piłki (surowe korelacje indeksów XI z
licznikami na wszystkich danych, także okresu egzaminu) - skutkiem jest status `PASS_EXAM_SEEN` dla F1, F4, F5, F7.

## 1. Cel i jedyna definicja "pomogło"

Czy metadane - kto gra, nieobecności, bramkarz, ciągłość składu, styl, szybkość kortu, ponowne H2H, odpoczynek - poprawiają
**prognozę statystyki** ponad zainstalowany model **przekalibrowany** (ramię R, sekcja 6), poza próbą. Miara: log loss (NB
dla liczników, Bernoulli dla binarnych, log score rozkładu predykcyjnego modelu sportu), kalibracja. Cena Superbetu,
podatek i ROI nie są kryterium (reguła główna operatora 2026-12-04); dyskryminacja w paśmie ceny raportowana obok, nigdy
jako próg.

"Pomogło" = rodzina zalicza regułę P1-P7 (sekcja 10) na swoim jedynym egzaminie, na poziomie K (sekcja 4), wobec ramienia
R. Wynik U (górna granica z faktycznym składem) nigdy sam nie prowadzi do propozycji. Poprawa samej rekalibracji
(S(R) - S(baza) < 0) jest raportowana osobno jako wynik rekalibracji - przydatna sama w sobie, **nie** jest zaliczeniem
metadanych.

**Zasięg wniosku (populacja pokryta).** Wniosek rodziny dotyczy wyłącznie populacji, na której była mierzona, nazwanej w
raporcie (rozgrywki, drużyny, warunek pokrycia i profilu z sekcji 18a). Propozycja przełącznika obejmuje tylko wiersze
spełniające ten sam warunek pokrycia na żywo; pozostałe wiersze zostają bez zmian (x = 0). Przykłady: piłka - drużyny ze
składami w cache (TOP 2026 100%, REST 17,6%) i filtrem profili; tenis - turnieje ze statystykami serwisu (ITF 56-75%);
koszykówka - NBA; hokej H3 - ligi z boksem.

## 2. Dane, okno, kopia bazy

- **Baza:** wyłącznie zamrożona kopia `data/refit_2026-12-09/sofa.db` (VACUUM INTO z 2026-12-09), otwierana
  `sqlite3.connect("file:data/refit_2026-12-09/sofa.db?mode=ro", uri=True)`. Żywa `data/sofa.db` nie jest czytana przez
  żadne ciężkie zadanie tego badania. CLI `sqlite3` nie jest używane.
- **Cache (tylko odczyt, z kopii w katalogu roboczym, nigdy zapis do `data/cache/`):**
  `data/track_a_2026-12-09/full/marginal.pkl` (1 897 984 wiersze taśmy, 81 272 mecze, 2025-12-01..2026-12-08, 12 rodzin
  stron; flagi w `collect_meta.json`), `data/cache/football_history.pkl` (żywy cache - badanie czyta **kopię** zrobioną raz,
  md5 w manifeście), pliki `runs/sofa/shadow/<sport>/<d>/` (`snapshots.jsonl`, `settled.json`, `player_model.jsonl`) i
  `runs/sofa/cs2/<d>/`.
- **Duplikaty taśmy:** `marginal.pkl` zapisuje każdą parę (mecz, rynek, strona) rynków pełnego meczu **dwukrotnie**
  (dwa wywołania `live_centre`; sprawdzone: 135 134 wierszy `corners_for` egzaminu = 67 567 unikalnych stron, identyczne n i
  średnia próbki). Etap `baseline` deduplikuje po (event_id, rynek, strona) po sprawdzeniu, że duplikaty mają identyczny
  środek (test; różnica = błąd, przebieg staje). Jednostką jest strona-mecz, nigdy wiersz surowej taśmy.
- **Koniec okna:** start meczu < **2026-12-09T00:00Z** (ostatni dzień danych 2026-12-08). Dzień 2026-12-09 jest buforem;
  wiersze od 2026-12-10T00:00Z należą do egzaminu toru A (`T-TRACK-A-CENTRE-SHRINK-FORWARD`) i **nigdy** nie są czytane.
  Narzędzie odmawia wiersza z `ts >= 2026-12-09T00:00Z` (test, sekcja 13).
- **Wyniki (y) w osobnym magazynie:** etap `baseline` zapisuje środki / p bez wyników i **usuwa `actual`** z wierszy
  egzaminu przy kopiowaniu z `marginal.pkl`; y okresu egzaminu idą do `data/measure_meta_2026-12-14/<sport>/y_exam.*`,
  pieczętowane (`stakes_exam_guard.seal`, manifest), odczytywane tylko przez podkomendę `exam` (sekcja 15). Wyniki
  wcześniejszych meczów z okresu egzaminu wolno czytać **wyłącznie** w funkcjach cech as-of (profile, stawki, reszty par,
  przekonanie turnieju), pilnowanych testem niezmienniczości (sekcja 13).
- Bez sieci, bez mostka, bez backfillu. Brak danych = rodzina mierzona na tym, co jest, albo nierejestrowana (sekcja 17).

## 3. Okresy: rozwój, okna spalone i zapieczętowany egzamin

Granica = start meczu UTC. "Rozgrzewka" = historia czytana tylko do budowy cech i stanu modeli (bez oceniania). W rozwoju
współczynniki (ramię R i beta) są dopasowywane walk-forward po miesiącach (każdy miesiąc oceniany współczynnikiem z wierszy
ściśle wcześniejszych). Egzamin = jeden przebieg na rodzinę, współczynniki zamrożone z całego rozwoju. "Spalone" = wiersze
ani rozwoju, ani egzaminu tej rodziny (wcześniejsze spojrzenie na tę samą hipotezę, sekcja 12).

**Połowy** (S0, S4, P6) = podział w medianie startów wierszy rodziny w danym okresie (równe liczności), nie po dacie
kalendarzowej.

| sport / rodziny | rozgrzewka | rozwój (oceniane miesiące) | spalone | **egzamin (raz)** | liczność egzaminu | najwyższy status |
|---|---|---|---|---|---|---|
| piłka F1, F4-F7 (składy) | składy od 2025-10 (profile graczy), historia | 2025-12-01..2026-07-31; ocena od 2026-02-01 | - | **2026-08-01..2026-12-08** | 7 223 mecze taśmy ze składem (spr.); np. `corners_for` 7 006 meczów ze składem; po filtrze profili szac. ~9,1 tys. stron | `PASS_EXAM_SEEN` (stage E) |
| piłka F2, F3 (składy) | jw. | jw. | **2026-08-01..2026-10-22** | **2026-10-23..2026-12-08** | 2 935 meczów taśmy ze składem (spr.); `cards_points_for` 2 871 | `PASS` |
| piłka F8 (styl) | jw. + statystyki drużyn od 2024 | jw. | - | **2026-08-01..2026-12-08** | 40 960 meczów taśmy (spr.); `corners_for` 36 391 meczów / 67 567 stron | `PASS_EXAM_SEEN` (tor A) |
| piłka F9 (mecz-styl) | jw. | jw. | - | **2026-08-01..2026-12-08** | jw. | `PASS` |
| piłka F10 (H2H) | pamięć par z wierszy taśmy od 2025-12-01 | 2025-12-01..2026-07-31 | **2026-08-01..2026-10-12** | **2026-10-13..2026-12-08** | 17 203 mecze taśmy; z k >= 1: `corners_for` 7 104, `cards_points_for` 6 007, `shots_for` 5 470, dowolny rynek (zastępczo gole) 7 917 meczów (spr.) | `PASS` |
| hokej H2, H3 | cała historia wyników; boksy NHL od 2024-10-04, Europa od 2024-10 | do 2026-01-31 | - | **2026-02-01..2026-12-08** | ~19 tys. meczów (szac., listingi kopii) | `PASS` |
| hokej H1 (bramkarz) | jw. | U: 2024-10-04..2026-01-31 | - | **brak egzaminu historycznego** (D-M6) | K: ~450 meczów NHL 2026-10-01..12-08 | test wprzód |
| koszykówka B1, B2, B4 | wyniki od lat; boksy NBA od 2025-10-22, Europa od 2024-10 | do 2026-02-28 (NBA 892 mecze, spr.) | - | **2026-03-01..2026-12-08** | NBA 769 meczów z boksem (spr.) | `PASS` |
| koszykówka B3 (b2b) | jw. | jw. | **2026-03-01..2026-09-30** | **2026-10-01..2026-12-08** | NBA 340 meczów, 112 stron-meczów b2b (spr.) | `PASS` |
| tenis T1, T2 | cała historia (statystyki serwisu od 2025) | 2025-01-01..2026-06-30 | - | **2026-07-01..2026-12-08** | ~34 tys. singli best-of-3 z oboma ocenionymi (szac.); ~26 tys. ze statystykami serwisu | `PASS` |
| tenis T3 (nawierzchnia) | jw. | jw. | - | **2026-07-01..2026-12-08** | jw. | `PASS_EXAM_SEEN` (audyt 10-13) |
| tenis T4 (H2H) | jw. | 2025-01-01..2026-06-30 | **2026-07-01..2026-10-12** | **2026-10-13..2026-12-08** | ~13 tys. meczów; ~1,8 tys. z k >= 1 (szac.) | `PASS` |
| CS2 C1, C2 | od 2025-10-01 (rozruch Elo do 2025-12-31) | 2026-01-01..2026-07-31 (~9,7 tys. serii) | - | **2026-08-01..2026-12-08** | 6 548 serii (spr., `cs2_series`) | `PASS` |
| siatkówka V1, V2 | cała historia wyników | do 2026-07-31 (sezon 2025-26) | - | **2026-08-01..2026-12-08** | ~11,4 tys. meczów listowanych (spr.), mniej zakończonych z ocenionymi stronami | `PASS` |

"spr." = policzone bez wyników 2026-12-14 (`data/measure_meta_2026-12-14/prefreeze_counts.json`,
`scripts/prefreeze_counts.py`); "szac." = niesprawdzone. **Żadne rozstrzygnięcie (okna, łączenie, D-M3 / D-M4) nie opiera
się na liczbach z sekcji 9.** Przed otwarciem jakiegokolwiek egzaminu etap `count` (bez wyników) zapisuje dokładne N, N
narażonych i r_f (średnia liczba wierszy rodziny na mecz) per rodzina x kwartał x kubeł x warstwa do
`data/measure_meta_2026-12-14/counts.json`; reguła mocy S5 (sekcja 10) i progi na wiersz (sekcja 9) są liczone z tego pliku.

## 4. Poziomy U i K; poziom czasu K; bramka U -> K; audyt S6

### 4.1 U i K

- **U (górna granica, tylko przesiew):** cecha z faktycznym składem / bramkarzem / rotacją z post-meczowego
  `lineups_json` (starterzy, nigdy minuty dzisiejszego meczu). Mierzone tylko w rozwoju. Zaliczenie U samo nic nie
  proponuje.
- **K (wiedza przed meczem):** ta sama cecha z tym, co było znane w chwili odcięcia (sekcja 4.2). **Tylko rodziny K mogą
  zaliczyć egzamin.** Jedna wersja K pierwotna na rodzinę (D-M19); inne warianty tylko opisowo (poza Holmem).
- **Bramka U -> K (S0, rozwój):** rodzina jest mierzona w K tylko gdy jej U w rozwoju (walk-forward, ocenione miesiące
  rozwoju, **wobec ramienia R**) ma zysk na wiersz Delta_f / r_f <= -g_U(f) **i** górną granicę 95% Delta_f < 0
  (dwukierunkowy bootstrap klastrów jak P1, 2000 powtórzeń, ziarno 0 przekazane jawnie), przy tym samym znaku w obu
  połowach rozwoju. g_U(f) = min(5e-4, s_f · c_mat² / (2v)), s_f = faktyczny udział kubła rodziny (D-M13: 0,3 dla kubła
  |eta|, udział wskaźnika naturalnego z `counts.json`) - tabela w sekcji 9 (D-M2).
- Rodziny bez wersji "faktycznej" (styl, mecz-styl, H2H, odpoczynek, tempo, kort, kształt serwisu, nawierzchnia, siatkówka,
  poziom turnieju CS2): **U = K**, bramka dotyczy cechy K bezpośrednio.

### 4.2 Poziom czasu K i odcięcie t_b

- **Odcięcie budowy t_b(mecz):** piłka i tenis - 00:00Z dnia startu (UTC); hokej, koszykówka, siatkówka, CS2 - 05:00Z
  dnia sofa D, do którego mecz należy (start w [D 05:00Z, D+1 05:00Z), CLAUDE.md "Measured sports"). Budowa dnia idzie ok.
  06:00Z, więc t_b jest wcześniejsze niż SHEET.
- **K_build** = wszystko, czego cecha potrzebuje, jest znane w t_b. **K_kickoff** = wymaga wiedzy tuż przed startem.
  Zaliczenie K_kickoff = status `PASS_K_KICKOFF` = wyłącznie propozycja testu wprzód z listami zbieranymi na żywo w porze
  budowy, nigdy przełącznik na obecnym harmonogramie budowy.

| rodzina | K pierwotne | poziom czasu |
|---|---|---|
| F1, F2, F4, F5, F6, F7 | K-XI z historii minus K_persist (4.3) | K_build |
| F3 | K-XI jw.; wiersze propsów = starterzy (warunek rozliczenia Superbetu, oba ramiona) | K_build |
| F8, F9, F10 | stawki stylu / profile / pamięć par as-of t_b | K_build |
| H1 | bramkarz nazwany w rynku 230026, snapshot z ts <= planowany start - 10 min | **K_kickoff** (bez egzaminu, D-M6) |
| H2, B3 | terminarz (godziny od poprzedniego meczu, b2b) | K_build |
| H3 | trwałość: nieobecny w poprzednim meczu drużyny o starcie <= t_b - 3 h i nie grał od tamtej pory | K_build |
| B1, B2 | rotacja as-of minus K_persist (4.3) | K_build |
| B4 | tempo as-of t_b | K_build |
| T1-T4 | turniej, nawierzchnia, hala, model punktowy, pamięć par as-of t_b | K_build |
| C1 | piątka z ostatniej serii drużyny o starcie <= t_b - 4 h | K_build |
| C2 | poziom / etap / format z terminarza; mapy z 24 h przed t_b | K_build |
| V1, V2 | side-out ligi, kontekst z terminarza as-of t_b | K_build |

### 4.3 Audyt S6 (zrobiony przed zamrożeniem, bez wyników)

Skrypty `data/measure_meta_2026-12-14/scripts/s6_missing_audit.py` i `s6_carryover.py`, wyjścia `s6_missing_audit.json`,
`s6_carryover_exam_window.json`. Czytane wyłącznie listy graczy (id, typ, kod powodu), kadry meczowe, `teamId` i czasy;
nigdy wyniki ani statystyki. Przedziały w nawiasach = Wilson 95% (jednostka: wpis, bez korekty na skupienie w meczach).

**Porównanie:** post-meczowa `missingPlayers` (typ `missing`) w kopii 12-09 vs ostatnia migawka przedmeczowa
`runs/sofa/*/lineups_prematch.json` (pole `missing`, strony z `missing_listed`), 2026-10-23..12-08.

- **Piłka:** 305 meczów, 610 stron, 1 481 wpisów `missing` po meczu; wyprzedzenie migawki p10 / p50 / p90 = 0,63 / 3,91 /
  8,52 h; kopia post-meczowa pobrana 0,35-0,66 d po starcie (p10-p90). Dodanych po migawce (nieobecnych w migawce w
  ogóle): **64 / 1 481 = 4,3% [3,4; 5,5]**; z awansem `doubtful` -> `missing` 4,9%; odwrotnie, `missing` z migawki
  nieobecnych w kopii: 5,4%.
  Wg wyprzedzenia migawki: 0-1 h 2,2% (5/232), 1-3 h 1,8% (7/384), 3-6 h 3,7% (16/432), **6-12 h 7,5% (31/413) [5,3;
  10,5]**, >= 12 h 25% (5/20). Udział rośnie z wyprzedzeniem; t_b (00:00Z) leży wcześniej niż każda migawka (żadna nie
  została zrobiona przed 00:00Z dnia meczu).
  Podzbiór K_persist_dziś (wpis `missing` dziś i brak w kadrze poprzedniego meczu drużyny; 550 stron): **26 / 1 112 =
  2,3% [1,6; 3,4]**; 6-12 h 3,8% (12/318) [2,2; 6,5]. Reszta (gracz był w kadrze poprzedniego meczu): 12,4% (31/250); 6-12 h
  20,8% (16/77).
  Dostępność listy przed meczem: endpoint `/lineups` (jedyne źródło `missingPlayers` przed meczem) opublikowany w 0-1 h
  59% migawek (110/188), 1-3 h 28% (97/353), 3-6 h 34% (105/307), 6-12 h 44% (96/219), >= 12 h 3/14.
- **Koszykówka:** 134 migawki (71 NBA), **wszystkie `NOT_PUBLISHED`**; wyprzedzenie NBA min 1,24 h, p50 8,8 h. Lista
  nieobecnych z Sofascore nie była dostępna przed meczem w żadnej migawce >= 1,24 h przed startem - porównanie niemożliwe.
- **Hokej:** 276 migawek (104 NHL): 274 `NOT_PUBLISHED`, 1 `OK` (0,44 h przed startem, bez kopii do porównania), 1 błąd
  mostka. Porównanie niemożliwe.
- **Przeniesienie z poprzedniego meczu** (próbka okna egzaminu 2026-08-01..12-08, `event_id % 13 = 0`, 713 meczów, 583
  strony z listą w obu meczach): K_persist (z rekordu poprzedniego meczu, niżej) pokrywa **83,1% [80,7; 85,2]** wpisów
  K_persist_dziś (882/1 062); 17,0% wpisów K_persist było jednak w dzisiejszej kadrze (powrót gracza; 224/1 317). Kopie
  post-meczowe w tym oknie pobrano z opóźnieniem p50 3,5 d, p90 35 d, 34% > 7 d (backfill) - audyt migawek obejmuje tylko
  kopie pobrane < 1 d po meczu i niczego nie mówi o kopiach późnych.

**Wnioski zapisane jako reguła:**
- Pełna lista `missingPlayers` meczu badanego **nie zdaje S6** (piłka 7,5% > 5% w warstwie >= 6 h; koszykówka i hokej -
  lista niedostępna przed meczem). K_persist_dziś zdaje próg (3,8%), ale czyta listę meczu badanego, opublikowaną przed
  meczem tylko w części przypadków i nigdy nie sprawdzoną w t_b - to poziom K_kickoff, tylko opisowo.
- **K_persist (pierwotne dla F1-F7 i B1, B2):** gracz uznany za nieobecnego w meczu badanym, gdy w **poprzednim** meczu
  drużyny (start <= t_b - 3 h) nie był w kadrze meczowej **i** był tam wpisany w `missingPlayers` z typem `missing`.
  Nic z listy meczu badanego. Strona, której poprzedni mecz nie ma klucza `missingPlayers` = K tylko z historii, flaga
  `k_absence_source=none` (warstwa P5). `doubtful` nie wchodzi do K pierwotnego.
- Ryzyko resztkowe nazwane: lista poprzedniego meczu jest kopią pobraną po nim (często po meczu badanym). Warstwa P5
  "opóźnienie pobrania kopii poprzedniego meczu (<= 2 d / > 2 d)".

## 5. Populacja i wykluczenia

- Towarzyskie poza (`bet.sofa.comparability.is_friendly_event`), przyznane przy stole poza (`is_awarded_event`;
  taśma z `--awarded-excluded`), rezerwy / młodzież oznaczone (`mark_second_squads`) - drugi skład pod id pierwszego nie
  buduje "zwykłego XI". Reprezentacje: warstwa, poza dopasowaniem (jak 11-09). Kobiety: osobna warstwa P5.
- Piłka: mecze po dogrywce (status 110/120) - profile graczy normowane na 90 minut, a mecz z dogrywką w próbce strony
  oznaczony (taśma 12-04 czyta ALL dla dogrywek, model-state (e)); wrażliwość bez takich wierszy raportowana.
- Piłka, rodziny składów: strona wchodzi tylko gdy spełnia filtr profili (sekcja 18a); odsetek odrzuconych raportowany.
- Statystyki graczy: zero uzupełniane tylko tam, gdzie suma drużyny się domyka (`players.squad_statistics`); inaczej
  luka. Odbiory: tylko mecze z pełnym zapisem (`metrics.zero_pair_not_recorded` klauzula d). `statisticalVersion` = warstwa.
- Hokej: przedsezon NHL i towarzyskie poza (także z historii bramkarza). Remis / dogrywka: cele = gole regulaminowe
  (`hk_reg_for`); save% bramkarza z całego meczu (cecha jakości, nie cel).
- Koszykówka: NCAA (oba parasole) **poza** (D-M15: 10 graczy na stronę, 35% "nieobecnego lidera" - podejrzenie wadliwego
  boksu, niesprawdzone).
- Tenis: single; walkower poza; krecz = wiersz poza punktacją (jak SETTLE), odsetek kreczów raportowany.
- CS2: serie `NOT_ON_SOFASCORE`, walkowery poza; rozbicia / scalenia id graczy (skoki rotacji) sprawdzane w rozwoju.
- Siatkówka: `isAwarded` poza; złoty set wg P13; best-of-3 = warstwa.
- Każdy wniosek dotyczy tylko populacji pokrytej (sekcja 1).

## 6. Bazy, ramię R, identyczny rozrzut w obu ramionach

| sport | baza | uwagi |
|---|---|---|
| piłka liczniki stron (12 rodzin) | `marginal.pkl` = taśma `calibrate_from_cache` na `live_centre` (`calibrate_from_cache.py:1432`) z flagami z `collect_meta.json`, zdeduplikowana (sekcja 2) | brak sum, goli, obron, odbiorów, 2H strzałów: nowa taśma (Q2, sekcja 14) z **tymi samymi flagami** i rozszerzonym `--markets`, na kopii bazy; `EXTRA_TIME_SAMPLES` (12-08) nie jest odtwarzane - wrażliwość bez meczów z dogrywką w próbce |
| piłka propsy | `calibrate_from_cache --players` (`player_targets`:2882, `build_player_rows`:2956), model udziału, stretch gracza, `PLAYER_CENTRE_SHRINK` | propsy warunkowe na starcie (Superbet zwraca nie-starterów) |
| hokej / koszykówka drużyny | `sport_confidence.walk_forward_rows` (`:1142`) z dzisiejszymi flagami; zapisane oczekiwania stron `ScoreModel.expected` (`score_model.py:915`) | hokej: Poisson gole regulaminowe strony; kosz: normalny wynik strony z SD modelu, ta sama SD w obu ramionach |
| koszykówka propsy NBA | `fit_player_model.History` (`:110`) / `replay_game` (`:364`) z NBA form | skrypt `replay2.py` z 12-04 nie istnieje - ramię formy odbudowane w Q6 |
| tenis | `tennis_rating.AsOfRating` (`:1197`), sąsiedzi `MatchForecast`, model punktowy `tennis_point_model.walk_forward` (`:943`) | mniej symulacji lub odczyt analityczny - identycznie we wszystkich ramionach |
| CS2 | `sport_confidence.cs2_walk_forward_rows` (`:1453`), `cs2_engine` (Elo map + Elo graczy ostatniego składu), `SERIES_KAPPA` | sekundy, mała pamięć |
| siatkówka | `volleyball_point_model.walk_forward` (`:189`) / `vb_point_pricer.Walker`; `score_model` dla rynków poza modelem punktowym | `--workers 2` |

**Ramię R (bazowe przekalibrowane) - kontrola obowiązkowa w każdej rodzinie.**
- Postać: liczniki i punkty `log c_R = a + b · log c`; binarne `logit p_R = a + b · logit p`; hokej / koszykówka na
  oczekiwaniu strony `E_R = exp(a) · E^b`; prawdopodobieństwa linii (T1, T2, T3, V1, linie stałe z bazy)
  `logit p_R(linia) = a + b · logit p(linia)`; rozrzut (V2, C2) `log s_R = a + log s`.
- a, b dopasowane tą samą procedurą co kandydat: walk-forward po miesiącach w rozwoju, zamrożone z całego rozwoju na
  egzamin, ściągnięte ku (0, 1) z tau skali rodziny (D-M11), osobno per rodzina x rynek (x sport). **Wyłącznie z wierszy
  rozwoju** - nigdy z egzaminu (asymetria zanieczyszczenia nie może się odwrócić).
- Kandydat = R + beta · x, dopasowane łącznie (a', b', beta). Rodziny zmieniające wybór sąsiadów (T2, T3): "R + cecha" =
  ta sama rekalibracja dopasowana na prognozach kandydata.
- **Metryka pierwotna każdej rodziny: Delta_f = S(R + cecha) - S(R).** Wszystkie bramki i kryteria (S0, S1, S4, P1-P7)
  liczone wobec R. S(R) - S(baza) raportowane osobno (wynik rekalibracji, nie zaliczenie). Placebo idzie przez R + placebo.

**Sumy (jedna droga dla obu ramion).** Suma kandydata = środek produkcyjny sumy (po R sumy) x (c'_h + c'_a) / (c_R,h +
c_R,a), gdzie c' to strony R + cecha. Przy x = 0 suma kandydata = suma R co do 1e-12 (test). Nigdy suma stron zamiast
produkcyjnego środka sumy w jednym ramieniu.

**Zgodność taśm.** Q2 taśmuje także 12 rodzin `marginal.pkl`; próba 5 dni (2026-03-02..06) przed pełnym przebiegiem:
środki zgodne z `marginal.pkl` do 1e-9 na wspólnych (zdeduplikowanych) wierszach - porównanie samych środków, bez y.
Niezgodność = baza wszystkich rodzin piłki z Q2 (wszystkie ramiona). `code_sha` obu taśm zapisany w raporcie.

Parametry modeli dopasowane na historii obejmującej okresy egzaminu (gamma stanu gry, stretche, sędzia, rozrzut, model
punktowy tenisa, siatkówki, NBA form, kappa CS2): **identyczne we wszystkich ramionach = zaakceptowane symetryczne
zanieczyszczenie** (jak 11-09 D10), nazwane w raporcie. Stałe **kandydata** i ramienia R - nigdy z egzaminu (sekcja 18a).

## 7. Postać kandydata, as-of, estymacja, iteracje

- **Postać:** liczniki i punkty `c' = c_R · exp(beta · x)` na **końcowym** środku R (po każdym zainstalowanym terminie);
  sumy wg sekcji 6; połowy przez swój wiersz strony; binarne `logit p' = logit p_R + beta · x`; rodziny rozrzutu (V2, C2)
  `log s' = log s_R + beta · x`. C1: `logit p' = logit p_R - beta1 · chg_any · logit p_R + beta2 · (chg_T2 - chg_T1)`
  (logistyczna z offsetem i składnikiem chg · logit p_R). T2 / T3: jedyny parametr = waga w metryce sąsiadów / minimalna
  komórka z siatki (sekcja 18a), wybór walk-forward. Nigdy dwie drogi na jednym wierszu.
- **As-of (sekcja 4.2):** agregaty ligi / turnieju / puli - stan w t_b, mecze o starcie <= t_b - 3 h (tenis, CS2:
  t_b - 4 h); cechy drużyny / gracza - te same mecze; fakty terminarza (start poprzedniego meczu, b2b, poziom, etap,
  format, hala) - z listingów, znane przed t_b. Nigdy badany mecz, nigdy mecz o starcie >= start badanego. Każda stała
  kandydata (priory, wagi, SD standaryzacji, przeliczniki, cele ściągnięcia) z wierszy rozwoju albo as-of - lista w 18a.
- **Odchylenia, nie poziomy:** indeksy XI `x = log(I_dziś / mean I_próbki)` (baza już zawiera przeciętny skład); cechy
  nieobecności i odpoczynku jako odchylenie od średniej drużyny as-of z okna, które zbudowało bazę: B1, B2, H3 `x =
  share_dziś - mean(share, ostatnie 15 meczów drużyny)`; C1 `n_new - mean(n_new, ostatnie 10 serii)`; H2, B3 b2b i
  godziny względem średniej drużyny-sezonu as-of. Standaryzacja SD z rozwoju (zamrożona).
- **Estymacja:** pseudo-wiarygodność Poissona z offsetem log c_R (liczniki, punkty), logistyczna z offsetem (binarne),
  Newton; SE klastrowe po drużynie. Ściągnięcie `beta_shr = beta · tau² / (tau² + SE²)`; tau: liczniki 0,05; punkty kosza
  i siatkówki 0,02; logit binarny 0,10 (także C1 beta1, beta2); logit punktu serwisowego tenisa 0,05; rozrzut 0,05 (D-M11).
- **Rozwój:** walk-forward po miesiącach (współczynniki z wierszy ściśle wcześniejszych), rozruch = pierwsze 2 miesiące
  rozwoju nieoceniane. **Egzamin:** współczynniki zamrożone z całego rozwoju (ściągnięte), niedopasowywane ponownie.
- **Jednostki:** Delta_f = średnia **po meczach** egzaminu z [S_kand - S_R], S = suma po wierszach rodziny w meczu. Każdy
  próg w nats / wiersz (g_U, P3, P5) porównywany z Delta_f / r_f, r_f = średnia liczba wierszy rodziny na mecz z
  `counts.json` (bez wyników). P5 per rynek - Delta rynku / r_rynku.
- **Kubeł ekspozycji (P2, S5, D-M13):** rodzina jednocechowa - |x| >= 70. percentyl |x| w rozwoju (30% wierszy);
  wielocechowa - górne 30% |eta| z rozwoju, eta = łączny zamrożony predyktor beta · x; albo wskaźnik naturalny wymieniony z
  nazwy przy rodzinie (18a). Jeden zamrożony kubeł na rodzinę.

**Iteracje (tylko rozwój) - zamrożony proces.**
- "Przebieg rozwoju" = jedno policzenie S0-S6 / Delta rodziny na rozwoju; **najwyżej 3 przebiegi na rodzinę**, każdy w
  `looks.jsonl`. Typowo: 1 = U (It1; dla U = K od razu K), 2 = po poprawkach z It2 (tylko gdy It2 znalazł defekt),
  3 = K (It3) albo końcowy przebieg K. Czwarty przebieg jest zakazany; defekt znaleziony po trzecim = rodzina
  `NOT_SUBMITTED` z nazwanym defektem.
- It2 = przegląd adwersarialny świeżego agenta dostającego kod, nie wnioski (przeciek, podwójne liczenie z `player_share` /
  sędzią / stanem gry / tabelą / terminarzem / torem A, selekcja pokrycia, księgowość Holma, wierność taśmy na 200 losowych
  zdarzeniach vs `05_sheet.json`, zgodność taśm z sekcji 6).
- **Między przebiegami wolno zmienić wyłącznie:** (a) poprawkę poprawności - przeciek, błąd kodu, błąd złączenia - każda z
  testem i wpisem w `looks.jsonl` (różnica, powód); (b) wybór z siatek zapisanych w sekcji 18a - dokonywany wewnątrz
  przebiegu walk-forward (miesiąc m wybiera z wierszy < m; egzamin dostaje wybór z całego rozwoju). **Wszystko inne jest
  zamrożone od `spec_sha`.** Każde inne odstępstwo = poprawka do prerejestracji (G6) z datą i powodem, zacommitowana przed
  `freeze_sha`; poprawka po spojrzeniu na wyniki rozwoju rodziny może regułę tylko zaostrzyć (mniej wierszy, węższy zakres
  propozycji), poluzowanie = rodzina opisowa (poza Holmem, p = 1).
- Ostatnia iteracja = zapis `frozen_<rodzina>.json` (md5) albo `NOT_SUBMITTED` z powodem; potem globalne `freeze_sha`
  (sekcja 15, G1b).

## 8. Rodziny (25 zarejestrowanych)

Każda rodzina: rynki (dokładne klucze), cecha as-of, U / K, źródło i pokrycie, baza, kandydat, metryka, placebo (+ kontrola
bez mechanizmu), okresy, n egzaminu / MDE (sekcja 9), kierunek, prior, co zamyka. Metryka pierwotna = Delta_f wobec R
(sekcje 6-7). Wiersze łączone (`both_over_*`, `most_*`, `handicap_*`) na poprawionych środkach brzegowych - tylko raport.
Kontrola bez mechanizmu jest rejestrowana tylko tam, gdzie nie ma drogi przyczynowej; inaczej "n/d" (jak tenis w 11-09).
Placebo - zasady wspólne w sekcji 11 (losowania wyłącznie z meczów ściśle wcześniejszych).

### 8.1 Piłka (F1-F10)

**F1 - indeks dośrodkowań XI -> rożne (przykład nagłówkowy operatora)**
- Rynki: `corners_for`, `corners_1h_for`, `corners_2h_for`, `corners_total`, `corners_1h_total`, `corners_2h_total`.
- Cecha: stawka gracza = ściągnięte `totalCross` na 90 min z jego wcześniejszych startów (zero tylko przy domkniętej sumie:
  99,7% TOP / 96,6% REST), ściągnięcie do priora pozycja x liga (18a), m = 8 startów; I = suma po 11 starterach; x = log(I /
  mean I próbki). Własny XI (bez rywala).
- U: faktyczny XI. K: K-XI (K_build). Źródło: `lineups_json` + `missingPlayers` poprzedniego meczu (kopia). Pokrycie:
  ~19,1 tys. meczów ze składem (TOP 2026 100%, REST 17,6%).
- Baza: `marginal.pkl` (strony), Q2 (sumy, 2H). Metryka: NB log loss, alfa z `config/sofa_count_dispersion.json`
  (rynek x rozgrywki), ta sama we wszystkich ramionach.
- Placebo: XI z wcześniejszego meczu tej samej drużyny (sekcja 11), 200 losowań w rozwoju, 20 na egzaminie. Kontrola bez
  mechanizmu: ta sama cecha na `fouls_for`.
- Okresy: rozwój 2025-12..2026-07, egzamin 2026-08-01..12-08. **Najwyższy status `PASS_EXAM_SEEN`** (stage E oglądało
  korelację indeksu dośrodkowań z rożnymi na wierszach egzaminu) - z tego badania F1 może dać tylko test wprzód.
- Kierunek: beta > 0. Prior: **prawdopodobnie zero** (surowa korelacja +0,010 [-0,001; +0,020], elastyczność ~0,03).
- Zamyka: U w rozwoju nie przechodzi g_U = 4,2e-4 -> rodzina zamknięta jako zerowa dla rożnych (raport, bez K).

**F2 - obciążenie kartkowe XI -> kartki**
- Rynki: `cards_points_for`, `cards_points_total`, `cards_points_1h_for`, `cards_points_1h_total`,
  `cards_points_2h_for`, `cards_points_2h_total` (połowy = udział połowy ligi x środek strony, dziedziczą poprawkę).
- Cecha: stawka gracza = ściągnięte (żółte + 2 x czerwone) na start z `incidents_json` (kartki z graczem, bez kartek
  ławki - `metrics.drop_bench_cards`), m = 8; indeks XI jako odchylenie. W K zawieszeni wypadają z K-XI tylko przez
  K_persist (lista poprzedniego meczu). Opisowo: zawieszenie wyprowadzone z czerwonej kartki w poprzednim meczu
  (`incidents_json`, as-of), wskaźnik "zawieszony kolekcjoner kartek", indeks `wasFouled` rywala, wariant K_persist_dziś
  (K_kickoff).
- U: faktyczny XI. K: K-XI (K_build). Pokrycie: składy jw.; `missingPlayers` 97% stron TOP / 61% REST (inwentarz,
  niesprawdzone).
- Baza: `marginal.pkl` (`cards_points_for`), Q2 (suma, połowy). Metryka: NB log loss.
- Placebo: XI z wcześniejszego meczu drużyny + nieobecni K_persist zastąpieni losowymi regularnymi starterami tej samej
  drużyny z wcześniejszych meczów, w równej liczbie. Kontrola bez mechanizmu: `offsides_for`.
- Okresy: rozwój 2025-12..2026-07; **spalone 2026-08-01..10-22**; **egzamin 2026-10-23..12-08** (10-23 oglądało kartki z
  realnym XI na hold-oucie 2026-05-01..10-22). Kierunek: beta > 0 (kartkowicze w XI -> więcej kartek).
- Prior: **najlepszy w piłce**, mały realny zysk możliwy (-0,001..-0,003 nat; 10-23 -0,0036 wobec zabawkowej bazy, bez
  sędziego). Moc na skróconym oknie: 0,15 n_wym (sekcja 9) - spodziewana ścieżka S5 -> test wprzód.
- Zamyka: U poniżej g_U = 2,7e-4 albo górna granica >= 0 -> zysk 10-23 był artefaktem słabej bazy; raport.

**F3 - redystrybucja po nieobecnych -> propsy graczy**
- Rynki: `player_shots_for`, `player_shots_on_target_for`, `player_fouls_for`, `player_tackles_for`.
- Cecha: dla startera i: x = log(S_typ / S_dziś), S = suma udziałów (w metryce rynku) graczy XI, S_typ = średnia z XI
  próbki; nieobecny kolega o dużym udziale -> x > 0 -> udział i rośnie. Starter spoza K-XI: S_dziś liczone z K-XI bez
  zmian, x jak dla pozostałych, flaga `k_xi_miss=1` (warstwa P5). Opisowo: flaga "nieobecny lider strzałów / fauli /
  odbiorów".
- U: faktyczny XI (także legalny ~60 min przed startem - poziom "L", poza tym badaniem: wymaga przebudowy w porze
  składów, pytanie do operatora). K: K-XI (K_build).
- Baza: taśma graczy Q3 (udział m 40/40/80, stretch gracza, ściągnięcie środka odbiorów). Metryka: NB log loss wiersza
  gracza (rozrzut zainstalowany dla propsów, ten sam we wszystkich ramionach).
- Placebo: zbiór nieobecnych z wcześniejszego meczu tej samej drużyny (ta sama liczba). Kontrola bez mechanizmu: n/d
  (nieobecni rywala zmieniają obronę i tempo - droga przyczynowa istnieje).
- Okresy: jak F2 (**spalone 2026-08-01..10-22, egzamin 2026-10-23..12-08**; L2 do 10-22). Kierunek: beta > 0,
  teoretycznie <= 1 (pełna redystrybucja).
- Prior: **prawdopodobny zysk** (surowo x1,049 [1,041; 1,057] gdy lider nieobecny); g_U = 1,1e-4.
- Zamyka: U <= -g_U z górną < 0 nie osiągnięte -> udział nie potrzebuje terminu nieobecności.

**F4 - indeks odbiorów XI -> odbiory**
- Rynki: `tackles_for`, `tackles_total` (`player_tackles_for` w F3).
- Cecha: ściągnięte `totalTackle` na 90 (tylko mecze z pełnym zapisem, `wonTacklePercent` obecny), m = 8 - odchylenie XI.
- U / K jak F1. Baza: Q2 (próbka + prior; brak ratingu). Metryka: NB log loss.
- Placebo: XI z wcześniejszego meczu drużyny. Kontrola bez mechanizmu: `offsides_for` (nie `corners_for` - defensywny
  XI może wiązać się z mniejszą liczbą rożnych).
- Kierunek: beta > 0. Prior: najsilniejsza surowa korelacja (+0,071; stage E), **mały zysk możliwy**; mało wierszy w druku.
  **Najwyższy status `PASS_EXAM_SEEN`** (stage E).
- Zamyka: U poniżej g_U = 5e-4 -> zero.

**F5 - indeks strzałów XI -> strzały / celne**
- Rynki: `shots_for`, `shots_1h_for`, `shots_on_target_for`, `shots_on_target_1h_for`, `shots_total`,
  `shots_on_target_total`.
- Cecha: ściągnięte `totalShots` (strzały) i `onTargetScoringAttempt` (celne) na 90, m = 8 - odchylenie XI, każda do swojego
  rynku. Opisowo `miss_att` z 10-23 jako kontrola; opisowo `goals_for` (poza Holmem, sekcja 17).
- U / K jak F1. Baza: `marginal.pkl`, Q2 (sumy). Metryka: NB log loss.
- Placebo: XI z wcześniejszego meczu drużyny. Kontrola bez mechanizmu: `fouls_for`.
- Kierunek: beta > 0. Prior: **raczej zero** (elastyczność ~0,14 -> ruchy środka 1-3%). Rodzeństwo do łączenia (S5): F7.
  **Najwyższy status `PASS_EXAM_SEEN`** (stage E).
- Zamyka: U poniżej g_U = 5e-4 -> zero.

**F6 - indeks obron bramkarza -> obrony**
- Rynki: `saves_for`, `saves_total`.
- Cecha: x = log(sv_bramkarz / sv_mix), sv = ściągnięte obrony / celne przyjęte (K = 60 celnych), sv_mix = średnia
  ważona startami bramkarzy drużyny z jej próbki; opisowo flaga "bramkarz rezerwowy"; opisowo `goals_for` rywala (poza
  Holmem, sekcja 17).
- U: faktyczny bramkarz. K: bramkarz K-XI (K_build). Baza: Q2 (próbka + prior). Metryka: NB log loss.
- Placebo: bramkarz z wcześniejszego meczu drużyny. Kontrola bez mechanizmu: `corners_for`.
- Kierunek: beta > 0. Prior: **zero dla liczby obron** (bramkarz przesuwa sv o kilka pp -> ~0,1 obrony).
- Zamyka: U poniżej g_U = 3,4e-4 -> zero.

**F7 - indeks spalonych XI -> spalone**
- Rynki: `offsides_for`, `offsides_1h_for`, `offsides_total`.
- Cecha: ściągnięte `totalOffside` na 90, m = 8 - odchylenie XI. **Bez członu rywala** - linia obrony rywala jest
  zarejestrowana w torze A (H-O, `frozen_params.json`), nie dublujemy.
- U / K jak F1. Baza: `marginal.pkl`, Q2. Metryka: NB log loss. Placebo: XI z wcześniejszego meczu. Kontrola:
  `cards_points_for`.
- Kierunek: beta > 0. Prior: **zero** (surowo -0,014, zły znak). Łączona z F5 przy braku mocy (S5, sekcja 10).
  **Najwyższy status `PASS_EXAM_SEEN`** (stage E).
- Zamyka: U poniżej g_U = 1,8e-4 -> zero.

**F8 - towarzyszące stawki stylu drużyny -> rożne / celne / gole**
- Rynki: `corners_for`, `corners_1h_for`, `corners_2h_for` (dośrodkowania), `shots_on_target_for` (dotknięcia w polu,
  xG), `goals_for` (xG).
- Cecha (bez składów): as-of stawki drużyny z `/statistics` (`accurateCross` total, `touchesInOppBox`, `expectedGoals`,
  `ballPossession`) w tym samym oknie co próbka rodziny; estymator ilorazowy: środek implikowany = stawka towarzysząca x
  ligowy przelicznik as-of (18a); x = log(implikowany / próbkowy).
- U = K (K_build). Pokrycie: 60-93% z ~129 tys. meczów ze statystykami.
- Baza: `marginal.pkl`, Q2 (gole). Metryka: NB log loss. Placebo: stawki losowej innej drużyny tych samych
  rozgrywek-sezonu z meczów wcześniejszych. Kontrola: `fouls_for`.
- **Tor A:** egzamin F8 (do 12-08) nie dotyka wierszy toru A (od 12-10), ale hold-out toru A (po 2026-08-06) pokazał na
  tych samych wierszach nachylenie kalibracji 0,69-0,85 - mechanizm, w który celuje F8. Ramię R (sekcja 6) odbiera F8
  samą rekalibrację; mimo to **najwyższy status `PASS_EXAM_SEEN`**. Raport podaje też wynik z zamrożonym ściągnięciem toru A
  we wszystkich ramionach (wrażliwość, nie bramka).
- Kierunek: beta > 0 na odchyleniu stawki towarzyszącej. Prior: **mały zysk możliwy** na krótkich rodzinach (połowy
  rożnych, celne).
- Zamyka: g_U = 4,2e-4 (rożne) nieosiągnięte -> zero.

**F9 - dopasowanie stylów -> rożne / strzały**
- Rynki: `corners_for`, `corners_1h_for`, `shots_for`.
- Cecha: x1 = z(własne posiadanie as-of) x z(posiadanie oddawane przez rywala rywalom, as-of); x2 = z(własne
  dośrodkowania) x z(wybicia + wygrane powietrzne rywala); okna i z-score w 18a. Bez członu obrony Mahera (już w ratingu i
  torze A).
- U = K (K_build). Baza: `marginal.pkl`. Metryka: NB log loss. Placebo: profil losowego innego rywala z tych samych
  rozgrywek-sezonu, z meczów wcześniejszych. Kontrola bez mechanizmu: n/d (drużyna posiadania wobec niskiego bloku ma
  mniej spalonych - droga przyczynowa).
- Kierunek: beta1 > 0 (posiadanie vs niski blok -> więcej rożnych); beta2 bez kierunku (wymaga S1 i S2). Kubeł: górne 30%
  |eta|.
- Prior: **mały / prawdopodobnie zero** (10-29 nieodporne; tor A H1b pokazał już nadmiar efektu obrony rywala).
- Zamyka: g_U = 4,2e-4 nieosiągnięte -> zero; ślad `style.matchup` w dossier zostaje wyświetlaniem.

**F10 - reszta H2H pary na produkcyjnym środku -> gole / strzały / kartki / rożne**
- Rynki: `goals_for` (pierwotny dla S5), `shots_for`, `cards_points_for`, `corners_for`.
- Cecha: projekt 10-13 (`PairMemory`): r_sr = średnia reszta log(y/c) pary z k <= 5 ostatnich spotkań w 1095 d,
  zorientowana na stronę; `c' = c_R · exp(w(k) · r_sr)`, w(k) = k / (k + K), K z siatki 10-13 (18a) wybierane
  walk-forward. **Reszty wcześniejszych spotkań wyłącznie z taśmy produkcyjnej** (spotkania od 2025-12-01; okno faktycznie
  <= ~12 mies.) - D-M5; wrażliwość: pamięć z przybliżenia `centre_replay.walk` dla starszych spotkań (opisowo).
- U = K (K_build). Baza: `marginal.pkl` + Q2 (gole). Metryka: NB log loss na wierszach z k >= 1.
- **Placebo (zarejestrowane teraz, 10-13 go nie miało):** reszty tych samych stron z ich k ostatnich meczów przeciw INNYM
  rywalom (`placebo_value`) - para vs zwłoka ratingu. Kontrola: wiersze z najbliższym spotkaniem < 30 dni osobno.
- Okresy: rozwój 2025-12..2026-07; **spalone 2026-08-01..10-12; egzamin 2026-10-13..12-08**. Kierunek: K < inf (beta > 0).
- Prior: **prawdopodobnie przetrwa częściowo** (`goals_for` najbardziej). Moc: gole 0,31, rożne 0,86 n_wym (sekcja 9;
  wcześniejsze ~70 tys. / ~29 tys. były błędem liczenia).
- Zamyka: K = inf w każdym miesiącu rozwoju albo górna >= 0 -> H2H pary wchłonięte przez produkcyjny środek; kandydat
  10-13 zamknięty.

### 8.2 Hokej (H1-H3)

Rynki wspólne (rodziny SHADOW, czas regulaminowy): `team_total` (658/652), `total` (623), `handicap` (604),
`period_total` (649), `period_team_total` (674/638), `period_handicap` (678). Metryka pierwotna: log score Poissona goli
regulaminowych strony (`hk_reg_for`) przy oczekiwaniu R; wtórnie log loss linii przy liniach stałych z bazy (środek
+- z x SD, schemat 12-04) i na liniach Superbetu w erze SHADOW (raport).

**H1 - jakość bramkarza startowego**
- Cecha: x = log((1 - sv_start) / (1 - sv_mix)) na oczekiwanych golach **rywala**; sv = (obrony + K · sv_ligi) /
  (strzały + K), K = 2000 strzałów (stałe; 1000 / 3000 opisowo); sv_ligi = liga-sezon as-of t_b; sv_mix = średnia ważona
  TOI bramkarzy drużyny z 10 ostatnich meczów as-of. Opisowo save% w równowadze sił (NHL).
- U: faktyczny starter (max TOI; NHL); Europa: bramkarz z `saves`, strony z dwoma bramkarzami wypadają (D-M16).
  K (**K_kickoff**): bramkarz nazwany w rynku obron Superbetu (230026), ostatni snapshot z ts <= planowany start - 10 min,
  tylko NHL; bramkarz bez dopasowania nazwy = brak K (nie "nieobecny").
- Pokrycie: NHL 3 322 meczów z boksami od 2024-10-04; Europa ~5 tys. (U).
- Baza: `walk_forward_rows` / `ScoreModel.expected`. Placebo: jakość startera z wcześniejszego meczu tej samej
  drużyny-sezonu (200); kontrola opóźniona: starter z poprzedniego meczu drużyny (bez nowej informacji). Kontrola bez
  mechanizmu: własne gole.
- Kierunek: beta > 0 (teoretycznie 1). Pusta bramka: termin nie dotyka stałych 6 na 5 (`hk_late_*`).
- **Egzamin historyczny: brak** (D-M6) - K istnieje tylko od 2026-09-29, ~450 meczów do 12-08 = 0,07 wymaganej
  liczności. Ścieżka: U w rozwoju -> sprawdzenie proxy K bez wyników (nazwany = faktyczny) na 2026-10-01..12-08 ->
  propozycja testu wprzód z zamrożonym beta U (rejestr, `data_window.from` > rejestracja) - osobna decyzja operatora.
  W Holmie tego badania wchodzi z p = 1.
- Prior: **prawdopodobny zysk** (SD prawdziwego sv ~0,006 ≈ 0,17 gola; starter != modalny w ~41% meczów).
- Zamyka: U bez zysku -> zamknięte; B8 (save% drużyny) pozostaje odrzucone.

**H2 - odpoczynek / back-to-back**
- Cecha: godziny od poprzedniego zakończonego meczu strony (każde rozgrywki, listingi), b2b = < 36 h, liczba "3 w 4 dni",
  różnica odpoczynku; own i opp osobno; każda jako odchylenie od średniej drużyny-sezonu as-of. Interakcja b2b x niemodalny
  bramkarz - tylko opisowo (U).
- U = K (K_build). Pokrycie: wszystkie ligi (~116 tys. meczów; b2b NHL 14,1%, AHL 34,4%).
- Placebo: cecha z wcześniejszego meczu tej samej drużyny-sezonu (200) + opóźniona ekspozycja rest_{t-1} (|beta| <
  0,5 |beta_t|). Kontrola bez mechanizmu: n/d. Kubeł: wskaźnik naturalny b2b własny.
- Kierunek: own b2b -> własne gole w dół, gole rywala w górę. Prior: **mały efekt możliwy**, moc ~0,87 (szac.).
- Zamyka: S1-S5 niezdane -> `b2b_delta` zostaje 0 w hokeju.

**H3 - nieobecności zawodników z pola**
- Cecha: udział TOI (NHL) / punktów (Europa, brak TOI) nieobecnych regularnych (>= 5 z 10 ostatnich meczów) na własnych
  golach, jako odchylenie od średniej z 15 ostatnich meczów drużyny. U: faktyczny boks. K (K_build): nieobecny w poprzednim
  meczu drużyny (start <= t_b - 3 h) i nie grał od tamtej pory (trwałość; `missingPlayers` nie jest czytane - lista nie
  jest publikowana przed meczem, sekcja 4.3).
- Placebo: zbiór nieobecnych z wcześniejszego meczu drużyny-sezonu. Kontrola bez mechanizmu: n/d (nieobecni obrońcy i
  zawodnicy z pola podnoszą gole rywala).
- Kierunek: beta < 0. Prior: **mały / zero** (lider nieobecny w 3,2% stron).
- Zamyka: U poniżej g_U = 3,3e-4 -> zero.

### 8.3 Koszykówka (B1-B4)

Rynki wspólne: `team_total` (758/776), `total` (753), `handicap` (768); połowy / kwarty wtórnie przez ten sam środek.
Metryka pierwotna: log score normalny punktów strony (SD predykcyjna bazy, ta sama we wszystkich ramionach).

**B1 - nieobecności NBA ważone minutami i wpływem**
- Cecha: x_a = suma udziałów (punkty + asysty drużyny) nieobecnych z rotacji as-of (15 ostatnich meczów drużyny, >= 5
  występów) -> własny atak; x_d = suma udziałów minut nieobecnych -> punkty rywala (obrona); obie jako odchylenie od
  średniej z 15 ostatnich meczów drużyny. Warianty `usage` x TS% i +/- na 36 tylko opisowo.
- U: nieobecność w boksie. K (K_build): K_persist (sekcja 4.3) - nieobecny w boksie poprzedniego meczu drużyny (start <=
  t_b - 3 h) i wpisany tam `missing`. Lista meczu badanego nie jest czytana (71/71 migawek NBA `NOT_PUBLISHED`).
  Pokrycie: NBA 1 689 meczów z boksem (2025-10-22..), lista na 99,3% stron (inwentarz).
- Placebo: zbiór nieobecnych z wcześniejszego meczu drużyny-sezonu (równa liczba). Kontrola bez mechanizmu: n/d (x_d
  rywala działa na własny atak przez obronę - to mechanizm rodziny).
- Kierunek: beta_a < 0, beta_d > 0. Materialność c_mat = 1,5 pkt (c ≈ 0,0133; D-M2). Kubeł: górne 30% |eta|.
- Prior: **prawdopodobny zysk** (12-04: przeszacowanie `team_total` NBA; ramię R odbiera samą rekalibrację).
- Zamyka: U bez zysku -> brak terminu nieobecności w `score_model`.

**B2 - redystrybucja po nieobecnych kolegach -> propsy NBA**
- Rynki: `player_points`, `player_rebounds`, `player_assists`, `player_threes`, `player_pts_reb`, `player_pts_ast`,
  `player_reb_ast`, `player_pts_reb_ast`.
- Cecha: x1 = udział minut nieobecnych kolegów (ta sama grupa pozycji) -> E[sekundy]; x2 = udział `usage` nieobecnych
  (definicja w 18a) -> stawka; obie jako odchylenie od średniej z 15 ostatnich meczów drużyny. U / K jak B1.
- Baza: `fit_player_model.History` z NBA form. Metryka: NB log loss liczby (rozrzut modelu, ten sam).
- Placebo: nieobecni z wcześniejszego meczu drużyny. Kontrola bez mechanizmu: n/d (nieobecni rywala zmieniają obronę i
  tempo).
- Kierunek: beta1, beta2 > 0. Prior: **prawdopodobny zysk na prognozie**; g_U = 1e-4. Kubeł: górne 30% |eta|.
- Zamyka: U bez zysku -> model graczy bez terminu kolegów.

**B3 - back-to-back w sezonie**
- Cecha: b2b (< 36 h), "3 w 4", różnica odpoczynku, own / opp; jako odchylenie od średniej drużyny-sezonu as-of.
  Populacja: NBA + każda liga z udziałem b2b >= 5% w rozwoju (liczone bez wyników; Euroliga 0%).
- U = K (K_build). Placebo: cecha z wcześniejszego meczu drużyny-sezonu + rest_{t-1}. Kubeł: b2b własny.
- Okresy: rozwój do 2026-02-28; **spalone 2026-03-01..09-30** (H7 oglądało b2b drużyn 2026-03..09); **egzamin
  2026-10-01..12-08**.
- Kierunek: own b2b -> własne punkty w dół. Prior: **mały**; moc NBA na skróconym oknie 0,13 (112 stron b2b; sekcja 9) -
  spodziewana ścieżka S5 -> test wprzód.
- Zamyka: S1-S5 niezdane -> `b2b_delta` zostaje 0.

**B4 - niedopasowanie tempa**
- Rynki: `total`, `h1_total` (748), `quarter_total` (788).
- Cecha: tempo as-of = posiadania na 48 (Oliver z boksu graczy; okno w 18a); x1 = (tempo_A - liga)(tempo_B - liga), x2 =
  |tempo_A - tempo_B|; poprawka na reszcie ratingu, środek zostaje.
- U = K (K_build). Ligi z boksami. Placebo: tempo losowej innej drużyny ligi-sezonu z meczów wcześniejszych. Kubeł: górne
  30% |eta|.
- Kierunek: x1 beta > 0; x2 bez kierunku. Prior: **zero** (B7 / B7b gorsze; bateria 1/148).
- Zamyka: zero -> tempo zamknięte również jako interakcja.

### 8.4 Tenis (T1-T4)

**T1 - człon szybkości kortu (turniej + hala) w modelu punktowym**
- Rynki: `games_set1_total`, `games_set2_total`, `handicap_games_won_set1`, `handicap_games_won_set2` + 18 kluczy
  serwisu `{aces,double_faults,serve_points}{,_set1,_set2}_{for,total}`.
- Cecha: przekonanie turnieju na logicie punktu serwisowego (ten sam krok online co asy, **stan w t_b** - rundy tego
  samego dnia nie wchodzą; `SERVE_PARAMS.tournament_var` z siatki 18a) + bit `indoor` w komórce (`groundType` zawiera
  "indoor"; gołe "Hard" = własny poziom "nieznany").
- U = K (K_build). Pokrycie: statystyki serwisu od 2025 (ITF 56-75%, CH / TOUR 65-99%); hala ~10% meczów.
- Metryka: log loss linii przy liniach stałych z bazy (kwantyle bazy) dla gemów w secie i handicapów; NB log loss
  liczników serwisu.
- Placebo: przekonanie turnieju z losowego innego, wcześniejszego turnieju tej samej komórki (płeć, poziom, nawierzchnia);
  bit hali z losowego wcześniejszego meczu tej samej komórki (poziom, rodzina nawierzchni). Kubeł: górne 30% |eta|.
- Kierunek: hala / szybki turniej -> wyższe utrzymanie -> więcej gemów w secie. Prior: **najlepszy w tenisie**.
- Zamyka: zero -> `tournament_var` serwisu zostaje 0, hala bez komórki.

**T2 - kształt dominacji serwisu -> tie-breaki / sety / gemy**
- Rynki: `tiebreaks_total`, `sets_total`, `games_total`, `games_won_for`.
- Cecha: suma oczekiwanych utrzymań h_i + h_j z modelu punktowego as-of; sąsiedzi wybierani po (p, h_i + h_j) zamiast po
  samym p (wariant (b), pierwotny; waga w metryce z siatki 18a); rozkład symulowany modelu punktowego (a) opisowo.
- U = K (K_build). Metryka: binarny log loss `sets_total` (P(3 sety)); `tiebreaks_total` przy liniach 0,5 i 1,5;
  `games_total` / `games_won_for` log loss linii przy kwantylach bazy.
- Placebo: suma utrzymań z losowego wcześniejszego meczu z tego samego kubła p. Kierunek: więcej tie-breaków i gemów przy
  większej sumie. Prior: **mały zysk możliwy** (`tiebreaks_total` wciąż na starym estymatorze z 10 meczów).
- Zamyka: zero -> sąsiedzi tylko po p.

**T3 - nawierzchnia / hala w komórkach sąsiadów**
- Rynki: `sets_total`, `games_total`, `games_won_for` (`set_score` opisowo).
- Cecha: tabela sąsiadów cięta poziom x płeć x nawierzchnia (+ hala), spadek do dzisiejszej komórki jak
  `SCOPED_MIN_TABLE`; minimalna komórka z siatki 18a.
- U = K (K_build). Placebo: etykieta nawierzchni z losowego wcześniejszego meczu tej samej komórki (poziom, płeć).
  Kubeł: wskaźnik naturalny "mączka".
- Kierunek: mączka -> więcej trzysetówek przy tym samym p. Prior: **mały zysk możliwy** (audyt 10-13: +12,4 pp [+4,3;
  +21,7] na 130 meczach mączki z 4 dni października - podejrzenie). **Najwyższy status `PASS_EXAM_SEEN`** (ta sama
  hipoteza oglądana na wierszach egzaminu, sekcja 12); P6 dodatkowo w podoknie 2026-10-13..12-08.
- Nakładanie z T2 (te same klucze): każda oceniana osobno; jeśli obie zaliczą, propozycja mierzona łącznie.
- Zamyka: zero -> komórki bez nawierzchni.

**T4 - H2H pary na dzisiejszych estymatorach**
- Rynki: `games_won_for` (pierwotny, MSE centrum jak 10-13), `games_total` (opisowo).
- Cecha: projekt 10-13 (k <= 5, 1095 d, w = k / (k + K), K walk-forward z siatki 10-13) na resztach wobec dzisiejszych
  estymatorów (sąsiedzi z deciderem 12-05).
- Placebo (zarejestrowane): reszty tych samych graczy przeciw innym rywalom. Okresy: **spalone 2026-07-01..10-12; egzamin
  2026-10-13..12-08**.
- Prior: **na granicy**; 10-13 placebo odtworzyło 1/4 efektu. **Niedostateczna moc prawdopodobna** (~1,8 tys. meczów
  k >= 1, szac.).
- Zamyka: zero -> kandydat 10-13 zamknięty.

### 8.5 CS2 (C1-C2)

**C1 - ciągłość składu / świeżość zmiennika**
- Rynki: `map_winner`, `match_winner` (pierwotne); `maps_total`, `maps_handicap` opisowo.
- Cecha (K_build): piątka z ostatniej serii drużyny o starcie <= t_b - 4 h; n_new = gracze tej piątki nieobecni w k = 3
  wcześniejszych seriach (jako odchylenie od średniej z 10 ostatnich serii drużyny); flaga zmiennika (< 10 map dla
  drużyny); log(mapy razem ostatniej piątki); dni od ostatniej zmiany. Postać w sekcji 7. Wariant z serią tego samego dnia
  (K_kickoff) - opisowo.
- U (wyrocznia, tylko przesiew): różnica Elo graczy faktycznego składu serii vs ostatniego składu.
- Pokrycie: 12,8% stron-serii ze zmianą (inwentarz, niesprawdzone). Metryka: binarny log loss na mapę / serię.
- Placebo: flagi zmian z losowej wcześniejszej serii tej samej drużyny (200); daty zmian przesunięte o 2 serie wstecz.
  Kubeł: wskaźnik naturalny chg_any.
- Kierunek: beta1 > 0 (ściągnięcie ku 0,5), beta2 > 0 (przeciw drużynie ze zmianą). Prior: **mały zysk możliwy**.
  g_U = 2e-4.
- Zamyka: zero -> Elo graczy ostatniego składu wystarcza.

**C2 - jednostronność serii wg poziomu / etapu (+ obciążenie dnia)**
- Rynki: `maps_total`, `maps_handicap`, `exact_maps`.
- Cecha: poziom turnieju z nazwy (lista zamrożona: IEM, PGL, BLAST, ESL Pro League, Major = poziom 1; reszta = 2/3), etap
  (grupa / play-off z `cs2_series.tournament`), format (bo1/bo3/bo5), mapy rozegrane w 24 h przed t_b (serie o starcie <=
  t_b - 4 h). Postać: `log kappa' = log kappa_R + beta · x`.
- U = K (K_build). Placebo: etykiety poziomu z losowej wcześniejszej serii tego samego miesiąca. Kubeł: górne 30% |eta|.
- Kierunek: poziom 2/3 -> niższe kappa (więcej jednostronności). Prior: **mały**, moc ~0,27.
- Zamyka: zero -> `SERIES_KAPPA` globalne zostaje.

### 8.6 Siatkówka (V1-V2)

**V1 - side-out na ligę w modelu wymian**
- Rynki: `points_total` (230060), `set_points_total` (782), `set_extra_points` (100077).
- Cecha: as-of t_b stawka side-out rozgrywek (x płeć) z wcześniejszych dokładnych wyników setów (ta sama wiarygodność
  Markowa co strojenie), ściągnięta z K_so meczów (siatka 18a) do celu płci **dopasowanego na wierszach rozwoju** (nie
  0,68 / 0,60 z modelu 11-06 - te dopasowano do 2026-09-28, co zachodzi na egzamin; zostają tylko w bazie).
- U = K (K_build). Metryka: log loss linii przy liniach stałych z bazy. Placebo: side-out losowej innej ligi tej samej płci
  z meczów wcześniejszych. Kubeł: górne 30% |x|.
- Kierunek: wyższy side-out -> dłuższe sety, więcej przewag. Materialność c_mat = 0,01 (~1,7 pkt).
- Prior: **mały zysk możliwy** (B9 było zerem, ale na innym estymatorze).
- Zamyka: zero -> side-out tylko wg płci.

**V2 - kontekst rozrzutu marży -> handicap punktów / setów**
- Rynki: `points_handicap` (1069), `set_handicap` (100082).
- Cecha: play-off vs sezon zasadniczy (`roundInfo`), puchar vs liga, zagęszczenie (>= 2 mecze w 72 h przed meczem).
  Postać: wariancja formy meczu x exp(beta · x). Stawki ("mecz o nic") i teren neutralny **usunięte** (spalone 11-18 /
  odrzucone, sekcja 17). Składnik o udziale < 2% wierszy egzaminu w `counts.json` (spodziewany: play-off - europejskie
  play-offy są wiosną, turniej NCAA W od grudnia) jest usuwany przed `freeze_sha` (decyzja z liczności bez wyników,
  wpis G6).
- U = K (K_build). Placebo: flagi kontekstu z losowego wcześniejszego meczu drużyny-sezonu. Kubeł: wskaźnik naturalny
  "dowolny kontekst".
- Prior: **mały**; cel = znane przeszacowanie -19,7 pp `points_handicap` (przyczyna niezmierzona; ramię R odbiera samą
  rekalibrację rozrzutu).
- Zamyka: zero -> przyczyna przeszacowania szukana gdzie indziej (osobne badanie).

### 8.7 Wiersze ochronne (tylko raport, poza Holmem)

H2H hokeja (`total`, `margin`) i koszykówki (`total`, `margin`) - siatka K 10-13, ta sama walk-forward, na egzaminie swojego
sportu; służą tylko do sprawdzenia, czy terminy H1-H3 / B1-B3 nie robią z zwłoki ratingu "efektu pary".

## 9. Moc (wzór z prereg 11-09 s.7, zamrożony)

n_wym = 7,85 · DEFF · v / c², DEFF = 1,75; v = 1/mu + alfa (NB), sigma²/mu² (punkty), p(1-p) (binarne, c = Delta p).
MDE = sqrt(7,85 · 1,75 · v / N_nar). Zysk na wiersz przy materialności w kubełku o udziale s_f ≈ s_f · c² / (2v) (informacja
Fishera NB dla log mu) - stąd g_U(f) = min(5e-4, s_f · c_mat² / (2v)). N i N_nar to **strony-mecze (wiersze) rynku
pierwotnego**, progi na wiersz; Delta_f rodziny porównywana jako Delta_f / r_f (sekcja 7).

Przeliczone 2026-12-14 bez wyników (`scripts/prefreeze_power.py`, `prefreeze_power.txt`). "spr." = N z liczności
sprawdzonej; filtr profili piłki = 0,65 (szacunek 9,5 / 14,7 z pierwotnej wersji, **niesprawdzony**).

| rodzina (rynek pierwotny) | mu / v | c_mat | n_wym | N egz. | N nar. | N nar. / n_wym | MDE | g_U(f) |
|---|---|---|---|---|---|---|---|---|
| F1 `corners_for` | 4,87 / 0,325 | 0,03 | 4 961 | 9 052 (spr. składy x filtr) | 2 716 | 0,55 | 0,041 | 4,2e-4 |
| F1 `corners_1h_for` | 2,36 / 0,585 | 0,03 | 8 929 | 7 249 (jw.) | 2 175 | 0,24 | 0,061 | (w rodzinie) |
| F2 `cards_points_for` (10-23..12-08) | 2,17 / 0,501 | 0,03 | 7 647 | 3 709 (jw.) | 1 113 | **0,15** | 0,079 | 2,7e-4 |
| F3 `player_shots_for` (10-23..12-08) | ~1,1 / ~1,21 | 0,03 | 18 469 | ~65 000 (szac., skalowane oknem) | 19 504 | 1,06 | 0,029 | 1,1e-4 |
| F4 `tackles_for` | ~15,5 / 0,109 | 0,03 | 1 656 | ~6 000 (szac.) | 1 800 | 1,09 | 0,029 | 5e-4 |
| F5 `shots_for` | 13,32 / 0,156 | 0,03 | 2 381 | 8 572 (spr. x filtr) | 2 572 | 1,08 | 0,029 | 5e-4 |
| F6 `saves_for` | ~3,3 / 0,398 | 0,03 | 6 075 | ~9 000 (szac.) | 2 700 | **0,44** | 0,045 | 3,4e-4 |
| F7 `offsides_for` | 1,79 / 0,752 | 0,03 | 11 478 | 9 017 (spr. x filtr) | 2 705 | **0,24** | 0,062 | 1,8e-4 |
| F8 `corners_for` (wszystkie mecze) | 4,87 / 0,325 | 0,03 | 4 961 | <= 67 567 (spr.; pokrycie stawek 60-93%) | 20 270 | 4,09 | 0,015 | 4,2e-4 |
| F8 `goals_for` | ~1,35 / 0,994 | 0,03 | 15 172 | <= 81 920 (spr., 2 x mecze) | 24 576 | 1,62 | 0,024 | (w rodzinie) |
| F9 `corners_for` | jw. | 0,03 | 4 961 | <= 67 567 | 20 270 | 4,09 | 0,015 | 4,2e-4 |
| F10 `goals_for` (k >= 1, 10-13..12-08) | ~1,35 / 0,994 | 0,03 | 15 172 | 15 834 (spr., 2 x 7 917) | 4 750 | **0,31** | 0,054 | 1,4e-4 |
| F10 `corners_for` (jw.) | 4,87 / 0,325 | 0,03 | 4 961 | 14 208 (spr., 2 x 7 104) | 4 262 | 0,86 | 0,032 | (w rodzinie) |
| H1 K (NHL, nazwany bramkarz) | ~2,9 / 0,345 | 0,03 | 5 263 | ~900 | 360 | **0,07** | 0,115 | 5e-4 (U) |
| H2 odpoczynek (wszystkie ligi) | ~2,9 / 0,345 | 0,03 | 5 263 | ~38 000 (szac.) | ~4 560 (b2b ~12%) | 0,87 | 0,032 | 1,6e-4 |
| H3 nieobecności z pola | ~2,9 / 0,345 | 0,03 | 5 263 | ~5 600 (szac.) | 1 400 | **0,27** | 0,058 | 3,3e-4 |
| B1 punkty strony NBA | ~113 / ~0,0113 (sigma ~12) | 0,0133 | 876 | 1 538 (spr., 2 x 769) | 539 (udział >= 0,20, szac.) | 0,62 | 0,017 | 5e-4 |
| B3 b2b NBA (10-01..12-08) | jw. | 0,0133 | 876 | 680 (spr., 2 x 340) | 112 (spr.) | **0,13** | 0,037 | 5e-4 |
| B4 suma (ligi z boksem) | ~160 / ~0,010 | 0,01 | 1 374 | ~15 000 (szac.) | 4 500 | 3,3 | 0,006 | 5e-4 |
| B2 propsy NBA | - | 0,03 | - | ~770 meczów x ~9 graczy x 8 rodzin | - | > 1 | - | 1e-4 |
| T1 gemy w secie | ~9,8 / ~0,042 (sigma ~2) | 0,02 | 1 430 | ~52 000 (szac.) | 15 600 | 10,9 | 0,006 | 5e-4 |
| T2 `sets_total` | p(1-p) ~0,2275 | Delta p 0,02 | 7 813 | ~34 000 (szac.) | 10 200 | 1,31 | 0,018 | 2,6e-4 |
| T3 `sets_total` (mączka) | jw. | 0,02 | 7 813 | ~34 000 (szac.) | ~11 900 | 1,52 | 0,016 | 3,1e-4 |
| T4 `games_won_for` (MSE, 10-13..12-08) | sigma ~3,8 | 0,03 | 2 721 | ~3 600 (szac.) | 3 600 | 1,32 | 0,026 | 5e-4 |
| C1 `map_winner` (zmiana składu) | 0,24 | 0,02 | 8 242 | ~15 000 map | ~3 600 | **0,44** | 0,030 | 2e-4 |
| C2 `maps_total` (bo3) | 0,2275 | 0,02 | 7 813 | ~5 300 | ~2 120 | **0,27** | 0,038 | 3,5e-4 |
| V1 `points_total` | ~165 / ~0,033 (sigma ~30) | 0,01 | 4 541 | ~10 000 (szac.) | 3 000 | 0,66 | 0,012 | 4,5e-4 |
| V2 `points_handicap` (rozrzut) | iloraz sigma r | r = 1,10 | ~3 000 | ~10 000 (szac.) | ~2 000 | 0,66 | r ≈ 1,12 | 5e-4 |

"~" = przybliżenie (mu z literatury / inwentarza, sigma koszykówki, tenisa, siatkówki - **podejrzenia**, zastępowane SD
predykcyjną bazy z pliku bez wyników przed egzaminem). mu piłki = średnie **środki** bazy na okresie egzaminu z
`marginal.pkl` (sprawdzone), alfy z `config/sofa_count_dispersion.json` (sprawdzone). Udział kubła = s_f (D-M13).
Poprzednia wersja tej tabeli liczyła F8 / F9 na ~115 tys., F10 na ~70 tys. / ~29 tys. stron - błąd (zduplikowane taśmy i
pary bez sprawdzenia); żadna decyzja nie zależy od tych liczb (sekcja 3).

**Rodziny przewidywanie niedostatecznej mocy przy c_mat (N nar. / n_wym < 0,5):** F2 (0,15 - skutek okna 10-23), F6,
F7, F10 (gole 0,31 - skutek poprawionego liczenia), H1 (0,07), H3, B3 (0,13 - skutek okna 10-01), C1, C2; na granicy
(0,5-1): F1, F10 rożne, H2, B1, V1, V2; T4 z powodu małego zbioru k >= 1. Reguła S5 (sekcja 10) liczy moc przy efekcie K
zamrożonym z rozwoju (>= c_mat, bo inaczej P2 i tak nie przejdzie) - rodzina słaba przy c_mat może przejść S5, jeśli
rozwój dał większy efekt; inaczej ścieżka testu wprzód (uczciwy wynik dla F2 / B3).

## 10. Reguła zaliczenia

**Bramki zgłoszenia (rozwój, wszystkie muszą być spełnione, żeby rodzina dostała `frozen_<rodzina>.json`; inaczej
`NOT_SUBMITTED` z powodem). Wszystkie wobec ramienia R:**
S0 bramka U -> K (sekcja 4.1) - dla rodzin z U != K;
S1 placebo rodziny (200 losowań, sekcja 11) w rozwoju, beta **przefitowane w każdym losowaniu** (rozkład zerowy):
p < 0,05 dla cechy prawdziwej wobec rozkładu placebo;
S2 kontrola opóźniona / bez mechanizmu (gdzie zarejestrowana; "n/d" = pominięta): |beta_opóźn.| < 0,5 |beta|, CI
kontroli bez mechanizmu pokrywa 0;
S3 znak = zarejestrowany kierunek (rodzina bez kierunku: tylko gdy S1 i S2 zdane);
S4 Delta_f w rozwoju (walk-forward, K) < 0 punktowo, ten sam znak w obu połowach rozwoju (mediana startów); bootstrap jak
P1 (`cluster_boot`, seed=0 jawnie);
S5 moc: N nar. egzaminu (z `counts.json`, bez wyników) >= n_wym przy c* = |efekt K w kubełku z zamrożonego beta|;
inaczej rodzina idzie na egzamin tylko łącznie z rodzeństwem nazwanym tu z góry (**F7 -> F5**; żadna inna para), albo nie
idzie (ścieżka testu wprzód, decyzja operatora). Łączenie: jeden egzamin F5+F7 (S sumuje wiersze obu), jedno p, w Holmie
zajmuje miejsce F5, F7 wchodzi z p = 1; F5 samodzielnie nie jest już egzaminowana;
S6 czas K: żadna funkcja K rodziny nie czyta `missingPlayers` meczu badanego ani informacji spoza t_b (sekcja 4.2) - test
w `features`; rodzina, której K czytałoby listę meczu badanego, idzie na egzamin tylko gdy audyt 4.3 dał dla tej listy
<= 5% wpisów `missing` dodanych po migawce w warstwie migawek >= 6 h przed startem (n >= 100 wpisów) - po tej rewizji
żadna rodzina z egzaminem takiej listy nie czyta.

**Metryka pierwotna:** Delta_f = średnia po meczach egzaminu [S(R + cecha) - S(R)] (sekcje 6-7). Ujemna = lepiej.

**Zaliczenie P1-P7 wtedy i tylko wtedy, gdy:**
- **P1** jednostronna górna granica 95% Delta_f < 0 z dwukierunkowego bootstrapu klastrów (piłka / hokej / kosz /
  siatkówka: gospodarz x gość; tenis: gracz x tydzień turnieju; CS2: drużyna x drużyna; 2 000 powtórzeń,
  `measure_schedule_exam.cluster_boot(..., seed=0)` z ziarnem przekazanym jawnie - domyślne 7 nie jest używane), p
  jednostronne = udział replik Delta >= 0 (min 1/2000), **Holm przez wszystkie 25 zarejestrowanych rodzin** (D-M1):
  rodzina bez egzaminu (`NOT_SUBMITTED`, H1, F7 przy łączeniu) wchodzi z p = 1; werdykt tymczasowy przy otwarciu =
  Bonferroni 0,05/25 = 0,002; werdykt końcowy = Holm po zamknięciu ostatniego egzaminu (może tylko dodać zaliczenia).
  **Termin:** rodzina bez otwartego egzaminu do 2027-02-28 = p 1; Holm końcowy liczony najpóźniej tego dnia.
- **P2** materialność: c_kubeł >= c_mat rodziny (sekcja 9), gdzie c_kubeł = średnia po wierszach egzaminu w kubełku
  rodziny (D-M13, 18a) z |exp(beta_zamr · x) - 1| (= |c'/c_R - 1|; punkty kosza / siatkówki |Delta mu| / mu; binarne
  średnie |p' - p_R| >= 0,01; rozrzut |s'/s_R - 1| >= r - 1). Kubeł musi mieć >= 2% wierszy egzaminu (wyłącznie minimalny
  udział tego jednego kubła; żadnego wyboru ogona po fakcie). Istotna, lecz niematerialna = NOT_PASSED.
- **P3** poziom skalibrowanej linii: krzywe / kalibracja sportu przefitowane na rozwoju osobno w ramieniu R i R + cecha
  (skrypt pomiarowy, nigdy `config/`), linie stałe z bazy: Delta_linii <= 0 punktowo, górna granica Delta_linii / r_f <
  +2e-4 nat / wiersz.
- **P4** kalibracja przy >= 0,70 (wiersze wybrane po skalibrowanym p **ramienia R**): |realizacja - średnie p|_kand <=
  |...|_R + 0,005; ECE (10 kubłów, >= 0,70) nie gorsze o > 0,005; nachylenie kalibracji: |1 - slope|_kand <=
  |1 - slope|_R + 0,02, wyraz wolny raportowany.
- **P5** nie-gorszość: górna granica 95% Delta na wiersz < +1e-4 nat na każdym innym rynku, który poprawka dotyka, i
  < +5e-4 na każdej warstwie z n >= 2 000 wierszy (piłka: TOP / REST-pokryte, kobiety, |s| tercyle, puchary /
  kontynentalne, `statisticalVersion`, `k_absence_source`, `k_xi_miss` (F3), opóźnienie pobrania kopii poprzedniego
  meczu <= 2 d / > 2 d; hokej: NHL / Europa / AHL; kosz: sezon zasadniczy / play-off, liga, opóźnienie kopii jw.; tenis:
  poziom, płeć, hala, z / bez statystyk serwisu w turnieju; CS2: bo1 / bo3, poziom; siatkówka: płeć, NCAA / Europa);
  mniejsze warstwy opisowo.
- **P6** znak stabilny: Delta_f < 0 punktowo w obu połowach egzaminu (mediana startów); współczynnik przefitowany na
  egzaminie (opisowo, nigdy instalowany) ma znak z rozwoju; T3 dodatkowo w podoknie 2026-10-13..12-08.
- **P7** placebo: CI różnicy (prawdziwa - średnia z 20 placebo, ziarna 0..19) w **tych samych** replikach bootstrapu co P1
  (to samo wywołanie, te same wagi) wyklucza 0 jednostronnie (prawdziwa lepsza). Dodatkowo, tylko dla placebo bez
  wspólnego składnika cechy (H2, B3, C1, C2, T1 bit hali, T3, V2): CI Delta placebo pokrywa 0. Placebo, które dzielą
  składnik z cechą (XI innego meczu z mianownikiem `mean I_próbki` w F1-F7, stawki innej drużyny w F8, reszty przeciw
  innym rywalom w F10 / T4), sprawdzają tylko pierwszy warunek. Na egzaminie placebo używa zamrożonego beta cechy
  prawdziwej; P7 liczone na wierszach z dopuszczalnym losowaniem (oba ramiona na tych samych wierszach; odsetek
  raportowany).

**Statusy końcowe:**
- `PASS` = P1-P7 zdane, K_build, egzamin bez wcześniejszego spojrzenia -> wniosek o przełącznik (sekcja 16).
- `PASS_EXAM_SEEN` = P1-P7 zdane przez rodzinę, której wybór lub prior oparto na wierszach egzaminu (F1, F4, F5, F7 -
  stage E; F8 - tor A; T3 - audyt 10-13) -> co najwyżej propozycja testu wprzód, nigdy przełącznik.
- `PASS_K_KICKOFF` = P1-P7 zdane na K_kickoff -> wyłącznie test wprzód z listami zbieranymi na żywo w porze budowy (w tym
  badaniu: żadna rodzina z egzaminem).
- `NOT_PASSED`, `NOT_SUBMITTED` (bramka S0-S6 niezdana, z powodem), `EXAM_ABORTED` (sekcja 15, G4).

**"Pomogło"** = co najmniej jedna rodzina K z `PASS`. Same `PASS_EXAM_SEEN` / `PASS_K_KICKOFF` = raport z propozycjami
testów wprzód. Zero zaliczeń = raport zerowy (dokument + skrypty, bez przełącznika, bez configu).

## 11. Placebo i kontrole - zasady wspólne

- **Losowania placebo wyłącznie z meczów o starcie ściśle wcześniejszym niż badany mecz** (ten sam sezon, nie bliżej niż
  3 mecze drużyny wstecz); przyszłe mecze nigdy (dzisiejsza czerwona kartka = jutrzejsze zawieszenie, dzisiejsza
  kontuzja = jutrzejsza nieobecność - przyszły skład niesie wynik dzisiejszego meczu). Dotyczy także placebo dawniej
  "permutacyjnych" (H1, H2, B3, C1, C2, T1, T3, V2): cecha wiersza r zastąpiona cechą losowego wcześniejszego wiersza tej
  samej grupy. Wiersz bez dopuszczalnego losowania nie wchodzi do P7 / S1 (odsetek raportowany).
- Placebo zachowuje rozkład cechy (ta sama liczba nieobecnych, ta sama komórka, ten sam sezon), zmienia tylko powiązanie z
  meczem.
- Placebo idzie tą samą drogą co cecha (ta sama standaryzacja, ramię R, to samo zamrożone beta na egzaminie; w S1 beta
  przefitowane w każdym losowaniu).
- Test (sekcja 13): losowanie nigdy nie zwraca meczu o starcie >= start badanego ani badanego meczu.

## 12. Wcześniejsze spojrzenia (G5)

Reguła: spojrzenie na wiersze egzaminu **tą samą miarą** (cecha ponad statystyczną bazę, surowa korelacja cechy z
licznikiem, nachylenie reszt) -> okno czyste albo status `PASS_EXAM_SEEN`; spojrzenie **miarą wobec ceny** (L3, L4) albo
na parametrach bazy wspólnych dla wszystkich ramion -> tylko ujawnienie.

| kiedy | co | dane / okno | wyniki na wierszach egzaminu? | wpływ na wybory tutaj |
|---|---|---|---|---|
| 2026-10-08 / 10-13 | tenis: tabela sąsiadów tier x nawierzchnia (-29,2e-4 vs -31,5e-4) i audyt trzysetówek na mączce (+12,4 pp, 130 meczów, 4 dni; `AUDYT_RYNKOW_KONTEKST_2026-10-13.md`) | dni października przed 10-13 | **tak** (tenis 07-01..12-08; hipoteza T3) | T3 `PASS_EXAM_SEEN`; P6 w podoknie 10-13..12-08 |
| 2026-10-13 | H2H par, 6 sportów (`pair_h2h_2026-10-13.md`) | 2025-08-01..2026-10-12 | tak (piłka, tenis do 10-12) | F10 / T4: spalone do 10-12, egzamin 10-13..12-08; placebo zarejestrowane; wiersze ochronne hk/kosz |
| 2026-10-13 | B8 bramkarz drużyny x strzały (`hockey_goalie_empty_net_2026-10-13.md`) | historia do 10-13 | tak (cecha inna - save% drużyny) | H1 = bramkarz startowy, nie drużyny |
| ~2026-10-01 / 10-13 | B7 tempo, b2b koszykówki (audyt H7) | pula lig 2026-03..09 (b2b), historia (tempo) | **tak** (B3: 2026-03..09; B4) | B3: spalone 03-01..09-30, egzamin 10-01..12-08; B4 prior zero |
| 2026-10-23 | realny XI -> liczniki drużyn (L1), lider strzałów (L2) (`lineup_absence_upper_bound_2026-10-23.md`) | 2025-10-10..2026-10-22, hold-out od 2026-05-01 | **tak** (piłka 08-01..10-22) | F2, F3: spalone 08-01..10-22, egzamin 10-23..12-08 |
| 2026-10-29 | `opp_concede` (S5) | drukowane nogi 10-13..10-27 | tak (wybrane wiersze) | F9 prior "mały / zero" |
| 2026-11-05 | bateria cech vs cena (L4): T01 posiadanie, **T41 zmiana składu CS2 (= hipoteza C1)**, **C01-C04 odpoczynek hokej / kosz (= H2 / B3)**, C12-14 H2H, Q gracze | rozliczone linie Superbetu 2026-09-28..11-04 | **tak** (miara wobec ceny; CS2 0 komórek, hokej 4) | brak zmiany; ujawnione - także nakładanie z czystym oknem B3 (10-01..11-04) |
| 2026-11-05 | sygnał składów vs cena (L3) | do 10-21 / 10-21..11-04 | tak (miara ceny) | brak |
| 2026-11-05 | model punktowy tenisa (hold-out Superbetu 10-20..11-04; historia do 10-20) | jw. | tak (tenis) | parametry bazy - symetryczne zanieczyszczenie |
| 2026-11-06 | model wymian siatkówki (25 051 meczów 2025-10-01..2026-09-28) | jw. | tak (sierpień-wrzesień 2026) | cele side-out 0,68 / 0,60 tylko w bazie; V1 cele z rozwoju |
| 2026-11-09 | egzamin terminarza piłka / tenis | 2026-01-01..10-31 | tak, ale inne hipotezy | żadna rodzina tutaj nie jest hipotezą terminarza piłki / tenisa |
| 2026-11-16 | flagi kontekstu (LONG_LAYOFF) | nogi 10-13..11-15 | tak | nierejestrowane (hipoteza terminarza, okno spalone) |
| 2026-11-18 | stawki, wszystkie sporty (także grupy stawek siatkówki) | 2024-07..2026-11 | tak | żadnej rodziny o stawkach; stawki usunięte z V2 |
| 2026-12-04 | NBA form + b2b graczy (L9; test 2026-27, 319 meczów); modele sportów (`statystyka_2026-12-04`; `team_total` NBA -20,7 pp, `points_handicap` vb -19,7 pp) | trening 2025-26, test 2026-10..12-04 | **tak** (B1, B2, V2: przeszacowania bazy) | baza B2 z parametrami formy - symetryczne; przeszacowanie bazy odbiera ramię R |
| 2026-12-09 | tor A: reszty środka wg supremacji i obrony rywala; nachylenie 0,69-0,85 na hold-oucie po 08-06; `frozen_params.json` na wierszach < 12-10 | 2025-12-01..12-08 | **tak** (F1, F5, F7, F8, F9 - te same wiersze) | F8 `PASS_EXAM_SEEN`; F7 bez członu rywala; F9 bez obrony Mahera; propozycje z rodzin toru A czekają na werdykt toru A (s.16) |
| 2026-12-14 | inwentaryzacja piłki "stage E": surowe korelacje indeksów XI z licznikami (F1, F4, F5, F7; karty przez indeks fauli) | 23 tys. meczów-stron 2025-10..2026-12 | **tak** | F1, F4, F5, F7 `PASS_EXAM_SEEN`; F2: cecha inna (stawka kartek, nie indeks fauli) - ujawnione, bez limitu |
| 2026-12-14 | inwentaryzacje hk / kosz / vb / CS2 / tenis | udziały nieobecności, trafność trybu bramkarza, rotacja CS2, pokrycia | bez wyników meczów | definicje K |
| 2026-12-14 | ten dokument i rewizja: liczności, pokrycie składów, średnie środków, audyt S6 (listy graczy 305 meczów 10-23..12-08 + próbka 713 meczów 08-01..12-08), terminarz NBA, pary drużyn | kopia 12-09, `marginal.pkl`, `football_history.pkl`, `inv_events.pkl`, migawki | **bez y** | sekcje 3, 4.3, 9 |

## 13. Narzędzie: `scripts/sofa/measure_meta.py` (+ adaptery), bramki i testy

**Moduł wspólny** `scripts/sofa/measure_meta.py` (ruff, `mypy --strict`, jak każdy skrypt w `scripts/sofa`), podkomendy;
wyjścia w `data/measure_meta_2026-12-14/<sport>/`:

1. `count` - liczności bez wyników (rodzina x kwartał x kubeł x warstwa, r_f) -> `counts.json`.
2. `baseline` - wiersze `(event_id, ts, t_b, competition, family, market, subject, side, centre | p, dispersion, n_sample,
   split)`, zdeduplikowane; y do osobnego pliku, y egzaminu pieczętowane, `actual` usunięte z wierszy egzaminu.
3. `features` - cechy U i K per (mecz, strona / gracz), wyłącznie as-of t_b; jedna czysta funkcja na rodzinę (ta sama dla
   przyszłej drogi live, D7 z 11-09).
4. `fit` - ramię R i beta walk-forward (rozwój) / zamrożone (egzamin), ściągnięcie, standaryzacja, wybór z siatek 18a;
   zapis `frozen_<rodzina>.json` z md5.
5. `score` - log loss NB / Bernoulli / normalny / linii, błąd kwadratowy, sum y / sum c wg decyli cechy, kalibracja; S(R),
   S(R + cecha), S(baza).
6. `boot` - dwukierunkowy bootstrap klastrów (`cluster_boot`, seed=0 jawnie) w rozwoju i na egzaminie, p, Holm.
7. `placebo` - losowania placebo i kontrole (S1, S2, P7).
8. `report` - JSON + raport polski; każda liczba z JSON-a.
9. `freeze` - zapis statusów 25 rodzin i md5 do `freeze_manifest.json` (G1b).
10. `exam --family F --mode {fake,real} --freeze-sha SHA` - jedyna droga do y egzaminu (sekcja 15).

**Adaptery** (ten sam protokół `SportAdapter`: `baseline_rows`, `feature_rows`, `outcomes`, `clusters`, `strata`,
`placebo_draw`): `scripts/sofa/measure_meta_football.py`, `_hockey.py`, `_basketball.py`, `_tennis.py`, `_cs2.py`,
`_volleyball.py` - w bramkach ruff / mypy; ponowne użycie: `centre_replay.nb_logloss` (`:233`),
`measure_schedule_exam.cluster_boot` (`:65`) / `one_sided_p` (`:89`) / `holm` (`:94`),
`measure_pair_h2h.PairMemory` (`:118`) / `placebo_value` (`:423`), `stakes_exam_guard.seal` (`:179`) / `is_sealed`
(`:175`) / `seal_problems` (`:213`) / `write_done` (`:63`).

**Testy offline** (`tests/sofa/test_measure_meta.py`, `test_measure_meta_features.py`, `test_measure_meta_guard.py`;
syntetyczne dane, bez bazy, bez sieci, < 1 s każdy):
- as-of: profil gracza / indeks XI / stawka stylu / pamięć pary / rotacja NBA / sv bramkarza / side-out ligi / przekonanie
  turnieju nigdy nie używa meczu badanego ani meczu o starcie > t_b - 3 h (tenis, CS2: - 4 h), także meczów tego samego
  dnia; **test niezmienniczości**: permutacja y wiersza r i wszystkich późniejszych wierszy nie zmienia cechy wiersza r;
- K: żadna funkcja K nie czyta `missingPlayers` meczu badanego (S6); K_persist czyta wyłącznie rekord poprzedniego meczu;
- odchylenie XI = 0, gdy dzisiejszy XI = XI próbki; zero-fill tylko przy domkniętej sumie;
- K-XI: gracz K_persist usunięty, uzupełnienie z tej samej grupy pozycji; starter spoza K-XI -> `k_xi_miss=1`;
- deduplikacja taśmy: dwa identyczne wiersze -> jeden; różne środki tej samej strony -> wyjątek;
- ramię R: przy a = 0, b = 1 R = baza; kandydat przy beta = 0 = R; sumy: przy x = 0 suma kandydata = suma R co do 1e-12;
- `split_of`: przypisanie rozruch / rozwój / spalone / egzamin per rodzina (F2, F3: 08-01..10-22 spalone; F10: 08-01..10-12;
  T4: 07-01..10-12; B3: 03-01..09-30); wiersz z `ts >= 2026-12-09T00:00Z` -> wyjątek;
- walk-forward: współczynniki miesiąca m dopasowane tylko na wierszach < pierwszego dnia m; ściągnięcie `tau²/(tau²+SE²)`;
  wybór z siatki tylko z wierszy < m;
- ta sama alfa / SD we wszystkich ramionach (test zmienia centrum, nie rozrzut);
- bootstrap: seed=0 deterministyczny, przekazany jawnie; dwukierunkowy - waga = iloczyn krotności; p min 1/2000; P7 na tych
  samych wagach co P1;
- połowy = podział w medianie startów (równe liczności);
- Holm przez zarejestrowane rodziny: brakujące p = 1; łączenie F5+F7 (F7 p = 1); zgodność z `measure_schedule_exam.holm`;
- placebo: losowanie nigdy nie zwraca badanego meczu ani meczu o starcie >= start badanego, zachowuje liczbę nieobecnych i
  drużynę-sezon;
- strażnik: `score` / `boot` / `placebo` / `fit` w trybie rozwoju odmawiają wiersza z `split_of = exam`; `exam` bez
  `freeze_sha` z 25 statusami odmawia; rodzina poza kolejnością G4 odmawia; drugi `exam --mode real` tej samej rodziny
  odmawia; `real` bez wcześniejszego `fake` odmawia; brudne drzewo odmawia; md5 `frozen_<rodzina>.json` != zapisany ->
  odmowa.

## 14. Plan obliczeń (jedno ciężkie zadanie naraz)

Zasady: przed każdym zadaniem `top -o mem` i `sysctl vm.swapusage`; strażnik pamięci zabija grupę procesów przy RSS
~20 GB; nigdy dwa ciężkie zadania naraz, nigdy obok backfillu; **żadne ciężkie zadanie w oknach 05:30-07:00Z i
20:00-21:00Z** (budowa dnia i wieczorna przebudowa - SHEET dnia ~38 GB) - zadanie, którego szacowany koniec wpada w okno,
nie startuje; długie zadania w tle, czekanie przez Monitor. Szacunki z precedensów (methodology.md s.4); "podejrzenie" =
bez precedensu.

| # | zadanie | czas | szczyt RSS | precedens |
|---|---|---|---|---|
| Q0 | `count` wszystkich sportów (bez y) | 15-25 min | < 4 GB | odczyty PK; część piłki / NBA policzona 2026-12-14 w 17 s / 2,7 GB |
| Q1 | piłka: profile graczy z `lineups_json` + `incidents_json` (~19 tys. meczów), cechy U / K-XI / K_persist | ~30 min | ~4 GB | skan 19 tys. składów ~20 s (inwentarz) + parsowanie; podejrzenie |
| Q2 | piłka: taśma `calibrate_from_cache` na kopii, flagi `collect_meta.json`, rynki: 12 rodzin `marginal.pkl` (zgodność, sekcja 6) + sumy rożnych / strzałów / celnych / kartek, połowy, gole, obrony, odbiory, 2025-12-01..2026-12-08; najpierw próba 5 dni 2026-03-02..06 | 2,5-3 h | 17-20 GB | track A 8 376 s / 16,9 GB |
| Q3 | piłka: taśma graczy (`--players`) | ~1 h | ~6 GB | R2a 415 s / 2,6 GB (mniejsza); podejrzenie |
| Q4 | piłka: stawki stylu z `/statistics` (~129 tys. meczów, ~5 GB odczytu) | ~45 min | ~6 GB | podejrzenie |
| Q5 | hokej: zrzut zdarzeń do pickle'a + `walk_forward_rows` z oczekiwaniami + cechy | ~1 h | ~10 GB | dopasowanie krzywej sportu 47 min / 9,5 GB |
| Q6 | koszykówka: jw. + odbudowa replay graczy NBA z formą | ~1,5 h | ~10 GB | jw. |
| Q7 | tenis: historia + `AsOfRating` + model punktowy (mniej symulacji / analitycznie) | ~2 h | ~10 GB | podejrzenie |
| Q8 | CS2: historia map / graczy + walk | ~10 min | < 2 GB | inwentarz |
| Q9 | siatkówka: walk modelu wymian `--workers 2` | ~1 h | ~10 GB | jak Q5 |
| Q10 | `fit` / `score` / `boot` / `placebo` per rodzina (CPU) | 10-30 min / rodzina | < 4 GB | - |

Kolejność: Q0 -> Q1 -> Q2 -> Q3 -> Q4 (piłka, przebieg 1) -> Q5 -> Q6 -> Q8 -> Q9 -> Q7 -> Q10 w rozwoju; It2 (przegląd) ->
poprawki -> przebieg 2 (jeśli potrzebny); It3 (K) -> przebieg 3 -> `freeze` (globalne `freeze_sha`) -> `exam --mode fake`
wszystkich rodzin -> `exam --mode real` w kolejności G4. Faza agenta > ~150 tur = zapis stanu do
`data/measure_meta_2026-12-14/state.md` i świeży agent (CLAUDE.md "Session economy").

## 15. Strażnicy i dziennik

- **G1** specyfikacja zamrożona commitem tego pliku (`spec_sha`); kod zamrożony SHA (`code_sha`) czystego drzewa.
- **G1b zamrożenie globalne:** żaden egzamin żadnej rodziny nie otwiera się, zanim wszystkie 25 rodzin nie mają statusu
  końcowego rozwoju - `frozen_<rodzina>.json` (md5) albo `NOT_SUBMITTED` (bramka S0-S6 niezdana, z powodem; H1 - brak
  egzaminu, D-M6) - zapisanego w `data/measure_meta_2026-12-14/freeze_manifest.json` i zacommitowanego w jednym commicie
  `freeze_sha`, wpisywanym w każdą linię dziennika egzaminu. Po `freeze_sha` kod cech, baz, ramienia R i bety są
  niezmienne dla wszystkich rodzin. Specyfikacja rodziny nie może się zmienić po otwarciu egzaminu jakiejkolwiek rodziny
  dzielącej z nią wyniki (`corners_for`: F1, F8, F9, F10 i kontrole F4 / F6; `cards_points_for`: F2, F10; `shots_for`:
  F5, F9, F10; `goals_for`: F8, F10; tenis `sets_total` / `games_total` / `games_won_for`: T2, T3, T4; NBA `team_total` /
  `total`: B1, B3, B4; gole regulaminowe hokeja: H2, H3) - przy zamrożeniu globalnym wynika to wprost, zapisane dla
  jasności.
- **G2** y egzaminu zapieczętowane (`stakes_exam_guard.seal`, manifest `data/measure_meta_2026-12-14/seal_manifest.json`
  z md5 `marginal.pkl`, kopii `football_history.pkl` i plików shadow / CS2 użytych przez badanie); `seal_problems` przed
  każdym przebiegiem rozwoju. Strażnik obejmuje drogę oceny: `score`, `boot`, `placebo`, `fit` w trybie rozwoju odmawiają
  wiersza z `split_of = exam` (test); y okresu egzaminu czytane tylko w funkcjach cech as-of (test niezmienniczości).
- **G3** dziennik spojrzeń rozwoju `data/measure_meta_2026-12-14/looks.jsonl` (rodzina, przebieg 1-3, poziom, etap,
  `code_sha`, n, Delta, CI, zmiana od poprzedniego przebiegu i jej klasa (a) / (b)) - każde spojrzenie, także nieudane.
- **G4** egzamin raz na rodzinę, w kolejności zapisanej teraz, bez przerwy na zmianę czegokolwiek: sporty piłka -> hokej ->
  koszykówka -> tenis -> CS2 -> siatkówka; w sporcie: **F1, F2, F3, F4, F5 (albo F5+F7), F6, F7 (jeśli nie łączona), F8,
  F9, F10; H2, H3; B1, B2, B3, B4; T1, T2, T3, T4; C1, C2; V1, V2** (rodzina `NOT_SUBMITTED` jest pomijana z wpisem).
  Przed odczytem y narzędzie dopisuje linię do `docs/sofa/evidence/meta_exam_log.md` (rodzina, `spec_sha`,
  `freeze_sha`, `code_sha`, md5 `frozen_<rodzina>.json`, UTC otwarcia), potem liczy i dopisuje wynik; druga linia tej
  rodziny = odmowa (`exam_already_run`). Najpierw `--mode fake` wszystkich rodzin (y losowane z ramienia R) - pełna ścieżka
  bez odpieczętowania. Awaria wykonania po odpieczętowaniu = `EXAM_ABORTED` (p = 1), chyba że poprawka nie zmienia
  żadnej liczby przebiegu `fake` tej rodziny (identyczny md5 wyjść) - wtedy jedno powtórzenie z wpisem w dzienniku.
- **G5** tabela wcześniejszych spojrzeń (sekcja 12) uzupełniana, jeśli cokolwiek dotknie wierszy egzaminu przed jego
  otwarciem.
- **G6** poprawki do prerejestracji: `docs/sofa/evidence/meta_prereg_2026-12-14_poprawki.md`, tylko dopisywanie (data,
  rodzina, zmiana, powód, czy autor widział wyniki rozwoju tej rodziny), zacommitowane najpóźniej w `freeze_sha`; po
  `freeze_sha` poprawek nie ma.

## 16. Po zaliczeniu (tylko propozycja)

- `PASS` = wniosek do operatora o przełącznik `X_FROM_UTC` w `bet.sofa.epochs` (od następnego dnia 00:00Z), z: wzorcem
  `game_state_enabled`, znacznikiem wiersza (`*_rule`, żeby `rebuild_plan` przeliczył SHEET), flagą odtworzenia w
  `calibrate_from_cache` (krzywe dopasowywane na taśmie), współczynnikami w `config/sofa_<x>.json` z `fitted_from` i
  `unfitted_constants`, odwróconym cieniem (`p_central_no_<x>`), testem wprzód `T-<X>-FORWARD` zarejestrowanym przed dniem
  przełącznika z regułą wycofania, grupą epok w `audit_ledger.EPOCH_GROUPS`. Przełącznik działa tylko na wierszach
  spełniających warunek pokrycia na żywo (sekcja 1); rekalibracja R wchodzi do propozycji tylko jako jej część i jest
  raportowana osobno.
- `PASS_EXAM_SEEN` / `PASS_K_KICKOFF` = propozycja testu wprzód (rejestr, `data_window.from` > rejestracja, zamrożone beta),
  nigdy przełącznik z tego badania.
- **Tor A:** żadna propozycja przełącznika z rodzin dotykających rodzin toru A (F1, F5, F7, F8, F9, F10 - środki rożnych /
  strzałów / celnych / spalonych) przed werdyktem `T-TRACK-A-CENTRE-SHRINK-FORWARD` (~2027-01-18).
- Dla F3 / B2 (propsy) i H1 operator rozstrzyga też drogę produkcyjną (przebudowa w porze składów / bramkarza - poza tym
  badaniem). Bez zgody operatora nic nie jest instalowane.

## 17. Czego nie rejestrujemy i dlaczego

| temat | powód |
|---|---|
| zmiana trenera | brak w cache (wymaga backfillu `/managers` - sieć) |
| zmiana formacji | prawie stała w drużynie; prior zero (inwentarz #11) |
| rotacja / `changes` (10-23) | zamknięte 10-23, brak nowego dowodu |
| zmęczenie tenisa w modelu punktowym, LONG_LAYOFF | hipotezy terminarza; okno 2026-01..10 spalone; tylko nowa rejestracja wprzód |
| wysokość n.p.m., pogoda, podróż | dostawca spoza Sofascore / Superbet |
| gwiazda nieobecna w siatkówce | składy post-mecz na 8,7% meczów, brak NCAA |
| pula map CS2 na sumy rund, siła ognia ADR/KAST | <= 0,5 rundy; Elo integruje wyniki |
| wolumen strzałów rywala dla obron bramkarza / propsów strzałów (hokej) | termin modelu, nie metadane - osobne badanie |
| PP-unit -> `player_pp_points` (hokej) | brak przypisania do formacji PP w boksie; możliwe w osobnej rejestracji |
| nieobecni koledzy z formacji -> propsy graczy hokeja (analog F3 / B2) | boks nie zapisuje formacji (linii), więc "kolega z formacji" nieokreślony; lista nieobecnych niedostępna przed meczem (4.3); osobna rejestracja, gdy będzie źródło linii |
| jakość ataku XI -> `goals_for` (piłka, inwentarz #5) | v = 0,994 przy podzbiorze składów daje N nar. / n_wym ~0,3; mechanizm idzie przez strzały (F5); `goals_for` tylko jako wiersz opisowy F5, poza Holmem |
| bramkarz -> `goals_for` rywala (piłka, inwentarz #10) | jak wyżej (moc); mechanizm sv w F6; wiersz opisowy F6, poza Holmem |
| nieobecności w koszykówce poza NBA | brak `missingPlayers`; proxy trwałości tylko jeśli B1 zaliczy (nowa rejestracja) |
| NCAA koszykówka | jakość boksu niesprawdzona (10 graczy / stronę, 35% "nieobecnego lidera") |
| sędzia, neutralny teren, stawki, głosy kibiców | zainstalowane / odrzucone / spalone wcześniej |
| stawki ("mecz o nic") i teren neutralny w siatkówce | stawki spalone egzaminem 11-18 (wszystkie sporty, poziom 2026), teren neutralny odrzucony - usunięte z V2 |

## 18. Rozstrzygnięcia tego dokumentu (poza listą operatora)

| id | rozstrzygnięcie | powód |
|---|---|---|
| D-M1 | Holm przez wszystkie 25 zarejestrowanych rodzin; rodzina bez egzaminu p = 1; tymczasowo Bonferroni 0,002 przy otwarciu, końcowo Holm, najpóźniej 2027-02-28 | egzaminy otwierają się kolejno; zachowanie FWER 0,05 |
| D-M2 | próg bramki U g_U(f) = min(5e-4, s_f · c_mat² / (2v)); kosz c_mat = 1,5 pkt, siatkówka 0,01, tenis gemy 0,02, binarne Delta p 0,02 (moc) / 0,01 (P2) | 5e-4 niespójne z c = 0,03 przy małym mu / dużej alfie; c = 0,03 w punktach kosza = 3,4 pkt - za luźne |
| D-M3 | cięcia hokej 2026-02-01, koszykówka 2026-03-01, tenis 2026-07-01; reszta 2026-08-01 | moc + egzamin w sezonie NHL / NBA (sekcja 3) |
| D-M4 | F10 i T4: egzamin tylko 2026-10-13..12-08; 08-01 / 07-01..10-12 spalone dla nich | ta sama hipoteza oglądana do 10-12 |
| D-M5 | pamięć par F10 tylko z reszt taśmy produkcyjnej (od 2025-12-01) | spójna definicja reszty; starsza pamięć z przybliżenia tylko opisowo |
| D-M6 | H1 bez egzaminu historycznego; U w rozwoju -> proxy K bez wyników -> test wprzód (decyzja operatora); p = 1 w Holmie | źródło K tylko od 09-29; 0,07 wymaganej mocy; odpieczętowanie hokeja 10-12 odsłoniłoby egzamin H2 / H3 |
| D-M7 | K w NBA = K_persist z rekordu poprzedniego meczu; lista meczu badanego nie jest czytana; obecność w propsach Superbetu tylko walidacja proxy | 71/71 migawek NBA `NOT_PUBLISHED` (>= 1,24 h przed startem) - lista nie jest wiedzą przedmeczową (4.3) |
| D-M8 | K-XI: 5 ostatnich meczów (start <= t_b - 3 h), modalna formacja, minus K_persist; bez `doubtful` | jedna zamrożona definicja K_build dla F1-F7; pełna lista meczu badanego nie zdaje S6 (7,5% w warstwie >= 6 h) |
| D-M9 | F2, F3: spalone 08-01..10-22, egzamin 10-23..12-08; B3: spalone 03-01..09-30, egzamin 10-01..12-08; F1, F4, F5, F7, F8, T3: `PASS_EXAM_SEEN` | wcześniejsze spojrzenia tą samą miarą na wiersze egzaminu (sekcja 12) |
| D-M10 | S5 liczone przy efekcie K z rozwoju (>= c_mat); jedyne rodzeństwo do łączenia F7 -> F5 (jeden egzamin, F7 p = 1); poza tym brak egzaminu historycznego | wzorzec 11-09 (pooling z góry albo wcale) |
| D-M11 | tau ściągnięcia wg skali (0,05 / 0,02 / 0,10 / 0,05); te same dla a, b ramienia R | tau = 0,05 dotyczy mnożnika liczników; inne skale potrzebują swojego |
| D-M12 | cechy standaryzowane SD z rozwoju | porównywalność tau między cechami |
| D-M13 | kubeł ekspozycji = górne 30% |x| (jednocechowe) / |eta| (wielocechowe) z rozwoju albo naturalny wskaźnik (18a); s_f = faktyczny udział | jeden zamrożony kubeł na rodzinę dla P2 / S5 / g_U |
| D-M14 | koniec okna = start < 2026-12-09T00:00Z; 12-09 bufor | odseparowanie od toru A (od 12-10) |
| D-M15 | NCAA koszykówka poza | podejrzenie wadliwego boksu |
| D-M16 | hokej europejski: strony z dwoma bramkarzami poza U | brak sekund -> starter niejednoznaczny |
| D-M17 | wiersze łączone piłki (`both_over_*`, `most_*`, `handicap_*`) i H2H hokeja / kosza tylko raport | poza jednostką egzaminu |
| D-M18 | taśma Q2 na kopii 12-09, nie na żywej bazie (track A czytał żywą `mode=ro`); Q2 taśmuje też 12 rodzin `marginal.pkl` i sprawdza zgodność | decyzja operatora 1 (zamrożona kopia); jedna baza dla stron i sum |
| D-M19 | jedna wersja K pierwotna na rodzinę; reszta opisowo | Holm liczy rodziny, nie warianty |
| D-M20 | ramię R w każdej rodzinie; Delta = S(R + cecha) - S(R); S(R) - S(baza) osobno | rekalibracja nie może uchodzić za zysk z metadanych (przegląd 1) |
| D-M21 | zamrożenie globalne `freeze_sha` i stała kolejność egzaminów (G1b, G4) | wspólne wyniki rodzin (przegląd 2) |
| D-M22 | poziomy czasu K (K_build / K_kickoff), t_b, S6, K_persist z poprzedniego meczu | audyt 4.3 (przegląd 3) |
| D-M23 | najwyżej 3 przebiegi rozwoju na rodzinę; zmienne tylko (a) poprawność, (b) wybór z siatek 18a; reszta = poprawka G6 przed `freeze_sha` | zamrożony proces (przegląd 5) |
| D-M24 | placebo wyłącznie z meczów ściśle wcześniejszych (także dawne permutacyjne) | przyszły skład niesie dzisiejszy wynik (przegląd 9) |
| D-M25 | suma kandydata = produkcyjny środek sumy x czynnik stron | jedna droga sum w obu ramionach (przegląd 13) |
| D-M26 | deduplikacja taśmy `marginal.pkl` po (mecz, rynek, strona) | podwójne wywołanie `live_centre` (sprawdzone 2026-12-14) |

## 18a. Stałe i siatki (zamrożone; wszystko, czego tu nie ma, = wartość produkcyjna, którą sekcja 6 nazywa)

Reguła doboru: wartość stała = używana wprost; siatka = wybór walk-forward w rozwoju (miesiąc m z wierszy < m; egzamin
dostaje wybór z całego rozwoju) wg metryki pierwotnej wobec R. Każda stała kandydata z wierszy rozwoju albo as-of t_b.

| element | wartość / siatka | źródło / as-of |
|---|---|---|
| ściągnięcie stawki gracza F1, F2, F4, F5, F7 | m = 8 startów | stała |
| prior stawki gracza: pozycja (G/D/M/F) x liga | średnia stawki pozycji w rozgrywkach z 365 d przed t_b (start <= t_b - 3 h); < 50 startów pozycji w rozgrywkach -> średnia pozycji ze wszystkich rozgrywek | as-of |
| F3 udział | produkcja (m 40/40/80) | stała produkcyjna |
| F6 sv bramkarza | K = 60 celnych; sv_mix ważone startami z próbki strony | stała |
| filtr profili (F1-F7) | strona wchodzi, gdy >= 8 z 11 starterów (U: faktycznych; K: K-XI) ma >= 5 wcześniejszych startów w cache | stała; odsetek raportowany |
| K-XI | 5 ostatnich meczów, modalna formacja, minus K_persist (4.3), uzupełnienie następnym starterem grupy | stała |
| F8 okno stawek | okno próbki rodziny (`FOOTBALL_SAMPLE_WINDOW` per rodzina) | as-of |
| F8 przelicznik ligi | suma(rynek) / suma(stawka towarzysząca) rozgrywek-sezonu, mecze <= t_b - 3 h; < 30 meczów -> globalny as-of | as-of |
| F8 ściągnięcie stawki | m = 5 meczów do średniej ligi as-of | stała |
| F9 okna x1, x2 | 10 ostatnich meczów drużyny (min 5); z-score w rozgrywkach-sezonie as-of | as-of |
| F10, T4 K | siatka 10-13 `K_GRID` = {0,5; 1; 2; 3; 5; 8; 12; 20; 30; 50; 80; 120; 200; 300; 500; 1000; inf} | walk-forward |
| H1 | K = 2000 strzałów; sv_ligi liga-sezon as-of t_b; okno TOI 10 meczów; snapshot <= start - 10 min | stała / as-of |
| H2, B3 | b2b < 36 h; "3 w 4" = trzeci mecz w 4 dniach; odchylenie od średniej drużyny-sezonu as-of | stała / as-of |
| H3 | regularny = >= 5 z 10 ostatnich meczów; średnia odniesienia 15 meczów | stała |
| B1, B2 rotacja | 15 ostatnich meczów drużyny, >= 5 występów; średnia odniesienia 15 meczów | stała |
| B2 `usage` | usage_i = FGA + 0,44 · FTA + TOV gracza / suma drużyny z 15 ostatnich meczów | stała |
| B4 tempo | posiadania na 48 (Oliver), 15 ostatnich meczów (min 5); średnia ligi as-of | as-of |
| T1 `tournament_var` | {0,01; 0,02; 0,05} | walk-forward |
| T2 waga w metryce sąsiadów d = |Delta p| + w · |Delta(h_i + h_j)| (po standaryzacji) | w ∈ {0,25; 0,5; 1; 2} | walk-forward |
| T3 minimalna komórka | {1200 (= `SCOPED_MIN_TABLE`); 2400; 4800} | walk-forward |
| C1 | k = 3 serie; zmiennik < 10 map; średnia odniesienia 10 serii; tau 0,10 | stała |
| C2 | lista poziomu 1 zamrożona (sekcja 8.5); mapy w 24 h przed t_b | stała |
| V1 K_so | {10; 25; 50; 100; 200} meczów; cel płci = średnia side-out płci z wierszy rozwoju (do 2026-07-31) | walk-forward / rozwój |
| V2 | zagęszczenie >= 2 mecze w 72 h; składnik < 2% wierszy egzaminu usuwany przed `freeze_sha` | stała |
| standaryzacja | SD cechy z wierszy rozwoju | rozwój |
| ramię R | a, b per rodzina x rynek, walk-forward, ściągnięte ku (0, 1) z tau D-M11 | rozwój |
| kubeł (D-M13) | |x| >= p70 rozwoju: F1-F8, F10 (x = w(k) · r_sr), H3, V1, T2 (x = z(h_i + h_j) względem średniej kubła p); |eta| >= p70: F9, B1, B2, B4, T1, C2; wskaźnik naturalny: H2 i B3 (b2b własny), C1 (chg_any), T3 (mączka), V2 (dowolny kontekst) | rozwój |
| rynek pierwotny S5 | F1 `corners_for`, F2 `cards_points_for`, F3 `player_shots_for`, F4 `tackles_for`, F5 `shots_for`, F6 `saves_for`, F7 `offsides_for`, F8 / F9 `corners_for`, F10 `goals_for`, H `hk_reg_for`, B1 / B3 punkty strony, B4 `total`, B2 `player_points`, T1 gemy w secie, T2 / T3 `sets_total`, T4 `games_won_for`, C1 `map_winner`, C2 `maps_total`, V1 `points_total`, V2 `points_handicap` | stała |
| placebo | 200 losowań w rozwoju (S1), 20 na egzaminie (P7, ziarna 0..19); losowanie >= 3 mecze wstecz, ten sam sezon | stała |
| bootstrap | 2 000 powtórzeń, seed=0 jawnie | stała |

## 19. Liczby: sprawdzone i niesprawdzone

Sprawdzone (bez wyników):
- `marginal.pkl`: 1 897 984 wierszy taśmy, 81 272 mecze, miesiące 2025-12..2026-12; okres 2026-08-01..12-08 = 40 960 meczów;
  10-13..12-08 = 17 203; 10-23..12-08 = 14 073; rozwój 2025-12-01..07-31 = 40 312. Rynki pełnego meczu zapisane
  dwukrotnie na stronę (2026-12-14): `corners_for` w egzaminie 135 134 wierszy = 67 567 stron w 36 391 meczach,
  `shots_for` 79 374 = 39 687, `cards_points_for` 104 618 = 52 309 (duplikaty identyczne). Średnie środki egzaminu:
  `corners_for` 4,874, `corners_1h_for` 2,360, `shots_for` 13,324, `shots_on_target_for` 4,612, `fouls_for` 12,379,
  `offsides_for` 1,788, `cards_points_for` 2,165.
- Mecze taśmy ze składem (`length(lineups_json) > 2`, kopia 12-09): 08-01..12-08 7 223; 10-13..12-08 3 562; 10-23..12-08
  2 935; rozwój 9 855 (`prefreeze_counts.json`).
- F10 k >= 1 (para spotkała się wcześniej w taśmie od 2025-12-01, 10-13..12-08): `corners_for` 7 104, `cards_points_for`
  6 007, `shots_for` 5 470, `offsides_for` 6 266, dowolny rynek 7 917 meczów.
- NBA (`inv_events.pkl`): 2025-10-22..2026-02-28 892 mecze (891 z boksem); 2026-03-01..12-08 769 (769); 2026-10-01..12-08
  340 (340), strony b2b (< 36 h) 112; 03-01..12-08 241.
- Audyt S6 i przeniesienie K_persist: sekcja 4.3 (`s6_missing_audit.json`, `s6_carryover_exam_window.json`).
- Kopia 12-09: `cs2_series` 2026-08..12 = 1 553 / 1 600 / 1 694 / 1 353 / 348; siatkówka listowana 2026-08..12 = 923 /
  2 322 / 4 017 / 3 505 / 641.
- `inv_events.pkl` (artefakt inwentarza): mecze z boksem NBA, NHL, Euroliga, 6 lig hokeja europejskiego wg miesiąca; hokej
  wszystkie ligi wg miesiąca. Zastrzeżenie: skrypt liczy `lineups_json IS NOT NULL`, więc `{}` (zapytane, puste) też się
  liczy - liczby boksów mogą być lekko zawyżone.
- Alfy `config/sofa_count_dispersion.json` (globalne): `corners_for` 0,120, `corners_1h_for` 0,161, `cards_points_for`
  0,039, `shots_for` 0,081, `shots_on_target_for` 0,089, `fouls_for` 0,018, `offsides_for` 0,194, `saves_for` 0,095,
  `tackles_for` 0,044, `goals_for` 0,253.
- Numery linii cytowanych funkcji (sekcje 6, 13), `cluster_boot(seed=7)` domyślnie (stąd seed=0 jawnie), `K_GRID`
  (`measure_pair_h2h.py:78`), `SCOPED_MIN_TABLE = 2 · NEIGHBOURS = 1200` (`tennis_rating.py:111`), wzór mocy
  (`schedule_context_prereg_2026-11-09.md` s.7); tor A: `frozen_params.json` dopasowany na wierszach < 2026-12-10, egzamin
  od 2026-12-10T00:00Z.

Niesprawdzone (do potwierdzenia w Q0 / przebiegu 1): filtr profili 0,65; bramkarz NHL nazwany = starter 540/559, tryb z 10
meczów 58,6%, 491 meczów z linią; NBA `missingPlayers` 3 356/3 378 stron; kody powodów `missingPlayers` i kontrola
przecieku na 300 meczach (piłka); korelacje "stage E"; pokrycie statystyk serwisu tenisa i udział hal; rotacja CS2 12,8%;
składy siatkówki 8,7%; liczności hokeja, tenisa, siatkówki, F4, F6, propsów; sigma punktów kosza (~12), siatkówki (~30),
gemów w secie (~2) i mu `tackles_for` / `saves_for` / propsów - **podejrzenia**, zastępowane wartościami z plików bez
wyników przed pierwszym egzaminem. Audyt S6 nie obejmuje kopii post-meczowych pobranych z opóźnieniem > 1 d.

## 20. Rewizja po przeglądzie 2026-12-14

Przegląd: `data/measure_meta_2026-12-14/prereg_review.md`. Wersja przed rewizją:
`data/measure_meta_2026-12-14/meta_prereg_2026-12-14.before_review.md`. Wszystkie odczyty rewizji bez wyników (sekcja 12,
ostatni wiersz). Żadne ustalenie nie zostało odrzucone w całości; trzy przyjęto ze zmianą (powód w kolumnie).

| id | waga | decyzja | co się zmieniło (sekcja) |
|---|---|---|---|
| 1 | BLOCKER | przyjęte | ramię R w każdej rodzinie, Delta = S(R + cecha) - S(R), S(R) - S(baza) osobno; S0 / S4 / placebo wobec R (1, 6, 7, 10, D-M20) |
| 2 | BLOCKER | przyjęte | zamrożenie globalne `freeze_sha`, kolejność egzaminów, zakaz zmian rodzin o wspólnych wynikach (preambuła, 15 G1b / G4, D-M21) |
| 3 | BLOCKER | przyjęte ze zmianą | audyt zrobiony (4.3): pełna lista meczu badanego nie zdaje S6 (piłka 7,5% w warstwie >= 6 h; kosz / hokej lista niepublikowana przed meczem). K_persist z przeglądu (lista dnia ∩ brak w poprzednim meczu, 3,8%) zdaje próg, ale czyta listę meczu badanego, niedostępną w t_b - więc K_persist pierwotne liczone z rekordu **poprzedniego** meczu (pokrywa 83% wersji z przeglądu); poziomy K_build / K_kickoff, S6, t_b (4, 10, 16, D-M7, D-M8, D-M22) |
| 4 | BLOCKER | przyjęte (+ T3) | F2 / F3 egzamin 10-23..12-08, B3 10-01..12-08, okna spalone; F1, F4, F5, F7, F8 `PASS_EXAM_SEEN`; dodatkowo T3 (ustalenie 26 - ta sama miara na wierszach egzaminu); moc przeliczona (3, 8, 9, 10, 12, D-M9) |
| 5 | MAJOR | przyjęte ze zmianą | lista niezmienników od `spec_sha`; między przebiegami tylko (a) poprawność i (b) siatki 18a; **3 przebiegi** na rodzinę (decyzja sesji głównej zamiast 2 z przeglądu); odstępstwa = poprawki G6 przed `freeze_sha`, poluzowanie po spojrzeniu = rodzina opisowa (preambuła, 7, 15 G3 / G6, D-M23) |
| 6 | MAJOR | przyjęte | tabela 18a ze stałymi, siatkami i regułą as-of; prior pozycja x liga as-of zamiast średniej rozwoju (as-of jest ściślejsze i ten sam w rozwoju i egzaminie) |
| 7 | MAJOR | przyjęte | progi na wiersz porównywane z Delta_f / r_f; g_U z faktycznym udziałem kubła s_f (4.1, 7, 9) |
| 8 | MAJOR | przyjęte | definicja c_kubeł, kubeł |eta| dla rodzin wielocechowych, ">= 2%" = minimalny udział jednego kubła (7, 10 P2, 18a) |
| 9 | MAJOR | przyjęte (rozszerzone) | placebo tylko z meczów ściśle wcześniejszych, >= 3 wstecz; dotyczy też dawnych permutacyjnych (8, 11, 13, D-M24) |
| 10 | MAJOR | przyjęte | kontrola bez mechanizmu n/d dla B1, B2, F3, H3, F9; F4 -> `offsides_for` (8) |
| 11 | MAJOR | przyjęte | P7 = różnica prawdziwa - placebo w tych samych replikach; "CI placebo pokrywa 0" tylko dla placebo bez wspólnego składnika; S1 z beta przefitowanym w każdym losowaniu (10, 11) |
| 12 | MAJOR | przyjęte | cechy nieobecności / odpoczynku jako odchylenie od średniej drużyny as-of (B1, B2, H3, C1, H2, B3) (7, 8) |
| 13 | MAJOR | przyjęte | suma kandydata = produkcyjny środek sumy x czynnik stron; test przy x = 0 (6, 13, D-M25) |
| 14 | MAJOR | przyjęte ze zmianą | as-of = stan w t_b (00:00Z dnia meczu piłka / tenis, 05:00Z dnia sofa dla sportów), mecze <= t_b - 3 h (tenis, CS2 - 4 h) - zamiast "start - 6 h" z przeglądu, bo cecha drużyny z meczu tego samego dnia nie jest znana przy budowie; stałe kandydata z rozwoju / as-of (V1 cele płci z rozwoju); test niezmienniczości (4.2, 7, 8, 13, 18a) |
| 15 | MAJOR | przyjęte | G2 obejmuje `score` / `boot` / `placebo` / `fit`; `actual` usuwane z wierszy egzaminu; manifest z md5 surowych źródeł (2, 13, 15) |
| 16 | MAJOR | przyjęte (+ duplikaty) | Q2 taśmuje też 12 rodzin `marginal.pkl`, próba 5 dni, zgodność środków 1e-9, `code_sha` obu taśm; dodatkowo deduplikacja podwójnych wywołań (2, 6, 14, D-M18, D-M26) |
| 17 | MAJOR | przyjęte (z korektą) | liczności przeliczone bez wyników (3, 9, 19). Korekta przeglądu: 135 134 wierszy `corners_for` to faktyczna liczba w egzaminie, ale każda strona jest zapisana dwa razy (67 567 stron); liczby F8 / F9 (~115 tys.) i F10 (~70 tys. / ~29 tys.) były błędne - F10 gole 0,31, rożne 0,86 n_wym |
| 18 | MAJOR | przyjęte | "mecz o nic" i teren neutralny usunięte z V2; wiersz w 17 (8.6, 17) |
| 19 | MAJOR | przyjęte | wniosek i przełącznik tylko dla populacji pokrytej; warstwy pokrycia w P5 (1, 5, 10, 16) |
| 20 | MINOR | przyjęte | połowy = podział w medianie startów (3, 10, 13) |
| 21 | MINOR | przyjęte | S0 i S4 tym samym `cluster_boot` co P1 (4.1, 10) |
| 22 | MINOR | przyjęte | seed=0 przekazywany jawnie; P7 na tych samych wagach co P1 (10, 13) |
| 23 | MINOR | przyjęte | łączenie F5+F7: jeden egzamin, F7 p = 1, F5 sama nie egzaminowana (10 S5, D-M10) |
| 24 | MINOR | przyjęte | termin 2027-02-28 (10 P1, D-M1) |
| 25 | MINOR | przyjęte | C1 jako logistyczna z offsetem i składnikiem chg · logit p, tau 0,10; T2 / T3 jedyny parametr z siatki 18a (7, 8.4, 8.5, 18a) |
| 26 | MINOR | przyjęte (zaostrzone dla T3) | wiersze G5: audyt 10-13 tenisa, L4 T41 / C01-C04; T3 dostaje `PASS_EXAM_SEEN` (ta sama miara); L4 (miara wobec ceny) - tylko ujawnienie, także nakładanie z oknem B3 (8.4, 12) |
| 27 | MINOR | przyjęte | trzy tematy dopisane do 17 z powodem; `goals_for` jako wiersze opisowe F5 / F6; m = 25 bez zmian (8.1, 17) |
| 28 | MINOR | przyjęte | składnik V2 < 2% wierszy egzaminu (`counts.json`) usuwany przed `freeze_sha` (8.6, 18a) |
| 29 | MINOR | przyjęte | brak propozycji przełącznika z F1, F5, F7, F8, F9, F10 przed werdyktem toru A (16) |
| 30 | MINOR | przyjęte | snapshot H1 <= start - 10 min; brak dopasowania nazwy = brak K (8.2) |
| 31 | MINOR | przyjęte | starter spoza K-XI: S_dziś z K-XI, flaga `k_xi_miss=1`, warstwa P5 (8.1, 10) |
