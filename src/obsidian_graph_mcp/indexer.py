"""Vault walker, parser orchestration, and SQLite reconciliation."""
from __future__ import annotations

import fnmatch
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Config
from .db import VaultDB
from .obsidian.profile import ObsidianProfile, derived_excludes, load_profile
from .parsers.images import extract_image_refs
from .parsers.latex import extract_latex
from .parsers.mdlink import classify_mdlink, extract_mdlinks
from .parsers.mermaid import extract_mermaid
from .parsers.note import parse_note
from .parsers.wikilink import extract_wikilinks

logger = logging.getLogger("obsidian_graph_mcp.indexer")


@dataclass
class IndexResult:
    scanned: int = 0
    upserted: int = 0
    deleted: int = 0
    skipped: int = 0
    errors: int = 0
    elapsed_sec: float = 0.0


class Indexer:
    def __init__(self, cfg: Config, db: VaultDB) -> None:
        self.cfg = cfg
        self.db = db
        self.profile: ObsidianProfile = load_profile(cfg.vault.root, cfg.vault.obsidian_dir)

        # Effective excludes (profile + user).
        prefixes = list(cfg.exclude.prefixes)
        prefixes.extend(derived_excludes(self.profile))
        # Auto-exclude attachment folder so binary files don't get walked as MD.
        if self.profile.attachment_folder:
            prefixes.append(self.profile.attachment_folder.rstrip("/") + "/")
        # Normalise: posix-style with no leading "./"
        self._exclude_prefixes = tuple(
            p.replace("\\", "/").lstrip("./") for p in prefixes
        )
        self._exclude_globs = tuple(cfg.exclude.globs)
        self._exclude_files = set(cfg.exclude.files)

    # ------------------------------------------------------------------ #
    # path filtering                                                     #
    # ------------------------------------------------------------------ #

    def is_excluded(self, vault_rel: str) -> bool:
        for pre in self._exclude_prefixes:
            if pre and vault_rel.startswith(pre):
                return True
        for g in self._exclude_globs:
            if fnmatch.fnmatch(vault_rel, g):
                return True
        base = vault_rel.rsplit("/", 1)[-1]
        if base in self._exclude_files:
            return True
        return False

    def _iter_markdown_files(self) -> list[Path]:
        out: list[Path] = []
        root = self.cfg.vault.root
        if not root.is_dir():
            return out
        for p in root.rglob("*.md"):
            if not p.is_file():
                continue
            try:
                rel = p.relative_to(root).as_posix()
            except ValueError:
                continue
            if self.is_excluded(rel):
                continue
            out.append(p)
        return out

    # ------------------------------------------------------------------ #
    # parsing                                                            #
    # ------------------------------------------------------------------ #

    def index_file(self, path: Path) -> bool:
        """Parse + persist a single note. Return ``True`` on success."""
        try:
            rel = path.relative_to(self.cfg.vault.root).as_posix()
        except ValueError:
            return False
        if self.is_excluded(rel):
            return False
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            stat = path.stat()
        except OSError as exc:
            logger.warning("read failed: %s (%s)", path, exc)
            return False

        stem = path.stem
        parsed = parse_note(text, stem=stem)

        self.db.upsert_note(
            path=rel,
            title=parsed.title,
            stem=stem,
            frontmatter=parsed.frontmatter,
            mtime=stat.st_mtime,
            size=stat.st_size,
            body=parsed.body,
            parse_error=parsed.parse_error,
        )
        self.db.replace_tags(rel, parsed.tags)

        # Links
        link_rows: list[dict[str, Any]] = []
        src_dir = posixpath_dirname(rel)

        if self.cfg.features.parse_wikilinks:
            for wl in extract_wikilinks(parsed.body_no_code):
                row = self._wikilink_to_row(rel, wl)
                if row is not None:
                    link_rows.append(row)

        if self.cfg.features.parse_md_links:
            for ml in extract_mdlinks(parsed.body_no_code):
                classify_mdlink(
                    ml,
                    src_dir_vault_rel=src_dir,
                    vault_root=self.cfg.vault.root,
                    extra_roots=self.cfg.vault.extra_roots,
                )
                if ml.target_class == "url" and not self.cfg.links.index_urls:
                    continue
                if ml.target_class == "extern_file" and not self.cfg.links.index_extern_file:
                    continue
                link_rows.append(
                    {
                        "src_path": rel,
                        "link_kind": ml.link_kind,
                        "target_class": ml.target_class,
                        "target": ml.raw_target,
                        "target_lower": ml.raw_target.lower(),
                        "heading": ml.heading,
                        "display": ml.display,
                        "line": ml.line,
                        "target_resolved_path": ml.resolved_path,
                    }
                )

        self.db.replace_links(rel, link_rows)

        # Mermaid / LaTeX
        if self.cfg.features.parse_mermaid:
            mblocks = extract_mermaid(parsed.body)
            self.db.replace_mermaid(
                rel,
                [
                    {
                        "src_path": rel,
                        "block_index": b.block_index,
                        "content": b.content,
                        "line_start": b.line_start,
                        "line_end": b.line_end,
                    }
                    for b in mblocks
                ],
            )
        if self.cfg.features.parse_latex:
            lblocks = extract_latex(parsed.body_no_code)
            self.db.replace_latex(
                rel,
                [
                    {
                        "src_path": rel,
                        "block_index": b.block_index,
                        "content": b.content,
                        "kind": b.kind,
                        "line": b.line,
                    }
                    for b in lblocks
                ],
            )

        if self.cfg.features.cache_image_meta:
            refs = extract_image_refs(
                parsed.body_no_code,
                src_dir_vault_rel=src_dir,
                vault_root=self.cfg.vault.root,
                attachment_folder=self.profile.attachment_folder,
                enable_pillow_meta=True,
            )
            self.db.replace_image_refs(
                rel,
                [
                    {
                        "src_path": rel,
                        "image_path": r.image_path,
                        "width": r.width,
                        "height": r.height,
                        "size": r.size,
                        "sha1": r.sha1,
                        "mtime": r.mtime,
                    }
                    for r in refs
                ],
            )
        return True

    def _wikilink_to_row(self, src_rel: str, wl: Any) -> dict[str, Any] | None:
        """Resolve a wikilink and produce a row dict, or None to skip.

        Resolution: try exact path; then title_lower; then stem_lower.
        Ambiguous → ``target_resolved_path = NULL``.
        """
        target = wl.target
        # If the wikilink target itself contains a path separator, treat it
        # as a path (rare but legal).
        resolved: str | None = None
        if "/" in target or "\\" in target:
            from .parsers.mdlink import MdLink, classify_mdlink

            stub = MdLink(display=wl.display or "", raw_target=target, heading=wl.heading, line=wl.line)
            classify_mdlink(
                stub,
                src_dir_vault_rel=posixpath_dirname(src_rel),
                vault_root=self.cfg.vault.root,
                extra_roots=self.cfg.vault.extra_roots,
            )
            resolved = stub.resolved_path
        else:
            low = target.lower()
            # Try treating it as a vault path/title/stem against the DB.
            rows = self.db.execute(
                """
                SELECT path FROM notes
                WHERE path = ?
                   OR title_lower = ?
                   OR stem_lower = ?
                """,
                (target, low, low),
            )
            paths = sorted({r["path"] for r in rows})
            if len(paths) == 1:
                resolved = paths[0]

        return {
            "src_path": src_rel,
            "link_kind": "embed" if wl.is_embed else "wiki",
            "target_class": "vault",
            "target": target,
            "target_lower": target.lower(),
            "heading": wl.heading,
            "display": wl.display,
            "line": wl.line,
            "target_resolved_path": resolved,
        }

    # ------------------------------------------------------------------ #
    # orchestrations                                                     #
    # ------------------------------------------------------------------ #

    def full_rebuild(self) -> IndexResult:
        t0 = time.time()
        result = IndexResult()
        files = self._iter_markdown_files()
        seen: set[str] = set()
        # Two-pass so wikilink resolution can find titles defined elsewhere.
        for p in files:
            result.scanned += 1
            try:
                ok = self.index_file(p)
                if ok:
                    result.upserted += 1
                    seen.add(p.relative_to(self.cfg.vault.root).as_posix())
                else:
                    result.skipped += 1
            except Exception as exc:
                logger.exception("index error: %s (%s)", p, exc)
                result.errors += 1
        # Second pass: re-resolve links now that all notes exist.
        self._reresolve_all_links()
        # Reconcile deletions.
        known = set(self.db.all_paths_and_mtimes().keys())
        for stale in known - seen:
            self.db.delete_path(stale)
            result.deleted += 1
        result.elapsed_sec = time.time() - t0
        self.db.set_meta("last_rebuild", str(int(time.time())))
        return result

    def incremental_update(self, path: Path) -> None:
        try:
            rel = path.relative_to(self.cfg.vault.root).as_posix()
        except ValueError:
            return
        if not path.exists():
            self.db.delete_path(rel)
            return
        if path.suffix.lower() != ".md":
            return
        if self.is_excluded(rel):
            return
        self.index_file(path)
        # Re-resolve unresolved wiki links that might point to this file's title.
        self._reresolve_links_for_target(rel)

    def _reresolve_all_links(self) -> None:
        """Resolve any wiki link rows whose ``target_resolved_path`` is NULL."""
        rows = self.db.execute(
            """
            SELECT rowid, target_lower
              FROM links
             WHERE link_kind IN ('wiki','embed')
               AND target_class = 'vault'
               AND target_resolved_path IS NULL
            """
        )
        updates: list[tuple[str, int]] = []
        for r in rows:
            low = r["target_lower"]
            matches = self.db.execute(
                "SELECT path FROM notes WHERE title_lower=? OR stem_lower=?",
                (low, low),
            )
            paths = sorted({m["path"] for m in matches})
            if len(paths) == 1:
                updates.append((paths[0], int(r["rowid"])))
        if updates:
            with self.db.tx() as c:
                c.executemany(
                    "UPDATE links SET target_resolved_path=? WHERE rowid=?",
                    updates,
                )

    def _reresolve_links_for_target(self, rel: str) -> None:
        note = self.db.get_note(rel)
        if note is None:
            return
        candidates = [note["title_lower"], note["stem_lower"]]
        candidates = [c for c in candidates if c]
        if not candidates:
            return
        with self.db.tx() as c:
            for low in candidates:
                c.execute(
                    """
                    UPDATE links
                       SET target_resolved_path = ?
                     WHERE link_kind IN ('wiki','embed')
                       AND target_class = 'vault'
                       AND target_resolved_path IS NULL
                       AND target_lower = ?
                    """,
                    (rel, low),
                )


def posixpath_dirname(p: str) -> str:
    """POSIX dirname without importing posixpath at call sites."""
    if "/" not in p:
        return ""
    return p.rsplit("/", 1)[0]
