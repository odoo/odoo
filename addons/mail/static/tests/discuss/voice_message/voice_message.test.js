import { pasteText } from "@html_editor/../tests/_helpers/user_actions";
import {
    defineMailModels,
    mockSpeechRecognition,
    mockVoiceRecording,
    onRpcBefore,
    openDiscuss,
    patchVoiceMessageAudio,
    patchVoicePlayerFile,
    setupChatHub,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import {
    containsTextInComposer,
    getEditorFromComposerEl,
    insertTextInComposer,
    setSelectionInComposer,
} from "@mail/../tests/mail_test_helpers_composer";
import {
    advanceTime,
    animationFrame,
    beforeEach,
    describe,
    expect,
    freezeTime,
    keyDown,
    keyUp,
    mockDate,
    press,
    queryOne,
    test,
    waitFor,
    waitForNone,
    waitUntil,
} from "@odoo/hoot";
import { Command, contains, getService, serverState } from "@web/../tests/web_test_helpers";

import { Composer } from "@mail/core/common/composer";
import {
    LAST_WORDS_TIMEOUT,
    SILENCE_TIMEOUT,
} from "@mail/discuss/voice_message/common/voice_dictation";
import { loadLamejs } from "@mail/discuss/voice_message/common/voice_message_service";
import { VoicePlayer } from "@mail/discuss/voice_message/common/voice_player";
import { useVoiceRecorder } from "@mail/discuss/voice_message/common/voice_recorder";
import { patch } from "@web/core/utils/patch";

describe.current.tags("desktop");
defineMailModels();

beforeEach(() => onRpcBefore("/mail/attachment/upload", () => expect.step("upload")));

function patchWorkletLoading(addModule) {
    patch(window, {
        AudioContext: class extends window.AudioContext {
            audioWorklet = { addModule };
        },
    });
}

async function openChatWindows(...names) {
    const pyEnv = await startServer();
    const channelIds = pyEnv["discuss.channel"].create(names.map((name) => ({ name })));
    setupChatHub({ opened: channelIds });
    await start();
}

async function clickVoiceMessage(parent = "") {
    await contains(`${parent} .o-mail-Composer [title='More Actions']:count(1)`).click();
    await contains(".dropdown-item:contains('Voice Message'):count(1)").click();
}

async function startVoiceRecording(parent) {
    await clickVoiceMessage(parent);
    await waitFor(".o-mail-VoiceRecorder:count(1)");
}

async function startDictation(parent = "") {
    await contains(`${parent} .o-mail-Composer button[title='Dictate']:count(1)`).click();
    await waitFor(".o-mail-VoiceDictation-tab button:enabled:count(1)");
}

test("make voice message in chat", async () => {
    const { promise: voicePlayerDrawn, resolve: resolveVoicePlayerDrawn } = Promise.withResolvers();
    const { audio } = mockVoiceRecording();
    patch(VoicePlayer.prototype, {
        async drawWave(...args) {
            const res = await super.drawWave(...args);
            resolveVoicePlayerDrawn();
            return res;
        },
    });
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Demo" });
    const channelId = pyEnv["discuss.channel"].create({
        channel_member_ids: [
            Command.create({ partner_id: serverState.partnerId }),
            Command.create({ partner_id: partnerId }),
        ],
        channel_type: "chat",
    });
    await start();
    await openDiscuss(channelId);
    await loadLamejs(); // simulated AudioProcess.process() requires lamejs fully loaded
    mockDate("2023-07-31 13:00:00");
    await startVoiceRecording();
    await waitFor(".o-mail-VoiceRecorder:text('00 : 00'):count(1)");
    /**
     * Simulate 10 sec elapsed.
     * `patchDate` does not freeze the time, it merely changes the value of "now" at the time it was
     * called. The code of click following the first `patchDate` doesn't actually happen at the time
     * that was specified, but few miliseconds later (8 ms on my machine).
     * The process following the next `patchDate` is intended to be between 10s and 11s later than
     * the click, because the test wants to assert a 10 sec counter, and the two dates are
     * substracted and then rounded down in the code (it means absolute values are irrelevant here).
     * The problem with aiming too close to a 10s difference is that if the click is longer than
     * the following process, it will round down to 9s.
     * The problem with aiming too close to a 11s difference is that if the click is shorter than
     * the following process, it will round down to 11s.
     * The best bet is therefore to use 10s + 500ms difference.
     */
    mockDate("2023-07-31 13:00:10.500");
    // simulate some microphone data
    audio.audioProcessor.process([[new Float32Array(128)]]);
    await waitFor(".o-mail-VoiceRecorder:text('00 : 10')");
    await contains(".o-mail-Composer button[title='Stop Recording']:count(1)").click();
    await waitFor(".o-mail-VoicePlayer:count(1)");
    // wait for audio stream decode + drawing of waves
    await voicePlayerDrawn;
    await waitFor(".o-mail-VoicePlayer button[title='Play']:count(1)");
    await waitFor(".o-mail-VoicePlayer canvas:count(2)"); // 1 for global waveforms, 1 for played waveforms
    await waitFor(".o-mail-VoicePlayer-time:text('00 : 00 / 00 : 03'):count(1)"); // duration of call-invitation.mp3
    await contains(".o-mail-Composer button[title='More Actions']:count(1)").click();
    await waitFor(".dropdown-item:contains('Attach Files'):count(1)"); // check menu loaded
    await waitForNone(".dropdown-item:contains('Voice Message')"); // only 1 voice message at a time
    expect.verifySteps(["upload"]);
});

test("recording locks the composer until it is stopped or discarded", async () => {
    const { audio } = mockVoiceRecording();
    onRpcBefore("/mail/message/post", () => expect.step("message_post"));
    await openChatWindows("General", "Sales");
    const general = ".o-mail-ChatWindow:contains(General)";
    const otherEditor = ".o-mail-ChatWindow:contains(Sales) .o-mail-Composer-html";
    await insertTextInComposer(`${general} .o-mail-Composer`, "Hello");
    await startVoiceRecording(general);
    await waitFor(`${general} .o-mail-Composer-html[contenteditable='false']:count(1)`);
    await waitFor(`${general} button[title='Add Emojis']:disabled:count(1)`);
    await waitFor(`${general} button[name='send-message']:disabled:count(1)`);
    await press("Escape");
    await waitFor(`${general} .o-mail-Composer-html[contenteditable='true']:focus:count(1)`);
    await startVoiceRecording(general);
    await keyDown("Enter");
    await waitFor(`${general} .o-mail-Composer .o-mail-VoicePlayer:count(1)`);
    await keyDown("Enter");
    await keyUp("Enter");
    await animationFrame();
    await expect.waitForSteps(["upload"]);
    await press("Enter");
    await expect.waitForSteps(["message_post"]);
    await startVoiceRecording(general);
    await contains(otherEditor).click();
    mockDate("2023-07-31 13:01:01");
    audio.audioProcessor.process([[new Float32Array(128)]]);
    await waitFor(`${general} .o-mail-Composer .o-mail-VoicePlayer:count(1)`);
    expect(otherEditor).toBeFocused();
    expect.verifySteps(["upload"]);
});

test("saving an edited message waits for the dictated words", async () => {
    mockVoiceRecording();
    const speech = mockSpeechRecognition();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    setupChatHub({ opened: [channelId] });
    await start();
    await contains(".o-mail-Message").hover();
    await contains(".o-mail-Message [title='Expand']").click();
    await contains(".o-dropdown-item:contains('Edit'):count(1)").click();
    freezeTime();
    await startDictation(".o-mail-Message");
    await contains(".o-mail-Message button:text('save')").click();
    await contains(".o-mail-Message button:text('save')").click(); // the last words are not in yet
    speech.say(["there"]);
    await advanceTime(LAST_WORDS_TIMEOUT);
    await waitFor(".o-mail-Message .o-mail-Composer-html:text('Hello there'):count(1)");
});

test("a recorder that is closed or fails while starting releases the microphone", async () => {
    const { media } = mockVoiceRecording({ holdUserMedia: true });
    patchWorkletLoading(() => Promise.reject(new Error("unavailable")));
    await openChatWindows("General", "Sales");
    const close = (name) =>
        contains(`.o-mail-ChatWindow:contains(${name}) [title*='Close Chat Window']`).click();
    const isMicrophoneOn = (index) =>
        media.audio[index].stream.getAudioTracks()[0].readyState === "live";
    await clickVoiceMessage(".o-mail-ChatWindow:contains(General)");
    media.audio[0].resolve();
    await waitFor(".o_notification:contains('The microphone could not be used.'):count(1)");
    expect(isMicrophoneOn(0)).toBe(false);
    patchWorkletLoading(() => {
        expect.step("load worklet");
        return new Promise(() => {});
    });
    await clickVoiceMessage(".o-mail-ChatWindow:contains(General)");
    media.audio[1].resolve();
    await expect.waitForSteps(["load worklet"]);
    await close("General");
    expect(isMicrophoneOn(1)).toBe(false);
    await clickVoiceMessage();
    await close("Sales");
    media.audio[2].resolve();
    await waitUntil(() => !isMicrophoneOn(2));
});

test("playback rate control is only shown on voice messages", async () => {
    patchVoiceMessageAudio();
    patchVoicePlayerFile("/mail/static/src/audio/call-invitation.mp3");
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ channel_type: "channel", name: "General" });
    pyEnv["mail.message"].create([
        {
            attachment_ids: [
                Command.create({
                    mimetype: "audio/mpeg",
                    res_id: channelId,
                    res_model: "discuss.channel",
                    voice_ids: [Command.create({})],
                }),
            ],
            body: "Voice message",
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
        {
            attachment_ids: [
                Command.create({
                    mimetype: "audio/mpeg",
                    res_id: channelId,
                    res_model: "discuss.channel",
                }),
            ],
            message_type: "comment",
            model: "discuss.channel",
            res_id: channelId,
        },
    ]);
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-AttachmentContainer:count(2)");
    await waitFor(".o-mail-VoicePlaybackRate:count(1)");
    await waitFor(".o-mail-Message:has(:text('Voice message')) .o-mail-VoicePlaybackRate:count(1)");
});

