import {
    click,
    contains,
    createVideoStream,
    defineMailModels,
    dragenterFiles,
    dropFiles,
    insertText,
    listenStoreFetch,
    makeMockRtcNetwork,
    mockBrowserFullscreen,
    mockGetMedia,
    mockPermissionsPrompt,
    mockPipWindow,
    onRpcAfter,
    openDiscuss,
    openMessagingMenu,
    patchUiSize,
    setupChatHub,
    SIZES,
    start,
    startServer,
    triggerEvents,
    triggerHotkey,
    waitStoreFetch,
    MENU_ACTIVE_IDS,
} from "@mail/../tests/mail_test_helpers";
import { Store } from "@mail/../tests/mock_server/store";
import { CALL_GRID_LAYOUT } from "@mail/discuss/call/common/call_layout";
import { CallPreview } from "@mail/discuss/call/common/call_preview";
import {
    CROSS_TAB_CLIENT_MESSAGE,
    CROSS_TAB_HOST_MESSAGE,
    CROSS_TAB_INIT_TIMEOUT,
    MIC_MUTED_CHECK_DELAY,
    Rtc,
} from "@mail/discuss/call/common/rtc_service";
import { ChannelMember } from "@mail/discuss/core/common/channel_member_model";
import { Meeting } from "@mail/discuss/call/common/meeting";
import { POLL_CLOSE_WINDOW_TIMEOUT } from "@mail/core/common/mail_popout_service";

import {
    advanceTime,
    after,
    animationFrame,
    beforeEach,
    describe,
    expect,
    freezeTime,
    hover,
    manuallyDispatchProgrammaticEvent,
    mockDate,
    mockSendBeacon,
    mockUserAgent,
    queryFirst,
    test,
} from "@odoo/hoot";
import { press, waitFor, waitForNone, waitUntil } from "@odoo/hoot-dom";
import {
    Command,
    getService,
    mockService,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
    serverState,
} from "@web/../tests/web_test_helpers";

import { waitNotifications } from "@bus/../tests/bus_test_helpers";
import { browser } from "@web/core/browser/browser";
import { isMobileOS } from "@web/core/browser/feature_detection";
import { patch } from "@web/core/utils/patch";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { user } from "@web/core/user";
import { redirect } from "@web/core/utils/urls";

describe.current.tags("desktop");
defineMailModels();

let streams = [];
beforeEach(() => {
    streams = mockGetMedia();
});

test("basic rendering", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    await contains(".o-discuss-CallParticipantCard[aria-label='Mitchell Admin']");
    await contains(".o-discuss-CallActionList");
    await contains(".o-discuss-CallMenu-buttonContent");
    await contains(".o-discuss-CallActionList button", { count: 8 });
    await contains("button[aria-label='Unmute'], button[aria-label='Mute']"); // FIXME depends on current browser permission
    await contains("button[aria-label='Voice Settings']");
    // Self's talking bars stand in for the chevrons of the voice settings and the call menu.
    await contains(
        "button[aria-label='Voice Settings'] .o-discuss-TalkingAudioBars:not(.o-isTalking)"
    );
    await contains(
        ".o-discuss-CallMenu-actionsAudioBars .o-discuss-TalkingAudioBars:not(.o-isTalking)"
    );
    Object.assign(getService("discuss.rtc").selfSession, { is_muted: false, isTalking: true });
    await contains("button[aria-label='Voice Settings'] .o-discuss-TalkingAudioBars.o-isTalking");
    await contains(".o-discuss-CallMenu-actionsAudioBars .o-discuss-TalkingAudioBars.o-isTalking");
    await contains(".o-discuss-CallActionList button[aria-label='Turn camera on']");
    await contains("button[aria-label='Video Settings']");
    await contains(".o-discuss-CallActionList button[aria-label='Share Screen']");
    await contains("button[aria-label='Raise Hand']");
    await contains(".o-discuss-CallActionList button[aria-label='Disconnect']");
    await click(".o-discuss-CallActionList button[title='More']");
    await contains("[name='fullscreen']");
    await contains("[name='change-layout']");
    await contains("[name='picture-in-picture']");
});

test("show the recording indicator to all and the stop control to recorders", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    rtc.recordingState = {
        audio: true,
        transcription: false,
        video: false,
    };
    await contains(".o-discuss-CallRecordingIndicator");
    await hover(".o-discuss-CallRecordingIndicator");
    await contains(".o-discuss-CallRecordingIndicator button:text('Stop recording')", { count: 0 });
    rtc.can_record_audio = true;
    await contains(".o-discuss-CallRecordingIndicator button:text('Stop recording')");
    patchWithCleanup(rtc, {
        setRecording(options) {
            expect(options).toEqual({ audio: false, transcription: false, video: false });
            expect.step("stop recording");
        },
    });
    await click(".o-discuss-CallRecordingIndicator button:text('Stop recording')");
    expect.verifySteps(["stop recording"]);
});

test("recording is in the extended action menu", async () => {
    await startCallWithRecordingPermissions();
    await contains(".o-discuss-CallActionList [name='record-call']", { count: 0 });
    await click(".o-discuss-CallActionList [name='more-action:call-layout']");
    await click(".o-dropdown-item[name='record-call']");
    await contains(".o-discuss-RecordingDialog");
});

test("recording state echoes do not repeat the start notification", async () => {
    const rtc = await startCallWithRecordingPermissions();
    patchWithCleanup(rtc, {
        addCallNotification({ id }) {
            if (id === "recording_started") {
                expect.step("recording started");
            }
        },
    });
    rtc.recordingState = { audio: true, transcription: false, video: true };
    rtc.recordingState = { audio: true, transcription: false, video: true };
    rtc.recordingState = { audio: true, transcription: true, video: true };
    rtc.recordingState = { audio: false, transcription: false, video: false };
    rtc.recordingState = { audio: true, transcription: false, video: true };
    expect.verifySteps(["recording started", "recording started"]);
});

test("a small screen keeps the microphone, the camera and a way out in its bar", async () => {
    await patchUiSize({ size: SIZES.SM });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    // The dropdown registers its click handler in a useEffect, so wait for it before clicking.
    await contains("[title='Open Actions Menu']");
    await click("[title='Open Actions Menu']");
    await click(".o-dropdown-item:text('Start Call')");
    await contains(".o-discuss-Call");
    await contains(".o-discuss-CallActionList button[name='mute']");
    await contains(".o-discuss-CallActionList button[name='quick-voice-settings']");
    await contains(".o-discuss-CallActionList button[name='camera-on']");
    await contains(".o-discuss-CallActionList button[name='quick-video-settings']");
    await contains(".o-discuss-CallActionList button[title='More']");
    await contains(".o-discuss-CallActionList button[name='disconnect']");
    // Everything the wide bar spread across its own row and two separate menus is in this one.
    await click(".o-discuss-CallActionList button[title='More']");
    await contains("[name='share-screen']");
    await contains("[name='raise-hand']");
    await contains("[name='fullscreen']");
    await contains("[name='change-layout']");
    await contains("[name='picture-in-picture']", { count: 0 });
});

test("a small screen meeting has one More menu, not one per cluster", async () => {
    await patchUiSize({ size: SIZES.SM });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await contains("[title='Open Actions Menu']");
    await click("[title='Open Actions Menu']");
    await click(".o-dropdown-item:text('Start Call')");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains(".o-mail-Meeting");
    // No side actions cluster beside the call bar, hence no second "More" next to its own.
    await contains(".o-mail-MeetingSideActions", { count: 0 });
    await contains(".o-mail-Meeting button[title='More']", { count: 1 });
    // One bar that fits leaves nothing to scroll sideways to.
    const bar = queryFirst(".o-mail-Meeting-bar");
    expect(bar.scrollWidth).toBeLessThan(bar.clientWidth + 1);
    expect(getComputedStyle(bar).overflowX).toBe("visible");
    // The call actions and the thread actions are both behind it.
    await click(".o-mail-Meeting button[title='More']");
    await contains("[name='share-screen']");
    await contains("[name='member-list']");
});

test("start a recording alone in a call", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-CallParticipantCard", { count: 1 });
    const rtc = getService("discuss.rtc");
    rtc.can_record_audio = true;
    rtc.can_record_video = true;
    patchWithCleanup(rtc, {
        SFU_CLIENT_STATE: { CONNECTED: "connected" },
        sfuClient: {
            state: "connected",
            setRecording(options) {
                expect(options).toEqual({ audio: true, transcription: false, video: true });
                expect.step("start recording");
                return true;
            },
        },
    });
    await click(".o-discuss-CallActionList [name='more-action:call-layout']");
    await click(".o-dropdown-item[name='record-call']");
    await click(".o-discuss-RecordingDialog button:text('Start recording')");
    expect.verifySteps(["start recording"]);
});

test("keep failed start and stop recording notifications distinct", async () => {
    const rtc = await startCallWithRecordingPermissions();
    patchWithCleanup(rtc, {
        SFU_CLIENT_STATE: { CONNECTED: "connected" },
        sfuClient: {
            state: "connected",
            setRecording: () => false,
        },
    });
    await click(".o-discuss-CallActionList [name='more-action:call-layout']");
    await click(".o-dropdown-item[name='record-call']");
    await click(".o-discuss-RecordingDialog button:text('Start recording')");
    await contains(".o-discuss-Call-notification:text('Recording is not allowed')");
    rtc.recordingState = { audio: true, transcription: false, video: true };
    await contains(".o-discuss-CallRecordingIndicator");
    await hover(".o-discuss-CallRecordingIndicator");
    await click(".o-discuss-CallRecordingIndicator button:text('Stop recording')");
    await contains(".o-discuss-Call-notification:text('Recording is not allowed')");
    await contains(
        ".o-discuss-Call-notification:text('You are not allowed to stop the recording')"
    );
});

test("show a failure notification when stopping a recording request rejects", async () => {
    const rtc = await startCallWithRecordingPermissions();
    rtc.recordingState = { audio: true, transcription: false, video: true };
    patchWithCleanup(rtc, {
        SFU_CLIENT_STATE: { CONNECTED: "connected" },
        sfuClient: {
            state: "connected",
            setRecording: () => Promise.reject(new Error("transport failure")),
        },
    });
    await contains(".o-discuss-CallRecordingIndicator");
    await hover(".o-discuss-CallRecordingIndicator");
    await click(".o-discuss-CallRecordingIndicator button:text('Stop recording')");
    await contains(".o-discuss-Call-notification:text('Could not stop the recording')");
});

test("show a failure notification when starting a recording request rejects", async () => {
    const rtc = await startCallWithRecordingPermissions();
    patchWithCleanup(rtc, {
        SFU_CLIENT_STATE: { CONNECTED: "connected" },
        sfuClient: {
            state: "connected",
            setRecording: () => Promise.reject(new Error("transport failure")),
        },
    });
    await click(".o-discuss-CallActionList [name='more-action:call-layout']");
    await click(".o-dropdown-item[name='record-call']");
    await click(".o-discuss-RecordingDialog button:text('Start recording')");
    await contains(".o-discuss-Call-notification:text('Could not start the recording')");
});

test("recording stop notification persists until dismissed", async () => {
    const rtc = await startCallWithRecordingPermissions();
    await rtc._handleNetworkUpdates({
        detail: {
            name: "channel_info_change",
            payload: {
                state: { audio: false, transcription: false, video: false },
                stopCode: "recording_timeout",
            },
        },
    });
    const notification = ".o_notification:text('Recording stopped due to timeout')";
    await contains(`${notification} .o_notification_bar.bg-warning`);
    await advanceTime(10_000);
    await contains(notification);
    await click(`${notification} .o_notification_close`);
    await contains(notification, { count: 0 });
});

test("partial recording requests stop only when no output remains", async () => {
    const rtc = await startCallWithRecordingPermissions();
    rtc.recordingState = { audio: true, transcription: true, video: false };
    patchWithCleanup(rtc, {
        SFU_CLIENT_STATE: { CONNECTED: "connected" },
        sfuClient: {
            state: "connected",
            setRecording(options) {
                expect(options).toEqual({ transcription: false });
                expect.step("set recording");
                return false;
            },
        },
    });
    await rtc.setRecording({ transcription: false });
    await contains(".o-discuss-Call-notification:text('Recording is not allowed')");
    await contains(
        ".o-discuss-Call-notification:text('You are not allowed to stop the recording')",
        { count: 0 }
    );
    rtc.recordingState = { audio: false, transcription: true, video: false };
    await rtc.setRecording({ transcription: false });
    await contains(
        ".o-discuss-Call-notification:text('You are not allowed to stop the recording')"
    );
    expect.verifySteps(["set recording", "set recording"]);
});

test("stopping cancels a recording request waiting for an SFU connection", async () => {
    const rtc = await startCallWithRecordingPermissions();
    rtc.p2pService.disconnect();
    patchWithCleanup(rtc, {
        serverInfo: undefined,
        sfuClient: undefined,
        upgradeConnectionDebounce() {
            expect.step("upgrade connection");
        },
    });
    await rtc.setRecording({ audio: true });
    expect(rtc.recordingRequest).toEqual({ audio: true });
    await rtc.setRecording({ video: true });
    expect(rtc.recordingRequest).toEqual({ audio: true });
    await rtc.setRecording({ audio: false, transcription: false, video: false });
    expect(rtc.recordingRequest).toBe(null);
    await contains(".o-discuss-Call-notification:text('Could not stop the recording')");
    await advanceTime(15_000);
    await contains(".o-discuss-Call-notification:text('Could not start the recording')", {
        count: 0,
    });
    expect.verifySteps(["upgrade connection"]);
});

test("a recording request expires when the SFU upgrade does not connect", async () => {
    const rtc = await startCallWithRecordingPermissions();
    patchWithCleanup(rtc, {
        serverInfo: undefined,
        sfuClient: undefined,
    });
    await rtc.setRecording({ audio: true, video: true });
    expect(rtc.recordingRequest).toEqual({ audio: true, video: true });
    await advanceTime(15_000);
    expect(rtc.recordingRequest).toBe(null);
    await contains(".o-discuss-Call-notification:text('Could not start the recording')");
    await rtc.setRecording({ audio: true, video: true });
    expect(rtc.recordingRequest).toEqual({ audio: true, video: true });
});

test("a cancelled recording request does not expire its replacement", async () => {
    const rtc = await startCallWithRecordingPermissions();
    patchWithCleanup(rtc, {
        serverInfo: undefined,
        sfuClient: undefined,
        upgradeConnectionDebounce() {},
    });
    await rtc.setRecording({ audio: true, video: true });
    await advanceTime(10_000);
    await rtc.stopRecording();
    await rtc.setRecording({ transcription: true });
    await advanceTime(5_000);
    expect(rtc.recordingRequest).toEqual({ transcription: true });
    await contains(".o-discuss-Call-notification:text('Could not start the recording')", {
        count: 0,
    });
    await advanceTime(10_000);
    expect(rtc.recordingRequest).toBe(null);
    await contains(".o-discuss-Call-notification:text('Could not start the recording')");
});

test("a recording request consumed by the SFU does not expire", async () => {
    const rtc = await startCallWithRecordingPermissions();
    patchWithCleanup(rtc, {
        serverInfo: undefined,
        sfuClient: undefined,
        upgradeConnectionDebounce() {},
    });
    await rtc.setRecording({ audio: true, video: true });
    patchWithCleanup(rtc, {
        SFU_CLIENT_STATE: { CONNECTED: "connected" },
        sfuClient: {
            state: "connected",
            setRecording(options) {
                expect(options).toEqual({ audio: true, video: true });
                expect.step("set recording");
                return true;
            },
        },
    });
    await rtc.setRecording(rtc.recordingRequest);
    expect(rtc.recordingRequest).toBe(null);
    await advanceTime(15_000);
    await contains(".o-discuss-Call-notification:text('Could not start the recording')", {
        count: 0,
    });
    expect.verifySteps(["set recording"]);
});

