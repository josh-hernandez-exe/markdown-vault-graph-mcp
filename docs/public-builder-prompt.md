# Reusable public builder prompt

Copy the block below into a fresh workspace. Do not attach real notes, old
source, migration notes, logs or credentials.

> Build a local, read-only MCP server for Markdown repositories. It should
> answer “what links to the garden guide?”, “which notes mention seed trays?”
> and “which journal notes fall in this date range?” using synthetic examples.
>
> 1. Verify the current MCP specification, Python SDK API/dependency floors and
>    VS Code Copilot registration format against their primary sources. Record
>    the date and evidence. In an existing public project, preserve the
>    command, license and compatible tools. In an empty project, stop for
>    maintainer decisions on name, license, Python floor and distribution.
> 2. Build configurable plain Markdown, Obsidian, documentation-site and
>    Zettelkasten profiles. Let the caller set the vault, excludes, title/link
>    rules and date sources. Never derive the vault from the installed package.
>    Use a private, per-root cache outside the notes folder. Reconcile
>    creates/edits/moves/deletions and invalidate stale parser/config state.
> 3. Implement `get_backlinks`, `get_outlinks`, `neighbors`, `find_orphans`,
>    `find_dead_links`, `search_notes`, `find_by_tag`, `find_by_frontmatter`,
>    `daily_notes_in_range`, `read_note`, and `vault_stats`. Add discovery for
>    paths, references, tags, properties and index health. Return ranked
>    snippets, source paths/lines, stable pagination and actionable structured
>    errors. Distinguish missing links from tied candidates. Never silently
>    choose a note. Separate ordinary-text search from advanced query syntax.
> 4. Use the official SDK over stdio with schemas and accurate read-only hints.
>    Keep stdout protocol-only, recheck containment, ignore code when following
>    links, cap reads, and treat retrieved text as data. No telemetry or remote
>    services are needed. Do not implement note writes or automatic URL fetching.
> 5. Test with invented notes: plain links with spaces, ambiguous stems, code
>    spans, excluded paths, dates, renamed/deleted files and two simultaneous
>    workspaces. Exercise discovery and tools through a real stdio client,
>    not just direct Python calls. Stop for review of the public tool contract.
>    Keep the install floor uncapped above and write to it. Verify the supported
>    Python window against upstream. Run each required Python on all three OSes
>    with the lock, install the same wheel into fresh environments, and exercise
>    `doctor --json` and stdio. Test lowest direct and latest dependencies
>    without the lock, next-Python and newest-stable canaries, and a weekly
>    fresh resolve. Provide an isolated local matrix with a quick endpoint
>    mode and a drift test for classifiers, CI, development pin and docs.
> 6. Document separate native and legacy VS Code configs, installation outside
>    the vault, a reversible migration/parity check, and how to verify one
>    actual tool call. Produce `docs/validation.md` with commands, measured
>    results, limitations, and `NOT TESTED` for unexercised clients/platforms.
> 7. Check the worktree and built artifacts for private references using an
>    external denylist; keep private migration details entirely out of the
>    repo. Stop for human rights, identity and release review. Do not push,
>    tag, publish, or remove the previous installation.
