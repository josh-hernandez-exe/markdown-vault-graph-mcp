# Technical Implementation Plan

Historical design only. For current installation, protocol versions and tool
behavior, use the [README](../../README.md) and [tool reference](../tools-reference.md).
The repository is now `markdown-vault-graph-mcp`; `obsidian-graph-mcp`
remains the distribution and command name for compatibility. This archive
describes the earlier MCP SDK v1/FastMCP and Python 3.10 design; do not use its
commands or dependency pins as current instructions.

## 1. Goal

Build **`obsidian-graph-mcp`**: a local stdio [Model Context Protocol (MCP)](https://modelcontextprotocol.io) server that indexes an Obsidian vault (or any folder of Markdown files) and exposes a graph + full-text-search API to AI clients (Copilot Chat, Claude Code, Cursor, Continue, etc.).

It must:

- Parse Obsidian-style `[[wikilinks]]` **and** standard Markdown `[text](relative/path.md)` links.
- Classify every link target into one of three buckets and **store all three**, but treat them differently for safety:
  1. **`vault`** — target resolves inside the vault root. Indexed, resolvable, readable.
  2. **`extern_file`** — target resolves to a real filesystem path outside the vault root (relative `../`, absolute, or `file://`). **Indexed for queries, but the file is never read** unless its parent directory is in an explicit allow-list (`extra_roots`, off by default).
  3. **`url`** — target has an `http(s)://` / `mailto:` / other scheme. Indexed for queries (off by default). The server makes **no** network calls unless the user explicitly opts in to the `[fetch]` extra **and** flips `[network] allow_url_fetch = true`.
- Read Obsidian's own `.obsidian/` config (path configurable, default `.obsidian`) to auto-discover `attachmentFolderPath`, `newLinkFormat`, daily-notes / templates plugin folders, etc.
- Optionally parse Mermaid code-fence blocks and LaTeX (`$…$`, `$$…$$`) as first-class entities for queries.
- Maintain an opt-in pure-Python cache of image metadata (dimensions / mtime / sha) without requiring any non-stdlib parsers — Pillow is an **optional** extra.
- Keep the index live during a session via a file watcher and reconcile out-of-band edits on startup.
- Run on **Windows, macOS, and Linux** with the same code path; assume Python 3.10+, no Docker required, no compiled C extensions beyond what `pip` ships as wheels.
- Be runnable on host OR inside a devcontainer; the project ships both.

## 2. Non-goals

- No web UI / HTTP server. Stdio MCP only. (A future `--http` flag is acceptable but out of scope.)
- No write operations on the vault. The server is strictly read-only.
- **No outbound network calls by default.** URL fetching is gated behind both an optional install extra (`pip install obsidian-graph-mcp[fetch]`) and a config flag (`[network] allow_url_fetch = true`). When disabled (the shipped default), the network stack is never imported.
- **No reads of files outside the vault root** unless their parent directory is explicitly listed in `extra_roots`. Defence-in-depth: every `read_*` tool re-checks containment against `[vault.root, *extra_roots]` before opening a file.
- No cloud sync, telemetry, or analytics.
- No bespoke Markdown rendering — we parse what we need, not the full CommonMark spec.

## 3. High-level architecture

```mermaid
flowchart LR
    subgraph Client["MCP Client (Copilot / Claude / Cursor)"]
        Chat[Chat UI]
    end

    subgraph Server["obsidian-graph-mcp (stdio child process)"]
        FM[FastMCP transport]
        Tools[Tool handlers]
        Idx[Indexer]
        Parser[Markdown parser]
        Watcher[Watchdog observer]
        DB[(SQLite + FTS5)]
    end

    Vault[(Obsidian vault<br/>folder of .md files)]

    Chat <-- "JSON-RPC over stdio" --> FM
    FM --> Tools
    Tools --> DB
    Watcher -- "fs events" --> Idx
    Idx --> Parser
    Parser --> DB
    Idx --> Vault
    Watcher --> Vault
```

```mermaid
sequenceDiagram
    participant VSCode as VS Code / Editor
    participant MCP as obsidian-graph-mcp
    participant DB as SQLite index
    participant FS as Vault filesystem

    VSCode->>MCP: spawn (stdio)
    MCP->>DB: open / init schema
    MCP->>FS: full_rebuild() walk *.md
    MCP->>DB: upsert changed, delete missing, resolve links
    MCP->>FS: start watchdog Observer (recursive)
    VSCode->>MCP: tool/call get_backlinks("foo")
    MCP->>DB: SELECT … WHERE target_resolved_path=?
    MCP-->>VSCode: JSON result
    FS-->>MCP: file modified event
    MCP->>MCP: debounce 500ms
    MCP->>DB: incremental_update(path)
```

## 4. Repository layout

Designed to be cloned standalone, embedded as a git submodule, or installed via `pipx`/`uvx`. **No assumption** that it lives inside the vault it indexes.

````
obsidian-graph-mcp/
├── .devcontainer/
│   ├── devcontainer.json         # universal image; mounts ${localWorkspaceFolder}
│   └── Dockerfile                # python:3.12-slim + uv
├── .github/
│   └── workflows/
│       ├── ci.yml                # lint + tests on win/mac/linux × py3.10-3.13
│       └── release.yml           # publish to PyPI on tag
├── .vscode/
│   ├── mcp.json.example          # copy-paste config for downstream users
│   └── settings.json
├── docs/
│   ├── architecture.md           # mermaid diagrams from §3
│   ├── tools-reference.md        # every MCP tool, args, examples
│   ├── configuration.md          # env vars, config file, exclude rules
│   └── parsers.md                # wikilink / md-link / mermaid / latex rules
├── src/
│   └── obsidian_graph_mcp/
│       ├── __init__.py
│       ├── __main__.py           # `python -m obsidian_graph_mcp ...`
│       ├── cli.py                # argparse: serve / reindex / stats / search / resolve / doctor
│       ├── config.py             # Config dataclass, env + file loader, exclude rules
│       ├── db.py                 # VaultDB DAO, schema, FTS5, migrations
│       ├── indexer.py            # full_rebuild, incremental_update, delete_path
│       ├── server.py             # FastMCP app, tool registration, lifecycle
│       ├── watcher.py            # watchdog Observer + debounced handler
│       ├── parsers/
│       │   ├── __init__.py
│       │   ├── note.py           # frontmatter, title, tags, body
│       │   ├── wikilink.py       # [[Page#heading|alias]]
│       │   ├── mdlink.py         # [alias](target) — classifies into vault | extern_file | url
│       │   ├── mermaid.py        # ```mermaid ... ``` blocks
│       │   ├── latex.py          # $...$ and $$...$$
│       │   └── images.py         # ![alt](path) + optional Pillow metadata cache
│       ├── obsidian/
│       │   ├── __init__.py
│       │   └── profile.py        # Reads .obsidian/{app,core-plugins,daily-notes,templates}.json
│       ├── net/
│       │   ├── __init__.py
│       │   └── fetch.py          # OPTIONAL httpx + bs4 wrapper, gated by [fetch] extra + config flag
│       ├── regex_lab.py          # Self-documenting regex builders + DEBUG logging
│       ├── safety.py             # Path containment checks (vault root + extra_roots)
│       └── resources/
│           └── default_config.toml
├── tests/
│   ├── fixtures/
│   │   └── sample_vault/         # tiny vault used by every test
│   ├── test_parsers.py
│   ├── test_db.py
│   ├── test_indexer.py
│   ├── test_server_tools.py      # spins up FastMCP in-process
│   └── test_e2e_stdio.py         # spawns the CLI, talks JSON-RPC
├── examples/
│   ├── sample_vault/             # public demo vault for screenshots
│   └── client_query.py           # minimal MCP client showing every tool
├── pyproject.toml                # PEP 621; hatchling build backend
├── README.md
├── LICENSE                       # MIT
├── CHANGELOG.md
├── CONTRIBUTING.md
└── .gitignore
````

### Module responsibilities

| File                  | Responsibility                                                                                                                                                                                                                                                                                |
| --------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `cli.py`              | `serve`, `reindex`, `stats`, `search`, `resolve`, `doctor` subcommands.                                                                                                                                                                                                                       |
| `config.py`           | Resolve vault root (CLI arg → env → cwd auto-detect via `.obsidian/`), load TOML config, compute DB + log paths via [`platformdirs`](https://pypi.org/project/platformdirs/).                                                                                                                 |
| `db.py`               | SQLite schema, FTS5 virtual table, `VaultDB` DAO, version-stamped migrations.                                                                                                                                                                                                                 |
| `indexer.py`          | Orchestrates the parsers, walks the vault, mtime reconciliation, link resolution.                                                                                                                                                                                                             |
| `server.py`           | `FastMCP("obsidian-graph")` instance + every `@mcp.tool()`; lifecycle (`serve()`).                                                                                                                                                                                                            |
| `watcher.py`          | `watchdog.Observer`, debounced per-path handler in a daemon thread.                                                                                                                                                                                                                           |
| `parsers/*`           | Stateless pure functions: `(text, path) -> structured records`.                                                                                                                                                                                                                               |
| `obsidian/profile.py` | Parse the active `.obsidian*/` profile and surface a typed `ObsidianProfile` (attachment folder, link format, plugin folders). Merged into `Config` before exclusion/resolution.                                                                                                              |
| `net/fetch.py`        | **Optional.** Thin wrapper around `httpx` + `beautifulsoup4`. Module-level `import` of those libraries is the only place they appear; all imports are inside `try/except ImportError`. Used only when both the `[fetch]` install extra is present **and** `[network] allow_url_fetch = true`. |
| `regex_lab.py`        | Centralised home for every non-trivial regex. Each pattern is built up from named atomic fragments (string constants), composed step by step, and compiled with a debug log of every intermediate form. See §6b.                                                                              |
| `safety.py`           | `is_inside_allowed_roots(path, roots)`; called by every tool that touches the filesystem.                                                                                                                                                                                                     |

## 5. Configuration

Three layers, last-wins:

1. **Built-in defaults** (`resources/default_config.toml`).
2. **User config file** — `obsidian-graph-mcp.toml` at the vault root, OR path passed via `--config`.
3. **Environment variables** — prefixed `OBSIDIAN_GRAPH_` (e.g. `OBSIDIAN_GRAPH_DB_PATH`).
4. **CLI flags** — `--vault`, `--db`, `--config`.

### `obsidian-graph-mcp.toml` (defaults shown)

```toml
[vault]
# Absolute or relative to the config file's directory.
# If omitted: auto-detect by walking up from cwd looking for an Obsidian profile dir.
root = "."

# Which Obsidian profile dir to read. Obsidian supports multiple via --config-dir;
# users sometimes have `.obsidian-desktop`, `.obsidian-mobile`, `.obsidian-work` etc.
# Set to "" to skip Obsidian profile discovery entirely (treat the folder as plain MD).
obsidian_dir = ".obsidian"

# Extra filesystem roots whose files are allowed to be RESOLVED and READ when an
# extern_file link points into them. Empty = strict vault-only mode (default).
# Each path is normalised and checked with strict containment (no symlink escape).
extra_roots = []

[index]
# Where the SQLite file lives. Default: platformdirs user_data_dir.
# Use "${vault}/.obsidian-graph/index.sqlite3" to keep it vault-local.
db_path = ""        # empty = use platformdirs default

[exclude]
# Path prefixes (POSIX, vault-relative). Anything starting with these is skipped.
# The active Obsidian profile dir AND its attachmentFolderPath are auto-added at runtime.
prefixes = [
    ".trash/", ".git/", ".github/", ".vscode/",
    "node_modules/", ".venv/", "venv/", "__pycache__/",
]
# Glob patterns (fnmatch). Useful for "*.excalidraw.md" etc.
globs = ["*.excalidraw.md"]
# Specific files to skip.
files = [".env", ".env.example"]

[features]
parse_wikilinks   = true
parse_md_links    = true        # standard [text](path) links
parse_mermaid     = true
parse_latex       = true
cache_image_meta  = false       # set true to opt into Pillow-based dims cache

[links]
# Whether to STORE links of each kind in the index. Off by default for the two
# non-vault categories — flip on if you want to query them.
index_extern_file = false       # links to files outside the vault root
index_urls        = false       # http(s)://, mailto:, etc.

[network]
# Allow the MCP server to issue outbound HTTP(S) GETs (used by fetch_url_*).
# Requires `pip install obsidian-graph-mcp[fetch]`. Even when true, only the
# explicit fetch_* tools touch the network — indexing never does.
allow_url_fetch    = false
# Optional whitelist of hostnames the fetcher is allowed to talk to.
# Empty = allow any host (still gated by allow_url_fetch).
allowed_url_hosts  = []
# Per-request timeout in seconds and max bytes to read.
fetch_timeout_sec  = 10
fetch_max_bytes    = 2_000_000
# User-Agent header. Polite default; override if a site requires it.
fetch_user_agent   = "obsidian-graph-mcp/0.1 (+https://github.com/josh-hernandez-exe/markdown-vault-graph-mcp)"
```

## 6. Parsing rules

### Wikilinks

Regex `\[\[([^\]|#]+?)(?:#([^\]|]+?))?(?:\|([^\]]+?))?\]\]` →
`(target, heading, display)`. Targets are matched case-insensitively against `title_lower` then `stem_lower`; ambiguous matches resolve to `NULL` and surface in `find_dead_links`. The fully annotated build of this pattern lives in `regex_lab.py` (see §6b).

### Standard Markdown links

Regex `\[([^\]]+)\]\(([^)\s#]+)(?:#([^)\s]+))?\)` →
`(display, raw_target, heading)`. Each match is **classified** into one of `vault`, `extern_file`, or `url` (or dropped), then stored according to the `[links]` flags.

Classification (first match wins):

1. **`url`** if `raw_target` matches `^[a-z][a-z0-9+\-.]*:` (scheme). Includes `http://`, `https://`, `mailto:`, `tel:`, `obsidian://`, `file:`. The `file:` scheme is handled separately below.
   - Drop if `[links] index_urls = false`. Otherwise insert with `link_kind = 'url'`, `target = raw_target`, `target_resolved_path = NULL`.
2. In-page anchor: `raw_target` starts with `#`. Always dropped (intra-document only).
3. Otherwise, treat as a filesystem path:
   - URL-decode (`%20` → space).
   - If `file:` scheme: strip prefix per RFC 8089.
   - If absolute, take as-is; else resolve against the source note's directory (`posixpath.normpath(src_dir + "/" + raw_target)`).
   - Run **strict containment** via `safety.is_inside_allowed_roots(resolved, [vault_root, *extra_roots])`. Symlinks are resolved with `Path.resolve(strict=False)` and the resolved real path is checked.
4. **`vault`** if the resolved path is inside `vault_root`. Store with `link_kind = 'md_vault'`, `target_resolved_path` pre-computed (vault-relative POSIX).
5. **`extern_file`** if the resolved path is inside one of `extra_roots`. Store with `link_kind = 'md_extern'`, `target_resolved_path` set to the absolute path. Only stored if `[links] index_extern_file = true`.
6. **`extern_file` (unreadable)** if the resolved path is outside `vault_root` and not in `extra_roots`. Only stored (as the raw string, `target_resolved_path = NULL`) when `[links] index_extern_file = true`. Even when stored, `read_note` / `read_diagram` etc. refuse to open it.

Same logic applies to wikilinks whose target literally contains a path separator (rare but legal): they're classified through the same pipeline.

**Security note:** every file-reading tool funnels through `safety.is_inside_allowed_roots` immediately before `open()`. The link-table entry is never trusted as authorisation.

### Mermaid

Match fenced blocks with `info_string == "mermaid"`. Store in a `mermaid_blocks` table: `(src_path, block_index, content, line_start, line_end)`. Expose via `find_diagrams(query?)` and `read_diagram(src_path, block_index)`.

### LaTeX

Two passes per line, after stripping fenced code blocks:

- Inline: `\$(?!\s)([^\$\n]+?)(?<!\s)\$`
- Block: `\$\$([\s\S]+?)\$\$`

Stored in `latex_blocks` table for `find_equations(query?)`.

### Image metadata (optional)

If `features.cache_image_meta = true` AND `pip install obsidian-graph-mcp[images]` (Pillow) is available:

- For each `![alt](path)` or `![[image.png]]` whose path resolves to a vault file, record `(src_path, image_path, width, height, file_size, file_sha1, mtime)` in `image_refs`.
- All Pillow imports gated behind a `try: import PIL` so the feature degrades gracefully when the extra is missing.

## 6b. Regex authoring discipline

The parsers are the single hardest-to-read part of the codebase. Treat every non-trivial regex as a small program: build it from named atomic fragments, document each piece, and **never** check in a 200-character one-liner. All such regexes live in `regex_lab.py`. Inline regexes in `parsers/*.py` are limited to one-liners that fit in a `# noqa`-free sentence of explanation.

### Pattern: how every regex is authored

For each pattern we ship:

1. **Named atomic fragments** — string constants, lowercase snake_case, each with a docstring explaining what character class or sub-pattern it matches and **why** it's defined separately.
2. **A `build_<name>()` function** — composes the atomics by **growing a single prefix accumulator outward from the minimal functional regex**. Every intermediate step must itself compile and match a real subset of the target syntax — we never log half-finished gibberish. We avoid re-concatenating earlier atomics by reusing the accumulator (`prefix += ...`) and capturing each step's full string with the walrus operator just for logging.
3. **A debug log line per composition step** — emitted at `DEBUG` level via `logger.debug("regex.<name>.step<n>.<label> = %s", value)`. Off by default; turned on by `OBSIDIAN_GRAPH_LOG_LEVEL=DEBUG`. Each logged string is a complete, copy-pasteable regex you could try in [regex101](https://regex101.com) directly.
4. **A test class per regex** — `test_regex_<name>.py` with positive cases, negative cases, and one parameterised "corpus" test that runs the pattern against `tests/fixtures/sample_vault/regex_corpus.md`. The builder is additionally exercised step-by-step — see the testing section below.

### Worked example — the wikilink regex

Goal: match `[[Page]]`, `[[Page|Display]]`, `[[Page#heading]]`, `[[Page#heading|Display]]`, while **not** matching `[[ ]]`, `\[\[escaped\]\]`, or tags inside code blocks (code-block stripping is done by the caller, not this regex — keep responsibilities separated).

Building outward from the minimal functional form (`[[Page]]`) and growing optional pieces inward toward the closing brackets. The accumulator `prefix` holds everything **before** `_WL_CLOSE`; each step appends one new optional fragment to it. Walrus assignments in the `logger.debug` calls let us capture each step's complete string without recomputing it.

```python
# regex_lab.py (excerpt)
import logging
import re

logger = logging.getLogger("obsidian_graph_mcp.regex_lab")

# --- atomic fragments -------------------------------------------------------

# Two literal opening brackets. Separate constant so the closing pair stays
# textually symmetric and we can later swap to a different wiki syntax in tests.
_WL_OPEN = r"\[\["
_WL_CLOSE = r"\]\]"

# The TARGET portion: one or more characters that are NOT `]`, `|`, or `#`.
# `]` ends the link; `|` introduces a display alias; `#` introduces a heading.
# Lazy quantifier `+?` because targets are typically short and we want to
# stop at the first separator rather than greedily eating a whole line.
_WL_TARGET = r"([^\]|#]+?)"

# The optional HEADING portion: `#` then anything except `]` or `|`.
# Wrapped in a non-capturing group so the outer `?` makes the whole thing optional.
_WL_HEADING = r"(?:#([^\]|]+?))?"

# The optional DISPLAY portion: `|` then anything except `]`.
# Same non-capturing wrapper trick.
_WL_DISPLAY = r"(?:\|([^\]]+?))?"

# --- composition ------------------------------------------------------------

def build_wikilink() -> re.Pattern[str]:
    """Compose the wikilink pattern outward from its minimal functional form.

    Each step is a complete, compilable regex that matches a real superset of
    the previous step's language — never half-finished gibberish.
    """
    # Step 1 — minimal functional regex: matches `[[Page]]` only.
    # `prefix` accumulates everything BEFORE the closing brackets so subsequent
    # steps can insert new optional fragments without re-concatenating atomics.
    prefix = _WL_OPEN + _WL_TARGET
    logger.debug("regex.wikilink.step1.minimal     = %s", step1 := prefix + _WL_CLOSE)
    # step1 matches: [[Page]]

    # Step 2 — add optional heading. Because `(?:...)?` is optional, every
    # string step1 matched still matches; we additionally accept [[Page#heading]].
    prefix += _WL_HEADING
    logger.debug("regex.wikilink.step2.with_heading = %s", step2 := prefix + _WL_CLOSE)
    # step2 matches: [[Page]], [[Page#heading]]

    # Step 3 — add optional display alias. Final surface:
    # [[Page]], [[Page#heading]], [[Page|Display]], [[Page#heading|Display]].
    prefix += _WL_DISPLAY
    logger.debug("regex.wikilink.step3.full         = %s", final := prefix + _WL_CLOSE)

    return re.compile(final)

WIKILINK_RE = build_wikilink()
```

With `OBSIDIAN_GRAPH_LOG_LEVEL=DEBUG` you get three log lines, each one a working regex you can paste into [regex101](https://regex101.com) on its own:

```
regex.wikilink.step1.minimal     = \[\[([^\]|#]+?)\]\]
regex.wikilink.step2.with_heading = \[\[([^\]|#]+?)(?:#([^\]|]+?))?\]\]
regex.wikilink.step3.full         = \[\[([^\]|#]+?)(?:#([^\]|]+?))?(?:\|([^\]]+?))?\]\]
```

### Patterns governed by `regex_lab.py`

| Pattern                              | Built from                                                          | Notes                                                       |
| ------------------------------------ | ------------------------------------------------------------------- | ----------------------------------------------------------- |
| `WIKILINK_RE`                        | `_WL_OPEN`, `_WL_TARGET`, `_WL_HEADING`, `_WL_DISPLAY`, `_WL_CLOSE` | See worked example above.                                   |
| `MDLINK_RE`                          | `_MD_DISPLAY`, `_MD_TARGET`, `_MD_HEADING`                          | Plus a separate `URL_SCHEME_RE` used during classification. |
| `URL_SCHEME_RE`                      | `_SCHEME_FIRST_CHAR`, `_SCHEME_TAIL`                                | RFC 3986 scheme detector.                                   |
| `INLINE_TAG_RE`                      | `_TAG_BOUNDARY`, `_TAG_BODY`                                        | `(?<!…)` lookbehind explained in fragment docstring.        |
| `FENCED_CODE_RE`                     | `_FENCE_OPEN`, `_FENCE_BODY`, `_FENCE_CLOSE`                        | DOTALL flag set in the builder, not at module top.          |
| `LATEX_INLINE_RE` / `LATEX_BLOCK_RE` | `_LATEX_DELIM_*`, `_LATEX_BODY_*`                                   | Whitespace-boundary rules called out per atomic.            |
| `H1_RE`                              | trivial — documented inline.                                        | The only pattern small enough to skip the builder ceremony. |

### Testing the builders

- **Positive corpus:** `tests/fixtures/sample_vault/regex_corpus.md` contains one labelled example per pattern variant. A parameterised test asserts every label matches its intended pattern exactly once.
- **Negative corpus:** `tests/fixtures/regex_negatives.md` contains adversarial strings that must NOT match (e.g. `[[ ]]`, `[](x.md)`, `$ x $` with leading whitespace).
- **Step-by-step monotonicity:** for each `build_<name>()`, the test runs the builder with `caplog.at_level("DEBUG")`, captures every `regex.<name>.stepN.*` line, compiles each captured pattern, and asserts:
  1. Each captured step compiles without error — catches intermediate gibberish.
  2. Every match the _previous_ step found in the positive corpus is also found by the _current_ step — the language only ever grows. This is what catches "someone silently turned an optional group into a required one".
  3. The final compiled pattern equals a frozen reference string — catches accidental atomic reordering.

## 7. Database schema

```mermaid
erDiagram
    notes ||--o{ tags : has
    notes ||--o{ links : "src"
    notes ||--o{ mermaid_blocks : contains
    notes ||--o{ latex_blocks : contains
    notes ||--o{ image_refs : references
    notes ||--|| notes_fts : indexes

    notes {
        TEXT path PK
        TEXT title
        TEXT title_lower
        TEXT stem_lower
        TEXT frontmatter_json
        REAL mtime
        INTEGER size
        TEXT parse_error
    }
    links {
        TEXT src_path FK
        TEXT link_kind  "wiki|md_vault|md_extern|url"
        TEXT target_class "vault|extern_file|url"
        TEXT target
        TEXT target_lower
        TEXT heading
        TEXT display
        INTEGER line
        TEXT target_resolved_path
    }
    tags { TEXT path FK  TEXT tag }
    mermaid_blocks { TEXT src_path FK  INT block_index  TEXT content  INT line_start  INT line_end }
    latex_blocks   { TEXT src_path FK  INT block_index  TEXT content  TEXT kind  INT line }
    image_refs     { TEXT src_path FK  TEXT image_path  INT width  INT height  INT size  TEXT sha1 }
    notes_fts      { TEXT path UNINDEXED  TEXT title  TEXT body }
```

- `PRAGMA journal_mode = WAL;` for concurrent readers/writer.
- `PRAGMA foreign_keys = ON;` so deletes cascade.
- `notes_fts` uses `tokenize='porter unicode61'`.
- Schema version stored in a `meta(key, value)` table; bumping `SCHEMA_VERSION` triggers an automatic wipe + rebuild on next start.

## 8. MCP tool surface

| Tool                  | Args                                                 | Notes                                                                                                                                                                                                                                                                                  |
| --------------------- | ---------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `get_backlinks`       | `note: str`                                          | Resolves ref → path; returns inbound links (`link_kind` included).                                                                                                                                                                                                                     |
| `get_outlinks`        | `note: str`                                          | Returns outbound links; flags `is_dead`.                                                                                                                                                                                                                                               |
| `search_notes`        | `query: str, limit=20`                               | FTS5 MATCH; returns snippet + bm25 score.                                                                                                                                                                                                                                              |
| `find_by_tag`         | `tag: str`                                           | Strips leading `#`.                                                                                                                                                                                                                                                                    |
| `find_by_frontmatter` | `key: str, value?: str`                              | Substring match (case-insensitive) on serialised value.                                                                                                                                                                                                                                |
| `find_by_path_glob`   | `pattern: str`                                       | fnmatch over `notes.path` — useful since we drop "daily_notes_in_range".                                                                                                                                                                                                               |
| `neighbors`           | `note: str, depth=2`                                 | BFS clamped 1–3, undirected.                                                                                                                                                                                                                                                           |
| `find_orphans`        | `limit=100`                                          | No resolved in or out edges.                                                                                                                                                                                                                                                           |
| `find_dead_links`     | `limit=100, kinds=['wiki','md_vault']`               | `target_resolved_path IS NULL`. Defaults to in-vault kinds; pass `kinds=['url']` etc. for external audits.                                                                                                                                                                             |
| `find_external_refs`  | `kind?: 'url'\|'extern_file', host?: str, limit=100` | Query URL or extern-file references. Only returns results for kinds whose `[links] index_*` flag is on.                                                                                                                                                                                |
| `read_note`           | `path: str`                                          | Full content + frontmatter; validates path stays inside `[vault.root, *extra_roots]` before opening. Refuses any path outside.                                                                                                                                                         |
| `obsidian_profile`    | —                                                    | Returns the active `.obsidian*/` profile metadata (attachment folder, link format, daily-notes / templates plugin folders, detected `obsidian_dir`). Useful for debugging why something is/isn't being excluded.                                                                       |
| `fetch_url_metadata`  | `url: str`                                           | **Optional, opt-in.** GET `url`, return `{status, title, meta_description, og:*, content_type, final_url, byte_count}`. Returns a structured error if `[network] allow_url_fetch=false` or the `[fetch]` extra isn't installed. Subject to `allowed_url_hosts`, timeout, and byte cap. |
| `fetch_url_text`      | `url: str, selector?: str`                           | **Optional, opt-in.** GET `url`, run through BeautifulSoup, return cleaned-up text. Optional CSS `selector` narrows the extraction. Same gating as above.                                                                                                                              |
| `find_diagrams`       | `query?: str, limit=50`                              | Lists mermaid blocks; FTS over content if `query`.                                                                                                                                                                                                                                     |
| `find_equations`      | `query?: str, limit=50`                              | Same for LaTeX.                                                                                                                                                                                                                                                                        |
| `list_image_refs`     | `note?: str`                                         | Optional; returns cached image metadata.                                                                                                                                                                                                                                               |
| `vault_stats`         | —                                                    | Counts, last rebuild, schema version, feature flags.                                                                                                                                                                                                                                   |

Resolution rule for `note` args: exact path → title (case-insensitive) → stem. Ambiguous matches return a structured error listing candidates.

Daily-note helpers from the private prototype are **dropped** as too schema-specific — `find_by_path_glob("daily/*.md")` + frontmatter date filters cover the same ground generically.

## 9. CLI

```
obsidian-graph-mcp serve [--vault PATH] [--config PATH]
obsidian-graph-mcp reindex [--vault PATH]
obsidian-graph-mcp stats
obsidian-graph-mcp search "<fts query>" [--limit N]
obsidian-graph-mcp resolve <ref>
obsidian-graph-mcp doctor          # verifies python, sqlite FTS5, watchdog, vault root, perms
```

Console-script entry point in `pyproject.toml`:

```toml
[project.scripts]
obsidian-graph-mcp = "obsidian_graph_mcp.cli:main"
```

## 10. `pyproject.toml` (skeleton)

```toml
[project]
name = "obsidian-graph-mcp"
version = "0.1.0"
description = "Local MCP server exposing an Obsidian vault as a queryable graph + full-text index."
readme = "README.md"
license = { text = "MIT" }
requires-python = ">=3.10"
authors = [{ name = "Your Name" }]
keywords = ["obsidian", "mcp", "model-context-protocol", "markdown", "knowledge-graph"]
classifiers = [
    "License :: OSI Approved :: MIT License",
    "Programming Language :: Python :: 3.10",
    "Programming Language :: Python :: 3.11",
    "Programming Language :: Python :: 3.12",
    "Programming Language :: Python :: 3.13",
    "Operating System :: OS Independent",
]
dependencies = [
    "mcp[cli]>=1.2,<2",
    "watchdog>=4,<6",
    "python-frontmatter>=1.1,<2",
    "PyYAML>=6,<7",
    "platformdirs>=4,<5",
    "tomli>=2; python_version < '3.11'",
]

[project.optional-dependencies]
images = ["Pillow>=10,<12"]
fetch  = ["httpx>=0.27,<1", "beautifulsoup4>=4.12,<5"]
dev    = ["pytest>=8", "pytest-asyncio", "ruff>=0.5", "mypy>=1.10", "pre-commit"]

[project.scripts]
obsidian-graph-mcp = "obsidian_graph_mcp.cli:main"

[project.urls]
Homepage   = "https://github.com/josh-hernandez-exe/markdown-vault-graph-mcp"
Issues     = "https://github.com/josh-hernandez-exe/markdown-vault-graph-mcp/issues"
Changelog  = "https://github.com/josh-hernandez-exe/markdown-vault-graph-mcp/blob/main/CHANGELOG.md"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/obsidian_graph_mcp"]

[tool.ruff]
line-length = 100
target-version = "py310"
```

## 10b. `.obsidian/` profile integration

Obsidian stores per-vault settings under a profile directory — `.obsidian/` by default, but users frequently maintain several (e.g. `.obsidian-desktop`, `.obsidian-mobile`, `.obsidian-work`) and point each client at one via Obsidian's `--config-dir` flag / `OBSIDIAN_CONFIG_DIR` env var. We only ever read **one** profile — the one the user on this machine actually uses — selected by `[vault] obsidian_dir` in our config (default `.obsidian`).

Files we read (all optional; missing files are silently ignored):

| File                          | Used for                                                                                                                                                                                                                                                         |
| ----------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `<profile>/app.json`          | `attachmentFolderPath` (auto-added to excludes + resolves `![[image.png]]` references); `newLinkFormat` (`shortest` / `relative` / `absolute` — biases wikilink resolution tie-breaks); `useMarkdownLinks` (informational); `alwaysUpdateLinks` (informational). |
| `<profile>/core-plugins.json` | Which core plugins are enabled — gates the next two reads.                                                                                                                                                                                                       |
| `<profile>/daily-notes.json`  | `folder` (auto-add to recognised daily-note locations); `format` (Moment.js → Python date format conversion for `find_by_path_glob` helpers).                                                                                                                    |
| `<profile>/templates.json`    | `folder` (auto-add to excludes — we don't want templates polluting search results).                                                                                                                                                                              |
| `<profile>/bookmarks.json`    | Optional: expose bookmarked notes via a `list_bookmarks()` tool.                                                                                                                                                                                                 |

We do **not** parse plugin-specific configs beyond the above (Dataview, Kanban, etc.) — that's a rabbit hole, and the index is already richer than most plugins.

Merging order at startup:

```mermaid
flowchart LR
    A[default_config.toml] --> M[merged Config]
    B[obsidian-graph-mcp.toml] --> M
    C[.obsidian profile] --> M
    D[OBSIDIAN_GRAPH_* env] --> M
    E[CLI flags] --> M
    M --> Indexer
    M --> Server
```

The TOML config can selectively override Obsidian's hints (e.g. force-exclude the daily-notes folder even though Obsidian uses it) by listing it explicitly in `[exclude] prefixes`. Conversely the user can set `obsidian_dir = ""` to opt out of profile discovery entirely — useful for non-Obsidian Markdown collections (Foam, Logseq export, plain folder of `.md` notes).

## 11. Cross-platform & corporate-environment considerations

The project must run unmodified across the typical spread of environments a knowledge worker actually encounters. Five representative profiles cover the design constraints; everything else degrades to one of these:

| Profile                                 | Python                     | Node                    | Docker               | Typical constraints                                                                       |
| --------------------------------------- | -------------------------- | ----------------------- | -------------------- | ----------------------------------------------------------------------------------------- |
| Personal Linux workstation              | system / pyenv / uv        | nvm / fnm               | yes                  | No restrictions. Devcontainer optional.                                                   |
| Personal Windows workstation            | Python from `winget` or uv | fnm via `winget`        | yes (Docker Desktop) | Long-path support may need to be enabled; devcontainer optional.                          |
| Cloud dev environment (e.g. Codespaces) | from devcontainer image    | from devcontainer image | yes                  | Ephemeral; expects everything declared in `.devcontainer/`.                               |
| Locked-down corporate laptop            | user-scope `pip` only      | possibly via `winget`   | **no**               | Run on the host; install via `pipx` / `uv tool install`. Outbound network may be proxied. |
| Shared remote VM                        | system Python              | optional                | host-only            | Keep per-user footprint small — prefer a devcontainer or `pipx --user` install.           |

Guarantees:

- **No compiled extensions required.** All deps publish manylinux/macos/windows wheels.
- **No shell-out to platform tools.** No `find`, no `grep`, no `docker`. Pure Python file walking.
- **Path handling:** always use `pathlib.Path` internally, normalise to POSIX strings (`Path.as_posix()`) before storing in SQLite. Never compare on raw `str(Path)` (mixes separators on Windows).
- **Filesystem case sensitivity:** store both the original `path` and a `path_lower` if you need case-insensitive lookup; resolution layer already uses `title_lower` / `stem_lower`.
- **Long paths on Windows:** document that users on Windows 10 < 1607 should enable LongPathsEnabled or keep vault paths short. Don't use `\\?\` prefixes ourselves.
- **OneDrive / iCloud / Dropbox synced vaults:** the watcher's debounce (500 ms) coalesces the cloud client's repeated writes. On startup `full_rebuild()` reconciles edits made while the editor was closed.
- **Corporate proxies:** the server makes **zero network calls** in its default configuration. The only network needed is at install time (`pip`/`uv` to fetch wheels) — document `--proxy` and `--index-url` for restricted environments. When the optional `[fetch]` extra is enabled, `httpx` honours `HTTPS_PROXY` / `HTTP_PROXY` env vars automatically.
- **`mcp.json` examples** for both Windows and POSIX shell paths, plus `pipx`-installed and `uv tool`-installed variants:

```jsonc
// VS Code / Cursor / Claude Desktop — pip / pipx install from a GitHub ref
{
  "servers": {
    "obsidian-graph": {
      "type": "stdio",
      "command": "obsidian-graph-mcp",
      "args": ["serve", "--vault", "${workspaceFolder}"],
    },
  },
}
```

```jsonc
// uv-managed clone
{
  "servers": {
    "obsidian-graph": {
      "type": "stdio",
      "command": "uv",
      "args": [
        "--directory",
        "/abs/path/to/obsidian-graph-mcp",
        "run",
        "obsidian-graph-mcp",
        "serve",
        "--vault",
        "${workspaceFolder}",
      ],
    },
  },
}
```

## 12. Devcontainer

`.devcontainer/devcontainer.json`:

```jsonc
{
  "name": "obsidian-graph-mcp",
  "image": "mcr.microsoft.com/devcontainers/python:1-3.12-bookworm",
  "features": {
    "ghcr.io/devcontainers/features/node:1": { "version": "lts" },
  },
  "postCreateCommand": "pip install -e '.[dev,images]' && pre-commit install",
  "customizations": {
    "vscode": {
      "extensions": [
        "ms-python.python",
        "charliermarsh.ruff",
        "GitHub.copilot-chat",
      ],
    },
  },
  "mounts": [
    "source=${localWorkspaceFolder}/examples/sample_vault,target=/workspaces/sample_vault,type=bind",
  ],
}
```

Document in `README.md`: "Open in container" → works on Codespaces, Docker Desktop (personal Windows / Linux), and corporate EC2. On the corporate laptop (no Docker), fall back to `pipx install obsidian-graph-mcp` and run on the host.

## 13. Testing strategy

- **Unit:** parsers — feed strings, assert structured output. Cover edge cases (wikilink inside fenced code, escaped `\[\[`, Markdown link with query string, mermaid with leading whitespace).
- **Integration:** `tests/fixtures/sample_vault/` mini-vault, run `full_rebuild`, assert table counts + a few targeted queries.
- **End-to-end:** spawn the CLI as a subprocess, speak JSON-RPC over stdio, call every tool. Use the [`mcp` python client](https://pypi.org/project/mcp/) test helpers.
- **CI matrix:** `python-version: ['3.10','3.11','3.12','3.13']`, `os: [ubuntu-latest, windows-latest, macos-latest]`.

## 14. Release & distribution

For v0.x the project is **not** published to any package index. Two supported install paths only:

1. **Local clone** — `git clone https://github.com/josh-hernandez-exe/markdown-vault-graph-mcp && uv sync` (or `pip install -e .`). This is the path the migration plan below uses (clone-as-submodule).
2. **Direct from GitHub** — `pipx install "git+https://github.com/josh-hernandez-exe/markdown-vault-graph-mcp@v0.1.0"` or the `uv tool install` equivalent. Pin to a tag, not `main`.

Releases are GitHub-only: tag a commit, write release notes, attach a generated CHANGELOG entry. CI builds wheels + sdist for sanity (proves the package is well-formed) and uploads them as release artefacts, but **does not** push to PyPI.

The project layout, `pyproject.toml`, hatchling build, and CI workflow are deliberately structured so that flipping the switch to PyPI later is a one-line job (add a `pypi-publish` step to `release.yml` and reserve the name) — we just don't take on that maintenance responsibility yet. Homebrew tap / scoop bucket are similarly out of scope until a PyPI release exists.

## 15. Implementation order for the agent

1. Scaffold repo (`pyproject.toml`, package skeleton, MIT license, basic README).
2. `config.py` + `db.py` with schema v1 (notes, tags, links, fts) — get `init_schema` + `stats` working.
3. `regex_lab.py` + `parsers/note.py` + `parsers/wikilink.py` → `indexer.full_rebuild` over `tests/fixtures/sample_vault`. Establish the regex-authoring discipline from §6b before any other parser lands.
4. `cli.py` with `reindex`, `stats`, `search`, `resolve`.
5. `server.py` minimal: `get_backlinks`, `get_outlinks`, `search_notes`, `read_note`, `vault_stats`.
6. `safety.py` + `watcher.py` with debounced incremental updates.
7. `parsers/mdlink.py` — add `link_kind` / `target_class` columns (schema v2), classification + extra_roots wiring.
8. `obsidian/profile.py` + `obsidian_profile` MCP tool; auto-merge into excludes.
9. `parsers/mermaid.py` + `parsers/latex.py` + tools.
10. Optional `parsers/images.py` behind `[images]` extra.
11. Optional `net/fetch.py` + `fetch_url_*` tools behind `[fetch]` extra + `[network] allow_url_fetch`.
12. Devcontainer, GitHub Actions (lint + tests + release-artefact build, no PyPI push), docs, examples.
13. Cut `v0.1.0` as a GitHub release.
