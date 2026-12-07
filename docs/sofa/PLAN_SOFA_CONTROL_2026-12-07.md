# Sofa Control - plan (2026-12-07, zaakceptowany przez operatora)

Lokalny panel webowy: jedyny punkt wejścia do pipeline'u sofa. Panel **odpala istniejące
skrypty i czyta logi / artefakty**. Nie liczy niczego, co drukuje, i nie zmienia
`src/bet/sofa` ani `scripts/sofa`. `/sofa-day` i pozostałe komendy działają bez panelu
dokładnie jak dziś.

Źródła: `CLAUDE.md`, `.claude/commands/{sofa-day,sofa-rebuild,sofa-analyze,kupon,sofa-settle,sofa-verify}.md`,
`.claude/agents/*.md`, `references/commands.md`, `run_pipeline.py`, `rebuild_day.py` /
`rebuild_plan.py`, `day_status.py`, prawdziwe logi dnia 2026-12-06.

---

## 0. Decyzje - ZAAKCEPTOWANE (operator, 2026-12-07)

Operator przyjął plan i wszystkie rekomendacje D1-D7 z tej tabeli. Materiał źródłowy badania
(EN, z file:line): `docs/sofa/history/sofa_control_research_2026-12-07/` - `runtime.md`
(mechanika uruchomień, logi, day_status, pętle, blokady), `agents.md` (punkty decyzji,
`claude -p`), `catalogue.jsonl` / `catalogue.md` (117 skryptów z argparse i klasami skutków).

| # | pytanie | rekomendacja |
|---|---|---|
| D1 | Weryfikator (sofa-day krok 8, "not optional") w "Start dnia" | **automatycznie** jako jedyny krok z modelem (`claude -p`), przełącznik "bez weryfikatora" na dzień; bez niego dzień ma etykietę NIEZWERYFIKOWANY |
| D2 | Uprawnienia `claude -p` | agenci (weryfikator, analitycy, /kupon, settle): `--permission-mode bypassPermissions` - tak jak dziś działa `settings.local.json`; **diagnoza**: tylko odczyt (`Read Grep Glob` + `day_status.py`), bez Edit / Write |
| D3 | Frontend | **Jinja2 + HTMX + Alpine.js** (pliki w repo, bez CDN, bez kroku budowania); alternatywa: Svelte + Vite (ładniejsze komponenty, ale node w łańcuchu) |
| D4 | Start | **usługa launchd** (serwer zawsze żyje) + **ikona w Docku** `Sofa Control.app` (otwiera `http://127.0.0.1:8790`, podnosi serwer, jeśli leży) + polecenie `apps/sofa_control/bin/sofa-control` |
| D5 | Guzik "Przerwij" | **tylko** dla jobów agentowych i tylko-do-odczytu; piszący (RESOLVE, rebuild, settle, backfill) - bez guzika, panel mówi "przerwij z terminala, jeśli musisz" (sofa-day: cichy SHEET 10 min to norma) |
| D6 | "Dzień równolegle z /sofa-day" | **tryb cienia**: panel liczy *swoje* decyzje (co i kiedy by puścił) obok prawdziwego /sofa-day, nie uruchamia nic piszącego - dwa buildy tego samego dnia to dwóch pisarzy na mostku i DB |
| D7 | Ustawienie SETTLE bez modelu | panel puszcza listę skryptów settlera sam; **ocenę refitu** (zawsze "domyślnie nie") i linię UWAGA zostawia: guzik "Raport settlera (Claude)" opcjonalnie |

---

## 1. Stos i gdzie leży stan

**Backend:** Python 3.12, FastAPI + uvicorn, **SSE** (Server-Sent Events) do logów i statusu.
SSE, nie WebSocket: ruch jest jednokierunkowy (serwer → przeglądarka), przeglądarka sama
wznawia połączenie, a `Last-Event-ID` = offset bajtowy w logu, więc po zerwaniu nic nie
ginie. Akcje to zwykłe POST.

**Osobne środowisko:** `apps/sofa_control/pyproject.toml` + `apps/sofa_control/.venv` (uv).
Główny `.venv` i `pyproject.toml` pipeline'u bez zmian (FastAPI / uvicorn nie są dziś
zainstalowane; nie dokładam ich pipeline'owi).

**Sondy (probes):** to, co wymaga logiki pipeline'u (np. odczyt kuponu przez
`confidence.coupon_artifact()`), panel czyta małymi modułami tylko-do-odczytu
`apps/sofa_control/probes/*.py`, uruchamianymi **interpreterem pipeline'u**
(`.venv/bin/python`, `PYTHONPATH=src:.`) i zwracającymi JSON. Panel nie kopiuje reguł -
woła tę samą funkcję co reszta repo.

**Frontend:** Jinja2 (szablony) + HTMX (podmiana fragmentów, rozszerzenie SSE) +
Alpine.js (drobny stan: filtry, rozwijanie) + jeden plik CSS z tokenami (kolory statusów,
typografia, ciemny / jasny). Diagram pipeline'u to SVG renderowane na serwerze; każdy węzeł
podmieniany przez SSE. Raporty `.md` renderuje `markdown-it-py`. Uzasadnienie: zero buildu,
wszystko testowalne w pytest (`TestClient` sprawdza HTML), kilka plików JS w repo, nic z
internetu. Podgląd logu: mały komponent JS (bufor ostatnich 5000 linii, auto-scroll
z pauzą przy przewinięciu w górę, filtr: wszystko / błędy / SOFA_SUMMARY).

**Stan jobów:** `apps/sofa_control/state/control.sqlite` (osobny plik, nigdy `data/sofa.db`):
- `jobs` (id, rodzaj, data dnia, argv, cwd, ścieżka logu, pid, pgid, `create_time` procesu,
  start, koniec, exit, zasoby, kto uruchomił: panel / zewnętrzny);
