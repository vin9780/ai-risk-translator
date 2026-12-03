"""MCP server: the same read-only risk tools the Ask box uses, offered to any MCP client
(other teams' AI agents and apps) through one standard protocol instead of custom integrations.

Run locally over stdio (how desktop MCP clients launch it):   python -m app.mcp_server
Run over HTTP (how remote agents would connect):              python -m app.mcp_server --http
"""
import json
import logging
import os
import sys
import time
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceNotFoundError
from mcp.server.mcpserver.exceptions import ToolError as MCPToolError
from mcp.types import ToolAnnotations

from app.db import SessionLocal
from app.rag.documents import load_chunks
from app.seed import init_db
from app.tools import ToolError, run_tool

log = logging.getLogger("mcp")
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

mcp = MCPServer(
    name="risk-desk",
    title="Trading desk risk (synthetic data)",
    instructions="Read-only access to a trading desk's DV01 risk, limits, PnL, snapshots and risk policies. "
                 "All figures are calculated by the risk engine; report them as given. Data is synthetic.",
    version="0.8.0",
)


def _call(name: str, **args: Any) -> dict:
    """Every MCP tool goes through the same code as the Ask box, and every call is logged."""
    start = time.perf_counter()
    try:
        with SessionLocal() as db:
            return run_tool(db, name, {k: v for k, v in args.items() if v is not None})
    except ToolError as e:
        log.warning("mcp tool=%s args=%s error=%s", name, args, e)
        # An expected error: the client gets the message so it can correct itself. Any OTHER exception is
        # treated by the SDK as a crash and only a generic message leaves the server (no internals leaked).
        raise MCPToolError(str(e)) from e
    finally:
        log.info("mcp tool=%s args=%s ms=%.0f", name, json.dumps(args), (time.perf_counter() - start) * 1000)


# ---------- tools (read-only) ----------
@mcp.tool(annotations=READ_ONLY)
def list_jobs() -> dict:
    """List regional trading jobs (desks) with their books and number of books over their DV01 limit."""
    return _call("list_jobs")


@mcp.tool(annotations=READ_ONLY)
def get_job_risk(job_id: str) -> dict:
    """DV01 by USD/CAD/total, limit, breach status, over-by or headroom, and PnL for every book in a job
    (job_id e.g. test_tor, test_nyc, test_ldn)."""
    return _call("get_job_risk", job_id=job_id)


@mcp.tool(annotations=READ_ONLY)
def get_book_detail(book: str) -> dict:
    """Full risk summary for one book (e.g. TOR_FX): DV01, limit, breach, largest trade, PnL by driver."""
    return _call("get_book_detail", book=book)


@mcp.tool(annotations=READ_ONLY)
def get_pnl_breakdown(job_id: str, driver: Literal["new", "carry", "market", "reset", "total"]) -> dict:
    """Today's PnL for one driver in a job, by currency, with the top 5 contributing trades."""
    return _call("get_pnl_breakdown", job_id=job_id, driver=driver)


@mcp.tool(annotations=READ_ONLY)
def get_product_summary(job_id: str, product: str) -> dict:
    """DV01 and today's value change (start to end of day) for one product type in a job, split by driver."""
    return _call("get_product_summary", job_id=job_id, product=product)


@mcp.tool(annotations=READ_ONLY)
def get_trader_activity(trader: str, job_id: str | None = None) -> dict:
    """One trader's trades, books, DV01 and today's PnL by driver (name matched loosely)."""
    return _call("get_trader_activity", trader=trader, job_id=job_id)


@mcp.tool(annotations=READ_ONLY)
def get_attention_items(job_id: str | None = None) -> dict:
    """What needs attention: breaches, warnings, new breaches since the close, big moves, biggest losers."""
    return _call("get_attention_items", job_id=job_id)


@mcp.tool(annotations=READ_ONLY)
def get_desk_comparison() -> dict:
    """All desks side by side with DV01, PnL by driver, breaches, and rankings computed by code."""
    return _call("get_desk_comparison")


