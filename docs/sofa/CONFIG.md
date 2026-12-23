# `sofa` — konfiguracja, stałe i pętla kalibracji

Wszystko, co przenosi wiedzę z jednego dnia na następny, przechodzi przez
`config/sofa_*.json`. Nic innego nie niesie stanu między dniami — dlatego
przeterminowany plik konfiguracyjny jest **cichy i kosztowny**, a fitowanie
w złym momencie jest błędem, nie stratą minuty.

```
05_sheet + wyniki ──► SETTLE ──► data/sofa.db ──► fit_constants.py ──► config/*.json ──► SHEET
                                       └──────► fit_confidence.py ──► sofa_confidence_calibration.json
historia wyników hokej/kosz/siatka/CS2 + linie SHADOW/CS2 ──► fit_sport_confidence.py ──► sofa_sport_confidence_calibration.json ──► SPORT_CONFIDENCE
```

---

## 1. Pliki konfiguracyjne

| plik | pisze | czyta | co trzeba sprawdzić |
|---|---|---|---|
| `sofa_engine_constants.json` | `fit_constants.py` | `engine.py` | `fitted_from`, status **każdej** stałej, `K_CENTRE.by_sport` |
| `sofa_league_baselines.json` | `fit_constants.py` | `run_sheet.py` (`get_prior`) | `fitted_from`, `half_match_coherence`, czy liga z dzisiejszej tablicy ma wpis |
| `sofa_market_reliability.json` | **wyłącznie** `fit_constants.py` | `run_sheet.py` (`calibration_correction`), `coupon.py` (sufit) | czy per rynek jest `status: MEASURED` i ile `n` |
| `sofa_confidence_calibration.json` | `fit_confidence.py` (`--classes-only` odświeża tylko `by_class`, reszta bajt w bajt) | `run_confidence.py`, `coupon.py` | krzywe `pooled` / `pooled_by_sport` / `by_market`, sufit każdego rynku; `by_class` — krzywe klas meczu (`women`, `tennis_women`, `tennis_team_cup`), noga klasy czyta tylko je |
| `sofa_confidence_calibration.next.json` | `data/refit_2026-11-05_replay/compose_staged.py` (plik zainstalowany bajt w bajt + krzywe, które przeszły werdykt; `staged_change`) | `run_confidence.py` przez `confidence.calibration_path_for` od `effective_from` (2026-11-06 17:30Z: operator przesunął z 11-07 00:00Z, „WŁĄCZ JAK NAJWIĘCEJ RZECZY OD DZISIAJ”; 11-06 zbudowany przed 17:30Z czyta plik zainstalowany, po 17:30Z plik staged - dzień mieszany, grupa „11-06 mieszany”); dzień wcześniejszy czyta plik zainstalowany o każdej godzinie | `effective_from`, `staged_change.refitted_keys` / `added_keys`; `tests/sofa/test_staged_calibration_complete.py` (każdy klucz zainstalowanego jest, reszta bajt w bajt). Od 11-06 17:30Z: refit replayu z regułami 11-05 (16 rodzin / 25 kluczy + 13 wycinków rynków wyniku), bez 1X2 i bez tabeli. **Nigdy nie kopiować na plik zainstalowany**; `prepare_refit.py install` go nie widzi; od 2026-11-06 `calibration_path_for` zna też datowane `sofa_confidence_calibration.next.<RRRR-MM-DD>.json` (dzień czyta plik o najpóźniejszym `effective_from`, do którego doszedł dzień i zegar budowy; nazwa niezgodna z `effective_from` = błąd); następny dzień staged = nowy plik datowany, który niesie też klucze 11-07. Ramię A (tabela) i 1X2 odrzucone na 11-08 |
| `sofa_confidence_calibration.next.2026-11-07.json` | jak wyżej (plik 11-06 17:30Z + refit A 4 rodzin tabeli: `fouls_1h_total`, `goal_kicks_for`, `goals_2h_for`, `tackles_total` UNDER) | `confidence.calibration_path_for` od 2026-11-07 00:00Z (łańcuch datowany; operator przesunął z 11-09, nie do dnia 11-06) | `staged_change.form_table_families_refit`; tabela sezonu per rodzina (`epochs.FOOTBALL_FORM_TABLE_FAMILIES`, raport `refit_replay_2026-11-05.md` sekcja 12); grupa księgi „od 11-07” |
| `sofa_confidence_calibration.next.2026-11-09.json` | `data/refit_2026-11-08_schedule/f7/compose_staged.py` (kopia w `docs/sofa/evidence/kontekst_terminarza_2026-11-08/scripts/build/`): plik 11-07 + 138 kluczy `epochs.SCHEDULE_TERM_MARKETS` z refitu `--schedule-term` tego samego fittera i okna co zainstalowane | `confidence.calibration_path_for` od 2026-11-09 11:30Z (`SCHEDULE_TERM_FROM_UTC`, przeniesione przez operatora z 11-10 00:00Z; 11-09 mieszany) | `staged_change.schedule_term_keys`, `removed_keys` / `removed_failing_gate` (2 klucze, `draw_no_bet|UNDER` i `result_or_over@2@5.5|OVER`, nie przechodzą bramki z poprawką ani bez - usunięte, bez krzywej; operator 11-09); `refitted_keys` = klucze 11-07 + terminarza; grupy księgi „11-09 mieszany”, „od 11-10” |
| `sofa_confidence_calibration.next.2026-12-05.json` | `data/refit_2026-12-04/cache/make_staged.py`: plik 11-09 + 16 jednostek (klasa, rynek i kierunek) kluczy, których środek SHEET zmienił się 12-04 (`FOOTBALL_SAMPLE_WINDOW`, `TENNIS_GAMES_DECIDER_FORMAT`), pełny fit na replayu z nowymi flagami (`calibrate_from_cache.py --football-sample-window --tennis-games-decider --markets ...`); tylko jednostki, które przeszły A/B zamrożone przed wynikami | `confidence.calibration_path_for` od 2026-12-05 00:00Z (12-04 o każdej godzinie czyta plik 11-09) | `fitted_from.key_limited_refit_2026_12_04` (flagi replayu, jednostki, werdykt), `staged_change.refitted_units`; raport `docs/sofa/history/REFIT_KLUCZE_2026-12-04.md` |
| `sofa_schedule_terms.json` | zamrożone współczynniki egzaminu (`fr_frozen.json`, spec `87a5087f`) - nigdy przefit | SHEET pod `SCHEDULE_TERM` (`bet.sofa.schedule_term`), `SHEET_OPTIONAL_FILES` (wchodzi do `config_sha`) | `coef` (22: `own_*` / `opp_*`), `excluded_markets` (4 klucze progu 0,60), `unfitted_constants` |
| `sofa_side_correlations.json` | `measure_side_correlations.py` | `joint.py`, `derived.py` | `correlation` (**residual**, nie `raw_correlation`), `residual_pairs` |
| `sofa_reserve_competitions.json` | ręcznie, z dowodem (kolizje terminów na główną ligę, 2026-10-02) | `reserve_squads.py` → `samples.py`, `football_rating.py` | rozgrywki, w których kluby z `reserve_when_main_in` grają drugim składem pod id pierwszej drużyny; każdy wpis z liczbami `evidence`; brak pliku = tylko reguła kolizji |
| `sofa_friendly_competitions.json` | ręcznie, z dowodem | `samples.py`, `football_rating.py` | każdy wpis wskazuje plik dowodowy; id, nigdy nazwa; `allowed` — towarzyskie zostawione celowo, z powodem (851, 852: reprezentacje seniorskie); `excluded_from_sample_conflict_cut` — towarzyskie wykluczane tylko przy `SAMPLE_CONFLICT_CUT` (od 2026-10-24, `samples.py`; poza `bet.sofa.comparability`), czytane przez każdy dzień, więc id na przyszły dzień czeka tutaj |
| `sofa_player_model[.next.<data>].json` | `fit_player_model.py` (kopia bazy, zgoda operatora; `--effective-from <d>` wpisuje `effective_from` do `--out`, czyli pliku staged `.next.<d>.json`) | `player_model.py` (SHADOW, SHADOW_SETTLE) | dzień czyta plik staged z najpóźniejszym `effective_from` <= dniu, którego dzień już się zaczął na zegarze (`player_model.params_path_for`), inaczej zainstalowany; dziś żaden staged |
| `sofa_nba_player_form.json` | ręcznie z pomiaru (przebieg „najpierw statystyka” 2026-12-04, `docs/sofa/evidence/statystyka_2026-12-04/nba_players.md`; `fitted_from` z dev / hold-outem); refit modelu zawodników go nie przelicza (`fit_player_model.py` ostrzega i wpisuje `unreplayed_switches`) | `player_model.py` (SHADOW, SHADOW_SETTLE) tylko pod `epochs.NBA_PLAYER_FORM_FROM_UTC` i tylko dla meczu NBA (uniqueTournament 132): półokres tempa 20 meczów, półokres minut 3, mnożniki „dzień po meczu” na rodzinę | wiersz pod przełącznikiem ma `nba_player_form_rule` i `nba_back_to_back`; dziś przełącznik wyłączony (None) |
| `sofa_football_sample_window.json` | ręcznie z pomiaru (przebieg „najpierw statystyka” 2026-12-04, `docs/sofa/evidence/statystyka_2026-12-04/trends_football.md` sekcja 9; N / półokres / K / W wybrane na dev, sprawdzone na czystym oknie 10-17..12-03) | `sample_window.py` → `samples.py`, `run_sheet.py` (przy `FOOTBALL_SAMPLE_WINDOW`) | pięć rodzin od 12-04 15:00Z i `fouls_1h_total` od 12-05 00:00Z (pomiar fauli po poprawce feedu, `trends_football.md` sekcja 10): `n`, `half_life`, `k`, `w`, `prior` („static”), opcjonalnie `from_utc` - rodzina dodana później działa dopiero od swojego dnia i zegara budowy, nigdy w zbudowanym dniu; plik w `sheet_config` (`config_sha`); refit krzywych go nie odtwarza |
| `sofa_football_sim_curves[.next.<RRRR-MM-DD>].json` | `fit_football_sim_curves.py` (domyślne `--out` to plik zainstalowany - refit zawsze z `--out` do katalogu roboczego; `--schedule-term --db-path <kopia>` = środki goli x exp(t) terminarza, 4 klucze progu 0,60 bez korekty) | `football_sim_curves.for_day` pod `FOOTBALL_SIM` | od 2026-11-09 łańcuch datowany (`football_sim_curves.path_for`): dzień czyta plik `.next.<data>.json` z najpóźniejszym `effective_from` (zgodnym z nazwą), do którego doszedł dzień i zegar budowy, inaczej zainstalowany; bez niedatowanego `.next.json`; staged: `.next.2026-11-09.json` (refit z poprawką terminarza, od 2026-11-09 11:30Z) |
| `tennis_rating.json` | `fit_tennis_rating.py --cut <d>` (między dniami) | `run_sheet.py` | `fitted_from.cut_utc`, `features` zawiera `dhigh`/`dtour`, `n` na poziom |
| `sofa_women_competitions.json` | `find_women_competitions.py` | `run_sheet.py` | rozgrywki kobiece z cache (≥80% meczów kobiecych) — pula `PRIOR_GLOBAL_WOMEN` |
| `sofa_board_exclusions.json` | ręcznie, z pomiarem | `board.py` | **pusty jest poprawny** — wykluczenie bez pomiaru to cięcie pokrycia w przebraniu oszczędności |
| `sofa_no_stats_tournaments.json` | `fit_no_stats_tournaments.py` (poza sekwencją) | `samples.py` | `fitted_at_utc`, `min_events` ≥ 10, `events_examined`; każdy wpis to turniej, który **ani razu** nie oddał `/event/{id}/statistics` |
| `sofa_settleability.json` (od 2026-10-06) | `fit_settleability.py --before <d>` — poza przebiegiem dnia, instalacja za zgodą operatora | `settleability.py` → `run_confidence.py` (CONFIDENCE) | komórki (rozgrywki `competition_id`, rodzina rynku), których wydrukowane nogi nie rozliczyły się do końca D+3 z braku statystyki: co najmniej `min_legs` 8 ocenionych nóg i dolna granica Wilsona (95%) > `max_unsettled_lower` 0,10. Noga w takiej komórce: `NOT_SETTLEABLE` od `epochs.SETTLEABILITY_FROM_UTC` (2026-10-06 00:00Z). `fitted_from` (`before`, `days`, `never_mid_day`, `max_settled_run_date`). Brak pliku → bramka nic nie odmawia, CONFIDENCE pisze `SETTLEABILITY_NOT_FITTED`. Dowód: `docs/sofa/evidence/settleability_2026-10-05.md`. **Od 2026-11-03** (`epochs.SETTLEABILITY_DAILY_DATE`): fit co rano w kroku 3 `refresh_line_evidence.py` (`fit_settleability.py --before <D> --dated`) do `sofa_settleability.<D>.json`; dzień czyta najnowszy plik datowany <= dzień (`settleability.path_for`), wcześniejsze dni plik z 10-05; zbudowanego dnia fit nie nadpisze. Komórka z poprzedniej listy, której okno nie może ocenić (< 8 nóg - odrzucona się nie drukuje), przechodzi dalej (`carried: true`). `day_status.py` `settleability` WARN, gdy dzień nie ma własnego pliku. Powód: lista stała na ficie z 10-05 (Cypr 171, rożne 8/30 nierozliczonych, nie na liście) - eksperyment /kupon 11-01 |
| `sofa_football_result.json` (audyt D1; czytany tylko przy `epochs.FOOTBALL_RESULT_MARKETS_FROM_UTC`, **włączonym od 2026-10-14 14:20Z**) | ręcznie, z pomiaru (`measure_football_result_phase.py`) – nie skrypt fitu | `football_result.load_config` → `run_sheet.py` (podwójna szansa; to samo r czyta `first_goal`) | `nb_r` (7,586, wariant A z treningu 2024-10-01..2026-06-08), `source`; każdy wiersz DC ma notkę `UNFITTED_CONSTANTS: FOOTBALL_RESULT_NB_R`. Brak / zły plik przy włączonym przełączniku = SHEET kod 2. Nie ma go w `sheet_config.SHEET_CONFIG_FILES` (dopisanie zmienia `config_sha` każdego wiersza) – dopisać tylko między dniami |
| `sofa_shot_detail.json` (od 2026-10-14; czytany przy `epochs.SHOT_DETAIL_MARKETS_FROM_UTC`, włączonym od 2026-10-14 14:20Z) | `fit_shot_detail.py` (fit `data/refit_shot_detail_2026-10-14/`), **zainstalowany** | `shot_detail.forecast` → `run_sheet.py` (strzały zawodnika spoza pola / głową / lewą / prawą nogą, wszystkie i celne) | `fitted_from`, `window`, `min_starts`, `outside_x`, `metrics` (k i pula na pozycję); w `config_sha` jako plik opcjonalny (`sheet_config.SHEET_OPTIONAL_FILES`: liczy się tylko, gdy jest). Brak pliku → wiersza nie ma (`NO_SHOT_DETAIL_FIT`) |
| `sofa_cup_strength.json` (od 2026-10-15; czytany przy `epochs.FOOTBALL_CUP_STRENGTH_FROM_UTC`, **od 2026-10-16 00:00Z**) | ręcznie, z pomiaru (`measure_cross_league_cups.py --in-book`) – lista operatora i krok, nie skrypt fitu | `cup_strength.load` → `run_sheet.py` (`football_rating.replay(..., cup_competitions, cup_eta)`) i `calibrate_from_cache.py --cup-strength` | `competitions` (9 pucharów międzynarodowych), `eta` per metryka (gole 0,05, gole 1. poł. 0,05, gole 2. poł. 0,02, strzały 0,02; metryka bez kroku bez korekty). Brak / zły plik przy włączonym przełączniku = SHEET kod 2. Poza `config_sha` – ponowny SHEET wymusza znacznik `cup_strength_rule`; zmiana kroku = refit piłki i nowa nazwa reguły |
| `sofa_name_aliases.json` | ręcznie | `names.py` | aliasy PL→EN (111 wpisów): `anglia → england` itd. |
| `sofa_sport_confidence_calibration.json` (od 2026-10-05) | `fit_sport_confidence.py --before <d>` — poza przebiegiem dnia, na kopii bazy, instalacja za zgodą operatora | `sport_confidence.py` → `run_sport_confidence.py` (SPORT_CONFIDENCE) | krzywe per sport × rodzina nad prawdopodobieństwem modelu wyników / silnika CS2 (bez cen); `realised_lo95` kubełka tylko dla klucza **dopuszczonego** (`admitted`, `rodzina\|strona`), `min_bucket` 200, `max_overstatement` 0,03 (pewność poza próbą nie wyższa od zrealizowanej o > 3 pp — F6), `not_calibrated`, `oos`, `fitted_from` (`before`, `never_mid_day`, `max_history_date`). Brak pliku albo sportu w nim → nogi tego sportu `NOT_CALIBRATED`, SPORT_CONFIDENCE kod 1, kupon piłki i tenisa budowany dalej |
| `sofa_superbet_line_evidence.json` (od 2026-10-07 10:55Z; odświeżany co rano: `refresh_line_evidence.py --before <D>` po rozliczeniu D-1) | `fit_line_evidence.py --before <d> --sport-rows-dir <dir>` — **tylko między dniami, po każdym refitcie krzywych** (katalog z `fit_sport_confidence.py --sport all --before <d> --dry-run --rows-out <dir>`, ok. 15 min na sport). Poranne odświeżenie bez błędów kasuje stare katalogi `data/line_evidence/rows_before_<d>`; zostają 3 najnowsze i te, które wymienia plik w repozytorium | `line_evidence.py` → `run_confidence.py` (CONFIDENCE) i `run_sport_confidence.py` (SPORT_CONFIDENCE) | rozliczone linie Superbetu każdego klucza (piłka/tenis: `rynek\|KIERUNEK`, klasa jako prefiks `women:`; sporty: `rodzina\|strona`), `p` ze statystyk bez ceny: `keys` (kubełki `n`/`k`, `printable` = wiersze z pewnością krzywej ≥ 0,70 i `realised_minus_confidence` [punkt, 2,5%, 97,5%] z bootstrapu po meczach) i `bands` (pasmo kursu 1,30 / 1,60 / 2,20 × kubełek `p`, także `*` = cały sport). Od `epochs.LINE_EVIDENCE_FROM_UTC` pewność = najniższa z: krzywej obniżonej o istotne zawyżenie klucza (`min_offset_rows` 50 linii, `min_offset_games` 30 meczów), limitu pasma kursu (zrealizowane w komórce, gdy górna granica Wilsona jest pod pewnością; `min_cap_cell` 20 linii); rynek bez krzywej czyta dolną granicę Wilsona własnych linii (`min_bucket` 50), inaczej `NO_LINE_EVIDENCE`. Żaden rynek nie jest odrzucany z nazwy (`refused_markets`, `admitted_*`, `DERIVED_NOT_CALIBRATABLE`, `admitted` sportów). Brak pliku → krzywe bez korekty, rynek bez krzywej `NO_LINE_EVIDENCE`, CONFIDENCE pisze `LINE_EVIDENCE_NOT_FITTED`. Od `epochs.PRICE_GAP_OFFSET_FROM_UTC` (2026-10-30 08:45Z; piłka, tenis, hokej) offset czyta się według przedziału d = krzywa − 1/kurs (`price_gap_edges` −0,05 / 0 / 0,03 / 0,06): średnia luka klucza w tym przedziale (`keys.*.printable_by_gap`) ściągnięta do puli sportu (`sport_printable_by_gap`) z wagą K 200 linii (od 2026-12-08 00:00Z 800, `epochs.price_gap_shrink_k` według dnia i zegara budowy; pole `price_gap_shrink_k` w pliku to tylko zapis K dnia `--before`), nigdy powyżej 0; źródło nogi ma znacznik `sbd<przedział>`. Dowód: `docs/sofa/evidence/discrimination_within_price_2026-10-07.md`, `docs/sofa/history/OFFSET_WG_ODLEGLOSCI_OD_CENY_2026-10-30.md` |
| `sofa_name_stopwords.json` (od 2026-10-05) | ręcznie (`description`, `added`, `words`) | `resolve.py` (`name_stopwords`, `shadow_opponent_agrees`) | słowa, które nigdy same nie potwierdzają przeciwnika w sporcie shadow (hokej, koszykówka, siatkówka) w jednowyrazowej regule SHADOW_SETTLE: nazwy miejsc dzielone przez kilka klubów (`tel`, `aviv`, `texas`, `state` …); czytane obok `resolve._GENERIC_NAME_TOKENS` |
| `sofa_coupon_form.json` (od 2026-10-05, F4.2 / F4.3; **plik nie istnieje = ustawienia domyślne**) | ręcznie, decyzja operatora (plan production grade, sekcja 5 pkt 1) | `coupon_form.load_coupon_form` → `build_coupon.py` | `{"ladder_form": "group" \| "one_rung", "max_positions_per_match": null \| N}`. `group` (domyślnie): każdy szczebel drabiny się drukuje, zgrupowany pod „ta sama zmienna”; `one_rung`: jeden szczebel na zmienną meczu (najwyższe x), reszta do `removed_by_coupon_form`; N: pierwsze N pozycji meczu w kolejności kuponu. Zmienia to, CO się drukuje, więc działa dopiero od `epochs.COUPON_STRUCTURE_FROM_UTC` (dzień ≥ 2026-10-06), nigdy w trakcie dnia; zła wartość = odmowa COUPON_ASSEMBLY (kod 2) |

