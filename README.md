# obsidian-graph-mcp

Local stdio [Model Context Protocol](https://modelcontextprotocol.io) server
that indexes an Obsidian vault (or any folder of Markdown files) and exposes
a graph + full-text-search API to AI clients (Copilot Chat, Claude Code,
Cursor, Continue, etc.).

- **Read-only** — never writes to your vault.
- **No outbound network calls by default.** URL fetching is double-gated:
  optional install extra `[fetch]` **and** `[network] allow_url_fetch = true`.
- **No reads outside the vault root.** Files in `extra_roots` are opt-in,
  with strict path-containment checks at every `read_*` syscall.
- Cross-platform pure Python — no compiled extensions; runs on Linux / macOS
  / Windows on Python 3.10+.

## Install

```bash
# From a clone
git clone https://github.com/josh-hernandez-exe/obsidian-graph-mcp
cd obsidian-graph-mcp
pip install -e .

# Or directly from a tag
pipx install "git+https://github.com/josh-hernandez-exe/obsidian-graph-mcp@v0.1.0"
```

Optional extras:

```bash
pip install -e ".[images]"   # Pillow-based image dimensions cache
pip install -e ".[fetch]"    # opt-in URL fetcher (httpx + bs4)
pip install -e ".[dev]"      # tests, lint, pre-commit
```

## Use with VS Code / Cursor / Claude Desktop

Copy [.vscode/mcp.json.example](.vscode/mcp.json.example) to your client's MCP
configuration and adjust the `--vault` path.

```jsonc
{
  "servers": {
    "obsidian-graph": {
      "type": "stdio",
      "command": "obsidian-graph-mcp",
      "args": ["--vault", "${workspaceFolder}", "serve"],
    },
  },
}
```

## CLI

```bash
obsidian-graph-mcp --vault . serve           # run stdio MCP server
obsidian-graph-mcp --vault . reindex          # full rebuild of the index
obsidian-graph-mcp --vault . stats            # index statistics
obsidian-graph-mcp --vault . search "query"   # FTS5 query
obsidian-graph-mcp --vault . resolve "Foo"    # resolve a note reference
obsidian-graph-mcp --vault . doctor           # environment sanity-check
```

## Tools

See [docs/tools-reference.md](docs/tools-reference.md). A non-exhaustive list:

`vault_stats`, `search_notes`, `get_backlinks`, `get_outlinks`, `find_by_tag`,
`find_by_frontmatter`, `find_by_path_glob`, `neighbors`, `find_orphans`,
`find_dead_links`, `find_external_refs`, `read_note`, `obsidian_profile`,
`list_bookmarks`, `find_diagrams`, `read_diagram`, `find_equations`,
`list_image_refs`, `fetch_url_metadata`, `fetch_url_text`.

## Configuration

See [docs/configuration.md](docs/configuration.md). Defaults are safe and
read-only; you typically only need to set `[vault] root` if running outside
the vault.

## Architecture

See [docs/architecture.md](docs/architecture.md) and
[docs/parsers.md](docs/parsers.md).

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

## License

MIT — see [LICENSE](LICENSE).
