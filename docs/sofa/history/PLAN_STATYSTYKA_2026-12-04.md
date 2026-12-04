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
- **W5 zawodnicy NBA — przechodzi bramkę, wdrażane (`nba_impl`, od 14:30Z).** 319 meczów sezonu
  2026-27, 60 530 rozliczonych linii Superbetu. Średnia prognozy bez obciążenia; p za pewne na
  liniach Superbetu (0,735 obiecane vs 0,573 w 0,7–0,8), bo linia niesie wiadomości o składzie.
  Zmiana tylko dla NBA: tempo zdobywania z wagą ostatnich meczów (połowa wagi po 20), minuty z
  połową wagi po 3 meczach (było 5), mnożnik przy meczu dzień po dniu (OVER trafia +5,05 pp
  [+2,7; +7,5] ponad model). Łącznie log loss na liniach Superbetu −3,02 [−4,10; −1,94] ×1e-3,
  historia −7,03 [−8,69; −5,07] ×1e-3; żadna z 19 statystyk gorsza. Odrzucone: osobna
  kalibracja NBA, krzywa historii dla zawodników. Na kupon dziś nie wpływa (żaden klucz nie
  dochodzi do 0,70) — poprawa samej prognozy.
- **Faule — kandydat do sprawdzenia.** Przyciągnięcie centrum fauli do średniej ligi (b = 0,85)
  −28,8 [−37,4; −19,1] na hold-out; diagnostyka kalibracji w logu wygląda na liczoną dla starego
  centrum — przeliczana, zanim cokolwiek się włączy.
- **Commit `eeeab330`:** reguła rdzenia, blok `forecast`, kontrakty agentów, plan.
- **Korekta W2 (~14:45Z).** Pomiar okna ściągał centrum do adaptacyjnej średniej ligi z
  RatingBook, a SHEET ściąga do statycznego `config/sofa_league_baselines.json` (dopasowany 10-17
  na danych do 10-16, `run_sheet.py:466`). Przeliczone ze statycznym celem, na czystym oknie
  10-17..12-03: przechodzą tylko punkty kartek drużyny (−18,9 [−25,9; −11,2]), rożne 1. połowa
  (−30,8 [−61,5; −0,2]) i faule 1. połowa (−27,2 [−45,6; −11,2], rozproszenie niezainstalowane).
  Rożne mecz: okno pomaga (−11,5 vs EQ10t), ale K 40 ciągnie do starego celu i zysk znika.
  **Faule:** od 10-17 zawyżamy faule w meczu o +1,31 na mecz, krzywa obiecuje za dużo
  (−1,36 pp mecz, −2,12 pp drużyna przy ≥ 0,70) — przestarzała średnia ligi.
  **Decyzja:** okno nie idzie na żywo samo. Mierzona bieżąca średnia ligi jako cel ściągania
  (wszystkie rodziny); okno włączane razem z nią, z K / W dobranymi pod ten cel, jeśli przejdzie.
- **Usterka danych: faule (~14:25Z).** Od połowy października w 21 rozgrywkach Sofascore podaje
  niepełne faule (27,5 → 11,6 na mecz; 9386 do 1,0) przy niezmienionych rożnych, strzałach,
  kartkach. To w dużej części „spadek poziomu fauli”: bez tych rozgrywek zawyżenie fouls_total
  +1,31 → +0,70, luka ≥ 0,70 −1,36 → −0,43 pp. **Poprawka poprawności** (`fouls_feed`): reguła
  „niepełny feed” dla fauli w ścieżce `metrics.zero_pair_not_recorded` (jak rożne, clause c),
  z pomiarem precyzji i testem; potem ponowny pomiar fauli.
- **Bieżąca średnia ligi zamiast statycznej:** sama pomaga tylko faulom; z oknem pomaga rożnym
  (mecz −26,9, 1. połowa −45,9 na czystym oknie). Ostateczny przepis na rodzinę (okno + cel
  statyczny / bieżący, wybór na dev, ocena na czystym oknie z przedziałami) → jeden przełącznik
  „przepis centrum” (`window_impl`).
