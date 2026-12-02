# 0002: Cited section retrieval and context budgets

## Context

The goal is local-first retrieval that is reusable across machines, projects
and AI clients without publishing the notes it searches, and that spends as
little model context as practical. Whole-note results and a growing tool list
both cost context on every request. This project already provides the local
part: a per-vault index outside the notes, read-only tools, stdio transport and
explicit configuration. A source profile maps to an existing registration:
`--vault`, the folder's optional TOML and the client scope.

Tool-design guidance came from the [MCP specification](https://modelcontextprotocol.io/specification),
Anthropic's [Writing effective tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents),
the [VS Code MCP configuration reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)
and the [Claude Code MCP documentation](https://code.claude.com/docs/en/mcp).
Applied points: fewer, purpose-built tools; bounded, paginated results with
truncation stated in the result; meaningful identifiers (paths, line ranges)
rather than opaque IDs; actionable errors; concise descriptions; and server
instructions that say when to use the tools.

## Decision

1. Index heading sections with line ranges, heading paths and a content
   version, maintained in the same transaction as the note (schema 4).
2. Add `search_sections` (bounded, cited passages, ranked over body plus
   title and heading path) and `read_section` (reads one section from disk,
   re-authorized, detects stale citations). Keep every existing tool and the
   `read_note` default.
3. Add a server-side tool allow-list; unknown names fail startup.
4. Return one compact JSON text block per result, equal to `structuredContent`.
5. Measure tool-definition size with `footprint` and gate it with a checked-in
   budget; measure retrieval offline with predeclared thresholds.
6. Add a usage ledger that is off by default, enabled only per process, stored
   in the user cache, and never records arguments or content.
7. Document client scopes and data flow; label untested clients `NOT TESTED`.

## Design review

A first plan was reviewed adversarially before implementation. Each finding
changed the design:

| Finding | Resolution |
|---|---|
| A ledger switch in the auto-loaded vault TOML lets a cloned vault turn on logging | TOML ledger settings are rejected; only the CLI flag or env var enables it, at a fixed cache location |
| Bounding output does not bound work | `read_section` refuses files over `max_file_bytes` before decoding and reuses `read_note` path checks |
| Citations can silently point at changed text | Section `version`; `expected_version` returns `stale_citation` |
| Budget and pagination were underspecified | `max_chars` covers passage text only, greedy in rank order, with `text_complete` and hit-based `next_offset` |
| FTS rows could drift from section rows | Explicit maintenance inside the per-note transaction, tested across upgrade, edit, delete and fallback |
| Concurrent servers could corrupt one ledger file | One `O_EXCL` shard per process, size cap, pruning, fail-open |
| Lowering the `read_note` default would break callers | Dropped; the default stays |
| Sections lose context from their heading | Ranking includes note title and heading path |
| Token, byte and character units were mixed | Characters of compact JSON, with token estimates labelled as such |
| An eval written with the code certifies itself | Thresholds fixed before measuring; dev, holdout and negative splits; paraphrase misses reported |
| Client advice was vague about privacy | Scope table, local scope for sensitive vaults, explicit paths |

## Not doing (now)

- **Embeddings or semantic search.** They add a model dependency, larger
  indexes and nondeterminism. Lexical retrieval with citations comes first;
  the paraphrase split records what that costs.
- **A native editor extension.** MCP already reaches the target clients.
- **Remote hosting or a network transport.** The server stays local stdio.
- **Silent or global registration.** Registration stays explicit, per vault.
- **Result caching or summarization in the server.** Callers decide what to
  read next from citations.

## Risks and stop conditions

- Client behavior (which of `structuredContent` and text reaches the model,
  whether output schemas are sent) is not tested; savings may differ by client.
- The eval corpus is small and synthetic. If real use shows section results
  missing passages that note search finds, revisit ranking before adding tools.
- Section text is stored a second time for ranking. On a synthetic vault with
  11 sections per note the index file was about three times larger, with a
  similar cold-index time (see [validation](../validation.md#synthetic-benchmark)).
  Revisit external-content tables if index size becomes a problem.
- Stop and revisit this decision if the full tool list must exceed the budget
  for a feature, if `stale_citation` is common in practice, or if the ledger
  ever needs to record anything beyond sizes, outcomes and timing.

See [token economics](../token-economics.md) and [clients](../clients.md).