- `day_runs` (data, tryb: cień / wykonanie, stan maszyny, decyzje z czasem i powodem);
- `agent_runs` (session_id `claude`, koszt, ścieżka raportu).

**Jak job przeżywa przeglądarkę i restart panelu.** Każdy job startuje przez mały nadzorca
`apps/sofa_control/runner.py`, odłączony (`start_new_session=True`, własna grupa procesów):
1. stdout+stderr dziecka idą **wprost do pliku logu w tej samej ścieżce, której używa
   sofa-day.md** (`runs/sofa/<D>/pipeline_resolve.log`, `rebuild_bg.log`,
   `line_evidence_bridge.log`, ...), więc `day_status` i ręczne `/sofa-day` widzą to samo;
2. dziecko dostaje `PYTHONUNBUFFERED=1` (inaczej Python buforuje stdout do pliku i log "stoi");
3. nadzorca czeka na koniec i zapisuje `<log>.exit.json` `{exit, ended_utc}`; obok
   `<log>.ts.jsonl` ze znacznikami czasu linii-markerów (`--- STAGE ---`, `SOFA_SUMMARY`,
   `[i/N]`) - logi `run_pipeline` nie mają czasu, a panel nie zmienia skryptu.
Po restarcie panel czyta `jobs`; dla "running" sprawdza pid + `create_time` + linię komend
(psutil); jeśli proces nie żyje, czyta `.exit.json`; jeśli i tego nie ma - `ZGUBIONY`,
werdykt z ostatniej linii `SOFA_SUMMARY` / `EXIT n` w logu.

**Dzień niezależny od panelu.** Panel odtwarza stan **każdego** dnia z samych artefaktów
i logów (także dni zbudowanych ręcznie przez `/sofa-day`): `pipeline_board.log`,
`pipeline_resolve.log`, `rebuild_bg.log`, `rebuild_<ts>.log`, `refresh_line_evidence.log`,
`line_evidence_bridge.log`, pliki pid / `.done` pętli, mtime artefaktów.

**Bezpieczeństwo localhost.** Bind `127.0.0.1:8790` (mostek ma 8787). Każdy POST wymaga
tokenu z ciasteczka (`SameSite=Strict`) i nagłówka `Origin` = panel; sprawdzany `Host`
(rebinding DNS). Bez tego dowolna strona w przeglądarce mogłaby POST-em odpalić rebuild.

---

## 2. Mapa "Start dnia" (deterministycznie wg sofa-day.md, bez modelu poza D1)

"Start dnia" uruchamia `day_runner` - odłączony proces (też przez `runner.py`), maszyna
stanów zapisana w `day_runs`. Kolejność i warunki to **kolejność uruchomienia** z
sofa-day.md (sekcja "Run order of steps 1-2"), nie kolejność sekcji.

| krok | komenda (prefiks `PYTHONPATH=src:. .venv/bin/python scripts/sofa/`) | start gdy | koniec / status | postęp |
|---|---|---|---|---|
| guard | - | data podana jawnie; po 09:00Z na dzień pełny: ostrzeżenie + potwierdzenie ("nigdy po 09:00Z") | - | - |
| 0 MOSTEK | `ensure_bridge.py` | zawsze pierwszy | exit 0 OK (czyta linię poll-age), 1 zdegradowany: martwa karta → **STOP**, inaczej dalej z etykietą; 2 → **STOP** "zamknij Chrome (Cmd+Q), Ponów" | - |
| 1 SETTLE D-1 | lista settlera (pkt 2a) | po 0 | exit każdego skryptu; MISMATCH → STOP | n/12 skryptów |
| 2 BOARD | `run_pipeline.py --date D --only BOARD > pipeline_board.log` | po 0, **obok** 1 (tylko Superbet) | `run_id` z `SOFA_SUMMARY` PIPELINE | - |
| 1c PAPIER | `paper_bb_handicap.py --date D-1 --pending --report` | po 1 | exit 1 = oczekujące, nazwane, bez ponawiania | - |
| 1a-mostek | blok z sofa-day 1a (`refresh_sport_history`, 3× `backfill_event_stats`, `backfill_referees`, `echo BRIDGE_PART_DONE`) > `line_evidence_bridge.log` | po 1c | linia `BRIDGE_PART_DONE`; każde `exit n≠0` nazwane | 5 linii `... exit` |
| 1b PĘTLE | `cs2_daily.py --date D --chain`, `shadow_daily.py --date D --chain` (nohup, `>>` log) | po 1, **tylko jeśli pętla nie żyje** (sonda pid) | exit 2 "already running" = OK | ostatnia linia `[ISO] $` |
| 2 RESOLVE..COUPON | `run_pipeline.py --date D --from-stage RESOLVE --run-id <id> > pipeline_resolve.log` | po 1 **i** `BRIDGE_PART_DONE` | `SOFA_SUMMARY` PIPELINE; FAILED etap → **jedno** ponowienie `--from-stage <etap>`, drugie FAILED → STOP | patrz pkt 2c |
| 1a-fity | `refresh_line_evidence.py --before D --skip-history; echo "EXIT $?"` > `refresh_line_evidence.log` | obok RESOLVE (fity czytają DB `mode=ro`) | `EXIT n`; sprawdza `fitted_from.before == D` i `settleability: exit 0` | - |
| 2 pokrycie | `report_market_coverage.py --date D` | gdy jest `04_offer.json` | exit 1 = liczba UNCLASSIFIED (raport) | - |
| 4 SPORTY | `run_pipeline.py --only SHADOW`, `--only CS2` (D i D+1), `ensure_bridge.py`, `--only SPORT_IDENTITY` | po PIPELINE i `EXIT` fitów | SPORT_IDENTITY 403 → STOP bez ponowienia; exit 2 mostka → STOP | sporty: identified/events |
| 7 PRZEBUDOWA | `rebuild_day.py --date D --dry-run`, potem `rebuild_day.py --date D > rebuild_bg.log` | po 4 i `EXIT` fitów | `SOFA_SUMMARY` REBUILD verdict | `[i/N]` |
| 8 WERYFIKACJA | `claude -p` sofa-verifier (D1) → `merge_reads.py --dry-run` → `merge_reads.py` → reguła przebudowy | po 7 | merge exit 2 → ponów agenta z linią odmowy (≤ 2) | strumień agenta |
| 8 przebudowa | `rebuild_day.py` | **tylko** gdy merge coś zapisał (nie obie linie "unchanged - not rewritten") **albo** `kurs zmieniony` w raporcie **albo** `coupon` BROKEN | REBUILD verdict; C1/C3 czyste | `[i/N]` |
| 9 STATUS | `day_status.py --date D`; `capture_closing.py --loop` tylko na WARN `loop:capture_closing`; `run_boosts.py --date D` | po 8 | tabela BROKEN → akcja (pkt 2b) | - |
| iCloud | `day_status ... icloud` po każdej przebudowie; WARN → `build_coupon_html.py --date D` i ponowny check | po 7 / 8 | OK / WARN / NOT_CHECKED w raporcie | - |
| RAPORT | szablon "Report" z sofa-day.md wypełniony z artefaktów | koniec | plik `runs/sofa/D/D_panel_raport.md` + ekran | - |