test("can change voice message playback speed and replay it once it ends", async () => {
    patchVoiceMessageAudio();
    patchVoicePlayerFile("/mail/static/src/audio/call-invitation.mp3");
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ channel_type: "channel", name: "General" });
    pyEnv["mail.message"].create({
        attachment_ids: [
            Command.create({
                mimetype: "audio/mpeg",
                res_id: channelId,
                res_model: "discuss.channel",
                voice_ids: [Command.create({})],
            }),
        ],
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-VoicePlayer-time:text('00 : 00 / 00 : 03'):count(1)"); // duration of call-invitation.mp3
    await contains(".o-mail-VoicePlayer button[title='Play']:count(1)").click();
    await waitFor(".o-mail-VoicePlayer button[title='Pause']:count(1)");
    await waitFor("button[title='Playback speed']:text('1x'):count(1)");
    await contains("button[title='Playback speed']:count(1)").click();
    await waitFor("button[title='Playback speed']:text('1.25x'):count(1)");
    const audio = queryOne(".o-mail-VoicePlayer audio");
    expect(audio.playbackRate).toBe(1.25);
    audio.currentTime = 3; // jump to the end of playback so replay has to rewind to 00 : 00
    audio.pause(); // stop playback, as browsers do when the audio ends
    audio.dispatchEvent(new Event("ended"));
    await contains(".o-mail-VoicePlayer button[title='Replay']:count(1)").click();
    await waitFor(".o-mail-VoicePlayer-time:text('00 : 00 / 00 : 03'):count(1)");
    await waitFor(".o-mail-VoicePlayer button[title='Pause']:count(1)");
});

