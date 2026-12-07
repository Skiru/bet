# Pomiar: czy offset line evidence (gap, K) za mocno obcina pewność — 2026-12-07

Pomiar tylko do odczytu. Nic nie zmienia tego, co się drukuje. Pre-rejestracja:
`data/refit_2026-12-07/PREREG.md` (zapisana przed liczeniem, niezmieniona).
Skrypt: `scripts/sofa/measure_offset_gap_k.py` (test
`tests/sofa/test_measure_offset_gap_k.py`). Wyniki: `data/refit_2026-12-07/result_T1107.json`,
`result_T1121.json`, `key_bucket_T1107.json`.

## Wniosek w skrócie

- **Offset nie „orze” pipeline'u.** Poza próbą (30 dni, 1,98 mln linii,
  22 454 mecze) offset według kubełka gap jest skalibrowany tam, gdzie działa.
  W kubełkach 1–4 (d ≥ −0,05) piłka po offsecie: +0,4 / +0,3 / +0,8 / +1,2 pp
  (realised − pewność), sama krzywa: −1,4 / −5,1 / −7,8 / −15,2 pp. Na 252
  komórkach klucz × kubełek 1–4 offset mija się z danymi w 11 za mocno i w 10
  za słabo (≈ poziom przypadku), średnio o 0,0 pp.
- **Wyłączenie offsetu (V3) jest gorsze** w piłce, tenisie i hokeju (log loss,
  przedziały powyżej zera). Nogi, które by weszły, realizują się
  **−6,8 pp [−7,7; −5,9]** poniżej swojej pewności (16 418 nóg w 30 dni).
- **Gdzie pewność jest naprawdę za niska:** kubełek 0 (d < −0,05, krzywa
  wyraźnie pod ceną). Tam offset wynosi 0 z reguły („nigdy powyżej 0”), a linie
  realizują się +3,6 pp (piłka) / +4,2 (tenis) / +3,9 (hokej) powyżej krzywej.
  80 z 91 komórek „za nisko” to kubełek 0. Podniesienie ich oznaczałoby, że
  **cena podnosi pewność**, co łamie twardą regułę (cena może tylko obniżyć).
  Dlatego nie proponuję tego.
- **K (V1):** walidacja wewnątrz treningu wybrała K = 800 (brzeg siatki),
  globalnie i w każdym sporcie. Formalnie **PASSED**: Δ log loss −0,00014
  [−0,00017; −0,00012]. Efekt jest jednak znikomy: na liniach ≥ 0,70 Δ ≈ 0,
  kalibracja drukowanych bez zmian. Zmienia ~57 nóg dziennie w każdą stronę
  (+1 723 / −1 617 w 30 dni; wchodzące +0,8 pp, wypadające +0,8 pp).
- **Pula rodziny (V2, V2K): NOT_PASSED** — gorsza od puli sportu (piłka,
  hokej).
- **Cap pasma ceny (V5 = bez capa): NOT_PASSED w całości**, bo koszykówka,
  CS2 i siatkówka bez capa są wyraźnie gorsze (wchodzące nogi −12 / −16 /
  −15 pp). W piłce i tenisie cap obcina jednak nogi, które realizują się na
  poziomie swojej pewności: piłka +5 937 nóg, −0,7 pp [−1,9; +0,6], tenis
  +1 794, −0,9 pp [−3,1; +1,3]. Log loss piłki −0,0025, tenisa −0,0032
  (przedziały poniżej zera). To **trop**, nie wynik: wariant „bez capa tylko w
  piłce i tenisie” nie był pre-rejestrowany (sekcja „Trop: cap pasma”).
- **Krzywe same (V4):** na liniach z krzywą ≥ 0,70 krzywa jest w średniej
  blisko rzeczywistości (piłka −0,3 pp, tenis −1,3, hokej +0,2, koszykówka
  +2,3, CS2 −2,8, siatkówka +0,1). Krzywe nie ścinają. Bez offsetu drukowane
  nogi realizują się jednak −2,9 pp poniżej pewności, bo bramka x ≥ 0,90
  wybiera linie z dużym d.
- **Kartki** to jedna linia wśród wielu, szczegóły niżej. Nie decydują o wyniku.

