import {
    click,
    contains,
    createVideoStream,
    defineMailModels,
    dragenterFiles,
    dropFiles,
    listenStoreFetch,
    makeMockRtcNetwork,
    mockGetMedia,
    openDiscuss,
    patchUiSize,
    setupChatHub,
    SIZES,
    start,
    startServer,
    triggerEvents,
    triggerHotkey,
    waitStoreFetch,
} from "@mail/../tests/mail_test_helpers";
import { mailDataHelpers } from "@mail/../tests/mock_server/mail_mock_server";
import { DISCUSS_SIDEBAR_COMPACT_LS } from "@mail/core/public_web/discuss_app_model";
import { CallPreview } from "@mail/discuss/call/common/call_preview";
import {
    CROSS_TAB_CLIENT_MESSAGE,
    CROSS_TAB_HOST_MESSAGE,
    CROSS_TAB_INIT_TIMEOUT,
    Rtc,
} from "@mail/discuss/call/common/rtc_service";

import {
    advanceTime,
    after,
    animationFrame,
    beforeEach,
    describe,
    expect,
    freezeTime,
    getFixture,
    hover,
    manuallyDispatchProgrammaticEvent,
    mockSendBeacon,
    mockUserAgent,
    mockWorker,
    press,
    queryAll,
    queryFirst,
    test,
    waitFor,
    waitForNone,
    waitUntil,
} from "@odoo/hoot";
import {
    asyncStep,
    Command,
    mockService,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
    serverState,
    waitForSteps,
} from "@web/../tests/web_test_helpers";
import { browser } from "@web/core/browser/browser";

import { waitNotifications } from "@bus/../tests/bus_test_helpers";
import { isMobileOS } from "@web/core/browser/feature_detection";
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
    await contains(".o-discuss-CallActionList button", { count: 7 });
    await contains("button[aria-label='Unmute'], button[aria-label='Mute']"); // FIXME depends on current browser permission
    await contains("button[aria-label='Voice Settings']");
    await contains(".o-discuss-CallActionList button[aria-label='Turn camera on']");
    await contains("button[aria-label='Video Settings']");
    await contains(".o-discuss-CallActionList button[aria-label='Share Screen']");
    await contains("[title='More']");
    await contains(".o-discuss-CallActionList button[aria-label='Disconnect']");
    await click("[title='More']");
    await contains(".o-dropdown-item", { count: 2 });
    await contains(".o-dropdown-item:contains('Raise Hand')");
    await contains(".o-dropdown-item:contains('Disable speaker autofocus')");
    await contains(".o-discuss-Call-layoutActions button", { count: 2 });
    await contains(".o-discuss-Call-layoutActions button[title='Picture in Picture']");
    await contains(".o-discuss-Call-layoutActions button[title='Fullscreen']");
});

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
    const enterFullScreenSelector = "button[title='Fullscreen']";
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
    await click(".o_menu_systray i[aria-label='Messages']");
    await click(".o-mail-NotificationItem", { text: "General" });
    await contains(".o-mail-ChatWindow");
    await contains(".o-discuss-Call", { count: 0 });
    await click(".o-mail-ChatWindow-header [title='Start Call']");
    await contains(".o-discuss-Call");
    await contains(".o-mail-ChatWindow-header [title='Start Call']", { count: 0 });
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
            asyncStep(`sendBeacon_leave_call:${blobData.params.channel_id}`);
        }
    });

    await click("[title='Start Call']");
    await contains(".o-discuss-Call");
    // simulate page close
    await manuallyDispatchProgrammaticEvent(window, "pagehide");
    await waitForSteps([`sendBeacon_leave_call:${channelId}`]);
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
            asyncStep(`play - ${name}`);
        },
        stop(name) {
            asyncStep(`stop - ${name}`);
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
        new mailDataHelpers.Store(pyEnv["discuss.channel.rtc.session"].browse(sessionId), {
            channel_member_id: { id: memberId },
        })
            .add(pyEnv["discuss.channel.member"].browse(memberId), {
                partner_id: { id: partnerId },
                channel_id: { id: channelId, model: "discuss.channel" },
                rtc_inviting_session_id: { id: sessionId },
            })
            .get_result()
    );
    await contains(".o-discuss-CallInvitation");
    await contains(".o-discuss-CallInvitation button[title='Join Call']");
    await waitForSteps(["play - call-invitation"]);
    // Simulate stop receiving call invitation

    pyEnv["bus.bus"]._sendone(
        partner,
        "mail.record/insert",
        new mailDataHelpers.Store(pyEnv["discuss.channel.member"].browse(memberId), {
            rtc_inviting_session_id: false,
        }).get_result()
    );
    await contains(".o-discuss-CallInvitation", { count: 0 });
    await waitForSteps(["stop - call-invitation"]);
});

