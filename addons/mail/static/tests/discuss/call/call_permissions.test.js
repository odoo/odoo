import {
    createAudioStream,
    createVideoStream,
    defineMailModels,
    focus,
    MENU_ACTIVE_IDS,
    mockGetMedia,
    mockMediaCaptureElements,
    mockPermissionsPrompt,
    openDiscuss,
    start,
    startServer,
    triggerHotkey,
} from "@mail/../tests/mail_test_helpers";
import { contains, getService } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

import { describe, expect, test, waitFor, waitForNone } from "@odoo/hoot";

describe.current.tags("desktop");
defineMailModels();

test("Starting a video call asks for permissions", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    mockGetMedia();
    mockPermissionsPrompt();
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await contains("[title='Start Video Call']:count(1)").click();
    await waitFor(".modal[role='dialog']:count(1)");
    rtc.cameraPermission = "granted";
    await contains(".modal-footer button:text('Use camera'):count(1)").click();
    await waitFor(".o-discuss-CallActionList button[title='Turn camera off']:count(1)");
});

test("Starting a meeting asks for microphone permission", async () => {
    await startServer();
    mockGetMedia();
    mockPermissionsPrompt();
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(MENU_ACTIVE_IDS.MEETING);
    await contains("[title='New Meeting']:count(1)").click();
    await contains(".o-dropdown-item:text('Start Now'):count(1)").click();
    await waitFor(".modal-footer button:count(2)");
    await waitFor(".modal-footer button:text('Use microphone and camera'):count(1)");
    await waitFor(".modal-footer button:text('Use microphone'):count(1)");
    rtc.microphonePermission = "granted";
    await contains(".modal-footer button:text('Use microphone'):count(1)").click();
    await waitFor(".o-discuss-CallActionList button[title='Mute']:count(1)");
    await waitFor(".o-discuss-CallActionList button[title='Turn camera on']:count(1)");
});

test("Starting a meeting with camera granted asks for microphone permission", async () => {
    await startServer();
    mockGetMedia();
    mockPermissionsPrompt();
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(MENU_ACTIVE_IDS.MEETING);
    rtc.cameraPermission = "granted";
    await contains("[title='New Meeting']:count(1)").click();
    await contains(".o-dropdown-item:text('Start Now'):count(1)").click();
    await waitFor(".o-discuss-CallActionList button[title='Turn camera off']:count(1)");
    await waitFor(".modal-footer button:count(1)");
    await waitFor(".modal-footer button:text('Use microphone'):count(1)");
});

test("Starting a meeting with microphone granted asks for camera permission", async () => {
    await startServer();
    mockGetMedia();
    mockPermissionsPrompt();
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(MENU_ACTIVE_IDS.MEETING);
    rtc.microphonePermission = "granted";
    await contains("[title='New Meeting']:count(1)").click();
    await contains(".o-dropdown-item:text('Start Now'):count(1)").click();
    await waitFor(".modal-footer button:count(1)");
    await waitFor(".modal-footer button:text('Use camera'):count(1)");
});

test("Turning on the microphone asks for permissions", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    mockGetMedia();
    mockPermissionsPrompt();
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await contains("[title='Start Call']:count(1)").click();
    await waitFor(".o-discuss-CallActionList button[title='Turn camera on']:count(1)");
    await contains(".o-discuss-CallActionList button[title='Unmute']:count(1)").click();
    await waitFor(".modal[role='dialog']:count(1)");
    rtc.microphonePermission = "granted";
    await contains(".modal-footer button:text('Use microphone'):count(1)").click();
    await waitFor(".o-discuss-CallActionList button[title='Mute']:count(1)");
    await waitFor(".o-discuss-CallActionList button[title='Turn camera on']:count(1)");
});

test("Turning on the camera asks for permissions", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    mockGetMedia();
    mockPermissionsPrompt();
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await contains("[title='Start Call']:count(1)").click();
    await contains(".o-discuss-CallActionList button[title='Turn camera on']:count(1)").click();
    await waitFor(".modal[role='dialog']:count(1)");
    rtc.cameraPermission = "granted";
    await contains(".modal-footer button:text('Use camera'):count(1)").click();
    await waitFor(".o-discuss-CallActionList button[title='Turn camera off']:count(1)");
});

test("Turn on both microphone and camera from permission dialog", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    mockGetMedia();
    mockPermissionsPrompt();
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await contains("[title='Start Call']:count(1)").click();
    await contains(".o-discuss-CallActionList button[title='Turn camera on']:count(1)").click();
    await waitFor(".modal[role='dialog']:count(1)");
    rtc.microphonePermission = "granted";
    rtc.cameraPermission = "granted";
    await contains(".modal-footer button:text('Use microphone and camera'):count(1)").click();
    await waitFor(".o-discuss-CallActionList button[title='Turn camera off']:count(1)");
    await waitFor(".o-discuss-CallActionList button[title='Mute']:count(1)");
});