Kroki 3 i 5-6 (prowizoryczna CONFIDENCE, analitycy) - tylko gdy przy starcie zaznaczono
"z analitykami"; wtedy przed 7 panel wykonuje przepływ `/sofa-analyze` (pkt 4).
Krok 10 (wieczorna przebudowa) - osobny guzik, nie część startu.

### 2a. SETTLE bez modelu (lista settlera, `sofa-settler.md`)
`ensure_bridge` → `run_pipeline --date D-1 --only SETTLE` → CS2_SETTLE jeśli
`runs/sofa/cs2/daily_<D-1>.done` lub pid martwy i brak `cs2_watchdog`; SHADOW_SETTLE jeśli
`runs/sofa/shadow/daily_<D-1>.pid` brak / martwy → `audit_settle_identity --from D-1 --to D-1 --sport all`
→ `resettle_sweep --from D-14 --to D-2 --include-day D-5` (regrade starszy niż D-8 →
`record_results --from <ta data>`) → `audit_shadow`, `audit_cs2` → `record_results --from D-8 --to D-1`
→ `audit_ledger --from D-7 --to D-1` → `audit_clv --from D-2 --to D-1` →
`audit_settlement --date D-1` (7c, 7i) → `audit_day_deep`, `audit_niches`. Wyjścia do
`apps/sofa_control/state/settle/<D-1>/*.txt`. Panel cytuje 7c per sport, 7i osobno, grupy ledgera.

### 2b. day_status BROKEN → akcja (tabela z sofa-day 9, kod)
`coupon` → `rebuild_day.py` (nigdy stage ręcznie) · `ledger` MISMATCH → STOP, defekt ·
`clv` closing ABSENT → `capture_closing.py --loop` + "dziura CLV" · `offer` / `sport:*` →
raport · crash `day_status` → defekt. `bridge` NOT_CHECKED to nigdy "zaliczone".

### 2c. Skąd status i postęp (bez hooków)
- **Status etapu:** linie `--- <label> ---` i `<label>: OK|PARTIAL|FAILED|SKIPPED (exit n)`
  w `pipeline_*.log`; `SOFA_SUMMARY: {json}` jako karta; `STAGE_EXCEPTION`, `Traceback`.
- **Przebudowa:** `^\[(\d+)/(\d+)\] (\S+)( \.\.\.|: (OK|PARTIAL|FAILED|SKIPPED))` w `rebuild_bg.log`;
  wyjście kroków w `rebuild_<ts>.log`.
- **OFFER - dokładnie:** liczba GET `…/v2/pl-PL/events/\d+$` w `runs/sofa/run.log.jsonl`
  dla `run_id` + etapu, mianownik = fixtures w `02_fixtures.json` (12-06: 1666 = 2 × 833).
- **RESOLVE - przybliżenie (≈):** różne `api/v1/event/\d+$` / pozycje tablicy.
- **SAMPLES:** brak mianownika (trafienia cache nie są logowane) → tempo zapytań + czas
  + ETA z poprzednich dni (czas z `.ts.jsonl`).
- **SHEET / COUPON:** offline - czas i "cisza do 10 min to norma".
- **Pętle:** ostatnia linia `[ISO] $ …` i jej wiek (`day_status` WARN po 1 h).
- `run.log.jsonl` ma 141 MB - panel czyta tylko przyrost od zapamiętanego offsetu.
- Plik `*.tmp` obok artefaktu = etap właśnie zapisuje (zapis atomowy przez rename).

---

## 3. Każde miejsce, gdzie dziś decyduje agent → jak panel to rozwiązuje

R = reguła w kodzie panelu · S = stop i pytanie do operatora · C = `claude -p`.

