"""Read-only connectivity checks. Never submits trades or posts Discord messages."""
import argparse,json,os
from datetime import datetime,timezone,timedelta,date
from urllib.request import Request,build_opener
from urllib.error import HTTPError
from urllib.parse import urlparse
from trader import config,get_alpaca_bars
from insider import Edgar,webhook_url,NoRedirect
from disclosures import house

PAPER_ACCOUNT="https://paper-api.alpaca.markets/v2/account"

def paper_account():
    key=os.environ.get("APCA_API_KEY_ID");secret=os.environ.get("APCA_API_SECRET_KEY")
    if not key or not secret:raise ValueError("missing paper credentials")
    req=Request(PAPER_ACCOUNT,headers={"APCA-API-KEY-ID":key,"APCA-API-SECRET-KEY":secret})
    with build_opener(NoRedirect()).open(req,timeout=20) as response:account=json.load(response)
    if not account.get("id"):raise ValueError("missing account identifier")
    return {"status":account.get("status"),"paper_account_access":True,"trading_blocked":account.get("trading_blocked"),"note":"Broker account is read-only; separate local portfolio starts at $150."}

def discord_check():
    endpoint=webhook_url(os.environ.get("DISCORD_WEBHOOK_URL")).split("?")[0]
    req=Request(endpoint,headers={"User-Agent":"AutomatedTrader diagnostics"},method="GET")
    with build_opener(NoRedirect()).open(req,timeout=20) as response:obj=json.load(response)
    return {"webhook_access":bool(obj.get("id")),"message_sent":False}

def market_check(c):
    bars=get_alpaca_bars(c["symbols"][:1],start=(datetime.now(timezone.utc)-timedelta(days=7)).isoformat())
    if not bars:raise ValueError("No completed bars received in seven-day lookback")
    return {"completed_bars":len(bars)}

def run_checks(c):
    results={}
    def check(name,fn,required=True):
        try:results[name]={"ok":True,"detail":fn(),"required":required}
        except HTTPError as exc:results[name]={"ok":False,"error":f"HTTP {exc.code}","required":required}
        except Exception as exc:results[name]={"ok":False,"error":type(exc).__name__,"required":required}
    check("alpaca_paper_account",paper_account)
    check("alpaca_market_data",lambda:market_check(c))
    if os.getenv("SEC_IDENTITY"):
        check("sec_edgar",lambda:{"ticker_count":len(json.loads(Edgar(os.environ["SEC_IDENTITY"]).get("https://www.sec.gov/files/company_tickers.json")))},False)
    else:results["sec_edgar"]={"ok":False,"error":"SEC_IDENTITY not configured","required":False}
    check("house_index",lambda:{"recent_filings":len(house(7))},False)
    if os.getenv("DISCORD_WEBHOOK_URL"):check("discord_webhook",discord_check,False)
    else:results["discord_webhook"]={"ok":False,"error":"webhook not configured","required":False}
    result={"mode":"PAPER ONLY","timestamp":datetime.now(timezone.utc).isoformat(),"checks":results}
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument("--config");a=p.parse_args()
    r=run_checks(config(a.config));print(json.dumps(r,indent=2))
    if any(x["required"] and not x["ok"] for x in r["checks"].values()):raise SystemExit(1)
if __name__=="__main__":main()
