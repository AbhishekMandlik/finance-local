# Finance Local

An Apple silicon experiment in converting English questions into verifiable inputs for an INR SIP calculator. The app extracts source spans for money, rates and durations. A rule-based router or a small Qwen model selects values from those spans. The browser previews the inputs before the Python calculator runs.

## Try the demo

Use Python 3.12. The default router and manual calculator use the standard library.

```sh
python3.12 server.py
```

Open <http://127.0.0.1:8775/>. Try “₹5,000 every month for 3 years and 6 months at an assumed 8% annual return.” Then omit the return to see the clarification. The calculator assumes end-of-month deposits and converts effective annual return to a monthly rate. Projections are illustrative and exclude fees, taxes and inflation.

## Reproduce the experiment on Apple silicon

```sh
python3.12 -m venv .venv
.venv/bin/pip install mlx-lm==0.32.2
export HF_HOME="$PWD/.cache"
.venv/bin/hf download Qwen/Qwen3-1.7B-MLX-4bit
.venv/bin/python -m unittest -v
.venv/bin/python candidate_training.py
.venv/bin/python routing_v2.py parser --output artifacts/v2-parser.json
.venv/bin/python routing_v2.py base --output artifacts/v2-base.json
.venv/bin/mlx_lm.lora --model Qwen/Qwen3-1.7B-MLX-4bit --train --data candidate-data \
  --mask-prompt --batch-size 2 --num-layers 4 --iters 80 --learning-rate 0.0001 \
  --max-seq-length 768 --steps-per-report 10 --steps-per-eval 40 --val-batches 8 \
  --adapter-path candidate-adapters
.venv/bin/python routing_v2.py tuned --adapter candidate-adapters --output artifacts/v2-tuned.json
```

Use `FINANCE_ROUTER=base` or `FINANCE_ROUTER=tuned` when starting the server to try the experimental variants. The tuned variant requires the generated adapter.

## Evaluation design

- The data generator produces 648 synthetic training examples and 60 validation examples. Held-out cases live in `locked_cases.py` and are never read by the generator. Numeric variations within families share wording, so treat the 100 cases as a targeted suite.
- Base and tuned Qwen use the same parser, few-shot examples, non-thinking prompt, candidate validation and refusal rules. A valid calculator route can only use values selected from the source candidates of the correct type. Selecting the wrong source value is still an error.
- The benchmark measures exact route and arguments, invalid responses, and false calculations on questions that require clarification or are outside scope. Latency is warm end-to-end routing latency including shared rules. Peak MLX allocation is GPU allocator memory, not total process RSS.
- The original 20-case experiment remains runnable in `evaluation.py` with the original generated data in `data_build.py`. It tested a broader loan/SIP scope and raw numeric generation, so its totals are not directly comparable to this run.
- The service is local. The demo workflow covers monthly SIP illustrations. The existing Python loan calculator is covered by unit tests. Bond and stock research are future work.

