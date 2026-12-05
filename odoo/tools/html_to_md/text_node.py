# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re

from .base_node import BaseNode
from .constants import (
    BACKSLASH_TO_ESCAPE,
    BEFORE_EOL,
    CHARACTER_REFERENCE_START,
    FENCE_LINE,
    HTML_TAG_START,
    LINE_START_MARKER_CHARS,
    LINE_START_MARKERS,
    LINE_STRUCTURE,
    SETEXT_UNDERLINE,
    SIMPLE_WHITESPACE,
    TABLE_ROW_OR_THEMATIC_BREAK,
    UNDER_TEXT_MARKERS,
)
from .renderer_state import RendererState


class TextNode(BaseNode):
    @staticmethod
    def from_text(
        start_text: str,
        preformatted: bool = False,
        before_eol: str = BEFORE_EOL,
        escape_markdown: bool = True,
        at_line_start: bool = False,
        **kwargs,
    ):
        """Return a TextNode instance from a given text input and metadata.

        Unless `escape_markdown` is False, the text is escaped (see `escape_text`).
        """
        if preformatted:
            # Kept verbatim, whitespace included: no space is added around it
            pre, post = "", ""
            text = join_preformatted_lines(start_text, before_eol, at_line_start)
        elif start_text.isspace():
            pre, text, post = "", "", start_text
        else:
            pre, text, post = split_surrounding_whitespace(start_text)
            text = SIMPLE_WHITESPACE.sub(" ", text)
        if escape_markdown:
            text = escape_text(text, at_line_start, preformatted)
        return TextNode(
            content=text,
            starts_with_whitespace=bool(pre),
            ends_with_whitespace=bool(post),
            **kwargs,
        )

    def __init__(self, content: str, starts_with_whitespace=False, ends_with_whitespace=False, **kwargs):
        super().__init__(**kwargs)
        self.content: str = content
        self.starts_with_whitespace = starts_with_whitespace
        self.ends_with_whitespace = ends_with_whitespace
        # Whether the whitespace before the content is dropped (see `get_separator`)
        self.cancels_previous_whitespace = False
        # Whether the content ends with a list, which content after it can't continue (see `get_separator`)
        self.ends_with_list = False
        # Whether the content is a list item, which gets a marker in its list
        self.list_item = False

    def to_text_node(self, renderer_state: RendererState) -> "TextNode":
        return self

    def is_whitespace(self) -> bool:
        """Whether the node has neither content nor separators: it only stands for whitespace."""
        return not (self.content or self.require_before or self.require_after)

    def concatenate(self, other: "TextNode", separator="", escape_markdown=True) -> "TextNode":
        """Append `other`, after the separator they require and `separator`, and return the
        merged node.

        A node that only stands for whitespace (see `is_whitespace`) adds nothing: its
        whitespace separates what is around it. When `self` is one, the merged node is `other`.

        Unless `escape_markdown` is False, a line of `-` or `=` that `other` starts right under
        a line of text is escaped, as it would make that line a heading.
        """
        if other.is_whitespace() and not separator:
            self.ends_with_whitespace = (
                self.ends_with_whitespace or other.starts_with_whitespace or other.ends_with_whitespace
            )
            return self
        if self.is_whitespace():
            # Nothing written yet: `other` starts after this whitespace
            other.starts_with_whitespace = (
                other.starts_with_whitespace or self.starts_with_whitespace or self.ends_with_whitespace
            )
            other.content = f"{separator}{other.content}"
            return other
        between = self.get_separator(other, separator)
        self.content = drop_trailing_spaces(self.content, between)
        content = other.content
        if (
            escape_markdown
            and content[:4].lstrip(" ")[:1] in ("-", "=")
            and starts_line_under_text(self.content, between)
        ):
            first_line, newline, rest = content.partition("\n")
            content = escape_line_start(first_line, (SETEXT_UNDERLINE,)) + newline + rest
        self.content += f"{between}{content}"
        self.ends_with_whitespace = other.ends_with_whitespace
        self.ends_with_list = other.ends_with_list
        self.require_after = other.require_after
        return self

    def prepend(self, prefix):
        self.content = prefix + self.content

    def append(self, suffix):
        self.content += suffix

    def prepend_lines(self, prefix: str, skip_first: bool = False) -> None:
        """Prepend `prefix` to each line, optionally except the first.

        A blank line gets the prefix without its trailing spaces, and the line breaks ending the
        content get nothing.
        """
        content = self.content.rstrip("\n")
        blank_line = prefix.rstrip(" ")
        self.content = "\n".join(
            line if skip_first and idx == 0 else prefix + line if line else blank_line
            for idx, line in enumerate(content.split("\n"))
        ) + self.content[len(content):]

    def get_separator(self, other: "TextNode", separator="") -> str:
        # Content after a list starts a paragraph, else Markdown reads its first line as part of
        # the list's last item. A list right after it follows it directly, as in HTML.
        after_list = self.ends_with_list and other.content and not other.induce_indent
        if self.content.endswith("\n\n"):
            second = ""  # Already separated by a blank line
        elif self.require_after == "\n\n" or other.require_before == "\n\n" or after_list:
            second = "\n" if self.content.endswith("\n") else "\n\n"  # Complete a blank line
        else:
            second = merge_requirements(self.require_after, other.require_before)
        first = " " if (
            (self.ends_with_whitespace or other.starts_with_whitespace)
            and not other.cancels_previous_whitespace
            and "\n" not in second  # A space before a line break would only trail the line
            and not self.content[-1:].isspace()
            and not other.content[:1].isspace()
        ) else ""
        return first + second + separator


