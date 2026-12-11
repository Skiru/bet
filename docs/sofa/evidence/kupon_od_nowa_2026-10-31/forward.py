"""Forward adapter of the frozen /kupon harness (written 2026-12-11).

Judges T-KUPON-LEAGUE-RATE-UNDER (rule L1) and T-KUPON-PRICE-RISE-DROP (rule
P1_drop_lengthened) of config/sofa_test_registry.json on the forward window,
never pooled with 10-13..10-30. The frozen files (load_legs.py, bt_lib.py,
frozen_rules.json) are not edited: this module imports them and, for the length
of one call only, points their module globals elsewhere -

  load_legs.DAYS / .DB / .HERE   the forward days, data/sofa.db (opened by the
                                 frozen code itself with sqlite URI mode=ro:
                                 point queries on the unique key of
                                 sofa_settled_row, nothing loaded whole) and
                                 the output folder of legs.pkl (outside the repo)
  bt_lib.SPLITS['fwd'] / .HERE   one more split holding the forward days, read
                                 from the same output folder (no signals.pkl:
                                 L1 / P1 read only legs.pkl columns)

so the leg table, the grading, the band-matched excess and the match bootstrap
(bt_lib.B = 1000, seed 0) are the frozen ones. The rule masks are copied from
select/holdout.py (the one hold-out run). The adapter adds only: the window, the
first-N cut in kickoff order (ties: day, key) that the stop criteria name, the
reference pool of that cut (every leg with kickoff <= the N-th leg's kickoff),
and the verdict.

    PYTHONPATH=src:. .venv/bin/python \\
        docs/sofa/evidence/kupon_od_nowa_2026-10-31/forward.py \\
        --from 2026-11-01 --to 2026-12-10 --rule L1 --out <dir outside the repo>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
_BYTECODE = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # no new __pycache__ in the frozen folder
import bt_lib  # noqa: E402  (frozen)
import load_legs  # noqa: E402  (frozen)

sys.dont_write_bytecode = _BYTECODE

REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
FROZEN_SHA256 = 'a3b8ae035cc7bde9221a18170a8a82a53ba921093372640a6917d830d2b3f1a0'
DEFAULT_DB = os.path.join(REPO, 'data', 'sofa.db')
DEFAULT_OUT = os.path.join(tempfile.gettempdir(), 'kupon_forward')
SPLIT = 'fwd'
TAX = bt_lib.TAX
RULES = {  # CLI name -> (frozen rule id, registry test, required n, passes when)
    'L1': ('L1_league_rate', 'T-KUPON-LEAGUE-RATE-UNDER', 600, 'excess_lo > 0'),
    'P1_drop_lengthened': ('P1_drop_lengthened', 'T-KUPON-PRICE-RISE-DROP', 1000,
                           'excess_hi < 0'),
}
RULES['L1_league_rate'] = RULES['L1']
RULES['P1'] = RULES['P1_drop_lengthened']


def day_range(start: str, end: str) -> list[str]:
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    if b < a:
        raise ValueError(f'window ends {b} before it starts {a}')
    return [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]


def usable_days(days: list[str], root: str = load_legs.ROOT
                ) -> tuple[list[str], list[str]]:
    """Days the frozen loader can read (13_results.json and printed/ present)."""
    ok, skipped = [], []
    for d in days:
        if (os.path.isfile(f'{root}/{d}/13_results.json')
                and os.path.isdir(f'{root}/{d}/printed')):
            ok.append(d)
        else:
            skipped.append(d)
    return ok, skipped


def verify_frozen() -> str:
    got = hashlib.sha256(open(f'{HERE}/frozen_rules.json', 'rb').read()).hexdigest()
    if got != FROZEN_SHA256:
        raise RuntimeError(f'frozen_rules.json sha256 {got} != {FROZEN_SHA256}')
    return got


def check_out(out: str) -> str:
    out = os.path.realpath(out)
    if out == os.path.realpath(REPO) or out.startswith(os.path.realpath(REPO) + os.sep):
        raise ValueError(f'--out {out} is inside the repo; write outside it')
    os.makedirs(out, exist_ok=True)
    return out


@contextmanager
def _patched(mod: Any, **values: Any) -> Iterator[None]:
    old = {k: getattr(mod, k) for k in values}
    try:
        for k, v in values.items():
            setattr(mod, k, v)
        yield
    finally:
        for k, v in old.items():
            setattr(mod, k, v)


def build_legs(days: list[str], db: str, out: str) -> str:
    """legs.pkl of the forward days by the frozen load_legs.main()."""
    if not os.path.isfile(db):
        raise FileNotFoundError(db)
    with _patched(load_legs, DAYS=list(days), DB=db, HERE=out):
        load_legs.main()
    with open(f'{out}/manifest.json', 'w') as fh:
        json.dump({'days': list(days), 'db': db, 'frozen_sha256': FROZEN_SHA256}, fh)
    return f'{out}/legs.pkl'


def legs_current(days: list[str], db: str, out: str) -> bool:
    try:
        m = json.load(open(f'{out}/manifest.json'))
    except (OSError, ValueError):
        return False
    return bool(m.get('days') == list(days) and m.get('db') == db
                and os.path.isfile(f'{out}/legs.pkl'))


def load_forward(days: list[str], out: str) -> pd.DataFrame:
    """bt_lib.load() on a 'fwd' split of `days`, reading out/legs.pkl."""
    splits = dict(bt_lib.SPLITS)
    splits[SPLIT] = list(days)
    bt_lib._CACHE.pop(f'{SPLIT}|5', None)
    with _patched(bt_lib, SPLITS=splits, HERE=out):
        d = bt_lib.load(SPLIT)
    bt_lib._CACHE.pop(f'{SPLIT}|5', None)
    return d


def rule_mask(d: pd.DataFrame, rule: str) -> pd.Series:
    """The masks of select/holdout.py, verbatim."""
    rid = RULES[rule][0]
    if rid == 'L1_league_rate':
        return d.forecast_source == 'league_rate'
    if rid == 'P1_drop_lengthened':
        return d.move_close > 0.02
    raise KeyError(rule)


def first_n(d: pd.DataFrame, mask: pd.Series, n: int
            ) -> tuple[pd.DataFrame, pd.Series] | None:
    """The first `n` graded (non-refund) legs of `mask` in kickoff order (ties:
    day, key) and the window they close: every leg of `d` with kickoff <= the
    n-th leg's kickoff. None when fewer than `n` exist."""
    graded = d[mask & ~d.refund].sort_values(['kickoff', 'day', 'key'],
                                             kind='mergesort')
    if len(graded) < n:
        return None
    chosen = graded.index[:n]
    cutoff = graded.kickoff.iloc[n - 1]
    win = d[d.kickoff <= cutoff]
    cell = pd.Series(win.index.isin(chosen), index=win.index)
    return win, cell


