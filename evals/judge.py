"""LLM-as-a-judge for READABILITY only. Facts are checked by code, never by a model:
a judge model can't be trusted to verify numbers, but it is good at 'would a non-specialist understand this?'"""
import json

from app.routing import thinking_off

JUDGE_MODEL = "claude-haiku-5-5"
RUBRIC = """You are grading an answer written for a NON-TECHNICAL stakeholder (e.g. a business manager) about a
trading desk's risk. Grade ONLY readability - not whether the numbers are right.

Score each from 1 (poor) to 5 (excellent):
- clarity: easy to follow, well organised, gets to the point
- plain_language: jargon is avoided or briefly explained (DV01, basis point, carry, ...)
- conciseness: no padding or repetition for what was asked

Respond with ONLY JSON: {"clarity": n, "plain_language": n, "conciseness": n, "comment": "<one short sentence>"}"""


JURY = ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"]


def jury(question: str, answer: str, create) -> dict:
    """LLM-as-a-jury: three different models grade independently; the MEDIAN is the score, so one
    lenient or harsh judge can't swing it. The spread shows how much the judges disagree."""
    votes = {m: judge(question, answer, create, model=m).get("readability") for m in JURY}
    scores = sorted(v for v in votes.values() if v is not None)
    if not scores:
        return {"readability": None, "comment": "no juror produced a score"}
    median = scores[len(scores) // 2] if len(scores) % 2 else round((scores[0] + scores[-1]) / 2, 2)
    return {"readability": median, "jurors": votes, "spread": round(scores[-1] - scores[0], 2), "comment": ""}


def judge(question: str, answer: str, create, model: str = JUDGE_MODEL) -> dict:
    r = create(model=model, max_tokens=1000, **thinking_off(model), system=RUBRIC,
               messages=[{"role": "user", "content": f"<question>{question}</question>\n<answer>{answer}</answer>"}])
    text = "".join(b.text for b in r.content if b.type == "text")
    try:
        data = json.loads(text[text.find("{"): text.rfind("}") + 1])
        scores = [int(data[k]) for k in ("clarity", "plain_language", "conciseness")]
        if not all(1 <= s <= 5 for s in scores):
            raise ValueError(scores)
    except (ValueError, KeyError, json.JSONDecodeError):
        return {"readability": None, "comment": "judge output unparseable"}
    return {"readability": round(sum(scores) / 3, 2), **data}