**Werdykt wg PREREG: V1g / V1s PASSED (efekt znikomy); V2, V2K, V3, V5 NOT_PASSED.**

## Dane i metoda

- Wiersze to dokładnie wejścia `line_evidence.fit` z porannego
  `fit_line_evidence.py --before 2026-12-07` (przechwycone w dry-run):
  główny fit piłka/tenis 3 360 429, model punktowy tenisa 184 799, symulator
  piłki 453 567, schedule term 747 900, sporty + gracze 1 383 842.
  **Kontrola odtworzenia:** złożenie fitu z tych wierszy daje plik
  `config/sofa_superbet_line_evidence.json` z 12-07: 650 kluczy, 0 różnic w
  `n` i `printable_by_gap`, pule gap piłki/tenisa/hokeja identyczne
  (`data/refit_2026-12-07/repro_check.py`).
- Baza: krzywe dnia 12-07. Piłka/tenis dopasowane na historii do 10-16, sporty
  do 10-06. Test jest więc poza próbą także dla krzywych.
- Nie odtworzone, a dotyczące druku: marża drabinki 15%, bramki kształtu,
  wiek próby, start i świeżość ceny, odczyty. Druk symulowany przez floor
  (0,70 / 0,60), CATCH_ALL (p ≥ 0,60), x ≥ 0,90 i kurs ≥ 1,0867.
- Bazy danych nie czytano (wiersze są na dysku). Kopia VACUUM INTO nie była
  potrzebna.
- Split T = 2026-11-07: trening < 11-07, test 11-07..12-06 (**30 dni**).
  Walidacja K wewnątrz treningu: fit < 10-24, ocena 10-24..11-06. Fit raz na
  T; produkcja refituje codziennie, to uproszczenie wspólne dla wariantów.
  Bootstrap po meczach (2000).

## Warianty — populacja (a), wszystkie linie z krzywą (1 980 431)

Δ = wariant − V0, sparowane na tych samych liniach. „a70” to linie z krzywą ≥ 0,70.

| wariant | Δ log loss (a) | Δ log loss (a70) | realised − pewność (a70) |
|---|---|---|---|
| V0 obecny (K 200) | — (0,60306) | — | +2,18 pp [+1,96; +2,40] |
| V1g / V1s (K 800) | −0,00014 [−0,00017; −0,00012] | −0,00001 [−0,00005; +0,00004] | +2,18 |
| V2 pula rodziny | +0,00025 [+0,00022; +0,00028] | +0,00008 | +2,17 |
| V2K pula rodziny, K 800 | +0,00007 [+0,00003; +0,00010] | +0,00006 | +2,18 |
| V3 bez offsetu | −0,00284 [−0,00332; −0,00234] ¹ | +0,00190 [+0,00148; +0,00232] | +1,05 |
| V5 bez capa pasma | −0,00099 [−0,00116; −0,00080] | −0,00023 [−0,00044; −0,00003] | +1,83 |
| sama krzywa | +0,00214 [+0,00151; +0,00278] | +0,00511 | −0,36 |

¹ Zysk V3 na wszystkich liniach pochodzi z siatkówki (−0,191) i CS2 (−0,003).
Tamtejsze offsety klucza (`points_handicap` −0,22, `points_total` −0,27) są
odejmowane także od linii z niską krzywą i zbijają pewność do 0. Na druk ma to
mały wpływ (patrz „Uboczne”). W piłce V3 +0,0037, w tenisie +0,0043, w hokeju
+0,0020; wszystkie przedziały powyżej zera.

Δ log loss per sport (CI):

| sport | V1g | V3 | V5 |
|---|---|---|---|
| piłka (1 244 774) | −0,00022 [−0,00025; −0,00018] | +0,00372 [+0,00347; +0,00396] | −0,00252 [−0,00269; −0,00235] |
| tenis (243 755) | 0,00000 [−0,00008; +0,00008] | +0,00426 [+0,00344; +0,00509] | −0,00316 [−0,00352; −0,00282] |
| hokej (121 953) | −0,00010 [−0,00018; −0,00003] | +0,00203 [+0,00155; +0,00255] | −0,00091 [−0,00118; −0,00063] |
| koszykówka (295 757) | 0 | −0,00008 | +0,00591 [+0,00520; +0,00664] |
| siatkówka (60 182) | 0 | −0,19075 | +0,00389 [+0,00294; +0,00487] |
| CS2 (14 010) | 0 | −0,00324 | +0,00562 [+0,00208; +0,00919] |

