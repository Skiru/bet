# Zawodnicy NBA: ponowny pomiar przy 319 meczach sezonu 2026-27 (2026-12-04)

Strumień `nba_players` przebiegu „najpierw statystyka” 2026-12-04. Wszystko offline,
baza tylko do odczytu (`mode=ro`), modele w procesie. **Nic nie zostało zainstalowane,
przełączone ani zapisane w `config/`.** Skrypty i wyniki: `data/stat_2026-12-04/nba_players/`.
Kontynuacja `docs/sofa/evidence/nba_player_model_2026-10-26.md` (wtedy 41 meczów).

## 1. Co jest dziś

- Historia: 325 meczów NBA 2026-27 (10-20..12-04), 319 z pudełkiem (`lineups_json`).
- Rozliczone linie zawodników Superbetu (`runs/sofa/shadow/basketball/*/settled.json`):
  65 376 linii (obie strony) w 318 meczach, z `model_p` 59 982 linii w 311 meczach.
  Linie na rodzinę: rzuty z gry (oddane / trafione), straty, za 2 (oddane / trafione),
  faule, rzuty wolne (oddane / trafione) po ~4 200; punkty 4 019; za 3 oddane 3 937;
  zbiórki 3 740; pkt+zb 3 663; trójki 3 157; asysty 2 924; pkt+as 2 867; pkt+zb+as 2 790;
  zb+as 2 763; **przechwyty 1 212; bloki 668**.
- `08_confidence_sports.json`: **zero** nóg zawodników koszykówki od początku. Odmowy
  wierszy NBA 10-20..12-05: 121 682 (BELOW_FLOOR 103 742, NO_MODEL_P 8 152,
  NO_LINE_EVIDENCE 7 208, KICKED_OFF 2 580); 74 wiersze >= 0,60, żaden >= 0,70.
  Najwyższa pewność w rodzinie: bloki 0,673, przechwyty 0,642, reszta <= 0,60.
- Pudełko != wynik: w rozliczeniach NBA 2026-27 żaden mecz z `player_no_box` (0 z 324).

## 2. Zainstalowany model (`player_rate_v3`) na liniach Superbetu

`a_lines.txt`, `a2_line_mae.txt`, `a3_conf_vs_p.txt`; bootstrap po meczu (1000).

| rodzina | linie | błąd średniej (model - wynik) | log-loss p | p >= 0,70: deklaruje / trafia |
|---|---|---|---|---|
| punkty | 3 595 | +0,11 [-0,13; +0,33] | 0,714 | 0,750 / 0,490 |
| zbiórki | 3 358 | -0,00 [-0,10; +0,09] | 0,703 | 0,765 / 0,556 |
| asysty | 2 637 | -0,04 [-0,13; +0,04] | 0,697 | 0,748 / 0,554 |
| trójki | 2 807 | -0,03 [-0,08; +0,02] | 0,694 | 0,739 / 0,597 |
| pkt+zb+as | 2 521 | +0,05 [-0,30; +0,43] | 0,712 | 0,758 / 0,500 |
| faule | 3 913 | -0,04 [-0,09; +0,01] | 0,689 | 0,748 / 0,622 |
| straty | 3 916 | -0,05 [-0,09; -0,00] | 0,691 | 0,743 / 0,607 |
| **przechwyty** | 1 120 | +0,05 [-0,02; +0,11] | 0,658 | **0,737 / 0,759** (n 87) |
| **bloki** | 602 | +0,08 [-0,01; +0,16] | 0,651 | **0,762 / 0,745** (n 98) |
| razem | 59 982 | - | 0,702 (> ln 2) | 0,751 / 0,571 |

- **Średnia modelu jest nieobciążona** w każdej rodzinie (przedziały obejmują zero albo
  |błąd| <= 0,14). Problem nie leży w średniej.
- **Górne kubełki na liniach Superbetu są zbyt pewne** w obu kierunkach: p 0,7-0,8
  trafia 0,573 przy 0,735 (OVER 0,565, UNDER 0,575), p >= 0,8 trafia 0,560 przy 0,842.
  Na liniach syntetycznych z historii (najbliższa linia do mediany 20 meczów) to samo p
  jest skalibrowane albo niedopewne (asysty 0,7-0,8: 0,741 / 0,755, `b_analyze.txt`).
  To efekt doboru linii: linia bukmachera zawiera informację, której model nie ma
  (raport kontuzji, rotacja), więc gdy model odbiega od linii, zwykle myli się model.
