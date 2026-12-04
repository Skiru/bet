"""The football sample window (epochs.FOOTBALL_SAMPLE_WINDOW_FROM_UTC).

For the families of ``config/sofa_football_sample_window.json`` (and only
them) SHEET's *sample part* of the centre is the half-life-weighted mean of
each side's newest ``n`` observations instead of the equal-weight newest-10
mean, shrunk toward SHEET's own prior with the Kish effective n and the
family's own K, then blended with the rating at the family's own W. Measured
2026-12-04 (trends_football final_recipe: docs/sofa/evidence/
statystyka_2026-12-04/trends_football.md): a side's corners in each half,
cards points, shots and offsides priced on their own recipe beat today's
newest-10 / installed K-W out of sample; every other family is not listed
and prices as before. A match total (``*_total``) may be listed too: both
sides' windows pool, a shared match once.

What the window is made of. SAMPLES writes, beside a football fixture's
sample, each side's matches OLDER than the sample up to the family's window
(``FixtureSamples.window_metrics``), walked and admitted by exactly the
sample's own code (samples.get_historical_events / process_historical_event:
friendlies, awarded results, the reserve / one-squad rules and the conflict
cut, the identity gate per family). SHEET puts the sample's own observations
first and the older ones after them (``merge_side``), corrects them as it
corrects the sample (opponent_correction) and reads ``pooled_mean``.

What it is not. CONFIDENCE's gates, the dossier, the leg forecast and the
row's ``sample_*`` fields keep reading the newest-10 sample; the prior, the
dispersion and every term after the sample centre are SHEET's own. The cache
replay the curves are fitted on carries the rule under calibrate_from_cache
--football-sample-window (flag key ``football_sample_window``, pooled_mean_of
on the history's values); prepare_refit warns on install while the switch is
on and the staged fit's replay lacks it.

A family added after the switch went live carries its own ``from_utc``: it
is in force only from that day and build clock (read like epochs' switches,
``SampleWindow.as_of``), so a recipe measured later never moves into a day
already built. fouls_1h_total joined from 2026-12-05 00:00Z (fouls_remeasure,
trends_football.md section 10, after the partial-feed fouls floor).
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from bet.sofa import timeutil
from bet.sofa.config import config_path
from bet.sofa.contracts import MetricSample, Observation

CONFIG_FILE = "sofa_football_sample_window.json"


PRIORS = ("static", "running")


@dataclass(frozen=True)
class WindowCell:
    """One family's centre recipe: up to ``n`` observations a side (fewer
    than the sample's ten: its newest ``n``), weight 0.5^(rank / half_life)
    (``half_life`` None: equal weights), shrink K ``k`` toward the ``prior`` ("static":
    SHEET's own lookup, sofa_league_baselines.json; "running": the rating
    book's league rate, falling back to the static one), rating weight ``w``
    (None: the installed W). ``from_utc``: the family's own start, for a
    recipe added after the switch went live (None: the switch's own)."""

    family: str
    n: int
    half_life: float | None
    k: float
    w: float | None
    prior: str = "static"
    from_utc: datetime | None = None

    def in_force(self, date: str, at: datetime) -> bool:
        """On the day being built (``date``, YYYY-MM-DD) at the build clock
        ``at``: always without ``from_utc``, else from its day and clock -
        epochs._audit_1023_on's reading."""
        return self.from_utc is None or (
            date >= self.from_utc.strftime("%Y-%m-%d") and at >= self.from_utc)

    def weight(self, rank: int) -> float:
        return 1.0 if self.half_life is None else 0.5 ** (rank / self.half_life)


@dataclass(frozen=True)
class SampleWindow:
    cells: Mapping[str, WindowCell]
    path: str | None = None

    def cell(self, market: str) -> WindowCell | None:
        return self.cells.get(market)

    def as_of(self, date: str, at: datetime | None = None) -> SampleWindow:
        """The families in force for the day being built and the build clock
        (``at`` None: now) - WindowCell.in_force."""
        clock = at if at is not None else timeutil.now()
        return SampleWindow({f: c for f, c in self.cells.items()
                             if c.in_force(date, clock)}, self.path)

    @property
    def families(self) -> frozenset[str]:
        return frozenset(self.cells)

    def wide_families(self, sample_n: int) -> frozenset[str]:
        """The families whose window reaches past the sample's ``sample_n``
        matches - the only ones SAMPLES widens (a window of ``sample_n`` or
        fewer is the sample's own newest matches)."""
        return frozenset(f for f, c in self.cells.items() if c.n > sample_n)

    def wide_n(self, sample_n: int) -> int:
        """How many matches a side's walk reads: the longest window past the
        sample (0: none)."""
        return max((c.n for c in self.cells.values() if c.n > sample_n),
                   default=0)

    def sample_metrics(self, collected: Iterable[str],
                       sample_n: int) -> set[str]:
        """The metrics SAMPLES widens among ``collected``: the wide families
        and, for a match total, its ``_for`` metric (the for / against split
        the opponent correction of a total reads), each only when
        collected."""
        have = set(collected)
        out: set[str] = set()
        for fam in self.wide_families(sample_n):
            if fam not in have:
                continue
            out.add(fam)
            fm = for_metric(fam)
            if fm is not None and fm in have:
                out.add(fm)
        return out


def for_metric(market: str) -> str | None:
    """``corners_total`` -> ``corners_for``; None for any other market."""
    if not market.endswith("_total"):
        return None
    return market[: -len("_total")] + "_for"


def parse(data: Mapping[str, Any], path: str | None = None) -> SampleWindow:
    fams = data.get("families")
    if not isinstance(fams, Mapping) or not fams:
        raise ValueError(f"{path or CONFIG_FILE}: no 'families'")
    cells: dict[str, WindowCell] = {}
    for fam, raw in fams.items():
        if not isinstance(raw, Mapping):
            raise ValueError(f"{path or CONFIG_FILE}: {fam} is not an object")
        n = int(raw["n"])
        h_raw = raw.get("half_life")
        half_life = None if h_raw is None else float(h_raw)
        k = float(raw["k"])
        w_raw = raw.get("w")
        w = None if w_raw is None else float(w_raw)
        prior = str(raw.get("prior", "static"))
        f_raw = raw.get("from_utc")
        from_utc = (None if f_raw is None else
                    datetime.fromisoformat(str(f_raw).replace("Z", "+00:00")))
        if from_utc is not None and from_utc.tzinfo is None:
            raise ValueError(f"{path or CONFIG_FILE}: {fam} from_utc "
                             f"{f_raw!r} has no time zone")
        if (n < 1 or (half_life is not None and half_life <= 0) or k < 0
                or (w is not None and not 0 <= w <= 1) or prior not in PRIORS):
            raise ValueError(f"{path or CONFIG_FILE}: {fam} out of range "
                             f"(n={n}, half_life={half_life}, k={k}, w={w}, "
                             f"prior={prior!r})")
        cells[str(fam)] = WindowCell(str(fam), n, half_life, k, w, prior,
                                     from_utc)
    return SampleWindow(cells, path)


def load(directory: Path | None = None, *, date: str | None = None,
         at: datetime | None = None) -> SampleWindow:
    """The installed window (read only while the switch is on); with
    ``date`` only the families in force for that day at the build clock
    ``at`` (None: now) - SampleWindow.as_of. Every pipeline caller passes
    the day it builds."""
    path = (directory / CONFIG_FILE if directory is not None
            else config_path(CONFIG_FILE))
    window = parse(json.loads(path.read_text(encoding="utf-8")), str(path))
    return window if date is None else window.as_of(date, at)


def _newest_first(obs: Iterable[Observation]) -> list[Observation]:
    # stable: equal dates keep the sample's own order
    return sorted(obs, key=lambda o: o.match_date_utc, reverse=True)


def merge_side(base: Sequence[Observation], older: Sequence[Observation],
               n: int | None = None) -> list[Observation]:
    """One side's window: its sample's observations, then the older ones not
    already there (one match once), newest first, the newest ``n``."""
    seen = {o.sofascore_event_id for o in base}
    out = _newest_first(
        [*base, *(o for o in older if o.sofascore_event_id not in seen)])
    return out if n is None else out[:n]


def merged_metrics(
    metrics: Mapping[str, MetricSample],
    window_metrics: Mapping[str, MetricSample] | None,
    window: SampleWindow,
) -> dict[str, MetricSample]:
    """The fixture's metrics with each family's sides made its window: the
    sample's observations grown by the older ones SAMPLES wrote (when it
    did), cut to the family's ``n`` a side (a window shorter than the sample
    is its newest ``n``). A ``_for`` metric carried only for a total's split
    is grown, not cut; every other metric is the sample as it is."""
    out = dict(metrics)
    older_by = dict(window_metrics or {})
    for name in sorted(set(window.cells) | set(older_by)):
        base = metrics.get(name)
        if base is None:
            continue
        older = older_by.get(name)
        cell = window.cell(name)
        n = cell.n if cell is not None else None
        h2h_seen = {o.sofascore_event_id for o in base.h2h}
        out[name] = MetricSample(
            metric=name,
            side_a=merge_side(base.side_a, older.side_a if older else [], n),
            side_b=merge_side(base.side_b, older.side_b if older else [], n),
            h2h=[*base.h2h, *(o for o in (older.h2h if older else [])
                              if o.sofascore_event_id not in h2h_seen)],
        )
    return out


@dataclass(frozen=True)
class WindowMean:
    mean: float
    n_eff: float
    n_used: int


def pooled_mean(sides: Sequence[Sequence[Observation]],
                cell: WindowCell) -> WindowMean | None:
    """The half-life-weighted mean and Kish n_eff of ``sides`` (each newest
    first): a side's newest ``cell.n`` at weight 0.5^(rank / half_life); a
    match already read from an earlier side counts once, at that side's rank
    (a match total: the shared match of both histories, an h2h match). The
    measured estimator (trends_football analyze.wmean)."""
    return pooled_mean_of(
        [[(o.sofascore_event_id, o.value) for o in _newest_first(side)[: cell.n]]
         for side in sides], cell)


def pooled_mean_of(sides: Sequence[Sequence[tuple[int, float]]],
                   cell: WindowCell) -> WindowMean | None:
    """pooled_mean on ``(event id, value)`` pairs, each side already newest
    first - the one estimator, shared by SHEET (pooled_mean) and the cache
    replay (calibrate_from_cache --football-sample-window), whose histories
    are values, not Observations."""
    seen: set[int] = set()
    sw = sw2 = sx = 0.0
    used = 0
    for side in sides:
        for rank, (event_id, value) in enumerate(side[: cell.n]):
            if event_id in seen:
                continue
            seen.add(event_id)
            w = cell.weight(rank)
            sw += w
            sw2 += w * w
            sx += w * value
            used += 1
    if used == 0 or sw <= 0 or not math.isfinite(sx):
        return None
    return WindowMean(sx / sw, sw * sw / sw2, used)


def rule(cell: WindowCell, wm: WindowMean, marker: str, prior_used: str,
         centre_no_window: float | None) -> dict[str, Any]:
    """The row's ``sample_window_rule``: the recipe, what the window held,
    the prior the shrink read ("static", "running", or "static_fallback" -
    a running recipe whose book had no rate) and the row's centre through
    the same chain on the newest-10 sample (the forward test's shadow)."""
    return {"rule": marker, "family": cell.family, "n_used": wm.n_used,
            "n_eff": round(wm.n_eff, 2), "half_life": cell.half_life,
            "k": cell.k, "w": cell.w, "prior": prior_used,
            "window_mean": round(wm.mean, 4),
            "centre_no_window": (round(centre_no_window, 4)
                                 if centre_no_window is not None else None)}
