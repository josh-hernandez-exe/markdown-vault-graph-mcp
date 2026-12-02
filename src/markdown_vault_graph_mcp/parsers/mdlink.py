"""Standard Markdown link parsing + classification."""
from __future__ import annotations

import posixpath
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from ..regex_lab import MDLINK_RE, URL_SCHEME_RE


@dataclass
class MdLink:
    display: str
    raw_target: str
    heading: str | None
    line: int
    # Classification (filled in by classify())
    target_class: str = ""   # vault | extern_file | url
    link_kind: str = ""      # md_vault | md_extern | url
    resolved_path: str | None = None  # vault-relative POSIX or absolute or None


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def extract_mdlinks(body_no_code: str) -> list[MdLink]:
    out: list[MdLink] = []
    for m in MDLINK_RE.finditer(body_no_code):
        display = m.group(1)
        raw_target = m.group(2)
        heading = m.group(3) or None
        if raw_target.startswith("<") and raw_target.endswith(">"):
            raw_target, sep, anchor = raw_target[1:-1].partition("#")
            if sep:
                heading = anchor
        if raw_target.startswith("#"):  # pure in-page anchor
            continue
        out.append(
            MdLink(
                display=display,
                raw_target=raw_target,
                heading=heading,
                line=_line_of(body_no_code, m.start()),
            )
        )
    return out


def classify_mdlink(
    link: MdLink,
    *,
    src_dir_vault_rel: str,
    vault_root: Path,
    extra_roots: list[Path],
) -> MdLink:
    """Classify a link in-place and return it.

    ``src_dir_vault_rel`` is the POSIX directory of the source note relative
    to the vault root (``""`` for top-level notes).
    """
    raw = link.raw_target
    # 1. URL?
    if URL_SCHEME_RE.match(raw):
        scheme = raw.split(":", 1)[0].lower()
        if scheme == "file":
            # Strip RFC-8089 file:// prefix and continue as a path.
            stripped = raw[len("file:") :]
            if stripped.startswith("//"):
                # file://host/path -> drop host
                stripped = stripped[2:]
                if "/" in stripped:
                    stripped = stripped[stripped.index("/") :]
            raw = urllib.parse.unquote(stripped)
            # Fall through to path classification.
        else:
            link.target_class = "url"
            link.link_kind = "url"
            link.resolved_path = None
            return link

    # 2. Filesystem path
    decoded = urllib.parse.unquote(raw)
    if Path(decoded).is_absolute():
        candidate = Path(decoded)
    else:
        # Resolve against source note's dir using POSIX semantics.
        joined = posixpath.normpath(posixpath.join(src_dir_vault_rel or ".", decoded))
        candidate = (vault_root / joined).resolve(strict=False)

    abs_candidate = candidate.resolve(strict=False)

    # vault?
    try:
        rel = abs_candidate.relative_to(vault_root.resolve(strict=False))
        link.target_class = "vault"
        link.link_kind = "md_vault"
        link.resolved_path = rel.as_posix()
        return link
    except ValueError:
        pass

    # extra_roots?
    for er in extra_roots:
        try:
            abs_candidate.relative_to(er.resolve(strict=False))
            link.target_class = "extern_file"
            link.link_kind = "md_extern"
            link.resolved_path = str(abs_candidate)
            return link
        except ValueError:
            continue

    link.target_class = "extern_file"
    link.link_kind = "md_extern"
    link.resolved_path = None  # not readable; not in any allowed root
    return link
