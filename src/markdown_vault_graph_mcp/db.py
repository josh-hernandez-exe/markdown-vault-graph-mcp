"""SQLite + FTS5 schema and DAO.

Schema version is stored in ``meta``. Bumping :data:`SCHEMA_VERSION` triggers
an automatic wipe + rebuild on next start.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from typing_extensions import TypedDict

from .parsers.sections import Section

SCHEMA_VERSION = 4


class SearchHit(TypedDict):
    path: str
    title: str
    score: float | None
    snippet: str
    engine: str


class SectionHit(TypedDict):
    path: str
    title: str
    ordinal: int
    heading: str | None
    heading_path: list[str]
    line_start: int
    line_end: int
    version: str
    score: float | None
    snippet: str
    text: str
    engine: str


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,  -- rowid of the matching notes_fts/note_text row
    path TEXT NOT NULL UNIQUE,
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
    target_resolved_path TEXT,
    status TEXT NOT NULL DEFAULT 'unresolved',
    candidates_json TEXT NOT NULL DEFAULT '[]'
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

CREATE TABLE IF NOT EXISTS properties (
    path TEXT NOT NULL REFERENCES notes(path) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value_json TEXT NOT NULL,
    PRIMARY KEY (key, path)
);
CREATE TABLE IF NOT EXISTS aliases (
    name TEXT NOT NULL,
    path TEXT NOT NULL REFERENCES notes(path) ON DELETE CASCADE,
    PRIMARY KEY (name, path)
);
CREATE TABLE IF NOT EXISTS note_dates (
    source TEXT NOT NULL,
    day TEXT NOT NULL,
    path TEXT NOT NULL REFERENCES notes(path) ON DELETE CASCADE,
    PRIMARY KEY (source, day, path)
);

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

CREATE TABLE IF NOT EXISTS sections (
    id INTEGER PRIMARY KEY,  -- rowid of the matching sections_fts/section_text row
    path TEXT NOT NULL REFERENCES notes(path) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL,
    heading TEXT,
    level INTEGER NOT NULL,
    heading_path_json TEXT NOT NULL,
    line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    version TEXT NOT NULL,
    UNIQUE (path, ordinal)
);
"""

