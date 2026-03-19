import {
    CHAT_WINDOW_HEADER_BADGE_SELECTOR,
    defineLivechatModels,
    loadDefaultEmbedConfig,
} from "@im_livechat/../tests/livechat_test_helpers";
import { expirableStorage } from "@im_livechat/core/common/expirable_storage";
import {
    assertChatBubbleAndWindowImStatus,
    click,
    contains,
    inputFiles,
    insertText,
    mockGetMedia,
    onRpcBefore,
    setupChatHub,
    start,
    startServer,
    triggerHotkey,
} from "@mail/../tests/mail_test_helpers";
import { Attachment } from "@mail/core/common/attachment_model";
import { describe, expect, test } from "@odoo/hoot";
import { mockFetch } from "@odoo/hoot-mock";
import {
    asyncStep,
    Command,
    patchWithCleanup,
    serverState,
    waitForSteps,
    withUser,
} from "@web/../tests/web_test_helpers";

import { deserializeDateTime } from "@web/core/l10n/dates";
import { rpc } from "@web/core/network/rpc";
import { getOrigin } from "@web/core/utils/urls";
import { browser } from "@web/core/browser/browser";
import { session } from "@web/session";

describe.current.tags("desktop");
defineLivechatModels();

test("internal users can upload file to temporary thread", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    const [partnerUser] = pyEnv["res.users"].search_read([["id", "=", serverState.partnerId]]);
    await start({ authenticateAs: partnerUser });
    await click(".o-livechat-LivechatButton");
    const file = new File(["hello, world"], "text.txt", { type: "text/plain" });
    await contains(".o-mail-Composer");
    await click(".o-mail-Composer button[title='More Actions']");
    await contains(".dropdown-item:contains('Attach files')");
    await inputFiles(".o-mail-Composer .o_input_file", [file]);
    await contains(".o-mail-AttachmentContainer:not(.o-isUploading):contains(text.txt) .fa-check");
    await triggerHotkey("Enter");
    await contains(".o-mail-Message .o-mail-AttachmentContainer:contains(text.txt)");
});

test("Conversation name is operator livechat user name", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    pyEnv["res.partner"].write(serverState.partnerId, { user_livechat_username: "MitchellOp" });
    await start({ authenticateAs: false });
    await click(".o-livechat-LivechatButton");
    await contains(".o-mail-ChatWindow-header", { text: "MitchellOp" });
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
    await start({ authenticateAs: { login: "joel", password: "joel" } });
    await click(".o-livechat-LivechatButton");
    await contains(".o-mail-ChatWindow-header:text('MitchellOp')");
    await insertText(".o-mail-Composer-input", "Hello MitchellOp!");
    await triggerHotkey("Enter");
    await contains(".o-mail-Message[data-persistent]:contains('Hello MitchellOp!')");
    await contains(".o-mail-ChatWindow-header .o-mail-ActionList-button", { count: 2 });
    await contains(".o-mail-ChatWindow-header .o-mail-ActionList-button[title='Fold']");
    await contains(".o-mail-ChatWindow-header .o-mail-ActionList-button[title*='Close']");
    await contains(".o-discuss-Call", { count: 0 });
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
    await contains(".o-discuss-Call button", { count: 2 });
    await contains(".o-discuss-Call button[title='Join Video Call']");
    await contains(".o-discuss-Call button[title='Join Call']");
    // still same actions in header
    await contains(".o-mail-ChatWindow-header .o-mail-ActionList-button", { count: 2 });
    await contains(".o-mail-ChatWindow-header .o-mail-ActionList-button[title='Fold']");
    await contains(".o-mail-ChatWindow-header .o-mail-ActionList-button[title*='Close']");
});

