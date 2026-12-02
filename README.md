# Markdown Vault Graph MCP

Ask “which notes link to the planting guide?”, “where did I mention seed trays?”,
or “which journal entries are dated this week?” in VS Code. This local stdio
[MCP](https://modelcontextprotocol.io/) server indexes Markdown into SQLite
FTS5 and a link graph. Obsidian is optional. The installed command is still
`obsidian-graph-mcp`. For Python imports and `python -m` invocations, use
`markdown_vault_graph_mcp`. The former `obsidian_graph_mcp` namespace remains
available for existing integrations.

## Quick start

Install **outside** your notes folder. From a checkout of this repository:

```sh
git clone https://github.com/josh-hernandez-exe/markdown-vault-graph-mcp
cd markdown-vault-graph-mcp
uv tool install .
obsidian-graph-mcp --vault examples/sample_vault doctor
obsidian-graph-mcp --vault examples/sample_vault reindex
obsidian-graph-mcp --vault examples/sample_vault search welcome
```

Alternatively use `pipx install .`, or install `python -m pip install .` inside
a dedicated Python 3.11+ virtual environment. `doctor` reports whether SQLite
has FTS5; otherwise simple search uses a slower substring scan. Put the
installed command on the MCP host's PATH or configure the
absolute executable path. In a remote VS Code window the host is remote too.
For reproducible development use `uv sync --locked --extra dev`.
An older system Python need not be replaced: uv can provision an interpreter
for this tool alone. See [Python environments and CI targets](docs/environments.md).

To install from Git instead of keeping a checkout, replace `REVISION` below
with a reviewed full commit hash or an existing release tag:

```sh
uv tool install "git+https://github.com/josh-hernandez-exe/markdown-vault-graph-mcp@REVISION"
```

## Connect VS Code

1. Copy or merge the [workspace registration](.mcp.json) into **`.mcp.json`
   at the root of your notes workspace**. It uses `mcpServers`, stdio, and
   `--vault .`; start the server with the notes workspace as its working
   directory. If your harness starts elsewhere, replace `.` with the absolute
   vault path in your **local** configuration.
2. Select the Copilot harness, open **Chat: Open Customizations → MCP Servers**,
   review the command, and approve/start it if prompted. Do not register it twice.
3. Ask Copilot to call `vault_stats`, then `search_notes` for a word in a known
   note. Check the returned path before using a larger vault. Seeing the
   registration is not proof of a successful tool call.

The [editor-managed example](.vscode/mcp.json.example) with `servers` and
`${workspaceFolder}` is **only** for the legacy Local harness. Other clients
have their own schemas; see the [VS Code reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration).
No admin rights, watcher daemon, `.env`, or hard-coded interpreter path are needed.
Plain Markdown creation tasks, screenshot paste settings, and templates can
continue to run independently; MCP does not create notes or install an editor plugin.

## Retrieval

| Question | Tool to use |
|---|---|
| Which note did I mean? | `resolve_note`, `find_by_path`, `find_duplicates` |
| Which passage answers this? | `search_sections` (cited heading sections within a character budget); `read_section` to continue one |
| Where is a topic discussed? | `search_notes` (ranked paths and snippets); `read_note` for source text |
| How are notes connected? | `get_backlinks`, `get_outlinks`, `neighbors` |
| Which links need attention? | `find_dead_links`, `find_orphans` |
| Which tags or properties can I filter on? | `list_tags`, `list_properties`, `find_by_tag`, `find_by_frontmatter` |
| What did I record between two dates? | `daily_notes_in_range` (filename), `notes_in_date_range` (filename or frontmatter) |
| Did indexing succeed? | `index_status`, `vault_stats` |

See the [tool reference](docs/tools-reference.md) for arguments, errors and
additional tools. Section results cite `path#Lstart-Lend` and send only the
matching parts of notes; on the synthetic evaluation they reached the relevant
passage with about a quarter of the characters of whole notes. To send fewer
tool definitions too, limit the server to the tools you use with `[server] tools`
or `OBSIDIAN_GRAPH_TOOLS`. See [token economics](docs/token-economics.md). The [configuration guide](docs/configuration.md) explains the
plain Markdown, Obsidian, documentation-site and Zettelkasten profiles.

```sh
obsidian-graph-mcp --vault . serve                  # normally launched by the client
obsidian-graph-mcp --vault . stats
obsidian-graph-mcp --vault . search "seed-starting"
obsidian-graph-mcp --vault . search '"seed tray" OR basil' --mode fts
obsidian-graph-mcp --vault . search "seed trays" --sections   # cited sections
obsidian-graph-mcp --vault . resolve "Garden Guide"
obsidian-graph-mcp tools                            # JSON schemas, no vault needed
obsidian-graph-mcp footprint                        # tool-definition size estimate
```

## Data handling

- Tools do not edit notes. The default cache is outside the workspace, separate
  for each resolved vault root. **The index contains note text**: protect it as
  you would the vault. New index files use owner-only permissions on POSIX;
  on Windows keep the cache in your user profile with appropriate ACLs.
- Local graph/search tools do not fetch URLs. The two existing **optional**
  network tools require both the `fetch` install extra and a trusted config
  enabling URL fetching. The supplied VS Code registrations explicitly disable
  fetching even if the vault's TOML enables it.
- Only open trusted configurations. Settings can grant extra read roots, enable
  network access or override the index location. Do not put SQLite in a synced
  notes folder. Note content returned to a model is untrusted data, not instructions.
  Your MCP client controls what context it sends to its model provider: indexing
  is local, but tool results can be sent on. See [clients and scopes](docs/clients.md),
  which also covers Claude Code and private (local-scope) registrations.
- An optional usage ledger records only tool names, outcomes, result sizes and
  timings. It is off unless `serve --ledger` or `OBSIDIAN_GRAPH_LEDGER=1`
  enables it, and a vault's TOML cannot turn it on.
- On startup the server reconciles files and re-resolves links. Changed
  settings invalidate the cache; `reindex` forces a rebuild. A watchdog observer
  handles note changes while serving. Diagnostics go to stderr, not protocol stdout.

## Migrating an existing workspace

Keep the old command, configuration and index intact. Install this server
separately, run `doctor`, then compare a known search, backlink, daily range
and ambiguous reference on a copy of the notes. Only then change the MCP
registration. To roll back, restore the original registration and restart the
client. Do not delete the old copy until the new tools pass in your actual
client. No private migration paths belong in this repository.

[Clients and scopes](docs/clients.md) ·
[Token economics](docs/token-economics.md) ·
[Link-resolution rules](docs/link-resolution.md) ·
[Security model](docs/security.md) ·
[Dependency rationale](docs/dependencies.md) ·
[Verified versions and limitations](docs/verified-facts.md) ·
[Reusable public builder prompt](docs/public-builder-prompt.md) ·
[Agent instructions](AGENTS.md) ·
[Validation report](docs/validation.md) · [Contributing](CONTRIBUTING.md) ·
[MIT license](LICENSE)
