# Validation report

This report records what a maintainer actually ran, separately from what CI is
configured to run. It is maintained by hand. The server, CLI and CI do not read
or update it.

A result applies only to the environment named in its row. Anything not
exercised is `NOT TESTED`. Do not infer Windows, macOS or interactive-client
compatibility from a Linux run. For declared targets, see
[Python environments](environments.md). For upstream facts and known
limitations, see [verified facts](verified-facts.md).

- **Scope:** the existing public Markdown server only. This report does not
  cover a private migration, publication or a license change.
- **MCP protocol:** `2026-07-28`

## Latest recorded run

| Check | Result |
| --- | --- |
| Test suite | PASS: 47 tests |
| Locked suite, Linux CPython | PASS: 3.11.2, 3.12.11, 3.13.18, 3.14.10, 3.15.2 |
| Fresh resolve without the lock (Linux) | PASS: `lowest-direct` on 3.11; `highest` on 3.14 and 3.15 |
| Wheel install | PASS on all five Linux interpreters: fresh bare wheel, canonical and compatibility imports, identical schemas from both `python -m` entry points, `doctor --json`, SDK stdio discovery and synthetic search |
| Below the floor | 3.10.22 wheel install refused with a `Python>=3.11` diagnostic |
| Local matrix runner | PASS: full run. A quick run with managed Python disabled reported 3.11 PASS and 3.14 `NOT TESTED` with a reason and exit 2 |
| CI workflow | actionlint PASS; hosted execution and issue reporting `NOT TESTED` |
| Merge rules | `NOT TESTED`; the maintainer must require the Required checks on GitHub |
| Ruff | PASS |
| mypy | PASS |
| Schema export | PASS: standalone CLI JSON matches the full stdio tool snapshot |
| Storage | PASS: base-revision schema upgrade, stale FTS cleanup, warm restart, SQLite integrity and foreign-key checks |
| Optional extras | PASS: image dimensions and hash; URL extraction with an in-memory HTTP transport only |
| Instruction mirror drift test | PASS; a deliberately modified mirror is detected |
| Markdown relative links | PASS: 46 local CommonMark links in public guides, agent pointers and docs, including the archive |
| Renamed-repository reference scan | PASS |

## Synthetic benchmark

These are local timings, not a performance guarantee.

| Field | Value |
| --- | --- |
| Command | `uv run --isolated --locked --extra dev python scripts/benchmark.py` |
| Environment | Linux, Python 3.14, SQLite FTS5 |
| Notes | 10,000 |
| Cold index | 41.29 s |
| Warm start | 1.186 s |
| Median search | 35.957 ms |

## Clients and platforms

| Area | Status |
| --- | --- |
| Linux SDK stdio | TESTED: native workspace command and arguments, current discovery and classic initialize. All 28 tools called, including default-denied URL fetches |
| Linux watcher | TESTED: real file create, edit, rename and delete reflected in stdio search and graph results without restarting |
| Linux SDK in-process | TESTED: synthetic vaults; search, properties, journal dates, aliases, graph edits and paged reads |
| VS Code Copilot, interactive | `NOT TESTED` |
| VS Code legacy Local harness, interactive | `NOT TESTED` |
| Obsidian application | `NOT TESTED` |
| Other MCP clients | `NOT TESTED` |
| Windows | `NOT TESTED` |
| macOS | `NOT TESTED` |
| PyPy, free-threaded and 32-bit builds | `NOT TESTED` |
| Dev container, remote host and winget fallbacks | `NOT TESTED`. Dockerfile selection was checked statically. Post-create sync and Git hook installation passed in a disposable Linux checkout, not a container |
| Private-vault parity | `NOT TESTED` |

## Reproduce

```sh
uv sync --locked --extra dev
uv run pytest -q
python scripts/test_matrix.py
uv run ruff check .
uv run mypy --ignore-missing-imports src/markdown_vault_graph_mcp
uv build
python scripts/check_public_tree.py --dist dist
```

## Before retiring an older installation

Test known queries side by side and make a real call in the destination client.
Keep the old registration and index for rollback.

## Before publication

Review the tree, history, built artifacts, rights and identity. Run the local
preflight with a private external denylist. Maintainer approval is required.

## Updating this report

After a validation run, update the affected rows. Record interpreter patch
versions and exactly what was exercised. Change a `NOT TESTED` row only when
there is evidence, such as a hosted CI run for the revision or a real tool call
in that client. Use synthetic data only; never record private paths or note
content.