## Populacja (b) — nogi drukowalne (symulowane bramki)

| wariant | nogi | wchodzi / wypada vs V0 | realised − pewność | wchodzące: realised − pewność | ROI (drugorzędne) |
|---|---|---|---|---|---|
| V0 | 182 913 | — | +0,51 pp [+0,24; +0,81] | — | −5,1% |
| V1g | 183 019 | +1 723 / −1 617 | +0,51 | +0,78 [−1,29; +2,96] | −5,1% |
| V2 | 182 654 | +833 / −1 092 | +0,49 | −0,90 [−3,90; +2,15] | −5,1% |
| V2K | 183 467 | +2 212 / −1 658 | +0,50 | −0,08 [−2,05; +1,70] | −5,1% |
| V3 | 193 949 | +16 418 / −5 382 | **−1,42 [−1,69; −1,11]** | **−6,81 [−7,67; −5,90]** | −5,1% |
| V5 | 191 660 | +8 747 / −0 | +0,37 [+0,09; +0,67] | −2,18 [−3,19; −1,11] | −5,1% |
| sama krzywa | 232 669 | +49 756 / −0 | −2,93 [−3,24; −2,61] | −9,03 | −5,2% |

Nogi drukowane przez V0 per sport: piłka +0,5 pp [+0,2; +0,8] (139 350),
tenis +0,6 [0,0; +1,3] (27 846), hokej +1,0 [+0,1; +2,0] (10 724), siatkówka
+0,1 (4 340), CS2 +1,1 (299), **koszykówka −6,3 pp [−11,2; −1,4] (460)**.
Koszykówka czyta jeden offset klucza, bez kubełków gap. To osobny trop,
zgodny z pomiarem z 10-30 („za mało nóg”).

## Kalibracja per kubełek gap (linie z krzywą ≥ 0,70; realised − pewność, pp)

| sport kubełek | linie | druk V0 | sama krzywa | V0 | V0 drukowane | V3 |
|---|---|---|---|---|---|---|
| piłka 0 (d < −0,05) | 136 441 | 46 334 | +3,6 | +3,8 | +1,5 | +3,8 |
| piłka 1 | 97 011 | 65 250 | −1,4 | +0,4 | −0,2 | −0,7 |
| piłka 2 | 24 421 | 17 312 | −5,1 | +0,3 | +0,1 | −2,9 |
| piłka 3 | 12 022 | 6 204 | −7,8 | +0,8 | +0,5 | −4,1 |
| piłka 4 (d ≥ 0,06) | 13 941 | 1 853 | −15,2 | +1,2 [−0,3; +2,6] | −1,6 [−4,6; +1,2] | −4,6 |
| tenis 0 | 18 525 | 6 916 | +4,2 | +4,4 | +2,0 | +4,4 |
| tenis 1 | 20 632 | 13 861 | −1,5 | +0,4 | 0,0 | −0,6 |
| tenis 2 | 4 720 | 3 265 | −3,7 | +1,6 | +1,6 | −0,8 |
| tenis 3 | 2 548 | 1 038 | −9,3 | −0,4 | −2,4 | −4,0 |
| tenis 4 | 4 542 | 54 | −15,6 | +6,1 [+3,2; +8,9] | +3,8 (n 54) | −0,6 |
| hokej 0 | 8 265 | 4 477 | +3,9 | +4,0 | +2,2 | +4,0 |
| hokej 1 | 6 098 | 5 291 | −0,4 | +0,5 | +0,4 | −0,1 |
| hokej 2 | 1 196 | 737 | −4,1 | +0,6 | −1,0 | −1,5 |
| hokej 3 | 566 | 82 | −6,7 | +5,0 [+1,0; +8,7] | +5,9 | −2,3 |
| hokej 4 | 1 001 | 115 | −16,9 | −0,4 | −5,0 | −3,8 |