- Odchylenie modelu od linii prawie nic nie mówi o wyniku w punktach i sumach
  (korelacja (model - linia, wynik - linia) 0,00-0,02), mało w zbiórkach / asystach /
  rzutach (0,03-0,07), coś w faulach i stratach (0,13 / 0,11, nachylenie 0,40 / 0,36),
  najwięcej w przechwytach i blokach (0,20 / 0,15, nachylenie 0,79 / 0,65).
- Cena tylko jako uwaga: log-loss ceny bez marży 0,6845 przy 0,7024 modelu.

**Pewność (line evidence) wobec surowego p** (`a3_conf_vs_p.txt`, wiersze stron):
pewność jest lepsza od p w punktach i sumach (np. pkt+zb -0,011 [-0,019; -0,003]), ale
**gubi informację** w przechwytach (+0,022 [+0,011; +0,033]), blokach
(+0,022 [+0,001; +0,043]) i stratach (+0,007 [+0,001; +0,014]) - potwierdza etap 0 (sekcja 9
README). Poza NBA przechwyty tak samo (+0,018 [+0,010; +0,026]). Pewność jako całość jest
ostrożna (kubełek 0,4-0,5 trafia +4,4 pp ponad deklarację) i nie dochodzi do 0,70: najwyższe
ograniczenie Wilsona w pliku dowodów linii to bloki UNDER 0,70-0,75 = 0,681 (104 / 137).

## 3. Próby (wybór na sezonie 2025-26, sprawdzenie na 2026-27)

Replay historii NBA maszynerią `fit_player_model` (team_from_side, bez any_team = jak na
żywo): 1 639 meczów, 601 616 wierszy zawodnik-mecz-rodzina; trening = NBA 2025-26
(1 248 meczów), test = NBA 2026-27 (319 meczów) + rozliczone linie Superbetu (60 530 linii,
318 meczów). Replay zgadza się z żywym `model_p` (średnio |różnica| 0,0017, korelacja 0,998).
Warianty z siatki ustalonej przed testem.

| próba | historia 2026-27, log-score rozkładu | linie Superbetu, log-loss | wynik |
|---|---|---|---|
| tempo z wagą świeżości, półokres 20 meczów (`r20`) | -2,07e-3 [-2,79; -1,26] | -2,16e-3 [-2,84; -1,47] | lepiej |
| półokres 10 | -1,90e-3 [-3,38; -0,55] | -2,6e-3 [-3,8; -1,4] | lepiej, szerzej (przechwyty, straty gorzej na treningu) |
| minuty: półokres 3 mecze zamiast 5 | -4,60e-3 [-6,17; -2,86] | -0,2e-3 [-0,9; +0,4] | tylko historia |
| minuty: półokres 10 | +7,70e-3 [+6,04; +9,31] | +1,2e-3 [+0,5; +1,9] | gorzej |
| tylko bieżący sezon w próbce | +1,95e-3 [-1,38; +5,36] | +0,5e-3 [-1,9; +3,0] | nic |
| mecz dzień po meczu (mnożnik średniej z 2025-26) | -0,11e-3 [-0,73; +0,48] | -0,54e-3 [-1,03; -0,07] | słabo lepiej |
| **r20 + minuty 3 + dzień po meczu** | **-7,03e-3 [-8,69; -5,07]** | **-3,02e-3 [-4,10; -1,94]** | **przechodzi bramkę** |
| NBA-owy wyraz kalibracji a + b logit p (rodzina x strona, 2025-26) | mieszany | punkty -4,0e-3, ale trójki +6,0, za 3 oddane +18,7, zbiórki +2,2, faule +1,9 (przedziały bez zera) | odpada |
| krzywa historii dla kluczy zawodników (fit_curves, efektywne n, monotoniczna) | - | pewność +5,4e-3 [+3,8; +7,1] gorsza od dzisiejszej; nogi >= 0,70 trafiają 0,608 przy 0,756 | odpada; przechwyty -3,6e-3 [-9,2; +1,4], bloki -4,9e-3 [-19,6; +12,2] - nieistotne |

- **Dzień po meczu** (zespół grał < 36 h wcześniej): zawodnicy, którzy grają, robią więcej,
  niż przewiduje model - punkty +5,6% [+3,8; +7,7] na treningu; na liniach Superbetu
  OVER trafia o +5,05 pp [+2,7; +7,5] częściej niż p_over (wypoczęci +0,8 pp [-0,1; +1,8]).
  Wyjaśnienie (podejrzenie): w drugim meczu odpoczywają gwiazdy, reszta gra dłużej.
  Mnożniki na rodzinę 1,05-1,06 (bloki 0,967, faule 1,005), `b2b_factors.json` klucz `2|f`.
