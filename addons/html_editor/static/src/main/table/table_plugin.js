import { Plugin } from "@html_editor/plugin";
import { baseContainerGlobalSelector } from "@html_editor/utils/base_container";
import { isBlock } from "@html_editor/utils/blocks";
import {
    fillEmpty,
    fillShrunkPhrasingParent,
    removeClass,
    removeStyle,
} from "@html_editor/utils/dom";
import {
    getDeepestPosition,
    isProtected,
    isProtecting,
    isEmptyBlock,
    nextLeaf,
    previousLeaf,
    isTableCell,
} from "@html_editor/utils/dom_info";
import {
    ancestors,
    closestElement,
    createDOMPathGenerator,
    descendants,
    firstLeaf,
    lastLeaf,
    selectElements,
} from "@html_editor/utils/dom_traversal";
import { parseHTML } from "@html_editor/utils/html";
import { DIRECTIONS, leftPos, rightPos, nodeSize } from "@html_editor/utils/position";
import { withSequence } from "@html_editor/utils/resource";
import { findInSelection } from "@html_editor/utils/selection";
import { getColumnIndex, getRowIndex, getTableCells } from "@html_editor/utils/table";
import { isBrowserFirefox } from "@web/core/browser/feature_detection";
import { getActiveHotkey } from "@web/core/hotkeys/hotkey_service";
import { isHtmlContentSupported } from "@html_editor/core/selection_plugin";

export const BORDER_SENSITIVITY = 5;

const tableInnerComponents = new Set(["THEAD", "TBODY", "TFOOT", "TR", "TH", "TD"]);
function isUnremovableTableComponent(node, root) {
    if (!tableInnerComponents.has(node.nodeName)) {
        return false;
    }
    if (!root) {
        return true;
    }
    const closestTable = closestElement(node, "table");
    return !root.contains(closestTable);
}

/**
 * @typedef { Object } TableShared
 * @property { TablePlugin['addColumn'] } addColumn
 * @property { TablePlugin['addRow'] } addRow
 * @property { TablePlugin['turnIntoHeader'] } turnIntoHeader
 * @property { TablePlugin['moveColumn'] } moveColumn
 * @property { TablePlugin['moveRow'] } moveRow
 * @property { TablePlugin['removeColumn'] } removeColumn
 * @property { TablePlugin['removeRow'] } removeRow
 * @property { TablePlugin['turnIntoRow'] } turnIntoRow
 * @property { TablePlugin['resetRowHeight'] } resetRowHeight
 * @property { TablePlugin['resetColumnWidth'] } resetColumnWidth
 * @property { TablePlugin['resetTableSize'] } resetTableSize
 * @property { TablePlugin['clearColumnContent'] } clearColumnContent
 * @property { TablePlugin['clearRowContent'] } clearRowContent
 */

/**
 * @typedef {((el: HTMLElement) => void)[]} deselect_custom_selected_nodes_handlers
 */

/**
 * This plugin only contains the table manipulation and selection features. All UI overlay
 * code is located in the table_ui plugin
 */
export class TablePlugin extends Plugin {
    static id = "table";
    static dependencies = [
        "baseContainer",
        "dom",
        "history",
        "selection",
        "delete",
        "split",
        "color",
    ];
    static shared = [
        "insertTable",
        "addColumn",
        "addRow",
        "removeColumn",
        "removeRow",
        "moveColumn",
        "turnIntoHeader",
        "turnIntoRow",
        "moveRow",
        "resetRowHeight",
        "resetColumnWidth",
        "resetTableSize",
        "clearColumnContent",
        "clearRowContent",
    ];
    /** @type {import("plugins").EditorResources} */
    resources = {
        user_commands: [
            {
                id: "insertTable",
                run: (params) => {
                    this.insertTable(params);
                },
                isAvailable: isHtmlContentSupported,
            },
        ],
        toolbar_namespace_providers: [
            withSequence(
                90,
                (targetedNodes, editableSelection) =>
                    closestElement(editableSelection.anchorNode, ".o_selected_td") && "compact"
            ),
        ],

        /** Handlers */
        selectionchange_handlers: withSequence(5, this.updateSelectionTable.bind(this)),
        clipboard_content_processors: this.processContentForClipboard.bind(this),
        clean_for_save_handlers: ({ root }) => this.deselectTable(root),
        before_line_break_handlers: this.resetTableSelection.bind(this),
        before_split_block_handlers: this.resetTableSelection.bind(this),
        before_insert_processors: this.normalizeTableStructure.bind(this),

        /** Overrides */
        tab_overrides: withSequence(20, this.handleTab.bind(this)),
        shift_tab_overrides: withSequence(20, this.handleShiftTab.bind(this)),
        delete_range_overrides: this.handleDeleteRange.bind(this),
        color_apply_overrides: this.applyTableColor.bind(this),

        unremovable_node_predicates: isUnremovableTableComponent,
        unsplittable_node_predicates: (node) =>
            node.nodeName === "TABLE" || tableInnerComponents.has(node.nodeName),
        fully_selected_node_predicates: (node) => !!closestElement(node, ".o_selected_td"),
        targeted_nodes_processors: this.adjustTargetedNodes.bind(this),
        move_node_whitelist_selectors: "table",
        selection_blocker_predicates: (node) => {
            if (node.nodeName === "TABLE") {
                return true;
            }
        },
        selection_placeholder_container_predicates: (container) => {
            if (container.nodeName === "TABLE") {
                return false;
            } else if (["TD", "TH"].includes(container.nodeName) && container.closest(".o_table")) {
                return true;
            }
        },
        normalize_handlers: [
            this.distributeTableColorsToAllCells.bind(this),
            this.populateTableSpans.bind(this),
        ],
        overlay_selection_target_rect_providers: this.getTableSelectionRangeRect.bind(this),
        selected_background_color_providers: withSequence(
            5,
            this.computeBackgroundColorForTable.bind(this)
        ),
    };

    setup() {
        this.addDomListener(this.editable, "mousedown", this.onMousedown);
        this.addDomListener(this.editable, "mouseup", this.onMouseup);
        this.addDomListener(this.editable, "keydown", (ev) => {
            this._isKeyDown = true;
            const arrowHandled = ["arrowup", "control+arrowup", "arrowdown", "control+arrowdown"];
            if (arrowHandled.includes(getActiveHotkey(ev))) {
                this.navigateCell(ev);
            }
            const shiftArrowHandled = [
                "shift+arrowup",
                "shift+arrowright",
                "shift+arrowdown",
                "shift+arrowleft",
                "control+shift+arrowup",
                "control+shift+arrowright",
                "control+shift+arrowdown",
                "control+shift+arrowleft",
            ];
            if (shiftArrowHandled.includes(getActiveHotkey(ev))) {
                this.isShiftArrowKeyboardSelection = true;
                this.updateTableKeyboardSelection(ev);
            }
        });
        this.onMousemove = this.onMousemove.bind(this);

        this.normalizeTableStructure(this.editable);
        // A previous version set the width and margin on tbody, move them back.
        this.editable.querySelectorAll("table").forEach((table) => {
            // A previous version removed both properties from the table when it moved
            // them, so a table that still has one of them was never migrated.
            if (table.style.width || table.style.marginLeft) {
                return;
            }
            const tBody = table.tBodies[0];
            for (const property of ["width", "margin-left"]) {
                if (tBody.style[property]) {
                    table.style[property] = tBody.style[property];
                    removeStyle(tBody, property);
                }
            }
        });
    }

