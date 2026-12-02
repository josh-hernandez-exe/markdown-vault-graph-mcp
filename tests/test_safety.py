from markdown_vault_graph_mcp.safety import is_inside_allowed_roots


def test_inside_root(tmp_path):
    (tmp_path / "a.md").write_text("x")
    assert is_inside_allowed_roots(tmp_path / "a.md", [tmp_path])


def test_outside_root(tmp_path):
    other = tmp_path.parent / "outside-root"
    other.mkdir(exist_ok=True)
    (other / "y.md").write_text("y")
    assert not is_inside_allowed_roots(other / "y.md", [tmp_path])


def test_extra_roots_grant_access(tmp_path):
    other = tmp_path.parent / "extras-test"
    other.mkdir(exist_ok=True)
    (other / "z.md").write_text("z")
    assert is_inside_allowed_roots(other / "z.md", [tmp_path, other])
