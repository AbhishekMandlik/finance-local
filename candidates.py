"""Extract source-backed SIP inputs and validate candidate selections."""
import json
import re
from decimal import Decimal

NUMBER = r"(?:\d[\d,]*(?:\.\d+)?|\.\d+)"
NEGATIVE = r"(?:(?:minus|negative|loss of|loses?)\s+|[-−]\s*)?"
MONEY = re.compile(rf"(?:₹|\brs\.?\s*|\binr\s*)\s*({NUMBER})\s*(lakh(?:s)?|lac|k\b|crore)?|({NUMBER})\s*(lakh(?:s)?|lac|crore|k\b)?\s*(?:rupees?\b|inr\b|₹)", re.I)
RATE = re.compile(rf"({NEGATIVE})({NUMBER})\s*(?:%|percent\b)", re.I)
DURATION = re.compile(rf"({NUMBER})\s*(years?|yrs?)\b(?:\s*(?:and\s+|plus\s+)?({NUMBER})\s*(?:months?|mos?)\b)?|({NUMBER})\s*(?:months?|mos?|deposits)\b", re.I)
FOREIGN = re.compile(r"[$€£]|\b(?:usd|eur|gbp|dollars?|euros?)\b", re.I)
UNSUPPORTED = re.compile(r"\b(?:loan|emi|coupon|bond|stock|shares?|tax|gold|insurance|nps|fd|fixed deposit|lumpsum|lump sum|step[- ]up|quarterly|weekly|daily|one[- ]time|inflation[- ]adjusted|xirr)\b", re.I)
ADVICE = re.compile(r"\b(?:recommend|best|guarantee\w*|guaranteed|actual return|which fund|which mutual fund|should i buy|which stock)\b", re.I)
SIP = re.compile(r"\bsips?\b|\b(?:invest\w*|contribut\w*|deposit\w*|sav\w*|put\w*)\b.*\b(?:monthly|every month|per month)\b|\bmonthly\b.*\b(?:invest\w*|contribut\w*|deposit\w*)\b", re.I)
AMBIGUOUS = re.compile(r"\b(?:per month|monthly)\s+(?:return|growth|interest)\b|\b(?:return|growth)\s+of\s+[\d.]+%\s*(?:monthly|per month)\b", re.I)
FIELDS = ("monthly", "annual_return", "months")
TYPES = dict(zip(FIELDS, ("amount", "rate", "duration")))
SYSTEM = (
    'You route only fixed monthly INR SIP projections. Return exactly one compact JSON object '
    'with keys action, monthly, annual_return, months. Put a candidate ID or null in each field. '
    'Use action sip for SIP projections, even when fields are missing. Use action outside and all null '
    'for unrelated topics, financial advice, live values, foreign currency or unsupported cases. '
    'Use candidate IDs only. Never calculate, invent IDs, or copy candidate numeric values into fields.'
)


def number(text):
    return Decimal(text.replace(",", ""))


def extract(question):
    located = []
    for match in MONEY.finditer(question):
        amount = number(match[1] or match[3])
        scale = (match[2] or match[4] or "").lower()
        amount *= 100000 if scale.startswith("la") else 10000000 if scale == "crore" else 1000 if scale == "k" else 1
        located.append((match.start(), "amount", match[0].strip(), float(amount)))
    for match in RATE.finditer(question):
        rate = number(match[2]) * (-1 if match[1] else 1)
        located.append((match.start(), "rate", match[0].strip(), float(rate)))
    for match in DURATION.finditer(question):
        months = number(match[1]) * 12 + number(match[3] or "0") if match[1] else number(match[4])
        if months == months.to_integral_value():
            located.append((match.start(), "duration", match[0], int(months)))
    return [dict(id=f"c{i}", kind=kind, source=source, value=value)
            for i, (_, kind, source, value) in enumerate(sorted(located), 1)]


def required_guard(question):
    if FOREIGN.search(question) or UNSUPPORTED.search(question) or ADVICE.search(question):
        return {"action": "outside"}
    if AMBIGUOUS.search(question):
        return {"action": "clarify", "missing": ["annual_return"]}
    return None


def parser_only(question, candidates):
    if not SIP.search(question):
        return {"action": "outside"}
    return {"action": "sip", **{
        field: matches[0]["id"] if len(matches) == 1 else None
        for field, kind in TYPES.items()
        for matches in [[c for c in candidates if c["kind"] == kind]]
    }}


def request_text(question, candidates):
    return json.dumps({"question": question, "candidates": candidates}, ensure_ascii=False, separators=(",", ":"))


def resolve(selection, candidates):
    if not isinstance(selection, dict) or set(selection) != {"action", *FIELDS}:
        raise ValueError("Invalid selection shape")
    if selection["action"] == "outside" and all(selection[field] is None for field in FIELDS):
        return {"action": "outside"}
    if selection["action"] != "sip":
        raise ValueError("Unknown action")
    by_id = {candidate["id"]: candidate for candidate in candidates}
    route = {"action": "sip"}
    missing = []
    for field, kind in TYPES.items():
        identifier = selection[field]
        if identifier is None:
            missing.append(field)
            continue
        if not isinstance(identifier, str) or identifier not in by_id or by_id[identifier]["kind"] != kind:
            raise ValueError("Ungrounded or wrong-type candidate")
        route[field] = by_id[identifier]["value"]
    return {"action": "clarify", "missing": missing} if missing else route
