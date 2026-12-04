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

**Ciąg dalszy tego samego dnia (sekcja 7).** Mechanizm się potwierdził: w faulach, kartkach,
strzałach i wybiciach nasza statystyka trwale wnosi informację ponad linię Superbetu (waga ok.
0,3–0,5 obok ceny, w obu okresach). Reguła z wagami dopasowanymi tylko na dev daje poza próbą
434 mecze, ROI +9,9% [+0,7; +18,9] przed podatkiem, −3,3% po. To pierwszy wynik tej serii, który
bije kurs z marżą, ale dowód jest mieszany. T-LOWLIQ wycofany przed startem, zamiast niego
**T-STAT-BLEND-FORWARD** (od 12-05, 1000 meczów). Podatek płaci się raz od kuponu, więc jeśli
przewaga jest prawdziwa, AKO z 2–3 takich nóg wychodzi na plus po podatku.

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

**T-LOWLIQ-STAT-FORWARD** — *wycofany tego samego dnia, przed otwarciem okna, zastąpiony przez T-STAT-BLEND-FORWARD (sekcja 7)*. Pierwotnie: od 2026-12-05,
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

## 7. Ciąg dalszy (2026-12-04, po południu): skąd trop i lepsza reguła

Operator: „poprowadź tę analizę”. Skrypty: `skrypty/b1.py` .. `b5_robust.py`.

**7a. Rozbiór tropu z sekcji 4 (jedna noga na mecz).**

- Przewagę daje nasza statystyka, nie liga. Sam składnik ligowy nie daje ani jednego typu ponad
  kurs; sam model meczu: dev +2,2 pp, hold-out +10,4 pp [+0,5; +19,6].
- Rodziny zmieniają znak między okresami:

| rodzina | dev: trafienie − 1/kurs | hold-out |
|---|---|---|
| faule | +10,2 pp [+2,0; +18,1] (138) | −0,3 pp (31) |
| spalone | −5,4 pp (101) | +18,2 pp [+5,5; +30,5] (47) |
| wybicia od bramki | +7,1 pp (63) | +9,8 pp (20) |
| odbiory | −7,5 pp (38) | −8,0 pp (17) |
| wrzuty | −7,1 pp (49) | −10,4 pp (20) |

- Typy pochodzą z 28 lig; bez 5 największych (Serie A, LK Narodów C, LE, LM, LaLiga): −0,4 pp.
- Ruch ceny do zamknięcia: **niesprawdzony**. Zamknięcie jest zapisane tylko dla nóg-kandydatów
  kuponu; z liniami tych rodzin łączy się 11 wierszy.

**7b. Mechanizm: gdzie nasza statystyka wnosi informację ponad linię Superbetu.** Linia główna,
logit P(over) = a + c·logit(cena bez marży) + b·(logit(nasze p) − logit(cena bez marży)); b = 0:
nic ponad cenę, b = 1: liczy się tylko nasze. Przedziały po meczach.

| rodzina | linie | b dev (09-18..11-10) | b hold-out (11-11..12-03) |
|---|---|---|---|
| faule | 5 510 | +0,48 [+0,29; +0,65] | +0,53 [+0,14; +0,91] |
| kartki | 16 308 | +0,33 [+0,18; +0,48] | +0,45 [+0,17; +0,77] |
| strzały | 9 153 | +0,28 [+0,15; +0,40] | +0,35 [+0,06; +0,54] |
| wybicia od bramki | 1 932 | +0,29 [+0,07; +0,56] | +0,66 [+0,07; +1,27] |
| czerwone kartki | 5 830 | +0,62 [+0,17; +1,02] | +0,70 [+0,03; +1,30] |
| rożne | 29 616 | +0,12 [+0,04; +0,21] | +0,15 [−0,02; +0,30] |
| strzały celne | 9 994 | +0,15 [−0,00; +0,28] | −0,02 [−0,26; +0,23] |
| obrony | 5 989 | +0,19 [−0,01; +0,39] | +0,15 [−0,24; +0,51] |
| spalone | 6 211 | +0,08 [−0,10; +0,28] | +0,82 [+0,47; +1,16] |
| odbiory | 1 893 | −0,11 | −0,04 |
| wrzuty | 3 328 | −0,03 | −0,27 |