def join_preformatted_lines(text: str, before_eol: str, at_line_start: bool) -> str:
    """Add `before_eol` (a hard line break) at the end of each line with content followed by a
    line with content, so that blank lines get no trailing spaces.

    The text before the first line break continues a line started before it unless
    `at_line_start`, and the text after the last one continues in what follows: both count
    as having content.
    """
    lines = text.split("\n")
    last_idx = len(lines) - 1

    def has_content(idx):
        """Return whether line `idx` has content: the first and last lines may continue outside `text`."""
        if lines[idx].strip():
            return True
        if idx == 0:
            return not at_line_start
        return idx == last_idx

    return "\n".join(
        f"{line}{before_eol}"
        if idx < last_idx and has_content(idx) and has_content(idx + 1)
        else line
        for idx, line in enumerate(lines)
    )


def escape_text(text: str, at_line_start: bool = False, preformatted: bool = False) -> str:
    """Escape the Markdown syntax that `text` would make, and leave the rest as is.

    Escaped are a backslash that would escape the next character, a `<` that would open a
    tag, a `&` that would start a character reference, `[` and `]`, and the block markers
    (list item, heading, quote...) where a line starts: at the start of the text if
    `at_line_start`, and after each line break if `preformatted`, where a line of `-` or `=`
    right under a line of text is escaped too (see `concatenate` for lines joined between
    nodes).
    """
    if "\\" in text:
        text = BACKSLASH_TO_ESCAPE.sub(r"\\\\", text)  # First, not to double the backslashes added next
    if "<" in text:
        text = HTML_TAG_START.sub(r"\\<", text)
    if "&" in text:
        text = CHARACTER_REFERENCE_START.sub(r"\\&", text)
    if "[" in text or "]" in text:
        text = text.replace("[", r"\[").replace("]", r"\]")
    if preformatted:
        lines = text.split("\n")
        return "\n".join(
            escape_line_start(line, UNDER_TEXT_MARKERS if idx and lines[idx - 1].strip() else LINE_START_MARKERS)
            if idx or at_line_start
            else line
            for idx, line in enumerate(lines)
        )
    return escape_line_start(text) if at_line_start else text


def escape_line_start(line: str, markers=LINE_START_MARKERS) -> str:
    """Escape the first of `markers` found at the start of `line` (see `match_line_start`)."""
    if match := match_line_start(line, markers):
        return f"{match[1]}\\{line[match.end(1):]}"
    return line


def match_line_start(line: str, markers=LINE_START_MARKERS) -> re.Match | None:
    """Return the match of the first of `markers` found at the start of `line`, which Markdown
    would read as structure, if any."""
    if line.lstrip(" ")[:1] not in LINE_START_MARKER_CHARS:
        return None
    for marker in markers:
        if match := marker.match(line):
            return match
    return None


