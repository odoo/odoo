import { describe, expect, test } from "@odoo/hoot";
import { setupEditor, testEditor } from "../_helpers/editor";
import { unformat } from "../_helpers/format";
import {
    bold,
    getElementTouchPosition,
    insertText,
    resetSize,
    setColor,
    simulateArrowKeyPress,
} from "../_helpers/user_actions";
import { getContent, setSelection } from "../_helpers/selection";
import {
    click,
    keyDown,
    keyUp,
    manuallyDispatchProgrammaticEvent,
    press,
    queryAll,
    queryOne,
    waitFor,
} from "@odoo/hoot-dom";
import { advanceTime, animationFrame, tick } from "@odoo/hoot-mock";
import { nodeSize } from "@html_editor/utils/position";
import { isMacOS } from "@web/core/browser/feature_detection";

function expectContentToBe(el, html) {
    expect(getContent(el)).toBe(unformat(html));
}

describe("custom selection", () => {
    test.tags("desktop");
    test("should indicate selected cells with blue background", async () => {
        const { el } = await setupEditor(
            unformat(`
            <table>
                <tbody>
                    <tr>
                        <td>ab</td>
                        <td>c[d</td>
                        <td>e]f</td>
                    </tr>
                </tbody>
            </table>`)
        );
        expect(getContent(el)).toBe(
            unformat(`
                <p data-selection-placeholder=""><br></p>
                <div class="o_table_wrapper"><table class="o_selected_table">
                <tbody>
                    <tr>
                        <td>ab</td>
                        <td class="o_selected_td">c[d</td>
                        <td class="o_selected_td">e]f</td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`)
        );
        const overlayColorTDs = queryAll("table td").map(
            (td) => getComputedStyle(td)["box-shadow"]
        );
        // Unselected cells should have the default background color, without any overlay
        expect(overlayColorTDs[0]).toBe("none");
        // Selected cells should have a box-shadow color
        expect(overlayColorTDs[1]).not.toBe("none");
        expect(overlayColorTDs[2]).not.toBe("none");
    });

    test.tags("desktop");
    test("should not deselect cells while resizing table", async () => {
        const content = unformat(`
            <table class="table table-bordered o_table">
                <tbody>
                    <tr>
                        <td>
                            <p>[<br></p>
                        </td>
                        <td><p><br>]</p></td>
                    </tr>
                    <tr>
                        <td><p><br></p></td>
                        <td><p><br></p></td>
                    </tr>
                </tbody>
            </table>
        `);

        const { el } = await setupEditor(content);
        await tick();

        const firstTd = el.querySelector("td");
        expect(firstTd).toHaveClass("o_selected_td");
        const initialCellWidth = firstTd.clientWidth;

        const cellRect = firstTd.getBoundingClientRect();
        const clientX = cellRect.right;
        const clientY = cellRect.top + cellRect.height / 2;

        // Simulate pointermove at the right border of first cell.
        await manuallyDispatchProgrammaticEvent(firstTd, "pointermove", {
            detail: 1,
            clientX,
            clientY,
        });

        // Simulate pointerdown at the right border of first cell.
        await manuallyDispatchProgrammaticEvent(firstTd, "pointerdown", {
            detail: 1,
            clientX,
            clientY,
        });

        // Simulate pointermove to resize cell.
        manuallyDispatchProgrammaticEvent(firstTd, "pointermove", {
            detail: 1,
            clientX: clientX + 100,
            clientY,
        });
        manuallyDispatchProgrammaticEvent(firstTd, "pointerup", {
            detail: 1,
            clientX: clientX + 100,
            clientY,
        });
        await animationFrame();

        expect(firstTd.clientWidth).not.toBe(initialCellWidth); // Resize worked
        expect(firstTd).toHaveClass("o_selected_td");
    });

    test.tags("mobile");
    test("should extend table cell selection while dragging on touch devices (Forward selection)", async () => {
        const content = unformat(`
            <table class="table table-bordered o_table">
                <tbody>
                    <tr>
                        <td class="a"><p>[]<br></p></td>
                        <td class="b"><p><br></p></td>
                        <td class="c"><p><br></p></td>
                    </tr>
                    <tr>
                        <td class="d"><p><br></p></td>
                        <td class="e"><p><br></p></td>
                        <td class="f"><p><br></p></td>
                    </tr>
                </tbody>
            </table>
        `);
        const { el } = await setupEditor(content);

        // Moving before the long press delay should keep the touch available for scrolling.
        await manuallyDispatchProgrammaticEvent(queryOne("td.a"), "touchstart", {
            touches: [getElementTouchPosition("td.a")],
        });
        await manuallyDispatchProgrammaticEvent(queryOne("td.b"), "touchmove", {
            touches: [getElementTouchPosition("td.b")],
        });
        await animationFrame();
        expect(queryOne("td.a")).not.toHaveClass("o_selected_td");
        expect(queryOne("td.b")).not.toHaveClass("o_selected_td");
        await manuallyDispatchProgrammaticEvent(queryOne("td.b"), "touchend", {
            touches: [getElementTouchPosition("td.b")],
        });

        // Start touch on cell a and wait for the long press selection.
        await manuallyDispatchProgrammaticEvent(queryOne("td.a"), "touchstart", {
            touches: [getElementTouchPosition("td.a")],
        });
        await advanceTime(200);

        // Drag to cell b, should select a and b
        await manuallyDispatchProgrammaticEvent(queryOne("td.b"), "touchmove", {
            touches: [getElementTouchPosition("td.b")],
        });
        await animationFrame();
        expect(getContent(el)).toBe(
            unformat(`
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr>
                        <td class="a o_selected_td"><p>[<br></p></td>
                        <td class="b o_selected_td"><p>]<br></p></td>
                        <td class="c"><p><br></p></td>
                    </tr>
                    <tr>
                        <td class="d"><p><br></p></td>
                        <td class="e"><p><br></p></td>
                        <td class="f"><p><br></p></td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
        `)
        );

        // Drag to cell c, should select a, b, and c
        await manuallyDispatchProgrammaticEvent(queryOne("td.c"), "touchmove", {
            touches: [getElementTouchPosition("td.c")],
        });
        await animationFrame();
        expect(getContent(el)).toBe(
            unformat(`
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr>
                        <td class="a o_selected_td"><p>[<br></p></td>
                        <td class="b o_selected_td"><p><br></p></td>
                        <td class="c o_selected_td"><p>]<br></p></td>
                    </tr>
                    <tr>
                        <td class="d"><p><br></p></td>
                        <td class="e"><p><br></p></td>
                        <td class="f"><p><br></p></td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
        `)
        );

        // Drag to cell f, should select all cells
        await manuallyDispatchProgrammaticEvent(queryOne("td.f"), "touchmove", {
            touches: [getElementTouchPosition("td.f")],
        });
        await animationFrame();
        expect(getContent(el)).toBe(
            unformat(`
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr>
                        <td class="a o_selected_td"><p>[<br></p></td>
                        <td class="b o_selected_td"><p><br></p></td>
                        <td class="c o_selected_td"><p><br></p></td>
                    </tr>
                    <tr>
                        <td class="d o_selected_td"><p><br></p></td>
                        <td class="e o_selected_td"><p><br></p></td>
                        <td class="f o_selected_td"><p>]<br></p></td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
        `)
        );

        // End touch
        await manuallyDispatchProgrammaticEvent(queryOne("td.f"), "touchend", {
            touches: [getElementTouchPosition("td.f")],
        });
        expect(getContent(el)).toBe(
            unformat(`
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr>
                        <td class="a o_selected_td"><p>[<br></p></td>
                        <td class="b o_selected_td"><p><br></p></td>
                        <td class="c o_selected_td"><p><br></p></td>
                    </tr>
                    <tr>
                        <td class="d o_selected_td"><p><br></p></td>
                        <td class="e o_selected_td"><p><br></p></td>
                        <td class="f o_selected_td"><p>]<br></p></td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
        `)
        );
    });

    test.tags("mobile");
    test("should extend table cell selection while dragging on touch devices (Backward selection)", async () => {
        const content = unformat(`
            <table class="table table-bordered o_table">
                <tbody>
                    <tr>
                        <td class="a"><p><br></p></td>
                        <td class="b"><p><br></p></td>
                        <td class="c"><p><br></p></td>
                    </tr>
                    <tr>
                        <td class="d"><p><br></p></td>
                        <td class="e"><p><br></p></td>
                        <td class="f"><p>[]<br></p></td>
                    </tr>
                </tbody>
            </table>
        `);
        const { el } = await setupEditor(content);

        // Moving before the long press delay should keep the touch available for scrolling.
        await manuallyDispatchProgrammaticEvent(queryOne("td.f"), "touchstart", {
            touches: [getElementTouchPosition("td.f")],
        });
        await manuallyDispatchProgrammaticEvent(queryOne("td.e"), "touchmove", {
            touches: [getElementTouchPosition("td.e")],
        });
        await animationFrame();
        expect(queryOne("td.f")).not.toHaveClass("o_selected_td");
        expect(queryOne("td.e")).not.toHaveClass("o_selected_td");
        await manuallyDispatchProgrammaticEvent(queryOne("td.e"), "touchend", {
            touches: [getElementTouchPosition("td.e")],
        });

        // Start touch on cell f and wait for the long press selection.
        await manuallyDispatchProgrammaticEvent(queryOne("td.f"), "touchstart", {
            touches: [getElementTouchPosition("td.f")],
        });
        await advanceTime(200);

        // Drag to cell e, should select e and f
        await manuallyDispatchProgrammaticEvent(queryOne("td.e"), "touchmove", {
            touches: [getElementTouchPosition("td.e")],
        });
        await animationFrame();
        expect(getContent(el)).toBe(
            unformat(`
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr>
                        <td class="a"><p><br></p></td>
                        <td class="b"><p><br></p></td>
                        <td class="c"><p><br></p></td>
                    </tr>
                    <tr>
                        <td class="d"><p><br></p></td>
                        <td class="e o_selected_td"><p>]<br></p></td>
                        <td class="f o_selected_td"><p>[<br></p></td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
        `)
        );

        // Drag to cell d, should select d, e, and f
        await manuallyDispatchProgrammaticEvent(queryOne("td.d"), "touchmove", {
            touches: [getElementTouchPosition("td.d")],
        });
        await animationFrame();
        expect(getContent(el)).toBe(
            unformat(`
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr>
                        <td class="a"><p><br></p></td>
                        <td class="b"><p><br></p></td>
                        <td class="c"><p><br></p></td>
                    </tr>
                    <tr>
                        <td class="d o_selected_td"><p>]<br></p></td>
                        <td class="e o_selected_td"><p><br></p></td>
                        <td class="f o_selected_td"><p>[<br></p></td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
        `)
        );

        // Drag to cell a, should select all cells
        await manuallyDispatchProgrammaticEvent(queryOne("td.a"), "touchmove", {
            touches: [getElementTouchPosition("td.a")],
        });
        await animationFrame();
        expect(getContent(el)).toBe(
            unformat(`
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr>
                        <td class="a o_selected_td"><p>]<br></p></td>
                        <td class="b o_selected_td"><p><br></p></td>
                        <td class="c o_selected_td"><p><br></p></td>
                    </tr>
                    <tr>
                        <td class="d o_selected_td"><p><br></p></td>
                        <td class="e o_selected_td"><p><br></p></td>
                        <td class="f o_selected_td"><p>[<br></p></td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
        `)
        );

        // End touch
        await manuallyDispatchProgrammaticEvent(queryOne("td.a"), "touchend", {
            touches: [getElementTouchPosition("td.a")],
        });
        expect(getContent(el)).toBe(
            unformat(`
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr>
                        <td class="a o_selected_td"><p>]<br></p></td>
                        <td class="b o_selected_td"><p><br></p></td>
                        <td class="c o_selected_td"><p><br></p></td>
                    </tr>
                    <tr>
                        <td class="d o_selected_td"><p><br></p></td>
                        <td class="e o_selected_td"><p><br></p></td>
                        <td class="f o_selected_td"><p>[<br></p></td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
        `)
        );
    });
});

