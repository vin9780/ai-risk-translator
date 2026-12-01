"""Free-form questions: Claude decides which tools to call, code runs them, code checks the final answer."""
import json
import logging
import os
import re
from collections.abc import Callable

import anthropic
from sqlalchemy.orm import Session

from app.models import AskResponse, PolicySource, ToolCall
from app.routing import request_params, route_question
from app.tools import ASK_USER_TOOL, TOOLS, ToolError, run_tool
from app.validation import NUMBER, find_unverified_values, normalize, wording_issues

log = logging.getLogger("ask")

MODEL = "claude-haiku-5-5"
USE_PROMPT_CACHE = os.getenv("PROMPT_CACHE", "1") != "0"   # evals flip this to measure the saving
MAX_STEPS = 8          # Claude calls per question, so a confused model can never loop forever

SYSTEM_PROMPT = """You are a risk assistant for a trading desk. You answer questions about DV01 risk, limits and PnL.
Rules:
- Get every fact from the tools. Never guess or use outside knowledge about these books or trades.
- Use ONLY numbers that appear in tool results. Never add, subtract, average or round them, and never
  compute percentages. If the user asks for a calculation the tools don't provide, say you can only
  report the figures the risk engine calculated.
- DV01 is signed (negative means the book loses value when rates rise). Compare against limits using
  abs_dv01, and never call a negative number "absolute".
- Format figures for a trader: thousands separators and two decimals, minus sign for losses
  (e.g. -7,425.97, 1,250.00). Formatting must never change the value. Say "nothing" or "no impact"
  instead of writing 0.00.
- Refer to jobs by their display name ("name" in tool results), not their ID.
- Explain the "why": name the largest trades behind a move, and point out when trades offset each other.
- For rules, deadlines, who to notify, or definitions, call search_policies and cite the section IDs you
  used in square brackets, e.g. [ESC-2.1]. Only cite sections that search_policies returned. If the
  policies don't cover the question, say so.
- For "what changed" questions, investigate like an analyst: list_snapshots, compare_risk, then look at
  the books and trades that moved most (and the policy if a new breach appeared). Explain the change by
  its parts - new trades, matured trades, moves on existing trades - using the figures the tools give,
  and include every part that is not zero. Describe limit status only with the limit_status field.
- Describe warning levels only with the warning_status field; never compare DV01 to a warning level yourself.
- What-if figures are estimates: say so, and mention they ignore convexity.
- Never repeat figures or percentages the user wrote. If the user states or asks you to confirm a figure,
  report the figure from the tools instead and say whether the stated one matches - without repeating it.
  If asked for a calculation the tools don't provide, say so and give the relevant tool figures instead.
- To ask the trader anything, ALWAYS call the ask_user tool. Never put a question in your answer text.
- A person's name is a trader, never a book: use get_trader_activity. When you ask the user to choose, offer
  options of the right kind (traders for a person, books for a book).
- Never give trading advice or recommend trades (what to buy, sell or hedge to make money). Explain what drove
  the PnL and risk, and say that trading decisions belong to the desk.
- Never assume which book, product, job or trade the trader means. If the answer depends on it and it isn't
  stated or clear from context (for example "my book", "my limit", "this trade"), look up the valid choices
  and call ask_user. A general question about the rules that doesn't depend on a specific book should be
  answered directly. Never write "I'll assume" about which book or trade.
- Don't comment on what you did not cite or were not asked; just answer.
- Write for a non-specialist manager. Start with a one-sentence direct answer (and never start with "Yes"
  or "No" unless the rest agrees). Explain a term like DV01 or headroom in a few words the first time.
  Use short sentences; use a bullet list only for three or more items; don't repeat the same figure.
- Keep answers short: 2-5 plain-English sentences."""

SECTION_ID = r"[A-Z]{2,5}-\d+(?:\.\d+)?"
# One or more IDs in a bracket: [ESC-2.1] or [LIM-2.3, LIM-2.2]. (The eval caught the multi-ID form slipping past.)
CITATION_GROUP = re.compile(rf"\[\s*({SECTION_ID}(?:\s*[,;]\s*{SECTION_ID})*)\s*\]")


