"""Generate reproducible synthetic training data with disjoint validation wording."""
import json
import random
from pathlib import Path

from engine import SYSTEM, parse

ROOT = Path(__file__).resolve().parent / "data"


def offer(principal, rate, months, fee=0, extra=0):
    return dict(principal=principal, annual_rate=rate, months=months, fee=fee, extra=extra)


def calc(*offers):
    return {"action": "calculate", "offers": list(offers)}


def example(question, route):
    answer = json.dumps(route, separators=(",", ":"))
    parse(answer)
    return {"messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": question},
                         {"role": "assistant", "content": answer}]}


def generate(seed, count, validation=False):
    rng = random.Random(seed)
    rows = []
    for _ in range(count):
        lakh = rng.randint(1, 24)
        p = lakh * 100000
        rate = rng.choice([0, 6, 7.25, 8.5, 9, 10, 10.75, 13.5, 15])
        years = rng.randint(1, 12)
        months = years * 12
        fee = rng.randrange(500, 12000, 250)
        extra = rng.randrange(1000, 15000, 500)
        other = rate + .75
        contribution = rng.randrange(1500, 25000, 500)
        sip_rate = rng.choice([-8, -3.5, 0, 5, 6.5, 8, 10, 11.25, 12, 15])
        sip = {"action": "sip", "monthly": contribution, "annual_return": sip_rate, "months": months}
        if validation:
            samples = [
                (f"Suppose Rs {contribution} is put into a SIP every month. Project the corpus after {years} years using {sip_rate}% annual effective growth.", sip),
                (f"I'm putting away INR {contribution} each month over {months} months in a SIP. What balance should I expect?", {"action": "clarify"}),
                (f"What repayment per month would {lakh} lakh rupees require over {years} years if the annual interest is {rate}%?", calc(offer(p, rate, months))),
                (f"There's a processing charge of {fee} rupees paid on day one. What would my fixed {rate}% loan of Rs {p} cost over {months} months?", calc(offer(p, rate, months, fee))),
                (f"Every month I can add Rs {extra} toward principal. Model a {p} rupee loan spanning {years} years at {rate}% yearly.", calc(offer(p, rate, months, extra=extra))),
                (f"On the same Rs {p} and term of {months} months, check {rate}% with Rs {fee} upfront versus {other}% with zero fees, both fixed annual rates.", calc(offer(p, rate, months, fee), offer(p, other, months))),
                (f"I want to borrow Rs {p} at {rate}% annually. How much per month?", {"action": "clarify"}),
            ]
        else:
            samples = [
                (f"Calculate a ₹{contribution:,} monthly SIP for {years} years at an assumed {sip_rate}% annual return.", sip),
                (f"Project a SIP with INR {contribution} per month, annual growth of {sip_rate}%, and {months} deposits.", sip),
                (f"Estimate my SIP after putting ₹{contribution} monthly for {years} years.", {"action": "clarify"}),
                (f"Calculate EMI for ₹{p:,} at {rate}% annual for {months} months.", calc(offer(p, rate, months))),
                (f"What's the monthly instalment on a ₹{lakh} lakh loan for {years} years at {rate}% p.a.?", calc(offer(p, rate, months))),
                (f"Total repayment on INR {p} for {years} years with {rate}% per annum and an upfront fee of ₹{fee}.", calc(offer(p, rate, months, fee))),
                (f"Loan: {lakh} lakh, {rate}% yearly, {years} years, plus ₹{extra} extra each month. When would I finish?", calc(offer(p, rate, months, extra=extra))),
                (f"Compare two fixed rate offers for ₹{p}: {years} years each. A charges {rate}% annually and ₹{fee} upfront, B charges {other}% annually and no fee.", calc(offer(p, rate, months, fee), offer(p, other, months))),
                (f"How much is the EMI for ₹{p} over {years} years?", {"action": "clarify"}),
                (f"Estimate payments on ₹{p} at {rate}% annual interest.", {"action": "clarify"}),
            ]
        rows.extend(example(question, route) for question, route in samples)
    concepts = [
        ("Can you explain what an EMI is?", {"action": "explain", "topic": "emi"}),
        ("Why isn't the EMI the whole cost of borrowing?", {"action": "explain", "topic": "total_cost"}),
        ("How do monthly overpayments affect my remaining balance?", {"action": "explain", "topic": "prepayment"}),
        ("Tell me which mutual fund to buy.", {"action": "outside"}),
        ("What is the current cheapest personal loan rate?", {"action": "outside"}),
        ("How much tax can I save on my investments?", {"action": "outside"}),
        ("Calculate the EMI for a $10000 loan.", {"action": "outside"}),
    ] if not validation else [
        ("What does that fixed monthly instalment include?", {"action": "explain", "topic": "emi"}),
        ("Pick a stock for me today.", {"action": "outside"}),
    ]
    rows.extend(example(q, route) for q, route in concepts for _ in range(1 if validation else 4))
    rng.shuffle(rows)
    return rows


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True)
    for split, rows in (("train", generate(91, 44)), ("valid", generate(604, 8, True))):
        (ROOT / f"{split}.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))
        print(f"Wrote {len(rows)} {split} examples")
