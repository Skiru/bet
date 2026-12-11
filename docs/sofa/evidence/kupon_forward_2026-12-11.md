# /kupon - ocena testów forward L1 i P1 (2026-12-11)

Dwa testy zarejestrowane 2026-10-31 w `config/sofa_test_registry.json`:
**T-KUPON-LEAGUE-RATE-UNDER** (reguła L1) i **T-KUPON-PRICE-RISE-DROP** (reguła
P1). Ocenione raz, zgodnie z ich `stop_criterion`: pierwsze `required_n` nóg
okna forward od 2026-11-01 w kolejności startu meczu. Dane do 2026-12-10.
**Nie łączymy ich z 10-13..10-30** (dev / walidacja / hold-out backtestu z
`kupon_od_nowa_2026-10-31.md`).

## Wyniki

| test | reguła | n nóg / meczów | trafienie | śr. 1/kurs | nadwyżka w paśmie [95% CI] | ROI przed podatkiem [95% CI] | ROI po podatku 0,88 × (1+ROI) − 1 | werdykt |
|---|---|---|---|---|---|---|---|---|
| T-KUPON-LEAGUE-RATE-UNDER | L1 `league_rate`, pierwsze 600 (11-02..11-07) | 600 / 263 | 0,8433 | 0,8327 | **+5,28 pp [+1,67; +8,80]** (p 0,005) | +1,56% [−2,84; +5,82] | −10,63% | **PASSED** (dolna granica > 0) |
| T-KUPON-PRICE-RISE-DROP | P1 zdjęte (kurs zamknięcia > 1,02 × kurs kuponu), po cenie kuponu, pierwsze 1000 (11-02..11-06) | 1000 / 332 | 0,7270 | 0,8258 | **−5,72 pp [−9,83; −1,41]** (p ≤ 0: 0,998) | −12,00% [−16,93; −6,72] | −22,56% | **PASSED** (CONFIRMED: górna granica < 0) |

Wtórnie - **nie werdykt**, wszystkie nogi forward 11-01..12-10:

| reguła | n nóg / meczów | trafienie | śr. 1/kurs | nadwyżka [95% CI] | ROI przed | ROI po podatku |
|---|---|---|---|---|---|---|
| L1 | 3 594 / 1 674 | 0,8127 | 0,8289 | +2,46 pp [+0,90; +4,03] | −1,79% [−3,68; +0,16] | −13,58% |
| P1 zdjęte | 9 613 / 2 991 | 0,7430 | 0,8187 | −3,43 pp [−4,70; −2,14] | −9,22% [−10,77; −7,63] | −20,11% |

Caveat rejestru (P1 bez nóg siatkówki "1.Set/Mecz", `family set1_match`,
od 11-22): werdykt **bez nich identyczny** - PASSED, te same liczby (n 1000,
−5,72 [−9,83; −1,41]; wtórnie n 9 613, −3,43 [−4,70; −2,14]). Powód niżej
("Populacja P1"): żadna z 56 takich nóg nie ma ceny zamknięcia w zamrożonym
loaderze.

Co to znaczy:
- **L1 PASSED**: nogi stawki ligi (unders karnych / czerwonych kartek, piłka)
  realizują się powyżej swojego pasma 1/kurs. Zgodnie z kryterium - rozmowa z
  operatorem o puli /kupon (nie o stawce). Po podatku jako pojedyncza nadal
  traci (−10,63% na pierwszych 600, −13,58% na całym oknie); PASSED nie mówi
  nic o zysku.
- **P1 PASSED (potwierdzony)**: noga, której kurs urósł > 2% przed startem,
  realizuje się poniżej pasma po cenie kuponu. Reguła `PRICE_RISE_DROP` /kupon
  zostaje bez przeglądu.

## Jak policzono

