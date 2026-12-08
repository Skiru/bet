#!/usr/bin/env python3
r"""Forecast-quality scoreboard: every sport x market family, out of sample
(read-only evidence; operator 2026-12-08 "statistical markets are the heart").

Two phases, so the heavy reading runs once:

  collect  - per day, joins every settled row to what the day priced it on and
             writes data/stat_audit_2026-12-08/scoreboard/rows_<d>.jsonl.gz.
             Football / tennis: `sofa_settled_row` (p_central, sample_mean,
             actual_value, outcome, offered_odds, de-vigged market_p) joined on
             (event, market, subject, line, direction) to 08_refusals.json
             (every row with its confidence and its gate reason; null = passed)
             and to 05_sheet.json's `centre` (the expectation SHEET priced the
             row on; streamed, never loaded whole). Measured sports: the
             line-evidence `<sport>_superbet_settled.jsonl` (model p built
             before the day, graded y) joined to 08_refusals_sports.json
             (confidence, odds; market p de-vigged proportionally from the
             sibling sides at the same key).
  report   - per scope: (1) centre vs actual (bias, MAE, raw sample mean's MAE
             beside it, by offered line) on one observation per (event,
             subject, market); (2) calibration of confidence and p_central
             (realised - claimed), all rows and claimed >= 0.70, by decile, 95%
             match bootstrap (Poisson weights, fixed seed); (3) log loss /
             Brier of p_central / confidence vs the de-vigged price, same rows;
             (4) AUC within 1/odds bands of width 0.10 (n-weighted mean over
             bands with both classes and >= 20 rows).

Every settled day is out of sample for the curves: they are fitted on history
replay, never on our settled days (CLAUDE.md "Confidence"). Pooled across the
days of --from..--to, which span several switches (model-state.md (f)); the
scoreboard says so in its header.

  PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_stat_forecast_scoreboard.py \
      collect --from 2026-11-18 --to 2026-12-07 \
      [--db data/stat_audit_2026-12-08/sofa.db]
  PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_stat_forecast_scoreboard.py \
      report --from 2026-11-18 --to 2026-12-07 [--md-out f] [--json-out f]
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import sqlite3
import sys
from collections import defaultdict
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

_ROOT = Path(__file__).resolve().parents[2]
SCRATCH = _ROOT / "data" / "stat_audit_2026-12-08" / "scoreboard"
SHARED_DB = _ROOT / "data" / "stat_audit_2026-12-08" / "sofa.db"
LIVE_DB = _ROOT / "data" / "sofa.db"
SPORTS = ("hockey", "basketball", "volleyball", "cs2")
B = 400
SEED = 20261208
MIN_MATCHES = 30
CAL_GAP = 0.03
REL_BIAS = 0.03

FloatArr = npt.NDArray[np.float64]

# Football / tennis markets that are not a count of a statistic (outcome,
# joint, comparative): calibration only, no centre-vs-actual.
_NOT_COUNT_PREFIX = (
    "result",
    "htft",
    "double_chance",
    "dc_and",
    "btts",
    "first_goal",
    "draw_no_bet",
    "higher_scoring_half",
    "team_scores_both_halves",
    "half_goals_combo",
    "set_score",
    "match_won",
    "set1_won",
    "set2_won",
    "most_",
    "both_over",
    "handicap",
)


def is_count_market(market: str) -> bool:
    return not market.startswith(_NOT_COUNT_PREFIX)


def family_group(sport: str, market: str) -> str:
    """'count' (a statistic's count), 'joint' (both_over / most / handicap of
    a statistic) or 'result' (who wins, score, goals combos)."""
    m = market
    if sport in SPORTS:
        if any(
            t in m
            for t in (
                "winner",
                "1x2",
                "dnb",
                "double_chance",
                "exact",
                "set1_match",
                "sets_count",
                "odd_even",
                "handicap",
                "team_wins_set",
                "team_sets",
            )
        ):
            return "result"
        return "count"
    if m.startswith(("both_over", "most_", "handicap_")):
        return "joint"
    if is_count_market(m):
        return "count"
    return "result"


def days(a: str, b: str) -> list[str]:
    d0, d1 = date.fromisoformat(a), date.fromisoformat(b)
    out = []
    while d0 <= d1:
        out.append(d0.isoformat())
        d0 += timedelta(days=1)
    return out


def iter_json_array(path: Path, chunk: int = 1 << 23) -> Iterator[dict[str, Any]]:
    """The objects of a top-level JSON array, streamed."""
    dec = json.JSONDecoder()
    buf = ""
    pos = 0
    started = False
    eof = False
    with path.open("r", encoding="utf-8") as fh:
        while True:
            # skip separators
            while True:
                while pos < len(buf) and buf[pos] in " \t\r\n,":
                    pos += 1
                if not started and pos < len(buf):
                    if buf[pos] != "[":
                        raise ValueError(f"{path}: not a JSON array")
                    started = True
                    pos += 1
                    continue
                break
            if pos < len(buf) and buf[pos] == "]":
                return
            try:
                if pos >= len(buf):
                    raise ValueError("need more")
                obj, end = dec.raw_decode(buf, pos)
            except ValueError:
                if eof:
                    return
                more = fh.read(chunk)
                if not more:
                    eof = True
                buf = buf[pos:] + more
                pos = 0
                continue
            if isinstance(obj, dict):
                yield obj
            pos = end


def _subj(v: object) -> str:
    return str(v or "").strip().lower()


def _key(
    eid: object, market: object, subject: object, line: object, direction: object
) -> tuple[int, str, str, float, str]:
    ln = float(line) if isinstance(line, (int, float)) else float("nan")
    return (int(eid), str(market), _subj(subject), round(ln, 2), str(direction))  # type: ignore[call-overload]


def open_db(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def collect_football_tennis(
    day: str, conn: sqlite3.Connection, out: Any
) -> dict[str, int]:
    run = _ROOT / "runs" / "sofa" / day
    conf: dict[tuple[int, str, str, float, str], tuple[float | None, str | None]] = {}
    ref = run / "08_refusals.json"
    if ref.exists():
        doc = json.loads(ref.read_text())
        ev = doc["events"]
        for r in doc["rows"]:
            e = ev[r[0]]
            if r[5] is None:
                continue
            conf[_key(e["sofascore_event_id"], r[1], r[4], r[5], r[6])] = (r[9], r[10])
        del doc
    centre: dict[tuple[int, str, str, float, str], float] = {}
    sheet = run / "05_sheet.json"
    if sheet.exists():
        for s in iter_json_array(sheet):
            c = s.get("centre")
            if (
                isinstance(c, (int, float))
                and s.get("offered_odds") is not None
                and s.get("line") is not None
            ):
                centre[
                    _key(
                        s["sofascore_event_id"],
                        s["market"],
                        s.get("subject"),
                        s["line"],
                        s["direction"],
                    )
                ] = float(c)
    stats = {"rows": 0, "with_conf": 0, "with_centre": 0}
    cur = conn.execute(
        "SELECT sport, sofascore_event_id, market, subject, line, direction,"
        " sample_size,"
        " sample_mean, p_central, market_p, actual_value, outcome, offered_odds"
        " FROM sofa_settled_row WHERE run_date = ? AND offered_odds IS NOT NULL",
        (day,),
    )
    for sp, eid, mk, subj, line, dr, n, sm, pc, mp, act, outc, odds in cur:
        if outc not in ("WIN", "LOSS"):
            continue
        k = _key(eid, mk, subj, line, dr)
        c, reason = conf.get(k, (None, "NO_CONF_ROW"))
        ctr = centre.get(k)
        stats["rows"] += 1
        stats["with_conf"] += c is not None
        stats["with_centre"] += ctr is not None
        out.write(
            json.dumps(
                {
                    "sp": sp,
                    "d": day,
                    "e": eid,
                    "m": mk,
                    "s": _subj(subj),
                    "l": line,
                    "dr": dr,
                    "n": n,
                    "sm": sm,
                    "pc": pc,
                    "mp": mp,
                    "a": act,
                    "y": 1 if outc == "WIN" else 0,
                    "o": odds,
                    "c": c,
                    "r": reason,
                    "ctr": ctr,
                },
                separators=(",", ":"),
            )
            + "\n"
        )
    return stats


def load_sport_settled(
    sport: str, first: str, last: str, rows_dir: Path
) -> dict[tuple[int, str, int, str, float, str], tuple[float, int]]:
    idx: dict[tuple[int, str, int, str, float, str], tuple[float, int]] = {}
    path = rows_dir / f"{sport}_superbet_settled.jsonl"
    with path.open() as fh:
        for line in fh:
            if '"date": "' not in line:
                continue
            dpos = line.index('"date": "') + 9
            d = line[dpos : dpos + 10]
            if d < first or d > last:
                continue
            r = json.loads(line)
            if r.get("y") is None:
                continue
            eid = int(str(r["game"]).rsplit(":", 1)[-1])
            ln = r.get("line")
            idx[
                (
                    eid,
                    r["family"],
                    int(r.get("period") or 0),
                    _subj(r.get("subject")),
                    round(float(ln), 2) if ln is not None else float("nan"),
                    str(r["side"]),
                )
            ] = (float(r["p"]), int(r["y"]))
    return idx


def nan_key_fix(
    idx: dict[tuple[int, str, int, str, float, str], tuple[float, int]],
) -> dict[tuple[int, str, int, str, float, str], tuple[float, int]]:
    """NaN != NaN as a dict key: map line-less keys to a sentinel."""
    return {
        (k[0], k[1], k[2], k[3], -999.0 if math.isnan(k[4]) else k[4], k[5]): v
        for k, v in idx.items()
    }


def cmd_collect(args: argparse.Namespace) -> int:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    db = (
        Path(args.db)
        if args.db
        else (SHARED_DB if (SHARED_DB.parent / "READY").exists() else LIVE_DB)
    )
    conn = open_db(db)
    ds = days(args.date_from, args.date_to)
    sport_idx: dict[tuple[int, str, int, str, float, str], tuple[float, int]] = {}
    if not args.skip_sports:
        rows_dir = Path(args.sport_rows_dir)
        for sp in SPORTS:
            sport_idx.update(
                nan_key_fix(load_sport_settled(sp, ds[0], ds[-1], rows_dir))
            )
            print(f"sport index {sp}: {len(sport_idx)} keys", flush=True)
    for d in ds:
        path = SCRATCH / f"rows_{d}.jsonl.gz"
        if path.exists() and not args.force:
            print(f"{d}: kept", flush=True)
            continue
        tmp = path.with_suffix(".tmp")
        with gzip.open(tmp, "wt") as out:
            ft = collect_football_tennis(d, conn, out) if not args.skip_football else {}
            st: dict[str, int] = {}
            if sport_idx:
                st = collect_sports_fixed(d, sport_idx, out)
        tmp.rename(path)
        print(f"{d}: football/tennis {ft} sports {st}", flush=True)
    return 0


def collect_sports_fixed(
    day: str,
    idx: dict[tuple[int, str, int, str, float, str], tuple[float, int]],
    out: Any,
) -> dict[str, int]:
    run = _ROOT / "runs" / "sofa" / day
    ref = run / "08_refusals_sports.json"
    stats = {"rows": 0, "joined": 0}
    if not ref.exists():
        return stats
    doc = json.loads(ref.read_text())
    ev = doc["events"]
    rows = doc["rows"]

    def ln(v: object) -> float:
        return round(float(v), 2) if isinstance(v, (int, float)) else -999.0

    sib: dict[tuple[int, str, int, str, float], list[float]] = defaultdict(list)
    # the line-evidence game id is Superbet's event id ("s:<date>:<superbet id>")
    rows = [r for r in rows if str(ev[r[0]].get("superbet_event_id") or "").isdigit()]
    for r in rows:
        if r[7]:
            sib[
                (
                    int(ev[r[0]]["superbet_event_id"]),
                    r[1],
                    int(r[3] or 0),
                    _subj(r[4]),
                    ln(r[5]),
                )
            ].append(1.0 / float(r[7]))
    for r in rows:
        if r[9] is None or not r[7]:
            continue
        e = ev[r[0]]
        eid = int(e["superbet_event_id"])
        stats["rows"] += 1
        k = (eid, str(r[1]), int(r[3] or 0), _subj(r[4]), ln(r[5]), str(r[6]))
        hit = idx.get(k)
        if hit is None:
            continue
        stats["joined"] += 1
        s = sib[k[:5]]
        mp = (1.0 / float(r[7])) / sum(s) if len(s) >= 2 else None
        out.write(
            json.dumps(
                {
                    "sp": e["sport"],
                    "d": day,
                    "e": eid,
                    "m": r[1],
                    "per": k[2],
                    "s": k[3],
                    "l": r[5],
                    "dr": r[6],
                    "pc": hit[0],
                    "y": hit[1],
                    "o": r[7],
                    "c": r[9],
                    "r": r[10],
                    "mp": mp,
                },
                separators=(",", ":"),
            )
            + "\n"
        )
    return stats


# ---------------------------------------------------------------- report


def _boot_weights(n_matches: int, rng: np.random.Generator) -> FloatArr:
    return rng.poisson(1.0, size=(B, n_matches)).astype(np.float64)


def ratio_ci(
    num: FloatArr, den: FloatArr, rng: np.random.Generator
) -> tuple[float, float, float]:
    """Point and 95% match-bootstrap interval of sum(num) / sum(den), where
    num and den are per-match aggregates."""
    point = float(num.sum() / den.sum())
    w = _boot_weights(len(num), rng)
    dn = w @ den
    ok = dn > 0
    reps = (w @ num)[ok] / dn[ok]
    lo, hi = np.percentile(reps, [2.5, 97.5])
    return point, float(lo), float(hi)


def _per_match(match: npt.NDArray[np.int64], vals: FloatArr, n_m: int) -> FloatArr:
    return np.bincount(match, weights=vals, minlength=n_m).astype(np.float64)


def calibration(
    match: npt.NDArray[np.int64], y: FloatArr, p: FloatArr, rng: np.random.Generator
) -> dict[str, Any]:
    n_m = int(match.max()) + 1 if len(match) else 0
    out: dict[str, Any] = {"n": len(y), "matches": int(len(np.unique(match)))}
    if len(y) == 0:
        return out
    diff = _per_match(match, y - p, n_m)
    cnt = _per_match(match, np.ones_like(y), n_m)
    keep = cnt > 0
    g, lo, hi = ratio_ci(diff[keep], cnt[keep], rng)
    out.update(claimed=float(p.mean()), realised=float(y.mean()), gap=g, lo=lo, hi=hi)
    dec = []
    bins = np.clip((p * 10).astype(int), 0, 9)
    for b in range(10):
        sel = bins == b
        if sel.sum() < 50:
            continue
        m_sel = match[sel]
        if len(np.unique(m_sel)) < MIN_MATCHES:
            continue
        dd = _per_match(m_sel, y[sel] - p[sel], n_m)
        cc = _per_match(m_sel, np.ones(int(sel.sum())), n_m)
        k = cc > 0
        gg, ll, hh = ratio_ci(dd[k], cc[k], rng)
        dec.append(
            {
                "bin": f"{b / 10:.1f}-{(b + 1) / 10:.1f}",
                "n": int(sel.sum()),
                "matches": int(k.sum()),
                "claimed": float(p[sel].mean()),
                "gap": gg,
                "lo": ll,
                "hi": hh,
            }
        )
    out["deciles"] = dec
    return out


def _ll(y: FloatArr, p: FloatArr) -> float:
    q = np.clip(p, 1e-4, 1 - 1e-4)
    return float(-(y * np.log(q) + (1 - y) * np.log(1 - q)).mean())


def auc(y: FloatArr, s: FloatArr) -> float | None:
    pos = y == 1
    n1, n0 = int(pos.sum()), int((~pos).sum())
    if n1 == 0 or n0 == 0:
        return None
    order = s.argsort(kind="mergesort")
    ranks = np.empty(len(s), dtype=np.float64)
    ss = s[order]
    i = 0
    r = np.arange(1, len(s) + 1, dtype=np.float64)
    # average ranks for ties
    while i < len(ss):
        j = i
        while j + 1 < len(ss) and ss[j + 1] == ss[i]:
            j += 1
        r[i : j + 1] = (i + j + 2) / 2.0
        i = j + 1
    ranks[order] = r
    return float((ranks[pos].sum() - n1 * (n1 + 1) / 2.0) / (n1 * n0))


def within_band_auc(
    y: FloatArr, inv_odds: FloatArr, scores: dict[str, FloatArr]
) -> dict[str, Any]:
    res: dict[str, Any] = {}
    bands = np.floor(inv_odds * 10).astype(int)
    for name, s in scores.items():
        tot, acc = 0, 0.0
        for b in np.unique(bands):
            sel = bands == b
            if sel.sum() < 20:
                continue
            a = auc(y[sel], s[sel])
            if a is None:
                continue
            tot += int(sel.sum())
            acc += a * int(sel.sum())
        res[name] = acc / tot if tot else None
        res["n_" + name] = tot
    return res


def load_rows(ds: list[str]) -> Iterator[dict[str, Any]]:
    for d in ds:
        path = SCRATCH / f"rows_{d}.jsonl.gz"
        if not path.exists():
            continue
        with gzip.open(path, "rt") as fh:
            for line in fh:
                yield json.loads(line)


def score_scope(rows: list[dict[str, Any]], rng: np.random.Generator) -> dict[str, Any]:
    mids: dict[tuple[str, int], int] = {}
    match = np.array(
        [mids.setdefault((r["d"], r["e"]), len(mids)) for r in rows], dtype=np.int64
    )
    y = np.array([r["y"] for r in rows], dtype=np.float64)
    pc = np.array([r["pc"] for r in rows], dtype=np.float64)
    out: dict[str, Any] = {"n": len(rows), "matches": len(mids)}
    out["p_central"] = calibration(match, y, pc, rng)
    hi = pc >= 0.70
    out["p_central_hi"] = (
        calibration(match[hi], y[hi], pc[hi], rng) if hi.any() else {"n": 0}
    )
    has_c = np.array([r["c"] is not None for r in rows])
    if has_c.any():
        c = np.array(
            [r["c"] if r["c"] is not None else np.nan for r in rows], dtype=np.float64
        )
        out["confidence"] = calibration(match[has_c], y[has_c], c[has_c], rng)
        chi = has_c & (np.nan_to_num(c) >= 0.70)
        out["confidence_hi"] = (
            calibration(match[chi], y[chi], c[chi], rng) if chi.any() else {"n": 0}
        )
        printable = np.array([r["r"] is None for r in rows]) & has_c
        out["confidence_passed"] = (
            calibration(match[printable], y[printable], c[printable], rng)
            if printable.any()
            else {"n": 0}
        )
    has_mp = (
        np.array([r.get("mp") is not None for r in rows]) & has_c
        if has_c.any()
        else np.zeros(len(rows), bool)
    )
    if has_mp.sum() >= 50:
        mp = np.array(
            [r["mp"] if r.get("mp") is not None else np.nan for r in rows],
            dtype=np.float64,
        )
        c = np.array(
            [r["c"] if r["c"] is not None else np.nan for r in rows], dtype=np.float64
        )
        sel = has_mp
        out["scores"] = {
            "n": int(sel.sum()),
            "ll_p_central": _ll(y[sel], pc[sel]),
            "ll_confidence": _ll(y[sel], c[sel]),
            "ll_market": _ll(y[sel], mp[sel]),
            "brier_p_central": float(((pc[sel] - y[sel]) ** 2).mean()),
            "brier_confidence": float(((c[sel] - y[sel]) ** 2).mean()),
            "brier_market": float(((mp[sel] - y[sel]) ** 2).mean()),
        }
    inv = np.array([1.0 / r["o"] for r in rows], dtype=np.float64)
    if has_c.any():
        c = np.array(
            [r["c"] if r["c"] is not None else np.nan for r in rows], dtype=np.float64
        )
        sc = {"confidence": c[has_c], "p_central": pc[has_c]}
        out["auc_in_band"] = within_band_auc(y[has_c], inv[has_c], sc)
    return out


def _has_centre(r: dict[str, Any]) -> bool:
    """A row whose `centre` is an expectation. A rating-only row (no sample:
    card halves, incident markets, league rate) stores its probability in
    `centre` (centre == p_central), not a count - left out."""
    c = r.get("ctr")
    if c is None:
        return False
    return not (not r.get("n") and abs(float(c) - float(r["pc"])) < 1e-6)


def score_centre(
    rows: list[dict[str, Any]], rng: np.random.Generator
) -> dict[str, Any]:
    """One observation per (day, event, subject): centre vs actual."""
    seen: dict[tuple[str, int, str], dict[str, Any]] = {}
    for r in rows:
        if not _has_centre(r):
            continue
        seen.setdefault((r["d"], r["e"], r["s"]), r)
    obs = list(seen.values())
    if len(obs) < 20:
        return {"n": len(obs)}
    mids: dict[tuple[str, int], int] = {}
    match = np.array(
        [mids.setdefault((r["d"], r["e"]), len(mids)) for r in obs], dtype=np.int64
    )
    a = np.array([r["a"] for r in obs], dtype=np.float64)
    ctr = np.array([r["ctr"] for r in obs], dtype=np.float64)
    sm = np.array(
        [r["sm"] if r.get("sm") is not None else np.nan for r in obs], dtype=np.float64
    )
    n_m = len(mids)
    cnt = _per_match(match, np.ones_like(a), n_m)
    b, lo, hi = ratio_ci(_per_match(match, a - ctr, n_m), cnt, rng)
    has_sm = ~np.isnan(sm) & (np.array([(r.get("n") or 0) > 0 for r in obs]))
    out: dict[str, Any] = {
        "n": len(obs),
        "matches": n_m,
        "mean_actual": float(a.mean()),
        "mean_centre": float(ctr.mean()),
        "bias": b,
        "lo": lo,
        "hi": hi,
        "mae_centre": float(np.abs(a - ctr).mean()),
        "rel_bias": b / float(a.mean()) if a.mean() else None,
    }
    if has_sm.sum() >= 20:
        out["mae_sample_mean_same_rows"] = float(np.abs(a[has_sm] - sm[has_sm]).mean())
        out["mae_centre_same_rows"] = float(np.abs(a[has_sm] - ctr[has_sm]).mean())
        out["bias_sample_mean"] = float((a[has_sm] - sm[has_sm]).mean())
    # by offered line: rows of distinct (event, subject, line)
    by_line: dict[float, list[float]] = defaultdict(list)
    seen_l: set[tuple[str, int, str, float]] = set()
    for r in rows:
        if not _has_centre(r):
            continue
        k = (r["d"], r["e"], r["s"], r["l"])
        if k in seen_l:
            continue
        seen_l.add(k)
        by_line[r["l"]].append(r["a"] - r["ctr"])
    out["by_line"] = {
        str(k): {"n": len(v), "bias": float(np.mean(v))}
        for k, v in sorted(by_line.items())
        if len(v) >= 30
    }
    return out


def _sig(c: dict[str, Any]) -> bool:
    return bool(
        c.get("matches", 0) >= MIN_MATCHES
        and c.get("gap") is not None
        and abs(c["gap"]) > CAL_GAP
        and (c["lo"] > 0 or c["hi"] < 0)
    )


def flag_of(res: dict[str, Any]) -> list[str]:
    """Calibration flags. Confidence is judged where it prints (claimed >=
    0.70): it is a lowered number by design (line evidence only lowers), so
    over all rows it understates. p_central (the raw statistic's probability)
    is judged over every priced row of the scope and at >= 0.70."""
    flags: list[str] = []
    for part, label in (
        ("confidence_hi", "conf>=.70"),
        ("p_central", "p_central"),
        ("p_central_hi", "p_central>=.70"),
    ):
        c = res.get(part) or {}
        if _sig(c):
            flags.append(
                f"{label} {c['gap']:+.3f} [{c['lo']:+.3f},{c['hi']:+.3f}]"
                f" n={c['n']}/{c['matches']}m"
            )
    return flags


def _f(v: object, fmt: str = "{:+.3f}") -> str:
    return fmt.format(v) if isinstance(v, (int, float)) else "-"


def _ci(c: dict[str, Any] | None) -> str:
    if not c or c.get("gap") is None:
        return "-"
    return f"{c['gap']:+.3f} [{c['lo']:+.3f}, {c['hi']:+.3f}] ({c['n']}/{c['matches']})"


def _row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


CENTRE_HEAD = [
    "sport",
    "rynek",
    "n / mecze",
    "śr. rzecz.",
    "śr. centre",
    "bias [95% CI]",
    "bias wzgl.",
    "MAE centre",
    "MAE śr. próby vs centre (te same)",
    "flaga",
]
SCOPE_HEAD = [
    "sport",
    "rynek",
    "kier.",
    "grupa",
    "conf >= 0.70",
    "conf, przeszły bramki",
    "p_central (wszystkie)",
    "p_central >= 0.70",
    "LL p_c / conf / rynek",
    "AUC w paśmie conf / p_c",
    "flagi",
]


def _centre_cells(c: dict[str, Any]) -> list[str]:
    return [
        c["sport"],
        c["market"],
        f"{c['n']}/{c['matches']}",
        f"{c['mean_actual']:.2f}",
        f"{c['mean_centre']:.2f}",
        f"{c['bias']:+.3f} [{c['lo']:+.3f}, {c['hi']:+.3f}]",
        _f(c.get("rel_bias"), "{:+.1%}"),
        f"{c['mae_centre']:.3f}",
        _f(c.get("mae_sample_mean_same_rows"), "{:.3f}")
        + " vs "
        + _f(c.get("mae_centre_same_rows"), "{:.3f}"),
        "**TAK**" if c["flag"] else "",
    ]


def _scope_cells(r: dict[str, Any]) -> list[str]:
    sc = r.get("scores") or {}
    ll = "-"
    if sc:
        ll = " / ".join(
            _f(sc.get(k), "{:.3f}")
            for k in ("ll_p_central", "ll_confidence", "ll_market")
        )
    au = r.get("auc_in_band") or {}
    auc_s = "-"
    if au:
        auc_s = (
            _f(au.get("confidence"), "{:.3f}")
            + " / "
            + _f(au.get("p_central"), "{:.3f}")
            + f" ({au.get('n_confidence', 0)})"
        )
    return [
        r["sport"],
        r["market"],
        r["direction"],
        r["group"],
        _ci(r.get("confidence_hi")),
        _ci(r.get("confidence_passed")),
        _ci(r.get("p_central")),
        _ci(r.get("p_central_hi")),
        ll,
        auc_s,
        f"**{len(r['flags'])}**" if r["flags"] else "",
    ]


def tables_md(doc: dict[str, Any]) -> str:
    """The scoreboard's tables (Polish headers); the narrative is by hand."""
    out: list[str] = [
        f"Okno {doc['from']}..{doc['to']}; {doc['pooled']};"
        f" bootstrap {doc['bootstrap']}.\n",
        "### Środek (centre SHEET) vs rzeczywista wartość"
        " - jedna obserwacja na (mecz, podmiot, rynek)\n",
        _row(CENTRE_HEAD),
        _row(["---"] * len(CENTRE_HEAD)),
    ]
    for c in sorted(doc["centres"], key=lambda r: (r["sport"], r["market"])):
        out.append(_row(_centre_cells(c)))
    out += [
        "\n### Kalibracja, log loss, AUC w paśmie ceny"
        " - zakres (sport, rynek, kierunek)\n",
        "Luka = zrealizowane - deklarowane (ujemna = model obiecuje za dużo);"
        " (n/mecze).\n",
        _row(SCOPE_HEAD),
        _row(["---"] * len(SCOPE_HEAD)),
    ]
    for r in sorted(
        doc["scopes"],
        key=lambda r: (r["sport"], r["group"], r["market"], r["direction"]),
    ):
        out.append(_row(_scope_cells(r)))
    return "\n".join(out) + "\n"


def cmd_report(args: argparse.Namespace) -> int:
    ds = days(args.date_from, args.date_to)
    rng = np.random.default_rng(SEED)
    scopes: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in load_rows(ds):
        per = r.get("per")
        mk = r["m"] if not per else f"{r['m']}#p{per}"
        dr = r["dr"] if r["dr"] in ("OVER", "UNDER") else "SIDE"
        scopes[(r["sp"], mk, dr)].append(r)
    results: list[dict[str, Any]] = []
    by_market: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for (sp, mk, dr), rows in sorted(scopes.items()):
        by_market[(sp, mk)].extend(rows)
        if len(rows) < 100:
            continue
        res = score_scope(rows, rng)
        res.update(
            sport=sp, market=mk, direction=dr, group=family_group(sp, mk.split("#")[0])
        )
        res["flags"] = flag_of(res)
        results.append(res)
        print(
            f"{sp:10s} {mk:32s} {dr:5s} n={res['n']:6d}"
            f" m={res['matches']:5d} {res['flags']}",
            flush=True,
        )
    centres: list[dict[str, Any]] = []
    for (sp, mk), rows in sorted(by_market.items()):
        if sp in SPORTS or not is_count_market(mk):
            continue
        cres = score_centre(rows, rng)
        if cres.get("n", 0) < 20:
            continue
        cres.update(sport=sp, market=mk)
        rb = cres.get("rel_bias")
        cres["flag"] = bool(
            cres.get("matches", 0) >= MIN_MATCHES
            and (cres["lo"] > 0 or cres["hi"] < 0)
            and rb is not None
            and abs(rb) >= REL_BIAS
        )
        centres.append(cres)
    doc = {
        "from": ds[0],
        "to": ds[-1],
        "pooled": "every settled day in the window, across the switches live"
        " in it (model-state.md (f)); never across sports",
        "bootstrap": f"{B} Poisson match resamples, seed {SEED}",
        "scopes": results,
        "centres": centres,
    }
    out = (
        Path(args.json_out)
        if args.json_out
        else SCRATCH / f"scoreboard_{ds[0]}_{ds[-1]}.json"
    )
    out.write_text(json.dumps(doc, indent=1))
    md_out = Path(args.md_out) if args.md_out else out.with_suffix(".md")
    md_out.write_text(tables_md(doc))
    print(f"wrote {out} and {md_out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--from", dest="date_from", required=True)
    c.add_argument("--to", dest="date_to", required=True)
    c.add_argument("--db", default=None)
    c.add_argument(
        "--sport-rows-dir",
        default=str(_ROOT / "data" / "line_evidence" / "rows_before_2026-12-08"),
    )
    c.add_argument("--skip-sports", action="store_true")
    c.add_argument("--skip-football", action="store_true")
    c.add_argument("--force", action="store_true")
    r = sub.add_parser("report")
    r.add_argument("--from", dest="date_from", required=True)
    r.add_argument("--to", dest="date_to", required=True)
    r.add_argument("--json-out", default=None)
    r.add_argument("--md-out", default=None)
    args = ap.parse_args(argv)
    if args.cmd == "collect":
        return cmd_collect(args)
    return cmd_report(args)


if __name__ == "__main__":
    sys.exit(main())
