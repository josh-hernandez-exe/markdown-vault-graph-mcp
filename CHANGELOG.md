# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- Moved the stdio server/client to MCP SDK v2; added native VS Code Copilot
  registration, tool annotations, and structured domain errors.
- Minimum Python is now 3.11 (was 3.10). `uv.lock` records the development environment.
- Default indexes are per vault in the user cache. Warm starts reconcile
  mtime/size; schema or effective configuration changes trigger reindexing.
- Natural text is now the default search mode. Pass `mode="fts"` (CLI:
  `--mode fts`) for FTS5 operators. Note reads are paged and limited to Markdown.
- Added configurable journal dates, profiles, property/tag discovery and
  explicit ambiguous link results. Non-code links retain source line numbers.
- Renamed the Python package to `markdown_vault_graph_mcp`. Existing
  `obsidian_graph_mcp` imports, the `obsidian-graph-mcp` distribution and
  command, and existing workspace registrations continue to work.
- Index schema 4 adds heading sections; the first start after upgrading
  rebuilds the index automatically. Full-text rows are now keyed by note and
  section id, so re-indexing a note no longer scans the whole full-text table;
  a synthetic 10,000-note cold index took about half as long.
- Every tool result, including errors, now has one compact JSON text block
  equal to `structuredContent`; list results are `{"result": [...]}` in that
  block instead of one text block per item.
- Startup fails with an error for an unknown name in the tool allow-list.

### Added

- `search_sections` and `read_section`: cited heading sections
  (`path#Lstart-Lend`, heading path, content version) with a character budget,
  continuation and `stale_citation`, `ambiguous_heading`, `too_large` and
  `invalid_arguments` errors. CLI: `search --sections`.
- Server instructions, and a `[server] tools` / `OBSIDIAN_GRAPH_TOOLS`
  allow-list for the registered tools.
- `footprint` command and `docs/context-budget.json`, checked by tests, for
  tool-definition size. Opt-in usage ledger (`serve --ledger` or
  `OBSIDIAN_GRAPH_LEDGER=1`) and `ledger` summary; it records sizes, outcomes
  and timing only and cannot be enabled from TOML.
- Synthetic retrieval evaluation (`scripts/eval_retrieval.py`) with thresholds
  fixed before measurement, plus client-scope, token-economics and design
  decision documentation.
- Added Python 3.14 to the required CI matrix without raising the 3.11 floor;
  added isolated wheel tests, dependency-bounds checks and non-blocking
  3.15/latest-stable canaries. `doctor --json` checks SQLite's version and JSON support.
- Added canonical `AGENTS.md`, concise Copilot/Claude pointers, mirrored
  path-scoped rules, and tests that detect drift.
- Added link-resolution, security, dependency and validation references.
- Initial scaffold: indexer, SQLite + FTS5 schema, MCP stdio server, watcher.
- Parsers for wikilinks, Markdown links, Mermaid blocks, LaTeX equations, images.
- Obsidian profile (`.obsidian/`) auto-discovery.
- Optional `[images]` and `[fetch]` extras.
