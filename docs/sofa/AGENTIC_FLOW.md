# `sofa` — orkiestracja agentowa

Kto co uruchamia, w jakiej kolejności, co wolno każdemu agentowi i gdzie
przebiega przekazanie. Mechanika etapów: [`PIPELINE.md`](PIPELINE.md);
kolejność dnia i „co jeśli”: [`RUNBOOK.md`](RUNBOOK.md). Tutaj są **role**.
Źródłem prawdy są pliki w `.claude/` — ten dokument je streszcza.

---

## 1. Inwentarz — co jest w `.claude/`

### Jeden właściciel każdej procedury

| procedura | właściciel (plik, który ją opisuje) | kto ją uruchamia |
|---|---|---|
| cały dzień | `.claude/commands/sofa-day.md` | sesja główna (`/sofa-day`) albo agent `sofa-runner`, który czyta ten sam plik |
| odczyt analityków | `.claude/commands/sofa-analyze.md` | `/sofa-analyze`; kroki 5–7 dnia powtarzają tylko jego polecenia |
| przebudowa | `.claude/commands/sofa-rebuild.md` | `/sofa-rebuild`; każdy krok dnia, który przebudowuje |
| rozliczenie D-1 | `.claude/agents/sofa-settler.md` | `/sofa-settle` i krok 1 dnia uruchamiają agenta |
| weryfikacja | `.claude/agents/sofa-verifier.md` | `/sofa-verify` i krok 8 dnia uruchamiają agenta, potem scalają i przebudowują |

Procedura jest zapisana raz. Komenda, która uruchamia agenta, mówi tylko,
**co** ma być zrobione i w jakiej kolejności; polecenia zna właściciel.

### Komendy (`/…`)

| komenda | co robi | sieć |
|---|---|---|
| `/sofa-day [data]` | most → `sofa-settler` (D-1) → dowody linii → BOARD…COUPON → CONFIDENCE → SHADOW / CS2 → SPORT_IDENTITY → SPORT_CONFIDENCE → COUPON_ASSEMBLY → `rebuild_day.py` (PDF) → `sofa-verifier` (od 2026-11-02 bez analityków - odczyty na życzenie: `/sofa-analyze`, `/kupon`; wcześniej: analitycy → `merge_reads.py` → `rebuild_day.py` → pętla C3) → przebudowa → `day_status.py` → raport | Sofascore (most) + Superbet |
| `/sofa-analyze [data] [okno 14-17] [dodatkowo: …]` | prośby operatora do `read_requests.json` (okno: najpierw przebudowa ze świeżymi cenami, potem 20 najlepszych meczów okna, `window_reads.py`), `read_set.py`, analitycy, `merge_reads.py`, przebudowa, pętla C3 | Superbet (gdy cena stara) |
| `/sofa-rebuild [data]` | przebudowa z artefaktów jednym poleceniem `rebuild_day.py` | Superbet (stara cena), most dla FIXTURE_CHECK / SPORT_IDENTITY |
| `/sofa-verify [data]` | `sofa-verifier`, scalenie jego odczytów, przebudowa | Superbet (ceny na żywo) + web |
| `/sofa-settle [data]` | `sofa-settler` dla dnia zakończonego | Sofascore (most) |
| `/kupon 11-13 [~4] [x2] [pewny]` | kupon z czatu (AKO) na okno startów: `build_slip.py` (`pewny` = `--safest`, operator 2026-11-01: najwyższa zmierzona szansa przy iloczynie ≥ cel, najniżej 1,14; przeczytane nogi tylko w granicy 1 pp od najpewniejszego kuponu puli) - przepływ najmniejszej straty (operator 2026-10-31): domyślnie 2 nogi (więcej tylko na prośbę, `--max-legs`), buildery tylko na prośbę (`--builders`), cel poza zasięgiem limitu nóg mówiony w pierwszej linii, pula = nogi z własną próbką meczu ≥ 8 (CS2 silnik bez próbki przechodzi; `--allow-no-sample` na prośbę), wybrane nogi dopytane o świeży kurs tuż przed odpowiedzią (sporty: zdarzenie pytane w Superbecie od razu, migawka pętli jako zapas - od 02.11) i zdjęte, gdy kurs urósł > 2% lub zeszły z oferty (jedno zapytanie na mecz rozstrzyga wszystkie jego nogi puli; noga niedopytana po 4 rundach wypada, kupon tylko z dopytanych - 04.11 Dragoman), sekcja „Ekspozycja” - nogi / mecze z wcześniejszych kuponów dnia (`runs/sofa/<d>/slips/*.json`; tylko ostrzeżenie, `--new-matches` je pomija), odczyty kuponów z czatu w `analyses_slip.json` (następny /kupon: przebieg delta), kolumny dowodów (model, próbka, zestawienie, liga, h2h, sędzia) tylko do wglądu, „przewagi nad ceną nie ma” (przebudowa 31.10, `docs/sofa/evidence/kupon_od_nowa_2026-10-31.md`), linia pieniędzy 0,88 × 0,96^n − 1 (builder: zmierzone liczby builderów, decyduje ekran; jedna pula wszystkich nóg, każda na własnych statystykach, szansa nogi min(pewność, 1/kurs) - bez rodzin na plusie od 2026-10-31), analitycy czytają każdą nogę (`merge_reads.py --slip`), odrzuconą zastępuje następna; skill `bet-slip-audit`. Kuponu dnia nie dotyka | Sofascore (most: h2h, składy) |

