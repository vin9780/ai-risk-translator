"""Free-form questions: Claude decides which tools to call, code runs them, code checks the final answer."""
import json
import logging
from collections.abc import Callable

import anthropic
from sqlalchemy.orm import Session

from app.models import AskResponse, ToolCall
from app.tools import TOOLS, ToolError, run_tool
from app.validation import find_unverified_values

log = logging.getLogger("ask")

MODEL = "claude-haiku-5-5"
MAX_STEPS = 6          # Claude calls per question, so a confused model can never loop forever

SYSTEM_PROMPT = """You are a risk assistant for a trading desk. You answer questions about DV01 risk, limits and PnL.
Rules:
- Get every fact from the tools. Never guess or use outside knowledge about these books or trades.
- Use ONLY numbers that appear in tool results. Never add, subtract, average or round them, and never
  compute percentages. If the user asks for a calculation the tools don't provide, say you can only
  report the figures the risk engine calculated.
- Format figures for a trader: thousands separators and two decimals, minus sign for losses
  (e.g. -7,425.97, 1,250.00). Formatting must never change the value. Say "nothing" or "no impact"
  instead of writing 0.00.
- Refer to jobs by their display name ("name" in tool results), not their ID.
- Explain the "why": name the largest trades behind a move, and point out when trades offset each other.
- Keep answers short: 2-5 plain-English sentences."""

FALLBACK = ("I couldn't give an answer I could verify against the risk data. "
            "Please try asking about a specific job, book or trade.")


def answer_question(db: Session, question: str, job_id: str | None = None,
                    create: Callable | None = None) -> AskResponse:
    create = create or _client_create
    system = SYSTEM_PROMPT + (f"\nThe trader is currently looking at job_id {job_id}." if job_id else "")
    messages: list[dict] = [{"role": "user", "content": question}]
    calls: list[ToolCall] = []
    facts: list = []              # every tool result, used to check the final answer
    retried = False

    for step in range(MAX_STEPS):
        try:
            response = create(model=MODEL, max_tokens=800, system=system, tools=TOOLS,
                              messages=messages, thinking={"type": "disabled"})
        except anthropic.APIError as e:
            log.error("ask step=%d Claude API error: %s", step, e)
            break

        if response.stop_reason == "tool_use":
            # Keep Claude's turn (including its tool_use blocks), then answer every tool call.
            messages.append({"role": "assistant", "content": response.content})
            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                calls.append(ToolCall(name=block.name, input=block.input))
                try:
                    output = run_tool(db, block.name, block.input)
                    facts.append(output)
                    results.append({"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(output)})
                except (ToolError, TypeError) as e:          # bad name or arguments: tell Claude, let it fix it
                    log.warning("ask tool=%s error: %s", block.name, e)
                    results.append({"type": "tool_result", "tool_use_id": block.id,
                                    "content": str(e), "is_error": True})
            messages.append({"role": "user", "content": results})
            continue

        # Final answer: check every number against what the tools returned.
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        bad = unverified(text, facts) if text else ["(empty answer)"]
        if not bad:
            return AskResponse(question=question, answer=text, tool_calls=calls,
                               source="claude_retry" if retried else "claude")
        log.warning("ask step=%d unverified figures: %s", step, bad)
        if retried:
            break
        retried = True
        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content":
                         f"Your answer contained figures that are not in the tool results: {', '.join(bad)}. "
                         "Answer again using ONLY figures from tool results, written exactly as given."})

    log.error("ask: no verified answer for %r", question)
    return AskResponse(question=question, answer=FALLBACK, tool_calls=calls, source="fallback")


def unverified(text: str, facts: list) -> list[str]:
    """Numbers in the answer that no tool returned. Names like '3M T-Bill' or 'TOR_FX' are removed first
    so the digits inside them are not mistaken for figures."""
    numbers, strings = set(), set()
    _collect(facts, numbers, strings)
    for s in sorted(strings, key=len, reverse=True):
        text = text.replace(s, " ")
    return find_unverified_values(text, {abs(round(n, 2)) for n in numbers} | {0, 1})   # "1 basis point"


def _collect(value, numbers: set, strings: set) -> None:
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        numbers.add(value)
    elif isinstance(value, str):
        strings.add(value)
    elif isinstance(value, dict):
        for v in value.values():
            _collect(v, numbers, strings)
    elif isinstance(value, list):
        numbers.add(len(value))       # counts like "4 books" come straight from the data
        for v in value:
            _collect(v, numbers, strings)


def _client_create(**kwargs):
    from app.llm import client
    return client.messages.create(**kwargs)
