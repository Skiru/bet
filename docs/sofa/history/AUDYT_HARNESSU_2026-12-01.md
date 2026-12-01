# Audyt harnessu `.claude` - 2026-12-01

Zlecenie operatora: głęboki audyt harnessu AI (agenci, komendy, skille, hook,
CLAUDE.md) pod kątem wygrywalności kuponu, kosztów i wydajności; porównanie
ze standardami produkcyjnymi; wdrożenie poprawek.

## 1. Pomiar kosztów (transkrypty 2026-11-01..11-30)

Ekwiwalent cen API (Opus 5.5: $4 / $20, cache read $0.20; Sonnet 5.5:
$2 / $10, cache read $0.10; zapis cache 1.25x / 2x). Razem ~**$1 544**.

| rodzaj sesji | koszt | udział | uruchomień | tur / uruch. | kontekst startowy (mediana) |
|---|---|---|---|---|---|
| subagenci general-purpose | $521 | 33.7% | 89 | 78 | 69.5k tok. |
| sesje główne | $371 | 24.0% | 90 | 60 | 87.6k tok. |
| sofa-analyst-football (Opus) | $320 | 20.7% | 134 | 33 | 32.9k tok. |
| sofa-verifier (Opus) | $112 | 7.3% | 35 | 64 | 24.6k tok. |
| sofa-analyst-tennis (Opus) | $98 | 6.3% | 71 | 24 | 33.8k tok. |
| sofa-analyst-sport (Sonnet) | $43 | 2.8% | 141 | 10 | 31.8k tok. |
| reszta (Plan, fork, runner, settler, ...) | $79 | 5.1% | | | |

Ustalenia:

- **CLAUDE.md 82 KB (~22k tokenów)** w każdej turze sesji głównej i każdego
  subagenta general-purpose (razem 58% kosztu). Standard Claude Code:
  CLAUDE.md < 200 linii, szczegóły w skillach / referencjach ładowanych na
  żądanie (code.claude.com/docs/en/memory, /costs).
- **Effort nieprzypięty**: weryfikator 9 z 35 razy biegł na `low` (odziedziczył
  effort sesji operatora), runner 9 z 9 razy. Głębokość kontroli zależała od
  tego, jak operator otworzył sesję.
- **Brak `maxTurns`**: najdłuższe przebiegi - analityk piłki 79 tur, weryfikator
  114, runner 92; jeden subagent refitu (11-05) 1 209 tur, **~$99 = 6% miesiąca**
  (koszt rośnie z kontekstem x turami).
- **PDF-y czytane w całości**: analityk tenisa wczytywał PDF-y z WebFetch
  (plan gier) narzędziem Read - 17 odczytów, 5.4 MB, raz 3.3 MB naraz.
- Hook raportów: ~18 ms na wywołanie Bash - pomijalne; filtr `if` odrzucony
  (ryzyko cichego wyłączenia kontroli za ~6 min/mies.).
- MEMORY.md 18 KB: ~$2/mies. - przycinanie odrzucone (ryzyko utraty przywołań).

## 2. Wygrywalność: wartość odczytów

`measure_read_value.py --from 2026-10-27 --to 2026-11-30 --all-sports`:

| grupa | n | ROI | 95% |
|---|---|---|---|
| zostawione (czytane, na kuponie) | 11 409 | -4.7% | [-6.0, -3.4] |
| zdjęte przez analityków | 105 | **+7.9%** | [+0.8, +15.7] |
| zdjęte przez weryfikatora | 44 | -2.7% | [-22.5, +44.4] |

Różnica (hit - 1/odds) zdjęte minus zostawione: +7.2 pp [-1.2, +16.6].
Usunięcia analityków **nie poprawiły kuponu** - zdjęte nogi wygrywały
częściej niż zostawione (różnica nieistotna, kierunek niekorzystny). To samo
co audyt 10-26 (-0.9 pp [-5.9, +4.2]). Analitycy to ~30% kosztu.

## 3. Wdrożone poprawki

