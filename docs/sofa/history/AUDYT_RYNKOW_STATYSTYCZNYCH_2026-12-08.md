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

## Kompletność statystyk

- Piłka: 722 mecze bez statystyk zapytane ponownie (`refetch_provisional_stats.py`),
  odzyskane 10, 0 × 403. 20 próbek na żywo: luki są po stronie źródła
  (FA Cup, U19, Ligue 2 gr. 2, puchary hrabstw, ligi z samymi kartkami);
  ~430 meczów ma niepełny zestaw kluczy, bo liga publikuje mniej statystyk.
- Backfill wszystkich sportów (`backfill_driver.py --preset stats`, rok,
  porcje 7 min, `runs/sofa/backfill/stats_2026-12-08.log`) ruszył 16:26Z.
  Suchy przebieg (120 dni): koszykówka 551 statystyk + 530 składów,
  siatkówka 176 + 76, hokej 152 + 11, piłka 624 mecze (1248 zapytań).
  Wynik dopisuje się w logu drivera; 403 = stop i zgłoszenie.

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

## Otwarte (zmierzone, nie ruszone)

- Gracze: asysty / spalone / celne / strzały - shrink centrum jak tackles.
- Koszykówka: liczniki nie sięgają 0,70; statystyki drużyn nie pobierane
  przez SHADOW (0/307), NCAA box score graczy 0/81.
- CS2: stawka bazowa rund mapy 1; siatkówka: punkty 1. seta; tenis: człon
  przeciwnika w centrum gracza.
- `MODEL_ABOVE_OWN_SAMPLE` tnie dobre nogi (CUT_GOOD_LEGS); `ODDS_TOO_LOW`
  niejednoznaczne.
- FIXTURE_CHECK ufa zapisanemu payloadowi „finished” (ryzyko resztkowe).