describe("ctrl/cmd+click multi-cell selection", () => {
    /** Simulate a multi-select click at the center of a table cell. */
    function multiSelectClickCell(td) {
        const rect = td.getBoundingClientRect();
        return manuallyDispatchProgrammaticEvent(td, "mousedown", {
            detail: 1,
            [isMacOS() ? "metaKey" : "ctrlKey"]: true,
            clientX: rect.x + rect.width / 2,
            clientY: rect.y + rect.height / 2,
        });
    }

    test.tags("desktop");
    test("should select and toggle non-adjacent cells with ctrl/cmd+click to format them", async () => {
        const { el, editor } = await setupEditor(
            unformat(`
                <table class="table table-bordered o_table">
                    <tbody>
                        <tr><td>ab[]</td><td>cd</td><td>ef</td></tr>
                    </tbody>
                </table>`)
        );
        const [td0, td1, td2] = queryAll("td");

        // Ctrl/cmd+click builds a non-contiguous selection.
        await multiSelectClickCell(td0);
        await multiSelectClickCell(td2);
        await animationFrame();

        expect(td0).toHaveClass("o_selected_td");
        expect(td1).not.toHaveClass("o_selected_td");
        expect(td2).toHaveClass("o_selected_td");
        expect(el.querySelector("table")).toHaveClass("o_selected_table");

        const selection = editor.shared.selection.getEditableSelection();
        expect(selection.isCollapsed).toBe(false);

        // The format applies to all the selected cells.
        bold(editor);
        await animationFrame();

        expect(td0.innerHTML).toBe("<strong>ab</strong>");
        expect(td1.innerHTML).toBe("cd");
        expect(td2.innerHTML).toBe("<strong>ef</strong>");
        expect(td0).toHaveClass("o_selected_td");
        expect(td2).toHaveClass("o_selected_td");

        bold(editor);
        await animationFrame();

        expect(td0.innerHTML).toBe("ab");
        expect(td2.innerHTML).toBe("ef");

        // Ctrl/cmd+clicking a selected cell again toggles it back out.
        await multiSelectClickCell(td0);
        await animationFrame();

        expect(td0).not.toHaveClass("o_selected_td");
        expect(td2).toHaveClass("o_selected_td");
    });

    test.tags("desktop");
    test("should keep the selection on a selected cell when toggling a cell out", async () => {
        const { el, editor } = await setupEditor(
            unformat(`
                <table class="table table-bordered o_table">
                    <tbody>
                        <tr><td>[]ab</td><td>cd</td><td>ef</td></tr>
                    </tbody>
                </table>`)
        );
        const [td0, td1, td2] = queryAll("td");

        await multiSelectClickCell(td0);
        await multiSelectClickCell(td2);
        await animationFrame();

        // Toggling out the cell holding the selection moves it to a selected one.
        await multiSelectClickCell(td2);
        await animationFrame();

        const selection = editor.shared.selection.getEditableSelection();
        expect(selection.isCollapsed).toBe(false);
        bold(editor);
        await animationFrame();
        expect(td0.innerHTML).toBe("<strong>ab</strong>");
        expect(td1.innerHTML).toBe("cd");
        expect(td2.innerHTML).toBe("ef");

        // Toggling out the last selected cell lets the browser place the caret.
        await multiSelectClickCell(td0);
        await animationFrame();

        expect(td0).not.toHaveClass("o_selected_td");
        expect(el.querySelector("table")).not.toHaveClass("o_selected_table");
    });
});

