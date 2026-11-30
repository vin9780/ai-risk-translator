"""Tiny MCP client for a manual check: starts the server over stdio, lists what it offers, calls a tool.
Run:  python -m app.mcp_client"""
import asyncio
import json
import os
import sys

from mcp.client.client import Client, StdioServerParameters


async def main() -> None:
    # The SDK passes only a minimal environment to the server process by default; pass ours so it finds the DB.
    server = StdioServerParameters(command=sys.executable, args=["-m", "app.mcp_server"], env=dict(os.environ))
    async with Client(server) as client:
        tools = await client.list_tools()
        print(f"{len(tools.tools)} tools:", ", ".join(t.name for t in tools.tools))
        resources = await client.list_resources()
        print("resources:", ", ".join(str(r.uri) for r in resources.resources))
        prompts = await client.list_prompts()
        print("prompts:", ", ".join(p.name for p in prompts.prompts))

        result = await client.call_tool("get_job_risk", {"job_id": "test_tor"})
        data = result.structured_content or json.loads(result.content[0].text)
        print(f"\nget_job_risk(test_tor) -> {data.get('name')}")
        for b in data["books"]:
            print(f"  {b['book']:<11} DV01 {b['dv01_total']:>11,.2f}  limit {b['dv01_limit']:>6,}  breach={b['breach']}")


if __name__ == "__main__":
    asyncio.run(main())