V3 w kubełkach 2–4 jest lepszy od samej krzywej, bo częściowo ratuje go cap
pasma. Tenis w kubełku 4 jest obcięty za mocno (+6,1 pp), ale drukuje tam
tylko 54 nogi w 30 dni.

## Kalibracja per rodzina (linie ≥ 0,70, n ≥ 2 000; pp)

| rodzina | linie | druk V0 | sama krzywa | V0 | V0 drukowane | V3 |
|---|---|---|---|---|---|---|
| piłka gole / wynik | 207 055 | 98 027 | −0,2 | +2,2 | +0,5 [+0,1; +0,9] | +1,1 |
| piłka rożne | 34 637 | 21 802 | −0,5 | +1,2 | +0,6 [−0,2; +1,3] | +0,3 |
| piłka strzały | 15 792 | 6 151 | +0,2 | +2,6 | +0,6 [−0,9; +2,1] | +1,4 |
| piłka kartki | 10 232 | 5 021 | −0,1 | +1,7 | +0,4 [−1,1; +1,8] | +0,6 |
| piłka interwencje | 3 499 | 1 483 | −1,7 | +0,9 | −2,2 [−4,9; +0,4] | −1,0 |
| piłka faule | 2 298 | 416 | −0,3 | +1,9 | **−4,9 [−9,1; −0,6]** | +0,8 |
| piłka odbiory | 2 096 | 201 | −0,9 | 0,0 | **−10,5 [−16,9; −4,1]** | −0,1 |
| tenis gemy | 42 696 | 21 688 | −1,6 | +2,0 | +0,7 [0,0; +1,3] | +0,7 |
| tenis sety | 3 920 | 1 827 | −0,2 | +3,4 | +1,2 | +1,5 |
| hokej tercje drużyny | 3 089 | 2 243 | +2,0 | +3,5 | +2,7 [+1,2; +4,4] | +2,4 |
| hokej tercje razem | 3 257 | 2 702 | +2,4 | +2,8 | +1,9 [+0,5; +3,3] | +2,5 |
| hokej drużyna | 3 743 | 1 800 | −1,0 | +2,0 | −0,7 | +1,7 |
| siatkówka sety | 2 426 | 1 997 | +0,6 | +1,2 | +1,6 | +1,2 |

Na wszystkich liniach ≥ 0,70 V0 zaniża średnio o ~2 pp, głównie przez
kubełek 0. Na nogach drukowanych jest skalibrowany co do ±1 pp. Wyjątek:
faule i odbiory przeszacowują (mało nóg, offset za słaby). Hokejowe tercje
zaniżają o ~2–3 pp.

## Dyskryminacja w paśmie ceny (AUC pewności, pasma 1/kurs)

| wariant | 0,5–0,6 | 0,6–0,7 | 0,7–0,8 | 0,8–0,9 | 0,9–1,0 |
|---|---|---|---|---|---|
| V0 | 0,5155 | 0,5333 | 0,5446 | 0,5622 | 0,5961 |
| V1g | 0,5155 | 0,5334 | 0,5445 | 0,5621 | 0,5960 |
| V3 | 0,5155 | 0,5325 | 0,5435 | 0,5567 | 0,5904 |
| V5 | 0,5153 | 0,5317 | 0,5440 | 0,5625 | 0,5982 |
| sama krzywa | 0,5151 | 0,5288 | 0,5405 | 0,5572 | 0,5925 |

Offset nieco poprawia rozróżnianie w paśmie ceny (0,8–0,9: 0,5622 vs 0,5567
bez offsetu). Rozróżnianie dobrej 1,20 od złej 1,20 jest słabe w każdym
wariancie (AUC 0,52–0,60).

## Klucze, gdzie offset najmocniej mija się z danymi

Komórki klucz × kubełek gap, n_test ≥ 100. „Ideał” to realised − krzywa na
teście, offset z fitu treningowego (`key_bucket_T1107.json`; diagnostyka
opisowa, po pre-rejestracji). 389 komórek, offset poza przedziałem w 101:
80 w kubełku 0 (offset 0 z reguły, linie powyżej krzywej) i 21 w kubełkach 1–4.

