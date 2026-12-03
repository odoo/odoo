import { animationFrame, advanceTime, waitFor } from "@odoo/hoot-dom";
import { contains } from "@web/../tests/web_test_helpers";
import { clickControlButton, ensurePane } from "@point_of_sale/../tests/unit/ui_utils";

export async function clickSellPhysicalGiftCard() {
    ensurePane("left");
    await contains(".info-list a:contains(Sell physical gift card?)").click();
    await animationFrame();
}

export async function editManageGiftCardPopup({
    code,
    amount,
    submit = true,
    button = "Add Balance",
}) {
    if (code !== undefined) {
        await contains(".modal input#code").edit(code);
        await animationFrame();
        await advanceTime(500);
    }
    if (amount !== undefined) {
        await contains(".modal input#amount").edit(amount);
        await animationFrame();
    }
    if (submit) {
        await contains(`.modal button:contains(${button})`).click();
        await animationFrame();
        await advanceTime(500);
    }
}

export async function enterCode(code) {
    await clickControlButton("Enter Code");
    await waitFor(".modal textarea");
    await contains(".modal textarea").edit(code);
    await contains('.modal .btn-primary:contains("Apply")').click();
    await animationFrame();
}
