"""End-to-end eval: real questions through the real Ask loop (real Claude, real tools, real checks).

  python -m evals.run --dry-run            build the cases from the live DB, no Claude calls ($0)
  python -m evals.run --limit 5            first 5 cases - check cost per question before a full run
  python -m evals.run                      all cases
  python -m evals.run --category policy    one category
Add --price-in / --price-out (USD per million tokens, from Anthropic's pricing page) to see cost in dollars."""
import argparse
import json
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from app.ask import MODEL, answer_question
from app.db import SessionLocal
from evals.cases import build_cases

RESULTS = Path(__file__).parent / "results"


class Meter:
    """Wraps the Claude call to count tokens and time, without changing behaviour."""
    def __init__(self):
        self.calls = self.input = self.output = 0

    def __call__(self, **kwargs):
        from app.ask import _client_create
        r = _client_create(**kwargs)
        self.calls += 1
        self.input += r.usage.input_tokens
        self.output += r.usage.output_tokens
        return r


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--category")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--price-in", type=float, help="USD per million input tokens")
    ap.add_argument("--price-out", type=float, help="USD per million output tokens")
    args = ap.parse_args()

    with SessionLocal() as db:
        cases = build_cases(db)
    if args.category:
        cases = [c for c in cases if c.category == args.category]
    if args.limit:
        cases = cases[: args.limit]

    if args.dry_run:
        print(f"{len(cases)} cases built from the live database:")
        for c in cases:
            print(f"  {c.id:<8} {c.category:<9} {c.question}")
            for chk in c.checks:
                print(f"           - {getattr(chk, '__name__', chk)}")
        return

    rows, meters = [], []
    for c in cases:
        meter = Meter()
        start = time.perf_counter()
        with SessionLocal() as db:
            r = answer_question(db, c.question, c.job_id, create=meter)
        secs = time.perf_counter() - start
        results = {getattr(chk, "__name__", str(chk)): bool(chk(r)) for chk in c.checks}
        passed = all(results.values())
        meters.append(meter)
        rows.append({"id": c.id, "category": c.category, "question": c.question, "passed": passed,
                     "checks": results, "source": r.source, "tools": [t.name for t in r.tool_calls],
                     "cited": [s.section_id for s in r.sources], "answer": r.answer, "seconds": round(secs, 2),
                     "claude_calls": meter.calls, "input_tokens": meter.input, "output_tokens": meter.output})
        mark = "PASS" if passed else "FAIL"
        failed = [k for k, v in results.items() if not v]
        print(f"{mark} {c.id:<8} {secs:5.1f}s {meter.input + meter.output:>6} tok  {r.source:<13}"
              + (f"  failed: {', '.join(failed)}" if failed else ""))

    report(rows, meters, args)


def report(rows, meters, args) -> None:
    n = len(rows)
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r["passed"])
    sources = Counter(r["source"] for r in rows)
    secs = sorted(r["seconds"] for r in rows)
    tin, tout = sum(m.input for m in meters), sum(m.output for m in meters)
    cost = None
    if args.price_in is not None and args.price_out is not None:
        cost = tin / 1e6 * args.price_in + tout / 1e6 * args.price_out

    lines = [f"# Eval results - {datetime.now():%Y-%m-%d %H:%M}", "",
             f"Model: `{MODEL}` | Cases: {n} | Data: synthetic", "",
             f"**Overall pass rate: {sum(r['passed'] for r in rows)}/{n} ({sum(r['passed'] for r in rows) / n:.0%})**", "",
             "| Category | Passed | Rate |", "|---|---|---|"]
    for cat, res in by_cat.items():
        lines.append(f"| {cat} | {sum(res)}/{len(res)} | {sum(res) / len(res):.0%} |")
    p95 = secs[min(len(secs) - 1, int(round(0.95 * (len(secs) - 1))))]
    lines += ["", "| Metric | Value |", "|---|---|",
              f"| Verified on first try (source = claude) | {sources['claude']}/{n} |",
              f"| Needed a retry | {sources['claude_retry']} |",
              f"| Fell back to template | {sources['fallback']} |",
              f"| Asked a clarifying question | {sources['clarification']} |",
              f"| Latency p50 / p95 | {statistics.median(secs):.1f}s / {p95:.1f}s |",
              f"| Claude calls per question (avg) | {sum(m.calls for m in meters) / n:.1f} |",
              f"| Tokens in / out (total) | {tin:,} / {tout:,} |",
              f"| Cost | {'$%.3f' % cost if cost is not None else 'add --price-in/--price-out'} |"]
    failed = [r for r in rows if not r["passed"]]
    if failed:
        lines += ["", "## Failures", ""]
        for r in failed:
            bad = [k for k, v in r["checks"].items() if not v]
            lines += [f"- **{r['id']}** {r['question']}", f"  - failed: {', '.join(bad)}",
                      f"  - tools: {r['tools']} | cited: {r['cited']} | source: {r['source']}",
                      f"  - answer: {r['answer'][:300]}"]
    md = "\n".join(lines)
    print("\n" + md)

    RESULTS.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    (RESULTS / f"{stamp}.json").write_text(json.dumps(rows, indent=2))
    (RESULTS / f"{stamp}.md").write_text(md)
    print(f"\nSaved evals/results/{stamp}.md and .json")


if __name__ == "__main__":
    main()
