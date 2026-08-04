import { animationFrame, waitFor, press } from "@odoo/hoot-dom";
import { contains } from "@web/../tests/web_test_helpers";
import { waitUntilOrdersSynced } from "@point_of_sale/../tests/unit/utils";
import { clickControlButton, ensurePane } from "@point_of_sale/../tests/unit/ui_utils";

<<<<<<< ad1b5696e9e58684ed84439a8eabc6431db7c7c3
export async function clickTable(name) {
    await contains(
        `.o_fp_canvas .o_fp_table:not(.syncing):has(.o_fp_table_number:contains("${name}"))`
    ).click();
||||||| 894b0767473f71a0c8a18cb39c0eacb6e41fb66b
export async function clickTable(name) {
    await contains(`.o_fp_canvas .o_fp_table:has(.o_fp_table_number:contains("${name}"))`).click();
=======
export async function clickTable(name, store = false) {
    if (store) {
        await waitUntilOrdersSynced(store);
    }
    await contains(`.o_fp_canvas .o_fp_table:has(.o_fp_table_number:contains("${name}"))`).click();
>>>>>>> a6130efe902eb912d9dca14491e5f25010f7788f
    await animationFrame();
}

export async function clickTableById(tableId, store = false) {
    if (store) {
        await waitUntilOrdersSynced(store);
    }
    await contains(`.o_fp_table[data-table_id='${tableId}']`).click();
    await animationFrame();
}

export async function clickFloor(name) {
    await contains(`.floor-selector .button-floor:contains("${name}")`).click();
    await animationFrame();
}

export async function clickPlanButton() {
    await contains(".table-button").click();
    await animationFrame();
}

export async function clickCourseButton() {
    await ensurePane("cart");
    await clickControlButton("Course");
    await animationFrame();
}

export async function clickFireCourseButton() {
    await ensurePane("cart");
    await contains(".actionpad .fire-btn").click();
    await animationFrame();
}

export async function clickTransferButton() {
    await clickControlButton("Transfer");
    await animationFrame();
}

export async function clickReprintButton() {
    await contains(".reprint-btn").click();
}

export async function setGuestCount(count) {
    await clickControlButton("Guest");
    await waitFor(".modal .numpad");
    for (const d of count.toString().split("")) {
        await contains(`.modal .numpad button:contains("${d}")`).click();
        await animationFrame();
    }
    await press("Enter");
    await animationFrame();
}
