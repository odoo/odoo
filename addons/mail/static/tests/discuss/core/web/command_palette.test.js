import {
    contains as mailContains,
    defineMailModels,
    insertText,
    openDiscuss,
    setupChatHub,
    start,
    startServer,
    triggerHotkey,
} from "@mail/../tests/mail_test_helpers";
import { CONVERSATION_SEARCH_DELAY } from "@mail/discuss/core/public_web/discuss_command_palette";
import { advanceTime, describe, mockDate, test, waitFor, waitForNone } from "@odoo/hoot";
import { Command, contains, serverState } from "@web/../tests/web_test_helpers";
import { range } from "@web/core/utils/numbers";

describe.current.tags("desktop");
defineMailModels();

test("can open DM from @username in command palette", async () => {
    const pyEnv = await startServer();
    const marioUid = pyEnv["res.users"].create({ name: "Mario" });
    pyEnv["res.partner"].create({ name: "Mario", user_ids: [marioUid] });
    await start();
    triggerHotkey("control+k");
    await insertText(".o_command_palette_search input", "@");
    await insertText(
        ".o_command_palette_search input[placeholder='Search conversations']",
        "Mario"
    );
    await advanceTime(CONVERSATION_SEARCH_DELAY);
    await contains(".o_command.focused:has(:text('Mario')):count(1)").click();
    await waitFor(".o-mail-ChatWindow-displayName:text('Mario'):count(1)");
});

test("can open channel from @channel_name in command palette", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({
        name: "general",
        channel_member_ids: [
            Command.create({
                partner_id: serverState.partnerId,
                last_interest_dt: "2021-01-02 10:00:00", // same last interest to sort by id
            }),
        ],
    });
    pyEnv["discuss.channel"].create({
        name: "project",
        channel_member_ids: [
            Command.create({
                partner_id: serverState.partnerId,
                last_interest_dt: "2021-01-02 10:00:00", // same last interest to sort by id
            }),
        ],
    });
    await start();
    triggerHotkey("control+k");
    await insertText(".o_command_palette_search input", "@");
    await waitFor(".o_command:count(4)");
    await waitFor(".o_command:eq(0):text('project'):count(1)");
    await waitFor(".o_command:eq(1):text('general'):count(1)");
    await waitFor(".o_command:eq(2):text('OdooBot'):count(1)");
    await waitFor(".o_command:eq(3):text('Mitchell Admin'):count(1)"); // self-conversation
    await contains(".o_command.focused:text('project'):count(1)").click();
    await waitFor(".o-mail-ChatWindow-displayName:text('project'):count(1)");
});

test("Conversation mentions in the command palette with @", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Mario" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "group",
        name: "",
    });
    const messageId = pyEnv["mail.message"].create({
        author_id: partnerId,
        model: "discuss.channel",
        res_id: channelId,
        body: "@Mitchell Admin",
        needaction: true,
    });
    pyEnv["mail.notification"].create({
        mail_message_id: messageId,
        notification_type: "inbox",
        res_partner_id: serverState.partnerId,
    });
    await start();
    triggerHotkey("control+k");
    await insertText(".o_command_palette_search input", "@", { replace: true });
    await mailContains(".o_command_palette .o_command_category", {
        contains: [
            ["span.fw-bold:text('Mentions')"],
            [".o_command.focused .o_command_name:text('Mitchell Admin and Mario')"],
        ],
    });
    // can also make self conversation
    await mailContains(".o_command_palette .o_command_category", {
        contains: [[".o_command_name:text('Mitchell Admin')"]],
    });
    await contains(".o_command.focused:count(1)").click();
    await waitFor(".o-mail-ChatWindow:has(:text('Mitchell Admin and Mario')):count(1)");
});

test("Max 3 most recent conversations in command palette of Discuss", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "channel_1" });
    pyEnv["discuss.channel"].create({ name: "channel_2" });
    pyEnv["discuss.channel"].create({ name: "channel_3" });
    pyEnv["discuss.channel"].create({ name: "channel_4" });
    await start();
    triggerHotkey("control+k");
    await insertText(".o_command_palette_search input", "@", { replace: true });
    await mailContains(".o_command_palette .o_command_category", {
        contains: [["span.fw-bold:text('Recent')"], [".o_command", { count: 3 }]],
    });
});

test("only partners with dedicated users will be displayed in command palette", async () => {
    const pyEnv = await startServer();
    const demoUid = pyEnv["res.users"].create({ name: "Demo" });
    pyEnv["res.partner"].create({ name: "Demo", user_ids: [demoUid] });
    pyEnv["res.partner"].create({ name: "Portal" });
    await start();
    triggerHotkey("control+k");
    await insertText(".o_command_palette_search input", "@");
    await waitFor(".o_command_name:count(3)");
    await waitFor(".o_command_name:text('Demo'):count(1)");
    await waitFor(".o_command_name:text('OdooBot'):count(1)");
    await waitFor(".o_command_name:text('Mitchell Admin'):count(1)"); // self-conversation
    await waitForNone(".o_command_name:text('Portal')");
});

test("hide conversations in recent if they have mentions", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: serverState.odoobotId }),
        ],
        channel_type: "chat",
    });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        model: "discuss.channel",
        res_id: channelId,
        body: "@OdooBot",
    });
    // Load the channel as channels are not returned alongside partners to invite, in which
    // case the unread state of the chat is unknown.
    setupChatHub({ folded: [channelId] });
    await start();
    triggerHotkey("control+k");
    await insertText(".o_command_palette_search input", "@", { replace: true });
    await waitFor(".o_command_category span.fw-bold:text('Mentions'):count(1)");
    await waitFor(
        ".o_command_palette .o_command_category .o_command_name:text('OdooBot'):count(1)"
    );
});

test("Ctrl-K opens @ command palette in discuss app", async () => {
    await start();
    await openDiscuss();
    triggerHotkey("control+k");
    await waitFor(".o_command_palette_search:text('@'):count(1)");
});

test("Favorite channels come first in default command palette category", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create(range(10).map((n) => ({ name: `channel_${n}` })));
    const later = luxon.DateTime.now().plus({ day: 1 });
    mockDate(
        `${later.year}-${later.month}-${later.day} ${later.hour}:${later.minute}:${later.second}`
    );
    pyEnv["discuss.channel"].create([
        {
            name: "favorite_1",
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId, is_favorite: true }),
            ],
        },
        {
            name: "favorite_2",
            channel_member_ids: [
                Command.create({ partner_id: serverState.partnerId, is_favorite: true }),
            ],
        },
    ]);
    pyEnv["discuss.channel"].create(range(10, 20).map((n) => ({ name: `channel_${n}` })));
    await start();
    triggerHotkey("control+k");
    await insertText(".o_command_palette_search input", "@", { replace: true });
    await waitFor(
        ".o_command_category:not(:has(:text(Recent))) .o_command:eq(0):text(favorite_1):count(1)"
    );
    await waitFor(
        ".o_command_category:not(:has(:text(Recent))) .o_command:eq(1):text(favorite_2):count(1)"
    );
});
