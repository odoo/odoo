import { expect, test } from "@odoo/hoot";
import { setupAndMountPosApp } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import {
    renderReceipt,
    expectTicketData,
    normalizeText,
} from "@point_of_sale/../tests/unit/receipt_utils";

definePosModels();

test("receipt prints each deposit under its own line", async () => {
    const store = await setupAndMountPosApp({ use_pricelist: false, module_pos_deposit: true });
    const template = (id) => store.models["product.template"].get(id);
    const comboItem = (id) => store.models["product.combo.item"].get(id);
    await store.addLineToCurrentOrder({ product_tmpl_id: template(5) });
    await store.addLineToCurrentOrder({
        product_tmpl_id: template(7),
        payload: [
            [
                { combo_item_id: comboItem(1), qty: 1 },
                { combo_item_id: comboItem(4), qty: 1 },
            ],
            [],
        ],
    });

    const { ticket } = renderReceipt(store, store.getOrder());

    expectTicketData(ticket, {
        orderlines: [
            { name: "TEST" },
            { name: "Deposit", quantity: "1", line_price: "+ $ 1.00" },
            { name: "Product combo" },
            { name: "Deposit", line_price: "+ $" },
            { name: "Deposit", line_price: "+ $" },
        ],
    });
    // Combo choices are printed as text rows under their combo
    const choiceLines = [...ticket.querySelectorAll("tr[name='combo-choice-line']")];
    expect(choiceLines.map((row) => normalizeText(row.textContent))).toEqual([
        "1 Wood chair",
        "1 Steel desk",
    ]);
    // The deposit of a combo choice is printed right under that choice
    const choiceDeposits = [...ticket.querySelectorAll("tr[name='combo-choice-deposit-line']")];
    expect(choiceDeposits).toHaveLength(1);
    expect(choiceDeposits[0].previousElementSibling).toBe(choiceLines[0]);
});
