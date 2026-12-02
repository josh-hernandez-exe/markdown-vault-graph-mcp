"""End-to-end: spawn the CLI as a subprocess and call tools via JSON-RPC stdio.

Uses the official ``mcp`` python client.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

FIXTURES = Path(__file__).parent / "fixtures" / "sample_vault"


@pytest.mark.parametrize("module", ["markdown_vault_graph_mcp", "obsidian_graph_mcp"])
def test_schema_export_without_a_vault(tmp_path, module):
    output = subprocess.check_output([sys.executable, "-m", module, "tools"], cwd=tmp_path)
    contract = Path(__file__).parents[1] / "docs/tool-schemas.json"
    assert json.loads(output) == json.loads(contract.read_text(encoding="utf-8"))
    assert not list(tmp_path.iterdir())


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["auto", "legacy"])
async def test_stdio_round_trip(tmp_path, mode):
    vault = tmp_path / "vault"
    shutil.copytree(FIXTURES, vault)
    db = tmp_path / "ix.sqlite3"

    registration = json.loads((Path(__file__).parents[1] / ".mcp.json").read_text())["mcpServers"][
        "vault-graph"
    ]
    params = StdioServerParameters(
        command=registration["command"],
        args=registration["args"],
        cwd=vault,
        env={
            **registration["env"],
            "OBSIDIAN_GRAPH_DB_PATH": str(db),
            "PATH": os.pathsep.join([str(Path(sys.executable).parent), os.environ["PATH"]]),
        },
    )
    async with Client(params, mode=mode) as session:
        if mode == "auto":
            assert session.protocol_version == "2026-07-28"
        tools = {t.name: t for t in (await session.list_tools()).tools}
        contract = json.loads(
            (Path(__file__).parents[1] / "docs/tool-schemas.json").read_text(encoding="utf-8")
        )
        assert [
            tools[n].model_dump(by_alias=True, exclude_none=True) for n in sorted(tools)
        ] == contract
        legacy = {
            "vault_stats",
            "search_notes",
            "get_backlinks",
            "get_outlinks",
            "find_by_tag",
            "find_by_frontmatter",
            "daily_notes_in_range",
            "neighbors",
            "find_orphans",
            "find_dead_links",
            "read_note",
        }
        assert legacy <= tools.keys()
        for name, tool in tools.items():
            assert tool.annotations.read_only_hint
            assert tool.annotations.open_world_hint == name.startswith("fetch_url_")
            assert tool.output_schema
        stats = await session.call_tool("vault_stats", {})
        assert not stats.is_error and stats.structured_content["profile"] == "obsidian"
        search = await session.call_tool("search_notes", {"query": "welcome"})
        assert not search.is_error and search.structured_content["result"][0]["path"]
        assert len(search.content) == 1
        assert json.loads(search.content[0].text) == search.structured_content
        sections = await session.call_tool("search_sections", {"query": "welcome"})
        hit = sections.structured_content["hits"][0]
        assert hit["citation"] == f"{hit['path']}#L{hit['line_start']}-L{hit['line_end']}"
        dates = await session.call_tool(
            "daily_notes_in_range", {"start": "2026-05-26", "end": "2026-05-26"}
        )
        assert dates.structured_content["result"][0]["path"] == "daily/2026-05-26.md"
        bad = await session.call_tool("search_notes", {"query": '"', "mode": "fts"})
        assert bad.is_error and "invalid_query" in bad.content[0].text
