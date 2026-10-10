import { waitUntilSubscribe } from "@bus/../tests/bus_test_helpers";

import {
    defineMailModels,
    insertText,
    mockGetMedia,
    openDiscuss,
    start,
    startServer,
    triggerHotkey,
} from "@mail/../tests/mail_test_helpers";
import { Settings } from "@mail/core/common/settings_model";
import { PttExtensionPlugin } from "@mail/discuss/call/common/ptt_extension_plugin";
import {
    PTT_MUTED_WARNING_DELAY,
    PTT_RELEASE_DURATION,
} from "@mail/discuss/call/common/rtc_service";
import { makeRecordFieldLocalId } from "@mail/model/misc";
import { toRawValue } from "@mail/utils/common/local_storage";
import {
    advanceTime,
    expect,
    freezeTime,
    keyDown,
    keyUp,
    test,
    waitFor,
    waitForNone,
} from "@odoo/hoot";
import { patch } from "@web/core/utils/patch";
import { contains } from "@web/../tests/web_test_helpers";

defineMailModels();

test.tags("desktop");
test("no auto-call on joining chat", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "Mario" });
    pyEnv["res.users"].create({ partner_id: partnerId });
    await start();
    await openDiscuss();
    await triggerHotkey("control+k");
    await waitFor(".o_command_name:count(2)");
    await insertText(
        ".o_command_palette_search input[placeholder='Search conversations']",
        "mario"
    );
    await waitFor(".o_command_name:count(2)");
    await contains(".o_command_name:text('Mario'):count(1)").click();
    await waitFor(".o-mail-MessagingMenuItem:has(:text('Mario')):count(1)");
    await waitForNone(".o-mail-Message");
    await waitForNone(".o-discuss-Call");
});

test.tags("desktop");
test("no auto-call on joining group chat", async () => {
    const pyEnv = await startServer();
    const [partnerId_1, partnerId_2] = pyEnv["res.partner"].create([
        { name: "Mario" },
        { name: "Luigi" },
    ]);
    pyEnv["res.users"].create([{ partner_id: partnerId_1 }, { partner_id: partnerId_2 }]);
    await start();
    await openDiscuss();
    await triggerHotkey("control+k");
    await contains(".o_command_name:text(Mario):count(1)").click();
    await waitFor(".o-mail-DiscussContent-threadName[title='Mario']:count(1)");
    await contains("[title='Invite People']:count(1)").click();
    await contains(".o-discuss-ChannelInvitation-selectable:has(:text(Luigi)):count(1)").click();
    await contains("button:text('Create Group Chat'):count(1)").click();
    await waitFor(
        ".o-mail-MessagingMenuItem:has(:text('Mitchell Admin, Mario, and Luigi')):count(1)"
    );
    await waitForNone(".o-mail-Message");
    await waitForNone(".o-discuss-Call");
});

async function startCall(channelId) {
    mockGetMedia();
    // Time is frozen, so the websocket subscription cannot complete on its own.
    // The worker connection handshake reschedules a timer on each step and the
    // subscribe is debounced, so advance in small steps to flush it, then await
    // it before driving the call so the rest of the test does not race it.
    let isSubscribed = false;
    const subscribed = waitUntilSubscribe().then(() => (isSubscribed = true));
    await start({ waitUntilSubscribe: false });
    await openDiscuss(channelId);
    while (!isSubscribed) {
        await advanceTime(100);
    }
    await subscribed;
    await contains("[title='Start Call']:count(1)").click();
    await advanceTime(1000);
    await contains(".o-discuss-Call:count(1)").click();
    await advanceTime(1000);
}

test.tags("desktop");
test("Can push-to-talk", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    localStorage.setItem(
        makeRecordFieldLocalId(Settings.localId(), "usePushToTalk"),
        toRawValue(true)
    );
    localStorage.setItem(
        makeRecordFieldLocalId(Settings.localId(), "pushToTalkKey"),
        toRawValue("...f")
    );
    // Ignores a real extension installed in the browser running the test.
    patch(PttExtensionPlugin.prototype, { onMessage() {} });
    freezeTime();
    await startCall(channelId);
    await keyDown("f");
    await advanceTime(PTT_RELEASE_DURATION);
    await waitFor(".o-discuss-CallParticipantCard .o-isTalking:count(1)");
    // switching tab while PTT key still pressed then released on other tab should eventually release PTT
    window.dispatchEvent(new Event("blur"));
    await advanceTime(PTT_RELEASE_DURATION + 1000);
    await waitFor(".o-discuss-CallParticipantCard:not(:has(.o-isTalking)):count(1)");
    await contains(".o-discuss-Call:count(1)").click();
    await advanceTime(1000);
    await keyDown("f");
    await advanceTime(PTT_RELEASE_DURATION);
    await waitFor(".o-discuss-CallParticipantCard .o-isTalking:count(1)");
});

