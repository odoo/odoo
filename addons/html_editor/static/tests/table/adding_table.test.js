import { describe, expect, queryAllTexts, test } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-mock";
import { setupEditor } from "../_helpers/editor";
import { getContent } from "../_helpers/selection";
import { insertText } from "../_helpers/user_actions";
import { unformat } from "../_helpers/format";
import { click, press, waitFor, queryOne } from "@odoo/hoot-dom";
import { expectElementCount } from "../_helpers/ui_expectations";
import { findInSelection } from "@html_editor/utils/selection";

function expectContentToBe(el, html) {
    expect(getContent(el)).toBe(unformat(html));
}

test.tags("desktop");
test("can add a table using the powerbox and keyboard", async () => {
    const { el, editor } = await setupEditor("<p>a[]</p>");
    await expectElementCount(".o-we-powerbox", 0);
    expectContentToBe(el, `<p>a[]</p>`);

    // open powerbox
    await insertText(editor, "/");
    await waitFor(".o-we-powerbox");
    await expectElementCount(".o-we-tablepicker", 0);

    // filter to get table command in first position
    await insertText(editor, "table");
    await animationFrame();

    // press enter to open tablepicker
    await press("Enter");
    await waitFor(".o-we-tablepicker");
    await expectElementCount(".o-we-powerbox", 0);

    // press enter to validate current dimension (3x3)
    await press("Enter");
    await animationFrame();
    await expectElementCount(".o-we-powerbox", 0);
    await expectElementCount(".o-we-tablepicker", 0);
    expectContentToBe(
        el,
        `<p>a</p>
        <div class="o_table_wrapper"><table class="table table-bordered o_table">
            <tbody>
                <tr>
                    <td><p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p></td>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                </tr>
                <tr>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                </tr>
                <tr>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                </tr>
            </tbody>
        </table></div>
        <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
    );
});

test.tags("mobile");
test("can add a table using the powerbox and keyboard (mobile)", async () => {
    const { el, editor } = await setupEditor("<p>a[]</p>");
    await expectElementCount(".o-we-powerbox", 0);
    expectContentToBe(el, `<p>a[]</p>`);

    // open powerbox
    await insertText(editor, "/");
    await waitFor(".o-we-powerbox");
    await expectElementCount(".o-we-tablesizepopover", 0);

    // filter to get table command in first position
    await insertText(editor, "table");
    await animationFrame();

    // press enter to open tablepicker
    await press("Enter");
    await waitFor(".o-we-tablesizepopover");
    await expectElementCount(".o-we-powerbox", 0);

    // press enter to validate current dimension (3x3)
    await press("Enter");
    await animationFrame();
    await expectElementCount(".o-we-powerbox", 0);
    await expectElementCount(".o-we-tablesizepopover", 0);
    expectContentToBe(
        el,
        `<p>a</p>
        <div class="o_table_wrapper"><table class="table table-bordered o_table">
            <tbody>
                <tr>
                    <td><p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p></td>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                </tr>
                <tr>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                </tr>
                <tr>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                </tr>
            </tbody>
        </table></div>
        <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
    );
});

test.tags("mobile");
test("can add a table using the powerbox and apply (mobile)", async () => {
    const { el, editor } = await setupEditor("<p>a[]</p>");
    await expectElementCount(".o-we-powerbox", 0);
    expectContentToBe(el, `<p>a[]</p>`);

    // open powerbox
    await insertText(editor, "/");
    await waitFor(".o-we-powerbox");
    await expectElementCount(".o-we-tablesizepopover", 0);

    // filter to get table command in first position
    await insertText(editor, "table");
    await animationFrame();

    // press enter to open tablepicker
    await press("Enter");
    await waitFor(".o-we-tablesizepopover");
    await expectElementCount(".o-we-powerbox", 0);

    // click apply to validate current dimension (3x3)
    await click(".o-we-tablesizepopover .btn-primary");
    await animationFrame();
    await expectElementCount(".o-we-powerbox", 0);
    await expectElementCount(".o-we-tablesizepopover", 0);
    expectContentToBe(
        el,
        `<p>a</p>
        <div class="o_table_wrapper"><table class="table table-bordered o_table">
            <tbody>
                <tr>
                    <td><p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p></td>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                </tr>
                <tr>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                </tr>
                <tr>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                    <td><p><br></p></td>
                </tr>
            </tbody>
        </table></div>
        <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>`
    );
});

