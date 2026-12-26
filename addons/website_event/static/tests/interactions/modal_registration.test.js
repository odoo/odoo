import { expect, getFixture, test } from "@odoo/hoot";
import { animationFrame, queryAll, queryOne, waitFor } from "@odoo/hoot-dom";
import { mockTimeZone } from "@odoo/hoot-mock";
import { DatetimePicker } from "@web/public/datetime_picker";
import { MainComponentsContainer } from "@web/core/main_components_container";
import { startInteraction } from "@web/../tests/public/helpers";
import { contains, mountWithCleanup, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { localization } from "@web/core/l10n/localization";
import { ModalRegistration } from "@website_event/interactions/modal_registration";

const modal = `
    <div id="modal_attendees_registration" class="modal fade">
        <div class="modal-dialog"><div class="modal-content">
            <form id="attendee_registration">
                <input name="1-date-1" data-widget="datetime-picker" data-widget-type="date"/>
                <input name="0-datetime-2" data-widget="datetime-picker" data-widget-type="datetime"/>
                <input name="1-date-3" data-widget="datetime-picker" data-widget-type="date"/>
                <button type="submit">Register</button>
            </form>
        </div></div>
    </div>`;

async function startRegistrationModal() {
    const { core } = await startInteraction([ModalRegistration, DatetimePicker], "<div/>");
    await mountWithCleanup(MainComponentsContainer);
    const modalEl = new DOMParser().parseFromString(modal, "text/html").body.firstElementChild;
    // Registration modals are inserted after the already mounted public app.
    getFixture().appendChild(modalEl);
    await core.startInteractions(modalEl);
    return modalEl;
}

test("date questions use the native picker and serialize localized values in UTC", async () => {
    mockTimeZone(2);
    patchWithCleanup(HTMLFormElement.prototype, {
        submit() {
            expect(Object.fromEntries(new FormData(this))).toEqual({
                "1-date-1": "2027-03-15",
                "0-datetime-2": "2027-03-14 22:30:00",
                "1-date-3": "",
            });
            expect.step("submitted");
        },
    });
    await startRegistrationModal();
    patchWithCleanup(localization, {
        dateFormat: "dd/MM/yyyy", dateTimeFormat: "dd/MM/yyyy HH:mm:ss", timeFormat: "HH:mm:ss",
    });
    await contains("[name='1-date-1']").click();
    await waitFor(".o_datetime_picker");
    expect(".o_datetime_picker").toHaveCount(1);
    queryOne("[name='1-date-1']").value = "15/03/2027";
    queryOne("[name='0-datetime-2']").value = "15/03/2027 00:30:00";
    queryOne("form").dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    await animationFrame();
    expect.verifySteps(["submitted"]);
});

test("an invalid date stops submission without modifying other answers", async () => {
    patchWithCleanup(HTMLFormElement.prototype, {
        submit() {
            throw new Error("Invalid dates must not be submitted");
        },
    });
    await startRegistrationModal();
    queryOne("[name='1-date-1']").value = "03/15/2027";
    queryOne("[name='0-datetime-2']").value = "invalid";
    queryOne("form").dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    await waitFor(".o_notification_content");
    expect(".o_notification_content").toHaveText("Please enter a valid date or date and time.");
    expect("[name='1-date-1']").toHaveValue("03/15/2027");
});

test("date and datetime popovers stay above the modal and accept focus", async () => {
    const modalEl = await startRegistrationModal();
    const mainContainer = queryOne(".o-main-components-container");
    expect(Boolean(modalEl.compareDocumentPosition(mainContainer) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(true);
    await contains("[name='1-date-1']").click();
    await waitFor(".o_datetime_picker");
    const day = queryAll(".o_datetime_picker .o_date_item_cell:not([disabled])")[0];
    await contains(day).click();
    expect("[name='1-date-1']").not.toHaveValue("");
    await contains("[name='0-datetime-2']").click();
    await waitFor(".o_datetime_picker input");
    const timeInput = queryOne(".o_datetime_picker input");
    timeInput.focus();
    expect(document.activeElement).toBe(timeInput);
});
