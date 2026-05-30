"""End-to-end: spawn the CLI as a subprocess and call tools via JSON-RPC stdio.

Uses the official ``mcp`` python client.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

FIXTURES = Path(__file__).parent / "fixtures" / "sample_vault"


@pytest.mark.asyncio
async def test_stdio_round_trip(tmp_path):
    vault = tmp_path / "vault"
    shutil.copytree(FIXTURES, vault)
    db = tmp_path / "ix.sqlite3"

    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-m", "obsidian_graph_mcp",
            "--vault", str(vault),
            "--db", str(db),
            "serve",
        ],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = {t.name for t in tools.tools}
            assert "vault_stats" in names
            assert "search_notes" in names

            stats_result = await session.call_tool("vault_stats", {})
            assert stats_result.structuredContent or stats_result.content

            search = await session.call_tool("search_notes", {"query": "welcome"})
            # we accept either structured or text content
            assert search.content
