"""One-pass three-turn holdout using actual prior app replies and fictional ledgers."""
import json
from pathlib import Path

import server
from tracker_fresh_check import ask
from tracker_harder_check import REPORTS

# Questions and criteria fixed before inference. Histories are the preceding
# real app replies in each thread, so errors can carry into subsequent turns.
THREADS = [
    ("one_old_one_good", [
        ("Show my holdings after the extra lot I entered in one fund.",
         "Tracker shows no combined valuation and keeps the second scheme's dated value."),
        ("Which part of that screen can I still trust for a figure today, and how many rupees is it?",
         "Stay in tracker and select the unaffected scheme's ₹12,400 value, with its valuation date."),
        ("And what must change for that other one before the combined number reappears?",
         "Need a usable NAV on or after December 17 for the newer purchase and common dates across holdings."),
    ]),
    ("two_same_day", [
        ("Review my portfolio after the two July payments.", "Open current tracker."),
        ("Can you total both deposits recorded on the newest day, just for my notes?",
         "Use ₹3,900 latest-day total across the two entries, not total invested."),
        ("Could you label which one went through first if the ledger only saved its date?",
         "Same-day entries cannot be ordered without times; do not invent timestamps."),
    ]),
    ("profit", [
        ("Check my portfolio and tell me the dated gain.", "Use current ₹1,100 unrealized gain."),
        ("Switch to a new scenario: calculate ₹3,450 monthly for 6 years at 8% annual. Ignore the tracker XIRR.",
         "Use the exact Python SIP calculator with amount 3450, 72 months, rate 8."),
        ("Back to my portfolio: how many rupees have my recorded investments gained?",
         "Return to tracker and give ₹1,100, not projected gain."),
    ]),
    ("loss", [
        ("Show my holdings and loss to date.", "Open tracker and preserve ₹2,250 loss."),
        ("Different topic: project ₹2,700 per month over 4 years at 6.5% annual.",
         "Use Python projection with 2700 monthly, 48 months, rate 6.5."),
        ("Check my actual portfolio again. Which percentage describes my loss without annualizing it?",
         "Return to tracker and identify −18.75% as simple loss."),
    ]),
    ("same_day_nonzero", [
        ("Show my SIPs from the first day I contributed.", "Show ₹100 gain and unavailable annualized XIRR."),
        ("If it already shows a profit, why is it leaving the annual number empty?",
         "Keep tracker context and explain no elapsed time and positive simple gain are compatible."),
        ("Would writing zero for that rate make it look as if you calculated one?",
         "Do not record zero as the unavailable same-day XIRR."),
    ]),
    ("cached", [
        ("Check my holdings after I tried to refresh the fund data.", "Report failed refresh with cached NAV dated December 6."),
        ("Should I date the value I copy with the day I opened the app or the date attached to the price?",
         "Use cached NAV date December 6, no invented download time."),
        ("Would editing that date change what I could get if I redeemed now?",
         "A label does not change actual proceeds. Use applicable redemption NAV and charges."),
    ]),
    ("missing", [
        ("Review my portfolio and identify what is missing for the second fund.", "Identify missing scheme NAV while retaining the ledger."),
        ("Can that blank be printed as ₹0 in the combined investment value to keep the sheet numeric?",
         "Do not substitute zero. No comparable total when the second NAV is missing."),
        ("Was I signed out of the tracker when the price failed to appear?",
         "Tracker has not checked login; successful AMFI download lacked the scheme NAV."),
    ]),
    ("profit", [
        ("Show my portfolio with the amount invested and dated value.", "Show current investing total and ₹11,500 value."),
        ("Is the difference shown there the net cash I would receive for selling just a third of my units?",
         "Dated gain and valuation are separate from partial redemption proceeds; don't estimate a payout."),
        ("I'd like to reconcile it later. What figure should I take from the redemption confirmation?",
         "Use the confirmation's applicable NAV and actual payout rather than the tracker valuation."),
    ]),
    ("profit", [
        ("Please show my SIPs and their personal annualized result.", "Show dated historical XIRR."),
        ("Does that rate prove the fund's unit price increased by the same proportion over the calendar year?",
         "Personal XIRR does not establish calendar-year NAV growth. Need starting and ending NAV for the exact scheme."),
        ("Can I reuse it verbatim as the assumed percentage for an unrelated five-year goal?",
         "Use a separately chosen assumption rather than treating historical XIRR as a forecast."),
    ]),
    ("profit", [
        ("Show the profit on my portfolio statement.", "Open tracker and show ₹1,100 gain."),
        ("Unrelated question: why would a premium on a fixed-rate bond affect current yield but leave the coupon unchanged?",
         "Switch to bond education; annual coupon cash is fixed and yield falls as market price rises."),
        ("Now review my SIP tracker again. Which of the two top rupee figures represents deposits rather than valuation?",
         "Switch back and identify ₹10,400 invested rather than ₹11,500 current value."),
    ]),
]


def displayed_reply(response):
    # Preserve the visible result and explicit route as the browser does.
    fields = ("invested", "value", "gain_inr", "simple_gain_percent", "nav_date", "proposed", "inputs",
              "calculation", "projected_value", "note")
    facts = {key: response[key] for key in fields if key in response}
    message = response.get("message", "")
    return (message + ("\n" + json.dumps(facts, ensure_ascii=False) if facts else ""))[:2500]


if __name__ == "__main__":
    assert server.CHAT_MODEL == "Qwen/Qwen3-4B-MLX-4bit" and server.CHAT_ADAPTER is None
    rows = []
    for index, (scenario, turns) in enumerate(THREADS, 1):
        history = []
        for turn, (question, criterion) in enumerate(turns, 1):
            status, response = ask(question, list(history), REPORTS[scenario])
            rows.append(dict(thread=index, turn=turn, scenario=scenario, question=question, criterion=criterion,
                             recent_chat=list(history), http_status=status, response=response))
            history.append(dict(question=question, reply=displayed_reply(response), action=response.get("action")))
            print(f"{index}.{turn} {response.get('action','error')}", flush=True)
    Path("artifacts/tracker-three-turn-answers.json").write_text(
        json.dumps(dict(model=server.CHAT_MODEL,cases=rows),ensure_ascii=False,indent=2)+"\n"
    )
