import {
    click,
    defineMailModels,
    onRpcBefore,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { DISCUSS_ACTION_ID } from "@mail/../tests/mock_server/mail_mock_server";

import { describe, expect, test } from "@odoo/hoot";
import { animationFrame, waitFor } from "@odoo/hoot-dom";

import { range } from "@web/core/utils/numbers";
import { redirect } from "@web/core/utils/urls";
import { Command, defineActions, onRpc, serverState } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();
defineActions([
    {
        id: DISCUSS_ACTION_ID,
        path: "discuss",
        tag: "mail.action_discuss",
        type: "ir.actions.client",
    },
]);

async function setupChannel() {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        name: "General",
    });
    const messageIds = pyEnv["mail.message"].create(
        range(100).map((i) => ({
            author_id: partnerId,
            body: `message ${i}`,
            model: "discuss.channel",
            res_id: channelId,
        }))
    );
    const [selfMember] = pyEnv["discuss.channel.member"].search_read([
        ["partner_id", "=", serverState.partnerId],
        ["channel_id", "=", channelId],
    ]);
    pyEnv["discuss.channel.member"].write([selfMember.id], {
        new_message_separator: messageIds[70],
    });
    return { channelId, messageIds, pyEnv, selfMemberId: selfMember.id };
}

test("loading the discuss app on a channel fetches its data along with the store init", async () => {
    const { channelId, pyEnv } = await setupChannel();
    pyEnv["discuss.channel"].create({
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        name: "Sales",
    });
    onRpcBefore("/mail/store", ({ fetch_params }) =>
        expect.step(
            fetch_params
                .map((param) => (typeof param === "string" ? param : param[0]))
                .sort()
                .join(", ")
        )
    );
    redirect(`/odoo/discuss?active_id=discuss.channel_${channelId}`);
    await start();
    await waitFor(".o-mail-Thread-newMessage:count(1) + .o-mail-Message:contains('message 70')");
    await waitFor(".o-mail-Message:count(59)");
    await waitFor(".o-discuss-ChannelMember:contains('Bob')");
    await waitFor(".o-mail-MessagingMenuItem:contains('Sales')");
    await expect.waitForSteps([
        "/mail/messaging_menu/discuss.channel/load_more",
        [
            "/discuss/channel/members",
            "/mail/messaging_menu/initialize_counters",
            "discuss.channel",
            "failures",
            "init_messaging",
            "systray_get_activities",
        ].join(", "),
        "/discuss/channel/messages",
    ]);
});

test("loading the discuss app on a channel shows its messages arrived before the channel", async () => {
    const { channelId } = await setupChannel();
    const messagesRequested = Promise.withResolvers();
    onRpc("/mail/store", async (request) => {
        const { params } = await request.json();
        if (params.fetch_params.includes("init_messaging")) {
            await messagesRequested.promise;
            await animationFrame();
        }
        if (params.fetch_params.some((param) => param[0] === "/discuss/channel/messages")) {
            expect.step("messages");
            messagesRequested.resolve();
        }
    });
    redirect(`/odoo/discuss?active_id=discuss.channel_${channelId}`);
    await start();
    await waitFor(".o-mail-Thread-newMessage:count(1) + .o-mail-Message:contains('message 70')");
    await waitFor(".o-mail-Message:count(59)");
    await waitFor(".o-discuss-ChannelMember:contains('Bob')");
    await expect.waitForSteps(["messages"]);
});

test("loading the discuss app on a channel splits its messages on the server anchor", async () => {
    const { channelId, messageIds, pyEnv, selfMemberId } = await setupChannel();
    onRpc("/mail/store", async (request) => {
        const { params } = await request.json();
        if (params.fetch_params.some((param) => param[0] === "/discuss/channel/messages")) {
            // The channel is read in another tab after the channel request is served.
            await animationFrame();
            pyEnv["discuss.channel.member"].write([selfMemberId], {
                new_message_separator: messageIds[90],
            });
        }
    });
    redirect(`/odoo/discuss?active_id=discuss.channel_${channelId}`);
    await start();
    await waitFor(".o-mail-Message:contains('message 90')");
    await click("button:text(Load More)");
    await waitFor(".o-mail-Message:contains('message 60')");
});
