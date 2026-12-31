import {
    defineLivechatModels,
    loadDefaultEmbedConfig,
} from "@im_livechat/../tests/livechat_test_helpers";
import { expirableStorage } from "@im_livechat/core/common/expirable_storage";
import {
    click,
    contains,
    inputFiles,
    insertText,
    listenStoreFetch,
    onRpcBefore,
    setupChatHub,
    start,
    startServer,
    STORE_FETCH_ROUTES,
    triggerHotkey,
    userContext,
    waitStoreFetch,
} from "@mail/../tests/mail_test_helpers";
import { describe, expect, getFixture, test } from "@odoo/hoot";
import { Deferred } from "@odoo/hoot-dom";
import {
    asyncStep,
    Command,
    onRpc,
    serverState,
    waitForSteps,
} from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineLivechatModels();

test("persisted session history", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor 11" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
        channel_type: "livechat",
        livechat_channel_id: livechatChannelId,
        livechat_operator_id: serverState.partnerId,
    });
    expirableStorage.setItem(
        "im_livechat.saved_state",
        JSON.stringify({
            store: { "discuss.channel": [{ id: channelId }] },
            persisted: true,
            livechatUserId: serverState.publicUserId,
        })
    );
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Old message in history",
        res_id: channelId,
        model: "discuss.channel",
        message_type: "comment",
    });
    setupChatHub({ opened: [channelId] });
    await start({
        authenticateAs: { ...pyEnv["mail.guest"].read(guestId)[0], _name: "mail.guest" },
    });
    await contains(".o-mail-Message-content", { text: "Old message in history" });
});

test("previous operator prioritized", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const userId = pyEnv["res.users"].create({ name: "John Doe", im_status: "online" });
    const previousOperatorId = pyEnv["res.partner"].create({
        name: "John Doe",
        user_ids: [userId],
    });
    pyEnv["im_livechat.channel"].write([livechatChannelId], { user_ids: [Command.link(userId)] });
    expirableStorage.setItem("im_livechat_previous_operator", JSON.stringify(previousOperatorId));
    await start({ authenticateAs: false });
    await click(".o-livechat-LivechatButton");
    await contains(".o-mail-Message-author", { text: "John Doe" });
});

test("Only necessary requests are made when creating a new chat", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const operatorPartnerId = serverState.partnerId;
    onRpcBefore((route, args) => {
        if (!route.includes("assets") && !STORE_FETCH_ROUTES.includes(route)) {
            asyncStep(`${route} - ${JSON.stringify(args)}`);
        }
    });
    listenStoreFetch(undefined, { logParams: ["init_livechat"] });
    await start({ authenticateAs: false });
    await contains(".o-livechat-LivechatButton");
    await waitStoreFetch([
        "failures", // called because mail/core/web is loaded in test bundle
        "systray_get_activities", // called because mail/core/web is loaded in test bundle
        "init_messaging",
        ["init_livechat", livechatChannelId],
    ]);
    await click(".o-livechat-LivechatButton");
    await contains(".o-mail-Message", { text: "Hello, how may I help you?" });
    await waitForSteps([
        `/im_livechat/get_session - ${JSON.stringify({
            channel_id: livechatChannelId,
            previous_operator_id: null,
            persisted: false,
        })}`,
    ]);
    await insertText(".o-mail-Composer-input", "Hello!");
    await waitForSteps([]);
    await triggerHotkey("Enter");
    await contains(".o-mail-Message", { text: "Hello!" });
    const [threadId] = pyEnv["discuss.channel"].search([], { order: "id DESC" });
    await waitStoreFetch(
        [
            "failures", // called because mail/core/web is loaded in test bundle
            "systray_get_activities", // called because mail/core/web is loaded in test bundle
            "init_messaging",
        ],
        {
            stepsBefore: [
                `/im_livechat/get_session - ${JSON.stringify({
                    channel_id: livechatChannelId,
                    previous_operator_id: operatorPartnerId,
                    persisted: true,
                })}`,
                `/mail/message/post - ${JSON.stringify({
                    post_data: {
                        body: "Hello!",
                        email_add_signature: true,
                        message_type: "comment",
                        subtype_xmlid: "mail.mt_comment",
                    },
                    thread_id: threadId,
                    thread_model: "discuss.channel",
                    context: { ...userContext(), temporary_id: 0.8200000000000001 },
                })}`,
            ],
        }
    );
});

