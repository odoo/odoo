# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re

XML_DECLARATION = re.compile(r"^\s*<\?xml[^>]*\?>")
BODY_TAG = re.compile(r"<body[\s/>]", re.IGNORECASE)

SIMPLE_WHITESPACE = re.compile(r"[ \n\r\t]+")
# A line break and the spaces around it
LINE_BREAK = re.compile(r"[ \t]*\n[ \t]*")
# A line break ending a line, then blank lines
BLANK_LINES = re.compile(r"[ \t]*\n(?:[ \t]*\n)+")
# A thematic break (a horizontal rule), after the indentation of its line
THEMATIC_BREAK = r"(?P<rule>[-*_])(?: *(?P=rule)){2,} *$"
# Markdown syntax escaped in text (see `text_node.escape_text`):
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
#   `text_node.match_line_start`); group 1 ends where the backslash goes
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

# Starts each line of <pre> content until rendering ends, so that wrapping skips these lines
# (and the final strip keeps their indentation). lxml never yields control characters in text.
PREFORMATTED_LINE_MARK = "\x01"

# The structure starting a line of the rendered Markdown: indentation, the block structure (quote
# markers, a list item marker, a heading marker), and the mark of a <pre> line with the spaces after it
LINE_STRUCTURE = re.compile(
    r"^(?P<indent> *)(?P<block>(?P<quotes>(?:> ?)*)(?P<marker>(?:[*+-]|\d{1,9}[.)]) )?(?P<heading>#{1,6} )?)"
    rf"(?P<preformatted>{PREFORMATTED_LINE_MARK} *)?",
)
# A code fence line: the info string of a backtick fence can't contain a backtick
FENCE_LINE = re.compile(r" {0,3}(?:`{3,}[^`]*|~{3,}.*)")
# A table row or a thematic break, after the indentation and quote markers of its line
TABLE_ROW_OR_THEMATIC_BREAK = re.compile(rf"^(?:\||{THEMATIC_BREAK})")

# Image sources that can't be followed outside the original document
UNREACHABLE_SCHEMES = ("cid:", "data:")
# Link targets that can run code when followed: never rendered as links
UNSAFE_SCHEMES = ("data:", "javascript:", "vbscript:")

INDENT = " " * 3
BEFORE_EOL = "  "
BLOCK_REQUIRE_BEFORE = "\n"
BLOCK_REQUIRE_AFTER = "{eol}\n"
