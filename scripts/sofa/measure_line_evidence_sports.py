"""Read-only measurement: should basketball, volleyball and CS2 read the
line-evidence offset by d bucket (as football / tennis / hockey do), and
should a key's offset - measured on curve >= PRINTABLE_FROM lines - touch
the lines below it?

Pre-registration: data/refit_2026-12-07b/PREREG.md. Report:
docs/sofa/history/POMIAR_LINE_EVIDENCE_SPORTY_2026-12-07.md. Rows: the
`sports` component of measure_offset_gap_k.py's capture
(data/refit_2026-12-07b/sport_rows.pkl).

    PYTHONPATH=src:. .venv/bin/python scripts/sofa/measure_line_evidence_sports.py \\
        --rows data/refit_2026-12-07b/sport_rows.pkl \\
        --out data/refit_2026-12-07b/result.json

Never writes config/, data/line_evidence/ or the database; the evidence is
fitted in memory with line_evidence.fit.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import pickle
import random
import sys
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

_ROOT = Path(__file__).resolve().parents[2]
for _p in (str(_ROOT), str(_ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bet.sofa import epochs  # noqa: E402
from bet.sofa import line_evidence as le  # noqa: E402
from scripts.sofa import measure_offset_gap_k as mog  # noqa: E402
from scripts.sofa.measure_offset_gap_k import Table  # noqa: E402

FArr = npt.NDArray[np.float64]
BArr = npt.NDArray[np.bool_]

K = 800  # epochs.PRICE_GAP_SHRINK_K_800, live from 2026-12-08
INSTALLED_GAP = frozenset({"football", "tennis", "hockey"})
SPORTS = ("basketball", "volleyball", "cs2")
MIN_LINES = 3000
MIN_PRINTABLE = 150
# variant -> (sport, gap offset on, offset only on curve >= PRINTABLE_FROM)
VARIANTS: dict[str, tuple[str, bool, bool]] = {
    "VB": ("basketball", True, False),
    "VBs": ("basketball", False, True),
    "VBgs": ("basketball", True, True),
    "VV1": ("volleyball", True, False),
    "VV2": ("volleyball", False, True),
    "VV12": ("volleyball", True, True),
    "VC": ("cs2", True, False),
    "VCs": ("cs2", False, True),
    "VCgs": ("cs2", True, True),
}
# split -> (fit before, test from, test to exclusive, confirmatory)
SPLITS: dict[str, tuple[str, str, str, bool]] = {
    "S1": ("2026-10-24", "2026-10-24", "2026-11-07", True),
    "S2": ("2026-11-07", "2026-11-07", "2026-12-07", False),
    "S3": ("2026-11-21", "2026-11-21", "2026-12-07", False),
}


def split_rows(
    rows: Sequence[Mapping[str, Any]], lo: str | None, hi: str | None
) -> list[Mapping[str, Any]]:
    out = []
    for r in rows:
        d = mog.row_date(str(r["game"]))
        if (lo is None or d >= lo) and (hi is None or d < hi):
            out.append(r)
    return out


def build_table(
    rows: Sequence[Mapping[str, Any]], doc: dict[str, Any], sports: Sequence[str]
) -> Table:
    """measure_offset_gap_k.Table of the sports' test lines with a curve;
    `gap_on` = the line COULD read a d-bucket offset (priced, the sport has a
    pool in its bucket) - a variant masks it by sport."""
    ev = le.LineEvidence(doc, v2=True, bucket_deff=True, price_gap_sports=INSTALLED_GAP)
    games: dict[str, int] = {}
    cols: dict[str, list[Any]] = defaultdict(list)
    for r in rows:
        if r.get("base") is None or str(r["sport"]) not in sports:
            continue
        sport, key = str(r["sport"]), str(r["key"])
        base, p = float(r["base"]), float(r["p"])
        odds = (
            float(r["odds"]) if r.get("odds") and float(r["odds"]) > 1.0 else math.nan
        )
        d = mog.row_date(str(r["game"]))
        market, direction = mog.market_of(key)
        end = datetime.fromisoformat(d).replace(tzinfo=UTC) + timedelta(hours=23)
        floor = epochs.leg_floor(
            {"sport": sport, "market": market, "direction": direction}, d, 0.70, end
        )
        label, gap_on, cn, cs, pg = "", False, 0.0, 0.0, 0.0
        if not math.isnan(odds):
            label = le.price_gap_bucket(base, odds)
            pool = ((doc.get("sport_printable_by_gap") or {}).get(sport) or {}).get(
                label
            )
            if pool:
                gap_on, pg = True, float(pool["gap"])
                cell = ((doc["keys"].get(sport) or {}).get(key) or {}).get(
                    "printable_by_gap", {}
                ).get(label) or {}
                cn, cs = float(cell.get("n") or 0), float(cell.get("gap_sum") or 0.0)
        band = ev.band_cell(sport, key, p, None if math.isnan(odds) else odds)
        cols["sport"].append(sport)
        cols["key"].append(key)
        cols["game"].append(games.setdefault(str(r["game"]), len(games)))
        cols["date"].append(d)
        cols["y"].append(float(r["y"]))
        cols["p"].append(p)
        cols["base"].append(base)
        cols["odds"].append(odds)
        cols["floor"].append(floor)
        cols["gap_on"].append(gap_on)
        cols["label"].append(label)
        cols["cell_n"].append(cn)
        cols["cell_sum"].append(cs)
        cols["pool_gap"].append(pg)
        cols["key_offset"].append(ev.offset(sport, key))
        cols["cap_n"].append(0.0 if band is None else float(band[0]))
        cols["cap_k"].append(0.0 if band is None else float(band[1]))
    f = np.float64
    n = len(cols["y"])
    return Table(
        sport=cols["sport"],
        key=cols["key"],
        family=[""] * n,
        game=np.asarray(cols["game"], dtype=np.int64),
        date=cols["date"],
        y=np.asarray(cols["y"], f),
        p=np.asarray(cols["p"], f),
        base=np.asarray(cols["base"], f),
        odds=np.asarray(cols["odds"], f),
        floor=np.asarray(cols["floor"], f),
        gap_on=np.asarray(cols["gap_on"], dtype=np.bool_),
        label=cols["label"],
        cell_n=np.asarray(cols["cell_n"], f),
        cell_sum=np.asarray(cols["cell_sum"], f),
        pool_gap=np.asarray(cols["pool_gap"], f),
        fam_n=np.zeros(n, f),
        fam_gap=np.zeros(n, f),
        key_offset=np.asarray(cols["key_offset"], f),
        cap_n=np.asarray(cols["cap_n"], f),
        cap_k=np.asarray(cols["cap_k"], f),
    )


def variant_confidence(
    t: Table, gap_sports: frozenset[str], scope_sports: frozenset[str], k: float = K
) -> FArr:
    """LineEvidence.read on every row: `gap_sports` read the d-bucket offset
    (when it is available), the rest the key's one offset; `scope_sports` add
    no offset to a line whose curve is under PRINTABLE_FROM."""
    sport = np.asarray(t.sport)
    gap = t.gap_on & np.isin(sport, sorted(gap_sports))
    below = np.isin(sport, sorted(scope_sports)) & (t.base < le.PRINTABLE_FROM)
    tv = dataclasses.replace(
        t,
        gap_on=gap & ~below,
        key_offset=np.where(below, 0.0, t.key_offset),
    )
    return mog.confidence(tv, k=float(k))


def reference_reads(
    t: Table,
    doc: dict[str, Any],
    gap_sports: frozenset[str],
    rows_idx: Sequence[int],
    rows: Sequence[Mapping[str, Any]],
) -> list[tuple[float, float]]:
    """(LineEvidence.read, variant_confidence) on chosen rows - the vectorised
    rule against the production reader (gap variants and V0 only)."""
    ev = le.LineEvidence(
        doc,
        v2=True,
        bucket_deff=True,
        price_gap_sports=gap_sports,
        price_gap_shrink_k=K,
    )
    conf = variant_confidence(t, gap_sports, frozenset())
    out = []
    for i in rows_idx:
        r = rows[i]
        odds = None if math.isnan(t.odds[i]) else float(t.odds[i])
        base = (float(r["base"]), "c", 1)
        got = ev.read(t.sport[i], t.key[i], float(t.p[i]), base, odds)
        out.append((math.nan if got is None else got.value, float(conf[i])))
    return out


def sport_metrics(
    t: Table, conf: FArr, conf0: FArr, mask: BArr, boot: mog.Boot
) -> dict[str, Any]:
    y = t.y
    ll, ll0 = mog.logloss(y, conf), mog.logloss(y, conf0)
    br, br0 = mog.brier(y, conf), mog.brier(y, conf0)
    pr, pr0 = mog.printable(t, conf) & mask, mog.printable(t, conf0) & mask
    enter, leave = pr & ~pr0, pr0 & ~pr
    gain = np.where(np.isnan(t.odds), 0.0, t.odds) * y - 1.0
    a70 = mask & (t.base >= le.PRINTABLE_FROM)
    lo70 = mask & (t.base < le.PRINTABLE_FROM)
    return {
        "lines": int(mask.sum()),
        "games": int(len(np.unique(t.game[mask]))),
        "logloss": mog.r4(boot.mean(ll, mask)),
        "dlogloss": mog.r4(boot.mean(ll - ll0, mask)),
        "dbrier": mog.r4(boot.mean(br - br0, mask)),
        "dlogloss70": mog.r4(boot.mean(ll - ll0, a70)),
        "dlogloss_below70": mog.r4(boot.mean(ll - ll0, lo70)),
        "calib": mog.r4(boot.mean(y - conf, mask)),
        "calib70": mog.r4(boot.mean(y - conf, a70)),
        "calib_below70": mog.r4(boot.mean(y - conf, lo70)),
        "printed": int(pr.sum()),
        "printed_games": int(len(np.unique(t.game[pr]))),
        "printed_conf": round(float(conf[pr].mean()), 4) if pr.any() else None,
        "printed_realised_minus_conf": mog.r4(boot.mean(y - conf, pr)),
        "printed_brier": mog.r4(boot.mean(br, pr)),
        "printed_roi_secondary": mog.r4(boot.mean(gain, pr)),
        "enter": int(enter.sum()),
        "leave": int(leave.sum()),
        "enter_realised_minus_conf": mog.r4(boot.mean(y - conf, enter)),
        "leave_realised_minus_conf_v0": mog.r4(boot.mean(y - conf0, leave)),
        "enter_roi_secondary": mog.r4(boot.mean(gain, enter)),
        "leave_roi_secondary": mog.r4(boot.mean(gain, leave)),
        "by_gap_bucket_printed": {
            lab: {
                "n": int((pr & (np.asarray(t.label) == lab)).sum()),
                "realised_minus_conf": mog.r4(
                    boot.mean(y - conf, pr & (np.asarray(t.label) == lab))
                ),
            }
            for lab in ("0", "1", "2", "3", "4")
            if (pr & (np.asarray(t.label) == lab)).any()
        },
    }


def split_verdict(
    v: Mapping[str, Any], v0: Mapping[str, Any], confirmatory: bool, measurable: bool
) -> dict[str, Any]:
    """PREREG gate on one split."""
    worse = v["dlogloss"][1] > 0
    out: dict[str, Any] = {"measurable": measurable, "dlogloss_ci_above_0": worse}
    if not confirmatory:
        out["ok"] = not worse
        return out
    c1 = v["dlogloss"][2] < 0
    rc = v["printed_realised_minus_conf"][0]
    ent = v["enter_realised_minus_conf"][0]
    c2 = (not math.isnan(rc) and rc >= -0.01) and (
        v["enter"] == 0 or (not math.isnan(ent) and ent >= -0.03)
    )
    rc0 = v0["printed_realised_minus_conf"][0]
    c3 = not math.isnan(rc) and abs(rc) <= max(
        abs(rc0) if not math.isnan(rc0) else 0.0, 0.01
    )
    out.update(
        {
            "c1_dlogloss_ci_below_0": c1,
            "c2_printed_and_entering": c2,
            "c3_printed_calibration_not_worse": c3,
            "ok": c1 and c2 and c3,
        }
    )
    return out


def final_verdict(per_split: Mapping[str, Mapping[str, Any]]) -> str:
    s1 = per_split["S1"]
    if not s1["measurable"]:
        return "NOT_MEASURABLE"
    if all(per_split[s]["ok"] for s in per_split):
        return "PASSED"
    return "NOT_PASSED"


def evaluate(
    rows: Sequence[Mapping[str, Any]],
    log: Callable[[str], None],
    splits: Mapping[str, tuple[str, str, str, bool]] = SPLITS,
) -> dict[str, Any]:
    out: dict[str, Any] = {"k": K, "splits": {}, "verdict": {}}
    per_variant: dict[str, dict[str, Any]] = defaultdict(dict)
    for name, (fit_before, lo, hi, confirmatory) in splits.items():
        log(f"{name}: fit < {fit_before}, test {lo}..{hi}")
        train = split_rows(rows, None, fit_before)
        doc: dict[str, Any] = le.fit([dict(r) for r in train])
        doc["price_gap_shrink_k"] = K
        test = [r for r in split_rows(rows, lo, hi) if r.get("base") is not None
                and str(r["sport"]) in SPORTS]
        t = build_table(test, doc, SPORTS)
        log(f"{name}: train {len(train)}, test lines with a curve {len(t)}")
        conf0 = variant_confidence(t, INSTALLED_GAP, frozenset())
        sport = np.asarray(t.sport)
        rng = random.Random(5)
        sample = rng.sample(range(len(t)), min(3000, len(t)))
        checks: dict[str, float] = {}
        for gname, gs in (("V0", INSTALLED_GAP),) + tuple(
            (f"+{s}", INSTALLED_GAP | {s}) for s in SPORTS
        ):
            pairs = reference_reads(t, doc, gs, sample, test)
            checks[gname] = max(
                (abs(a - b) for a, b in pairs if not math.isnan(a)), default=0.0
            )
        sp: dict[str, Any] = {
            "fit_before": fit_before,
            "test": [lo, hi],
            "confirmatory": confirmatory,
            "train_rows": len(train),
            "max_abs_diff_vs_LineEvidence_read": checks,
            "sports": {},
        }
        for s in SPORTS:
            mask = sport == s
            boot = mog.Boot(t.game[mask])
            # Boot indexes only the sport's rows: metrics on the sub-table
            sub = _subset(t, mask)
            c0 = conf0[mask]
            ones = np.ones(int(mask.sum()), dtype=np.bool_)
            v0m = sport_metrics(sub, c0, c0, ones, boot)
            measurable = v0m["lines"] >= MIN_LINES and v0m["printed"] >= MIN_PRINTABLE
            block: dict[str, Any] = {"measurable": measurable, "V0": v0m}
            for vname, (vs, gap, scope) in VARIANTS.items():
                if vs != s:
                    continue
                c = variant_confidence(
                    t,
                    INSTALLED_GAP | ({s} if gap else set()),
                    frozenset({s}) if scope else frozenset(),
                )[mask]
                vm = sport_metrics(sub, c, c0, ones, boot)
                block[vname] = vm
                per_variant[vname][name] = split_verdict(
                    vm, v0m, confirmatory, measurable
                )
                log(
                    f"{name} {vname}: dlogloss {vm['dlogloss']} printed "
                    f"{vm['printed']} rc {vm['printed_realised_minus_conf']}"
                )
            sp["sports"][s] = block
        out["splits"][name] = sp
    for vname, per_split in per_variant.items():
        out["verdict"][vname] = {
            "status": final_verdict(per_split),
            "splits": per_split,
        }
    return out


def _subset(t: Table, mask: BArr) -> Table:
    idx = np.flatnonzero(mask)
    return Table(
        sport=[t.sport[i] for i in idx],
        key=[t.key[i] for i in idx],
        family=[t.family[i] for i in idx],
        game=t.game[mask],
        date=[t.date[i] for i in idx],
        y=t.y[mask],
        p=t.p[mask],
        base=t.base[mask],
        odds=t.odds[mask],
        floor=t.floor[mask],
        gap_on=t.gap_on[mask],
        label=[t.label[i] for i in idx],
        cell_n=t.cell_n[mask],
        cell_sum=t.cell_sum[mask],
        pool_gap=t.pool_gap[mask],
        fam_n=t.fam_n[mask],
        fam_gap=t.fam_gap[mask],
        key_offset=t.key_offset[mask],
        cap_n=t.cap_n[mask],
        cap_k=t.cap_k[mask],
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--rows", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    def log(msg: str) -> None:
        print(f"{datetime.now(UTC):%H:%M:%S} {msg}", file=sys.stderr, flush=True)

    with Path(args.rows).open("rb") as fh:
        doc = pickle.load(fh)  # noqa: S301 - our own capture file
    result = evaluate(doc["components"]["sports"], log)
    result["rows_file"] = args.rows
    Path(args.out).write_text(
        json.dumps(result, indent=1, default=float) + "\n", encoding="utf-8"
    )
    log(f"written {args.out}")
    for vname, v in result["verdict"].items():
        log(f"{vname}: {v['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
