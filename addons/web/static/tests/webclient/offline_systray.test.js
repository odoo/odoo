import { WebClient } from "@web/webclient/webclient";
import { OfflinePlugin } from "@web/core/offline/offline_plugin";

import { animationFrame, expect, hover, queryAllTexts, runAllTimers, test } from "@odoo/hoot";
import {
    contains,
    getService,
    mountWithCleanup,
    mockOffline,
    onRpc,
    patchWithCleanup,
    serverState,
} from "@web/../tests/web_test_helpers";

test.tags("desktop");
test("offline systray item: basic rendering (desktop)", async () => {
    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    await mountWithCleanup(WebClient);
    expect(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).toHaveCount(0);
    await setOffline(true);

    expect(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).toHaveCount(1);
    expect(`.o_menu_systray .o_nav_entry:first`).toHaveText("Working offline");

    await setOffline(false);
    expect(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).toHaveCount(0);
});

test.tags("mobile");
test("offline systray item: basic rendering (mobile)", async () => {
    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    await mountWithCleanup(WebClient);
    expect(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).toHaveCount(0);
    await setOffline(true);

    expect(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).toHaveCount(1);
    expect(`.o_menu_systray .o_nav_entry [data-icon='link_off']:first`).toHaveAttribute(
        "data-tooltip",
        "Working offline"
    );

    await setOffline(false);
    expect(`.o_menu_systray .o_nav_entry[data-icon='link_off']`).toHaveCount(0);
});

test.tags("desktop");
test("offline systray item: click to check connection (desktop)", async () => {
    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    onRpc("/web/webclient/version_info", async () => {
        expect.step("version_info");
        return true;
    });
    await mountWithCleanup(WebClient);
    await setOffline(true);

    await contains(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).click();
    expect.verifySteps(["version_info"]);
    expect(getService(OfflinePlugin).isOffline()).toBe(false);
    expect(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).toHaveCount(0);
});

test.tags("mobile");
test("offline systray item: click to check connection (mobile)", async () => {
    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    onRpc("/web/webclient/version_info", async () => {
        expect.step("version_info");
        return true;
    });
    await mountWithCleanup(WebClient);
    await setOffline(true);

    await contains(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).click();
    expect.verifySteps(["version_info"]);
    expect(getService(OfflinePlugin).isOffline()).toBe(false);
    expect(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).toHaveCount(0);
});

