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
import bisect
import json
import math
import pickle
import sqlite3
import sys
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import astuple, dataclass, replace
from datetime import UTC, datetime
from functools import cached_property
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from bet.sofa import tennis_games_decider as tgd
from bet.sofa import tennis_point_model as tpm
from bet.sofa import tennis_rating as tr
from bet.sofa.listing_index import iter_indexed_events
from scripts.sofa import measure_meta as mm

F64 = npt.NDArray[np.float64]

DB = mm.REPO / "data/refit_2026-12-09/sofa.db"
OUT = mm.STUDY_DIR / "tennis"
HISTORY = OUT / "history.pkl"
PRICES = OUT / "prices.pkl"
NEIGH = OUT / "neigh.pkl"
ROWS_FROM = mm._ep("2025-01-01")
CUT_H = 4  # tennis: matches starting <= t_b - 4 h (s.7)
N_SIMS = 1000  # per match and arm (production 4,000; s.6)
BATCH = 400  # matches per simulate() call
QUANTILES = (0.25, 0.5, 0.75)
T1_GRID = (0.01, 0.02, 0.05)  # SERVE tournament_var, s.18a
# R7 (amendment 2026-12-14): the placebo of T1 / T2 is re-read on a fixed
# subsample only - event id % SUB_MOD == 0 (~5 % of the matches); T1 at a grid
# of common serve-logit shifts (linear interpolation at the donor's shift),
# T2 at a grid of z of the serve-hold sum (interpolation at the donor's z)
SUB_MOD = 20
T1_DELTA = tuple(round(-0.4 + 0.1 * i, 1) for i in range(9))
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
    matches: Sequence[tpm.PointMatch], wanted: set[int], model: tpm.PointModel,
    probe: Callable[[tpm.PointModel, tpm.PointMatch], None] | None = None,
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
        if probe is not None:
            probe(model, m)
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
# price (job Q7): base + candidates (+ the T1 placebo subsample, R7)
def match_lines(gr: dict[str, tuple[F64, F64]]) -> list[tuple[str, int, float]]:
    """The base model's fixed lines of one match (25 / 50 / 75 % quantiles)."""
    rows = []
    for mk, (v, pl) in gr.items():
        for ln in quantile_lines(v, pl, mk.startswith("handicap")):
            rows.append((mk, int(round(ln * 10)), ln))
    return rows


def read_match(
    f: tpm.MatchForecast, sim: tpm.SimResult, s: slice,
    lines: Sequence[tuple[str, int, float]],
) -> Read:
    """Line p's at the match's fixed lines and the serve-count moments."""
    gr = _games_rows(sim, s)
    p: dict[tuple[str, int, int], float] = {}
    for mk, code, ln in lines:
        v, pl = gr[mk]
        dec = pl > 0
        won = (v + ln > 0)[dec] if mk.startswith("handicap") else (v > ln)[dec]
        p[(mk, code, 0 if mk.startswith("handicap") else -1)] = (
            float(won.mean()) if dec.any() else math.nan)
    mom = serve_moments(f, sim, s)
    return Read(
        p,
        {(k, 0, sd): v[0] for (k, sd), v in mom.items()},
        {(k, 0, sd): v[1] for (k, sd), v in mom.items()},
    )


def _labels(label: str) -> tuple[str, str, str]:
    fam = label.split("_")[0]
    return (fam, f"{fam}_indoor", f"{fam}_unknown")


def _shift(f: tpm.MatchForecast, delta: float, fmt: bool) -> tpm.MatchForecast:
    """Both serve logits moved by the same delta (a tournament / court term
    is common to the two servers, s.8.4 T1)."""
    return replace(
        f, decider_tiebreak=fmt,
        home=replace(f.home, serve_logit=f.home.serve_logit + delta),
        away=replace(f.away, serve_logit=f.away.serve_logit + delta))


def _with_rates(f: tpm.MatchForecast, da: float, dd: float) -> tpm.MatchForecast:
    """Ace / double-fault rates moved on the logit (another court label)."""
    def side(x: tpm.SideForecast) -> tpm.SideForecast:
        return replace(
            x, ace_rate=tpm._sigmoid(tpm._logit(x.ace_rate) + da),
            df_rate=tpm._sigmoid(tpm._logit(x.df_rate) + dd))
    return replace(f, home=side(f.home), away=side(f.away))


def _read_vec(r: Read, keys: Sequence[tuple[str, int, int]]) -> F64:
    return np.array([r.p.get(k, r.mean.get(k, math.nan)) for k in keys], float)


def placebo_probe(
    sub_ids: set[int], tour_first: dict[int, int],
    tour_cell: dict[int, tuple[str, str, str]], store: dict[int, dict[str, Any]],
) -> Callable[[tpm.PointModel, tpm.PointMatch], None]:
    """T1 placebo inputs of one candidate walk (R7), read from the model
    state at the match's cut: the own tournament's belief, the serve / ace /
    double-fault cell logits of the three court labels of the surface, and
    every OTHER tournament of the same cell (gender, tier, surface family)
    first seen strictly before the match, with its belief mean."""
    def probe(model: tpm.PointModel, m: tpm.PointMatch) -> None:
        if m.event_id not in sub_ids:
            return
        labs = _labels(m.surface)
        cell = (m.gender, m.tier, labs[0])
        own = (model.serve.tournaments.get(m.tournament)
               if m.tournament is not None else None)
        don = [(tour_first[t], t, b.mean)
               for t, b in model.serve.tournaments.items()
               if t != m.tournament and tour_cell.get(t) == cell
               and tour_first[t] < m.ts]
        store[m.event_id] = {
            "label": m.surface,
            "labels": labs,
            "mu_own": own.mean if own is not None else 0.0,
            "scell": [model.serve.cell_logit((m.gender, m.tier, lb)) for lb in labs],
            "acell": [model.aces.cell_logit((m.gender, m.tier, lb)) for lb in labs],
            "dcell": [model.dfs.cell_logit((m.gender, m.tier, lb)) for lb in labs],
            "donor_ts": np.array([d[0] for d in don], dtype=np.int64),
            "donor_tid": np.array([d[1] for d in don], dtype=np.int64),
            "donor_mu": np.array([d[2] for d in don], dtype=float),
        }
    return probe


