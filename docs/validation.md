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

Recorded 2026-12-02 for the section-retrieval and token-economics change
(index schema 4, 30 tools).

| Check | Result |
| --- | --- |
| Test suite | PASS: 65 tests, none skipped; optional extras installed |
| Locked suite, Linux CPython | PASS: 3.11.2, 3.12.11, 3.13.18, 3.14.10, 3.15.2 |
| Fresh resolve without the lock (Linux) | PASS: `lowest-direct` on 3.11 (mcp 2.3.0, markdown-it-py 4.3.0, watchdog 7.1.0, platformdirs 4.14.0, python-frontmatter 1.1.0); `highest` on 3.14 and 3.15 |
| Wheel install | PASS on all five Linux interpreters: fresh bare wheel, canonical and compatibility imports, schemas from both `python -m` entry points identical to the snapshot, `doctor --json`, SDK stdio discovery and synthetic search |
| Below the floor | 3.10.22 wheel install refused with a `Python>=3.11` diagnostic |
| Local matrix runner | PASS: full run. A quick run with managed Python disabled reported 3.11 PASS and 3.14 `NOT TESTED` with a reason and exit 2 |
| CI workflow | Unchanged in this revision; actionlint passed on the previous revision and was not re-run |
| Hosted CI | PASS: [run 46970022076](https://github.com/josh-hernandez-exe/markdown-vault-graph-mcp/actions/runs/46970022076) for `5e12f50`: build and all 14 Required cells (three operating systems on 3.11–3.14, plus Ubuntu `lowest-direct` and `latest`); run 46972671860 for `111d521` matched. Each ran the test suite; locked cells also ran the bare-wheel smoke test; Ubuntu 3.11 locked ran ruff and mypy. The canary reporter updated [issue 1](https://github.com/josh-hernandez-exe/markdown-vault-graph-mcp/issues/1) |
| Hosted canaries (non-blocking) | FAIL during dependency installation, before tests, for 3.15 locked, 3.x locked and 3.x latest; the same steps failed on the previous revision. Likely cause: `pillow==11.3.0` (from `Pillow>=10,<12` in the `images` and `dev` extras) has no Python 3.15 wheel. A local `--no-build` sync on 3.15 confirmed the missing wheel; a local source build succeeded. The hosted log was not read, so the exact error is unconfirmed |
| Merge rules | `NOT TESTED`; the maintainer must require the Required checks on GitHub |
| Ruff | PASS |
| mypy | PASS |
| Schema export | PASS: standalone CLI JSON matches the full stdio tool snapshot |
| Context budget | PASS: `footprint --check docs/context-budget.json`; 30 tools, 21,259 characters (about 5,315 estimated tokens), 14,120 without output schemas, instructions 272, longest description 213 |
| Retrieval eval | PASS: `scripts/eval_retrieval.py`. Dev and holdout section recall@5 and MRR 1.0; characters read to the first relevant result, sections vs whole notes, 2,486 vs 10,033 (dev) and 1,303 vs 5,514 (holdout). Negatives return no hits. Paraphrase recall 0.0, recorded and not gated |
| Storage | PASS: an index written by the previous revision (schema 3) was upgraded to schema 4 and rebuilt; warm restart skipped every note; after a deletion no orphan full-text rows or text-less sections remained; SQLite integrity, foreign-key and both FTS5 integrity checks passed |
| Tool allow-list | PASS over stdio: a 5-name `OBSIDIAN_GRAPH_TOOLS` lists only those tools and an unlisted call fails; an unknown name stops startup with exit 1 |
| Usage ledger | PASS over stdio: off by default (no directory created); when enabled, 4 calls and 1 error were summarized, the ledger was outside the vault, and none of the query, URL, note title or heading strings appeared in it |
| Optional extras | PASS: image dimensions and hash; URL extraction with an in-memory HTTP transport only |
| Instruction mirror drift test | PASS; a deliberately modified mirror is detected |
| Markdown relative links | PASS: 81 local CommonMark links, including heading anchors, across 30 public guides, agent pointers and docs |
| Renamed-repository reference scan | PASS |

## Synthetic benchmark

These are local timings, not a performance guarantee. Both revisions ran three
times on the same machine: Linux, 2 CPUs, Python 3.14.10, SQLite 3.54.1 with
FTS5. Command: `uv run --isolated --locked --extra dev python scripts/benchmark.py`.

| Revision | Notes | Sections | Cold index | Warm start | Median note search | Median section search | Index |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Previous (schema 3) | 10,000 | — | 21.96–22.57 s | 0.60–0.65 s | 17.7–27.2 ms | — | — |
| This revision | 10,000 | 10,000 | 10.79–11.00 s | 0.61–0.75 s | 8.0–8.2 ms | 11.8–13.0 ms | 7.2 MB |
| This revision, `--notes 2000 --sections 11` | 2,000 | 22,000 | 4.05 s | 0.14 s | 2.9 ms | 4.1 ms | 7.5 MB |

A separate 2,000-note run with ten headed sections per note took 4.3 s cold
with the previous revision and 4.8 s with this one. The index is about three
times larger (3.1 MB to 9.8 MB) because section text is indexed in addition to
note text. An earlier, slower recording of the previous revision (41.29 s cold)
came from a noisier run and is superseded by the table above.

## Clients and platforms

| Area | Status |
| --- | --- |
| Linux SDK stdio | TESTED: native workspace command and arguments, current discovery and classic initialize. All 30 tools called; 28 succeeded and the two default-denied URL fetches returned `fetch_unavailable`. Every result was one compact text block |
| Linux watcher | TESTED: real file create, edit, rename and delete reflected in stdio note search, section search and backlinks without restarting |
| Linux SDK in-process | TESTED: synthetic vaults; search, sections, properties, journal dates, aliases, graph edits and paged reads |
| VS Code Copilot, interactive, including the `.mcp.json` `tools` field | `NOT TESTED` |
| VS Code legacy Local harness, interactive | `NOT TESTED` |
| Claude Code, interactive | `NOT TESTED` |
| Whether clients pass `structuredContent`, the text block or `outputSchema` to the model | `NOT TESTED` |
| Obsidian application | `NOT TESTED` |
| Other MCP clients | `NOT TESTED` |
| Windows | Hosted CI only: `windows-latest`, Python 3.11–3.14, test suite and bare-wheel smoke test PASS (run above). Interactive clients `NOT TESTED` |
| macOS | Hosted CI only: `macos-latest`, Python 3.11–3.14, test suite and bare-wheel smoke test PASS (run above). Interactive clients `NOT TESTED` |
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
uv run obsidian-graph-mcp footprint --check docs/context-budget.json
uv run python scripts/eval_retrieval.py
uv run --isolated --locked --extra dev python scripts/benchmark.py
uv run --isolated --locked --extra dev python scripts/benchmark.py --notes 2000 --sections 11
uv build
python scripts/check_public_tree.py --dist dist --history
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