- **Ostateczny przepis centrum (~14:45Z) — 5 rodzin drużynowych, cel statyczny**, czyste okno
  10-17..12-03 vs obecny: rożne drużyny 1. połowa −31,5 [−51,0; −12,5], 2. połowa −15,2
  [−27,4; −2,5], punkty kartek drużyny −18,9 [−26,2; −11,2], strzały drużyny −5,0 [−9,6; −0,2],
  spalone drużyny −14,6 [−20,4; −9,1]; luka ≥ 0,70 zmienia się o ≤ 0,13 pp. Zysk to głównie
  dostrojone K / W (siła ściągania i waga ratingu); samo okno pomaga istotnie w kartkach drużyny
  (−10,1 [−15,3; −4,3]) i spalonych (−1,4). Bieżąca średnia ligi nie wygrała w żadnej rodzinie
  (dev uprzywilejowuje plik statyczny — przeciek do 10-16). Wszystkie sumy meczu, faule, strzały
  celne, rożne drużyny (mecz) — bez zmian.
- **NBA forma zawodników — WŁĄCZONE 2026-12-04 14:45Z** (`epochs.NBA_PLAYER_FORM_FROM_UTC`,
  `config/sofa_nba_player_form.json`, znacznik `nba_player_form_rule` / `nba_back_to_back`).
  E2E: bez przełącznika = replay pomiaru (2e-16), z przełącznikiem = kandydat (≤ 3,4e-5,
  zaokrąglenie czynników); hokej i Euroliga bajt w bajt. Pierwsze prognozy z formą: migawka
  SHADOW po 14:45Z dla meczów dnia gry 12-05 (ATL–PHI 00:00Z, DAL–SAS 02:30Z). Dzień gry 12-05
  mieszany dla testu T-NBA-PLAYER-FORM-FORWARD (PROPOSED); żadna noga NBA nie drukuje — bez
  grupy w ledgerze. Testy: 11 passed (pełny zestaw u wykonawcy 7 122 passed).
- **Faule, poprawka poprawności — GOTOWA (~14:55Z), działa od razu.** Placeholder dostawcy w
  niepełnym feedzie (bez `passes`), na poziomie meczu: sumy fauli 1–5 to 1,8% zapisów przed 10-12,
  59–67% w tygodniach 10-19..11-02, 2% od 11-23. `PARTIAL_FEED_MIN_TOTAL["fouls"] = 5`
  (`metrics.py`, ta sama ścieżka co rożne: SAMPLES, historia ratingu, replay, SETTLE): model NB
  przewiduje 0,8 prawdziwych sum 1–5 na 22 392 zapisach, jest 953 — precyzja > 99%. Żadna
  rozliczona noga fauli do poprawy; dziś nic nie drukuje inaczej. `HISTORY_PARSER_VERSION`
  2026-12-04.1 (następny SHEET przeparsuje historię, ~10 min). Testy 50 passed.
- **Ten sam placeholder: strzały celne (suma 1: 63 vs ~2,9 oczekiwanych), wrzuty (1–10: 45%
  zapisów niepełnego feedu), wybicia (1–3)** — pomiar i progi w toku (`partial_feed_rest`),
  najpierw dzisiejsze 27 nóg strzałów celnych.
- **Wrzuty / wybicia — poprawka poprawności GOTOWA, commit `238eee92` (z faulami).** Progi
  niepełnego feedu: wrzuty ≤ 16 (871 odrzuconych vs 3,0 prawdziwych, precyzja 99,7%), wybicia ≤ 4
  (1 113 vs 5,3, 99,5%). Strzały celne bez progu (najlepsze cięcie 80–87% placeholderów —
  za mało). Dziś: żadna noga ani próbka nie dotknięta; rozliczone wiersze od 08-01 — żadnych
  do poprawy. Testy 72 passed (pełny zestaw u wykonawcy 7 146 passed).
