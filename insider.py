"""SEC research: cached national Form 4 index scanning and opt-in Discord alerts.
Never routes disclosure data to the trading engine.
"""
import argparse, json, os, re, sqlite3, time
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from urllib.parse import urlparse
from xml.etree import ElementTree as ET
from pathlib import Path

ROOT=Path(__file__).parent
SEC="https://www.sec.gov/Archives/"
DEFAULT=json.loads((ROOT/"config.example.json").read_text())
PATH_PATTERN=re.compile(r"edgar/data/\d+/\d{10}-\d{2}-\d{6}\.txt")
INDEX_PATTERN=re.compile(r"master\.(\d{8})\.idx")

def valid_filing(url):
    u=urlparse(url)
    return u.scheme=="https" and u.hostname=="www.sec.gov" and u.path.startswith("/Archives/edgar/data/")

def parse_form4(xml,url,filing_date):
    if not valid_filing(url): raise ValueError("Missing or invalid SEC filing link")
    root=ET.fromstring(xml)
    for el in root.iter(): el.tag=el.tag.split("}")[-1]
    if root.tag!="ownershipDocument":raise ValueError("Expected ownership document")
    ticker=(root.findtext("issuer/issuerTradingSymbol") or "").strip().upper()
    owners=[(o.findtext("reportingOwnerId/rptOwnerCik") or "",o.findtext("reportingOwnerId/rptOwnerName") or "") for o in root.findall("reportingOwner")]
    cik,name=owners[0] if len(owners)==1 else (""," / ".join(n for _,n in owners))
    if not ticker or not name:return []
    notes={n.attrib.get("id",""):" ".join(n.itertext()) for n in root.findall("footnotes/footnote")}
    out=[]
    for i,tx in enumerate(root.findall("nonDerivativeTable/nonDerivativeTransaction")):
        if tx.findtext("transactionCoding/transactionCode")!="P" or tx.findtext("transactionAmounts/transactionAcquiredDisposedCode/value")!="A":continue
        try:
            shares=Decimal(tx.findtext("transactionAmounts/transactionShares/value") or "")
            price=Decimal(tx.findtext("transactionAmounts/transactionPricePerShare/value") or "")
            txdate=date.fromisoformat(tx.findtext("transactionDate/value") or "")
            if not(shares.is_finite() and price.is_finite() and shares>0 and price>0):continue
        except (InvalidOperation,ValueError):continue
        context=" ".join(notes.get(n.attrib.get("id",""),"") for n in tx.iter("footnoteId")).lower()
        # Conservative classification: do not assert that a P transaction was open market
        # unless its transaction-linked footnotes explicitly say so. Reject explicit private purchases.
        private=bool(re.search(r"private(?:ly)?[\s-]+(?:purchase|placement|negotiated|transaction|sale)",context))
        open_market=bool(re.search(r"open[\s-]+market",context)) and not private and not bool(re.search(r"(?:not|outside|other than)\s+(?:the\s+)?open[\s-]+market",context))
        if private:continue
        out.append({"owner":name,"owner_cik":cik,"ticker":ticker,"shares":str(shares),"price":str(price),"value":str(shares*price),"trade_date":txdate.isoformat(),"filing_date":filing_date,"url":url,"row":i,"kind":"confirmed wording: open market" if open_market else "P purchase; market type unverified","open_market":open_market,"joint":len(owners)!=1,"amended":(root.findtext("documentType") or "").strip()=="4/A"})
    return out

def parse_master(raw):
    """SEC pipe-delimited master index; malformed Form 4 entries fail loudly."""
    rows=[]
    for line in raw.decode("latin-1").splitlines():
        parts=line.split("|")
        if len(parts)!=5 or parts[2].strip() not in ("4","4/A"):continue
        _,_,form,day,path=map(str.strip,parts)
        if not PATH_PATTERN.fullmatch(path):raise ValueError("Invalid filing path")
        date.fromisoformat(day)
        rows.append((form,day,path))
    return rows

def parse_submission(raw,url,day):
    for item in re.findall(rb"<XML>\s*(.*?)\s*</XML>",raw,re.I|re.S):
        if re.search(rb"<(?:\w+:)?ownershipDocument(?:\s|>)",item):
            return parse_form4(item.strip(),url,day)
    raise ValueError("Ownership XML not found")

def clusters(rows,days=30):
    by=defaultdict(list)
    for r in rows:
        if r["owner_cik"] and not r["joint"] and not r.get("amended"):by[r["ticker"]].append(r)
    result=[]
    for ticker,rs in by.items():
        ends=sorted({r["trade_date"] for r in rs})
        best=None
        for day in ends:
            end=date.fromisoformat(day);start=end-timedelta(days=days-1)
            members={r["owner_cik"] for r in rs if start<=date.fromisoformat(r["trade_date"])<=end}
            if len(members)>=3:
                best={"ticker":ticker,"window_end":day,"unique_insiders":len(members)}
        if best:result.append(best)
    return sorted(result,key=lambda x:x["ticker"])

