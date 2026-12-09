# Audyt rynków statystycznych - 2026-12-08 (dzień mieszany)

Zgoda operatora 12-08 ~14:45Z: zmierzyć, poprawić, przetestować, sprawdzić
E2E, włączyć od dziś i przebudować kupon; most i backfill dozwolone. Zakres:
rynki statystyczne każdego sportu (nie tylko Man City).

## Co weszło (przełączniki, dzień 12-08 mieszany, grupa księgi „12-08 mieszany”, od 12-09 „od 12-09”)

| przełącznik | od (UTC) | co robi | dowód |
|---|---|---|---|
| `TEAM_SHAPE_GATES` THIN_SAMPLE_FOR_BUILDER | 12-08 15:00Z | 5 rynków drużynowych piłki (rożne, rożne 1./2. poł., strzały, celne) drukuje od 8 wartości próbki zamiast 10 | `docs/sofa/evidence/shape_gates_team_2026-12-08.md` |
| `TEAM_SHAPE_GATES` LINE_BEYOND_SAMPLE / MODE_LOSES | 12-08 15:20Z | 19 kluczy piłki / tenisa, które przeszły pomiar (PASS), nie są już cięte przez bramki kształtu | jw. |
| `EXTRA_TIME_SAMPLES` | 12-08 15:20Z | mecze po dogrywce / karnych wchodzą do próbek piłki na swoich 90 minutach (1ST + 2ND), tak jak je rozlicza SETTLE | `tests/sofa/test_extra_time_samples.py` |

Noga, której bramka została zdjęta, nosi `team_shape_rule` i nie wchodzi do
buildera. Klucze z pomiarem NOT_PASSED zostają cięte: `saves_for` (−3,4 pp)
i `cards_points_for` (−2,7 pp). Dlatego **Man City obronione poniżej 6.5
nadal jest odrzucane `LINE_BEYOND_SAMPLE`** - to decyzja pomiaru, nie dziura.

## Poprawki błędów (od razu, z testem)

- `634bd03d` RESOLVE: pobrany wcześniej `/event`, który przeczy znalezionemu
  meczowi (zegar > 15 min albo „finished” przy „notstarted”), jest pytany
  ponownie. Millwall - Sheffield Utd (16391301) wisiał na payloadzie z 11-13
  i cały mecz był NO_PRICE; po przebudowie ma 50 pozycji na kuponie.
- `f0090c74` przebudowa: drugi test wieku cen tuż przed FIXTURE_CHECK /
  CONFIDENCE (`rebuild_plan.offer_before_confidence`). Przebudowa z 15:33Z
  (SAMPLES + SHEET 89 meczów, 35 min) dała CONFIDENCE o 16:11Z na cenach
  starszych niż limit: 29 531 wierszy `STALE_PRICE`, nogi tylko w 7 meczach.
  Kolejna przebudowa (16:2xZ, świeży OFFER) to naprawiła; od teraz robi to
  sama.

- `824787c2` SPORT_IDENTITY: jedno 403 przerywało przebieg i reszta
  meczów wychodziła BRIDGE_ABORTED do następnego przebiegu pętli. Teraz te
  mecze są pytane jeszcze raz po 120 s (`ABORT_RETRY_WAIT_S`);
  `sport_fixtures.json` zapisuje `aborted_then_retried`.

## Kompletność statystyk

- Piłka: 722 mecze bez statystyk zapytane ponownie (`refetch_provisional_stats.py`),
  odzyskane 10, 0 × 403. 20 próbek na żywo: luki są po stronie źródła
  (FA Cup, U19, Ligue 2 gr. 2, puchary hrabstw, ligi z samymi kartkami);
  ~430 meczów ma niepełny zestaw kluczy, bo liga publikuje mniej statystyk.
