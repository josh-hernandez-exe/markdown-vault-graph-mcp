"""Offline retrieval eval: cited sections vs whole notes on a synthetic vault.

Reads judgments from tests/fixtures/retrieval_eval.json and prints JSON metrics
per split. Characters are a proxy for the context an agent would read; see
docs/token-economics.md for what this does and does not measure.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from statistics import mean
from typing import Any

from markdown_vault_graph_mcp.config import load_config
from markdown_vault_graph_mcp.db import VaultDB
from markdown_vault_graph_mcp.indexer import Indexer

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures"


def _chars_to_first(sizes: list[int], relevant: list[bool]) -> int | None:
    if True not in relevant:
        return None
    return sum(sizes[: relevant.index(True) + 1])


def evaluate(vault: Path, judgments: dict[str, Any]) -> dict[str, Any]:
    k = judgments["k"]
    with tempfile.TemporaryDirectory() as work:
        cfg = load_config(vault_root=vault, db_path=Path(work) / "index.sqlite3")
        with VaultDB(cfg.resolved_db_path) as db:
            Indexer(cfg, db).full_rebuild()
            note_chars = {r["path"]: r["size"] for r in db.execute("SELECT path, size FROM notes")}
            rows: dict[str, list[dict[str, Any]]] = {}
            for q in judgments["queries"]:
                sections = db.search_sections(q["query"], limit=k)
                notes = db.search(q["query"], limit=k)
                row: dict[str, Any] = {"query": q["query"], "hits": len(sections)}
                if q["split"] != "negative":
                    wanted = {(p, tuple(h)) for p, h in q["relevant"]}
                    wanted_notes = {p for p, _ in wanted}
                    found = [(s["path"], tuple(s["heading_path"])) in wanted for s in sections]
                    section_notes = list(dict.fromkeys(s["path"] for s in sections))
                    note_found = [n["path"] in wanted_notes for n in notes]
                    row |= {
                        "section_recall": sum(found) / len(wanted),
                        "section_rr": 1 / (found.index(True) + 1) if True in found else 0.0,
                        "section_note_recall": len(wanted_notes & set(section_notes))
                        / len(wanted_notes),
                        "note_recall": len(wanted_notes & {n["path"] for n in notes})
                        / len(wanted_notes),
                        "section_chars_to_first": _chars_to_first(
                            [len(s["text"]) for s in sections], found
                        ),
                        "note_chars_to_first": _chars_to_first(
                            [note_chars[n["path"]] for n in notes], note_found
                        ),
                    }
                rows.setdefault(q["split"], []).append(row)
    report: dict[str, Any] = {"k": k, "engine": "fts5" if db.fts5 else "substring", "splits": {}}
    for split, items in rows.items():
        if split == "negative":
            report["splits"][split] = {
                "queries": len(items),
                "max_hits": max(r["hits"] for r in items),
            }
            continue
        paired = [
            r for r in items if None not in (r["section_chars_to_first"], r["note_chars_to_first"])
        ]
        section_chars = sum(r["section_chars_to_first"] for r in paired)
        note_chars_total = sum(r["note_chars_to_first"] for r in paired)
        report["splits"][split] = {
            "queries": len(items),
            "section_recall_at_k": round(mean(r["section_recall"] for r in items), 3),
            "section_mrr": round(mean(r["section_rr"] for r in items), 3),
            "section_note_recall_at_k": round(mean(r["section_note_recall"] for r in items), 3),
            "note_search_recall_at_k": round(mean(r["note_recall"] for r in items), 3),
            "paired_queries": len(paired),
            "section_chars_to_first_relevant": section_chars,
            "note_chars_to_first_relevant": note_chars_total,
            "chars_to_first_relevant_ratio": round(section_chars / note_chars_total, 3)
            if note_chars_total
            else None,
            "misses": [r["query"] for r in items if r["section_rr"] == 0],
        }
    return report


def violations(report: dict[str, Any], judgments: dict[str, Any]) -> list[str]:
    thresholds = judgments["thresholds"]
    problems = []
    for split, m in report["splits"].items():
        if split not in judgments["gated_splits"]:
            continue
        if split == "negative":
            if m["max_hits"] > thresholds["negative_max_hits"]:
                problems.append(f"negative: {m['max_hits']} hits")
            continue
        for key in ("section_recall_at_k", "section_mrr"):
            if m[key] < thresholds[key]:
                problems.append(f"{split}: {key} {m[key]} < {thresholds[key]}")
        if (
            thresholds["note_recall_at_k_not_below_note_search"]
            and m["section_note_recall_at_k"] < m["note_search_recall_at_k"]
        ):
            problems.append(f"{split}: section-derived note recall is below note search")
        ratio = m["chars_to_first_relevant_ratio"]
        if ratio is None or ratio > thresholds["max_chars_to_first_relevant_ratio"]:
            problems.append(f"{split}: chars_to_first_relevant_ratio {ratio}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault", type=Path, default=FIXTURES / "eval_vault")
    parser.add_argument("--judgments", type=Path, default=FIXTURES / "retrieval_eval.json")
    args = parser.parse_args()
    judgments = json.loads(args.judgments.read_text(encoding="utf-8"))
    report = evaluate(args.vault, judgments)
    problems = violations(report, judgments)
    report["violations"] = problems
    print(json.dumps(report, indent=2))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
