import { after, describe, expect, test } from "@odoo/hoot";
import { advanceTime } from "@odoo/hoot-mock";
import { patch } from "@web/core/utils/patch";
import { warnMissingLinks } from "@point_of_sale/app/storage_next/missing_links";
import { setMissingRecordListener } from "@point_of_sale/app/models/related_models/model_classes";
import { setupPosEnv } from "../utils";
import { definePosModels } from "../data/generate_model_definitions";

describe.current.tags("headless");
definePosModels();

const line = { model: { name: "pos.order.line" } };

/** The listener, with the products in memory and those kept locally; the warnings are steps */
function makeListener({ inMemory = [], kept = [] }) {
    patch(console, { warn: (message) => expect.step(message.split(",")[0]) });
    const models = {
        "product.product": { get: (id) => (inMemory.includes(id) ? { id } : undefined) },
        "product.pricelist.item": { get: () => undefined },
    };
    const find = async ([{ values }]) => [values.filter((id) => kept.includes(id))];
    return warnMissingLinks({ models, find });
}

test("a product kept locally but not in memory is told, once per field", async () => {
    const listener = makeListener({ kept: [42, 43] });
    listener(line, "product_id", "product.product", 42);
    await advanceTime(10);
    listener(line, "product_id", "product.product", 43);
    await advanceTime(10);
    expect.verifySteps([
        "[PoS storage: new] pos.order.line.product_id points to the product.product 42",
    ]);
});

test("nothing is told when the link is not a mistake", async () => {
    const inMemory = [];
    const listener = makeListener({ inMemory, kept: [42] });
    // Neither in memory nor kept: the PoS does not know it
    listener(line, "product_id", "product.product", 7);
    // Being loaded: in memory right after
    listener(line, "other_id", "product.product", 42);
    inMemory.push(42);
    // Every customer kept is in memory; a pricelist does not have all its rules
    listener(line, "partner_id", "res.partner", 42);
    const pricelist = { model: { name: "product.pricelist" } };
    listener(pricelist, "item_ids", "product.pricelist.item", 42);
    await advanceTime(10);
    expect.verifySteps([]);
    // The next one may be a mistake
    inMemory.pop();
    listener(line, "other_id", "product.product", 42);
    await advanceTime(10);
    expect.verifySteps([
        "[PoS storage: new] pos.order.line.other_id points to the product.product 42",
    ]);
});

test("the records tell the listener the links to a record that is not in memory", async () => {
    const store = await setupPosEnv();
    const template = store.models["product.template"].find((p) => p.product_variant_ids.length);
    const [variant] = template.product_variant_ids;
    const { id } = variant;
    after(() => setMissingRecordListener(null));
    setMissingRecordListener((record, field, relation, missingId) => {
        if (relation === "product.product" && missingId === id) {
            expect.step(`${record.model.name}.${field}`);
        }
    });
    expect(template.product_variant_ids).toHaveLength(template.raw.product_variant_ids.length);
    expect.verifySteps([]);
    // Out of memory, its product still points to it
    store.models["product.product"].delete(variant);
    store.models.connectNewData({
        "product.template": [{ id: template.id, product_variant_ids: [id] }],
    });
    expect(template.product_variant_ids).toHaveLength(0);
    expect.verifySteps(["product.template.product_variant_ids"]);
});
