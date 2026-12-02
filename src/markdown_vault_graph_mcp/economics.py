"""Context-footprint measurement for MCP tool definitions.

Sizes are serialized JSON characters. Token counts are a rough ``ceil(chars / 4)``
estimate, not a tokenizer or billing figure; code and non-Latin text differ.
"""

from __future__ import annotations

import json
import math
from typing import Any


def estimate_tokens(chars: int) -> int:
    return math.ceil(chars / 4)


def _chars(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def footprint(tools: list[dict[str, Any]], instructions: str | None) -> dict[str, Any]:
    """Measure compact tools/list JSON with and without output schemas."""
    rows = []
    for tool in sorted(tools, key=lambda t: t["name"]):
        total = _chars(tool)
        rows.append(
            {
                "name": tool["name"],
                "chars": total,
                "description_chars": len(tool.get("description") or ""),
                "input_schema_chars": _chars(tool.get("inputSchema", {})),
                "output_schema_chars": _chars(tool["outputSchema"])
                if "outputSchema" in tool
                else 0,
            }
        )
    total = _chars(tools)
    without_output = _chars([{k: v for k, v in t.items() if k != "outputSchema"} for t in tools])
    instructions_chars = len(instructions or "")
    return {
        "unit": "characters of compact JSON; est_tokens = ceil(chars / 4), an estimate",
        "tool_count": len(tools),
        "tools_list_chars": total,
        "tools_list_est_tokens": estimate_tokens(total),
        "tools_list_without_output_schemas_chars": without_output,
        "instructions_chars": instructions_chars,
        "max_description_chars": max((r["description_chars"] for r in rows), default=0),
        "tools": rows,
    }


def check_budget(report: dict[str, Any], budget: dict[str, Any]) -> list[str]:
    """Return human-readable budget violations; an empty list means within budget."""
    limits = {
        "tool_count": "max_tools",
        "tools_list_chars": "max_tools_list_chars",
        "tools_list_without_output_schemas_chars": "max_tools_list_without_output_schemas_chars",
        "instructions_chars": "max_instructions_chars",
        "max_description_chars": "max_description_chars",
    }
    known = {*limits.values(), "max_tool_chars"}
    problems = [
        f"unknown budget key {key!r}" for key in budget if key not in known and key[0] != "_"
    ]
    for field, key in limits.items():
        if key in budget and report[field] > budget[key]:
            problems.append(f"{field} = {report[field]} exceeds {key} = {budget[key]}")
    per_tool = budget.get("max_tool_chars")
    if per_tool is not None:
        problems += [
            f"{row['name']} = {row['chars']} chars exceeds max_tool_chars = {per_tool}"
            for row in report["tools"]
            if row["chars"] > per_tool
        ]
    return problems
