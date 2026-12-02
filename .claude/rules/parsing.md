---
paths:
  - "src/markdown_vault_graph_mcp/parsers/**"
  - "src/markdown_vault_graph_mcp/regex_lab.py"
  - "src/markdown_vault_graph_mcp/indexer.py"
  - "tests/test_parsers.py"
  - "tests/test_indexer.py"
---
# Parsing and link-resolution guardrails

- Mask code fences, indented/inline code and comments before extracting links or tags; preserve source lines.
- Add focused positive and negative parser tests for every new syntax or regex.
- Use the rules in `docs/link-resolution.md`; retain candidate paths and report ties.
- Update parser or resolution documentation and the generated wire schemas when behavior or outputs change.
- Test frontmatter dates, BOM/CRLF, malformed metadata, code regions and paths with spaces where relevant.
