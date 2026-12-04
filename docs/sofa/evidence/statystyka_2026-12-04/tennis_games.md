# Tenis `games_total` / `games_won_for` - format decydującego seta w estymatorze SHEET (2026-12-04, pomiar read-only)

Workstream `tennis_games` przebiegu "statystyka najpierw" 2026-12-04. Skrypty i wyniki:
`data/stat_2026-12-04/tennis_games/` (lista na końcu). Nic, co czyta pipeline; żadnej zmiany kodu ani
konfiguracji.

## Werdykt

1. **Podejrzenie potwierdzone, ale to nie cały bias.** W próbie obecnego estymatora (20 ostatnich meczów
   obu graczy) decydujący super tie-break liczony jako 1 gem jest realny: w ITF M drabinka główna ~17%
   decydujących setów próby to super tie-breaki (0,94 na próbę), w kwalifikacjach ITF M 60%. Centrum SHEET
   dla drabinki ITF M jest za nisko o -0,82 [-0,94; -0,71], a dla kwalifikacji ITF M za wysoko o +1,08
   [+1,00; +1,15]. Około połowy biasu drabinki to format (próba i **prior** - statyczna średnia tieru
   `tennis:M:ITF:hard` 20,11 jest o 1,42 gema poniżej meczu drabinki, bo miesza kwalifikacje). Reszta
   (~-0,3) to ogólne zaniżenie widoczne też w CH (-0,35) i TOUR (-0,45), gdzie super tie-breaków nie ma -
   źródło niezmierzone.
2. **Kandydat przechodzi bramkę dnia - tylko w wersji "miękkiej".** Liczenie decydującego seta w formacie
   meczu docelowego, jako mieszanka z prawdopodobieństwem q = P(super tie-break) as of (reguła AM z
   `tennis_itf.md`), w próbie, priorze i sąsiadach ratingu (**A2Rs**): log score sumy gemów -0,0249
   [-0,0260; -0,0236] (47 699 meczów testu), żaden tier gorszy z przedziałem nad zerem; `games_won_for`
   (sąsiedzi ratingu, **Rs**): -0,0316 [-0,0332; -0,0301]. Kalibracja nóg >= 0,60 przez zainstalowaną
   krzywą i dzisiejsze line evidence: trafione - pewność `games_total` +2,25 pp -> +2,53 pp,
   `games_won_for` +2,83 -> +2,82 pp (nie gorzej o > 1 pp).
3. **Twarda flaga A0 nie przechodzi dla `games_won_for`**: ITF K +0,063 [+0,047; +0,081] (dev +0,040) - A0
   trafia format trzysetówek ITF K w 92%, a przy pomyłce pmf samego ratingu daje wynikowi ~0.
4. **Na liniach Superbetu zysk jest ~zerowy**: `games_total` log loss -0,0004 [-0,0018; +0,0010] (18 800
   linii, 2 468 meczów), `games_won_for` -0,0011 [-0,0022; -0,0000]. Duża część zysku na historii to mecze
   kwalifikacji, których Superbet prawie nie wystawia (170 z 2 468 meczów z liniami, 1 z celem super
   tie-break), a pozycja linii Superbetu niesie informację, której nasz rozkład nie ma (niżej).

Wdrożenie zmienia to, co się drukuje -> przełącznik od następnego dnia 00:00Z, decyzja operatora; szkic na
końcu. Refit krzywych nie jest wymagany przez bramkę (sprawdzone przez zainstalowane krzywe), ale kolejny
refit musi odtwarzać regułę.

## Co wycenia SHEET (ścieżka kodu, epoka stats_only)

- Próba (`samples.py` admit): po 10 najnowszych meczów każdego gracza - ukończone (bez krecza / walkowera /
  pokazówki), best of 3, `settle.surfaces_comparable` na surowym `groundType` (Hardcourt indoor !=
  outdoor), najwyżej 200 wpisów wstecz. Wiersz sumy: `deduplicate_observations([side_a, side_b, h2h])`,
  n <= 20; wartość = gemy z wyniku setów, super tie-break = 1 gem (`metrics.py`, gałąź `gamesWon`).
