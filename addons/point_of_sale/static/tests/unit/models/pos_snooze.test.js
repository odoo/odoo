import { expect, test, describe } from "@odoo/hoot";
import { definePosModels } from "../data/generate_model_definitions";
import { setupPosEnv } from "../utils";

const { DateTime } = luxon;

describe.current.tags("desktop");

definePosModels();

test("snooze active period and countdown", async () => {
    const store = await setupPosEnv();
    const now = DateTime.fromISO("2026-01-01T12:00:00");
    const timed = store.models["pos.snooze"].create({
        start_time: now,
        end_time: now.plus({ seconds: 90 }),
    });
    const session = store.models["pos.snooze"].create({ start_time: now });

    expect(timed.isActiveAt(now.minus({ seconds: 1 }))).toBe(false);
    expect(timed.isActiveAt(now)).toBe(true);
    expect(timed.isActiveAt(now.plus({ seconds: 90 }))).toBe(false);
    expect(timed.getCountdown(now.plus({ seconds: 90 }))).toBe("");
    expect(String(timed.getLabel(now))).toBe("Snoozed - 00:01:30 left");
    expect(timed.getCountdown(now, "hh:mm")).toBe("00:01");
    expect(String(session.getLabel(now))).toBe("Snoozed - session");
});

test("find active snooze", async () => {
    const store = await setupPosEnv();
    const now = DateTime.fromISO("2026-01-01T12:00:00");
    const variant = store.models["product.product"].get(52);
    const template = variant.product_tmpl_id;
    // Created first so that the product lookup has to skip a snooze without product.
    const selfSnooze = store.models["pos.snooze"].create({
        pos_config_id: store.config,
        type: "self-ordering",
        start_time: now,
    });
    const productSnooze = store.models["pos.snooze"].create({
        product_template_id: template,
        pos_config_id: store.config,
        type: "product",
        start_time: now,
    });

    expect(store.config.getActiveSnooze("self-ordering", { now })).toBe(selfSnooze);
    expect(template.getActiveSnooze(now)).toBe(productSnooze);
    expect(variant.getActiveSnooze(now)).toBe(productSnooze);
});

test("snoozed product confirmation", async () => {
    const store = await setupPosEnv();
    const order = store.addNewOrder();
    const variant = store.models["product.product"].get(52);
    const template = variant.product_tmpl_id;
    expect(order.isSnoozedForOrder(template)).toBe(false);

    store.models["pos.snooze"].create({
        product_template_id: template,
        pos_config_id: store.config,
        type: "product",
        start_time: DateTime.now(),
    });
    expect(order.isSnoozedForOrder(variant)).toBe(true);

    await store.addLineToOrder(
        { product_tmpl_id: template, product_id: variant, qty: 1 },
        order,
        {},
        false
    );
    expect(order.isSnoozedForOrder(template)).toBe(false);
});
