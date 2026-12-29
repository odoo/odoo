import { test, expect } from "@odoo/hoot";
import { queryAllTexts } from "@odoo/hoot-dom";
import {
    makeServerError,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { location } from "@web/core/browser/browser";
import { patch } from "@web/core/utils/patch";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { PosConfig } from "@point_of_sale/../tests/unit/data/pos_config.data";
import { OpeningControlPopup } from "@point_of_sale/app/components/popups/opening_control_popup/opening_control_popup";

definePosModels();

const setupOpeningControlPopup = async ({ sessionDeleted }) => {
    const store = await setupPosEnv();
    store.session.state = "opening_control";
    patch(location, {
        reload: () => expect.step("reload"),
    });
    onRpc("pos.session", "set_opening_control", () => {
        throw makeServerError({ type: "MissingError" });
    });
    onRpc("pos.session", "search_count", () => (sessionDeleted ? 0 : 1));
    const popup = await mountWithCleanup(OpeningControlPopup, {
        props: { close: () => expect.step("close") },
    });
    return { store, popup };
};

test("confirm reloads the page when the session has been deleted", async () => {
    const { store, popup } = await setupOpeningControlPopup({ sessionDeleted: true });

    await popup.confirm();

    expect.verifySteps(["reload"]);
    expect(store.session.state).toBe("opening_control");
});

test("confirm rethrows the error when the session still exists", async () => {
    const { store, popup } = await setupOpeningControlPopup({ sessionDeleted: false });

    await expect(popup.confirm()).rejects.toThrow();

    expect.verifySteps([]);
    expect(store.session.state).toBe("opening_control");
});

test("future orders are shown by preset, from the loaded data", async () => {
    patchWithCleanup(PosConfig.prototype, {
        _load_pos_data_read() {
            const data = super._load_pos_data_read(...arguments);
            data[0]["_order_count_by_preset"] = [
                { id: 1, name: "Delivery", count: 2 },
                { id: 2, name: "Takeaway", count: 1 },
            ];
            return data;
        },
    });
    const store = await setupPosEnv();
    store.session.state = "opening_control";
    onRpc("pos.session", "*", ({ method }) => expect.step(method));

    await mountWithCleanup(OpeningControlPopup, { props: { close: () => {} } });

    expect(".alert-info > span").toHaveText("You have 3 order(s) for the next few days:");
    expect(queryAllTexts(".alert-info li")).toEqual(["- 2 Delivery", "- 1 Takeaway"]);
    expect.verifySteps([]);
});
