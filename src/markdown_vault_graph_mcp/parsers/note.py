"""Note-level parsing: frontmatter, title, tags, body strip."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import frontmatter
from markdown_it import MarkdownIt
from markdown_it.token import Token

from ..regex_lab import (
    BACKTICKS_RE,
    COMMENT_RE,
    H1_RE,
    INLINE_TAG_RE,
    LATEX_BLOCK_RE,
    LATEX_INLINE_RE,
    MDLINK_RE,
    PARAGRAPH_BREAK_RE,
    WIKILINK_RE,
)

_MARKDOWN = MarkdownIt("commonmark")


@dataclass
class ParsedNote:
    title: str | None
    frontmatter: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    body: str = ""
    body_no_code: str = ""
    link_text: str = ""
    parse_error: str | None = None
    # CommonMark block tokens of ``body``; shared so sections need no second parse.
    tokens: list[Token] = field(default_factory=list, repr=False, compare=False)


def _mask(value: str) -> str:
    return "".join("\n" if c == "\n" else " " for c in value)


def _strip_code(body: str, tokens: list[Token]) -> str:
    """Remove fenced code blocks for tag/link extraction.

    Returns the body with fence regions replaced by blank lines of equivalent
    length, preserving line numbers for downstream parsers.
    """
    lines = body.splitlines(keepends=True)
    for token in tokens:
        if token.map and token.type in {"fence", "code_block"}:
            start, end = token.map
            lines[start:end] = [_mask(line) for line in lines[start:end]]
    body = "".join(lines)
    chars = list(body)
    # Pair equal-length runs in linear time, including multiline code spans.
    start = 0
    for end in [*(m.start() for m in PARAGRAPH_BREAK_RE.finditer(body)), len(body)]:
        runs = list(BACKTICKS_RE.finditer(body, start, end))
        following: dict[int, int] = {}
        closing = [-1] * len(runs)
        for i in reversed(range(len(runs))):
            length = runs[i].end() - runs[i].start()
            closing[i] = following.get(length, -1)
            following[length] = i
        i = 0
        while i < len(runs):
            j = closing[i]
            if j != -1:
                a, b = runs[i].start(), runs[j].end()
                chars[a:b] = _mask(body[a:b])
                i = j
            i += 1
        start = end + 1
    return COMMENT_RE.sub(lambda m: _mask(m.group()), "".join(chars))


def _yaml_scalar(value: object) -> str:
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"Unsupported YAML value: {type(value).__name__}")


def parse_note(text: str, *, stem: str) -> ParsedNote:
    """Parse a Markdown note's raw text."""
    text = text.removeprefix("\ufeff")
    body = text
    fm: dict[str, Any] = {}
    error = None
    handler = frontmatter.detect_format(text, frontmatter.handlers)
    if handler:
        try:
            header, content = handler.split(text)
            body = "\n" * (text.count("\n") - content.count("\n")) + content
            metadata = handler.load(header)
            if metadata is not None and not isinstance(metadata, dict):
                raise ValueError("metadata must be a mapping")
            fm = json.loads(json.dumps(metadata or {}, default=_yaml_scalar, allow_nan=False))
        except Exception as exc:  # Handlers raise format-specific parse errors.
            error = f"frontmatter: {exc}"
    tokens = _MARKDOWN.parse(body)
    body_no_code = _strip_code(body, tokens)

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

    link_text = LATEX_BLOCK_RE.sub(lambda m: _mask(m.group()), body_no_code)
    link_text = LATEX_INLINE_RE.sub(lambda m: _mask(m.group()), link_text)
    tag_text = MDLINK_RE.sub(" ", WIKILINK_RE.sub(" ", link_text))
    for m in INLINE_TAG_RE.finditer(tag_text):
        tags.add(m.group(1))

    return ParsedNote(
        title=title,
        frontmatter=fm,
        tags=sorted(tags),
        body=body,
        body_no_code=body_no_code,
        link_text=link_text,
        parse_error=error,
        tokens=tokens,
    )
