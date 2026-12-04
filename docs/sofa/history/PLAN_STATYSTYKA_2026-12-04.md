# Plan 2026-12-04: najpierw statystyka — każdy sport, rynek i etap

Operator 2026-12-04 ~13:30Z: „CORE REGUŁĄ REPO: ULTRA MOCNA ANALIZA STATYSTYK, TRENDÓW,
PRZEWIDYWANIE RYNKÓW STATYSTYCZNYCH” oraz „zaplanuj jak poprawić wszystkie punkty,
zweryfikować e2e, przetestować i włączyć już dzisiaj … każdy sport i rynek oraz element
pipeline łącznie z flow agentów”.

Reguła wpisana do `CLAUDE.md` („Core rule”) i do skilla `sofa-pipeline` (agenci nie czytają
CLAUDE.md). Poprawkę ocenia się jakością prognozy samej statystyki względem wyniku, poza próbą;
cena, podatek i ROI są drugorzędne. Twarde reguły bez zmian (cena warunkuje druk, brak kursu
AKO / buildera, brak stawek).

## Bramka „lepsze” (jedna dla wszystkich strumieni)

- poza próbą (krok po kroku po dniach albo dev / hold-out po dacie), przedziały 95% bootstrapem
  po meczach;
- log loss (lub log score rozkładu liczby) lepszy z przedziałem nieobejmującym zera;
- kalibracja w strefie druku (pewność ≥ 0,70; 0,60 przy `floor_rule`) nie gorsza o > 1 pp;
- żadna rodzina gorsza poza swoim przedziałem; zakres tylko z pomiaru, nigdy z nazwy.

Co nie przejdzie bramki, nie jest włączane — opisane w raporcie z liczbami.

## Strumienie (start 13:40Z, równolegle; pomiary tylko do odczytu)

| # | strumień | punkt | co | wynik |
|---|---|---|---|---|
| W1 | `conf_info` | 1 | gdzie pewność gubi informację modelu (faule, najwięcej kartek, strzały, rożne; koszykówka sumy, przechwyty) i najmniejsza zmiana, która ją zachowa przy „cena tylko obniża” | przełącznik w CONFIDENCE / dowodach linii |
| W2 | `trends_football` | 2 | okno próbki (6–20) i waga ostatnich meczów w rodzinach liczbowych piłki; czy p przez zainstalowaną krzywą zostaje skalibrowane | przełącznik SAMPLES / SHEET (+ ewentualny refit kluczy) |
| W3 | `sports_data` | 4 | luki danych: łączenie siatkówki 32%, strzały hokeja, statystyki koszykówki / tenisa / CS2; usterki rozliczeń | poprawki poprawności (od razu), backfille |
| W4 | `sports_models` | 4 | najsłabsze miejsca estymatorów hokeja, koszykówki, siatkówki, CS2, tenisa; luki kalibracji w strefie druku; pamięć / okno | przełączniki sportów |
| W5 | `nba_players` | 5 | ponowny pomiar modelu zawodników NBA (sezon 2026-27) | przełącznik / nic |
| W6 | `grading` | 3 | zgodność naszych rozliczeń (Sofascore) z rozliczeniem Superbetu; wybicia, wrzuty | poprawka rozliczenia albo prośba do operatora o jego rozliczenia |
| W7 | `agents` | flow | blok `forecast` liczony kodem w dossier / read_set (prognoza w jednostkach rynku, próbka, trend 5 / 10 / sezon, k/n, dom / wyjazd, sędzia); analitycy zaczynają od niego; weryfikator sprawdza | kod + kontrakty + testy |

Skrypty i wyniki: `data/stat_2026-12-04/<strumień>/`; notatki: `docs/sofa/evidence/statystyka_2026-12-04/<strumień>.md`.

## Włączenie dziś (to, co przejdzie bramkę)

1. Każda zmiana druku dostaje przełącznik w `bet.sofa.epochs` z dokładnym czasem UTC (operator
   przesunął go na dziś) i znacznik na wierszu, żeby `rebuild_plan.py` widział, kiedy przeliczyć
   SHEET / SAMPLES (rebuild_plan 1c dla przełącznika próbek).
2. Krzywe: zmiana p_central idzie bez refitu tylko wtedy, gdy pomiar pokaże kalibrację przez
   zainstalowaną krzywą; inaczej refit kluczy na kopii bazy (`VACUUM INTO`, `--without-db-backup`),
   staged `.next.2026-12-04.json` z `effective_from` = czas włączenia, `install` po `tests/sofa`.
3. Testy w `tests/sofa/` dla każdej zmiany, rejestr testów, cztery bramki przed commitem.
4. E2E: `rebuild_day.py --date 2026-12-04 --dry-run`, potem przebudowa; nogi wydrukowane przed
   włączeniem zostają zablokowane; `day_status.py`, audyty, kopia iCloud (md5).
5. Ledger: dzień 2026-12-04 mieszany — grupa „12-04 mieszany”, od 2026-12-05 nowa grupa
   (`audit_ledger.EPOCH_GROUPS`, model-state.md (f)).