    handleTab() {
        const selection = this.dependencies.selection.getEditableSelection();
        const inTable = closestElement(selection.anchorNode, "table");
        if (inTable) {
            // Move cursor to next cell.
            const shouldAddNewRow = !this.shiftCursorToTableCell(1);
            if (shouldAddNewRow) {
                this.addRow("after", findInSelection(selection, "tr"));
                this.shiftCursorToTableCell(1);
                this.dependencies.history.addStep();
            }
            return true;
        }
    }

    handleShiftTab() {
        const selection = this.dependencies.selection.getEditableSelection();
        const inTable = closestElement(selection.anchorNode, "table");
        if (inTable) {
            // Move cursor to previous cell.
            this.shiftCursorToTableCell(-1);
            return true;
        }
    }

    /**
     * Inherits table-level colors to all child tds to make it
     * easier to add/remove style on tables.
     *
     * @param {Element} root
     */
    distributeTableColorsToAllCells(root) {
        [...root.querySelectorAll("table")]
            .filter((table) => table.style["color"] || table.style["backgroundColor"])
            .forEach((table) => {
                const tds = [...table.querySelectorAll("td")].filter(
                    (td) => closestElement(td, "table") === table
                );
                for (const td of tds) {
                    td.style["color"] = td.style["color"] || table.style["color"];
                    td.style["backgroundColor"] =
                        td.style["backgroundColor"] || table.style["backgroundColor"];
                }
                table.style["color"] = "";
                table.style["backgroundColor"] = "";
            });
    }

    createTable({ rows = 2, cols = 2 } = {}) {
        const baseContainer = this.dependencies.baseContainer.createBaseContainer();
        fillShrunkPhrasingParent(baseContainer);
        const baseContainerHtml = baseContainer.outerHTML;
        const tdsHtml = new Array(cols).fill(`<td>${baseContainerHtml}</td>`).join("");
        const trsHtml = new Array(rows).fill(`<tr>${tdsHtml}</tr>`).join("");
        const tableHtml = `<table class="table table-bordered o_table"><tbody>${trsHtml}</tbody></table>`;
        return parseHTML(this.document, tableHtml);
    }

    _insertTable({ rows = 2, cols = 2 } = {}) {
        const newTable = this.createTable({ rows, cols });
        const [table] = this.dependencies.dom.insert(newTable);
        return table;
    }
    insertTable({ rows = 2, cols = 2 } = {}) {
        const table = this._insertTable({ rows, cols });
        this.dependencies.selection.setCursorStart(
            table.querySelector(baseContainerGlobalSelector)
        );
        this.dependencies.history.addStep();
    }
    /**
     * @param {'before'|'after'} position
     * @param {HTMLTableCellElement} reference
     */
    addColumn(position, reference) {
        const columnIndex = getColumnIndex(reference);
        const table = closestElement(reference, "table");
        const tableWidth = table.style.width && parseFloat(table.style.width);
        const referenceColumn = table.querySelectorAll(
            `tr :is(td, th):nth-of-type(${columnIndex + 1})`
        );
        const referenceCellWidth = reference.style.width
            ? parseFloat(reference.style.width)
            : reference.clientWidth;
        // Temporarily set widths so proportions are respected.
        const firstRow = table.querySelector("tr");
        const firstRowCells = [...firstRow.children].filter(
            (child) => child.nodeName === "TD" || child.nodeName === "TH"
        );
        let totalWidth = 0;
        if (tableWidth) {
            for (const cell of firstRowCells) {
                const width = parseFloat(cell.style.width);
                cell.style.width = width + "px";
                // Spread the widths to preserve proportions.
                // -1 for the width of the border of the new column.
                const newWidth = Math.max(
                    Math.round((width * tableWidth) / (tableWidth + referenceCellWidth - 1)),
                    13
                );
                cell.style.width = newWidth + "px";
                totalWidth += newWidth;
            }
        }
        referenceColumn.forEach((cell, rowIndex) => {
            const newCell = this.document.createElement(cell.tagName);
            const baseContainer = this.dependencies.baseContainer.createBaseContainer();
            baseContainer.append(this.document.createElement("br"));
            newCell.append(baseContainer);
            cell[position](newCell);
            // If the first row is a header, ensure the new column's
            // first cell is also marked as a header (<th>).
            if (rowIndex === 0 && cell.classList.contains("o_table_header")) {
                newCell.classList.add("o_table_header");
            }
            if (rowIndex === 0 && tableWidth) {
                newCell.style.width = cell.style.width;
                totalWidth += parseFloat(cell.style.width);
            }
        });
        if (tableWidth) {
            if (totalWidth !== tableWidth - 1) {
                // -1 for the width of the border of the new column.
                firstRowCells[firstRowCells.length - 1].style.width =
                    parseFloat(firstRowCells[firstRowCells.length - 1].style.width) +
                    (tableWidth - totalWidth - 1) +
                    "px";
            }
            // Fix the table and row's width so it doesn't change.
            table.style.width = tableWidth + "px";
        }
    }
    /**
     * @param {'before'|'after'} position
     * @param {HTMLTableRowElement} reference
     */
    addRow(position, reference) {
        const referenceRowHeight = reference.style.height && parseFloat(reference.style.height);
        const newRow = this.document.createElement("tr");
        if (referenceRowHeight) {
            newRow.style.height = referenceRowHeight + "px";
        }
        const cells = reference.querySelectorAll("td, th");
        const referenceRowWidths = [...cells].map((cell) => cell.style.width);
        newRow.append(
            ...Array.from(cells).map(() => {
                const td = this.document.createElement("td");
                const baseContainer = this.dependencies.baseContainer.createBaseContainer();
                baseContainer.append(this.document.createElement("br"));
                td.append(baseContainer);
                return td;
            })
        );
        reference[position](newRow);
        if (referenceRowHeight) {
            newRow.style.height = referenceRowHeight + "px";
        }
        // Preserve the width of the columns (applied only on the first row).
        if (getRowIndex(newRow) === 0) {
            let columnIndex = 0;
            for (const column of newRow.children) {
                column.style.width = referenceRowWidths[columnIndex];
                cells[columnIndex].style.width = "";
                columnIndex++;
            }
        }
    }
    /**
     * @param {HTMLTableRowElement} reference
     */
    turnIntoHeader(reference) {
        const preserveSelection = this.dependencies.selection.preserveSelection();
        [...reference.children].forEach((td) => {
            if (td.nodeName == "TD") {
                const th = this.document.createElement("th");
                if (td.style?.cssText.length) {
                    th.style.cssText = td.style?.cssText;
                }
                th.classList.add("o_table_header");
                th.append(...td.childNodes);
                td.replaceWith(th);
            }
        });
        preserveSelection.restore();
    }
    /**
     * @param {HTMLTableRowElement} reference
     */
    turnIntoRow(reference) {
        const preserveSelection = this.dependencies.selection.preserveSelection();
        [...reference.children].forEach((th) => {
            if (th.nodeName == "TH") {
                const td = this.document.createElement("td");
                if (th.style?.cssText.length) {
                    td.style.cssText = th.style?.cssText;
                }
                td.append(...th.childNodes);
                th.replaceWith(td);
            }
        });
        preserveSelection.restore();
    }
    /**
     * @param {HTMLTableCellElement} cell
     */
    removeColumn(cell) {
        const table = closestElement(cell, "table");
        const selectedTds = table.querySelectorAll(".o_selected_td");
        let startColumnIndex, endColumnIndex;
        if (selectedTds.length) {
            startColumnIndex = getColumnIndex(selectedTds[0]);
            endColumnIndex = getColumnIndex(selectedTds[selectedTds.length - 1]);
        } else {
            startColumnIndex = endColumnIndex = getColumnIndex(cell);
        }
        const siblingCell =
            cell.parentElement.children[startColumnIndex - 1] ||
            cell.parentElement.children[endColumnIndex + 1];
        for (const row of table.rows) {
            for (let columnIndex = endColumnIndex; columnIndex >= startColumnIndex; columnIndex--) {
                row.cells[columnIndex].remove();
            }
        }
        siblingCell
            ? this.dependencies.selection.setCursorEnd(lastLeaf(siblingCell))
            : this.deleteTable(table);
    }
    /**
     * @param {HTMLTableRowElement} row
     */
    removeRow(row) {
        const table = closestElement(row, "table");
        const selectedTds = table.querySelectorAll(".o_selected_td");
        let startRowIndex, endRowIndex;
        if (selectedTds.length) {
            startRowIndex = getRowIndex(selectedTds[0]);
            endRowIndex = getRowIndex(selectedTds[selectedTds.length - 1]);
        } else {
            startRowIndex = endRowIndex = getRowIndex(row);
        }
        const siblingRow = table.rows[startRowIndex - 1] || table.rows[endRowIndex + 1];
        for (let rowIndex = endRowIndex; rowIndex >= startRowIndex; rowIndex--) {
            table.rows[rowIndex].remove();
        }
        siblingRow
            ? this.dependencies.selection.setCursorEnd(lastLeaf(siblingRow.cells[0]))
            : this.deleteTable(table);
    }
    /**
     * @param {'left'|'right'} position
     * @param {HTMLTableCellElement} cell
     */
    moveColumn(position, cell) {
        const columnIndex = getColumnIndex(cell);
        const nColumns = cell.parentElement.children.length;
        if (
            columnIndex < 0 ||
            (position === "left" && columnIndex === 0) ||
            (position !== "left" && columnIndex === nColumns - 1)
        ) {
            return;
        }

        const trs = cell.parentElement.parentElement.children;
        const tdsToMove = [...trs].map((tr) => tr.children[columnIndex]);
        const selectionToRestore = this.dependencies.selection.getEditableSelection();
        if (position === "left") {
            tdsToMove.forEach((td) => td.previousElementSibling.before(td));
        } else {
            tdsToMove.forEach((td) => td.nextElementSibling.after(td));
        }
        this.dependencies.selection.setSelection(selectionToRestore);
    }
    /**
     * @param {'up'|'down'} position
     * @param {HTMLTableRowElement} row
     */
    moveRow(position, row) {
        const selectionToRestore = this.dependencies.selection.getEditableSelection();
        let adjustedRow;
        if (position === "up") {
            const isPreviousRowHeader =
                [...row.previousElementSibling.children][0].nodeName === "TH";
            row.previousElementSibling?.before(row);
            adjustedRow = row;
            if (isPreviousRowHeader) {
                this.turnIntoHeader(row);
                this.turnIntoRow(row.nextElementSibling);
            }
        } else {
            const isRowHeader = [...row.children][0].nodeName === "TH";
            row.nextElementSibling?.after(row);
            adjustedRow = row.previousElementSibling;
            if (isRowHeader) {
                this.turnIntoHeader(adjustedRow);
                this.turnIntoRow(row);
            }
        }

        // If the moved row becomes the first row, copy the widths of its td
        // elements from the previous first row, as td widths are only applied
        // to the first row.
        if (!adjustedRow.previousElementSibling) {
            adjustedRow.childNodes.forEach((cell, index) => {
                cell.style.width = adjustedRow.nextElementSibling.childNodes[index].style.width;
            });
        }
        this.dependencies.selection.setSelection(selectionToRestore);
    }