describe.tags("desktop");
describe("select a full table on cross over", () => {
    describe("select", () => {
        test("should select some characters and a table", async () => {
            await testEditor({
                contentBefore:
                    "<p>a[bc</p><table><tbody><tr><td>a]b</td><td>cd</td><td>ef</td></tr></tbody></table>",
                contentBeforeEdit:
                    "<p>a[bc</p>" +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef]</td>' +
                    "</tr></tbody></table></div>" +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
                contentAfterEdit:
                    "<p>a[bc</p>" +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef]</td>' +
                    "</tr></tbody></table></div>" +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
            });
        });

        test("should select a table and some characters", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody><tr><td>ab</td><td>cd</td><td>e[f</td></tr></tbody></table><p>a]bc</p>",
                contentBeforeEdit:
                    '<p data-selection-placeholder=""><br></p>' +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">[ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef</td></tr></tbody></table></div><p>a]bc</p>',
                contentAfterEdit:
                    '<p data-selection-placeholder=""><br></p>' +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">[ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef</td></tr></tbody></table></div><p>a]bc</p>',
            });
        });

        test("should select some characters, a table and some more characters", async () => {
            await testEditor({
                contentBefore:
                    "<p>a[bc</p><table><tbody><tr><td>ab</td><td>cd</td><td>ef</td></tr></tbody></table><p>a]bc</p>",
                contentAfterEdit:
                    '<p>a[bc</p><div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef</td></tr></tbody></table></div><p>a]bc</p>',
            });
        });

        test("should select some characters, a table, some more characters and another table", async () => {
            await testEditor({
                contentBefore:
                    "<p>a[bc</p><table><tbody><tr><td>ab</td><td>cd</td><td>ef</td></tr></tbody></table><p>abc</p><table><tbody><tr><td>a]b</td><td>cd</td><td>ef</td></tr></tbody></table>",
                contentBeforeEdit:
                    '<p>a[bc</p><div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef</td></tr></tbody></table></div>' +
                    '<p>abc</p><div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef]</td></tr></tbody></table></div>' +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
                contentAfterEdit:
                    '<p>a[bc</p><div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef</td></tr></tbody></table></div>' +
                    '<p>abc</p><div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef]</td></tr></tbody></table></div>' +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
            });
        });

        test("should select some characters, a table, some more characters, another table and some more characters", async () => {
            await testEditor({
                contentBefore:
                    "<p>a[bc</p><table><tbody><tr><td>ab</td><td>cd</td><td>ef</td></tr></tbody></table><p>abc</p><table><tbody><tr><td>ab</td><td>cd</td><td>ef</td></tr></tbody></table><p>a]bc</p>",
                contentAfterEdit:
                    '<p>a[bc</p><div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef</td></tr></tbody></table></div>' +
                    '<p>abc</p><div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef</td></tr></tbody></table></div><p>a]bc</p>',
            });
        });
    });

    describe("toggleFormat", () => {
        test("should apply bold to some characters and a table", async () => {
            await testEditor({
                contentBefore:
                    "<p>a[bc</p><table><tbody><tr>" +
                    "<td>a]b</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr></tbody></table>",
                stepFunction: bold,
                contentAfterEdit:
                    "<p>a<strong>[bc</strong></p>" +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td"><strong>ab</strong></td>' +
                    '<td class="o_selected_td"><strong>cd</strong></td>' +
                    '<td class="o_selected_td"><strong>ef]</strong></td>' +
                    "</tr></tbody></table></div>" +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
            });
        });

        test("should apply bold to a table and some characters", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody><tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>e[f</td>" +
                    "</tr></tbody></table><p>a]bc</p>",
                contentBeforeEdit:
                    '<p data-selection-placeholder=""><br></p>' +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">[ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef</td>' +
                    "</tr></tbody></table></div>" +
                    "<p>a]bc</p>",
                stepFunction: bold,
                contentAfterEdit:
                    '<p data-selection-placeholder=""><br></p>' +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td"><strong>[ab</strong></td>' +
                    '<td class="o_selected_td"><strong>cd</strong></td>' +
                    '<td class="o_selected_td"><strong>ef</strong></td>' +
                    "</tr></tbody></table></div>" +
                    "<p><strong>a]</strong>bc</p>",
            });
        });

        test("should apply bold to some characters, a table and some more characters", async () => {
            await testEditor({
                contentBefore:
                    "<p>a[bc</p>" +
                    "<table><tbody><tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr></tbody></table>" +
                    "<p>a]bc</p>",
                stepFunction: bold,
                contentAfterEdit:
                    "<p>a<strong>[bc</strong></p>" +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td"><strong>ab</strong></td>' +
                    '<td class="o_selected_td"><strong>cd</strong></td>' +
                    '<td class="o_selected_td"><strong>ef</strong></td>' +
                    "</tr></tbody></table></div>" +
                    "<p><strong>a]</strong>bc</p>",
            });
        });

        test("should apply bold to some characters, a table, some more characters and another table", async () => {
            await testEditor({
                contentBefore:
                    "<p>a[bc</p>" +
                    "<table><tbody><tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr></tbody></table>" +
                    "<p>abc</p>" +
                    "<table><tbody><tr>" +
                    "<td>a]b</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr></tbody></table>",
                stepFunction: bold,
                contentAfterEdit:
                    "<p>a<strong>[bc</strong></p>" +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td"><strong>ab</strong></td>' +
                    '<td class="o_selected_td"><strong>cd</strong></td>' +
                    '<td class="o_selected_td"><strong>ef</strong></td>' +
                    "</tr></tbody></table></div>" +
                    "<p><strong>abc</strong></p>" +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td"><strong>ab</strong></td>' +
                    '<td class="o_selected_td"><strong>cd</strong></td>' +
                    '<td class="o_selected_td"><strong>ef]</strong></td>' +
                    "</tr></tbody></table></div>" +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
            });
        });

        test("should apply bold to some characters, a table, some more characters, another table and some more characters", async () => {
            await testEditor({
                contentBefore:
                    "<p>a[bc</p>" +
                    "<table><tbody><tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr></tbody></table>" +
                    "<p>abc</p>" +
                    "<table><tbody><tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr></tbody></table>" +
                    "<p>a]bc</p>",
                stepFunction: bold,
                contentAfterEdit:
                    "<p>a<strong>[bc</strong></p>" +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td"><strong>ab</strong></td>' +
                    '<td class="o_selected_td"><strong>cd</strong></td>' +
                    '<td class="o_selected_td"><strong>ef</strong></td>' +
                    "</tr></tbody></table></div>" +
                    "<p><strong>abc</strong></p>" +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td"><strong>ab</strong></td>' +
                    '<td class="o_selected_td"><strong>cd</strong></td>' +
                    '<td class="o_selected_td"><strong>ef</strong></td>' +
                    "</tr></tbody></table></div>" +
                    "<p><strong>a]</strong>bc</p>",
            });
        });
    });

    describe("color", () => {
        test("should apply a color to some characters and a table", async () => {
            await testEditor({
                contentBefore: unformat(`
                    <p>a[bc</p>
                    <table>
                        <tbody>
                            <tr>
                                <td>a]b</td>
                                <td>cd</td>
                                <td>ef</td>
                            </tr>
                        </tbody>
                    </table>`),
                contentBeforeEdit: unformat(`
                    <p>a[bc</p>
                    <div class="o_table_wrapper"><table class="o_selected_table">
                        <tbody>
                            <tr>
                                <td class="o_selected_td">ab</td>
                                <td class="o_selected_td">cd</td>
                                <td class="o_selected_td">ef]</td>
                            </tr>
                        </tbody>
                    </table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`),
                stepFunction: async (editor) => {
                    // Table selection happens on selectionchange
                    // event which is fired in the next tick.
                    await tick();
                    setColor("aquamarine", "color")(editor);
                },
                contentAfterEdit: unformat(`
                    <p>
                        a<font style="color: aquamarine;">[bc</font>
                    </p>
                    <div class="o_table_wrapper"><table class="o_selected_table">
                        <tbody>
                            <tr>
                                <td class="o_selected_td">
                                    <font style="color: aquamarine;">ab</font>
                                </td>
                                <td class="o_selected_td">
                                    <font style="color: aquamarine;">cd</font>
                                </td>
                                <td class="o_selected_td">
                                    <font style="color: aquamarine;">ef]</font>
                                </td>
                            </tr>
                        </tbody>
                    </table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`),
            });
        });

        test("should apply a color to a table and some characters", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody><tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>e[f</td>" +
                    "</tr></tbody></table><p>a]bc</p>",
                contentBeforeEdit:
                    '<p data-selection-placeholder=""><br></p>' +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">[ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef</td></tr></tbody></table></div><p>a]bc</p>',
                stepFunction: setColor("aquamarine", "color"),
                contentAfterEdit: unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table class="o_selected_table">
                        <tbody><tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">[ab</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">cd</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ef</font>
                            </td>
                        </tr></tbody>
                    </table></div>
                    <p>
                        <font style="color: aquamarine;">a]</font>bc
                    </p>`),
            });
        });

        test("should apply a color to some characters, a table and some more characters", async () => {
            await testEditor({
                contentBefore:
                    "<p>a[bc</p>" +
                    "<table><tbody><tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr></tbody></table>" +
                    "<p>a]bc</p>",
                stepFunction: setColor("aquamarine", "color"),
                contentAfterEdit: unformat(`
                    <p>
                        a<font style="color: aquamarine;">[bc</font>
                    </p>
                    <div class="o_table_wrapper"><table class="o_selected_table">
                        <tbody><tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ab</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">cd</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ef</font>
                            </td>
                        </tr></tbody>
                    </table></div>
                    <p>
                        <font style="color: aquamarine;">a]</font>bc
                    </p>`),
            });
        });

        test("should apply a color to some characters, a table, some more characters and another table", async () => {
            await testEditor({
                contentBefore:
                    "<p>a[bc</p>" +
                    "<table><tbody><tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr></tbody></table>" +
                    "<p>abc</p>" +
                    "<table><tbody><tr>" +
                    "<td>a]b</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr></tbody></table>",
                contentBeforeEdit:
                    "<p>a[bc</p>" +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef</td>' +
                    "</tr></tbody></table></div>" +
                    "<p>abc</p>" +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef]</td>' +
                    "</tr></tbody></table></div>" +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
                stepFunction: async (editor) => {
                    // Table selection happens on selectionchange
                    // event which is fired in the next tick.
                    await tick();
                    setColor("aquamarine", "color")(editor);
                },
                contentAfterEdit: unformat(`
                    <p>
                        a<font style="color: aquamarine;">[bc</font>
                    </p>
                    <div class="o_table_wrapper"><table class="o_selected_table">
                        <tbody><tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ab</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">cd</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ef</font>
                            </td>
                        </tr></tbody>
                    </table></div>
                    <p>
                        <font style="color: aquamarine;">abc</font>
                    </p>
                    <div class="o_table_wrapper"><table class="o_selected_table">
                        <tbody><tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ab</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">cd</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ef]</font>
                            </td>
                        </tr></tbody>
                    </table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`),
            });
        });

        test("should apply a color to some characters, a table, some more characters, another table and some more characters", async () => {
            await testEditor({
                contentBefore:
                    "<p>a[bc</p>" +
                    "<table><tbody><tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr></tbody></table>" +
                    "<p>abc</p>" +
                    "<table><tbody><tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr></tbody></table>" +
                    "<p>a]bc</p>",
                stepFunction: setColor("aquamarine", "color"),
                contentAfterEdit: unformat(`
                    <p>
                        a<font style="color: aquamarine;">[bc</font>
                    </p>
                    <div class="o_table_wrapper"><table class="o_selected_table">
                        <tbody><tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ab</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">cd</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ef</font>
                            </td>
                        </tr></tbody>
                    </table></div>
                    <p><font style="color: aquamarine;">abc</font></p>
                    <div class="o_table_wrapper"><table class="o_selected_table">
                        <tbody><tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ab</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">cd</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ef</font>
                            </td>
                        </tr></tbody>
                    </table></div>
                    <p><font style="color: aquamarine;">a]</font>bc</p>`),
            });
        });
    });
});

describe.tags("desktop");
describe("select columns on cross over", () => {
    describe("select", () => {
        test("should select two columns", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody><tr><td>a[b</td><td>c]d</td><td>ef</td></tr></tbody></table>",
                contentAfterEdit:
                    '<p data-selection-placeholder=""><br></p>' +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">a[b</td>' +
                    '<td class="o_selected_td">c]d</td>' +
                    "<td>ef</td>" +
                    "</tr></tbody></table></div>" +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
            });
        });

        test("should select a whole row", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody><tr><td>a[b</td><td>cd</td><td>e]f</td></tr><tr><td>ab</td><td>cd</td><td>ef</td></tr></tbody></table>",
                contentAfterEdit:
                    '<p data-selection-placeholder=""><br></p>' +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td">a[b</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">e]f</td>' +
                    "</tr><tr><td>ab</td><td>cd</td><td>ef</td></tr></tbody></table></div>" +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
            });
        });

        test("should select a whole column", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody>" +
                    "<tr><td>a[b</td><td>cd</td><td>ef</td></tr>" +
                    "<tr><td>ab</td><td>cd</td><td>ef</td></tr>" +
                    "<tr><td>a]b</td><td>cd</td><td>ef</td></tr>" +
                    "</tbody></table>",
                contentAfterEdit:
                    '<p data-selection-placeholder=""><br></p>' +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody>' +
                    "<tr>" +
                    '<td class="o_selected_td">a[b</td>' +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    '<td class="o_selected_td">ab</td>' +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    '<td class="o_selected_td">a]b</td>' +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "</tbody></table></div>" +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
            });
        });

        test("should select from (0,0) to (1,1) in a 3x3 table", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody>" +
                    "<tr><td>a[b</td><td>cd</td><td>ef</td></tr>" +
                    "<tr><td>ab</td><td>c]d</td><td>ef</td></tr>" +
                    "<tr><td>ab</td><td>cd</td><td>ef</td></tr>" +
                    "</tbody></table>",
                contentAfterEdit:
                    '<p data-selection-placeholder=""><br></p>' +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody>' +
                    "<tr>" +
                    '<td class="o_selected_td">a[b</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    '<td class="o_selected_td">ab</td>' +
                    '<td class="o_selected_td">c]d</td>' +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "</tbody></table></div>" +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
            });
        });

        test("should select a whole table", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody>" +
                    "<tr><td>a[b</td><td>cd</td><td>ef</td></tr>" +
                    "<tr><td>ab</td><td>cd</td><td>ef</td></tr>" +
                    "<tr><td>ab</td><td>cd</td><td>e]f</td></tr>" +
                    "</tbody></table>",
                contentAfterEdit:
                    '<p data-selection-placeholder=""><br></p>' +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody>' +
                    "<tr>" +
                    '<td class="o_selected_td">a[b</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef</td>' +
                    "</tr>" +
                    "<tr>" +
                    '<td class="o_selected_td">ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">ef</td>' +
                    "</tr>" +
                    "<tr>" +
                    '<td class="o_selected_td">ab</td>' +
                    '<td class="o_selected_td">cd</td>' +
                    '<td class="o_selected_td">e]f</td>' +
                    "</tr>" +
                    "</tbody></table></div>" +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
            });
        });
    });

    describe("toggleFormat", () => {
        test("should apply bold to two columns", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody><tr>" +
                    "<td>a[b</td>" +
                    "<td>c]d</td>" +
                    "<td>ef</td>" +
                    "</tr></tbody></table>",
                stepFunction: bold,
                contentAfterEdit:
                    '<p data-selection-placeholder=""><br></p>' +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td"><strong>a[b</strong></td>' +
                    '<td class="o_selected_td"><strong>c]d</strong></td>' +
                    "<td>ef</td>" +
                    "</tr></tbody></table></div>" +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
            });
        });

        test("should apply bold to a whole row", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody><tr>" +
                    "<td>a[b</td>" +
                    "<td>cd</td>" +
                    "<td>e]f</td>" +
                    "</tr><tr><td>ab</td><td>cd</td><td>ef</td></tr></tbody></table>",
                stepFunction: bold,
                contentAfterEdit:
                    '<p data-selection-placeholder=""><br></p>' +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody><tr>' +
                    '<td class="o_selected_td"><strong>a[b</strong></td>' +
                    '<td class="o_selected_td"><strong>cd</strong></td>' +
                    '<td class="o_selected_td"><strong>e]f</strong></td>' +
                    "</tr><tr><td>ab</td><td>cd</td><td>ef</td></tr></tbody></table></div>" +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
            });
        });

        test("should apply bold to a whole column", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody>" +
                    "<tr>" +
                    "<td>a[b</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    "<td>a]b</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "</tbody></table>",
                stepFunction: bold,
                contentAfterEdit:
                    '<p data-selection-placeholder=""><br></p>' +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody>' +
                    "<tr>" +
                    '<td class="o_selected_td"><strong>a[b</strong></td>' +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    '<td class="o_selected_td"><strong>ab</strong></td>' +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    '<td class="o_selected_td"><strong>a]b</strong></td>' +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "</tbody></table></div>" +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
            });
        });

        test("should apply bold from (0,0) to (1,1) in a 3x3 table", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody>" +
                    "<tr>" +
                    "<td>a[b</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    "<td>ab</td>" +
                    "<td>c]d</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "</tbody></table>",
                stepFunction: bold,
                contentAfterEdit:
                    '<p data-selection-placeholder=""><br></p>' +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody>' +
                    "<tr>" +
                    '<td class="o_selected_td"><strong>a[b</strong></td>' +
                    '<td class="o_selected_td"><strong>cd</strong></td>' +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    '<td class="o_selected_td"><strong>ab</strong></td>' +
                    '<td class="o_selected_td"><strong>c]d</strong></td>' +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "</tbody></table></div>" +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
            });
        });

        test("should apply bold to a whole table", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody>" +
                    "<tr>" +
                    "<td>a[b</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>e]f</td>" +
                    "</tr>" +
                    "</tbody></table>",
                stepFunction: bold,
                contentAfterEdit:
                    '<p data-selection-placeholder=""><br></p>' +
                    '<div class="o_table_wrapper"><table class="o_selected_table"><tbody>' +
                    "<tr>" +
                    '<td class="o_selected_td"><strong>a[b</strong></td>' +
                    '<td class="o_selected_td"><strong>cd</strong></td>' +
                    '<td class="o_selected_td"><strong>ef</strong></td>' +
                    "</tr>" +
                    "<tr>" +
                    '<td class="o_selected_td"><strong>ab</strong></td>' +
                    '<td class="o_selected_td"><strong>cd</strong></td>' +
                    '<td class="o_selected_td"><strong>ef</strong></td>' +
                    "</tr>" +
                    "<tr>" +
                    '<td class="o_selected_td"><strong>ab</strong></td>' +
                    '<td class="o_selected_td"><strong>cd</strong></td>' +
                    '<td class="o_selected_td"><strong>e]f</strong></td>' +
                    "</tr>" +
                    "</tbody></table></div>" +
                    '<p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>',
            });
        });
    });

    describe("reset size", () => {
        test("should remove any height or width of the table and bring it back to it original form", async () => {
            await testEditor({
                contentBefore:
                    unformat(`<table class="table table-bordered o_table" style="height: 980.5px; width: 736px;">
                                    <colgroup>
                                        <col style="width: 356px;">
                                        <col style="width: 108.5px;">
                                        <col style="width: 232.25px;">
                                        <col style="width: 38.25px;">
                                    </colgroup>
                                    <tbody>
                                        <tr style="height: 306.5px;">
                                            <td><p>[]<br></p></td>
                                            <td><p><br></p></td>
                                            <td><p><br></p></td>
                                            <td><p><br></p></td>
                                        </tr>
                                        <tr style="height: 252px;">
                                            <td><p><br></p></td>
                                            <td><p><br></p></td>
                                            <td><p><br></p></td>
                                            <td><p><br></p></td>
                                        </tr>
                                        <tr style="height: 57px;">
                                            <td><p><br></p></td>
                                            <td><p><br></p></td>
                                            <td><p><br></p></td>
                                            <td><p><br></p></td>
                                        </tr>
                                </tbody></table>`),
                stepFunction: resetSize,
                contentAfter: unformat(`<table class="table table-bordered o_table"><tbody>
                                    <tr>
                                        <td><p>[]<br></p></td>
                                        <td><p><br></p></td>
                                        <td><p><br></p></td>
                                        <td><p><br></p></td>
                                    </tr>
                                    <tr>
                                        <td><p><br></p></td>
                                        <td><p><br></p></td>
                                        <td><p><br></p></td>
                                        <td><p><br></p></td>
                                    </tr>
                                    <tr>
                                        <td><p><br></p></td>
                                        <td><p><br></p></td>
                                        <td><p><br></p></td>
                                        <td><p><br></p></td>
                                    </tr>
                                </tbody></table>`),
            });
        });

        test("should remove any height or width of the table without loosing the style of the element inside it.", async () => {
            await testEditor({
                contentBefore:
                    unformat(`<table class="table table-bordered o_table" style="width: 472.182px; height: 465.403px;">
                                        <colgroup>
                                        <col style="width: 191.273px;">
                                        <col style="width: 154.009px;">
                                        <col style="width: 126.003px;">
                                    </colgroup>
                                    <tbody>
                                        <tr style="height: 104.872px;">
                                            <td><h1>[]TESTTEXT</h1></td>
                                            <td><p><br></p></td>
                                            <td>
                                                <ul>
                                                    <li>test</li>
                                                    <li>test</li>
                                                    <li>test</li>
                                                </ul>
                                            </td>
                                        </tr>
                                        <tr style="height: 254.75px;">
                                            <td><p><br></p></td>
                                            <td>
                                                <blockquote>TESTTEXT</blockquote>
                                            </td>
                                            <td><p><br></p></td>
                                        </tr>
                                        <tr style="height: 104.872px;">
                                            <td><pre>codeTEST</pre></td>
                                            <td><p><br></p></td>
                                            <td>
                                                <ol>
                                                    <li>text</li>
                                                    <li>text</li>
                                                    <li>text</li>
                                                </ol>
                                                </td>
                                        </tr>
                                    </tbody></table>`),
                stepFunction: resetSize,
                contentAfter: unformat(`<table class="table table-bordered o_table"><tbody>
                                    <tr>
                                        <td><h1>[]TESTTEXT</h1></td>
                                        <td><p><br></p></td>
                                        <td>
                                            <ul>
                                                <li>test</li>
                                                <li>test</li>
                                                <li>test</li>
                                            </ul>
                                        </td>
                                    </tr>
                                    <tr>
                                        <td><p><br></p></td>
                                        <td>
                                            <blockquote>TESTTEXT</blockquote>
                                        </td>
                                        <td><p><br></p></td>
                                    </tr>
                                    <tr>
                                        <td><pre>codeTEST</pre></td>
                                        <td><p><br></p></td>
                                        <td>
                                            <ol>
                                                <li>text</li>
                                                <li>text</li>
                                                <li>text</li>
                                            </ol>
                                            </td>
                                    </tr></tbody></table>`),
            });
        });

        test("should remove any height or width of the table without removig the style of the table.", async () => {
            await testEditor({
                contentBefore:
                    unformat(`<table class="table table-bordered o_table" style="height: 594.5px; width: 807px;">
                    <colgroup>
                        <col style="width: 500px;">
                        <col style="width: 119.328px;">
                        <col style="width: 186.672px;">
                    </colgroup>
                    <tbody>
                        <tr style="height: 229.5px;">
                            <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p>[]<br></p></td>
                            <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                            <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                        </tr>
                        <tr style="height: 260px;">
                            <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                            <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                            <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                        </tr>
                        <tr style="height: 104px;">
                            <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                            <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                            <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                        </tr>
                    </tbody>
                </table>`),
                stepFunction: resetSize,
                contentAfter: unformat(`<table class="table table-bordered o_table"><tbody>
                                    <tr>
                                        <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p>[]<br></p></td>
                                        <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                                        <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                                    </tr>
                                    <tr>
                                        <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                                        <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                                        <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                                    </tr>
                                    <tr>
                                        <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                                        <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                                        <td style="background-color: rgb(206, 231, 247); color: rgb(0, 0, 255);"><p><br></p></td>
                                    </tr>
                                </tbody></table>`),
            });
        });
    });

    describe("color", () => {
        test("should apply a color to two columns", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody><tr>" +
                    "<td>a[b</td>" +
                    "<td>c]d</td>" +
                    "<td>ef</td>" +
                    "</tr></tbody></table>",
                stepFunction: setColor("aquamarine", "color"),
                contentAfterEdit: unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table class="o_selected_table">
                        <tbody><tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">a[b</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">c]d</font>
                            </td>
                            <td>ef</td>
                        </tr></tbody>
                    </table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`),
            });
        });

        test("should apply a color to a whole row", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody><tr>" +
                    "<td>a[b</td>" +
                    "<td>cd</td>" +
                    "<td>e]f</td>" +
                    "</tr><tr><td>ab</td><td>cd</td><td>ef</td></tr></tbody></table>",
                stepFunction: setColor("aquamarine", "color"),
                contentAfterEdit: unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table class="o_selected_table">
                        <tbody><tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">a[b</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">cd</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">e]f</font>
                            </td>
                        </tr>
                        <tr>
                            <td>ab</td>
                            <td>cd</td>
                            <td>ef</td>
                        </tr></tbody>
                    </table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`),
            });
        });

        test("should apply a color to a whole column", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody>" +
                    "<tr>" +
                    "<td>a[b</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    "<td>a]b</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "</tbody></table>",
                stepFunction: setColor("aquamarine", "color"),
                contentAfterEdit: unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table class="o_selected_table">
                        <tbody><tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">a[b</font>
                            </td>
                            <td>cd</td>
                            <td>ef</td>
                        </tr>
                        <tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ab</font>
                            </td>
                            <td>cd</td>
                            <td>ef</td>
                        </tr>
                        <tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">a]b</font>
                            </td>
                            <td>cd</td>
                            <td>ef</td>
                        </tr></tbody>
                    </table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`),
            });
        });

        test("should apply a color from (0,0) to (1,1) in a 3x3 table", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody>" +
                    "<tr>" +
                    "<td>a[b</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    "<td>ab</td>" +
                    "<td>c]d</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "</tbody></table>",
                stepFunction: setColor("aquamarine", "color"),
                contentAfterEdit: unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table class="o_selected_table">
                        <tbody><tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">a[b</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">cd</font>
                            </td>
                            <td>ef</td>
                        </tr>
                        <tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ab</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">c]d</font>
                            </td>
                            <td>ef</td>
                        </tr>
                        <tr>
                            <td>ab</td>
                            <td>cd</td>
                            <td>ef</td>
                        </tr></tbody>
                    </table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`),
            });
        });

        test("should apply a color to a whole table", async () => {
            await testEditor({
                contentBefore:
                    "<table><tbody>" +
                    "<tr>" +
                    "<td>a[b</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>ef</td>" +
                    "</tr>" +
                    "<tr>" +
                    "<td>ab</td>" +
                    "<td>cd</td>" +
                    "<td>e]f</td>" +
                    "</tr>" +
                    "</tbody></table>",
                stepFunction: setColor("aquamarine", "color"),
                contentAfterEdit: unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table class="o_selected_table">
                        <tbody><tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">a[b</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">cd</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ef</font>
                            </td>
                        </tr>
                        <tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ab</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">cd</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ef</font>
                            </td>
                        </tr>
                        <tr>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">ab</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">cd</font>
                            </td>
                            <td class="o_selected_td">
                                <font style="color: aquamarine;">e]f</font>
                            </td>
                        </tr></tbody>
                    </table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`),
            });
        });
    });
});

