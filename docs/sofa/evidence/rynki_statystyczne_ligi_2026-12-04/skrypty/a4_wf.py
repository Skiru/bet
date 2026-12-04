import sys, json; sys.path.insert(0,'.')
import pandas as pd, numpy as np
from common import *
names=json.load(open(SCR+"comp_names.json"))
main=pd.read_pickle("main_lines.pkl")
rows=load(); rows=rows[rows.kind.isin(["total","for"])&rows.market_p.notna()]
dates=sorted(main.run_date.unique())
# daily aggregates per cell
agg=main.groupby(["comp","market","run_date"]).agg(S=("rb","sum"),N=("rb","size"),A=("actual","sum"),A2=("actual",lambda v:(v**2).sum())).reset_index()
agg=agg.sort_values("run_date")
g=agg.groupby(["comp","market"])
for c in ["S","N","A","A2"]:
    agg[c+"p"]=g[c].cumsum()-agg[c]          # strictly before the day
asof=agg.set_index(["comp","market","run_date"])[["Sp","Np","Ap","A2p"]]
r=rows.join(asof,on=["competition_id","market","run_date"])
r=r[r.Np>0].copy()
r["bias"]=r.Sp/r.Np
r["lg_mean"]=r.Ap/r.Np
r["lg_sd"]=np.sqrt(np.maximum(r.A2p/r.Np-r.lg_mean**2,1e-6))
r["dir_sign"]=np.where(r.direction=="OVER",1,-1)
band=(r.offered_odds>=1.5)&(r.offered_odds<3.0)
first=dates[10]
r=r[band&(r.run_date>=first)]
print(f"walk-forward window {first}..{dates[-1]}, rows odds 1.5-3.0 with as-of cell: {len(r)}")
def show(name,d):
    s=summ(d); print(f"{name:62s} n={s['n']:6d} ev={s.get('ev',0):5d} hit={s.get('hit',0):.3f} fair={s.get('fair',0):.3f} ROI={s.get('roi',0):+6.1f}% [{s.get('lo',0):+.1f},{s.get('hi',0):+.1f}] after tax {s.get('roi_tax',0):+6.1f}%")
show("ALL rows (baseline)",r)
print("\n(1) book's past league error: bet the side the league has been beating the line")
for fams,lab in [(None,"all families"),(["fouls"],"fouls"),(["offsides"],"offsides"),(["throw_ins","goal_kicks","tackles"],"throw-ins/goal kicks/tackles"),(["fouls","offsides","throw_ins","goal_kicks","tackles"],"low-liquidity 5"),(["corners"],"corners"),(["cards_points"],"cards"),(["shots","shots_on_target"],"shots+SOT")]:
    d0=r if fams is None else r[r.fam.isin(fams)]
    for nmin,t in [(20,0.10),(20,0.15),(30,0.20)]:
        d=d0[(d0.Np>=nmin)&(d0.bias*d0.dir_sign>t)]
        if len(d)>=50: show(f"  {lab}: N>={nmin}, past error > {t:.2f} on our side",d)
print("\n(2) literal: league average (as-of) vs today's line")
for nmin,z in [(20,0.25),(20,0.5),(30,0.75)]:
    d=r[(r.Np>=nmin)&((r.lg_mean-r.line)/r.lg_sd*r.dir_sign>z)]
    show(f"  all: league mean beyond line by > {z} sd on our side",d)
    for fams in [["fouls"],["corners"],["cards_points"],["shots","shots_on_target"],["offsides"]]:
        dd=d[d.fam.isin(fams)]
        if len(dd)>=100: show(f"    {'+'.join(fams)}",dd)
print("\n(3) our own statistics on top: league signal AND p_central - 1/odds > 0.05")
d=r[(r.Np>=20)&(r.bias*r.dir_sign>0.10)&(r.p_central-1/r.offered_odds>0.05)]
show("  past league error > .10 & model gap > .05",d)
d=r[(r.p_central-1/r.offered_odds>0.05)]
show("  model gap > .05 only (reference)",d)
