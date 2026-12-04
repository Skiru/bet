import sys; sys.path.insert(0,'.')
import numpy as np, pandas as pd
from common import load, summ
m=pd.read_pickle("main_lines.pkl").dropna(subset=["pf","pm"])
lg=lambda p: np.log(np.clip(p,0.02,0.98)/(1-np.clip(p,0.02,0.98)))
def fit(d):
    X=np.column_stack([np.ones(len(d)),lg(d.pf.values),lg(d.pm.values)-lg(d.pf.values)]); y=d.over.values; w=np.zeros(3)
    for _ in range(25):
        p=1/(1+np.exp(-X@w)); s=np.linalg.solve((X*(p*(1-p))[:,None]).T@X+1e-6*np.eye(3),X.T@(y-p)); w+=s
        if np.abs(s).max()<1e-9: break
    return w
W={f:fit(d[d.per=="dev"]) for f,d in m.groupby("fam") if (d.per=="dev").sum()>=800}
print("dev-fitted (a, c, b) per family:",{f:np.round(w,2).tolist() for f,w in W.items()})
r=load(); r=r[r.kind.isin(["total","for"])&r.market_p.notna()&r.fam.isin(list(W))&(r.offered_odds>=1.5)&(r.offered_odds<3.0)&(r.run_date>="2026-09-28")].copy()
pf=np.where(r.direction=="OVER",r.market_p,1-r.market_p); pm=np.where(r.direction=="OVER",r.p_central,1-r.p_central)
A=np.array([W[f] for f in r.fam])
pov=1/(1+np.exp(-(A[:,0]+A[:,1]*lg(pf)+A[:,2]*(lg(pm)-lg(pf)))))
r["pb"]=np.where(r.direction=="OVER",pov,1-pov)
r["ev"]=r.pb*r.offered_odds; r["ev_tax"]=r.pb*0.88*r.offered_odds
def one(d,col): b=d.sort_values(col,ascending=False).groupby("sofascore_event_id").head(1); return b
def show(lab,b):
    if len(b)<15: print(f"{lab:46s} n={len(b)}"); return
    s=summ(b); g=(b.win-1/b.offered_odds)
    print(f"{lab:46s} n={s['n']:5d} pred={b.pb.mean():.3f} hit={s['hit']:.3f} 1/odds={(1/b.offered_odds).mean():.3f} ROI={s['roi']:+6.1f}% [{s['lo']:+.1f},{s['hi']:+.1f}] tax {s['roi_tax']:+6.1f}%")
for per in ["dev","hold"]:
    d=r[r.per==per]
    print(f"\n-- {per} ({'in-sample weights' if per=='dev' else 'OUT OF SAMPLE'}) --")
    for thr,col,lab in [(1.0,"ev","EV before tax > 1"),(1.03,"ev","EV before tax > 1.03"),(1.0,"ev_tax","EV AFTER tax > 1")]:
        b=one(d[d[col]>thr],col); show(f"{lab}, 1 leg/match",b)
    b=one(d[d.ev>1.0],"ev")
    for f,g in b.groupby("fam"): show(f"   {f}",g)
r.to_pickle("blend_rows.pkl")
