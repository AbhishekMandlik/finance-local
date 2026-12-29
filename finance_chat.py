"""Grounded local answers for finance questions outside the calculator path."""
import json
import re
from pathlib import Path

from ambiguity_screen import encode_label, render_prompt
from ambiguity_rules import OTHER, UNDECIDED
from candidates import TYPES, extract, required_guard, resolve
from engine import MODEL, execute, parse

ADAPTER = Path(__file__).resolve().parent / "artifacts" / "finance-chat-adapter"
SYSTEM = (
    "You are Finance Local, an assistant for personal finance in India. Answer the question "
    "directly in plain language, usually in one or two short paragraphs. Use the reference "
    "notes when relevant. Explain risks and tradeoffs. Treat user-supplied figures as assumptions. "
    "You have no live prices, filings or rates. Ask for missing facts when needed. "
    "Do not invent current figures, guarantee returns or issue buy or sell commands."
)
REFERENCES = (
    (r"\b(?:bonds?|coupons?|yield|ytm|duration)\b", "SEBI Investor · Understanding bonds",
     "https://investor.sebi.gov.in/understanding_bonds.html",
     "A fixed coupon is based on face value. Current yield is annual coupon cash divided by market price. "
     "Yield to maturity accounts for purchase price, future coupons and redemption under its assumptions. "
     "Fixed-rate bond prices generally fall when market yields rise. Credit, liquidity and call risk matter."),
    (r"\b(?:stocks?|shares?|p/e|eps|roce|roe|cash\s*flow|promoter|valuation)\b",
     "SEBI Investor · Investment due diligence", "https://investor.sebi.gov.in/due_diligence.html",
     "P/E compares price with earnings per share. A low P/E can reflect weak earnings prospects. "
     "Compare similar companies and review multiple periods of operating cash flow, debt, profit and margins. "
     "Use filings for the dates and definitions of metrics."),
    (r"\b(?:sips?|systematic investment plan)\b", "SEBI Investor · SIP calculator",
     "https://investor.sebi.gov.in/calculators/sip_calculator.html",
     "A systematic investment plan contributes a fixed amount at regular intervals. "
     "A projection depends on amount, time and assumed return. Actual returns vary, and losses are possible."),
)
CONCEPT = re.compile(
    r"\b(?:what (?:is|are|does|do)|how does|why|explain|meaning of|difference between|guarantee)\b",
    re.I,
)
CALCULATION = re.compile(r"\b(?:calculate|project|projection|estimate|how much|grow to|worth after)\b", re.I)


MONTHLY = re.compile(r"\b(?:monthly|per month|every month|each month|sips?)\b", re.I)
TOOL_INSTRUCTION = (
    "Choose the next action for the finance question. "
    "A means run the sip_projection calculator for a requested numerical projection "
    "with fixed monthly INR contributions. B means answer directly when the user "
    "only wants a definition, explanation, or live data. If the user asks for both an explanation and a monthly projection, choose A. Respond with A or B."
)


def projection_inputs(question):
    if (
        not MONTHLY.search(question) or required_guard(question)
        or OTHER.search(question) or UNDECIDED.search(question)
    ):
        return None
    candidates = extract(question)
    if any(sum(c["kind"] == kind for c in candidates) != 1 for kind in TYPES.values()):
        return None
    return candidates


def reference_notes(question):
    return [entry[1:] for entry in REFERENCES if re.search(entry[0], question, re.I)]


def messages_for(question):
    notes = "\n".join(note for _, _, note in reference_notes(question))
    return [
        {"role": "system", "content": SYSTEM + ("\n\nReference notes:\n" + notes if notes else "")},
        {"role": "user", "content": question},
    ]


def asks_for_explanation(question):
    return bool(CONCEPT.search(question) and not CALCULATION.search(question))


