import {
    click,
    contains,
    defineMailModels,
    listenStoreFetch,
    MENU_ACTIVE_IDS,
    openMessagingMenu,
    patchUiSize,
    setupChatHub,
    start,
    startServer,
    waitStoreFetch,
} from "@mail/../tests/mail_test_helpers";
import { CHAT_HUB_KEY } from "@mail/core/common/chat_hub_model";
import { describe, test, tick } from "@odoo/hoot";
import { getService } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

test("chat window does not fetch messages if hidden", async () => {
    const pyEnv = await startServer();
    const [channeId1, channelId2, channelId3] = pyEnv["discuss.channel"].create([{}, {}, {}]);
    pyEnv["mail.message"].create([
        {
            body: "Orange",
            res_id: channeId1,
            message_type: "comment",
            model: "discuss.channel",
        },
        {
            body: "Apple",
            res_id: channelId2,
            message_type: "comment",
            model: "discuss.channel",
        },
        {
            body: "Banana",
            res_id: channelId3,
            message_type: "comment",
            model: "discuss.channel",
        },
    ]);
    patchUiSize({ width: 900 }); // enough for 2 open chat windows max
    listenStoreFetch("/discuss/channel/messages");
    setupChatHub({ opened: [channelId3, channelId2, channeId1] });
    await start();
    await contains(".o-mail-ChatWindow", { count: 2 });
    await contains(".o-mail-ChatBubble", { count: 1 });
    await contains(".o-mail-Message-content:text('Banana')");
    await contains(".o-mail-Message-content:text('Apple')");
    await contains(".o-mail-Message-content:contains('Orange')", { count: 0 });
    await waitStoreFetch(["/discuss/channel/messages", "/discuss/channel/messages"]);
});

test("click on hidden chat window should fetch its messages", async () => {
    const pyEnv = await startServer();
    const [channeId1, channelId2, channelId3] = pyEnv["discuss.channel"].create([{}, {}, {}]);
    pyEnv["mail.message"].create([
        {
            body: "Orange",
            res_id: channeId1,
            message_type: "comment",
            model: "discuss.channel",
        },
        {
            body: "Apple",
            res_id: channelId2,
            message_type: "comment",
            model: "discuss.channel",
        },
        {
            body: "Banana",
            res_id: channelId3,
            message_type: "comment",
            model: "discuss.channel",
        },
    ]);
    patchUiSize({ width: 900 }); // enough for 2 open chat windows max
    setupChatHub({ opened: [channelId3, channelId2, channeId1] });
    listenStoreFetch("/discuss/channel/messages");
    await start();
    await contains(".o-mail-ChatWindow", { count: 2 });
    await contains(".o-mail-ChatBubble", { count: 1 });
    await contains(".o-mail-Message-content:text('Banana')");
    await contains(".o-mail-Message-content:text('Apple')");
    await contains(".o-mail-Message-content:contains('Orange')", { count: 0 });
    await waitStoreFetch(["/discuss/channel/messages", "/discuss/channel/messages"]);
    await click(".o-mail-ChatBubble");
    await contains(".o-mail-Message-content:text('Orange')");
    await contains(".o-mail-Message-content:text('Banana')");
    await contains(".o-mail-Message-content:contains('Apple')", { count: 0 });
    await waitStoreFetch(["/discuss/channel/messages"]);
});

test("chat windows stay open when another tab removes the chat hub entry", async () => {
    const pyEnv = await startServer();
    const [channelId] = pyEnv["discuss.channel"].create([{ name: "General" }, { name: "Sales" }]);
    patchUiSize({ width: 900 }); // enough for 2 open chat windows max
    setupChatHub({ opened: [channelId] });
    await start();
    await contains(".o-mail-ChatWindow:has(:text('General'))");
    window.dispatchEvent(new StorageEvent("storage", { key: CHAT_HUB_KEY, newValue: null }));
    await tick();
    await getService("mail.store").chatHub.loadMutex.getUnlockedDef();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem-name:text('Sales')");
    await contains(".o-mail-ChatWindow", { count: 2 });
    await contains(".o-mail-ChatWindow:has(:text('General'))");
    await contains(".o-mail-ChatWindow:has(:text('Sales'))");
});

test("unreadable chat hub entry does not block opening chat windows", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    localStorage.setItem(CHAT_HUB_KEY, "null");
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem-name:text('General')");
    await contains(".o-mail-ChatWindow:has(:text('General'))");
});
