import { waitUntilSubscribe } from "@bus/../tests/bus_test_helpers";
import {
    defineLivechatModels,
    loadDefaultEmbedConfig,
    postLivechatMessage,
} from "@im_livechat/../tests/livechat_test_helpers";
import { expirableStorage } from "@im_livechat/core/common/expirable_storage";
import {
    assertChatBubbleAndWindowImStatus,
    click,
    contains,
    dragBy,
    expectRectInFixture,
    getRectInFixture,
    inputFiles,
    mockGetMedia,
    onRpcBefore,
    patchUiSize,
    setupChatHub,
    start,
    startServer,
    triggerHotkey,
} from "@mail/../tests/mail_test_helpers";
import { Attachment } from "@mail/core/common/attachment_model";
import { DiscussChannel } from "@mail/discuss/core/common/discuss_channel_model";
import { describe, expect, mockFetch, test } from "@odoo/hoot";
import { waitFor, waitForNone, waitUntil } from "@odoo/hoot-dom";
import {
    Command,
    getService,
    patchWithCleanup,
    serverState,
    withUser,
} from "@web/../tests/web_test_helpers";
import { location } from "@web/core/browser/browser";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { patch } from "@web/core/utils/patch";
import { getOrigin } from "@web/core/utils/urls";
import { session } from "@web/session";

describe.current.tags("desktop");
defineLivechatModels();

test("internal users can upload file to temporary thread", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    const [partnerUser] = pyEnv["res.users"].search_read([["id", "=", serverState.partnerId]]);
    await start({ authenticateAs: partnerUser, waitUntilSubscribe: false });
    await click(".o-livechat-LivechatButton");
    const file = new File(["hello, world"], "text.txt", { type: "text/plain" });
    await waitFor(".o-mail-Composer:count(1)");
    await click(".o-mail-Composer button[title='More Actions']");
    await waitFor(".dropdown-item:contains('Attach files'):count(1)");
    await inputFiles(".o-mail-Composer .o_input_file", [file]);
    await waitFor(".o-mail-AttachmentContainer:not(.o-isUploading):contains(text.txt):count(1)");
    const subscribed = waitUntilSubscribe();
    await triggerHotkey("Enter");
    await subscribed;
    await waitFor(".o-mail-Message .o-mail-AttachmentContainer:contains(text.txt):count(1)");
});

test("The name of the conversation changes based on the agents' names", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    pyEnv["res.partner"].write(serverState.partnerId, { user_livechat_username: "MitchellOp" });
    const operatorUserId = serverState.userId;
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    await click(".o-livechat-LivechatButton");
    await contains(".o-mail-ChatWindow-header", { text: "MitchellOp" });
    const subscribed = waitUntilSubscribe();
    await postLivechatMessage("Hello World!");
    await subscribed;
    const [channelId] = pyEnv["discuss.channel"].search([
        ["channel_type", "=", "livechat"],
        [
            "channel_member_ids",
            "in",
            pyEnv["discuss.channel.member"].search([["guest_id", "=", pyEnv.cookie.get("dgid")]]),
        ],
    ]);
    const userId = pyEnv["res.users"].create({
        name: "James",
    });
    pyEnv["res.partner"].create({
        lang: "en_US",
        name: "James",
        user_ids: [userId],
    });
    // Adding a member is reserved to logged-in users: simulate the operator adding the agent,
    // which notifies the visitor through the bus (a guest cannot call add_members themselves).
    await withUser(operatorUserId, () =>
        rpc("/mail/store", {
            fetch_params: [
                ["/discuss/channel/add_members", { channel_id: channelId, user_ids: [userId] }],
            ],
        })
    );
    await contains(".o-mail-ChatWindow-header", { text: "MitchellOp, James" });
});