| komenda | decyzja | panel |
|---|---|---|
| sofa-day 0 | mostek exit 1: martwa karta czy tylko throttling | R (parsuje linie `OK/WARN/FAIL/STOP`); martwa karta → S |
| sofa-day 0 | mostek exit 2 | S: "Zamknij Chrome (Cmd+Q)" + guzik Ponów; panel nigdy nie zamyka Chrome |
| sofa-day 1 | CS2_SETTLE / SHADOW_SETTLE uruchomić? | R (sondy pid / `.done` / `cs2_watchdog`) |
| sofa-day 1 | regrade starszy niż D-8 | R (data z wyjścia sweepa) |
| sofa-day 1 | refit? (domyślnie nie) | S - panel pokazuje liczby, decyzja operatora; opcjonalnie C "Raport settlera" |
| sofa-day 1 | linia UWAGA | C opcjonalnie; bez niej raport ma "UWAGA: (do uzupełnienia)" |
| sofa-day 2 | kiedy RESOLVE | R (settle skończony + `BRIDGE_PART_DONE`) |
| sofa-day 2 | FAILED etap | R: jedno ponowienie `--from-stage`; drugie → S |
| sofa-day 2 | "cichy SHEET" | R: brak alarmu do 10 min, potem żółta etykieta, nigdy kill |
| sofa-day 2 | `coverage_floor` / RESOLVE 72-90% | R: oznaczone "fałszywy alarm" |
| sofa-day 3/7 | CONFIDENCE REFUSED | R: `05_sheet ... not built under that rule` → S "SHEET wymaga zgody" (`--only SHEET` tylko za zgodą, guzik z potwierdzeniem); `INCOMPLETE` → R (RESOLVE `--from-stage`); nieczytelny print record → S |
| sofa-day 4 | 403 / BRIDGE_ABORTED | S, bez ponowień |
| sofa-day 7/8 | czy przebudować po merge | R (reguła ze stringów) |
| sofa-day 8 | ocena nóg przez weryfikatora | C (sofa-verifier) |
| sofa-day 8 | merge exit 2 | R: ponów agenta z linią odmowy, ≤ 2, potem S |
| sofa-day 8 | defekt audytu inny niż notatka | R: jedna dodatkowa przebudowa; utrzymuje się → S (potrzebna poprawka kodu) |
| sofa-day 9 | BROKEN | R (tabela 2b), MISMATCH → S |
| sofa-day | analitycy | tylko na żądanie (checkbox przy starcie); C |
| sofa-rebuild | brak `05_sheet` / `02_fixtures`, dzień 2026-10-08 | R (odmowa przed startem) |
| sofa-rebuild | `CONFIG_CHANGED` → SHEET ręcznie | S |
| sofa-analyze | argumenty, zestaw odczytu, podział plików, nazwy `_r<n>` | R (`read_set.py`, `window_reads.py`) |
| sofa-analyze | odczyty KEEP / WATCH / NO_BET | C (analitycy, jeden `claude -p --agent` na plik) |
| sofa-analyze | merge, przebudowa, pętla C3 ≤ 3 rundy | R |
| kupon | okno godzin, cel | R: walidacja formularza przed startem |
| kupon | wybór nóg | R (`build_slip.py`) |
| kupon | "biorę / nie biorę" per noga | C (sesja główna /kupon) + S (zamiana nogi to decyzja operatora, odpowiedź w panelu przez `--resume`) |
| kupon | dalsze rundy czytania | R: dopóki nieprzeczytana noga startuje > 45 min |
| sofa-verify | wszystko poza oceną | R; ocena C |
| sofa-verify | prośba o SHEET | S |

---

## 4. Agenci przez `claude -p`

- **Binarium wprost** (`command -v claude` → ścieżka absolutna), nie funkcja powłoki: Twoja
  funkcja zsh dokleja `--allowedTools=Grep,Glob`.
- Wspólne flagi: `-p "<prompt>" --output-format stream-json --verbose --include-hook-events
  --forward-subagent-text --max-budget-usd <limit>` (2.1.337 nie ma `--max-turns`; limit
  tur pilnuje frontmatter agentów). **Nigdy `--bare`** - pomija hook `check_analyst_report.py`,
  który odbija płytkie raporty.
- **Panel robi kroki mechaniczne sam, model tylko ocenia.** Weryfikator:
  `claude -p --agent sofa-verifier "date D; run_id X; write your report to: runs/sofa/D/D_weryfikacja_r<n>.md"`,
  a `merge_reads` / przebudowę / `day_status` puszcza panel (reguły z pkt 3). Krok K0
  sprawdza, czy `--agent` honoruje frontmatter (model, skills, `omitClaudeMd`); jeśli nie,
  plan B: `claude -p "/sofa-verify D"` - wtedy cała komenda trzyma blokadę dnia do końca.
- **/kupon to rozmowa:** formularz (godziny, cel, liczba nóg, flagi) → `claude -p "/kupon …"
  --session-id <uuid>`; panel pokazuje odpowiedź i `slips/<HHMM>.md`; pole "odpowiedz" =
  `claude -p --resume <uuid> "<tekst>"`.
- **Podgląd przebiegu:** strumień zdarzeń JSON → lista "narzędzie / skrypt / agent / hook",
  wynik końcowy, koszt; raport `.md` (ścieżka z ≤ 12-liniowego zwrotu agenta)
  wyrenderowany obok.
- **Diagnoza awarii:** `claude -p` tylko do odczytu z gotowym kontekstem: krok, argv, exit,
  ostatnie 200 linii logu, wyjście `day_status`, właściwa sekcja sofa-day.md, ścieżki
  artefaktów. Odpowiedź w panelu; ewentualna akcja to osobny guzik operatora.
- Panel nie czyta `.env` ani `settings.local.json` (ma klucz w `env`); środowisko dziecka =
  środowisko panelu + `PYTHONPATH` / `PYTHONUNBUFFERED`; `SOFA_TARGET_RPS`,
  `SOFA_MAX_CONCURRENCY`, `SOFA_NOW` nigdy nie są ustawiane ani zmieniane.

---

## 5. Blokady: nigdy dwóch pisarzy

Dziś **nic** nie blokuje drugiego `run_pipeline` ani `rebuild_day` dla tego samego dnia
(sprawdzone: brak lock / pid w obu plikach). Panel dodaje własny rejestr zasobów
(w `control.sqlite`, plus skan `ps` co 5 s procesów `scripts/sofa/*.py`, także uruchomionych
poza panelem - np. `/sofa-day` w Claude Code):

