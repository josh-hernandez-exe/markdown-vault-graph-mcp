"""Shared pytest fixtures."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from markdown_vault_graph_mcp.config import Config, IndexSection, VaultSection
from markdown_vault_graph_mcp.db import VaultDB
from markdown_vault_graph_mcp.indexer import Indexer

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def sample_vault(tmp_path: Path) -> Path:
    dst = tmp_path / "vault"
    shutil.copytree(FIXTURES / "sample_vault", dst)
    return dst


@pytest.fixture
def cfg(sample_vault: Path, tmp_path: Path) -> Config:
    db_path = tmp_path / "index.sqlite3"
    return Config(
        vault=VaultSection(root=sample_vault, obsidian_dir=".obsidian"),
        index=IndexSection(db_path=db_path),
    )


@pytest.fixture
def db(cfg: Config) -> VaultDB:
    d = VaultDB(cfg.resolved_db_path)
    yield d
    d.close()


@pytest.fixture
def indexer(cfg: Config, db: VaultDB) -> Indexer:
    return Indexer(cfg, db)
