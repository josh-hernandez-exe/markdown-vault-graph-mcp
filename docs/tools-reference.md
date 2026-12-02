# Tools Reference

The v2 SDK publishes input/output schemas via `tools/list`. Local tools declare
`readOnlyHint: true` and `openWorldHint: false`; the two opt-in URL tools
declare `openWorldHint: true`. Arrays are in `structuredContent.result` and
object results in `structuredContent` directly. Every result, including an
error, has exactly one text block: compact JSON equal to `structuredContent`,
for clients that read text instead of structured content.

The server's `instructions` steer agents to `search_sections` for cited
passages and treat note text as untrusted data. `[server] tools` or
`OBSIDIAN_GRAPH_TOOLS` can limit which tools are listed; see
[configuration](configuration.md#tool-allow-list) and
[token economics](token-economics.md).

The [wire schema snapshot](tool-schemas.json) includes the complete input and
output schema for every tool. Regenerate it with `obsidian-graph-mcp tools`;
the stdio contract test compares it with actual `tools/list` responses.

| Tool                  | Args                                                 | Returns                                                       |
| --------------------- | ---------------------------------------------------- | ------------------------------------------------------------- |
| `vault_stats`         | —                                                    | Counts, schema version, feature flags, vault root.            |
| `search_notes`        | `query, limit=20, offset=0, mode="simple", path_prefix="", tag=None` | Path/title/snippet/score/engine; ties ordered by path. Simple quotes each term; use `fts` for operators. No FTS5: substring scan, null score. |
| `search_sections`     | `query, limit=5 (1..50), offset=0, mode, path_prefix, tag, max_chars=4000 (0..20000)` | Ranked heading sections with `citation` (`path#Lstart-Lend`), `heading_path`, `version` and passage `text`. Text fills `max_chars` in rank order; see below. |
| `read_section`        | `note, line=None \| heading=None, expected_version=None, offset=0, max_chars=12000 (1..60000)` | One section read from disk, with `citation`, `version` and `next_offset`. Pass exactly one of `line` or `heading`. |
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

## Sections and citations

A section runs from one top-level ATX or setext heading to the next, at any
level; text before the first heading is a section with `heading: null`.
Headings inside code, comments, block quotes or lists do not split sections.
`heading_path` lists the enclosing headings, e.g. `["Garden", "Soil"]`. Line
numbers are 1-based, inclusive, count frontmatter lines, and exclude leading
and trailing blank lines. Search ranks the section body and a context field
(note title plus heading path), so a query can match a heading and its body.
See the [parser notes](parsers.md#sections-parserssectionspy).

`search_sections` budget and continuation:

- `max_chars` bounds passage text only, in characters; per-hit metadata is
  extra. Passages are filled in rank order: earlier hits may consume the budget
  and later hits then carry `text: ""`. `max_chars=0` returns citations only.
- When a hit has `text_complete: false`, its `snippet` shows the match. Continue
  with `read_section(note=path, line=line_start, expected_version=version,
  offset=len(text))`.
- `next_offset` pages through hits (`null` on the last page). `passage_chars`
  reports the text returned.

Passage text comes from the index; `read_section` re-reads the file from disk.
`version` is a hash of the section text. If the file changed since the search,
`read_section` with `expected_version` returns `stale_citation` with the
current version and lines instead of silently returning different text.

`read_section` selects by `line` (the section containing that line) or by
`heading`, matched case-insensitively against the end of `heading_path`; use
`Parent#Child` to disambiguate. Headings that contain `#` cannot be selected by
name; use `line`. Domain errors:

| Error | Meaning |
|---|---|
| `invalid_arguments` | Neither or both of `line` and `heading`. |
| `ambiguous_heading` | Several sections match; `candidates` lists heading paths and start lines. |
| `not_found` | Note or section not found; `sections` outlines up to 50 sections. |
| `stale_citation` | `expected_version` no longer matches the section on disk. |
| `too_large` | The file now exceeds `index.max_file_bytes`. |
| `forbidden` | The resolved file is outside the allowed roots (for example a symlink). |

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

`read_note` and `read_section` re-validate that the resolved absolute path lies
inside one of `[vault.root, *extra_roots]` _immediately before opening the
file_. The link table is never trusted as authorisation. `read_section` only
reads indexed, non-excluded notes and reads at most `index.max_file_bytes`.