    /**
     * @param {HTMLTableElement} table
     */
    normalizeRowHeight(table) {
        const rows = [...table.rows];
        const referenceRow = rows.find((row) => !row.style.height);
        const referenceRowHeight = parseFloat(getComputedStyle(referenceRow).height);
        rows.forEach((row) => {
            if (
                row.style.height &&
                Math.abs(parseFloat(row.style.height) - referenceRowHeight) <= 1
            ) {
                row.style.height = "";
            }
        });
    }

    /**
     * @param {HTMLTableRowElement} row
     */
    resetRowHeight(row) {
        const table = closestElement(row, "table");
        row.style.height = "";
        this.normalizeRowHeight(table);
    }

    /**
     * @param {HTMLTableElement} table
     */
    normalizeColumnWidth(table) {
        const rows = [...table.rows];
        const firstRowCells = [...rows[0].cells];
        const tableWidth = parseFloat(table.style.width);
        if (tableWidth) {
            const expectedCellWidth = tableWidth / firstRowCells.length;
            firstRowCells.forEach((cell, i) => {
                const cellWidth = parseFloat(cell.style.width);
                if (cellWidth && Math.abs(cellWidth - expectedCellWidth) <= 1) {
                    rows.forEach((row) => (row.cells[i].style.width = ""));
                }
            });
        }
    }

    /**
     * @param {HTMLTableCellElement} cell
     */
    resetColumnWidth(cell) {
        const currentCellWidth = parseFloat(cell.style.width);
        if (!currentCellWidth) {
            return;
        }

        const table = closestElement(cell, "table");
        const tableWidth = parseFloat(table.style.width);
        const currentRow = cell.parentElement;
        const currentRowCells = [...currentRow.cells];
        const rowCellCount = currentRowCells.length;
        const expectedCellWidth = tableWidth / rowCellCount;
        const widthDifference = currentCellWidth - expectedCellWidth;
        const currentColumnIndex = getColumnIndex(cell);

        let totalWidthLeftOfCell = 0,
            totalWidthRightOfCell = 0;
        currentRowCells.forEach((rowCell, i) => {
            const cellWidth = parseFloat(rowCell.style.width) || rowCell.clientWidth;
            if (i < currentColumnIndex) {
                totalWidthLeftOfCell += cellWidth;
            } else if (i > currentColumnIndex) {
                totalWidthRightOfCell += cellWidth;
            }
        });

        let expectedWidthLeftOfCell = currentColumnIndex * expectedCellWidth;
        let expectedWidthRightOfCell = (rowCellCount - 1 - currentColumnIndex) * expectedCellWidth;
        let cellsToAdjust = [];
        for (
            let i = currentColumnIndex - 1;
            i >= 0 && Math.abs(expectedWidthLeftOfCell - totalWidthLeftOfCell) > 1;
            i--
        ) {
            cellsToAdjust.push(currentRowCells[i]);
            totalWidthLeftOfCell -=
                parseFloat(currentRowCells[i].style.width) || currentRowCells[i].clientWidth;
            expectedWidthLeftOfCell -= expectedCellWidth;
        }
        for (
            let j = currentColumnIndex + 1;
            j < rowCellCount && Math.abs(expectedWidthRightOfCell - totalWidthRightOfCell) > 1;
            j++
        ) {
            cellsToAdjust.push(currentRowCells[j]);
            totalWidthRightOfCell -=
                parseFloat(currentRowCells[j].style.width) || currentRowCells[j].clientWidth;
            expectedWidthRightOfCell -= expectedCellWidth;
        }

        cellsToAdjust = cellsToAdjust.filter((adjCell) => {
            const cellWidth = parseFloat(adjCell.style.width) || adjCell.clientWidth;
            return widthDifference > 0
                ? cellWidth < expectedCellWidth
                : cellWidth > expectedCellWidth;
        });

        const totalWidthForAdjustment = cellsToAdjust.reduce((width, adjCell) => {
            const cellWidth = parseFloat(adjCell.style.width) || adjCell.clientWidth;
            return width + Math.abs(expectedCellWidth - cellWidth);
        }, 0);

        cell.style.width = `${expectedCellWidth}px`;
        cellsToAdjust.forEach((adjCell) => {
            const adjCellWidth = parseFloat(adjCell.style.width) || adjCell.clientWidth;
            const adjustmentWidth =
                (Math.abs(expectedCellWidth - adjCellWidth) / totalWidthForAdjustment) *
                Math.abs(widthDifference);
            adjCell.style.width = `${
                adjCellWidth + (widthDifference > 0 ? adjustmentWidth : -adjustmentWidth)
            }px`;
        });
        this.normalizeColumnWidth(table);
    }

