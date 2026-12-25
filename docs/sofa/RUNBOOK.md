# `sofa` — runbook operatora

Jak przeprowadzić jeden dzień zakładowy. Mechanika etapów jest
w [`PIPELINE.md`](PIPELINE.md), role agentów w
[`AGENTIC_FLOW.md`](AGENTIC_FLOW.md). Tutaj jest **kolejność działań, czas
i decyzje**.

Skrót operacyjny: **`/sofa-day`**. Ten plik mówi, co ta komenda robi i co
zrobić, gdy coś pójdzie inaczej.

Kolejność `/sofa-day` (od 2026-10-05, jeden kupon ze statystyk):

1. `ensure_bridge.py` (część 0);
2. rozliczenie D-1 + `audit_settle_identity.py` (część 1);
3. dziennik: `record_results.py`, `audit_ledger.py`, `audit_clv.py` (część 1);
4. BOARD..COUPON (`run_pipeline.py`, część 2);
5. CONFIDENCE piłki i tenisa (`run_confidence.py`, 2a);
6. świeże migawki `run_pipeline.py --only SHADOW` i `--only CS2`, potem
   SPORT_IDENTITY (most) i SPORT_CONFIDENCE (2b);
7. COUPON_ASSEMBLY (`build_coupon.py` → `11_coupon.json`, 2c);
8. od 2026-11-02 (`epochs.READS_ON_REQUEST_FROM_UTC`, decyzja operatora)
   **bez analityków**: odczyty tylko na życzenie - `/sofa-analyze` (także
   „okno 14-17”, „dodatkowo”) albo `/kupon` (część 3); wcześniej tu
   analitycy na `legs_requiring_read` (`sofa-analyst-football`,
   `sofa-analyst-tennis`, `sofa-analyst-sport` per sport mierzony);
9. scalenie wet i odczytów, przebudowa jednym poleceniem
   `rebuild_day.py` (stare ceny odświeżone najpierw, potem FIXTURE_CHECK →
   CONFIDENCE → SPORT_CONFIDENCE → `build_coupon.py` → PDF, pisze
   `12_printed.json`, → `audit_variants.py` + `audit_coupon.py`) (część 4);
10. `audit_coupon.py`, `audit_variants.py` (C1–C3, U1–U3), `sofa-verifier`,
    dopisanie jego odczytów, przebudowa `rebuild_day.py` (część 5);
11. raport (część 8);
12. od 2026-10-23: **wieczorna przebudowa** ok. 20:00–21:00Z — mecze
    hokeja / kosza / siatkówki / CS2 po północy UTC (do D+1 05:00Z) na kupon
    dnia D (część 4, „Wieczorna przebudowa”). Ręcznie, nieautomatyczna.

---

## 0. Zanim cokolwiek ruszy

**Start dnia przed piłką** (operator 2026-11-29): `/sofa-day` rusza ok.
05:30–06:30Z, nigdy po 09:00Z w pełny dzień. 11-29 start o 12:31Z stracił
13 987 nóg (73% meczów piłki zaczęło się przed pierwszym drukiem, wśród nich
Everton – Liverpool). `day_status.py` `start` ostrzega, gdy przy pierwszym
druku wystartowało ponad 20% meczów piłki (dni na czas 10-27..11-28: 2–17%),
oraz o 08:00Z, gdy dzień nie jest zbudowany.

```bash
date -u +%F                                             # doba zakładowa kuponu jest w UTC
.venv/bin/python scripts/sofa/ensure_bridge.py          # most, ZAWSZE pierwszy: podnosi go, potem check_bridge
```

Most: **`ok: true` nie wystarcza.** Martwa karta przeglądarki nadal melduje
`ok`. Liczy się **wiek ostatniego pobrania**. Jeśli karta nie żyje — poza BOARD,
OFFER i etapami offline nic nie ruszy. Nie próbuj obejścia i **nie zmieniaj
`SOFA_TARGET_RPS` (20) ani `SOFA_MAX_CONCURRENCY` (5)**.

Od 30.09 `/sofa-day` **sam podnosi most** na starcie tym właśnie
`ensure_bridge.py` (serwer w tle, 5 okien, jeśli trzeba; potem
`check_bridge`).

Działającego mostu nie rusza. Jeśli Chrome jest już otwarty bez flag mostka,
skrypt się zatrzymuje (exit 2): zamknij Chrome całkowicie (Cmd+Q) i uruchom
krok jeszcze raz — agent nigdy nie zamyka przeglądarki operatora.

Kody wyjścia: `0` most działa; `1` działa, ale źle — `check_bridge` zgłosił
FAIL albo karta odpytuje z Chrome'a uruchomionego bez flag (ok. 1 zapytanie/s;
Cmd+Q i powtórz); `2` nie udało się go podnieść (komunikat mówi, co zrobić).
`0` nie wyklucza linii WARN — `check_bridge` kończy się `0` także przy WARN,
więc zawsze przeczytaj wiek ostatniego pobrania.

Ręcznie (to samo, krok po kroku):

```bash
# serwer umiera razem z terminalem, który go uruchomił — na długi przebieg odetnij:
nohup .venv/bin/python scripts/sofa/bridge_server.py >> runs/sofa/bridge_server.log 2>&1 &
.venv/bin/python scripts/sofa/launch_bridge_browser.py --windows 5   # Chrome musi być najpierw całkiem zamknięty
```

1. okna otwiera `launch_bridge_browser.py` — z flagami, bez których Chrome
   dławi kartę w tle do ~1 req/s; okna mogą być zminimalizowane, nie muszą
   być widoczne;
2. liczba okien = `SOFA_MAX_CONCURRENCY` (5) — mniej okien niż workerów to
   zapaść mostu (tabela w CLAUDE.md), nie wolniejszy przebieg;
3. karty same zaczynają odpytywać serwer — to one wykonują żądania, nie
   proces pythonowy;
4. `check_bridge.py` ponownie: trzy kontrole OK **i świeży wiek pobrania**.

`check_bridge.py` sprawdza cztery rzeczy w kolejności i mówi, która padła:
(1) serwer nasłuchuje, (2) jakaś karta go odpytuje — `last_pull_age_s`,
powyżej **30 s** dostajesz `WARN`, (3) prawdziwe zapytanie `/api/v1/` wraca 200
z JSON-em. **403 w punkcie trzecim znaczy przeterminowany `x-captcha` karty** —
przeładuj `sofascore.com`, nie zmieniaj niczego w kodzie. Trzy pierwsze muszą
być OK; czwarta (INFO, krótki burst z bezczynności) nie jest oceną — błędem
jest tylko `WARN … burst probes FAILED`.

Interpreter: `.venv/bin/python` (3.12). `.venv/bin/pip` należy do 3.14
i instaluje tam, gdzie nikt tego nie zaimportuje — instaluj przez
`.venv/bin/python -m pip`.

---

## 1. Rozlicz wczoraj (D-1)

