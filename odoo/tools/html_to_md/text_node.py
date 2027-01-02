# Part of Odoo. See LICENSE file for full copyright and licensing details.

from .base_node import BaseNode
from .constants import BEFORE_EOL, SIMPLE_WHITESPACE
from .renderer_state import RendererState
from .syntax import SETEXT_UNDERLINE, escape_line_start, escape_text


class TextNode(BaseNode):
    """Rendered Markdown text, with the whitespace and the separators around it."""

    @classmethod
    def from_text(
        cls,
        start_text: str,
        preformatted: bool = False,
        before_eol: str = BEFORE_EOL,
        escape_markdown: bool = True,
        at_line_start: bool = False,
        **kwargs,
    ) -> "TextNode":
        """Return the node of `start_text`, an element's text or tail.

        Unless `escape_markdown` is False, the text is escaped (see `escape_text`).
        """
        if preformatted:
            # Kept verbatim, whitespace included: no space is added around it
            pre, text, post = "", start_text, ""
        elif start_text.isspace():
            pre, text, post = "", "", start_text
        else:
            pre, text, post = split_surrounding_whitespace(start_text)
            text = SIMPLE_WHITESPACE.sub(" ", text)
        if escape_markdown:
            text = escape_text(text, at_line_start, preformatted)
        if preformatted:
            text = cls._join_preformatted_lines(text, before_eol, at_line_start)
        return cls(
            content=text,
            starts_with_whitespace=bool(pre),
            ends_with_whitespace=bool(post),
            **kwargs,
        )

    @staticmethod
    def _join_preformatted_lines(text: str, before_eol: str, at_line_start: bool) -> str:
        """Add `before_eol` (a hard break) at the end of each line with content followed by one.

        Blank lines thus get no trailing spaces. Unless `at_line_start`, the text before the
        first line break continues a line started before it. The text after the last one
        continues in what follows. Both count as having content.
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

    def __init__(
        self, content: str, starts_with_whitespace: bool = False, ends_with_whitespace: bool = False, **kwargs,
    ):
        super().__init__(**kwargs)
        self.content = content
        self.starts_with_whitespace = starts_with_whitespace
        self.ends_with_whitespace = ends_with_whitespace
        # Whether the whitespace before the content is dropped (see `get_separator`)
        self.cancels_previous_whitespace = False
        # Whether the content ends with a list, which content after it can't continue (see `get_separator`)
        self.ends_with_list = False
        # Whether the content is a list item, which gets a marker in its list
        self.list_item = False

    def to_text_node(self, renderer_state: RendererState) -> "TextNode":
        """Return this node, which is already text."""
        return self

    def is_whitespace(self) -> bool:
        """Return whether the node has neither content nor separators: it only stands for whitespace."""
        return not (self.content or self.require_before or self.require_after)

    def concatenate(self, other: "TextNode", separator: str = "", escape_markdown: bool = True) -> "TextNode":
        """Append `other`, after the separator they require and `separator`, and return the merged node.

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
        self.content = self._drop_trailing_spaces(self.content, between)
        content = other.content
        if (
            escape_markdown
            and content[:4].lstrip(" ")[:1] in ("-", "=")  # Could be a setext underline
            and self._starts_line_under_text(self.content, between)
        ):
            first_line, newline, rest = content.partition("\n")
            content = escape_line_start(first_line, (SETEXT_UNDERLINE,)) + newline + rest
        self.content += f"{between}{content}"
        self.ends_with_whitespace = other.ends_with_whitespace
        self.ends_with_list = other.ends_with_list
        self.require_after = other.require_after
        return self

    @staticmethod
    def _drop_trailing_spaces(text: str, between: str) -> str:
        """Return `text` without the spaces ending its lines when a blank line follows them.

        A hard break before a blank line would end nothing.
        """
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

    @staticmethod
    def _starts_line_under_text(text: str, between: str) -> bool:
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

    def prepend(self, prefix: str) -> None:
        """Prepend `prefix` to the content."""
        self.content = prefix + self.content

    def append(self, suffix: str) -> None:
        """Append `suffix` to the content."""
        self.content += suffix

    def prepend_lines(self, prefix: str, skip_first: bool = False) -> None:
        """Prepend `prefix` to each line, optionally except the first.

        A blank line gets the prefix without its trailing spaces. The line breaks ending the
        content get nothing.
        """
        content = self.content.rstrip("\n")
        blank_line = prefix.rstrip(" ")
        lines = content.split("\n")
        prefixed_lines = [prefix + line if line else blank_line for line in lines]
        if skip_first:
            prefixed_lines[0] = lines[0]
        self.content = "\n".join(prefixed_lines) + self.content[len(content):]

    def get_separator(self, other: "TextNode", separator: str = "") -> str:
        """Return what goes between this node and `other`: the separator they require, then `separator`."""
        # Content after a list starts a paragraph, else Markdown reads its first line as part of
        # the list's last item. A list right after it follows it directly, as in HTML.
        after_list = self.ends_with_list and other.content and not other.induce_indent
        if self.content.endswith("\n\n"):
            breaks = ""  # Already separated by a blank line
        elif self.require_after == "\n\n" or other.require_before == "\n\n" or after_list:
            breaks = "\n" if self.content.endswith("\n") else "\n\n"  # Complete a blank line
        else:
            breaks = merge_requirements(self.require_after, other.require_before)
        space = " " if (
            (self.ends_with_whitespace or other.starts_with_whitespace)
            and not other.cancels_previous_whitespace
            and "\n" not in breaks  # A space before a line break would only trail the line
            and not self.content[-1:].isspace()
            and not other.content[:1].isspace()
        ) else ""
        return space + breaks + separator


def split_surrounding_whitespace(text: str) -> tuple[str, str, str]:
    """Return the whitespace before the content of `text`, that content, and the whitespace after it."""
    content = text.strip()
    start = len(text) - len(text.lstrip())
    return text[:start], content, text[start + len(content):]


def merge_requirements(after_a: str, before_b: str) -> str:
    """Merge the separators required after node A and before node B.

    Each is a text (a hard break, a space, or nothing) followed by line breaks. The merged
    separator has the most line breaks of either, after the text of the first that breaks the
    line, or no text before a blank line. If neither breaks the line, a hard break wins over a
    space, and a space over nothing.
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