    /**
     * @param {HTMLTableElement} table
     */
    resetTableSize(table) {
        table.removeAttribute("style");
        const cells = [...table.querySelectorAll("tr, td, th")];
        cells.forEach((cell) => {
            const cStyle = cell.style;
            if (cell.tagName === "TR") {
                cStyle.height = "";
            } else {
                cStyle.width = "";
            }
        });
    }
    /**
     * @param {HTMLTableCellElement} cell
     */
    clearColumnContent(cell) {
        const table = closestElement(cell, "table");
        const selectedTds = table.querySelectorAll(".o_selected_td");
        const index = getColumnIndex(cell);
        const tds = selectedTds.length
            ? selectedTds
            : [...table.rows].map((row) => row.cells[index]);
        for (const td of tds) {
            const baseContainer = this.dependencies.baseContainer.createBaseContainer();
            fillEmpty(baseContainer);
            td.replaceChildren(baseContainer);
        }
    }
    /**
     * @param {HTMLTableRowElement} row
     */
    clearRowContent(row) {
        const table = closestElement(row, "table");
        const selectedTds = table.querySelectorAll(".o_selected_td");
        const tds = selectedTds.length ? selectedTds : row.cells;
        for (const td of tds) {
            const baseContainer = this.dependencies.baseContainer.createBaseContainer();
            fillEmpty(baseContainer);
            td.replaceChildren(baseContainer);
        }
    }
    deleteTable(table) {
        table =
            table || findInSelection(this.dependencies.selection.getEditableSelection(), "table");
        if (!table) {
            return;
        }
        const baseContainer = this.dependencies.baseContainer.createBaseContainer();
        baseContainer.appendChild(this.document.createElement("br"));
        table.before(baseContainer);
        table.remove();
        this.dependencies.selection.setCursorStart(baseContainer);
    }

    // @todo @phoenix: handle deleteBackward on table cells
    // deleteBackwardBefore({ targetNode, targetOffset }) {
    //     // If the cursor is at the beginning of a row, prevent deletion.
    //     if (targetNode.nodeType === Node.ELEMENT_NODE && isRow(targetNode) && !targetOffset) {
    //         return true;
    //     }
    // }

    /**
     * Removes fully selected rows or columns, clears the content of selected
     * cells otherwise.
     *
     * @param {NodeListOf<HTMLTableCellElement>} selectedTds - Non-empty
     * NodeList of selected table cells.
     */
    deleteTableCells(selectedTds) {
        const rows = [...closestElement(selectedTds[0], "tr").parentElement.children].filter(
            (child) => child.nodeName === "TR"
        );
        const firstRowCells = [...rows[0].children].filter(
            (child) => child.nodeName === "TD" || child.nodeName === "TH"
        );
        const firstCellRowIndex = getRowIndex(selectedTds[0]);
        const firstCellColumnIndex = getColumnIndex(selectedTds[0]);
        const lastCellRowIndex = getRowIndex(selectedTds[selectedTds.length - 1]);
        const lastCellColumnIndex = getColumnIndex(selectedTds[selectedTds.length - 1]);

        const areFullColumnsSelected =
            firstCellRowIndex === 0 && lastCellRowIndex === rows.length - 1;
        const areFullRowsSelected =
            firstCellColumnIndex === 0 && lastCellColumnIndex === firstRowCells.length - 1;

        if (areFullColumnsSelected) {
            this.removeColumn(firstRowCells[firstCellColumnIndex]);
            return;
        }

        if (areFullRowsSelected) {
            this.removeRow(rows[firstCellRowIndex]);
            return;
        }

        for (const td of selectedTds) {
            const baseContainer = this.dependencies.baseContainer.createBaseContainer();
            baseContainer.appendChild(this.document.createElement("br"));
            td.replaceChildren(baseContainer);
        }
        this.dependencies.selection.setCursorStart(selectedTds[0].firstChild);
    }

    /**
     * @param {Object} range - Range-like object.
     * @param {Array} fullySelectedTables - Non-empty array of table elements.
     */
    deleteRangeWithFullySelectedTables(range, fullySelectedTables) {
        let { startContainer, startOffset, endContainer, endOffset } = range;

        // Expand range to fully include tables.
        const firstTable = fullySelectedTables[0];
        if (firstTable.contains(startContainer)) {
            [startContainer, startOffset] = leftPos(firstTable);
        }
        const lastTable = fullySelectedTables.at(-1);
        if (lastTable.contains(endContainer)) {
            [endContainer, endOffset] = rightPos(lastTable);
        }
        range = { startContainer, startOffset, endContainer, endOffset };

        range = this.dependencies.delete.deleteRange(range);

        // Normalize deep.
        // @todo @phoenix: Use something from the selection plugin (normalize deep?)
        const [anchorNode, anchorOffset] = getDeepestPosition(
            range.startContainer,
            range.startOffset
        );

        this.dependencies.selection.setSelection({ anchorNode, anchorOffset });
    }

    handleDeleteRange(range) {
        // @todo @phoenix: this does not depend on the range. This should be
        // optimized by keeping in memory the state of selected cells/tables.
        const fullySelectedTables = [...this.editable.querySelectorAll(".o_selected_table")].filter(
            (table) =>
                [...table.querySelectorAll("td, th")].every(
                    (td) =>
                        closestElement(td, "table") !== table ||
                        td.classList.contains("o_selected_td")
                )
        );
        if (fullySelectedTables.length) {
            this.deleteRangeWithFullySelectedTables(range, fullySelectedTables);
            return true;
        }

        const selectedTds = this.editable.querySelectorAll(".o_selected_td");
        if (selectedTds.length) {
            this.deleteTableCells(selectedTds);
            // this._toggleTableUi();
            return true;
        }

        return false;
    }

