"""Central home for every non-trivial regex used by the parsers.

The discipline (see ``docs/parsers.md`` / initial plan §6b):

1. Every pattern is built from *named atomic fragments* (string constants).
2. Each ``build_<name>()`` grows a single accumulator outward from the
   minimal functional regex; every intermediate step is itself a compilable
   regex that matches a real subset of the target syntax.
3. We ``logger.debug`` each step. With ``OBSIDIAN_GRAPH_LOG_LEVEL=DEBUG``
   every printed line is a copy-pasteable regex.
4. The patterns themselves are exposed as module-level compiled constants.
"""
from __future__ import annotations

import logging
import re

logger = logging.getLogger("markdown_vault_graph_mcp.regex_lab")


# --------------------------------------------------------------------------- #
# WIKILINK                                                                     #
# --------------------------------------------------------------------------- #

# Two literal opening brackets. Separate constant so closing pair stays
# textually symmetric and we can swap to alternative wiki syntaxes in tests.
_WL_OPEN = r"\[\["
_WL_CLOSE = r"\]\]"

# TARGET: 1+ chars that are NOT ``]``, ``|`` or ``#``. First char must be
# non-whitespace so ``[[ ]]`` does not match. Lazy quantifier on the tail.
_WL_TARGET = r"((?:[^\][|#\s][^\][|#\n]*?|(?=#)))"

# Optional HEADING: ``#`` then anything except ``]`` or ``|``.
_WL_HEADING = r"(?:#([^\]|]+?))?"

# Optional DISPLAY: ``|`` then anything except ``]``.
_WL_DISPLAY = r"(?:\|([^\]]+?))?"


def build_wikilink() -> re.Pattern[str]:
    prefix = _WL_OPEN + _WL_TARGET
    logger.debug("regex.wikilink.step1.minimal      = %s", step1 := prefix + _WL_CLOSE)
    prefix += _WL_HEADING
    logger.debug("regex.wikilink.step2.with_heading = %s", step2 := prefix + _WL_CLOSE)
    prefix += _WL_DISPLAY
    logger.debug("regex.wikilink.step3.full         = %s", final := prefix + _WL_CLOSE)
    _ = (step1, step2)  # silence linters
    return re.compile(final)


WIKILINK_RE = build_wikilink()


# --------------------------------------------------------------------------- #
# EMBED (image / file embed): ![[target#heading|display]]                     #
# --------------------------------------------------------------------------- #

_EMBED_BANG = r"!"


def build_embed() -> re.Pattern[str]:
    prefix = _EMBED_BANG + _WL_OPEN + _WL_TARGET
    logger.debug("regex.embed.step1.minimal = %s", prefix + _WL_CLOSE)
    prefix += _WL_HEADING
    logger.debug("regex.embed.step2.heading = %s", prefix + _WL_CLOSE)
    prefix += _WL_DISPLAY
    final = prefix + _WL_CLOSE
    logger.debug("regex.embed.step3.full    = %s", final)
    return re.compile(final)


EMBED_RE = build_embed()


# --------------------------------------------------------------------------- #
# MARKDOWN LINK: [display](target#heading)                                    #
# --------------------------------------------------------------------------- #

# DISPLAY: 1+ chars that aren't ``]``.
_MD_DISPLAY = r"\[([^\]]+)\]"
_MD_OPEN_PAREN = r"\("
_MD_CLOSE_PAREN = r"\)"

# TARGET: 1+ chars not ``)`` not whitespace not ``#``.
_MD_TARGET = r"(<[^>\n]+>|[^)\s#]+)"
_MD_HEADING = r"(?:#([^)\s]+))?"


def build_mdlink() -> re.Pattern[str]:
    prefix = _MD_DISPLAY + _MD_OPEN_PAREN + _MD_TARGET
    logger.debug("regex.mdlink.step1.minimal = %s", prefix + _MD_CLOSE_PAREN)
    prefix += _MD_HEADING
    final = prefix + _MD_CLOSE_PAREN
    logger.debug("regex.mdlink.step2.full    = %s", final)
    return re.compile(final)


MDLINK_RE = build_mdlink()


# Markdown image: ![alt](src)
_IMG_BANG = r"!"


