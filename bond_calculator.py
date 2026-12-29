"""Fixed-rate bond yields from periodic cash flows."""

import math


def _number(payload, key, minimum, maximum):
    value = payload[key]
    if type(value) not in (int, float) or not minimum <= value <= maximum:
        raise ValueError(key)
    return value


def calculate_bond(payload):
    """Price a non-callable bond on a coupon date with redemption at face value."""
    price = _number(payload, "price", 0.01, 1_000_000_000)
    face_value = _number(payload, "face_value", 0.01, 1_000_000_000)
    coupon_rate = _number(payload, "coupon_rate", 0, 100)
    years = _number(payload, "years", 1 / 12, 50)
    payments = _number(payload, "payments", 1, 12)
    if payments not in (1, 2, 4, 12):
        raise ValueError("payments")

    exact_periods = years * payments
    periods = round(exact_periods)
    if not periods or not math.isclose(exact_periods, periods, rel_tol=0, abs_tol=1e-8):
        raise ValueError("Maturity must align with a coupon payment period.")

    annual_coupon = face_value * coupon_rate / 100
    coupon = annual_coupon / payments

    def present_value(log_growth):
        exponent = -periods * log_growth
        if exponent > 690:
            return math.inf
        discount = math.exp(exponent)
        if log_growth == 0:
            return face_value + coupon * periods
        return face_value * discount + coupon * (
            -math.expm1(exponent) / math.expm1(log_growth)
        )

    # Solve in log space so the periodic rate always remains greater than -100%.
    lower, upper = -32.0, 32.0
    for _ in range(100):
        midpoint = (lower + upper) / 2
        if present_value(midpoint) > price:
            lower = midpoint
        else:
            upper = midpoint
    log_growth = (lower + upper) / 2

    return {
        "action": "bond",
        "annual_coupon": round(annual_coupon, 2),
        "coupon_per_payment": round(coupon, 2),
        "current_yield": round(100 * annual_coupon / price, 4),
        "ytm": round(100 * payments * math.expm1(log_growth), 4),
        "redemption_difference": round(face_value - price, 2),
        "assumptions": (
            "Yield to maturity is annualized using the selected coupon frequency. "
            "Assumes purchase on a coupon date, scheduled payments, and redemption "
            "at face value. Excludes accrued interest, fees and taxes."
        ),
        "reference": "https://investor.sebi.gov.in/calc/bond.html",
    }
