# Runtime dependencies

`uv.lock` records a reproducible resolution for the declared constraints.
The package requires Python 3.11 or newer; see the [tested matrix and scope](environments.md). Verify current upstream versions
before changing constraints; see [verified facts](verified-facts.md).

| Dependency | Required/optional | Reason |
|---|---|---|
| `mcp` | Required | Official MCP server SDK and protocol transport. |
| `watchdog` | Required | Debounced filesystem updates while serving. |
| `platformdirs` | Required | Private per-user cache location. |
| `markdown-it-py` | Required | CommonMark block tokenization to mask code before extraction. |
| `python-frontmatter`, `PyYAML` | Required (frontmatter parser dependency) | Read YAML metadata and aliases. |
| `Pillow` | Optional `images` extra | Image dimensions when image metadata is enabled. |
| `httpx`, `beautifulsoup4` | Optional `fetch` extra | Explicitly enabled remote metadata/text tools. |

Development tools (`pytest`, `pytest-asyncio`, `ruff`, `mypy`, `pre-commit`)
are in the `dev` extra. Do not add a runtime dependency without a documented
need, maintained lock update and maintainer approval.
