# Architecture

```mermaid
flowchart LR
    subgraph Client["MCP Client (Copilot / Claude / Cursor)"]
        Chat[Chat UI]
    end

    subgraph Server["obsidian-graph-mcp (stdio child process)"]
        FM[MCPServer stdio transport]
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
    MCP->>FS: reconcile Markdown files using mtime, size, effective config
    MCP->>DB: upsert changed, delete missing, resolve links
    MCP->>FS: start watchdog Observer (recursive)
    VSCode->>MCP: tool/call get_backlinks("foo")
    MCP->>DB: SELECT … WHERE target_resolved_path=?
    MCP-->>VSCode: JSON result
    FS-->>MCP: file modified event
    MCP->>MCP: debounce 500ms
    MCP->>DB: incremental_update(path)
```

## Modules

| Module             | Responsibility                                                             |
| ------------------ | -------------------------------------------------------------------------- |
| `cli`              | Argparse front-end: `serve`/`reindex`/`stats`/`search`/`resolve`/`doctor`/`tools`/`footprint`/`ledger`. |
| `config`           | Layered config: defaults → TOML → env → CLI flags.                         |
| `db`               | SQLite DAO; note and section FTS5 tables when available, otherwise an explicit substring search fallback; schema rebuild via `SCHEMA_VERSION`. |
| `indexer`          | Walks the vault, drives parsers, reconciles deletions.                     |
| `server`           | SDK v2 `MCPServer("obsidian-graph")`, instructions, schemas, the tool allow-list, compact results, error results and tool annotations. |
| `economics`        | Tool-definition footprint measurement and budget checks.                   |
| `ledger`           | Opt-in local usage ledger: tool name, outcome, result size, elapsed time.  |
| `watcher`          | Debounced `watchdog` observer.                                             |
| `parsers/*`        | Stateless pure functions: `(text, path) → structured records`.             |
| `obsidian/profile` | Reads the active `.obsidian/` profile.                                     |
| `net/fetch`        | OPTIONAL `httpx + bs4` wrapper, double-gated.                              |
| `regex_lab`        | Centralised, debug-loggable regex builders.                                |
| `safety`           | Path containment checks against the vault root + `extra_roots`.            |

## Sections and data flow

Each indexed note is also split into heading sections (see
[parsers](parsers.md#sections-parserssectionspy)). The `sections` table holds line ranges,
heading paths and versions; `sections_fts` holds the context (title and heading
path) and body for ranking. Full-text rows use the `notes.id` or `sections.id`
of their source row as their rowid, so replacing one note is an indexed lookup
rather than a scan of the full-text table. Both are replaced inside the same
per-note transaction as the note row, so search never sees a note without its
sections. Sections are split using the same CommonMark parse that masks code,
so each note is parsed once. Deleting a note removes its full-text rows by id
before the note row, whose foreign keys cascade to the other tables.

Everything above runs on the local machine. What leaves it is decided by the
MCP client: tool results (passages, snippets, paths) are returned to the client,
which may send them to its model provider. Smaller, cited results reduce what is
sent; they do not change who receives it. See [clients](clients.md).
