import sys, json; sys.path.insert(0,'.')
import pandas as pd, numpy as np
from common import *

class LogisticRegression:
    def __init__(self,C=1.0,max_iter=50): self.lam=1.0/C; self.it=max_iter
    def fit(self,X,y):
        X=np.column_stack([np.ones(len(X)),np.asarray(X,float)]); y=np.asarray(y,float); w=np.zeros(X.shape[1])
        for _ in range(30):
            p=1/(1+np.exp(-X@w)); g=X.T@(y-p)-self.lam*np.r_[0,w[1:]]
            H=(X*(p*(1-p))[:,None]).T@X+self.lam*np.diag(np.r_[0,np.ones(len(w)-1)])
            step=np.linalg.solve(H,g); w+=step
            if np.abs(step).max()<1e-8: break
        self.coef_=np.array([w[1:]]); self.w=w; return self
    def predict_proba(self,X):
        X=np.column_stack([np.ones(len(X)),np.asarray(X,float)]); p=1/(1+np.exp(-X@self.w)); return np.column_stack([1-p,p])
main=pd.read_pickle("main_lines.pkl")
rows=load(); rows=rows[rows.kind.isin(["total","for"])&rows.market_p.notna()]
dates=sorted(main.run_date.unique())
def asof(keys,name):
    a=main.groupby(keys+["run_date"]).agg(S=("rb","sum"),N=("rb","size"),A=("actual","sum"),A2=("actual",lambda v:(v**2).sum())).reset_index().sort_values("run_date")
    g=a.groupby(keys)
    for c in ["S","N","A","A2"]: a[c+name]=g[c].cumsum()-a[c]
    return a.set_index(keys+["run_date"])[[c+name for c in ["S","N","A","A2"]]]
main["comp"]=main.comp
r=rows.join(asof(["comp","market"],"L"),on=["competition_id","market","run_date"])
r=r.join(asof(["subject","market"],"T"),on=["subject","market","run_date"])
for c in ["SL","NL","AL","A2L","ST","NT"]: r[c]=r[c].fillna(0)
sg=np.where(r.direction=="OVER",1,-1)
r["f_league"]=sg*r.SL/(r.NL+100)                 # shrunk past league error, our side
r["f_team"]=np.where(r.kind=="for",sg*r.ST/(r.NT+20),0)
lm=r.AL/np.maximum(r.NL,1); lsd=np.sqrt(np.maximum(r.A2L/np.maximum(r.NL,1)-lm**2,1e-6))
r["f_lgline"]=np.where(r.NL>=10,sg*(lm-r.line)/lsd,0).clip(-3,3)
r["f_model"]=(r.p_central-r.market_p).clip(-0.5,0.5)
fp=r.market_p.clip(0.02,0.98); r["off"]=np.log(fp/(1-fp))
r=r[(r.offered_odds>=1.5)&(r.offered_odds<3.0)&(r.run_date>=dates[10])]
F=["f_league","f_team","f_lgline","f_model"]
for f in ["corners","cards_points","fouls","shots","shots_on_target","offsides"]:
    r["fam_"+f]=(r.fam==f).astype(float)
X=F+[c for c in r.columns if c.startswith("fam_")]
tr=r[r.per=="dev"]; te=r[r.per=="hold"].copy()
# logistic on residual: fit with offset via adding off as a feature with free coef (close to 1 expected)
m=LogisticRegression(C=1.0,max_iter=500).fit(tr[X+["off"]],tr.win)
print("coefs:",dict(zip(X+["off"],np.round(m.coef_[0],3))))
te["p_hat"]=m.predict_proba(te[X+["off"]])[:,1]
ll=lambda y,p: -np.mean(y*np.log(p)+(1-y)*np.log(1-p))
print(f"holdout log-loss fair price {ll(te.win,te.market_p.clip(1e-4,1-1e-4)):.5f}  combo {ll(te.win,te.p_hat):.5f}  (lower=better)")
te["ev"]=te.p_hat*te.offered_odds
te=te.sort_values("ev",ascending=False)
print(f"holdout rows {len(te)}, events {te.sofascore_event_id.nunique()}")
for q in [0.01,0.02,0.05,0.10,0.20,1.0]:
    d=te.head(int(len(te)*q)); s=summ(d)
    print(f" top {q*100:4.0f}% n={s['n']:6d} ev={s['ev']:5d} pred={d.p_hat.mean():.3f} hit={s['hit']:.3f} fair={s['fair']:.3f} ROI={s['roi']:+6.1f}% [{s['lo']:+.1f},{s['hi']:+.1f}] after tax {s['roi_tax']:+6.1f}%  pred EV {d.ev.mean():.3f}")
d=te[te.ev*0.88>1]; 
if len(d): s=summ(d); print(f" model says EV after tax > 1: n={s['n']} ROI={s['roi']:+.1f}% [{s['lo']:+.1f},{s['hi']:+.1f}] after tax {s['roi_tax']:+.1f}%")
print(" top 5% by family:"); print(te.head(int(len(te)*0.05)).groupby("fam").apply(lambda d: pd.Series(dict(n=len(d),hit=d.win.mean(),fair=d.market_p.mean(),roi=d.pnl.mean()*100))).round(3).to_string())

print("\nLOW-LIQUIDITY RULE (fouls/offsides/goal_kicks/throw_ins/tackles), frozen dev coefs, p_hat - 1/odds > 0:")
LOW=["fouls","offsides","goal_kicks","throw_ins","tackles"]
allr=pd.concat([tr,te]); allr["p_hat"]=m.predict_proba(allr[X+["off"]])[:,1]
allr["edge"]=allr.p_hat-1/allr.offered_odds
for per in ["dev","hold"]:
    for thr in [0.0,0.02]:
        d=allr[(allr.per==per)&allr.fam.isin(LOW)&(allr.edge>thr)]
        if len(d)<20: print(per,thr,"n",len(d)); continue
        s=summ(d); b=d.sort_values("edge",ascending=False).groupby("sofascore_event_id").head(1); sb=summ(b)
        print(f" {per:4s} edge>{thr:.2f} all lines n={s['n']:5d} ev={s['ev']:4d} hit={s['hit']:.3f} fair={s['fair']:.3f} ROI={s['roi']:+6.1f}% [{s['lo']:+.1f},{s['hi']:+.1f}] tax {s['roi_tax']:+.1f}% | 1 leg/event n={sb['n']} hit={sb['hit']:.3f} fair={sb['fair']:.3f} ROI={sb['roi']:+.1f}% [{sb['lo']:+.1f},{sb['hi']:+.1f}] tax {sb['roi_tax']:+.1f}%")
d=allr[(allr.per=="hold")&allr.fam.isin(LOW)&(allr.edge>0)]
print(" hold by family:",d.groupby("fam").apply(lambda x: f"n={len(x)} ev={x.sofascore_event_id.nunique()} roi={x.pnl.mean()*100:+.1f}%").to_dict())
print(" hold by week:",d.assign(w=pd.to_datetime(d.run_date).dt.isocalendar().week).groupby("w").apply(lambda x: f"n={len(x)} roi={x.pnl.mean()*100:+.1f}%").to_dict())
import pickle; pickle.dump(dict(coef=m.w.tolist(),X=X+["off"]),open("combo_coefs.pkl","wb"))
