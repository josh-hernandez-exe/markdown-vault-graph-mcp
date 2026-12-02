"""Vault walker, parser orchestration, and SQLite reconciliation."""

from __future__ import annotations

import fnmatch
import hashlib
import json
import logging
import os
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from .config import Config
from .db import VaultDB
from .obsidian.profile import ObsidianProfile, derived_excludes, load_profile
from .parsers.images import extract_image_refs
from .parsers.latex import extract_latex
from .parsers.mdlink import MdLink, classify_mdlink, extract_mdlinks
from .parsers.mermaid import extract_mermaid
from .parsers.note import parse_note
from .parsers.sections import split_sections
from .parsers.wikilink import extract_wikilinks
from .safety import is_inside_allowed_roots

logger = logging.getLogger("markdown_vault_graph_mcp.indexer")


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
        self._exclude_prefixes = tuple(p.replace("\\", "/").removeprefix("./") for p in prefixes)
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
        for folder, dirs, names in os.walk(root):
            parent = Path(folder)
            dirs[:] = [
                d
                for d in dirs
                if not self.is_excluded((parent / d).relative_to(root).as_posix() + "/")
                and not (parent / d).is_symlink()
                and (parent / d).resolve() == parent / d
            ]
            for name in names:
                p = parent / name
                if (
                    p.suffix.lower() not in {".md", ".markdown"}
                    or p.is_symlink()
                    or not p.is_file()
                ):
                    continue
                rel = p.relative_to(root).as_posix()
                if not self.is_excluded(rel):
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
        if self.is_excluded(rel) or path.resolve() != path or not path.is_file():
            return False
        try:
            stat = path.stat()
            with path.open("rb") as stream:
                raw = stream.read(self.cfg.index.max_file_bytes + 1)
        except OSError as exc:
            logger.warning("read failed: %s (%s)", path, exc)
            return False

        if len(raw) > self.cfg.index.max_file_bytes or b"\0" in raw:
            logger.warning("skipping oversized or binary note: %s", rel)
            return False
        try:
            text = raw.decode("utf-8-sig")
            encoding_error = None
        except UnicodeDecodeError:
            text = raw.decode("utf-8-sig", errors="replace")
            encoding_error = "invalid UTF-8"
        stem = path.stem
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        parsed = parse_note(text, stem=stem)
        dates = {}
        if fnmatch.fnmatchcase(rel, self.cfg.dates.path_glob):
            try:
                dates["filename"] = (
                    datetime.strptime(stem, self.cfg.dates.filename_format).date().isoformat()
                )
            except ValueError:
                pass  # Most notes do not have a date for a filename.
        value = parsed.frontmatter.get(self.cfg.dates.frontmatter_key)
        if isinstance(value, str):
            try:
                dates["frontmatter"] = date.fromisoformat(value).isoformat()
            except ValueError:
                pass  # Only calendar dates participate in date-range queries.
        aliases = parsed.frontmatter.get("aliases", [])
        if isinstance(aliases, str):
            aliases = [aliases]
        aliases = [a for a in aliases if isinstance(a, str)] if isinstance(aliases, list) else []
        prefix = stem.partition(" ")[0]
        if self.cfg.id_prefix and prefix.isdigit():
            aliases.append(prefix)

        self.db.upsert_note(
            path=rel,
            title=parsed.title,
            stem=stem,
            frontmatter=parsed.frontmatter,
            mtime=stat.st_mtime,
            size=stat.st_size,
            body=parsed.body,
            parse_error=parsed.parse_error or encoding_error,
            dates=dates,
            aliases=aliases,
        )
        self.db.replace_tags(rel, parsed.tags)
        self.db.replace_sections(rel, parsed.title, split_sections(parsed))

        # Links
        link_rows: list[dict[str, Any]] = []
        src_dir = posixpath_dirname(rel)

        if self.cfg.features.parse_wikilinks:
            for wl in extract_wikilinks(parsed.link_text):
                link_rows.append(
                    {
                        "src_path": rel,
                        "link_kind": "embed" if wl.is_embed else "wiki",
                        "target_class": "vault",
                        "target": wl.target or rel,
                        "target_lower": (wl.target or rel).lower(),
                        "heading": wl.heading,
                        "display": wl.display,
                        "line": wl.line,
                        "target_resolved_path": None,
                    }
                )

        if self.cfg.features.parse_md_links:
            for ml in extract_mdlinks(parsed.link_text):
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
        else:
            self.db.replace_mermaid(rel, [])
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
        else:
            self.db.replace_latex(rel, [])

        if self.cfg.features.cache_image_meta:
            refs = extract_image_refs(
                parsed.link_text,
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
        else:
            self.db.replace_image_refs(rel, [])
        return True

    # ------------------------------------------------------------------ #
    # orchestrations                                                     #
    # ------------------------------------------------------------------ #

    def full_rebuild(self, *, force: bool = False) -> IndexResult:
        t0 = time.time()
        result = IndexResult()
        files = self._iter_markdown_files()
        seen: set[str] = set()
        # Serving options (tool allow-list, ledger) do not change what is indexed.
        settings = {k: v for k, v in asdict(self.cfg).items() if k not in {"server", "ledger"}}
        signature = hashlib.sha256(
            json.dumps(
                [settings, asdict(self.profile), self.db.fts5], sort_keys=True, default=str
            ).encode()
        ).hexdigest()
        previous = {
            r["path"]: (r["mtime"], r["size"])
            for r in self.db.execute("SELECT path, mtime, size FROM notes")
        }
        warm = (
            not force
            and not self.cfg.features.cache_image_meta
            and self.db.get_meta("config_hash") == signature
        )
        # Two-pass so wikilink resolution can find titles defined elsewhere.
        for p in files:
            result.scanned += 1
            try:
                rel = p.relative_to(self.cfg.vault.root).as_posix()
                stat = p.stat()
                if warm and previous.get(rel) == (stat.st_mtime, stat.st_size):
                    seen.add(rel)
                    result.skipped += 1
                    continue
                with self.db.tx():
                    ok = self.index_file(p)
                if ok:
                    result.upserted += 1
                    seen.add(rel)
                else:
                    result.skipped += 1
            except Exception as exc:
                logger.exception("index error: %s (%s)", p, exc)
                result.errors += 1
        for stale in previous.keys() - seen:
            self.db.delete_path(stale)
            result.deleted += 1
        self._reresolve_all_links()
        self.db.set_meta("config_hash", signature)
        self.db.set_meta("index_errors", str(result.errors))
        result.elapsed_sec = time.time() - t0
        self.db.set_meta("last_rebuild", str(int(time.time())))
        return result

    def incremental_update(self, path: Path) -> None:
        try:
            rel = path.relative_to(self.cfg.vault.root).as_posix()
        except ValueError:
            return
        if path.suffix.lower() not in {".md", ".markdown"} or self.is_excluded(rel):
            return
        with self.db.tx():
            if not path.exists() or not self.index_file(path):
                self.db.delete_path(rel)
            self._reresolve_all_links()

    def _reresolve_all_links(self) -> None:
        """Resolve against the complete index, including previously resolved edges."""
        root = self.cfg.vault.root

        @lru_cache(maxsize=8192)
        def resolve(folder: str, target: str, kind: str) -> tuple[str | None, str, list[str]]:
            if kind == "url":
                return None, "external_url", []
            if kind.startswith("md_") or "/" in target or Path(target).suffix:
                ml = classify_mdlink(
                    MdLink("", target, None, 0),
                    src_dir_vault_rel=folder if kind.startswith("md_") else "",
                    vault_root=root,
                    extra_roots=self.cfg.vault.extra_roots,
                )
                if ml.target_class != "vault":
                    return ml.resolved_path, "outside_root", []
                path = ml.resolved_path or ""
                paths = self.db.matching_note_paths(path)
                if paths:
                    if len(paths) == 1:
                        return paths[0], "resolved", []
                    return None, "ambiguous", paths
                for name in self.cfg.folder_notes:
                    p = (Path(path) / name).as_posix()
                    if self.db.get_note(p):
                        return p, "resolved", []
                candidate = root / path
                if candidate.suffix.lower() not in {".md", ".markdown", ""}:
                    if is_inside_allowed_roots(candidate, [root]) and candidate.is_file():
                        return None, "attachment", []
                if kind.startswith("md_") or "/" in target:
                    return None, "unresolved", []
            stem = target.removesuffix(".md")
            paths = [
                r["path"]
                for r in self.db.execute(
                    "SELECT path FROM notes WHERE stem_lower=? ORDER BY path", (stem.lower(),)
                )
            ]
            if not paths:
                _, paths = self.db.resolve_ref(target)
            if len(paths) > 1:
                hops = {p: len(Path(os.path.relpath(p, folder or ".")).parts) for p in paths}
                nearest = min(hops.values())
                paths = [p for p in paths if hops[p] == nearest]
            if len(paths) == 1:
                return paths[0], "resolved", []
            return None, "ambiguous" if paths else "unresolved", paths

        rows = self.db.execute("SELECT rowid, * FROM links")
        updates = []
        for r in rows:
            path, status, candidates = resolve(
                posixpath_dirname(r["src_path"]), r["target"], r["link_kind"]
            )
            values = (path, status, json.dumps(candidates))
            if values != (r["target_resolved_path"], r["status"], r["candidates_json"]):
                updates.append((*values, r["rowid"]))
        if updates:
            with self.db.tx() as c:
                c.executemany(
                    "UPDATE links SET target_resolved_path=?, status=?, candidates_json=? WHERE rowid=?",
                    updates,
                )


def posixpath_dirname(p: str) -> str:
    """POSIX dirname without importing posixpath at call sites."""
    if "/" not in p:
        return ""
    return p.rsplit("/", 1)[0]