- Centrum: `n/(n+K) * średnia + K/(n+K) * prior`, K = `K_CENTRE.by_sport.tennis` = 8, prior =
  `config/sofa_tennis_tier_baselines.json` (`tennis:<płeć>:<ITF|CH|TOUR>:<nawierzchnia>`, statyczny, fit
  2026-10-03). Rozrzut `max(var, średnia) * (1 + 1/n)`, rozkład NB (`engine.sheet_count_p_raw`).
- `p_central` = 0,5 * p sąsiadów ratingu (`tennis_rating`, 600 sąsiadów, tabela scoped tier x płeć) + 0,5 *
  p NB (`W_GAMES_TOTAL_RATING`); bez ratingu - samo NB. Log score liczony na tej mieszance (pmf).
- `games_won_for`: `p_central` = sam rating (`RATING_PRICED_MARKETS`); próba tylko bez ratingu (136 z 2 380
  wierszy 12-03, pominięte). `sets_total`: sąsiedzi ratingu; super tie-break liczy się jako set, więc
  format decydującego seta nie zmienia liczby setów - nie mierzone.
- Tiery jak w notatce `tennis_itf.md`: ITF M / ITF K (kategoria "ITF ..."), UTR, CH (Challenger / WTA 125),
  TOUR, JUN (Juniors); kwalifikacje = `roundInfo.name == "Qualifications"` lub "qualif" w nazwie turnieju.

## Zgodność odtworzenia z live

Walk-forward as of początek dnia UTC meczu (rating `AsOfRating` z konfiguracją live, próba z historii
listingów, `meta.pkl` z `sofa_listed_event`). Cele: ukończone bo3 z znanym `groundType`, dev 2026-01-01..05-31
i test 2026-06-01..12-04; ocenione 77 359 (oba gracze z próbą >= 5): test 47 699, dev 29 660.

| porównanie | n | zgodność |
|---|---|---|
| `05_sheet` 11-20..12-03, `games_total` (pierwszy wiersz meczu) | 1 016 meczów | n próby równe 91,0%; średnia próby +-0,05: 87,5%; centrum +-0,10: 90,2% (średnia różnica +0,003) |
| ten sam arkusz, `p_central` na linii | 7 796 wierszy | +-0,02: 96,2%; +-0,05: 99,8% |
| `sofa_settled_row` 11-05..12-03, `games_total` | 18 800 | +-0,02: 95,0%; +-0,05: 99,9%; mediana 0,0050 |
| to samo, `games_won_for` (rating) | 31 916 | +-0,02: 80,8%; +-0,05: 99,1%; mediana 0,0083 |

Rozjazdy: zegar SAMPLES (rano) vs początek dnia, mecz zapisany pod dwoma id (nie deduplikowany tu), stan
cache w dniu budowy.

## 1. Super tie-breaki w próbie a format meczu docelowego (test, centrum SHEET - wynik)

Format celu wg A0 (as of). A0 trafia format trzysetówek: ITF M 99,2%, ITF K 92,2%, UTR / CH / TOUR 100%.

| tier | cel | runda | n | MTB / pełne decydujące w próbie | centrum - wynik [95%] | średnia próby - wynik | prior - wynik | po A2s |
|---|---|---|---|---|---|---|---|---|
| ITF M | pełny | drabinka | 9 885 | 0,94 / 4,71 | -0,82 [-0,93; -0,71] | -0,57 | -1,42 | -0,37 |
| ITF M | STB | kwal. | 6 260 | 2,75 / 1,87 | +1,08 [+1,00; +1,15] | +0,77 | +1,77 | +0,13 |
| ITF K | pełny | drabinka | 9 126 | 0,62 / 4,77 | -0,58 [-0,70; -0,48] | -0,41 | -1,00 | -0,29 |
| ITF K | pełny | kwal. (W50+) | 323 | 0,34 / 5,26 | -0,45 [-1,01; +0,16] | -0,22 | -1,00 | -0,79 |
| ITF K | STB | kwal. | 4 468 | 1,70 / 2,77 | +0,81 [+0,70; +0,92] | +0,59 | +1,29 | -0,14 |
| UTR | pełny | drabinka | 6 529 | 0,65 / 4,45 | -0,50 [-0,63; -0,37] | -0,40 | -0,74 | -0,16 |
| CH | pełny | drabinka | 5 385 | 0,04 / 6,75 | -0,35 [-0,49; -0,20] | -0,28 | -0,52 | -0,34 |
| TOUR | pełny | drabinka | 2 201 | 0,00 / 7,06 | -0,45 [-0,67; -0,20] | -0,28 | -0,88 | -0,45 |

