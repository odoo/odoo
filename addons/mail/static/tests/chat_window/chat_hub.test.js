import {
    click,
    contains,
    defineMailModels,
    listenStoreFetch,
    patchUiSize,
    setupChatHub,
    start,
    startServer,
    waitStoreFetch,
} from "@mail/../tests/mail_test_helpers";
import { describe, test } from "@odoo/hoot";
import { CHAT_HUB_KEY } from "@mail/core/common/chat_hub_model";
import { browser } from "@web/core/browser/browser";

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

test("removing chat hub from local storage closes chat windows", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    setupChatHub({ opened: [channelId] });
    await start();
    await contains(".o-mail-ChatWindow");
    browser.localStorage.removeItem(CHAT_HUB_KEY);
    await contains(".o-mail-ChatWindow", { count: 0 });
});
