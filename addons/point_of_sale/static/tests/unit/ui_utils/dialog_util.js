import { expect } from "@odoo/hoot";
import { animationFrame, waitFor } from "@odoo/hoot-dom";
import { contains } from "@web/../tests/web_test_helpers";
import { normalizeText } from "./common";

export async function confirmDialog(buttonText) {
    await waitFor(".modal");
    if (buttonText) {
        await contains(`.modal .btn:contains("${buttonText}")`).click();
    } else {
        await contains(".modal .btn-primary").click();
    }
    await animationFrame();
}

export async function cancelDialog({ label, title } = {}) {
    await waitFor(".modal");
    const modal = title ? `.modal:has(.modal-title:contains(${title}))` : ".modal";
    const button = label ? `.btn-secondary:contains(${label})` : ".btn-secondary";
    await contains(`${modal} ${button}`).click();
    await animationFrame();
}

export async function closePrintingError() {
    await waitFor(".modal");
    await contains(".modal .btn-primary").click();
    await animationFrame();
}

export function dialogTitle() {
    const el = document.querySelector(".modal .modal-title");
    return el ? normalizeText(el.textContent) : null;
}

export async function dialogBody() {
    await waitFor(".modal .modal-body");
    return normalizeText(document.querySelector(".modal .modal-body").textContent);
}

export async function checkErrorInPopup(errorMessage) {
    const error = await waitFor(".modal .o_pos_popup_error");
    expect(error.textContent).toInclude(errorMessage);
}
