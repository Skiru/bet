import sqlite3, pickle, time, sys
t=time.time()
con=sqlite3.connect("file:data/sofa.db?mode=ro",uri=True)
cols="run_date,sofascore_event_id,competition_id,market,subject,line,direction,sample_size,sample_mean,sample_sd,p_central,p_bar,market_p,actual_value,outcome,offered_odds,verdict"
rows=con.execute(f"SELECT {cols} FROM sofa_settled_row WHERE sport='football' AND offered_odds IS NOT NULL AND run_date>='2026-09-01' AND run_date<'2027'").fetchall()
pickle.dump((cols.split(','),rows),open(sys.argv[1],'wb'))
print(len(rows), time.time()-t)
