# Part of Odoo. See LICENSE file for full copyright and licensing details.

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from .renderer_state import RendererState

if TYPE_CHECKING:
    from .text_node import TextNode  # Imports this module


class BaseNode(ABC):
    """Node of the conversion tree, converted to a `TextNode` (see `to_text_node`).

    Each node requires separators before and after it (`require_before`, `require_after`),
    merged with those of its neighbors when nodes are joined (see `merge_requirements`).
    """

    # Class default, the instance value can change on reduction (see `ListNode` and `LiNode`)
    DEFAULT_INDUCE_INDENT: bool = False

    def __init__(self, indentation_level: int = 0):
        self.indentation_level = indentation_level
        self.induce_indent = self.DEFAULT_INDUCE_INDENT
        # Separators required before and after the node
        self.require_before = self.require_after = ""

    @abstractmethod
    def to_text_node(self, renderer_state: RendererState) -> "TextNode":
        """Return the node's text, its children converted first."""
