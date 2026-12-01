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

## 4. Do decyzji operatora (niewdrożone)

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
