import sqlite3

import pytest

from markdown_vault_graph_mcp import db as database
from markdown_vault_graph_mcp.db import SCHEMA_VERSION, VaultDB


def test_schema_and_round_trip(tmp_path):
    db = VaultDB(tmp_path / "i.sqlite3")
    assert db.get_meta("schema_version") == str(SCHEMA_VERSION)
    db.upsert_note(
        path="a.md", title="A", stem="a", frontmatter={"k": 1},
        mtime=1.0, size=10, body="hello world",
    )
    assert db.get_note("a.md")["title"] == "A"
    # FTS
    assert db.fts5, "Required CI interpreters must include SQLite FTS5"
    rows = db.execute(
        "SELECT n.path FROM notes_fts JOIN notes n ON n.id = notes_fts.rowid"
        " WHERE notes_fts MATCH ?",
        ("hello",),
    )
    assert rows[0]["path"] == "a.md"
    db.upsert_note(path="a.md", title="A", stem="a", frontmatter={}, mtime=2.0, size=7,
                   body="goodbye")
    assert db.search("hello") == [] and [h["path"] for h in db.search("goodbye")] == ["a.md"]
    assert db.execute("SELECT rowid FROM notes_fts")[0][0] == db.get_note("a.md")["id"]
    # tags
    db.replace_tags("a.md", ["x", "y"])
    assert {r["tag"] for r in db.execute("SELECT tag FROM tags WHERE path='a.md'")} == {"x", "y"}
    # delete cascades
    db.delete_path("a.md")
    assert db.get_note("a.md") is None
    assert db.execute("SELECT * FROM tags WHERE path='a.md'") == []
    assert db.execute("SELECT rowid FROM notes_fts") == []
    db.close()


def test_substring_backend_without_fts5(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "has_fts5", lambda _: False)
    with VaultDB(tmp_path / "cache.sqlite3") as db:
        db.upsert_note(path="Herbs.md", title="Basil", stem="Herbs", body="Dried oregano",
                       mtime=0, size=1, frontmatter={})
        assert db.stats()["search_engine"] == "substring"
        assert db.search("BAS oregano") == [{"path": "Herbs.md", "title": "Basil", "score": None,
                                             "snippet": "Dried oregano", "engine": "substring"}]
        assert db.search("Mint") == []
        with pytest.raises(ValueError, match="FTS5 is unavailable"):
            db.search("oregano OR basil", mode="fts")
        db.delete_path("Herbs.md")
        assert db.search("oregano") == []


def test_resolve_ref_title_and_stem(tmp_path):
    db = VaultDB(tmp_path / "i.sqlite3")
    db.upsert_note(path="folder/Welcome.md", title="Welcome", stem="Welcome",
                   frontmatter={}, mtime=0, size=0, body="")
    db.upsert_note(path="other/x.md", title="Different", stem="x",
                   frontmatter={}, mtime=0, size=0, body="")
    # exact
    p, _ = db.resolve_ref("folder/Welcome.md")
    assert p == "folder/Welcome.md"
    # title
    p, _ = db.resolve_ref("welcome")
    assert p == "folder/Welcome.md"
    # stem
    p, _ = db.resolve_ref("X")
    assert p == "other/x.md"
    db.close()


def _store(db, path, title, body):
    from markdown_vault_graph_mcp.parsers.note import parse_note
    from markdown_vault_graph_mcp.parsers.sections import split_sections

    parsed = parse_note(body, stem=path[:-3])
    db.upsert_note(path=path, title=title, stem=path[:-3], frontmatter={}, mtime=0, size=1,
                   body=parsed.body)
    db.replace_sections(path, title, split_sections(parsed))


@pytest.mark.parametrize("fts", [True, False])
def test_sections_search_context_and_cleanup(monkeypatch, tmp_path, fts):
    if not fts:
        monkeypatch.setattr(database, "has_fts5", lambda _: False)
    with VaultDB(tmp_path / "ix.sqlite3") as db:
        _store(db, "Herbs.md", "Herbs", "# Basil\n## Watering\nKeep the soil damp.\n# Mint\nSpreads.")
        _store(db, "Trees.md", "Trees", "# Oak\nSlow growing.")
        hits = db.search_sections("basil damp")
        assert [(h["path"], h["heading_path"], h["line_start"], h["line_end"]) for h in hits] == [
            ("Herbs.md", ["Basil", "Watering"], 2, 3)
        ]
        assert hits[0]["text"] == "## Watering\nKeep the soil damp."
        assert hits[0]["engine"] == ("fts5" if fts else "substring")
        assert db.search_sections("herbs spreads")[0]["heading"] == "Mint"
        assert [h["path"] for h in db.search_sections("slow", path_prefix="Herbs")] == []
        _store(db, "Herbs.md", "Herbs", "# Basil\nRenamed section.")
        assert db.search_sections("damp") == []
        assert db.stats()["sections"] == 2
        db.delete_path("Herbs.md")
        assert db.search_sections("renamed") == []
        table = "sections_fts" if fts else "section_text"
        text_ids = [r[0] for r in db.execute(f"SELECT rowid FROM {table} ORDER BY rowid")]
        section_ids = [r[0] for r in db.execute("SELECT id FROM sections ORDER BY id")]
        assert text_ids == section_ids and len(section_ids) == 1
        if not fts:
            with pytest.raises(ValueError, match="FTS5 is unavailable"):
                db.search_sections("oak", mode="fts")


def test_older_schema_is_rebuilt_with_sections(tmp_path):
    path = tmp_path / "ix.sqlite3"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO meta VALUES ('schema_version', '3');
        CREATE TABLE notes(path TEXT PRIMARY KEY, title TEXT, title_lower TEXT,
            stem_lower TEXT, frontmatter_json TEXT, mtime REAL, size INTEGER,
            parse_error TEXT);
        INSERT INTO notes(path, title) VALUES ('a.md', 'A');
        CREATE VIRTUAL TABLE notes_fts USING fts5(path UNINDEXED, title, body);
        INSERT INTO notes_fts VALUES ('a.md', 'A', 'old text');
        """
    )
    conn.close()
    with VaultDB(path) as db:
        assert db.get_meta("schema_version") == str(SCHEMA_VERSION)
        assert db.stats()["notes"] == 0 and db.stats()["sections"] == 0
        _store(db, "a.md", "A", "# Soil\nNew text.")
        assert [h["path"] for h in db.search("new")] == ["a.md"]
        assert [h["heading"] for h in db.search_sections("new")] == ["Soil"]