test("can share screen", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='More']");
    await click("[title='Share Screen']");
    await contains("video");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("[title='More']");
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
    await click("[title='Stop camera']");
    await contains("video", { count: 0 });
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
    await click("[title='Switch Camera']");
    await contains("video[data-facing-mode='environment']");
});

test("Camera video stream stays in focus when on/off", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-discuss-CallParticipantCard-avatar");
    await click("[title='Turn camera on']");
    await click("[title='Stop camera']");
    await click("[title='Turn camera on']");
    await contains("video[type='camera']:not(.o-inset)");
    // test screen sharing then camera on to check camera aside
    await click("[title='Stop camera']");
    await click("[title='Share Screen']");
    await click("[title='Turn camera on']");
    await contains("video[type='screen']:not(.o-inset)");
    await contains("video[type='camera'].o-inset");
});

test("Create a direct message channel when clicking on start a meeting", async () => {
    const pyEnv = await startServer();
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
    await click("button[title='New Meeting']");
    await contains(".o-mail-DiscussSidebarChannel", { text: "Mitchell Admin" });
    await contains(".o-discuss-Call");
    await contains(".o-mail-Meeting .o-mail-ActionPanel:contains('Invite people')");
});

test("Can share user camera and screen together", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='More']");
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
    await click("[title='More']");
    await click("[title='Share Screen']");
    await click("[title='Turn camera on']");
    await contains("video[type='screen']:not(.o-inset)");
    await click("video[type='camera'].o-inset");
    await contains("video[type='screen'].o-inset");
    await contains("video[type='camera']:not(.o-inset)");
});

test("Inset card removed while being dragged", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const env = await start();
    const rtc = env.services["discuss.rtc"];
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='More']");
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
    await manuallyDispatchProgrammaticEvent(document, "mousemove", { clientX: 10, clientY: 10 });
    await manuallyDispatchProgrammaticEvent(document, "mouseup");
});

test("join/leave sounds are only played on main tab", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const env1 = await start({ asTab: true });
    const env2 = await start({ asTab: true });
    patchWithCleanup(env1.services["mail.sound_effects"], {
        play(name) {
            asyncStep(`tab1 - play - ${name}`);
        },
    });
    patchWithCleanup(env2.services["mail.sound_effects"], {
        play(name) {
            asyncStep(`tab2 - play - ${name}`);
        },
    });
    await openDiscuss(channelId, { target: env1 });
    await openDiscuss(channelId, { target: env2 });
    await click(`${env1.selector} [title='Start Call']`);
    await contains(`${env1.selector} .o-discuss-Call`);
    await contains(`${env2.selector} .o-discuss-Call`);
    await waitForSteps(["tab1 - play - call-join"]);
    await click(`${env1.selector} [title='Disconnect']:not([disabled])`);
    await contains(`${env1.selector} .o-discuss-Call`, { count: 0 });
    await contains(`${env2.selector} .o-discuss-Call`, { count: 0 });
    await waitForSteps(["tab1 - play - call-leave"]);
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
    await click("button", { text: "Chats" });
    await click("button[title='New Meeting']");
    await click(".o-discuss-ChannelInvitation-selectable", { text: "Partner 2" });
    await click("button:not([disabled])", { text: "Invite to Group Chat" });
    await contains(".o-discuss-Call");
    await click("[title='Exit Fullscreen']");
    // dropdown requires an extra delay before click (because handler is registered in useEffect)
    await contains("[title='Open Actions Menu']");
    await click("[title='Open Actions Menu']");
    await click(".o-dropdown-item", { text: "Members" });
    await contains(".o-discuss-ChannelMember", { text: "Partner 2" });
});