Argument: `dzisiaj` / `wczoraj` / `YYYY-MM-DD`; pusty = dzisiaj. Piłka i
tenis: doba UTC; hokej / kosz / siatka / CS2 od 2026-10-23: [koniec(D-1),
D+1 05:00Z) (`sport_identity.day_window`).

### Agenci

| agent | rola | model | pisze |
|---|---|---|---|
| `sofa-runner` | dzień jako podagent: czyta i wykonuje `sofa-day.md`, zwraca raport dnia | sesji | dane tylko przez skrypty |
| `sofa-analyst-football` / `-tennis` | odczyt nóg ze swojego pliku `read_set`, weta + jeden odczyt na nogę | `sonnet` (operator 2026-12-01: koszt, usunięcia bez zmierzonej wartości) | **tylko swój raport** |
| `sofa-analyst-sport` | to samo dla sportu mierzonego (hokej / kosz / siatka / CS2; w rundzie re-read kilka małych plików sportów naraz); tylko odczyty (strona, okres) | `sonnet` (operator 2026-10-26: koszt) | tylko swój raport |
| `sofa-verifier` | adwersaryjna weryfikacja zbudowanego dnia; nogi, których by nie postawił, jako odczyty `author: "verifier"` | sesji | tylko swój raport |
| `sofa-settler` | rozliczenie D-1, audyty, dziennik, opinia o refitowaniu (domyślnie „nie”) | `sonnet` | nic |
| `sofa-market-scout` | czy da się postawić i czy warto tej ceny; ślepa plama `unmapped_markets` | `sonnet` | `runs/sofa/<d>/market_coverage.json` / `.md` przez `report_market_coverage.py` (gdy ich brak) |

- **Żaden agent nie ma `Write` ani `Edit`.** Przebieg, który potrzebuje
  edycji pliku, potrzebuje człowieka. Raport analityk i weryfikator zapisują
  jednym heredokiem przez Bash; dane dnia powstają tylko przez skrypty.
- **Agenci nie dostają `CLAUDE.md`** (`omitClaudeMd: true` w każdym
  `sofa-*`). Ich wspólnym kontraktem jest wczytany skill `sofa-pipeline`;
  `CLAUDE.md` jest dla sesji głównej.
- **Routing modeli:** `sofa-settler` i `sofa-market-scout` biegną na
  `sonnet` (uruchamianie skryptów i raport; refit i tak wymaga zgody
  operatora), wszyscy analitycy też - sport od 2026-10-26, piłka i tenis od
  2026-12-01 (operator: koszt ~$200/mies.; ich usunięcia nie poprawiały
  kuponu, audyt harnessu 2026-12-01). Weryfikator i runner - na modelu sesji
  (bez linii `model:`).
- **Effort i limit tur przypięte** (audyt harnessu 2026-12-01): każdy
  `sofa-*` ma `effort: medium` i `maxTurns` (~2x najdłuższego zmierzonego
  przebiegu: analityk piłki 160, tenisa 120, sportów 60, weryfikator 220,
  settler 140, runner 220, scout 100). Bez tego agent dziedziczył effort
  sesji - weryfikator 9 z 35 razy biegł na `low`, runner zawsze. `maxTurns`
  to bezpiecznik na pętlę, nie limit pracy (`tests/sofa/test_harness_budget.py`).