| zasób | trzymają |
|---|---|
| `DZIEŃ(D)` | run_pipeline / rebuild_day / merge_reads / read_set / agent dnia D |
| `MOSTEK+DB` | settle, RESOLVE, SAMPLES, FIXTURE_CHECK, SPORT_IDENTITY, 1a-mostek, backfille, `refresh_sport_history` |
| `CIĘŻKI` | backfill, replay, refit (wyłączone z panelu), duże `measure_*`; przed startem sprawdza wolną pamięć (OOM 11-18) |
| `LEDGER` | `record_results`, `regrade_settled`, `resettle_sweep` |

Pętle (`shadow_daily`, `cs2_daily`, `capture_closing`, `paper_capture`) **nie blokują** -
z założenia żyją obok buildu. Zablokowany guzik jest szary z powodem: *"Zablokowane: trwa
rebuild_day <D> (pid <pid>, od <HH:MM>Z, uruchomiony poza panelem). Dwóch pisarzy na
DB = `database is locked`."*

**Poza panelem na stałe** (katalog je pokazuje, ale bez "Uruchom"): pojedyncze etapy
(`run_confidence`, `build_coupon*`, `run_sport_*`, `run_fixture_check`, `--only` dowolnego
etapu kuponu - każdy `build_coupon_pdf` zapisuje druk i blokuje nogi), refity / instalacje /
`fit_*` (zgoda operatora + kopia DB), `--only SHEET` (tylko z potwierdzeniem zgody),
`capture_closing` (poza regułą 2b), `paper_bb_handicap --capture`, backfille poza
`backfill_driver`, `purge_entity_alias` (bez argumentów kasuje alias), `calibrate_from_cache`,
`find_women_competitions`, wszystko z `SOFA_NOW`. Brak `kill` pętli, brak zamykania Chrome.

---

## 6. Hooki w pipeline'ie

**W MVP: zero.** Postęp i czas biorą się z `run.log.jsonl`, logów, `.ts.jsonl` nadzorcy
i mtime. Jedyny kandydat na później, jeśli Faza A pokaże, że ETA SAMPLES jest bezużyteczne:
**H1** - addytywna linia `SOFA_PROGRESS: {"stage":"SAMPLES","done":n,"total":m}` co 25 meczów,
włączana zmienną środowiskową, z testem w `tests/sofa`. Zgłoszę osobno z uzasadnieniem;
nie robię bez Twojej zgody.

---

## 7. Szkice ekranów

Liczby w szkicach: lejek 888 → 830 → 688 i karta SAMPLES to prawdziwe wartości dnia 2026-12-06
(`SOFA_SUMMARY` BOARD / RESOLVE / SAMPLES); `<n>`, `<t>` to miejsca na dane.

### Pulpit dnia
```
┌ Sofa Control ─────────────────── [◀ 2026-12-07 ▶] dziś ── [ Start dnia ] ─ ⚙ ┐
│ MOSTEK ● OK <n> kart, poll <s>     PĘTLE cs2 ● shadow ● closing ● paper ○[▶]   │
│ STATUS WARN (clv, fixtures)  iCLOUD ● OK  DOWODY ● before=12-07  SETTLE ● 12-07│
├────────────────────────────────────────────────────────────────────────────────┤
│ D-1 SETTLE ✔ <t>   BOARD ✔ <t>   PAPIER ⚠ exit1  1a-MOSTEK ✔ <t>  1a-FITY ✔    │
│                                                                                │
│ RESOLVE ✔─▶ OFFER ✔─▶ SAMPLES ◐ <t> ▓▓▓▓▓░░ ~<ETA> ─▶ OFFER ○ ─▶ SHEET ○ ─▶ COUPON ○
│                                                                   ↘ CONFIDENCE ○ ┐
│ SHADOW ○ CS2 ○ ─▶ SPORT_IDENTITY ○ ─▶ SPORT_CONFIDENCE ○ ────────────────────────┤
│                                     COUPON_ASSEMBLY ○ ─▶ PDF ○ ─▶ WERYFIKACJA ○    │
├──────────────────────── LEJEK ──────────────┬──────── KUPON ───────────────────┤
│ tablica 888 → dopasowane 830 → READY 688    │ KUPON_<D>.pdf  .html             │
│ piłka 610 READY · tenis 78 READY            │ ostatni render <HH:MM>Z          │
│ legi: piłka <n> tenis <n> hokej <n> kosz <n> │ zablokowane <n> · buildery <n>   │
│       siatka <n> CS2 <n>                     │ removed_by_reads <n>             │
│ odmowy: <powód> <n> · <powód> <n> …  ▸       │                                  │
└─────────────────────────────────────────────┴──────────────────────────────────┘
```

### Etap (kliknięty)
```
┌ SAMPLES · <D> · run <run_id> · leci <t> · pid <pid> ───────────────────────┐
│ [wszystko] [błędy] [SOFA_SUMMARY]   ☑ auto-scroll         log: runs/...log │
│ <HH:MM:SS> --- SAMPLES ---                                                 │
│ <HH:MM:SS> DB_COMMIT_BUSY …                                                │
│ …                                                                          │
├ Karta SOFA_SUMMARY ───────────────────────────────────────────────────────┤
│ OK · wejście 830 · próbki 830 · READY 688 / PARTIAL 14 / BLOCKED 128        │
│ piłka READY 610 · tenis READY 78 · breaker zamknięty                        │
│ artefakt: runs/sofa/<D>/03_samples.json (<HH:MM>Z)                          │
└────────────────────────────────────────────────────────────────────────────┘
```