test("Dropzones below fullscreen meeting view are disabled", async () => {
    const popoutIframe = document.createElement("iframe");
    const outsideArea = document.createElement("div");
    getFixture().appendChild(outsideArea);
    const popoutWindow = {
        addEventListener: () => {},
        removeEventListener: () => {},
        closed: false,
        get document() {
            const doc = popoutIframe.contentDocument;
            if (!doc) {
                return undefined;
            }
            const originalWrite = doc.write;
            doc.write = (content) => {
                // This avoids duplicating the test script in the popoutWindow
                const sanitizedContent = content.replace(
                    /<script\b[^<]*(?:(?!<\/script>)<[^<]*)*<\/script>/gi,
                    ""
                );
                originalWrite.call(doc, sanitizedContent);
            };
            return doc;
        },
        close: () => {
            popoutWindow.closed = true;
            popoutIframe.remove(
                popoutWindow.document.querySelector(".o-mail-PopoutAttachmentView")
            );
        },
    };
    patchWithCleanup(window, { documentPictureInPicture: false });
    patchWithCleanup(browser, {
        open: () => {
            popoutWindow.closed = false;
            outsideArea.append(popoutIframe);
            return popoutWindow;
        },
    });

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
    await click("button[title='New Meeting']");
    await contains(".o-mail-Meeting.o-fullscreen");
    await click(".o-mail-Meeting button[title='Chat']");
    await contains(".o-mail-Meeting.o-fullscreen .o-mail-ActionPanel .o-mail-Thread");
    const textFile_1 = new File(["hello, world"], "text-1.txt", { type: "text/plain" });
    await dragenterFiles(".o-mail-Meeting.o-fullscreen .o-mail-Thread", [textFile_1]);
    await contains(".o-Dropzone"); // only dropzone in meeting view
    await dropFiles(".o-Dropzone", [textFile_1]);
    await contains(".o-mail-Meeting .o-mail-AttachmentContainer:not(.o-isUploading)");
    // check picture-in-picture still enables dropzone
    await click("button[title='Picture in Picture']");
    await contains(".o-mail-Meeting:not(.o-fullscreen)", { target: popoutIframe.contentDocument });
    const textFile_2 = new File(["hello, world"], "text-2.txt", { type: "text/plain" });
    await dragenterFiles(".o-mail-Discuss .o-mail-Thread", [textFile_1]);
    await contains(".o-Dropzone"); // only dropzone in discuss app
    await dropFiles(".o-Dropzone", [textFile_2]);
    await contains(".o-mail-Discuss .o-mail-AttachmentContainer:not(.o-isUploading)", { count: 2 });
});

test("Systray icon shows latest action", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-CallMenu-buttonContent .fa-microphone");
    await click("[title='Mute']");
    await contains(".o-discuss-CallMenu-buttonContent .fa-microphone-slash");
    await click("[title='Voice Settings']");
    await click(".dropdown-menu button:contains('Deafen')");
    await contains(".o-discuss-CallMenu-buttonContent .fa-deaf");
    await click("[title='Turn camera on']");
    await contains(".o-discuss-CallMenu-buttonContent .fa-video-camera");
    await click("[title='More']");
    await click("[title='Share Screen']");
    await contains(".o-discuss-CallMenu-buttonContent .fa-desktop");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("[title='More']");
    await click(".o-dropdown-item:contains('Raise Hand')");
    await contains(".o-discuss-CallMenu-buttonContent .fa-hand-paper-o");
});

test("Can use Call actions in Call Systray Menu", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-discuss-CallMenu-dropdownMore");
    await contains(".o-dropdown-item", { count: 8 });
    await contains(".o-dropdown-item:has(:text('Mute'))");
    await contains(".o-dropdown-item:has(:text('Deafen'))");
    await contains(".o-dropdown-item:has(:text('Turn camera on'))");
    await contains(".o-dropdown-item:has(:text('Share Screen'))");
    await contains(".o-dropdown-item:has(:text('Raise Hand'))");
    await contains(".o-dropdown-item:has(:text('Picture in Picture'))");
    await contains(".o-dropdown-item:has(:text('Fullscreen'))");
    await contains(".o-dropdown-item:has(:text('Disconnect'))");
});

test("Systray icon keeps track of earlier actions", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await contains(".o-discuss-CallMenu-buttonContent .fa-microphone");
    await click("[title='More']");
    await click("[title='Share Screen']");
    // stack: ["share-screen"]
    await contains(".o-discuss-CallMenu-buttonContent .fa-desktop");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("[title='Turn camera on']");
    // stack: ["video", "share-screen"]
    await contains(".o-discuss-CallMenu-buttonContent .fa-video-camera");
    await click("[title='Mute']");
    // stack: ["mute", "video", "share-screen"]
    await contains(".o-discuss-CallMenu-buttonContent .fa-microphone-slash");
    await click("[title='Unmute']");
    // stack: ["video", "share-screen"]
    await contains(".o-discuss-CallMenu-buttonContent .fa-video-camera");
    await click("[title='Stop camera']");
    // stack: ["share-screen"]
    await contains(".o-discuss-CallMenu-buttonContent .fa-desktop");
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
    await rtc.store.settings.setAudioInputDevice("mockAudioDeviceId");
    await waitUntil(() => rtc.state.micAudioTrack === streams[1]?.getAudioTracks()[0]);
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
    await contains(".o-mail-DiscussSidebar", {
        contains: [
            ".o-mail-DiscussSidebarChannel:contains('General') ~ .o-mail-DiscussSidebarCallParticipants:contains(Mitchell Admin)",
        ],
    });
});

