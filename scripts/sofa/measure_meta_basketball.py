"""Basketball adapter of the metadata study (2026-12-14): families B1-B4.

Spec (frozen, Polish): docs/sofa/evidence/meta_prereg_2026-12-14.md s.8.3;
harness: scripts/sofa/measure_meta.py. Measurement only: nothing here writes
config/, a database or data/cache/. NCAA is out (D-M15).

Baselines (s.6), from the frozen copy ``data/refit_2026-12-09/sofa.db``
(``mode=ro``), dumped once by ``prepare`` / ``prepare-players`` (heavy, Q6:
take ``HEAVY.lock``) to ``data/measure_meta_2026-12-14/basketball/``:

* team markets: the production as-of walk of the basketball score model
  (measure_meta_hockey.walk_expectations - sport_confidence.walk_forward_rows'
  loop) with today's flags (freshness, strict league rate, season restart,
  BB_NBA_SHAPE), read at ``ScoreModel.expected``; the regulation points of a
  side / the total / the first half / a quarter are normal with the model's
  own spread (the shared game, team-game and quarter shocks of
  ``_basketball`` times the game's noise factor) - the same SD in every arm.
  The target is the regulation score the model forecasts (no overtime).
* player props (B2): ``fit_player_model.History`` / ``replay_game``
  (team_from_side, the live basketball reader) with the NBA form
  (config/sofa_nba_player_form.json read-only: rate half-life, minutes
  half-life, back-to-back factor); the count's mean and an NB alpha matched
  to the model pmf's variance.

Families (one pure function each, as-of t_b = 05:00Z of the sofa day,
aggregates read games starting <= t_b - 3 h):

* B1 (U, K): x_a = share of (points + assists) of absent rotation players
  (>= 5 of the team's last 15 box games) -> own points; x_d = their minutes
  share -> the opponent's points; each minus the mean of the last 15 games.
  U: absent from today's box; K = K_persist: absent from the previous box
  game and typed ``missing`` there (today's list never read).
* B2 (U, K): x1 = minutes share of absent same-position teammates, x2 = their
  usage share (FGA + 0.44 FTA + TOV), minus the last-15 means; NBA props.
  Position group = the box position's first letter (GF -> G, FC -> F, CF -> C,
  FG -> F; ``pos_group``). The subject never counts in his own absent set
  (``b2_subject_x``); at K his group comes from his last earlier box
  (``asof_pos_group``), at U from today's box.
* B3 (U = K): the H2 rest vector on NBA + leagues with a b2b share >= 5% in
  development.
* B4 (U = K): tempo (Oliver possessions per 48, last 15 box games, min 5):
  x1 = (t_A - L)(t_B - L), x2 = |t_A - t_B| on total / h1_total /
  quarter_total (the halves and quarters inherit the total's beta). Only a
  complete box feeds the tempo history (``box_complete``: FGA > 0 both
  sides, game seconds within [R - 180, R + 1320], R 2,880 / 2,400 per
  competition); ``prepare-pace`` (light) writes its inputs to pace_box.pkl.

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_meta_basketball.py \\
        prepare | prepare-players
"""

from __future__ import annotations

import argparse
import bisect
import json
import math
import pickle
import sqlite3
import sys
import time
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from bet.sofa.comparability import is_friendly_event
from bet.sofa.score_model import BB_HALVES_COMPETITIONS, load_events
from bet.sofa.shadow import SPORTS
from bet.sofa.sport_confidence import parse_history
from scripts.sofa import measure_meta as mm
from scripts.sofa import measure_meta_hockey as hk
from scripts.sofa.measure_meta import BaselineRow, FamilySpec, PlaceboDraw, RowKey

OUT = mm.STUDY_DIR / "basketball"
PREP = OUT / "prep.pkl"
PLAYERS = OUT / "players.pkl"
PACE_BOX = OUT / "pace_box.pkl"  # eid -> (fga home, fga away, sec home, sec away)
NBA = 132
EUROLEAGUE = 138
PTS = "bb_pts_for"
TOTAL, H1_TOTAL, Q_TOTAL = "total", "h1_total", "quarter_total"
B2_MARKETS = (
    "player_points",
    "player_rebounds",
    "player_assists",
    "player_threes",
    "player_pts_reb",
    "player_pts_ast",
    "player_reb_ast",
    "player_pts_reb_ast",
)
ROT_WINDOW = 15
ROT_MIN = 5
TEMPO_WINDOW = 15
TEMPO_MIN = 5
LEAGUE_MIN_GAMES = 10
B2B_LEAGUE_SHARE = 0.05
B2B_LEAGUE_MIN_TEAM_GAMES = 50
COPY_DELAY_S = 2 * 86400
# B4 box-completeness rule (class (a) fix 2026-12-14): a game feeds the
# tempo history only with FGA > 0 on both sides and each side's game seconds
# (players' seconds / 5) within [R - 180, R + 1320], R = the competition's
# regulation length (2,880 s NBA format, 2,400 s FIBA) - for NBA exactly
# [2,700; 4,200].
REG_SECONDS = (2400.0, 2880.0)
BOX_SEC_BELOW = 180.0
BOX_SEC_ABOVE = 1320.0

Rec = dict[str, Any]


def is_ncaa(comp: int, name: str) -> bool:
    return comp in BB_HALVES_COMPETITIONS or "NCAA" in name.upper()


# --------------------------------------------------------------------------
# spreads of the baseline (score_model._basketball, analytic)
def sds(g: Mapping[str, Any]) -> dict[str, float]:
    """Regulation SD of a side, the total, the first half and one quarter:
    per quarter a side scores m + G + U_side + e_q (G shared, U per side),
    so side = 4G + 4U + sum e (16g^2 + 16u^2 + 4q^2), total 64g^2 + 32u^2 +
    8q^2, half 16g^2 + 8u^2 + 4q^2, quarter 4g^2 + 2u^2 + 2q^2; without the
    fitted shocks every quarter is independent at period_sd. Rounding and
    the zero floor are ignored. All times the game's noise factor."""
    nm = float(g["noise"])
    if g.get("game_sd") is None:
        s = float(g["period_sd"])
        v = {"side": 4 * s * s, "total": 8 * s * s, "h1": 4 * s * s, "q": 2 * s * s}
    else:
        a, u, q = (
            float(g["game_sd"]) ** 2,
            float(g["team_sd"]) ** 2,
            float(g["quarter_sd"]) ** 2,
        )
        v = {
            "side": 16 * a + 16 * u + 4 * q,
            "total": 64 * a + 32 * u + 8 * q,
            "h1": 16 * a + 8 * u + 4 * q,
            "q": 4 * a + 2 * u + 2 * q,
        }
    return {k: nm * math.sqrt(max(x, 1e-9)) for k, x in v.items()}


# --------------------------------------------------------------------------
# rotation / absences (B1, B2): pure
POS_GROUPS = ("G", "F", "C")


def pos_group(pos: Any) -> str:
    """B2 position group of a box position: its FIRST letter when that is
    G / F / C (GF -> G, FG -> F, FC -> F, CF -> C), else "" (no group).
    Class (a) fix 2026-12-14: the compound positions (~17% of NBA
    player-games) read group "" before, so their rows had x1 = 0 and absent
    compound-position teammates entered no group's x1."""
    s = str(pos or "").strip().upper()
    return s[0] if s[:1] in POS_GROUPS else ""


