import { waitForChannels, waitUntilSubscribe } from "@bus/../tests/bus_test_helpers";

import {
    defineLivechatModels,
    loadDefaultEmbedConfig,
    postLivechatMessage,
} from "@im_livechat/../tests/livechat_test_helpers";
import { expirableStorage } from "@im_livechat/core/common/expirable_storage";
import { GUEST_TOKEN_STORAGE_KEY } from "@im_livechat/embed/common/misc";
import {
    click,
    contains,
    editInput,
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
import {
    containsTextInComposer,
    insertTextInComposer,
} from "@mail/../tests/mail_test_helpers_composer";
import { describe, expect, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import {
    Command,
    destroyApp,
    makeServerError,
    onRpc,
    serverState,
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
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    await click(".o-livechat-LivechatButton");
    await contains(".o-mail-Message-author", { text: "John Doe" });
});

test("Only necessary requests are made when creating a new chat", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const operatorPartnerId = serverState.partnerId;
    onRpcBefore((route, args) => {
        if (!route.includes("assets") && !STORE_FETCH_ROUTES.includes(route)) {
            expect.step(`${route} - ${JSON.stringify(args)}`);
        }
    });
    listenStoreFetch(undefined, { logParams: ["init_livechat"] });
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    await waitFor(".o-livechat-LivechatButton:count(1)");
    await waitStoreFetch([
        "init_messaging",
        // Called because mail/core/public_web is loaded in test bundle, and it cannot be
        // restricted to logged in users.
        "/mail/messaging_menu/initialize_counters",
        ["init_livechat", livechatChannelId],
    ]);
    await click(".o-livechat-LivechatButton");
    await contains(".o-mail-Message", { text: "Hello, how may I help you?" });
    await expect.waitForSteps([
        `/im_livechat/get_session - ${JSON.stringify({
            channel_id: livechatChannelId,
            previous_operator_id: null,
            persisted: false,
        })}`,
    ]);
    await insertTextInComposer(".o-mail-Composer", "Hello!");
    await expect.waitForSteps([]);
    const subscribed = waitUntilSubscribe();
    await triggerHotkey("Enter");
    await subscribed;
    await contains(".o-mail-Message", { text: "Hello!" });
    const [threadId] = pyEnv["discuss.channel"].search([], { order: "id DESC" });
    await expect.waitForSteps([
        `/im_livechat/get_session - ${JSON.stringify({
            channel_id: livechatChannelId,
            previous_operator_id: operatorPartnerId,
            persisted: true,
        })}`,
        `/mail/message/post - ${JSON.stringify({
            post_data: {
                body: "<div>Hello!</div>",
                email_add_signature: true,
                message_type: "comment",
                subtype_xmlid: "mail.mt_comment",
            },
            thread_id: threadId,
            thread_model: "discuss.channel",
            context: { ...userContext(), temporary_id: 0.8200000000000001 },
        })}`,
        "store fetch: /mail/message/translate/languages",
    ]);
});

test("do not create new thread when operator answers to visitor", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor 11" });
    onRpc("/im_livechat/get_session", async () => expect.step("/im_livechat/get_session"));
    onRpc("/mail/message/post", async () => expect.step("/mail/message/post"));
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId }),
        ],
        channel_type: "livechat",
        livechat_channel_id: livechatChannelId,
        create_uid: serverState.publicUserId,
    });
    setupChatHub({ opened: [channelId] });
    await start({
        authenticateAs: pyEnv["res.users"].search_read([["id", "=", serverState.userId]])[0],
    });
    await postLivechatMessage("Hello!");
    await contains(".o-mail-Message", { text: "Hello!" });
    await expect.waitForSteps(["/mail/message/post"]);
});

