import sys, json; sys.path.insert(0,'.')
import numpy as np, pandas as pd
from common import summ
names=json.load(open("comp_names.json"))
r=pd.read_pickle("blend_rows.pkl")
def one(d,col="ev"): return d.sort_values(col,ascending=False).groupby("sofascore_event_id").head(1)
def show(lab,b):
    if len(b)<15: print(f"{lab:40s} n={len(b)}"); return
    s=summ(b); print(f"{lab:40s} n={s['n']:4d} hit={s['hit']:.3f} 1/odds={(1/b.offered_odds).mean():.3f} odds={b.offered_odds.mean():.2f} ROI={s['roi']:+6.1f}% [{s['lo']:+.1f},{s['hi']:+.1f}] tax {s['roi_tax']:+6.1f}%")
h=one(r[(r.per=="hold")&(r.ev>1)])
h["wk"]=pd.to_datetime(h.run_date).dt.isocalendar().week
for w,g in h.groupby("wk"): show(f"hold week {w}",g)
for k,g in h.groupby("direction"): show(f"hold {k}",g)
for k,g in h.groupby("kind"): show(f"hold kind {k}",g)
h["half"]=np.where(h.market.str.contains("_1h"),"1h",np.where(h.market.str.contains("_2h"),"2h","ft"))
for k,g in h.groupby("half"): show(f"hold half {k}",g)
cc=h.groupby("competition_id").size().sort_values(ascending=False)
print("hold leagues with picks:",len(cc),"top-5 share",round(cc.head(5).sum()/cc.sum(),3),[names.get(str(int(c))) for c in cc.head(5).index])
show("hold without top-5 leagues",h[~h.competition_id.isin(cc.head(5).index)])
show("hold excl. penalties (prob not a 'stat')",h[h.fam!="penalties"])
# reverse direction: weights fitted on HOLD, applied to DEV
m=pd.read_pickle("main_lines.pkl").dropna(subset=["pf","pm"])
lg=lambda p: np.log(np.clip(p,0.02,0.98)/(1-np.clip(p,0.02,0.98)))
def fit(d):
    X=np.column_stack([np.ones(len(d)),lg(d.pf.values),lg(d.pm.values)-lg(d.pf.values)]); y=d.over.values; w=np.zeros(3)
    for _ in range(25):
        p=1/(1+np.exp(-X@w)); s=np.linalg.solve((X*(p*(1-p))[:,None]).T@X+1e-6*np.eye(3),X.T@(y-p)); w+=s
        if np.abs(s).max()<1e-9: break
    return w
W={f:fit(d[d.per=="hold"]) for f,d in m.groupby("fam") if (d.per=="hold").sum()>=300}
d=r[(r.per=="dev")&r.fam.isin(list(W))].copy()
pf=np.where(d.direction=="OVER",d.market_p,1-d.market_p); pm=np.where(d.direction=="OVER",d.p_central,1-d.p_central)
A=np.array([W[f] for f in d.fam]); pov=1/(1+np.exp(-(A[:,0]+A[:,1]*lg(pf)+A[:,2]*(lg(pm)-lg(pf)))))
d["pb2"]=np.where(d.direction=="OVER",pov,1-pov); d["ev2"]=d.pb2*d.offered_odds
show("REVERSE: hold weights -> dev, EV>1",one(d[d.ev2>1],"ev2"))
# daily volume
print("hold picks per day:",round(len(h)/h.run_date.nunique(),1),"days",h.run_date.nunique())
