"""Compatibility for the former package name. New code uses markdown_vault_graph_mcp."""

import sys
from importlib import import_module
from pkgutil import walk_packages

import markdown_vault_graph_mcp

if __name__ == "__main__":
    from markdown_vault_graph_mcp.cli import main

    raise SystemExit(main())

# Use the same module objects under both names, including nested parser modules.
# Only users importing the legacy namespace pay the cost of loading its submodules.
prefix = markdown_vault_graph_mcp.__name__ + "."
for module in walk_packages(markdown_vault_graph_mcp.__path__, prefix):
    sys.modules[f"{__name__}.{module.name.removeprefix(prefix)}"] = import_module(module.name)
sys.modules[__name__] = markdown_vault_graph_mcp
