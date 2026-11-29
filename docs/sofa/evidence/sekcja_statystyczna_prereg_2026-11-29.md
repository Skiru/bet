# Sekcja „Rynki statystyczne” — pomiar i pre-rejestracja (2026-11-29)

Reguła zamrożona 2026-11-29 przed startem (`bet.sofa.stat_section`, `RULE = stat_section_v1`), przełącznik `epochs.STAT_SECTION_FROM_UTC` = 2026-11-30 00:00Z. Test: `T-STAT-SECTION-FORWARD` (`config/sofa_test_registry.json`).

## Skąd

Operator 2026-11-29: kupon jest zdominowany przez gole, a rynków statystycznych prawie nie ma — „chcę na bazie analiz takie perełki” (wygrany typ „Najwięcej kartek — 1” Everton–Liverpool @1.92). Próg 0.70 pewności strukturalnie wyklucza nogi po 1.60–2.60 (1/kurs 0.38–0.63): taka noga musiałaby mieć pewność ≥ 0.70, a więc być wyceniona przez Superbet o 7–32 pp za nisko. Propozycja wieczoru 11-29, decyzja operatora „ZRÓB WSZYSTKO”.

## Reguła (zamrożona)

- piłka nożna; rodziny: **kartki** (`cards_points*`, `most_cards_points*`, `both_over_cards_points`, `handicap_cards_points*`), **rożne** (`corners*`, `most_corners*`, `handicap_corners*`, `both_over_corners`), **strzały** (`shots*` z celnymi, `most_shots*`, `handicap_shots*`, `both_over_shots*`), **faule** (`fouls*`, `both_over_fouls`); bez propsów zawodników, bez goli;
- kurs 1.60–2.60 włącznie;
- **sekcja**: p ze statystyk (SHEET `p_central`, bez ceny) − 1/kurs > 0.05;
- **kontrola**: te same rodziny i kursy, p ≤ 1/kurs (zapisywana, nigdy nie pokazywana jako noga);
- poza obiema: wiersz z powodem `KICKED_OFF`, `NO_PRICE`, `STALE_PRICE`, `NO_FETCHED_AT`, `FIXTURE_NOT_AS_SCHEDULED`, `NOT_SETTLEABLE`, `NO_FIXTURE`, `ALREADY_PRINTED_PREV_DAY` oraz mecz już rozpoczęty w chwili budowy;
- zapis `runs/sofa/<d>/stat_section.json` (COUPON_ASSEMBLY, każda budowa): noga wchodzi przy pierwszej budowie, która ją zobaczyła, **z tamtym kursem i p** (test czyta tę migawkę, nigdy późniejszą cenę); wiersz, który przestał się kwalifikować, zostaje z `still: false`.

**Tylko do wyświetlania**: kupon (`11_coupon.json`, PDF), bramki, pewność i ledger są bez zmian.

## Pomiar przed startem

`scripts/sofa/measure_stat_section.py history` na rozliczonych wierszach piłkarskich `sofa_settled_row` (WIN / LOSS) 2026-09-18..11-28, kurs = ostatnia cena przedmeczowa arkusza; bootstrap po meczach, 1000 losowań; przed podatkiem, obok po podatku 12%.

| okno | grupa | nogi | mecze | trafienie − 1/kurs (pp) | ROI przed podatkiem | ROI po podatku |
|---|---|---|---|---|---|---|
| całość | sekcja | 29 290 | 4 473 | −1.5 [−2.5; −0.6] | **−3.2% [−5.1; −1.3]** | −14.8% |
| całość | kontrola | 167 158 | 8 494 | −5.5 [−5.8; −5.2] | −11.0% [−11.6; −10.4] | −21.7% |
| dev < 11-10 | sekcja | 23 350 | 3 462 | −1.3 [−2.5; −0.2] | −2.8% [−5.1; −0.5] | −14.5% |
| hold-out ≥ 11-10 | sekcja | 5 940 | 1 011 | −2.3 [−4.3; −0.2] | −4.6% [−8.7; −0.5] | −16.1% |
| hold-out ≥ 11-10 | kontrola | 40 853 | 1 883 | −5.2 [−5.7; −4.7] | −10.4% | −21.1% |

Sekcja minus kontrola (trafienie − 1/kurs, sparowany bootstrap): całość +3.95 pp [+2.8; +5.2], dev +4.2 [+2.9; +5.5], hold-out +2.9 [+0.5; +5.7].

Rodziny w sekcji (całość, ROI przed podatkiem): kartki −2.3% [−7.2; +2.9], rożne −5.7% [−8.3; −3.0], strzały −1.6% [−4.2; +1.6], faule +1.5% [−4.7; +7.0].

**Wniosek:** statystyki porządkują nogi w obrębie ceny (sekcja traci ok. 3 pp mniej niż kontrola), ale **przewagi nad ceną nie ma** — sekcja traci przed podatkiem, a po podatku ok. 15%. Żadna rodzina nie ma przedziału powyżej zera.

### Przeszukane i odrzucone (eksploracja, nie reguła)

Siatka na dev, sprawdzona na hold-out: próg różnicy 0.05 / 0.08 / 0.10 / 0.15 × bez rożnych × próbka ≥ 0 / 10 / 20 (24 komórki). Najlepsze na dev (np. bez rożnych, próbka ≥ 10, różnica > 0.10: +2.4% [−2.7; +7.8]) na hold-out −2.3% [−11.3; +9.2]. Żadna komórka nie ma przedziału powyżej zera w obu połowach. Reguła operatora (wszystkie cztery rodziny, > 0.05) zostaje bez zmian — wybór komórki po obejrzeniu obu połówek byłby dopasowaniem do szumu. Propsy zawodników w tym paśmie: −26% (sekcja), −40% (kontrola) — poza sekcją.

## Test (T-STAT-SECTION-FORWARD)

- populacja: nogi sekcji z `stat_section.json` od 2026-11-30, oceniane po kluczu w `sofa_settled_row` (WIN / LOSS; zwrot / brak oceny poza), z kursem i p pierwszej migawki;
- moment oceny: **nogi pierwszych 150 meczów sekcji w kolejności startu** (pierwotna propozycja: 300 nóg; jeden dzień daje ok. 570 nóg w ok. 70 meczach, więc 300 nóg to kilkadziesiąt meczów i przedział byłby szeroki — dodano minimum meczów; to ≥ 300 nóg);
- kontrola: wiersze kontrolne tych samych dni;
- oceniane: trafienie − 1/kurs sekcji minus kontroli (sparowany bootstrap po meczach) i ROI sekcji po podatku 12%;
- **sekcja zostaje**, gdy przedział różnicy sekcja − kontrola leży powyżej 0 **i** ROI po podatku (punktowo) jest > 0; **w przeciwnym razie znika** (propozycja dla operatora). Obok raportowane: rodziny, nogi z pewnością > 1/kurs.

Uczciwie przed startem: przy zmierzonym −3.2% przed podatkiem warunek ROI po podatku > 0 wymaga trafień o ok. 12 pp powyżej historii — **najbardziej prawdopodobny wynik to wycofanie sekcji**.

Polecenie: `PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_stat_section.py forward --from 2026-11-30 --first-matches 150`.
