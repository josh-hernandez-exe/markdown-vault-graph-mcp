"""LaTeX equation extraction (inline ``$..$`` and block ``$$..$$``)."""
from __future__ import annotations

from dataclasses import dataclass

from ..regex_lab import LATEX_BLOCK_RE, LATEX_INLINE_RE


@dataclass
class LatexBlock:
    block_index: int
    content: str
    kind: str   # inline | block
    line: int


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def extract_latex(body_no_code: str) -> list[LatexBlock]:
    """Extract LaTeX equations from a code-stripped body.

    Block (``$$..$$``) matches are extracted first and their spans excluded
    from inline ``$..$`` scanning.
    """
    blocks: list[LatexBlock] = []
    block_spans: list[tuple[int, int]] = []
    idx = 0
    for m in LATEX_BLOCK_RE.finditer(body_no_code):
        block_spans.append((m.start(), m.end()))
        blocks.append(
            LatexBlock(
                block_index=idx,
                content=m.group(1).strip(),
                kind="block",
                line=_line_of(body_no_code, m.start()),
            )
        )
        idx += 1

    def in_block(pos: int) -> bool:
        for a, b in block_spans:
            if a <= pos < b:
                return True
        return False

    for m in LATEX_INLINE_RE.finditer(body_no_code):
        if in_block(m.start()):
            continue
        blocks.append(
            LatexBlock(
                block_index=idx,
                content=m.group(1).strip(),
                kind="inline",
                line=_line_of(body_no_code, m.start()),
            )
        )
        idx += 1
    return blocks
