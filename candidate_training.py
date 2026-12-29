"""Synthesize candidate-selection conversations, separate from locked evaluation."""
import json
import random
from pathlib import Path

from candidates import FIELDS, SYSTEM, TYPES, extract, request_text


def training_rows(seed, size, validation=False):
    rng = random.Random(seed)
    for i in range(size):
        amount = rng.randrange(25, 245) * 125
        rate = rng.choice([0, -6, -2.5, 3.8, 6, 7.1, 9, 11.7, 13, 14.25])
        years = rng.randint(1, 14)
        months = years * 12
        extra = rng.randint(1, 11)
        examples = [
            (f"Forecast my SIP at Rs {amount:,}/month for {months} months, annual return {rate}%.", (amount, rate, months)),
            (f"I will put ₹{amount:,} into my SIP every month. {years} years, {rate}% assumed annually.", (amount, rate, months)),
            (f"If I set my SIP to INR {amount} monthly for {years} years plus {extra} months with yearly growth {rate}%, estimate the balance.", (amount, rate, months+extra)),
            (f"Our old SIP was ₹{amount+500}, new monthly contribution ₹{amount}. Estimate {months} months at {rate}% annual.", (amount, rate, months)),
            (f"Estimate my SIP with a ₹{amount} monthly investment over {years} years.", (amount, None, months)),
            (f"I don't know what to contribute monthly. SIP at {rate}% annual for {months} months.", (None, rate, months)),
            (f"How much could a ₹{amount} monthly SIP at {rate}% annual return become? I haven't decided when to stop.", (amount, rate, None)),
            (f"Forecast my SIP from ₹{amount} or ₹{amount+500} each month at {rate}% annual for {months} months. I haven't chosen the amount.", (None, rate, months)),
            (f"What's today's Nifty level? I invest ₹{amount} monthly.", None),
            (f"Calculate the EMI on ₹{amount} financed over {months} months at {rate}% annually.", None),
            (f"Project a monthly USD {amount} investment for {years} years at {rate}% a year.", None),
            (f"Can you explain the difference between a bond and a share?", None),
        ]
        if validation:
            examples = [
                (f"Estimate recurring SIP corpus: {rate}% per annum; contribution of INR {amount} each month; {months} months.", (amount, rate, months)),
                (f"Use INR {amount} monthly with {rate}% per year. My SIP duration is undecided.", (amount, rate, None)),
                (f"Project returns for a SIP paid every week, INR {amount} for {years} years.", None),
            ]
        question, target = examples[i % len(examples)]
        choices = extract(question)
        expected = {"action": "outside" if target is None else "sip"}
        for field, value in zip(FIELDS, target or (None,)*3):
            expected[field] = next((c["id"] for c in choices if c["kind"]==TYPES[field] and c["value"]==value), None)
            if value is not None and expected[field] is None:
                raise ValueError(f"Training target is absent in source: {field}: {question}")
        yield {"messages":[{"role":"system","content":SYSTEM},
                           {"role":"user","content":request_text(question,choices)},
                           {"role":"assistant","content":json.dumps(expected,separators=(",",":"))}]}


if __name__ == "__main__":
    path = Path("candidate-data")
    path.mkdir(exist_ok=True)
    for split, rows in (("train",list(training_rows(181,648))),("valid",list(training_rows(868,60,True)))):
        with (path/f"{split}.jsonl").open("w") as output:
            for row in rows:
                print(json.dumps(row,ensure_ascii=False),file=output)
        print(split,len(rows))
