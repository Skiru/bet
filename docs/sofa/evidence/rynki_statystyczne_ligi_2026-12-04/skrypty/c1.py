import sys; sys.path.insert(0,'.')
import numpy as np, pandas as pd
from common import load, summ
lg=lambda p: np.log(np.clip(p,0.02,0.98)/(1-np.clip(p,0.02,0.98)))
GOALS=["goals_total","goals_for","goals_1h_total","goals_2h_total","goals_1h_for","goals_2h_for"]
full=load(stat_only=False)
full=full[full.market_p.notna()&full.p_central.notna()].copy()
full["set"]=np.where(full.market.isin(GOALS),"goals",np.where(full.fam.notna()&full.kind.isin(["total","for"])&(full.fam!="player"),"stat",None))
full=full[full.set.notna()].copy()
full.loc[full.set=="goals","fam"]=full.market      # goals: one family per market
full["pf"]=np.where(full.direction=="OVER",full.market_p,1-full.market_p)
full["pm"]=np.where(full.direction=="OVER",full.p_central,1-full.p_central)
lines=full.groupby(["sofascore_event_id","market","subject","line"],as_index=False).agg(run_date=("run_date","first"),fam=("fam","first"),set=("set","first"),pf=("pf","mean"),pm=("pm","mean"),actual=("actual_value","first"),ss=("sample_size","max"))
lines["dist"]=(lines.pf-0.5).abs()
main=lines.sort_values("dist").groupby(["sofascore_event_id","market","subject"],as_index=False).first()
main["over"]=(main.actual>main.line).astype(float)
main.to_pickle("main_all.pkl")
def fit(d):
    X=np.column_stack([np.ones(len(d)),lg(d.pf.values),lg(d.pm.values)-lg(d.pf.values)]); y=d.over.values; w=np.zeros(3)
    for _ in range(25):
        p=1/(1+np.exp(-X@w)); s=np.linalg.solve((X*(p*(1-p))[:,None]).T@X+1e-6*np.eye(3),X.T@(y-p)); w+=s
        if np.abs(s).max()<1e-9: break
    return w
bet=full[(full.offered_odds>=1.5)&(full.offered_odds<3.0)&full.outcome.isin(["WIN","LOSS"])].copy()
def apply(rows,W):
    rows=rows[rows.fam.isin(list(W))].copy()
    if not len(rows): return rows
    A=np.array([W[f] for f in rows.fam]); pf=rows.pf.values; pm=rows.pm.values   # both already P(OVER)
    pov=1/(1+np.exp(-(A[:,0]+A[:,1]*lg(pf)+A[:,2]*(lg(pm)-lg(pf)))))
    rows["p"]=np.where(rows.direction=="OVER",pov,1-pov); rows["ev"]=rows.p*rows.offered_odds
    b=rows.sort_values("ev",ascending=False).groupby("sofascore_event_id").head(1)
    return b[b.ev>1]
def show(lab,b):
    if len(b)<15: print(f"{lab:52s} n={len(b)}"); return
    s=summ(b); print(f"{lab:52s} n={s['n']:5d} hit={s['hit']:.3f} 1/odds={(1/b.offered_odds).mean():.3f} ROI={s['roi']:+6.1f}% [{s['lo']:+.1f},{s['hi']:+.1f}] tax {s['roi_tax']:+6.1f}%")
dates=pd.to_datetime(main.run_date)
wk=sorted(set((d - pd.Timedelta(days=d.weekday())).strftime("%Y-%m-%d") for d in pd.to_datetime(bet.run_date.unique())))
Ws={f:fit(d[d.run_date<"2026-11-11"]) for f,d in main[main.set=="stat"].groupby("fam") if (d.run_date<"2026-11-11").sum()>=800}
show("SANITY static dev->hold STAT (expect 434, +9.9%)",apply(bet[(bet.set=="stat")&(bet.run_date>="2026-11-11")],Ws))
print("== CHECK 1: weekly walk-forward (weights refit every Monday on all earlier weeks), STAT families ==")
out={}
for st in ["stat","goals"]:
    picks=[]
    for i,w0 in enumerate(wk):
        if w0<"2026-10-05": continue
        w1=(pd.Timestamp(w0)+pd.Timedelta(days=7)).strftime("%Y-%m-%d")
        tr=main[(main.set==st)&(main.run_date<w0)]
        W={f:fit(d) for f,d in tr.groupby("fam") if len(d)>=300}
        te=bet[(bet.set==st)&(bet.run_date>=w0)&(bet.run_date<w1)]
        p=apply(te,W); p["week"]=w0; picks.append(p)
    P=pd.concat(picks); out[st]=P
    if st=="stat":
        for w,g in P.groupby("week"): show(f"  week {w}",g)
    show(f"ALL WEEKS {st} (10-05..12-03)",P)
    show(f"  of which before 11-11 / {st}",P[P.run_date<"2026-11-11"]); show(f"  of which from 11-11 / {st}",P[P.run_date>="2026-11-11"])
