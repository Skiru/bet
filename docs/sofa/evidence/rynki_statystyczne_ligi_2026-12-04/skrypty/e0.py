import json, glob, sqlite3, sys
sys.path.insert(0,'.')
import numpy as np, pandas as pd
from common import parse
R='/Users/mkoziol/projects/bet/runs/sofa/'
D0,D1,MID="2026-10-31","2026-12-03","2026-11-17"
days=[p.split('/')[-2] for p in sorted(glob.glob(R+'2026-1[12]-*/08_refusals.json'))]; days=[d for d in days if D0<=d<=D1]
# ---------- football + tennis: confidence rows -> sofa_settled_row
fr=[]
for d in days:
    x=json.load(open(R+d+'/08_refusals.json')); ev=x['events']
    for r in x['rows']:
        if r[9] is None: continue
        e=ev[r[0]]
        if e.get('sport') in ('football','tennis'): fr.append((d,e['sport'],e['sofascore_event_id'],r[1],r[4],r[5],r[6],r[9]))
    c=json.load(open(R+d+'/08_confidence.json'))
    for l in c.get('legs') or []:
        if l.get('sport') in ('football','tennis'): fr.append((d,l['sport'],l['sofascore_event_id'],l['market'],l['subject'],l['line'],l['direction'],l['confidence']))
F=pd.DataFrame(fr,columns=["run_date","sport","sofascore_event_id","market","subject","line","direction","confidence"]).drop_duplicates(["sofascore_event_id","market","subject","line","direction"],keep="last")
con=sqlite3.connect("file:/Users/mkoziol/projects/bet/data/sofa.db?mode=ro",uri=True)
S=pd.read_sql_query("SELECT sofascore_event_id,market,subject,line,direction,p_central AS raw,market_p AS fair,outcome FROM sofa_settled_row WHERE sport IN ('football','tennis') AND offered_odds IS NOT NULL AND run_date>=? AND run_date<=?",con,params=(D0,D1))
FT=F.merge(S,on=["sofascore_event_id","market","subject","line","direction"])
def fam_fb(m):
    f,k,h=parse(m)
    if f=="player": return "player_*"
    if f: return f"{f}" + ("" if k in ("total","for") else f"/{k}")
    return m
FT["family"]=np.where(FT.sport=="football",FT.market.map(fam_fb),FT.market)
FT=FT[["run_date","sport","family","sofascore_event_id","confidence","raw","fair","outcome"]]
print("football/tennis rows joined:",len(FT),FT.groupby("sport").size().to_dict(), file=sys.stderr)
# ---------- measured sports: settled.json (fair_p, outcome) <- 08_*_sports.json (p, confidence)
G={}
for sp,pat in [("hockey","shadow/hockey"),("basketball","shadow/basketball"),("volleyball","shadow/volleyball"),("cs2","cs2")]:
    for p in glob.glob(R+pat+'/2026-1[012]-*/settled.json'):
        evs=json.load(open(p))['events']
        for e in (evs.values() if isinstance(evs,dict) else evs):
            for g in e.get('graded') or []:
                k=(str(g['superbet_event_id']),str(g['family']),int(g.get('period') or g.get('map_nr') or 0),str(g.get('subject') or ''),None if g.get('line') is None else float(g['line']),str(g['side']))
                G[k]=(g.get('fair_p'),g['outcome'])
sr=[]
for d in days:
    x=json.load(open(R+d+'/08_refusals_sports.json')); ev=x['events']
    for r in x['rows']:
        if r[9] is None: continue
        e=ev[r[0]]
        sr.append((d,e['sport'],str(e['superbet_event_id']),e['sofascore_event_id'],r[1],r[2],int(r[3] or 0),str(r[4] or ''),None if r[5] is None else float(r[5]),str(r[6]),r[8],r[9]))
    c=json.load(open(R+d+'/08_confidence_sports.json'))
    for l in c.get('legs') or []:
        sr.append((d,l['sport'],str(l['superbet_event_id']),l['sofascore_event_id'],l['family'],l.get('market_id'),int(l.get('period') or 0),str(l.get('subject') or ''),None if l.get('line') is None else float(l['line']),str(l['side']),l.get('forecast_p'),l['confidence']))
SP=pd.DataFrame(sr,columns=["run_date","sport","sb","sofascore_event_id","family","market_id","period","subject","line","side","raw","confidence"]).drop_duplicates(["sb","family","period","subject","line","side"],keep="last")
hit=[G.get((a,b,c,d,e,f)) for a,b,c,d,e,f in zip(SP.sb,SP.family,SP.period,SP.subject,SP.line,SP.side)]
SP["fair"]=[h[0] if h else None for h in hit]; SP["outcome"]=[h[1] if h else None for h in hit]
print("sports rows by sport:",SP.groupby("sport").size().to_dict(),"joined:",SP[SP.outcome.notna()].groupby("sport").size().to_dict(),"settled keys",len(G),file=sys.stderr)
print("sports rows:",len(SP),"joined with an outcome:",SP.outcome.notna().sum(),SP[SP.outcome.notna()].groupby("sport").size().to_dict(),file=sys.stderr)
A=pd.concat([FT,SP[["run_date","sport","family","sofascore_event_id","confidence","raw","fair","outcome"]]])
A=A[A.outcome.isin(["WIN","LOSS"])&A.fair.notna()&A.raw.notna()&A.confidence.notna()].copy()
A["win"]=(A.outcome=="WIN").astype(float)
A.to_pickle("e0_rows.pkl")
lg=lambda p: np.log(np.clip(np.asarray(p,float),0.02,0.98)/(1-np.clip(np.asarray(p,float),0.02,0.98)))
def ll(d,x):
    cols=[np.ones(len(d)),lg(d.fair)]+([lg(d[x])-lg(d.fair)] if x else []); X=np.column_stack(cols); y=d.win.values; w=np.zeros(X.shape[1])
    for _ in range(30):
        p=1/(1+np.exp(-X@w)); s=np.linalg.solve((X*(p*(1-p))[:,None]).T@X+1e-6*np.eye(X.shape[1]),X.T@(y-p)); w+=s
        if np.abs(s).max()<1e-9: break
    p=np.clip(1/(1+np.exp(-X@w)),1e-9,1-1e-9); return -np.mean(y*np.log(p)+(1-y)*np.log(1-p))
out=[]
for (sp,fam),d in A.groupby(["sport","family"]):
    if len(d)<1000: continue
    r=dict(sport=sp,family=fam,n=len(d),ev=d.sofascore_event_id.nunique())
    for lab,dd in [("all",d),("h1",d[d.run_date<MID]),("h2",d[d.run_date>=MID])]:
        if len(dd)<300: r[lab+"_raw"]=r[lab+"_conf"]=np.nan; continue
        b=ll(dd,None); r[lab+"_raw"]=1000*(b-ll(dd,"raw")); r[lab+"_conf"]=1000*(b-ll(dd,"confidence"))
    r["noise"]=500/len(d)*2   # ~2x the expected gain of one useless parameter
    h=d[d.confidence>=0.70]; r["n70"]=len(h); r["hit_conf70"]=(h.win.mean()-h.confidence.mean())*100 if len(h)>=50 else np.nan
    out.append(r)
T=pd.DataFrame(out)
T["lost"]=T.all_raw-T.all_conf
T["real"]=(T.h1_raw>3*T.noise*2)&(T.h2_raw>3*T.noise*2)&(T.all_raw>T.all_conf)
T.to_csv("e0_table.csv",index=False)
pd.set_option("display.width",250); pd.set_option("display.max_rows",400)
print(T.sort_values("lost",ascending=False).round(2).to_string(index=False))
