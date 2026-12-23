---
description: "A chat slip (AKO) from today's coupon for a kickoff window - every market, the exact knapsack of build_slip.py, every leg read by the analysts, a refused leg replaced by the next best and read too. The operator types only the hours."
argument-hint: "11-13 | 11:00-13:30 [~2] [x2] [3 nogi] [buildery] [pewny]"
---

The operator wants a slip for the matches starting in a window of today. Run
the `bet-slip-audit` skill's **Building a slip to a target price** loop (load
the skill first; it owns the procedure and the rules) with these inputs.

Python: `PYTHONPATH=src:. .venv/bin/python`.

## Arguments: `$ARGUMENTS`

- **Window** (required): `H-H`, `H:MM-H:MM` or `H-H:MM`, local time
  (Europe/Warsaw) -> `--start-from HH:MM --start-to HH:MM` (`11-13` is
  `11:00`-`13:00`, the end exclusive; a bad hour exits 2 - ask again). Missing:
  ask for the hours, nothing else.
- **Target**: `~X`, `na X` or a bare decimal (e.g. `4`, `~5.5`) -> `--target X`;
  default **2** (the fewest legs reaching it - usually one leg of ~2.00).
- **Safest** (operator 2026-11-01: "chcę żeby weszło, nawet jak mniej
  zarobimy"): `pewny` / `najpewniejszy` / `żeby weszło` -> `--safest` (with a
  target `~X` only when the operator typed one, else none): the highest
  measured chance whose leg price product reaches the target (default and
  floor 1.14 - below it a win pays back less than the stake after tax);
  read legs stand only within a point of the pool's surest slip. The answer
  relays the script's "Tryb pewny" line and each header's "wygrana przy
  iloczynie X zwraca ok. +Y% stawki" (at 1.14 about the stake - say so; a
  higher `~X` pays more at a lower chance). A surer slip is a lower price,
  the measured loss per leg is the same - never "pewniak".
- **Slips**: `x2` / `2 kupony` -> `--slips 2`; default 1.
- **Without shaky legs** (operator 2026-11-17): `bez chwiejnych` ->
  `--no-shaky`: a leg whose read labels it CHWIEJNA is refused (an unread
  leg is read first, then dropped on CHWIEJNA in the next round). Relay the
  script's line: the operator's choice, not an edge (retro NOT_PASSED, +0.3
  pp [-3.0, +3.8], `docs/sofa/evidence/chwiejna_noga_2026-11-16.md`).
- **Legs**: no limit (operator 2026-11-20, "nie limituj"): the script takes
  the FEWEST legs whose price product reaches the target, then the best
  measured chance among them (each extra leg pays the measured loss to the
  price once more, 0.96; `docs/sofa/evidence/slip_flow_backtest_2026-10-31.md`);
  a slip of 3+ legs carries the script's line with each leg's measured cost -
  relay it. Only when the operator caps it (`max 3 nogi`) -> `--max-legs N`
  (a target out of reach of the cap is said first, the closest slip built).
- **Builders**: off. Only `buildery` / `z builderami` -> `--builders`; the
  answer then relays the script's line "Bet Buildery zmierzone po podatku:
  −16,6% ... −45,8%".
- **Date**: the UTC date (`date -u +%F`) - a day's coupon holds kickoffs up
  to 23:59Z (01:59 local in summer, 00:59 in winter), and the script moves a window that has already
  ended to the next local day (`22-2` crosses midnight; `24` is midnight). No
  `runs/sofa/<date>/11_coupon.json` -> say "brak kuponu dnia - najpierw
  /sofa-day" and stop.

## Run

