"""Chronological baseline/holdout comparison. No strategy is promoted to live."""
import argparse,json,tempfile
from pathlib import Path
from trader import Engine,config,read_csv

STRATEGIES=("momentum","breakout","mean_reversion","ema_cross","rsi_rebound","trend_pullback","combined")
def results(bars,warm,c,strategy,fee):
    settings=c|{"strategy_filter":None if strategy=="combined" else strategy,"cost_bps_each_side":fee}
    with tempfile.TemporaryDirectory() as d:
        e=Engine(str(Path(d)/"research.db"),settings)
        try:
            e.ingest(warm,"research",trade=False)
            e.ingest(bars,"research")
            s=e.snapshot()
            # Read full ledger, not the dashboard's bounded output.
            ledger=e.rows("SELECT * FROM trades ORDER BY id")
            history=e.rows("SELECT * FROM equity ORDER BY ts")
            peak=c["starting_cash"];dd=0
            for r in history:
                peak=max(peak,r["value"]);dd=max(dd,1-r["value"]/peak)
            return {"strategy":strategy,"cost_bps_each_side":fee,"final_equity":round(s["equity"],4),"return_pct":round(100*(s["equity"]/c["starting_cash"]-1),4),"max_drawdown_pct":round(100*dd,4),"fills":len(ledger),"fees":round(sum(t["fee"] for t in ledger),4),"halted":s["halted"]}
        finally:e.close()

def benchmark(bars,c,fee):
    # Equal-weight one-way buy-and-hold from first observed close; mark at last.
    syms={}
    for b in sorted(bars,key=lambda b:b.ts):syms.setdefault(b.symbol,[]).append(b.close)
    if not syms:return None
    initial=c["starting_cash"]
    return round(100*(sum(initial/len(syms)/(1+fee/10000)*v[-1]/v[0] for v in syms.values())/initial-1),4)

def main():
    p=argparse.ArgumentParser();p.add_argument("csv");p.add_argument("--config");p.add_argument("--holdout",type=float,default=.3)
    a=p.parse_args();c=config(a.config);bars=read_csv(a.csv);times=sorted({b.ts for b in bars})
    if not .1<=a.holdout<=.5 or len(times)<60:p.error("Need >=60 distinct timestamps and holdout fraction 0.1–0.5")
    boundary=times[int(len(times)*(1-a.holdout))]
    train=[b for b in bars if b.ts<boundary];test=[b for b in bars if b.ts>=boundary]
    rows=[]
    for fee in sorted({c["cost_bps_each_side"],c["cost_bps_each_side"]*2,c["cost_bps_each_side"]*4}):
        for name in STRATEGIES:
            rows.append({"development":results(train,[],c,name,fee),"holdout":results(test,train,c,name,fee),"holdout_equal_weight_pct":benchmark(test,c,fee)})
    print(json.dumps({"warning":"Exploratory baseline only. Repeatedly tuning on the same holdout invalidates independence. Simulation uses next-bar close, excludes many real execution frictions, and is not proof of future returns.","holdout_start":boundary,"development_timestamps":len(times)-len({b.ts for b in test}),"holdout_timestamps":len({b.ts for b in test}),"comparisons":rows},indent=2))
if __name__=="__main__":main()
