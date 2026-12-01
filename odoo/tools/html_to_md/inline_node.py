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
from .renderer_state import RendererState
from .style import is_tiny
from .syntax import escape_text, longest_backtick_run, split_hard_break
from .text_node import TextNode, split_surrounding_whitespace


class InlineNode(NodeWithChildren):
    """Inline element, its content between the opening and closing marks of its tag (like `**`)."""

    # Marks of each tag, unless the `inline_marks` option sets them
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

    def _reduce(self, renderer_state: RendererState) -> TextNode:
        """Put the tag's marks around the visible content of each child."""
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
        """Return the opening and closing marks of the element's tag."""
        tag = self.element.tag
        inline_marks = self.options.inline_marks or {}
        return inline_marks[tag] if tag in inline_marks else self.MARKS.get(tag, ("", ""))

    @classmethod
    def _mark_lines(cls, text: str, opening: str, closing: str, before_eol: str, starts_line: bool) -> str | None:
        """Return `text` with `opening` and `closing` marks on each of its lines, or None.

        The marks go around the text of each line, after its structure (see `LINE_STRUCTURE`).
        None means that the lines are those of one paragraph, which one pair of marks around
        `text` covers.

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
        """Return `line` with marks around its text, then whether the marks must go on each line."""
        body, hard_break = split_hard_break(line, before_eol)
        prefix = body[:structure.end()] if structure else ""
        # A mark next to whitespace wouldn't open or close emphasis
        leading, line_text, trailing = split_surrounding_whitespace(body[len(prefix):])
        if is_code_line or TABLE_ROW_OR_THEMATIC_BREAK.match(block_start) or not line_text:
            return line, True  # Marks around several lines would include this one, which can't hold them
        marked_line = f"{prefix}{leading}{opening}{line_text}{closing}{trailing}{hard_break}"
        return marked_line, bool(structure and structure["block"])


class CodeNode(InlineNode):
    """Inline code, wrapped once in more backticks than the longest backtick run inside."""

    def __init__(self, *args, **kwargs):
        # A code span shows its content literally. Preformatted code isn't put in a code span.
        kwargs["escape_markdown"] = kwargs.get("escape_markdown", True) and kwargs.get("preformatted", False)
        super().__init__(*args, **kwargs)

    def _get_marks(self) -> tuple[str, str]:
        """Return no marks: inside the backticks, they would show as text."""
        return "", ""

    def _reduce(self, renderer_state: RendererState) -> TextNode:
        """Wrap the content in a code span, unless it is blank or preformatted."""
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
    """Base of the elements rendered as Markdown links: links, images and videos.

    The target goes in a footnote, or inline (see `_is_inline`). Targets that could run code
    are sanitized.
    """

    # Label of a link without content. Without a label, no link is rendered.
    DEFAULT_LABEL: str = ""
    # Attribute of the target
    LINK_ATTRIBUTE: str = ""
    # Tag that the link is formatted as (see `Link`)
    TAG: str = ""

    def _reduce(self, renderer_state: RendererState) -> TextNode:
        """Render the content as a link to the target, if the target can be followed outside the page."""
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
        """Return whether the link is rendered inline instead of with a footnote."""
        return self.options.inline_links

    def _get_target(self) -> str | None:
        """Return the target, from the element's `LINK_ATTRIBUTE`."""
        return self.element.get(self.LINK_ATTRIBUTE)

    def _get_label(self, content: str, target: str) -> str:
        """Return the label of the link: its content, else `DEFAULT_LABEL`."""
        return content or self.DEFAULT_LABEL

    @staticmethod
    def _add_scheme_hint(text_node: TextNode, scheme: str) -> TextNode:
        """Append a hint naming the dropped link's `scheme` to its text."""
        hint = render_scheme_hint(scheme)
        text_node.append(f" {hint}" if text_node.content else hint)
        return text_node


class ANode(LinkNode):
    """Link, to its `href`."""

    LINK_ATTRIBUTE = "href"
    TAG = "a"
    DEFAULT_REQUIRE_BEFORE = " "

    def _get_separation_requirements(self) -> tuple[str, str]:
        """Preformatted text keeps its own whitespace: no space is added before the link."""
        return ("", "") if self.preformatted else super()._get_separation_requirements()


class ImgNode(LinkNode):
    """Image, labeled with its alt text, title or file name (see `_get_label`)."""

    DEFAULT_LABEL = "Image"
    LINK_ATTRIBUTE = "src"
    TAG = "img"

    def _is_inline(self) -> bool:
        """Return whether the image is rendered inline instead of with a footnote."""
        return self.options.inline_images

    def _reduce(self, renderer_state: RendererState) -> TextNode:
        """Render the image as a link, else as its alt text."""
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

    def _get_label(self, content: str, target: str) -> str:
        """Return the alt text, else the title, else the file name, escaped as text."""
        labels = (SIMPLE_WHITESPACE.sub(" ", self.element.get(attr) or "").strip() for attr in ("alt", "title"))
        if not (label := next(filter(None, labels), "")):
            label_match = re.search(r"[^/]+(?=\.[a-zA-Z]+(?:\?|$))", target)  # File name without extension
            label = label_match[0] if label_match else self.DEFAULT_LABEL
        return escape_text(label) if self.escape_markdown else label


class VideoNode(LinkNode):
    """Video, rendered as a link to its source, as emails can't play it.

    The label is its fallback text, else "Video".
    """

    DEFAULT_LABEL = "Video"
    LINK_ATTRIBUTE = "src"
    TAG = "a"  # A link, not an image

    def _get_target(self) -> str | None:
        """Return the `src` of the video, else of its first `<source>`."""
        sources = (source.get("src") for source in self.element.iter("source"))
        return self.element.get(self.LINK_ATTRIBUTE) or next(filter(None, sources), None)
