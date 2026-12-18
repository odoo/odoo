import { expect, test } from "@odoo/hoot";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { Navbar } from "@point_of_sale/app/components/navbar/navbar";

definePosModels();

test("showScanButton is only shown on the ticket screen in a restaurant", async () => {
    const store = await setupPosEnv();
    store.addNewOrder();
    const comp = await mountWithCleanup(Navbar, {});

    store.router.currentScreen.set("TicketScreen");
    expect(comp.showScanButton).toBe(true);

    store.router.currentScreen.set("ProductScreen");
    expect(comp.showScanButton).toBe(false);
});
