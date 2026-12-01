---
description: "Rebuild one sofa day's coupon (11_coupon.json) and PDF from the artifacts on disk with the one command scripts/sofa/rebuild_day.py - stale prices first, then FIXTURE_CHECK .. PDF and the audits; RESOLVE / SAMPLES only as the plan's own additive steps (late RESOLVE, a sample switch), never by hand. Use after a code change, new vetoes / reads / read requests, or a stale offer."
argument-hint: "dzisiaj | wczoraj | YYYY-MM-DD"
---

Rebuild `KUPON_<date>.pdf` from artifacts that already exist. RESOLVE and SAMPLES are
never run by hand here; `rebuild_plan` runs them itself only as additive per-event
steps: LATE_RESOLVE (a live day's board entries with no fixture, new fixtures only, then
OFFER / SAMPLES / SHEET for them; `epochs.LATE_RESOLVE_FROM_UTC`) and step 1c (open
football fixtures sampled before `epochs.IDENTITY_GATE_PER_FAMILY_FROM_UTC`, re-sampled
and re-priced; a started fixture never). Every other entry and row is kept. Sofascore is
asked by those steps, by FIXTURE_CHECK (one `/event` per printed match) and by
SPORT_IDENTITY after a fresh sport snapshot; Superbet only when the plan refreshes a price.
Do not stop to ask.

Python: `PYTHONPATH=src:. .venv/bin/python`.

## 0. The day and its inventory

`$ARGUMENTS`: `dzisiaj`/`today`, `wczoraj`/`yesterday`, `YYYY-MM-DD`; empty = today (UTC).

```bash
ls -la runs/sofa/<date>/
```

- No `05_sheet.json` or no `02_fixtures.json` -> nothing to rebuild; the day needs
  `/sofa-day`. Say so and stop.
- `04_offer.json` is required by CONFIDENCE. `vetoes.json` (`[]` is healthy), `reads.json`,
  `read_requests.json` are optional; write them only through `merge_reads.py` /
  `/sofa-analyze`, never by hand.
- Never rebuild, re-PDF or re-read **2026-10-08** (built under the old estimator).
- A rebuild reads `bet.sofa.epochs` on the day built AND the clock, and `config/` as it is
  now: after a refit install or the morning's `refresh_line_evidence.py` the same day prints
  under the new curves / evidence - say so in ZMIANA. Legs locked from an earlier print keep
  what they were printed under.

State the date, the files and their ages.

## 1. The plan

