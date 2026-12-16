import {
    defineMailModels,
    insertText,
    openDiscuss,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { describe, test, waitFor, waitForNone } from "@odoo/hoot";

import { Command, contains, getService, serverState } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

test("call participants and invitees are grouped in their own box", async () => {
    const pyEnv = await startServer();
    const [aliceUserId, bobUserId] = pyEnv["res.users"].create([
        { name: "Alice", im_status: "online" },
        { name: "Bob", im_status: "online" },
    ]);
    const [alicePartnerId, bobPartnerId, lauriePartnerId] = pyEnv["res.partner"].create([
        { name: "Alice", user_ids: [aliceUserId] },
        { name: "Bob", user_ids: [bobUserId] },
        { name: "Laurie" },
    ]);
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: alicePartnerId }),
            Command.create({ partner_id: bobPartnerId }),
            Command.create({ partner_id: lauriePartnerId }),
        ],
    });
    const [aliceMemberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", alicePartnerId],
    ]);
    pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: aliceMemberId,
        channel_id: channelId,
    });
    const [laurieMemberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", lauriePartnerId],
    ]);
    const laurieSessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: laurieMemberId,
        channel_id: channelId,
    });
    pyEnv["discuss.channel.member"].write([laurieMemberId], {
        rtc_inviting_session_id: laurieSessionId,
    });
    await start();
    await openDiscuss(channelId);
    await contains("[title='Join Call']:count(1)").click();
    await waitFor(
        ".o-discuss-InCallMembers h6:text('In this call - 2') + div .o-discuss-ChannelMember:text('Mitchell Admin'):count(1)"
    );
    await waitFor(
        ".o-discuss-InCallMembers h6:text('In this call - 2') + div .o-discuss-ChannelMember:text('Alice'):count(1)"
    );
    await waitFor(
        ".o-mail-ConversationDetails-tabPanel h6:text('Also invited - 1') + div .o-discuss-ChannelMember:text('Laurie'):count(1)"
    );
    await waitFor(
        ".o-mail-ConversationDetails-tabPanel h6:text('Online - 1') + div .o-discuss-ChannelMember:text('Bob'):count(1)"
    );
    await waitForNone(".o-mail-ConversationDetails-tabPanel h6:contains('In this call')");
    await waitFor(".o-discuss-ChannelMember:count(4)");
    await insertText("input[placeholder='Search members']", "Alice");
    await waitFor(
        ".o-mail-ConversationDetails-tabPanel .o-discuss-ChannelMember:text('Alice'):count(1)"
    );
});

test("can see who is talking among call participants", async () => {
    const pyEnv = await startServer();
    const [aliceUserId, bobUserId] = pyEnv["res.users"].create([
        { name: "Alice", im_status: "online" },
        { name: "Bob", im_status: "online" },
    ]);
    const [alicePartnerId, bobPartnerId] = pyEnv["res.partner"].create([
        { name: "Alice", user_ids: [aliceUserId] },
        { name: "Bob", user_ids: [bobUserId] },
    ]);
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: alicePartnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
    });
    const [aliceMemberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", alicePartnerId],
    ]);
    const aliceSessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: aliceMemberId,
        channel_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains("[title='Join Call']:count(1)").click();
    // Talking indicator shows up while Alice is actually talking.
    const store = getService("mail.store");
    store["discuss.channel.rtc.session"].get(aliceSessionId).isTalking = true;
    await waitFor(
        ".o-discuss-InCallMembers .o-discuss-ChannelMember:has(:text('Alice')) .o-discuss-TalkingAudioBars:count(1)"
    );
});
