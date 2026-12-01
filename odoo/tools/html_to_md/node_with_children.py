# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
from collections.abc import Mapping
from typing import Any

import lxml.etree

from .base_node import BaseNode
from .constants import BLOCK_REQUIRE_AFTER, BLOCK_REQUIRE_BEFORE
from .options import Options
from .renderer_state import RendererState
from .style import get_direction, has_block_display, is_hidden
from .text_node import TextNode, merge_requirements

_logger = logging.getLogger(__name__)


class NodeWithChildren(BaseNode):
    """Composite node that manages an ordered list of child nodes.

    Its children are built from the classes of `node_classes` (tag -> node class, or None
    for elements that aren't rendered), which they get too.
    """

    # Template-style configuration flags for subclasses
    # Separators required before/after the node, where "{eol}" stands for `options.before_eol`
    DEFAULT_REQUIRE_BEFORE: str = ""
    DEFAULT_REQUIRE_AFTER: str = ""
    PREFORMATTED: bool = False  # keep whitespace and line breaks; inherited by descendants
    # In preformatted text, the fixed text rendering the element, which joins the text around it
    PREFORMATTED_TEXT: str = ""

    def __init__(
        self,
        node_classes: "NodeClasses",
        options: Options,
        element: lxml.etree._Element,
        preformatted: bool = False,
        escape_markdown: bool = True,
        at_line_start: bool = False,
        plain_text: bool = False,
        direction: str = "ltr",
        **kwargs,
    ):
        """The context is given by the parent: `preformatted`, `plain_text` and `direction`
        are inherited, and the node's class or element can set them too."""
        self.preformatted = preformatted or self.PREFORMATTED
        self.escape_markdown = escape_markdown
        # Whether the node's content starts a line
        self.at_line_start = at_line_start
        # Render text only, without Markdown (marks, links, hard breaks)
        self.plain_text = plain_text
        # Direction of the text, "ltr" or "rtl": set by the element, else inherited
        self.direction = get_direction(element) or direction
        self.block_display = has_block_display(element)
        super().__init__(**kwargs)
        self.options = options
        self.require_before, self.require_after = self._get_separation_requirements()
        self.node_classes = node_classes
        self.element = element
        self._children: list[BaseNode] = []

        self._parse()

    def to_text_node(self, renderer_state: RendererState) -> TextNode:
        self._children[:] = [child.to_text_node(renderer_state) for child in self._children]
        return self._reduce(renderer_state)

    def _get_before_eol(self) -> str:
        """Return the text added before line breaks, Markdown's hard break (`{eol}`): none in
        plain text."""
        return "" if self.plain_text else self.options.before_eol

    def _get_separation_requirements(self) -> tuple[str, str]:
        """Return the separators required before and after this node, for its options.

        An inline node that its style lays out as a block is separated like a block.
        """
        require_before, require_after = self.DEFAULT_REQUIRE_BEFORE, self.DEFAULT_REQUIRE_AFTER
        if self.block_display and "\n" not in require_before + require_after:
            require_before, require_after = BLOCK_REQUIRE_BEFORE, BLOCK_REQUIRE_AFTER
        eol = self._get_before_eol()
        return require_before.replace("{eol}", eol), require_after.replace("{eol}", eol)

    def _parse(self):
        children_vals: dict[str, Any] = {
            "indentation_level": self.indentation_level + 1
            if self.induce_indent
            else self.indentation_level,
        }
        if self.preformatted:
            children_vals["preformatted"] = True
        if not self.escape_markdown:
            children_vals["escape_markdown"] = False
        text_node_vals: dict[str, Any] = children_vals | {"before_eol": self._get_before_eol()}
        if self.plain_text:
            children_vals["plain_text"] = True
        if self.direction == "rtl":
            children_vals["direction"] = "rtl"
        # Whether the next content starts a line, to escape what Markdown would read there
        at_line_start = self.at_line_start or "\n" in self.require_before

        # The element's text, then each child followed by its tail: the text is added before the
        # next child, or at the end (None)
        text = self.element.text or ""
        for child_element in (*self.element, None):
            if (
                self.preformatted
                and isinstance(child_element, lxml.etree._Element)
                and (node_class := self.node_classes.get(child_element.tag))
                and node_class.PREFORMATTED_TEXT
                and not is_hidden(child_element)
            ):
                text += node_class.PREFORMATTED_TEXT + (child_element.tail or "")
                continue
            # Whitespace-only text where a line starts is dropped, as in browsers, unless preformatted
            if text and (self.preformatted or not (at_line_start and text.isspace())):
                self._children.append(TextNode.from_text(text, at_line_start=at_line_start, **text_node_vals))
                at_line_start = False
            if child_element is not None:
                # None for a skipped element (comment, script, ...): only its tail is rendered
                child_node = self._get_child_node(child_element, at_line_start=at_line_start, **children_vals)
                if child_node is not None:
                    self._children.append(child_node)
                    at_line_start = "\n" in child_node.require_after
                text = child_element.tail or ""

    def _get_child_node(self, element: lxml.etree._Element, **kwargs) -> "NodeWithChildren | None":
        """Return the node of the child `element`, or None if it must not be rendered.

        Not rendered: hidden elements, comments, and processing instructions (non-string tag,
        e.g. `etree.Comment`).
        """
        if not isinstance(element.tag, str) or is_hidden(element):
            return None
        if element.tag not in self.node_classes:
            _logger.debug("html_to_md: no match found for tag %s, using base NodeWithChildren", element.tag)
        node_class = self.node_classes.get(element.tag, NodeWithChildren)
        if node_class is None:
            return None
        return node_class(self.node_classes, self.options, element=element, **kwargs)

    def _reduce(self, renderer_state: RendererState) -> TextNode:
        """Reduce all children to a single TextNode with appropriate prefixes and spacing."""
        if not self._children:
            return TextNode("")
        merged_node, *next_children = self._children
        assert isinstance(merged_node, TextNode), "Typing"

        # The merged node starts where this node starts. A separator required before the node
        # replaces the whitespace before it. This reads the class's requirement, not the computed
        # one, which is empty for a <br> when `before_eol` is "": the <br> still drops the space
        # before it ("-- <br>" gives "--").
        if self.DEFAULT_REQUIRE_BEFORE:
            merged_node.cancels_previous_whitespace = True
        merged_node.require_before = merge_requirements(self.require_before, merged_node.require_before)
        merged_node.prepend(self._get_child_prefix(merged_node))

        for child in next_children:
            assert isinstance(child, TextNode)
            merged_node = merged_node.concatenate(
                child, separator=self._get_child_prefix(child), escape_markdown=self.escape_markdown,
            )

        merged_node.require_after = merge_requirements(merged_node.require_after, self.require_after)
        return merged_node

    def _get_child_prefix(self, child: TextNode) -> str:
        """Generate prefix to add before child node content."""
        return ""


# Node class of each tag, or None for elements that aren't rendered
NodeClasses = Mapping[str, type[NodeWithChildren] | None]