### Awaria
```
┌ ✖ SPORT_IDENTITY - FAILED (exit 2) · <HH:MM>Z ────────────────────────────┐
│ Co się stało: Sofascore odpowiedział 403 ("challenge"); "aborted":"HTTP 403"│
│ Ostatnie linie:  …                                                         │
│ Co zrobić (sofa-day 4): 403 zatrzymuje krok - NIE ponawiać na odmowę.       │
│   Odczekaj, sprawdź mostek, potem uruchom krok ponownie.                    │
│ [ Sprawdź mostek ]  [ Ponów krok ]  [ Poproś Claude'a o diagnozę ]          │
└────────────────────────────────────────────────────────────────────────────┘
```

### Akcja z planem (przebudowa)
```
┌ Przebudowa dnia 2026-12-07 ─ rebuild_day.py --dry-run ─────────────────────┐
│ notatki: <linie note: z dry-run>                                           │
│  1 BRIDGE        LATE_RESOLVE asks Sofascore                               │
│  2 LATE_RESOLVE  15 board entries with no fixture …                        │
│  … 10 AUDIT_COUPON                                                         │
│ ⚠ Zmienia kupon. Nogi wydrukowane przed startem zostają zablokowane.       │
│                                      [ Anuluj ]  [ Wykonaj przebudowę ]    │
└────────────────────────────────────────────────────────────────────────────┘
```

### Katalog i Historia
```
┌ Katalog skryptów [szukaj: audit_______]  filtr: ☑tylko-odczyt ☐piszące ─────┐
│ audit_ledger     Ledger per wariant i epoka        CZYTA   [Uruchom] ▸ hist.│
│ audit_clv        CLV z closing.jsonl               CZYTA   [Uruchom]        │
│ prepare_refit    Refit na kopii DB                 ZGODA   (tylko komenda)  │
└────────────────────────────────────────────────────────────────────────────┘
┌ Historia ──────────────────────────────────────────────────────────────────┐
│ dzień   werdykt pozycje  7c piłka [grupa]  7c tenis  hokej  kosz  …  raporty│
│ 12-06   WARN    8071     <u> j. [grupa]    <u> j.    …      …        1 ▸   │
│ (sporty i grupy epok osobno - nigdy jedna suma)                           │
└────────────────────────────────────────────────────────────────────────────┘
```

---

## 8. Testy

Offline, szybkie, w `apps/sofa_control/tests/` (własny pytest, osobno od `tests/sofa`):
- **parsery** na wycinkach prawdziwych logów 12-06 (małe pliki tekstowe, nie JSON-y dnia):
  `SOFA_SUMMARY` (wszystkie kształty: zwykły, SHADOW / CS2, SPORT_*, PIPELINE, REBUILD),
  linie `day_status`, `[i/N]`, linie pętli, wyjście `ensure_bridge`, `merge_reads`
  ("unchanged - not rewritten");
- **maszyna dnia** na **atrapach skryptów** (katalog stubów odtwarzających nagrane
  wyjścia i exit) - cały "Start dnia" w sekundach, z gałęziami: mostek exit 2, martwa karta,
  FAILED RESOLVE + ponowienie, 403 w SPORT_IDENTITY, merge exit 2 ×3, MISMATCH, C3 defekt,
  start po 09:00Z;
- **odtworzenie po restarcie**: zabity panel, żywy / martwy / zgubiony job;
- **blokady**: tabela konfliktów, proces zewnętrzny z `ps`;
- **strażnicy reguł** (test, nie obietnica): rejestr komend nie zawiera etapów kuponu,
  refitów, instalacji ani `SOFA_NOW`; kod panelu nie otwiera `.env`, nie ustawia
  `SOFA_TARGET_RPS` / `SOFA_MAX_CONCURRENCY`, nie wysyła sygnałów do pętli, nie używa `--bare`;
  `git diff` na `src/bet/sofa` i `scripts/sofa` pusty w każdym commicie panelu (check w skrypcie bramek);
- **bezpieczeństwo**: POST bez tokenu / z obcym `Origin` / `Host` → 403;
- bramki pipeline'u (`pytest tests/sofa`, ruff, mypy, `check_test_registry`) puszczam
  przy każdym commicie bez zmian.

## 9. Bezpieczne wdrożenie

| faza | co | warunek przejścia |
|---|---|---|
| A. Podgląd | panel tylko czyta (artefakty, logi, `day_status`, `/health` mostka); dzień robi `/sofa-day` jak dziś | 2-3 dni: każdy etap i liczba w panelu zgadza się z raportem `/sofa-day` (spis rozbieżności = 0) |
| B. Cień | `day_runner` w trybie cienia na prawdziwym dniu obok `/sofa-day`: zapisuje *swoje* decyzje (co, kiedy, dlaczego), nic piszącego nie puszcza | oś czasu decyzji panelu = kroki `/sofa-day` (te same warunki startu, te same stopy); różnice wyjaśnione |
| C. Przejęcie | "Start dnia" wykonuje; ja przy pierwszym dniu obserwuję; `/sofa-day` zostaje jako plan awaryjny | dzień zakończony z raportem zgodnym z formatem sofa-day, `day_status` bez BROKEN |

## 10. Kolejność budowy (każdy krok do pokazania w przeglądarce)