test.tags("desktop");
test("can close table picker with escape", async () => {
    const { el, editor } = await setupEditor("<p>a[]</p>");
    await insertText(editor, "/");
    await waitFor(".o-we-powerbox");
    await insertText(editor, "table");
    expectContentToBe(el, "<p>a/table[]</p>");
    await animationFrame();
    await press("Enter");
    await expectElementCount(".o-we-tablepicker", 1);
    expectContentToBe(el, "<p>a[]</p>");
    await press("escape");
    await animationFrame();
    await expectElementCount(".o-we-tablepicker", 0);
});

test.tags("mobile");
test("can close table picker with escape (mobile)", async () => {
    const { el, editor } = await setupEditor("<p>a[]</p>");
    await insertText(editor, "/");
    await waitFor(".o-we-powerbox");
    await insertText(editor, "table");
    expectContentToBe(el, "<p>a/table[]</p>");
    await animationFrame();
    await press("Enter");
    await expectElementCount(".o-we-tablesizepopover", 1);
    await press("escape");
    await animationFrame();
    expectContentToBe(el, "<p>a[]</p>");
    await expectElementCount(".o-we-tablesizepopover", 0);
});

test.tags("mobile");
test("can close table picker with discard (mobile)", async () => {
    const { el, editor } = await setupEditor("<p>a[]</p>");
    await insertText(editor, "/");
    await waitFor(".o-we-powerbox");
    await insertText(editor, "table");
    expectContentToBe(el, "<p>a/table[]</p>");
    await animationFrame();
    await press("Enter");
    await expectElementCount(".o-we-tablesizepopover", 1);
    await click(".o-we-tablesizepopover .btn-secondary");
    await animationFrame();
    expectContentToBe(el, "<p>a[]</p>");
    await expectElementCount(".o-we-tablesizepopover", 0);
});

test.tags("iframe", "desktop");
test("in iframe, can add a table using the powerbox and keyboard", async () => {
    const { el, editor } = await setupEditor("<p>a[]</p>", {
        props: { iframe: true },
    });
    await expectElementCount(".o-we-powerbox", 0);
    expect(getContent(el)).toBe(`<p>a[]</p>`);
    expect(":iframe .o_table").toHaveCount(0);

    // open powerbox
    await insertText(editor, "/");
    await waitFor(".o-we-powerbox");
    await expectElementCount(".o-we-tablepicker", 0);

    // filter to get table command in first position
    await insertText(editor, "table");
    await animationFrame();

    // press enter to open tablepicker
    await press("Enter");
    await waitFor(".o-we-tablepicker");
    await expectElementCount(".o-we-powerbox", 0);

    // press enter to validate current dimension (3x3)
    await press("Enter");
    await animationFrame();
    await expectElementCount(".o-we-powerbox", 0);
    await expectElementCount(".o-we-tablepicker", 0);
    expect(":iframe .o_table").toHaveCount(1);
});

test.tags("desktop");
test("Expand columns in the correct direction in 'rtl'", async () => {
    const { editor } = await setupEditor("<p>a[]</p>", {
        config: {
            direction: "rtl",
        },
    });
    await insertText(editor, "/table");
    await press("Enter");
    await waitFor(".o-we-tablepicker");

    // Initially we have 3 columns
    const tablePickerOverlay = queryOne(".overlay");
    expect(tablePickerOverlay).toHaveStyle({ right: /px$/ });
    const right = tablePickerOverlay.style.right;
    const width3Columns = tablePickerOverlay.getBoundingClientRect().width;
    expect(".o-we-cell.active").toHaveCount(9);

    // Add one column -> we have 4 columns
    await press("ArrowLeft");
    await animationFrame();
    expect(tablePickerOverlay.getBoundingClientRect().width).toBeGreaterThan(width3Columns);
    expect(tablePickerOverlay).toHaveStyle({ right });
    expect(".o-we-cell.active").toHaveCount(12);

    // Remove one column -> we have 3 columns
    await press("ArrowRight");
    await animationFrame();
    expect(".o-we-cell.active").toHaveCount(9);
    expect(tablePickerOverlay).toHaveStyle({ right });

    // Remove one column -> we have 2 columns
    await press("ArrowRight");
    await animationFrame();
    expect(tablePickerOverlay.getBoundingClientRect().width).toBeLessThan(width3Columns);
    expect(tablePickerOverlay).toHaveStyle({ right });
    expect(".o-we-cell.active").toHaveCount(6);
});

