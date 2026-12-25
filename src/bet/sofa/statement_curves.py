"""History curves and line evidence of two families of one-price statements:
Superbet's goals-and-corners statements (epochs.FOOTBALL_CORNER_COMBOS,
bet.sofa.football_corner_combos) and the tennis lead after N games
(epochs.TENNIS_AFTER_GAMES, bet.sofa.tennis_after_games).

No installed calibration ever held these keys, so each family's curves come
from its own FILE alone (``Family.file``), in fit_confidence's format, fitted
by scripts/sofa/fit_statement_curves.py on the Sofascore history of matches
before 2026-10-14, priced as of each match by the estimator SHEET uses and
graded by the function SETTLE uses. The line evidence of the days before the
switch is ``Family.backfill``: every price OFFER stored in ``unmapped_prices``
for these names, priced and graded the same way (from the switch on, the days'
own settled rows).

``for_day`` (run_confidence, fit_line_evidence): on a day a family's switch is
on (day and build clock) its keys are read from its file alone, and no pool
stands in for a hole (``no_pool_keys``); off, the calibration is returned as
it was. ``add_evidence`` puts the family's own entries into a line evidence
fit; every pooled number of the sport stays what the fit gave. A refit for a
coming day is staged as ``<stem>.next.<YYYY-MM-DD>.json`` with its
``effective_from`` - the same rule as football_sim_curves.path_for.
"""

from __future__ import annotations

import dataclasses
import gzip
import json
from collections.abc import Callable, Iterable, Iterator, Mapping
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from bet.sofa import epochs, timeutil
from bet.sofa.config import config_path

if TYPE_CHECKING:
    from bet.sofa.confidence import Calibration

SECTIONS = ("by_market", "by_market_direction", "thin_by_market_direction")
BACKFILL_DIR = Path(__file__).resolve().parents[3] / "data" / "line_evidence"


@dataclasses.dataclass(frozen=True)
class Family:
    """One family: its switch, keys, curve file and backfilled lines."""

    name: str
    sport: str
    markets: frozenset[str]
    file: str
    backfill: Path
    on: Callable[[str, datetime | None], bool]
    start: Callable[[], datetime | None]

    def owns(self, key: str) -> bool:
        """"<market>", "<market>|<DIR>" or an evidence key with a class
        prefix ("women:<market>|<DIR>") of this family."""
        return key.rpartition(":")[2].partition("|")[0] in self.markets


FAMILIES: tuple[Family, ...] = (
    Family("football_corner_combos", "football",
           epochs.FOOTBALL_CORNER_COMBO_MARKETS,
           "sofa_football_corner_combo_curves.json",
           BACKFILL_DIR / "football_corner_combo_lines.jsonl.gz",
           lambda d, at: epochs.football_corner_combos(d, at),
           lambda: epochs.FOOTBALL_CORNER_COMBOS_FROM_UTC),
    Family("tennis_after_games", "tennis",
           epochs.TENNIS_AFTER_GAMES_MARKETS,
           "sofa_tennis_after_games_curves.json",
           BACKFILL_DIR / "tennis_after_games_lines.jsonl.gz",
           lambda d, at: epochs.tennis_after_games(d, at),
           lambda: epochs.TENNIS_AFTER_GAMES_FROM_UTC),
)


def path_for(family: Family, date: str, build_at: datetime | None = None,
             main: Path | None = None) -> Path:
    """The curve file `date` reads: the staged one with the latest
    ``effective_from`` that the day and the build clock have both reached,
    else the installed one. A staged file without it is never read."""
    base = main if main is not None else config_path(family.file)
    at = build_at if build_at is not None else timeutil.now()
    best: tuple[datetime, Path] | None = None
    for path in sorted(base.parent.glob(f"{base.stem}.next.*.json")):
        eff = json.loads(path.read_text(encoding="utf-8")).get("effective_from")
        if not isinstance(eff, str):
            continue
        start = datetime.fromisoformat(eff.replace("Z", "+00:00"))
        if path.name != f"{base.stem}.next.{start:%Y-%m-%d}.json":
            raise ValueError(
                f"{path.name}: effective_from {eff!r} disagrees with the file name")
        if date < f"{start:%Y-%m-%d}" or at < start:
            continue
        if best is None or start > best[0]:
            best = (start, path)
    return best[1] if best else base


