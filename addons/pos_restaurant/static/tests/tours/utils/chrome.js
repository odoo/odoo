/* global posmodel */

export function isTabActive(tabText) {
    return [
        {
            content: "Check if the active tab contains the text" + tabText,
            trigger: `.pos-leftheader span.bg-info-subtle:contains(${tabText})`,
        },
    ];
}

export function leaveTable() {
    return [
        { trigger: ".pos-leftheader .table-button", run: "click" },
        {
            content: "wait for the orders to be saved on the server",
            trigger: ".floor-map",
            async run({ waitUntil }) {
                const isSaved = () => {
                    const { orderToCreate, orderToUpdate } = posmodel.getPendingOrder();
                    return ![...orderToCreate, ...orderToUpdate].some((order) => order.isDirty());
                };
                await waitUntil(isSaved, { timeout: 10000 });
            },
        },
    ];
}
