# Tools Reference

All tools are stdio MCP tools registered on `FastMCP("obsidian-graph")`.

| Tool                  | Args                                                 | Returns                                                       |
| --------------------- | ---------------------------------------------------- | ------------------------------------------------------------- |
| `vault_stats`         | —                                                    | Counts, schema version, feature flags, vault root.            |
| `search_notes`        | `query: str, limit=20`                               | FTS5 hits with snippet + bm25.                                |
| `get_backlinks`       | `note: str`                                          | Inbound link rows.                                            |
| `get_outlinks`        | `note: str`                                          | Outbound link rows incl. `is_dead`.                           |
| `find_by_tag`         | `tag: str`                                           | Notes carrying `tag`.                                         |
| `find_by_frontmatter` | `key: str, value?: str`                              | Notes whose frontmatter contains `key` (and value substring). |
| `find_by_path_glob`   | `pattern: str`                                       | fnmatch over vault-relative paths.                            |
| `neighbors`           | `note: str, depth=2`                                 | BFS layers (depth 1..3).                                      |
| `find_orphans`        | `limit=100`                                          | Notes with no resolved edges.                                 |
| `find_dead_links`     | `limit=100, kinds=['wiki','embed','md_vault']`       | Unresolved links of the given kinds.                          |
| `find_external_refs`  | `kind?: 'url'\|'extern_file', host?: str, limit=100` | URL or extern-file references, optionally filtered by host.   |
| `read_note`           | `path: str`                                          | Full content + frontmatter (path safety re-checked).          |
| `obsidian_profile`    | —                                                    | Active `.obsidian/` profile metadata.                         |
| `list_bookmarks`      | —                                                    | Bookmarks from the Obsidian Bookmarks plugin.                 |
| `find_diagrams`       | `query?: str, limit=50`                              | Mermaid blocks (substring filter).                            |
| `read_diagram`        | `src_path: str, block_index: int`                    | A single Mermaid block.                                       |
| `find_equations`      | `query?: str, limit=50`                              | LaTeX equations.                                              |
| `list_image_refs`     | `note?: str`                                         | Cached image metadata.                                        |
| `fetch_url_metadata`  | `url: str`                                           | **Opt-in.** Title/meta/og from a remote URL.                  |
| `fetch_url_text`      | `url: str, selector?: str`                           | **Opt-in.** Cleaned text from a remote URL.                   |

## Reference resolution

For tools taking a `note` argument the lookup is:

1. Exact vault-relative path (`folder/My Note.md`).
2. Case-insensitive frontmatter / H1 title.
3. Case-insensitive file stem.

Ambiguous matches return `{"error": "ambiguous_reference", "candidates": [...]}`.

## Path safety

`read_note` re-validates that the resolved absolute path lies inside one of
`[vault.root, *extra_roots]` _immediately before opening the file_. The link
table is never trusted as authorisation.
