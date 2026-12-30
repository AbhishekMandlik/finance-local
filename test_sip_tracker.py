import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

import sip_tracker as tracker
from finance_chat import tracker_messages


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
        result = tracker.valuation(rows, navs, tracker.nav_download_status("downloaded"))
        self.assertEqual(result["invested"], 10000)
        self.assertEqual(result["schemes"][0]["value"], 5350)
        self.assertAlmostEqual(result["schemes"][0]["xirr"], 0.07)
        self.assertNotIn("value", result)
        self.assertNotIn("xirr", result)
        self.assertNotIn("gain_inr", result)
        self.assertNotIn("simple_gain_percent", result)
        self.assertEqual(result["schemes"][0]["gain_inr"], 350)
        self.assertEqual(result["schemes"][0]["simple_gain_percent"], 7)
        self.assertEqual(result["schemes"][1]["gain_inr"], -100)
        self.assertEqual(result["schemes"][1]["simple_gain_percent"], -2)

    def test_demo_aggregate_gain_is_reported_in_rupees_and_percentage_points(self):
        result = tracker.report(demo=True)
        self.assertEqual(result["gain_inr"], 1588.75)
        self.assertEqual(result["simple_gain_percent"], 10.59)
        self.assertNotEqual(result["simple_gain_percent"], result["xirr"] * 100)


    def test_tracker_prompt_uses_current_nav_and_bounded_chat_without_ledger(self):
        report = {"invested": 15000, "value": 15200, "nav_date": "2026-01-08", "xirr": .031,
                  "gain_inr": 200, "simple_gain_percent": 1.33,
                  "nav_status": "Cached AMFI download", "transactions": [{"amount": 15000}]}
        history = [{"question": f"Question {index}", "reply": f"Reply {index}"} for index in range(4)]
        messages = tracker_messages("Could the value have changed?", report, history)
        data = json.loads(messages[-1]["content"])
        self.assertEqual(data["tracker"]["nav_status"], report["nav_status"])
        self.assertEqual(data["tracker"]["annualized_xirr_percent"], 3.1)
        self.assertEqual(data["tracker"]["gain_inr"], "₹200.00")
        self.assertEqual(data["tracker"]["simple_gain_percent"], 1.33)
        self.assertEqual(data["earlier_chat"], history[-2:])
        self.assertNotIn("transactions", data["tracker"])


    def test_nav_older_than_share_purchase_withholds_valuation(self):
        rows = [{"date": "2026-12-12", "scheme_code": "900001", "amount": "20300", "units": "100"}]
        navs = tracker.parse_nav("900001;-;-;Example A;203.00;11-Dec-2026")
        report = tracker.valuation(rows, navs, tracker.nav_download_status("downloaded"))
        issue = report["valuation_issue"]
        self.assertEqual(issue["code"], "nav_before_purchase")
        self.assertEqual(issue["nav_date"], "2026-12-11")
        self.assertEqual(issue["latest_purchase_date"], "2026-12-12")
        self.assertEqual(report["schemes"][0]["valuation_issue"], issue)
        for key in ("value", "gain_inr", "xirr"):
            self.assertNotIn(key, report)
        evidence = json.loads(tracker_messages("Why no value?", report)[-1]["content"])["tracker"]
        self.assertEqual(evidence["valuation_issue"], issue)

    def test_same_day_has_valuation_and_zero_gain_but_no_xirr(self):
        rows = [{"date": "2026-11-30", "scheme_code": "900001", "amount": "1600", "units": "100"}]
        navs = tracker.parse_nav("900001;-;-;Example A;16;30-Nov-2026")
        report = tracker.valuation(rows, navs, tracker.nav_download_status("downloaded"))
        self.assertEqual(report["value"], 1600)
        self.assertEqual(report["gain_inr"], 0)
        self.assertIsNone(report["xirr"])
        self.assertEqual(report["xirr_issue"]["code"], "no_elapsed_time")
        evidence = json.loads(tracker_messages("Why no XIRR?", report)[-1]["content"])["tracker"]
        self.assertEqual(evidence["xirr_issue"], report["xirr_issue"])
        self.assertNotIn("annualized_xirr_percent", evidence)

    def test_unchanged_value_after_elapsed_time_has_a_real_zero_xirr(self):
        rows = [{"date": "2025-11-30", "scheme_code": "900001", "amount": "1600", "units": "100"}]
        navs = tracker.parse_nav("900001;-;-;Example A;16;30-Nov-2026")
        report = tracker.valuation(rows, navs, tracker.nav_download_status("downloaded"))
        self.assertEqual(report["xirr"], 0)
        self.assertNotIn("xirr_issue", report)

    def test_completed_nav_download_can_be_missing_a_portfolio_scheme(self):
        raw = b"900001;-;-;Example A;16;30-Nov-2026"
        rows = [{"date": "2026-11-28", "scheme_code": "900002", "amount": "1000", "units": "100"}]
        with TemporaryDirectory() as directory:
            response = MagicMock()
            response.__enter__.return_value.read.return_value = raw
            with patch.object(tracker, "NAV_CACHE", Path(directory) / "nav.txt"), patch.object(
                tracker, "urlopen", return_value=response
            ):
                navs, status = tracker.latest_nav(refresh=True)
                self.assertEqual(status["code"], "downloaded")
                self.assertFalse(status["pending"])
                report = tracker.valuation(rows, navs, status)
                self.assertEqual(report["valuation_issue"]["code"], "nav_missing")
                self.assertNotIn("value", report)
                self.assertIn("download completed", report["valuation_issue"]["message"])
                evidence = json.loads(tracker_messages("Did my login fail?", report)[-1]["content"])["tracker"]
                self.assertEqual(evidence["nav_download"], status)
                self.assertEqual(tracker.latest_nav()[1]["code"], "cache_used")
                with patch.object(tracker, "urlopen", side_effect=OSError("offline")):
                    self.assertEqual(tracker.latest_nav(refresh=True)[1]["code"], "failed_using_cache")
                    tracker.NAV_CACHE.unlink()
                    self.assertEqual(tracker.latest_nav(refresh=True)[1]["code"], "failed_no_cache")


    def test_xirr_timing_explanation_preserves_difference_from_simple_gain(self):
        text = tracker.tracker_explanation(
            "If most of my money went in last week, can the gain percentage and XIRR tell different stories?"
        )
        self.assertIn("less time invested", text)
        self.assertIn("amount and date of each contribution", text)
        self.assertIn("without using their dates", text)

    def test_tracker_bank_payout_explanation_is_separate_from_dated_value(self):
        text = tracker.tracker_explanation(
            "I need to reconcile the amount in my bank statement with this screen after a sale. Is the tracker figure the payout?"
        )
        self.assertIn("displayed NAV date", text)
        self.assertIn("NAV applicable to the sale", text)
        self.assertIn("deductions", text)
        self.assertIsNone(tracker.tracker_explanation("What is my bank account balance?"))
        self.assertIsNone(tracker.tracker_explanation("What is my XIRR?"))


    def test_login_explanation_reports_missing_nav_without_guessing_about_login(self):
        question = "Did my login fail? I can see money invested but not the amount it is now worth."
        status = tracker.nav_download_status("downloaded")
        rows = [{"date": "2026-11-28", "scheme_code": "900002", "amount": "1000", "units": "100"}]
        report = tracker.valuation(rows, {}, status)
        message = tracker.tracker_explanation(question, report)
        self.assertIn("hasn't checked your login status", message)
        self.assertIn("download completed", message)
        self.assertIn("no usable NAV", message)
        self.assertEqual(
            tracker.tracker_explanation("Did my tracker login fail?", {}),
            "The SIP tracker hasn't checked your login status.",
        )
        self.assertFalse(tracker.tracker_login_question("Did my email login fail?"))


    def test_actual_latest_purchase_and_zero_xirr_use_dated_ledger(self):
        rows = [
            {"date": "2025-01-02", "scheme_code": "900001", "amount": "200", "units": "10"},
            {"date": "2026-03-04", "scheme_code": "900001", "amount": "300", "units": "15"},
        ]
        navs = tracker.parse_nav("900001;-;-;Example A;20;10-Dec-2026")
        report = tracker.valuation(rows, navs, tracker.nav_download_status("downloaded"))
        latest = tracker.tracker_explanation("Show my portfolio and the most recent contribution", report)
        self.assertIn("₹300.00 on 2026-03-04", latest)
        self.assertIn("calculated a 0% annualized XIRR",
                      tracker.tracker_explanation("Is XIRR zero here?", report))
        self.assertIn("does not contain the earlier NAV",
                      tracker.tracker_explanation("Did NAV growth equal my XIRR?", report))


    def test_tracker_explains_visible_ledger_entry_without_nav(self):
        rows = [{"date": "2026-01-01", "scheme_code": "900001", "amount": "4000", "units": "100"}]
        report = tracker.valuation(rows, {}, tracker.nav_download_status("failed_no_cache"))
        text = tracker.tracker_explanation("Why is my fund still listed with no valuation?", report)
        self.assertIn("purchase is recorded in your ledger", text)
        self.assertIn("no usable NAV for that scheme", text)

    def test_redemption_nav_and_projection_assumptions_are_explicit(self):
        redemption = tracker.tracker_explanation("Which NAV applies if I redeem?")
        self.assertIn("valid request", redemption)
        self.assertIn("cut-off", redemption)
        projection = tracker.tracker_explanation("Can I use my positive XIRR as my exact return next year?")
        self.assertIn("separately chosen assumed annual return", projection)


    def test_same_day_positive_gain_does_not_become_zero_when_explaining_blank_xirr(self):
        rows = [{"date": "2026-12-04", "scheme_code": "910003", "amount": "5100", "units": "100"}]
        navs = tracker.parse_nav("910003;-;-;Example;52;04-Dec-2026")
        report = tracker.valuation(rows, navs, tracker.nav_download_status("downloaded"))
        reply = tracker.tracker_explanation("Can I have a gain above zero when XIRR is blank?", report)
        self.assertIn("₹100.00", reply)
        self.assertIn("no time has elapsed", reply)

    def test_tracker_recognizes_sign_out_and_plural_xirr_questions(self):
        self.assertTrue(tracker.tracker_login_question("Was I signed out of the portfolio tracker?"))
        self.assertTrue(tracker.tracker_login_question("Was I logged out of the tracker?"))
        self.assertIn("amount and date", tracker.tracker_explanation("Can simple gain match when their XIRRs differ?"))