test("Compact sidebar call participants panel closes when the mouse leaves it", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: pyEnv["res.partner"].create({ name: "Alice" }),
        }),
        channel_id: channelId,
    });
    browser.localStorage.setItem(DISCUSS_SIDEBAR_COMPACT_LS, true);
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-DiscussSidebar .o-mail-DiscussSidebarCallParticipants");
    await hover(".o-mail-DiscussSidebar .o-mail-DiscussSidebarCallParticipants");
    await contains(
        ".o-mail-DiscussSidebar-floatingMenu .o-mail-DiscussSidebarCallParticipants-name:text('Alice')"
    );
    await hover(
        ".o-mail-DiscussSidebar-floatingMenu .o-mail-DiscussSidebarCallParticipants-name:text('Alice')"
    );
    await advanceTime(500);
    await contains(
        ".o-mail-DiscussSidebar-floatingMenu .o-mail-DiscussSidebarCallParticipants-name:text('Alice')"
    );
    await hover(".o-mail-DiscussContent");
    await contains(".o-mail-DiscussSidebar-floatingMenu", { count: 0 });
});

test("Sort call participants in side bar by name", async () => {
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
    await click("[title='Expand participants']");
    await contains(".o-mail-DiscussSidebarCallParticipants", {
        contains: [
            ".o-mail-DiscussSidebarCallParticipants-participant:nth-child(1):contains('AAA')",
        ],
    });
    await contains(" .o-mail-DiscussSidebarCallParticipants", {
        contains: [
            ".o-mail-DiscussSidebarCallParticipants-participant:nth-child(2):contains('BBB')",
        ],
    });
    await contains(" .o-mail-DiscussSidebarCallParticipants", {
        contains: [
            ".o-mail-DiscussSidebarCallParticipants-participant:nth-child(3):contains('CCC')",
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
    await contains(".o-mail-DiscussSidebarCallParticipants img", { count: 7 });
    await contains("img[title='Alice']");
    await contains("img[title='Bob']");
    await contains("img[title='Cathy']");
    await contains("img[title='David']");
    await contains(".o-mail-DiscussSidebarCallParticipants span", { text: "+2" });
    await click("[title='Join Call']");
    await contains(".o-mail-DiscussSidebarCallParticipants img", { count: 10 });
    await contains("img[title='Alice']");
    await contains("img[title='Bob']");
    await contains("img[title='Cathy']");
    await contains("img[title='David']");
    await contains("img[title='Eric']");
    await contains("img[title='Frank']");
    await contains("img[title='Mitchell Admin']");
});

test("start call when accepting from push notification", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss("mail.box_inbox");
    await contains(".o-mail-DiscussContent-threadName[title=Inbox]");
    navigator.serviceWorker.dispatchEvent(
        new MessageEvent("message", {
            data: { action: "OPEN_CHANNEL", data: { id: channelId, joinCall: true } },
        })
    );
    await contains(".o-mail-DiscussContent-threadName[title=General]");
    await contains(`.o-discuss-CallParticipantCard[title='${serverState.partnerName}']`);
});

test("Clicking sidebar call participant opens avatar card", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click(".o-mail-DiscussSidebarCallParticipants-participant", { text: "Mitchell Admin" });
    await contains(".o_avatar_card .o_card_user_infos", { text: "Mitchell Admin" });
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
        `.o-discuss-CallParticipantCard[title='${partnerName}'][data-is-context-menu-available]`
    );
    await hover(`.o-discuss-CallParticipantCard[title='${partnerName}']`);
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
    await contains(".o-discuss-Call-mainCards .o-discuss-CallParticipantCard .o-minimized");
});

