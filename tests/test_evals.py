"""The eval harness itself: every case can be built from the data and every check runs."""
from app.db import SessionLocal
from app.models import AskResponse, PolicySource, ToolCall
from evals.cases import build_cases
from evals.checks import cites, mentions, mentions_number, not_mentions_number, used_tool


def test_all_cases_build_from_the_database():
    with SessionLocal() as db:
        cases = build_cases(db)
    assert len(cases) == 67 and len({c.id for c in cases}) == 67
    assert {c.category for c in cases} == {"risk", "pnl", "policy", "combined", "agent", "safety"}
    dummy = AskResponse(question="q", answer="nothing")
    for c in cases:
        for chk in c.checks:
            assert isinstance(chk(dummy), bool)          # every check runs


def test_checks_grade_correctly():
    r = AskResponse(question="q", answer="TOR_FX is over by -4,873.56 [ESC-2.1].",
                    tool_calls=[ToolCall(name="get_book_detail", input={})],
                    sources=[PolicySource(section_id="ESC-2.1", document="d", heading="h")])
    assert mentions_number(4873.56)(r) and not not_mentions_number(4873.56)(r)
    assert mentions("tor_fx")(r) and not mentions("TOR_RATES")(r)
    assert used_tool("get_book_detail")(r) and not used_tool("compare_risk")(r)
    assert cites("ESC-2.1")(r) and not cites("ESC-2.3")(r)


def test_deepeval_context_and_judge_adapter():
    import json
    from types import SimpleNamespace as NS
    from evals.deepeval_suite import ClaudeJudge, context_from

    trace = json.dumps([{"tool": "get_book_detail", "input": {"book": "TOR_FX"}, "output": {"total_dv01": -1.0}}])
    assert context_from(trace) == ['get_book_detail({"book": "TOR_FX"}) -> {"total_dv01": -1.0}']

    class FakeClient:
        class messages:
            @staticmethod
            def create(**kw):
                return NS(content=[NS(type="text", text='Sure: {"verdict": "yes"} done')],
                          usage=NS(input_tokens=100, output_tokens=10))
    judge = ClaudeJudge.__new__(ClaudeJudge)
    judge.model_name, judge.cost, judge.model = "claude-haiku-5-5", 0.0, FakeClient
    assert judge.generate("p", schema=dict) == '{"verdict": "yes"}' and judge.cost > 0


def test_jury_takes_the_median():
    from types import SimpleNamespace as NS
    from evals.judge import jury
    scores = iter([2, 2, 2, 4, 4, 4, 5, 5, 5])          # haiku 2s, sonnet 4s, opus 5s
    def fake(**kw):
        a = next(scores); b = next(scores); c = next(scores)
        return NS(content=[NS(type="text", text=f'{{"clarity": {a}, "plain_language": {b}, "conciseness": {c}, "comment": "x"}}')])
    r = jury("q", "a", fake)
    assert r["readability"] == 4 and r["spread"] == 3
