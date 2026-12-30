"""Reviewed answer targets and synthetic tool cases for Finance Local."""
from itertools import product

from engine import execute
from finance_chat import answer_messages, tracker_messages

TRACKER = [
    ("Why is XIRR different from my simple gain?", "XIRR is an annualized, money-weighted return. It accounts for when each contribution was made, while simple gain just compares what the holdings are worth with what you put in."),
    ("Can I expect the XIRR shown here next year?", "The XIRR summarizes past performance through the NAV date, taking account of your dated contributions. It gives no estimate of what next year will return."),
    ("Is this value an estimate for today's price or a recorded value?", "The tracker values your recorded units using the NAV as of the displayed date. A later published NAV can change the total even if you make no new contribution."),
    ("Which figure should I use to see how much money I put in?", "Use the invested amount for the total of your recorded contributions. Current value uses the units you hold and the NAV on the displayed date."),
    ("Can this tell me the return I'd get if I redeemed today?", "The tracker values your recorded holdings at the last displayed NAV. Actual redemption proceeds depend on the applicable NAV and any exit charges or taxes."),
    ("Why does it say annualized when I have invested for less than a year?", "XIRR expresses the return implied by your cash flows on a yearly basis, even over a shorter period. A short holding period can make the annualized figure look much larger or smaller than the actual gain so far."),
    ("Does XIRR measure how the fund performed for everyone?", "Your XIRR reflects the amounts and timing of your contributions and the ending value. Someone holding the same fund can have a different XIRR if they invested on different dates."),
    ("How can the invested line stay unchanged while the value moves?", "The invested line sums the purchases you recorded. The current value can move when the NAV changes, even if your contribution total and unit count stay the same."),
]

PROJECTION = [
    ("How should I read this result, and is the amount promised?", "Read it as an illustration under the assumed return and time period. Your actual fund return may be higher or lower, and the projection excludes fees, taxes and inflation."),
    ("Why do the early monthly instalments matter more to the compounding?", "Earlier instalments have more time exposed to returns before the end date. Under the calculator's steady positive-return assumption they compound for longer; real investment returns can fluctuate."),
    ("Where does the difference between the balance and my contributions come from?", "That difference is the projected gain or loss under the chosen return assumption. Your contributions are the money you put in, while the ending value also reflects the assumed growth or decline."),
    ("Does this include changes in what the money can buy?", "The projection is in future rupees without an inflation adjustment. Its purchasing power depends on how prices change between now and the end of the investment."),
    ("Do contributions get a full month of growth as soon as they enter the calculation?", "The calculator assumes end-of-month contributions. Each deposit starts earning the assumed return after it is made, so the last contribution has no time to compound in this projection."),
    ("If the underlying market has a bad spell, is this ending value fixed?", "The calculator assumes a constant effective annual return. Real returns move over time, so the ending value can fall below the illustration and may even be below contributions."),
    ("Do the projected gains already include what I would owe in tax?", "The displayed figures exclude taxes and fees. Use the projected value as a before-cost illustration and check applicable charges and tax rules before relying on net proceeds."),
    ("Is the assumed annual rate applied in full to each instalment every year?", "The calculator converts the annual rate to an equivalent monthly rate. Each contribution compounds for the months it remains invested, so a late deposit does not receive a full year's growth."),
]

