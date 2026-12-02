"""Context-footprint budget, the opt-in usage ledger and its privacy boundary."""

import json
import os
import stat
from pathlib import Path

import pytest
from mcp import Client

from markdown_vault_graph_mcp.cli import _tool_definitions, main
from markdown_vault_graph_mcp.config import load_config
from markdown_vault_graph_mcp.economics import check_budget, footprint
from markdown_vault_graph_mcp.ledger import summarize
from markdown_vault_graph_mcp.server import build_server

BUDGET = Path(__file__).parents[1] / "docs/context-budget.json"


def test_tool_definitions_stay_within_the_context_budget():
    budget = json.loads(BUDGET.read_text(encoding="utf-8"))
    report = footprint(*_tool_definitions())
    assert check_budget(report, budget) == []
    assert check_budget(report, {"max_tool_chars": 10, "max_tool": 1}) == [
        "unknown budget key 'max_tool'",
        *(f"{t['name']} = {t['chars']} chars exceeds max_tool_chars = 10" for t in report["tools"]),
    ]


def test_footprint_cli_measures_an_allow_list(capsys):
    assert (
        main(["footprint", "--tools", "search_sections,read_section", "--check", str(BUDGET)]) == 0
    )
    report = json.loads(capsys.readouterr().out)
    assert report["tool_count"] == 2 and "tools" not in report
    assert report["tools_list_without_output_schemas_chars"] < report["tools_list_chars"]
    assert main(["footprint", "--tools", "no_such_tool"]) == 2


@pytest.fixture
def vault(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "markdown_vault_graph_mcp.config.platformdirs.user_cache_dir",
        lambda _: str(tmp_path / "cache"),
    )
    monkeypatch.delenv("OBSIDIAN_GRAPH_LEDGER", raising=False)
    root = tmp_path / "notes"
    root.mkdir()
    (root / "Squash.md").write_text("# Squash\nZucchini-7f3a grows fast in warm beds.")
    return root


async def _use(cfg):
    server, db, _, _ = build_server(cfg)
    try:
        async with Client(server) as client:
            assert not (
                await client.call_tool("search_sections", {"query": "zucchini-7f3a"})
            ).is_error
            assert (await client.call_tool("read_section", {"note": "Squash"})).is_error
    finally:
        db.close()


async def test_ledger_is_off_by_default(vault):
    cfg = load_config(vault_root=vault)
    await _use(cfg)
    assert not cfg.ledger and not cfg.ledger_dir.exists()


async def test_ledger_records_sizes_but_no_arguments_or_content(vault, monkeypatch, capsys):
    monkeypatch.setenv("OBSIDIAN_GRAPH_LEDGER", "1")
    cfg = load_config(vault_root=vault)
    await _use(cfg)
    (shard,) = cfg.ledger_dir.iterdir()
    raw = shard.read_text(encoding="utf-8")
    assert "7f3a" not in raw and "Squash" not in raw and "Zucchini" not in raw
    rows = [json.loads(line) for line in raw.splitlines()]
    assert [(r["tool"], r["ok"], r["error_type"]) for r in rows] == [
        ("search_sections", True, None),
        ("read_section", False, "invalid_arguments"),
    ]
    assert rows[0]["result_chars"] > 0 and set(rows[0]) == {
        "ts",
        "tool",
        "ok",
        "error_type",
        "result_chars",
        "est_tokens",
        "elapsed_ms",
    }
    if os.name == "posix":
        assert stat.S_IMODE(shard.stat().st_mode) == 0o600
        assert stat.S_IMODE(cfg.ledger_dir.stat().st_mode) == 0o700
    with shard.open("a", encoding="utf-8") as stream:
        stream.write('{"tool": "partial')
    summary = summarize(cfg.ledger_dir)
    assert summary["calls"] == 2 and summary["skipped_lines"] == 1
    assert summary["tools"]["read_section"]["errors"] == 1
    capsys.readouterr()
    assert main(["--vault", str(vault), "ledger"]) == 0
    assert json.loads(capsys.readouterr().out)["calls"] == 2


async def test_ledger_failure_never_fails_a_tool_call(vault, caplog):
    cfg = load_config(vault_root=vault, ledger=True)
    cfg.ledger_dir.parent.mkdir(parents=True)
    cfg.ledger_dir.write_text("not a directory")
    await _use(cfg)
    assert "usage ledger disabled" in caplog.text


@pytest.mark.parametrize("toml", ["[server]\nledger = true\n", "[ledger]\nenabled = true\n"])
def test_a_vault_config_cannot_enable_the_ledger(vault, toml):
    (vault / "obsidian-graph-mcp.toml").write_text(toml)
    with pytest.raises(ValueError, match="cannot be enabled from TOML"):
        load_config(vault_root=vault)