test.tags("desktop");
test("scheduledORM", async () => {
    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    onRpc("/web/webclient/version_info", () => new Response("", { status: 502 }), { pure: true });
    await mountWithCleanup(WebClient);
    patchWithCleanup(getService("action"), {
        async doAction(action, options) {
            expect.step({ action, options });
        },
    });
    await runAllTimers(); // execute time, wait for the start syncORM
    await getService(OfflinePlugin).setAvailableOffline(22, "form", { resId: false });
    await setOffline(true);

    getService(OfflinePlugin).scheduleORM(
        "partner",
        "web_save_offline",
        [[]],
        {},
        {
            extras: {
                actionId: 22,
                actionName: "Contacts",
                viewType: "form",
                changes: { name: "plop", phone: "2233" },
                displayName: "Nice plop",
                timeStamp: 1,
            },
        }
    );
    getService(OfflinePlugin).scheduleORM(
        "partner",
        "web_save_offline",
        [[22]],
        {},
        {
            extras: {
                actionId: 22,
                actionName: "Contacts",
                viewType: "form",
                changes: { phone: "667788" },
                originalValues: { phone: "2244" },
                displayName: "Plop22",
                timeStamp: 20,
            },
        }
    );
    getService(OfflinePlugin).scheduleORM(
        "lead",
        "web_save_offline",
        [[]],
        {},
        {
            extras: {
                actionId: 33,
                actionName: "CRM",
                viewType: "kanban_quick_create",
                changes: { name: "Harold Bohy", email: "hab@odoo.com" },
                displayName: "Harold Bohy",
                timeStamp: 30,
            },
        }
    );

    await animationFrame();
    expect(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).toHaveCount(1);
    expect(queryAllTexts`.o_menu_systray .o_nav_entry`).toEqual(["Working offline", ""]);
    await contains(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).click();
    expect(".o-dropdown--menu:visible").toHaveCount(1, { message: "dropdown should be visible" });
    expect(`.o-dropdown--menu .o-dropdown-item`).toHaveCount(3);
    expect(queryAllTexts`.o-dropdown--menu .o_offline_systray_content div`).toEqual(
        [
            "CONTACTS",
            "Nice plop",
            "Created",
            "",
            "Plop22",
            "Edited",
            "",
            "CRM",
            "Harold Bohy",
            "Created",
            "",
        ],
        { message: "The scheduled orm are grouped by action Name!" }
    );
    expect(`.o-dropdown--menu .o-dropdown-item:not(.o_cursor_auto)`).toHaveCount(1, {
        message: "We can click on the one with viewType 'form' and previously visited",
    });
    // The one that is not viewType form, can't be clicked on, and have text muted !
    // The one that is not previously visited, can't be clickend on, and have text muted !
    expect(`.o-dropdown--menu .o-dropdown-item.o_cursor_auto`).toHaveCount(2);
    expect(`.o-dropdown--menu .o-dropdown-item div.text-muted`).toHaveCount(2);

    // remove one.
    await contains(`.o-dropdown--menu .o-dropdown-item:nth-child(3) button.btn`).click();
    await contains(`.modal-dialog .modal-footer button.btn-primary`).click();
    expect(`.o-dropdown--menu .o-dropdown-item`).toHaveCount(2);
    expect(queryAllTexts`.o-dropdown--menu .o_offline_systray_content div`).toEqual([
        "CONTACTS",
        "Nice plop",
        "Created",
        "",
        "CRM",
        "Harold Bohy",
        "Created",
        "",
    ]);

    // click on one
    await contains(`.o-dropdown--menu .o-dropdown-item`).click();
    expect.verifySteps([
        {
            action: 22,
            options: {
                clearBreadcrumbs: true,
                props: {
                    offlineId: "a351d2fe",
                    resId: undefined,
                },
                viewType: "form",
            },
        },
    ]);
});

test.tags("desktop");
test("html field changes are only shown in tooltip in debug mode", async () => {
    const setOffline = mockOffline();
    onRpc("/web/webclient/version_info", () => new Response("", { status: 502 }), { pure: true });
    await mountWithCleanup(WebClient);
    await runAllTimers();
    await setOffline(true);

    const scheduleTodo = (name, timeStamp) =>
        getService(OfflinePlugin).scheduleORM(
            "project.task",
            "web_save_offline",
            [[]],
            {},
            {
                extras: {
                    actionId: 22,
                    actionName: "To-do",
                    viewType: "form",
                    changes: { name, description: "<p>Some <b>html</b></p>" },
                    htmlFields: ["description"],
                    displayName: name,
                    timeStamp,
                },
            }
        );

    scheduleTodo("test 1", 1);
    await animationFrame();
    await contains(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).click();
    await hover(".o-dropdown--menu .o-dropdown-item [data-tooltip-info]");
    await runAllTimers();
    expect(".o-tooltip").toHaveText(/name: test 1/);
    expect(".o-tooltip").not.toHaveText(/description/);

    serverState.debug = "1";
    // debug mode isn't reactive: schedule another change to recompute the items
    scheduleTodo("test 2", 2);
    await animationFrame();
    await hover(".o-dropdown--menu .o-dropdown-item:last [data-tooltip-info]");
    await runAllTimers();
    expect(".o-tooltip").toHaveText(/name: test 2/);
    expect(".o-tooltip").toHaveText(/description: <p>Some <b>html<\/b><\/p>/);
});