def price(history: Path = HISTORY, out: Path = PRICES) -> dict[str, Any]:
    hist = load_history(history)
    matches = [m for m, _ in hist]
    ground = {m.event_id: g for m, g in hist}
    wanted = {m.event_id for m in matches
              if m.ts >= ROWS_FROM and m.completed and m.best_of in (3, None)}
    sub_ids = {e for e in wanted if e % SUB_MOD == 0}
    tour_first: dict[int, int] = {}
    tour_cell: dict[int, tuple[str, str, str]] = {}
    for m in matches:
        if m.tournament is not None and m.tournament not in tour_first:
            tour_first[m.tournament] = m.ts
            tour_cell[m.tournament] = (m.gender, m.tier, m.surface)
    arms: dict[str, dict[int, tpm.MatchForecast]] = {
        "base": walk(matches, wanted, base_model())}
    cand_matches = [with_indoor(m, ground[m.event_id]) for m in matches]
    probes: dict[str, dict[int, dict[str, Any]]] = {}
    for g in T1_GRID:
        probes[f"g{g}"] = {}
        arms[f"g{g}"] = walk(cand_matches, wanted, candidate_model(g),
                             placebo_probe(sub_ids, tour_first, tour_cell,
                                           probes[f"g{g}"]))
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
                    if arm == "base":
                        lines[e] = match_lines(_games_rows(sim, s))
                    reads[arm][e] = read_match(fc[e], sim, s, lines[e])
    placebo = t1_placebo_sims(keep, by_fmt, arms, probes, lines, reads)
    keep_set = set(keep)
    meta = {m.event_id: (m.ts, m.tier, m.female, m.surface, ground.get(m.event_id, ""),
                m.tournament or 0, m.home_id, m.away_id, m.qualifying)
            for m in matches if m.event_id in keep_set}
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as f:
        pickle.dump({"lines": lines,
                     "reads": {a: {e: astuple(r) for e, r in d.items()}
                               for a, d in reads.items()},
                     "meta": meta, "placebo": placebo},
                    f, protocol=pickle.HIGHEST_PROTOCOL)
    return {"matches": len(keep), "arms": list(arms), "placebo_matches": len(placebo)}


def t1_placebo_sims(
    keep: Sequence[int], by_fmt: dict[bool, list[int]],
    arms: dict[str, dict[int, tpm.MatchForecast]],
    probes: dict[str, dict[int, dict[str, Any]]],
    lines: dict[int, list[tuple[str, int, float]]],
    reads: dict[str, dict[int, Read]],
) -> dict[int, dict[str, Any]]:
    """R7: the T1 placebo re-simulated on the fixed subsample (event id %
    SUB_MOD == 0) only - the base and, per grid value, the candidate with
    both serve logits shifted by every delta of T1_DELTA, in common random
    numbers (one seed per batch for all of them); the serve counts read with
    the ace / double-fault rates of each of the three court labels. A draw
    reads its donor's delta by linear interpolation (adapter)."""
    out: dict[int, dict[str, Any]] = {}
    first = probes[f"g{T1_GRID[0]}"]
    for fmt, eids in by_fmt.items():
        sub = [e for e in eids if e in first]
        for b0 in range(0, len(sub), BATCH):
            batch = sub[b0 : b0 + BATCH]
            seed = 1_000_003 + 2 * b0 + int(fmt)
            keys = {e: [*reads["base"][e].p, *reads["base"][e].mean] for e in batch}
            sim = simulate_batch([replace(arms["base"][e], decider_tiebreak=fmt)
                                  for e in batch], batch, seed)
            for j, e in enumerate(batch):
                s = slice(j * N_SIMS, (j + 1) * N_SIMS)
                r = read_match(arms["base"][e], sim, s, lines[e])
                out[e] = {"keys": keys[e], "base": _read_vec(r, keys[e]), "g": {}}
            for g in T1_GRID:
                arm = f"g{g}"
                vals = {e: np.full((len(T1_DELTA), 3, len(keys[e])), np.nan)
                        for e in batch}
                for di, d in enumerate(T1_DELTA):
                    fs = [_shift(arms[arm][e], d, fmt) for e in batch]
                    sim = simulate_batch(fs, batch, seed)
                    for j, e in enumerate(batch):
                        s = slice(j * N_SIMS, (j + 1) * N_SIMS)
                        pr = probes[arm][e]
                        ti = pr["labels"].index(pr["label"])
                        for li in range(3):
                            f = _with_rates(fs[j], pr["acell"][li] - pr["acell"][ti],
                                            pr["dcell"][li] - pr["dcell"][ti])
                            vals[e][di, li] = _read_vec(
                                read_match(f, sim, s, lines[e]), keys[e])
                for e in batch:
                    out[e]["g"][g] = {**probes[arm][e], "vals": vals[e]}
    return out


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
# T2-T4: the rating's neighbours (s.6 tennis base: tennis_rating.AsOfRating,
# scoped table, neighbours with the 12-05 decider for games_total /
# games_won_for), job "neigh"
T2_GRID = (0.25, 0.5, 1.0, 2.0)  # s.18a neighbour-metric weight w
T3_GRID = (1200.0, 2400.0, 4800.0)  # s.18a minimum surface cell
T4_GRID: tuple[float, ...] = (0.5, 1, 2, 3, 5, 8, 12, 20, 30, 50, 80, 120, 200, 300,
                              500, 1000, math.inf)  # measure_pair_h2h.K_GRID
T4_K_MAX = 5
T4_GAP_S = 1095 * 86400
T2_Z = tuple(round(-2.4 + 0.3 * i, 1) for i in range(17))
TB_LINES = (0.5, 1.5)
N_DEC = 1 + len(tr.FULL_DECIDER_SCORES)
TIER_NAME = {"ITF": "ITF Men", "CH": "Challenger", "TOUR": "ATP"}
_COLS = ("p", "h", "gf", "ga", "sets", "tb", "mtb", "s12t", "s12f", "s3won")


def best_of_three_done(sets: Sequence[tuple[int, int]], completed: bool) -> bool:
    hs = sum(1 for a, b in sets if a > b)
    as_ = sum(1 for a, b in sets if b > a)
    return completed and len(sets) <= 3 and max(hs, as_) == 2


def hold_sum(f: tpm.MatchForecast) -> float:
    """h_i + h_j: the two expected holds at the point model's as-of serve
    logits (belief means)."""
    return tpm.hold_probability(tpm._sigmoid(f.home.serve_logit)) + (
        tpm.hold_probability(tpm._sigmoid(f.away.serve_logit)))