def build_mdimage() -> re.Pattern[str]:
    final = _IMG_BANG + _MD_DISPLAY + _MD_OPEN_PAREN + _MD_TARGET + _MD_CLOSE_PAREN
    logger.debug("regex.mdimage.full = %s", final)
    return re.compile(final)


MDIMAGE_RE = build_mdimage()


# --------------------------------------------------------------------------- #
# URL SCHEME (RFC 3986)                                                       #
# --------------------------------------------------------------------------- #

# Scheme first char: ALPHA.
_SCHEME_FIRST_CHAR = r"[a-zA-Z]"
# Scheme tail: ALPHA / DIGIT / + / - / .
_SCHEME_TAIL = r"[a-zA-Z0-9+\-.]*"


def build_url_scheme() -> re.Pattern[str]:
    final = r"^" + _SCHEME_FIRST_CHAR + _SCHEME_TAIL + r":"
    logger.debug("regex.url_scheme.full = %s", final)
    return re.compile(final)


URL_SCHEME_RE = build_url_scheme()


# --------------------------------------------------------------------------- #
# INLINE TAG: ``#tag``                                                        #
# --------------------------------------------------------------------------- #

# Boundary: not preceded by a word/``#``/``&`` char (avoid CSS/HTML entities).
_TAG_BOUNDARY = r"(?<![\w&#])"
# Body: at least one letter, then word + ``/`` + ``-`` chars.
_TAG_BODY = r"#([A-Za-z][\w\-/]*)"


def build_inline_tag() -> re.Pattern[str]:
    final = _TAG_BOUNDARY + _TAG_BODY
    logger.debug("regex.inline_tag.full = %s", final)
    return re.compile(final)


INLINE_TAG_RE = build_inline_tag()


# --------------------------------------------------------------------------- #
# FENCED CODE BLOCK with optional info string                                 #
# --------------------------------------------------------------------------- #

# Opening fence at start-of-line: 3+ backticks, optional info string.
_FENCE_OPEN = r"^(?P<fence>`{3,})(?P<info>[^\n]*)\n"
_FENCE_BODY = r"(?P<body>.*?)"
# Closing fence matches the same number of backticks.
_FENCE_CLOSE = r"\n(?P=fence)\s*$"


def build_fenced_code() -> re.Pattern[str]:
    final = _FENCE_OPEN + _FENCE_BODY + _FENCE_CLOSE
    logger.debug("regex.fenced_code.full = %s", final)
    # DOTALL so .*? crosses newlines; MULTILINE so ^/$ match per line.
    return re.compile(final, re.DOTALL | re.MULTILINE)


FENCED_CODE_RE = build_fenced_code()


# --------------------------------------------------------------------------- #
# LATEX                                                                       #
# --------------------------------------------------------------------------- #

# Inline: ``$...$`` where the inner content has no leading/trailing whitespace.
_LATEX_INLINE = r"(?<!\$)\$(?!\s)([^\$\n]+?)(?<!\s)\$(?!\$)"
# Block: ``$$ ... $$`` across lines (non-greedy).
_LATEX_BLOCK = r"\$\$([\s\S]+?)\$\$"


def build_latex_inline() -> re.Pattern[str]:
    logger.debug("regex.latex_inline.full = %s", _LATEX_INLINE)
    return re.compile(_LATEX_INLINE)


def build_latex_block() -> re.Pattern[str]:
    logger.debug("regex.latex_block.full = %s", _LATEX_BLOCK)
    return re.compile(_LATEX_BLOCK)


LATEX_INLINE_RE = build_latex_inline()
LATEX_BLOCK_RE = build_latex_block()


# --------------------------------------------------------------------------- #
# H1                                                                           #
# --------------------------------------------------------------------------- #

# Single trivial pattern: documented here, no builder ceremony.
H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)

# Inline code spans close at a backtick run of exactly the opening length.
BACKTICKS_RE = re.compile(r"`+")
# Blank lines terminate Markdown paragraphs (and any unmatched inline delimiter).
PARAGRAPH_BREAK_RE = re.compile(r"\n[ \t]*\n")
COMMENT_RE = re.compile(r"<!--.*?(?:-->|\Z)|%%.*?(?:%%|\Z)", re.DOTALL)