- **Reguły usunięć od raportów z 2026-12-02** (`report_check.STRICT_REMOVALS_DATE`,
  merge odrzuca raport): `USUNIĘCIE SZEROKIE` - WATCH / NO_BET z pustym
  `market`, `subject` albo `direction` (zdejmował każdą nogę meczu);
  `FAKT STARSZY NIŻ CENA` - usunięcie / weto oparte tylko na faktach
  `[WEB: ...]` opublikowanych przed D-1; `KEEP ZBIORCZY` blokuje. Każdy blok
  ```json jest sprawdzany tak, jak czyta go merge (wcześniej inna etykieta
  omijała kontrolę). Hook łapie też `tee -a`, `cp` / `mv`, `sed -i`, zapis
  przez zmienną. Pomiar 10-27..11-30: nogi zdjęte przez analityków dały
  ROI +7.9% [+0.8, +15.7] (105 nóg) przy -4.7% zostawionych.
- **CLAUDE.md skrócony do zasad** (82 KB -> 26 KB, 2026-12-01): pełne sekcje
  reguł (artefakty, pewność, co drukuje, sporty, rozliczenie, wszystkie opcje
  wejść) są dosłownie w
  `.claude/skills/sofa-pipeline/references/coupon-rules.md`; sesja główna
  czyta stamtąd sekcję przed zmianą lub pomiarem.
- Definicje agentów i skille wczytują się na starcie sesji: poprawka wchodzi
  w **następnej** sesji — nie pisz, że „już działa”.

### Skille

| skill | do czego | wczytany do |
|---|---|---|
| `sofa-pipeline` | wspólny kontrakt: kupon, etapy, reguły druku, kanały (weta, odczyty, prośby), twarde zasady | każdego agenta `sofa` |
| `sofa-analysis-core` | kontrakt analityka: plik `read_set`, kolejność artefaktów, punkt decyzyjny, bloki JSON, raport do pliku | trzech analityków |
| `football-analysis` / `tennis-analysis` | metoda sportowa | analityk danego sportu |
| `sport-analysis` | metoda sportów mierzonych: co wyceniło nogę (model wyniku, silnik CS2, model zawodnika, dowód linii), tożsamość i zakres, decydujące fakty przedmeczowe sportu (bramkarz, raport kontuzji i back-to-back, szóstka, piątka i pula map), sekcja meczu (od 2026-10-26) | `sofa-analyst-sport` |
| `bet-slip-audit` | wycena slipa z ekranu operatora; własny Bet Builder operatora (zrzut) -> najpierw `build_slip.py --check` (tylko odczyt; szansa nogi vs 1/kurs, wspólne k/n nóg - częstość, nie prawdopodobieństwo; bez iloczynu szans); pętla `/kupon` | na żądanie |

Gdy dwa źródła mówią co innego: **kod > artefakt > skill > plik agenta**.

---

## 2. Pełny dzień agentowo

```
operator: /sofa-day 2026-10-20
   │
   ├─ 0. most          ensure_bridge.py (liczy się wiek pobrania, nie ok:true)
   ├─ 1. D-1           Task → sofa-settler (sesja główna: w tle, powiadomienie o końcu; podagent:
   │                   pierwszy plan): SETTLE, CS2_SETTLE / SHADOW_SETTLE tylko gdy pętla D-1 nie żyje,
   │                   audit_settle_identity, resettle_sweep, record_results, audit_ledger, audit_clv,
   │                   audit_settlement 7c / 7i; BOARD w sesji głównej obok; RESOLVE po powrocie
   ├─ 1a. dowody linii najpierw część mostowa (refresh_sport_history.py, backfill_event_stats.py —
   │                   pisze data/sofa.db, więc przed RESOLVE), potem dopasowania
   │                   refresh_line_evidence.py --before <D> --skip-history (tylko czytają bazę)
   │                   w tle obok kroku 2; krok 3 czeka na ich „EXIT”
   ├─ 1b. pętle        cs2_daily / shadow_daily --chain (warunki startu: sofa-day.md);
   │                   capture_closing startują pętle same
   ├─ 2. dzisiaj       run_pipeline.py: BOARD (nadaje run_id, odczyt z linii SOFA_SUMMARY)
   │                   → RESOLVE → OFFER → SAMPLES → OFFER → SHEET → COUPON (nohup, log, krótkie grep)
   ├─ 3. CONFIDENCE    run_confidence.py (tymczasowy) - tylko gdy ten przebieg ma analityków
   │                   (od 2026-12-01; bez nich pierwsze CONFIDENCE robi rebuild_day.py w kroku 7)
   ├─ 4. sporty        SHADOW, CS2 → ensure_bridge.py → SPORT_IDENTITY (zawsze)
   │                   → SPORT_CONFIDENCE → COUPON_ASSEMBLY (11) - tylko z analitykami
   │                   bez PDF: wydruk tymczasowy zablokowałby nieprzeczytane nogi
   │                   od 2026-11-02 (READS_ON_REQUEST) kroki 5-6 i pętla C3 odpadają:
   │                   odczyty tylko na życzenie (/sofa-analyze, /kupon); 7 = rebuild_day.py
   ├─ 5. analitycy     (do 11-01) read_set.py --buffer 25 --split 6 → jedna instancja na plik,
   │                   wszystkie w JEDNEJ wiadomości, na pierwszym planie
   ├─ 6. scalenie      merge_reads.py --report <ścieżka ZWRÓCONA przez analityka> [--report …] --author analyst
   ├─ 7. przebudowa    rebuild_day.py (pierwszy PDF) → audit_variants C3;
   │                   pętla: read_set.py --unread --split 6 → analitycy (_r<n>) → scalenie
   │                   → przebudowa; najwyżej 3 rundy
   ├─ 8. weryfikacja   Task → sofa-verifier → merge_reads.py --author verifier (--dry-run najpierw) → rebuild_day.py
   ├─ 9. stan          day_status.py (icloud OK: md5 lokalnie = iCloud); capture_closing tylko przy WARN; run_boosts.py
   └─ raport           wzór w części 8
```

Okno godzin w ciągu dnia (`/sofa-analyze dzisiaj okno 14-17`, operator 2026-10-27):

```
ensure_bridge.py → rebuild_day.py (świeże ceny, PDF / HTML, iCloud)
   → window_reads.py --start-from 14:00 --start-to 17:00
       (20 najlepszych meczów okna wg read_value, wszystkie gdy mniej; start >= 30 min
        od teraz = 15 min marginesu, w którym analityk mecz pomija, + 15 min na czytanie;
        cały mecz, każdy rynek → read_requests.json) → build_coupon.py
   → read_set.py --unread --buffer 0 --split 5 (części po 5 meczów, równolegle;
        mecz startujący w ciągu 15 min pominięty, linia `started:`)
   → analitycy → merge_reads.py → rebuild_day.py → pętla C3 (najwyżej 3 rundy)
```

Pierwszy przebieg (10-27, 12:21-13:20Z): 20 meczów okna, 17 przeczytanych w całości,
3 mecze o 13:00Z wybrane o 12:48Z wróciły nieczytane (stąd margines 30 min);
świeże ceny przesuwają też 20 najlepszych meczów dnia, więc pętla czyta i je.

Polecenia z flagami są w `sofa-day.md`; najważniejsze:

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/read_set.py --date <d> [--buffer N] [--unread] [--split K] [--out-dir <dir>]
PYTHONPATH=src:. .venv/bin/python scripts/sofa/merge_reads.py --date <d> --report <md> [--report <md> ...] [--author analyst|verifier] [--dry-run]
PYTHONPATH=src:. .venv/bin/python scripts/sofa/rebuild_day.py --date <d> [--dry-run] [--skip-audits]
PYTHONPATH=src:. .venv/bin/python scripts/sofa/day_status.py --date <d>
```

### Zbiór do przeczytania — `read_set.py`

