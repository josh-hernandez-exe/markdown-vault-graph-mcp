"""Opt-in local usage ledger.

Each server process appends JSON lines to its own shard file in the per-vault
cache. An entry holds the tool name, outcome, result size, elapsed time and a
minute-resolution UTC timestamp. It never holds arguments, queries, paths or
note text. A write failure disables the ledger without failing the tool call.
"""

from __future__ import annotations

import json
import logging
import os
import re
import stat
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .economics import estimate_tokens

logger = logging.getLogger("markdown_vault_graph_mcp.ledger")

SHARD_MAX_BYTES = 5 * 1024 * 1024
RETENTION_DAYS = 30
MAX_SHARDS = 200
_SHARD_NAME = re.compile(r"^\d{8}T\d{6}Z-\d+\.jsonl$")


def _private_dir(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = os.lstat(path)
    if not stat.S_ISDIR(info.st_mode):
        raise OSError(f"{path} is not a directory")
    if hasattr(os, "getuid"):
        if info.st_uid != os.getuid():
            raise OSError(f"{path} is owned by another user")
        if info.st_mode & 0o077:
            os.chmod(path, 0o700)


def _shards(directory: Path) -> list[os.DirEntry[str]]:
    try:
        entries = list(os.scandir(directory))
    except FileNotFoundError:
        return []
    return sorted(
        (e for e in entries if _SHARD_NAME.match(e.name) and e.is_file(follow_symlinks=False)),
        key=lambda e: e.name,
    )


def _prune(directory: Path) -> None:
    cutoff = time.time() - RETENTION_DAYS * 86400
    shards = _shards(directory)
    for i, entry in enumerate(shards):
        try:
            if entry.stat(follow_symlinks=False).st_mtime < cutoff or i < len(shards) - MAX_SHARDS:
                os.unlink(entry.path)
        except OSError:
            continue


class Ledger:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._lock = threading.Lock()
        self._fd: int | None = None
        self._size = 0
        self._disabled = False

    def record_size(
        self, tool: str, started: float, chars: int, error_type: str | None = None
    ) -> None:
        """Append one entry; ``chars`` is the size of the text result returned to the client."""
        if self._disabled:
            return
        elapsed_ms = (time.perf_counter() - started) * 1000
        entry = {
            "ts": datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ"),
            "tool": tool,
            "ok": error_type is None,
            "error_type": error_type,
            "result_chars": chars,
            "est_tokens": estimate_tokens(chars),
            "elapsed_ms": round(elapsed_ms, 1),
        }
        line = (json.dumps(entry, separators=(",", ":")) + "\n").encode("utf-8")
        with self._lock:
            if self._disabled:
                return
            try:
                if self._fd is None:
                    self._fd = self._open_shard()
                if self._size + len(line) > SHARD_MAX_BYTES:
                    self._disable("shard size limit reached")
                    return
                os.write(self._fd, line)
                self._size += len(line)
            except OSError as exc:
                self._disable(exc.strerror or str(exc))

    def _open_shard(self) -> int:
        _private_dir(self.directory)
        _prune(self.directory)
        name = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{os.getpid()}.jsonl"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        return os.open(self.directory / name, flags, 0o600)

    def _disable(self, reason: str) -> None:
        self._disabled = True
        logger.warning("usage ledger disabled: %s", reason)
        self.close()

    def close(self) -> None:
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass  # Closing is best effort; the ledger never fails a tool call.
            self._fd = None


def summarize(directory: Path) -> dict[str, Any]:
    """Aggregate all shards per tool. Malformed or partial lines are counted and skipped."""
    tools: dict[str, dict[str, Any]] = {}
    skipped = 0
    shard_count = 0
    first = last = None
    for entry in _shards(directory):
        shard_count += 1
        with open(entry.path, "rb") as stream:
            for raw in stream:
                try:
                    row = json.loads(raw)
                    name = str(row["tool"])
                    chars = int(row["result_chars"])
                    elapsed = float(row["elapsed_ms"])
                    ts = str(row["ts"])
                except (ValueError, KeyError, TypeError):
                    skipped += 1
                    continue
                agg = tools.setdefault(
                    name, {"calls": 0, "errors": 0, "result_chars": 0, "elapsed_ms": 0.0}
                )
                agg["calls"] += 1
                agg["errors"] += 0 if row.get("ok") else 1
                agg["result_chars"] += chars
                agg["elapsed_ms"] += elapsed
                first = ts if first is None or ts < first else first
                last = ts if last is None or ts > last else last
    for agg in tools.values():
        agg["mean_result_chars"] = round(agg["result_chars"] / agg["calls"])
        agg["est_tokens"] = estimate_tokens(agg["result_chars"])
        agg["mean_elapsed_ms"] = round(agg.pop("elapsed_ms") / agg["calls"], 1)
    total = sum(a["result_chars"] for a in tools.values())
    return {
        "directory": str(directory),
        "unit": "characters of the JSON text result; est_tokens is an estimate",
        "shards": shard_count,
        "first": first,
        "last": last,
        "calls": sum(a["calls"] for a in tools.values()),
        "result_chars": total,
        "est_tokens": estimate_tokens(total),
        "skipped_lines": skipped,
        "tools": dict(sorted(tools.items())),
    }