- **W4 modele sportów — zrobione (~15:15Z).** Strefa druku na żywych wierszach 10-31..12-03
  (trafienie − pewność): koszykówka NBA −8,0 [−14,8; −0,7] pp, inne ligi +7,7; hokej +2,7;
  siatkówka mężczyźni +2,3, kobiety +2,1 (stara luka −16 pp zniknęła); tenis +0,2; CS2 +1,8.
  **Przechodzi: NBA własne udziały kwart + szum ×1,1** (`BB_NBA_SHAPE`, wdrażane
  `nba_shape_impl`): wszystkie rodziny NBA −2,34e-3 [−3,16; −1,52] (1 567 meczów), późne okno
  −2,27e-3 [−3,84; −0,41]; przez zainstalowaną krzywą zwycięzca NBA ≥ 0,70 −4,6 → +0,7 pp.
  Odrzucone: tempo BB_PACE / BB_PACE_LEVEL (gorsze także przy 80% statystyk — backfill
  koszykówki niepotrzebny), alpha hokeja / siatkówki, K ratingu tenisa (TOUR mężczyźni gorsi),
  alpha 0,08 dla innych lig koszykówki (NBA gorsze; kandydat do rejestracji z krokiem per
  rozgrywka). CS2 K 48 / 24 warunkowy (zysk tylko z późnego okna) — nie włączany.
  **Statystycznie:** suma drużyny w koszykówce (nachylenie 0,36) to selekcja względem linii,
  nie kształt rozkładu; gemy tenisa: model punktowy +0,67 [+0,44; +0,90] gema za dużo, całe w ITF —
  kandydat do pomiaru.
- **Przepis centrum (5 rodzin drużynowych) — kod gotowy (`window_impl`), PRZEŁĄCZNIK 15:00Z.**
  `epochs.FOOTBALL_SAMPLE_WINDOW_FROM_UTC` = 2026-12-04 15:00Z, `config/sofa_football_sample_window.json`
  (dodany do odcisku `sheet_config` — wiersze sprzed zmiany dostają notatkę CONFIG_CHANGED),
  `bet.sofa.sample_window`, znacznik `sample_window_rule`; rebuild_plan 1d: SAMPLES `--event-ids`
  (kartki drużyny n 40, rożne 2. połowa n 30 — ~383 zapytania) i SHEET `--event-ids` dla otwartych
  meczów; bramki CONFIDENCE i blok `forecast` czytają dalej najnowsze 10. E2E na kopii 4 meczów:
  182 wiersze rodzin ze znacznikiem, 0 zmian w pozostałych; 3 przecieki (udział zawodnika, połowy
  kartek, łączone) wykryte i naprawione z testami. Znana różnica: `resolve_prior` dla rozgrywek
  spoza pliku średnich bierze średnią dnia (pomiar: średnią globalną). Ledger: „12-04 mieszany”,
  od 12-05 „od 12-05” (`audit_ledger`, test `test_stats_first_epoch.py`).
- **Tenis ITF — przyczyna znaleziona, przechodzi bramkę (~15:15Z).** Model punktowy
  (`DeciderBook`, `tennis_point_model.py`) ustala format decydującego seta po turnieju; w ITF to
  jeden tygodniowy event, więc miesza kwalifikacje (98% super-tiebreak) z turniejem głównym (99%
  pełny 3. set) — flaga trafna w 24% / 41% trzysetówek kwalifikacji. Poprawka A0: klucz
  (turniej, kwalifikacje) z rezerwą (poziom, płeć, kwalifikacje): ITF mężczyźni log score
  −0,170 [−0,185; −0,155] na mecz, obciążenie +0,71 → +0,17 gema; kobiety −0,090 [−0,107; −0,075];
  CH / TOUR / UTR bez zmian; 35 117 meczów, 06-01..12-04. Dziś prawie bez wpływu na kupon (rynki
  setowe nie czytają decydującego seta; suma gemów idzie z obecnego estymatora). Wdrożenie po
  przebudowie. Następny krok (duży): suma gemów z modelu punktowego z A0 + własne krzywe (refit).
