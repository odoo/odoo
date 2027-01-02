import { test, expect } from "@odoo/hoot";
import { contains, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { CashMovePopup } from "@point_of_sale/app/components/popups/cash_move_popup/cash_move_popup";

definePosModels();

test("isValidCashMove rejects a negative amount", async () => {
    await setupPosEnv();
    await mountWithCleanup(CashMovePopup, { props: { close: () => {} } });
    await contains(".cash-reason").edit("Change");
    await contains(".input-amount input").edit("-30");
    expect(".input-amount .input-container").toHaveClass("is-invalid");
    expect(".confirm").toHaveAttribute("disabled");
    await contains(".input-amount input").edit("30");
    expect(".input-amount .input-container").not.toHaveClass("is-invalid");
    expect(".confirm").not.toHaveAttribute("disabled");
});
