# Python environments

Required CPython: 3.11, 3.12, 3.13, 3.14

These are **CI targets**, not a claim that every OS has passed. CI runs the
locked suite and the same built wheel on Ubuntu, Windows and macOS. CPython
3.15 and the latest stable 3.x are experimental on Linux. See the [validation
handoff](../handoff.json) for actual results and the [support decision](decisions/0001-python-support.md)
for promotion criteria. PyPy, free-threaded and 32-bit builds: **NOT TESTED**.

## If your system Python is older

The host can have Python 3.9 (or no system Python). Install
[uv](https://docs.astral.sh/uv/getting-started/installation/) on the **MCP
host**, then choose a supported interpreter. From a reviewed checkout:

```sh
uv python install 3.14
uv tool install --python 3.14 .
obsidian-graph-mcp --vault examples/sample_vault doctor --json
```

For a disposable tool install, use a real, reviewed tag or commit instead of
`REVISION` below, and run from the desired notes workspace:

```sh
uvx --python 3.14 --from "git+https://github.com/josh-hernandez-exe/markdown-vault-graph-mcp@REVISION" obsidian-graph-mcp --vault . serve
```

The interpreter and package downloads are installation steps, not MCP server
network access. With downloads blocked, `uv python find --no-project
--python-preference only-system ">=3.11"` checks whether a suitable system
interpreter exists. If none does, use an approved OS package manager (e.g.
winget on Windows), or run the MCP host and server together in a dev container
or remote workspace with a supported interpreter. These fallback environments:
**NOT TESTED**. Installing directly into Python 3.10 or earlier is not a
workaround: the wheel was rejected on Linux CPython 3.10.22 with a
`Python>=3.11` installer diagnostic, before the CLI ran.

SQLite must support UPSERT (3.24.0+) and JSON functions. Run `doctor --json`
to check the linked library, not a separate `sqlite3` executable. Standard CI
interpreters must also provide FTS5; other builds can use the slower simple
substring search. Advanced FTS syntax requires FTS5.
