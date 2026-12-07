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
import { defineSMSModels } from "@sms/../tests/sms_test_helpers";
import { mockService, serverState } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineSMSModels();

test("mark as read", async () => {
    const pyEnv = await startServer();
    createNotifiedMessage(
        pyEnv,
        { message_type: "sms", model: "res.partner", res_id: serverState.partnerId },
        "sms",
        ["exception"]
    );
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await waitFor(".o-mail-NotificationItem:count(1)");
    await triggerEvents(".o-mail-NotificationItem", ["mouseenter"], { text: "" });
    await waitFor(".o-mail-NotificationItem [title='Mark As Read']:count(1)");
    await contains(".o-mail-NotificationItem-text", {
        text: "An error occurred when sending an SMS on “Mitchell Admin”",
    });
    await click(".o-mail-NotificationItem [title='Mark As Read']");
    await waitForNone(".o-mail-NotificationItem");
});

test("notifications grouped by notification_type", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({});
    createNotifiedMessage(
        pyEnv,
        { message_type: "sms", model: "res.partner", res_id: partnerId },
        "sms",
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
            [".o-mail-NotificationItem-name", { text: "SMS Failure: Contact" }],
            [".o-mail-NotificationItem-counter", { text: "2" }],
            [".o-mail-NotificationItem-text", { text: "An error occurred when sending an SMS" }],
        ],
    });
});

test("grouped notifications by document model", async () => {
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([{}, {}]);
    for (const res_id of [partnerId_1, partnerId_2]) {
        createNotifiedMessage(pyEnv, { message_type: "sms", model: "res.partner", res_id }, "sms", [
            "exception",
        ]);
    }
    mockService("action", {
        doAction(action) {
            expect.step("do_action");
            expect(action.name).toBe("SMS Failures");
            expect(action.type).toBe("ir.actions.act_window");
            expect(action.view_mode).toBe("kanban,list,form");
            expect(action.views).toEqual([
                [false, "kanban"],
                [false, "list"],
                [false, "form"],
            ]);
            expect(action.target).toBe("current");
            expect(action.res_model).toBe("res.partner");
            expect(action.domain).toEqual([["message_has_sms_error", "=", true]]);
        },
    });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHAT);
    await click(".o-mail-NotificationItem", {
        text: "SMS Failure: Contact",
        contains: [".badge", { text: "2" }],
    });
    await expect.waitForSteps(["do_action"]);
});
