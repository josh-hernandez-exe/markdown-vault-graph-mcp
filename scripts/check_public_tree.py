"""Local publication preflight. Never echo matching text or private denylist entries."""

import argparse
import os
import re
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

PRIVATE = re.compile(
    rb"(?:[a-z]:[\\/]users[\\/]|/(?:home|Users)/)[\w.-]+[\\/]"
    rb"|-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----"
    rb"|(?:gh[pousr]_|github_pat_)[a-zA-Z0-9_]{30,}",
    re.IGNORECASE,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--denylist",
        type=Path,
        default=os.getenv("PUBLIC_TREE_DENYLIST"),
        help="External UTF-8 file of literal private terms, one per line",
    )
    parser.add_argument(
        "--history",
        action="store_true",
        help="Also inspect local commit identities/messages and tag names",
    )
    parser.add_argument(
        "--dist", type=Path, help="Also scan the members of built wheels and source archives"
    )
    args = parser.parse_args()
    root = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
    terms: list[bytes] = []
    if args.denylist:
        if args.denylist.resolve().is_relative_to(root):
            parser.error("keep the private denylist outside the repository")
        terms = [
            s.lower().encode()
            for line in args.denylist.read_text(encoding="utf-8").splitlines()
            if (s := line.strip())
        ]
    flagged = 0

    def check(name: str, data: bytes) -> None:
        nonlocal flagged
        raw = os.fsencode(name) + b"\n" + data
        if PRIVATE.search(raw) or any(t in raw.lower() for t in terms):
            flagged += 1
            # A private term can occur in a filename as well as in its content.
            print("Public-tree check: flagged an entry; review locally.", file=sys.stderr)

    files = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=root
    )
    for raw_path in files.split(b"\0"):
        if not raw_path:
            continue
        name = os.fsdecode(raw_path)
        path = root / name
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            parser.error("review symlinks separately before publication")
        if path.is_file():
            check(name, path.read_bytes())
    if args.history:
        check(
            "history",
            subprocess.check_output(
                ["git", "log", "--all", "--format=%an %ae %cn %ce %B"], cwd=root
            ),
        )
        check("tags", subprocess.check_output(["git", "tag", "--list"], cwd=root))
    if args.dist:
        wheels = list(args.dist.glob("*.whl"))
        archives = list(args.dist.glob("*.tar.gz"))
        if not wheels or not archives:
            parser.error("expected a built wheel and sdist")
        for wheel in wheels:
            with zipfile.ZipFile(wheel) as z:
                for name in z.namelist():
                    check(name, z.read(name))
        for archive in archives:
            with tarfile.open(archive, "r:gz") as tar:
                for member in tar:
                    check(member.name, b"")
                    if member.isfile():
                        stream = tar.extractfile(member)
                        if stream is not None:
                            check(member.name, stream.read())
    print(f"Public-tree check: {flagged} flagged entries. Human review still required.")
    return int(flagged != 0)


if __name__ == "__main__":
    raise SystemExit(main())
