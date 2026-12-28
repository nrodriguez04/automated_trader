"""Conservative House electronic PTR extraction. Candidates require human review."""
import io,re,sqlite3,json,time
from datetime import datetime
from urllib.request import Request,build_opener
from insider import NoRedirect
from urllib.parse import urlparse

# Match a whole electronic table row only: explicit ticker, stock code, P, two dates, range.
ROW=re.compile(r"^\s*(?:(?:SP|JT|DC)\s+)?(?P<asset>.+?)\s*\((?P<ticker>[A-Z][A-Z0-9.\-]{0,9})\)\s*\[ST\]\s+P\s+(?P<trade>\d{1,2}/\d{1,2}/\d{4})\s+(?P<notice>\d{1,2}/\d{1,2}/\d{4})\s+\$(?P<low>[\d,]+)\s*[-–—]\s*\$(?P<high>[\d,]+)\s*(?:[☐☑✓xX])?\s*$")

def parse_page(text,filing,page):
    if not re.fullmatch(r"https://disclosures-clerk\.house\.gov/public_disc/ptr-pdfs/\d{4}/\d+\.pdf",filing["url"]):raise ValueError("Invalid House source link")
    if "Periodic Transaction Report" not in text and "Transaction Type" not in text:return []
    rows=[]
    for line in text.splitlines():
        m=ROW.fullmatch(line)
        if not m:continue
        v=m.groupdict()
        try:trade=datetime.strptime(v["trade"],"%m/%d/%Y").date();notice=datetime.strptime(v["notice"],"%m/%d/%Y").date()
        except ValueError:continue
        low=int(v["low"].replace(",",""));high=int(v["high"].replace(",",""))
        if low<=0 or high<low or notice<trade:continue
        rows.append({"name":filing["name"],"ticker":v["ticker"],"asset":v["asset"].strip(),"transaction_type":"purchase","trade_date":trade.isoformat(),"notification_date":notice.isoformat(),"filing_date":filing["filing_date"],"amount_min":low,"amount_max":high,"price":None,"url":filing["url"]+"#page="+str(page),"review_status":"machine-extracted candidate; verify source"})
    return rows

def parse_pdf(raw,filing):
    from pypdf import PdfReader
    reader=PdfReader(io.BytesIO(raw))
    if len(reader.pages)>100:raise ValueError("PDF page limit exceeded")
    rows=[]
    for i,page in enumerate(reader.pages,1):
        rows.extend(parse_page(page.extract_text(extraction_mode="layout") or "",filing,i))
    return rows

def extract_filings(filings,cache_path,minimum=100000,get=None):
    def download(url):
        if not re.fullmatch(r"https://disclosures-clerk\.house\.gov/public_disc/ptr-pdfs/\d{4}/\d+\.pdf",url):raise ValueError("Invalid source")
        with build_opener(NoRedirect()).open(Request(url,headers={"User-Agent":"AutomatedTrader personal research"}),timeout=30) as response:
            raw=response.read(15_000_001)
        if len(raw)>15_000_000:raise ValueError("PDF too large")
        return raw
    rows=[];review=[];errors=[]
    with sqlite3.connect(cache_path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS house_cache(url TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        for filing in filings:
            try:
                cached=db.execute("SELECT payload FROM house_cache WHERE url=?",(filing["url"],)).fetchone()
                if cached:parsed=json.loads(cached[0])
                else:
                    parsed=parse_pdf((get or download)(filing["url"]),filing)
                    db.execute("INSERT OR REPLACE INTO house_cache VALUES (?,?)",(filing["url"],json.dumps(parsed)));db.commit()
                    time.sleep(.5)
                if not parsed:review.append({"url":filing["url"],"reason":"no safely extractable electronic purchase row; scanned/other layout or no purchases"})
                rows.extend(r for r in parsed if r["amount_min"]>=minimum)
            except Exception as exc:
                errors.append({"url":filing["url"],"error":type(exc).__name__})
    return {"purchase_candidates":rows,"review_required":review,"extraction_errors":errors,"minimum_policy":"lower bound must meet threshold; exact price unavailable"}
