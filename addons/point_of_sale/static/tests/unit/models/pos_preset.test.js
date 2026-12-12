import { test, expect, describe } from "@odoo/hoot";
import { patchWithCleanup } from "@web/../tests/web_test_helpers";
import { setupPosEnv } from "../utils";
import { definePosModels } from "../data/generate_model_definitions";

describe.current.tags("desktop");

definePosModels();

test("generateSlots", async () => {
    const store = await setupPosEnv();
    const presetIn = store.models["pos.preset"].get(1);
    // expect all presetIn.availabilities to be empty arrays
    for (const key in presetIn.availabilities) {
        expect(Array.isArray(presetIn.availabilities[key])).toBe(true);
        expect(presetIn.availabilities[key].length).toBe(0);
    }
    // expect days of week of presetOut.availabilities to contains slots
    const presetOut = store.models["pos.preset"].get(2);
    let daysWithSlot = 0;
    for (const key in presetOut.availabilities) {
        if (Object.keys(presetOut.availabilities[key]).length > 0) {
            daysWithSlot++;
            // each day should contains 23 slots of 20 minutes (12:00 to 15:00, and 18:00 to 22:00)
            expect(Object.keys(presetOut.availabilities[key]).length).toBe(23);
        }
    }
    // expect at least 5 days with slots (Monday to Friday)
    expect(daysWithSlot).toBe(5);
});

test("new floating order preset selection popup is ordered by sequence", async () => {
    const store = await setupPosEnv();
    store.config.available_preset_ids = store.models["pos.preset"]
        .getAll()
        .filter((preset) => [1, 2, 6].includes(preset.id));
    patchWithCleanup(store, {
        shouldSelectPreset: () => true,
    });

    patchWithCleanup(store.dialog, {
        add: (_component, props) => {
            expect(props.list.map((item) => item.label)).toEqual(["Out", "Middle", "In"]);
            props.getPayload(false);
        },
    });

    store.addNewOrder();
});
