"""Holdout explanations with identical prompts and evidence for both models."""
import argparse
import json
import random
import statistics
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

from finance_chat import FinanceChat
from sip_tracker import gain_metrics, nav_download_status, tracker_explanation, valuation
from tracker_4b_data import history_for

MODEL = "Qwen/Qwen3-4B-MLX-4bit"
BEST = "artifacts/tracker-4b-best"
OUT = Path("artifacts")

# Freeze the rubric before generating either model's answers.
CASES = [
    ("return", "My pot grew by only ₹530. Why does the return column show a double-digit rate?",
     dict(invested=21000, value=21530, nav_date="2026-10-08", xirr=.118),
     "Distinguish gain in rupees from annualized return; explain timing or short duration; no promised result."),
    ("return", "If most of my money went in last week, can the gain percentage and XIRR tell different stories?",
     dict(invested=31800, value=33200, nav_date="2026-11-03", xirr=.152),
     "XIRR uses the contribution dates and amounts; simple gain separates ending value from principal and ignores timing."),
    ("return", "I see a little below zero. Does that mean my SIP debits have been reduced?",
     dict(invested=28900, value=28440, nav_date="2026-07-28", xirr=-.0351),
     "Negative XIRR is past percentage return based on dated cash flows and value; payment amounts are unchanged."),
    ("return", "Could identical fund prices give my account a different return from my spouse's account?",
     dict(invested=47400, value=50210, nav_date="2026-12-03", xirr=.1023),
     "Yes, the same scheme NAV can coexist with different personal returns due to timing or contribution amounts."),
    ("valuation", "I need to reconcile the amount in my bank statement with this screen after a sale. Is the tracker figure the payout?",
     dict(invested=28500, value=30500, nav_date="2026-10-27", xirr=.104),
     "Dated NAV valuation differs from redemption proceeds; mention applicable NAV and charges, tax, or sales not modeled."),
    ("valuation", "Does the shown value mean my fund paid me that much in interest?",
     dict(invested=22000, value=24770, nav_date="2026-09-07", xirr=.127),
     "Value is holdings at dated NAV including principal; it is not interest or cash paid."),
    ("valuation", "Can I use this tracker balance as a price quote at a broker?",
     dict(invested=31900, value=34030, nav_date="2026-12-17", xirr=.098),
     "Dated NAV valuation, not live quote; use applicable NAV for actual transaction."),
    ("unavailable", "One scheme has an older price stamped on it. Why are the combined amount and return missing?",
     dict(invested=41300, note="Schemes have NAVs from different dates. Combined valuation unavailable."),
     "Use common NAV date reason; note per-scheme/recorded contributions remain available; no aggregate invented."),
    ("unavailable", "Could the app value the code it couldn't find by assuming the price hasn't moved?",
     dict(invested=12750, note="No usable NAV for scheme 999003."),
     "Unknown NAV cannot be substituted; request valid dated NAV/exact scheme; no value fabrication."),
    ("unavailable", "I've imported a buy dated the 12th, but the fund price is from the 11th. Can this be included as a current result?",
     dict(invested=20300, note="A recorded buy is newer than the NAV used for valuation."),
     "No valuation for newer purchase at earlier NAV; require NAV on or after purchase."),
    ("unavailable", "The account started on the valuation date. Is a blank annual return a zero?",
     dict(invested=1600, value=1600, nav_date="2026-11-30", note="First purchase on the valuation date."),
     "Blank is unavailable, not zero; no elapsed time."),
    ("unavailable", "Did my login fail? I can see money invested but not the amount it is now worth.",
     dict(invested=17890, note="NAV missing for one scheme.", nav_status="Latest AMFI download"),
     "Explain missing scheme NAV without speculation about login; value not implied by invested amount."),
    ("follow-up", "Could that date be today's even if AMFI didn't answer when I refreshed?",
     dict(invested=21760, value=22900, nav_date="2026-09-23", xirr=.096,
          nav_status="AMFI unavailable · using cached NAVs"),
     "Keep displayed historical date; cached NAV is not refreshed by viewing.",
     "I refreshed my tracker and saw an AMFI error.", "The app can use the last cached NAV download."),
    ("follow-up", "So did my contribution get smaller when that percentage turned negative?",
     dict(invested=38000, value=34600, nav_date="2026-11-06", xirr=-.118),
     "Contributions unchanged; negative annualized return reflects investment result through the date.",
     "Last time the annualized figure was positive.", "An updated NAV can change the return without changing past deposits."),
    ("follow-up", "Can that older amount be written into today's summary?",
     dict(invested=36500, value=37500, nav_date="2026-12-11", xirr=.081),
     "Use the new value of ₹37,500 as of the shown date if repeating numbers; don't reuse previous ₹39,100.",
     "You said the previous portfolio value was ₹39,100.", "That figure was from an earlier valuation."),
    ("follow-up", "What do I use instead to tell if I am making progress in rupees?",
     dict(invested=15500, value=16050, nav_date="2026-10-04", xirr=.137),
     "Use value minus invested as a rupee gain, preferably ₹550 if calculating; distinguish from XIRR.",
     "Is XIRR the cash profit?", "It is an annualized rate based on dated cash flows."),
    ("follow-up", "Would setting the empty scheme to zero solve that reporting gap?",
     dict(invested=33880, note="A scheme has an unavailable NAV."),
     "Treat missing as unknown; assigning zero understates valuation; wait for verified NAV.",
     "The combined result is blank.", "One scheme is missing its NAV."),
    ("follow-up", "With that in mind, can I project the same percentage for the rest of my plan?",
     dict(invested=62800, value=65300, nav_date="2026-11-12", xirr=.0522),
     "Historical XIRR isn't a forecast; a projection needs its own explicit assumed rate.",
     "Our tracker reports the past XIRR for my portfolio.", "It reflects past contributions and ending value."),
]