test("do not create new thread when operator answers to visitor", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor 11" });
    onRpc("/im_livechat/get_session", async () => asyncStep("/im_livechat/get_session"));
    onRpc("/mail/message/post", async () => asyncStep("/mail/message/post"));
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
        channel_type: "livechat",
        livechat_channel_id: livechatChannelId,
        livechat_operator_id: serverState.partnerId,
        create_uid: serverState.publicUserId,
    });
    setupChatHub({ opened: [channelId] });
    await start({
        authenticateAs: pyEnv["res.users"].search_read([["id", "=", serverState.userId]])[0],
    });
    await insertText(".o-mail-Composer-input", "Hello!");
    await triggerHotkey("Enter");
    await contains(".o-mail-Message", { text: "Hello!" });
    await waitForSteps(["/mail/message/post"]);
});

test("Only create one channel when posting multiple messages", async () => {
    const getSessionDeferred = new Deferred();
    await loadDefaultEmbedConfig();
    onRpc("/im_livechat/get_session", async (req) => {
        const { params } = await req.json();
        if (params.persisted) {
            await getSessionDeferred;
        }
        expect.step("/im_livechat/get_session");
    });
    onRpc("/mail/message/post", async (req) => {
        const { params } = await req.json();
        expect.step(`/mail/message/post - ${params.post_data.body}`);
    });
    await start({ authenticateAs: false });
    await click(".o-livechat-LivechatButton");
    await expect.waitForSteps(["/im_livechat/get_session"]);
    await insertText(".o-mail-Composer-input", "1");
    await click(".o-sendMessageActive");
    await contains(".o-mail-Composer-input", { value: "" });
    await insertText(".o-mail-Composer-input", "2");
    await click(".o-sendMessageActive");
    await contains(".o-mail-Composer-input", { value: "" });
    await insertText(".o-mail-Composer-input", "3");
    await click(".o-sendMessageActive");
    await contains(".o-mail-Composer-input", { value: "" });
    await expect.waitForSteps([]);
    getSessionDeferred.resolve();
    await expect.waitForSteps([
        "/im_livechat/get_session",
        "/mail/message/post - 1",
        "/mail/message/post - 2",
        "/mail/message/post - 3",
    ]);
});

test("Text being typed is kept when attaching a file to a new conversation", async () => {
    await loadDefaultEmbedConfig();
    await start({ authenticateAs: false });
    await click(".o-livechat-LivechatButton");
    await insertText(".o-mail-Composer-input", "Here is a picture");
    await inputFiles(".o-mail-Composer .o_input_file", [
        new File(["hello, world"], "text.txt", { type: "text/plain" }),
    ]);
    await contains(".o-mail-Thread:not([data-transient])");
    await contains(".o-mail-AttachmentContainer:contains(text.txt)");
    await contains(".o-mail-Composer-input", { value: "Here is a picture" });
});

test.tags("focus required");
test("Visitor can keep typing or use the page while the first message is sent", async () => {
    const getSessionDeferred = new Deferred();
    const postDeferred = new Deferred();
    await loadDefaultEmbedConfig();
    onRpc("/im_livechat/get_session", async (req) => {
        const { params } = await req.json();
        if (params.persisted) {
            expect.step("persist");
            await getSessionDeferred;
        }
    });
    onRpc("/mail/message/post", () => postDeferred);
    await start({ authenticateAs: false });
    const input = document.createElement("input");
    getFixture().append(input);
    await click(".o-livechat-LivechatButton");
    await insertText(".o-mail-Composer-input", "Hello!");
    await click(".o-sendMessageActive");
    await contains(".o-mail-Composer-input", { value: "" });
    await insertText(".o-mail-Composer-input", "Where is my order?");
    input.focus();
    getSessionDeferred.resolve();
    await contains(".o-mail-Thread:not([data-transient]) .o-mail-Message", { text: "Hello!" });
    await contains(".o-mail-Composer-input", { value: "Where is my order?" });
    expect(input).toBeFocused();
    await click(".o-sendMessageActive");
    postDeferred.resolve();
    await contains(".o-mail-Message", { text: "Where is my order?" });
    await contains(".o-mail-ChatWindow");
    await expect.waitForSteps(["persist"]);
});

