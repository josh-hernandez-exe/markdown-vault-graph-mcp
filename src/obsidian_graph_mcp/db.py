"""SQLite + FTS5 schema and DAO.

Schema version is stored in ``meta``. Bumping :data:`SCHEMA_VERSION` triggers
an automatic wipe + rebuild on next start.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 2


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notes (
    path TEXT PRIMARY KEY,
    title TEXT,
    title_lower TEXT,
    stem_lower TEXT,
    frontmatter_json TEXT,
    mtime REAL,
    size INTEGER,
    parse_error TEXT
);

CREATE INDEX IF NOT EXISTS notes_title_lower_idx ON notes(title_lower);
CREATE INDEX IF NOT EXISTS notes_stem_lower_idx  ON notes(stem_lower);

CREATE TABLE IF NOT EXISTS links (
    src_path TEXT NOT NULL REFERENCES notes(path) ON DELETE CASCADE,
    link_kind TEXT NOT NULL,       -- wiki | md_vault | md_extern | url | embed
    target_class TEXT NOT NULL,    -- vault | extern_file | url
    target TEXT NOT NULL,
    target_lower TEXT,
    heading TEXT,
    display TEXT,
    line INTEGER,
    target_resolved_path TEXT
);

CREATE INDEX IF NOT EXISTS links_src_idx     ON links(src_path);
CREATE INDEX IF NOT EXISTS links_tgt_idx     ON links(target_resolved_path);
CREATE INDEX IF NOT EXISTS links_tgt_low_idx ON links(target_lower);
CREATE INDEX IF NOT EXISTS links_class_idx   ON links(target_class);

CREATE TABLE IF NOT EXISTS tags (
    path TEXT NOT NULL REFERENCES notes(path) ON DELETE CASCADE,
    tag TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tags_tag_idx  ON tags(tag);
CREATE INDEX IF NOT EXISTS tags_path_idx ON tags(path);

CREATE TABLE IF NOT EXISTS mermaid_blocks (
    src_path TEXT NOT NULL REFERENCES notes(path) ON DELETE CASCADE,
    block_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    line_start INTEGER,
    line_end INTEGER,
    PRIMARY KEY (src_path, block_index)
);

CREATE TABLE IF NOT EXISTS latex_blocks (
    src_path TEXT NOT NULL REFERENCES notes(path) ON DELETE CASCADE,
    block_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    kind TEXT NOT NULL,  -- inline | block
    line INTEGER,
    PRIMARY KEY (src_path, block_index)
);

CREATE TABLE IF NOT EXISTS image_refs (
    src_path TEXT NOT NULL REFERENCES notes(path) ON DELETE CASCADE,
    image_path TEXT NOT NULL,
    width INTEGER,
    height INTEGER,
    size INTEGER,
    sha1 TEXT,
    mtime REAL
);
CREATE INDEX IF NOT EXISTS image_refs_src_idx ON image_refs(src_path);

CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
    path UNINDEXED,
    title,
    body,
    tokenize = 'porter unicode61'
);
"""