### Tempo, zakładki i współbieżność — co z czym chodzi w parze

Zmierzone 2026-09-22, most na żywo:

| warstwa | zmierzone | sufit |
|---|---|---|
| round-trip mostu | **175 ms** | **5,7 req/s** na zakładkę |
| `MIN_INTERVAL_MS` w userscripcie | 350 ms | 2,86 req/s |
| kubełek przy `SOFA_TARGET_RPS=2` | 500 ms | **2,0 req/s — dziś to wiąże** |

Stąd dwa wnioski, które trzeba trzymać razem:

1. **20 req/s przez jedną zakładkę jest nieosiągalne.** Nawet przy
   `MIN_INTERVAL_MS = 0` sufit to 5,7 req/s, bo tyle trwa obieg.
2. **`SOFA_MAX_CONCURRENCY` bez `SOFA_TARGET_RPS` nic nie daje.** Kubełek jest
   globalny. Pula wątków ma sens dopiero, gdy pracy jest komu dać — czyli przy
   **wielu zakładkach** `sofascore.com`. `bridge_server.claim()` nie jest
   związany z zakładką: każdy `/pull` zdejmuje inne zadanie, a `lastRequestAt`
   w userscripcie żyje per zakładka, więc K zakładek to K równoległych żądań,
   **każda nadal we własnym rytmie 350 ms**.