test("Portal users should not be able to start a call", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    const joelUid = pyEnv["res.users"].create({
        name: "Joel",
        share: true,
        login: "joel",
        password: "joel",
    });
    const joelPid = pyEnv["res.partner"].create({
        name: "Joel",
        user_ids: [joelUid],
    });
    pyEnv["res.partner"].write(serverState.partnerId, { user_livechat_username: "MitchellOp" });
    await start({ authenticateAs: { login: "joel", password: "joel" }, waitUntilSubscribe: false });
    await click(".o-livechat-LivechatButton");
    await waitFor(".o-mail-ChatWindow-header:text('MitchellOp'):count(1)");
    const subscribed = waitUntilSubscribe();
    await postLivechatMessage("Hello MitchellOp!");
    await subscribed;
    await waitFor(".o-mail-Message[data-persistent]:contains('Hello MitchellOp!'):count(1)");
    await waitFor(".o-mail-ChatWindow-header .o-mail-ActionList-button:count(3)");
    await waitFor(
        ".o-mail-ChatWindow-header .o-mail-ActionList-button[title='Translate']:count(1)"
    );
    await waitFor(".o-mail-ChatWindow-header .o-mail-ActionList-button[title='Fold']:count(1)");
    await waitFor(".o-mail-ChatWindow-header .o-mail-ActionList-button[title*='Close']:count(1)");
    await waitForNone(".o-discuss-Call");
    // simulate operator starts call
    const [channelId] = pyEnv["discuss.channel"].search([
        ["channel_type", "=", "livechat"],
        [
            "channel_member_ids",
            "in",
            pyEnv["discuss.channel.member"].search([["partner_id", "=", joelPid]]),
        ],
    ]);
    await withUser(serverState.userId, () =>
        rpc("/mail/rtc/channel/join_call", { channel_id: channelId }, { silent: true })
    );
    await waitFor(".o-discuss-Call button:count(2)");
    await waitFor(".o-discuss-Call button[title='Join Video Call']:count(1)");
    await waitFor(".o-discuss-Call button[title='Join Call']:count(1)");
    // still same actions in header
    await waitFor(".o-mail-ChatWindow-header .o-mail-ActionList-button:count(3)");
    await waitFor(
        ".o-mail-ChatWindow-header .o-mail-ActionList-button[title='Translate']:count(1)"
    );
    await waitFor(".o-mail-ChatWindow-header .o-mail-ActionList-button[title='Fold']:count(1)");
    await waitFor(".o-mail-ChatWindow-header .o-mail-ActionList-button[title*='Close']:count(1)");
});

test("Logged-in visitor can join a call before the store is initialized", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const joelUid = pyEnv["res.users"].create({
        name: "Joel",
        share: true,
        login: "joel",
        password: "joel",
    });
    const joelPid = pyEnv["res.partner"].create({ name: "Joel", user_ids: [joelUid] });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: joelPid }),
        ],
        channel_type: "livechat",
        livechat_channel_id: livechatChannelId,
    });
    setupChatHub({ opened: [channelId] });
    registry.category("services").remove("mail.core.public.web");
    await start({ authenticateAs: { login: "joel", password: "joel" }, waitUntilSubscribe: false });
    await contains(".o-mail-ChatWindow");
    await withUser(serverState.userId, () =>
        rpc("/mail/rtc/channel/join_call", { channel_id: channelId }, { silent: true })
    );
    await click(".o-discuss-Call button[title='Join Call']");
    await contains(".o-discuss-CallActionList button[title='Disconnect']");
});

test("avatar url contains access token for non-internal users", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    pyEnv["res.partner"].write(serverState.partnerId, { user_livechat_username: "MitchellOp" });
    const [partner] = pyEnv["res.partner"].search_read([["id", "=", serverState.partnerId]]);
    const partnerAvatarUrl = `${getOrigin()}/web/image/res.partner/${
        partner.id
    }/avatar_128?access_token=${partner.id}&unique=${deserializeDateTime(partner.write_date).ts}`;
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    await click(".o-livechat-LivechatButton");
    await waitFor(`.o-mail-ChatWindow-threadAvatar img[data-src="${partnerAvatarUrl}"]:count(1)`);
    await waitFor(`.o-mail-Message-avatar[data-src="${partnerAvatarUrl}"]:count(1)`);
    const subscribed = waitUntilSubscribe();
    await postLivechatMessage("Hello World!");
    await subscribed;
    const guestId = pyEnv.cookie.get("dgid");
    const [guest] = pyEnv["mail.guest"].read(guestId);
    const guestAvatarUrl = `${getOrigin()}/web/image/mail.guest/${
        guest.id
    }/avatar_128?access_token=${guest.id}&unique=${deserializeDateTime(guest.write_date).ts}`;
    await waitFor(`.o-mail-Message-avatar[data-src="${guestAvatarUrl}"]:count(1)`);
    await waitFor(`.o-mail-ChatWindow-threadAvatar img[data-src="${partnerAvatarUrl}"]:count(1)`);
});

