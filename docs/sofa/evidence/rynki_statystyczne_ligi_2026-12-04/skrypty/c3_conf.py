import json, glob, sys
sys.path.insert(0,'.')
import numpy as np, pandas as pd
from common import parse, summ
recs=[]
for f in sorted(glob.glob('/Users/mkoziol/projects/bet/runs/sofa/2026-1[12]-*/08_refusals.json')):
    day=f.split('/')[-2]
    if day<"2026-10-31" or day>"2026-12-03": continue
    d=json.load(open(f)); ev=d['events']
    for r in d['rows']:
        if r[9] is None: continue
        e=ev[r[0]]
        if e.get('sport')!='football': continue
        recs.append((day,e['sofascore_event_id'],r[1],r[4],r[5],r[6],r[7],r[9],r[10] or 'PRINTABLE?'))
    c=json.load(open(f.replace('08_refusals','08_confidence')))
    for l in c.get('legs') or []:
        if l.get('sport')!='football': continue
        recs.append((day,l['sofascore_event_id'],l['market'],l['subject'],l['line'],l['direction'],l['offered_odds'],l['confidence'],'LEG'))
C=pd.DataFrame(recs,columns=["run_date","sofascore_event_id","market","subject","line","direction","odds","confidence","reason"])
C["fam"]=C.market.map(lambda m: parse(m)[0]); C["kind"]=C.market.map(lambda m: parse(m)[1])
C=C[C.fam.notna()&(C.fam!="player")&C.kind.isin(["total","for"])]
C=C.drop_duplicates(["sofascore_event_id","market","subject","line","direction"],keep="last")
S=pd.read_pickle("fb.pd.pkl")[["sofascore_event_id","market","subject","line","direction","market_p","p_central","outcome","offered_odds"]]
m=C.merge(S,on=["sofascore_event_id","market","subject","line","direction"],how="inner")
m=m[m.outcome.isin(["WIN","LOSS"])&m.market_p.notna()].copy()
m["win"]=(m.outcome=="WIN").astype(float)
lg=lambda p: np.log(np.clip(p,0.02,0.98)/(1-np.clip(p,0.02,0.98)))
def fitb(d,x):
    X=np.column_stack([np.ones(len(d)),lg(d.market_p.values),lg(d[x].values)-lg(d.market_p.values)]); y=d.win.values; w=np.zeros(3)
    for _ in range(25):
        p=1/(1+np.exp(-X@w)); s=np.linalg.solve((X*(p*(1-p))[:,None]).T@X+1e-6*np.eye(3),X.T@(y-p)); w+=s
        if np.abs(s).max()<1e-9: break
    return w[2]
def boot(d,x,B=150,seed=2):
    u,inv=np.unique(d.sofascore_event_id.values,return_inverse=True); g=[np.where(inv==k)[0] for k in range(len(u))]; rng=np.random.default_rng(seed)
    return np.percentile([fitb(d.iloc[np.concatenate([g[k] for k in rng.integers(0,len(u),len(u))])],x) for _ in range(B)],[2.5,97.5])
print(f"rows with a confidence, football stat families, run dates 10-31..12-03: {len(m)} rows, {m.sofascore_event_id.nunique()} matches (row's own side, all lines)")
print("b' = weight of the COUPON's confidence next to the fair price (row's side); b'~1: confidence already mixes stats and price right; <1: still trusts stats too much; >1: line evidence lowered too much")
rows=[]
for fam,d in m.groupby("fam"):
    if len(d)<1500: continue
    lo,hi=boot(d,"confidence"); lo2,hi2=boot(d,"p_central")
    hi70=d[d.confidence>=0.70]
    rows.append(dict(family=fam,n=len(d),conf=round(d.confidence.mean(),3),hit=round(d.win.mean(),3),fair=round(d.market_p.mean(),3),
        b_conf=f"{fitb(d,'confidence'):+.2f} [{lo:+.2f},{hi:+.2f}]",b_pcentral=f"{fitb(d,'p_central'):+.2f} [{lo2:+.2f},{hi2:+.2f}]",
        n70=len(hi70),hit_minus_conf_70=round((hi70.win.mean()-hi70.confidence.mean())*100,1) if len(hi70) else None))
pd.set_option("display.width",250); print(pd.DataFrame(rows).to_string(index=False))

print("\ninformation beyond the price: log-loss gain per 1000 rows (price-only fit minus price+x fit; bigger = more information)")
def ll_fit(d,x):
    cols=[np.ones(len(d)),lg(d.market_p.values)]+([lg(d[x].values)-lg(d.market_p.values)] if x else [])
    X=np.column_stack(cols); y=d.win.values; w=np.zeros(X.shape[1])
    for _ in range(25):
        p=1/(1+np.exp(-X@w)); s=np.linalg.solve((X*(p*(1-p))[:,None]).T@X+1e-6*np.eye(X.shape[1]),X.T@(y-p)); w+=s
        if np.abs(s).max()<1e-9: break
    p=1/(1+np.exp(-X@w)); return -np.mean(y*np.log(p)+(1-y)*np.log(1-p))
for fam,d in m.groupby("fam"):
    if len(d)<1500: continue
    base=ll_fit(d,None)
    print(f"  {fam:16s} confidence {1000*(base-ll_fit(d,'confidence')):6.2f}   p_central {1000*(base-ll_fit(d,'p_central')):6.2f}")
