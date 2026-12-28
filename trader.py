"""Dependency-free, local-only paper trading and reproducible historical research."""
from __future__ import annotations
import argparse, csv, json, math, os, sqlite3, statistics, time
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).parent
DEFAULT = json.loads((ROOT / "config.example.json").read_text())

def config(path=None):
    c = DEFAULT | (json.loads(Path(path).read_text()) if path else {})
    for k in ("max_position_fraction", "max_drawdown", "daily_loss_limit", "stop_fraction", "take_profit_fraction"):
        if not 0 < float(c[k]) < 1: raise ValueError(k)
    if not 0 < float(c['starting_cash']) or not 0 <= c['cost_bps_each_side'] < 1000:
        raise ValueError("cash/cost")
    if not 1 <= c["max_positions"] <= 20 or c["poll_seconds"] < 15: raise ValueError("limits")
    return c

@dataclass(frozen=True)
class Bar:
    symbol: str
    ts: str
    close: float
    volume: float
    def __post_init__(self):
        t = datetime.fromisoformat(self.ts.replace("Z","+00:00"))
        if t.tzinfo is None or not math.isfinite(self.close) or self.close <= 0 or not math.isfinite(self.volume) or self.volume < 0:
            raise ValueError("invalid bar")
        object.__setattr__(self,"ts",t.astimezone(timezone.utc).isoformat())

def signals(history):
    """All features use only completed historical bars; no claim of profitability."""
    if len(history)<30: return {}
    p=[b.close for b in history]; v=[b.volume for b in history]
    avg=statistics.mean(p[-21:-1]); sd=statistics.pstdev(p[-21:-1])
    momentum=p[-1]/p[-11]-1
    z=(p[-1]-avg)/sd if sd else 0
    relvol=v[-1]/max(1,statistics.mean(v[-21:-1]))
    return {
        "momentum": min(1, max(0,momentum*25)) if p[-1]>avg else 0,
        "breakout": min(1,relvol/3) if p[-1]>max(p[-21:-1]) and relvol>1.5 else 0,
        "mean_reversion": min(1,-z/4) if z<-2 and p[-1]>p[-2] else 0,
    }

