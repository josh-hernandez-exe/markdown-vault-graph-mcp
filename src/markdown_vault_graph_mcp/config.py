"""Configuration loading and resolution.

Layers (last-wins):

1. Built-in defaults from ``resources/default_config.toml``.
2. ``obsidian-graph-mcp.toml`` at the vault root (or path passed via ``--config``).
3. Environment variables prefixed ``OBSIDIAN_GRAPH_``.
4. CLI flags.
"""

from __future__ import annotations

import hashlib
import os
import tomllib
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

import platformdirs

APP_NAME = "obsidian-graph-mcp"
ENV_PREFIX = "OBSIDIAN_GRAPH_"


@dataclass
class VaultSection:
    root: Path = field(default_factory=lambda: Path("."))
    obsidian_dir: str = ".obsidian"
    extra_roots: list[Path] = field(default_factory=list)


@dataclass
class IndexSection:
    db_path: Path | None = None
    max_file_bytes: int = 5_000_000


@dataclass
class DatesSection:
    filename_format: str = "%Y-%m-%d"
    path_glob: str = "*"
    frontmatter_key: str = "date"


@dataclass
class ExcludeSection:
    prefixes: list[str] = field(default_factory=list)
    globs: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)


@dataclass
class FeaturesSection:
    parse_wikilinks: bool = True
    parse_md_links: bool = True
    parse_mermaid: bool = True
    parse_latex: bool = True
    cache_image_meta: bool = False


@dataclass
class LinksSection:
    index_extern_file: bool = False
    index_urls: bool = False


@dataclass
class NetworkSection:
    allow_url_fetch: bool = False
    allowed_url_hosts: list[str] = field(default_factory=list)
    fetch_timeout_sec: float = 10.0
    fetch_max_bytes: int = 2_000_000
    fetch_user_agent: str = "obsidian-graph-mcp/0.1"


@dataclass
class ServerSection:
    tools: list[str] = field(default_factory=lambda: ["*"])


@dataclass
class Config:
    vault: VaultSection = field(default_factory=VaultSection)
    index: IndexSection = field(default_factory=IndexSection)
    exclude: ExcludeSection = field(default_factory=ExcludeSection)
    features: FeaturesSection = field(default_factory=FeaturesSection)
    links: LinksSection = field(default_factory=LinksSection)
    network: NetworkSection = field(default_factory=NetworkSection)
    config_path: Path | None = None
    profile: str = "obsidian"
    dates: DatesSection = field(default_factory=DatesSection)
    folder_notes: list[str] = field(default_factory=list)
    id_prefix: bool = False
    server: ServerSection = field(default_factory=ServerSection)
    # Only the CLI or environment can enable the ledger, never a vault TOML.
    ledger: bool = False

    @property
    def allowed_roots(self) -> list[Path]:
        return [self.vault.root, *self.vault.extra_roots]

    @property
    def cache_dir(self) -> Path:
        """Per-vault directory in the user cache, keyed by the resolved vault root."""
        identity = os.path.normcase(str(self.vault.root.resolve()))
        key = hashlib.sha256(os.fsencode(identity)).hexdigest()
        return (Path(platformdirs.user_cache_dir(APP_NAME)) / key).resolve()

    @property
    def resolved_db_path(self) -> Path:
        if self.index.db_path:
            path = self.index.db_path.expanduser().resolve()
        else:
            path = self.cache_dir / "index.sqlite3"
        if path.is_relative_to(self.vault.root.resolve()):
            raise ValueError("The index path is inside this vault. Set --db to a path outside it.")
        return path

    @property
    def ledger_dir(self) -> Path:
        path = self.cache_dir / "ledger"
        if any(path.is_relative_to(r.resolve()) for r in self.allowed_roots):
            raise ValueError("The ledger directory is inside a readable note root.")
        return path


# --------------------------------------------------------------------------- #
# Loading                                                                     #
# --------------------------------------------------------------------------- #


