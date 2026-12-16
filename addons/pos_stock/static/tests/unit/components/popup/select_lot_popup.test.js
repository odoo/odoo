import { expect, test } from "@odoo/hoot";
import { click } from "@odoo/hoot-dom";
import { onRpc, mountWithCleanup, contains } from "@web/../tests/web_test_helpers";
import { setupPosEnv, dialogActions } from "@point_of_sale/../tests/unit/utils";
import { definePosStockModels } from "../../data/generate_model_definitions";
import { OrderSummary } from "@point_of_sale/app/screens/product_screen/order_summary/order_summary";

definePosStockModels();

test("lot popup creates lot on apply", async () => {
    onRpc("pos.order.line", "get_existing_lots", () => []);

    const store = await setupPosEnv();
    const order = store.addNewOrder();
    const product = store.models["product.template"].get(5);
    const line = await store.addLineToOrder({ product_tmpl_id: product, qty: 1 }, order);
    product.tracking = "lot";
    line.product_id.tracking = "lot";

    expect(line.qty).toBe(1);
    expect(line.hasValidProductLot()).toBe(false);

    await mountWithCleanup(OrderSummary, { props: {} });
    await dialogActions(
        () => click(".line-lot-icon"),
        [
            () => contains(".o-autocomplete--input").edit("LOT1", { confirm: false }),
            () => click(".modal-footer .btn-primary"),
        ]
    );
    expect(line.pack_lot_ids.map((lot) => lot.lot_name)).toEqual(["LOT1"]);
    expect(line.hasValidProductLot()).toBe(true);
    expect(line.qty).toBe(1);

    await dialogActions(
        () => click(".line-lot-icon"),
        [
            () => contains(".o-autocomplete--input").edit("", { confirm: false }),
            () => click(".modal-footer .btn-primary"),
        ]
    );
    expect(line.pack_lot_ids.length).toBe(0);
    expect(line.hasValidProductLot()).toBe(false);
    expect(line.qty).toBe(1);
});

test("add multiple serials at once", async () => {
    onRpc("pos.order.line", "get_existing_lots", () => []);

    const store = await setupPosEnv();
    const order = store.addNewOrder();
    const serialProduct = store.models["product.template"].get(27); // serial tracked
    const addSerial = (serial) => [
        () => contains(".o-autocomplete--input").edit(serial, { confirm: false }),
        () => click(".o-autocomplete--dropdown-item a"),
    ];

    await dialogActions(
        () => store.addLineToOrder({ product_tmpl_id: serialProduct, qty: 1 }, order),
        [
            ...["SN001", "SN002", "SN003"].flatMap(addSerial),
            () => click(".modal-footer .btn-primary"),
        ]
    );
    expect(order.lines).toHaveLength(1);
    const line = order.lines[0];
    expect(line.qty).toBe(3);
    expect(line.pack_lot_ids.map((lot) => lot.lot_name)).toEqual(["SN001", "SN002", "SN003"]);

    // Adding the product again reopens the popup with the existing serials
    await dialogActions(
        () => store.addLineToOrder({ product_tmpl_id: serialProduct, qty: 1 }, order),
        [
            () => click(".lot-item:first-child [data-icon='delete']"),
            ...["SN005", "SN006"].flatMap(addSerial),
            () => click(".modal-footer .btn-primary"),
        ]
    );
    expect(order.lines).toHaveLength(1);
    expect(line.qty).toBe(4);
    expect(line.pack_lot_ids.map((lot) => lot.lot_name)).toEqual([
        "SN002",
        "SN003",
        "SN005",
        "SN006",
    ]);
});

test("add existing serials one by one when lot creation is disabled", async () => {
    onRpc("pos.order.line", "get_existing_lots", () => [
        { id: 1, name: "SN1", product_qty: 1, expiration_date: false },
        { id: 2, name: "SN2", product_qty: 1, expiration_date: false },
    ]);

    const store = await setupPosEnv();
    store.pickingType.use_create_lots = false;
    store.pickingType.use_existing_lots = true;
    const order = store.addNewOrder();
    const serialProduct = store.models["product.template"].get(27); // serial tracked
    const selectExistingSerial = (serial) => [
        () => contains(".o-autocomplete--input").edit(serial, { confirm: false }),
        () => click(`.o-autocomplete--dropdown-item a:contains(${serial})`),
        () => click(".modal-footer .btn-primary"),
    ];

    await dialogActions(
        () => store.addLineToOrder({ product_tmpl_id: serialProduct, qty: 1 }, order),
        selectExistingSerial("SN1")
    );
    expect(order.lines).toHaveLength(1);
    const line = order.lines[0];
    expect(line.qty).toBe(1);
    expect(line.pack_lot_ids.map((lot) => lot.lot_name)).toEqual(["SN1"]);

    // SN1 is no longer proposed (used in this draft order) but must stay valid on the line
    await dialogActions(
        () => store.addLineToOrder({ product_tmpl_id: serialProduct, qty: 1 }, order),
        selectExistingSerial("SN2")
    );
    expect(order.lines).toHaveLength(1);
    expect(line.qty).toBe(2);
    expect(line.pack_lot_ids.map((lot) => lot.lot_name)).toEqual(["SN1", "SN2"]);
});