Faule, kartki, strzały i wybicia: nasza statystyka trwale widzi więcej, niż jest w linii Superbetu
(w obu okresach). Pełne zaufanie do naszego p (b = 1, jak w sekcji „Rynki statystyczne”) jest za
duże, a zero za mało: właściwa waga to ok. 0,3–0,5.

**7c. Reguła z tych wag (dopasowane tylko na dev).** Typ, gdy p (zmieszane) × kurs > 1, jedna noga
na mecz, kurs 1,50–2,99, wszystkie 12 rodzin; żadnego wyboru na hold-oucie.

| okres | mecze | trafienie | 1/kurs | ROI przed podatkiem | po podatku |
|---|---|---|---|---|---|
| dev (wagi w próbie) | 1 030 | 0,570 | 0,540 | +5,2% [−0,4; +10,6] | −7,5% |
| **hold-out** | **434** | **0,606** | **0,551** | **+9,9% [+0,7; +18,9]** | −3,3% [−11,4; +4,6] |
| hold-out bez 5 największych lig | 315 | 0,632 | 0,556 | +13,8% [+3,6; +23,1] | +0,1% |
| odwrotnie: wagi z hold-outu → dev | 1 569 | 0,526 | 0,524 | −0,3% [−4,9; +4,4] | −12,2% |

Hold-out: wszystkie 4 tygodnie na plusie przed podatkiem (+23,0 / +2,3 / +11,9 / +11,0%),
obie strony (OVER +10,8%, UNDER +9,2%), 66 lig (5 największych to 27% typów). Filtr „EV po
podatku > 1” nie działa (23 mecze, −24%) — skrajne przewidywania są przesadzone.

To pierwszy wynik w tej serii pomiarów (por. `przewaga_nad_cena_2026-11-20.md`), który poza
próbą bije kurs surowy Superbetu razem z marżą. Dowód jest mieszany (kierunek odwrotny ≈ 0,
kilka reguł oglądanych na tym samym hold-oucie), więc rozstrzyga test w przód.

**Podatek płaci się raz od kuponu.** Przy ROI przed podatkiem e na nogę AKO z n nóg z różnych
meczów ma 0,88 × (1 + e)^n − 1 po podatku. Próg: n = 2 → e ≥ +6,6%, n = 3 → e ≥ +4,4%.
Przy e z hold-outu (+9,9%): AKO-2 +6,3%, AKO-3 +16,9%; przy e z dev (+5,2%): −2,7% / +2,4%.
To arytmetyka na estymacie punktowej, nie cena kuponu.

**T-STAT-BLEND-FORWARD** (`config/sofa_test_registry.json`): od 2026-12-05, około 19 meczów
dziennie. Przy 500 meczach test stopuje się, jeśli cały przedział ROI jest pod zerem. Ocena raz,
przy 1000 meczach: ZALICZONY, gdy dolna granica ROI przed podatkiem > 0. Moc testu: przy
prawdziwym +5% około 37%, przy +10% około 90%. Ocena:
`PYTHONPATH=src:. .venv/bin/python docs/sofa/evidence/rynki_statystyczne_ligi_2026-12-04/forward_blend.py --from 2026-12-05 --first-matches 1000`
(odtwarza obie tabele co do liczby). Test papierowy: nic nie drukuje, analitycy nic nie czytają.

## 8. Tanie sprawdzenia (2026-12-04, wieczór)

Operator: „przeprowadź te najtańsze”. Skrypty: `skrypty/c1.py` (8a–8d), `c2.py` (8b), `c3_conf.py` (8e).
Wszystko tylko odczyt, bez sieci.

**8a. Test krok po kroku (wagi rodzin dopasowywane co poniedziałek na wszystkich wcześniejszych
tygodniach), 10-05..12-03, jedna noga na mecz:**

| okres | mecze | trafienie | 1/kurs | ROI przed podatkiem | po podatku |
|---|---|---|---|---|---|
| cały okres | 1 909 | 0,528 | 0,541 | **−3,6% [−7,9; +0,5]** | −15,1% |
| przed 11-11 | 1 451 | 0,508 | 0,540 | −7,4% [−12,4; −2,6] | −18,5% |
| od 11-11 | 458 | 0,592 | 0,544 | +8,5% [+0,4; +17,0] | −4,5% |

