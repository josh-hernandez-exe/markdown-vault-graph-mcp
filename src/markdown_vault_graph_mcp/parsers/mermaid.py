"""Mermaid fenced-block extraction."""
from __future__ import annotations

from dataclasses import dataclass

from ..regex_lab import FENCED_CODE_RE


@dataclass
class MermaidBlock:
    block_index: int
    content: str
    line_start: int
    line_end: int


def extract_mermaid(body: str) -> list[MermaidBlock]:
    blocks: list[MermaidBlock] = []
    idx = 0
    for m in FENCED_CODE_RE.finditer(body):
        info = (m.group("info") or "").strip().lower()
        # ``info`` may be ``mermaid`` or ``mermaid title="…"`` etc.
        first = info.split()[0] if info else ""
        if first != "mermaid":
            continue
        content = m.group("body")
        start_line = body.count("\n", 0, m.start()) + 1
        end_line = start_line + m.group(0).count("\n")
        blocks.append(
            MermaidBlock(
                block_index=idx,
                content=content,
                line_start=start_line,
                line_end=end_line,
            )
        )
        idx += 1
    return blocks