First `.venv/bin/python scripts/sofa/ensure_bridge.py` (build_slip.py asks Sofascore for
h2h / lineups and writes dossiers - not read-only) and
`mkdir -p runs/sofa/<date>/slips`. Then the skill's loop, with `--start-from <HH:MM>
--start-to <HH:MM> --target <X> | --safest [--target X] [--slips N] [--max-legs N] [--builders]
--read-set-dir runs/sofa/<date>/read_set_slip --md-out runs/sofa/<date>/slips/<HHMM>.md
--json-out runs/sofa/<date>/slips/<HHMM>.json`
(`<HHMM>` = now, local, each round - always, so a staked slip can be traced
and graded the next day: `slip_experiment.py settle --date <date> --out-dir runs/sofa/<date>/slips`)
(add `--new-matches` when the operator asks for other matches than the day's earlier
slips; the "Ekspozycja" section - legs already in an earlier slip of the day - is
relayed as it stands)
(every market in one pass, each leg on its own statistics and reads - the
families on the plus removed by the operator 2026-10-31; no leg cap and no
builders unless the operator asked, see Arguments), the
analysts' reports at `runs/sofa/<date>/<date>_analiza_<sport>_kupon_<hhmm>_<round>.md`
(`<hhmm>` = the request's local time, fixed for all its rounds) and `merge_reads.py --slip --author analyst ...
--read-set <file>` - every step as the skill states it. Narrate a line per
step.

**No answer before step 5, "Judge the whole slip"**: every leg's report
section read by you, `runs/sofa/<date>/slips/<HHMM>_ocena.md` written (biorę /
nie biorę per leg with why, the najsłabsza noga of each slip, like legs
compared), and a label that contradicts its report sent back to the analyst.

- The window starts less than 30 min from now: warn in the answer's second
  line (legs that start while the analysts read drop out) and go on. A leg
  marked ⚠ starts within 45 min (a read round takes 20-30 min): name it.
- The operator sends their own Bet Builder (screenshot) instead of hours: the
  skill's `--check` mode (one `--check` per leg in Superbet's words,
  `--screen-odds` from the screen; read-only) and its `--check`
  relay, never confidences multiplied by hand.
- No slip at all: relay the script's first line (with the reachable price) and
  offer a lower target or a wider window - never fill with legs outside the
  window.
- Only with `--max-legs N`: target out of reach of the cap ("Na ~X trzeba N nóg - każda kolejna
  noga to ok. −4% więcej; z 2 nogami najbliżej ~Y"): relay that line first,
  the closest slip as built (marked "Cel ~X NIE osiągnięty"), and offer a
  lower target or `N nogi` - never add a leg the operator did not ask for.

**Hand-over to iCloud** (operator 2026-12-18: the 12-17 slips never reached
the phone): once the answer is final - the round you relay, never a draft -
`PYTHONPATH=src:. .venv/bin/python scripts/sofa/sync_slip_icloud.py --date
<date> --slip <HHMM>` (the relayed slip's `<HHMM>`). It copies
`slips/<HHMM>.md` and `<HHMM>_ocena.md` to iCloud `Kupony/<DD.MM.YYYY>/czat/`
and checks each copy by md5. The answer's last line: "iCloud:
Kupony/<DD.MM.YYYY>/czat/<HHMM>.md" on OK (exit 0), else the status and its
reason (SKIPPED 1 / FAILED 2) - never silent.

## Answer (Polish)

Exactly the skill's **Relay**: line 1 the script's first line - how many of
the requested slips the day gives ("say no first": "dzień cienki - masz N" /
"dziś żadnego" / "na ~X trzeba N nóg ...") - line 2 the script's money line
("Oczekiwany zwrot po podatku ≈ 0,88 × 0,96^n − 1 = −X% stawki (zmierzone:
...) - przewagi nad ceną nie ma (...)"; a slip with a builder: the builders' measured numbers and "kurs buildera
decyduje ekran Superbetu", singles and builder stated apart), then the tables with every column read ("kurs kuponu → teraz" - the fresh
Superbet price the script re-asked, "nie dopytano" said as "sprawdź kurs na
ekranie" -, measured chance vs 1/kurs, "pewność < 1/kurs", model, próbka,
liga, h2h, sędzia, marża, zestawienie, ⚠, the header's chance vs 1/price and
its money line, "wygrana zwraca mniej niż gotówka" on a single below 1,136,
with `--builders` a builder's "<product> iloczyn", the builders' measured
line and "Superbet płacił 0,85-0,99 iloczynu (28.10)"), the reads, what fell
out and what replaced it (also "bez próbki meczu" / "mikropróbka" /
"kurs urósł > 2%" from the Odrzucone line), your biorę / nie biorę per leg
with why and each slip's najsłabsza noga, unread legs named as unread, the
`--md-out` path, and - for a slip answered more than ~30 min before its
first start - "przed postawieniem puść /kupon jeszcze raz: kurs może urosnąć
później" (31.10: Bernau 1.52 → 1.65 in the last 26 min). The pool and the
evidence columns are a quality filter, never "an edge"
(`docs/sofa/evidence/kupon_od_nowa_2026-10-31.md`).
No slip price, no stake, no "na minusie" labels, never a return computed
from our confidence.