### Koszt i determinizm
- CLAUDE.md **82 KB -> 27 KB** (1 063 -> ~430 linii): zasady zostają, pełne
  sekcje (artefakty, pewność, co drukuje, sporty, rozliczenie, wszystkie
  opcje wejść) dosłownie w `.claude/skills/sofa-pipeline/references/coupon-rules.md`.
  Oszczędność ~15k tokenów na turę sesji głównej i general-purpose
  (~12.7k tur/mies.): ~$40/mies. odczytów cache + zapisy przy każdym starcie.
- Każdy agent `sofa-*`: `effort: medium` i `maxTurns` (~2x najdłuższego
  przebiegu).
- Reguła sesji: jedna faza na subagenta (>~150 tur - stan do pliku, świeży
  agent); długie przebiegi w tle z Monitor.
- PDF z WebFetch: `pdftotext | grep`, nigdy Read w całości.
- Test `tests/sofa/test_harness_budget.py`: CLAUDE.md <= 30 KB, kontekst
  startowy agenta <= 85 KB, przypięty effort / maxTurns, hook z timeoutem.

### Poprawność (kod, z testami `tests/sofa/test_harness_audit_fixes.py`)
- **Obejście kontroli raportu**: `report_check` czytał tylko blok
  „```json reads”, `merge_reads` każdy blok ```json - inna etykieta omijała
  wszystkie kontrole (USUNIĘCIE BEZ FAKTU, RYNEK, KRECZ, STABILNOŚĆ) i
  scalała się. Teraz oba czytają tak samo.
- **Szerokie usunięcia** (`USUNIĘCIE SZEROKIE`, od raportów z 2026-12-02):
  WATCH / NO_BET z pustym `market` / `subject` / `direction` zdejmował każdą
  nogę meczu (22 takie odczyty 10-13..11-30). Puste `line` dozwolone.
- **Fakt starszy niż cena** (`FAKT STARSZY NIŻ CENA`, od 2026-12-02): kontrakt
  wymagał faktu nowszego niż cena, kod przyjmował dowolną datę.
- **KEEP ZBIORCZY** blokuje merge od 2026-12-02 (oznaczał nieprzeczytane nogi
  jako czytane w C3).
- **Delta**: pełny przegląd cytujący „[wcześniej: …]” w dalszej części był
  liczony jako delta - pomijał kontrole faktów zabójczych / zestawienia i nie
  resetował zegara 6 h (kolejne odczyty robiły pełny przegląd od nowa).
- **Hook**: łapie też `tee -a`, `cp` / `mv`, `sed -i` / `perl -i`, zapis przez
  zmienną, ścieżkę względną po `cd`.
- `day_status` iCloud WARN wskazywał `build_coupon_pdf.py` (druk ręczny) -
  teraz `build_coupon_html.py`.
- Test retired-product: polska etykieta „Zwiń wszystkie” nie jest produktem
  WSZYSTKIE (dopasowanie wielkimi literami).

### Kontrakty (tekst)
Patrz sekcja 5 - lista poprawek kontraktów z audytu procesowego i
analitycznego.

## 4. Do decyzji operatora (wdrożone 2026-12-01 - punkty 1-3, sekcja 6)

1. **Analitycy piłki i tenisa na Sonnet** - ~$200/mies. (~13%). Ich usunięcia
   nie mają zmierzonej wartości (sekcja 2); sport na Sonnet od 10-26 bez
   gorszego wyniku.
2. **Usunięcia z odczytów jako adnotacja** (jak etykieta stabilności) albo
   węższy zestaw - zmienia to, co drukuje: przełącznik + test w przód.
3. sofa-day kroki 3-4 (CONFIDENCE..COUPON przed analitykami) powtarza krok 7
   przy dniu bez analityków - skrócenie dnia o jeden przebieg.
4. Duplikat kontraktu usunięć w `sofa-pipeline/SKILL.md` i `sofa-analysis-core`.

## 5. Poprawki kontraktów (tekst, 25 z 26 zweryfikowanych znalezisk)

Procesowe:
- weryfikator: per-set tenis z modelu punktowego (od 11-06) nie jest już
  sprawdzany jako `p_central == forecast_p` - inaczej uczciwy weryfikator
  zdejmowałby każdą nogę `games_set1/2_total` jako DEFEKT (1 054 z 1 056
  wierszy 11-30 się różni z założenia);
- weryfikator: odtworzenie pewności czyta line evidence tak jak CONFIDENCE
  (`verify_legs.day_evidence`, offset po kubełku ceny od 10-30);