Zamrożony harness `docs/sofa/evidence/kupon_od_nowa_2026-10-31/`, sha256
`frozen_rules.json` = `a3b8ae035cc7bde9221a18170a8a82a53ba921093372640a6917d830d2b3f1a0`
(sprawdzone; `bt_lib.py` = `c7839c45…a05ad1` = `harness_sha256` z
`frozen_rules.json`; pliki zamrożone bez zmian w git). Nowy adapter
`forward.py` w tym samym folderze importuje `load_legs.py` / `bt_lib.py` i na
czas wywołania podmienia tylko ich zmienne modułu (`load_legs.DAYS/DB/HERE`,
`bt_lib.SPLITS['fwd']/HERE`), więc tabela nóg, ocena, nadwyżka w paśmie 0,05
1/kursu i bootstrap po meczu (1000, seed 0) to kod zamrożony. Maski reguł
skopiowane z `select/holdout.py`. Baza: `data/sofa.db` otwarta przez
zamrożony kod w trybie `mode=ro` (tylko zapytania punktowe po unikalnym
kluczu `sofa_settled_row`), bez kopii, bez zapisów; `legs.pkl` poza repo.
Szczyt pamięci 3,2 GB, 48 s.

Dodane przez adapter (nie ma ich w zamrożonym harnessie):
- **cięcie "pierwsze N"**: nogi oceniane (bez zwrotów) spełniające regułę,
  sortowane po starcie meczu (remisy: dzień, klucz), pierwsze N;
- **pula odniesienia nadwyżki** dla cięcia: wszystkie nogi okna ze startem ≤
  startowi N-tej nogi (w zamrożonym kodzie pula = cały split);
- werdykt wg `stop_criterion`.

```bash
S=<katalog poza repo>
PYTHONPATH=src:. .venv/bin/python docs/sofa/evidence/kupon_od_nowa_2026-10-31/forward.py \
    --from 2026-11-01 --to 2026-12-10 --rule L1 --out $S
PYTHONPATH=src:. .venv/bin/python docs/sofa/evidence/kupon_od_nowa_2026-10-31/forward.py \
    --from 2026-11-01 --to 2026-12-10 --rule P1_drop_lengthened --out $S
```
(`--first-legs` domyślnie = `required_n` rejestru: 600 / 1000; drugi przebieg
użył tego samego `legs.pkl`, manifest dni i bazy się zgadzał.) Wyniki JSON:
`$S/result_L1_league_rate_2026-11-01_2026-12-10_n600.json`,
`$S/result_P1_drop_lengthened_2026-11-01_2026-12-10_n1000.json`.
Test adaptera: `tests/sofa/test_kupon_forward_adapter.py`.

## Zastrzeżenia (nazwane, nie ukryte)

- **Dni bez wydruku**: 2026-11-01, 11-08, 11-14 nie mają żadnej migawki
  `printed/*.json` - zamrożony loader daje 0 nóg. Okno faktycznie zaczyna się
  11-02; obie oceniane próbki to 11-02..11-07 (L1) i 11-02..11-06 (P1).
- **Populacja P1**: zamrożony `load_legs.py` dołącza cenę z `closing.jsonl`
  tylko nogom bez pola `family` (piłka, tenis). Nogi hokeja, koszykówki,
  siatkówki i CS2 (w tym 56 nóg `set1_match`) nigdy nie mają ceny zamknięcia,
  więc nie wchodzą do P1 - rejestr mówi "every sport", harness liczy piłkę i
  tenis. Tak był zamrożony; nie zmieniono.
- **L1 = piłka**: wszystkie 3 626 nóg `league_rate` (przed odrzuceniem
  nieocenionych) to piłka: penalties_total 1 280, red_cards_total 1 167,
  penalties_for 468, penalties_1h_total 346, red_cards_for 288, …
- **Nieocenione**: z 155 957 nóg okna 968 bez statusu i 864 `unknown` -
  zamrożony `bt_lib.load` bierze tylko won / lost / refund; 2 225 nóg zdjętych
  odczytem (`dec_src removed`) też poza (jak w backteście).
- Wynik rozliczony to fakt o dniach, nie o decyzji; liczby forward nie są
  łączone z backtestem 10-13..10-30.
