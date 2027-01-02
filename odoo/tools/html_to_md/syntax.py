# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re
from itertools import pairwise

from .constants import THEMATIC_BREAK

# Markdown syntax escaped in text (see `escape_text`):
# - a backslash that would escape the next character: ASCII punctuation or a line break
BACKSLASH_TO_ESCAPE = re.compile(r"\\(?=[!-/:-@\[-`{-~]|\n|\Z)")
# - "<" that would open an HTML tag, a comment or an autolink
HTML_TAG_START = re.compile(r"<(?=[A-Za-z/!?])")
# - "&" that would start a character reference (named, decimal or hexadecimal)
CHARACTER_REFERENCE_START = re.compile(
    r"&(?=[A-Za-z][A-Za-z0-9]{1,31};|#[0-9]+;|#[xX][0-9a-fA-F]+;)",
)
# - "[" and "]", which make links, images and link definitions
# - block markers read at the start of a line, also kept off the start of wrapped lines (see
#   `match_line_start`). Group 1 ends where the backslash goes.
LINE_START_MARKERS = (
    re.compile(r"^( {0,3})(?=[*+-](?: |$))"),  # bullet list item
    re.compile(r"^( {0,3}\d{1,9})(?=[.)](?: |$))"),  # ordered list item
    re.compile(r"^( {0,3})(?=#{1,6}(?: |$))"),  # heading
    re.compile(r"^( {0,3})(?=>)"),  # blockquote
    re.compile(rf"^( {{0,3}})(?={THEMATIC_BREAK})"),  # thematic break
    re.compile(r"^( {0,3})(?=```|~~~)"),  # code fence
)
# - a line of "-" or "=" right under a line of text, which would make that line a heading
SETEXT_UNDERLINE = re.compile(r"^( {0,3})(?=(?:-+|=+)[ \t]*$)")
UNDER_TEXT_MARKERS = (*LINE_START_MARKERS, SETEXT_UNDERLINE)
#   Characters that can start one of these markers (after up to 3 spaces), for a quick check
LINE_START_MARKER_CHARS = frozenset("*+-#>_=`~0123456789")


def escape_line_start(line: str, markers: tuple[re.Pattern[str], ...] = LINE_START_MARKERS) -> str:
    """Escape the first of `markers` found at the start of `line` (see `match_line_start`)."""
    if match := match_line_start(line, markers):
        return f"{match[1]}\\{line[match.end(1):]}"
    return line


def escape_text(text: str, at_line_start: bool = False, preformatted: bool = False) -> str:
    """Escape the Markdown syntax that `text` would make, and leave the rest as is.

    Escaped are a backslash that would escape the next character, a `<` that would open a
    tag, a `&` that would start a character reference, `[` and `]`. Block markers (list item,
    heading, quote...) are escaped where a line starts: at the start of the text if
    `at_line_start`, after each line break if `preformatted`. After a line break, a line of
    `-` or `=` right under a line of text is escaped too (see `TextNode.concatenate` for
    lines joined between nodes).
    """
    if "\\" in text:
        text = BACKSLASH_TO_ESCAPE.sub(r"\\\\", text)  # First, not to double the backslashes added next
    if "<" in text:
        text = HTML_TAG_START.sub(r"\\<", text)
    if "&" in text:
        text = CHARACTER_REFERENCE_START.sub(r"\\&", text)
    if "[" in text or "]" in text:
        text = text.replace("[", r"\[").replace("]", r"\]")
    if not preformatted:
        return escape_line_start(text) if at_line_start else text
    lines = text.split("\n")
    escaped_lines = [escape_line_start(lines[0]) if at_line_start else lines[0]]
    for previous_line, line in pairwise(lines):
        markers = UNDER_TEXT_MARKERS if previous_line.strip() else LINE_START_MARKERS
        escaped_lines.append(escape_line_start(line, markers))
    return "\n".join(escaped_lines)


def longest_backtick_run(text: str) -> int:
    """Return the length of the longest run of backticks in `text`.

    A code span or a code fence around `text` must be longer.
    """
    return max(map(len, re.findall(r"`+", text)), default=0)


def match_line_start(line: str, markers: tuple[re.Pattern[str], ...] = LINE_START_MARKERS) -> re.Match[str] | None:
    """Return the match of the first of `markers` found at the start of `line`, if any."""
    if line.lstrip(" ")[:1] not in LINE_START_MARKER_CHARS:
        return None
    for marker in markers:
        if match := marker.match(line):
            return match
    return None


def split_hard_break(line: str, before_eol: str) -> tuple[str, str]:
    """Return `line` without the hard break (`before_eol`) ending it, and that hard break."""
    if before_eol and line.endswith(before_eol):
        return line.removesuffix(before_eol), before_eol
    return line, ""