test("can close confirm livechat with keyboard", async () => {
    await startServer();
    await loadDefaultEmbedConfig();
    onRpcBefore((route) => {
        if (route === "/im_livechat/visitor_leave_session") {
            expect.step(route);
        }
    });
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    await click(".o-livechat-LivechatButton");
    await waitFor(".o-mail-ChatWindow:count(1)");
    const subscribed = waitUntilSubscribe();
    await postLivechatMessage("Hello");
    await subscribed;
    await waitFor(".o-mail-Thread:not([data-transient]):count(1)");
    await triggerHotkey("Escape");
    await waitFor(
        ".o-livechat-CloseConfirmation:has(:text('Leaving will end the live chat with Mitchell Admin. Are you sure you want to continue?')):count(1)"
    );
    await triggerHotkey("Escape");
    await waitForNone(".o-livechat-CloseConfirmation");
    await triggerHotkey("Escape");
    await waitFor(
        ".o-livechat-CloseConfirmation:has(:text('Leaving will end the live chat with Mitchell Admin. Are you sure you want to continue?')):count(1)"
    );
    await triggerHotkey("Enter");
    await expect.waitForSteps(["/im_livechat/visitor_leave_session"]);
    await contains(".o-mail-ChatWindow", { text: "Did we correctly answer your question?" });
});

test("Should not show IM status of agents", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    const joelUid = pyEnv["res.users"].create({
        name: "Joel",
        share: true,
        login: "joel",
        password: "joel",
    });
    pyEnv["res.partner"].create({ name: "Joel", user_ids: [joelUid] });
    pyEnv["res.partner"].write(serverState.partnerId, { user_livechat_username: "MitchellOp" });
    await start({ authenticateAs: { login: "joel", password: "joel" }, waitUntilSubscribe: false });
    await click(".o-livechat-LivechatButton");
    await waitFor(".o-mail-ChatWindow-header:text('MitchellOp'):count(1)");
    const subscribed = waitUntilSubscribe();
    await postLivechatMessage("Hello MitchellOp!");
    await subscribed;
    await waitFor(".o-mail-Message[data-persistent]:contains('Hello MitchellOp!'):count(1)");
    await click(".o-mail-ChatWindow-header");
    await waitFor(".o-mail-ChatBubble:count(1)");
    await assertChatBubbleAndWindowImStatus("MitchellOp", 0);
});

test("Displays the name of agent in welcome message", async () => {
    const pyEnv = await startServer();
    const agentId = pyEnv["res.partner"].create({
        name: "Jane",
        user_ids: [Command.create({ name: "jane" })],
    });
    const botId = pyEnv["res.partner"].create({
        name: "Bot",
        user_ids: [Command.create({ name: "bot" })],
    });
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor 2" });
    const livechatChannelId = await loadDefaultEmbedConfig();
    patch(session, {
        livechatData: {
            ...session.livechatData,
            options: {
                ...session.livechatData?.options,
                default_message: "Hello, how may I help you?",
            },
        },
    });
    const [chatAsAgent, chatAsBot] = pyEnv["discuss.channel"].create([
        {
            channel_member_ids: [
                Command.create({ partner_id: agentId, livechat_member_type: "agent" }),
                Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
            ],
            livechat_channel_id: livechatChannelId,
            channel_type: "livechat",
        },
        {
            channel_member_ids: [
                Command.create({ partner_id: botId, livechat_member_type: "bot" }),
                Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
            ],
            livechat_channel_id: livechatChannelId,
            channel_type: "livechat",
        },
    ]);
    setupChatHub({ opened: [chatAsAgent, chatAsBot] });
    await start({ authenticateAs: false });
    await waitFor(".o-mail-ChatWindow:count(2)");
    await waitFor(
        ".o-mail-ChatWindow:eq(0) .o-mail-Message:has(:text('Hello, how may I help you?')) .o-mail-Message-author:text('Jane'):count(1)"
    );
    await waitFor(
        ".o-mail-ChatWindow:eq(1) .o-mail-Message:has(:text('Hello, how may I help you?')) .o-mail-Message-author:text('Bot'):count(1)"
    );
});

