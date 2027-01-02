# Part of Odoo. See LICENSE file for full copyright and licensing details.

import unicodedata
from typing import NamedTuple

import lxml.etree

from .base_node import BaseNode
from .block_node import BlockNode
from .constants import PREFORMATTED_LINE_MARK, SIMPLE_WHITESPACE
from .node_with_children import NodeClasses
from .options import Options
from .renderer_state import RendererState
from .style import get_alignment
from .text_node import TextNode

CELL_TAGS = {"td", "th"}
# Rows and row groups
ROW_TAGS = {"tr", "thead", "tbody", "tfoot"}
# Largest spans of a cell in HTML
MAX_COLSPAN = 1000
MAX_ROWSPAN = 65534
# Unicode categories of characters that take no width: combining marks and format characters
ZERO_WIDTH_CATEGORIES = {"Cf", "Me", "Mn"}


class GridCell(NamedTuple):
    """Position of a table's grid, with the content and alignment of the cell placed there."""

    content: str
    alignment: str | None


class Row(NamedTuple):
    """Row of a table, with its cells."""

    cells: list["TdNode"]
    in_head: bool


# Positions spanned by a cell, or missing at the end of a row
EMPTY_CELL = GridCell("", None)


class TableNode(BlockNode):
    """Tables, rendered as pipe tables (GitHub Flavored Markdown) or, for layout, as blocks.

    A table is a layout table if it has the "presentation" role, contains a nested table,
    has at most one column, or has a single row that isn't a header row (see below). Its
    rows and cells are then rendered as blocks, in reading order. Emails use such tables to
    lay out their content.

    Other tables are data tables. Each cell is rendered on its own on one line. The columns
    are padded to their widest cell, so that the table also reads well as plain text. A header
    row is required: the first row is the header if it is in a `<thead>` or only has `<th>`
    cells, otherwise the header is left empty::

        |              |         |
        |--------------|--------:|
        | Much Content | Content |

    A column takes the alignment of its header cell, else of its first aligned body cell.
    """

    DEFAULT_REQUIRE_BEFORE = "\n\n"
    DEFAULT_REQUIRE_AFTER = "\n\n"

    def __init__(self, node_classes: NodeClasses, options: Options, element: lxml.etree._Element, **kwargs):
        self.layout = self._is_layout(element)
        super().__init__(node_classes, options, element, **kwargs)

    @classmethod
    def _is_layout(cls, element: lxml.etree._Element) -> bool:
        """Return whether the table `element` lays out content rather than presenting data."""
        if element.get("role") == "presentation":
            return True
        if element.find(".//table") is not None:
            return True
        rows, columns = cls._count_rows_and_columns(element)
        if columns <= 1:
            return True
        return rows == 1 and element.find(".//th") is None and element.find(".//thead") is None

    @classmethod
    def _count_rows_and_columns(cls, element: lxml.etree._Element) -> tuple[int, int]:
        """Return the number of rows with cells in `element`, and the most cells in one of them.

        `element` is a table, row group or row. Consecutive cells outside a row, up to the next
        row or row group, also form a row (see `_split_children`).
        """
        rows = columns = run = 0
        for child in element:
            if child.tag in CELL_TAGS:
                rows += not run
                run += 1
                columns = max(columns, run)
            elif child.tag in ROW_TAGS:
                run = 0
                child_rows, child_columns = cls._count_rows_and_columns(child)
                rows += child_rows
                columns = max(columns, child_columns)
        return rows, columns

    def to_text_node(self, renderer_state: RendererState) -> TextNode:
        """Render a data table as a pipe table, and a layout table as blocks."""
        if self.layout:
            return super().to_text_node(renderer_state)
        rows, stray_content = self._split_children(self._children)
        # Content outside the cells is rendered before the table, so it is reduced first, for
        # footnotes in reading order
        self._children = stray_content
        before_table = super().to_text_node(renderer_state)
        table = self._render_table(rows, renderer_state)
        if not table.content:
            return before_table
        if not before_table.content:
            return table
        return before_table.concatenate(table)

    def _render_table(self, rows: list[Row], renderer_state: RendererState) -> TextNode:
        """Return the pipe table of `rows`, or an empty node if all cells are blank."""
        grid = place_cells(
            [
                [
                    (GridCell(self._render_cell(cell, renderer_state), cell.alignment), cell.colspan, cell.rowspan)
                    for cell in row.cells
                ]
                for row in rows
            ],
        )
        first_row = rows[0] if rows else Row([], in_head=False)
        has_header = bool(first_row.cells) and (
            first_row.in_head or all(isinstance(cell, ThNode) for cell in first_row.cells)
        )
        if not has_header:
            grid = [[], *grid]  # An empty header row
        if not any(grid_cell.content for row in grid for grid_cell in row):
            return TextNode("")
        n_cols = max(map(len, grid))
        grid = [row + [EMPTY_CELL] * (n_cols - len(row)) for row in grid]
        # The header's alignment, else the first one in the body
        alignments = [
            next((row[col_idx].alignment for row in grid if row[col_idx].alignment), None)
            for col_idx in range(n_cols)
        ]
        widths = [
            max(1 if alignment else 0, *(display_width(row[col_idx].content) for row in grid))
            for col_idx, alignment in enumerate(alignments)
        ]
        lines = [
            "| "
            + " | ".join(
                pad(grid_cell.content, width, alignment)
                for grid_cell, width, alignment in zip(row, widths, alignments)
            )
            + " |"
            for row in grid
        ]
        delimiters = (render_delimiter(width, alignment) for width, alignment in zip(widths, alignments))
        lines.insert(1, "|" + "|".join(delimiters) + "|")
        text_node = TextNode("\n".join(lines))
        text_node.require_before, text_node.require_after = self.require_before, self.require_after
        return text_node

    @classmethod
    def _split_children(cls, children: list[BaseNode], in_head: bool = False) -> tuple[list[Row], list[BaseNode]]:
        """Split the `children` of a table or row group into rows and the content outside the cells.

        Both are in reading order. Consecutive cells outside a row, up to the next row or row
        group, also form a row, as browsers render them.

        :return: the rows, then the content outside the cells.
        """
        rows, stray_content, loose_cells = [], [], []
        for child in children:
            if isinstance(child, TdNode):
                loose_cells.append(child)
                continue
            if loose_cells and isinstance(child, (TrNode, TableSectionNode)):
                rows.append(Row(loose_cells, in_head))
                loose_cells = []
            if isinstance(child, TableSectionNode):
                section_rows, section_stray_content = cls._split_children(
                    child._children, child.element.tag == "thead",
                )
                rows += section_rows
                stray_content += section_stray_content
            elif isinstance(child, TrNode):
                rows.append(Row([cell for cell in child._children if isinstance(cell, TdNode)], in_head))
                stray_content += [other for other in child._children if not isinstance(other, TdNode)]
            else:
                stray_content.append(child)
        if loose_cells:
            rows.append(Row(loose_cells, in_head))
        return rows, stray_content

    def _render_cell(self, cell: "TdNode", renderer_state: RendererState) -> str:
        """Render a cell on one line, escaping the pipes that would end it.

        Line breaks become spaces, or `<br>` with the `keep_cell_linebreaks` option.
        """
        # A row is never wrapped: preformatted lines need no mark (see `PREFORMATTED_LINE_MARK`)
        content = cell.to_text_node(renderer_state).content.replace(PREFORMATTED_LINE_MARK, "")
        if self.options.keep_cell_linebreaks:
            lines = (SIMPLE_WHITESPACE.sub(" ", line).strip() for line in content.split("\n"))
            content = "<br>".join(line for line in lines if line)
        else:
            content = SIMPLE_WHITESPACE.sub(" ", content).strip()
        return content.replace("|", r"\|")


