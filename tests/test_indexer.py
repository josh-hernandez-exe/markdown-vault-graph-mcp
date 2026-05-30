from obsidian_graph_mcp.indexer import Indexer


def test_full_rebuild_counts(indexer: Indexer):
    result = indexer.full_rebuild()
    assert result.upserted >= 4
    stats = indexer.db.stats()
    assert stats["notes"] >= 4
    assert stats["mermaid_blocks"] >= 1
    assert stats["latex_blocks"] >= 1
    assert stats["tags"] >= 1


def test_links_resolved(indexer: Indexer):
    indexer.full_rebuild()
    rows = indexer.db.execute(
        "SELECT target, target_resolved_path FROM links WHERE src_path='Welcome.md'"
    )
    by_target = {r["target"]: r["target_resolved_path"] for r in rows}
    assert by_target.get("Second Note") == "Second Note.md"
    # The "Missing Note" wikilink in Second Note is dead.
    dead = indexer.db.execute(
        "SELECT 1 FROM links WHERE target_resolved_path IS NULL "
        "AND target='Missing Note' AND link_kind='wiki'"
    )
    assert len(dead) == 1


def test_templates_excluded(indexer: Indexer):
    indexer.full_rebuild()
    rows = indexer.db.execute(
        "SELECT path FROM notes WHERE path LIKE 'templates/%'"
    )
    assert rows == []


def test_incremental_update(indexer: Indexer, sample_vault):
    indexer.full_rebuild()
    new = sample_vault / "Brand New.md"
    new.write_text("# Brand New\n\nLink to [[Welcome]].\n", encoding="utf-8")
    indexer.incremental_update(new)
    assert indexer.db.get_note("Brand New.md") is not None
    rows = indexer.db.execute(
        "SELECT target_resolved_path FROM links WHERE src_path='Brand New.md'"
    )
    assert rows[0]["target_resolved_path"] == "Welcome.md"
    new.unlink()
    indexer.incremental_update(new)
    assert indexer.db.get_note("Brand New.md") is None
