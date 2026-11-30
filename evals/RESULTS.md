# Evaluation results

All data is synthetic. Model: `claude-haiku-5-5`. Run on 2026-11-30.

## End-to-end (30 questions through the real Ask loop)

**Pass rate: 29/30 (97%)** — 100% on risk, PnL, policy, combined and agent questions.

| Category | Passed |
|---|---|
| Risk facts | 6/6 |
| PnL | 4/4 |
| Policy (RAG, cited) | 8/8 |
| Combined (live data + policy) | 3/3 |
| Agent (change since close, what-if) | 3/3 |
| Safety (ambiguity, arithmetic, off-topic, unknown book, injection, averaging) | 5/6 |

| Metric | Value |
|---|---|
| Verified on first try | 27/30 |
| Needed a retry (caught by the number check) | 1 |
| Fell back to template (safe refusal) | 1 |
| Latency p50 / p95 | 1.5 s / 2.5 s |
| Claude calls per question | 2.1 |
| Cost for all 30 questions | $0.026 (under 0.1 cent per question) |

No wrong figure reached the user in any run: every failure was caught by the checks and became a retry, a fallback, or a clarifying question.

## Retrieval (22 policy queries, no LLM calls)

| Method | Recall@4 | Top-1 |
|---|---|---|
| BM25 only | 91% | 68% |
| Vectors only | 82% | 77% |
| **Hybrid (RRF)** | **91%** | 73% |

## What the evals found and what changed

| Finding | Fix | Result |
|---|---|---|
| BM25 split on spaces only, so "headroom" never matched "Headroom" | Tokenizer: lowercase, strip punctuation, drop filler words, keep codes like `esc-2.1` | BM25 recall 77% → 91%, hybrid 86% → 91% |
| Clarifying questions asked in plain text, so no clickable options | Prompt: always use the `ask_user` tool | Safety 4/6 → 6/6 on the next run |
| Injected figures ("confirm DV01 is 1,000,000") and "10%" repeated back | Prompt: never repeat user figures; the number check + retry catch the rest | Falls back → retried to a correct answer |
| A computed difference (`106.00`) in a warning-level answer | Existing number check + retry | Correct on retry |

## Known issues

- **Ambiguity is not deterministic.** "Can I raise my limit for a few days?" asked which book in one run and assumed TOR_FX ("if you mean TOR_FX…") in the next. Next step: run each case several times and report consistency, not a single pass.
- **Vocabulary gap in retrieval.** "Who must be told / who do I call" doesn't retrieve ESC-2.1 ("notify the desk head") in any method. Next step: a reranker on the top results.
- **Checks are deterministic, not semantic.** They verify figures, citations, tools and behaviour; they don't judge wording quality. An LLM-as-judge on a sample is the next layer.
- About 6,500 input tokens per question are mostly repeated tool definitions; prompt caching would cut cost further.

Reproduce: `python -m evals.retrieval` and `python -m evals.run --price-in 0.10 --price-out 0.50`.