def _load_default_toml() -> dict[str, Any]:
    raw = (
        resources.files("markdown_vault_graph_mcp.resources")
        .joinpath("default_config.toml")
        .read_text(encoding="utf-8")
    )
    return tomllib.loads(raw)


def _read_toml_file(path: Path) -> dict[str, Any]:
    with path.open("rb") as fh:
        return tomllib.load(fh)


def _deep_merge(dst: dict[str, Any], src: dict[str, Any]) -> dict[str, Any]:
    for k, v in src.items():
        if k in dst and isinstance(dst[k], dict) and isinstance(v, dict):
            _deep_merge(dst[k], v)
        else:
            dst[k] = v
    return dst


def _coerce_bool(val: str) -> bool:
    return val.strip().lower() in {"1", "true", "yes", "on"}


# Env var → (section, key, caster)
_ENV_MAP: dict[str, tuple[str, str, Any]] = {
    "VAULT_ROOT": ("vault", "root", str),
    "OBSIDIAN_DIR": ("vault", "obsidian_dir", str),
    "DB_PATH": ("index", "db_path", str),
    "ALLOW_URL_FETCH": ("network", "allow_url_fetch", _coerce_bool),
    "INDEX_URLS": ("links", "index_urls", _coerce_bool),
    "INDEX_EXTERN_FILE": ("links", "index_extern_file", _coerce_bool),
    "CACHE_IMAGE_META": ("features", "cache_image_meta", _coerce_bool),
    "TOOLS": ("server", "tools", lambda v: [t.strip() for t in v.split(",") if t.strip()]),
}


def _apply_env(data: dict[str, Any]) -> None:
    for env_name, (section, key, caster) in _ENV_MAP.items():
        full = ENV_PREFIX + env_name
        if full in os.environ:
            data.setdefault(section, {})[key] = caster(os.environ[full])


def _detect_vault_root(start: Path) -> Path:
    cur = start.resolve()
    for parent in [cur, *cur.parents]:
        if any(
            (parent / marker).exists()
            for marker in ("obsidian-graph-mcp.toml", ".obsidian", ".git")
        ):
            return parent
    return cur


def load_config(
    *,
    config_path: Path | None = None,
    vault_root: Path | None = None,
    db_path: Path | None = None,
    ledger: bool | None = None,
) -> Config:
    """Load and merge configuration from all layers, then build a :class:`Config`."""
    data = _load_default_toml()

    env_root = os.getenv(ENV_PREFIX + "VAULT_ROOT")
    root = vault_root or (Path(env_root) if env_root else _detect_vault_root(Path.cwd()))
    candidate = root / "obsidian-graph-mcp.toml"
    resolved_config_path = config_path or (candidate if candidate.is_file() else None)
    if resolved_config_path:
        _deep_merge(data, _read_toml_file(resolved_config_path))
    else:
        data["vault"]["root"] = str(root.resolve())

    _apply_env(data)

    # CLI overrides
    if vault_root is not None:
        data.setdefault("vault", {})["root"] = str(vault_root.resolve())
    elif env_root:
        data["vault"]["root"] = str(Path(env_root).resolve())
    if db_path is not None:
        data.setdefault("index", {})["db_path"] = str(db_path)

    cfg = _build_config(data, resolved_config_path)
    if ledger is None:
        ledger = _coerce_bool(os.getenv(ENV_PREFIX + "LEDGER", ""))
    cfg.ledger = ledger
    return cfg


