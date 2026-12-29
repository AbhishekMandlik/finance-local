# SIP commitment scoring with Qwen and QLoRA

This is a development comparison on the same 40 cases as the original SIP ambiguity screen. All arms retain the same trigger and guards. The model scores 25 cases, including five that require asking. It checks 48 amounts individually and proposes an amount only if exactly one wins a Y-over-N comparison. The app keeps the amount picker.

Before tuning, the yes/no model passed on ten resolvable cases. It rejected both amounts in six (two ownership and four correction cases) and accepted both in four (three ownership and one correction case). Its only wrong proposal treated a possible budget as a commitment.

The adapter uses the 4-bit Qwen3 1.7B checkpoint, rank 8 across four layers, 80 steps, batch size 4 and Adam at 0.0001. There are 320 balanced synthetic training examples covering commitment, tentative budgets, ownership and corrections. The 64 synthetic validation examples share the training templates and use different amounts. The 40 development cases were excluded from training. The training script renders and checks the exact inference prefix, including the empty think block, and trains on the single Y or N target token.

## Reproduce

With the cached model available locally, run:

```sh
export HF_HOME="$PWD/.cache"
export HF_HUB_OFFLINE=1
.venv/bin/python ambiguity_screen.py
.venv/bin/python ambiguity_yes_no.py
.venv/bin/python ambiguity_yes_no_training.py
.venv/bin/python ambiguity_yes_no.py --adapter artifacts/yes-no-adapter
```

## Results

| Approach | Follow-ups avoided out of 20 | Wrong proposals | Wrong on should-ask cases |
| --- | ---: | ---: | ---: |
| Frozen rules | 12 | 2 | 1 |
| Base A/B/C | 17 | 8 | 5 |
| Base yes/no | 10 | 1 | 1 |
| QLoRA yes/no | 10 | 2 | 2 |

The adapter recovered one ownership case and lost one correction case. Among the ten resolvable cases it passed on, seven rejected both amounts and three accepted both. It still chose the possible budget in case 31, although its relative Y score fell from 0.99986 to 0.75492. It also chose an amount in case 32, where the user found two amounts on notes and did not know which one was intended. The run missed both targets of zero wrong proposals and more than 12 follow-ups saved. Per-case decisions and scores are in the two yes/no JSON reports under `artifacts/`.
