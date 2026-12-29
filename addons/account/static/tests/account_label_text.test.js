import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { expect, test } from "@odoo/hoot";
import { animationFrame, press, runAllTimers } from "@odoo/hoot-dom";
import {
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";

class ProductProduct extends models.Model {
    _name = "product.product";

    name = fields.Char();
    purchase_ok = fields.Boolean();

    _records = [{ id: 1, name: "Office Desk", purchase_ok: true }];
}

class MoveLine extends models.Model {
    _name = "move_line";

    label = fields.Text();
    product_id = fields.Many2one({ relation: "product.product" });
    display_type = fields.Selection({
        default: "product",
        selection: [
            ["product", "Product"],
            ["line_note", "Note"],
        ],
    });

    _records = [{ id: 1, label: "", display_type: "product" }];
}

class Move extends models.Model {
    line_ids = fields.One2many({ relation: "move_line" });

    _records = [{ id: 1, line_ids: [1] }];
}

defineModels([Move, MoveLine, ProductProduct]);
defineMailModels();

test.tags("desktop");
test("type a free-text invoice line label, then pick a product from it", async () => {
    const search = Promise.withResolvers();
    onRpc("product.product", "web_name_search", () => search.promise);
    await mountView({
        type: "form",
        resModel: "move",
        resId: 1,
        arch: `
            <form>
                <field name="line_ids">
                    <list editable="bottom">
                        <field name="display_type" column_invisible="1"/>
                        <field name="product_id" column_invisible="1"/>
                        <field name="label" widget="account_label_text"/>
                    </list>
                </field>
            </form>
        `,
    });
    await contains(".o_data_cell[name=label]").click();
    await contains(".o_data_cell[name=label] textarea").edit("Consulting fee", { confirm: false });
    await runAllTimers();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0, {
        message: "no menu while the products are loading",
    });

    search.resolve();
    await animationFrame();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0, {
        message: "no menu when no product matches",
    });

    await press("Enter");
    expect(".o_data_cell[name=label] textarea").toHaveValue("Consulting fee\n", {
        message: "Enter adds a line to the label",
    });

    await contains(".o_data_cell[name=label] textarea").edit("Desk", { confirm: false });
    await runAllTimers();
    expect(".o-autocomplete--dropdown-menu .o-autocomplete--dropdown-item:eq(0)").toHaveText(
        "Office Desk"
    );

    await press("Enter");
    await animationFrame();
    expect(".o-autocomplete--dropdown-menu").toHaveCount(0);
    expect(".o_data_cell[name=label] button[name=internal_link]").toHaveCount(1, {
        message: "Enter picks the suggested product",
    });
});