class Edgar:
    def __init__(self,identity,db=None):
        if not identity or "@" not in identity or " " not in identity:raise ValueError("Set SEC_IDENTITY to your name and email; never commit it")
        self.identity=identity;self.last=0;self.db=db
    def get(self,url):
        if urlparse(url).hostname not in ("www.sec.gov","data.sec.gov"):raise ValueError("Untrusted SEC URL")
        time.sleep(max(0,0.25-(time.monotonic()-self.last)))
        req=Request(url,headers={"User-Agent":self.identity,"Accept-Encoding":"identity","Accept":"*/*"})
        try:
            with urlopen(req,timeout=30) as r:return r.read()
        finally:self.last=time.monotonic()
    def cached(self,url,day):
        if self.db:
            hit=self.db.execute("SELECT payload FROM filings WHERE url=?",(url,)).fetchone()
            if hit:return json.loads(hit[0])
        parsed=parse_submission(self.get(url),url,day)
        if self.db:
            with self.db:self.db.execute("INSERT OR REPLACE INTO filings VALUES (?,?)",(url,json.dumps(parsed)))
        return parsed
    def collect(self,tickers,days,today=None):
        """Use SEC's date-index directory, not one request per listed stock."""
        today=today or date.today()
        end=today-timedelta(days=1) # completed index days only
        cutoff=end-timedelta(days=days-1)
        eligible=json.loads(self.get("https://www.sec.gov/files/company_tickers.json"))
        universe={x["ticker"].upper() for x in eligible.values()}
        if tickers:universe&=set(tickers)
        quarters={(d.year,(d.month-1)//3+1) for d in (cutoff+timedelta(days=i) for i in range(days))}
        rows=[];seen=set();errors=[]
        for year,q in sorted(quarters):
            folder=f"{SEC}edgar/daily-index/{year}/QTR{q}/"
            try:
                listing=json.loads(self.get(folder+"index.json"))["directory"]["item"]
            except Exception as exc:
                errors.append({"quarter":f"{year}Q{q}","error":type(exc).__name__});continue
            for entry in sorted(listing,key=lambda e:e["name"]):
                match=INDEX_PATTERN.fullmatch(entry["name"])
                if not match:continue
                day=date.fromisoformat(f"{match[1][:4]}-{match[1][4:6]}-{match[1][6:]}")
                if not cutoff<=day<=end:continue
                try:filings=parse_master(self.get(folder+entry["name"]))
                except Exception as exc:
                    errors.append({"index":entry["name"],"error":type(exc).__name__});continue
                for form,filing_day,path in filings:
                    # An accession may appear in more than one index row. Cache and dedupe by accession.
                    accession=Path(path).name
                    if accession in seen:continue
                    seen.add(accession)
                    try:
                        purchases=self.cached(SEC+path,filing_day)
                        rows.extend(r|{"amended":form=="4/A" or r.get("amended",False)} for r in purchases if r["ticker"] in universe)
                    except Exception as exc:
                        errors.append({"filing":path,"error":type(exc).__name__})
                        if isinstance(exc,HTTPError) and exc.code in (403,429):
                            # Stop instead of hammering SEC while blocked or rate limited.
                            return rows,errors
        return rows,errors

def state_db(path):
    db=sqlite3.connect(path)
    db.executescript("CREATE TABLE IF NOT EXISTS filings(url TEXT PRIMARY KEY,payload TEXT NOT NULL);CREATE TABLE IF NOT EXISTS delivered(key TEXT PRIMARY KEY);")
    return db

def filter_rows(rows,minimum,confirmed_only=False):
    threshold=Decimal(str(minimum))
    return sorted((r for r in rows if Decimal(r["value"])>=threshold and valid_filing(r["url"]) and (not confirmed_only or r.get("open_market"))),key=lambda r:(r["filing_date"],r["url"],r["row"]),reverse=True)

def line(r):
    clean=lambda s:" ".join(str(s).replace("|","/").split())
    status=(" [AMENDMENT]" if r.get("amended") else "")+(" [P: market unverified]" if not r.get("open_market") else "")
    if r.get("cluster_count"):status+=f' [CLUSTER: {r["cluster_count"]} insiders]'
    return f'{clean(r["owner"])}{status} | {clean(r["ticker"])} | ${Decimal(r["value"]):,.2f} | ${Decimal(r["price"]):,.2f} | {r["url"]}'

def key_for(r):
    return f'{Path(urlparse(r["url"]).path).name}:{r["row"]}'

def digest(rows,minimum,confirmed_only=False):
    filtered=filter_rows(rows,minimum,confirmed_only)
    cluster_info={c["ticker"]:c for c in clusters(filtered)}
    for r in filtered:
        c=cluster_info.get(r["ticker"])
        if c and date.fromisoformat(c["window_end"])-timedelta(days=29)<=date.fromisoformat(r["trade_date"])<=date.fromisoformat(c["window_end"]):r["cluster_count"]=c["unique_insiders"]
        print(line(r))
    print("Clusters (unique confirmed owner IDs; trade dates; amendments excluded):")
    print(json.dumps(clusters(filtered),indent=2))
    print("P may include private purchases. Unverified market type is labeled. Research only.")
    return filtered

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def webhook_url(value):
    if not value:raise ValueError("Set DISCORD_WEBHOOK_URL locally")
    u=urlparse(value)
    if u.scheme!="https" or u.netloc!="discord.com" or not re.fullmatch(r"/api/webhooks/\d+/[A-Za-z0-9._-]+",u.path) or u.query or u.fragment:
        raise ValueError("Expected HTTPS Discord channel webhook URL")
    return value+"?wait=true"

def discord_batches(rows):
    batch=[];length=0
    for r in rows:
        s=line(r)
        if len(s)>1900:raise ValueError("Trade line too long")
        if batch and length+1+len(s)>1900:
            yield batch;batch=[];length=0
        batch.append((key_for(r),s));length+=len(s)+1
    if batch:yield batch

def send_discord(rows,db,url,post=None):
    endpoint=webhook_url(url)
    delivered={r[0] for r in db.execute("SELECT key FROM delivered")}
    pending=[];seen=set(delivered)
    for r in rows:
        k=key_for(r)
        if k not in seen:pending.append(r);seen.add(k)
    def live_post(payload):
        req=Request(endpoint,data=json.dumps(payload).encode(),headers={"Content-Type":"application/json","User-Agent":"AutomatedTrader/0.1"},method="POST")
        for attempt in range(3):
            try:
                with build_opener(NoRedirect()).open(req,timeout=30) as res:
                    if res.status!=200:raise RuntimeError("Discord did not acknowledge message")
                return
            except HTTPError as exc:
                if exc.code==429 and attempt<2:
                    try:delay=float(exc.headers.get("Retry-After","1"))
                    except ValueError:delay=1
                    time.sleep(min(60,max(1,delay)));continue
                raise RuntimeError(f"Discord HTTP {exc.code}") from None
            except Exception:
                raise RuntimeError("Discord delivery not confirmed") from None
    for batch in discord_batches(pending):
        (post or live_post)({"content":"\n".join(s for _,s in batch),"allowed_mentions":{"parse":[]}})
        with db:db.executemany("INSERT OR IGNORE INTO delivered VALUES (?)",((k,) for k,_ in batch))
    return len(pending)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--config");p.add_argument("--tickers",nargs="+");p.add_argument("--minimum",type=float);p.add_argument("--days",type=int);p.add_argument("--output");p.add_argument("--state",default="insider.db")
    choice=p.add_mutually_exclusive_group()
    choice.add_argument("--confirmed-open-market-only",dest="confirmed",action="store_true",default=None,help="require explicit open-market wording in linked footnotes")
    choice.add_argument("--include-unverified",dest="confirmed",action="store_false",help="include P purchases with unverified market type, clearly labeled")
    p.add_argument("--send",action="store_true",help="explicitly send new matching lines to Discord")
    a=p.parse_args();c=DEFAULT|(json.loads(Path(a.config).read_text()) if a.config else {})
    minimum=a.minimum if a.minimum is not None else c["insider_min_value"]
    days=a.days if a.days is not None else c["insider_lookback_days"]
    if minimum<0 or not 1<=days<=30:p.error("minimum >= 0, days 1–30")
    tickers=[x.upper() for x in (a.tickers or c.get("insider_symbols",[]))]
    db=state_db(a.state)
    try:
        rows,errors=Edgar(os.environ.get("SEC_IDENTITY"),db).collect(tickers,days)
        strict=a.confirmed if a.confirmed is not None else c.get("insider_confirmed_open_market_only",True)
        filtered=digest(rows,minimum,strict)
        if a.output:Path(a.output).write_text(json.dumps({"rows":filtered,"clusters":clusters(filtered),"errors":errors},indent=2))
        if errors:
            print("Incomplete scan; Discord delivery withheld:",json.dumps(errors));raise SystemExit(1)
        if a.send:
            count=send_discord(filtered,db,os.environ.get("DISCORD_WEBHOOK_URL"))
            print(f"Discord confirmed {count} new trade lines; already-delivered rows skipped.")
    finally:db.close()
if __name__=="__main__":main()