To jest istotne rozróżnienie wobec 2026-09-17: wtedy było jedno połączenie
`curl_cffi` ze 100 workerami i szczytem 550 req/s. Tutaj rośnie liczba
połączeń, a nie tempo połączenia — Sofascore widzi użytkownika z kilkoma
kartami. **Decyzja o podniesieniu jednego i drugiego należy do operatora** i
nie zapada w trakcie dnia.

### Zakładka zdławiona przez przeglądarkę

`check_bridge.py` mierzy obieg i ostrzega powyżej 600 ms. Zdrowo jest ~175 ms;
zdławiona zakładka odpowiada na **tych samych trasach** w ~1997 ms. To nie
Sofascore i nie pora doby — godzina 21 UTC zawiera oba tryby na różnych
przebiegach. Jeden nocny przebieg zapłacił za to ~5,3 godziny. Trzymaj kartę
widoczną i maszynę obudzoną.

### Zmienne środowiskowe (`SofaConfig.from_env`, `src/bet/sofa/config.py`)

| zmienna | domyślnie | uwaga |
|---|---|---|
| `SOFA_DB_PATH` | `data/sofa.db` | |
| `SOFA_RUNS_DIR` | `runs/sofa` | |
| `SOFA_TARGET_RPS` | **20** (od 2026-09-22 przy 5 oknach; wcześniej 14) | ma leżeć **powyżej** pojemności kart, nie na niej — zagłodzony kubełek daje 2,0 req/s, nasycony 8,6 (2026-09-22, 3 karty, powtórzone 2×) |
| `SOFA_MAX_CONCURRENCY` | **5** (= liczba okien; wcześniej 3) | pula wątków w RESOLVE, SAMPLES i SETTLE; **jedno zadanie na kartę**. Martwa konfiguracja do 2026-09-22; RESOLVE i SETTLE dostały pulę 2026-09-22 (SETTLE szło 0,094 req/s przy p50 20 020 ms — to okno `/pull`, nie sieć — mając `in_flight 1, pending 0`). Przy celu 14: 3 wątki 8,62 req/s przy p50 357 ms, 24 wątki **1,88** req/s — nadmiar nie daje nic i pogłębia kolejkę |
| `SOFA_BREAKER_THRESHOLD` | 3 | trzy porażki **pod rząd**; sukces zeruje licznik |
| `SOFA_BREAKER_COOLDOWN_S` / `_MAX_` | 30 / 300 | bez nich obwód nigdy się nie zamykał |
| `SOFA_EVENTS_TTL_MIN` | 360 | |
| `SOFA_ENTITY_MISS_TTL_MIN` | 10080 (7 dni) | negatywny cache, stemplowany `MATCH_LOGIC_VERSION` |
| `SOFA_LISTING_MISS_TTL_MIN` | 720 | wieczna pamięć pudła listingu kosztowała 28% budżetu żądań |
| `SOFA_EVENT_DETAIL_TTL_MIN` | 60 | sędzia ogłaszany późno; mecz zakończony i tak jest cache'owany na stałe |
| `SOFA_SAMPLE_N` | 10 | ile ostatnich meczów do próbki |
| `SOFA_MIN_SAMPLE` | 5 | próg `READY` na metrykę, per strona |
| `SOFA_PRICE_MAX_AGE_MIN` | 45 | `STALE_PRICE` |
| `SOFA_SHRINK_K` | 10 | |
| `SOFA_RUN_ID` | — | spina etapy w logu |

---

## 2. Stałe silnika i ich status

`config/sofa_engine_constants.json`, stan po fitcie z 2026-09-21
(1 964 797 rozliczonych wierszy, 1188 rozgrywek):

| stała | wartość | status | znaczenie |
|---|---|---|---|
| `K_CENTRE` | 10.0 globalnie, **piłka 15.0, tenis 5.0** (plik: `value` 10, `by_sport`; `by_market` czynne od 2026-10-09 00:00Z, `PER_MARKET_K`: piłka cards_points_for 25, fouls_total 2, shots_for 8, shots_total 5) | `FITTED` | ile próbka waży wobec bazy ligowej: `w_c = n/(n+K)` |
| `K_PRICE` | `null` → silnik używa `10.0` z `engine.py` | **`NOT_FITTED`** | ile nasze `p` waży wobec ceny rynku |
| `MAX_LADDER_SIGMA` | `null` → `1.25` z `engine.py` | **`NO_DIVERGENCE`** | próg rozjazdu z drabiną |

**`null` ze statusem `NOT_FITTED` to poprawny wynik, nie luka.** Kryterium
fitu to „największe nie-wartownicze K w paśmie 0,0005 od minimum Briera";
gdy pasmo pokrywa całą siatkę, reguła plateau **odmawia** podania wartości.
Dla `K_PRICE` krzywa Briera jest monotoniczna aż do `w = 0`: model przegrywa
z ceną i nie ma wewnętrznego optimum. To informacja, nie brak — i dlatego
**każdy** wiersz arkusza niesie notkę `UNFITTED_CONSTANTS`. Nigdy jej nie
usuwaj i nigdy nie podstawiaj pożyczonej wartości domyślnej.

`MAX_LADDER_SIGMA` ma `NO_DIVERGENCE` na 80 148 wierszach: w każdym paśmie
deklarowane ≈ realizowane (największy rozjazd 0,0004). Nie ma czego kalibrować.

`K_CENTRE` per sport nie jest kosmetyką: przy tenisowym `K = 2` i `n = 10`
próbka trzyma **83%** środka, więc czysta próbka jest uszanowana, a zła
niepoprawiona. Przy piłkarskim `K = 25` i `n = 8` próbka ma **24%** — wiersz
`*_1h_*` / `*_2h_*` jest w trzech czwartych priorem ligowym i trzeba o tym
mówić przy każdym takim wierszu.

---

## 3. Bazy ligowe

`config/sofa_league_baselines.json` — średnia realizowana wartość rynku per
rozgrywki: **48 rodzin metryk** plus trzy klucze metadanych (`_doc`,
`fitted_from`, `half_match_coherence`). Wpis poniżej `min_baseline_observations = 30`
**nie jest zapisywany** — łącznie z pulą `global`, trzymaną do tego samego
progu i zapisującą własne `n`. Brak wpisu znaczy brak prioru, a wtedy
`run_sheet` bierze za środek samą średnią próbki.

**Co sprawdzać przed zaufaniem arkuszowi:**

1. `fitted_from` — `settled_rows`, `distinct_competitions`, `fitted_at_utc`.
   Do 2026-09-21 ten plik nie niósł **żadnych** metadanych, a kopia w `config`
   była zbudowana na tabeli, która urosła od tego czasu o 88 185 wierszy
   i 120 rozgrywek — i nic na dysku tego nie mówiło.
2. `half_match_coherence` — kontrola sumy połówek (od 2026-10-02 wieczór
   na tych samych meczach — patrz sekcja zmian niżej). Stan z pul bazowych:
   `goals_for: 1H 0.619 + 2H 0.777 = 1.396 wobec pełnego 1.689 (−17,3%)`,
   `goals_total: −13,3%`. To **realna niespójność**: bazy półmeczowe fitują
   się na mniejszej i innej populacji meczów niż pełnomeczowe. Raportowane,
   jeszcze nienaprawione.
3. Czy rozgrywki z dzisiejszej tablicy w ogóle mają wpis.

Historia, która mówi, dlaczego to nie jest formalność: priory półmeczowe
rożnych były **24–32% za wysokie** przez dwa dni. Poprawka zabrała dniowi
VALUE ze **142 na 99**, `corners_2h_*` z 12 na 1, `shots_on_target_total`
z 3 na 0 — a znikające wiersze były dokładnie tymi, które niezależna
weryfikacja zewnętrzna już wcześniej odrzuciła.

---

## 4. Wiarygodność rynków i sufit kalibracyjny

