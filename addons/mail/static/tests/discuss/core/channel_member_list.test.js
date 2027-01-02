import {
    actionPanel,
    click,
    contains as mailContains,
    defineMailModels,
    insertText,
    listenStoreFetch,
    openDiscuss,
    start,
    startServer,
    waitStoreFetch,
} from "@mail/../tests/mail_test_helpers";
import { animationFrame, describe, expect, test } from "@odoo/hoot";
import { rightClick, waitFor, waitForNone } from "@odoo/hoot-dom";
import { mockDate } from "@odoo/hoot-mock";

import {
    Command,
    contains,
    getService,
    onRpc,
    serverState,
    withUser,
} from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

test("there should be a button to show member list in the thread view topbar initially", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "channel",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor("[title='Members']:count(1)");
});

test("should show member list when clicking on member list button in thread view topbar", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "channel",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`); // open by default
    await contains("[title='Members']:count(1)").click();
    await waitForNone(actionPanel("Members"));
    await contains("[title='Members']:count(1)").click();
    await waitFor(`${actionPanel("Members")}:count(1)`);
});

test("should have correct members in member list", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "channel",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-discuss-ChannelMember:count(2)");
    await mailContains(".o-discuss-ChannelMember:text('" + serverState.partnerName + "')");
    await waitFor(".o-discuss-ChannelMember:text('Demo'):count(1)");
});

test("members should be correctly categorised into online/offline/others", async () => {
    const pyEnv = await startServer();
    const [onlinePartnerId, idlePartnerId, offlinePartnerId, noUserPartnerId] = pyEnv[
        "res.partner"
    ].create([
        { name: "Online Partner", user_ids: [Command.create({ im_status: "online" })] },
        { name: "Idle Partner", user_ids: [Command.create({ im_status: "away" })] },
        { name: "Offline Partner", user_ids: [Command.create({ im_status: "offline" })] },
        { name: "No User Partner" },
    ]);
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChanel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: onlinePartnerId }),
            Command.create({ partner_id: idlePartnerId }),
            Command.create({ partner_id: offlinePartnerId }),
            Command.create({ partner_id: noUserPartnerId }),
        ],
        channel_type: "channel",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")} h6:text('Online - 3'):count(1)`);
    await waitFor(`${actionPanel("Members")} h6:text('Offline - 1'):count(1)`);
    await waitFor(`${actionPanel("Members")} h6:text('Others - 1'):count(1)`);
});

test("chat with member should be opened after clicking on channel member", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "channel",
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-discuss-ChannelMember:has(:text('Demo')).cursor-pointer:count(1)").click();
    await waitFor(".o-mail-avatar-card-name:text('Demo'):count(1)");
    await contains(".o-discuss-ChannelMember:has(:text('Demo')).o-active:count(1)").click();
    await contains(".o_avatar_card button:text('Send message'):count(1)").click();
    await waitFor(".o-mail-AutoresizeInput[title='Demo']:count(1)");
});

