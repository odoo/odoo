import {
    actionPanel,
    click,
    defineMailModels,
    insertText,
    openDiscuss,
    setupChatHub,
    start,
    startServer,
    triggerHotkey,
} from "@mail/../tests/mail_test_helpers";
import { animationFrame, describe, expect, test, waitFor, waitForNone } from "@odoo/hoot";
import { Command, contains, onRpc, serverState } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

const PANEL = ".o-discuss-ChannelInformationPanel";
const BUTTON = ".o-mail-DiscussContent-header button[title='Channel information']";
const DESCRIPTION = ".o-discuss-ChannelInformationPanel-description textarea";

test("edit and close channel information in Discuss", async () => {
    const pyEnv = await startServer();
    const name = "A channel with a name far too long to fit in the header of Discuss";
    const channelId = pyEnv["discuss.channel"].create({
        name,
        description: "Old description",
        create_uid: serverState.userId,
    });
    onRpc("discuss.channel", "channel_change_description", ({ route }) => expect.step(route));
    await start();
    await openDiscuss(channelId);
    await contains(BUTTON).click();
    await waitFor(`.o-discuss-ChannelInformationPanel-name textarea:value(${name}):count(1)`);
    await insertText(DESCRIPTION, "New description", { replace: true });
    triggerHotkey("Enter");
    await expect.waitForSteps(["/web/dataset/call_kw/discuss.channel/channel_change_description"]);
    await waitFor("input.o-mail-DiscussContent-threadDescription:value(New description):count(1)");
    // Escape reverts the field, then closes the popover.
    await insertText(DESCRIPTION, "Unsaved", { replace: true });
    triggerHotkey("Escape");
    await waitFor(`${DESCRIPTION}:value(New description):count(1)`);
    triggerHotkey("Escape");
    await waitForNone(PANEL);
    await contains(BUTTON).click();
    await waitFor(`${PANEL}:count(1)`);
    await contains(BUTTON).click();
    await waitForNone(PANEL);
});

test("read-only channel information without description", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Member User" });
    pyEnv["res.users"].create({ partner_id: partnerId, login: "member", password: "member" });
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        description: "   ",
        group_public_id: false,
        is_readonly: true,
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, channel_role: "owner" }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start({ authenticateAs: { login: "member", password: "member" } });
    await openDiscuss(channelId);
    await contains(BUTTON).click();
    await waitFor(".o-discuss-ChannelInformationPanel-name span:text('General'):count(1)");
    await waitFor(
        ".o-discuss-ChannelInformationPanel-description span:text('No description yet'):count(1)"
    );
    expect(`${PANEL} textarea`).toHaveCount(0);
});

test("channel information in the actions of a chat window", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        name: "General",
        description: "About everything",
        create_uid: serverState.userId,
    });
    setupChatHub({ opened: [channelId] });
    await start();
    // dropdown requires an extra delay before click (because handler is registered in useEffect)
    await waitFor(".o-mail-ChatWindow-moreActions:text('General'):count(1)");
    await contains(".o-mail-ChatWindow-moreActions:text('General')").click();
    await contains(".o-dropdown-item:text('Channel information')").click();
    await waitFor(`.o-mail-ChatWindow ${DESCRIPTION}:value(About everything):count(1)`);
    // A panel in the chat window, left with its back button.
    await click(`${actionPanel("Channel information")} button[title='Close panel']`);
    await waitForNone(PANEL);
});

test("no channel information in a chat", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-DiscussContent-header button[title='Search Messages']:count(1)");
    await animationFrame();
    expect(BUTTON).toHaveCount(0);
});