test("avatar url contains access token for non-internal users", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    pyEnv["res.partner"].write(serverState.partnerId, { user_livechat_username: "MitchellOp" });
    const [partner] = pyEnv["res.partner"].search_read([["id", "=", serverState.partnerId]]);
    await start({ authenticateAs: false });
    await click(".o-livechat-LivechatButton");
    await contains(
        `.o-mail-ChatWindow-threadAvatar img[data-src="${getOrigin()}/web/image/res.partner/${
            partner.id
        }/avatar_128?access_token=${partner.id}&unique=${
            deserializeDateTime(partner.write_date).ts
        }"]`
    );
    await contains(
        `.o-mail-Message-avatar[data-src="${getOrigin()}/web/image/res.partner/${
            partner.id
        }/avatar_128?access_token=${partner.id}&unique=${
            deserializeDateTime(partner.write_date).ts
        }"]`
    );
    await insertText(".o-mail-Composer-input", "Hello World!");
    triggerHotkey("Enter");
    const guestId = pyEnv.cookie.get("dgid");
    const [guest] = pyEnv["mail.guest"].read(guestId);
    await contains(
        `.o-mail-Message-avatar[data-src="${getOrigin()}/web/image/mail.guest/${
            guest.id
        }/avatar_128?access_token=${guest.id}&unique=${deserializeDateTime(guest.write_date).ts}"]`
    );
    await contains(
        `.o-mail-ChatWindow-threadAvatar img[data-src="${getOrigin()}/web/image/res.partner/${
            partner.id
        }/avatar_128?access_token=${partner.id}&unique=${
            deserializeDateTime(partner.write_date).ts
        }"]`
    );
});

test("can close confirm livechat with keyboard", async () => {
    await startServer();
    await loadDefaultEmbedConfig();
    onRpcBefore((route) => {
        if (route === "/im_livechat/visitor_leave_session") {
            asyncStep(route);
        }
    });
    await start({ authenticateAs: false });
    await click(".o-livechat-LivechatButton");
    await contains(".o-mail-ChatWindow");
    await insertText(".o-mail-Composer-input", "Hello");
    await triggerHotkey("Enter");
    await contains(".o-mail-Thread:not([data-transient])");
    await triggerHotkey("Escape");
    await contains(".o-livechat-CloseConfirmation", {
        text: "Leaving will end the live chat. Do you want to proceed?",
    });
    await triggerHotkey("Escape");
    await contains(".o-livechat-CloseConfirmation", { count: 0 });
    await triggerHotkey("Escape");
    await contains(".o-livechat-CloseConfirmation", {
        text: "Leaving will end the live chat. Do you want to proceed?",
    });
    await triggerHotkey("Enter");
    await waitForSteps(["/im_livechat/visitor_leave_session"]);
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
    pyEnv["res.partner"].write(serverState.partnerId, {
        im_status: "online",
        user_livechat_username: "MitchellOp",
    });
    await start({ authenticateAs: { login: "joel", password: "joel" } });
    await click(".o-livechat-LivechatButton");
    await contains(".o-mail-ChatWindow-header:text('MitchellOp')");
    await insertText(".o-mail-Composer-input", "Hello MitchellOp!");
    await triggerHotkey("Enter");
    await contains(".o-mail-Message[data-persistent]:contains('Hello MitchellOp!')");
    await click(".o-mail-ChatWindow-header");
    await contains(".o-mail-ChatBubble");
    await assertChatBubbleAndWindowImStatus("MitchellOp", 0);
});

test("should not make XMLHttpRequest to server file content when embedded externally", async () => {
    patchWithCleanup(browser.location, {
        origin: "https://www.hoot.test",
    });
    patchWithCleanup(session, {
        origin: window.location.origin,
    });
    mockFetch(() => {
        throw new Error("Should not fetch from external to odoo");
    });
    patchWithCleanup(HTMLAnchorElement.prototype, {
        click() {
            const url = new URL(this.href);
            expect.step(`${url.origin} ${url.searchParams.get("filename")}`);
        },
    });

    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();

    const [partnerUser] = pyEnv["res.users"].search_read([["id", "=", serverState.partnerId]]);
    await start({ authenticateAs: partnerUser });
    await click(".o-livechat-LivechatButton");
    const textFile = new File(["hello, world"], "test.txt", { type: "text/plain" });
    await contains(".o-mail-Composer");

    await click(".o-mail-Composer button[title='More Actions']");
    await contains(".dropdown-item:contains('Attach files')");
    await inputFiles(".o-mail-Composer .o_input_file", [textFile]);
    await contains(".o-mail-AttachmentContainer:not(.o-isUploading):contains(test.txt) .fa-check");
    await click(".o-mail-Composer button[title='Send']:enabled");
    await contains(".o-mail-Message .o-mail-AttachmentContainer:contains(test.txt)");
    await click(
        ".o-mail-Message .o-mail-AttachmentContainer:contains(test.txt) [title='Download']"
    );

    expect.verifySteps([`${session.origin} test.txt`]);
});

