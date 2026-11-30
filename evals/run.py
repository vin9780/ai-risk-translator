"""End-to-end eval: real questions through the real Ask loop (real Claude, real tools, real checks).

  python -m evals.run --dry-run            build the cases from the live DB, no Claude calls ($0)
  python -m evals.run --limit 5            first 5 cases - check cost per question before a full run
  python -m evals.run                      all cases
  python -m evals.run --category policy    one category
  python -m evals.run --no-cache           same, with prompt caching off (to measure its saving)
Cost uses the prices in app/audit.py."""
import argparse
import json
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from app import ask, routing
from app.ask import MODEL, answer_question
from app.audit import cost_usd
from app.db import SessionLocal
from evals.cases import build_cases
from evals.judge import judge, jury

RESULTS = Path(__file__).parent / "results"


class Meter:
    """Wraps the Claude call to count tokens (incl. cache) and cost, without changing behaviour."""
    def __init__(self):
        self.calls = self.input = self.output = self.cache_read = self.cache_write = 0
        self.cost = 0.0
        self.models = set()

    def __call__(self, **kwargs):
        from app.ask import _client_create
        r = _client_create(**kwargs)
        u = r.usage
        read, write = u.cache_read_input_tokens or 0, u.cache_creation_input_tokens or 0
        self.calls += 1
        self.input += u.input_tokens
        self.output += u.output_tokens
        self.cache_read += read
        self.cache_write += write
        self.cost += cost_usd(kwargs["model"], u.input_tokens, u.output_tokens, read, write)
        self.models.add(kwargs["model"])
        return r


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--category")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-cache", action="store_true", help="turn prompt caching off, to measure its saving")
    ap.add_argument("--judge", action="store_true", help="also score readability with an LLM judge (~$0.01)")
    ap.add_argument("--jury", action="store_true", help="readability from a 3-model jury instead of one judge")
    ap.add_argument("--routing", choices=["routed", "haiku", "sonnet"], default="routed",
                    help="model strategy: routed (default), everything on Haiku, or everything on Sonnet")
    ap.add_argument("--price-in", type=float, help=argparse.SUPPRESS)      # prices now come from app/audit.py
    ap.add_argument("--price-out", type=float, help=argparse.SUPPRESS)
    args = ap.parse_args()
    ask.USE_PROMPT_CACHE = not args.no_cache
    routing.MODE = args.routing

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
    judge_meter = Meter()                     # judge calls are counted separately, so they don't skew answer cost
    for c in cases:
        meter = Meter()
        start = time.perf_counter()
        trace: list = []
        with SessionLocal() as db:
            r = answer_question(db, c.question, c.job_id, create=meter, trace=trace)
        secs = time.perf_counter() - start
        results = {getattr(chk, "__name__", str(chk)): bool(chk(r)) for chk in c.checks}
        if r.source == "clarification" or not (args.judge or args.jury):
            grade = {}
        elif args.jury:
            grade = jury(c.question, r.answer, judge_meter)
        else:
            grade = judge(c.question, r.answer, judge_meter)
        passed = all(results.values())
        meters.append(meter)
        rows.append({"readability": grade.get("readability"), "judge_comment": grade.get("comment"),
                     "jury": grade.get("jurors"), "jury_spread": grade.get("spread"),
                     "route": ask.route_question(c.question).tier, "models": sorted(meter.models),
                     "tool_trace": json.dumps(trace, default=str)[:20000], "job_id": c.job_id,
                     "cost_usd": round(meter.cost, 6), "cache_read_tokens": meter.cache_read,
                     "cache_write_tokens": meter.cache_write, "id": c.id, "category": c.category, "question": c.question, "passed": passed,
                     "checks": results, "source": r.source, "tools": [t.name for t in r.tool_calls], "tool_inputs": [t.input for t in r.tool_calls],
                     "cited": [s.section_id for s in r.sources], "answer": r.answer, "seconds": round(secs, 2),
                     "claude_calls": meter.calls, "input_tokens": meter.input, "output_tokens": meter.output})
        mark = "PASS" if passed else "FAIL"
        failed = [k for k, v in results.items() if not v]
        print(f"{mark} {c.id:<8} {secs:5.1f}s {meter.input + meter.output:>6} tok  {meter.cache_read:>6} cached"
              f"  ${meter.cost:.5f}  {r.source:<13}"
              + (f"  failed: {', '.join(failed)}" if failed else ""))

    report(rows, meters, args, judge_meter)


