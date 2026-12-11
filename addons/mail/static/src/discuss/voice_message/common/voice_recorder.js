import {
    Component,
    onMounted,
    onPatched,
    onWillUnmount,
    proxy,
    signal,
    types,
    usePlugin,
    useProps,
    useScope,
} from "@odoo/owl";

import { CallPermissionDeniedDialog } from "@mail/discuss/call/common/call_permission_denied_dialog";
import {
    formatVoiceTime,
    getVolumeLevel,
    getVolumePeak,
    loadLamejs,
} from "@mail/discuss/voice_message/common/voice_message_service";
import { _t } from "@web/core/l10n/translation";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { Mp3Encoder } from "./mp3_encoder";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";

/** @typedef {import("@mail/discuss/call/common/rtc_service").ContextOptions} ContextOptions */

// Used to draw the live waveform while recording, kept in sync with the CSS scroll duration.
// A bar every 80ms gives 2-3 bars per syllable (speech is ~4-5 syllables/s), and 24 bars show
// the last 2 seconds.
const VOLUME_LEVEL_HISTORY_SIZE = 24;
const BAR_DURATION_MS = 80;
// Used to wait for the last words once the recording stops: the speech service answers within
// a second, so the 3 seconds only matter when it hangs, where they keep the composer usable.
const RECOGNITION_END_TIMEOUT_MS = 3000;

export class VoiceRecorder extends Component {
    static template = "mail.VoiceRecorder";

    setup() {
        super.setup(...arguments);
        this.store = useService("mail.store");
        this.props = useProps({
            composer: types.instanceOf(this.store["Composer"]),
            state: types.object({
                canStopAsText: types.boolean(),
                cancelRecording: types.function([]),
                elapsed: types.string(),
                interimTranscript: types.string(),
                isActionPending: types.boolean(),
                limit: types.string(),
                limitWarning: types.boolean(),
                onClick: types.function([]),
                stopAsText: types.function([]),
                transcribing: types.boolean(),
                transcript: types.string(),
                volumeLevels: types.array(types.number()),
                volumeLevelsOffset: types.number(),
            }),
        });
        this.stopRef = signal.ref(HTMLButtonElement);
        let hasFocusedStop = false;
        const focusStop = () => {
            if (!hasFocusedStop && !this.props.state.isActionPending) {
                hasFocusedStop = true;
                this.stopRef()?.focus();
            }
        };
        onMounted(focusStop);
        onPatched(focusStop);
        this.transcriptRef = signal.ref(HTMLDivElement);
        onPatched(() => {
            const transcriptEl = this.transcriptRef();
            if (transcriptEl) {
                transcriptEl.scrollTop = transcriptEl.scrollHeight;
            }
        });
    }

    /** @param {KeyboardEvent} ev */
    onKeydown(ev) {
        if (ev.key === "Escape") {
            ev.preventDefault();
            ev.stopPropagation();
            this.props.state.cancelRecording();
        }
    }

    get isDisabled() {
        return this.props.state.isActionPending || this.props.state.transcribing;
    }

    get title() {
        return _t("Stop Recording");
    }
    get textTitle() {
        return _t("Insert as Text");
    }
    get voiceTitle() {
        return _t("Keep as Voice Message");
    }
    get cancelTitle() {
        return _t("Discard (%(keyboard_command)s)", { keyboard_command: "Esc" });
    }
}

/**
 * @param {SpeechRecognitionErrorEvent|Error} [error] the last error of the speech recognition
 * @param {Object} [options]
 * @param {boolean} [options.hasTimedOut=false] whether the speech service did not end in time
 * @returns {string} why the speech could not be converted to text
 */
function getRecognitionErrorMessage(error, { hasTimedOut = false } = {}) {
    if (!error) {
        return hasTimedOut
            ? _t("The speech recognition service did not answer.")
            : _t("No speech was detected.");
    }
    switch (error.error) {
        case "no-speech":
            return _t("No speech was detected.");
        case "audio-capture":
            return _t("The microphone could not be used.");
        case "not-allowed":
        case "service-not-allowed":
            return _t("Speech recognition is not allowed in this browser.");
        case "network":
            return _t("The speech recognition service could not be reached.");
        case "language-not-supported":
            return _t("Your language is not supported by speech recognition.");
        default:
            return error.message || _t("Speech recognition failed.");
    }
}

export const patchable = {
    makeFile(file) {
        return file;
    },
};

/**
 * @param {Object} [params={}]
 * @param {number} [params.maxDuration=60] Maximum recording duration in seconds.
 * @param {Function} params.onRecordReady Callback when recording is finished.
 * @param {Function} [params.onTextReady] Callback with the text, when recording is finished and
 * converted to text. Without it, the recording is only kept as a voice message.
 * @param {ContextOptions} [options]
 */