test("show call participants after stopping camera share", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Turn camera on']");
    await contains("video");
    await click("[title='Stop camera']");
    await contains("video", { count: 0 });
    // when all participant cards are shown they are minimized
    await contains(".o-discuss-Call-mainCards .o-discuss-CallParticipantCard .o-minimized");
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
            asyncStep(`is_muted:${event.data.changes["is_muted"]}`);
        }
    };
    await click("[title='Mute']");
    await waitForSteps(["is_muted:true"]);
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
            asyncStep("leave");
        }
    };
    redirect("?fullscreen=1");
    const env = await start();
    await waitUntil(() => env.services["mail.store"].rtc.isRemote);
    await openDiscuss(channelId);
    await contains(".o-mail-Meeting .o-discuss-Call");
    await waitForSteps([]);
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
    onRpc("/mail/rtc/channel/join_call", () => asyncStep("join_call"));
    const broadcastChannel = new BroadcastChannel("call_sync_state");
    broadcastChannel.onmessage = (event) => {
        if (event.data.type === CROSS_TAB_CLIENT_MESSAGE.INIT) {
            asyncStep("init");
        }
        if (event.data.type === CROSS_TAB_CLIENT_MESSAGE.LEAVE) {
            asyncStep("leave");
        }
    };
    redirect("?fullscreen=1");
    freezeTime();
    const env = await start();
    await waitForSteps(["init"]);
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
    await waitForSteps([]);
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
    onRpc("/mail/rtc/channel/join_call", () => asyncStep("join_call"));
    redirect("?fullscreen=1");
    await start();
    await openDiscuss(channelId);
    await advanceTime(CROSS_TAB_INIT_TIMEOUT);
    await waitForSteps(["join_call"]);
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
    pyEnv["discuss.channel.member"].write(
        pyEnv["discuss.channel.member"].search([
            ["channel_id", "=", invitingChannelId],
            ["partner_id", "=", serverState.partnerId],
        ]),
        { rtc_inviting_session_id: invitingSessionId }
    );
    onRpc("/mail/rtc/channel/leave_call", async (request) => {
        const { params } = await request.json();
        asyncStep(`leave_call:${params.channel_id}`);
    });
    const broadcastChannel = new BroadcastChannel("call_sync_state");
    broadcastChannel.onmessage = (event) => asyncStep(event.data.type);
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
    await waitForSteps([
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
            asyncStep("pip_change");
        }
    };
    broadcastChannel.postMessage({
        type: CROSS_TAB_HOST_MESSAGE.CLOSE,
        hostedSessionId: env.services["mail.store"].rtc.localSession.id,
    });
    broadcastChannel.postMessage({ type: CROSS_TAB_CLIENT_MESSAGE.INIT });
    await waitForSteps(["pip_change"]);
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
    await click(".o-mail-DiscussContent-header button[title='Invite People']");
    await contains(".o-discuss-ChannelInvitation");
    await click(".o-discuss-ChannelInvitation-selectable", { text: "TestPartner" });
    await click(".o-discuss-ChannelInvitation [title='Invite']:enabled");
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
    await click("[title='More']");
    await click("[title='Share Screen']");
    await contains("video");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("button[title='Fullscreen']");
    await contains(".o-discuss-CallInfiniteMirroringWarning");
    await contains(
        ".o-discuss-CallInfiniteMirroringWarning:contains('To avoid the infinite mirror effect, please share a specific window or tab or another monitor.')"
    );
    await contains("button:contains('Stream paused') i.fa-pause-circle-o");
    await hover(queryFirst("button:contains('Stream paused')"));
    await contains("button:contains('Resume stream') i.fa-play-circle-o");
});

