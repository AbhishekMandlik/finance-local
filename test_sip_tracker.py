from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import sip_tracker as tracker


class SipTrackerTests(TestCase):
    def test_xirr_matches_published_excel_workbook_example(self):
        # https://support.microsoft.com/en-us/excel/functions/xirr-function
        rows = [
            ("2008-01-01", -10000), ("2008-03-01", 2750), ("2008-10-30", 4250),
            ("2009-02-15", 3250), ("2009-04-01", 2750),
        ]
        self.assertAlmostEqual(
            tracker.xirr([(date.fromisoformat(day), value) for day, value in rows]),
            0.373362535, places=8,
        )

    def test_csv_import_preserves_transactions_and_skips_exact_duplicates(self):
        rows = tracker.parse_csv("date,scheme_code,amount,units\n2025-01-01,900001,5000,100\n")
        with TemporaryDirectory() as directory, patch.object(tracker, "LEDGER", Path(directory) / "ledger.sqlite"):
            self.assertEqual(tracker.record(rows), 1)
            self.assertEqual(tracker.record(rows), 0)
            saved = tracker.purchases()
            self.assertEqual(saved[0]["units"], "100")
            tracker.delete_purchase(saved[0]["id"])
            self.assertFalse(tracker.purchases())

    def test_nav_valuation_requires_same_date_for_aggregate(self):
        navs = tracker.parse_nav(
            "900001;-;-;Example A;52.50;13-Jan-2026\n"
            "900001;-;-;Example A;53.50;14-Jan-2026\n"
            "900002;-;-;Example B;Direct Plan;Growth;49;13-Jan-2026"
        )
        rows = [
            {"date": "2025-01-14", "scheme_code": code, "amount": "5000", "units": "100"}
            for code in ("900001", "900002")
        ]
        result = tracker.valuation(rows, navs, "")
        self.assertEqual(result["invested"], 10000)
        self.assertEqual(result["schemes"][0]["value"], 5350)
        self.assertAlmostEqual(result["schemes"][0]["xirr"], 0.07)
        self.assertNotIn("value", result)
        self.assertNotIn("xirr", result)
