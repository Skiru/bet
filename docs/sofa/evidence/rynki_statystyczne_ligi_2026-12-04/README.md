# Rynki statystyczne przy kursie 1.5+ i efekt ligi — pomiar (2026-12-04)

Pytanie operatora: który rynek statystyczny (faule, strzały, rożne, kartki…)
przy kursie 1.5+ daje największy zysk, i czy głęboka statystyka — np. „ta liga
ma więcej fauli” — daje przewagę, której kupon nie wykorzystuje.

**Odpowiedź w skrócie.** Żaden rynek statystyczny przy kursie 1.5+ nie zarabia
po podatku 12%. Cena Superbetu bez marży trafia dokładnie: na 530 774 liniach
trafienie 0,375 przy cenie bez marży 0,375. Efekt ligi istnieje (ok. 2,5 pp,
przy faulach i spalonych ok. 4–5 pp), ale bukmacher ma go już w linii prawie
w całości. To, co zostaje, podnosi trafienie o 2–5 pp nad cenę, a marża na tych
rynkach to 8,5–12%, podatek dokłada kolejne ~12 pp. Jedyny trop (mało grane
rynki: spalone, wybicia od bramki, faule, wrzuty, odbiory) dał na hold-oucie
+9,9% przed podatkiem i −3,3% po, z przedziałem przez zero. Zarejestrowany
jako papierowy test w przód **T-LOWLIQ-STAT-FORWARD** (od 2026-12-05). Kupon
bez zmian.

Dane: `sofa_settled_row`, piłka, każda linia z kursem Superbetu
(`offered_odds`), dni 2026-09-18..2026-12-03 (77 dni, 23 840 meczów), bez
nóg wydrukowanych osobno — **wszystkie** wycenione linie, nie tylko kupon.
Podział: dev < 2026-11-11, hold-out 2026-11-11..12-03. Przedziały 95%:
bootstrap po meczach. Podatek: wygrana = 0,88 × kurs − 1.

## 1. Zysk rynków statystycznych przy kursie 1.5+

| | linie | mecze | trafienie | cena bez marży | 1/kurs | ROI przed podatkiem | po podatku |
|---|---|---|---|---|---|---|---|
| wszystkie statystyczne (bez propsów zawodników) | 530 774 | 9 101 | 0,375 | 0,375 | 0,424 | −14,9% [−15,4; −14,4] | −25,1% |
| dev | 379 842 | 6 716 | 0,376 | 0,376 | 0,425 | −14,8% | −25,0% |
| hold-out | 150 932 | 2 385 | 0,372 | 0,372 | 0,423 | −15,2% [−16,2; −14,3] | −25,4% |
| propsy zawodników | 333 611 | 1 965 | 0,178 | – | 0,325 | −50,4% | −56,3% |

Marża Superbetu (suma 1/kurs over+under − 1, mediana): rożne 8,5%, odbiory
8,9%, wrzuty 9,0%, strzały 9,3%, wybicia od bramki 9,8%, kartki 10,4%,
strzały celne 10,7%, spalone 10,8%, faule 10,9%, obrony 12,1%.

**Rynek z największym zyskiem** (komórka rodzina/zakres/połowa/strona, n ≥ 300,
~150 komórek): wybicia od bramki suma UNDER +5,4% [−1,8; +12,5], 898 linii
(dev +5,4%, hold-out +5,5%), po podatku −7,2%. Żadna komórka nie ma przedziału
nad zerem; przy ~150 komórkach najlepsza z +5% to oczekiwany szum. Pełna
tabela: `skrypty/a1_wynik.txt`.

## 2. Hipoteza ligi („ta liga ma więcej fauli”)

Dla każdej linii głównej (najbliżej 50/50) błąd Superbetu = [wynik ponad
linię] − cena bez marży. Jeśli bukmacher nie docenia poziomu ligi, ten błąd
powtarza się w tej samej lidze w innych meczach.

