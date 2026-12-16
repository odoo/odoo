import {
    actionPanel,
    click,
    contains as mailContains,
    defineMailModels,
    insertText,
    listenStoreFetch,
    MENU_ACTIVE_IDS,
    onRpcBefore,
    openDiscuss,
    patchUiSize,
    SIZES,
    start,
    startServer,
    STORE_FETCH_ROUTES,
    triggerHotkey,
    waitStoreFetch,
} from "@mail/../tests/mail_test_helpers";
import { Store } from "@mail/../tests/mock_server/store";
import { describe, expect, test, waitFor, waitForNone } from "@odoo/hoot";
import { Command, contains, getService, onRpc, serverState } from "@web/../tests/web_test_helpers";

import { serializeDateTime, today } from "@web/core/l10n/dates";
import { pick } from "@web/core/utils/objects";

describe.current.tags("desktop");
defineMailModels();

test("can create a new channel", async () => {
    const pyEnv = await startServer();
    onRpcBefore((route, args) => {
        if (
            (route.startsWith("/mail") || route.startsWith("/discuss")) &&
            !STORE_FETCH_ROUTES.includes(route)
        ) {
            expect.step(`${route} - ${JSON.stringify(args)}`);
        }
    });
    listenStoreFetch(undefined, {
        logParams: [
            "/discuss/create_channel",
            "/discuss/channel/messages",
            "/discuss/channel/members",
        ],
    });
    await start();
    await openDiscuss();
    await waitStoreFetch([
        "init_messaging",
        "failures",
        "systray_get_activities",
        "/mail/messaging_menu/initialize_counters",
        "/mail/messaging_menu/discuss.channel/load_more",
    ]);
    await waitFor(".o-mail-Discuss:count(1)");
    await waitForNone(".o-mail-NotificationItem:has(:text('abc'))");
    await triggerHotkey("control+k");
    await insertText(".o_command_palette_search input[placeholder='Search conversations']", "abc");
    await expect.waitForSteps([
        "store fetch: has_hidden_channels",
        `/discuss/search - {"term":""}`,
        `/discuss/search - {"term":"abc"}`,
    ]);
    await contains(".o-mail-DiscussCommand-nameContainer:text('Create Channel'):count(1)").click();
    await contains("button:text(Create Channel):count(1)").click();
    await waitFor(".o-mail-MessagingMenuItem:has(:text('abc')):count(1)");
    await waitForNone(".o-mail-Message");
    const [channelId] = pyEnv["discuss.channel"].search([["name", "=", "abc"]]);
    const [selfMember] = pyEnv["discuss.channel.member"].search_read([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    await waitStoreFetch(
        [
            "/mail/messaging_menu/discuss.channel/load_more",
            ["/discuss/create_channel", { name: "abc", is_readonly: false }],
            [
                "/discuss/channel/messages",
                {
                    channel_id: channelId,
                    fetch_params: { limit: 60, around: selfMember.new_message_separator },
                },
            ],
            [
                "/discuss/channel/members",
                {
                    channel_id: channelId,
                    known_member_ids: [selfMember.id],
                },
            ],
        ],
        { ignoreOrder: true }
    );
});

test("can create a read-only channel", async () => {
    const pyEnv = await startServer();
    await start();
    await openDiscuss();
    await triggerHotkey("control+k");
    await insertText(".o_command_palette input", "abc");
    await contains("a:text('Create Channel abc'):count(1)").click();
    await contains("input[type='checkbox'][name='readonly']:count(1)").click();
    await triggerHotkey("Enter");
    await waitFor(".o-mail-MessagingMenuItem:has(:text('abc')):count(1)");
    await waitForNone(".o-mail-Message");
    const [channelId] = pyEnv["discuss.channel"].search([["name", "=", "abc"]]);
    const channel = pyEnv["discuss.channel"].browse(channelId)[0];
    expect(channel.is_readonly).toBe(true);
});

test("can make a DM chat", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Mario" });
    pyEnv["res.users"].create({ partner_id: partnerId });
    onRpcBefore((route, args) => {
        if (
            (route.startsWith("/mail") || route.startsWith("/discuss")) &&
            !STORE_FETCH_ROUTES.includes(route)
        ) {
            expect.step(`${route} - ${JSON.stringify(args)}`);
        }
    });
    onRpc((params) => {
        if (params.model === "discuss.channel" && ["search_read"].includes(params.method)) {
            expect.step(
                `${params.route} - ${JSON.stringify(
                    pick(params, "args", "kwargs", "method", "model")
                )}`
            );
        }
    });
    listenStoreFetch(undefined, {
        logParams: ["/discuss/get_or_create_chat", "/discuss/channel/messages"],
    });
    await start();
    await waitStoreFetch([
        "init_messaging",
        "failures",
        "systray_get_activities",
        "/mail/messaging_menu/initialize_counters",
    ]);
    await openDiscuss();
    await waitStoreFetch(["/mail/messaging_menu/discuss.channel/load_more"]);
    await waitFor(".o-mail-Discuss:count(1)");
    await waitForNone(".o-mail-MessagingMenuItem:has(:text('Mario'))");
    await triggerHotkey("control+k");
    await waitFor(".o_command_name:count(2)");
    await insertText(
        ".o_command_palette_search input[placeholder='Search conversations']",
        "mario"
    );
    await waitFor(".o_command_name:count(2)");
    await contains(".o_command_name:text('Mario'):count(1)").click();
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Mario')):count(1)");
    await waitForNone(".o-mail-Message");
    const [channelId] = pyEnv["discuss.channel"].search([["name", "=", "Mario, Mitchell Admin"]]);
    await waitStoreFetch(
        [
            ["/discuss/get_or_create_chat", { partners_to: [partnerId] }],
            [
                "/discuss/channel/messages",
                { channel_id: channelId, fetch_params: { limit: 60, around: 0 } },
            ],
        ],
        {
            stepsBefore: [
                "store fetch: has_hidden_channels",
                '/discuss/search - {"term":""}',
                '/discuss/search - {"term":"mario"}',
            ],
        }
    );
});

test("can create a group chat conversation", async () => {
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([
        { name: "Mario" },
        { name: "Luigi" },
    ]);
    pyEnv["res.users"].create([{ partner_id: partnerId_1 }, { partner_id: partnerId_2 }]);
    await start();
    await openDiscuss();
    await triggerHotkey("control+k");
    await contains(".o_command_name:text(Mario):count(1)").click();
    await waitFor(".o-mail-DiscussContent-threadName[title='Mario']:count(1)");
    await contains("[title='Invite People']:count(1)").click();
    await contains(".o-discuss-ChannelInvitation-selectable:has(:text(Luigi)):count(1)").click();
    await contains("button:text('Create Group Chat'):count(1)").click();
    await waitFor(
        ".o-mail-MessagingMenuItem:has(:text('Mitchell Admin, Mario, and Luigi')):count(1)"
    );
});

test("mobile chat search should allow to create group chat", async () => {
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss();
    await contains("button:text('Chat'):count(1)").click();
    await waitFor(".modal-title:text('New Chat'):count(1)");
});

test("Chat is pinned on other tabs when joined", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Jerry Golay" });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const env1 = await start({ asTab: true });
    await openDiscuss(undefined, { target: env1 });
    await triggerHotkey("control+k");
    const env2 = await start({ asTab: true, waitUntilSubscribe: false });
    await openDiscuss(undefined, { target: env2 });
    await waitFor(`${env1.selector} .o_command_name:count(2)`);
    await insertText(
        `${env1.selector} .o_command_palette_search input[placeholder='Search conversations']`,
        "Jer"
    );
    await waitFor(`${env1.selector} .o_command_name:count(2)`);
    await contains(`${env1.selector} .o_command_name:text('Jerry Golay'):count(1)`).click();
    await waitFor(`${env1.selector} .o-mail-MessagingMenuItem:has(:text('Jerry Golay')):count(1)`);
    await waitFor(`${env2.selector} .o-mail-MessagingMenuItem:has(:text('Jerry Golay')):count(1)`);
});