    getTableSelectionRangeRect() {
        const selection = this.dependencies.selection.getEditableSelection();
        if (closestElement(selection.commonAncestorContainer, "table.o_selected_table")) {
            let [startTd, endTd] = [
                closestElement(selection.anchorNode, isTableCell),
                closestElement(selection.focusNode, isTableCell),
            ];
            if (selection.direction === DIRECTIONS.LEFT) {
                [startTd, endTd] = [endTd, startTd];
            }
            const startTdRect = startTd.getBoundingClientRect();
            const endTdRect = endTd.getBoundingClientRect();
            const { left, top } = startTdRect;
            const { bottom, right } = endTdRect;
            const rect = new DOMRect(left, top, right - left, bottom - top);
            return rect;
        }
    }

    /**
     * Moves the cursor by shiftIndex table cells.
     *
     * @param {Number} shiftIndex - The index to shift the cursor by.
     * @returns {boolean} - True if the cursor was successfully moved, false otherwise.
     */
    shiftCursorToTableCell(shiftIndex) {
        const sel = this.dependencies.selection.getEditableSelection();
        const currentTd = closestElement(sel.anchorNode, isTableCell);
        const closestTable = closestElement(currentTd, "table");
        if (!currentTd || !closestTable) {
            return false;
        }
        const tds = [...closestTable.querySelectorAll("td, th")];
        const cursorDestination = tds[tds.findIndex((td) => currentTd === td) + shiftIndex];
        if (!cursorDestination) {
            return false;
        }
        this.dependencies.selection.setCursorEnd(lastLeaf(cursorDestination));
        return true;
    }

    hanldeFirefoxSelection(ev = null) {
        const selection = this.document.getSelection();
        if (isBrowserFirefox()) {
            if (!this.dependencies.selection.isSelectionInEditable(selection)) {
                return false;
            }
            if (selection.rangeCount > 1 || selection.anchorNode?.tagName === "TR") {
                // In Firefox, selecting multiple cells within a table using the mouse can create multiple ranges.
                // This behavior can cause the original selection (where the selection started) to be lost.
                // To solve the issue we merge the ranges of the selection together the first time we find
                // selection.rangeCount > 1. Morover, when hitting a double click on a cell, it spans a row
                // inside selection which needs to be simplified here.
                let [anchorNode, anchorOffset] = getDeepestPosition(
                    selection.getRangeAt(0).startContainer,
                    selection.getRangeAt(0).startOffset
                );
                let [focusNode, focusOffset] = getDeepestPosition(
                    selection.getRangeAt(selection.rangeCount - 1).startContainer,
                    selection.getRangeAt(selection.rangeCount - 1).startOffset
                );
                if (this.selectionDirection === "backward") {
                    [anchorNode, focusNode] = [focusNode, anchorNode];
                    [anchorOffset, focusOffset] = [focusOffset, anchorOffset];
                }
                this.dependencies.selection.setSelection({
                    anchorNode,
                    anchorOffset,
                    focusNode,
                    focusOffset,
                });
                return true;
            } else if (
                ev &&
                closestElement(ev.target, "table") ===
                    closestElement(selection.anchorNode, "table") &&
                closestElement(ev.target, isTableCell) !==
                    closestElement(selection.focusNode, isTableCell)
            ) {
                // After the manual update firefox will not be able the table selection automatically
                // so we need to update the selection manually too.
                // When we hover on a new table cell we mark it as the new focusNode.
                this.dependencies.selection.setSelection({
                    anchorNode: selection.anchorNode,
                    anchorOffset: selection.anchorOffset,
                    focusNode: ev.target,
                    focusOffset: 0,
                });
                this.selectionDirection = selection.direction;
                return true;
            }
        }
        return false;
    }

    /**
     * Sets selection in table to make cell selection
     * rectangularly when pressing shift + arrow key.
     *
     * @private
     * @param {KeyboardEvent} ev
     */
    updateTableKeyboardSelection(ev) {
        const selection = this.dependencies.selection.getSelectionData().deepEditableSelection;
        const startTable = closestElement(selection.anchorNode, "table");
        const endTable = closestElement(selection.focusNode, "table");
        if (!(startTable || endTable)) {
            return;
        }
        const [startTd, endTd] = [
            closestElement(selection.anchorNode, isTableCell),
            closestElement(selection.focusNode, isTableCell),
        ];
        if (startTable !== endTable) {
            // Deselect the table if it was fully selected.
            if (endTable) {
                const deselectingBackward =
                    ["ArrowLeft", "ArrowUp"].includes(ev.key) &&
                    selection.direction === DIRECTIONS.RIGHT;
                const deselectingForward =
                    ["ArrowRight", "ArrowDown"].includes(ev.key) &&
                    selection.direction === DIRECTIONS.LEFT;
                let targetNode;
                if (deselectingBackward) {
                    targetNode = endTable.previousElementSibling;
                } else if (deselectingForward) {
                    targetNode = endTable.nextElementSibling;
                }
                if (targetNode) {
                    ev.preventDefault();
                    this.dependencies.selection.setSelection({
                        anchorNode: selection.anchorNode,
                        anchorOffset: selection.anchorOffset,
                        focusNode: targetNode,
                        focusOffset: deselectingBackward ? nodeSize(targetNode) : 0,
                    });
                }
            }
            return;
        }
        // Handle selection for the single cell.
        if (startTd === endTd && !startTd.classList.contains("o_selected_td")) {
            const { focusNode } = selection;
            // Do not prevent default when there is a text in cell.
            if (
                !(ev.ctrlKey && ["ArrowUp", "ArrowDown"].includes(ev.key)) &&
                (focusNode.nodeType === Node.TEXT_NODE ||
                    focusNode.matches("br, p, div.o-paragraph"))
            ) {
                const isAtTextBoundary = (key) => {
                    const actualSelection = this.document.getSelection();
                    const preserveSelection = this.dependencies.selection.preserveSelection();
                    actualSelection.modify(
                        "extend",
                        ["ArrowDown", "ArrowRight"].includes(ev.key) ? "forward" : "backward",
                        ["ArrowUp", "ArrowDown"].includes(key) ? "line" : "character"
                    );
                    const reachedTd = closestElement(actualSelection.focusNode, "td");
                    preserveSelection.restore();
                    return startTd !== reachedTd;
                };
                if (isAtTextBoundary(ev.key)) {
                    ev.preventDefault();
                    this.selectTableCells(this.dependencies.selection.getEditableSelection());
                }
            } else {
                ev.preventDefault();
                this.selectTableCells(this.dependencies.selection.getEditableSelection());
                // For an empty cell with a div inside, we need to use setSelection to trigger the selectionchange event.
                this.dependencies.selection.setSelection(
                    this.dependencies.selection.getEditableSelection()
                );
            }
            return;
        }
        // Select cells symmetrically.
        const endCellPosition = { x: getRowIndex(endTd), y: getColumnIndex(endTd) };
        const tds = [...startTable.rows].map((row) => [...row.cells]);
        let targetTd, targetNode;
        switch (ev.key) {
            case "ArrowUp": {
                if (endCellPosition.x > 0) {
                    targetTd = tds[endCellPosition.x - 1][endCellPosition.y];
                } else {
                    targetNode = previousLeaf(startTable, this.editable);
                }
                break;
            }
            case "ArrowDown": {
                if (endCellPosition.x < tds.length - 1) {
                    targetTd = tds[endCellPosition.x + 1][endCellPosition.y];
                } else {
                    targetNode = nextLeaf(startTable, this.editable);
                }
                break;
            }
            case "ArrowRight": {
                if (endCellPosition.y < tds[0].length - 1) {
                    targetTd = tds[endCellPosition.x][endCellPosition.y + 1];
                }
                break;
            }
            case "ArrowLeft": {
                if (endCellPosition.y > 0) {
                    targetTd = tds[endCellPosition.x][endCellPosition.y - 1];
                }
                break;
            }
        }
        if (targetTd || targetNode) {
            this.dependencies.selection.setSelection({
                anchorNode: selection.anchorNode,
                anchorOffset: selection.anchorOffset,
                focusNode: targetTd || targetNode,
                focusOffset: 0,
            });
        }
        ev.preventDefault();
    }

