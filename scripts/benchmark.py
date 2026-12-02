"""Measure local retrieval on a temporary, entirely synthetic Markdown repository."""

import argparse
import json
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter

from markdown_vault_graph_mcp.config import load_config
from markdown_vault_graph_mcp.db import VaultDB
from markdown_vault_graph_mcp.indexer import Indexer


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes", default=10000, type=int)
    count = parser.parse_args().notes
    if count < 2:
        parser.error("--notes must be at least 2")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / "garden"
        root.mkdir()
        for i in range(count):
            (root / f"Bed {i}.md").write_text(
                f"# Bed {i}\n\nBasil and mint. #herbs\nNext: [[Bed {(i + 1) % count}]].\n",
                encoding="utf-8",
            )
        cfg = load_config(vault_root=root, db_path=Path(work) / "index.sqlite3")
        with VaultDB(cfg.resolved_db_path) as db:
            idx = Indexer(cfg, db)
            cold = idx.full_rebuild()
            warm = idx.full_rebuild()
            samples = []
            for _ in range(10):
                start = perf_counter()
                hits = db.search("basil", limit=20)
                samples.append((perf_counter() - start) * 1000)
            if cold.upserted != count or warm.skipped != count or len(hits) != min(20, count):
                raise RuntimeError("benchmark correctness check failed")
            print(
                json.dumps(
                    {
                        "notes": count,
                        "engine": db.stats()["search_engine"],
                        "cold_seconds": round(cold.elapsed_sec, 3),
                        "warm_seconds": round(warm.elapsed_sec, 3),
                        "median_search_ms": round(median(samples), 3),
                    },
                    indent=2,
                )
            )


if __name__ == "__main__":
    main()