Przed dzisiejszym dniem, bo to karmi kalibrację i **konkuruje o most**.

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D-1> --only SETTLE
# pętla CS2 D-1 robi to sama o 05:00Z, a dzisiejsza ponawia D-1 jutro rano (cs2_watchdog.py ponawia co godzinę, jeśli ktoś go uruchomił
# dla tej daty - `pgrep -f cs2_watchdog`; domyślnie nic go nie startuje); ręcznie tylko, gdy istnieje
# runs/sofa/cs2/daily_<D-1>.done albo pid z daily_<D-1>.pid nie działa, i żaden watchdog nie pilnuje D-1:
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D-1> --only CS2_SETTLE
# serie wciąż czekające z D-7..D-2 (pętla robi to sama; tylko daty, których settled.json ma czekającą serię):
PYTHONPATH=src:. .venv/bin/python scripts/sofa/settle_cs2.py --sweep-from <D-7> --sweep-to <D-2>
# pętla D-1 robi to sama o 05:15Z; ręcznie tylko, gdy nie żyje (brak runs/sofa/shadow/daily_<D-1>.pid
# albo jego pid nie działa) - wznawia się, więc powtórka nie szkodzi, równoległa tak:
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D-1> --only SHADOW_SETTLE
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_settlement.py --date <D-1>
# Luki statystyk zamykają się po kilku dniach (2026-10-01): Sofascore publikuje rożne/strzały/faule niższych lig
# kilka dni po kartkach (National League, Primera B Nacional: D+5..D+7), a samo D-5 zostawiało wydrukowane nogi
# bez rozliczenia (F0.6) - więc co rano przegląd: każdy dzień D-14..D-2 z wydrukowaną nogą, którą SETTLE może
# jeszcze rozliczyć, i zawsze D-5 (jego niewycenione wiersze czytają fity), z --refetch-stat-gaps, potem raz
# regrade_settled.py --apply. Wymaga mostka: wyjście 1 z NO_BRIDGE = nic nie rozliczono ponownie:
PYTHONPATH=src:. .venv/bin/python scripts/sofa/resettle_sweep.py --from <D-14> --to <D-2> --include-day <D-5>
# przypięte id sportów mierzonych (ID_USED_TWICE, MOVED_GRADED, NAME_BELOW, ORIENTATION_IDS, ID_CHANGED, ...):
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_settle_identity.py --from <D-1> --to <D-1>
# ID_USED_TWICE + IDENTITY_PENDING na jednym meczu sportu mierzonego = rekord czeka na przejście tożsamości
# (np. MOVED_TO cofnięte, gdy zginął plik migawek dnia docelowego - koszykówka 15705878, 11-14 / 11-15;
# od 2026-11-24 przejście czyta wtedy `last_snapshot_utc` z rekordu i nie cofa MOVED_TO bez śladu meczu
# w dniu docelowym). Naprawa offline, potem dziennik tych dni:
#   PYTHONPATH=src:. .venv/bin/python scripts/sofa/settle_shadow.py --date <d> --identity-only
#   PYTHONPATH=src:. .venv/bin/python scripts/sofa/record_results.py --from <d> --to <d+1>
# dziennik:
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_shadow.py --from <D-1> --to <D-1>
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_cs2.py --from <D-1> --to <D-1>
PYTHONPATH=src:. .venv/bin/python scripts/sofa/record_results.py --from <D-8> --to <D-1>        # dziennik: runs/sofa/ledger/results.jsonl; zastępuje wiersze obu dat; potem PDF / HTML tych dni w kolorach wyniku (13_results.json; --no-mark: nie)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_ledger.py --from <D-7> --to <D-1>          # odczyt dziennika: tabela na grupę i epokę, nigdy łącznie; ROI z przedziałem 95% po meczach („-” poniżej 20 meczów)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_clv.py --from <D-2> --to <D-1>             # CLV kuponu — pierwsza liczba o wczoraj
```

Kody wyjścia `record_results.py` i `audit_settle_identity.py`: **0** =
rozliczone na tyle, na ile pozwalają settle — pozycje oczekujące widać w
tabeli (kolumna `pending`), nigdy w kodzie wyjścia. To normalny stan D-1:
nogi sportów mierzonych po 00:00Z (NHL/NBA, nocne CS2) rozliczają się w pliku
migawek następnego dnia — pętla CS2 o 05:00Z rozlicza D i D-1 i przegląda
D-7..D-2 (`settle_cs2.py --sweep-from/--sweep-to`), pętla shadow o 05:15Z
rozlicza D, D-1 i D-2 (D-2: przełożony mecz staje się `VOID` dopiero po 23:59
następnego dnia czasu lokalnego); jutrzejsze `--from <D-8>` je domyka. **1** = `MISMATCH` (dwa
oceniające nie zgadzają się co do nogi — defekt, nazwij go), nieczytelny plik
albo, w `audit_settle_identity.py`, znalezisko tożsamości. **2** = awaria
albo brak bazy. Zanim SHADOW_SETTLE / CS2_SETTLE zapisze `settled.json`,
wiersza `measure:<sport>` po prostu nie ma w dzienniku — sprawdź, czy są
wszystkie wiersze `measure:*`, nie tylko kod wyjścia. Po późnym rozliczeniu
albo `regrade_settled.py` powtórz `record_results.py --from <D-8> --to <D-1>`
— zastępuje wiersze tych dat.

**Mecz piłkarski z dogrywką** (od 2026-12-04): SETTLE rozlicza liczniki za 90
minut (1ST + 2ND, kartki i karne z czasu regulaminowego), jak Superbet; same
ALL bez połów zostaje `EVENT_NOT_FINISHED`, zawodnicy jak dotąd z całego meczu.
Wiersze dni rozliczonych wcześniej (pominięte jako `EVENT_NOT_FINISHED`)
dokłada `regrade_settled.py --extra-time --from <d> --to <d>` (najpierw bez
`--apply`; offline, z cache), potem `record_results.py` dla dni z nowymi
nogami kuponu.

Wiersze dziennika `wariant` / `multi` / `sport:<sport>` / `rule:<sport>` to
wycofane warianty dni do 2026-10-05; czyta się je, nigdy nie łączy.

Potem pętle dzisiejszego dnia:

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <today> --only CS2
# cały dzień CS2 bez obsługi (ceny do 23:30Z, o 05:00Z D+1 settle D i D-1, przegląd D-7..D-2, dziennik za D-7..D);
# --chain o 23:30Z startuje pętlę D+1 (nocne serie D+1 mają ceny); pętla D-1 z --chain już ją uruchomiła,
# a druga pętla dla daty odmawia (kod 2), więc powtórka nie szkodzi:
PYTHONPATH=src:. nohup .venv/bin/python scripts/sofa/cs2_daily.py --date <today> --chain >> runs/sofa/cs2/daily_<today>.log 2>&1 &
# pętla D-1 z --chain sama startuje dzisiejszą po swoim rozliczeniu i audycie (ok. 05:20–05:45Z); ręcznie tylko, gdy nie ma
# ani runs/sofa/shadow/daily_<D-1>.pid, ani daily_<today>.pid:
PYTHONPATH=src:. nohup .venv/bin/python scripts/sofa/shadow_daily.py --date <today> --chain >> runs/sofa/shadow/daily_<today>.log 2>&1 &
```

- SHADOW / SHADOW_SETTLE to pomiar hokeja, koszykówki i siatkówki (jak CS2):
  migawki cen i rozliczenie linii. Od 2026-10-05 08:30Z z tych migawek
  powstają też nogi kuponu (SPORT_IDENTITY → SPORT_CONFIDENCE, krok 2b), a
  SETTLE nóg sportów idzie przez `settled.json` sportu po przypiętym id.
  `PARTIAL`/`FAILED` pomiaru nie blokuje kuponu piłki i tenisa. Druga pętla
  `shadow_daily.py` dla tej samej daty odmawia startu (exit 2), więc
  ponowne uruchomienie jest bezpieczne.
- Pętla czyta swój plan raz, przy starcie: pętla uruchomiona przed zmianą
  kodu wykonuje stare kroki poranne aż do końca (jej następczyni z `--chain`
  ma już nowy kod). Po zmianie `cs2_daily.py` / `shadow_daily.py` powtórz
  nowe kroki poranne ręcznie dla dni, które obejmują stare pętle, i napisz to
  w raporcie — nigdy nie zabijaj pętli, żeby złapała zmianę.

- `PARTIAL` to normalny werdykt.
- **Sekcja 7c audytu to prawdziwy wynik kuponu z PDF** — w dniu stats-only
  tabela per sport × epoka, tabela sportów mierzonych (po kursie z wydruku,
  po przypiętym id; inne id = `NOT_GRADED:ID_CHANGED`) i „Suma kuponu”.
  Sekcje 7 i 7b to materiał wejściowy (legi i kandydaci), **nie zakłady**.
- **Zwroty liczone osobno** (REFUND, 0 j.): `MOVED_BEYOND_VOID` (mecz
  przesunięty poza 23:59 następnego dnia czasu lokalnego; przyspieszony o > 48 h), `AWARDED` (przyznany), `RETIRED` (krecz),
  `WALKOVER` (walkower), `CANCELED` (odwołany) i `POSTPONED_BEYOND_VOID`
  (przełożony i nierozegrany do 23:59 następnego dnia czasu lokalnego) — nigdy przegrana, nigdy `sofa_settled_row`
  (`07_settle_skips.json`).
- **7i „Nogi zdjęte przez odczyt”** — `removed_by_reads` z `11_coupon.json`,
  rozliczone osobno, nigdy w wyniku kuponu (dziennik `removed:reads`).
- Noga wydrukowana bez wiersza arkusza rozlicza się do
  `07_settled_printed.json`, nie do `sofa_settled_row`. Propsy zawodników
  tylko ze składu zawodnika (`PLAYER_AMBIGUOUS` w przeciwnym razie).
- `07_settle_skips.json`: wiersz, którego nie dało się ocenić, **nie jest
  przegraną**.

Głębiej i z decyzją o fitowaniu: `/sofa-settle` albo agent `sofa-settler`.

---

### 1a. Odśwież dowód z linii (co rano, po kroku 1)

Procedura operacyjna: `.claude/commands/sofa-day.md` krok 1a. Po rozliczeniu i
zapisaniu D-1, **przed RESOLVE**: część mostkowa (`refresh_sport_history.py`
i `backfill_event_stats.py` dla hokeja, koszykówki i siatkówki - pyta most i
pisze do `data/sofa.db`, ~10-30 min, `ensure_bridge.py` najpierw), a dopiero
gdy w logu jest `BRIDGE_PART_DONE` - RESOLVE i obok niego same fity:
`refresh_line_evidence.py --before <D> --skip-history` (czytają bazę tylko do
odczytu). Pierwsze CONFIDENCE dnia (krok 3, a bez analityków przebudowa z
kroku 7) czeka na linię `EXIT` tego logu. Exit 0 zapisano;
**1** - fit jednego sportu nie wyszedł (sport czyta poprzednie wiersze) albo
crash (`Traceback`); **2** - `fit_line_evidence.py` nie wyszedł (dzień czyta
wczorajszy dowód - powiedz to w raporcie). `fitted_from.before` pliku
`config/sofa_superbet_line_evidence.json` musi być równe `<D>`. Od 2026-11-03
krok 3 tego samego skryptu przelicza listę `NOT_SETTLEABLE`
(`settleability: exit 0` w logu → `config/sofa_settleability.<D>.json`; inny
kod = dzień czyta wcześniejszą listę - powiedz to; `day_status.py`
`settleability`). `day_status.py` pokazuje `sport_history` - WARN poniżej 80%
przypiętych meczów D-1. To **nie** jest refit krzywych.