/** @see {@link import("@mail/core/attachment_list_patch").ExternalLivechatDisabledPdfReason} */
test("should not allow preview of PDF attachments when embedded externally", async () => {
    patchWithCleanup(browser.location, {
        origin: "https://www.hoot.test",
    });
    patchWithCleanup(session, {
        origin: window.location.origin,
    });
    patchWithCleanup(Attachment.prototype, {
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
    await start({ authenticateAs: partnerUser });
    await click(".o-livechat-LivechatButton");
    const pdfFile = new File(["hello, world"], "test.pdf", { type: "application/pdf" });
    await contains(".o-mail-Composer");

    await click(".o-mail-Composer button[title='More Actions']");
    await contains(".dropdown-item:contains('Attach files')");
    await inputFiles(".o-mail-Composer .o_input_file", [pdfFile]);
    await contains(".o-mail-AttachmentContainer:not(.o-isUploading):contains(test.pdf) .fa-check");
    await click(".o-mail-Composer button[title='Send']:enabled");
    await click(".o-mail-Message .o-mail-AttachmentContainer:contains(test.pdf)");
});

test("Agent sees the visitor avatar on the chat bubble of a live chat", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob Operator" });
    const ownSessionId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
        channel_type: "livechat",
        livechat_channel_id: livechatChannelId,
        livechat_operator_id: bobPartnerId,
    });
    const guestId = pyEnv["mail.guest"].create({ name: "Visitor 11" });
    const visitorSessionId = pyEnv["discuss.channel"].create({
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
            store: { "discuss.channel": [{ id: ownSessionId }] },
            persisted: true,
            livechatUserId: serverState.userId,
        })
    );
    setupChatHub({ folded: [visitorSessionId] });
    await start();
    const [guest] = pyEnv["mail.guest"].read(guestId);
    await contains(
        `.o-mail-ChatBubble img[data-src='${getOrigin()}/web/image/mail.guest/${guestId}/avatar_128?unique=${
            deserializeDateTime(guest.write_date).ts
        }']`
    );
    await contains(".o-mail-ChatBubble[name='Visitor 11']");
});

test("Agent sees their own avatar on the chat bubble of their own live chat", async () => {
    const pyEnv = await startServer();
    const livechatChannelId = await loadDefaultEmbedConfig();
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        channel_type: "livechat",
        livechat_channel_id: livechatChannelId,
        livechat_operator_id: serverState.partnerId,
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
    await contains(
        `.o-mail-ChatBubble img[data-src='${getOrigin()}/web/image/res.partner/${
            serverState.partnerId
        }/avatar_128?unique=${deserializeDateTime(partner.write_date).ts}']`
    );
    await contains(".o-mail-ChatBubble[name='Mitchell Admin']");
});

test("visitor does not see the archived badge", async () => {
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
    setupChatHub({ opened: [channelId] });
    await start({
        authenticateAs: { ...pyEnv["mail.guest"].read(guestId)[0], _name: "mail.guest" },
    });
    await contains(".o-mail-Composer-input");
    pyEnv["discuss.channel"].write([channelId], { active: false });
    await contains(".o-mail-Composer-input", { count: 0 });
    await contains(".o-mail-ChatWindow-header", { text: serverState.partnerName });
    await contains(CHAT_WINDOW_HEADER_BADGE_SELECTOR, { count: 0 });
});

test("thread actions are not displayed on temporary thread", async () => {
    const pyEnv = await startServer();
    await loadDefaultEmbedConfig();
    const [partnerUser] = pyEnv["res.users"].search_read([["id", "=", serverState.partnerId]]);
    await start({ authenticateAs: partnerUser });
    await click(".o-livechat-LivechatButton");
    await contains(".o-mail-Thread[data-transient]");
    await contains(".o-mail-ChatWindow-header .o-mail-ActionList-button", { count: 2 });
    await contains(".o-mail-ChatWindow-header .o-mail-ActionList-button[title='Fold']");
    await contains(".o-mail-ChatWindow-header .o-mail-ActionList-button[title*='Close']");
    await contains("[title='Open Actions Menu']", { count: 0 });
    await insertText(".o-mail-Composer-input", "Hello!");
    await triggerHotkey("Enter");
    await contains(".o-mail-Message[data-persistent]:contains('Hello!')");
    await contains("[title='Open Actions Menu']");
});
