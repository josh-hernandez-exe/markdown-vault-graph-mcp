# Compatibility notes — checked 2026-12-02

| Primary source | Finding used here |
|---|---|
| [MCP versioning](https://modelcontextprotocol.io/specification/versioning) | `2026-07-28` is the current revision. The SDK handles discovery, version negotiation and classic initialization; the application does not implement JSON-RPC by hand. |
| [Python SDK](https://py.sdk.modelcontextprotocol.io/) and [migration guide](https://py.sdk.modelcontextprotocol.io/migration/) | v2 uses `MCPServer`, `Client`, and snake-case Python model fields. The SDK docs require 3.11+ even though [mcp 2.3.0 metadata](https://pypi.org/pypi/mcp/2.3.0/json) permits 3.10. |
| [watchdog](https://pypi.org/pypi/watchdog/7.1.1/json), [platformdirs](https://pypi.org/pypi/platformdirs/4.14.9/json) | Both require Python 3.11+. This determines the package floor; it is not just a lint target. Python 3.11 also provides `tomllib`. |
| [markdown-it-py](https://pypi.org/project/markdown-it-py/), [python-frontmatter](https://pypi.org/project/python-frontmatter/), [PyYAML](https://pypi.org/project/PyYAML/) | 4.3.0, 1.3.0 and 6.0.4 respectively. Block tokenization, frontmatter parsing and YAML loading remain local. See the [lockfile](../uv.lock) for the resolved environment. |
| [VS Code MCP configuration](https://code.visualstudio.com/docs/agents/reference/mcp-configuration) | Workspace-root `.mcp.json` with `mcpServers` is the portable Copilot format. `.vscode/mcp.json` with `servers` is the legacy editor-managed format; they are not interchangeable. |
| [VS Code MCP configuration](https://code.visualstudio.com/docs/agents/reference/mcp-configuration) | A portable server entry's `tools` list limits which server tools are available and does not bypass approvals. The Local harness (`.vscode/mcp.json`) is deprecated, with removal planned for February 2027. |
| [Claude Code MCP](https://code.claude.com/docs/en/mcp) | Scopes: local (default, `~/.claude.json` per project), project (`.mcp.json`, approval required), user; local wins over project over user. Output: warning above 10,000 tokens, `MAX_MCP_OUTPUT_TOKENS` default 25,000, text results over 50,000 characters saved to a file. Instructions and upfront tool descriptions are cut at 4,096 characters. Tool search (default) loads tool names and server instructions first. `CLAUDE_PROJECT_DIR` is set for stdio servers. |
| [SQLite FTS5](https://sqlite.org/fts5.html) | `bm25()` sorts better matches first in ascending order; `snippet()` supplies excerpts. `doctor` checks the actual SQLite binary and reports the search engine. |

This is an update to an existing MIT project, not a new clean-room provenance
claim. It keeps the package/command name, the original tool names and optional
extras. The new cache does not reuse the old, shared application-data index.
The first startup creates a fresh index; remove an obsolete cache **only**
after verifying its location and the replacement.

The repository is `josh-hernandez-exe/markdown-vault-graph-mcp`; the Python
implementation and preferred import are `markdown_vault_graph_mcp`. The
distribution and console command are still `obsidian-graph-mcp`. Existing
`obsidian_graph_mcp` imports and `python -m obsidian_graph_mcp` continue to work.

## Interpreter and installer checks

- The [devguide](https://devguide.python.org/versions/) records Python 3.10
  EOL on 2026-10-01 and 3.15 release on 2026-10-09. Reviewed porting guidance
  for [3.14](https://docs.python.org/3.14/whatsnew/3.14.html#porting-to-python-3-14)
  and [3.15](https://docs.python.org/3.15/whatsnew/3.15.html#porting-to-python-3-15).
  MCP 2.3.0 lists classifiers through 3.14; python-frontmatter 1.3.0 only
  through 3.13. Neither is an upper bound. Actual suite and wheel runs are
  more informative than classifiers.
- [setup-python](https://github.com/actions/setup-python/blob/v5/docs/advanced-usage.md)
  accepts `3.x` with `check-latest: true` and `allow-prereleases: false`
  to request the newest stable CPython 3 offered for the runner, rather than a
  hard-coded minor or the first locally cached match.
- Verified with uv 0.13.12 using a disposable package requiring `packaging>=24`
  and a lock pinning 24.0. `uv run --locked` imported 24.0;
  `uv tool run --isolated --from .` (the `uvx` interface) and
  `uv tool install .` both installed 26.4. Like pip/pipx, these consumer
  installs do **not** reproduce a project's `uv.lock`. See [uv tools](https://docs.astral.sh/uv/concepts/tools/).
- [SQLite 3.24.0](https://sqlite.org/releaselog/3_24_0.html) introduced the
  targeted UPSERT used for notes and metadata. Numeric property filters also
  need [JSON functions](https://sqlite.org/json1.html); `doctor --json` probes
  the library for them. On a 3.24.0 build with JSON1 and FTS5 enabled, the
  index schema, a repeated note UPSERT, ranked snippet search and numeric
  property query all succeeded. This verifies the SQL, not every combination
  of Python and SQLite. The FTS5 check is separate from the SQL syntax floor.

## Known boundaries

- Pure Markdown defaults to both Markdown links and wikilinks for compatibility
  with VS Code note-taking workflows. This is not a full Obsidian renderer or
  a guarantee of matching Obsidian's tie-breaking. See the [resolution rules](tools-reference.md).
- Search is lexical, not semantic; reworded queries can miss (see the
  [evaluation](token-economics.md#retrieval-evaluation)). Without FTS5, simple search uses a
  case-insensitive substring scan ordered by path; hits report `engine:
  "substring"` and `score: null`. Advanced FTS syntax returns a tool error.
  Date tools query recorded dates, not file edit history.
- File changes with identical mtime and size require a forced `reindex`.
  Obsidian/plugin settings are read on startup. The watcher processes note-file
  events, not directory-only moves; restart or reconcile after a folder reorganization.
- Tool hints are descriptions, not access control. The local preflight is not a
  forensic review of past Git blobs or evidence of publication rights.
- The [validation report](validation.md) distinguishes protocol tests from interactive
  client acceptance. Never infer desktop compatibility from a Linux CI run.
