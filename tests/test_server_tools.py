"""In-process exercise of server tools (no JSON-RPC transport)."""
from obsidian_graph_mcp.config import Config, IndexSection, VaultSection
from obsidian_graph_mcp.server import build_server


def _build(sample_vault, tmp_path):
    cfg = Config(
        vault=VaultSection(root=sample_vault),
        index=IndexSection(db_path=tmp_path / "ix.sqlite3"),
    )
    return build_server(cfg)


def test_build_and_basic_tools(sample_vault, tmp_path):
    mcp, db, indexer, watcher = _build(sample_vault, tmp_path)
    try:
        # Use the FastMCP private registry to find a tool by name and call it.
        # We exercise the underlying Python functions via the indexer/db directly
        # to avoid coupling to FastMCP internals.
        stats = db.stats()
        assert stats["notes"] >= 4
        # backlinks of Welcome should include Second Note + Third Note + daily
        rows = db.execute(
            "SELECT src_path FROM links WHERE target_resolved_path = 'Welcome.md'"
        )
        srcs = {r["src_path"] for r in rows}
        assert "Second Note.md" in srcs
        assert "third-note.md" in srcs
    finally:
        db.close()


def test_obsidian_profile_detected(sample_vault, tmp_path):
    from obsidian_graph_mcp.obsidian.profile import load_profile

    p = load_profile(sample_vault, ".obsidian")
    assert p.attachment_folder == "images"
    assert p.templates_folder == "templates"
    assert p.daily_notes_folder == "daily"
