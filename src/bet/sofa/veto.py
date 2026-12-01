"""Analyst vetoes — the one channel a human read has into the machine's output.

A veto is the only thing an analyst may put into the pipeline. It can remove a
row; it can never promote one. Matching is *most general wins*: a veto whose
`market`/`subject`/`line`/`direction` are `None` covers every row on that
fixture, which is the normal shape — a sample that does not describe the
fixture is broken at every rung, not at one of them.

The predicate is shared rather than reimplemented per caller. It was not, until
2026-09-21: `run_coupon` matched vetoes and `run_confidence` did not look for
the file at all, so an analyst's veto reached `06_coupon.json` — the VALUE
singles, which the runbook says are not the coupon — and never reached
`08_confidence.json`, which is what the PDF the operator stakes is built from.
The only structured output an analyst had could not touch the product.
"""

import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Protocol

from pydantic import RootModel

from bet.sofa.contracts import LegRead, SheetRow, Veto

# A correct value the model does not use is a note, not a defect: a
# "DEFEKT:" resting on rest, a back-to-back, form, a streak, h2h or the table
# (10-28: "DEFEKT: dossier rest_days=1.0 ... Spurs na 2. nocy") removes nothing.
# report_check (the merge) and defect_sourced (the coupon) read this one rule.
FALSE_DEFECT = re.compile(
    r"rest_days|games_7d|games_14d|back[- ]to[- ]back|\bb2b\b|2\. noc|drug\w* noc|"
    # a streak; a best-of "seria" is taken out first (fact_sourced, 11-22)
    r"\bform[ay]?\b|\bseri[aię]\b|"
    r"\bh2h\b|\btabel|"
    # a rating one disagrees with (10-29: ~30 removals "DEFEKT: 05_sheet
    # FOOTBALL_RATING ... log strength gap") is the forbidden cross-league basis
    r"FOOTBALL_RATING|FOOTBALL_SCORE_MARKETS|strength gap|cup_strength|rating", re.I)
SERIES_FORMAT = re.compile(r"\b(?:bo\s?\d|best[_ ]of)\b", re.I)
SERIA = re.compile(r"\bseri[aię]\b", re.I)
# The artifact-defect tag ("DEFEKT: <file> <field> ..."), as the merge has
# read it since 10-26 (report_check.DEFECT_MARK); FALSE_DEFECT is checked on
# everything after it - a "DEFEKT: x; rating ..." is a rating read (review
# 2026-12-01: a clause rule would let a short tag carry any judgement).
DEFECT_TAG = re.compile(r"DEFEKT")


class _RowKey(Protocol):
    """What a veto and a read both carry: the row they cover."""

    @property
    def sofascore_event_id(self) -> int: ...
    @property
    def market(self) -> str | None: ...
    @property
    def subject(self) -> str | None: ...
    @property
    def line(self) -> float | None: ...
    @property
    def direction(self) -> str | None: ...


def veto_matches(
    veto: _RowKey,
    *,
    sofascore_event_id: int,
    market: str,
    subject: str,
    line: float | None,
    direction: str,
    period: int | None = None,
) -> bool:
    """Does this veto cover that (fixture, market, subject, line, direction)?

    `period` (a measured sport's leg, F7): a read naming a period covers only
    that period; a veto or read without one covers every period.

    Takes primitives rather than a `SheetRow` so the stages that carry rows as
    plain dicts — CONFIDENCE reads the sheet as JSON — use this predicate
    instead of writing a second one that drifts from it.
    """
    if veto.sofascore_event_id != sofascore_event_id:
        return False
    if veto.market is not None and veto.market != market:
        return False
    if veto.subject is not None and veto.subject != subject:
        return False
    if veto.line is not None and veto.line != line:
        return False
    if veto.direction is not None and veto.direction != direction:
        return False
    want = getattr(veto, "period", None)
    if want is not None and period is not None and want != period:
        return False
    return True


