import { describe, expect, test } from "@odoo/hoot";
import { queryAll, queryFirst, waitFor } from "@odoo/hoot-dom";
import { mailModels } from "@mail/../tests/mail_test_helpers";
import {
    clickSave,
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");

class MrpBom extends models.Model {
    name = fields.Char();
    bom_line_ids = fields.One2many({ relation: "mrp.bom.line", relation_field: "bom_id" });
    stock_section_display_ids = fields.One2many({
        relation: "stock.section.display",
        relation_field: "bom_id",
    });

    _records = [
        { id: 1, name: "BoM", bom_line_ids: [1, 2, 3, 4], stock_section_display_ids: [1, 2] },
    ];
}

// sections and lines share the same sequences
class MrpBomLine extends models.Model {
    name = fields.Char();
    sequence = fields.Integer();
    bom_id = fields.Many2one({ relation: "mrp.bom" });
    product_qty = fields.Float();
    uom = fields.Char();

    get_product_qty_field() {
        return "product_qty";
    }

    _records = [
        { id: 1, name: "L1", sequence: 1, bom_id: 1 },
        { id: 2, name: "L2", sequence: 3, bom_id: 1 },
        { id: 3, name: "L3", sequence: 4, bom_id: 1 },
        { id: 4, name: "L4", sequence: 6, bom_id: 1 },
    ];
}

class StockSectionDisplay extends models.Model {
    _name = "stock.section.display";

    name = fields.Char();
    sequence = fields.Integer();
    section_qty = fields.Float();
    bom_id = fields.Many2one({ relation: "mrp.bom" });

    has_access() {
        return true;
    }

    _records = [
        { id: 1, name: "S1", sequence: 2, section_qty: 2.5, bom_id: 1 },
        { id: 2, name: "S2", sequence: 5, section_qty: 1, bom_id: 1 },
    ];
}

class StockSectionTemplate extends models.Model {
    _name = "stock.section.template";

    name = fields.Char();

    has_access() {
        return true;
    }
}

defineModels({ ...mailModels, MrpBom, MrpBomLine, StockSectionDisplay, StockSectionTemplate });

const arch = /* xml */ `
    <form>
        <field name="stock_section_display_ids" class="d-none">
            <list>
                <field name="sequence"/>
                <field name="name"/>
                <field name="section_qty"/>
            </list>
        </field>
        <field name="bom_line_ids" widget="stock_section_one2many" options="{'sections_field': 'stock_section_display_ids'}">
            <list editable="bottom">
                <field name="sequence" widget="handle"/>
                <field name="name"/>
                <field name="product_qty"/>
                <field name="uom"/>
            </list>
        </field>
    </form>`;

/**
 * Records the x2many commands sent on save: the lines, then the sections.
 */
function stepSavedCommands() {
    onRpc("web_save", ({ args }) => {
        expect.step(args[1].bom_line_ids);
        expect.step(args[1].stock_section_display_ids);
    });
}

/**
 * @returns {string[]} the rows of the components list, in display order: "§ <name>" for a
 *  section, the name of the line otherwise
 */
function getDisplayedRows() {
    return queryAll(".o_field_stock_section_one2many tbody tr").flatMap((row) => {
        if (row.matches(".o_stock_section_row")) {
            const nameField = row.querySelector(".o_stock_section_name");
            const name = nameField.querySelector("input")?.value ?? nameField.textContent;
            return [`§ ${name}`];
        }
        if (row.matches(".o_data_row")) {
            return [row.querySelector("[name=name]").textContent];
        }
        return [];
    });
}

/**
 * @param {string} name name of a line or "§ <name>" for a section
 * @returns {string} selector of the handle of the row
 */
function handleOf(name) {
    const index = getDisplayedRows().indexOf(name);
    return `.o_field_stock_section_one2many tbody tr:eq(${index}) .o_handle_cell`;
}

/**
 * @param {string} name name of a line or "§ <name>" for a section
 * @returns {HTMLElement} the row
 */
function rowOf(name) {
    const index = getDisplayedRows().indexOf(name);
    return queryFirst(`.o_field_stock_section_one2many tbody tr:eq(${index})`);
}

test("sections and lines displayed by sequence", async () => {
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });
    expect(getDisplayedRows()).toEqual(["L1", "§ S1", "L2", "L3", "§ S2", "L4"]);
    expect(".o_stock_section_row").toHaveClass("o_row_draggable");
    expect(".o_stock_section_row").not.toHaveClass("o_data_row");
    expect(".o_stock_section_row .o_handle_cell").toHaveCount(2);
    // handle | name | section_qty | other columns | actions column (with the menu)
    expect(queryAll(".o_stock_section_row:eq(0) td").map((td) => td.colSpan)).toEqual([1, 1, 1, 1, 1]);
    expect(".o_stock_section_row:eq(0) td:eq(1) input").toHaveValue("S1");
    expect(".o_stock_section_row:eq(0) td:eq(2) input").toHaveValue("2.50");
    expect(".o_stock_section_row:eq(0) td:eq(2)").toHaveClass("o_list_number");
    expect(".o_stock_section_row:eq(0) td:eq(3)").toHaveText("");
    expect(".o_stock_section_row:eq(0) td:eq(4) button[data-icon=more_vert]").toHaveCount(1);
});

