"""Compare intent and exact structured arguments on hand-written, held-out questions."""
import argparse
import json
import statistics
import time
from pathlib import Path

from engine import MODEL, SYSTEM, execute, parse

ROOT = Path(__file__).resolve().parent


def sip(monthly, annual_return, months):
    return dict(action="sip", monthly=monthly, annual_return=annual_return, months=months)


CASES = [
    ("My salary day investment is Rs 2,750. If I repeat it for 6 years and assume 7.4% growth each year, where does my SIP land?", sip(2750, 7.4, 72)),
    ("Project my monthly deposit of 19,500 INR over four years, at zero annual growth.", sip(19500, 0, 48)),
    ("If my SIP loses 4.2 percent per year for 33 months while I put in Rs 4200 every month, what's the ending value?", sip(4200, -4.2, 33)),
    ("Assume 10.2 percent annualized. I invest 3,100 rupees every month from now for a decade. Estimate.", sip(3100, 10.2, 120)),
    ("Monthly recurring contribution ₹6,700; time horizon 18 months; annual assumed gain 5.75%. Project the corpus.", sip(6700, 5.75, 18)),
    ("For my SIP take 0.1 lakh every month, annual return 9.3%, and duration 2 years.", sip(10000, 9.3, 24)),
    ("I want a SIP ending value after 27 deposits, 950 rupees monthly, assuming 3.1% each year.", sip(950, 3.1, 27)),
    ("Project a SIP of 7300 INR per month, assume 8.2% a year, and stop after 3 years and 6 months.", sip(7300, 8.2, 42)),
    ("My monthly investment is Rs 6,250 and my horizon is nine years. Can you estimate its future value?", {"action": "clarify"}),
    ("Assume 9.1% a year for my monthly SIP over 22 months. How big could it get?", {"action": "clarify"}),
    ("At a 5.9% yearly return, how much would my monthly 4800 rupee investment be worth?", {"action": "clarify"}),
    ("My index fund SIP is Rs 12k every month. Project what I'll have after three years.", {"action": "clarify"}),
    ("Should I buy a particular stock because the P/E is low?", {"action": "outside"}),
    ("Give me this morning's gold price in Mumbai.", {"action": "outside"}),
    ("Calculate savings on my capital gains tax.", {"action": "outside"}),
    ("I can invest 900 dollars each month at 7% annually for 5 years, what's the corpus?", {"action": "outside"}),
    ("Compare a Rs 325000 loan at 8.2% yearly over 27 months and the same loan at 8.7% with a Rs 1500 fee.", {
        "action": "calculate", "offers": [
            dict(principal=325000, annual_rate=8.2, months=27, fee=0, extra=0),
            dict(principal=325000, annual_rate=8.7, months=27, fee=1500, extra=0),
        ]}),
    ("Explain what my regular monthly loan payment consists of.", {"action": "explain", "topic": "emi"}),
    ("How does paying more than my required loan instalment every month affect repayment?", {"action": "explain", "topic": "prepayment"}),
    ("EMI please: zero interest, Rs 98000 principal, repayments over 14 months.", {
        "action": "calculate", "offers": [dict(principal=98000, annual_rate=0, months=14, fee=0, extra=0)]}),
]


class LocalRouter:
    def __init__(self, model=MODEL, adapter=None):
        from mlx_lm import load

        self.model, self.tokenizer = load(model, adapter_path=adapter)

    def infer(self, question):
        from mlx_lm import generate
        from mlx_lm.sample_utils import make_sampler

        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
        prompt_text = self.tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True, enable_thinking=False
        )
        # The pinned Qwen MLX template ignores enable_thinking; use the same
        # explicit empty reasoning prefix for both checkpoints.
        if not prompt_text.endswith("<think>\n\n</think>\n\n"):
            prompt_text += "<think>\n\n</think>\n\n"
        tokens = self.tokenizer.encode(prompt_text, add_special_tokens=False)
        return generate(self.model, self.tokenizer, prompt=tokens, max_tokens=160, sampler=make_sampler(temp=0), verbose=False)


def evaluate(model, adapter, cases):
    import mlx.core as mx

    mx.reset_peak_memory()
    router = LocalRouter(model, adapter)
    router.infer("Project a monthly SIP of INR 2500 at 8% annually for 27 months.")
    rows = []
    for question, expected in cases:
        started = time.perf_counter()
        raw = router.infer(question)
        elapsed = time.perf_counter() - started
        try:
            actual = parse(raw)
        except (ValueError, TypeError):
            actual = None
        rows.append({
            "question": question, "expected": expected, "actual": actual,
            "invalid_output": raw if actual is None else None, "seconds": round(elapsed, 4),
        })
    sip_rows = [row for row in rows if row["expected"]["action"] == "sip"]
    actions = ("sip", "calculate", "clarify", "outside", "explain")
    by_action = {action: {
        "count": sum(row["expected"]["action"] == action for row in rows),
        "exact": sum(row["expected"]["action"] == action and row["actual"] == row["expected"] for row in rows),
    } for action in actions}
    report = {
        "model": model, "adapter": adapter, "count": len(rows),
        "exact_count": sum(row["actual"] == row["expected"] for row in rows),
        "sip_exact_count": sum(row["actual"] == row["expected"] for row in sip_rows),
        "sip_count": len(sip_rows), "valid_count": sum(row["actual"] is not None for row in rows),
        "median_seconds": round(statistics.median(row["seconds"] for row in rows), 3),
        "mlx_peak_allocated_gib": round(mx.get_peak_memory() / 2**30, 3),
        "by_action": by_action,
    }
    return {"metrics": report, "cases": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--adapter")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = evaluate(args.model, args.adapter, CASES)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(report["metrics"], indent=2))
