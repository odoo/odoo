import {
    actionPanel,
    click,
    contains as mailContains,
    defineMailModels,
    hover,
    isInViewportOf,
    onRpcAfter,
    onRpcBefore,
    openDiscuss,
    scroll,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { describe, disableAnimations, test, waitFor, waitForNone, waitUntil } from "@odoo/hoot";
import {
    Command,
    contains,
    getService,
    serverState,
    withUser,
} from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

async function assertPinnedPanelUnpinCount(expectedCount) {
    await mailContains(".dropdown-item", { text: "Unpin", count: expectedCount });
    await click(".o-mail-DiscussContent-header button[title='Pinned Messages']");
    await mailContains(`${actionPanel("Pinned Messages")} .o-mail-Message`, {
        text: "Test pinned message",
    });
    await mailContains(
        `${actionPanel("Pinned Messages")} button[title='Unpin'] [data-icon='keep_off']`,
        { count: expectedCount }
    );
}

test("Pin message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        body: "Hello world!",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`); // wait for auto-open of this panel
    await click(".o-mail-DiscussContent-header button[title='Pinned Messages']");
    await waitFor(
        `${actionPanel(
            "Pinned Messages"
        )} p:text("This channel doesn't have any pinned messages."):count(1)`
    );
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await contains(".dropdown-item:has([data-icon='push_pin']):text('Pin'):count(1)").click();
    await contains(
        ".modal-footer button:has([data-icon='push_pin']):text('Pin Message'):count(1)"
    ).click();
    await waitFor(
        `${actionPanel("Pinned Messages")} .o-mail-Message:has(:text('Hello world!')):count(1)`
    );
});

test("A message pinned again while the pinned messages load stays in the panel", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
    });
    const [, laterId] = pyEnv["mail.message"].create([
        {
            body: "Already pinned",
            message_type: "comment",
            model: "discuss.channel",
            pinned_at: "2025-01-01 00:00:00",
            res_id: channelId,
        },
        {
            body: "Pinned again",
            message_type: "comment",
            model: "discuss.channel",
            pinned_at: "2025-01-02 00:00:00",
            res_id: channelId,
        },
    ]);
    // Bob unpins the other message just before the answer of the pinned messages is built, which
    // is then held until he pinned it again.
    let isPinnedMessagesFetch = false;
    const answerBuilt = Promise.withResolvers();
    const releaseAnswer = Promise.withResolvers();
    onRpcBefore("/mail/store", (args) => {
        isPinnedMessagesFetch = args.fetch_params.some(
            ([name, params]) =>
                name === "mail.thread" && params?.request_list?.includes("pinnedMessages")
        );
        if (isPinnedMessagesFetch) {
            pyEnv["mail.message"].write([laterId], { pinned_at: false });
        }
    });
    onRpcAfter("/mail/store", async (response) => {
        if (!isPinnedMessagesFetch) {
            return;
        }
        isPinnedMessagesFetch = false;
        await response;
        answerBuilt.resolve();
        await releaseAnswer.promise;
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Thread .o-mail-Message:has(:text('Pinned again')):count(1)");
    await contains(
        ".o-mail-DiscussContent-header button[title='Pinned Messages']:count(1)"
    ).click();
    await answerBuilt.promise;
    const store = getService("mail.store");
    const message = store["mail.message"].get(laterId);
    const pinnedAt = message.pinned_at;
    await withUser(bobUserId, () =>
        pyEnv["discuss.channel"].set_message_pin(channelId, laterId, true)
    );
    await waitUntil(() => message.pinned_at && !message.pinned_at.equals(pinnedAt));
    releaseAnswer.resolve();
    const thread = store["discuss.channel"].get(channelId).thread;
    await waitUntil(() => thread.pinnedMessagesState === "loaded");
    // Both messages of the channel, the one pinned again included.
    await waitFor(`${actionPanel("Pinned Messages")} .o-mail-Message:count(2)`);
});

test("Open pinned messages panel fetches its list again for a fresher count", async () => {
    const pyEnv = await startServer();
    const bobPartnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const bobUserId = pyEnv["res.users"].create({ partner_id: bobPartnerId });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: bobPartnerId }),
        ],
    });
    const messageIds = pyEnv["mail.message"].create(
        [...Array(40).keys()].map((i) => ({
            body: `Message ${i}`,
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        }))
    );
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Thread .o-mail-Message:count(30)");
    await contains(
        ".o-mail-DiscussContent-header button[title='Pinned Messages']:count(1)"
    ).click();
    const pinnedPanel = actionPanel("Pinned Messages");
    await waitFor(
        `${pinnedPanel}:contains("This channel doesn't have any pinned messages."):count(1)`
    );
    // Bob pins a message that is not loaded here: the notification has the count, not the
    // message data.
    const store = getService("mail.store");
    const notLoadedId = messageIds.find((id) => !store["mail.message"].get(id));
    await withUser(bobUserId, () =>
        pyEnv["discuss.channel"].set_message_pin(channelId, notLoadedId, true)
    );
    await waitFor(`${pinnedPanel} .o-mail-Message:count(1)`);
});