describe.tags("desktop");
describe("move cursor with arrow keys", () => {
    describe("arrowup", () => {
        test("should move cursor to the cell above", async () => {
            await testEditor({
                contentBefore: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td>[]<br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
                stepFunction: async () => press("ArrowUp"),
                contentAfter: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td>[]<br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
            });
        });
        test("should move cursor to the end in the cell above (1)", async () => {
            await testEditor({
                contentBefore: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td>abc</td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td>[]<br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
                stepFunction: async () => press("ArrowUp"),
                contentAfter: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td>abc[]</td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
            });
        });
        test("should move cursor to the end in the cell above (2)", async () => {
            await testEditor({
                contentBefore: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td>
                                    <p>abc</p>
                                    <p>def</p>
                                </td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td>abc[]</td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
                stepFunction: async () => press("ArrowUp"),
                contentAfter: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td>
                                    <p>abc</p>
                                    <p>def[]</p>
                                </td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td>abc</td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
            });
        });
        test("should move cursor to the previous sibling of table", async () => {
            await testEditor({
                contentBefore: unformat(`
                    <p>abcd</p>
                    <table>
                        <tbody>
                            <tr>
                                <td>[]<br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
                stepFunction: async () => press("ArrowUp"),
                contentAfter: unformat(`
                    <p>abcd[]</p>
                    <table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
            });
        });
        test("should move cursor between two tables", async () => {
            await testEditor({
                contentBefore: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                    <table>
                        <tbody>
                            <tr>
                                <td>[]<br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
                stepFunction: async () => {
                    await press("ArrowUp");
                    await tick();
                },
                contentAfterEdit: unformat(
                    `<p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;" o-we-hint-text='Type "/" for commands' class="o-we-hint o-horizontal-caret">[]<br></p>
                    <div class="o_table_wrapper"><table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
                ),
                contentAfter: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                    []
                    <table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
            });
        });
        test("should move the cursor up across cells with colspan using ArrowUp", async () => {
            const { el } = await setupEditor(
                unformat(`
                    <table class="table table-bordered o_table">
                        <tbody>
                            <tr><td><br></td><td><br></td><td><br></td></tr>
                            <tr><td><br></td><td colspan="2"><br></td></tr>
                            <tr><td><br></td><td><br></td><td>[]<br></td></tr>
                        </tbody>
                    </table>
                `)
            );
            press(["ArrowUp"]);
            await animationFrame();

            expectContentToBe(
                el,
                `<p data-selection-placeholder=""><br></p>
                <div class="o_table_wrapper"><table class="table table-bordered o_table">
                    <tbody>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td colspan="2">[]<br></td></tr>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                    </tbody>
                </table></div>
                <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
            );

            press(["ArrowUp"]);
            await animationFrame();

            expectContentToBe(
                el,
                `<p data-selection-placeholder=""><br></p>
                <div class="o_table_wrapper"><table class="table table-bordered o_table">
                    <tbody>
                        <tr><td><br></td><td>[]<br></td><td><br></td></tr>
                        <tr><td><br></td><td colspan="2"><br></td></tr>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                    </tbody>
                </table></div>
                <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
            );
        });
        test("should move the cursor down across cells with rowspan using ArrowUp", async () => {
            const { el } = await setupEditor(
                unformat(`
                    <table class="table table-bordered o_table">
                        <tbody>
                            <tr><td><br></td><td><br></td></tr>
                            <tr><td><br></td><td rowspan="2"><br></td></tr>
                            <tr><td><br></td></tr>
                            <tr><td><br></td><td>[]<br></td></tr>
                        </tbody>
                    </table>
                `)
            );
            press(["ArrowUp"]);
            await animationFrame();

            expectContentToBe(
                el,
                `<p data-selection-placeholder=""><br></p>
                <div class="o_table_wrapper"><table class="table table-bordered o_table">
                    <tbody>
                        <tr><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td rowspan="2">[]<br></td></tr>
                        <tr><td><br></td></tr>
                        <tr><td><br></td><td><br></td></tr>
                    </tbody>
                </table></div>
                <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
            );

            press(["ArrowUp"]);
            await animationFrame();

            expectContentToBe(
                el,
                `<p data-selection-placeholder=""><br></p>
                <div class="o_table_wrapper"><table class="table table-bordered o_table">
                    <tbody>
                        <tr><td><br></td><td>[]<br></td></tr>
                        <tr><td><br></td><td rowspan="2"><br></td></tr>
                        <tr><td><br></td></tr>
                        <tr><td><br></td><td><br></td></tr>
                    </tbody>
                </table></div>
                <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
            );
        });
    });

    describe("arrowdown", () => {
        test("should move cursor to the cell below", async () => {
            await testEditor({
                contentBefore: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td>[]<br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
                stepFunction: async () => press("ArrowDown"),
                contentAfter: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td>[]<br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
            });
        });
        test("should move cursor to the start of the cell below (1)", async () => {
            await testEditor({
                contentBefore: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td>[]<br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td>abc</td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
                stepFunction: async () => press("ArrowDown"),
                contentAfter: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td>[]abc</td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
            });
        });
        test("should move cursor to the start of the cell below (2)", async () => {
            await testEditor({
                contentBefore: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td>abc[]</td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td>
                                    <p>abc</p>
                                    <p>def</p>
                                </td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
                stepFunction: async () => press("ArrowDown"),
                contentAfter: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td>abc</td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td>
                                    <p>[]abc</p>
                                    <p>def</p>
                                </td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
            });
        });
        test("should move cursor to the next sibling of table", async () => {
            await testEditor({
                contentBefore: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td>[]<br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                    <p>abcd</p>
                `),
                stepFunction: async () => press("ArrowDown"),
                contentAfter: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                    <p>[]abcd</p>
                `),
            });
        });
        test("should move cursor between two tables", async () => {
            await testEditor({
                contentBefore: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td>[]<br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                    <table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
                stepFunction: async () => {
                    await press("ArrowDown");
                    await tick();
                },
                contentAfterEdit: unformat(
                    `<p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;" o-we-hint-text='Type "/" for commands' class="o-we-hint o-horizontal-caret">[]<br></p>
                    <div class="o_table_wrapper"><table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
                ),
                contentAfter: unformat(`
                    <table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                    []
                    <table>
                        <tbody>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                            <tr>
                                <td><br></td>
                                <td><br></td>
                            </tr>
                        </tbody>
                    </table>
                `),
            });
        });
        test("should move the cursor down across cells with colspan using ArrowDown", async () => {
            const { el } = await setupEditor(
                unformat(`
                    <table class="table table-bordered o_table">
                        <tbody>
                            <tr><td><br></td><td><br></td><td>[]<br></td></tr>
                            <tr><td><br></td><td colspan="2"><br></td></tr>
                            <tr><td><br></td><td><br></td><td><br></td></tr>
                        </tbody>
                    </table>
                `)
            );
            press(["ArrowDown"]);
            await animationFrame();

            expectContentToBe(
                el,
                `<p data-selection-placeholder=""><br></p>
                <div class="o_table_wrapper"><table class="table table-bordered o_table">
                    <tbody>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td colspan="2">[]<br></td></tr>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                    </tbody>
                </table></div>
                <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
            );

            press(["ArrowDown"]);
            await animationFrame();

            expectContentToBe(
                el,
                `<p data-selection-placeholder=""><br></p>
                <div class="o_table_wrapper"><table class="table table-bordered o_table">
                    <tbody>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td colspan="2"><br></td></tr>
                        <tr><td><br></td><td>[]<br></td><td><br></td></tr>
                    </tbody>
                </table></div>
                <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
            );
        });
        test("should move the cursor down across cells with rowspan using ArrowDown", async () => {
            const { el } = await setupEditor(
                unformat(`
                    <table class="table table-bordered o_table">
                        <tbody>
                            <tr><td><br></td><td>[]<br></td></tr>
                            <tr><td><br></td><td rowspan="2"><br></td></tr>
                            <tr><td><br></td></tr>
                            <tr><td><br></td><td><br></td></tr>
                        </tbody>
                    </table>
                `)
            );
            press(["ArrowDown"]);
            await animationFrame();

            expectContentToBe(
                el,
                `<p data-selection-placeholder=""><br></p>
                <div class="o_table_wrapper"><table class="table table-bordered o_table">
                    <tbody>
                        <tr><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td rowspan="2">[]<br></td></tr>
                        <tr><td><br></td></tr>
                        <tr><td><br></td><td><br></td></tr>
                    </tbody>
                </table></div>
                <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
            );

            press(["ArrowDown"]);
            await animationFrame();

            expectContentToBe(
                el,
                `<p data-selection-placeholder=""><br></p>
                <div class="o_table_wrapper"><table class="table table-bordered o_table">
                    <tbody>
                        <tr><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td rowspan="2"><br></td></tr>
                        <tr><td><br></td></tr>
                        <tr><td><br></td><td>[]<br></td></tr>
                    </tbody>
                </table></div>
                <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
            );
        });
    });
});

