# Part of Odoo. See LICENSE file for full copyright and licensing details.

from .constants import INDENT
from .node_with_children import NodeWithChildren
from .text_node import TextNode

MAX_LIST_NUMBER = 999_999_999


class ListNode(NodeWithChildren):
    DEFAULT_INDUCE_INDENT = True
    DEFAULT_REQUIRE_BEFORE = "{eol}\n"
    DEFAULT_REQUIRE_AFTER = "\n\n"

    def _get_separation_requirements(self) -> tuple[str, str]:
        """Nested lists are separated from their siblings by a single line break."""
        return ("\n", "\n") if self.indentation_level else super()._get_separation_requirements()

    def _reduce(self, renderer_state):
        # Indent nested lists directly in this list, as they get no item marker (see
        # `_get_child_prefix`). A list in an item is indented by the item (see `LiNode`).
        for child in self._children:
            assert isinstance(child, TextNode), "Typing. Children are reduced before _reduce (see to_text_node)"
            if child.induce_indent:
                child.prepend_lines(INDENT)
            child.ends_with_list = False  # In a list, what follows a list is an item
        merged_node = super()._reduce(renderer_state)
        if self.indentation_level:
            merged_node.induce_indent = True  # Nested list: no item marker of its own
        merged_node.ends_with_list = bool(merged_node.content)  # See `TextNode.get_separator`
        merged_node.list_item = False  # Its first item's node, which is now the list's
        return merged_node


class LiNode(NodeWithChildren):
    DEFAULT_REQUIRE_BEFORE = "\n"
    DEFAULT_REQUIRE_AFTER = "\n"

    def _reduce(self, renderer_state):
        """Indent lines after the first one, so that they stay in the item."""
        merged_node = super()._reduce(renderer_state)
        merged_node.prepend_lines(INDENT, skip_first=True)
        merged_node.induce_indent = False  # An item gets its marker, even when it starts with a list
        merged_node.list_item = True
        return merged_node


class OlNode(ListNode):
    def __init__(self, *args, element, **kwargs):
        super().__init__(*args, element=element, **kwargs)
        try:
            start = int(element.get("start", 1))
        except ValueError:
            start = 1
        # The number of the next item: CommonMark list numbers have at most 9 digits, and aren't negative
        self.number = min(max(start, 0), MAX_LIST_NUMBER)

    def _get_child_prefix(self, child):
        if not child.list_item:
            return ""
        marker = f"{self.number}."
        self.number += 1
        # An empty item gets its marker without a trailing space
        return marker + (" " if child.content else "")


class UlNode(ListNode):
    def _get_child_prefix(self, child):
        if not child.list_item:
            return ""
        # An empty item gets its marker without a trailing space
        return "* " if child.content else "*"