Według udziału super tie-breaków w próbie (STB / wszystkie decydujące), ITF M drabinka: udział 0 -0,86
(n 5 069), (0; 0,5] -0,59 (3 977), > 0,5 -1,65 [-2,08; -1,27] (812); po A2s -0,70 / +0,06 / -0,40. Bias nie
jest monotoniczny w udziale: grupa bez żadnego super tie-breaku też jest -0,86 (tu działa tylko prior i
ogólne zaniżenie). Prior: populacja `tennis:M:ITF:hard` (przed 10-03) ma 7,1% meczów rozstrzygniętych super
tie-breakiem i 18,5% pełnym trzecim setem (K hard 5,1% / 20,0%).

## 2. Kandydaci (wybór na dev, ocena na teście; log score sumy gemów kandydat - live, ujemny = lepiej)

- **A1** próba: decydujący seta przeliczony na format celu (A0, twardo); STB -> pełny = podstawa + E[gemy
  pełnego seta | tier, płeć] as of; pełny -> STB = podstawa + 1. **A2** = A1 + prior przeliczony udziałami
  formatów własnej populacji prioru. **B** próba tylko z meczów formatu celu (format meczu próby: własny
  przy trzech setach, inaczej A0), poniżej 5 na stronę - próba live. **BF** = B uzupełnione do 10
  przeliczonymi meczami drugiego formatu. **C** (prostsze) przesunięcie centrum o stałą (tier x format
  celu) z dev. **R** sąsiedzi ratingu przeliczeni na format celu (MTB sąsiada -> rozkład wyników pełnego
  seta as of; pełny -> 1-0). **A2R** = A2 + R. Wersje **s** (A2s, Rs, A2Rs): zamiast twardej flagi mieszanka
  z q = (STB klucza + 2 q_puli) / (n klucza + 2), klucz (turniej, kwalifikacje), pula (tier, płeć,
  kwalifikacje) - reguła AM z `tennis_itf.md`, bez strojenia.

| kandydat | dev, razem | test, razem (n 47 699) | ITF M (16 171) | ITF K (13 917) | UTR (6 529) | CH (7 786) | TOUR (3 193) |
|---|---|---|---|---|---|---|---|
| A1 | -0,0065 | -0,0074 [-0,0081; -0,0068] | -0,0142 | -0,0080 | -0,0027 | +0,0005 [-0,0001; +0,0010] | +0,0000 |
| A2 | -0,0076 | -0,0086 [-0,0094; -0,0078] | -0,0166 | -0,0084 | -0,0042 | +0,0005 [-0,0001; +0,0010] | -0,0000 |
| B | -0,0080 (TOUR +0,0005 [+0,0002; +0,0008]) | -0,0093 [-0,0102; -0,0084] | -0,0179 | -0,0101 | -0,0024 | +0,0003 | +0,0001 |
| BF | -0,0082 (TOUR +0,0004 [+0,0001; +0,0007]) | -0,0095 [-0,0105; -0,0086] | -0,0183 | -0,0103 | -0,0028 | +0,0004 | +0,0000 |
| C | -0,0039 | -0,0036 [-0,0041; -0,0030] | -0,0062 | -0,0026 | -0,0024 | -0,0014 | -0,0013 |
| R | -0,0137 | -0,0188 [-0,0197; -0,0179] | -0,0393 | -0,0162 | -0,0050 | 0 | 0 |
| A2R | -0,0175 | -0,0217 [-0,0235; -0,0199] | -0,0531 | -0,0093 | -0,0076 | +0,0005 | -0,0000 |
| A2s | -0,0076 | -0,0088 [-0,0095; -0,0080] | -0,0163 | -0,0093 | -0,0045 | +0,0005 [-0,0001; +0,0010] | -0,0000 |
| Rs | -0,0133 | -0,0187 [-0,0194; -0,0179] | -0,0380 | -0,0174 | -0,0049 | 0 | 0 |
| **A2Rs** | **-0,0192 [-0,0205; -0,0180]** | **-0,0249 [-0,0260; -0,0236]** | -0,0519 [-0,0542; -0,0497] | -0,0215 [-0,0244; -0,0185] | -0,0079 [-0,0110; -0,0051] | +0,0005 [-0,0001; +0,0010] | -0,0000 [-0,0001; +0,0001] |