def rotation_states(
    games: list[Rec], *, window: int = ROT_WINDOW, min_apps: int = ROT_MIN
) -> list[Rec]:
    """Per box game of ONE team (sorted; keys eid, ts, players {pid: {sec,
    pa, usage, pos}}, missing (pids typed `missing`), has_missing): the
    rotation as of t_b - 3 h (>= min_apps of the last `window` box games),
    each member's minutes / points+assists / usage share of the team over
    those games and position, the U set (not in today's box) and the K set
    (K_persist: not in the previous box game and typed `missing` there; a
    previous game without the list -> empty set, k_source 'none')."""
    out: list[Rec] = []
    for g in games:
        cut = hk.cutoff(g["ts"])
        prior = [h for h in games if h["ts"] <= cut and h["eid"] != g["eid"]][-window:]
        st: Rec = {"eid": g["eid"], "ts": g["ts"], "ok": False}
        if prior:
            apps: dict[int, int] = defaultdict(int)
            sums: dict[str, dict[int, float]] = {
                m: defaultdict(float) for m in ("sec", "pa", "usage")
            }
            team = {m: 0.0 for m in sums}
            pos: dict[int, str] = {}
            for h in prior:
                for pid, v in h["players"].items():
                    apps[pid] += 1
                    pos[pid] = pos_group(v.get("pos"))
                    for m in sums:
                        x = float(v.get(m) or 0.0)
                        sums[m][pid] += x
                        team[m] += x
            rot = [p for p in apps if apps[p] >= min_apps]
            if rot and all(team[m] > 0 for m in team):
                prev = prior[-1]
                has = bool(prev.get("has_missing"))
                st.update(
                    ok=True,
                    shares={m: {p: sums[m][p] / team[m] for p in rot} for m in sums},
                    pos={p: pos[p] for p in rot},
                    u_set=frozenset(p for p in rot if p not in g["players"]),
                    k_set=frozenset(
                        p
                        for p in rot
                        if has
                        and p not in prev["players"]
                        and p in prev.get("missing", ())
                    ),
                    k_source="prev_game" if has else "none",
                    prev_eid=prev["eid"],
                    prev_ts=prev["ts"],
                )
        out.append(st)
    return out


def _ref(hist: list[tuple[int, Any]], cut: int, window: int = ROT_WINDOW) -> list[Any]:
    return [v for t, v in hist if t <= cut][-window:]


def b1_features(games: list[Rec], states: list[Rec]) -> list[Rec]:
    """B1 per team box game: (x_a, x_d) at U and K, deviations from the mean
    U raw value of the last 15 box games (>= 5 needed)."""
    hist: list[tuple[int, tuple[float, float]]] = []
    out: list[Rec] = []
    for g, st in zip(games, states, strict=True):
        res: Rec = {
            "eid": g["eid"],
            "U": None,
            "K": None,
            "k_source": st.get("k_source", "none"),
        }
        if st["ok"]:
            sh = st["shares"]

            def raw(
                s: frozenset[int], sh: Mapping[str, Mapping[int, float]] = sh
            ) -> tuple[float, float]:
                return (sum(sh["pa"][p] for p in s), sum(sh["sec"][p] for p in s))

            ru, rk = raw(st["u_set"]), raw(st["k_set"])
            ref = _ref(hist, hk.cutoff(g["ts"]))
            if len(ref) >= ROT_MIN:
                m = np.mean(np.array(ref), axis=0)
                res["U"] = (ru[0] - float(m[0]), ru[1] - float(m[1]))
                res["K"] = (rk[0] - float(m[0]), rk[1] - float(m[1]))
            hist.append((g["ts"], ru))
        out.append(res)
    return out


def b2_features(games: list[Rec], states: list[Rec]) -> list[Rec]:
    """B2 per team box game: group -> (x1, x2) at U and K; x1 = minutes share
    of absent rotation players of the group, x2 = usage share of every absent
    rotation player; minus the mean U raw value of the last 15 box games."""
    hist: list[tuple[int, dict[str, tuple[float, float]]]] = []
    out: list[Rec] = []
    groups = (*POS_GROUPS, "")
    for g, st in zip(games, states, strict=True):
        res: Rec = {
            "eid": g["eid"],
            "U": None,
            "K": None,
            "k_source": st.get("k_source", "none"),
        }
        if st["ok"]:
            sh, pos = st["shares"], st["pos"]

            def raw(
                s: frozenset[int],
                sh: Mapping[str, Mapping[int, float]] = sh,
                pos: Mapping[int, str] = pos,
            ) -> dict[str, tuple[float, float]]:
                x2 = sum(sh["usage"][p] for p in s)
                return {
                    gr: (sum(sh["sec"][p] for p in s if pos[p] == gr), x2)
                    for gr in groups
                }

            ru, rk = raw(st["u_set"]), raw(st["k_set"])
            ref = _ref(hist, hk.cutoff(g["ts"]))
            if len(ref) >= ROT_MIN:
                m = {
                    gr: np.mean(np.array([r[gr] for r in ref]), axis=0) for gr in groups
                }
                res["U"] = {
                    gr: (ru[gr][0] - float(m[gr][0]), ru[gr][1] - float(m[gr][1]))
                    for gr in groups
                }
                res["K"] = {
                    gr: (rk[gr][0] - float(m[gr][0]), rk[gr][1] - float(m[gr][1]))
                    for gr in groups
                }
                res["ref"] = {gr: (float(m[gr][0]), float(m[gr][1])) for gr in groups}
            hist.append((g["ts"], ru))
        out.append(res)
    return out


def b2_subject_x(
    st: Mapping[str, Any], f2: Mapping[str, Any], level: str, pid: int, grp: str
) -> tuple[float, float] | None:
    """B2 (x1, x2) of ONE subject: the team's absent set at `level` (U:
    u_set, K: k_set) WITHOUT the subject himself, x1 = minutes share of its
    members of group `grp`, x2 = their usage share, minus the team's
    reference means (``b2_features`` "ref"). Class (a) fix 2026-12-14
    (review_iter2 X2): a subject missing in the previous game and playing
    today was in his own K_persist set, so his own usage / minutes entered
    his feature. When the subject is not in the set the value is exactly the
    team-level ``b2_features`` value."""
    if not st.get("ok") or f2.get(level) is None:
        return None
    s: frozenset[int] = st["u_set" if level == "U" else "k_set"]
    if pid not in s:
        x = f2[level][grp]
        return (float(x[0]), float(x[1]))
    s = s - {pid}
    sh, pos, ref = st["shares"], st["pos"], f2["ref"][grp]
    x1 = sum(sh["sec"][p] for p in s if pos[p] == grp)
    x2 = sum(sh["usage"][p] for p in s)
    return (x1 - ref[0], x2 - ref[1])


def asof_pos_group(hist: Sequence[tuple[int, int, str]], cut: int, eid: int) -> str:
    """B2 at K: the subject's position group from his LAST earlier box (a
    game starting <= `cut` = t_b - 3 h, not game `eid`) whose position maps
    to G / F / C; none -> "" (no group). `hist` = his (ts, eid, box
    position) sorted by (ts, eid). Today's box is never read (review_iter2
    MINOR: K read the position from the target game's box)."""
    i = bisect.bisect_right([h[0] for h in hist], cut)
    for ts, e, pos in reversed(hist[:i]):
        if e != eid and ts <= cut:
            grp = pos_group(pos)
            if grp:
                return grp
    return ""


