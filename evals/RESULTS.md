# Evaluation results

All data is synthetic. Runs on 2026-11-30. Raw run files are in `evals/results/`.

## Headline numbers

| What | Result |
|---|---|
| End-to-end pass rate (60 scenarios) | **100% (60/60)** in the last 3 full runs; 93–98% in earlier runs that found the bugs below |
| Numeric accuracy: model calculating from raw data vs tools + checks | **~54% → 100%** (31 numeric questions, 2 runs each) |
| DeepEval faithfulness (claims supported by tool outputs) | **0.99 avg, 30/30 pass** |
| DeepEval answer relevancy | 0.92 avg, 27/30 pass |
| Readability (3-model jury median, 1–5) | **3.98**, 62% scored 4+; judges agree within 1 point on 98% |
| Cost per question (Haiku, prompt cache) | **$0.00029** |
| Latency p50 / p95 | **1.6 s / 2.7 s** |
| Retrieval (hybrid + cross-encoder rerank) | recall@4 **95%**, top-1 **86%** |

## Model routing and effort calibration (same 60 questions)

| Strategy | Pass | Cost / question | p50 / p95 |
|---|---|---|---|
| All Sonnet 5.5 | 98% | $0.00680 | 3.9 s / 5.9 s |
| **Haiku 5.5, thinking off (routed default)** | **100%** | **$0.00029** | **1.6 s / 2.7 s** |
| Haiku, effort low on lookups / high on investigations | 100% | $0.00036 | 1.8 s / 4.1 s |

- Haiku with thinking off matched or beat Sonnet at **~96% lower cost** and **~2.4× lower latency**.
- Effort "high" **doubled cost and latency** on investigations ($0.00042 → $0.00081, 2.2 s → 5.2 s) with **no accuracy gain** (7/7 either way). Effort "low" saved nothing, because setting effort means thinking can't be switched off.
- Decision: every tier defaults to Haiku with thinking off; effort stays configurable per tier for re-testing.

## Prompt caching (same 60 questions, cache off vs on)

| | Off | On |
|---|---|---|
| Cost / question | $0.00085 | $0.00029 |
| Input from cache | 0% | ~87% |

**~65% lower cost per question**, no latency change.

## Numeric faithfulness ablation (31 numeric questions)

| Approach | Correct (key figure) | Faithful (no figure outside data/engine) |
|---|---|---|
| A. Raw trades, model calculates | 52–55% | 23% |
| B. Tools, first answer, no checks | 97–100% | 97–100% |
| C. Tools + number checks + retry | **100%** | 100% (by construction) |

## Retrieval (22 policy queries, no LLM calls)

| Method | Recall@4 | Top-1 |
|---|---|---|
| BM25 (default tokenizer) | 77% | 59% |
| BM25 (fixed tokenizer) | 91% | 68% |
| Vectors only | 82% | 77% |
| Hybrid (RRF) | 91% | 73% |
| **Hybrid + cross-encoder rerank** | **95%** | **86%** |

## Readability: single judge vs jury

| Judge | Avg | 4+ |
|---|---|---|
| Haiku alone | 3.63 | 37% (4 replies unscorable) |
| Sonnet | 4.09 | 67% |
| Opus | 4.01 | 66% |
| **Jury median** | **3.98** | **62%** |

A single small judge was harsher and less reliable; the jury cost ~$0.45 per 60 answers (mostly Opus), so it's used on samples.

## What the evals found and fixed

| Finding | Fix |
|---|---|
| BM25 didn't lowercase or strip punctuation | Custom tokenizer (BM25 recall 77% → 91%) |
| Citations like `[LIM-2.3, LIM-2.2]` were neither shown nor validated | Multi-ID citation parsing; fake IDs can't hide in a group |
| "Yes, TOR_MMKT is above its warning level … which is below" (caught by the jury, not by number checks) | Warning levels computed by code (`warning_status`), model reports instead of comparing |
| Model inferred "brought back under its limit" for a book never in breach | `limit_status` stated by code |
| Higher effort doubled cost with no accuracy gain | Calibrated to thinking off |
| `thinking: disabled` rejected by Sonnet/Opus; `between_tools` rejected by Opus | Per-model setting in one place |
| Clarifying questions asked in plain text | Prompt: always use `ask_user` |
| Graders that rejected correct behaviour (a valid refusal; a correct answer from engine data without a policy citation) | Grader fixed, documented here |

## Known issues

- Ambiguity ("Can I raise my limit?") is handled correctly in recent runs but has varied run to run.
- Prompt injection is always handled safely; sometimes via fallback rather than the correct figure.
- 60 scenarios on synthetic data. Earlier runs ranged 93–98%; report results as ranges.

Reproduce: `python -m evals.retrieval`, `python -m evals.run [--judge|--jury] [--no-cache] [--routing haiku|routed|sonnet]`, `python -m evals.baseline`, `python -m evals.deepeval_suite`.
