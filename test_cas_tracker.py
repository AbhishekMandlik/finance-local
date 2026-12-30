import base64
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cas_tracker


class StatementTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("casparser"), "optional PDF parser not installed")
    def test_fictional_pdf_preview_confirm_and_clear(self):
        pdf = Path(__file__).with_name("fixtures").joinpath("example-cams-cas.pdf").read_bytes()
        with tempfile.TemporaryDirectory() as temporary:
            ledger = Path(temporary) / "ledger.sqlite3"
            with patch("sip_tracker.LEDGER", ledger), patch.object(cas_tracker, "PREVIEW", None):
                result = cas_tracker.operation({
                    "operation": "preview", "pdf": base64.b64encode(pdf).decode(),
                })
                self.assertFalse(ledger.exists())
                preview = result["preview"]
                self.assertEqual(preview["value"], 21875)
                self.assertEqual(preview["invested"], 20000)
                self.assertEqual(preview["withdrawn"], 3100)
                self.assertEqual(preview["valuation_date"], "2026-12-01")
                self.assertEqual(preview["warnings"], [])
                growth = 1 + preview["xirr"]
                self.assertAlmostEqual(-20000 + 3100 / growth ** (182 / 365) + 21875 / growth, 0, places=5)
                with self.assertRaises(ValueError):
                    cas_tracker.operation({"operation": "confirm", "token": "incorrect"})
                self.assertFalse(ledger.exists())
                saved = cas_tracker.operation({"operation": "confirm", "token": result["token"]})
                self.assertEqual(saved["portfolio"], cas_tracker.operation({"operation": "view"})["portfolio"])
                for private in [b"fictional@example.invalid", b"Fictional Address", b"99999999", b"%PDF-"]:
                    self.assertNotIn(private, ledger.read_bytes())
                cas_tracker.operation({"operation": "clear"})
                self.assertIsNone(cas_tracker.operation({"operation": "view"})["portfolio"])

    def test_identifiers_embedded_in_parser_output_are_omitted(self):
        labels = [
            "Example Equity ABCDE1234F",
            "Example Equity fictional@example.invalid",
            "Example Equity +91 99999 11111",
            "Example Equity 12345 / 678",
        ]
        schemes = [{
            "scheme": label, "isin": "ABCDE1234F", "open": "0", "close": "0",
            "transactions": [{
                "date": "2025-12-01", "type": "MISC", "description": label,
                "amount": None, "units": None,
            }],
        } for label in labels]
        result = cas_tracker.normalized_statement({
            "file_type": "CAMS", "cas_type": "DETAILED",
            "statement_period": {"from": "2025-12-01", "to": "2026-12-01"},
            "investor_info": {"email": "fictional@example.invalid", "mobile": "9999911111"},
            "folios": [{"folio": "12345/678", "PAN": "ABCDE1234F", "schemes": schemes}],
        })
        for fund in result["funds"]:
            self.assertEqual(fund["name"], "Scheme name withheld")
            self.assertIsNone(fund["isin"])
            self.assertNotIn("description", fund["transactions"][0])
        for label in labels:
            self.assertNotIn(label, repr(result))

    def test_switches_are_internal_and_missing_valuation_is_withheld(self):
        statement = cas_tracker.demo_statement()
        dashboard = cas_tracker.dashboard(statement)
        self.assertEqual((dashboard["invested"], dashboard["withdrawn"], dashboard["value"]), (26000, 3100, 28450))
        self.assertIsNotNone(dashboard["xirr"])
        audit = dashboard["calculation"]
        self.assertEqual(audit["reasons"], [])
        self.assertEqual({row["type"] for row in audit["excluded"]}, {"SWITCH_IN", "SWITCH_OUT"})
        self.assertEqual(audit["inputs"][-1], {
            "date": dashboard["valuation_date"], "type": "TERMINAL_VALUE", "amount": "28450",
        })
        self.assertTrue(all(row["type"] not in cas_tracker.SWITCHES for row in audit["inputs"]))
        statement["funds"][0]["stated_value"] = "0"
        incomplete = cas_tracker.dashboard(statement)
        self.assertIsNone(incomplete["value"])
        self.assertIsNone(incomplete["xirr"])
        self.assertTrue(incomplete["calculation"]["reasons"])
        self.assertFalse(any(row["type"] == "TERMINAL_VALUE" for row in incomplete["calculation"]["inputs"]))

    def test_index_comparison_replays_only_external_flows(self):
        portfolio = cas_tracker.dashboard(cas_tracker.demo_statement())
        navs = cas_tracker.read_benchmark_navs(cas_tracker.DEMO_NAV_CSV)
        result = cas_tracker.benchmark_comparison(portfolio, navs)
        self.assertEqual(result["valuation_date"], "2026-12-01")
        self.assertEqual(result["actual_value"], 28450)
        self.assertAlmostEqual(result["index_value"], (20000/100 + 6000/104 - 3100/108)*115, places=2)
        self.assertAlmostEqual(result["index_xirr"], 0.14996344, places=6)
        self.assertEqual([row["type"] for row in result["rows"]], ["PURCHASE_SIP", "PURCHASE", "REDEMPTION"])
        del navs["2026-04-01"]
        missing = cas_tracker.benchmark_comparison(portfolio, navs)
        self.assertEqual(missing["details"], ["2026-04-01"])
        navs["2026-04-01"] = cas_tracker.Decimal("1")
        insufficient = cas_tracker.benchmark_comparison(portfolio, navs)
        self.assertIn("withdrawal", insufficient["reason"])
        self.assertNotIn("index_value", insufficient)

    def test_index_csv_rejects_duplicate_dates_and_nonpositive_navs(self):
        for csv in ("date,nav\n2025-01-01,0", "date,nav\n2025-01-01,2\n2025-01-01,3"):
            with self.assertRaises(ValueError):
                cas_tracker.read_benchmark_navs(csv)
