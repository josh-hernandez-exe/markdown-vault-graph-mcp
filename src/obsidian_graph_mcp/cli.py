"""Command-line interface."""
from __future__ import annotations

import argparse
import json
import logging
import os
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path

from .config import ENV_PREFIX, Config, load_config
from .db import VaultDB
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
        result = idx.full_rebuild()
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
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    cfg = _load(args)
    with VaultDB(cfg.resolved_db_path) as db:
        print(json.dumps(db.stats(), indent=2))
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    cfg = _load(args)
    with VaultDB(cfg.resolved_db_path) as db:
        rows = db.execute(
            """
            SELECT n.path, n.title, bm25(notes_fts) AS score,
                   snippet(notes_fts, 2, '[', ']', '…', 12) AS snippet
              FROM notes_fts JOIN notes n ON n.path = notes_fts.path
             WHERE notes_fts MATCH ?
             ORDER BY score
             LIMIT ?
            """,
            (args.query, max(1, int(args.limit))),
        )
        print(json.dumps([dict(r) for r in rows], indent=2))
    return 0


def cmd_resolve(args: argparse.Namespace) -> int:
    cfg = _load(args)
    with VaultDB(cfg.resolved_db_path) as db:
        path, candidates = db.resolve_ref(args.ref)
        print(json.dumps({"path": path, "candidates": candidates}, indent=2))
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    checks: list[tuple[str, bool, str]] = []
    checks.append(("python>=3.10", sys.version_info >= (3, 10), sys.version.split()[0]))
    try:
        c = sqlite3.connect(":memory:")
        c.execute("CREATE VIRTUAL TABLE t USING fts5(x, tokenize='porter unicode61')")
        c.close()
        checks.append(("sqlite FTS5", True, sqlite3.sqlite_version))
    except Exception as exc:  # noqa: BLE001
        checks.append(("sqlite FTS5", False, repr(exc)))
    try:
        import watchdog  # noqa: F401

        checks.append(("watchdog", True, "ok"))
    except ImportError as exc:
        checks.append(("watchdog", False, repr(exc)))
    cfg = _load(args)
    checks.append(("vault exists", cfg.vault.root.is_dir(), str(cfg.vault.root)))
    if cfg.vault.obsidian_dir:
        checks.append(
            (
                "obsidian profile",
                (cfg.vault.root / cfg.vault.obsidian_dir).is_dir(),
                str(cfg.vault.root / cfg.vault.obsidian_dir),
            )
        )
    db_parent = cfg.resolved_db_path.parent
    can_write = os.access(str(db_parent), os.W_OK) or not db_parent.exists()
    checks.append(("db writable", bool(can_write), str(cfg.resolved_db_path)))
    print(json.dumps([{"check": n, "ok": ok, "detail": d} for n, ok, d in checks], indent=2))
    return 0 if all(ok for _, ok, _ in checks) else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="obsidian-graph-mcp",
        description="Local MCP server for an Obsidian vault.",
    )
    p.add_argument("--vault", help="Path to the vault root.")
    p.add_argument("--config", help="Path to a TOML config file.")
    p.add_argument("--db", help="Path to the SQLite index file.")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("serve", help="Run the stdio MCP server.").set_defaults(func=cmd_serve)
    sub.add_parser("reindex", help="Full rebuild of the index.").set_defaults(func=cmd_reindex)
    sub.add_parser("stats", help="Print index statistics.").set_defaults(func=cmd_stats)

    s = sub.add_parser("search", help="Run an FTS query.")
    s.add_argument("query")
    s.add_argument("--limit", type=int, default=20)
    s.set_defaults(func=cmd_search)

    r = sub.add_parser("resolve", help="Resolve a note reference to a path.")
    r.add_argument("ref")
    r.set_defaults(func=cmd_resolve)

    sub.add_parser("doctor", help="Sanity-check the environment.").set_defaults(func=cmd_doctor)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    _setup_logging()
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