describe.tags("desktop");
describe("symmetrical selection", () => {
    test("select cells symmetrically when pressing shift + arrow key", async () => {
        const { el } = await setupEditor(
            unformat(
                `<table class="table table-bordered o_table">
                    <tbody>
                        <tr><td>[]<br></td><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                    </tbody>
                </table>`
            )
        );

        press(["Shift", "ArrowRight"]);
        await animationFrame();

        // Select single empty cell
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[]<br></td><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowRight"]);
        await animationFrame();

        // Select two cells consecutively
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td class="o_selected_td">]<br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowDown"]);
        await animationFrame();

        // Extend selection from two cells to four cells
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td class="o_selected_td"><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td class="o_selected_td">]<br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowLeft"]);
        await animationFrame();

        // Shrink selection from four cells to two cells
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td">]<br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowUp"]);
        await animationFrame();

        // Shrink selection from two cells to single cell
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[]<br></td><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );
    });

    test("Shift + arrow key navigation selects cells symmetrically across colspan", async () => {
        const { el } = await setupEditor(
            unformat(`
                <table class="table table-bordered o_table">
                    <tbody>
                        <tr><td>[]<br></td><td><br></td><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td colspan="2"><br></td><td><br></td></tr>
                        <tr><td><br></td><td><br></td><td><br></td><td><br></td></tr>
                    </tbody>
                </table>
            `)
        );

        press(["Shift", "ArrowRight"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[]<br></td><td><br></td><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td colspan="2"><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowRight"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td class="o_selected_td">]<br></td><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td colspan="2"><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowDown"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td class="o_selected_td"><br></td><td><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td colspan="2" class="o_selected_td">]<br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowDown"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td class="o_selected_td"><br></td><td><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td colspan="2" class="o_selected_td"><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td class="o_selected_td">]<br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowRight"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td colspan="2" class="o_selected_td"><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td><td class="o_selected_td">]<br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowRight"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td colspan="2" class="o_selected_td"><br></td><td class="o_selected_td"><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td><td class="o_selected_td">]<br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowLeft"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td colspan="2" class="o_selected_td"><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td><td class="o_selected_td">]<br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowLeft"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td class="o_selected_td"><br></td><td><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td colspan="2" class="o_selected_td"><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td class="o_selected_td">]<br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowLeft"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td><br></td><td><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td colspan="2"><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td">]<br></td><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowUp"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td><br></td><td><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td">]<br></td><td colspan="2"><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );
    });

    test("Shift + arrow key selection with rowspan (start from first row first td)", async () => {
        const { el } = await setupEditor(
            unformat(`
                <table class="table table-bordered o_table">
                    <tbody>
                        <tr><td>[]<br></td><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td rowspan="2"><br></td><td><br></td></tr>
                        <tr><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                    </tbody>
                </table>
            `)
        );
        press(["Shift", "ArrowRight"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[]<br></td><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td rowspan="2"><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowRight"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td class="o_selected_td">]<br></td><td><br></td></tr>
                    <tr><td><br></td><td rowspan="2"><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowDown"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td class="o_selected_td"><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td rowspan="2" class="o_selected_td">]<br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowRight"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td rowspan="2" class="o_selected_td"><br></td><td class="o_selected_td">]<br></td></tr>
                    <tr><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowDown"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td rowspan="2" class="o_selected_td"><br></td><td class="o_selected_td"><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td class="o_selected_td">]<br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowDown"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td rowspan="2" class="o_selected_td"><br></td><td class="o_selected_td"><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td><td class="o_selected_td">]<br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowLeft"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td class="o_selected_td"><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td rowspan="2" class="o_selected_td"><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td class="o_selected_td">]<br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowLeft"]);
        await animationFrame();
        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[<br></td><td><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td rowspan="2"><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td"><br></td><td><br></td></tr>
                    <tr><td class="o_selected_td">]<br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );
    });

    test("select single cell containing text when pressing shift + arrow key", async () => {
        const { el, editor } = await setupEditor(
            unformat(
                `<table class="table table-bordered o_table">
                    <tbody>
                        <tr><td>[]<br></td><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                    </tbody>
                </table>`
            )
        );
        insertText(editor, "ab");
        await animationFrame();

        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table">
                <tbody>
                    <tr><td>ab[]</td><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );
        const firstTd = el.querySelector("td");
        setSelection({
            anchorNode: firstTd,
            anchorOffset: 0,
            focusNode: firstTd,
            focusOffset: nodeSize(firstTd),
        }); // <td>[ab]</td>

        press(["Shift", "ArrowRight"]);
        await animationFrame();

        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[ab]</td><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );
    });

    test("select single cell containing text when pressing shift + arrow key backward", async () => {
        const { el } = await setupEditor(
            unformat(
                `<table class="table table-bordered o_table">
                    <tbody>
                        <tr><td><br></td><td>ab</td><td><br></td></tr>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                    </tbody>
                </table>`
            )
        );

        const secondTd = el.querySelectorAll("td")[1];
        setSelection({
            anchorNode: secondTd,
            anchorOffset: nodeSize(secondTd),
            focusNode: secondTd,
            focusOffset: 0,
        }); // <td>]ab[</td>

        press(["Shift", "ArrowLeft"]);
        await animationFrame();

        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td><br></td><td class="o_selected_td">]ab[</td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowLeft"]);
        await animationFrame();

        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">]<br></td><td class="o_selected_td">ab[</td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );
    });
});