Tygodnie: 10-05 −11,2%, 10-12 −3,5%, 10-19 −11,6%, 10-26 −12,5%, 11-02 +2,3%, 11-09 +27,5%,
11-16 +5,9%, 11-23 +7,7%, 11-30 +5,2%. **Przewaga pojawia się dopiero w listopadzie**; w
październiku ta sama metoda traciła. Wynik 9,9% z sekcji 7 zawdzięcza dużo temu, że hold-out
wypadł w dobrym okresie. Kontrola: ten skrypt na podziale z sekcji 7 daje 435 meczów +8,7%
(wagi liczone z nieco innego zbioru linii) — wynik jest czuły na drobne zmiany wag.

**8b. Czy to zmiana z 11-07 (tabela sezonu w SHEET dla 35 rynków — faule, wybicia, spalone,
wrzuty, odbiory)?** Nie tylko: waga naszego p rośnie też poza tymi rynkami (mało grane rodziny
poza tabelą 0,02 → 0,29; kartki / strzały / rożne poza tabelą 0,18 → 0,25), a typy poza tabelą
przeszły z −10,4% na +7,2%. Przyczyna nieustalona. Hipoteza (niezmierzona): w październiku
próbki drużyn (10 ostatnich meczów) zawierały jeszcze poprzedni sezon.

**8c. Kontrola na golach.** Ta sama metoda na rynkach goli: waga naszego p ≈ 0 (od −0,12 do +0,16),
reguła −14% … −36%. Metoda nie produkuje zysku tam, gdzie Superbet jest ostry — przewaga w
statystykach nie jest artefaktem metody.

**8d. AKO na prawdziwych typach.** Nogi z tego samego dnia są niezależne (rozrzut dziennych sum
reszt / oczekiwany przy niezależności = 1,02; ta sama liga tego samego dnia 1,04). Losowe AKO z typów
krok po kroku: AKO-2 −18,6% [−25,5; −12,0], AKO-3 −22,3% po podatku — zgodnie ze wzorem
0,88 × (1+e)^n − 1 przy e = −3,6%. AKO mnoży przewagę w obie strony.

**8e. Pewność na kuponie a informacja ze statystyki.** Wiersze z pewnością (08_confidence + 08_refusals),
run dates 10-31..12-03, 227 336 wierszy / 3 128 meczów. Zysk log-loss na 1000 wierszy ponad samą cenę
(większy = więcej informacji):

| rodzina | pewność kuponu | surowe p_central | trafienie − pewność przy pewności ≥ 0,70 |
|---|---|---|---|
| faule | 0,41 | 3,52 | – (0 wierszy) |
| spalone | 0,94 | 3,82 | +4,1 pp (931) |
| strzały | 0,41 | 2,29 | +2,9 pp (2 398) |
| czerwone kartki | 0,74 | 2,67 | +0,3 pp (1 530) |
| wybicia od bramki | 2,59 | 2,80 | – |
| rzuty karne | 0,59 | 1,22 | +1,6 pp (1 968) |
| rożne | 0,03 | 0,32 | +1,4 pp (20 642) |
| kartki | 0,04 | 0,22 | +1,2 pp (3 443) |
| strzały celne | 0,09 | 0,16 | +1,6 pp (3 962) |

Krzywa + dowody linii (przesunięcie od ceny, czapka pasma) zostawiają w pewności 10–25% informacji, którą
surowe p_central ma ponad cenę (wybicia ~90%). W strefie druku pewność jest ostrożna (trafienie 1–4 pp
nad nią) — to nie defekt bezpieczeństwa, ale kupon gorzej odróżnia dobrą nogę od złej przy tej samej
cenie, niż pozwala statystyka. Liczby w próbie, bez przedziałów; przy rodzinach < 2 000 wierszy ok. 0,3
to szum.