class FinanceChat:
    def __init__(self, adapter=ADAPTER, model_id=MODEL):
        from mlx_lm import load

        self.model, self.tokenizer = load(model_id, adapter_path=str(adapter) if adapter else None)

    def generate(self, messages, max_tokens):
        from mlx_lm import generate

        prompt = render_prompt(self.tokenizer, messages)
        tokens = self.tokenizer.encode(prompt, add_special_tokens=False)
        return generate(self.model, self.tokenizer, prompt=tokens, max_tokens=max_tokens).strip()

    def try_projection(self, question, candidates):
        import mlx.core as mx

        prompt = render_prompt(self.tokenizer, [
            {"role": "system", "content": TOOL_INSTRUCTION},
            {"role": "user", "content": question},
        ])
        tokens = self.tokenizer.encode(prompt, add_special_tokens=False)
        tool_token, answer_token = [
            encode_label(self.tokenizer, prompt, label, tokens)[-1] for label in ("A", "B")
        ]
        logits = self.model(mx.array([tokens]))[0, -1]
        explicit_request = re.search(
            r"\b(?:and|also|please)\s+(?:calculate|project|estimate)\b", question, re.I
        )
        if logits[tool_token].item() <= logits[answer_token].item() and not explicit_request:
            return None

        selection = {"action": "sip"}
        for field, kind in TYPES.items():
            selection[field] = next(c["id"] for c in candidates if c["kind"] == kind)
        try:
            route = resolve(selection, candidates)
            return execute(parse(json.dumps(route)))
        except (ValueError, TypeError, KeyError):
            return None

    def explain_tracker(self, question, report):
        evidence = {key: report[key] for key in ("invested", "value", "nav_date", "note") if key in report}
        if report.get("xirr") is not None:
            evidence["annualized_xirr_percent"] = round(report["xirr"] * 100, 2)
        response = self.generate([
            {"role": "system", "content": SYSTEM + " Explain this personal SIP tracker result in two "
             "short sentences. The app displays the exact figures. XIRR is annualized, and does not "
             "predict future returns. If a combined value is missing, explain why. Do not give a forecast."},
            {"role": "user", "content": json.dumps({"question": question, "tracker": evidence})},
        ], 140)
        if not response:
            raise RuntimeError("Empty tracker explanation.")
        return response

    def answer(self, question, projection=None, recent_chat=()):
        messages = messages_for(question)
        if projection is not None:
            messages[0]["content"] += (
                "\n\nThe server already ran sip_projection. Explain what the result means "
                "and address the rest of the question. Do not restate numeric results; "
                "the app displays the exact figures separately. Calculator output: "
                + json.dumps(projection, ensure_ascii=False)
            )
        else:
            messages[0]["content"] += (
                "\n\nIf asked for a SIP projection without calculator results, ask for "
                "any missing inputs or direct the user to the calculator. Do not estimate it yourself."
            )
        if recent_chat:
            messages[0]["content"] += (
                "\n\nUse earlier turns to resolve references in the current question. "
                "Earlier replies can be mistaken. Use the current question and supplied tool results "
                "for numbers, and say when a fresh calculation or data is needed."
            )
            history = []
            for turn in recent_chat:
                history.extend([
                    {"role": "user", "content": turn["question"]},
                    {"role": "assistant", "content": turn["reply"]},
                ])
            messages[1:1] = history
        answer = self.generate(messages, 320)
        if not answer:
            raise RuntimeError("The model returned an empty answer.")
        references = reference_notes(question)
        stock_reference = any("due diligence" in title for title, _, _ in references)
        if stock_reference and re.search(r"\b(?:what|how)\b.*\b(?:check|look at|investigate)\b", question, re.I):
            answer += (
                "\n\nIn the filings, compare operating cash flow with reported profit. "
                "Check whether receivables or inventory are absorbing cash, and review "
                "debt maturities and interest costs. Compare P/E with similar businesses "
                "using earnings from the same period."
            )
        return {
            "action": "answer",
            "message": answer,
            **({"calculation": projection} if projection is not None else {}),
            "references": [{"title": title, "url": url} for title, url, _ in references],
        }