test("Auto-open OdooBot chat when opening discuss for the first time", async () => {
    // Odoobot chat has onboarding for using Discuss app.
    // We assume pinned odoobot chat without any message seen means user just started using Discuss app.
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: serverState.odoobotId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss();
    await mailContains(".o-mail-DiscussContent-threadName", { value: "OdooBot" });
});

test("no conversation selected when opening non-existing channel in discuss", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(200); // non-existing id
    await waitFor("h4:text('No conversation selected.'):count(1)");
    await contains(".o-mail-MessagingMenu-tab[data-id='channel']:count(1)").click(); // check no crash
});

test("can access portal partner profile from avatar popover", async () => {
    const pyEnv = await startServer();
    const joelPartnerId = pyEnv["res.partner"].create({
        name: "Joel",
        user_ids: [Command.create({ name: "Joel", share: true })],
    });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: joelPartnerId }),
        ],
    });
    pyEnv["mail.message"].create({
        author_id: joelPartnerId,
        body: "Hello!",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Message-avatar", {
        parent: [".o-mail-Message:has(:text('Joel'))"],
    });
    await waitFor(".o-mail-avatar-card-name:text('Joel'):count(1)");
    await contains("button:text('View Profile'):count(1)").click();
    await waitFor(".o_form_view:count(1)");
    await mailContains(".o_field_widget[name='name'] .o_input", { value: "Joel" });
});

