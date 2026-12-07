# Katalog skryptów sofa (z commands.md)

Skróty efektów: RO tylko odczyt, WA artefakty runs/sofa, DB data/sofa.db, BR most Sofascore, SB Superbet HTTP, CPN zmienia kupon/PDF, CFG config/*.json, LONG długo, MEM ciężka pamięć. `*` = wymagany argument, `+` = powtarzalny. by_hand: ok / debug_only / conditional / needs_care / needs_operator_go / forbidden_normally.


## The day

| skrypt | co to robi | argumenty | efekty | ręcznie | czas | log |
|---|---|---|---|---|---|---|
| `ensure_bridge.py` | Podnosi most Sofascore (serwer + okna Chrome przez launch_bridge_browser.py), jeśli nie działa, i ocenia go; zawsze pierwszy krok dnia. | --windows:int | BR | ok | sekundy-minuty (czeka na /health) | runs/sofa/bridge_server.log (serwer mostu) |
| `check_bridge.py` | Sama ocena mostu: serwer nasłuchuje, karta odpytuje, realne zapytanie 200, przepustowość serii. |  | BR RO | ok | sekundy |  |
| `run_pipeline.py` | Cały dzień (BOARD→RESOLVE→OFFER→SAMPLES→OFFER→SHEET→COUPON) albo jeden etap (--only) / wznowienie (--from-stage). | --date:date, --only:str, --from-stage:choice, --stop-on-failure:bool, --continue-on-failure:bool, --run-id:str | WA DB BR SB LONG MEM (częśc. wnioskowane) | conditional | SHEET ~10 min przy zmienionych listingach, ~30 s w przebudowie (nie zabijać cichego SHEET); pełny dzień: godziny czasu mostu |  |
| `rebuild_day.py` | JEDYNA przebudowa kuponu z artefaktów: odświeża stare ceny, SPORT_IDENTITY, SHEET gdy trzeba, FIXTURE_CHECK..PDF i audyty. | --date:date, --dry-run:bool, --skip-audits:bool | WA DB BR SB CPN LONG (częśc. wnioskowane) | ok | minuty-dziesiątki minut (zależnie od planu) | runs/sofa/<d>/rebuild_<YYYYMMDDTHHMMSSZ>.log |
| `day_status.py` | Jeden raport stanu dnia (OK/WARN/BROKEN), bez sieci; exit 0/1 WARN/2 zepsute. | --date*:date, --clv-from:date, --runs-dir:path, --now:datetime ISO (UTC) | RO | ok | sekundy |  |
| `shadow_daily.py` | Pętla dnia hokej/koszykówka/siatkówka: snapshoty SHADOW + SPORT_IDENTITY dla D i D+1, rano rozliczenie D, D-1, D-2; z --chain startuje następny dzień. | --date*:date, --interval-min:int, --snapshots-until:time HH:MM, --settle-at:time HH:MM, --chain:bool | WA DB BR SB LONG (częśc. wnioskowane) | conditional | cały dzień do D+1 ~05:15Z; krok > 6 h zabijany (STEP_TIMEOUT_S) | runs/sofa/shadow/daily_<d>.log (przekierowanie nohup; łańcuch pisze daily_<d+1>.log) |
| `cs2_daily.py` | Pętla dnia CS2: snapshoty co 30 min, potem rozliczenie, backfill i audyt następnego ranka; startuje capture_closing. | --date*:date, --interval-min:int, --snapshots-until:time HH:MM, --settle-at:time HH:MM, --backfill-minutes:float, --chain:bool | WA DB BR SB LONG (częśc. wnioskowane) | conditional | cały dzień do następnego ranka; krok > 6 h zabijany | runs/sofa/cs2/daily_<d>.log (nohup; łańcuch: daily_<d+1>.log) |
| `capture_closing.py` | Zapisuje ceny zamknięcia Superbetu każdej drukowanej nogi (closing.jsonl); z --loop działa do końca dnia. | --date*:date, --loop:bool | WA SB LONG | forbidden_normally | pętla przez dzień; kończy po 12 nieudanych przebiegach | runs/sofa/<d>/capture_closing.log |
| `run_boosts.py` | Snapshot boostów Superbetu na dzień (10_boosts.json) - nie kupon; exit 2 przy otwartym bezpieczniku. | --date*:date | WA SB | ok | sekundy-minuty |  |
| `read_set.py` | Buduje zestaw do czytania analityków (C3) per sport w runs/sofa/<d>/read_set/, z dossier, h2h i składami (most). | --date*:date, --buffer:int, --unread:bool, --split:int, --runs-dir:path, --out-dir:path, --db-path:path, --no-dossier:bool, --no-h2h:bool, --no-lineups:bool, --no-forecast:bool, --event-ids:str, --dossier-dir:path, --stat-section:bool, --max-matches:int | WA BR DB (częśc. wnioskowane) | conditional | minuty (zależnie od liczby meczów) |  |
| `window_reads.py` | Dopisuje najlepsze mecze okna godzinowego (czas lokalny) do read_requests.json jako prośby o czytanie całego meczu; exit 1 = brak w oknie. | --date*:date, --start-from*:time HH:MM, --start-to*:time HH:MM, --top:int, --dry-run:bool, --runs-dir:path | WA | conditional | sekundy |  |
| `check_analyst_report.py` | Kontrola głębokości raportu analityka/weryfikatora (Kontekst web, dossier, KEEP, źródła usunięć); exit 1 = przepisać. | --report*:+path, --date:date, --runs-dir:path, --read-set:+path | RO | ok | sekundy |  |
| `merge_reads.py` | Scala bloki json (vetoes/reads) z raportu do vetoes.json / reads.json (--slip: *_slip.json); exit 2 = odrzucony, nic nie zapisano. | --date*:date, --report*:+path, --author:choice, --runs-dir:path, --dry-run:bool, --slip:bool, --read-set:+path | WA | ok | sekundy |  |
| `verify_legs.py` | Deterministyczny przegląd defektów nóg (wiersz arkusza, strona, próbka, zegary, tożsamość, cena na żywo); exit 1 = znaleziska. | --date*:date, --all:bool, --live:bool, --limit-fixtures:int, --out-dir:path, --runs-dir:path | RO SB | ok | sekundy; --live dłużej | wyniki w --out-dir (domyślnie $TMPDIR/sofa_verify_<d>/verify_legs.jsonl) |

## Single stages (rebuild_day.py runs them in order; by hand only to debug)

| skrypt | co to robi | argumenty | efekty | ręcznie | czas | log |
|---|---|---|---|---|---|---|
| `run_fixture_check.py` | FIXTURE_CHECK: świeże starty/statusy drukowanych meczów z /event -> fixture_status.json. | --date*:date, --max-candidates:int | WA DB BR | debug_only | minuty |  |
| `run_confidence.py` | CONFIDENCE: pewność nóg piłki/tenisa i buildery -> 08_confidence.json. | --date*:date, --runs-dir:path, --calibration:path | WA | debug_only | minuty |  |
| `refresh_stakes_listings.py` | STAKES_LISTINGS: listingi drużyn narodowych grup (ostatnia/następna strona) dla flag stawki; brak meczów narodowych = 0 zapytań. | --date*:date, --dry-run:bool | DB BR | debug_only | sekundy-minuty |  |
| `run_sport_identity.py` | SPORT_IDENTITY: przypina Sofascore id każdego wydarzenia hokej/kosz/siatka/CS2 przed startem -> sport_fixtures.json. | --date*:date, --sport:+choice, --if-snapshot:bool | WA DB BR | debug_only | minuty |  |
| `run_sport_confidence.py` | SPORT_CONFIDENCE: pewność nóg sportów mierzonych -> 08_confidence_sports.json. | --date*:date | WA | debug_only | minuty |  |
| `build_coupon.py` | COUPON_ASSEMBLY: składa jeden kupon -> 11_coupon.json; exit 1 bez 08_confidence_sports.json. | --date*:date, --runs-dir:path | WA CPN | debug_only | sekundy |  |
| `build_coupon_pdf.py` | Renderuje KUPON_<d>.pdf + .html z 11_coupon.json, zapisuje rekord druku i kopię do iCloud. | --date*:date, --runs-dir:path, --out:path, --with-results:bool | WA CPN | debug_only | sekundy-minuty |  |
| `build_coupon_html.py` | Tylko widok HTML kuponu (+ kopia iCloud), bez nowego rekordu druku; dzień zakończony zachowuje wyniki. | --date*:date, --runs-dir:path | WA CPN | debug_only | sekundy |  |
| `build_analyses.py` | Odbudowuje analyses.json (sekcje meczów) z raportów dnia; potem build_coupon_html.py. | --date*:date, --runs-dir:path, --dry-run:bool | WA | debug_only | sekundy |  |
| `audit_coupon.py` | Audyt starego selektora VALUE (06_coupon.json): struktura, arytmetyka, antyselekcja - nie kupon. | --date*:date | RO | ok | sekundy |  |
| `audit_variants.py` | Weryfikuje 11_coupon.json względem źródeł na dysku: C1-C3, U1-U3. | --date*:date | RO | ok | sekundy |  |

## Settle and record

| skrypt | co to robi | argumenty | efekty | ręcznie | czas | log |
|---|---|---|---|---|---|---|
| `settle_cs2.py` | CS2_SETTLE: rozlicza snapshoty CS2 wg danych map Sofascore; tryb --sweep-from/--sweep-to = ponowne rozliczenie; --attach-series-only-model offline (P12). | --date:date, --sweep-from:date, --sweep-to:date, --kickoff-before:datetime ISO (UTC), --identity-only:bool, --attach-series-only-model:bool, --dry-run:bool | WA DB BR (częśc. wnioskowane) | conditional | minuty | runs/sofa/cs2/<d>/settled.json (artefakt) |
| `settle_shadow.py` | SHADOW_SETTLE: rozlicza snapshoty hokej/kosz/siatka; z --kickoff-before późne mecze dnia D. | --date:date, --sweep-from:date, --sweep-to:date, --sport:+choice, --kickoff-before:datetime ISO (UTC), --identity-only:bool | WA DB BR | conditional | minuty |  |
| `refresh_sport_history.py` | Dociąga zakończone mecze sportów mierzonych do historii (most); --both-sides-only offline. | --days:int, --sport:+choice, --min-age-h:float, --max-minutes:float, --dry-run:bool, --both-sides-only:bool | DB BR LONG | ok | do --max-minutes (domyślnie 7) |  |
| `refresh_line_evidence.py` | Poranny refit dowodów linii: historia sportów (most), wiersze sportów, fit_line_evidence, fit_settleability --dated; nie dotyka krzywych. | --before*:date, --dry-run:bool, --skip-sport-rows:bool, --skip-history:bool | CFG DB BR LONG MEM (częśc. wnioskowane) | conditional | ~15-20 min (fity sportów równolegle) |  |
| `resettle_sweep.py` | Ponownie rozlicza ostatnie dni z nierozliczonymi drukowanymi nogami (statystyki domykane po dniach) i uruchamia regrade_settled --apply. | --from:date, --to:date, --include-day:+date, --dry-run:bool | DB WA BR LONG | ok | minuty-dziesiątki minut |  |
| `audit_settle_identity.py` | Czy każdy rozliczony mecz to ten, za który się podaje? Offline; exit 1 przy znalezisku. | --from*:date, --to*:date, --sport:choice | RO | ok | sekundy |  |
| `record_results.py` | Ledger dnia (runs/sofa/ledger/results.jsonl) i oznaczenie KUPON pdf/html wynikami; exit 1 = MISMATCH. | --date:date, --from:date, --to:date, --no-mark:bool | WA CPN | ok | sekundy-minuty |  |
| `mark_coupon_results.py` | 13_results.json + KUPON pokolorowany wynikami; offline. | --date:date, --from:date, --to:date, --force:bool, --no-render:bool | WA CPN | ok | sekundy |  |
| `audit_ledger.py` | Czyta ledger wg grup epok, nigdy nie łączy; exit 1 przy MISMATCH. | --from*:date, --to*:date, --variant:str | RO | ok | sekundy |  |
| `regrade_settled.py` | Ponowna ocena rozliczonych wierszy po ponownym pobraniu danych meczu (moved-void, players, cards-bench, player-not-started, extra-time...); domyślnie dry run. | --apply:bool, --dry-run:bool, --match-tiebreak:bool, --cards-staff:bool, --cards-bench:bool, --players:bool, --moved-void:bool, --player-not-started:bool, --extra-time:bool, --from:date, --to:date | DB WA | needs_care | minuty |  |
| `repair_half_regrades.py` | Cofa przeoceny zrobione na przepisanej przez Sofascore pierwszej połowie (2026-11-24); domyślnie dry run. | --dry-run:bool, --apply:bool | DB WA | needs_care | minuty |  |
| `audit_shadow.py` | Audyt rozliczeń sportów mierzonych (pokrycie, cena) w zakresie dat. | --from*:date, --to*:date, --sport:+choice | RO | ok | sekundy |  |
| `audit_cs2.py` | Audyt pomiaru CS2 (pokrycie, cena) w zakresie dat. | --from:date, --to:date, --history:bool | RO | ok | sekundy |  |
| `audit_clv.py` | CLV drukowanych nóg na grupę, nigdy łącznie. | --from*:date, --to*:date, --runs-dir:path | RO | ok | sekundy |  |
| `measure_price_edge.py` | Testy przewagi cenowej / CLV z 2026-11-20 (komórki, siatkówka) - forward lub zamrożony przebieg. | --runs:str, --out-dir:path, --forward:choice, --from:date, --to:date | RO WA | ok | minuty |  |
| `audit_boosts.py` | Czy boosty Superbetu wchodziły tak często, jak wymagała ich cena (audyt). | --from*:date, --to*:date, --out:path | RO | ok | sekundy |  |
| `audit_niches.py` | Skaner nisz: czy cena Superbetu myli się w jakiejś lidze (poza próbą) - dowód, nigdy lista zakładów. | --from*:date, --to*:date, --min-matches:int, --min-train-days:int, --json:path, --out:path, --db-path:path, --runs-dir:path, --no-cache-describe:bool | RO WA | ok | minuty |  |
| `purge_entity_alias.py` | Usuwa błędnie zweryfikowany alias drużyny z sofa_entity; --list-suspects pokazuje podejrzane. | --sport:str, --query-key:str, --sofascore-id:int, --dry-run:bool, --list-suspects:bool, --db:path | DB | needs_care | sekundy |  |
| `backfill_entity_map.py` | Uczy mapę encji ze wszystkich dni na dysku (K1); --reteach według obecnej reguły. | --dry-run:bool, --reteach:bool, --db-path:path, --runs-dir:path | DB | needs_care | sekundy-minuty |  |
| `report_entity_queue.py` | Kolejka NEEDS_ALIAS mapy encji -> runs/sofa/<d>/entity_queue.md; bez sieci. | --date*:date, --limit:int, --db-path:path | WA | ok | sekundy |  |

## Refit (on a copy of the DB; install only with the operator's go)

| skrypt | co to robi | argumenty | efekty | ręcznie | czas | log |
|---|---|---|---|---|---|---|
| `prepare_refit.py` | Sterownik refitu krok po kroku: backup, rebuild-cache-rows (replay), fit, compare, install (testy, przywraca przy porażce), restore, all-prep. | --date:date, --config-dir:path, --db-path:path, --runs-dir:path, --scratch:path, [backup] --db:path, [rebuild-cache-rows] --dry-run:bool, [rebuild-cache-rows] --confirm:bool, [rebuild-cache-rows] --chunk:int, [rebuild-cache-rows] --without-db-backup:bool, [rebuild-cache-rows] --allow-other-holders:bool, [rebuild-cache-rows] --calibrate-out:path, [rebuild-cache-rows] --with-halves:bool, [rebuild-cache-rows] --player-s … (pełna lista w JSONL) | CFG DB LONG MEM | needs_operator_go | rebuild-cache-rows: godziny | <scratch>/fit.log, <scratch>/replay.log (scratch w data/refit_<d>/) |
| `calibrate_from_cache.py` | Replay cache: kalibracja modelu z historii bez sieci i cen (wiersze kalibracji w DB). | --db-path:path, --out:path, --runs-dir:path, --halves:choice, --players:choice, --player-starts-only:bool, --awarded-excluded:bool, --player-coverage:bool, --derived:str, --tennis-rating:choice, --tennis-scoped-table:bool, --count-dispersion:str (optional value; bare flag = const), --cards-correlation:bool, --per-market-k:bool, --football-rating:bool, --rated-scope:bool, --venue-prior:bool, --game-state:str (optional … (pełna lista w JSONL) | DB LONG MEM | needs_operator_go | godziny |  |
| `fit_confidence.py` | Dopasowuje krzywe pewności (by_class / per-line) z replayu. | --db-path:path, --out:path, --classes-only:bool, --line-curves-only:bool | CFG | needs_operator_go | minuty |  |
| `install_line_curves.py` | Instaluje tylko krzywe per linia (by_market_direction_line) ze staged pliku; backup, testy, przywrócenie przy porażce. | --staged*:path, --target:path, --dry-run:bool, --confirm:bool, --backup-dir:path, --tests:str | CFG | needs_operator_go | minuty (testy tests/sofa) |  |
| `fit_tennis_serve_curves.py` | Krzywe rynków serwisowych tenisa - tylko staged, NIE instalowane. | --db-path:path, --before*:date, --gate-cut:date, --out-dir*:path, --played-cache:path | WA MEM LONG | needs_operator_go | długo (replay) |  |
| `fit_score_market_curves.py` | Krzywe rynków wynikowych piłki + set_score_not tenisa, z bramką holdout - staged. | --out-dir*:path, --football-rows*:path, --tennis-rows*:path, --holdout-from:date, --holdout-to:date, --before:date, --result-config:path, --only:choice, --schedule-term:bool | WA | needs_operator_go | minuty |  |
| `install_new_market_curves.py` | Instaluje staged krzywe nowych rynków (plik zainstalowany + .next.json + każdy .next.<d>.json). | --dir*:path, --dry-run:bool, --confirm:bool, --config-dir:path, --backup-dir:path, --test-cmd:str, --test-cwd:str | CFG | needs_operator_go | minuty (testy) |  |
| `fit_sport_confidence.py` | Krzywe pewności hokej/kosz/siatka/CS2 bez cen; z --dry-run --rows-out tylko wiersze Superbetu dla dowodów linii. | --sport:choice, --before:date, --tables:bool, --dry-run:bool, --holdout-days:int, --bb-overtime:bool, --league-rate-rule:bool, --league-season-restart:bool, --bb-pace:bool, --bb-pace-level:bool, --hk-shots:choice, --hk-empty-net:bool, --vb-set-length:bool, --vb-set-history:bool, --cs2-team-rounds-race:bool, --bb-period-market-lines:choice, --market-lines:str, --no-effective-n:bool, --no-monotone:bool, --cs2-burn-in-d … (pełna lista w JSONL) | CFG LONG MEM | needs_operator_go | ~15 min na sport |  |
| `fit_settleability.py` | Komórki (rozgrywki, rodzina rynku) odrzucane NOT_SETTLEABLE -> config/sofa_settleability[.<d>].json. | --before*:date, --from:date, --horizon-days:int, --min-legs:int, --max-unsettled-lower:float, --out:path, --dry-run:bool, --dated:bool, --force:bool, --no-carry:bool | CFG | conditional | sekundy-minuty |  |
| `fit_player_model.py` | Stałe modelu graczy (kosz/hokej) z historii; --effective-from tworzy staged plik .next.<d>.json. | --out*:path, --report:path, --cut:date, --db:path, --runs-dir:path, --procs:int, --rounds:int, --player-team-from-side:bool, --any-team:bool, --sport:choice, --effective-from:date | CFG LONG MEM | needs_operator_go | długo (wieloprocesowo) |  |
| `fit_line_evidence.py` | Dopasowuje config/sofa_superbet_line_evidence.json z rozliczonych linii Superbetu. | --before*:date, --sport-rows-dir:path, --dry-run:bool, --out:path, --derived-curves:bool, --sport-calibration:path, --schedule-term-backfill:str | CFG | conditional | minuty |  |
| `fit_count_dispersion.py` | Dyspersja liczników piłki (config/sofa_count_dispersion.json); bez --write dry run. | --before*:date, --cases:path, --db:path, --out:path, --evidence-json:path, --awarded-excluded:bool, --markets:str, --write:bool, --dry-run:bool | CFG MEM | needs_operator_go | minuty |  |
| `measure_calibration.py` | Drukowana pewność vs zrealizowany odsetek per krzywa/sport/wariant; PASS n>=300 i |luka|<=2 pp. | --from*:date, --to*:date, --epoch:choice, --runs-dir:path, --db:path, --out-dir:path, --write-config:bool, --before:date, --config:path | RO CFG | conditional | sekundy-minuty |  |
| `find_women_competitions.py` | Kandydaci rozgrywek kobiecych z listingów. | --db-path:path, --out:path | CFG | needs_care | sekundy-minuty |  |
| `find_friendly_competitions.py` | Kandydaci rozgrywek towarzyskich z cache; decyduje człowiek. | --db:path, --max-span-days:int, --max-team-matches:int, --out:path | RO | ok | sekundy |  |

## History backfill (bridge; short chunks, resumable)

| skrypt | co to robi | argumenty | efekty | ręcznie | czas | log |
|---|---|---|---|---|---|---|
| `backfill_listings.py` | Pogłębia listingi drużyn/graczy do --days historii (most, krótkie porcje, wznawialne). | --sport:choice, --days:int, --recent-days:int, --limit:int, --max-minutes:float, --dry-run:bool, --seed-file:path, --seed-before:date | DB BR LONG MEM | conditional | --max-minutes (zwykle 7) |  |
| `backfill_event_stats.py` | Statystyki/incydenty zakończonych meczów (piłka/tenis/sporty); --incidents-only dla piłki. | --days:int, --limit:int, --dry-run:bool, --sport:choice, --max-minutes:float, --board-days:int, --competitions:int list (nargs +), --with-lineups:bool, --incidents-only:bool | DB BR LONG MEM | conditional | --max-minutes (7-8) |  |
| `backfill_football_lineups.py` | Statystyki zawodników piłki (/lineups) dla lig z rynkami graczy. | --days:int, --limit:int, --dry-run:bool, --max-minutes:float | DB BR LONG MEM | conditional | --max-minutes (7) |  |
| `backfill_cs2.py` | Historia CS2 z Sofascore do tabel cs2_*. | --days:int, --hops:choice, --max-minutes:float, --force:bool, --team-id:+int, --dry-run:bool | DB BR LONG | conditional | --max-minutes (domyślnie 6) |  |
| `backfill_event_extra.py` | Dodatkowe payloady (shotmap, point_by_point, incidents) do sofa_event_extra. | --kind*:choice, --sport*:str, --days:int, --limit:int, --dry-run:bool, --max-minutes:float | DB BR LONG MEM | conditional | --max-minutes (7) |  |
| `backfill_driver.py` | Uruchamia backfille etapami w porcjach, z obsługą bezpiecznika i czekaniem na przebudowę/rozliczenie; tylko dane. | --preset:choice, --plan:path, --log*:path, --chunk-minutes:float, --max-hops:int, --stall-chunks:int, --breaker-wait-min:float, --breaker-stops:int, --recover-hours:float, --probe-every-min:float, --blocker-wait-min:float, --yield-to-build:bool, --after-log:path, --after-text:str, --start-at:str, --dry-run:bool | DB BR LONG MEM | ok | godziny (porcje po 7 min; odzysk do 6 h) | --log (wymagany), np. runs/sofa/backfill/<name>.log; plus <log>.lock |

## Measurement (read-only evidence, never a gate)

| skrypt | co to robi | argumenty | efekty | ręcznie | czas | log |
|---|---|---|---|---|---|---|
| `measure_count_families.py` | Rodzina rozkładu dla rynków liczników piłki (A2); podkomendy collect/analyse/referee. | [collect] --db:path, [collect] --out*:path, [collect] --refresh:bool, [collect] --awarded-excluded:bool, [analyse] --cases*:path, [analyse] --test-start*:date, [analyse] --val-start*:date, [analyse] --end:date, [analyse] --reps:int, [analyse] --markets:str list (nargs *), [analyse] --out-json*:path, [analyse] --md-out*:path, [referee] --db:path, [referee] --cases*:path, [referee] --out-json*:path | RO WA MEM | ok | długo |  |
| `measure_pooling.py` | Pooling / K per rynek / efekt ligi (A1); podkomendy extract/run. | [extract] db*:str, [extract] out*:path, [run] --pkl*:path, [run] --out*:path, [run] --eval-days:int, [run] --procs:int, [run] --reps:int, [run] --status:path, [run] --scratch:path, [run] --max-matches:int, [run] --from-date:date, [run] --to-date:date | RO WA MEM LONG | ok | długo |  |
| `measure_k_under_dispersion.py` | K per rynek przy dopasowanej dyspersji. | --rows*:path, --out*:path, --table:path, --spreads:str, --procs:int, --reps:int, --stride:int, --status:path | RO WA MEM | ok | długo |  |
| `measure_dependence_goals.py` | Kopuły, korelacje stron, model goli (A3); część joint/goals/matrix. | part*:choice, --history:path, --out*:path, --train-from:date, --test-from:date, --test-to:date, --bases:str list (nargs +), --max-test:int, --boot-reps:int | RO WA MEM | ok | długo |  |
| `measure_tennis_calibration.py` | Silnik tenisa, metoda kalibracji, przedziały (A4); etapy extract/tennis/calib/... | stage*:choice, --db-path:path, --work-dir:path, --sport:choice, --reuse-panel:bool, --out-json:path, --split-ts:int | RO WA MEM LONG | ok | długo | work-dir/*.log (wnioskowane) |
| `report_market_coverage.py` | Nazwy rynków Superbetu nieodczytane przez OFFER; --sports sonduje Superbet na żywo. | --date*:date, --runs-dir:path, --out-json:path, --out-md:path, --sports:bool, --sports-only:bool, --sports-raw-dir:path, --sports-max-events:int, --sports-out-dir:path | RO WA SB | ok | sekundy; --sports minuty |  |
| `measure_settleability.py` | Ile drukowanych nóg nie miało oceny do D+3 (komórki rozliczalności). | --from*:date, --to*:date, --horizon-days:int, --json-out:path, --md-out:path, --with-fit:bool, --oos-fit-to:+date | RO | ok | sekundy-minuty |  |
| `measure_blocked_families.py` | Deklarowane vs zrealizowane w rodzinach blokowanych przez CONFIDENCE. | --min-p:float, --from:date, --to:date, --db:path, --json:path, --n-boot:int | RO | ok | sekundy |  |
| `measure_sport_identity.py` | Odsetki tożsamości sportów (replay SPORT_IDENTITY offline) i złoty zbiór. | --from*:date, --to*:date, --sport:+choice, --golden-out:path, --cases-per-sport:int, --show-wrong:bool, --show-unconfirmed:bool | RO | ok | minuty |  |
| `measure_model_defects.py` | Odłożone defekty modelu i cechy kontekstu, poza próbą; podkomendy nb-variance/promotion/context/bench-cards. | --db:path, --start:date, --end:date, --out:path, [nb-variance] --sport*:choice, [context] --feature*:choice | RO MEM | ok | minuty |  |
| `measure_own_sample_gap.py` | Czy model wysoko ponad własną próbką realizuje się gorzej. | --from*:date, --to*:date, --sport:choice, --min-p:float, --db:path, --out:path | RO | ok | minuty |  |
| `measure_sample_composition.py` | Jakie mecze powinna zawierać próbka piłkarska. | --db:path, --start:date, --end:date, --metrics:str list (nargs +), --n:int, --min:int, --out:path, --targets:choice | RO MEM | ok | minuty |  |
| `measure_schedule_context.py` | Flagi kontekstu terminarza (zaległe mecze, przerwa, natłok). | --db:path, --start:date, --end:date, --metrics:str list (nargs +), --out:path | RO | ok | minuty |  |
| `measure_score_model.py` | Model wyniku sportu na danym dniu vs cena Superbetu. | --sport*:choice, --date*:+date, --runs-dir:path, --json-out:path, --rows-out:path, --params:str | RO | ok | minuty |  |
| `measure_score_history.py` | Model wyniku na historii (walk-forward, bez cen). | --sport*:choice, --start*:date, --end*:date, --params:str, --max-games:int, --sims:int, --cache:path, --union:bool | RO MEM | ok | minuty |  |
| `measure_model_information.py` | Ile informacji wnosi p modelu ponad cenę (test kombinacji). | --rows*:path, --family:str, --bootstrap:int | RO | ok | sekundy |  |
| `measure_player_props.py` | Model graczy (kosz/hokej) vs cena na ocenionych liniach. | --sport:+choice, --date:+date, --runs-dir:path, --db:path, --rows-out:path, --json-out:path, --bootstrap:int | RO | ok | minuty |  |
| `measure_devig.py` | Porównanie metod devig (power/proporcjonalna/Shin). | --from*:date, --to*:date, --runs-dir:path | RO | ok | sekundy |  |
| `probe_lineup_availability.py` | Kiedy Sofascore publikuje składy przed meczem - sonda na żywo (jeszcze nieuruchomiona). | --date*:date, --runs-dir:path, --sports:str list (nargs +), --min-hours:float, --max-hours:float, --max-events:int, --min-gap-min:float, --dry-run:bool, --summary:bool | BR WA | ok | do kilku godzin (sonduje przed startem) |  |
| `measure_league_rate_rule.py` | Audyt A2: reguła stawki ligi. | --from:date, --to:date, --rows-dir:path, --runs-dir:path, --football-from:date, --skip-football:bool, --skip-sports:bool, --json-out:path | RO | ok | minuty |  |
| `measure_bucket_design_effect.py` | Audyt A4: efekt projektu kubełków, walk-forward. | --rows-dir*:path, --days*:date list, --json-out:path | RO | ok | minuty |  |
| `measure_unit_strength.py` | Audyt A1: siła lig regionalnych. | --from:date, --to:date, --json-out:path | RO | ok | minuty |  |
| `measure_sport_derived.py` | Klucze pochodne sportów (DC, sety siatkówki) walk-forward. | --sport:choice, --start*:date, --end*:date, --sims:int, --max-games:int, --db-path:path, --events-cache:path, --json-out:path, --md-out:path | RO MEM | ok | minuty |  |
| `measure_settled_by_market.py` | Każdy rynek x kierunek: trafienia, p, 1/kurs, ROI; sporty osobno. | --from*:date, --to*:date, --p-min:float, --min-n:int, --db-path:path, --sport-rows-dir:path, --md-out:path, --json-out:path | RO | ok | sekundy-minuty |  |
| `measure_team_identity.py` | Pokrycie tożsamości K0 (T-IDENTITY-unexplained). | --from:date, --to:date, --sport:choice, --db-path:path, --runs-dir:path, --md-out:path, --json-out:path | RO | ok | minuty |  |
| `measure_day_anchor.py` | Precyzja DAY_ANCHOR K2. | --from:date, --to:date, --db-path:path, --runs-dir:path, --md-out:path, --json-out:path | RO | ok | minuty |  |
| `measure_tournament_day.py` | Backtest dopasowania dnia turnieju K3; PYTA MOST raz na nieznany (turniej, dzień). | --from*:date, --to*:date, --precision-days:int, --offline:bool, --md-out:path, --json-out:path | BR DB | ok | minuty |  |
| `measure_sport_incidents.py` | Rynki kolejności ('1. gol', wyścig do X) z incydentów, walk-forward. | --sport*:choice, --sims:int, --dist-days:int, --json-out:path, --md-out:path | RO | ok | minuty |  |
| `measure_tennis_aces_opponent.py` | Replay TENNIS_ACES_OPPONENT poza próbą. | --db-path:path, --cut:date, --played-cache:path, --md-out:path, --json-out:path | RO MEM LONG | ok | ~25 min |  |
| `measure_line_curves.py` | Krzywa per linia vs krzywa łączna (piłka) na kopii replayu. | --db*:path, --live-db:str, --live-from:date, --live-to:date, --min-live:int, --train-from:date, --test-from:date, --test-to:date, --md-out:path, --json-out:path | RO | ok | ~3 min |  |
| `measure_read_value.py` | Czy czytania analityków/weryfikatora poprawiają kupon (KEEP vs usunięte). | --from*:date, --to*:date, --runs-dir:path, --md-out:path, --all-sports:bool | RO | ok | sekundy |  |
| `measure_red_flags.py` | Czerwone flagi na drukowanych nogach; offline. | --from*:date, --to*:date, --runs-dir:path, --md-out:path | RO | ok | ~20 s |  |
| `measure_tennis_serve_market_line.py` | Krzywe serwisowe tenisa na liniach Superbetu (T-TENNIS-SERVE-MARKET-LINE). | --from*:date, --to*:date, --staged*:path, --runs-dir:path, --db-path:path, --no-fill-against:bool, --md-out:path | RO | ok | minuty |  |
| `measure_audit1023_p1_conflict_cut.py` | Audyt pokrycia P1: cięcie próbki przy konflikcie składów. | --db-path*:path, --from:date, --to:date, --days:date list (comma-separated), --control-every:int, --groups-cache:path, --skip-history:bool, --json-out:path | RO MEM | ok | długo (replay) |  |
| `measure_audit1023_p2_recheck_cost.py` | Audyt P2: koszt mostu IDENTITY_FRESH_RECHECK_ALL (z logów pętli). | --runs-dir:path, --from:date, --to:date | RO | ok | sekundy |  |
| `measure_audit1023_p3_any_team_football.py` | Audyt P3 piłka: występy zawodnika w innych drużynach. | --db-path*:path, --from:date, --to:date, --runs-dir:path, --json-out:path, --rows-in:path | RO MEM | ok | długo |  |
| `measure_audit1023_p3_player_any_team.py` | Audyt P3 hokej/kosz: historia gracza z drużyn rówieśniczych. | --sport:+choice, --date:+date, --runs-dir:path, --db:path, --refit:path, --refit-old:path, --json-out:path, --rows-out:path, --bootstrap:int | RO | ok | minuty |  |
| `measure_audit1023_p4_query_anchor.py` | Audyt P4: backtest QUERY_ANCHOR. | --db-path:path, --runs-dir:path, --from:date, --to:date, --json-out:path | RO | ok | minuty |  |
| `measure_audit1023_p5_slug.py` | Audyt P5: slug zawodnika jako drugie imię. | --db-path*:path, --days:date list (comma-separated), --history-limit:int, --json-out:path | RO | ok | minuty |  |
| `measure_audit1023_p6_offsides.py` | Audyt P6: zerowe spalone zawodnika i refit player_offsides_for; sekcje replay/report/stage. | section*:choice, --db-path:path, --runs-dir:path, --rows-out:path, --rows-in:path, --split:date, --out:path, --effective-from:date, --json-out:path | RO WA MEM | ok | długo (replay) |  |
| `measure_audit1023_p7_cs2_lineup_unrated.py` | Audyt P7: rating składów CS2 bez bramki team-id. | --db-path*:path, --before:date, --warmup-days:int, --boot:int, --variant:choice, --json-out:path | RO MEM | ok | minuty |  |
| `measure_audit1023_p9_both_sides.py` | Audyt P9: mecze hokej/kosz brakujące na liście jednej drużyny. | --db-path:path, --days:int, --event:int | RO | ok | sekundy |  |
| `measure_audit1023_p13_golden_set.py` | Audyt P13: mecze siatkówki ze złotym setem. | --db-path:path, --runs-dir:path | RO | ok | sekundy |  |
| `measure_audit1023_p14_tennis_rating.py` | Audyt P14: co TENNIS_RATING_SCORE_WINNER dodaje do ratingu tenisa. | --db-path*:path, --date*:date | RO | ok | minuty |  |

## Paper test (pre-registered, no stake, nothing on the coupon)

| skrypt | co to robi | argumenty | efekty | ręcznie | czas | log |
|---|---|---|---|---|---|---|
| `paper_bb_handicap.py` | Test papierowy handicapu koszykówki (bet365 otwarcie vs Superbet); --capture --loop zbiera dane forward; --report podsumowanie bez sieci. | --date:date, --runs-dir:path, --odds-cache:path, --no-fetch:bool, --pending:bool, --report:bool, --capture:bool, --loop:bool | WA BR LONG (częśc. wnioskowane) | conditional | pętla co 15 min do końca dnia (--capture --loop) | runs/sofa/paper/bb_handicap/prestart/<D>/capture.log (+ capture.pid) |

## Chat slip to a target price (outside the pipeline; NOT read-only)

| skrypt | co to robi | argumenty | efekty | ręcznie | czas | log |
|---|---|---|---|---|---|---|
| `build_slip.py` | Kupon czatowy (AKO) do kursu docelowego z kuponu dnia (najmniej nóg, potem najlepsza szansa); --check sprawdza własny Bet Builder operatora. | --date*:date, --target:float, --safest:bool, --slips:int, --max-legs:int, --min-odds:float, --max-odds:float, --builders:bool, --start-from:time HH:MM, --start-to:time HH:MM, --reserve:int, --competition:+str, --read-set-dir:path, --db-path:path, --no-dossier:bool, --no-h2h:bool, --no-lineups:bool, --runs-dir:path, --md-out:path, --json-out:path, --no-fresh-price:bool, --new-matches:bool, --stat-markets:bool, --sport … (pełna lista w JSONL) | WA SB BR | conditional | sekundy-minuty |  |
| `slip_experiment.py` | Eksperyment /kupon: run/control/settle wielu kuponów czatowych wg planu i losowa kontrola. | [run|control|settle] --date*:date, [run|control|settle] --out-dir*:path, [run|control|settle] --runs-dir:path, [run|control|settle] --plan*:path, [run|control|settle] --round*:int, [run|control|settle] --chunk:int, [run|control|settle] --no-network:bool, [run|control|settle] --md-out:path | WA SB BR LONG (częśc. wnioskowane) | ok | minuty-godziny (z analitykami) | <out-dir>/.../<cid>.log (stdout każdego build_slip) |

## Gates before a commit

| skrypt | co to robi | argumenty | efekty | ręcznie | czas | log |
|---|---|---|---|---|---|---|
| `pytest tests/sofa` | Testy offline pakietu sofa (bramka przed commitem). |  | RO | ok | minuty |  |
| `ruff` | Lint (bramka przed commitem). |  | RO | ok | sekundy |  |
| `mypy` | Typy; nieaktualny cache daje fałszywe błędy, stąd --no-incremental. |  | RO | ok | minuty |  |
| `check_test_registry.py` | Waliduje rejestr testów przedrejestrowanych (config/sofa_test_registry.json). | --registry:path | RO | ok | sekundy |  |