A2Rs w komórkach testu (tier x cel x runda): ITF M drabinka -0,0096 [-0,0119; -0,0070], ITF M kwal.
-0,1187, ITF K drabinka -0,0050 [-0,0066; -0,0034], ITF K kwal. STB -0,0566, ITF K kwal. pełne -0,0009
[-0,0128; +0,0128], UTR -0,0079, CH drabinka -0,0001, **CH kwal. +0,0018 [+0,0008; +0,0028]** (komórka,
nie tier; gracze z ITF w próbie kwalifikantów CH). Średnia mieszanki - wynik, ITF M drabinka -0,76 -> -0,35,
ITF M kwal. +1,69 -> +0,35, ITF K kwal. STB +1,17 -> -0,03, UTR -0,36 -> -0,03; CH / TOUR bez zmian.
MAE centrum (A2s - live): razem -0,017 [-0,023; -0,012], ITF M -0,048, ITF K -0,037, **UTR +0,056
[+0,044; +0,067]** (bias -0,50 -> -0,16, rozkład dwumodalny), CH +0,013 [+0,010; +0,016], TOUR +0,001.

`games_won_for` (sam rating; log score gemów gracza, na gracza, test 44 889 meczów):

| kandydat | razem | ITF M | ITF K | UTR | CH | TOUR |
|---|---|---|---|---|---|---|
| R (twardo) | -0,0049 [-0,0097; -0,0004] | -0,0667 | **+0,0628 [+0,0470; +0,0806]** | -0,0071 | 0 | 0 |
| **Rs** | **-0,0316 [-0,0332; -0,0301]** | -0,0660 [-0,0689; -0,0629] | -0,0292 [-0,0329; -0,0258] | -0,0075 [-0,0103; -0,0049] | +0,0000 | +0,0000 [-0,0001; +0,0001] |

Dev: R ITF K +0,0401 [+0,0240; +0,0568], Rs razem -0,0218 [-0,0235; -0,0201]. Przyczyna porażki R: 303
trzysetówki kwalifikacji ITF K, w których A0 przewidział super tie-break, a grano pełny set - +5,1 log score
na gracza (pmf sąsiadów nie ma takiego wyniku). W `games_total` połowa NB osłania mieszankę, stąd tam
twarde A2R jeszcze przechodzi. Wersje miękkie dodane po tym wyniku; widać go już na dev, reguła q
przeniesiona bez zmian z `tennis_itf.md`.

## 3. Linie Superbetu (`sofa_settled_row`, wycenione przed meczem, 2026-11-05..12-03)

| rynek, p | wiersze / mecze | log loss | różnica vs live [95% po meczach] | Brier vs live |
|---|---|---|---|---|
| `games_total` live (odtworzony) | 18 800 / 2 468 | 0,6819 | | |
| A2s | | 0,6820 | +0,0001 [-0,0008; +0,0010] | +0,0001 [-0,0004; +0,0005] |
| Rs | | 0,6810 | -0,0009 [-0,0015; -0,0002] | -0,0004 [-0,0007; -0,0001] |
| A2Rs | | 0,6815 | -0,0004 [-0,0018; +0,0010] | -0,0002 [-0,0009; +0,0004] |
| `games_won_for` live | 31 916 / 2 424 | 0,6278 | | |
| Rs | | 0,6267 | -0,0011 [-0,0022; -0,0000] | -0,0005 [-0,0009; -0,0001] |