test("should not make XMLHttpRequest to server file content when embedded externally", async () => {
    patch(location, {
        origin: "https://www.hoot.test",
    });
    patch(session, {
        origin: window.location.origin,
    });
    mockFetch(() => {
        throw new Error("Should not fetch from external to odoo");
    });
    patch(HTMLAnchorElement.prototype, {
        click() {
            const url = new URL(this.href);
            expect.step(`${url.origin} ${url.searchParams.get("filename")}`);
        },
    });

    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();

    const [partnerUser] = pyEnv["res.users"].search_read([["id", "=", serverState.partnerId]]);
    await start({ authenticateAs: partnerUser, waitUntilSubscribe: false });
    await click(".o-livechat-LivechatButton");
    const textFile = new File(["hello, world"], "test.txt", { type: "text/plain" });
    await waitFor(".o-mail-Composer:count(1)");

    await click(".o-mail-Composer button[title='More Actions']");
    await waitFor(".dropdown-item:contains('Attach files'):count(1)");
    await inputFiles(".o-mail-Composer .o_input_file", [textFile]);
    await waitFor(".o-mail-AttachmentContainer:not(.o-isUploading):contains(test.txt):count(1)");
    await click(".o-mail-Composer button[title='Send']:enabled");
    await waitFor(".o-mail-Message .o-mail-AttachmentContainer:contains(test.txt):count(1)");
    await click(
        ".o-mail-Message .o-mail-AttachmentContainer:contains(test.txt) [title='Download']"
    );

    expect.verifySteps([`${session.origin} test.txt`]);
});

/** @see {@link import("@mail/core/attachment_list_patch").ExternalLivechatDisabledPdfReason} */
test("should not allow preview of PDF attachments when embedded externally", async () => {
    patch(location, {
        origin: "https://www.hoot.test",
    });
    patch(session, {
        origin: window.location.origin,
    });
    patch(Attachment.prototype, {
        get isViewable() {
            const res = super.isViewable;
            if (res) {
                expect.step("fileViewer.isViewable");
            }
            return res;
        },
    });

    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();

    const [partnerUser] = pyEnv["res.users"].search_read([["id", "=", serverState.partnerId]]);
    await start({ authenticateAs: partnerUser, waitUntilSubscribe: false });
    await click(".o-livechat-LivechatButton");
    const pdfFile = new File(["hello, world"], "test.pdf", { type: "application/pdf" });
    await waitFor(".o-mail-Composer:count(1)");

    await click(".o-mail-Composer button[title='More Actions']");
    await waitFor(".dropdown-item:contains('Attach files'):count(1)");
    await inputFiles(".o-mail-Composer .o_input_file", [pdfFile]);
    await waitFor(".o-mail-AttachmentContainer:not(.o-isUploading):contains(test.pdf):count(1)");
    await click(".o-mail-Composer button[title='Send']:enabled");
    await click(".o-mail-Message .o-mail-AttachmentContainer:contains(test.pdf)");
});

test("Agent sees the visitor avatar on the chat bubble of a live chat", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob Operator" });
    const ownSessionId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "visitor" }),
            Command.create({ partner_id: bobPartnerId, livechat_member_type: "agent" }),
        ],
        channel_type: "livechat",
        livechat_channel_id: livechatChannelId,
    });
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor 11" });
    const visitorSessionId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, livechat_member_type: "agent" }),
            Command.create({ guest_id: guestId, livechat_member_type: "visitor" }),
        ],
        channel_type: "livechat",
        livechat_channel_id: livechatChannelId,
    });
    expirableStorage.setItem(
        "im_livechat.saved_state",
        JSON.stringify({
            store: { "discuss.channel": [{ id: ownSessionId }] },
            persisted: true,
            livechatUserId: serverState.userId,
        })
    );
    setupChatHub({ folded: [visitorSessionId] });
    await start();
    const [guest] = pyEnv["mail.guest"].read(guestId);
    await waitFor(
        `.o-mail-ChatBubble img[data-src='${getOrigin()}/web/image/mail.guest/${guestId}/avatar_128?unique=${
            deserializeDateTime(guest.write_date).ts
        }']:count(1)`
    );
    await waitFor(".o-mail-ChatBubble[name='Visitor 11']:count(1)");
});

test("Agent sees their own avatar on the chat bubble of their own live chat", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        channel_type: "livechat",
        livechat_channel_id: livechatChannelId,
    });
    expirableStorage.setItem(
        "im_livechat.saved_state",
        JSON.stringify({
            store: { "discuss.channel": [{ id: channelId }] },
            persisted: true,
            livechatUserId: serverState.userId,
        })
    );
    setupChatHub({ folded: [channelId] });
    await start();
    const [partner] = pyEnv["res.partner"].read(serverState.partnerId);
    await waitFor(
        `.o-mail-ChatBubble img[data-src='${getOrigin()}/web/image/res.partner/${
            serverState.partnerId
        }/avatar_128?unique=${deserializeDateTime(partner.write_date).ts}']:count(1)`
    );
});