- **~15:25Z: dokumenty i rejestr.** `model-state.md`: sekcja (a) „Statistics-first day” (okno 15:00Z,
  forma NBA 14:45Z, progi częściowego feedu, blok prognozy), grupy księgi „12-04 mieszany” / „od 12-05”,
  (d) odrzucone pomiary dnia i poprawka etapu 0 (łączenie gubiło wiersze sportów bez linii; poza próbą
  istotne tylko spalone i faule zawodnika NBA, przy p >= 0,70 nic). CLAUDE.md, `coupon-rules.md`,
  `PIPELINE.md`, `CONFIG.md` uzupełnione. T-SAMPLE-WINDOW-FORWARD i T-NBA-PLAYER-FORM-FORWARD:
  REGISTERED (okno od 12-05). Tenis: A0 na żywo daje dziś tylko szum MC na secie 1 / 2 — wartość
  leży w `games_total` (drukuje od 0,60; środek ITF zaniżony o −0,86 [−1,34; −0,37]); zlecony pomiar
  read-only formatu decydującego seta w próbce (`tennis_games`), kod A0 po przebudowie.
- **15:35Z: przebudowa 12-04 z oknem — zweryfikowana.** `rebuild_day.py` exit 1 (PARTIAL tylko
  LATE_RESOLVE / OFFER / SPORT_IDENTITY, jak zwykle); SAMPLES 27 meczów, SHEET 38 meczów (26 430
  wierszy zastąpionych), CONFIDENCE / SPORT_CONFIDENCE / ASSEMBLY / PDF OK, AUDIT_VARIANTS 0 uwag.
  72 nogi zablokowane przed przebudową: 0 zniknęło, 0 zmienionych kursów / pewności. Każdy wiersz
  pięciu rodzin w nierozpoczętym meczu ma `sample_window_rule`; 140 wierszy bez niego to w całości mecze
  rozpoczęte przed przebudową. Pojedyncze rodzin okna: corners_1h_for 20 → 15, offsides_for 0 → 1,
  reszta bez zmian. `day_status`: wszystko OK poza `clv` (10 z 948 nóg bez zamknięcia — bez związku);
  iCloud = render lokalny. Notatka CONFIG_CHANGED oczekiwana (plik okna doszedł do `sheet_config`).
  Następne: E2E kształtu NBA (agent), kod A0 tenisa (przełącznik 12-05 00:00Z — dziś na żywych
  kluczach tylko szum MC, wartość w sumach gemów z modelu punktowego), pomiar formatu w próbce
  `games_total`.
- **Tenis `games_total` — format decydującego seta w próbce: przechodzi bramkę (~15:50Z,
  `tennis_games.md`).** Przyczyna potwierdzona częściowo: w próbce ITF M turnieju głównego ~17%
  decydujących setów to super tie-break (kwalifikacje 60%); środek SHEET zaniżony w ITF M głównym
  −0,82 [−0,93; −0,71] (n 9 885), zawyżony w kwalifikacjach +1,08 [+1,00; +1,15] (n 6 260); prior
  poziomu też miesza formaty. Reszta (~−0,3, także CH −0,35 i TOUR −0,45) — źródło niezmierzone.
  Wariant miękki (decydujący set liczony jako mieszanka wg q = szansa super tie-breaka as-of, w próbce,
  priorze i sąsiadach ratingu): `games_total` log score −0,0249 [−0,0260; −0,0236] na mecz (n 47 699),
  `games_won_for` −0,0316 [−0,0332; −0,0301]; żaden poziom gorszy; kalibracja >= 0,60 przez krzywą
  w granicy 1 pp. Na liniach Superbetu ~0 (−0,0004 [−0,0018; +0,0010] / −0,0011 [−0,0022; −0,0000]) —
  zysk głównie w kwalifikacjach, których Superbet prawie nie wystawia. Twarde A0 dla `games_won_for`
  odpada (ITF K +0,063). Wdrożenie po kodzie A0 (te same pliki): przełącznik
  `TENNIS_GAMES_DECIDER_FORMAT`, znacznik `tennis_games_decider_rule`, SHEET bez SAMPLES.
