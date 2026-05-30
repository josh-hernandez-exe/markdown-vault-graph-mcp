# Parsers

## Note (`parsers/note.py`)

- Splits frontmatter (`python-frontmatter`) → body.
- Title precedence: frontmatter `title` → first H1 → file stem.
- Tags: frontmatter `tags` (str or list) ∪ inline `#tag` (outside fenced code).
- Returns a `body_no_code` view where fenced code blocks are replaced with
  blank lines of equal length so downstream parsers preserve line numbers.

## Wikilinks (`parsers/wikilink.py`)

Recognises `[[Page]]`, `[[Page#heading]]`, `[[Page|Display]]`, and the embed
form `![[…]]`. Empty links (`[[ ]]`) are rejected by the regex itself.

## Markdown links (`parsers/mdlink.py`)

Classification, first match wins:

1. `url` — target matches `^[a-z][a-z0-9+\-.]*:`. `file:` is unwrapped and
   re-classified as a path.
2. In-page `#anchor` — dropped.
3. `vault` — resolves inside `vault_root`.
4. `extern_file` — resolves inside one of `extra_roots`, or anywhere else on
   disk. Only stored if `[links] index_extern_file = true`. When the target
   is outside every allowed root, `target_resolved_path` is `NULL` and tools
   refuse to open it.

## Mermaid (`parsers/mermaid.py`)

Looks for fenced blocks whose info string starts with `mermaid`. Stored in
the `mermaid_blocks` table with line numbers.

## LaTeX (`parsers/latex.py`)

Two passes over `body_no_code`:

- Block `$$ ... $$` matches first; their spans are excluded from inline.
- Inline `$..$` requires non-whitespace immediately inside the delimiters.

## Images (`parsers/images.py`)

Extracts `![alt](path)` and `![[image.png]]`. If `[features] cache_image_meta`
is on and Pillow is installed, dimensions are recorded. SHA-1 + mtime + size
are always recorded when the file is readable.

## Regex authoring

See [`../src/obsidian_graph_mcp/regex_lab.py`](../src/obsidian_graph_mcp/regex_lab.py). Every non-trivial regex is built from named atomic
fragments and emits a `DEBUG`-level log line per composition step, each of
which is a copy-pasteable regex.
