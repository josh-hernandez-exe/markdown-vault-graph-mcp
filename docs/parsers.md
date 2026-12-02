# Parsers

## Note (`parsers/note.py`)

- Splits frontmatter (`python-frontmatter`) → body.
- Title precedence: frontmatter `title` → first H1 → file stem.
- Tags: frontmatter `tags` (str or list) plus inline `#tag` outside code.
- The CommonMark block tokenizer identifies fenced and indented code. The
  parser masks code blocks, equal-backtick inline spans and comments, retaining
  source lines, including the lines occupied by frontmatter.
- YAML dates become ISO strings; malformed metadata and invalid UTF-8 are
  reported in index status without dropping otherwise readable notes.

## Sections (`parsers/sections.py`)

- The note parser's CommonMark block tokens (one parse per note) locate
  top-level ATX and setext headings. A heading whose lines are masked as code
  or a comment does not start a section;
  headings nested in block quotes or list items stay in their section.
- Each section runs to the next heading of any level. Text before the first
  heading becomes a preamble section with no heading. Blank-only sections are
  dropped; leading and trailing blank lines are trimmed from the line range.
- Heading text is whitespace-normalized, so multi-line setext headings become
  one line. `heading_path` is built from a stack of enclosing levels and
  tolerates skipped levels (`#` then `###`).
- Line numbers are 1-based and count frontmatter, because the note parser keeps
  frontmatter lines as blank lines. Files are read with BOM removal and CRLF/CR
  normalized to LF, both at indexing and in `read_section`.
- `version` is the first 16 hex digits of SHA-256 over the section text.

## Wikilinks (`parsers/wikilink.py`)

Recognises `[[Page]]`, `[[Page#heading]]`, `[[Page|Display]]`, and the embed
form `![[…]]`. Empty links are rejected; heading-only `[[#Heading]]` links
are retained as self-links. See [link resolution](link-resolution.md) for the
supported syntax and limitations.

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

See [`../src/markdown_vault_graph_mcp/regex_lab.py`](../src/markdown_vault_graph_mcp/regex_lab.py). Every non-trivial regex is built from named atomic
fragments and emits a `DEBUG`-level log line per composition step, each of
which is a copy-pasteable regex.
