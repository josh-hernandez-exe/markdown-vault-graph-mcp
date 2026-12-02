"""Optional URL fetcher.

Gated by ``[network] allow_url_fetch = true`` **and** ``pip install
obsidian-graph-mcp[fetch]``. All third-party imports happen inside
``try/except`` so the module loads even when extras aren't installed —
the gating happens at call time.
"""
from __future__ import annotations

import urllib.parse
from typing import Any

from ..config import NetworkSection


class FetchUnavailable(RuntimeError):
    """Raised when fetch is disabled by config or dependencies are missing."""


def _ensure_available(net: NetworkSection) -> None:
    if not net.allow_url_fetch:
        raise FetchUnavailable(
            "Network fetching disabled. Set [network] allow_url_fetch=true."
        )
    try:
        import bs4  # noqa: F401
        import httpx  # noqa: F401
    except ImportError as exc:  # pragma: no cover
        raise FetchUnavailable(
            "Fetch extras not installed. `pip install obsidian-graph-mcp[fetch]`."
        ) from exc


def _check_host(net: NetworkSection, url: str) -> None:
    if not net.allowed_url_hosts:
        return
    host = urllib.parse.urlparse(url).hostname or ""
    if host not in net.allowed_url_hosts:
        raise FetchUnavailable(f"Host not allowed: {host!r}")


def fetch_url_metadata(net: NetworkSection, url: str) -> dict[str, Any]:
    _ensure_available(net)
    _check_host(net, url)
    import httpx
    from bs4 import BeautifulSoup

    with httpx.Client(
        timeout=net.fetch_timeout_sec,
        headers={"User-Agent": net.fetch_user_agent},
        follow_redirects=True,
    ) as client:
        resp = client.get(url)
        body = resp.content[: net.fetch_max_bytes]
    soup = BeautifulSoup(body, "html.parser")
    title = soup.title.string.strip() if soup.title and soup.title.string else None
    meta_desc = None
    og: dict[str, str] = {}
    for tag in soup.find_all("meta"):
        name = str(tag.get("name") or "").lower()
        prop = str(tag.get("property") or "").lower()
        content = str(tag.get("content") or "")
        if name == "description":
            meta_desc = content
        if prop.startswith("og:"):
            og[prop] = content
    return {
        "status": resp.status_code,
        "title": title,
        "meta_description": meta_desc,
        "og": og,
        "content_type": resp.headers.get("content-type"),
        "final_url": str(resp.url),
        "byte_count": len(body),
    }


def fetch_url_text(
    net: NetworkSection, url: str, selector: str | None = None
) -> dict[str, Any]:
    _ensure_available(net)
    _check_host(net, url)
    import httpx
    from bs4 import BeautifulSoup

    with httpx.Client(
        timeout=net.fetch_timeout_sec,
        headers={"User-Agent": net.fetch_user_agent},
        follow_redirects=True,
    ) as client:
        resp = client.get(url)
        body = resp.content[: net.fetch_max_bytes]
    soup = BeautifulSoup(body, "html.parser")
    if selector:
        nodes = soup.select(selector)
        text = "\n\n".join(n.get_text("\n", strip=True) for n in nodes)
    else:
        for s in soup(["script", "style", "noscript"]):
            s.decompose()
        text = soup.get_text("\n", strip=True)
    return {
        "status": resp.status_code,
        "final_url": str(resp.url),
        "text": text,
        "byte_count": len(body),
    }