test("Avatar card shows status message", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    pyEnv["res.users"].create({ partner_id: partnerId, status_message: "Off on this Tuesday" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "channel",
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-discuss-ChannelMember:has(:text('Demo')):count(1)").click();
    await waitFor(".o-mail-avatar-card-name:text('Demo'):count(1)");
    await waitFor(".o-mail-AvatarCard-statusMessage:text('Off on this Tuesday'):count(1)");
});

test("Avatar card shows local timezone", async () => {
    mockDate("2026-01-01 12:00:00");
    const pyEnv = await startServer();
    pyEnv["res.partner"].write([serverState.partnerId], { tz: "Europe/Brussels" });
    const partnerId = pyEnv["res.partner"].create({ name: "Demo", tz: "Asia/Kolkata" });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "channel",
    });
    listenStoreFetch(["avatar_card"]);
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`);
    // Case 1: correspondent tz !== self tz
    await contains(".o-discuss-ChannelMember:has(:text('Demo')):count(1)").click();
    await waitStoreFetch(["avatar_card"]);
    await animationFrame();
    await waitFor(".o-mail-avatar-card-name:text('Demo'):count(1)");
    await waitFor(".o-mail-avatar-card-localtime:contains('05:30 PM local time'):count(1)");
    await contains(".o-mail-Thread:count(1)").click();
    await waitForNone(".o-mail-avatar-card-name:text('Demo')");
    // Case 2: correspondent tz === self tz ('localtime' tz)
    pyEnv["res.partner"].write([partnerId], { tz: "localtime" });
    await contains(".o-discuss-ChannelMember:has(:text('Demo')):count(1)").click();
    await waitStoreFetch(["avatar_card"]);
    await animationFrame();
    await waitFor(".o-mail-avatar-card-name:text('Demo'):count(1)");
    await waitForNone(".o-mail-avatar-card-localtime");
    await contains(".o-mail-Thread:count(1)").click();
    await waitForNone(".o-mail-avatar-card-name:text('Demo')");
    // Case 3: correspondent tz === self tz (explicit tz)
    pyEnv["res.partner"].write([partnerId], { tz: "Europe/Brussels" });
    await contains(".o-discuss-ChannelMember:has(:text('Demo')):count(1)").click();
    await waitStoreFetch(["avatar_card"]);
    await animationFrame();
    await waitFor(".o-mail-avatar-card-name:text('Demo'):count(1)");
    await waitForNone(".o-mail-avatar-card-localtime");
});

test("should show a button to load more members if they are not all loaded", async () => {
    // Test assumes at most 100 members are loaded at once.
    const pyEnv = await startServer();
    const channel_member_ids = [];
    for (let i = 0; i < 101; i++) {
        const partnerId = pyEnv["res.partner"].create({ name: "name" + i });
        channel_member_ids.push(Command.create({ partner_id: partnerId }));
    }
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_type: "channel",
    });
    await start();
    await openDiscuss(channelId);
    pyEnv["discuss.channel"].write([channelId], { channel_member_ids });
    await waitFor(`${actionPanel("Members")} button:text('Load more'):count(1)`);
});

test("Load more button should load more members", async () => {
    const pyEnv = await startServer();
    const channel_member_ids = [];
    for (let i = 0; i < 101; i++) {
        const partnerId = pyEnv["res.partner"].create({ name: "name" + i });
        channel_member_ids.push(Command.create({ partner_id: partnerId }));
    }
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_type: "channel",
    });
    pyEnv["discuss.channel"].write([channelId], { channel_member_ids });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-discuss-ChannelMember:count(101)");
    await contains(`${actionPanel("Members")} [title='Load more']:count(1)`).click();
    await waitFor(".o-discuss-ChannelMember:count(102)");
});

test("Channel member count update after user joined", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const userId = pyEnv["res.users"].create({ name: "Harry" });
    pyEnv["res.partner"].create({ name: "Harry", user_ids: [userId] });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`); // wait for auto-open of this panel
    await waitFor(`${actionPanel("Members")} h6:text('Online - 1'):count(1)`);
    await contains("[title='Add People']:count(1)").click();
    await contains(".o-discuss-ChannelInvitation-selectable:has(:text('Harry')):count(1)").click();
    await contains(".o-discuss-ChannelInvitation button:text('Invite'):enabled:count(1)").click();
    await waitForNone(".o-discuss-ChannelInvitation");
    await waitFor(`${actionPanel("Members")} h6:text('Online - 2'):count(1)`);
    await waitFor(".o-discuss-ChannelMember:text('Harry'):count(1)");
});

test("Channel member count update after user left", async () => {
    const pyEnv = await startServer();
    const userId = pyEnv["res.users"].create({ name: "Dobby" });
    const partnerId = pyEnv["res.partner"].create({ name: "Dobby", user_ids: [userId] });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-discuss-ChannelMember:count(2)");
    await waitFor(".o-discuss-ChannelMember:text('Dobby'):count(1)");
    await withUser(userId, () =>
        getService("orm").call("discuss.channel", "action_unfollow", [channelId])
    );
    await waitFor(".o-discuss-ChannelMember:count(1)");
    await waitForNone(".o-discuss-ChannelMember:text('Dobby')");
});

