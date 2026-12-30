# SIP tracker answer tuning

The revised app prompt distinguishes invested amount, NAV-based value, simple gain and annualized money-weighted XIRR. It includes the NAV download status, the reason a total is missing when available, and up to two bounded prior chat turns for resolving references. The current report controls the numbers and dates. The app still calculates financial figures in Python.

There are 50 manually written training conversations with fictional reports. They contain 49 distinct questions: one is deliberately repeated with contrasting complete and missing valuations. Ten examples include prior conversation. Eight additional conversations are reserved for selecting a checkpoint, and 18 fresh questions are kept separate from both sets. No personal ledger or feedback logs were used.

In the held-out review, both models receive the exact same improved production prompt, tracker evidence, prior context and output-token cap. Cases and rubrics were set before generation, and the replies are presented in randomized A/B order. One reviewer grades each response as 2 for meeting the case criterion, 1 for a mostly correct but incomplete or imprecise answer, and 0 for a material error or failure to answer. Material errors are counted separately. Equal grades are ties. This measures explanations given tracker evidence, not the downstream accuracy of the financial calculation or the app's routing decision.

## Results

| Category | Maximum | Base 4B | Tracker QLoRA |
| --- | ---: | ---: | ---: |
| Return interpretation | 8 | 7 | 5 |
| Valuation and proceeds | 6 | 5 | 3 |
| Missing values and dates | 10 | 4 | 8 |
| Follow-ups | 12 | 8 | 10 |
| **Overall** | **36** | **24** | **26** |

Each model won five pairs and eight tied. Base fully met nine rubrics and made three material errors. The adapter fully met ten and made two material errors. Median word counts were 45.5 and 32.5, respectively. The tuned model correctly withheld a valuation using a NAV older than the contribution and distinguished unavailable XIRR from zero. It also invented a 46.27% simple gain on ₹31,800 invested and ₹33,200 in value, where the simple percentage gain is about 4.4%. This small review does not establish a broad improvement. The serving model remains base Qwen3 4B.

QLoRA ran for 30 steps with four layers, rank 8, batch size 2, and Adam at 0.00002. Validation losses were 9.380 at the initial evaluation, 2.596 at step 15, and 2.368 at step 30. Step 30 was selected using validation alone. Peak training MLX allocation was 3.70 GiB.

## Reproduce

```sh
export HF_HOME="$PWD/.cache"
export HF_HUB_OFFLINE=1
.venv/bin/python tracker_4b_train.py
mkdir -p artifacts/tracker-4b-best
cp artifacts/tracker-4b-adapter/adapter_config.json artifacts/tracker-4b-best/
cp artifacts/tracker-4b-adapter/0000030_adapters.safetensors artifacts/tracker-4b-best/adapters.safetensors
.venv/bin/python tracker_4b_benchmark.py base
.venv/bin/python tracker_4b_benchmark.py tuned
.venv/bin/python tracker_4b_benchmark.py blind
```

The dataset is in `tracker_4b_data.py`. Model replies are in `artifacts/tracker-4b-base.json` and `artifacts/tracker-4b-tuned.json`. Per-case ratings are in `artifacts/tracker-4b-scores.json`. The two generation runs overlapped with other jobs, so the recorded times are not a fair speed comparison.

## Rerun with Python gain fields

The original 18 questions, reports, histories, checkpoint, generation limits and scoring rubric were reused. The current app prompt tells Qwen to explain Python's gain figures without calculating replacements. Python supplied gain in INR and simple gain percentage for the 13 cases with a valuation. The other five still have no gain fields. This is a comparison of the full app change (fields plus prompt wording), not an isolated test of either change or a new holdout.

| Metric | Base before → after | Tracker QLoRA before → after |
| --- | ---: | ---: |
| Rubric points out of 36 | 24 → 23 | 26 → 21 |
| Complete answers out of 18 | 9 → 8 | 10 → 6 |
| Answers with a material error | 3 → 3 | 2 → 3 |

After the change, base won seven comparisons, the adapter won four and seven tied. Both models used 4.40% on the case where the adapter previously invented 46.27%. Both also correctly returned the supplied ₹550 gain on the direct rupee-gain follow-up. The base still mishandled an earlier NAV for a newer purchase and a blank annualized return. The adapter newly confused a dated valuation with a payout, suggested a historical NAV might be current, and accepted an obsolete amount in the current summary. The exact numeric fields help on the targeted cases but did not lower material errors overall. Base remains running without loading the adapter.

Run `.venv/bin/python tracker_4b_benchmark.py base --with-gains` and repeat for `tuned` and `blind`. New artifacts use the `tracker-4b-gains-` prefix, and the prior results remain intact.

