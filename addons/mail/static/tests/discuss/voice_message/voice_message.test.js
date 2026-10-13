import {
    click,
    defineMailModels,
    mockGetMedia,
    onRpcBefore,
    openDiscuss,
    patchVoiceMessageAudio,
    patchVoicePlayerFile,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import {
    describe,
    expect,
    globals,
    hover,
    mockDate,
    queryOne,
    test,
    waitFor,
    waitForNone,
} from "@odoo/hoot";
import { Command, contains, getService, serverState } from "@web/../tests/web_test_helpers";

import { Mp3Encoder } from "@mail/discuss/voice_message/common/mp3_encoder";
import { loadLamejs } from "@mail/discuss/voice_message/common/voice_message_service";
import { VoicePlayer } from "@mail/discuss/voice_message/common/voice_player";
import { patchable } from "@mail/discuss/voice_message/common/voice_recorder";
import { patch } from "@web/core/utils/patch";

describe.current.tags("desktop");
defineMailModels();

test("make voice message in chat", async () => {
    const file = new File([new Uint8Array(25000)], "test.mp3", { type: "audio/mp3" });
    const { promise: voicePlayerDrawn, resolve: resolveVoicePlayerDrawn } = Promise.withResolvers();
    patch(Mp3Encoder.prototype, {
        encode() {},
        finish() {
            return Array(500).map(() => new Int8Array());
        },
    });
    patch(patchable, { makeFile: () => file });
    patchVoicePlayerFile("/mail/static/src/audio/call-invitation.mp3");
    patch(VoicePlayer.prototype, {
        async drawWave(...args) {
            const res = await super.drawWave(...args);
            resolveVoicePlayerDrawn();
            return res;
        },
    });
    mockGetMedia();
    const resources = patchVoiceMessageAudio();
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
    await contains(".o-mail-Composer button[title='More Actions']:count(1)").click();
    await waitFor(".dropdown-item:contains('Voice Message'):count(1)");
    mockDate("2023-07-31 13:00:00");
    await contains(".dropdown-item:contains('Voice Message'):count(1)").click();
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
    resources.audioProcessor.process([[new Float32Array(128)]]);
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

test("voice message whose upload failed stays a voice message once retried", async () => {
    patchVoiceMessageAudio();
    patchVoicePlayerFile("/mail/static/src/audio/call-invitation.mp3");
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    const { promise: firstUpload, resolve: endFirstUpload } = Promise.withResolvers();
    const uploads = [firstUpload];
    onRpcBefore("/mail/attachment/upload", () => uploads.shift());
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer:count(1)");
    const { thread } = getService("mail.store")["discuss.channel"].get(channelId);
    const file = new File([new Uint8Array(25000)], "test.mp3", { type: "audio/mp3" });
    getService("mail.attachment_upload").upload(thread, thread.composer, file, { voice: true });
    await click(".o-mail-Composer button[title='Send']:enabled");
    endFirstUpload(new Response(null, { status: 500 }));
    await click(".o-mail-Message button[title='Failed to upload test.mp3. Click to retry']");
    await waitFor(".o-mail-Message:not(:has(.o-mail-Message-content.opacity-50)):count(1)");
    expect(pyEnv["discuss.voice.metadata"].search_count([])).toBe(1);
});

test("voice message whose upload failed can be played while editing it", async () => {
    patchVoiceMessageAudio();
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "test" });
    const { promise: upload, resolve: endUpload } = Promise.withResolvers();
    onRpcBefore("/mail/attachment/upload", () => upload);
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Composer:count(1)");
    const { thread } = getService("mail.store")["discuss.channel"].get(channelId);
    const audio = await globals.fetch("/mail/static/src/audio/call-invitation.mp3");
    const file = new File([await audio.blob()], "test.mp3", { type: "audio/mp3" });
    getService("mail.attachment_upload").upload(thread, thread.composer, file, { voice: true });
    await click(".o-mail-Composer button[title='Send']:enabled");
    endUpload(new Response(null, { status: 500 }));
    await waitFor(".o-mail-Message button[title^='Failed to upload test.mp3']:count(1)");
    await hover(".o-mail-Message");
    await click(".o-mail-Message [title='Edit']");
    await waitFor(
        ".o-mail-Message .o-mail-Composer .o-mail-VoicePlayer-time:text('00 : 00 / 00 : 03'):count(1)"
    );
});