6. `model-state.md` (sekcja a), `coupon-rules.md`, CLAUDE.md (skrót), raport w `docs/sofa/history/`.

## Czego dziś się nie da (z góry)

- Rozliczenie vs Superbet (W6) bez rozliczeń operatora z Superbetu — jeśli nie ma źródła po
  stronie Superbetu, potrzebna lista jego zakładów na tych rynkach.
- Backfille historii (W3) to godziny mostu (~11,7 zapytań/s); idą w tle, krótkimi partiami.
- Pełny refit wszystkich krzywych (121,9 mln wierszy, godziny, ryzyko OOM) — tylko klucze,
  których dotyczy zmiana.

## Postęp (aktualizowany)

- **W6 rozliczenia — zrobione (~14:00–14:20Z).** Błędu rozliczenia nie ma. Superbet (`metadata`
  zakończonego meczu, Betradar) potwierdza nasze oceny: rożne 96,4% zgodnych liczb na 1 769
  meczach (zmienia się 0,32% ocen), punkty kartek 94,5% na 759, gole 99,6%. Wrzuty / wybicia:
  linia Superbetu w lidze krajowej trafiona (±0,03), w pucharach UEFA wrzuty −0,155 [−0,236;
  −0,074] — cena Superbetu, nie nasze liczenie. Otwarte: Superbet rozlicza statystyki z 90 min
  także po dogrywce (my nie rozliczamy, ~1,2% meczów); przerwany mecz (decyzja operatora z
  10-13). Notatka `docs/sofa/evidence/statystyka_2026-12-04/grading.md`.
- **W7 flow agentów — zrobione, sprawdzone.** Blok `forecast` (`src/bet/sofa/leg_forecast.py`)
  w read_set / build_slip; kontrakty analityków („Prognoza:” po „W skrócie”), weryfikator
  („PROGNOZA ROZBIEŻNA” = notatka), `report_check` od raportów 2026-12-05. Sprawdzone
  ręcznie na nodze Kolding IF – Esbjerg FB (k/n 15/18 = `sample_hit_rate`); bramki czyste.
- **W3 dane sportów — zrobione.** 32% łączenia siatkówki to **błąd skryptu etapu 0**
  (`e0.py`: `line` None → NaN w DataFrame, klucz None ≠ NaN — wypadały wszystkie rynki bez linii;
  glob pomijał 10-31). Prawdziwe łączenie: hokej 94,7%, koszykówka 83,7%, siatkówka 85,8%,
  CS2 85,4%. Po poprawce siatkówka `winner` (surowe 3,71 vs pewność 0,59) i `set_winner`
  (1,93 vs 0,73) gubią informację — wniosek etapu 0 „nic do odzyskania” był błędny dla rynków
  bez linii. Brak usterki pipeline'u. Strzały hokeja tylko w 6 ligach (źródło); koszykówka:
  statystyki meczu dla 80% wycenianych meczów (BB_PACE mierzalne dziś).
- **W1 pewność — zrobione, przełącznika nie ma.** Strata informacji z etapu 0 siedzi w dolnym
  koszyku krzywej (p < 0,60, 62–99% wierszy tych rodzin), czyli w wierszach odrzucanych
  `CATCH_ALL_BUCKET`, które i tak nie drukują. Poza próbą (11-10..12-03) surowe p ponad cenę jest
  istotne tylko w spalonych (+4,77 [+1,26; +7,95]) i faulach zawodników NBA. W strefie druku
  żadna z 55 rodzin nie obiecuje ponad wynik. Żaden kandydat nie przeszedł bramki.
  **Wniosek statystyczny:** surowe p za pewne (rozkład za wąski) w faulach (nachylenie 0,55),
  koszykówce: suma drużyny 0,36, suma meczu 0,71, kwarty 0,64, tenis gemy 0,71 — przekazane
  do W2 / W4 jako pomiar szerokości rozkładu. Notatka `conf_info.md`.
- **W2 trendy piłka — przechodzi bramkę, wdrażane (`window_impl`, od 14:10Z).** Dłuższa próbka
  drużyny z wagą malejącą (do 40 meczów, połowa wagi po 10–20 meczach) zamiast 10 równych:
  rożne mecz −28,6 [−37,2; −18,7] ×1e-4 nat / wiersz na hold-out 06-01..12-03 (34 183 mecze),
  Brier na liniach Superbetu −5,4 [−7,1; −3,5] ×1e-4; rożne 1. / 2. połowa, punkty kartek
  (mecz, drużyna), spalone (mecz), strzały celne 1. połowa. Kalibracja ≥ 0,70 przez zainstalowaną
  krzywą bez zmian (≤ 0,16 pp) — bez refitu. Faule i strzały (mecz) gorsze — bez zmian; waga
  ostatnich meczów w oknie 10 nigdy nie pomaga. UEFA: brak obciążenia naszej prognozy.
  Faule: od września poziom ligowy spadł (estymator +0,35 faula za wysoko) — następny pomiar:
  próbka względem bieżącej średniej ligi.
