import numpy as np, pandas as pd
m=pd.read_pickle("main_lines.pkl").dropna(subset=["pf","pm"])
lg=lambda p: np.log(np.clip(p,0.02,0.98)/(1-np.clip(p,0.02,0.98)))
m["x0"]=lg(m.pf); m["x1"]=lg(m.pm)-lg(m.pf)
def fit(d):
    X=np.column_stack([np.ones(len(d)),d.x0.values,d.x1.values]); y=d.over.values; w=np.zeros(3)
    for _ in range(25):
        p=1/(1+np.exp(-X@w)); H=(X*(p*(1-p))[:,None]).T@X+1e-6*np.eye(3); s=np.linalg.solve(H,X.T@(y-p)); w+=s
        if np.abs(s).max()<1e-9: break
    return w[2]
def boot(d,B=200,seed=5):
    ev=d.sofascore_event_id.values; u,inv=np.unique(ev,return_inverse=True); rng=np.random.default_rng(seed); out=[]
    groups=[np.where(inv==k)[0] for k in range(len(u))]
    for _ in range(B):
        pick=rng.integers(0,len(u),len(u)); idx=np.concatenate([groups[k] for k in pick]); out.append(fit(d.iloc[idx]))
    return np.percentile(out,[2.5,97.5])
print("weight b of OUR p_central next to Superbet's fair price, main line: logit(P over) = a + c*logit(fair) + b*(logit(ours)-logit(fair))")
print("b = 0: our statistic adds nothing to the price; b > 0: it adds information (b=1 means take ours fully)\n")
rows=[]
for fam,d in m.groupby("fam"):
    if len(d)<1500: continue
    r={"family":fam,"n":len(d),"events":d.sofascore_event_id.nunique()}
    for per in ["dev","hold"]:
        dd=d[d.per==per]; b=fit(dd); lo,hi=boot(dd)
        r[per]=f"{b:+.2f} [{lo:+.2f},{hi:+.2f}]"
    rows.append(r)
print(pd.DataFrame(rows).to_string(index=False))
