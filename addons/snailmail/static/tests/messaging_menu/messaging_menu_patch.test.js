import {
    click,
    contains,
    createNotifiedMessage,
    openMessagingMenu,
    start,
    startServer,
    triggerEvents,
    MENU_ACTIVE_IDS,
} from "@mail/../tests/mail_test_helpers";
import { describe, expect, test } from "@odoo/hoot";
import { waitFor, waitForNone } from "@odoo/hoot-dom";
import { defineSnailmailModels } from "@snailmail/../tests/snailmail_test_helpers";
import { mockService, serverState } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineSnailmailModels();

test("mark as read", async () => {
    const pyEnv = await startServer();
    createNotifiedMessage(
        pyEnv,
        { message_type: "snailmail", model: "res.partner", res_id: serverState.partnerId },
        "snail",
        ["exception"]
    );
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await waitFor(".o-mail-NotificationItem:count(1)");
    await triggerEvents(".o-mail-NotificationItem", ["mouseenter"]);
    await contains(".o-mail-NotificationItem-text", {
        text: "An error occurred when sending a letter with Snailmail on “Mitchell Admin”",
    });
    await click(".o-mail-NotificationItem [title='Mark As Read']");
    await waitForNone(".o-mail-NotificationItem");
});

test("notifications grouped by notification_type", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    createNotifiedMessage(
        pyEnv,
        { message_type: "snailmail", model: "res.partner", res_id: partnerId },
        "snail",
        ["exception", "exception"]
    );
    createNotifiedMessage(
        pyEnv,
        { message_type: "email", model: "res.partner", res_id: partnerId },
        "email",
        ["exception", "exception"]
    );
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await waitFor(".o-mail-NotificationItem:count(2)");
    await contains(":nth-child(1 of .o-mail-NotificationItem)", {
        contains: [
            [".o-mail-NotificationItem-name", { text: "Email Failure: Contact" }],
            [".o-mail-NotificationItem-counter", { text: "2" }],
            [".o-mail-NotificationItem-text", { text: "An error occurred when sending an email" }],
        ],
    });
    await contains(":nth-child(2 of .o-mail-NotificationItem)", {
        contains: [
            [".o-mail-NotificationItem-name", { text: "Snailmail Failure: Contact" }],
            [".o-mail-NotificationItem-counter", { text: "2" }],
            [
                ".o-mail-NotificationItem-text",
                { text: "An error occurred when sending a letter with Snailmail." },
            ],
        ],
    });
});

test("grouped notifications by document model", async (assert) => {
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([{}, {}]);
    for (const res_id of [partnerId_1, partnerId_2]) {
        createNotifiedMessage(
            pyEnv,
            { message_type: "snailmail", model: "res.partner", res_id },
            "snail",
            ["exception"]
        );
    }
    mockService("action", {
        doAction(action) {
            expect.step("do_action");
            expect(action.name).toBe("Snailmail Failures");
            expect(action.type).toBe("ir.actions.act_window");
            expect(action.view_mode).toBe("kanban,list,form");
            expect(JSON.stringify(action.views)).toBe(
                JSON.stringify([
                    [false, "kanban"],
                    [false, "list"],
                    [false, "form"],
                ])
            );
            expect(action.target).toBe("current");
            expect(action.res_model).toBe("res.partner");
            expect(JSON.stringify(action.domain)).toBe(
                JSON.stringify([["message_ids.snailmail_error", "=", true]])
            );
        },
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await contains(".o-mail-NotificationItem", { text: "Snailmail Failure: Contact" });
    await contains(".o-mail-NotificationItem-counter", { text: "2" });
    await click(".o-mail-NotificationItem");
    await expect.waitForSteps(["do_action"]);
});
