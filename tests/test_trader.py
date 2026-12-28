import unittest,tempfile
from datetime import datetime,timezone,timedelta
from pathlib import Path
from trader import Engine,Bar,config,signals
from insider import parse_form4,clusters
class TraderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=str(Path(self.tmp.name)/"test.db");self.e=Engine(self.path,config())
    def tearDown(self):self.e.close();self.tmp.cleanup()
    def bar(self,i,price,sym="SPY",volume=100):
        return Bar(sym,(datetime(2026,1,5,tzinfo=timezone.utc)+timedelta(minutes=5*i)).isoformat(),price,volume)
    def test_cash_and_delayed_execution(self):
        self.assertEqual(self.e.equity(),150)
        bars=[self.bar(i,100+i*.5,volume=(1000 if i==29 else 100)) for i in range(30)]
        self.e.ingest(bars,"test")
        self.assertEqual(len(self.e.snapshot()["trades"]),0)
        self.assertTrue(self.e.snapshot()["pending"])
        self.e.ingest([self.bar(30,115)],"test")
        self.assertEqual(len(self.e.snapshot()["trades"]),1)
        self.assertLess(self.e.equity(),150)
        self.assertGreaterEqual(float(self.e.get("cash")),0)
        self.e.ingest([self.bar(30,115)],"test")
        self.assertEqual(len(self.e.snapshot()["trades"]),1)
    def test_halt_and_persistence(self):
        with self.e.db:self.e.halt()
        self.e.close();self.e=Engine(self.path,config())
        self.assertTrue(self.e.snapshot()["halted"])
        self.e.ingest([self.bar(i,100+i,volume=1000) for i in range(40)],"test")
        self.assertFalse(self.e.snapshot()["trades"])
    def test_source_isolation(self):
        self.e.ingest([self.bar(0,100)],"demo")
        with self.assertRaises(ValueError):self.e.ingest([self.bar(1,101)],"live-data")
    def test_no_lookahead(self):
        bs=[self.bar(i,100+i) for i in range(29)]
        self.assertEqual(signals(bs),{})
    def test_stop_and_halt(self):
        self.e.ingest([self.bar(i,100+i*.5,volume=(1000 if i==29 else 100)) for i in range(30)],"test")
        self.e.ingest([self.bar(30,115),self.bar(31,80)],"test")
        self.assertTrue(self.e.snapshot()["halted"])
        self.e.ingest([self.bar(32,78)],"test")
        self.assertEqual([t["side"] for t in self.e.snapshot()["trades"]],["SELL","BUY"])
        self.assertFalse(self.e.snapshot()["positions"])
class InsiderTests(unittest.TestCase):
    def test_form4_and_clusters(self):
        xml="""<ownershipDocument><issuer><issuerTradingSymbol>XYZ</issuerTradingSymbol></issuer><reportingOwner><reportingOwnerId><rptOwnerCik>1</rptOwnerCik><rptOwnerName>Example</rptOwnerName></reportingOwnerId></reportingOwner><nonDerivativeTable><nonDerivativeTransaction><transactionDate><value>2026-01-01</value></transactionDate><transactionCoding><transactionCode>P</transactionCode></transactionCoding><transactionAmounts><transactionShares><value>100</value></transactionShares><transactionPricePerShare><value>25</value></transactionPricePerShare><transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts></nonDerivativeTransaction></nonDerivativeTable></ownershipDocument>"""
        rows=parse_form4(xml,"https://www.sec.gov/Archives/edgar/data/1/2/form.xml","2026-01-02")
        self.assertEqual(rows[0]["value"],"2500")
        self.assertEqual(parse_form4(xml.replace("<transactionCode>P","<transactionCode>G"),rows[0]["url"],"2026-01-02"),[])
        self.assertEqual(clusters(rows*3),[])
        self.assertEqual(clusters([rows[0]|{"owner_cik":str(i)} for i in range(3)])[0]["unique_insiders"],3)
        with self.assertRaises(ValueError):parse_form4(xml,"https://example.com","2026-01-02")
if __name__=="__main__":unittest.main()