    updateSelectionTable(selectionData) {
        if (
            this.hanldeFirefoxSelection() ||
            this._isFirefoxDoubleMousedown ||
            this._isTripleClickInTable
        ) {
            // It will be retriggered with selectionchange
            delete this._isFirefoxDoubleMousedown;
            delete this._isTripleClickInTable;
            return;
        }
        if (!selectionData.documentSelectionIsInEditable) {
            this.deselectTable();
            return;
        }
        const selection = selectionData.editableSelection;
        const startTd = closestElement(selection.startContainer, isTableCell);
        const endTd = closestElement(selection.endContainer, isTableCell);
        const selectSingleCell =
            startTd &&
            startTd === endTd &&
            startTd.classList.contains("o_selected_td") &&
            this.isShiftArrowKeyboardSelection;
        if (!(startTd && startTd === endTd) || this._isKeyDown) {
            delete this._isKeyDown;
            // Prevent deselecting single cell unless selection changes
            // through keyboard.
            this.deselectTable();
        }
        delete this.isShiftArrowKeyboardSelection;
        const startTable = ancestors(selection.startContainer, this.editable)
            .filter((node) => node.nodeName === "TABLE")
            .pop();
        const endTable = ancestors(selection.endContainer, this.editable)
            .filter((node) => node.nodeName === "TABLE")
            .pop();

        const targetedNodes = this.dependencies.selection.getTargetedNodes();
        if ((startTd !== endTd || selectSingleCell) && startTable === endTable) {
            if (!isProtected(startTable) && !isProtecting(startTable)) {
                // The selection goes through at least two different cells ->
                // select cells.
                // Select single cell if selection goes from two cells to
                // one using shift + arrow key.
                this.selectTableCells(selection);
            }
        } else if (!targetedNodes.every((node) => closestElement(node.parentElement, "table"))) {
            const startEdgeSelectionTable = closestElement(selection.startContainer, "table");
            const endEdgeSelectionTable = closestElement(selection.endContainer, "table");
            const startsInTable = !!startEdgeSelectionTable;
            const edgeSelectionTable = startEdgeSelectionTable || endEdgeSelectionTable;
            const edgeSelectionTableTds = edgeSelectionTable && getTableCells(edgeSelectionTable);
            const targetedTds = new Set(
                targetedNodes.map((node) => closestElement(node, isTableCell))
            );
            const isTableFullySelected = edgeSelectionTableTds?.every((td) => targetedTds.has(td));
            if (edgeSelectionTable && !isTableFullySelected) {
                // Make sure all the cells are targeted in actual selection
                // when selecting full table. If not, they will be selected
                // forcefully and updateSelectionTable will be called again.
                const targetTd =
                    edgeSelectionTableTds[startsInTable ? 0 : edgeSelectionTableTds.length - 1];
                const targetOffset = startsInTable ? 0 : nodeSize(targetTd);
                if (selection.direction === DIRECTIONS.RIGHT) {
                    this.dependencies.selection.setSelection({
                        anchorNode: startsInTable ? targetTd : selection.anchorNode,
                        anchorOffset: startsInTable ? targetOffset : selection.anchorOffset,
                        focusNode: startsInTable ? selection.focusNode : targetTd,
                        focusOffset: startsInTable ? selection.focusOffset : targetOffset,
                    });
                } else {
                    this.dependencies.selection.setSelection({
                        anchorNode: startsInTable ? selection.anchorNode : targetTd,
                        anchorOffset: startsInTable ? selection.anchorOffset : targetOffset,
                        focusNode: startsInTable ? targetTd : selection.focusNode,
                        focusOffset: startsInTable ? targetOffset : selection.focusOffset,
                    });
                }
            }
            const targetedTables = new Set(
                targetedNodes
                    .map((node) => closestElement(node, "table"))
                    .filter((node) => node && !isProtected(node) && !isProtecting(node))
            );
            for (const table of targetedTables) {
                // Don't apply several nested levels of selection.
                if (!ancestors(table, this.editable).some((node) => targetedTables.has(node))) {
                    table.classList.toggle("o_selected_table", true);
                    for (const td of getTableCells(table)) {
                        td.classList.toggle("o_selected_td", true);
                        this.dispatchTo("deselect_custom_selected_nodes_handlers", td);
                    }
                }
            }
        }
    }

    onMousedown(ev) {
        this._currentMouseState = ev.type;
        this._lastMousedownPosition = [ev.x, ev.y];
        const isPointerInsideCell = this.isPointerInsideCell(ev);
        const td = closestElement(ev.target, isTableCell);
        if (isPointerInsideCell) {
            if (
                !isProtected(td) &&
                !isProtecting(td) &&
                ((isEmptyBlock(td) && ev.detail === 2) || ev.detail === 3)
            ) {
                this.hanldeFirefoxSelection();
                this.selectTableCells(this.dependencies.selection.getEditableSelection());
                if (isBrowserFirefox()) {
                    // In firefox, selection changes when hitting mouseclick
                    // second time in an empty cell. It calls updateSelectionTable
                    // which deselects the single cell. Hence, we need a label
                    // to keep it selected.
                    this._isFirefoxDoubleMousedown = true;
                }
                if (ev.detail === 2) {
                    // Specifically for double click on empty cell, to trigger
                    // selectionchange event and update the toolbar button states.
                    this.dependencies.selection.setSelection(
                        this.dependencies.selection.getEditableSelection()
                    );
                }
                if (ev.detail === 3) {
                    // Doing a tripleclick on a text will change the selection.
                    // In such case updateSelectionTable should not do anything.
                    this._isTripleClickInTable = true;
                }
            } else {
                this.editable.addEventListener("mousemove", this.onMousemove);
                const currentSelection = this.dependencies.selection.getEditableSelection();
                // disable dragging on table
                if (closestElement(ev.target, "td.o_selected_td")) {
                    this.dependencies.selection.setCursorStart(currentSelection.anchorNode);
                }
                this.deselectTable();
            }
        }
    }

    onMouseup(ev) {
        delete this._mouseMovePositionWhenAllContentsSelected;
        this._currentMouseState = ev.type;
        this.editable.removeEventListener("mousemove", this.onMousemove);
    }

    /**
     * Checks if mouse is effectively inside the cell and not overlapping
     * the cell borders to prevent cell selection while resizing table.
     *
     * @param {MouseEvent} ev
     * @returns {Boolean}
     */
    isPointerInsideCell(ev) {
        const td = closestElement(ev.target, isTableCell);
        if (td) {
            const targetRect = td.getBoundingClientRect();
            if (
                ev.clientX > targetRect.x + BORDER_SENSITIVITY &&
                ev.clientX < targetRect.x + td.clientWidth - BORDER_SENSITIVITY &&
                ev.clientY > targetRect.y + BORDER_SENSITIVITY &&
                ev.clientY < targetRect.y + td.clientHeight - BORDER_SENSITIVITY
            ) {
                return true;
            }
        }
        return false;
    }