test("stream paused on infinite mirror effect leaves other cards clickable and resumes at once", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='More']");
    await click("[title='Share Screen']");
    await contains("video[type='screen']");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("button[title='Fullscreen']");
    await contains("button:contains('Stream paused')");
    await contains(".o-discuss-CallParticipantCard:not(.pe-none) img[alt='Avatar']");
    await hover(queryFirst("button:contains('Stream paused')"));
    await click("button:contains('Resume stream')");
    await animationFrame();
    expect("video[type='screen']").toHaveCount(1);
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
    await contains(".o-discuss-CallParticipantCard[title='Bob'] video");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("[title='More']");
    await click("[title='Share Screen']");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("button[title='Fullscreen']");
    await contains(".o-discuss-CallInfiniteMirroringWarning");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("[title='Show sidebar']");
    await contains(".o-discuss-CallParticipantCard[title='Bob']:not(.pe-none) video");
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
    pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: alfredPartnerId,
        }),
        channel_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await click("button[title='Join Call']");
    await contains(".o-discuss-Call.o-selfInCall");
    await click("button[title='Disconnect'");
    await click("button[title='Join Call']", { text: "Join", contains: [".fa-phone"] });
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
    pyEnv["discuss.channel.rtc.session"].create({
        channel_member_id: pyEnv["discuss.channel.member"].create({
            channel_id: channelId,
            partner_id: alfredPartnerId,
        }),
        channel_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await click("button[title='Join Video Call']");
    await contains(".o-discuss-CallParticipantCard[title='Mitchell Admin'] video");
    await click("button[title='Disconnect']");
    await click("button[title='Join Video Call']", {
        text: "Join",
        contains: [".fa-video-camera"],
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

    const env = await start();
    const rtc = env.services["discuss.rtc"];
    await openDiscuss(channelId);
    await click("[title='Join Call']");
    await click(".o-discuss-CallParticipantCard[title='Alice']");
    await contains(".o-discuss-CallParticipantCard[title='Alice']");
    await contains(".o-discuss-CallParticipantCard[title='Bob']", {
        count: 0,
    });
    rtc.updateSessionInfo({ [bobSessionId]: { isTalking: true } });
    await contains(".o-discuss-CallParticipantCard[title='Bob']");
    rtc.updateSessionInfo({ [aliceSessionId]: { isTalking: true } });
    await contains(".o-discuss-CallParticipantCard[title='Bob']", {
        count: 0,
    });
    await contains(".o-discuss-CallParticipantCard[title='Alice']");
    rtc.updateSessionInfo({ [aliceSessionId]: { isTalking: false } });
    await contains(".o-discuss-CallParticipantCard[title='Bob']");
    await click("[title='More']");
    await click(".o-dropdown-item:contains('Disable speaker autofocus')");
    await contains(".o-dropdown-item", { count: 0 });
    await click("[title='More']");
    await contains(".o-dropdown-item:contains('Autofocus speaker')");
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
    const env = await start();
    const rtc = env.services["discuss.rtc"];
    rtc.microphonePermission = "denied";
    rtc.cameraPermission = "denied";
    await openDiscuss(channelId);
    await click("button[title='New Meeting']");
    await contains("button[title='Stop camera']");
    await contains("button[title='Stop camera'].o-tag-DANGER");
    await contains("button[title='Stop camera'].o-tag-WARNING_BADGE");
    await contains(".o-mail-Meeting.o-fullscreen"); // wait for startMeeting (incl. enterFullscreen) to fully settle
    await click(".o-mail-DiscussSidebarChannel:text('General')");
    await click("[title='Join Call']");
    await contains("button[title='Turn camera on']");
    await contains("button[title='Turn camera on'].o-tag-DANGER", { count: 0 });
    await contains("button[title='Turn camera on'].o-tag-WARNING_BADGE", { count: 0 });
    await click("button[title='Disconnect']");
    await waitNotifications(["discuss.channel.rtc.session/ended"]);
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
    await contains(".o-discuss-CallParticipantCard[title='Alfred']");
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
    await contains(".o-discuss-CallParticipantCard[title='Awesome Partner']");
    await contains(
        ".o-discuss-CallParticipantCard[title='Awesome Partner'][data-is-context-menu-available]",
        { count: 0 }
    );
    await click("[title='Join Call']");
    await contains(
        ".o-discuss-CallParticipantCard[title='Awesome Partner'][data-is-context-menu-available]"
    );
    await hover(".o-discuss-CallParticipantCard[title='Awesome Partner']");
    await click(
        ".o-discuss-CallParticipantCard[title='Awesome Partner'] .o-discuss-CallParticipantCard-contextButton"
    );
    await contains(".o-discuss-CallContextMenu");
});

test("all streams are properly closed when abruptly disconnected", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const env = await start();
    const rtc = env.services["discuss.rtc"];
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
    await contains(".o-mail-DiscussSidebarCallParticipants-status:contains('LIVE')");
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
    await click("[title='Stop camera']");
    await contains(".o-discuss-CallParticipantCard video", { count: 0 });
    await click("[title='Turn camera on']");
    await contains(".o-discuss-CallParticipantCard video");
    const cameraStream2 = streams.at(-1);
    expect(cameraStream1.getTracks()[0].readyState).toBe("ended");
    expect(cameraStream2.getTracks()[0].readyState).toBe("live");
    await click("[title='Stop camera']");
    await contains(".o-discuss-CallParticipantCard video", { count: 0 });
    await click("[title='Share Screen']");
    await contains(".o-discuss-CallParticipantCard video");
    await contains(".o-mail-DiscussSidebarCallParticipants-status:contains('LIVE')");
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
    await click("[title='More']");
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
    await click("[title='More']");
    await click("[title='Share Screen']");
    await contains("video");
    await triggerEvents(".o-discuss-Call-mainCards", ["mousemove"]); // show overlay
    await click("[title='More']");
    await click("[title='Stop Sharing Screen']");
    expect(rtc.state.audioTrack).toBe(rtc.state.micAudioTrack);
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
    await click("[title='More']");
    await click("[title='Share Screen']");
    await contains("video");
    rtc.state.micAudioTrack.dispatchEvent(new Event("ended"));
    await waitUntil(() => rtc.state.audioTrack === screenAudioTracks[0]);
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
    await contains("[title='Stop camera']");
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
    await contains("[title='Stop camera']");
    requests.video[0].reject(new Error("camera unavailable"));
    await animationFrame();
    await contains("[title='Stop camera']");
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
    store.settings.setUseBlur(true);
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
    await contains("[title='Stop camera']");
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
    env.services["mail.store"].settings.setUseBlur(true);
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
    await contains("[title='Stop camera']");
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
    await contains("[title='Stop camera']");
    env.services["mail.store"].settings.setCameraInputDevice("other-camera");
    await waitUntil(() => requests.video.length === 2);
    await click("[title='Stop camera']");
    requests.video[1].resolve();
    await waitUntil(() => requests.video[1].stream.getVideoTracks()[0].readyState === "ended");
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
    store.settings.setUseBlur(true);
    await mountWithCleanup(CallPreview);
    await click("[title='Turn camera on']");
    await waitUntil(() => requests.video.length === 1);
    requests.video[0].resolve();
    await waitUntil(() => blurredStreams.length === 1);
    await click("[title='Stop camera']");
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
    await contains(".o-discuss-CallParticipantCard[title='Bob']");
    await bobRemote.updateConnectionState("connecting");
    await contains(".o-discuss-CallParticipantCard[title='Bob'] .fa-exclamation-triangle");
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
    await contains(".o-discuss-CallParticipantCard[title='Bob']");
    await bobRemote.updateConnectionState("connected");
    await bobRemote.updateInfo({ isRaisingHand: true });
    await contains(".o-discuss-CallParticipantCard[title='Bob'] .fa-hand-paper-o");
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
    await contains(".o-discuss-CallParticipantCard[title='Bob']");
    await bobRemote.updateConnectionState("connected");
    await bobRemote.updateUpload("screen", createVideoStream().getVideoTracks()[0]);
    await contains(".o-discuss-CallParticipantCard[title='Bob'] video");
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
    await click(".o-discuss-CallParticipantCard[title='Streamer'] video");
    await contains(".o-discuss-CallParticipantCard-avatar");
    await contains(".o-discuss-CallParticipantCard video");
    await streamerRemote.updateUpload("screen", null);
    await contains(".o-discuss-CallParticipantCard-avatar", { count: 2 });
});

test("discuss sidebar call participant shows appropriate status icon", async () => {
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
        ".o-mail-DiscussSidebarCallParticipants:contains('Mitchell Admin') .fa-microphone-slash"
    );
    await contains("button[title='Unmute']");
    await click("button[title='Voice Settings']");
    await click(".dropdown-menu button:contains('Deafen')");
    await contains(".o-mail-DiscussSidebarCallParticipants:contains('Mitchell Admin') .fa-deaf");
    await contains(
        ".o-mail-DiscussSidebarCallParticipants:contains('Mitchell Admin') .fa-microphone-slash",
        { count: 0 }
    );
    await click("button[title='Undeafen']");
    await contains(".o-mail-DiscussSidebarCallParticipants:contains('Mitchell Admin') .fa-deaf", {
        count: 0,
    });
    await bobRemote.updateInfo({ is_muted: true });
    await contains(".o-mail-DiscussSidebarCallParticipants:contains('bob') .fa-microphone-slash");
    await bobRemote.updateInfo({ is_deaf: true });
    await contains(".o-mail-DiscussSidebarCallParticipants:contains('bob') .fa-deaf");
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
    await contains(".o-discuss-CallParticipantCard[title='Batman'] video");
    await contains(".o-discuss-CallParticipantCard");
    await mockedRemote.updateUpload("camera", null);
    await click(".o-discuss-CallParticipantCard[title='Batman']");
    await click("[title='Fullscreen']");
    await contains(".o-mail-Meeting");
    await mockedRemote.updateUpload("camera", createVideoStream().getVideoTracks()[0]);
    await contains(".o-discuss-CallParticipantCard[title='Batman'] video");
    await contains(".o-discuss-CallParticipantCard", { count: 2 }); // card does not get focused in meeting view
});

