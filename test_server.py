import io
import json
import unittest
from email.message import Message
from unittest.mock import Mock

from server import Handler, PORT


class SipClarificationTests(unittest.TestCase):
    def ask(self, question):
        body = json.dumps({"question": question}).encode()
        handler = Handler.__new__(Handler)
        handler.path = "/api/ask"
        handler.headers = Message()
        handler.headers["Host"] = f"localhost:{PORT}"
        handler.headers["Content-Type"] = "application/json"
        handler.headers["Content-Length"] = str(len(body))
        handler.rfile = io.BytesIO(body)
        handler.deliver = Mock()

        handler.do_POST()
        handler.deliver.assert_called_once()
        status, response = handler.deliver.call_args.args
        self.assertEqual(status, 200)
        self.assertEqual(set(response), {"action", "message"})
        self.assertEqual(response["action"], "clarify")
        return response["message"]

    def test_undecided_amounts_ask_for_the_users_contribution(self):
        questions = (
            "My partner's monthly SIP is ₹7,600. Mine is not set yet. "
            "Assume 7% annual return and 36 months.",
            "A friend contributes ₹2,850. I can't tell what my own monthly amount "
            "will be. I want a 48-month SIP at 8%.",
        )
        for question in questions:
            with self.subTest(question=question):
                self.assertIn("monthly amount", self.ask(question))

    def test_linked_amounts_ask_for_one_complete_scenario(self):
        question = (
            "Compare two linked SIP scenarios: ₹4,225 each month for 30 months at 7%, "
            "₹5,225 each month for 42 months at 8%."
        )
        self.assertIn("one complete SIP scenario", self.ask(question))


class ConversationContextTests(unittest.TestCase):
    def test_answer_receives_recent_messages_before_current_question(self):
        from finance_chat import FinanceChat

        chat = FinanceChat.__new__(FinanceChat)
        chat.generate = Mock(return_value="An explanation.")
        question = "What did we call the example?"
        earlier = {"question": "Call the bond example Banyan.", "reply": "Banyan is the example."}
        chat.answer(question, recent_chat=[earlier])
        messages = chat.generate.call_args.args[0]
        self.assertEqual(messages[1:], [
            {"role": "user", "content": earlier["question"]},
            {"role": "assistant", "content": earlier["reply"]},
            {"role": "user", "content": question},
        ])


    def test_contextual_tracker_followup_keeps_its_route(self):
        from server import tracker_followup

        history = [{"question": "What is its value?", "reply": "The dated value is available.", "action": "sip_tracker"}]
        self.assertTrue(tracker_followup("How much of that is profit in rupees?", history))
        self.assertTrue(tracker_followup("What was the amount of the latest contribution?", history))
        self.assertTrue(tracker_followup("Does that show how the fund itself performed?", history))
        self.assertTrue(tracker_followup("Can I use that as next year's percentage?", history))
        self.assertFalse(tracker_followup("Does that bond have a fixed coupon return?", history))
        self.assertFalse(tracker_followup("How much of that is profit in rupees?", []))


class ToolEvidenceTests(unittest.TestCase):
    def test_projection_switch_uses_current_amount_and_rate(self):
        from server import explicit_projection

        question = (
            "Switch to a new scenario: calculate ₹3,450 monthly for 6 years at 8% annual. "
            "Ignore the tracker XIRR."
        )
        self.assertEqual(explicit_projection(question), {
            "action": "sip", "monthly": 3450, "annual_return": 8, "months": 72,
        })
        self.assertIsNone(explicit_projection("Calculate ₹3,450 monthly for 6 years at 8% or ₹4,000."))
        self.assertIsNone(explicit_projection("Calculate ₹3,450 monthly with my old rate."))

    def test_currency_check_accepts_displayed_money_and_rejects_old_numbers(self):
        from finance_chat import unsupported_rupees

        self.assertEqual(unsupported_rupees(
            "Old ₹9,999; current 11,500 INR; loss Rs. 2,250.00; user ₹300.",
            "Value ₹11,500.00, gain ₹-2,250.00", "My fee was ₹300."
        ), {9999})

    def test_tracker_uses_card_when_model_gives_an_unsupported_amount(self):
        from unittest.mock import patch
        from server import tracker_answer
        from sip_tracker import report

        demo = report(demo=True)
        model = Mock()
        model.explain_tracker.return_value = "The value is ₹12,345.00."
        with patch("server.sip_tracker.report", return_value=demo), patch("server.chat", model):
            answer = tracker_answer("What does my portfolio show?")
        self.assertTrue(answer["explanation_suppressed"])
        self.assertNotIn("12,345", answer["message"])
        self.assertEqual(answer["value"], 16588.75)