test("Can search member", async () => {
    const pyEnv = await startServer();
    const [partnerId1, partnerId2] = pyEnv["res.partner"].create([
        { name: "Alice" },
        { name: "Bob" },
    ]);
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId1 }),
            Command.create({ partner_id: partnerId2 }),
        ],
        channel_type: "channel",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`); // This is from auto-open of member list panel
    await waitFor(".o-discuss-ChannelMember:count(3)");
    await insertText("input[placeholder='Search members']", "Alice");
    await waitFor(".o-discuss-ChannelMember:count(1)");
    await waitFor(".o-discuss-ChannelMember:text('Alice'):count(1)");
});

test("Search does not fetch when term is more specific after empty result", async () => {
    const pyEnv = await startServer();
    const [partnerId1, partnerId2] = pyEnv["res.partner"].create([
        { name: "Alice" },
        { name: "Bob" },
    ]);
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId1 }),
            Command.create({ partner_id: partnerId2 }),
        ],
        channel_type: "channel",
    });
    const memberIds = pyEnv["discuss.channel.member"].search([["channel_id", "=", channelId]]);
    const [selfMemberId] = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", channelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    listenStoreFetch("/discuss/channel/members", { logParams: ["/discuss/channel/members"] });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`); // wait for auto-open of this panel
    await waitStoreFetch(
        `/discuss/channel/members - ${JSON.stringify({
            channel_id: channelId,
            known_member_ids: [selfMemberId], // members not fetched initially
        })}`
    );
    await waitFor(".o-discuss-ChannelMember:count(3)");
    await waitFor(".o-discuss-ChannelMember:text('Mitchell Admin'):count(1)");
    await waitFor(".o-discuss-ChannelMember:text('Alice'):count(1)");
    await waitFor(".o-discuss-ChannelMember:text('Bob'):count(1)");
    await insertText("input[placeholder='Search members']", "a");
    await waitStoreFetch(
        `/discuss/channel/members - ${JSON.stringify({
            channel_id: channelId,
            known_member_ids: memberIds,
            search_term: "a",
        })}`
    );
    await waitFor(".o-discuss-ChannelMember:count(2)");
    await waitFor(".o-discuss-ChannelMember:text('Mitchell Admin'):count(1)");
    await waitFor(".o-discuss-ChannelMember:text('Alice'):count(1)");
    await insertText("input[placeholder='Search members']", "z");
    await waitStoreFetch(
        `/discuss/channel/members - ${JSON.stringify({
            channel_id: channelId,
            known_member_ids: memberIds,
            search_term: "az",
        })}`
    );
    await waitForNone(".o-discuss-ChannelMember");
    await waitFor(`${actionPanel("Members")} span:text('No members found.'):count(1)`);
    await insertText("input[placeholder='Search members']", "z");
    await animationFrame();
    expect.verifySteps([]); // no search 'azz'
    await insertText("input[placeholder='Search members']", "b", { replace: true });
    await waitStoreFetch(
        `/discuss/channel/members - ${JSON.stringify({
            channel_id: channelId,
            known_member_ids: memberIds,
            search_term: "b",
        })}`
    );
    await waitFor(".o-discuss-ChannelMember:count(1)");
    await waitFor(".o-discuss-ChannelMember:text('Bob'):count(1)");
});

test("Search stops loading when term is skipped during a fetch", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Alice" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "channel",
    });
    let blockedFetchMembers;
    listenStoreFetch("/discuss/channel/members", {
        onRpc: () => blockedFetchMembers?.promise,
    });
    await start();
    await openDiscuss(channelId);
    await waitStoreFetch("/discuss/channel/members");
    await waitFor(".o-discuss-ChannelMember:count(2)");
    const searchInput = ".o-discuss-ChannelMemberList-search .o-mail-SearchInput";
    blockedFetchMembers = Promise.withResolvers();
    await insertText("input[placeholder='Search members']", "z");
    await waitFor(`${searchInput}.o-searching:count(1)`);
    blockedFetchMembers.resolve();
    await waitStoreFetch("/discuss/channel/members"); // no member found
    await waitFor(`${searchInput}:not(.o-searching):count(1)`);
    blockedFetchMembers = Promise.withResolvers();
    await insertText("input[placeholder='Search members']", "Alice", { replace: true });
    await waitFor(".o-discuss-ChannelMember:count(1)");
    await waitFor(`${searchInput}.o-searching:count(1)`);
    await insertText("input[placeholder='Search members']", "zz", { replace: true });
    await waitFor(`${searchInput}:not(.o-searching):count(1)`);
});