describe.tags("desktop");
describe("single cell selection", () => {
    test("should select single empty cell on double click", async () => {
        const { el } = await setupEditor(
            unformat(
                `<table class="table table-bordered o_table">
                    <tbody>
                        <tr><td>[]<br></td><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                    </tbody>
                </table>`
            )
        );

        const BORDER_SENSITIVITY = 5;
        const firstTd = el.querySelector("td");
        const offset = BORDER_SENSITIVITY + 2;

        manuallyDispatchProgrammaticEvent(firstTd, "mousedown", {
            detail: 2,
            clientX: offset,
            clientY: offset,
        });
        await animationFrame();

        manuallyDispatchProgrammaticEvent(firstTd, "mouseup", {
            detail: 2,
            clientX: offset,
            clientY: offset,
        });
        await animationFrame();

        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[]<br></td><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );
    });

    test("should select single cell containing text on triple click", async () => {
        const { el } = await setupEditor(
            unformat(
                `<table class="table table-bordered o_table">
                    <tbody>
                        <tr><td>ab[]c<br></td><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                    </tbody>
                </table>`
            )
        );

        const BORDER_SENSITIVITY = 5;
        const firstTd = el.querySelector("td");
        const offset = BORDER_SENSITIVITY + 2;

        manuallyDispatchProgrammaticEvent(firstTd, "mousedown", {
            detail: 3,
            clientX: offset,
            clientY: offset,
        });
        await animationFrame();

        manuallyDispatchProgrammaticEvent(firstTd, "mouseup", {
            detail: 3,
            clientX: offset,
            clientY: offset,
        });
        await animationFrame();

        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[abc]<br></td><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );
    });

    test("should not select single cell containing text on double click", async () => {
        const { el } = await setupEditor(
            unformat(
                `<table class="table table-bordered o_table">
                    <tbody>
                        <tr><td>ab[]c<br></td><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                    </tbody>
                </table>`
            )
        );

        const firstTd = el.querySelector("td");
        manuallyDispatchProgrammaticEvent(firstTd, "mousedown", { detail: 2 });
        await animationFrame();

        manuallyDispatchProgrammaticEvent(firstTd, "mouseup", { detail: 2 });
        await animationFrame();

        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table">
                <tbody>
                    <tr><td>ab[]c<br></td><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );
    });

    test("should not select cell when double-click occurs on table border", async () => {
        const { el } = await setupEditor(
            unformat(
                `<table class="table table-bordered o_table">
                    <tbody>
                        <tr><td>[]<br></td><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                    </tbody>
                </table>`
            )
        );

        const firstTd = el.querySelector("td");

        manuallyDispatchProgrammaticEvent(firstTd, "mousedown", { detail: 2 });
        await animationFrame();

        manuallyDispatchProgrammaticEvent(firstTd, "mouseup", { detail: 2 });
        await animationFrame();

        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table">
                <tbody>
                    <tr><td>[]<br></td><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );
    });

    test("should not select single cell via mouse movement if content is not fully selected", async () => {
        const content = unformat(`
            <table class="table table-bordered o_table">
                <tbody>
                    <tr>
                        <td>
                            <p>abcd</p>
                        </td>
                        <td><p><br></p></td>
                    </tr>
                    <tr>
                        <td><p><br></p></td>
                        <td><p><br></p></td>
                    </tr>
                </tbody>
            </table>
        `);

        const { el } = await setupEditor(content);

        const firstTd = el.querySelector("td");
        const firstP = firstTd.firstElementChild;
        const textNode = firstP.firstChild;

        // Get bounding rect of selection range at the end of text.
        const range = document.createRange();
        range.setStart(textNode, nodeSize(textNode));
        range.setEnd(textNode, nodeSize(textNode));
        const rangeRect = range.getBoundingClientRect();

        // Simulate mousedown at the end of text.
        await manuallyDispatchProgrammaticEvent(firstP, "mousedown", {
            detail: 1,
            clientX: rangeRect.right,
            clientY: rangeRect.top,
        });

        // Put cursor at the end of text.
        setSelection({
            anchorNode: textNode,
            anchorOffset: nodeSize(textNode),
        });
        await animationFrame();

        // Simulate attempt to select single cell.
        manuallyDispatchProgrammaticEvent(firstP, "mousemove", {
            detail: 1,
            clientX: rangeRect.right,
            clientY: rangeRect.top,
        });
        manuallyDispatchProgrammaticEvent(firstP, "mousemove", {
            detail: 1,
            clientX: rangeRect.right + 15,
            clientY: rangeRect.top,
        });
        manuallyDispatchProgrammaticEvent(firstP, "mouseup", {
            detail: 1,
            clientX: rangeRect.right + 15,
            clientY: rangeRect.top,
        });

        await animationFrame();
        expect(firstTd).not.toHaveClass("o_selected_td");
    });
    test("shift + click should correctly extend selection inside a cell", async () => {
        const content = unformat(`
            <table class="table table-bordered o_table">
                <tbody>
                    <tr>
                        <td>
                            <p>ab[]cde</p>
                        </td>
                        <td><p><br></p></td>
                    </tr>
                    <tr>
                        <td><p><br></p></td>
                        <td><p><br></p></td>
                    </tr>
                </tbody>
            </table>
        `);

        const { el, editor } = await setupEditor(content);
        const firstTd = el.querySelector("td");
        const firstP = firstTd.firstElementChild;
        const textNode = firstP.firstChild;
        const targetOffset = 4; // abcd[]e

        // Dispatch mousedown between "d" and "e"
        const range = document.createRange();
        range.setStart(textNode, targetOffset);
        range.setEnd(textNode, targetOffset);
        const rangeRect = range.getBoundingClientRect();

        await manuallyDispatchProgrammaticEvent(firstP, "mousedown", {
            detail: 1,
            clientX: rangeRect.right,
            clientY: rangeRect.top,
            shiftKey: true,
        });

        // Simulate shift + mousedown to extend selection.
        const selection = editor.document.getSelection();
        selection.extend(textNode, targetOffset);
        await tick();

        expect(getContent(firstTd)).toBe("<p>ab[cd]e</p>");
    });
});