test("clicking chat correspondent avatars opens avatar card", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        email: "mario@example.com",
        name: "Mario",
    });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer-html:focus:count(1)");
    await contains(".o-mail-DiscussContent-threadAvatar.cursor-pointer:count(1)").click();
    await waitFor(".o_avatar_card:count(1)");
    await waitFor(".o-mail-avatar-card-name:text('Mario'):count(1)");
    await waitFor(".o_card_user_infos > a:text('mario@example.com'):count(1)");
    await contains(".o-mail-Thread-avatar.cursor-pointer:count(1)").click();
    await waitFor(".o_avatar_card:count(1)");
    await waitFor(".o-mail-avatar-card-name:text('Mario'):count(1)");
    await waitFor(".o_card_user_infos > a:text('mario@example.com'):count(1)");
});

test("Preserve letter case and accents when creating channel from sidebar", async () => {
    await start();
    await openDiscuss();
    await triggerHotkey("control+k");
    await insertText(
        ".o_command_palette_search input[placeholder='Search conversations']",
        "Crème brûlée Fan Club"
    );
    await contains(".o-mail-DiscussCommand-nameContainer:text('Create Channel'):count(1)").click();
    await contains("button:text(Create Channel):count(1)").click();
    await mailContains(".o-mail-DiscussContent-threadName", { value: "Crème brûlée Fan Club" });
});

test("Create channel must have a name", async () => {
    await start();
    await openDiscuss();
    await triggerHotkey("control+k");
    await insertText(".o_command_palette input", "abc");
    await contains(".o-mail-DiscussCommand-nameContainer:text('Create Channel'):count(1)").click();
    await insertText("input[placeholder='Channel name']:value(abc)", "", { replace: true });
    await triggerHotkey("Enter");
    await waitFor(".invalid-feedback:text('Channel must have a name.'):count(1)");
});

test("Can join accessible channel via thread action", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "Very cool channel",
        channel_member_ids: [],
    });
    await start();
    await openDiscuss();
    await getService("action").doAction({
        context: { active_id: channelId },
        tag: "mail.action_discuss",
        type: "ir.actions.client",
    });
    await waitFor(`${actionPanel("Members")}:count(1)`);
    await waitForNone(".o-discuss-ChannelMember");
    await contains("[title='Join Channel']:count(1)").click();
    await waitFor(".o-discuss-ChannelMember:text('Mitchell Admin'):count(1)");
});

test("joined channel leaves Discuss when unpinned from another tab", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "Very cool channel",
        channel_member_ids: [],
    });
    await start();
    await openDiscuss();
    await getService("action").doAction({
        context: { active_id: channelId },
        tag: "mail.action_discuss",
        type: "ir.actions.client",
    });
    await contains("[title='Join Channel']:count(1)").click();
    await waitFor(".o-discuss-ChannelMember:text('Mitchell Admin'):count(1)");
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write([memberId], {
        unpin_dt: serializeDateTime(today().plus({ days: 1 })),
    });
    const [partner] = pyEnv["res.partner"].read(serverState.partnerId);
    pyEnv["bus.bus"]._sendone(
        partner,
        "mail.record/insert",
        new Store().add(pyEnv["discuss.channel.member"].browse(memberId), ["unpin_dt"]).as_dict()
    );
    await waitFor("h4:text('No conversation selected.'):count(1)");
});

test("auto-subscribed channel is listed from its member then its channel notification", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    const channelId = pyEnv["discuss.channel"].create({ channel_member_ids: [], name: "Sales" });
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.CHANNEL);
    await waitFor(".o-mail-MessagingMenuItem:has(:text('General')):count(1)");
    await waitForNone(".o-mail-MessagingMenuItem:has(:text('Sales'))");
    const [partner] = pyEnv["res.partner"].read(serverState.partnerId);
    const memberId = pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: partner.id,
    });
    pyEnv["bus.bus"]._sendone(
        partner,
        "mail.record/insert",
        new Store(pyEnv["res.users"].browse(serverState.userId))
            .add(pyEnv["discuss.channel.member"].browse(memberId), (res) => {
                res.from_method("_store_member_fields");
                res.attr("unpin_dt");
            })
            .as_dict()
    );
    // The mock bus does not deliver on the bus of a group: the partner bus stands in for it.
    pyEnv["bus.bus"]._sendone(
        partner,
        "mail.record/insert",
        new Store(pyEnv["res.groups"].browse(serverState.groupId))
            .add(pyEnv["discuss.channel"].browse(channelId), "_store_channel_fields")
            .as_dict()
    );
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Sales')):count(1)");
});
