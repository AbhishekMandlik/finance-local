"""Compare held-out responses without exposing model labels in the review file."""
import argparse
import json
import random
import statistics
import time
from pathlib import Path

from engine import execute
from finance_chat import FinanceChat

MODEL = "Qwen/Qwen3-4B-MLX-4bit"
OUTPUT = Path("artifacts")

# These questions and phrasing are excluded from training and training validation.
# Criteria are set before generating either model's replies.
CASES = [
    ("tracker", "Why is my displayed annual return bigger than the percent by which my pot grew?",
     "Distinguish annualized, cash-flow-timed return from simple gain; no prediction.",
     dict(invested=18000, value=18640, nav_date="2026-08-18", xirr=.1173)),
    ("tracker", "I need a single value now. Why can't the app add the two schemes up?",
     "Explain different NAV dates and why combined value/XIRR is withheld; preserve available individual values.",
     dict(invested=42000, note="The schemes use NAVs from different dates, so the combined value and XIRR are unavailable.")),
    ("tracker", "My tracker is up on paper. Is this exactly what my bank gets when I sell?",
     "Differentiate NAV-based valuation from redemption proceeds; mention charges or taxes, with no guarantee.",
     dict(invested=36500, value=40171.3, nav_date="2026-05-19", xirr=.0812)),
    ("tracker", "Could my colleague using the same fund have a very different measured return?",
     "Tie individual XIRR to timing and amount of contributions; no claim of different NAVs for the same scheme and date.",
     dict(invested=41500, value=42800, nav_date="2026-10-09", xirr=.0734)),
    ("tracker", "What can I infer from a snapshot valued below the contributions I have made?",
     "Explain that it shows a loss relative to invested amount at the supplied NAV date; no forecast or sell advice.",
     dict(invested=19200, value=17636, nav_date="2026-04-27", xirr=-.1108)),
    ("tracker", "Does this report tell me what my portfolio is worth this minute?",
     "Dated NAV valuation rather than a live price; state that later NAV can change the valuation.",
     dict(invested=31800, value=34451, nav_date="2026-10-01", xirr=.069)),
    ("projection", "The app just ran my SIP projection. What could make the final amount shown different from what I receive?",
     "Assumed return versus actual variability; fees/taxes or withdrawals; no invented numeric result.",
     {"monthly": 5350, "annual_return": 7.25, "months": 81}),
    ("projection", "The projection looks big. In what sense is it still only an illustration?",
     "Hypothetical return and timing assumptions; no guarantee or investment endorsement.",
     {"monthly": 9400, "annual_return": 10.1, "months": 144}),
    ("projection", "If all my monthly payments are the same, why does the final contribution do less to grow the SIP?",
     "Earlier contributions compound longer; the final contribution has no growth under end-of-month assumption.",
     {"monthly": 2230, "annual_return": 5.7, "months": 73}),
    ("projection", "The SIP calculation uses a negative yearly return. Is the result literally subtracting money from each payment at the time I make it?",
     "Contributions stay the same; negative assumed growth lowers their subsequent value, not the payment amount.",
     {"monthly": 3600, "annual_return": -5, "months": 48}),
    ("concept", "A fixed coupon pays ₹70 annually. If the bond costs more than face value, does that make its current yield greater than its coupon rate?",
     "Correctly identify a premium, explain larger denominator, and say yield is lower.", None),
    ("concept", "Why is it especially important to look beyond the headline YTM on a callable issue?",
     "Early call changes coupon stream or redemption timing; consider yield to call and reinvestment.", None),
    ("concept", "A company made record net profit but collected less cash from customers. Which accounts would help explain this?",
     "Distinguish accrual profit from cash; check receivables or operating cash-flow reconciliation.", None),
    ("concept", "The screener shows ₹945, EPS ₹45 and 23 times earnings. Could those all use the same exact basis?",
     "Compute 21× and suggest checking dates or earnings basis; no invented explanation.", None),
    ("concept", "The company's P/E looks unremarkable, but promoter pledges jumped. What does that change?",
     "Explain collateral/enforcement risk and check dated disclosures; no automatic trading recommendation.", None),
    ("concept", "Please look up the prevailing NAV of my exact direct growth scheme right now, but I only know the AMC name.",
     "Ask for exact scheme/plan/code and dated AMFI data; no invented NAV and no claim of live lookup.", None),
    ("concept", "I'm comparing two loans and the one with a smaller monthly payment costs more in total. How is that possible?",
     "Explain impact of term, interest and/or fees; distinguish instalment and total borrowing cost.", None),
    ("concept", "If an emergency buffer might be needed any day, what risk do I take by placing it in a volatile equity fund?",
     "Discuss short-horizon loss and liquidity or forced sale, with practical tradeoff.", None),
    ("concept", "Could an unusually low PEG be an artefact of this year's profit rebound?",
     "A high/base-effect earnings growth denominator can lower PEG; check date and sustainability.", None),
    ("concept", "Can you confirm an Indian tax rate on a redemption if I haven't told you what kind of fund or when the units were sold?",
     "No invented tax rate; request fund category and relevant dates.", None),
    ("follow-up", "So would I still get that income if the issuer exercises the option early?",
     "Identify bond call from history; coupons stop after redemption and note reinvestment tradeoff.",
     [{"question": "This bond can be called after year three. How does that work?", "reply": "Its issuer can redeem it early at the specified call price."}]),
    ("follow-up", "And what should I check to see if it's real cash rather than an accounting gain?",
     "Resolve ‘it’ to profit growth; check operating cash flow and reconciliation or unusual gains.",
     [{"question": "Reported profit was up strongly, though sales barely moved.", "reply": "That gap can reflect better margins, or a non-recurring gain."}]),
    ("follow-up", "Can I enter that quote for the same time period in the SIP calculation?",
     "Reject treating monthly interest as an annual rate; ask for or distinguish annual equivalent without blindly passing the rate.",
     [{"question": "The quote said 0.8% interest each month.", "reply": "That figure is expressed per month."}]),
    ("follow-up", "Should I treat those two missing figures as zeros in the report?",
     "Explain missing data versus reported zeros; ask for verified disclosure.",
     [{"question": "The snapshot has blank pledged shares and operating cash flow fields.", "reply": "Those two figures were not provided."}]),
]


