import { after, describe, expect, test } from "@odoo/hoot";
import { advanceTime } from "@odoo/hoot-dom";
import { freezeTime } from "@odoo/hoot-mock";
import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";
import { onRpc } from "@web/../tests/web_test_helpers";
import { location } from "@web/core/browser/browser";

setupInteractionWhiteList("l10n_id_payment_custom.qris_transaction_status");

describe.current.tags("interaction_dev");

test("reloads the page only if visible, online and asked by the server", async () => {
    let getStatus = () => {
        throw new Error("Server unreachable");
    };
    freezeTime();
    onRpc("/l10n_id_payment_custom/qris/status/42", () => {
        expect.step("status");
        return getStatus();
    });
    const onReload = () => expect.step("reload");
    location.addEventListener("reload", onReload);
    after(() => location.removeEventListener("reload", onReload));
    Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true });
    after(() => delete document.visibilityState);

    await startInteractions(`<div data-l10n-id-qris-tx-id="42"/>`);
    await advanceTime(5000);
    expect.verifySteps([]);

    delete document.visibilityState;
    await advanceTime(5000);
    expect.verifySteps(["status"]);

    getStatus = () => false;
    await advanceTime(5000);
    expect.verifySteps(["status"]);

    getStatus = () => true;
    await advanceTime(5000);
    expect.verifySteps(["status", "reload"]);
});
