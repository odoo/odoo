import {
    Component,
    onMounted,
    onPatched,
    onWillUnmount,
    proxy,
    signal,
    types,
    useProps,
} from "@odoo/owl";

import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { delay } from "@web/core/utils/concurrency";

const SILENCE_TIMEOUT_MS = 30000;
const RECOGNITION_END_TIMEOUT_MS = 3000;

export class VoiceDictation extends Component {
    static template = "mail.VoiceDictation";

    props = useProps({
        canSwitchToVoiceMessage: types.boolean(),
        draft: types.object({ before: types.string(), after: types.string() }),
        onDiscard: types.function([]),
        onSwitchToVoiceMessage: types.function([]),
        recorder: types.object({
            elapsed: types.string(),
            limit: types.string(),
            limitWarning: types.boolean(),
            volumeLevels: types.array(types.number()),
            volumeLevelsOffset: types.number(),
        }),
        state: types.object({
            finishing: types.boolean(),
            listening: types.boolean(),
            stop: types.function([]),
            pendingTranscript: types.string(),
            transcript: types.string(),
        }),
    });
    doneRef = signal.ref(HTMLButtonElement);
    transcriptRef = signal.ref(HTMLDivElement);

    setup() {
        onMounted(() => this.doneRef()?.focus());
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
            this.props.onDiscard();
        }
    }

    discardTitle() {
        return _t("Discard (%(keyboard_command)s)", { keyboard_command: "Esc" });
    }

    doneTitle() {
        return _t("Done (%(keyboard_command)s)", { keyboard_command: "Enter" });
    }
}

/**
 * @param {SpeechRecognitionErrorEvent} [error]
 * @param {boolean} hasTimedOut
 * @returns {string} why the speech could not be converted, empty when nothing failed
 */
function getFailureReason(error, hasTimedOut) {
    switch (error?.error) {
        case "audio-capture":
        case "not-allowed":
            // The recorder already reports the microphone issues.
            return "";
        case "service-not-allowed":
            return _t("Dictation is not allowed in this browser.");
        case "network":
            return _t("The speech recognition service could not be reached.");
        case "language-not-supported":
            return _t("Your language is not supported by dictation.");
        case undefined:
        case "no-speech":
            return hasTimedOut ? _t("The speech recognition service did not answer.") : "";
        default:
            return _t("Speech recognition failed.");
    }
}

/**
 * @param {Object} params
 * @param {(result: {
 *     text: string,
 *     failure: string,
 *     hasTimedOut: boolean,
 *     isSilent: boolean,
 * }) => void} params.onEnd called once dictation stops, unless it is cancelled
 */
export function useVoiceDictation({ onEnd }) {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    /** @type {SpeechRecognition} */
    let recognition;
    /** @type {Promise<void>} */
    let recognitionEnded = Promise.resolve();
    /** @type {{ final: string, pending: string }[]} */
    let transcripts = [];
    /** @type {SpeechRecognitionErrorEvent|undefined} */
    let recognitionError;
    /** @type {number} */
    let silenceTimeout;
    let runId = 0;

    const state = proxy({
        isSupported: Boolean(SpeechRecognition),
        listening: false,
        finishing: false,
        transcript: "",
        pendingTranscript: "",
        start() {
            if (state.listening || state.finishing) {
                return;
            }
            runId++;
            transcripts = [];
            recognitionError = undefined;
            state.transcript = "";
            state.pendingTranscript = "";
            state.listening = true;
            resetSilenceTimeout();
            startSession();
        },
        stop() {
            return finish();
        },
        cancel() {
            runId++;
            clearTimeout(silenceTimeout);
            recognition?.abort();
            recognition = undefined;
            state.listening = false;
            state.finishing = false;
        },
    });
    onWillUnmount(() => state.cancel());

    async function finish({ isSilent = false } = {}) {
        if (!state.listening) {
            return;
        }
        const currentRunId = runId;
        state.listening = false;
        state.finishing = true;
        clearTimeout(silenceTimeout);
        recognition?.stop();
        recognition = undefined;
        const hasTimedOut = await Promise.race([
            recognitionEnded.then(() => false),
            delay(RECOGNITION_END_TIMEOUT_MS).then(() => true),
        ]);
        if (currentRunId !== runId) {
            return;
        }
        state.finishing = false;
        const text = joinTexts([state.transcript, state.pendingTranscript]);
        const failure = text || isSilent ? "" : getFailureReason(recognitionError, hasTimedOut);
        onEnd({ text, failure, hasTimedOut, isSilent: isSilent && !text });
    }

    function startSession() {
        const session = new SpeechRecognition();
        const sessionRunId = runId;
        const index = transcripts.push({ final: "", pending: "" }) - 1;
        const { promise, resolve } = Promise.withResolvers();
        let hasFailed = false;
        session.lang = user.lang;
        session.continuous = true;
        session.interimResults = true;
        session.onresult = (ev) => {
            if (sessionRunId !== runId) {
                return;
            }
            const results = Array.from(ev.results);
            transcripts[index] = {
                final: concatResults(results.filter((r) => r.isFinal)),
                pending: concatResults(results.filter((r) => !r.isFinal)),
            };
            state.transcript = joinTexts(transcripts.map((t) => t.final));
            state.pendingTranscript = joinTexts(transcripts.map((t) => t.pending));
            if (state.listening) {
                resetSilenceTimeout();
            }
        };
        session.onerror = (ev) => {
            if (sessionRunId !== runId) {
                return;
            }
            recognitionError = ev;
            hasFailed = ev.error !== "no-speech";
        };
        session.onend = () => {
            resolve();
            if (recognition !== session) {
                return;
            }
            if (hasFailed) {
                finish();
            } else {
                // The browser ends a session after a silence, even a continuous one.
                startSession();
            }
        };
        recognition = session;
        recognitionEnded = promise;
        session.start();
    }

    function resetSilenceTimeout() {
        clearTimeout(silenceTimeout);
        silenceTimeout = setTimeout(() => finish({ isSilent: true }), SILENCE_TIMEOUT_MS);
    }

    function concatResults(results) {
        // Each result carries its own leading space, in the languages that use spaces.
        return joinTexts([results.map((r) => r[0].transcript).join("")]);
    }

    function joinTexts(texts) {
        return texts.join(" ").replace(/\s+/g, " ").trim();
    }

    return state;
}
