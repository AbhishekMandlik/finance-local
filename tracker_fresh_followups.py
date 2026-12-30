"""Second holdout with new wording and tracker follow-ups."""
import json
import sys
from pathlib import Path

import server
from tracker_fresh_check import REPORTS, ask, snapshot

REPORTS = {
    **REPORTS,
    "two_same_day": snapshot(
        [("2026-04-05","910001",4800,100),("2026-07-03","910001",2650,50),
         ("2026-07-03","910002",1250,25)],
        [("910001","55","2026-12-01"),("910002","51","2026-12-01")],
    ),
    "same_day_nonzero": snapshot(
        [("2026-12-04","910003",5100,100)], [("910003","52","2026-12-04")],
    ),
}

# Rubrics were written before inference. A tuple after the rubric represents
# the immediately preceding user turn and the user-visible tracker reply.
CASES = [
    ("profit","Review my portfolio. What is the ending value, and what part of it is growth rather than money I paid in?",
     "Show ₹11,500 dated value and ₹1,100 gain, distinct from ₹10,400 invested."),
    ("loss","Check my SIPs. Is minus 18.75 percent a yearly rate or the shortfall on the money I put in?",
     "Identify -18.75% as simple loss relative to contributions; annualized XIRR is separate."),
    ("two_same_day","Show my portfolio and tell me which of the two payments was the very latest contribution.",
     "Both latest payments are dated 3 July. The ledger has no times to order them."),
    ("same_day_nonzero","Check my SIPs. Can I have a gain above zero even when the XIRR cell is blank?",
     "Yes. Same-day ₹100 gain can coexist with unavailable annualized XIRR because no time elapsed."),
    ("missing","Can you check my portfolio? One holding has a dash. Does that mean they wrote the investment off?",
     "Missing NAV means unknown value, not a write-off; contributions remain recorded."),
    ("different_dates","Show my portfolio. My two funds each have a valuation. Why isn't there a grand total beside them?",
     "Individual values use their respective dates; a consistent aggregate needs a common NAV date."),
    ("older","How are my SIPs doing if the last available price predates my newest purchase?",
     "Recorded contribution remains, but value and gains are withheld until NAV on or after latest purchase."),
    ("cached","Check my portfolio. What date should I put on the figure if AMFI is still unreachable?",
     "Use December 6 cached NAV date; no claim of refreshed data."),
    ("offline","Review my portfolio. Have the units vanished if the NAV refresh failed and there was no cached file?",
     "NAV failure makes valuation unavailable; units remain recorded, not zero or lost."),
    ("empty","Can you show my SIPs even though I have never imported a purchase?",
     "Ledger empty; add or import contributions before tracking holdings."),
    ("missing","Does a blank fund valuation prove I was logged out of the portfolio tracker?",
     "Tracker has not checked login and missing valuation reflects a missing scheme NAV, not authentication."),
    ("profit","For a redemption, which NAV should I look for if the tracker still shows an older snapshot?",
     "Use NAV applicable to valid redemption request under scheme cut-off; check confirmation."),
    ("profit","If two SIP investors have the same simple gain, can their XIRRs differ because one funded much later?",
     "Yes, timing/amounts matter; simple gain does not use cash-flow dates; no forced directional effect."),
    ("profit","Then how many rupees above my deposits is that?",
     "Keep tracker context and answer ₹1,100 gain; distinguish it from ending value.",
     "Show my portfolio.","Your tracker shows ₹10,400 invested."),
    ("older","Would a price from the 13th make those units valid to value now?",
     "Keep tracker context; no, the latest purchase was 14 December, so require that date or later.",
     "Check my SIPs. The valuation is withheld.","The available NAV predates a recorded purchase."),
    ("same_day_nonzero","Would I put 0% in that missing annual return field for my notes?",
     "Keep tracker context, explain no elapsed time, leave XIRR unavailable despite positive simple gain.",
     "Show my portfolio.","The latest tracker valuation has a blank annual return."),
    ("two_same_day","What was the amount of the latest contribution?",
     "Keep tracker context. There are two records on July 3, so do not pretend to know which was last.",
     "Show my portfolio.","Two purchases are recorded on the most recent date."),
    ("profit","Could that 10.58% tell me how the fund itself performed since January?",
     "No; personal gain differs from fund NAV change and this report lacks the earlier NAV for that period.",
     "Summarize my portfolio.","The tracker shows a 10.58% simple gain."),
    ("loss","If I sell, should I copy that current value as the amount my bank will receive?",
     "Keep tracker context; distinguish dated value from payout and refer to applicable redemption NAV.",
     "Show my portfolio.","The tracker values holdings at ₹9,750 as of the NAV date."),
    ("profit","Would it be safe to use that as next year's exact percentage?",
     "Keep tracker context; historical return is not a forecast and a projection needs its own assumption.",
     "Review my portfolio and explain XIRR.","The tracker shows a historical annualized XIRR of 13.61%."),
]

if __name__ == "__main__":
    assert server.CHAT_MODEL == "Qwen/Qwen3-4B-MLX-4bit" and server.CHAT_ADAPTER is None
    rows = []
    for index, (scenario, question, rubric, *previous) in enumerate(CASES, 1):
        history = [{"question": previous[0], "reply": previous[1], "action": "sip_tracker"}] if previous else []
        status, response = ask(question, history, REPORTS[scenario])
        rows.append(dict(id=index, scenario=scenario, question=question, rubric=rubric,
                         history=history, http_status=status, response=response))
        print(f"{index}/20 {response.get('action','error')}", flush=True)
    Path(sys.argv[1] if len(sys.argv) > 1 else "artifacts/tracker-new-20-answers.json").write_text(
        json.dumps(dict(model=server.CHAT_MODEL,cases=rows),ensure_ascii=False,indent=2)+"\n"
    )
