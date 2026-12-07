# Odbiory drużyn (`totalTackle`): cienki feed bez `wonTacklePercent` (2026-12-07)

## Werdykt

* **Odbiory przychodzą w dwóch feedach i oba mają `passes`.** Dlatego podłoga niepełnego feedu (`PARTIAL_FEED_MIN_TOTAL`, klauzula c, czytana tylko bez `passes`) nigdy by tu nie zadziałała. Na 85 640 payloadach z `totalTackle` w bazie każdy ma `passes`.
* **Feedy rozdziela `wonTacklePercent`.** Payloady z tym kluczem (44 014) mają średnio 31,1 odbioru na mecz, a żaden nie ma strony z zerem. Payloady bez niego (41 626) mają średnio 5,6, w 26% stronę z zerem, a w 86% sumę poniżej 10.
* **Progu nie ma.** Cienki feed ma jeden niski tryb i nie ma garbu na poziomie prawdziwego meczu. Prawdziwych liczb jest w nim najwyżej 0,29% (ok. 120 payloadów), więc cały zakres jest zaślepką w co najmniej 99,7%.
* **Reguła (poprawka poprawności, działa od razu):** `metrics.OWN_FEED_MARKER = {"totalTackle": "wonTacklePercent"}`, czyli klauzula d w `zero_pair_not_recorded`. Para odbiorów w payloadzie bez `wonTacklePercent` nie jest liczbą przy żadnej sumie. Payloadów z markerem reguła nie dotyka.
* **Komentarz „~18 tackles” w `metrics.py` był błędny.** 18,5 to średnia obu feedów zmieszanych razem. Prawdziwy mecz ma ok. 31 odbiorów.
* **Skutki na żywo: zero.** Żaden rozliczony wiersz na żywo (4 799 drużynowych, 38 245 zawodniczych) nie stoi na cienkim feedzie. Próbki odbiorów dni 11-28..12-07 też nie zawierają ani jednej obserwacji z cienkiego feedu. Superbet wycenia odbiory tylko w rozgrywkach z pełnym feedem.
* **Skutek dotyczy powtórki historii (`calibrate_from_cache`).** Na cienkim feedzie stoi 806 674 z 2 170 948 wierszy `cache-calibration` dla odbiorów drużyn (37%). Krzywe odbiorów były dopasowane w dużej części na zaślepkach. Następny refit, który odtwarza odbiory, policzy je bez tych wierszy.

## 1. Dane i metoda

Skrypty są w `data/stat_2026-12-07/tackles_feed/` (t0..t5, `floor_method.py`, `settled.py`, `open_samples.py`). Czytają tylko `data/sofa.db` w trybie `mode=ro` (`sofa_event_stats.statistics_json`, okres ALL przez `metrics.extract_flat_statistics`) oraz meta meczów z `data/cache/football_history.pkl`.

| feed | payloady | średnia suma | p1 / p5 / p10 / p50 / p90 / p99 | suma < 10 | strona = 0 |
|---|---|---|---|---|---|
| z `wonTacklePercent` | 44 014 | 31,1 | 14 / 19 / 21 / 31 / 42 / 52 | 0,2% | 0,0% |
| bez `wonTacklePercent` | 41 626 | 5,6 | 0 / 1 / 1 / 5 / 11 / 17 | 85,8% | 26,0% |

* Klucze, które pojawiają się razem z `wonTacklePercent` (próbka co 7. wiersza, suma < 10 wobec ≥ 20): `finalThirdEntries` 0,2% / 99,6%, `ballRecovery` 0,2% / 99,0%, `bigChanceCreated` 0,2% / 96,8%. `passes` jest w 100% obu grup.
* `finalThirdEntries` pokrywa się z markerem 1:1. `ballRecovery` brakuje w 341 payloadach z markerem.
* Payloady bez markera nie mają połówek: 0 z 41 626 ma 1ST.

## 2. Po miesiącach i rozgrywkach

* W każdym miesiącu od 2024-10 cienki feed to 34-74% payloadów, a jego średnia wynosi 4,3-7,3. Średnia feedu z markerem trzyma się w 29,5-34,0. Od 2026-08 cienki feed spadł z ok. 6 do 4,4 na mecz.
* Rozgrywki z ≥ 30 meczami (281):
  * 126 ma zawsze marker (≤ 10% cienkich);
  * 148 nigdy go nie ma (≥ 90% cienkich);
  * 7 jest mieszanych i przełącza się między miesiącami (np. 17073: 170 / 1 493, 22 miesiące jednorodne i 1 mieszany).
* „Zmiana trybu” z `fouls_tackles.md` 2.1 (278: 8,3 → 4,9; 11535: 8,9 → 4,6) to ruch wewnątrz cienkiego feedu. 278 i 11535 nie mają markera w żadnym miesiącu (278: 7-8 do 2026-06, potem 2,8-3,6).

## 3. Wybór progu: metoda z 12-04 i dlaczego daje „cały feed”

Metoda z 12-04 (`partial_feed_rest/m1.py`, `fouls_feed/`) działa tak:

