# Dane przed modelami: hokej, koszykówka, siatkówka, CS2, tenis (2026-12-04, workstream `sports_data`)

Tylko odczyt (`data/sofa.db` w trybie `mode=ro`, pliki `runs/sofa/`); żadnego etapu, mostu ani
backfillu. Skrypty i wyniki: `data/stat_2026-12-04/sports_data/`.

## Wniosek

1. **32% łączenia siatkówki to błąd skryptu etapu 0, nie pipeline'u.** W
   `docs/sofa/evidence/rynki_statystyczne_ligi_2026-12-04/skrypty/e0.py` (wiersze 50–51) linia
   `None` trafia do kolumny pandas jako `NaN`, a klucz w słowniku `G` ma `None`; `NaN != None`,
   więc **każdy wiersz bez linii** (zwycięzca, zwycięzca seta, dokładny wynik w setach, 1X2,
   DNB, podwójna szansa, zwycięzca mapy / meczu) wypadał. Siatkówka ma takich wierszy 28 373 z
   45 781. Dodatkowo glob `2026-1[12]-*` (wiersz 7) pomija dzień 10-31.
   Po poprawce (`e0_fixed_sports.py`): hokej 119 229 / 125 857 (94,7%), koszykówka 286 894 /
   342 794 (83,7%), siatkówka 39 985 / 46 609 (85,8%), CS2 18 906 / 22 131 (85,4%).
2. **Etap 0 trzeba powtórzyć dla siatkówki.** Z poprawnym łączeniem (ta sama miara, ten sam próg)
   „prawdziwą informację” ponad cenę, której pewność nie niesie, mają: siatkówka `winner`
   (surowe p 3,71 wobec pewności 0,59 na 1000 wierszy; połowy 4,37 / 3,29; szum 0,39; 729
   wierszy z pewnością ≥ 0,70) i `set_winner` (1,93 wobec 0,73; połowy 3,68 / 1,08; szum 0,13;
   1 175 wierszy ≥ 0,70) — to rynki głównego kuponu. Hokej, koszykówka i CS2: rodziny bez linii
   nie przechodzą progu. Zastrzeżenia jak w etapie 0 (miara w próbie, sety jednego meczu
   powiązane).
3. **Pipeline: brak błędnego rozliczenia.** Reszta nie połączonych wierszy to reguły z założenia
   (tabela niżej).
4. **Statystyki:** dziura „październik 2026 = 0” zniknęła — od 2026-10-13
   `refresh_line_evidence.py` (wiersze 120–128) co rano dociąga 7 dni hokeja / koszykówki /
   siatkówki. Pozostałe luki to w większości **źródło** (Sofascore nie publikuje), z jednym
   wyjątkiem: historia koszykówki 2024-10..2026-03 (34 491 meczów nigdy nie pytanych w ligach,
   które publikują box score i które wyceniamy).

## 1. Dlaczego wiersze pewności nie łączą się z `settled.json` (10-31..12-03)

Klasyfikacja każdego wiersza (`join_diag.py` → `join_diag.csv`, `join_diag_family.csv`):

| powód | hokej | koszykówka | siatkówka | CS2 |
|---|---|---|---|---|
| połączony | 94,7% | 83,7% | 85,8% | 85,4% |
| linia zmieniona / rynek zdjęty przed ostatnim zapisem przed startem | 2,7% | 14,4% | 7,1% | 1,9% |
| w ostatnim zapisie, nie rozliczony (zwrot) | 1,4% | 0,4% | 5,3% | 11,5% |
| stan zdarzenia (GAVE_UP DATA_MISMATCH, VOID, AWARDED, PENDING, pusty ostatni zapis, brak wpisu / zapisu) | 1,2% | 1,5% | 1,9% | 1,1% |