Zbiór C3 to `confidence.legs_requiring_read`: niezablokowane nogi 20 meczów
o najlepszej wartości (do 10-26: 30; artefakt niesie `read_events`) (`read_unit: "event"`, `read_order: "value"`), każda
noga wydrukowanego buildera i każda prośba z `read_requests.json`. Reszta
kuponu drukuje się bez odczytu (decyzja operatora). **Od 2026-11-25 zbiór jest stały** (`epochs.READ_SET_STICKY_FROM_UTC`,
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
liczy 20 najlepszych od nowa, jak dotąd. Druk się nie zmienia. Od 2026-11-02
(`epochs.READS_ON_REQUEST_FROM_UTC`, decyzja operatora: odczyty bez zmierzonej
przewagi, rundy to największy koszt dnia) `/sofa-day` nie wysyła analityków na
ten zbiór; czytają tylko na życzenie (`/sofa-analyze`, także „okno” i
„dodatkowo”, albo `/kupon`), a odczyt, który powstał, dalej zdejmuje nogę. `read_set.py` zapisuje go
jako `runs/sofa/<d>/read_set/read_set_<sport>[_<i>].json` (zwarte nogi:
pozycja, `group_key`, mecz, rynek, linia, kierunek, okres, nazwa Superbetu,
pewność, kurs, `locked`, `price_gap`, `in_set` = `required` / `buffer`):

- `--buffer N` — także N kolejnych meczów w tej samej kolejności; przebudowa
  tasuje dwudziestkę (od 2026-10-27; wcześniej 30), więc bufor przeczytany teraz oszczędza rundę C3
  (25 na budowie tymczasowej, 0 na końcowej);
- `--split K` — części po najwyżej K całych meczów, jedna instancja
  analityka na część (dwa krótkie konteksty są tańsze niż jeden długi);
- wypisuje jedną linię na sport / część: `<n> legs, <n> matches (<n>
  required, <n> buffer)` — liczby required / buffer to **nogi**;
- `--unread` — tylko nogi bez odczytu analityka (reguła C3); używane w każdej
  rundzie po przebudowie;
- noga meczu, który ma już tego dnia sekcję analityka w `analyses.json`,
  niesie `prior_analysis` (raport, czas, liczba źródeł, czy był przegląd
  kontekstu, oraz `full_pass_report` / `full_pass_at_utc` - ostatni pełny
  przegląd, którego sekcja delty nie zastępuje): analityk czyta tę sekcję (i
  pełny przegląd, gdy to delta) i robi **przegląd zmian** (~2 wyszukiwania:
  potwierdzony skład / bramkarz / piątka, nowa absencja, przełożenie) zamiast
  całego dossier i sieci od nowa; pełny przegląd powtarza, gdy ostatni jest
  starszy niż 6 h albo go nie ma (od 2026-10-26;
  10-13..10-25 11% odczytów meczów było meczem już czytanym tego dnia).

### Kontrakt przekazania analityk → maszyna

1. Zlecający podaje: `date`, `run_id`, sport, ścieżkę pliku `read_set` i
   ścieżkę raportu `runs/sofa/<d>/<d>_analiza_<sport>[_<część>][_r<n>].md`
   (nigdy istniejący plik — następny wolny sufiks). **Żadnej własnej opinii**
   o meczu: to byłaby prośba o potwierdzenie.
2. Analityk zapisuje cały raport (po polsku) jednym heredokiem, z blokami
   ` ```json vetoes ` (tylko piłka i tenis) i ` ```json reads `, i zwraca
   zlecającemu najwyżej 12 linii: ścieżkę, liczbę nóg, KEEP / WATCH / NO_BET,
   liczbę wet i to, na co trzeba zareagować. Innych plików nie pisze.
3. Zlecający uruchamia `merge_reads.py` na ścieżce, którą analityk
   **zwrócił** (może dodać `_r<n>`; jeden plik `read_set` = jeden raport -
   na części dzieli zlecający, `read_set.py --split`, analityk nigdy);
   jedno wywołanie przyjmuje kilka `--report`, nigdy dwa wywołania naraz.
   Nigdy nie przepisuje tekstu ani tablic analityka. Kod wyjścia: 0 scalone;
   1 scalone, ale weto nic nie trafiło (`UNMATCHED_VETO` — zgłosić); 2 odmowa,
   nic nie zapisane — analityk (lub weryfikator) jest uruchamiany ponownie z
   komunikatem i ścieżką `_r<n>`; nikt nie poprawia jego JSON-a; po 2
   ponownych uruchomieniach zgłosić porażkę.
4. Weryfikator tak samo: `runs/sofa/<d>/<d>_weryfikacja[_r<n>].md`,
   scalenie z `--author verifier`.
5. Scalenie kuponu stempluje każdy odczyt (`read_at_utc`) i tnie raport na
   sekcje meczów do `analyses.json` (`bet.sofa.analyses`): nagłówek sekcji
   niesie token `sofa:<id>` (sprawdza go `check_analyst_report.py` i hook);
   raport bez żadnej sekcji to `NO_SECTIONS` w wyjściu - nie odmowa. Sekcje
   widać przy nogach w HTML (rozwijane) i w aneksie PDF.
6. Hook (`report_check`) odsyła raport analitykowi - i weryfikatorowi
   (`_weryfikacja`) - do poprawy, gdy:
   - WATCH / NO_BET nie nazywa faktu nowszego niż cena (datowany tag
     `[WEB: domena, publ. <data>, fetched <czas>]`) ani defektu artefaktu
     (`DEFEKT: …`); od raportów z 2026-10-29 w piłce sam WATCH (nigdy NO_BET ani weto) może
     też stać na sterowniku rynku rodziny nogi
     (`.claude/skills/sofa-analysis-core/references/market-drivers.md`):
     `RYNEK: <sterownik>: <liczby z k/n z dossier>`, `context: "MARKET"`
     (operator 2026-10-29); od raportów z 2026-11-02 w tenisie sam WATCH
     (nigdy NO_BET ani weto) może stać na kreczu gracza: `KRECZ: <gracz>
     <data> …`, `context: "RETIREMENT"` - mecz singlowy przegrany Retired /
     Walkover w ostatnich 14 dniach, bez ukończonego meczu od tego czasu
     (dossier `sides.<strona>.retirement`, pierwsza linia `web_checklist`;
     operator 2026-11-01 po Pereirze 3-6 3-6 - skreczował 25.10, a SAMPLES
     pomija mecz zakończony nieprawidłowo); kod sprawdza go z dossier
     (`report_check.retirement_findings`: KRECZ TYLKO WATCH, KRECZ BEZ TAGU,
     KRECZ BEZ DOSSIER, KRECZ NIEPOTWIERDZONY - nazwisko i data z powodu
     muszą się zgadzać z dossier); h2h sam, forma, seria, tabela, luka model-próbka,
     `price_gap` ani most między ligami nie zdejmują nogi (10-26: 19 z 24
     WATCH było tego rodzaju; pomiar 10-13..10-25 nie pokazał, by takie
     zdjęcia cokolwiek dawały);
   - STABILNOŚĆ / STABILNOŚĆ BEZ POWODU (od 2026-11-16 17:00Z,
     `epochs.STABILITY_LABEL_FROM_UTC`; blokuje merge): odczyt bez
     `stability` (`STABILNA` / `CHWIEJNA` / `BRAK_PODSTAW`) albo bez
     `stability_reason`. Analityk i weryfikator oceniają każdą nogę, każdy
     sport (weryfikator może się nie zgodzić; wygrywa CHWIEJNA); etykieta
     nic nie zdejmuje (test wstecz NIEZALICZONY,
     `docs/sofa/evidence/chwiejna_noga_2026-11-16.md`). Agent, którego
     definicja wczytała się przed zmianą, dostaje wymaganie z komunikatu
     hooka;
   - pozostałe ustalenia (nazwa = początek komunikatu hooka): KONTEKST
     (brak „Kontekst (web)”), DOSSIER, SEKCJA BEZ TOKENU (nagłówek bez
     `sofa:<id>`, także u weryfikatora), TAG WEB BEZ DATY, FAKTY ZABÓJCZE,
     W SKRÓCIE (od 10-29; weryfikator też), ZESTAWIENIE (od 10-29, piłka),
     PRZECIW BEZ ODCZYTU (od 10-29), KEEP ZBIORCZY (od 10-27), KEEP BEZ
     UZASADNIENIA, USUNIĘCIE BEZ FAKTU (od 10-27; RYNEK dla WATCH w piłce od
     10-30), RYNEK TYLKO WATCH, RYNEK BEZ TAGU, ŹRÓDŁO, WETO BEZ FAKTU (od
     10-29; operator przesunął z 10-30). RYNEK jest tylko piłkarski i tylko dla WATCH; weto nigdy nie
     stoi na RYNKU. Kod sprawdza każdy WATCH `RYNEK:` z wierszem
     `style.matchup` jego nogi w dossier (schemat >= 3,
     `report_check.market_findings`): RYNEK ZAKAZANY (h2h / forma / seria /
     tabela / odpoczynek / rating po znaczniku), RYNEK BEZ LINII (jedna noga z
     linią, nigdy rodzina), RYNEK BEZ DOSSIER, RYNEK BEZ WIERSZA, RYNEK
     PONIŻEJ PROGU (próg (a) / (b) przeliczony z wiersza), RYNEK INNE LICZBY
     (powód nie cytuje k/n wiersza). Noga łączna („każda z drużyn”,
     `both_over_*`, `joint: true`) liczy się jak suma na min(własne, rywala),
     tak jak rozlicza ją SETTLE („nie” = nie obie powyżej); `DEFEKT:` = wartość artefaktu błędna na dziś
     (tożsamość, zakres, nawierzchnia, format, inny skład / klasa,
     placeholder, podmiot po złej stronie); poprawna wartość, której model
     nie używa (odpoczynek, back-to-back, forma, h2h, tabela), albo rating, z
     którym się nie zgadzasz, to uwaga, nie defekt;
   - `merge_reads.py` **odmawia** (exit 2, nic nie scala) raportu z
     USUNIĘCIE BEZ FAKTU, RYNEK TYLKO WATCH, RYNEK BEZ TAGU, WETO BEZ
     FAKTU lub którymkolwiek z ustaleń RYNEK ... powyżej: zlecający uruchamia analityka ponownie z ustaleniami i kolejnym
     `_r<n>`. Poprawka własnego raportu po uwadze hooka nadpisuje tę samą
     ścieżkę.

### Kanały do produktu

Osąd agenta wchodzi do kuponu **tylko** dwoma plikami w `runs/sofa/<d>/`;
trzeci jest prośbą, nie werdyktem:

| plik | co | kto czyta | skutek |
|---|---|---|---|
| `vetoes.json` | weto (`contracts.Veto`) na próbkę lub kontekst: `SAMPLE_UNINFORMATIVE`, `CONTEXT`, `PRICE`, `OTHER` | COUPON, CONFIDENCE, COUPON_ASSEMBLY | wiersz zdjęty wszędzie; kierunek tylko OVER/UNDER, więc nogę sportu mierzonego zdejmuje się odczytem |
| `reads.json` | odczyt (`contracts.LegRead`): KEEP / WATCH / NO_BET, `author` analyst / verifier, dla sportu strona i okres | CONFIDENCE, COUPON_ASSEMBLY | WATCH i NO_BET zdejmują nogę do `removed_by_reads` (rozliczane osobno, 7i, dziennik `removed:reads`); KEEP zapisuje, że przeczytano |
| `read_requests.json` | prośba operatora o odczyt (`requested_by`, `at_utc`, `position` albo `group_key` [+ `market`, `line`, `direction`]) | `legs_requiring_read`, COUPON_ASSEMBLY | poszerza zbiór C3; nic nie zdejmuje |

- Oba schematy są ścisłe (`extra="forbid"`): jeden zły klucz wywraca cały
  plik i zatrzymuje przebudowę, a stare 08 / 11 / PDF zostają na dysku,
  wyglądając na aktualne — dlatego pisze je tylko `merge_reads.py`, który
  waliduje przed zapisem.
- Odczyt się tylko dopisuje; WATCH i NO_BET wygrywają z KEEP, kto by ich nie
  napisał. Wcześniejsze weta przechodzą dalej.
- `subject: null` obejmuje każdy podmiot meczu, `period: null` każdy okres.
- Odczyt sportu mierzonego `run_confidence.py` liczy jako `reads_sport`;
  działa w COUPON_ASSEMBLY (sprawdź `removed_by_reads` w `11_coupon.json`).
  Każdy `UNMATCHED_READ` / `UNMATCHED_VETO` / `UNMATCHED_READ_REQUEST` to
  osąd, który nic nie zrobił — zgłosić.
- Automatycznie, bez odczytu: `MODEL_ABOVE_OWN_SAMPLE` (piłka) też ląduje w
  `removed_by_reads`; `FIXTURE_NOT_AS_SCHEDULED` z FIXTURE_CHECK odmawia w
  CONFIDENCE.

### Pętla C3

`audit_variants` C3 (na końcu każdej przebudowy) sprawdza, że każda noga
zbioru ma odczyt `author: "analyst"` i żadna wydrukowana nie niesie WATCH /
NO_BET. Przebudowa przesuwa pozycje, więc po każdej: `read_set.py --date <d>
--unread --split 6` (`--buffer 5`, gdy wczesne mecze wciągają nowe) →
analitycy tylko na tych plikach → scalenie → przebudowa, aż C3 czyste,
najwyżej 3 rundy. Od 2026-11-02 nieprzeczytana noga zbioru nie jest defektem
C3, tylko jedną linią `notes (not defects)` („C3 <tag>: reads on request - <n>
read-set legs printed unread”; brak `reads.json` też notatka); defektem zostaje
wydrukowana noga z WATCH / NO_BET, a pętla `/sofa-analyze` kończy się, gdy
`read_set.py --unread` (te same argumenty zakresu) zwraca pusty zbiór.
Pusty zbiór przy czerwonym C3 znaczy, że wydrukowana noga
niesie WATCH / NO_BET albo brak `reads.json` — wtedy `rebuild_day.py`, nie
kolejny odczyt.
WATCH na nodze buildera każe builderowi wziąć następnego kandydata — w tej
rundzie analityk czyta wszystkich kandydatów buildera tego meczu. Odmowa na
nodze zablokowanej to notatka, nie defekt. PDF drukuje się mimo znalezisk C3,
więc nogi, które w międzyczasie wystartowały, zostają zablokowane bez
odczytu — raport je wymienia.

---

## 3. Kontrakt analityka

Właściciel: skill `sofa-analysis-core` i pliki `sofa-analyst-*`. W skrócie:

- czyta dokładnie nogi swojego pliku `read_set`, najpierw `required`;
- na nodze waży **pewność** (`confidence`, skalibrowana ze statystyk),
  **próbkę** (k/n) i **model** (`forecast_p`, nieskalibrowany); cena to
  tylko filtr zakładu;
- punkt decyzyjny przed jakimkolwiek wyszukiwaniem: mecz, który się zaczął,
  wypada przed researchem;
- **prognoza statystyczna nogi liczona przez kod** (operator 2026-12-04,
  „najpierw statystyka”; `bet.sofa.leg_forecast`, pole nogi `forecast`,
  pisane przez `read_set.py` i `build_slip.py`, offline - `--no-dossier` jej
  nie wyłącza, `--no-forecast` tak): piłka / tenis - centrum SHEET wobec
  linii (`centre`, `centre_minus_line`, `centre_vs_leg` ZA / PRZECIW),
  `p_central`, próbka dokładnie tak, jak wycenił ją SHEET i czytają bramki
  CONFIDENCE (`values_from`: po korekcie rywala `corrected_sample` albo
  surowa; `hits` k/n = `sample_hit_rate` nogi, przy korekcie też
  `hits_raw`), każda strona osobno (wartości od najnowszej, średnia, `season`
  - obserwacje próbki z bieżącego sezonu, tenis: rok, `venue` dom / wyjazd),
  `tonight_venues` (gospodarz u siebie + gość na wyjeździe), trend (`last5` /
  `last10`, `vs_leg` ZA / PRZECIW / PŁASKO: różnica większa niż jeden błąd
  standardowy średniej krótkiego okna, stała niedopasowana `TREND_SE` w
  `unfitted_constants`), człon sędziego (`referee`, kartki / faule) i notatki
  SHEET o centrum (`UNFITTED_CONSTANTS` w całości); hokej / koszykówka /
  siatkówka - p modelu i próbka SPORT_CONFIDENCE (`sample`), dla rynków
  liczbowych forma z 10 ostatnich meczów każdej drużyny z cache liczona tak,
  jak liczy SHADOW_SETTLE (`shadow.actual_value`: rynek, okres, strona):
  `expected` (suma / drużyna: średnia formy, nie model wyceny),
  `expected_margin_t1` (handicap), `form_hits`, `form_median`, trend; linia zawodnika -
  średnia modelu gracza (`player_model.jsonl`); CS2 i rynki bez jednostek -
  `kind: probability`. Sekcja meczu po **W skrócie** ma linię
  **Prognoza:** (1-2 zdania z liczbami przepisanymi z bloku; bez bloku
  „brak prognozy”; hook `PROGNOZA` dla raportów dni od 2026-12-05, merge nie
  odrzuca). Tylko podgląd: nigdy bramka, nigdy cache, nie czyta jej
  CONFIDENCE ani COUPON; trend PRZECIW to adnotacja (`read_flag`), nigdy
  usunięcie - usuwa nadal tylko `DEFEKT:` (`READ_REMOVALS_ANNOTATE`).
  Weryfikator sprawdza, że blok jest i że liczby linii **Prognoza:** się z
  nim zgadzają (rozbieżność = notatka);
- najpierw **dossier meczu** (`runs/sofa/<d>/dossier/<sport>_<id>.json`,
  `bet.sofa.dossier`, offline, pisane przez `read_set.py` i `build_slip.py`,
  ścieżka w polu nogi `dossier`): forma z okresami / mapami, odpoczynek i
  mecze w 7 / 14 dni, tabela odtworzona z listingów (mówi, ile meczów
  policzyła), H2H (spotkania z cache i z odpowiedzi Sofascore `h2h.json`,
  pobieranej przez `read_set.py` / `build_slip.py` dla każdego meczu przed
  dossier - operator 2026-10-21: zawsze; przy każdym spotkaniu metryki nóg
  meczu; `head_to_head_source` mówi, czy Sofascore odpowiedział i od kiedy
  sięga cache; brak odpowiedzi = linia h2h na liście kontrolnej webu),
  **składy Sofascore** (blok `lineups`, z `lineups_prematch.json`, pobieranego
  przez `read_set.py` / `build_slip.py` przed dossier dla każdego
  nierozpoczętego meczu piłki / hokeja / koszykówki, `--no-lineups` pomija;
  nigdy do cache): przewidywany czy potwierdzony i godzina zapytania, XI,
  ławka, absencje missing / doubtful z powodem Sofascore, przy każdej nodze
  zawodnika - XI / ławka / brak / nie ma na liście, przy każdej drużynie -
  jej podstawowi (najwięcej startów w 10 ostatnich meczach z cache), których
  nie ma w XI; brak danych = `missing`, nigdy zgadywanie. Przewidywany skład
  to nie potwierdzony; nieobecny podstawowy daje najwyżej WATCH przez zmienną
  nogi, nigdy promocję), stadion z miastem i godziną lokalną, sędzia, ranking,
  CS2: skład i nowe nazwisko, pula map, forma graczy; w piłce blok `style`
  (posiadanie, dośrodkowania, dotknięcia w polu karnym, zablokowane strzały,
  rożne wg własnego posiadania, stawka ligi; `style.matchup`: k/n nogi drużyny
  wobec k/n tego, co traci rywal / meczów obu stron / udziału ligi - w KUPON
  html tag „zestawienie” przy każdej wydrukowanej nodze liczbowej piłki,
  źródło powodu `RYNEK:`); ruch linii Superbetu
  przez dzień; lista kontrolna webu z wpisanymi nazwami — tylko podgląd,
  nigdy bramka; KEEP podaje oczekiwanie w jednostkach rynku, fakt z dossier
  i ustalenie z kontekstu, nigdy samo „15/18”;