Kubełki 1–4, offset za mocny (pewność za niska):

| klucz | kubełek | n test | mecze | ideał | offset V0 | różnica [CI] |
|---|---|---|---|---|---|---|
| tenis kobiety games_won_set1_for OVER | 4 | 166 | 126 | −11,6 | −22,6 | +11,0 [+2,4; +18,8] |
| tenis kobiety games_won_set2_for OVER | 4 | 136 | 102 | −12,4 | −23,1 | +10,7 [+1,6; +20,0] |
| hokej period_team_total UNDER | 2 | 155 | 137 | +1,7 | −6,5 | +8,2 [+2,4; +14,0] |
| piłka result_handicap OVER | 3 | 424 | 423 | −2,5 | −10,5 | +8,1 [+4,4; +11,5] |

Kubełki 1–4, offset za słaby (pewność za wysoka):

| klucz | kubełek | n test | mecze | ideał | offset V0 | różnica [CI] |
|---|---|---|---|---|---|---|
| piłka corners_for OVER | 4 | 203 | 145 | −25,6 | −12,4 | −13,2 [−21,5; −4,6] |
| piłka shots_for OVER | 4 | 212 | 105 | −23,2 | −11,6 | −11,6 [−22,3; −0,7] |
| piłka corners_total OVER | 4 | 110 | 86 | −23,1 | −11,9 | −11,2 [−21,8; −0,2] |
| piłka saves_for UNDER | 2 | 130 | 123 | −15,0 | −3,9 | −11,2 [−19,3; −3,2] |
| tenis games_won_for OVER | 3 | 141 | 130 | −17,9 | −7,9 | −9,9 [−19,0; −1,3] |
| piłka goals_for OVER | 3 | 375 | 371 | −14,3 | −5,3 | −9,0 [−13,8; −4,2] |
| piłka cards_points_total UNDER | 2 | 155 | 142 | −14,0 | −5,5 | −8,5 [−16,6; −0,7] |

Kubełek 0, offset 0, linie wyraźnie powyżej krzywej (przykłady): piłka
first_goal OVER +11,8 pp, tenis set2_won_for OVER +11,1, piłka draw_no_bet
OVER +7,7 [+5,4; +9,9] (710 linii), hokej period_dnb +9,5. Wszystko w
kubełku 0. Podniesienie tych linii oznaczałoby, że cena podnosi pewność.

Per klucz, n linii testu ≥ 0,70 ≥ 300 (135 kluczy): V0 zaniża z przedziałem
powyżej zera w 64, przeszacowuje z przedziałem poniżej zera w 0. Sama krzywa
zaniża w 17 i przeszacowuje w 24.

## Kartki — jedna linia wśród wielu

`cards_points_total|OVER`, test 11-07..12-06: 1 201 linii z krzywą ≥ 0,70.
Sama krzywa +2,8 pp [+0,3; +5,1], V0 +3,7 pp [+1,2; +6,1], druk V0 566 nóg
(V3: 633). W kubełku 4, czyli kubełku Barcelona–Celta (12-05, @1,39, krzywa
0,802, offset −0,120 → 0,682): 19 linii treningu (−4,4 pp) i 29 linii testu
(+8,7 pp), ok. 27 meczów. To szum, niezależnie od kierunku. Offset tej komórki
to w praktyce pula sportu (48 vs K 200), a pula piłki w kubełku 4 na teście
trzyma się: V0 +1,2 pp [−0,3; +2,6]. UNDER w kubełku 4: −9,7 pp na 122 liniach
testu przy offsecie −16,8 (różnica +7,1 [−3,1; +16,2], ns). Rodzina kartek na
nogach drukowanych: +0,4 pp [−1,1; +1,8]. Kartki nie są systematycznie
obcinane na druku.

## Trop: cap pasma ceny w piłce i tenisie (nie pre-rejestrowany)

