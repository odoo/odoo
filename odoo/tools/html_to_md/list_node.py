# Part of Odoo. See LICENSE file for full copyright and licensing details.

import lxml.etree

from .constants import INDENT
from .node_with_children import NodeWithChildren
from .renderer_state import RendererState
from .text_node import TextNode

# CommonMark list numbers have at most 9 digits
MAX_LIST_NUMBER = 999_999_999


class ListNode(NodeWithChildren):
    """Base of the lists.

    Each item gets its marker. Nested lists are indented.
    """

    DEFAULT_INDUCE_INDENT = True
    DEFAULT_REQUIRE_BEFORE = "{eol}\n"
    DEFAULT_REQUIRE_AFTER = "\n\n"

    def _get_separation_requirements(self) -> tuple[str, str]:
        """Return the list's separators. A nested list is separated from its siblings by a line break."""
        return ("\n", "\n") if self.indentation_level else super()._get_separation_requirements()

    def _reduce(self, renderer_state: RendererState) -> TextNode:
        """Merge the items, with their markers, and the nested lists, indented."""
        # Indent nested lists directly in this list, as they get no item marker (see
        # `_get_child_prefix`). A list in an item is indented by the item (see `LiNode`).
        for child in self._children:
            assert isinstance(child, TextNode), "Typing"
            if child.induce_indent:
                child.prepend_lines(INDENT)
            child.ends_with_list = False  # In a list, what follows a list is an item
        merged_node = super()._reduce(renderer_state)
        if self.indentation_level:
            merged_node.induce_indent = True  # Nested list: no item marker of its own
        merged_node.ends_with_list = bool(merged_node.content)  # See `TextNode.get_separator`
        merged_node.list_item = False  # Its first item's node, which is now the list's
        return merged_node

    def _get_child_prefix(self, child: TextNode) -> str:
        """Return the marker of an item (see `_get_marker`)."""
        if not child.list_item:
            return ""
        marker = self._get_marker()
        # An empty item gets its marker without a trailing space
        return f"{marker} " if child.content else marker

    def _get_marker(self) -> str:
        """Return the marker of the next item."""
        raise NotImplementedError


class LiNode(NodeWithChildren):
    """List item, whose marker is added by its list."""

    DEFAULT_REQUIRE_BEFORE = "\n"
    DEFAULT_REQUIRE_AFTER = "\n"

    def _reduce(self, renderer_state: RendererState) -> TextNode:
        """Indent lines after the first one, so that they stay in the item."""
        merged_node = super()._reduce(renderer_state)
        merged_node.prepend_lines(INDENT, skip_first=True)
        merged_node.induce_indent = False  # An item gets its marker, even when it starts with a list
        merged_node.list_item = True
        return merged_node


class OlNode(ListNode):
    """Ordered list, numbered from its `start`."""

    def __init__(self, *args, element: lxml.etree._Element, **kwargs):
        super().__init__(*args, element=element, **kwargs)
        try:
            start = int(element.get("start", 1))
        except ValueError:
            start = 1
        # The number of the next item, within the range of CommonMark list numbers
        self.number = min(max(start, 0), MAX_LIST_NUMBER)

    def _get_marker(self) -> str:
        """Return the next item's number."""
        marker = f"{self.number}."
        self.number += 1
        return marker


class UlNode(ListNode):
    """Unordered list, its items marked with `*`."""

    def _get_marker(self) -> str:
        """Return `*`."""
        return "*"
