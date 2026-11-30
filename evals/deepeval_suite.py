"""DeepEval metrics on the latest eval run - complements our deterministic checks.

Our checks verify every NUMBER and citation exactly. They can't judge CLAIMS like "the book was brought back
under its limit" (no number involved). DeepEval's Faithfulness metric breaks the answer into claims and checks
each against the tool outputs; Answer Relevancy checks the answer addresses the question.

Run after `python -m evals.run`:   python -m evals.deepeval_suite [--limit 20] [--judge-model claude-haiku-5-5]"""
import argparse
import json
import os
import time
from pathlib import Path

os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")     # no usage data sent to the vendor

from deepeval.metrics import AnswerRelevancyMetric, FaithfulnessMetric  # noqa: E402
from deepeval.models import DeepEvalBaseLLM  # noqa: E402
from deepeval.test_case import LLMTestCase  # noqa: E402

from app.audit import cost_usd  # noqa: E402
from app.routing import thinking_off  # noqa: E402

RESULTS = Path(__file__).parent / "results"


class ClaudeJudge(DeepEvalBaseLLM):
    """DeepEval's built-in Anthropic wrapper sends a temperature setting our SDK setup rejects, so this
    small adapter calls Claude the same way the rest of the app does, and counts the cost."""
    def __init__(self, model: str):
        self.model_name, self.cost = model, 0.0
        super().__init__(model)

    def load_model(self):
        from app.llm import client
        return client

    def generate(self, prompt: str, schema=None, **_) -> str:
        if schema is not None:
            prompt += "\n\nRespond with ONLY a valid JSON object, no other text."
        r = self.model.messages.create(model=self.model_name, max_tokens=2000, **thinking_off(self.model_name),
                                       messages=[{"role": "user", "content": prompt}])
        self.cost += cost_usd(self.model_name, r.usage.input_tokens, r.usage.output_tokens)
        text = "".join(b.text for b in r.content if b.type == "text")
        if schema is not None and "{" in text:
            text = text[text.find("{"): text.rfind("}") + 1]
        return text

    async def a_generate(self, prompt: str, schema=None, **kw) -> str:
        return self.generate(prompt, schema, **kw)

    def get_model_name(self) -> str:
        return self.model_name


def context_from(trace_json: str) -> list[str]:
    """Each tool result becomes one context passage."""
    try:
        trace = json.loads(trace_json or "[]")
    except json.JSONDecodeError:
        return []
    return [f"{t['tool']}({json.dumps(t['input'])}) -> {json.dumps(t['output'], default=str)[:3000]}" for t in trace]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--judge-model", default="claude-haiku-5-5")
    ap.add_argument("--file", help="a results .json (default: the latest)")
    args = ap.parse_args()

    path = Path(args.file) if args.file else max(RESULTS.glob("*.json"), key=lambda p: p.stat().st_mtime)
    rows = [r for r in json.loads(path.read_text())
            if r.get("tool_trace") and r["source"] in ("claude", "claude_retry") and context_from(r["tool_trace"])]
    rows = rows[: args.limit] if args.limit else rows
    print(f"DeepEval on {len(rows)} answers from {path.name} (judge: {args.judge_model})\n")

    judge = ClaudeJudge(args.judge_model)
    out = []
    for r in rows:
        case = LLMTestCase(input=r["question"], actual_output=r["answer"], retrieval_context=context_from(r["tool_trace"]))
        faith = FaithfulnessMetric(model=judge, threshold=0.8, async_mode=False, include_reason=True)
        relev = AnswerRelevancyMetric(model=judge, threshold=0.7, async_mode=False, include_reason=True)
        try:
            faith.measure(case, _show_indicator=False)
            relev.measure(case, _show_indicator=False)
        except Exception as e:                                   # one bad judge reply shouldn't stop the run
            print(f"  {r['id']:<18} skipped: {type(e).__name__}: {str(e)[:120]}")
            continue
        out.append({"id": r["id"], "faithfulness": faith.score, "relevancy": relev.score,
                    "faith_reason": faith.reason, "relev_reason": relev.reason})
        flag = "" if faith.score >= 0.8 else "   <- unsupported claim(s)"
        print(f"  {r['id']:<18} faithfulness {faith.score:.2f}   relevancy {relev.score:.2f}{flag}")
        time.sleep(0.1)

    if not out:
        return
    n = len(out)
    avg = lambda k: sum(o[k] for o in out) / n                    # noqa: E731
    print(f"\n# DeepEval ({n} answers, judge {args.judge_model})\n")
    print("| Metric | Average | Passing |")
    print("|---|---|---|")
    print(f"| Faithfulness (claims supported by tool outputs) | {avg('faithfulness'):.2f} | "
          f"{sum(o['faithfulness'] >= 0.8 for o in out)}/{n} (>= 0.8) |")
    print(f"| Answer relevancy | {avg('relevancy'):.2f} | {sum(o['relevancy'] >= 0.7 for o in out)}/{n} (>= 0.7) |")
    print(f"\nJudge cost: ${judge.cost:.4f}")
    for o in out:
        if o["faithfulness"] < 0.8:
            print(f"\n{o['id']}: {o['faith_reason']}")
    (RESULTS / f"{path.stem}-deepeval.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
