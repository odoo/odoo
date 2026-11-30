import { StorePlugin } from "@mail/core/common/store_plugin";
import { describe } from "@odoo/hoot";
import { waitFor } from "@odoo/hoot-dom";
import {
    start,
    startServer,
    openDiscuss,
    mockGetMedia,
    onlineTest,
    defineMailModels,
} from "@mail/../tests/mail_test_helpers";
import { contains, getService, onRpc } from "@web/../tests/web_test_helpers";
import { DiscussP2PPlugin } from "@mail/discuss/call/common/discuss_p2p_plugin";
import { PeerToPeer, UPDATE_EVENT } from "@mail/discuss/call/common/peer_to_peer";

describe.current.tags("desktop");
defineMailModels();

function connectionReady(p2p) {
    return new Promise((resolve) => {
        p2p.addEventListener("update", ({ detail }) => {
            if (
                detail.name === UPDATE_EVENT.CONNECTION_CHANGE &&
                detail.payload.state === "connected"
            ) {
                resolve();
            }
        });
    });
}

async function mockPeerToPeerCallEnvironment({ channelId, remoteSessionId }) {
    await start();
    const rtc = getService(StorePlugin).store.rtc;
    const localUserP2P = getService(DiscussP2PPlugin).p2p;
    const remoteUserP2P = new PeerToPeer({
        notificationRoute: "/mail/rtc/session/notify_call_members",
    });
    remoteUserP2P.connect(remoteSessionId, channelId);

    onRpc("/mail/rtc/session/notify_call_members", async (req) => {
        const {
            params: { peer_notifications },
        } = await req.json();
        for (const [sender, , message] of peer_notifications) {
            /**
             * This is a simplification, if more than 2 users we should check notification.target to know which user
             * should get the notification.
             */
            if (sender === rtc.selfSession.id) {
                await remoteUserP2P.handleNotification(sender, message);
            } else {
                await localUserP2P.handleNotification(sender, message);
            }
        }
    });
    const localUserConnected = connectionReady(localUserP2P);
    const remoteUserConnected = connectionReady(remoteUserP2P);
    return { localUserConnected, remoteUserConnected };
}

onlineTest("Can join a call in p2p", async (assert) => {
    mockGetMedia();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const remoteSessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: pyEnv["res.partner"].create({ name: "Remote" }),
        }),
        channel_id: channelId,
    });
    const { localUserConnected, remoteUserConnected } = await mockPeerToPeerCallEnvironment({
        channelId,
        remoteSessionId,
    });

    await openDiscuss(channelId);
    await contains("[title='Join Call']:count(1)").click();
    await waitFor(".o-discuss-Call:count(1)");
    await waitFor(".o-discuss-CallParticipantCard[aria-label='Remote']:count(1)");
    await Promise.all([localUserConnected, remoteUserConnected]);
    await waitFor("span[data-connection-state='connected']:count(1)");
});
