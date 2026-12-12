# Part of Odoo. See LICENSE file for full copyright and licensing details.

from itertools import dropwhile

from .constants import BLOCK_REQUIRE_AFTER, BLOCK_REQUIRE_BEFORE, INDENT, LINE_BREAK, PREFORMATTED_LINE_MARK
from .node_with_children import NodeWithChildren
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

    def __init__(self, node_classes, options, element, **kwargs):
        self.language = self._get_language(element)
        if options.fence_pre is not None:
            self.fenced = options.fence_pre
        else:
            self.fenced = self.language is not None or element.find(".//code") is not None
        if self.fenced:
            kwargs.update(plain_text=True, escape_markdown=False)
        super().__init__(node_classes, options, element, **kwargs)

    @staticmethod
    def _get_language(element) -> str | None:
        """Return the language named by a `language-*` or `lang-*` class of the `<pre>` element
        or of its `<code>`, if any."""
        for candidate in (element, element.find(".//code")):
            if candidate is None:
                continue
            for token in (candidate.get("class") or "").split():
                prefix, _, language = token.partition("-")
                if prefix in ("language", "lang") and language and "`" not in language:
                    return language
        return None

    def _reduce(self, renderer_state):
        """Drop the trailing blank lines (and leading ones of code), fence code, and mark each
        line so that wrapping leaves it as is (see `PREFORMATTED_LINE_MARK`)."""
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
    """Heading nodes"""

    DEFAULT_REQUIRE_BEFORE = "\n\n"
    DEFAULT_REQUIRE_AFTER = "\n\n"
    MARKS = {"h1": "# ", "h2": "## ", "h3": "### ", "h4": "#### ", "h5": "##### ", "h6": "###### "}

    def _reduce(self, renderer_state):
        """Prefix the whole heading content, once, with its marker, and remove line breaks."""
        merged_node = super()._reduce(renderer_state)
        merged_node.content = LINE_BREAK.sub(" ", merged_node.content.strip(" \t\n"))
        if merged_node.content.strip():
            merged_node.prepend(self.MARKS.get(self.element.tag, "# "))
        return merged_node


class BlockquoteNode(NodeWithChildren):
    DEFAULT_REQUIRE_BEFORE = "\n"
    DEFAULT_REQUIRE_AFTER = "\n\n"

    def _reduce(self, renderer_state) -> TextNode:
        merged_node = super()._reduce(renderer_state)
        # Prefix each line with '> ' so nested blockquotes naturally become '> > ' etc.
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

    def _reduce(self, renderer_state):
        merged_node = super()._reduce(renderer_state)
        merged_node.prepend_lines(INDENT)
        return merged_node


class EmptyNode(NodeWithChildren):
    """Base for leaf nodes that render fixed content with specific spaces."""

    CONTENT: str = ""

    DEFAULT_REQUIRE_AFTER = "\n"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._children.append(TextNode(self.CONTENT))


class HrNode(EmptyNode):
    """Horizontal rule."""

    CONTENT = "---"
    DEFAULT_REQUIRE_BEFORE = "\n\n"


class BrNode(EmptyNode):
    """Line break."""

    DEFAULT_REQUIRE_BEFORE = "{eol}"
    # A line break of the text, with a hard break like the others (see `TextNode._join_preformatted_lines`)
    PREFORMATTED_TEXT = "\n"
