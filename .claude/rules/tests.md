---
paths:
  - "tests/**"
  - "scripts/**"
---
# Test and fixture guardrails

- Use invented content only (gardening, cooking, a fictional story or project); use example.com and documentation IP ranges.
- Exercise MCP behavior through the official stdio client as well as focused unit tests.
- Keep `docs/tool-schemas.json` synchronized with `tools/list`; intentional contract changes require a changelog entry.
- Test changes to indexing, references, dates and profiles with isolated temporary vaults.
- Keep public-tree and agent-instruction drift checks runnable without a private vault or external denylist.
