# Link and reference resolution

The index stores paths relative to the vault with `/` separators. Resolution
runs after notes have been indexed and again after a note-file change. It
updates previously resolved edges too, so adding a duplicate or deleting a
target cannot leave backlinks pointing at a stale note.

## References passed to tools

`resolve_note`, `read_note`, and tools with a `note` argument accept:

1. Exact vault-relative path, including extension.
2. Exact path without `.md` or `.markdown`.
3. Case-insensitive frontmatter alias; a numeric ID prefix is also an alias
   under the Zettelkasten profile.
4. Case-insensitive title, then filename stem.

A unique match returns its path. No match or tied matches return an MCP tool
error. The ambiguous-reference error lists every matching path in sorted order.
For example, `beds/Herbs` is ambiguous if both `beds/Herbs.md` and
`beds/Herbs.markdown` exist. Include the extension to select one.

## Links found in Markdown

- Standard Markdown links are resolved relative to the source note's folder.
  Percent-encoded targets are decoded. The parser supports the common
  `<path with spaces.md#heading>` form.
- A qualified wikilink (one containing `/`) is resolved as a vault-relative
  path. A bare wikilink first matches filename stems case-insensitively and
  then falls back to the tool reference resolver.
- If bare-name matches remain tied, the current resolver prefers the candidates
  with the fewest path components relative to the source folder. Remaining
  ties are marked `ambiguous`, with candidate paths stored on the edge.
- A docs profile also tries each configured folder-note name (defaults:
  `index.md`, then `README.md`) for folder links.
- An in-vault non-Markdown path that exists is marked `attachment`; it is not a
  graph edge between notes. Outside-root targets are marked `outside_root`.
  URLs are only indexed when configured and are marked `external_url`; they
  are not graph edges.
- Missing targets are `unresolved`. Only `resolved` note edges participate in
  backlinks, neighbors, and orphan calculations.

The MCP `find_dead_links` tool reports unresolved and ambiguous links. Use
`get_outlinks` to inspect all stored statuses and the candidate list.

## Current limits

This is not a full implementation of Obsidian's resolver. The current schema
does not validate heading/block anchors, interpret escaped pipes in wikilinks,
store resolution-tier explanations, or search for attachments by basename.
Markdown reference-style links and configured aliases in Markdown link targets
are not implemented. Case matching is case-insensitive. Do not promise
Obsidian-equivalent behavior without a tested case and a verified specification.