export function useVoiceRecorder(params = {}, options = {}) {
    const maxDuration = params.maxDuration ?? 60;
    const scope = useScope();
    const onRecordReady = params.onRecordReady;
    const onTextReady = params.onTextReady;
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    /** @type {MediaStream} */
    let microphone;
    /** @type {number} */
    let startTimeStamp;
    /** @type {AudioContext} */
    let audioContext;
    /** @type {MediaStreamAudioSourceNode} */
    let streamSource;
    /** @type {AudioWorkletNode} */
    let processor;
    /** @type {Mp3Encoder} */
    let encoder;
    /** @type {number} */
    let barVolumePeak;
    /** @type {number} */
    let lastBarTimeStamp;
    /** @type {SpeechRecognition} */
    let recognition;
    /** @type {Promise<void>} */
    let recognitionEnded = Promise.resolve();
    /** @type {{ final: string, interim: string }[]} */
    let transcripts = [];
    /** @type {SpeechRecognitionErrorEvent|Error|undefined} */
    let recognitionError;

    const state = proxy({
        canStopAsText: Boolean(onTextReady && SpeechRecognition),
        transcript: "",
        interimTranscript: "",
        limitWarning: false,
        isActionPending: false,
        recording: false,
        transcribing: false,
        elapsed: formatVoiceTime(0),
        limit: formatVoiceTime(maxDuration),
        volumeLevels: [],
        volumeLevelsOffset: 0,
        onClick() {
            if (state.isActionPending) {
                return;
            }
            if (state.recording) {
                return stopRecording();
            } else {
                return startRecording();
            }
        },
        stopAsText() {
            if (state.recording && !state.isActionPending) {
                return stopRecording({ asText: true });
            }
        },
        /**
         * Stops the recording without uploading the file
         */
        cancelRecording() {
            if (state.recording && !state.isActionPending) {
                cleanUp();
            }
        },
    });
    const dialog = usePlugin(DialogPlugin);
    const notification = usePlugin(NotificationPlugin);
    const store = useService("mail.store");
    const config = { bitRate: 128 }; // 128 or 160 kbit/s – mid-range bitrate quality
    onWillUnmount(() => {
        if (state.recording && !state.isActionPending) {
            notification.add(_t("Voice recording stopped"), { type: "warning" });
            stopRecording();
        } else {
            cleanUp();
        }
    });

    /**
     * Transcribes the speech while recording. The browser ends a session by itself after a
     * silence (Chrome Android ignores `continuous`), so a new one starts until the recording
     * stops, unless the session failed.
     */
    function startTranscription() {
        if (!state.canStopAsText) {
            return;
        }
        const session = new SpeechRecognition();
        const index = transcripts.push({ final: "", interim: "" }) - 1;
        let hasFailed = false;
        session.lang = user.lang;
        session.continuous = true;
        session.interimResults = true;
        session.onresult = (ev) => {
            const results = Array.from(ev.results);
            // The results of a session carry their own spaces: none between Chinese words.
            transcripts[index] = {
                final: concatResults(results.filter((r) => r.isFinal)),
                interim: concatResults(results.filter((r) => !r.isFinal)),
            };
            state.transcript = joinTexts(transcripts.map((t) => t.final));
            state.interimTranscript = joinTexts(transcripts.map((t) => t.interim));
        };
        session.onerror = (ev) => {
            recognitionError = ev;
            hasFailed = ev.error !== "no-speech";
        };
        recognitionEnded = new Promise((resolve) => {
            session.onend = () => {
                if (recognition === session && !hasFailed) {
                    startTranscription();
                }
                resolve();
            };
        });
        recognition = session;
        try {
            session.start();
        } catch (error) {
            recognitionError = error;
            recognition = undefined;
            recognitionEnded = Promise.resolve();
        }
    }

    /**
     * @param {SpeechRecognitionResult[]} results
     * @returns {string}
     */
    function concatResults(results) {
        return joinTexts([results.map((r) => r[0].transcript).join("")]);
    }

    /**
     * @param {string[]} texts
     * @returns {string} the texts joined by single spaces
     */
    function joinTexts(texts) {
        return texts.join(" ").replace(/\s+/g, " ").trim();
    }

    /**
     * @param {Int8Array[]} buffer the recorded MP3 chunks
     * @returns {Promise} a promise that resolves when the text has been given to `onTextReady`
     */
    async function transcribe(buffer) {
        state.transcribing = true;
        try {
            const hasTimedOut = await Promise.race([
                recognitionEnded.then(() => false),
                new Promise((resolve) =>
                    setTimeout(() => resolve(true), RECOGNITION_END_TIMEOUT_MS)
                ),
            ]);
            const text = joinTexts([state.transcript, state.interimTranscript]);
            if (scope.isDestroyed()) {
                return;
            }
            state.transcribing = false;
            if (text) {
                return onTextReady(text);
            }
            const file = _makeFile(buffer, "audio/mp3");
            const reason = getRecognitionErrorMessage(recognitionError, { hasTimedOut });
            if (!file.size) {
                notification.add(_t("Could not convert to text: %(reason)s", { reason }), {
                    type: "warning",
                });
                return;
            }
            notification.add(
                _t(
                    "Could not convert to text: %(reason)s The recording was kept as a voice message.",
                    { reason }
                ),
                { type: "warning" }
            );
            return onRecordReady(file);
        } finally {
            state.transcribing = false;
        }
    }

    function filename() {
        return (
            "Voice-" +
            new Date().toISOString().split("T")[0] +
            "-" +
            Math.floor(Math.random() * 100000) +
            ".mp3"
        );
    }

    async function startRecording() {
        state.isActionPending = true;
        if (!microphone) {
            try {
                const sourceWindow = options.rootRef?.()?.ownerDocument?.defaultView || window;
                microphone = await sourceWindow.navigator.mediaDevices.getUserMedia({
                    audio: store.settings.audioConstraints,
                });
                if (scope.isDestroyed()) {
                    cleanUp();
                    return;
                }
            } catch {
                dialog.add(
                    CallPermissionDeniedDialog,
                    { permissionType: "microphone" },
                    { rootRef: options.rootRef }
                );
                state.isActionPending = false;
                return;
            }
        }
        state.elapsed = formatVoiceTime(0);
        state.recording = true;
        transcripts = [];
        recognitionError = undefined;
        state.transcript = "";
        state.interimTranscript = "";
        startTranscription();
        state.volumeLevels = Array.from({ length: VOLUME_LEVEL_HISTORY_SIZE }, () => 0);
        state.volumeLevelsOffset = 0;
        barVolumePeak = 0;
        lastBarTimeStamp = 0;
        audioContext = new window.AudioContext();

        await loadLamejs();
        await audioContext.audioWorklet.addModule("/discuss/voice/worklet_processor");
        if (scope.isDestroyed()) {
            return;
        }
        processor = new window.AudioWorkletNode(audioContext, "processor");
        processor.port.onmessage = (e) => {
            if (state.recording && !startTimeStamp) {
                startTimeStamp = e.timeStamp;
            }
            if (!startTimeStamp) {
                return;
            }
            const elapsedSeconds = Math.floor((e.timeStamp - startTimeStamp) / 1000);
            state.elapsed = formatVoiceTime(elapsedSeconds);
            if (elapsedSeconds > maxDuration - 5 && elapsedSeconds < maxDuration) {
                state.limitWarning = true;
            }
            if (elapsedSeconds >= maxDuration) {
                notification.add(
                    _t(
                        "The duration of voice messages is limited to %s minute(s).",
                        Math.round(maxDuration / 60)
                    ),
                    {
                        type: "warning",
                    }
                );
                stopRecording({ asText: state.canStopAsText });
                return;
            }
            if (!e.data) {
                return;
            }
            _encode(e.data);
            barVolumePeak = Math.max(barVolumePeak, getVolumePeak(e.data));
            if (e.timeStamp - lastBarTimeStamp >= BAR_DURATION_MS) {
                lastBarTimeStamp = e.timeStamp;
                state.volumeLevels = [
                    ...state.volumeLevels.slice(1),
                    getVolumeLevel(barVolumePeak),
                ];
                state.volumeLevelsOffset++;
                barVolumePeak = 0;
            }
        };
        streamSource = audioContext.createMediaStreamSource(microphone);

        // Start to get microphone data
        streamSource.connect(processor);
        processor.connect(audioContext.destination);
        config.sampleRate = audioContext.sampleRate;
        encoder = new Mp3Encoder(config);
        state.isActionPending = false;
    }

    function _encode(data) {
        encoder.encode(data);
    }

    function _getEncoderBuffer() {
        return encoder.finish();
    }

    function _makeFile(buffer, type) {
        return patchable.makeFile(new File(buffer, filename(), { type }));
    }

    /**
     * @param {Object} [options]
     * @param {boolean} [options.asText=false] whether to give the text instead of the recording
     * @returns {Promise} a promise that resolves when the recording
     * is finished and the file upload or the text has been given
     */
    function stopRecording({ asText = false } = {}) {
        const promise = asText ? transcribe(_getEncoderBuffer()) : sendRecording();
        cleanUp();
        return promise;
    }

    function sendRecording() {
        return getMp3()
            .then((buffer) => {
                const file = _makeFile(buffer, "audio/mp3");
                if (file.size === 0) {
                    return;
                }
                return onRecordReady(file);
            })
            .catch(() => {});
    }

    function cleanUp() {
        recognition?.stop();
        recognition = undefined;
        // Clean up the Web Audio API resources.
        streamSource?.disconnect();
        processor?.disconnect();
        if (audioContext && audioContext.state !== "closed") {
            // If all references using audioContext are destroyed, context is
            // closed automatically. DOMException is fired when trying to close again
            audioContext.close();
        }

        startTimeStamp = false;
        microphone?.getTracks().forEach((track) => track.stop());
        microphone = null;
        state.recording = false;
        state.limitWarning = false;
    }

    function getMp3() {
        const finalBuffer = _getEncoderBuffer();
        return new Promise((resolve, reject) => {
            if (finalBuffer.length === 0) {
                reject(new Error("No buffer to send"));
            } else {
                resolve(finalBuffer);
                encoder.clearBuffer();
            }
        });
    }

    return state;
}