V5 jest NOT_PASSED jako całość, bo w koszykówce, CS2 i siatkówce cap
przytrzymuje nogi, które realizują się 12–16 pp poniżej pewności. W piłce i
tenisie log loss bez capa jest lepszy (−0,0025 / −0,0032, CI poniżej zera), a
nogi, które cap wycina, realizują się blisko swojej pewności: piłka 5 937 nóg
−0,7 pp [−1,9; +0,6], tenis 1 794 −0,9 [−3,1; +1,3], hokej 133 −10,5. Na
liniach ≥ 0,70 zysk jest mały (−0,00023 łącznie), większość zysku log loss
przypada na linie poniżej 0,70. Taki wariant („bez capa w piłce i tenisie”)
wymaga własnej pre-rejestracji na danych po 12-07 albo na innym splicie
ustalonym z góry. Wynik T2 niżej to tylko odporność.

## Odporność: T2 = 2026-11-21 (test 16 dni)

Trening < 11-21, walidacja K na 11-07..11-20, test 11-21..12-06: 1 172 162
linie, 12 344 mecze. Werdykty takie same: V1g / V1s PASSED (K 800; V1s w
tenisie 400), V2, V2K, V3, V5 NOT_PASSED.

- V1g: Δ log loss −0,00013 [−0,00016; −0,00011], a70 −0,00007 [−0,00013;
  −0,00002]; druk +1 641 / −962, wchodzące +1,0 pp [−1,1; +3,2].
- V3: piłka +0,0038, tenis +0,0047 (CI > 0), hokej +0,0009 [−0,0000;
  +0,0018]; wchodzące −5,7 pp [−6,8; −4,6].
- V5 (bez capa): piłka −0,0023, +4 831 nóg, wchodzące **+0,3 pp [−1,1; +1,7]**;
  tenis −0,0029, +664, −3,1 [−6,9; +0,5]; hokej +114, −6,3; koszykówka /
  CS2 / siatkówka wchodzące −15 / −12 / −14 pp. Trop „bez capa w piłce”
  trzyma się na drugim splicie. Tenis jest słabszy.

## Co włączyłby przełącznik, gdyby operator chciał K = 800

V1 przechodzi próg z efektem znikomym (log loss −0,014%, zero na liniach
≥ 0,70). K = 800 leży na brzegu siatki, więc trend mówi, że komórka klucza
prawie nic nie wnosi ponad pulę sportu. Gdyby operator chciał to włączyć,
przełącznik wyglądałby tak (**nie wdrożony**):

- `epochs.PRICE_GAP_SHRINK_K_800_FROM_UTC = datetime(<D>, 0, 0, tzinfo=UTC)`
  (następny dzień 00:00Z) i `epochs.price_gap_shrink_k(date) -> int`
  (800 od dnia, 200 wcześniej);
- `fit_line_evidence.py` zapisuje w pliku
  `price_gap_shrink_k = epochs.price_gap_shrink_k(args.before)`. Czytnik
  (`LineEvidence.gap_offset`) już czyta K z pliku, więc dzień, który czyta
  plik dopasowany przed nim, bierze K tego dnia. Ranny refit dnia D zapisze 800.
- `PRICE_GAP_SHRINK_K` zostaje na liście `UNFITTED_CONSTANTS` (800 wybrane na
  siatce, nie dopasowane w sposób ciągły). Ledger: nowa epoka.

Moja rekomendacja: nie włączać tylko dla tego wyniku. Zmienia ~57 nóg dziennie
w każdą stronę bez różnicy w kalibracji.

## Wdrożenie K = 800 (zgoda operatora 2026-12-07: „TAK!!!! WDROZ INSTALUJ”)

Wbrew rekomendacji powyżej operator zdecydował się włączyć K = 800 na podstawie reguł
„lepsze od zainstalowanego = instaluj” (11-06) i „najpierw statystyka” (12-04). V1g
przechodzi na obu splitach, żaden sport nie wychodzi gorzej.

- **Przełącznik:** `epochs.PRICE_GAP_SHRINK_K_800_FROM_UTC` = 2026-12-08 00:00Z,
  `epochs.price_gap_shrink_k(date, build_at)` (200 przed, 800 od). Dzień 12-07 nie jest
  ruszany.