test.tags("desktop");
test("scheduledORM: inError", async () => {
    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    onRpc("/web/webclient/version_info", () => new Response("", { status: 502 }), { pure: true });
    await mountWithCleanup(WebClient);
    await runAllTimers(); // execute time, wait for the start syncORM
    await setOffline(true);

    getService(OfflinePlugin).scheduleORM(
        "partner",
        "web_save_offline",
        [[]],
        {},
        {
            extras: {
                actionId: 22,
                actionName: "Contacts",
                viewType: "form",
                changes: { name: "plop", phone: "2233" },
                displayName: "Nice plop",
                timeStamp: 1,
            },
        }
    );

    getService(OfflinePlugin).scheduleORM(
        "lead",
        "web_save_offline",
        [[]],
        {},
        {
            extras: {
                actionId: 33,
                actionName: "CRM",
                viewType: "kanban_quick_create",
                changes: { name: "Cedric Lards Ennais", email: "cla@odoo.com" },
                displayName: "Cedric Lards Ennais",
                timeStamp: 40,
                error: "This is an error message",
            },
        }
    );

    await animationFrame();
    expect(`.o_menu_systray .o_nav_entry [data-icon='error']`).toHaveCount(1);
    expect(queryAllTexts`.o_menu_systray .o_nav_entry`).toEqual(["Working offline", ""]);
    await contains(`.o_menu_systray .o_nav_entry [data-icon='error']`).click();
    expect(".o-dropdown--menu:visible").toHaveCount(1, { message: "dropdown should be visible" });
    expect(`.o-dropdown--menu .o-dropdown-item`).toHaveCount(2);
    expect(queryAllTexts`.o-dropdown--menu .o_offline_systray_content div`).toEqual([
        "CONTACTS",
        "Nice plop",
        "Created",
        "",
        "CRM",
        "Cedric Lards Ennais",
        "Created",
        "",
    ]);
    expect(`.o-dropdown--menu .o-dropdown-item [data-icon='error']`).toHaveCount(1);
    expect(`.o-dropdown--menu .o-dropdown-item div.text-danger`).toHaveCount(1);
    expect(queryAllTexts`.o-dropdown--menu .o-dropdown-item div.text-danger`).toEqual([
        "Cedric Lards Ennais",
    ]);
    expect(`.o-dropdown--menu .o-dropdown-item div.text-danger`).toHaveAttribute("data-tooltip");
});

test.tags("mobile");
test("scheduledORM: mobile", async () => {
    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    onRpc("/web/webclient/version_info", () => new Response("", { status: 502 }), { pure: true });
    await mountWithCleanup(WebClient);
    patchWithCleanup(getService("action"), {
        async doAction(action, options) {
            expect.step({ action, options });
        },
    });
    await runAllTimers(); // execute time, wait for the start syncORM
    await getService(OfflinePlugin).setAvailableOffline(22, "form", { resId: false });
    await setOffline(true);

    getService(OfflinePlugin).scheduleORM(
        "partner",
        "web_save_offline",
        [[]],
        {},
        {
            extras: {
                actionId: 22,
                actionName: "Contacts",
                viewType: "form",
                changes: { name: "plop", phone: "2233" },
                displayName: "Nice plop",
                timeStamp: 1,
            },
        }
    );
    getService(OfflinePlugin).scheduleORM(
        "partner",
        "web_save_offline",
        [[22]],
        {},
        {
            extras: {
                actionId: 22,
                actionName: "Contacts",
                viewType: "form",
                changes: { phone: "667788" },
                originalValues: { phone: "2244" },
                displayName: "Plop22",
                timeStamp: 20,
            },
        }
    );
    getService(OfflinePlugin).scheduleORM(
        "lead",
        "web_save_offline",
        [[]],
        {},
        {
            extras: {
                actionId: 33,
                actionName: "CRM",
                viewType: "kanban_quick_create",
                changes: { name: "Harold Bohy", email: "hab@odoo.com" },
                displayName: "Harold Bohy",
                timeStamp: 30,
            },
        }
    );

    await animationFrame();
    expect(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).toHaveCount(1);
    expect(queryAllTexts`.o_menu_systray .o_nav_entry`).toEqual(["", ""], {
        message: "no text on mobile",
    });
    await contains(`.o_menu_systray .o_nav_entry [data-icon='link_off']`).click();
    await animationFrame();
    expect(".o-dropdown--menu:visible").toHaveCount(1, { message: "dropdown should be visible" });
    expect(`.o-dropdown--menu .o-dropdown-item`).toHaveCount(3);
    expect(queryAllTexts`.o-dropdown--menu .o_offline_systray_content div`).toEqual(
        [
            "CONTACTS",
            "Nice plop",
            "Created",
            "",
            "Plop22",
            "Edited",
            "",
            "CRM",
            "Harold Bohy",
            "Created",
            "",
        ],
        { message: "The scheduled orm are grouped by action Name!" }
    );
    expect(`.o-dropdown--menu .o-dropdown-item:not(.o_cursor_auto)`).toHaveCount(1, {
        message: "We can click on the one with viewType 'form' and previously visited",
    });
    // The one that is not viewType form, can't clicked on, and have text muted !
    expect(`.o-dropdown--menu .o-dropdown-item.o_cursor_auto`).toHaveCount(2);
    expect(`.o-dropdown--menu .o-dropdown-item div.text-muted`).toHaveCount(2);

    // remove one.
    await contains(`.o-dropdown--menu .o-dropdown-item:nth-child(3) button.btn`).click();
    await contains(`.modal-dialog .modal-footer button.btn-primary`).click();
    expect(`.o-dropdown--menu .o-dropdown-item`).toHaveCount(2);
    expect(queryAllTexts`.o-dropdown--menu .o_offline_systray_content div`).toEqual([
        "CONTACTS",
        "Nice plop",
        "Created",
        "",
        "CRM",
        "Harold Bohy",
        "Created",
        "",
    ]);

    // click on one
    await contains(`.o-dropdown--menu .o-dropdown-item`).click();
    expect.verifySteps([
        {
            action: 22,
            options: {
                clearBreadcrumbs: true,
                props: {
                    offlineId: "a351d2fe",
                    resId: undefined,
                },
                viewType: "form",
            },
        },
    ]);
});

