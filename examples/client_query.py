"""Minimal MCP client that lists tools and tries stats and search.

Usage::

    python examples/client_query.py /path/to/vault
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters


async def run(vault: Path) -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "markdown_vault_graph_mcp", "--vault", str(vault), "serve"],
    )
    async with Client(params) as session:
        tools = await session.list_tools()
        print("Tools:", sorted(t.name for t in tools.tools))

        stats = await session.call_tool("vault_stats", {})
        print("\nvault_stats:")
        print(stats.structured_content or stats.content)

        search = await session.call_tool("search_notes", {"query": "welcome", "limit": 3})
        print("\nsearch_notes('welcome'):")
        print(search.structured_content or search.content)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    asyncio.run(run(Path(sys.argv[1]).resolve()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