test("a section is displayed before the lines of the same sequence", async () => {
    MrpBomLine._records[1].sequence = 2; // L2, same sequence as S1
    StockSectionDisplay._records[1].sequence = 6; // S2, same sequence as L4
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });
    expect(getDisplayedRows()).toEqual(["L1", "§ S1", "L2", "L3", "§ S2", "L4"]);
});

test("edit the name and the quantity of a section", async () => {
    onRpc("web_save", ({ args }) => {
        expect.step(args[1].stock_section_display_ids);
    });
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });

    await contains(".o_stock_section_row:eq(0) .o_stock_section_name input").edit("Frame");
    await contains(".o_stock_section_row:eq(0) .o_stock_section_qty input").edit("3");
    expect(".o_stock_section_row:eq(0) .o_stock_section_qty input").toHaveValue("3.00");
    expect(getDisplayedRows()).toEqual(["L1", "§ Frame", "L2", "L3", "§ S2", "L4"]);

    await clickSave();
    expect.verifySteps([[[1, 1, { name: "Frame", section_qty: 3 }]]]);
});

test("edit the quantity of a section: its lines follow", async () => {
    stepSavedCommands();
    MrpBomLine._records[0].product_qty = 3; // L1, without section
    MrpBomLine._records[1].product_qty = 2; // L2, in S1
    MrpBomLine._records[2].product_qty = 1; // L3, in S1
    MrpBomLine._records[3].product_qty = 4; // L4, in S2
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });

    // S1: 2.5 -> 5, its lines are doubled
    await contains(".o_stock_section_row:eq(0) .o_stock_section_qty input").edit("5");
    expect(queryAll(".o_data_row [name=product_qty]").map((cell) => cell.textContent)).toEqual([
        "3.00",
        "4.00",
        "2.00",
        "4.00",
    ]);

    await clickSave();
    expect.verifySteps([
        [
            [1, 2, { product_qty: 4 }],
            [1, 3, { product_qty: 2 }],
        ],
        [[1, 1, { section_qty: 5 }]],
    ]);
});

