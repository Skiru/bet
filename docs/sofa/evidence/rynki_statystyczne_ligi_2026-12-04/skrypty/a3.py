import sys, json; sys.path.insert(0,'.')
import pandas as pd, numpy as np
from common import *
names=json.load(open(SCR+"comp_names.json"))
main=pd.read_pickle("main_lines.pkl")
dates=sorted(main.run_date.unique()); di={d:i for i,d in enumerate(dates)}
main["half_id"]=main.run_date.map(lambda d: di[d]%2)   # interleaved days: A/B, different matches
rng=np.random.default_rng(3)

def tau(level, col="rb", nmin=15, B=500):
    """persistent sd of cell error = sqrt(cov(A,B)) over cells, interleaved days."""
    c=main.groupby(level+["half_id"])[col].agg(["mean","size"]).unstack("half_id").dropna()
    c=c[(c[("size",0)]>=nmin)&(c[("size",1)]>=nmin)]
    x=c[("mean",0)].values; y=c[("mean",1)].values
    cov=np.mean((x-x.mean())*(y-y.mean()))
    bs=[]
    for _ in range(B):
        i=rng.integers(0,len(x),len(x)); bs.append(np.mean((x[i]-x[i].mean())*(y[i]-y[i].mean())))
    lo,hi=np.percentile(bs,[2.5,97.5])
    f=lambda v: np.sign(v)*np.sqrt(abs(v))*100
    return dict(cells=len(c),corr=round(np.corrcoef(x,y)[0,1],3),tau_pp=round(f(cov),2),tau_ci=(round(f(lo),2),round(f(hi),2)),noise_sd_pp=round(np.std(x)*100,1))
print("PERSISTENT error sd (pp) - interleaved days A/B, main line. tau = sqrt(cov), CI from cell bootstrap")
print("league x market, book :",tau(["comp","market"]))
print("league x market, model:",tau(["comp","market"],"rm"))
fl=main[main.kind=="for"]
for lvl,nm in [(["comp","fam"],"league x family (pooled)")]:
    print(nm,"book:",tau(lvl),"model:",tau(lvl,"rm"))
# team level: 'for' markets, subject = team
mainT=main[main.kind=="for"].copy()
def tauT(col):
    c=mainT.groupby(["subject","market","half_id"])[col].agg(["mean","size"]).unstack("half_id").dropna()
    c=c[(c[("size",0)]>=4)&(c[("size",1)]>=4)]
    x=c[("mean",0)].values; y=c[("mean",1)].values
    cov=np.mean((x-x.mean())*(y-y.mean())); return dict(cells=len(c),corr=round(np.corrcoef(x,y)[0,1],3),tau_pp=round(np.sign(cov)*np.sqrt(abs(cov))*100,2))
print("team x market ('for'), book:",tauT("rb")," model:",tauT("rm"))
for fam in ["corners","cards_points","shots","shots_on_target","fouls","offsides","saves","throw_ins","goal_kicks"]:
    sub=main[main.fam==fam]
    c=sub.groupby(["comp","market","half_id"]).rb.agg(["mean","size"]).unstack("half_id").dropna()
    c=c[(c[("size",0)]>=15)&(c[("size",1)]>=15)]
    if len(c)<10: print(f"  {fam}: cells {len(c)}"); continue
    x=c[("mean",0)].values; y=c[("mean",1)].values; cov=np.mean((x-x.mean())*(y-y.mean()))
    print(f"  {fam:16s} cells {len(c):4d} corr {np.corrcoef(x,y)[0,1]:+.3f} tau {np.sign(cov)*np.sqrt(abs(cov))*100:+.2f} pp")
