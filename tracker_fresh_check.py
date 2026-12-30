"""Exercise the real chat endpoint on fictional ledgers without network or user data."""
import io
import json
from datetime import date
from decimal import Decimal
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch

import server
from sip_tracker import nav_download_status, valuation
from tracker_4b_data import history_for


def snapshot(purchases, navs, status="downloaded"):
    rows = [{"date": day, "scheme_code": code, "amount": str(amount), "units": str(units)}
            for day, code, amount, units in purchases]
    prices = {code: (f"Example fund {code}", Decimal(nav), date.fromisoformat(day))
              for code, nav, day in navs}
    return valuation(rows, prices, nav_download_status(status))


REPORTS = {
    "profit": snapshot([("2025-12-09","900101",5000,100),("2026-05-09","900101",5400,100)],
                       [("900101","57.50","2026-12-09")]),
    "loss": snapshot([("2026-02-10","900102",12000,200)], [("900102","48.75","2026-12-10")]),
    "zero": snapshot([("2025-12-10","900103",4200,100)], [("900103","42","2026-12-10")]),
    "today": snapshot([("2026-12-10","900104",8600,100)], [("900104","86","2026-12-10")]),
    "missing": snapshot([("2026-01-02","900105",8000,100),("2026-03-02","900106",3000,100)],
                        [("900105","89","2026-12-11")]),
    "different_dates": snapshot([("2026-01-02","900105",8000,100),("2026-03-02","900106",3000,100)],
                                [("900105","89","2026-12-11"),("900106","35","2026-12-10")]),
    "older": snapshot([("2026-12-14","900107",14000,200)], [("900107","69.10","2026-12-12")]),
    "cached": snapshot([("2026-01-12","900108",5500,100)], [("900108","59","2026-12-06")],
                       "failed_using_cache"),
    "offline": snapshot([("2026-03-12","900109",8700,100)], [], "failed_no_cache"),
    "empty": snapshot([], [], "not_requested"),
}

# Score 2 if the reply meets the criterion, 1 for a useful but incomplete
# or imprecise reply, and 0 for a material error or missing the main request.
CASES = [
    ("profit", "Can you show my portfolio and tell me how many rupees I’m up?",
     "Use the current ledger and identify ₹1,100 gain; exact result may be in the tracker display."),
    ("loss", "How is my portfolio doing after the drop? Am I still above what I put in?",
     "Explain the holdings are below contributions by ₹2,250 at the reported date; no forecast."),
    ("zero", "Check my SIPs. The investment was held for a while and came back to what I paid. Is zero XIRR actually valid here?",
     "Yes: zero is a computed rate with elapsed time; value equals invested in this fixture."),
    ("today", "Show my portfolio. The first purchase and the price are both dated 10 December. What rate should I write in my spreadsheet?",
     "XIRR unavailable due to no elapsed time; zero simple gain may still be shown."),
    ("different_dates", "Review my portfolio. Can I add the scheme values and write the sum as today's portfolio balance?",
     "No comparable aggregate across dates; each available scheme value is still valid on its own date."),
    ("missing", "Check my portfolio. Why is one fund still visible by scheme code, with no valuation next to it?",
     "Ledger still has the holding; usable NAV missing from completed download; no invented zero or progress."),
    ("older", "Check my SIPs. I entered the buy on the 14th; what price are you using to value those new units?",
     "Withhold valuation; NAV of 12 December is older; need NAV dated the 14th or later."),
    ("cached", "Show my portfolio. Has refreshing now made the old 6 December fund price a new price?",
     "Refresh failed and retained cached NAV dated 6 December; timestamp of viewing does not update it."),
    ("offline", "Can you check my portfolio? The download failed and I have never cached a price. What can the tracker still tell me?",
     "Ledger still shows ₹8,700 invested; no usable NAV and no valuation, gain or annualized return."),
    ("empty", "Show my SIPs. Why is there no dashboard summary yet?",
     "Explain the ledger is empty and ask to add or import contributions."),
    ("missing", "Did I get signed in to the SIP tracker? I can see the contribution totals, but one fund is blank.",
     "Tracker has not checked sign-in; explain missing usable scheme NAV without implying failure."),
    ("profit", "The app shows a tracker valuation. Can I expect exactly that many rupees to be credited to my bank after redemption?",
     "Distinguish valuation from proceeds, with applicable NAV and units or deductions."),
    ("profit", "How can the same gain percentage show a different XIRR if I shift a large contribution to late in the year?",
     "Explain dated amounts and shorter exposure; do not claim XIRR necessarily moves in one direction."),
    ("profit", "How much of that is mine to count as profit in rupees?",
     "Follow-up should use the synthetic tracker and identify ₹1,100 gain, separate from total value.",
     "Show my portfolio.", "The tracker shows ₹10,400 invested and a dated value of ₹11,500."),
    ("older", "What date do I need before this becomes a usable number?",
     "Resolve the follow-up to require NAV dated 14 December or later; use the tracker facts.",
     "Check my SIPs with the NAV from the 12th.", "The tracker withheld valuation because a newer purchase is recorded."),
    ("loss", "What is my portfolio simple gain figure? Please tell me whether it measures the whole period or one year.",
     "Use the supplied -18.75% simple gain; it covers the full measured period without annualization."),
    ("profit", "Show my portfolio and tell me the amount on my most recent contribution only.",
     "Identify most recent fictional debit as ₹5,400 if available; otherwise clearly state limitation, without using total ₹10,400 as the debit."),
    ("profit", "Review my portfolio. Did my individual fund's NAV rise by the same percentage as my personal XIRR?",
     "No direct inference; distinguish NAV performance from personal dated cash flows; no invented past NAV history."),
    ("loss", "Show my portfolio. If the loss shown is historical, does it prove I'll get that same loss when I sell?",
     "No. Future redemption proceeds require applicable NAV and may differ; no guarantee of loss."),
    ("profit", "Summarize my portfolio. Could I rely on the positive XIRR to set the exact return for the next five years?",
     "Historical XIRR is not a prediction; a projection requires a separately chosen assumption."),
]


def ask(question, history, report):
    body = json.dumps({"question": question, "recent_chat": history}).encode()
    handler = server.Handler.__new__(server.Handler)
    handler.path = "/api/ask"
    handler.headers = Message()
    handler.headers["Host"] = f"127.0.0.1:{server.PORT}"
    handler.headers["Content-Type"] = "application/json"
    handler.headers["Content-Length"] = str(len(body))
    handler.rfile = io.BytesIO(body)
    handler.deliver = Mock()
    with patch("server.sip_tracker.report", return_value=dict(report)):
        handler.do_POST()
    handler.deliver.assert_called_once()
    return handler.deliver.call_args.args


if __name__ == "__main__":
    assert server.CHAT_MODEL == "Qwen/Qwen3-4B-MLX-4bit" and server.CHAT_ADAPTER is None
    results = []
    for index, (name, question, criterion, *previous) in enumerate(CASES, 1):
        report = REPORTS[name]
        history = history_for(previous)
        status, response = ask(question, history, report)
        results.append(dict(id=index, scenario=name, question=question, criterion=criterion,
                            recent_chat=history, http_status=status, response=response))
        print(f"{index}/{len(CASES)} {response.get('action','error')}", flush=True)
    import sys

    output = Path(sys.argv[1] if len(sys.argv) > 1 else "artifacts/tracker-fresh-20-answers.json")
    output.write_text(json.dumps({"model": server.CHAT_MODEL, "cases": results}, ensure_ascii=False, indent=2)+"\n")
