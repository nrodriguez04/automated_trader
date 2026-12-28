import io,json,tempfile,unittest,zipfile
from datetime import date,datetime,timezone,timedelta
from pathlib import Path
from disclosures import parse_house_index,parse_13f,compare_holdings
from operations import schedule_due,WorkerLock
from trader import Bar,Engine,config,poll_once
from research_runner import evaluate

class OperationsTests(unittest.TestCase):
    def test_schedule(self):
        mon=datetime(2026,12,28,7,0)
        self.assertTrue(schedule_due(mon,None,"insider"))
        self.assertFalse(schedule_due(mon,"2026-12-28","insider"))
        self.assertFalse(schedule_due(mon.replace(hour=6),None,"insider"))
        self.assertFalse(schedule_due(mon+timedelta(days=5),None,"insider"))
        self.assertFalse(schedule_due(mon,"2026-12","13f"))
    def test_worker_lock(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"worker.lock"
            with WorkerLock(path):
                with self.assertRaises(RuntimeError):
                    with WorkerLock(path):pass
            with WorkerLock(path):pass
    def test_house_index_only(self):
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as z:
            z.writestr("2026FD.xml","<root><Member><First>Example</First><Last>Person</Last><FilingType>P</FilingType><FilingDate>12/21/2026</FilingDate><DocID>123</DocID></Member></root>")
        rows=parse_house_index(buf.getvalue(),2026,date(2026,12,1))
        self.assertEqual(len(rows),1)
        self.assertTrue(rows[0]["url"].endswith("/2026/123.pdf"))
        self.assertNotIn("trade_value",rows[0])
    def test_13f_aggregation_and_changes(self):
        row="<infoTable><nameOfIssuer>Example</nameOfIssuer><titleOfClass>COM</titleOfClass><cusip>123456789</cusip><value>1000</value><shrsOrPrnAmt><sshPrnamt>10</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt></infoTable>"
        old=parse_13f(("<informationTable>"+row+"</informationTable>").encode())
        new=parse_13f(("<informationTable>"+row*2+"</informationTable>").encode())
        diff=compare_holdings(old,new)
        self.assertEqual(diff[0]["quantity_change"],10)
        self.assertEqual(diff[0]["classification"],"increased")
    def test_poll_rejects_stale_and_future(self):
        with tempfile.TemporaryDirectory() as d:
            db=str(Path(d)/"market.db")
            now=datetime(2026,12,28,16,0,tzinfo=timezone.utc)
            bars=[Bar("SPY",(now-timedelta(minutes=5*(40-i))).isoformat(),100+i,100) for i in range(30)]
            bars.append(Bar("SPY",(now+timedelta(minutes=5)).isoformat(),200,100))
            s=poll_once(config(),db,fetch=lambda _:bars,now=now)
            self.assertEqual(s["trades"],[])
            self.assertIn("no recent",s["feed_status"])
            self.assertEqual(s["equity"],150)
            e=Engine(db,config())
            self.assertEqual(len(e.rows("SELECT * FROM bars")),30)
            e.close()
    def test_research_waits_for_data(self):
        self.assertIn("waiting",evaluate([],config())["status"])
if __name__=="__main__":unittest.main()