- **każdy nierozpoczęty mecz dostaje przegląd kontekstu w sieci** (operator
  2026-10-20; od 2026-10-26 do ~6 wyszukiwań / pobrań na mecz, najpierw
  **obowiązkowe sprawdzenia sportu** z
  `.claude/skills/sofa-analysis-core/references/sources-<sport>.md` - lista
  kontrolna i źródła sprawdzone 2026-10-26, z tym co blokuje pobieranie -
  a przed wyszukiwaniem **fakty zabójcze** meczu w jednej linii; także prasa
  lokalna):
  newsy i fakty (składy, absencje, bramkarz / zawodnik zastępczy, format),
  warunki (pogoda w miejscu meczu, murawa, hala), nastroje i kulisy (konflikt,
  zaległe pensje, zwolniony trener, protesty kibiców — tag `MORALE`), stawka
  meczu, opinie (zapowiedzi, słowa trenerów, rozumowanie typera — nigdy sam
  typ); w sekcji meczu „Kontekst (web)”, także „nic istotnego”;
- waga: fakt z dwóch niezależnych domen może dać `NO_BET`; jedna domena,
  opinia albo nastrój — co najwyżej `WATCH` i tylko przez zmienną tej nogi
  (rezerwowy bramkarz → suma, stand-in → handicap); wszystko otagowane,
  „niezweryfikowane” bywa uczciwą odpowiedzią. Od 2026-10-26 (literatura i
  pomiar, `docs/sofa/history/analitycy_2026-10-26/`): przegląd szuka **wady
  nogi w obecnym kształcie** albo **faktu nowszego niż cena**; to, co model i
  cena już mają (atut własnego boiska, sędzia, forma, tabela, odpoczynek),
  nie jest powodem, chyba że zmieniło się wejście (nowy sędzia, zamknięte
  trybuny); pogoda tylko skrajna; derby, nastroje i motywacja same z siebie
  nie zdejmują nogi;