_FTS_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
    title,
    body,
    tokenize = 'porter unicode61'
);
CREATE VIRTUAL TABLE IF NOT EXISTS sections_fts USING fts5(
    context,
    body,
    tokenize = 'porter unicode61'
);
"""

_FALLBACK_TEXT_SQL = """
CREATE TABLE IF NOT EXISTS note_text(id INTEGER PRIMARY KEY, title TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS section_text(id INTEGER PRIMARY KEY, context TEXT, body TEXT);
"""


_FILTERS = """instr(n.path, ?) = 1 AND (? IS NULL OR EXISTS
    (SELECT 1 FROM tags t WHERE t.path=n.path AND t.tag = ? COLLATE NOCASE))"""


def _query_terms(query: str) -> list[str]:
    if not query.strip() or "\0" in query:
        raise ValueError("Provide non-empty search text without NUL characters")
    terms = query.split()
    if len(terms) > 100 or len(query) > 4096:
        raise ValueError("Search is limited to 100 terms and 4096 characters")
    return terms


def _filter_params(limit: int, offset: int, path_prefix: str, tag: str | None) -> tuple[Any, ...]:
    return (
        path_prefix,
        tag,
        tag.lstrip("#") if tag else None,
        min(max(limit, 1), 200),
        max(offset, 0),
    )


def has_fts5(conn: sqlite3.Connection) -> bool:
    try:
        conn.execute("CREATE VIRTUAL TABLE temp.fts_probe USING fts5(x)")
    except sqlite3.OperationalError as exc:
        if str(exc) != "no such module: fts5":
            raise
        return False
    conn.execute("DROP TABLE temp.fts_probe")
    return True


class VaultDB:
    """Thin DAO around a SQLite connection.

    The connection is created with ``check_same_thread=False`` and guarded by
    a re-entrant lock so the watcher thread + main thread can both use it.
    """

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.close(os.open(db_path, os.O_CREAT | os.O_RDWR, 0o600))
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode = WAL;")
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._conn.execute("PRAGMA synchronous = NORMAL;")
        self.fts5 = has_fts5(self._conn)
        self._text_table = "notes_fts" if self.fts5 else "note_text"
        self._section_table = "sections_fts" if self.fts5 else "section_text"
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
            if self._conn.in_transaction:
                yield self._conn
                return
            self._conn.execute("BEGIN IMMEDIATE")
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
            self._create_tables()
            cur = self._conn.execute("SELECT value FROM meta WHERE key = 'schema_version'")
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

    def _create_tables(self) -> None:
        self._conn.executescript(_SCHEMA_SQL)
        self._conn.executescript(_FTS_SQL if self.fts5 else _FALLBACK_TEXT_SQL)

    def _wipe_and_recreate(self) -> None:
        if self.fts5:
            self._conn.execute("DROP TABLE IF EXISTS notes_fts")
            self._conn.execute("DROP TABLE IF EXISTS sections_fts")
        self._conn.executescript(
            """
            DROP TABLE IF EXISTS note_text;
            DROP TABLE IF EXISTS section_text;
            DROP TABLE IF EXISTS sections;
            DROP TABLE IF EXISTS image_refs;
            DROP TABLE IF EXISTS latex_blocks;
            DROP TABLE IF EXISTS mermaid_blocks;
            DROP TABLE IF EXISTS tags;
            DROP TABLE IF EXISTS aliases;
            DROP TABLE IF EXISTS properties;
            DROP TABLE IF EXISTS note_dates;
            DROP TABLE IF EXISTS links;
            DROP TABLE IF EXISTS notes;
            DROP TABLE IF EXISTS meta;
            """
        )
        self._create_tables()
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
        dates: dict[str, str] | None = None,
        aliases: Iterable[str] = (),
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
            # Text rows share notes.id as rowid; deleting by the unindexed path
            # column would scan the whole full-text table for every note.
            c.execute(
                f"DELETE FROM {self._text_table} WHERE rowid = "
                "(SELECT id FROM notes WHERE path = ?)",
                (path,),
            )
            c.execute(
                f"INSERT INTO {self._text_table}(rowid, title, body)"
                " SELECT id, ?, ? FROM notes WHERE path = ?",
                (title or "", body, path),
            )
            c.execute("DELETE FROM aliases WHERE path=?", (path,))
            c.executemany(
                "INSERT INTO aliases VALUES(?, ?)",
                [(a, path) for a in {s.casefold() for s in aliases}],
            )
            c.execute("DELETE FROM note_dates WHERE path=?", (path,))
            c.executemany(
                "INSERT INTO note_dates VALUES(?, ?, ?)",
                [(k, v, path) for k, v in (dates or {}).items()],
            )
            c.execute("DELETE FROM properties WHERE path=?", (path,))
            c.executemany(
                "INSERT INTO properties VALUES(?, ?, ?)",
                [
                    (path, k, json.dumps(v, ensure_ascii=False))
                    for k, v in (frontmatter or {}).items()
                ],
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

    def _delete_section_text(self, c: sqlite3.Connection, path: str) -> None:
        # Text rows share sections.id as rowid, so this delete is an indexed lookup
        # rather than a scan of every section in the vault.
        c.execute(
            f"DELETE FROM {self._section_table} WHERE rowid IN "
            "(SELECT id FROM sections WHERE path = ?)",
            (path,),
        )

    def replace_sections(self, path: str, title: str | None, sections: Iterable[Section]) -> None:
        """Store sections; ``context`` (title + heading path) is searchable with the body."""
        rows = list(sections)
        with self.tx() as c:
            self._delete_section_text(c, path)
            c.execute("DELETE FROM sections WHERE path = ?", (path,))
            c.executemany(
                "INSERT INTO sections(path, ordinal, heading, level, heading_path_json,"
                " line_start, line_end, version) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        path,
                        s.ordinal,
                        s.heading,
                        s.level,
                        json.dumps(list(s.heading_path), ensure_ascii=False),
                        s.line_start,
                        s.line_end,
                        s.version,
                    )
                    for s in rows
                ],
            )
            c.executemany(
                f"INSERT INTO {self._section_table}(rowid, context, body)"
                " SELECT id, ?, ? FROM sections WHERE path = ? AND ordinal = ?",
                [
                    ("\n".join((title or "", *s.heading_path)), s.text, path, s.ordinal)
                    for s in rows
                ],
            )

    def delete_path(self, path: str) -> None:
        with self.tx() as c:
            self._delete_section_text(c, path)
            c.execute(
                f"DELETE FROM {self._text_table} WHERE rowid = "
                "(SELECT id FROM notes WHERE path = ?)",
                (path,),
            )
            c.execute("DELETE FROM notes WHERE path = ?", (path,))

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

    def matching_note_paths(self, ref: str) -> list[str]:
        rows = self.execute(
            "SELECT path FROM notes WHERE path IN (?, ?, ?) ORDER BY path",
            (ref, ref + ".md", ref + ".markdown"),
        )
        paths = [r["path"] for r in rows]
        return [ref] if ref in paths else paths

    def get_meta(self, key: str) -> str | None:
        rows = self.execute("SELECT value FROM meta WHERE key = ?", (key,))
        return rows[0]["value"] if rows else None

    def all_paths_and_mtimes(self) -> dict[str, float]:
        return {r["path"]: r["mtime"] for r in self.execute("SELECT path, mtime FROM notes")}

    def search(
        self,
        query: str,
        limit: int = 20,
        offset: int = 0,
        mode: Literal["simple", "fts"] = "simple",
        path_prefix: str = "",
        tag: str | None = None,
    ) -> list[SearchHit]:
        terms = _query_terms(query)
        filters = _FILTERS
        params = _filter_params(limit, offset, path_prefix, tag)
        if not self.fts5:
            if mode == "fts":
                raise ValueError("FTS5 is unavailable; use simple mode for substring search")
            clauses = " AND ".join(
                "instr(lower(t.title || ' ' || t.body),lower(?))>0" for _ in terms
            )
            rows = self.execute(
                f"""SELECT n.path,n.title,substr(t.body,
                    max(1,instr(lower(t.body),lower(?))-40),160) AS snippet
                    FROM note_text t JOIN notes n ON n.id = t.id WHERE {clauses} AND {filters}
                    ORDER BY n.path LIMIT ? OFFSET ?""",
                (terms[0], *terms, *params),
            )
            return [
                SearchHit(
                    path=r["path"],
                    title=r["title"],
                    score=None,
                    snippet=r["snippet"],
                    engine="substring",
                )
                for r in rows
            ]
        rows = self._fts_rows(
            f"""SELECT n.path, n.title, bm25(notes_fts) AS score,
                      snippet(notes_fts, 1, '<mark>', '</mark>', '…', 12) AS snippet
                 FROM notes_fts JOIN notes n ON n.id = notes_fts.rowid
                WHERE notes_fts MATCH ? AND {filters}
                ORDER BY score, n.path LIMIT ? OFFSET ?""",
            query,
            terms,
            mode,
            params,
        )
        return [
            SearchHit(
                path=r["path"],
                title=r["title"],
                score=r["score"],
                snippet=r["snippet"],
                engine="fts5",
            )
            for r in rows
        ]

    def search_sections(
        self,
        query: str,
        limit: int = 10,
        offset: int = 0,
        mode: Literal["simple", "fts"] = "simple",
        path_prefix: str = "",
        tag: str | None = None,
    ) -> list[SectionHit]:
        """Rank heading-delimited sections; each hit carries its full section text."""
        terms = _query_terms(query)
        params = _filter_params(limit, offset, path_prefix, tag)
        columns = """s.path, n.title, s.ordinal, s.heading, s.heading_path_json,
                     s.line_start, s.line_end, s.version"""
        join = "JOIN notes n ON n.path = s.path"
        if not self.fts5:
            if mode == "fts":
                raise ValueError("FTS5 is unavailable; use simple mode for substring search")
            clauses = " AND ".join(
                "instr(lower(t.context || ' ' || t.body), lower(?)) > 0" for _ in terms
            )
            rows = self.execute(
                f"""SELECT {columns}, NULL AS score, t.body AS text,
                           substr(t.body, max(1, instr(lower(t.body), lower(?)) - 40), 160)
                           AS snippet
                      FROM section_text t JOIN sections s ON s.id = t.id {join}
                     WHERE {clauses} AND {_FILTERS}
                     ORDER BY s.path, s.ordinal LIMIT ? OFFSET ?""",
                (terms[0], *terms, *params),
            )
            engine = "substring"
        else:
            rows = self._fts_rows(
                f"""SELECT {columns}, bm25(sections_fts, 2.0, 1.0) AS score,
                           sections_fts.body AS text,
                           snippet(sections_fts, 1, '<mark>', '</mark>', '…', 12) AS snippet
                      FROM sections_fts JOIN sections s ON s.id = sections_fts.rowid {join}
                     WHERE sections_fts MATCH ? AND {_FILTERS}
                     ORDER BY score, s.path, s.ordinal LIMIT ? OFFSET ?""",
                query,
                terms,
                mode,
                params,
            )
            engine = "fts5"
        return [
            SectionHit(
                path=r["path"],
                title=r["title"],
                ordinal=r["ordinal"],
                heading=r["heading"],
                heading_path=json.loads(r["heading_path_json"]),
                line_start=r["line_start"],
                line_end=r["line_end"],
                version=r["version"],
                score=r["score"],
                snippet=r["snippet"],
                text=r["text"],
                engine=engine,
            )
            for r in rows
        ]

    def note_sections(self, path: str) -> list[sqlite3.Row]:
        return self.execute("SELECT * FROM sections WHERE path = ? ORDER BY ordinal", (path,))

    def _fts_rows(
        self,
        sql: str,
        query: str,
        terms: list[str],
        mode: Literal["simple", "fts"],
        params: tuple[Any, ...],
    ) -> list[sqlite3.Row]:
        # Quote each user term independently; punctuation isn't an FTS operator in simple mode.
        match = (
            query if mode == "fts" else " ".join('"' + t.replace('"', '""') + '"' for t in terms)
        )
        try:
            return self.execute(sql, (match, *params))
        except sqlite3.OperationalError as exc:
            if mode != "fts" or not str(exc).startswith(
                ("fts5:", "unterminated string", "no such column:")
            ):
                raise
            raise ValueError(f"Invalid FTS5 query: {exc}") from exc

    def stats(self) -> dict[str, Any]:
        def one(sql: str) -> int:
            return int(self.execute(sql)[0][0])

        return {
            "schema_version": SCHEMA_VERSION,
            "search_engine": "fts5" if self.fts5 else "substring",
            "notes": one("SELECT COUNT(*) FROM notes"),
            "sections": one("SELECT COUNT(*) FROM sections"),
            "links": one("SELECT COUNT(*) FROM links"),
            "tags": one("SELECT COUNT(*) FROM tags"),
            "mermaid_blocks": one("SELECT COUNT(*) FROM mermaid_blocks"),
            "latex_blocks": one("SELECT COUNT(*) FROM latex_blocks"),
            "image_refs": one("SELECT COUNT(*) FROM image_refs"),
            "parse_error_count": one("SELECT COUNT(*) FROM notes WHERE parse_error IS NOT NULL"),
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
        paths = self.matching_note_paths(ref)
        if paths:
            return (paths[0] if len(paths) == 1 else None), paths
        # Strip ``.md`` if present for title/stem matching.
        stripped = ref[:-3] if ref.lower().endswith(".md") else ref
        low = stripped.lower()
        rows = self.execute(
            "SELECT path FROM aliases WHERE name=? ORDER BY path", (ref.casefold(),)
        )
        if rows:
            paths = [r["path"] for r in rows]
            return (paths[0] if len(paths) == 1 else None), paths
        # Title (case-insensitive)
        rows = self.execute("SELECT path FROM notes WHERE title_lower = ? ORDER BY path", (low,))
        if len(rows) == 1:
            return rows[0]["path"], [rows[0]["path"]]
        if len(rows) > 1:
            return None, [r["path"] for r in rows]
        # 3. stem (case-insensitive)
        rows = self.execute("SELECT path FROM notes WHERE stem_lower = ? ORDER BY path", (low,))
        if len(rows) == 1:
            return rows[0]["path"], [rows[0]["path"]]
        return None, [r["path"] for r in rows]
