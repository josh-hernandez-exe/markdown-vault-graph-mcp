# Clients, scopes and privacy

## What stays local and what can leave

```text
notes on disk --(index, local)--> SQLite cache --(tool result)--> MCP client --(prompt)--> model provider
```

Indexing, search and graph queries run on your machine and send nothing. A
tool result (paths, headings, snippets, passages) goes to the MCP client, and
the client decides what it includes in requests to its model provider. Cited
section results send less text than whole notes; they do not make any text
less sensitive. Register a vault only in a client and workspace you would
paste that vault's text into.

Here, "seamless" means one reusable installation of this package plus one
explicit registration per notes folder, after you review and approve it in
the client. It does not mean silent deployment, and no client guarantees the
model will choose these tools on its own; ask for them by name when it matters.

A *source profile* is a registration for one notes folder: the `--vault`
path, that folder's optional `obsidian-graph-mcp.toml`, and the client scope
where the registration lives. Each resolved vault root gets its own cache
directory and index. Register separate folders as separately named servers
rather than one server with `extra_roots`.

## VS Code Copilot

The [workspace registration](../.mcp.json) is the portable Copilot format:
`.mcp.json` at the workspace root with a top-level `mcpServers` object. For
personal use across workspaces, put the same entry in `~/.copilot/mcp-config.json`
(or `$COPILOT_HOME/mcp-config.json`) with an absolute `--vault` path instead.

```json
{
  "mcpServers": {
    "vault-graph": {
      "type": "stdio",
      "command": "obsidian-graph-mcp",
      "args": ["--vault", ".", "serve"],
      "env": {
        "OBSIDIAN_GRAPH_ALLOW_URL_FETCH": "false",
        "OBSIDIAN_GRAPH_TOOLS": "search_sections,read_section,resolve_note,get_backlinks,get_outlinks"
      },
      "tools": ["*"]
    }
  }
}
```

- `OBSIDIAN_GRAPH_TOOLS` is enforced by the server: unlisted tools are not
  registered. The entry's `tools` field is the client's own filter; VS Code
  documents that it limits which tools are made available and does not bypass
  tool approvals. Either one shrinks the tool list sent to the model.
- `.vscode/mcp.json` with a `servers` object (see the
  [example](../.vscode/mcp.json.example)) is the editor-managed format of the
  Local harness, which VS Code has deprecated and plans to remove in February
  2027. Keep it only for an existing setup; do not register the server in both.

## Claude Code

Claude Code reads the same `mcpServers` shape. Its scopes decide who sees a
registration:

| Scope | Stored in | Use it for |
|---|---|---|
| local (default) | `~/.claude.json`, under this project | A private vault. Nothing is committed. |
| project | `.mcp.json` at the project root | A vault meant to be shared with everyone who clones it. Each user approves it. |
| user | `~/.claude.json` | One vault available in all your projects. |

For personal or sensitive notes, prefer local scope and an absolute path:

```sh
claude mcp add --scope local vault-graph -- obsidian-graph-mcp --vault /path/to/notes serve
```

Claude Code sets `CLAUDE_PROJECT_DIR` for the server process. In a committed
`.mcp.json` you can write `"args": ["--vault", "${CLAUDE_PROJECT_DIR:-.}", "serve"]`
instead of relying on the working directory.

Claude Code's documented output limits apply to every tool result: a warning
above 10,000 tokens, a default `MAX_MCP_OUTPUT_TOKENS` of 25,000, and text
results over 50,000 characters saved to a file. Instructions and upfront tool
descriptions are cut at 4,096 characters. With tool search (on by default),
only tool names and server instructions load at session start. The
`search_sections` default budget (4,000 characters of passage text) and paged
reads stay well below these limits.

## Usage ledger in a registration

To measure your own usage, add `--ledger` after `serve` (or
`"OBSIDIAN_GRAPH_LEDGER": "1"` in `env`) in a **personal** registration
(Copilot user config, Claude local or user scope), not a committed project
file. See [token economics](token-economics.md#usage-ledger).

## Tested status

| Client behavior | Status |
|---|---|
| SDK stdio client: discovery, calls, compact text equal to structured content | TESTED (Linux, see [validation](validation.md)) |
| VS Code Copilot, interactive, including the `tools` field | `NOT TESTED` |
| Claude Code, interactive, any scope | `NOT TESTED` |
| Whether a client sends `structuredContent`, the text block or both to its model | `NOT TESTED` |
| Whether a client sends `outputSchema` to its model | `NOT TESTED` |
| Other MCP clients | `NOT TESTED` |

Client facts above come from the [VS Code MCP configuration reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)
and the [Claude Code MCP documentation](https://code.claude.com/docs/en/mcp),
checked on the date in [verified facts](verified-facts.md).
