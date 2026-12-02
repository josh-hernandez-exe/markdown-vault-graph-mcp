"""Measure local retrieval on a temporary, entirely synthetic Markdown repository."""

import argparse
import json
import tempfile
from collections.abc import Callable
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Any

from markdown_vault_graph_mcp.config import load_config
from markdown_vault_graph_mcp.db import VaultDB
from markdown_vault_graph_mcp.indexer import Indexer


def _note(i: int, count: int, sections: int) -> str:
    rows = "".join(f"\n## Row {j}\n\nTomato row {j}; water at dawn.\n" for j in range(1, sections))
    return f"# Bed {i}\n\nBasil and mint. #herbs\nNext: [[Bed {(i + 1) % count}]].\n{rows}"


def _median_ms(search: Callable[[], list[Any]]) -> tuple[float, int]:
    samples = []
    hits: list[Any] = []
    for _ in range(10):
        start = perf_counter()
        hits = search()
        samples.append((perf_counter() - start) * 1000)
    return round(median(samples), 3), len(hits)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes", default=10000, type=int)
    parser.add_argument("--sections", default=1, type=int, help="heading sections per note")
    args = parser.parse_args()
    count, sections = args.notes, args.sections
    if count < 2:
        parser.error("--notes must be at least 2")
    if sections < 1:
        parser.error("--sections must be at least 1")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / "garden"
        root.mkdir()
        for i in range(count):
            (root / f"Bed {i}.md").write_text(_note(i, count, sections), encoding="utf-8")
        cfg = load_config(vault_root=root, db_path=Path(work) / "index.sqlite3")
        with VaultDB(cfg.resolved_db_path) as db:
            idx = Indexer(cfg, db)
            cold = idx.full_rebuild()
            warm = idx.full_rebuild()
            search_ms, hits = _median_ms(lambda: db.search("basil", limit=20))
            section_ms, section_hits = _median_ms(lambda: db.search_sections("basil", limit=20))
            stats = db.stats()
            if (
                cold.upserted != count
                or warm.skipped != count
                or hits != min(20, count)
                or section_hits != min(20, count)
                or stats["sections"] != count * sections
            ):
                raise RuntimeError("benchmark correctness check failed")
            print(
                json.dumps(
                    {
                        "notes": count,
                        "sections": stats["sections"],
                        "engine": stats["search_engine"],
                        "cold_seconds": round(cold.elapsed_sec, 3),
                        "warm_seconds": round(warm.elapsed_sec, 3),
                        "median_search_ms": search_ms,
                        "median_section_search_ms": section_ms,
                        "index_mb": round(cfg.resolved_db_path.stat().st_size / 1e6, 1),
                    },
                    indent=2,
                )
            )


if __name__ == "__main__":
    main()
