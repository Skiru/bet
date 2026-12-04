# Dogrywka w rozliczeniu piłki: 90 minut (2026-12-04)

Decyzja operatora z 2026-12-04: liczniki meczu z dogrywką rozliczamy za 90 minut, tak jak Superbet.
Wcześniej zostawały bez oceny (`EVENT_NOT_FINISHED`). To poprawka poprawności, działa od razu
(`metrics.regulation_statistic`, `metrics.regulation_cards_points`). Nie zmienia tego, co się drukuje.

## Co jest w danych (cache, tylko odczyt)

- Od 2026-06-01 w cache jest 2396 meczów piłkarskich z kodem 110 (AET) / 120 (AP). Dogrywkę
  rozegrało 1951 z nich (`played_extra_time`). Z tych 1951 meczów 1440 nie ma `/statistics`
  w cache. 434 mają tylko okres ALL, 77 mają okresy ALL / 1ST / 2ND / ET1 (/ ET2).
- Żaden mecz z dogrywką nie ma połów bez okresu dogrywki. Gdy Sofascore dzieli statystyki,
  wydziela też ET1 / ET2, a ALL to suma wszystkich okresów. ALL = 1ST + 2ND + ET1 + ET2 na stronę
  meczu (77 meczów, 154 strony):

  | klucz | zgodne / strony |
  |---|---|
  | rożne | 153/154 |
  | faule | 154/154 |
  | strzały | 153/154 |
  | strzały celne | 147/154 |
  | spalone | 153/154 |
  | wrzuty | 153/154 |
  | wybicia od bramki | 154/154 |
  | obrony | 144/154 |
  | odbiory | 152/154 |
  | żółte kartki | 141/154 |

- Kartki w zdarzeniach: `time` > 90 to dogrywka. Doliczony czas drugiej połowy ma `time` 90 i
  `addedTime` N. W tych 77 meczach 145 z 446 kartek padło w dogrywce. Żółte z `time` <= 90
  zgadzają się z 1ST + 2ND na 137 ze 154 stron. Tyle samo zgodności daje cały mecz z ALL.
- Ile dogrywka dodaje do ALL (średnia suma meczu, 120 minut wobec 90): rożne 13,4 wobec 9,5
  (×1,41), faule ×1,34, strzały ×1,38, celne ×1,37, spalone ×1,35, obrony ×1,32, wrzuty ×1,33,
  wybicia ×1,38, odbiory ×1,34, punkty kartkowe ×1,54.

## Ocena po zmianie (SETTLE i regrade)

| rodzina | po dogrywce |
|---|---|
| rożne, faule, spalone, strzały, strzały celne, obrony, wrzuty, wybicia od bramki, odbiory (suma, drużyna, połowy, pochodne: oba powyżej / najwięcej / handicap) | 1ST + 2ND; połowa ze swojego okresu. Wymaga ET1 / ET2 w statystykach i 1ST + 2ND + ET = ALL dla klucza. Bez tego: `INTERNAL_INCONSISTENT`. Same ALL: `EVENT_NOT_FINISHED`. |
| punkty kartkowe (mecz, połowy), czerwone, karne | Tylko czas regulaminowy, `time` <= 90. Kartka zawodnika bez minuty daje `CARD_HALF_UNKNOWN`. |
| gole, wyniki, połowy goli | Bez zmian, `normaltime`. |
| xG | Bez zmian, `EVENT_NOT_FINISHED`. |
| zawodnicy | Bez zmian: cały mecz ze składów. Nie ma statystyk zawodnika na okres. To znana luka: po dogrywce zakład na zawodnika jest liczony za 120 minut. |
| próbki, rating, replay | Bez zmian. Zob. niżej. |

## Pominięte rozliczenia 09-01..12-03 i ich regrade

- Pliki `07_settle_skips.json` zawierają 4066 wierszy `*:EVENT_NOT_FINISHED` w 124 meczach.
  Najwięcej: rożne drużyny 1085, rożne suma 1004, rożne 1. połowy 356, punkty kartkowe drużyny 252.
- `regrade_settled.py --extra-time --apply --from 2026-09-01 --to 2026-12-03` ocenił
  2078 wierszy (log `runs/sofa/regrade_20261204T181025Z.json`):
  - 1966 z meczów z dogrywką: 969 wygranych, 997 przegranych;
  - 112 z meczów, które poszły od razu na karne (dni 09-20..10-03, sprzed poprawki z 10-12).
    Żaden z nich nie był na kuponie.
- Do bazy trafiło 2057 wierszy, a 21 do `07_settled_printed.json` (10-28, 10-29).
- Nogi kuponu: 171 dostało ocenę, 134 wygrane i 37 przegranych. Wszystkie z meczów z dogrywką,
  w dniach 10-28..12-03.
- Dziennik (`record_results.py` dla 10 dni z nowymi nogami, potem `audit_ledger.py
  --from 2026-09-01 --to 2026-12-03`: wyjście 0, bez `MISMATCH`): kupon +168 rozliczonych
  pozycji (133 W / 35 L), usunięte przez odczyty +3 (1 W / 2 L).
- Nogi kuponu nadal bez oceny: 80 `EVENT_NOT_FINISHED` (statystyki tylko ALL),
  12 zwrotów DNB, 2 `NO_HALF_TIME_SCORE`, 1 `STAT_KEY_ABSENT`, 1 zawodnik.

## Próbki i historia: czy ALL meczu z dogrywką zawyża liczniki

- SAMPLES 2026-12-04 (`03_samples.json`): z meczów z dogrywką pochodzi 94 z 51 971 obserwacji
  drużyn. Są to tylko gole, z `normaltime`, więc poprawne. Liczniki z tych meczów są odrzucane
  (`EVENT_NOT_FINISHED`), więc żaden nie wchodzi zawyżony.
- Obserwacje zawodników: 146 z 37 244 (0,39%), w tym 65 z ponad 90 minutami gry.
- Rating piłkarski pomija te mecze w całości (`football_rating._stats_values`).
- Replay z cache (`calibrate_from_cache.match_values`) czyta ALL i wszystkie kartki. Dotyczy to
  511 z 49 049 meczów ze statystykami od 06-01 (1,04%), zawyżonych o 32-54%. Średnia rodziny
  rośnie o ok. 0,4-0,5%.
- **Werdykt: zmiana nie jest istotna. Przełącznik nie został dodany.** SAMPLES ani SHEET tego
  nie czytają. Przy następnym reficie warto zdecydować, czy replay ma pomijać te mecze jak SAMPLES.

## Czego nie sprawdzono

- Samego rozliczenia Superbetu dla tych nóg. Zasada „90 minut” pochodzi z regulaminu (5.D.3a) i
  komunikatu 06/2022, nie z historii zakładów.
- Czy ponowne pobranie statystyk dałoby połowy 434 meczom z samym ALL. Nie było zapytań do sieci.
- Czy Superbet liczy zakłady na zawodników za 90 minut.

Skrypty: `data/stat_2026-12-04/extra_time/` (`m1_skips.py` .. `m6_history.py`,
`build_evidence.py`). Dowód testów: `docs/sofa/evidence/extra_time_2026-12-04.json`. Testy:
`tests/sofa/test_settle_extra_time.py`.
