# Part of Odoo. See LICENSE file for full copyright and licensing details.

from itertools import dropwhile

import lxml.etree

from .constants import (
    BLOCK_REQUIRE_AFTER,
    BLOCK_REQUIRE_BEFORE,
    INDENT,
    LINE_BREAK,
    PREFORMATTED_LINE_MARK,
)
from .node_with_children import NodeClasses, NodeWithChildren
from .options import Options
from .renderer_state import RendererState
from .syntax import longest_backtick_run
from .text_node import TextNode


class BlockNode(NodeWithChildren):
    """Block, on its own lines, such as a `div`."""

    DEFAULT_REQUIRE_BEFORE = BLOCK_REQUIRE_BEFORE
    DEFAULT_REQUIRE_AFTER = BLOCK_REQUIRE_AFTER


class PNode(BlockNode):
    """Paragraph, separated from what surrounds it by blank lines."""

    DEFAULT_REQUIRE_BEFORE = "\n\n"
    DEFAULT_REQUIRE_AFTER = "\n\n"


class PreNode(PNode):
    """Preformatted text, as a fenced code block if it holds code (see the `fence_pre` option).

    A code block shows its content as plain text, not escaped.
    """

    PREFORMATTED = True

    def __init__(self, node_classes: NodeClasses, options: Options, element: lxml.etree._Element, **kwargs):
        self.language = self._get_language(element)
        # Without the `fence_pre` option, only code is fenced
        if options.fence_pre is not None:
            self.fenced = options.fence_pre
        else:
            self.fenced = self.language is not None or element.find(".//code") is not None
        if self.fenced:
            kwargs.update(plain_text=True, escape_markdown=False)
        super().__init__(node_classes, options, element, **kwargs)

    @staticmethod
    def _get_language(element: lxml.etree._Element) -> str | None:
        """Return the language of the code, if any.

        It is named by a `language-*` or `lang-*` class of the `<pre>` element or of its `<code>`.
        """
        for candidate in (element, element.find(".//code")):
            if candidate is None:
                continue
            for token in (candidate.get("class") or "").split():
                prefix, _, language = token.partition("-")
                if prefix in ("language", "lang") and language and "`" not in language:
                    return language
        return None

    def _reduce(self, renderer_state: RendererState) -> TextNode:
        """Return the preformatted text, or the fenced code, with its lines kept as they are.

        Trailing blank lines are dropped. Code also loses its leading blank lines. Each line is
        marked so that wrapping leaves it as is (see `PREFORMATTED_LINE_MARK`).
        """
        merged_node = super()._reduce(renderer_state)
        content = merged_node.content.rstrip()
        lines = content.split("\n")
        if self.fenced:
            lines = dropwhile(lambda line: not line.strip(" \t"), lines)
        lines = [f"{PREFORMATTED_LINE_MARK}{line}" if line.strip() else "" for line in lines]
        if self.fenced and content:
            fence = "`" * max(3, longest_backtick_run(content) + 1)
            lines = [f"{fence}{self.language or ''}", *lines, fence]
        merged_node.content = "\n".join(lines)
        return merged_node


class HxNode(BlockNode):
    """Heading, on one line after its marker (`#` to `######`)."""

    DEFAULT_REQUIRE_BEFORE = "\n\n"
    DEFAULT_REQUIRE_AFTER = "\n\n"
    MARKS = {"h1": "# ", "h2": "## ", "h3": "### ", "h4": "#### ", "h5": "##### ", "h6": "###### "}

    def _reduce(self, renderer_state: RendererState) -> TextNode:
        """Put the heading on one line, after its marker."""
        merged_node = super()._reduce(renderer_state)
        merged_node.content = LINE_BREAK.sub(" ", merged_node.content.strip(" \t\n"))
        if merged_node.content.strip():
            merged_node.prepend(self.MARKS.get(self.element.tag, "# "))
        return merged_node


class BlockquoteNode(NodeWithChildren):
    """Quote, each of its lines prefixed with `> `."""

    DEFAULT_REQUIRE_BEFORE = "\n"
    DEFAULT_REQUIRE_AFTER = "\n\n"

    def _reduce(self, renderer_state: RendererState) -> TextNode:
        """Prefix each line with `> `. The lines of a nested quote get `> > `."""
        merged_node = super()._reduce(renderer_state)
        merged_node.prepend_lines("> ")
        return merged_node


class DlNode(BlockNode):
    """Definition list: terms on their own line, definitions indented below them."""

    DEFAULT_REQUIRE_AFTER = "\n\n"


class DtNode(BlockNode):
    """Definition term, separated from the previous definition by a blank line."""

    DEFAULT_REQUIRE_BEFORE = "\n\n"
    DEFAULT_REQUIRE_AFTER = "\n"


class DdNode(BlockNode):
    """Definition, indented below its term."""

    DEFAULT_REQUIRE_BEFORE = "\n"
    DEFAULT_REQUIRE_AFTER = "\n"

    def _reduce(self, renderer_state: RendererState) -> TextNode:
        """Indent each line of the definition."""
        merged_node = super()._reduce(renderer_state)
        merged_node.prepend_lines(INDENT)
        return merged_node


class EmptyNode(NodeWithChildren):
    """Base of the elements rendered as fixed content, such as `<hr>`."""

    DEFAULT_REQUIRE_AFTER = "\n"
    CONTENT: str = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._children.append(TextNode(self.CONTENT))


class HrNode(EmptyNode):
    """Horizontal rule."""

    CONTENT = "---"
    DEFAULT_REQUIRE_BEFORE = "\n\n"


class BrNode(EmptyNode):
    """Line break."""

    DEFAULT_REQUIRE_BEFORE = "{eol}"  # A hard break
    # A line break of the text, with a hard break like the others (see `TextNode._join_preformatted_lines`)
    PREFORMATTED_TEXT = "\n"