| test | wynik |
|---|---|
| dev → hold-out, liga × rynek (963 komórki) | korelacja 0,041; w losowym przetasowaniu lig 0,031 (95% losu: 0,084), p = 0,33 — **brak trwałości** |
| dni przeplatane (parzyste / nieparzyste), 1 085 komórek | trwały składnik błędu ligi: **2,5 pp** [1,3; 3,4] przy szumie komórki 9,2 pp |
| ten sam składnik wg rodziny | faule 4,8 pp (55 komórek), wrzuty 4,7, spalone 3,4, wybicia 1,8, rożne 1,7, kartki ≈ 0, strzały / celne ≈ 0 |
| nasz model (p_central) wg ligi | 2,1 pp [−0,6; 3,2], dev → hold-out 0,01 — nie ma czego poprawiać na poziomie ligi |
| drużyna × rynek („for”) | korelacja 0,045; w modelu łącznym waga ujemna (−0,20) — brak trwałości |

Wniosek: intuicja jest trafna, bo poziom ligi różni się i bukmacher myli się
w niej trwale o ~2,5 pp (przy faulach i spalonych więcej). Do progu
opłacalności to jednak za mało. Przy kursie ~1,85 trzeba +5 pp nad ceną bez
marży, żeby wyjść na zero przed podatkiem, i ~+12 pp po podatku.

**Na pieniądzach (krok po kroku, tylko dane sprzed dnia meczu, 09-28..12-03, kurs 1,5–3,0):**

| reguła | linie | mecze | trafienie | cena bez marży | ROI przed | po podatku |
|---|---|---|---|---|---|---|
| dotychczasowy błąd ligi > 0,10 po naszej stronie, N ≥ 20 | 18 363 | 2 820 | 0,482 | 0,464 | −6,3% [−8,9; −3,9] | −17,6% |
| … > 0,15 | 6 550 | 1 735 | 0,498 | 0,465 | −3,5% [−7,3; −0,1] | −15,1% |
| … kartki, > 0,20, N ≥ 30 | 250 | 116 | 0,560 | 0,443 | +11,4% [−4,9; +27,4] | −2,0% |
| … faule > 0,15 | 642 | 254 | 0,544 | 0,498 | −1,0% [−11,2; +9,9] | −12,9% |
| średnia ligi powyżej / poniżej linii o > 0,5 sd (dosłownie „liga ma więcej”) | 14 548 | 2 997 | 0,552 | 0,541 | −5,6% [−8,1; −3,4] | −16,9% |
| … faule | 561 | 326 | 0,517 | 0,526 | −10,6% [−19,5; −1,1] | −21,3% |

Sama średnia ligi nie daje nic (bukmacher ma ją w linii; w modelu łącznym waga
−0,01). Dotychczasowy błąd ligi podnosi trafienie o 2–3 pp nad ceną, ale nie
pokrywa marży. Kartki +11,4% to 1 z 24 sprawdzonych reguł, przedział przez
zero; na dniach przeplatanych składnik ligi w kartkach ≈ 0.

## 3. Model łączny (wszystkie sygnały naraz)

Regresja logistyczna na dev (09-28..11-10): logit(cena bez marży) + błąd ligi
(skurczony, /(N+100)) + błąd drużyny (/(N+20)) + średnia ligi vs linia + nasza
statystyka (p_central − cena bez marży). Wagi: liga 1,67, nasza statystyka 1,06,
drużyna −0,20, średnia ligi −0,01, cena 1,01. Hold-out (87 814 linii,
2 346 meczów): log-loss 0,67297 (sama cena) → 0,67282.

| najlepsze wg modelu | linie | trafienie | cena bez marży | ROI przed | po podatku |
|---|---|---|---|---|---|
| 1% | 878 | 0,498 | 0,467 | −3,7% [−12,7; +5,2] | −15,3% |
| 5% | 4 390 | 0,520 | 0,498 | −4,5% [−8,7; −0,2] | −16,0% |
| 20% | 17 562 | 0,528 | 0,511 | −5,0% [−7,1; −2,7] | −16,4% |

Model nie wskazuje ani jednej linii, która po podatku miałaby wartość
oczekiwaną > 1 (9 linii, przegrane).

## 4. Jedyny trop: mało grane rynki

W najlepszych 5% hold-outu rodziny o najmniejszym obrocie wyszły na plus:
spalone +23,7% (185 linii), faule +10,6% (144), wybicia od bramki +9,8% (83).
Rożne −9,8%, strzały celne −10,5%. **Ten podział wybrano po obejrzeniu
hold-outu**, więc liczby poniżej są zawyżone przez selekcję.

