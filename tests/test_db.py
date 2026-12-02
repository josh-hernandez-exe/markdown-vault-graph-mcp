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
        "SELECT path FROM notes_fts WHERE notes_fts MATCH ?", ("hello",)
    )
    assert rows[0]["path"] == "a.md"
    # tags
    db.replace_tags("a.md", ["x", "y"])
    assert {r["tag"] for r in db.execute("SELECT tag FROM tags WHERE path='a.md'")} == {"x", "y"}
    # delete cascades
    db.delete_path("a.md")
    assert db.get_note("a.md") is None
    assert db.execute("SELECT * FROM tags WHERE path='a.md'") == []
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