`config/sofa_market_reliability.json` (75 kluczy: rynek, `rynek|OVER`,
`rynek|UNDER`, plus pula `_pooled`) trzyma per kubełek `p`: `realised`, `n`, `correction`,
`ci_lower`, `status`. `correction` wchodzi do arkusza jako
`calibration_correction` i **tylko obniża** `p`
(`p = max(0.01, p_central − max(0, correction))`).

`config/sofa_confidence_calibration.json` odpowiada na inne pytanie: co
**w praktyce** dzieje się z deklaracją modelu. Kubełki mają `n`, `realised`
i `realised_lo95`, a CONFIDENCE rankuje po **dolnej granicy**, nigdy po
punkcie. Rynek z za małą liczbą wierszy w kubełku (`min_market_bucket = 400`)
spada na krzywą **swojego sportu** (`pooled_by_sport`: football, tennis),
potem globalną (`pooled`); własne krzywe ma dziś **33 rynki** (`by_market`); kubełek nieobecny we
wszystkich trzech oznacza **odmowę** wiersza (`NOT_CALIBRATED`), nie zgadywanie.

**Reguła, której złamanie kosztuje:** rynek z własną krzywą **nie może**
pożyczać puli **powyżej szczytu własnego zmierzonego zakresu**. Cisza powyżej
sufitu rynku jest dowodem — mówi, że model nigdy nie wyprodukował tam pewnej
prognozy, która by się potwierdziła. `games_won_for` ma 9286 rozliczonych
wierszy i **ani jednego kubełka powyżej 0,825**; zjazd na pulę 0,905 dał
dwanaście tenisowych nóg z deklaracją, jakiej ten rynek nigdy nie dostarczył.

Ten sam sufit trzyma single jako `ABOVE_MEASURED_CEILING` (COUPON) i nogi jako
`NOT_CALIBRATED` (CONFIDENCE) — celowo ta sama reguła w obu produktach.

### Znana otwarta usterka: `fit_confidence.py` fituje na nieskurczonym `p`

Skrypt przelicza `p` z surowej `sample_mean`, **pomijając** skurczenie
`K_CENTRE` ku bazie ligowej, które `run_sheet.py` stosuje **przed** wyceną.
Zmierzone na realnym arkuszu (3398 niepochodnych wierszy licznikowych):
mediana rozjazdu **0,0291**, p90 **0,1322**, **52,4%** wierszy poza jednym
kubełkiem 0,025; najgorzej `goals_for` (mediana 0,083). Tenisowe
`games_total` przy `K_CENTRE = 2` rozjeżdża się o 0,0052 — i to właśnie
potwierdza, że przyczyną jest skurczenie, a nie arytmetyka.

Skutek: krzywa obsługująca piłkarskie metryki licznikowe opisuje model, który
nie jedzie. `fit_constants.py` został na to poprawiony, `fit_confidence.py`
**nie**. Dopóki tak jest: sufit piłkarskiego rynku raportuj jako
**przybliżony**, a ruchu krzywej na tych rynkach nie traktuj jako dowodu
o modelu.

### Zmiany z 2026-10-01 — zadziałają przy **następnym** fitcie między dniami

Kod się zmienił, pliki w `config/` nie: krzywe i stałe na dysku są nadal
z ostatniego fitu, a poniższe zmieni dopiero kolejny, świadomy fit.

- **Rynki pochodne (`both_over_`, `handicap_`, `most_`) wypadają z obu
  fitów** (`market_mapper.is_derived`). `fit_confidence.py` oceniał je jako
  „wynik > linia” na `p` odbudowanym z `sample_mean`/`sd`, a SETTLE rozlicza
  je po stronie (handicap wygrywa przy marży > −linia, `most_` po stronie
  albo remisie); na 2026-09-30 nie zgadzało się to z zapisanym wynikiem na
  351/1243 wierszach handicapu i 197/431 `most_`, a każdy z nich wchodził do
  `pooled_by_sport` i krzywych klas. `fit_constants.py` z tego samego powodu
  nie ocenia ich przy `K_CENTRE` (wycenia je `derived.py`, który `K_CENTRE`
  nie czyta). CONFIDENCE i tak odmawia nóg pochodnych.
- **Prior `K_CENTRE` zostawia własny mecz poza sobą** (`fit_constants.
  leave_match_out_prior`): bazy ligowe są fitowane na każdym rozliczonym
  wierszu, także tych, na których ocenia się `K_CENTRE`, więc wartość wiersza
  siedziała w priorze, którym go oceniano (do 2 z 30+ wartości ligi), i krzywa
  ciągnęła `K` ku „ufaj lidze”. Odejmowany jest mecz, nie dzień: 25,8 mln
  wierszy kalibracji z cache'u leży pod jedną `run_date` i nie ma daty meczu.
  Bazy zapisywane do `sofa_league_baselines.json` dalej zawierają każdy mecz.
- **`calibrate_from_cache.py` składa zduplikowane listingi**
  (`samples.one_listing_per_match`): Sofascore wystawia niektóre mecze dwa
  razy pod dwoma id, a powtórka rozliczała drugą kopię na próbce, która już
  zawierała ten sam mecz — własny wynik we własnej próbce.
- Pliki fitu (`sofa_engine_constants.json`, `sofa_league_baselines.json`,
  `sofa_market_reliability.json`, krzywe `fit_confidence`) są zapisywane
  atomowo (`bet.sofa.atomic`): przerwany fit nie zostawia uciętego JSON-a.

### Zmiany z 2026-10-02 — działają od razu, bez fitu

- **Propsy graczy nie wchodzą na kupon same przez fit.** `AWAITING_OWN_CURVE`
  wygasa, gdy rynek dostanie własną krzywą, a najbliższy `fit_confidence`
  da ją każdemu propsowi. CONFIDENCE odmawia więc propsów
  (`PLAYER_PROP_NOT_ADMITTED`), dopóki rynek nie zostanie dopuszczony z nazwy
  w `config/sofa_confidence_calibration.json`:
  `"admitted_player_markets": ["player_shots_for"]`. To decyzja operatora,
  nie skutek fitu (09-26..09-29 nogi buildera z propsów: deklarowane 0,776,
  zrealizowane 0,624; ceny jednostronne). Od 2026-10-02 (wieczór) fit
  kluczuje każdy wiersz na **zapisanym** `p_central` (patrz niżej), więc
  krzywa propsa opisuje `p`, które SHEET zapisał.
- **Korekta z `sofa_market_reliability.json` nie dotyczy tenisowego `p`
  już przyciągniętego do ceny** (blend ratingu z ceną, próbka dociągnięta do
  ceny szczebla; `run_sheet.row_correction`). Plik był fitowany na mieszance
  estymatorów, głównie próbkowych. Zmierzone 2026-10-02 na 50 434 rozliczonych
  wierszach tenisa z ceną, 09-24..10-01, w odległości < 0,15 od ceny: bez
  korekty 0,751 deklarowane / 0,759 zrealizowane w 0,7-0,8, 0,849 / 0,850 w
  0,8-0,9; korekta pogarszała Briera o 0,00028 (połówki po id meczu +0,00016
  / +0,00040). Tenisowe wiersze z samej próbki korektę zachowują — to one są
  przeszacowane (0,749 / 0,614, n=500) i korekta im pomaga w obu połówkach.
  Wpływa na `p_bar` i werdykt SHEET, nie na PDF (CONFIDENCE czyta `p_central`).

### Zmiany z 2026-10-02 (wieczór) — część działa dopiero po refitcie

- **`fit_confidence` kluczuje każdy wiersz na zapisanym `p_central`** — tym,
  pod którym CONFIDENCE szuka nogi. Wcześniej (poza rynkami empirycznymi)
  liczył `p` od nowa z surowych `sample_mean`/`sd`, bez shrinku do prioru,
  więc kubełki 0,80-0,95 `throw_ins_total` / `fouls_total` w kandydacie
  10-02 trzymały wiersze, które SHEET wycenił niżej (+3-6 pp zawyżenia).
  Fit otwiera bazę tylko do odczytu.
- **`calibrate_from_cache` liczy `p` tak jak SHEET** — te same funkcje
  (`engine.sheet_predictive_sd`, `engine.sheet_count_p_raw`): rozkład ujemny
  dwumianowy dla `NEGATIVE_BINOMIAL_METRICS`, wariancja skalowana
  środek/średnia dla liczników piłkarskich, rynki empiryczne z częstości
  próbki. **Kolejność refitu: najpierw `rebuild-cache-rows`, potem `fit`.**
  Fit nowym kodem na starych wierszach replayu (normalny zamiast NB) pogarsza
  `goals_total` i `cards_points_total` (zapisane `p` replayu i SHEET-u to
  wtedy dwa różne estymatory). **Od 2026-10-07 replay odtwarza rating tenisa
  w chwili meczu** (`tennis_rating.AsOfRating`, `--tennis-rating
  include|skip`, domyślnie `include`; wymaga `config/tennis_rating.json` i
  `load_history`, ok. 30 s i 250 MB): `games_won_for`, `handicap_games`,
  `most_games` z sąsiadów ratingu, `games_total` jako 0,5 x rating + 0,5 x NB,
  mecze bo5 pominięte (`infer_best_of`). Opcjonalnie `--derived goals,...`
  (od `DERIVED_MARGINAL_CENTRES_V2`, 2026-12-10, także `shots,fouls,offsides`;
  ich krzywe per linia stawia `fit_joint_curves.py --replayed-rows`)
  odtwarza jointy piłki z centrów rynków brzegowych (wyłączone: replay nie ma
  jeszcze ratingu piłki w centrum, więc to inny estymator niż SHEET;
  remisów `most_` nie odtwarza). Koszykówka: `fit_sport_confidence
  --bb-freshness auto|on|off` (replay z mnożnikiem szumu za świeżość; `auto`
  = od `--before` >= 2026-10-08). Nie odtwarzane: rating piłki w centrum
  i priory tenisowe (tier / drabinka). Współczynniki
  `tennis_rating.json` są dopasowane z cięciem 2026-10-01, więc mecze sprzed
  tej daty są dla nich w próbce, a po niej poza nią.