Reguła (zamrożona w `forward_lowliq.py`): faule / spalone / wybicia od bramki
/ wrzuty / odbiory, kurs 1,50–2,99, p z modelu łącznego − 1/kurs > 0, **jedna
noga na mecz** (największa przewaga).

| okres | mecze | trafienie | 1/kurs | ROI przed | po podatku |
|---|---|---|---|---|---|
| dev (wagi dopasowane tu) | 389 | 0,563 | 0,545 | +2,9% [−5,9; +13,0] | −9,4% [−17,1; −0,6] |
| hold-out | 135 | 0,600 | 0,548 | +9,9% [−6,1; +25,6] | −3,3% [−17,4; +10,6] |
| hold-out, przewaga > 0,02 | 37 | 0,649 | 0,534 | +23,1% [−6,4; +52,9] | +8,3% |

Hold-out wg rodzin: spalone +30%, wybicia +24%, wrzuty −0,5%,
faule −17%, odbiory −21%; tygodnie +36%, −8,5%, +15%, −36%. Wynik jest niestabilny.

**T-LOWLIQ-STAT-FORWARD** (`config/sofa_test_registry.json`): od 2026-12-05,
ocena raz na pierwszych 300 meczach. ZALICZONY, gdy dolna granica (trafienie −
1/kurs) > 0 i ROI po podatku > 0. Test nic nie kosztuje, bo baza i tak zapisuje
każdą wycenioną linię z wynikiem; nic nie drukuje i niczego nie czyta
analitykami. Ocena:
`PYTHONPATH=src:. .venv/bin/python docs/sofa/evidence/rynki_statystyczne_ligi_2026-12-04/forward_lowliq.py --from 2026-12-05 --first-matches 300`
(odtwarza hold-out z tabeli co do liczby). Tempo ~6–9 meczów dziennie, więc
ocena ok. połowy stycznia 2027; przerwa zimowa może ją przesunąć.

## 5. Dlaczego na kuponie prawie nie ma statystyk przy 1.5+

To nie błąd bramki. Druk wymaga pewności ≥ 0,70 i pewność × kurs ≥ 0,90.
Przy kursie 1,5+ cena mówi ≤ 0,667, więc noga musiałaby mieć statystykę
o 3–20 pp ponad cenę. Wszystkie sygnały razem dają +2–5 pp, a na rożnych,
strzałach i kartkach przy 1.5+ nawet tyle nie. Obniżenie progu było mierzone
(2026-11-16): więcej nóg, ten sam lub gorszy ROI.

## 6. Stan sekcji „Rynki statystyczne” (T-STAT-SECTION-FORWARD)

11-30..12-03, 138 z 150 meczów: sekcja 904 nogi, trafienie − 1/kurs −4,4 pp
[−9,7; +0,4], ROI −9,2% [−19,9; +0,5], po podatku −20,1%; kontrola −11,4%;
różnica +1,35 pp [−5,3; +7,4]. Ocena przy 150 meczach (za 1–2 dni).

## Czego nie sprawdzono

- Ceny otwarcia piłki nie są zapisywane (04_offer nadpisywany), więc nie
  wiadomo, czy wcześniejsza cena byłaby lepsza.
- Hokej / koszykówka (strzały, faule NBA) — inne tabele, nie mierzone tutaj.
- Sędzia przy kartkach — jest już w modelu (przełącznik referee), nie
  rozdzielany osobno.
- Dłuższa historia średnich ligowych z Sofascore — średnia ligi ma wagę ≈ 0
  przy znanej linii, więc dłuższa historia jej nie podniesie.

## Pliki

- `forward_lowliq.py` — zamrożona ocena testu (wagi, reguła, raport).
- `skrypty/` — pomiar: `extract.py` (zrzut z bazy, ~10 s), `common.py`,
  `a1_roi.py` (sekcja 1), `a2_league.py` + `a3.py` (sekcja 2, trwałość),
  `a4_wf.py` (sekcja 2, na pieniądzach), `a5_combo.py` (sekcje 3–4);
  uruchamiane z katalogu roboczego (`STAT_SCR`); `a1_wynik.txt` pełna tabela.