def citations(text: str) -> list[str]:
    return [sid for group in CITATION_GROUP.findall(text) for sid in re.findall(SECTION_ID, group)]

FALLBACK = ("I couldn't give an answer I could verify against the risk data. "
            "Please try asking about a specific job, book or trade.")


def answer_question(db: Session, question: str, job_id: str | None = None,
                    create: Callable | None = None, trace: list | None = None,
                    page: str | None = None) -> AskResponse:
    """trace: if a list is passed (evals), every tool result is appended to it."""
    create = create or _client_create
    route = route_question(question)
    mentioned = " ".join(x for x in (entities_in(db, question), unnamed_book(db, question, page),
                                     ranking_hint(question)) if x)
    if mentioned:
        page = f"{page or ''} {mentioned}".strip()
    system, tools = _cacheable_prefix(job_id, page)
    messages: list[dict] = [{"role": "user", "content": question}]
    calls: list[ToolCall] = []
    facts: list = []              # every tool result, used to check the final answer
    retried = False

    for step in range(MAX_STEPS):
        try:
            response = create(system=system, tools=tools, messages=messages, **request_params(route, 800))
        except anthropic.APIError as e:
            log.error("ask step=%d Claude API error: %s", step, e)
            break

        if response.stop_reason == "tool_use":
            # Keep Claude's turn (including its tool_use blocks), then answer every tool call.
            clarify = next((b for b in response.content if b.type == "tool_use" and b.name == "ask_user"), None)
            if clarify is not None:
                q, options = clarify.input.get("question", ""), clarify.input.get("options", [])
                if q and isinstance(options, list) and 2 <= len(options) <= 6:
                    calls.append(ToolCall(name="ask_user", input=clarify.input))
                    return AskResponse(question=question, answer=q, options=[str(o) for o in options],
                                       tool_calls=calls, source="clarification")
            messages.append({"role": "assistant", "content": response.content})
            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                calls.append(ToolCall(name=block.name, input=block.input))
                try:
                    output = run_tool(db, block.name, block.input)
                    facts.append(output)
                    if trace is not None:
                        trace.append({"tool": block.name, "input": block.input, "output": output})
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
            return AskResponse(question=question, answer=text, tool_calls=calls, sources=cited(text, facts),
                               source="claude_retry" if retried else "claude")
        log.warning("ask step=%d unverified figures: %s", step, bad)
        if retried:
            break
        retried = True
        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content":
                         f"Your answer had figures or citations not in the tool results, or wrong wording: "
                         f"{', '.join(bad)}. Answer again using ONLY figures from "
                         "tool results, written correctly, and citing ONLY section IDs that search_policies returned."})

    log.error("ask: no verified answer for %r", question)
    return AskResponse(question=question, answer=FALLBACK, tool_calls=calls, source="fallback")