**8f. Czy nasze rozliczenie zgadza się z Superbetem** (przegląd kodu i dokumentów, subagent, cytaty
plik:linia sprawdzone wyrywkowo). Nic w repozytorium nie porównuje naszych rozliczeń z faktycznymi
rozliczeniami Superbetu. Jedyna spisana reguła Superbetu dotyczy kartek (punkty 1/2/3, zgodne).
Rodziny liczbowe rozlicza `metrics.extract_metric` (`src/bet/sofa/metrics.py:1739-1801`) według kluczy
Sofascore: `fouls`, `offsides`, `goalKicks`, `throwIns`, `totalTackle`, `totalShotsOnGoal`, `shotsOnGoal`,
`cornerKicks`. Po dogrywce wiersz nie jest rozliczany; brak statystyki = wiersz pominięty, nie 0;
połowy z danych połówkowych Sofascore. Wartości są wiarygodne (faule mediana 24, wybicia 15,
wrzuty 35, odbiory 32, strzały 28). **Ryzyko:** wybicia od bramki i wrzuty — nasze rozliczenie
sprzyja UNDER o 4–7,5 pp ponad cenę (wybicia suma UNDER 0,570 vs 0,495). Tak wyglądałaby różnica w
liczeniu między Sofascore a Superbetem, ale też zwykły błąd linii — rozstrzygnąć tego tu nie da się.
Reguła bez wybić, wrzutów i karnych: hold-out 310 meczów +12,1% [+2,0; +21,5]; krok po kroku cały okres
−2,8% [−7,7; +1,8], od 11-11 +9,9% [+0,7; +19,3] — zysk nie opiera się na tych rodzinach.
Rozstrzygnąć może tylko zestawienie prawdziwych rozliczeń operatora z Superbetu na tych rynkach z
naszymi ocenami tych samych meczów.

**Wpływ na kupon dziś: żaden.** Kandydat na pomiar (wymaga replay CONFIDENCE i zgody operatora na
przełącznik): pewność rodzin statystycznych z wagą rodziny zamiast stałego przesunięcia od ceny.

## 9. Etap 0: czy pewność gubi informację w każdym sporcie i rynku (2026-12-04)

Operator: „ZACZYNAJ!” (etap 0 planu naprawy). Skrypt `skrypty/e0.py`. Wiersze z pewnością
(08_confidence / 08_refusals, także `_sports`), run dates 10-31..12-03, z wynikiem i ceną bez marży:
piłka i tenis z `sofa_settled_row`, hokej / koszykówka / siatkówka z `runs/sofa/shadow/<sport>/<d>/settled.json`,
CS2 z `runs/sofa/cs2/<d>/settled.json`. Połączone: piłka 1 076 240, tenis 168 612, koszykówka 242 419 (72%
wierszy sportu), hokej 85 440 (69%), CS2 16 829 (76%), siatkówka 14 715 (32% — słaby wynik łączenia).
Miara jak w 8e: zysk log-loss na 1000 wierszy ponad samą cenę. „Prawdziwa informacja” = surowe p
ponad 3× szum w obu połowach okresu (10-31..11-16 i 11-17..12-03) i więcej niż pewność.

| sport | rodzina | wiersze | mecze | surowe p | pewność | zostaje | wiersze z pewnością ≥ 0,70 |
|---|---|---|---|---|---|---|---|
| piłka | faule | 4 767 | 455 | 3,52 | 0,41 | 12% | 0 |
| piłka | najwięcej kartek | 3 557 | 1 186 | 2,71 | 0,02 | 1% | 0 |
| piłka | strzały | 28 108 | 754 | 2,29 | 0,41 | 18% | 2 398 |
| piłka | rożne | 100 476 | 2 898 | 0,32 | 0,03 | 8% | 20 642 |
| koszykówka | przechwyty zawodnika | 2 551 | 177 | 4,66 | 1,20 | 26% | 0 |
| koszykówka | suma kwarty | 10 351 | 1 587 | 2,13 | 0,37 | 17% | 10 |
| koszykówka | suma meczu | 37 434 | 1 873 | 1,23 | 0,00 | 0% | 8 |
| koszykówka | suma drużyny | 21 842 | 1 749 | 0,94 | 0,00 | 0% | 0 |
| koszykówka | faule zawodnika | 4 753 | 222 | 7,87 | 6,55 | 83% | 0 |

- **Hokej (11 rodzin), tenis (16), siatkówka (6), CS2 (7): surowe p nie wnosi trwale nic ponad cenę** —
  nie ma czego odzyskiwać.