test("Only create one channel when posting multiple messages", async () => {
    const getSessionResolvers = Promise.withResolvers();
    await loadDefaultEmbedConfig();
    onRpc("/im_livechat/get_session", async (req) => {
        const { params } = await req.json();
        if (params.persisted) {
            await getSessionResolvers.promise;
        }
        expect.step("/im_livechat/get_session");
    });
    onRpc("/mail/message/post", async (req) => {
        const { params } = await req.json();
        expect.step(`/mail/message/post - ${params.post_data.body}`);
    });
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    await click(".o-livechat-LivechatButton");
    await expect.waitForSteps(["/im_livechat/get_session"]);
    await insertTextInComposer(".o-mail-Composer", "1");
    await click(".o-sendMessageActive");
    await containsTextInComposer(".o-mail-Composer", "");
    await insertTextInComposer(".o-mail-Composer", "2");
    await click(".o-sendMessageActive");
    await containsTextInComposer(".o-mail-Composer", "");
    await insertTextInComposer(".o-mail-Composer", "3");
    await click(".o-sendMessageActive");
    await containsTextInComposer(".o-mail-Composer", "");
    await expect.waitForSteps([]);
    const subscribed = waitUntilSubscribe();
    getSessionResolvers.resolve();
    await subscribed;
    await expect.waitForSteps([
        "/im_livechat/get_session",
        "/mail/message/post - <div>1</div>",
        "/mail/message/post - <div>2</div>",
        "/mail/message/post - <div>3</div>",
    ]);
});

test("guest token channel is subscribed at start and unsubscribed at destroy", async () => {
    await startServer();
    await loadDefaultEmbedConfig();
    expirableStorage.setItem(GUEST_TOKEN_STORAGE_KEY, "abc");
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    await waitForChannels(["mail.guest_abc"]);
    destroyApp();
    await waitForChannels(["mail.guest_abc"], { operation: "delete" });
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
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    await click(".o-livechat-LivechatButton");
    await contains(".o-mail-Message", { text: "Tell us what you need." });
    // Lines are posted before the multi-line step is completed.
    for (const line of ["Line 1", "Line 2", "Line 3"]) {
        await insertTextInComposer(".o-mail-Composer", line);
        await click(".o-sendMessageActive");
        await contains(".o-mail-Message", { text: line });
        await containsTextInComposer(".o-mail-Composer", "");
    }
    await expect.waitForSteps([
        "persist",
        "/mail/message/post - <div>Line 1</div>",
        "/mail/message/post - <div>Line 2</div>",
        "/mail/message/post - <div>Line 3</div>",
    ]);
});

test("cancelling the upload of a chat bot answer enables the composer again", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const scriptId = pyEnv["chatbot.script"].create({
        operator_partner_id: serverState.odoobotId,
        title: "Bot",
    });
    pyEnv["chatbot.script.step"].create({
        chatbot_script_id: scriptId,
        message: "What do you need?",
        sequence: 1,
        step_type: "free_input_single",
    });
    pyEnv["im_livechat.channel.rule"].create({
        channel_id: livechatChannelId,
        chatbot_script_id: scriptId,
    });
    onRpcBefore("/mail/attachment/upload", () => new Promise(() => {})); // simulates an attachment upload that never completes
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    await click(".o-livechat-LivechatButton");
    await contains(".o-mail-Message", { text: "What do you need?" });
    await waitFor(".o-mail-Composer:not(.o-disabled) input[type=file]:count(1)");
    const file = new File(["hello, world"], "text.txt", { type: "text/plain" });
    await editInput(document.body, ".o-mail-Composer input[type=file]", [file]);
    await waitFor(".o-mail-Composer .o-mail-AttachmentContainer.o-isUploading:count(1)");
    await click(".o-mail-Composer button[title='Send']:enabled");
    await waitFor(".o-mail-Message .o-mail-AttachmentContainer.o-isUploading:count(1)");
    await waitFor(".o-mail-Composer.o-disabled:count(1)");
    await click(".o-mail-Message .o-mail-Attachment-unlink");
    await waitFor(".o-mail-Composer:not(.o-disabled):count(1)");
});

test("first message that failed to post can be retried", async () => {
    await startServer();
    await loadDefaultEmbedConfig();
    let failPost = true;
    onRpcBefore("/mail/message/post", (args) => {
        expect.step(`message_post: ${args.post_data.body}`);
        if (failPost) {
            throw makeServerError();
        }
    });
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    await click(".o-livechat-LivechatButton");
    await postLivechatMessage("Hello");
    await expect.waitForSteps(["message_post: <div>Hello</div>"]);
    await waitFor(
        ".o-mail-Message:has(:text('Hello')) button[title='Failed to post the message. Click to retry']:count(1)"
    );
    failPost = false;
    await click(".o-mail-Message button[title='Failed to post the message. Click to retry']");
    await expect.waitForSteps(["message_post: <div>Hello</div>"]);
    await waitFor(".o-mail-Message:has(:text('Hello')):not(:has(.opacity-50)):count(1)");
});