test("Combined mic+camera button only shown when both permissions not granted", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    mockGetMedia();
    mockPermissionsPrompt();
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await contains("[title='Start Call']:count(1)").click();
    await contains(".o-discuss-CallActionList button[title='Turn camera on']:count(1)").click();
    await waitFor(".modal-footer button:count(2)");
    await waitFor(".modal-footer button:text('Use microphone and camera'):count(1)");
    await waitFor(".modal-footer button:text('Use camera'):count(1)");
    rtc.cameraPermission = "granted";
    await contains(".modal-footer button:text('Use camera'):count(1)").click();
    await contains(".o-discuss-CallActionList button[title='Unmute']:count(1)").click();
    await waitFor(".modal-footer button:count(1)");
    await waitFor(".modal-footer button:text('Use microphone'):count(1)");
});

test("Microphone permission warning is hidden while the permission dialog is open", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    mockGetMedia();
    mockPermissionsPrompt();
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await contains("[title='Start Call']:count(1)").click();
    await waitFor(".o_popover:text('No microphone permissions'):count(1)");
    await contains(".o-discuss-CallActionList button[title='Turn camera on']:count(1)").click();
    await waitFor(".modal:has(:text('Do you want people to see you in the meeting?')):count(1)");
    await waitForNone(".o_popover");
    // leaving the call closes the permission dialog, the warning comes back in the next call
    await contains(".o-discuss-CallActionList button[aria-label='Disconnect']:count(1)").click();
    await waitForNone(".modal");
    await contains("[title='Start Call']:count(1)").click();
    await waitFor(".o_popover:text('No microphone permissions'):count(1)");
    // dismissing the dialog without granting the permission brings the warning back
    await contains(".o-discuss-CallActionList button[title='Turn camera on']:count(1)").click();
    await waitFor(".modal:has(:text('Do you want people to see you in the meeting?')):count(1)");
    await waitForNone(".o_popover");
    await contains(".modal .btn-close:count(1)").click();
    await waitForNone(".modal");
    await waitFor(".o_popover:text('No microphone permissions'):count(1)");
    // granting the permissions from the dialog leaves no warning behind
    await contains(".o-discuss-CallActionList button[title='Turn camera on']:count(1)").click();
    await waitFor(".modal:has(:text('Do you want people to see you in the meeting?')):count(1)");
    rtc.cameraPermission = "granted";
    rtc.microphonePermission = "granted";
    await contains(".modal-footer button:text('Use microphone and camera'):count(1)").click();
    await waitFor(".o-discuss-CallActionList button[title='Turn camera off']:count(1)");
    await waitForNone(".o_popover");
});

test("Floating call controls stay visible until the microphone warning is dismissed", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    mockGetMedia();
    mockPermissionsPrompt();
    await start();
    await openDiscuss(channelId);
    await contains("[title='Start Call']:count(1)").click();
    await contains(".o-discuss-CallActionList button[title='Share Screen']:count(1)").click();
    await waitFor(".o-discuss-Call-overlay.o-isFloating:count(1)");
    await waitFor(".o_popover:text('No microphone permissions'):count(1)");
    await contains(".o-mail-Composer").hover();
    expect(".o-discuss-Call-overlay.o-isFloating").toHaveCount(1);
    await contains(".o_popover [title='Dismiss warning']:count(1)").click();
    await waitForNone(".o-discuss-Call-overlay");
});

test("Floating call controls do not stay visible for the microphone warning while deafened", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    mockGetMedia();
    mockPermissionsPrompt();
    await start();
    await openDiscuss(channelId);
    await contains("[title='Start Call']:count(1)").click();
    await contains(".o-discuss-CallActionList button[title='Share Screen']:count(1)").click();
    await waitFor(".o-discuss-Call-overlay.o-isFloating:count(1)");
    await waitFor(".o_popover:text('No microphone permissions'):count(1)");
    triggerHotkey("shift+d");
    await waitFor(".o-discuss-CallActionList button[title='Undeafen']:count(1)");
    await waitForNone(".o_popover");
    await contains(".o-mail-Composer").hover();
    await waitForNone(".o-discuss-Call-overlay");
    triggerHotkey("shift+d");
    await waitFor(".o-discuss-Call-overlay.o-isFloating:count(1)");
    await waitFor(".o_popover:text('No microphone permissions'):count(1)");
});