- źródła: tylko Sofascore i Superbet z artefaktów dnia oraz otwarty web;
  **bzzoiro ani żaden inny dostawca**;
- weto i odczyt tylko zdejmują; nie wetuje za bramkę, którą kod już stosuje;
- nie podaje ceny łączonej ani stawki;
- noga nieprzeczytana jest nazwana, nigdy przemilczana.

## 4. Kontrakt weryfikatora

Właściciel: `sofa-verifier.md` (protokół: [`VERIFY_PROTOCOL.md`](VERIFY_PROTOCOL.md)).
Robi to, czego skrypt nie umie: odtwarza nogi z `03_samples.json`, sprawdza
stronę `subject` i tożsamość meczu sportu, dopytuje Superbet o żywą cenę tym
samym klientem, testuje rozkłady dnia pod kątem antyselekcji. Produktem jest
lista nóg, których **nie** postawiłby — w raporcie i jako blok odczytów,
na tych samych zasadach zdjęcia co analitycy (`NO_BET` za `DEFEKT: …`,
`WATCH` za datowany `[WEB:]`, `DEFEKT` albo od 2026-10-29 `RYNEK:`; luka
model-próbka nie jest powodem - piłkarskie `MODEL_ABOVE_OWN_SAMPLE` zdejmuje
się samo). Noga zablokowana to zapis wydruku,
nie defekt. Żadnej rekomendacji stawki. Od 2026-12-04 sprawdza też prognozę
(`forecast`, jego `read_set.py --no-dossier` ją liczy): przy każdej nodze
przeczytanej przez analityka blok istnieje, a liczby linii **Prognoza:**
(centrum / oczekiwanie, linia, k/n, trend) są z bloku - rozbieżność to
notatka `PROGNOZA ROZBIEŻNA`, nigdy usunięcie.

