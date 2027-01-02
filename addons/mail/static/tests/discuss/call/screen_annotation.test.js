import {
    createVideoStream,
    defineMailModels,
    makeMockRtcNetwork,
    mockGetMedia,
    openDiscuss,
    start,
    startServer,
    triggerEvents,
} from "@mail/../tests/mail_test_helpers";
import {
    ANNOTATION_MESSAGE_TYPE,
    ANNOTATION_PROTOCOL_VERSION,
    INK_LIFETIME_MS,
    MAX_POINTS_PER_MESSAGE,
    SEND_INTERVAL_MS,
    isValidAnnotationMessage,
} from "@mail/discuss/call/common/screen_annotation_plugin";

import { advanceTime, beforeEach, describe, expect, queryAll, test } from "@odoo/hoot";
import { waitFor, waitForNone } from "@odoo/hoot-dom";
import { contains, getService, patchWithCleanup } from "@web/../tests/web_test_helpers";

describe.current.tags("desktop");
defineMailModels();

beforeEach(() => {
    mockGetMedia();
});

function makeMessage(values = {}) {
    return {
        type: ANNOTATION_MESSAGE_TYPE,
        version: ANNOTATION_PROTOCOL_VERSION,
        strokeId: 1,
        seq: 1,
        points: [0.1, 0.2, 0.3, 0.4],
        isEnded: false,
        ...values,
    };
}

/**
 * Starts a call with two other participants: "Streamer", who shares their screen when
 * `isStreamerSharing` is set, and "Viewer", who does not.
 */
async function startCall({ isStreamerSharing = true } = {}) {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const [streamerMemberId, viewerMemberId] = pyEnv["discuss.channel.member"].create([
        { channel_id: channelId, partner_id: pyEnv["res.partner"].create({ name: "Streamer" }) },
        { channel_id: channelId, partner_id: pyEnv["res.partner"].create({ name: "Viewer" }) },
    ]);
    const env = await start();
    const network = await makeMockRtcNetwork({ env, channelId });
    const streamer = network.makeMockRemote(streamerMemberId);
    const viewer = network.makeMockRemote(viewerMemberId);
    await openDiscuss(channelId);
    await contains("[title='Join Call']:count(1)").click();
    await streamer.updateConnectionState("connected");
    await viewer.updateConnectionState("connected");
    if (isStreamerSharing) {
        await streamer.updateUpload("screen", createVideoStream().getVideoTracks()[0]);
        await waitFor(".o-discuss-CallParticipantCard[aria-label='Streamer'] video");
    }
    const rtc = getService("discuss.rtc");
    const receive = (senderId, message) =>
        rtc._handleNetworkUpdates({
            detail: { name: "broadcast", payload: { senderId, message } },
        });
    return { annotation: rtc.screenAnnotation, receive, rtc, streamer, viewer };
}

async function shareOwnScreen() {
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show the call actions
    await contains("[title='Share Screen']:count(1)").click();
}

test("draw button is not shown while someone else shares their screen", async () => {
    const { annotation } = await startCall();
    // it shows their ink, but the user cannot draw on it
    await waitFor(".o-discuss-ScreenAnnotationOverlay:not(.o-isDrawing)");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show the call actions
    await waitFor("[name='share-screen']:count(1)");
    await waitForNone("[name='screen-annotation']");
    expect(annotation.isSharingScreen).toBe(false);
});

test("draw button is shown while sharing, right after the share-screen button", async () => {
    const { annotation, rtc } = await startCall({ isStreamerSharing: false });
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show the call actions
    await waitFor("[name='share-screen']:count(1)");
    await waitForNone("[name='screen-annotation']");
    await shareOwnScreen();
    await waitFor(
        ".o-discuss-CallActionList [name='screen-annotation'] [data-icon='stylus_laser_pointer']:count(1)"
    );
    const actionNames = queryAll(".o-discuss-CallActionList button[name]").map((button) =>
        button.getAttribute("name")
    );
    expect(actionNames.indexOf("screen-annotation")).toBe(actionNames.indexOf("share-screen") + 1);
    await contains("[name='screen-annotation']:count(1)").click();
    expect(annotation.isDrawing).toBe(true);
    await waitFor(
        `.o-discuss-ScreenAnnotationOverlay.o-isDrawing[data-screen-session-id='${rtc.selfSession.id}']`
    );
    annotation.toggle();
    await waitForNone(".o-discuss-ScreenAnnotationOverlay.o-isDrawing");
    // stopping the share leaves the drawing mode, so the next share does not start in it
    annotation.toggle();
    expect(annotation.isDrawing).toBe(true);
    await contains("[title='Stop Sharing Screen']:count(1)").click();
    await waitForNone("[name='screen-annotation']");
    expect(annotation.isActive()).toBe(false);
});