# --------------------------------------------------------------------------
# tempo (B4): pure
def tempo_features(games: list[Rec]) -> list[Rec]:
    """Per box game (sorted; keys eid, ts, comp, season, home, away, pace -
    the game's possessions per 48 or None): each team's tempo = mean pace of
    its last 15 box games (>= 5) starting <= t_b - 3 h, the league mean L =
    the competition-season's mean pace as-of (>= 10 games; else the
    competition's last 365 days), x1 = (t_A - L)(t_B - L), x2 = |t_A - t_B|."""
    team_hist: dict[int, list[tuple[int, float]]] = defaultdict(list)
    lg_hist: dict[tuple[int, Any], list[tuple[int, float]]] = defaultdict(list)
    comp_hist: dict[int, list[tuple[int, float]]] = defaultdict(list)
    out: list[Rec] = []
    for g in games:
        cut = hk.cutoff(g["ts"])
        res: Rec = {"eid": g["eid"], "x": None, "tempo": None, "L": None}
        ta = [v for t, v in team_hist[g["home"]] if t <= cut][-TEMPO_WINDOW:]
        tb = [v for t, v in team_hist[g["away"]] if t <= cut][-TEMPO_WINDOW:]
        lg = [v for t, v in lg_hist[(g["comp"], g["season"])] if t <= cut]
        if len(lg) < LEAGUE_MIN_GAMES:
            lg = [v for t, v in comp_hist[g["comp"]] if cut - 365 * 86400 <= t <= cut]
        if (
            len(ta) >= TEMPO_MIN
            and len(tb) >= TEMPO_MIN
            and len(lg) >= LEAGUE_MIN_GAMES
        ):
            a, b, lm = float(np.mean(ta)), float(np.mean(tb)), float(np.mean(lg))
            res.update(x=((a - lm) * (b - lm), abs(a - b)), tempo=(a, b), L=lm)
        out.append(res)
        if g.get("pace") is not None:
            for team in (g["home"], g["away"]):
                team_hist[team].append((g["ts"], float(g["pace"])))
            lg_hist[(g["comp"], g["season"])].append((g["ts"], float(g["pace"])))
            comp_hist[g["comp"]].append((g["ts"], float(g["pace"])))
    return out


def game_pace(sides: Sequence[Mapping[str, float]]) -> float | None:
    """Oliver possessions (FGA - ORB + TOV + 0.44 FTA), the mean of both
    sides' estimates, per 48 minutes of the game's own length."""
    if len(sides) != 2:
        return None
    poss = [s["fga"] - s["orb"] + s["tov"] + 0.44 * s["fta"] for s in sides]
    secs = [s["sec"] for s in sides]
    if min(secs) <= 0 or min(poss) <= 0:
        return None
    minutes = float(np.mean(secs)) / 5 / 60
    if minutes < 30:
        return None
    return float(np.mean(poss)) * 48 / minutes


def pace_parts(sides: Sequence[Mapping[str, float]]) -> tuple[float, ...] | None:
    """(FGA home, FGA away, game seconds home, game seconds away) of a box;
    game seconds = the side's players' seconds / 5."""
    if len(sides) != 2:
        return None
    return (
        float(sides[0]["fga"]),
        float(sides[1]["fga"]),
        float(sides[0]["sec"]) / 5,
        float(sides[1]["sec"]) / 5,
    )


def regulation_seconds(
    parts: Mapping[int, Sequence[float]],
    comp_of: Mapping[int, int],
    ts_of: Mapping[int, int],
    before: int,
) -> dict[int, float]:
    """competition -> regulation game seconds (a format attribute, never the
    score): the median side game seconds of its box games starting before
    `before` (B4's development end), snapped to the nearer of 2,400 / 2,880;
    a competition without such a game uses all its box games."""
    early: dict[int, list[float]] = defaultdict(list)
    every: dict[int, list[float]] = defaultdict(list)
    for eid, v in parts.items():
        c = comp_of[eid]
        every[c].extend(v[2:4])
        if ts_of[eid] < before:
            early[c].extend(v[2:4])
    out: dict[int, float] = {}
    for c, vals in every.items():
        med = float(np.median(early.get(c) or vals))
        out[c] = min(REG_SECONDS, key=lambda r: abs(r - med))
    return out


def box_complete(parts: Sequence[float], reg: float) -> bool:
    """The B4 box-completeness rule: FGA > 0 on both sides and both sides'
    game seconds within [reg - 180, reg + 1320]."""
    fga0, fga1, s0, s1 = parts
    lo, hi = reg - BOX_SEC_BELOW, reg + BOX_SEC_ABOVE
    return fga0 > 0 and fga1 > 0 and lo <= s0 <= hi and lo <= s1 <= hi


# --------------------------------------------------------------------------
# prepare (heavy, Q6)
def parse_bb_box(
    payload: Any, keep_players: bool
) -> tuple[list[dict[str, float]], list[Rec]] | None:
    """Per side the possession components; with keep_players the NBA rows
    {players: {pid: {sec, pa, usage, pos}}, missing, has_missing}."""
    if not isinstance(payload, dict):
        return None
    tot: list[dict[str, float]] = []
    pl: list[Rec] = []
    for side in ("home", "away"):
        sd = payload.get(side) or {}
        t = {"fga": 0.0, "orb": 0.0, "tov": 0.0, "fta": 0.0, "sec": 0.0}
        players: dict[int, dict[str, Any]] = {}
        for p in sd.get("players") or []:
            pid = (p.get("player") or {}).get("id")
            st = p.get("statistics") or {}
            sec = hk._num(st, "secondsPlayed")
            if not isinstance(pid, int) or not sec or sec <= 0:
                continue
            fga = hk._num(st, "fieldGoalAttempts") or 0.0
            fta = hk._num(st, "freeThrowAttempts") or 0.0
            tov = hk._num(st, "turnovers") or 0.0
            t["fga"] += fga
            t["fta"] += fta
            t["tov"] += tov
            t["orb"] += hk._num(st, "offensiveRebounds") or 0.0
            t["sec"] += sec
            if keep_players:
                players[pid] = {
                    "sec": sec,
                    "pa": (hk._num(st, "points") or 0.0)
                    + (hk._num(st, "assists") or 0.0),
                    "usage": fga + 0.44 * fta + tov,
                    "pos": str(
                        p.get("position")
                        or (p.get("player") or {}).get("position")
                        or ""
                    ),
                }
        tot.append(t)
        mp = sd.get("missingPlayers")
        pl.append(
            {
                "players": players,
                "missing": frozenset(
                    int((m.get("player") or {})["id"])
                    for m in (mp or [])
                    if m.get("type") == "missing"
                    and isinstance((m.get("player") or {}).get("id"), int)
                ),
                "has_missing": "missingPlayers" in sd,
            }
        )
    if not any(t["sec"] > 0 for t in tot):
        return None
    return tot, pl


def _meta(events: Mapping[int, Mapping[str, Any]]) -> tuple[dict[int, Rec], set[int]]:
    meta: dict[int, Rec] = {}
    friendly: set[int] = set()
    for eid, e in events.items():
        try:
            tour = e.get("tournament") or {}
            ut = tour.get("uniqueTournament") or {}
            meta[int(eid)] = {
                "ts": int(e["startTimestamp"]),
                "comp": int(ut.get("id", tour.get("id"))),  # type: ignore[arg-type]
                "comp_name": str(ut.get("name") or tour.get("name") or ""),
                "tour_name": str(tour.get("name") or ""),
                "season": (e.get("season") or {}).get("id"),
                "home": int(e["homeTeam"]["id"]),
                "away": int(e["awayTeam"]["id"]),
                "status": (e.get("status") or {}).get("type"),
            }
        except (KeyError, TypeError, ValueError):
            continue
        if is_friendly_event(dict(e)):
            friendly.add(int(eid))
    return meta, friendly