test("Unpin message", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        body: "Hello world!",
        model: "discuss.channel",
        res_id: channelId,
        pinned_at: "2023-03-30 11:27:11",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`); // wait for auto-open of this panel
    await click(".o-mail-DiscussContent-header button[title='Pinned Messages']");
    await waitFor(`${actionPanel("Pinned Messages")} .o-mail-Message:count(1)`);
    await hover(".o-mail-Thread .o-mail-Message");
    await click(".o-mail-Thread .o-mail-Message [title='Expand']");
    await contains(".dropdown-item:has([data-icon='keep_off']):text('Unpin'):count(1)").click();
    await contains(
        ".modal-footer button:has([data-icon='keep_off']):text('Unpin Message'):count(1)"
    ).click();
    await waitForNone(`${actionPanel("Pinned Messages")} .o-mail-Message`);
});

test("Open pinned panel from notification", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        body: "Hello world!",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await hover(":nth-child(1 of .o-mail-Message)");
    await click(":nth-child(1 of .o-mail-Message) [title='Expand']");
    await click(".dropdown-item:text('Pin')");
    await click(".modal-footer button:text('Pin Message')");
    await waitForNone(actionPanel("Pinned Messages"));
    await waitFor(
        `.o-mail-NotificationMessage span:text('${serverState.partnerName} pinned a message to this channel.'):count(1)`
    );
    await waitFor(
        ".o-mail-NotificationMessage-seeAllPins:text('See all pinned messages.'):count(1)"
    );
    await waitFor(
        ".o-mail-NotificationMessage a[data-oe-type='highlight']:text('a message'):count(1)"
    );
    await click(
        ".o-mail-NotificationMessage a[data-oe-type='pin-menu']:text('all pinned messages')"
    );
    await waitFor(`${actionPanel("Pinned Messages")}:count(1)`);
});

test("Jump to message", async () => {
    disableAnimations();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        body: "Hello world!",
        model: "discuss.channel",
        res_id: channelId,
        pinned_at: "2023-04-03 08:15:04",
    });
    for (let i = 0; i < 20; i++) {
        pyEnv["mail.message"].create({
            body: "Non Empty Body ".repeat(25),
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`); // wait for auto-open of this panel
    await click(".o-mail-DiscussContent-header button[title='Pinned Messages']");
    await click(`${actionPanel("Pinned Messages")} a[role='button']:text('Jump')`);
    await mailContains(".o-mail-Thread .o-mail-Message-body:text('Hello world!')", {
        visible: true,
    });
});

test("Jump to message after a jump that needs no scroll", async () => {
    disableAnimations();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        body: "First pinned",
        model: "discuss.channel",
        res_id: channelId,
        pinned_at: "2023-04-03 08:15:04",
    });
    for (let i = 0; i < 20; i++) {
        pyEnv["mail.message"].create({
            body: "Non Empty Body ".repeat(25),
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    pyEnv["mail.message"].create({
        body: "Last pinned",
        model: "discuss.channel",
        res_id: channelId,
        pinned_at: "2023-04-03 08:16:04",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(`${actionPanel("Members")}:count(1)`); // wait for auto-open of this panel
    await click(".o-mail-DiscussContent-header button[title='Pinned Messages']");
    await mailContains(".o-mail-Thread", { setScroll: 0 });
    await click(".card:has(:text(First pinned)) .o-mail-MessageCard-jump");
    await waitFor(".o-mail-Message.o-highlighted:has(:text(First pinned)):count(1)");
    await click(".card:has(:text(Last pinned)) .o-mail-MessageCard-jump");
    await isInViewportOf(".o-mail-Thread .o-mail-Message-body:text(Last pinned)", ".o-mail-Thread");
});

test("Jump to message from notification", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        body: "Hello world!",
        model: "discuss.channel",
        res_id: channelId,
    });
    for (let i = 0; i < 20; i++) {
        pyEnv["mail.message"].create({
            body: "Non Empty Body ".repeat(25),
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message:count(21)");
    await hover(":nth-child(1 of .o-mail-Message)");
    await click(":nth-child(1 of .o-mail-Message) [title='Expand']");
    await click(".dropdown-item:text('Pin')");
    await click(".modal-footer button:text('Pin Message')");
    await waitFor(".o-mail-NotificationMessage:count(1)");
    await scroll(".o-mail-Thread", "bottom");
    await mailContains(".o-mail-Thread", { scroll: "bottom" });
    await click(".o-mail-NotificationMessage a[data-oe-type='highlight']:text('a message')");
    await mailContains(".o-mail-Thread", { count: 0, scroll: "bottom" });
});

test("can add reactions from pinned panel", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        body: "Hello world!",
        model: "discuss.channel",
        res_id: channelId,
        pinned_at: "2025-10-09 11:15:04",
    });
    await start();
    await openDiscuss(channelId);
    await hover(".o-mail-Message");
    await click(".o-mail-Message-actions [title='Add a Reaction']");
    await click(".o-mail-QuickReactionMenu button:text('👍')");
    await waitFor(".o-mail-MessageReaction:text('👍 1'):count(1)");
    await click(".o-mail-DiscussContent-header button[title='Pinned Messages']");
    await hover(`${actionPanel("Pinned Messages")} .o-mail-Message`);
    await click(`${actionPanel("Pinned Messages")} .o-mail-Message [title='Add a Reaction']`);
    await click(".o-mail-QuickReactionMenu button:text('👍')");
    await waitForNone(".o-mail-MessageReaction");
});

test("Guest user cannot see unpin button", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        channel_type: "channel",
    });
    pyEnv["mail.message"].create({
        body: "Test pinned message",
        model: "discuss.channel",
        res_id: channelId,
        pinned_at: "2023-03-30 11:27:11",
    });
    await start({ authenticateAs: false });
    await openDiscuss(channelId);
    await mailContains(".o-mail-Message", { text: "Test pinned message" });
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await mailContains(".dropdown-item", { text: "Reply" });
    await mailContains(".dropdown-item", { text: "Unpin", count: 0 });
    await assertPinnedPanelUnpinCount(0);
});

test("Internal user can see unpin button", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        body: "Test pinned message",
        model: "discuss.channel",
        res_id: channelId,
        pinned_at: "2023-03-30 11:27:11",
    });
    await start();
    await openDiscuss(channelId);
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Expand']");
    await assertPinnedPanelUnpinCount(1);
});
