"""FastMCP server: register all tools, wire up indexer + watcher, run stdio."""
from __future__ import annotations

import fnmatch
import json
import logging
from dataclasses import asdict
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from .config import Config
from .db import VaultDB
from .indexer import Indexer
from .obsidian.profile import load_profile
from .safety import assert_inside_allowed_roots, is_inside_allowed_roots
from .watcher import VaultWatcher

logger = logging.getLogger("obsidian_graph_mcp.server")


def _ambiguous(candidates: list[str]) -> dict[str, Any]:
    return {
        "error": "ambiguous_reference",
        "candidates": candidates,
    }


def _not_found(ref: str) -> dict[str, Any]:
    return {"error": "not_found", "ref": ref}


def build_server(cfg: Config) -> tuple[FastMCP, VaultDB, Indexer, VaultWatcher | None]:
    """Construct (but do not run) the MCP server, indexer, and watcher."""
    db = VaultDB(cfg.resolved_db_path)
    indexer = Indexer(cfg, db)

    if not cfg.vault.root.is_dir():
        raise FileNotFoundError(f"Vault root does not exist: {cfg.vault.root}")

    logger.info("starting full rebuild of %s", cfg.vault.root)
    indexer.full_rebuild()

    watcher = VaultWatcher(cfg.vault.root, on_change=indexer.incremental_update)

    mcp = FastMCP("obsidian-graph")

    # ------------------------------------------------------------------ #
    # helpers                                                            #
    # ------------------------------------------------------------------ #
    def _resolve(note: str) -> tuple[str | None, dict[str, Any] | None]:
        path, candidates = db.resolve_ref(note)
        if path is None and len(candidates) > 1:
            return None, _ambiguous(candidates)
        if path is None:
            return None, _not_found(note)
        return path, None

    # ------------------------------------------------------------------ #
    # tools                                                              #
    # ------------------------------------------------------------------ #
    @mcp.tool()
    def vault_stats() -> dict[str, Any]:
        """Return counts, last rebuild, schema version, feature flags."""
        s = db.stats()
        s["features"] = asdict(cfg.features)
        s["links_indexing"] = asdict(cfg.links)
        s["allow_url_fetch"] = cfg.network.allow_url_fetch
        s["vault_root"] = str(cfg.vault.root)
        s["extra_roots"] = [str(p) for p in cfg.vault.extra_roots]
        return s

    @mcp.tool()
    def search_notes(query: str, limit: int = 20) -> list[dict[str, Any]]:
        """Full-text search notes via FTS5. Returns snippet + bm25 score."""
        limit = max(1, min(int(limit), 200))
        rows = db.execute(
            """
            SELECT n.path AS path, n.title AS title,
                   bm25(notes_fts) AS score,
                   snippet(notes_fts, 2, '<mark>', '</mark>', '…', 12) AS snippet
              FROM notes_fts
              JOIN notes n ON n.path = notes_fts.path
             WHERE notes_fts MATCH ?
             ORDER BY score
             LIMIT ?
            """,
            (query, limit),
        )
        return [dict(r) for r in rows]

    @mcp.tool()
    def get_backlinks(note: str) -> dict[str, Any]:
        """Inbound links pointing to ``note``."""
        path, err = _resolve(note)
        if err:
            return err
        rows = db.execute(
            """
            SELECT src_path, link_kind, line, display, heading
              FROM links
             WHERE target_resolved_path = ?
             ORDER BY src_path, line
            """,
            (path,),
        )
        return {"path": path, "backlinks": [dict(r) for r in rows]}

    @mcp.tool()
    def get_outlinks(note: str) -> dict[str, Any]:
        """Outbound links from ``note`` (with ``is_dead`` flag)."""
        path, err = _resolve(note)
        if err:
            return err
        rows = db.execute(
            """
            SELECT link_kind, target_class, target, heading, display, line,
                   target_resolved_path
              FROM links
             WHERE src_path = ?
             ORDER BY line
            """,
            (path,),
        )
        out = []
        for r in rows:
            d = dict(r)
            d["is_dead"] = (
                d["target_class"] == "vault" and d["target_resolved_path"] is None
            )
            out.append(d)
        return {"path": path, "outlinks": out}

    @mcp.tool()
    def find_by_tag(tag: str) -> list[dict[str, Any]]:
        """Find notes carrying ``tag`` (leading ``#`` is stripped)."""
        tag = tag.lstrip("#")
        rows = db.execute(
            """
            SELECT n.path, n.title
              FROM tags t JOIN notes n ON n.path = t.path
             WHERE t.tag = ?
             ORDER BY n.path
            """,
            (tag,),
        )
        return [dict(r) for r in rows]

    @mcp.tool()
    def find_by_frontmatter(key: str, value: str | None = None) -> list[dict[str, Any]]:
        """Find notes whose frontmatter contains ``key`` (and optionally ``value`` substring)."""
        rows = db.execute("SELECT path, title, frontmatter_json FROM notes")
        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                fm = json.loads(r["frontmatter_json"] or "{}")
            except json.JSONDecodeError:
                continue
            if key not in fm:
                continue
            if value is None:
                out.append({"path": r["path"], "title": r["title"], "value": fm[key]})
                continue
            serialised = json.dumps(fm[key], ensure_ascii=False).lower()
            if value.lower() in serialised:
                out.append({"path": r["path"], "title": r["title"], "value": fm[key]})
        return out

    @mcp.tool()
    def find_by_path_glob(pattern: str) -> list[dict[str, Any]]:
        """Find notes whose vault-relative POSIX path matches ``pattern`` (fnmatch)."""
        rows = db.execute("SELECT path, title FROM notes ORDER BY path")
        return [dict(r) for r in rows if fnmatch.fnmatch(r["path"], pattern)]

    @mcp.tool()
    def neighbors(note: str, depth: int = 2) -> dict[str, Any]:
        """Undirected BFS from ``note``, depth clamped to 1..3."""
        path, err = _resolve(note)
        if err:
            return err
        depth = max(1, min(int(depth), 3))
        seen: set[str] = {path}
        frontier: set[str] = {path}
        layers: list[list[str]] = [[path]]
        for _ in range(depth):
            rows = db.execute(
                f"""
                SELECT src_path AS a, target_resolved_path AS b
                  FROM links
                 WHERE (src_path IN ({','.join('?' * len(frontier))})
                        OR target_resolved_path IN ({','.join('?' * len(frontier))}))
                   AND target_resolved_path IS NOT NULL
                """,
                tuple(frontier) + tuple(frontier),
            )
            next_frontier: set[str] = set()
            for r in rows:
                for n in (r["a"], r["b"]):
                    if n and n not in seen:
                        seen.add(n)
                        next_frontier.add(n)
            if not next_frontier:
                break
            layers.append(sorted(next_frontier))
            frontier = next_frontier
        return {"path": path, "depth": depth, "layers": layers}

    @mcp.tool()
    def find_orphans(limit: int = 100) -> list[dict[str, Any]]:
        """Notes with no resolved inbound or outbound links."""
        limit = max(1, min(int(limit), 1000))
        rows = db.execute(
            """
            SELECT n.path, n.title FROM notes n
            WHERE NOT EXISTS (
                SELECT 1 FROM links l
                 WHERE l.src_path = n.path
                   AND l.target_resolved_path IS NOT NULL
            )
            AND NOT EXISTS (
                SELECT 1 FROM links l
                 WHERE l.target_resolved_path = n.path
            )
            ORDER BY n.path
            LIMIT ?
            """,
            (limit,),
        )
        return [dict(r) for r in rows]

    @mcp.tool()
    def find_dead_links(
        limit: int = 100,
        kinds: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Links with no resolved target. Defaults to in-vault wiki + md kinds."""
        limit = max(1, min(int(limit), 1000))
        kinds = kinds or ["wiki", "embed", "md_vault"]
        placeholders = ",".join("?" * len(kinds))
        rows = db.execute(
            f"""
            SELECT src_path, link_kind, target_class, target, heading, line
              FROM links
             WHERE target_resolved_path IS NULL
               AND link_kind IN ({placeholders})
             ORDER BY src_path, line
             LIMIT ?
            """,
            (*kinds, limit),
        )
        return [dict(r) for r in rows]

    @mcp.tool()
    def find_external_refs(
        kind: str | None = None,
        host: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """List URL / extern_file references. Subject to ``[links] index_*`` flags."""
        limit = max(1, min(int(limit), 1000))
        clauses = ["target_class != 'vault'"]
        params: list[Any] = []
        if kind == "url":
            clauses.append("target_class = 'url'")
        elif kind == "extern_file":
            clauses.append("target_class = 'extern_file'")
        sql = (
            "SELECT src_path, link_kind, target_class, target, line, "
            "target_resolved_path FROM links WHERE "
            + " AND ".join(clauses)
            + " ORDER BY src_path, line LIMIT ?"
        )
        params.append(limit)
        rows = db.execute(sql, params)
        out = [dict(r) for r in rows]
        if host:
            from urllib.parse import urlparse

            out = [
                r for r in out
                if r["target_class"] == "url"
                and (urlparse(r["target"]).hostname or "") == host
            ]
        return out

    @mcp.tool()
    def read_note(path: str) -> dict[str, Any]:
        """Return a note's full content + frontmatter. Path must be inside allowed roots."""
        # Caller may pass a vault-relative or absolute path.
        p = Path(path)
        if not p.is_absolute():
            p = cfg.vault.root / path
        try:
            real = assert_inside_allowed_roots(p, cfg.allowed_roots)
        except PermissionError as exc:
            return {"error": "forbidden", "message": str(exc)}
        if not real.is_file():
            return {"error": "not_found", "path": str(real)}
        try:
            text = real.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return {"error": "read_failed", "message": str(exc)}
        try:
            rel = real.relative_to(cfg.vault.root.resolve(strict=False)).as_posix()
        except ValueError:
            rel = str(real)
        meta = db.get_note(rel) if rel else None
        frontmatter: dict[str, Any] = {}
        if meta is not None and meta["frontmatter_json"]:
            try:
                frontmatter = json.loads(meta["frontmatter_json"])
            except json.JSONDecodeError:
                frontmatter = {}
        return {
            "path": rel,
            "absolute_path": str(real),
            "content": text,
            "frontmatter": frontmatter,
            "title": meta["title"] if meta else None,
        }

    @mcp.tool()
    def obsidian_profile() -> dict[str, Any]:
        """Active Obsidian profile metadata (attachment folder, link format, etc.)."""
        p = load_profile(cfg.vault.root, cfg.vault.obsidian_dir)
        return {
            "profile_dir": str(p.profile_dir) if p.profile_dir else None,
            "obsidian_dir": cfg.vault.obsidian_dir,
            "attachment_folder": p.attachment_folder,
            "new_link_format": p.new_link_format,
            "use_markdown_links": p.use_markdown_links,
            "always_update_links": p.always_update_links,
            "daily_notes_folder": p.daily_notes_folder,
            "daily_notes_format": p.daily_notes_format,
            "templates_folder": p.templates_folder,
            "bookmarks_count": len(p.bookmarks),
            "enabled_core_plugins": p.enabled_core_plugins,
        }

    @mcp.tool()
    def find_diagrams(query: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """List Mermaid blocks. ``query`` is a case-insensitive substring filter."""
        limit = max(1, min(int(limit), 1000))
        if query:
            rows = db.execute(
                """
                SELECT src_path, block_index, line_start, line_end, content
                  FROM mermaid_blocks
                 WHERE LOWER(content) LIKE ?
                 ORDER BY src_path, block_index
                 LIMIT ?
                """,
                (f"%{query.lower()}%", limit),
            )
        else:
            rows = db.execute(
                """
                SELECT src_path, block_index, line_start, line_end, content
                  FROM mermaid_blocks
                 ORDER BY src_path, block_index
                 LIMIT ?
                """,
                (limit,),
            )
        return [dict(r) for r in rows]

    @mcp.tool()
    def read_diagram(src_path: str, block_index: int) -> dict[str, Any]:
        """Return a single Mermaid block's full content."""
        rows = db.execute(
            "SELECT * FROM mermaid_blocks WHERE src_path=? AND block_index=?",
            (src_path, int(block_index)),
        )
        if not rows:
            return {"error": "not_found"}
        return dict(rows[0])

    @mcp.tool()
    def find_equations(query: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        """List LaTeX equations. ``query`` is a case-insensitive substring filter."""
        limit = max(1, min(int(limit), 1000))
        if query:
            rows = db.execute(
                """
                SELECT src_path, block_index, kind, line, content
                  FROM latex_blocks
                 WHERE LOWER(content) LIKE ?
                 ORDER BY src_path, block_index
                 LIMIT ?
                """,
                (f"%{query.lower()}%", limit),
            )
        else:
            rows = db.execute(
                """
                SELECT src_path, block_index, kind, line, content
                  FROM latex_blocks
                 ORDER BY src_path, block_index
                 LIMIT ?
                """,
                (limit,),
            )
        return [dict(r) for r in rows]

    @mcp.tool()
    def list_image_refs(note: str | None = None) -> list[dict[str, Any]]:
        """Cached image-reference metadata (requires ``[features] cache_image_meta``)."""
        if note:
            path, err = _resolve(note)
            if err:
                return [err]
            rows = db.execute(
                "SELECT * FROM image_refs WHERE src_path=? ORDER BY image_path",
                (path,),
            )
        else:
            rows = db.execute(
                "SELECT * FROM image_refs ORDER BY src_path, image_path"
            )
        return [dict(r) for r in rows]

    @mcp.tool()
    def list_bookmarks() -> list[dict[str, Any]]:
        """Bookmarks from the Obsidian profile (if the bookmarks plugin is enabled)."""
        p = load_profile(cfg.vault.root, cfg.vault.obsidian_dir)
        return list(p.bookmarks)

    @mcp.tool()
    def fetch_url_metadata(url: str) -> dict[str, Any]:
        """Fetch ``url`` and return its title, meta, og:* tags. Opt-in / off by default."""
        from .net.fetch import FetchUnavailable
        from .net.fetch import fetch_url_metadata as _fetch

        try:
            return _fetch(cfg.network, url)
        except FetchUnavailable as exc:
            return {"error": "fetch_unavailable", "message": str(exc)}
        except Exception as exc:  # pragma: no cover - network errors
            return {"error": "fetch_failed", "message": str(exc)}

    @mcp.tool()
    def fetch_url_text(url: str, selector: str | None = None) -> dict[str, Any]:
        """Fetch ``url`` and return cleaned text, optionally narrowed by a CSS ``selector``."""
        from .net.fetch import FetchUnavailable
        from .net.fetch import fetch_url_text as _fetch

        try:
            return _fetch(cfg.network, url, selector)
        except FetchUnavailable as exc:
            return {"error": "fetch_unavailable", "message": str(exc)}
        except Exception as exc:  # pragma: no cover - network errors
            return {"error": "fetch_failed", "message": str(exc)}

    # Suppress unused warnings (decorators register the tools by side-effect).
    _ = (
        vault_stats,
        search_notes,
        get_backlinks,
        get_outlinks,
        find_by_tag,
        find_by_frontmatter,
        find_by_path_glob,
        neighbors,
        find_orphans,
        find_dead_links,
        find_external_refs,
        read_note,
        obsidian_profile,
        find_diagrams,
        read_diagram,
        find_equations,
        list_image_refs,
        list_bookmarks,
        fetch_url_metadata,
        fetch_url_text,
        is_inside_allowed_roots,
    )

    return mcp, db, indexer, watcher


def serve(cfg: Config) -> None:
    """Build the server and run it over stdio."""
    mcp, db, indexer, watcher = build_server(cfg)
    try:
        if watcher is not None:
            watcher.start()
        mcp.run()
    finally:
        try:
            if watcher is not None:
                watcher.stop()
        finally:
            db.close()