**Rano 2026-10-24 (jednorazowo, audyt pokrycia P12):** po rozliczeniu CS2
(krok 1), **przed** `refresh_line_evidence.py --before 2026-10-24`:

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/settle_cs2.py --attach-series-only-model \
    --sweep-from 2026-09-28 --sweep-to 2026-10-23
```

Offline (baza tylko czytana; zapisuje `runs/sofa/cs2/<d>/settled.json` pod blokadą pliku), ~10 min, idempotentne; dopisuje `model_p` serii
rozliczonych z samego wyniku (próba na kopiach: 346 z 392 linii W/L, 116
serii). Przy wyłączonym przełączniku odmawia (`SWITCH_OFF`). Rozliczenie
CS2 pętli biegnące w tym czasie zachowuje dopisane `model_p` (ponowny odczyt
pod blokadą); ponowne uruchomienie jest bezpieczne. Naprawa list
obu drużyn (P9, `refresh_sport_history.py --both-sides-only`) już przeszła
2026-10-23 ~15:20Z (42 892 wiersze `last_side`); dalej robi ją codzienny
`refresh_sport_history.py`. Raport:
`docs/sofa/history/AUDYT_POKRYCIA_WDROZENIE_2026-10-23.md`.

**Rano 2026-10-09 (pierwsze po instalacji refitu z 2026-10-08 23:42Z):** kolejność
to rozlicz i zapisz D-1 (10-08), `refresh_line_evidence.py --before 2026-10-09`,
dopiero potem pierwszy build. Dowód z linii dopasowano do STARYCH krzywych i
stosuje się go do nowych, dopóki się nie przefituje - pierwsze poranki bywają
zaszumione dla przeszacowanych rodzin (`games_won_for` UNDER prawdopodobnie
zaniżone, `goals_total` / `corners_total` możliwe podwójne liczenie). **Dnia
2026-10-08 nie przebudowuje się, nie renderuje PDF ponownie ani nie czyta
od nowa** (zbudowany pod starymi regułami; `build_coupon_pdf` odmawia
`STALE_CONFIDENCE`, a ponowny CONFIDENCE zmieszałby stary estymator z nowymi
krzywymi). Dni od 10-09 to nowa epoka porównywalności - nie sumuje się ich z
wcześniejszymi w dzienniku.

## 2. Dzisiaj

BOARD dotyka tylko Superbetu, więc może iść, gdy SETTLE trzyma jeszcze most.

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <data> --only BOARD > runs/sofa/<data>/pipeline_board.log 2>&1   # BOARD nadaje run_id: odczytaj go z linii SOFA_SUMMARY
# gdy CAŁY krok 1 (settler) skończy - nie tylko proces --only SETTLE: późniejsze skrypty settlera
# czytają bazę, a 2026-10-01 RESOLVE padł obok nich na 'database is locked'. FAILED zatrzymuje dalsze
# etapy (SKIPPED), a przerwany RESOLVE zostawia 02_fixtures.json.INCOMPLETE - wtedy RESOLVE jeszcze raz.
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <data> --from-stage RESOLVE --run-id <id>
```

**Jeden `--run-id` na cały dzień**, inaczej log rozpada się na dwa przebiegi.

Budżet: **2,5–3 h**, z czego większość to SAMPLES. Obserwuj przejścia etapów,
nie odpytuj w pętli:

```bash
grep -E "^--- |: (OK|PARTIAL|FAILED|SKIPPED)|STAGE_EXCEPTION|Traceback" <log> | tail -5   # krótkie wywołania, nigdy tail -f
```

Kody wyjścia: **0 OK, 1 PARTIAL, 2 FAILED**.
**`PARTIAL` na RESOLVE / OFFER / SAMPLES to normalny kształt zdrowego
przebiegu.** Zatrzymuje wyłącznie `FAILED`.

### Dwa alarmy, które zwykle są fałszywe

| alarm | co sprawdzić naprawdę |
|---|---|
| `coverage_floor`: „matching regression" | Jest ślepy na dzień tygodnia (mediana z 10 ostatnich przebiegów, `MAX_DROP = 0.40`). Sprawdź wskaźnik RESOLVE: **72–90% jest zdrowe**. |
| „tablica się zapadła" | Rozmiar tablicy to kalendarz: 1040 meczów piłki w niedzielę, 102 w poniedziałek. Zweryfikuj surową odpowiedzią Superbetu. |

### 2a. CONFIDENCE — piłka i tenis

**Tylko gdy w tym przebiegu są analitycy** (operator 2026-12-01, audyt
harnessu): bez nich `/sofa-day` pomija tymczasowe CONFIDENCE (2a) oraz
SPORT_CONFIDENCE i COUPON_ASSEMBLY (2b, 2c) - `rebuild_day.py` (krok 4) robi
je sam, więc dzień budowałby się dwa razy. SHADOW, CS2 i SPORT_IDENTITY (2b)
idą zawsze; pierwsze CONFIDENCE dnia (tu albo w przebudowie) czeka na `EXIT`
dowodu z linii.

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_confidence.py --date <data>     # -> 08_confidence.json
```

CONFIDENCE nie jest etapem `run_pipeline.py` (nie ma `--only CONFIDENCE`).
W epoce stats-only odmawia (kod 2) arkusza zbudowanego nie pod tą regułą —
wtedy przebudowa zaczyna się od SHEET.

Od 2026-11-09 11:30Z (`SCHEDULE_TERM`, przeniesione przez operatora z 11-10) SHEET buduje kalendarz terminarza piłki
(ok. 70-95 s dłużej na dzień) i mnoży środki goli ratingu rynków 1X2 / DNB / DC /
wyniku / pierwszego gola / symulatora przez exp(t). Arkusz zbudowany przed tą
godziną nie ma znacznika `schedule_term_rule` - `rebuild_day.py` sam powtarza
SHEET. Kontrola pierwszego dnia: `rebuild_plan` powtórzył SHEET, `config_sha`
wierszy obejmuje `sofa_schedule_terms.json`, w stderr CONFIDENCE brak
`WARN rating_market_gap`, nogi objęte mają `schedule_term` i
`p_central_no_schedule_term`.

### 2b. Sporty mierzone na kuponie (od 2026-10-05 08:30Z)

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <data> --only SHADOW      # świeża migawka hokej/kosz/siatka (Superbet)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <data> --only CS2         # świeża migawka CS2 (Superbet)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_sport_identity.py --date <data>              # SPORT_IDENTITY, most -> sport_fixtures.json
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_sport_confidence.py --date <data>            # SPORT_CONFIDENCE, bez mostu -> 08_confidence_sports.json
```

- **SPORT_IDENTITY** pyta raz na mecz `team/<id>/events/next/0` przez most i
  przypina id Sofascore (`IDENTIFIED`; obie nazwy powyżej progu, start ±1 h,
  unikalność w dniu). Rekord `IDENTIFIED` nie jest pytany ponownie; po nim
  rozlicza SETTLE. Czyta migawki D i D+1. `--sport hockey --sport cs2`
  zawęża. Kod 1 = mecz nierozpoznany albo odmowa mostu; 2 = brak migawki
  żadnego sportu. 403 = przerwać, nie ponawiać.
- **SPORT_CONFIDENCE**: pewność = dolna granica Wilsona kubełka kalibracji
  (`config/sofa_sport_confidence_calibration.json`) prawdopodobieństwa
  modelu wyników / silnika CS2; potem filtry ceny: pewność ≥ 0,70, kurs ≥
  1/0,9202, marża grupy ≤ 15%, x ≥ 0,90, cena przed startem nie starsza niż
  3 h (`STALE_PRICE`), lista dozwolonych rynków (`MARKET_NOT_ALLOWED`),
  siatkówka tylko z turnieju z meczem SETTLED w ostatnich 14 dniach. Kod 1,
  gdy sport jest `NOT_CALIBRATED` albo brak `sport_fixtures.json` — artefakt
  i tak powstaje, kupon piłki i tenisa buduje się dalej.
- **Okno dnia sportów mierzonych** (od 2026-10-23 00:00Z,
  `epochs.SPORT_LATE_WINDOW_FROM_UTC`, decyzja operatora 2026-10-22): dzień
  D to [koniec(D-1), D+1 05:00Z) (`sport_identity.day_window`; 10-23 =
  [10-23 00:00Z, 10-24 05:00Z)). Mecze NBA / NHL po północy UTC należą do
  kuponu D, nie do porannego D+1 (tam byłyby `KICKED_OFF`). Piłka i tenis
  bez zmian (doba UTC). Migawki D (SHADOW, CS2) pobierają takie mecze raz
  już w ciągu dnia, do pliku D+1; noga meczu z D+1 ma `window: "late"`;
  mecz już wydrukowany na kuponie D-1 jest `ALREADY_PRINTED_PREV_DAY`.