class Registry:
    """Every outcome the production table holds, as columns (an index per
    outcome) with its match's hold sum; pools are index lists that mirror
    the production cells (TennisRatingModel._cell_add) and the T3 cells."""

    def __init__(self) -> None:
        self.cols: dict[str, list[float]] = {c: [] for c in _COLS}
        self.idx_of: dict[int, int] = {}
        self.pools: dict[tuple[Any, ...], list[int]] = defaultdict(list)

    def add(self, o: tr.Outcome, h: float, label: str) -> None:
        i = len(self.cols["p"])
        self.idx_of[id(o)] = i
        s3 = o.set3
        for c, v in (("p", o.p), ("h", h), ("gf", o.games_for), ("ga", o.games_against),
                     ("sets", o.sets), ("tb", o.tiebreaks), ("mtb", o.match_tiebreak),
                     ("s12t", sum(o.set1) + sum(o.set2)),
                     ("s12f", o.set1[0] + o.set2[0]),
                     ("s3won", float(s3 is not None and s3[0] > s3[1]))):
            self.cols[c].append(float(v))
        self.pools[("all",)].append(i)
        if not o.match_tiebreak:
            self.pools[("full",)].append(i)
        if o.match_tiebreak and o.tier != "ITF":
            return
        self.pools[("tg", o.tier, o.female)].append(i)
        self.pools[("t", o.tier)].append(i)
        self.pools[("lab", o.tier, o.female, label)].append(i)

    def arrays(self) -> dict[str, F64]:
        return {c: np.asarray(v, dtype=float) for c, v in self.cols.items()}


class TaggedAsOf(tr.AsOfRating):
    """AsOfRating whose table inserts are mirrored into a Registry with the
    inserted match's hold sum and court label (the model is unchanged)."""

    def __init__(self, history: Sequence[tr.TennisResult],
                 coefficients: Any, names: Sequence[str], tier_start: Any,
                 reg: Registry, hsum: dict[int, float], label: dict[int, str]
                 ) -> None:
        super().__init__(history, coefficients, names, True, tier_start)
        self.reg, self.hsum, self.label = reg, hsum, label
        self._cur = 0
        insert = self.model.insert

        def tagged(o: tr.Outcome) -> None:
            insert(o)
            reg.add(o, self.hsum.get(self._cur, math.nan),
                    self.label.get(self._cur, ""))
        self.model.insert = tagged  # type: ignore[method-assign]

    def _add(self, r: tr.TennisResult) -> None:
        self._cur = r.event_id
        super()._add(r)


def value_weights(
    a: dict[str, F64], idx: npt.NDArray[np.int64], total: bool,
    q: float | None, fw: Sequence[float],
) -> tuple[F64, F64]:
    """(values, weights) n x N_DEC of games_total (``total``) or games_for
    per neighbour, the deciding set in the target's format - vectorised
    tennis_rating.decider_values; q None = as played."""
    gf, ga, sets = a["gf"][idx], a["ga"][idx], a["sets"][idx]
    mtb = a["mtb"][idx] > 0
    n = len(idx)
    v, w = np.zeros((n, N_DEC)), np.zeros((n, N_DEC))
    v[:, 0] = gf + ga if total else gf
    w[:, 0] = 1.0
    if q is None:
        return v, w
    three = sets == 3
    base = a["s12t"][idx] if total else a["s12f"][idx]
    m = three & mtb
    w[m, 0] = q
    won = (gf - a["s12f"][idx]) == 1
    for k, (sw, sl) in enumerate(tr.FULL_DECIDER_SCORES):
        v[m, 1 + k] = base[m] + ((sw + sl) if total else np.where(won[m], sw, sl))
        w[m, 1 + k] = (1.0 - q) * fw[k]
    f = three & ~mtb
    w[f, 0] = 1.0 - q
    v[f, 1] = base[f] + (1.0 if total else a["s3won"][idx][f])
    w[f, 1] = q
    return v, w


def weighted_lines(v: F64, w: F64) -> list[float]:
    """25 / 50 / 75 % lines (floor + 0.5) of a weighted distribution."""
    vf, wf = v.ravel(), w.ravel()
    keep = wf > 0
    vf, wf = vf[keep], wf[keep]
    if not len(vf):
        return []
    o = np.argsort(vf, kind="stable")
    vs, cum = vf[o], np.cumsum(wf[o]) / wf.sum()
    return sorted({math.floor(float(vs[min(int(np.searchsorted(cum, q)), len(vs) - 1)]))
                   + 0.5 for q in QUANTILES})


Key = tuple[str, int, int]  # (market, line code, side)


def base_keys(a: dict[str, F64], ih: npt.NDArray[np.int64],
              ia: npt.NDArray[np.int64], q: float | None, fw: Sequence[float]
              ) -> list[tuple[Key, float]]:
    """The fixed lines of one match from the BASE neighbours (s.8.4 T2 / T3):
    sets_total 2.5, tiebreaks_total 0.5 / 1.5, games_total and games_won_for
    (both sides) at the base's 25 / 50 / 75 % quantiles."""
    out: list[tuple[Key, float]] = [(("sets_total", 25, -1), 2.5)]
    out += [(("tiebreaks_total", int(ln * 10), -1), ln) for ln in TB_LINES]
    v, w = value_weights(a, ih, True, q, fw)
    out += [(("games_total", int(round(ln * 10)), -1), ln)
            for ln in weighted_lines(v, w)]
    for side, idx in ((0, ih), (1, ia)):
        v, w = value_weights(a, idx, False, q, fw)
        out += [(("games_won_for", int(round(ln * 10)), side), ln)
                for ln in weighted_lines(v, w)]
    return out


def read_keys(a: dict[str, F64], ih: npt.NDArray[np.int64],
              ia: npt.NDArray[np.int64], q: float | None, fw: Sequence[float],
              keys: Sequence[tuple[Key, float]]) -> F64:
    """P(OVER) of every key off two neighbour sets (home pool for match
    markets and the home side, away pool for the away side) - the same
    arithmetic as MatchForecast.read."""
    vt, wt = value_weights(a, ih, True, q, fw)
    vs = {0: value_weights(a, ih, False, q, fw), 1: value_weights(a, ia, False, q, fw)}
    out = np.full(len(keys), np.nan)
    for i, ((mk, _, side), ln) in enumerate(keys):
        if mk == "sets_total":
            out[i] = float(np.mean(a["sets"][ih] > ln))
        elif mk == "tiebreaks_total":
            out[i] = float(np.mean(a["tb"][ih] > ln))
        elif mk == "games_total":
            out[i] = float((wt * (vt > ln)).sum() / len(ih))
        else:
            v, w = vs[side]
            out[i] = float((w * (v > ln)).sum() / len(ih if side == 0 else ia))
    return out


