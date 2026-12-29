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