    onMousemove(ev) {
        if (this._currentMouseState !== "mousedown") {
            return;
        }
        if (this.hanldeFirefoxSelection(ev)) {
            return;
        }
        const selection = this.dependencies.selection.getEditableSelection();
        const startTd = closestElement(selection.startContainer, isTableCell);
        const endTd = closestElement(selection.endContainer, isTableCell);
        if (startTd && startTd === endTd && !isProtected(startTd) && !isProtecting(startTd)) {
            const cellContents = descendants(startTd);
            const areCellContentsFullySelected =
                this.dependencies.selection.areNodeContentsFullySelected(startTd);
            if (areCellContentsFullySelected) {
                const SENSITIVITY = 5;
                if (!this._mouseMovePositionWhenAllContentsSelected) {
                    this._mouseMovePositionWhenAllContentsSelected = [ev.clientX, ev.clientY];
                }
                const isMovingAwayFromSelection =
                    Math.abs(ev.clientX - this._mouseMovePositionWhenAllContentsSelected[0]) >=
                    SENSITIVITY;
                if (isMovingAwayFromSelection) {
                    // A cell is fully selected and the mouse is moving away
                    // from the selection, within said cell -> select the cell.
                    this.selectTableCells(selection);
                }
            } else if (
                cellContents.filter(isBlock).every(isEmptyBlock) &&
                Math.abs(
                    ev.clientX -
                        (this._lastMousedownPosition ? this._lastMousedownPosition[0] : ev.clientX)
                ) >= 20
            ) {
                // Handle selecting an empty cell.
                this.selectTableCells(selection);
            }
        }
    }

    navigateCell(ev) {
        const selection = this.dependencies.selection.getSelectionData().deepEditableSelection;
        // Using focusNode because we might be leaving a multi-cell selection.
        const focusNode = selection.focusNode;
        const currentCell = closestElement(focusNode, isTableCell);
        if (!currentCell) {
            return;
        }
        const currentTable = closestElement(currentCell, "table");
        const areCellsSelected = currentCell.classList.contains("o_selected_td");
        const isArrowUp = ev.key === "ArrowUp";
        // Should navigate within multi-line text node itself ?
        if (!areCellsSelected) {
            if (ev.ctrlKey) {
                ev.preventDefault();
                this.dependencies.selection.setSelection({
                    anchorNode: currentCell,
                    anchorOffset: isArrowUp ? 0 : currentCell.childNodes.length,
                });
                return;
            }
            const actualSelection = this.document.getSelection();
            actualSelection.modify("move", isArrowUp ? "backward" : "forward", "line");
            const reachedCell = closestElement(actualSelection.focusNode, "td");
            ev.preventDefault();
            if (currentCell === reachedCell) {
                return;
            }
        }
        const cellPosition = {
            row: getRowIndex(currentCell),
            col: getColumnIndex(currentCell),
        };
        const tableRows = [...currentTable.rows].map((row) => [...row.cells]);
        const shouldNavigateCell = (currentNode) => {
            const siblingDirection = isArrowUp ? "previousElementSibling" : "nextElementSibling";
            const direction = isArrowUp ? DIRECTIONS.LEFT : DIRECTIONS.RIGHT;
            const domPath = createDOMPathGenerator(direction, {
                stopTraverseFunction: (node) => node === currentCell,
                stopFunction: (node) => node === currentCell,
            });
            const domPathNode = domPath(currentNode);
            let node = domPathNode.next().value;
            while (node) {
                if ((isBlock(node) && node[siblingDirection]) || node.nodeName === "BR") {
                    return false;
                }
                node = domPathNode.next().value;
            }
            return true;
        };
        const rowOffset = isArrowUp ? -1 : 1;
        let targetNode = tableRows[cellPosition.row + rowOffset]?.[cellPosition.col];
        const siblingElement = isArrowUp
            ? currentTable.previousElementSibling
            : currentTable.nextElementSibling;
        if (!targetNode && siblingElement) {
            // If no target cell is available, navigate to sibling element
            targetNode = siblingElement;
        }
        if (shouldNavigateCell(focusNode)) {
            ev.preventDefault();
            if (targetNode) {
                targetNode = isArrowUp ? lastLeaf(targetNode) : firstLeaf(targetNode);
                const targetOffset = isArrowUp ? nodeSize(targetNode) : 0;
                this.dependencies.selection.setSelection({
                    anchorNode: targetNode,
                    anchorOffset: targetOffset,
                });
            }
        }
    }

    selectTableCells(selection) {
        const table = closestElement(selection.commonAncestorContainer, "table");
        if (!table) {
            return;
        }
        table.classList.toggle("o_selected_table", true);
        const columns = getTableCells(table);
        const startCol =
            [selection.startContainer, ...ancestors(selection.startContainer, this.editable)].find(
                (node) => isTableCell(node) && closestElement(node, "table") === table
            ) || columns[0];
        const endCol =
            [selection.endContainer, ...ancestors(selection.endContainer, this.editable)].find(
                (node) => isTableCell(node) && closestElement(node, "table") === table
            ) || columns[columns.length - 1];
        const [startRow, endRow] = [closestElement(startCol, "tr"), closestElement(endCol, "tr")];
        const [startColIndex, endColIndex] = [getColumnIndex(startCol), getColumnIndex(endCol)];
        const [startRowIndex, endRowIndex] = [getRowIndex(startRow), getRowIndex(endRow)];
        const [minRowIndex, maxRowIndex] = [
            Math.min(startRowIndex, endRowIndex),
            Math.max(startRowIndex, endRowIndex),
        ];
        const [minColIndex, maxColIndex] = [
            Math.min(startColIndex, endColIndex),
            Math.max(startColIndex, endColIndex),
        ];
        // Create an array of arrays of tds (each of which is a row).
        const grid = [...table.querySelectorAll("tr")]
            .filter((tr) => closestElement(tr, "table") === table)
            .map((tr) => [...tr.children].filter(isTableCell));
        for (const tds of grid.filter((_, index) => index >= minRowIndex && index <= maxRowIndex)) {
            for (const td of tds.filter(
                (_, index) => index >= minColIndex && index <= maxColIndex
            )) {
                td.classList.toggle("o_selected_td", true);
                this.dispatchTo("deselect_custom_selected_nodes_handlers", td);
            }
        }
    }

    /**
     * Remove any custom table selection from the editor.
     *
     * @returns {boolean} true if a table was deselected
     */
    deselectTable(root = this.editable) {
        let didDeselectTable = false;
        for (const table of root.querySelectorAll(".o_selected_table")) {
            removeClass(table, "o_selected_table");
            for (const td of table.querySelectorAll(".o_selected_td")) {
                removeClass(td, "o_selected_td");
            }
            didDeselectTable = true;
        }
        return didDeselectTable;
    }