def centre_moments(a: dict[str, F64], idx: npt.NDArray[np.int64], total: bool,
                   q: float | None, fw: Sequence[float]) -> tuple[float, float]:
    """(mean, variance) of games_for / games_total off one neighbour set."""
    v, w = value_weights(a, idx, total, q, fw)
    m = float((v * w).sum() / len(idx))
    return m, float((v * v * w).sum() / len(idx) - m * m)


def nearest(pk: F64, p: float, n: int = tr.NEIGHBOURS,
            hk: F64 | None = None, h: float = math.nan, w: float = 0.0,
            sdp: float = 1.0, sdh: float = 1.0) -> npt.NDArray[np.int64]:
    """Positions of the n nearest rows: by |dp| (T3, the base metric) or
    by |dp| / sd_p + w |dh| / sd_h (T2 variant (b), standardised)."""
    d = np.abs(pk - p)
    if hk is not None and w > 0:
        d = d / sdp + w * np.abs(hk - h) / sdh
    if len(d) <= n:
        return np.arange(len(d))
    return np.argpartition(d, n - 1)[:n].astype(np.int64)


@dataclass
class PoolView:
    idx: npt.NDArray[np.int64]
    p: F64
    h: F64  # hold sum, NaN filled with the pool mean
    sdp: float
    sdh: float
    mh: float


def pool_view(a: dict[str, F64], members: Sequence[int]) -> PoolView:
    idx = np.asarray(members, dtype=np.int64)
    pk, hk = a["p"][idx], a["h"][idx]
    fin = np.isfinite(hk)
    mh = float(hk[fin].mean()) if fin.any() else 1.2
    sdh = float(hk[fin].std()) if fin.sum() > 1 else 1.0
    return PoolView(idx, pk, np.where(fin, hk, mh), float(pk.std()) or 1.0,
                    sdh or 1.0, mh)


def neighbour_walk(
    history: Sequence[tr.TennisResult], points: Sequence[tpm.PointMatch],
    ground: dict[int, str], coefficients: Any, names: Sequence[str],
    tier_start: Any, rows_from: int = ROWS_FROM, end_ts: int = mm.END_TS,
) -> dict[str, Any]:
    """One time-ordered pass: production's AsOfRating (scoped table) and the
    games decider as of t_b - 4 h, the point model (for h_i + h_j) as of the
    same cut. Per studied match (best of three, from rows_from): the base
    keys and reads, T2 reads per w, T3 reads per court label of its (tier,
    gender) cell, the T2 placebo grid (subsample) and the T4 centres; per
    every forecast match: the T4 memory row (centres + outcomes)."""
    reg = Registry()
    hsum: dict[int, float] = {}
    label = {r.event_id: surface_cell(r.surface, ground.get(r.event_id, ""))
             for r in history}
    rating = TaggedAsOf(history, coefficients, names, tier_start, reg, hsum, label)
    decider = tgd.AsOfGamesDecider(history)
    pmodel = base_model()
    pts = sorted(points, key=lambda m: (m.ts, m.event_id))
    pt_of = {m.event_id: m for m in pts}
    ip = 0
    day_cut = None
    a: dict[str, F64] = {}
    views: dict[tuple[Any, ...], PoolView] = {}
    rows: dict[int, dict[str, Any]] = {}
    memory: list[tuple[Any, ...]] = []
    for r in history:
        if r.ts >= end_ts:
            break
        cut = t_b_of(r.ts) - CUT_H * 3600 + 1  # state as of t_b - 4 h
        while ip < len(pts) and pts[ip].ts < cut:
            pmodel.update(pts[ip])
            ip += 1
        pm = pt_of.get(r.event_id)
        hs = hold_sum(pmodel.forecast(pm)) if pm is not None else math.nan
        hsum[r.event_id] = hs
        model = rating.model_at(cut)
        dec = decider.at(cut)
        if cut != day_cut:
            day_cut, a, views = cut, reg.arrays(), {}
        if not best_of_three_done(r.sets, r.completed):
            continue
        fc = model.forecast(r.home_id, r.away_id, TIER_NAME.get(r.tier, "ATP"),
                            r.surface, datetime.fromtimestamp(r.ts, UTC))
        if fc is None or not fc.neighbours_home or not fc.neighbours_away:
            continue
        female = model.book.female.get(r.home_id, False)
        q, _, _ = dec.book.q(r.tournament, r.qualifying, r.tier, r.female)
        fw = tgd.full_weights(dec.book.full_counts(r.tier, r.female))
        ih = np.array([reg.idx_of[id(o)] for o in fc.neighbours_home], np.int64)
        ia = np.array([reg.idx_of[id(o)] for o in fc.neighbours_away], np.int64)
        ch, vh = centre_moments(a, ih, False, q, fw)
        ca, va = centre_moments(a, ia, False, q, fw)
        ct, vt = centre_moments(a, ih, True, q, fw)
        gh = float(sum(x for x, _ in r.sets))
        ga = float(sum(y for _, y in r.sets))
        memory.append((r.event_id, r.ts, r.home_id, r.away_id, ch, ca, ct,
                       gh, ga, gh + ga))
        if r.ts < rows_from:
            continue
        keys = base_keys(a, ih, ia, q, fw)
        base = read_keys(a, ih, ia, q, fw, keys)
        scope = fc.table_scope
        pkey: tuple[Any, ...] = (
            ("tg", r.tier, female) if scope == "tier_gender"
            else ("t", r.tier) if scope == "tier"
            else ("full",) if r.tier != "ITF" else ("all",))
        if pkey not in views:
            views[pkey] = pool_view(a, reg.pools[pkey])
        pv = views[pkey]
        p = fc.p_home
        t2: dict[float, F64] = {}
        t2pl: dict[float, F64] = {}
        if math.isfinite(hs):
            for wv in T2_GRID:
                jh = pv.idx[nearest(pv.p, p, hk=pv.h, h=hs, w=wv, sdp=pv.sdp,
                                    sdh=pv.sdh)]
                ja = pv.idx[nearest(pv.p, 1 - p, hk=pv.h, h=hs, w=wv, sdp=pv.sdp,
                                    sdh=pv.sdh)]
                t2[wv] = read_keys(a, jh, ja, q, fw, keys)
                if r.event_id % SUB_MOD == 0:
                    grid = np.full((len(T2_Z), len(keys)), np.nan)
                    for zi, z in enumerate(T2_Z):
                        hz = pv.mh + z * pv.sdh
                        jh = pv.idx[nearest(pv.p, p, hk=pv.h, h=hz, w=wv, sdp=pv.sdp,
                                            sdh=pv.sdh)]
                        ja = pv.idx[nearest(pv.p, 1 - p, hk=pv.h, h=hz, w=wv,
                                            sdp=pv.sdp, sdh=pv.sdh)]
                        grid[zi] = read_keys(a, jh, ja, q, fw, keys)
                    t2pl[wv] = grid
        t3: dict[str, tuple[int, F64]] = {}
        for k, members in reg.pools.items():
            if (k[0] != "lab" or k[1:3] != (r.tier, female)
                    or len(members) < min(T3_GRID)):
                continue
            if k not in views:
                views[k] = pool_view(a, members)
            lv = views[k]
            jh = lv.idx[nearest(lv.p, p)]
            ja = lv.idx[nearest(lv.p, 1 - p)]
            t3[str(k[3])] = (len(members), read_keys(a, jh, ja, q, fw, keys))
        y = {}
        for (mk, code, side), ln in keys:
            if mk == "sets_total":
                y[(mk, code, side)] = float(len(r.sets) > ln)
            elif mk == "tiebreaks_total":
                tb = sum(1 for x, z in r.sets if (x, z) in ((7, 6), (6, 7)))
                y[(mk, code, side)] = float(tb > ln)
            elif mk == "games_total":
                y[(mk, code, side)] = float(gh + ga > ln)
            else:
                y[(mk, code, side)] = float((gh if side == 0 else ga) > ln)
        rows[r.event_id] = {
            "ts": r.ts, "tier": r.tier, "female": bool(female),
            "label": label[r.event_id], "home": r.home_id, "away": r.away_id,
            "tournament": r.tournament or 0, "p": p, "hs": hs, "mh": pv.mh,
            "sdh": pv.sdh, "scope": scope, "keys": [k for k, _ in keys],
            "base": base, "t2": t2, "t2pl": t2pl, "t3": t3, "y": y,
            "c4": (ch, ca, ct, vh, va, vt),
            "serve": bool(pm is not None and pm.home is not None),
        }
    return {"rows": rows, "memory": memory}


