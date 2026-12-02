import json

import pytest

from markdown_vault_graph_mcp.config import load_config
from markdown_vault_graph_mcp.db import VaultDB
from markdown_vault_graph_mcp.indexer import Indexer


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
    rows = indexer.db.execute("SELECT path FROM notes WHERE path LIKE 'templates/%'")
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


def test_reconcile_resolution_across_edits(tmp_path):
    root = tmp_path / "garden"
    root.mkdir()
    cfg = load_config(vault_root=root)
    with VaultDB(tmp_path / "index.sqlite3") as db:
        idx = Indexer(cfg, db)
        (root / "Map.md").write_text("[[Mint]]\n[bed](beds/Plan.md)", encoding="utf-8")
        for folder in ("beds", "pots"):
            (root / folder).mkdir()
        mint = root / "beds/Mint.md"
        mint.write_text("# Mint")
        idx.full_rebuild()

        def edge(target):
            return db.execute(
                "SELECT status,target_resolved_path,candidates_json FROM links WHERE target=?",
                (target,),
            )[0]

        assert tuple(edge("Mint"))[:2] == ("resolved", "beds/Mint.md")
        assert edge("beds/Plan.md")["status"] == "unresolved"
        assert idx.full_rebuild().upserted == 0
        other = root / "pots/Mint.md"
        other.write_text("# Mint")
        idx.incremental_update(other)
        assert tuple(edge("Mint"))[:2] == ("ambiguous", None)
        assert json.loads(edge("Mint")["candidates_json"]) == ["beds/Mint.md", "pots/Mint.md"]
        mint.unlink()
        idx.full_rebuild()
        assert edge("Mint")["target_resolved_path"] == "pots/Mint.md"
        other.unlink()
        idx.incremental_update(other)
        assert edge("Mint")["status"] == "unresolved"


def test_separate_vaults_and_effective_config(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "markdown_vault_graph_mcp.config.platformdirs.user_cache_dir", lambda _: str(tmp_path / "cache")
    )
    roots = [tmp_path / name for name in ("herbs", "trees")]
    for root in roots:
        root.mkdir()
        (root / "Intro.md").write_text(f"[[Seed]]\n{root.name}")
    a, b = (load_config(vault_root=r) for r in roots)
    assert a.resolved_db_path != b.resolved_db_path
    with VaultDB(a.resolved_db_path) as first, VaultDB(b.resolved_db_path) as second:
        Indexer(a, first).full_rebuild()
        Indexer(b, second).full_rebuild()
        assert first.search("trees") == [] and second.search("herbs") == []
        assert first.search("herbs") and second.search("trees")
        (roots[0] / "obsidian-graph-mcp.toml").write_text("[features]\nparse_wikilinks=false")
        changed = Indexer(load_config(vault_root=roots[0]), first)
        assert changed.full_rebuild().upserted == 1
        assert first.stats()["links"] == 0
    monkeypatch.setattr("markdown_vault_graph_mcp.config.platformdirs.user_cache_dir", lambda _: str(roots[0] / "cache"))
    with pytest.raises(ValueError, match="inside this vault"):
        _ = a.resolved_db_path
    with pytest.raises(ValueError, match="inside this vault"):
        _ = load_config(vault_root=roots[0], db_path=roots[0] / "manual.sqlite3").resolved_db_path


def test_scan_ignores_hidden_excluded_and_symlinked_notes(tmp_path):
    root = tmp_path / "notes"
    (root / ".github").mkdir(parents=True)
    (root / ".github/Skipped.md").write_text("# Hidden")
    (root / "Visible.md").write_text("# Plant")
    outside = tmp_path / "Outside.md"
    outside.write_text("outside")
    try:
        (root / "Shortcut.md").symlink_to(outside)
    except OSError:
        pytest.skip("symlink creation unavailable")
    with VaultDB(tmp_path / "index.sqlite3") as db:
        idx = Indexer(load_config(vault_root=root), db)
        idx.full_rebuild()
        idx.incremental_update(root / "Shortcut.md")
        assert list(db.all_paths_and_mtimes()) == ["Visible.md"]


