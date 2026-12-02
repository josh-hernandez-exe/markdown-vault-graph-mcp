"""Image reference extraction + optional Pillow-based metadata cache.

Pillow is an *optional* extra. All ``PIL`` imports happen inside ``try``.
"""
from __future__ import annotations

import hashlib
import posixpath
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from ..regex_lab import EMBED_RE, MDIMAGE_RE
from ..safety import is_inside_allowed_roots

_HAS_PILLOW: bool | None = None


def _pillow_available() -> bool:
    global _HAS_PILLOW
    if _HAS_PILLOW is None:
        try:
            import PIL.Image  # noqa: F401
            _HAS_PILLOW = True
        except ImportError:
            _HAS_PILLOW = False
    return _HAS_PILLOW


_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".tiff"}


@dataclass
class ImageRef:
    image_path: str  # absolute, on disk
    width: int | None = None
    height: int | None = None
    size: int | None = None
    sha1: str | None = None
    mtime: float | None = None


def _resolve(raw: str, *, src_dir_vault_rel: str, vault_root: Path) -> Path | None:
    decoded = urllib.parse.unquote(raw)
    if Path(decoded).is_absolute():
        return Path(decoded)
    joined = posixpath.normpath(posixpath.join(src_dir_vault_rel or ".", decoded))
    return (vault_root / joined).resolve(strict=False)


def extract_image_refs(
    body_no_code: str,
    *,
    src_dir_vault_rel: str,
    vault_root: Path,
    attachment_folder: str | None = None,
    enable_pillow_meta: bool = False,
) -> list[ImageRef]:
    refs: list[ImageRef] = []

    candidates: list[str] = []
    for m in MDIMAGE_RE.finditer(body_no_code):
        candidates.append(m.group(2))
    for m in EMBED_RE.finditer(body_no_code):
        candidates.append(m.group(1))

    seen: set[str] = set()
    for raw in candidates:
        if raw in seen:
            continue
        seen.add(raw)
        # Skip URLs
        if "://" in raw or raw.startswith("mailto:"):
            continue
        path = _resolve(raw, src_dir_vault_rel=src_dir_vault_rel, vault_root=vault_root)
        if path is None or not is_inside_allowed_roots(path, [vault_root]):
            continue
        # If the raw target has no directory component and an attachment
        # folder is configured, also try inside it.
        if not path.exists() and attachment_folder and "/" not in raw and "\\" not in raw:
            alt = vault_root / attachment_folder / raw
            if is_inside_allowed_roots(alt, [vault_root]) and alt.is_file():
                path = alt.resolve()

        ext = path.suffix.lower()
        if ext not in _IMAGE_EXTS:
            continue
        ref = ImageRef(image_path=str(path))
        if path.exists():
            try:
                stat = path.stat()
                ref.size = stat.st_size
                ref.mtime = stat.st_mtime
            except OSError:
                pass
            if enable_pillow_meta and _pillow_available():
                try:
                    from PIL import Image

                    with Image.open(path) as im:
                        ref.width, ref.height = im.size
                except Exception:
                    pass
            try:
                h = hashlib.sha1()
                with path.open("rb") as fh:
                    for chunk in iter(lambda: fh.read(65536), b""):
                        h.update(chunk)
                ref.sha1 = h.hexdigest()
            except OSError:
                pass
        refs.append(ref)
    return refs