- Linia zmieniona: `shadow.latest_pre_kickoff` (`src/bet/sofa/shadow.py` 1053–1101) rozlicza
  tylko ostatni zapis przed startem, w całości — z założenia (linia zdjęta przed startem nie jest
  rozliczana po starej cenie). Dla pomiaru (nie dla kuponu) te wiersze można by rozliczyć z
  wyniku meczu (`actual_value`), bo wynik jest zapisany.
- Zwroty: siatkówka — `set_winner` setów 4 (908) i 5 (1 548), nierozegranych; hokej —
  `period_dnb` przy remisie tercji (1 298 w 1. tercji); CS2 — mapa 3 nierozegrana oraz mapy
  1–2 w 87 zdarzeniach, których mapy nie mają wyniku w rundach (rozliczenie tylko z wyniku serii,
  `cs2.SERIES_FAMILIES`, `scripts/sofa/settle_cs2.py` 339–374; nogi kuponu chronione w
  `src/bet/sofa/sport_day.py` 252).
- Pusty ostatni zapis: zdarzenia SETTLED z zerem rozliczonych linii (siatkówka 73, koszykówka 57,
  hokej 11) — Superbet zdjął wszystkie rynki przed startem, a `scripts/sofa/run_shadow.py`
  (komentarz przy `if not lines`, przegląd 2026-10-04) zapisuje wtedy pusty rekord. Z założenia.
- **Tożsamość** (poza mianownikiem — bez przypięcia nie ma wierszy pewności): zdarzenia
  Superbetu nigdy nieznalezione na Sofascore: siatkówka 1 334 / 3 925 (34%; niższe ligi:
  Portugalia A2, Grecja B Ethniki, Czechy regionalne, Austria 2. BL (K), Filipiny...; powody
  `NO_CANDIDATE` / `NO_GAME_IN_WINDOW`), CS2 950 / 1 825 (52%, z tego 820 „Winners series
  1x1”), hokej 30 / 2 956, koszykówka 62 / 6 079 (`settled_states.txt`,
  `vb_cs2_not_on_sofascore.txt`). Czy Sofascore naprawdę ich nie ma — nie sprawdzone (sieć).

## 2. Pokrycie statystyk w historii (`sofa_listed_event`, mecze zakończone od 2024-07)

`coverage.py`, `tables.py`, `pinned_coverage.py`, `closable.py`; pliki `coverage_<sport>.txt`,
`coverage_month_<slug>.csv`, `coverage_league_<slug>.csv`, `closable.txt`, `pinned_<sport>.txt`.

| sport | statystyka | 2026-09 | 2026-10 | 2026-11 | mecze wyceniane 10-31..12-03 | dlaczego luka |
|---|---|---|---|---|---|---|
| hokej | strzały (`Shots`) | 624 / 2 389 | 792 / 3 859 | 447 / 3 005 | 466 / 2 880 (16%) | źródło: Shots tylko NHL, KHL, VHL, MHL, Liiga, czeska Extraliga; AHL, NLA, ICE, Maxa liga mają box bez strzałów; NCAA, Hockeyettan, WHL, OHL, QMJHL — pusta odpowiedź |
| hokej | obrony / PP% / wznowienia | | | | 237 / 573 / 220 | j.w. |
| koszykówka | FGA, FTA, TOV, ORB (tempo) | 1 289 / 2 902 | 4 407 / 7 322 | 5 391 / 8 887 | 4 735 / 5 949 (80%) | 2026: głównie źródło (NCAA D-II/D-III, sparingi); historia 2024-10..2026-03: **nie pytane** |
| siatkówka | wyniki setów | 2 259 / 2 297 | 3 816 / 3 898 | 3 329 / 3 388 | 2 537 / 2 537 | brak luki; box to tylko asy / błędy serwisu (żaden model ich nie czyta) |
| tenis | serwis (asy, PS, 1. serwis, punkty serwisowe) | 10 667 / 12 819 | 9 762 / 12 841 | 6 226 / 11 240 | — | pobiera tylko SAMPLES (mecze z próbek) i backfill ręczny; przed 2025-05 < 5% |
| CS2 | wynik mapy w rundach | 2 774 / 3 361 | 2 510 / 3 220 | 1 533 / 2 502 | — | źródło: całe turnieje bez rund (ESEA Regular season 206/206, Elisa Open Suomi, Exort Fiesta, United21, Winline Star Series); zwycięzca mapy (`winner_code`) jest dla 100%, nazwa mapy 99% |

