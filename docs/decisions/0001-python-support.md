# 0001: Keep the install floor separate from the tested ceiling

Use standard CPython 3.11+ with no packaging upper bound. 3.10 is end-of-life;
current watchdog and platformdirs require 3.11. The floor is also the syntax,
stdlib, type-checker and linter target. Use `tomllib`, not a backport. Do not
use newer constructs such as `type` aliases, `itertools.batched` or
`copy.replace` without a floor-compatible implementation.

Review the [CPython lifecycle](https://devguide.python.org/versions/) and hard
dependencies each feature release. A missing dependency classifier is not an
installation failure, nor is an open `Requires-Python` proof of compatibility.
Start new interpreters as non-blocking canaries. Require evidence from the
full suite and wheel on all three OSes and no known MCP SDK incompatibility
before declaring a release supported. Raise the minimum only in a minor
release after EOL or loss of hard-dependency support; announce it in the changelog.

The [matrix](../environments.md) distinguishes required targets from recorded
passes. Set all `Required / ...` checks as required in the repository's merge
rules. A workflow alone cannot set branch protection. Test published bounds
separately from the locked developer environment: lowest direct runtime
versions on the floor, fresh latest on the ceiling, and a weekly/manual fresh
resolve on newest stable. Canary failures on trusted main runs open or update
one tracking issue; PR runs report failures in the Actions log without issue
write permissions.
