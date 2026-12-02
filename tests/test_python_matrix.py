"""Keep packaging, CI, contributor defaults and the public support policy aligned."""

import re
import tomllib
from pathlib import Path

import yaml
from packaging.requirements import Requirement
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]


def test_python_matrix_agrees_across_project():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    ci = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    matrix = ci["jobs"]["test"]["strategy"]["matrix"]
    versions = sorted(matrix["python-version"], key=Version)
    floor = versions[0]
    assert set(matrix["os"]) == {"ubuntu-latest", "windows-latest", "macos-latest"}
    assert matrix["resolution"] == ["locked"]
    assert project["project"]["requires-python"] == ">=" + floor
    assert project["tool"]["ruff"]["target-version"] == "py" + floor.replace(".", "")
    assert project["tool"]["mypy"]["python_version"] == floor
    classifiers = project["project"]["classifiers"]
    assert {
        c.rsplit(" ", 1)[1]
        for c in classifiers
        if c.startswith("Programming Language :: Python :: 3.")
    } == set(versions)
    assert (ROOT / ".python-version").read_text().strip() == versions[-1]
    docs = (ROOT / "docs/environments.md").read_text(encoding="utf-8")
    listed = next(line for line in docs.splitlines() if line.startswith("Required CPython: "))
    assert listed.removeprefix("Required CPython: ").split(", ") == versions

    extras = project["project"]["optional-dependencies"]
    requirements = [
        *project["project"]["dependencies"],
        *(r for group in extras.values() for r in group),
    ]
    operand = r'(python_(?:full_)?version|"[^"]*")'
    comparison = re.compile(rf"{operand}\s*([!=<>~]+|not in|in)\s*{operand}")
    for requirement in map(Requirement, requirements):
        for left, op, right in comparison.findall(str(requirement.marker)):
            # PEP 508 permits reversed comparisons and comma-separated `in` lists.
            value, below = (right, op == "<") if left.startswith("python_") else (left, op == ">")
            for number in re.findall(r"\d+(?:\.\d+)*", value):
                bound = Version(number)
                assert bound >= Version(floor), requirement
                assert not (below and bound == Version(floor)), requirement
