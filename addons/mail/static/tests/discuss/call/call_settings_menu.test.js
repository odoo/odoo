import {
    contains as mailContains,
    defineMailModels,
    editInput,
    mockGetMedia,
    openDiscuss,
    patchUiSize,
    SIZES,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { CallSettings } from "@mail/discuss/call/common/call_settings";
import { PTT_RELEASE_DURATION } from "@mail/discuss/call/common/rtc_service";
import { parseRawValue, toRawValue } from "@mail/utils/common/local_storage";
import { Settings } from "@mail/core/common/settings_model";
import { makeRecordFieldLocalId } from "@mail/model/misc";
import {
    advanceTime,
    describe,
    expect,
    freezeTime,
    keyDown,
    keyUp,
    mockDate,
    press,
    test,
    waitFor,
    waitForNone,
    waitUntil,
} from "@odoo/hoot";
import { contains, getService, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

import { isBrowserChrome } from "@web/core/browser/feature_detection";

describe.current.tags("desktop");
defineMailModels();

test("Device selectors match a selected device by ID and kind", async () => {
    patch(window.navigator.mediaDevices, {
        enumerateDevices: async () => [
            {
                deviceId: "default",
                kind: "audioinput",
                label: "Default headset microphone",
            },
            {
                deviceId: "default",
                kind: "audiooutput",
                label: "Default headset speakers",
            },
        ],
    });
    const env = await start();
    const store = env.services["mail.store"];
    store.settings.audioInputDeviceId = "default";
    store.settings.audioOutputDeviceId = "default";
    store.rtc.microphonePermission = "granted";

    await mountWithCleanup(CallSettings, {
        env,
        props: { withActionPanel: false },
    });

    // Browsers can use the same "default" device ID for the input and output
    // endpoints. When settings are reopened, the selected label must therefore
    // also be matched by kind, or the speaker selector displays the microphone
    // endpoint listed first by enumerateDevices().
    await mailContains(".o-mail-DeviceSelect-button[data-kind='audioinput']", {
        text: "Default headset microphone",
    });
    await mailContains(".o-mail-DeviceSelect-button[data-kind='audiooutput']", {
        text: "Default headset speakers",
    });
});

test("Renders the call settings", async () => {
    patch(window.navigator.mediaDevices, {
        enumerateDevices: () => {
            const deviceList = [
                {
                    deviceId: "mockAudioDeviceId",
                    kind: "audioinput",
                    label: "mockAudioDeviceLabel",
                },
                {
                    deviceId: "mockVideoDeviceId",
                    kind: "videoinput",
                    label: "mockVideoDeviceLabel",
                },
            ];
            if (isBrowserChrome()) {
                deviceList.push({
                    deviceId: "default",
                    kind: "audioinput",
                    label: "Default",
                });
            }
            return Promise.resolve(deviceList);
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    patchUiSize({ size: SIZES.SM });
    await start();
    const rtc = getService("discuss.rtc");
    await openDiscuss(channelId);
    await contains("[title='Open Actions Menu']:count(1)").click();
    await contains(".o-dropdown-item:text('Voice & Video Settings'):count(1)").click();
    await waitFor(".o-discuss-CallSettings:count(1)");
    await waitFor("div[aria-label='Microphone']:count(1)");
    await waitFor("div[aria-label='Speakers']:count(1)");
    await waitFor("button[aria-label='Test microphone']:text('Test'):count(1)");
    await waitFor("button[aria-label='Test speakers']:text('Test'):count(1)");
    await waitFor(".o-mail-DeviceSelect-button:has(:text('Click to activate')):count(2)");
    rtc.microphonePermission = "granted";
    const browserDefaultLabel = isBrowserChrome() ? "Default" : "Browser Default";
    await contains(
        ".o-mail-DeviceSelect-button[data-kind='audioinput']:has(:text('Default')):count(1)"
    ).click();
    await waitFor(".o-dropdown-item:text('mockAudioDeviceLabel'):count(1)");
    await waitFor(`.o-dropdown-item:text(${browserDefaultLabel}):count(1)`);
    await waitFor("button[aria-pressed='true']:text('Voice activation'):count(1)");
    await waitFor("button[aria-pressed='false']:text('Push-to-talk'):count(1)");
    await waitFor("input[title='Voice detection sensitivity']:count(1)");
    await contains("button[title='Video']:count(1)").click();
    await waitFor("div[aria-label='Camera']:count(1)");
    await waitFor(".o-mail-DeviceSelect-button:has(:text('Click to activate')):count(1)");
    rtc.cameraPermission = "granted";
    await contains(
        ".o-mail-DeviceSelect-button[data-kind='videoinput']:has(:text('Default')):count(1)"
    ).click();
    await waitFor(".o-dropdown-item:text('mockVideoDeviceLabel'):count(1)");
    await waitFor(`.o-dropdown-item:text(${browserDefaultLabel}):count(1)`);
    await waitFor("label span:text('Auto-focus speaker'):count(1)");
    await waitFor("label span:text('Blur video background'):count(1)");
});

test("activate push to talk", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await contains("[title='Open Actions Menu']:count(1)").click();
    await contains(".o-dropdown-item:text('Voice & Video Settings'):count(1)").click();
    await waitFor("input[title='Voice detection sensitivity']:count(1)");
    await contains(".o-discuss-CallSettings-voiceModeButton:text('Push-to-talk'):count(1)").click();
    await waitFor("input[title='Delay after releasing push-to-talk']:count(1)");
    await waitForNone("input[title='Voice detection sensitivity']");
    // ensure push to talk settings updates reflect in UI
    await contains("button[aria-label='Register new shortcut']:count(1)").click();
    await waitFor("button[aria-label='Register new shortcut']:text('Press a key...'):count(1)");
    await keyDown("Ctrl+m");
    await waitFor(".o-discuss-CallSettings-pttKey:text('Ctrl+m'):count(1)");
    await waitFor(".o-discuss-CallSettings-voiceActiveDuration:text('200ms'):count(1)");
    await editInput(document.body, ".o-discuss-CallSettings-delayInput", 560);
    await waitFor(".o-discuss-CallSettings-voiceActiveDuration:text('560ms'):count(1)");
});

test("closing call settings stops registering the push-to-talk key", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await contains("[title='Open Actions Menu']:count(1)").click();
    await contains(".o-dropdown-item:text('Voice & Video Settings'):count(1)").click();
    await contains(".o-discuss-CallSettings-voiceModeButton:text('Push-to-talk'):count(1)").click();
    await contains("button[aria-label='Register new shortcut']:count(1)").click();
    await waitFor(
        ".o-discuss-CallSettings-hint:text('Press any key to register it as your shortcut.'):count(1)"
    );
    await contains("[title='Close panel']:count(1)").click();
    await contains("[title='Open Actions Menu']:count(1)").click();
    await contains(".o-dropdown-item:text('Voice & Video Settings'):count(1)").click();
    await waitFor("button[aria-label='Register new shortcut']:text('Change'):count(1)");
});

test("activate blur", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await contains("[title='Open Actions Menu']:count(1)").click();
    await contains(".o-dropdown-item:text('Voice & Video Settings'):count(1)").click();
    await contains("button[title='Video']:count(1)").click();
    await contains("input[title='Blur video background']:count(1)").click();
    await waitFor("div[title='Background blur intensity'] span:has(:text('Intensity')):count(1)");
    await waitFor("div[title='Edge blur intensity'] span:has(:text('Edge Softness')):count(1)");
});

test("local storage for call settings", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    const backgroundBlurAmountKey = makeRecordFieldLocalId(
        Settings.localId(),
        "backgroundBlurAmount"
    );
    localStorage.setItem(backgroundBlurAmountKey, toRawValue(3));
    const edgeBlurAmountKey = makeRecordFieldLocalId(Settings.localId(), "edgeBlurAmount");
    localStorage.setItem(edgeBlurAmountKey, toRawValue(5));
    const useBlurLocalStorageKey = makeRecordFieldLocalId(Settings.localId(), "useBlur");
    localStorage.setItem(useBlurLocalStorageKey, toRawValue(true));
    const voiceActivationThresholdKey = makeRecordFieldLocalId(
        Settings.localId(),
        "voiceActivationThreshold"
    );
    const callSettingsKeys = [
        backgroundBlurAmountKey,
        edgeBlurAmountKey,
        voiceActivationThresholdKey,
    ];
    patch(localStorage, {
        setItem(key, value) {
            if (callSettingsKeys.includes(key)) {
                expect.step(`${key}: ${parseRawValue(value).value}`);
            }
            return super.setItem(key, value);
        },
        removeItem(key) {
            if (callSettingsKeys.includes(key)) {
                expect.step(`${key}: removed`);
            }
            return super.removeItem(key);
        },
    });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    // testing load from local storage
    await contains("[title='Open Actions Menu']:count(1)").click();
    await contains(".o-dropdown-item:text('Voice & Video Settings'):count(1)").click();
    await waitFor("button[aria-pressed='true']:text('Voice activation'):count(1)");
    await editInput(document.body, "input[title='Voice detection sensitivity']", 0.3);
    await expect.waitForSteps([`${voiceActivationThresholdKey}: 0.3`]);
    await contains("button[title='Video']:count(1)").click();
    await waitFor("input[title='Blur video background']:checked:count(1)");
    await waitFor("div[title='Background blur intensity']:has(:text('15%')):count(1)");
    await waitFor("div[title='Edge blur intensity']:has(:text('25%')):count(1)");
    await contains("input[title='Blur video background']:count(1)").click();
    expect(localStorage.getItem(useBlurLocalStorageKey)).toBe(null);
});

test("Adjust view dialog: each layout option and the prioritize-video toggle persist the setting", async () => {
    mockGetMedia();
    mockDate("2026-01-01 10:00:00");
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    const store = getService("mail.store");
    await openDiscuss(channelId);
    await contains(".o-mail-MessagingMenu-tab[data-id='meeting']:count(1)").click();
    await contains("button:text('Meeting'):count(1)").click();
    await contains(".o-dropdown-item:text('Start Now'):count(1)").click();
    await waitFor(".o-mail-Meeting:count(1)");
    await contains(".o-discuss-CallActionList button[title='More']:count(1)").click();
    await contains("[name='change-layout']:count(1)").click();
    await waitFor(".o-discuss-ChangeLayoutDialog:count(1)");
    await waitFor(".o-discuss-ChangeLayoutDialog-option:count(5)");
    // Each grid layout is persisted and reflected as the selected row.
    await contains(".o-discuss-ChangeLayoutDialog-option:contains('Tiled'):count(1)").click();
    expect(store.settings.callLayout).toBe("tiled");
    await waitFor(".o-discuss-ChangeLayoutDialog-option.o-selected:contains('Tiled'):count(1)");
    await contains(".o-discuss-ChangeLayoutDialog-option:contains('Spotlight'):count(1)").click();
    expect(store.settings.callLayout).toBe("spotlight");
    await contains(".o-discuss-ChangeLayoutDialog-option:contains('Sidebar'):count(1)").click();
    expect(store.settings.callLayout).toBe("sidebar");
    await contains(
        ".o-discuss-ChangeLayoutDialog-option:contains('Auto (dynamic)'):count(1)"
    ).click();
    expect(store.settings.callLayout).toBe("auto");
    await waitFor(
        ".o-discuss-ChangeLayoutDialog-option.o-selected:contains('Auto (dynamic)'):count(1)"
    );
    // "Prioritize tiles with video" is only offered while the tiled layout is selected.
    await waitForNone(".o-discuss-ChangeLayoutDialog input[type='checkbox'][role='switch']");
    await contains(".o-discuss-ChangeLayoutDialog-option:contains('Tiled'):count(1)").click();
    expect(store.settings.showOnlyVideo).toBe(false);
    await contains(
        ".o-discuss-ChangeLayoutDialog input[type='checkbox'][role='switch']:count(1)"
    ).click();
    expect(store.settings.showOnlyVideo).toBe(true);
    // "Discuss" exits the fullscreen meeting view.
    await contains(".o-discuss-ChangeLayoutDialog-option:contains('Discuss'):count(1)").click();
    await waitForNone(".o-mail-Meeting");
});

test("Changing inputs in Call Settings should pre-ask for browser permission", async () => {
    patch(window.navigator.mediaDevices, {
        enumerateDevices: () =>
            Promise.resolve([
                {
                    deviceId: "mockAudioDeviceId1",
                    kind: "audioinput",
                    label: "mockAudioDeviceLabel1",
                },
                {
                    deviceId: "mockAudioDeviceId2",
                    kind: "audioinput",
                    label: "mockAudioDeviceLabel2",
                },
            ]),
        getUserMedia: async (...args) => {
            expect.step("getUserMedia:permission-asked");
            expect.step(JSON.stringify(args));
            return { getTracks: () => [] };
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    patchUiSize({ size: SIZES.SM });
    await start();
    getService("discuss.rtc").microphonePermission = "granted";
    await openDiscuss(channelId);
    await contains("[title='Open Actions Menu']:count(1)").click();
    await contains(".o-dropdown-item:text('Voice & Video Settings'):count(1)").click();
    await waitFor(".o-discuss-CallSettings:count(1)");
    await contains(".o-mail-DeviceSelect-button[data-kind='audioinput']:count(1)").click();
    await contains(".o-dropdown-item:text('mockAudioDeviceLabel2'):count(1)").click();
    await waitFor(
        ".o-mail-DeviceSelect-button[data-kind='audioinput']:text('mockAudioDeviceLabel2'):count(1)"
    );
    await expect.waitForSteps([
        "getUserMedia:permission-asked",
        '[{"audio":{"echoCancellation":true,"noiseSuppression":true,"deviceId":"mockAudioDeviceId2"},"video":false}]',
    ]);
});

test("Can preview camera in the video settings tab", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    patchUiSize({ size: SIZES.SM });
    await start();
    getService("discuss.rtc").cameraPermission = "granted";
    await openDiscuss(channelId);
    await contains("[title='Open Actions Menu']:count(1)").click();
    await contains(".o-dropdown-item:text('Voice & Video Settings'):count(1)").click();
    await contains("button[title='Video']:count(1)").click();
    await contains(".o-discuss-CallSettings-item[aria-label='Preview Camera']:count(1)").click();
    const video = await waitFor(".o-discuss-CallSettings video:count(1)");
    await waitUntil(() => video.srcObject);
    await contains(".o-discuss-CallSettings-item[aria-label='Preview Camera']:count(1)").click();
    await waitForNone(".o-discuss-CallSettings video");
    getService("discuss.rtc").cameraPermission = "denied";
    await waitForNone(".o-discuss-CallSettings-item[aria-label='Preview Camera']");
});

test("Disables camera preview when camera capture fails", async () => {
    patch(navigator.mediaDevices, {
        getUserMedia: () => Promise.reject(new Error("Camera capture failed")),
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    patchUiSize({ size: SIZES.SM });
    await start();
    getService("discuss.rtc").cameraPermission = "granted";
    await openDiscuss(channelId);
    await contains("[title='Open Actions Menu']:count(1)").click();
    await contains(".o-dropdown-item:text('Voice & Video Settings'):count(1)").click();
    await contains("button[title='Video']:count(1)").click();
    await contains(".o-discuss-CallSettings-item[aria-label='Preview Camera']:count(1)").click();
    await waitFor(
        '.o_notification:text("Couldn\'t show the camera preview. Check that your camera is available."):count(1)'
    );
    await waitFor("input[title='Preview Camera']:not(:checked):count(1)");
    await waitForNone(".o-discuss-CallSettings video");
});

async function openCallSettings() {
    await waitFor("[title='Open Actions Menu']:count(1)");
    await contains("[title='Open Actions Menu']:count(1)").click();
    await contains(".o-dropdown-item:text('Voice & Video Settings'):count(1)").click();
    await waitFor(".o-discuss-CallSettings:count(1)");
}

async function startCallFromActions() {
    await waitFor("[title='Open Actions Menu']:count(1)");
    await contains("[title='Open Actions Menu']:count(1)").click();
    await contains(".o-dropdown-item:text('Start Call'):count(1)").click();
    const rtc = getService("discuss.rtc");
    await waitUntil(() => rtc.selfSession);
    return rtc;
}

test("Test the microphone with voice activation", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await openCallSettings();
    await waitFor(
        ".o-discuss-CallSettings-hint:text('Your mic opens when your voice is above the sensitivity level.'):count(1)"
    );
    await contains("button[aria-label='Test microphone']:text('Test'):count(1)").click();
    await waitFor("button[aria-label='Test microphone']:text('Stop'):count(1)");
    await waitFor(".o-discuss-CallSettings-level:count(1)");
    await waitFor(
        ".o-discuss-CallSettings-hint:text('Speak normally to hear yourself. Green means your voice gets through.'):count(1)"
    );
    await contains("button[aria-label='Test microphone']:text('Stop'):count(1)").click();
    await waitFor("button[aria-label='Test microphone']:text('Test'):count(1)");
    await waitFor(
        ".o-discuss-CallSettings-hint:text('Your mic opens when your voice is above the sensitivity level.'):count(1)"
    );
    await waitForNone(".o-discuss-CallSettings-level");
});

test("Test the microphone with push-to-talk", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await openCallSettings();
    await contains(".o-discuss-CallSettings-voiceModeButton:text('Push-to-talk'):count(1)").click();
    await waitFor(".o-discuss-CallSettings-pttKeyUnset:text('Not set'):count(1)");
    await waitFor(
        ".o-discuss-CallSettings-hint:text('Set a shortcut to talk with push-to-talk.'):count(1)"
    );
    await contains("button[aria-label='Register new shortcut']:count(1)").click();
    await press("Ctrl+m");
    await contains("button[aria-label='Test microphone']:text('Test'):count(1)").click();
    await waitFor("button[aria-label='Test microphone']:text('Stop'):count(1)");
    await waitFor(".o-discuss-CallSettings-level:count(1)");
    await waitFor(".o-discuss-CallSettings-pttKey:not(.text-bg-success):count(1)");
    freezeTime();
    await keyDown("Ctrl+m");
    await waitFor(".o-discuss-CallSettings-pttKey.text-bg-success:count(1)");
    await keyUp("Ctrl+m");
    await waitFor(".o-discuss-CallSettings-pttKey.text-bg-success:count(1)");
    await advanceTime(PTT_RELEASE_DURATION);
    await waitForNone(".o-discuss-CallSettings-pttKey.text-bg-success");
    await contains("button[aria-label='Test microphone']:text('Stop'):count(1)").click();
    await waitFor("button[aria-label='Test microphone']:text('Test'):count(1)");
    await waitForNone(".o-discuss-CallSettings-level");
});

test("Test the speakers", async () => {
    let testAudio;
    patch(HTMLMediaElement.prototype, {
        play() {
            testAudio = this;
            expect.step("play");
            return Promise.resolve();
        },
        pause() {
            expect.step("pause");
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await openCallSettings();
    await contains("button[aria-label='Test speakers']:text('Test'):count(1)").click();
    await waitFor("button[aria-label='Test speakers']:text('Stop'):count(1)");
    await expect.waitForSteps(["play"]);
    testAudio.dispatchEvent(new Event("ended"));
    await waitFor("button[aria-label='Test speakers']:text('Test'):count(1)");
    await expect.waitForSteps(["pause"]);
    await contains("button[aria-label='Test speakers']:text('Test'):count(1)").click();
    await waitFor("button[aria-label='Test speakers']:text('Stop'):count(1)");
    await expect.waitForSteps(["play"]);
    await contains("button[aria-label='Test speakers']:text('Stop'):count(1)").click();
    await waitFor("button[aria-label='Test speakers']:text('Test'):count(1)");
    await expect.waitForSteps(["pause"]);
    await contains("button[aria-label='Test speakers']:text('Test'):count(1)").click();
    await expect.waitForSteps(["play"]);
    // closing the panel must not leave the sound playing
    await contains("[title='Close panel']:count(1)").click();
    await expect.waitForSteps(["pause"]);
});

test("Testing the microphone in a call mutes and deafens it, then restores only what it changed", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    const rtc = await startCallFromActions();
    expect(rtc.selfSession.is_muted).not.toBe(true);
    expect(rtc.selfSession.is_deaf).not.toBe(true);
    await openCallSettings();
    await contains("button[aria-label='Test microphone']:text('Test'):count(1)").click();
    await waitUntil(() => rtc.selfSession.is_muted && rtc.selfSession.is_deaf);
    await contains("button[aria-label='Test microphone']:text('Stop'):count(1)").click();
    await waitUntil(() => !rtc.selfSession.is_muted && !rtc.selfSession.is_deaf);
    // a user who muted themselves stays muted after the test
    await rtc.mute();
    await contains("button[aria-label='Test microphone']:text('Test'):count(1)").click();
    await waitUntil(() => rtc.selfSession.is_muted && rtc.selfSession.is_deaf);
    await contains("button[aria-label='Test microphone']:text('Stop'):count(1)").click();
    await waitUntil(() => !rtc.selfSession.is_deaf);
    expect(rtc.selfSession.is_muted).toBe(true);
});

test("Changing the call state during a microphone test stops it without restoring", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    const rtc = await startCallFromActions();
    await openCallSettings();
    await contains("button[aria-label='Test microphone']:text('Test'):count(1)").click();
    await waitUntil(() => rtc.selfSession.is_muted && rtc.selfSession.is_deaf);
    await rtc.undeafen();
    await waitFor("button[aria-label='Test microphone']:text('Test'):count(1)");
    expect(rtc.selfSession.is_deaf).toBe(false);
    expect(rtc.selfSession.is_muted).toBe(true);
});

test("Closing the call settings during a microphone test restores the call", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    const rtc = await startCallFromActions();
    await openCallSettings();
    await contains("button[aria-label='Test microphone']:text('Test'):count(1)").click();
    await waitUntil(() => rtc.selfSession.is_muted && rtc.selfSession.is_deaf);
    await contains("[title='Close panel']:count(1)").click();
    await waitForNone(".o-discuss-CallSettings");
    await waitUntil(() => !rtc.selfSession.is_muted && !rtc.selfSession.is_deaf);
});

test("Joining a call during a microphone test stops it", async () => {
    mockGetMedia();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    patchUiSize({ size: SIZES.SM });
    await start();
    await openDiscuss(channelId);
    await openCallSettings();
    await contains("button[aria-label='Test microphone']:text('Test'):count(1)").click();
    await waitFor("button[aria-label='Test microphone']:text('Stop'):count(1)");
    const rtc = await startCallFromActions();
    await waitFor(
        ".o-discuss-CallSettings button[aria-label='Test microphone']:text('Test'):count(1)"
    );
    expect(rtc.selfSession.is_muted).not.toBe(true);
    expect(rtc.selfSession.is_deaf).not.toBe(true);
});
