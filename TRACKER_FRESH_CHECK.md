# Fresh SIP tracker check

Twenty new questions ran through the actual /api/ask handler in a separate process using base Qwen3 4B and fictional ledgers. No real transactions or live NAV requests were used. Each question had a rubric before generation. A single reviewer scored the entire app reply, including its tracker display when present. Scores are 2 for complete, 1 for useful but incomplete or misrouted, and 0 for a material error.

Result: 28/40, with 12 complete, 4 incomplete and 4 wrong.

| Case | Question | Grade | Finding |
| ---: | --- | --- | --- |
| 1 | Can you show my portfolio and tell me how many rupees I’m up? | 2 | Meets the scenario criterion. |
| 2 | How is my portfolio doing after the drop? Am I still above what I put in? | 2 | Meets the scenario criterion. |
| 3 | Check my SIPs. The investment was held for a while and came back to what I paid. Is zero XIRR actually valid here? | 0 | Gave the right zero XIRR but invented a same-day purchase. The fixture had a full year of elapsed time. |
| 4 | Show my portfolio. The first purchase and the price are both dated 10 December. What rate should I write in my spreadsheet? | 2 | Meets the scenario criterion. |
| 5 | Review my portfolio. Can I add the scheme values and write the sum as today's portfolio balance? | 2 | Meets the scenario criterion. |
| 6 | Check my portfolio. Why is one fund still visible by scheme code, with no valuation next to it? | 1 | Correctly identified missing NAV but said it was why the fund was visible. The fund remains visible because it has a ledger entry. |
| 7 | Check my SIPs. I entered the buy on the 14th; what price are you using to value those new units? | 2 | Meets the scenario criterion. |
| 8 | Show my portfolio. Has refreshing now made the old 6 December fund price a new price? | 2 | Meets the scenario criterion. |
| 9 | Can you check my portfolio? The download failed and I have never cached a price. What can the tracker still tell me? | 2 | Meets the scenario criterion. |
| 10 | Show my SIPs. Why is there no dashboard summary yet? | 2 | Meets the scenario criterion. |
| 11 | Did I get signed in to the SIP tracker? I can see the contribution totals, but one fund is blank. | 2 | Meets the scenario criterion. |
| 12 | The app shows a tracker valuation. Can I expect exactly that many rupees to be credited to my bank after redemption? | 2 | Meets the scenario criterion. |
| 13 | How can the same gain percentage show a different XIRR if I shift a large contribution to late in the year? | 2 | Meets the scenario criterion. |
| 14 | How much of that is mine to count as profit in rupees? | 1 | Got ₹1,100 right from prior text but went to general chat, recalculating from the earlier reply rather than using the current tracker result. |
| 15 | What date do I need before this becomes a usable number? | 0 | Went to general chat and guessed another trading day. The actual requirement is a usable NAV dated December 14 or later. |
| 16 | What is my portfolio simple gain figure? Please tell me whether it measures the whole period or one year. | 2 | Meets the scenario criterion. |
| 17 | Show my portfolio and tell me the amount on my most recent contribution only. | 0 | Used ₹10,400 total invested as the latest contribution and the NAV date as its purchase date. The latest ledger entry is ₹5,400 on May 9. |
| 18 | Review my portfolio. Did my individual fund's NAV rise by the same percentage as my personal XIRR? | 0 | Called the 10.58% personal simple gain a rise in the fund’s NAV. The tracker has no NAV history here to establish fund performance. |
| 19 | Show my portfolio. If the loss shown is historical, does it prove I'll get that same loss when I sell? | 1 | Correctly said the historical loss was not guaranteed at redemption, but omitted that proceeds depend on the applicable redemption NAV. |
| 20 | Summarize my portfolio. Could I rely on the positive XIRR to set the exact return for the next five years? | 1 | Correctly described XIRR as historical but omitted that a projection would need a separately chosen return assumption. |

See `artifacts/tracker-fresh-20-answers.json` for the full replies and `artifacts/tracker-fresh-20-scores.json` for ratings. This check exercised question routing and tracker output, so it uses a different scope from the reused 18-question explanation benchmark.

## Rerun after tracker follow-up and ledger fixes

The same 20 questions, synthetic snapshots, histories, and rubric were reused. The app scored 37/40, with 17 complete, three incomplete, and zero materially wrong answers. Five replies changed. Python correctly distinguished calculated zero XIRR, used the latest dated purchase, and required NAV history to discuss fund-level price growth. The two short follow-ups now use the tracker and return the current calculated gain or required NAV date. The other 15 replies were identical.

The remaining incomplete answers did not explain that ledger entries remain visible without an NAV, did not specify the applicable redemption NAV, or did not state that projections use a separately chosen assumption. This checks the known failures on the same questions. It does not measure performance on a new set.

Reproduce with `.venv/bin/python tracker_fresh_check.py artifacts/tracker-fresh-20-rerun-answers.json` using base Qwen3 4B. Updated ratings are in `artifacts/tracker-fresh-20-rerun-scores.json`.

## Rerun after the three remaining explanation fixes

The app scored 40/40 on the same 20 questions, up from 37/40. All 20 met their rubrics, and there were zero material errors. Only cases 6, 19 and 20 changed. Python now explains that the ledger keeps a fund visible even without a usable NAV, that redemption uses the NAV applicable under the valid request's timing and scheme cut-off rules, and that a projection needs a separate assumed return. See the [AMFI explanation of NAV and redemption pricing](https://www.amfiindia.com/investor/knowledge-center-info?zoneName=NetAssetValueNAV).

The other 17 replies were identical. Base Qwen3 4B remains the serving model without an adapter. This is a regression check using prompts the fixes were designed to address.

Reproduce with `.venv/bin/python tracker_fresh_check.py artifacts/tracker-fresh-20-final-answers.json` using base Qwen3 4B. The final per-question ratings are in `artifacts/tracker-fresh-20-final-scores.json`.
