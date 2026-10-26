import {
    Component,
    onMounted,
    onWillUnmount,
    proxy,
    signal,
    types,
    useOnChange,
    usePlugin,
    useProps,
} from "@odoo/owl";

import { CallPermissionDeniedDialog } from "@mail/discuss/call/common/call_permission_denied_dialog";
import {
    formatVoiceTime,
    getVolumeLevel,
    getVolumePeak,
    loadLamejs,
} from "@mail/discuss/voice_message/common/voice_message_service";
import { propStatic, usePropsPlus } from "@mail/utils/common/hooks";
import { closeStream } from "@mail/utils/common/misc";
import { isEditableTarget } from "@web/core/hotkeys/hotkey_utils";
import { _t } from "@web/core/l10n/translation";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { useService } from "@web/core/utils/hooks";
import { Mp3Encoder } from "./mp3_encoder";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";

/** @typedef {import("@mail/discuss/call/common/rtc_service").ContextOptions} ContextOptions */

const VOLUME_LEVEL_HISTORY_SIZE = 24;
const BAR_DURATION = 80;

export const voiceRecorderType = types.object({
    cancelRecording: types.function([]),
    elapsed: types.string(),
    limitWarning: types.boolean(),
    onClick: types.function([], types.promise()),
    recording: types.boolean(),
    volumeLevels: types.array(types.number()),
});

export class VoiceWaveform extends Component {
    static template = "mail.VoiceWaveform";

    props = usePropsPlus({ recorder: propStatic(voiceRecorderType) });
    barsRef = signal.ref(HTMLDivElement);

    setup() {
        useOnChange(
            () => [this.props.recorder.volumeLevels],
            () =>
                this.barsRef()?.animate(
                    { transform: [`translateX(${100 / VOLUME_LEVEL_HISTORY_SIZE}%)`, "none"] },
                    BAR_DURATION
                ),
            { initialRun: false }
        );
    }
}

export class VoiceRecorder extends Component {
    static components = { VoiceWaveform };
    static template = "mail.VoiceRecorder";

    setup() {
        super.setup(...arguments);
        this.store = useService("mail.store");
        this.props = useProps({
            composer: types.instanceOf(this.store["Composer"]),
            state: voiceRecorderType,
        });
        this.stopRef = signal.ref(HTMLButtonElement);
        onMounted(() => {
            if (!isEditableTarget(this.stopRef().ownerDocument.activeElement)) {
                this.stopRef().focus();
            }
        });
    }

    onKeydown(ev) {
        if (ev.key === "Escape") {
            ev.stopPropagation();
            this.props.state.cancelRecording();
        }
    }

    get title() {
        return _t("Stop Recording");
    }
    get cancelTitle() {
        return _t("Discard (Esc)");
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
 * @param {ContextOptions} [options]
 */
export function useVoiceRecorder(params = {}, options = {}) {
    const maxDuration = params.maxDuration ?? 60;
    const onRecordReady = params.onRecordReady;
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
    let barVolumePeak = 0;
    let lastBarTimeStamp = 0;
    let startId = 0;

    const state = proxy({
        limitWarning: false,
        isActionPending: false,
        recording: false,
        elapsed: formatVoiceTime(0),
        volumeLevels: Array.from({ length: VOLUME_LEVEL_HISTORY_SIZE }, () => 0),
        async onClick() {
            if (state.isActionPending) {
                return;
            }
            if (state.recording) {
                return stopRecording();
            }
            const id = ++startId;
            return startRecording(id).catch(() => {
                if (id === startId) {
                    cleanUp();
                    notification.add(_t("The microphone could not be used."), { type: "warning" });
                }
            });
        },
        /**
         * Stops the recording without uploading the file
         */
        cancelRecording() {
            cleanUp();
        },
    });
    const dialog = usePlugin(DialogPlugin);
    const notification = usePlugin(NotificationPlugin);
    const store = useService("mail.store");
    const config = { bitRate: 128 }; // 128 or 160 kbit/s – mid-range bitrate quality
    onWillUnmount(() => {
        if (state.recording) {
            notification.add(_t("Voice recording stopped"), { type: "warning" });
            stopRecording();
        } else {
            cleanUp();
        }
    });

    function filename() {
        return (
            "Voice-" +
            new Date().toISOString().split("T")[0] +
            "-" +
            Math.floor(Math.random() * 100000) +
            ".mp3"
        );
    }

    async function startRecording(id) {
        state.isActionPending = true;
        if (!microphone) {
            try {
                const sourceWindow = options.rootRef?.()?.ownerDocument?.defaultView || window;
                const stream = await sourceWindow.navigator.mediaDevices.getUserMedia({
                    audio: store.settings.audioConstraints,
                });
                if (id !== startId) {
                    closeStream(stream);
                    return;
                }
                microphone = stream;
            } catch {
                if (id !== startId) {
                    return;
                }
                dialog.add(
                    CallPermissionDeniedDialog,
                    { permissionType: "microphone" },
                    { rootRef: options.rootRef }
                );
                state.isActionPending = false;
                return;
            }
        }
        audioContext = new window.AudioContext();

        await loadLamejs();
        await audioContext.audioWorklet.addModule("/discuss/voice/worklet_processor");
        if (id !== startId) {
            return;
        }
        state.recording = true;
        processor = new window.AudioWorkletNode(audioContext, "processor");
        processor.port.onmessage = (e) => {
            if (state.recording && !startTimeStamp) {
                startTimeStamp = e.timeStamp;
            }
            if (!startTimeStamp) {
                return;
            }
            const elapsedSeconds = Math.floor((e.timeStamp - startTimeStamp) / 1000);
            let elapsed = formatVoiceTime(elapsedSeconds);
            if (elapsedSeconds > maxDuration - 5 && elapsedSeconds < maxDuration) {
                state.limitWarning = true;
                elapsed += ` / ${formatVoiceTime(maxDuration)}`;
            }
            state.elapsed = elapsed;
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
                stopRecording();
                return;
            }
            if (!e.data) {
                return;
            }
            _encode(e.data);
            barVolumePeak = Math.max(barVolumePeak, getVolumePeak(e.data));
            if (e.timeStamp - lastBarTimeStamp >= BAR_DURATION) {
                lastBarTimeStamp = e.timeStamp;
                state.volumeLevels = [
                    ...state.volumeLevels.slice(1),
                    getVolumeLevel(barVolumePeak),
                ];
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
     * @returns {Promise} a promise that resolves when the recording
     * is finished and the file upload has been initiated
     */
    function stopRecording() {
        const promise = getMp3()
            .then((buffer) => {
                const file = _makeFile(buffer, "audio/mp3");
                if (file.size === 0) {
                    return;
                }
                return onRecordReady(file);
            })
            .catch(() => {});
        cleanUp();
        return promise;
    }

    function cleanUp() {
        startId++;
        state.isActionPending = false;
        // Clean up the Web Audio API resources.
        streamSource?.disconnect();
        processor?.disconnect();
        audioContext?.close();
        audioContext = undefined;

        startTimeStamp = false;
        closeStream(microphone);
        microphone = null;
        state.elapsed = formatVoiceTime(0);
        state.volumeLevels = Array.from({ length: VOLUME_LEVEL_HISTORY_SIZE }, () => 0);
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