[Qwen checkpoint](https://huggingface.co/Qwen/Qwen3-1.7B-MLX-4bit) · [MLX-LM fine-tuning](https://github.com/ml-explore/mlx-lm/blob/main/mlx_lm/LORA.md) · [SEBI SIP calculator](https://investor.sebi.gov.in/calculators/sip_calculator.html)

## Results on Apple M3, 16 GB

All three routers were scored on the same 100 cases. The comparison was run before adding the demo's explicit non-monthly frequency check.

| Metric | Parser only | Base Qwen with examples | QLoRA with examples |
|---|---:|---:|---:|
| Exact routes and arguments | 89/100 | 62/100 | 56/100 |
| Exact SIP inputs | 25/30 | 12/30 | 12/30 |
| Exact clarifications | 30/30 | 15/30 | 9/30 |
| Exact out-of-scope decisions | 34/40 | 35/40 | 35/40 |
| Incorrect calculation proposals | 5 | 15 | 15 |
| Invalid responses | 0 | 17 | 24 |
| Median routing latency | 0.03 ms | 774 ms | 843 ms |
| Peak MLX allocation | — | 1.465 GiB | 1.589 GiB |

The parser was selected for the demo. It asked for clarification on five otherwise resolvable questions containing two amounts and proposed calculations for five weekly contributions. The browser server now explicitly declines common non-monthly frequencies and requires confirmation before executing a natural-language calculation. The published comparison preserves the scores from before that change.

The adapter had about 1.245 million trainable parameters and reduced validation loss on synthetic examples, but regressed on the locked suite. Validating IDs prevents fabricated numeric outputs from reaching the calculator, while ambiguous questions can still cause the model to choose the wrong value from the source. The result supports keeping the narrow deterministic route as the default.

## Ambiguous contributions

The browser offers a choice between two candidate amounts when they share one return and term. The confirmation screen shows the relevant phrase from the question. See the [frozen protocol](AMBIGUITY_PROTOCOL.md) and [40-case development screen](AMBIGUITY_RESULTS.md) for why base Qwen choice scoring was kept out of the default workflow.

## Natural-language finance answers

The chat uses a separate Qwen3 1.7B answer adapter for explanations about personal finance, SIPs, bonds and stock fundamentals. The server supplies short topic notes and attaches SEBI references where relevant. It has no live prices, filings or rates. The SIP calculator uses validated inputs and deterministic arithmetic, and the chat can compare two monthly amounts that share a term and assumed return.

With the base checkpoint cached and MLX-LM installed:

```sh
HF_HOME="$PWD/.cache" HF_HUB_OFFLINE=1 .venv/bin/python finance_chat_training.py
.venv/bin/python server.py
```

The answer adapter is saved under `artifacts/finance-chat-adapter`. The training script checks that each rendered prompt's token prefix matches inference. The small hand-written dataset teaches answer style and common finance concepts. Verify time-sensitive questions against current sources.

For eligible chat questions, Qwen chooses between requesting the SIP projection tool and answering directly. The server allows only supported monthly INR scenarios with one amount, one rate and one duration taken from the question. It validates those inputs, executes the calculator, then returns the result to Qwen and displays the exact figures separately. The existing clarification flow handles ambiguous amounts, and the form still works independently of Qwen.

## Stock research

Open **Stock research** and enter metrics from a company snapshot, or load the built-in example. The report groups valuation, profitability, cash flow, leverage and ownership checks, flags inconsistent figures and lists missing inputs. You can also paste labeled figures into chat, such as `Review this stock. Stock P/E 22.6, Industry P/E 22.5, EPS 40, Current Price 854.` The research tool uses your snapshot and deterministic comparisons. It does not fetch live data or read screenshots automatically.

## Bond yield calculator

Open **Bond yield calculator** and enter the purchase price, face value, annual coupon rate, payment frequency and number of remaining coupon payments. For example, a bond costing ₹950 with ₹1,000 face value, an 8% annual coupon and ten semiannual payments shows 8.4211% current yield and 9.2723% nominal annualized yield to maturity.

The calculator prices fixed-rate cash flows from a coupon date through redemption at face value. It excludes fees, taxes, accrued interest and early redemption. The outputs are modelled yields. [SEBI Investor bond yield calculator](https://investor.sebi.gov.in/calc/bond.html)

## Saving a bad answer

Click **Bad answer** below a reply or tool result. The app saves the submitted question or form inputs, up to four prior chat turns from the current page, the response and tool steps, and the model settings to `artifacts/bad-answers.jsonl`. Only reports you submit are written. This file is local and git-ignored. The four most recent completed chat turns in the current page are also sent to the local model for follow-up questions. Calculator arguments still come from the current question. Refreshing the page starts a new conversation.

Use the reports to separate missing context, routing or input mistakes, factual errors, and explanations that need rewriting. The script `compare_finance_answers.py` runs the same ten prompts in `base`, `tuned`, or `4b` mode and writes the raw replies to `artifacts/`. Download the model checkpoint before running its mode. The app defaults to base 1.7B. Set `FINANCE_CHAT_TUNED=1` to enable the answer adapter, or set `FINANCE_CHAT_MODEL=Qwen/Qwen3-4B-MLX-4bit` to use base 4B with no 1.7B adapter.

## My SIP tracker

![SIP tracker walkthrough using synthetic transactions](tracker-demo.gif)

Start the app with one command from the repository directory:

```sh
./run.sh
```

Python 3 starts the calculator and tracker. For local chat, complete the MLX-LM and model setup above once. The launcher selects cached Qwen3 4B when available and respects an explicit `FINANCE_CHAT_MODEL`.

Open **My SIP tracker**. Enter the date, AMFI scheme code, the amount actually invested, and allotted units. You can also import a UTF-8 CSV with the header `date,scheme_code,amount,units` and dates in YYYY-MM-DD format. Exact duplicate rows are skipped. If two legitimate purchases have identical values for all four fields, combine their amounts and units in one row. The tracker handles purchases you still hold. It does not model sales, distributions, switches, or taxes.

Choose **Refresh AMFI NAVs** to update the valuation and see the NAV date. Only the public AMFI file is requested. Transactions stay in the ignored local database `artifacts/sip-tracker.sqlite3`. If AMFI is unavailable, the tracker labels cached data and shows its original NAV dates. Python reports whether the download completed, used the cache, failed, or was not requested. A completed download can still be missing a NAV for an individual scheme. A portfolio total is shown when every scheme has a usable NAV for the same date. XIRR uses dated contributions and the terminal market value with a 365-day year. The tracker withholds a valuation when the NAV predates a recorded purchase. If all purchases and the NAV are on the same date, it still shows the value and simple gain, with XIRR marked unavailable because no time has elapsed.

Ask **“How are my SIPs doing?”** to get the tracker and a short local Qwen explanation. The exact numbers and source labels are rendered separately. Python answers direct questions comparing XIRR timing with simple gain or asking whether the tracker valuation is a bank payout. **View synthetic example** is isolated from your ledger and is what the demo recording uses.

## What I learned

The SIP amount-selection experiment saved some follow-ups, but it also confidently chose amounts when the user had not decided. Showing the two candidates with their original phrases gave the user a quick way to resolve the ambiguity. The app now uses Python for figures and Qwen for explanations where the supporting information is available.

## Tracker conversation checks

Each tracker reply gets the current portfolio and per-scheme facts, including usable NAV dates, recorded units, gains, availability reasons, and a summary of the most recent contribution day. Prior chat gives context. The tracker follows the topic across turns and handles an explicit new SIP projection from the inputs in that question. Ask to return to the portfolio for the current tracker again.

The tracker and SIP calculator check currency-marked figures in Qwen explanations against their Python results and the latest question. When a figure is unsupported, the app displays the tool card without the generated explanation. This check covers recognized rupee text, not plain unmarked numbers, scaled terms such as lakh, or whether a valid amount was used with the correct label.

For a two-week trial, record your own SIPs locally, use the tracker as you normally would, and click **Bad answer** when a reply misses your intent or misuses data. Once during the trial, compare the value against a statement using the same scheme, units and NAV date. Compare XIRR only when the cash-flow dates and terminal valuation match. Keep real statements, transactions, and feedback local. The benchmark fixtures and published results are synthetic.

## Import a mutual fund statement locally

![Fictional PDF upload, review and saved dashboard](statement-import-demo.gif)

Run the following with Python 3.11 or newer to install the optional PDF parser and start the app without Qwen:

```sh
./run.sh --setup-cas --no-chat
```

After setup, use `./run.sh --no-chat` for calculators and trackers, or `./run.sh` for the model-enabled app.

Open **Import a mutual fund statement**, choose an original **detailed CAMS or KFintech CAS PDF**, and enter its password if needed. Review the detected transactions, dated valuations, and reconciliation warnings before confirming. You can try the full flow with [the fictional CAMS-format PDF](fixtures/example-cams-cas.pdf) or explore purchases, a redemption, and a paired switch using **View fictional example**.

Parsing takes place on localhost. Confirmation saves one normalized snapshot in the local SQLite database and replaces any previous statement snapshot. The PDF, password, folio identifiers and investor contact fields are omitted. The statement dashboard uses the valuation printed in the PDF. It shows recorded external cash paid in and received, holdings, allocation, and XIRR where the statement provides enough reconciled history. Switch legs are treated as internal for portfolio XIRR when the same-day amounts offset. Coverage gaps, unreconciled transactions, and unsupported XIRR cases are flagged. Statement holdings have their own dashboard, separate from the manual tracker and its AMFI refresh.

### Verify a real statement on your Mac

The import flow has been tested with a fictional CAMS-format statement. For a real statement, open the original PDF from your Mac, preview it, and compare each scheme's closing units and printed valuation on its stated date. Add purchases and redemption proceeds from the recorded transactions and compare them separately. Check the switch legs separately from those external cash flows. Compare XIRR only against a reference using identical dated cash flows and the same terminal value and date. Any missing transaction history or reconciliation warning should be resolved before relying on the return.

After confirmation, inspect the `cas_snapshot` table locally for PAN, email, phone and folio numbers, including in scheme labels. The importer reads the PDF from memory and omits transaction descriptions. Keep the statement and any notes containing personal details outside the repository. Verify CAMS and KFintech separately before sharing the app.

Click a statement metric to see its source and calculation. XIRR opens the signed, dated inputs, terminal value, and exclusions. When a supported result is available, download the input CSV and pass the Amount and Date columns to your spreadsheet's XIRR function. A withheld result displays its reason in the same panel. The [fictional public demo](https://abhishekmandlik.github.io/finance/demo.html) uses precomputed figures and has no upload form.

### Compare a saved statement with an index fund

Under the saved statement, supply one index fund share class's NAV history as a CSV with `date,nav` headers. Exact NAV dates are required for each external cash flow and the statement valuation. Purchases buy hypothetical units at the supplied NAV, and receipts withdraw the same amount. Same-day purchases are applied before withdrawals. Switches stay internal to the portfolio. Missing NAVs or withdrawals beyond available hypothetical units withhold the result. The NAV CSV is processed locally for the comparison and does not replace or update the saved statement. The public example uses fictional NAVs.