- **~16:00Z: kształt NBA włączony od 16:30Z (`BB_NBA_SHAPE_FROM_UTC`).** Kod zgodny z ramieniem
  replayu `bb_nbak` co do liczby (326 meczów NBA + 1 141 innych); E2E na zegarze przebudowy (15:26Z):
  ramię „wyłączone” = żywe nogi, 2 mecze NBA dnia sportu 12-04, średnio |dp| 0,008, max 0,095. Jedna
  noga przekroczyłaby 0,70 w dół (Mavericks – Spurs „Mecz: 2” @1,34, 0,733 → 0,691) — wydrukowana
  08:08Z, zablokowana, zostaje. Zadziała przy najbliższej przebudowie po 16:30Z (wieczornej) i od 12-05.
  Bramki agenta: pytest 7175 / 3 pominięte, ruff, mypy, rejestr — czyste (przed przestawieniem
  przełącznika; testy poprawione na stan „włączony”). T-BB-NBA-SHAPE-FORWARD: REGISTERED od 12-05.
- **~16:15Z: A0 tenisa w kodzie, przełącznik `TENNIS_ITF_DECIDER` od 12-05 00:00Z.** Flaga
  kwalifikacji = źródło pomiaru na 283 668 meczach (0 różnic); wyłączony = obecny kod na 3 900 / 4 164
  wierszach 12-02 / 12-03; włączony zmienia tylko turniej główny ITF z odwróconym formatem (20 / 6
  meczów; set 2 średnio |dp| 0,007, max 0,025 — szum MC), CH / UTR / handicapy setów identyczne. Bramki
  czyste (pytest 7 175). Zlecone wdrożenie miękkiego formatu w `games_total` / `games_won_for`
  (`TENNIS_GAMES_DECIDER_FORMAT`, czas ustawię po E2E).
- **~16:30–18:00Z: domknięcie (druga sesja po limicie pierwszej o 15:52Z).** Commit `6588146c`
  (okno, forma NBA, kształt NBA, A0; bramki: pytest 7 175, ruff, mypy 416, rejestr 52/0). Niezależny
  przegląd kodu znalazł jeden poważny błąd i trzy drobne - poprawione z testami (niżej). Agent formatu
  gemów w tenisie z pierwszej sesji nie zostawił kodu - wdrożony od nowa. Ponowny pomiar fauli po
  poprawce feedu.

## Zamknięcie (2026-12-04 ~18:00Z)

### Co działa i od kiedy

| zmiana | od | rodzaj | pomiar (poza próbą) |
|---|---|---|---|
| reguła „najpierw statystyka” (CLAUDE.md, skill `sofa-pipeline`) + blok `forecast` dla analityków (`leg_forecast.py`, weryfikator `PROGNOZA ROZBIEŻNA`) | 12-04 (commit `eeeab330`) | flow agentów, tylko wyświetlanie | — |
| progi niepełnego feedu: faule 1–5, wrzuty ≤ 16, wybicia ≤ 4 (`metrics.py`) | od razu (poprawka poprawności, `238eee92`) | SAMPLES, historia ratingu, replay, SETTLE | precyzja > 99%; żadna rozliczona noga do poprawy |
| okno próbki — 5 rodzin drużynowych piłki | 12-04 15:00Z (dzień mieszany) | SAMPLES / SHEET | czyste okno 10-17..12-03: −31,5 / −15,2 / −18,9 / −5,0 / −14,6 ×1e-4 nat, przedziały < 0 |
| okno próbki — `fouls_1h_total` | 12-05 00:00Z (`from_utc` rodziny) | SHEET | −27,0 [−44,1; −10,5], hold-out −13,3 [−24,6; −2,8] |
| forma zawodników NBA | 12-04 14:45Z (zegar migawki) | SHADOW / rozliczenie | linie Superbetu −3,02e-3 [−4,10; −1,94]; nic nowego nie drukuje |
| kształt NBA (udziały kwart + szum ×1,1) | 12-04 16:30Z (dzień sportu 12-04 przy wieczornej przebudowie) | SPORT_CONFIDENCE | wszystkie rodziny NBA −2,34e-3 [−3,16; −1,52] |
| tenis A0: format decydującego seta po (turniej, kwalifikacje) | 12-05 00:00Z | model punktowy | ITF M −0,170 [−0,185; −0,155] na mecz |
| tenis: miękki format decydującego seta w `games_total` / `games_won_for` | 12-05 00:00Z | SHEET | −0,0249 [−0,0260; −0,0236] / −0,0316 [−0,0332; −0,0301] |