describe.tags("desktop");
describe("deselecting table", () => {
    test("deselect table using keyboard if it is fully selected", async () => {
        const { el } = await setupEditor(
            unformat(
                `<p>[abc</p>
                <table class="table table-bordered o_table">
                    <tbody>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td><br></td><td>]<br></td></tr>
                    </tbody>
                </table>`
            )
        );

        expectContentToBe(
            el,
            `<p>[abc</p>
                <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                    <tbody>
                        <tr><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td></tr>
                        <tr><td class="o_selected_td"><br></td><td class="o_selected_td"><br></td><td class="o_selected_td">]<br></td></tr>
                    </tbody>
                </table></div>
                <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        press(["Shift", "ArrowUp"]);
        await animationFrame();
        await waitFor("table:not(.o_selected_table)");

        expectContentToBe(
            el,
            `<p>[abc]</p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table">
                <tbody>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );
    });
    test("deselect table when clicking outside of editor", async () => {
        const { el } = await setupEditor(
            unformat(
                `<table class="table table-bordered o_table">
                    <tbody>
                        <tr><td>[]<br></td><td><br></td><td><br></td></tr>
                        <tr><td><br></td><td><br></td><td><br></td></tr>
                    </tbody>
                </table>`
            )
        );

        const BORDER_SENSITIVITY = 5;
        const firstTd = el.querySelector("td");
        const offset = BORDER_SENSITIVITY + 5;

        await manuallyDispatchProgrammaticEvent(firstTd, "mousedown", {
            detail: 2,
            clientX: offset,
            clientY: offset,
        });
        await manuallyDispatchProgrammaticEvent(firstTd, "mouseup", {
            detail: 2,
            clientX: offset,
            clientY: offset,
        });
        await animationFrame();

        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table o_selected_table">
                <tbody>
                    <tr><td class="o_selected_td">[]<br></td><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );

        const selection = document.getSelection();
        await click(document.body);
        selection.setPosition(document.body);
        await tick();

        expectContentToBe(
            el,
            `<p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table">
                <tbody>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                    <tr><td><br></td><td><br></td><td><br></td></tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
        );
    });
});

describe.tags("desktop");
describe("keyboard navigation with multiline", () => {
    describe("move", () => {
        test("should reach above cell when pressing up from text's first line", async () => {
            const { el } = await setupEditor(
                unformat(`
                    <table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1[]L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table>
                `)
            );
            const events = await press("ArrowUp");
            expect(events[0].defaultPrevented).toBe(true);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2[]</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
        });
        test("should allow default text navigation when pressing up from text's second line", async () => {
            const { el, editor } = await setupEditor(
                unformat(`
                    <table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1[]L2</div><div class="o-paragraph">P2L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table>
                `)
            );
            await simulateArrowKeyPress(editor, "ArrowUp");
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1[]L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
        });
        test("should reach cell below when pressing down from text's last line", async () => {
            const { el } = await setupEditor(
                unformat(`
                    <table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2[]L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table>
                `)
            );
            const events = await press("ArrowDown");
            expect(events[0].defaultPrevented).toBe(true);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>[]C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
        });
        test("should allow default text navigation when pressing down from text's non-last line", async () => {
            const { el, editor } = await setupEditor(
                unformat(`
                    <table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2[]L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table>
                `)
            );
            await simulateArrowKeyPress(editor, "ArrowDown");
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2[]L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
        });
        test("should reach begin of cell when pressing Ctrl+ArrowUp", async () => {
            const { el, editor } = await setupEditor(
                unformat(`
                    <table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2[]L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table>
                `)
            );
            await simulateArrowKeyPress(editor, ["Control", "ArrowUp"]);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        []<div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
        });
        test("should reach end of cell when pressing Ctrl+ArrowDown", async () => {
            const { el, editor } = await setupEditor(
                unformat(`
                    <table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2[]L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table>
                `)
            );
            await simulateArrowKeyPress(editor, ["Control", "ArrowDown"]);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>[]
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
        });
    });
    describe("select", () => {
        test("should select current cell when pressing shift+up from text's first line", async () => {
            const { el, editor } = await setupEditor(
                unformat(`
                    <table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1[]L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table>
                `)
            );
            await simulateArrowKeyPress(editor, ["Shift", "ArrowUp"]);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table class="o_selected_table"><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td class="o_selected_td">
                        [<div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>]
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
        });
        test("should allow default text selection when pressing shift+up from text's second line", async () => {
            const { el, editor } = await setupEditor(
                unformat(`
                    <table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1[]L2</div><div class="o-paragraph">P2L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table>
                `)
            );
            await simulateArrowKeyPress(editor, ["Shift", "ArrowUp"]);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1]L1<br>P1[L2</div><div class="o-paragraph">P2L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
        });
        test("should select current cell when pressing shift+down from text's last line", async () => {
            const { el, editor } = await setupEditor(
                unformat(`
                    <table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2[]L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table>
                `)
            );
            await simulateArrowKeyPress(editor, ["Shift", "ArrowDown"]);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table class="o_selected_table"><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td class="o_selected_td">
                        [<div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>]
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
        });
        test("should allow default text selection when pressing shift+down from text's non-last line", async () => {
            const { el, editor } = await setupEditor(
                unformat(`
                    <table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2[]L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table>
                `)
            );
            await simulateArrowKeyPress(editor, ["Shift", "ArrowDown"]);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2[L1<br>P2]L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
        });
        test("should select whole cell when pressing Ctrl+Shift+ArrowUp", async () => {
            const { el, editor } = await setupEditor(
                unformat(`
                    <table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2[]L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table>
                `)
            );
            await simulateArrowKeyPress(editor, ["Control", "Shift", "ArrowUp"]);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table class="o_selected_table"><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td class="o_selected_td">
                        [<div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>]
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
        });
        test("should select whole cell when pressing Ctrl+Shift+ArrowDown", async () => {
            const { el, editor } = await setupEditor(
                unformat(`
                    <table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2[]L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table>
                `)
            );
            await simulateArrowKeyPress(editor, ["Control", "Shift", "ArrowDown"]);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table class="o_selected_table"><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td class="o_selected_td">
                        [<div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>]
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
        });
    });
    describe("select then move", () => {
        test("should move from reached selection (upwards)", async () => {
            const { el } = await setupEditor(
                unformat(`
                    <table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1[]L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table>
                `)
            );
            await keyDown("Shift");
            let events = await press("ArrowUp");
            expect(events[0].defaultPrevented).toBe(true);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table class="o_selected_table"><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td class="o_selected_td">
                        [<div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>]
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
            events = await press("ArrowUp");
            await keyUp("Shift");
            await tick();
            expect(events[0].defaultPrevented).toBe(true);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table class="o_selected_table"><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td class="o_selected_td">C2]</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td class="o_selected_td">
                        <div class="o-paragraph">[P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
            events = await press("ArrowUp");
            await tick();
            expect(events[0].defaultPrevented).toBe(true);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1[]</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
        });
        test("should move from reached selection (downwards)", async () => {
            const { el } = await setupEditor(
                unformat(`
                    <table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2[]L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table>
                `)
            );
            await keyDown("Shift");
            let events = await press("ArrowDown");
            expect(events[0].defaultPrevented).toBe(true);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table class="o_selected_table"><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td class="o_selected_td">
                        [<div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>]
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
            events = await press("ArrowDown");
            await keyUp("Shift");
            await tick();
            expect(events[0].defaultPrevented).toBe(true);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table class="o_selected_table"><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td class="o_selected_td">
                        <div class="o-paragraph">[P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td class="o_selected_td">]C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
            events = await press("ArrowDown");
            await tick();
            expect(events[0].defaultPrevented).toBe(true);
            expect(getContent(el)).toBe(
                unformat(`
                    <p data-selection-placeholder=""><br></p>
                    <div class="o_table_wrapper"><table><tbody>
                    <tr><td>A1</td><td>B1</td><td>C1</td><td>D1</td><td>E1</td></tr>
                    <tr><td>A2</td><td>B2</td><td>C2</td><td>D2</td><td>E2</td></tr>
                    <tr><td>A3</td><td>B3</td><td>
                        <div class="o-paragraph">P1L1<br>P1L2</div><div class="o-paragraph">P2L1<br>P2L2</div>
                    </td><td>D3</td><td>E3</td></tr>
                    <tr><td>A4</td><td>B4</td><td>C4</td><td>D4</td><td>E4</td></tr>
                    <tr><td>A5</td><td>B5</td><td>[]C5</td><td>D5</td><td>E5</td></tr>
                    </tbody></table></div>
                    <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                `)
            );
        });
    });
});
