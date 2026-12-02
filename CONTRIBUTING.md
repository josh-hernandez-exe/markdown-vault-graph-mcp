# Contributing

Thanks for your interest. This is a small, focused project. Please:

1. Open an issue describing your proposed change before opening a large PR.
2. Run `uv run ruff check .`, `uv run mypy --ignore-missing-imports src/markdown_vault_graph_mcp`,
   and `uv run pytest -q` before submitting.
3. Add tests for any parser or schema change.
4. Keep regexes inside `regex_lab.py` and follow the authoring discipline documented there.
5. Update [AGENTS.md](AGENTS.md) when contributor workflows change. Keep the
   matching `.claude/rules/` and `.github/instructions/` files synchronized;
   the drift-guard test checks their body and path globs.

## Development setup

```bash
git clone https://github.com/josh-hernandez-exe/markdown-vault-graph-mcp
cd markdown-vault-graph-mcp
uv sync --locked --extra dev
uv run pytest
```

For the [Python matrix](docs/environments.md), run `python scripts/test_matrix.py`
with any Python 3.11+ and `uv` on PATH (or bootstrap with `uv run --no-project
--python 3.14 python scripts/test_matrix.py`). Add `--quick` for the endpoints.
The runner probes the interpreter separately, then executes
`uv run --isolated --locked --extra dev --python <version> python -m pytest -q`
so the checkout's `.venv` is not switched. Exit 0 means every requested version
passed, 1 means a dependency/install/test failure and 2 means incomplete
coverage (`NOT TESTED` with the provisioning error). CI additionally tests
the wheel outside the checkout and resolves unlocked consumer dependencies.
Keep `filterwarnings = ["error"]`; document the reason for any narrow exception.

Use synthetic notes and `example.org` URLs in issues, tests and docs. Do not
paste real vaults, local configurations or logs containing note text.
Before sharing a release, build and run the public-tree check with a private
denylist stored **outside** this repo:

```sh
uv build
python scripts/check_public_tree.py \
  --dist dist \
  --history \
  --denylist PATH
```

The check looks for absolute home paths, common key/token formats and literal
denylist terms. It is not a comprehensive secret scanner or a rights review.
Review the tree, distribution contents and history before publishing.
