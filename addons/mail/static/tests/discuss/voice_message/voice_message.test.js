import {
    defineMailModels,
    focus,
    mockVoiceRecording,
    onRpcBefore,
    openDiscuss,
    patchVoiceMessageAudio,
    patchVoicePlayerFile,
    setupChatHub,
    start,
    startServer,
    startVoiceRecording,
} from "@mail/../tests/mail_test_helpers";
import { insertTextInComposer } from "@mail/../tests/mail_test_helpers_composer";
import {
    animationFrame,
    describe,
    expect,
    mockDate,
    press,
    queryOne,
    test,
    waitFor,
    waitForNone,
} from "@odoo/hoot";
import { Command, contains, getService, serverState } from "@web/../tests/web_test_helpers";

import { loadLamejs } from "@mail/discuss/voice_message/common/voice_message_service";
import { VoicePlayer } from "@mail/discuss/voice_message/common/voice_player";
import { patch } from "@web/core/utils/patch";

describe.current.tags("desktop");
defineMailModels();

test("make voice message in chat", async () => {
    const { promise: voicePlayerDrawn, resolve: resolveVoicePlayerDrawn } = Promise.withResolvers();
    const { audio } = mockVoiceRecording();
    patchVoicePlayerFile("/mail/static/src/audio/call-invitation.mp3");
    patch(VoicePlayer.prototype, {
        async drawWave(...args) {
            const res = await super.drawWave(...args);
            resolveVoicePlayerDrawn();
            return res;
        },
    });
    patch(AudioContext.prototype, {
        resume() {
            // Simulate a long delay for 'resume' to resolve
            return new Promise(() => {});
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
});

test("pressing Enter while recording saves the voice message, and pressing it again sends it with the text", async () => {
    mockVoiceRecording();
    patchVoicePlayerFile("/mail/static/src/audio/call-invitation.mp3");
    onRpcBefore("/mail/message/post", () => expect.step("message_post"));
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "Hello");
    await startVoiceRecording();
    await press("Enter");
    await waitForNone(".o-mail-VoiceRecorder");
    await waitFor(".o-mail-Composer .o-mail-VoicePlayer:count(1)");
    expect.verifySteps([]);
    await press("Enter");
    await waitFor(".o-mail-Message:contains(Hello):has(.o-mail-VoicePlayer):count(1)");
    await expect.waitForSteps(["message_post"]);
});

test.tags("html composer");
test("pressing Escape while recording closes emoji suggestions first, then discards the recording", async () => {
    mockVoiceRecording();
    onRpcBefore("/mail/attachment/upload", () => expect.step("upload"));
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    getService("mail.composer").setHtmlComposer();
    await openDiscuss(channelId);
    await startVoiceRecording();
    await insertTextInComposer(".o-mail-Composer", ":smil");
    await waitFor(".o-we-SuggestionList .o-navigable:has(:text('😃')):count(1)");
    await press("Escape");
    await waitForNone(".o-we-SuggestionList");
    await waitFor(".o-mail-VoiceRecorder:count(1)");
    await press("Escape");
    await waitForNone(".o-mail-VoiceRecorder");
    await animationFrame();
    expect.verifySteps([]);
});

test("recording in an edited message is discarded on cancel, and saved with it on Enter", async () => {
    mockVoiceRecording();
    patchVoicePlayerFile("/mail/static/src/audio/call-invitation.mp3");
    onRpcBefore("/mail/attachment/upload", () => expect.step("upload"));
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    pyEnv["mail.message"].create({
        author_id: serverState.partnerId,
        body: "Hello",
        message_type: "comment",
        model: "discuss.channel",
        res_id: channelId,
    });
    await start();
    await openDiscuss(channelId);
    const editMessage = async () => {
        await contains(".o-mail-Message").hover();
        await contains(".o-mail-Message [title='Expand']").click();
        await contains(".o-dropdown-item:contains('Edit'):count(1)").click();
        await startVoiceRecording(".o-mail-Message .o-mail-Composer");
    };
    await editMessage();
    await contains(".o-mail-Message button:text('cancel')").click();
    await waitForNone(".o-mail-VoiceRecorder");
    await animationFrame();
    expect.verifySteps([]);
    await editMessage();
    await press("Enter");
    await waitForNone(".o-mail-VoiceRecorder");
    await expect.waitForSteps(["upload"]);
    await waitFor(".o-mail-Message.o-editing .o-mail-VoicePlayer:count(1)");
    await press("Enter");
    await waitFor(
        ".o-mail-Message:not(.o-editing):contains(Hello):has(.o-mail-VoicePlayer):count(1)"
    );
});

test("saving and discarding are ignored while the recorder is still starting", async () => {
    const { promise: workletLoaded, resolve: resolveWorkletLoaded } = Promise.withResolvers();
    mockVoiceRecording();
    patch(window, {
        AudioContext: class extends window.AudioContext {
            audioWorklet = { addModule: () => workletLoaded };
        },
    });
    onRpcBefore("/mail/attachment/upload", () => expect.step("upload"));
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    await openDiscuss(channelId);
    await insertTextInComposer(".o-mail-Composer", "Hello");
    await contains(".o-mail-Composer button[title='More Actions']:count(1)").click();
    await contains(".dropdown-item:contains('Voice Message'):count(1)").click();
    await waitFor(".o-mail-Composer button[title='Send']:disabled:count(1)");
    await focus(".o-mail-Composer-html");
    await press("Enter");
    await press("Escape");
    await animationFrame();
    expect.verifySteps([]);
    resolveWorkletLoaded();
    await waitFor(".o-mail-VoiceRecorder button[title='Stop Recording']:enabled:count(1)");
    await press("Enter");
    await expect.waitForSteps(["upload"]);
});

test("closing the chat window while the recorder is starting releases the microphone", async () => {
    const { promise: workletLoaded, resolve: resolveWorkletLoaded } = Promise.withResolvers();
    const { media } = mockVoiceRecording({ holdUserMedia: true });
    patch(window, {
        AudioContext: class extends window.AudioContext {
            audioWorklet = { addModule: () => workletLoaded };
        },
    });
    const pyEnv = await startServer();
    const [generalId, salesId] = pyEnv["discuss.channel"].create([
        { name: "General" },
        { name: "Sales" },
    ]);
    setupChatHub({ opened: [generalId, salesId] });
    await start();
    // closed while the microphone is requested
    await contains(
        ".o-mail-ChatWindow:contains(General) button[title='More Actions']:count(1)"
    ).click();
    await contains(".dropdown-item:contains('Voice Message'):count(1)").click();
    await contains(
        ".o-mail-ChatWindow:contains(General) [title*='Close Chat Window']:count(1)"
    ).click();
    media.audio[0].resolve();
    await animationFrame();
    expect(media.audio[0].stream.getAudioTracks()[0].readyState).toBe("ended");
    // closed while the recorder is loading
    await contains(
        ".o-mail-ChatWindow:contains(Sales) button[title='More Actions']:count(1)"
    ).click();
    await contains(".dropdown-item:contains('Voice Message'):count(1)").click();
    media.audio[1].resolve();
    await waitFor(".o-mail-ChatWindow:contains(Sales) .o-mail-VoiceRecorder:count(1)");
    await contains(
        ".o-mail-ChatWindow:contains(Sales) [title*='Close Chat Window']:count(1)"
    ).click();
    expect(media.audio[1].stream.getAudioTracks()[0].readyState).toBe("ended");
    resolveWorkletLoaded();
    await animationFrame();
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