async function startCallWithRecordingPermissions() {
    const pyEnv = await startServer();
    onRpc("/mail/rtc/channel/upgrade_connection", () => {});
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: pyEnv["res.partner"].create({ name: "Alice" }),
        }),
        channel_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await contains(".o-discuss-CallParticipantCard[aria-label='Mitchell Admin']");
    const rtc = getService("discuss.rtc");
    rtc.can_record_audio = true;
    rtc.can_record_video = true;
    return rtc;
}

test("mobile UI", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    mockUserAgent("android");
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    expect(isMobileOS()).toBe(true);
    await contains("[title='Share Screen']", { count: 0 });
});

test("keep the `more` popover active when hovering it", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    await contains(".o-discuss-CallActionList");
    await click(".o-discuss-CallActionList button[title='More']");
    const enterFullScreenSelector = "[name='fullscreen']";
    await contains(enterFullScreenSelector);
    await hover(queryFirst(enterFullScreenSelector));
    await contains(enterFullScreenSelector);
});

test("no call with odoobot", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: serverState.odoobotId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-DiscussContent-header");
    await contains("[title='Start Call']", { count: 0 });
});

test("should not display call UI when no more members (self disconnect)", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    await click(".o-discuss-CallActionList button[aria-label='Disconnect']");
    await contains(".o-discuss-Call", { count: 0 });
});

test("show call UI in chat window when in call", async () => {
    const pyEnv = await startServer();
    pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openMessagingMenu(MENU_ACTIVE_IDS.CHANNEL);
    await click(".o-mail-NotificationItem-name:text('General')");
    await contains(".o-mail-ChatWindow");
    await contains(".o-discuss-Call", { count: 0 });
    await click(".o-mail-ChatWindow-header [title='Start Call']");
    await contains(".o-discuss-Call");
    await contains(".o-mail-ChatWindow-header [title='Start Call']", { count: 0 });
});

test("joining a video call from a chat window opens the wide meeting view", async () => {
    const { isBrowserFullscreen } = mockBrowserFullscreen();
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Partner 2" });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    const [memberId] = pyEnv["discuss.channel.member"].search([
        ["partner_id", "=", partnerId],
        ["channel_id", "=", channelId],
    ]);
    pyEnv["discuss.channel.rtc.session"].create({
        channel_id: channelId,
        channel_member_id: memberId,
    });
    await start();
    await click(".o_menu_systray i[aria-label='Messages']");
    await click(".o-mail-NotificationItem-name:text('Partner 2')");
    await contains(".o-mail-ChatWindow");
    await click(".o-mail-ChatWindow button[title='Join Video Call']");
    await contains(".o-mail-Meeting");
    await contains(".o-discuss-Call", { count: 1 });
    await contains(".o-mail-Meeting:has(.o-discuss-Call)");
    await contains(
        ".o-discuss-Call-topNotifications .o-discuss-Call-notification:text('To minimize, press ESC')"
    );
    expect(isBrowserFullscreen()).toBe(false);
});

test("starting a video call from a chat window opens the wide meeting view", async () => {
    const { isBrowserFullscreen } = mockBrowserFullscreen();
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Partner 2" });
    pyEnv["res.users"].create({ partner_id: partnerId });
    pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
    });
    await start();
    await click(".o_menu_systray i[aria-label='Messages']");
    await click(".o-mail-NotificationItem-name:text('Partner 2')");
    await contains(".o-mail-ChatWindow");
    await click(".o-mail-ChatWindow button[title='Start Video Call']");
    await contains(".o-mail-Meeting");
    await contains(".o-discuss-Call", { count: 1 });
    await contains(".o-mail-Meeting:has(.o-discuss-Call)");
    await contains(
        ".o-discuss-Call-topNotifications .o-discuss-Call-notification:text('To minimize, press ESC')"
    );
    expect(isBrowserFullscreen()).toBe(false);
});

test("starting a video call from the Discuss app opens the wide meeting view", async () => {
    const { isBrowserFullscreen } = mockBrowserFullscreen();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Video Call']");
    await contains(".o-mail-Meeting"); // opens wide, like in a chat window
    // "To minimize, press ESC" hint shown at the top of the call view
    await contains(
        ".o-discuss-Call-topNotifications .o-discuss-Call-notification:text('To minimize, press ESC')"
    );
    expect(isBrowserFullscreen()).toBe(false); // not in fullscreen
});

test("starting a plain call from the Discuss app stays inline (no meeting view)", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    mockService("mail.sound_effects", {
        play(name) {
            expect.step(`play - ${name}`);
        },
    });
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    await expect.waitForSteps(["play - call-join"]); // call is fully joined, meeting-view decision is settled
    expect(rtc.isFullscreen).toBe(false); // stayed inline: no wide meeting view for a camera-less call
});

test("should disconnect when closing page while in call", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    mockSendBeacon(async (route, data) => {
        if (data instanceof Blob && route === "/mail/rtc/channel/leave_call") {
            const blobText = await data.text();
            const blobData = JSON.parse(blobText);
            expect.step(`sendBeacon_leave_call:${blobData.params.channel_id}`);
        }
    });

    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    // simulate page close
    await manuallyDispatchProgrammaticEvent(window, "pagehide");
    await expect.waitForSteps([`sendBeacon_leave_call:${channelId}`]);
});

test("should display invitations", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const partnerId = pyEnv["res.partner"].create({ name: "InvitationSender" });
    const memberId = pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: partnerId,
    });
    const sessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: memberId,
        channel_id: channelId,
    });
    mockService("mail.sound_effects", {
        play(name) {
            expect.step(`play - ${name}`);
        },
        stop(name) {
            expect.step(`stop - ${name}`);
        },
    });
    listenStoreFetch("init_messaging");
    await start();
    await waitStoreFetch("init_messaging");
    const [partner] = pyEnv["res.partner"].read(serverState.partnerId);
    // send after init_messaging because bus subscription is done after init_messaging
    pyEnv["bus.bus"]._sendone(
        partner,
        "mail.record/insert",
        new Store()
            .add(pyEnv["discuss.channel.rtc.session"].browse(sessionId), {
                channel_member_id: { id: memberId },
            })
            .add(pyEnv["discuss.channel.member"].browse(memberId), {
                partner_id: { id: partnerId },
                channel_id: { id: channelId, model: "discuss.channel" },
                rtc_inviting_session_id: { id: sessionId },
            })
            .as_dict()
    );
    await contains(".o-discuss-CallInvitation");
    await contains(".o-discuss-CallInvitation button[title='Join Call']");
    await expect.waitForSteps(["play - call-invitation"]);
    // Simulate stop receiving call invitation

    pyEnv["bus.bus"]._sendone(
        partner,
        "mail.record/insert",
        new Store()
            .add(pyEnv["discuss.channel.member"].browse(memberId), {
                rtc_inviting_session_id: false,
            })
            .as_dict()
    );
    await contains(".o-discuss-CallInvitation", { count: 0 });
    await expect.waitForSteps(["stop - call-invitation"]);
});

test("can share screen", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Share Screen']");
    await contains("video");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("[title='Stop Sharing Screen']");
    await contains("video", { count: 0 });
});

test("can share user camera", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Turn camera on']");
    await contains("video");
    await click("[title='Turn camera off']");
    await contains("video", { count: 0 });
});

test("switching camera device updates the video element stream", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const env = await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Turn camera on']");
    await contains("video[type='camera']");
    const videoEl = queryFirst("video[type='camera']");
    const initialStream = videoEl.srcObject;
    expect(initialStream).toBeInstanceOf(MediaStream);
    env.services["mail.store"].settings.cameraInputDeviceId = "mockVideoDeviceId";
    await waitUntil(() => videoEl.srcObject !== initialStream, {
        message: "the video element should be given the stream of the new camera device",
        timeout: 5000,
    });
    // same element, new stream: the camera never went off, only the stream was replaced
    expect(queryFirst("video[type='camera']")).toBe(videoEl);
    expect(videoEl.srcObject).toBeInstanceOf(MediaStream);
});

test("switch front/back camera in mobile", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    // Switch camera action is only available for mobiles
    mockUserAgent("android");
    expect(isMobileOS()).toBe(true);
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Turn camera on']");
    await contains("video[data-facing-mode='user']");
    // A camera setting, so it lives with the camera settings rather than in the bar.
    await contains(".o-discuss-CallActionList button[name='switch-camera']", { count: 0 });
    await click("button[aria-label='Video Settings']");
    await click(".o-discuss-QuickVideoSettings button[aria-label='Switch Camera']");
    await contains("video[data-facing-mode='environment']");
});

test("Camera video stream stays in focus when on/off", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Turn camera on']");
    await click("[title='Turn camera off']");
    await click("[title='Turn camera on']");
    await contains("video[type='camera']:not(.o-inset)");
    // test screen sharing then camera on to check camera aside
    await click("[title='Turn camera off']");
    await click("[title='Share Screen']");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]);
    await click("[title='Turn camera on']");
    await contains("video[type='screen']:not(.o-inset)");
    await contains("video[type='camera'].o-inset");
});

test("Create a direct message channel when clicking on start a meeting", async () => {
    mockDate("2026-01-01 10:00:00", "Asia/Kolkata");
    const pyEnv = await startServer();
    pyEnv["res.partner"].write([serverState.partnerId], { tz: "Europe/Brussels" });
    const channelId = pyEnv["discuss.channel"].create({ name: "Slytherin" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "some message",
        date: "2019-04-20 10:00:00",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Thread:contains('Welcome to #Slytherin!')");
    await contains(".o-mail-Message");
    await click(".o-mail-MessagingMenu-tab[data-id='meeting']");
    await click("button:text('Meeting')");
    await click(".o-dropdown-item:text('Start Now')");
    await contains(".o-mail-MessagingMenuItem:has(:text('Meeting, Jan 1'))");
    await contains(".o-discuss-Call");
    await contains(".o-mail-MeetingReadyBanner");
    await contains(".o-mail-Meeting-clock:text('3:30 PM')[title='Jan 1, 2026, 3:30 PM']");
    await contains(".o-mail-MeetingSideActions button", { count: 2 });
    await contains(".o-mail-MeetingSideActions button[title='Members']");
    await contains(".o-mail-MeetingSideActions button[title='Chat']");
    await contains(".o-discuss-CallActionList button[title='More']");
    await click(".o-discuss-CallActionList button[title='More']");
    await contains("[name='fullscreen']");
    await contains("[name='change-layout']");
    await contains("[name='picture-in-picture']");
});

test("Can share user camera and screen together", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Share Screen']");
    await click("[title='Turn camera on']");
    await contains("video", { count: 2 });
});

test("Click on inset card should replace the inset and active stream together", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Share Screen']");
    await click("[title='Turn camera on']");
    await contains("video[type='screen']:not(.o-inset)");
    await click("video[type='camera'].o-inset");
    await contains("video[type='screen'].o-inset");
    await contains("video[type='camera']:not(.o-inset)");
});

test("Inset card is hidden when sidebar is open", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: pyEnv["res.partner"].create({ name: "Alice" }),
        }),
        channel_id: channelId,
    });
    await start();
    const store = getService("mail.store");
    store.settings.callLayout = CALL_GRID_LAYOUT.SPOTLIGHT;
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await click("[title='Turn camera on']");
    await click("[title='Share Screen']");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains(".o-mail-Meeting");
    await contains(".o-discuss-CallParticipantCard.o-inset");
    // Sidebar visibility is driven solely by the layout: switching to it hides the inset.
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // reveal the floating overlay
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='change-layout']");
    await click(".o-discuss-ChangeLayoutDialog-option:contains('Sidebar')");
    expect(store.settings.callLayout).toBe(CALL_GRID_LAYOUT.SIDEBAR);
    await contains(".o-discuss-Call-sidebar");
    await contains(".o-discuss-CallParticipantCard.o-inset", { count: 0 });
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // reveal the floating overlay
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='change-layout']");
    await click(".o-discuss-ChangeLayoutDialog-option:contains('Spotlight')");
    expect(store.settings.callLayout).toBe(CALL_GRID_LAYOUT.SPOTLIGHT);
    await contains(".o-discuss-CallParticipantCard.o-inset");
});

test("Inset card removed while being dragged", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const env = await start();
    const rtc = env.services["discuss.rtc"];
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Share Screen']");
    await click("[title='Turn camera on']");
    await contains("video[type='camera'].o-inset");
    await manuallyDispatchProgrammaticEvent(
        queryFirst(".o-discuss-CallParticipantCard.o-inset"),
        "mousedown"
    );
    await rtc.toggleVideo("screen", false);
    await contains("video[type='camera']:not(.o-inset)");
    await contains(".o-discuss-CallParticipantCard.o-inset", { count: 0 });
    const cameraCardEl = queryFirst(".o-discuss-CallParticipantCard:has(video[type='camera'])");
    const cameraCardTransform = cameraCardEl.style.transform;
    await manuallyDispatchProgrammaticEvent(document, "mousemove", { clientX: 10, clientY: 10 });
    await manuallyDispatchProgrammaticEvent(document, "mousemove", { clientX: 200, clientY: 150 });
    expect(cameraCardEl.style.transform).toBe(cameraCardTransform);
    await manuallyDispatchProgrammaticEvent(document, "mouseup");
});

test("join/leave sounds are only played on main tab", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    listenStoreFetch("/mail/messaging_menu/discuss.channel/load_more");
    const env1 = await start({ asTab: true });
    const env2 = await start({ asTab: true, waitUntilSubscribe: false });
    patchWithCleanup(env1.services["mail.sound_effects"], {
        play(name) {
            expect.step(`tab1 - play - ${name}`);
        },
    });
    patchWithCleanup(env2.services["mail.sound_effects"], {
        play(name) {
            expect.step(`tab2 - play - ${name}`);
        },
    });
    await openDiscuss(channelId, { target: env1 });
    await waitStoreFetch("/mail/messaging_menu/discuss.channel/load_more");
    await openDiscuss(channelId, { target: env2 });
    await waitStoreFetch("/mail/messaging_menu/discuss.channel/load_more");
    await click(`${env1.selector} [title='Start Call']`);
    await contains(`${env1.selector} .o-discuss-Call`);
    await contains(`${env2.selector} .o-discuss-Call`);
    await expect.waitForSteps(["tab1 - play - call-join"]);
    await click(`${env1.selector} [title='Disconnect']:not([disabled])`);
    await contains(`${env1.selector} .o-discuss-Call`, { count: 0 });
    await contains(`${env2.selector} .o-discuss-Call`, { count: 0 });
    await expect.waitForSteps(["tab1 - play - call-leave"]);
});

