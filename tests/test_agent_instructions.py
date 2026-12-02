"""Keep always-loaded agent pointers and path-specific mirrors small and in sync."""

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).parents[1]
TOP_LEVEL = ("AGENTS.md", ".github/copilot-instructions.md", ".claude/CLAUDE.md")
MIRRORS = (
    (".github/instructions/parsing.instructions.md", ".claude/rules/parsing.md"),
    (".github/instructions/security.instructions.md", ".claude/rules/security.md"),
    (".github/instructions/tests.instructions.md", ".claude/rules/tests.md"),
)


def _frontmatter(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{path}: missing YAML frontmatter"
    _, meta, body = text.split("---\n", 2)
    return meta, body


def _globs(path: Path) -> list[str]:
    meta, _ = _frontmatter(path)
    match = re.search(r'^applyTo: "([^"]+)"$', meta, re.MULTILINE)
    assert match, f"{path}: missing applyTo"
    return [glob.strip() for glob in match.group(1).split(",")]


def _paths(path: Path) -> list[str]:
    meta, _ = _frontmatter(path)
    block = re.search(r"^paths:\n((?:  - .+\n)+)", meta, re.MULTILINE)
    assert block, f"{path}: missing paths list"
    return re.findall(r'^  - "([^"]+)"$', block.group(1), re.MULTILINE)


def _mirror_errors(root: Path) -> list[str]:
    problems = []
    for copilot_rel, claude_rel in MIRRORS:
        copilot = root / copilot_rel
        claude = root / claude_rel
        try:
            copilot_meta, copilot_body = _frontmatter(copilot)
            claude_meta, claude_body = _frontmatter(claude)
            if (
                _globs(copilot) != _paths(claude)
                or copilot_body != claude_body
                or "applyTo:" not in copilot_meta
                or "paths:" not in claude_meta
            ):
                problems.append(copilot_rel)
        except (AssertionError, OSError):
            problems.append(copilot_rel)
    return problems


def test_agent_pointers_links_and_size_budgets():
    files = [ROOT / path for path in TOP_LEVEL]
    assert all(path.is_file() for path in files)
    assert "[AGENTS.md](../AGENTS.md)" in (ROOT / TOP_LEVEL[1]).read_text(encoding="utf-8")
    claude = files[2].read_text(encoding="utf-8")
    assert claude.startswith("@../AGENTS.md\n")
    assert not (ROOT / "CLAUDE.md").exists()

    budgets = {TOP_LEVEL[0]: 6 * 1024, TOP_LEVEL[1]: 1536, TOP_LEVEL[2]: 1536}
    budgets.update({path: 2 * 1024 for pair in MIRRORS for path in pair})
    for name, limit in budgets.items():
        assert (ROOT / name).stat().st_size <= limit, name

    linked_files = files + [ROOT / path for pair in MIRRORS for path in pair]
    for source in linked_files:
        text = source.read_text(encoding="utf-8")
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
            if "://" not in target:
                assert (source.parent / target.split("#", 1)[0]).exists(), (source, target)

    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for target in re.findall(r"`(docs/[^`]+)`", agents):
        assert (ROOT / target).exists(), target


def test_guardrail_files_are_mirrored_and_drift_is_detected(tmp_path):
    assert _mirror_errors(ROOT) == []
    for copilot_rel, claude_rel in MIRRORS:
        for rel in (copilot_rel, claude_rel):
            target = tmp_path / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, target)
    mirror = tmp_path / MIRRORS[0][1]
    mirror.write_text(mirror.read_text(encoding="utf-8") + "\nDrift.\n", encoding="utf-8")
    assert _mirror_errors(tmp_path) == [MIRRORS[0][0]]


def test_agent_instruction_files_have_no_obvious_private_data():
    patterns = (
        re.compile(r"/(?:home|Users)/[^/\s]+/"),
        re.compile(r"\b[A-Z]:\\Users\\[^\\\s]+", re.IGNORECASE),
        re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b"),
        re.compile(r"-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----"),
        re.compile(r"\b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{30,}\b"),
    )
    paths = [ROOT / name for name in TOP_LEVEL]
    paths += [ROOT / rel for pair in MIRRORS for rel in pair]
    for path in paths:
        text = path.read_text(encoding="utf-8")
        assert not any(pattern.search(text) for pattern in patterns), path


def test_commands_and_helper_paths_in_agent_checklist():
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    block = re.search(r"## Checks before finishing\s+```sh\n(.*?)```", text, re.DOTALL)
    assert block
    for line in block.group(1).splitlines():
        command = line.strip().split()
        if not command:
            continue
        assert shutil.which(command[0]), command[0]
        for argument in command[1:]:
            if argument.startswith(("scripts/", "src/", "tests/")):
                assert (ROOT / argument).exists(), argument
