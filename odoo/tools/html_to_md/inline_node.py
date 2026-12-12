# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re

from .constants import (
    BLANK_LINES,
    FENCE_LINE,
    LINE_STRUCTURE,
    SIMPLE_WHITESPACE,
    TABLE_ROW_OR_THEMATIC_BREAK,
    UNREACHABLE_SCHEMES,
    UNSAFE_SCHEMES,
)
from .link import Link, match_scheme, render_scheme_hint
from .node_with_children import NodeWithChildren
from .style import is_tiny
from .syntax import escape_text, longest_backtick_run, split_hard_break
from .text_node import TextNode, split_surrounding_whitespace


class InlineNode(NodeWithChildren):
    """Support wrapping visible content between an opening and a closing mark (e.g., **, “ ”)."""

    MARKS = {
        "b": ("**", "**"),
        "del": ("~~", "~~"),
        "em": ("*", "*"),
        "i": ("*", "*"),
        "q": ("“", "”"),
        "s": ("~~", "~~"),
        "strike": ("~~", "~~"),
        "strong": ("**", "**"),
        "sup": ("^", ""),
        "u": ("*", "*"),
    }

    def _reduce(self, renderer_state):
        """Put the marks around the visible content of each child, inside the blocks it holds
        (see `_mark_lines`)."""
        opening, closing = ("", "") if self.plain_text else self._get_marks()
        if opening or closing:
            before_eol = self._get_before_eol()
            for child in self._children:
                assert isinstance(child, TextNode), "Typing"
                if child.content.strip():
                    child.content = self._mark_lines(
                        child.content, opening, closing, before_eol, "\n" in child.require_before,
                    ) or f"{opening}{child.content}{closing}"
        return super()._reduce(renderer_state)

    def _get_marks(self) -> tuple[str, str]:
        """Return the opening and closing marks of the element's tag: from the `inline_marks`
        option, else from `MARKS`, else none."""
        tag = self.element.tag
        inline_marks = self.options.inline_marks or {}
        return inline_marks[tag] if tag in inline_marks else self.MARKS.get(tag, ("", ""))

    @classmethod
    def _mark_lines(cls, text: str, opening: str, closing: str, before_eol: str, starts_line: bool) -> str | None:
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
            line, line_requires_marks = cls._mark_line(
                line, structure, block_start, bool(fence) or in_code, opening, closing, before_eol,
            )
            marked_lines.append(line)
            requires_linewise_marks |= line_requires_marks
        return "\n".join(marked_lines) if requires_linewise_marks else None

    @staticmethod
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


class CodeNode(InlineNode):
    """Inline code, wrapped once in more backticks than the longest backtick run inside."""

    def _get_marks(self) -> tuple[str, str]:
        """Code is marked by its backticks only: marks inside them would show as text."""
        return "", ""

    def __init__(self, *args, **kwargs):
        # A code span shows its content literally; preformatted code isn't put in a code span
        kwargs["escape_markdown"] = kwargs.get("escape_markdown", True) and kwargs.get("preformatted", False)
        super().__init__(*args, **kwargs)

    def _reduce(self, renderer_state):
        merged_node = super()._reduce(renderer_state)
        content = merged_node.content
        # Preformatted code stays as is: a code span would render its lines as one line
        if not content.strip() or self.preformatted:
            return merged_node
        backticks = "`" * (longest_backtick_run(content) + 1)
        padding = " " if content.startswith("`") or content.endswith("`") else ""
        merged_node.content = f"{backticks}{padding}{content}{padding}{backticks}"
        return merged_node


class LinkNode(NodeWithChildren):
    DEFAULT_LABEL: str = ""  # Label without content: none renders no link
    LINK_ATTRIBUTE: str = ""
    TAG: str = ""

    def _reduce(self, renderer_state):
        merged_node = super()._reduce(renderer_state)
        if self.plain_text:
            return merged_node
        target = self._get_target()
        if scheme := match_scheme(target or "", UNSAFE_SCHEMES):
            return self._add_scheme_hint(merged_node, scheme)  # The target could run code
        if target and target.strip().startswith("#"):
            return merged_node  # A part of the page, which can't be reached outside it
        # A blank line would end the label: it becomes a hard break
        content = BLANK_LINES.sub(f"{self._get_before_eol()}\n", merged_node.content)
        if target and (label := self._get_label(content, target)):
            link = Link(target, label, self.TAG)
            rendered = link.render_autolink()
            if not rendered:
                rendered = link.render(None if self._is_inline() else renderer_state.add_footnote(link.target))
            merged_node.content = rendered
        return merged_node

    def _is_inline(self) -> bool:
        """Whether the link is rendered inline instead of with a footnote."""
        return self.options.inline_links

    def _get_target(self) -> str | None:
        return self.element.get(self.LINK_ATTRIBUTE)

    def _get_label(self, content, target):
        return content or self.DEFAULT_LABEL

    @staticmethod
    def _add_scheme_hint(text_node: TextNode, scheme: str) -> TextNode:
        """Append a hint naming the dropped link's `scheme` to its text."""
        hint = render_scheme_hint(scheme)
        text_node.append(f" {hint}" if text_node.content else hint)
        return text_node


class ANode(LinkNode):
    LINK_ATTRIBUTE = "href"
    TAG = "a"
    DEFAULT_REQUIRE_BEFORE = " "

    def _get_separation_requirements(self) -> tuple[str, str]:
        """Preformatted text keeps its own whitespace: no space is added before the link."""
        return ("", "") if self.preformatted else super()._get_separation_requirements()


class ImgNode(LinkNode):
    DEFAULT_LABEL = "Image"
    LINK_ATTRIBUTE = "src"
    TAG = "img"

    def _is_inline(self) -> bool:
        return self.options.inline_images

    def _reduce(self, renderer_state):
        alt = self.element.get("alt")
        if (alt is not None and not alt.strip()) or is_tiny(self.element):
            return TextNode("")  # Decorative image, or a tracking pixel
        src = self._get_target() or ""
        alt_text = TextNode.from_text(alt or "", escape_markdown=self.escape_markdown)
        # Without a source that can be followed outside the document, only the text remains
        if self.plain_text or not src.strip() or match_scheme(src, UNREACHABLE_SCHEMES):
            return alt_text
        if scheme := match_scheme(src, UNSAFE_SCHEMES):
            return self._add_scheme_hint(alt_text, scheme)
        return super()._reduce(renderer_state)

    def _get_label(self, content, target):
        """Label from the alt text, title or file name, in that order, escaped as text."""
        labels = (SIMPLE_WHITESPACE.sub(" ", self.element.get(attr) or "").strip() for attr in ("alt", "title"))
        if not (label := next(filter(None, labels), "")):
            label_match = re.search(r"[^/]+(?=\.[a-zA-Z]+(?:\?|$))", target)
            label = label_match[0] if label_match else self.DEFAULT_LABEL
        return escape_text(label) if self.escape_markdown else label


class VideoNode(LinkNode):
    """A video, rendered as a link to its source, as emails can't play it: the label is its
    fallback text, else "Video"."""

    DEFAULT_LABEL = "Video"
    LINK_ATTRIBUTE = "src"
    TAG = "a"

    def _get_target(self) -> str | None:
        """Return the `src` of the video, else of its first `<source>`."""
        sources = (source.get("src") for source in self.element.iter("source"))
        return self.element.get(self.LINK_ATTRIBUTE) or next(filter(None, sources), None)
