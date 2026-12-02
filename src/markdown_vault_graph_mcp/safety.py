"""Path-containment safety checks.

Every tool that opens a file on disk must funnel through
:func:`is_inside_allowed_roots` immediately before ``open()``. The link table
is *never* trusted as authorisation — re-check at the syscall boundary.
"""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path


def _resolve(p: Path) -> Path:
    # strict=False so we can check would-be paths (e.g. dead links) too.
    return p.expanduser().resolve(strict=False)


def is_inside_allowed_roots(path: str | Path, roots: Iterable[str | Path]) -> bool:
    """Return True if ``path`` resolves to a location inside any of ``roots``.

    Symlinks are followed (``Path.resolve``) before the containment check so a
    symlink inside the vault that points outside it is rejected.
    """
    try:
        target = _resolve(Path(path))
    except (OSError, RuntimeError):
        return False
    for root in roots:
        try:
            r = _resolve(Path(root))
        except (OSError, RuntimeError):
            continue
        try:
            target.relative_to(r)
            return True
        except ValueError:
            continue
    return False


def assert_inside_allowed_roots(path: str | Path, roots: Iterable[str | Path]) -> Path:
    """Raise :class:`PermissionError` if ``path`` is not contained in ``roots``."""
    if not is_inside_allowed_roots(path, roots):
        raise PermissionError(
            f"Refusing to access {path!s}: outside allowed roots."
        )
    return _resolve(Path(path))
