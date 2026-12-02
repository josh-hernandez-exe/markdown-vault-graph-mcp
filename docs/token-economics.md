# Token economics

This page covers how much model context the server costs, how that is kept in
check, and what has and has not been measured. Every number below was produced
by a command in this repository on synthetic data.

## Units

Sizes are **characters of compact JSON** (`separators=(",", ":")`). Token
figures are `ceil(chars / 4)`, labelled `est_tokens`: a rough estimate, not a
tokenizer and not a billing figure. Code, URLs and non-Latin text tokenize
differently. Compare characters with characters.

## Where context goes

1. **Tool definitions.** Clients that load tools upfront send every tool's
   name, description and schemas with each model request. Some clients defer
   them (Claude Code's tool search loads names and server instructions first),
   so the full list is an upper bound, not a per-request fact.
2. **Server instructions.** A short `instructions` string (272 characters)
   tells agents to search sections, cite, read only what they need and treat
   note text as data.
3. **Tool results.** What the agent actually asked for. This is usually the
   largest cost and the one a retrieval design controls.

## Tool-definition footprint

```sh
obsidian-graph-mcp footprint                       # whole list
obsidian-graph-mcp footprint --per-tool            # one row per tool
obsidian-graph-mcp footprint --tools search_sections,read_section
obsidian-graph-mcp footprint --check docs/context-budget.json
```

The command builds the server against an empty temporary folder, so it needs no
vault and reads no notes. Measured on 2026-12-02:

| Tool list | Tools | Characters | est_tokens | Without output schemas |
|---|---|---|---|---|
| Previous snapshot (`c8dce49`) | 28 | 17,088 | 4,272 | 12,315 |
| All tools | 30 | 21,259 | 5,315 | 14,120 |
| Retrieval allow-list (5 tools, below) | 5 | 5,645 | 1,412 | 2,996 |

The two section tools add 4,169 characters: `search_sections` 2,397 (1,448 of
it output schema) and `read_section` 1,772. The smallest tool is
`vault_stats` at 328. The retrieval allow-list is
`search_sections, read_section, resolve_note, get_backlinks, get_outlinks`;
configure it with `[server] tools` or `OBSIDIAN_GRAPH_TOOLS`
([configuration](configuration.md#tool-allow-list)). It removes 73% of the
tool-definition characters while keeping cited retrieval and link navigation.

Whether a client forwards `outputSchema` to its model is `NOT TESTED`, so both
totals are reported.

## Budget

[`context-budget.json`](context-budget.json) sets upper limits for the full
list. `tests/test_economics.py` and the CI test run fail when it is exceeded;
`footprint --check` exits 1 and names each violation.

| Key | Limit | Current |
|---|---|---|
| `max_tools` | 30 | 30 |
| `max_tools_list_chars` | 22,500 | 21,259 |
| `max_tools_list_without_output_schemas_chars` | 15,000 | 14,120 |
| `max_instructions_chars` | 400 | 272 |
| `max_description_chars` | 240 | 213 |
| `max_tool_chars` | 2,500 | 2,397 |

Keys starting with `_` are comments; any other unknown key is reported as a
violation so a typo cannot silently disable a limit. Adding a tool or growing a
schema past a limit requires raising that limit **in the same change**, with
the reason in the commit body. Prefer an allow-list or a smaller schema first.

## Results

- **Bounded passages.** `search_sections` returns cited sections with at most
  `max_chars` (default 4,000) of passage text in total, filled in rank order;
  `max_chars=0` returns citations only. `read_section` continues one section
  with `offset`. Compare `read_note`, which returns up to 60,000 bytes per page.
- **One compact text block.** Every result carries a single text block equal to
  `structuredContent` in compact JSON. Previously the SDK's text fallback was
  indented JSON, and list results produced one text block per item. Measured
  on `tests/fixtures/eval_vault` with
  [this method](#reproducing-the-numbers):

  | Call | Compact | Indented (2 spaces) |
  |---|---|---|
  | `search_notes("tomato")` | 1,033 | 1,233 |
  | `search_sections("tomato")` | 2,228 | 2,929 |
  | `get_backlinks("Tomatoes")` | 162 | 232 |
  | `read_note("Garden/Tomatoes.md")` | 1,248 | 1,305 |
  | `read_section(..., heading="Pests")` | 472 | 534 |

  A client that forwards both `structuredContent` and the text block still sees
  the content twice; which one each client forwards is `NOT TESTED`.

## Retrieval evaluation

`scripts/eval_retrieval.py` indexes the synthetic
[`eval_vault`](../tests/fixtures/eval_vault/) (12 notes on gardening, cooking,
workshop and sky topics) and runs the judgments in
[`retrieval_eval.json`](../tests/fixtures/retrieval_eval.json) at `k = 5`.
For each query it records whether the judged section appears, its reciprocal
rank, whether section hits cover the judged notes as well as note search does,
and **characters to first relevant**: the passage characters an agent reads, in
rank order, up to and including the first relevant hit, compared with reading
whole notes from `search_notes` in the same way.

```sh
uv run python scripts/eval_retrieval.py   # exits 1 on any threshold violation
```

Thresholds were fixed in the judgments file before the first measurement:
section recall@5 ≥ 0.85, MRR ≥ 0.7, section note-recall not below note
search, zero hits for negative queries, and a characters ratio ≤ 0.5.
`tests/test_retrieval_eval.py` enforces them. Results on 2026-12-02 (FTS5):

| Split | Queries | Section recall@5 | MRR | Chars to first relevant (sections / notes) | Ratio |
|---|---|---|---|---|---|
| dev | 14 | 1.0 | 1.0 | 2,486 / 10,033 | 0.248 |
| holdout | 8 | 1.0 | 1.0 | 1,303 / 5,514 | 0.236 |
| negative | 3 | 0 hits | | | |
| paraphrase (reported, not gated) | 4 | 0.0 | 0.0 | | |

What this does and does not show:

- On keyword queries, cited sections reached the right passage with about a
  quarter of the characters of whole notes. That is the design's claim, and it
  is now a regression test.
- The corpus is small, synthetic and written alongside the code; 1.0 means
  "no regression on these cases", not real-world quality. Characters are a
  proxy; no model or tokenizer was involved.
- Paraphrased queries ("squeaky bike chain") find nothing, because simple mode
  requires every term. Agents can retry with fewer terms or `mode="fts"` with
  `OR`. Embeddings remain a non-goal for now
  ([ADR 0002](decisions/0002-section-retrieval-and-context-budgets.md)).
- Change a threshold only with a recorded reason here and in the commit body.
  Do not tune the thresholds or judgments to the current results.

## Usage ledger

The ledger measures real use without recording content. Enable it per process
(`serve --ledger` or `OBSIDIAN_GRAPH_LEDGER=1`), use the client normally, then:

```sh
obsidian-graph-mcp --vault /path/to/notes ledger
```

The summary lists calls, errors, total and mean result characters, estimated
tokens and mean elapsed milliseconds per tool, plus a count of skipped partial
lines. To compare two setups (for example all tools versus the retrieval
allow-list), run each for a similar task mix, delete or move `ledger/` in
between, and compare result characters per task. Fields and privacy are
described in [security](security.md#usage-ledger).

## Reproducing the numbers

- Footprint: the `footprint` commands above.
- Previous snapshot: `git show c8dce49:docs/tool-schemas.json`, measured with
  `markdown_vault_graph_mcp.economics.footprint(tools, None)`.
- Result sizes: call each tool through the SDK `Client` against
  `build_server(load_config(vault_root=tests/fixtures/eval_vault, db_path=...))`,
  then compare the text block length with
  `json.dumps(structured_content, indent=2)` (for list results, the
  `result` array).
- Eval: `uv run python scripts/eval_retrieval.py`.
