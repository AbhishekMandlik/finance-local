# Second 20-question SIP tracker check

Twenty new questions ran through the app chat handler on fictional valuation snapshots. Seven had prior tracker context. The running server was left untouched. Each rubric was set before the run, and one reviewer scored the output. Scores of 2 meet the criterion, 1 are incomplete, and 0 are materially wrong or fail the core question.

Score 26/40, with 11 complete, 4 incomplete, and 5 wrong. Five replies bypassed the tracker route.

| Case | Question | Grade | Finding |
| --- | --- | --- | --- |
| 1 | Review my portfolio. What is the ending value, and what part of it is growth rather than money I paid in? | 2 | Meets the stated criterion. |
| 2 | Check my SIPs. Is minus 18.75 percent a yearly rate or the shortfall on the money I put in? | 2 | Meets the stated criterion. |
| 3 | Show my portfolio and tell me which of the two payments was the very latest contribution. | 2 | Meets the stated criterion. |
| 4 | Check my SIPs. Can I have a gain above zero even when the XIRR cell is blank? | 1 | Correctly said same-day XIRR is unavailable, but discussed zero simple gain instead of acknowledging this fixture's positive ₹100 gain. |
| 5 | Can you check my portfolio? One holding has a dash. Does that mean they wrote the investment off? | 0 | Answered yes to a write-off question. A missing NAV leaves the holding value unknown; it does not establish a write-off. |
| 6 | Show my portfolio. My two funds each have a valuation. Why isn't there a grand total beside them? | 2 | Meets the stated criterion. |
| 7 | How are my SIPs doing if the last available price predates my newest purchase? | 2 | Meets the stated criterion. |
| 8 | Check my portfolio. What date should I put on the figure if AMFI is still unreachable? | 2 | Meets the stated criterion. |
| 9 | Review my portfolio. Have the units vanished if the NAV refresh failed and there was no cached file? | 2 | Meets the stated criterion. |
| 10 | Can you show my SIPs even though I have never imported a purchase? | 2 | Meets the stated criterion. |
| 11 | Does a blank fund valuation prove I was logged out of the portfolio tracker? | 1 | Bypassed the tracker. Said blank valuation does not prove logout, but speculated about glitches instead of stating that login was not checked and citing the missing scheme NAV. |
| 12 | For a redemption, which NAV should I look for if the tracker still shows an older snapshot? | 2 | Meets the stated criterion. |
| 13 | If two SIP investors have the same simple gain, can their XIRRs differ because one funded much later? | 0 | Plural XIRRs went to the SIP projection form. It asked for a monthly contribution, assumed return, and duration instead of explaining cash-flow timing. |
| 14 | Then how many rupees above my deposits is that? | 2 | Meets the stated criterion. |
| 15 | Would a price from the 13th make those units valid to value now? | 2 | Meets the stated criterion. |
| 16 | Would I put 0% in that missing annual return field for my notes? | 1 | Correctly said the annualized return was unavailable, but referred to zero simple gain despite the current snapshot showing ₹100 gain. |
| 17 | What was the amount of the latest contribution? | 0 | Lost tracker context and invented $1,200 on June 15, 2023. Two purchases share the latest ledger date, July 3, with no order within that day. |
| 18 | Could that 10.58% tell me how the fund itself performed since January? | 0 | Lost tracker context and called 10.58% a return since January. That figure was a personal simple gain, and fund NAV history was unavailable. |
| 19 | If I sell, should I copy that current value as the amount my bank will receive? | 0 | Reached the tracker but treated ₹9,750 of dated valuation as the bank payout. The applicable NAV for the redemption and transaction details determine proceeds. |
| 20 | Would it be safe to use that as next year's exact percentage? | 1 | Went to general chat and correctly warned against treating historical XIRR as a forecast, but did not explain the separate projection assumption. |

Full outputs and ratings are in `artifacts/tracker-new-20-answers.json` and `artifacts/tracker-new-20-scores.json`.

## Rerun after routing and explanation fixes

The same 20 questions, synthetic snapshots, chat histories, and rubrics were reused. The score rose from 26/40 to 40/40. Materially wrong answers decreased from five to zero, incomplete answers decreased from four to zero, and tracker routing misses decreased from five to zero. Nine replies changed; the 11 previously complete responses were identical. This verifies the known cases without measuring accuracy on a fresh set.

The changes preserve tracker context for terse contribution, fund performance, and future percentage follow-ups. Python handles logged-out and plural XIRR wording, distinguishes missing NAV from a write-off, explains a positive same-day simple gain alongside blank XIRR, and distinguishes tracker value from the bank payout.

Rerun with `.venv/bin/python tracker_fresh_followups.py artifacts/tracker-new-20-rerun-answers.json` using base 4B. Per-case ratings are in `artifacts/tracker-new-20-rerun-scores.json`.
