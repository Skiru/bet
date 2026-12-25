# `sofa` — pełny opis pipeline'u

Jedyny obowiązujący pipeline w tym repozytorium. Statystyki: **Sofascore**.
Ceny: **Superbet**. Produkt: **`runs/sofa/<data>/KUPON_<data>.pdf`**.

Ten dokument opisuje przepływ w całości i w szczegółach: każdy etap, czym
płaci, co zapisuje, jaką bramkę stosuje i z jaką stałą. Jest źródłem
pochodnym — **źródłem prawdy jest kod**, a przy każdej liczbie napisane jest,
w którym pliku ona żyje. Gdy dokument i kod się rozejdą, rację ma kod, a ten
plik jest usterką.

Co czytać zamiast tego:
- chcesz przeprowadzić dzień → [`RUNBOOK.md`](RUNBOOK.md)
- chcesz zrozumieć rolę agentów → [`AGENTIC_FLOW.md`](AGENTIC_FLOW.md)
- chcesz zweryfikować gotowy kupon → [`VERIFY_PROTOCOL.md`](VERIFY_PROTOCOL.md)
- chcesz ruszyć stałą lub bazę ligową → [`CONFIG.md`](CONFIG.md)
- chcesz wiedzieć, co odpowiada API Sofascore → [`REFERENCE.md`](REFERENCE.md)

---

## 0. Najpierw: nazwy etapów

```
BOARD → RESOLVE → OFFER → SAMPLES → OFFER → SHEET → COUPON
                                          ↘ CONFIDENCE ─────────────┐
   SHADOW / CS2 (migawki) → SPORT_IDENTITY → SPORT_CONFIDENCE ──────┤
                                                    COUPON_ASSEMBLY → PDF   ★ produkt
        w przebudowie, po OFFER, przed CONFIDENCE:  FIXTURE_CHECK
        (osobno, świadomie:)  SETTLE → FIT
```

**Nie ma etapu `DISCOVER`, `ENRICH`, `ANALYZE`, `MARKET_CONTEXT` ani
`TIPSTERS`.** To słownik wycofanego pipeline'u `simple`
(usuniętego z repozytorium 2026-10-05; jest w historii gita).
Oba pipeline'y **nie dzielą ani linii kodu, ani jednej nazwy etapu**, i nie
istnieje mapowanie między nimi. Sięgnięcie po słownik `simple` to najczęstszy
sposób na zmarnowanie pierwszego kwadransa sesji — zdarzyło się 2026-09-21
i jest powodem, dla którego ten akapit stoi na początku.

Źródło prawdy o kolejności: `DEFAULT_SEQUENCE` w `scripts/sofa/run_pipeline.py`
(kończy się na COUPON). `SETTLE` i `FIT` **nie są** w `DEFAULT_SEQUENCE` —
celowo. Poza sekwencją, ale w `STAGE_MODULES` (więc `--only X` działa):
`FIXTURE_CHECK` (`run_fixture_check.py`), `SPORT_IDENTITY`
(`run_sport_identity.py`), `SPORT_CONFIDENCE` (`run_sport_confidence.py`),
`COUPON_ASSEMBLY` (`build_coupon.py`), oraz `SETTLE`, `CS2`, `CS2_SETTLE`,
`SHADOW`, `SHADOW_SETTLE`. CONFIDENCE (`run_confidence.py`) i PDF
(`build_coupon_pdf.py`) to skrypty, nie moduły etapów — nie ma `--only
CONFIDENCE`.

| pojęcie | znaczenie |
|---|---|
| **fixture** | jeden mecz, klucz `sofascore_event_id` (int) |
| **metric** | mierzona wielkość, np. `corners_total`, `games_won_for` (30 piłkarskich w `FOOTBALL_METRICS`, 25 tenisowych w `TENNIS_METRICS`, 3 zawodnicze w `PLAYER_METRICS` z `src/bet/sofa/players.py`) |
| **subject** | czyja to wielkość; `""` dla metryk `*_total`, nazwa strony dla `*_for`, **nazwisko zawodnika** dla `player_*_for` |
| **rung / szczebel** | jedna linia rynku: (market, subject, line, direction) |
| **ladder / drabina** | wszystkie linie tego samego rynku wystawione przez Superbet |
| **p_central** | prawdopodobieństwo z naszej próbki; od 2026-10-05 07:15Z (epoka `stats_only`) bez ceny w środku |
| **p_bar** | p_central po korekcie kalibracyjnej, zmieszane z ceną rynku — cenowe, tylko dla `06_coupon.json` |
| **pewność** (`confidence`) | dolna granica zmierzonej realizacji kubełka krzywej — jedyna liczba, po której kupon sortuje i bramkuje |
| **model** (`forecast_p`) | rating / model wyniku / silnik CS2, nieskalibrowany; drukowany obok, nigdy nie bramkuje ani nie sortuje |
| **surplus** | `offered_odds − required_odds` |
| **leg / noga** | pojedyncza pozycja kuponu (singiel albo noga Bet Buildera), rankowana `confidence`, nie `p_central` |
| **builder** | Bet Builder: 2–4 legi z **jednego** meczu |

---

## 1. Mapa dnia

```
                    Superbet (publiczne, bez limitu)
                              │
                       ┌──────▼──────┐
                       │   BOARD     │  1 request, <1 s
                       └──────┬──────┘
                              │ 01_board.json          (BoardFixture[])
      most przeglądarkowy     │
      (Sofascore 403 bez niego)
                       ┌──────▼──────┐
                       │  RESOLVE    │  ~8 req/fixture
                       └──────┬──────┘
                              │ 02_fixtures.json       (Fixture[])
                       ┌──────▼──────┐
                       │  OFFER #1   │  Superbet; które rynki mają cenę
                       └──────┬──────┘
                              │ 04_offer.json          (FixtureOffer[])
                       ┌──────▼──────┐
                       │  SAMPLES    │  ~12 req/fixture — 80% czasu dnia
                       └──────┬──────┘
                              │ 03_samples.json        (FixtureSamples[])
                       ┌──────▼──────┐
                       │  OFFER #2   │  świeża cena pod próg
                       └──────┬──────┘
                              │ 04_offer.json  (nadpisane)
   config/sofa_*.json ──►┌────▼────┐
                         │  SHEET  │  offline, cała wycena
                         └────┬────┘
                              │ 05_sheet.json          (SheetRow[])
             vetoes.json ─────┼─────────────────┐
                       ┌──────▼──────┐    ┌─────▼──────────┐
                       │   COUPON    │    │  CONFIDENCE    │
                       └──────┬──────┘    └─────┬──────────┘
            06_coupon.json/.md│                 │ 08_confidence.json/.md
            06_dropped.json   │                 │
                              │           ┌─────▼───────────┐
             (NIE jest kuponem)           │ COUPON_ASSEMBLY │ ◄── 08_confidence_sports.json
                                          └─────┬───────────┘
                                                │ 11_coupon.json
                                          ┌─────▼──────┐
                                          │    PDF     │
                                          └─────┬──────┘
                                                │ KUPON_<data>.pdf  ★ produkt, 12_printed.json
                                                │ KUPON_<data>.html   widok z filtrami (nie kupon)

   Sporty mierzone (od 2026-10-05 08:30Z):
     SHADOW / CS2 snapshots.jsonl ──► SPORT_IDENTITY (most) ──► sport_fixtures.json
                                  └─► SPORT_CONFIDENCE ──► 08_confidence_sports.json
   Złożenie (od 2026-10-05):
     08_confidence.json + 08_confidence_sports.json + vetoes/reads/read_requests
       ──► COUPON_ASSEMBLY ──► 11_coupon.json ──► PDF ──► KUPON_<data>.pdf + 12_printed.json

   D-1:  05_sheet + wyniki ──► SETTLE ──► 07_settled.json ──► data/sofa.db
                                                                  │
                                                     FIT (osobno) ──► config/
```

Pętla `SETTLE → data/sofa.db → FIT → config/ → SHEET` jest **jedynym**
miejscem, w którym jeden dzień wpływa na następny. Dlatego przeterminowany
plik konfiguracyjny jest cichy i kosztowny, a przefitowanie w środku dnia
psuje porównywalność z dniem poprzednim.

---

## 2. Etap 0 — most przeglądarkowy

Od 2026-09-17 Sofascore odpowiada **403 na każdego klienta nieprzeglądarkowego**
na prefiksie `/api/v1/`. Nie omija tego `curl_cffi`, nie omija tego żaden
odcisk TLS. Jedyna działająca droga to **prawdziwa karta przeglądarki** na
`sofascore.com` z userscriptem, który odpytuje lokalny serwer o zadania.

```
pipeline ──HTTP──► bridge_server.py (127.0.0.1:8787) ◄──polling── karta Chrome
   (src/bet/sofa/bridge_transport.py)                     (userscripts/sofascore-bridge.user.js)
```

- Uruchomienie: `.venv/bin/python scripts/sofa/ensure_bridge.py` (serwer
  w tle + 5 okien `launch_bridge_browser.py`, potem `check_bridge`).
- Kontrola: `.venv/bin/python scripts/sofa/check_bridge.py` — **`ok: true` to
  za mało.** Martwa karta nadal raportuje `ok`. Liczy się **wiek ostatniego
  pobrania** (`last_pull_age_s`).
- Okna: otwieraj je **`scripts/sofa/launch_bridge_browser.py`** (domyślnie 5).
  Karty **nie muszą być widoczne** — dawna reguła „trzy nienachodzące się okna
  na wierzchu" była obejściem błędu, nie wymogiem. Chrome klamruje `setTimeout`
  w ukrytej karcie do ≥1000 ms, a `pace()` w userscripcie właśnie na nim czeka,
  więc karta w tle chodziła ~1 req/s zamiast 2,86. Flagi startowe to usuwają:
  p90 obiegu spadł z 9 436 ms do 224 ms przy oknach **zminimalizowanych**.
  Chrome musi być przedtem całkiem zamknięty — to flagi tworzenia procesu.
- Tempo: `SOFA_TARGET_RPS` domyślnie **20**, `SOFA_MAX_CONCURRENCY` **5**.
  `SOFA_MAX_CONCURRENCY` **równa się liczbie okien** i nigdy nie schodzi
  poniżej: pomiar 2026-09-22 na pięciu oknach dał 3 → 0,15 req/s (p50
  20 138 ms), 5 → **11,67 req/s** (p50 354 ms), 8 → 11,72 (668 ms), 12 → 11,66
  (1010 ms). Powyżej liczby okien rośnie wyłącznie kolejka; poniżej most
  zapadł się 78-krotnie, bo bezczynne karty wracały do ówczesnego 20 s
  `/pull` (od 2026-09-23 jest to 1 s, a od 2026-09-29 `/pull` odpowiada w
  50 ms, gdy jakieś zadanie jest w karcie — pojedyncze żądanie zeszło z ~2 s
  do ~145 ms).
  Bucket musi stać **powyżej** pojemności kart (5 × 2,86 = 14,3 req/s).
  Wcześniejsze „plateau 3,9 req/s" było artefaktem przyrządu: skrypt rampował
  tylko `target_rps`, `max_concurrency` trzymał na 3, i mierzył jako latencję
  czas obejmujący własny token bucket. Oba błędy naprawione. Seria z 2026-09-17 (szczyt 550 req/s) to był **jeden** klient
  `curl_cffi` ze 100 workerami, bez przeglądarki — most takiego kształtu nie
  produkuje. **`MIN_INTERVAL_MS` nigdy nie obniżaj**: to tempo pojedynczego
  połączenia. Przepustowość bierze się z liczby kart.
- Bezpiecznik: 3 porażki pod rząd otwierają obwód (`breaker_threshold`),
  cooldown 30 s rosnąco do 300 s. `record_success` zeruje licznik — dlatego
  przebieg bez zakłóceń **nie testuje** bezpiecznika i nie wolno raportować,
  że „działa".

Bez mostu da się uruchomić wyłącznie **BOARD**, **OFFER** i etapy offline
(SHEET, COUPON, CONFIDENCE, PDF). RESOLVE, SAMPLES i SETTLE bez niego stoją.

---

## 3. BOARD — dzień z tablicy Superbetu

`src/bet/sofa/board.py`, `scripts/sofa/run_board.py --date <d>` →
**`01_board.json`**

To jest „discovery" tego pipeline'u: pytamy **bukmachera**, nie dostawcę
statystyk, co jest dziś do postawienia. Jedno zapytanie HTTP, poniżej sekundy,
bez mostu i bez Sofascore.

Filtry, w kolejności:
1. sporty spoza `SPORT_IDS = {"football": 5, "tennis": 2}` (`src/bet/sofa/superbet.py`);
2. deble tenisowe (nazwa zawiera separator pary);
3. kickoff poza dobą UTC dnia;
4. turnieje z `config/sofa_board_exclusions.json` (decyzja operatora, za co nie płacimy).

Pole po polu (`BoardFixture`): `superbet_event_id` (str), `sport`,
`match_name`, `side_a`, `side_b`, `kickoff_utc`, `tournament_id`, `category_id`.

**Pułapka kalendarzowa.** Rozmiar tablicy to kalendarz, nie awaria:
2026-09-20 (niedziela) — 1040 meczów piłki, 2026-09-21 (poniedziałek) — 102.
Zanim zgłosisz „tablica padła", sprawdź surową odpowiedź Superbetu.

---

## 4. RESOLVE — tożsamość meczu

`src/bet/sofa/resolve.py`, `scripts/sofa/run_resolve.py --date <d>` →
**`02_fixtures.json`**. **Most**, ~8 zapytań na mecz.

Dopina `sofascore_event_id` do meczu z tablicy: szuka encji (drużyna/zawodnik)
po nazwie, pobiera jej listingi (`next`/`last`, `LISTING_KINDS_BY_SPORT`)
i szuka zdarzenia, które pasuje obiema stronami i czasem.

Bramki dopasowania:

| stała | wartość | rola |
|---|---|---|
| `NAME_MATCH_THRESHOLD` | 82.0 | minimalny wynik podobieństwa nazwy |
| `NAME_EXACT_THRESHOLD` | 99.0 | próg „to na pewno ta sama nazwa" |
| `ORIENTATION_MARGIN` | 20.0 | o ile lepsze musi być dopasowanie odwrócone, by uznać zamianę stron |
| `MATCH_WINDOW_S` | per sport, domyślnie 24 h | dopuszczalny rozjazd czasu |
| `MATCH_LOGIC_VERSION` | 6 | stempluje **negatywny cache**; zmiana logiki unieważnia zapamiętane pudła (4: aliasy krajów, 5: wyszukiwanie bez „(w)”/„(r)”, 6 od 2026-10-01: końcowe „Reserve(s)” Sofascore składa się do „(r)” — „River Plate Reserve” wobec „CA River Plate (R)” dawało 75,9 przy progu 82) |

**Przeciwnik nie może stać po stronie szukanej drużyny** (piłka, poprawka
2026-11-21, `SofaResolver._searched_side`): gdy nazwa szukanej drużyny z
tablicy przekracza próg na jednej stronie zdarzenia, przeciwnik jest
porównywany tylko z drugą stroną - chyba że zegary Sofascore i Superbetu
zgadzają się co do 15 min (`SHADOW_EXACT_KICKOFF_S`; derby jednego miasta:
LAFC - LA Galaxy, Riga FC - RFS). Dotąd „CD Tenerife C·Real Union Tenerife”
(16:00Z) przypiął się do CD Tenerife - Mallorca (20:00Z): przeciwnik dał 84,2
na samym CD Tenerife, a OFFER zlał dwa wydarzenia Superbetu w sofa:16418334.
Powtórka na 21 742 parach piłki 10-10..11-21 zmieniła tylko ten jeden mecz.
Bramka tylko zaostrza, więc negatywny cache zostaje ważny.

`MATCH_LOGIC_VERSION` to nie kosmetyka. Negatywny cache pamięta „szukaliśmy
i nie ma", co jest faktem o świecie tylko wtedy, gdy szukanie było poprawne.
2026-09-18 błędna bramka płci uczyniła 175 tenisistek nierozwiązywalnymi,
zapisała je jako pudła, a po naprawie RESOLVE wyprodukował **bajt w bajt
identyczny artefakt**, bo już nie zapytał.

Od 2026-10-01 **nazwa zweryfikowana** (`status = verified` w cache encji) jest
sprawdzana mimo świeżego wpisu w tabeli pudeł i nigdy nie dostaje pudła
zapisanego: jej „brak” znaczył „ten jeden mecz nie jest jeszcze w jej
listingu”, a nie „tej drużyny nie da się znaleźć”. Wcześniej pudło sprawdzane
jako pierwsze blokowało pytanie o znane id na siedem dni — 2026-10-01 ok. 26
nierozpoczętych meczów tenisowych (Tien–Hurkacz), w piłce Croatia U19 i Jerash.

**Rezerwy i młodzież — drugie wyszukanie** (`epochs.SQUAD_SEARCH_RETRY_FROM_UTC`,
od 2026-10-21 09:20Z — przesunięte przez operatora z 10-22 00:00Z, 10-21 mieszany;
SHADOW_SETTLE od razu). `search_query` usuwa nasz znacznik
„(r)”, więc „Atlas U21” szło do Sofascore jako „atlas”: kandydatami zostawała
pierwsza drużyna (Atlas FC), a „Atlas FC U21” (1111909) nie było w wynikach
wcale. Teraz strona poniżej seniorów, której wyszukanie bez znacznika nic nie
dopasowało i nie dało ani jednego kandydata jej poziomu, jest szukana drugi raz
nazwą Superbetu (`squad_retry_queries`: bez nawiasowych znaczników Superbetu;
nazwa oznaczona tylko „(R)” dostaje „ Reserve”, pisownię Sofascore), a z wyników
próbowani są wyłącznie kandydaci jej poziomu (`squad_level_candidate`) —
pierwsza drużyna nigdy. Bramki przeciwnika, czasu i orientacji bez zmian. Pudło
zapisane przed przełącznikiem takiej nazwy nie blokuje. Pomiar 2026-10-21
(`measure_squad_search.py`): 168 stron z 138 zgubionych pozycji 10-07..10-21 —
zwykłe wyszukanie miało kandydata właściwego poziomu dla 71, drugie dla 25
kolejnych; powtórka RESOLVE na kopii bazy: +6 meczów, wszystkie poprawne,
0 zmienionych, 0 utraconych. Nie dotyczy nazw tłumaczonych (Ethiopian Coffee =
Ethiopia Bunna; tu aliasy) ani stron „U19”, dla których Sofascore nie zwraca
drużyny U19 (osobny problem). Raport:
`docs/sofa/history/RAPORT_RESOLVE_REZERWY_2026-10-21.md`.

**Pudło liczy się tylko w swoim dniu** (`epochs.ENTITY_MISS_PER_DAY_FROM_UTC`,
od 2026-10-21 09:20Z, 10-21 mieszany). Nazwa, której RESOLVE nie znalazł, nie
była szukana przez 7 dni; teraz pudło blokuje tylko w dniu (UTC) startu meczu,
a późne przejście RESOLVE pyta ponownie o pudło starsze niż 30 min. Pomiar
2026-10-21: 11 ze 127 zgubionych meczów piłki 10-13..10-20 (żadna strona
nieznana) to nazwy zablokowane starszym pudłem, choć Sofascore miał mecz; oba
mecze ITF z dowodów późnego przejścia (pudła z 10-20) też. Raport:
`docs/sofa/history/RAPORT_RESOLVE_PUDLA_2026-10-21.md`.

**Kotwica wyszukana — piłka** (`epochs.FOOTBALL_SEARCHED_ANCHOR_FROM_UTC`;
od 2026-10-21 10:00Z, 10-21 mieszany). Kotwica dnia K8 działa tylko dla strony
zweryfikowanej; para, której żadna strona nie jest zweryfikowana, przepadała,
gdy jedyny mecz wyszukanej drużyny stał dokładnie o godzinie Superbetu, ale
nazwa przeciwnika dawała < 82 (Bunyodkor – Sogdiyona Jizzax jako FC Bunyodkor –
FC Sogdiana Jizzakh, 74; 28 pozycji 10-13..10-20). Teraz, gdy zwykłe dopasowanie
nic nie dało: kandydat z wyszukania, którego własna nazwa to nazwa strony
(`part_score` ≥ 90, ten sam poziom drużyny i to samo nieoznaczone „2 / C”), ma
**jedyny** mecz w ±60 min od startu Superbetu (dwa mecze dwóch kandydatów =
odmowa), w kolejności Superbetu (F25), płci tablicy, nie przełożony, a druga
strona meczu ma poziom przeciwnika (`resolve.searched_anchor_event`). Przeciwnik
musi się zgodzić słabo (`resolve.searched_anchor_agreement`): jego własne
wyszukanie trafia w drugą stronę meczu (`MUTUAL`), albo `part_score` ≥ 65
(`NAME`), albo wspólne słowo wyróżniające przy zegarach zgodnych do 15 min
(`SHARED_WORD`) — i **weto**: jeśli jego wyszukanie (albo zweryfikowana encja)
mocno nazywa INNĄ drużynę niż ta w meczu, mecz jest odrzucany (Sutton Coldfield
Town wobec Sutton United – WBA U21, Imigresen FC wobec Kelantan Red Warrior –
Star City FC). Kosztuje jedno wyszukanie przeciwnika, tylko gdy mecz już
zakotwiczono. Mecz dostaje `identity: FUZZY` i `match_rule:
"SEARCHED_ANCHOR:<MUTUAL|NAME|SHARED_WORD>"`; nazwa nie trafia do cache jako
zweryfikowana; pudło zapisane przed przełącznikiem nie blokuje nazwy. Pomiar
(`measure_searched_anchor.py`) na 6 534 zmostkowanych meczach 10-05..10-20, każda
strona po kolei jako wyszukana: z prawdziwym przeciwnikiem 0 błędnych wyborów;
z przeciwnikiem podmienionym na inną drużynę tego samego turnieju i dnia
przyjęte 16 z 29 109 (sobowtóry nazw: Olympique Marsylia za Olympique Lyon);
na 28 pozycjach F1 rozpoznane 20, cztery „inny przeciwnik” odrzucone. Raport:
`docs/sofa/history/RAPORT_RESOLVE_KOTWICA_WYSZUKANA_2026-10-21.md`.

**Jedna drużyna, dwie nazwy poziomu — piłka**
(`epochs.FOOTBALL_SQUAD_LEVEL_ALIAS_FROM_UTC`; od 2026-10-21 10:30Z, 10-21
mieszany). Superbet i Sofascore piszą poziom drużyny młodzieżowej / rezerw
inaczej i bramka poziomu odrzucała parę: włoska Primavera 2 to u Superbetu
„Cosenza U19 – Frosinone U19”, u Sofascore „Cosenza U20 – Frosinone U20”;
„CD Fas (R)” to „CD FAS U20”, „Kenkre FC II” to „Kenkre U19”, a MLS Next Pro
„Houston Dynamo II” to „Houston Dynamo 2” (końcowe „2” nie jest dla
`normalize_name` znacznikiem rezerw; 23 pozycje 10-13..10-20, klasa F2). Po
włączeniu, jako **ostatnia** próba — po zwykłym dopasowaniu i kotwicy
wyszukanej, więc nie zmienia żadnego meczu, który one mostkują: listingi
kandydatów plus do 3 wyników wyszukania o poziomie-aliasie
(`squad_alias_candidate`) są czytane w poszukiwaniu **jedynego** meczu w ±60 min
od startu Superbetu, którego obie strony to strony tablicy po nazwie bez słów
poziomu (`level_free_name`; strona wyszukana `part_score` ≥ 90, przeciwnik > 82)
i po **jednym, wspólnym dla pary** przesunięciu poziomu (`squad_level_shift`:
ten sam poziom niesenioralny, roczniki o rok (U19↔U20), rezerwy ↔ U19..U23,
końcowe „2” Sofascore = rezerwy — tylko tutaj, klucze cache i `team_levels` bez
zmian; **nigdy** seniorzy ↔ rezerwy / młodzież; obie strony niesenioralne muszą
przesunąć się tak samo, strona senioralna musi zostać senioralna), w kolejności
Superbetu (F25), płci tablicy, nie przełożony; dwa takie mecze = odmowa. **Weto**:
drużyna, którą nazywa własne wyszukanie przeciwnika (lub jego zweryfikowana
encja), gra w tym czasie INNY mecz (`squad_alias_veto`; jedno wyszukanie i do 3
listingów, tylko gdy mecz już znaleziono). Mecz dostaje `identity: FUZZY` i
`match_rule: "SQUAD_LEVEL_ALIAS:<poziom Superbetu>-><poziom Sofascore>"`; nazwa
nie trafia do cache jako zweryfikowana; pudło sprzed przełącznika nie blokuje.
Pomiar (`measure_squad_level_alias.py`) na 6 534 zmostkowanych meczach
10-05..10-20: z prawdziwym przeciwnikiem 0 błędnych wyborów (bez zmian 1 698,
poziom tablicy przesunięty po obu stronach 3 429, jednostronnie 2 509 trafnych;
przesunięcie jednej z dwóch stron — 0 przyjętych); przeciwnik-wabik (inna strona
tego samego turnieju i dnia) przyjęty 10 razy na 9 022 (3 mecze: nazwa
przeciwnika zawarta w nazwie innego klubu — Zurich / Grasshopper Club Zürich),
zwykła bramka nazw na tych samych wabikach 20 na 2 848; z 23 pozycji F2
rozpoznane 18, odrzucone Pisa – Ascoli i Modena – Cremonese (poziom różny po
jednej stronie — zgodność pary), Mechelen B (Sofascore nazywa ją jak pierwszą
drużynę), Union SG B, Leuven B – KRC Harelbeke (przeciwnik 81,8). Raport:
`docs/sofa/history/RAPORT_RESOLVE_POZIOM_2026-10-21.md`.
Od 2026-10-21 11:30Z (`epochs.FOOTBALL_SQUAD_LEVEL_ALIAS_LOOSE_FROM_UTC`,
operator: „Włącz!”, 10-21 mieszany) zgodność pary jest zdjęta: każda z dwóch
stron niesenioralnych może przesunąć poziom osobno (Pisa U19 – Ascoli U19 jako
Pisa U19 – Ascoli U20); nadal nigdy seniorzy. Pomiar `--loose`: 0 błędnych
wyborów z prawdziwym przeciwnikiem, te same 10 wabików, F2 20 z 23.

**Krótka nazwa — piłka** (`epochs.FOOTBALL_SHORT_NAME_SEARCH_FROM_UTC`;
od 2026-10-21 11:00Z, 10-21 mieszany). Wyszukiwarka Sofascore nie zwraca nic
pasującego dla części pełnych nazw Superbetu, choć jedno słowo nazwy znajduje
drużynę („Calcio Avola 1949” → „avola”, „Menemenspor” → „menemen”, „Muang Loei
Utd” → „loei”). Gdy obie strony przepadły (zwykłe wyszukanie, ponowienie
rezerw, kotwica wyszukana), `bet.sofa.short_name_search` pyta o każdą stronę
jej dwoma najdłuższymi słowami (≥ 4 litery, bez słów ogólnych i cyfr; słowo
„…spor” także bez „spor”), do 5 pasujących wyników na zapytanie; wynik liczy
się tylko, gdy zawiera zapytanie jako całe słowo, ma płeć / poziom / nieoznaczone
„2 / C” strony, a zapytanie nie jest słowem drugiej strony. Mecz jest przyjęty
**tylko gdy obie strony w niego trafiają**: kandydaci strony A (zweryfikowana
encja, inaczej zwykłe wyszukanie + krótkie) mają gospodarza, kandydaci strony B
gościa (kolejność Superbetu, F25), ±60 min, płeć, poziomy, nie przełożony,
żadna nazwa nie jest sprzeczna (każda ma słowo ≥ 4 liter, którego druga nie ma:
Cheltenham / Swindon Town, Real / Atletico Madrid B), żaden kandydat o własnej
nazwie strony (`part_score` > 82) nie gra w tym oknie innego meczu (Dundee FC
obok Dundee United), to **jedyny** taki mecz i co najmniej jedna strona przyszła
z krótkiego zapytania. Nigdy z jednej strony. Mecz dostaje `identity: FUZZY` i
`match_rule: "SHORT_NAME:<BOTH|A|B>"`; nic nie trafia do cache jako
zweryfikowane; para bez wyniku to pudło na jej dzień. Pomiar
(`measure_short_name_search.py`) na 6 534 zmostkowanych meczach 10-05..10-20:
z prawdziwą parą 5 193 dobrze, 0 źle; po ukryciu prawdziwej drużyny jednej lub
obu stron 0 przyjętych; z przeciwnikiem podmienionym na inną drużynę tego
samego turnieju i dnia 17 z 17 504; na 22 pozycjach F3 (odtworzenie na kopii
bazy) 8 dobrze, 0 źle. Koszt: ~2,5 wyszukania na zgubioną parę, ~80 dziennie.
Raport: `docs/sofa/history/RAPORT_RESOLVE_KROTKA_NAZWA_2026-10-21.md`.

Wynik na mecz: `identity: CONFIRMED | FUZZY` albo luka
(`NO_ENTITY_FOUND`, `AMBIGUOUS_ENTITY`, `NO_MATCHING_EVENT`).
**Zdrowy wskaźnik dopasowania: 72–90%.**

`Fixture` niesie m.in.: `home_name`/`away_name` i `home_entity_id`/`away_entity_id`,
`competition_name`/`competition_id`/`season_id`, `round_number`/`round_name`,
`cup_round_type`, `previous_leg_event_id`, `venue_name`, `referee`
(`RefereeRecord` — wypełniony na ~9% meczów, bo sędziego ogłasza się późno),
`ground_type` i `default_period_count` (tenis: nawierzchnia i format),
oraz **oba zegary**: `kickoff_utc` (Sofascore), `superbet_kickoff_utc`
i `kickoff_disagreement_h`.

**Dwa zegary to nie nadmiarowość.** W ITF Superbet podaje nominalne „nie
wcześniej niż", a Sofascore lokalny czas turnieju; rozjazd sięga **11 h**
i biegnie w złą stronę — *mecz zakończony wygląda na nadchodzący*. COUPON
bierze **wcześniejszy** z dwóch.

Mecz wystawiony na tablicy dwa razy: zegar Superbetu bierze się z pierwszego
listingu, **chyba że** ten pokazuje dokładnie 00:00:00Z, a drugi realny czas
(`resolve.merged_superbet_kickoff`). Superbet wystawia część meczów ITF na
00:00Z, zanim zna godzinę; 2026-10-01 trzy takie mecze miały w drugim
listingu 11:08Z, a bramka „wcześniejszy zegar” uznała je za rozpoczęte
i zdjęła wszystkie 168 wycenionych szczebli. Prawdziwa północ istnieje
(piłka południowoamerykańska), więc 00:00Z to zaślepka tylko obok innego
listingu tego samego meczu.

### 4.1 Późny RESOLVE (od 2026-10-21 08:48Z, `epochs.LATE_RESOLVE_FROM_UTC`)

RESOLVE biegnie raz, rano. Mecz ITF, który Sofascore założy po tym
przebiegu (albo mecz piłkarski wystawiony później), nie dostawał fixture'a
i żadna jego noga nie mogła się wydrukować. Pomiar 2026-10-21: 65 wpisów
tenisowych z 10-07..10-20 nigdy nie zmostkowanych, choć mecz później był w
listingu znanego zawodnika; 39 z nich ma id Sofascore większe od każdego id
zmostkowanego tego dnia (mecz założony po porannym RESOLVE; piłka: 4).

`scripts/sofa/run_late_resolve.py --date <d>` (logika: `bet.sofa.late_resolve`):

1. kandydaci: wpisy `01_board.json`, których `superbet_event_id` nie ma w
   żadnym fixture, ze startem tablicy > 20 min od teraz; zaślepka 00:00Z
   jest pomijana (liczona);
2. ten sam `_resolve_one` co RESOLVE, z listingami czytanymi świeżo
   (`LATE_LISTING_TTL_MIN` 30 min zamiast 6 h listingu / 12 h 404 — poranna
   kopia to właśnie ta, w której meczu nie było); **miss encji zostaje
   bez zmian**: zweryfikowana nazwa go ignoruje, niezweryfikowana go
   honoruje, nic nie jest kasowane; otwarty bezpiecznik kończy przebieg;
3. zdarzenie Sofascore, które dzień już ma, zostaje nietknięte (nawet drugi
   superbet id nie jest dopisywany); nowe trafia do `02_fixtures.json`
   (dopisane na koniec) tylko, gdy każdy jego zegar jest > 20 min przed nami;
4. `run_offer.py` / `run_samples.py` / `run_sheet.py --event-ids <nowe id>`:
   każdy etap liczy tylko te mecze i dokleja je do 04 / 03 / 05
   (`late_resolve.merge_by_event`); wiersze pozostałych meczów zostają takie,
   jakie były (SHEET nadal czyta kontekst dnia — obserwacje lig, ratingi —
   ze wszystkich meczów, ale wycenia tylko nowe);
5. `late_resolve.json`: każdy przebieg (co zapytano, co dodano, kody etapów)
   i każde dodane zdarzenie z czasem SHEET; przebieg przerwany w połowie
   (etap z kodem 2, błąd dostawcy w SAMPLES) zostawia zdarzenia „w toku" i
   następny je dokończa.

Uruchamia go `rebuild_day.py` (krok 0 planu, po `ensure_bridge`), tylko gdy
przełącznik jest włączony i istnieje niezmostkowany wpis, który jeszcze się
nie zaczął (albo zdarzenie w toku). Krok jest miękki: jego porażka robi z
przebudowy PARTIAL, nie zatrzymuje jej. Nowe nogi przechodzą wszystkie
bramki jak każde inne; nogi wydrukowane wcześniej zostają zablokowane.
Nowe nogi meczów zbioru do przeczytania (20 meczów wg wartości, do 10-26: 30;
od 2026-11-25 zbiór stały, `read_set_members`: członek zostaje do startu, nowy
mecz wchodzi tylko > 30 min przed startem) trzeba przeczytać
(`read_set.py --unread`, audyt C3) - od 2026-11-02 tylko, gdy operator prosi o
odczyty (odczyty na życzenie, niżej przy zbiorze do przeczytania).

---

## 5. OFFER — co w ogóle ma cenę

`src/bet/sofa/offer.py`, `scripts/sofa/run_offer.py --date <d>` →
**`04_offer.json`**. Superbet, publiczne, bez limitu, bez mostu.

Biegnie **dwa razy w jednym dniu i to jest projekt, nie pomyłka**:

1. **przed SAMPLES** — żeby nie płacić mostem za metrykę, której nikt nie
   wycenia (A5). SAMPLES czyta ten artefakt (`metrics_from_offer`) i tylko dla
   nieobjętych nim meczów pyta Superbet na żywo;
2. **po SAMPLES, tuż przed COUPON** — żeby próg mierzył się wobec **świeżej**
   ceny. Kolejność siedzi w `DEFAULT_SEQUENCE`, a nie w głowie osoby
   uruchamiającej etapy, bo tak właśnie poranna cena trafia na wieczorny kupon.

Na mecz (`FixtureOffer`): `status: PRICED | NO_PRICE`, `rungs` (`PricedRung`:
`market`, `subject`, `line`, `over_odds`, `under_odds`, **`fetched_at_utc`**),
`unmapped_markets`, `price_collisions`.

`fetched_at_utc` jest per szczebel i to on decyduje później o `STALE_PRICE`
(limit **45 min**, `SofaConfig.price_max_age_min`).

**Błąd jednego listingu Superbetu to luka, nie `FAILED`** (od 2026-10-01).
Wcześniej jeden wyjątek (usunięte zdarzenie odpowiada 404) wychodził z
`fetch_offers` i wywracał cały OFFER, a z nim łańcuch. Teraz błąd trafia do
`OfferFetcher.errors`, podsumowanie etapu liczy go w `fetch_errors` (pierwsze
20 na stderr jako `OFFER_FETCH_ERROR`), a werdykt jest `PARTIAL`. Mecz,
którego **każdy** listing zawiódł, nie dostaje wpisu wcale — nie pustego —
żeby odświeżenie z filtrem nie nadpisało cen, które poprzedni plik wciąż ma.

**`unmapped_markets` to znany stan, nie usterka.** W `04_offer.json`
z 2026-09-21: **20 851** nieodwzorowanych nazw rynków wobec **4161**
wycenionych szczebli na 255 meczach (169 `PRICED`, 86 `NO_PRICE`). Liczba
zmienia się z każdym odświeżeniem oferty — rano tego samego dnia było ich
21 290 — więc cytuj ją z artefaktu, nie z pamięci. Rząd wielkości jest stały:
do naszych metryk mapuje się około **jednej dziesiątej** ekranu Superbetu
(`src/bet/sofa/market_mapper.py`). Wszystko, czego nie znamy, jest zapisane
z nazwą — po to, żeby dało się zmierzyć, co tracimy.

**Kursy nieodwzorowanych rynków są zapisywane** (od 2026-10-14,
`bet.sofa.unmapped_prices`): każdy przebieg OFFER dopisuje każdy kurs, który
trafił do `unmapped_markets`, do `runs/sofa/<d>/unmapped_prices/<ts>.jsonl.gz`
(nowy plik na przebieg, nic nie jest nadpisywane; tylko przed meczem). To
zapis, nie wejście: żaden etap tego nie czyta i nic się od tego nie drukuje.
Powód: rynek, który później zaczniemy modelować (np. strzały zawodnika spoza
pola karnego z `/shotmap`), musi mieć historię cen Superbetu, inaczej jego
dowody z linii (przesunięcie, pasma ceny) startują od zera w dniu włączenia.
Błąd zapisu nie zatrzymuje OFFER (`OFFER_UNMAPPED_PRICES_NOT_WRITTEN`).

**To samo dla sportów mierzonych** (od 2026-11-05, luka 5 z
`docs/sofa/evidence/pokrycie_sportow_2026-11-05.md`): SHADOW (hokej, kosz,
siatkówka) i migawka CS2 zapisują każdy kurs rynku, którego nie czytają
(`shadow.reads_market` / `cs2.reads_market` - te same przełączniki co parser),
do `runs/sofa/<dzień meczu>/unmapped_prices/<sport>_<ts>.jsonl.gz`: jeden plik
na migawkę i sport, z ładunku już pobranego (zero dodatkowych zapytań). Pola
jak w piłce plus `sport` i `marketId`; `sofascore_event_id` jest `null`
(identyfikator przypina dopiero SPORT_IDENTITY - łączyć po
`superbet_event_id`). `unmapped_prices.read(run_dir)` czyta wyłącznie pliki
OFFER, `read(run_dir, sport)` pliki danego sportu. Też tylko zapis: czytają go
wyłącznie skrypty `measure_*` (strażnik
`tests/sofa/test_unmapped_prices_sports.py`); błąd zapisu nie zatrzymuje
migawki (`SHADOW_UNMAPPED_PRICES_NOT_WRITTEN` / `CS2_UNMAPPED_PRICES_NOT_WRITTEN`).
Pętle `shadow_daily.py` / `cs2_daily.py` uruchamiają każdy krok świeżym kodem,
więc zapis zaczyna się od ich najbliższej migawki.

**Rodziny MAPPABLE za przełącznikiem `MAPPABLE_FAMILIES_FROM_UTC`**
(`bet.sofa.epochs`, plan nocy 2026-10-12 C1; **włączony od 2026-10-14
00:00Z** decyzją operatora z 2026-10-13 – E2E na próbkach 10-13 czyste on/off,
część z mostem niesprawdzona, Sofascore 403:
`docs/sofa/evidence/mappable_e2e_2026-10-14.md`). Włączony, OFFER czyta dodatkowo
(`market_mapper.classify_mappable_family`, zawsze po wszystkich dotychczasowych
klasyfikatorach): „<drużyna> strzeli gola” i połowy (`goals_for` /
`goals_1h_for` / `goals_2h_for` 0,5; tak = OVER, nie = UNDER; podmiot musi być
stroną listingu – zawodnik ma ten sam kształt nazwy), „Zostanie rozegrany N.
set” (`sets_total` N − 0,5, bez zgadywania best-of), „N.połowa - obie drużyny
strzelą” (`both_over_goals_1h` / `_2h`), „[N. połowa -] każda z drużyn powyżej
X obronionych strzałów przez bramkarza” (`both_over_saves` / `_1h`), „N.
połowa - rzuty rożne - handicap” (`handicap_corners_1h` / `_2h`), „N. set -
handicap gemy” (`handicap_games_won_set1` / `_set2`). Odpowiedź tak/nie na
szczebel, który drabina już kwotuje (`market_mapper.is_ladder_answer`), **nie
dodaje drugiego szczebla**: zostaje szczebel drabiny, odpowiedź wypełnia tylko
szczebel, którego drabina nie ma (2026-10-12: 19 z 546 piłkarskich i 1 z 48
tenisowych), a strony dwóch rynków nigdy się nie mieszają. Przy `None` wyjście
OFFER jest bajt w bajt jak przed zmianą (`tests/sofa/test_mappable_families.py`,
golden `tests/sofa/golden/offer_mappable_off.json`). Nowe rynki pochodne nie
mają krzywej – `NO_LINE_EVIDENCE` do 50 rozliczonych linii; szczeble
`goals_*_for` 0,5 i `sets_total` czytają istniejące krzywe, więc mogą drukować.

**Warianty statystyk piłkarskich za przełącznikiem
`FOOTBALL_STAT_VARIANTS_FROM_UTC`** (`bet.sofa.epochs`, noc 2026-10-20/21;
**wyłączony** – datę ustala sesja główna; dowody:
`docs/sofa/evidence/football_stat_variants_2026-10-21.md`). Włączony, OFFER
(tylko mecz piłkarski, po wszystkich innych klasyfikatorach,
`market_mapper.classify_stat_variant`) czyta „Każda drużyna powyżej X rzutów z
autu” (`both_over_throw_ins`), „Każda drużyna powyżej X wybić od bramki”
(`both_over_goal_kicks`), „Każda z drużyn powyżej X odbiorów”
(`both_over_tackles`; obie pisownie „Każda drużyna” / „Każda z drużyn” dla
tych trzech), „Strzały - Handicap” (`handicap_shots`) i „1. / 2. połowa -
liczba strzałów - handicap” (`handicap_shots_1h` / `_2h`; linia z nawiasu
wyboru, klub musi być stroną listingu). SAMPLES dociąga próbki stron
(`throw_ins_for`, `goal_kicks_for`, `tackles_for`, `shots_for`,
`shots_1h_for`, `shots_2h_for`), SHEET wycenia je istniejącym łącznym
rozkładem stron (`bet.sofa.derived`, jak każdy `both_over_` / `handicap_`),
SETTLE rozlicza ścieżką pochodną (minimum stron / przewaga strony, statystyki
z czasu regulaminowego; handicap całkowity trafiony w linię = zwrot, „PUSH”).
Brak krzywej: CONFIDENCE czyta własne linie Superbetu, `NO_LINE_EVIDENCE` do
50 rozliczonych linii. Nogi niosą nazwy Superbetu (`bet.sofa.superbet_names`).
Przy `None` OFFER, SAMPLES, SHEET, CONFIDENCE bajt w bajt jak przed zmianą
(`tests/sofa/test_football_stat_variants.py`). Zmierzone i odrzucone (nigdy
>= 0,70 albo kopia czytanego szczebla): parzystość rzutów rożnych (mecz,
1. połowa), przedziały rzutów rożnych (mecz, 1. połowa, drużyna) i dokładna
liczba kartek (`scripts/sofa/measure_stat_variant_distributions.py`).

**Krzywe historii łącznych rynków piłkarskich z surowych próbek** (2026-10-21,
`scripts/sofa/fit_joint_curves.py`, dowody:
`docs/sofa/evidence/joint_curves_2026-10-21.md`). `both_over_` / `handicap_` /
`most_` baz spoza `DERIVED_MARGINAL_CENTRES_METRICS` (gole i rzuty rożne
połów, obrony, faule, strzały, spalone, auty, wybicia, odbiory...) SHEET
wycenia z surowych próbek stron i do dziś nie miały krzywej (czytała je
wyłącznie ewidencja linii). Skrypt odtwarza replay `calibrate_from_cache`
tylko dla tych wierszy (ta sama próbka `recent_for`, `football_joint_rows` bez
środków brzegowych, korelacja stron z `config/sofa_side_correlations.json`)
i stawia krzywe **per linia** (`by_market_direction_line`, klucz bramki
`<rynek>|<KIER>@<linia>`): krzywa wspólna linii ukrywała linie różniące się o
5-10 pp, więc noga mężczyzn czyta wyłącznie krzywą swojej linii, a krzywej
wspólnej się nie instaluje. Nogi kobiet: krzywe klasy `women` (bramka na
meczach kobiet, bez wycinka linii z n >= 300 zawyżającego o > 2 pp); także dla
łącznych rynków goli / rożnych / kartek / celnych z zainstalowanego replayu
(`--stored-rows`). Bramka jednostronna `new_market_gate`; instalacja grupą
`joint_curves` (`install_new_market_curves.py`, także sekcja per linia; refit
przenosi klucze `@linia`, `fit_meta.carry_separately_fitted_curves`). Krzywe
działają dopiero z `DERIVED_CURVES_FROM_UTC`, a noga łączna wciąż odpada na
`THIN_SAMPLE_FOR_BUILDER` (próbka czytana pod rynkiem łącznym jest pusta).

**Zwycięzca meczu w tenisie za przełącznikiem `TENNIS_MATCH_WINNER_FROM_UTC`**
(`bet.sofa.epochs`, audyt 2026-10-13 D2; **włączony od 2026-10-14 00:00Z**,
decyzja operatora; umiejętność -0,1263 [-0,1303; -0,1228] log-loss wobec bazy
klasy; próg kalibracji krzywej niespełniony, ale wyłącznie po stronie
ostrożnej: >= 0,70 pewność 0,802 vs realizacja 0,828 na holdoucie; krzywa
`match_won_for` od 2026-10-16 przenoszona przez sam `fit_confidence`,
`fit_meta.carry_separately_fitted_curves` – wcześniej wklejana ręcznie). Włączony,
OFFER czyta „Zwycięzca” (wybory „1” / „2”, tylko mecz tenisowy) jako jeden
dwustronny szczebel `match_won_for`: podmiot = pierwsze nazwisko `matchName`
Superbetu, linia 0,5, OVER = on wygrywa (kurs „1”), UNDER = wygrywa drugi
(kurs „2”) – marża drabiny działa jak wszędzie (`bet.sofa.tennis_winner`).
SAMPLES nie buduje próbki; SHEET liczy p z ratingu as-of
(`MatchForecast.p_side_wins`, bez ceny; brak prognozy = `NOT_RATED`), wiersz
ma `sample_size` 0 i `bar_reason` `rating_only`. CONFIDENCE czyta wyłącznie
krzywą `match_won_for` (kobiety: `by_class.tennis_women`; dziura lub zakres
ponad krzywą = odmowa, nigdy pula – `confidence.OWN_CURVE_ONLY`), potem line
evidence jak każdy klucz; bramki próbki (`LINE_BEYOND_SAMPLE`, `MODE_LOSES`,
rozmiar, wiek) go nie dotyczą, a noga nie wchodzi do builderów. SETTLE:
`winnerCode` z listingu; krecz / walkower to zwrot (`settle.REFUND_REASONS`).
Krzywą dopasowuje `scripts/sofa/fit_tennis_winner_curve.py` (replay ratingu,
plik staged poza `config/`); pomiar i próg:
`docs/sofa/evidence/tennis_match_winner_2026-10-13.md`. Przy `None` OFFER jest
bajt w bajt jak przed zmianą (`tests/sofa/test_audit_2026_10_13_d2.py`).

**Podwójna szansa w piłce za przełącznikiem `FOOTBALL_RESULT_MARKETS_FROM_UTC`**
(`bet.sofa.epochs`, audyt D1, znacznik `result_markets_v1`; **włączony od
2026-10-14 14:20Z**, operator „WŁĄCZ OD TERAZ” – w dzień już zbudowany, 10-14
mieszany; 1X2 i DNB osobnym przełącznikiem, niżej). Włączony, OFFER czyta pełnomeczową
„Podwójna szansa” (wybory „1X” / „X2” / „12”; nie połowy, nie kombinacje
„Podwójna szansa & …”) jako rynek `double_chance`: wybór w `subject`, linia
0,5, kurs DC = OVER, a kurs wyniku z „Mecz”, który ten wybór wyklucza
(`2` / `1` / `X`), = UNDER – marża drabiny działa jak wszędzie. Bez „Mecz”
szczebel jest jednostronny (nie drukuje się bez krzywej), sam „Mecz” bez DC
nie tworzy szczebla. SAMPLES nie buduje próbki; SHEET liczy p wyboru z
niezależnych NB goli obu stron na **czystym ratingu**
(`FootballForecast.centre("goals_for", side)`, `football_result.result_probs`),
r = 7,586 z `config/sofa_football_result.json` (zmierzone, nie z fitu – notka
`UNFITTED_CONSTANTS: FOOTBALL_RESULT_NB_R`); tylko OVER (UNDER to pojedynczy
wynik 1X2, który progu nie spełnił), wiersz ma `result_rule`, `sample_size` 0,
`bar_reason` `rating_only`; brak środka ratingu = brak wiersza (`NOT_RATED`),
para `UNLINKED` dostaje `CROSS_LEAGUE_UNLINKED` jak każdy wiersz piłki.
Od 2026-10-15 00:17Z `double_chance|OVER` (i `women:double_chance|OVER`) ma
**zainstalowaną krzywą z historii** (`fit_double_chance_curve.py`, ten sam
estymator; przyjęta przez jednostronną bramkę holdoutu – patrz „Krzywe
nowych rynków” niżej); CONFIDENCE czyta tylko ją (nigdy pulę,
`confidence.OWN_CURVE_ONLY`), potem line evidence jak każdy klucz. Wybór
(1X / X2 / 12) nie jest w kluczu, więc jedna krzywa łączy trzy wybory
(`docs/sofa/evidence/new_market_curves_2026-10-15.md`). SETTLE rozlicza wybór po wyniku z 90 minut
(`metrics.double_chance_value`, `normaltime` po dogrywce i karnych, jak gole).
Plan i pomiar: `docs/sofa/evidence/football_result_phase_2026-10-13.md`.
Przy `None` OFFER i SHEET są bajt w bajt jak przed zmianą
(`tests/sofa/test_football_double_chance.py`).

**1X2 i zakład bez remisu za przełącznikiem `FOOTBALL_RESULT_1X2_DNB_FROM_UTC`**
(`bet.sofa.epochs`, `bet.sofa.football_1x2_dnb`; **włączony od 2026-10-15
00:00Z**). OFFER czyta dodatkowo „Mecz” 1 / 2 jako `result_1x2` i „Zakład bez
remisu” jako jeden szczebel `draw_no_bet` – OVER gospodarz, UNDER gość, remis
to zwrot (`DNB_DRAW_REFUND`); noga męska we wczesnej fazie sezonu czyta klasę
krzywej `season_early`. Klucze DNB (`draw_no_bet` OVER / UNDER, a także
`season_early:` i `women:` OVER) przeszły jednostronną bramkę holdoutu i mają
zainstalowane krzywe od 2026-10-15 00:17Z; każdy klucz 1X2 bramki nie
przeszedł – krzywej nie ma, `NO_LINE_EVIDENCE` do 50 rozliczonych linii / 15
meczów w kubełku. Pomiar: `docs/sofa/evidence/football_1x2_dnb_phase_2026-10-15.md`.

**Piłkarskie rynki „lub”, handicap i DC & gole za przełącznikiem
`FOOTBALL_SCORE_MARKETS_FROM_UTC`** (`bet.sofa.football_score_markets`;
**włączony od 2026-10-16 07:46Z** – operator przesunął go z 10-17 00:00Z do
zbudowanego dnia, 10-16 jest mieszany, grupa ledgera „10-16 mieszany”;
przebudowa od 07:46Z sama czyta OFFER ponownie, gdy `04_offer.json` nie ma
takiego rungu, i powtarza SHEET, gdy `05_sheet.json` nie ma takiego wiersza,
`rebuild_plan`). OFFER czyta: „Mecz lub liczba goli (L)”
i „<drużyna> / Remis lub powyżej / poniżej X goli w meczu” jako
`result_or_over` / `result_or_under` (podmiot 1 / X / 2, linia L), „Obie
drużyny strzelą gola lub powyżej L gola” jako `btts_or_over`, „… lub obie
drużyny strzelą gola” i „… lub którakolwiek drużyna zachowa czyste konto”
jako `result_or_btts` / `result_or_clean_sheet`, „Handicap” +1.5 / +2.5 /
+3.5 jako `result_handicap` (+0.5 to podwójna szansa – nieczytane) i
„Podwójna szansa & liczba goli” 12 & powyżej / 1X & poniżej jako
`dc_and_over` / `dc_and_under`. Ten sam zakład z dwóch rynków Superbetu –
niższa cena, bez kolizji. SHEET wycenia OVER z siatki NB podwójnej szansy
na czystych centrach ratingu (znacznik `score_market_rule`, faza sezonu
`result_phase`); SETTLE rozlicza zdarzenie na wyniku po 90 minutach przy
0,5 (nie przy linii goli). Krzywa jest **per wycinek** –
`<rynek>@<podmiot>@<linia>|OVER` (`confidence.curve_market`): jedna krzywa
na rynek ukrywała wycinki zawyżające o 3–9 pp; mecz męski we wczesnej fazie
sezonu czyta `season_early:`, kobiecy `women:`; wycinek bez krzywej nie
czyta żadnej puli. Kilka linii jednego meczu to jeden scenariusz, ale PDF
nie grupuje ich jako „ta sama zmienna” (zdarzenia dwuwymiarowe, jak DC).
Pomiar i E2E: `docs/sofa/evidence/football_score_markets_2026-10-16.md`.

**Tenisowe dopełnienie wyniku setów za przełącznikiem
`TENNIS_SET_COMPLEMENTS_FROM_UTC`** (jedzie na `TENNIS_SET_MARKETS`;
**włączony od 2026-10-16 07:46Z**, jak wyżej): `set_score_not`, podmiot „<gracz> 0:2”,
OVER = gracz wygra co najmniej seta – „<gracz> wygra seta” Tak, „Handicap
setowy” „<gracz> (1.5)”, „<gracz> liczba setów” powyżej 0,5 oraz „<rywal>
wygra bez straty seta” Nie (jeden rung, jedna noga); p = 1 − udział 0:2
wśród sąsiadów ratingu (tylko mecze do 3 setów), znacznik
`set_complement_rule`, krzywa własna (+ `tennis_women:`).

**Strzały zawodnika według miejsca i części ciała za przełącznikiem
`SHOT_DETAIL_MARKETS_FROM_UTC`** (`bet.sofa.epochs`, znacznik
`shot_detail_v1`; **włączony od 2026-10-14 14:20Z**, operator „WŁĄCZ OD
TERAZ”, 10-14 mieszany). Włączony,
OFFER czyta osiem rynków „Zawodnik - liczba (celnych) strzałów spoza pola
karnego / głową / lewą nogą / prawą nogą” (`shot_detail.MARKET_NAMES`) tak
samo jak pozostałe rynki zawodnika (`market_mapper.classify_player_market`,
ten sam odczyt zawodnika, linii i kierunku). SAMPLES pobiera do każdego meczu
próbki obok `/lineups` także `/shotmap` (`samples.fetch_shotmap`, cache
`sofa_event_extra`), a `players.squad_statistics(..., shotmap=...)` wpisuje
liczby tylko wtedy, gdy strzały zawodnika w shotmapie równają się jego
`totalShots` z `/lineups` – inaczej (brak shotmapy, niezgodność) to luka
`STAT_KEY_ABSENT`, nigdy zero; próbka zapisuje też pozycję zawodnika z
najnowszego meczu (`position`). SHEET liczy p z `shot_detail.forecast`
(ostatnie starty skurczone do średniej pozycji, Poisson) na pliku
`config/sofa_shot_detail.json` – **zainstalowany** (fit
`data/refit_shot_detail_2026-10-14/`; w `config_sha` wchodzi jako plik
opcjonalny, `sheet_config.SHEET_OPTIONAL_FILES`); bez pliku wiersza nie ma
(`NO_SHOT_DETAIL_FIT`); wiersz ma `shot_detail_rule`, `bar_reason`
`shot_detail`. Od 2026-10-15 00:17Z `player_left_foot_shots_for|OVER` i
`player_right_foot_shots_for|OVER` mają zainstalowaną krzywą z historii
(jednostronna bramka holdoutu); pozostałe sześć (spoza pola karnego, głową i
każdy celny) krzywej nie mają – CONFIDENCE czyta tylko własne linie
Superbetu klucza, `NO_LINE_EVIDENCE` do 50 rozliczonych linii / 15 meczów w
kubełku. SETTLE rozlicza z shotmapy meczu (starter bez strzału w shotmapie
z `totalShots` 0 to 0, niezgodność to luka). Pomiar:
`docs/sofa/evidence/shot_detail_2026-10-14.md`. Przy `None` OFFER, SAMPLES,
SHEET i SETTLE są bajt w bajt jak przed zmianą
(`tests/sofa/test_shot_detail_markets.py`).

**Rynki piłki z incydentów za przełącznikiem
`FOOTBALL_INCIDENT_MARKETS_FROM_UTC`** (`bet.sofa.epochs`, znacznik
`incident_markets_v1`; **włączony od 2026-10-14 14:50Z**, operator „1. 2.
tak”, 10-14 mieszany).
Włączony, OFFER czyta (tylko piłka) „1. gol” jako `first_goal` (wybór
drużyny z nazw listingu Superbetu: `subject` „1” / „2”, „nikt” = „nikt”,
linia 0,5, tylko OVER – szczebel jednostronny, bez krzywej się nie drukuje),
„Liczba czerwonych kartek” jako `red_cards_total` i „Liczba przyznanych
rzutów karnych” jako `penalties_total` (Poniżej / Powyżej X.5, dwustronne);
połowy, warianty drużyn, przedziały minut i „1. gol & …” zostają
nieczytane. SAMPLES nie buduje próbki. SHEET: `first_goal` z niezależnych NB
goli na **czystym ratingu** (jak podwójna szansa, r z
`config/sofa_football_result.json`): P(nikt) = P(0:0), P(strona pierwsza) =
(1 − P(nikt)) × jej udział w oczekiwanych golach; kartki i karne – as-of
częstość rozgrywek (mecze z pełnym zapisem incydentów, czyli z
substytucjami, sprzed dnia) ściągnięta do częstości płci z wagą 30 meczów
(`FOOTBALL_INCIDENT_BASE_M` w `UNFITTED_CONSTANTS`), tylko linie 0,5 i 1,5;
wczytanie częstości z `sofa_event_stats` to ~1 min SHEET (tylko przy
włączonym). Wiersz ma `incident_rule`, `sample_size` 0, `bar_reason`
`rating_only`; para `UNLINKED` dostaje przy `first_goal`
`CROSS_LEAGUE_UNLINKED`. Od 2026-10-15 00:17Z zainstalowane krzywe z
historii mają `first_goal|OVER` (drukuje się jako singiel jednostronny,
`confidence.one_sided_single`), `red_cards_total|UNDER` i
`penalties_total|UNDER`; OVER kartek i karnych krzywej nie ma –
`NO_LINE_EVIDENCE` do 50 rozliczonych linii / 15 meczów w kubełku. SETTLE
rozlicza z incydentów czasu regularnego (`football_incidents.incident_value`:
dogrywka i seria karnych się nie liczą; czerwona = `red` i `yellowRed`
zawodnika, bez sztabu i anulowanych; karny przyznany = gol z karnego +
`inGamePenalty`); zapis niepełny (bez substytucji) to brak oceny kartek i
karnych, lista niezgodna z wynikiem z 90 minut – brak oceny w ogóle.

**Tenis: zwycięzca seta i dokładny wynik w setach za przełącznikiem
`TENNIS_SET_MARKETS_FROM_UTC`** (`bet.sofa.epochs`, znacznik
`tennis_set_markets_v1`; **włączony od 2026-10-14 14:50Z**, operator „1. 2.
tak”, 10-14 mieszany). Włączony, OFFER czyta
(tylko tenis) „X. set - zwycięzca” („1. set - <nazwisko>” / „2. set - …”)
jako `set1_won_for` / `set2_won_for` (podmiot = pierwsze nazwisko listingu,
linia 0,5, OVER on wygrywa seta, UNDER kurs rywala – jak zwycięzca meczu) i
tenisowy „Dokładny wynik” („2:0” … „0:2”) jako `set_score` (podmiot
„<pierwsze nazwisko> a:b”, tylko OVER – jednostronny). SHEET liczy p z 600
sąsiadów ratingu gospodarza (`MatchForecast.neighbours_home`, wygładzenie
jak w pomiarze), tylko best of three; wiersz ma `set_market_rule`. Od
2026-10-15 00:17Z krzywe z historii są zainstalowane dla `set1_won_for` i
`set2_won_for` (OVER i UNDER) oraz `set_score|OVER`, każda także w klasie
`tennis_women:`. SETTLE rozlicza z wyników setów listingu
(`tennis_sets.set_value`). Pomiar obu grup:
`docs/sofa/evidence/football_incidents_tennis_sets_2026-10-14.md`. Przy
`None` OFFER i SHEET są bajt w bajt jak przed zmianą
(`tests/sofa/test_football_incident_markets.py`,
`tests/sofa/test_tennis_set_markets.py`).

**Kartki w połowach, czerwone kartki i karne drużyn / 1. połowy za
przełącznikiem `FOOTBALL_CARD_HALVES_FROM_UTC`** (`bet.sofa.epochs`,
znacznik `card_halves_v1`; **wyłączony** – `None`, datę ustala sesja
główna). Włączony, OFFER czyta (tylko piłka, `bet.sofa.football_card_halves`)
„1. / 2. połowa - [<drużyna>] liczba kartek” (`cards_points_1h_total` /
`_1h_for` / `_2h_total` / `_2h_for`), „1. / 2. połowa - najwięcej kartek”
(`most_cards_points_1h` / `_2h`, 1 / 2 / remis), „… - liczba kartek -
handicap” (`handicap_cards_points_1h` / `_2h`, ±0,5), „Liczba czerwonych
kartek <drużyna>” (`red_cards_for`), „1.połowa - liczba czerwonych kartek
[<drużyna>]” (`red_cards_1h_total` / `_1h_for`), „<drużyna> - liczba
przyznanych rzutów karnych” (`penalties_for`), „1.połowa - [<drużyna> -]
liczba przyznanych rzutów karnych” (`penalties_1h_total` / `_1h_for`) i „Obie
drużyny otrzymają czerwoną kartkę” (`both_red_cards`, Tak = OVER). Drużyna
musi być jedną z dwóch nazw listingu Superbetu. SAMPLES nie buduje próbki
(rynki „tylko rating”). SHEET: kartki połowy = NB na stronę o średniej
centrum ratingu kartek całego meczu (`cards_points_for`) × as-of udział
połowy w punktach kartek rozgrywek (ściągnięty do płci wagą 30 meczów,
`FOOTBALL_CARD_HALVES_SHARE_M` w `UNFITTED_CONSTANTS`); r: 1. połowa Poisson,
2. połowa 12 (dopasowane na 2025-08..2026-02); suma = splot stron,
najwięcej / handicap z łącznego rozkładu. Czerwone / karne / obie czerwone –
as-of częstość rozgrywek jak w rynkach z 10-14. Wiersz ma `incident_rule`
= `card_halves_v1`. SETTLE przez `extract_metric`
(`metrics.CARD_INCIDENT_SCOPES`): punkty kartek jak w całym meczu
(komunikat 06/2022 sekcja 2: żółta 1, czerwona 2, wykluczenie za dwie żółte
3), **każda kartka w połowie, w której ją pokazano** (pierwsza żółta 1 w
swojej połowie, druga żółta = `yellowRed` 2 w swojej) – założenie, komunikat
podziału nie opisuje; `time` ≤ 45 (z 45+N) = 1. połowa, 46..90+N = 2.;
kartka zawodnika bez czasu meczu (−5) = `CARD_HALF_UNKNOWN`, brak oceny.
Brak krzywej: `NO_LINE_EVIDENCE` do czasu linii Superbetu; krzywe z
historii dopasowane i **przygotowane, nie zainstalowane**
(`data/refit_card_halves_2026-10-21/card_halves/`). Pomiar:
`docs/sofa/evidence/football_card_halves_2026-10-21.md`. Przy `None` OFFER,
SAMPLES, SHEET i SETTLE są bajt w bajt jak przed zmianą
(`tests/sofa/test_football_card_halves.py`).

**Połówki kartek na centrum całego meczu, karne / czerwone strony z
przewagą drużyny – `FOOTBALL_CARD_HALVES_TERMS_FROM_UTC`** (znacznik
`card_halves_terms_v1` w `incident_rule`; od 2026-10-21 00:00Z, przed budową
dnia – dzień niemieszany). Centrum strony w połowie = centrum **na żywo**
jej wiersza `cards_points_for` całego meczu (próbka / rating × GAME_STATE ×
sędzia × bliskość – to samo, co SHEET drukuje dla całego meczu) × udział
połowy; brak takiego wiersza (Superbet nie wystawił linii drużyny) = centrum
ratingu × te same trzy człony (`card_half_term_mults`). `penalties_for`,
`penalties_1h_for` i `red_cards_for` na 0,5: intensywność ligi
−ln(1 − p) × exp(β · oczekiwana różnica bramek strony), β 0,276 / 0,308 /
−0,172 (`football_card_halves.SIDE_EVENT_SUP_BETA`); `red_cards_1h_for` i
sumy 1. połowy zostają przy stawce ligi (żaden człon nie był lepszy z
przedziałem poza zerem). Pomiar (walk forward, dopasowanie 2025-08..02,
test 03-01..10-13, bootstrap po meczach):
`docs/sofa/evidence/football_card_halves_terms_2026-10-21.md`,
`scripts/sofa/measure_football_side_terms.py`. Replay krzywych:
`fit_incident_set_curves.py --group card_halves --card-terms`. Przy `None`
połówki jak `card_halves_v1` (`tests/sofa/test_football_card_halves_terms.py`).

**Krzywe nowych rynków (zainstalowane 2026-10-15 00:17Z).** Zgoda operatora
2026-10-14 („zbudować krzywe dla tych wszystkich rynków”); przed budową
10-15, więc dzień nie jest mieszany. `scripts/sofa/install_new_market_curves.py
--dir data/refit_new_markets_2026-10-15 --confirm`, testy `tests/sofa`
przeszły, kopia `config/backup_2026-10-15_new_markets/`; każdy klucz ma w
pliku pochodzenie `new_market_curves_fitted_from`. 29 krzywych z historii
rynków włączonych 10-14 / 10-15, dopasowanych przed 2026-10-15 i przyjętych
przez **jednostronną bramkę holdoutu** (operator 2026-10-14 18:55Z;
`scripts/sofa/new_market_gate.py`: fit przed 2026-09-01, ocena na
09-01..10-13; klucz przechodzi, gdy przy krzywej >= 0,70 ma n >= 300
prognoz holdoutu i zrealizowane − krzywa >= −2 pp – odpada więc tylko za
**zawyżenie**, zaniżenie przechodzi; każdy klucz „12” odrzucony z zasady; reguła dopuszczenia
sportów bez zmian). Piłka / tenis (`config/sofa_confidence_calibration.json`):
`player_left_foot_shots_for` / `player_right_foot_shots_for` OVER,
`double_chance` OVER (+ `women:`), `first_goal` OVER, `penalties_total` /
`red_cards_total` UNDER, `set1_won_for` / `set2_won_for` OVER i UNDER,
`set_score` OVER (każdy + `tennis_women:`), `draw_no_bet` OVER / UNDER (+
`season_early:` i `women:` OVER). Sporty
(`config/sofa_sport_confidence_calibration.json` i jego `.next.json`): hokej
`double_chance` / `period_double_chance` TEAM, koszykówka `double_chance`
TEAM, siatkówka `team_sets_exact` NO / `team_wins_set` YES, CS2
`rounds_handicap` TEAM, `rounds_total` OVER, `team_rounds` OVER. **Każdy inny
nowy klucz** (1X2, „12”, strzały spoza pola / głową / celne, kartki i karne
OVER, połowy i kwarty koszykówki, `sets_count` siatkówki) krzywej nie ma:
`NO_LINE_EVIDENCE`, dopóki jego własne linie nie dadzą 50 rozliczonych linii
/ 15 meczów w kubełku. Line evidence czyta zainstalowane klucze jak każdy
inny (offset / limit pasma tylko obniżają). E2E na kopii 10-14 (zegar
budowy, przed vs po): +110 nóg, 0 utraconych, pewność wspólnych nóg bez
zmian; **102 ze 110 z pewnością poniżej 1/kurs** (przechodzą przez x >=
0,90) – czy te rynki biją cenę Superbetu, nie jest zmierzone. Raport:
`docs/sofa/history/RAPORT_KRZYWE_NOWE_RYNKI_2026-10-15.md`; dowody bramki:
`docs/sofa/evidence/new_market_curves_2026-10-15.md`.

**Sporty mierzone nie mają `unmapped_markets`.** SHADOW i CS2 zapisują w
`snapshots.jsonl` tylko linie, które czytają. Inwentaryzacja ich nieczytanych
nazw (`report_market_coverage.py --date <d> --sports-only`, plan nocy
2026-10-12 C5) pyta więc ofertę Superbetu na żywo (bez mostka; tylko mecze
przed startem – rozegrany mecz nie ma już oferty) albo czyta zapisane payloady
(`--sports-raw-dir`), i daje każdej nazwie jedną etykietę MAPPABLE /
COMPUTABLE / NOT_COMPUTABLE (`market_coverage.classify_sport_market_name`),
obok podsumowania snapshotów dnia. Raport → `market_coverage_sports.json/.md`;
nic, co czyta potok.

Flaga `--min-minutes-to-kickoff` ma znaczenie przy **późnym** odświeżeniu: bez
niej etap wycenia całą tablicę razem z meczami już rozegranymi (2026-09-20:
890 zakończonych meczów opłaconych, żeby dojść do 185 otwartych, ~90 minut).

---

## 6. SAMPLES — próbka, czyli cały koszt dnia

`src/bet/sofa/samples.py`, `scripts/sofa/run_samples.py --date <d>` →
**`03_samples.json`**. **Most, ~12 zapytań na mecz — grubo ponad godzina.**

Dla każdej strony meczu i każdej metryki, którą ktoś wycenia, pobiera
**ostatnie `sample_n = 10` zakończonych meczów przed kickoffem**
(`get_historical_events`) i wylicza z nich wartość metryki
(`process_historical_event`, `src/bet/sofa/metrics.py`).

Zakresy (scoping), zanim mecz historyczny wejdzie do próbki:
- **piłka:** mecze towarzyskie wypadają (`config/sofa_friendly_competitions.json`: 853, 1794 i od 30.09 28008 — towarzyskie klubowe kobiet); działa tylko w SAMPLES, więc próbka pobrana przed dodaniem id nadal je zawiera. Od 2026-10-04 wypada też 851 (towarzyskie reprezentacji mężczyzn), więc mecz towarzyski mężczyzn czyta gole z 10 najnowszych meczów o stawkę; `epochs.MEN_FRIENDLY_SAMPLE_WINDOW_FROM_UTC` (od 2026-10-14 00:00Z, decyzja operatora) zmienia to tylko dla meczu dnia w 851 i tylko dla `goals_total` / `goals_for` - patrz sekcja 7, „Reprezentacje, poza audytem”. 852 (kobiety) bez zmian;
- **piłka, druga drużyna pod id pierwszej** (od 2026-10-02, `src/bet/sofa/reserve_squads.py`): mecze, które klub zagrał rezerwami / U23 w rozgrywkach bez osobnego bytu „B” (Londrina — Copa Paraná), wypadają z próbki drużyny. Rozstrzyga kolizja terminów: dwa mecze drużyny w rozgrywkach X w odstępie 6–44 h od meczu jej głównej ligi czynią całą parę (drużyna, X) drugim składem (krajowe i kontynentalne puchary: 0 kolizji na ~7 800 meczów), a w rozgrywkach z listy `config/sofa_reserve_competitions.json` — główna liga drużyny z `reserve_when_main_in` (stanowe puchary Brazylii dla Série A/B, Copa Santa Fe dla Liga Profesional). Gdy mecz dnia sam jest meczem drugiego składu, strona zostaje pusta. Luka `RESERVE_SQUAD` mówi, co wypadło;
- **piłka, wartość-zaślepka z niepełnego feedu** (`metrics.zero_pair_not_recorded`, poprawka poprawności, działa od razu w SAMPLES, SETTLE i powtórce `calibrate_from_cache`): para bez `passes` z sumą ≤ progu `PARTIAL_FEED_MIN_TOTAL` (rożne 1, faule 5, wrzuty z autu 16, wybicia od bramki 4) nie jest liczbą; od 2026-12-07 odbiory (`totalTackle`) mają własny znacznik feedu `OWN_FEED_MARKER` = `wonTacklePercent` - bez niego para odbiorów nie jest liczbą przy żadnej sumie (cienki feed: 5,6 odbioru na mecz wobec 31,1, ok. połowa historii; `docs/sofa/evidence/statystyka_2026-12-07/tackles_feed.md`). Luka `ZERO_NOT_RECORDED` z notatką;
- **tenis:** mecz historyczny liczy się tylko, gdy
  `surfaces_comparable(event.groundType, fixture.ground_type)` **i**
  `infer_best_of(event) == fixture.default_period_count`. Na poziomie
  Challengerów i ITF te pola są najcieńszą częścią danych, a **`null` znaczy,
  że porównanie nie może się udać i zakres po prostu nie zadziałał** — nie że
  jest szeroki. Etykieta ogólna („Hard”, „Clay”) pasuje do każdej
  konkretnej z tej samej rodziny („Hardcourt outdoor/indoor”; „Red clay”,
  „Green clay”); dwie konkretne muszą się zgadzać. Do 2026-09-23 porównanie
  było dosłowne i 111 z 316 meczów tenisowych tego dnia (etykieta „Hard” lub
  „Clay”) miało przez to próby po 0–3 mecze.

`MetricSample` trzyma trzy listy: `side_a`, `side_b`, `h2h`. Jedna
`Observation` to `sofascore_event_id`, `match_date_utc`, `opponent`, `value`,
`competition_id`, `season_id`, `venue` (`home`/`away`/`None`).

**Które obserwacje trafiają do którego szczebla** — to decyduje `run_sheet.py`,
nie SAMPLES, i łatwo się na tym pomylić:

- rynek `*_total` (bez `subject`) **łączy** `side_a + side_b + h2h`
  i **deduplikuje po `sofascore_event_id`** — jeden mecz historyczny daje jedną
  obserwację, nawet gdy obie strony w nim grały;
- rynek `*_for` (z `subject`) czyta **wyłącznie stronę, którą nazywa**
  (`determine_side`). **H2H nie dociera do rynków per strona w ogóle** — to
  projekt, nie luka. Od 2026-10-01 dwie strony bliżej niż 10 pkt
  (`SIDE_MATCH_MARGIN`) to brak odpowiedzi (wcześniej tylko równość — „martinez”
  przy dwóch Martinezach szło do krótszego nazwiska; na 1 557 dopasowaniach z
  trzech dni 0 przypadków w marginesie), a w tenisie nazwisko, którego token sort
  nie umieścił (drugie imię, inicjał, człony sklejone, literówka — 6 drabin
  09-30), dostaje stronę tylko gdy jedna strona pasuje ≥ 90, a druga < 50;
- **nie ma filtra wieku wewnątrz próbki.** Ośmioletnie spotkanie h2h waży tyle
  samo, co zeszłomiesięczne. Wiek bramkują dopiero COUPON (`MAX_SAMPLE_AGE_DAYS
  = 60` na najświeższej obserwacji) i CONFIDENCE (180 dni na najstarszej), i to
  na poziomie całego kubełka, nie pojedynczego meczu.

Gotowość (`compute_readiness`, `min_sample = 5`):

| poziom | warunek |
|---|---|
| `READY` | **obie** strony mają ≥ 5 obserwacji tej metryki |
| `PARTIAL` | co najmniej jedna strona ma ≥ 1 |
| `BLOCKED` | żadna nie ma nic |

Gotowość meczu to jego **najlepsza** metryka — uczciwe tylko razem z mapą
per metryka, dlatego artefakt zapisuje obie.

Każda luka ma powód (`GapReason`): `NO_ENTITY_FOUND`, `AMBIGUOUS_ENTITY`,
`NO_MATCHING_EVENT`, `EVENT_NOT_FINISHED`, `NO_STATISTICS`, `NO_INCIDENTS`,
`STAT_KEY_ABSENT`, `ALL_ZERO_SAMPLE`, `OUTSIDE_MODEL_RESOLUTION`,
`INTERNAL_INCONSISTENT`, `ENTITY_CONFLICT`, `RESERVE_SQUAD`, `THIN_SAMPLE`,
`SURFACE_UNKNOWN`, `NO_PRICE`, `STALE_PRICE`, `PROVIDER_ERROR`,
`CIRCUIT_OPEN`. Awaria dostawcy blokuje
**mecz**, nie dzień. Od 2026-10-01 podsumowanie liczy
`provider_fault_fixtures` — mecze, które straciły metryki przez awarię
dostawcy i nie miały czego przenieść — i każdy taki mecz daje `PARTIAL`
(`samples_verdict`); wcześniej wyłącznik otwarty w połowie SAMPLES
przerzedzał dzień przy werdykcie `OK`.

**Incydenty meczu z cache.** `NULL` w `incidents_json` znaczy „nigdy nie
pytano”, nie „brak”: mecz zapisany dla meczu bez rynku kartek ma statystyki,
a nie ma incydentów, i każda późniejsza próbka kartek czytała go jako
`NO_INCIDENTS` bez pytania (2026-10-01: 118 luk na 59 zdarzeniach, wszystkie
`NULL`). Od 2026-10-01 SAMPLES raz pyta `/incidents`, gdy rynek kartek tego
potrzebuje; 404 zapisuje się jako `{}` (fakt, za który się już nie płaci)
i jest czytane jako „brak incydentów”. Awaria przy tym pytaniu kosztuje tylko
metryki kartek (`NO_INCIDENTS`), nigdy cały mecz.

**Bramka tożsamości per rodzina (`epochs.IDENTITY_GATE_PER_FAMILY_FROM_UTC`,
od 2026-10-21 10:50Z, 10-21 mieszany).** `metrics.check_identities`
sprawdza cztery tożsamości payloadu (strzały: total vs celne + niecelne +
zablokowane w granicy słupka; gole w incydentach vs wynik; suma połów
gospodarza vs `normaltime`; tenis: `gamesWon` vs wynik setowy). Do
przełącznika jeden werdykt odrzucał **cały mecz** dla każdej metryki: Roma -
Real (16938872, 10-14) wypadł z 52 metryk Realu (rzuty rożne, kartki, gole),
bo strzały Realu dawały 16 wobec 8 + 8 + 1. Od przełącznika
(`metrics.identity_failures` + `identity_gap_for_metric`) każda tożsamość
blokuje tylko swoją rodzinę:

| tożsamość | blokuje |
|---|---|
| strzały | metryki z kluczy strzałów: `shots_*`, `shots_on_target_*` (mecz, połowy; przez nie handicapy / oba-powyżej strzałów); strzały zawodnika idą z lineups i nigdy nie były tu bramkowane |
| gole w incydentach != wynik | metryki z `/incidents`: punkty kartek (mecz, połowy), czerwone, karne |
| suma połów gospodarza | metryki z wyniku: gole (mecz, połowy) oraz czerwone / karne (czytają wynik 90 min); to podzbiór `goal_score_inconsistent`, który i tak sprawdza każdy odczyt goli |
| tenis `gamesWon` | cały mecz, jak dotąd |

Metryka spoza `FOOTBALL_METRICS` / `CARD_INCIDENT_SCOPES` jest blokowana
każdą porażką. Ta sama reguła w `settle.historical_sample` i
`scripts/sofa/run_backfill.py` (replay backfillu; SETTLE nie ocenia przez tę
bramkę). Każdy wpis `03_samples.json` liczony pod przełącznikiem ma
`identity_gate: "per_family"`; rebuild (`rebuild_plan.identity_unsampled`)
dla otwartych meczów piłki bez tego znacznika, a z luką
`INTERNAL_INCONSISTENT`, puszcza `run_samples.py --event-ids` (po
`ensure_bridge`, miękko) i `run_sheet.py --event-ids` (gdy cały SHEET nie
idzie i tak). Mecz rozpoczęty nigdy nie jest liczony od nowa. Pomiar:
`scripts/sofa/measure_identity_gate.py`; raport
`docs/sofa/history/RAPORT_BRAMKA_TOZSAMOSCI_2026-10-21.md`.

**`coverage_floor` (`src/bet/sofa/coverage.py`) jest ślepy na dzień tygodnia.**
Porównuje z medianą ostatnich 10 przebiegów (`MAX_DROP = 0.40`), więc
poniedziałek — 102 mecze wobec niedzielnych 1040 — zawsze woła „matching
regression". Sprawdź wskaźnik RESOLVE (72–90%), zanim uwierzysz.

---

## 7. SHEET — wycena

`scripts/sofa/run_sheet.py --date <d>`, `src/bet/sofa/engine.py`
(+ `derived.py`, `joint.py`) → **`05_sheet.json`**. Offline, bez sieci.

Dla **każdego** szczebla, który ma próbkę i cenę, powstaje jeden `SheetRow`.
2026-09-21: 5782 wiersze (3160 tenis, 2622 piłka).

### 7.1 Łańcuch arytmetyczny

Od 2026-09-23 liga bez dopasowanej bazy nie jest już ściągana do średniej
globalnej (3,29 gola — wszystkie ligi świata), jeśli dzień ma jej własne mecze:
Gaucho Serie A2 miała w próbkach 72 mecze po 2,10 gola, a cena mówiła 2,1.
Punkty 2 i 3 nie dotyczą metryk połówkowych (`_1h_`/`_2h_`): Sofascore potrafi
źle podzielić gole na połowy przy dobrym wyniku końcowym (NPFL: 2:0 do przerwy
zapisane jako 0 + 5). Wiersz `_total` nie powstaje, gdy któraś strona ma mniej
niż `min_sample` własnych obserwacji — pula byłaby wtedy historią jednej
drużyny pod nazwą meczu (`THIN_SAMPLE`).

```
prior   = w tej kolejności (piłka):
          1. baza ligowa dopasowana               (config/sofa_league_baselines.json)
          2. średnia ligi z meczów w próbkach dnia, bez meczów wycenianego
             spotkania, ≥30 obserwacji            notka PRIOR_FROM_DAY_SAMPLES
          3. średnia lig, w których drużyny grają na co dzień (puchary)
                                                  notka PRIOR_FROM_TEAMS_LEAGUES
          4. mecz kobiet: pula lig kobiecych (config/sofa_women_competitions.json,
             ≥300 meczów)                          notka PRIOR_GLOBAL_WOMEN
          5. globalna
          (przed 2-5, od epochs.MEN_FRIENDLY_BASELINE_FROM_UTC - 2026-10-14 00:00Z:
           mecz 851, goals_total / goals_for: średnia goli meczów 851 sprzed
           dnia, ≥30 meczów, goals_for = połowa    notka PRIOR_MEN_FRIENDLY)
w_c     = n / (n + K_CENTRE)                           (piłka 15, tenis 5; osobne K na rynek: `PER_MARKET_K`, od 2026-10-09)
centre  = w_c·sample_mean + (1 − w_c)·prior            (albo sample_mean, gdy brak bazy)

p_central:
    metryki empiryczne (sets_total, games_won_for,
                        games_won_set{1,2,3}_for)   → częstość trafień w próbce;
                                                      tenis z drabiną: ściągnięta
                                                      ku market_p wagą n/(n+30)
    liczniki piłkarskie (NEGATIVE_BINOMIAL_METRICS) → ujemny dwumianowy wokół centre
    reszta                                          → normalny, podłoga nośnika −0.5
                                                      (COUNT_SUPPORT_FLOOR)
p_central ∈ [P_FLOOR 0.05, P_CEILING 0.95]; poza tym przedziałem szczebel jest
odmawiany (nierozwiązywalny), a nie przycinany do brzegu.

p       = max(0.01, p_central − max(0, calibration_correction))
market_p= zdevigowana cena Superbetu, metodą potęgową (DEVIG_METHOD = "power")
w       = n / (n + K_PRICE)                            (K_PRICE = 10.0, status NOT_FITTED)
p_bar   = w·p + (1 − w)·market_p                       (bez ceny: p_bar = p)
required_odds = 1.10 / p_bar                           (marża LEAN; CALL = 1.05)
surplus = offered_odds − required_odds
edge    = p_central − market_p
verdict = VALUE, gdy offered_odds > required_odds
```

Skąd która stała: `K_CENTRE` z `config/sofa_engine_constants.json` (FITTED:
globalnie 10, piłka 15, tenis 5); `K_PRICE` z tego samego pliku, gdzie ma
wartość `null` i status `NOT_FITTED` — wtedy silnik używa udokumentowanego
startu `K_PRICE = 10.0` z `engine.py`, a **każdy wiersz niesie o tym notkę
`UNFITTED_CONSTANTS`** (2026-09-21: 5782 z 5782).

### 7.1a Rating piłkarski i siła ligi (od 2026-09-30)

`centre` wiersza piłkarskiego to w połowie (`W_FOOTBALL_RATING = 0.5`) rating
atak/obrona drużyn (`src/bet/sofa/football_rating.py`). Stosunki ataku i obrony
są liczone względem ligi, w której mecz się odbył, więc są porównywalne tylko
między drużynami jednej ligi. FK Aktobe (kobiety, Kazachstan: 20:0, 15:0, 12:0)
dostało atak 2,54 i obronę 0,35 i w Europa Cup kobiet zostało wycenione
2,59 : 1,45 przeciw Ajaxowi, tydzień po porażce 0:8. Stąd trzy zmiany:

- **połączenie** — drużyny są `LINKED`, gdy obie zagrały ≥3 mecze
  (`LINK_MIN_MATCHES`) w rozgrywkach, które są ligą (najczęstszymi
  rozgrywkami) **obu** z nich. Wspólny puchar, który właśnie grają,
  nie wystarcza. Od 2026-10-07 06:45Z (`epochs.LINK_SHARED_LEAGUE_FROM_UTC`,
  decyzja operatora - z 10-07 nic nie postawiono; wiersze arkusza niosą
  `link_rule`, a przebudowa puszcza SHEET na arkuszu ze starą regułą;
  wcześniej wystarczała liga jednej z nich): beniaminek / spadkowicz ma ligą
  swoją starą ligę, dopóki w nowej nie zagra więcej, i po trzech meczach był
  `LINKED` z nowymi rywalami, a jego stosunki ze starej ligi szły 1:1 bez siły
  ligi (Visby/Roma z HockeyEttan, Leksand z SHL, AZ Havirov z 2. ligi; 10 nóg
  hokejowych 10-07 zdjętych NO_BET). Teraz taka para idzie przez siłę ligi
  (`LINKED_BY_STRENGTH`) albo jest `UNLINKED`. Pomiar:
  `scripts/sofa/measure_link_rule.py`, raport
  `docs/sofa/history/RAPORT_LINKED_2026-10-07.md`. Dotyczy też modelu wyniku
  sportów mierzonych (`score_model` używa tej samej książki ratingów);
- **siła ligi** — dla par niepołączonych osobny współczynnik na (ligę, metrykę)
  w skali logarytmicznej, uczony tylko z meczów między ligami
  (`ALPHA_STRENGTH = 0.02`); gdy któraś liga ma <10 takich meczów
  (`MIN_STRENGTH_LINKS`), para jest `UNLINKED`;
- **limit zaskoczenia** — jeden wynik nie przesuwa stosunku o więcej niż
  `alpha·(MAX_SURPRISE − stosunek)`, `MAX_SURPRISE = 3`.

Mecze towarzyskie (`config/sofa_friendly_competitions.json`, 39 id) nie wchodzą
do historii ratingu. Mecz drugiego składu pod id pierwszej drużyny
(`reserve_squads`, od 2026-10-02) nie przesuwa ratingu żadnej ze stron — liczy
go tylko stawka rozgrywek, w których go zagrano. Liga zbyt rzadka na własną stawkę spada na globalną stawkę
**swojej płci**.

Pomiar (prognoza jeden mecz naprzód, poza próbą 2026-08-15..09-30, bez
towarzyskich): błąd kwadratowy spadł na każdej z 14 metryk — gole −0,36%,
faule −9,9%, spalone −1,4%, pary połączone siłą ligi −2,4% do −13%. Stałe
wybrano na 06-01..08-15 po błędzie środka, nie po prawdopodobieństwie — każdy
wiersz wyceniony ratingiem wymienia je w `UNFITTED_CONSTANTS`.

Po weryfikacji na żywo 10-01 (sofa-verifier) doszły jeszcze trzy rzeczy:

- **stawka ligi** jest zwykłą średnią, dopóki liga ma mniej niż ~50 meczów,
  a dopiero potem średnią wykładniczą (`LEAGUE_RUNNING_MEAN`). Wcześniej
  pierwszy mecz w cache ważył 32% po 57 meczach: Puchar Ligi ZEA miał
  2,1 gola na mecz zamiast 3,1 i dał dwa fałszywe „poniżej". Gole poza
  próbą −1,7%. W koszykówce od `epochs.LEAGUE_SEASON_RESTART_FROM_UTC`
  (2026-10-23 00:00Z) liga wracająca po przerwie >= 45 dni czyta zwykłą
  średnią zakończonego sezonu, a jej poziom (gospodarz + gość) startuje od
  niej jak po 10 meczach (udział gospodarza wolnym krokiem) - NBA niosła
  play-offy w październik (218 zamiast 229 pkt;
  `docs/sofa/history/NBA_SEZON_STAWKA_LIGI_2026-10-22.md`). Piłka nigdy;
- **stosunki drużyny spoza ligi rywala** są ściągane ku 1 potęgą
  `CROSS_RATIO_POWER = 0.6` — zdobyte przeciw własnej lidze, przenoszą się
  tylko częściowo (Baio & Blangiardo 2010). Minimum płaskie 0,5–0,7;
- **rozrzut idzie za środkiem**: gdy prior albo rating przesuwa `centre`,
  wariancja i podłoga Poissona skalują się o `centre / sample_mean`
  (zachowany indeks dyspersji). Brier na 102 154 rozliczonych wierszach
  liczników 09-20..29: 0,1986 → 0,1982, lepiej w 8 z 10 dni.

Znane ograniczenie (zmierzone, nie naprawione): w skrajnych meczach słabej
ligi przeciw mocnej siła ligi uczy się wolno (`ALPHA_STRENGTH = 0.02` wygrywa
średnio; szybsze tempo psuje przeciętną prognozę). Aktobe - Ajax po
backfillu: 1,21 : 1,20 zamiast 2,59 : 1,45 — lepiej, ale daleko od 0:8.
Tam chroni głównie bramka `DISAGREES_WITH_PRICE`.

**Siła ligi w pucharach międzynarodowych (od 2026-10-16 00:00Z,
`epochs.FOOTBALL_CUP_STRENGTH_FROM_UTC`, zgoda operatora 2026-10-15).**
Sigma domeny uczy się z każdego meczu niepołączonego - głównie krajowych
pucharów z własnymi niższymi ligami - więc mierzy przewagę ligi nad jej
zapleczem, a czołowe ligi różnych krajów porządkuje źle (Ekstraklasa -
Bundesliga -0,09, PrvaLiga nad ligą cypryjską). Na 3 740 meczach
pucharowych od 2024-07 rating zaniżał stronę z silniejszej ligi o +5,2 pp
P(wygranej) [+3,6; +7,0]. Teraz `RatingBook` niesie dodatkową korektę `d`
na (rozgrywki krajowe, metrykę), uczoną **tylko** z meczów cross-league
dziewięciu pucharów z `config/sofa_cup_strength.json` (LM, LE, LK, AFC
Elite / Two, Libertadores, Sudamericana, CAF, CONCACAF), krokiem z tego
pliku, wewnątrz `update` (reszta liczona już z `d`, więc ilorazy drużyn
chłoną mniej luki ligowej). Mecz takiego pucharu czyta `sigma_h - sigma_a +
d_h - d_a`; mecz spoza tych pucharów `d` nie czyta (czuje tylko zmienione
ilorazy drużyn, które w pucharach grały). Korekta tylko tam, gdzie poza
próbą lepsza z przedziałem poza zerem: gole (krok 0,05; log-loss 1X2
-0,0285 [-0,0381; -0,0188] na 2 194 meczach TEST), gole 1. poł. (0,05),
gole 2. poł. (0,02), strzały (0,02). Rożne i strzały celne - nie (w zerze);
pozostałe metryki niemierzone, bez korekty. Rożne / kartki / faule meczu
pucharowego i tak się ruszają przez stan gry (B1), który czyta gole. Efekt
uboczny na 302 635 meczach spoza pucharów: gole -0,00003 [-0,00006;
-0,000003] - nic nie pogorszone. Wiersze SHEET-u niosą `cup_strength_rule`
(`cup_strength_v1`); przebudowa dnia >= 10-16 puszcza SHEET na arkuszu bez
niego. Plik `sofa_cup_strength.json` to lista operatora z wybranym krokiem,
nie fit: nie wchodzi do `config_sha`. Replay: `calibrate_from_cache.py
--cup-strength` (`prepare_refit.py rebuild-cache-rows --cup-strength`).
Ograniczenie: korekta próbki B15 przeskalowuje mecz pucharowy z próbki samą
sigmą (bez `d`). Dowód: `docs/sofa/evidence/cross_league_cups_2026-10-15.md`;
raport: `docs/sofa/history/RAPORT_SILA_PUCHAROW_2026-10-16.md`.

**Grupy regionalne (od 2026-10-02).** Jedno `uniqueTournament` Sofascore
potrafi trzymać kilka grup, które ze sobą nie grają (Kakkonen 11509: grupy
A/B/C jako osobne `tournament.id`; szwedzka Division 2 2026: sześć grup bez
`groupName`). Rating czytał takie rozgrywki jako jedną ligę, więc JBK
Pietarsaari (grupa C) i FC Honka (grupa B) były `LINKED` w barażu.
Teraz w obrębie (rozgrywki, sezon) drużyny łączą tylko mecze etapów
kołowych (`GROUP_STAGE_MIN_MATCHES = 3` meczów na drużynę); gdy powstają
≥2 składowe po ≥6 drużyn (`MIN_GROUP_TEAMS`) i ≥3 różnych rywali na drużynę,
każda składowa jest osobną „ligą" dla połączenia, domeny i siły ligi
(`assign_league_units`). Baraż ani puchar ich nie łączy — para z dwóch grup
jest `LINKED_BY_STRENGTH` dopiero przy zmierzonej sile obu grup, inaczej
`UNLINKED`. Stawka ligi i bazy `baselines` zostają na całe rozgrywki (jeden
poziom rozgrywkowy; podział tylko by je przerzedził). W cache 10-02: 684 z
11 719 par (rozgrywki, sezon), 177 711 meczów; żadna czołowa liga się nie dzieli.

Wiersz meczu `UNLINKED` dostaje notkę `CROSS_LEAGUE_UNLINKED` i CONFIDENCE
go odrzuca: ani próbka, ani rating nie opisują drugiej ligi, więc jedyną
liczbą porównującą obie drużyny jest cena (na rozliczonych 09-20..29 model
przegrywał tam z ceną o 0,0127 Briera wobec 0,0106 gdzie indziej). Na
tablicy 09-30 był to jeden mecz — właśnie Aktobe - Ajax.

Brak danych nie jest argumentem: `scripts/sofa/backfill_listings.py` pogłębia
historię każdej drużyny z cache (i każdego rywala) do 730 dni, porcjami i z
wznowieniem. Od 2026-10-01 naprawia też **przerwane łańcuchy stron**: strona 0
listingu jest zawsze najnowsza, więc gdy SAMPLES / RESOLVE odświeżają strony
0–2, głębsze strony starszego backfillu przestają się z nimi stykać, a mecze,
które w międzyczasie przesunęły się przez granicę, nie leżą na żadnej
stronie z cache (zawodnik 65576: strona 2 pobrana 09-28 sięgała 2025-10-31,
strona 3 pobrana 09-18 zaczynała się 2025-10-03). Encja z taką luką w oknie
nie jest „gotowa” i jest pobierana od pierwszej przerwanej strony
(`EntityState.first_gap`, margines `SHIFT_MARGIN_S` = 6 h; na cache z
2026-10-01, piłka, 730 dni: 874 encje z luką przy 0 h, 940 przy 6 h, 976 przy
24 h). `--dry-run` podaje `gapped` i `gapped_on_board` i czyta bazę tylko do
odczytu.

Rywale trafiają do kolejki tylko ze stron pobranych przed **seedem** sportu
(`runs/sofa/backfill/listings_seed.json`) - inaczej strony samego backfillu
dokładałyby nowych rywali bez końca (19 866 -> 20 079 encji 2026-09-30).
Cache nie zapisuje, kto pobrał stronę, więc od 2026-10-22 seed przesuwa się
na **start przebiegu, który przeszedł całą kolejkę** (nie ucięty przez
`--limit`, `--max-minutes` ani bezpiecznik), a od razu - gdy kolejka przy
zapisanym seedzie jest pusta. Kolejka rośnie więc o co najwyżej jeden skok na
ukończony przebieg. Wcześniej seed stał na pierwszym przebiegu (wszystkie
pięć na 2026-09-30): przy seedzie „teraz” 2026-10-22 do pogłębienia było
hokej 0 -> 77, piłka 0 -> 2 598, tenis 266 -> 1 739, siatkówka 0 -> 151.
`--dry-run` pokazuje `seed_advanced` i niczego nie zapisuje; `--seed-before`
nadpisuje seed ręcznie.

Statystyki meczów, które cache już zna, dociąga
`scripts/sofa/backfill_event_stats.py --sport {football|tennis} --days N`;
`--board-days N` (od 2026-10-01) zawęża to do meczów drużyn / zawodników
z ostatnich N tablic (artefakty RESOLVE), czyli stron, które faktycznie
wyceniamy. Wznawialny: zdarzenie już w `sofa_event_stats` (także zapytane
z 404) nie jest pytane ponownie.

**Zmierzone 2026-10-13 (audyt), niewłączone:**
- `epochs.FOOTBALL_LEAGUE_RATE_RULE_FROM_UTC` (A2, połowa piłkarska): rozgrywki
  z < 30 meczami bez stawki globalnej (centrum z samej próbki). Na historii
  2025-08-01..2026-10-12 stara reguła (rating ze średnią wszystkich lig w
  połowie centrum) jest lepsza: SE na stronę -0,58 [-0,62; -0,54] na jej
  korzyść, każda metryka tego samego znaku. Zostaje `None`.
- `epochs.UNIT_STRENGTH_FROM_PARENT_FROM_UTC` (A1): jednostka regionalna
  (`assign_league_units`) startuje z siłą rozgrywek-rodzica, nie z 0. Gole,
  one step ahead 06-01..10-12, mecze ponadligowe z jednostką: log-loss
  -0,0010 [-0,0029; +0,0008] na mecz (7 724 mecze) - kierunek zgodny,
  przedział obejmuje zero. Zostaje `None`.

**Reprezentacje, poza audytem - zmierzone 2026-10-13, włączone od 2026-10-14
00:00Z decyzją operatora („Wszystkie rynki włączone”)**
(`docs/sofa/evidence/national_friendly_samples_2026-10-13.md`,
`scripts/sofa/measure_national_friendly_samples.py`; 2 209 meczów
towarzyskich mężczyzn 2015-01-01..2026-10-12, log-loss NB środka przy liczbie
goli, bootstrap po meczach, bez ratingu w środku; kod: `bet.sofa.men_friendly`):
- `epochs.MEN_FRIENDLY_SAMPLE_WINDOW_FROM_UTC` (SAMPLES): mecz dnia w 851 -
  pula próbki goli przyjmuje też mecze 851 stron, a `goals_total` /
  `goals_for` czytają wariant C: wszystkie mecze puli (towarzyskie i o
  stawkę) od najstarszego z 10 najnowszych meczów 851 (minimum 5; mniej albo
  mecz pucharowy - 10 najnowszych z puli) - `men_friendly.pick_friendly_window`.
  Dziś (D, same mecze o stawkę) jest najgorszy: C - D przy priorze as-of
  `goals_total` -0,0071 [-0,0127; -0,0015], `goals_for` -0,0140 [-0,0196;
  -0,0086]; przy priorze globalnym -0,0211 / -0,0252. Połówki goli, inne
  rynki, rating i próbki innych meczów bez zmian; 852 (kobiety: wariant A
  najlepszy) bez zmian.
- `epochs.MEN_FRIENDLY_BASELINE_FROM_UTC` (SHEET): 851 nie ma bazy ligowej
  (wykluczony z każdego fitu), więc środek był ściągany łańcuchem priorów -
  w końcu do globalnej 3,26 gola - a mecze 851 dają średnio 2,54 (2 365 meczów
  do 2026-10-12). Prior `goals_total` meczu 851 to średnia goli (wynik
  regulaminowy) meczów 851 dwóch reprezentacji od 2015-01-01 ściśle przed
  dniem, z indeksu listingów (`sofa_listed_event`, tylko do odczytu, ~20 s,
  tylko w dzień z meczem 851), `goals_for` - połowa; poniżej 30 meczów zwykły
  łańcuch. Notka `PRIOR_MEN_FRIENDLY`. Bez znacznika reguły na wierszu:
  włączony w trakcie dnia - SHEET uruchamia się ręcznie.
- Krzywe historii dopasowano bez tego: w `calibrate_from_cache.py` mecz 851
  nigdy nie wchodzi do historii strony, a jego własne wiersze fit wycina
  (`fit_meta.friendly_exclusion_sql`). Refit niosący te reguły musiałby
  zostawić wiersze 851 w fitcie `goals_total` / `goals_for`, budować ich
  próbkę goli wariantem C (historia stron z meczami 851 - tylko dla celu
  851) i ściągać środek do priora as-of 851 (`men_friendly.baseline_from_events`
  na meczach ściśle wcześniejszych); bez tego krzywe tych rynków opisują mecze
  o stawkę, a mecz 851 czyta je jako przybliżenie.

**Zmierzone 2026-10-13 (audyt B8, B9, B11, A3), sporty mierzone, przełączniki
`None`** (kod za przełącznikiem, bez refitu, nic nie wchodzi do druku):
- `epochs.HK_SHOTS_FROM_UTC`, `epochs.HK_EMPTY_NET_FROM_UTC` (B8, hokej:
  strzały x save% i dopasowana pusta bramka): zamiana centrum na strzały
  `total` +0,00126 [+0,00010; +0,00241] gorzej, mieszanka +0,00025
  [-0,00033; +0,00084]; pusta bramka `handicap` -0,00037 [-0,00074; +0,000006],
  `total` +0,00111 gorzej; strzały są w 6 755 z 29 516 meczów, w październiku
  2026 brak (`docs/sofa/evidence/hockey_goalie_empty_net_2026-10-13.md`,
  `docs/sofa/history/RAPORT_B8_HOKEJ_2026-10-13.md`).
- `epochs.VB_SET_LENGTH_FROM_UTC`, `epochs.VB_SET_HISTORY_FROM_UTC` (B9 / C10,
  siatkówka: tabela długości seta, `score_model.SetLengthTable`): 5 050 meczów
  walk-forward, `points_total` +0,0025 [-0,0005; +0,0054], `points_handicap`
  -0,0011 [-0,0036; +0,0013], `set_extra_points` -0,0004 [-0,0014; +0,0007];
  próg niespełniony; C9 niemierzone (zależy od B9)
  (`docs/sofa/evidence/volleyball_set_length_2026-10-13.md`,
  `docs/sofa/history/RAPORT_B9_C10_C9_2026-10-13.md`).
- `epochs.CS2_MAP_IDENTITY_FROM_UTC` (B11, CS2: kolejność i pula map): 24 995
  map / 11 217 serii, A vs baza +0,00021 [-0,00022; +0,00064] - bez efektu
  (`docs/sofa/evidence/cs2_map_identity_2026-10-13.md`).
- `epochs.BB_NBA_SHAPE_FROM_UTC` (**2026-12-04 16:30Z**, operator przesunął w zbudowany dzień:
  „włączyć już dzisiaj”; 12-04 mieszany, księga „12-04 mieszany”, potem „od 12-05”): model wyników
  koszykówki symuluje mecz NBA (rozgrywki 132) z własnymi udziałami kwart NBA (ostatnie 365 dni,
  gospodarz i gość osobno) i szumem świeżości x1,1; rozrzut i inne ligi bez zmian. Nogi NBA modelu
  wyników mają znacznik `bb_nba_shape_rule`; czyta go SPORT_CONFIDENCE w `run_pipeline.py` /
  `rebuild_day.py` (pętla SHADOW nie ma tego kroku). Refit sportu go nie odtwarza (ostrzega).
  Pomiar (historia bez cen 2025-11-01..2026-12-04): wszystkie rodziny NBA log loss na linię
  −2,34e-3 [−3,16; −1,52] (1 567 meczów), test od 06-01 −2,27e-3 [−3,84; −0,41] (326); przez
  krzywą tylko obniża pewność NBA. `docs/sofa/evidence/statystyka_2026-12-04/sports_models.md` §2.
- `epochs.BB_OVERTIME_FROM_UTC` (A3, koszykówka: dogrywka w replayu): 1X2
  regulaminu -0,00354 [-0,00719; -0,00015], sumy i zwycięzca bez poprawy; jako
  wariant krzywej +0,00113 [-0,00123; +0,00353]
  (`docs/sofa/evidence/basketball_refit_2026-10-13.md`).
- Refity krzywych na 2026-10-14 (`sport_refit_2026-10-13.md`,
  `basketball_refit_2026-10-13.md`; linie Superbetu 10-05..10-12): koszykówka
  zwykła -0,00042 [-0,00145; +0,00063], hokej +0,00151 [+0,00105; +0,00200]
  gorzej, siatkówka -0,00032 [-0,00175; +0,00120], CS2 -0,00008 [-0,00030;
  +0,00015] - żadna nie zainstalowana. Siatkówka zawyża ~16 pp przy pewności
  >= 0,70 przy obu krzywych (nowa -15,4 pp [-24,4; -6,8]) - jak koszykówka,
  sprawa krzywej / line evidence, otwarta.

**Włączone od 2026-10-14 (koszykówka A7, standing go audytu):**
- `epochs.MARKET_POSITIONED_LINES_FROM_UTC` (2026-10-14 00:00Z): krzywa
  historii koszykówki dopasowana na liniach postawionych tam, gdzie stał rynek
  Sofascore (`data/a7_odds/basketball.jsonl`), p nadal z modelu wyników;
  krzywa w `config/sofa_sport_confidence_calibration.next.json`
  (`effective_from` 2026-10-14; staged CS2 B10 przeniesiony nad plik główny,
  bc69b56e). Log-loss -0,0622 [-0,0702; -0,0546] na 41 414 liniach / 651
  meczach 10-05..10-12. Przy linii rynku p modelu do 0,70 realizuje
  0,47-0,53, więc sumy / handicapy / sumy drużyny (stara krzywa ~0,77,
  realizacja 0,618) trafiają w kubełki n < 200 i przestają drukować (próba na
  sucho: 0 takich nóg). Cache A7 pokrywa ~40% celów (10 662 z 26 332;
  priorytet 1, 15 670 meczów, wymaga mostu)
  (`docs/sofa/evidence/market_positioned_lines_2026-10-13.md`,
  `basketball_refit_2026-10-13.md`).

**Włączone od 2026-10-13 18:10Z razem z refitem piłki / tenisa
(zainstalowanym 18:06Z; krzywe dopasowane na replayu z tymi członami i
ratingiem piłkarskim w centrum, audyt A6; dzień 10-13 mieszany, raport
`docs/sofa/history/RAPORT_REFIT_2026-10-13.md`; od 2026-10-14 05:31Z na
krzywych refitu 2026-10-14, pliki `CONFIG.md` 7.7)**
(pomiary B1 / B2: one step ahead na historii 2025-08-01..2026-10-12, log-loss
NB centrum przy wyniku, nie linie Superbetu):
- `epochs.GAME_STATE_FROM_UTC` (B1): centrum strony `corners_for`,
  `shots_for`, `cards_points_for`, `fouls_for` x exp(beta x oczekiwana różnica
  goli strony z ratingu goli, `FootballForecast.supremacy`); beta w
  `config/sofa_game_state.json` (`scripts/sofa/fit_game_state.py`, dry-run
  domyślnie). Walk-forward: rożne -0,0149 [-0,0160; -0,0138], strzały
  -0,0150 [-0,0164; -0,0137], kartki -0,0043 [-0,0048; -0,0037], faule
  -0,0002 [-0,0004; -0,00003] na stronę; bias faworyta w rożnych -0,63 -> +0,14,
  outsidera +0,57 -> +0,03 (`docs/sofa/evidence/game_state_2026-10-13.md`).
- `epochs.FOOTBALL_RATED_SCOPE_FROM_UTC` (B2): rating (z siłą ligi) wchodzi w
  centrum `football_rating.RATED_SCOPE_MARKETS` (`cards_points_for`,
  `corners_1h_for`, `corners_2h_for`, `offsides_total`); sumy rożnych zostają
  bez ratingu (`corners_total` gorzej: +0,0009 [+0,0003; +0,0015] na mecz).
- `epochs.FOOTBALL_VENUE_PRIOR_FROM_UTC` (B2): centrum z samej próbki
  `corners_1h_for` / `corners_2h_for` x stawka ligi dla dzisiejszego
  gospodarza / średnia stawek miejsc próbki (`FootballForecast.venue_multiplier`;
  próbka nie jest dzielona). `docs/sofa/evidence/unrated_markets_2026-10-13.md`.
- `epochs.FOOTBALL_RATING_WEIGHT_FROM_UTC` (B14): waga ratingu na rynek z
  `config/sofa_rating_weight.json` (`bet.sofa.rating_weight`; rynek spoza
  pliku: `W_FOOTBALL_RATING`; `docs/sofa/evidence/rating_weight_2026-10-13.md`).
- `epochs.SEASON_PHASE_FROM_UTC` (C1): centrum goli x exp(c[rynek][faza])
  z `config/sofa_season_phase.json`, faza sezonu ligi z historii w chwili
  meczu (`docs/sofa/evidence/season_phase_2026-10-13.md`).
- `epochs.TENNIS_SET_RATING_PRICES_FROM_UTC` (B5): gemy setów i `sets_total`
  tenisa z sąsiadów ratingu (`tennis_rating.SET_RATING_PRICED_MARKETS`;
  `docs/sofa/evidence/tennis_set_markets_2026-10-13.md`). Poprawka
  2026-10-14: replay (`calibrate_from_cache.set_values`) bierze bazy setów
  tylko z meczów best-of-three (`metrics.infer_best_of == 3`) - nocny replay
  zapisał 6 688 wierszy `sets_total` 2,5 z meczów best-of-five (Wielkie
  Szlemy, Next Gen Finals), UNDER trafiał ~0. SHEET odmawia `sets_total` na
  meczu, którego format nie jest znanym best-of-three
  (`BEST_OF_FIVE_NOT_MODELLED`, `run_sheet.format_bound_refusal`): krzywa
  jest z best-of-three, a nieznany format sąsiedzi ratingu czytaliby jak
  best-of-three.
- `epochs.TENNIS_ACES_OPPONENT_FROM_UTC` (**wyłączony**, `None`; 2026-10-17):
  centrum asów (mecz, zawodnik, sety) x współczynnik returnującego - asy,
  które serwowali jego rywale (`Observation.against` z jego próbki
  `aces_for`), ściągnięte z K do priora tieru, przez prior
  (`bet.sofa.tennis_aces_opponent`); suma: (c_A f(B) + c_B f(A)) / (c_A + c_B);
  podwójne błędy bez korekty. Wiersz: notatka `TENNIS_ACES_OPPONENT`, znacznik
  `tennis_aces_rule`. Zmierzony i niewłączony: na liniach Superbetu z
  prawdziwym SHEET zero (+0,0060 [-0,0251; +0,0348], 64 mecze), w historii
  łączne gorzej. Krzywe rynków serwisowych (asy z korektą, sety, asy + PB)
  dopasowane, niezainstalowane - na liniach Superbetu zawyżają o 20-30 pp
  (`docs/sofa/evidence/tennis_aces_opponent_2026-10-17.md`, sprawdzian
  `T-TENNIS-SERVE-MARKET-LINE`).
- `epochs.FOOTBALL_CLOSENESS_STRETCH_FROM_UTC` (**wyłączony**, `None`;
  2026-10-21): człon "wyrównania meczu" - centrum `cards_points_for` /
  `cards_points_total` x exp(g1 |s| + g2 s^2) (kartki najwięcej w meczu
  wyrównanym, mniej gdy jest rozstrzygnięty), `shots_total` /
  `shots_1h_total` x exp(g1 |s|) (więcej strzałów w meczu nierównym); s =
  oczekiwana różnica goli gospodarza (|s| i s^2 są takie same dla obu stron),
  po GAME_STATE, venue prior i rozciągnięciu liczników (beta GAME_STATE
  zostaje, g dopasowane na nią). `bet.sofa.closeness_stretch`,
  `config/sofa_closeness_stretch.json` (`scripts/sofa/fit_closeness_stretch.py`),
  notatka `CLOSENESS_STRETCH`, znacznik `closeness_rule`, replay
  `calibrate_from_cache.py --closeness-stretch` (`prepare_refit.py
  rebuild-cache-rows --closeness-stretch`; refit po włączeniu musi go
  nieść - `install` odmawia bez flagi, tak samo dla `--player-coverage`
  przy `FOOTBALL_PLAYER_COVERAGE`; CONFIG.md, strażnik przełączników replayu). Łączniki kartek (`both_over_` / `handicap_` / `most_cards_points`)
  czytają centra stron, więc też się ruszają. Faule, sumy rożnych, dyspersja
  zależna od |s| - zmierzone, nie włączone
  (`docs/sofa/evidence/football_closeness_stretch_2026-10-21.md`).
- `epochs.CARDS_CLOSENESS_OFF_FROM_UTC` (**2026-11-10 00:00Z**; operator
  2026-11-09, reguła z 11-06 „lepsze od obecnego”): od tej chwili człon
  wyrównania meczu działa tylko na `shots_total` / `shots_1h_total`;
  `cards_points_for` / `cards_points_total` i połowy kartek (centrum strony
  bierze człon pełnego meczu) zostają przy GAME_STATE i sędzim
  (`closeness_stretch.for_day`). Na każdej rozliczonej linii kartek
  Superbetu 10-21..11-08 wykładnik członu na żywym centrum wynosi −0,2
  (zainstalowane 1; przedział wyklucza 1 w obu połowach okna), symulacja
  bez członu: log-loss p −36e-4, kalibracja wydrukowanych −3,0 → −2,7 pp.
  UNDER kartek dalej przeszacowuje (~−5,6 pp): od 10-21 dryfuje poziom samych
  kartek (1,00 → 1,08 × centrum) - otwarte. Znacznik `cards_closeness_rule`
  (`rebuild_plan` przelicza SHEET bez niego), replay
  `calibrate_from_cache.py --cards-closeness-off` (`prepare_refit.py
  rebuild-cache-rows --cards-closeness-off`; `install` odmawia bez flagi).
  `docs/sofa/evidence/kartki_bez_closeness_2026-11-09.md`.
- `epochs.FOOTBALL_SAMPLE_WINDOW_FROM_UTC` (**2026-12-04 15:00Z**, operator przesunął w zbudowany dzień: „włączyć już dzisiaj”; 12-04 mieszany, księga „12-04 mieszany”, potem „od 12-05”): środek pięciu rodzin piłki (corners_1h_for, corners_2h_for, cards_points_for, shots_for, offsides_for) liczy się z własnego przepisu `config/sofa_football_sample_window.json` (`bet.sofa.sample_window`): okno N meczów, półokres wag świeżości, K ściągania do statycznego priora SHEET i waga ratingu W. Od **2026-12-05 00:00Z** dochodzi `fouls_1h_total` (N 40, półokres 10, K 8, W 0,3) z własnym `from_utc` - rodzina dopisana później działa dopiero od swojego dnia i zegara budowy, nigdy w zbudowanym dniu (`WindowCell.in_force`); pomiar po poprawce feedu fauli: czyste okno −27,0 [−44,1; −10,5], hold-out −13,3 [−24,6; −2,8] (`trends_football.md` sekcja 10). Pozostałe rodziny fauli przepisu nie dostały; sama poprawka feedu usunęła zawyżenie fauli (mecz +1,33 → +0,13 na mecz) i obietnicę ponad wynik przy ≥ 0,70. SAMPLES zapisuje dłuższe okno (`window_metrics`), a bramki CONFIDENCE dalej czytają najnowsze 10. Znacznik `sample_window_rule`; `rebuild_plan` przelicza SAMPLES / SHEET otwartych meczów, w których wiersz rodziny go nie ma (krok 1d; decyzja po wierszu - nieoznaczony wiersz rodziny z długim oknem przy próbce bez okna wymusza ponowne SAMPLES, nawet gdy inny wiersz meczu ma znacznik). Refit tego nie odtwarza (`prepare_refit.py` ostrzega). Pomiar (czyste okno 10-17..12-03, log score na 1000 wierszy, wszystkie przedziały poniżej zera): `docs/sofa/evidence/statystyka_2026-12-04/trends_football.md` sekcja 9.
- `epochs.FOOTBALL_FORM_TABLE_FROM_UTC` (**2026-11-07 00:00Z**, per rodzina; koordynator 2026-11-06, operator przesunął z 11-09): krok ratingu goli x1,25 i tabela sezonu (w 0,341) przesuwająca centra `goals_for` / `goals_1h_for` (`football_rating.enable_form_table`). Przez `FootballForecast.supremacy` sięga też wyrównania meczu, GAME_STATE i rozciągnięć. SHEET liczy więc dwie książki ratingu (bez tabeli i z nią) i wycenia każdy mecz piłki dwa razy (`merge_form_table_rows`). Wiersz rodziny z `epochs.FOOTBALL_FORM_TABLE_FAMILIES` (35 `market|DIR`) bierze wiersz z przebiegu z tabelą, każdy inny z przebiegu bez niej. Pole wiersza `form_table_p` („table” / „no_table”), znacznik `form_table_rule` = `form_table_v2_per_family` (`rebuild_plan` przelicza SHEET bez niego). Kartki, `goals_for`, `goals_1h_for` i `most_*` zostają bez tabeli: log-loss lepszy, dryf gorszy, czyli niedopasowanie krzywej do p. Krzywe: `config/sofa_confidence_calibration.next.2026-11-07.json`. Replay: `calibrate_from_cache.py --form-table-per-family` (`prepare_refit.py` wymaga go przy włączonym przełączniku). Pomiar i bramka: `docs/sofa/evidence/refit_replay_2026-11-05.md` sekcja 12.
- Bety B1 dopasowano ponownie na żywym centrum (z B2 i wagą B14),
  zainstalowane 2026-10-13 20:57Z (df5323ea): `corners_for` 0,129 -> 0,0986,
  `shots_for` 0,0974 -> 0,0506, `cards_points_for` -0,0845 -> -0,0664,
  `fouls_for` bez zmian (refit +0,000031 gorzej).
- **Refit 2026-10-14** (zainstalowany 05:31Z, `CONFIG.md` 7.7, raport
  `docs/sofa/history/RAPORT_NOC_2026-10-13_14.md`) zastąpił refit z 10-13:
  ten sam replay plus B15, łączniki i zawodnicy ze startów. Od 2026-10-14
  05:45Z `epochs.SAMPLE_OPPONENT_CORRECTION_FROM_UTC` (B15 z A5,
  `bet.sofa.opponent_correction`): próbka strony w piłce przeskalowana do
  neutralnego rywala (`x / def(rywala)`, Maher 1982) i do domeny ligowej
  dzisiejszego meczu przed środkiem SHEET-a (gole i zawodnicy bez korekty);
  wiersz niesie `corrected_sample` i `opponent_rule`, a bramki kształtu i
  `MODEL_ABOVE_OWN_SAMPLE` w CONFIDENCE czytają skorygowane wartości.
  Historia: log-loss po kalibracji lepszy na 12 z 18 rynków rożnych /
  strzałów / fauli z przedziałem poniżej zera, żaden gorszy; w parach
  ponadligowych 3-4 razy więcej. Replay: `calibrate_from_cache.py
  --opponent-correction` (z `--football-rating`). Rebuild uruchamia SHEET
  ponownie, gdy wiersz piłki nie ma `opponent_rule`. SAMPLES zapisuje
  `opponent_id` dopiero od wieczora 2026-10-13 - starsza próbka nie jest
  korygowana, więc B15 działa od SAMPLES dnia 10-14
  (`docs/sofa/evidence/sample_opponent_correction_2026-10-13.md`).
- `K_CENTRE` po reficie: 15 (tenis 8, piłka 15).
- Znaczniki wiersza (od 2026-10-14, poprawka): SHEET stempluje każdy z tych
  sześciu przełączników na wierszach, których dotyczy, gdy jest włączony
  (`epochs.*_MARKER`): piłka - `game_state_rule`, `rated_scope_rule`,
  `venue_prior_rule`, `season_phase_rule`, `rating_weight_rule`; tenis -
  `tennis_set_rule` (tylko na `TENNIS_RATING_PRICES`, jak w SHEET). Wyłączony
  przełącznik: pola nie ma. Przebudowa (`rebuild_plan.audit_sheet_stale`) sama
  puszcza SHEET, gdy przełącznik jest włączony dla dnia i zegara, a wiersz
  piłki (tenisa) nie ma znacznika; arkusz bez piłki (tenisa) nie puszcza SHEET
  w kółko. Dzień < 10-13 i 10-13 przed 18:10Z zostają przy swoim arkuszu.
- Odcisk configu (`config_sha`, `bet.sofa.sheet_config.fingerprint`): skrót
  plików dopasowanych, które czyta SHEET (stałe, bazy lig, reliability, rating
  tenisa, dyspersja, korelacje stron, tabele game state / fazy sezonu / wagi
  ratingu) na każdym wierszu. Inny niż pliki teraz: przebudowa pisze notkę
  `CONFIG_CHANGED`, ale SHEET **nie** puszcza (instalacja nie ma daty, a nigdy
  nie wchodzi w zbudowany dzień bez zgody operatora - wtedy
  `run_pipeline.py --only SHEET` ręcznie). Krzywe historii czyta CONFIDENCE
  przy każdej przebudowie, więc ich refit nie potrzebuje znacznika.

### 7.1b Rating tenisowy (od 2026-10-01)

`config/tennis_rating.json` (`fit_tennis_rating.py --cut <d>`, między dniami):
8 cech plus wyraz wolny, osobno dla ITF / CH / TOUR, w tym `dhigh` i `dtour`
(udział meczów zawodnika powyżej ITF / w tourze) — jedna pula Elo dla
wszystkich poziomów przeszacowywała zawodnika z niższego poziomu o 3–24 pp.
Refit 2026-09-30 po backfillu (cut 2026-10-01, 239 315 meczów): poza próbą
09-17..30 Brier 0,1948 → 0,1884, TOUR 0,2055 → 0,1855. Rynki `games_total`,
`games_won_for`, `sets_total`, `handicap_games`:
`p_central = 0,25·rating + 0,75·market_p` (notka `TENNIS_RATING`: "blended
0.25 with market_p"; w epoce stats-only cena nie wchodzi, a wiersze wyceniane
samym ratingiem - `games_won_for`, `handicap_games`, `most_games` pod
`TENNIS_RATING_PRICES`, rynki setów pod `TENNIS_SET_RATING_PRICES` - mają w
notce "p_central is the rating alone, no price (<przełącznik>)"). Dla TOUR i
CH tabela podobnych meczów pomija mecze rozstrzygnięte super-tie-breakiem
(liczonym jako 1 gem trzeciego seta; 5,1% meczów, prawie wyłącznie ITF).

**Model punktowy tenisa (od 2026-11-06 00:00Z, `epochs.TENNIS_POINT_MODEL_FROM_UTC`,
operator 2026-11-05).** Wiersze tenisa 20 rynków
`epochs.TENNIS_POINT_MODEL_MARKETS` - gemy w secie (`games_set1_total`,
`games_set2_total`) oraz asy / podwójne błędy / punkty serwisowe (mecz, set 1,
set 2; zawodnik `_for` i suma `_total`) - biorą `p_central` i środek z modelu
punktowego „od dołu" (`bet.sofa.tennis_point_model` przez
`bet.sofa.tennis_point_sheet`): prognoza na moment startu z historii
singli w cache (bez zaglądania w przyszłość, mecz nigdy nie uczy własnej
prognozy), 4 000 symulacji z ziarnem = id meczu, notka `TENNIS_POINT_MODEL`,
znacznik wiersza `tennis_point_model_rule` (rebuild_plan sam powtarza SHEET,
gdy wiersz go nie ma). Mecz do trzech wygranych setów albo bez id zawodnika =
`NOT_RATED` - nigdy powrót do starego estymatora. `games_total` i
`games_won_for` zostają przy dotychczasowym (model nie był lepszy). Pomiar:
`docs/sofa/evidence/tennis_point_model_2026-11-05.md`; krzywe i wynik
odtworzenia - rozdział 10.

**Format decydującego seta per runda (od 2026-12-05 00:00Z,
`epochs.TENNIS_ITF_DECIDER_FROM_UTC`, przebieg „statystyka najpierw"
2026-12-04).** Księga formatów modelu punktowego
(`tennis_point_model.DeciderBook`) decydowała, czy trzeci set to super
tie-break, większością wcześniejszych trzysetówek turnieju - a tydzień ITF
(jeden `uniqueTournament`) miesza kwalifikacje (98% super tie-break) z drabinką
główną (~99% pełny set). Pod przełącznikiem klucz to (turniej, kwalifikacje):
kwalifikacje = `roundInfo.name == "Qualifications"` albo „qualif" w nazwie
turnieju (`tennis_point_model.is_qualifying`; fixture: `round_name` /
`competition_name` z 02_fixtures.json); poniżej 3 trzysetówek klucza decyduje
większość puli as-of (poziom, płeć, kwalifikacje) od 20 trzysetówek, inaczej
pełny set. Na historii (walk-forward, test 06-01..12-04): bias sumy gemów ITF
+0,71 / +0,65 -> +0,17 (M / K), log score sumy gemów -0,0526 [-0,0571,
-0,0485]; CH / TOUR / UTR bez zmian. Na kluczach live (gemy w secie 1 / 2,
handicapy setowe) ruch p ITF to tylko szum Monte Carlo - wartość to warunek
wstępny sumy gemów z modelu punktowego (własne krzywe wymagają zgody
operatora). Znacznik wiersza `tennis_decider_rule` na każdym wierszu tenisa
(tylko razem z modelem punktowym; rebuild_plan powtarza SHEET, gdy go brak).
Bez refitu: krzywe punktowe dopasowane bez reguły
(`fit_tennis_point_curves.py --decider-by-round` ją odtwarza). Pomiar:
`docs/sofa/evidence/statystyka_2026-12-04/tennis_itf.md`.

**Skurczenie środka zawodnika (przełącznik `epochs.PLAYER_CENTRE_SHRINK_FROM_UTC`,
od **2026-12-08 00:00Z**; pomiar i refit 2026-12-07).** Środek rynku zawodnika to
surowa średnia jego ~8 występów (`NO_PRIOR`) albo - dla rynków udziału - środek
modelu udziału. Pod przełącznikiem rynek z listy
`PLAYER_CENTRE_SHRINK_MARKETS` (tylko player_tackles_for: K 3, pula 1,3652)
dostaje środek (n · średnia + K · pula) / (n + K) (`bet.sofa.player_centre_shrink`),
wiersz niesie `player_shrink_rule`, rebuild_plan przelicza otwarte mecze bez
niego (SHEET `--event-ids`), replay ma flagę `--player-centre-shrink` (refit
musi ją podać, dopóki przełącznik działa). Krzywe player_tackles_for to refit
ograniczony do klucza, w `config/sofa_confidence_calibration.next.2026-12-08.json`
(druga runda A/B, na wierszach oczyszczonych z cienkiego feedu odbiorów -
przeszła; pierwsza nie) - szczegóły: `docs/sofa/history/REFIT_ZAWODNICY_2026-12-07.md`.
Odbiory zawodnika z meczu, w którym drużynowy payload ma `totalTackle` bez
`wonTacklePercent` (`metrics.OWN_FEED_MARKER`), nie są liczbą
(ZERO_NOT_RECORDED): poza próbkami, replayem i rozliczeniem (poprawka 2026-12-07). player_fouls_for nie jest na
liście: jego środek na żywo to model udziału, którego skurczona średnia nie
poprawia.

**Jointy strzałów, fauli i spalonych ze środków brzegowych (przełącznik
`epochs.DERIVED_MARGINAL_CENTRES_V2_FROM_UTC`, od **2026-12-10 00:00Z**; tor A
H2, zgoda operatora 2026-12-09).** `both_over_` / `most_` / `handicap_` baz
shots_for, fouls_for, offsides_for brały średnią i wariancję **surowej**
próbki 10 meczów stron (decyzja z 10-07, nigdy niezmierzona). Pod
przełącznikiem joint czyta środki wierszy brzegowych obu stron (strona bez
drabinki Superbetu - formuła SHEET, `DERIVED_SHEET_MARGINS`), tak jak jointy
goli / rożnych / celnych / kartek od 10-07
(`epochs.derived_marginal_centres_metrics`). Pomiar na roku historii
(`docs/sofa/evidence/tor_a_reszty_srodka_2026-12-09.md`, H2): log loss linii na
hold-oucie ×1e3 strzały -57,77 [-67,04; -48,28], faule -23,01 [-28,73; -17,62],
spalone -16,30 [-21,26; -12,23]. Wiersz niesie `joint_centres_rule`,
rebuild_plan przelicza otwarte mecze bez niego (krok 1g, SHEET `--event-ids`),
replay: `calibrate_from_cache --derived shots,fouls,offsides` (refit musi to
podać, dopóki przełącznik działa; `prepare_refit` ostrzega), krzywe:
`fit_joint_curves.py --replayed-rows`. Krzywe tych jointów to refit ograniczony
do kluczy w `config/sofa_confidence_calibration.next.2026-12-10.json` -
szczegóły: `docs/sofa/history/TOR_A_H2_PRZELACZNIK_2026-12-09.md`. Ewidencja
linii tych kluczy nie startuje od nowa (tylko obniża).

**Format decydującego seta w sumie gemów i gemach gracza (przełącznik
`epochs.TENNIS_GAMES_DECIDER_FORMAT_FROM_UTC`, od **2026-12-05 00:00Z** razem z
A0, którego flagę kwalifikacji czyta; przebieg „statystyka najpierw" 2026-12-04).** SHEET
liczył decydujący set tak, jak go zagrano: super tie-break jako 1 gem, pełny
trzeci set jako jego 7-13 gemów - niezależnie od formatu wycenianego meczu.
Próba meczu drabinki ITF mieszała trzysetówki kwalifikacji z drabinkowymi,
statyczny prior tieru i sąsiedzi ratingu też, więc środek drabinki ITF M
wychodził o -0,82 gema za nisko, a kwalifikacji o +1,08 za wysoko. Pod
przełącznikiem (`bet.sofa.tennis_games_decider`) każdy decydujący set jest
mieszanką z q = szansą as of, że set decydujący TEGO meczu to super tie-break
(reguła AM z `tennis_itf.md`: q = (MTB klucza + 2 q puli) / (n klucza + 2),
klucz (turniej, kwalifikacje), pula (tier, płeć, kwalifikacje), trzysetówki
historii ratingu sprzed dnia): w próbie `games_total` (średnia i rozrzut
środka; pola `sample_*` wiersza i trafienia zostają jak zagrano), w priorze
tieru (udziały formatów jego własnej populacji, `PRIOR_POPULATION`) i w
sąsiadach ratingu dla `games_total` i `games_won_for` (pozostałe rynki bez
zmian). Znacznik `tennis_games_decider_rule` na każdym wierszu tenisa
`games_total` / `games_won_for`; rebuild_plan przelicza otwarte mecze tenisa
bez niego (SHEET `--event-ids`, bez SAMPLES). Na historii (walk-forward, test
06-01..12-04): log score sumy gemów -0,0249 [-0,0260; -0,0236] (47 699
meczów), gemy gracza -0,0316 [-0,0332; -0,0301], żaden tier gorszy z
przedziałem nad zerem; na liniach Superbetu ~0. Twarda wersja (flaga A0
zamiast q) odpadła dla `games_won_for` - nie jest zakodowana. Bez refitu;
`calibrate_from_cache` jeszcze nie odtwarza reguły (ostrzega, `prepare_refit`
też). Test w przód `T-TENNIS-GAMES-DECIDER-FORWARD` (PROPOSED). Pomiar:
`docs/sofa/evidence/statystyka_2026-12-04/tennis_games.md`.

**Handicap gemów w secie z modelu punktowego (od 2026-11-06 17:30Z według
zegara budowy - operator przesunął z 11-07 00:00Z do zbudowanego dnia,
11-06 mieszany; `epochs.TENNIS_HANDICAP_POINT_MODEL_FROM_UTC`, operator 2026-11-06:
„instaluj to, co lepsze od obecnego estymatora; ceny nie pobijemy").**
`handicap_games_won_set1` / `_set2` dołączają do zakresu modelu punktowego
(`epochs.tennis_point_markets`): „X (linia)" wygrywa, gdy przewaga gemów X w
tym secie przekracza -linię (set rozegrany; push nie jest wygraną i nie wchodzi
do udziału; tylko strona OVER - każdy zawodnik ma własny szczebel), liczone na
tych samych symulacjach (`bet.sofa.tennis_handicap_point`). To wiersze
pochodne: `derived.price_derived_rungs` bierze p z modelu przez `rating_p`
(`run_sheet._point_model_rating_p`, notatka `TENNIS_POINT_MODEL: p ...`);
bez p modelu wiersz jest NOT_RATED, nigdy z łącznego rozkładu prób. Znacznik wiersza `tennis_handicap_point_model_rule` (rebuild_plan
powtarza SHEET). Wcześniej czytali je sąsiedzi ratingu
(`TENNIS_SET_HANDICAP_NEIGHBOURS`). Pełny `handicap_games` zostaje na
ratingu: na odłożonej próbie Brier lepszy punktowo, ale kalibracja >= 0,70 po
krzywej -8,0 pp wobec -6,8 pp obecnego łańcucha (gorzej o więcej niż 1 pp).
Pomiar: `docs/sofa/evidence/tennis_handicap_point_model_2026-11-06.md`.

**Symulator piłki minuta po minucie (od 2026-11-06 17:30Z,
`epochs.FOOTBALL_SIM_FROM_UTC`, operator 2026-11-06; przeniesione przez
operatora z 11-07 do zbudowanego dnia - 11-06 mieszany, grupa ledgera
„11-06 mieszany"; przebudowa po 17:30Z sama czyta OFFER ponownie i powtarza
SHEET).** Rynki „ścieżki", których
SHEET dotąd nie wyceniał - `epochs.FOOTBALL_SIM_MARKETS`: do przerwy / koniec
meczu (`htft`), wynik 1. i 2. połowy, połowa z większą liczbą goli, drużyna
strzeli w obu połowach, obie strzelą w połowach / w którejkolwiek połowie,
pierwszy gol 1. połowy, gole w 1. i 2. połowie (`half_goals_combo`, linie
0.5-3.5). OFFER je mapuje (`bet.sofa.football_sim_markets`, dokładne nazwy
Superbetu), SETTLE rozlicza z wyniku po 90 minutach z doliczonym czasem i z
`period1` (pierwszy gol 1. połowy z incydentów tylko, gdy w niej strzeliły obie
strony; dane sprzeczne lub niepełne = odmowa, nigdy domysł), SHEET bierze
`p_central` z `bet.sofa.football_sim` (`bet.sofa.football_sim_sheet`: 4 000
symulacji z ziarnem = id meczu na centrach goli i kartek czystego ratingu,
stałe `config/sofa_football_sim_params.json`). Wiersze tylko z ratingu - bez
próbki, nigdy w builderze; znacznik `football_sim_rule` (rebuild_plan sam
powtarza SHEET), notka `FOOTBALL_SIM`, `UNFITTED_CONSTANTS`. Przedziały minutowe
i dokładny wynik połowy nie są wpięte (rozliczenie niepewne / lista
niepełna). Pomiar i odłożona próba:
`docs/sofa/evidence/football_sim_wiring_2026-11-06.md`; krzywe - rozdział 10.

**Gotowe zdania Superbetu (od 2026-12-25 12:30Z, polecenie operatora z 2026-12-25;
12-25 mieszany, potem „od 12-26").** Dwie rodziny, każda z własnymi krzywymi i
własnymi dowodami z linii (`bet.sofa.statement_curves`):

- `epochs.FOOTBALL_CORNER_COMBOS` (`bet.sofa.football_corner_combos`): gole +
  rożne w jednym zdaniu ze średnikiem, np. „Powyżej 1.5 gola w meczu; Powyżej
  7.5 rzutów rożnych". To **jeden kurs Superbetu**, nie iloczyn, i nigdy nie
  wchodzi do buildera. Siedem kształtów (suma meczu, suma drużyny, drużyna i
  więcej rożnych, drużyna wygra / wygra obie połowy / będzie prowadzić i więcej
  rożnych, drużyna strzeli, wygra i wykona powyżej). Zdanie czytane w całości
  albo wcale; każda część musi dotyczyć tej samej drużyny. SHEET: udział
  symulowanych meczów (gole i rożne losowane razem), w których zachodzi całe
  zdanie; bez środka goli lub rożnych połów - brak wiersza. SETTLE: gole i rożne
  z 90 minut; prowadzenie z kolejności goli.
- `epochs.TENNIS_AFTER_GAMES` (`bet.sofa.tennis_after_games`): „1. / 2. set - 1X2
  po 2 / 4 / 6 gemach". SHEET: utrzymania serwisu z modelu punktowego. SETTLE:
  `/point-by-point` (jedno zapytanie na mecz z takim wierszem; pusta odpowiedź w
  ciągu 72 h nie jest zapamiętywana).

Znaczniki `football_corner_combo_rule` / `tennis_after_games_rule`; przebudowa
sama czyta OFFER i SHEET ponownie po włączeniu. Krzywe:
`config/sofa_football_corner_combo_curves.json`,
`config/sofa_tennis_after_games_curves.json` (`fit_statement_curves.py`).
Pomiar: `docs/sofa/evidence/statement_markets_2026-12-25.md`.

**Kontekst terminarza w piłce (od 2026-11-09 11:30Z, `epochs.SCHEDULE_TERM_FROM_UTC`,
`schedule_term_v1`; przeniesione przez operatora z 11-10 00:00Z do zbudowanego dnia - grupy ledgera „11-09 mieszany”,
potem „od 11-10”).** Jedyny egzamin z góry (2026-11-09, spec `87a5087f`,
`docs/sofa/evidence/schedule_context_exam_log.md`, reguła (c), Holm K = 4) zaliczyła tylko grupa
`football_result`: Delta Briera 1X2 −0,000223 [−0,000340; −0,000101]. Gole (licznikowe), zwycięzca tenisa i
gemy / sety tenisa - niezaliczone; rożne, strzały, kartki / faule, spalone i serwis tenisa odpadły na bramkach
zgłoszenia. Na żywo (`bet.sofa.schedule_term`, `run_sheet.schedule_term_rows`): dla wierszy
`epochs.SCHEDULE_TERM_MARKETS` (1X2, DNB, podwójna szansa, rynki wyniku, pierwszy gol, rynki symulatora poza
czterema kluczami progu 0,60) czyste środki goli ratingu x exp(t); t = człony własne i rywala: odpoczynek
(R1 < 3,5 dnia, R2 3,5-5,5, R4 8,5-20,5 po przerwie reprezentacyjnej lub nie, R5 >= 20,5 zima / inne; R3
odniesienie), mecz pucharowy kontynentalny 96 h przed / po, dogrywka w 7 dniach, >= 4 mecze w 14 dniach
(`bet.sofa.schedule_features`), zamrożone współczynniki z rozwoju `config/sofa_schedule_terms.json` (nigdy
przefit na pełnej historii; stałe kalendarza w `unfitted_constants`). Reprezentacje i strony bez pokrycia
kalendarza: t = 0. Liczniki, stan gry, punkty kartek i próbki - bez poprawki. Wiersz niesie `schedule_term` i
`p_central_no_schedule_term` (cień odwrócony; do nóg CONFIDENCE i `07_settled.json`, nie do
`sofa_settled_row` - migracja wymaga zgody), znacznik `schedule_term_rule` (rebuild_plan powtarza SHEET).
Krzywe: `config/sofa_confidence_calibration.next.2026-11-09.json` (138 kluczy przefitowanych z
`--schedule-term` na kopii bazy; `draw_no_bet|UNDER` i `result_or_over@2@5.5|OVER` usunięte - nie
przechodzą bramki z poprawką ani bez niej; bez krzywej i bez puli: ich nogi czytają własne rozliczone linie
(Wilson) albo `NO_LINE_EVIDENCE`; operator 11-09; `staged_change.removed_keys`) i `config/sofa_football_sim_curves.next.2026-11-09.json`. Notka „kontekst
terminarza w modelu (t = ...)” na PDF / HTML / w dossier - tylko wyświetlanie. Test na przyszłość
`T-SCHEDULE-TERM-FORWARD` (reguła wycofania z pre-rejestracji). Raport:
`docs/sofa/evidence/schedule_context_2026-11-09.md`.

### 7.1c Pakiety modelowe (zainstalowane 2026-10-08 23:42Z, WŁĄCZONE od 2026-10-09 00:00Z; poza `CARDS_CORRELATION`)

Cztery pakiety zmierzone poza próbą na historii (raporty w
`docs/sofa/evidence/`) są wpięte w kod za przełącznikami w `bet.sofa.epochs`.
Refit z ich flagami zainstalowano 2026-10-08 23:42Z (commity 5330f357 i
fdbe0aae - nowa epoka porównywalności); `COUNT_DISPERSION`, `PER_MARKET_K` i
`TENNIS_SCOPED_TABLE` są **WŁĄCZONE od 2026-10-09 00:00Z** (liczy się dzień
budowany ORAZ zegar budowy; dzień < 10-09 to stary estymator i nie
przebudowuje się go). `CARDS_CORRELATION_FROM_UTC` zostaje `None` (krzywe
jointów kartek nie są czytane, dopóki `DERIVED_CURVES_FROM_UTC` jest `None`) -
czeka na operatora; wiersz nie ma wtedy `cards_rule`. Przebudowa dnia >= 10-09
(`rebuild_plan.py`) sama puszcza SHEET na arkuszu bez znacznika reguły.
Podgląd na danych z 2026-10-07: drukowane nogi 572 -> 634 (piłka 251 -> 269,
tenis 321 -> 365; 47 z 113 nowych to `games_won_for` UNDER), buildery 11 -> 8.
Dowody wyceny (offsety i limity pasm kursu w
`config/sofa_superbet_line_evidence.json`) dopasowano do STARYCH krzywych;
stosuje się je do nowych, dopóki `refresh_line_evidence.py` ich nie przefituje -
pierwsze poranki bywają zaszumione dla przeszacowanych rodzin (`games_won_for`
UNDER prawdopodobnie zaniżone, `goals_total` / `corners_total` możliwe
podwójne liczenie, ostrożnie).

| pakiet | przełącznik | co zmienia | znacznik wiersza | replay |
|---|---|---|---|---|
| dyspersja liczników (ON od 2026-10-09 00:00Z) | `COUNT_DISPERSION_FROM_UTC` | rozrzut piłkarskich liczników z alfy dopasowanej na historii (NB na rozgrywki, `config/sofa_count_dispersion.json`; `shots_total`: normalny z wariancją łączoną) zamiast wariancji z 8-10 meczów; log-loss lepszy na 52/52 rynków (−3,8 gole, −4,1 rożne, −5,7 strzały celne, ×1e-3) | `dispersion_rule` | `--count-dispersion` |
| tabela tenisowa (ON od 2026-10-09 00:00Z) | `TENNIS_SCOPED_TABLE_FROM_UTC` | sąsiedzi ratingu z komórki tier × płeć (tier, potem tabela wspólna, gdy komórka ma < 1200 wyników) i start ratingu `lp_t`; `games_total` −81e-4 [−90; −74] | `tennis_table_rule` | `--tennis-scoped-table`, `fit_tennis_rating.py --tier-start` |
| korelacja kartek (**włączona od 2026-10-21 00:00Z** razem z `DERIVED_CURVES_FROM_UTC`, `DERIVED_SHEET_MARGINS_FROM_UTC`, `DERIVED_SAMPLE_GATES_FROM_UTC` - operator 2026-10-21: "wszystkie rynki") | `CARDS_CORRELATION_FROM_UTC` | jointy kartek z korelacją stron +0,126 (dziś: niezależne); `both_over` +0,0016, `handicap` +0,0028, `most` +0,0011 | `cards_rule` | `--cards-correlation` |
| K na rynek (ON od 2026-10-09 00:00Z) | `PER_MARKET_K_FROM_UTC` | `K_CENTRE.by_market.football` (kartki drużyny 25, faule suma 2, strzały drużyny 8, strzały suma 5; gole zostają 15); sumy meczu −6,4e-4 | `k_rule` | `--per-market-k` |

Odrzucone w tym samym przeglądzie (zob. "Zmierzone i odrzucone" w
`CLAUDE.md`): hierarchiczny Empirical Bayes, kopuła t, Dixon-Coles i
bivariate Poisson, ZINB / rodziny empiryczne, kalibracja beta / izotoniczna,
dolny przedział na `p`, hierarchia nawierzchni i model serve/return w tenisie.
Otwarte: korelacja strzałów celnych (pomiar −0,107 vs config −0,003) i rożnych
(docstring −0,279 vs reszta około −0,23); sędzia dla kartek (dane o sędzi są w
856 z 460 tys. meczów - za mało). Przegląd literatury:
`docs/sofa/evidence/LITERATURA_2026-10-08.md`.

### 7.2 Trzy rzeczy, które wyglądają na usterkę i nią nie są

1. `centre` to średnia **po skurczeniu** ku bazie ligowej. Porównanie jej
   z surową średnią próbki zawsze pokaże „rozjazd" — to `K_CENTRE` przy pracy.
2. `ladder_centre` / `ladder_sigma` opisują **drabinę bukmachera**, nie nasz
   rozkład. `ladder_sigma` rzędu 0,003 jest normalne.
3. Tenis (`sets_total`, `games_won_for`, `games_won_set{1,2,3}_for`) używa
   częstości empirycznej. Gdy szczebel ma drabinę Superbetu, ściąganie
   (`K_TENNIS_LADDER_CENTRE`) odbywa się **na prawdopodobieństwie**:
   `p = w·trafienia/n + (1−w)·market_p`, `w = n/(n+30)` — więc `p_central`
   zawsze leży między próbką a ceną (od 2026-09-23; przesuwanie próbki na
   środek drabiny traktowało medianę jak średnią i przestrzelało obie
   wielkości). Bez drabiny i bez przesunięcia `p_central` **równa się**
   trafieniom w próbce. Piłka idzie przez ujemny
   dwumianowy i różnić się **musi**; rozjazd powyżej ~15 pp znaczy, że pracuje
   baza ligowa, a nie drużyna — `n/(n+25)` mówi, ile naprawdę waży próbka.

### 7.3 Bramka drabiny

Szczebel bez mierzalnej drabiny nie może zostać `VALUE` — zostaje `LEAN`
z zapisanym powodem. Kontrola jest **bezskalowa**: porównuje rozrzut naszego
rozkładu z rozrzutem drabiny jako **stosunek**
(`MIN_SPREAD_RATIO = 0.5`, `MAX_SPREAD_RATIO = 2.0`), bo pasmo na wartości
bezwzględnej odpala się na wielkości próbki, nie na błędzie.

Notki, które to zapisują (realne liczności z 2026-09-21):
`NO_LADDER_CHECK` (72), `ONE_SIDED_LADDER` (72),
`LADDER_SPREAD_DISAGREES` (39), `LADDER_DISAGREES` (25),
`NO_PRICE_ANCHOR` (28), `PRICE_GAP` (1394), `UNREACHABLE_BAR` (706).

`UNREACHABLE_BAR` to osobna, uczciwa informacja: przy tej cenie i tym `n`
**żadna** próbka nie zrobiłaby z wiersza VALUE, bo `p` jest ograniczone przez
`P_CEILING` (`bar_is_unreachable`). Dotyczyło to 21% wycenionych wierszy piłki.

### 7.4 Rynki pochodne — obie strony naraz

`src/bet/sofa/derived.py` + `joint.py` wyceniają to, czego nie umie żaden
rozkład brzegowy: `both_over_<metric>` („każda z drużyn powyżej X"),
`most_<metric>` („najwięcej kartek"), `handicap_<metric>`.

Zależność jest **zmierzona, nie założona**: korelacja per metryka
w `config/sofa_side_correlations.json` (rożne **−0.279**, strzały **−0.439**
na 926 meczach). Niezależność zawyża P(obie powyżej) o ~9% względnych
i zawsze w stronę, która sprawia, że „tak" wygląda tanio. Konstrukcja: kopuła
gaussowska nad dwoma rozkładami brzegowymi (Poisson, gdy wariancja ≤ średnia;
ujemny dwumianowy, gdy większa), z parametrem rozwiązanym tak, by
*obserwowana* korelacja złożenia równała się zmierzonej.

Ograniczenie podane wprost: rynki porównawcze **nie mają drabiny**, więc przy
działającej bramce drabiny nie mogą dziś trafić do kuponu. To sufit, nie błąd.
Notki: `DERIVED` (1002), `MARKET_MARGINAL_JOINT`, `NO_MARKET_MARGINAL`,
`NO_MARKET_MARGINAL_CHECK`, `MARGINAL_DISAGREEMENT`.

**Od 2026-10-28 00:00Z** (`epochs.JOINT_FILLED_SIDE_CHAIN`, przegląd pewności
10-27): strona łącznika bez drabiny Superbetu (notka `SHEET_MARGIN`) dostaje
cały łańcuch centrum swojego wiersza brzegowego - korekta rywala, prior
miejsca, GAME_STATE, rozciągnięcia, sędzia, faza sezonu
(`bet.sofa.centre_chain`), tak jak replay, na którym dopasowano krzywe
łączników. Notka `JOINT_SIDE_CHAIN`. Wcześniej taka strona miała samo
`sample_centre` (np. 10-26 kartki Lyonu: 1.67 zamiast ~1.58). Zmierzone na
naszych dniach 10-21..10-26 neutralnie - poprawka spójności, nie przewaga.

Tenis: handicap gemów w secie (`handicap_games_won_set1/_set2`) **od
2026-10-28** czyta wyniki setów sąsiadów ratingu (`tennis_rating.read_set_handicap`,
`epochs.TENNIS_SET_HANDICAP_NEIGHBOURS`, notka `SET_HANDICAP_NEIGHBOURS`),
nie niezależny łącznik gemów obu graczy (rho 0 dawało remis w secie 0.256 przy
realnym 0.0002; +1.5: 0.747 zamiast 0.574). Raport:
`docs/sofa/history/PRZEGLAD_PEWNOSCI_2026-10-27.md`.

### 7.4a Rynki zawodnicze — podmiotem jest człowiek

Dwie rodziny, które wyglądają podobnie i podobne **nie są**.

**Tenis — `games_won_set{1,2,3}_for`.** „1. set - Kenta Kawada liczba gemów".
Zawodnik w tenisie zawsze był stroną, brakowało tylko metryki na **pojedynczy
set**; bez niej `_SUBJECT_IS_SCOPE` słusznie odrzucał te rynki, bo jedyne, co
mogłyby wtedy dostać, to próbka z całego meczu (to defekt F29). Źródłem nie
jest `/statistics` — `gamesWon` nie ma tam klucza per set i brakuje go na 35%
meczów — tylko **wynik setowy z listingu** (`homeScore.periodN`), czyli składnik
niezmiennika, który `check_identities` i tak już egzekwuje. Zero dodatkowych
zapytań.

Rynek jest **dwustronny** (poniżej/powyżej na każdym szczeblu), więc daje się
odvigować, przechodzi bramkę drabiny i **może trafić do kuponu**.
2026-09-22: 827 wycenionych rynków na 166 meczach tenisowych, wszystkie
wcześniej lądowały w `unmapped_markets`.

Rozkład jest bimodalny — dolina na 5 (4,4%), ściana na 6 (45,6%), zmierzone na
80 149 meczach z cache'u (`docs/sofa/evidence/games_won_per_set_distribution.md`)
— a Superbet stawia szczebel na 5,5, dokładnie na urwisku. Dlatego te trzy
metryki od pierwszego dnia liczą się z **częstości empirycznej**, nie z krzywej
normalnej. To jest F49 powtórzone o jeden set niżej.

**Piłka — `player_shots_for`, `player_shots_on_target_for`,
`player_assists_for`.** „Zawodnik - liczba strzałów". To trzecia oś obok
`*_total` i `*_for`: podmiot nie jest żadną ze stron, a próbką są **występy
jednego człowieka**. Źródło to `/event/{id}/lineups` — jedno zapytanie na mecz
historyczny obsługuje cały skład (alternatywa, `/player/{id}/statistics`, to
200 zapytań na jeden mecz). Pobierane **tylko** wtedy, gdy oferta faktycznie
niesie szczebel zawodniczy: 2026-09-22 dotyczyło to 4 z 182 meczów piłkarskich.

Trzy pułapki, każda zamknięta w kodzie:

- Zawodnik z ławki, który nie wszedł, ma w payloadzie `totalShots: 0` i **nie
  ma** `minutesPlayed`. To nie jest zero — Superbet taki zakład **zwraca**,
  nie rozlicza. Bramką wejścia jest `minutesPlayed`.
- `onTargetScoringAttempt` bywa **pominięte**, gdy wynosi zero (6 z 31
  grających w nagranym payloadzie). Zero bierzemy tylko wtedy, gdy zamyka się
  tożsamość `totalShots == celne + niecelne + zablokowane + słupek`
  (31/31 w nagranym payloadzie); gdy się nie zamyka — `INTERNAL_INCONSISTENT`.
- `totalOffside`, `fouls`, `totalTackle` i `interceptionWon` też bywają
  pominięte przy zerze (obecne u 9–50% grających). Od 2026-09-29 zero
  udowadnia **suma drużyny**: suma grających równała się statystyce drużyny
  z `/statistics` w 98,9% (spalone), 97,7% (faule), 98,0% (odbiory) i 97,9%
  (przechwyty) z ~1550 meczów-drużyn. Zero bierzemy tylko w meczu, w którym
  ta suma się domyka; w pozostałych 1–2% to luka. Stąd nowe metryki
  `player_offsides_for`, `player_fouls_for` („liczba popełnionych fauli”),
  `player_tackles_for` („liczba odbiorów”), `player_interceptions_for`.
  „Faule na zawodniku” (`wasFouled`) domykają się z faulami rywala tylko w
  58% - i nie muszą: faule rywala obejmują faule bez poszkodowanego (ręka),
  więc suma `wasFouled` drużyny leży 0-4 **poniżej** fauli rywala i nigdy
  powyżej. Od przełącznika **`FOOTBALL_PLAYER_PROPS_V2_FROM_UTC`**
  (`bet.sofa.epochs`, wyłączony - `None`; znacznik wiersza
  `player_props_v2_rule`) OFFER czyta „Zawodnik - liczba fauli na zawodniku”
  jako `player_fouls_drawn_for` (`market_mapper.PLAYER_PROPS_V2_NAMES`).
  Brak klucza = zero tylko w meczu-drużynie, w którym klucz w ogóle jest w
  składzie, a suma leży w [faule rywala - 4, faule rywala]
  (`players.OPPONENT_BOUND_MAX_SHORTFALL`, klucz `ZERO_PROVEN_BY_OPPONENT_KEY`;
  25 550 meczów-drużyn: niedobór 0,71 tam, gdzie Sofascore pisze zera, 0,58
  tam, gdzie je pomija - pominięte klucze niczego nie chowają; reguła trzyma
  w 99,6%). Próbka = jego starty, SHEET: średnia próbki i rozkład ujemny
  dwumianowy (`engine.NEGATIVE_BINOMIAL_METRICS`; log-loss NB − normalny
  −0,0211 [−0,0222; −0,0202] na historii), SETTLE jak każdy rynek
  zawodnika (zwrot dla niewychodzącego w składzie). Krzywej nie
  zainstalowano: CONFIDENCE daje `NO_LINE_EVIDENCE`, dopóki nie przybędzie
  rozliczonych linii; krzywa historyczna przeszła bramkę (holdout
  09-01..10-13: n 3008, luka +1,8 pp [+0,3; +3,3]) i czeka w
  `data/refit_player_props_v2_2026-10-21/` (`install_new_market_curves.py`
  grupa `player_props_v2`). Dowody:
  `docs/sofa/evidence/football_player_props_v2_2026-10-21.md`.
  „Odbiory na zawodniku” nie mają klucza.

**Pokrycie zawodników (`epochs.FOOTBALL_PLAYER_COVERAGE_FROM_UTC`, wyłączone
do decyzji sesji głównej; `docs/sofa/evidence/football_player_coverage_2026-10-21.md`).**
Trzy poprawki SAMPLES pod jednym przełącznikiem: (a) strzał w słupek jest już
policzony w `shotOffTarget`, więc zero celnych dowodzi tożsamość **bez**
`hitWoodwork` (`players.SHOTS_IDENTITY_PARTS`; 213 047 / 213 047 grających;
SETTLE czyta ją tak samo w dniu z przełącznikiem); (b) zawodnik z < 5 startami
w 10 ostatnich meczach drużyny dostaje próbkę z najnowszych ≤ 10 startów w 20
ostatnich (`samples.PLAYER_WIDE_SAMPLE_N`, `coverage_player_samples`; pole
próbki `wide_window`, notka arkusza `PLAYER_WIDE_WINDOW`); (c) dwie reguły
nazw po regule nazwiska - transliteracja polska / angielska („Jehor Macenko” /
„Yegor Matsenko”, `match_rule: "transliteration"`) i nazwisko w środku
pełnego hiszpańskiego nazwiska („Javier Martinez Calvo” / „Javi Martinez”,
`"inner_surname"`); SETTLE ocenia je po `matched_name` jak tokeny. Replay
historii odtwarza (a) i (b) flagą `calibrate_from_cache --player-coverage`.

I ograniczenie, które decyduje o wartości całej rodziny: **Superbet kwotuje te
rynki jednostronnie**. 437 selekcji „powyżej" i **0** „poniżej" na tablicy
2026-09-22. Bez drugiej strony nie ma czego odvigować, `market_p` jest `None`,
więc `NO_PRICE_ANCHOR` zatrzymuje wiersz na `LEAN` i **żaden zakład
zawodniczy w piłce nie może dziś trafić do kuponu**. To jest zamierzone:
2026-09-19 nieukotwione wiersze miały medianę nadwyżki 4,95 wobec 0,24 dla
ukotwionych — to nie przewaga, to brak kontroli. Rodzina jedzie jako prognoza,
dopóki nie zmierzymy marży tych rynków na rozliczonych dniach.

**W epoce `stats_only` (od 2026-10-05) blokadą jest marża, nie kotwica.**
Noga zawodnika przechodzi CONFIDENCE (krzywa własnego rynku z historii,
line evidence), ale jej drabina nie ma strony „poniżej”, więc `overround`
jest `None`, a `single_is_fairly_priced` (marża ≤ 15%) odrzuca ją jako
singla — bez nazwanego powodu; 10-09..10-10 odpadło tak 5 nóg, które
przeszły wszystkie bramki pewności. Noga ma `one_sided_market: true`. Reguła
dopuszczająca (`confidence.one_sided_single`: krzywa `market:` z ≥ 300
wierszami, x ≥ 0,90 i reszta bramek bez zmian; PDF / HTML pokazują
„1-str.” / „jednostr.” zamiast marży, `audit_variants` C2 sprawdza regułę) stoi
za `epochs.ONE_SIDED_SINGLES_FROM_UTC` — włączone przez operatora od
2026-10-12 00:00Z (pomiar przed: 49 nóg 10-05..10-10, ROI −10,3% [−27; +4]
wobec −3,0% nóg drużynowych — do sprawdzenia na nowych dniach).

**Bramki kształtu próbki u zawodników (od 2026-10-17 00:00Z,
`epochs.PLAYER_SAMPLE_GATES_FROM_UTC`, operator 2026-10-16).** Próbka
zawodnika to jego starty w 10 ostatnich meczach drużyny (5-10 wartości), więc
`THIN_SAMPLE_FOR_BUILDER` (< 10) przepuszczał tylko zawodnika z 10/10
startów, a `LINE_BEYOND_SAMPLE` odrzucał OVER 0,5 zawodnikowi, który w każdym
starcie miał ≥ 1 (10-15: z 57 nóg zawodników po krzywej, line evidence i x
przy cenie arkusza bramki te odcięły 54 - 45 na sześciu rynkach poniżej;
wydrukowało się 5, w tym 2, które przeszły x dopiero po świeżej cenie). Krzywe rynków z `/lineups` są
dopasowane na replayu z próbką od 5 startów i bez bramek kształtu. Od
przełącznika wiersz zawodnika na rynku z `/lineups` (strzały, celne, faule,
odbiory, asysty, spalone - `confidence.PLAYER_SHAPE_GATE_MARKETS`; **nie**
strzały wg nogi / głowy / spoza pola z `/shotmap`, liczone osobnym
estymatorem, ani przechwyty - bez krzywej; niezmierzone) potrzebuje tylko `PLAYER_MIN_SAMPLE` (5)
wartości; wiek próbki, krzywa, line evidence, próg 0,70 i x ≥ 0,90 bez
zmian. Noga, którą bramka by odcięła, ma `player_sample_rule` = nazwa pierwszej
takiej bramki w kolejności CONFIDENCE i **nie wchodzi do Bet Buildera** (pomiar dotyczył singli). Pomiar:
na historii (OVER, pewność ≥ 0,70) grupy odcinane realizują się na swojej
krzywej (+0,5..+1,5 pp), razem ~0,4 pp słabiej niż przepuszczane
(`LINE_BEYOND_SAMPLE` −0,9 [−1,8; +0,1], 5 startów −1,9 pp [−2,9; −0,8]
względem PASS) - bramki lekko wybierają, nie chronią
wydrukowanej pewności; na liniach Superbetu 10-12..10-15 z line evidence:
55 nóg / 37 meczów, −5,9 pp [−15,9; +4,5] pod pewnością, ROI −11,7%
[−23,8; +1,2] (krzywa in-sample) - przy cenie, bez zmierzonej przewagi.
Offset zawodników liczony tylko na liniach x ≥ 0,90 zmierzony i odrzucony.
E2E na 10-15 (czysta kopia, zegar 12:59Z - mecze już rozpoczęte odpadają;
raport `docs/sofa/history/RAPORT_BRAMKI_ZAWODNIKOW_2026-10-16.md`): +40 singli zawodników (22 z
`LINE_BEYOND_SAMPLE`, 18 z `THIN_SAMPLE_FOR_BUILDER`), 0 nóg straconych ani
zmienionych, buildery identyczne.
Dowody: `docs/sofa/evidence/player_sample_gates_2026-10-16.md`,
`docs/sofa/evidence/player_line_evidence_2026-10-16.md`; test na nowych
danych `T-PLAYER-SAMPLE-GATES`.

**Udział zawodnika w drużynie (`epochs.FOOTBALL_PLAYER_SHARE_FROM_UTC`,
WYŁĄCZONE do decyzji sesji głównej; `bet.sofa.player_share`).** Środek
`player_shots_for` / `player_shots_on_target_for` / `player_fouls_for` to dziś średnia jego startów
(5-10 wartości, bez skurczu - `NO_PRIOR`, bo dla rynków zawodnika nie ma
bazy ligowej) x rozciągnięcie zawodnika. Po włączeniu: środek = jego udział w
strzałach drużyny w tych samych meczach, skurczony do udziału pozycji
(`(jego strzały + m x prior_pozycji) / (strzały drużyny + m)`, m = 40),
x środek wiersza `shots_for` jego strony z tego samego arkusza (rating, game
state, korekta rywala) - a dla celnych dodatkowo x jego celność skurczona do
celności pozycji (m = 40 strzałów). Rozciągnięcie zawodnika wtedy nie działa
(gra je już środek drużyny). SHEET liczy wiersze drużynowe przed zawodniczymi
i oddaje wiersze w kolejności oferty; strona bez wiersza `shots_for` (Superbet
nie wystawił strzałów drużyny) albo < 3 dopasowane starty = stary środek z
notą `PLAYER_SHARE: ...`. Pozycja z próbki shot-detail (brak = prior
wszystkich pozycji). Wiersze piłkarskie mają `player_share_rule`;
`rebuild_plan` puszcza SHEET ponownie, gdy go brak. Plik
`config/sofa_player_share.json` jest **przygotowany, nie zainstalowany**
(`data/refit_player_share_2026-10-21/`), wchodzi z przełącznikiem.
Pomiar (`scripts/sofa/measure_player_share.py`, replay
`data/refit_2026-10-17/sofa_replay.db`, dopasowanie przed 2026-04-01, test
2026-04-01..10-12, bootstrap meczów): log-loss B - A na liniach 0,5 / 1,5 /
2,5 strzały −0,0235 / −0,0197 / −0,0124, celne −0,0228 / −0,0154 / −0,0066,
każdy przedział poniżej zera; na liniach Superbetu 10-12..10-19 (krzywa
zainstalowana): strzały −0,0178 [−0,0240; −0,0104], celne −0,0168 [−0,0237;
−0,0097]. Poprawka kalibracji, nie przewaga: przy x ≥ 0,90 ROI bez zmian.
Faule (`player_fouls_for`) w pliku z tą samą regułą: T = środek `fouls_for`
strony, m = 80; historia 0,5 / 1,5 / 2,5 +0,0002 / −0,0342 / −0,0379, linie
Superbetu −0,0239 [−0,0305; −0,0170] (przez krzywą neutralnie). Odbiory
**nie** włączone (linia 0,5 gorzej). Dowody: `docs/sofa/evidence/football_player_share_2026-10-21.md`.

**Nazwiska (od 2026-10-12 00:00Z, `epochs.PLAYER_NAME_TOKENS_FROM_UTC`).**
Superbet pisze wielu zawodników pełnym nazwiskiem rejestrowym („Andrade,
Matheus Araujo”), Sofascore boiskowym („Matheus Araujo”); `token_sort_ratio`
daje 60–84, poniżej progu 85 `match_player`, i zawodnik nie miał próbki
(346 z 680 `NO_ENTITY_FOUND` 10-08..10-10). Zawodnik, którego `match_player`
nie znalazł w **żadnym** składzie, jest szukany po całych tokenach
(`players.match_player_by_tokens`: ≥ 2 wspólne tokeny, jeden kandydat w
składzie, wszystkie składy wskazują tę samą osobę po tej samej stronie).
Próbka ma `match_rule: "tokens"`, wiersz arkusza notkę `PLAYER_NAME_TOKENS`,
a SETTLE ocenia dokładnie `matched_name` próbki we własnym składzie. Zawodnik
z ławki, który nigdy nie wszedł, ma lukę „named in N squads, never came on”.
Dowody: `docs/sofa/evidence/player_name_tokens_2026-10-11.md`.

**Start w składzie (operator, 2026-10-11).** Superbet zwraca zakład na
zawodnika, który nie wyszedł w podstawowym składzie (Walemark 10-10: z ławki
na 30', 2 celne, „Zwrot”). SETTLE: `PLAYER_NOT_STARTED` (bez wiersza);
nogi `PLAYER_DID_NOT_PLAY` / `PLAYER_NOT_STARTED` są listowane per noga w
`07_settle_skips.json` `void_legs`, a wydrukowana taka noga to w 7c i w
ledgerze zwrot (0 j.). Od 2026-10-12 00:00Z (`PLAYER_STARTS_ONLY_FROM_UTC`)
próbka to jego starty (`appearances: "starts"`, notka `PLAYER_STARTS_ONLY`),
a krzywe zawodników są dopasowane na startach - od refitu 2026-10-14 w
głównym `config/sofa_confidence_calibration.json` (replay z
`--player-starts-only`); `.next.json`, który niósł je od 2026-10-12, usunięto
przy instalacji (kopia w `config/backup_2026-10-15`). Dowody:
`docs/sofa/evidence/player_starts_2026-10-11.md`.

Wiersz zawodniczy niesie notkę `PLAYER_MINUTES` (mediana minut, ile występów
60'+, ile z ilu meczów próbki) — bo próbka złożona z wejść na 12 minut i
próbka złożona ze startów to nie jest ta sama wielkość, a nic innego w wierszu
nie umiałoby tego powiedzieć.

**Od 2026-10-01 `player_assists_for`, `player_shots_on_target_for`
i `player_shots_for` liczą się rozkładem ujemnym dwumianowym**
(`engine.NEGATIVE_BINOMIAL_METRICS`), nie normalnym. Zmierzone na każdym
rozliczonym wierszu zawodniczym 2026-09-24..30: normalna arkusza dawała
medianowo +8 pp na każdym „powyżej” (asysty 0,5 powyżej: deklarowane 0,243,
zrealizowane 0,081, n = 495). ΔBrier NB wobec normalnej przy tym samym
środku i odchyleniu: asysty −0,03136 (n = 546), celne −0,01473 (1317),
strzały −0,00749 (2379); dwie pierwsze są poniżej progu n ≥ 2000 i weszły na
zgodnym znaku w obu połówkach (parzyste / nieparzyste id), jak wcześniej
metryki połówkowe.

„Liczba strzałów w obramowanie bramki” to strzały w słupek lub poprzeczkę,
a nie drużyna o nazwie „w obramowanie bramki” — od 2026-10-01 mapper nie
czyta jej jako strony (`_SUBJECT_IS_NOT_A_SIDE`; 13 szczebli 2026-10-01).

### 7.5 Werdykty

`VALUE` (przebija próg) · `LEAN` (blisko, ale bramka drabiny lub próg mówi nie)
· `BELOW_BAR` · `NO_PRICE` · `BLOCKED`.
2026-09-21: 118 VALUE, 300 LEAN, 5317 BELOW_BAR, 47 NO_PRICE.

---

## 8. `vetoes.json` — jedyny kanał analityka

Plik `runs/sofa/<data>/vetoes.json`, pisany **po SHEET, przed COUPON**,
czytany przez **COUPON i CONFIDENCE naraz** (oraz przez COUPON_ASSEMBLY dla
nóg sportów mierzonych — tam weto ma tylko kierunek OVER/UNDER, więc nazywa
cały mecz albo rodzinę; nogę sportu zdejmuje odczyt `NO_BET` w `reads.json`) (to drugie od 2026-09-21 — wcześniej
weto zdejmowało singla i zostawiało identyczny szczebel jako nogę Bet Buildera,
czyli w produkcie, który się stawia).

```json
[{"sofascore_event_id": 15275920, "market": "corners_total", "subject": null,
  "line": 9.5, "direction": "OVER",
  "reason_class": "SAMPLE_UNINFORMATIVE",
  "reason": "siedem z dziesięciu obserwacji sprzed zmiany trenera 12 sierpnia"}]
```

- `market` / `subject` / `line` / `direction` są **nullowalne, a `null` znaczy
  „wszystkie"** — i to jest normalny kształt, bo próbka, która nie opisuje
  meczu, jest zepsuta na każdym szczeblu.
- `reason_class` ∈ `SAMPLE_UNINFORMATIVE | CONTEXT | PRICE | OTHER`.
- Weto `CONTEXT` ma dodatkowo `context` — **jaki** kontekst: `MOTIVATION`
  (stawka meczu, punkty do obrony), `ROTATION` (rezerwowy skład), `ABSENCES`
  (brak podstawowych), `DERBY` (derby, rewanż), `SCHEDULE` (zmęczenie,
  terminarz), `CONDITIONS` (pogoda, boisko). Pole istnieje tylko przy
  `CONTEXT`; przy innej klasie plik nie przejdzie walidacji. W `reason` weto
  kontekstowe podaje domenę źródła i czas publikacji.
- Każdy zawetowany wiersz i tak jest rozliczany. `audit_settlement` (sekcja
  7e) i `scripts/sofa/audit_vetoes.py --from <d> --to <d>` pokazują, co weta
  wycięły — osobno dla każdej klasy i tagu, wobec reszty tablicy w tych samych
  przedziałach kursu. Weto zapisane po starcie meczu jest wyłączone z oceny.
- Model ma `extra="forbid"`: **wymyślony klucz** (`action`, `player`,
  `event_id`) wywraca **cały plik**, a etap rusza wtedy z **zerem** wet
  i melduje zero. Dlatego walidacja przed zapisem jest obowiązkowa.
- Weto, które nie trafia w żaden wiersz, jest drukowane jako `UNMATCHED_VETO`
  przez oba etapy i liczone w podsumowaniu — nigdy nie znika po cichu.
- **Weto może wyłącznie usuwać. W `sofa` nie istnieje promocja wiersza.**
- Obok wet: `reads.json` (`LegRead`, werdykt o nodze: KEEP / WATCH / NO_BET,
  od 2026-10-05 także strony sportów i `period`) — WATCH i NO_BET zdejmują
  nogę do `removed_by_reads` w `11_coupon.json` (rozliczana osobno, 7i); oraz
  `read_requests.json` — prośby operatora o dodatkowy odczyt (pozycja albo
  `group_key`), które poszerzają zbiór `legs_requiring_read`, nie wydruk.
  Szczegóły: [`AGENTIC_FLOW.md`](AGENTIC_FLOW.md), część 2.
- `[]` to zdrowa wartość domyślna i tak wygląda większość dni.

---

## 9. COUPON — single VALUE (to **nie** jest kupon)

`src/bet/sofa/coupon.py`, `scripts/sofa/run_coupon.py --date <d>
[--max-singles N]` → **`06_coupon.json`**, **`06_coupon.md`**,
**`06_dropped.json`**.

Ten etap niczego nie przelicza. Wybiera spośród wierszy `VALUE` i **mówi na
głos, dlaczego każdego niewybranego nie wybrał**.

### 9.1 Bramki, w kolejności wykonania

| # | powód odrzucenia | warunek |
|---|---|---|
| 1 | `NO_FIXTURE` | wiersza nie da się przypiąć do meczu z `02_fixtures.json` |
| 2 | `KICKOFF_TOO_SOON` | **wcześniejszy** z dwóch zegarów nie jest dalej niż **15 min** w przyszłości (`min_kickoff = now + 15 min`, `run_coupon.py`) |
| 3 | `ODDS_TOO_LOW` | `offered_odds < MIN_ODDS_FLOOR = 1.25` |
| 4 | `VETOED` | trafione weto z `vetoes.json` |
| 5 | `STALE_PRICE` | `fetched_at_utc` starsze niż **45 min** |
| 6 | `DISAGREES_WITH_PRICE` | `p_central − market_p > MAX_DISAGREEMENT = 0.10` — **`p_central`, nie `p_bar`** |
| 7 | `ABOVE_MEASURED_CEILING` | `p_central` ≥ zmierzony sufit kalibracyjny **tego** rynku |
| 8 | `STALE_SAMPLE` | najświeższy mecz w próbce starszy niż `MAX_SAMPLE_AGE_DAYS = 60` |
| 9 | `MAX_SINGLES` | limit dnia (domyślnie **brak**: `MAX_SINGLES = None`) |
| 10 | `MAX_PER_FIXTURE` | więcej niż **3** wiersze z jednego meczu |
| 11 | `FAMILY_SLOT_TAKEN` | druga pozycja z tej samej **rodziny mechanizmu** na tym meczu (limit **1**) |
| 12 | `NO_ODDS` / `NO_SURPLUS` | wiersz bez ceny lub bez nadwyżki dotarł tu mimo wszystko |

`DISAGREES_WITH_PRICE` to bramka **zmierzona**, nie ostrożnościowa. Na 6187
wierszach niosących realną cenę Superbetu (`coupon.py`, `confidence.py:37-51`):

| model − cena | n | model mówi | realizacja |
|---|---|---|---|
| +0,10–0,15 | 441 | 0,609 | **0,444** |
| +0,20–0,30 | 255 | 0,677 | **0,400** |
| +0,30 i wyżej | 328 | 0,800 | **0,451** |

Powyżej +0,10 realizacja spada **poniżej rzutu monetą**, podczas gdy
deklaracja dalej rośnie. Nadwyżka, po której ten etap rankuje, rośnie
dokładnie z tym rozjazdem — selektor koncentruje się więc w zmierzonym
obszarze ujemnym z konstrukcji. Zgoda z ceną jest sygnałem, niezgoda
anty-sygnałem.

Bramka istniała wyłącznie na ścieżce stawianej do 2026-09-21, więc plik singli
— ten, którego się **nie** stawia — był bardziej pobłażliwy z dwóch produktów
czytających ten sam arkusz.

### 9.2 Ranking — i tu dokumentacja bywała nieaktualna

Kolejność jest **dwustopniowa**:

1. **względna przewaga cenowa**: `surplus / required_odds` — nie surowy
   `surplus`. Surowa nadwyżka niesie człon `1/p`, więc przy tej samej jakości
   okazji długi strzał punktuje wielokrotnie wyżej (mediana nadwyżki spada 79×
   od najniższego do najwyższego pasma `p`, a względnej tylko 11× — reszta to
   skala). Ranking po surowej nadwyżce robił z kuponu skaner długich strzałów
   (mediana `p_bar` 0,129 wobec 0,225 po poprawce) akurat w ogonie, w którym
   `p` jest zawyżone.
2. **szerokość przed głębią**: wiersze sortowane po `(ile wierszy ten mecz już
   ma, ranga)`, więc najlepszy wiersz każdego meczu konkuruje przed drugim
   wierszem jakiegokolwiek innego. Limit — jeśli w ogóle ustawiony — ścina
   głębię, nigdy szerokość.

### 9.3 Antyselekcja — własność mechanizmu

Selekcja premiuje wiersz tym mocniej, im bardziej `p` jest **zawyżone**, bo
dokładnie to podnosi nadwyżkę. To nie hipoteza o konkretnym dniu, tylko
własność sortowania, więc: **nadwyżka powyżej +0,40 jest podejrzana
z definicji** — na płynnym rynku nie ma darmowych 40%. Każdą rozbierz ręcznie.

### 9.4 Dlaczego `06_coupon.json` nie jest kuponem

Ścieżka singli VALUE ma **zmierzony zły wynik**: **−20,4%** na 2026-09-20,
tego samego dnia, w którym Bet Buildery z PDF-a dały **+8,2%**. Na dysku leżą
trzy pliki, które nazywają się kuponem; stawia się **wyłącznie
`KUPON_<data>.pdf`**. Zaraportowanie `06_coupon` jako „kuponu" odwraca dzień.

---

## 10. CONFIDENCE — legi i Bet Buildery (to jest droga do produktu)

`src/bet/sofa/confidence.py`, `scripts/sofa/run_confidence.py --date <d>
[--runs-dir runs/sofa] [--calibration <plik>]` →
**`08_confidence.json`**, **`08_confidence.md`**. Próg
`BELOW_CONFIDENCE_FLOOR` to **0,70** (`confidence.COUPON_PROFILE`).

**Tenis - liczba gemów i liczba setów w meczu od pewności 0,60** (od
`epochs.TENNIS_TOTALS_FLOOR_FROM_UTC` = 2026-11-05 17:05Z - operator przeniósł
go w zbudowany dzień, 11-05 jest mieszany, grupa ledgera „11-05 mieszany";
decyzja operatora 2026-11-05: „mamy być co najmniej tak dobrzy jak cena Superbetu, marża
przyjęta"). Wiersz tenisa `games_total` / `sets_total` przechodzi próg przy
`TENNIS_TOTALS_FLOOR` 0,60 zamiast 0,70 (`epochs.leg_floor`; surowszy profil
zostaje przy swoim); reszta bramek bez zmian (x >= 0,90, marża <= 15%, dowody
z linii, krzywe, `CATCH_ALL_BUCKET`, `BEST_OF_FIVE_NOT_MODELLED`, bramki
kształtu próbki). Noga wydrukowana poniżej 0,70 niesie `floor_rule: 0.6`
(`TENNIS_TOTALS_FLOOR_MARKER`), nigdy nie wchodzi do buildera (zmierzono
pojedyncze), audyt C2 (`audit_variants`) czyta jej własny próg tylko, gdy
przełącznik go dopuszcza; nagłówek PDF mówi „(tenis: liczba gemów / setów w
meczu od 0.6)". Pomiar `scripts/sofa/measure_tennis_totals_floor.py`,
`docs/sofa/evidence/tennis_totals_floor_2026-11-05.md`: odłożona połowa
10-21..11-04, 2 393 nogi / 1 566 meczów, trafione minus pewność +0,8 pp
[-1,3; +2,8], minus cena bez marży +2,6 pp [+0,5; +4,6], ROI -4,6% [-7,7;
-1,6] - skalibrowane i na poziomie ceny, tracą mniej więcej marżę. E2E na
dniu 2026-11-05 (zegar 09:50Z, kopia dnia): +37 nóg (sety UNDER 17, gemy
UNDER 11, gemy OVER 9), wszystkie z `floor_rule`, 0 w builderach, pozostałe
nogi bez zmian, audyt bez uwag C2. Grupa ledgera „od 11-06".

**Tenis - krzywe modelu punktowego** (od `epochs.TENNIS_POINT_MODEL_FROM_UTC`
= 2026-11-06 00:00Z, ta sama grupa ledgera „od 11-06" co próg 0,60). Klucze
modelu punktowego (7.1b) czytają krzywe wyłącznie z
`config/sofa_tennis_point_curves.json` (`bet.sofa.tennis_point_curves`,
nakładane po `live_only_curves`, klucze w `no_pool_keys` - bez puli),
dopasowanych przez `scripts/sofa/fit_tennis_point_curves.py` na krokowym
przejściu modelu po historii Sofascore 2026-01-01..10-20 (33 216 meczów ze
statystykami serwisu + 20 000 tylko z gemami, 5,77 mln wierszy na
połówkowych liniach), w formacie `fit_confidence` (realised_lo95 Wilsona).
Bez przełącznika plik nie jest czytany. Dowody z linii tych kluczy
`refresh_line_evidence.py` liczy od p modelu (backfill
`data/line_evidence/tennis_point_model_p.json.gz`), pule sportu bez zmian;
dalej tylko obniżają. Odtworzenie całego łańcucha (p -> krzywe -> dowody z
linii -> bramki) na odłożonej połowie 10-20..11-04: 7 009 nóg / 1 778
meczów, pewność 0,802, trafione 0,807 [0,798; 0,818], trafione minus pewność
+0,6 pp [-0,4; +1,6], ROI -5,0% [-6,2; -3,8] - skalibrowane, tracą marżę;
gemy w secie 6 840 nóg (+0,7 pp), rynki serwisowe 169 nóg / 36 meczów (-3,9 pp
[-11,1; +3,1]). Gemów w secie drukuje się ok. 3,3 razy więcej niż w
prawdziwych kuponach tego okna (2 075). E2E na kopii dnia 2026-11-05
(zegar 09:50Z, włączony vs wyłączony): single +8 / -10, 96 pewności kluczy
modelu zmienione (żadna zablokowana), +1 builder tenisa; pozostałe nogi
identyczne poza numeracją pozycji i adnotacją peer; audyt bez różnic.

**Tenis - krzywe handicapu w secie z modelu punktowego** (od
`epochs.TENNIS_HANDICAP_POINT_MODEL_FROM_UTC` = 2026-11-06 17:30Z, grupy
ledgera „11-06 mieszany", „od 11-07"; nakładane tylko na arkusz, którego
wiersze tenisa mają znacznik - `tennis_point_curves.handicap_rows_marked`). `handicap_games_won_set1/2` czytają krzywe wyłącznie z
`config/sofa_tennis_handicap_point_curves.json` (nakładane przez
`tennis_point_curves.for_day` po krzywych modelu punktowego, klucze w
`no_pool_keys`), dopasowanych na krokowym przejściu modelu po historii
2026-01-01..10-20 (53 235 meczów, 3,19 mln wierszy na liniach .5, klasa
`tennis_women` osobno). Dowody z linii od p modelu: backfill
`data/line_evidence/tennis_handicap_point_model_p.json.gz` (11 646 wierszy
09-18..11-06, `fit_tennis_point_curves.py --handicap --backfill-out`; wiersze
11-06 tylko z backfillu, bo rozliczone wiersze nie niosą znacznika), od
11-07 własne `p_central` arkusza. Odłożona próba 10-20..11-05: Brier model -
sąsiedzi -0,0114 [-0,0185; -0,0040], >= 0,70 po krzywej -1,0 pp [-3,8; +1,8]
(sąsiedzi bez krzywej -6,7 pp), model - cena +0,0030 [-0,0006; +0,0070]
(fakt, nie bramka).

**Piłka - krzywe symulatora** (od `epochs.FOOTBALL_SIM_FROM_UTC` = 2026-11-06
17:30Z, grupy ledgera „11-06 mieszany", potem „od 11-07", wspólne ze staged
refitem; do porannego odświeżenia dowodów z linii 11-07 klucze czytają
pulowany offset piłki wg kubełka d i ogólny limit pasma ceny sportu). Klucze
symulatora (7.1b) czytają krzywe wyłącznie z
`config/sofa_football_sim_curves.json` (`bet.sofa.football_sim_curves`,
nakładane po krzywych tenisa, klucze w `no_pool_keys`), dopasowanych przez
`scripts/sofa/fit_football_sim_curves.py` na krokowym przejściu symulatora po
historii 2026-06-01..10-20 (40 025 meczów, 2,68 mln wierszy, klasa `women`
osobno). Próg 0,70 osiągają tylko `team_scores_both_halves` UNDER („nie
strzeli w obu połowach") i `half_goals_combo` OVER; pozostałe 7 rynków jest
rozliczanych, ale się nie drukuje. Dowody z linii tych kluczy
`refresh_line_evidence.py` liczy z backfillu
`data/line_evidence/football_sim_lines.jsonl.gz` (236 954 rozliczonych linii
Superbetu 10-14..11-05) i od 11-07 z własnych wierszy; pule sportu bez zmian.
Bramki druku bez zmian (0,70, x >= 0,90, marża 15% przy dwustronnych,
jednostronne tylko z własną krzywą n >= 300). Odłożona próba 10-20..11-05
(reguła zamrożona, krzywa + dzisiejsze dowody z linii + bramki): 2 183 nogi /
1 791 meczów, pewność 0,790, trafione 0,810, trafione minus pewność +2,0 pp
[+0,3; +3,6], ROI -4,2% [-6,3; -2,3] - reguła stopu PASS, przewagi nad ceną
brak; sama krzywa -2,0 pp [-3,5; -0,5] (po dodaniu pominiętej bramki
`ODDS_TOO_LOW`: 1 971 nóg, +1,9 pp [+0,2; +3,6], ROI -4,2%).

**Piłka - próg 0,60 dla czterech kluczy symulatora** (od
`epochs.FOOTBALL_SIM_FLOOR_FROM_UTC` = 2026-11-06 17:30Z, razem z
`FOOTBALL_SIM`; operator 2026-11-06 „TAK!"; grupy ledgera „11-06 mieszany",
potem „od 11-07"). Noga
`team_scores_both_halves` UNDER, `half_goals_combo` OVER, `btts_any_half` UNDER
albo `btts_halves` OVER przechodzi próg przy pewności 0,60
(`FOOTBALL_SIM_FLOOR_KEYS`, `epochs.leg_floor`), jak tenisowe sumy gemów /
setów. Wydrukowana poniżej 0,70 niesie `floor_rule` (audyt C2 sprawdza jej
własny próg) i nigdy nie wchodzi do buildera; pozostałe bramki bez zmian.
Pomiar z regułą zamrożoną przed liczbami (pasmo 0,60-0,70 na liniach
10-20..11-05, osobno każdy klucz, >= 100 nóg / 50 meczów, skalibrowane i na
poziomie ceny bez marży): przeszły te 4 klucze (`half_goals_combo` +2,9 pp,
ROI -3,2%; `team_scores_both_halves` UNDER -2,3 pp [-5,5; +0,8], na granicy,
ROI -9,9%), pozostałe 7 ma za mało nóg. E2E na kopii 11-05: +63 single, nic
poza nimi się nie zmienia. Raport:
`docs/sofa/evidence/football_sim_floor_2026-11-06.md`.

**Epoka `stats_only` (od 2026-10-05 07:15Z, `bet.sofa.epochs`).** Pewność
jest wyłącznie ze statystyk: SHEET trzyma cenę poza `p_central`, a cena jest
tylko warunkiem zakładu — x = pewność × kurs ≥ 0,90, marża drabiny ≤ 15%,
`ODDS_TOO_LOW`, mecz niezaczęty, świeża cena. `DISAGREES_WITH_PRICE`
(`MAX_DISAGREEMENT`) i `UNREACHABLE_BAR` są wyłączone; przesunięta cena
przelicza x na świeżym kursie z `04_offer.json` zamiast odmowy
`PRICE_MOVED_SINCE_SHEET` (ta zostaje dla buildów starej epoki). Cienki
kubełek kierunku ogranicza także krzywą `by_market` (K13). Noga niesie
`forecast_p` / `forecast_source` (`football_rating`, `tennis_rating`; dla
sportów `score_model`, `cs2_engine`) — „model”, nieskalibrowany, nigdy
bramka. CONFIDENCE odmawia (kod 2) arkusza zbudowanego nie pod tą regułą —
przebudowa reguły zaczyna się od SHEET. Sortowanie singli:
`(-confidence, kickoff_utc, sofascore_event_id, market, line)`.

**Krzywe per linia (od 2026-10-18 12:48Z - przeniesione przez operatora z
10-19 00:00Z, 10-18 mieszany; `epochs.LINE_CURVES_FROM_UTC`,
`bet.sofa.line_curves`).** Krzywa piłki jest fitowana per rynek × kierunek na
całej siatce linii replayu, a Superbet wystawia kilka linii przy środku; p
modelu nie jest skalibrowane jednakowo na wszystkich liniach (replay:
`goals_for` UNDER 1,5 -2,4 pp na 305 tys. wierszy, dalekie linie UNDER
+1..+3 pp). Dla 33 kluczy piłki mężczyzn z `config/sofa_line_curves.json`
(wybranych tam, gdzie krzywa per linia wypadła lepiej poza próbą na liniach
Superbetu, z przedziałem poniżej zera) `fit_confidence` pisze sekcję
`by_market_direction_line`, a CONFIDENCE czyta najpierw kubełek linii nogi
(`Calibration.realised(..., line=)`, źródło `line:<rynek>|<KIER>@<linia>`);
kubełek linii poniżej 400 wierszy czyta krzywą wspólną jak dotąd. Noga klasy
(kobiety, season_early), tenis i sporty mierzone - bez zmian. Bazą offsetów
line evidence jest reguła dnia `--before` (`fit_line_evidence`,
`fitted_from.per_line_base`). Pomiar i E2E:
`docs/sofa/evidence/line_curves_2026-10-18.md` - kalibracja lepsza, ROI bez
zmian; sprawdzian `T-LINE-CURVES`.

**Offset line evidence według odległości od ceny** (`epochs.PRICE_GAP_OFFSET_FROM_UTC`,
2026-10-30 08:45Z, decyzja operatora „od dzisiaj" - 10-30 to dzień mieszany,
grupa ledgera „10-30 mieszany", potem „od 10-31"): piłka, tenis i hokej czytają
offset klucza według przedziału d = krzywa − 1/kurs (< −0,05 / −0,05..0 /
0..0,03 / 0,03..0,06 / ≥ 0,06), a nie jedną liczbą z wszystkich drukowalnych
linii. Średnia luka klucza w przedziale jest ściągana do puli sportu z wagą 200
linii, nigdy powyżej zera; limit pasma kursu bez zmian; źródło nogi
`...sbd<przedział>`. Powód: kupon drukuje tylko x ≥ 0,90, czyli prawie same
linie z d ≥ −0,05, a te realizują poniżej krzywej (piłka: +3,0 / −1,4 / −4,9 /
−8,2 / −15,3 pp w kolejnych przedziałach); wydrukowane `goals_for` OVER
10-13..10-29 −6,2 pp [−8,9; −3,5] wobec krzywej. Poza próbą (uczenie < 10-22,
test 10-22..10-29): kalibracja wydrukowanych piłka +1,3 pp, tenis +1,0, hokej
+2,0 (przedziały nad zerem), Brier niższy, **ROI bez zmian** - poprawka
kalibracji, nie przewaga. Koszykówka, siatkówka, CS2 zostają przy jednym
offsecie klucza. Raport: `docs/sofa/history/OFFSET_WG_ODLEGLOSCI_OD_CENY_2026-10-30.md`.

**Waga ściągania K = 800 od 2026-12-08 00:00Z** (`epochs.PRICE_GAP_SHRINK_K_800_FROM_UTC`,
zgoda operatora 2026-12-07, grupa ledgera „od 12-08”): średnia luka klucza w przedziale d
jest ściągana do puli sportu z wagą 800 linii zamiast 200. K wynika z budowanego dnia
i zegara budowy (`epochs.price_gap_shrink_k`), nie z pliku - przebudowa 12-07 po
porannym dopasowaniu 12-08 dalej czyta 200. Pomiar pre-rejestrowany, poza próbą
(1,98 mln linii 11-07..12-06): log loss −0,00014 [−0,00017; −0,00012], drugi split
tak samo, żaden sport gorszy, kalibracja drukowanych bez zmian; ok. 57 nóg dziennie
wymienia się w każdą stronę. Raport: `docs/sofa/history/POMIAR_OFFSET_GAP_K_2026-12-07.md`.

**Koszykówka w offsecie według odległości od ceny i zakres offsetu sportów od 2026-12-08 00:00Z**
(`epochs.BB_PRICE_GAP_OFFSET_FROM_UTC`, `epochs.LINE_EVIDENCE_OFFSET_SCOPE_FROM_UTC`, grupa ledgera
„od 12-08”): koszykówka czyta offset według przedziału d jak piłka, tenis i hokej. Koszykówka,
siatkówka i CS2 odejmują offset tylko od linii z krzywą ≥ 0,70 (na takich liniach jest mierzony);
niżej zostaje krzywa, a limit pasma kursu działa dalej. Pomiar pre-rejestrowany, split
potwierdzający 10-24..11-06: koszykówka log loss −0,00036 [−0,00043; −0,00030], drukowane nogi
−9,9 → +5,1 pp (wypadające realizowały −20,0 pp); siatkówka −0,153, CS2 −0,0059, drukowane bez
zmian. Raport: `docs/sofa/history/POMIAR_LINE_EVIDENCE_SPORTY_2026-12-07.md`.

COUPON pyta „czy to warte ceny". CONFIDENCE pyta **inne pytanie**: „jak często
to się w ogóle zdarza". Na 6187 wierszach z realną ceną model **przegrywa**
pierwszy spór z samą ceną (Brier 0,2067 wobec 0,1845), a na 1 868 474
rozliczonych wierszach jest skalibrowany do 0,3 pp wszędzie do ~0,90 — czyli
drugie pytanie potrafi odpowiedzieć, a pierwsze nie.

Dwie rzeczy, których ten etap nie robi, bo od nich wraca się do kuponu:
nie podaje **własnego** punktowego oszacowania (każda liczba to **dolna
granica** zmierzonej realizacji, więc cienki kubełek czyta się jako mniej
pewny, nie jako precyzyjniejszy) i nie twierdzi pewności — krzywa kończy się
na `CONFIDENCE_CEILING = 0.9202`, bo kubełki 0,900–0,925 i 0,925–0,950
realizują się identycznie (0,9083). Leg podany jako 0,98 byłby kłamstwem
o jakieś siedem punktów.

### 10.1 Bramki nogi, w kolejności

Pierwsze siedem to bramki dostępności i czasu — te same pytania co w COUPON,
ale **własne progi**, i jedno ważne odstępstwo:

| powód odmowy | znaczenie |
|---|---|
| `NO_PRICE` | szczebel bez ceny |
| `ODDS_TOO_LOW` | poniżej `MIN_ODDS_FOR_CEILING = 1/0.9202 ≈ 1.0867` — **nie** 1,25 jak w singlach. Poniżej tej ceny noga nie może mieć dodatniego EV przy tej krzywej, niezależnie od meczu |
| `NO_FIXTURE` | brak meczu w `02_fixtures.json` |
| `VETOED` | trafione weto |
| `ALREADY_PRINTED_PREV_DAY` | (SPORT_CONFIDENCE, od 2026-10-23) mecz sportu mierzonego jest już na wydrukowanym `11_coupon.json` dnia poprzedniego (single albo builder) — start przesunięty przez granicę okna dnia nie trafia na dwa kupony; HTML: „mecz już na kuponie poprzedniego dnia” |
| `KICKED_OFF` | wcześniejszy z dwóch zegarów jest bliżej niż `MIN_MINUTES_TO_KICKOFF` (15 min). Od 2026-09-23 OFFER, COUPON i CONFIDENCE czytają ten sam zegar (`effective_kickoff`) i ten sam margines; wcześniej CONFIDENCE nie miało marginesu, a OFFER filtrowało po samym zegarze Sofascore |
| `NO_FETCHED_AT` | szczebel bez znacznika pobrania ceny |
| `STALE_PRICE` | cena starsza niż 45 min |
| `NOT_IN_CALIBRATION_FIT` | metryka nie należy do rodziny, na której fitowano krzywą |
| `CROSS_LEAGUE_UNLINKED` | mecz piłkarski drużyn bez wspólnej ligi i bez zmierzonej siły ich lig (§7.1a) — decyzję oddajemy cenie |
| `DERIVED_NOT_CALIBRATABLE` | rynek pochodny (`both_over_`, `handicap_`, `most_`) — ma 2–252 rozliczonych wierszy i żadna próbka z artefaktów go nie sprawdzi — **do 2026-10-07**; od `epochs.LINE_EVIDENCE_FROM_UTC` (2026-10-08) rynek pochodny czyta wyłącznie własne rozliczone linie Superbetu (`NO_LINE_EVIDENCE`, dopóki ich nie ma) |
| `NO_LINE_EVIDENCE` | od 2026-10-07 10:55Z: rynek bez krzywej przy tym `p` i bez >= 50 własnych rozliczonych linii Superbetu w kubełku (`bet.sofa.line_evidence`) — niezmierzony, nie zgadywany. To samo w SPORT_CONFIDENCE. Klucz bez krzywej czyta dolną granicę Wilsona swoich linii podzielonych przez efekt projektu; od `epochs.BUCKET_DESIGN_EFFECT_FROM_UTC` (2026-10-14 00:00Z, audyt A4) jest to efekt projektu **kubełka** (`deff` zapisywany przez fit dla każdego kubełka; 1, gdy każdy mecz daje jedną linię), nie całego sportu (piłka 2,437). Walk-forward 10-07..10-12: log-loss -0,0351 [-0,0409; -0,0292] (`docs/sofa/evidence/bucket_design_effect_2026-10-13.md`) |
| `NO_CLASS_CURVE` | noga klasy (`women`, `tennis_women`, `tennis_team_cup`), którą krzywe bez klasy by obsłużyły, ale klasa nie ma własnego kubełka |
| `NOT_CALIBRATED` | dla tego kubełka **nie ma pomiaru**; własna liczba modelu nie jest jego substytutem. Od 2026-09-30 także noga **klasy**, której nie obsłużyłaby żadna krzywa (inaczej `NO_CLASS_CURVE`): piłka kobiet (`women`, rozpoznawana po „(K)" Superbetu albo nazwie rozgrywek), tenis kobiet (`tennis_women`), Davis Cup / BJK Cup / pokazówki (`tennis_team_cup`). Noga klasy czyta wyłącznie krzywe swojej klasy (`by_class` w `config/sofa_confidence_calibration.json`, `fit_confidence.py --classes-only`) — nigdy puli, od której klasa się różni (piłka kobiet przy p 0,80–0,85: 0,792 wobec 0,806 mężczyzn; rożne przy 0,90: 0,874 wobec 0,903) |
| `BELOW_CONFIDENCE_FLOOR` | `realised_lo < --floor` |
| `DISAGREES_WITH_PRICE` | `realised_lo − 1/odds > MAX_DISAGREEMENT = 0.10` — **wyłączona w epoce `stats_only`** |
| `FIXTURE_NOT_AS_SCHEDULED` | `fixture_status.json` (FIXTURE_CHECK): mecz drukowany przełożony, odwołany albo przerwany |
| `NEGATIVE_LEG_EV` | noga nie przebija własnej ceny (`profile.clears_price`); od 2026-10-05: pewność × kurs < 0,90, w epoce `stats_only` na świeżym kursie |
| `LINE_BEYOND_SAMPLE` | linia leży poza wszystkim, co próbka widziała |
| `MODE_LOSES` | wartość modalna próbki przegrywa zakład |
| `THIN_SAMPLE_FOR_BUILDER` | mniej niż `MIN_BUILDER_SAMPLE = 10` obserwacji; wiersz pochodny piłki (`both_over_` / `most_` / `handicap_`) od 2026-10-21 (`DERIVED_SAMPLE_GATES_FROM_UTC`): każda z dwóch stron w próbie swojej metryki marginalnej (`derived_side_metric`) musi mieć >= 10 wartości, bez `LINE_BEYOND_SAMPLE` / `MODE_LOSES` / `MODEL_ABOVE_OWN_SAMPLE` (noga ma `derived_side_samples`, nie wchodzi do buildera); wiersz zawodnika z rynku `/lineups` od 2026-10-17 (`PLAYER_SAMPLE_GATES_FROM_UTC`): mniej niż `PLAYER_MIN_SAMPLE = 5`, bez `LINE_BEYOND_SAMPLE` / `MODE_LOSES` (noga ma `player_sample_rule`) |
| `SAMPLE_CROSSES_SEASON` | najstarsza obserwacja starsza niż `MAX_BUILDER_SAMPLE_AGE_DAYS = 180` |
| `STALE_SAMPLE` | najświeższa starsza niż `MAX_SAMPLE_AGE_DAYS = 60` — **ta sama stała co w COUPON**, celowo w jednym miejscu |

Bramki kształtu (`LINE_BEYOND_SAMPLE`, `MODE_LOSES`) potrzebują **rozkładu**,
nie podsumowania: próbka potrafi zaraportować 20/20 i nic nie znaczyć, a
średnia potrafi leżeć wygodnie nad linią, której modalny wynik przegrywa.

Pole po polu `leg`: `model_p` (nasze `p_central`), `confidence`
(**dolna granica zmierzonej realizacji** — to jest liczba, po której się
rankuje), `calibrated_on`, `calibration_n`, `sample_size`,
`sample_oldest_days`, `sample_newest_days`, `sample_min`/`max`,
`offered_odds`, `implied_p`, `shading` (`confidence − 1/odds`),
`leg_ev` (`confidence·odds − 1`), `market_p`.

### 10.2 Budowa Bet Buildera

- tylko **jeden mecz**, `MIN_BUILDER_LEGS = 2` … `MAX_BUILDER_LEGS = 4`;
- **jedna noga na WIELKOŚĆ, nie na rynek** (`QUANTITY_FAMILIES`): gole drużyny
  i total meczu to ta sama wielkość policzona dwa razy (λ = 2,165), a ich
  przemnożenie sprzedaje dwie nogi jako cztery;
- w epoce `stats_only` pula, wybór i kolejność builderów idą po
  **pewności / `combined_probability`** (K10), nie po EV; buildery 2-, 3- i
  4-nogowe są prefiksami jednej puli, więc `best_for_fixture` to zwykle
  2-nogowy — to nie błąd. Do 2026-10-05: pula i kombinacje rankowane po **`leg_ev`**, na **obu** poziomach. Ranking po
  `confidence` to ranking po **krótkości ceny** (książka wycenia niemal-pewniak
  niemal-pewniakiem) — to był defekt z 2026-09-20, a naprawienie samego
  sortowania międzyrodzinowego zostawiło go żywym o poziom niżej;
- `BUILDER_LEGS_INCOHERENT`: nogi, które kłócą się o tempo meczu, są ujemnie
  skorelowane, więc iloczyn zawyżałby złożenie;
- prawdopodobieństwo złożenia: iloczyn skorygowany **empirycznym złożeniem**
  na wspólnych meczach (`MIN_JOINT_SAMPLE = 8`), a nie samą niezależnością;
- cena: `odds_product` to iloczyn nóg, a `effective_odds` to on **po
  zmierzonym narzucie korelacyjnym** `BUILDER_CORRELATION_HAIRCUT = 0.12`
  (zmierzony zakres na ekranach Superbetu 8,8–19,6%). **Superbet nie wycenia
  slipa jako iloczynu nóg**, więc `ev_if_product_priced` sam z siebie nic nie
  znaczy.

### 10.3 `is_stakeable` — jedyna definicja „to jest zakład"

```python
# stats_only (stakeable_rule == "x>=0.90"):
is_stakeable(b) == b["best_for_fixture"] and b["combined_probability"] * b["odds_after_haircut"] >= 0.90
# starsze artefakty, czytane predykatem, z którym je zbudowano:
is_stakeable(b) == b["best_for_fixture"] and b["ev_after_haircut"] > 0
```

Dwa warunki, nie jeden: `best_for_fixture` broni przed postawieniem jednego
meczu trzy razy z jednej opinii, a test EV pyta, czy pozycja przeżywa
zmierzony narzut. Predykat mieszka w `confidence.py` i używają go **oba**
miejsca (`run_confidence.py` i `build_coupon_pdf.py`), bo napisany dwa razy
zaczął dawać dwie odpowiedzi: 2026-09-21 CONFIDENCE meldował
`stakeable_builders: 3` dla dnia, w którym PDF postawił **zero**.

**Czytaj `stakeable_builders`, nie `builders`.** Oba są raportowane właśnie
dlatego, że się różnią.

---

## 10a. Sporty mierzone na kuponie — SPORT_IDENTITY i SPORT_CONFIDENCE (od 2026-10-05 08:30Z)

**Historia sportów (od 2026-10-12, `refresh_sport_history.py`, `bet.sofa.sport_history`).**
Model wyniku SPORT_CONFIDENCE i fity sportów czytają historię z listingów
drużyn i indeksu meczów (`score_model.load_events`). Piłka i tenis mają ją
świeżą dzięki SAMPLES; sporty mierzone nie mają SAMPLES, a SPORT_IDENTITY
pyta o listingi **przed** meczem - wynik meczu nie trafiał do historii (10-07..10-11:
0-30% rozliczonych meczów; historia stanęła na 10-04). Skrypt (most) pyta
`/event/{id}` raz o każdy mecz z ostatnich 14 dni, który powinien się już
skończyć, a nie jest w historii jako zakończony (kandydaci: strony `next` /
`last`, indeks, przypięte id z `sport_fixtures.json`), i zapisuje go w indeksie
jako mecz obu drużyn. Uruchamia go `refresh_line_evidence.py` (krok 0) co rano;
`day_status.py` - `sport_history` WARN poniżej 80% przypiętych meczów D-1.
Pomiar 2026-10-12 (`measure_sport_history_ab.py`, linie 10-05..10-11): log-loss
modelu bez mierzalnej zmiany (tydzień to ~500 meczów na tle 29-51 tys.);
zysk to pokrycie dowodu z linii (siatkówka 5 318 -> 8 474 rozliczonych linii).

Od `SPORTS_ON_COUPON_FROM_UTC` (2026-10-05 08:30Z, `bet.sofa.epochs`) nogi
hokeja, koszykówki, siatkówki i CS2 drukują się na **jednym** kuponie. Pomiar
SHADOW / CS2 zostaje; jego migawki są wejściem.

**SPORT_IDENTITY** — `scripts/sofa/run_sport_identity.py --date <d> [--sport
hockey --sport cs2]` (albo `run_pipeline.py --only SPORT_IDENTITY`), **most**,
po świeżym `--only SHADOW` i `--only CS2`. Jedno zapytanie
`team/<id>/events/next/0` na mecz; druga drużyna sprawdzana w odpowiedzi
(obie nazwy powyżej progu, start ±1 h od Superbetu, unikalność w dniu). Czyta
migawki D i D+1. Pisze **`runs/sofa/<d>/sport_fixtures.json`**:
`superbet_event_id`, `sport`, `sofascore_event_id`, `home_id`, `away_id`,
`home_is_team1`, `competition_id`, `match_method`, `name_scores`,
`start_gap_h`, `matched_at_utc`, `status` (`IDENTIFIED` / `NOT_IDENTIFIED` /
`DUPLICATE_*` …). CS2: `cs2.pick_event` (obie nazwy powyżej progu;
rozpoznane id strony, które się nie zgadza, odmawia — `RESOLVED_ID_DISAGREES`),
a gdy nie znajdzie serii — reguła zakotwiczona
`CS2_LISTING_ID_AND_OPPONENT` (od 2026-10-12 wieczorem): jedna strona po
swoim rozpoznanym id, to jedyna seria tej drużyny w ±1 h od startu Superbetu,
druga strona po własnym id albo regułą przeciwnika z rozliczenia
(`shadow_opponent_agrees`) przy tych samych znacznikach składu (academy, ex-,
kobiety). Zmierzone na 10-06..10-12 (replay z cache): +6 serii (Overtake =
Overtake Sector ×3, Apogee = Betclic Apogee, TheONE 1337 = 1337, LL Honved =
Honvéd), każda sprawdzona ręcznie; 0 błędnych id (09-28..10-12, złoty zbiór
CS2 i `tests/sofa/golden/cs2_identity_anchored_2026-10-12.json`). Siatkówka
(od 2026-10-12 wieczorem): drużyna do zapytania (`query_id`) i strona meczu
bez id porównywane także bez słów klubowych (`VOLLEYBALL_CLUB_AFFIXES`: volei,
voleibol, clube, instituto, ec, esporte) — „Capixaba Volei (K)” =
„Instituto Capixaba Voleibol Clube”; nazwa pasująca do dwóch drużyn nadal
odmawia („Londrina (K)”). Replay 10-06..10-12: +5 meczów Superliga C kobiet,
4 z id równym rozliczeniu, 1 sprawdzony ręcznie; 0 błędnych id
(09-28..10-12, złoty zbiór siatkówki). Rekord `IDENTIFIED` jest przypięty i nigdy nie pytany
ponownie; po tym id rozlicza SETTLE. Mecz nierozpoznany, którego start
Superbetu już minął, zachowuje swój ostatni rekord (sprzed startu,
`frozen_at_start: true`) i nie jest pytany ponownie: `events/next` nie
pokazuje meczu w trakcie, a ponowne pytanie nadpisywało powód sprzed startu
`NO_GAME_WITHIN_1H` (10-06..10-12: 3..56 takich rekordów dziennie; od
2026-10-12 wieczorem). Kod 0 / 1 (mecz nierozpoznany albo
odmowa mostu) / 2 (brak migawki żadnego sportu). Z `--if-snapshot` brak
migawki to `NOTHING_TO_DO`, kod 0, bez zapisu pliku — tak pętle
`shadow_daily` / `cs2_daily` pytają o D+1 (od 2026-10-12; wcześniej co pół
godziny logowały FAILED). Blok `sports` w pliku podmienia liczniki tylko
sportów, o które pytano (wcześniej pętla CS2 zerowała hokej i odwrotnie).

**Mapa encji (plan tożsamości K1, od 2026-10-14; odczyt od
`epochs.ENTITY_MAP_FROM_UTC` 2026-10-14 11:30Z, `bet.sofa.entity_map`).** Po
zapisaniu pliku SPORT_IDENTITY uczy `sofa_entity` (osobne połączenie do
zapisu; błąd zapisu nie psuje etapu — `ENTITY_MAP_LEARN_FAILED`, licznik
`entity_map` w `SOFA_SUMMARY`), raz na mecz Sofascore (`sofa_entity_taught`):

- strona potwierdzona **własną nazwą** (metoda `LISTING_NAMES`,
  `LISTING_ID_AND_NAME`, `CS2_PICK_EVENT`, wynik nazwy > 82) → wiersz
  `verified` ze `source = identity_names` i `evidence_event_id`;
- strona potwierdzona tylko **regułą przeciwnika** (`*_ID_AND_OPPONENT`,
  wspólne słowo) → kandydat w `sofa_entity_candidate` (kolejka NEEDS_ALIAS,
  K4), nigdy tożsamość — ta sama zasada co `remember()` w RESOLVE;
- nazwa trzymana z **innym id** → `sofa_entity_conflict`, nigdy nadpisanie
  (od przełącznika także w `cache.save_entity`, czyli RESOLVE i
  SHADOW_SETTLE; wcześniej stare nadpisanie zostaje, konflikt i tak jest
  zapisywany);
- turniej Superbetu → `competition_id` Sofascore w `sofa_tournament_map` (z
  licznikiem; piłka / tenis z RESOLVE pod kluczem `id:<id turnieju
  Superbetu>`); na razie nikt go nie czyta (K2).

Wiersze `identity_names` (i przyszłe `manual`) czytają `TeamResolver`
(SPORT_IDENTITY), `player_model.resolve_team` (wiersze przed meczem
zawodników; wiersz po nazwie niesie `entity_map_rule`) i `cache.get_entity`
dopiero od przełącznika — dzień >= 2026-10-14 i zegar po 11:30Z (operator przesunął wszystkie przełączniki planu tożsamości z 2026-10-15 00:00Z na 2026-10-14 11:30Z; 10-14 jest dniem mieszanym, grupa księgi „10-14 mieszany”). CS2 czyta
tylko wiersze nauczone (po dokładnej nazwie z `cs2_series`, przed jej formą
bez afiksów); własne wiersze `backfill_cs2.py` nadal nie są czytane — jeden
z nich trzyma „Ninjas in Pyjamas” jako NIP Impact (448738), wbrew każdemu
przypiętemu meczowi NIP (366560): jest w kolejce konfliktów. Jednorazowe
uzupełnienie z dni na dysku: `scripts/sofa/backfill_entity_map.py
[--dry-run]` (2026-10-14 09:39Z: 477 nowych nazw, 485 już rozpoznawanych
indeksem — to samo id; 0 sprzeczności; 2 konflikty CS2; 71 kandydatów; 1 470
wierszy turniejów; kopia `sofa_entity` w
`data/backup_entity_map_20261014T093901Z/`). Raport:
`docs/sofa/history/RAPORT_K1_MAPA_ENCJI_2026-10-14.md`.

**Decyzje ręczne (plan tożsamości K4).** `config/sofa_entity_aliases.json`
(`aliases` — nazwa Superbetu to ta drużyna; `rejected` — to nie ten kandydat)
stosuje każdy przebieg SPORT_IDENTITY (`entity_map.sync_manual`, od
przełącznika): alias trzymany ze `source = manual` zastępuje trzymane id i
zamyka konflikty / kandydatów tej nazwy. Kolejka do decyzji:
`scripts/sofa/report_entity_queue.py --date <d>` →
`runs/sofa/<d>/entity_queue.md` (konflikty, kandydaci, gotowe wpisy JSON).
Fuzzy nigdy nie wpisuje decyzji.

**DAY_ANCHOR (plan tożsamości K2, od `epochs.DAY_ANCHOR_FROM_UTC` 2026-10-14
11:30Z; hokej, kosz, siatka — nie CS2).** Gdy w listingu nie ma meczu z obiema
nazwami: jedyny mecz drużyny-kotwicy (strona z rozpoznanym id) w ±1 h od
startu Superbetu (sport, płeć, nie przełożony) jest tym zdarzeniem bez względu
na nazwę drugiej strony (`match_method: "DAY_ANCHOR"`). Dwa takie mecze →
`AMBIGUOUS`; własne id drugiej strony, którego w meczu nie ma →
`RESOLVED_ID_DISAGREES`. Nazwa przeciwnika trafia tylko do kolejki kandydatów.
Backtest z ukrytą nazwą przeciwnika (`measure_day_anchor.py`, 10-05..10-14):
1 578 / 1 578 zidentyfikowanych meczów trafionych, 0 sprzeczności z SETTLE.
Raport: `docs/sofa/history/RAPORT_K2_DAY_ANCHOR_2026-10-14.md`.

**TOURNAMENT_DAY i NOT_ON_SOFASCORE (plan tożsamości K3 / K5, od 2026-10-14
11:30Z).** Piłka w RESOLVE (K8, `FOOTBALL_DAY_ANCHOR_FROM_UTC`, ten sam moment): jedyny mecz drużyny z mapy „verified” w ±1 h od startu Superbetu, w kolejności stron Superbetu, płeć tablicy, nie przełożony, własne id przeciwnika (jeśli jest) w meczu — `resolve.football_day_anchor_event` (3 458 / 3 459 na 10-05..10-14). Zdarzenie, którego **żadna** strona nie ma id, jest dopasowywane po
obu nazwach w meczach swojego turnieju z dnia (`bet.sofa.day_listing`,
`unique-tournament/<ut>/scheduled-events/<d>` przez mapę turniejów, cache
`sofa_day_listing`; słabsza strona ≥ 60, przewaga ≥ 20; `match_method:
"TOURNAMENT_DAY"`). `NO_GAME_WITHIN_1H` z cache strony drużyny (6 h) w
ostatnich 3 h przed startem jest pytany raz świeżo; brak udowodniony
(`reason: "NOT_ON_SOFASCORE"`, `absence_evidence`) tylko na świeżej stronie
drużyny rozpoznanej po id bez żadnego jej meczu w ±12 h. Raport:
`docs/sofa/history/RAPORT_K3_K7_TOZSAMOSC_2026-10-14.md`.

**Okno dnia sportów mierzonych** (od 2026-10-23 00:00Z,
`epochs.SPORT_LATE_WINDOW_FROM_UTC`, `LATE_WINDOW_END_H` 5; decyzja
operatora 2026-10-22). Dzień D hokeja / kosza / siatkówki / CS2 to
[koniec(D-1), koniec(D)), koniec(D) = D+1 05:00Z (przed przełącznikiem D+1
00:00Z), więc dni stykają się bez luki i nakładki (10-22 = [10-22 00:00Z,
10-23 00:00Z), 10-23 = [10-23 00:00Z, 10-24 05:00Z)). Przełącznik czyta
tylko datę dnia, nie zegar budowy. Mecze NBA / NHL po północy UTC należą
do kuponu D: 10-22 ostatnia SPORT_CONFIDENCE odrzuciła 276 stron hokeja i
4 927 kosza jako `KICKED_OFF`. Okno czytają SPORT_IDENTITY,
SPORT_CONFIDENCE, `rebuild_plan.observe_sport`, COUPON_ASSEMBLY
(`build_coupon.in_day_window`: piłka, tenis i buildery dalej doba UTC) i
`day_status.py` (dzień sportów kończy się o koniec(D), czyta też migawki
D+1). SHADOW i CS2 dnia D pobierają raz, także poza horyzontem, mecz D+1
startujący przed koniec(D) — do pliku D+1 (`source_date` D+1). Noga takiego
meczu ma `window: "late"`; mecz z wydrukowanego `11_coupon.json` D-1
(single i buildery) jest `ALREADY_PRINTED_PREV_DAY` (start przesunięty przez
granicę okna nie trafia na dwa kupony). Wycenia je ręczna **wieczorna
przebudowa** operatora (`rebuild_day.py --date D`, ok. 20:00–21:00Z; RUNBOOK
cz. 4) — poranne nogi zostają zablokowane. Rozliczenie: poranne kroki pętli
D (`shadow_daily.plan`, `cs2_daily.plan`) wołają `settle_shadow.py` /
`settle_cs2.py --date D+1 --kickoff-before <D+1>T05:00:00Z` (reszta pliku
D+1 nietknięta, licznik `after_cutoff`); ocena nogi zawsze z pliku jej
`source_date`. Grupa dziennika „od 10-23”.

**SPORT_CONFIDENCE** — `scripts/sofa/run_sport_confidence.py --date <d>`,
bez mostu. Czyta `sport_fixtures.json`, migawki SHADOW / CS2,
`config/sofa_sport_confidence_calibration.json` (`fit_sport_confidence.py`,
na kopii bazy, instalacja za zgodą operatora) i bazę (tylko odczyt); pisze
**`runs/sofa/<d>/08_confidence_sports.json`**. Dla każdej strony meczu ze
startem w oknie dnia (`sport_identity.day_window`: [D 00:00Z, D+1 00:00Z);
od `epochs.SPORT_LATE_WINDOW_FROM_UTC` 2026-10-23 00:00Z [koniec(D-1),
D+1 05:00Z), patrz „Okno dnia sportów mierzonych” niżej): pewność = dolna granica Wilsona kubełka
kalibracji, w który wpada prawdopodobieństwo modelu wyników (`score_model`)
albo silnika CS2 (`cs2_engine`), bez ceny. Pola nogi: `sport`, `group_key`
(`sofa:<id>`), `sofascore_event_id`, `superbet_event_id`, `market_id`,
`family`, `period`, `subject`, `line`, `side`, `confidence`,
`calibrated_on`, `calibration_n`, `sample_hit_rate`, `sample_k`, `sample_n`,
`forecast_p`, `forecast_source`, `odds`, `x`, `overround`, `kickoff_utc`,
`source_date`, `price_fetched_at_utc`, `match`, `competition`. Odmowy:
`NOT_IDENTIFIED`, `DUPLICATE_*`, `KICKED_OFF` (wcześniejszy z zegarów
Superbetu i Sofascore), `STALE_PRICE` (najnowsza migawka przed startem
starsza niż `sport_day.MAX_PRICE_AGE` = 3 h), `MARKET_NOT_ALLOWED` (lista
`sport_confidence.ALLOWED_MARKETS` / `CS2_FAMILIES`), `NOT_CALIBRATED`,
`BELOW_FLOOR` (0,70), `BELOW_MIN_X` (x < 0,90), `ODDS_TOO_LOW` (kurs <
1/0,9202), `MARGIN_TOO_HIGH` (marża grupy > 15%), `INCOMPLETE_GROUP`,
`NO_MODEL_P`, `TOURNAMENT_NEVER_SETTLED` (siatkówka: turniej bez meczu SETTLED
w ostatnich 14 dniach), `NO_LINE_EVIDENCE`, a od
`epochs.LEAGUE_RATE_RULE_FROM_UTC` (2026-10-14 00:00Z, audyt A2, decyzja
operatora O1) w hokeju, koszykówce i siatkówce także `FRIENDLY_FIXTURE`
(sparing / przedsezon wg `comparability.is_friendly_event` - ta sama reguła co
w piłce; „NBA Preseason”, „CBA Preseason”, „Club Friendlies”) i
`NO_LEAGUE_RATE` (rozgrywki z < 30 meczami w historii: brak własnej stawki,
więc brak p modelu - nigdy średnia wszystkich lig, która przedsezon NBA
wyceniała na 82,8 pkt na stronę; bez fallbacku do ligi macierzystej). Replay
line evidence (`settled_shadow_rows`) stosuje regułę swojego dnia. Od `epochs.LINE_EVIDENCE_FROM_UTC`
(2026-10-08) czytany jest każdy dopasowany klucz, nie tylko `admitted`:
pewność = krzywa, obniżona o istotne zawyżenie na rozliczonych liniach
Superbetu klucza i o limit pasma kursu (`bet.sofa.line_evidence`); noga
niesie wtedy `line_offset` / `price_band_cap`. W tej samej epoce lista rynków
rozszerza się o `sport_confidence.EXTENDED_MARKETS`: koszykówka — kwarty,
2. połowa, dnb, parzyste/nieparzyste; hokej — dnb tercji. Do tego dochodzą
linie zawodników hokeja i koszykówki: `p` to przedmeczowa liczba
`player_model` z `player_model.jsonl` SHADOW, bez krzywej z historii, więc
czytają tylko własne rozliczone linie. Skład drużyny w przeszłym meczu
(próbka zawodnika i pula pozycji): od `epochs.PLAYER_TEAM_FROM_SIDE_FROM_UTC`
(2026-10-14 00:00Z, dzień meczu - dzień SHADOW, data startu w UTC - i zegar
liczenia) to strona (home / away), po której drużyna grała w tym meczu
(`player_model.appearances_from_lineups(..., side)`, `event_side` z
`sofa_listed_event`; mecz, którego ładunek nie nazywa drużyny po żadnej
stronie, odpada). Wcześniej skład czytany był z `teamId` wpisu w
`lineups_json` - a to drużyna zawodnika w chwili pobrania pudełka, nie w tym
meczu: mecz starej drużyny zawodnika po transferze **przeciw** nowej trafiał
do próbki nowej (Carlson `model_n` 5 przy 85 występach, McTavish 6 przy 88,
2026-10-13; `docs/sofa/evidence/sport_player_props_2026-10-13.md`). Błąd
mapowania, ale zmienia `p` modelu zawodnika, więc za przełącznikiem:
dotyczy przedmeczowej liczby SHADOW (`player_model.jsonl`), liczby z
SHADOW_SETTLE (`model_source: settle`) i `measure_player_props.py`; fit
(`fit_player_model.py`) odtwarza ją z `--player-team-from-side`. Wiersze
niosą `player_team_rule`; wyłączony = bajt w bajt jak przedtem. Line
evidence czyta `p` zapisane przed meczem, więc stosuje regułę swojego dnia
z konstrukcji. 2. połowa i 4. kwarta koszykówki: dogrywka
się nie liczy (operator, 2026-10-07) - rozliczane są z regulaminowych
kwart, także w meczu z dogrywką. Krecz (`RETIRED`) to zwrot. Kod 1,
gdy sport jest `NOT_CALIBRATED` albo brak `sport_fixtures.json` — artefakt i
tak powstaje, kupon piłki i tenisa buduje się dalej.

**Rynki pochodne sportów mierzonych za przełącznikiem
`epochs.SPORT_DERIVED_MARKETS_FROM_UTC`** (**włączony od 2026-10-14
14:50Z**, operator „1. 2. tak”, 10-14 mieszany; znacznik `sport_derived_v1`). Rynki, na które model wyniku już odpowiada, bez
nowego źródła danych (`shadow.DERIVED_MARKETS`): hokej - „Podwójna szansa”
606 i „N. tercja - podwójna szansa” 616 (czytane po id, sprawdzone na
ładunkach Superbetu z 2026-10-13: 1X / X2 / 12, kody 10 / 02 / 12, obok „Mecz”
640 z remisem - więc czas regulaminowy, rozliczane dokładnie jak
`result_1x2` / `period_1x2`); koszykówka - „Podwójna szansa”, „N. połowa -
podwójna szansa”, „N. kwarta - podwójna szansa” (regulaminowo, jak 777 / 763
/ 233400 / 779; nazwa z „dogrywką” odrzucona - tam nie ma remisu); siatkówka -
„<drużyna> wygra seta”, „<drużyna> wygra dokładnie N set(y)” (Tak / Nie) i
„Dokładna liczba setów” (3 / 4 / 5) z symulowanego wyniku w setach, jak
`exact_sets` 785. Koszykówka i siatkówka czytane **po nazwie** pod
syntetycznym id < 0 (ładunku tych rynków nie było pod ręką): nazwa albo
wynik, który nie pasuje, odpada - nic nie jest zgadywane. Podwójna szansa ma
nakładające się wyniki: devig proporcjonalnie do sumy 2
(`cs2.group_fair` „double”), marża grupy = połowa nadwyżki
(`cs2.group_overround`), czyli tyle, ile pokazałby szczebel 1X przeciw 2.
SHADOW zapisuje je w migawce (rekord z `derived_rule`), SHADOW_SETTLE
rozlicza, SPORT_CONFIDENCE wycenia z symulacji modelu wyniku. Od 2026-10-15
00:17Z krzywe z historii są zainstalowane dla hokejowych `double_chance` /
`period_double_chance` TEAM, koszykarskiego `double_chance` TEAM i
siatkarskich `team_sets_exact` NO / `team_wins_set` YES (jednostronna bramka
holdoutu, „Krzywe nowych rynków” w sekcji OFFER); każdy klucz „12”, połowy i
kwarty koszykówki oraz `sets_count` siatkówki krzywej nie mają i czytają tylko
własne rozliczone linie Superbetu klucza: do czasu >= 50 linii / 15 meczów w
kubełku `NO_LINE_EVIDENCE`. Wyłączony: migawki, SHADOW_SETTLE
i SPORT_CONFIDENCE bajt w bajt jak przedtem. Pomiar poza próbą na historii
(`scripts/sofa/measure_sport_derived.py`):
`docs/sofa/evidence/sport_derived_2026-10-14.md`.

**Koszykarska podwójna szansa jako para z 1X2
(`epochs.BASKETBALL_DC_PAIR_FROM_UTC`, od 2026-10-16 00:00Z; znacznik
`dc_pair_rule` = `basketball_dc_pair_v1`).** Superbet wystawia koszykarską
„Podwójną szansę” (i „N. połowa - podwójna szansa”) tylko jako 1X / X2, bez
12 - sprawdzone na żywo 2026-10-15 (5 z 30 meczów). Grupa podwójnej szansy
jest przyjmowana tylko w całości (`cs2.DOUBLE_CHANCE_SET`), więc do 10-16
ten rynek nie był czytany wcale (0 linii w 433 migawkach 10-14 / 10-15),
choć przełącznik był włączony, a krzywa zainstalowana. Od 10-16 niepełna
grupa koszykówki jest czytana jako pary dwustronne: każdy wybór przeciw
wynikowi regulaminowego 1X2 tego samego zakresu (mecz 777, połowy 763 /
233400, kwarta 779), który on wyklucza - 1X przeciw „2”, X2 przeciw „1”, 12
przeciw „X”. Te dwa wyniki dzielą wszystkie rozstrzygnięcia, więc p bez
marży i marża (`1/a + 1/b - 1`, reguła 15%) są dokładne. Para ma
syntetyczne id `dc_id x 100 - 1/2/3`, tę samą rodzinę i zakres co podwójna
szansa (czyta krzywą `basketball:double_chance|TEAM`, rozlicza się
regulaminowo); wynik 1X2 w parze to tylko cena (`partner_odds`), nigdy noga
ani rozliczony wiersz. Hokej, siatkówka i pełna grupa bez zmian; wyłączony -
migawki bajt w bajt (`tests/sofa/test_basketball_dc_pair.py`). Odczyt
analityka może nazwać stronę 1X / X2 / 12 (`contracts.READ_SIDES`, od
2026-10-15).

**Dziewięć nowych linii zawodników koszykówki
(`epochs.BASKETBALL_PLAYER_V2_FROM_UTC`, od 2026-10-23 00:00Z; znacznik
`player_v2_rule` = `basketball_player_v2`).** Operator zagrał 10-21
„Beringer - liczba trafionych rzutów wolnych: powyżej 0.5” - rynek, którego
SHADOW w ogóle nie czytał. Próba na żywo 2026-10-22 (NBA: 14486087
Philadelphia - Cleveland, 14486088 Oklahoma City - Denver) znalazła
dwustronne linie (obie strony wystawione) „Zawodnik - liczba …
(z dogrywką)”: trafionych rzutów wolnych 231804, rzutów wolnych 231805,
trafionych rzutów z gry 231806, oddanych rzutów z gry 231807 (Superbet pisze
„oddanych rzutów rzutów z gry”), trafionych / oddanych rzutów za 2pkt 231808
/ 231809, oddanych rzutów za 3pkt 231810, fauli osobistych 231811, strat
200985 - po ~14 zawodników na mecz w każdej rodzinie, tylko NBA (Euroliga,
EuroCup, ABA, ACB: brak). Każda czyta jeden klucz statystyk zawodnika z
`/lineups` (`freeThrowsMade`, `freeThrowAttempts`, `fieldGoalsMade`,
`fieldGoalAttempts`, `twoPointsMade`, `twoPointAttempts`,
`threePointAttempts`, `personalFouls`, `turnovers`); na 2 048 zapisanych
meczach (39 088 występów) klucze są w 99,96% występów, a punkty = 2 x za 2 +
3 x za 3 + wolne, z gry = za 2 + za 3 i trafione <= oddane zgadzają się
w każdym. `shadow.PLAYER_V2_MARKETS` czyta je od przełącznika (dzień
i zegar migawki); `p` daje `player_model` (model liczby `player_rate_v3`,
jak każda rodzina zawodnika koszykówki, stałe niedopasowane do tych rodzin),
SHADOW_SETTLE rozlicza z wiersza samego zawodnika, SPORT_CONFIDENCE bierze
je jak każdą linię zawodnika: krzywej nie ma, a `line_evidence.read` bez
krzywej nie stosuje offsetu puli, więc do >= 50 linii / 15 meczów w kubełku
`p` rodziny `NO_LINE_EVIDENCE` - pierwszego dnia nic nie drukuje.
Nieczytane: linie zawodnika 1. kwarty (240717 / 240719 / 240720 - brak
statystyk zawodnika per kwarta), progi „N+” (235311-235315, 238440-238446 -
jednostronne), „najwięcej punktów / zbiórek / asyst”, „pierwsze punkty /
zbiórka / asysta”, double / triple double. Relacje nóg (`leg_relations`):
rzuty jednego rodzaju łączą się (wolne trafione z oddanymi i z punktami,
za 3 z rzutami z gry), trafione rzuty zasilają wynik. Wyłączony - migawki
bajt w bajt (`tests/sofa/test_basketball_player_v2.py`); test w rejestrze
`T-BB-PLAYER-V2-calibration`.
Odtworzenie zainstalowanego modelu na historii (mecze od 2026-07-01, ~47
tys. występów na rodzinę, linia = połówka mediany próbki, nie linia
Superbetu): w paśmie 0,7-0,8 deklarowane / trafione np. wolne trafione
0,742 / 0,753, faule 0,738 / 0,747, straty 0,742 / 0,743, z gry trafione
0,735 / 0,723 (stare punkty 0,740 / 0,705); powyżej 0,8 rodziny rzutów
z gry zawyżają (z gry trafione 0,838 / 0,682 na 768).


### Siatkówka - model wymian (od 2026-11-06 17:30Z, `epochs.VB_POINT_MODEL`)

Operator przesunął przełącznik z 11-07 00:00Z na 2026-11-06 17:30Z („WŁĄCZ
JAK NAJWIĘCEJ RZECZY OD DZISIAJ"), według zegara budowy: 11-06 jest dniem
mieszanym (grupa ledgera „11-06 mieszany"), nogi wydrukowane wcześniej
zostają zablokowane.

Operator 2026-11-06: „instaluj to, co lepsze od obecnego estymatora; ceny nie
pobijemy". Linie siatkówki rynków `epochs.VB_POINT_MODEL_MARKETS` - zwycięzca
(745), handicap punktów (1069), suma punktów (230060), handicap setów
(100082), dokładny wynik w setach (785), zwycięzca seta (744), suma punktów
w secie (782), parzystość punktów (200896) - biorą p z modelu wymian
(`bet.sofa.volleyball_point_model` przez `bet.sofa.vb_point_pricer`), nie z
modelu wyniku: siła drużyny na skali logitu wymiany na moment startu (filtr
Kalmana na udziale punktów meczu, nowa drużyna startuje od średniej swojej
ligi), łańcuch zagrywki z side-outem (sety do 25, piąty do 15, przewaga 2,
zagrywa zwycięzca wymiany), 4 000 meczów symulowanych wymiana po wymianie z
ziarnem = id meczu Sofascore, orientacja Superbetu (team1). Mecz bez id strony
nie ma p (`NO_MODEL_P` - nigdy p modelu wyniku). Liczba setów, punkty z
przewagą, rynki drużynowe setów i liczba setów pochodna zostają przy modelu
wyniku. Noga ma pole `vb_point_model_rule` i `forecast_source:
vb_point_model`; SPORT_CONFIDENCE liczy się przy każdej przebudowie, więc
znacznik arkusza nie jest potrzebny.

Krzywe tych kluczy: krokowe przejście modelu po historii 2025-10-01..
2026-09-28 (25 051 meczów, 4,1 mln wierszy na liniach kwantylowych,
`sport_confidence.fit_curves`, MIN_BUCKET 200) w
`config/sofa_volleyball_point_curves.json`, nakładane przez
`sport_confidence.with_vb_point_curves` na kalibrację dnia według dnia i
zegara przełącznika (wybór pliku `calibration_path_for` jest tylko po dniu;
plik 11-06, z krzywymi okresów koszykówki, zostaje bez zmian; staged
`.next.2026-11-07.json` ma te same 16 kluczy - tam nakładka nic nie zmienia).
Nakładka działa też w `fit_line_evidence.py` i `verify_legs.py`. Dowody z
linii 11-06 dopasowane rano liczono od p modelu wyniku - ponowne
`fit_line_evidence.py --before 2026-11-06` po 17:30Z liczy te klucze od p
modelu wymian.
Dowody z linii tych kluczy liczone od p modelu wymian:
`data/line_evidence/volleyball_point_model_p.json.gz` (41 818 rozliczonych
linii 09-29..11-05; ścieżka potoku odtwarza p pomiaru dokładnie na 41 712 z
41 770 wspólnych linii), uzupełniane co rano przez
`scripts/sofa/backfill_vb_point_p.py` (krok 1b `refresh_line_evidence.py`).
Odłożona próba 10-20..11-05 (raz): Brier model - obecny ujemny w każdej
podłączonej rodzinie (handicap punktów -0,0048, suma punktów -0,0052,
handicap setów -0,0057, dokładny wynik -0,0014, suma w secie -0,0069,
zwycięzca -0,0059, zwycięzca seta -0,0033, parzystość -0,0007); >= 0,70 po
krzywej handicap punktów -19,7 pp (obecny -22,6 - dalej przeszacowuje),
handicap setów -0,2 pp (-3,0), zwycięzca +2,8 (+0,5), zwycięzca seta +1,8;
cena lepsza od obu we wszystkich rodzinach (fakt, nie bramka). E2E na kopii
2026-11-05 (zegar 09:00Z): nogi siatkówki 23 -> 40 (+18 / -1; 12 z nich to
zwycięzca seta), `NO_MODEL_P` 55 -> 7, żadna noga spoza zakresu nie zmieniona.
Pomiar: `docs/sofa/evidence/volleyball_point_model_2026-11-06.md`. Grupy
ledgera „11-06 mieszany", „od 11-07".

### Siatkówka - „1.Set/Mecz” (od 2026-11-22 00:00Z, `epochs.VB_SET1_MATCH`)

Plan D z `docs/sofa/history/PLAN_NOWE_RYNKI_2026-11-20.md` (operator
2026-11-20: „wykonaj go w całości”). Przełącznik według dnia i zegara budowy,
wymaga `VB_POINT_MODEL`; grupa księgi „od 11-22”. Wyłączony = artefakty bajt
w bajt jak przed nim (test).

- **SHADOW** czyta rynek Superbetu 230059 „1.Set/Mecz”: cztery strony
  „T1/T1”, „T1/T2”, „T2/T1”, „T2/T2” (zwycięzca 1. seta / zwycięzca meczu),
  tylko z dokładnej nazwy wyniku `"{drużyna}/{drużyna}"` - nazwy drużyn same
  zawierają „/” („ABEL/Moda (K)”), więc nic przybliżonego; nazwa pasująca do
  dwóch stron nie jest czytana; tylko pełna grupa czterech
  (`shadow.SET_MATCH_MARKETS`, kształt `cs2` „joint”). Rynek nie trafia do
  `shadow.MARKETS` ani `EXTENDED_MARKETS`, więc nigdy nie staje się rodziną
  „tylko z naszych rozliczeń” dopasowywaną z naszych dni. Rekord migawki ma
  pole `vb_set1_match_rule`; po włączeniu 230059 znika z `unmapped_prices`.
- **Wycena:** p z modelu wymian (`vb_point_pricer.in_scope` = suma
  `VB_POINT_MODEL_MARKETS` i `VB_SET1_MATCH_MARKETS`): wskaźnik „zwycięzca
  seta 1 i meczu” na tych samych 4 000 symulacjach co zwycięzca (745) i
  zwycięzca seta (744) - cztery strony sumują się do 1. Marża z grupy
  czterech (~13,8%; > 15% = `MARGIN_TOO_HIGH`).
- **Rozliczenie** (SHADOW_SETTLE): zwycięzca 1. seta z punktów seta 1,
  zwycięzca meczu z setów samego meczu (złoty set nie liczy się w niczym, jak
  przy 745). Poprawka: `cs2.grade_side` i `volleyball_point_model.win_loss`
  mają gałąź „wskaźnik” dla stron łącznych - wcześniej „T1/T1” spadałoby do
  gałęzi handicapu (wygrana = LOSS, przegrana = VOID).
- **Krzywe:** `set1_match|SAME` („T1/T1”, „T2/T2”) i `set1_match|SPLIT`
  („T1/T2”, „T2/T1”) w `config/sofa_vb_set1_match_curves.json` - krokowe
  przejście modelu wymian po historii Sofascore 2025-10-01..2026-09-28
  (27 908 meczów do pięciu setów, 111 632 wiersze, 4 000 symulacji, ziarno =
  id meczu, `sport_confidence.fit_curves`, MIN_BUCKET 200;
  `scripts/sofa/fit_vb_set1_match_curves.py` na kopii bazy). Nakłada je
  `with_vb_point_curves` tylko przy włączonym przełączniku, osobno od
  `config/sofa_volleyball_point_curves.json` (ten plik bez zmian). SPLIT
  nigdy nie dochodzi do 0,70 - drukuje się tylko SAME. Odłożona próba
  2026-09-29..11-20 (5 952 mecze, raz): SAME >= 0,70 realizacja - pewność
  +0,4 pp [-1,3; +2,2] na 1 877 meczach (reguła planu: >= -3 pp - zaliczona);
  dwa najwyższe kubełki (>= 0,925, ~120 wierszy każdy) przeszacowują o
  ~4-5 pp.
- **Dowody z linii:** p modelu wymian z `backfill_vb_point_p.py` (zakres
  poszerzony razem z `in_scope`); żadna linia 230059 nie była dotąd
  rozliczona, więc do pierwszych rozliczeń klucz czyta krzywą i wspólne
  przesunięcie siatkówki.
- **Noga** ma `vb_point_model_rule` i `vb_set1_match_rule`; nazwa Superbetu
  „1.Set/Mecz” / „{A}/{B}”; brak tożsamości z inną nogą (`SAME_EVENT_DEDUP`
  - to część wspólna 745 i 744, nie żadna z nich), relacja ZALEŻNA ze
  zwycięzcą i zwycięzcą seta. Weryfikator (`verify_legs.py`), audyt U3
  (`audit_variants.py`) i /kupon (`build_slip.py`) znają rynek według tego
  samego przełącznika. „Czy będzie 4./5. set?” zostaje nieczytane.
- **Testy z góry:** `T-VB-SET1-MATCH-calibration` (SAME >= 0,70, ±3 pp,
  >= 300 linii / >= 40 meczów, `fit_vb_set1_match_curves.py --forward`);
  testy, którym rośnie populacja drukowanych nóg
  (`T-PRICE-EDGE-VB-RAW-FORWARD` i sześć innych), mają w rejestrze
  zastrzeżenie i raportują też wynik bez tych nóg.
- E2E_PL

### Audyt pokrycia 2026-10-23 („ALL IN”) - przełączniki od 2026-10-24 00:00Z

Decyzja operatora 2026-10-23 ~13:50Z; raport
`docs/sofa/history/AUDYT_POKRYCIA_WDROZENIE_2026-10-23.md`, liczby i dowody
w `model-state.md` („Coverage audit 2026-10-23”). Każdy przełącznik czyta
dzień buildu i zegar buildu (`epochs._audit_1023_on`); wyłączony = dokładnie
stare wywołanie. Grupa księgi „od 10-24” (bez dnia mieszanego).

- **SPORT_IDENTITY, świeża strona i druga drużyna** (P2,
  `IDENTITY_FRESH_RECHECK_ALL`): odmowa przeczytana ze strony drużyny z cache
  na mniej niż 3 h przed startem jest sprawdzana na świeżej stronie bez
  względu na powód (nie tylko `NO_GAME_WITHIN_1H`), raz na drużynę na
  przebieg, a potem pytana jest strona drugiej drużyny (jej id albo id
  z zapytania). Pola rekordu `second_team_*`, `identified_by_second_team`.
  `NOT_ON_SOFASCORE` wymaga zgody strony drugiej drużyny: jeśli druga strona
  pokazuje mecz, ale go odrzuca (AMBIGUOUS, START_GAP...), zostaje
  `NO_GAME_WITHIN_1H` z polem `absence_contradicted_by_second_team`.
  Koszt: do ~180 dodatkowych zapytań dziennie (~15 s mostu).
- **Siatkówka, kotwica zapytania** (P4, `SPORT_QUERY_ANCHOR`, tylko
  siatkówka): gdy żadna strona nie ma rozwiązanego id, mecz to jedyny mecz
  drużyny z zapytania o dokładnej godzinie Superbetu, z nazwą tej strony
  >= 90 i słabą zgodą przeciwnika (weto: zapytanie przeciwnika wskazuje inną
  drużynę; dwa mecze = AMBIGUOUS). `match_method` QUERY_ANCHOR; mapa encji
  nie uczy się z niego nazw. Backtest 10-05..10-23: 0 złych wyborów na
  2 480, 11 odzyskanych meczów z 96 odmów (OK Maribor - ACH Lublana).
  Hokej i koszykówka zmierzone czysto, ale poza zakresem - decyzja operatora.
- **Zawodnicy hokeja z innych drużyn** (P3 / K7,
  `PLAYER_HISTORY_ANY_TEAM`, zbiór `PLAYER_HISTORY_ANY_TEAM_SPORTS` =
  hokej i piłka; piłka - punkt „Piłka, zawodnicy” niżej): próbka zawodnika przed meczem obejmuje też mecze
  drużyn-rówieśników (rywali obu drużyn z wczytanych meczów), czytane po
  stronie składu; liczą się tylko do jego próbki, nigdy do puli. Zawodnika
  nieobecnego w obu drużynach szuka się wśród rówieśników tą samą ścisłą
  regułą. Wiersz: `player_history_rule: "any_team_peers"`. Liczba
  rozliczeniowa SHADOW_SETTLE czyta to samo po dniu meczu. Pomiar 09-29..10-22:
  hokej lepszy (log loss -0,0018 [-0,0034; -0,0003], dodane strony
  skalibrowane), kosz wyłączony (dodane strony przeszacowane o 8,3 pp).
  Refit stałych hokeja niezainstalowany (nie lepszy). Stałe modelu mogą być
  rozwiązywane po dniu (`config/sofa_player_model.next.<data>.json`); dziś
  żaden plik nie jest przygotowany.
- **Mecz w liście obu drużyn** (P9, `PLAYER_BOTH_SIDES_LISTED`, hokej /
  kosz): mecz widziany tylko na stronie `last` jednej drużyny jest dopisywany
  drugiej jako rodzaj `last_side` (offline, z zapisanego payloadu,
  `sport_history.list_both_sides`; robi to każdy `refresh_sport_history.py`,
  samo `--both-sides-only`; 2026-10-23 ~15:20Z zapisano 42 892 wiersze).
  Czytelnicy `last` go nie widzą; model zawodników (liczba przedmeczowa
  i rozliczeniowa) czyta go od przełącznika, wiersz
  `player_lists_rule: "both_sides"`. `fit_player_model.py` czyta tylko `last`.
- **Reguły nazw** (P8, `NAME_RULES_1023`): CS2 „prospect” = znacznik składu
  „prospects” (Inner Circle Prospect / Prospects; SPORT_IDENTITY i
  rozliczenie), nick zawodnika w silniku CS2 jak w rozliczeniu
  (`cs2.MapResult.player`): najpierw dokładny nick w obu składach, prefiks
  (jeden nick >= 5 liter) dopiero, gdy żaden skład go nie ma; hokej: transliteracje w nazwiskach zawodników
  (Stuetzle / Stützle, Yegor / Egor; tylko równość złożonych tokenów, wiersz
  `name_rule: "translit_1023"`). Kosz nigdy nie składa (20 fałszywych par).
- **CS2, rating składu bez bramki id drużyny** (P7,
  `CS2_LINEUP_ELO_UNRATED`): para, której id drużyn nie mają po
  `MIN_MAPS_RATED` map, dostaje p z luki ratingu składu przez własną
  kalibrację (`cs2_engine.fit_unrated`); pary ocenione bez zmian.
  Walk-forward: 567 serii zyskuje liczbę, dodane skalibrowane (faworyt map
  +1,7 pp [-0,9; +4,3]). Linie z numerem mapy dla takiej pary czytają
  `p_map_nr` z członami kolejności map / puli dopasowanymi na parach
  z ratingiem; zmierzone na grupie bez ratingu (567 serii / 1 221 map,
  walk-forward): log loss -0,0017 [-0,0037; +0,0002] wobec wersji bez
  członów, faworyt +0,4 pp [-2,2; +2,8], nachylenie 1,08 - skalibrowane.
  Noga wyceniona tą kalibracją (bez niej nie ma liczby albo jest inna) niesie
  `lineup_unrated_rule: "cs2_lineup_unrated_1023"` (tylko nogi; rozliczone
  wiersze CS2 bez znacznika). Bez refitu krzywych.
- **CS2, `model_p` serii rozliczonych z samego wyniku** (P12,
  `CS2_SERIES_ONLY_MODEL_P`, wg zegara rozliczenia): tylko dla line
  evidence; serie sprzed przełącznika jednorazowo przez
  `settle_cs2.py --attach-series-only-model` (RUNBOOK, 10-24 rano).
  Rozliczenie CS2 biegnące w trakcie dopisywania zachowuje dopisane `model_p`
  (`settle_cs2.keep_attached_models`, ponowny odczyt pod blokadą); ponowne
  uruchomienie dopisywania jest bezpieczne (idempotentne).
- **Złoty set w siatkówce** (P13): mecz, po którym rozegrano złoty set
  (Sofascore AET / AGS), jest `FINISHED` i rozliczany z własnych setów
  meczu - zwycięzca z setów, nigdy z `winnerCode` (na 28 z 90 meczów w cache
  to zwycięzca dwumeczu); złoty set (`overtime`) nie liczy się do żadnego
  rynku (Regulamin 5.D.3.a). Rozliczenie to poprawka poprawności, na żywo od
  2026-10-23 bez przełącznika (0 rekordów do ponownego rozliczenia).
  Historia modelu wyniku czyta takie mecze od `VB_GOLDEN_SET` (89 z 90).
- **NCAA kosz w połowach** (P11, `BB_HALVES_LEAGUES`): WYŁĄCZONE - Superbet
  nie ma jeszcze NCAA kosza w ofercie, rozliczenie połów nie istnieje
  (`build_result` wymaga 4 kwart), krzywa kosza dopasowana bez NCAA. Wrócić,
  gdy mecz NCAA pojawi się w snapshocie SHADOW (~11-03).
- **Tenis, zwycięzca z wyniku w setach** (P14,
  `TENNIS_RATING_SCORE_WINNER`, od 10-24): mecz „Ended” bez `winnerCode`
  bierze zwycięzcę z pełnego wyniku w setach (nigdy krecz / walkower);
  mecz jest kobiecy, gdy którakolwiek strona ma „F”; SHEET `load_tennis_rating` czyta przełącznik po dniu i zegarze; +173 mecze
  historii, ruch p na 10-23 najwyżej 0,018.
- **Piłka, zawodnicy** (od 10-24): cienka próbka uzupełniana startami tego
  samego id w innych drużynach (P3, `PLAYER_HISTORY_ANY_TEAM_SPORTS` z
  piłką): rówieśnicy = przeciwnicy z właściwej próbki strony; najnowsze 20
  meczów każdego z nich przechodzi tę samą akceptację co próbka
  (`samples.peer_history`: zakończone, przed startem, bez towarzyskich, jeden
  wpis na mecz, RESERVE_SQUAD, jeden skład na id / cięcie P1), jeden wiersz
  na (mecz, rówieśnik), statystyki czytane z godziną startu (wiersz
  tymczasowy nie dowodzi zera), tylko składy z cache, nigdy po nazwisku.
  Pomiar powtórzony 10-23 na tej regule (mecze 2026-08-01..10-20, 3 371):
  dodane wiersze do druku 5 497 (562 mecze), realised - confidence +0,25 pp
  [-0,82; +1,28], dodane minus bazowe +0,07 pp [-1,03; +1,10] -> WŁĄCZONE.
  Slug Sofascore jako ostatnia reguła nazwy (P5, `match_rule
  "slug"`, SETTLE po `matched_name`). Zera spalonych z 0-0 drużyny (P6)
  wyszły gorzej - wyłączone. P1: strona z `ENTITY_CONFLICT` zachowuje
  najnowsze 10 meczów po starciu zamiast pustej próbki
  (`SAMPLE_CONFLICT_CUT`; `find_friendly_competitions.py` traktuje klucz
  `excluded_from_sample_conflict_cut` jako przejrzany).
- **Wyniki przyznane przy zielonym stoliku** (`AWARDED_EXCLUDED`, od
  2026-10-30 00:00Z; weryfikacja 10-29): mecz z `isAwarded` Sofascore (walkower
  po wycofaniu drużyny, wynik 3:0 / 0:0 bez połów i statystyk;
  `comparability.is_awarded_event`) wypada z próbek piłki (luka
  EVENT_NOT_FINISHED „awarded”) i z historii ratingu piłkarskiego w SHEET.
  Przypadek: walkowery Maardu 0:0 w próbkach goli Kalev i Kalju U21. SETTLE
  odrzucał je już wcześniej; model wyników hokeja / kosza / siatkówki nie
  czyta ich (brak tercji / kwart / setów). Krzywe piłki dopasowano z nimi;
  powtórka krzywych zna regułę (`calibrate_from_cache --awarded-excluded`:
  walkower dowolnego sportu wypada przed wyborem jednej kopii meczu, jak w
  SAMPLES; także cele drużyn i graczy) i każdy fit piłki ma tę flagę i
  zapisuje ją w `fitted_from.awarded_excluded` (rozciągnięcia, stan gry,
  krzywe łączone, waga ratingu, faza sezonu, dyspersja, 1X2 / DNB, podwójna
  szansa, incydenty; cache lub `--regate` innej reguły odmawia).
  `prepare_refit install` przy włączonym przełączniku odmawia powtórki bez
  tej flagi (`REPLAYABLE_SWITCHES`) i ostrzega o czytanym pliku dopasowanym
  z walkowerami (`AWARDED_FITTED_CONFIGS`; dziś każdy - każdy wymaga
  własnego fitu i zgody). Osobnego refitu nie było: 7,1% meczów
  (30 511 z 427 264, 2025-10-01..2026-10-28) ma walkower w ostatnich 10
  jednej ze stron, a rating goli bez walkowerów jest o +0,00011 [+0,00003;
  +0,00019] log-loss gorszy (`measure_awarded_scale.py`). Grupa księgi
  „od 10-30”. Dossier (`team_games`) liczy też jeden listing na mecz (Prat -
  Sant Rafel pod dwoma id), a dla meczów od 10-30 mecz przyznany przy
  stoliku zostaje w `last_games` z flagą `awarded`, ale wypada z
  podsumowania formy, stylu, zestawienia (`style.matchup`, podstawa WATCH
  `RYNEK:`), stawki ligi, metryk h2h i `joint_history`; tabela liczy jego
  punkty.
- **Liga drużyny po awansie / spadku w ratingu** (`RATING_DOMAIN_CURRENT_LEAGUE`,
  wyłączony): reguła „liga, w której drużyna gra teraz” (`RatingBook.
  current_league_domain`) zmierzona gorzej (`measure_rating_domain.py`,
  poza próbą 2026-07-01..10-28, pierwsze 20 meczów po zmianie ligi:
  log-loss goli +0,0177 [+0,0156; +0,0199], N 30 681); siatka okna × pamięci
  reguły modalnej też nie lepsza. Opóźnienie chroni: współczynniki awansowanej
  drużyny są zarobione w starej lidze.
- **Ściąganie przewagi faworyta w pucharze** (niewłączone): próg 2,0 / k 0,45
  dopasowane do 2026-06-30, poza próbą (puchary krajowe, N 4 166) bez
  poprawy z przedziałem bez zera (`measure_cup_supremacy_shrink.py`).
- **Refit a te przełączniki**: instalacja przy włączonych P1 / P3 (piłka) /
  P5 / P14 ostrzega (`replay_switch_warnings`) - `calibrate_from_cache`
  żadnego z nich nie odtwarza; `fit_sport_confidence.py` ostrzega dla P7
  (CS2) i P13 (siatkówka) i zapisuje `fitted_from.unreplayed_switches`.
  Nigdy nie odmawia. `rebuild_plan` nie ma znacznika P1 / P3 / P5 / P14:
  SAMPLES / SHEET dnia 10-24 zbudowane przed 00:00Z zostałyby na starych
  regułach.

## 10b. COUPON_ASSEMBLY — `11_coupon.json`, jedyny artefakt kuponu

`scripts/sofa/build_coupon.py --date <d>` (albo `run_pipeline.py --only
COUPON_ASSEMBLY`), offline. Wejście: `08_confidence.json` (profil kuponu `COUPON_PROFILE`,
epoka `stats_only`; odmowa, gdy jest inny albo starszy niż `05_sheet.json`,
weta, odczyty lub kalibracja) i `08_confidence_sports.json`. Wyjście:
**`runs/sofa/<d>/11_coupon.json`** (+ `11_coupon.md`) — nadzbiór formatu 08;
każdy czytelnik idzie przez `confidence.coupon_artifact()` (11, a dla dni bez
niego 08).

- Kolejność `confidence.coupon_order`: bloki po jednym meczu (`group_key`),
  ułożone po najlepszej nodze — pewność malejąco, wcześniejszy start, id
  meczu; w bloku pewność, rynek, linia. Bez kursu i EV w kluczu. Pozycje
  1..N.
- Nogi zablokowane (mecz już się zaczął, noga była w poprzednim wydruku —
  `12_printed.json`, `locked_print`, dla sportów `locked_sport_legs`) idą na
  górę, bez numeru, z `printed_under` (w tym `epoch`). Noga zdjęta przed
  startem zostaje zdjęta.
- Buildery B1.. (osobne strony PDF, odsyłacz przy bloku meczu).
- **Jedno zdarzenie — jedna noga** (`SAME_EVENT_DEDUP`, od 2026-11-08 00:00Z,
  audyt 2026-11-07, operator „TAK!”; `bet.sofa.leg_identity`): dwie nazwy
  rynku tego samego wyniku drukują się raz. Przykłady: „Obie drużyny strzelą
  w przynajmniej jednej połowie: nie” = „1. połowa / 2. połowa: Nie/Nie”;
  „<drużyna> powyżej 0.5 gola” = „<drużyna> wygra lub obie strzelą”; „nie
  0-0” pod czterema nazwami (gole powyżej 0.5, „1 lub powyżej 0.5”, „2 lub
  powyżej 0.5”, „BTTS lub powyżej 0.5”); hokej handicap ±0.5 = podwójna szansa
  / 1X2 (także w tercjach); koszykówka w 1. połowie i kwartach 1–3 (nigdy cały
  mecz — handicap liczy dogrywkę, 1X2 nie — ani 2. połowa / 4. kwarta, gdzie
  udział dogrywki w handicapie Superbetu nie jest sprawdzony); siatkówka handicap setowy ±2.5 =
  „wygra seta”; CS2 do dwóch wygranych map handicap +1.5 = „liczba map
  powyżej 0.5” (noga CS2 niesie `best_of`, bez niego nie ma dopasowania).
  Tożsamość to **logika** (piłka: ocena na każdej ścieżce wyniku do przerwy i
  końcowego graderami SETTLE), nigdy zgodność rozliczonych wierszy (DNB to nie
  podwójna szansa — remis zwraca jedno). Noga zablokowana zostaje, a jej
  świeży bliźniak wypada; wypada też świeży bliźniak zdarzenia zdjętego przez
  odczyt (`same_event_refused` — bliźniak nigdy nie był czytany); spośród
  świeżych zostaje ta już pokazana na wydruku, potem wyższy kurs, potem niższa
  pewność; reszta trafia do `removed_as_same_event` (z `same_event_as`).
  Wcześniej 667 wydrukowanych nóg 10-13..11-06 było drugą nogą już
  wydrukowanego zdarzenia — ledger liczył te wyniki podwójnie (ROI bez zmian,
  −5,27%; `measure_same_event.py`). Grupa ledgera „od 11-08”.
- `removed_by_reads`: nogi, które przeszły każdą bramkę, a zdjął je odczyt
  WATCH / NO_BET albo automatyczny `MODEL_ABOVE_OWN_SAMPLE`, z `reason`
  (`analyst` / `verifier` / `auto`). Dla nóg sportów weta i odczyty stosuje tu
  `coupon_sports.apply_reads` (z `period`).
  Podstawa zdjęcia (`report_check`, hook odsyła raport): od raportów z
  2026-10-27 fakt nowszy niż cena (`[WEB: domena, publ. <data>, fetched]`)
  albo defekt artefaktu (`DEFEKT: …`); od raportów z 2026-10-29 (operator
  2026-10-29: czynników rynku nie wolno pomijać) także - tylko dla WATCH -
  czynnik rynku z liczbami z dossier (`RYNEK: <czynnik>: <k/n>`,
  `context: "MARKET"`, rozliczany w księdze osobno): udział meczów, w których
  rywal pozwolił na linię (dla sumy: mecze obu stron), co najmniej 0,25 poniżej
  pewności nogi, albo dla OVER drużyny bez piłki (posiadanie < 50 **i**
  dłuższy kurs na wygraną z drabin `double_chance` / `result_1x2` w dossier;
  bez obu kursów (b) nie zachodzi - audyt 2026-11-22: przechodził na samym
  posiadaniu; mecz pucharowy między poziomami: sam kurs) jej rożne przy
  posiadaniu < 50% poniżej linii na >= 4 meczach - **sprawdza to kod** z wierszem
  `style.matchup` nogi w dossier (schemat >= 3; `report_check.market_findings`,
  merge_reads odmawia całego raportu: RYNEK ZAKAZANY / BEZ LINII / BEZ DOSSIER /
  BEZ WIERSZA / PONIŻEJ PROGU / INNE LICZBY; noga łączna „każda z drużyn”
  liczona jak suma na min(własne, rywala), jak w SETTLE); od raportów z
  2026-11-02 (operator 2026-11-01) w tenisie - tylko dla WATCH - także krecz
  gracza (`KRECZ: <gracz> <data>`, `context: "RETIREMENT"`, rozliczany w
  księdze osobno): mecz singlowy przegrany Retired / Walkover <= 14 dni przed
  startem, bez ukończonego meczu od tego czasu (`dossier.recent_retirement`,
  pole `sides.<strona>.retirement`) - sprawdza to kod
  (`report_check.retirement_findings`, merge_reads odmawia całego raportu:
  KRECZ TYLKO WATCH / BEZ TAGU / BEZ DOSSIER / NIEPOTWIERDZONY). Każdy analityk sprawdza czynniki rynku
  każdej rodziny (`.claude/skills/sofa-analysis-core/references/market-drivers.md`,
  z literatury); h2h, forma, tabela, luka model-próbka i `price_gap` nadal
  nie zdejmują nogi. Weto - te same źródła (`WETO BEZ FAKTU`); raport
  weryfikatora (`_weryfikacja`) sprawdzany tymi samymi regułami zdjęcia.
  **Stabilność nogi** (`epochs.STABILITY_LABEL_FROM_UTC` = 2026-11-16 17:00Z,
  operator 2026-11-16, tylko wyświetlanie): każdy odczyt scalony od tej
  chwili ma `stability` (`STABILNA` / `CHWIEJNA` / `BRAK_PODSTAW` - czy
  zmienna, którą rozlicza noga, jest dziś przewidywalna) i jedno zdanie
  `stability_reason`; bez nich hook odsyła raport (`STABILNOŚĆ:`), a
  merge_reads go odrzuca. Od raportów z 2026-12-16 odrzuca też STABILNA przy
  tenisowej sumie gemów 21.5 / 22.5 albo bez linii (`STABILNOŚĆ SPRZECZNA`:
  decyduje tie-break; to spójność etykiety, nie zmierzona przewaga).
  Gdy czytający się różnią, wygrywa CHWIEJNA
  (`veto.leg_stability`). Widać ją w PDF (`read_label`), w HTML (znacznik,
  filtry „chwiejne” / „stabilne”) i w kolumnie „czytana” /kupon („KEEP ·
  chwiejna: <powód>”); dziennik ma `by_stability`, audyt 7i - tabelę
  stabilności. **Nie zdejmuje nogi**: test wstecz (ślepa klasyfikacja
  11 391 par sekcja x noga z 10-26..11-15, rejestracja przed pomiarem)
  NIEZALICZONY - CHWIEJNA − STABILNA (trafność − 1/kurs) hold-out
  +0,3 pp [−3,0; +3,8], dev −1,3 [−3,5; +1,1]
  (`docs/sofa/evidence/chwiejna_noga_2026-11-16.md`); `STABILITY_REMOVAL`
  wyłączony, test prospektywny T-STABILITY-LABEL-FORWARD od 11-17.
- Kopia `read_requests` i zbiór do przeczytania
  (`confidence.legs_requiring_read`: pierwsze `READ_REQUIRED_SINGLES` = 30 (od 2026-10-09 00:00Z jednostką jest mecz: wszystkie niezablokowane nogi 30 pierwszych meczów kuponu, `READ_REQUIRED_EVENTS`, `read_unit: "event"` w artefakcie; od 2026-10-14 00:00Z, `READ_BY_VALUE_FROM_UTC`, 30 meczów o najwyższej wartości: pewność x kurs najlepszej niezablokowanej nogi meczu, pewność nogi piłkarskiej / tenisowej liczona najwyżej 1/kurs + 0,03, `confidence.read_value`, `read_order: "value"`; operator 2026-10-13)
  pozycji niezablokowanych, każda noga wydrukowanego buildera, prośby z
  `read_requests.json`). Prośba, która nic nie objęła, drukuje
  `UNMATCHED_READ_REQUEST`. **Odczyty na życzenie od 2026-11-02 00:00Z**
  (`epochs.READS_ON_REQUEST_FROM_UTC` / `epochs.reads_on_request`, decyzja
  operatora 2026-11-02; odczyty bez zmierzonej przewagi - audyt analityków
  10-26: zdjęte minus KEEP ROI -0,9 pp [-5,9; +4,2] - a rundy to największy
  koszt dnia): zbiór, `read_set.py` i kanał odczytów bez zmian, ale `/sofa-day`
  nie wysyła analityków przed wydrukiem; czytają tylko `/sofa-analyze` (także
  „okno”, „dodatkowo”) i `/kupon`, a odczyt, który powstał (analityk lub
  weryfikator), dalej zdejmuje nogę (WATCH / NO_BET → `removed_by_reads`).
  Audyt C3 (`audit_variants.audit_reads`, `on_request`) w taki dzień: noga
  zbioru wydrukowana bez odczytu to nie defekt, tylko jedna linia `notes (not
  defects)` („C3 <tag>: reads on request - <n> read-set legs printed
  unread”), brak `reads.json` też notatka; wydrukowana noga z WATCH / NO_BET
  dalej jest defektem C3. Weryfikator zostaje w `/sofa-day`.
- **Odczyty to adnotacja, defekty zdejmują** (`epochs.READ_REMOVALS_ANNOTATE`,
  kupony budowane od 2026-12-02 00:00Z; operator 2026-12-01, audyt harnessu;
  grupa księgi „od 12-02”): WATCH / NO_BET zdejmuje nogę tylko wtedy, gdy
  powód opiera się na prawdziwym defekcie artefaktu (`DEFEKT:`,
  `veto.defect_sourced` - nie odpoczynek / forma / h2h / tabela / rating);
  weto tylko jako `SAMPLE_UNINFORMATIVE` albo defekt. Każdy inny odczyt (fakt z
  sieci, `RYNEK:`, `KRECZ:`) zostaje na wydrukowanej nodze jako `read_flag`
  (PDF: „adnotacja: odczyt bez DEFEKT nie zdejmuje nogi”, HTML: „WATCH ·
  adnotacja”), a weto CONTEXT / PRICE / OTHER staje się odczytem NO_BET
  analityka („WETO <klasa>: …”) na swoich nogach (`veto.split_vetoes`).
  Noga z adnotacją liczy się do wyniku kuponu; test w przód
  T-READ-FLAG-FORWARD (`measure_read_value.py`, wiersze „kept, read_flag”).
  Pomiar: usunięcia analityków z oceny 10-27..11-30 - 85 nóg, trafność 0,882
  przy 1/kurs 0,809, ROI +9,2% [+0,7; +18,2]; zostawione nogi -4,7%. C3:
  wydrukowana noga pod odczytem z oceny to notatka, nie defekt (musi mieć
  `read_flag`). `/kupon` bez zmian - kupon z czatu dalej odrzuca nogę z
  odmową.
- **Struktura kuponu (od 2026-10-05, plan production grade F4.1-F4.4;
  adnotacja, niczego nie wybiera):**
  - `relations` — dla każdego meczu z ≥ 2 nogami każda para nóg z etykietą
    (`bet.sofa.leg_relations`): `SAME_VARIABLE_IMPLIES` (U2.5 ⇒ U3.5, pole
    `implies`), `SAME_VARIABLE_EXCLUSIVE` (O2.5 / U2.5, `complement`),
    `SAME_VARIABLE_OVERLAP` (O1.5 i U3.5), `DEPENDENT` (total vs drużyna,
    połowa vs mecz, rożne vs strzały, kartki vs faule, gemy vs sety, pochodne
    vs składniki, mapa vs seria) albo `INDEPENDENT_ASSUMED` (brak znanego
    związku — założenie, nie pomiar). Wielkość nogi jest wyprowadzana z mapy
    rynków (`metrics`, `players`, `derived`, `shadow.MARKETS`, `cs2.FAMILIES`),
    z okresem i stroną.
  - `ladders` — nogi jednego meczu będące tą samą zmienną (drabina szczebli,
    para OVER + UNDER): `ladder_no`, `label`, `rungs`, `over_under_pair`;
    singiel na drabinie niesie `ladder_no`. 10-05 (replay): 39 drabin wśród
    pozycji (98 nóg ze 157), 20 par OVER + UNDER; z nogami w grze 53 drabiny.
  - `exposure` — per mecz: pozycje, udział, suma pewności, nogi w grze,
    buildery, `worst_case_lost` (ile pozycji zabiera mecz, gdy wszystko na nim
    przegra); `top_positions_matches` — na ilu meczach stoją pozycje 1-30
    (10-05: 4).
  - `peer` na nodze i `peer_choice` w dokumencie (od
    `epochs.PEER_CHOICE_FROM_UTC` = 2026-10-08 08:10Z, decyzja operatora: „jak
    masz dwie nogi po 1.2 to zaproponuj tę z większą pewnością"; 10-08 to dzień
    mieszany) — **która z nóg jednego meczu o kursie w pasie ±`PEER_BAND` 0,06
    (różne zmienne; ta sama zmienna na dwóch szczeblach to drabina) jest
    pewniejsza** (`bet.sofa.peer_choice`). Pole `peer`: `preferred`, `peers`,
    `best` (najpewniejsza z sąsiadów albo ona sama), `d_confidence`,
    `band`. Na PDF ★ przy najpewniejszej, a słabsza nazywa pewniejszą i różnicę.
    **Adnotacja: żadna noga nie jest dodana, zdjęta ani przestawiona, żadna
    pewność się nie rusza.** Miara to sama pewność, bo żadna inna nie wygrała
    pomiaru (`docs/sofa/evidence/peer_choice_2026-10-08.md`): na 57 791
    rozstrzygniętych parach piłka / tenis (20 dni) pewniejsza noga wygrywa
    53,4% [52,2; 54,7]; rozmiar próbki, własny odsetek trafień, bliskie
    pudła, margines w sd, trafienia u siebie / na wyjeździe, ostatnie 5 meczów,
    popularność turnieju (Sofascore `userCount`) i flagi rezerwy / kobiet /
    pucharu / reprezentacji nie poprawiają jej poza próbą (leave-one-day-out);
    w hokeju, koszykówce i siatkówce różnicy nie da się zmierzyć (2 894 pary,
    49,7% [45,9; 53,6]). Pre-rejestrowany test na nowych danych:
    `T-PEER-CHOICE-edge`.
  - `stakes` na nodze piłkarskiej (`bet.sofa.stakes`, ta sama epoka): mecz
    o utrzymanie (`STAKES_SIX_POINTER`, oba kluby w odległości ≤ 3 pkt od
    linii spadkowej) albo o czołówkę (`STAKES_TOP4`, od linii 4./5. miejsca),
    po ≥ 55% sezonu w lidze ≥ 12 klubów; tabela z `data/cache/football_history.pkl`
    (to, co SHEET sparsował) na chwilę meczu. `effect` = `za` / `przeciw` nodze
    wg zmierzonego kierunku: mecz o utrzymanie ma średnio +0,20 kartki, +0,86
    faulu, -0,15 gola, -0,96 strzału (0,08-0,16 sd; rożne -0,17 [-0,36; +0,04]
    - nie do odróżnienia od zera), mecz o czołówkę +0,22 kartki i -0,19 gola. **Kontekst,
    nie korekta i nie bramka** (jak `MAKEUP_FIXTURE`); nie skorygowane o to, że
    kluby strefy spadkowej są słabe. Brak pliku historii = kupon bez flag,
    nigdy odmowa.
  - Stawka w grupie - reprezentacje i grupy Finals w tenisie (od
    `epochs.STAKES_GROUPS_FROM_UTC` = 2026-11-19 00:00Z, decyzja operatora
    2026-11-18; `bet.sofa.stakes_groups`): flagi dołączane do `stakes` nogi
    obok `STAKES_SIX_POINTER` / `STAKES_TOP4`, na PDF / HTML / md, w read
    secie i w dossier (blok `stakes`). Mecz grupowy reprezentacji (Liga
    Narodów UEFA, el. EURO / MŚ UEFA / CAF / CONMEBOL, el. PNA, Liga Narodów
    CONCACAF; granice z sekcji 4.2 pre-rejestracji
    `docs/sofa/evidence/stakes_prereg_football_2026-11-18.md`): stan każdej
    strony na chwilę startu - `STAKES_NATIONAL_MUST_WIN` (z NEED_POINT w
    puli), `ALIVE`, `SECURED`, `DEAD` („; tb” = zależny od kryterium przy
    równych punktach) - z zamrożonego modułu (`bet.sofa.stakes_state`, logika
    bez zmian, test parzystości), na tabeli grupy odtworzonej z listingów
    drużyn w cache. Te listingi odświeża przed kuponem krok
    `STAKES_LISTINGS` (decyzja operatora 2026-11-19;
    `bet.sofa.stakes_listings`, `scripts/sofa/refresh_stakes_listings.py`;
    miękki krok `rebuild_day.py` po FIXTURE_CHECK, planowany tylko gdy jest
    nierozpoczęty mecz rozgrywek z `stakes_groups.NATIONAL` - inaczej zero
    zapytań): strona 0 listingu `last` i `next` każdej drużyny grupy (obie
    strony meczu, potem pozostałe drużyny grupy, najwyżej
    `GROUP_MAX_TEAMS`), przez most i `SofaCache.save_entity_events`; strona
    pobrana w ciągu `FRESH_H` = 6 h (stała niedopasowana) nie jest pytana
    ponownie, chyba że pobrano ją, zanim mógł się skończyć mecz grupy, który
    pokazuje jako niezakończony (start + `GAME_H` 2,5 h); 403 / 429 /
    bezpiecznik zatrzymuje krok, kupon buduje się dalej (flagi tylko do
    wyświetlenia). Zapis: `runs/sofa/<d>/stakes_listings.json` (strony,
    odpowiedzi, liczniki zapytań). Pomiar 2026-11-14..18 (81 meczów
    reprezentacji): 23 `INCOMPLETE_GROUP` (el. PNA - brak meczów z
    października w cache) i 5 `STALE` (Liga Narodów CONCACAF B) - powód
    kroku. Nie zmienia żadnej nogi, pewności ani bramki, więc bez
    przełącznika epoki. Bez flagi: AMBIGUOUS, kobiety, rundy
    pucharowe, grupa z > 25% meczów wnioskowanych, `STALE` (mecz grupy
    rozpoczęty przed tym startem, a w cache niezakończony). Tenis: tylko
    `RR_DECIDED_SIDE` (grupa singlowa Finals, strona 2-0 / 0-2 po dwóch
    zakończonych meczach grupy). Pominięte, bo nie do wyliczenia wiarygodnie
    w chwili budowy: wszystkie flagi CS2 (w `cs2_series` i listingu esportu
    tylko zakończone serie, pobierane następnego ranka - brak bilansu Swiss /
    GSL z tego dnia, drabinki, `roundInfo`), tenisowe `TIE_DEAD_RUBBER` /
    `TIE_CLINCHER` (tie bez identyfikatora, liczba rubberów poza danymi,
    rubbery z tego samego dnia nierozliczone przy budowie). **Tylko
    wyświetlanie**: nie zmienia pewności, nie bramkuje, nie wchodzi do
    `read_value`, bez grupy księgi.
  - `price_gap` na nodze piłkarskiej i tenisowej oraz `price_gap` w dokumencie
    (od `epochs.PRICE_GAP_FLAG_FROM_UTC` = 2026-10-12 11:51Z, decyzja
    operatora 2026-10-12 po kuponach z 10-11, przesunięta przez niego na
    przebudowę kuponu 10-12 - dzień mieszany; `bet.sofa.price_gap`): noga,
    której pewność przewyższa 1/kurs o więcej niż `GAP` 0,03, dostaje flagę
    `CONFIDENCE_ABOVE_PRICE` z `over_price` i zmierzonym zawyżeniem tej grupy.
    Na PDF, HTML i w `.md`: „pewność +0,05 ponad cenę - takie nogi trafiały
    ~7 pp poniżej pewności, około ceny (piłka, 458 nóg 10-09..10-11)". Pomiar
    (`docs/sofa/evidence/price_gap_2026-10-12.md`,
    `scripts/sofa/measure_price_gap.py`): wydrukowane nogi 10-09..10-11 z
    pewnością > 1/kurs + 0,03 trafiały poniżej pewności - piłka 458 nóg /
    269 meczów, -6,8 pp [-12,0; -2,1], tenis 52 / 35, -18,6 pp [-31,0; -5,9] -
    a reszta była skalibrowana (piłka +0,3 pp); ten sam znak każdego dnia
    10-07..10-11. ROI tych nóg nie był mierzalnie gorszy (piłka -1,1% wobec
    -3,8%), więc przekłamuje drukowana liczba, nie pieniądze singli - ważne
    przy mnożeniu pewności w kuponie. **Adnotacja: żadna noga nie jest dodana,
    zdjęta ani przestawiona, żadna pewność się nie rusza.** Hokej, koszykówka,
    siatkówka i CS2 flagi nie dostają: hokej zmierzony tak samo nie ma
    zawyżenia (32 nogi, -1,2 pp [-15,1; +11,9]), koszykówka jest zawyżona po
    obu stronach ceny (-15 / -18 pp), siatkówka ma za mało nóg. Pre-rejestrowany
    test na nowych danych: `T-PRICE-GAP-flag`.
  - **CS2 dostaje tę samą flagę od `epochs.CS2_PRICE_GAP_FROM_UTC` =
    2026-10-21 00:00Z** (decyzja operatora 2026-10-20, po przegranej „BBL
    liczba map: powyżej 0.5" @1.44 - sama ta noga była 0,024 ponad ceną i flagi
    by nie dostała). Wydrukowanych nóg CS2 było za mało (80), więc pomiar
    (`scripts/sofa/measure_cs2_price_gap.py`,
    `docs/sofa/history/POMIAR_CS2_PRICE_GAP_2026-10-20.md`) idzie po wszystkich
    rozliczonych liniach Superbetu CS2 09-28..10-19, których `model_p` krzywa
    CS2 stawia na progu kuponu (pewność >= 0,70, x >= 0,90; bez dowodów z
    linii): 238 linii / 77 serii ponad ceną trafiało -18,6 pp [-27,1; -10,1]
    poniżej pewności, -2,1 pp od ceny bez marży; reszta +2,2 pp. ROI -8,8%
    [-23,1; +4,9] wobec -0,6% - znowu liczba, nie mierzalnie pieniądze. Zdanie
    na PDF / HTML: „... (CS2, 238 linii Superbetu 09-28..10-19)". Oflagowana
    noga CS2 ma też pewność uciętą do 1/kurs + `GAP` w kolejności czytania
    analityków (`confidence.read_value`) - dlatego przełącznik od następnego
    dnia. W dokumencie `price_gap.later_sports`. Test: `T-CS2-PRICE-GAP-flag`.
  - `rating_market_gap` na nodze piłkarskiej i podsumowanie
    `rating_market_gap` w dokumencie (od `epochs.RATING_MARKET_GAP_FROM_UTC` =
    2026-11-04 00:00Z, decyzja operatora 2026-11-04 „wdróż od dzisiaj";
    `bet.sofa.rating_market_gap`, liczone w CONFIDENCE, przenoszone przez
    COUPON). Dwa obrazy meczu: **nasz** - czyste centra ratingu z not SHEET
    (`05_sheet.json`: nota `FOOTBALL_RATING` wiersza `goals_total`, inaczej
    noty obu `goals_for`, inaczej „pure rating centres" noty wyniku) i
    **rynku** - dwa niezależne rozkłady NB goli (r = `FOOTBALL_RESULT_NB_R`)
    dopasowane najmniejszymi kwadratami (siatka 0,05..5,0 co 0,025) do
    prawdopodobieństw bez marży z `04_offer.json`: 1X2 „1" i „2", podwójna
    szansa „12", drabiny `goals_for` obu drużyn i `goals_total`. Mecz bez 1X2
    1 + 2 albo bez obu sum drużyn, albo bez ratingu - brak wpisu, nigdy
    zgadywanie. D = różnica goli faworyta rynku według rynku minus według nas
    (dla tej samej strony). Noga **zależna** od siły faworyta (faworyt -
    liczba goli poniżej, słabszy - liczba goli powyżej, wynik słabszego: 1X2
    słabszy lub remis, podwójna szansa słabszy+X, DNB słabszy, handicap
    słabszy +L, „słabszy/remis lub poniżej": `result_or_under` słabszy lub X,
    `dc_and_under` 1X gdy gospodarz jest słabszy; tylko cały mecz) przy D >=
    1,0 dostaje flagę `RATING_BELOW_MARKET_MARGIN` z `d`, λ rynku i ratingu,
    stroną faworyta i zmierzonymi liczbami. Na PDF, HTML i w `.md`: „rynek
    widzi faworyta (FC Seoul) o 2,1 gola mocniej niż nasz rating (rynek
    +2,53, rating +0,45) - takie nogi trafiały ok. ceny, poniżej pewności
    (wydrukowane 25.10-3.11: -3,4 pp wobec nóg bez rozjazdu [-9,3; +2,6])".
    Pomiar (`docs/sofa/evidence/rating_vs_market_disagreement_2026-11-04.md`):
    wydrukowane nogi zależne, D >= 1,0 minus D -0,5..0,5 - względem ceny dev
    (do 10-24) -6,1 pp [-11,7; -0,3], hold-out (od 10-25) +1,8 pp [-4,3;
    +7,5]; względem pewności dev -12,9 pp, hold-out -3,4 pp [-9,3; +2,6],
    wszystkie dni -8,6 pp [-13,0; -4,7] na 963 nogach / 360 meczach. Wynik
    idzie za ceną, liczba za ratingiem - ten sam mechanizm co `price_gap`.
    Nogi po stronie rynku (faworyt powyżej, faworyt wygra) nie są flagowane
    (realizowały się powyżej pewności). **Adnotacja: żadna noga nie jest
    dodana, zdjęta ani przestawiona, żadna pewność się nie rusza, nie wchodzi
    do `confidence.read_value`, sama nie jest podstawą WATCH / NO_BET; bez
    grupy epok księgi.** Podejrzenie (nie pomiar): puchary kontynentalne
    -16,8 pp względem ceny na 14 meczach hold-out - ponowny pomiar przy ~100.
    Test: `T-RATING-MARKET-GAP-flag`.
  - **Sekcja „Rynki statystyczne”** (od `epochs.STAT_SECTION_FROM_UTC` =
    2026-11-30 00:00Z, operator 2026-11-29 „ZRÓB WSZYSTKO”;
    `bet.sofa.stat_section`): COUPON_ASSEMBLY przy każdej budowie zapisuje
    `stat_section.json` z `08_refusals.json` — piłka, kartki / rożne / strzały
    / faule (bez propsów zawodników, bez goli), kurs 1,60–2,60, p ze statystyk
    − 1/kurs > 0,05 (sekcja) albo p ≤ 1/kurs (kontrola, niepokazywana). Noga
    wchodzi przy pierwszej budowie z tamtym kursem i p; jeśli wypadnie, zostaje
    z `still: false`. `KUPON_<d>.html` pokazuje nogi sekcji w bloku ich meczu
    (od 2026-11-30 bez osobnej zakładki; `bet.sofa.stat_section_view`), każdą z zestawieniem z
    dossier, sędzią (kartki), h2h jej licznika, stylem i odczytami analityków;
    `read_set.py --stat-section` (`/sofa-analyze sekcja`) pisze ich zestaw do
    `read_set_stat/` i dossier. **Tylko do wyświetlania: kupon, PDF, bramki i
    księga bez zmian.** Pomiar: −3,2% [−5,1; −1,3] przed podatkiem, −14,8% po,
    przewagi nad ceną nie ma (`docs/sofa/evidence/sekcja_statystyczna_prereg_2026-11-29.md`);
    test `T-STAT-SECTION-FORWARD` zostawia albo wycofuje sekcję.
    **Wyłączona od 2026-12-12 00:00Z** (`epochs.STAT_SECTION_UNTIL_UTC`,
    operator 2026-12-11 „TAK! RÓB WSZYSTKO!”): test NIEZALICZONY na 150
    meczach - sekcja − kontrola +0,52 pp [−5,3; +5,99], ROI −9,26% przed
    podatkiem, −20,15% po. Dni 11-30..12-11 przy przebudowie zachowują sekcję.
  - `lesser_loss` na nodze i podsumowanie `lesser_loss` w dokumencie (od
    `epochs.LESSER_LOSS_MARK_FROM_UTC` = 2026-11-11 14:55Z - operator przesunął
    z 11-12 00:00Z („WŁĄCZ TERAZ I PRZEBUDUJ"); prośba operatora
    2026-11-11: „chcę mieć to zaznaczane na kuponie"; `bet.sofa.lesser_loss`,
    liczone w COUPON z pól samej nogi). **Mniej zła noga** to singiel na
    rynku o marży < 8,6%, z pewnością najwyżej 4,7 pp pod 1/kurs i z próbką
    ≥ 20 meczów (progi zamrożone). Noga jednostronna (bez marży) nigdy. Stopień
    **„pewna"**: to samo i pewność ≥ 0,85. Pomiar
    (`docs/sofa/evidence/mniej_zle_nogi_2026-11-11.md`, wydrukowane single
    10-30..11-10, przed podatkiem): hold-out 11-05..11-10 mniej złe −1,7%
    [−4,6; +1,0] wobec −5,1% wszystkich; pewne +0,6% [−3,1; +3,9], weszło
    90,4% (dev to samo: +0,6%, 90,1%). Próg 0,85 wybrany po obejrzeniu
    danych. Po podatku każdy oznaczony stopień traci ~11-14% (wszystkie nogi ~−16,5%). Na PDF (zielone,
    pogrubione), HTML (zielony znacznik, filtry „mniej złe" i „pewne mniej
    złe") i w `.md`. **Adnotacja: żadna noga nie jest dodana, zdjęta ani
    przestawiona, żadna pewność się nie rusza; bez grupy epok księgi.** Test:
    `T-LESSER-LOSS-flag` (`scripts/sofa/measure_lesser_loss.py --from 2026-11-12
    --first-matches N`, różnica oznaczone − nieoznaczone jednym bootstrapem po
    meczach; wybór cech: `scripts/sofa/measure_leg_features.py`). Na dniu bez
    oznaczonej nogi HTML chowa oba filtry. W tabeli nóg już w grze PDF pisze
    sam stopień („PEWNA mniej zła noga" / „mniej zła noga"), pełne zdanie
    stoi przy nogach otwartych.
  - `coupon_form` / `removed_by_coupon_form` — pokrętła operatora z
    `config/sofa_coupon_form.json` (`docs/sofa/CONFIG.md`): domyślnie
    wszystko się drukuje (`ladder_form: "group"`, bez limitu na mecz); działają
    dopiero od `epochs.COUPON_STRUCTURE_FROM_UTC` (dzień ≥ 2026-10-06).
  - `builders_refused` / `builder_screen_prices` — F4.4, **wyłączone decyzją
    operatora 2026-10-05** („jeżeli chodzi o buildery to nie wyceniaj mi ich,
    sam będę widział”): `epochs.BUILDER_SCREEN_PRICE_FROM_UTC = None`, więc
    żaden builder nie odpada za brak kursu z ekranu, a PDF nie drukuje
    naszego kursu buildera (ani uczciwego, ani po narzucie, ani x, ani EV) -
    tylko nogi (każda z kursem pojedynczym Superbetu), łączne p i „kurs
    buildera: sprawdź na ekranie Superbetu”. Kurs wpisany przez operatora do
    `09_screen_prices.json` jest pokazywany jako jego notatka. Wybór buildera
    bez zmian (najwyższe łączne p meczu, wewnętrznie x po narzucie ≥ 0,90).
    Kod bramki (`…_UNTIMED`, `…_AFTER_START`, `…_OTHER_SLIP`,
    `BUILDER_SCREEN_X_BELOW`) zostaje, nieaktywny.

## 10c. FIXTURE_CHECK — czy mecz drukowany nadal jest grany (od 2026-10-05)

`scripts/sofa/run_fixture_check.py --date <d>` (albo `run_pipeline.py --only
FIXTURE_CHECK`), **most**, w przebudowie po OFFER, przed CONFIDENCE.
`/event/{id}` dla meczów drukowanych, kandydatów najbliższej budowy (F0.4) i
przesuniętych zegarów → **`runs/sofa/<d>/fixture_status.json`**. postponed /
canceled / abandoned → `FIXTURE_NOT_AS_SCHEDULED` (odmowa w CONFIDENCE). Świeży
start zastępuje zamrożone zegary RESOLVE dla bramki, blokady i
`capture_closing` (K12); bramka bierze wcześniejszy z niego i najnowszego
zegara Superbetu (`locked_print.kickoff_clocks`), więc mecz przesunięty na
później nie jest blokowany porannym startem. Bez
mostu: `UNVERIFIED` (pokazane, bez odmowy), kod 1. Odmowa (403 / 429, HTML
zamiast JSON, bezpiecznik otwarty albo wyzwolony) przerywa od razu, reszta
`NOT_ASKED`. Błąd przejściowy na jednym meczu (timeout mostu / 504, 5xx) —
jedna ponowna próba po 5 s, potem ten jeden mecz `UNVERIFIED` z powodem
(`NO_BRIDGE` / `PROVIDER_ERROR`) i sprawdzanie idzie dalej; dwa mecze z rzędu
porzucone tak = most leży, przerwa (2026-10-12 11:53–12:44Z jeden 504 czterokrotnie
zostawił 279–282 mecze `NOT_ASKED` na drukowanym PDF).

---

## 11. PDF — produkt

`scripts/sofa/build_coupon_pdf.py --date <d> [--out …] [--runs-dir …]` →
**`runs/sofa/<data>/KUPON_<data>.pdf`** i **`runs/sofa/<data>/12_printed.json`**

W dniu `stats_only` renderuje `11_coupon.json` (bez niego odmawia): nogi
zablokowane na górze, potem tabela „Pozycje” w kolejności pozycji, blok meczu
z godziną startu i oznaczeniem sportu (poza piłką), kolumny „pewność”
(skalibrowana), „model” (`forecast_p`, nieskalibrowany), kurs, x, marża,
próbka; buildery na osobnych stronach z odsyłaczem przy bloku meczu. Odmowy (kod 2): `STALE_CONFIDENCE` — `08_confidence.json`
starszy niż `05_sheet.json`, `vetoes.json`, `reads.json` albo kalibracja;
`STALE_COUPON` — `11_coupon.json` starszy niż `08_confidence.json`,
`08_confidence_sports.json`, `read_requests.json`, `09_screen_prices.json`
albo `config/sofa_coupon_form.json`. Potem zapisuje
`12_printed.json` (manifest wydruku), z którego następna przebudowa blokuje
nogi. Buildery: wyłącznie pozycje przechodzące `is_stakeable`, każda z
własnym śladem dowodowym. **`picks: 0` to odpowiedź legalna i częsta** — i zwykle jest
skutkiem narzutu korelacyjnego, nie braku danych.

**Nazwy jak na ekranie Superbetu** (od 2026-10-16, `bet.sofa.superbet_names`,
tylko wyświetlanie, żadna noga się nie zmienia): każda noga `11_coupon.json`
ma `superbet_market` i `superbet_selection`, czyli nazwę rynku i wybór
dokładnie tak, jak pisze je Superbet. Przykład: „3. tercja - Seattle Kraken -
liczba goli” / „poniżej 1.5”. Handicap ma postać „Seattle Kraken (1.5)”, z
liczbą tej strony, bez plusa, jak na ekranie. Nazwy rynków przeczytano
2026-10-16 z żywej oferty Superbetu (po jednym meczu z każdego sportu).
Drużyna albo zawodnik w piłce i tenisie ma pisownię z tablicy (`01_board.json`,
`board_sides`). Rynek, którego tabela nie zna, zostaje przy starej etykiecie;
nic nie jest zgadywane. W PDF kolumna „rynek” pokazuje nazwę z wyborem
pogrubionym, kolumna „linia” pisze „pow.” / „pon.”, a notki „słabsza o … niż
★” i nagłówki „ta sama zmienna” nazywają nogi tak samo. W HTML kolumna
„rynek” to ta sama nazwa (szukajka ją czyta). Nazwy nadaje COUPON_ASSEMBLY;
PDF i HTML nadają je przy renderze artefaktowi zbudowanemu wcześniej. Powód:
2026-10-15 kupon z czatu opisał nogę jako „Seattle +1.5 w 3. tercji”
(handicap tercji), a postawiony został sąsiedni rynek, „3. tercja - Seattle
Kraken - liczba goli: Poniżej 1.5” @1.21.

Oznaczenia na stronie (od 2026-10-01; pokazane, nie egzekwowane):

- **„ta sama zmienna Z<n>”** (dzień `stats_only`, od 2026-10-05, F4.2):
  przed pierwszym szczeblem każdej drabiny (`ladders` z `11_coupon.json`) wiersz
  nagłówka przez całą tabelę — mecz, zmienna, wszystkie szczeble z numerami
  pozycji, „jedna decyzja o jednej wielkości, nie N niezależnych zakładów”,
  para OVER + UNDER — i dopisek „ta sama zmienna Z<n>” przy każdym szczeblu,
  także w tabeli nóg w grze. Żaden szczebel nie jest zdejmowany (forma
  „jeden szczebel” to decyzja operatora, `ladder_form` w CONFIG.md). Pod
  pozycjami sekcja **„Ekspozycja na mecz”** (`exposure`) i, od 2026-10-06,
  lista **„Bet Buildery bez kursu z ekranu — nie na kuponie”**; builder
  wydrukowany pokazuje kurs z ekranu albo „brak kursu z ekranu”.
- **„ta sama drabina: N”** (dni przed epoką `stats_only`) przy singlu, gdy na
  liście stoi N szczebli jednej
  drabiny (ten sam mecz, rynek i podmiot, `confidence.ladder_key`), plus
  zdanie nad listą z liczbą takich drabin. Dwa szczeble jednej drabiny to
  jedno twierdzenie o jednej liczbie kupione dwa razy — 2026-09-30 kupon
  wydrukował na jednym meczu corners_total 12.5 poniżej, 11.5 poniżej i 7.5
  powyżej. Limit na
  mecz był testowany wstecz i jest decyzją operatora.
- **„start przed renderem PDF”**, gdy noga w chwili renderowania jest już
  w marginesie startu CONFIDENCE (`MIN_MINUTES_TO_KICKOFF`, wcześniejszy
  z dwóch zegarów) albo się zaczęła. CONFIDENCE bramkuje na swoim zegarze;
  PDF przerenderowany później z tego samego JSON-a drukował nogę po starcie
  bez słowa. Noga zostaje (rozlicza się JSON), jest oznaczona, a skrypt pisze
  `WARNING` na stderr.
- Bet Builder pokazuje wyłącznie **„kurs po narzucie”** (`odds_after_haircut`
  z `confidence.py`), nigdy iloczynu kursów nóg — Superbet tak slipu nie
  wycenia (zmierzony narzut 8,8–19,6%).

PDF renderuje się do pliku tymczasowego obok i jest przenoszony na miejsce
(`os.replace`): przerwany render nie zostawia uciętego `KUPON_*.pdf`.

To jest jedyny plik, który się stawia.

---

## 11a. CLV, boosty, metoda zdejmowania marży (od 2026-10-01)

Po przeglądzie praktyki (fora, systemy open source, narzędzia komercyjne)
dodane trzy pomiary — żaden nie zmienia kuponu:

- **CLV** (`capture_closing.py` + `audit_clv.py`): czy wydrukowana cena była
  lepsza od ceny zamknięcia Superbeta (pobranej 3–30 min przed meczem,
  zdjętej metodą potęgową). `EV_CLV = kurs wzięty × p zamknięcia − 1`,
  przedział z bootstrapu po meczach (`clv.cluster_ratio_interval`; poniżej
  20 meczów `MIN_CLUSTERS` drukowane jest „-” — przy dwóch meczach bootstrap
  może zwrócić tylko ich własne średnie, a `audit_clv` drukował
  [−9,67%; −3,18%] z 2 nóg 2 meczów). Rozrzut CLV na zakład jest ~10× mniejszy
  niż zysku, więc odpowiada w dziesiątkach nóg, a nie tysiącach. To
  zamknięcie bukmachera „miękkiego" — słabszy test niż zamknięcie ostrej ceny;
  linia, której Superbet nie rusza, to „nietestowane", nie „neutralne".
- **Boosty**: pojedynczy boost dostaje EV wobec swojego rynku sprzed podbicia
  z całym rynkiem zdjętym z marży (`Boost.fair_p`, `ev_at_fair`). Kombinacja
  nie dostaje żadnego prawdopodobieństwa (zasada: żadnej ceny kombinacji poza
  `confidence.py`).
- **Metoda zdejmowania marży** (`measure_devig.py`, 98 702 rozliczone strony
  09-20..30): potęgowa 0,20047, Shin 0,20038, proporcjonalna 0,20088 —
  potęgowa zostaje (Shin lepszy o 0,00009, przedział dotyka zera).
- **Ledger** podaje przedział ROI z bootstrapu **po meczach** (od
  2026-10-01; nogi jednego meczu dzielą jego scenariusz, a dzień też nie jest
  jednostką — przy dwóch dniach bootstrap po dniach zwracał tylko ROI tych
  dwóch dni). Poniżej 20 meczów kolumna pokazuje „- (<20 matches)”, a dzień
  zapisany bez rekordu per mecz (sprzed 2026-10-01) daje „- (no per-match record)” — pominięcie go
  zniekształciłoby przedział. Rekord dnia niesie `by_match`
  (`{mecz: [jednostki, rozliczone]}`) i `estimated_builders`: buildery
  rozliczone po szacunku `odds_if_product × haircut`, bo nie zapisano kursu
  z ekranu (7c „(szac.)”) — `audit_ledger` pokazuje je w osobnej kolumnie, bo
  to nie jest kurs, który Superbet wydrukował. Pierwszy odczyt (jeszcze po
  dniach, sprzed tej zmiany): oficjalny kupon 09-19..30 −1,8% [−9,0%;
  +11,1%] — przedział po dniach, nie do porównania z nowymi.
- **Czego to nie zmienia** (przegląd literatury i praktyki): model z samych
  wyników nie bije ceny na zwycięzcy (rynek zna składy, kontuzje, bramkarza);
  sumy niosą trochę informacji; rynki siatkówki są niezbadane. Przewaga u
  bukmachera „miękkiego", jeśli jest, leży w propsach, boostach i wolno
  poruszanych liniach — to hipoteza do pomiaru przez CLV, nie reguła.

## 12. SETTLE — rozliczenie dnia zakończonego

`src/bet/sofa/settle.py`, `scripts/sofa/run_settle.py --date <d>
[--include-unpriced]` → **`07_settled.json`**, `07_settle_skips.json`
i wiersze w **`data/sofa.db`** (`sofa_settled_row`). **Most.**

Nie ma go w `DEFAULT_SEQUENCE` i to jest projekt: puszczony na dzisiaj znajdzie
każdy mecz nierozegrany. Uruchamia się dla **D-1**, zanim ruszy dzisiejszy dzień,
bo konkuruje z nim o most.

- `PARTIAL` to normalny werdykt (mecze niezakończone, luki statystyk).
- **Wiersz, którego nie dało się ocenić, nie jest przegraną.** Liczenie ślepego
  wiersza jako przegranej zaniża model dokładnie tyle samo, ile liczenie go
  jako wygranej zawyża. Dlatego istnieje `07_settle_skips.json`.
- `--include-unpriced` ocenia też wiersze, których Superbet nigdy nie wycenił.
  Nie dotrą do fitu `K_PRICE` (`market_p` jest dla nich NULL z konstrukcji), ale
  są prawdziwymi prognozami i tylko one mówią, co zrobiła **cała** tablica.
- SETTLE to **jedyny pisarz, który stawia cenę Superbetu obok wyniku**, więc
  jedyne źródło dla `fit_k_price` i `MAX_LADDER_SIGMA`.
- **Termin zwrotu** (od 2026-10-13, Regulamin Zakładów Online 5.E.1.a z
  2026-02-10): mecz nierozegrany **do 23:59 następnego dnia czasu lokalnego
  miejsca meczu** po terminie z oferty jest anulowany (`settle.void_deadline`;
  strefa z kraju obiektu, rozgrywek albo - w sportach drużynowych -
  gospodarza, `config/sofa_country_timezones.json`, UTC gdy nieznany; w
  kraju o kilku strefach od 2026-11-24 - poprawka poprawności - decyduje
  miasto obiektu meczu, a w sportach drużynowych bez obiektu - stadion
  gospodarza: po nazwie miasta (`places`, nazwy niejednoznaczne pominięte),
  po `city.state` Sofascore (`subdivisions`), po współrzędnych do 75 km od
  miejsca z listy; nic z tego = strefa kraju jak dotąd; SAP Center i Indian
  Wells czytały wcześniej Nowy Jork, termin wypadał 3 h za wcześnie).
  Wcześniej kod czytał 48 h ze starego regulaminu (2022). Mecz przyspieszony
  o > 48 h - jak dotąd. Mecz przerwany (5.D.5: rynek rozstrzygnięty w chwili
  przerwania zostaje ważny, reszta anulowana) - jeszcze nieoceniany, otwarte.
- **Set nierozegrany** (od 2026-10-13, audyt C21): linia siatkówki na set,
  którego mecz nie dotrwał (3:0 nie ma 4. seta), to zwrot (VOID), jak mapa
  CS2 nierozegrana - Regulamin 5.E.1.h-i („w Zdarzeniu nie zostaną spełnione
  warunki”, „nie zostało zakończone oficjalnym wynikiem”;
  `shadow.set_not_played`). Wcześniej `UNGRADEABLE`; żadna drukowana noga
  tego nie dotyczyła.
- **Zwroty** (od 2026-10-05; krecz i walkower od 2026-10-07): mecz przesunięty
  poza termin zwrotu (`MOVED_BEYOND_VOID`), przyznany (`AWARDED`), krecz (`RETIRED`,
  status Sofascore „Retired", kod 92), walkower (`WALKOVER`), mecz odwołany
  (`CANCELED`, od 2026-10-12) albo wciąż przełożony / opóźniony po terminie
  zwrotu (`POSTPONED_BEYOND_VOID`, od 2026-10-12; przed nim
  zostaje `POSTPONED` i czeka na ponowny SETTLE) to zwrot
  (0 j.), nigdy przegrana i nigdy `sofa_settled_row` (trafia do
  `07_settle_skips.json`; `settle.REFUND_REASONS`).
- Mecz piłkarski rozstrzygnięty karnymi (kod 120) bez dogrywki (brak
  `extra1` / `extra2` / `overtime` w wyniku, `current` = `normaltime` +
  `penalties`; np. faza grupowa EFL Trophy) SETTLE rozlicza ze statystyk
  całego meczu - grał 90 minut (od 2026-10-12, `metrics.played_extra_time`).
  Po dogrywce (od 2026-12-04, poprawka; Superbet rozlicza statystyki za 90
  minut) licznik (rożne, faule, spalone, strzały, strzały celne, obrony,
  wrzuty, wybicia od bramki, odbiory; połowa ze swojego okresu) to 1ST + 2ND -
  tylko gdy statystyki mają okresy ET1 / ET2 i 1ST + 2ND + ET = ALL dla tego
  klucza (`metrics.regulation_statistic`; inaczej `INTERNAL_INCONSISTENT`);
  same ALL (bez połów) zostaje `EVENT_NOT_FINISHED`. Kartki (punkty, czerwone)
  i karne tylko z czasu regulaminowego (`time` <= 90, z doliczonym 90+N;
  kartka bez minuty = `CARD_HALF_UNKNOWN`). xG zostaje `EVENT_NOT_FINISHED`,
  zakłady na zawodników jak dotąd z całego meczu (brak statystyk zawodnika
  na okres). Gole zawsze z `normaltime`. Zaległe wiersze: `regrade_settled.py
  --extra-time` (`docs/sofa/evidence/statystyka_2026-12-04/extra_time.md`).
  Próbki i ratingi nadal pomijają oba rodzaje meczów (zmiana tam zmieniłaby
  to, co się drukuje).
- **Wynik do przerwy przepisany po meczu** (od 2026-11-24, poprawka): Sofascore
  dni po meczu potrafi wyzerować pierwszą połowę (`period1` 0:0 albo brak,
  `period2` = cały mecz, znacznik HT w zdarzeniach też 0:0), choć lista goli
  zachowuje minuty - ok. 1,2% zapisanych meczów piłki. SETTLE odmawia połowy
  (`HALF_TIME_DISAGREES`), gdy `period1` przeczy znacznikowi HT **albo**
  wynikowi do przerwy z samych goli (`metrics.goal_incidents_half_time`:
  wynik bieżący ostatniego gola do 45. minuty z doliczonym czasem). Ponowne
  pobranie zakończonego `/event` nie nadpisuje już zapisanego wyniku wynikiem,
  który zgubił pole albo niesie to wyzerowanie (`bet.sofa.detail_guard`,
  `SofaCache.save_event_detail`; zapis dostaje `score_guard`), a SETTLE ocenia
  wynik w tej zapisanej postaci. Wcześniej poranny sweep pobierał `/event` dla
  każdego meczu ponownie rozliczanego dnia i zastępował dobry zapis, a
  `regrade_settled.py` przestawiał na nim poprawne wiersze połówkowe: 81
  wierszy, 14 meczów, 11-07..11-22, w tym 4 drukowane nogi (Albania U21 -
  Andora U21 16435127: 3:1 do przerwy zapisane 11-22 jako 0:0).
  `scripts/sofa/repair_half_regrades.py` (domyślnie tylko raport, `--apply`
  zapisuje dziennik cofnięcia i przywraca; potem `record_results.py`) je
  znajduje. Próbki czytają kopie z listingów, przepisane tak samo (ok. 0,75%
  meczów z błędną połową) - naprawa tam zmienia druk i wymaga przełącznika
  (otwarte).
- Propsy zawodników tylko ze składu samego zawodnika (inaczej
  `PLAYER_AMBIGUOUS`); próbka dopasowana po tokenach rozlicza się po swoim
  `matched_name` (kandydat w drugim składzie — `PLAYER_AMBIGUOUS`); wejście z
  ławki to `PLAYER_NOT_STARTED` — zwrot, nie wynik (`void_legs`).
- Noga wydrukowana bez wiersza arkusza rozlicza się do
  **`07_settled_printed.json`**, nigdy do `sofa_settled_row`.
- Dzień bez `05_sheet.json` (usunięte 2026-11-19) SETTLE rozlicza ponownie z
  wierszy `07_settled.json`, a nigdy nierozliczone nogi wydrukowane i usunięte
  przez czytanie - ścieżką A4 do `07_settled_printed.json`; pozostałe
  nierozliczone wiersze arkusza przepadają (stderr `SHEET_RECONSTRUCTED`).
- Nogi sportów mierzonych nigdy nie trafiają do `sofa_settled_row` ani do
  `fit_confidence`; rozlicza je `settled.json` sportu (SHADOW_SETTLE /
  CS2_SETTLE) po id przypiętym w `sport_fixtures.json` — inne id to
  `NOT_GRADED:ID_CHANGED`. Przypięcia sprawdza
  `scripts/sofa/audit_settle_identity.py --from <d> --to <d>` (`ID_USED_TWICE`,
  `MOVED_GRADED`, `NAME_BELOW`, `ORIENTATION_IDS`, `ID_CHANGED`,
  `IDENTITY_STATE`, `IDENTITY_PENDING`; kod 0 / 1 / 2). Od 2026-11-24 pin
  `SPORT_IDENTITY:` z jedną stroną powyżej progu nazwy to
  `NAME_BELOW_BY_DESIGN` (pokazany, nie błąd): 1 128 takich `NAME_BELOW` z
  11-01..11-23 to były właściwe mecze (nazwy sponsorów / skróty), a audyt
  kończył się kodem 1 codziennie; pin z obiema stronami poniżej progu nadal
  jest znaleziskiem.

Granica metody, podana wprost: nie mamy historycznych cen Superbetu. Wstecz da
się mierzyć **kalibrację prawdopodobieństwa** (czy 85% znaczy 85%). **Nie da
się mierzyć ROI.** Nie raportuj drugiego z pierwszego.

Odczyt: `scripts/sofa/audit_settlement.py --date <d>` — **sekcja 7c to
prawdziwy wynik kuponu z PDF** (w dniu `stats_only`: tabela per sport ×
epoka, tabela sportów mierzonych po kursie z wydruku, „Suma kuponu”; zwroty
osobno); **7i „Nogi zdjęte przez odczyt”** — `removed_by_reads`, osobno,
nigdy w wyniku kuponu. Sekcje 7 i 7b to materiał wejściowy (legi i kandydaci),
**nie zakłady**. Potem `scripts/sofa/audit_day_deep.py --date <d>`
— czy pudło było **systematyczne** (środek w złym miejscu) czy **dyspersją**,
i czy dzisiejsze bramki nadal postawiłyby wczorajszy zakład.

---

## 13. FIT — stałe z rozliczonej tabeli

`scripts/sofa/fit_constants.py --db-path data/sofa.db --config-dir config`

**Poza `DEFAULT_SEQUENCE`, świadomie.** Przefitowanie w środku dnia psuje
porównywalność z wczorajszym przebiegiem: ten sam arkusz przeliczony na nowych
stałych jest innym arkuszem, i nikt już nie odróżni zmiany modelu od zmiany
rynku.

Szczegóły — który plik, kto go pisze, co znaczy `NOT_FITTED`, jak czytać
`half_match_coherence` — w [`CONFIG.md`](CONFIG.md). Od 2026-10-01
`fit_confidence.py` i `fit_constants.py` pomijają rynki pochodne
(`most_` / `handicap_` / `both_over_`), prior `K_CENTRE` jest liczony bez
ocenianego meczu (leave-one-match-out), a `calibrate_from_cache.py` składa
zduplikowane listingi — krzywe zmienią się dopiero przy **następnym** fitcie
między dniami (CONFIG.md §4).

---

## 14. Artefakty dnia

```
runs/sofa/<data>/
  01_board.json        BoardFixture[]     mecze z tablicy Superbetu
  02_fixtures.json     Fixture[]          tożsamość, OBA zegary, sędzia, runda, nawierzchnia
  03_samples.json      FixtureSamples[]   obserwacje per metryka, per strona + luki
  04_offer.json        FixtureOffer[]     wycenione szczeble + fetched_at_utc, unmapped_markets
  05_sheet.json        SheetRow[]         każdy szczebel wyceniony, z werdyktem i notkami
  06_coupon.json/.md   Coupon             single VALUE — NIE jest kuponem
  06_dropped.json      DroppedRow[]       każdy VALUE, który nie wszedł, z powodem
  07_settled.json      (tylko D-1)        ocenione wiersze; także do data/sofa.db
  07_settle_skips.json (tylko D-1)        czego nie dało się ocenić i dlaczego
  07_settled_printed.json (tylko D-1)     nogi wydrukowane bez wiersza arkusza, ocenione (nie do sofa_settled_row)
  08_confidence.json/.md                  legi i Bet Buildery piłki i tenisa (wejście SETTLE i refitu)
  sport_fixtures.json                     SPORT_IDENTITY: przypięte id Sofascore sportów mierzonych
  08_confidence_sports.json               SPORT_CONFIDENCE: nogi hokej / kosz / siatka / CS2
  fixture_status.json                     FIXTURE_CHECK: status i świeży start meczów drukowanych
  11_coupon.json/.md                      COUPON_ASSEMBLY: jedyny artefakt kuponu (pozycje, bloki, zablokowane, removed_by_reads)
  KUPON_<data>.pdf                        ★ produkt — to jest kupon
  12_printed.json                         manifest tego, co PDF wydrukował; z niego blokuje następna przebudowa
  13_results.json                         po rozliczeniu: wynik każdej drukowanej pozycji (oceny dziennika), z niego PDF / HTML w kolorach wyniku
  vetoes.json          Veto[]             kanał analityka; [] w większość dni
  reads.json           LegRead[]          werdykty o nogach (KEEP / WATCH / NO_BET)
  read_requests.json                      prośby operatora o dodatkowy odczyt (pozycja albo group_key)
  dossier/<sport>_<id>.json               teczka meczu dla analityków (bet.sofa.dossier, read_set.py / build_slip.py) - tylko podgląd, nigdy bramka;
                                          schemat 3 (10-29): wiersz style.matchup niesie klucz nogi, joint i price_gap (podstawa sprawdzenia RYNEK:);
                                          piłka od 2026-11-24: `market.win_prices` - pełnomeczowe szczeble 1X2 / podwójnej szansy z 04_offer
                                          niezależnie od rynków nóg (próg (b): kto ma piłkę; pole dodane, schemat bez zmian);
                                          read_set.py --event-ids <id,...> --dossier-dir <katalog>: wybrane mecze, teczki poza katalogiem dnia (test, scratch)
                                          piłka: blok `style` - ostatnie 10 meczów o stawkę ze statystykami każdej strony (rożne / strzały
                                          za i przeciw, dośrodkowania, kontakty w polu karnym, strzały zablokowane, xG, wielkie szanse,
                                          wejścia w tercję, długie piłki, wrzuty z autu, wybicia od bramki, posiadanie, rożne przy
                                          posiadaniu < 50% / 50%+ - koszyk < 4 meczów to notatka), `league` (stopa ligi) i `matchup`:
                                          każda noga rynku liczbowego - własne k/n obok tego, na ile pozwala rywal, dla sumy mecze obu
                                          stron, udział ligi; ten sam tekst to znacznik „zestawienie” przy nodze w KUPON html (pomiar
                                          10-29: podejrzenie; od raportów 10-29 podstawa WATCH „RYNEK:”, nigdy NO_BET);
                                          `build_slip.py --check` - własny builder operatora noga po nodze + łączne k/n nóg w meczach stron
  h2h.json                                h2h Sofascore każdego czytanego meczu (bet.sofa.h2h; --no-h2h pomija) - tylko dla dossier
  lineups_prematch.json                   skład Sofascore przed meczem (przewidywany / potwierdzony) i absencje (missingPlayers: missing / doubtful)
                                          każdego czytanego, nierozpoczętego meczu piłki / hokeja / koszykówki (bet.sofa.prematch_lineups,
                                          read_set.py / build_slip.py przed dossier; --no-lineups pomija); potwierdzony nie jest pytany ponownie,
                                          niepotwierdzony po 30 min; odmowa breakera = reszta NOT_ASKED. Tylko dla dossier (blok `lineups`):
                                          SAMPLES / SHEET / CONFIDENCE go nie czytają i NIGDY nie trafia do cache (sofa_event_stats.lineups_json
                                          to skład po meczu, z którego czytają próbki graczy i SETTLE)
  10_boosts.json/.md   Boost[]            boosty Superbeta — NIE są kuponem (run_boosts.py)

runs/sofa/cs2/<data>/   — obok dnia, nigdy w nim
  snapshots.jsonl      linie CS2 Superbeta przed startem serii (run_cs2.py, etap CS2)
  settled.json         te linie ocenione z danych Sofascore (settle_cs2.py, CS2_SETTLE)

runs/sofa/shadow/<sport>/<data>/   — sport: hockey | basketball | volleyball
  snapshots.jsonl      linie Superbeta przed startem meczu (run_shadow.py, etap SHADOW)
  settled.json         te linie ocenione z wyniku Sofascore (settle_shadow.py, SHADOW_SETTLE)

runs/sofa/ledger/results.jsonl            dziennik: jeden wiersz na (dzień, grupę) — official, official:pre_stats_only, removed:reads,
                                          measure:<sport>; record_results.py; czyta audit_ledger.py
                                          (grupy epok audit_ledger.EPOCH_GROUPS: ... od 10-09 / od 10-12 / 10-13 mieszany / 10-14 mieszany / od 10-15 - nigdy sumowane)
                                          (wiersze wariant / multi / sport:<sport> / rule:<sport> to wycofane warianty dni do 2026-10-05: czytane, nigdy łączone)
```

Od 2026-10-01 każdy artefakt etapu, PDF i plik fitu w `config/` jest
zapisywany atomowo (`src/bet/sofa/atomic.py`): do `<nazwa>.<pid>.<wątek>.tmp`
obok celu, potem `os.replace`. Etap przerwany w trakcie zapisu nie zostawia
uciętego JSON-a, który następny etap by przeczytał (albo odrzucił z błędem
wskazującym złą przyczynę).

`10_boosts.*` pisze `scripts/sofa/run_boosts.py --date <d>`, poza
`DEFAULT_SEQUENCE`: migawka każdego kursu z tagiem `price_boost` — kurs po
podbiciu, kurs sprzed podbicia i nogi, sklasyfikowane tą samą funkcją co
OFFER. Kolejne uruchomienie tego dnia dopisuje obserwacje, nie nadpisuje.
`audit_boosts.py --from <d> --to <d>` i sekcja 7f `audit_settlement`
sprawdzają, czy boosty trafiają częściej niż ich próg po podbiciu i przed nim.
Ocenić da się tylko boost, którego mecz jest na tablicy `sofa`, a każda noga
w arkuszu — API ofert Superbeta nie podaje wyników.

### CS2 — pomiar ceny, nie kupon

Od 2026-09-28 `sofa` mierzy Counter-Strike 2 obok kuponu. To **pomiar, nie
rynek na kupon**: pytanie brzmi, czy kurs Superbeta po zdjęciu marży już zgadza
się z tym, co się dzieje. Pomiar sam niczego nie bramkuje; od 2026-10-05
08:30Z migawki z `runs/sofa/cs2/` są wejściem SPORT_IDENTITY i
SPORT_CONFIDENCE (§10a), a `settled.json` rozlicza nogi CS2 na kuponie.

```
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d>   --only CS2         # kilka razy dziennie
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D-1> --only CS2_SETTLE  # rano, bridge musi działać
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_cs2.py --from <d> --to <d>
```

Cały dzień CS2 bez obsługi (zapis cen co 30 min do 23:30Z; z `--chain` o
23:30Z startuje pętla D+1, więc nocne serie D+1 mają ceny; następnego dnia o
05:00Z CS2_SETTLE dla D i D-1, potem przegląd D-7..D-2
(`settle_cs2.py --sweep-from <D-7> --sweep-to <D-2>` — tylko daty, których
`settled.json` brakuje albo wciąż ma czekającą serię, rozstrzygnięte offline
z plików), dziennik za D-7..D, krótki backfill
z poszanowaniem karencji i audyt do logu; druga pętla dla tej samej daty
odmawia, kod 2). Bez przeglądu seria, która wciąż czekała na D-2, nie była
już nigdy pytana i nie dochodziła nawet do `GAVE_UP` po 7 dniach (audyt
2026-10-01):

```
PYTHONPATH=src:. nohup .venv/bin/python scripts/sofa/cs2_daily.py --date <d> --chain \
    >> runs/sofa/cs2/daily_<d>.log 2>&1 &
```

Pętla czyta swój plan raz, przy starcie: pętla uruchomiona przed zmianą kodu
wykonuje stare kroki poranne aż do końca (jej następczyni z `--chain` ma już
nowy kod).

Strażnik (`cs2_watchdog.py --dates <d1,d2> --until <UTC>`) co 5 min: wznawia
padnięty `cs2_daily` (plik `daily_<d>.pid` bez `.done`), restartuje serwer
bridge, gdy nie nasłuchuje, ponawia CS2_SETTLE co godzinę, dopóki są serie do
ponowienia, i zgłasza `ALERT_TABS`, gdy karty przestały odpytywać — tego nie
naprawi sam, bo wymaga zamknięcia Chrome. Każda linia logu zaczyna się od
`WATCHDOG`.

- **CS2** (`run_cs2.py`) pyta tylko Superbeta (sportId 55): każdą pełną
  grupę wyników serii, która się jeszcze nie zaczęła (linie dwudrożne, a od
  2026-09-30 także dokładny wynik w mapach i parzystość rund na mapie, każda
  zdevigowana po całej grupie), dopisuje do `snapshots.jsonl`.
- **CS2_SETTLE** (`settle_cs2.py`) bierze ostatni kurs sprzed startu, znajduje
  serię w Sofascore (kategoria „Counter Strike”; drużyna e-sportowa jest osobna
  dla każdej gry), odtwarza mapy po kolei i ocenia linie dopiero wtedy, gdy mapy
  dają dokładnie wynik serii podany przez Sofascore. Seria w toku jest ponawiana;
  po terminie zwrotu (koniec następnego dnia; do 2026-10-13: 48 h) to `VOID` — Regulamin Superbeta 5.E.1.a;
  po 7 dniach bez oceny `GAVE_UP` (nasze). Od 2026-10-01 seria bez wierszy
  zawodników nie czeka w całości (`STATS_PENDING`, karencja 72 h): czekają
  tylko linie zawodników i zabójstw drużyny na mapie bez tych wierszy
  (`stats_pending`), a linie serii, map i rund są oceniane od razu — dawniej
  zwycięzca meczu wisiał dłużej, niż pętla kiedykolwiek sięgała (rozlicza po
  ~29 h i ~53 h). Seria bez wyników rund ocenia linie serii i liczy resztę
  (`series_only_skipped`; 09-30 zgubiło bez śladu 114 ze 154). `SETTLED`
  z `pending_sides` > 0 (`pending_reason` `SERIES_ONLY` / `STATS_PENDING`)
  jest pytany ponownie, a nieudana ponowna próba nigdy nie zastępuje ocen,
  które już są. Rekord ma `sofascore_start_utc` (od 2026-10-01), więc
  `IN_PLAY_PRICE` nóg sportów na kuponie (`sport_day.grade_legs`) działa też dla CS2. `settled.json` jest
  zapisywany pod blokadą (`<plik>.lock`): równoległe rozliczenie (strażnik,
  ręczne) zachowuje serie, których to nie dotknęło. Nazwy: sufiks „.gg”
  (Superbet „KUUSAMO” / Sofascore „KUUSAMO.gg”) i znaczniki składu kobiet
  („MIBR (K)” / „MIBR fe”, wcześniej 76,9 przy progu 82 — każda seria kobiet
  była `NOT_ON_SOFASCORE`) są składane; skład kobiet nigdy nie pasuje do
  męskiego.
- **audit_cs2.py**: pokrycie (stany i turnieje), potem dla każdej rodziny rynku
  kurs bez marży, trafialność, różnica, Brier, zwrot i marża; osobno faworyci
  i underdogi. Linie jednej serii są skorelowane — czytaj kolumnę `series`.

### Hokej, koszykówka, siatkówka — pomiar ceny, nie kupon

Od 2026-09-29 tak samo jak CS2, dla trzech sportów drużynowych, które Superbet
wystawia w dużej liczbie (29.09: hokej 49 meczów / 16 turniejów, koszykówka 70
/ 31, siatkówka 49 / 23). Pytanie jest to samo: czy kurs bez marży już zgadza
się z wynikiem? Od 2026-10-05 08:30Z migawki z `runs/sofa/shadow/` są
wejściem SPORT_IDENTITY i SPORT_CONFIDENCE (§10a), a `settled.json`
rozlicza nogi tych sportów na kuponie; `PARTIAL`/`FAILED` pomiaru nie blokuje
kuponu piłki i tenisa.

```
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d>   --only SHADOW         # kilka razy dziennie, tylko Superbet
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D-1> --only SHADOW_SETTLE  # rano, bridge musi działać
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_shadow.py --from <d> --to <d> [--sport hockey]
PYTHONPATH=src:. nohup .venv/bin/python scripts/sofa/shadow_daily.py --date <d> --chain \
    >> runs/sofa/shadow/daily_<d>.log 2>&1 &    # cały dzień bez obsługi: ceny do 04:30Z D+1, o 05:15Z settle D, D-1 i D-2 i dziennik za te dni, potem --chain startuje D+1
```

- **SHADOW** (`run_shadow.py`): Superbet sportId 3 (hokej), 4 (koszykówka),
  1 (siatkówka); e-hokej (157) i e-koszykówka (70) to symulacje i nie są
  czytane. Rynek rozpoznaje po `marketId` (jeden identyfikator na typ rynku we
  wszystkich meczach), stronę po `code` i po treści — gdy się nie zgadzają,
  linia wypada. Czytana jest każda pełna grupa wyników: linie dwudrożne
  (zwycięzca z dogrywką, sumy, sumy drużyn, handicapy, zakład bez remisu —
  całość, tercje, połowy, kwarty, sety), a od 2026-09-30 także 1X2 (1X2 bez
  remisu nie jest ceną), parzystość, set na przewagi (tak/nie) i dokładny
  wynik w setach (siatkówka), każda zdevigowana po całej grupie. Pyta o mecz, gdy startuje w ciągu `--horizon-h` (3 h) albo gdy dzień
  nie ma go jeszcze w ogóle; mecze następnego dnia w horyzoncie trafiają do
  pliku tamtego dnia (późne NHL/NBA po 00:00Z).
- **SHADOW_SETTLE** (`settle_shadow.py`): mecz znajduje resolverem RESOLVE
  (ten sam cache, bramki płci „(K)” i poziomu drużyny; okno 6 h). Szukanie
  jest zawężone do sportu (`&sport=`), czyta tylko pierwszą stronę
  `events/last`, a mecze wirtualne / e-sportowe („(Cyber)”, „(eSport)”,
  kategoria `virtual-*`) są odrzucane. Bramka przeciwnika jest łagodniejsza
  niż w piłce: pełny wynik nazwy bez markera „(K)” i osobno dla każdej części
  „sponsor/klub”, albo — gdy oba zegary zgadzają się co do 15 min — wspólne
  wyróżniające słowo przeciwnika, którego nie ma w nazwie szukanej drużyny
  (więc „Dynamo Moscow” nie potwierdzi sam siebie przez „moscow”).
  `/event/{id}` pyta świeżo i ocenia dopiero, gdy wynik się zgadza: suma
  okresów = `normaltime`, dogrywka tylko z remisu, sety = `current`. Gol z
  dogrywki jest w `current`, a w żadnym okresie. Mecz hokeja / koszykówki,
  który Sofascore podaje **bez okresów** (sam `current` i `winnerCode`), od
  2026-10-12 jest rozliczany z wyniku końcowego (`score_source: final_only`,
  `t1_reg` / `t2_reg`): rynki całego meczu, a regulaminowe tylko gdy wynik
  regulaminowy wiadomo (`normaltime`, albo `current` gdy nic nie mówi o
  dogrywce); kwarty, połowy i tercje — nie. Kod zwycięzcy musi zgadzać się z
  wynikiem. Wcześniej taki mecz był `DATA_MISMATCH` na zawsze (koszykówka:
  10–22 mecze dziennie od 10-07, m.in. NBL, Serie B, ligi kobiet Austrii i
  Grecji). Historia i dopasowania krzywych (`sport_confidence`) czytają takich
  meczów nadal nie. Mecz koszykówki NCAA mężczyzn
  (`score_model.BB_HALVES_COMPETITIONS`) z dwoma okresami to **dwie połowy**, nie
  kwarty (od 2026-11-05, `GameResult.halves`, `score_source: "halves"`): 1. / 2.
  połowa = jeden okres, kwarty nierozliczalne; wcześniej 136 meczów NCAA z
  10-22..11-04 było `DATA_MISMATCH` (tylko w SHADOW_SETTLE). Rynek bez „(z dogrywką)”
  liczy czas regulaminowy (rodziny hokejowe z dogrywką 613 / 617 / 621 / 653
  nie są mapowane, a NHL jest wystawiana **tylko** z nimi, więc żadna suma NHL
  nie jest mierzona — przegląd 2026-10-01); kwarta 4. i 2. połowa w koszykówce liczą się z okresów
  regulaminowych, także w meczu z dogrywką (operator, 2026-10-07). Gdy nie da się
  pewnie powiedzieć, która strona Sofascore to drużyna 1 Superbeta, oceniane
  są tylko sumy (`orientation_unclear: true`). Listing odwrócony (gospodarz
  Sofascore = drużyna 2 Superbeta) jest oceniany ze strony drużyny 1 —
  bramka orientacji RESOLVE jest tu wyłączona, bo settle sam czyta
  orientację. Zegar przedmeczowy to **wcześniejszy** z dwóch (start Superbeta
  i `startTimestamp` Sofascore), jak w piłce: gdy mecz zaczął się wcześniej,
  oceniana jest ostatnia cena sprzed prawdziwego startu, a gdy takiej nie ma
  — stan `NO_PRE_START_PRICE` (ostateczny, tylko dla meczu zakończonego).
  Wiek ceny (`minutes_before_kickoff`) liczony jest do tego wcześniejszego
  zegara. Brak odpowiedzi `/event` to
  `ERROR` (ponawiany), nigdy wynik z listingu. Stany jak w CS2; po 7 dniach
  `GAVE_UP` (nasze), nigdy `VOID` Superbeta. Mecz `NOT_ON_SOFASCORE` niesie
  od 2026-10-01 `miss` (`team1` / `team2`): pierwszą bramkę, która opróżniła
  szukanie danej strony (`CACHED_MISS`, `NO_SEARCH_RESULT`, `NO_CANDIDATE`
  z `search_teams`, `NO_LISTING`, `NO_GAME_IN_WINDOW` z `nearest_gap_h`,
  `GENDER_REFUSED` / `OPPONENT_REFUSED` z `in_window`), odczytaną z już
  opłaconego wyszukiwania i z cache, bez nowego żądania — 30 z 50 meczów
  siatkówki 09-29..30 skończyło jako `NOT_ON_SOFASCORE` i nic nie mówiło
  dlaczego. Każdy oceniony wiersz ma
  `minutes_before_kickoff` — wiek ceny; audyt dzieli po nim (sekcja 5).
  Koszt: mecz szuka tylko w pierwszej stronie `events/last` (~3–9 żądań na
  zimnym cache, ~1 s na żądanie przez bridge).
- **audit_shadow.py**: per sport pokrycie, cena vs wynik per rodzina,
  kierunek (OVER / drużyna 1), faworyci vs underdogi, mecze z dogrywką vs
  bez, wiek ceny. Sekcje 2, 2b, 4 i 5 biorą **jedną stronę każdej linii**
  (faworyta albo stałą) — obie strony razem dają średni kurs i trafialność
  0,500 z samej konstrukcji, więc różnica byłaby zawsze zerowa. Linie
  jednego meczu są skorelowane — czytaj kolumnę `games`. Kolumna `SE pp` to
  błąd standardowy różnicy liczony klastrami po meczu, a `read` mówi, co
  wolno z komórki wyczytać: `too few` (< 30 meczów), `noise` (różnica w
  granicach 2 SE), `lead only` (poza 2 SE, ale dane z < 7 dni), `signal`.
  Przy tylu komórkach mniej więcej co dwudziesta wygląda na sygnał
  przypadkiem — sygnał to pytanie na kolejne tygodnie, nie zakład.
- **Rynki zawodników (od 2026-09-29).** Hokej: punkty, asysty, celne
  strzały, punkty w przewadze, bilans +/-, zablokowane strzały, wygrane
  wznowienia, hity, obrony bramkarza. Koszykówka: punkty, asysty, zbiórki,
  trójki, przechwyty, bloki i kombinacje (P+Z+A, Z+A, P+A, P+Z). Tylko
  linie dwustronne, więc dewig działa jak dla drużyn. Rozliczane z
  `/event/{id}/lineups` (jedno żądanie na mecz, świeże), zawodnik dopasowany
  jak w piłce (`players.match_player`). Zawodnik, który nie zagrał
  (`secondsPlayed` 0 lub brak), to VOID — Superbet zwraca stawkę. Pudełko
  musi się zgadzać z wynikiem: w koszykówce suma punktów = wynik, w hokeju
  suma goli = wynik (gol z karnych może być w `current`) — inaczej żadna
  linia zawodnika z meczu nie jest oceniana (`player_box`). Znaczenie kluczy
  sprawdzone 2026-09-29: suma zawodników = statystyka drużyny w 12/12
  meczach (hokej: strzały, hity, bloki; kosz: asysty, bloki, przechwyty,
  trójki, punkty). Na żywo: 39/40 pudełek hokejowych i 34/40 koszykarskich
  spójnych. Od 2026-10-01 odpowiedź `/lineups` zakończonego meczu trafia do
  cache (`sofa_event_stats.lineups_json` było puste dla wszystkich 3052
  ocenionych stron zawodników), więc ocenę zawodnika da się sprawdzić na
  pudełku, z którego ją wzięto; pusta odpowiedź nie jest zapisywana.
- **shadow_daily.py**: jedna pętla na datę — druga odmawia startu (exit 2),
  gdy `daily_<d>.pid` wskazuje żywy proces `shadow_daily.py` tej daty; plik
  pid znika, gdy pętla się kończy. Pętla D łapie mecze D+1 tylko do ~07:30Z
  (ostatni snapshot 04:30Z + horyzont 3 h), dlatego `--chain` po porannym
  settle i audycie sam startuje pętlę D+1 (też z `--chain`) do
  `daily_<D+1>.log`. Łańcuch zatrzymuje się, zabijając pid z
  `daily_<d>.pid`. Rano po SHADOW_SETTLE (D, D-1 i D-2 — każdy dzień,
  który ma migawki) pętla zapisuje dziennik (`record_results.py --from
  <najwcześniejszy> --to D`). D-2 doszło 2026-10-01: przełożony mecz staje
  się `VOID` dopiero po terminie zwrotu (koniec następnego dnia; do 2026-10-13: 48 h), a settle D-1 o 05:15Z jest najwyżej
  ~35 h po nim — bez D-2 przełożony mecz nigdy nie był `VOID` i kończył jako
  `GAVE_UP`. Settle D-2 wypada 53–77 h po meczu; mecz już rozliczony jest
  zachowywany, pytane są tylko czekające.

**Historia i silnik.** `scripts/sofa/backfill_cs2.py --days 180` wczytuje z
Sofascore historię CS2 do tabel `cs2_series`, `cs2_map`, `cs2_player_map` w
`data/sofa.db`: serie, mapy (z dogrywką i połowami) i wiersze zawodników na
mapę. Drużyny bierze z migawek Superbeta i dokłada ich rywali (jeden krok).
Wznawialny — seria kompletna nie jest pytana ponownie; CS2_SETTLE dopisuje do
tych tabel każdą rozliczoną serię. **Kursów historycznych nie ma** (API ofert
Superbeta podaje tylko bieżącą tablicę), więc backfill nie przyspiesza pomiaru
ceny — daje historię modelowi.

Silnik (`src/bet/sofa/cs2_engine.py`) liczy dla każdej ocenionej linii
prawdopodobieństwo z historii sprzed startu serii (cięcie na wcześniejszym z
dwóch zegarów, rozliczana seria wykluczona po id):

- zwycięzca mapy i meczu — Elo na mapach, skalibrowane regresją logistyczną
  z członem gospodarza na własnych przewidywaniach „walk-forward” (tylko
  dane sprzed cięcia), i dokładny rozkład wyniku serii (Bo1/Bo2/Bo3/Bo5);
- zabójstwa/śmierci/asysty/headshoty zawodnika i zabójstwa drużyny —
  rozkład ujemny dwumianowy z `engine.nb_survival` (ostatnie ≤20 map), a gdy
  wariancja nie przekracza średniej — normalny z poprawką ciągłości;
- rundy na mapie — sama częstość bazowa z historii; rundy drużyny na mapie —
  częstość drużyny ściągnięta do częstości bazowej, a od
  `epochs.CS2_TEAM_ROUNDS_RACE_FROM_UTC` (2026-10-13 18:10Z, audyt B10;
  przesunięte przez operatora z 2026-10-14 00:00Z) z
  wyścigu rund (`cs2_engine.team_rounds_from_race`: rozkład wyniku mapy o
  prawdopodobieństwie wygranej z Elo, ten sam co handicap rund) - na żywo, przy
  CS2_SETTLE i w replayu historii; krzywa CS2 dopasowana na tym estymatorze
  (staged od 2026-10-13, od 2026-10-14 w pliku głównym). Walk-forward: log-loss -0,0213 [-0,0237;
  -0,0188] (`docs/sofa/evidence/cs2_team_rounds_race_2026-10-13.md`).

**Liczba map, handicap map i mapy drużyny nie dostają liczby.** Model ze
stałym p na mapę zawyżał serie trzymapowe (0,482 wobec 0,424 na 876 Bo3) —
prawdziwe serie są bardziej jednostronne. Na linii całkowitej remis (void)
jest wyłączany z obu stron. Zmierzone na historii 2026-09-28: zwycięzca
meczu 0,2423 wobec 0,2462 dla stałej, statystyki zawodników ≈ moneta —
silnik ledwo bije częstość bazową, a z ceną porównuje go dopiero CS2_SETTLE.

Backfill po odmowie Sofascore (403/429) zatrzymuje się od razu i zapisuje
`runs/sofa/cs2/backfill_cooldown.json` — kolejne uruchomienie odmawia startu
przez 12 h (`--force`, żeby nadpisać). Domyślnie `--max-minutes 6`: jedyna
odmowa w historii przyszła po ~8 min pełnej szerokości; backfill jest
wznawialny, więc uruchamia się go krótko i wielokrotnie.

**Ekspozycja zliczeń** (`epochs.CS2_COUNT_EXPOSURE_FROM_UTC` 2026-10-13
18:10Z, audyt B12, stała zgoda; przesunięte przez operatora z 2026-10-14
00:00Z): zabójstwa, śmierci, asysty zawodnika i
zabójstwa drużyny z wyścigu rund (W, L) x stawki na rundę
(`cs2_engine.ExposureBook`); log-loss nowy - stary -0,0135 / -0,0258 /
-0,0099 / -0,0380, wszystkie przedziały poniżej zera; headshoty gorsze
(+0,188), zostają przy próbce. Linie evidence tych rodzin dopasowano na
starym p; kontroli na liniach Superbetu 10-05..10-12 nie wykonano
(`docs/sofa/evidence/cs2_kills_exposure_2026-10-13.md`,
`docs/sofa/history/RAPORT_B11_B12_2026-10-13.md`).

**Udział zawodnika** (`epochs.CS2_PLAYER_SHARE_FROM_UTC` 2026-10-21 00:00Z,
zgoda operatora 2026-10-20): udział zawodnika w statystyce drużyny z ostatnich
`cs2_engine.SHARE_WINDOW` (40) map, ściągnięty do `SHARE_PRIOR` z
`K_SHARE_BY_STAT` (zabójstwa 8, śmierci 8, asysty 16, headshoty 4 - wybrane
walk-forward na historii); headshoty też z ekspozycji
(`ExposureBook.families`). `load_history` od 2026-10-20 odrzuca headshoty
wiersza, gdy headshots > kills (239 wierszy z 2025-10-27 - to one dały B12
wynik +0,188). Walk-forward 2026-04..09-27 (100 525 map-zawodnik, 4 477
meczów) przy linii emulującej Superbet: log-loss -0,00305 / -0,00111 /
-0,00402 / -0,01018, nachylenie kalibracji zabójstw 0,71 -> 0,87. Poprawka
kalibracji, nie przewaga: na 20 rozliczonych dniach Superbetu żaden wariant
nie dodaje nic ponad cenę (`docs/sofa/history/POMIAR_CS2_PLAYER_KILLS_2026-10-20.md`).
Grupa ledgera "od 10-21".

**Rundy serii** (`epochs.CS2_SERIES_ROUNDS_FROM_UTC` 2026-10-15 00:00Z,
zlecenie operatora 2026-10-14): `rounds_total`, `rounds_handicap`,
`team_rounds` całej serii z `cs2_engine.series_rounds_side_p` - liczba map
wygranych przez każdą drużynę z rozkładu serii (`SERIES_KAPPA`), rundy każdej
mapy z wyścigu rund pod warunkiem jej zwycięzcy; mapa nierozegrana nic nie
dodaje. Wycena w SPORT_CONFIDENCE, `model_p` przy CS2_SETTLE, odtworzenie w
historii dopasowania. Krzywe historii (`rounds_handicap|TEAM`,
`rounds_total|OVER`, `team_rounds|OVER`, z
`data/refit_new_markets_2026-10-15/cs2_series_rounds/`) **zainstalowane
2026-10-15 00:17Z** - operator zainstalował je mimo ostrzeżenia: bramka na
drabince linii historii je przepuszcza, ale na liniach Superbetu
09-28..10-13 strony z krzywą >= 0,70 trafiły 0,33 przy 0,74 (21 / 19 serii;
`docs/sofa/evidence/cs2_series_rounds_2026-10-15.md`, kontrola na nowych
danych `T-CS2-SERIES-ROUNDS-superbet`; raport
`docs/sofa/history/RAPORT_KRZYWE_NOWE_RYNKI_2026-10-15.md`). Line evidence
czyta je jak każdy klucz (tylko obniża). Parzystość rund nadal bez wyceny.

Pozostałe rodziny nie dostają liczby (nigdy zgadywanej). Stałe silnika są
`UNFITTED` i tak raportowane. `audit_cs2.py` sekcja 3b porównuje Brier kursu,
modelu i ich średniej na tych samych stronach; `--history` pokazuje zawartość
tabel i Brier Elo w teście wstecznym na historii.

Oceniane rodziny: zwycięzca meczu i mapy, liczba i handicap map, rundy (mecz,
mapa, drużyna) i handicap rund, zabójstwa drużyny na mapie oraz zabójstwa,
śmierci, headshoty i asysty zawodnika na mapie. Pomijane: zabójstwa z AWP
(Sofascore ich nie podaje), kombinacje, boosty, dokładne wyniki, rundy
pistoletowe.

Sprawdzone 2026-09-28: `display` mapy w Sofascore zawiera dogrywkę i wiersze
zawodników też (magic – GamerLegion, Ancient 19–17: 24 + 12 rund; sFade8 32–28,
REZ 28–27 — tak samo jak na dust2.us). 84 z 95 serii CS2 z tego dnia to
„Winners series 1x1” i „H2H Liga” — te same 3–4 drużyny co kilka minut —
których Sofascore nie ma; `NOT_ON_SOFASCORE` w pokryciu to głównie one.

Log całego przebiegu: `runs/sofa/run.log.jsonl` (jedna linia JSON na zdarzenie,
`run_id` spina etapy). Baza: `data/sofa.db`.

---

#### Model wyniku (od 2026-10-01) — pomiar, nie kupon

`src/bet/sofa/score_model.py` jest pierwszym modelem samego wyniku tych
sportów. Rating to ten sam `RatingBook` co w piłce (siła ligi, ściąganie
poza ligą), liczony na wyniku całego meczu w czasie regulaminowym
(koszykówka α 0,06, hokej 0,02 — wybrane po błędzie prognozy na historii
2026-03-01..07-15, sprawdzone na 07-15..09-29) i dzielony na okresy według
zmierzonych udziałów; siatkówka — punkty na set (α 0,04). Mecz jest
**symulowany**, a każda symulacja oceniana tym samym `shadow.actual_value` /
`shadow.grade`, którym rozlicza SHADOW_SETTLE, więc prawdopodobieństwo linii
ma dokładnie semantykę jej rozliczenia (czas podstawowy, dogrywka, karne,
push).

Co weszło (każde zmierzone na historii, w obu oknach):

- koszykówka: wspólny szok meczu (tempo) dopasowany metodą momentów na
  resztach kwart — kowariancja między drużynami 1,57 > wewnątrz drużyny
  0,73; średni Brier progów 0,18038 → 0,17972 (tune), 0,18450 → 0,18368 (test);
- hokej: gol do pustej bramki / 6 na 5 przy prowadzeniu 1–2 (0,2 / 0,05) i
  dogrywka ściągnięta do połowy ku monecie; 0,20558 → 0,20514 / 0,20373 →
  0,20353 (mały efekt, ale w obu oknach). Różnica 3 goli jest w historii
  częstsza niż 2 (0,203 vs 0,188) — podpis pustej bramki.

Co odpadło po pomiarze: mecz dzień po dniu (reszta +0,06 pkt, se 0,64 —
efekt NBA z literatury nie występuje w naszych ligach), mocniejsza separacja
drużyn (gorzej w każdym wariancie), wspólny szok Poissona w hokeju
(kowariancja −0,04), w siatkówce szum seta i model zagrywki (lepsza liczba
setów, gorszy zwycięzca).

Przeciw cenie Superbetu (`measure_score_model.py`, 09-29 + 09-30, bootstrap
po meczach; `measure_model_information.py` — test łączony: b ≈ 0 = model
nic nie dodaje do ceny):

| sport | mecze | Brier cena / model | blend 0,25 − cena [95%] | b [95%] |
|---|---|---|---|---|
| hokej | 100 | 0,2153 / 0,2190 | −0,0005 [−0,0029; +0,0019] | 0,12 [−0,55; 0,75] |
| koszykówka | 99 | 0,2345 / 0,2369 | −0,0014 [−0,0045; +0,0016] | 0,37 [−0,13; 0,96] |
| siatkówka | 16 | 0,2226 / 0,1950 | −0,0116 [−0,0290; +0,0025] | 1,13 [−0,19; 3,18] |

Test łączony per rynek: model niesie informację na **sumach** — hokej
b = 0,98 [−0,07; 2,14] przy wadze ceny c = 0,10, koszykówka b = 0,70
[−0,44; 2,26] — a na **zwycięzcy** cena wie więcej (hokej b = −0,38,
koszykówka −0,14, CS2 ok. 0): rynek zna składy, kontuzje i bramkarza.

Żaden sport nie przeszedł reguły wejścia (blend lepszy od ceny z przedziałem
bez zera na co najmniej dwóch dniach). Od 2026-10-05 08:30Z model wchodzi na
kupon nie jako blend z ceną, tylko przez krzywą kalibracji bez cen
(`config/sofa_sport_confidence_calibration.json`, §10a), a cena jest tylko
filtrem. Kandydaci do obserwacji: sumy hokeja i koszykówki, siatkówka. CS2: silnik dostał Elo zawodników (składy zamiast nazw drużyn; na
historii 0,2382 → 0,2368, bootstrap po seriach [−0,00268; −0,00025]), ale
wobec ceny przegrywa jak wcześniej (0,2026 cena, 0,2171 model, 32 serie).
Literatura (NBA/NHL/CS2) mówi to samo: model z samych wyników nie bije ceny;
zyski dają składy, bramkarz i połączenie z kursem.

## 15. Uruchamianie

```bash
# interpreter ma znaczenie: .venv niesie dwa. `python` to 3.12 i to on
# uruchamia pipeline; `pip` należy do 3.14 i instaluje tam, gdzie nikt nie
# zaimportuje.
.venv/bin/python -m pip install <pkg>      # dobrze
.venv/bin/pip install <pkg>                # po cichu bezużyteczne

.venv/bin/python scripts/sofa/ensure_bridge.py                                    # zawsze pierwsze: podnosi most, potem check_bridge

PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d>
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d> --only BOARD --run-id <id>
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d> --from-stage RESOLVE --run-id <id>
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <D-1> --only SETTLE

PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_confidence.py --date <d>                       # 08_confidence.json (piłka, tenis)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d> --only SHADOW            # świeża migawka sportów
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d> --only CS2
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d> --only SPORT_IDENTITY    # most → sport_fixtures.json
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d> --only SPORT_CONFIDENCE  # → 08_confidence_sports.json
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d> --only COUPON_ASSEMBLY   # → 11_coupon.json (= build_coupon.py)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <d> --only FIXTURE_CHECK     # w przebudowie, przed CONFIDENCE; most
PYTHONPATH=src:. .venv/bin/python scripts/sofa/build_coupon_pdf.py --date <d>                     # KUPON_<d>.pdf + 12_printed.json
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_variants.py --date <d>                       # C1–C3, U1–U3
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_settle_identity.py --from <D-1> --to <D-1>

PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_coupon.py --date <d>
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_settlement.py --date <D-1>
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_day_deep.py --date <D-1>

PYTHONPATH=src:. .venv/bin/python scripts/sofa/record_results.py --from <D-8> --to <D-1>           # dziennik runs/sofa/ledger/results.jsonl; zastępuje wiersze tych dat; oznacza wyniki na KUPON pdf / html (--no-mark: nie)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/mark_coupon_results.py --from <d> --to <d>          # 13_results.json + PDF / HTML w kolorach wyniku (samo, bez dziennika)
PYTHONPATH=src:. .venv/bin/python scripts/sofa/audit_ledger.py --from <d> --to <d>                 # odczyt dziennika: tabela na grupę i epokę, nigdy łącznie
```

Kody wyjścia: **0 = OK, 1 = PARTIAL, 2 = FAILED**. Wyjątek od 2026-09-30:
`record_results.py` kończy się `0` także wtedy, gdy pozycje jeszcze czekają (widać je w tabeli,
kolumna `pending`), `1` tylko przy `MISMATCH` (dwa oceniające nie zgadzają
się co do nogi — to defekt) albo nieczytelnym pliku, `2` przy awarii albo
(record_results) braku bazy.
Od 2026-10-01 etap `FAILED` **zatrzymuje etapy po nim** (domyślnie; dawne
`--stop-on-failure` jest przyjmowane, ale nic już nie zmienia). Etapy za nim
są raportowane jako `SKIPPED` i nie ruszają swoich artefaktów, bo każdy czyta
poprzedni: tego dnia zablokowana baza zatrzymała RESOLVE na 15 z 461 meczów,
a OFFER i SAMPLES nadpisały dzień tymi 15. `--continue-on-failure` to
świadomy wyjątek. RESOLVE przerwany wyjątkiem zostawia
`02_fixtures.json.INCOMPLETE`; OFFER, SAMPLES, SHEET, COUPON, CONFIDENCE i PDF
odmawiają go czytać (`UPSTREAM_INCOMPLETE`, kod 2), aż czysty RESOLVE usunie
znacznik. Baza działa w trybie WAL (czytający nie blokują zapisu), a zajęty
COMMIT jest ponawiany (`bet.sofa.db`).

Od 2026-10-01 rozliczenie nóg sportów mierzonych (`sport_day.grade_legs`) i
dziennik sięga `--from <D-8>`: noga, która po 7 dniach od startu wciąż czeka
(`NOT_ON_SOFASCORE`, `DATA_MISMATCH`), staje się `NOT_GRADED:GAVE_UP`, czyli
nierozliczona, a nie wiecznie „pending”. Noga CS2 z serii ocenionej częściowo
(`pending_sides` w `settled.json`) jest `PENDING:<pending_reason>`, nie
`UNGRADEABLE`, dopóki rekord nie jest ostateczny albo noga nie minie 7 dni.

**`PARTIAL` na RESOLVE / OFFER / SAMPLES to normalny kształt zdrowego
przebiegu**, nie awaria: zawsze jakieś mecze mają luki. Zatrzymuje wyłącznie
`FAILED`.

Budżet czasu pełnego dnia: **2,5–3 h**, z czego większość to SAMPLES.

---

## 16. Co w tym pipelinie jest słabe — i to nie są hipotezy

| rzecz | pomiar |
|---|---|
| selekcja singli jest antyselektywna wobec błędu w `p` | własność sortowania; single −20,4% wobec PDF +8,2% tego samego dnia (2026-09-20) |
| `K_PRICE` nie da się dopasować | krzywa Briera monotoniczna do `w = 0`: model przegrywa z ceną. Reguła plateau **odmawia** podania wartości i to jest informacja, nie brak |
| `MAX_LADDER_SIGMA` bez dywergencji | `NO_DIVERGENCE` na 80 148 wierszach: deklarowane ≈ realizowane w każdym paśmie |
| czytamy ~10% ekranu Superbetu | `unmapped_markets` = 21 290 na 2026-09-21 |
| rynki pochodne nie mają drabiny | nie mogą dziś trafić do kuponu — sufit podany wprost |
| bazy półmeczowe stoją na cieńszej populacji niż pełnomeczowe | `half_match_coherence` w `sofa_league_baselines.json` raportuje niespójność goli −13% / −17% |
| tenisowe rynki długości są przeszacowane o ~25 pp | zmierzone 2026-09-06, **świadomie niepoprawione** (ryzyko przeuczenia) |
| `games_won_for` jest bimodalne, a linia 11,5 leży w dolinie | jeden dzień: 10:17, 11:10, **12:159**, 13:84 |
| tenisa praktycznie nie da się zweryfikować zewnętrznie | statystyki gemów ITF nie są darmowe, a tenis to zwykle 2/3 tablicy |
| `pred_sd` nie jest zapisywane na wierszu | `p_central` odtwarza się tylko przybliżenie (5 z 63 poza tolerancją 0,024) — znane ograniczenie, nie znalezisko |
| `fit_confidence.py` fituje na nieskurczonym `p` | mediana rozjazdu 0,0291, p90 0,1322, 52,4% wierszy poza jednym kubełkiem — patrz `CONFIG.md` |

---

## 17. Twarde zasady

- Nigdy nie wymyślaj liczby, meczu, ceny ani dostępności rynku.
- Nigdy nie podawaj ceny łączonej (parlay / Bet Builder) spoza tego, co
  policzył `confidence.py`, i nigdy nie przedstawiaj `odds_if_product` jako ceny.
- Żadnego dobierania stawki, żadnego automatycznego stawiania.
- Nigdy nie czytaj, nie wypisuj i nie loguj wartości z `.env`.
- Nigdy nie przefitowuj stałych w środku dnia.
- Nigdy nie usuwaj notki `UNFITTED_CONSTANTS`, żeby raport lepiej się czytał.
- Rozliczony wynik jest faktem o dniu, **nie o decyzji, która go wywołała**.
  „Wygrało" nie wchodzi do uzasadnienia następnej decyzji.

## KUPON_<data>.html — widok z filtrami (od 2026-10-08)

Te same nogi z `11_coupon.json` co w PDF (`confidence.printed_singles` i
builderów), w jednym pliku bez serwera (`bet.sofa.coupon_html`, szablon
`src/bet/sofa/templates/coupon_view.html`). **Nie jest kuponem** - kuponem
jest PDF; HTML nie wycenia buildera i nie liczy stawki, a każda liczba
jest polem artefaktu (rekord rodzin usunięty 2026-10-31, niżej). Filtry: okno godzin
(Europe/Warsaw, minuty od lokalnej północy dnia), minimalna pewność,
minimalne x (pewność × kurs), kurs od-do, sport, turniej, rynek, kierunek, tekst,
„ukryj zablokowane", „tylko przeczytane przez analityków (z notatką)";
kolumny sortowalne; zawsze po meczu (od 2026-11-30 bez przełącznika „grupuj po
meczu”, niżej). Mecz, którego start z
`fixture_status.json` różni się od zegara nogi, ma znacznik ⚠ z godziną
FIXTURE_CHECK i godziną jego sprawdzenia (10-08: start z rana nie nadążał za
przesunięciem meczu).

**Jedna strona, mecz zwijany (od 2026-11-30, operator: „html łatwy i
przejrzysty do czytania, opcja zwijania wszystkich nóg meczu … NIE robić
tabów i podziałów, nie rozdzielać nóg meczu”).** Strona nie ma zakładek ani
osobnej sekcji „Bet Buildery”: każdy mecz to jeden blok (`tbody.mg` tabeli
nóg), a w nim kolejno nogi kuponu (w wybranym sortowaniu), Bet Builder meczu
(nogi z kursami pojedynczymi Superbetu, p łączne, „Kurs buildera: sprawdź na
ekranie Superbetu” - nigdy kurs buildera), nogi sekcji „Rynki statystyczne”
pod podnagłówkiem „sekcja statystyczna - nie na kuponie” (przerywana lewa
krawędź; kurs, p, 1/kurs, różnica w pp, pewność, „wypadła”, zestawienie,
sędzia, h2h, styl, odczyty) i zwinięte „wszystkie wyceny tego meczu (n)” -
każdy wiersz, który dzień wycenił dla tego meczu, rozpakowany przy pierwszym
rozwinięciu (`bet.sofa.priced_view`: zdarzenie niesie id Sofascore i start;
`priced_view.by_event` daje liczbę n przed rozpakowaniem). Mecz z samymi
nogami sekcji też jest blokiem. Nagłówek meczu (dotknięcie / przycisk z
`aria-expanded`) zwija i rozwija mecz; zwinięty nadal mówi: godzina, mecz,
turniej, sport, „za N min” / „rozpoczęty”, wynik (dzień rozliczony), liczby
(„7 nóg kuponu · builder · 3 w sekcji”), najwyższa pewność i x nóg kuponu.
Świeżo otwarta strona ma wszystkie mecze zwinięte (przegląd dnia); „Rozwiń
wszystkie” / „Zwiń wszystkie” przy wyszukiwarce; wpisany tekst rozwija
pasujące mecze. Tryb i ręcznie przełączone mecze zapisują się dla dnia
(localStorage `kupon:<data>:fold`). Filtr „pokaż”: kupon + sekcja
(domyślnie), tylko kupon, tylko sekcja, wszystkie mecze z wycenami (także
mecze bez nogi na kuponie i w sekcji - same wyceny); chip „sekcja
statystyczna” = tylko mecze z nogami sekcji. Nogi sekcji słuchają okna godzin,
sportu, turnieju, kursu, kierunku, rynku (wewnętrzny klucz rynku, ten sam
słownik co nogi kuponu), „nierozpoczęte”, tekstu, min. pewności i min. x
(brak pewności nie przechodzi ustawionego minimum); filtr pola, którego noga
sekcji nie ma (wynik, mniej złe, stabilność), ją ukrywa. Licznik mówi: mecze,
nogi kuponu i nogi sekcji. Od odczytów na żądanie (2026-11-02) strona nie
oznacza meczu „nieczytany” ani nogi buildera „nieczytana”; chip i filtr
„przeczytane” znikają w dniu bez żadnego odczytu. Telefon: lista sortowania
siedzi w otwartym panelu filtrów, przycisk zwijania to „Rozwiń” / „Zwiń”.
Druk: wszystkie mecze narysowane i rozwinięte (styl ekranu zwija, druk nie),
bez paska narzędzi i bez zwiniętych „wszystkich wycen”. Tylko widok: kupon,
PDF i bramki bez zmian.

**Wygląd pod iPhone'a i Maca (od 2026-10-26, operator).** Strona ma ciemny
motyw (`color-scheme: dark`, marginesy bezpiecznego obszaru iPhone'a). Poniżej
760 px szerokości każda noga to karta (rynek słowami Superbetu, tagi, odczyt,
pewność / kurs / x, linia, kierunek, próbka, marża, pozycja, wynik), od 761 px
zostaje tabela z przyklejonym nagłówkiem. Na górze przyklejony pasek:
wyszukiwarka, przycisk „Filtry” z liczbą aktywnych filtrów (panel ze
wszystkimi polami jest domyślnie zwinięty), lista sortowania (telefon nie ma
nagłówków kolumn) i chipy: sport z liczbą nóg, „nierozpoczęte” (start z
`kickoff_utc` przed chwilą otwarcia znika; także filtr w panelu), „przeczytane”,
„x ≥ 1”, „bez zablokowanych”. Filtry i sortowanie zapisują się w przeglądarce
(localStorage, klucz `kupon:<data>`) i wracają przy ponownym otwarciu tego
samego dnia; „Wyczyść filtry” je kasuje. Pod pewnością pasek: wypełnienie
= pewność (skala 50–100%), kreska = 1/kurs; zielony, gdy pewność × kurs ≥ 1 -
tylko rysunek dwóch pól artefaktu. Mecz rozpoczęty jest przygaszony, mecz za
≤ 90 min ma znacznik „za N min” (liczone przy otwarciu i po powrocie do
karty). Strona rysuje po 200 nóg (całe mecze), resztę dokłada przy
przewijaniu albo „pokaż więcej” - filtry, sortowanie i podsumowania liczą
zawsze wszystkie nogi. Render z wynikami (`--with-results`) ma w nagłówku
pasek weszło / nie weszło / nie wiadomo i trafność, jednostki, ROI z tabeli
podsumowania; karta nogi ma kolor wyniku, a wynik (słowo, typ, było) stoi
zaraz pod rynkiem, przed liczbami.

**Poprawki widoku (2026-10-26, przegląd po commicie 4d936558).** Strona z
wynikami nie ma chipu ani pola „nierozpoczęte” i nie przywraca go z zapisanych
filtrów (dzień rozliczony jest cały rozpoczęty - zapisany wieczorem filtr
ukrywał rano każdą nogę); noga zablokowana nie jest tam przygaszona (na
rozliczonym dniu zablokowane jest prawie wszystko). Tabela podsumowania na
telefonie to bloki po sporcie, każda kolumna z etykietą, bez przewijania w bok.
Pola liczbowe panelu przyjmują przecinek (polska klawiatura iPhone'a).
Pola wyboru panelu na telefonie stoją przy swoich podpisach. Lista płaska
podaje datę startu z innego dnia („00:30 (10-27)”), builder też. Builder
słucha filtra sportu (sport jego meczu z nóg pojedynczych; mecz bez nogi
pojedynczej - pokazany zawsze) i turnieju; linia i strona nogi buildera są w
wierszu z pewnością, nie po raz drugi przy słowach Superbetu. „Za N min” i
„rozpoczęty” odświeżają się co minutę na otwartej stronie (bez przerysowania
listy). Druk zawsze w tabeli (strona A4 jest węższa niż 760 px - karty dawały
prawie dwa razy więcej stron), bez panelu „Co pokazuje ta strona”. Etykiety
kart (`--dim`) mają kontrast ≥ 4,5:1.

Druga runda tego samego dnia: na telefonie pod paskiem narzędzi stoi nazwa
meczu, którego nogi właśnie widać (karta jej nie powtarza; dotknięcie
przewija do nagłówka meczu; znika przy otwartym panelu i bez grupowania).
Noga, której odczyt jest taki sam jak nogi tuż nad nią w tym meczu, pokazuje
w skrócie „to samo uzasadnienie co przy nodze wyżej” (pełny tekst po
rozwinięciu bez zmian). Esc zamyka panel filtrów. Widok „Wszystkie wyceny”
nazywa sport po polsku. HTML porcji 200 nóg powstaje dopiero przy jej
rysowaniu (filtr przy 7970 nogach: ~8 ms zamiast ~23 ms na Macu).

**Notatki analityków (od 2026-10-22, tylko wyświetlanie).** Każdy odczyt z
`reads.json`, który CONFIDENCE dołożył do nogi (`leg["reads"]`), jest na nodze:
w HTML rozwijana notatka (werdykt, autor - analityk / weryfikator / automat -
i pełne uzasadnienie; widać werdykt i początek tekstu), znacznik
„przeczytana" przy KEEP (WATCH / NO_BET jak dotąd na czerwono); do
2026-11-29 mecz bez żadnej przeczytanej nogi miał znacznik „nieczytany” (od
2026-11-30 usunięty - odczyty są na żądanie). Noga buildera
nie niesie odczytów - pokazuje odczyt tej samej nogi pojedynczej (klucz
`coupon_results.key_of`), bez odczytu w HTML nic (PDF: „nieczytana”). Filtr „tylko przeczytane" liczy
nogi z notatką (wcześniej: nogi z zestawu do czytania
`confidence.legs_requiring_read`, także te, do których odczyt jeszcze nie
dotarł). PDF (`build_coupon_pdf.read_label`): pod nogą każdy werdykt z
autorem, godziną scalenia (UTC), tagiem kontekstu i całym uzasadnieniem
(od 2026-10-26; wcześniej 140 znaków; najgorszy werdykt pierwszy); noga
buildera bez odczytu - „nieczytana". Niczego nie bramkuje; render wstecz
pokazuje odczyty dnia, który je ma (10-22: Gengel - Lanik bez odczytu,
Bondioli - Forti KEEP).

**Pełne analizy meczów (od 2026-10-26).** Za jednozdaniowym odczytem stoi
sekcja meczu w raporcie analityka - dotąd rozrzucona po kilkudziesięciu
plikach `_analiza_*_r<n>.md` dziennie (10-25: 50 plików, 1,4 MB).
`merge_reads.py` tnie każdy scalany raport na sekcje meczów (nagłówek z
tokenem `sofa:<id>`, w starych raportach - obie nazwy drużyn) i zapisuje je
w `analyses.json` (`bet.sofa.analyses`; po meczu, najnowsza pierwsza, autor,
raport, czas, liczba źródeł `[WEB:`, czy był przegląd kontekstu).
`build_analyses.py --date <d>` odbudowuje plik z raportów na dysku (dzień
sprzed zmiany, ręczna poprawka raportu). HTML: pod notatką nogi rozwija się
„analiza meczu" - pełna sekcja analityka (i weryfikatora), renderowana dopiero
po rozwinięciu; nogi bez odczytu, ale z przeczytanym meczem, też ją mają.
PDF: przy meczu odnośnik „analiza meczu: A<n>", a na końcu „Aneks: analizy
meczów" z najnowszą sekcją analityka i weryfikatora każdego wydrukowanego,
przeczytanego meczu (10-25: ~70 stron). `read_set.py` dokłada nodze meczu
już analizowanego tego dnia `prior_analysis` - analityk kolejnej rundy czyta
tę sekcję (i ostatni pełny przegląd, `full_pass_report`, gdy to delta) i
robi tylko przegląd zmian, zamiast całego dossier i sieci od nowa; pełny
przegląd powtarza po 6 h od ostatniego pełnego. Raporty kuponów czatowych
(`_kupon_`) nigdy nie trafiają do `analyses.json`; weryfikator pisze sekcję
meczu (`### … · sofa:<id>`) dla każdej nogi, której by nie postawił. Tylko wyświetlanie i proces - nic tu nie zmienia pewności ani bramek.

`build_coupon_pdf.py` zapisuje HTML po każdym renderze PDF (także w
`rebuild_day.py`), więc przebudowany kupon zawsze ma świeży HTML; błąd HTML
zostawia PDF i kończy PARTIAL (exit 1). Sam HTML: `build_coupon_html.py
--date <d>`.

**Kopia na iCloud Drive (od 2026-10-25, operator).** Każdy render kuponu
dnia (druk, każda przebudowa, render z wynikami, sam `build_coupon_html.py`)
kopiuje `KUPON_<d>.pdf` i `.html` do `~/Library/Mobile Documents/
com~apple~CloudDocs/Kupony/<DD.MM.RRRR>/` (`bet.sofa.icloud_sync`), podmieniając
starsze wersje atomowo (`os.replace`, czas pliku lokalnego). Render w innym
katalogu runs (scratch, test) nigdy tam nie pisze; `SOFA_ICLOUD_KUPONY_DIR`
wskazuje inny katalog docelowy (pusty = wyłączone; testy ustawiają pusty).
Brak iCloud Drive = SKIPPED; nieudana kopia = etap PDF PARTIAL (exit 1).
`day_status.py` linia `icloud`: OK gdy obie kopie są identyczne bajt w bajt,
WARN gdy brak / różnica. Kupon z czatu (`/kupon`, od 2026-12-18, operator):
ten podany operatorowi - nigdy wersja robocza - kopiuje krok przekazania
`sync_slip_icloud.py --date <d> --slip <HHMM>` do `Kupony/<DD.MM.RRRR>/czat/`
(`<HHMM>.md` i `<HHMM>_ocena.md`, każda kopia sprawdzona md5; exit 0 OK,
1 SKIPPED, 2 FAILED). Kopia - nic jej nie czyta. Test:
`tests/sofa/test_icloud_sync.py`. Test: `tests/sofa/test_coupon_html.py` (liczba nóg = artefakt,
filtry w prawdziwej przeglądarce, jeśli jest Chrome).

**Bez rekordu rodzin (od 2026-10-31, decyzja operatora).** Filtr „tylko
rodziny na plusie”, znacznik rodziny przy nodze i przycisk „x ≥ 1 i rodzina
na plusie” (`bet.sofa.family_record`, `family_record.json`, od 2026-10-18)
usunięte: „pipeline powstał po to, aby głęboko analizować i bazować na
statystykach”. Noga stoi na własnej pewności i odczytach analityków; filtr
„min. x” zostaje. Był to tylko widok (nigdy bramka), więc kupon (PDF) bez
zmian. Sprawdzian `T-FAMILY-SELECTION` wycofany; dawny pomiar zostaje jako
historia (`docs/sofa/evidence/selection_walk_forward_2026-10-18.md`).

**„Wszystkie wyceny” (od 2026-10-21; od 2026-11-30 nie zakładka, tylko
zwinięte „wszystkie wyceny tego meczu” w bloku każdego meczu, wyżej).**
Operator: „liczycie rynki, a ich nie pokazujecie”. Widok pokazuje **każdy
wiersz, który dzień wycenił** - piłka i tenis: każdy wiersz `05_sheet.json`; hokej / kosz /
siatkówka / CS2: każda strona rynku Superbetu przeczytana przez
SPORT_CONFIDENCE (rynki, których etap w ogóle nie czyta, `MARKET_NOT_ALLOWED`,
zostają tylko licznikiem). Kolumny: godzina, mecz, sport, rynek w słowach
Superbetu (`bet.sofa.superbet_names`; bez nazwy - stara etykieta), linia,
kierunek, kurs, p statystyk (`p_central` / p modelu sportu), pewność (tylko
gdy etap do niej doszedł), druk (pojedyncza / noga buildera / nie, z
`11_coupon.json`) i powód. Od 2026-11-30 w meczu: najpierw wiersze na
kuponie, potem wg pewności i p, 300 naraz („pokaż wszystkie”); filtry
zakładki (sport, mecz, rodzina, druk, powód) zastąpił filtr strony i mecz
jako miejsce; dane wpisane w plik jako gzip + base64 i rozpakowane
(DecompressionStream) raz, przy pierwszym rozwinięciu. Opis mówi wprost:
„To nie kupon - podgląd wszystkich wycen”; bez x, stawek i kursów łączonych.

Powód na wiersz zapisują etapy pewności (`bet.sofa.priced_rows`):
CONFIDENCE pisze `08_refusals.json`, SPORT_CONFIDENCE `08_refusals_sports.json`
(zdarzenia + wiersze w kolumnach `event, market, market_id, period, subject,
line, direction, odds, p, confidence, reason`; `reason` null = wiersz przeszedł
wszystkie bramki etapu; `MARGIN_TOO_HIGH` / `ONE_SIDED_NOT_ADMITTED` = noga
etapu, której drabinka nie pozwala na pojedynczą). Jedno wywołanie
`rec.refuse(...)` liczy `refused` i zapisuje wiersz, więc licznik i zapis się
nie rozjeżdżają. **Tylko do wyświetlenia** - żadna bramka, etap ani rozliczenie
go nie czyta. Strona dopisuje `NOT_ON_COUPON` (przeszedł etap, nie ma go na
kuponie) i `REMOVED_BY_READ`; dzień sprzed zapisu odmów czyta `05_sheet.json`
i nogi `08_confidence_sports.json` z powodem „?”. E2E 2026-10-20 (kopia,
`SOFA_NOW` builda): `08_confidence.json` i `.md` bajt w bajt jak przed zmianą,
50 261 wierszy, liczniki powodów = `refused`. Test: `tests/sofa/test_priced_rows.py`.

Oba pliki są przepisywane przez każdy build, więc build po starcie meczu
(wieczorna przebudowa, pętle) zostawia jego wiersze jako `KICKED_OFF` bez p i
kursu (12-08: z ok. 111 meczów koszykówki z propsami p miały 3). Dlatego od
2026-12-11 SPORT_CONFIDENCE pisze obok `08_refusals_sports.json` zapis sprzed
startu **`08_refusals_sports_prestart.json`** (`priced_rows.record_prestart`):
te same kolumny plus `taken_at_utc` (zegar builda, który wziął wiersz); dla
każdego klucza wiersza ostatnia wersja z p i kursem wzięta przez build, którego
zegar był przed startem meczu (`kickoff_utc`); mecz jeszcze nierozpoczęty jest
nadpisywany przez każdy taki build, rozpoczęty - zamrożony. Zapis atomowy;
błąd zapisu (albo nieczytelny istniejący plik, którego wtedy nie nadpisujemy)
to tylko `WARN` na stderr, nigdy porażka etapu. Nie czyta go żaden etap,
bramka, strona ani rozliczenie - tylko skrypt testu papierowego
`T-BB-PROP-BLEND-FORWARD` (gdy plik jest, zamiast `08_refusals_sports.json`).
Nic, co się drukuje albo co czyta istniejący czytelnik, się nie zmienia.
Test: `tests/sofa/test_priced_rows_prestart.py`.

## Wyniki na kuponie po rozliczeniu (od 2026-10-18)

Gdy dzień jest rozliczony, `record_results.py` (dla każdej zapisanej daty)
wywołuje `mark_coupon_results.py`: zapisuje `13_results.json`
(`bet.sofa.coupon_results`) i przerysowuje `KUPON_<d>.pdf` oraz `.html`
(`build_coupon_pdf.py --with-results`). Każdy wiersz kuponu ma kolor wyniku:
**zielony** weszło, **czerwony** nie weszło, **żółty** nie wiadomo (czeka na
rozliczenie, nie rozliczono, dwa rozliczenia się różnią) albo zwrot (0 j.).
Obok nogi: **typ** (wybór w słowach Superbetu i pewność) i **było** - co
faktycznie policzył rynek (rożne 11, gemy 23; przy rynkach tak/nie - podwójna
szansa, 1X2, „lub" - wynik meczu; handicap sportu mierzonego: różnica 1. drużyna
minus 2.), a pod meczem jego wynik. Buildery i ich nogi tak samo. Na końcu
PDF i strony: podsumowanie w procentach na sport i dla całego kuponu (weszło,
nie weszło, nie wiadomo / zwrot, trafność rozstrzygniętych przy ich średniej
pewności - ile kupon przewidywał, a ile weszło - i jednostki / ROI po 1 j. po
wydrukowanym kursie); HTML ma też filtr „wynik" i podsumowanie bieżącego
filtra.

Oceny są dokładnie te z dziennika (`record_results.graded_confidence`, klucze,
zwroty i reguła builderów jak w 7c; sporty mierzone przez
`coupon_sports.grade`), nigdy drugie rozliczenie; noga, której wyniki nie
zawierają, jest żółta, nigdy zielona. Wynik meczu piłki / tenisa pochodzi z
zapisanego zdarzenia Sofascore (`sofa_event_detail`), sportów mierzonych - z
`settled.json`. Oznaczane są tylko dni od 2026-10-13
(`coupon_results.RESULTS_FROM_DATE`; 10-08 i starsze nigdy nie są
przerysowywane), które się skończyły (przed dzisiejszą datą UTC); PDF / HTML
w wersji wydrukowanej zostają obok jako `KUPON_<d>.przed_wynikami.pdf` /
`.html`. Render z wynikami to widok zakończonego dnia, nie wydruk: nie
dopisuje `printed/<ts>.json`, pomija strażników świeżości (krzywe
zainstalowane po buildzie) i zostawia plikom czas modyfikacji wydruku
(CONFIDENCE i audyt C1 czytają czas PDF jako „wydrukowano”). Wyniki czyta
tylko `--with-results`: zwykły render czy przebudowa nigdy ich nie pokazują,
a następne oznaczenie rysuje je ponownie (`13_results_rendered.json` trzyma
skróty plików ostatniego renderu z wynikami; `--force`: zawsze). Wynik meczu
piłki to 90 minut Superbetu, dogrywka i karne osobno - tylko gdy dane je
mają; wynik do przerwy ze znacznika HT w zdarzeniach, gdy `period1` mu
przeczy (jak SETTLE). Nogi zwróconego buildera są żółte („zwrot buildera”, z
wynikiem samej nogi). Klucz nogi sportu mierzonego to `sport_key` plus id
rynku i mapa CS2. Na telefonie tabela HTML przewija się w swoim polu, strona
nie przewija się w bok. Niczego nie zmienia w pewności ani bramkach. Test:
`tests/sofa/test_coupon_results.py`.

## Pomiar: rozliczone linie wg rynku i kierunku (od 2026-10-13)

`scripts/sofa/measure_settled_by_market.py --from <d> --to <d> [--p-min 0.70] [--min-n 20]`
(`bet.sofa.settled_by_market`) - tylko do odczytu. Dla każdego sportu osobno
(football i tennis z `sofa_settled_row`, hokej / koszykówka / siatkówka z wierszy
line evidence z kursem z `shadow/<sport>/<d>/settled.json`, CS2 z
`cs2/<d>/settled.json`; sporty nigdy nie są sumowane) podaje dla każdej pary
(rynek, kierunek) i (rodzina ilości, kierunek): liczbę linii i meczów, trafność,
średnie p modelu, średnie 1/kurs, ROI na jednostkę i 95% przedział bootstrapu po
meczach (ziarno stałe). Mierzy SUROWE p modelu (nie skalibrowaną pewność),
wszystkie szczeble, bez bramek kuponu; tabela niesie ostrzeżenie o wielokrotnych
porównaniach (jeden wiersz na dwadzieścia przekracza zero z samego przypadku).
Wynik jest tropem dla wcześniej zarejestrowanego testu, nigdy bramką.
Przykład: `docs/sofa/evidence/settled_by_market_2026-10-09_12.md`.
