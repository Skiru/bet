# Rynki nieodczytane i braki po wyłączeniu maszyny (2026-12-25)

**Wynik:** 197 nazw bez klasyfikacji → **0**. Nowe rynki są włączone od 12:30Z w
całym potoku (oferta, arkusz, pewność, kupon, rozliczanie). Na kuponie z 12:52Z
**żadna nowa noga się nie wydrukowała**: 35 wycenionych wierszy otwartych meczów
ma pewność poniżej 0,70 (najwyższa prognoza 0,626).

## Skąd się wzięło 197 nazw

- 191: zdania „gole; rożne". Superbet od 2026-11-22 pisze „rzutów rożnych"
  zamiast „rz.rożnych", a raport pokrycia znał tylko starą pisownię.
- 6: „1. / 2. set - 1X2 po 2 / 4 / 6 gemach" (nowa nazwa od 2026-12-03).

## Co dodano

`epochs.FOOTBALL_CORNER_COMBOS` i `epochs.TENNIS_AFTER_GAMES`, oba od 2026-12-25
12:30Z na polecenie operatora do zbudowanego dnia: 12-25 jest mieszany, od 12-26
nowa grupa ledgera. Zdanie Superbetu ma jeden kurs; nie jest iloczynem i nie
wchodzi do buildera. Opis: PIPELINE.md; pomiar:
`docs/sofa/evidence/statement_markets_2026-12-25.md`.

Prognozy są skalibrowane na cenach Superbetu, ale **nie lepsze od kursu**.
`team_goals_corners` bez poprawki z dowodów z linii przeszacowuje o 5,7 pp.

## Sprawdzenia

- `tests/sofa`: 7 827 przeszło, 3 pominięte; ruff, mypy, rejestr testów czyste.
- Kopia dnia: `p_central` 5 441 wspólnych wierszy bez zmiany.
- Kopia dnia z zegarem 11:20Z i zdjętym sygnałem startu: noga „Powyżej 0.5 gola w
  meczu; Powyżej 6.5 rzutów rożnych" (0,7085 po 1,30) przeszła do PDF i HTML. Na żywo
  taka noga jeszcze się nie wydrukowała.
- Rozliczanie: 31 691 ocen zgodnych z pomiarem, 0 różnych. Pełny SETTLE dnia z
  takimi wierszami pójdzie pierwszy raz 2026-12-26 rano.
- Tenis: o 12:30Z żaden otwarty mecz nie miał tych rynków, więc na żywo OFFER ich
  jeszcze nie odczytał; parser sprawdzony na 140 073 zapisanych kursach.
- `verify_legs.py --all --live` po przebudowie: 0 kandydatów do NO_BET.

Znaleziony po drodze błąd (przed włączeniem): zdania „gole + rożne" trafiały do
rodziny „gole" w `settleability`, więc liga bez statystyk rożnych mogła stracić
zwykłe rynki goli. Teraz liczą się do rożnych; jest test.

## Braki z rana

| brak | stan |
|---|---|
| Pętle 12-24 stały od 09:14Z | kursów zamknięcia (53 nogi z 10 meczów) i wieczornych snapshotów **nie da się odzyskać**. Nowe: `scripts/sofa/ensure_loops.py` podnosi zaczęte pętle; sam się nie uruchamia |
| Przebudowa bez świeżych cen, gdy oferta < 30 min | nowe: `rebuild_day.py --refresh-prices` |
| Dwie linie tenisa zniknęły | wycofał je Superbet, nie ma czego naprawiać |
| 1 z 73 meczów wystartował przed drukiem | mieści się w normie `day_status` |
| Dwa pliki poza commitem | w commicie |

Ograniczenie dnia 12-25: pętla kursów zamknięcia wystartowała rano na starym
kodzie, więc nowej nogi z tego dnia by nie zamknęła. Od 12-26 pętle startują z
nowym kodem.