def test_explicit_and_detected_profiles(tmp_path):
    (tmp_path / "mkdocs.yml").touch()
    (tmp_path / "guide").mkdir()
    (tmp_path / "guide/index.md").write_text("# Guide")
    (tmp_path / "Start.md").write_text("[guide](guide/) [[Wiki]]")
    (tmp_path / "202401011200 Herb.md").write_text("# An herb")
    cfg = load_config(vault_root=tmp_path)
    assert cfg.profile == "docs"
    with VaultDB(tmp_path / "index.sqlite3") as db:
        Indexer(cfg, db).full_rebuild()
        assert [r["target_resolved_path"] for r in db.execute("SELECT * FROM links")] == [
            "guide/index.md"
        ]
        (tmp_path / "obsidian-graph-mcp.toml").write_text('profile = "zettelkasten"')
        Indexer(load_config(vault_root=tmp_path), db).full_rebuild()
        assert db.resolve_ref("202401011200")[0] == "202401011200 Herb.md"


def test_extensionless_path_reports_both_extensions(tmp_path):
    root = tmp_path / "notes"
    (root / "beds").mkdir(parents=True)
    for extension in ("md", "markdown"):
        (root / f"beds/Herbs.{extension}").write_text("# Herbs")
    (root / "Map.md").write_text("[herbs](beds/Herbs)\n[[beds/Herbs]]")
    with VaultDB(tmp_path / "index.sqlite3") as db:
        indexer = Indexer(load_config(vault_root=root), db)
        indexer.full_rebuild()
        candidates = ["beds/Herbs.markdown", "beds/Herbs.md"]
        assert db.resolve_ref("beds/Herbs") == (None, candidates)
        assert db.resolve_ref(candidates[1]) == (candidates[1], candidates[1:])
        rows = db.execute("SELECT status, candidates_json FROM links")
        assert [(r["status"], json.loads(r["candidates_json"])) for r in rows] == [
            ("ambiguous", candidates), ("ambiguous", candidates)
        ]
        (root / candidates[0]).unlink()
        indexer.full_rebuild()
        assert {r[0] for r in db.execute("SELECT target_resolved_path FROM links")} == {candidates[1]}


def test_disabling_extractors_removes_cached_results(sample_vault, tmp_path):
    config = sample_vault / "obsidian-graph-mcp.toml"
    config.write_text("[features]\ncache_image_meta=true")
    with VaultDB(tmp_path / "index.sqlite3") as db:
        Indexer(load_config(vault_root=sample_vault), db).full_rebuild()
        fields = ("mermaid_blocks", "latex_blocks", "image_refs")
        assert all(db.stats()[field] > 0 for field in fields)
        config.write_text("[features]\nparse_mermaid=false\nparse_latex=false\ncache_image_meta=false")
        Indexer(load_config(vault_root=sample_vault), db).full_rebuild()
        assert all(db.stats()[field] == 0 for field in fields)


def test_sections_indexed_from_crlf_bom_notes_and_searchable_from_cli(tmp_path, capsys):
    from markdown_vault_graph_mcp.cli import main

    root = tmp_path / "notes"
    root.mkdir()
    (root / "Beds.md").write_bytes(
        "\ufeff---\r\ntags: [garden]\r\n---\r\n# Beds\r\nIntro\r\n\r\n## Water\r\nAt dawn.\r\n".encode()
    )
    args = ["--vault", str(root), "--db", str(tmp_path / "ix.sqlite3")]
    assert main([*args, "reindex"]) == 0
    capsys.readouterr()
    assert main([*args, "search", "--sections", "dawn", "--tag", "garden"]) == 0
    (hit,) = json.loads(capsys.readouterr().out)
    assert (hit["heading_path"], hit["line_start"], hit["line_end"], hit["text"]) == (
        ["Beds", "Water"], 7, 8, "## Water\nAt dawn."
    )


def test_serving_options_keep_a_warm_index(tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    (root / "Beds.md").write_text("# Beds")
    with VaultDB(tmp_path / "ix.sqlite3") as db:
        cfg = load_config(vault_root=root)
        assert Indexer(cfg, db).full_rebuild().upserted == 1
        cfg.server.tools, cfg.ledger = ["search_sections"], True
        assert Indexer(cfg, db).full_rebuild().skipped == 1
