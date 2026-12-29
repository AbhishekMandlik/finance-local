import unittest

from candidates import extract, resolve
from routing_v2 import route


class CandidateTests(unittest.TestCase):
    def test_amount_and_mixed_duration(self):
        query = "I invest ₹0.06 lakh monthly in a SIP for 2 years and 9 months at 7.8% annual return."
        candidates = extract(query)
        self.assertEqual([item["value"] for item in candidates], [6000, 33, 7.8])
        self.assertEqual(candidates[0]["source"], "₹0.06 lakh")
        self.assertEqual(route(query),
                         {"action":"sip","monthly":6000,"annual_return":7.8,"months":33})

    def test_missing_return(self):
        self.assertEqual(route("Project a SIP of ₹5,000 per month for 17 months."),
                         {"action":"clarify","missing":["annual_return"]})

    def test_two_amounts(self):
        self.assertEqual(route("Monthly SIP of ₹5000 or ₹7000 for 24 months at 6% annually."),
                         {"action":"clarify","missing":["monthly"]})

    def test_cannot_invent_id_or_switch_field_type(self):
        candidates = extract("Monthly SIP ₹5000 for 24 months at 6%.")
        for selection in (
            {"action":"sip","monthly":"c9","months":"c2","annual_return":"c3"},
            {"action":"sip","monthly":"c3","months":"c2","annual_return":"c1"},
        ):
            with self.assertRaises(ValueError):
                resolve(selection,candidates)

    def test_non_inr_is_outside(self):
        self.assertEqual(route("SIP of USD 500 per month for 13 months at 6%."),
                         {"action":"outside"})


if __name__ == "__main__":
    unittest.main()
