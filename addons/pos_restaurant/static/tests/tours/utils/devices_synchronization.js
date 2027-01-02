/* global posmodel */

import { delay } from "@web/core/utils/concurrency";

const getData = ({ lineProductName, productName, partnerName } = {}) => {
    const order = posmodel.models["pos.order"].find((o) => o.pos_reference.includes("device_sync"));

    let partner = null;
    if (partnerName) {
        partner = posmodel.models["res.partner"].find((p) => p.name === partnerName);
    }

    let line = null;
    if (lineProductName) {
        line = order.lines.find((l) => l.product_id.display_name === lineProductName);
    }

    let product = null;
    if (productName) {
        product = posmodel.models["product.product"].find((p) => p.display_name === productName);
    }

    return { order, line, product, partner };
};

const notify = async () => {
    const orm = posmodel.env.services.orm;
    await orm.call("pos.config", "notify_synchronisation", [
        posmodel.config.id,
        posmodel.session.id,
        999,
    ]);
};

const getLineData = (product, order, quantity) => ({
    name: product.display_name,
    order_id: order.id,
    product_id: product.id,
    price_unit: product.lst_price,
    price_subtotal: product.lst_price * quantity,
    price_subtotal_incl: product.lst_price * quantity,
    discount: 0,
    qty: quantity,
});

// In the point-of-sale code, we consider that synchronization is necessary
// when the write_date of the local order is smaller than that of the server.
// To prevent the PoS from ignoring our synchronization.
const writeOnOrder = async (order, data) => {
    await delay(Math.max(0, order.write_date.toMillis() + 1010 - Date.now()));
    const orm = posmodel.env.services.orm;
    await orm.write("pos.order", [order.id], data);
    await notify();
};

/**
 * Add a line, change a line quantity and set the partner in a single write.
 *
 * @param {Object} changes
 * @param {[string, number]} changes.newLine product name and quantity
 * @param {[string, number]} changes.lineQuantity product name and quantity
 * @param {string} changes.partnerName
 * @returns StepSchema[]
 */
export function updateOrder({ newLine, lineQuantity, partnerName }) {
    return [
        {
            trigger: "body",
            run: async () => {
                const [newProductName, newQuantity] = newLine;
                const [lineProductName, quantity] = lineQuantity;
                const { order, line, product, partner } = getData({
                    lineProductName,
                    productName: newProductName,
                    partnerName,
                });
                await writeOnOrder(order, {
                    partner_id: partner.id,
                    lines: [
                        [0, 0, getLineData(product, order, newQuantity)],
                        [1, line.id, getLineData(line.product_id, order, quantity)],
                    ],
                });
            },
        },
    ];
}

export function markOrderAsPaid() {
    return [
        {
            trigger: "body",
            run: async () => {
                const { order } = getData({});
                await writeOnOrder(order, {
                    state: "paid",
                    amount_paid: order.amount_total,
                    amount_return: 0,
                    amount_tax: 0,
                    amount_total: 0,
                });
            },
        },
    ];
}

export function createNewOrderOnTable(tableName, productTuple) {
    return [
        {
            trigger: "body",
            run: async () => {
                const orm = posmodel.env.services.orm;
                const prices = {
                    amount_paid: 0,
                    amount_return: 0,
                    amount_tax: 0,
                    amount_total: 0,
                };
                const lines = productTuple.map(([productName, quantity]) => {
                    const product = posmodel.models["product.product"].find(
                        (p) => p.display_name === productName
                    );
                    const lineData = getLineData(product, false, quantity);
                    prices.amount_paid += lineData.price_subtotal;
                    prices.amount_return += lineData.price_subtotal;
                    return [
                        0,
                        0,
                        {
                            ...lineData,
                            price_subtotal: lineData.price_subtotal,
                            price_subtotal_incl: lineData.price_subtotal_incl,
                        },
                    ];
                });
                const table = posmodel.models["restaurant.table"].find(
                    (t) => t.table_number === parseInt(tableName)
                );
                await orm.create("pos.order", [
                    {
                        ...prices,
                        pos_reference: `device_sync_${Math.floor(Math.random() * 9999)}`,
                        session_id: posmodel.session.id,
                        table_id: table.id,
                        lines,
                    },
                ]);
                await notify();
            },
        },
    ];
}
