import {
    click,
    defineMailModels,
    hover,
    insertText,
    openDiscuss,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { Store } from "@mail/../tests/mock_server/store";
import { animationFrame, describe, expect, test } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import { Command, serverState } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

test("forward a message to a channel and to a person", async () => {
    const pyEnv = await startServer();
    const marioUserId = pyEnv["res.users"].create({ name: "Mario" });
    const marioPartnerId = pyEnv["res.partner"].create({ name: "Mario", user_ids: [marioUserId] });
    const generalId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
    });
    pyEnv["discuss.channel"].create({
        name: "sales",
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
    });
    pyEnv["mail.message"].create({
        author_id: marioPartnerId,
        body: "Big deal signed",
        message_type: "comment",
        model: "discuss.channel",
        res_id: generalId,
    });
    await start();
    await openDiscuss(generalId);
    await hover(".o-mail-Message:has(:text('Big deal signed'))");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Forward')");
    await waitFor(".o-mail-MessageForwardDialog-send:disabled:count(1)");
    await click(".o-mail-MessageForwardDialog-target:has(:text('sales'))");
    await insertText(".o-mail-MessageForwardDialog-search", "Mario");
    await click(".o-mail-MessageForwardDialog-target:has(:text('Mario'))");
    await insertText(".o-mail-MessageForwardDialog-body", "FYI");
    await click(".o-mail-MessageForwardDialog-send:enabled");
    await waitFor(".o_notification:text('Message forwarded to sales and Mario'):count(1)");
    await click(".o-mail-NotificationItem:has(:text('sales'))");
    await waitFor(".o-mail-Message:eq(0):has(:text('FYI')):count(1)");
    await waitFor(
        ".o-mail-Message:eq(1):has(.o-mail-MessageForwarded:text('Forwarded from general')):has(:text('Big deal signed')):count(1)"
    );
    await waitFor(".o-mail-Message-author:text('Mitchell Admin'):count(1)");
    expect(".o-mail-Message-author").toHaveCount(1);
    await click(".o-mail-MessageForwarded a");
    await waitFor(".o-mail-DiscussContent-threadName:value(general):count(1)");
    await waitFor(".o-mail-Message.o-highlighted:has(:text('Big deal signed')):count(1)");
});

test("forwarded message received live fetches its original message", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    // a public channel the user can read without being a member: its messages are not loaded
    const generalId = pyEnv["discuss.channel"].create({
        name: "general",
        channel_member_ids: [Command.create({ partner_id: bobPartnerId })],
    });
    const salesId = pyEnv["discuss.channel"].create({
        name: "sales",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
    });
    const originalId = pyEnv["mail.message"].create({
        body: "Big deal signed",
        message_type: "comment",
        model: "discuss.channel",
        res_id: generalId,
    });
    pyEnv["mail.message"].create({
        author_id: bobPartnerId,
        body: "Hello",
        message_type: "comment",
        model: "discuss.channel",
        res_id: salesId,
    });
    await start();
    await openDiscuss(salesId);
    await waitFor(".o-mail-Message:has(:text('Hello')):count(1)");
    const forwardedId = pyEnv["mail.message"].create({
        author_id: bobPartnerId,
        body: "Big deal signed",
        forwarded_from_id: originalId,
        is_forwarded: true,
        message_type: "comment",
        model: "discuss.channel",
        res_id: salesId,
    });
    const storeData = new Store()
        .add(pyEnv["mail.message"].browse(forwardedId), "_store_message_fields")
        .as_dict();
    // the members of a channel only receive the id of the original message
    storeData["mail.message"] = storeData["mail.message"].filter(({ id }) => id !== originalId);
    const [channel] = pyEnv["discuss.channel"].read(salesId);
    pyEnv["bus.bus"]._sendone(channel, "discuss.channel/new_message", {
        id: salesId,
        store_data: storeData,
    });
    await waitFor(
        ".o-mail-Message:has(.o-mail-MessageForwarded:text('Forwarded from general')):has(:text('Big deal signed')):count(1)"
    );
});

test("forward to at most 5 conversations at a time", async () => {
    const pyEnv = await startServer();
    const channelIds = pyEnv["discuss.channel"].create(
        ["general", "sales", "support", "marketing", "events", "random"].map((name) => ({
            name,
            channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        }))
    );
    pyEnv["mail.message"].create({
        body: "Hello",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelIds[0],
    });
    await start();
    await openDiscuss(channelIds[0]);
    await hover(".o-mail-Message:has(:text('Hello'))");
    await click(".o-mail-Message [title='Expand']");
    await click(".o-dropdown-item:text('Forward')");
    for (const name of ["general", "sales", "support", "marketing"]) {
        await click(`.o-mail-MessageForwardDialog-target:has(:text('${name}'))`);
    }
    await waitFor(".o-mail-MessageForwardDialog-target.o-selected:count(4)");
    expect(".o-mail-MessageForwardDialog-limit").toHaveCount(0);
    await click(".o-mail-MessageForwardDialog-target:has(:text('events'))");
    await waitFor(".o-mail-MessageForwardDialog-target.o-selected:count(5)");
    await waitFor(
        ".o-mail-MessageForwardDialog-limit:text('Maximum 5 conversations at a time.'):count(1)"
    );
    await waitFor(
        ".o-mail-MessageForwardDialog-target[aria-disabled]:has(:text('random')):count(1)"
    );
    await click(".o-mail-MessageForwardDialog-target:has(:text('random'))");
    await animationFrame();
    expect(".o-mail-MessageForwardDialog-target.o-selected").toHaveCount(5);
    expect(".o-mail-MessageForwardDialog-target.o-selected:has(:text('random'))").toHaveCount(0);
    await click(".o-mail-MessageForwardDialog-target:has(:text('events'))");
    await waitFor(".o-mail-MessageForwardDialog-target.o-selected:count(4)");
    expect(".o-mail-MessageForwardDialog-limit").toHaveCount(0);
});

test("forwarded message without access to its original message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "general" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Secret plans",
        is_forwarded: true,
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-MessageForwarded:text('Forwarded'):count(1)");
    await animationFrame();
    expect(".o-mail-MessageForwarded a").toHaveCount(0);
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await waitFor(".o-dropdown-item:text('Delete'):count(1)");
    expect(".o-dropdown-item:text('Edit')").toHaveCount(0);
});