def prepare(db: Path, out: Path) -> dict[str, Any]:
    t0 = time.time()
    sport = SPORTS["basketball"]
    events = load_events(str(db), sport)
    print(f"events {len(events)} {time.time() - t0:.0f}s", file=sys.stderr, flush=True)
    history = parse_history(events, sport, None)
    walk = hk.walk_expectations(
        history,
        sport,
        mm._ep("2025-10-01"),
        mm.END_TS,
        freshness=True,
        strict_league_rate=True,
        season_restart=True,
        nba_shape=True,
        late_in_mean=None,
    )
    del history
    print(f"walk {len(walk)} {time.time() - t0:.0f}s", file=sys.stderr, flush=True)
    sched = hk.schedule_of(events)
    meta, friendly = _meta(events)
    del events
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.execute("PRAGMA busy_timeout = 60000")
    pace: dict[int, float] = {}
    parts: dict[int, tuple[float, ...]] = {}
    nba: dict[int, list[Rec]] = {}
    fetched: dict[int, str | None] = {}
    want = sorted(
        e
        for e, m in meta.items()
        if m["status"] == "finished"
        and e not in friendly
        and not is_ncaa(m["comp"], m["comp_name"])
        and m["ts"] >= mm._ep("2024-09-01")
    )
    for n, eid in enumerate(want):
        payload, fa = hk.read_box(con, eid)
        parsed = parse_bb_box(payload, meta[eid]["comp"] == NBA)
        if parsed is not None:
            pc = game_pace(parsed[0])
            if pc is not None:
                pace[eid] = pc
                pp = pace_parts(parsed[0])
                if pp is not None:
                    parts[eid] = pp
            if meta[eid]["comp"] == NBA:
                nba[eid] = parsed[1]
                fetched[eid] = fa
        if n % 5000 == 0:
            print(
                f"box {n}/{len(want)} {time.time() - t0:.0f}s",
                file=sys.stderr,
                flush=True,
            )
    con.close()
    doc = {
        "walk": walk,
        "sched": sched,
        "meta": meta,
        "friendly": friendly,
        "pace": pace,
        "nba": nba,
        "fetched": fetched,
        "db": str(db),
        "flags": {
            "freshness": True,
            "strict_league_rate": True,
            "season_restart": True,
            "nba_shape": True,
            "pace": False,
            "pace_level": False,
            "overtime": False,
        },
        "code_sha": mm.git_head(mm.REPO),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as f:
        pickle.dump(doc, f, protocol=pickle.HIGHEST_PROTOCOL)
    _write_pace_box(parts, db, out.parent / PACE_BOX.name)
    return {
        "walk": len(walk),
        "pace": len(pace),
        "nba": len(nba),
        "secs": round(time.time() - t0),
    }


def _write_pace_box(
    parts: Mapping[int, tuple[float, ...]], db: Path, out: Path
) -> None:
    doc = {"parts": dict(parts), "db": str(db), "code_sha": mm.git_head(mm.REPO)}
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as f:
        pickle.dump(doc, f, protocol=pickle.HIGHEST_PROTOCOL)


def prepare_pace(db: Path, prep: Path, out: Path) -> dict[str, Any]:
    """Light (no walk): re-read the box of every game with a pace in
    ``prep.pkl`` and write the box-completeness inputs (``pace_box.pkl``) -
    the same parts ``prepare`` writes beside a fresh prep."""
    t0 = time.time()
    with prep.open("rb") as f:
        doc = pickle.load(f)
    if Path(doc["db"]) != db:
        raise SystemExit(f"prep.pkl was built from {doc['db']}, not {db}")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.execute("PRAGMA busy_timeout = 60000")
    parts: dict[int, tuple[float, ...]] = {}
    for eid in sorted(doc["pace"]):
        payload, _fa = hk.read_box(con, eid)
        parsed = parse_bb_box(payload, False)
        pp = None if parsed is None else pace_parts(parsed[0])
        again = None if parsed is None else game_pace(parsed[0])
        if pp is None or again != doc["pace"][eid]:
            con.close()
            raise SystemExit(f"box {eid} no longer gives prep.pkl's pace")
        parts[eid] = pp
    con.close()
    _write_pace_box(parts, db, out)
    return {"parts": len(parts), "secs": round(time.time() - t0)}


def prepare_players(db: Path, out: Path) -> dict[str, Any]:
    """B2 baseline: fit_player_model.History (NBA teams' games, team_from_side)
    and replay_game with the NBA form for every NBA game of the window."""
    import bet.sofa.player_model as pm
    from scripts.sofa import fit_player_model as fpm

    t0 = time.time()
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.execute("PRAGMA busy_timeout = 60000")
    evs: dict[int, tuple[int, int, int]] = {}
    nba_ids: list[int] = []
    friendly: set[int] = set()
    rows = con.execute(
        "SELECT event_id, start_ts, event_json FROM sofa_listed_event "
        "WHERE sport = 'basketball'"
    )
    teams_nba: set[int] = set()
    parsed: list[tuple[int, int, int, int, int]] = []
    for eid, ts, text in rows:
        ev = json.loads(text)
        if not isinstance(ev, dict):
            continue
        if is_friendly_event(ev):
            friendly.add(int(eid))
            continue
        home = (ev.get("homeTeam") or {}).get("id")
        away = (ev.get("awayTeam") or {}).get("id")
        start = ts if isinstance(ts, int) else ev.get("startTimestamp")
        ut = ((ev.get("tournament") or {}).get("uniqueTournament") or {}).get("id")
        if isinstance(home, int) and isinstance(away, int) and isinstance(start, int):
            parsed.append((int(eid), int(start), home, away, int(ut or 0)))
            if ut == NBA:
                teams_nba.update((home, away))
    for eid, start, home, away, ut in parsed:
        if home in teams_nba or away in teams_nba:
            evs[eid] = (start, home, away)
            if ut == NBA and mm._ep("2025-10-01") <= start < mm.END_TS:
                nba_ids.append(eid)
    lineups: dict[int, str] = {}
    ids = list(evs)
    for i in range(0, len(ids), 900):
        chunk = ids[i : i + 900]
        marks = ",".join("?" * len(chunk))
        for eid, text in con.execute(
            "SELECT sofascore_event_id, lineups_json FROM sofa_event_stats "
            f"WHERE lineups_json IS NOT NULL AND sofascore_event_id IN ({marks})",
            chunk,
        ):
            lineups[int(eid)] = str(text)
    listing: list[tuple[int, int, int]] = []
    for team in sorted(teams_nba):
        listing.extend(
            (team, int(e), int(t))
            for e, t in con.execute(
                "SELECT event_id, start_ts FROM sofa_listing_event "
                "WHERE entity_id = ? AND kind = 'last'",
                (team,),
            )
            if int(e) not in friendly
        )
    con.close()
    print(
        f"history events {len(evs)} lineups {len(lineups)} {time.time() - t0:.0f}s",
        file=sys.stderr,
        flush=True,
    )
    history = fpm.History.build(
        "basketball", evs, listing, lineups, team_from_side=True
    )
    allspecs = fpm.family_specs("basketball")
    specs = [s for s in allspecs if s.family in B2_MARKETS]
    prm = pm.sport_params("basketball")
    form = pm.load_form()
    out_rows: list[Rec] = []
    for n, eid in enumerate(sorted(nba_ids, key=lambda e: evs[e][0])):
        start = evs[eid][0]
        cut = pm.history_cutoff(start, start)
        for rec in fpm.replay_game(history, eid, specs):
            tl = history.listing.get(rec.team)
            last = None
            if tl is not None:
                import bisect as _b

                i = _b.bisect_left(tl[0], cut)
                last = tl[0][i - 1] if i else None
            b2b = last is not None and start - last < form.back_to_back_max_rest_s
            for f, spec in enumerate(specs):
                own = fpm.family_sample(rec, f, prm.max_sample)
                y = rec.act[f]
                if len(own) < pm.MIN_APPEARANCES or y is None:
                    continue
                pool = rec.pools[prm.pool][f]
                counts, mean = pm.count_distribution(
                    own,
                    pool,
                    prm,
                    rate_half_life=form.rate_half_life,
                    minutes_half_life=form.minutes_half_life,
                    scale=form.back_to_back_factors.get(spec.family, 1.0)
                    if b2b
                    else 1.0,
                )
                ks = np.arange(len(counts))
                pmf = np.asarray(counts, dtype=float)
                var = float(np.sum(pmf * (ks - mean) ** 2))
                alpha = max((var - mean) / max(mean, 1e-9) ** 2, 1e-6)
                out_rows.append(
                    {
                        "eid": eid,
                        "ts": start,
                        "team": rec.team,
                        "pid": rec.pid,
                        "market": spec.family,
                        "mean": float(mean),
                        "alpha": float(alpha),
                        "y": float(y),
                        "n": len(own),
                    }
                )
        if n % 200 == 0:
            print(
                f"replay {n}/{len(nba_ids)} rows {len(out_rows)}"
                f" {time.time() - t0:.0f}s",
                file=sys.stderr,
                flush=True,
            )
    doc = {
        "rows": out_rows,
        "db": str(db),
        "code_sha": mm.git_head(mm.REPO),
        "form": {
            "rate_half_life": form.rate_half_life,
            "minutes_half_life": form.minutes_half_life,
        },
        "params": {"pool": prm.pool, "max_sample": prm.max_sample},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as fo:
        pickle.dump(doc, fo, protocol=pickle.HIGHEST_PROTOCOL)
    return {
        "rows": len(out_rows),
        "games": len(nba_ids),
        "secs": round(time.time() - t0),
    }


# --------------------------------------------------------------------------
# the adapter
class BasketballAdapter:
    sport = "basketball"

    def __init__(
        self,
        prep: Mapping[str, Any] | None = None,
        players: Mapping[str, Any] | None = None,
        study: mm.Study | None = None,
    ) -> None:
        self._prep = prep
        self._players = players
        self.study = study or mm.Study()
        self.sources = (str(PREP), str(PLAYERS), str(PACE_BOX)) if prep is None else ()
        self.specs: dict[str, FamilySpec] = {
            "B1": FamilySpec(
                "B1",
                {PTS: "points"},
                PTS,
                ("x_a", "x_d_opp"),
                (-1, 1),
                0.0133,
                bucket="abs_eta",
                levels=("U", "K"),
            ),
            "B2": FamilySpec(
                "B2",
                dict.fromkeys(B2_MARKETS, "count"),
                "player_points",
                ("x1_minutes", "x2_usage"),
                (1, 1),
                0.03,
                bucket="abs_eta",
                levels=("U", "K"),
            ),
            "B3": FamilySpec(
                "B3",
                {PTS: "points"},
                PTS,
                (
                    "own_hours",
                    "own_b2b",
                    "own_3in4",
                    "opp_hours",
                    "opp_b2b",
                    "opp_3in4",
                ),
                (0, -1, 0, 0, 0, 0),
                0.0133,
                bucket="natural",
                has_lag=True,
                shared_component=False,
            ),
            "B4": FamilySpec(
                "B4",
                {TOTAL: "points", H1_TOTAL: "points", Q_TOTAL: "points"},
                TOTAL,
                ("x1_tempo_product", "x2_tempo_gap"),
                (1, 0),
                0.01,
                inherit={H1_TOTAL: TOTAL, Q_TOTAL: TOTAL},
                bucket="abs_eta",
            ),
        }
        self._cache: dict[str, Any] = {}
        self.pace_rule: dict[str, Any] = {}

    @property
    def prep(self) -> Mapping[str, Any]:
        if self._prep is None:
            with PREP.open("rb") as f:
                self._prep = pickle.load(f)
        return self._prep

    @property
    def pace_box(self) -> Mapping[int, Sequence[float]]:
        """eid -> (FGA home, FGA away, game sec home, game sec away); a test
        prep carries it as ``prep["pace_box"]``."""
        if "pace_box" not in self._cache:
            if "pace_box" in self.prep:
                self._cache["pace_box"] = dict(self.prep["pace_box"])
            else:
                with PACE_BOX.open("rb") as f:
                    self._cache["pace_box"] = dict(pickle.load(f)["parts"])
        return dict(self._cache["pace_box"])

    def pace_ok(self) -> frozenset[int]:
        """Games whose box passes the completeness rule - the only games
        that feed the B4 tempo history (rows of the others stay, their
        feature from other games). Counts in ``self.pace_rule``."""
        if "pace_ok" not in self._cache:
            meta, pace, parts = self.prep["meta"], self.prep["pace"], self.pace_box
            missing = [e for e in pace if e not in parts]
            if missing:
                raise RuntimeError(
                    f"{len(missing)} pace games without box parts - run prepare-pace"
                )
            reg = regulation_seconds(
                {e: parts[e] for e in pace},
                {e: meta[e]["comp"] for e in pace},
                {e: meta[e]["ts"] for e in pace},
                mm.PERIODS["B4"].dev_end,
            )
            ok = set()
            n_fga = n_sec = 0
            for e in pace:
                v = parts[e]
                if not (v[0] > 0 and v[1] > 0):
                    n_fga += 1
                if not box_complete((1.0, 1.0, v[2], v[3]), reg[meta[e]["comp"]]):
                    n_sec += 1
                if box_complete(v, reg[meta[e]["comp"]]):
                    ok.add(e)
            self._cache["pace_ok"] = frozenset(ok)
            self.pace_rule = {
                "games_with_pace": len(pace),
                "kept": len(ok),
                "excluded": len(pace) - len(ok),
                "fga_zero": n_fga,
                "seconds_out": n_sec,
                "comps_2880": sorted(c for c, r in reg.items() if r == 2880.0),
            }
        return frozenset(self._cache["pace_ok"])

    @property
    def players(self) -> Mapping[str, Any]:
        if self._players is None:
            with PLAYERS.open("rb") as f:
                self._players = pickle.load(f)
        return self._players

    # ---- populations
    def _b3_comps(self) -> frozenset[int]:
        if "b3c" in self._cache:
            return frozenset(self._cache["b3c"])
        p = mm.PERIODS["B3"]
        n: dict[int, int] = defaultdict(int)
        b: dict[int, int] = defaultdict(int)
        sched = self.prep["sched"]
        for g in self.prep["walk"]:
            if not (p.dev_start <= g["ts"] < p.dev_end):
                continue
            for team in (g["home"], g["away"]):
                raw = hk.rest_raw(sched.get(team, ()), g["ts"], g["eid"])
                if raw is not None:
                    n[g["comp"]] += 1
                    b[g["comp"]] += int(raw[1] == 1.0)
        comps = {
            c
            for c in n
            if n[c] >= B2B_LEAGUE_MIN_TEAM_GAMES and b[c] / n[c] >= B2B_LEAGUE_SHARE
        } | {NBA}
        self._cache["b3c"] = frozenset(comps)
        return frozenset(comps)

    def _games(self, family: str) -> list[Rec]:
        start = mm.PERIODS[family].dev_start
        meta, fr = self.prep["meta"], self.prep["friendly"]
        pace = self.prep["pace"]
        b3 = self._b3_comps() if family == "B3" else frozenset()
        out = []
        for g in self.prep["walk"]:
            if not (start <= g["ts"] < mm.END_TS) or g["eid"] in fr:
                continue
            m = meta.get(g["eid"], {})
            if is_ncaa(g["comp"], str(m.get("comp_name", ""))):
                continue
            if family in ("B1", "B2") and g["comp"] != NBA:
                continue
            if family == "B3" and g["comp"] not in b3:
                continue
            if (
                family == "B4"
                and g["eid"] not in pace
                and not self._comp_has_pace(g["comp"])
            ):
                continue
            out.append(g)
        return out

    def _comp_has_pace(self, comp: int) -> bool:
        if "pace_comps" not in self._cache:
            meta = self.prep["meta"]
            self._cache["pace_comps"] = {
                meta[e]["comp"] for e in self.prep["pace"] if e in meta
            }
        return comp in self._cache["pace_comps"]

    def _player_rows(self) -> list[Rec]:
        start = mm.PERIODS["B2"].dev_start
        return [r for r in self.players["rows"] if start <= r["ts"] < mm.END_TS]

    def _sides(self, g: Rec) -> dict[int, int]:
        return {g["home"]: 0, g["away"]: 1}

    # ---- protocol
    def baseline_rows(self, family: str) -> Iterable[BaselineRow]:
        if family == "B2":
            games = {g["eid"]: g for g in self._games("B2")}
            for r in self._player_rows():
                g = games.get(r["eid"])
                if g is None:
                    continue
                yield BaselineRow(
                    r["eid"],
                    r["ts"],
                    hk.t_build(r["ts"]),
                    NBA,
                    r["market"],
                    r["pid"],
                    self._sides(g)[r["team"]],
                    r["mean"],
                    r["alpha"],
                    r["n"],
                    r["team"],
                )
            return
        for g in self._games(family):
            tb = hk.t_build(g["ts"])
            s = sds(g)
            if family == "B4":
                eh, ea = g["eh"], g["ea"]
                yield BaselineRow(
                    g["eid"],
                    g["ts"],
                    tb,
                    g["comp"],
                    TOTAL,
                    0,
                    -1,
                    sum(eh) + sum(ea),
                    s["total"],
                    0,
                    g["home"],
                )
                yield BaselineRow(
                    g["eid"],
                    g["ts"],
                    tb,
                    g["comp"],
                    H1_TOTAL,
                    0,
                    -1,
                    eh[0] + eh[1] + ea[0] + ea[1],
                    s["h1"],
                    0,
                    g["home"],
                )
                for q in range(4):
                    yield BaselineRow(
                        g["eid"],
                        g["ts"],
                        tb,
                        g["comp"],
                        Q_TOTAL,
                        q + 1,
                        -1,
                        eh[q] + ea[q],
                        s["q"],
                        0,
                        g["home"],
                    )
                continue
            for side, team, exp, n in (
                (0, g["home"], g["eh"], g["n_home"]),
                (1, g["away"], g["ea"], g["n_away"]),
            ):
                yield BaselineRow(
                    g["eid"],
                    g["ts"],
                    tb,
                    g["comp"],
                    PTS,
                    0,
                    side,
                    float(sum(exp)),
                    s["side"],
                    n,
                    team,
                )

    def outcomes(self, family: str) -> Mapping[RowKey, float]:
        out: dict[RowKey, float] = {}
        if family == "B2":
            games = {g["eid"]: g for g in self._games("B2")}
            for r in self._player_rows():
                g = games.get(r["eid"])
                if g is not None:
                    out[
                        (r["eid"], r["market"], r["pid"], self._sides(g)[r["team"]])
                    ] = r["y"]
            return out
        for g in self._games(family):
            yh, ya = g["yh"], g["ya"]
            if not (all(np.isfinite(yh)) and all(np.isfinite(ya))):
                continue
            if family == "B4":
                out[(g["eid"], TOTAL, 0, -1)] = float(sum(yh) + sum(ya))
                out[(g["eid"], H1_TOTAL, 0, -1)] = float(yh[0] + yh[1] + ya[0] + ya[1])
                for q in range(4):
                    out[(g["eid"], Q_TOTAL, q + 1, -1)] = float(yh[q] + ya[q])
                continue
            out[(g["eid"], PTS, 0, 0)] = float(sum(yh))
            out[(g["eid"], PTS, 0, 1)] = float(sum(ya))
        return out

    def clusters(self, family: str) -> Mapping[int, tuple[tuple[int, ...], ...]]:
        return {g["eid"]: ((g["home"],), (g["away"],)) for g in self._games(family)}

    def strata(self, family: str) -> Mapping[str, Mapping[RowKey, str]]:
        meta = self.prep["meta"]
        lg: dict[RowKey, str] = {}
        ph: dict[RowKey, str] = {}
        extra: dict[str, dict[RowKey, str]] = defaultdict(dict)
        keys = [k for k in self._row_keys(family)]
        games = {g["eid"]: g for g in self._games(family)}
        rot = self._rotation() if family in ("B1", "B2") else {}
        fetched = self.prep.get("fetched", {})
        for k in keys:
            g = games[k[0]]
            m = meta.get(k[0], {})
            lg[k] = (
                "NBA"
                if g["comp"] == NBA
                else "EUROLEAGUE"
                if g["comp"] == EUROLEAGUE
                else "OTHER"
            )
            tn = str(m.get("tour_name", "")).lower()
            ph[k] = (
                "playoff"
                if ("playoff" in tn or "play-in" in tn or "play-off" in tn)
                else "regular"
            )
            if family == "B3" and k[3] >= 0:
                team = g["home"] if k[3] == 0 else g["away"]
                raw = hk.rest_raw(self.prep["sched"].get(team, ()), g["ts"], g["eid"])
                extra["bucket"][k] = "1" if raw is not None and raw[1] == 1.0 else "0"
            if family in ("B1", "B2") and k[3] >= 0:
                team = g["home"] if k[3] == 0 else g["away"]
                st = rot.get((g["eid"], team))
                if st is not None and st.get("ok"):
                    extra["k_absence_source"][k] = st["k_source"]
                    fa = fetched.get(st["prev_eid"])
                    if fa:
                        try:
                            from datetime import datetime

                            lag = (
                                datetime.fromisoformat(str(fa)).timestamp()
                                - st["prev_ts"]
                            )
                            extra["copy_delay"][k] = (
                                "le2d" if lag <= COPY_DELAY_S else "gt2d"
                            )
                        except ValueError:
                            pass
        return {"league": lg, "phase": ph, **extra}

    def _row_keys(self, family: str) -> list[RowKey]:
        return [r.key for r in self.baseline_rows(family)]

    # ---- features
    def _team_box_games(self) -> dict[int, list[Rec]]:
        if "tbg" in self._cache:
            return dict(self._cache["tbg"])
        meta = self.prep["meta"]
        by: dict[int, list[Rec]] = defaultdict(list)
        for eid, sides in self.prep["nba"].items():
            m = meta.get(eid)
            if m is None:
                continue
            for s, team in ((0, m["home"]), (1, m["away"])):
                by[team].append({"eid": eid, "ts": m["ts"], **sides[s]})
        for t in by:
            by[t].sort(key=lambda r: (r["ts"], r["eid"]))
        self._cache["tbg"] = dict(by)
        return dict(by)

    def _rotation(self) -> dict[tuple[int, int], Rec]:
        if "rot" not in self._cache:
            res: dict[tuple[int, int], Rec] = {}
            b1: dict[tuple[int, int], Rec] = {}
            b2: dict[tuple[int, int], Rec] = {}
            for team, games in self._team_box_games().items():
                st = rotation_states(games)
                for g, s, f1, f2 in zip(
                    games,
                    st,
                    b1_features(games, st),
                    b2_features(games, st),
                    strict=True,
                ):
                    res[(g["eid"], team)] = s
                    b1[(g["eid"], team)] = f1
                    b2[(g["eid"], team)] = f2
            self._cache.update(rot=res, b1=b1, b2=b2)
        return dict(self._cache["rot"])

    def _rest(self, family: str) -> dict[tuple[int, int], tuple[float, ...] | None]:
        key = f"rest_{family}"
        if key not in self._cache:
            recs: list[Rec] = []
            for g in self._games(family):
                for team, opp in ((g["home"], g["away"]), (g["away"], g["home"])):
                    recs.append(
                        {
                            "eid": g["eid"],
                            "ts": g["ts"],
                            "team": team,
                            "opp": opp,
                            "season": g["season"],
                            "sched": self.prep["sched"],
                        }
                    )
            recs.sort(key=lambda r: (r["ts"], r["eid"], r["team"]))
            vals = hk.rest_features(recs)
            self._cache[key] = {
                (r["eid"], r["team"]): v for r, v in zip(recs, vals, strict=True)
            }
        return dict(self._cache[key])

    def _tempo(self) -> dict[int, Rec]:
        if "tempo" not in self._cache:
            meta, pace = self.prep["meta"], self.prep["pace"]
            ok = self.pace_ok()
            games: list[Rec] = []
            for eid, m in meta.items():
                if (
                    m["status"] != "finished"
                    or eid in self.prep["friendly"]
                    or is_ncaa(m["comp"], m["comp_name"])
                    or m["ts"] >= mm.END_TS
                ):
                    continue
                if eid not in pace and not self._comp_has_pace(m["comp"]):
                    continue
                games.append(
                    {
                        "eid": eid,
                        "ts": m["ts"],
                        "comp": m["comp"],
                        "season": m["season"],
                        "home": m["home"],
                        "away": m["away"],
                        "pace": pace.get(eid) if eid in ok else None,
                    }
                )
            games.sort(key=lambda r: (r["ts"], r["eid"]))
            self._cache["tempo_games"] = games
            self._cache["tempo"] = {
                g["eid"]: f for g, f in zip(games, tempo_features(games), strict=True)
            }
        return dict(self._cache["tempo"])

    def feature_rows(
        self, family: str, level: str, grid_value: float | None
    ) -> Mapping[RowKey, Sequence[float]]:
        out: dict[RowKey, Sequence[float]] = {}
        if family == "B4":
            tempo = self._tempo()
            for g in self._games("B4"):
                f = tempo.get(g["eid"])
                if f is None or f["x"] is None:
                    continue
                out[(g["eid"], TOTAL, 0, -1)] = f["x"]
                out[(g["eid"], H1_TOTAL, 0, -1)] = f["x"]
                for q in range(4):
                    out[(g["eid"], Q_TOTAL, q + 1, -1)] = f["x"]
            return out
        if family == "B3":
            rest = self._rest("B3")
            prev = self._prev_row_game(self._games("B3"))
            for g in self._games("B3"):
                for side, team in ((0, g["home"]), (1, g["away"])):
                    if level == "lag":
                        p = prev.get((g["eid"], team))
                        v = rest.get(p) if p is not None else None
                    else:
                        v = rest.get((g["eid"], team))
                    if v is not None:
                        out[(g["eid"], PTS, 0, side)] = v
            return out
        self._rotation()
        lvl = "U" if level == "U" else "K"
        if family == "B1":
            b1 = self._cache["b1"]
            for g in self._games("B1"):
                for side, team, opp in (
                    (0, g["home"], g["away"]),
                    (1, g["away"], g["home"]),
                ):
                    fo, fd = b1.get((g["eid"], team)), b1.get((g["eid"], opp))
                    if fo and fd and fo[lvl] is not None and fd[lvl] is not None:
                        out[(g["eid"], PTS, 0, side)] = (fo[lvl][0], fd[lvl][1])
            return out
        b2, rot = self._cache["b2"], self._cache["rot"]
        games = {g["eid"]: g for g in self._games("B2")}
        for r in self._player_rows():
            gp = games.get(r["eid"])
            f2 = b2.get((r["eid"], r["team"]))
            if gp is None or f2 is None or f2[lvl] is None:
                continue
            side = self._sides(gp)[r["team"]]
            grp = self._b2_group(r["eid"], side, r["pid"], gp["ts"], lvl)
            x = b2_subject_x(rot[(r["eid"], r["team"])], f2, lvl, r["pid"], grp)
            if x is not None:
                out[(r["eid"], r["market"], r["pid"], side)] = x
        return out

    def _pos_hist(self) -> dict[int, list[tuple[int, int, str]]]:
        """Per NBA player: (ts, eid, box position) of every box game, sorted."""
        if "pos_hist" not in self._cache:
            meta = self.prep["meta"]
            h: dict[int, list[tuple[int, int, str]]] = defaultdict(list)
            for eid, sides in self.prep["nba"].items():
                m = meta.get(eid)
                if m is None:
                    continue
                for sd in sides:
                    for pid, v in sd.get("players", {}).items():
                        h[pid].append((m["ts"], eid, str(v.get("pos") or "")))
            for v in h.values():
                v.sort()
            self._cache["pos_hist"] = dict(h)
        return dict(self._cache["pos_hist"])

    def _b2_group(self, eid: int, side: int, pid: int, ts: int, lvl: str) -> str:
        """The B2 subject's position group: U - today's box (the U oracle);
        K - his last earlier box (``asof_pos_group``), never today's."""
        if lvl == "U":
            nba = self.prep["nba"].get(eid, [{}, {}])[side]
            return pos_group(nba.get("players", {}).get(pid, {}).get("pos"))
        return asof_pos_group(self._pos_hist().get(pid, []), hk.cutoff(ts), eid)

    def _prev_row_game(
        self, games: Sequence[Rec]
    ) -> dict[tuple[int, int], tuple[int, int]]:
        last: dict[int, int] = {}
        out: dict[tuple[int, int], tuple[int, int]] = {}
        for g in sorted(games, key=lambda r: (r["ts"], r["eid"])):
            for team in (g["home"], g["away"]):
                if team in last:
                    out[(g["eid"], team)] = (last[team], team)
            for team in (g["home"], g["away"]):
                last[team] = g["eid"]
        return out

    def placebo_draw(
        self, family: str, level: str, seed: int, grid_value: float | None
    ) -> Mapping[RowKey, PlaceboDraw]:
        """s.11 placebos, every draw from a strictly earlier game (>= 3 back):
        B1 / B3 - the same team-season's feature at the donor game (B1: the
        team whose players are absent, i.e. both components from their own
        team's donor game); B2 - the player's team-season donor game's value
        for his group; B4 - each side's tempo replaced by a random other
        team's tempo at an earlier game of the league-season."""
        feats = self.feature_rows(family, level, grid_value)
        if family == "B4":
            return self._b4_placebo(feats, seed)
        rows: dict[RowKey, tuple[int, int, tuple[Any, ...]]] = {}
        values: dict[tuple[int, int], tuple[float, ...]] = {}
        if family == "B2":
            games = {g["eid"]: g for g in self._games("B2")}
            for k, v in feats.items():
                g = games[k[0]]
                team = g["home"] if k[3] == 0 else g["away"]
                grp = (team, g["season"])
                rows[k] = (g["ts"], g["eid"], grp)
            pools: dict[tuple[Any, ...], list[tuple[int, int]]] = defaultdict(list)
            for _k, (ts, eid, grp) in rows.items():
                pools[grp].append((ts, eid))
            rng = np.random.default_rng([seed, 2])
            out: dict[RowKey, PlaceboDraw] = {}
            for k in sorted(rows):
                ts, eid, grp = rows[k]
                d = mm.draw_earlier(sorted(set(pools[grp])), ts, eid, rng)
                if d is None:
                    continue
                donor = feats.get((d[1], k[1], k[2], k[3]))
                if donor is None:
                    alt = self._cache["b2"].get((d[1], grp[0]))
                    lvl = "U" if level == "U" else "K"
                    if alt is None or alt[lvl] is None:
                        continue
                    # the subject's group as his own feature reads it (K: as-of)
                    gp = self._b2_group(k[0], k[3], k[2], ts, lvl)
                    if lvl == "U":
                        donor = alt[lvl].get(gp, alt[lvl][""])
                    else:
                        dx = b2_subject_x(
                            self._cache["rot"][(d[1], grp[0])], alt, lvl, k[2], gp
                        )
                        if dx is None:
                            continue
                        donor = dx
                out[k] = PlaceboDraw(d[1], d[0], tuple(donor))
            return out
        for g in self._games(family):
            for side, team in ((0, g["home"]), (1, g["away"])):
                k = (g["eid"], PTS, 0, side)
                if k in feats:
                    rows[k] = (g["ts"], g["eid"], (team, g["season"]))
                    values[(g["eid"], team)] = tuple(feats[k])
        if family == "B1":
            # each component from its own team's donor game
            b1 = self._cache["b1"]
            lvl = "U" if level == "U" else "K"
            rng = np.random.default_rng([seed, 1])
            pools2: dict[tuple[Any, ...], list[tuple[int, int]]] = defaultdict(list)
            team_rows: dict[tuple[int, int], tuple[int, Any]] = {}
            for g in self._games("B1"):
                for team in (g["home"], g["away"]):
                    f = b1.get((g["eid"], team))
                    if f is not None and f[lvl] is not None:
                        pools2[(team, g["season"])].append((g["ts"], g["eid"]))
                        team_rows[(g["eid"], team)] = (g["ts"], g["season"])
            out1: dict[RowKey, PlaceboDraw] = {}
            games = {g["eid"]: g for g in self._games("B1")}
            for k in sorted(rows):
                g = games[k[0]]
                team, opp = (
                    (g["home"], g["away"]) if k[3] == 0 else (g["away"], g["home"])
                )
                da = mm.draw_earlier(
                    sorted(set(pools2[(team, g["season"])])), g["ts"], g["eid"], rng
                )
                dd = mm.draw_earlier(
                    sorted(set(pools2[(opp, g["season"])])), g["ts"], g["eid"], rng
                )
                if da is None or dd is None:
                    continue
                xa = b1[(da[1], team)][lvl][0]
                xd = b1[(dd[1], opp)][lvl][1]
                dn = da if da[0] >= dd[0] else dd
                out1[k] = PlaceboDraw(dn[1], dn[0], (xa, xd))
            return out1
        return hk.donor_draws(rows, values, seed, family)

    def _b4_placebo(
        self, feats: Mapping[RowKey, Sequence[float]], seed: int
    ) -> dict[RowKey, PlaceboDraw]:
        tempo = self._tempo()
        games_all: list[Rec] = self._cache["tempo_games"]
        pools: dict[tuple[int, Any], list[tuple[int, int]]] = defaultdict(list)
        by_eid = {g["eid"]: g for g in games_all}
        for g in games_all:
            f = tempo.get(g["eid"])
            if f is not None and f["tempo"] is not None:
                pools[(g["comp"], g["season"])].append((g["ts"], g["eid"]))
        rng = np.random.default_rng([seed, 4])
        out: dict[RowKey, PlaceboDraw] = {}
        for g in sorted(self._games("B4"), key=lambda r: (r["ts"], r["eid"])):
            f = tempo.get(g["eid"])
            if f is None or f["x"] is None:
                continue
            pool = sorted(set(pools[(g["comp"], g["season"])]))
            picks = []
            for team in (g["home"], g["away"]):
                d = mm.draw_earlier(pool, g["ts"], g["eid"], rng)
                if d is None:
                    break
                dg = by_eid[d[1]]
                cand = [i for i, t in enumerate((dg["home"], dg["away"])) if t != team]
                if not cand:
                    break
                i = cand[int(rng.integers(0, len(cand)))]
                picks.append((d, tempo[d[1]]["tempo"][i]))
            if len(picks) != 2:
                continue
            lm = float(f["L"])
            a, b = picks[0][1], picks[1][1]
            x = ((a - lm) * (b - lm), abs(a - b))
            dn = max((p[0] for p in picks), key=lambda d: d[0])
            for k in (
                (g["eid"], TOTAL, 0, -1),
                (g["eid"], H1_TOTAL, 0, -1),
                *[(g["eid"], Q_TOTAL, q + 1, -1) for q in range(4)],
            ):
                if k in feats:
                    out[k] = PlaceboDraw(dn[1], dn[0], x)
        return out

    def line_calibration(
        self,
        family: str,
        frame: mm.Frame,
        c_r: np.ndarray,
        c_c: np.ndarray,
        y: np.ndarray,
    ) -> dict[str, list[float]]:
        return hk.fit_line_calibration(self.specs[family], frame, c_r, c_c, y)

    def line_probs(
        self,
        family: str,
        frame: mm.Frame,
        c_r: np.ndarray,
        c_c: np.ndarray,
        y: np.ndarray,
        calibration: Mapping[str, Sequence[float]] | None = None,
    ) -> tuple[Any, Any, Any, Any]:
        return hk.calibrated_line_probs(
            self.specs[family], frame, c_r, c_c, y, calibration
        )


def make_adapter() -> BasketballAdapter:
    return BasketballAdapter()


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, default in (("prepare", PREP), ("prepare-players", PLAYERS)):
        sp = sub.add_parser(name)
        sp.add_argument("--db", type=Path, default=hk.COPY_DB)
        sp.add_argument("--out", type=Path, default=default)
    sp = sub.add_parser("prepare-pace")
    sp.add_argument("--db", type=Path, default=hk.COPY_DB)
    sp.add_argument("--prep", type=Path, default=PREP)
    sp.add_argument("--out", type=Path, default=PACE_BOX)
    a = ap.parse_args(argv)
    if a.cmd == "prepare":
        print(json.dumps(prepare(a.db, a.out)))
    elif a.cmd == "prepare-pace":
        print(json.dumps(prepare_pace(a.db, a.prep, a.out)))
    else:
        print(json.dumps(prepare_players(a.db, a.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
