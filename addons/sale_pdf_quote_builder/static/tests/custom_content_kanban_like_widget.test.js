import { startServer } from "@mail/../tests/mail_test_helpers";
import { expect, test } from "@odoo/hoot";
import { defineSaleModels } from "@sale/../tests/sale_test_helpers";
import {
    clickSave,
    contains,
    defineModels,
    models,
    mountView,
    onRpc,
    serverState,
} from "@web/../tests/web_test_helpers";

class ProductDocument extends models.ServerModel {
    _name = "product.document";
}

defineSaleModels();
defineModels({ ProductDocument });

test("select a product document of a lines on and off the loaded page", async () => {
    const pyEnv = await startServer();
    const docId = pyEnv["product.document"].create({ name: "Test Document" });
    const soId = pyEnv["sale.order"].create({ partner_id: serverState.partnerId });
    const lineIds = pyEnv["sale.order.line"].create([
        { order_id: soId, name: "Line 1" },
        { order_id: soId, name: "Line 2" },
    ]);
    // The quote builder lists the documents of every line, including those on other pages.
    onRpc("sale.order", "get_update_included_pdf_params", () => ({
        headers: { name: "Header", files: [] },
        lines: lineIds.map((lineId, i) => ({
            name: `Product > Line ${i + 1}`,
            id: lineId,
            files: [{ id: docId, name: "Test Document", is_selected: false, custom_form_fields: [] }],
        })),
        footers: { name: "Footer", files: [] },
    }));
    onRpc("sale.order", "web_save", ({ args }) => {
        expect.step(args[1].order_line);
    });
    // Set the page limit to 1 to make pagination easy
    await mountView({
        type: "form",
        resModel: "sale.order",
        resId: soId,
        arch: `<form>
                    <field name="order_line">
                        <list limit="1">
                            <field name="name"/>
                            <field name="product_document_ids" column_invisible="1"/>
                        </list>
                    </field>
                    <field name="customizable_pdf_form_fields" invisible="1"/>
                    <widget name="customContentKanbanLikeWidget"/>
                </form>`,
    });
    // Line 2 is on the second page, so it isn't loaded.
    expect(".o_data_row").toHaveCount(1);
    expect(".o_data_row").toHaveText("Line 1");

    await contains("h3:contains(Line 1) ~ label:contains(Test Document)").click();
    await contains("h3:contains(Line 2) ~ label:contains(Test Document)").click();
    await clickSave();
    expect.verifySteps([
        lineIds.map((lineId) => [1, lineId, { product_document_ids: [[4, docId]] }]),
    ]);
});
