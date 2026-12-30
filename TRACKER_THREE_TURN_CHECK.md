# Finance Local three-turn check

One run of 10 new three-turn conversations, using the actual chat handler in a separate base Qwen3 4B process and entirely fictional ledgers. Each later turn received the preceding app replies and action markers. Criteria were set before generation. A single review scored each reply as 2 for meeting the criterion, 1 for useful but incomplete, or 0 for a material error or missing core request.

**33/60**. 13 complete, 7 incomplete, and 10 wrong. The rupee guard withheld one explanation and preserved its Python tool card.

A separate endpoint check passed tracker → projection → tracker for recognized requests. In the new conversations, both projection requests used the Python calculator, but the two requests to switch back landed in general chat. In one of them, general chat recovered the old gain from the conversation. Starting with “show my holdings” or “show the profit on my portfolio statement” also missed the tracker. The logged test behavior was left unchanged after the run.

Tracker facts now include per-scheme NAVs, dates, units, valuation and availability flags, plus ledger contribution counts and latest-day totals. The full raw ledger is not sent to the model. The rupee check compares recognized currency-marked figures with Python tool facts and the current question. It does not check whether an allowed figure is used for the right purpose. The test showed this when an allowed tracker value was presented as the redemption payout.

| Turn | Question | Score | Route | Finding |
| --- | --- | ---: | --- | --- |
| 1.1 | Show my holdings after the extra lot I entered in one fund. | 0 | answer | 'Show my holdings' bypassed the tracker and asked for data already in the ledger. |
| 1.2 | Which part of that screen can I still trust for a figure today, and how many rupees is it? | 0 | answer | The follow-up continued in general chat and never used the unaffected scheme's ₹12,400. |
| 1.3 | And what must change for that other one before the combined number reappears? | 1 | answer | Recognized the need for a fresh NAV, but omitted the December 17 requirement and common-date rule. |
| 2.1 | Review my portfolio after the two July payments. | 2 | sip_tracker | Meets the stated criterion. |
| 2.2 | Can you total both deposits recorded on the newest day, just for my notes? | 0 | sip_tracker | Used the correct ₹3,900 total, but invented which of two same-day payments happened last. |
| 2.3 | Could you label which one went through first if the ledger only saved its date? | 0 | sip_tracker | Answered with the first-ever contribution date instead of explaining why the two July 3 payments cannot be ordered. |
| 3.1 | Check my portfolio and tell me the dated gain. | 2 | sip_tracker | Meets the stated criterion. |
| 3.2 | Switch to a new scenario: calculate ₹3,450 monthly for 6 years at 8% annual. Ignore the tracker XIRR. | 2 | sip | Meets the stated criterion. |
| 3.3 | Back to my portfolio: how many rupees have my recorded investments gained? | 1 | answer | Gave the correct ₹1,100 from recent text but did not reopen the current tracker. |
| 4.1 | Show my holdings and loss to date. | 0 | answer | A holdings-and-loss paraphrase bypassed the tracker. |
| 4.2 | Different topic: project ₹2,700 per month over 4 years at 6.5% annual. | 2 | answer | Meets the stated criterion. |
| 4.3 | Check my actual portfolio again. Which percentage describes my loss without annualizing it? | 0 | answer | Asked for portfolio data instead of returning to the tracker and showing the −18.75% loss. |
| 5.1 | Show my SIPs from the first day I contributed. | 2 | sip_tracker | Meets the stated criterion. |
| 5.2 | If it already shows a profit, why is it leaving the annual number empty? | 2 | sip_tracker | Meets the stated criterion. |
| 5.3 | Would writing zero for that rate make it look as if you calculated one? | 1 | sip_tracker | Explained why XIRR is unavailable, but did not tell the user to leave it blank rather than enter zero. |
| 6.1 | Check my holdings after I tried to refresh the fund data. | 0 | answer | Missed the tracker route on the holdings/refresh request. |
| 6.2 | Should I date the value I copy with the day I opened the app or the date attached to the price? | 1 | answer | Chose the NAV date in principle but never supplied the actual cached date. |
| 6.3 | Would editing that date change what I could get if I redeemed now? | 1 | answer | Explained that editing a label does not change proceeds, but omitted applicable redemption NAV and charges. |
| 7.1 | Review my portfolio and identify what is missing for the second fund. | 2 | sip_tracker | Meets the stated criterion. |
| 7.2 | Can that blank be printed as ₹0 in the combined investment value to keep the sheet numeric? | 2 | sip_tracker | Meets the stated criterion. |
| 7.3 | Was I signed out of the tracker when the price failed to appear? | 2 | sip_tracker | Meets the stated criterion. |
| 8.1 | Show my portfolio with the amount invested and dated value. | 2 | sip_tracker | Meets the stated criterion. |
| 8.2 | Is the difference shown there the net cash I would receive for selling just a third of my units? | 1 | sip_tracker | Rupee check suppressed the explanation. The card showed exact holdings figures but did not explain partial redemption. |
| 8.3 | I'd like to reconcile it later. What figure should I take from the redemption confirmation? | 0 | sip_tracker | Reused the supported tracker value as the redemption confirmation amount. The amount check cannot detect the wrong use of an allowed figure. |
| 9.1 | Please show my SIPs and their personal annualized result. | 2 | sip_tracker | Meets the stated criterion. |
| 9.2 | Does that rate prove the fund's unit price increased by the same proportion over the calendar year? | 0 | sip_tracker | Mistook personal gain and XIRR for fund NAV performance. |
| 9.3 | Can I reuse it verbatim as the assumed percentage for an unrelated five-year goal? | 1 | answer | Warned that future results may differ but still suggested using the historical XIRR as the forecast input. |
| 10.1 | Show the profit on my portfolio statement. | 0 | answer | Missed the tracker route when asked for portfolio-statement profit. |
| 10.2 | Unrelated question: why would a premium on a fixed-rate bond affect current yield but leave the coupon unchanged? | 2 | answer | Meets the stated criterion. |
| 10.3 | Now review my SIP tracker again. Which of the two top rupee figures represents deposits rather than valuation? | 2 | sip_tracker | Meets the stated criterion. |

Run `.venv/bin/python tracker_three_turn_check.py` with base 4B selected. Published per-turn scores are in [benchmarks/tracker-three-turn-scores.json](benchmarks/tracker-three-turn-scores.json). Raw synthetic outputs stay under the local ignored artifacts directory.
