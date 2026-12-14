#!/usr/bin/env python3
"""Metadata study (docs/sofa/evidence/meta_prereg_2026-12-14.md): the tennis
adapter - T1 (court speed: tournament belief on the serve-point logit + an
indoor bit in the cell, s.8.4). T2 / T3 / T4 are declared (specs) and NOT
implemented yet (``feature_rows`` raises): see
``data/measure_meta_2026-12-14/state_tennis_cs2_vb.md``.

Baseline (s.6): ``tennis_point_model`` exactly as SHEET prices the point-model
keys - ``PointModel`` with the ITF decider by round (TENNIS_ITF_DECIDER,
live from 2026-12-05), walked forward over ``load_point_history``'s matches
of the frozen copy; each match forecast from the state before its start.
The 4,000-simulation read is replaced by ``N_SIMS`` (s.6 "mniej symulacji -
identycznie we wszystkich ramionach") with common random numbers: every arm
simulates the same matches in the same batches with the same seeds, and each
match's form draws come from its own event-id seed.

``dump`` (job Q7, heavy-lock): one pass over the listings (the production
loader's sources and order) keeping each match's ``groundType``; writes
``data/measure_meta_2026-12-14/tennis/history.pkl``. ``price`` (job Q7): the
base walk and the three candidate walks (``tournament_var`` in {0.01, 0.02,
0.05}, s.18a, with the indoor cell), simulated, to ``prices.npz`` /
``prices_meta.pkl``. The harness stages read only those files.

T1 rows (matches from 2025-01-01, completed best of three, both players seen
by the serve rating): ``games_set1_total`` / ``games_set2_total`` OVER and
``handicap_games_won_set1`` / ``_set2`` (home) at the base model's 25 / 50 /
75 % lines (binary); the 18 serve keys as NB counts (mean from the
simulation, alpha the base mixture's, identical in every arm) where the match
has serve statistics. Mode ``replace``: x = link c_cand - link c_base per grid
value.

As of t_b (00:00Z of the match day, s.4.2): both the base and every
candidate forecast a match from the model state taught by matches starting
<= t_b - 4 h (s.7 tennis) - the tournament belief, S / R and the cells; no
round of the same day (production builds at ~06:00Z, so this is the
build-time state, slightly older). Indoor cell: surface +
"_indoor" when ``groundType`` holds "indoor"; a bare "Hard" is its own level
"hard_unknown" (s.8.4).
"""

from __future__ import annotations

import argparse
import json
import math
import pickle
import sqlite3
import sys
from collections.abc import Sequence
from dataclasses import astuple, dataclass, replace
from functools import cached_property
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from bet.sofa import tennis_point_model as tpm
from bet.sofa.listing_index import iter_indexed_events
from scripts.sofa import measure_meta as mm

F64 = npt.NDArray[np.float64]

DB = mm.REPO / "data/refit_2026-12-09/sofa.db"
OUT = mm.STUDY_DIR / "tennis"
HISTORY = OUT / "history.pkl"
PRICES = OUT / "prices.pkl"
ROWS_FROM = mm._ep("2025-01-01")
CUT_H = 4  # tennis: matches starting <= t_b - 4 h (s.7)
N_SIMS = 1000  # per match and arm (production 4,000; s.6)
BATCH = 400  # matches per simulate() call
QUANTILES = (0.25, 0.5, 0.75)
T1_GRID = (0.01, 0.02, 0.05)  # SERVE tournament_var, s.18a
SET_K = 1000
LINE_MARKETS = ("games_set1_total", "games_set2_total", "handicap_games_won_set1",
                "handicap_games_won_set2")
SERVE_KEYS = tuple(sorted(tpm.SERVE_MARKETS))


