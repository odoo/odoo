import { loadBundle } from "@web/core/assets";
import { registry } from "@web/core/registry";
import { memoize } from "@web/core/utils/functions";
import { clamp } from "@web/core/utils/numbers";

const SILENCE_DECIBELS = -50;

const loader = {
    loadLamejs: memoize(() => loadBundle("mail.assets_lamejs")),
};

export async function loadLamejs() {
    try {
        await loader.loadLamejs();
    } catch {
        // Could be intentional (tour ended successfully while lamejs still loading)
    }
}

/**
 * @param {number} seconds
 * @returns {string} the duration as "mm : ss"
 */
export function formatVoiceTime(seconds) {
    const second = Math.floor(seconds % 60);
    const minute = Math.floor(seconds / 60);
    return `${String(minute).padStart(2, "0")} : ${String(second).padStart(2, "0")}`;
}

/** @param {Float32Array} samples */
export function getVolumePeak(samples) {
    let volumePeak = 0;
    for (let index = 0; index < samples.length; index++) {
        const volume = Math.abs(samples[index]);
        if (volume > volumePeak) {
            volumePeak = volume;
        }
    }
    return volumePeak;
}

/**
 * @param {number} volumePeak
 * @returns {number} the loudness between 0 (silence) and 1
 */
export function getVolumeLevel(volumePeak) {
    return clamp(1 - (20 * Math.log10(volumePeak)) / SILENCE_DECIBELS, 0, 1);
}

export class VoiceMessageService {
    constructor(env) {
        /** @type {import("@mail/discuss/voice_message/common/voice_player").VoicePlayer} */
        this.activePlayer = null;
    }
}

export const voiceMessageService = {
    start(env) {
        return new VoiceMessageService(env);
    },
};

registry.category("services").add("discuss.voice_message", voiceMessageService);
