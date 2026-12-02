# Tools Reference

The v2 SDK publishes input/output schemas via `tools/list`. Local tools declare
`readOnlyHint: true` and `openWorldHint: false`; the two opt-in URL tools
declare `openWorldHint: true`. Arrays are in `structuredContent.result` and
object results in `structuredContent` directly.

The [wire schema snapshot](tool-schemas.json) includes the complete input and
output schema for every tool. Regenerate it with `obsidian-graph-mcp tools`;
the stdio contract test compares it with actual `tools/list` responses.

| Tool                  | Args                                                 | Returns                                                       |
| --------------------- | ---------------------------------------------------- | ------------------------------------------------------------- |
| `vault_stats`         | —                                                    | Counts, schema version, feature flags, vault root.            |
| `search_notes`        | `query, limit=20, offset=0, mode="simple", path_prefix="", tag=None` | Path/title/snippet/score/engine; ties ordered by path. Simple quotes each term; use `fts` for operators. No FTS5: substring scan, null score. |
| `get_backlinks`       | `note, limit=100, offset=0`                          | Inbound link rows, source path/line, `truncated` and `next_offset`. |
| `get_outlinks`        | `note, limit=100, offset=0`                          | Outbound links, `is_dead`, `status`, candidates and continuation. |
| `find_by_tag`         | `tag, include_children=true, limit, offset`          | Exact tag or nested children. ASCII case-insensitive. |
| `find_by_frontmatter` | `key, value=None, limit, offset, op="contains"`      | Indexed property search: `exists`, substring `contains`, typed `eq`, numeric `gt`/`lt`. |
| `find_by_path_glob`   | `pattern, limit=100, offset=0`                       | fnmatch over vault-relative paths.                            |
| `neighbors`           | `note, depth=2, max_nodes=200`                        | Cycle-safe BFS layers (depth 1..3), with a truncation flag. |
| `find_orphans`        | `limit=100`                                          | Notes with no resolved edges.                                 |
| `find_dead_links`     | `limit=100, kinds, include_ambiguous=true`           | Missing/tied links with source line and candidates. |
| `find_external_refs`  | `kind?: 'url'\|'extern_file', host?: str, limit=100` | URL or extern-file references, optionally filtered by host.   |
| `read_note`           | `path, max_bytes=60000, offset=0, include_frontmatter=true` | Raw Markdown by reference or permitted absolute Markdown path. Use `next_offset` to continue text. `include_frontmatter` controls the separate metadata field. |
| `resolve_note`        | `ref` | Unique vault path or a tool error with candidates. |
| `notes_in_date_range` | `start, end, source="filename", limit, offset` | Inclusive ISO dates from filename or `frontmatter`, sorted by date then path. |
| `daily_notes_in_range` | `start, end, limit, offset` | Legacy alias selecting filename dates. |
| `list_tags`           | `prefix="", limit, offset` | Tag counts across distinct notes. |
| `list_properties`     | `key=None, limit, offset` | Key counts, or distinct values and counts for a key. |
| `find_by_path`        | `glob, limit, offset` | Vault paths matching SQLite GLOB. |
| `find_duplicates`     | `limit, offset` | Names shared across stems, titles and aliases of multiple notes. |
| `index_status`        | `limit, offset` | Ready/degraded, last rebuild, counts, paths with parse failures. |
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

1. Exact vault-relative path (`folder/My Note.md`), or that path without `.md`.
2. Case-insensitive frontmatter alias (also numeric filename ID in the Zettelkasten profile).
3. Case-insensitive frontmatter / H1 title, then filename stem.

Tied references return an MCP error (`isError: true`) with a payload such as
`{"error":"ambiguous_reference","error_type":"ambiguous_reference","candidates":["beds/Mint.md","pots/Mint.md"]}`.
Expected domain errors are not success-shaped search results.

See the detailed [link-resolution rules](link-resolution.md). `vault_stats`
includes the resolved vault/cache paths; avoid exposing its output when those
local paths are sensitive.

For list tools supporting `limit` and `offset`, request the next page by adding
the number of returned rows to `offset`; stop on a short or empty page.
List results retain their original array shape. Graph/object pages and note
content expose explicit truncation fields where documented.

## Path safety

`read_note` re-validates that the resolved absolute path lies inside one of
`[vault.root, *extra_roots]` _immediately before opening the file_. The link
table is never trusted as authorisation.
