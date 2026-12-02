---
paths:
  - "src/markdown_vault_graph_mcp/safety.py"
  - "src/markdown_vault_graph_mcp/server.py"
  - "src/markdown_vault_graph_mcp/cli.py"
  - "src/markdown_vault_graph_mcp/indexer.py"
  - "src/markdown_vault_graph_mcp/db.py"
  - "src/markdown_vault_graph_mcp/net/**"
  - "src/markdown_vault_graph_mcp/ledger.py"
  - "tests/test_safety.py"
---
# Security guardrails

- Re-resolve paths and check containment immediately before every note-file read; never trust an indexed link as authorization.
- Never write note files. Keep SQLite and logs outside the notes root; reject an explicitly configured index path inside it.
- Keep stdout protocol-only. Do not log note content, credentials, or full note paths at INFO.
- Bound reads and tool output. Return stable structured errors; never turn a failed read into a success-shaped result.
- The usage ledger stays off by default, enabled only per process, outside note roots, and never records arguments, paths or note text.
- URL fetches remain opt-in, separately installed and host-validated. Do not add implicit network access.
- Extend security tests for path traversal, symlinks, permissions and malformed input; do not weaken a failing test.