test("a negative quantity of a section is refused: its lines keep their quantities", async () => {
    MrpBomLine._records[1].product_qty = 2; // L2, in S1
    MrpBomLine._records[2].product_qty = 1; // L3, in S1
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });

    await contains(".o_stock_section_row:eq(0) .o_stock_section_qty input").edit("-5");
    await waitFor(".o_notification:has(.bg-warning):contains(greater or equal to 0)");
    expect(".o_stock_section_row:eq(0) .o_stock_section_qty input").toHaveValue("2.50");
    expect(queryAll(".o_data_row [name=product_qty]").map((cell) => cell.textContent)).toEqual([
        "0.00",
        "2.00",
        "1.00",
        "0.00",
    ]);

    // the ratio is kept: the lines still follow a valid quantity
    await contains(".o_stock_section_row:eq(0) .o_stock_section_qty input").edit("5");
    expect(queryAll(".o_data_row [name=product_qty]").map((cell) => cell.textContent)).toEqual([
        "0.00",
        "4.00",
        "2.00",
        "0.00",
    ]);
});

test("add a section: its name is focused", async () => {
    onRpc("mrp.bom.line", "action_add_section", function ({ kwargs }) {
        expect.step(["action_add_section", kwargs.context.parent_id]);
        this.env["mrp.bom"].write([1], { stock_section_display_ids: [[0, 0, { sequence: 7 }]] });
        return false;
    });
    await mountView({
        type: "form",
        resModel: "mrp.bom",
        resId: 1,
        arch: arch.replace(
            '<list editable="bottom">',
            `<list editable="bottom">
                <control>
                    <create string="Add a line"/>
                    <button name="action_add_section" string="Add a Section" type="object" context="{'parent_id': parent.id}"/>
                </control>`
        ),
    });

    await contains(".o_field_x2many_list_row_add button:contains(Add a Section)").click();
    expect.verifySteps([["action_add_section", 1]]);
    await waitFor(".o_stock_section_row:eq(2) .o_stock_section_name input");
    expect(getDisplayedRows()).toEqual(["L1", "§ S1", "L2", "L3", "§ S2", "L4", "§ "]);
    expect(".o_stock_section_row:eq(2) .o_stock_section_name input").toBeFocused();
});

test("save a section as a template, after saving the document", async () => {
    onRpc("web_save", () => expect.step("web_save"));
    onRpc("stock.section.display", "action_save_as_template", ({ args }) => {
        expect.step(["action_save_as_template", args[0]]);
        return 1;
    });
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });

    await contains(".o_stock_section_row:eq(1) .o_stock_section_name input").edit("Wheels");
    await contains(".o_stock_section_row:eq(1) button[data-icon=more_vert]").click();
    await contains(".o-dropdown-item:contains(Save Section)").click();
    expect.verifySteps(["web_save", ["action_save_as_template", 2]]);
    await waitFor(".o_notification:has(.bg-success):contains(Section saved)");
});

test("the sections are readonly when the lines are", async () => {
    await mountView({
        type: "form",
        resModel: "mrp.bom",
        resId: 1,
        arch: arch.replace('widget="stock_section_one2many"', 'widget="stock_section_one2many" readonly="1"'),
    });
    expect(".o_stock_section_row input").toHaveCount(0);
    expect(".o_stock_section_row:eq(0) .o_stock_section_name").toHaveText("S1");
    expect(".o_stock_section_row:eq(0) .o_stock_section_qty").toHaveText("2.50");
});

test("add a line: at the end, in the last section", async () => {
    onRpc("web_save", ({ args }) => {
        const [[command, , { name, sequence }]] = args[1].bom_line_ids;
        expect.step([command, { name, sequence }]);
    });
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });

    await contains(".o_field_x2many_list_row_add button").click();
    expect(getDisplayedRows()).toEqual(["L1", "§ S1", "L2", "L3", "§ S2", "L4", ""]);

    await contains(".o_selected_row [name=name] input").edit("L5", { confirm: "blur" });
    await clickSave();
    expect(getDisplayedRows()).toEqual(["L1", "§ S1", "L2", "L3", "§ S2", "L4", "L5"]);
    expect.verifySteps([[0, { name: "L5", sequence: 7 }]]);
});