- **Skąd czytane K:** z budowanego dnia i zegara budowy. `LineEvidence.price_gap_shrink_k`
  przekazują wszystkie miejsca ładowania (`run_confidence`, `run_sport_confidence`,
  `verify_legs` ×2, `audit_variants`). Wartość z dnia wygrywa z polem pliku. Pole
  `price_gap_shrink_k` w `config/sofa_superbet_line_evidence.json` jest tylko zapisem K
  dnia `--before`. Przebudowa 12-07 po porannym refitcie 12-08 dalej czyta 200.
- **Bez refitu:** K jest czytane, nie dopasowywane. `PRICE_GAP_SHRINK_K` zostaje w
  `UNFITTED_CONSTANTS`.
- **Ledger:** nowa grupa „od 12-08” (`audit_ledger.PRICE_GAP_K800_EPOCH_FROM_DATE`).
- **E2E na kopii 12-07:** przebieg w scratchu, zegar budowy 08:51Z, przełącznik
  przesunięty na 12-07 i porównany z wyłączonym.
  - CONFIDENCE: zmienia się 1 045 pewności (912 piłka, 133 tenis), max |Δ| 3,5 pp.
    Wypada 13 nóg (piłka), wchodzi 9 (6 piłka, 3 tenis).
  - SPORT_CONFIDENCE: zmienia się tylko hokej (13 pewności, 1 noga wypada). Koszykówka,
    siatkówka i CS2 bez zmian.
  - Prawdziwe pliki 12-07 (08_confidence, 08_confidence_sports, 11_coupon, PDF) mają md5
    identyczne jak przed próbą.
- **Bramki:** pytest `tests/sofa` 7 287 passed / 3 skipped, ruff czysty, mypy --strict
  418 plików bez uwag, rejestr testów 53 / 0. Test:
  `tests/sofa/test_price_gap_shrink_k800.py`.

## Uboczne (nie badane głębiej)

- Siatkówka: offset klucza (`points_handicap` −0,22, `points_total` −0,27)
  jest odejmowany także od linii z krzywą < 0,70, aż do pewności 0. Na
  liniach ≥ 0,70 V3 dodaje 109 nóg siatkówki, +2,4 pp [−5,5; +9,9]. To raczej
  kwestia zakresu stosowania offsetu (mierzony na ≥ 0,70) niż druku.
- Koszykówka: nogi drukowane −6,3 pp [−11,2; −1,4] (460). Offset jednego
  klucza bez kubełków gap jest tam za słaby.
- Piłka faule −4,9 pp i odbiory −10,5 pp na nogach drukowanych (416 / 201).

## Poza zakresem

Kupon 12-05 ma 30 pozycji z meczu 16462494 (FC Barcelona – Celta Vigo).
Sprawdzone 2026-12-07: **to nie jest błąd**. `SAME_EVENT_DEDUP` drukuje raz
ten sam wynik zapisany pod dwiema nazwami rynku (`bet.sofa.leg_identity`,
coupon-rules „One event, one leg”). Nie ogranicza meczu do jednej nogi.
30 pozycji to 30 różnych rynków lub linii. Bloki innych meczów tego dnia
mają do 75 pozycji. Reguła tego dnia działała: usunęła 91 duplikatów
(`11_coupon.json` `same_event_dedup.removed`).

## Załącznik: PREREG (kopia 1:1 z data/refit_2026-12-07/PREREG.md)