## 5. Kontrakt rozliczającego

Właściciel: `sofa-settler.md`. Rozlicza D-1 (piłka, tenis i sporty
mierzone), czyta 7c (prawdziwy wynik kuponu per sport) i 7i (nogi zdjęte
odczytem) osobno, zwroty po 0 j., zapisuje dziennik per wariant i epoka —
nigdy sumowane. Refit tylko na kopii bazy i tylko za zgodą operatora; nigdy
w środku dnia i nigdy z przebiegu dnia. Higiena konfiguracji:
[`CONFIG.md`](CONFIG.md).

## 6. Kontrakt zwiadowcy rynku

`sofa-market-scout` rozdziela dwie osie, których nie wolno łączyć: **czy da
się to postawić** (mecz na tablicy, rynek, kierunek, obie strony wycenione)
i **czy warto tej ceny** (pewność kuponu i x = pewność x kurs, >= 0,90
drukuje; `required_odds` i nadwyżka selektora VALUE tylko w osobnej kolumnie
„stary selektor”, nigdy werdykt). Czyta też `unmapped_markets`.

## 7. Zasady wspólne

- **Kuponem jest PDF** z `11_coupon.json`; `06_coupon.json` i
  `08_confidence.json` nie są kuponem.
- Nigdy nie wymyślaj liczby, meczu, ceny ani dostępności.
- Żadnej ceny łączonej / buildera, żadnej stawki, żadnego stawiania.
- Nigdy nie czytaj, nie wypisuj i nie loguj `.env`.
- Nigdy nie usuwaj `UNFITTED_CONSTANTS` z raportu.
- Liczby od podagenta sprawdzaj lokalnie, gdy się da.
- Pominiętą kontrolę nazwij; gładki przebieg znaczy „bezpiecznika nie
  przetestowano”, nie „działa”.