    applyTableColor(color, mode, previewMode) {
        const selectedTds = [...this.editable.querySelectorAll(".o_selected_td")].filter(
            (node) => node.isContentEditable
        );
        if (selectedTds.length && (mode === "backgroundColor" || (mode === "color" && !color))) {
            // Disable the `box-shadow` while previewing the background color.
            selectedTds.forEach((td) =>
                td.classList.toggle("o_selected_td_bg_color_preview", previewMode)
            );
            for (const td of selectedTds) {
                this.dependencies.color.colorElement(td, color, mode);
                if (color) {
                    td.style["color"] = getComputedStyle(td).color;
                } else {
                    td.style["color"] = "";
                }
            }
        }
    }

    computeBackgroundColorForTable() {
        const selectedTds = Array.from(this.editable.querySelectorAll(".o_selected_td"));
        if (selectedTds.length === 0) {
            return null;
        }

        const backgroundColor = this.dependencies.color.getElementColors(
            selectedTds[0]
        ).backgroundColor;
        const allSameStyle = selectedTds
            .slice(1)
            .every(
                (td) =>
                    this.dependencies.color.getElementColors(td).backgroundColor === backgroundColor
            );

        if (!allSameStyle) {
            return "#00000000";
        }

        return backgroundColor;
    }

    adjustTargetedNodes(targetedNodes) {
        const modifiedTargetedNodes = [];
        const visitedTables = new Set();
        for (const node of targetedNodes) {
            const selectedTable = closestElement(node, ".o_selected_table");
            if (selectedTable) {
                if (visitedTables.has(selectedTable)) {
                    continue;
                }
                visitedTables.add(selectedTable);
                for (const selectedTd of selectedTable.querySelectorAll(".o_selected_td")) {
                    modifiedTargetedNodes.push(selectedTd, ...descendants(selectedTd));
                }
            } else {
                modifiedTargetedNodes.push(node);
            }
        }
        return modifiedTargetedNodes;
    }

    resetTableSelection() {
        const selection = this.dependencies.selection.getEditableSelection({ deep: true });
        const anchorTD = closestElement(selection.anchorNode, ".o_selected_td");
        if (!anchorTD) {
            return;
        }
        this.deselectTable();
        this.dependencies.selection.setSelection({
            anchorNode: anchorTD.firstChild,
            anchorOffset: 0,
            focusNode: anchorTD.lastChild,
            focusOffset: nodeSize(anchorTD.lastChild),
        });
    }

    /**
     * Normalize the structure of all tables contained in `container`.
     *
     * Ensures every table has a `<tbody>`, wraps the rows that are direct
     * children of the table in one, and merges or converts `<thead>`
     * elements when necessary. Table operations rely on the presence of a
     * `<tbody>`, so every table must contain one.
     *
     * @param {HTMLElement | DocumentFragment} container
     * @returns {HTMLElement | DocumentFragment}
     */
    normalizeTableStructure(container) {
        container.querySelectorAll("table").forEach((table) => {
            const looseRows = table.querySelectorAll(":scope > tr");
            if (looseRows.length) {
                const looseRowsTbody = table.ownerDocument.createElement("tbody");
                looseRows[0].before(looseRowsTbody);
                looseRowsTbody.append(...looseRows);
            }
            let tbody = table.tBodies[0];
            const thead = table.tHead;

            if (thead) {
                const thChildren = thead.querySelectorAll("th");
                thChildren.forEach((th) => th.classList.add("o_table_header"));

                if (tbody) {
                    // If a <tbody> already exists, move all rows from
                    // <thead> into the start of <tbody>.
                    tbody.prepend(...thead.rows);
                    thead.remove();
                } else {
                    // Otherwise, replace the <thead> with <tbody>
                    tbody = this.dependencies.dom.setTagName(thead, "TBODY");
                }
            }

            if (!tbody) {
                tbody = table.ownerDocument.createElement("tbody");
                tbody.innerHTML = `<tr><td><div class="o-paragraph"><br></div></td></tr>`;
                table.append(tbody);
            }
        });
        return container;
    }

    /**
     * @param {DocumentFragment} clonedContents
     * @param {import("@html_editor/core/selection_plugin").EditorSelection} selection
     */
    processContentForClipboard(clonedContents, selection) {
        if (clonedContents.firstChild.nodeName === "TR" || isTableCell(clonedContents.firstChild)) {
            // We enter this case only if selection is within single table.
            const table = closestElement(selection.commonAncestorContainer, "table");
            const tableClone = table.cloneNode(true);
            // A table is considered fully selected if it is nested inside a
            // cell that is itself selected, or if all its own cells are
            // selected.
            const isTableFullySelected =
                (table.parentElement && !!closestElement(table.parentElement, ".o_selected_td")) ||
                getTableCells(table).every((td) => td.classList.contains("o_selected_td"));
            if (!isTableFullySelected) {
                for (const td of tableClone.querySelectorAll(":is(td, th):not(.o_selected_td)")) {
                    if (closestElement(td, "table") === tableClone) {
                        // ignore nested
                        td.remove();
                    }
                }
                const trsWithoutTd = Array.from(tableClone.querySelectorAll("tr")).filter(
                    (row) => !row.querySelector("td, th")
                );
                for (const tr of trsWithoutTd) {
                    if (closestElement(tr, "table") === tableClone) {
                        // ignore nested
                        tr.remove();
                    }
                }
            }
            // If it is fully selected, clone the whole table rather than
            // just its rows.
            clonedContents = tableClone;
        }
        const startTable = closestElement(selection.startContainer, "table");
        if (clonedContents.firstChild.nodeName === "TABLE" && startTable) {
            // Make sure the full leading table is copied.
            clonedContents.firstChild.after(startTable.cloneNode(true));
            clonedContents.firstChild.remove();
        }
        const endTable = closestElement(selection.endContainer, "table");
        if (clonedContents.lastChild.nodeName === "TABLE" && endTable) {
            // Make sure the full trailing table is copied.
            clonedContents.lastChild.before(endTable.cloneNode(true));
            clonedContents.lastChild.remove();
        }
        this.deselectTable(clonedContents);
        return clonedContents;
    }

    populateTableSpans(root) {
        for (const table of selectElements(root, "table")) {
            const matrix = [];
            let width = 0;

            // Build the logical matrix.
            for (let r = 0; r < table.rows.length; r++) {
                const row = table.rows[r];
                matrix[r] ||= [];

                let c = 0;
                for (const cell of row.cells) {
                    while (matrix[r][c] !== undefined) {
                        c++;
                    }

                    const rowspan = cell.rowSpan;
                    const colspan = cell.colSpan;
                    for (let dr = 0; dr < rowspan; dr++) {
                        matrix[r + dr] ||= [];

                        for (let dc = 0; dc < colspan; dc++) {
                            matrix[r + dr][c + dc] = dr === 0 && dc === 0 ? cell : null;
                        }
                    }

                    cell.removeAttribute("rowspan");
                    cell.removeAttribute("colspan");

                    c += colspan;
                    width = Math.max(width, c);
                }
            }

            // Populate each row in place.
            for (let r = 0; r < table.rows.length; r++) {
                const row = table.rows[r];
                matrix[r] ||= [];
                let domIndex = 0;

                for (let c = 0; c < width; c++) {
                    const entry = matrix[r][c];
                    if (!entry) {
                        const cell = this.document.createElement("td");
                        const baseContainer = this.dependencies.baseContainer.createBaseContainer();
                        baseContainer.append(this.document.createElement("br"));
                        cell.append(baseContainer);
                        row.insertBefore(cell, row.children[domIndex] ?? null);
                    }
                    domIndex++;
                }
            }
        }
        return root;
    }
}
