@../AGENTS.md

## Claude Code

- Path-specific rules are mirrored in `.github/instructions/` and `.claude/rules/`.
  Update both copies together; `tests/test_agent_instructions.py` checks for drift.
- Run the full test suite and synthetic benchmark as bounded commands; inspect
  their output before reporting results.