test("'New Meeting' in mobile", async () => {
    patchUiSize({ size: SIZES.SM });
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Partner 2" });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({ name: "Slytherin" });
    pyEnv["mail.message"].create({
        author_id: partnerId,
        body: "some message",
        date: "2019-04-20 10:00:00",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Thread:contains('Welcome to #Slytherin!')");
    await contains(".o-mail-Message");
    await contains("button[title*='Close Chat Window']");
    await click(".o-mail-MessagingMenu-tab[data-id='meeting']");
    await click("button:text('Meeting')");
    await click(".o-dropdown-item:text('Start Now')");
    await click(".o-mail-MeetingReadyBanner button:text('Add Others')");
    await click(".o-discuss-ChannelInvitation-selectable:has(:text('Partner 2'))");
    await click("button:not([disabled]):text('Invite to Meeting')");
    await contains(".o-discuss-Call");
    // A small screen has no side actions cluster: they live in the call bar's "More".
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='member-list']");
    await contains(".o-discuss-ChannelMember:text('Partner 2')");
});

test("Dropzones below fullscreen meeting view are disabled", async () => {
    const { popoutIframe } = mockPipWindow();
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Partner 2" });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({ name: "Slytherin" });
    pyEnv["mail.message"].create([
        {
            author_id: partnerId,
            body: "msg-1",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            author_id: partnerId,
            body: "msg-2",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message", { count: 2 });
    await click(".o-mail-MessagingMenu-tab[data-id='meeting']");
    await click("button:text('Meeting')");
    await click(".o-dropdown-item:text('Start Now')");
    await contains(".o-mail-Meeting.o-fullscreen");
    await click(".o-mail-Meeting button[title='Chat']");
    await contains(".o-mail-Meeting.o-fullscreen .o-mail-ActionPanel .o-mail-Thread");
    const textFile_1 = new File(["hello, world"], "text-1.txt", { type: "text/plain" });
    await dragenterFiles(".o-mail-Meeting.o-fullscreen .o-mail-Thread", [textFile_1]);
    await contains(".o-Dropzone"); // only dropzone in meeting view
    await dropFiles(".o-Dropzone", [textFile_1]);
    await contains(".o-mail-Meeting .o-mail-AttachmentContainer:not(.o-isUploading)");
    // check picture-in-picture still enables dropzone
    await click(".o-mail-Meeting [title='More']");
    await click("[name='picture-in-picture']");
    await contains(".o-mail-Meeting:not(.o-fullscreen)", { target: popoutIframe.contentDocument });
    const textFile_2 = new File(["hello, world"], "text-2.txt", { type: "text/plain" });
    await dragenterFiles(".o-mail-Discuss .o-mail-Thread", [textFile_1]);
    await contains(".o-Dropzone"); // only dropzone in discuss app
    await dropFiles(".o-Dropzone", [textFile_2]);
    await contains(".o-mail-Discuss .o-mail-AttachmentContainer:not(.o-isUploading)", { count: 2 });
});

test("Fullscreen button enters browser fullscreen; the menu then offers Wide View", async () => {
    const fullscreen = mockBrowserFullscreen();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-discuss-CallActionList button[title='More']");
    await contains("[name='fullscreen'][aria-label='Fullscreen']");
    await contains("[name='wide-view'][aria-label='Wide View']");
    await contains("[name='minimize']", { count: 0 });
    await click("[name='fullscreen']");
    await contains(".o-mail-Meeting.o-fullscreen");
    expect(fullscreen.isBrowserFullscreen()).toBe(true);
    expect(rtc.isBrowserFullscreen).toBe(true);
    await click(".o-mail-Meeting [title='More']");
    await contains("[name='fullscreen']", { count: 0 });
    await contains("[name='wide-view'][aria-label='Wide View']");
    await contains("[name='minimize'][aria-label='Minimize']");
    await click("[name='wide-view']");
    await contains(".o-mail-Meeting.o-fullscreen");
    expect(fullscreen.isBrowserFullscreen()).toBe(false);
    expect(rtc.isBrowserFullscreen).toBe(false);
    await contains(
        ".o-discuss-Call-topNotifications .o-discuss-Call-notification:text('To minimize, press ESC')"
    );
    await click(".o-mail-Meeting [title='More']");
    await contains("[name='fullscreen'][aria-label='Fullscreen']");
    await contains("[name='wide-view']", { count: 0 });
    await contains("[name='minimize'][aria-label='Minimize']");
});

test("Fullscreen button label reflects a denied browser fullscreen request", async () => {
    const fullscreen = mockBrowserFullscreen({ grant: false });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    // The meeting still opens as the windowed overlay, but browser fullscreen was denied.
    await contains(".o-mail-Meeting.o-fullscreen");
    expect(fullscreen.isBrowserFullscreen()).toBe(false);
    expect(rtc.isBrowserFullscreen).toBe(false);
    // The action keeps offering "Fullscreen" instead of wrongly showing "Exit Fullscreen".
    await click(".o-mail-Meeting [title='More']");
    await contains("[name='fullscreen'][aria-label='Fullscreen']");
});

test("Leaving browser fullscreen externally (e.g. Escape) closes the meeting view", async () => {
    const fullscreen = mockBrowserFullscreen();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains(".o-mail-Meeting.o-fullscreen");
    expect(rtc.isBrowserFullscreen).toBe(true);
    // The browser leaving fullscreen on its own is reflected declaratively and tears down the view.
    fullscreen.leaveBrowserFullscreen();
    await contains(".o-mail-Meeting", { count: 0 });
    expect(rtc.isBrowserFullscreen).toBe(false);
});

test("Closing picture-in-picture from browser fullscreen restores the windowed meeting view", async () => {
    const fullscreen = mockBrowserFullscreen();
    mockPipWindow();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains(".o-mail-Meeting.o-fullscreen");
    expect(fullscreen.isBrowserFullscreen()).toBe(true);
    expect(rtc.isBrowserFullscreen).toBe(true);
    // Opening PiP leaves browser fullscreen and closes the meeting view in the main window.
    await click(".o-mail-Meeting [title='More']");
    await click("[name='picture-in-picture']");
    await contains(".o-mail-Meeting", { count: 0 });
    expect(fullscreen.isBrowserFullscreen()).toBe(false);
    // Closing PiP restores the meeting as the windowed overlay rather than re-entering browser
    // fullscreen, which would require a user gesture we cannot trigger programmatically.
    await rtc.closePip();
    await contains(".o-mail-Meeting.o-fullscreen");
    expect(fullscreen.isBrowserFullscreen()).toBe(false);
    expect(rtc.isBrowserFullscreen).toBe(false);
});

test("Call tiles follow a picture-in-picture resize while the main tab is hidden", async () => {
    const { popoutIframe } = mockPipWindow();
    // Simulate a hidden main tab, where the browser pauses ResizeObserver.
    patchWithCleanup(window, {
        ResizeObserver: class {
            observe() {}
            unobserve() {}
            disconnect() {}
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='picture-in-picture']");
    const surface = await waitFor("[data-surface]", { root: popoutIframe.contentDocument });
    const width = await waitUntil(() => surface.style.width);
    popoutIframe.style.width = `${popoutIframe.clientWidth * 2}px`;
    popoutIframe.style.height = `${popoutIframe.clientHeight * 2}px`;
    await waitUntil(() => surface.style.width !== width);
});

test("Minimize button leaves the meeting view like pressing Escape", async () => {
    const fullscreen = mockBrowserFullscreen();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains(".o-mail-Meeting.o-fullscreen");
    expect(rtc.isBrowserFullscreen).toBe(true);
    await click(".o-mail-Meeting [title='More']");
    await click("[name='minimize'][aria-label='Minimize']");
    await contains(".o-mail-Discuss .o-discuss-Call");
    await contains(".o-mail-Meeting", { count: 0 });
    expect(fullscreen.isBrowserFullscreen()).toBe(false);
    expect(rtc.isBrowserFullscreen).toBe(false);
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]);
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='wide-view']");
    await contains(".o-mail-Meeting.o-fullscreen");
    expect(rtc.isFullscreen).toBe(true);
    expect(rtc.isBrowserFullscreen).toBe(false);
    await press("escape");
    await contains(".o-mail-Discuss .o-discuss-Call");
    await contains(".o-mail-Meeting", { count: 0 });
    expect(rtc.isFullscreen).toBe(false);
});

/**
 * @param {Object} pyEnv
 * @param {number} channelId
 * @param {string} name
 */
function createCallParticipant(pyEnv, channelId, name) {
    const channelMemberId = pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: pyEnv["res.partner"].create({ name }),
    });
    const sessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: channelMemberId,
        channel_id: channelId,
    });
    return { channelMemberId, sessionId };
}

async function openMeetingView() {
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='wide-view']");
    await contains(".o-mail-Meeting.o-fullscreen");
}

test("Leaving the meeting view brings the Discuss call back to its tiles", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    createCallParticipant(pyEnv, channelId, "Alice");
    createCallParticipant(pyEnv, channelId, "Bob");
    await start();
    const store = getService("mail.store");
    store.settings.callLayout = CALL_GRID_LAYOUT.SPOTLIGHT;
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await contains(".o-discuss-CallParticipantCard", { count: 3 });
    await openMeetingView();
    await contains(".o-mail-Meeting .o-discuss-CallParticipantCard", { count: 1 });
    await press("escape"); // leave meeting view
    await contains(".o-mail-Meeting", { count: 0 });
    await contains(".o-mail-Discuss .o-discuss-CallParticipantCard", { count: 3 });
    expect(store.rtc.channel.activeRtcSession).toBe(undefined);
});

test("Leaving the meeting view keeps the pinned participant focused", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const { sessionId: aliceSessionId } = createCallParticipant(pyEnv, channelId, "Alice");
    createCallParticipant(pyEnv, channelId, "Bob");
    await start();
    const store = getService("mail.store");
    store.settings.callLayout = CALL_GRID_LAYOUT.SPOTLIGHT;
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await contains(".o-discuss-CallParticipantCard", { count: 3 });
    await openMeetingView();
    const channel = store.rtc.channel;
    channel.pin(channel.rtc_session_ids.find((session) => session.id === aliceSessionId));
    await press("escape"); // leave meeting view
    await contains(".o-mail-Meeting", { count: 0 });
    await contains(".o-mail-Discuss .o-discuss-CallParticipantCard[aria-label='Alice']");
    await contains(".o-mail-Discuss .o-discuss-CallParticipantCard[aria-label='Bob']", {
        count: 0,
    });
    expect(channel.activeRtcSession.id).toBe(aliceSessionId);
});

test("Leaving the meeting view keeps a shared screen focused", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const channelMemberId = pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: pyEnv["res.partner"].create({ name: "Streamer" }),
    });
    createCallParticipant(pyEnv, channelId, "Bob");
    const env = await start();
    const store = getService("mail.store");
    const network = await makeMockRtcNetwork({ env, channelId });
    const streamerRemote = network.makeMockRemote(channelMemberId);
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await streamerRemote.updateConnectionState("connected");
    await contains(".o-discuss-CallParticipantCard", { count: 3 });
    await openMeetingView();
    await streamerRemote.updateUpload("screen", createVideoStream().getVideoTracks()[0]);
    await contains(".o-mail-Meeting .o-discuss-CallParticipantCard[aria-label='Streamer'] video");
    await press("escape"); // leave meeting view
    await contains(".o-mail-Meeting", { count: 0 });
    await contains(".o-mail-Discuss .o-discuss-CallParticipantCard[aria-label='Streamer'] video");
    await contains(".o-mail-Discuss .o-discuss-CallParticipantCard[aria-label='Bob']", {
        count: 0,
    });
    expect(store.rtc.channel.activeRtcSession.mainVideoStreamType).toBe("screen");
});

test("Leaving the meeting view auto-focuses the participant video in a chat window", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ channel_type: "chat" });
    pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: serverState.partnerId,
    });
    const channelMemberId = pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: pyEnv["res.partner"].create({ name: "Batman" }),
    });
    setupChatHub({ opened: [channelId] });
    const env = await start();
    const network = await makeMockRtcNetwork({ env, channelId });
    const mockedRemote = network.makeMockRemote(channelMemberId);
    await click("[title='Join Call']");
    await contains(".o-discuss-CallParticipantCard", { count: 2 });
    await mockedRemote.updateConnectionState("connected");
    await openMeetingView();
    await mockedRemote.updateUpload("camera", createVideoStream().getVideoTracks()[0]);
    await contains(".o-mail-Meeting .o-discuss-CallParticipantCard[aria-label='Batman'] video");
    await press("escape"); // leave meeting view
    await contains(".o-mail-Meeting", { count: 0 });
    await contains(".o-mail-ChatWindow .o-discuss-CallParticipantCard[aria-label='Batman'] video");
    await contains(".o-mail-ChatWindow .o-discuss-CallParticipantCard", { count: 1 });
});

async function startCallWithMicWarningInPip() {
    mockPermissionsPrompt(); // overrides the "granted" mock from beforeEach
    const mocks = mockPipWindow();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Start Call')");
    await contains(".o-discuss-Call");
    await click(".o-mail-ActionList-button[name='more-action:call-layout']");
    await click(".o-dropdown-item[name='picture-in-picture']");
    await contains(".o-mail-Meeting", { target: mocks.popoutIframe.contentDocument });
    await contains(".o_popover:contains('No microphone permissions')", {
        target: mocks.popoutIframe.contentDocument,
    });
    return mocks;
}

test("Leaving the call with mic warning in PiP, then rejoining, generates no error", async () => {
    await startCallWithMicWarningInPip();
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Disconnect')");
    await contains(".o-discuss-Call", { count: 0 });
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Start Call')");
    await contains(".o-discuss-Call");
});

test("Closing PiP natively with mic warning, leaving, then rejoining, generates no error", async () => {
    const { popoutWindow } = await startCallWithMicWarningInPip();
    popoutWindow.close(); // the browser's close button: skips closePip()
    await advanceTime(POLL_CLOSE_WINDOW_TIMEOUT);
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Disconnect')");
    await contains(".o-discuss-Call", { count: 0 });
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Start Call')");
    await contains(".o-discuss-Call");
});

test("Picture in Picture fits its call bar to the window with a single More", async () => {
    const { popoutIframe } = mockPipWindow();
    await startCallWithRecordingPermissions();
    await click(".o-mail-ActionList-button[name='more-action:call-layout']");
    await click(".o-dropdown-item[name='picture-in-picture']");
    const target = popoutIframe.contentDocument;
    const root = target.body;
    const bar = ".o-mail-Meeting .o-discuss-CallActionList-bar";
    const more = `${bar} [name='more-action:small-screen-more']`;
    popoutIframe.style.width = "1200px";
    await waitFor(`${bar} [name='camera-on']`, { root });
    await waitFor(`${bar} [name='share-screen']`, { root });
    await waitFor(`${bar} [name='raise-hand']`, { root });
    await waitFor(more, { root });
    await waitForNone(`${bar} [name='more-action:call-layout']`, { root });
    await click(more, { target });
    await waitFor(".o-dropdown--menu [name='meeting-chat']", { root });
    await waitFor(".o-dropdown--menu [name='record-call']", { root });
    await click(more, { target });
    popoutIframe.style.width = `${queryFirst(bar, { root }).offsetWidth}px`;
    await waitFor(`${bar} [name='share-screen']`, { root });
    await waitForNone(`${bar} [name='raise-hand']`, { root });
    popoutIframe.style.width = "200px";
    await waitFor(`${bar} [name='mute']`, { root });
    await waitFor(`${bar} [name='camera-on']`, { root });
    await waitForNone(`${bar} [name='quick-voice-settings']`, { root });
    await waitForNone(`${bar} [name='quick-video-settings']`, { root });
    await waitForNone(`${bar} [name='share-screen']`, { root });
    await click(more, { target });
    await waitFor(".o-dropdown--menu [name='share-screen']", { root });
    await waitFor(".o-dropdown--menu [name='raise-hand']", { root });
    await waitForNone(".o-dropdown--menu [name='quick-voice-settings']", { root });
    await waitForNone(".o-dropdown--menu [name='quick-video-settings']", { root });
    await click(more, { target });
    popoutIframe.style.width = "1200px";
    await waitFor(`${bar} [name='quick-voice-settings']`, { root });
    await waitFor(`${bar} [name='quick-video-settings']`, { root });
    await waitFor(`${bar} [name='share-screen']`, { root });
    await waitFor(`${bar} [name='raise-hand']`, { root });
});

