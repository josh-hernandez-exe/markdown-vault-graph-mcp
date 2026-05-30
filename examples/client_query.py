"""Minimal MCP client that calls every tool the server exposes.

Usage::

    python examples/client_query.py /path/to/vault
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run(vault: Path) -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "obsidian_graph_mcp", "--vault", str(vault), "serve"],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print("Tools:", sorted(t.name for t in tools.tools))

            stats = await session.call_tool("vault_stats", {})
            print("\nvault_stats:")
            print(stats.structuredContent or stats.content)

            search = await session.call_tool("search_notes", {"query": "welcome", "limit": 3})
            print("\nsearch_notes('welcome'):")
            print(search.structuredContent or search.content)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    asyncio.run(run(Path(sys.argv[1]).resolve()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
