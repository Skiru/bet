# Modele sportów mierzonych i tenisa - gdzie estymator myli się najbardziej (2026-12-04)

Workstream `sports_models` przebiegu "statystyka najpierw" 2026-12-04. Pomiar tylko do odczytu
(`data/sofa.db` w trybie `ro`, bez etapów pipeline'u, bez refitu, bez sieci). Skrypty i surowe
wyniki: `data/stat_2026-12-04/sports_models/` (hokej / koszykówka / siatkówka), `.../tennis/`, `.../cs2/`.

Metryka (zasada operatora 2026-12-04): jakość prognozy wobec wyniku, walk-forward na historii
(model budowany ściśle przed meczem, przebudowa co 30 dni, książka aktualizowana mecz po meczu, bez
przecieku), log loss, kalibracja przy p >= 0.70, bias / MAE wartości oczekiwanej, bootstrap po meczu
(95%). Cena nie wchodzi nigdzie. Bramka "lepiej": log loss lepszy z CI bez zera, kalibracja >= 0.70 nie
gorsza o > 1 pp, żadna rodzina gorsza poza swoim CI.

Linie na historii: środek modelu +- z x SD modelu (z = -1.5..+1.5), więc pomiar mierzy rozkład, nie
wybór linii. Porównania wariantów - na liniach wariantu bazowego, w parach po meczu.

## 1. Region drukowany na żywo (wiersze 10-31..12-03)

Wiersze `conf_info/rows.pkl` (nogi + odmowy z `08_confidence_sports` / `08_refusals_sports`,
połączone z `settled.json`; `live_calib.py`, `live_calib.txt`). Zrealizowane - deklarowane, pp [95%]:

| sport / klasa | surowe p >= 0.70 | pewność >= 0.70 |
|---|---|---|
| koszykówka NBA | -9.9 [-13.0, -6.7] (9 234 / 241 meczów) | **-8.0 [-14.8, -0.7]** (292 / 130) |
| koszykówka pozostałe | -8.1 [-10.6, -5.8] (7 376 / 1 206) | +7.7 [+4.5, +10.9] (926 / 600) |
| hokej | -1.5 [-2.2, -0.8] | +2.7 [+1.9, +3.4] (15 650 / 2 108) |
| siatkówka M / K | -0.3 / -0.9 (CI z zerem) | +2.3 [+0.4, +4.0] / +2.1 [-0.0, +4.3] |

- **Siatkówka: luka -16 pp z (e) już nie istnieje** (od modelu wymian / P13 / VB_SET1_MATCH);
  pewność jest raczej zachowawcza. `winner` +4.8 / +4.7 pp poniżej realizacji, `team_wins_set` M +5.4:
  tracona informacja to dolna granica 95% kubełka krzywej, nie estymator (surowe p `winner` +2.7 / +1.7,
  CI z zerem) - zgodne z `sports_data` (winner / set_winner). To pytanie reguły krzywej (lo95), nie modelu.
- **Koszykówka: luka zmieniła kształt.** Krzywa wspólna dla lig: NBA przeszacowana -8.0 pp, pozostałe
  niedoszacowane +7.7 pp (`winner` +11.7). Surowe p przeszacowuje wszędzie, najmocniej `team_total`
  (NBA -20.7, inne -13.9) i połowy / kwarty.
- Hokej skalibrowany (pewność lekko zachowawcza). Żadna rodzina hokeja / siatkówki przy pewności >= 0.70
  nie przeszacowuje poza CI.

## 2. Koszykówka - środek czy rozrzut? (historia walk-forward 2025-11-01..2026-12-04)

7 586 meczów (1 567 NBA, comp 132), 600 symulacji, dzisiejsze flagi (league-rate rule, season restart,
freshness). `wf_dist.py`, `ana_dist.py` -> `ana_bb_base.txt`.

- **Na historii rozkład jest prawie dobry.** Bias środka ~0 (poza NBA kwartami), SD reszt / SD modelu:
  pozostałe ligi 0.93-1.02 (lekko za szeroko w sumach), **NBA 1.05-1.16 (za wąsko)**; pokrycie 80%
  NBA 0.73-0.78. Surowe p >= 0.70 na historii: NBA -1.4..-3.9 pp, pozostałe +0.2..+2.2.
- **NBA - błąd środka kwart:** model dzieli wynik NBA wspólnymi udziałami kwart wszystkich lig
  (0.2551 / 0.2495 / 0.2484 / 0.2471), NBA gra 0.2525 / 0.2500 / 0.2557 / 0.2418: Q3 +1.31, Q4 -1.63 pkt
  biasu, stabilnie (dev +1.30 / -1.67, test +1.35 / -1.50).
- **Wniosek dla pytania koordynatora (slope 0.36 `team_total`):** to nie kształt rozkładu. Na historii
  `team_total` jest skalibrowany (NBA -1.9 / -0.8 pp, inne +0.4 / +0.9); na liniach Superbetu -14..-21 pp.
  Różnica to selekcja: p >= 0.70 na linii rynku powstaje, gdy nasz środek odbiega od środka rynku, a rynek
  wie więcej (składy, odpoczynek). Mnożnik SD tego nie naprawi (dla lig spoza NBA każde k > 1 pogarsza
  log loss: k 1.1 +2.9e-3 [+2.4, +3.4]). Tenis `games_total` (fork): to środek - model punktowy zawyża
  liczbę gemów o +0.67 [+0.44, +0.90], cały błąd w ITF (M +0.84, K +1.10), Challenger / Tour ~0.

### Warianty (log loss na linię, wariant - baza, e-3 [95%]; `cmp_bb_*.txt`)

| wariant | wynik | werdykt |
|---|---|---|
| **NBA: własne udziały kwart (365 d) + szum x1.1** (`bb_nbak`) | NBA wszystkie rodziny -2.34 [-3.16, -1.52] (1 567 meczów); test >= 06-01 (k wybrane na dev) -2.27 [-3.84, -0.41] (326); Q4 suma -11.9 [-16.5, -7.3], Q3 -7.6, marże kwart -2.1..-4.0; surowe p >= 0.70 z -1.6..-3.9 do -1.2..+0.2 pp; żadna rodzina gorsza poza CI (pełna marża +1.86 [-0.06, +3.64], skalibrowanie +0.3 -> +2.3 pp, w stronę zachowawczą) | **zalicza bramkę** |
| NBA: same udziały | Q4 -9.8 [-14.5, -5.0]; test: Q1 +4.25 [+0.93, +7.78], H1 +3.07 worse | nie (test) |
| NBA: własne momenty szumu (90 d) | za szeroko, NBA marża +8.9, sumy +4..+7 | nie |
| pozostałe ligi: alpha 0.08, NBA 0.06 (`bb_a08n06`) | inne: winner -5.2 [-7.1, -3.2], marża -4.9 [-6.3, -3.6], team -2.1 / -1.4, marże kwart -1.1..-2.3; NBA Q1 / Q4 marża +1.4 [+0.2, +2.6/+2.8] | blisko; nie (NBA) |
| alpha 0.08 dla wszystkich | inne lepsze, NBA suma +4.2 [+2.1, +6.3], team +3.8 | nie |
| A8 `bb_resid_one_step` | mieszane, inne suma / marża / team_t2 gorsze | nie |
| BB_PACE (box scores 80%, od 2025-05) | inne: winner +17.7 [+13.4, +22.3], marża +24.6, team +11..+13 | nie (gorzej) |
| BB_PACE_LEVEL | sumy NBA +47, inne +14.5 | nie (gorzej) |
| łącznie: alpha per klasa + NBA kształt (`bb_all3`) | 14 rodzin lepszych poza CI; NBA pełna marża +2.16 [+0.33, +3.88] | nie (jedna rodzina) |

Nowe w stosunku do (d): `alpha` koszykówki "w przeciwnych kierunkach w różnych oknach" (10-03) to
NBA kontra reszta - na 13 miesiącach walk-forward reszta chce 0.08, NBA 0.06. Wariant wymaga stopnia
oceny per rozgrywki (dziś `RatingBook.alpha_override` jest per metryka) - do pre-rejestracji z NBA 0.06
lub z wyłączeniem NBA ze zmiany, nie dziś.

**Przez zainstalowaną krzywą (bez refitu, `curve_read.txt`):** NBA `winner` przy pewności >= 0.70
-4.6 [-9.2, +0.1] -> +0.7 [-3.8, +5.2] (`bb_nbak`); `quarter_handicap` +7.3 -> +9.3 (bardziej
zachowawczo); sumy NBA nie dochodzą do 0.70 przez krzywą ani przed, ani po. Kandydat tylko obniża
pewności NBA tam, gdzie dziś przeszacowuje - krzywa może zostać.

## 3. Hokej (9 569 meczów)

Rozkład dobry: bias -0.11..+0.01, SD reszt / SD modelu 0.95-1.05, pokrycie 80% 0.78-0.82
(`ana_hk_base.txt`). Krzywa przy >= 0.70 +0.5..+2.6 pp (zachowawczo). `alpha` (`cmp_hk_alpha*.txt`):
0.01 gorsze wszędzie (winner +9.1 [+7.1, +11.2]); 0.04: winner -3.2 [-5.5, -0.8], marża -3.1, ale suma
+3.7 [+2.7, +4.6], tercje +1.2..+1.4 gorsze - siła chce szybciej, poziom goli wolniej. Nowe dane
powtarzają obraz z 10-03; zmiana jednego `alpha` nie przechodzi. Trop: osobny krok dla siły i dla
poziomu (wymaga kodu i pre-rejestracji). Hokej: bez przełącznika.

## 4. Siatkówka (9 568 meczów)

`sets_total`, `set_margin` skalibrowane; `points_margin` za szeroko (SD 0.92 x, pokrycie 50% 0.571) -
trop, nic nie drukuje; `points_total` bias +1.56 pkt. `alpha` 0.10: sety +1.6..+1.8 gorzej; 0.20: winner
+4.6 [+2.5, +6.7], points_margin +8.1 - 0.14 zostaje. Siatkówka: bez przełącznika.

## 5. CS2 (fork, `.../cs2/`)

- Region drukowany skalibrowany: 503 nogi / 88 serii, +1.8 [-4.1, +7.7]; surowe p -0.9. Słabe miejsca cienkie:
  decydująca mapa Bo3 (surowe >= 0.70 -7.0 [-14.6, +0.1], 92 serie), `rounds_handicap` serii -25 pp
  (47 linii, nie drukuje).
- K wspólne (24): 12 / 16 gorsze, 32 / 40 płaskie. **K drużyny 48 przy K graczy 24:** mapa -0.37e-3
  [-0.68, -0.05], mecz -0.70e-3 [-1.29, -0.08] (5 723 serie 06-01..12-04); kalibracja >= 0.70 +-0.4 pp;
  przez zainstalowaną krzywą +3.7 -> +3.7 pp. Ryzyko: wybrane z 10-ramiennego skanu, wczesne okno
  (06-01..10-27) bez CI bez zera - zysk z 10-27..12-04. Do włączenia: nowa stała K drużyny za epokowym
  przełącznikiem od 00:00Z; zgodności `build_ratings` z replayem fork nie sprawdził.
- R4 `CS2_DECIDER_MAP_POSTERIOR`: surowe p lepsze na nowych danych (mapa -1.32e-3 [-2.53, -0.26]), ale
  przez krzywą `map_team_rounds` >= 0.70 -10.5 -> -11.5 pp (42 linie) - zostaje wyłączone.
  `CS2_MAP_IDENTITY`: +~4 800 map od 10-13 (+19%), nie mierzone ponownie.

## 6. Tenis (fork, `.../tennis/`)

- Region drukowany skalibrowany: 13 882 nogi / 2 975 meczów, +0.2 [-0.7, +1.1]; pasmo 0.60-0.70 +0.0
  [-3.9, +4.0]; żadna rodzina x płeć poza CI (UTR K +6.7, zachowawczo). Surowe p -1.8 [-2.7, -0.9] -
  krzywa koryguje; surowe p na wierszach SHEET >= 0.70 przeszacowuje (`games_won_for` -4.1, `handicap_games`
  -11.0, asy -13..-18).
- K ratingu (250/(n+5)^0.4, nigdy nie skanowane; to nie "half-life 180 d" z (d)): x1.25 -8.2e-4
  [-9.9, -6.4] łącznie, ale TOUR M +15.0 [+8.7, +21.6] gorzej; tylko ITF x1.25 -9.8e-4, TOUR K +13.2 gorzej
  - nie przechodzi. Trop: ITF za wolne, TOUR za szybkie (K wg profilu poziomu gracza).
- Dryf modelu punktowego (1e-4 / dzień) w optimum. Bias gemów ITF (wyżej) - najczystszy trop tenisa.
- Asy (`TENNIS_ACES_OPPONENT`): 8 330 linii / 363 mecze od 10-17 (6x więcej niż 1 364 / 64) - ponowny
  pomiar możliwy, nie zrobiony.

## 7. Werdykty

| sport | dziś | najlepsze dwa tropy |
|---|---|---|
| koszykówka | **kandydat: NBA własne udziały kwart + szum x1.1** (zalicza bramkę) | alpha per klasa (inne 0.08); NBA kwarty: ujemna korelacja marż kwart (pełna marża skalibrowana, kwarty za wąsko) |
| CS2 | kandydat warunkowy: K drużyny 48 (ryzyko wyboru po skanie) | decydująca mapa Bo3; R4 po refitcie CS2 |
| hokej | nic | osobny krok siły i poziomu |
| siatkówka | nic (luka 16 pp zniknęła) | lo95 krzywej `winner` / `team_wins_set` traci ~5 pp; `points_margin` za szeroko |
| tenis | nic | bias gemów ITF w modelu punktowym; K wg poziomu |

**Jak NBA idzie na żywo:** w `score_model.build_model` dla koszykówki drugi zestaw udziałów kwart z meczów
NBA (comp 132) z 365 dni przed cięciem i `noise_mult` x1.1 dla meczów NBA (na wierzchu freshness), za
nowym przełącznikiem `epochs` (np. `BB_NBA_SHAPE_FROM_UTC`), od 00:00Z dnia następnego albo wcześniej
tylko decyzją operatora. Krzywa bez refitu (zmierzone wyżej: tylko obniża pewność NBA). SPORT_CONFIDENCE
pętli SHADOW i `rebuild_day.py` czytają `build_model` przez świeży proces etapu, więc wezmą zmianę przy
najbliższym etapie po włączeniu przełącznika (nie sprawdzone end-to-end). Offsety line evidence NBA
dopasowane na starym p - one tylko obniżają. Test w `tests/sofa/`.

**Ryzyka:** k 1.1 wybrane na dev (< 2026-06-01) z siatki 8 wartości; okno testowe NBA to 326 meczów
(finały 2026 + start sezonu 2026-27); w sezonie 2026-27 Q1 NBA wypada niżej niż model (-1.13 pkt) i
udziały tego nie poprawiają. Na żywo NBA przeszacowanie -8 pp to głównie selekcja wobec linii rynku -
kandydat naprawia część rozkładu, nie lukę informacyjną.

## 8. Czego nie sprawdzono

- Wierszy SHEET / `settled_shadow_rows` z kandydatem NBA na liniach Superbetu (tylko historia + odczyt
  przez krzywą na historii); rodzin `double_chance` / `result_1x2` / `quarter_1x2` NBA, które dziś
  drukują z -8 pp.
- Refitu którejkolwiek krzywej; wpływu na line evidence; e2e w pętli.
- Ponownego pomiaru asów tenisa, `CS2_MAP_IDENTITY`, `HK_SHOTS` (strzały tylko w 6 ligach, 466 / 2 880
  wycenianych meczów - `sports_data`).
- BB_PACE na dłuższej historii box score: wariant jest gorszy w ligach z >= 6 miesiącami box score,
  więc backfill 34 491 starszych meczów nie jest uzasadniony tym pomiarem.
