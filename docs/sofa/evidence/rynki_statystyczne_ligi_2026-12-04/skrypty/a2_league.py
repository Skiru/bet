import sys, json; sys.path.insert(0,'.')
import pandas as pd, numpy as np
from common import *
names=json.load(open(SCR+"comp_names.json"))
df=load()
df=df[df.fam!="player"]
tot=df[df.kind.isin(["total","for"])].copy()
# fair / model p of OVER for each line
tot["p_over_fair"]=np.where(tot.direction=="OVER",tot.market_p,1-tot.market_p)
tot["p_over_model"]=np.where(tot.direction=="OVER",tot.p_central,1-tot.p_central)
lines=tot.groupby(["sofascore_event_id","market","subject","line"],as_index=False).agg(
    run_date=("run_date","first"),comp=("competition_id","first"),fam=("fam","first"),kind=("kind","first"),half=("half","first"),
    pf=("p_over_fair","mean"),pm=("p_over_model","mean"),actual=("actual_value","first"))
lines=lines.dropna(subset=["pf"])
lines["dist"]=(lines.pf-0.5).abs()
main=lines.sort_values("dist").groupby(["sofascore_event_id","market","subject"],as_index=False).first()
main["over"]=(main.actual>main.line).astype(float)
main["rb"]=main.over-main.pf
main["rm"]=main.over-main.pm
main["per"]=np.where(main.run_date<SPLIT,"dev","hold")
main.to_pickle("main_lines.pkl")
print("main-line obs:",len(main),"events",main.sofascore_event_id.nunique(),"markets",main.market.nunique(),"comps",main.comp.nunique())
print("overall mean rb (book):",round(main.rb.mean(),4)," rm (our model):",round(main.rm.mean(),4))
print("by family: mean rb / rm, |rb| calibration of the book at main line")
print(main.groupby("fam").agg(n=("rb","size"),rb=("rb","mean"),rm=("rm","mean"),over=("over","mean"),pf=("pf","mean")).round(4).to_string())

def persistence(col, nmin_dev=20, nmin_hold=10, perms=300, seed=1):
    c=main.groupby(["comp","market","per"])[col].agg(["mean","size"]).unstack("per")
    c=c.dropna()
    c=c[(c[("size","dev")]>=nmin_dev)&(c[("size","hold")]>=nmin_hold)]
    x=c[("mean","dev")].values; y=c[("mean","hold")].values
    w=1/(1/c[("size","dev")].values+1/c[("size","hold")].values)
    def wcorr(x,y,w):
        mx=np.average(x,weights=w); my=np.average(y,weights=w)
        return np.average((x-mx)*(y-my),weights=w)/np.sqrt(np.average((x-mx)**2,weights=w)*np.average((y-my)**2,weights=w))
    r=wcorr(x,y,w)
    slope=np.polyfit(x,y,1,w=np.sqrt(w))[0]
    # permutation null: shuffle comp labels within market among hold obs
    rng=np.random.default_rng(seed)
    h=main[main.per=="hold"][["comp","market",col]].copy()
    keys=set(c.index.droplevel(0)) if False else None
    idx=c.index
    nulls=[]
    for _ in range(perms):
        h["cp"]=h.groupby("market").comp.transform(lambda s: rng.permutation(s.values))
        hm=h.groupby(["cp","market"])[col].mean()
        yy=hm.reindex(idx).values
        ok=~np.isnan(yy)
        nulls.append(wcorr(x[ok],yy[ok],w[ok]))
    nulls=np.array(nulls)
    return dict(cells=len(c),corr=round(r,3),slope=round(slope,3),null_mean=round(nulls.mean(),3),null_95=round(np.percentile(nulls,95),3),p=round((nulls>=r).mean(),3))
print("\nPERSISTENCE of league x market error, dev(<11-11) -> hold(>=11-11), main line:")
print(" book  (actual - Superbet fair p):", persistence("rb"))
print(" model (actual - our p_central):  ", persistence("rm"))
for fam in ["corners","cards_points","shots","shots_on_target","fouls","offsides","saves"]:
    sub=main[main.fam==fam]
    c=sub.groupby(["comp","market","per"]).rb.agg(["mean","size"]).unstack("per").dropna()
    c=c[(c[("size","dev")]>=20)&(c[("size","hold")]>=10)]
    if len(c)<8: print(f"  {fam}: cells {len(c)}"); continue
    x=c[("mean","dev")].values; y=c[("mean","hold")].values
    print(f"  {fam}: cells {len(c)} corr(dev,hold) book={np.corrcoef(x,y)[0,1]:.3f}")