- Backfill wszystkich sportów za rok (`backfill_driver.py`, plan
  `runs/sofa/backfill/plan_coupon_first_2026-12-08.json`, log
  `runs/sofa/backfill/stats_2026-12-08.log`), 16:26Z 12-08 - noc 12-09:

  | etap | zapytane mecze | ze statystykami | bez (404) | składy / bez | błędy (403) |
  |---|---|---|---|---|---|
  | hokej staty + składy | 1183 | 496 | 687 | 134 / 191 | 0 |
  | siatkówka staty + składy | 2232 | 730 | 1485 | 111 / 654 | 0 |
  | piłka staty + incydenty | 7946 | 3365 | 4581 | - | 23 |
  | piłka składy | 1057 | - | - | 784 / 273 | 0 |
  | tenis staty | 6809 | 5397 | 1412 | - | 8 |
  | koszykówka staty + składy | 14 329 | 11 662 | 2 492 | 11 036 / 2 647 | 22 |

  Rozgrywki, które po 25 pytaniach nie dały ani jednej statystyki, są
  pomijane (`skipped_barren`) - ta sama przewidywana odpowiedź co w SAMPLES,
  bez zapisu w bazie. Odrzucenie (403) niczego nie zapisuje (NULL zostaje
  „niezapytany”), więc mecz wraca w następnej porcji: z 21 meczów piłki
  odrzuconych 403 wszystkie mają dziś odpowiedź (statystyki albo 404 po
  ponownym pytaniu, np. Slovenian Junior League 15269652: 403 o 21:55Z,
  404 o 22:19Z). Dwa mecze ITF Kuala Lumpur (17521609, 17521623) dostały
  403 dwa razy; sprawdzone ręcznie - dziś 404, nie blokada meczu.
- Koszykówka - NCAA Men (rozgrywka 648) to zbiorcza lista sezonu: mecze z
  drużyną NCAA D1 mają statystyki (339 z 342 zapytanych), mecze dwóch
  drużyn spoza D1 nie mają (0 z 1150). Reguła „rozgrywka bez statystyk”
  nie odcina jej (są trafienia), a driver w każdej porcji odpuszczał ją po
  25 pustych odpowiedziach - 29 meczów na porcję. Driver zatrzymany 02:2xZ
  12-09; jednorazowy przebieg tylko meczów z drużyną D1 i wszystkich innych
  rozgrywek: 116 meczów, 113 ze statystykami, 112 ze składami, 0 × 403.
  Zostaje 2169 meczów dwóch drużyn spoza D1 - nie pytane (otwarte niżej).
- Suchy przebieg po wszystkim (rok): piłka 0 celów (49 rozgrywek bez
  statystyk pominiętych), tenis 0; hokej 131 i siatkówka 77 meczów
  zakończonych po wieczornym przebiegu (okno 6 h) - hokej dociągnięty
  (68 ze statystykami), siatkówka po 403 o 02:55Z ponowiona o 03:18Z
  (76 meczów, 31 ze statystykami, 0 × 403); piłka: składy 2 z 2 (potem 1
  nowy cel - mecz, który właśnie przekroczył okno 6 h).
- Każdy mecz odrzucony 403 ma odpowiedź: 26 statystyk, 6 składów, 8
  incydentów; ostatnia odpowiedź w `run.log.jsonl` po 403 to 200 albo
  404. Trzy mecze ESKA Cup (koszykówka, wrzesień: 17049456 statystyki,
  16941413 / 16941415 składy) nie wróciły w porcjach (rozgrywka bez danych
  na tej trasie) - zapytane ręcznie 12-09, 404, zapisane jak w backfillu.
- 403 (55 odpowiedzi 12-08/09 w `runs/sofa/run.log.jsonl`): serie przy
  długim backfillu na pełnej szerokości (17:24, 18:29, 19:00, 19:59, 21:01,
  21:29, 21:55, 22:30, 23:12Z) - każda zgłoszona, driver czekał 15 min
  (breaker), dwa razy operator odświeżył karty mostu. Pojedyncze 403 na
  `/odds/1/all` (16867229, 16824354, 16594000) to pętla testu papierowego
  handicapu koszykówki - nie kupon.
- Nic nie zgubione przez 403 (sprawdzone): SPORT_IDENTITY przerwane 403
  o 18:02Z i 18:32Z - po ponownym przebiegu odzyskany Pinhalense - Flamengo,
  reszta to braki źródła (NOT_ON_SOFASCORE / TEAM_UNRESOLVED / brak w
  liście). Tablica: 531 pozycji Superbetu, 509 meczów, 13 tenisowych bez
  odpowiednika - sprawdzone na żywo, tych graczy nie ma w terminarzu
  Sofascore. FIXTURE_CHECK po 403 o 00:01Z 12-09 powtórzony: 380
  sprawdzonych, 0 niezweryfikowanych.
