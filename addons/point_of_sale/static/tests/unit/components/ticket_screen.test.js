import { test, expect } from "@odoo/hoot";
import { advanceTime, animationFrame } from "@odoo/hoot-mock";
import { click, queryOne, queryRect, resize } from "@odoo/hoot-dom";
import { mountWithCleanup, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { session } from "@web/session";
import { barcodeService } from "@barcodes/barcode_service";
import { setupPosEnv } from "../utils";
import { TicketScreen } from "@point_of_sale/app/screens/ticket_screen/ticket_screen";
import { definePosModels } from "../data/generate_model_definitions";

definePosModels();

// Preset 1 ("In") is the config default and carries fiscal position 1, mapped here to
// turn the 15% tax into the 25% one. Preset 2 ("Out") has no fiscal position.
const setupPresetFiscalPositions = (store) => {
    const mappedFp = store.models["account.fiscal.position"].get(1);
    mappedFp.update({ tax_map: { 1: [2] } });
    return {
        presetWithFp: store.models["pos.preset"].get(1),
        presetWithoutFp: store.models["pos.preset"].get(2),
        mappedFp,
    };
};

const getPaidOrder = async (store, { preset, fiscalPosition }) => {
    const order = store.addNewOrder({ preset_id: preset });
    order.fiscal_position_id = fiscalPosition;
    await store.addLineToOrder(
        { product_tmpl_id: store.models["product.template"].get(5), qty: 2 },
        order
    );
    order.state = "paid";
    return order;
};

const refundOrder = async (comp, order) => {
    comp.setSelectedOrder(order);
    for (const line of order.lines) {
        comp.getToRefundDetail(line).qty = line.qty;
    }
    await comp.onDoRefund();
    return comp.pos.getOrder();
};

const appliedTaxIds = (line) =>
    line.prepareBaseLineForTaxesComputationExtraValues().tax_ids.map((tax) => tax.id);

test("refund keeps the fiscal position of the refunded order, not the default preset one", async () => {
    const store = await setupPosEnv();
    const { presetWithFp, presetWithoutFp, mappedFp } = setupPresetFiscalPositions(store);
    expect(store.config.default_preset_id.id).toBe(presetWithFp.id);

    const order = await getPaidOrder(store, { preset: presetWithoutFp, fiscalPosition: false });
    expect(order.priceIncl).toBe(230);

    const comp = await mountWithCleanup(TicketScreen, { props: {} });
    const refund = await refundOrder(comp, order);

    expect(refund.is_refund).toBe(true);
    expect(refund.fiscal_position_id?.id).toBe(undefined, {
        message: "the refund must not inherit the fiscal position of the default preset",
    });
    expect(appliedTaxIds(refund.lines[0])).toEqual([1]);
    expect(refund.priceIncl).toBe(-230);
    expect(mappedFp.tax_map[1]).toEqual([2]);
    // Sent explicitly, otherwise _complete_values_from_session falls back to the config default.
    expect(store.models.serializeForORM(refund).fiscal_position_id).toBe(false);
});

test("refund keeps the fiscal position of the refunded order when the default preset has none", async () => {
    const store = await setupPosEnv();
    const { presetWithFp, presetWithoutFp, mappedFp } = setupPresetFiscalPositions(store);
    store.config.default_preset_id = presetWithoutFp;

    const order = await getPaidOrder(store, { preset: presetWithFp, fiscalPosition: mappedFp });
    expect(order.priceIncl).toBe(250);

    const comp = await mountWithCleanup(TicketScreen, { props: {} });
    const refund = await refundOrder(comp, order);

    expect(refund.fiscal_position_id?.id).toBe(mappedFp.id);
    expect(appliedTaxIds(refund.lines[0])).toEqual([2]);
    expect(refund.priceIncl).toBe(-250);
});

test("scanning a barcode on the ticket screen does not feed the refund quantity", async () => {
    // The buffer only drops fast multi-key sequences outside of test mode.
    patchWithCleanup(session, { test_mode: false });

    const store = await setupPosEnv();
    const order = store.addNewOrder({});
    await store.addLineToOrder(
        { product_tmpl_id: store.models["product.template"].get(5), qty: 10 },
        order
    );
    order.state = "paid";
    const line = order.lines[0];

    const comp = await mountWithCleanup(TicketScreen, { props: {} });
    comp.setSelectedOrder(order);
    comp.state.selectedOrderlineIds[order.id] = line.id;

    const dialogTitles = [];
    patchWithCleanup(comp.dialog, {
        add: (_component, props) => dialogTitles.push(props.title.toString()),
    });

    // A scanner types the barcode a few ms per character.
    for (const char of "5901234123457") {
        window.dispatchEvent(new KeyboardEvent("keyup", { key: char }));
        await advanceTime(10);
    }
    await advanceTime(barcodeService.maxTimeBetweenKeysInMs);

    expect(comp.getToRefundDetail(line).qty).toBe(0);
    expect(dialogTitles).toEqual([]);
});

test("searching by customer keeps the orders of a nameless address contact", async () => {
    const store = await setupPosEnv();
    const company = store.models["res.partner"].get(3);
    const address = store.models["res.partner"].create({
        name: false,
        parent_name: company.name,
    });
    const companyOrder = store.addNewOrder({ partner_id: company });
    const addressOrder = store.addNewOrder({ partner_id: address });
    expect(addressOrder.getPartnerName()).toBe(company.name);

    const comp = await mountWithCleanup(TicketScreen, {
        props: { stateOverride: { search: { fieldName: "PARTNER", searchTerm: company.name } } },
    });
    expect(comp.getFilteredOrderList().map((order) => order.id)).toEqual(
        [companyOrder.id, addressOrder.id],
        { message: "the address contact is searched by its company name" }
    );
});

test("many presets keep the search bar and its filter menu usable", async () => {
    await resize({ width: 1024, height: 768 });
    const store = await setupPosEnv();
    for (let i = 1; i <= 8; i++) {
        store.models["pos.preset"].create({ name: `Delivery ${i}` });
    }
    await mountWithCleanup(TicketScreen, { props: {} });

    const input = queryRect(".pos-search-bar input");
    const filter = queryRect(".pos-search-bar .filter");
    expect(input.width).toBeGreaterThan(100);
    expect(filter.top).toBe(input.top, { message: "the filter stays next to the input" });
    const controls = queryOne(".ticket-screen .controls");
    expect(controls.scrollWidth).toBe(controls.clientWidth, {
        message: "the presets scroll inside their own strip",
    });

    await click(".pos-search-bar .filter");
    await animationFrame();
    expect(queryRect(".pos-search-bar .options").left).toBeGreaterThan(
        queryRect(".ticket-screen").left
    );
});

test("changing the ticket filter or preset keeps the page when it is still available", async () => {
    const store = await setupPosEnv();
    const preset = store.models["pos.preset"].get(1);
    for (let i = 0; i < 3; i++) {
        store.addNewOrder({ preset_id: preset });
    }
    const comp = await mountWithCleanup(TicketScreen, { props: {} });
    comp.state.nbrByPage = 2;

    comp.state.page = 2;
    await comp.onFilterSelected("ONGOING");
    expect(comp.state.page).toBe(2);

    comp.state.page = 3;
    await comp.onPresetSelected(preset);
    expect(comp.state.page).toBe(2);
});

test("paid orders use the selected preset in their search domain", async () => {
    const store = await setupPosEnv();
    const comp = await mountWithCleanup(TicketScreen, { props: {} });
    const preset = store.models["pos.preset"].get(1);

    comp.state.selectedPreset = preset;
    expect(comp._computeSyncedOrdersDomain()).toEqual([["preset_id", "=", preset.id]]);
});

test("deleting the last order on a page moves the ticket screen to a valid page", async () => {
    const store = await setupPosEnv();
    const orders = [store.addNewOrder({}), store.addNewOrder({}), store.addNewOrder({})];
    const comp = await mountWithCleanup(TicketScreen, { props: {} });

    patchWithCleanup(store, {
        async onDeleteOrder(order) {
            this.models["pos.order"].delete(order);
        },
    });

    comp.state.nbrByPage = 2;
    comp.state.page = 2;
    comp.getFilteredOrderList();
    await comp.onDeleteOrder(orders[2]);

    expect(comp.state.page).toBe(1);
    expect(comp.getFilteredOrderList()).toHaveLength(2);
});
