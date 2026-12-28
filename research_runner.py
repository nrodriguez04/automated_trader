"""Scheduled deterministic research from collected paper bars; never changes live settings."""
import argparse,json,sqlite3
from pathlib import Path
from trader import Bar,config
from research import results,benchmark,STRATEGIES
from disclosures import atomic_json

def evaluate(bars,c):
    times=sorted({b.ts for b in bars})
    if len(times)<100:return {"status":"waiting for at least 100 distinct completed bar timestamps","timestamps":len(times)}
    boundary=times[int(len(times)*.7)]
    warm=[b for b in bars if b.ts<boundary];test=[b for b in bars if b.ts>=boundary]
    rows=[]
    for strategy in STRATEGIES:
        stress=[results(test,warm,c,strategy,c["cost_bps_each_side"]*factor) for factor in (1,2,4)]
        rows.append({"strategy":strategy,"stress_results":stress,"worst_return_pct":min(x["return_pct"] for x in stress)})
    return {"status":"exploratory only","holdout_start":boundary,"timestamps":len(times),"benchmark_return_pct":benchmark(test,c,c["cost_bps_each_side"]),"ranked":sorted(rows,key=lambda x:x["worst_return_pct"],reverse=True),"warning":"Rolling sample is reused; not independent evidence of profitability. No strategy is promoted automatically."}
def main():
    p=argparse.ArgumentParser();p.add_argument("--db",required=True);p.add_argument("--output",required=True);p.add_argument("--config");a=p.parse_args()
    if not Path(a.db).exists():atomic_json(a.output,{"status":"waiting for market database"});return
    with sqlite3.connect(a.db,timeout=10) as db:
        found=db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='bars'").fetchone()
        bars=[Bar(*r) for r in db.execute("SELECT symbol,ts,close,volume FROM bars WHERE ts >= (SELECT MIN(ts) FROM (SELECT DISTINCT ts FROM bars ORDER BY ts DESC LIMIT 2000)) ORDER BY ts")] if found else []
    atomic_json(a.output,evaluate(bars,config(a.config)))
if __name__=="__main__":main()