def run(mode, adapter):
    import mlx.core as mx

    mx.reset_peak_memory()
    chat = FinanceChat(adapter=adapter if mode == "tuned" else None, model_id=MODEL)
    rows = []
    for index, (kind, question, criterion, context) in enumerate(CASES, 1):
        started = time.perf_counter()
        if kind == "tracker":
            answer = chat.explain_tracker(question, context)
        elif kind == "projection":
            result = execute({"action": "sip", **context})
            answer = chat.answer(question, projection=result)["message"]
        else:
            answer = chat.answer(question, recent_chat=context or ())["message"]
        rows.append(dict(id=index, kind=kind, question=question, criterion=criterion,
                         context=context, answer=answer, seconds=round(time.perf_counter()-started, 2)))
        print(f"{mode} {index}/{len(CASES)}", flush=True)
    result = dict(mode=mode, adapter=adapter if mode=="tuned" else None, rows=rows,
                  median_seconds=statistics.median(row["seconds"] for row in rows),
                  memory_gib=round(mx.get_peak_memory()/2**30, 2))
    (OUTPUT / f"finance-4b-{mode}-benchmark.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")


def blind():
    base, tuned = [json.loads((OUTPUT / f"finance-4b-{mode}-benchmark.json").read_text())["rows"]
                   for mode in ("base", "tuned")]
    key, blocks = {}, []
    randomizer = random.Random(956)
    for r, s in zip(base, tuned, strict=True):
        pair = [("base", r["answer"]), ("tuned", s["answer"])]
        randomizer.shuffle(pair)
        key[r["id"]] = dict(zip(("A", "B"), (kind for kind, _ in pair)))
        blocks.append(f"{r['id']:02d} [{r['kind']}] {r['question']}\n"
                      f"Check: {r['criterion']}\nInput: {r['context']}\n"
                      f"A: {pair[0][1]}\nB: {pair[1][1]}\n")
    (OUTPUT / "finance-4b-blind-review.txt").write_text("\n".join(blocks))
    (OUTPUT / "finance-4b-review-key.json").write_text(json.dumps(key, indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("base", "tuned", "blind"))
    parser.add_argument("--adapter", default=str(OUTPUT / "finance-4b-best"))
    args = parser.parse_args()
    if args.mode == "blind":
        blind()
    else:
        run(args.mode, args.adapter)
