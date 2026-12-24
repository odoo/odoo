import { computed, onWillUnmount, proxy, useOnChange, useScope } from "@odoo/owl";

import { CallPermissionDeniedDialog } from "@mail/discuss/call/common/call_permission_denied_dialog";
import { monitorAudio } from "@mail/utils/common/media_monitoring";
import { closeStream } from "@mail/utils/common/misc";
import { Mutex } from "@web/core/utils/concurrency";
import { useService } from "@web/core/utils/hooks";
import { useDebounced } from "@web/core/utils/timing";
import { url } from "@web/core/utils/urls";

/**
 * Plays the microphone back on the selected speakers whenever it would be open
 * in a call: above the voice activation threshold, or while the push-to-talk
 * key is held. During a call, the call is muted and deafened for the duration
 * of the test, then restored unless the user changed it meanwhile.
 */
export function useMicrophoneTest() {
    const store = useService("mail.store");
    const rtc = useService("discuss.rtc");
    const mutex = new Mutex();
    const scope = useScope();
    /** @type {HTMLAudioElement|undefined} */
    let audioEl;
    /** @type {{ hasDeafened: boolean, hasMuted: boolean }|undefined} */
    let callChanges;
    /** @type {Promise<Function|undefined>|undefined} */
    let monitorPromise;
    /** @type {number|undefined} */
    let releaseTimeout;
    /** @type {MediaStream|undefined} */
    let stream;
    const state = proxy({
        isAboveThreshold: false,
        isActionPending: false,
        isActive: false,
        isPttHeld: false,
        value: 0,
        level: computed(() => (store.settings.usePushToTalk && !state.isPttHeld ? 0 : state.value)),
        setPttHeld,
        toggle,
    });
    const isOpen = computed(
        () =>
            state.isActive &&
            (store.settings.usePushToTalk ? state.isPttHeld : state.isAboveThreshold)
    );
    function startMonitor() {
        monitorPromise = monitorAudio(stream.getAudioTracks()[0], {
            onThreshold: (isAboveThreshold) => (state.isAboveThreshold = isAboveThreshold),
            onTic: (value) => (state.value = value),
            volumeThreshold: store.settings.voiceActivationThreshold,
        }).catch(() => {
            state.isAboveThreshold = true;
        });
        return monitorPromise;
    }
    async function stopMonitor() {
        const disconnect = await monitorPromise;
        monitorPromise = undefined;
        await disconnect?.();
    }
    /** @returns {Promise<boolean>} */
    async function openMicrophone() {
        try {
            stream = await navigator.mediaDevices.getUserMedia({
                audio: store.settings.audioConstraints,
            });
        } catch {
            store.dialog.add(CallPermissionDeniedDialog, { permissionType: "microphone" });
            return false;
        }
        audioEl = new window.Audio();
        audioEl.muted = !isOpen();
        audioEl.srcObject = stream;
        await Promise.all([
            audioEl.setSinkId?.(store.settings.audioOutputDeviceId).catch(() => {}),
            startMonitor(),
        ]);
        audioEl.play().catch(() => {});
        return true;
    }
    async function closeMicrophone() {
        await stopMonitor();
        closeStream(stream);
        stream = undefined;
        if (audioEl) {
            audioEl.srcObject = null;
            audioEl = undefined;
        }
    }
    async function start() {
        if (!(await openMicrophone())) {
            return;
        }
        if (scope.isDestroyed()) {
            await closeMicrophone();
            return;
        }
        const session = rtc.selfSession;
        if (session) {
            callChanges = { hasDeafened: false, hasMuted: false };
            if (!session.is_muted) {
                await rtc.mute();
                callChanges.hasMuted = true;
            }
            if (!session.is_deaf) {
                await rtc.deafen();
                callChanges.hasDeafened = true;
            }
        }
        state.isActive = true;
    }
    async function stop() {
        clearTimeout(releaseTimeout);
        Object.assign(state, {
            isAboveThreshold: false,
            isActive: false,
            isPttHeld: false,
            value: 0,
        });
        await closeMicrophone();
        const changes = callChanges;
        callChanges = undefined;
        if (!changes || !rtc.selfSession) {
            return;
        }
        if (changes.hasDeafened) {
            await rtc.undeafen();
        }
        if (changes.hasMuted) {
            await rtc.unmute();
        }
    }
    function stopIfActive() {
        return mutex.exec(() => state.isActive && stop());
    }
    function toggle() {
        if (state.isActionPending) {
            return;
        }
        state.isActionPending = true;
        return mutex.exec(async () => {
            try {
                await (state.isActive ? stop() : start());
            } finally {
                state.isActionPending = false;
            }
        });
    }
    /** @param {boolean} isHeld */
    function setPttHeld(isHeld) {
        if (!state.isActive) {
            return;
        }
        clearTimeout(releaseTimeout);
        if (isHeld) {
            state.isPttHeld = true;
            return;
        }
        releaseTimeout = setTimeout(() => (state.isPttHeld = false), rtc.getPttReleaseDelay());
    }
    const restartMonitor = useDebounced(
        () =>
            mutex.exec(async () => {
                if (state.isActive) {
                    await stopMonitor();
                    await startMonitor();
                }
            }),
        500
    );
    useOnChange(
        () => [store.settings.voiceActivationThreshold],
        () => {
            restartMonitor();
        },
        { initialRun: false }
    );
    useOnChange(
        () => [store.settings.audioInputDeviceId],
        () => {
            mutex.exec(async () => {
                if (!state.isActive) {
                    return;
                }
                await closeMicrophone();
                if (!(await openMicrophone())) {
                    await stop();
                }
            });
        },
        { initialRun: false }
    );
    useOnChange(
        () => [store.settings.audioOutputDeviceId],
        (deviceId) => {
            audioEl?.setSinkId?.(deviceId).catch(() => {});
        },
        { initialRun: false }
    );
    useOnChange(
        () => [isOpen()],
        (isMicOpen) => {
            if (audioEl) {
                audioEl.muted = !isMicOpen;
            }
        },
        { initialRun: false }
    );
    useOnChange(
        () => [rtc.selfSession, Boolean(rtc.selfSession?.is_muted && rtc.selfSession.is_deaf)],
        (session, isSilenced) => {
            if (!session) {
                // clear the test's changes once the user leaves the call
                callChanges = undefined;
                return;
            }
            if (!callChanges && state.isActive) {
                // stop the test if the user joins a call during it
                stopIfActive();
            }
            if (callChanges && !isSilenced) {
                // stop the test but keep the mute and deafen the user changed meanwhile
                callChanges = undefined;
                stopIfActive();
            }
        },
        { initialRun: false }
    );
    onWillUnmount(stopIfActive);
    return state;
}

/**
 * Plays a short sound once on the selected speakers.
 */
export function useSpeakerTest() {
    const store = useService("mail.store");
    let audio;
    const state = proxy({ isActive: false, toggle });
    function stop() {
        audio?.pause();
        state.isActive = false;
    }
    async function play() {
        if (!audio) {
            audio = new window.Audio();
            const ext = audio.canPlayType("audio/ogg; codecs=vorbis") ? ".ogg" : ".mp3";
            audio.src = url(`/mail/static/src/audio/ting${ext}`);
            audio.volume = 0.75;
            audio.addEventListener("ended", stop);
        }
        audio.currentTime = 0;
        state.isActive = true;
        await audio.setSinkId?.(store.settings.audioOutputDeviceId).catch(() => {});
        if (state.isActive) {
            audio.play().catch((error) => {
                if (error.name !== "AbortError") {
                    stop();
                }
            });
        }
    }
    function toggle() {
        return state.isActive ? stop() : play();
    }
    onWillUnmount(stop);
    return state;
}