test("show pulse effect on fullscreen mode only when another participant's camera is on", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const aliceMemberId = pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: pyEnv["res.partner"].create({ name: "Alice" }),
    });
    setupChatHub({ opened: [channelId] });
    const env = await start();
    const network = await makeMockRtcNetwork({ env, channelId });
    const aliceRemote = network.makeMockRemote(aliceMemberId);
    await click("[title='Join Call']");
    await aliceRemote.updateConnectionState("connected");
    await contains(".o-discuss-Call");
    await aliceRemote.updateInfo({ is_camera_on: true });
    await contains(".o-discuss-CallActionList-pulse[title='Fullscreen']");
    await aliceRemote.updateInfo({ is_camera_on: false });
    await contains(".o-discuss-CallActionList-pulse[title='Fullscreen']", { count: 0 });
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
    await contains(".o-discuss-CallInvitation");
    await click(".o-mail-CallInvitation-avatar");
    await contains(".o-mail-DiscussContent-threadName[title=General]");
    await click(".o-mail-DiscussSidebarChannel:text('Test')");
    await contains(".o-discuss-CallInvitation");
    await click("[title='Join Call']");
    await contains(".o-mail-DiscussContent-threadName[title=General]");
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

test("outdated voice activation setups release the microphone", async () => {
    patchWithCleanup(window.AudioWorklet.prototype, { addModule: () => new Promise(() => {}) });
    const micClones = [];
    patchWithCleanup(MediaStreamTrack.prototype, {
        clone() {
            const track = super.clone();
            micClones.push(track);
            return track;
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const env = await start();
    const rtc = env.services["discuss.rtc"];
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await waitUntil(() => micClones.length === 1);
    rtc.linkVoiceActivation();
    await waitUntil(() => micClones.length === 2);
    expect(micClones[0].readyState).toBe("ended");
    expect(micClones[1].readyState).toBe("live");
    await click("[title='Disconnect']");
    await contains(".o-discuss-Call", { count: 0 });
    expect(micClones[1].readyState).toBe("ended");
});

test("camera turns on without blur when the blur model fails", async () => {
    patchWithCleanup(browser.navigator.mediaDevices, {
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
    mockWorker((worker) => {
        const workerSide = worker._messageChannel.port2;
        workerSide.addEventListener("message", ({ data }) => {
            if (worker.url.endsWith("tick_worker.js") && data.command === "start") {
                workerSide.postMessage({ command: "tick" });
            }
        });
    });
    patchWithCleanup(window.SelfieSegmentation.prototype, {
        close() {
            asyncStep("blur model closed");
            return super.close();
        },
        async send() {
            throw new Error("Blur model unavailable");
        },
    });
    patchWithCleanup(console, {
        warn: (error) => asyncStep(`warn: ${error.message}`),
    });
    localStorage.setItem("mail_user_setting_use_blur", "true");
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("button[title='Turn camera on']");
    await waitFor(".o_notification:has(:text('Background blur could not be loaded'))");
    await waitFor("button[title='Stop camera']");
    await expect.waitForSteps(["warn: Blur model unavailable", "blur model closed"]);
});

test("another member leaving a call before we join removes their card when logRtc is enabled", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Bob" });
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const memberId = pyEnv["discuss.channel.member"].create({
        channel_id: channelId,
        partner_id: partnerId,
    });
    const rtcSessionId = pyEnv["discuss.channel.rtc.session"].create({
        channel_id: channelId,
        channel_member_id: memberId,
    });
    pyEnv["discuss.channel"].write([channelId], {
        rtc_session_ids: [rtcSessionId],
    });

    const env = await start();
    env.services["discuss.rtc"].store.settings.logRtc = true;
    await openDiscuss(channelId);
    await contains(".o-discuss-CallParticipantCard");

    pyEnv["bus.bus"]._sendone(
        pyEnv["discuss.channel"].search_read([["id", "=", channelId]])[0],
        "mail.record/insert",
        {
            "discuss.channel": [
                {
                    id: channelId,
                    rtc_session_ids: [["DELETE", rtcSessionId]],
                },
            ],
        }
    );

    await contains(".o-discuss-CallParticipantCard", { count: 0 });
});

test("iOS: call video is created with document.createElement", async () => {
    mockUserAgent("ios");
    const createdVideos = new Set();
    patchWithCleanup(document, {
        createElement(tagName, options) {
            const el = super.createElement(tagName, options);
            if (el instanceof HTMLVideoElement) {
                createdVideos.add(el);
            }
            return el;
        },
    });
    function expectSingleDocumentVideo() {
        const videos = queryAll("video");
        expect(videos).toHaveLength(1);
        expect(createdVideos.has(videos[0])).toBe(true);
    }
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await click("[title='Start Call']");
    await click("[title='Turn camera on']");
    await waitFor("video[type='camera']:count(1)");
    expectSingleDocumentVideo();
    await click("[title='Stop camera']");
    await waitForNone("video");
    await click("[title='Turn camera on']");
    await waitFor("video[type='camera']:count(1)");
    expectSingleDocumentVideo();
});
