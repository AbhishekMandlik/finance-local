# SIP ambiguity development screen results

The rules and protocol were frozen in commit `84de81855e1b86afb2eefda304291c4bd5c45883` before the 40 cases were written. One author wrote and labeled the cases. This is a targeted development screen without independent labeling.

| Approach | Follow-ups removed on 20 resolvable cases | Wrong proposals | Wrong on should-ask cases |
| --- | ---: | ---: | ---: |
| One-tap clarification | 0 | 0 | 0 |
| Frozen rules | 12 | 2 | 1 |
| Base Qwen choice scoring | 17 | 8 | 5 |

Qwen made 25 calls, five of which required asking. The shared hard guard handled the other 11 of 16 should-ask cases. The trigger missed zero of 36 expected ambiguity cases and flagged zero of the four clear cases. One-tap is measured as always asking on the triggered cases, with no claim about human selection accuracy or time.

Base Qwen avoided 17 of 20 unnecessary follow-ups but made 8 wrong proposals, including on all 5 of its calls that required asking. It failed the predeclared stopping rule, so the app asks the user to choose an amount or enter a complete scenario.

C ("ask") ranked first in 0 of 25 calls, with a maximum score of about 0.000008. The cause was not investigated. A ranked first 12 times and B ranked first 13 times. No call fell back to C through the 0.80 cutoff, and some wrong picks scored close to 1.0. These scores are relative to the available labels and are uncalibrated. With this prompt and checkpoint, raising the cutoff could only force abstention on more calls. This screen measures one prompt and checkpoint on development cases. The model did not run on the guarded linked cases.

Median warm scoring time was 214.5 ms, p95 221.2 ms, and peak MLX allocation was 1.249 GiB on Apple M3. These numbers exclude model loading and include a one-pass score across A, B and C, or A and C for one amount. No adapter was trained in this round.

The app retains deterministic routing and offers one-tap selection for two amounts with a shared return and term. A confirmation step shows the selected amount's source phrase. It asks users to enter linked scenarios separately. The released UI checks are separate from the frozen experimental baseline.

## Reproduce

Install MLX-LM and download the checkpoint as described in the README. Set `HF_HOME` to that model cache, then run:

```sh
.venv/bin/python ambiguity_screen.py
```

The script reads `ambiguity_cases.json` and writes per-case decisions, scores and timing to `artifacts/ambiguity-screen.json`.