test("Pressing Escape key on voice & video wizard does not trigger permission dialog", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    mockGetMedia();
    mockPermissionsPrompt();
    const env = await start();
    const rtc = env.services["discuss.rtc"];
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer.o-focused:count(1)");
    await contains("[title='Start Call']:count(1)").click();
    await contains(
        ".o-discuss-CallActionList button[aria-label='Voice Settings']:count(1)"
    ).click();
    await waitFor(".o-mail-DeviceSelect-button[data-kind='audioinput']:count(1)");
    rtc.microphonePermission = "denied";
    rtc.cameraPermission = "denied";
    await focus(".o-mail-DeviceSelect-button[data-kind='audioinput']");
    triggerHotkey("Enter");
    await waitFor(".o-discuss-CallPermissionDeniedDialog:count(1)");
    await waitFor(".o-mail-DeviceSelect-button[data-kind='audioinput']:count(1)");
    await contains(".o-discuss-CallPermissionDeniedDialog .btn-close:count(1)").click();
    await waitForNone(".o-discuss-CallPermissionDeniedDialog");
    await waitFor(".o-mail-DeviceSelect-button[data-kind='audioinput']:count(1)");
    triggerHotkey("Tab");
    await waitForNone(".o-discuss-CallPermissionDeniedDialog");
    await waitFor(".o-mail-DeviceSelect-button[data-kind='audioinput']:count(1)");
    triggerHotkey("Escape");
    await waitForNone(".o-mail-DeviceSelect-button[data-kind='audioinput']");
    await waitForNone(".o-discuss-CallPermissionDeniedDialog");
});

test("Uses <usermedia> to enable microphone and camera", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    mockGetMedia();
    mockPermissionsPrompt();
    const mediaCapture = mockMediaCaptureElements();
    mediaCapture.setSupported("usermedia");
    await start();
    await openDiscuss(channelId);
    await contains("[title='Start Call']:count(1)").click();
    await contains(".o-discuss-CallActionList button[title='Turn camera on']:count(1)").click();
    const userMediaElement = await waitFor(".modal-footer usermedia:count(1)");
    const audioTrack = createAudioStream().getAudioTracks()[0];
    const videoTrack = createVideoStream().getVideoTracks()[0];
    mediaCapture.dispatchMedia(userMediaElement, new MediaStream([audioTrack, videoTrack]));
    expect(audioTrack.readyState).toBe("ended");
    expect(videoTrack.readyState).toBe("ended");
    await waitForNone(".modal");
    await waitFor(".o-discuss-CallActionList button[title='Mute']:count(1)");
    await waitFor(".o-discuss-CallActionList button[title='Turn camera off']:count(1)");
});

test("Uses <microphone> to enable microphone", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    mockGetMedia();
    mockPermissionsPrompt();
    const mediaCapture = mockMediaCaptureElements();
    mediaCapture.setSupported("microphone");
    await start();
    const rtc = getService("discuss.rtc");
    rtc.microphonePermission = "denied";
    await openDiscuss(channelId);
    await contains("[title='Start Call']:count(1)").click();
    await contains(".o-discuss-CallActionList button[title='Unmute']:count(1)").click();
    const microphoneElement = await waitFor(".modal-footer microphone:count(1)");
    const audioTrack = createAudioStream().getAudioTracks()[0];
    mediaCapture.dispatchMedia(microphoneElement, audioTrack);
    expect(audioTrack.readyState).toBe("ended");
    await waitForNone(".modal");
    await waitFor(".o-discuss-CallActionList button[title='Mute']:count(1)");
});

test("Falls back to asking permission when the media capture element fails", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    mockGetMedia();
    mockPermissionsPrompt();
    const mediaCapture = mockMediaCaptureElements();
    mediaCapture.setSupported("microphone");
    await start();
    await openDiscuss(channelId);
    await contains("[title='Start Call']:count(1)").click();
    await contains(".o-discuss-CallActionList button[title='Unmute']:count(1)").click();
    const microphoneElement = await waitFor(".modal-footer microphone:count(1)");
    patch(navigator.mediaDevices, {
        async getUserMedia(constraints) {
            expect.step("getUserMedia");
            expect(constraints.audio).toBeOfType("object");
            expect(constraints.video).toBe(false);
            throw new DOMException("Permission denied", "NotAllowedError");
        },
    });
    microphoneElement.dispatchEvent(new Event("error"));
    await expect.waitForSteps(["getUserMedia"]);
    await waitFor(".o-discuss-CallPermissionDeniedDialog:count(1)");
    await waitForNone(".modal-footer microphone");
});