test.tags("desktop");
test("add table inside empty list", async () => {
    const { el, editor } = await setupEditor("<ul><li>[]<br></li></ul>");

    // open powerbox
    await insertText(editor, "/");
    await waitFor(".o-we-powerbox");
    await expectElementCount(".o-we-tablepicker", 0);

    // filter to get table command in first position
    await insertText(editor, "table");
    await animationFrame();

    // press enter to open tablepicker
    await press("Enter");
    await waitFor(".o-we-tablepicker");
    await expectElementCount(".o-we-powerbox", 0);

    // press enter to validate current dimension (3x3)
    await press("Enter");
    await animationFrame();
    await expectElementCount(".o-we-powerbox", 0);
    await expectElementCount(".o-we-tablepicker", 0);
    expectContentToBe(
        el,
        `<ul>
            <li>
                <p data-selection-placeholder=""><br></p>
                <div class="o_table_wrapper"><table class="table table-bordered o_table">
                    <tbody>
                        <tr>
                            <td><p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p></td>
                            <td><p><br></p></td>
                            <td><p><br></p></td>
                        </tr>
                        <tr>
                            <td><p><br></p></td>
                            <td><p><br></p></td>
                            <td><p><br></p></td>
                        </tr>
                        <tr>
                            <td><p><br></p></td>
                            <td><p><br></p></td>
                            <td><p><br></p></td>
                        </tr>
                    </tbody>
                </table></div>
                <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
            </li>
        </ul>`
    );
});

test.tags("desktop");
test("add table inside non-empty list", async () => {
    const { el, editor } = await setupEditor("<ul><li>abc[]</li></ul>");

    // open powerbox
    await insertText(editor, "/");
    await waitFor(".o-we-powerbox");
    await expectElementCount(".o-we-tablepicker", 0);

    // filter to get table command in first position
    await insertText(editor, "table");
    await animationFrame();

    // press enter to open tablepicker
    await press("Enter");
    await waitFor(".o-we-tablepicker");
    await expectElementCount(".o-we-powerbox", 0);

    // press enter to validate current dimension (3x3)
    await press("Enter");
    await animationFrame();
    await expectElementCount(".o-we-powerbox", 0);
    await expectElementCount(".o-we-tablepicker", 0);
    expectContentToBe(
        el,
        `<ul>
            <li>
                <p>abc</p>
                <div class="o_table_wrapper"><table class="table table-bordered o_table">
                    <tbody>
                        <tr>
                            <td><p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p></td>
                            <td><p><br></p></td>
                            <td><p><br></p></td>
                        </tr>
                        <tr>
                            <td><p><br></p></td>
                            <td><p><br></p></td>
                            <td><p><br></p></td>
                        </tr>
                        <tr>
                            <td><p><br></p></td>
                            <td><p><br></p></td>
                            <td><p><br></p></td>
                        </tr>
                    </tbody>
                </table></div>
                <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
            </li>
        </ul>`
    );
});

test.tags("desktop");
test("should close the table picker when any key except arrow keys pressed", async () => {
    const { el, editor } = await setupEditor("<p>a[]</p>");
    await insertText(editor, "/");
    await waitFor(".o-we-powerbox");
    await insertText(editor, "table");
    expectContentToBe(el, "<p>a/table[]</p>");
    await animationFrame();
    await press("Enter");
    await expectElementCount(".o-we-tablepicker", 1);
    expectContentToBe(el, "<p>a[]</p>");
    await insertText(editor, "b");
    await animationFrame();
    await expectElementCount(".o-we-tablepicker", 0);
    expectContentToBe(el, "<p>ab[]</p>");
    await insertText(editor, "/");
    await waitFor(".o-we-powerbox");
    await insertText(editor, "table");
    expectContentToBe(el, "<p>ab/table[]</p>");
    await animationFrame();
    await press("Enter");
    await expectElementCount(".o-we-tablepicker", 1);
    expectContentToBe(el, "<p>ab[]</p>");
    await insertText(editor, "/");
    await animationFrame();
    await expectElementCount(".o-we-tablepicker", 0);
});

