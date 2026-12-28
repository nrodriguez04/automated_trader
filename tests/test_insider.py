import json,unittest,tempfile
from datetime import date
from pathlib import Path
from insider import Edgar,parse_master,parse_submission,filter_rows,digest,send_discord,state_db,webhook_url

RAW_XML=b"""<ownershipDocument><documentType>4</documentType><issuer><issuerTradingSymbol>XYZ</issuerTradingSymbol></issuer><reportingOwner><reportingOwnerId><rptOwnerCik>1</rptOwnerCik><rptOwnerName>Example Insider</rptOwnerName></reportingOwnerId></reportingOwner><nonDerivativeTable><nonDerivativeTransaction><transactionDate><value>2026-12-21</value></transactionDate><transactionCoding><transactionCode>P</transactionCode></transactionCoding><transactionAmounts><transactionShares><value>10000</value><footnoteId id="F1"/></transactionShares><transactionPricePerShare><value>25</value></transactionPricePerShare><transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts></nonDerivativeTransaction></nonDerivativeTable><footnotes><footnote id="F1">Purchased in the open market.</footnote></footnotes></ownershipDocument>"""
URL="https://www.sec.gov/Archives/edgar/data/1/0000000001-26-000001.txt"
INDEX=b"CIK|Company Name|Form Type|Date Filed|Filename\n1|XYZ|4|2026-12-21|edgar/data/1/0000000001-26-000001.txt\n1|XYZ|10-K|2026-12-21|edgar/data/1/0000000001-26-000002.txt\n"
class InsiderTests(unittest.TestCase):
    def test_index_and_open_market(self):
        self.assertEqual(len(parse_master(INDEX)),1)
        rows=parse_submission(b"<XML>"+RAW_XML+b"</XML>",URL,"2026-12-21")
        self.assertEqual(len(filter_rows(rows,100000,True)),1)
        self.assertEqual(len(filter_rows(rows,300000,True)),0)
        private=RAW_XML.replace(b"in the open market",b"in a private placement")
        self.assertEqual(parse_submission(b"<XML>"+private+b"</XML>",URL,"2026-12-21"),[])
        unknown=RAW_XML.replace(b"in the open market",b"on Monday")
        self.assertEqual(filter_rows(parse_submission(b"<XML>"+unknown+b"</XML>",URL,"2026-12-21"),100000,True),[])
    def test_all_ticker_scan_and_cache(self):
        class Fake(Edgar):
            def get(self,url):
                calls.append(url)
                if url.endswith("company_tickers.json"):return json.dumps({"0":{"ticker":"XYZ","cik_str":1}}).encode()
                if url.endswith("index.json"):return b'{"directory":{"item":[{"name":"master.20261221.idx"}]}}'
                if url.endswith(".idx"):return INDEX
                if url==URL:return b"<XML>"+RAW_XML+b"</XML>"
                raise AssertionError(url)
        calls=[]
        db=state_db(":memory:")
        ed=Fake("Example test@example.com",db)
        rows,errors=ed.collect([],10,today=date(2026,12,23))
        self.assertEqual(len(rows),1);self.assertEqual(errors,[])
        ed.collect([],10,today=date(2026,12,23))
        self.assertEqual(calls.count(URL),1)
        db.close()
    def test_discord_confirmed_delivery_and_dedupe(self):
        db=state_db(":memory:");posts=[]
        rows=parse_submission(b"<XML>"+RAW_XML+b"</XML>",URL,"2026-12-21")
        webhook="https://discord.com/api/webhooks/123/test_token"
        def fail(payload):raise RuntimeError("not sent")
        with self.assertRaises(RuntimeError):send_discord(rows,db,webhook,post=fail)
        self.assertEqual(send_discord(rows,db,webhook,post=posts.append),1)
        self.assertEqual(send_discord(rows,db,webhook,post=posts.append),0)
        self.assertEqual(len(posts),1)
        self.assertIn(URL,posts[0]["content"])
        self.assertEqual(posts[0]["allowed_mentions"],{"parse":[]})
        with self.assertRaises(ValueError):webhook_url("https://other.example/api/webhooks/123/foo")
        db.close()
if __name__=="__main__":unittest.main()
