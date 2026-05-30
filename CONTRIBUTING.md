# Contributing

Thanks for your interest. This is a small, focused project. Please:

1. Open an issue describing your proposed change before opening a large PR.
2. Run `ruff check .` and `pytest` locally before submitting.
3. Add tests for any parser or schema change.
4. Keep regexes inside `regex_lab.py` and follow the authoring discipline documented there.

## Development setup

```bash
git clone https://github.com/josh-hernandez-exe/obsidian-graph-mcp
cd obsidian-graph-mcp
pip install -e ".[dev]"
pytest
```
