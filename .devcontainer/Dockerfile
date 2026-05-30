FROM mcr.microsoft.com/devcontainers/python:1-3.12-bookworm

# The image already has Python 3.12, pip, and common build tooling. We install
# `uv` for fast, reproducible dev installs.
RUN pip install --no-cache-dir uv

WORKDIR /workspaces/obsidian-graph-mcp
