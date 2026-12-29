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
