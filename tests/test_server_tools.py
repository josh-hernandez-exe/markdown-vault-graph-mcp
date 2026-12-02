"""In-process exercise of server tools (no JSON-RPC transport)."""

import json

from mcp import Client

from markdown_vault_graph_mcp.config import Config, IndexSection, VaultSection, load_config
from markdown_vault_graph_mcp.server import build_server


def _build(sample_vault, tmp_path):
    cfg = Config(
        vault=VaultSection(root=sample_vault),
        index=IndexSection(db_path=tmp_path / "ix.sqlite3"),
    )
    return build_server(cfg)


def test_build_and_basic_tools(sample_vault, tmp_path):
    mcp, db, indexer, watcher = _build(sample_vault, tmp_path)
    try:
        stats = db.stats()
        assert stats["notes"] >= 4
        # backlinks of Welcome should include Second Note + Third Note + daily
        rows = db.execute("SELECT src_path FROM links WHERE target_resolved_path = 'Welcome.md'")
        srcs = {r["src_path"] for r in rows}
        assert "Second Note.md" in srcs
        assert "third-note.md" in srcs
    finally:
        db.close()


def test_obsidian_profile_detected(sample_vault, tmp_path):
    from markdown_vault_graph_mcp.obsidian.profile import load_profile

    p = load_profile(sample_vault, ".obsidian")
    assert p.attachment_folder == "images"
    assert p.templates_folder == "templates"
    assert p.daily_notes_folder == "daily"


async def test_plain_markdown_retrieval(tmp_path):
    root = tmp_path / "notes"
    journal = root / "journal"
    journal.mkdir(parents=True)
    (root / "obsidian-graph-mcp.toml").write_text(
        '[dates]\nfilename_format="%Y-%m(%b)-%d(%a)"\npath_glob="journal/*"\nfrontmatter_key="planted"\n'
    )
    name = "2026-03(Mar)-01(Sun).md"
    content = (
        "---\naliases: [Basil]\nplanted: 2026-03-02\ncount: 3\n---\nSeed-starting 🌿 #Garden/herbs"
    )
    (journal / name).write_bytes(content.encode())
    (root / "Mint.md").write_text("Seed-starting #Garden/herbs")
    (root / "Map.md").write_text("[[Basil]] [[Mint]]")
    server, db, _, _ = build_server(load_config(vault_root=root, db_path=tmp_path / "db"))
    try:
        async with Client(server) as client:

            async def call(tool, **params):
                result = await client.call_tool(tool, params)
                assert not result.is_error, result.content
                return result.structured_content

            daily = (await call("daily_notes_in_range", start="2026-03-01", end="2026-03-01"))[
                "result"
            ]
            assert [r["path"] for r in daily] == [f"journal/{name}"]
            assert (
                await call(
                    "notes_in_date_range",
                    start="2026-03-02",
                    end="2026-03-02",
                    source="frontmatter",
                )
            )["result"][0]["path"] == daily[0]["path"]
            hits = (
                await call(
                    "search_notes",
                    query="Seed-starting",
                    tag="garden/herbs",
                    path_prefix="journal/",
                )
            )["result"]
            assert [hit["path"] for hit in hits] == [daily[0]["path"]]
            assert hits[0]["snippet"] and isinstance(hits[0]["score"], float)
            assert (await call("find_by_tag", tag="#garden", limit=1, offset=1))["result"][0][
                "path"
            ] == daily[0]["path"]
            assert (await call("find_by_frontmatter", key="count", value=2, op="gt"))["result"][0][
                "value"
            ] == 3
            assert (await call("list_properties", key="planted"))["result"] == [
                {"notes": 1, "value": "2026-03-02"}
            ]
            assert (await call("neighbors", note="Map", max_nodes=2))["truncated"]
            page = await call(
                "read_note", path="Basil", max_bytes=len(content.split("🌿")[0].encode()) + 1
            )
            tail = await call("read_note", path="Basil", offset=page["next_offset"])
            assert (
                page["truncated"]
                and not tail["truncated"]
                and page["content"] + tail["content"] == content
            )
            denied = await client.call_tool("read_note", {"path": "obsidian-graph-mcp.toml"})
            assert (
                denied.is_error and json.loads(denied.content[0].text)["error_type"] == "not_found"
            )
    finally:
        db.close()
