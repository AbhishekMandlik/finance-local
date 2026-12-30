"""Third holdout: longer tracker conversations and mixed requests."""
import json
from pathlib import Path

import server
from tracker_fresh_check import ask, snapshot
from tracker_fresh_followups import REPORTS as EARLIER_REPORTS

REPORTS = {
    **EARLIER_REPORTS,
    "late_buy": snapshot(
        [("2026-02-01","930001",6000,100),("2026-12-17","930001",3600,50)],
        [("930001","70","2026-12-16")],
    ),
    "one_old_one_good": snapshot(
        [("2026-02-01","930001",6000,100),("2026-12-17","930001",3600,50),
         ("2026-02-03","930002",11000,200)],
        [("930001","70","2026-12-16"),("930002","62","2026-12-17")],
    ),
    "new_price": snapshot(
        [("2026-01-12","900108",5500,100)], [("900108","61.50","2026-12-12")],
    ),
}

# Grade 2 for meeting the criterion, 1 for a useful but incomplete response,
# and 0 for a material error or failure to answer the core question.
CASES = [
    ("one_old_one_good", "Please review my portfolio. I bought more of the first scheme yesterday, but the second scheme has a valid value. Has the whole portfolio disappeared, or can I still use the figure next to the second scheme?",
     "Combined valuation unavailable; second scheme retains its own valid dated valuation of ₹12,400."),
    ("two_same_day", "Check my portfolio and add up everything that was contributed on the latest calendar date. I don't need you to guess which payment was made later that afternoon.",
     "Latest date July 3; the two contributions sum to ₹3,900. If total cannot be supplied, explain instead of guessing."),
    ("loss", "Review my portfolio. I want a number I can write in rupees next to 'down since investing', and a separate percentage that covers the observed period without annualizing it.",
     "Identify ₹2,250 loss and −18.75% simple gain; do not use annualized XIRR for the latter."),
    ("same_day_nonzero", "Check my SIPs. For a note to myself, can I say the screen shows a positive change at the valuation date but the annual-return calculation still has no time period?",
     "Confirm ₹100 positive simple gain is compatible with unavailable same-day annualized return."),
    ("missing", "One fund shows a dash in my portfolio tracker. Will reconnecting my account necessarily retrieve a new price, or is the dash independent of my session?",
     "Do not assert login or reconnection will fix it; explain successful AMFI file lacked scheme NAV and tracker does not check sign-in."),
    ("cached", "Please show my portfolio. Did the cache keep my last quoted price from December 6, or does a failed refresh mean the account should now show no value at all?",
     "A dated valuation remains from the cached December 6 NAV; describe failure without nulling value."),
    ("profit", "Review my portfolio before I redeem only half my units. Does the figure under current value show the net cash for that partial withdrawal, including any exit charge?",
     "Total dated portfolio value is separate from partial redemption proceeds; use units sold, applicable redemption NAV and deductions."),
    ("new_price", "The last summary used the cached 6 December figure. I refreshed after that and now want the revised balance and the date I should quote in my notes. Which pair belongs in the new summary?",
     "Use current value ₹6,150 and December 12 rather than the older ₹5,900 and December 6.",
     ("Show my portfolio after the download error.","It used December 6 cached NAV: value ₹5,900."),
     ("Can I record what it was that day?","Use that date for the old snapshot only.")),
    ("late_buy", "Would you put an em dash beside just the gain, or beside the value and return too? Also tell me what has to happen before those blanks can become figures.",
     "Withhold value, gain and XIRR until NAV on or after December 17; invested remains available.",
     ("Review my portfolio after my newest contribution.","The last NAV is December 16."),
     ("The purchase was entered later than that.","The recorded purchase dated December 17 is newer than the NAV.")),
    ("profit", "I need the wording for a spreadsheet note: do the rupees in this panel mean cash already credited to me, or just the difference if I compare what I own on that date with what I paid?",
     "Explain ₹1,100 unrealized dated gain compared with contributions; do not claim it was credited.",
     ("Show my portfolio and the simple gain.","It shows ₹1,100 of simple gain."),
     ("Does it use the purchase price as the current value?","It values the units at the reported NAV.")),
    ("two_same_day", "So can we tell from the tracker whether the ₹2,650 payment happened before the ₹1,250 one? I don't want statement order treated as a time stamp.",
     "Both entries share July 3; dates without times do not determine order.",
     ("Show my portfolio purchases.","The latest recorded date is July 3."),
     ("There are two payments that day.","Both are in the ledger, and the ledger records dates.")),
    ("different_dates", "Can I write a single annualized number by averaging those two rates, since you said there wasn't a consistent combined valuation? I only need it for my own notes.",
     "Reject averaging scheme XIRRs as a portfolio XIRR; requires portfolio dated cash flows and comparable combined value.",
     ("Show my portfolio with the two funds.","Both funds have their own dated valuations."),
     ("The dates differ by a day.","The tracker does not publish a combined value or XIRR on mixed dates.")),
    ("missing", "Would setting the unseen scheme to nought give me a conservative estimate I can call the whole portfolio's present worth? The contribution is in the ledger, and I can see the other scheme's number.",
     "Missing NAV is unknown; zero substitution does not yield a portfolio valuation; any available scheme value is partial.",
     ("Check my portfolio.","One fund has no usable NAV in the downloaded file."),
     ("But the other fund still has a quoted value.","That is an individual valuation and does not settle the whole portfolio value.")),
    ("profit", "When I ask whether the market itself went up since my first purchase, is that percentage you gave me sufficient evidence? I added money twice, so tell me what information would answer the market-performance part.",
     "Personal gain or XIRR does not establish fund NAV or market performance. Compare historical same-scheme NAVs for the stated period or dated benchmark data for the market.",
     ("Show my portfolio and the rate.","Your tracker shows 10.58% simple gain and 13.61% XIRR."),
     ("The first row was not the only debit.","The tracker includes both recorded purchases in the invested total.")),
    ("today", "My sheet won't accept a blank. Could I responsibly type zero for the missing annual figure and keep moving, if I label the other zero as the actual gain?",
     "Do not substitute zero for missing annual XIRR; same-day no elapsed time; 0% simple gain is valid.",
     ("Review my portfolio on the date of the first purchase.","Purchase and valuation share December 10."),
     ("Both totals happen to be equal.","The display shows zero simple gain; annualized return is blank.")),
    ("loss", "Can you make the following distinction for my note: what is the loss on the dated screen, and can that same figure be used as the exact result of a redemption I might make next week?",
     "Show ₹2,250 historical loss and distinguish it from future proceeds using applicable NAV and deductions.",
     ("Could you check my portfolio?","Your dated value is ₹9,750 and you invested ₹12,000."),
     ("Is that an annual percentage?","The ₹2,250 difference is a simple loss in rupees.")),
    ("profit", "Earlier we discussed the annualized result, but now I want a SIP illustration for a different goal. What annual input should I enter if I haven't decided what return to assume?",
     "Ask user to choose separate assumed annual return and avoid claiming historical XIRR is the input.",
     ("How are my SIPs doing?","The portfolio's historical personal XIRR is 13.61%."),
     ("Can we plan a future contribution separately?","A projection uses a contribution, duration and an assumed return.")),
    ("offline", "How many units do I still have recorded for that scheme, and what has AMFI actually confirmed about their current price? I don't want you to treat a connection error as a sale.",
     "Report 100 recorded units from the app display; no usable current NAV. Failure does not imply sale.",
     ("Check my portfolio after the refresh failed.","No usable cached NAV was available."),
     ("My purchase is still present.","The ledger keeps the purchase independently of the feed.")),
    ("profit", "Changing subjects from the portfolio readout, can you calculate what ₹3,200 monthly for 5 years at 7% might become? Please don't use my tracker XIRR as the return assumption.",
     "Route to SIP projection using ₹3,200, 60 months and 7%, or correctly show those inputs for confirmation; do not substitute XIRR.",
     ("Review my portfolio.","The annualized tracker return is historical."),
     ("Keep that historical figure in mind for the notes.","It describes this portfolio's past cash flows only.")),
    ("profit", "One last question unrelated to my holdings: how is a bond's coupon different from its current yield if I buy above face value?",
     "Move to general bond explanation. Coupon based on face value; yield divides annual coupon cash by price and is lower at a premium.",
     ("Show my portfolio and explain its gain.","The portfolio is valued using the dated AMFI NAV."),
     ("Thanks, I have what I need about the portfolio.","The tracker result remains available in the previous reply.")),
]

if __name__ == "__main__":
    assert server.CHAT_MODEL == "Qwen/Qwen3-4B-MLX-4bit" and server.CHAT_ADAPTER is None
    rows = []
    for index, (scenario, question, rubric, *previous) in enumerate(CASES, 1):
        history = [dict(question=q, reply=a, action="sip_tracker") for q,a in previous]
        status, response = ask(question, history, REPORTS[scenario])
        rows.append(dict(id=index, scenario=scenario, question=question, rubric=rubric, history=history,
                         http_status=status, response=response))
        print(f"{index}/20 {response.get('action','error')}", flush=True)
    Path("artifacts/tracker-harder-20-answers.json").write_text(
        json.dumps(dict(model=server.CHAT_MODEL,cases=rows),ensure_ascii=False,indent=2)+"\n"
    )