def neigh(db: Path = DB, history: Path = HISTORY, out: Path = NEIGH) -> dict[str, Any]:
    """Job "neigh" (heavy lock): the tennis_rating history of the frozen copy
    (mode=ro), the installed rating coefficients (production's read path,
    tennis_rating.load_coefficients), the dump's point history and ground
    types. Writes neigh.pkl."""
    hist = tr.load_history(db)
    loaded = tr.load_coefficients()
    if loaded is None:
        raise SystemExit("no installed tennis rating coefficients")
    coefficients, cfg = loaded
    pts = load_history(history)
    doc = neighbour_walk(hist, [m for m, _ in pts], {m.event_id: g for m, g in pts},
                         coefficients, cfg["features"], cfg.get("tier_start"))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as f:
        pickle.dump(doc, f, protocol=pickle.HIGHEST_PROTOCOL)
    return {"rows": len(doc["rows"]), "memory": len(doc["memory"])}


# --------------------------------------------------------------------------
# T4 pair memory and its placebo (pure, as of t_b - 4 h)
Mem = tuple[Any, ...]  # (eid, ts, home, away, c_h, c_a, c_t, y_h, y_a, y_t)


def pair_key(a: int, b: int) -> tuple[int, int]:
    return (a, b) if a <= b else (b, a)


def _res_of(m: Mem, player: int) -> float:
    return float(m[7] - m[4]) if m[2] == player else float(m[8] - m[5])


def t4_pair(memory: Sequence[Mem], eid: int, ts: int, home: int, away: int
            ) -> dict[int, list[tuple[int, int, float]]]:
    """Per side (0 home, 1 away): (ts, eid, games_won_for residual) of the
    pair's latest <= T4_K_MAX meetings starting <= t_b - 4 h and within
    1095 days, newest first."""
    cut = t_b_of(ts) - CUT_H * 3600
    pk = pair_key(home, away)
    met = [m for m in memory if pair_key(m[2], m[3]) == pk and m[1] <= cut
           and ts - m[1] <= T4_GAP_S and m[0] != eid]
    met.sort(key=lambda m: (m[1], m[0]), reverse=True)
    met = met[:T4_K_MAX]
    return {0: [(m[1], m[0], _res_of(m, home)) for m in met],
            1: [(m[1], m[0], _res_of(m, away)) for m in met]}


def t4_x(c: float, k: int, rbar: float, big_k: float) -> float:
    """Offset mode: c' = c_R exp(x), x = log((c + w(k) rbar) / c)."""
    w = 0.0 if math.isinf(big_k) else k / (k + big_k)
    return math.log(max(c + w * rbar, 0.5) / c)


class T4Index:
    """The memory by pair and by player, for the feature and its placebo."""

    def __init__(self, memory: Sequence[Mem]) -> None:
        self.by_pair: dict[tuple[int, int], list[Mem]] = defaultdict(list)
        self.by_player: dict[int, list[Mem]] = defaultdict(list)
        for m in sorted(memory, key=lambda m: (m[1], m[0])):
            self.by_pair[pair_key(m[2], m[3])].append(m)
            self.by_player[m[2]].append(m)
            self.by_player[m[3]].append(m)

    def pair(self, eid: int, ts: int, home: int, away: int
             ) -> dict[int, list[tuple[int, int, float]]]:
        return t4_pair(self.by_pair.get(pair_key(home, away), []), eid, ts, home, away)

    def others(self, player: int, rival: int, ts: int) -> list[tuple[int, int, float]]:
        """The player's own (ts, eid, residual) against OTHER rivals as of
        t_b - 4 h within 1095 days, oldest first, the two latest dropped (a
        draw is at least 3 matches back, s.11)."""
        cut = t_b_of(ts) - CUT_H * 3600
        out = [(m[1], m[0], _res_of(m, player)) for m in self.by_player.get(player, [])
               if m[1] <= cut and ts - m[1] <= T4_GAP_S
               and rival not in (m[2], m[3])]
        return out[: max(0, len(out) - 2)]


# --------------------------------------------------------------------------
# the adapter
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
def draw_sorted(pool: Sequence[tuple[int, int]], ts: int, rng: np.random.Generator,
                min_back: int = 3) -> tuple[int, int] | None:
    """measure_meta.draw_earlier on a pool already sorted by (ts, event):
    the same admissible set (strictly earlier, >= min_back back) and the same
    single rng draw, by bisection instead of a sort per row."""
    i = bisect.bisect_left(pool, (ts, -(2**62)))
    n = max(0, i - (min_back - 1))
    if not n:
        return None
    return pool[int(rng.integers(0, n))]