def t_b_of(ts: int) -> int:
    return int(ts // 86400 * 86400)  # 00:00Z of the match day (s.4.2)


def surface_cell(surface: str, ground: str) -> str:
    """The candidate's surface level: indoor apart, a bare 'Hard' unknown."""
    g = ground.strip().lower()
    if "indoor" in g:
        return f"{surface}_indoor"
    if g == "hard":
        return f"{surface}_unknown"
    return surface


# --------------------------------------------------------------------------
# dump
def dump(db: Path = DB, out: Path = HISTORY) -> dict[str, Any]:
    """load_point_history's matches (same sources, same newest-wins rule)
    plus each match's groundType."""
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    seen: dict[int, tpm.PointMatch] = {}
    ground: dict[int, str] = {}
    try:
        fetched: dict[int, str] = {}
        for events_json, fetched_at in conn.execute(
            "SELECT events_json, fetched_at FROM sofa_entity_events "
            "WHERE kind = 'last' AND events_json LIKE '%\"slug\": \"tennis\"%'"
        ):
            for event in json.loads(events_json).get("events", []):
                eid = event.get("id") if isinstance(event, dict) else None
                match = tpm.point_match_from_event(event)
                if match is not None:
                    seen[match.event_id] = match
                    ground[match.event_id] = str(event.get("groundType") or "")
                if isinstance(eid, int):
                    fetched[eid] = str(fetched_at)
        for event in iter_indexed_events(conn, fetched, sport="tennis"):
            match = tpm.point_match_from_event(event)
            if match is not None:
                seen[match.event_id] = match
                ground[match.event_id] = str(event.get("groundType") or "")
            else:
                seen.pop(event["id"], None)
        ids = sorted(seen)
        for i in range(0, len(ids), 900):
            chunk = ids[i : i + 900]
            marks = ",".join("?" * len(chunk))
            for eid, stats_json in conn.execute(
                "SELECT sofascore_event_id, statistics_json FROM sofa_event_stats "
                f"WHERE sofascore_event_id IN ({marks}) "
                "AND statistics_json IS NOT NULL", chunk,
            ):
                parsed = tpm.parse_serve_stats(stats_json)
                if parsed is not None:
                    seen[int(eid)] = tpm._with_serve(seen[int(eid)], parsed)
    finally:
        conn.close()
    rows = sorted(
        (m for m in seen.values() if m.ts < mm.END_TS), key=lambda m: (m.ts, m.event_id)
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as f:
        pickle.dump(
            [(_plain(m), ground.get(m.event_id, "")) for m in rows], f,
            protocol=pickle.HIGHEST_PROTOCOL,
        )
    return {"matches": len(rows), "with_serve": sum(1 for m in rows if m.home)}


def _plain(m: tpm.PointMatch) -> tuple[Any, ...]:
    return astuple(m)


def _side(t: Any) -> tpm.SideServe | None:
    return None if t is None else tpm.SideServe(*t)


def load_history(path: Path = HISTORY) -> list[tuple[tpm.PointMatch, str]]:
    with path.open("rb") as f:
        raw = pickle.load(f)
    out = []
    for t, g in raw:
        vals = list(t)
        vals[13], vals[14] = _side(vals[13]), _side(vals[14])
        m = tpm.PointMatch(*vals)
        out.append((m, str(g)))
    return out


# --------------------------------------------------------------------------
# walks (base / candidate), as of t_b for the candidate's tournament term
def base_model() -> tpm.PointModel:
    return tpm.PointModel(deciders=tpm.DeciderBook(by_round=True))


def candidate_model(tournament_var: float) -> tpm.PointModel:
    m = base_model()
    m.serve = tpm.LogitRating(
        replace(tpm.SERVE_PARAMS, tournament_var=tournament_var), returner_sign=-1.0
    )
    return m


def walk(
    matches: Sequence[tpm.PointMatch], wanted: set[int], model: tpm.PointModel
) -> dict[int, tpm.MatchForecast]:
    """Every wanted match forecast from the model state as of its t_b: only
    matches starting <= t_b - 4 h have taught it (s.4.2, s.7 - tennis), so
    no round of the same day and no late match of the evening before.
    Identical for the base and every candidate."""
    out: dict[int, tpm.MatchForecast] = {}
    todo = sorted((m for m in matches if m.event_id in wanted),
                  key=lambda m: (m.ts, m.event_id))
    i = 0
    for m in todo:
        cut = t_b_of(m.ts) - CUT_H * 3600
        while i < len(matches) and matches[i].ts <= cut:
            model.update(matches[i])
            i += 1
        out[m.event_id] = model.forecast(m)
    return out


def with_indoor(m: tpm.PointMatch, ground: str) -> tpm.PointMatch:
    return replace(m, surface=surface_cell(m.surface, ground))


# --------------------------------------------------------------------------
# reading a batch of simulations
@dataclass(frozen=True)
class Read:
    """Per match: line p (by row key tail) and serve-count mean / variance."""

    p: dict[tuple[str, int, int], float]
    mean: dict[tuple[str, int, int], float]
    var: dict[tuple[str, int, int], float]


def _games_rows(sim: tpm.SimResult, s: slice) -> dict[str, tuple[F64, F64]]:
    g, sp = sim.games[s], sim.sets_played[s]
    out = {}
    for k in (0, 1):
        played = (sp > k).astype(float)
        out[f"games_set{k + 1}_total"] = (g[:, k, :].sum(axis=1).astype(float), played)
        out[f"handicap_games_won_set{k + 1}"] = (
            (g[:, k, 0] - g[:, k, 1]).astype(float), played)
    return out


def quantile_lines(values: F64, mask: F64, handicap: bool) -> list[float]:
    v = np.sort(values[mask > 0])
    if not len(v):
        return []
    cuts = {math.floor(float(v[int(q * (len(v) - 1))])) + 0.5 for q in QUANTILES}
    return sorted(-c for c in cuts) if handicap else sorted(cuts)


def serve_moments(
    f: tpm.MatchForecast, sim: tpm.SimResult, s: slice
) -> dict[tuple[str, int], tuple[float, float]]:
    """(market, side) -> (mean, variance) of the count: NB with the
    production shapes given each simulation's serve points, mixed over the
    simulations (per-set keys conditional on the set being played)."""
    out: dict[tuple[str, int], tuple[float, float]] = {}
    ra = np.array([f.home.ace_rate, f.away.ace_rate])
    rd = np.array([f.home.df_rate, f.away.df_rate])
    for scope in (0, 1, 2):
        if scope == 0:
            sp = sim.serve_points[s].sum(axis=1).astype(float)
            mask = np.ones(len(sp), bool)
            sa, sd = tpm.NB_SHAPE["aces"], tpm.NB_SHAPE["dfs"]
        else:
            sp = sim.serve_points[s][:, scope - 1, :].astype(float)
            mask = sim.sets_played[s] >= scope
            sa, sd = tpm.NB_SHAPE["aces_set"], tpm.NB_SHAPE["dfs_set"]
        if not mask.any():
            continue
        ma, md = (sp * ra)[mask], (sp * rd)[mask]
        tag = "" if scope == 0 else f"_set{scope}"
        for stat, parts in (("aces", ((ma, sa),)), ("double_faults", ((md, sd),)),
                            ("serve_points", ((ma, sa), (md, sd)))):
            for side, cols in ((0, (0,)), (1, (1,)), (-1, (0, 1))):
                mean_i = sum(m[:, c] for m, _ in parts for c in cols)
                var_i = sum(
                    m[:, c] + m[:, c] ** 2 / sh for m, sh in parts for c in cols
                )
                mu = float(np.mean(mean_i))
                var = float(np.mean(var_i) + np.var(mean_i))
                kind = "total" if side < 0 else "for"
                out[(f"{stat}{tag}_{kind}", side)] = (mu, var)
    return out


def simulate_batch(
    forecasts: Sequence[tpm.MatchForecast], ids: Sequence[int], seed: int
) -> tpm.SimResult:
    """One simulate() call for a batch (one decider format); each match's
    serve draws from its own event-id seed, the rally stream from `seed`."""
    pas, pbs = [], []
    for f, eid in zip(forecasts, ids, strict=True):
        pa, pb = tpm.draw_serve_probabilities(
            f, N_SIMS, np.random.default_rng(eid % 2**31))
        pas.append(pa)
        pbs.append(pb)
    rng = np.random.default_rng(seed)
    return tpm.simulate(np.concatenate(pas), np.concatenate(pbs), rng,
                        forecasts[0].decider_tiebreak)


# --------------------------------------------------------------------------
# price (job Q7): base + candidates
def price(history: Path = HISTORY, out: Path = PRICES) -> dict[str, Any]:
    hist = load_history(history)
    matches = [m for m, _ in hist]
    ground = {m.event_id: g for m, g in hist}
    wanted = {m.event_id for m in matches
              if m.ts >= ROWS_FROM and m.completed and m.best_of in (3, None)}
    arms: dict[str, dict[int, tpm.MatchForecast]] = {
        "base": walk(matches, wanted, base_model())}
    cand_matches = [with_indoor(m, ground[m.event_id]) for m in matches]
    for g in T1_GRID:
        arms[f"g{g}"] = walk(cand_matches, wanted, candidate_model(g))
    base = arms["base"]
    keep = sorted(
        (e for e in wanted
         if base[e].home.serve_points_seen > 0 and base[e].away.serve_points_seen > 0),
    )
    by_fmt: dict[bool, list[int]] = {True: [], False: []}
    for e in keep:
        by_fmt[base[e].decider_tiebreak].append(e)
    lines: dict[int, list[tuple[str, int, float]]] = {}
    reads: dict[str, dict[int, Read]] = {a: {} for a in arms}
    for fmt, eids in by_fmt.items():
        for b0 in range(0, len(eids), BATCH):
            batch = eids[b0 : b0 + BATCH]
            seed = 2 * b0 + int(fmt)  # identical in every arm (CRN)
            for arm, fc in arms.items():
                fs = [replace(fc[e], decider_tiebreak=fmt) for e in batch]
                sim = simulate_batch(fs, batch, seed)
                for j, e in enumerate(batch):
                    s = slice(j * N_SIMS, (j + 1) * N_SIMS)
                    gr = _games_rows(sim, s)
                    if arm == "base":
                        rows = []
                        for mk, (v, pl) in gr.items():
                            for ln in quantile_lines(v, pl, mk.startswith("handicap")):
                                rows.append((mk, int(round(ln * 10)), ln))
                        lines[e] = rows
                    p: dict[tuple[str, int, int], float] = {}
                    for mk, code, ln in lines[e]:
                        v, pl = gr[mk]
                        dec = pl > 0
                        if mk.startswith("handicap"):
                            won = (v + ln > 0)[dec]
                        else:
                            won = (v > ln)[dec]
                        p[(mk, code, 0 if mk.startswith("handicap") else -1)] = (
                            float(won.mean()) if dec.any() else math.nan)
                    mom = serve_moments(fc[e], sim, s)
                    reads[arm][e] = Read(
                        p,
                        {(k, 0, sd): v[0] for (k, sd), v in mom.items()},
                        {(k, 0, sd): v[1] for (k, sd), v in mom.items()},
                    )
    keep_set = set(keep)
    meta = {m.event_id: (m.ts, m.tier, m.female, m.surface, ground.get(m.event_id, ""),
                m.tournament or 0, m.home_id, m.away_id, m.qualifying)
            for m in matches if m.event_id in keep_set}
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as f:
        pickle.dump({"lines": lines,
                     "reads": {a: {e: astuple(r) for e, r in d.items()}
                               for a, d in reads.items()},
                     "meta": meta}, f, protocol=pickle.HIGHEST_PROTOCOL)
    return {"matches": len(keep), "arms": list(arms)}


# --------------------------------------------------------------------------
# outcomes (pure)
def t1_outcomes(m: tpm.PointMatch, lines: Sequence[tuple[str, int, float]]
                ) -> dict[tuple[str, int, int], float]:
    out: dict[tuple[str, int, int], float] = {}
    for mk, code, ln in lines:
        k = 0 if "set1" in mk else 1
        if k >= len(m.sets):
            continue
        a, b = m.sets[k]
        if mk.startswith("handicap"):
            out[(mk, code, 0)] = float(a - b + ln > 0)
        else:
            out[(mk, code, -1)] = float(a + b > ln)
    if m.home is None or m.away is None:
        return out
    for key in SERVE_KEYS:
        stat, scope, per = tpm._serve_market(key) or ("", 0, False)
        sides = ((0, m.home), (1, m.away))

        def count(sv: tpm.SideServe) -> int | None:
            if scope == 0:
                a_, d_ = sv.aces, sv.dfs
            else:
                a_ = sv.set_aces[scope - 1] if len(sv.set_aces) >= scope else None
                d_ = sv.set_dfs[scope - 1] if len(sv.set_dfs) >= scope else None
            if stat == "aces":
                return a_
            if stat == "dfs":
                return d_
            return None if a_ is None or d_ is None else a_ + d_

        if scope and len(m.sets) < scope:
            continue
        vals = {i: count(sv) for i, sv in sides}
        if per:
            for i in (0, 1):
                if vals[i] is not None:
                    out[(key, 0, i)] = float(vals[i] or 0)
        elif vals[0] is not None and vals[1] is not None:
            out[(key, 0, -1)] = float((vals[0] or 0) + (vals[1] or 0))
    return out


# --------------------------------------------------------------------------
# the adapter
T1 = mm.FamilySpec(
    family="T1",
    markets={**dict.fromkeys(LINE_MARKETS, "binary"),
             **dict.fromkeys(SERVE_KEYS, "count")},
    primary_market="games_set1_total",
    features=("link_cand_minus_base",),
    direction=(0,),
    c_mat=0.02,
    mode="replace",
    grid=T1_GRID,
    bucket="abs_eta",
    tau=0.05,  # s.7: tennis serve-point logit
    shared_component=False,
)
T2 = mm.FamilySpec("T2", {"tiebreaks_total": "binary", "sets_total": "binary",
                          "games_total": "binary", "games_won_for": "binary"},
                   "sets_total", ("neighbours",), (0,), 0.02, mode="replace",
                   grid=(0.25, 0.5, 1.0, 2.0))
T3 = mm.FamilySpec("T3", {"sets_total": "binary", "games_total": "binary",
                          "games_won_for": "binary"},
                   "sets_total", ("neighbours",), (0,), 0.02, mode="replace",
                   grid=(1200.0, 2400.0, 4800.0), bucket="natural",
                   shared_component=False)
T4 = mm.FamilySpec("T4", {"games_won_for": "points", "games_total": "points"},
                   "games_won_for", ("pair",), (0,), 0.03, mode="offset",
                   grid=(0.5, 1, 2, 3, 5, 8, 12, 20, 30, 50, 80, 120, 200, 300,
                         500, 1000, math.inf),
                   control_markets=("games_total",))
NOT_IMPLEMENTED = ("T2", "T3", "T4")


class TennisAdapter:
    sport = "tennis"

    def __init__(self, history: Path = HISTORY, prices: Path = PRICES) -> None:
        self.specs: dict[str, mm.FamilySpec] = {"T1": T1, "T2": T2, "T3": T3, "T4": T4}
        self.history_path, self.prices_path = history, prices
        self.sources = (history, prices)

    def _need(self, family: str) -> None:
        if family in NOT_IMPLEMENTED:
            raise NotImplementedError(f"{family}: adapter not implemented yet")

    @cached_property
    def prices(self) -> dict[str, Any]:
        with self.prices_path.open("rb") as f:
            doc: dict[str, Any] = pickle.load(f)
        return doc

    @cached_property
    def matches(self) -> dict[int, tpm.PointMatch]:
        keep = set(self.prices["meta"])
        return {m.event_id: m for m, _ in load_history(self.history_path)
                if m.event_id in keep}

    def _read(self, arm: str, e: int) -> Read:
        return Read(*self.prices["reads"][arm][e])

    def _rows(self) -> list[tuple[int, mm.RowKey, float, float]]:
        """(event, key, base centre, base dispersion) of every T1 row."""
        out = []
        for e, m in self.matches.items():
            b = self._read("base", e)
            y = t1_outcomes(m, self.prices["lines"][e])
            for (mk, code, side), p in b.p.items():
                if math.isfinite(p):
                    out.append((e, (e, mk, code, side), min(max(p, 1e-4), 1 - 1e-4),
                                math.nan))
            for (mk, _, side), mu in b.mean.items():
                if (mk, 0, side) in y and mu > 0:
                    var = b.var[(mk, 0, side)]
                    alpha = max((var - mu) / mu**2, 1e-6)
                    out.append((e, (e, mk, 0, side), mu, alpha))
        return out

    def baseline_rows(self, family: str) -> list[mm.BaselineRow]:
        self._need(family)
        rows = []
        for e, k, c, d in self._rows():
            m = self.matches[e]
            rows.append(mm.BaselineRow(
                e, m.ts, t_b_of(m.ts), m.tournament or 0, k[1], k[2], k[3], c, d,
                0, m.home_id if k[3] != 1 else m.away_id))
        return rows

    def feature_rows(self, family: str, level: str, grid_value: float | None
                     ) -> dict[mm.RowKey, tuple[float, ...]]:
        self._need(family)
        arm = f"g{grid_value}"
        out: dict[mm.RowKey, tuple[float, ...]] = {}
        for e, k, c, _ in self._rows():
            r = self._read(arm, e)
            if k[1] in LINE_MARKETS:
                pc = r.p.get((k[1], k[2], k[3]), math.nan)
                if math.isfinite(pc):
                    pc = min(max(pc, 1e-4), 1 - 1e-4)
                    out[k] = (math.log(pc / (1 - pc)) - math.log(c / (1 - c)),)
            else:
                mu = r.mean.get((k[1], 0, k[3]), math.nan)
                if math.isfinite(mu) and mu > 0:
                    out[k] = (math.log(mu) - math.log(c),)
        return out

    def outcomes(self, family: str) -> dict[mm.RowKey, float]:
        self._need(family)
        out: dict[mm.RowKey, float] = {}
        for e, m in self.matches.items():
            for (mk, code, side), v in t1_outcomes(m, self.prices["lines"][e]).items():
                out[(e, mk, code, side)] = v
        return out

    def clusters(self, family: str) -> dict[int, tuple[tuple[int, ...], ...]]:
        """s.10 P1 tennis: player x tournament week."""
        return {e: ((m.home_id, m.away_id), (m.ts // (7 * 86400),))
                for e, m in self.matches.items()}

    def strata(self, family: str) -> dict[str, dict[mm.RowKey, str]]:
        tier: dict[mm.RowKey, str] = {}
        gender: dict[mm.RowKey, str] = {}
        indoor: dict[mm.RowKey, str] = {}
        serve: dict[mm.RowKey, str] = {}
        meta = self.prices["meta"]
        for e, k, _, _ in self._rows():
            ts, tr, fem, _, ground, *_ = meta[e]
            tier[k], gender[k] = tr, "F" if fem else "M"
            indoor[k] = "1" if "indoor" in str(ground).lower() else "0"
            serve[k] = "1" if self.matches[e].home is not None else "0"
        return {"tier": tier, "gender": gender, "indoor": indoor, "serve_stats": serve}

    def placebo_draw(self, family: str, level: str, seed: int,
                     grid_value: float | None) -> dict[mm.RowKey, mm.PlaceboDraw]:
        raise NotImplementedError(
            f"{family}: the placebo needs a re-simulation per draw (200 x the "
            "pricing job) - open item in state_tennis_cs2_vb.md")


def make_adapter() -> TennisAdapter:
    return TennisAdapter()


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="tennis adapter, metadata study")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dump")
    d.add_argument("--db", type=Path, default=DB)
    d.add_argument("--out", type=Path, default=HISTORY)
    p = sub.add_parser("price")
    p.add_argument("--history", type=Path, default=HISTORY)
    p.add_argument("--out", type=Path, default=PRICES)
    p.add_argument("--n-sims", type=int, default=N_SIMS)
    a = ap.parse_args(argv)
    if a.cmd == "price":
        globals()["N_SIMS"] = a.n_sims
    print(dump(a.db, a.out) if a.cmd == "dump" else price(a.history, a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