test("participants who do not share their screen cannot draw", async () => {
    const { annotation, streamer } = await startCall();
    const sent = [];
    patchWithCleanup(annotation, {
        send(message) {
            sent.push(message);
        },
    });
    annotation.isActive.set(true);
    expect(annotation.isSharingScreen).toBe(false);
    expect(annotation.isDrawing).toBe(false);
    await waitFor(".o-discuss-ScreenAnnotationOverlay:not(.o-isDrawing)");
    annotation.startLocalStroke(0.5, 0.5);
    annotation.addLocalPoint(0.6, 0.7);
    annotation.endLocalStroke();
    await advanceTime(SEND_INTERVAL_MS);
    expect(sent).toHaveLength(0);
    expect([...annotation.getStrokes(streamer.sessionId)]).toHaveLength(0);
});

test("ink of the participant sharing their screen is shown on it then fades out", async () => {
    const { annotation, receive, streamer } = await startCall();
    const screenId = streamer.sessionId;
    await receive(streamer.sessionId, makeMessage());
    let [stroke] = annotation.getStrokes(screenId);
    expect(stroke.points.map(({ x, y }) => [x, y])).toEqual([
        [0.1, 0.2],
        [0.3, 0.4],
    ]);
    // received twice when both the SFU and peer-to-peer deliver it
    await receive(streamer.sessionId, makeMessage());
    [stroke] = annotation.getStrokes(screenId);
    expect(stroke.points).toHaveLength(2);
    await receive(streamer.sessionId, makeMessage({ seq: 2, points: [], isEnded: true }));
    annotation.prune(performance.now() + INK_LIFETIME_MS + 1);
    expect([...annotation.getStrokes(screenId)]).toHaveLength(0);
});

test("annotation messages that are invalid or not sent by a shared screen are ignored", async () => {
    const { annotation, receive, streamer, viewer } = await startCall();
    expect(isValidAnnotationMessage(makeMessage())).toBe(true);
    expect(isValidAnnotationMessage(makeMessage({ version: 2 }))).toBe(false);
    expect(isValidAnnotationMessage(makeMessage({ strokeId: "1" }))).toBe(false);
    expect(isValidAnnotationMessage(makeMessage({ points: [0.1] }))).toBe(false);
    expect(isValidAnnotationMessage(makeMessage({ points: [0.1, NaN] }))).toBe(false);
    expect(isValidAnnotationMessage(makeMessage({ points: "0.1,0.2" }))).toBe(false);
    expect(
        isValidAnnotationMessage(
            makeMessage({
                points: Array.from({ length: MAX_POINTS_PER_MESSAGE * 2 + 2 }, () => 0.5),
            })
        )
    ).toBe(false);
    // the sender does not share their screen
    await receive(viewer.sessionId, makeMessage());
    expect([...annotation.getStrokes(viewer.sessionId)]).toHaveLength(0);
    expect([...annotation.getStrokes(streamer.sessionId)]).toHaveLength(0);
    // the sender is not a participant of the call
    await receive(streamer.sessionId + viewer.sessionId + 1000, makeMessage());
    expect(annotation.strokesByScreen.size).toBe(0);
    // coordinates out of the frame are kept on its edge
    await receive(streamer.sessionId, makeMessage({ points: [-3, 7] }));
    const [stroke] = annotation.getStrokes(streamer.sessionId);
    expect(stroke.points.map(({ x, y }) => [x, y])).toEqual([[0, 1]]);
});

test("local ink on the own shared screen is batched and sent to the call", async () => {
    const { annotation, rtc } = await startCall({ isStreamerSharing: false });
    await shareOwnScreen();
    await waitFor(
        `.o-discuss-ScreenAnnotationOverlay[data-screen-session-id='${rtc.selfSession.id}']`
    );
    expect(annotation.isSharingScreen).toBe(true);
    const sent = [];
    patchWithCleanup(annotation, {
        send(message) {
            sent.push(message);
        },
    });
    annotation.startLocalStroke(0.5, 0.5);
    annotation.addLocalPoint(0.6, 0.7);
    expect(sent).toHaveLength(0);
    await advanceTime(SEND_INTERVAL_MS);
    expect(sent).toHaveLength(1);
    expect(sent[0]).toEqual(
        makeMessage({ strokeId: sent[0].strokeId, points: [0.5, 0.5, 0.6, 0.7] })
    );
    annotation.endLocalStroke();
    expect(sent).toHaveLength(2);
    expect(sent[1].seq).toBe(2);
    expect(sent[1].isEnded).toBe(true);
    expect(sent.every(isValidAnnotationMessage)).toBe(true);
    // the local ink is shown on the own shared screen too
    const [stroke] = annotation.getStrokes(rtc.selfSession.id);
    expect(stroke.points).toHaveLength(2);
});