- Oszczędnie z wyjściem narzędzi: nie `cat` dużego JSON-a ani logu; `jq`,
  jednolinijkowy Python, `tail`.

---

## 8. Wzór raportu końcowego dnia

Pełny wzór (po polsku) jest w `sofa-day.md`, część „Report”. Otwiera go
kupon:

```
KUPON:    runs/sofa/<data>/KUPON_<data>.pdf — <n> pozycji (piłka / tenis / hokej / kosz / siatka / CS2), <n> zablokowanych, <n> Bet Builderów
SPORTY:   hokej / kosz / siatka / CS2 <status, refused>
RUN:      <run_id> · werdykt każdego etapu · <n> na tablicy → <n> dopasowanych → <n> READY
SHEET:    <n> wierszy (piłka / tenis), epoka stats_only
ODCZYTY:  przeczytane <n>/<n> wymaganych (+ bufor) · rundy C3 · nieprzeczytane (od 11-02: na życzenie, notatka C3)
READS:    analityk / weryfikator · UNMATCHED_READ · weta
ZDJĘTE:   removed_by_reads — noga, autor, powód
POMIAR:   D-1 rozliczone CS2 / hokej / kosz / siatka — pomiar
D-1:      7c per sport · 7i osobno · zwroty · tożsamość · MISMATCH · CLV
STATUS:   day_status · pętle · UNVERIFIED · mostek NOT_CHECKED
AUDYT:    audit_coupon · audit_variants (C3 0; od 11-02 nieprzeczytane to notatka)
WERYFIKACJA: arytmetyka · ceny na żywo · odrzucone (w reads.json i przebudowane: tak/nie) · verify_legs --all: nogi, DEFECT, NOTE
iCloud:   Kupony/<DD.MM.YYYY>/ — pdf + html <OK/WARN/NOT_CHECKED>
UWAGA:    największa słabość dnia
```

Cytuj `run_id` i werdykt **każdego** etapu. Liczby sekcji policz sam z
`11_coupon.json`.
