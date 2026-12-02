"""Command-line interface."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sqlite3
import sys
import tempfile
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

from .config import ENV_PREFIX, Config, IndexSection, ServerSection, VaultSection, load_config
from .db import VaultDB, has_fts5
from .indexer import Indexer


def _setup_logging() -> None:
    level_name = os.environ.get(f"{ENV_PREFIX}LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-5s %(name)s: %(message)s",
        stream=sys.stderr,
    )


def _load(args: argparse.Namespace) -> Config:
    return load_config(
        config_path=Path(args.config).resolve() if args.config else None,
        vault_root=Path(args.vault).resolve() if args.vault else None,
        db_path=Path(args.db).resolve() if args.db else None,
        ledger=True if getattr(args, "ledger", False) else None,
    )


def cmd_serve(args: argparse.Namespace) -> int:
    cfg = _load(args)
    from .server import serve

    serve(cfg)
    return 0


def cmd_reindex(args: argparse.Namespace) -> int:
    cfg = _load(args)
    with VaultDB(cfg.resolved_db_path) as db:
        idx = Indexer(cfg, db)
        result = idx.full_rebuild(force=True)
        print(
            json.dumps(
                {
                    "scanned": result.scanned,
                    "upserted": result.upserted,
                    "deleted": result.deleted,
                    "skipped": result.skipped,
                    "errors": result.errors,
                    "elapsed_sec": round(result.elapsed_sec, 3),
                },
                indent=2,
            )
        )
    return 1 if result.errors else 0


def cmd_stats(args: argparse.Namespace) -> int:
    cfg = _load(args)
    with VaultDB(cfg.resolved_db_path) as db:
        print(json.dumps(db.stats(), indent=2))
    return 0


def _tool_definitions(tools: list[str] | None = None) -> tuple[list[dict[str, Any]], str | None]:
    """Build the server against an empty temporary vault, never a real vault or its config."""
    from .server import build_server

    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        vault = root / "notes"
        vault.mkdir()
        cfg = Config(
            vault=VaultSection(root=vault),
            index=IndexSection(db_path=root / "index.sqlite3"),
            server=ServerSection(tools=tools or ["*"]),
        )
        server, db, _, _ = build_server(cfg)
        try:
            listed = sorted(asyncio.run(server.list_tools()), key=lambda t: t.name)
            return [t.model_dump(by_alias=True, exclude_none=True) for t in listed], (
                server.instructions
            )
        finally:
            db.close()


def cmd_tools(args: argparse.Namespace) -> int:
    """Export the wire schemas without opening any real vault or its config."""
    print(json.dumps(_tool_definitions()[0], indent=2))
    return 0


def cmd_footprint(args: argparse.Namespace) -> int:
    """Measure tools/list size, optionally for an allow-list, and check a budget file."""
    from .economics import check_budget, footprint

    names = [t.strip() for t in args.tools.split(",") if t.strip()] if args.tools else None
    try:
        report = footprint(*_tool_definitions(names))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    problems = (
        check_budget(report, json.loads(Path(args.check).read_text(encoding="utf-8")))
        if args.check
        else []
    )
    if not args.per_tool:
        report.pop("tools")
    print(json.dumps(report, indent=2))
    for problem in problems:
        print(f"budget: {problem}", file=sys.stderr)
    return 1 if problems else 0


def cmd_ledger(args: argparse.Namespace) -> int:
    from .ledger import summarize

    cfg = _load(args)
    print(json.dumps(summarize(cfg.ledger_dir), indent=2))
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    cfg = _load(args)
    with VaultDB(cfg.resolved_db_path) as db:
        search = db.search_sections if args.sections else db.search
        try:
            rows: Any = search(
                args.query, args.limit, args.offset, args.mode, args.path_prefix, args.tag
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        print(json.dumps(rows, indent=2))
    return 0


def cmd_resolve(args: argparse.Namespace) -> int:
    cfg = _load(args)
    with VaultDB(cfg.resolved_db_path) as db:
        path, candidates = db.resolve_ref(args.ref)
        print(json.dumps({"path": path, "candidates": candidates}, indent=2))
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    checks: list[tuple[str, bool, str]] = []
    checks.append(("python>=3.11", sys.version_info >= (3, 11), sys.version.split()[0]))
    checks.append(
        ("sqlite>=3.24.0", sqlite3.sqlite_version_info >= (3, 24, 0), sqlite3.sqlite_version)
    )
    try:
        with closing(sqlite3.connect(":memory:")) as c:
            available = has_fts5(c)
            c.execute("SELECT json_type('1'), json_extract('1', '$')").fetchone()
        checks.append(("sqlite JSON", True, "ok"))
        checks.append(
            (
                "search engine",
                True,
                f"SQLite {sqlite3.sqlite_version}: "
                + ("FTS5" if available else "substring fallback (no FTS5)"),
            )
        )
    except sqlite3.Error as exc:
        checks.append(("sqlite capabilities", False, str(exc)))
    try:
        import watchdog  # noqa: F401

        checks.append(("watchdog", True, "ok"))
    except ImportError as exc:
        checks.append(("watchdog", False, repr(exc)))
    cfg = _load(args)
    checks.append(("vault exists", cfg.vault.root.is_dir(), str(cfg.vault.root)))
    checks.append(("profile", True, cfg.profile))
    db_parent = cfg.resolved_db_path.parent
    existing = next(p for p in (db_parent, *db_parent.parents) if p.exists())
    can_write = existing.is_dir() and os.access(existing, os.W_OK)
    if cfg.resolved_db_path.exists():
        can_write = (
            can_write
            and cfg.resolved_db_path.is_file()
            and os.access(cfg.resolved_db_path, os.W_OK)
        )
    checks.append(("db writable", bool(can_write), str(cfg.resolved_db_path)))
    print(json.dumps([{"check": n, "ok": ok, "detail": d} for n, ok, d in checks], indent=2))
    return 0 if all(ok for _, ok, _ in checks) else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="obsidian-graph-mcp",
        description="Local MCP server for a Markdown repository.",
    )
    p.add_argument("--vault", help="Path to the vault root.")
    p.add_argument("--config", help="Path to a TOML config file.")
    p.add_argument("--db", help="Path to the SQLite index file.")
    sub = p.add_subparsers(dest="cmd", required=True)

    serve = sub.add_parser("serve", help="Run the stdio MCP server.")
    serve.add_argument(
        "--ledger",
        action="store_true",
        help="Record tool names and result sizes (never arguments or content) in the user cache.",
    )
    serve.set_defaults(func=cmd_serve)
    sub.add_parser("reindex", help="Full rebuild of the index.").set_defaults(func=cmd_reindex)
    sub.add_parser("stats", help="Print index statistics.").set_defaults(func=cmd_stats)
    sub.add_parser("tools", help="Print MCP tool definitions and schemas as JSON.").set_defaults(
        func=cmd_tools
    )

    s = sub.add_parser("search", help="Run an FTS query.")
    s.add_argument("query")
    s.add_argument("--limit", type=int, default=20)
    s.add_argument("--offset", type=int, default=0)
    s.add_argument("--mode", choices=("simple", "fts"), default="simple")
    s.add_argument("--path-prefix", default="")
    s.add_argument("--tag")
    s.add_argument(
        "--sections", action="store_true", help="Rank heading sections with line citations."
    )
    s.set_defaults(func=cmd_search)

    fp = sub.add_parser("footprint", help="Measure MCP tool-definition size (estimate).")
    fp.add_argument("--tools", help="Comma-separated allow-list to measure instead of all tools.")
    fp.add_argument("--check", metavar="BUDGET_JSON", help="Exit 1 if a budget is exceeded.")
    fp.add_argument("--per-tool", action="store_true", help="Include one row per tool.")
    fp.set_defaults(func=cmd_footprint)

    sub.add_parser("ledger", help="Summarize the opt-in usage ledger for this vault.").set_defaults(
        func=cmd_ledger
    )

    r = sub.add_parser("resolve", help="Resolve a note reference to a path.")
    r.add_argument("ref")
    r.set_defaults(func=cmd_resolve)

    doctor = sub.add_parser("doctor", help="Sanity-check the environment.")
    doctor.add_argument("--json", action="store_true", help="Emit JSON (also the default).")
    doctor.set_defaults(func=cmd_doctor)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    _setup_logging()
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