def _row_matches(veto: Veto, row: SheetRow) -> bool:
    return veto_matches(
        veto,
        sofascore_event_id=row.sofascore_event_id,
        market=row.market,
        subject=row.subject,
        line=row.line,
        direction=row.direction,
    )


def match_vetoes(row: SheetRow, vetoes: list[Veto]) -> list[Veto]:
    return [veto for veto in vetoes if _row_matches(veto, row)]


def find_unmatched_vetoes(sheet_rows: list[SheetRow], vetoes: list[Veto]) -> list[Veto]:
    """Vetoes that hit nothing.

    T27: reported, never swallowed. A veto matching no row is either a typo or
    a row that vanished between the read and the rebuild, and both are things
    the operator has to hear about — a silent no-op reads exactly like a
    veto that was applied.
    """
    return [
        veto
        for veto in vetoes
        if not any(_row_matches(veto, row) for row in sheet_rows)
    ]


def load_vetoes(path: Path | str) -> list[Veto]:
    """Read a `vetoes.json`. Absent or empty is the normal, healthy case."""
    p = Path(path)
    if not p.exists():
        return []
    data = p.read_text(encoding="utf-8")
    if not data.strip():
        return []
    return RootModel[list[Veto]].model_validate_json(data).root


def load_reads(path: Path | str) -> list[LegRead]:
    """Read a `reads.json` (contracts.LegRead). Absent or empty: no reads."""
    p = Path(path)
    if not p.exists():
        return []
    data = p.read_text(encoding="utf-8")
    if not data.strip():
        return []
    return RootModel[list[LegRead]].model_validate_json(data).root


def matching_reads(
    reads: list[LegRead],
    *,
    sofascore_event_id: int,
    market: str,
    subject: str,
    line: float | None,
    direction: str,
    period: int | None = None,
) -> list[LegRead]:
    """The reads that cover this row, with the veto's matching rule."""
    return [
        r
        for r in reads
        if veto_matches(
            r,
            sofascore_event_id=sofascore_event_id,
            market=market,
            subject=subject,
            line=line,
            direction=direction,
            period=period,
        )
    ]


def read_note(read: LegRead) -> dict[str, Any]:
    """A read as it rides on a leg (`reads`): verdict, author, reason, and
    when set its merge time and context tag (the view shows them)."""
    note: dict[str, Any] = {"verdict": read.verdict, "author": read.author,
                            "reason": read.reason}
    if read.read_at_utc:
        note["read_at_utc"] = read.read_at_utc
    if read.context:
        note["context"] = read.context
    if read.stability:
        note["stability"] = read.stability
        note["stability_reason"] = read.stability_reason
    return note


# CHWIEJNA wins over STABILNA, STABILNA over BRAK_PODSTAW: a leg any reader
# called shaky is shown and counted as shaky (the verifier may disagree).
_STABILITY_RANK = {"CHWIEJNA": 0, "STABILNA": 1, "BRAK_PODSTAW": 2}


def leg_stability(leg: Mapping[str, Any]) -> str:
    """The stability label of the reads riding on a leg ("-" when none
    carries one) - the ledger's `by_stability` key and the view's tag."""
    labels = [str(r.get("stability")) for r in leg.get("reads") or []
              if isinstance(r, Mapping) and r.get("stability") in _STABILITY_RANK]
    return min(labels, key=lambda x: _STABILITY_RANK[x], default="-")


def stability_note(reads: Iterable[Mapping[str, Any]]) -> tuple[str, str] | None:
    """(label, reason) of the deciding stability read (leg_stability's rule;
    the newest of that label) - None when no read carries one."""
    rs = [r for r in reads if isinstance(r, Mapping)
          and r.get("stability") in _STABILITY_RANK]
    if not rs:
        return None
    best = min(_STABILITY_RANK[str(r["stability"])] for r in rs)
    pick = max((r for r in rs if _STABILITY_RANK[str(r["stability"])] == best),
               key=lambda r: str(r.get("read_at_utc") or ""))
    return str(pick["stability"]), str(pick.get("stability_reason") or "")