### 2c. COUPON_ASSEMBLY — jeden kupon

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/build_coupon.py --date <data>     # -> 11_coupon.json (+ 11_coupon.md), offline
```

`11_coupon.json` = `08_confidence.json` + `08_confidence_sports.json` w
kolejności `confidence.coupon_order` (pewność, potem wcześniejszy start, nogi
meczu razem), pozycje 1..N, nogi zablokowane z poprzedniego wydruku na górze
bez numeru, buildery B1.., `removed_by_reads`, kopia `read_requests`. Odmawia,
gdy `08_confidence.json` nie jest profilu kuponu (`COUPON_PROFILE`) w epoce stats-only albo jest
starszy niż arkusz, weta, odczyty lub kalibracja.

---

## 3. Analitycy, weta i odczyty

Analitycy biegną **po COUPON_ASSEMBLY**, na `11_coupon.json`. Procedurę
prowadzi `/sofa-analyze` (`.claude/commands/sofa-analyze.md`). Od 2026-11-02
(`epochs.READS_ON_REQUEST_FROM_UTC`, decyzja operatora: odczyty nie dały
zmierzonej przewagi - audyt analityków 10-26, zdjęte minus KEEP ROI -0,9 pp
[-5,9; +4,2] - a rundy to największy koszt dnia) **odczyty są na życzenie**:
`/sofa-day` nie wysyła analityków, czyta tylko `/sofa-analyze` (także „okno”,
„dodatkowo”) albo `/kupon`; odczyt, który powstał (analityk lub weryfikator),
dalej zdejmuje nogę. Wcześniej dzień robił to w krokach 5-7 `/sofa-day`. Zbiór do przeczytania
(`confidence.legs_requiring_read`): niezablokowane nogi **20 meczów o
najlepszej wartości** (od 2026-10-27; wcześniej 30) (najlepsza niezablokowana noga meczu: pewność x kurs,
pewność piłki / tenisa i oflagowanej nogi CS2 ucięta do 1/kurs + `price_gap.GAP`;
`read_order: "value"`), każda noga wydrukowanego buildera i wpisy
`runs/sofa/<data>/read_requests.json`; na budowie wstępnej dochodzi bufor
następnych meczów w tej samej kolejności (przy zbiorze stałym: następnych meczów
spoza zbioru). **Od 2026-11-25 zbiór jest stały** (`epochs.READ_SET_STICKY_FROM_UTC`,
defekt 11-15: każda przebudowa liczyła 20 najlepszych od nowa, rundy
nieprzeczytanych nóg szły 42 -> 91 -> 7 -> ... -> 0, a Leixões - Chaves weszło
do zbioru 12 min przed startem i wydrukowało się nieprzeczytane): budowa
zapisuje członków w artefakcie (`read_set_members`, odczytanych z poprzedniego
`11_coupon.json` dnia); mecz raz w zbiorze zostaje w nim do swojego startu
(jego nowe nogi też), świeża cena ani zdjęcie nogi przez odczyt go nie
wypychają; wolne miejsce zwalnia tylko mecz, który się zaczął, i bierze je
najlepszy mecz startujący ponad 30 min po budowie
(`confidence.READ_SET_ENTRY_CLOSE` = margines „okna”: 15 min kuponu + 15 min
na odczyt). Mecz bliżej startu nie wchodzi - nie jest nieprzeczytaną nogą C3 i
analityk go nie goni. Artefakt bez tego pola (dzień sprzed przełącznika)
liczy 20 najlepszych od nowa, jak dotąd. Druk się nie zmienia.

1. Zbiór, plik na sport / część (części po <= 12 całych meczów, jeden
   analityk na plik):

   ```bash
   PYTHONPATH=src:. .venv/bin/python scripts/sofa/read_set.py --date <data> --buffer 25 --split 12
   ```

   `--buffer 25` na budowie wstępnej, `--buffer 0` na końcowej. Wynik:
   `runs/sofa/<data>/read_set/read_set_<sport>[_<i>].json`.
2. Analitycy: jedna instancja na plik, wszystkie w jednej wiadomości, na
   pierwszym planie (`football` -> `sofa-analyst-football`, `tennis` ->
   `sofa-analyst-tennis`, hokej / kosz / siatka / CS2 ->
   `sofa-analyst-sport`). Każdy dostaje ścieżkę swojego raportu
   `runs/sofa/<data>/<data>_analiza_<sport>[_<i>].md` (istnieje -> następny
   wolny `_r<n>`; nigdy nie nadpisuj), **sam pisze raport** z blokami
   ```` ```json vetoes ```` (piłka / tenis) i ```` ```json reads ```` i
   zwraca ścieżkę, którą faktycznie zapisał. Nikt nie przepisuje jego
   tekstu ani tablic.
3. Scalenie zwróconych ścieżek (jedno wywołanie może wziąć kilka
   `--report`, nigdy dwa naraz), potem przebudowa:

   ```bash
   PYTHONPATH=src:. .venv/bin/python scripts/sofa/merge_reads.py --date <data> --author analyst --report <zwrócona ścieżka> [--report <...>]
   PYTHONPATH=src:. .venv/bin/python scripts/sofa/rebuild_day.py --date <data>
   ```

   `merge_reads.py` waliduje (`Veto`, `LegRead`), przenosi wcześniejsze weta,
   tylko dopisuje odczyty. Kod 0 scalone, 1 scalone z `UNMATCHED_VETO`, 2
   odmowa, nic nie zapisano - ponów tę instancję z linią odmowy i nową
   ścieżką `_r<n>` (nigdy nie poprawiaj JSON-a ręcznie).
4. Pętla C3: przebudowa przesuwa pozycje, więc po każdej:

   ```bash
   PYTHONPATH=src:. .venv/bin/python scripts/sofa/read_set.py --date <data> --unread --split 12
   ```

   i kroki 2-3 tylko na tych plikach, aż C3 będzie czyste (od 2026-11-02:
   aż `read_set.py --unread` z tymi samymi argumentami zakresu zwróci pusty
   zbiór, a C3 nie ma linii „wydrukowana mimo” WATCH / NO_BET; najwyżej 3
   rundy). Pliki sportów mierzonych z łącznie ≤ 6 meczami czyta w takiej
   rundzie **jedna** instancja `sofa-analyst-sport` (raport
   `<data>_analiza_sports_r<n>.md`); noga meczu przeczytanego wcześniej
   tego dnia ma `prior_analysis` i dostaje tylko przegląd delty. `read set: empty` przy czerwonym C3 = wydrukowana noga ma WATCH /
   NO_BET albo brak `reads.json`: przebuduj, nie czytaj. Linia `started:` w
   przebiegu `--unread` wymienia mecze pominięte, bo startują w ciągu 15 min
   (analityk i tak by je pominął, odczyt nic by nie zmienił) - C3 dalej je
   pokazuje; zgłoś je, nie czytaj.

Noga sportu mierzonego schodzi odczytem `NO_BET` / `WATCH` (ma stronę i
okres), nie wetem. `run_confidence.py` liczy go jako `reads_sport`, nigdy
`UNMATCHED_READ`; działa w COUPON_ASSEMBLY - sprawdź w `11_coupon.json`
`removed_by_reads`. Zgłoś każde `UNMATCHED_VETO` i `UNMATCHED_READ`: nic nie
zrobiło. **`[]` to zdrowa wartość domyślna wet.**

Dodatkowe odczyty na życzenie operatora: `/sofa-analyze` „dodatkowo:
<pozycje>” dopisuje do `read_requests.json` nogę, którą pozycja wskazuje
teraz (`group_key`, `market`, `line`, `direction`; `{"position": n}` tylko
gdy tam nic nie ma), z `requested_by` i `at_utc`. Prośba, która nic nie
objęła, drukuje `UNMATCHED_READ_REQUEST`.

Okno godzin (operator 2026-10-27): `/sofa-analyze dzisiaj okno 14-17` najpierw
przebudowuje dzień (`rebuild_day.py` - świeże ceny, PDF / HTML, kopia na iCloud),
potem `window_reads.py --start-from 14:00 --start-to 17:00` dopisuje do
`read_requests.json` 20 najlepszych meczów okna (czasu polskiego) wg
`confidence.read_value` - wszystkie, gdy jest ich mniej; mecz startujący za
mniej niż 30 min pominięty (15 min marginesu startu, w którym analityk mecz
pomija, + 15 min na czytanie) - jako prośby o cały mecz (każdy rynek), z polem
`window`. Dalej `read_set.py --unread --buffer 0 --split 5` (części po 5 meczów,
czytane równolegle), analitycy, scalenie i przebudowa
aż C3 czyste. Prośba nie jest werdyktem; to, co drukuje, się nie zmienia.

Przed 2026-11-02 ten krok wolno było pominąć tylko na wyraźną prośbę
operatora (C3 to pokaże). Od 2026-11-02 dzień go nie robi: nieprzeczytane
nogi zbioru C3 to jedna linia `notes (not defects)` („C3 <tag>: reads on
request - <n> read-set legs printed unread”), brak `reads.json` też notatka;
defektem C3 pozostaje wydrukowana noga z WATCH / NO_BET.

---

## 4. Przebudowa i PDF

Przebudowa to **jedno polecenie** (plan production grade F0.2) — nigdy
ręczny ciąg skryptów etapów. 2026-10-05 dwie przebudowy poszły na starych
cenach: CONFIDENCE na ofercie starszej niż 45 min opróżnił
`08_confidence.json` do nóg zablokowanych (`STALE_PRICE`), a SHADOW z
domyślnym horyzontem 3 h pominął mecz hokeja o 15:30Z.
Od 2026-12-08 przebudowa sprawdza wiek cen **drugi raz, tuż przed
FIXTURE_CHECK / CONFIDENCE** (`rebuild_plan.offer_before_confidence`): plan
ocenia ofertę na starcie, a własne kroki przebudowy (LATE_RESOLVE, SAMPLES /
SHEET po przełączniku) potrafią trwać dłużej niż margines 15 min. 12-08
15:33Z plan widział ofertę 12-minutową, SAMPLES + SHEET 89 meczów trwały
35 min i CONFIDENCE o 16:11Z odrzuciło 29 531 wierszy `STALE_PRICE` (nogi
zostały w 7 meczach); teraz w takiej sytuacji przed FIXTURE_CHECK wchodzi
OFFER (`+ OFFER` w logu).

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/rebuild_day.py --date <data> --dry-run   # plan z powodami, nic nie uruchamia
PYTHONPATH=src:. .venv/bin/python scripts/sofa/rebuild_day.py --date <data>             # przebudowa [--skip-audits]
PYTHONPATH=src:. nohup .venv/bin/python scripts/sofa/capture_closing.py --date <data> --loop >> runs/sofa/<data>/capture_closing.log 2>&1 &   # cena zamknięcia nóg (CLV), bez mostu
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_boosts.py --date <data>   # boosty; powtórz kilka razy w ciągu dnia
```