Mecze nigdy nie pytane w ligach, które publikują daną statystykę (≥ 50% pytanych meczów ją ma),
bez sparingów i bez ostatnich 72 h (`cache.PROVISIONAL_FETCH_HOURS`):
hokej 1 292 (232 w ligach wycenianych, głównie 2024-09), koszykówka 45 573 (**34 491** w ligach
wycenianych: NCAA D-I mężczyźni 8 939, kobiety 7 836, NBA 1 224, B.League 825, Serie B 773...),
siatkówka 7 260 (asy — bez użytku).

## 3. Co da się dociągnąć z Sofascore i co to odblokuje

| luka | do zamknięcia? | koszt (most ~11,7 zapytań/s) | odblokowuje |
|---|---|---|---|
| koszykówka, historia 2024-10..2026-03 | tak: `backfill_event_stats.py --sport basketball --days 520 --board-days 60 --max-minutes 7` (wznawialny, powtarzać) | ≤ 34,5 tys. zapytań `/statistics` ≈ 49 min (z `--with-lineups` drugie tyle); bez `--board-days` do ~100 tys. (≈ 2,4 h, reguła jałowych lig przytnie) | dłuższa historia tempa (NCAA D-I) dla B7 / B7b. **Uwaga:** zastrzeżenie B7 „box score nie jest pobierany na bieżąco” już nie obowiązuje — linie Superbetu 10-13..12-03 można zmierzyć z `BB_PACE` / `BB_PACE_LEVEL` bez żadnego backfillu (80% wycenianych meczów ma box) |
| hokej, strzały | nie (źródło) | — | `HK_SHOTS` mierzalny tylko w ~6 ligach (466 wycenianych meczów w 34 dni); `HK_EMPTY_NET` nie zależy od box score (podejrzenie, nie sprawdzone) |
| siatkówka | nic do zamknięcia | — | `VB_SET_LENGTH` nie był ograniczony danymi (wyniki setów ~98%) |
| CS2, rundy | nie (źródło; seria `complete=1`) | tani test: ponowne pytanie ~50 serii starszych niż 14 dni (< 1 min) — czy Sofascore uzupełnia rundy później | `CS2_MAP_IDENTITY` nie był ograniczony danymi (nazwy map 99%) |
| tenis, serwis | tak (`--sport tennis --days N`) | 2026-10..11: ~8,1 tys. ≈ 12 min; 2024-07..2025-04: ~83 tys. ≈ 2 h | dłuższa historia dla modelu punktowego; wartości nie mierzono |

Możliwe ulepszenie rozliczenia (nie błąd, nie wdrażać bez pomiaru): w ścieżce „tylko wynik
serii” CS2 zwycięzcę mapy można by rozliczać z `winner_code` każdej mapy w kolejności map —
odzyskałoby `map_winner` map 1–2 w 87 zdarzeniach (342 wiersze w 34 dni); wymaga testu w
`tests/sofa/`.

## Czego nie sprawdzono

- Wszystko, co wymaga sieci: czy Sofascore ma zdarzenia „NOT_ON_SOFASCORE”, czy uzupełnia rundy
  CS2 / strzały hokeja później.
- Uniwersum to indeks `sofa_listed_event`; mecze tylko na stronach `sofa_entity_events` (poza
  indeksem) nie są liczone.
- Etap 0 dla siatkówki z poprawnym łączeniem policzony tylko tą samą miarą w próbie; bez
  bootstrapu po meczach i bez odtworzenia CONFIDENCE.
- Koszt backfillu koszykówki z `--board-days 60` to górna granica z lig, nie z drużyn (bez
  `--dry-run`, którego nie uruchamiałem).
