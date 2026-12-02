"""Split a note body into heading-delimited sections with source line ranges."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from .note import ParsedNote


@dataclass(frozen=True)
class Section:
    ordinal: int
    heading: str | None
    level: int
    heading_path: tuple[str, ...]
    line_start: int
    line_end: int
    text: str

    @property
    def version(self) -> str:
        """Short content hash used to detect stale citations."""
        return section_version(self.text)


def section_version(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def split_sections(note: ParsedNote) -> list[Section]:
    """Return non-blank sections; line numbers are 1-based and inclusive.

    Only top-level ATX/setext headings start a section. Headings in code,
    comments, block quotes or lists stay inside the enclosing section.
    """
    lines = note.body.split("\n")
    masked = note.body_no_code.split("\n")
    tokens = note.tokens
    starts: list[tuple[int, int, str]] = []
    for i, token in enumerate(tokens):
        if token.type != "heading_open" or token.level != 0 or token.map is None:
            continue
        first, last = token.map
        if not any(line.strip() for line in masked[first:last]):
            continue
        starts.append((first, int(token.tag[1]), " ".join(tokens[i + 1].content.split())))

    spans: list[tuple[int, int, int, str | None]] = []
    if not starts or starts[0][0] > 0:
        spans.append((0, starts[0][0] if starts else len(lines), 0, None))
    for n, (start, level, text) in enumerate(starts):
        end = starts[n + 1][0] if n + 1 < len(starts) else len(lines)
        spans.append((start, end, level, text))

    sections: list[Section] = []
    stack: list[tuple[int, str]] = []
    for first, end, level, heading in spans:
        if heading is not None:
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, heading))
        while first < end and not lines[first].strip():
            first += 1
        while end > first and not lines[end - 1].strip():
            end -= 1
        if first == end:
            continue
        sections.append(
            Section(
                ordinal=len(sections),
                heading=heading,
                level=level,
                heading_path=tuple(h for _, h in stack) if heading is not None else (),
                line_start=first + 1,
                line_end=end,
                text="\n".join(lines[first:end]),
            )
        )
    return sections