@mcp.tool(annotations=READ_ONLY)
def get_region_summary(region: str | None = None) -> dict:
    """One region (desk) rolled up over all its jobs: DV01, PnL by driver, breaches, each job's share."""
    return _call("get_region_summary", region=region)


@mcp.tool(annotations=READ_ONLY)
def get_top_trades(ranking: Literal["losers", "winners", "largest_risk"], job_id: str | None = None, n: int = 5) -> dict:
    """Trades ranked by today's PnL (losers/winners) or by absolute DV01 (largest_risk)."""
    return _call("get_top_trades", ranking=ranking, job_id=job_id, n=n)


@mcp.tool(annotations=READ_ONLY)
def get_counterparty_exposure(counterparty: str | None = None, job_id: str | None = None,
                              source_system: str | None = None) -> dict:
    """Exposure by counterparty (summary, or one counterparty's trades), optionally by source system."""
    return _call("get_counterparty_exposure", counterparty=counterparty, job_id=job_id, source_system=source_system)


@mcp.tool(annotations=READ_ONLY)
def get_trade(trade_id: str) -> dict:
    """All details of one trade by ID (e.g. T013)."""
    return _call("get_trade", trade_id=trade_id)


@mcp.tool(annotations=READ_ONLY)
def search_policies(query: str) -> dict:
    """Hybrid search over the desk's risk policies; returns sections with IDs to cite, e.g. ESC-2.1."""
    return _call("search_policies", query=query)


@mcp.tool(annotations=READ_ONLY)
def list_snapshots() -> dict:
    """Saved risk snapshots (e.g. 'Previous close'), newest first."""
    return _call("list_snapshots")


@mcp.tool(annotations=READ_ONLY)
def compare_risk(job_id: str, from_snapshot_id: int, to_snapshot_id: int | None = None) -> dict:
    """How each book's DV01 changed since a snapshot (or between two), split into new trades,
    matured trades and moves on existing trades, with limit status and the biggest trade movers."""
    return _call("compare_risk", job_id=job_id, from_snapshot_id=from_snapshot_id, to_snapshot_id=to_snapshot_id)


@mcp.tool(annotations=READ_ONLY)
def what_if_rate_move(job_id: str, bp: float) -> dict:
    """Estimated gain or loss per book if rates move by bp basis points (linear: DV01 x bp, ignores convexity)."""
    return _call("what_if_rate_move", job_id=job_id, bp=bp)


# ---------- resources: the policy documents, readable directly ----------
@mcp.resource("policy://index", mime_type="application/json", description="All policy sections with their IDs")
def policy_index() -> str:
    return json.dumps([{"section_id": c.metadata["section_id"], "document": c.metadata["document"],
                        "heading": c.metadata["heading"]} for c in load_chunks()])


@mcp.resource("policy://sections/{section_id}", mime_type="text/plain", description="One policy section's text")
def policy_section(section_id: str) -> str:
    for c in load_chunks():
        if c.metadata["section_id"] == section_id:
            return c.page_content
    raise ResourceNotFoundError(f"Unknown policy section '{section_id}'. Read policy://index for valid IDs.")


# ---------- prompts: reusable instructions a client can offer its users ----------
@mcp.prompt(description="Morning briefing: what changed in a job since the previous close, and what to do about it")
def overnight_briefing(job_id: str) -> str:
    return (f"Give a short risk briefing for job {job_id}. Call list_snapshots, then compare_risk from the "
            "'Previous close' snapshot to live. Explain each book's change by its parts using only the tool "
            "figures, describe limit status only from limit_status, and for any NEW breach search the policies "
            "and cite the escalation steps by section ID.")


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,     # stdout is reserved for the MCP protocol
                        format="%(asctime)s %(levelname)s %(message)s")
    init_db()
    if "--http" in sys.argv:
        # Default: this machine only. In a container MCP_HOST=0.0.0.0, published to localhost only by compose;
        # exposed beyond that it needs a token check (Cognito client credentials, Step 10 second half).
        mcp.run("streamable-http", host=os.getenv("MCP_HOST", "127.0.0.1"), port=int(os.getenv("MCP_PORT", "8765")))
    else:
        mcp.run("stdio")


if __name__ == "__main__":
    main()
