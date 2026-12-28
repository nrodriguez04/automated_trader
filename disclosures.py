"""Source-linked public disclosure research, never used for order execution."""
import argparse, csv, io, json, os, re, zipfile
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.request import Request,urlopen
from xml.etree import ElementTree as ET
from insider import Edgar

HOUSE="https://disclosures-clerk.house.gov/public_disc/"
MANAGERS={"Berkshire Hathaway":"1067983","Citadel Advisors":"1423053","Duquesne Family Office":"1536411"}

def parse_house_index(raw,year,cutoff):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=[x for x in z.namelist() if x.lower().endswith(".xml")]
        if len(names)!=1:raise ValueError("Expected one annual index XML")
        if z.getinfo(names[0]).file_size>30_000_000:raise ValueError("Index too large")
        root=ET.fromstring(z.read(names[0]))
    out=[]
    for node in root.iter():
        fields={x.tag.split("}")[-1].lower(): (x.text or "").strip() for x in node}
        if fields.get("filingtype")!="P":continue
        doc=fields.get("docid","")
        if not doc.isdigit():raise ValueError("Invalid PTR document identifier")
        d=fields.get("filingdate","")
        try:day=datetime.strptime(d,"%m/%d/%Y").date()
        except ValueError:day=date.fromisoformat(d)
        if day<cutoff:continue
        out.append({"source":"House PTR","name":" ".join(fields.get(k,"") for k in ("first","last")).strip(),"filing_date":day.isoformat(),"document_id":doc,"url":f"{HOUSE}ptr-pdfs/{year}/{doc}.pdf","status":"filing index only; trade details require PDF review"})
    return out

def house(days=30,today=None,get=None):
    today=today or date.today();cutoff=today-timedelta(days=days-1)
    def download(url):
        with urlopen(Request(url,headers={"User-Agent":"AutomatedTrader research"}),timeout=30) as r:return r.read(15_000_001)
    out=[]
    for year in range(cutoff.year,today.year+1):
        out.extend(parse_house_index((get or download)(f"{HOUSE}financial-pdfs/{year}FD.zip"),year,cutoff))
    return sorted(out,key=lambda r:r["filing_date"],reverse=True)

def parse_13f(raw):
    root=ET.fromstring(raw)
    for x in root.iter():x.tag=x.tag.split("}")[-1]
    if root.tag!="informationTable":raise ValueError("Expected 13F information table")
    result={}
    for row in root.findall("infoTable"):
        cusip=(row.findtext("cusip") or "").strip()
        issuer=(row.findtext("nameOfIssuer") or "").strip()
        cls=(row.findtext("titleOfClass") or "").strip()
        option=(row.findtext("putCall") or "").strip()
        kind=(row.findtext("shrsOrPrnAmt/sshPrnamtType") or "").strip()
        if not cusip or not issuer:raise ValueError("Missing holding identifiers")
        shares=int(row.findtext("shrsOrPrnAmt/sshPrnamt") or "0")
        value=int(row.findtext("value") or "0")
        if shares<0 or value<0:raise ValueError("Negative holding")
        key="|".join((cusip,cls,option,kind))
        item=result.setdefault(key,{"cusip":cusip,"issuer":issuer,"class":cls,"put_call":option,"quantity_type":kind,"quantity":0,"reported_value":0})
        item["quantity"]+=shares;item["reported_value"]+=value
    return result

def compare_holdings(previous,current):
    out=[]
    for k in sorted(previous.keys()|current.keys()):
        old=previous.get(k,{});new=current.get(k,{})
        delta=new.get("quantity",0)-old.get("quantity",0)
        if delta:out.append((new or old)|{"prior_quantity":old.get("quantity",0),"current_quantity":new.get("quantity",0),"quantity_change":delta,"classification":"added" if not old else "removed" if not new else "increased" if delta>0 else "decreased"})
    return sorted(out,key=lambda r:abs(r["quantity_change"]),reverse=True)

def institutional(edgar):
    out=[];errors=[]
    for name,cik in MANAGERS.items():
        try:
            obj=json.loads(edgar.get(f"https://data.sec.gov/submissions/CIK{cik.zfill(10)}.json"))["filings"]["recent"]
            selected=[];seen=set()
            for i,form in enumerate(obj["form"]):
                if form!="13F-HR":continue
                period=obj["reportDate"][i]
                if not period or period in seen:continue
                seen.add(period)
                acc=obj["accessionNumber"][i]
                folder=f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-','')}/"
                items=json.loads(edgar.get(folder+"index.json"))["directory"]["item"]
                holdings=None
                for entry in items:
                    file=entry["name"]
                    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.xml",file) or file=="primary_doc.xml":continue
                    raw=edgar.get(folder+file)
                    try:holdings=parse_13f(raw)
                    except (ValueError,ET.ParseError):continue
                    if holdings:break
                if not holdings:raise ValueError("No holdings XML found")
                amendment_pending=any(f=="13F-HR/A" and obj["reportDate"][j]==period for j,f in enumerate(obj["form"]))
                selected.append({"period":period,"filing_date":obj["filingDate"][i],"url":folder+acc+"-index.htm","holdings":holdings,"amendment_pending":amendment_pending})
                if len(selected)==2:break
            if len(selected)<2:raise ValueError("Need two distinct periods")
            cur,prev=selected
            changes=compare_holdings(prev["holdings"],cur["holdings"])
            out.append({"manager":name,"current":{k:v for k,v in cur.items() if k!="holdings"},"previous":{k:v for k,v in prev.items() if k!="holdings"},"holding_count":len(cur["holdings"]),"changes":changes,"note":"Holdings snapshots, not transactions. Amendments not reconciled. Splits, reporting changes and options can explain changes."})
        except Exception as exc:errors.append({"manager":name,"error":type(exc).__name__})
    return out,errors

def atomic_json(path,obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+".tmp");tmp.write_text(json.dumps(obj,indent=2));tmp.replace(path)

def main():
    p=argparse.ArgumentParser();p.add_argument("feed",choices=["house","13f"]);p.add_argument("--days",type=int,default=30);p.add_argument("--output",required=True);p.add_argument("--extract",action="store_true");p.add_argument("--minimum",type=int,default=100000);a=p.parse_args()
    if not 1<=a.days<=90:p.error("days 1–90")
    if a.feed=="house":
        filings=house(a.days);obj={"filings":filings,"note":"Index metadata; extracted purchases are unverified candidates."}
        if a.extract:
            from house_parser import extract_filings
            cache=Path(a.output).with_suffix(".db");cache.parent.mkdir(parents=True,exist_ok=True)
            obj.update(extract_filings(filings,cache,a.minimum))
    else:
        rows,errors=institutional(Edgar(os.environ.get("SEC_IDENTITY")));obj={"managers":rows,"errors":errors}
    atomic_json(a.output,obj)
    print(f"{a.feed} report saved")
    if obj.get("errors"):raise SystemExit(1)
if __name__=="__main__":main()