const PTT_MUTED_WARNING =
    ".o_popover:text('You are currently muted! Please turn on the microphone to use push-to-talk.')";
const PTT_MUTED_BADGE = ".o-discuss-CallActionList button[name='mute'] .o-discuss-warningBadge";

test.tags("desktop");
test("Muted push-to-talk warns once the key is held for the full delay", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    localStorage.setItem(
        makeRecordFieldLocalId(Settings.localId(), "usePushToTalk"),
        toRawValue(true)
    );
    localStorage.setItem(
        makeRecordFieldLocalId(Settings.localId(), "pushToTalkKey"),
        toRawValue("...f")
    );
    patch(PttExtensionPlugin.prototype, { onMessage() {} });
    freezeTime();
    await startCall(channelId);
    await contains(".o-discuss-CallActionList button[title='Mute']:count(1)").click();
    await keyDown("f");
    await advanceTime(PTT_MUTED_WARNING_DELAY);
    await waitFor(`${PTT_MUTED_BADGE}:count(1)`);
    await waitFor(`${PTT_MUTED_WARNING}:count(1)`);
    await keyUp("f");
    // Unmuting hides the warning, muting again lets it show on the next press.
    await contains(".o-discuss-CallActionList button[title='Unmute']:count(1)").click();
    await waitForNone(`${PTT_MUTED_BADGE}, ${PTT_MUTED_WARNING}`);
    await contains(".o-discuss-CallActionList button[title='Mute']:count(1)").click();
    // Releasing the key before the delay cancels the warning.
    await keyDown("f");
    await advanceTime(PTT_MUTED_WARNING_DELAY - 100);
    // The badge shows immediately, unlike the popover.
    expect(PTT_MUTED_BADGE).toHaveCount(0);
    await keyUp("f");
    await advanceTime(PTT_MUTED_WARNING_DELAY);
    expect(PTT_MUTED_BADGE).toHaveCount(0);
});

test.tags("desktop");
test("Muted push-to-talk warning dismissal resets after unmuting", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    localStorage.setItem(
        makeRecordFieldLocalId(Settings.localId(), "usePushToTalk"),
        toRawValue(true)
    );
    localStorage.setItem(
        makeRecordFieldLocalId(Settings.localId(), "pushToTalkKey"),
        toRawValue("...f")
    );
    patch(PttExtensionPlugin.prototype, { onMessage() {} });
    freezeTime();
    await startCall(channelId);
    await contains(".o-discuss-CallActionList button[title='Mute']:count(1)").click();
    await keyDown("f");
    await advanceTime(PTT_MUTED_WARNING_DELAY);
    await keyUp("f");
    await waitFor(`${PTT_MUTED_BADGE}:count(1)`);
    await contains(`${PTT_MUTED_WARNING} [title='Dismiss warning']:count(1)`).click();
    await keyDown("f");
    await advanceTime(PTT_MUTED_WARNING_DELAY);
    // The badge shows immediately, unlike the popover.
    expect(PTT_MUTED_BADGE).toHaveCount(0);
    await keyUp("f");
    await contains(".o-discuss-CallActionList button[title='Unmute']:count(1)").click();
    await contains(".o-discuss-CallActionList button[title='Mute']:count(1)").click();
    await keyDown("f");
    await advanceTime(PTT_MUTED_WARNING_DELAY);
    await waitFor(`${PTT_MUTED_WARNING}:count(1)`);
});

test.tags("desktop");
test("Muted push-to-talk with the extension warns only once the key repeats", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    localStorage.setItem(
        makeRecordFieldLocalId(Settings.localId(), "usePushToTalk"),
        toRawValue(true)
    );
    freezeTime();
    await startCall(channelId);
    const pressExtensionKey = () =>
        window.dispatchEvent(
            new MessageEvent("message", {
                data: { from: "discuss-push-to-talk", type: "push-to-talk-pressed" },
                origin: location.origin,
                source: window,
            })
        );
    await contains(".o-discuss-CallActionList button[title='Mute']:count(1)").click();
    pressExtensionKey();
    // The first press skips the warning, it starts on the key repeat.
    await advanceTime(PTT_MUTED_WARNING_DELAY);
    // The badge shows immediately, unlike the popover.
    expect(PTT_MUTED_BADGE).toHaveCount(0);
    const keyRepeat = setInterval(pressExtensionKey, 100);
    await advanceTime(PTT_MUTED_WARNING_DELAY + 100);
    clearInterval(keyRepeat);
    await waitFor(`${PTT_MUTED_BADGE}:count(1)`);
    await waitFor(`${PTT_MUTED_WARNING}:count(1)`);
});