test("Shows a hint to narrow member search when there's more than 100 matches", async () => {
    const pyEnv = await startServer();
    const channel_member_ids = [Command.create({ partner_id: serverState.partnerId })];
    for (let i = 0; i < 120; i++) {
        const partnerId = pyEnv["res.partner"].create({ name: `Alice ${i}` });
        channel_member_ids.push(Command.create({ partner_id: partnerId }));
    }
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids,
        channel_type: "channel",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`);
    await waitFor(`${actionPanel("Members")} button:text('Load more'):count(1)`);
    await waitFor(".o-discuss-ChannelMember:count(101)");
    await insertText("input[placeholder='Search members']", "Alice");
    await waitFor(".o-discuss-ChannelMember:count(100)");
    const narrowSearchText = "Showing first 100 members. Narrow your search to see more.";
    await waitFor(`${actionPanel("Members")} span:text('${narrowSearchText}'):count(1)`);
    await waitForNone(`${actionPanel("Members")} button:text('Load more')`);
});

test("Members are partitioned by online/offline", async () => {
    const pyEnv = await startServer();
    const [userId_1, userId_2] = pyEnv["res.users"].create([
        { name: "Dobby", im_status: "offline" },
        { name: "John", im_status: "online" },
    ]);
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([
        { name: "Dobby", user_ids: [userId_1] },
        { name: "John", user_ids: [userId_2] },
    ]);
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId_1 }),
            Command.create({ partner_id: partnerId_2 }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-discuss-ChannelMember:count(3)");
    await waitFor("h6:text('Online - 2'):count(1)");
    await waitFor("h6:text('Offline - 1'):count(1)");
    await mailContains(".o-discuss-ChannelMember:text('John')", {
        after: ["h6:text('Online - 2')"],
        before: ["h6:text('Offline - 1')"],
    });
    await mailContains(".o-discuss-ChannelMember:text('Mitchell Admin')", {
        after: ["h6:text('Online - 2')"],
        before: ["h6:text('Offline - 1')"],
    });
    await mailContains(".o-discuss-ChannelMember:text('Dobby')", {
        after: ["h6:text('Offline - 1')"],
    });
});

test("Shows owner / admin in members panel + member actions for channel owner", async () => {
    const pyEnv = await startServer();
    const [ownerPid, demoPid, johnPid] = pyEnv["res.partner"].create([
        { name: "Owner" },
        { name: "Demo" },
        { name: "John" },
    ]);
    pyEnv["res.users"].create([
        { partner_id: ownerPid, login: "batman", password: "alfred", active: true },
        { partner_id: demoPid, active: true },
        { partner_id: johnPid, active: true },
    ]);
    const marioGid = pyEnv["mail.guest"].create({ name: "Mario" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids: [
            Command.create({ partner_id: ownerPid, channel_role: "owner" }),
            Command.create({ partner_id: demoPid, channel_role: "admin" }),
            Command.create({ partner_id: johnPid }),
            Command.create({ guest_id: marioGid }),
        ],
        channel_type: "channel",
    });
    await start({ authenticateAs: { login: "batman", password: "alfred" } });
    await openDiscuss(channelId);
    await waitFor(".o-discuss-ChannelMember:count(4)");
    await waitFor(".o-discuss-ChannelMember:has(:text(Owner)):count(1)");
    await waitFor(".o-discuss-ChannelMember:has(:text(Demo)):count(1)");
    await waitFor(".o-discuss-ChannelMember:has(:text(John)):count(1)");
    await waitFor(".o-discuss-ChannelMember:has(:text(Mario)):count(1)");
    await waitFor(
        ".o-discuss-ChannelMember:text('Owner') [data-icon='crown_f'].text-warning[title='Owner']:count(1)"
    );
    await waitFor(
        ".o-discuss-ChannelMember:text('Demo') [data-icon='crown'][title='Admin']:count(1)"
    );
    await click(".o-discuss-ChannelMember:text('Owner') [title='Member Actions']");
    await waitFor(".o-dropdown-item:count(2)");
    await waitFor(".o-dropdown-item:eq(0):has(:text(Set Admin)):count(1)");
    await waitFor(".o-dropdown-item:eq(1):has(:text(Set Member)):count(1)");
    await click(".o-mail-Thread");
    await waitForNone(".o-dropdown-item");
    await click(".o-discuss-ChannelMember:text('Demo') [title='Member Actions']");
    await waitFor(".o-dropdown-item:count(3)");
    await waitFor(".o-dropdown-item:eq(0):has(:text(Set Owner)):count(1)");
    await waitFor(".o-dropdown-item:eq(1):has(:text(Set Member)):count(1)");
    await waitFor(".o-dropdown-item:eq(2):has(:text(Remove Member)):count(1)");
    await click(".o-mail-Thread");
    await waitForNone(".o-dropdown-item");
    await click(".o-discuss-ChannelMember:text('John') [title='Member Actions']");
    await waitFor(".o-dropdown-item:count(3)");
    await waitFor(".o-dropdown-item:eq(0):has(:text(Set Owner)):count(1)");
    await waitFor(".o-dropdown-item:eq(1):has(:text(Set Admin)):count(1)");
    await waitFor(".o-dropdown-item:eq(2):has(:text(Remove Member)):count(1)");
    await click(".o-discuss-ChannelMember:text('Mario') [title='Member Actions']");
    await waitFor(".o-dropdown-item:count(1)");
    await waitFor(".o-dropdown-item:has(:text(Remove Member)):count(1)");
    await click(".o-mail-Thread");
    await waitForNone(".o-dropdown-item");
    // can right-click to open member actions dropdown
    await rightClick(".o-discuss-ChannelMember:text('Owner')");
    await waitFor(".o-discuss-ChannelMember:text('Owner')[data-right-clicking]:count(1)");
    await waitFor(".o-dropdown-item:count(2)");
    await waitFor(".o-dropdown-item:eq(0):has(:text(Set Admin)):count(1)");
    await waitFor(".o-dropdown-item:eq(1):has(:text(Set Member)):count(1)");
});

test("Can send the invitation again to a member who has not joined yet", async () => {
    mockDate("2026-01-01 12:00:00");
    const pyEnv = await startServer();
    const guestId = pyEnv["mail.guest"].create({ email: "a@b.com", name: "a@b.com" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChannel",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ guest_id: guestId, invitation_sent_dt: "2026-01-01 11:58:00" }),
        ],
        channel_type: "channel",
    });
    let isSent = false;
    onRpc("/discuss/channel/member/resend_invitation", () => {
        expect.step("resend_invitation");
        if (!isSent) {
            pyEnv["bus.bus"]._sendone(serverState.partnerId, "simple_notification", {
                message: "Could not contact the mail server.",
                type: "danger",
            });
        }
        return isSent;
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-discuss-ChannelMember:count(2)");
    await waitFor(".o-discuss-ChannelMember:has(:text('a@b.com')):count(1)");
    await waitFor(".o-discuss-ChannelMember:has(:text('Invitation Pending')):count(1)");
    await click(".o-discuss-ChannelMember:has(:text('a@b.com')) [title='Member Actions']");
    await waitFor(".o-dropdown-item:count(2)");
    await waitFor(
        ".o-dropdown-item:eq(0):has(:text(Send Invite again)):has(:text(2 min. ago)):count(1)"
    );
    await waitFor(".o-dropdown-item:eq(1):has(:text(Remove Member)):count(1)");
    await click(".o-dropdown-item:has(:text(Send Invite again))");
    await expect.waitForSteps(["resend_invitation"]);
    await waitFor(".o_notification:has(:text('Could not contact the mail server.')):count(1)");
    await animationFrame();
    expect(".o_notification:has(:text('Invitation sent again to a@b.com.'))").toHaveCount(0);
    isSent = true;
    await click(".o-discuss-ChannelMember:has(:text('a@b.com')) [title='Member Actions']");
    await click(".o-dropdown-item:has(:text(Send Invite again))");
    await expect.waitForSteps(["resend_invitation"]);
    await waitFor(".o_notification:has(:text('Invitation sent again to a@b.com.')):count(1)");
});
