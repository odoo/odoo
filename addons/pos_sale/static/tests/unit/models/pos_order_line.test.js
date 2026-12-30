import { test, expect, describe } from "@odoo/hoot";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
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

describe("orderDisplayProductName", () => {
    test("default product not loaded", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();
        store.config.default_product_id = false;

        const product = store.models["product.template"].get(5);
        const line = await store.addLineToOrder({ product_tmpl_id: product, qty: 1 }, order);

        expect(line.orderDisplayProductName.name).toBe("TEST");
    });

    test("default product without sale order line", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();

        const product = store.models["product.template"].get(106);
        const line = await store.addLineToOrder({ product_tmpl_id: product, qty: 1 }, order);

        expect(line.product_id.id).toBe(store.config.default_product_id.id);
        expect(line.orderDisplayProductName.name).toBe("Default Product (POS)");
    });

    test("default product with sale order line", async () => {
        const store = await setupPosEnv();
        const order = store.addNewOrder();

        const product = store.models["product.template"].get(106);
        const saleOrderLine = store.models["sale.order.line"].create({ name: "Description only" });
        const line = await store.addLineToOrder(
            { product_tmpl_id: product, sale_order_line_id: saleOrderLine, qty: 1 },
            order
        );

        expect(line.orderDisplayProductName.name).toBe("Description only");
    });
});