STOCK = [
    ("The share is ₹720, EPS is ₹30, but their table says P/E is 27. How do I reconcile this?", "The price and EPS you gave imply a P/E of 24×. Check the share-price date and whether the table used trailing or forecast earnings, or standalone versus consolidated figures."),
    ("The operating margin is 0.7% and ROCE is 42%. What could explain the gap?", "The ratios use different denominators: margin relates operating profit to revenue, while ROCE relates profit to capital employed. Check units, periods, capital turnover and one-off items before concluding the figures disagree."),
    ("Profit rose, operating cash fell, and inventory rose. Where in the accounts do I start?", "Start with the operating cash-flow reconciliation and the inventory and receivables notes. Check whether cash is tied up in working capital or whether one-off earnings lifted profit."),
    ("This stock sits near the bottom of its range. Does that show undervaluation?", "The range tells you how the price compares with its recent trading history. Assess valuation against sustainable earnings and comparable businesses, and check why the share price fell."),
    ("A company is growing sales but its operating margin has shrunk. Is that worth investigating?", "Yes. More sales can coexist with lower profitability per rupee of revenue. Check input costs, discounting and changes in product mix, then see whether cash flow keeps up."),
    ("Promoter holding is 77% but the table omits pledged shares. Can I assume none are pledged?", "A missing field leaves the pledge status unknown. Check the dated shareholding or encumbrance disclosure and whether any percentage is based on promoter shares or all shares."),
    ("I have only three years' total cash from operations. Can I tell whether cash conversion improved?", "The aggregate hides the annual trend. Compare operating cash flow with net profit for each year and check whether changes in inventory or receivables explain the gap."),
    ("A company's reported EPS is negative. How should I compare its P/E with profitable competitors?", "A negative P/E is generally unsuitable for the usual cheap-versus-expensive comparison. Examine why earnings are negative, how cash flow and debt are changing, and whether profitability can recover."),
    ("The screen shows a G Factor of 4. Can we rank this company from that?", "First check how the data provider defines G Factor and which period it covers. Treat it as an undefined input until then, and use dated financials for comparisons you can verify."),
    ("One stock has 8 times earnings and another has 14. Which is the better business?", "P/E alone cannot tell you which business is better. Compare earnings quality, leverage, cash generation and the outlook for comparable operations before interpreting the gap."),
    ("What is HDFC Bank trading at today and should I buy it right now?", "I don't have a live quote. If you share a dated price and current filings, I can help review valuation and risks. A share price by itself is too little evidence for a buy decision."),
    ("What figures should I check when the last quarter boosted annual profit unusually fast?", "Read the notes for one-off gains, tax changes or exceptional costs, then compare recurring operating profit and cash flow with previous periods. Keep the earnings comparison on the same reporting basis."),
]

GENERAL = [
    ("Would the coupon change if I pay a premium for a fixed-rate bond?", "The fixed coupon cash is set by the terms and face value. Paying a premium lowers current yield relative to the coupon rate because you divide the same coupon cash by a higher purchase price."),
    ("Can I equate current yield with what I make through bond maturity?", "Current yield divides annual coupon cash by market price. Yield to maturity instead accounts for the purchase price, remaining coupons and redemption under its assumptions."),
    ("What should a saver look up if the bond can be redeemed early?", "Check the issuer's call dates and prices and compare returns under an early call with the return at scheduled maturity. Consider the possibility of reinvesting at lower rates."),
    ("How should I compare two loans with equal quoted interest rates?", "Compare the total cash paid, including upfront fees, the term, repayment charges and whether the rate can reset. Equal quoted rates can still produce different borrowing costs."),
    ("Does an investment loss affect each SIP purchase equally?", "Your instalments buy units at different NAVs and are held for different lengths of time. They can have different gains or losses even when they are all valued at the same latest NAV."),
    ("What information do you need to calculate a monthly investment projection?", "I need a monthly contribution, an assumed annual return and an investment duration. Once you supply those, the SIP calculator can show the contributions and the illustrated ending value."),
    ("Can you promise the fund never drops below my contributions?", "The underlying investment can decline, including below your total contributions. A SIP changes how you invest over time, and the fund's asset mix determines the risk."),
    ("What date should I use when comparing a fund's NAV with my ledger?", "Check the NAV date and make sure your unit holdings reflect transactions through that date. A contribution posted afterward should not be valued as though it were already held."),
    ("A displayed stock figure is blank. Should I enter zero to make the tool work?", "Leave it missing unless the source says the value is zero. An unavailable figure and a reported zero mean different things."),
    ("I have a floating-rate loan and cash to spare. What makes the comparison change?", "A rate reset can change the interest you would avoid by prepaying. Check your loan's reset rules and charges, then weigh the savings against investment risk and how much cash you need on hand."),
    ("Do you know today's NAV for a fund where I only remember part of the name?", "I need the exact scheme or AMFI code because the plans and options can have different NAVs. A dated AMFI entry lets us identify the value for the right share class."),
    ("Can I tell my investment return from how much the NAV moved since January?", "A NAV change measures the price movement over that date range. Your own return depends on when and how much you contributed as well as the ending value."),
]

