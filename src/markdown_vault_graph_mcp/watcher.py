"""Watchdog file observer with debounced incremental updates."""
from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

logger = logging.getLogger("markdown_vault_graph_mcp.watcher")

DEBOUNCE_SEC = 0.5


class _Debounced(FileSystemEventHandler):
    def __init__(self, callback: Callable[[Path], None]) -> None:
        self._callback = callback
        self._pending: dict[Path, float] = {}
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None

    def _schedule(self) -> None:
        if self._timer and self._timer.is_alive():
            return
        self._timer = threading.Timer(DEBOUNCE_SEC, self._flush)
        self._timer.daemon = True
        self._timer.start()

    def _flush(self) -> None:
        with self._lock:
            now = time.time()
            ready = [
                p for p, t in self._pending.items() if now - t >= DEBOUNCE_SEC - 0.05
            ]
            for p in ready:
                self._pending.pop(p, None)
        for p in ready:
            try:
                self._callback(p)
            except Exception:
                logger.exception("watcher callback failed for %s", p)
        with self._lock:
            self._timer = None
            if self._pending:
                self._schedule()

    def close(self) -> None:
        with self._lock:
            self._pending.clear()
            timer = self._timer
            if timer:
                timer.cancel()
        if timer:
            timer.join()

    def _queue(self, path: str | bytes) -> None:
        p = Path(os.fsdecode(path))
        if p.suffix.lower() not in {".md", ".markdown"}:
            return
        with self._lock:
            self._pending[p] = time.time()
            self._schedule()

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._queue(event.src_path)

    def on_modified(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._queue(event.src_path)

    def on_deleted(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._queue(event.src_path)

    def on_moved(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._queue(event.src_path)
            dest = getattr(event, "dest_path", None)
            if dest:
                self._queue(dest)


class VaultWatcher:
    def __init__(self, root: Path, on_change: Callable[[Path], None]) -> None:
        self.root = root
        self._observer = Observer()
        self._handler = _Debounced(on_change)

    def start(self) -> None:
        self._observer.schedule(self._handler, str(self.root), recursive=True)
        self._observer.start()
        logger.info("watching %s", self.root)

    def stop(self) -> None:
        self._observer.stop()
        self._observer.join(timeout=5)
        self._handler.close()
