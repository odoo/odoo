import {
    voiceRecorderType,
    VoiceWaveform,
} from "@mail/discuss/voice_message/common/voice_recorder";
import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";

import {
    Component,
    computed,
    onMounted,
    onPatched,
    onWillUnmount,
    signal,
    types,
    useOnChange,
    usePlugin,
} from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { user } from "@web/core/user";

export const SILENCE_TIMEOUT = 30000;
export const LAST_WORDS_TIMEOUT = 3000;
const FAILURES = {
    aborted: "", // the browser runs one dictation at a time
    "language-not-supported": _t("Your language is not supported by dictation."),
    network: _t("The speech recognition service could not be reached."),
    "not-allowed": _t("Dictation is not allowed in this browser."),
    "service-not-allowed": _t("Dictation is not allowed in this browser."),
};

export function getSpeechRecognition() {
    return window.SpeechRecognition || window.webkitSpeechRecognition;
}

export class VoiceDictation extends Component {
    static components = { VoiceWaveform };
    static template = "mail.VoiceDictation";

    props = usePropsPlus({
        canKeepRecording: types.boolean(),
        draft: types.object({ before: types.string(), after: types.string() }),
        onEnd: types.function([types.string()]),
        recorder: propStatic(voiceRecorderType),
    });
    notification = usePlugin(NotificationPlugin);
    doneRef = signal.ref(HTMLButtonElement);
    transcriptEndRef = signal.ref(HTMLSpanElement);
    finishing = signal(false);
    transcript = signal("");
    pendingTranscript = signal("");
    text = computed(() =>
        `${this.transcript()} ${this.pendingTranscript()}`.replace(/\s+/g, " ").trim()
    );
    previousTranscript = "";
    /** @type {string|undefined} */
    error;
    /** @type {Promise<void>|undefined} settled once the recorder has started or failed to */
    recorderStarted;
    /** @type {SpeechRecognition|undefined} undefined once the dictation is over */
    session = Object.assign(new (getSpeechRecognition())(), {
        continuous: true,
        interimResults: true,
        lang: user.lang,
        onend: () => this.onSessionEnd(),
        onerror: (ev) => this.onSessionError(ev),
        onresult: (ev) => this.onSessionResult(ev),
    });
    /** @type {number|undefined} */
    timeout;

    setup() {
        useOnChange(
            () => [this.props.recorder.recording],
            (isRecording) => (isRecording ? this.waitForWords() : this.stop()),
            { initialRun: false }
        );
        const showTranscriptEnd = () =>
            this.transcriptEndRef().scrollIntoView({ block: "nearest", container: "nearest" });
        onMounted(async () => {
            this.doneRef().focus(); // unlike `useAutofocus`, also next to an open dialog
            showTranscriptEnd();
            this.session.start();
            this.recorderStarted = this.props.recorder.onClick();
            await this.recorderStarted;
            if (!this.props.recorder.recording) {
                this.stop();
            }
        });
        onPatched(showTranscriptEnd);
        onWillUnmount(() => {
            if (this.session) {
                this.end();
            }
        });
    }

    canSwitchToVoiceMessage() {
        return this.props.recorder.recording && this.props.canKeepRecording;
    }

    waitForWords() {
        if (this.finishing()) {
            return;
        }
        this.endAfter(
            SILENCE_TIMEOUT,
            _t(
                "Dictation stopped because it heard no words. If you were speaking, check your microphone."
            )
        );
    }

    endAfter(delay, failure) {
        clearTimeout(this.timeout);
        this.timeout = setTimeout(() => this.end(failure), delay);
    }

    onSessionError({ error }) {
        if (error !== "no-speech") {
            this.error = error;
        }
    }

    onSessionResult({ results }) {
        if (!this.session) {
            return;
        }
        const getTranscript = (isFinal) =>
            Array.from(results)
                .filter((result) => result.isFinal === isFinal)
                .map((result) => result[0].transcript)
                .join("");
        this.transcript.set(this.previousTranscript + getTranscript(true));
        this.pendingTranscript.set(getTranscript(false));
        this.waitForWords();
    }

    async onSessionEnd() {
        if (this.error) {
            await this.recorderStarted;
        }
        if (!this.session) {
            return;
        }
        if (this.error || this.finishing()) {
            this.end(this.error && (FAILURES[this.error] ?? _t("Speech recognition failed.")));
            return;
        }
        // The browser ends a session after a silence, even a continuous one.
        this.previousTranscript = `${this.text()} `;
        this.session.start();
    }

    stop() {
        if (!this.session) {
            return;
        }
        this.finishing.set(true);
        this.endAfter(LAST_WORDS_TIMEOUT, _t("The speech recognition service did not answer."));
        this.session.stop();
    }

    /** @param {string} [failure] reason to show to the user */
    end(failure) {
        const text = this.text();
        const canGoOn =
            failure && this.error && !text && !this.finishing() && this.canSwitchToVoiceMessage();
        // Otherwise the recorder already reported why it stopped.
        if (failure && this.props.recorder.recording && (this.error || !text)) {
            const message = canGoOn
                ? _t("%(failure)s Keep speaking to record a voice message.", { failure })
                : failure;
            this.notification.add(message, { type: "warning" });
        }
        if (!canGoOn) {
            this.props.recorder.cancelRecording();
        }
        this.close(text);
    }

    discard() {
        this.props.recorder.cancelRecording();
        this.close();
    }

    onKeydown(ev) {
        if (ev.key === "Escape") {
            ev.stopPropagation();
            this.discard();
        }
    }

    close(text = "") {
        clearTimeout(this.timeout);
        this.session?.abort();
        this.session = undefined;
        this.props.onEnd(text);
    }
}