- `rebuild_day.py` (10-42 min) w tle w sofa-day / rebuild / verify / analyze -
  Bash na pierwszym planie ucina po 10 min, w połowie przebudowy;
- `/sofa-analyze okno` czyta tylko mecze okna (`--event-ids`);
- `/kupon`: bez domyślnego limitu 2 nóg w tekście; `slip_experiment.py settle`
  z wymaganym `--date` (bez niego exit 2); pełne flagi `build_slip.py`;
- weryfikator zwraca liczbę „kurs zmieniony” (od niej zależy przebudowa),
  bez ręcznego audytu `06_coupon.json`, `audit_day_deep.py` tylko na dniu
  rozliczonym; blok kandydatów `verify_legs` opisany jako niescalalny wprost;
- tekst sprzed sticky read setu (11-25) poprawiony w 4 plikach; `artifacts.md`
  (HTML jedna strona, sekcja statystyczna, `stability`, `MORALE`, strony T1/T1..).

Analityczne:
- wyszukanie nóg kuponu: z ~76 KB (cały mecz, wszystkie pola) do ~0.6 KB
  (rynek nogi, pola używane) - sprawdzone na 11-30;
- zapytanie `style.matchup` tylko dla rynków nóg, z polami progu RYNEK
  (`price_gap`, `joint`) - bez nich analityk liczył próg od pewności;
- `LEG_WITHOUT_READ` dla rozpoczętych / nieosiągniętych nóg - oczekiwany
  (koniec zbędnych przepisań raportu);
- „luka model-próbka” to notatka, nigdy usunięcie (kod i tak odrzucał);
- nieaktualne fakty modelu (kartki bez closeness od 11-10, termin w 1X2 od
  11-09), tabela kontroli zgodna z kodem, nowe reguły 12-02 opisane.

Pominięte: bufor `--buffer 25` w `/sofa-analyze` - przy sticky secie nadal
czyta mecze wchodzące po starcie członków, więc oszczędza rundę C3.

## 6. Wdrożenie decyzji operatora (2026-12-01, „WDROŻYĆ WSZYSTKO”)

### 6.1 Analitycy piłki i tenisa na Sonnet
`model: sonnet` w `sofa-analyst-football` i `sofa-analyst-tennis` (jak
`sofa-analyst-sport` od 10-26). Oszczędność ~$200/mies. (~13% listopada).
Działa od następnej sesji (definicje agentów wczytują się przy starcie).

### 6.2 Odczyty jako adnotacja - T-READ-FLAG-FORWARD
Przed projektem przełącznika usunięcia rozbito według podstawy
(10-27..11-30, `measure_read_value.py`, ROI przy wydrukowanym kursie,
bootstrap po meczu):

| podstawa usunięcia | n | trafność | 1/kurs | ROI | 95% |
|---|---|---|---|---|---|
| analityk, ocena (WEB / RYNEK / KRECZ) | 85 | 0,882 | 0,809 | +9,2% | [+0,7; +18,2] |
| analityk, DEFEKT | 20 | 0,800 | 0,778 | +2,4% | [-18,6; +29,7] |
| weryfikator, DEFEKT | 38 | 0,737 | 0,824 | -11,0% | [-22,8; +25,0] |
| zostawione (przeczytane) | 11 409 | 0,785 | 0,823 | -4,7% | |

Szkodzą usunięcia z oceny; defekt to poprawność (noga błędna na wydruku).
Stąd `epochs.READ_REMOVALS_ANNOTATE` (kupony budowane od **2026-12-02
00:00Z**, grupa księgi „od 12-02”):

- WATCH / NO_BET zdejmuje nogę tylko na prawdziwym `DEFEKT:`
  (`veto.defect_sourced`; reguła `FALSE_DEFECT` przeniesiona z
  `report_check` do `veto`, więc merge i kupon oceniają defekt tak samo);
- weto zdejmuje tylko jako `SAMPLE_UNINFORMATIVE` albo defekt; weto CONTEXT /
  PRICE / OTHER staje się odczytem NO_BET analityka na swoich nogach
  (`veto.split_vetoes`) - weto nie obchodzi przełącznika;