Pętla ceny zamknięcia (`capture_closing.py --loop`) startuje sama: pętle
dnia `cs2_daily.py` (z łańcucha o 23:30Z dnia poprzedniego) i
`shadow_daily.py` (04:30Z) przy swoim starcie uruchamiają ją dla swojej daty
(`capture_closing.ensure_loop`), chyba że pętla tej daty już żyje (plik pid
+ linia polecenia; druga pętla kończy się kodem 2). Uruchomiona przed
budową czeka na `11_coupon.json` do końca dnia. Polecenie wyżej jest więc
zapasowe (np. gdy łańcuch pętli dnia się przerwał). 2026-10-15 pętlę
uruchomiono ręcznie o 08:01Z, 85 min po pierwszym druku - nogi meczów z tego
okna nie mają ceny zamknięcia. `day_status.py` daje WARN
`loop:capture_closing` także przed budową, gdy pętla nie działa.

Pętla zatrzymana z zewnątrz (SIGTERM / SIGINT: `shadow_daily`, `cs2_daily`,
`capture_closing`, przechwyt testu papierowego) od 2026-11-24 pisze w swoim
logu jedną linię `[<czas UTC>] STOPPED <pętla> <data>: SIGTERM (pid ...)` i
kończy się kodem 128 + sygnał (`bet.sofa.loop_stop`). Log urwany bez tej
linii = SIGKILL albo maszyna padła. 2026-11-24 12:27Z operator kazał sesji
zatrzymać wszystkie procesy `bet` - logi urwały się bez śladu i wyglądało
to na cichą śmierć. Pętle nie wznawiają się same: po takim zatrzymaniu albo po
restarcie maszyny uruchom `ensure_bridge.py`, a potem

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/ensure_loops.py
```

Skrypt (od 2026-12-25) podnosi każdą pętlę dnia, która była zaczęta, nie
skończyła się sama i nie działa; działających nie rusza, dnia nie zaczyna, można
go puszczać dowolnie często (`--dry-run` tylko mówi). 2026-12-24 zabrakło
właśnie tego: SIGTERM o 09:14Z, pętle stały do rana, a kursów zamknięcia i
wieczornych snapshotów nie da się pobrać wstecz.

Świeże ceny mimo oferty młodszej niż limit wieku (np. przebudowa zaraz po
wydruku): `rebuild_day.py --date <d> --refresh-prices`.

Plan (`bet.sofa.rebuild_plan`, z wieku plików i zegara, bez sieci), po kolei:

- **LATE_RESOLVE** (od 2026-10-21 08:48Z, `epochs.LATE_RESOLVE_FROM_UTC`;
  poprzedzony `ensure_bridge.py`), gdy dzień ma wpis tablicy bez fixture'a,
  który startuje za więcej niż 20 min (albo zdarzenie, którego poprzedni
  późny przebieg nie doprowadził do SHEET): `run_late_resolve.py` pyta
  RESOLVE jeszcze raz tylko o te wpisy i przeprowadza **wyłącznie nowe**
  mecze przez OFFER / SAMPLES / SHEET (`--event-ids`, doklejane do 04 / 03 /
  05; stare wiersze nietknięte). Krok miękki. Ręcznie: najpierw
  `ensure_bridge.py`, potem `run_late_resolve.py --date <d> [--dry-run]`;
  zapis przebiegów w `runs/sofa/<d>/late_resolve.json`. Nowe nogi z
  meczów zbioru do przeczytania wymagają odczytu (`read_set.py --unread`;
  od 2026-11-02 tylko gdy operator prosi o odczyty).

- **OFFER** (`run_offer.py --min-minutes-to-kickoff 20`), gdy najstarsza
  cena meczu, który jeszcze można zagrać, jest starsza niż limit CONFIDENCE
  (`SOFA_PRICE_MAX_AGE_MIN`, 45 min) minus 15 min zapasu — przebudowa trwa
  minuty, a limit sprawdza CONFIDENCE, nie start przebudowy. Bez tego
  CONFIDENCE odrzuci każdą cenę (`STALE_PRICE`), a pusty wynik wygląda na
  wniosek analityczny. W epoce stats-only przesunięta cena nie odrzuca nogi,
  tylko przelicza x na świeżym kursie; SHEET po odświeżeniu nie jest
  potrzebny.
- **SHADOW** (`run_shadow.py --horizon-h <do najdalszego otwartego
  startu>`), gdy najnowsza cena otwartego meczu hokeja / kosza / siatki jest
  starsza niż `sport_day.MAX_PRICE_AGE` (3 h) minus 30 min albo ostatnia
  migawka pominęła mecz zaczynający się za jej horyzontem 3 h; **CS2**
  (`--only CS2`) na tej samej regule wieku; po świeżej migawce
  `ensure_bridge.py` + **SPORT_IDENTITY** (most).
- **SHEET** (`--only SHEET`) tylko, gdy CONFIDENCE by go odrzucił (arkusz
  nie zbudowany pod regułą stats-only, `epochs.sheet_epoch`; od włączenia pakietu w
  kolejce - `COUNT_DISPERSION`, `TENNIS_SCOPED_TABLE`, `PER_MARKET_K` włączone
  od 2026-10-09 00:00Z (`CARDS_CORRELATION` nadal `None`) - także arkusz dnia
  >= 10-09 bez jego znacznika
  `dispersion_rule` / `tennis_table_rule` / `cards_rule` / `k_rule`). Zmiany kodu
  SHEET albo jego konfiguracji polecenie nie wykrywa — wtedy najpierw
  `run_pipeline.py --only SHEET` ręcznie i napisz, co go wymusiło.
  Pod `FOOTBALL_REFEREE` SHEET wraca też, gdy wiersz kartek / fauli otwartego
  meczu ma `referee_read.status == "NO_REFEREE"`, a baza już zna sędziego
  (`referees.referee_for_event`: etykieta albo /event z RESOLVE / wcześniejszego
  FIXTURE_CHECK; `rebuild_plan.referee_now_known`, jedno zapytanie na mecz).
- **COUPON** (`--only COUPON`, `06_coupon.json` — wejście `audit_coupon`, nie
  kupon) tylko, gdy jest starszy niż arkusz / weta / odczyty.
- potem `ensure_bridge.py`, **FIXTURE_CHECK** (SHEET tej przebudowy idzie
  PRZED nim, więc sędziego, którego nazwał dopiero świeży /event, widzi
  `rebuild_plan.after_fixture_check`: `rebuild_day.py` wstawia wtedy SHEET
  zaraz po FIXTURE_CHECK, przed CONFIDENCE - audyt 2026-10-21 D7), **CONFIDENCE**,
  **SPORT_CONFIDENCE**, **COUPON_ASSEMBLY** (`build_coupon.py`), **PDF**
  (`build_coupon_pdf.py` → `KUPON_<data>.pdf` + `KUPON_<data>.html` + `12_printed.json`,
  i kopia obu plików na iCloud Drive `Kupony/<DD.MM.RRRR>/`, `bet.sofa.icloud_sync`;
  `day_status.py` `icloud` sprawdza, że jest identyczna),
  `audit_variants.py`, `audit_coupon.py`.

Dzień zakończony (żaden mecz nie da się już zagrać): ceny nie są
odświeżane, plan mówi `DAY_OVER` — ceny są historyczne i każda bramka
cenowa je odrzuci, i to jest poprawne. Każdy krok to podproces z tym samym
poleceniem co w dokumentacji; jedna zwięzła linia na krok, pełne wyjście w
`runs/sofa/<data>/rebuild_<ts>.log`, na końcu `SOFA_SUMMARY` (`stage:
REBUILD`). Kod 0 OK / 1 PARTIAL / 2 FAILED: krok FAILED zatrzymuje dalsze
(SKIPPED, ich artefakty nietknięte) — poza krokami mostu (`ensure_bridge`,
FIXTURE_CHECK, SPORT_IDENTITY), migawkami sportów (SHADOW, CS2) i COUPON (06),
które dają PARTIAL. Odmawia przy ustawionym `SOFA_NOW`, honoruje
`SOFA_RUNS_DIR`. `--skip-audits` pomija oba audyty i mówi to w podsumowaniu.

- **FIXTURE_CHECK** (`run_fixture_check.py`, most) w każdej przebudowie, po
  OFFER, przed CONFIDENCE: `/event/{id}` dla meczów drukowanych i
  przesuniętych zegarów → `fixture_status.json`. Mecz przełożony / odwołany /
  przerwany → `FIXTURE_NOT_AS_SCHEDULED` (odmowa w CONFIDENCE); świeży start
  zastępuje zamrożony zegar RESOLVE dla bramki, blokady i
  `capture_closing`. Bez mostu: `UNVERIFIED`, nic nie odrzucone, kod 1.
  403 przerywa od razu.
- `build_coupon_pdf.py` odmawia (kod 2): `STALE_CONFIDENCE`, gdy
  `08_confidence.json` jest starsze niż `05_sheet.json`, `vetoes.json`,
  `reads.json` albo kalibracja; `STALE_COUPON`, gdy `11_coupon.json` jest
  starsze niż `08_confidence.json`, `08_confidence_sports.json` albo
  `read_requests.json`. W dniu stats-only bez `11_coupon.json` nie drukuje.
- PDF zapisuje `12_printed.json` — następna przebudowa blokuje z niego nogi,
  których mecz już się zaczął (noga wydrukowana przed startem się liczy);
  noga zdjęta przed startem zostaje zdjęta.
- Buildery: wybierane i porządkowane po `combined_probability`; stakeable,
  gdy `combined_probability` × kurs po narzucie 12% ≥ 0,90
  (`stakeable_rule` „x>=0.90”). **Czytaj `stakeable_builders`, nie
  `builders`.** Superbet nie wycenia slipa jako iloczynu nóg — nigdy nie
  podawaj `odds_if_product` jako ceny.
- `run_pipeline.py --only COUPON` po zmianie wet utrzymuje `06_coupon.json`
  (selektor cenowy VALUE, **nie kupon**) zgodnym dla `audit_coupon.py`.

Jeśli dzień jest **zakończony**, nie odświeżaj ceny. Powiedz, że ceny są
historyczne i że każda bramka niżej je teraz odrzuci — bo to poprawne
zachowanie.

### Wieczorna przebudowa (od 2026-10-23)

**Kiedy:** codziennie ok. 20:00–21:00Z, ręcznie (nic jej nie uruchamia
samo). **Po co:** okno dnia sportów mierzonych sięga D+1 05:00Z (2b), więc
mecze hokeja / kosza / siatkówki / CS2 rozpoczynające się po północy UTC są
nogami kuponu D. Poranna budowa wyceni tylko te z nich, które mają już
świeżą cenę (≤ 3 h) i przypięte id; Superbet często wystawia linie później,
a cena sprzed wielu godzin to `STALE_PRICE`. Resztę dokłada wieczór.

```bash
.venv/bin/python scripts/sofa/ensure_bridge.py
PYTHONPATH=src:. .venv/bin/python scripts/sofa/rebuild_day.py --date <D> --dry-run   # plan: SHADOW/CS2 z horyzontem do najdalszego startu, SPORT_IDENTITY
PYTHONPATH=src:. .venv/bin/python scripts/sofa/rebuild_day.py --date <D>
PYTHONPATH=src:. .venv/bin/python scripts/sofa/read_set.py --date <D> --unread      # nowe nogi do odczytu (C3)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/day_status.py --date <D>
```

**Co dodaje:** nogi meczów z okna D, które jeszcze się nie zaczęły — w tym
z D+1 do 05:00Z (`window: "late"`, z pliku migawek D+1, `source_date` D+1).
Plan przebudowy sam odświeża ceny SHADOW / CS2 i identyfikacje (most).
**Nogi poranne zostają zablokowane** — wydrukowane przed startem nie
zmieniają się; noga zdjęta przed startem zostaje zdjęta. Nowe nogi z
pierwszych 20 meczów wartości wymagają odczytu analityka (`/sofa-analyze`;
od 2026-11-02 tylko na życzenie operatora), potem jeszcze jedna przebudowa. Jeśli `day_status.py` pokaże
`loop:capture_closing` WARN (pętla kursów zamknięcia skończyła się po
ostatnim porannym meczu), uruchom ją: `capture_closing.py --date <D> --loop`.
**Rozliczenie:** poranne kroki pętli (05:00Z / 05:15Z D+1) rozliczają plik
D+1 do D+1 05:00Z (`settle_cs2.py` / `settle_shadow.py --date <D+1>
--kickoff-before <D+1>T05:00:00Z`); SETTLE_AFTER to 4 h, więc mecz po ok.
01:15Z rozlicza się dopiero dzień później, przy rozliczeniu D+1. Dziennik
(`record_results.py`) bierze ocenę z pliku `source_date` nogi.

### Kupon z czatu na kurs docelowy (poza pipeline'em)

Skrót: **`/kupon 11-13`** (opcjonalnie `~4`, `x2`, `3 nogi`, `buildery`,
`pewny`) — operator podaje tylko godziny, reszta poniżej dzieje się sama.

**`pewny`** (`build_slip.py --safest`, operator 2026-11-01: „chcę żeby
weszło, nawet jak mniej zarobimy”): kupon z najwyższą zmierzoną szansą przy
iloczynie kursów nóg ≥ cel - domyślnie i najniżej 1,14 (poniżej wygrana po
podatku 12% zwraca mniej niż stawka; przy 1,14 mniej więcej samą stawkę),
`pewny ~1.3` daje więcej przy niższej szansie. Szuka po całej puli: nogi już
przeczytane zostają tylko, gdy ich szansa jest najwyżej 1 pp niższa od
najpewniejszego kuponu puli. Nagłówek kuponu mówi, ile zwraca wygrana
(0,88 × iloczyn − 1). Pewniejszy kupon to niższy kurs - strata na dłuższą
metę ta sama.

Gdy operator prosi o kupon AKO „na ~4” (także w oknie godzin, np. 10:00–12:00,
albo kilka rozłącznych), skład robi skrypt, nie ręka — tylko z nóg
`11_coupon.json`, bez sieci, bez stawki i bez ceny kuponu — a każdą nogę
czyta analityk:

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/build_slip.py --date <data> --target 4 \
    --start-from 10:00 --start-to 12:00 \
    --read-set-dir runs/sofa/<data>/read_set_slip
```

