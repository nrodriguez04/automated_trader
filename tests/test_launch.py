import unittest
from unittest.mock import patch
from house_parser import parse_page
from diagnostics import run_checks
from trader import config
class LaunchTests(unittest.TestCase):
    def test_house_candidate_only(self):
        f={"name":"Example Person","url":"https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/123.pdf","filing_date":"2026-12-20"}
        text="Periodic Transaction Report\nExample Corp (XYZ) [ST]  P   12/01/2026  12/02/2026  $100,001 - $250,000"
        rows=parse_page(text,f,1)
        self.assertEqual(rows[0]["amount_min"],100001)
        self.assertIsNone(rows[0]["price"])
        self.assertIn("candidate",rows[0]["review_status"])
        self.assertEqual(parse_page(text.replace(" P "," S "),f,1),[])
        self.assertEqual(parse_page(text.replace("[ST]","[PS]"),f,1),[])
        self.assertEqual(parse_page(text.replace("(XYZ)",""),f,1),[])
    @patch("diagnostics.house",return_value=[])
    @patch("diagnostics.get_alpaca_bars",return_value=[])
    @patch("diagnostics.paper_account",return_value={"paper_account_access":True})
    def test_preflight_sanitized(self,a,b,c):
        with patch.dict("os.environ",{},clear=True):
            r=run_checks(config())
        self.assertTrue(r["checks"]["alpaca_paper_account"]["ok"])
        self.assertFalse(r["checks"]["discord_webhook"]["ok"])
        self.assertEqual(r["mode"],"PAPER ONLY")
if __name__=="__main__":unittest.main()
