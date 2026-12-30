# Finance Local Qwen3 4B QLoRA comparison

The comparison uses the same Qwen3 4B 4-bit checkpoint, app prompts, calculator results, reference notes, and generation limits for both models. No user transactions or feedback logs were included. The 208 training examples comprise 78 tracker, 72 SIP projection, 52 concept, and 6 follow-up examples. They include 28 Q&As from the first adapter, original finance explanations, and synthetic tool outputs with varied amounts, dates, periods, and assumptions. Parameter variants share some question and answer wording. Seven separate examples measure validation loss.

The 24-case benchmark is separate from both training and validation. It includes six tracker, four projection, ten finance concept, and four follow-up questions. Each case lists observable answer criteria before inference. The review presents outputs in randomized A/B order, without model labels. A single reviewer assigns 2 if the answer meets the criteria cleanly, 1 if it is broadly correct but incomplete or imprecise, and 0 if it misses the task or adds a material error. Record material factual errors separately. Where the two answers have the same grade, score the pair as a tie. These are qualitative judgments on one answer per question.

The benchmark runs the answer stage with the tool outputs supplied. It does not measure which tool the app would choose or how reliably it extracts parameters.

## Results

| Category | Maximum points | Base 4B | QLoRA 4B |
| --- | ---: | ---: | ---: |
| Tracker | 12 | 8 | 6 |
| SIP projection | 8 | 6 | 2 |
| Finance concepts | 20 | 8 | 9 |
| Follow-ups | 8 | 5 | 2 |
| Overall | 48 | 27 | 19 |

Base won 12 pairs, the adapter won 4, and 8 tied. Base met all criteria on 10 answers and the adapter on 4. Material factual errors were observed on 6 base answers and 5 tuned answers. Median response length was 106.5 words for base and 31 for tuned. These counts use case-specific qualitative criteria, not independent reviewers or a public benchmark.

The adapter handled missing inputs for an Indian redemption tax question more carefully than base and avoided a base currency error in one tracker answer. It also repeated an XIRR phrase until the generation limit, called an equal final SIP contribution smaller, and failed to check the arithmetic in a P/E discrepancy. Both answers mishandled a follow-up about entering a monthly quoted rate into the app's annual-return field. The running app retains base 4B.

Training ran for 108 steps on four layers with rank 8, batch size 2 and Adam at 0.00004. Peak MLX allocation was 3.58 GiB. Validation loss was 8.689 at the first evaluation, 2.538 at step 54 and 2.728 at step 108. The step-54 checkpoint was selected using only validation loss and used for the benchmark. Baseline generation overlapped with training, so the recorded generation times are not a fair latency comparison.

## Reproduce locally

```sh
export HF_HOME="$PWD/.cache"
export HF_HUB_OFFLINE=1
.venv/bin/python finance_4b_train.py
mkdir -p artifacts/finance-4b-best
cp artifacts/finance-4b-adapter/adapter_config.json artifacts/finance-4b-best/
cp artifacts/finance-4b-adapter/0000054_adapters.safetensors artifacts/finance-4b-best/adapters.safetensors
.venv/bin/python finance_4b_benchmark.py base
.venv/bin/python finance_4b_benchmark.py tuned
.venv/bin/python finance_4b_benchmark.py blind
```

Raw answers are in `artifacts/finance-4b-base-benchmark.json` and `artifacts/finance-4b-tuned-benchmark.json`. Per-case ratings and review notes are in `artifacts/finance-4b-scores.json`.