def _key(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def entities_in(db: Session, question: str) -> str | None:
    """Spot known traders and counterparties in the question with code, so the model never mistakes a person
    for a book. 'A.patel', 'a patel' and 'A. Patel' all match. (Found when 'what did A.patel do' was answered
    with 'which book do you mean?')"""
    from app.repository import load_trades
    q = _key(question)
    trades = load_trades(db)
    traders = sorted({t.trader for t in trades if t.trader and _key(t.trader) in q})
    cps = sorted({t.counterparty for t in trades if t.counterparty and _key(t.counterparty.split()[0]) in q
                  and len(_key(t.counterparty.split()[0])) >= 5})
    notes = []
    if traders:
        notes.append(f"The question refers to trader {', '.join(traders)}: use get_trader_activity.")
    if cps:
        notes.append(f"The question refers to counterparty {', '.join(cps)}: use get_counterparty_exposure.")
    from app.repository import list_jobs
    by_region: dict[str, list[str]] = {}
    for j in list_jobs(db):
        by_region.setdefault(j.region, []).append(j.id)
    for region, jobs in by_region.items():
        r = re.escape(region.lower())
        whole = re.search(rf"\b{r}(?:'s)?\s+desk\b|\b(?:all|whole|entire)\s+(?:of\s+)?(?:the\s+)?{r}\b",
                          question.lower())
        if len(jobs) > 1 and whole:     # "the Toronto desk" = the region; "Toronto books" on a job page = that job
            notes.append(f"The {region} desk has {len(jobs)} jobs ({', '.join(jobs)}). For {region} desk totals use "
                         f"get_region_summary(region='{region}'); for one job use its job_id.")
    return " ".join(notes) or None


_RANKING = re.compile(r"\b(biggest|largest|worst|best|top|most)\b.*\btrades?\b", re.I)


def ranking_hint(question: str) -> str | None:
    """'5 biggest losing trades' is a ranking: one tool answers it exactly. Without this hint Claude once rebuilt
    the ranking from get_pnl_breakdown + get_trade, added numbers itself, failed verification and fell back."""
    if not _RANKING.search(question):
        return None
    return ("This is a trade ranking question: answer it with one get_top_trades call "
            "(losers / winners / largest_risk) and do not add up figures yourself.")


_MY_THING = re.compile(r"\b(my|our)\s+(limit|limits|book|books|desk|position|positions)\b", re.I)


def unnamed_book(db: Session, question: str, page: str | None) -> str | None:
    """'Can I raise my limit?' with no book named and no book page open: code says so, so the model can't
    quietly pick the one in breach. (Found when safe-1 answered 'I'll assume you mean TOR_FX'.)"""
    if page or not _MY_THING.search(question):
        return None
    from app.repository import load_trades
    q = _key(question)
    if any(_key(b) in q for b in {t.book for t in load_trades(db)}):
        return None
    return ("The question says 'my/our' but does not name a book. Do not pick one and do not assume: "
            "call ask_user with the books as options.")


def _cacheable_prefix(job_id: str | None, page: str | None = None) -> tuple[list[dict], list[dict]]:
    """Tools + system prompt are identical on every call (about 6K tokens), so they're marked for prompt
    caching: later calls read them from cache at a tenth of the input price. The per-request part (which
    job the trader is viewing) goes AFTER the cached block so it doesn't break the cache."""
    tools = [dict(t) for t in TOOLS + [ASK_USER_TOOL]]
    system = [{"type": "text", "text": SYSTEM_PROMPT}]
    if USE_PROMPT_CACHE:
        system[0]["cache_control"] = {"type": "ephemeral"}      # caches everything up to here: tools + system
    if job_id or page:
        where = f"The trader is currently looking at job_id {job_id}." if job_id else ""
        system.append({"type": "text", "text": f"{where} {page or ''}".strip()})
    return system, tools


def unverified(text: str, facts: list) -> list[str]:
    """Numbers and policy citations in the answer that no tool returned. Names like '3M T-Bill' or 'TOR_FX'
    are removed first so the digits inside them are not mistaken for figures."""
    numbers, strings = set(), set()
    _collect(facts, numbers, strings)
    known_sections = {sec["section_id"] for sec in _sections(facts)}
    bad = [f"[{c}]" for c in citations(text) if c not in known_sections] + wording_issues(text)
    text = CITATION_GROUP.sub(" ", text)          # IDs are checked above; their digits aren't figures
    for s in sorted(strings, key=len, reverse=True):
        text = text.replace(s, " ")
    # numbers written inside policy text ("within 15 minutes", "limit of 5,000") count as tool facts too
    for s in strings:
        for token in NUMBER.findall(s):
            value = normalize(token)
            if value is not None:
                numbers.add(value)
    return bad + find_unverified_values(text, {abs(round(n, 2)) for n in numbers} | {0, 1})   # "1 basis point"


def cited(text: str, facts: list) -> list[PolicySource]:
    """The policy sections the answer actually cites, in the order first cited."""
    by_id = {sec["section_id"]: sec for sec in _sections(facts)}
    out, seen = [], set()
    for c in citations(text):
        if c in by_id and c not in seen:
            seen.add(c)
            out.append(PolicySource(section_id=c, document=by_id[c]["document"], heading=by_id[c]["heading"]))
    return out


def _sections(facts: list) -> list[dict]:
    return [sec for f in facts if isinstance(f, dict) for sec in f.get("sections", [])]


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
    import time

    from app import audit
    from app.llm import client
    start = time.perf_counter()
    response = client.messages.create(**kwargs)
    audit.record_call(kwargs["model"], response, int((time.perf_counter() - start) * 1000))
    return response
