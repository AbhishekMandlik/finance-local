"""Train an answer-writing adapter separately from the calculator router."""
from argparse import Namespace

import numpy as np
from mlx_lm.lora import CONFIG_DEFAULTS, train_model

from ambiguity_screen import render_prompt
from ambiguity_yes_no_training import TokenDataset
from engine import MODEL
from finance_chat import ADAPTER, FinanceChat, messages_for

TRAIN = (
    ("What is a SIP?", "A systematic investment plan invests a set amount at regular intervals, usually in a mutual fund. It describes how you invest. The fund you choose determines what you own and how much risk you take."),
    ("Will a long SIP definitely make money?", "A longer SIP gives the investment more time, but profit is uncertain. The underlying fund can lose value, and your result depends on market returns, fees and when you sell."),
    ("Why does my SIP projection change when I change the rate?", "The rate is an assumption that changes how each contribution compounds. Earlier contributions have more time to grow. Use several return assumptions to see how sensitive the projection is."),
    ("Do I earn a full year's return on every SIP payment?", "Each payment is invested on a different date. In a monthly SIP, the first payment has more time to earn a return than the last. A projection needs to account for those separate contributions."),
    ("Does an SIP remove market risk?", "Regular investing spreads purchases over time. It can reduce dependence on a single entry date, but the underlying investment can still fall and your capital remains at risk."),
    ("Why did the fund return and my SIP return differ?", "A fund return measures performance over a specified period. Your SIP return depends on the timing and size of your contributions and withdrawals. A cash-flow-based measure such as XIRR can help describe your experience."),
    ("Does a bond coupon give me the return I'll earn?", "The coupon determines the interest paid on face value. Your return also depends on what you paid, when you sell or redeem, any missed payments and the treatment of coupons."),
    ("What does current yield tell me about a bond?", "Current yield is the annual coupon cash divided by the bond's market price. It describes coupon income relative to what you pay. It leaves out price changes and any gain or loss at redemption."),
    ("Can a bond's price fall even if the coupon is fixed?", "Yes. When market yields rise, a fixed-rate bond's existing payments become less attractive, so its price generally falls. Changes in the issuer's credit quality or the bond's liquidity can also move the price."),
    ("Does a high bond rating remove all risk?", "A high rating reflects an assessment of credit quality. It can change, and you can still face price changes, difficulty selling, or reinvestment risk. Read the bond terms and check the issuer's ability to repay."),
    ("What is a callable bond?", "A callable bond lets the issuer redeem it early under specified terms. That can shorten the time you receive coupons and leave you reinvesting when available rates are lower."),
    ("My bond matures next year. Can I assume I can sell it today at face value?", "A bond's sale price before maturity depends on market yields, credit quality and liquidity. Face value is the amount used for redemption under the bond's terms, provided the issuer pays as agreed."),
    ("Explain P/E in plain English.", "P/E divides the stock price by earnings per share. It shows how much investors pay for one unit of earnings. Compare firms with similar businesses and check whether the earnings are representative."),
    ("This stock has a lower P/E than its peers. Is it cheap?", "A lower P/E can reflect lower expectations, higher risk or unusually strong recent earnings. Check how durable its margins and earnings are, then compare debt and operating cash flow with those of peers."),
    ("Why can net profit rise while operating cash flow falls?", "Profit records revenue and expenses when they are recognised. Cash can arrive later. Look for receivables or inventory growing faster than sales, and compare operating cash flow with profit over several periods."),
    ("How do I read debt-to-equity for a stock?", "Debt-to-equity compares borrowings with shareholders' equity under the source's definition. Check the company's industry, ability to cover interest, repayment schedule and cash generation alongside the ratio."),
    ("What does promoter pledging mean?", "Promoters can pledge some of their shares as collateral. If the lender enforces the pledge, the associated sale can affect the share price or ownership. Check the size, trend and definitions in the filings."),
    ("Can high ROE be misleading?", "A high return on equity can come from strong profits, high leverage or a small equity base. Compare it with cash generation, leverage and returns on capital over time."),
    ("What should I look at before buying a share?", "Understand what the company sells and how it earns money. Check several years of margins, operating cash flow and debt, then compare its valuation with realistic expectations and similar companies."),
    ("Can you tell me today's price and P/E for this company?", "I need the company name and a dated quote or filing. If you share its price and earnings per share for a stated period, I can explain the ratio and help interpret it."),
    ("Is it sensible to invest my emergency savings in equity?", "Emergency savings are meant to be available on short notice. Equity can fall just when you need the money. Consider how much cash you need accessible and how long you can leave other money invested."),
    ("How does inflation change my savings goal?", "Inflation reduces what a given amount can buy. Define the goal in today's money, then use an explicit inflation assumption to estimate its future cost. Try more than one assumption if the target is far away."),
    ("What does diversification do?", "Diversification spreads exposure across investments that respond differently to events. It can reduce the impact of a single holding doing badly, though it cannot eliminate market-wide losses."),
    ("What makes a low EMI misleading?", "A low EMI can come from stretching the loan over more months. Compare total interest, fees and repayment flexibility alongside the instalment amount."),
    ("How should I decide between repaying debt and investing extra savings?", "Start with the interest and fees you would avoid by repaying the debt. Compare that with the uncertain investment return, check any prepayment charges and keep enough cash for near-term needs."),
    ("Does a high dividend yield mean good income next year?", "Dividend yield uses a past or expected dividend divided by price. Dividends can change, and a falling share price can make the yield look high. Check cash flow, debt and dividend history."),
    ("What tax will I pay on a mutual fund sale?", "It depends on the fund category, acquisition and sale dates, and the tax rules that apply to that period. Share those details and check the relevant official rules before relying on an estimate."),
    ("How do I tell whether an investment return is guaranteed?", "Read the product terms and identify who is obliged to pay, what is covered and under what conditions. A projection or advertised historical return is an illustration, and market-linked products can lose money."),
)
VALID = (
    ("How can a bond still lose value when it pays every coupon on schedule?",
     "A bond's market price can fall if comparable yields rise or buyers become concerned about its credit or liquidity. Receiving coupons on schedule does not fix the price you could sell it for today."),
    ("The company reports strong earnings but receivables jumped. What's worth checking?",
     "Check whether customers are taking longer to pay, how receivables have moved relative to sales and whether operating cash flow is keeping up with profit. Compare multiple periods and read the notes to the accounts."),
    ("What does an assumed SIP return mean in a projection?",
     "It is an input for the illustration. Changing it changes the outcome shown. Actual fund returns vary and can be negative."),
    ("What rates will Indian lenders offer me tomorrow?",
     "I don't have live lender quotes. The offer depends on the lender, loan terms and borrower profile. If you share current quotes, I can help compare the interest, fees and payment terms."),
)


def prepare(tokenizer, examples):
    dataset = TokenDataset()
    for question, answer in examples:
        prompt = render_prompt(tokenizer, messages_for(question))
        prefix = tokenizer.encode(prompt, add_special_tokens=False)
        full = tokenizer.encode(prompt + answer + "<|im_end|>", add_special_tokens=False)
        if full[:len(prefix)] != prefix:
            raise ValueError("Training and inference prompt tokens differ.")
        dataset.append((full, len(prefix)))
    return dataset


if __name__ == "__main__":
    chat = FinanceChat(adapter=None)
    train = prepare(chat.tokenizer, TRAIN)
    valid = prepare(chat.tokenizer, VALID)
    print(f"Verified prompt token alignment for {len(train)} training and {len(valid)} validation examples.", flush=True)
    np.random.seed(702)
    config = dict(CONFIG_DEFAULTS, model=MODEL, data="hand-written finance Q&A",
                  train=True, seed=702, batch_size=2, num_layers=4, iters=48,
                  learning_rate=5e-5, save_every=48, steps_per_eval=24,
                  val_batches=-1, max_seq_length=768, mask_prompt=True, adapter_path=str(ADAPTER))
    train_model(Namespace(**config), chat.model, train, valid)
