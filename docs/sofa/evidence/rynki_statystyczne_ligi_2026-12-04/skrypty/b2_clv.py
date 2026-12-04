import json, glob
import numpy as np, pandas as pd
LOWM=("offsides","goal_kicks","fouls","throw_ins","tackles")
recs=[]
for f in sorted(glob.glob('/Users/mkoziol/projects/bet/runs/sofa/2026-*/closing.jsonl')):
    for l in open(f):
        d=json.loads(l)
        if d.get("variant")!="official": continue
        k=d["leg_key"].split("|")
        if len(k)!=5 or not any(m in k[1] for m in LOWM) or k[1].startswith("player_"): continue
        if not d.get("odds_taken") or not d.get("odds_close"): continue
        recs.append(dict(sofascore_event_id=int(k[0]),market=k[1],subj=k[2].lower(),line=float(k[3]),direction=k[4],
                         taken=float(d["odds_taken"]),close=float(d["odds_close"]),pclose=d.get("partner_close"),mb=d.get("minutes_before")))
c=pd.DataFrame(recs)
# keep the latest snapshot per leg (closest to start)
c=c.sort_values("mb").groupby(["sofascore_event_id","market","subj","line","direction"],as_index=False).first()
print("closing rows (low-liquidity, official):",len(c),"events",c.sofascore_event_id.nunique(), "minutes_before median",c.mb.median())
low=pd.read_pickle("low_rows.pkl"); low["subj"]=low.subject.fillna("").str.lower()
m=low.merge(c,on=["sofascore_event_id","market","subj","line","direction"],how="inner")
print("priced low-liq rows with a close:",len(m),"events",m.sofascore_event_id.nunique(),"odds_taken==offered:",round((abs(m.taken-m.offered_odds)<1e-6).mean(),3))
# fair close via partner (other side) when present
def fair(o,po):
    return np.where(pd.notna(po),(1/o)/((1/o)+(1/po.astype(float))),np.nan)
m["pc"]=m.pclose.astype(float)
m["fair_close"]=fair(m.close,m.pc)
m["clv_raw"]=m.taken/m.close-1                    # >0: price shortened after we took it
m["clv_fair"]=m.fair_close*m.taken-1               # EV at taken price vs de-vigged close
def show(lab,d):
    if len(d)<10: print(f"{lab:40s} n={len(d)}"); return
    ev=d.groupby("sofascore_event_id")[["clv_raw","clv_fair"]].mean()
    rng=np.random.default_rng(3); i=rng.integers(0,len(ev),(1000,len(ev)))
    lo,hi=np.percentile(ev.clv_fair.dropna().values[i[:, :ev.clv_fair.notna().sum()]].mean(1),[2.5,97.5])*100 if ev.clv_fair.notna().sum()>5 else (np.nan,np.nan)
    print(f"{lab:40s} n={len(d):5d} ev={len(ev):4d} price moved our way {np.mean(d.close<d.taken)*100:4.1f}% / against {np.mean(d.close>d.taken)*100:4.1f}%  CLV raw {d.clv_raw.mean()*100:+5.2f}%  EV vs fair close {d.clv_fair.mean()*100:+5.2f}% [{lo:+.1f},{hi:+.1f}]")
show("all low-liq rows with close (control)",m)
show("rule edge>0 (any row)",m[m.edge>0])
show("rule edge<=0",m[m.edge<=0])
picks=m.sort_values("edge",ascending=False).groupby("sofascore_event_id").head(1); picks=picks[picks.edge>0]
show("rule picks, 1 leg/match",picks)
for per in ["dev","hold"]: show(f"  picks {per}",picks[picks.per==per])
show("model gap only > 0.05 (p_central - 1/odds)",m[m.p_central-1/m.offered_odds>0.05])