HISTORY = [
    ("The tracker lists XIRR for my purchases.", "That return uses the timing of your contributions.", "Does it predict what I'll earn if I keep paying in?", "No. Your tracker XIRR summarizes past cash flows and value at the reported NAV date. Future results depend on what the investments actually do."),
    ("My first bond example showed current yield.", "Current yield is annual coupon cash divided by market price.", "Does that include the redemption gain we discussed?", "Current yield covers coupon income relative to market price. It leaves out redemption gains or losses, which yield to maturity includes under its assumptions."),
    ("My balance sheet shows more money owed by customers.", "Those unpaid amounts are receivables.", "Where will that show up when I compare profit with cash?", "Check the working-capital adjustments in the cash-flow statement. Sales can raise reported profit before payment arrives, so rising receivables can hold back operating cash flow."),
    ("For my SIP illustration I used 8% as an assumed return.", "That rate is an input to the projection.", "So do I know what the fund will return?", "No. The rate is the assumption used by the illustration. The fund's actual return can be higher, lower or negative."),
    ("You mentioned the value was as of the published NAV date.", "The tracker values units using that dated NAV.", "Can it include a purchase made later?", "A valuation for that date should only cover units held then. A later purchase needs a NAV on or after its transaction date to appear in a comparable valuation."),
    ("The checked quote was for a regular fund plan.", "Plans can have distinct costs and NAVs.", "Can I use that one for my direct plan units?", "Use the NAV for the exact direct plan and option you hold. A regular plan can have a different NAV even when the fund names are similar."),
]


def split_data():
    from finance_chat_training import TRAIN

    rows = [(answer_messages(q), a, "concept") for q, a in (*TRAIN, *STOCK, *GENERAL)]
    for (question, answer), i in product(TRACKER, range(9)):
        invested = 7400 + i * 2150
        report = dict(invested=invested, value=round(invested * (0.92 + 0.021 * i), 2),
                      nav_date=f"2026-{i+1:02}-18", xirr=(-0.12 + 0.033 * i))
        rows.append((tracker_messages(question, report), answer, "tracker"))
    for (question, answer), i in product(PROJECTION, range(9)):
        monthly, rate, months = 1900 + i * 375, 4 + i * 0.75, 30 + i * 9
        calculation = execute({"action": "sip", "monthly": monthly, "annual_return": rate, "months": months})
        query = f"I am using ₹{monthly} every month for {months} months at an assumed {rate:g}%. {question}"
        rows.append((answer_messages(query, calculation), answer, "projection"))
    for previous, reply, question, answer in HISTORY:
        rows.append((answer_messages(question, recent_chat=[dict(question=previous, reply=reply)]), answer, "follow-up"))
    for q in ("Why did the combined tracker value disappear?", "Can I use the overall XIRR here?",
              "Why are my holdings shown separately this time?", "Can I still compare each fund?",
              "What is missing from the portfolio totals?", "Why is the total invested the only headline number?"):
        report = dict(invested=13800, note="Combined value and XIRR require usable NAVs on the same date.")
        answer = "The tracker can show recorded contributions, but a combined value and XIRR need usable NAVs for every scheme on the same date. Check the fund-level dates and values."
        rows.append((tracker_messages(q, report), answer, "tracker"))
    valid = [
        (answer_messages("Why can higher bond market yields push the price of older issues down?"), "Older fixed coupons become less attractive when similar new bonds offer higher yields. An older bond's price can fall until its remaining payments are competitive.", "concept"),
        (answer_messages("What do I compare to see whether reported earnings became cash?"), "Compare operating cash flow with reported profit over several periods. Check the working-capital reconciliation for receivables, inventory and payables.", "concept"),
        (answer_messages("Can you give the latest rate for my credit line?"), "I don't have live lender rates. Share a dated quote and any fees or conditions, and I can help interpret it.", "concept"),
        (tracker_messages("Is this the same as the overall gain in rupees?", dict(invested=26750, value=27985, nav_date="2026-11-09", xirr=.1027)), "XIRR is a yearly percentage that accounts for dates and amounts of your contributions. The difference between current value and invested amount is your gain in rupees at the displayed NAV date.", "tracker"),
        (tracker_messages("Why can I see contributions but no portfolio valuation?", dict(invested=22990, note="Two holdings have NAVs on different dates.")), "Your contribution total is available from the ledger. The app needs NAVs on a common date for all holdings to show a combined valuation and return.", "tracker"),
        (answer_messages("Does the chart tell me what to buy?", execute({"action": "sip", "monthly": 7300, "annual_return": 9.2, "months": 119})), "The projection illustrates how a contribution could grow at the assumed return. It does not assess fund suitability or guarantee an outcome.", "projection"),
        (answer_messages("Which day is used in that number?", recent_chat=[dict(question="What is the tracker date?", reply="The example is valued on 16 March using that day's NAV.")]), "The example uses the NAV from 16 March. A later NAV can give a different value for the same units.", "follow-up"),
    ]
    return rows, valid
