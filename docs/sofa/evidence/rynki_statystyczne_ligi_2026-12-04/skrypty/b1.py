import sys, json, glob, importlib.util
import numpy as np, pandas as pd
spec=importlib.util.spec_from_file_location("fl","/Users/mkoziol/projects/bet/docs/sofa/evidence/rynki_statystyczne_ligi_2026-12-04/forward_lowliq.py")
fl=importlib.util.module_from_spec(spec); spec.loader.exec_module(fl)
names=json.load(open("comp_names.json"))
r=fl.features(fl.load("/Users/mkoziol/projects/bet/data/sofa.db"))
r["per"]=np.where(r.run_date<"2026-11-11","dev","hold")
r=r[(r.run_date>="2026-09-28")&(r.offered_odds>=1.5)&(r.offered_odds<3.0)].copy()
C=fl.COEF
def zfrom(drop):
    z=C["intercept"]+sum(C[k]*r[k] for k in ["f_league","f_team","f_lgline","f_model","off"] if k not in drop)
    for f in ["corners","cards_points","fouls","shots","shots_on_target","offsides"]:
        z=z+C["fam_"+f]*(r.fam==f).astype(float)
    return 1/(1+np.exp(-z))
r["e_full"]=r.edge
r["e_model_only"]=zfrom({"f_league","f_team","f_lgline"})-1/r.offered_odds
r["e_league_only"]=zfrom({"f_model","f_team","f_lgline"})-1/r.offered_odds
r["pnl"]=np.where(r.win==1,r.offered_odds-1,-1.0)
def pick(d,col):
    b=d.sort_values(col,ascending=False).groupby("sofascore_event_id").head(1)
    return b[b[col]>0]
def line(lab,b):
    if len(b)<10: return f"{lab:34s} n={len(b)}"
    g=b.win-1/b.offered_odds; rng=np.random.default_rng(7); i=rng.integers(0,len(b),(1000,len(b)))
    lo,hi=np.percentile(g.values[i].mean(1),[2.5,97.5])*100
    tax=np.where(b.win==1,0.88*b.offered_odds-1,-1).mean()*100
    return f"{lab:34s} n={len(b):4d} hit={b.win.mean():.3f} 1/odds={(1/b.offered_odds).mean():.3f} hit-1/odds={g.mean()*100:+5.1f}pp [{lo:+.1f},{hi:+.1f}] ROI={b.pnl.mean()*100:+6.1f}% tax {tax:+6.1f}%"
LOW=list(fl.LOW)
low=r[r.fam.isin(LOW)]
print("== 1. what drives the lead (LOW families, 1 leg/match) ==")
for col in ["e_full","e_model_only","e_league_only"]:
    for per in ["dev","hold"]:
        print(line(f"{col} {per}",pick(low[low.per==per],col)))
print("\n== 2. stability of the frozen rule by family / side / kind / half / band (dev | hold) ==")
P={per:pick(low[low.per==per],"e_full") for per in ["dev","hold"]}
for by in ["fam","direction","kind"]:
    for k in sorted(set(P["dev"][by])|set(P["hold"][by])):
        print(line(f"{by}={k} dev",P["dev"][P["dev"][by]==k]),"\n"+line(f"{by}={k} hold",P["hold"][P["hold"][by]==k]))
allp=pd.concat(P.values())
allp["half"]=np.where(allp.market.str.contains("_1h"),"1h",np.where(allp.market.str.contains("_2h"),"2h","ft"))
for k in ["ft","1h","2h"]: print(line(f"half={k} dev+hold",allp[allp.half==k]))
allp["band"]=pd.cut(allp.offered_odds,[1.5,1.8,2.2,3.0],right=False)
for k,d in allp.groupby("band",observed=True): print(line(f"odds {k} dev+hold",d))
print("\n== 3. concentration: top leagues by number of picks (dev+hold) ==")
cc=allp.groupby("competition_id").agg(n=("win","size"),hit=("win","mean"),roi=("pnl","mean")).sort_values("n",ascending=False)
cc["name"]=[names.get(str(int(c)),str(c)) for c in cc.index]
print(cc.head(12).round(3).to_string())
top=cc.head(5).index
print(line("without top-5 leagues dev+hold",allp[~allp.competition_id.isin(top)]))
print("leagues with picks:",len(cc),"share of top-5:",round(cc.head(5).n.sum()/cc.n.sum(),3))
print("\n== 4. the same model in OTHER families (corners/cards/shots/SOT/saves), 1 leg/match ==")
hi=r[~r.fam.isin(LOW)&r.fam.isin(["corners","cards_points","shots","shots_on_target","saves"])]
for per in ["dev","hold"]: print(line(f"liquid families {per}",pick(hi[hi.per==per],"e_full")))
allp.to_pickle("lead_picks.pkl"); r[r.fam.isin(LOW)].to_pickle("low_rows.pkl")
