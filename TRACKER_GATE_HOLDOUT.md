# Fresh tracker-or-not gate check

Twenty prompts were labeled before running either route. Ten explicitly or contextually requested personal tracker facts, six were general fund education and four requested new SIP projections. The candidate was the original base 4B A–G prompt collapsed to A–E versus F/G. It saw earlier user wording only. Current routing ran the real chat handler with isolated tracker and answer responses, and saw the prior action where applicable. This measures route decisions only.

| Metric | Current routing | Qwen gate |
| --- | ---: | ---: |
| Tracker requests opened | 2/10 | 10/10 |
| General finance questions kept out of tracker | 4/6 | 0/6 |
| New projection requests kept out of tracker | 3/4 | 4/4 |
| False tracker opens | 3 | 6 |
| Total correct | 9/20 | 14/20 |

Both methods opened the tracker for the two general fund questions after prior tracker context. Qwen also opened it for all four general questions with no prior tracker context, including concentration, turnover and comparisons of fund returns. Current routing also retained tracker context on a new projection phrased as “₹1,850 a month.” Neither method was deployed or changed by the evaluation.

Run with the cached base model using `.venv/bin/python tracker_gate_holdout.py`. Per-question routes are in `artifacts/tracker-gate-holdout.json`.

An always-open tracker baseline would score 10/20 on this mix. The Qwen gate correctly kept four projections out of the tracker, but sent all six general finance prompts into it. The gate remains off.