test("Systray icon shows latest action", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-CallMenu-buttonContent [data-icon='mic']");
    await click("[title='Mute']");
    await contains(".o-discuss-CallMenu-buttonContent [data-icon='mic_off']");
    await click("[title='Voice Settings']");
    await click(".dropdown-menu button:contains('Deafen')");
    await contains(".o-discuss-CallMenu-buttonContent [data-icon='hearing_disabled']");
    await click("[title='Turn camera on']");
    await contains(".o-discuss-CallMenu-buttonContent [data-icon='videocam']");
    await click("[title='Share Screen']");
    await contains(".o-discuss-CallMenu-buttonContent [data-icon='desktop_windows']");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("[title='Raise Hand']");
    await contains(".o-discuss-CallMenu-buttonContent [data-icon='back_hand']");
});

test("Can use Call actions in Call Systray Menu", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-discuss-CallMenu-actionsButton");
    await contains(".o-dropdown-item", { count: 9 });
    await contains(".o-dropdown-item:has(:text('Mute'))");
    await contains(".o-dropdown-item:has(:text('Deafen'))");
    await contains(".o-dropdown-item:has(:text('Turn camera on'))");
    await contains(".o-dropdown-item:has(:text('Share Screen'))");
    await contains(".o-dropdown-item:has(:text('Raise Hand'))");
    await contains(".o-dropdown-item:has(:text('Picture in Picture'))");
    await contains(".o-dropdown-item:has(:text('Fullscreen'))");
    await contains(".o-dropdown-item:has(:text('Wide View'))");
    await contains(".o-dropdown-item:has(:text('Disconnect'))");
});

test("Systray icon keeps track of earlier actions", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-CallMenu-buttonContent [data-icon='mic']");
    await click("[title='Share Screen']");
    // stack: ["share-screen"]
    await contains(".o-discuss-CallMenu-buttonContent [data-icon='desktop_windows']");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("[title='Turn camera on']");
    // stack: ["video", "share-screen"]
    await contains(".o-discuss-CallMenu-buttonContent [data-icon='videocam']");
    await click("[title='Mute']");
    // stack: ["mute", "video", "share-screen"]
    await contains(".o-discuss-CallMenu-buttonContent [data-icon='mic_off']");
    await click("[title='Unmute']");
    // stack: ["video", "share-screen"]
    await contains(".o-discuss-CallMenu-buttonContent [data-icon='videocam']");
    await click("[title='Turn camera off']");
    // stack: ["share-screen"]
    await contains(".o-discuss-CallMenu-buttonContent [data-icon='desktop_windows']");
});

test("changing the microphone while muted keeps the microphone muted", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const env = await start();
    const rtc = env.services["discuss.rtc"];
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Mute']");
    await contains("[title='Unmute']");
    rtc.store.settings.audioInputDeviceId = "mockAudioDeviceId";
    await waitUntil(
        () => streams.length > 1 && rtc.micAudioTrack === streams.at(-1).getAudioTracks()[0]
    );
    expect(rtc.selfSession.is_muted).toBe(true);
    await contains("[title='Unmute']");
});

test("changing the microphone twice in a row keeps the microphone unmuted", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const env = await start();
    const rtc = env.services["discuss.rtc"];
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains("[title='Mute']");
    rtc.resetMicAudioTrack({ force: true });
    await rtc.resetMicAudioTrack({ force: true });
    expect(rtc.selfSession.is_muted).toBe(false);
    await contains("[title='Mute']");
});

test("show call participants in discuss sidebar", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(
        ".o-mail-MessagingMenuItem:has(:text('General')) .o-mail-MessagingMenuCallParticipants img[title='Mitchell Admin']"
    );
});

test("Sort call participants by name", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["discuss.channel.rtc.session"].create([
        {
            channel_member_id: pyEnv["discuss.channel.member"].create({
                channel_id: channelId,
                partner_id: pyEnv["res.partner"].create({ name: "CCC" }),
            }),
            channel_id: channelId,
        },
        {
            channel_member_id: pyEnv["discuss.channel.member"].create({
                channel_id: channelId,
                partner_id: pyEnv["res.partner"].create({ name: "AAA" }),
            }),
            channel_id: channelId,
        },
        {
            channel_member_id: pyEnv["discuss.channel.member"].create({
                channel_id: channelId,
                partner_id: pyEnv["res.partner"].create({ name: "BBB" }),
            }),
            channel_id: channelId,
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await click("[title='Expand participants'][data-icon='chevron_forward']");
    await contains(".o-mail-MessagingMenuCallParticipants", {
        contains: [
            ".o-mail-MessagingMenuCallParticipants-participant:nth-child(1):contains('AAA')",
        ],
    });
    await contains(".o-mail-MessagingMenuCallParticipants", {
        contains: [
            ".o-mail-MessagingMenuCallParticipants-participant:nth-child(2):contains('BBB')",
        ],
    });
    await contains(".o-mail-MessagingMenuCallParticipants", {
        contains: [
            ".o-mail-MessagingMenuCallParticipants-participant:nth-child(3):contains('CCC')",
        ],
    });
});

test("expand call participants when joining a call", async () => {
    const pyEnv = await startServer();
    const partners = pyEnv["res.partner"].create([
        { name: "Alice" },
        { name: "Bob" },
        { name: "Cathy" },
        { name: "David" },
        { name: "Eric" },
        { name: "Frank" },
        { name: "Grace" },
        { name: "Henry" },
        { name: "Ivy" },
        { name: "Jack" },
        { name: "Kate" },
        { name: "Jane" },
    ]);
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    for (const partner of partners) {
        const memberId = pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: partner,
        });
        pyEnv["discuss.channel.rtc.session"].create({
            channel_member_id: memberId,
            channel_id: channelId,
        });
    }
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-MessagingMenuCallParticipants img", { count: 10 });
    await contains("img[title='Alice']");
    await contains("img[title='Bob']");
    await contains("img[title='Cathy']");
    await contains("img[title='David']");
    await contains("img[title='Eric']");
    await contains("img[title='Frank']");
    await contains("img[title='Grace']");
    await contains("img[title='Henry']");
    await contains("img[title='Ivy']");
    await contains("img[title='Jack']");
    await contains(".o-mail-AvatarStack-remainingCount:text('+2')");
    await click("[title='Join Call']");
    await contains(".o-mail-MessagingMenuCallParticipants img", { count: 13 });
    await contains("img[title='Alice']");
    await contains("img[title='Bob']");
    await contains("img[title='Cathy']");
    await contains("img[title='David']");
    await contains("img[title='Eric']");
    await contains("img[title='Frank']");
    await contains("img[title='Grace']");
    await contains("img[title='Henry']");
    await contains("img[title='Ivy']");
    await contains("img[title='Jack']");
    await contains("img[title='Jane']");
    await contains("img[title='Kate']");
    await contains("img[title='Mitchell Admin']");
});

test("Clicking call participant opens avatar card", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-mail-MessagingMenuCallParticipants-participant:text('Mitchell Admin')");
    await contains(".o-mail-avatar-card-name:text('Mitchell Admin')");
});

test("call participant shows appropriate status icon", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const bobMemberId = pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: pyEnv["res.partner"].create({ name: "bob" }),
    });
    const env = await start();
    const network = await makeMockRtcNetwork({ env, channelId });
    const bobRemote = network.makeMockRemote(bobMemberId);
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await bobRemote.updateConnectionState("connected");
    await contains(".o-discuss-Call");
    await click("button[title='Mute']");
    await contains(
        ".o-discuss-CallParticipantCard[aria-label='Mitchell Admin'] [data-icon='mic_off']"
    );
    await contains(
        ".o-mail-MessagingMenuCallParticipants:contains('Mitchell Admin') [data-icon='mic_off']"
    );
    await contains("button[title='Unmute']");
    await click("button[title='Voice Settings']");
    await click(".dropdown-menu button:contains('Deafen')");
    await contains(
        ".o-discuss-CallParticipantCard[aria-label='Mitchell Admin'] [data-icon='hearing_disabled']"
    );
    await contains(
        ".o-discuss-CallParticipantCard[aria-label='Mitchell Admin'] [data-icon='mic_off']",
        { count: 0 }
    );
    await contains(
        ".o-mail-MessagingMenuCallParticipants:contains('Mitchell Admin') [data-icon='hearing_disabled']"
    );
    await contains(
        ".o-mail-MessagingMenuCallParticipants:contains('Mitchell Admin') [data-icon='mic_off']",
        { count: 0 }
    );
    await click("button[title='Undeafen']");
    await contains(
        ".o-discuss-CallParticipantCard[aria-label='Mitchell Admin'] [data-icon='hearing_disabled']",
        {
            count: 0,
        }
    );
    await contains(
        ".o-mail-MessagingMenuCallParticipants:contains('Mitchell Admin') [data-icon='hearing_disabled']",
        {
            count: 0,
        }
    );
    await bobRemote.updateInfo({ is_muted: true });
    await contains(".o-mail-MessagingMenuCallParticipants:contains('bob') [data-icon='mic_off']");
    await bobRemote.updateInfo({ is_deaf: true });
    await contains(
        ".o-mail-MessagingMenuCallParticipants:contains('bob') [data-icon='hearing_disabled']"
    );
});

test("deafen and undeafen from the bar of a small screen", async () => {
    await patchUiSize({ size: SIZES.SM });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await contains("[title='Open Actions Menu']");
    await click("[title='Open Actions Menu']");
    await click(".o-dropdown-item:text('Start Call')");
    await contains(".o-discuss-Call");
    await contains(".o-discuss-CallActionList button[name='mute'][aria-label='Mute']");
    await contains(".o-discuss-CallActionList button[name='quick-voice-settings']");
    await contains(".o-discuss-CallActionList button[name='camera-on']");
    await contains(".o-discuss-CallActionList button[name='quick-video-settings']");
    await contains(".o-discuss-CallActionList button[title='More']");
    await contains(".o-discuss-CallActionList button[name='disconnect']");

    // Deafening hides the microphone toggle, so the bar needs "deafen" to keep an audio control.
    await click(".o-discuss-CallActionList button[aria-label='Voice Settings']");
    await click(".dropdown-menu button:contains('Deafen')");
    await contains(".o-discuss-CallActionList button[name='deafen'][aria-label='Undeafen']");
    await contains(".o-discuss-CallActionList button[name='quick-voice-settings']");
    await contains(".o-discuss-CallActionList button[name='camera-on']");
    await contains(".o-discuss-CallActionList button[name='quick-video-settings']");
    await contains(".o-discuss-CallActionList button[title='More']");
    await contains(".o-discuss-CallActionList button[name='disconnect']");

    await click(".o-discuss-CallActionList button[name='deafen']");
    await contains(".o-discuss-CallActionList button[name='mute'][aria-label='Mute']");
    await contains(".o-discuss-CallActionList button[name='quick-voice-settings']");
    await contains(".o-discuss-CallActionList button[name='camera-on']");
    await contains(".o-discuss-CallActionList button[name='quick-video-settings']");
    await contains(".o-discuss-CallActionList button[title='More']");
    await contains(".o-discuss-CallActionList button[name='disconnect']");
});

test("collapsed call participants show who is talking", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const bobMemberId = pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: pyEnv["res.partner"].create({ name: "bob" }),
    });
    const env = await start();
    const network = await makeMockRtcNetwork({ env, channelId });
    const bobRemote = network.makeMockRemote(bobMemberId);
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await bobRemote.updateConnectionState("connected");
    await click("[title='Collapse participants']");
    await bobRemote.updateInfo({ isTalking: true });
    await contains(".o-mail-MessagingMenuCallParticipants img[title='bob'].o-isTalking");
    await bobRemote.updateInfo({ isTalking: false });
    await contains(".o-mail-MessagingMenuCallParticipants img[title='bob']:not(.o-isTalking)");
});

test("start call when accepting from push notification", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss();
    navigator.serviceWorker.dispatchEvent(
        new MessageEvent("message", {
            data: { action: "OPEN_CHANNEL", data: { id: channelId, joinCall: true } },
        })
    );
    await contains(".o-mail-DiscussContent-threadName[title=General]");
    await contains(`.o-discuss-CallParticipantCard[aria-label='${serverState.partnerName}']`);
});

test("Use saved volume settings", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const partnerName = "Another Participant";
    const partnerId = pyEnv["res.partner"].create({ name: partnerName });
    pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: partnerId,
        }),
        channel_id: channelId,
    });
    const expectedVolume = 0.31;
    pyEnv["res.users.settings.volumes"].create({
        user_setting_id: pyEnv["res.users.settings"].create({
            user_id: serverState.userId,
        }),
        partner_id: partnerId,
        volume: expectedVolume,
    });
    await start();
    await openDiscuss(channelId);
    await click("[title='Join the Call']");
    await contains(".o-discuss-Call");
    await contains(
        `.o-discuss-CallParticipantCard[aria-label='${partnerName}'][data-is-context-menu-available]`
    );
    await hover(`.o-discuss-CallParticipantCard[aria-label='${partnerName}']`);
    await click("button[title='Participant options']");
    await contains(".o-discuss-CallContextMenu");
    const rangeInput = queryFirst(".o-discuss-CallContextMenu input[type='range']");
    expect(rangeInput.value).toBe(expectedVolume.toString());
    rangeInput.dispatchEvent(new Event("change")); // to trigger the volume change
    await click(".o-discuss-CallActionList button[aria-label='Disconnect']");
});

test("show call participants after stopping screen share", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Share Screen']");
    await contains("video");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("[title='Stop Sharing Screen']");
    await contains("video", { count: 0 });
    // when all participant cards are shown they are minimized
    await contains(".o-discuss-Call-mainCards .o-discuss-CallParticipantCard-avatar .o-minimized");
});

test("show call participants after stopping camera share", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Turn camera on']");
    await contains("video");
    await click("[title='Turn camera off']");
    await contains("video", { count: 0 });
    // when all participant cards are shown they are minimized
    await contains(".o-discuss-Call-mainCards .o-discuss-CallParticipantCard-avatar .o-minimized");
});

test("Cross tab calls: tabs can interact with calls remotely", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const broadcastChannel = new BroadcastChannel("call_sync_state");
    const sessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: pyEnv["res.partner"].create({ name: "remoteHost" }),
        }),
        channel_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    expect("[title='Disconnect']").not.toHaveCount();
    expect("[title='Mute']").not.toHaveCount();
    broadcastChannel.postMessage({
        type: CROSS_TAB_HOST_MESSAGE.UPDATE_REMOTE,
        hostedChannelId: channelId,
        hostedSessionId: sessionId,
        changes: {
            [sessionId]: {
                is_muted: false,
                is_deaf: false,
            },
        },
    });
    await contains("[title='Disconnect']");
    await contains("[title='Mute']");

    broadcastChannel.onmessage = (event) => {
        if (event.data.type === CROSS_TAB_CLIENT_MESSAGE.REQUEST_ACTION) {
            expect.step(`is_muted:${event.data.changes["is_muted"]}`);
        }
    };
    await click("[title='Mute']");
    await expect.waitForSteps(["is_muted:true"]);
});