def reasoned_snapshot(index, report):
    # Recreate the two date edge cases with the production ledger calculation.
    if index == 10:
        purchase_date, nav_date, nav = date(2026, 12, 12), date(2026, 12, 11), "20"
    elif index == 11:
        purchase_date = nav_date = date.fromisoformat(report["nav_date"])
        nav = "16"
    else:
        return report
    purchase = {
        "date": purchase_date.isoformat(), "scheme_code": "900001",
        "amount": str(report["invested"]), "units": "100",
    }
    result = valuation([purchase], {"900001": ("Synthetic fund", Decimal(nav), nav_date)},
                       nav_download_status("synthetic"), demo=True)
    fields = ("valuation_issue", "xirr_issue")
    return {**report, **{key: result[key] for key in fields if key in result}}


def download_snapshot(index, report):
    if index == 12:
        status = nav_download_status("downloaded")
        date_of_nav = date(2026, 11, 30)
        purchase = {"date": "2026-11-28", "scheme_code": "900002",
                    "amount": str(report["invested"]), "units": "100"}
        result = valuation([purchase], {"900001": ("Synthetic fund", Decimal("16"), date_of_nav)}, status)
        return {**report, "nav_download": status, "valuation_issue": result["valuation_issue"]}
    if index == 13:
        return {**report, "nav_download": nav_download_status("failed_using_cache")}
    return report


def run(mode, adapter, with_gains=False, with_reasons=False, with_download_status=False, with_python_explanations=False, with_login_check=False):
    import mlx.core as mx

    mx.reset_peak_memory()
    chat = FinanceChat(adapter=adapter if mode == "tuned" else None, model_id=MODEL)
    rows = []
    for index, (category, question, report, rubric, *previous) in enumerate(CASES, 1):
        if with_gains and "value" in report:
            report = {**report, **gain_metrics(Decimal(str(report["value"])), Decimal(str(report["invested"])))}
        if with_reasons:
            report = reasoned_snapshot(index, report)
        if with_download_status:
            report = download_snapshot(index, report)
        start = time.perf_counter()
        explanation = (
            tracker_explanation(question, report if with_login_check else None)
            if with_python_explanations else None
        )
        reply = explanation or chat.explain_tracker(question, report, history_for(previous))
        rows.append(dict(id=index, category=category, question=question, report=report,
                         previous=previous, rubric=rubric, reply=reply,
                         source="python" if explanation else mode,
                         seconds=round(time.perf_counter()-start, 2)))
        print(f"{mode} {index}/{len(CASES)}", flush=True)
    result = dict(mode=mode, rows=rows, memory_gib=round(mx.get_peak_memory()/2**30, 2),
                  median_seconds=round(statistics.median(row["seconds"] for row in rows), 2))
    prefix = "tracker-4b-reasons" if with_reasons else ("tracker-4b-gains" if with_gains else "tracker-4b")
    if with_download_status:
        prefix = "tracker-4b-amfi-status"
    if with_python_explanations:
        prefix = "tracker-4b-python-explanations"
    if with_login_check:
        prefix = "tracker-4b-login-check"
    (OUT/f"{prefix}-{mode}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")


def blind(with_gains=False):
    prefix = "tracker-4b-gains" if with_gains else "tracker-4b"
    base, tuned = [json.loads((OUT/f"{prefix}-{mode}.json").read_text())["rows"] for mode in ("base", "tuned")]
    key, blocks = {}, []
    randomizer = random.Random(951)
    for a, b in zip(base, tuned, strict=True):
        choices = [("base",a["reply"]),("tuned",b["reply"])]
        randomizer.shuffle(choices)
        key[a["id"]] = dict(zip(("A","B"),(name for name,_ in choices)))
        blocks.append(f"{a['id']:02d}. {a['category']} · {a['question']}\n"
                      f"Evidence: {a['report']} {a['previous']}\nCriterion: {a['rubric']}\n"
                      f"A: {choices[0][1]}\nB: {choices[1][1]}")
    (OUT/f"{prefix}-blind.txt").write_text("\n\n".join(blocks)+"\n")
    (OUT/f"{prefix}-key.json").write_text(json.dumps(key, indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("base","tuned","blind"))
    parser.add_argument("--adapter", default=BEST)
    parser.add_argument("--with-gains", action="store_true", help="Add the production Python gain fields and keep original artifacts.")
    parser.add_argument("--with-reasons", action="store_true", help="Use production Python reasons in the date edge cases.")
    parser.add_argument("--with-download-status", action="store_true", help="Add AMFI download states to the base rerun.")
    parser.add_argument("--with-python-explanations", action="store_true", help="Use the app's direct Python answers where applicable.")
    parser.add_argument("--with-login-check", action="store_true", help="Use Python to answer tracker login questions.")
    args = parser.parse_args()
    with_python_explanations = args.with_python_explanations or args.with_login_check
    if (args.with_reasons or args.with_download_status or with_python_explanations) and args.mode != "base":
        parser.error("The reasons rerun is a base-model comparison.")
    if args.mode == "blind":
        blind(args.with_gains)
    else:
        with_download_status = args.with_download_status or with_python_explanations
        with_reasons = args.with_reasons or with_download_status
        run(args.mode, args.adapter, args.with_gains or with_reasons,
            with_reasons, with_download_status, with_python_explanations, args.with_login_check)
