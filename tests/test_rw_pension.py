"""Regression tests for Rwanda payroll-year selection online and offline."""
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from unittest.mock import patch
from unittest import skipUnless
from test_v2 import Base
from taxes import rw_current_year

class TestRwandaPension(Base):
    def post_tax(self, year, **kwargs):
        return self.api("/api/calc/tax-rw", {"amount": 300000, "payroll_year": year, **kwargs})

    def test_rate_boundary_and_payroll_year(self):
        for year, expected in ((2025, 18000), (2026, 18000), (2027, 21000), (2028, 24000), (2029, 27000), (2030, 30000)):
            r = self.post_tax(str(year)).get_json()
            self.assertEqual(r["summary"]["payroll_year"], year)
            self.assertEqual(r["summary"]["employee_contributions"], expected)
            self.assertEqual(r["summary"]["employer_contributions"], expected)
            self.assertEqual(r["summary"]["tax"], 54000) # PAYE unchanged
        self.assertEqual(self.post_tax("2026").get_json()["table"]["pension_valid_from"], "2025-01-01")
        self.assertEqual(self.post_tax("2027").get_json()["table"]["pension_valid_from"], "2027-01-01")
        self.assertEqual(self.post_tax("2024").status_code, 400)
        self.assertEqual(self.post_tax("2031").status_code, 400)
        self.assertEqual(self.post_tax("nonsense").status_code, 400)

    def test_current_year_uses_kigali_and_api_routes(self):
        for minute, year, amount in [(59, "2026", 18000), (0, "2027", 21000)]:
            utc = datetime(2026, 12, 31, 21 if minute else 22, minute, tzinfo=timezone.utc)
            with patch("taxes.datetime") as clock:
                clock.now.side_effect = lambda zone: utc.astimezone(zone)
                self.assertEqual(rw_current_year(), year)
                self.assertEqual(self.post_tax("current").get_json()["summary"]["employee_contributions"], amount)
                self.assertEqual(self.c.get("/api/v1/tax/RW?amount=300000").get_json()["summary"]["employee_contributions"], amount)
        r = self.c.get("/api/v1/tax/RW?amount=300000&payroll_year=2027").get_json()
        self.assertEqual(r["summary"]["employee_contributions"], 21000)

    def test_yearly_reverse_and_saved(self):
        a = self.post_tax("2027", amount=3600000, period="year").get_json()
        self.assertEqual(a["summary"]["employee_contributions"], 252000)
        target = self.post_tax("2027").get_json()["summary"]["net"]
        b = self.post_tax("2027", amount=target, amount_type="net").get_json()
        self.assertAlmostEqual(b["summary"]["gross"], 300000, places=2)
        r = self.api("/api/saved", {"kind":"tax-rw","inputs":{"amount":300000,"payroll_year":"2026"}}).get_json()
        self.assertTrue(r["ok"])
        page = self.c.get(f"/calculator/tax-rw?saved={r['id']}").get_data(as_text=True)
        self.assertIn('value="2026" selected', page)
        self.assertIn('name="payroll_year"', page)
        with self.store.connect() as con:
            con.execute("UPDATE saved SET inputs = ?, created_at = ?, updated_at = ? WHERE id = ?",
                        (json.dumps({"amount":300000}), "2026-12-15 08:00:00", "2026-12-15 08:00:00", r["id"]))
        legacy = self.c.get(f"/calculator/tax-rw?saved={r['id']}").get_data(as_text=True)
        self.assertIn('value="2026" selected', legacy)
        self.assertIn('value="2027" selected', self.c.get("/calculator/tax-rw?payroll_year=2027").get_data(as_text=True))

    def test_custom_table_and_other_countries_not_modified(self):
        table = self.store.tax_tables()["RW"]
        self.store.save_tax("RW", dict(table, contributions=[["RSSB pension", 9, 8, None, False]], valid_from="2027-01-01"), "test")
        r = self.post_tax("2027").get_json()
        self.assertEqual(r["summary"]["employee_contributions"], 27000)
        self.assertEqual(r["summary"]["employer_contributions"], 24000)
        self.assertTrue(r["table"]["pension_editor_managed"])
        self.assertEqual(self.post_tax("2026").status_code, 400)
        kenya = self.api("/api/calc/tax-ke", {"amount":100000,"payroll_year":"2027"}).get_json()
        self.assertNotIn("payroll_year", kenya["summary"])

    @skipUnless(shutil.which("node"), "Node required")
    def test_offline_old_table_and_new_table_parity(self):
        tt = self.c.get("/tax-tables.json").get_json()
        self.assertEqual(tt["tables"]["RW"]["pension_schedule"]["rates"]["2027"], 7)
        old = json.loads(json.dumps(tt))
        old["tables"]["RW"].pop("pension_schedule")
        cases = [{"amount":300000,"payroll_year":str(y)} for y in range(2025,2031)]
        cases.extend([{"amount":3600000,"period":"year","payroll_year":"2027"}, {"amount":225000,"amount_type":"net","payroll_year":"2027"}])
        script = """const oc=require(process.argv[1]); const x=JSON.parse(require('fs').readFileSync(0,'utf8')); oc.setTaxTables(x.tables); console.log(JSON.stringify(x.cases.map(d=>oc.calculate('tax-rw',d))));"""
        for tables in (tt, old):
            out = json.loads(subprocess.run(["node","-e",script,os.path.abspath("static/offline_calc.js")], input=json.dumps({"tables":tables,"cases":cases}), capture_output=True,text=True,check=True).stdout)
            for case, offline in zip(cases,out):
                online = self.api("/api/calc/tax-rw",case).get_json()
                self.assertEqual(online,offline,case)
        for utc, amount in [("2026-12-31T21:59:59Z",18000), ("2026-12-31T22:00:00Z",21000)]:
            script_at = "Date.now=()=>Date.parse(process.argv[2]);" + script
            offline = json.loads(subprocess.run(["node","-e",script_at,os.path.abspath("static/offline_calc.js"),utc], input=json.dumps({"tables":old,"cases":[{"amount":300000,"payroll_year":"current"}]}),capture_output=True,text=True,check=True).stdout)
            self.assertEqual(offline[0]["summary"]["employee_contributions"], amount)
        with self.c.get("/sw.js") as sw:
            self.assertIn("calcwise-1.6.2", sw.get_data(as_text=True))
