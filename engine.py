"""Strict router contract and loan calculations. Money stays in Decimal until display."""
import json
from decimal import Decimal, localcontext

MODEL = "Qwen/Qwen3-1.7B-MLX-4bit"
FIELDS = ("principal", "annual_rate", "months", "fee", "extra")
SYSTEM = (
    'Convert the question into exactly one JSON object. Use {"action":"calculate","offers":'
    '[{"principal":100000,"annual_rate":10,"months":24,"fee":0,"extra":0}]} for one or two '
    'fixed-rate INR loans. Principal is INR, annual_rate is percent, months is an integer, '
    'fee is a one-time upfront charge, extra is additional INR paid every month. '
    'For SIP projections use {"action":"sip","monthly":5000,"annual_return":8,"months":120}. '
    'The SIP return is an explicitly supplied annual effective percent and can be negative. '
    'Use {"action":"clarify"} when a SIP contribution, return, or duration is missing. Convert '
    'lakh to 100000 and years to months. Only default unspecified fee and extra to zero. '
    'Return {"action":"clarify"} if required amounts, annual rate, or term are missing or '
    'the timing or terms are ambiguous. For general EMI, total cost, or prepayment concepts use '
    '{"action":"explain","topic":"emi"} or topic "total_cost" or "prepayment". '
    'Return {"action":"outside"} for investments, personal recommendations, current rates, '
    'taxes, revolving credit, non-INR loans, or unsupported terms. Never compute amounts yourself.'
)
TOPICS = {
    "emi": "An EMI combines principal and interest. In this calculator the loan has a fixed rate, interest accrues monthly on the remaining balance, and payments occur at month end.",
    "total_cost": "Compare the full amount paid, including the principal, interest and any upfront fees. The EMI alone excludes upfront fees. Use the lender's disclosed schedule and charges to verify a real offer.",
    "prepayment": "Extra monthly principal payments can shorten a loan and lower modeled interest. Check how the lender applies overpayments and whether charges or restrictions apply.",
}
SOURCE = "https://www.rbi.org.in/commonperson/images/FAME%20Booklet%20second%20edition/FAME%20Booklet%20English/FAME30072020.pdf"


def parse(text):
    """Accept one strict JSON object and validate every value before calculation."""
    def pairs(items):
        result = dict(items)
        if len(result) != len(items):
            raise ValueError("Duplicate field")
        return result

    result = json.loads(text.strip(), object_pairs_hook=pairs)
    if not isinstance(result, dict):
        raise ValueError("Expected a JSON object")
    action = result.get("action")
    if action == "sip" and set(result) == {"action", "monthly", "annual_return", "months"}:
        monthly, annual, months = (result[key] for key in ("monthly", "annual_return", "months"))
        if (type(monthly) in (int, float) and 0 < monthly <= 1_000_000_000
                and type(annual) in (int, float) and -99 <= annual <= 100
                and type(months) is int and 1 <= months <= 600):
            return result
        raise ValueError("Invalid SIP inputs")
    if action in ("clarify", "outside") and set(result) == {"action"}:
        return result
    if action == "explain" and set(result) == {"action", "topic"} and result["topic"] in TOPICS:
        return result
    if action != "calculate" or set(result) != {"action", "offers"}:
        raise ValueError("Unrecognized route")
    offers = result["offers"]
    if not isinstance(offers, list) or not 1 <= len(offers) <= 2:
        raise ValueError("Expected one or two loan offers")
    for offer in offers:
        if not isinstance(offer, dict) or set(offer) != set(FIELDS):
            raise ValueError("Unexpected offer fields")
        for field in FIELDS:
            value = offer[field]
            if type(value) not in (int, float) or not 0 <= value <= 1_000_000_000:
                raise ValueError("Invalid numeric value")
        if not (0 < offer["principal"] and 0 <= offer["annual_rate"] <= 100
                and type(offer["months"]) is int and 1 <= offer["months"] <= 600):
            raise ValueError("Invalid loan terms")
    return result


def loan(offer):
    with localcontext() as context:
        context.prec = 40
        principal, annual_rate, _, fee, extra = (Decimal(str(offer[field])) for field in FIELDS)
        months = offer["months"]
        rate = annual_rate / 1200
        emi = principal / months if not rate else principal * rate / (1 - (1 + rate) ** -months)
        balance, paid, interest = principal, Decimal(0), Decimal(0)
        for payments in range(1, months + 1):
            charge = balance * rate
            due = balance + charge
            payment = due if payments == months else min(due, emi + extra)
            balance = due - payment
            paid += payment
            interest += charge
            if balance == 0:
                break

        def money(value):
            return float(value.quantize(Decimal(".01")))

        return {
            "scheduled_emi": money(emi), "monthly_payment_before_final": money(emi + extra),
            "final_payment": money(payment), "payoff_months": payments,
            "interest": money(interest), "upfront_fee": money(fee),
            "total_paid": money(paid + fee), "borrowing_cost": money(interest + fee),
        }


def execute(route):
    action = route["action"]
    if action == "sip":
        with localcontext() as context:
            context.prec = 40
            payment = Decimal(str(route["monthly"]))
            annual = Decimal(str(route["annual_return"])) / 100
            months = route["months"]
            growth = (1 + annual) ** (Decimal(1) / 12)
            invested = payment * months
            value = invested if growth == 1 else payment * (growth ** months - 1) / (growth - 1)
            return {
                "action": action, "inputs": {key: route[key] for key in ("monthly", "annual_return", "months")},
                "total_contributed": float(round(invested, 2)),
                "projected_value": float(round(value, 2)),
                "projected_gain_or_loss": float(round(value - invested, 2)),
                "assumptions": "End-of-month contributions. The assumed effective annual return is converted to a monthly rate. Illustrative only. Excludes fees, taxes and inflation.",
                "reference": "https://investor.sebi.gov.in/calculators/sip_calculator.html",
            }
    if action == "calculate":
        return {"action": action, "offers": [
            {"inputs": offer, "result": loan(offer)} for offer in route["offers"]
        ], "assumptions": "Fixed rate, reducing monthly balance, month-end payments. Upfront fees are paid separately. Unspecified fees and extra payments are zero. Excludes taxes and prepayment charges."}
    if action == "explain":
        return {"action": action, "message": TOPICS[route["topic"]], "reference": SOURCE}
    return {"action": action, "message": (
        "For a SIP, provide the monthly contribution, assumed annual return and term. For a loan, provide the principal, annual rate and term, plus any fees or extra payments."
        if action == "clarify" else
        "This demo covers SIP projections, fixed-rate INR loans and basic repayment concepts."
    )}