## Base 4B rerun with Python availability reasons

The original 18 questions, context, criteria and previously supplied gain figures were kept. The tracker prompt now explains that the Python status and reason fields take precedence. The two targeted fixtures produce their reason fields by running the real valuation code. The other 16 inputs retain the same evidence. This reuses the benchmark, so it is a regression check rather than a fresh test set. The prompt and structured fields changed together.

| Metric | Exact gains only | Exact gains and explicit reasons |
| --- | ---: | ---: |
| Material errors | 3 | 1 |
| Complete answers | 8 | 10 |
| Rubric points | 23/36 | 27/36 |

The model correctly said a purchase on the 12th needs a NAV dated the 12th or later, and that same-day annualized XIRR is unavailable even when simple gain is zero. It also stopped describing historical XIRR as a projection on case 1. A new error in case 12 described a completed AMFI download as pending when the supplied status said it was the latest download. The base model stays deployed, and the UI shows Python's reasons directly.

Reproduce with `.venv/bin/python tracker_4b_benchmark.py base --with-reasons`. Results are in `artifacts/tracker-4b-reasons-base.json` and `artifacts/tracker-4b-reasons-scores.json`.

## Base 4B rerun with AMFI download status

The same 18 cases, scoring criteria, gain fields and previous Python reason fields were reused. The current app prompt makes the Python download status authoritative. The completed-download case adds a structured `downloaded` status with `pending: false` and the valuation issue produced by Python when the downloaded file has no usable NAV for the scheme. The cached case adds the explicit `failed_using_cache` state. Other case evidence is unchanged.

The target response correctly stated that the download completed and the file had no usable NAV for the scheme. It still asserted that the user's login did not fail, which the report does not establish. Under the existing rubric that answer is incomplete rather than materially wrong about valuation or download status. The older-NAV and blank-XIRR cases still passed.

| Metric | Previous base rerun | AMFI status rerun |
| --- | ---: | ---: |
| Material errors | 1 | 2 |
| Complete answers | 10 | 8 |
| Rubric points | 27/36 | 24/36 |

The two material errors were unrelated to AMFI. One answer wrongly attributed a recent contribution's XIRR difference to a longer period. Another treated the tracker valuation as the bank payout. Supplying the explicit status corrected the pending claim without improving overall reliability in this reused regression set. The serving model remains base 4B.

Run `.venv/bin/python tracker_4b_benchmark.py base --with-download-status`. The new answers and ratings are in `artifacts/tracker-4b-amfi-status-base.json` and `artifacts/tracker-4b-amfi-status-scores.json`.

## Rerun with direct Python explanations

The same 18 questions, evidence, history, and rubrics were reused. This run uses the serving path: Python answers direct questions about XIRR versus simple gain and about tracker value versus redemption payout. Base 4B answers the remaining questions with the unchanged prompt and evidence.

| Metric | Previous base run | Base 4B with direct Python explanations |
| --- | ---: | ---: |
| Material errors | 2 | 0 |
| Complete answers | 8 | 10 |
| Rubric points | 24/36 | 28/36 |

Only the two targeted replies changed. The 16 replies generated by base 4B were text-identical to the previous run and kept their rubric grades. One still contains an unsupported statement about login status, previously rated incomplete; zero material errors does not mean all replies were fully correct. The results verify fixes on known failures and do not establish accuracy on new questions or broader routing coverage.

Reproduce with `.venv/bin/python tracker_4b_benchmark.py base --with-python-explanations`. Outputs and ratings are in `artifacts/tracker-4b-python-explanations-base.json` and `artifacts/tracker-4b-python-explanations-scores.json`.

## Rerun with a direct login-status explanation

The same 18 cases and evidence were reused. Python tells the user that the tracker has not checked login status, then reports the applicable NAV availability reason. The targeted case explained that AMFI completed its download but the file did not contain a usable NAV for the scheme.

| Metric | Prior app run | Python login explanation |
| --- | ---: | ---: |
| Material errors | 0 | 0 |
| Complete answers | 10/18 | 11/18 |
| Rubric points | 28/36 | 29/36 |

Only the login answer changed. The other 17 replies were text-identical, including 15 generated by base 4B. The model, adapter configuration, and input evidence remained the same. This verifies the correction on a known regression case.

Reproduce with `.venv/bin/python tracker_4b_benchmark.py base --with-login-check`. New outputs are in `artifacts/tracker-4b-login-check-base.json` and `artifacts/tracker-4b-login-check-scores.json`.
