"""Note-level parsing: frontmatter, title, tags, body strip."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import frontmatter

from ..regex_lab import FENCED_CODE_RE, H1_RE, INLINE_TAG_RE


@dataclass
class ParsedNote:
    title: str | None
    frontmatter: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    body: str = ""
    body_no_code: str = ""
    parse_error: str | None = None


def _strip_code(body: str) -> str:
    """Remove fenced code blocks for tag/link extraction.

    Returns the body with fence regions replaced by blank lines of equivalent
    length, preserving line numbers for downstream parsers.
    """
    out_parts: list[str] = []
    pos = 0
    for m in FENCED_CODE_RE.finditer(body):
        out_parts.append(body[pos : m.start()])
        # Replace fenced block with same number of newlines to preserve lines.
        chunk = body[m.start() : m.end()]
        out_parts.append("\n" * chunk.count("\n"))
        pos = m.end()
    out_parts.append(body[pos:])
    return "".join(out_parts)


def parse_note(text: str, *, stem: str) -> ParsedNote:
    """Parse a Markdown note's raw text."""
    try:
        post = frontmatter.loads(text)
    except Exception as exc:  # frontmatter parse error
        return ParsedNote(
            title=stem,
            frontmatter={},
            tags=[],
            body=text,
            body_no_code=_strip_code(text),
            parse_error=f"frontmatter: {exc}",
        )

    fm = dict(post.metadata or {})
    body = post.content or ""
    body_no_code = _strip_code(body)

    # Title: explicit frontmatter "title" wins; else first H1; else stem.
    title: str | None = None
    if "title" in fm and isinstance(fm["title"], str) and fm["title"].strip():
        title = fm["title"].strip()
    else:
        m = H1_RE.search(body_no_code)
        if m:
            title = m.group(1).strip()
        else:
            title = stem

    # Tags: frontmatter "tags" (str or list) + inline #tag (outside code).
    tags: set[str] = set()
    raw_fm_tags = fm.get("tags")
    if isinstance(raw_fm_tags, str):
        for t in raw_fm_tags.replace(",", " ").split():
            tags.add(t.lstrip("#"))
    elif isinstance(raw_fm_tags, list):
        for t in raw_fm_tags:
            if isinstance(t, str) and t.strip():
                tags.add(t.lstrip("#"))

    for m in INLINE_TAG_RE.finditer(body_no_code):
        tags.add(m.group(1))

    return ParsedNote(
        title=title,
        frontmatter=fm,
        tags=sorted(tags),
        body=body,
        body_no_code=body_no_code,
    )
