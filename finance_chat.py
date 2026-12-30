"""Grounded local answers for finance questions outside the calculator path."""
import json
import re
from decimal import Decimal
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


TRACKER_SYSTEM = """You explain Finance Local's mutual fund tracker in India.
Answer the user's actual question in two to four plain sentences. Use the current tracker report as the evidence for this portfolio; earlier chat only helps resolve what the user is referring to. The ledger records purchases still held, and figures are in INR. The UI already shows the exact numbers. Repeat a figure only if it helps answer the question, and preserve its unit, sign and date.
Invested is the recorded contributions. Value is units times the published NAV on the stated date, rather than a live sale quote. XIRR is an annualized money-weighted historical return based on dated contributions and ending value. Gain in rupees is value minus invested amount. Simple gain percent is that gain relative to the invested amount, with no annualization. Keep these measures distinct. Python already calculated gain_inr and simple_gain_percent; explain those fields without calculating or estimating replacement figures. The simple_gain_percent field is already a percentage, so 4.40 means 4.40%.
Treat valuation_issue and xirr_issue as authoritative Python results. If present, explain the relevant reason and preserve the unavailable status. When the NAV predates a purchase, no value for that purchase can use that NAV; say that a NAV on or after the purchase is needed. A blank XIRR on a same-day purchase and valuation means no elapsed time; do not call it 0% even if the simple gain is zero. If other figures are missing, say they are unavailable. Use nav_download as the authoritative download status. A completed download can lack a usable NAV for one scheme. When pending is false, do not say a download is pending. A missing valuation does not establish anything about login status; do not speculate about login. A NAV date is the valuation date; the report does not give a download timestamp. Holdings and gains in this ledger are unrealized; it contains purchases and does not record redemption proceeds. Scheme metrics only describe their respective scheme. If asked about payments on the latest day, use the ledger's latest_day_total; dates without times cannot order same-day payments. Portfolio XIRR uses the combined dated cash flows and a comparable ending value. A fund's NAV change or market performance needs separate price history. The tracker does not estimate redemption costs, taxes, or future returns. Do not invent values, causes of performance or missing dates, or recommend a trade."""


MONEY_NUMBER = r"[+−-]?\s*\d[\d,]*(?:\.\d+)?"
RUPEE_AMOUNTS = re.compile(
    rf"(?:₹|\bRs\.?|\bINR)\s*({MONEY_NUMBER})|(?<![\w.,])({MONEY_NUMBER})\s*(?:INR\b|rupees?\b)",
    re.I,
)


def rupee_amounts(text):
    return {
        abs(Decimal(re.sub(r"[,\s]", "", first or second).replace("−", "-")))
        for first, second in RUPEE_AMOUNTS.findall(text)
    }


def unsupported_rupees(reply, tool_text, user_text):
    return rupee_amounts(reply) - rupee_amounts(tool_text) - rupee_amounts(user_text)


def mark_rupees(facts):
    result = dict(facts)
    for key in ("invested", "value", "gain_inr", "latest_day_total", "monthly",
                "total_contributed", "projected_value", "projected_gain_or_loss"):
        if key in result and result[key] is not None:
            result[key] = f"₹{result[key]:,.2f}"
    if "nav" in result:
        result["nav"] = f"₹{result['nav']}"
    if "latest_day_amounts" in result:
        result["latest_day_amounts"] = [f"₹{amount:,.2f}" for amount in result["latest_day_amounts"]]
    return result


def tracker_facts(report):
    fields = (
        "invested", "value", "gain_inr", "simple_gain_percent", "nav_date", "note",
        "nav_status", "valuation_issue", "xirr_issue", "nav_download", "contribution_summary",
    )
    evidence = {key: report[key] for key in fields if key in report}
    if report.get("xirr") is not None:
        evidence["annualized_xirr_percent"] = round(report["xirr"] * 100, 2)
    if "schemes" in report:
        evidence["schemes"] = [
            {**{key: scheme[key] for key in (
                "name", "scheme_code", "units", "nav", "invested", "value", "gain_inr",
                "simple_gain_percent", "nav_date", "valuation_issue", "xirr_issue",
            ) if key in scheme},
             "annualized_xirr_percent": round(scheme["xirr"] * 100, 2) if scheme.get("xirr") is not None else None}
            for scheme in report["schemes"]
        ]
    if "contribution_summary" in evidence:
        evidence["contribution_summary"] = mark_rupees(evidence["contribution_summary"])
    if "schemes" in evidence:
        evidence["schemes"] = [mark_rupees(scheme) for scheme in evidence["schemes"]]
    return mark_rupees(evidence)


def tracker_messages(question, report, recent_chat=()):
    evidence = tracker_facts(report)
    history = [
        {key: turn[key][:500] for key in ("question", "reply")}
        for turn in recent_chat[-2:]
    ]
    payload = {"question": question, "tracker": evidence}
    if history:
        payload["earlier_chat"] = history
    return [
        {"role": "system", "content": TRACKER_SYSTEM},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def answer_messages(question, projection=None, recent_chat=()):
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
    return messages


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

    def explain_tracker(self, question, report, recent_chat=()):
        response = self.generate(tracker_messages(question, report, recent_chat), 140)
        if not response:
            raise RuntimeError("Empty tracker explanation.")
        return response

    def answer(self, question, projection=None, recent_chat=()):
        messages = answer_messages(question, projection, recent_chat)
        answer = self.generate(messages, 320)
        if not answer:
            raise RuntimeError("The model returned an empty answer.")
        suppressed = False
        if projection is not None:
            tool_text = json.dumps(mark_rupees(projection), ensure_ascii=False)
            tool_text += " " + json.dumps(mark_rupees(projection["inputs"]), ensure_ascii=False)
            if unsupported_rupees(answer, tool_text, question):
                answer = "See the Python calculator result below."
                suppressed = True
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
            **({"explanation_suppressed": True} if suppressed else {}),
            **({"calculation": projection} if projection is not None else {}),
            "references": [{"title": title, "url": url} for title, url, _ in references],
        }
