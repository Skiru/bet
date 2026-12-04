import sys; sys.path.insert(0,'.')
import pandas as pd, numpy as np
from common import *
df=load(stat_only=False)
df=df[df.fam.notna()]
df["side"]=np.where(df.kind.isin(["most","handicap"]),"side",df.direction)
# margin: complete OVER/UNDER pairs
pair=df[df.kind.isin(["total","for"])].groupby(["sofascore_event_id","market","subject","line"]).offered_odds.agg(lambda s:(1/s).sum() if len(s)==2 else np.nan).dropna()
mk=pair.reset_index(); mk["fam"]=mk.market.map(lambda m: parse(m)[0])
print("MARGIN (overround-1, median / mean) by family, OVER/UNDER lines:")
print(mk.groupby("fam").offered_odds.agg(lambda s: f"{(s.median()-1)*100:.1f}% / {(s.mean()-1)*100:.1f}%  n={len(s)}").to_string())
g=df[(df.offered_odds>=1.5)&(df.fam!="player")]
print("\nALL STAT (no player) odds>=1.5:", {k:round(v,3) if isinstance(v,float) else v for k,v in summ(g).items()})
for per in ["dev","hold"]:
    print(per, {k:round(v,3) if isinstance(v,float) else v for k,v in summ(g[g.per==per]).items()})
pl=df[(df.offered_odds>=1.5)&(df.fam=="player")]
print("PLAYER props odds>=1.5:", {k:round(v,3) if isinstance(v,float) else v for k,v in summ(pl).items()})
rows=[]
for key,d in g.groupby(["fam","kind","half","side"],observed=True):
    if len(d)<300: continue
    s=summ(d); sd=summ(d[d.per=="dev"],ci=False); sh=summ(d[d.per=="hold"])
    rows.append(dict(cell="/".join(key),n=s["n"],ev=s["ev"],hit=s["hit"],imp=s["imp"],fair=s["fair"],roi=s["roi"],lo=s["lo"],hi=s["hi"],roi_tax=s["roi_tax"],roi_dev=sd.get("roi"),roi_hold=sh.get("roi"),hold_lo=sh.get("lo"),hold_hi=sh.get("hi"),n_hold=sh.get("n")))
t=pd.DataFrame(rows).sort_values("roi",ascending=False)
pd.set_option("display.width",250)
print("\nCELLS fam/kind/half/side, odds>=1.5, n>=300, sorted by ROI (pre-tax %):")
print(t.round(3).to_string(index=False))
t.to_csv("a1_cells.csv",index=False)
# by band for top level
print("\nBY FAMILY x SIDE x BAND (ft+halves, plain totals/for):")
rows=[]
for key,d in g.groupby(["fam","side","band"],observed=True):
    if len(d)<300: continue
    s=summ(d,ci=False); sh=summ(d[d.per=="hold"],ci=False)
    rows.append(dict(cell="/".join(map(str,key)),n=s["n"],hit=s["hit"],imp=s["imp"],roi=s["roi"],roi_dev=summ(d[d.per=="dev"],ci=False).get("roi"),roi_hold=sh.get("roi")))
print(pd.DataFrame(rows).sort_values("roi",ascending=False).round(3).head(25).to_string(index=False))
