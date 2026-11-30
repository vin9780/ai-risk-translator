"""The eval harness itself: every case can be built from the data and every check runs."""
from app.db import SessionLocal
from app.models import AskResponse, PolicySource, ToolCall
from evals.cases import build_cases
from evals.checks import cites, mentions, mentions_number, not_mentions_number, used_tool


def test_all_cases_build_from_the_database():
    with SessionLocal() as db:
        cases = build_cases(db)
    assert len(cases) == 30 and len({c.id for c in cases}) == 30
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
