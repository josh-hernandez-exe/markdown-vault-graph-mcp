"""Wikilink extraction: ``[[Page#heading|Display]]`` and embeds ``![[…]]``."""
from __future__ import annotations

from dataclasses import dataclass

from ..regex_lab import EMBED_RE, WIKILINK_RE


@dataclass
class WikiLink:
    target: str
    heading: str | None
    display: str | None
    line: int
    is_embed: bool


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def extract_wikilinks(body_no_code: str) -> list[WikiLink]:
    """Return wikilinks found in the body (with code blocks already stripped)."""
    found: list[WikiLink] = []
    # Embeds first so they don't double-match the inner [[..]] when scanning.
    embed_spans: set[tuple[int, int]] = set()
    for m in EMBED_RE.finditer(body_no_code):
        embed_spans.add((m.start() + 1, m.end()))  # inner [[..]] span
        target = m.group(1).strip()
        heading = (m.group(2) or "").strip() or None
        display = (m.group(3) or "").strip() or None
        if target or heading:
            found.append(
                WikiLink(
                    target=target,
                    heading=heading,
                    display=display,
                    line=_line_of(body_no_code, m.start()),
                    is_embed=True,
                )
            )

    for m in WIKILINK_RE.finditer(body_no_code):
        if (m.start(), m.end()) in embed_spans:
            continue
        target = m.group(1).strip()
        heading = (m.group(2) or "").strip() or None
        display = (m.group(3) or "").strip() or None
        if not target and not heading:
            continue
        found.append(
            WikiLink(
                target=target,
                heading=heading,
                display=display,
                line=_line_of(body_no_code, m.start()),
                is_embed=False,
            )
        )
    return found