E2E formatu gemów (kopie 12-02 / 12-03): wyłączony = HEAD bajt w bajt (15 456 / 16 042 wierszy); włączony
zmienia tylko `games_total` / `games_won_for` (6 780 wierszy), zgodny z replayem pomiaru (korelacja przesunięć
p 0,999 / 0,997, średnia różnica 0,0002 / 0,0003); CONFIDENCE: `games_total` 23 → 21 nóg, `games_won_for`
194 → 191; przy 0,70 `games_won_for` 9 w górę / 5 w dół. Test naprzód T-TENNIS-GAMES-DECIDER-FORWARD
zarejestrowany od 12-05; miara główna przeniesiona przed otwarciem okna z linii Superbetu (tam pomiar ~0) na
log score samej liczby gemów (reguła rdzenia), linie zostają poboczne.

### Poprawki po przeglądzie kodu

1. **`rebuild_plan.sample_window_stale` decydował po meczu, nie po wierszu** (poważny): jeden oznaczony
   wiersz rodziny z krótkim oknem (np. `shots_for`) uznawał mecz za gotowy, więc rodziny z długim oknem
   (`cards_points_for` n 40, `corners_2h_for` n 30) mogły zostać na starym przepisie do startu - po
   nieudanym miękkim SAMPLES, błędzie dostawcy przy starszych meczach albo SHEET ręcznie. Teraz decyzja po
   wierszu; nieoznaczony wiersz przy próbce już z oknem nie wraca w każdej przebudowie (bez pętli). Dziś
   żaden mecz nie był w tym stanie (sprawdzone na `05_sheet.json` 12-04). Test.
2. **Kształt NBA poniżej 200 meczów NBA** dokładał sam szum ×1,1 i znacznik bez udziałów; pomiar wraca wtedy
   do zainstalowanego modelu (`wf_dist.nba_variant` → None) - teraz tak samo. Test.
3. **Forma NBA przy rozliczeniu** obejmowała mecz rozpoczęty przed 14:45Z, a rozliczany po (np. poranny
   `resettle_sweep` dnia gry 12-04), choć przed meczem liczono go bez formy - teraz wymaga startu ≥ zegara
   przełącznika. Test.
4. Ostrzeżenie `prepare_refit` odsyłało do nieistniejącej flagi `--football-sample-window` - opisane jako
   zarezerwowany klucz replayu, który ma tylko `centre_replay`.

Zostawione świadomie: odcisk `sheet_config` liczy plik okna każdego dnia (przebudowa starszego dnia pokazuje
`CONFIG_CHANGED`, SHEET zostaje - konwencja repo); przedsezon NBA w październiku (zakres „NBA” przed meczem z
listingu drużyn) - wpisane do model-state.md (e).

### Faule po poprawce feedu (`trends_football.md` sekcja 10)

Sama poprawka feedu usunęła zawyżenie i obietnicę ponad wynik: obciążenie fouls_total +1,33 → +0,13 na mecz,
fouls_for +0,67 → +0,08; luka przy ≥ 0,70 −1,36 → +0,83 pp i −2,12 → +0,29 pp. Bieżąca średnia ligi była
artefaktem usterki (teraz gorsza we wszystkich czterech rodzinach). Przepis przechodzi tylko dla
`fouls_1h_total`; fouls_total (czyste okno −17,2 [−37,2; +4,4]) - kandydat, gdy czyste okno urośnie.

### Bramki (drzewo końcowe)

pytest `tests/sofa` 7 197 passed / 3 skipped; ruff czysty; mypy --strict 417 plików bez uwag;
`check_test_registry` 53 testy, 0 uwag. Przebudowa 12-04 na sucho po zmianach: zero kroków okna
(`window_resample` / `window_reprice` 0), zero przeliczeń gemów tenisa; SPORT_CONFIDENCE w planie.

### Decyzje i czynności operatora (stan ~18:00Z; wykonane wieczorem - sekcja niżej)

