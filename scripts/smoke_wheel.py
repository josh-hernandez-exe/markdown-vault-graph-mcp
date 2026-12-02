"""Exercise the installed wheel's entry point and stdio transport, outside the checkout."""

import asyncio
import json
import shutil
import subprocess
import sysconfig
import tempfile
from importlib import import_module
from pathlib import Path

from mcp import Client, StdioServerParameters


async def main() -> None:
    for suffix in ("", ".config", ".parsers.note"):
        assert import_module(f"obsidian_graph_mcp{suffix}") is import_module(
            f"markdown_vault_graph_mcp{suffix}"
        )
    command = shutil.which("obsidian-graph-mcp", path=sysconfig.get_path("scripts"))
    if not command:
        raise RuntimeError("The installed wheel did not provide its entry point")
    with tempfile.TemporaryDirectory() as work:
        vault = Path(work) / "notes"
        vault.mkdir()
        (vault / "Garden.md").write_text("# Garden\nA tray of basil.\n", encoding="utf-8")
        args = ["--vault", ".", "--db", str(Path(work) / "index.sqlite3")]
        doctor = subprocess.check_output([command, *args, "doctor", "--json"], cwd=vault)
        checks = json.loads(doctor)
        assert checks and all(check["ok"] for check in checks), checks
        params = StdioServerParameters(command=command, args=[*args, "serve"], cwd=vault)
        async with Client(params) as client:
            assert "search_notes" in {t.name for t in (await client.list_tools()).tools}
            found = await client.call_tool("search_notes", {"query": "basil"})
            assert not found.is_error and found.structured_content
            assert [hit["path"] for hit in found.structured_content["result"]] == ["Garden.md"]
    print("Wheel: doctor, stdio discovery and synthetic search passed.")


if __name__ == "__main__":
    asyncio.run(main())
