# Part of Odoo. See LICENSE file for full copyright and licensing details.

from typing import Literal

from lxml import etree

from .constants import BODY_TAG, XML_DECLARATION
from .node_with_children import NodeClasses
from .options import Options
from .renderer import MarkdownRenderer
from .tags import TAG_TO_NODE_CLASS


def convert_html_string(
    html: str | bytes | Literal[False] | None,
    options: Options | dict | None = None,
    node_class_overrides: NodeClasses | None = None,
) -> str:
    """Convert an HTML document or fragment to Markdown.

    The document's <body> is converted. A fragment (without <body>) is converted as the
    content of one.

    :param html: the HTML to convert. Bytes are read as UTF-8, or, if they aren't valid UTF-8,
        with the charset the document declares. Empty or falsy input (e.g. False, for an empty
        Odoo Html field) gives "".
    :param options: an `Options`, a dict of option values (see README "Options"), or None for
        the default options.
    :param node_class_overrides: overrides of the node class of tags (see `get_converter`).
    :raises ValueError: if `options` is a dict with keys that are not options.
    """
    options = Options.from_value(options)
    tree = parse_html(html)
    if tree is None:  # Nothing to convert: empty input, or bytes not in UTF-8 holding only a comment
        return ""
    body = tree.find(".//body")
    root = tree if body is None else body
    return get_converter(root, node_class_overrides).render_markdown(options=options)


def get_converter(root_node: etree._Element, node_class_overrides: NodeClasses | None = None) -> MarkdownRenderer:
    """Return the converter of the content of `root_node`.

    :param root_node: the element whose content is converted.
    :param node_class_overrides: the node class of tags, overriding `TAG_TO_NODE_CLASS` at
        every depth. An element whose tag maps to None is skipped, but its tail is still
        rendered.
    """
    node_classes = {**TAG_TO_NODE_CLASS, **(node_class_overrides or {})}
    return MarkdownRenderer(root_node, node_classes)


def parse_html(html: str | bytes | Literal[False] | None) -> etree._Element | None:
    """Return the tree of an HTML document or fragment, or None if there is nothing to parse.

    A fragment (without <body>) is parsed as the content of one. See `convert_html_string` for
    the input.
    """
    if isinstance(html, bytes):
        try:
            html = html.decode()
        except UnicodeDecodeError:
            pass  # Left to lxml, which reads the charset the document declares
    if isinstance(html, str):
        html = XML_DECLARATION.sub("", html.removeprefix("\ufeff"))
    if not html or not html.strip():
        return None
    if isinstance(html, str) and not BODY_TAG.search(html):
        # A fragment is parsed as the content of a <body> for consistency across libxml2 versions
        html = f"<body>{html}</body>"
    return etree.HTML(html)