test("Portal users can mute the livechat conversation from the embed chat window", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const joelPid = pyEnv["res.partner"].create({ name: "Joel" });
    pyEnv["res.users"].create({
        name: "Joel",
        partner_id: joelPid,
        share: true,
        login: "joel",
        password: "joel",
    });
    pyEnv["res.partner"].write(serverState.partnerId, { user_livechat_username: "MitchellOp" });
    const operatorUserId = serverState.userId;
    patchWithCleanup(DiscussChannel.prototype, {
        notifyMessageToUser(message) {
            expect.step(`should notify: ${this.shouldNotifyMessageToUser(message)}`);
            return super.notifyMessageToUser(...arguments);
        },
    });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: joelPid }),
        ],
        channel_type: "livechat",
        livechat_channel_id: livechatChannelId,
    });
    setupChatHub({ opened: [channelId] });
    await start({ authenticateAs: { login: "joel", password: "joel" } });
    await postLivechatMessage("Hello MitchellOp!");
    const channel = getService("mail.store")["discuss.channel"].get(channelId);
    // mute
    await click("[title='Open Actions Menu']");
    await click(".o-dropdown-item:text('Mute Conversation')");
    await click(".o-dropdown-item:text('Until I turn it back on')");
    await waitUntil(() => channel.self_member_id?.mute_until_dt);
    await withUser(operatorUserId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "Muted",
                message_type: "comment",
            },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await contains(".o-mail-Message-body:text('Muted')");
    await expect.waitForSteps(["should notify: false"]);
    // unmute
    await click("[title='Open Actions Menu']");
    await click(".o-dropdown-item:text('Mute Conversation')");
    await click("button:contains('Unmute Conversation')");
    await waitUntil(() => !channel.self_member_id.mute_until_dt);
    await withUser(operatorUserId, () =>
        rpc("/mail/message/post", {
            post_data: {
                body: "Not Muted",
                message_type: "comment",
            },
            thread_id: channelId,
            thread_model: "discuss.channel",
        })
    );
    await contains(".o-mail-Message-body:text('Not Muted')");
    await expect.waitForSteps(["should notify: true"]);
});

test("Portal users cannot mute a transient livechat conversation", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    const joelPid = pyEnv["res.partner"].create({ name: "Joel" });
    pyEnv["res.users"].create({
        name: "Joel",
        partner_id: joelPid,
        share: true,
        login: "joel",
        password: "joel",
    });
    await start({
        authenticateAs: { login: "joel", password: "joel" },
        waitUntilSubscribe: false,
    });
    await click(".o-livechat-LivechatButton");
    await waitFor(".o-mail-Thread[data-transient]");
    await waitFor(".o-mail-ChatWindow-header");
    // mute is the only dropdown action: menu is not available on transient channel
    await waitForNone("[title='Open Actions Menu']");
    // conversation is persisted after the first message: mute becomes available
    await postLivechatMessage("Hello!");
    await waitFor(".o-mail-Thread:not([data-transient])");
    await click("[title='Open Actions Menu']");
    await waitFor(".o-dropdown-item:text('Mute Conversation')");
});

test("visitor can move and resize the live chat window", async () => {
    await startServer();
    await loadDefaultEmbedConfig();
    await patchUiSize({ width: 1366, height: 768 });
    await start({ authenticateAs: false, waitUntilSubscribe: false });
    await click(".o-livechat-LivechatButton");
    await waitFor(".o-mail-ChatWindow .o-mail-ResizeHandles-handle:count(3)");
    const inRow = getRectInFixture(".o-mail-ChatWindow");
    await dragBy(".o-mail-ChatWindow-header", -600, -50);
    await waitFor(".o-mail-ChatWindow .o-mail-ResizeHandles-handle:count(8)");
    const moved = { ...inRow, left: inRow.left - 600, top: inRow.top - 50 };
    expectRectInFixture(".o-mail-ChatWindow", moved);
    await dragBy(".o-mail-ResizeHandles-handle.o-se", -40, -60);
    const resized = { ...moved, width: moved.width - 40, height: moved.height - 60 };
    expectRectInFixture(".o-mail-ChatWindow", resized);
    // the first message replaces the temporary conversation
    const [temporaryWindow] = getService("mail.store").chatHub.opened;
    const subscribed = waitUntilSubscribe();
    await postLivechatMessage("Hello World!");
    await subscribed;
    await waitUntil(() => !temporaryWindow.exists());
    await waitFor(".o-mail-ChatWindow .o-mail-ResizeHandles-handle:count(8)");
    expectRectInFixture(".o-mail-ChatWindow", resized);
});