test("Cross tab calls: opening the fullscreen URL of the hosted call does not leave it", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        default_display_mode: "video_full_screen",
        name: "Meeting",
    });
    const sessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].search([
            ["channel_id", "=", channelId],
        ])[0],
        channel_id: channelId,
    });
    const broadcastChannel = new BroadcastChannel("call_sync_state");
    broadcastChannel.onmessage = (event) => {
        if (event.data.type === CROSS_TAB_CLIENT_MESSAGE.INIT) {
            broadcastChannel.postMessage({
                type: CROSS_TAB_HOST_MESSAGE.UPDATE_REMOTE,
                hostedChannelId: channelId,
                hostedSessionId: sessionId,
                changes: { [sessionId]: { is_deaf: false, is_muted: false } },
            });
        }
        if (event.data.type === CROSS_TAB_CLIENT_MESSAGE.LEAVE) {
            expect.step("leave");
        }
    };
    redirect("?fullscreen=1");
    const env = await start();
    await waitUntil(() => env.services["mail.store"].rtc.isRemote);
    await openDiscuss(channelId);
    await contains(".o-mail-Meeting .o-discuss-Call");
    await expect.waitForSteps([]);
});

test("Cross tab calls: opening the fullscreen URL waits for the host tab to answer", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        default_display_mode: "video_full_screen",
        name: "Meeting",
    });
    const sessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].search([
            ["channel_id", "=", channelId],
        ])[0],
        channel_id: channelId,
    });
    onRpc("/mail/rtc/channel/join_call", () => expect.step("join_call"));
    const broadcastChannel = new BroadcastChannel("call_sync_state");
    broadcastChannel.onmessage = (event) => {
        if (event.data.type === CROSS_TAB_CLIENT_MESSAGE.INIT) {
            expect.step("init");
        }
        if (event.data.type === CROSS_TAB_CLIENT_MESSAGE.LEAVE) {
            expect.step("leave");
        }
    };
    redirect("?fullscreen=1");
    freezeTime();
    const env = await start({ waitUntilSubscribe: false });
    await expect.waitForSteps(["init"]);
    await openDiscuss(channelId);
    await advanceTime(CROSS_TAB_INIT_TIMEOUT / 2);
    expect(env.services["mail.store"].discuss.hasRestoredThread).toBe(true);
    broadcastChannel.postMessage({
        type: CROSS_TAB_HOST_MESSAGE.UPDATE_REMOTE,
        hostedChannelId: channelId,
        hostedSessionId: sessionId,
        changes: { [sessionId]: { is_deaf: false, is_muted: false } },
    });
    await contains(".o-mail-Meeting.o-fullscreen .o-discuss-Call");
    await expect.waitForSteps([]);
});

test("Cross tab calls: opening the fullscreen URL joins when no tab hosts the call", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        default_display_mode: "video_full_screen",
        name: "Meeting",
    });
    pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].search([
            ["channel_id", "=", channelId],
        ])[0],
        channel_id: channelId,
    });
    onRpc("/mail/rtc/channel/join_call", () => expect.step("join_call"));
    redirect("?fullscreen=1");
    await start();
    await openDiscuss(channelId);
    await advanceTime(CROSS_TAB_INIT_TIMEOUT);
    await expect.waitForSteps(["join_call"]);
});

test("Cross tab calls: rejecting an invitation to another channel keeps the hosted call", async () => {
    const pyEnv = await startServer();
    const [hostedChannelId, invitingChannelId] = pyEnv["discuss.channel"].create([
        { name: "General" },
        { name: "Sales" },
    ]);
    const hostedSessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].search([
            ["channel_id", "=", hostedChannelId],
        ])[0],
        channel_id: hostedChannelId,
    });
    const invitingMemberId = pyEnv["discuss.channel.member"].create({
        channel_id: invitingChannelId,
        partner_id: pyEnv["res.partner"].create({ name: "Bob" }),
    });
    const invitingSessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: invitingMemberId,
        channel_id: invitingChannelId,
    });
    const invitedMemberIds = pyEnv["discuss.channel.member"].search([
        ["channel_id", "=", invitingChannelId],
        ["partner_id", "=", serverState.partnerId],
    ]);
    pyEnv["discuss.channel.member"].write(invitedMemberIds, {
        rtc_inviting_session_id: invitingSessionId,
    });
    onRpc("/mail/rtc/channel/leave_call", async (request) => {
        const { params } = await request.json();
        expect.step(`leave_call:${params.channel_id}`);
        // the server declines the invitation, a late store fetch must not ring again
        pyEnv["discuss.channel.member"].write(invitedMemberIds, { rtc_inviting_session_id: false });
    });
    const broadcastChannel = new BroadcastChannel("call_sync_state");
    broadcastChannel.onmessage = (event) => expect.step(event.data.type);
    await start();
    await openDiscuss(hostedChannelId);
    broadcastChannel.postMessage({
        type: CROSS_TAB_HOST_MESSAGE.UPDATE_REMOTE,
        hostedChannelId,
        hostedSessionId,
        changes: { [hostedSessionId]: { is_deaf: false, is_muted: false } },
    });
    await contains("[title='Mute']");
    await click(".o-discuss-CallInvitation button[title='Reject']");
    await contains(".o-discuss-CallInvitation", { count: 0 });
    await click("[title='Mute']");
    await expect.waitForSteps([
        CROSS_TAB_CLIENT_MESSAGE.INIT,
        `leave_call:${invitingChannelId}`,
        CROSS_TAB_CLIENT_MESSAGE.REQUEST_ACTION,
    ]);
});

test("Cross tab calls: the host tab keeps its call when another tab closes the call", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const env = await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains("[title='Disconnect']");
    const broadcastChannel = new BroadcastChannel("call_sync_state");
    broadcastChannel.onmessage = (event) => {
        if (event.data.type === CROSS_TAB_HOST_MESSAGE.PIP_CHANGE) {
            expect.step("pip_change");
        }
    };
    broadcastChannel.postMessage({
        type: CROSS_TAB_HOST_MESSAGE.CLOSE,
        hostedSessionId: env.services["mail.store"].rtc.localSession.id,
    });
    broadcastChannel.postMessage({ type: CROSS_TAB_CLIENT_MESSAGE.INIT });
    await expect.waitForSteps(["pip_change"]);
    await contains("[title='Disconnect']");
});

test("can start the call again after failing to join it", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    let isJoinFailing = true;
    onRpc("/mail/rtc/channel/join_call", () => {
        if (isJoinFailing) {
            isJoinFailing = false;
            throw new Error("join_call failed");
        }
    });
    await start();
    await openDiscuss(channelId);
    expect.errors(1);
    await click("[title='Start Call']");
    await expect.waitForErrors(["RPC_ERROR: join_call failed"]);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
});

test("disconnecting ends the call even when leaving it fails", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    onRpc("/mail/rtc/channel/leave_call", () => {
        throw new Error("leave_call failed");
    });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    expect.errors(1);
    await click(".o-discuss-CallActionList [title='Disconnect']");
    await expect.waitForErrors(["RPC_ERROR: leave_call failed"]);
    await contains("[title='Join the Call']");
});

test("automatically cancel incoming call after some time", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const [memberId] = pyEnv["discuss.channel.member"].search([["channel_id", "=", channelId]]);
    const rtcSessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: memberId,
        channel_id: channelId,
    });
    pyEnv["discuss.channel.member"].write([memberId], { rtc_inviting_session_id: rtcSessionId });
    await start();
    await openDiscuss(channelId);
    await contains(".o-discuss-CallInvitation");
    await advanceTime(30_000);
    await contains(".o-discuss-CallInvitation", { count: 0 });
});

test("Should not auto-cancel incoming call when camera preview is open", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const [memberId] = pyEnv["discuss.channel.member"].search([["channel_id", "=", channelId]]);
    const rtcSessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: memberId,
        channel_id: channelId,
    });
    pyEnv["discuss.channel.member"].write([memberId], { rtc_inviting_session_id: rtcSessionId });
    await start();
    await openDiscuss(channelId);
    await contains(".o-discuss-CallInvitation");
    await advanceTime(ChannelMember.CANCEL_CALL_INVITE_DELAY - 5000);
    await contains(".o-discuss-CallInvitation");
    await click(".o-mail-ActionList-button[title='Show camera preview']");
    await advanceTime(ChannelMember.CANCEL_CALL_INVITE_DELAY - 5000); // Call should not auto-cancel while preview is open
    await contains(".o-discuss-CallInvitation");
    await click(".o-mail-ActionList-button[title='Hide camera preview']");
    await advanceTime(ChannelMember.CANCEL_CALL_INVITE_DELAY); // Timer restarts when the preview closes, and the call should auto-cancel after 30s.
    await contains(".o-discuss-CallInvitation", { count: 0 });
});

test("should also invite to the call when inviting to the channel", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        email: "testpartner@odoo.com",
        name: "TestPartner",
    });
    pyEnv["res.users"].create({ partner_id: partnerId });
    const channelId = pyEnv["discuss.channel"].create({
        name: "TestChanel",
        channel_member_ids: [Command.create({ partner_id: serverState.partnerId })],
        channel_type: "channel",
    });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    await click("button[title='Add People']");
    await contains(
        ".o-discuss-ChannelInvitation:has(:text('Invite people to the channel \"TestChanel\"'))"
    );
    await click(".o-discuss-ChannelInvitation-selectable:has(:text('TestPartner'))");
    await click("button:text('Invite'):enabled");
    await contains(".o-discuss-CallParticipantCard.o-isInvitation");
});

test("can join / leave call from discuss sidebar actions", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Start Call')");
    await contains(".o-discuss-Call");
    await click("[title='Channel Actions']");
    await click(".o-dropdown-item:contains('Disconnect')");
    await contains(".o-discuss-Call", { count: 0 });
});

test("shows warning on infinite mirror effect (screen-sharing then fullscreen)", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Share Screen']");
    await contains("video");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains(".o-discuss-Call-mainCards h1:contains('You are Presenting')");
    await contains("button:contains('Show My Screen Anyway')");
    await contains(".o-discuss-CallPresentationBar-container button[aria-label='Stop presenting']");
    await contains(".o-discuss-CallParticipantCard button[aria-label='Stop Presenting']");
});

test("stream paused on infinite mirror effect leaves other cards clickable and resumes at once", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Share Screen']");
    await contains("video[type='screen']");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains("button:contains('Show My Screen Anyway')");
    await contains(".o-discuss-CallParticipantCard:not(.pe-none) img[alt='Avatar']");
    await click("button:contains('Show My Screen Anyway')");
    await animationFrame();
    expect(".o-discuss-Call-mainCards video[type='screen']").toHaveCount(1);
});

test("pausing the user's own screen keeps other participants' screens visible", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const channelMemberId = pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: pyEnv["res.partner"].create({ name: "Bob" }),
    });
    const env = await start();
    const network = await makeMockRtcNetwork({ env, channelId });
    const bobRemote = network.makeMockRemote(channelMemberId);
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await bobRemote.updateConnectionState("connected");
    await bobRemote.updateUpload("screen", createVideoStream().getVideoTracks()[0]);
    await contains(".o-discuss-CallParticipantCard[aria-label='Bob'] video");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("[title='Share Screen']");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains(".o-discuss-Call.o-fullSize");
    await contains(
        ".o-discuss-CallParticipantCard.o-discuss-Call-mainCardStyle[aria-label='Bob']:not(.pe-none) video[type='screen']"
    );
});

test("single 'join' (without camera) button when last call was audio-only", async () => {
    const pyEnv = await startServer();
    const alfredPartnerId = pyEnv["res.partner"].create({ name: "Alfred" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: alfredPartnerId }),
        ],
    });
    const [alfredMemberId] = pyEnv["discuss.channel.member"].search([
        ["partner_id", "=", alfredPartnerId],
        ["channel_id", "=", channelId],
    ]);
    pyEnv["discuss.channel.rtc.session"].create({
        channel_id: channelId,
        channel_member_id: alfredMemberId,
    });
    await start();
    await openDiscuss(channelId);
    await click("button[title='Join Call']");
    await contains(".o-discuss-Call.o-selfInCall");
    await click("button[title='Disconnect']");
    await click("button[title='Join Call']:text('Join')", { contains: ["[data-icon='phone_f']"] });
});

test("single 'join' (with camera) button when last call had camera on", async () => {
    const pyEnv = await startServer();
    const alfredPartnerId = pyEnv["res.partner"].create({ name: "Alfred" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "chat",
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: alfredPartnerId }),
        ],
    });
    const [alfredMemberId] = pyEnv["discuss.channel.member"].search([
        ["partner_id", "=", alfredPartnerId],
        ["channel_id", "=", channelId],
    ]);
    pyEnv["discuss.channel.rtc.session"].create({
        channel_id: channelId,
        channel_member_id: alfredMemberId,
    });
    await start();
    await openDiscuss(channelId);
    await click("button[title='Join Video Call']");
    await contains(".o-discuss-CallParticipantCard[aria-label='Mitchell Admin'] video");
    await click("button[title='Disconnect']");
    await click("button[title='Join Video Call']:text('Join')", {
        contains: ["[data-icon='videocam_f']"],
    });
});

test("dynamic focus switches to talking participant", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const aliceSessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: pyEnv["res.partner"].create({ name: "Alice" }),
        }),
        channel_id: channelId,
    });
    const bobSessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: pyEnv["res.partner"].create({ name: "Bob" }),
        }),
        channel_id: channelId,
    });

    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await contains(".o-discuss-CallParticipantCard[aria-label='Mitchell Admin']");
    await contains(".o-discuss-CallParticipantCard[aria-label='Bob']");
    rtc.channel.activeRtcSession = rtc.channel.rtc_session_ids.find(
        (session) => session.id === aliceSessionId
    );
    await contains(".o-discuss-CallParticipantCard[aria-label='Alice']");
    await contains(".o-discuss-CallParticipantCard[aria-label='Bob']", {
        count: 0,
    });
    rtc.updateSessionInfo({ [bobSessionId]: { isTalking: true } });
    await contains(".o-discuss-CallParticipantCard[aria-label='Bob']");
    rtc.updateSessionInfo({ [aliceSessionId]: { isTalking: true } });
    await contains(".o-discuss-CallParticipantCard[aria-label='Bob']", {
        count: 0,
    });
    await contains(".o-discuss-CallParticipantCard[aria-label='Alice']");
    rtc.updateSessionInfo({ [aliceSessionId]: { isTalking: false } });
    await contains(".o-discuss-CallParticipantCard[aria-label='Bob']");
    await hover(".o-discuss-CallParticipantCard[aria-label='Bob']");
    await click("button[aria-label='Video Settings']");
    await click(".o-discuss-QuickVideoSettings button:has(:text('Advanced Settings'))");
    await contains(".o-discuss-CallSettings .o-mail-TabHeader.o-active:has(:text('Video'))");
    await click("input[title='Auto-focus speaker']:checked");
});