test.tags("mobile");
test("scheduledORM: inError mobile", async () => {
    const setOffline = mockOffline((route) => expect.step(`offline: ${route}`));
    onRpc("/web/webclient/version_info", () => new Response("", { status: 502 }), { pure: true });
    await mountWithCleanup(WebClient);
    await runAllTimers(); // execute time, wait for the start syncORM
    await setOffline(true);

    getService(OfflinePlugin).scheduleORM(
        "partner",
        "web_save_offline",
        [[]],
        {},
        {
            extras: {
                actionId: 22,
                actionName: "Contacts",
                viewType: "form",
                changes: { name: "plop", phone: "2233" },
                displayName: "Nice plop",
                timeStamp: 1,
            },
        }
    );

    getService(OfflinePlugin).scheduleORM(
        "lead",
        "web_save_offline",
        [[]],
        {},
        {
            extras: {
                actionId: 33,
                actionName: "CRM",
                viewType: "kanban_quick_create",
                changes: { name: "Cedric Lards Ennais", email: "cla@odoo.com" },
                displayName: "Cedric Lards Ennais",
                timeStamp: 40,
                error: true,
            },
        }
    );

    await animationFrame();
    expect(`.o_menu_systray .o_nav_entry [data-icon='error']`).toHaveCount(1);
    expect(queryAllTexts`.o_menu_systray .o_nav_entry`).toEqual(["", ""], {
        message: "no text in mobile",
    });
    await contains(`.o_menu_systray .o_nav_entry [data-icon='error']`).click();
    await animationFrame();
    expect(".o-dropdown--menu:visible").toHaveCount(1, { message: "dropdown should be visible" });
    expect(`.o-dropdown--menu .o-dropdown-item`).toHaveCount(2);
    expect(queryAllTexts`.o-dropdown--menu .o_offline_systray_content div`).toEqual([
        "CONTACTS",
        "Nice plop",
        "Created",
        "",
        "CRM",
        "Cedric Lards Ennais",
        "Created",
        "",
    ]);
    expect(`.o-dropdown--menu .o-dropdown-item [data-icon='error']`).toHaveCount(1);
    expect(`.o-dropdown--menu .o-dropdown-item div.text-danger`).toHaveCount(1);
    expect(queryAllTexts`.o-dropdown--menu .o-dropdown-item div.text-danger`).toEqual([
        "Cedric Lards Ennais",
    ]);
});
