import { test, expect, describe } from "@odoo/hoot";
import { createMappedTaxes, setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";

definePosModels();

describe("saleDetails", () => {
    test("down payment details as array", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();

        const productDownPayment = store.models["product.template"].get(105);
        const line = await store.addLineToOrder(
            {
                product_tmpl_id: productDownPayment,
                down_payment_details: [
                    {
                        product_name: "Product 1",
                        product_uom_qty: 2,
                        total: 100,
                    },
                    {
                        product_name: "Product 2",
                        product_uom_qty: 1,
                        total: 50,
                    },
                ],
                qty: 1,
            },
            order
        );

        const saleDetails = line.saleDetails;
        expect(saleDetails).toEqual([
            {
                product_uom_qty: 2,
                product_name: "Product 1",
                total: "$\u00a0100.00",
            },
            {
                product_uom_qty: 1,
                product_name: "Product 2",
                total: "$\u00a050.00",
            },
        ]);
    });

    test("down payment details as stringified JSON", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();

        const productDownPayment = store.models["product.template"].get(105);
        const line = await store.addLineToOrder(
            {
                product_tmpl_id: productDownPayment,
                down_payment_details: JSON.stringify([
                    {
                        product_name: "Product 1",
                        product_uom_qty: 2,
                        total: 100,
                    },
                    {
                        product_name: "Product 2",
                        product_uom_qty: 1,
                        total: 50,
                    },
                ]),
                qty: 1,
            },
            order
        );

        const saleDetails = line.saleDetails;
        expect(saleDetails).toEqual([
            {
                product_uom_qty: 2,
                product_name: "Product 1",
                total: "$\u00a0100.00",
            },
            {
                product_uom_qty: 1,
                product_name: "Product 2",
                total: "$\u00a050.00",
            },
        ]);
    });
});

describe("fiscal position", () => {
    test("a sale order line is remapped from the taxes of the sale order line", async () => {
        const store = await setupPosEnv();
        const { fp1, tax, taxFp1 } = createMappedTaxes(store);
        const saleOrderLine = store.models["sale.order.line"].get(1);
        saleOrderLine.tax_ids = [tax];
        const order = store.addNewOrder({ fiscal_position_id: false });
        const line = await store.addLineToOrder(
            {
                product_tmpl_id: saleOrderLine.product_id.product_tmpl_id,
                product_id: saleOrderLine.product_id,
                tax_ids: [["link", tax]],
                sale_order_line_id: saleOrderLine,
                price_unit: 10,
            },
            order
        );
        const taxIds = () => line.tax_ids.map((t) => t.id);
        // The product has other taxes than the sale order line
        expect(saleOrderLine.product_id.taxes_id.map((t) => t.id)).not.toInclude(tax.id);

        order.setFiscalPosition(fp1);
        expect(taxIds()).toEqual([taxFp1.id]);
        order.setFiscalPosition(false);
        expect(taxIds()).toEqual([tax.id]);
    });
});
