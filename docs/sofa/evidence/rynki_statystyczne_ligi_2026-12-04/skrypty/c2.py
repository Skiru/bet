import json, numpy as np, pandas as pd
import sys; sys.path.insert(0,'.')
from common import summ
lg=lambda p: np.log(np.clip(p,0.02,0.98)/(1-np.clip(p,0.02,0.98)))
TF=json.load(open("table_fams.json")); tmk={k.split("|")[0] for k in TF}; tkey=set(TF)
main=pd.read_pickle("main_all.pkl"); main=main[main.set=="stat"].copy()
main["table"]=main.market.isin(tmk)
main["reg"]=np.where(main.run_date<"2026-11-07","pre 11-07","post 11-07")
def fit(d):
    X=np.column_stack([np.ones(len(d)),lg(d.pf.values),lg(d.pm.values)-lg(d.pf.values)]); y=d.over.values; w=np.zeros(3)
    for _ in range(25):
        p=1/(1+np.exp(-X@w)); s=np.linalg.solve((X*(p*(1-p))[:,None]).T@X+1e-6*np.eye(3),X.T@(y-p)); w+=s
        if np.abs(s).max()<1e-9: break
    return w[2]
def boot(d,B=150,seed=3):
    u,inv=np.unique(d.sofascore_event_id.values,return_inverse=True); g=[np.where(inv==k)[0] for k in range(len(u))]; rng=np.random.default_rng(seed)
    return np.percentile([fit(d.iloc[np.concatenate([g[k] for k in rng.integers(0,len(u),len(u))])]) for _ in range(B)],[2.5,97.5])
print("weight b of p_central next to the fair price (main lines), by regime x season-table market")
for fams,lab in [(["fouls","goal_kicks","offsides","throw_ins","tackles"],"low-liquidity 5"),(["fouls"],"fouls"),(["cards_points","shots","shots_on_target","corners"],"cards/shots/SOT/corners")]:
    for t in [True,False]:
        for reg in ["pre 11-07","post 11-07"]:
            d=main[main.fam.isin(fams)&(main.table==t)&(main.reg==reg)]
            if len(d)<400: print(f"  {lab:24s} table={t!s:5s} {reg:10s} n={len(d)}"); continue
            lo,hi=boot(d); print(f"  {lab:24s} table={t!s:5s} {reg:10s} n={len(d):6d} b={fit(d):+.2f} [{lo:+.2f},{hi:+.2f}]")
P=pd.read_pickle("wf_picks.pkl")
P["tkey"]=(P.market+"|"+P.direction).isin(tkey)
P["reg"]=np.where(P.run_date<"2026-11-07","pre","post")
print("\nwalk-forward picks (weekly refit) by regime x pick on a season-table key:")
for reg in ["pre","post"]:
    for t in [True,False]:
        d=P[(P.reg==reg)&(P.tkey==t)]
        if len(d)<15: print(f"  {reg:4s} table-key={t!s:5s} n={len(d)}"); continue
        s=summ(d); print(f"  {reg:4s} table-key={t!s:5s} n={s['n']:4d} hit={s['hit']:.3f} 1/odds={(1/d.offered_odds).mean():.3f} ROI={s['roi']:+6.1f}% [{s['lo']:+.1f},{s['hi']:+.1f}]")
print("\nsample size of priced stat rows by month (median):",main.groupby(main.run_date.str[:7]).ss.median().to_dict())
