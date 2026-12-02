"""Verify the regex builders emit monotonically-growing, compilable steps."""
import re

from markdown_vault_graph_mcp import regex_lab


def _capture_steps(monkeypatch, name_prefix: str, build_fn) -> list[str]:
    captured: list[tuple[str, str]] = []

    def fake_debug(msg, *args, **kwargs):
        # The lab logs: "regex.<name>.stepN.label = %s", value
        if "regex." in msg and args:
            value = args[0]
            captured.append((msg, value))

    monkeypatch.setattr(regex_lab.logger, "debug", fake_debug)
    build_fn()
    steps = [v for (m, v) in captured if name_prefix in m]
    return steps


def test_wikilink_build_steps_compile(monkeypatch):
    steps = _capture_steps(monkeypatch, "regex.wikilink", regex_lab.build_wikilink)
    assert steps, "expected debug-logged steps"
    for s in steps:
        re.compile(s)


def test_wikilink_monotonic_language(monkeypatch):
    steps = _capture_steps(monkeypatch, "regex.wikilink", regex_lab.build_wikilink)
    sample = "[[A]] [[B#h]] [[C|d]] [[E#h|d]]"
    prev = set()
    for s in steps:
        cur = {m.group(0) for m in re.finditer(s, sample)}
        assert prev <= cur, f"step lost matches: prev={prev} cur={cur}"
        prev = cur


def test_mdlink_build_steps_compile(monkeypatch):
    steps = _capture_steps(monkeypatch, "regex.mdlink", regex_lab.build_mdlink)
    assert steps
    for s in steps:
        re.compile(s)
