"""EDGAR research-only Form 4 digest. No trade signals are routed to execution."""
import argparse, csv, json, os, time
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from urllib.request import Request, urlopen
from urllib.parse import urlparse
from xml.etree import ElementTree as ET
from pathlib import Path

def valid_filing(url):
    u=urlparse(url)
    return u.scheme=="https" and u.hostname=="www.sec.gov" and u.path.startswith("/Archives/edgar/data/")

def parse_form4(xml,url,filing_date):
    if not valid_filing(url): raise ValueError("Missing or invalid SEC filing link")
    root=ET.fromstring(xml)
    for el in root.iter(): el.tag=el.tag.split("}")[-1]
    ticker=(root.findtext("issuer/issuerTradingSymbol") or "").upper()
    owners=[(o.findtext("reportingOwnerId/rptOwnerCik") or "",o.findtext("reportingOwnerId/rptOwnerName") or "") for o in root.findall("reportingOwner")]
    # Joint filings do not reliably allocate purchases across owners; count as ambiguous, not a cluster.
    cik,name=owners[0] if len(owners)==1 else (""," / ".join(n for _,n in owners))
    out=[]
    for i,tx in enumerate(root.findall("nonDerivativeTable/nonDerivativeTransaction")):
        if tx.findtext("transactionCoding/transactionCode")!="P" or tx.findtext("transactionAmounts/transactionAcquiredDisposedCode/value")!="A":continue
        try:
            shares=Decimal(tx.findtext("transactionAmounts/transactionShares/value") or "")
            price=Decimal(tx.findtext("transactionAmounts/transactionPricePerShare/value") or "")
            txdate=date.fromisoformat(tx.findtext("transactionDate/value") or "")
            if not(shares.is_finite() and price.is_finite() and shares>0 and price>0):continue
        except (InvalidOperation,ValueError):continue
        out.append({"owner":name,"owner_cik":cik,"ticker":ticker,"shares":str(shares),"price":str(price),"value":str(shares*price),"trade_date":txdate.isoformat(),"filing_date":filing_date,"url":url,"row":i,"kind":"P purchase; open-market vs private not verified","joint":len(owners)!=1})
    return out

def clusters(rows,days=30):
    result=[]
    by=defaultdict(list)
    for r in rows:
        if r["owner_cik"] and not r["joint"]:by[r["ticker"]].append(r)
    for ticker,rs in by.items():
        rs.sort(key=lambda r:r["trade_date"])
        for right in rs:
            end=date.fromisoformat(right["trade_date"]);start=end-timedelta(days=days-1)
            members={r["owner_cik"] for r in rs if start<=date.fromisoformat(r["trade_date"])<=end}
            if len(members)>=3:
                result.append({"ticker":ticker,"window_end":end.isoformat(),"unique_insiders":len(members)})
    return result

class Edgar:
    def __init__(self,identity):
        if not identity or "@" not in identity or " " not in identity:raise ValueError("Set SEC_IDENTITY to your name and email; never commit it")
        self.identity=identity;self.last=0
    def get(self,url):
        if urlparse(url).hostname not in ("www.sec.gov","data.sec.gov"):raise ValueError("Untrusted SEC URL")
        time.sleep(max(0,0.25-(time.monotonic()-self.last)))
        req=Request(url,headers={"User-Agent":self.identity,"Accept-Encoding":"identity","Accept":"*/*"})
        try:
            with urlopen(req,timeout=30) as r:return r.read()
        finally:self.last=time.monotonic()
    def collect(self,tickers,days):
        ids=json.loads(self.get("https://www.sec.gov/files/company_tickers.json"))
        mapping={x["ticker"].upper():str(x["cik_str"]) for x in ids.values()}
        cutoff=(date.today()-timedelta(days=days-1)).isoformat()
        rows=[]; seen=set(); errors=[]
        for ticker in tickers:
            try:
                cik=mapping[ticker]; sub=json.loads(self.get("https://data.sec.gov/submissions/CIK"+cik.zfill(10)+".json"))
                r=sub["filings"]["recent"]
                for i,form in enumerate(r["form"]):
                    if form not in ("4","4/A") or r["filingDate"][i]<cutoff:continue
                    acc=r["accessionNumber"][i].replace("-","")
                    if acc in seen:continue
                    seen.add(acc)
                    folder=f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/"
                    idx=json.loads(self.get(folder+"index.json"))
                    xmls=[x["name"] for x in idx["directory"]["item"] if x["name"].endswith(".xml") and "/" not in x["name"]]
                    for name in xmls:
                        parsed=parse_form4(self.get(folder+name),folder+name,r["filingDate"][i])
                        if parsed:
                            rows.extend(x for x in parsed if x["ticker"]==ticker)
                            break
            except Exception as exc:
                errors.append({"ticker":ticker,"error":type(exc).__name__})
        return rows,errors

def digest(rows,minimum):
    filtered=[r for r in rows if Decimal(r["value"])>=Decimal(str(minimum)) and valid_filing(r["url"])]
    for r in sorted(filtered,key=lambda r:r["filing_date"],reverse=True):
        print(f'{r["owner"]} | {r["ticker"]} | ${Decimal(r["value"]):,.2f} | ${Decimal(r["price"]):,.2f} | {r["url"]}')
    print("Clusters (unique confirmed owner IDs; trade dates, not filing dates):")
    print(json.dumps(clusters(filtered),indent=2))
    print("P includes private as well as open-market purchases; Form 4/A may revise earlier filings. Research only.")

def main():
    p=argparse.ArgumentParser();p.add_argument("--tickers",nargs="+",required=True);p.add_argument("--minimum",type=float,default=10000);p.add_argument("--days",type=int,default=30);p.add_argument("--output")
    a=p.parse_args()
    if a.minimum<0 or not 1<=a.days<=30:p.error("minimum >= 0, days 1–30")
    rows,errors=Edgar(os.environ.get("SEC_IDENTITY")).collect([x.upper() for x in a.tickers],a.days)
    digest(rows,a.minimum)
    if a.output:Path(a.output).write_text(json.dumps({"rows":rows,"errors":errors},indent=2))
    if errors:print("Incomplete scan:",json.dumps(errors));raise SystemExit(1)
if __name__=="__main__":main()