```text
# PREREG - pomiar offsetu line evidence (gap / K) - 2026-12-07

Zapisane PRZED liczeniem metryk. Nie zmieniane po pierwszym przebiegu oceny.

## Dane
- Wiersze = dokładnie te, z których `fit_line_evidence.py --before 2026-12-07
  --sport-rows-dir data/line_evidence/rows_before_2026-12-07` buduje dzisiejsze
  line evidence: przechwycone wejścia każdego wywołania `line_evidence.fit`
  (główny fit piłka/tenis z `07_settled.json`, model punktowy tenisa, symulator
  piłki, schedule term, sporty z `*_superbet_settled.jsonl` + gracze).
  `base` = krzywa, którą czyta dzień 2026-12-07 (te same wrappery co fit).
  Żadnego 13_results. Baza danych nie jest czytana (wiersze są na dysku) -
  kopia VACUUM INTO niepotrzebna; jeśli okaże się potrzebna, robię ją.
- Data linii = data z pola `game`.
- Krzywe: piłka/tenis dopasowane na historii do 2026-10-16, sporty do
  2026-10-06 -> cały zbiór testowy jest poza próbą także dla krzywych.

## Split
- T = 2026-11-07. Trening: linie < 11-07 (piłka/tenis od 10-05, sporty od
  09-28). Test: 11-07 .. 12-06 = 30 dni.
- Walidacja WEWNĄTRZ treningu (wybór K w V1/V2K): fit na liniach < 10-24,
  ocena na 10-24 .. 11-06; kryterium: log loss na populacji (a) sportów z
  offsetem gap (football, tennis, hockey).
- Dodatkowo (tylko odporność, nie kryterium): T2 = 2026-11-21 (test 16 dni).
- Fit oceniany raz na T (produkcja refituje co rano - to uproszczenie,
  wspólne dla wszystkich wariantów).

## Warianty (pewność = LineEvidence.read, v2, bucket_deff, gap sports
football/tennis/hockey, jak w run_confidence)
- V0: obecny - krzywa + offset gap z K=200 + cap pasma ceny.
- V1g: K globalne z siatki {0,25,50,100,200,400,800}, wybór na walidacji.
- V1s: K per sport (ta sama siatka), wybór na walidacji per sport.
- V2: offset ściągany do puli RODZINY rynków w kubełku gap (K=200); pula
  rodziny wymaga >= 200 linii w kubełku, inaczej pula sportu. Rodzina =
  `family_of(key)` w skrypcie pomiarowym (tokeny: cards, corners, fouls,
  offsides, shots, saves, tackles, throw_ins, goal_kicks, goals-like
  [goals/btts/clean_sheet/result/score/htft/half/first_goal/dnb/double_chance/
  win], tenis: aces, double_faults, serve_points, games, sets, tiebreak;
  sporty: pierwsza część klucza przed '|'; reszta 'other').
- V2K: V2 z K wybranym na walidacji (siatka jw.).
- V3: sama krzywa + cap pasma (offset = 0).
- V5: V0 bez capa pasma ceny (wkład capa).
- V4 (diagnostyka): krzywa vs rzeczywistość per klucz, n >= 300 linii testu.
- Sporty bez offsetu gap (koszykówka, siatkówka, CS2) mają w V1/V2 offset
  bez zmian (offset klucza) - różnią się tylko w V3/V5.

## Populacje
- (a) wszystkie linie testu z krzywą (base != None); dodatkowo (a70) linie z
  krzywą >= 0.70.
- (b) linie "printable" pod danym wariantem: pewność >= leg_floor (0.70;
  0.60 dla kluczy floor), p >= 0.60 (CATCH_ALL), pewność x kurs >= 0.90,
  kurs >= MIN_ODDS (1.0867). NIE odtwarzam: marży drabinki 15%, bramek
  kształtu, wieku próby, startu/świeżości ceny, odczytów - nazwane w raporcie.

## Metryki
- log loss i Brier (pewność obcięta do [1e-4, 1-1e-4]) - różnica sparowana
  V - V0 na tych samych liniach, 95% CI z bootstrapu po meczach (2000).
- Kalibracja: realised - pewność per sport, per rodzina, per kubełek gap.
- Dyskryminacja: AUC pewności w pasmach 1/kurs [0.5,0.6) [0.6,0.7)
  [0.7,0.8) [0.8,0.9) [0.9,1.0) - opis, nie kryterium.
- (b): liczba nóg, wchodzące/wypadające vs V0, realised - pewność (CI), ROI
  przy kursie tylko jako kolumna drugorzędna.

## Próg przyjęcia (PASSED wariantu V vs V0)
1. (a): Δ log loss (V - V0) z 95% CI całkowicie < 0;
2. żaden sport z Δ log loss CI całkowicie > 0;
3. (b): nogi drukowane przez V: realised - pewność >= -1 pp (punkt), a nogi
   WCHODZĄCE (drukowane w V, nie w V0): realised - pewność >= -3 pp (punkt).
Wszystkie trzy -> PASSED; inaczej NOT_PASSED. ROI/podatek nie są kryterium.
Kartki (cards_points_total) raportowane jako jedna linia wśród wielu, bez
wpływu na wynik.
```
