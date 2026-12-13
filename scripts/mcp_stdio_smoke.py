"""Smoke-test the real stdio MCP transport by spawning `python -m mecheda.mcp.server` as a subprocess."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

REPO_ROOT = Path(__file__).resolve().parents[1]


async def main() -> int:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mecheda.mcp.server"],
        cwd=str(REPO_ROOT),
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = sorted(t.name for t in tools.tools)
            print("stdio tools:", names)
            assert len(names) == 8, names
            assert "mecheda_explore_pareto" in names
    print("STDIO_MCP_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