Nogi z pewnością >= 0,60 (zainstalowana krzywa `sofa_confidence_calibration.next.2026-11-09.json` +
dzisiejsze `sofa_superbet_line_evidence.json`, odczyt jak `run_confidence`: `Calibration.realised` ->
`LineEvidence.read`; bez bramek ceny / x / overround):

| rynek, p | nogi | średnia pewność | trafione | trafione - pewność [95%] |
|---|---|---|---|---|
| `games_total` live | 1 474 | 0,6451 | 0,6676 | +0,0225 [-0,0022; +0,0464] |
| `games_total` A2Rs | 1 452 | 0,6455 | 0,6708 | +0,0253 [+0,0011; +0,0510] |
| `games_won_for` live | 8 396 | 0,7128 | 0,7411 | +0,0283 [+0,0184; +0,0382] |
| `games_won_for` Rs | 8 501 | 0,7120 | 0,7401 | +0,0282 [+0,0186; +0,0373] |

Dlaczego na liniach płasko: na meczach z liniami centrum ITF M jest -1,00 (A2 -0,53), mieszanka -0,84
(A2R -0,37), a log score sumy gemów tych meczów spada 3,0585 -> 3,0504. Ale p(OVER) jest zbyt strome
względem odległości linii od naszego centrum: ITF M, linia 1-3 gemy nad centrum p 0,364 vs trafione 0,473,
linia > 3 pod centrum p 0,656 vs 0,543 (CH, TOUR tak samo). Przesunięcie centrum poprawia jedną stronę i psuje
drugą; tam, gdzie Superbet stawia linię daleko od nas, Superbet ma rację częściej.

## Bramka dnia

| warunek | `games_total` A2Rs | `games_won_for` Rs |
|---|---|---|
| log score razem, przedział < 0 | -0,0249 [-0,0260; -0,0236] - tak | -0,0316 [-0,0332; -0,0301] - tak |
| żaden tier gorszy z przedziałem > 0 | tak (CH +0,0005 [-0,0001; +0,0010]) | tak |
| kalibracja >= 0,60 przez zainstalowaną krzywą nie gorsza o > 1 pp | tak (+2,25 -> +2,53 pp) | tak (+2,83 -> +2,82 pp) |

**Przechodzi.** Twarde A2R dla `games_total` też formalnie przechodzi (-0,0217), ale A2Rs jest lepsze i
bezpieczniejsze; twarde R dla `games_won_for` nie przechodzi.

## Odrzucone

- **B / BF** (próba zawężona do formatu celu): na dev TOUR gorszy z przedziałem nad zerem; na teście nie
  lepsze od A2.
- **Twarde A0 w ratingu dla `games_won_for`** (R): ITF K +0,063 [+0,047; +0,081].
- **C** (stała z dev na tier x format): czterokrotnie słabsze (-0,0036) i niesie też ogólne zaniżenie, nie
  format. **A2RC** (A2R + taka stała, -0,0237 na teście) - na liniach Superbetu +0,0003; ogólne zaniżenie
  to osobne pytanie, nie wdrażać razem z formatem.

## Czego nie sprawdzono

- E2E na kopii dnia (on / off) i pełne bramki CONFIDENCE (x >= 0,90, overround, ODDS_TOO_LOW, STALE_PRICE)
  - nogi >= 0,60 liczone tylko z krzywej i line evidence.
- Line evidence as of każdego dnia: użyty dzisiejszy plik, dopasowany na naszych rozliczonych wierszach z
  tych dni (in-sample dla estymatora live); krzywe nie refitowane z nową regułą.
- Look-ahead wspólny dla live i kandydatów: współczynniki ratingu (fit 10-08 do 10-01), statyczny prior
  (fit 10-03) i udziały formatów jego populacji (przed 10-03).
- Źródło ogólnego zaniżenia -0,3..-0,5 gema we wszystkich tierach (CH, TOUR bez super tie-breaków).
- `sets_total` (format-neutralny z konstrukcji), `handicap_games` / `most_games` (czytane z tych samych
  sąsiadów; marża seta decydującego +-1 przy super tie-breaku) - nie mierzone.