test("Shows warning badge on mic/camera on non-granted permission in meeting conversations", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: pyEnv["res.partner"].create({ name: "Bob" }),
        }),
        channel_id: channelId,
    });
    await start();
    const rtc = getService("discuss.rtc");
    rtc.microphonePermission = "denied";
    rtc.cameraPermission = "denied";
    await openDiscuss(channelId);
    await contains(".o-mail-DiscussContent-threadName[title='General']");
    await click(".o-mail-MessagingMenu-tab[data-id='meeting']");
    await click("button:text('Meeting')");
    await click(".o-dropdown-item:text('Start Now')");
    await contains(".o-mail-Meeting");
    await contains("button[title='Turn camera off']");
    await contains("button[title='Turn camera off'].o-tag-DANGER");
    await contains("button[title='Turn camera off'].o-tag-WARNING_BADGE");
    await rtc.exitFullscreen();
    await click(".o-mail-MessagingMenu-tab[data-id='channel']");
    await click(".o-mail-NotificationItem:has(:text('General'))");
    await click("[title='Join Call']");
    await contains(
        ".modal:has(:text('Switch to the other call? This will disconnect you from your ongoing call.'))"
    );
    await click(".modal-footer button:text('Switch')");
    await contains("button[title='Turn camera on']");
    await contains("button[title='Turn camera on'].o-tag-DANGER", { count: 0 });
    await contains("button[title='Turn camera on'].o-tag-WARNING_BADGE", { count: 0 });
    await click("button[title='Disconnect']");
    await waitNotifications(["discuss.channel.rtc.session/ended"]);
});

test("only notified of a call disconnection when the server ends the session", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    patchWithCleanup(Rtc.prototype, {
        notifyServerDisconnect() {
            expect.step("notifyServerDisconnect");
            return super.notifyServerDisconnect(...arguments);
        },
    });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    // Delay the response so that the session removal broadcast by the server is processed
    // before the client knows that the leave request succeeded.
    let respondToLeave;
    onRpcAfter("/mail/rtc/channel/leave_call", () => new Promise((res) => (respondToLeave = res)));
    await click("[title='Disconnect']");
    await waitNotifications(["discuss.channel.rtc.session/ended"]);
    respondToLeave();
    await contains(".o-discuss-Call", { count: 0 });
    await expect.waitForSteps([]);
    // A session removal that does not come from leaving locally is a server disconnection.
    await click("[title='Start Call']:enabled");
    await contains(".o-discuss-Call");
    pyEnv["discuss.channel.rtc.session"].unlink([getService("discuss.rtc").selfSession.id]);
    await contains(".o-discuss-Call", { count: 0 });
    await contains(".o_notification:text('Disconnected from the call by the server')");
    await expect.waitForSteps(["notifyServerDisconnect"]);
});

test("mute and deafen hotkeys are ignored when not in a call", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: pyEnv["res.partner"].create({ name: "Alfred" }),
        }),
        channel_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-discuss-CallParticipantCard[aria-label='Alfred']");
    await contains(".o-mail-Composer-input:focus");
    queryFirst(".o-mail-Composer-input").blur();
    await press(["shift", "d"]);
    await press(["shift", "m"]);
    await click(".o-discuss-Call:not(.o-selfInCall) button[title='Join Call']");
    await contains(".o-discuss-Call.o-selfInCall");
});

test("should not show context menu on participant card when not in a call", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "group",
        name: "General",
    });
    pyEnv["discuss.channel.rtc.session"].create([
        {
            channel_member_id: pyEnv["discuss.channel.member"].create({
                channel_id: channelId,
                partner_id: pyEnv["res.partner"].create({ name: "Awesome Partner" }),
            }),
            channel_id: channelId,
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await contains(".o-discuss-CallParticipantCard[aria-label='Awesome Partner']");
    await contains(
        ".o-discuss-CallParticipantCard[aria-label='Awesome Partner'][data-is-context-menu-available]",
        { count: 0 }
    );
    await click("[title='Join Call']");
    await contains(
        ".o-discuss-CallParticipantCard[aria-label='Awesome Partner'][data-is-context-menu-available]"
    );
    await hover(".o-discuss-CallParticipantCard[aria-label='Awesome Partner']");
    await click(
        ".o-discuss-CallParticipantCard[aria-label='Awesome Partner'] .o-discuss-CallParticipantCard-contextButton"
    );
    await contains(".o-discuss-CallContextMenu");
});

test("all streams are properly closed when abruptly disconnected", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    const audioStream = streams.at(-1);
    expect(audioStream.getTracks()[0].readyState).toBe("live");
    await click("[title='Turn camera on']");
    await contains(".o-discuss-CallParticipantCard video");
    const cameraStream = streams.at(-1);
    expect(cameraStream.getTracks()[0].readyState).toBe("live");
    await click("[title='Share Screen']");
    await contains("[title='You are presenting']");
    const screenStream = streams.at(-1);
    expect(screenStream.getTracks()[0].readyState).toBe("live");
    expect(streams.length).toBe(3);
    pyEnv["discuss.channel.rtc.session"].unlink([rtc.selfSession.id]);
    await contains(".o-discuss-Call", { count: 0 });
    expect(audioStream.getTracks()[0].readyState).toBe("ended");
    expect(cameraStream.getTracks()[0].readyState).toBe("ended");
    expect(screenStream.getTracks()[0].readyState).toBe("ended");
});

test("Leaving a call should close all the streams", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    await click("[title='Turn camera on']");
    await contains(".o-discuss-CallParticipantCard video");
    await click("[title='Share Screen']");
    await contains(".o-discuss-CallParticipantCard.o-inset");
    expect(streams.length).toBe(3);
    expect(streams[0].getTracks()[0].readyState).toBe("live");
    expect(streams[1].getTracks()[0].readyState).toBe("live");
    expect(streams[2].getTracks()[0].readyState).toBe("live");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click(".o-discuss-CallActionList button[aria-label='Disconnect']");
    await contains(".o-discuss-Call", { count: 0 });
    expect(streams[0].getTracks()[0].readyState).toBe("ended");
    expect(streams[1].getTracks()[0].readyState).toBe("ended");
    expect(streams[2].getTracks()[0].readyState).toBe("ended");
});

test("all streams are properly closed when requesting new ones and tuning the features off", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    const audioStream = streams.at(-1);
    expect(audioStream.getTracks()[0].readyState).toBe("live");
    await click("[title='Turn camera on']");
    await contains(".o-discuss-CallParticipantCard video");
    const cameraStream1 = streams.at(-1);
    expect(cameraStream1.getTracks()[0].readyState).toBe("live");
    await click("[title='Turn camera off']");
    await contains(".o-discuss-CallParticipantCard video", { count: 0 });
    await click("[title='Turn camera on']");
    await contains(".o-discuss-CallParticipantCard video");
    const cameraStream2 = streams.at(-1);
    expect(cameraStream1.getTracks()[0].readyState).toBe("ended");
    expect(cameraStream2.getTracks()[0].readyState).toBe("live");
    await click("[title='Turn camera off']");
    await contains(".o-discuss-CallParticipantCard video", { count: 0 });
    await click("[title='Share Screen']");
    await contains(".o-discuss-CallParticipantCard video");
    await contains(".o-discuss-CallPresentationBar");
    const screenStream = streams.at(-1);
    expect(screenStream.getTracks()[0].readyState).toBe("live");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("[title='Stop Sharing Screen']");
    expect(screenStream.getTracks()[0].readyState).toBe("ended");
});

/** Makes screen shares carry an audio track, returned in the order of the shares. */
function mockScreenShareWithAudio() {
    const screenAudioTracks = [];
    patchWithCleanup(browser.navigator.mediaDevices, {
        getDisplayMedia() {
            const audioContext = new AudioContext();
            after(() => audioContext.close());
            const stream = createVideoStream();
            stream.addTrack(audioContext.createMediaStreamDestination().stream.getAudioTracks()[0]);
            screenAudioTracks.push(stream.getAudioTracks()[0]);
            return stream;
        },
    });
    return screenAudioTracks;
}

test("turning the microphone on keeps sharing the screen audio", async () => {
    let hasMicrophone = false;
    patchWithCleanup(browser.navigator.mediaDevices, {
        getUserMedia(constraints) {
            if (constraints.audio && !hasMicrophone) {
                throw new Error("Requested device not found");
            }
            return super.getUserMedia(constraints);
        },
    });
    const screenAudioTracks = mockScreenShareWithAudio();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains("[title='Unmute']");
    await click("[title='Share Screen']");
    await contains("video");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    hasMicrophone = true;
    await click("[title='Unmute']");
    await contains("[title='Mute']");
    expect(screenAudioTracks[0].readyState).toBe("live");
});

test("stopping the screen share sends the microphone alone", async () => {
    mockScreenShareWithAudio();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const env = await start();
    const rtc = env.services["discuss.rtc"];
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains("[title='Mute']");
    await click("[title='Share Screen']");
    await contains("video");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("[title='Stop Sharing Screen']");
    expect(rtc.audioTrack).toBe(rtc.micAudioTrack);
});

test("losing the microphone keeps sharing the screen audio", async () => {
    const screenAudioTracks = mockScreenShareWithAudio();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const env = await start();
    const rtc = env.services["discuss.rtc"];
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains("[title='Mute']");
    await click("[title='Share Screen']");
    await contains("video");
    rtc.micAudioTrack.dispatchEvent(new Event("ended"));
    await waitUntil(() => rtc.audioTrack === screenAudioTracks[0]);
});

test("turning the camera on twice while it starts keeps only the latest camera stream", async () => {
    const requests = mockGetMedia({ holdUserMedia: true });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains("[title='Unmute']");
    await click("[title='Turn camera on']");
    await click("[title='Turn camera on']");
    await waitUntil(() => requests.video.length === 2);
    requests.video[0].resolve();
    requests.video[1].resolve();
    await contains("[title='Turn camera off']");
    expect(requests.video[0].stream.getVideoTracks()[0].readyState).toBe("ended");
    expect(requests.video[1].stream.getVideoTracks()[0].readyState).toBe("live");
});

test("a camera request failing after the latest one keeps the camera on", async () => {
    const requests = mockGetMedia({ holdUserMedia: true });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains("[title='Unmute']");
    await click("[title='Turn camera on']");
    await click("[title='Turn camera on']");
    await waitUntil(() => requests.video.length === 2);
    requests.video[1].resolve();
    await contains("[title='Turn camera off']");
    requests.video[0].reject(new Error("camera unavailable"));
    await animationFrame();
    await contains("[title='Turn camera off']");
    expect(requests.video[1].stream.getVideoTracks()[0].readyState).toBe("live");
});

test("turning the camera on twice while its background blur starts keeps the blur enabled", async () => {
    const requests = mockGetMedia({ holdUserMedia: true });
    const blurredStreams = [];
    patchWithCleanup(Rtc.prototype, {
        async applyBlurEffect() {
            const stream = Promise.withResolvers();
            blurredStreams.push(stream);
            return { close: () => stream.reject(new Error("blur closed")), stream: stream.promise };
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const env = await start();
    const store = env.services["mail.store"];
    store.settings.useBlur = true;
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains("[title='Unmute']");
    await click("[title='Turn camera on']");
    await waitUntil(() => requests.video.length === 1);
    requests.video[0].resolve();
    await waitUntil(() => blurredStreams.length === 1);
    await click("[title='Turn camera on']");
    await waitUntil(() => requests.video.length === 2);
    requests.video[1].resolve();
    await waitUntil(() => blurredStreams.length === 2);
    blurredStreams[1].resolve(requests.video[1].stream);
    await contains("[title='Turn camera off']");
    expect(store.settings.useBlur).toBe(true);
    expect(requests.video[0].stream.getVideoTracks()[0].readyState).toBe("ended");
    expect(requests.video[1].stream.getVideoTracks()[0].readyState).toBe("live");
});

test("a camera request outdated while its background blur starts closes its blur", async () => {
    const requests = mockGetMedia({ holdUserMedia: true });
    const blurManagers = [];
    patchWithCleanup(Rtc.prototype, {
        async applyBlurEffect() {
            const stream = Promise.withResolvers();
            const blurManager = {
                closed: false,
                close: () => {
                    blurManager.closed = true;
                    stream.reject(new Error("blur closed"));
                },
                resolve: stream.resolve,
                stream: stream.promise,
            };
            blurManagers.push(blurManager);
            return blurManager;
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const env = await start();
    const rtc = env.services["discuss.rtc"];
    env.services["mail.store"].settings.useBlur = true;
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains("[title='Unmute']");
    await click("[title='Turn camera on']");
    await waitUntil(() => requests.video.length === 1);
    requests.video[0].resolve();
    await waitUntil(() => blurManagers.length === 1);
    await click("[title='Turn camera on']");
    await waitUntil(() => requests.video.length === 2);
    blurManagers[0].resolve(requests.video[0].stream);
    requests.video[1].reject(new Error("camera unavailable"));
    await waitUntil(() => blurManagers[0].closed);
    expect(rtc.blurManager).toBe(undefined);
    expect(requests.video[0].stream.getVideoTracks()[0].readyState).toBe("ended");
});

test("unmuting while the microphone starts keeps only the latest microphone stream", async () => {
    const requests = mockGetMedia({ holdUserMedia: true });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Unmute']");
    await waitUntil(() => requests.audio.length === 2);
    requests.audio[0].resolve();
    requests.audio[1].resolve();
    await contains("[title='Mute']");
    expect(requests.audio[0].stream.getAudioTracks()[0].readyState).toBe("ended");
    expect(requests.audio[1].stream.getAudioTracks()[0].readyState).toBe("live");
});

test("turning the call preview camera on twice while it starts keeps only the latest stream", async () => {
    const requests = mockGetMedia({ holdUserMedia: true });
    await startServer();
    await start();
    await mountWithCleanup(CallPreview);
    await click("[title='Turn camera on']");
    await click("[title='Turn camera on']");
    await waitUntil(() => requests.video.length === 2);
    requests.video[0].resolve();
    requests.video[1].resolve();
    await contains("[title='Turn camera off']");
    expect(requests.video[0].stream.getVideoTracks()[0].readyState).toBe("ended");
    expect(requests.video[1].stream.getVideoTracks()[0].readyState).toBe("live");
});

test("unmuting the call preview twice while it starts keeps only the latest stream", async () => {
    const requests = mockGetMedia({ holdUserMedia: true });
    await startServer();
    await start();
    await mountWithCleanup(CallPreview);
    await click("[title='Unmute']");
    await click("[title='Unmute']");
    await waitUntil(() => requests.audio.length === 2);
    requests.audio[0].resolve();
    requests.audio[1].resolve();
    await contains("[title='Mute']");
    expect(requests.audio[0].stream.getAudioTracks()[0].readyState).toBe("ended");
    expect(requests.audio[1].stream.getAudioTracks()[0].readyState).toBe("live");
});

test("stopping the call preview camera while it switches device keeps it off", async () => {
    const requests = mockGetMedia({ holdUserMedia: true });
    await startServer();
    const env = await start();
    await mountWithCleanup(CallPreview);
    await click("[title='Turn camera on']");
    await waitUntil(() => requests.video.length === 1);
    requests.video[0].resolve();
    await contains("[title='Turn camera off']");
    env.services["mail.store"].settings.cameraInputDeviceId = "other-camera";
    await waitUntil(() => requests.video.length > 1);
    await click("[title='Turn camera off']");
    const switchRequests = requests.video.slice(1);
    switchRequests.forEach((request) => request.resolve());
    await waitUntil(() =>
        switchRequests.every(({ stream }) => stream.getVideoTracks()[0].readyState === "ended")
    );
    await contains("[title='Turn camera on']");
});

test("stopping the call preview camera while its background blur starts keeps the blur enabled", async () => {
    const requests = mockGetMedia({ holdUserMedia: true });
    const blurredStreams = [];
    patchWithCleanup(Rtc.prototype, {
        async applyBlurEffect() {
            const stream = Promise.withResolvers();
            blurredStreams.push(stream);
            return { close: () => stream.reject(new Error("blur closed")), stream: stream.promise };
        },
    });
    await startServer();
    const env = await start();
    const store = env.services["mail.store"];
    await mountWithCleanup(CallPreview);
    await click("[title='Turn camera on']");
    await waitUntil(() => requests.video.length === 1);
    requests.video[0].resolve();
    await contains("[title='Turn camera off']");
    store.settings.useBlur = true;
    await waitUntil(() => blurredStreams.length > 0);
    await click("[title='Turn camera off']");
    await contains("[title='Turn camera on']");
    expect(store.settings.useBlur).toBe(true);
});

test("Show connecting state on cards", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const channelMemberId = pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: pyEnv["res.partner"].create({ name: "Bob" }),
    });
    const env = await start();
    const network = await makeMockRtcNetwork({ env, channelId });
    const bobRemote = network.makeMockRemote(channelMemberId);
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await contains(".o-discuss-CallParticipantCard[aria-label='Bob']");
    await bobRemote.updateConnectionState("connecting");
    await contains(".o-discuss-CallParticipantCard[aria-label='Bob'] [data-icon='warning']");
    await bobRemote.updateConnectionState("connected");
    await contains("span[data-connection-state='connected']");
});

test("Can see raised hands from other call participants", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const channelMemberId = pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: pyEnv["res.partner"].create({ name: "Bob" }),
    });
    const env = await start();
    const network = await makeMockRtcNetwork({ env, channelId });
    const bobRemote = network.makeMockRemote(channelMemberId);
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await contains(".o-discuss-CallParticipantCard[aria-label='Bob']");
    await bobRemote.updateConnectionState("connected");
    await bobRemote.updateInfo({ isRaisingHand: true });
    await contains(".o-discuss-CallParticipantCard[aria-label='Bob'] [data-icon='back_hand']");
    await contains(".o-discuss-Call-notification:contains('Bob raised their hand')");
});