- **Tenisowe rynki gemów w secie wymagają dopuszczenia z nazwy**
  (`games_set1_total`, `games_set2_total`, `games_won_set1_for`,
  `games_won_set2_for`): CONFIDENCE odmawia ich jako
  `TENNIS_SET_MARKET_NOT_ADMITTED`, dopóki nie zostaną wpisane do
  `"admitted_tennis_set_markets": [...]` w
  `config/sofa_confidence_calibration.json` (fit i install przenoszą klucz).
  W kandydacie 10-02 ich nowe krzywe sięgały 0,925 i poza próbką (po dacie)
  zawyżały o 2-3 pp. Ostatnio drukowane w WARIANCIE 09-23..09-25 (z puli
  tenisowej); 10-01 i 10-02: zero nóg, więc dzisiejszy dzień się nie zmienia.
- **Żaden rynek tenisowy „w secie” nie pożycza puli tenisowej** — ani nad,
  ani wewnątrz własnego zakresu: dziura w krzywej to odmowa, nie pula.
- **`half_match_coherence` liczone na tych samych meczach** (te same pary
  mecz/strona z połową 1, połową 2 i całym meczem), a nie na pulach bazowych:
  połowy są tylko z żywego SETTLE, pełny mecz głównie z replayu. Na żywej
  bazie 10-02: wszystkie rodziny w granicach 0,1% (gole n=2980 par).
  Wcześniejsze −15%/−28% w kandydacie były różnicą populacji.
- **Pula `global` rynku połówkowego wymaga ≥ 2 rozgrywek**
  (`MIN_HALF_POOL_COMPETITIONS`). W kandydacie 10-02 osiem pul połówkowych
  miało n=30 z jednej ligi (np. `throw_ins_1h_for`, `shots_2h_for`).

---

## 5. Higiena — trzy rzeczy, które już raz poszły źle

1. **Jeden plik, jeden pisarz.** `sofa_market_reliability.json` należy
   **wyłącznie** do `fit_constants.py`. `calibrate_from_cache.py --out` pisze
   krzywą **niebramkowaną**, do wglądu, i **nigdy** nie wolno jej kierować na
   tę ścieżkę: gdy dwóch pisarzy dzieliło plik, pusty nadpisał zmierzony
   i zameldował sukces.
2. **Nigdy nie edytuj stałej ręcznie.** Fituj albo zgłoś. Ręczna wartość nie
   ma `fitted_from` i nikt po tygodniu nie odróżni jej od zmierzonej.
3. **Nigdy nie fituj w środku dnia.** Ten sam arkusz przeliczony na nowych
   stałych jest innym arkuszem — porównywalność z wczoraj znika, a wraz z nią
   możliwość odróżnienia zmiany modelu od zmiany rynku.

---

## 6. Kiedy fitować

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/fit_constants.py \
    --db-path data/sofa.db --config-dir config
PYTHONPATH=src:. .venv/bin/python scripts/sofa/fit_confidence.py \
    --db-path data/sofa.db --out config/sofa_confidence_calibration.json