* liczy pary cienkiego feedu bez strony z zerem (te odrzuca już `ZERO_MEANS_UNTRACKED`), łącznie 30 568 par ze średnią 6,74;
* porównuje je z liczbą prawdziwych sum, której oczekuje:
  * (a) rozkład ujemny dwumianowy na stawkach obu drużyn z ich meczów z markerem, z dyspersją dopasowaną na feedzie z markerem (1/r 0,0257);
  * (b) własny ogon feedu z markerem;
* próg to największa suma, przy której skumulowana precyzja wynosi ≥ ~99% w obu wariantach (faule 5, wrzuty z autu 16, wybicia 4).

| suma ≤ t | widziane (skum.) | NB (skum.) | ogon feedu z markerem (skum.) | precyzja NB | precyzja ogona |
|---|---|---|---|---|---|
| 10 | 26 455 | 14,2 | 77,1 | 0,999 | 0,997 |
| 12 | 28 575 | 57,2 | 152,1 | 0,998 | 0,995 |
| 13 | 29 176 | 105,0 | 225,7 | 0,996 | 0,992 |
| 14 | 29 640 | 182,8 | 333,8 | 0,994 | 0,989 |
| 15 | 29 929 | 303,3 | 485,9 | 0,990 | 0,984 |
| 20 | 30 492 | 2 130,8 | 2 488,1 | 0,930 | 0,918 |

Wzięta wprost, ta metoda dałaby próg 13. Jej oczekiwanie zakłada jednak, że każdy niepełny payload mógłby być prawdziwy (udział prawdziwych ≤ 1). W cienkim feedzie to założenie upada:

* sum 20-31 jest 111, a NB przy założeniu „wszystkie prawdziwe” oczekuje ich 15 036;
* udział prawdziwych to więc najwyżej 0,74% par bez zera (≤ ~226);
* licząc bez modelu, na wszystkich 41 626 payloadach: 113 sum ≥ 20 wobec 94,0% takich sum w prawdziwym meczu daje ≤ 0,29% (≤ ~120);
* przy progu 13 zostałoby ok. 1 390 par cienkiego feedu powyżej progu, z czego co najmniej ok. 83% to wciąż zaślepki;
* histogram cienkiego feedu (0..31: 1 721, 3 002, 4 099, 4 673, 4 891, …, 35 przy 20, 3 przy 26, 1 przy 31) opada gładko i nie ma drugiego trybu.

Kryterium, którym wybrano poprzednie progi (odrzucony zakres to ≥ ~99% zaślepek, a feed pełny jest nietknięty), spełnia więc tylko reguła na markerze. Odrzuca cały cienki feed (≥ 99,3-99,7% zaślepek) i nie dotyka żadnego payloadu z `wonTacklePercent`. Niskich sum w feedzie z markerem (322 ≤ 13, 112 ≤ 10) ta reguła nie ocenia: nie zmierzono, czy to zaślepki.

## 4. Skutki

* **Rozliczone wiersze na żywo** (`sofa_settled_row`, `run_date` ≠ `cache-calibration`, wszystkie daty 09-26..12-06):
  * odbiory drużyn (`tackles_for`, `tackles_total`, `both_over_tackles`): 4 799 wierszy WIN/LOSS, z czego **0** na cienkim feedzie;
  * `player_tackles_for`: 38 245 wierszy, z czego 0;
  * żadna ocena się nie zmienia, `regrade` nie jest potrzebny;
  * lista: `data/stat_2026-12-07/tackles_feed/settled_would_change.json` (pusta).
* **Powtórka historii** (`cache-calibration`):
  * odbiory drużyn: 806 674 z 2 170 948 wierszy (37%) stoi na cienkim feedzie, po 403 337 WIN i LOSS (pary OVER / UNDER), i odpada z powtórki;
  * `player_tackles_for`: 5 566 z 337 856.
* **SAMPLES / SHEET otwartych meczów:** w próbkach odbiorów drużyn dni 11-28, 11-30, 12-02, 12-04, 12-05, 12-06 i 12-07 (od 2 do 30 meczów dnia, łącznie 3 874 obserwacji) nie ma ani jednej obserwacji z cienkiego feedu. Ponowne SAMPLES / SHEET nic nie zmienią.
* **Rating i parser historii:** `football_rating.BASE_METRICS` nie zawiera odbiorów, więc podbicie `HISTORY_PARSER_VERSION` nie jest potrzebne.
* **Do zrobienia (poza zakresem):**
  * ponowny pomiar przepisu środka odbiorów (`fouls_tackles.md` 2) na samym feedzie z markerem;
  * refit krzywych odbiorów (wymaga zgody operatora);
  * statyczny prior odbiorów z 10-16 też był liczony na obu feedach.
* **Trop, niezmierzony:** odbiory zawodników z `/lineups` w cienkim feedzie. Suma zawodników zamyka się z wartością drużyny w 98% (`players.py`), więc pewnie też są cienkie. `player_tackles_for` czyta `/lineups`, a nie tę regułę.