def _build_config(data: dict[str, Any], config_path: Path | None) -> Config:
    v = data.get("vault", {})
    base_dir = config_path.parent if config_path else Path.cwd()
    raw_root = v.get("root", ".")
    vault_root = Path(raw_root)
    if not vault_root.is_absolute():
        vault_root = (base_dir / vault_root).resolve()
    else:
        vault_root = vault_root.resolve()

    obsidian_dir = v.get("obsidian_dir", ".obsidian")

    profile = data.get("profile", "auto")
    if profile == "auto":
        if obsidian_dir and (vault_root / obsidian_dir).is_dir():
            profile = "obsidian"
        elif (vault_root / "mkdocs.yml").is_file() or any(vault_root.glob("docusaurus.config.*")):
            profile = "docs"
        else:
            profile = "plain"
    presets = data["profiles"]
    if profile not in presets:
        raise ValueError(f"Unknown Markdown profile: {profile!r}")
    preset = presets[profile]

    extra_roots = []
    for r in v.get("extra_roots", []):
        p = Path(r).expanduser()
        if not p.is_absolute():
            p = (base_dir / p).resolve()
        else:
            p = p.resolve()
        extra_roots.append(p)

    vault_section = VaultSection(
        root=vault_root,
        obsidian_dir=obsidian_dir if preset.get("obsidian_settings") else "",
        extra_roots=extra_roots,
    )

    ix = data.get("index", {})
    db_raw = ix.get("db_path", "") or ""
    db_path: Path | None = None
    if db_raw:
        # support ${vault} placeholder
        db_raw_expanded = db_raw.replace("${vault}", str(vault_root))
        dbp = Path(db_raw_expanded).expanduser()
        if not dbp.is_absolute():
            dbp = (base_dir / dbp).resolve()
        db_path = dbp
    index_section = IndexSection(
        db_path=db_path, max_file_bytes=int(ix.get("max_file_bytes", 5_000_000))
    )
    if index_section.max_file_bytes <= 0:
        raise ValueError("index.max_file_bytes must be positive")

    ex = data.get("exclude", {})
    exclude_section = ExcludeSection(
        prefixes=list(ex.get("prefixes", [])),
        globs=list(ex.get("globs", [])),
        files=list(ex.get("files", [])),
    )

    fe = data.get("features", {})
    features_section = FeaturesSection(
        parse_wikilinks=bool(fe.get("parse_wikilinks", preset["wikilinks"])),
        parse_md_links=bool(fe.get("parse_md_links", True)),
        parse_mermaid=bool(fe.get("parse_mermaid", True)),
        parse_latex=bool(fe.get("parse_latex", True)),
        cache_image_meta=bool(fe.get("cache_image_meta", False)),
    )

    lk = data.get("links", {})
    links_section = LinksSection(
        index_extern_file=bool(lk.get("index_extern_file", False)),
        index_urls=bool(lk.get("index_urls", False)),
    )

    nw = data.get("network", {})
    network_section = NetworkSection(
        allow_url_fetch=bool(nw.get("allow_url_fetch", False)),
        allowed_url_hosts=list(nw.get("allowed_url_hosts", [])),
        fetch_timeout_sec=float(nw.get("fetch_timeout_sec", 10)),
        fetch_max_bytes=int(nw.get("fetch_max_bytes", 2_000_000)),
        fetch_user_agent=str(nw.get("fetch_user_agent", "obsidian-graph-mcp/0.1")),
    )

    sv = data.get("server", {})
    if "ledger" in sv or "ledger" in data:
        raise ValueError(
            "The usage ledger cannot be enabled from TOML; use serve --ledger "
            f"or {ENV_PREFIX}LEDGER=1."
        )
    tools = sv.get("tools", ["*"])
    if not isinstance(tools, list) or not all(isinstance(t, str) for t in tools) or not tools:
        raise ValueError('server.tools must be a non-empty list of tool names or ["*"]')

    return Config(
        vault=vault_section,
        index=index_section,
        exclude=exclude_section,
        features=features_section,
        links=links_section,
        network=network_section,
        config_path=config_path,
        profile=profile,
        dates=DatesSection(**data.get("dates", {})),
        folder_notes=list(preset.get("folder_notes", [])),
        id_prefix=preset.get("id_prefix", False),
        server=ServerSection(tools=list(tools)),
    )