test("add a line: after the last section, even empty", async () => {
    MrpBom._records[0].stock_section_display_ids = [1, 2, 3];
    StockSectionDisplay._records.push({ id: 3, name: "S3", sequence: 10, bom_id: 1 });
    onRpc("web_save", ({ args }) => {
        const [[command, , { name, sequence }]] = args[1].bom_line_ids;
        expect.step([command, { name, sequence }]);
    });
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });
    expect(getDisplayedRows()).toEqual(["L1", "§ S1", "L2", "L3", "§ S2", "L4", "§ S3"]);

    await contains(".o_field_x2many_list_row_add button").click();
    expect(getDisplayedRows()).toEqual(["L1", "§ S1", "L2", "L3", "§ S2", "L4", "§ S3", ""]);

    // left untouched, the new line is abandoned
    await contains(".o_form_view").click();
    expect(getDisplayedRows()).toEqual(["L1", "§ S1", "L2", "L3", "§ S2", "L4", "§ S3"]);

    await contains(".o_field_x2many_list_row_add button").click();
    await contains(".o_selected_row [name=name] input").edit("L5", { confirm: "blur" });
    await clickSave();
    expect(getDisplayedRows()).toEqual(["L1", "§ S1", "L2", "L3", "§ S2", "L4", "§ S3", "L5"]);
    expect.verifySteps([[0, { name: "L5", sequence: 11 }]]);
});

test("add a line in a list without lines: after the sections", async () => {
    MrpBom._records[0].bom_line_ids = [];
    MrpBomLine._records = [];
    onRpc("web_save", ({ args }) => {
        const [[command, , { name, sequence }]] = args[1].bom_line_ids;
        expect.step([command, { name, sequence }]);
    });
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });
    expect(getDisplayedRows()).toEqual(["§ S1", "§ S2"]);

    await contains(".o_field_x2many_list_row_add button:contains(Add a line)").click();
    await contains(".o_selected_row [name=name] input").edit("L1", { confirm: "blur" });
    await clickSave();
    expect(getDisplayedRows()).toEqual(["§ S1", "§ S2", "L1"]);
    expect.verifySteps([[0, { name: "L1", sequence: 6 }]]);
});

test("the actions on the sections are hidden without the access rights", async () => {
    onRpc("has_access", () => false);
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });
    expect(getDisplayedRows()).toEqual(["L1", "§ S1", "L2", "L3", "§ S2", "L4"]);
    expect(".o_stock_section_row input").toHaveCount(0);
    expect(".o_stock_section_row .o_row_handle").toHaveCount(0);
    expect(".o_stock_section_row").not.toHaveClass("o_row_draggable");
    expect(".o_stock_section_row button[data-icon=more_vert]").toHaveCount(0);
    // the lines are still editable
    expect(".o_data_row .o_row_handle").toHaveCount(4);
    expect(".o_field_stock_section_one2many .o_field_x2many_list_row_add button:contains(Add a line)").toHaveCount(1);
});

test("save a section without the rights on the sections", async () => {
    onRpc("has_access", ({ model }) => model === "stock.section.template");
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });
    await contains(".o_stock_section_row:eq(0) button[data-icon=more_vert]").click();
    expect(queryAll(".o-dropdown-item").map((item) => item.textContent)).toEqual(["Save Section"]);
});

test("drag a line into another section", async () => {
    stepSavedCommands();
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });

    // dropped after L3: in S1, after L3
    await contains(handleOf("L1")).dragAndDrop(rowOf("L3"));
    expect(getDisplayedRows()).toEqual(["§ S1", "L2", "L3", "L1", "§ S2", "L4"]);

    await clickSave();
    // S1, L2 & L3 keep their sequence, the next rows are pushed after them
    expect.verifySteps([
        [
            [1, 1, { sequence: 5 }],
            [1, 4, { sequence: 7 }],
        ],
        [[1, 2, { sequence: 6 }]],
    ]);
});

