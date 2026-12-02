"""In-process exercise of server tools (no JSON-RPC transport)."""

import json

import pytest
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


GARDEN = (
    "---\ntags: [garden]\n---\n# Garden\nRaised beds by the fence.\n\n## Soil\n"
    + "Loam with compost keeps roots healthy. " * 8
    + "\n\n## Watering\nWater the basil at dawn.\n\n# Log\n## Soil\nAdded mulch.\n"
)


async def _call(client, tool, **params):
    result = await client.call_tool(tool, params)
    payload = json.loads(result.content[0].text)
    assert len(result.content) == 1 and payload == result.structured_content
    return result.is_error, payload


async def test_section_search_budget_citations_and_continuation(tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    (root / "Garden.md").write_text(GARDEN)
    (root / "Kitchen.md").write_text("# Basil pesto\nBlend basil with oil.")
    server, db, _, _ = build_server(load_config(vault_root=root, db_path=tmp_path / "db"))
    try:
        async with Client(server) as client:
            error, found = await _call(client, "search_sections", query="basil", max_chars=30)
            assert not error and found["engine"] == "fts5" and found["passage_chars"] == 30
            assert found["next_offset"] is None
            first = found["hits"][0]
            assert first["citation"] == f"{first['path']}#L{first['line_start']}-L{first['line_end']}"
            assert {h["path"] for h in found["hits"]} == {"Garden.md", "Kitchen.md"}
            assert sum(len(h["text"]) for h in found["hits"]) == 30
            partial = next(h for h in found["hits"] if not h["text_complete"])
            assert partial["snippet"] and "<mark>" in partial["snippet"]
            error, rest = await _call(
                client, "read_section", note=partial["path"], line=partial["line_start"],
                expected_version=partial["version"], offset=len(partial["text"]),
            )
            error, whole = await _call(
                client, "read_section", note=partial["path"], line=partial["line_end"]
            )
            assert not error and partial["text"] + rest["text"] == whole["text"]
            assert rest["next_offset"] is None and whole["section_chars"] == len(whole["text"])

            error, page = await _call(client, "search_sections", query="soil", limit=1)
            assert not error and page["next_offset"] == 1 and page["hits"][0]["text_complete"]
            assert page["hits"][0]["snippet"] is None

            error, soil = await _call(client, "read_section", note="Garden", heading="garden#soil")
            assert not error and soil["heading_path"] == ["Garden", "Soil"]
            assert soil["line_start"] == 7 and soil["text"].startswith("## Soil\nLoam")
            error, ambiguous = await _call(client, "read_section", note="Garden", heading="Soil")
            assert error and ambiguous["error"] == "ambiguous_heading"
            assert [c["line_start"] for c in ambiguous["candidates"]] == [7, 14]
            error, missing = await _call(client, "read_section", note="Garden", heading="Roses")
            assert error and missing["error"] == "not_found" and len(missing["sections"]) == 5
            for args in ({}, {"line": 7, "heading": "Soil"}):
                error, bad = await _call(client, "read_section", note="Garden", **args)
                assert error and bad["error"] == "invalid_arguments"

            error, log = await _call(client, "read_section", note="Garden", heading="Log#Soil")
            (root / "Garden.md").write_text(GARDEN.replace("Added mulch.", "Added straw."))
            error, stale = await _call(
                client, "read_section", note="Garden", line=15, expected_version=log["version"]
            )
            assert error and stale["error"] == "stale_citation" and stale["line_start"] == 14
    finally:
        db.close()


async def test_section_reads_keep_the_read_boundary(tmp_path):
    root, other = tmp_path / "notes", tmp_path / "other"
    (root / "templates").mkdir(parents=True)
    other.mkdir()
    (root / "obsidian-graph-mcp.toml").write_text("[index]\nmax_file_bytes = 200\n")
    (root / "Plot.md").write_text("# Plot\nShort.")
    (root / "Moved.md").write_text("# Moved\nShort.")
    (root / "templates/Daily.md").write_text("# Daily\nTemplate.")
    (other / "Secret.md").write_text("# Secret\nOther vault.")
    server, db, _, _ = build_server(load_config(vault_root=root, db_path=tmp_path / "db"))
    try:
        async with Client(server) as client:
            (root / "Plot.md").write_text("# Plot\n" + "x" * 300)
            error, big = await _call(client, "read_section", note="Plot", line=1)
            assert error and big == {"error": "too_large", "error_type": "too_large",
                                     "max_file_bytes": 200}
            error, hidden = await _call(client, "read_section", note="templates/Daily", line=1)
            assert error and hidden["error"] == "not_found"
            error, outside = await _call(client, "read_section", note=str(other / "Secret.md"),
                                         line=1)
            assert error and outside["error"] == "not_found"
            error, denied = await _call(client, "read_note", path=str(other / "Secret.md"))
            assert error and denied["error"] == "forbidden"
            error, found = await _call(client, "search_sections", query="secret")
            assert not error and found["hits"] == []
            (root / "Moved.md").unlink()
            try:
                (root / "Moved.md").symlink_to(other / "Secret.md")
            except OSError:
                return
            error, escaped = await _call(client, "read_section", note="Moved", line=1)
            assert error and escaped["error"] == "forbidden"
    finally:
        db.close()


async def test_tool_allow_list(tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    cfg = load_config(vault_root=root, db_path=tmp_path / "db")
    cfg.server.tools = ["search_sections", "read_section"]
    server, db, _, _ = build_server(cfg)
    try:
        async with Client(server) as client:
            assert {t.name for t in (await client.list_tools()).tools} == set(cfg.server.tools)
    finally:
        db.close()
    cfg.server.tools = ["search_sections", "delete_everything"]
    with pytest.raises(ValueError, match="delete_everything"):
        build_server(cfg)
    (root / "obsidian-graph-mcp.toml").write_text("[server]\ntools = []\n")
    with pytest.raises(ValueError, match="non-empty"):
        load_config(vault_root=root)