def mark_lines(text: str, opening: str, closing: str, before_eol: str, starts_line: bool) -> str | None:
    """Return `text` with `opening` and `closing` marks around the text of each line, after its
    structure (see `LINE_STRUCTURE`), or None if its lines are those of one paragraph, which
    one pair of marks around `text` covers.

    Blank lines, thematic breaks, table rows, and code fences with their code can't hold marks.
    The first line has a structure only if `text` `starts_line`.
    """
    if not starts_line and "\n" not in text:
        return None  # Text within a line
    marked_lines = []
    in_code = False
    requires_linewise_marks = False
    for idx, line in enumerate(text.split("\n")):
        structure: re.Match[str] | None = LINE_STRUCTURE.match(line) if idx or starts_line else None
        block_start = line[structure.end("quotes"):].lstrip(" ") if structure else ""
        fence = FENCE_LINE.fullmatch(block_start)
        if fence:
            in_code = not in_code
        line, line_requires_marks = _mark_line(
            line, structure, block_start, bool(fence) or in_code, opening, closing, before_eol,
        )
        marked_lines.append(line)
        requires_linewise_marks |= line_requires_marks
    return "\n".join(marked_lines) if requires_linewise_marks else None


def _mark_line(
    line: str,
    structure: re.Match[str] | None,
    block_start: str,
    is_code_line: bool,
    opening: str,
    closing: str,
    before_eol: str,
) -> tuple[str, bool]:
    """Return a line with marks and whether marks must be linewise."""
    body, hard_break = split_hard_break(line, before_eol)
    prefix = body[:structure.end()] if structure else ""
    # A mark next to whitespace wouldn't open or close emphasis
    leading, line_text, trailing = split_surrounding_whitespace(body[len(prefix):])
    if is_code_line or TABLE_ROW_OR_THEMATIC_BREAK.match(block_start) or not line_text:
        return line, True
    marked_line = f"{prefix}{leading}{opening}{line_text}{closing}{trailing}{hard_break}"
    return marked_line, bool(structure and structure["block"])


def split_hard_break(line: str, before_eol: str) -> tuple[str, str]:
    """Return `line` without the hard break (`before_eol`) ending it, and that hard break."""
    if before_eol and line.endswith(before_eol):
        return line.removesuffix(before_eol), before_eol
    return line, ""


def split_surrounding_whitespace(text: str) -> tuple[str, str, str]:
    """Return the whitespace before the content of `text`, that content, and the whitespace after it."""
    content = text.strip()
    start = len(text) - len(text.lstrip())
    return text[:start], content, text[start + len(content):]


def longest_backtick_run(text: str) -> int:
    """Return the length of the longest run of backticks in `text`, which a code span or a
    code fence around it must exceed."""
    return max(map(len, re.findall(r"`+", text)), default=0)


def drop_trailing_spaces(text: str, between: str) -> str:
    """Return `text` without the spaces ending its lines when a blank line follows them: a
    hard break before a blank line would end nothing."""
    # The whitespace ending `text`, found from the end not to copy a long text
    content_end = len(text)
    while content_end and text[content_end - 1] in " \n":
        content_end -= 1
    ending = text[content_end:]
    if " " not in ending:
        return text
    # The gap between the last character of `text` and what follows
    gap = ending + between[:len(between) - len(between.lstrip(" \n"))]
    if gap.count("\n") < 2:
        return text  # No blank line
    # The spaces before the last line break end lines; those after it indent what follows
    last_line_break = gap.rfind("\n")
    return text[:content_end] + ending[:last_line_break].replace(" ", "") + ending[last_line_break:]


def starts_line_under_text(text: str, between: str) -> bool:
    """Return whether what follows `text` and `between` starts a line right under a line of text."""
    if between:
        if not between.endswith("\n") or "\n" in between[:-1]:
            return False
        end = len(text)  # The line above is the last line of `text`, with spaces from `between`
    elif text.endswith("\n"):
        end = len(text) - 1
    else:
        return False
    return bool(text[text.rfind("\n", 0, end) + 1:end].strip())


def merge_requirements(after_a: str, before_b: str) -> str:
    """Merge the separators required after node A and before node B, each a text (a hard
    break, a space, or nothing) followed by line breaks.

    The merged separator has the most line breaks of either, after the text of the first that
    breaks the line, or no text before a blank line. If neither breaks the line, a hard break
    wins over a space, and a space over nothing.
    """
    text_a, text_b = after_a.rstrip("\n"), before_b.rstrip("\n")
    line_breaks = max(len(after_a) - len(text_a), len(before_b) - len(text_b))
    if line_breaks > 1:
        text = ""
    elif text_a != after_a:
        text = text_a
    elif text_b != before_b:
        text = text_b
    elif text_b in ("", " ") and text_a:
        text = text_a
    else:
        text = text_b
    return text + "\n" * line_breaks
