"""MCP server tests through a real MCP client, connected in memory (no subprocess, no network)."""
import json

import anyio
import pytest
from mcp.client.client import Client

from app.mcp_server import mcp

EXPECTED_TOOLS = {"get_region_summary", "list_jobs", "get_job_risk", "get_book_detail", "get_pnl_breakdown", "get_product_summary",
                  "get_trade", "search_policies", "list_snapshots", "compare_risk", "what_if_rate_move",
                  "get_trader_activity", "get_attention_items", "get_desk_comparison",
                  "get_top_trades", "get_counterparty_exposure"}


def run(fn):
    async def go():
        async with Client(mcp) as client:
            return await fn(client)
    return anyio.run(go)


def data(result):
    return result.structured_content if result.structured_content else json.loads(result.content[0].text)


def test_lists_every_tool_as_read_only():
    tools = run(lambda c: c.list_tools()).tools
    assert {t.name for t in tools} == EXPECTED_TOOLS
    assert all(t.annotations and t.annotations.read_only_hint for t in tools)
    assert all(t.description for t in tools)


def test_tool_call_returns_engine_figures():
    r = run(lambda c: c.call_tool("get_job_risk", {"job_id": "test_tor"}))
    assert not r.is_error
    books = data(r)["books"]
    assert [b["book"] for b in books] == ["TOR_RATES", "TOR_CREDIT", "TOR_FX", "TOR_MMKT"]


def test_same_answer_as_the_rest_of_the_app():
    from app.db import SessionLocal
    from app.tools import run_tool
    with SessionLocal() as db:
        direct = run_tool(db, "get_book_detail", {"book": "TOR_FX"})
    via_mcp = data(run(lambda c: c.call_tool("get_book_detail", {"book": "TOR_FX"})))
    assert via_mcp["total_dv01"] == direct["total_dv01"] and via_mcp["over_by"] == direct["over_by"]


def test_bad_input_is_an_error_result_not_a_crash():
    r = run(lambda c: c.call_tool("get_job_risk", {"job_id": "test_xyz"}))
    assert r.is_error
    assert "Unknown job_id" in r.content[0].text


def test_policy_resources():
    async def go(c):
        res = await c.list_resources()
        index = await c.read_resource("policy://index")
        section = await c.read_resource("policy://sections/ESC-2.1")
        return res, index, section
    res, index, section = run(go)
    assert "policy://index" in {str(r.uri) for r in res.resources}
    assert len(json.loads(index.contents[0].text)) == 34
    assert "within 15 minutes" in section.contents[0].text


def test_briefing_prompt():
    async def go(c):
        prompts = await c.list_prompts()
        p = await c.get_prompt("overnight_briefing", {"job_id": "test_ldn"})
        return prompts, p
    prompts, p = run(go)
    assert "overnight_briefing" in {x.name for x in prompts.prompts}
    assert "test_ldn" in p.messages[0].content.text


def test_unknown_policy_section_is_not_found():
    async def go(c):
        try:
            await c.read_resource("policy://sections/XYZ-9")
        except Exception as e:          # the client raises the server's protocol error
            return str(e)
        return ""
    assert "Unknown policy section" in run(go)