test.tags("desktop");
test("should not navigate table cells when table picker is open", async () => {
    const { el, editor } = await setupEditor(
        unformat(`
            <table class="table table-bordered o_table">
                <tbody>
                    <tr>
                        <td><p><br></p></td>
                    </tr>
                    <tr>
                        <td><p><br></p></td>
                    </tr>
                    <tr>
                        <td><p>[]<br></p></td>
                    </tr>
                </tbody>
            </table>
        `)
    );
    // open powerbox
    await insertText(editor, "/");
    await waitFor(".o-we-powerbox");

    // filter to get table command in first position
    await insertText(editor, "table");
    await animationFrame();

    // press enter to open tablepicker
    await press("Enter");
    await waitFor(".o-we-tablepicker");

    // navigate to 1x3
    press("ArrowUp");
    await animationFrame();
    press("ArrowUp");
    await animationFrame();
    press("Enter");
    await animationFrame();
    expectContentToBe(
        el,
        `
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table">
                <tbody>
                    <tr>
                        <td><p><br></p></td>
                    </tr>
                    <tr>
                        <td><p><br></p></td>
                    </tr>
                    <tr>
                        <td>
                            <p data-selection-placeholder=""><br></p>
                            <table class="table table-bordered o_table">
                                <tbody>
                                    <tr>
                                        <td><p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p></td>
                                        <td><p><br></p></td>
                                        <td><p><br></p></td>
                                    </tr>
                                </tbody>
                            </table>
                            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
                        </td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
        `
    );
});

test.tags("desktop");
test("should not navigate table cells when powerbox is open", async () => {
    const { el, editor } = await setupEditor(
        unformat(`
            <table class="table table-bordered o_table">
                <tbody>
                    <tr>
                        <td><p><br></p></td>
                    </tr>
                    <tr>
                        <td><p>test[]</p></td>
                    </tr>
                    <tr>
                        <td><p><br></p></td>
                    </tr>
                </tbody>
            </table>
        `)
    );

    // Open powerbox
    await insertText(editor, "/");
    await waitFor(".o-we-powerbox");

    // Cursor is in second td.
    const secondTd = el.querySelectorAll("td")[1];

    // Selection starts in first cell
    let selectedTd = findInSelection(editor.shared.selection.getEditableSelection(), "td");
    expect(selectedTd).toBe(secondTd);

    // ArrowUp should not navigate table cells
    press("ArrowUp");
    await animationFrame();

    selectedTd = findInSelection(editor.shared.selection.getEditableSelection(), "td");
    expect(selectedTd).toBe(secondTd);

    // ArrowDown should not navigate table cells
    press("ArrowDown");
    await animationFrame();

    selectedTd = findInSelection(editor.shared.selection.getEditableSelection(), "td");
    expect(selectedTd).toBe(secondTd);

    // Enter applies the powerbox command in the same cell
    press("Enter");
    await animationFrame();

    expectContentToBe(
        el,
        `
            <p data-selection-placeholder=""><br></p>
            <div class="o_table_wrapper"><table class="table table-bordered o_table">
                <tbody>
                    <tr>
                        <td><p><br></p></td>
                        </tr>
                    <tr>
                        <td><h1>test[]</h1></td>
                    </tr>
                    <tr>
                        <td><p><br></p></td>
                    </tr>
                </tbody>
            </table></div>
            <p data-selection-placeholder="" style="margin: -9px 0px 8px;"><br></p>
        `
    );
});

describe.tags("desktop");
describe("availability", () => {
    test("table should be available from span inside editable", async () => {
        const { editor } = await setupEditor("<p><span>ab[]</span></p>");
        await insertText(editor, "/table");
        await animationFrame();
        expect(queryAllTexts(".o-we-command-name")).toInclude("Table");
    });
    test("table should not be available from span which is the root of editable", async () => {
        const { editor } = await setupEditor(
            '<div contenteditable="false"><p><span contenteditable="true">ab[]</span></p></div>'
        );
        await insertText(editor, "/table");
        await animationFrame();
        expect(queryAllTexts(".o-we-command-name")).not.toInclude("Table");
    });
    test("table should not be available from p which is the root of editable", async () => {
        const { editor } = await setupEditor(
            '<div contenteditable="false"><p contenteditable="true">ab[]</p></div>'
        );
        await insertText(editor, "/table");
        await animationFrame();
        expect(queryAllTexts(".o-we-command-name")).not.toInclude("Table");
    });
    test("table should be available from div which is the root of editable", async () => {
        const { editor } = await setupEditor(
            '<div contenteditable="false"><div contenteditable="true">ab[]</div></div>'
        );
        await insertText(editor, "/table");
        await animationFrame();
        expect(queryAllTexts(".o-we-command-name")).toInclude("Table");
    });
});