class VaultDB:
    """Thin DAO around a SQLite connection.

    The connection is created with ``check_same_thread=False`` and guarded by
    a re-entrant lock so the watcher thread + main thread can both use it.
    """

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode = WAL;")
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._conn.execute("PRAGMA synchronous = NORMAL;")
        self._init_schema()

    # ------------------------------------------------------------------ #
    # lifecycle                                                          #
    # ------------------------------------------------------------------ #

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> VaultDB:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    # ------------------------------------------------------------------ #
    # schema                                                             #
    # ------------------------------------------------------------------ #

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(_SCHEMA_SQL)
            cur = self._conn.execute(
                "SELECT value FROM meta WHERE key = 'schema_version'"
            )
            row = cur.fetchone()
            current = int(row["value"]) if row else None
            if current is None:
                self._conn.execute(
                    "INSERT INTO meta(key, value) VALUES ('schema_version', ?)",
                    (str(SCHEMA_VERSION),),
                )
                self._conn.commit()
            elif current != SCHEMA_VERSION:
                self._wipe_and_recreate()

    def _wipe_and_recreate(self) -> None:
        cur = self._conn.executescript(
            """
            DROP TABLE IF EXISTS notes_fts;
            DROP TABLE IF EXISTS image_refs;
            DROP TABLE IF EXISTS latex_blocks;
            DROP TABLE IF EXISTS mermaid_blocks;
            DROP TABLE IF EXISTS tags;
            DROP TABLE IF EXISTS links;
            DROP TABLE IF EXISTS notes;
            DROP TABLE IF EXISTS meta;
            """
        )
        _ = cur
        self._conn.executescript(_SCHEMA_SQL)
        self._conn.execute(
            "INSERT INTO meta(key, value) VALUES ('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        self._conn.commit()

    # ------------------------------------------------------------------ #
    # writes                                                             #
    # ------------------------------------------------------------------ #

    def upsert_note(
        self,
        *,
        path: str,
        title: str | None,
        stem: str,
        frontmatter: dict[str, Any] | None,
        mtime: float,
        size: int,
        body: str,
        parse_error: str | None = None,
    ) -> None:
        title_lower = title.lower() if title else None
        stem_lower = stem.lower()
        fm_json = json.dumps(frontmatter or {}, ensure_ascii=False, sort_keys=True)
        with self.tx() as c:
            c.execute(
                """
                INSERT INTO notes(path, title, title_lower, stem_lower,
                                  frontmatter_json, mtime, size, parse_error)
                VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    title=excluded.title,
                    title_lower=excluded.title_lower,
                    stem_lower=excluded.stem_lower,
                    frontmatter_json=excluded.frontmatter_json,
                    mtime=excluded.mtime,
                    size=excluded.size,
                    parse_error=excluded.parse_error
                """,
                (path, title, title_lower, stem_lower, fm_json, mtime, size, parse_error),
            )
            c.execute("DELETE FROM notes_fts WHERE path = ?", (path,))
            c.execute(
                "INSERT INTO notes_fts(path, title, body) VALUES(?, ?, ?)",
                (path, title or "", body),
            )

    def replace_tags(self, path: str, tags: Iterable[str]) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM tags WHERE path = ?", (path,))
            c.executemany(
                "INSERT INTO tags(path, tag) VALUES(?, ?)",
                [(path, t) for t in tags],
            )

    def replace_links(self, src_path: str, rows: Iterable[dict[str, Any]]) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM links WHERE src_path = ?", (src_path,))
            c.executemany(
                """
                INSERT INTO links(src_path, link_kind, target_class, target,
                                  target_lower, heading, display, line,
                                  target_resolved_path)
                VALUES(:src_path, :link_kind, :target_class, :target,
                       :target_lower, :heading, :display, :line,
                       :target_resolved_path)
                """,
                list(rows),
            )

    def replace_mermaid(self, src_path: str, blocks: Iterable[dict[str, Any]]) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM mermaid_blocks WHERE src_path = ?", (src_path,))
            c.executemany(
                """
                INSERT INTO mermaid_blocks(src_path, block_index, content,
                                           line_start, line_end)
                VALUES(:src_path, :block_index, :content, :line_start, :line_end)
                """,
                list(blocks),
            )

    def replace_latex(self, src_path: str, blocks: Iterable[dict[str, Any]]) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM latex_blocks WHERE src_path = ?", (src_path,))
            c.executemany(
                """
                INSERT INTO latex_blocks(src_path, block_index, content, kind, line)
                VALUES(:src_path, :block_index, :content, :kind, :line)
                """,
                list(blocks),
            )

    def replace_image_refs(self, src_path: str, rows: Iterable[dict[str, Any]]) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM image_refs WHERE src_path = ?", (src_path,))
            c.executemany(
                """
                INSERT INTO image_refs(src_path, image_path, width, height,
                                        size, sha1, mtime)
                VALUES(:src_path, :image_path, :width, :height, :size, :sha1, :mtime)
                """,
                list(rows),
            )

    def delete_path(self, path: str) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM notes WHERE path = ?", (path,))
            c.execute("DELETE FROM notes_fts WHERE path = ?", (path,))

    def set_meta(self, key: str, value: str) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    # ------------------------------------------------------------------ #
    # reads                                                              #
    # ------------------------------------------------------------------ #

    def execute(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, list(params)))

    def get_note(self, path: str) -> sqlite3.Row | None:
        rows = self.execute("SELECT * FROM notes WHERE path = ?", (path,))
        return rows[0] if rows else None

    def get_meta(self, key: str) -> str | None:
        rows = self.execute("SELECT value FROM meta WHERE key = ?", (key,))
        return rows[0]["value"] if rows else None

    def all_paths_and_mtimes(self) -> dict[str, float]:
        return {r["path"]: r["mtime"] for r in self.execute("SELECT path, mtime FROM notes")}

    def stats(self) -> dict[str, Any]:
        def one(sql: str) -> int:
            return int(self.execute(sql)[0][0])

        return {
            "schema_version": SCHEMA_VERSION,
            "notes": one("SELECT COUNT(*) FROM notes"),
            "links": one("SELECT COUNT(*) FROM links"),
            "tags": one("SELECT COUNT(*) FROM tags"),
            "mermaid_blocks": one("SELECT COUNT(*) FROM mermaid_blocks"),
            "latex_blocks": one("SELECT COUNT(*) FROM latex_blocks"),
            "image_refs": one("SELECT COUNT(*) FROM image_refs"),
            "db_path": str(self.db_path),
            "last_rebuild": self.get_meta("last_rebuild"),
        }

    # ------------------------------------------------------------------ #
    # resolution helpers                                                 #
    # ------------------------------------------------------------------ #

    def resolve_ref(self, ref: str) -> tuple[str | None, list[str]]:
        """Resolve a note reference to a vault-relative path.

        Returns ``(path, candidates)`` where ``path`` is the unambiguous match
        (or ``None``) and ``candidates`` contains all possible matches when
        ambiguous.
        """
        ref = ref.strip()
        # 1. exact path
        if self.get_note(ref) is not None:
            return ref, [ref]
        # Strip ``.md`` if present for title/stem matching.
        stripped = ref[:-3] if ref.lower().endswith(".md") else ref
        low = stripped.lower()
        # 2. title (case-insensitive)
        rows = self.execute(
            "SELECT path FROM notes WHERE title_lower = ?", (low,)
        )
        if len(rows) == 1:
            return rows[0]["path"], [rows[0]["path"]]
        if len(rows) > 1:
            return None, [r["path"] for r in rows]
        # 3. stem (case-insensitive)
        rows = self.execute(
            "SELECT path FROM notes WHERE stem_lower = ?", (low,)
        )
        if len(rows) == 1:
            return rows[0]["path"], [rows[0]["path"]]
        return None, [r["path"] for r in rows]