| krok | co dostajesz | pokaz |
|---|---|---|
| K0 | spike, bez UI: `claude -p --agent` vs frontmatter, `/sofa-verify` w `-p`, `PYTHONUNBUFFERED` | notatka z wynikiem |
| K1 | szkielet: venv, FastAPI, token / Origin, layout, wybór daty, kafelki `day_status` | pulpit z prawdziwymi checkami 12-06 |
| K2 | diagram etapów + lejek + kupon odtworzone z logów / artefaktów dowolnego dnia | 12-06 i dziś |
| K3 | podgląd logu SSE z filtrem + karty `SOFA_SUMMARY` | żywy `daily_<D>.log` pętli |
| K4 | kafelki mostka (`/health`) i pętli (pid, wiek kroku) | **start Fazy A** |
| K5 | nadzorca jobów + `control.sqlite` + blokady + skan `ps`; pierwsze akcje tylko-do-odczytu (`day_status`, `audit_ledger`, `audit_clv`, `read_set --unread`) | uruchom, zamknij przeglądarkę, wróć |
| K6 | katalog skryptów (z 117 wpisów: formularz, opis, klasa, historia) | wyszukiwarka |
| K7 | przebudowa: dry-run → plan → Wykonaj; wieczorna; `build_coupon_html`; `run_boosts`; `report_market_coverage` | prawdziwa przebudowa przy Tobie |
| K8 | agenci: weryfikator + merge + reguła przebudowy; diagnoza tylko-do-odczytu; render `.md` | weryfikacja dnia z panelu |
| K9 | `day_runner` w trybie cienia + ekrany awarii | **Faza B** |
| K10 | `day_runner` wykonuje | **Faza C** |
| K11 | Historia (ledger per sport i grupa epok, raporty weryfikacji) | lista dni |
| K12 | `/sofa-analyze` i `/kupon` z odpowiedzią przez `--resume` | kupon z panelu |
| K13 | launchd + `Sofa Control.app` w Docku | klik w ikonę |

## 11. Znalezione przy okazji (nie naprawiam bez zgody)

- `audit_ledger.py` zwraca tylko 0 lub 2 (`:530-534`); `CLAUDE.md` pisze "exit 1 on a
  `MISMATCH`". MISMATCH zgłaszają `record_results.py` i `day_status`. Panel wierzy kodowi.
- `references/commands.md` obejmuje 114 z 266 skryptów; brakuje m.in.
  `launch_bridge_browser`, `measure_bridge_capacity`, `audit_slip`, `run_settle`,
  `run_late_resolve`.
- `backfill_entity_map` pisze domyślnie, a `commands.md:72` opisuje `--apply`, którego nie ma.
- `fit_confidence.py --classes-only` w formie z `commands.md:82` pisze zainstalowany
  `config/sofa_confidence_calibration.json` (domyślne `--out`).
- `run_pipeline.py` i `rebuild_day.py` domyślnie biorą dzisiejszą datę - panel zawsze
  podaje ją jawnie.

## 12. K0 - wynik (2026-12-07)