def summarise(cell: dict[str, Any], d: pd.DataFrame, mask: pd.Series) -> dict[str, Any]:
    if cell.get('n', 0) == 0:
        return cell
    out = dict(cell)
    out['roi_after_tax'] = round((TAX * (1 + cell['roi_pre'] / 100) - 1) * 100, 2)
    sel = d[mask]
    out['refunds'] = int(sel.refund.sum())
    out['first_day'] = str(sel.day.min())
    out['last_day'] = str(sel.day.max())
    ko = pd.to_datetime(sel.kickoff, unit='s', utc=True)
    out['first_kickoff_utc'] = ko.min().isoformat()
    out['last_kickoff_utc'] = ko.max().isoformat()
    return out


def verdict(rule: str, cell: dict[str, Any] | None) -> str:
    if not cell or cell.get('n', 0) == 0:
        return 'NOT_YET'
    if RULES[rule][0] == 'L1_league_rate':
        return 'PASSED' if cell['excess_lo'] > 0 else 'FAILED'
    return 'PASSED' if cell['excess_hi'] < 0 else 'FAILED'


def evaluate(d: pd.DataFrame, rule: str, n: int) -> dict[str, Any]:
    """Judged cut (first n in kickoff order) and the all-forward secondary."""
    mask = rule_mask(d, rule)
    res: dict[str, Any] = {'rule': RULES[rule][0], 'test': RULES[rule][1],
                           'first_legs': n, 'pass_when': RULES[rule][3]}
    cut = first_n(d, mask, n)
    if cut is None:
        res['judged'] = None
        res['verdict'] = 'NOT_YET'
        res['available'] = int((mask & ~d.refund).sum())
    else:
        win, cm = cut
        res['judged'] = summarise(bt_lib.leg_cell(win, cm), win, cm)
        res['judged']['window_legs'] = len(win)
        res['verdict'] = verdict(rule, res['judged'])
    res['all_forward'] = summarise(bt_lib.leg_cell(d, mask), d, mask)
    res['all_forward_verdict_if_judged'] = verdict(rule, res['all_forward'])
    return res


