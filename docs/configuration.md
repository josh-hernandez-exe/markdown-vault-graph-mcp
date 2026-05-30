# Configuration

Three layers, last wins:

1. Built-in defaults (`src/obsidian_graph_mcp/resources/default_config.toml`).
2. User TOML — `obsidian-graph-mcp.toml` at the vault root, or `--config PATH`.
3. Environment variables prefixed `OBSIDIAN_GRAPH_`.
4. CLI flags (`--vault`, `--db`, `--config`).

## `obsidian-graph-mcp.toml`

```toml
[vault]
root = "."
obsidian_dir = ".obsidian"
extra_roots = []          # extra filesystem roots that may be read

[index]
db_path = ""              # empty = platformdirs default

[exclude]
prefixes = [".trash/", ".git/", ".github/", ".vscode/", "node_modules/", ".venv/", "venv/", "__pycache__/"]
globs    = ["*.excalidraw.md"]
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
| `OBSIDIAN_GRAPH_LOG_LEVEL`         | `DEBUG`/`INFO`/`WARNING`/`ERROR`.        |

## Auto-detection

If `[vault] root` is `"."` and the cwd isn't a vault, the loader walks upward
looking for an Obsidian profile directory (`.obsidian` by default) and uses
the first match.