T2 = mm.FamilySpec(
    family="T2",
    markets=dict.fromkeys(
        ("tiebreaks_total", "sets_total", "games_total", "games_won_for"), "binary"),
    primary_market="sets_total",
    features=("link_cand_minus_base",),
    direction=(0,),  # no free beta (replace mode): S3 by the core
    c_mat=0.02,
    mode="replace",
    grid=T2_GRID,
    bucket="natural",  # s.18a: |z(h_i + h_j) vs its p bucket| >= dev p70
)
T3 = mm.FamilySpec(
    family="T3",
    markets=dict.fromkeys(("sets_total", "games_total", "games_won_for"), "binary"),
    primary_market="sets_total",
    features=("link_cand_minus_base",),
    direction=(0,),
    c_mat=0.02,
    mode="replace",
    grid=T3_GRID,
    bucket="natural",  # clay
    shared_component=False,
)
T4 = mm.FamilySpec(
    family="T4",
    # games_total is descriptive only (s.8.4) - not a row of Delta
    markets={"games_won_for": "points"},
    primary_market="games_won_for",
    features=("pair_offset",),
    direction=(0,),
    c_mat=0.03,
    mode="offset",
    grid=T4_GRID,
)
DEV_END = mm._ep("2026-07-01")
P_BUCKETS = 10


def _link(p: float) -> float:
    q = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(q / (1 - q))