def report(rows, meters, args, judge_meter=None) -> None:
    n = len(rows)
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r["passed"])
    sources = Counter(r["source"] for r in rows)
    secs = sorted(r["seconds"] for r in rows)
    tin, tout = sum(m.input for m in meters), sum(m.output for m in meters)
    tread, twrite = sum(m.cache_read for m in meters), sum(m.cache_write for m in meters)
    cost = sum(m.cost for m in meters)

    lines = [f"# Eval results - {datetime.now():%Y-%m-%d %H:%M}", "",
             f"Routing: `{args.routing}` | Cases: {n} | Prompt cache: {'on' if ask.USE_PROMPT_CACHE else 'off'} | Data: synthetic", "",
             f"**Overall pass rate: {sum(r['passed'] for r in rows)}/{n} ({sum(r['passed'] for r in rows) / n:.0%})**", "",
             "| Category | Passed | Rate |", "|---|---|---|"]
    for cat, res in by_cat.items():
        lines.append(f"| {cat} | {sum(res)}/{len(res)} | {sum(res) / len(res):.0%} |")
    p95 = secs[min(len(secs) - 1, int(round(0.95 * (len(secs) - 1))))]
    scores = [r["readability"] for r in rows if r.get("readability") is not None]
    spreads = [r["jury_spread"] for r in rows if r.get("jury_spread") is not None]
    tiers = Counter(r["route"] for r in rows)
    lines += ["", "| Metric | Value |", "|---|---|",
              f"| Verified on first try (source = claude) | {sources['claude']}/{n} |",
              f"| Needed a retry | {sources['claude_retry']} |",
              f"| Fell back to template | {sources['fallback']} |",
              f"| Asked a clarifying question | {sources['clarification']} |",
              (f"| Readability (LLM judge, 1-5) | avg {statistics.mean(scores):.2f}, "
               f"{sum(x >= 4 for x in scores)}/{len(scores)} scored 4+ |") if scores else "| Readability | run with --judge |",
              (f"| Jury agreement (judges within 1 point) | {sum(x <= 1 for x in spreads)}/{len(spreads)} |"
               if spreads else "| Jury | run with --jury |"),
              f"| Routes used | {', '.join(f'{k} {v}' for k, v in tiers.items())} |",
              f"| Latency p50 / p95 | {statistics.median(secs):.1f}s / {p95:.1f}s |",
              f"| Claude calls per question (avg) | {sum(m.calls for m in meters) / n:.1f} |",
              f"| Tokens in / out (uncached input) | {tin:,} / {tout:,} |",
              f"| Cache read / cache write tokens | {tread:,} / {twrite:,} |",
              f"| Cost (total / per question) | ${cost:.4f} / ${cost / n:.5f} |"]
    if judge_meter and judge_meter.calls:
        lines.append(f"| Judge cost (not included above) | ${judge_meter.cost:.4f} |")
    failed = [r for r in rows if not r["passed"]]
    if failed:
        lines += ["", "## Failures", ""]
        for r in failed:
            bad = [k for k, v in r["checks"].items() if not v]
            lines += [f"- **{r['id']}** {r['question']}", f"  - failed: {', '.join(bad)}",
                      f"  - tools: {r['tools']} | cited: {r['cited']} | source: {r['source']}",
                      f"  - tool inputs: {r.get('tool_inputs')}",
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
