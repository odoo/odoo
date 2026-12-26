# Part of Odoo. See LICENSE file for full copyright and licensing details.

import re
import textwrap

from lxml import etree

from .constants import INDENT, LINE_STRUCTURE, PREFORMATTED_LINE_MARK
from .inline_node import InlineNode
from .link import render_footnote
from .node_with_children import NodeClasses, NodeWithChildren
from .options import Options
from .renderer_state import RendererState
from .syntax import UNDER_TEXT_MARKERS, match_line_start, split_hard_break

# Lines kept on one line when wrapping: footnote definitions, headings, and table rows (also quoted)
UNWRAPPABLE_LINE = re.compile(r"^(?:\[\d+]: | *(?:> ?)*(?:#{1,6}(?: |$)|\|))")
# Inline link destinations in <...>, which can't contain a line break
ANGLE_DESTINATION = re.compile(r"]\(<[^>\n]*>\)")
# Stands for spaces that must not be broken; lxml never yields NUL characters in text
UNBREAKABLE_SPACE = "\x00"


class MarkdownRenderer:
    """Renders the content of an HTML element as Markdown (see `get_converter`)."""

    def __init__(self, root_html_node: etree._Element, node_classes: NodeClasses):
        """Prepare the rendering of the content of `root_html_node`.

        :param root_html_node: the element whose content is rendered.
        :param node_classes: the node class of each tag, or None for elements that aren't
            rendered (their tail still is).
        """
        self.root_html_node = root_html_node
        self.node_classes = node_classes

    def render_markdown(self, options: Options | dict | None = None) -> str:
        """Return the Markdown of the element's content, followed by the footnotes.

        Can be called several times: each call only depends on its own `options`.

        :param options: an `Options`, a dict of option values (see README "Options"), or None for
            the default options.
        :raises ValueError: if `options` is a dict with keys that are not options.
        """
        options = Options.from_value(options)
        state = RendererState()
        root_node = self._get_root_node(options)

        markdown = root_node.to_text_node(state).content.strip()
        if state.footnote_targets:
            footnotes = (
                render_footnote(position, target)
                for position, target in enumerate(state.footnote_targets, start=1)
            )
            markdown += "\n\n\n" + f"{options.before_eol}\n".join(footnotes)

        if options.line_width:
            markdown = wrap_lines(markdown, options.line_width, options)
        return markdown.replace(PREFORMATTED_LINE_MARK, "")

    def _get_root_node(self, options: Options) -> NodeWithChildren:
        """Return the node of the root element, with the node classes that `options` call for.

        With `strip_images` or `strip_links`, images render nothing. With `strip_links`, links
        render their text.
        """
        node_classes = self.node_classes
        if options.strip_images or options.strip_links:
            node_classes = {**node_classes, "img": NodeWithChildren}  # Renders nothing
        if options.strip_links:
            node_classes = {**node_classes, "a": InlineNode}  # Renders its text
        return NodeWithChildren(
            node_classes, options, self.root_html_node, at_line_start=True, escape_markdown=options.escape_markdown,
        )


def wrap_lines(markdown: str, width: int, options: Options) -> str:
    """Wrap each line of `markdown` at `width` (see `wrap_line`)."""
    return "\n".join(
        wrapped_line
        for line in markdown.splitlines()
        for wrapped_line in wrap_line(line, width, options)
    )


def wrap_line(line: str, width: int, options: Options) -> list[str]:
    """Return the lines that `line` wraps into at `width`, keeping its Markdown structure.

    Later lines keep the line's indentation and quote markers. Under a list item, they are
    indented unless `options.lazy_list_wraps`. Words (URLs included) are never split. A hard
    line break stays at the end of the last line. Headings, footnote definitions and table
    rows are never wrapped.
    """
    if len(line) <= width or PREFORMATTED_LINE_MARK in line or UNWRAPPABLE_LINE.match(line):
        return [line]
    line, hard_break = split_hard_break(line, options.before_eol)
    line = ANGLE_DESTINATION.sub(lambda match: match[0].replace(" ", UNBREAKABLE_SPACE), line)
    structure = LINE_STRUCTURE.match(line)
    prefix = structure["indent"] + structure["quotes"]
    if structure["marker"] and not options.lazy_list_wraps:
        prefix += INDENT
    lines = textwrap.wrap(
        line,
        width=width,
        subsequent_indent=prefix,
        break_long_words=False,
        break_on_hyphens=False,
    )
    lines = _keep_block_markers_off_line_starts(lines, prefix)
    lines[-1] += hard_break
    return [wrapped_line.replace(UNBREAKABLE_SPACE, " ") for wrapped_line in lines]


def _keep_block_markers_off_line_starts(lines: list[str], prefix: str) -> list[str]:
    """Move a word that Markdown would read as structure at the start of a wrapped line to the line before.

    Structures are: a block marker, or a line of `-` or `=` (see `UNDER_TEXT_MARKERS`, as
    a wrapped line is under a line of text).

    :param lines: the wrapped lines.
    :param prefix: the prefix of the wrapped lines after the first one.
    """
    kept_lines = [lines[0]]
    for line in lines[1:]:
        text = line.removeprefix(prefix)
        while match_line_start(text, UNDER_TEXT_MARKERS):
            word, _, text = text.partition(" ")
            kept_lines[-1] += f" {word}"
        if text:
            kept_lines.append(prefix + text)
    return kept_lines
