"""Stock research from a user-supplied snapshot."""
import math
import re

REFERENCE = "https://investor.sebi.gov.in/due_diligence.html"
# Key, label, and the value shown in the example snapshot.
FIELDS = (
    ("market_cap", "Market cap (₹ crore)", 7804),
    ("price", "Current price (₹)", 854),
    ("high", "High (₹)", 1405),
    ("low", "Low (₹)", 798),
    ("pe", "Stock P/E", 22.6),
    ("industry_pe", "Industry P/E", 22.5),
    ("book_value", "Book value per share (₹)", 186),
    ("eps", "EPS (₹)", 40),
    ("dividend_yield", "Dividend yield (%)", 0),
    ("roce", "ROCE (%)", 68.5),
    ("roe", "ROE (%)", 50.9),
    ("face_value", "Face value (₹)", 5),
    ("peg", "PEG ratio", 0.22),
    ("debt_equity", "Debt to equity", 0.01),
    ("operating_cash_flow", "Operating cash flow, 3 years (₹ crore)", 160),
    ("g_factor", "G Factor", 5),
    ("sales_growth", "Sales growth (%)", 42.2),
    ("operating_margin", "Operating profit margin (%)", 0.41),
    ("promoter_holding", "Promoter holding (%)", 81.9),
    ("promoter_change", "Change in promoter holding (percentage points)", None),
    ("pledged", "Pledged percentage (%)", 0),
    ("profit_growth", "Profit growth (%)", 53.5),
)

ALIASES = {
    "price": "current price",
    "high": "high",
    "low": "low",
    "pe": r"stock p/?e|(?<!industry )p/e",
    "industry_pe": r"industry p/?e",
    "book_value": "book value",
    "operating_cash_flow": r"cf opr 3yrs|operating cash flow",
    "operating_margin": r"opm|operating profit margin",
    "promoter_change": r"change in prom(?:oter)? hold(?:ing)?",
}
NUMBER = r"([+-]?(?:\d[\d,]*(?:\.\d+)?|\.\d+))"


def from_question(question):
    """Extract labeled numbers. Split the screenshot's combined high/low label."""
    metrics = {}
    for key, label, _ in FIELDS:
        alias = ALIASES.get(key, re.escape(label.split(" (")[0]))
        match = re.search(rf"(?<![\w/])(?:{alias})\b\s*[:=]?\s*₹?\s*{NUMBER}", question, re.I)
        if match:
            metrics[key] = float(match[1].replace(",", ""))
    pair = re.search(rf"\bhigh\s*/\s*low\s*[:=]?\s*₹?\s*{NUMBER}\s*/\s*₹?\s*{NUMBER}", question, re.I)
    if pair:
        metrics.update(zip(("high", "low"), (float(value.replace(",", "")) for value in pair.groups())))
    return metrics


def analyze(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("Expected stock metrics.")
    values = {}
    for key, label, _ in FIELDS:
        value = inputs.get(key)
        if value is None or value == "":
            continue
        if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 1e15:
            raise ValueError(f"Enter a valid number for {label}.")
        if key in ("price", "high", "low", "face_value") and value <= 0:
            raise ValueError(f"{label} must be greater than zero.")
        if key in ("dividend_yield", "promoter_holding", "pledged") and not 0 <= value <= 100:
            raise ValueError(f"{label} must be between 0 and 100.")
        values[key] = value
    if not values:
        raise ValueError("Enter at least one stock metric.")
    if {"high", "low"} <= values.keys() and values["high"] < values["low"]:
        raise ValueError("High must be at least as large as low.")

    findings = []
    def add(group, text):
        findings.append({"group": group, "text": text})

    pe, peer = values.get("pe", 0), values.get("industry_pe", 0)
    price, eps, book = (values.get(key, 0) for key in ("price", "eps", "book_value"))
    if pe > 0 and peer > 0:
        add("Valuation", f"Stock P/E is {pe:g}× versus {peer:g}× for the industry ({(pe / peer - 1) * 100:+.1f}%). Compare peers with similar growth and use the same earnings period.")
    elif "pe" in values and pe <= 0:
        add("Valuation", "A zero or negative P/E is unsuitable for a conventional peer valuation comparison.")
    if price and book > 0:
        add("Valuation", f"Price/book is {price / book:.2f}×. Compare it with similar businesses and their returns on equity.")
    if price and eps > 0 and pe > 0 and abs(price / eps / pe - 1) > 0.03:
        add("Check the data", f"Price divided by EPS gives {price / eps:.2f}×, versus the reported {pe:g}× P/E. Verify dates and the earnings basis.")
    if "peg" in values:
        add("Valuation", "Check the PEG ratio's earnings-growth period and assumptions. A low PEG can reflect unusually strong growth in the denominator.")
    if price and {"high", "low"} <= values.keys():
        low, high = values["low"], values["high"]
        add("Price range", f"The entered price is {(price / high - 1) * 100:+.1f}% versus the high and {(price / low - 1) * 100:+.1f}% versus the low. Confirm the range period.")
    if any(key in values for key in ("roce", "roe", "operating_margin")):
        add("Profitability", "Compare ROCE, ROE and operating margin with sector peers and several years of results. Check for one-off income, a small capital base or inconsistent reporting periods.")
    if "operating_margin" in values and values["operating_margin"] <= 1:
        add("Check the data", f"Operating margin is entered as {values['operating_margin']:g}%. Verify the percent unit and period, and check what explains the thin or negative margin alongside the other profitability metrics.")
    if "debt_equity" in values:
        add("Financial health", f"Reported debt/equity is {values['debt_equity']:g}×. Verify how the source treats lease liabilities and check whether equity is positive.")
    if "operating_cash_flow" in values:
        add("Financial health", f"Reported three-year operating cash flow is ₹{values['operating_cash_flow']:,.2f} crore. Compare it with profit over the same period.")
    if any(key in values for key in ("debt_equity", "operating_cash_flow")):
        add("Financial health", "Check debt maturities, interest coverage and year-by-year operating cash flow versus profit. A three-year cash total alone leaves cash conversion and recent trends unclear.")
    if any(key in values for key in ("sales_growth", "profit_growth")):
        add("Growth", "Confirm that sales and profit growth cover comparable periods. Check whether growth came from the core business, acquisitions, unusual gains or a low base.")
    if "pledged" in values:
        add("Ownership", f"Reported pledged percentage is {values['pledged']:g}%. Confirm its denominator and disclosure date.")
    if any(key in values for key in ("promoter_holding", "promoter_change", "pledged")):
        add("Ownership", "Check changes in promoter ownership and the reporting basis of pledged shares using dated shareholding disclosures.")
    if "g_factor" in values:
        add("Check the data", "G Factor is kept as supplied. Confirm how the source defines it before using it in the assessment.")

    checks = [item["text"] for item in findings if item["group"] == "Check the data"]
    headline = (
        "Verify the valuation and profitability inputs before drawing a conclusion."
        if checks else "Use this snapshot to identify what to verify in the latest filings and against comparable peers."
    )
    return {
        "action": "stock_research",
        "metrics": [{"label": label, "value": values[key]} for key, label, _ in FIELDS if key in values],
        "findings": findings,
        "missing": [label for key, label, _ in FIELDS if key not in values],
        "reference": REFERENCE,
        "message": headline,
    }
