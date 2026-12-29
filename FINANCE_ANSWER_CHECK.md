# Finance answer check

The same ten questions were run through the app's answer prompt and reference notes. This was a qualitative review of one reply per question.

| Model | Median reply time | Peak MLX allocation |
| --- | ---: | ---: |
| Qwen3 1.7B, base | 1.72 s | 1.17 GiB |
| Qwen3 1.7B, answer adapter | 0.67 s | 1.25 GiB |
| Qwen3 4B, base | 4.92 s | 2.41 GiB |

The 1.7B adapter called an above-face-value bond a discount and gave little detail on stock filings or loan prepayment. The 1.7B base answered those questions with more detail, although its ROE and working-capital answer was weak. The 4B base gave concrete filing checks, mentioned call risk on bonds, and included prepayment penalties and liquidity when discussing a loan. It acknowledged that it had no live bond price. It still confused aspects of operating cash flow with investing or financing activity in one reply and suggested that live prices could make a SIP projection more accurate.

For local feedback, click **Bad answer** under a reply. Only flagged turns are saved. Categorize actual usage reports by missing conversation context, wrong tool or inputs, factual error, weak explanation, or unresolved misunderstanding. No additional training was run.

The reproducible command is `.venv/bin/python compare_finance_answers.py base|tuned|4b` (choose one mode). See the local `artifacts/finance-answers-*.json` for full replies and timing.

The running local app was switched to 4B. To select the same model on a later restart from the project directory:

```sh
HF_HUB_OFFLINE=1 FINANCE_CHAT_MODEL=Qwen/Qwen3-4B-MLX-4bit .venv/bin/python server.py
```

## Qwen3.5 4B follow-up

The community 4-bit Qwen3.5 4B checkpoint loaded and answered all ten original questions with the installed MLX-LM. Its median generation time was 6.73 s and peak MLX allocation was 2.71 GiB. It gave a more concrete working-capital explanation on the stock question, but introduced an unsupported claim that SIP returns exceed an upfront lump sum and used an unfamiliar filing label in the India-oriented stock answer. The running app remains on Qwen3 4B. Inference compatibility was checked. No Qwen3.5 training was run.

Reproduce with `.venv/bin/python compare_finance_answers.py 3.5-4b`. Raw replies are in `artifacts/finance-answers-3.5-4b.json`.

The live app now passes up to four prior chat turns to the answer model within the current page session. An HTTP check confirmed that a follow-up recalled the earlier example by name and that the SIP tool still used the current question's inputs. A unit test checks the ordering of history and the current question in the model prompt.
