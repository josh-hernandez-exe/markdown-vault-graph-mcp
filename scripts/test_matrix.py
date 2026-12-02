"""Run the required CPython versions without replacing the checkout's .venv."""

import argparse
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true", help="Test only the floor and ceiling.")
    args = parser.parse_args()
    uv = shutil.which("uv")
    if not uv:
        parser.exit(2, "NOT TESTED: uv is not on PATH\n")
    with (ROOT / "pyproject.toml").open("rb") as stream:
        classifiers = tomllib.load(stream)["project"]["classifiers"]
    versions = sorted(
        (
            m[1]
            for c in classifiers
            if (m := re.fullmatch(r"Programming Language :: Python :: (3\.\d+)", c))
        ),
        key=lambda version: int(version.split(".")[1]),
    )
    if args.quick:
        versions = list(dict.fromkeys([versions[0], versions[-1]]))

    results = {}
    for version in versions:
        probe = subprocess.run(
            [uv, "run", "--isolated", "--no-project", "--python", version, "python", "-VV"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        if probe.returncode:
            results[version] = "NOT TESTED: " + (
                probe.stderr.strip() or f"uv exited {probe.returncode}"
            )
            continue
        print(probe.stdout.strip(), flush=True)
        run = subprocess.run(
            [
                uv,
                "run",
                "--isolated",
                "--locked",
                "--extra",
                "dev",
                "--python",
                version,
                "python",
                "-m",
                "pytest",
                "-q",
            ],
            cwd=ROOT,
        )
        results[version] = "PASS" if run.returncode == 0 else f"FAIL (exit {run.returncode})"

    print("\nCPython  Result")
    for version, result in results.items():
        print(f"{version:7}  {result}")
    if any(result.startswith("FAIL") for result in results.values()):
        return 1
    return 2 if any(result.startswith("NOT TESTED") for result in results.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