- **Przepływ najmniejszej straty** (zgoda operatora 2026-10-31; backtest
  walk-forward 10-13..10-26, hold-out 10-27..10-30, ceny porannego wydruku,
  podatek 12% - `docs/sofa/evidence/slip_flow_backtest_2026-10-31.md`):
  **żaden przepływ nie wychodzi nad zero po podatku**. Hold-out po podatku:
  pojedyncze −16,6%, losowe 2 nogi −19,0%, 3 nogi −30,2%, 2-4 nogi na ~3
  −28,5%, stary cel (maks. iloczyn pewności, do 5 nóg) −31,5%; noga kuponu
  zwraca ok. 0,946 swojej ceny (trafienie 0,782 vs 1/kurs 0,827, 49 189 nóg
  10-20..10-30). Stąd:
  - **najmniej nóg, które sięgają celu** (operator 2026-11-20, „nie
    limituj”): bez limitu nóg (sufit 10), najpierw najmniejsza liczba nóg z
    iloczynem kursów ≥ cel, potem najwyższa zmierzona szansa wśród takich
    kuponów (do 20.11 maks. szansy po każdej liczbie nóg - dało 5 nóg, gdzie 4
    sięgały ~5); kupon od 3 nóg podaje koszt każdej nogi; `--max-legs N` tylko
    na prośbę operatora;
  - **cel poza zasięgiem limitu** (np. ~4 przy `--max-legs 2`, nogi po maks. 2,00): pierwsza
    linia „Na ~4 trzeba 3 nóg - każda kolejna noga to ok. −4% więcej; z 2
    nogami najbliżej ~X”, kupon najbliższy pod celem (najwyższy iloczyn
    osiągalny limitem, przy nim najlepsza szansa), oznaczony „Cel ~X NIE
    osiągnięty”, kod wyjścia 1 - nigdy cicha dodatkowa noga;
  - **niska marża**: noga z dwustronnej drabinki z overround < 0,08 dostaje w
    wyszukiwaniu +0,25% względnej szansy (rozstrzygnięcie remisu; zmierzone
    +2,2 pp [+0,1; +4,2] w obrębie rynku na dev, na hold-oucie
    niepotwierdzone - więc nigdy bramka); kolumna „marża” („1-str.” = rynek
    jednostronny);
  - **linia pieniędzy** zamiast „zwrotu wg naszych liczb” z pewności: „oczekiwany
    zwrot po podatku ≈ 0,88 × 0,96^n − 1 = −X% stawki (zmierzone: pula
    /kupon - próbka meczu ≥ 8, kurs nie urósł > 2%; nogi kuponu
    10-13..10-30, n 36 940; podatek 12%) - przewagi nad ceną nie ma (...)” - druga linia i nagłówek
    każdego kuponu z samych singli; pojedyncza poniżej kursu 1,136 ma dopisek
    „wygrana zwraca mniej niż gotówka”. Kupon z builderem nie dostaje wzoru na
    nogę dla buildera: zmierzone liczby builderów (−16,6% dev / −45,8% hold-out
    po podatku przy 0,90 × iloczyn) i „kurs buildera decyduje ekran Superbetu”;
    kupon builder + single podaje obie części osobno, bez łącznej liczby.