- W części rodzin pewność niesie **więcej** niż surowe p (propsy NBA: rzuty wolne, zbiórki; CS2 gracze;
  piłka: obie drużyny powyżej goli w 2. połowie, najwięcej strzałów celnych) — krzywa i dowody linii tam
  pomagają; nie ruszać.
- Tam, gdzie informacja ginie, nogi prawie nigdy nie dochodzą do pewności 0,70 (kurs ~1,6–2,2). Na
  głównym kuponie odzyskanie informacji zmieniłoby coś tylko w strzałach i rożnych; w faulach,
  najwięcej kartek i sumach koszykówki — tylko w osobnym wyborze (sekcja, test T-STAT-BLEND-FORWARD).
- Zastrzeżenia: miara w próbie (jeden parametr); linie jednego meczu są powiązane, więc szum przy
  rodzinach z małą liczbą meczów (przechwyty 177, faule zawodnika 222) jest większy, niż zakłada próg.

**Wniosek dla planu naprawy:** nie przebudowywać pewności w całym pipeline. Zakres to 4 rodziny piłki i
4 koszykówki. Wpływ na główny kupon: strzały i rożne (pomiar odtworzeniem CONFIDENCE); reszta tylko
przez osobny wybór.

**Poprawka (2026-12-04, `docs/sofa/evidence/statystyka_2026-12-04/conf_info.md` §0-1).** Łączenie
w `e0.py` gubiło w sportach wszystkie wiersze bez linii (w pandas `None` staje się NaN, a NaN ≠ None
w kluczu słownika; dotyczy zwycięzcy, wygranego seta, 1X2, DC, dokładnych setów) i pomijało 10-31.
Po poprawce połączonych wierszy sportów jest 465 014 zamiast 366 314 (siatkówka 39 985 zamiast 15 037).
Poza próbą (dni 11-10..12-03) istotne są tylko dwie rodziny: spalone (surowe +4,77 [+1,26; +7,95],
pewność +1,05) i faule zawodnika NBA (surowe +8,25, pewność zachowuje +7,55). Siatkówka zwycięzca:
surowe +2,40 [−2,54; +7,65]. Przy p ≥ 0,70 żadna rodzina nie jest istotna. Wniosek bez zmian: pewność
gubi informację w kubełku zbiorczym 0,00–0,60, gdzie nic się nie drukuje.

## Czego nie sprawdzono

- Ruch ceny do zamknięcia dla typów reguły: zamknięcie jest zapisywane tylko dla nóg-kandydatów
  kuponu (11 wierszy pasuje).
- Ceny otwarcia piłki nie są zapisywane (04_offer nadpisywany), więc nie
  wiadomo, czy wcześniejsza cena byłaby lepsza.
- Hokej / koszykówka (strzały, faule NBA) — inne tabele, nie mierzone tutaj.
- Sędzia przy kartkach — jest już w modelu (przełącznik referee), nie
  rozdzielany osobno.
- Dłuższa historia średnich ligowych z Sofascore — średnia ligi ma wagę ≈ 0
  przy znanej linii, więc dłuższa historia jej nie podniesie.

## Pliki

- `forward_blend.py` — zamrożona ocena T-STAT-BLEND-FORWARD (wagi rodzin, reguła, raport, rachunek AKO).
- `forward_lowliq.py` — zamrożona ocena wycofanego T-LOWLIQ-STAT-FORWARD.
- `skrypty/` — pomiar: `extract.py` (zrzut z bazy, ~10 s), `common.py`,
  `a1_roi.py` (sekcja 1), `a2_league.py` + `a3.py` (sekcja 2, trwałość),
  `a4_wf.py` (sekcja 2, na pieniądzach), `a5_combo.py` (sekcje 3–4), `b1.py` (7a),
  `b2_clv.py` (7a, zamknięcie), `b3_blend.py` (7b), `b4_blend_rule.py` + `b5_robust.py` (7c),
  `c1.py` / `c2.py` / `c3_conf.py` (sekcja 8), `e0.py` (sekcja 9);
  uruchamiane z katalogu roboczego (`STAT_SCR`); `a1_wynik.txt` pełna tabela.