test("Can see videos from other call participants", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const channelMemberId = pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: pyEnv["res.partner"].create({ name: "Bob" }),
    });
    const env = await start();
    const network = await makeMockRtcNetwork({ env, channelId });
    const bobRemote = network.makeMockRemote(channelMemberId);
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await contains(".o-discuss-CallParticipantCard[aria-label='Bob']");
    await bobRemote.updateConnectionState("connected");
    await bobRemote.updateUpload("screen", createVideoStream().getVideoTracks()[0]);
    await contains(".o-discuss-CallParticipantCard[aria-label='Bob'] video");
});

test("show all participants on other user stops screen share", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const channelMemberId = pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: pyEnv["res.partner"].create({ name: "Streamer" }),
    });
    const env = await start();
    const network = await makeMockRtcNetwork({ env, channelId });
    const streamerRemote = network.makeMockRemote(channelMemberId);
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await streamerRemote.updateConnectionState("connected");
    await contains(".o-discuss-CallParticipantCard-avatar", { count: 2 });
    await streamerRemote.updateUpload("screen", createVideoStream().getVideoTracks()[0]);
    await contains(".o-discuss-CallParticipantCard-avatar", { count: 2 });
    await contains(".o-discuss-CallParticipantCard video");
    await click(".o-discuss-CallParticipantCard[aria-label='Streamer'] video");
    await contains(".o-discuss-CallParticipantCard-avatar");
    await contains(".o-discuss-CallParticipantCard video");
    await streamerRemote.updateUpload("screen", null);
    await contains(".o-discuss-CallParticipantCard-avatar", { count: 2 });
});

test("auto-focus participant video in one-to-one call in chat window", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ channel_type: "chat" });
    pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: serverState.partnerId,
    });
    const channelMemberId = pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: pyEnv["res.partner"].create({ name: "Batman" }),
    });
    setupChatHub({ opened: [channelId] });
    const env = await start();
    const network = await makeMockRtcNetwork({ env, channelId });
    const mockedRemote = network.makeMockRemote(channelMemberId);
    await click("[title='Join Call']");
    await contains(".o-discuss-CallParticipantCard", { count: 2 });
    await mockedRemote.updateConnectionState("connected");
    await mockedRemote.updateUpload("camera", createVideoStream().getVideoTracks()[0]);
    await contains(".o-discuss-CallParticipantCard[aria-label='Batman'] video");
    await contains(".o-discuss-CallParticipantCard");
    await mockedRemote.updateUpload("camera", null);
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]);
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains(".o-mail-Meeting[data-active]");
    await mockedRemote.updateUpload("camera", createVideoStream().getVideoTracks()[0]);
    await contains(".o-discuss-CallParticipantCard[aria-label='Batman'] video");
    await contains(".o-discuss-CallParticipantCard", { count: 2 }); // card does not get focused in meeting view
});

test.tags("focus required");
test("open conversation from call invitation (chat window)", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const [memberId] = pyEnv["discuss.channel.member"].search([["channel_id", "=", channelId]]);
    const rtcSessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: memberId,
        channel_id: channelId,
    });
    pyEnv["discuss.channel.member"].write([memberId], { rtc_inviting_session_id: rtcSessionId });
    await start();
    await contains(".o-discuss-CallInvitation");
    await click(".o-mail-CallInvitation-avatar");
    await contains(".o-mail-ChatWindow .o-mail-Composer.o-focused");
    triggerHotkey("Escape");
    await contains(".o-mail-ChatWindow", { count: 0 });
    await contains(".o-discuss-CallInvitation");
    await click("[title='Join Call']");
    await contains(".o-mail-ChatWindow .o-mail-Composer.o-focused");
});

test("open conversation from call invitation (discuss app)", async () => {
    const pyEnv = await startServer();
    const channelId1 = pyEnv["discuss.channel"].create({ name: "General" });
    const channelId2 = pyEnv["discuss.channel"].create({ name: "Test" });
    const memberId = pyEnv["discuss.channel.member"].search([["channel_id", "=", channelId1]]);
    const rtcSessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId1,
            partner_id: pyEnv["res.partner"].create({ name: "Armstrong" }),
        }),
        channel_id: channelId1,
    });
    pyEnv["discuss.channel.member"].write(memberId, { rtc_inviting_session_id: rtcSessionId });
    await start();
    await openDiscuss(channelId2);
    await contains(".o-mail-DiscussContent-threadName[title='Test']");
    await contains(".o-discuss-CallInvitation");
    await click(".o-mail-CallInvitation-avatar");
    await contains(".o-mail-DiscussContent-threadName[title=General]");
    await click(".o-mail-NotificationItem:has(:text('Test'))");
    await contains(".o-discuss-CallInvitation");
    await click("[title='Join Call']");
    await contains(".o-mail-DiscussContent-threadName[title=General]");
});

test("Meeting chat panel excludes call notifications for 'New Meeting' channels", async () => {
    mockDate("2026-01-01 10:00:00");
    const pyEnv = await startServer();
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(MENU_ACTIVE_IDS.MEETING);
    await click("[title='New Meeting']");
    await click(".o-dropdown-item:text('Start Now')");
    await contains(".o-mail-MeetingReadyBanner");
    await press("escape");
    await contains(".o-mail-Thread:has(:text('Meeting, Jan 1'))");
    const messages = pyEnv["mail.message"].search_read([["message_type", "=", "notification"]]);
    const time = deserializeDateTime(messages.at(-1).date).toLocaleString(
        luxon.DateTime.TIME_SIMPLE,
        { locale: user.lang }
    );
    await contains(`.o-mail-NotificationMessage:text('Mitchell Admin started a call.${time}')`);
    await rtc.enterFullscreen();
    await contains(".o-mail-Meeting");
    await click("[title='Chat']");
    await contains(".o-mail-ActionPanel-header:text('In call messages')");
    await contains(".o-mail-Thread:has(:text('Meeting, Jan 1'))");
    await contains(`.o-mail-NotificationMessage:text('Mitchell Admin started a call.${time}')`, {
        count: 0,
    });
});

test("active call with a recording shows a processing link", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId, channel_role: "owner" }),
        ],
        channel_type: "channel",
        name: "General",
    });
    const messageId = pyEnv["mail.message"].create({
        body: '<div data-oe-type="call" class="o_mail_notification"></div>',
        message_type: "notification",
        model: "discuss.channel",
        res_id: channelId,
    });
    const callHistoryId = pyEnv["discuss.call.history"].create({
        channel_id: channelId,
        has_recording: true,
        start_call_message_id: messageId,
        start_dt: "2026-01-01 10:00:00",
    });
    mockService("action", {
        doAction(action) {
            if (action.res_model !== "discuss.call.history") {
                return super.doAction(...arguments);
            }
            expect(action).toEqual({
                type: "ir.actions.act_window",
                res_model: "discuss.call.history",
                views: [[false, "form"]],
                res_id: callHistoryId,
            });
            expect.step("open recording");
        },
    });
    await start();
    await openDiscuss(channelId);
    await contains(
        ".o-mail-NotificationMessage div:text('A recording is being processed and will be available here.')",
        { count: 1 }
    );
    await click(
        `.o-mail-NotificationMessage a[href='/odoo/discuss.call.history/${callHistoryId}']:text('here')`
    );
    await expect.waitForSteps(["open recording"]);
});

test("shows a presenter bar when screen-sharing in discuss calls and meetings", async () => {
    const pyEnv = await startServer();
    const partnerIds = pyEnv["res.partner"].create([{ name: "Mario" }, { name: "John" }]);
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const memberIds = pyEnv["discuss.channel.member"].create([
        { channel_id: channelId, partner_id: partnerIds[0] },
        { channel_id: channelId, partner_id: partnerIds[1] },
    ]);
    const env = await start();
    const network = await makeMockRtcNetwork({ env, channelId });
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    const remotes = memberIds.map((memberId) => network.makeMockRemote(memberId));
    for (const remote of remotes) {
        await remote.updateConnectionState("connected");
    }
    await click("button[title='Share Screen']");
    rtc.screenAudioTrack = streams.at(-1).getTracks()[0];
    await contains(".o-discuss-CallPresentationBar");
    await contains(".o-discuss-CallPresentationBar-presenterLabel:text('You are presenting')");
    await remotes[0].updateUpload("screen", createVideoStream().getVideoTracks()[0]);
    await contains(
        ".o-discuss-CallPresentationBar-presenterLabel:text('You and Mario are presenting')"
    );
    await contains(
        ".o-discuss-CallPresentationBar-presentationAudioContainer input[role='switch']"
    );
    await remotes[1].updateUpload("screen", createVideoStream().getVideoTracks()[0]);
    await contains(
        ".o-discuss-CallPresentationBar-presenterLabel:text('You, Mario and 1 more are presenting')"
    );
    await click("button[aria-label='Stop presenting']");
    await contains(
        ".o-discuss-CallPresentationBar-presenterLabel:text('Mario and John are presenting')"
    );
    await contains(
        ".o-discuss-CallPresentationBar-presentationAudioContainer input[role='switch']",
        { count: 0 }
    );
    await contains("button[aria-label='Stop presenting']", { count: 0 });
    for (const remote of remotes) {
        await remote.updateUpload("screen", null);
    }
    await contains(".o-discuss-CallPresentationBar", { count: 0 });
});

test("Escape closes meeting UI layers sequentially", async () => {
    /** Escape closes overlay elements → action panel → fullscreen meeting view. */
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains(".o-mail-Meeting");
    await click("[title='Chat']");
    await contains(".o-mail-ActionPanel-header:text('In call messages')");
    await click(".o-mail-DiscussContent-panelContainer [title='Add Emojis']");
    await contains(".o-EmojiPicker");
    triggerHotkey("Escape");
    await contains(".o-EmojiPicker ", { count: 0 });
    await contains(".o-mail-DiscussContent-panelContainer .o-mail-Composer.o-focused");
    triggerHotkey("Escape");
    await contains(".o-mail-ActionPanel-header:text('In call messages')", { count: 0 });
    await contains(".o-mail-Meeting");
    triggerHotkey("Escape");
    await contains(".o-mail-Meeting", { count: 0 });
    await contains(".o-discuss-Call");
});

test("call of another channel starts with its cards while being in a call", async () => {
    const pyEnv = await startServer();
    const [generalId, salesId] = pyEnv["discuss.channel"].create([
        { name: "General" },
        { name: "Sales" },
    ]);
    pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: salesId,
            partner_id: pyEnv["res.partner"].create({ name: "Mario" }),
        }),
        channel_id: salesId,
        is_screen_sharing_on: true,
    });
    await start();
    await openDiscuss(generalId);
    await click("[title='Start Call']");
    await contains(".o-discuss-Call.o-selfInCall");
    await click(".o-mail-NotificationItem:has(:text('Sales'))");
    await contains(
        ".o-discuss-Call:not(.o-selfInCall) .o-discuss-CallParticipantCard[aria-label='Mario']"
    );
    await contains(".o-discuss-Call:not(.o-selfInCall) .o-discuss-Call-mainCards:first-child");
    await contains(".o-discuss-CallPresentationBar", { count: 0 });
});

test("Access to Pinned Messages from Meeting Chat", async () => {
    await start();
    await openDiscuss(MENU_ACTIVE_IDS.MEETING);
    await click("button:text(Meeting)");
    await click(".o-dropdown-item:text('Start Now')");
    await contains(".o-mail-MeetingReadyBanner");
    await click("[title='Chat']");
    await contains(".o-mail-ActionPanel-header:has(:text('In call messages'))");
    await insertText(".o-mail-Meeting .o-mail-Composer-input", "hey");
    await click(".o-mail-Meeting .o-mail-Composer button[title='Send']:enabled");
    await click(".o-mail-Meeting .o-mail-Message [title='Expand']");
    await click(".dropdown-item:text('Pin')");
    await click(".modal-footer button:text('Pin Message')");
    await click(".o-mail-ActionPanel-header button[title='Pinned Messages']");
    await contains(".o-mail-ActionPanel-header:has(:text('Pinned Messages'))");
    await contains(".o-discuss-PinnedMessagesPanel .o-mail-Message:has(:text('hey'))");
});

test("show warning when blur hardware acceleration is not available", async () => {
    const pyEnv = await startServer();
    patchWithCleanup(HTMLCanvasElement.prototype, {
        getContext(type) {
            if (type.includes("webgl")) {
                return false;
            }
            return super.getContext(type);
        },
    });
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("button[title='Turn camera on']");
    await click("button[title='Video Settings']");
    await click(":has(:text(Blur background)) .form-switch");
    await contains(".o-discuss-BlurPerformanceWarning-button");
    expect(".o-discuss-BlurPerformanceWarning-button").toBeVisible();
    await contains(".o-discuss-CallDropdown-content:has(:text('Performance Warning:'))");
    expect(".o-discuss-CallDropdown-content:has(:text('Performance Warning:'))").toBeVisible();
    await click("[title='Dismiss warning']");
    await contains(".o-discuss-BlurPerformanceWarning-button", { count: 0 });
});

