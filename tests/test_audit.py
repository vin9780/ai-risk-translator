"""Audit trail and per-request cost: every model interaction is recorded with tokens, cost and latency."""
from types import SimpleNamespace as NS

from fastapi.testclient import TestClient

from app import audit
from app.db import SessionLocal
from app.main import app
from app.models import ExplanationOutput
from app.tables import LlmCallRow, LlmRequestRow

client = TestClient(app)


def usage(inp, out, read=0, write=0):
    return NS(input_tokens=inp, output_tokens=out, cache_read_input_tokens=read, cache_creation_input_tokens=write)


def test_cost_uses_haiku_prices():
    # 1M input at $0.10 + 1M output at $0.50 + 1M cache reads at $0.01
    assert round(audit.cost_usd("claude-haiku-5-5", 1_000_000, 1_000_000, 1_000_000), 4) == 0.61


def test_ask_request_and_calls_are_audited(monkeypatch):
    def fake(**kw):
        r = NS(content=[NS(type="text", text="I can only help with this desk's risk and PnL.")],
               stop_reason="end_turn", usage=usage(3000, 40, read=2500))
        audit.record_call(kw["model"], r, 120)
        return r
    monkeypatch.setattr("app.ask._client_create", fake)
    body = client.post("/ask", json={"question": "What's the weather?", "job_id": "test_tor"}).json()
    u = body["usage"]
    assert u["claude_calls"] == 1 and u["input_tokens"] == 3000 and u["cache_read_tokens"] == 2500
    assert u["cost_usd"] == round(audit.cost_usd("claude-haiku-5-5", 3000, 40, 2500), 6)
    with SessionLocal() as db:
        req = db.get(LlmRequestRow, u["request_id"])
        assert req.endpoint == "ask" and req.subject == "What's the weather?" and req.outcome == "claude"
        assert db.query(LlmCallRow).filter_by(request_id=u["request_id"]).count() == 1


def test_explain_is_audited_with_retries_counted(monkeypatch):
    answers = iter([ExplanationOutput(explanation="It is 99% over."), ExplanationOutput(explanation="It is over.")])

    def fake(summary, extra=None):
        audit.record_call("claude-haiku-5-5", NS(usage=usage(500, 30), stop_reason="end_turn"), 80)
        return next(answers)
    monkeypatch.setattr("app.llm.request_explanation", fake)
    body = client.post("/explain", json={"book": "LDN_CREDIT"}).json()
    assert body["source"] == "claude_retry" and body["usage"]["claude_calls"] == 2


def test_audit_endpoints():
    rows = client.get("/audit/requests", params={"limit": 5}).json()
    assert rows and {"request_id", "endpoint", "outcome", "cost_usd", "answer"} <= rows[0].keys()
    s = client.get("/audit/summary").json()
    assert s["total_requests"] >= 2 and s["total_cost_usd"] > 0


def test_calls_outside_a_request_are_ignored():
    audit.record_call("claude-haiku-5-5", NS(usage=usage(1, 1)), 1)       # e.g. evals: must not raise
