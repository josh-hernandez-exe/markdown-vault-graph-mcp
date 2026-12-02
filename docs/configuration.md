# Configuration

Four layers, last wins:

1. Built-in defaults (`src/markdown_vault_graph_mcp/resources/default_config.toml`).
2. User TOML — `obsidian-graph-mcp.toml` at the vault root, or `--config PATH`.
3. Environment variables prefixed `OBSIDIAN_GRAPH_`.
4. CLI flags (`--vault`, `--db`, `--config`, `serve --ledger`).

## `obsidian-graph-mcp.toml`

```toml
profile = "auto"           # auto | plain | obsidian | docs | zettelkasten

[server]
tools = ["*"]             # or a list of tool names; see "Tool allow-list"

[vault]
root = "."
obsidian_dir = ".obsidian"
extra_roots = []          # extra filesystem roots that may be read

[index]
db_path = ""              # per-user cache / hash(resolved vault root) / index.sqlite3
max_file_bytes = 5000000  # oversized and binary notes are skipped

[dates]
filename_format = "%Y-%m-%d" # Python strptime, matched against the whole stem
path_glob = "*"              # e.g. "journal/*" to scope filename dates
frontmatter_key = "date"     # an ISO calendar date (string or YAML date)

[exclude]
# Lists replace the built-in lists. Examples:
prefixes = [".trash/", ".git/", ".github/", ".vscode/", "node_modules/", ".venv/", "templates/"]
globs    = ["*.excalidraw.md", "*/attachments/*"]
files    = [".env", ".env.example"]

[features]
parse_wikilinks   = true
parse_md_links    = true
parse_mermaid     = true
parse_latex       = true
cache_image_meta  = false  # requires `pip install obsidian-graph-mcp[images]`

[links]
index_extern_file = false  # store links to files outside the vault root
index_urls        = false  # store http(s)://, mailto:, etc.

[network]
allow_url_fetch    = false # OFF by default; requires [fetch] extra
allowed_url_hosts  = []
fetch_timeout_sec  = 10
fetch_max_bytes    = 2_000_000
fetch_user_agent   = "obsidian-graph-mcp/0.1"
```

## Environment variables

| Env var                            | Effect                                   |
| ---------------------------------- | ---------------------------------------- |
| `OBSIDIAN_GRAPH_VAULT_ROOT`        | Override vault root.                     |
| `OBSIDIAN_GRAPH_OBSIDIAN_DIR`      | Override `.obsidian` profile dir name.   |
| `OBSIDIAN_GRAPH_DB_PATH`           | Override SQLite path.                    |
| `OBSIDIAN_GRAPH_INDEX_URLS`        | Enable URL indexing (`true`/`false`).    |
| `OBSIDIAN_GRAPH_INDEX_EXTERN_FILE` | Enable external-file indexing.           |
| `OBSIDIAN_GRAPH_CACHE_IMAGE_META`  | Enable image metadata cache.             |
| `OBSIDIAN_GRAPH_ALLOW_URL_FETCH`   | Enable the optional `fetch_url_*` tools. |
| `OBSIDIAN_GRAPH_TOOLS`             | Comma-separated tool allow-list; replaces `[server] tools`. |
| `OBSIDIAN_GRAPH_LEDGER`            | `1`/`true` enables the usage ledger (same as `serve --ledger`). |
| `OBSIDIAN_GRAPH_LOG_LEVEL`         | `DEBUG`/`INFO`/`WARNING`/`ERROR`.        |

## Roots and profiles

`--vault` wins over `OBSIDIAN_GRAPH_VAULT_ROOT`; either selects where to look
for configuration. Without either, the nearest ancestor with the project TOML,
`.obsidian/` or `.git` marks the root (otherwise cwd). `--config` selects a
specific file; relative paths inside it are relative to that file.

| Profile | Selection and defaults |
|---|---|
| `plain` | Fallback. `.md` and `.markdown`, regular links and wikilinks; set `parse_wikilinks=false` for Markdown only. |
| `obsidian` | Detected by the configured `.obsidian/` directory. Reads plugin/attachment settings and excludes template and attachment folders. |
| `docs` | Detected by `mkdocs.yml` or `docusaurus.config.*`. Markdown links only by default; folder links try `index.md` then `README.md`. |
| `zettelkasten` | Explicit. A filename like `202401011200 Herb.md` also resolves via `202401011200`. |

Explicit profile and feature settings override detection and profile defaults.
For journal names such as `2026-03(Mar)-01(Sun).md`, use
`filename_format = "%Y-%m(%b)-%d(%a)"`; month/day names follow the host locale.
Prefixes are vault-relative; globs use Python `fnmatch`, **not** `.gitignore`
semantics. See the [shipped defaults](../src/markdown_vault_graph_mcp/resources/default_config.toml)
for the complete exclude list. Re-run `serve` after changing config. Turning
off diagram, equation or image extraction also removes its old indexed results
on the next reconciliation.

If the notes root contains the user cache itself, the default index path is
refused rather than writing into the vault. Set `--db` to a separate local
directory in that case.

## Tool allow-list

`[server] tools` (or `OBSIDIAN_GRAPH_TOOLS`) limits which tools appear in
`tools/list`; tools not listed are not registered and cannot be called.
`["*"]` keeps every tool. An unknown name stops startup with an error instead of
silently exposing fewer tools. A smaller list sends fewer tool definitions to
the client's model on each request. For a retrieval-focused profile:

```toml
[server]
tools = ["search_sections", "read_section", "resolve_note", "get_backlinks", "get_outlinks"]
```

Measure a candidate list with `obsidian-graph-mcp footprint --tools
search_sections,read_section`. Some clients can also filter tools on their side
(a VS Code `.mcp.json` entry has a `tools` field; see
[clients](clients.md#vs-code-copilot)); the server-side list applies to every
client. See [token economics](token-economics.md). Changing the allow-list or
the ledger does not invalidate the index; other setting changes do.

## Usage ledger

The ledger is **off** by default and can only be enabled per process with
`serve --ledger` or `OBSIDIAN_GRAPH_LEDGER=1`. A vault TOML that contains
`[server] ledger` or a `[ledger]` table is rejected, so a cloned or synced vault
cannot switch it on. Its location is fixed: `ledger/` inside the per-vault user
cache directory, never inside a readable note root. `obsidian-graph-mcp ledger`
prints a per-tool summary. See [security](security.md#usage-ledger) for what it
records.