def _load(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    doc: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return doc


def _replace(family: Family, section: Mapping[str, Any] | None,
             new: Mapping[str, Any] | None) -> dict[str, Any]:
    kept = {k: v for k, v in (section or {}).items() if not family.owns(k)}
    kept.update({k: v for k, v in (new or {}).items() if family.owns(k)})
    return kept


def _no_pool(family: Family, doc: Mapping[str, Any]) -> set[str]:
    return set(family.markets) | {
        k for name in SECTIONS for k in (doc.get(name) or {}) if family.owns(k)}


def overlay(cal: Calibration, family: Family, doc: Mapping[str, Any]) -> Calibration:
    """`cal` with the family's keys read from `doc` alone, per class too (a
    class `doc` has no section for keeps no curve for them)."""
    by_class: dict[str, dict[str, Any]] = {}
    classes = doc.get("by_class") or {}
    for klass in [*cal.by_class, *(k for k in classes if k not in cal.by_class)]:
        section = dict(cal.by_class.get(klass) or {})
        theirs = classes.get(klass) or {}
        for name in SECTIONS:
            section[name] = _replace(family, section.get(name), theirs.get(name))
        section["no_pool_keys"] = sorted(
            set(section.get("no_pool_keys") or ()) | _no_pool(family, theirs))
        by_class[klass] = section
    return dataclasses.replace(
        cal,
        by_market=_replace(family, cal.by_market, doc.get("by_market")),
        by_market_direction=_replace(
            family, cal.by_market_direction, doc.get("by_market_direction")),
        thin_by_market_direction=_replace(
            family, cal.thin_by_market_direction,
            doc.get("thin_by_market_direction")),
        by_class=by_class,
        no_pool_keys=frozenset(cal.no_pool_keys | _no_pool(family, doc)),
        # the ceiling of an unproven market stays the one the day read
        unproven_ceiling=cal.unproven_ceiling_value(),
    )


def for_day(cal: Calibration, date: str, build_at: datetime | None = None,
            only: Family | None = None) -> Calibration:
    """The calibration `date` reads: the keys of every family whose switch is
    on from its own file (without the file: no curve), the rest unchanged."""
    for family in FAMILIES:
        if (only is None or family is only) and family.on(date, build_at):
            cal = overlay(cal, family, _load(path_for(family, date, build_at)))
    return cal


# --- line evidence --------------------------------------------------------------


def load_backfill(family: Family, path: Path | None = None) -> list[dict[str, Any]]:
    """The family's graded Superbet lines before its switch ([] when absent)."""
    p = path if path is not None else family.backfill
    if not p.exists():
        return []
    with gzip.open(p, "rt", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def backfill_rows(family: Family, lines: Iterable[Mapping[str, Any]], before: str,
                  cal: Calibration) -> Iterator[dict[str, Any]]:
    """line_evidence rows of the backfilled lines of days before `before` and
    before the switch's day (its own settled rows take over), each read
    through `cal` (the overlaid calibration) at its p."""
    from bet.sofa import line_evidence as le
    from bet.sofa.confidence import direction_key

    start = family.start()
    switch_day = f"{start:%Y-%m-%d}" if start is not None else None
    for r in lines:
        day = str(r["day"])
        if day >= before or (switch_day is not None and day >= switch_day):
            continue
        klass = r.get("klass") or None
        p = float(r["p"])
        market = str(r["market"])
        hit = cal.realised(market, p, family.sport, "OVER", klass)
        yield {"sport": family.sport,
               "key": le.evidence_key(direction_key(market, "OVER"), klass),
               "p": p, "y": int(r["y"]), "game": f"{day}:{r['eid']}",
               "base": None if hit is None else float(hit[0]),
               "odds": float(r["odds"])}


def merge_evidence(family: Family, fitted: dict[str, Any],
                   own: Mapping[str, Any]) -> None:
    """Put `own`'s keys and bands of the family into the fit `fitted` (in
    place); a key without lines has no entry, pooled numbers stay."""
    for part in ("keys", "bands"):
        into = fitted.setdefault(part, {}).setdefault(family.sport, {})
        for key in [k for k in into if family.owns(k)]:
            del into[key]
        theirs = (own.get(part) or {}).get(family.sport) or {}
        into.update({k: v for k, v in theirs.items() if family.owns(k)})


def add_evidence(
    fitted: dict[str, Any], cal: Calibration, before: str, days: Iterable[str],
    sheet_rows: Callable[[list[str], Calibration], Iterable[Mapping[str, Any]]],
) -> dict[str, int]:
    """fit_line_evidence: every family switched on for `before` gets its own
    entries - its backfilled lines and, from the switch's day on, its settled
    rows (`sheet_rows(days, cal)`). Returns {family: backfilled lines}."""
    from bet.sofa import line_evidence as le

    used: dict[str, int] = {}
    for family in FAMILIES:
        if not family.on(before, None):
            continue
        own_cal = for_day(cal, before, only=family)
        lines = load_backfill(family)
        start = family.start()
        live = [d for d in days if start is not None and d >= f"{start:%Y-%m-%d}"]
        merge_evidence(family, fitted, le.fit([
            *backfill_rows(family, lines, before, own_cal),
            *(dict(r) for r in sheet_rows(live, own_cal)
              if r["sport"] == family.sport and family.owns(str(r["key"])))]))
        used[family.name] = len(lines)
    return used
