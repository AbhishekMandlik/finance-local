import unittest

from engine import execute, parse


class EngineTests(unittest.TestCase):
    def test_sip_zero(self):
        self.assertEqual(execute(parse('{"action":"sip","monthly":5000,"annual_return":0,"months":12}'))["projected_value"], 60000)

    def test_sip_positive(self):
        output = execute(parse('{"action":"sip","monthly":5000,"annual_return":12,"months":120}'))
        self.assertAlmostEqual(output["projected_value"], 1109650.21, places=2)
        self.assertEqual(output["total_contributed"], 600000)

    def test_negative_return(self):
        output = execute(parse('{"action":"sip","monthly":5000,"annual_return":-10,"months":12}'))
        self.assertLess(output["projected_value"], output["total_contributed"])

    def test_bad_inputs(self):
        for invalid in (
            '{"action":"sip","monthly":5000,"annual_return":8,"months":12.5}',
            '{"action":"sip","monthly":5000,"annual_return":NaN,"months":12}',
            '{"action":"sip","monthly":0,"annual_return":8,"months":12}',
            '{"action":"sip","monthly":5000,"monthly":6000,"annual_return":8,"months":12}',
        ):
            with self.assertRaises(ValueError):
                parse(invalid)

    def test_early_repayment(self):
        fixed = {"principal":100000, "annual_rate":12, "months":12, "fee":999, "extra":0}
        extended = {**fixed, "extra":5000}
        first, second = execute({"action":"calculate","offers":[fixed, extended]})["offers"]
        self.assertLess(second["result"]["payoff_months"], first["result"]["payoff_months"])
        self.assertLess(second["result"]["interest"], first["result"]["interest"])


if __name__ == "__main__":
    unittest.main()