class Engine:
    def __init__(self,path,c):
        self.c=c; self.path=path
        self.db=sqlite3.connect(path,timeout=15); self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS bars(symbol TEXT,ts TEXT,close REAL,volume REAL,PRIMARY KEY(symbol,ts));
        CREATE TABLE IF NOT EXISTS positions(symbol TEXT PRIMARY KEY,qty REAL,entry REAL,strategy TEXT);
        CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY,ts TEXT,symbol TEXT,side TEXT,qty REAL,price REAL,fee REAL,strategy TEXT,reason TEXT);
        CREATE TABLE IF NOT EXISTS pending(symbol TEXT PRIMARY KEY,side TEXT,signal_ts TEXT,strategy TEXT,reason TEXT);
        CREATE TABLE IF NOT EXISTS equity(ts TEXT PRIMARY KEY,value REAL,cash REAL);
        CREATE TABLE IF NOT EXISTS scores(symbol TEXT,strategy TEXT,ts TEXT,score REAL,PRIMARY KEY(symbol,strategy));
        """)
        with self.db:
            for k,v in [("cash",c["starting_cash"]),("peak",c["starting_cash"]),("halted",0),("day",""),("day_start",c["starting_cash"]),("source","")]:
                self.db.execute("INSERT OR IGNORE INTO meta VALUES (?,?)",(k,str(v)))
    def get(self,k): return self.db.execute("SELECT v FROM meta WHERE k=?",(k,)).fetchone()[0]
    def set(self,k,v): self.db.execute("UPDATE meta SET v=? WHERE k=?",(str(v),k))
    def rows(self,q,a=()): return [dict(x) for x in self.db.execute(q,a)]
    def equity(self):
        return float(self.get("cash"))+sum(x["qty"]*x["close"] for x in self.rows("""SELECT p.qty,COALESCE((SELECT close FROM bars b WHERE b.symbol=p.symbol ORDER BY ts DESC LIMIT 1),p.entry) close FROM positions p"""))
    def halt(self):
        self.set("halted",1)
        self.db.execute("DELETE FROM pending WHERE side='BUY'")
    def ingest(self,bars,source,trade=True):
        if not bars: return
        previous=self.get("source")
        if previous and previous!=source: raise ValueError("Use separate databases for replay, demo and market data")
        batches={}
        for b in bars: batches.setdefault(b.ts,[]).append(b)
        for ts,bs in sorted(batches.items()):
            with self.db:
                self.set("source",source)
                fresh=[]
                for b in sorted(bs,key=lambda b:b.symbol):
                    latest=self.db.execute("SELECT MAX(ts) FROM bars WHERE symbol=?",(b.symbol,)).fetchone()[0]
                    if latest and latest>=b.ts: continue
                    self.db.execute("INSERT INTO bars VALUES(?,?,?,?)",(b.symbol,b.ts,b.close,b.volume)); fresh.append(b)
                if not fresh: continue
                # Positions mark to market before any order. Only next completed bar can fill a signal.
                eq=self.equity(); day=ts[:10]
                if self.get("day")!=day:
                    self.set("day",day); self.set("day_start",eq)
                peak=max(float(self.get("peak")),eq); self.set("peak",peak)
                if eq<=peak*(1-self.c["max_drawdown"]) or eq<=float(self.get("day_start"))*(1-self.c["daily_loss_limit"]): self.halt()
                if trade:
                    for b in fresh:
                        order=self.db.execute("SELECT * FROM pending WHERE symbol=?",(b.symbol,)).fetchone()
                        if order and order["signal_ts"]<ts:
                            self.fill(b,order)
                            self.db.execute("DELETE FROM pending WHERE symbol=?",(b.symbol,))
                    candidates=[]
                    for b in fresh:
                        history=[Bar(**r) for r in reversed(self.rows("SELECT * FROM bars WHERE symbol=? ORDER BY ts DESC LIMIT 80",(b.symbol,)))]
                        s=signals(history)
                        if self.c.get("strategy_filter"):
                            s={k:v for k,v in s.items() if k==self.c["strategy_filter"]}
                        for name,score in s.items(): self.db.execute("INSERT OR REPLACE INTO scores VALUES(?,?,?,?)",(b.symbol,name,ts,score))
                        pos=self.db.execute("SELECT * FROM positions WHERE symbol=?",(b.symbol,)).fetchone()
                        if pos:
                            change=b.close/pos["entry"]-1
                            if int(self.get("halted")) or change<=-self.c["stop_fraction"] or change>=self.c["take_profit_fraction"]:
                                self.queue(b,"SELL",pos["strategy"],"risk exit" if int(self.get("halted")) or change<0 else "profit exit")
                        elif s and not int(self.get("halted")):
                            name,score=max(s.items(),key=lambda x:x[1])
                            if score>=0.65: candidates.append((score,b.symbol,b,name))
                    for _,_,b,name in sorted(candidates,reverse=True): self.queue(b,"BUY",name,"signal")
                self.db.execute("INSERT OR REPLACE INTO equity VALUES(?,?,?)",(ts,self.equity(),float(self.get("cash"))))
    def queue(self,b,side,strategy,reason):
        self.db.execute("INSERT OR REPLACE INTO pending VALUES(?,?,?,?,?)",(b.symbol,side,b.ts,strategy,reason))
    def fill(self,b,o):
        cost=self.c["cost_bps_each_side"]/10000
        pos=self.db.execute("SELECT * FROM positions WHERE symbol=?",(b.symbol,)).fetchone()
        cash=float(self.get("cash"))
        if o["side"]=="BUY":
            if pos or int(self.get("halted")) or len(self.rows("SELECT symbol FROM positions"))>=self.c["max_positions"]: return
            spend=min(cash,self.equity()*self.c["max_position_fraction"])
            if spend<1: return
            qty=math.floor(spend/(b.close*(1+cost))*1e6)/1e6
            if qty<=0:return
            fee=qty*b.close*cost; cash-=qty*b.close+fee
            self.db.execute("INSERT INTO positions VALUES(?,?,?,?)",(b.symbol,qty,b.close,o["strategy"]))
        else:
            if not pos:return
            qty=pos["qty"]; fee=qty*b.close*cost; cash+=qty*b.close-fee
            self.db.execute("DELETE FROM positions WHERE symbol=?",(b.symbol,))
        self.set("cash",cash)
        self.db.execute("INSERT INTO trades(ts,symbol,side,qty,price,fee,strategy,reason) VALUES(?,?,?,?,?,?,?,?)",(b.ts,b.symbol,o["side"],qty,b.close,fee,o["strategy"],o["reason"]))
    def snapshot(self):
        eq=self.equity()
        return {"mode":"PAPER ONLY","source":self.get("source"),"cash":float(self.get("cash")),"equity":eq,"halted":bool(int(self.get("halted"))),"drawdown":max(0,1-eq/float(self.get("peak"))),"positions":self.rows("SELECT * FROM positions"),"trades":self.rows("SELECT * FROM trades ORDER BY id DESC LIMIT 100"),"equity_history":self.rows("SELECT * FROM (SELECT * FROM equity ORDER BY ts DESC LIMIT 300) ORDER BY ts"),"scores":self.rows("SELECT * FROM scores ORDER BY score DESC"),"pending":self.rows("SELECT * FROM pending")}
    def close(self): self.db.close()

def read_csv(path):
    with open(path,newline="") as f:
        return [Bar(r["symbol"],r["ts"],float(r["close"]),float(r["volume"])) for r in csv.DictReader(f)]

def get_alpaca_bars(symbols,start=None):
    # Data endpoint only. No brokerage order endpoint exists in this project.
    key=os.environ.get("APCA_API_KEY_ID"); secret=os.environ.get("APCA_API_SECRET_KEY")
    if not key or not secret: raise RuntimeError("Set Alpaca paper API credentials in environment")
    now=datetime.now(timezone.utc)
    params={"symbols":",".join(symbols),"timeframe":"5Min","start":start or (now-timedelta(days=3)).isoformat(),"end":now.isoformat(),"feed":"iex","limit":10000,"adjustment":"raw"}
    bars=[]
    while True:
        req=Request("https://data.alpaca.markets/v2/stocks/bars?"+urlencode(params),headers={"APCA-API-KEY-ID":key,"APCA-API-SECRET-KEY":secret})
        with urlopen(req,timeout=30) as res: obj=json.load(res)
        for symbol,rs in obj.get("bars",{}).items():
            for r in rs:
                t=datetime.fromisoformat(r["t"].replace("Z","+00:00"))
                if t+timedelta(minutes=5)<=now:
                    bars.append(Bar(symbol,(t+timedelta(minutes=5)).isoformat(),float(r["c"]),float(r["v"])))
        token=obj.get("next_page_token")
        if not token:break
        params["page_token"]=token
    return bars

def run(c,path,once=False):
    while True:
        e=Engine(path,c)
        try:
            bars=get_alpaca_bars(c["symbols"]); latest=datetime.now(timezone.utc)-timedelta(minutes=15)
            # History initializes features, not trades. Never simulate stale executions after downtime.
            old=[b for b in bars if datetime.fromisoformat(b.ts)<latest]
            fresh=[b for b in bars if datetime.fromisoformat(b.ts)>=latest]
            if old:
                with e.db: e.db.execute("DELETE FROM pending WHERE signal_ts<?",(latest.isoformat(),))
                e.ingest(old,"alpaca-iex",trade=False)
            e.ingest(fresh,"alpaca-iex")
            print(json.dumps({k:v for k,v in e.snapshot().items() if k in ("cash","equity","halted","source")}),flush=True)
        except Exception as exc:
            print("Market data error:",type(exc).__name__,flush=True)
            if once: raise
        finally:e.close()
        if once:return
        time.sleep(c["poll_seconds"])

def serve(c,path):
    html=(ROOT/"dashboard.html").read_bytes()
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path=="/":
                self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8");self.end_headers();self.wfile.write(html)
            elif self.path=="/api/status":
                e=Engine(path,c)
                try: data=json.dumps(e.snapshot()).encode()
                finally:e.close()
                self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Cache-Control","no-store");self.end_headers();self.wfile.write(data)
            else:self.send_error(404)
    print("Paper terminal: http://127.0.0.1:8765",flush=True)
    ThreadingHTTPServer(("127.0.0.1",8765),Handler).serve_forever()

def main():
    p=argparse.ArgumentParser();p.add_argument("--config");p.add_argument("--db",default="paper.db")
    sub=p.add_subparsers(dest="cmd",required=True)
    r=sub.add_parser("replay");r.add_argument("csv")
    s=sub.add_parser("run");s.add_argument("--once",action="store_true")
    sub.add_parser("dashboard");sub.add_parser("status");sub.add_parser("halt")
    a=p.parse_args(); c=config(a.config)
    if a.cmd=="run":return run(c,a.db,a.once)
    if a.cmd=="dashboard":return serve(c,a.db)
    e=Engine(a.db,c)
    try:
        if a.cmd=="replay":e.ingest(read_csv(a.csv),"historical-replay")
        elif a.cmd=="halt":
            with e.db:e.halt()
        print(json.dumps(e.snapshot(),indent=2))
    finally:e.close()
if __name__=="__main__": main()