test("dictation inserts the spoken words at the cursor", async () => {
    const { audio } = mockVoiceRecording();
    const speech = mockSpeechRecognition();
    await openChatWindows("General");
    await insertTextInComposer(".o-mail-Composer", "Hi,there");
    await setSelectionInComposer(".o-mail-Composer", { start: 3, end: 3 });
    await animationFrame(); // wait synced with model selection
    await contains(".o-mail-Composer button[title='Add Emojis']:count(1)").click();
    await waitFor(".o-EmojiPicker:count(1)");
    await startDictation();
    await waitForNone(".o-EmojiPicker");
    speech.say([], ["one"]);
    speech.end();
    speech.say(["two"], ["three"]);
    getService("mail.store").settings.useAdvancedComposer = true;
    await contains(".o-mail-VoiceDictation-text:text('Hi, one two three there'):count(1)").click();
    await press("Enter");
    speech.end();
    pasteText(getEditorFromComposerEl(".o-mail-Composer"), "https://www.odoo.com");
    await startDictation();
    speech.say(["four"]);
    await contains(".o-mail-Thread:count(1)").click();
    mockDate("2023-07-31 13:01:01");
    audio.audioProcessor.process([[new Float32Array(128)]]);
    await waitFor(".o_notification:contains('limited to 1 minute'):count(1)");
    speech.end();
    await containsTextInComposer(
        ".o-mail-Composer",
        "Hi, one two three \uFEFF\uFEFFhttps://www.odoo.com\uFEFF\uFEFF four there"
    );
    await startDictation();
    speech.say(["five"]);
    await contains(".o-mail-ChatWindow-header [title='Fold']:count(1)").click();
    await contains(".o-mail-ChatBubble:count(1)").click();
    await waitFor(".o-mail-Composer-html:contains('there five'):count(1)");
});