Never run the stage scripts by hand for a rebuild (a CONFIDENCE on a >45 min offer empties
08 to the locked legs; a SHADOW with its default horizon leaves late games stale).

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/rebuild_day.py --date <date> --dry-run
```

It reads file ages and the clock (`bet.sofa.rebuild_plan`, no network) and prints each step
with its reason:

| step | when |
|---|---|
| OFFER (`--min-minutes-to-kickoff 20`) | an open fixture's price would pass CONFIDENCE's 45 min before it runs; a moved price re-prices the leg, no SHEET |
| SHADOW (horizon to the farthest open start) / CS2 | a sport price nears `sport_day.MAX_PRICE_AGE` (3 h), or SHADOW skipped an event beyond its horizon |
| `ensure_bridge.py` + SPORT_IDENTITY | after a fresh snapshot, or `sport_fixtures.json` missing |
| SHEET | the sheet is not stats-only, rated under the old link rule, or lacks the row marker / row of a switch now on |
| COUPON (06, `audit_coupon`'s input, not the coupon) | older than sheet / vetoes / reads |
| then always | `ensure_bridge.py`, FIXTURE_CHECK, CONFIDENCE, SPORT_CONFIDENCE, COUPON_ASSEMBLY, PDF, `audit_variants.py`, `audit_coupon.py` |
| STAKES_LISTINGS (after FIXTURE_CHECK, soft) | an open national group-competition fixture exists (`refresh_stakes_listings.py`; display-only stakes flags; a refusal stops it, nothing refused) |

**SHEET by hand.** The plan never re-runs SHEET for a SHEET code change or a config SHEET
reads (`CONFIG_CHANGED` note: an install never enters a built day without the operator's
go). When one applies and is approved, run it first and name the cause (~30 s cached, up to
~10 min when listings changed; do not kill a quiet SHEET):

```bash
PYTHONPATH=src:. .venv/bin/python scripts/sofa/run_pipeline.py --date <date> --only SHEET --run-id <id>
```

A day that is over refreshes no price (`DAY_OVER` in the notes): every gate refuses its
historical prices - correct, report it.

## 2. Rebuild

```bash
nohup env PYTHONPATH=src:. .venv/bin/python scripts/sofa/rebuild_day.py --date <date> > runs/sofa/<date>/rebuild_bg.log 2>&1 &
```

`rebuild_day.py` runs in the background (10-42 min, past a foreground Bash call's 10-min limit; `--dry-run` stays in the foreground): wait for its final line, `grep '^SOFA_SUMMARY: {"stage": "REBUILD"' runs/sofa/<date>/rebuild_bg.log`, checked with short calls spaced by other work (no `sleep`, no `tail -f`); its `verdict` OK / PARTIAL / FAILED is exit 0 / 1 / 2, the step lines stand above it; a line after it in the block runs only once it has ended.

One line per step (post them as they come); full output in
`runs/sofa/<date>/rebuild_<ts>.log` (read it with `grep` / `tail`), a final `SOFA_SUMMARY`
(`stage: REBUILD`). Exit 0 / 1 PARTIAL / 2 FAILED. A FAILED step stops the rest except the
bridge steps, the sport snapshots and COUPON (06), which make it PARTIAL. `--skip-audits`
leaves the audits out and says so - a skipped audit is not a passed one.

- FIXTURE_CHECK: no bridge = `UNVERIFIED`, nothing refused (say so); a postponed / cancelled
  printed match is `FIXTURE_NOT_AS_SCHEDULED`; a 403 stops it - never retry into a refusal.
- Locked legs (`12_printed.json`, match started) stay as printed, first and unnumbered; a leg
  removed before its start stays removed. Not a defect.
- The evening rebuild (from 2026-10-23, the operator's, ~20:00-21:00Z): a measured sport's
  day runs to D+1 05:00Z (`sport_identity.day_window`), so the plan's SHADOW / CS2 refresh
  reaches the games after midnight UTC (on file in D+1's snapshots) and SPORT_IDENTITY pins
  them; their legs carry `window: "late"`. Report how many late legs were added per sport;
  re-read (`ensure_bridge.py`, then `read_set.py --unread`) until C3 is clean (from
  2026-11-02, reads on request: only when the operator asks for reads - `/sofa-analyze`).
- `build_coupon_pdf.py` refuses `STALE_CONFIDENCE` / `STALE_COUPON`: fix the cause and re-run
  the whole rebuild, never only the PDF - and never `run_confidence.py` by hand, although the
  message names it.
- SPORT_CONFIDENCE exit 1 = a sport `NOT_CALIBRATED` or without `sport_fixtures.json`;
  the rest builds - name the sport.
- Report every `UNMATCHED_VETO` / `UNMATCHED_READ` / `UNMATCHED_READ_REQUEST` line; a sport
  read is `reads_sport` and acts in COUPON_ASSEMBLY.
- A thin coupon is not fixed by re-running: name the gate that emptied it (`refused`
  counts).

Never run `refresh_line_evidence.py`, `prepare_refit.py` or a `fit_*` in a rebuild.

## 3. Audits and reads

`audit_variants` (C1-C3, U1-U3) and `audit_coupon` must be clean. A C3 finding (a started
member freed a place for an unread match - sticky set, `READ_SET_STICKY_FROM_UTC` 2026-11-25:
a member stays until its start) goes to `/sofa-analyze`'s C3 loop
(`ensure_bridge.py`, then `read_set.py --date <date> --unread --split 6`), not its whole pass.
From 2026-11-02 (`epochs.READS_ON_REQUEST_FROM_UTC`, reads on request) unread read-set legs
are a C3 `notes (not defects)` line - report it; only a printed leg carrying WATCH / NO_BET
is a C3 defect, and the loop runs only when the operator asked for reads. Then hand the day to `/sofa-verify` unless the operator asked for
a bare rebuild - or you came here from `/sofa-day` step 7, whose step 8 is the verifier.

Last: `PYTHONPATH=src:. .venv/bin/python scripts/sofa/day_status.py --date <date>` -> `icloud`
must be OK (md5 local = iCloud copy of KUPON pdf + html); a WARN = re-copy with
`build_coupon_html.py --date <date>` (safe on a results day: it keeps the results) and check again; say it in the report (SKIPPED /
NOT_CHECKED named).

## Report

```
EPOKA:    <stats_only | old> · ZMIANA config: <krzywe / dowody linii / brak>
KUPON:    runs/sofa/<date>/KUPON_<date>.pdf — <n> pozycji (było <n>) · buildery <n> · zablokowane <n>
SPORTY:   hokej <n> · kosz <n> · siatka <n> · CS2 <n> nóg · <sport>: NOT_CALIBRATED / brak sport_fixtures.json
START:    FIXTURE_CHECK <OK | UNVERIFIED> · FIXTURE_NOT_AS_SCHEDULED <n>
READS:    weta <n> (bez dopasowania <n>) · KEEP/WATCH/NO_BET <n/n/n> · removed_by_reads <n> · UNMATCHED_READ <n> · C3 <n>
CENA:     oferta z <ts>, wiek <n> min
iCloud:   Kupony/<DD.MM.YYYY>/ — pdf + html <OK / WARN / SKIPPED> (day_status icloud)
ZMIANA:   <co się ruszyło i dlaczego — kod, weta, odczyty, cena>
```

## Hard rules

- `11_coupon.json` / the PDF is the coupon; `06_coupon.json` and `08_confidence.json` are not.
- Never invent a price; never run SAMPLES / RESOLVE by hand here (only the plan's own
  per-event steps); never print a combined / builder price.
