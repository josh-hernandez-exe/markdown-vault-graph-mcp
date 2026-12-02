"""Reads the active Obsidian profile (``.obsidian*/``) for hints."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..safety import is_inside_allowed_roots


@dataclass
class ObsidianProfile:
    profile_dir: Path | None = None  # absolute, None if no profile found
    attachment_folder: str | None = None
    new_link_format: str = "shortest"   # shortest | relative | absolute
    use_markdown_links: bool = False
    always_update_links: bool = False
    daily_notes_folder: str | None = None
    daily_notes_format: str | None = None
    templates_folder: str | None = None
    bookmarks: list[dict[str, Any]] = field(default_factory=list)
    enabled_core_plugins: list[str] = field(default_factory=list)


def _read_json(path: Path) -> Any | None:
    if not is_inside_allowed_roots(path, [path.parent]) or not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def load_profile(vault_root: Path, obsidian_dir: str = ".obsidian") -> ObsidianProfile:
    """Load the Obsidian profile metadata; missing files are silently ignored."""
    if not obsidian_dir:
        return ObsidianProfile()
    profile = vault_root / obsidian_dir
    if not is_inside_allowed_roots(profile, [vault_root]) or not profile.is_dir():
        return ObsidianProfile()

    p = ObsidianProfile(profile_dir=profile)

    app = _read_json(profile / "app.json") or {}
    if isinstance(app, dict):
        p.attachment_folder = app.get("attachmentFolderPath") or None
        p.new_link_format = str(app.get("newLinkFormat", "shortest"))
        p.use_markdown_links = bool(app.get("useMarkdownLinks", False))
        p.always_update_links = bool(app.get("alwaysUpdateLinks", False))

    core = _read_json(profile / "core-plugins.json")
    if isinstance(core, list):
        p.enabled_core_plugins = [str(x) for x in core]
    elif isinstance(core, dict):
        # newer obsidian: object of plugin->bool
        p.enabled_core_plugins = sorted(k for k, v in core.items() if v)

    if "daily-notes" in p.enabled_core_plugins:
        dn = _read_json(profile / "daily-notes.json") or {}
        if isinstance(dn, dict):
            p.daily_notes_folder = dn.get("folder") or None
            p.daily_notes_format = dn.get("format") or None

    if "templates" in p.enabled_core_plugins:
        tp = _read_json(profile / "templates.json") or {}
        if isinstance(tp, dict):
            p.templates_folder = tp.get("folder") or None

    if "bookmarks" in p.enabled_core_plugins:
        bm = _read_json(profile / "bookmarks.json") or {}
        if isinstance(bm, dict) and isinstance(bm.get("items"), list):
            p.bookmarks = bm["items"]

    return p


def derived_excludes(profile: ObsidianProfile) -> list[str]:
    """Path-prefix exclusions implied by the profile."""
    out: list[str] = []
    if profile.profile_dir is not None:
        out.append(profile.profile_dir.name + "/")
    if profile.templates_folder:
        out.append(profile.templates_folder.rstrip("/") + "/")
    return out
