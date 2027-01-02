import { expect, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import { contains, mountWithCleanup, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { MpesaTransactionPopup } from "@pos_safaricom/app/components/popups/mpesa_transaction_popup";

definePosModels();

test("searching filters the M-Pesa transactions", async () => {
    const store = await setupPosEnv();
    patchWithCleanup(store.data, {
        searchRead: async () => [
            { id: 1, trans_id: "QWE123", name: "Alice", number: "254700000001", amount: 10 },
            { id: 2, trans_id: "RTY456", name: "Bob", number: "254700000002", amount: 20 },
        ],
    });
    await mountWithCleanup(MpesaTransactionPopup, {
        props: { close: () => {}, getPayload: () => {} },
    });
    await waitFor("tbody tr");
    expect("tbody tr").toHaveCount(2);

    await contains(".input-container input").edit("rty", { confirm: false });
    expect("tbody tr").toHaveCount(1);
    expect("tbody tr").toHaveText(/Bob/);
});
