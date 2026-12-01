# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re

# Read in the HTML before parsing it (see `parse_html`). lxml refuses a string declaring its encoding.
XML_DECLARATION = re.compile(r"^\s*<\?xml[^>]*\?>")
BODY_TAG = re.compile(r"<body[\s/>]", re.IGNORECASE)

# Whitespace collapsed to one space in text, as browsers do
SIMPLE_WHITESPACE = re.compile(r"[ \n\r\t]+")
# A line break and the spaces around it
LINE_BREAK = re.compile(r"[ \t]*\n[ \t]*")
# A line break ending a line, then blank lines
BLANK_LINES = re.compile(r"[ \t]*\n(?:[ \t]*\n)+")
# A thematic break (a horizontal rule), after the indentation of its line
THEMATIC_BREAK = r"(?P<rule>[-*_])(?: *(?P=rule)){2,} *$"

# Starts each line of <pre> content until rendering ends, so that wrapping skips these lines
# (and the final strip keeps their indentation). lxml never yields control characters in text.
PREFORMATTED_LINE_MARK = "\x01"

# The structure starting a line of the rendered Markdown: indentation, the block structure (quote
# markers, a list item marker, a heading marker), and the mark of a <pre> line with the spaces after it
LINE_STRUCTURE = re.compile(
    r"^(?P<indent> *)(?P<block>(?P<quotes>(?:> ?)*)(?P<marker>(?:[*+-]|\d{1,9}[.)]) )?(?P<heading>#{1,6} )?)"
    rf"(?P<preformatted>{PREFORMATTED_LINE_MARK} *)?",
)
# A code fence line. The info string of a backtick fence can't contain a backtick.
FENCE_LINE = re.compile(r" {0,3}(?:`{3,}[^`]*|~{3,}.*)")
# A table row or a thematic break, after the indentation and quote markers of its line
TABLE_ROW_OR_THEMATIC_BREAK = re.compile(rf"^(?:\||{THEMATIC_BREAK})")

# Image sources that can't be followed outside the original document
UNREACHABLE_SCHEMES = ("cid:", "data:")
# Link targets that can run code when followed. They are never rendered as links.
UNSAFE_SCHEMES = ("data:", "javascript:", "vbscript:")

# Indentation of list item and definition content
INDENT = " " * 3
# Default hard break, before a line break (see the `before_eol` option)
BEFORE_EOL = "  "
# Separators required around a block (see `NodeWithChildren.DEFAULT_REQUIRE_BEFORE`)
BLOCK_REQUIRE_BEFORE = "\n"
BLOCK_REQUIRE_AFTER = "{eol}\n"