test("dictation keeps the spoken words or switches to a voice message when it fails", async () => {
    mockVoiceRecording();
    const speech = mockSpeechRecognition();
    patchWorkletLoading(() => Promise.reject(new Error("unavailable")));
    await openChatWindows("General");
    await contains(".o-mail-Composer button[title='Dictate']:count(1)").click();
    await waitFor(".o_notification:contains('The microphone could not be used.'):count(1)");
    speech.end();
    let resolveWorkletLoaded;
    patchWorkletLoading(() => {
        expect.step("load worklet");
        return new Promise((resolve) => (resolveWorkletLoaded = resolve));
    });
    await contains(".o-mail-Composer button[title='Dictate']:count(1)").click();
    await expect.waitForSteps(["load worklet"]);
    speech.say(["never mind"]);
    await press("Escape");
    resolveWorkletLoaded();
    await contains(".o-mail-Composer button[title='Dictate']:count(1)").click();
    await expect.waitForSteps(["load worklet"]);
    speech.fail("network");
    resolveWorkletLoaded();
    await waitFor(".o_notification:contains('Keep speaking to record a voice message.'):count(1)");
    await waitFor(".o-mail-VoiceRecorder:count(1)");
    await press("Escape");
    patchWorkletLoading(() => {});
    freezeTime();
    await startDictation();
    await advanceTime(SILENCE_TIMEOUT);
    await waitFor(".o_notification:contains('heard no words'):count(1)");
    speech.say(["too late"]);
    speech.end();
    await startDictation();
    await advanceTime(SILENCE_TIMEOUT - 1);
    speech.say(["one"]);
    await advanceTime(SILENCE_TIMEOUT - 1);
    speech.fail("network");
    await waitFor(".o_notification:contains('could not be reached.'):count(1)");
    await startDictation();
    await press("Enter");
    speech.fail("network");
    await startDictation();
    speech.say(["two"]);
    await contains(".o-mail-VoiceDictation-tab button:count(1)").click();
    await press("Enter");
    await expect.waitForSteps(["upload"]);
    await containsTextInComposer(".o-mail-Composer", "one");
    await contains(".o-mail-Composer button[title='Dictate']:count(1)").click();
    await waitFor(".o-mail-VoiceDictation:count(1)");
    speech.fail("network");
    await waitForNone(".o-mail-VoiceDictation, .o-mail-VoiceRecorder");
});

test("a composer that records with another recorder keeps its action and its editor", async () => {
    mockVoiceRecording();
    mockSpeechRecognition();
    patch(Composer.prototype, {
        setup() {
            super.setup();
            this.voiceRecorder = useVoiceRecorder({ onRecordReady: () => {} });
            const { onClick } = this.voiceRecorder;
            this.voiceRecorder.onClick = async () => {
                await onClick();
                this.editor.shared.selection.focusEditable();
            };
        },
    });
    await openChatWindows("General");
    await startVoiceRecording();
    expect(".o-mail-Composer-html[contenteditable='true']").toBeFocused();
});