- q z pulą po poziomie nagrody (W15/W35 vs W50+) - nie próbowane; A0 / q w ITF K myli W50+ kwalifikacje.
- Mecze bez `groundType` (~1,7 tys. ukończonych bo3 w oknach) nie są celami (live: SURFACE_UNKNOWN); mecze pod dwoma id
  nie deduplikowane; próba as of początek dnia, nie zegar SAMPLES.
- Wiersze `games_won_for` bez ratingu (wyceniane z próby) pominięte; 3 435 wierszy bez dopasowania gracza po
  nazwie w `02_fixtures`.

## Pliki (`data/stat_2026-12-04/tennis_games/`)

`STATE.md` (stan pracy), `meta.py` -> `meta.pkl`, `live_rows.py` -> `live.pkl`, `wf.py` -> `wf.pkl`
(walk-forward), `common.py`, `ana.py` -> `scores.pkl` / `line_pmfs.pkl`, `rep.py` -> `rep.md`,
`rep2.py` -> `rep2.md`, `lines.py` -> `lines.md`, `gwf.py` -> `gwf.md`, `gwf_diag.py`, `qsoft.py` ->
`qsoft.pkl`, `soft.py` -> `soft.md`, `decomp.py` -> `decomp.md`, `mae.md`, `lines_diag.py`,
`lines_diag2.py`, `lines_rows.py`. Historia: `data/stat_2026-12-04/sports_models/tennis/history.pkl`.

## Implementation sketch (if the operator wants it)

- **Format probability.** Reuse the in-tree `tennis_point_model.DeciderBook` by-round counts
  (`TENNIS_ITF_DECIDER`) and add `p_match_tiebreak(m) = (key_mtb + 2 * q_pool) / (key_n + 2)` (key
  (uniqueTournament, qualifying), pool (tier, gender, qualifying)); plus as-of counts of full-decider scores
  (6-0..7-6) per (tier group, gender). Built from the history SHEET already loads for the rating
  (`TennisResult` needs `tournament` and `qualifying` from `parse_event`); the fixture's qualifying flag from
  `02_fixtures` `round_name` / `competition_name` (`tennis_point_model.is_qualifying`).
- **Sample (run_sheet.py marginal path, ~`values = [o.value for o in obs]`).** For a tennis `games_total` row,
  recount each observation's decider by its event id from that history: two sets as is; otherwise
  `base + (1 - q) * full + q * 1`, where `full` is the match's own third-set games or E[full decider games |
  tier, gender] for a match tie-break. Prior (`tennis_prior.tier_prior`) `+ (1 - q) * p_mtb * (g3 - 1) -
  q * p_full * (g3 - 1)` from the prior's own population (or a per-format refit of
  `sofa_tennis_tier_baselines.json` - a config fit, operator's go). No SAMPLES change.
- **Rating (`tennis_rating.TennisRatingModel.forecast` / `MatchForecast.read`).** The forecast carries q and
  the full-decider score distribution; `read` for `games_total` and `games_won_for` only: a match-tie-break
  neighbour counts `(1 - q)` x (base + full-decider draw) + `q` x (base + 1-0), a full-set neighbour `(1 - q)` x
  itself + `q` x (base + 1-0). Every other market unchanged.
- **Switch** `epochs.TENNIS_GAMES_DECIDER_FORMAT_FROM_UTC` (next day 00:00Z, operator's go), row marker
  `("tennis_games_decider_rule", "games_decider_soft_v1", "tennis")` on every tennis `games_total` /
  `games_won_for` row; `rebuild_plan` re-runs SHEET (not SAMPLES) for a day the switch covers by day and
  build clock when such a row lacks the marker, as with `TENNIS_ITF_DECIDER_MARKER`; ledger: a new epoch
  group.
- **Curves.** No refit needed to pass the gate (checked through the installed curves), but the tennis
  `games_total` / `games_won_for` curves were fitted on the replay of the old estimator: add the rule to
  `calibrate_from_cache.py` (flag, e.g. `--tennis-games-decider`) and list it in `replay_switch_warnings`
  until a refit, which needs the operator's go.