- **Wieczorna przebudowa 12-04** (`rebuild_day.py --date 2026-12-04`, ~20–21Z) podejmie kształt NBA dla
  meczów NBA dnia sportu 12-04 (ATL–PHI 00:00Z, DAL–SAS 02:30Z); noga Mavericks – Spurs „Mecz: 2” (wydrukowana
  08:08Z) jest zablokowana.
- **Refit krzywych** kluczy, które dziś zmieniły środek (rodziny okna, tenis `games_total` / `games_won_for`,
  model NBA) - replaye ich jeszcze nie niosą (`prepare_refit` / `fit_sport_confidence` ostrzegają); potrzebna
  zgoda operatora.
- **Rozliczenia Superbetu** na wrzutach / wybiciach w pucharach UEFA (`grading.md` sekcja 5).
- **Dogrywka:** Superbet rozlicza statystyki z 90 minut, my mecz z dogrywką zostawiamy `EVENT_NOT_FINISHED`
  (~1,2% meczów) - reguła rozliczenia do decyzji operatora.
- Poranne dopasowania (`config/sofa_superbet_line_evidence.json`, `config/sofa_settleability.2026-11-25..12-04.json`)
  nie weszły do commitów tego przebiegu - osobny commit „daily fits”, jak dotąd.

## Wieczór 12-04 (zgoda operatora ~17:45Z: „ZGADZAM SIĘ NA WSZYSTKO - INSTALUJ”)

| czynność | wynik |
|---|---|
| przebudowa 12-04 (`rebuild_day.py`, 17:47–17:57Z) | PARTIAL (zdrowe: LATE_RESOLVE / OFFER / SPORT_IDENTITY). Wszystkie 2 431 zablokowane nogi są równe pierwszemu drukowi. 715 nóg, których mecze się zaczęły, jest zablokowanych. 47 nierozpoczętych nóg wypadło, 49 doszło. NBA: 2 mecze, 1 654 wiersze, 2 nogi Mavericks – Spurs z `bb_nba_shape_v1`. iCloud równy lokalnemu. `day_status` WARN tylko `clv` (13 z 1 480 bez zamknięcia). |
| dogrywka: liczby na 90 minutach (poprawka poprawności, od razu) | `metrics.regulation_statistic`: 1ST + 2ND, gdy feed dzieli ET1 / ET2 i okresy sumują się do ALL. Kartki, czerwone kartki i karne tylko z czasu regulaminowego. Gole bez zmian. `regrade_settled.py --extra-time`: 2 078 wierszy ocenionych, kupon +168 rozliczonych pozycji (133 W / 35 P), nogi usunięte przez odczyty +3. `audit_ledger` 09-01..12-03 kończy się kodem 0. Próbki bez przełącznika (1,04% meczów, SAMPLES bierze z nich tylko gole). `evidence/statystyka_2026-12-04/extra_time.md` |
| refit kluczy piłki / tenisa (`REFIT_KLUCZE_2026-12-04.md`) | Replay uczy się okna próbki i formatu decydującego seta. 16 z 33 jednostek przechodzi A/B zamrożone przed wynikami. Plik `config/sofa_confidence_calibration.next.2026-12-05.json`, od 12-05 00:00Z. |
| refit koszykówki z kształtem NBA (`REFIT_KOSZ_NBA_2026-12-04.md`) | Odtwarzanie wbudowane (`--bb-nba-shape`). Refit gorszy na liniach Superbetu (+0,00028 [+0,00022; +0,00034], NBA +0,00029 [+0,00015; +0,00042]) i w historii, kontrola tak samo, więc **nie zainstalowany**. |
| poranne dopasowania 12-04 | commit `567e390f` |
| rozliczenia Superbetu wrzutów / wybić w pucharach UEFA | czekają na eksport historii zakładów operatora (`grading.md` sekcja 5) |

Commity: `7d2775e3` (dogrywka, replay, plik 12-05, odtwarzanie NBA) i ten z dokumentacją refitu NBA. Bramki na
końcowym drzewie: pytest 7 270 passed / 3 skipped, ruff czysty, mypy --strict 417 plików bez uwag, rejestr 53 testy / 0 uwag.