test("Adjust view: switching between Tiled and Spotlight changes the meeting grid", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    for (const name of ["Alice", "Bob"]) {
        pyEnv["discuss.channel.rtc.session"].create({
            channel_member_id: pyEnv["discuss.channel.member"].create({
                channel_id: channelId,
                partner_id: pyEnv["res.partner"].create({ name }),
            }),
            channel_id: channelId,
        });
    }
    await start();
    const store = getService("mail.store");
    store.settings.callLayout = "auto";
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains(".o-mail-Meeting");
    // 3 participants with "auto" resolve to tiled: every card is shown in the grid.
    await contains(".o-discuss-Call-mainCards .o-discuss-CallParticipantCard", { count: 3 });
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='change-layout']");
    await click(".o-discuss-ChangeLayoutDialog-option:contains('Spotlight')");
    expect(store.settings.callLayout).toBe("spotlight");
    // Spotlight collapses the grid to a single focused card.
    await contains(".o-discuss-Call-mainCards .o-discuss-CallParticipantCard");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='change-layout']");
    await click(".o-discuss-ChangeLayoutDialog-option:contains('Tiled')");
    expect(store.settings.callLayout).toBe("tiled");
    await contains(".o-discuss-Call-mainCards .o-discuss-CallParticipantCard", { count: 3 });
});

test("Change layout dialog closes when the call is removed by the server", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='change-layout']");
    await contains(".o-discuss-ChangeLayoutDialog");
    // Server ends the call while the dialog is still open: it must close itself, otherwise its
    // layout actions would operate on the now-gone call and crash on the next click.
    pyEnv["discuss.channel.rtc.session"].unlink([rtc.selfSession.id]);
    await contains(".o-discuss-ChangeLayoutDialog", { count: 0 });
});

test("Auto layout switches to the sidebar while someone is presenting", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    const store = getService("mail.store");
    store.settings.callLayout = "auto";
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Share Screen']");
    await contains("video");
    // Sharing makes self the active session, so the controller floats: reveal the overlay.
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains(".o-mail-Meeting");
    // On auto, presenting puts the shared screen in the main window and everyone in the sidebar.
    await contains(".o-discuss-Call-sidebar");
    // Stopping the presentation reverts the auto layout (a lone participant is not a sidebar).
    await click(".o-discuss-CallPresentationBar-container button[aria-label='Stop presenting']");
    await contains(".o-discuss-Call-sidebar", { count: 0 });
});

test("Adjust view: sidebar layout always shows the sidebar, even alone", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    const store = getService("mail.store");
    store.settings.callLayout = "sidebar";
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains(".o-mail-Meeting");
    // Sidebar mode always shows the sidebar column, even with a single participant.
    await contains(".o-discuss-Call-sidebar");
});

test("Auto layout spotlights whoever joins a call, when self was alone in the call", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    const store = getService("mail.store");
    store.settings.callLayout = "auto";
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains(".o-mail-Meeting");
    // Alone, self is the spotlight.
    await contains(
        ".o-discuss-Call-mainCards .o-discuss-CallParticipantCard[aria-label='Mitchell Admin']"
    );
    pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: pyEnv["res.partner"].create({ name: "Bob" }),
        }),
        channel_id: channelId,
    });
    // Whoever joins takes the spotlight over. Without any video, self gets no inset.
    await contains(".o-discuss-Call-mainCards .o-discuss-CallParticipantCard[aria-label='Bob']");
    await contains(".o-discuss-CallParticipantCard[aria-label='Mitchell Admin']", { count: 0 });
});

test("confirm before switching calls", async () => {
    const pyEnv = await startServer();
    const channelIds = pyEnv["discuss.channel"].create([{ name: "channel" }, { name: "channel2" }]);
    await start();
    await openDiscuss(channelIds[0]);
    await click("[title='Start Call']");
    await contains(".o-discuss-CallMenu-channelInfo:text('channel')");
    await click(".o-mail-NotificationItem-name:text('channel2')");
    await contains(".o-mail-AutoresizeInput[title='channel2']");
    await click("[title='Start Call']");
    await contains(
        ".modal:has(:text('Switch to the other call? This will disconnect you from your ongoing call.'))"
    );
    await click(".modal-footer button:text('Cancel')");
    await contains(".modal", { count: 0 });
    await contains(".o-discuss-CallMenu-channelInfo:text('channel')");
    await click("[title='Start Call']");
    await contains(
        ".modal:has(:text('Switch to the other call? This will disconnect you from your ongoing call.'))"
    );
    await click(".modal-footer button:text('Switch')");
    await contains(".o-discuss-CallMenu-channelInfo:text('channel2')");
});

test("meeting ready banner is hidden in chat but shown in channel", async () => {
    mockBrowserFullscreen();
    let meeting;
    patch(Meeting.prototype, {
        setup() {
            super.setup();
            meeting = this;
        },
    });
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Marc Demo" });
    const chatId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(chatId);
    await click("[title='Start Call']");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains(".o-mail-Meeting");
    await waitUntil(() => meeting?.channel?.id === chatId);
    expect(meeting.showInviteBanner).toBe(false);
    await contains(".o-mail-MeetingReadyBanner", { count: 0 });
    await click(".o-mail-Meeting [title='Disconnect']");
    await click(".o-mail-MessagingMenu-tab[data-id='channel']");
    await click(".o-mail-NotificationItem-name:text('General')");
    await click("[title='Start Call']");
    await click(".o-discuss-CallActionList button[title='More']");
    await click("[name='fullscreen']");
    await contains(".o-mail-Meeting");
    await waitUntil(() => meeting?.channel?.id === channelId);
    expect(meeting.showInviteBanner).toBe(true);
    await contains(".o-mail-MeetingReadyBanner button:text('Add Others')");
});

test("remote audio monitors are closed when replaced or when the remote leaves", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const bobSessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: pyEnv["res.partner"].create({ name: "Bob" }),
        }),
        channel_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await contains(".o-discuss-CallParticipantCard[aria-label='Mitchell Admin']");
    await contains(".o-discuss-CallParticipantCard[aria-label='Bob']");
    const getAudioTrack = async () =>
        (await navigator.mediaDevices.getUserMedia({ audio: true })).getAudioTracks()[0];
    const [firstTrack, secondTrack, thirdTrack] = await Promise.all([
        getAudioTrack(),
        getAudioTrack(),
        getAudioTrack(),
    ]);
    const audioContexts = [];
    patch(window, {
        AudioContext: class extends window.AudioContext {
            constructor() {
                super(...arguments);
                audioContexts.push(this);
            }
        },
    });
    const rtc = getService("discuss.rtc");
    const bobSession = getService("mail.store")["discuss.channel.rtc.session"].get(bobSessionId);
    const firstUpdate = rtc.updateStream(bobSession, firstTrack);
    const replacedMonitor = audioContexts.at(-1);
    const secondUpdate = rtc.updateStream(bobSession, secondTrack);
    const currentMonitor = audioContexts.at(-1);
    await Promise.all([firstUpdate, secondUpdate]);
    await waitUntil(() => replacedMonitor.state === "closed");
    expect(currentMonitor.state).toBe("running");
    rtc.updateStream(bobSession, thirdTrack);
    const lateMonitor = audioContexts.at(-1);
    rtc.disconnect(bobSession);
    await waitUntil(() => currentMonitor.state === "closed" && lateMonitor.state === "closed");
});

test("camera turns on without blur when the blur model fails", async () => {
    patchWithCleanup(navigator.mediaDevices, {
        getUserMedia(constraints) {
            if (!constraints.video) {
                return super.getUserMedia(constraints);
            }
            const canvas = document.createElement("canvas");
            const stream = canvas.captureStream();
            canvas.getContext("2d").fillRect(0, 0, 1, 1);
            return stream;
        },
    });
    patchWithCleanup(HTMLVideoElement.prototype, {
        requestVideoFrameCallback(callback) {
            Promise.resolve().then(callback);
        },
    });
    patchWithCleanup(window.SelfieSegmentation.prototype, {
        close() {
            expect.step("blur model closed");
            return super.close();
        },
        async send() {
            throw new Error("Blur model unavailable");
        },
    });
    patchWithCleanup(console, {
        warn: (error) => expect.step(`warn: ${error.message}`),
    });
    localStorage.setItem("mail_user_setting_use_blur", "true");
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("button[title='Turn camera on']");
    await waitFor(".o_notification:has(:text('Background blur could not be loaded'))");
    await waitFor("button[title='Turn camera off']");
    await expect.waitForSteps(["warn: Blur model unavailable", "blur model closed"]);
});

test("meeting chat shows pinned messages button when pinned message is not loaded", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        body: "Pinned message",
        model: "discuss.channel",
        res_id: channelId,
        pinned_at: "2025-10-09 11:15:04",
    });
    let lastMessageId;
    for (let i = 0; i < 40; i++) {
        lastMessageId = pyEnv["mail.message"].create({
            body: `Message ${i}`,
            model: "discuss.channel",
            res_id: channelId,
        });
    }
    // mark all as read so the thread loads the most recent messages
    const [selfMember] = pyEnv["discuss.channel.member"].search_read([
        ["partner_id", "=", serverState.partnerId],
        ["channel_id", "=", channelId],
    ]);
    pyEnv["discuss.channel.member"].write([selfMember.id], {
        new_message_separator: lastMessageId + 1,
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-Message", { count: 30 });
    await contains(".o-mail-Message", { text: "Pinned message", count: 0 });
    await click("[title='Start Video Call']");
    await contains(".o-mail-Meeting.o-fullscreen");
    await click(".o-mail-Meeting button[title='Chat']");
    await contains(".o-mail-Meeting .o-mail-Message", { text: "Message 39" });
    await contains(".o-mail-Meeting .o-mail-Message", { text: "Pinned message", count: 0 });
    await click(".o-mail-ActionPanel-header button[title='Pinned Messages']");
    await contains(".o-discuss-PinnedMessagesPanel .o-mail-Message:has(:text('Pinned message'))");
});

test("no muted by system warning when the microphone records sound", async () => {
    let gain;
    let volume;
    patchWithCleanup(browser.navigator.mediaDevices, {
        getUserMedia() {
            const audioContext = new AudioContext({ sinkId: { type: "none" } });
            after(() => audioContext.close());
            const oscillator = audioContext.createOscillator();
            gain = audioContext.createGain();
            gain.gain.value = 0;
            const destination = audioContext.createMediaStreamDestination();
            oscillator.connect(gain).connect(destination);
            oscillator.start();
            const [track] = destination.stream.getAudioTracks();
            Object.defineProperty(track, "muted", { value: true });
            return destination.stream;
        },
    });
    patchWithCleanup(Rtc.prototype, {
        onMicVolume(micVolume) {
            super.onMicVolume(micVolume);
            volume = micVolume;
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    getService("mail.store").settings.usePushToTalk = true;
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await waitFor("button[aria-label='Mute']");
    await advanceTime(MIC_MUTED_CHECK_DELAY); // debounce of the audio monitor
    await waitUntil(() => volume === 0);
    await advanceTime(MIC_MUTED_CHECK_DELAY);
    await advanceTime(MIC_MUTED_CHECK_DELAY);
    await waitFor(".o_popover:contains('Microphone muted by system')");
    expect("button[aria-label='Mute']:disabled").toHaveCount(1);
    gain.gain.value = 0.5;
    await waitForNone(".o_popover:contains('Microphone muted by system')");
    expect("button[aria-label='Mute']:enabled").toHaveCount(1);
    // really muted while speaking: the last sound does not count
    const rtc = getService("discuss.rtc");
    rtc.micAudioTrack.dispatchEvent(new Event("mute"));
    gain.gain.value = 0;
    await waitUntil(() => volume === 0);
    await advanceTime(MIC_MUTED_CHECK_DELAY);
    await advanceTime(MIC_MUTED_CHECK_DELAY);
    await waitFor(".o_popover:contains('Microphone muted by system')");
});

test("no muted by system warning when listening in a quiet room", async () => {
    let gain;
    let volume;
    patchWithCleanup(browser.navigator.mediaDevices, {
        getUserMedia() {
            const audioContext = new AudioContext({ sinkId: { type: "none" } });
            after(() => audioContext.close());
            const oscillator = audioContext.createOscillator();
            gain = audioContext.createGain();
            gain.gain.value = 0.00005; // about -90 dBFS
            const destination = audioContext.createMediaStreamDestination();
            oscillator.connect(gain).connect(destination);
            oscillator.start();
            const [track] = destination.stream.getAudioTracks();
            Object.defineProperty(track, "muted", { value: true });
            return destination.stream;
        },
    });
    patchWithCleanup(Rtc.prototype, {
        onMicVolume(micVolume) {
            super.onMicVolume(micVolume);
            volume = micVolume;
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await waitFor("button[aria-label='Mute']");
    await advanceTime(MIC_MUTED_CHECK_DELAY); // debounce of the audio monitor
    await waitUntil(() => volume > 0);
    await advanceTime(MIC_MUTED_CHECK_DELAY);
    volume = undefined;
    await waitUntil(() => volume > 0);
    // silent at the end of the check, but not during all of it
    gain.gain.value = 0;
    await waitUntil(() => volume === 0);
    await advanceTime(MIC_MUTED_CHECK_DELAY);
    await animationFrame();
    expect(".o_popover:contains('Microphone muted by system')").toHaveCount(0);
    expect("button[aria-label='Mute']:enabled").toHaveCount(1);
    getService("discuss.rtc").micAudioTrack.dispatchEvent(new Event("mute"));
    await advanceTime(MIC_MUTED_CHECK_DELAY);
    await advanceTime(MIC_MUTED_CHECK_DELAY);
    await waitFor(".o_popover:contains('Microphone muted by system')");
});

test("muted by system warning waits for the volume of the microphone", async () => {
    let volume;
    const monitorReady = Promise.withResolvers();
    patchWithCleanup(browser.navigator.mediaDevices, {
        async getUserMedia() {
            const stream = await super.getUserMedia(...arguments);
            Object.defineProperty(stream.getAudioTracks()[0], "muted", { value: true });
            return stream;
        },
    });
    patchWithCleanup(AudioContext.prototype, {
        async resume() {
            await monitorReady.promise;
            return super.resume();
        },
    });
    patchWithCleanup(Rtc.prototype, {
        onMicVolume(micVolume) {
            super.onMicVolume(micVolume);
            volume = micVolume;
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await waitFor("button[aria-label='Mute']");
    await advanceTime(MIC_MUTED_CHECK_DELAY);
    await advanceTime(MIC_MUTED_CHECK_DELAY);
    await advanceTime(MIC_MUTED_CHECK_DELAY);
    await animationFrame();
    expect(volume).toBe(undefined);
    expect(".o_popover:contains('Microphone muted by system')").toHaveCount(0);
    monitorReady.resolve();
    await waitUntil(() => volume === 0);
    await advanceTime(MIC_MUTED_CHECK_DELAY);
    await advanceTime(MIC_MUTED_CHECK_DELAY);
    await waitFor(".o_popover:contains('Microphone muted by system')");
});

test("leaving a call while its audio monitor loads stops the monitor", async () => {
    let monitoredTrack;
    const monitorRequested = Promise.withResolvers();
    const monitorReady = Promise.withResolvers();
    patchWithCleanup(MediaStreamTrack.prototype, {
        clone() {
            monitoredTrack = super.clone();
            return monitoredTrack;
        },
    });
    patchWithCleanup(AudioContext.prototype, {
        async resume() {
            monitorRequested.resolve();
            await monitorReady.promise;
            return super.resume();
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await monitorRequested.promise;
    await click(".o-discuss-CallActionList button[aria-label='Disconnect']");
    await contains(".o-discuss-Call", { count: 0 });
    expect(monitoredTrack.readyState).toBe("live");
    monitorReady.resolve();
    await waitUntil(() => monitoredTrack.readyState === "ended");
});