- każdy inny odczyt zostaje na wydrukowanej nodze jako `read_flag`
  (`WATCHED` / `READ_NO_BET`) - PDF i HTML mówią „adnotacja”, noga liczy się
  do wyniku kuponu;
- C3 (`audit_variants`): noga z adnotacją to notatka; pojedyncza bez
  `read_flag` pod odczytem z oceny - defekt;
- bez zmian: `MODEL_ABOVE_OWN_SAMPLE`, reguły źródeł w merge, `/kupon`
  (kupon z czatu dalej odrzuca nogę z odmową), selektor 06.

Test w przód T-READ-FLAG-FORWARD (`config/sofa_test_registry.json`): po
150 nogach z adnotacją, różnica (trafność - 1/kurs) z adnotacją minus bez;
PASSED (granica 95% < 0) pozwala zaproponować powrót usunięć z oceny.

### 6.3 Krótszy `/sofa-day`
Kroki 3-4 (tymczasowe CONFIDENCE, SPORT_CONFIDENCE, COUPON_ASSEMBLY) tylko
gdy w przebiegu są analitycy; inaczej pierwsze CONFIDENCE robi
`rebuild_day.py` w kroku 7 (FIXTURE_CHECK .. PDF). SHADOW / CS2 /
SPORT_IDENTITY zostają zawsze - przebudowa odświeża zrzuty sportów tylko przy
starej cenie, więc pierwszy zrzut dnia musi powstać w kroku 4. Pierwsze
CONFIDENCE czeka na `EXIT` dowodu z linii.

Testy: `tests/sofa/test_read_flag.py` (przełącznik, defekt, weto, sport,
CONFIDENCE end-to-end, C3, księga, PDF / HTML).

### 6.4 Weryfikacja (iteracyjnie)
- Bramki: pytest `tests/sofa`, ruff, mypy `--strict`, `check_test_registry`.
- Niezależny przegląd diffu (osobny agent, sama specyfikacja) znalazł:
  - **błąd** - C3 czytał zegar `built` ustawiany tylko w pętli pojedynczych;
    kupon bez pojedynczych = `UnboundLocalError` w każdej przebudowie (test
    pada na starym kodzie, przechodzi na nowym);
  - **ryzyko** - kupon i merge oceniały „prawdziwy defekt” różnymi
    regułami. Próba zawężenia `FALSE_DEFECT` do zdania `DEFEKT` (do „;”)
    otwierała furtkę (krótki `DEFEKT: x;` + rating po średniku zdejmuje nogę) -
    druga iteracja przeglądu ją znalazła. Ostatecznie **jedna funkcja**
    `veto.defect_sourced` (cała reszta powodu, jak merge od 10-26), którą woła
    też `report_check.fact_sourced`; na historii 166 z 507 odmów z
    „DEFEKT” to prawdziwe defekty, reszta to rating / FOOTBALL_RATING. Cena:
    2 prawdziwe defekty nawierzchni wspominające rating zostałyby adnotacją;
  - noga oznaczona tylko wetem wypadała z T-READ-FLAG-FORWARD - poprawione;
    noga zdjęta automatem nie niesie `read_flag`; licznik `vetoes_as_reads`;
    kontrakt `sofa-runner`.
- Replay E2E na kopii dnia (CONFIDENCE → COUPON_ASSEMBLY → C3 → HTML):
  11-30 z wstrzykniętym odczytem z sieci i wetem CONTEXT - włączony: 49 nóg
  wydrukowanych z adnotacją (1 `WATCHED`, 48 `READ_NO_BET`), C3 czysty z
  notatką; wyłączony: te same 49 zdjęte jak dotąd. 11-21 (23 odczyty
  weryfikatora `DEFEKT`): włączony = wyłączony, 228 zdjętych.
- Niesprawdzone: render PDF na replayu (kopiuje do iCloud operatora) -
  etykietę sprawdza test jednostkowy; pierwszy prawdziwy dzień to 12-02.
- Świadomie bez zmian: `audit_vetoes.py` (7e) dalej ocenia weta jako
  usunięcia - po 12-02 weto z oceny to „co by zdjęło”;
  `measure_stability_label.py` liczy WATCH / NO_BET jako zdjęte (mierzy
  pary KEEP, wynik bez zmian).