def removal_context(leg: Mapping[str, Any]) -> str:
    """The context tags of the WATCH / NO_BET reads riding on a removed leg
    ("MARKET", "ABSENCES+MORALE"); "-" when none carries one (a defect, the
    automatic MODEL_ABOVE_OWN_SAMPLE)."""
    tags = sorted({str(r.get("context")) for r in leg.get("reads") or []
                   if isinstance(r, Mapping) and r.get("context")
                   and r.get("verdict") in ("WATCH", "NO_BET")})
    return "+".join(tags) or "-"


def defect_sourced(reason: str) -> bool:
    """Does a read's / veto's reason rest on a real artifact defect - a
    "DEFEKT" tag with no rest / form / streak / h2h / table / rating
    "defect" (FALSE_DEFECT) after it? The one rule of the merge
    (report_check.fact_sourced) and, from epochs.READ_REMOVALS_ANNOTATE, the
    only reason a read removes a leg."""
    tag = DEFECT_TAG.search(reason)
    if tag is None:
        return False
    tail = reason[tag.start():]
    if SERIES_FORMAT.search(tail):
        tail = SERIA.sub("", tail)
    return not FALSE_DEFECT.search(tail)


def read_refusal(reads: list[LegRead], annotate: bool = False) -> str | None:
    """Why the reads covering a row refuse it, or None: NO_BET (a veto by
    another name) and WATCH both remove the leg from the coupon. With
    `annotate` (epochs.READ_REMOVALS_ANNOTATE) only a read resting on an
    artifact defect (defect_sourced) removes; the rest is read_flag's."""
    if annotate:
        reads = [r for r in reads if defect_sourced(r.reason)]
    verdicts = {r.verdict for r in reads}
    if "NO_BET" in verdicts:
        return "READ_NO_BET"
    if "WATCH" in verdicts:
        return "WATCHED"
    return None


def read_flag(reads: list[LegRead], annotate: bool) -> str | None:
    """The refusal (READ_NO_BET / WATCHED) the reads would have made before
    epochs.READ_REMOVALS_ANNOTATE, on a leg the switch keeps - its
    annotation (`read_flag`, shown on the PDF / HTML, T-READ-FLAG-FORWARD).
    None off the switch, or when a defect read removes the leg anyway."""
    if not annotate or read_refusal(reads, annotate=True) is not None:
        return None
    return read_refusal(reads)


def veto_removes(veto: Veto) -> bool:
    """Under epochs.READ_REMOVALS_ANNOTATE: a veto removes its rows only as a
    sample that does not describe the fixture (SAMPLE_UNINFORMATIVE) or an
    artifact defect (defect_sourced) - a CONTEXT / PRICE / OTHER judgement
    becomes a NO_BET read (split_vetoes)."""
    return veto.reason_class == "SAMPLE_UNINFORMATIVE" or defect_sourced(veto.reason)


def split_vetoes(
    vetoes: list[Veto], annotate: bool,
) -> tuple[list[Veto], list[LegRead]]:
    """(vetoes that remove, judgement vetoes as NO_BET reads). Off the switch
    every veto removes, as before. On it, a judgement veto rides on its legs
    as an analyst's NO_BET read ("WETO <class>: <reason>") - the same
    annotation a judgement read gets, so a veto is no way around the switch."""
    if not annotate:
        return list(vetoes), []
    removing = [v for v in vetoes if veto_removes(v)]
    as_reads = [
        LegRead(
            sofascore_event_id=v.sofascore_event_id, market=v.market,
            subject=v.subject, line=v.line, direction=v.direction,
            verdict="NO_BET", author="analyst",
            reason=f"WETO {v.reason_class}: {v.reason}", context=v.context,
        )
        for v in vetoes if not veto_removes(v)
    ]
    return removing, as_reads