test("drag a line right below a section row", async () => {
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });

    // dropped before L2, i.e. right after the section row of S1
    await contains(handleOf("L4")).dragAndDrop(rowOf("L2"));
    expect(getDisplayedRows()).toEqual(["L1", "§ S1", "L4", "L2", "L3", "§ S2"]);
});

test("drag a line out of the sections", async () => {
    stepSavedCommands();
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });

    // dropped before L1, the first line without section
    await contains(handleOf("L3")).dragAndDrop(rowOf("L1"));
    expect(getDisplayedRows()).toEqual(["L3", "L1", "§ S1", "L2", "§ S2", "L4"]);

    await clickSave();
    // L3 keeps its sequence, the next rows are pushed after it
    expect.verifySteps([
        [
            [1, 1, { sequence: 5 }],
            [1, 2, { sequence: 7 }],
            [1, 4, { sequence: 9 }],
        ],
        [
            [1, 1, { sequence: 6 }],
            [1, 2, { sequence: 8 }],
        ],
    ]);
});

test("drag a section: it takes the lines below it", async () => {
    stepSavedCommands();
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });

    // S2 dropped before L2, i.e. right after S1: L2 & L3 move from S1 to S2
    await contains(handleOf("§ S2")).dragAndDrop(rowOf("L2"));
    expect(getDisplayedRows()).toEqual(["L1", "§ S1", "§ S2", "L2", "L3", "L4"]);

    await clickSave();
    expect.verifySteps([
        [
            [1, 2, { sequence: 6 }],
            [1, 3, { sequence: 7 }],
            [1, 4, { sequence: 8 }],
        ],
        undefined, // S2 keeps its sequence
    ]);
});

test("drag a section above the lines without section", async () => {
    stepSavedCommands();
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });

    // S2 dropped before L1: L1 joins S2, L4 (formerly in S2) is now below S1
    await contains(handleOf("§ S2")).dragAndDrop(rowOf("L1"));
    expect(getDisplayedRows()).toEqual(["§ S2", "L1", "§ S1", "L2", "L3", "L4"]);

    await clickSave();
    expect.verifySteps([
        [
            [1, 1, { sequence: 6 }],
            [1, 2, { sequence: 8 }],
            [1, 3, { sequence: 9 }],
            [1, 4, { sequence: 10 }],
        ],
        [[1, 1, { sequence: 7 }]],
    ]);
});

test("drag a section below its lines: they leave the section", async () => {
    stepSavedCommands();
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });

    // S1 dropped after L4: L2 & L3 are above any section, S1 is empty
    await contains(handleOf("§ S1")).dragAndDrop(rowOf("L4"));
    expect(getDisplayedRows()).toEqual(["L1", "L2", "L3", "§ S2", "L4", "§ S1"]);

    await clickSave();
    expect.verifySteps([undefined, [[1, 1, { sequence: 7 }]]]);
});

test("move a section up and down from its dropdown", async () => {
    stepSavedCommands();
    await mountView({ type: "form", resModel: "mrp.bom", resId: 1, arch });

    await contains(".o_stock_section_row:eq(1) button[data-icon=more_vert]").click();
    await contains(".o-dropdown-item:contains(Move Up)").click();
    expect(getDisplayedRows()).toEqual(["L1", "§ S2", "L4", "§ S1", "L2", "L3"]);

    await contains(".o_stock_section_row:eq(0) button[data-icon=more_vert]").click();
    expect(".o-dropdown-item:contains(Move Up)").toHaveCount(0);
    await contains(".o-dropdown-item:contains(Move Down)").click();
    expect(getDisplayedRows()).toEqual(["L1", "§ S1", "L2", "L3", "§ S2", "L4"]);

    await clickSave();
    expect.verifySteps([
        [
            [1, 2, { sequence: 8 }],
            [1, 3, { sequence: 9 }],
            [1, 4, { sequence: 11 }],
        ],
        [
            [1, 1, { sequence: 7 }],
            [1, 2, { sequence: 10 }],
        ],
    ]);
});