class TableSectionNode(BlockNode):
    """Row group: `<thead>`, `<tbody>` or `<tfoot>`."""


class TrNode(BlockNode):
    """Table row."""


class TdNode(BlockNode):
    """Table cell, with its spans and alignment."""

    def __init__(self, *args, element: lxml.etree._Element, **kwargs):
        super().__init__(*args, element=element, **kwargs)
        self.colspan = self._get_span(element, "colspan", MAX_COLSPAN)
        self.rowspan = self._get_span(element, "rowspan", MAX_ROWSPAN)
        self.alignment = get_alignment(element, self.direction)

    @staticmethod
    def _get_span(element: lxml.etree._Element, attribute: str, maximum: int) -> int:
        """Return the span `attribute` of a cell, clamped to `maximum`, or 1 if it is invalid."""
        try:
            span = int(element.get(attribute, 1))
        except ValueError:
            return 1
        return min(span, maximum) if span > 0 else 1


class ThNode(TdNode):
    """Header cell."""


def place_cells(rows: list[list[tuple[GridCell, int, int]]]) -> list[list[GridCell]]:
    """Place cells on a grid, from rows of (grid cell, colspan, rowspan).

    The other positions that a cell spans, to its right and below it, are left empty.
    """
    grid = []
    covered: dict[int, int] = {}  # Column -> number of rows below (at least 1) that a cell above still spans
    for row in rows:
        line = []
        for grid_cell, colspan, rowspan in row:
            if covered:
                _skip_covered_columns(line, covered)
            for offset in range(colspan):
                if rowspan > 1:
                    covered[len(line)] = rowspan - 1
                line.append(EMPTY_CELL if offset else grid_cell)
        if covered:
            _skip_covered_columns(line, covered, end=max(covered) + 1)
        grid.append(line)
    return grid


def _skip_covered_columns(line: list[GridCell], covered: dict[int, int], end: int = 0) -> None:
    """Add empty cells to `line` for the columns spanned by cells above, and up to `end`."""
    while (column := len(line)) in covered or column < end:
        if column in covered:
            covered[column] -= 1
            if not covered[column]:
                del covered[column]
        line.append(EMPTY_CELL)


def display_width(text: str) -> int:
    """Return the number of columns that `text` takes in a monospace font."""
    if text.isascii():
        return len(text)
    return sum(
        0 if unicodedata.category(char) in ZERO_WIDTH_CATEGORIES
        else 2 if unicodedata.east_asian_width(char) in "WF"
        else 1
        for char in text
    )


def pad(text: str, width: int, alignment: str | None) -> str:
    """Pad `text` with spaces to `width` columns, on the side(s) its `alignment` leaves free."""
    space = width - display_width(text)
    if alignment == "right":
        return " " * space + text
    if alignment == "center":
        return " " * (space // 2) + text + " " * (space - space // 2)
    return text + " " * space


def render_delimiter(width: int, alignment: str | None) -> str:
    """Render the delimiter row's cell for a column `width` wide, marking its `alignment`."""
    left = ":" if alignment in ("left", "center") else "-"
    right = ":" if alignment in ("right", "center") else "-"
    return f"{left}{'-' * width}{right}"