- Luki NO_STATISTICS w próbkach piłki 12-08 (przed backfillem): 1112
  przeszłych meczów; 937 ma dziś statystyki (39 dociągniętych tej nocy,
  898 miało je wcześniej - tam brakuje tylko jednej metryki, np. rożnych
  1. połowy, liga ich nie publikuje), 175 to prawdziwe 404 (36 zapytanych
  ponownie tej nocy).

## Wpływ na dzień (przed przebudową ET vs po przebudowie na świeżych cenach)

Migawka „przed”: `data/stat_audit_2026-12-08/before_et/`.

- Próbki: 509 meczów (było 494), 90 z markerem `extra_time_samples`.
  122 pary (mecz, metryka) urosły (średnio +1,03 wartości, łącznie +126),
  0 skurczonych; najczęściej rożne (całość / 1. poł. / drużyny), kartki,
  spalone, celne strzały. 89 par przekroczyło 10 wartości po mniejszej stronie.
- 08_confidence: 2937 nóg (było 2796), 227 nowych, 86 zniknęło; pewność
  zmieniona na 70 nogach, średnio +0,006 (41 w górę, 29 w dół).
- Kupon: 3204 pojedyncze (było 3058), 202 nowe / 56 zniknęło. Przyczyny
  nowych: 167 ruch cen i FIXTURE_CHECK, 18 bezpośrednio z urośniętej próbki
  (np. Barcelona - Man City spalone, celne strzały, rożne 2. poł. City;
  Man Utd - Lipsk celne strzały, spalone), 17 inne metryki tych samych
  meczów. Zniknęło 5 nóg z urośniętą próbką (m.in. rożne 2. poł. Man Utd -
  Lipsk), reszta to ceny.
- AUDIT_VARIANTS findings=0; iCloud pdf + html równe lokalnym (md5);
  `day_status.py` WARN tylko `clv` (6 z 764 nóg bez ceny zamknięcia).

Po backfillu (12-09 00:0xZ; migawka `data/stat_audit_2026-12-08/before_backfill/`):
otwarte zostało 39 meczów tenisa (piłka już zaczęta). SAMPLES / SHEET
`--event-ids` dla nich: 148 par (mecz, metryka) bez zmiany długości, 14
nowych metryk z próbką (głównie `sets_total`); backfill tenisa dociągał
statystyki serwisu, a rynki serwisowe są wyłączone. Przebudowa: pierwsza
przerwana 403 w FIXTURE_CHECK (00:01Z), druga czysta - 380 sprawdzonych, 0
niezweryfikowanych; kupon 3275 pojedynczych (było 3278: 3 nogi hokeja
zniknęły po ruchu cen), nogi tych 39 meczów są poza oknem dnia (19);
AUDIT_VARIANTS 0, iCloud pdf + html równe lokalnym (md5), `day_status`
WARN tylko `clv` i `identity` (CS2 59%, BRIDGE_ABORTED 2 - mecze już
rozegrane). Pełny efekt piłki i koszykówki zobaczy budowa 12-09 (SAMPLES
od zera na pełnej historii).

## Otwarte (zmierzone, nie ruszone)

- Gracze: asysty / spalone / celne / strzały - shrink centrum jak tackles.
- Koszykówka: liczniki nie sięgają 0,70; statystyki drużyn nie pobierane
  przez SHADOW (0/307), NCAA box score graczy 0/81.
- CS2: stawka bazowa rund mapy 1; siatkówka: punkty 1. seta; tenis: człon
  przeciwnika w centrum gracza.
- `MODEL_ABOVE_OWN_SAMPLE` tnie dobre nogi (CUT_GOOD_LEGS); `ODDS_TOO_LOW`
  niejednoznaczne.
- FIXTURE_CHECK ufa zapisanemu payloadowi „finished” (ryzyko resztkowe).
- Backfill: rozgrywka mieszana (NCAA Men 648) - reguła pustych rozgrywek
  działa per rozgrywka, nie per drużyna; 2169 meczów dwóch drużyn spoza D1
  niepytanych. Podejrzenie (2 przypadki): porcje startujące o :25 / :55
  dostają 403 od razu - wtedy też pętla testu papierowego handicapu
  koszykówki pyta `/odds/1/all`; jej pierwsze zapytanie dostaje 403 bez
  ruchu w poprzedniej minucie, więc to nie ona wywołuje odmowę.