print("\n== CHECK 2: placebo - the same method on GOALS markets ==")
for f,d in main[main.set=="goals"].groupby("fam"):
    dv=d[d.run_date<"2026-11-11"]; ho=d[d.run_date>="2026-11-11"]
    print(f"  b {f:16s} dev {fit(dv)[2]:+.2f} (n={len(dv)})  hold {fit(ho)[2]:+.2f} (n={len(ho)})")
Wg={f:fit(d[d.run_date<"2026-11-11"]) for f,d in main[main.set=="goals"].groupby("fam")}
show("  goals static: dev weights -> hold-out, EV>1",apply(bet[(bet.set=="goals")&(bet.run_date>="2026-11-11")],Wg))
print("\n== CHECK 4: AKO from real picks (walk-forward STAT picks), random disjoint pairs/triples within a day ==")
P=out["stat"].copy(); rng=np.random.default_rng(11)
e=P.pnl.mean()
for n in [2,3]:
    vals=[]; days=[]
    for d,g in P.groupby("run_date"):
        if len(g)<n: continue
        o=g.offered_odds.values; w=g.win.values; res=[]
        for _ in range(200):
            idx=rng.permutation(len(g))[:len(g)//n*n].reshape(-1,n)
            res.append(np.mean(np.prod(w[idx],1)*0.88*np.prod(o[idx],1)-1))
        vals.append(np.mean(res)); days.append(len(g)//n)
    vals=np.array(vals); wts=np.array(days)
    bs=[np.average(vals[i],weights=wts[i]) for i in [rng.integers(0,len(vals),len(vals)) for _ in range(1000)]]
    print(f"  AKO-{n}: realised after tax {np.average(vals,weights=wts)*100:+.1f}% [{np.percentile(bs,2.5)*100:+.1f},{np.percentile(bs,97.5)*100:+.1f}] over {len(vals)} days, {wts.sum()} slips/draw; formula 0.88*(1+e)^n-1 with single e={e*100:+.1f}%: {((0.88*(1+e)**n)-1)*100:+.1f}%")
# independence: over-dispersion of daily mean residual
P["res"]=P.win-P.p; P["res"]=P.res-P.res.mean()
g=P.groupby("run_date").res.agg(["sum","size"]); var_obs=(g["sum"]**2).sum(); var_ind=(P.p*(1-P.p)).sum()
print(f"  independence: sum of squared daily residual sums / expected under independence = {var_obs/var_ind:.2f} (1 = independent)")
g2=P.groupby(["run_date","competition_id"]).res.agg(["sum","size"]); print(f"  same league same day: ratio {(g2['sum']**2).sum()/var_ind:.2f}")
print("\n== CHECK 5: weight b of our statistic by sample size (main lines, dev | hold) ==")
st=main[main.set=="stat"].copy()
for fam in ["fouls","cards_points","shots","goal_kicks","corners","shots_on_target"]:
    d=st[st.fam==fam].copy()
    if len(d)<1500: continue
    d["t"]=pd.qcut(d.ss.rank(method="first"),3,labels=["small","mid","large"])
    s=[]
    for t,g in d.groupby("t",observed=True):
        s.append(f"{t} (ss {int(g.ss.min())}-{int(g.ss.max())}): dev {fit(g[g.run_date<'2026-11-11'])[2]:+.2f} hold {fit(g[g.run_date>='2026-11-11'])[2]:+.2f}")
    print(f"  {fam:15s} "+" | ".join(s))
out["stat"].to_pickle("wf_picks.pkl")