def _clean(o: Any) -> Any:
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    return o


def _line(name: str, x: dict[str, Any] | None) -> str:
    if not x or not x.get('n'):
        return f'{name}: no legs'
    return (f"{name}: n={x['n']} matches={x['matches']} hit={x['hit']:.4f} "
            f"inv={x['inv']:.4f} excess={x['excess_pp']:+.2f} "
            f"[{x['excess_lo']:+.2f}, {x['excess_hi']:+.2f}] p={x['p_excess']} "
            f"roi_pre={x['roi_pre']:+.2f} [{x['roi_lo']:+.2f}, {x['roi_hi']:+.2f}] "
            f"after_tax={x['roi_after_tax']:+.2f} "
            f"(single {x['single_after_tax']:+.2f}) "
            f"days {x['first_day']}..{x['last_day']}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--from', dest='start', default='2026-11-01')
    ap.add_argument('--to', dest='end', required=True)
    ap.add_argument('--rule', required=True, choices=sorted(RULES))
    ap.add_argument('--first-legs', type=int, default=None,
                    help='judged n (default: the registry required_n)')
    ap.add_argument('--out', default=DEFAULT_OUT)
    ap.add_argument('--db', default=DEFAULT_DB)
    ap.add_argument('--rebuild', action='store_true', help='rebuild legs.pkl')
    a = ap.parse_args(argv)
    sha = verify_frozen()
    out = check_out(a.out)
    days, skipped = usable_days(day_range(a.start, a.end))
    if not a.rebuild and legs_current(days, a.db, out):
        print(f'legs.pkl reused: {out}/legs.pkl', file=sys.stderr)
    else:
        build_legs(days, a.db, out)
    d = load_forward(days, out)
    n = a.first_legs or RULES[a.rule][2]
    res = evaluate(d, a.rule, n)
    res.update({'from': a.start, 'to': a.end, 'days_read': len(days),
                'days_skipped': skipped, 'frozen_sha256': sha, 'bootstrap': bt_lib.B,
                'forward_legs_loaded': len(d)})
    if RULES[a.rule][0] == 'P1_drop_lengthened':  # registry caveat: vb 1.Set/Mecz apart
        dx = d[d.family.fillna('') != 'set1_match']
        res['without_vb_set1_match'] = evaluate(dx, a.rule, n)
    res = _clean(res)
    tag = RULES[a.rule][0]
    with open(f'{out}/result_{tag}_{a.start}_{a.end}_n{n}.json', 'w') as fh:
        json.dump(res, fh, indent=1)
    print(f"{res['test']} {tag} {a.start}..{a.end} (days read {len(days)}, "
          f"skipped {skipped}) sha {sha[:12]}")
    print(_line(f'JUDGED first {n}', res['judged']) + f"  -> {res['verdict']}")
    print(_line('secondary all forward (not a verdict)', res['all_forward']))
    if 'without_vb_set1_match' in res:
        w = res['without_vb_set1_match']
        print(_line(f'  w/o set1_match JUDGED first {n}', w['judged'])
              + f"  -> {w['verdict']}")
        print(_line('  w/o set1_match all forward (not a verdict)', w['all_forward']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