- **Przebudowa /kupon 2026-10-31** (`docs/sofa/evidence/kupon_od_nowa_2026-10-31.md`;
  ok. 1 800 komórek, dev 10-13..10-24, walidacja 10-25..10-28, hold-out
  10-29..10-30 raz, po zamrożeniu reguł): **żadna definicja „mocnej
  statystycznie nogi” nie odróżnia dobrej nogi od złej przy tej samej cenie**
  (własna próbka, co traci rywal, mecze obu drużyn, udział ligi, h2h, sędzia,
  model, pewność nad 1/kurs, ich zgodność) i żaden ranking nie bije
  losowego. Wdrożone jako filtr jakości, nie przewaga:
  - **pula = nogi z własną próbką meczu ≥ 8** (`slip_builder.MIN_SAMPLE`;
    odrzucone „bez próbki meczu” / „mikropróbka” - mikropróbka 1-7 meczów
    zmierzona −9,8 / −23,2 pp względem pasma ceny); noga CS2 z silnika
    przechodzi; `--allow-no-sample` tylko na prośbę operatora (np. unders
    kartek czerwonych / karnych ze stawki ligi: +3,8 / +7,1 / +6,0 pp nad
    pasmem, ale −8..−12% jako pojedyncza po podatku);
  - **świeży kurs tuż przed odpowiedzią**: wybrane nogi dopytane (piłka /
    tenis: oferta Superbetu przez `OfferFetcher`, z jego bezpiecznikiem;
    sporty: zdarzenie pytane w Superbecie od razu, migawka pętli sprzed
    startu jako zapas); noga, której kurs urósł
    > 2% (`PRICE_RISE_DROP`; zmierzone −3,8 / −5,7 / −3,1 pp) albo zeszła z
    oferty, wypada i kupon składa się bez niej (do 4 rund; jedno zapytanie na
    mecz rozstrzyga wszystkie nogi puli z tego meczu - 04.11 Superbet zdjął
    całe VK Dragoman - CSKA Sofia poza „Zwycięzcą”, a każda runda trafiała w
    kolejną zdjętą nogę; noga wybrana, a niedopytana po ostatniej rundzie,
    wypada i kupon składa się tylko z dopytanych - „nie dopytana przed
    odpowiedzią (rundy dopytań wyczerpane)” w Odrzuconych); niższy świeży kurs
    zastępuje kuponowy. Kolumna „kurs kuponu → teraz”, „nie dopytano” =
    sprawdź ekran. Ruch może przyjść później (31.10: Bernau 1,52 do 26 min
    przed startem, potem 1,65) - kupon podany długo przed startem puść
    jeszcze raz przed postawieniem; `--no-fresh-price` wyłącza dopytanie;
  - **kolumny dowodów** (model, próbka k/n - pogrubiona poniżej 1/kurs,
    zestawienie, liga, h2h, sędzia; `bet.sofa.slip_evidence`, cięte na start
    meczu) - tylko do wglądu, nigdy bramka ani ranking.

- **Wszystkie rynki, jedna pula** (decyzje operatora 2026-10-20 / 10-26 /
  10-31): wyszukiwanie idzie po wszystkich nogach naraz; żadna rodzina rynku
  nie ma pierwszeństwa (rekord „rodzin na plusie” usunięty 2026-10-31:
  „pipeline powstał po to, aby głęboko analizować i bazować na statystykach”).
  Pierwsza linia mówi najpierw „nie”: ile z zamówionych kuponów dzień daje
  („dzień cienki - masz N” / „dziś żadnego”). Stare flagi `--any-family` /
  `--allow-rest` / `--no-refresh-record` są przyjmowane i nic nie robią.
- **Buildery** (domyślnie wyłączone, tylko na prośbę operatora; odpowiedź
  podaje wtedy zmierzone −16,6% dev / −45,8% hold-out po podatku przy 0,90 ×
  iloczyn): `--builders` dodaje buildery dnia jako opcję ich meczu - kurs w
  wyszukiwaniu = iloczyn kursów nóg (zasada operatora), tabela mówi, że Superbet
  liczy buildera niżej (8,8-19,6%) i decyduje ekran; szansa = `combined_probability`
  obniżona tylko o cenę nogi powyżej ceny (min(pewność, 1/kurs) każdej nogi); analityk czyta każdą nogę buildera,
  odrzucenie jednej usuwa builder.
- **Algorytm**: dokładny problem plecakowy z wyborem (jedna noga z meczu) —
  maksymalna zmierzona szansa kuponu przy iloczynie kursów ≥ cel; to samo
  wybiera najmniej nóg, bo każda noga traci podobnie w każdym przedziale kursu
  (10-13..10-19: 1.10–1.30 ROI −5,1%, 1.30–1.70 −4,2%, różnica +0,9 pp
  [−1,0; +2,8]). Stan trzyma dokładny logarytm kursu (koszyki 0,0001 do
  odcięcia Pareto) — kupon 2,00 × 2,00 na cel 4 jest znajdowany, a
  znaleziony zawsze sięga celu. Sprawdzone pełnym przeglądem na losowych danych.
- **Szansa nogi** = min(pewność, 1/kurs) - własne statystyki nogi (pewność
  niesie już dowód linii: offset i limit pasma cen), nigdy powyżej ceny: noga
  każdego sportu z pewnością powyżej ceny liczona po cenie (z `price_gap` czy
  bez; bez progu `price_gap.GAP`, poprawka 2026-10-31).
- **Czytanie**: skrypt zapisuje nieczytane nogi kuponu (z `--reserve 1`
  także kuponu zapasowego; domyślnie wyłączone — plecak liczy wszystko od
  nowa, więc zamiennik rzadko pochodzi z zapasu) do
  `read_set_slip_<sport>.json`; analityk danego sportu czyta plik i pisze
  raport `<data>_analiza_<sport>_kupon_<HHMM>_<runda>.md`; scala się ścieżkę
  z linii `raport:` analityka:
  `merge_reads.py --slip --author analyst --report <ścieżka> --read-set <plik>`
  (`UNMATCHED_READ` / `LEG_WITHOUT_READ` = odczyt bez nogi / noga bez odczytu
  — wraca do analityka). Noga z WATCH / NO_BET / wetem wypada razem z
  trudniejszymi progami tej samej zmiennej (WATCH na OVER 7.5 zdejmuje też
  OVER 8.5), a ponowne uruchomienie liczy kupon od nowa z następną najlepszą
  nogą — i ją też daje do czytania. Koniec, gdy skrypt pisze „Każda noga
  kuponów ma KEEP analityka” (najwyżej 3 rundy; nieczytana noga jest tak
  nazwana). „KEEP (kupon dnia)” = poranny odczyt kuponu dnia, „KEEP (10:42)”
  = odczyt kuponu z czatu starszy niż 3 h (merge `--slip` stempluje
  `read_at_utc`, nowszy odczyt tej samej nogi zastępuje starszy KEEP, nigdy
  WATCH / NO_BET) — oba możliwe, że sprzed składów, więc żaden nie zwalnia
  nogi z odczytu: skrypt daje je analitykom jak nieczytane (operator
  2026-10-21: poranne KEEP kuponu 16-18 nie widziały rezerwowego bramkarza i
  ściany 12 gemów). Wyszukiwanie najpierw składa kupon z nóg ze świeżym KEEP tego kuponu;
  nieczytaną nogę bierze tylko wtedy, gdy z nich nie da się dojść do celu
  (operator 2026-10-21: każda runda wymieniała przeczytane nogi na nowe). Przy
  remisie (różnica szansy < 0,25% na nogę)
  wyszukiwanie woli nogi z świeżym KEEP tego kuponu, żeby pętla
  nie wymieniała ich na nieczytane.
- **Jeden rynek**: kupon z ≥ 3 nogami jednego rynku (sport, rynek, kierunek;
  albo cały z jednego) dostaje linię „Uwaga: N z M nóg jednego rynku” —
  ostrzeżenie, nie bramka. Werdykty idą przez
  `merge_reads.py --slip` do `reads_slip.json` / `vetoes_slip.json` — kupon
  z czatu je czyta, kupon dnia **nie** (prośba o typy nie rusza kuponu).
