
from markdown_vault_graph_mcp.parsers.latex import extract_latex
from markdown_vault_graph_mcp.parsers.mdlink import classify_mdlink, extract_mdlinks
from markdown_vault_graph_mcp.parsers.mermaid import extract_mermaid
from markdown_vault_graph_mcp.parsers.note import parse_note
from markdown_vault_graph_mcp.parsers.wikilink import extract_wikilinks
from markdown_vault_graph_mcp.regex_lab import (
    EMBED_RE,
    FENCED_CODE_RE,
    INLINE_TAG_RE,
    LATEX_BLOCK_RE,
    LATEX_INLINE_RE,
    MDLINK_RE,
    URL_SCHEME_RE,
    WIKILINK_RE,
)


def test_wikilink_variants():
    matches = [m.groups() for m in WIKILINK_RE.finditer(
        "[[A]] [[B#h]] [[C|d]] [[E#h|d]]"
    )]
    assert matches == [
        ("A", None, None),
        ("B", "h", None),
        ("C", None, "d"),
        ("E", "h", "d"),
    ]


def test_wikilink_empty_does_not_match():
    assert WIKILINK_RE.search("[[ ]]") is None
    # Note: regex itself doesn't strip code; that's the caller's job (see test_strip_code).


def test_embed():
    m = EMBED_RE.search("text ![[image.png]] more")
    assert m is not None and m.group(1) == "image.png"


def test_mdlink_groups():
    g = MDLINK_RE.search("[txt](path.md#sec)").groups()
    assert g == ("txt", "path.md", "sec")


def test_url_scheme():
    assert URL_SCHEME_RE.match("https://x")
    assert URL_SCHEME_RE.match("mailto:a@b")
    assert URL_SCHEME_RE.match("obsidian://x")
    assert not URL_SCHEME_RE.match("./relative")


def test_inline_tag():
    text = "hello #alpha and #nested/sub but not &#nbsp; or word#anchor"
    found = [m.group(1) for m in INLINE_TAG_RE.finditer(text)]
    assert "alpha" in found
    assert "nested/sub" in found
    assert "nbsp" not in found
    assert "anchor" not in found


def test_latex_inline_and_block():
    assert LATEX_INLINE_RE.search("foo $a+b$ bar")
    assert LATEX_INLINE_RE.search("foo $ leading $") is None  # leading whitespace
    assert LATEX_BLOCK_RE.search("$$\nx=y\n$$")


def test_fenced_code():
    body = "before\n```python\ncode\n```\nafter"
    m = FENCED_CODE_RE.search(body)
    assert m and m.group("info").strip() == "python"


def test_parse_note_extracts_title_tags_frontmatter():
    text = "---\ntitle: My Title\ntags: [a, b]\n---\n# H1 ignored when title set\n\nbody #c\n"
    n = parse_note(text, stem="file")
    assert n.title == "My Title"
    assert set(n.tags) == {"a", "b", "c"}
    assert n.frontmatter.get("title") == "My Title"


def test_extract_wikilinks_skips_code():
    text = "[[Real]]\n\n```\n[[Fake]]\n```\n"
    n = parse_note(text, stem="x")
    wls = extract_wikilinks(n.body_no_code)
    targets = [w.target for w in wls]
    assert "Real" in targets and "Fake" not in targets


def test_classify_mdlink_url(tmp_path):
    ml = extract_mdlinks("[ex](https://example.com)")[0]
    classify_mdlink(ml, src_dir_vault_rel="", vault_root=tmp_path, extra_roots=[])
    assert ml.target_class == "url"


def test_classify_mdlink_vault(tmp_path):
    (tmp_path / "a.md").write_text("x")
    ml = extract_mdlinks("[a](a.md)")[0]
    classify_mdlink(ml, src_dir_vault_rel="", vault_root=tmp_path, extra_roots=[])
    assert ml.target_class == "vault"
    assert ml.resolved_path == "a.md"


def test_classify_mdlink_extern(tmp_path):
    other = tmp_path.parent / "outside"
    other.mkdir(exist_ok=True)
    (other / "x.md").write_text("y")
    ml = extract_mdlinks("[x](../outside/x.md)")[0]
    classify_mdlink(ml, src_dir_vault_rel="", vault_root=tmp_path, extra_roots=[other])
    assert ml.target_class == "extern_file"
    assert ml.resolved_path is not None


def test_mermaid_extract():
    body = "```mermaid\nflowchart\nA --> B\n```\n"
    blocks = extract_mermaid(body)
    assert len(blocks) == 1
    assert "A --> B" in blocks[0].content


def test_latex_extract_block_and_inline():
    body = "$$\nA = B\n$$\n\ninline: $c=d$ and bogus $ x $"
    n = parse_note(body, stem="x")
    blocks = extract_latex(n.body_no_code)
    kinds = [b.kind for b in blocks]
    assert "block" in kinds
    assert "inline" in kinds


def test_positions_and_masking_with_frontmatter():
    note = parse_note("\ufeff---\ndate: 2026-03-01\n---\n# Garden\n\n"
                      "    [[indented]]\n\n~~~md\n[[fenced]]\n~~~\n"
                      "``literal ` [[inline]]`` <!-- [[hidden]] --> [[#Harvest]] [[Basil]]", stem="Garden")
    assert note.frontmatter["date"] == "2026-03-01"
    assert [(w.target, w.heading, w.line) for w in extract_wikilinks(note.body_no_code)] == [
        ("", "Harvest", 11), ("Basil", None, 11)]
    link, = extract_mdlinks("[seed list](<garden/Seed List.md#Herbs>)")
    assert (link.raw_target, link.heading) == ("garden/Seed List.md", "Herbs")
    math = parse_note("[[#Harvest]]\n$$\n[[formula]] #symbol\n$$\n[[Basil]] #herbs", stem="Garden")
    assert math.tags == ["herbs"]
    assert [w.target for w in extract_wikilinks(math.link_text)] == ["", "Basil"]
