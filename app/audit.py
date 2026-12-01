"""Audit trail and cost tracking for every model interaction.

Each user request (an Ask question or an Explain click) gets a request ID. Every Claude call inside it is
recorded with tokens, cost and latency; the request itself is recorded with its question, final answer,
outcome and tools. Nothing here changes behaviour - it only observes."""
import json
import logging
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from app.db import SessionLocal

log = logging.getLogger("audit")

# USD per million tokens: (input, output, cache read, cache write 5-min). Prompts under 100K tokens.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "claude-sonnet-5-5": (2.00, 10.00, 0.20, 2.50),
    "claude-opus-5-5": (4.00, 20.00, 0.40, 5.00),
}


def cost_usd(model: str, inp: int, out: int, cache_read: int = 0, cache_write: int = 0) -> float:
    p_in, p_out, p_read, p_write = PRICES.get(model, PRICES["claude-haiku-5-5"])
    return (inp * p_in + out * p_out + cache_read * p_read + cache_write * p_write) / 1_000_000


@dataclass
class Call:
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    latency_ms: int
    stop_reason: str | None

    @property
    def cost(self) -> float:
        return cost_usd(self.model, self.input_tokens, self.output_tokens, self.cache_read_tokens, self.cache_write_tokens)


@dataclass
class Tracker:
    endpoint: str
    subject: str
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    started: float = field(default_factory=time.perf_counter)
    calls: list[Call] = field(default_factory=list)

    def summary(self) -> dict:
        return {
            "request_id": self.request_id,
            "claude_calls": len(self.calls),
            "input_tokens": sum(c.input_tokens for c in self.calls),
            "output_tokens": sum(c.output_tokens for c in self.calls),
            "cache_read_tokens": sum(c.cache_read_tokens for c in self.calls),
            "cache_write_tokens": sum(c.cache_write_tokens for c in self.calls),
            "cost_usd": round(sum(c.cost for c in self.calls), 6),
            "models": sorted({c.model for c in self.calls}),
            "latency_ms": int((time.perf_counter() - self.started) * 1000),
        }


_current: ContextVar[Tracker | None] = ContextVar("audit_tracker", default=None)


@contextmanager
def track(endpoint: str, subject: str):
    """Open a request scope; Claude calls made inside it are attributed to this request."""
    t = Tracker(endpoint=endpoint, subject=subject[:500])
    token = _current.set(t)
    try:
        yield t
    finally:
        _current.reset(token)


def record_call(model: str, response, latency_ms: int) -> None:
    """Called right after every Claude API call. Safe outside a request scope (e.g. evals): then a no-op."""
    t = _current.get()
    usage = getattr(response, "usage", None)
    if t is None or usage is None:
        return
    t.calls.append(Call(
        model=model,
        input_tokens=getattr(usage, "input_tokens", 0) or 0,
        output_tokens=getattr(usage, "output_tokens", 0) or 0,
        cache_read_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
        cache_write_tokens=getattr(usage, "cache_creation_input_tokens", 0) or 0,
        latency_ms=latency_ms,
        stop_reason=getattr(response, "stop_reason", None),
    ))


def save(t: Tracker, outcome: str, answer: str, tools: list[str] | None = None) -> dict:
    """Write the request and its calls to the database. Audit failures are logged, never raised:
    losing an audit row must not break the user's answer (but it is logged loudly)."""
    from app.tables import LlmCallRow, LlmRequestRow
    s = t.summary()
    models = s.pop("models")
    try:
        with SessionLocal() as db:
            from app.auth import current_username
            db.add(LlmRequestRow(id=t.request_id, endpoint=t.endpoint, username=current_username.get(),
                                 subject=t.subject, answer=answer[:4000],
                                 outcome=outcome, tools=json.dumps(tools or []), claude_calls=s["claude_calls"],
                                 input_tokens=s["input_tokens"], output_tokens=s["output_tokens"],
                                 cache_read_tokens=s["cache_read_tokens"], cache_write_tokens=s["cache_write_tokens"],
                                 cost_usd=s["cost_usd"], latency_ms=s["latency_ms"]))
            db.add_all(LlmCallRow(request_id=t.request_id, seq=i, model=c.model, input_tokens=c.input_tokens,
                                  output_tokens=c.output_tokens, cache_read_tokens=c.cache_read_tokens,
                                  cache_write_tokens=c.cache_write_tokens, cost_usd=round(c.cost, 6),
                                  latency_ms=c.latency_ms, stop_reason=c.stop_reason)
                       for i, c in enumerate(t.calls))
            db.commit()
    except Exception as e:                       # pragma: no cover - visible in logs / CloudWatch
        log.error("AUDIT WRITE FAILED request=%s: %s", t.request_id, e)
    log.info("request=%s endpoint=%s outcome=%s models=%s calls=%d cost=$%.6f ms=%d", t.request_id, t.endpoint,
             outcome, ",".join(models), s["claude_calls"], s["cost_usd"], s["latency_ms"])
    return {**s, "models": models}