class TennisAdapter:
    sport = "tennis"

    def __init__(self, history: Path = HISTORY, prices: Path = PRICES,
                 neigh_path: Path = NEIGH) -> None:
        self.specs: dict[str, mm.FamilySpec] = {"T1": T1, "T2": T2, "T3": T3, "T4": T4}
        self.history_path, self.prices_path = history, prices
        self.neigh_path = neigh_path

    @property
    def sources(self) -> tuple[Path, ...]:
        return tuple(x for x in (self.history_path, self.prices_path, self.neigh_path)
                     if x.exists())

    # ----- T1 (point model)
    @cached_property
    def prices(self) -> dict[str, Any]:
        with self.prices_path.open("rb") as f:
            doc: dict[str, Any] = pickle.load(f)
        return doc

    @cached_property
    def history(self) -> list[tuple[tpm.PointMatch, str]]:
        return load_history(self.history_path)

    @cached_property
    def matches(self) -> dict[int, tpm.PointMatch]:
        keep = set(self.prices["meta"])
        return {m.event_id: m for m, _ in self.history if m.event_id in keep}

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

    # ----- T2-T4 (rating neighbours)
    @cached_property
    def neigh(self) -> dict[str, Any]:
        with self.neigh_path.open("rb") as f:
            doc: dict[str, Any] = pickle.load(f)
        return doc

    @property
    def nrows(self) -> dict[int, dict[str, Any]]:
        rows: dict[int, dict[str, Any]] = self.neigh["rows"]
        return rows

    @cached_property
    def t4_index(self) -> T4Index:
        return T4Index(self.neigh["memory"])

    @cached_property
    def _t4_pairs(self) -> dict[int, dict[int, list[tuple[int, int, float]]]]:
        return {e: self.t4_index.pair(e, r["ts"], r["home"], r["away"])
                for e, r in self.nrows.items()}

    @cached_property
    def t4_sigma(self) -> float:
        """One SD for every T4 row (normal score = MSE / 2 sigma^2 + const,
        so Delta is the 10-13 MSE difference, scaled): the root of the mean
        neighbour variance of games_won_for over development rows - no
        outcome read."""
        v = [r["c4"][i] for r in self.nrows.values()
             if ROWS_FROM <= r["ts"] < DEV_END for i in (3, 4)]
        return math.sqrt(float(np.mean(v))) if v else 3.8

    @cached_property
    def t2_hs_ref(self) -> tuple[dict[int, tuple[float, float]], float]:
        """s.18a T2 bucket: per p bucket the mean / SD of h_i + h_j over
        development matches, and the p70 of |z| (no outcome read)."""
        by: dict[int, list[float]] = defaultdict(list)
        dev = [r for r in self.nrows.values()
               if ROWS_FROM <= r["ts"] < DEV_END and math.isfinite(r["hs"])]
        for r in dev:
            by[self._pb(r["p"])].append(r["hs"])
        ref = {b: (float(np.mean(v)), float(np.std(v)) or 1.0) for b, v in by.items()}
        z = [abs(r["hs"] - ref[self._pb(r["p"])][0]) / ref[self._pb(r["p"])][1]
             for r in dev]
        return ref, float(np.quantile(z, mm.BUCKET_Q)) if z else math.inf

    @staticmethod
    def _pb(p: float) -> int:
        return min(int(p * P_BUCKETS), P_BUCKETS - 1)

    def _fam_keys(self, family: str, r: dict[str, Any]) -> list[tuple[int, Key]]:
        ms = self.specs[family].markets
        return [(i, k) for i, k in enumerate(r["keys"]) if k[0] in ms]

    # ----- protocol
    def baseline_rows(self, family: str) -> list[mm.BaselineRow]:
        rows = []
        if family == "T1":
            for e, k, c, d in self._rows():
                m = self.matches[e]
                rows.append(mm.BaselineRow(
                    e, m.ts, t_b_of(m.ts), m.tournament or 0, k[1], k[2], k[3], c, d,
                    0, m.home_id if k[3] != 1 else m.away_id))
            return rows
        for e, r in self.nrows.items():
            if family == "T4":
                for side in (0, 1):
                    rows.append(mm.BaselineRow(
                        e, r["ts"], t_b_of(r["ts"]), r["tournament"], "games_won_for",
                        0, side, float(r["c4"][side]), self.t4_sigma, 0,
                        r["home"] if side == 0 else r["away"]))
                continue
            for i, (mk, code, side) in self._fam_keys(family, r):
                c = float(r["base"][i])
                if math.isfinite(c):
                    rows.append(mm.BaselineRow(
                        e, r["ts"], t_b_of(r["ts"]), r["tournament"], mk, code, side,
                        min(max(c, 1e-4), 1 - 1e-4), math.nan, 0,
                        r["away"] if side == 1 else r["home"]))
        return rows

    def feature_rows(self, family: str, level: str, grid_value: float | None
                     ) -> dict[mm.RowKey, tuple[float, ...]]:
        out: dict[mm.RowKey, tuple[float, ...]] = {}
        if family == "T1":
            arm = f"g{grid_value}"
            for e, k, c, _ in self._rows():
                rd = self._read(arm, e)
                if k[1] in LINE_MARKETS:
                    pc = rd.p.get((k[1], k[2], k[3]), math.nan)
                    if math.isfinite(pc):
                        out[k] = (_link(pc) - _link(c),)
                else:
                    mu = rd.mean.get((k[1], 0, k[3]), math.nan)
                    if math.isfinite(mu) and mu > 0:
                        out[k] = (math.log(mu) - math.log(c),)
            return out
        assert grid_value is not None
        for e, r in self.nrows.items():
            if family == "T4":
                pr = self._t4_pairs[e]
                for side in (0, 1):
                    res = pr[side]
                    if res:
                        rbar = float(np.mean([x for _, _, x in res]))
                        out[(e, "games_won_for", 0, side)] = (
                            t4_x(float(r["c4"][side]), len(res), rbar, grid_value),)
                continue
            cand = self._cand(family, r, grid_value)
            if cand is None:
                continue
            for i, (mk, code, side) in self._fam_keys(family, r):
                if math.isfinite(r["base"][i]) and math.isfinite(cand[i]):
                    out[(e, mk, code, side)] = (
                        _link(float(cand[i])) - _link(float(r["base"][i])),)
        return out

    def _cand(self, family: str, r: dict[str, Any], g: float,
              label: str | None = None) -> F64 | None:
        if family == "T2":
            v: F64 | None = r["t2"].get(g)
            return v
        lab = r["label"] if label is None else label
        n, vals = r["t3"].get(lab, (0, None))
        # below the minimum cell: today's cell (scoped table) - x = 0
        base: F64 = r["base"]
        return vals if vals is not None and n >= g else base

    def outcomes(self, family: str) -> dict[mm.RowKey, float]:
        out: dict[mm.RowKey, float] = {}
        if family == "T1":
            for e, m in self.matches.items():
                ys = t1_outcomes(m, self.prices["lines"][e])
                for (mk, code, side), v in ys.items():
                    out[(e, mk, code, side)] = v
            return out
        ms = self.specs[family].markets
        for e, r in self.nrows.items():
            if family == "T4":
                gh, ga = self._t4_y(e)
                out[(e, "games_won_for", 0, 0)] = gh
                out[(e, "games_won_for", 0, 1)] = ga
                continue
            for k, y in r["y"].items():
                if k[0] in ms:
                    out[(e, *k)] = y
        return out

    @cached_property
    def _t4_y_of(self) -> dict[int, tuple[float, float]]:
        return {int(m[0]): (float(m[7]), float(m[8])) for m in self.neigh["memory"]}

    def _t4_y(self, e: int) -> tuple[float, float]:
        return self._t4_y_of[e]

    def clusters(self, family: str) -> dict[int, tuple[tuple[int, ...], ...]]:
        """s.10 P1 tennis: player x tournament week."""
        if family == "T1":
            return {e: ((m.home_id, m.away_id), (m.ts // (7 * 86400),))
                    for e, m in self.matches.items()}
        return {e: ((r["home"], r["away"]), (r["ts"] // (7 * 86400),))
                for e, r in self.nrows.items()}

    def strata(self, family: str) -> dict[str, dict[mm.RowKey, str]]:
        tier: dict[mm.RowKey, str] = {}
        gender: dict[mm.RowKey, str] = {}
        indoor: dict[mm.RowKey, str] = {}
        serve: dict[mm.RowKey, str] = {}
        bucket: dict[mm.RowKey, str] = {}
        if family == "T1":
            meta = self.prices["meta"]
            for e, k, _, _ in self._rows():
                _, tr_, fem, _, gr, *_ = meta[e]
                tier[k], gender[k] = tr_, "F" if fem else "M"
                indoor[k] = "1" if "indoor" in str(gr).lower() else "0"
                serve[k] = "1" if self.matches[e].home is not None else "0"
            return {"tier": tier, "gender": gender, "indoor": indoor,
                    "serve_stats": serve}
        ref, thr = self.t2_hs_ref if family == "T2" else ({}, math.inf)
        for row in self.baseline_rows(family):
            k, r = row.key, self.nrows[row.event_id]
            tier[k], gender[k] = r["tier"], "F" if r["female"] else "M"
            indoor[k] = "1" if "indoor" in r["label"] else "0"
            serve[k] = "1" if r["serve"] else "0"
            if family == "T3":
                bucket[k] = "1" if r["label"].startswith("clay") else "0"
            elif family == "T2" and math.isfinite(r["hs"]):
                mu, sd = ref.get(self._pb(r["p"]), (r["hs"], 1.0))
                bucket[k] = "1" if abs(r["hs"] - mu) / sd >= thr else "0"
        out = {"tier": tier, "gender": gender, "indoor": indoor, "serve_stats": serve}
        if family in ("T2", "T3"):
            out["bucket"] = bucket
        return out

    # ----- placebo (s.11: donors strictly earlier, >= 3 back in their pool)
    def placebo_draw(self, family: str, level: str, seed: int,
                     grid_value: float | None) -> dict[mm.RowKey, mm.PlaceboDraw]:
        rng = np.random.default_rng(seed)
        if family == "T1":
            return self._placebo_t1(rng, grid_value)
        assert grid_value is not None
        if family == "T4":
            return self._placebo_t4(rng, grid_value)
        return self._placebo_t23(family, rng, grid_value)

    @cached_property
    def _court_pools(self) -> dict[tuple[str, str], list[tuple[int, int]]]:
        """(tier, surface family) -> every history match (ts, event id)."""
        out: dict[tuple[str, str], list[tuple[int, int]]] = defaultdict(list)
        for m, _ in self.history:
            out[(m.tier, m.surface)].append((m.ts, m.event_id))
        return {k: sorted(v) for k, v in out.items()}

    @cached_property
    def _label_of(self) -> dict[int, str]:
        return {m.event_id: surface_cell(m.surface, g) for m, g in self.history}

    def _placebo_t1(self, rng: np.random.Generator, g: float | None
                    ) -> dict[mm.RowKey, mm.PlaceboDraw]:
        """R7: the tournament belief of a random OTHER tournament of the same
        (gender, tier, surface) first seen strictly before the match, and the
        court label of a random earlier match of the same (tier, surface)
        (>= 3 back), both read at the cut; the candidate re-read on the
        subsample at the implied common shift of the serve logits."""
        out: dict[mm.RowKey, mm.PlaceboDraw] = {}
        rows = self._t1_keys
        for e in sorted(self.prices.get("placebo", {})):
            pl = self.prices["placebo"][e]
            m = self.matches.get(e)
            if m is None or g not in pl["g"]:
                continue
            pg = pl["g"][g]
            if not len(pg["donor_mu"]):
                continue
            j = int(rng.integers(0, len(pg["donor_mu"])))
            d = draw_sorted(self._court_pools.get((m.tier, m.surface), []), m.ts, rng)
            if d is None:
                continue
            lab = self._label_of.get(d[1], m.surface)
            labs = list(pg["labels"])
            li = labs.index(lab) if lab in labs else 0
            ti = labs.index(pg["label"])
            delta = (float(pg["donor_mu"][j]) - float(pg["mu_own"])
                     + float(pg["scell"][li]) - float(pg["scell"][ti]))
            dl = float(np.clip(delta, T1_DELTA[0], T1_DELTA[-1]))
            vals = np.array([np.interp(dl, T1_DELTA, pg["vals"][:, li, c])
                             for c in range(len(pl["keys"]))])
            for c, (mk, code, side) in enumerate(pl["keys"]):
                key = (e, mk, code, side)
                b, v = float(pl["base"][c]), float(vals[c])
                if key not in rows or not (math.isfinite(b) and math.isfinite(v)):
                    continue
                x = (_link(v) - _link(b) if mk in LINE_MARKETS
                     else math.log(max(v, 1e-9)) - math.log(max(b, 1e-9)))
                out[key] = mm.PlaceboDraw(d[1], d[0], (x,))
        return out

    @cached_property
    def _t1_keys(self) -> set[mm.RowKey]:
        return {k for _, k, _, _ in self._rows()}

    @cached_property
    def _t2_pools(self) -> dict[int, list[tuple[int, int]]]:
        out: dict[int, list[tuple[int, int]]] = defaultdict(list)
        for e, r in self.nrows.items():
            if math.isfinite(r["hs"]):
                out[self._pb(r["p"])].append((r["ts"], e))
        return {k: sorted(v) for k, v in out.items()}

    @cached_property
    def _t3_pools(self) -> dict[tuple[str, bool], list[tuple[int, int]]]:
        out: dict[tuple[str, bool], list[tuple[int, int]]] = defaultdict(list)
        for e, r in self.nrows.items():
            out[(r["tier"], r["female"])].append((r["ts"], e))
        return {k: sorted(v) for k, v in out.items()}

    def _placebo_t23(self, family: str, rng: np.random.Generator, g: float
                     ) -> dict[mm.RowKey, mm.PlaceboDraw]:
        """T2: the hold sum of a random earlier match of the same p bucket,
        read on the subsample's z grid (interpolated); T3: the court label of
        a random earlier match of the same (tier, gender)."""
        out: dict[mm.RowKey, mm.PlaceboDraw] = {}
        for e in sorted(self.nrows):
            r = self.nrows[e]
            if family == "T2":
                grid = r["t2pl"].get(g)
                if grid is None:
                    continue
                d = draw_sorted(self._t2_pools.get(self._pb(r["p"]), []), r["ts"], rng)
                if d is None:
                    continue
                z = (self.nrows[d[1]]["hs"] - r["mh"]) / r["sdh"]
                zc = float(np.clip(z, T2_Z[0], T2_Z[-1]))
                cand = np.array([np.interp(zc, T2_Z, grid[:, c])
                                 for c in range(grid.shape[1])])
            else:
                d = draw_sorted(self._t3_pools.get((r["tier"], r["female"]), []),
                                r["ts"], rng)
                if d is None:
                    continue
                c3 = self._cand("T3", r, g, self.nrows[d[1]]["label"])
                if c3 is None:
                    continue
                cand = c3
            for i, (mk, code, side) in self._fam_keys(family, r):
                b, v = float(r["base"][i]), float(cand[i])
                if math.isfinite(b) and math.isfinite(v):
                    out[(e, mk, code, side)] = mm.PlaceboDraw(
                        d[1], d[0], (_link(v) - _link(b),))
        return out

    @cached_property
    def _t4_sides(
        self,
    ) -> list[tuple[int, int, float, int, list[tuple[int, int, float]]]]:
        """Seed-independent part of the T4 placebo: (event, side, c, k, the
        player's admissible residuals against other rivals)."""
        out = []
        for e in sorted(self.nrows):
            r = self.nrows[e]
            pr = self.t4_index.pair(e, r["ts"], r["home"], r["away"])
            for side, (pl, rv) in enumerate(((r["home"], r["away"]),
                                             (r["away"], r["home"]))):
                k = len(pr[side])
                if k:
                    out.append((e, side, float(r["c4"][side]), k,
                                self.t4_index.others(pl, rv, r["ts"])))
        return out

    def _placebo_t4(self, rng: np.random.Generator, big_k: float
                    ) -> dict[mm.RowKey, mm.PlaceboDraw]:
        """Registered 10-13 placebo, drawn (s.11): the same k residuals of the
        same player, at random from his own earlier matches against OTHER
        rivals (>= 3 back), in place of the pair's. The picks depend on the
        seed only (identical at every grid value); cached per seed."""
        seed_key = int(rng.integers(0, 2**62))
        cache = self.__dict__.setdefault("_t4_pick_cache", {})
        if seed_key not in cache:
            cache.clear()
            picks = []
            for e, side, c, k, pool in self._t4_sides:
                if len(pool) < k:
                    continue
                ix = sorted(int(i) for i in rng.choice(len(pool), k, replace=False))
                last = pool[ix[-1]]
                picks.append((e, side, c, k, float(np.mean([pool[i][2] for i in ix])),
                              last))
            cache[seed_key] = picks
        out: dict[mm.RowKey, mm.PlaceboDraw] = {}
        for e, side, c, k, rbar, last in cache[seed_key]:
            out[(e, "games_won_for", 0, side)] = mm.PlaceboDraw(
                last[1], last[0], (t4_x(c, k, rbar, big_k),))
        return out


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
    n = sub.add_parser("neigh")
    n.add_argument("--db", type=Path, default=DB)
    n.add_argument("--history", type=Path, default=HISTORY)
    n.add_argument("--out", type=Path, default=NEIGH)
    a = ap.parse_args(argv)
    if a.cmd == "price":
        globals()["N_SIMS"] = a.n_sims
    if a.cmd == "dump":
        print(dump(a.db, a.out))
    elif a.cmd == "price":
        print(price(a.history, a.out))
    else:
        print(neigh(a.db, a.history, a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
