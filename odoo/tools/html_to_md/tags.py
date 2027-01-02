# Part of Odoo. See LICENSE file for full copyright and licensing details.

from .block_node import (
    BlockNode,
    BlockquoteNode,
    BrNode,
    DdNode,
    DlNode,
    DtNode,
    HrNode,
    HxNode,
    PNode,
    PreNode,
)
from .inline_node import ANode, CodeNode, ImgNode, InlineNode, VideoNode
from .list_node import LiNode, OlNode, UlNode
from .table_node import TableNode, TableSectionNode, TdNode, ThNode, TrNode

# Rendered like `div`
BLOCK_TAGS = (
    "address", "article", "aside", "caption", "center", "details", "div", "fieldset", "figcaption",
    "figure", "footer", "form", "header", "legend", "main", "nav", "section", "summary",
)
# Rendered as inline code
CODE_TAGS = ("code", "kbd", "samp", "tt")
# Rendered with the marks of their tag, if any (see `InlineNode.MARKS`)
INLINE_TAGS = (
    "abbr", "b", "bdi", "bdo", "big", "cite", "del", "dfn", "em", "font", "i", "ins", "label",
    "mark", "marquee", "q", "s", "small", "span", "strike", "strong", "sub", "sup", "time", "u", "var",
)
# Elements whose content is never rendered (their tail still is)
SKIPPED_TAGS = ("head", "iframe", "link", "meta", "script", "style", "template", "title")

# Node class of each tag, or None for elements that aren't rendered. Other tags are rendered
# by `NodeWithChildren`.
TAG_TO_NODE_CLASS = (
    dict.fromkeys(SKIPPED_TAGS)
    | {
        "a": ANode,
        "blockquote": BlockquoteNode,
        "br": BrNode,
        "dd": DdNode,
        "dl": DlNode,
        "dt": DtNode,
        "hr": HrNode,
        "img": ImgNode,
        "li": LiNode,
        "ol": OlNode,
        "p": PNode,
        "pre": PreNode,
        "table": TableNode,
        "tbody": TableSectionNode,
        "td": TdNode,
        "tfoot": TableSectionNode,
        "th": ThNode,
        "thead": TableSectionNode,
        "tr": TrNode,
        "ul": UlNode,
        "video": VideoNode,
    }
    | dict.fromkeys(HxNode.MARKS, HxNode)  # h1 to h6
    | dict.fromkeys(BLOCK_TAGS, BlockNode)
    | dict.fromkeys(CODE_TAGS, CodeNode)
    | dict.fromkeys(INLINE_TAGS, InlineNode)
)