test("Only create one channel when posting while the first line of a multi-line step is sent", async () => {
    const pyEnv = await startServer();
    const postDeferred = new Deferred();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const scriptId = pyEnv["chatbot.script"].create({
        operator_partner_id: serverState.odoobotId,
        title: "Bot",
    });
    pyEnv["chatbot.script.step"].create([
        {
            chatbot_script_id: scriptId,
            message: "Tell us what you need.",
            sequence: 1,
            step_type: "free_input_multi",
        },
        {
            chatbot_script_id: scriptId,
            message: "Thanks for the details!",
            sequence: 2,
            step_type: "text",
        },
    ]);
    pyEnv["im_livechat.channel.rule"].create({
        channel_id: livechatChannelId,
        chatbot_script_id: scriptId,
    });
    onRpc("/im_livechat/get_session", async (req) => {
        const { params } = await req.json();
        if (params.persisted) {
            expect.step("persist");
        }
    });
    onRpc("/mail/message/post", () => {
        expect.step("/mail/message/post");
        return postDeferred;
    });
    await start({ authenticateAs: false });
    await click(".o-livechat-LivechatButton");
    await contains(".o-mail-Message", { text: "Tell us what you need." });
    await insertText(".o-mail-Composer-input", "Line 1");
    await click(".o-sendMessageActive");
    await contains(".o-mail-Composer-input", { value: "" });
    await expect.waitForSteps(["persist", "/mail/message/post"]);
    await insertText(".o-mail-Composer-input", "Line 2");
    await click(".o-sendMessageActive");
    await contains(".o-mail-Message", { text: "Line 2" });
    postDeferred.resolve();
    await contains(".o-mail-Thread:not([data-transient]) .o-mail-Message", { text: "Line 1" });
    await contains(".o-mail-Thread:not([data-transient]) .o-mail-Message", { text: "Line 2" });
    await expect.waitForSteps(["/mail/message/post"]);
});

test("Only create one channel when posting multiple lines on chat bot multi-line step", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const scriptId = pyEnv["chatbot.script"].create({
        operator_partner_id: serverState.odoobotId,
        title: "Bot",
    });
    pyEnv["chatbot.script.step"].create([
        {
            chatbot_script_id: scriptId,
            message: "Tell us what you need.",
            sequence: 1,
            step_type: "free_input_multi",
        },
        {
            chatbot_script_id: scriptId,
            message: "Thanks for the details!",
            sequence: 2,
            step_type: "text",
        },
    ]);
    pyEnv["im_livechat.channel.rule"].create({
        channel_id: livechatChannelId,
        chatbot_script_id: scriptId,
    });
    onRpc("/im_livechat/get_session", async (req) => {
        const { params } = await req.json();
        if (params.persisted) {
            expect.step("persist");
        }
    });
    onRpc("/mail/message/post", async (req) => {
        const { params } = await req.json();
        expect.step(`/mail/message/post - ${params.post_data.body}`);
    });
    await start({ authenticateAs: false });
    await click(".o-livechat-LivechatButton");
    await contains(".o-mail-Message", { text: "Tell us what you need." });
    // Lines are posted before the multi-line step is completed.
    for (const line of ["Line 1", "Line 2", "Line 3"]) {
        await insertText(".o-mail-Composer-input", line);
        await click(".o-sendMessageActive");
        await contains(".o-mail-Message", { text: line });
        await contains(".o-mail-Composer-input", { value: "" });
    }
    await expect.waitForSteps([
        "persist",
        "/mail/message/post - Line 1",
        "/mail/message/post - Line 2",
        "/mail/message/post - Line 3",
    ]);
});
