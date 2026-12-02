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
| `cli`              | Argparse front-end: `serve`/`reindex`/`stats`/`search`/`resolve`/`doctor`. |
| `config`           | Layered config: defaults → TOML → env → CLI flags.                         |
| `db`               | SQLite DAO; FTS5 when available, otherwise an explicit substring search fallback; schema rebuild via `SCHEMA_VERSION`. |
| `indexer`          | Walks the vault, drives parsers, reconciles deletions.                     |
| `server`           | SDK v2 `MCPServer("obsidian-graph")`, schemas, error results and tool annotations. |
| `watcher`          | Debounced `watchdog` observer.                                             |
| `parsers/*`        | Stateless pure functions: `(text, path) → structured records`.             |
| `obsidian/profile` | Reads the active `.obsidian/` profile.                                     |
| `net/fetch`        | OPTIONAL `httpx + bs4` wrapper, double-gated.                              |
| `regex_lab`        | Centralised, debug-loggable regex builders.                                |
| `safety`           | Path containment checks against the vault root + `extra_roots`.            |