Spike bez prawdziwego dnia: nieszkodliwy prompt ("nie wołaj narzędzi, zacytuj dosłownie
albo napisz NOT IN CONTEXT"), narzędzia z efektami odebrane (`--disallowedTools Bash Edit
Write NotebookEdit WebFetch WebSearch Agent Task`), `--max-budget-usd`. Koszt całego spike'u
~1,1 USD. Strumienie: scratchpad sesji (nie w repo).

**Binarka.** `~/.local/share/fnm/aliases/default/bin/claude` = 2.1.337 (stała ścieżka).
`/opt/homebrew/bin/claude` = starsza 2.1.332; ścieżki `fnm_multishells/<pid>/` są ulotne
(znikają z powłoką). Panel bierze alias `default` fnm i przy starcie zapisuje wersję.

**1. `claude -p --agent X` - frontmatter honorowany tylko częściowo.**

| pole frontmattera | `-p --agent X` (agent jako wątek główny) | `-p` → narzędzie Agent → X (podagent, jak dziś w /sofa-day) |
|---|---|---|
| `model` | tak: tenis → `claude-sonnet-5-5`; weryfikator (bez `model`) → domyślny `claude-opus-5-5` | tak: `claude-sonnet-5-5` |
| `tools` | tak (w `init` tylko narzędzia z listy agenta, brak Skill / TodoWrite / ToolSearch) | - |
| treść agenta jako prompt systemowy | tak (opisuje swoją rolę) | tak |
| `omitClaudeMd: true` | **nie**: cytuje dosłownie CLAUDE.md ("Cost = context x turns. Measured 11-01..11-30 ...") i MEMORY.md ("no branches; push only when asked") | **tak**: oba NOT IN CONTEXT |
| `skills` (sofa-pipeline) | **nie**: "This file is your whole standing brief - ..." NOT IN CONTEXT | **tak**: cytuje "you do not get CLAUDE.md." |

Czyli `--agent` daje agentowi CLAUDE.md + pamięć zamiast jego kontraktu (`sofa-pipeline`) -
inny agent niż ten, który dziś pracuje w /sofa-day, i drożej (~50 KB kontekstu więcej).
**Plan A z pkt 4 odpada.**

**2. `claude -p "/komenda arg"` rozwija komendę projektu.** W `init.slash_commands` są
`kupon, sofa-analyze, sofa-day, sofa-rebuild, sofa-settle, sofa-verify`. Mechanizm
sprawdzony na atrapie komendy w katalogu poza repo (`$ARGUMENTS` podstawione, kanarek
zwrócony). `/sofa-verify` na prawdziwym dniu **nie** był odpalany.

**3. `PYTHONUNBUFFERED=1` daje żywy log.** Skrypt drukujący linię co 0,5 s z wyjściem do
pliku: bez zmiennej po 1,6 s plik ma 0 linii (wszystko na końcu), z nią 4 linie.
`run_pipeline.py` i `rebuild_day.py` same robią `flush=True` na markerach (`--- STAGE ---`,
`SOFA_SUMMARY`, plan), ale reszta wyjścia etapów bez zmiennej by stała.

**Przy okazji:** `claude -p` bez stdin czeka 3 s i pisze ostrzeżenie do strumienia
("no stdin data received") - panel daje dziecku `stdin=DEVNULL` i czyta tylko linie `{`.
Hooki użytkownika (SessionStart, UserPromptSubmit, Stop) odpalają się w `-p`; hook
`PostToolUse` raportu analityka nie był testowany (spike nic nie zapisywał).

**Rekomendacja na K8 (do decyzji operatora):** wariant B' - "cienki dyspozytor":
`claude -p "<spawn dokładnie jednego podagenta sofa-verifier z tym promptem dosłownie,
zwróć jego odpowiedź>" --model opus --allowedTools Agent ...`. Podagent dostaje swój
frontmatter w całości (sprawdzone wyżej), a `merge_reads` / przebudowę / `day_status`
dalej puszcza panel (blokada dnia tylko na czas agenta). Narzut: jedna krótka sesja główna
(~0,3 USD na wywołanie, CLAUDE.md wczytany w dyspozytorze, nie w agencie). Plan B z pkt 4
(`/sofa-verify D` w całości) też działa, ale wtedy model sam robi merge i przebudowę
i trzyma blokadę dnia do końca. Weryfikator dziedziczy model rodzica (brak `model` we
frontmatterze), więc dyspozytor musi być na Opusie, żeby weryfikator był taki jak dziś.

**Decyzje operatora po K0 (2026-12-07):** budowa K1-K13 ciągiem (commit po każdym kroku,
bez przystanków); akcje piszące i tryb "wykonuj" `day_runner` za flagą w konfiguracji,
domyślnie **wyłączoną** - panel startuje w Fazie A / B; prawdziwa przebudowa (K7) razem
z operatorem. Agenci: **wariant B'** (cienki dyspozytor na Opusie → jeden podagent).
K13: tylko pliki (plist, `.app`, install / uninstall), bez instalacji w systemie.

**K5 - rozbieżność planu z kodem (`read_set --unread`).** Plan (pkt 10, K5) liczy
`read_set --unread` do akcji tylko-do-odczytu, ale `read_set.py` w zwykłej formie kasuje i
pisze `runs/sofa/<D>/read_set/read_set_*.json` (`read_set.py:412-416, 443`), a bez
`--no-dossier` pyta Sofascore o h2h i składy (`:424-429`, `h2h.json`, `lineups_prematch.json`
w katalogu dnia). Panel uruchamia go więc jako
`read_set.py --date D --unread --no-dossier --no-forecast --out-dir <katalog joba>/read_set`:
ta sama lista nóg bez odczytu, zero zapisu w dniu, zero mostka (sprawdzone na 12-07: katalog
dnia bez zmian). Pełny `read_set` (z dossier) zostaje krokiem `/sofa-analyze` (K12).

**K9 / K10 - jak zbudowane (2026-12-07).** Jeden planista (`apps/sofa_control/sofa_control/day_runner.py`,
`evaluate`) dla obu trybów; ten sam stan dnia daje te same decyzje. Sprawdzone na prawdziwych
dniach 12-06 i 12-07 (podgląd planu): każdy krok z pkt 2 rozpoznany jako zrobiony, z dowodem z
artefaktu lub logu. Uwagi:
- **Cień widzi krótkie kroki tylko przez skan `ps` co 5 s.** `ensure_bridge`, `merge_reads`,
  SHADOW / CS2 / SPORT_IDENTITY trwają sekundy - jeśli skan ich nie złapał, krok jest
  "wnioskowany" z późniejszego (np. `sport_fixtures.json` nowszy niż koniec PIPELINE) i tak
  opisany. Merge weryfikatora: "zapisał" = `reads.json` / `vetoes.json` nowsze niż raport.
- **Rozliczenie D-1 w trybie wykonania** = przepływ `flows.py settle` (lista 2a, każdy skrypt
  osobnym jobem, wyjścia w `apps/sofa_control/state/settle/<D-1>/`). `ensure_bridge` settlera
  pominięty (krok 0 przebiegu go zrobił). `record_results` od daty starszego regrade: każda
  data spoza linii `PLAN` / `SOFA_SUMMARY` w wyjściu sweepa (nadmiar = ponowny zapis tych
  samych dni, idempotentny).
- **Blok mostka 1a i fity** idą przez `flows.py bridge-part` / `fits` (bez powłoki), z tymi
  samymi liniami w tych samych logach (`<name> exit n`, `BRIDGE_PART_DONE`, `EXIT n`).
- **Analitycy przy starcie** nie są oferowani: odczyty są na żądanie (`/sofa-analyze`, K12).
- **Zatrzymanie przebiegu** = plik `stop` (koniec po bieżącym kroku); nic nie jest zabijane (D5).
  "Ponów krok" na ekranie awarii = plik `retry_<krok>`; krok liczony od nowa przy następnym ticku.
- Blokady: procesy potomne joba panelu (np. skrypty w bloku mostka) liczą się jako panelowe,
  nie "uruchomione poza panelem".

**K12 - /sofa-analyze jako cała sesja, nie krok po kroku (2026-12-07).** Pkt 3 opisuje
`/sofa-analyze` jako R (read_set, podział, merge, przebudowa, pętla C3) + C (analitycy).
`sofa-analyze.md` krok 1 i 1a uruchamia jednak `build_coupon.py --date D` (etap kuponu,
którego panel nigdy nie startuje - pkt 5 i strażnik rejestru) i sam decyduje o oknie,
buforze i podziale zestawu. Panel puszcza więc `/sofa-analyze` tak jak `/kupon`: jedna sesja
`claude -p "/sofa-analyze D [okno ..] [dodatkowo: ..] [sekcja N]" --session-id <uuid>`,
argumenty walidowane przed startem (R), odpowiedzi operatora przez `--resume <uuid>`.
Każda tura trzyma blokadę DZIEŃ(D) + MOSTEK+DB do swojego końca (to wariant "plan B" z pkt 4).
Limity: `/kupon` 15 USD, `/sofa-analyze` 30 USD na turę (`agents.CONVERSATION_BUDGET_USD`).
Panel pokazuje przebieg (narzędzia / skrypty / podagenci), odpowiedź, `slips/*.md` i raporty
`<D>_*.md` powstałe w czasie rozmowy.