- **Minuty:** model rzutuje minuty jako średnią ważoną własnych minut (półokres 5 meczów)
  z rozrzutem; nie zna składu wyjściowego, kontuzji kolegów ani raportu kontuzji. Półokres 3
  obniża błąd minut na teście 4,91 -> 4,82 min (-0,098 [-0,125; -0,070]).

### Kandydat w szczegółach (`e2_full.txt`, `e_analyze.txt`)

- Linie Superbetu: każda z 19 rodzin <= 0 (12 z przedziałem bez zera, straty na granicy), żadna gorsza;
  obie połowy dat lepsze (-3,33e-3 / -2,77e-3). AUC 0,5413 -> 0,5456.
- Historia 2026-27: log-score lepszy w 18 rodzinach, bloki bez zmian (+0,36e-3 [-1,28; +2,11]);
  MAE średniej lepsze lub bez zmian w każdej rodzinie (punkty -0,033 [-0,049; -0,018]).
- Kalibracja p >= 0,70 na liniach Superbetu: odchylenie -0,178 -> -0,170 (o 0,8 pp lepiej);
  w rodzinach mieszane przy małym n (asysty 0,571 -> 0,528 przy n 163 -> 123).
- **Nie odblokowuje druku:** pewność graczy NBA idzie z własnych linii klucza (Wilson
  w kubełku p, brak krzywej), a najwyższe ograniczenie to 0,681. To poprawa jakości prognozy,
  nie nowe nogi. p na liniach Superbetu dalej zbyt pewne o ~17 pp przy >= 0,70.

## 4. Jak wszedłby na żywo

- Zmiana kodu w `bet.sofa.player_model` (wspólne dla hokeja i koszykówki): (a) wagi tempa
  0,5^(i/20) po meczach zawodnika, znormalizowane do n, prior bez zmian; (b) półokres minut 3
  tylko dla NBA (`hl_minutes` 5 jest wspólne z hokejem - hokeja nie mierzono); (c) mnożnik
  średniej rodziny, gdy drużyna zawodnika grała < 1,5 dnia przed meczem (ostatni mecz z listy
  drużyny, którą `load_appearances` już czyta). Zakres: tylko NBA (uniqueTournament 132);
  inne ligi niezmierzone.
- Stałe w datowanym pliku `config/sofa_player_model.next.<data>.json` (`params_path_for`)
  i przełącznik w `bet.sofa.epochs` od 00:00Z następnego dnia; prognozy z markerem.
  Bez refitu krzywych (klucze zawodników nie mają krzywej; `fit_sport_confidence.py` nie
  dotyczy); dowody linii odświeżają się rano jak zawsze. `fit_player_model.py` nie zna tych
  wyrazów - przyszły refit by je zgubił.
- Dziś: prognozy pregame dnia 12-04 są już zapisane rano; wieczorny rebuild ich nie przelicza.
  Wpływ na druk dziś = zero (patrz wyżej). Pętla shadow uruchamia kroki świeżym kodem, więc
  przełącznik od 12-05 00:00Z złapie prognozy 12-05.

## Czego nie sprawdzono

- Skład wyjściowy / raport kontuzji / nieobecni koledzy (najpewniej główna luka wobec linii).
- Dociąganie historii przeniesionym zawodnikom (NO_MODEL_P 8 152 wiersze), `NOT_IN_HISTORY`
  poza NBA, ligi poza NBA (Euroliga, ACB, GBL, EuroCup), wpływ na hokej.
- Drobniejsza siatka półokresów (sprawdzone tylko 10 / 20 i 3 / 5 / 10).
- Żadnej implementacji ani testu e2e; liczby z replayu w procesie.
- Kontrola „z czapką ceny” krzywej historii użyła dowodów linii sprzed 11-24 (git 6b157114),
  tylko dni >= 11-24.

## Pliki

`data/stat_2026-12-04/nba_players/`: `extract_lines.py`, `extract_conf.py` (zrzut linii
i pewności), `a_lines.py` (sekcja 2), `a2_line_mae.py`, `a3_conf_vs_p.py`, `replay.py`
(replay 2025-26 + 2026-27, 6 wariantów), `b_analyze.py`, `c_curve.py` (krzywa historii,
NBA-owa kalibracja), `d_checks.py` (wybór na treningu, kalibracja, dzień po meczu),
`replay2.py` + `e_analyze.py` + `e2_full.py` (kandydat), `*.txt` wyniki,
`b2b_factors.json`, `nba_cal_ab.json`, `curves_nba_2025-26.json`.