```

**Tak:** rozliczona tabela urosła istotnie · kontrola spójności nie przechodzi
· baza jest demonstracyjnie zła · zmieniła się logika metryki, więc historia
mierzy teraz co innego.

**Nie:** dzień poszedł źle · kupon wyszedł pusty · „dawno nie fitowaliśmy".

Po fitcie raportuj: `fitted_from` i o ile się ruszyło, `half_match_coherence`,
status każdej stałej, i czy któraś krzywa wiarygodności ruszyła na tyle, by
przesunąć wiersze.

---

## 7. Refit krok po kroku (`prepare_refit.py`)

Fit między dniami, rozpisany na kroki, które operator odpala **pojedynczo**.
Każdy krok drukuje, co zrobił, i odmawia (exit 2, `REFUSED: ...`) zamiast
zgadywać. Do `config/` piszą tylko `install` i `restore`, oba za `--confirm`.
Wszystko inne ląduje w katalogu roboczym `data/refit_<data>/` — nigdy pod
`runs/` ani `config/` (skrypt odmawia takiej ścieżki).

**Kiedy i na czym:** poza przebiegiem dnia i **na kopii bazy**, nie na żywej
(pętle `shadow_daily` / `cs2_daily` / `capture_closing` zapisują do niej co
kilka minut; replay kasuje kilkadziesiąt milionów wierszy). Zainstalować można
dopiero po przejściu `tests/sofa` i **za zgodą operatora** (instalator cofa
konfigurację, gdy testy padną). Nowe pliki otwierają nową epokę porównywalności
— commit mówi to wprost.

Procedura na kopii (2026-10-07):
1. `VACUUM INTO` — spójny snapshot żywej bazy w trybie WAL (czytelnik nie
   blokuje pisarzy): `sqlite3.connect("file:data/sofa.db?mode=ro", uri=True)`
   i `VACUUM INTO 'data/refit_<d>/sofa_replay.db'` (~7 min, ~43 GB).
2. `prepare_refit.py --date <d> --db-path data/refit_<d>/sofa_replay.db backup`,
   potem `rebuild-cache-rows --confirm --without-db-backup` (oryginał jest
   kopią zapasową; dochodzą `--derived goals,...` i `--no-tennis-rating`;
   replay odtwarza rating tenisa w chwili meczu, mecze bo5 pomija),
   `fit`, `compare`, `install --confirm`.
3. Koszykówka: `fit_sport_confidence.py --sport basketball --before <d+1>
   --bb-freshness on --dry-run --rows-out <dir>`, sekcja z `<dir>/basketball_
   section.json` do `config/sofa_sport_confidence_calibration.next.json`.
   Dla `--before` >= 2026-10-23 replay sam włącza restart stawki ligi po
   przerwie międzysezonowej (`epochs.LEAGUE_SEASON_RESTART_FROM_UTC`;
   wymuszenie: `--league-season-restart`; `fitted_from.league_season_restart`).
   Zainstalowana krzywa koszykówki (2026-10-14) była dopasowana bez niego.
4. `refresh_line_evidence.py --before <d+1>` (to **nie** jest refit).

**Jak replay widzi inne pliki:** `SOFA_CONFIG_DIR` (`bet.sofa.config.config_dir`)
przestawia każdy czytnik konfiguracji — `run_sheet.py` (bazy, wiarygodność,
stałe, bazy tenisowe), `confidence.py` (krzywe, rozgrywki kobiece),
`samples.py` (towarzyskie, turnieje bez statystyk), `derived.py` (korelacje),
`tennis_rating.py`, `names.py`, `board.py`, `calibrate_from_cache.py`. Bez
zmiennej: `config/` w repo. Pisarze (fit_*) nadal piszą tam, gdzie każe im
linia poleceń.

### Komendy na 2026-10-03

```bash
# 0. warunek: 2026-10-02 rozliczony i zapisany w ledgerze; dzień 10-03 jeszcze nie ruszył
PYTHONPATH=src:. .venv/bin/python scripts/sofa/prepare_refit.py --date 2026-10-03 backup --db data/backup_2026-10-03/sofa.db
PYTHONPATH=src:. .venv/bin/python scripts/sofa/prepare_refit.py --date 2026-10-03 rebuild-cache-rows --dry-run
PYTHONPATH=src:. .venv/bin/python scripts/sofa/prepare_refit.py --date 2026-10-03 rebuild-cache-rows --confirm
PYTHONPATH=src:. .venv/bin/python scripts/sofa/prepare_refit.py --date 2026-10-03 fit
PYTHONPATH=src:. .venv/bin/python scripts/sofa/prepare_refit.py --date 2026-10-03 compare --days 2026-10-01 2026-10-02
# przeczytaj data/refit_2026-10-03/compare_report.md, zdecyduj
PYTHONPATH=src:. .venv/bin/python scripts/sofa/prepare_refit.py --date 2026-10-03 install --confirm
# commit, który install wydrukuje: "refit 2026-10-03: new comparability epoch"
# odwrót w razie potrzeby:
PYTHONPATH=src:. .venv/bin/python scripts/sofa/prepare_refit.py --date 2026-10-03 restore --confirm --backup config/backup_2026-10-03
```

Czasy zmierzone 2026-10-02 (próba na kopii bazy w katalogu tymczasowym,
niczego w `data/sofa.db`, `config/` ani `runs/sofa` nie ruszając; maszyna
zajęta równolegle wypełnianiem indeksu i pętlami CS2/shadow):

| krok | czas | uwagi |
|---|---|---|
| `backup --db` | ~40 s | kopia 24 GB: 36 s; wolne miejsce sprawdzane |
| `rebuild-cache-rows --dry-run` | 2 s | 25 841 116 wierszy replayu, 255 017 żywych w 14 `run_date` |
| `rebuild-cache-rows --confirm` | **~27 min** | DELETE 100 s + `calibrate_from_cache` ~25 min, szczyt RSS **~24,6 GB**; replay 999 805 meczów, wierszy replayu 25,8 mln → **55,2 mln** |
| `fit` | **~48 min** po przebudowie (54,1 mln wierszy: `fit_constants` 44 min, `fit_confidence` 4 min, szczyt RSS ~20 GB); bez przebudowy 25 min + 5 min | `fit_constants` kończy się exit 1 (`PARTIAL`) — to normalne |
| `compare` (2 dni, bez SHEET) | 12 s | z `--with-sheet` +~10 min na dzień (niezmierzone tutaj) |
| `install` | ~70 s | to głównie `pytest tests/sofa` (65 s) |

Co pokazała próba (na bazie z 2026-10-02, przed rozliczeniem 10-01/10-02 —
jutro liczby będą inne): po przebudowie replayu globalne `K_CENTRE` 25 → 15,
tenis 2 → 5, piłka bez zmian (25); `half_match_coherence` gorsza
(`goals_for` −15,9% wobec −10,8%, nowa pozycja `goals_total` −14,1%); 82
nowe krzywe `by_market_direction`; krzywe `player_*` są tylko w kubełku
0–0,6 (`player_shots_for` n=1974, zrealizowane 0,27). Replay 09-30/10-01:
oficjalny 10-01 4 → 7 nóg.

`all-prep` robi kroki 1–4 jednym poleceniem (`--with-cache-rows --confirm`
dokłada krok 2); po kolei jest czytelniej.

### Co robi każdy krok

1. **`backup`** — każdy `config/*.json` (bez `api_keys.json`) do
   `config/backup_<data>/` z `backup_manifest.json` (sha256). Istniejący
   katalog = odmowa. `--db <ścieżka>`: najpierw wolne miejsce (odmowa poniżej
   2× rozmiaru bazy z `-wal`/`-shm`), próba `PRAGMA wal_checkpoint(TRUNCATE)`,
   kopia trzech plików; jeśli baza zmieniła się w trakcie kopiowania (pisarz
   obok), exit 1 i ostrzeżenie — kopia mogła wyjść niespójna.
2. **`rebuild-cache-rows`** (opcjonalny, **długi**) — procedura z 2026-09-26:
   usuwa wiersze `run_date='cache-calibration'` partiami po 500 000 (pisarz
   obok czeka sekundy, nie cały DELETE), a potem uruchamia
   `calibrate_from_cache.py` na **bieżących** stałych i bazach. Wiersze żywe
   są przed i po liczone per `run_date` razem z `SUM(id)`/`MAX(id)` (podmiana
   wiersza zmienia id, nawet gdy liczba stoi — tak zniknęło 3154 wierszy
   09-26); jakakolwiek zmiana = przerwanie (przed `calibrate`, jeśli wyszła
   przy usuwaniu). `--out` replayu nigdy nie może wskazać `config/`
   (higiena, punkt 1). `--dry-run` tylko liczy, tylko do odczytu. Dlaczego
   tym razem warto: wiersze replayu są z 2026-09-26, a od tego czasu
   `calibrate_from_cache.py` skleja zduplikowane listingi (10-01) i czyta
   strony ∪ indeks `sofa_listed_event` (8f186dca); kartki sztabu (8f186dca)
   poprawiły `outcome` 7296 wierszy replayu przez `regrade_settled.py`, ale
   ich `sample_mean` jest dalej ze starego kodu (wniosek z kodu,
   niezmierzony). **Jeśli `index_listing_events.py` jeszcze wypełnia
   indeks, replay zobaczy indeks w połowie** — poczekaj na jego koniec albo
   świadomie pomiń ten krok. Inny pisarz bazy (indeks, pętle CS2/shadow)
   czeka między partiami; skrypt wypisuje procesy z otwartą bazą.
3. **`fit`** — kopia bieżącego `config/` do `data/refit_<data>/config/`,
   potem `fit_constants.py --config-dir` i `fit_confidence.py --out` na tę
   kopię (`fit_confidence` przenosi `admitted_player_markets` z kopii).
   Exit 1 z `fit_constants` to normalny `PARTIAL` (`K_PRICE` `NOT_FITTED`).
   Sha256 żywego `config/` przed i po — zmiana = przerwanie.
   `fit_manifest.json` zapisuje, z czego i kiedy fitowano.
4. **`compare`** — `compare_report.md` + `.json` w katalogu roboczym: każda
   stała (wartość i status, `K_CENTRE.by_sport`), 20 baz ligowych o
   największym |Δ| i `half_match_coherence`, kubełki wiarygodności o
   największej zmianie korekty, krzywe `pooled` / `pooled_by_sport` /
   `by_market` (ruch `realised_lo95`, kubełki, które zniknęły — tam noga
   spada na pulę albo dostaje `NOT_CALIBRATED`), nowe `by_market_direction`,
   `by_class`, każda krzywa `player_*` z `n` i `realised` (pod decyzję
   `admitted_player_markets`), `fitted_from`. Potem **replay kuponu**: każdy
   dzień kopiowany (z czasami modyfikacji, jak `cp -p`) do
   `data/refit_<data>/replay/{old,new}/runs/sofa/<dzień>/`, CONFIDENCE
   i PDF puszczone z zegarem zamrożonym na `created_at_utc`
   prawdziwego artefaktu, raz na kopii starego configu, raz na nowym.
   Wynik fitu to różnica **old vs new** (nogi wypadłe, dodane, zmiana
   pewności); osobno „dryf kodu” — prawdziwy artefakt vs replay na starym
   configu. md5 prawdziwego dnia przed i po każdym etapie; zmiana = przerwanie
   (pętla `capture_closing.py` i logi są pominięte). Wynik rozliczonej nogi z
   `sofa_settled_row` jest **in-sample** — te dni są w ficie; to informacja,
   nigdy dowód. **SHEET nie jest powtarzany** bez `--with-sheet`: `p_bar`,
   korekta wiarygodności, priory ligowe i `K_CENTRE` działają w SHEET, więc
   bez tej flagi replay pokazuje tylko wpływ krzywych pewności na wiersze
   starego arkusza (z flagą: ~10 min na dzień przy pierwszym parsowaniu).
5. **`install --confirm`** — wymaga kompletnego `fit_manifest.json` (sha256
   plików roboczych = to, co zapisał fit) i backupu, którego sha256 zgadza
   się z obecnym `config/`. Kopiuje cztery pliki fitu atomowo
   (`bet.sofa.atomic`); `admitted_player_markets` bierze z **obecnego**
   `config/` (decyzja operatora wygrywa z fitem). Potem
   `pytest tests/sofa -q`; porażka = automatyczny powrót backupu. Na koniec
   drukuje komendę commita.
6. **`restore --confirm --backup <katalog>`** — `config/` z backupu, z
   weryfikacją sha256 przed i po.

**Poza tym narzędziem:** `fit_tennis_rating.py --cut`,
`fit_tennis_tier_baselines.py`, `measure_side_correlations.py`,
`fit_sport_confidence.py --before <d>` (krzywe sportów mierzonych) — osobne
fity, nie ruszane tutaj, każdy poza przebiegiem dnia (na kopii bazy, instalacja za zgodą operatora). Dopuszczenie propsa (`admitted_player_markets`) to
osobna, ręczna decyzja po przeczytaniu raportu.

### Kopie zapasowe bazy — reguła (od 2026-10-05)

Jedna kopia zapasowa bazy na bieżącą epokę refitu
(`data/backup_<epoka>/sofa.db`); `prepare_refit` wypisuje starsze kopie do
usunięcia, nigdy sam nie usuwa; kopia przez `cp -c` (klon APFS) tam, gdzie
się da. **Stan kodu 2026-10-05:** to jest reguła, nie zachowanie skryptu —
`prepare_refit.py backup --db` kopiuje dziś przez `shutil.copy2` i nie
wypisuje starszych kopii; wypisywanie i klon APFS są zaplanowane (plan
2026-10-05, część 7.4). Do tego czasu starsze kopie wskazuje i usuwa
człowiek, na decyzję operatora (tak było 2026-10-05: usunięte
`data/backup_2026-10-02/` i `data/backup_2026-10-03/`, została
`data/backup_2026-10-05/sofa.db`; 2026-10-19 operator usunął i ją, razem z
bazą replay `data/refit_2026-10-16b/` - pełnej kopii `data/sofa.db` na dysku
nie ma, została tylko baza replay `data/refit_2026-10-17/`).

### 7.6 Pliki i flagi pakietów modelowych (zainstalowane 2026-10-08 23:42Z, czynne od 2026-10-09 00:00Z; `CARDS_CORRELATION` czeka)

| plik / flaga | kto pisze | status |
|---|---|---|
| `config/sofa_count_dispersion.json` | `fit_count_dispersion.py --before <d> --cases <dir> [--write]` (bez `--write` tylko próba, nic nie zapisuje; alfa na (rynek, rozgrywki), `n`, metoda, ścieżka raportu dowodowego) | **czynny od 2026-10-09 00:00Z** (`COUNT_DISPERSION_FROM_UTC`; kopia sprzed instalacji: `config/backup_2026-10-09`); alfy dopasowane na historii, nigdy na naszych rozliczonych dniach; rynek bez wpisu zostaje przy dzisiejszym estymatorze, rozgrywki bez dość przypadków czytają alfę rynku |
| `config/sofa_engine_constants.json` `K_CENTRE.by_market` | `fit_constants.py` (przenosi klucz bez zmiany pozostałych) | czynny od `PER_MARKET_K_FROM_UTC` (2026-10-09 00:00Z) |
| `epochs.CARDS_CORRELATION_RHO` (+0,126) | stała w kodzie za przełącznikiem; `null` w `sofa_side_correlations.json` zostaje | bezczynna do `CARDS_CORRELATION_FROM_UTC` (`None`, czeka na operatora) |
| `config/tennis_rating.json` `tier_start` | `fit_tennis_rating.py --tier-start` (w refitcie na kopii, do katalogu stagingowego) | zainstalowany (V5, `lp_t` + `tier_start`); czytany od `TENNIS_SCOPED_TABLE_FROM_UTC` 2026-10-09 00:00Z; cecha `lp_t` nie wchodzi do domyślnego refitu |
| `calibrate_from_cache.py` / `prepare_refit.py rebuild-cache-rows` | flagi `--count-dispersion`, `--tennis-scoped-table`, `--cards-correlation`, `--per-market-k` | tylko replay na **kopii** bazy; zainstalowanie to osobna decyzja operatora (trzy pakiety zainstalowano 2026-10-08 23:42Z) |

`COUNT_DISPERSION` i `PER_MARKET_K` włączono **razem** (od 2026-10-09 00:00Z) (alfy dopasowano przy
K=15, K przy tych alfach); przy włączonym tylko jednym SHEET odmawia (kod 2,
`epochs.require_k_with_dispersion`). Konfig V5 tenisa (`lp_t` + `tier_start`)
zmienia `p` tenisa także przy wyłączonym przełączniku, więc zainstalowano go
razem z przełącznikiem; jego `tier_start` patrzy w przód w replayu (Elo na
cięciu), jak współczynniki.

Reguła (trzy z czterech pakietów włączone 2026-10-09 00:00Z; `CARDS_CORRELATION` nadal `None`): każdy z czterech pakietów włącza się wyłącznie parą (przełącznik +
refit krzywych odtworzony z jego flagą) i zawsze od następnego dnia 00:00Z,
chyba że operator poda dokładną godzinę. Raport ze staged refitu:
`docs/sofa/history/RAPORT_STAGED_REFIT_2026-10-08.md`.

### 7.7 Refit 2026-10-14 (piłka / tenis; zainstalowany 05:31Z, B15 od 05:45Z)

Krzywe, stałe silnika, bazy lig i niezawodność dopasowane na
`data/refit_2026-10-14/sofa_replay.db` (121,9 mln wierszy, ostatni rozliczony
dzień 2026-10-12; przed fitem usunięto z kopii 6 688 wierszy `sets_total`
z meczów best-of-five - błąd replayu, poprawka 953f4ae9), zainstalowane przez
`prepare_refit.py install` (testy `tests/sofa` przeszły; kopia
`config/backup_2026-10-15`). `K_CENTRE`: tenis 8, piłka 15. Zastępuje refit
z 2026-10-13 18:06Z (dzień 10-13 mieszany, kopia `config/backup_2026-10-14`,
raport `docs/sofa/history/RAPORT_REFIT_2026-10-13.md`). Dzień 10-14 nie był
jeszcze zbudowany - nie jest mieszany. Raport nocy:
`docs/sofa/history/RAPORT_NOC_2026-10-13_14.md`.

| plik / flaga | kto pisze | status |
|---|---|---|
| `prepare_refit.py rebuild-cache-rows` / `calibrate_from_cache.py` | flagi z 10-13 (`--football-rating --rated-scope --venue-prior --game-state --rating-weight --season-phase --tennis-set-ratings`, obok `--count-dispersion --per-market-k --cards-correlation --tennis-scoped-table`) plus `--opponent-correction` (B15), `--player-starts-only` (2e67dea3), `--derived cards_points,goals,corners,shots_on_target` | replay = estymator SHEET; nadal bez priorów tier / drabiny tenisa i bez meczów 851; próbki `games_total` / `games_won_for` best-of-five bez zakresu formatu (otwarte) |
| `config/sofa_game_state.json` | `fit_game_state.py` na żywym centrum (B2 + waga B14) | bety B1 ponownie dopasowane, zainstalowane 2026-10-13 20:57Z (df5323ea); `fouls_for` bez zmian |
| `epochs.SAMPLE_OPPONENT_CORRECTION_FROM_UTC` | przełącznik w kodzie | **włączony 2026-10-14 05:45Z** (stała zgoda audytu); działa od próbek z `opponent_id` (SAMPLES od wieczora 10-13) |
| `config/sofa_confidence_calibration.next.json` | - | **usunięty** przy instalacji: nowy fit sam ma krzywe zawodników ze startów (kopia w `config/backup_2026-10-15`) |
| `match_won_for` w `config/sofa_confidence_calibration.json` | `fit_tennis_winner_curve.merge` | od 2026-10-16 przenoszony przez sam `fit_confidence` (`fit_meta.carry_separately_fitted_curves`; wcześniej wklejany ręcznie po fitcie); `TENNIS_MATCH_WINNER` od 2026-10-14 00:00Z |
| krzywe łączników (`both_over_*`, `most_*`, `handicap_*`) | ten fit | dopasowane, **nieczytane**: `DERIVED_CURVES`, `CARDS_CORRELATION`, `DERIVED_SHEET_MARGINS` = `None` (`docs/sofa/evidence/derived_curves_2026-10-14.md`) |
| `config/sofa_sport_confidence_calibration.json` / `.next.json` | `fit_sport_confidence.py` | staged CS2 (B10) przeniesiony nad plik główny; nowy `.next.json` = to + koszykówka A7, `effective_from` 2026-10-14 (`MARKET_POSITIONED_LINES`); hokej / siatkówka / CS2 / zwykła koszykówka zmierzone, niezainstalowane |
| `config/sofa_sport_confidence_calibration.next.2026-10-24.json` | `fit_sport_confidence.py --sport hockey --before 2026-10-23 --league-rate-rule` (kopia bazy) | drugi plik staged z własną datą: dzień czyta plik staged z najpóźniejszym `effective_from` <= dzień (`sport_confidence.calibration_path_for`); 10-14..10-23 czytają `.next.json`, od 2026-10-24 ten plik - `.next.json` z sekcją hokeja przeliczoną 2026-10-23 (reszta sportów bez zmian); siatkówka zmierzona, niezainstalowana (`docs/sofa/history/REFIT_HOKEJ_SIATKOWKA_2026-10-23.md`) |
| `config/sofa_sport_confidence_calibration.next.2026-10-28.json` | `.next.2026-10-24.json` + przejście PAV (`sport_confidence.monotone_curve`) na krzywych koszykówki i CS2, bez refitu | czytany od 2026-10-28: krzywe koszykówki i CS2 monotoniczne w p (linie Superbetu: koszykówka log-loss -0.00012 [-0.00017, -0.00007], CS2 -0.00005 [-0.00009, -0.00001]); hokej i siatkówka bajt w bajt jak 10-24. Pełny refit sportów (PAV + efektywne n Kisha, R3 / R4) zmierzony, nie lepszy - niezainstalowany (`docs/sofa/history/PRZEGLAD_PEWNOSCI_2026-10-27.md`) |
| `config/sofa_sport_confidence_calibration.next.2026-11-06.json` | `.next.2026-10-28.json` + 15 kluczy okresów koszykówki z `fit_sport_confidence.py --sport basketball --before 2026-11-06 --bb-period-market-lines on` (kopia bazy z 2026-11-05) | czytany od 2026-11-06: krzywe połów i kwart koszykówki (suma, handicap, suma drużyny) dopasowane na liniach w pozycji rynku: suma i handicap meczu z Sofascore ÷ liczba okresów, ±2 pkt (`sport_confidence.period_position_lines`, przełącznik `BB_PERIOD_MARKET_LINES`), a nie w kwantylach modelu. Rozliczone linie Superbetu 10-18..11-04: >= 0,70 −14,1 → −0,0 pp, log-loss −0,021 [−0,025, −0,016]; większość nóg okresów przestaje się drukować. Reszta pliku bajt w bajt jak 10-28. Siatkówka z P13 (złoty set) zmierzona, gorsza, niezainstalowana (`docs/sofa/evidence/refit_replay_2026-11-05.md`) |
| `config/sofa_sport_confidence_calibration.next.2026-11-07.json` | `.next.2026-11-06.json` + 16 kluczy siatkówki z krzywych modelu wymian (`scripts/sofa/measure_volleyball_point_model.py --stage history`, krokowe przejście 2025-10-01..2026-09-28, `sport_confidence.fit_curves`, MIN_BUCKET 200) | czytany od 2026-11-07 (plik dnia); te same klucze siatkówki od 2026-11-06 17:30Z nakłada `config/sofa_volleyball_point_curves.json` (`epochs.VB_POINT_MODEL`, operator 2026-11-06): klucze zwycięzcy, handicapu i sumy punktów, handicapu setów, dokładnego wyniku, zwycięzcy seta, sumy punktów w secie i parzystości punktów (`sports.volleyball.vb_point_model_curves.keys`) opisują p modelu wymian, nie modelu wyniku. Reszta pliku bajt w bajt jak 11-06 (`docs/sofa/evidence/volleyball_point_model_2026-11-06.md`) |
| `config/sofa_volleyball_point_curves.json` | wyciąg 16 kluczy siatkówki z `.next.2026-11-07.json` (te same krzywe modelu wymian) | `sport_confidence.with_vb_point_curves` nakłada je na kalibrację dnia, gdy `epochs.VB_POINT_MODEL` jest włączony według dnia i zegara budowy (od 2026-11-06 17:30Z; 11-06 mieszany): w `run_sport_confidence.py`, `fit_line_evidence.py`, `verify_legs.py`; tylko klucze modelu wymian, reszta kalibracji dnia bez zmian |
| `config/sofa_vb_set1_match_curves.json` | krzywe `set1_match` SAME i SPLIT rynku „1.Set/Mecz” (Superbet 230059): krokowe przejście modelu wymian po historii 2025-10-01..2026-09-28 (`scripts/sofa/fit_vb_set1_match_curves.py` na kopii bazy, `sport_confidence.fit_curves`, MIN_BUCKET 200; odłożona próba 2026-09-29..11-20 w pliku, `vb_set1_match_curves.holdout`) | `sport_confidence.with_vb_point_curves` nakłada je na kalibrację dnia tylko, gdy `epochs.VB_SET1_MATCH` jest włączony według dnia i zegara budowy (od 2026-11-22 00:00Z), po kluczach modelu wymian; nigdy nie dopisywane do `sofa_volleyball_point_curves.json` (czytają go zbudowane dni od 11-06); `--forward` tego skryptu ocenia `T-VB-SET1-MATCH-calibration` |
| `config/sofa_tennis_handicap_point_curves.json` | `scripts/sofa/measure_tennis_handicap_point_model.py` (krokowe przejście modelu punktowego 2026-01-01..10-20, 53 235 meczów, format `fit_confidence`) | czytany od 2026-11-06 17:30Z (zegar budowy; 11-06 mieszany) pod `epochs.TENNIS_HANDICAP_POINT_MODEL` (`tennis_point_curves.for_day`, tylko gdy wiersze tenisa arkusza mają znacznik): krzywe `handicap_games_won_set1/2` (i klasa `tennis_women`) ZASTĘPUJĄ zainstalowane; `handicap_games` celowo nie ma (nie przeszedł reguły kalibracji). Backfill dowodów z linii: `data/line_evidence/tennis_handicap_point_model_p.json.gz` (`fit_tennis_point_curves.py --handicap --backfill-out`) |

Próba na sucho (artefakty poranka 10-13, przełączniki dnia 10-14, nowe
krzywe): drukowane single 1323 -> 1296; piłka / tenis stabilne (pewność
wspólnych nóg +0,04 pp średnio, 0,3 pp w wartości bezwzględnej); koszykówka -
sumy / handicapy / sumy drużyny 0 (A7); hokej i CS2 bez zmian; B15 nie
skorygował żadnego wiersza (stare próbki bez `opponent_id`). Line evidence
trzeba przeliczyć na nowych krzywych (`refresh_line_evidence.py`) po
rozliczeniu 10-13. `data/refit_2026-10-14/sofa_replay.db` to baza, z której
dopasowano zainstalowane krzywe - zachować; `data/refit_2026-10-13/sofa_replay.db`
(53 GB) już nie (operator może usunąć).

### 7.8 Krzywe nowych rynków (zainstalowane 2026-10-15 00:17Z)

Zgoda operatora 2026-10-14 („zbudować krzywe dla tych wszystkich rynków”);
przed budową 10-15, więc dzień nie jest mieszany (grupa ledgera „od 10-15”).
Instalacja: `scripts/sofa/install_new_market_curves.py --dir
data/refit_new_markets_2026-10-15 --confirm` (testy `tests/sofa` przeszły;
kopia `config/backup_2026-10-15_new_markets/` – trzy pliki kalibracji
poniżej). Przyjęte tylko klucze, które przeszły **jednostronną bramkę
holdoutu** (`scripts/sofa/new_market_gate.py`: fit przed 2026-09-01, ocena
na 09-01..10-13; przy krzywej >= 0,70 n >= 300 i zrealizowane − krzywa >=
−2 pp – odpada tylko zawyżenie; każdy klucz „12” odrzucony z zasady).
Cel sportowy (`sofa_sport_confidence_calibration.json`): instalator scala
krzywe do pliku zainstalowanego, `.next.json` **i każdego** pliku z datą
`.next.<YYYY-MM-DD>.json` (`target_files`, od 2026-10-23 – wcześniej dni od
10-24, czytające plik z datą, nie dostałyby nowych krzywych; audyt pokrycia
2026-10-23, `docs/sofa/history/AUDYT_POKRYCIA_2026-10-23.md`). Konflikt w
którymkolwiek pliku odmawia całej instalacji.

| plik | co dopisano | pochodzenie |
|---|---|---|
| `config/sofa_confidence_calibration.json` | `player_left_foot_shots_for` / `player_right_foot_shots_for` OVER, `double_chance` OVER (+ `women:`), `first_goal` OVER, `penalties_total` / `red_cards_total` UNDER, `set1_won_for` / `set2_won_for` OVER i UNDER, `set_score` OVER (każdy + `tennis_women:`), `draw_no_bet` OVER / UNDER (+ `season_early:` i `women:` OVER) | mapa `new_market_curves_fitted_from` na górze pliku, wpis na klucz (skrypt fitu, baza / historia, `before`, okno holdoutu, reguła bramki) |
| `config/sofa_sport_confidence_calibration.json` i `.next.json` | hokej `double_chance` / `period_double_chance` TEAM, koszykówka `double_chance` TEAM, siatkówka `team_sets_exact` NO / `team_wins_set` YES, CS2 `rounds_handicap` TEAM, `rounds_total` OVER, `team_rounds` OVER (CS2 mimo ostrzeżenia z linii Superbetu, `T-CS2-SERIES-ROUNDS-superbet`) | jw. |

Każdy inny nowy klucz (1X2, „12”, strzały spoza pola / głową / celne,
kartki i karne OVER, połowy i kwarty koszykówki, `sets_count` siatkówki)
krzywej nie ma: `NO_LINE_EVIDENCE` do 50 rozliczonych linii / 15 meczów w
kubełku. Raport: `docs/sofa/history/RAPORT_KRZYWE_NOWE_RYNKI_2026-10-15.md`;
dowody: `docs/sofa/evidence/new_market_curves_2026-10-15.md`.

### 7.9 Krzywe rynków „lub” / handicap / DC & gole i `set_score_not` (zainstalowane 2026-10-16, czytane od 2026-10-16 07:46Z)

Fit `scripts/sofa/fit_score_market_curves.py` na wierszach, które już
zapisały fity 1X2/DNB (księga z siłą pucharów,
`data/refit_new_markets_2026-10-16_cup/football_result_1x2_dnb/rows.csv.gz`)
i setów tenisa (`data/refit_new_markets_2026-10-15/tennis_sets/rows.csv`) –
bez replayu. Bramka jednostronna (`new_market_gate`) + żaden wycinek z
n >= 300 nie zawyża o więcej niż 2 pp. Wynik w
`data/refit_new_markets_2026-10-17/`; instalacja `install_new_market_curves.py
--dir data/refit_new_markets_2026-10-17 --confirm` (grupy
`football_score_markets`, `tennis_set_complements`; kopia
`config/backup_2026-10-17_score_markets/`; `tests/sofa` przeszły).

| plik | co dopisano |
|---|---|
| `config/sofa_confidence_calibration.json` | 133 krzywe wycinków piłki `<rynek>@<podmiot>@<linia>|OVER` (bez klasy 50, `season_early:` 40, `women:` 43) oraz `set_score_not|OVER` i `tennis_women:set_score_not|OVER`; każdy klucz w `new_market_curves_fitted_from` |

**Refit nie gubi krzywych dopasowanych osobno** (od 2026-10-16):
`fit_confidence.py` przenosi z poprzedniego pliku każdy klucz z
`new_market_curves_fitted_from` i `match_won_for`
(`fit_meta.carry_separately_fitted_curves`), a `fit_sport_confidence.py`
klucze nowych rynków sportu (`fit_meta.carry_sport_new_market_curves`); klucz,
który refit dopasował sam, nigdy nie jest nadpisywany. Wcześniej każdy refit
musiał je przenosić ręcznie (`data/refit_2026-10-16/carry_over.py`).
Wyjątek (audyt 2026-10-21 D6, `fit_meta.PRIOR_WINS_GROUPS`): grupy
`card_halves`, `player_props_v2`, `shot_detail` (bez `requires_replay_flags`)
mają p z estymatora, którego replay nie uruchamia, i weszły po jednostronnej
bramce holdout - ich zainstalowana krzywa **zawsze wygrywa** z krzywą, którą
refit zbudowałby sam (z wierszy zawodnika replayu z próbki albo z samych
wierszy SETTLE na żywo, bez bramki); test
`tests/sofa/test_refit_keeps_gated_separate_curves.py`.

**Strażnik przełączników replayu** (audyt 2026-10-21 D4 / D5):
`prepare_refit.py rebuild-cache-rows` przekazuje `--closeness-stretch` i
`--player-coverage` do `calibrate_from_cache.py` i zapisuje je w
`fitted_from.replay_rules.flags`. `install` odmawia, gdy przełącznik
odtwarzalny (`REPLAYABLE_SWITCHES`: `FOOTBALL_CLOSENESS_STRETCH`,
`FOOTBALL_PLAYER_COVERAGE`, ..., od 2026-11-10 `CARDS_CLOSENESS_OFF` z flagą
`--cards-closeness-off`) jest włączony teraz lub w dniu po instalacji, a
replay nie miał jego flagi; furtka jawna:
`install --allow-missing-replay-flag=--player-coverage` (powtarzana per
flaga, zapisana w `install_manifest.json`). Przełączniki, których replay nie
umie odtworzyć (`FOOTBALL_REFEREE`, `FOOTBALL_PLAYER_SHARE`), dają tylko
`WARNING` z listą rynków (`markets` z `sofa_referee_effect.json` /
`sofa_player_share.json`), których krzywe będą dopasowane na centrach bez
nich (`replay_switch_warnings` w manifeście). Tak samo przełączniki audytu
pokrycia 2026-10-23 (`UNREPLAYED_AUDIT_SWITCHES`): instalacja przy włączonych
P1 / P3 (piłka) / P5 / P14 ostrzega - `calibrate_from_cache` żadnego z nich
nie odtwarza; `fit_sport_confidence.py` ostrzega dla P7 (CS2) i P13
(siatkówka) i zapisuje `fitted_from.unreplayed_switches`. Nigdy nie odmawia.

### 7.10 Krzywe rynków serwisowych tenisa (dopasowane 2026-10-17, **niezainstalowane**)

`scripts/sofa/fit_tennis_serve_curves.py --before 2026-10-17 --out-dir
data/refit_tennis_serve_2026-10-17` - replay samego tenisa z bazy na żywo
tylko do odczytu (bez kopii 45 GB: wiersze nie są zapisywane do bazy), z
zakresem próbki SAMPLES, korektą asów (`--tennis-aces-opponent`) i rynkami
serwisowymi, których replay wcześniej nie czytał (`--tennis-serve-markets`:
asy / PB w secie, asy + PB w meczu i w secie). Krzywe jak `fit_confidence`
(z klasami), jednostronna bramka holdout nowych rynków (fit przed 09-01,
ocena 09-01..10-16): przechodzą wszystkie klucze mężczyzn poza
`serve_points_total|OVER`. Na liniach Superbetu
(`scripts/sofa/measure_tennis_serve_market_line.py`) drukowałyby jednak nogi
o 20-30 pp poniżej pewności - **nie instalować** przed zaliczeniem
`T-TENNIS-SERVE-MARKET-LINE`.

Instalacja (gdy sprawdzian przejdzie i operator da zgodę):
`install_new_market_curves.py --dir data/refit_tennis_serve_2026-10-17
--confirm` - grupa `tennis_serve` **zastępuje** wszystkie krzywe swoich
rynków (`replace_markets`: by_market, by_market_direction,
thin_by_market_direction, także w klasach) zamiast odmawiać; rynek, którego
kierunek oblał bramkę, zostaje przy starych krzywych w całości (wyjątek:
kierunek, który nigdy nie dochodzi do 0,70, na rynku odmawianym bez krzywej -
`AWAITING_OWN_CURVE` / `TENNIS_PER_SET`). Każdy zapisany klucz niesie
`requires_replay_flags`; `prepare_refit.py install` odmówi refitu, którego
replay tych flag nie miał (`dropped_replay_rules`) - inaczej refit
nadpisałby krzywe krzywymi starego centrum. Odwrotnie: dopóki krzywe nie są
zainstalowane, **żaden refit nie dostaje** `--tennis-serve-markets` /
`--tennis-aces-opponent` (`fit_confidence` zbudowałby te krzywe sam).

### 7.11 Krzywe per linia (zainstalowane 2026-10-18 12:04Z, czytane od 2026-10-18 12:48Z - 10-18 mieszany)

`config/sofa_line_curves.json` - lista 33 kluczy `<rynek>|<KIER>` piłki
(lista operatora: zmiana zmienia druk), wybrana przez
`scripts/sofa/measure_line_curves.py --db data/refit_2026-10-17/sofa_replay.db`
(trening 2025-07..2026-03, test 2026-04..10-12, linie Superbetu 10-09..10-17;
klucz trafia na listę tylko z log-loss przy p >= 0,70 lepszym niż krzywa
wspólna i przedziałem poniżej zera). `fit_confidence.py` pisze dla nich
`by_market_direction_line` przy **każdym** pełnym fitcie (refit odtwarza
sekcję sam) oraz `line_curves_fitted_from`; sam ten fragment:
`fit_confidence.py --db-path <kopia replayu> --out <kopia zainstalowanego
pliku> --line-curves-only` (pozostałe klucze bajt w bajt), potem
`install_line_curves.py --staged <plik> --confirm` (bierze tylko sekcję,
odmawia pliku różnego gdzie indziej albo obok `.next.json`, kopia zapasowa,
`tests/sofa`, przywrócenie po błędzie). Instalacja 2026-10-18: 33 klucze, 371
linii, 119 mln wierszy, kopia `config/backup_2026-10-18_line_curves/`,
roboczy plik `data/refit_line_curves_2026-10-18/`.