- **Wiek ceny**: kolumna „cena sprzed” i linia „Cena starsza niż limit
  pipeline'u” (45 min piłka / tenis, 3 h sporty; u piłki to co najmniej wiek
  kuponu, „≥”) — skrypt nie odświeża cen, rozstrzyga kurs na ekranie.
- Okno powinno zaczynać się ≥ 30 min później — nogi startujące w trakcie
  czytania wypadają.

---

## 5. Weryfikacja — nie do pominięcia

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_coupon.py --date <data>
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_variants.py --date <data>
```

`audit_coupon` sprawdza arytmetykę `05_sheet.json` / `06_coupon.json`
(selektor cenowy). `audit_variants` sprawdza kupon: C1 (świeżość artefaktu i
PDF), C2 (każdy wydrukowany singiel spełnia swoje pokrętła), C3 (odczyty
analityka na zbiorze `legs_requiring_read` - od 2026-11-02 nieprzeczytane nogi
tylko notatką; żadna wydrukowana noga z WATCH / NO_BET), U1 (kolejność `coupon_order`), U2 (epoka `stats_only` na świeżych
singlach piłki i tenisa), U3 (każda świeża noga sportu odtworzona z surowej
migawki Superbetu). Kod 0 brak znalezisk, 1 znaleziska, 2 zły plik.

Potem oddaj dzień agentowi `sofa-verifier` (`/sofa-verify`). Protokół:
[`VERIFY_PROTOCOL.md`](VERIFY_PROTOCOL.md). Audyt sprawdza wiersz wobec niego
samego; agent robi cztery rzeczy, których audyt nie umie — odtwarza wiersz
z `03_samples.json`, sprawdza mapowanie `subject` na stronę, dopytuje Superbet
o żywą cenę i testuje rozkłady pod kątem antyselekcji. Sam pisze raport
`runs/sofa/<data>/<data>_weryfikacja[_r<n>].md` z jednym blokiem
```` ```json reads ````; scal go zwróconą ścieżką i przebuduj - nigdy nie
dopisuj odczytów ręcznie:

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/merge_reads.py --date <data> --report <zwrócona ścieżka> --author verifier
PYTHONPATH=src:. .venv/bin/python scripts/sofa/rebuild_day.py --date <data>
```

Potem ponownie `audit_variants`; C3 z nieprzeczytanymi nogami -> pętla C3
z kroku 3 (od 2026-11-02 to notatka - pętla tylko, gdy operator prosi o odczyty).

---

## 6. Co zrobić, gdy…

(2026-10-12) Krok pętli dłuższy niż 6 h (`cs2_daily.STEP_TIMEOUT_S`) jest zabijany
razem z grupą procesów i zapisany `STEP_FAILED TIMEOUT` - pętla idzie dalej jak po
każdym błędzie. `day_status.py` ostrzega też o identyfikacji meczów sportów
(`identity`: każde BRIDGE_ABORTED albo udział poniżej hokej 85% / koszykówka 75% /
CS2 45% / siatkówka 25% przy >= 10 meczach; duplikaty 1x1 CS2 nie liczą się).
Od 2026-12-08 przebieg SPORT_IDENTITY przerwany jednym 403 (`aborted`)
czeka `ABORT_RETRY_WAIT_S` (120 s) i raz jeszcze pyta mecze `BRIDGE_ABORTED`
(`aborted_then_retried` w pliku); drugie 403 zostaje. 12-08 o 18:02Z jedno
403 wśród odpowiedzi 200 zostawiło 7 otwartych meczów bez identyfikacji do
następnego przebiegu pętli. Po epizodzie 403 sprawdź też
`runs/sofa/run.log.jsonl` (`"status": 403`) - log mostka kodów nie zapisuje.


| sytuacja | reakcja |
|---|---|
| kupon wyszedł pusty | **Nie przebudowuj w kółko.** Powiedz, **która bramka** go opróżniła. Sprawdź `06_dropped.json` — na 2026-09-21 wszystkie 118 wierszy VALUE padło na `DISAGREES_WITH_PRICE` (84) i `KICKOFF_TOO_SOON` (34). |
| zmienił się kod po zbudowaniu arkusza | `/sofa-rebuild` — przebudowa z artefaktów, bez SAMPLES (most tylko dla FIXTURE_CHECK). Napisz, **co** się zmieniło: przeliczony arkusz nie jest porównywalny z poprzednim. |
| kupon jest, operator chce odczytu analityków (od 2026-11-02 tylko na życzenie) albo więcej | `/sofa-analyze` (także „dodatkowo: <pozycje>” albo „okno 14-17” → `read_requests.json`) — analitycy, scalenie wet i odczytów, przebudowa. |
| sport `NOT_CALIBRATED` / `NOT_IDENTIFIED` | Nogi tego sportu się nie drukują; kupon reszty jest ważny. Kalibrację fituje się tylko między dniami (`fit_sport_confidence.py --before <d>`); brak tożsamości — SPORT_IDENTITY jeszcze raz, gdy most żyje. |
| po refitcie krzywych (piłka, tenis albo sporty) | Między dniami: `fit_sport_confidence.py --sport all --before <d> --dry-run --rows-out <dir> --out <dir>/cal.json` (ok. 15 min na sport, nic nie instaluje), potem `fit_line_evidence.py --before <d> --sport-rows-dir <dir>` — korekta liczona jest względem krzywych zainstalowanych **teraz**, więc stara korekta nie pasuje do nowych krzywych. |
| dużo `NO_LINE_EVIDENCE` | Rynek bez krzywej czeka na >= 50 własnych rozliczonych linii w kubełku `p`; przybywa ich z każdym rozliczonym dniem (`refresh_line_evidence.py` co rano, krok 1a). To nie cięcie z nazwy, tylko brak pomiaru. |
| refit krzywych sportów w ciągu dnia | Nie instaluj nad `config/sofa_sport_confidence_calibration.json` w trakcie dnia. Złóż dopasowanie w `config/sofa_sport_confidence_calibration.next.json` z `"effective_from": "<D+1>"`: SPORT_CONFIDENCE i audyt U3 dnia ≥ D+1 czytają ten plik (`sport_confidence.calibration_path_for`). Dowód z linii licz względem niego: `fit_line_evidence.py --sport-calibration config/sofa_sport_confidence_calibration.next.json`. Po tym dniu przenieś `.next.json` nad główny plik. |
| stała albo baza wygląda źle | Zgłoś. Fitowanie to osobna, świadoma decyzja `sofa-settler` i **nigdy nie dzieje się w środku dnia**. |
| most padł w połowie SAMPLES | Uruchom `ensure_bridge.py` (kod 2 = zamknij Chrome całkowicie i powtórz), potem `--from-stage SAMPLES --run-id <ten sam id>`. Artefakty z dysku zostają. |
| długi backfill historii (listingi, statystyki, składy) | Tylko przez `backfill_driver.py --preset {listings\|stats\|night} --log runs/sofa/backfill/<nazwa>.log` (albo `--plan <plik.json>`; `--dry-run` pokazuje etapy). Kawałki po 7 min, czeka na przebudowę / rozliczenie / dziennik; rano dodaj `--yield-to-build` (ustępuje BOARD..SHEET dzisiejszego dnia). Trzy razy otwarty bezpiecznik (403 „challenge” 2026-10-22) = sonda mostu co 15 min do 6 h i wznowienie; dopiero potem `STOP` w logu i `day_status.py` ostrzega `backfill`. Nic z tego nie zmienia kuponu. |
| brakuje `05_sheet.json` | Nie ma czego przebudowywać — dzień potrzebuje `/sofa-day`. |
| brakuje `02_fixtures.json` | Stop. Bez niego COUPON nie nazwie meczu, nie zastosuje bramki kickoffu, a `determine_side` nie rozwiąże `subject` na stronę. |

---

## 7. Bramki przed commitem

```bash
.venv/bin/python -m pytest tests/sofa -q
.venv/bin/python -m ruff check src/bet/sofa scripts/sofa
.venv/bin/python -m mypy --strict --no-incremental src/bet/sofa scripts/sofa
```

`ruff` i `mypy` mają **zastaną bazę błędów** (odpowiednio ~100 i ~129 w 10
plikach). Nie porównuj licznika z zerem ani z HEAD — w drzewie bywają cudze
niezacommitowane zmiany. Sprawdzaj, czy błąd wskazuje na linię, **którą sam
napisałeś**.

`ruff` **nie łapie** duplikatu w enumie. Po zmianie w enumie uruchom import.

---

## 8. Raport dnia

Wzór jest w [`AGENTIC_FLOW.md`](AGENTIC_FLOW.md), część 8: jeden kupon,
sekcje per sport, przeczytany zbiór C3 (20 meczów o najlepszej wartości), liczba nóg poza nim, nogi zdjęte
(`removed_by_reads`) z autorem i powodem, D-1 (7c per sport + suma, zwroty,
7i, dziennik per epoka, CLV), audyty C1–C3 / U1–U3, weryfikacja.

Raporty z konkretnych dni i historia znalezisk: [`history/`](history/).
