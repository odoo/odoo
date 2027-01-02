import { fields, Record } from "@mail/model/export";
import { BlurManager } from "@mail/discuss/call/common/blur_manager";
import { BusPlugin } from "@bus/services/bus_plugin";
import { PresencePlugin } from "@bus/services/presence_plugin";
import { DiscussP2PPlugin } from "@mail/discuss/call/common/discuss_p2p_plugin";
import { CallInvitationsPlugin } from "@mail/discuss/call/common/call_invitations";
import { CallPermissionDialog } from "@mail/discuss/call/common/call_permission_dialog";
import { CALL_GRID_LAYOUT } from "@mail/discuss/call/common/call_layout";
import { monitorAudio } from "@mail/utils/common/media_monitoring";
import { CallPermissionDeniedDialog } from "@mail/discuss/call/common/call_permission_denied_dialog";
import { rpc } from "@web/core/network/rpc";
import { assignDefined, closeStream } from "@mail/utils/common/misc";

import { markup, proxy, Resource, toRaw, usePlugin } from "@odoo/owl";

import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { DialogPlugin } from "@web/core/dialog/dialog_plugin";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { pick } from "@web/core/utils/objects";
import { debounce } from "@web/core/utils/timing";
import { loadBundle, loadJS } from "@web/core/assets";
import { memoize } from "@web/core/utils/functions";
import { htmlJoin, htmlSprintf } from "@web/core/utils/html";
import { url } from "@web/core/utils/urls";
import { isBrowserSafari, isMobileOS } from "@web/core/browser/feature_detection";
import { CallAction } from "@mail/discuss/call/common/call_actions";
import { ACTION_TAGS } from "@mail/core/common/action";
import { MailFullscreenPlugin } from "@mail/core/common/mail_fullscreen";
import { PttExtensionPlugin } from "@mail/discuss/call/common/ptt_extension_plugin";
import { PipPlugin } from "@mail/discuss/call/common/pip_plugin";
import { CONNECTION_TYPES } from "@mail/discuss/call/common/connection_types";
import { TalkingDetector } from "@mail/discuss/call/common/talking_detector";

let sequence = 1;
const getSequence = () => sequence++;

/**
 * @typedef {import("services").ServiceFactories} Services
 */

/**
 * @typedef {import("@mail/../lib/odoo_sfu/odoo_sfu").SFU_CLIENT_STATE} SfuClientState
 */

/**
 * @typedef {'camera' | 'screen' } VideoType
 */

/**
 * @typedef {'audio' | VideoType } StreamType
 */

/**
 * @typedef {object} DownloadStates
 * @property {boolean} [audio]
 * @property {boolean} [camera]
 * @property {boolean} [screen]
 */

/**
 * @typedef {object} CrossTabActions
 * @property {boolean} [is_muted]
 * @property {boolean} [is_deaf]
 * @property {boolean} [raisingHand]
 * @property {boolean} [pip]
 * @property {boolean} [isTalkWhileMutedSuggestionDisabled]
 * @property {boolean} [isTalkWhileMutedSuggestionDismissed]
 */

/**
 * @typedef {Object<string, (import("@mail/discuss/call/common/rtc_session_model").ServerSessionInfo|import("@mail/discuss/call/common/rtc_session_model").SessionInfo)>} SessionInfoMap
 */

/**
 * @typedef {Object} ContextOptions
 * @property {import("@odoo/owl").Signal<Element> | (() => Element)} [rootRef]
 */

/**
 * @typedef {Object} ToggleVideoOptions
 * @property {boolean} [force] if defined, bypass the toggle to force the state
 * @property {boolean} [refreshStream] if true, the stream be requested from the device again instead of
 *     potentially reusing the current stream.
 * @property {Window} [sourceWindow] the window to take the video from, e.g. the picture-in-picture
 *     window. Defaults to the main window.
 */

/**
 * @typedef {Object} SetVideoOptions
 * @property {boolean} [activateVideo=false]
 * @property {boolean} [refreshStream] whether we are requesting a new stream
 * @property {Window} [sourceWindow] the window to take the video from, e.g. the picture-in-picture
 *     window. Defaults to the main window.
 */

/**
 * @return {Promise<{ SfuClient: import("@mail/../lib/odoo_sfu/odoo_sfu").SfuClient, SFU_CLIENT_STATE: SfuClientState }>}
 */
const loadSfuAssets = memoize(async () => await loadBundle("mail.assets_odoo_sfu"));

/**
 *
 * @param {EventTarget} target
 * @param {string} event
 * @param {Function} f event listener callback
 * @return {Function} unsubscribe function
 */
function subscribe(target, event, f) {
    target.addEventListener(event, f);
    return () => target.removeEventListener(event, f);
}

export const PTT_RELEASE_DURATION = 200;
export const PTT_MUTED_WARNING_DELAY = 500;
const RECORDING_CONNECTION_TIMEOUT = 15_000;
const SW_MESSAGE_TYPE = {
    POST_RTC_LOGS: "POST_RTC_LOGS",
};

const SCREEN_CONFIG = {
    width: { max: 1920 },
    height: { max: 1080 },
    aspectRatio: 16 / 9,
    frameRate: {
        max: 24,
    },
};

const IS_CLIENT_RTC_COMPATIBLE = Boolean(window.RTCPeerConnection && window.MediaStream);
function GET_DEFAULT_ICE_SERVERS() {
    return [{ urls: ["stun:stun1.l.google.com:19302", "stun:stun2.l.google.com:19302"] }];
}
export const CROSS_TAB_HOST_MESSAGE = {
    PING: "PING", // signals that the host is still active
    UPDATE_REMOTE: "UPDATE_REMOTE", // sent with updated state of the remote rtc sessions of the call
    CLOSE: "CLOSE", // sent when the host ends the call
    PIP_CHANGE: "PIP_CHANGE", // sent when the host changes the pip mode
    TALK_WHILE_MUTED_SUGGESTION_CHANGE: "TALK_WHILE_MUTED_SUGGESTION_CHANGE", // sent when the host shows or hides the "talk while muted" suggestion
};
export const CROSS_TAB_CLIENT_MESSAGE = {
    INIT: "INIT", // sent by a tab to signal its presence and receive a state update
    REQUEST_ACTION: "REQUEST_ACTION", // request that an action be executed by the host (mute, deaf,...)
    LEAVE: "LEAVE", // request the host to leave the call
    UPDATE_VOLUME: "UPDATE_VOLUME", // sent by a tab to signal a volume change
};
export const CROSS_TAB_INIT_TIMEOUT = 2000;
const PING_INTERVAL = 30_000;
const UNAVAILABLE_AS_REMOTE = _t("This action can only be done in the call tab.");
const CALL_FULLSCREEN_ID = Symbol("CALL_FULLSCREEN");
/**
 * Meeting view state that {@link Rtc.viewToRestore} brings back when leaving the temporary mode
 * that replaced it (PIP or true browser fullscreen). The meeting view is always restored as the
 * full-window overlay, as re-entering browser fullscreen requires a user gesture we cannot trigger
 * programmatically.
 *
 * - `NONE`: there is nothing to restore.
 * - `FULLSCREEN`: the full-window overlay (browser header kept visible).
 *
 * @typedef {"none"|"fullscreen"} ViewToRestore
 */
const VIEW_TO_RESTORE = Object.freeze({
    NONE: "none",
    FULLSCREEN: "fullscreen",
});

/**
 * @param {Array<RTCIceServer & { url?: string }>} iceServers
 * @returns {Boolean}
 */
function hasTurn(iceServers) {
    return iceServers.some((server) =>
        [server.url, server.urls].flat().some((url) => url?.startsWith("turn:"))
    );
}

/**
 * Allows to use both peer to peer and SFU connections simultaneously, which makes it possible to
 * establish a connection with other call participants with the SFU when possible, and still handle
 * peer-to-peer for the participants who did not manage to establish a SFU connection.
 */
export class Network {
    /** @type {import("@mail/discuss/call/common/peer_to_peer").PeerToPeer} */
    p2p;
    /** @type {import("@mail/../lib/odoo_sfu/odoo_sfu").SfuClient} */
    sfu;
    /** @type {[{ name: string, f: EventListener }]} */
    _listeners = [];
    /**
     * @param {import("@mail/discuss/call/common/peer_to_peer").PeerToPeer} p2p
     * @param {import("@mail/../lib/odoo_sfu/odoo_sfu").SfuClient} [sfu]
     */
    constructor(p2p, sfu) {
        this.p2p = p2p;
        this.sfu = sfu;
    }

    /**
     * @param sessionId
     * @returns {{ type: StreamType, state: string }[]}
     */
    getSfuConsumerStats(sessionId) {
        const consumers = this.sfu?._consumers.get(sessionId);
        if (!consumers) {
            return [];
        }
        return Object.entries(consumers).map(([type, consumer]) => {
            let state = "active";
            if (!consumer) {
                state = "no consumer";
            } else if (consumer.closed) {
                state = "closed";
            } else if (consumer.paused) {
                state = "paused";
            } else if (!consumer.track) {
                state = "no track";
            } else if (!consumer.track.enabled) {
                state = "track disabled";
            } else if (consumer.track.muted) {
                state = "track muted";
            }
            return { type, state };
        });
    }

    /**
     * add a SFU to the network.
     * @param {import("@mail/../lib/odoo_sfu/odoo_sfu").SfuClient} sfu
     */
    addSfu(sfu) {
        if (this.sfu) {
            this.sfu.disconnect();
        }
        this.sfu = sfu;
    }
    removeSfu() {
        if (!this.sfu) {
            return;
        }
        for (const { name, f } of this._listeners) {
            this.sfu.removeEventListener(name, f);
        }
        this.sfu.disconnect();
    }
    /**
     * @param {string} name
     * @param {function} f
     * @override
     */
    addEventListener(name, f) {
        this._listeners.push({ name, f });
        this.p2p.addEventListener(name, f);
        this.sfu?.addEventListener(name, f);
    }
    /**
     * @param {StreamType} type
     * @param {MediaStreamTrack | null} track track to be sent to the other call participants,
     * not setting it will remove the track from the server
     */
    async updateUpload(type, track) {
        await Promise.all([
            this.sfu?.state === "connected" && this.sfu.updateUpload(type, track),
            this.p2p.updateUpload(type, track),
        ]);
    }
    /**
     * Stop or resume the consumption of tracks from the other call participants.
     *
     * @param {number} sessionId
     * @param {DownloadStates} states e.g: { audio: true, camera: false }
     */
    updateDownload(sessionId, states) {
        this.p2p.updateDownload(sessionId, states);
        this.sfu?.updateDownload(sessionId, states);
    }
    /**
     * Updates the server with the info of the session (isTalking, isCameraOn,...) so that it can broadcast it to the
     * other call participants.
     *
     * @param {import("@mail/discuss/call/common/rtc_session_model").SessionInfo} info
     * @param {Object} [options] see documentation of respective classes
     */
    updateInfo(info, options = {}) {
        this.p2p.updateInfo(info);
        this.sfu?.updateInfo(info, options);
    }
    disconnect() {
        for (const { name, f } of this._listeners.splice(0)) {
            this.p2p.removeEventListener(name, f);
            this.sfu?.removeEventListener(name, f);
        }
        this.p2p.disconnect();
        this.sfu?.disconnect();
    }
}

/**
 * @typedef {Object} SessionSubLogError
 * @property {string} name
 * @property {string} message
 * @property {string} [stack]
 */
/**
 * @typedef {Object} SessionSubLog
 * @property {string} event
 * @property {SessionSubLogError} [error]
 */
/**
 * @typedef {Object} SessionLog
 * @property {string} step
 * @property {string} state
 * @property {SessionSubLog[]} logs
 * @property {boolean} important
 * @property {string} [cause]
 * @property {string} [serverInfo]
 * @property {string} [level]
 */
/**
 * @typedef {Object} RtcLog
 * @property {Number} channelId
 * @property {Number} selfSessionId
 * @property {string} start
 * @property {string} [end]
 * @property {boolean} hasTurn
 * @property {Object<number, SessionLog>} entriesBySessionId
 */

export class Rtc extends Record {
    static singleton = true;

    /** @type {typeof CONNECTION_TYPES[keyof typeof CONNECTION_TYPES]} */
    connectionType;
    /** @type {ReturnType<debounce>} */
    updateAndBroadcastDebounce;
    isSendingCamera = false;
    isSendingScreen = false;
    /** @type {MediaStreamTrack} */
    micAudioTrack;
    isMicAudioTrackMuted = false;
    /** @type {MediaStreamTrack} */
    screenAudioTrack;
    /** @type {MediaStreamTrack} */
    audioTrack;
    /** @type {MediaStreamTrack} */
    cameraTrack;
    /** @type {MediaStreamTrack} */
    screenTrack;
    /** @type {MediaStream} */
    sourceCameraStream;
    /** @type {MediaStream} */
    sourceScreenStream;
    hasPendingRequest = false;
    /**
     * callback to properly end the audio monitoring.
     * If set it indicates that we are currently monitoring the local
     * micAudioTrack for the voice activation feature.
     *
     * @type {import("@mail/utils/common/media_monitoring").MonitorAudioReturnType}
     */
    disconnectAudioMonitor;
    disconnectMicAudioTrackListeners;
    /** @type {ReturnType<setTimeout>} */
    pttReleaseTimeout;
    /** @type {number|undefined} */
    pttMutedWarningTimeout;
    showPttMutedWarning = false;
    isPttMutedWarningDismissed = false;
    /**
     * Whether the network fell back to p2p mode in a SFU call.
     */
    fallbackMode = false;
    isPipMode = false;
    /**
     * Whether the user dismissed the "meeting ready" banner. Tracked on the call session rather
     * than the banner component so it stays dismissed for the whole call, even as the banner is
     * destroyed and recreated while toggling the meeting view.
     */
    isMeetingReadyBannerDismissed = false;
    /** Whether the meeting view is open (either as the full-window overlay or true browser fullscreen). */
    isFullscreen = false;
    /**
     * Meeting view state to restore when leaving the temporary mode that replaced it (PIP or true
     * browser fullscreen), or `NONE` when there is nothing to restore.
     *
     * @type {ViewToRestore}
     */
    viewToRestore = VIEW_TO_RESTORE.NONE;
    can_record_audio = false;
    can_record_transcription = false;
    can_record_video = false;
    /** @type {{audio?: boolean, video?: boolean, transcription?: boolean} | null} */
    recordingRequest = null;
    recordingState = fields.Attr({ audio: false, transcription: false, video: false });
    /** Mirrors `screenTrack.enabled`, which a template cannot observe. */
    isScreenTrackPaused = false;
    /** @type {RtcLog} */
    logs = {};
    /** @type {Map<any, {id: any, position: "bottom"|"top", text: TranslatedString}>} call notifications by id */
    notifications = proxy(new Map());
    /** @type {Map<string, number>} timeoutId by notificationId for call notifications */
    timeouts = new Map();
    /** @type {Map<number, number>} timeoutId by sessionId for download pausing delay */
    downloadTimeouts = new Map();
    /** @type {RTCIceServer[]|false} */
    iceServers = undefined;
    /** @returns {RTCIceServer[]} */
    get effectiveIceServers() {
        return this.iceServers ? this.iceServers : GET_DEFAULT_ICE_SERVERS();
    }
    /** @type {Promise<void[]>|undefined} */
    mediaPermissionsPromise;
    /** @type {"granted" | "denied" | "prompt" | undefined} */
    microphonePermission;
    isMicrophonePermissionWarningDismissed = false;
    /** Whether the "microphone muted by system" warning was dismissed, until the system unmutes it. */
    isMicrophoneSilentWarningDismissed = false;
    isFullscreenHintDismissed = false;
    /** Whether a media permission dialog is currently shown, it already conveys the permission warning. */
    isCallPermissionDialogOpen = false;
    /** Whether the "talk while muted" suggestion is shown. */
    showTalkWhileMutedSuggestion = false;
    /** Whether the "talk while muted" suggestion was dismissed, until the user unmutes, deafens or turns on push-to-talk. */
    isTalkWhileMutedSuggestionDismissed = false;
    /** Whether the "talk while muted" suggestion was disabled, until the next call. */
    isTalkWhileMutedSuggestionDisabled = false;
    /** Per mounted call view or picture-in-picture banner, a function returning whether it shows the call the user is in. */
    callViews = new Resource();
    /** @type {"granted" | "denied" | "prompt" | undefined} */
    cameraPermission;
    /**
     * The RtcSession of the current user for the call hosted by this tab, this is only set if
     * the current tab is the cross-tab host (the tab that is maintaining the connections and streams).
     *
     * If you want a reference to the RtcSession of the call, regardless of where it is hosted,
     * as long as it is on the same browser, use `selfSession`.
     */
    localSession = fields.One("discuss.channel.rtc.session");
    /**
     * The RtcSession shared between tabs, this is set if any of the tabs of that browser is in a call.
     *
     * For most use cases, this is the RtcSession you want to use (to ensure cross-tab consistency),
     * unless you need to access actual connection data (connection stats, streams,...), which can only
     * be accessed from the tab that is hosting the call.
     */
    selfSession = this.computed(
        () =>
            this.localSession ||
            this.store["discuss.channel.rtc.session"].get(this._remotelyHostedSessionId)
    );
    /**
     * The DiscussChannel of the current user for the call hosted by this tab.
     */
    localChannel = fields.One("discuss.channel");
    channel = this.computed(() => {
        if (this.localChannel) {
            return this.localChannel;
        }
        if (this._remotelyHostedChannelId) {
            return this.store["discuss.channel"].insert(this._remotelyHostedChannelId);
        }
        return undefined;
    });
    /**
     * Html element embedding the rtc service. Used to scope the dialog to the correct
     * document fragment (either the actual document or the active shadow root).
     * @type {HTMLElement|undefined}
     */
    rootEl;
    serverInfo;
    /**
     * @type {Network}
     */
    network;
    /** @type {import("@mail/../lib/odoo_sfu/odoo_sfu").SfuClient} */
    sfuClient = undefined;

    /** @type {Object<string, boolean>} The keys are action names and the values are booleans indicating whether each action is active */
    lastActions = {};
    /** @type {Array<string>} Array of action names representing the stack of currently active actions */
    actionsStack = fields.Attr([], { asProxy: true });
    /** @type {string|undefined} String representing the last call action activated, or undefined if none are */
    lastSelfCallAction = undefined;
    /** callbacks to be called when cleaning the state up after a call */
    cleanups = [];
    /** @type {number} */
    sfuTimeout;
    /** @type {AudioContext} AudioContext used to mix screen and mic audio */
    audioContext;
    /** id of the latest camera request, older ones are discarded */
    cameraRequestId = 0;
    /** @type {boolean|undefined} mute state to restore once the pending microphone request settles */
    micMuteToRestore;
    /** id of the latest microphone request, older ones are discarded */
    micRequestId = 0;
    // cross tab sync
    _broadcastChannel = new window.BroadcastChannel("call_sync_state");
    _remotelyHostedSessionId;
    _remotelyHostedChannelId;
    _crossTabTimeoutId;
    crossTabInitDeferred = Promise.withResolvers();
    isStarted = false;
    /** @type {number} count of how many times the p2p service attempted a connection recovery */
    _p2pRecoveryCount = 0;

    /**
     * Whether this tab serves as a remote for a call hosted on another tab.
     */
    get isRemote() {
        return Boolean(this._remotelyHostedChannelId);
    }
    /**
     * Whether the current tab is the host of the call.
     */
    get isHost() {
        return Boolean(this.localSession);
    }

    /**
     * Whether the meeting view is in true browser fullscreen (no browser UI)
     * @returns {boolean}
     */
    get isBrowserFullscreen() {
        return this.isFullscreen && this.fullscreen.isBrowserFullscreen();
    }

    /**
     * Starting requires transcription or video with audio. Any recording
     * capability permits stopping an existing recording.
     */
    canRecord() {
        if (this.isRecording()) {
            return this.can_record_audio || this.can_record_transcription || this.can_record_video;
        }
        return this.can_record_transcription || (this.can_record_audio && this.can_record_video);
    }

    isRecording() {
        const { audio, transcription, video } = this.recordingState;
        return Boolean(audio || transcription || video);
    }

    get showMicrophonePermissionWarning() {
        return (
            !this.isCallPermissionDialogOpen &&
            !this.isMicrophonePermissionWarningDismissed &&
            this.microphonePermission !== "granted"
        );
    }

    get showMicrophoneSilentWarning() {
        return (
            !this.isMicrophoneSilentWarningDismissed &&
            !this.selfSession?.isMute &&
            this.isMicAudioTrackMuted
        );
    }

    /** Whether a mounted call view shows the call the user is in. */
    isSelfCallViewOpen = this.computed(() =>
        this.callViews.items().some((isSelfCall) => isSelfCall())
    );

    /**
     * Warnings take priority over the hint, and it is hidden in PiP since the main
     * window still offers Fullscreen there but has no video to show.
     */
    showFullscreenHint = this.computed(
        () =>
            !this.isFullscreenHintDismissed &&
            !this.isFullscreen &&
            this.channel?.isFullscreenPromotable &&
            !this.isPipMode &&
            !this.isCallPermissionDialogOpen &&
            !this.showTalkWhileMutedSuggestion &&
            !this.showMicrophonePermissionWarning &&
            !this.showMicrophoneSilentWarning &&
            !this.showPttMutedWarning
    );

    callActions = this.computed(() => {
        const transformedActions = registry
            .category("discuss.call/actions")
            .getEntries()
            .map(([id, definition]) => new CallAction({ id, definition, store: this.store }));
        for (const action of transformedActions) {
            void action.isActive;
        }
        return transformedActions;
    });

    setup() {
        this.onEnter(
            () => [this.channel],
            (channel) => () => channel.clearActiveSpeakers()
        );
        this.onEnter(
            () => [this.localSession],
            (session) => {
                const talkingDetector = new TalkingDetector(this, session);
                this.isTalkWhileMutedSuggestionDisabled = false;
                return () => talkingDetector.reset();
            }
        );
        this.onChange(
            () => [this.showTalkWhileMutedSuggestion],
            (showTalkWhileMutedSuggestion) => {
                if (this.isHost) {
                    this._postToTabs({
                        type: CROSS_TAB_HOST_MESSAGE.TALK_WHILE_MUTED_SUGGESTION_CHANGE,
                        changes: { showTalkWhileMutedSuggestion },
                    });
                }
            },
            { initialRun: false }
        );
        this.onChange(
            () => [this.isMicAudioTrackMuted],
            (isMicAudioTrackMuted) => {
                if (!isMicAudioTrackMuted) {
                    this.isMicrophoneSilentWarningDismissed = false;
                }
            },
            { initialRun: false }
        );
        // the services and the dialog the record holds, assigned when the service starts or
        // when a call runs
        /** @type {SfuClientState} */
        this.SFU_CLIENT_STATE = undefined;
        /** @type {() => Promise<void>} */
        this.closeCallPermissionDialog = undefined;
        /** @type {DialogPlugin} */
        this.dialog = undefined;
        /** @type {MailFullscreenPlugin} */
        this.fullscreen = undefined;
        /** @type {import("@web/core/notifications/notification_plugin").NotificationPlugin} */
        this.notification = undefined;
        /** @type {import("@mail/discuss/call/common/peer_to_peer").PeerToPeer} */
        this.p2pService = undefined;
        /** @type {PipPlugin} */
        this.pip = undefined;
        /** @type {PttExtensionPlugin} */
        this.pttExtension = undefined;
        /** @type {import("@mail/core/common/sound_effects_plugin").SoundEffectsPlugin} */
        this.soundEffects = undefined;
        this.linkVoiceActivationDebounce = debounce(this.linkVoiceActivation, 500);
        this.upgradeConnectionDebounce = debounce(this._upgradeConnection, 15000, true);
        this.blurManager = undefined;
    }

    start() {
        if (this.isStarted) {
            return;
        }
        this.isStarted = true;
        this.notification = this.store.notification;
        this.soundEffects = this.store.soundEffects;
        if (this._broadcastChannel) {
            this._broadcastChannel.onmessage = this._onBroadcastChannelMessage.bind(this);
            this._postToTabs({ type: CROSS_TAB_CLIENT_MESSAGE.INIT });
        }
        setTimeout(() => this.crossTabInitDeferred.resolve(), CROSS_TAB_INIT_TIMEOUT);
        this.onChange(
            () => [this.channel],
            function onChangeChannel(channel) {
                if (channel) {
                    this.store["discuss.channel"].getOrFetch(channel.id);
                }
            },
            { immediate: true }
        );
        this.onChange(
            () => [this.callActions],
            function onChangeCallActions(callActions) {
                for (const action of callActions) {
                    if (action.isActive === this.lastActions[action.id]) {
                        continue;
                    }
                    if (!action.tags.includes(ACTION_TAGS.CALL_ACTION_TRACKED)) {
                        continue;
                    }
                    if (action.isActive) {
                        if (!this.actionsStack.includes(action.id)) {
                            this.actionsStack.unshift(action.id);
                        }
                    } else {
                        const index = this.actionsStack.indexOf(action.id);
                        if (index !== -1) {
                            this.actionsStack.splice(index, 1);
                        }
                    }
                }
                this.lastSelfCallAction = this.actionsStack[0];
                this.lastActions = Object.fromEntries(
                    callActions.map((action) => [action.id, action.isActive])
                );
            },
            { immediate: true }
        );
        this.onChange(
            () => [this.isRecording()],
            function onChangeRecordingState(isRecording) {
                if (isRecording) {
                    this.addCallNotification({
                        id: "recording_started",
                        text: _t("Recording has started"),
                    });
                }
            },
            { immediate: true, initialRun: false }
        );
        this.onChange(
            () => [this.recordingRequest],
            function onChangeRecordingRequest(recordingRequest) {
                if (!recordingRequest) {
                    return;
                }
                const timeout = window.setTimeout(() => {
                    this.recordingRequest = null;
                    this.addCallNotification({
                        id: "recording_failed",
                        text: _t("Could not start the recording"),
                    });
                }, RECORDING_CONNECTION_TIMEOUT);
                return () => window.clearTimeout(timeout);
            },
            { immediate: true }
        );
        this.onChange(
            () => [this.store.settings.useCallAutoFocus],
            function onChangeUseCallAutoFocus() {
                this.channel?.updateActiveSpeakers();
            },
            { initialRun: false }
        );
        this.onChange(
            () => [this.store.settings.useBlur],
            function onChangeUseBlur() {
                if (this.isSendingCamera) {
                    this.toggleVideo("camera", { force: true });
                }
            },
            { initialRun: false }
        );
        this.onChange(
            () => [this.store.settings.edgeBlurAmount, this.store.settings.backgroundBlurAmount],
            function onChangeBlurAmounts(edgeBlurAmount, backgroundBlurAmount) {
                if (this.blurManager) {
                    this.blurManager.edgeBlur = edgeBlurAmount;
                    this.blurManager.backgroundBlur = backgroundBlurAmount;
                }
            },
            { immediate: true, initialRun: false }
        );
        this.onChange(
            () => [this.store.settings.voiceActivationThreshold, this.store.settings.usePushToTalk],
            function onChangeVoiceActivation() {
                this.linkVoiceActivationDebounce();
            },
            { initialRun: false }
        );
        this.onChange(
            () => [
                this.localSession?.is_muted,
                this.localSession?.is_deaf,
                this.store.settings.usePushToTalk,
            ],
            function onChangeIsMute(isMuted, isDeaf, usePushToTalk) {
                if (!isMuted || isDeaf || !usePushToTalk) {
                    this.cancelPttMutedWarningTimeout();
                    this.showPttMutedWarning = false;
                }
                if (!isMuted || !usePushToTalk) {
                    this.isPttMutedWarningDismissed = false;
                }
            },
            { initialRun: false }
        );
        this.onChange(
            () => [this.store.settings.audioInputDeviceId],
            function onChangeAudioInputDeviceId() {
                if (this.localSession) {
                    this.resetMicAudioTrack({ force: true });
                }
            },
            { initialRun: false }
        );
        this.onChange(
            () => [this.store.settings.audioOutputDeviceId],
            function onChangeAudioOutputDeviceId(audioOutputDeviceId) {
                if (this.localSession) {
                    this.setOutputDevice(audioOutputDeviceId);
                }
            },
            { initialRun: false }
        );
        this.onChange(
            () => [this.store.settings.cameraInputDeviceId],
            function onChangeCameraInputDeviceId() {
                if (this.localSession && this.cameraTrack) {
                    this.toggleVideo("camera", { force: true, refreshStream: true });
                }
            },
            { initialRun: false }
        );
        this.store.env.bus.addEventListener("RTC-SERVICE:PLAY_MEDIA", () => {
            const channel = this.localChannel;
            if (!channel) {
                return;
            }
            for (const session of channel.rtc_session_ids) {
                session.playAudio();
            }
        });
        window.addEventListener("blur", () => this.onBlur());
        window.addEventListener(
            "keydown",
            (ev) => {
                this.onKeyDown(ev);
            },
            { capture: true }
        );
        window.addEventListener(
            "keyup",
            (ev) => {
                this.onKeyUp(ev);
            },
            { capture: true }
        );

        window.addEventListener("pagehide", () => {
            if (this.localChannel) {
                const data = JSON.stringify({
                    params: { channel_id: this.localChannel.id, session_id: this.selfSession.id },
                });
                const blob = new Blob([data], { type: "application/json" });
                // using sendBeacon allows sending a post request even when the
                // browser prevents async requests from firing when the browser
                // is closed. Alternatives like synchronous XHR are not reliable.
                window.navigator.sendBeacon("/mail/rtc/channel/leave_call", blob);
                this.sfuClient?.disconnect();
            }
        });
        /**
         * Call all sessions for which no peerConnection is established at
         * a regular interval to try to recover any connection that failed
         * to start.
         *
         * This is distinct from this.recover which tries to restore
         * connections that were established but failed or timed out.
         */
        window.setInterval(async () => {
            if (!this.localSession || !this.localChannel) {
                return;
            }
            this._postToTabs({
                type: CROSS_TAB_HOST_MESSAGE.PING,
                hostedSessionId: this.localSession.id,
            });
            await this.ping();
            if (!this.localSession || !this.localChannel) {
                return;
            }
            this.call();
        }, PING_INTERVAL);
    }

    get displaySurface() {
        return this.sourceScreenStream?.getVideoTracks()[0]?.getSettings().displaySurface;
    }

    isPushToTalkRelease(ev) {
        if (
            !this.localChannel ||
            !this.store.settings.usePushToTalk ||
            (ev instanceof KeyboardEvent && !this.store.settings.isPushToTalkKey(ev)) ||
            !this.localSession.isTalking ||
            this.pttExtension.voiceActivated()
        ) {
            return false;
        }
        return true;
    }

    onKeyDown(ev) {
        if (!this.store.settings.isPushToTalkKey(ev)) {
            return;
        }
        this.onPushToTalk();
    }

    onKeyUp(ev) {
        if (!this.isPushToTalkRelease(ev)) {
            return;
        }
        this.cancelPttMutedWarningTimeout();
        this.setPttReleaseTimeout();
    }

    onBlur() {
        if (!this.isPushToTalkRelease()) {
            return;
        }
        this.cancelPttMutedWarningTimeout();
        this.setPttReleaseTimeout();
    }

    /** @param {boolean} paused */
    setScreenTrackPaused(paused) {
        this.screenTrack.enabled = !paused;
        this.isScreenTrackPaused = paused;
    }

    setPttReleaseTimeout(duration = PTT_RELEASE_DURATION) {
        const releaseDelay = this.localSession?.isMute
            ? duration
            : Math.max(this.store.settings.voiceActiveDuration || 0, duration);
        this.pttReleaseTimeout = window.setTimeout(() => {
            this.cancelPttMutedWarningTimeout();
            this.setTalking(false);
            if (!this.localSession?.isMute) {
                this.soundEffects.play("ptt-release");
            }
        }, releaseDelay);
    }

    onPushToTalk() {
        if (
            !this.localChannel ||
            this.store.settings.isRegisteringKey ||
            !this.store.settings.usePushToTalk
        ) {
            return;
        }
        window.clearTimeout(this.pttReleaseTimeout);
        if (this.localSession.is_muted && !this.localSession.is_deaf) {
            this.startPttMutedWarningTimeout();
        }
        if (!this.localSession.isTalking && !this.localSession.isMute) {
            this.soundEffects.play("ptt-press");
        }
        this.setTalking(true);
    }

    startPttMutedWarningTimeout() {
        if (
            this.pttMutedWarningTimeout ||
            this.showPttMutedWarning ||
            this.isPttMutedWarningDismissed ||
            this.microphonePermission !== "granted"
        ) {
            return;
        }
        this.pttMutedWarningTimeout = setTimeout(() => {
            this.showPttMutedWarning = true;
            this.pttMutedWarningTimeout = undefined;
        }, PTT_MUTED_WARNING_DELAY);
    }

    cancelPttMutedWarningTimeout() {
        clearTimeout(this.pttMutedWarningTimeout);
        this.pttMutedWarningTimeout = undefined;
    }

    /**
     * @param {Object} [options]
     * @param {Element} [options.rootEl] an element of the page opening the picture-in-picture
     */
    async openPip(options) {
        if (this.isHost) {
            if (!this.channel) {
                return;
            }
            if (this.isFullscreen) {
                this.exitFullscreen();
                // Always restore as the full-window overlay: re-entering browser fullscreen
                // requires a user gesture, which closing the PIP is not, so the request would be
                // denied and leave us in the overlay anyway.
                this.viewToRestore = VIEW_TO_RESTORE.FULLSCREEN;
            }
            const pipWindow = await this.pip.open(options);
            pipWindow.addEventListener("keydown", (ev) => this.onKeyDown(ev));
            pipWindow.addEventListener("keyup", (ev) => this.onKeyUp(ev));
            return;
        }
        this.notification.add(UNAVAILABLE_AS_REMOTE, {
            type: "warning",
        });
    }

    closePip() {
        if (this.isHost) {
            this.pip.close();
        } else {
            this._remoteAction({ pip: false });
        }
    }

    /**
     * @param {Object} param0
     * @param {any} param0.id
     * @param {TranslatedString} param0.text
     * @param {number} [param0.delay]
     * @param {"bottom"|"top"} [param0.position="bottom"] Corner of the call view the notification is anchored to.
     */
    addCallNotification({ id, text, delay = 3000, position = "bottom" }) {
        if (this.notifications.has(id)) {
            return;
        }
        this.notifications.set(id, { id, position, text });
        this.timeouts.set(
            id,
            window.setTimeout(() => {
                this.notifications.delete(id);
                this.timeouts.delete(id);
            }, delay)
        );
    }

    /**
     * @param {any} id
     */
    removeCallNotification(id) {
        window.clearTimeout(this.timeouts.get(id));
        this.notifications.delete(id);
        this.timeouts.delete(id);
    }

    /**
     * Notifies the server and does the cleanup of the current call.
     */
    async leaveCall(channel = this.localChannel) {
        this.store.fullscreenChannel = null;
        this.hasPendingRequest = true;
        // Must precede the RPC: otherwise, the echoed session removal would read as a server-initiated disconnect.
        this.endCall(channel);
        try {
            await rpc("/mail/rtc/channel/leave_call", { channel_id: channel.id }, { silent: true });
        } finally {
            this.hasPendingRequest = false;
        }
    }

    /**
     * @param {import("models").DiscussChannel} [channel]
     */
    endCall(channel = this.localChannel) {
        if (channel.self_member_id) {
            channel.self_member_id.rtc_inviting_session_id = undefined;
        }
        channel.activeRtcSession = undefined;
        if (channel.eq(this.localChannel)) {
            this._endHost();
            this.logs.end = new Date().toISOString();
            this.dumpLogs();
            this.pttExtension.unsubscribe();
            this.network?.disconnect();
            this.clear();
            this.soundEffects.play("call-leave");
        }
    }

    async deafen() {
        if (this.isRemote) {
            this._remoteAction({ is_deaf: true });
            return;
        }
        await this.setDeaf(true);
        this.soundEffects.play("earphone-off");
    }

    disableTalkWhileMutedSuggestion() {
        if (this.isRemote) {
            this._remoteAction({ isTalkWhileMutedSuggestionDisabled: true });
            return;
        }
        this.isTalkWhileMutedSuggestionDisabled = true;
        this.showTalkWhileMutedSuggestion = false;
    }

    dismissTalkWhileMutedSuggestion() {
        if (this.isRemote) {
            this._remoteAction({ isTalkWhileMutedSuggestionDismissed: true });
            return;
        }
        this.isTalkWhileMutedSuggestionDismissed = true;
        this.showTalkWhileMutedSuggestion = false;
    }

    /**
     * @param {import("models").RtcSession} session
     * @param {boolean} active
     */
    setRemoteRaiseHand(session, active) {
        if (Boolean(session.raisingHand) === active) {
            return;
        }
        Object.assign(session, {
            raisingHand: active ? new Date() : undefined,
        });
        const notificationId = "raise_hand_" + session.id;
        if (session.raisingHand) {
            this.addCallNotification({
                id: notificationId,
                text: _t("%s raised their hand", session.name),
            });
        } else {
            this.removeCallNotification(notificationId);
        }
    }

    /**
     * @param {import("models").RtcSession} session
     * @param {number} volume
     */
    setVolume(session, volume) {
        session.saveEffectiveVolume(volume);
        this._postToTabs({
            type: CROSS_TAB_CLIENT_MESSAGE.UPDATE_VOLUME,
            changes: { sessionId: session.id, volume },
        });
    }

    async mute() {
        if (this.isRemote) {
            this._remoteAction({ is_muted: true });
            return;
        }
        await this.setMute(true);
        this.soundEffects.play("mic-off");
    }

    /**
     * Open the meeting view. By default it opens as a full-window overlay that keeps the browser
     * header (address bar, tabs, ...) visible, which is what switching layouts/modes uses. Pass
     * `browserFullscreen: true` (only the fullscreen button does) to request true browser
     * fullscreen instead, hiding the browser UI.
     *
     * @param {Object} [props] Properties to pass to the meeting component.
     * @param {Object} [options]
     * @param {boolean} [options.browserFullscreen=false] Request true browser fullscreen (no browser UI).
     */
    async enterFullscreen(props, { browserFullscreen = false } = {}) {
        const Meeting = registry.category("discuss.call/components").get("Meeting");
        this.isFullscreenHintDismissed = true;
        this.viewToRestore =
            browserFullscreen && this.isFullscreen && !this.isBrowserFullscreen
                ? VIEW_TO_RESTORE.FULLSCREEN
                : VIEW_TO_RESTORE.NONE;
        this.store.fullscreenChannel = this.channel;
        if (browserFullscreen || isMobileOS()) {
            this.removeCallNotification("minimize_hint");
        } else {
            this.addCallNotification({
                id: "minimize_hint",
                position: "top",
                text: _t("To minimize, press ESC"),
            });
        }
        await this.fullscreen.enter(Meeting, {
            id: CALL_FULLSCREEN_ID,
            browserFullscreen,
            onExitBrowserFullscreen: browserFullscreen
                ? () => this.exitBrowserFullscreen()
                : undefined,
            props,
            rootId: this.rootEl?.getRootNode()?.host?.id,
        });
    }

    async exitFullscreen() {
        this.viewToRestore = VIEW_TO_RESTORE.NONE;
        this.store.fullscreenChannel = null;
        await this.fullscreen.exit(CALL_FULLSCREEN_ID);
    }

    /**
     * Prompts the user to confirm switching calls.
     *
     * @param {Object} [options]
     * @param {string} [options.confirmIcon] Icon displayed on the confirm button.
     * @param {TranslatedString} [options.confirmLabel] Label of the confirm button.
     * @param {TranslatedString} [options.description] Secondary text describing the consequences of switching.
     * @param {TranslatedString} [options.message] Message displayed in the dialog.
     * @param {TranslatedString} [options.title] Title of the dialog.
     * @returns {Promise<boolean>} Whether the user confirmed the action.
     */
    async askCallSwitchConfirmation({
        confirmIcon = "phone",
        confirmLabel = _t("Switch"),
        description = _t("This will disconnect you from your ongoing call."),
        message = _t("Switch to the other call?"),
        title = _t("Call Switch Confirmation"),
    } = {}) {
        return new Promise((resolve) => {
            this.dialog.add(ConfirmationDialog, {
                body: htmlJoin([
                    message,
                    htmlSprintf("%(br)s%(span_start)s%(content)s%(span_end)s", {
                        br: markup`<br>`,
                        span_start: markup`<span class='text-muted'>`,
                        content: description,
                        span_end: markup`</span>`,
                    }),
                ]),
                cancel: () => resolve(false),
                cancelLabel: htmlJoin([
                    markup`<i class="oi oi-fw me-1 opacity-75" data-icon="close"></i>`,
                    _t("Cancel"),
                ]),
                confirm: () => resolve(true),
                confirmLabel: htmlJoin([
                    markup`<i class="${confirmIcon} me-1 opacity-75"></i>`,
                    confirmLabel,
                ]),
                dismiss: () => resolve(false),
                title,
            });
        });
    }

    /**
     * @returns {Promise<void>}
     */
    async exitBrowserFullscreen() {
        if (this.viewToRestore === VIEW_TO_RESTORE.FULLSCREEN && this.channel) {
            await this.enterFullscreen();
            return;
        }
        await this.exitFullscreen();
    }

    /**
     * Leave the meeting view entirely and return to the Discuss layout or small window the call was
     * opened from, whether currently in the windowed wide view or true browser fullscreen.
     *
     * @returns {Promise<void>}
     */
    async minimize() {
        if (!this.isFullscreen) {
            return;
        }
        await this.exitFullscreen();
    }

    /**
     * Like toggleCall but shows a confirmation dialog first when switching calls.
     *
     * @param {Parameters<typeof Rtc.prototype.toggleCall>[0]} channel
     * @param {Parameters<typeof Rtc.prototype.toggleCall>[1]} options
     */
    async requestToggleCall(channel, options) {
        if (
            this.channel &&
            channel.notEq(this.channel) &&
            !(await this.askCallSwitchConfirmation())
        ) {
            return false;
        }
        await this.toggleCall(channel, options);
        return true;
    }

    /**
     * @param {import("models").DiscussChannel} channel
     * @param {Object} [initialState={}]
     * @param {boolean} [initialState.audio]
     * @param {boolean} [initialState.camera]
     * @param {boolean} [initialState.fullscreen=false] open the fullscreen meeting view once joined,
     *  reusing the last chosen layout.
     */
    async toggleCall(channel, { audio = true, camera, fullscreen = false } = {}) {
        if (channel.id === this._remotelyHostedChannelId) {
            this._postToTabs({ type: CROSS_TAB_CLIENT_MESSAGE.LEAVE });
            this.clear();
            return;
        }
        await Promise.resolve(() =>
            loadJS(url("/mail/static/lib/selfie_segmentation/selfie_segmentation.js")).catch(
                () => {}
            )
        );
        if (this.hasPendingRequest) {
            return;
        }
        const isActiveCall = channel.eq(this.localChannel);
        if (this.localChannel) {
            await this.leaveCall(this.localChannel);
        }
        if (!isActiveCall) {
            const joinCallOpts = { audio, camera };
            if (this.microphonePermission !== "granted") {
                joinCallOpts.audio = false;
            }
            await this.joinCall(channel, joinCallOpts);
            if (fullscreen && this.selfSession) {
                await this.enterFullscreen();
            }
        }
    }

    async toggleCameraFacingMode() {
        this.store.settings.cameraFacingMode =
            this.store.settings.cameraFacingMode === "user" ? "environment" : "user";
        await this.toggleVideo("camera", { force: true, refreshStream: true });
    }

    async toggleDeafen() {
        if (this.selfSession.is_deaf) {
            await this.undeafen();
        } else {
            await this.deafen();
        }
    }

    /**
     * @param {ContextOptions} [options]
     */
    async toggleMicrophone(options = {}) {
        if (this.selfSession.isMute) {
            if (this.selfSession.is_muted) {
                await this.unmute(options);
            }
            if (this.selfSession.is_deaf) {
                await this.undeafen();
            }
        } else {
            await this.mute();
        }
    }

    async undeafen() {
        if (this.isRemote) {
            this._remoteAction({ is_deaf: false });
            return;
        }
        await this.setDeaf(false);
        this.soundEffects.play("earphone-on");
    }

    stopRecording() {
        return this.setRecording({ audio: false, transcription: false, video: false });
    }

    /**
     * Apply recording output changes or queue them until the SFU connects.
     * Queued requests expire after 15 seconds without an SFU connection.
     * Omitted outputs keep their current state. Disabling every output cancels
     * a pending request and requires a connected SFU. Request failures appear
     * in call notifications.
     *
     * @param {Object} [options]
     * @param {boolean} [options.audio]
     * @param {boolean} [options.video]
     * @param {boolean} [options.transcription]
     */
    async setRecording(options = {}) {
        const {
            audio = this.recordingState.audio,
            transcription = this.recordingState.transcription,
            video = this.recordingState.video,
        } = options;
        const isStopping = !audio && !transcription && !video;
        if (!this.sfuClient || this.sfuClient.state !== this.SFU_CLIENT_STATE.CONNECTED) {
            if (isStopping) {
                this.recordingRequest = null;
                this.addCallNotification({
                    id: "stop_recording_failed",
                    text: _t("Could not stop the recording"),
                });
                return;
            }
            if (this.recordingRequest) {
                return;
            }
            this.recordingRequest = options;
            if (!this.serverInfo) {
                this.upgradeConnectionDebounce();
            }
            return;
        }
        this.recordingRequest = null;
        let allowed;
        try {
            allowed = await this.sfuClient.setRecording(options);
        } catch {
            this.addCallNotification({
                id: isStopping ? "stop_recording_failed" : "recording_failed",
                text: isStopping
                    ? _t("Could not stop the recording")
                    : _t("Could not start the recording"),
            });
            return;
        }
        if (!allowed) {
            this.addCallNotification({
                id: isStopping ? "stop_recording_not_allowed" : "recording_not_allowed",
                text: isStopping
                    ? _t("You are not allowed to stop the recording")
                    : _t("Recording is not allowed"),
            });
        }
    }

    /** @param {"camera" | "microphone" | "usermedia"} elementName */
    supportsMediaCaptureElement(elementName) {
        const constructorName = {
            camera: "HTMLCameraElement",
            microphone: "HTMLMicrophoneElement",
            usermedia: "HTMLUserMediaElement",
        }[elementName];
        return typeof window[constructorName] === "function";
    }

    /** @param {"camera" | "microphone"} media */
    shouldShowMediaPermissionDialog(media) {
        const permission = media === "camera" ? this.cameraPermission : this.microphonePermission;
        return (
            permission === "prompt" ||
            (permission === "denied" && this.supportsMediaCaptureElement(media))
        );
    }

    /**
     * @param {"microphone" | "camera"} media
     * @param {Object} [configuration]
     * @param {Object} [configuration.props]
     * @param {ContextOptions & { onClose?: () => void }} [configuration.options]
     */
    showMediaPermissionDialog(media, { props = {}, options = {} } = {}) {
        const permission = media === "camera" ? this.cameraPermission : this.microphonePermission;
        if (permission === "denied" && !this.supportsMediaCaptureElement(media)) {
            // Bypass the permission dialog in this case: we still need to do
            // the potential thing that was supposed to be done once it closes.
            options.onClose?.();
            this.showMediaUnavailableWarning({ [media]: true }, options);
            return;
        }
        const onClose = options.onClose;
        this.isCallPermissionDialogOpen = true;
        this.closeCallPermissionDialog = this.dialog.add(
            CallPermissionDialog,
            {
                ...props,
                media,
                useMicrophone: async () => {
                    await this.unmute();
                    await props.useMicrophone?.();
                },
                useCamera: async () => {
                    await this.toggleVideo("camera", { force: true, refreshStream: true });
                    await props.useCamera?.();
                },
            },
            {
                rootRef: options.rootRef || (() => this.rootEl),
                ...options,
                onClose: () => {
                    this.isCallPermissionDialogOpen = false;
                    onClose?.();
                },
            }
        );
    }

    /**
     * Starts a meeting call and requests any required media permissions.
     *
     * @param {import("models").DiscussChannel} channel
     * @param {Object} [initialState={}]
     * @param {boolean} [initialState.fullscreen=false] open the fullscreen meeting view once joined
     */
    async startMeetingCall(channel, { fullscreen = false } = {}) {
        await this.mediaPermissionsPromise;
        const isMicrophonePermissionPending = this.shouldShowMediaPermissionDialog("microphone");
        await this.toggleCall(channel, {
            camera: this.cameraPermission === "granted" || !isMicrophonePermissionPending,
            fullscreen,
        });
        if (isMicrophonePermissionPending && channel.isSelfInCall) {
            this.showMediaPermissionDialog("microphone");
        }
    }

    /**
     * Prompts the user for the media permissions required by a meeting
     */
    async showMeetingMediaPermissionDialog() {
        await this.mediaPermissionsPromise;
        if (this.shouldShowMediaPermissionDialog("microphone")) {
            this.showMediaPermissionDialog("microphone");
        } else if (this.shouldShowMediaPermissionDialog("camera")) {
            this.showMediaPermissionDialog("camera");
        }
    }

    /**
     * @param {Object} param0
     * @param {boolean} [param0.microphone]
     * @param {boolean} [param0.camera]
     * @param {boolean} [param0.screen]
     * @param {ContextOptions} [options]
     */
    showMediaUnavailableWarning({ microphone, camera, screen }, options = {}) {
        if (screen) {
            this.notification.add(
                _t("Screen sharing access blocked. Enable in browser settings."),
                { type: "warning" }
            );
            return;
        }
        let permissionType;
        if (microphone !== camera) {
            permissionType = microphone ? "microphone" : "camera";
        }
        this.dialog.add(
            CallPermissionDeniedDialog,
            { permissionType },
            {
                rootRef: options.rootRef || (() => this.rootEl),
                ...options,
            }
        );
    }

    /**
     * @param {Object} param0
     * @param {boolean} [param0.audio]
     * @param {boolean} [param0.video]
     * @param {string} [param0.deviceId]
     * @param {ContextOptions} [options]
     * @returns {Promise<boolean>}
     */
    async askForBrowserPermission({ audio, video, deviceId }, options = {}) {
        try {
            const sourceWindow = options.rootRef?.()?.ownerDocument?.defaultView || window;
            const stream = await sourceWindow.navigator.mediaDevices.getUserMedia({
                audio: audio
                    ? { ...this.store.settings.audioConstraints, ...(deviceId && { deviceId }) }
                    : false,
                video: video
                    ? { ...this.store.settings.cameraConstraints, ...(deviceId && { deviceId }) }
                    : false,
            });
            if (isBrowserSafari() || isMobileOS()) {
                if (audio) {
                    this.microphonePermission = "granted";
                }
                if (video) {
                    this.cameraPermission = "granted";
                }
            }
            closeStream(stream);
        } catch {
            this.showMediaUnavailableWarning({ microphone: audio, camera: video }, options);
            return false;
        }
        if (audio && video) {
            return this.microphonePermission === "granted" && this.cameraPermission === "granted";
        }
        return audio
            ? this.microphonePermission === "granted"
            : this.cameraPermission === "granted";
    }

    /**
     * @param {ContextOptions} [options]
     */
    async unmute(options = {}) {
        if (this.isRemote) {
            this._remoteAction({ is_muted: false });
            return;
        }
        if (this.shouldShowMediaPermissionDialog("microphone")) {
            this.showMediaPermissionDialog("microphone", { options });
            return;
        }
        if (!this.micAudioTrack) {
            await this.resetMicAudioTrack({ force: true }, options);
        }
        if (this.micAudioTrack) {
            await this.setMute(false);
            this.soundEffects.play("mic-on");
        }
    }

    //----------------------------------------------------------------------
    // Private
    //----------------------------------------------------------------------

    async _loadSfu() {
        const load = async () => {
            await loadSfuAssets();
            const sfuModule =
                odoo.loader.modules.get("@_custom/mail/../lib/odoo_sfu/odoo_sfu") ??
                odoo.loader.modules.get("@mail/../lib/odoo_sfu/odoo_sfu");
            this.SFU_CLIENT_STATE = sfuModule.SFU_CLIENT_STATE;
            this.sfuClient = new sfuModule.SfuClient();
        };
        try {
            await load();
        } catch {
            // trying again with a delay in case of race condition with the asset loading.
            await new Promise((resolve, reject) => {
                window.setTimeout(async () => {
                    try {
                        await load();
                    } catch (error) {
                        reject(error);
                    }
                    resolve();
                }, 1000);
            });
        }
    }

    updateUpload() {
        this.network?.updateUpload("audio", this.audioTrack);
        this.network?.updateUpload("camera", this.cameraTrack);
        this.network?.updateUpload("screen", this.screenTrack);
    }

    async _initConnection() {
        this.localSession.connectionState = "selecting network type";
        this.connectionType = CONNECTION_TYPES.P2P;
        this.network?.disconnect();
        // loading p2p in any case as we may need to receive peer-to-peer connections from users who failed to connect to the SFU.
        this.p2pService.connect(this.localSession.id, this.localChannel.id, {
            info: this.formatInfo(),
            iceServers: this.effectiveIceServers,
        });
        this.network = new Network(this.p2pService);
        this.updateUpload();
        if (this.serverInfo) {
            this.log(this.localSession, "loading sfu server", {
                step: "loading sfu server",
                serverInfo: toRaw(this.serverInfo),
            });
            this.localSession.connectionState = "loading SFU assets";
            try {
                await this._loadSfu();
                this.connectionType = CONNECTION_TYPES.SERVER;
                if (this.network) {
                    this.network.addSfu(this.sfuClient);
                } else {
                    return; // the call may be ended by the time the sfu is loaded
                }
            } catch (e) {
                this.fallbackMode = true;
                this.notification.add(
                    _t("Failed to load the SFU server, falling back to peer-to-peer"),
                    {
                        type: "warning",
                    }
                );
                this.log(this.localSession, "failed to load sfu server", {
                    error: e,
                    important: true,
                });
            }
            this.selfSession.connectionState = "initializing";
        } else {
            this.log(this.localSession, "no sfu server info, using peer-to-peer");
        }
        this.network.addEventListener("stateChange", this._handleSfuClientStateChange);
        this.network.addEventListener("update", this._handleNetworkUpdates);
        this.network.addEventListener("log", ({ detail: { id, level, message } }) => {
            const session = this.store["discuss.channel.rtc.session"].get(id);
            if (session) {
                this.log(session, message, { step: "p2p", level, important: true });
            }
        });
        if (this.localChannel) {
            await this.call();
            this.updateUpload();
        }
    }

    /**
     * Send an action to the host tab of the call
     *
     * @param {CrossTabActions} changes
     */
    _remoteAction(changes) {
        this._postToTabs({
            type: CROSS_TAB_CLIENT_MESSAGE.REQUEST_ACTION,
            changes,
        });
    }

    _updateInfo() {
        if (!this.isHost) {
            return;
        }
        const info = toRaw(this.formatInfo());
        this.network?.updateInfo(info);
        this._updateRemoteTabs({ [this.localSession.id]: info });
    }

    _host() {
        this._remotelyHostedChannelId = undefined;
        this._remotelyHostedSessionId = this.localSession.id;
        this._updateRemoteTabs({ [this.localSession.id]: toRaw(this.formatInfo()) });
    }
    _endHost() {
        this._postToTabs({
            type: CROSS_TAB_HOST_MESSAGE.CLOSE,
            hostedSessionId: this._remotelyHostedSessionId,
        });
    }

    /** @param {SessionInfoMap} changes */
    _updateRemoteTabs(changes) {
        this._postToTabs({
            type: CROSS_TAB_HOST_MESSAGE.UPDATE_REMOTE,
            hostedChannelId: this.localChannel.id,
            hostedSessionId: this.localSession.id,
            changes,
        });
    }

    _postToTabs(message) {
        if (!this._broadcastChannel) {
            this.log(this.selfSession, "broadcast channel not available");
            return;
        }
        try {
            this._broadcastChannel.postMessage(message);
        } catch (error) {
            this.log(this.selfSession, "failed to post message to broadcast channel", { error });
        }
    }

    _refreshCrossTabTimeout() {
        window.clearTimeout(this._crossTabTimeoutId);
        this._crossTabTimeoutId = window.setTimeout(() => {
            this.clear();
        }, PING_INTERVAL + 10_000);
    }

    async _onBroadcastChannelMessage({
        data: { type, hostedChannelId, hostedSessionId, changes },
    }) {
        switch (type) {
            case CROSS_TAB_HOST_MESSAGE.UPDATE_REMOTE:
                if (this.isHost) {
                    return;
                }
                this._remotelyHostedSessionId = hostedSessionId;
                this._remotelyHostedChannelId = hostedChannelId;
                this._refreshCrossTabTimeout();
                this.updateSessionInfo(changes);
                this.crossTabInitDeferred.resolve();
                return;
            case CROSS_TAB_HOST_MESSAGE.CLOSE: {
                if (this.isHost || this._remotelyHostedSessionId !== hostedSessionId) {
                    return;
                }
                this.clear();
                return;
            }
            case CROSS_TAB_HOST_MESSAGE.PIP_CHANGE: {
                if (this.isHost) {
                    return;
                }
                this.isPipMode = changes.isPipMode;
                return;
            }
            case CROSS_TAB_HOST_MESSAGE.TALK_WHILE_MUTED_SUGGESTION_CHANGE: {
                if (this.isHost) {
                    return;
                }
                this.showTalkWhileMutedSuggestion = changes.showTalkWhileMutedSuggestion;
                return;
            }
            case CROSS_TAB_HOST_MESSAGE.PING: {
                this._refreshCrossTabTimeout();
                return;
            }
            case CROSS_TAB_CLIENT_MESSAGE.INIT: {
                if (!this.isHost) {
                    return;
                }
                this._updateRemoteTabs({ [this.localSession.id]: toRaw(this.formatInfo()) });
                this._postToTabs({
                    type: CROSS_TAB_HOST_MESSAGE.PIP_CHANGE,
                    changes: { isPipMode: this.isPipMode },
                });
                this._postToTabs({
                    type: CROSS_TAB_HOST_MESSAGE.TALK_WHILE_MUTED_SUGGESTION_CHANGE,
                    changes: { showTalkWhileMutedSuggestion: this.showTalkWhileMutedSuggestion },
                });
                return;
            }
            case CROSS_TAB_CLIENT_MESSAGE.REQUEST_ACTION: {
                if (!this.isHost) {
                    return;
                }
                await this._localAction(changes);
                this._updateRemoteTabs({ [this.localSession.id]: toRaw(this.formatInfo()) });
                return;
            }
            case CROSS_TAB_CLIENT_MESSAGE.LEAVE: {
                if (!this.isHost) {
                    return;
                }
                await this.leaveCall(this.channel);
                return;
            }
            case CROSS_TAB_CLIENT_MESSAGE.UPDATE_VOLUME: {
                const session = this.store["discuss.channel.rtc.session"].get(changes.sessionId);
                if (!session) {
                    return;
                }
                session.volume = changes.volume;
                return;
            }
        }
    }

    /** @param {CrossTabActions} actions */
    async _localAction(actions = {}) {
        const promises = [];
        for (const [key, value] of Object.entries(actions)) {
            switch (key) {
                case "is_muted":
                    if (value === this.localSession.is_muted) {
                        break;
                    }
                    promises.push(value ? this.mute() : this.unmute());
                    break;
                case "is_deaf":
                    if (value === this.localSession.is_deaf) {
                        break;
                    }
                    value ? promises.push(this.deafen()) : promises.push(this.undeafen());
                    break;
                case "raisingHand":
                    if (value === Boolean(this.localSession.raisingHand)) {
                        break;
                    }
                    promises.push(this.raiseHand(value));
                    break;
                case "pip":
                    if (value === this.isPipMode) {
                        break;
                    }
                    if (value) {
                        promises.push(this.openPip());
                    } else {
                        this.closePip();
                    }
                    break;
                case "isTalkWhileMutedSuggestionDisabled":
                    this.disableTalkWhileMutedSuggestion();
                    break;
                case "isTalkWhileMutedSuggestionDismissed":
                    this.dismissTalkWhileMutedSuggestion();
                    break;
            }
        }
        await Promise.all(promises);
    }

    /**
     * @param {import("models").RtcSession} session
     * @param {TranslatedString} entry
     * @param {Object} [param2]
     * @param {Error} [param2.error]
     * @param {String} [param2.step] current step of the flow
     * @param {String} [param2.state] current state of the connection
     * @param {Boolean} [param2.important] if the log is important and should be kept even if logRtc is disabled
     */
    log(session, entry, param2 = {}) {
        if (!session) {
            return;
        }
        const { error, step, state, important, ...data } = param2;
        session.logStep = entry;
        if (!this.store.settings.logRtc && !important) {
            return;
        }
        console.debug(
            `%c${new Date().toLocaleString()} - [${entry}]`,
            "color: #e36f17; font-weight: bold;",
            session,
            param2
        );
        if (!this.logs) {
            return;
        }
        let sessionEntry = this.logs.entriesBySessionId[session.id];
        if (!sessionEntry) {
            this.logs.entriesBySessionId[session.id] = sessionEntry = {
                step: "",
                state: "",
                logs: [],
            };
        }
        if (step) {
            sessionEntry.step = step;
        }
        if (state) {
            sessionEntry.state = state;
        }
        sessionEntry.logs.push({
            event: `${new Date().toISOString()}: ${entry}`,
            error: error && {
                name: error.name,
                message: error.message,
                stack: error.stack && error.stack.split("\n"),
            },
            ...data,
        });
    }

    /**
     * @param {CustomEvent} param0
     * @param {Object} param0.detail
     * @param {String} param0.detail.name
     * @param {any} param0.detail.payload
     */
    async _handleNetworkUpdates({ detail: { name, payload } }) {
        if (!this.localChannel) {
            return;
        }
        switch (name) {
            case "broadcast":
                {
                    const {
                        senderId,
                        message: { sequence },
                    } = payload;
                    if (!sequence) {
                        return;
                    }
                    const session = await this.store["discuss.channel.rtc.session"].getWhenReady(
                        senderId
                    );
                    if (!session) {
                        return;
                    }
                    if (!session.sequence || session.sequence < sequence) {
                        session.sequence = sequence;
                    }
                }
                return;
            case "connection_change":
                {
                    const { id, state } = payload;
                    const session = this.store["discuss.channel.rtc.session"].get(id);
                    if (!session) {
                        return;
                    }
                    session.connectionState = state;
                }
                return;
            case "disconnect":
                {
                    const { sessionId } = payload;
                    const session = this.store["discuss.channel.rtc.session"].get(sessionId);
                    if (!session) {
                        return;
                    }
                    this.disconnect(session);
                }
                return;
            case "info_change":
                this.updateSessionInfo(payload);
                return;
            case "channel_info_change": {
                if (payload.stopCode === "recording_timeout") {
                    this.notification.add(_t("Recording stopped due to timeout"), {
                        type: "warning",
                        sticky: true,
                    });
                } else if (payload.stopCode === "disk_space_exhausted") {
                    this.notification.add(
                        _t("Recording cannot start due to insufficient disk space"),
                        { type: "danger", sticky: true }
                    );
                } else if (payload.stopCode === "recording_failed") {
                    this.notification.add(_t("Recording stopped due to an internal error"), {
                        type: "danger",
                        sticky: true,
                    });
                }
                this.recordingState = payload.state;
                return;
            }
            case "track":
                {
                    const { sessionId, type, track, active, sequence } = payload;
                    const session = await this.store["discuss.channel.rtc.session"].getWhenReady(
                        sessionId
                    );
                    if (!session || !this.localChannel) {
                        this.log(
                            this.selfSession,
                            `track received for unknown session ${sessionId} (${this.connectionType})`
                        );
                        return;
                    }
                    if (sequence && sequence < session.sequence) {
                        this.log(
                            session,
                            `track received for old sequence ${sequence} (${this.connectionType})`
                        );
                        return;
                    }
                    this.log(session, `${type} track received (${this.connectionType})`);
                    try {
                        await this.handleRemoteTrack({ session, track, type, active });
                    } catch {
                        // ignored, the session may be closing.
                        // this can happen when you join a call from another tab in which you have another session.
                    }
                    // makes sure we are not downloading a video that is not displayed
                    setTimeout(() => {
                        this.updateVideoDownload(session);
                    }, 2000);
                }
                return;
            case "recovery": {
                const { id } = payload;
                const session = this.store["discuss.channel.rtc.session"].get(id);
                if (
                    this.store.self_user?.share !== false ||
                    this.serverInfo ||
                    this.fallbackMode ||
                    !session?.channel.eq(this.localChannel)
                ) {
                    return;
                }
                this._p2pRecoveryCount++;
                if (this._p2pRecoveryCount > 1 || !hasTurn(this.effectiveIceServers)) {
                    this.upgradeConnectionDebounce();
                }
            }
        }
    }

    async _handleSfuClientStateChange({ detail: { state, cause } }) {
        this.log(this.localSession, `connection state change: ${state}`, { state, cause });
        this.localSession.connectionState = state;
        switch (state) {
            case this.SFU_CLIENT_STATE.AUTHENTICATED:
                // if we are hot-swapping connection type, we clear the p2p as late as possible
                this.p2pService.removeALlPeers();
                this.sfuClient.broadcast({ sequence: getSequence() });
                break;
            case this.SFU_CLIENT_STATE.CONNECTED:
                window.clearTimeout(this.sfuTimeout);
                this.sfuClient.updateInfo(this.formatInfo(), {
                    needRefresh: true, // asks the server to send the info from all the channel
                });
                this.sfuClient.updateUpload("audio", this.audioTrack);
                this.sfuClient.updateUpload("camera", this.cameraTrack);
                this.sfuClient.updateUpload("screen", this.screenTrack);
                this.recordingState = this.sfuClient.recordingState;
                this.can_record_audio = this.sfuClient.availableFeatures.recording.audio;
                this.can_record_transcription =
                    this.sfuClient.availableFeatures.recording.transcription;
                this.can_record_video = this.sfuClient.availableFeatures.recording.video;
                if (this.recordingRequest) {
                    this.setRecording(this.recordingRequest);
                }
                return;
            case this.SFU_CLIENT_STATE.CLOSED:
                {
                    if (!this.localChannel) {
                        return;
                    }
                    this.can_record_audio = false;
                    this.can_record_transcription = false;
                    this.can_record_video = false;
                    this.recordingState = {
                        audio: false,
                        transcription: false,
                        video: false,
                    };
                    let text;
                    if (cause === "full") {
                        text = _t("Channel full");
                        this.leaveCall();
                    } else {
                        text = _t(
                            "Connection to SFU server closed by the server, falling back to peer-to-peer"
                        );
                        this.log(this.localSession, text, { important: true });
                        this._downgradeConnection();
                    }
                    this.notification.add(text, {
                        type: "warning",
                    });
                }
                return;
        }
    }

    async _upgradeConnection() {
        const channelId = this.localChannel?.id;
        if (this.serverInfo || this.fallbackMode || !channelId) {
            return;
        }
        await rpc(
            "/mail/rtc/channel/upgrade_connection",
            { channel_id: channelId },
            { silent: true }
        );
    }

    /** @param {SessionInfoMap} payload */
    updateSessionInfo(payload) {
        if (!payload) {
            return;
        }
        if (this.isHost) {
            this._updateRemoteTabs(payload);
        }
        for (const [id, info] of Object.entries(payload)) {
            (async () => {
                const session = await this.store["discuss.channel.rtc.session"].getWhenReady(
                    Number(id)
                );
                if (!session || session.eq(this.localSession) || !this.channel) {
                    return;
                }
                // `isRaisingHand` is turned into the Date `raisingHand`
                this.setRemoteRaiseHand(session, info.isRaisingHand);
                assignDefined(session, {
                    is_muted: info.isSelfMuted ?? info.is_muted,
                    is_deaf: info.isDeaf ?? info.is_deaf,
                    isTalking: info.isTalking,
                    is_camera_on: info.isCameraOn ?? info.is_camera_on,
                    is_screen_sharing_on: info.isScreenSharingOn ?? info.is_screen_sharing_on,
                });
            })();
        }
    }

    async _downgradeConnection() {
        this.serverInfo = undefined;
        this.fallbackMode = true;
        this.connectionType = CONNECTION_TYPES.P2P;
        this.network.removeSfu();
        await this.call();
        this.updateUpload();
    }

    /**
     *
     * @param {Object} [param0={}]
     * @param {boolean} [param0.asFallback=false] whether the call is made as a fallback to the SFU, in which case
     * p2p connections are offered more eagerly as other participants may not offer them if their primary connection
     * type is SFU.
     * @return {Promise<void>}
     */
    async call({ asFallback = false } = {}) {
        if (asFallback && !this.fallbackMode) {
            return;
        }
        if (this.connectionType === CONNECTION_TYPES.SERVER) {
            if (this.sfuClient.state === this.SFU_CLIENT_STATE.DISCONNECTED) {
                window.clearTimeout(this.sfuTimeout);
                this.sfuTimeout = window.setTimeout(() => {
                    this.log(this.selfSession, "sfu connection timeout", { important: true });
                    this._downgradeConnection();
                }, 10000);
                await this.sfuClient.connect(this.serverInfo.url, this.serverInfo.jsonWebToken, {
                    channelUUID: this.serverInfo.channelUUID,
                    iceServers: this.effectiveIceServers,
                });
            }
            return;
        }
        if (!this.localChannel.hasRtcSessionActive) {
            return;
        }
        const sequence = getSequence();
        for (const session of this.localChannel.rtc_session_ids) {
            if (session.eq(this.localSession)) {
                continue;
            }
            this.p2pService.addPeer(session.id, { sequence });
        }
    }

    /**
     * @param {import("models").RtcSession} session
     * @param {MediaStreamTrack} track
     * @param {StreamType} type
     * @param {boolean} active false if the track is muted/disabled
     */
    async handleRemoteTrack({ session, track, type, active = true }) {
        session.updateStreamState(type, active);
        await this.updateStream(session, track, {
            mute: this.localSession.is_deaf,
            videoType: type,
        });
        this.updateActiveSession(session, type, { addVideo: true });
    }

    /**
     * @param {import("models").DiscussChannel} channel
     * @param {object} [initialState]
     * @param {boolean} [initialState.audio] whether to request and use the user audio input (microphone) at start
     * @param {boolean} [initialState.camera] whether to request and use the user video input (camera) at start
     */
    async joinCall(channel, { audio = true, camera = false } = {}) {
        if (!IS_CLIENT_RTC_COMPATIBLE) {
            this.notification.add(_t("Your browser does not support webRTC."), { type: "warning" });
            return;
        }
        this.hasPendingRequest = true;
        let data;
        try {
            data = await rpc(
                "/mail/rtc/channel/join_call",
                {
                    camera,
                    channel_id: channel.id,
                    check_rtc_session_ids: channel.rtc_session_ids.map((session) => session.id),
                },
                { silent: true }
            );
        } finally {
            this.hasPendingRequest = false;
        }
        this.pttExtension.subscribe();
        // Initializing a new session implies closing the current session.
        this.clear();
        this.localChannel = channel;
        this.store.insert(data);
        this.newLogs();
        this.updateAndBroadcastDebounce = debounce(
            async () => {
                if (!this.localSession) {
                    return;
                }
                await rpc(
                    "/mail/rtc/session/update_and_broadcast",
                    {
                        session_id: this.localSession.id,
                        values: pick(
                            this.localSession,
                            "is_camera_on",
                            "is_deaf",
                            "is_muted",
                            "is_screen_sharing_on"
                        ),
                    },
                    { silent: true }
                );
            },
            3000,
            { leading: true, trailing: true }
        );
        if (this.localChannel.self_member_id) {
            this.localChannel.self_member_id.rtc_inviting_session_id = undefined;
        }
        if (camera) {
            await this.toggleVideo("camera");
        }
        if (!this.selfSession) {
            return;
        }
        await this._initConnection();
        await this.resetMicAudioTrack({ force: audio });
        if (!this.localChannel?.id) {
            return;
        }
        this.soundEffects.play("call-join");
        this._host();
        this.cleanups.push(
            // only register the beforeunload event if there is a call as FireFox will not place
            // the pages with beforeunload listeners in the bfcache.
            subscribe(window, "beforeunload", (event) => {
                event.preventDefault();
            })
        );
        this.channel?.focusAvailableVideo();
        let isPipActionSupported = false;
        try {
            window.navigator.mediaSession.setActionHandler(
                "enterpictureinpicture",
                ({ enterPictureInPictureReason }) => {
                    if (enterPictureInPictureReason === "contentoccluded") {
                        this.openPip({ rootEl: this.rootEl });
                    }
                }
            );
            isPipActionSupported = true;
        } catch {
            // safely ignore, "enterpictureinpicture" event is not universally available.
        }
        if (isPipActionSupported) {
            this.cleanups.push(() =>
                window.navigator.mediaSession.setActionHandler("enterpictureinpicture", null)
            );
        }
    }

    newLogs() {
        this.logs = {
            channelId: this.localChannel.id,
            selfSessionId: this.localSession.id,
            start: new Date().toISOString(),
            hasTurn: hasTurn(this.effectiveIceServers),
            entriesBySessionId: {},
        };
    }

    /**
     * @param {Object} [param0={}]
     * @param  {boolean} [param0.download=false] true if we want to download the logs
     */
    dumpLogs({ download = false } = {}) {
        const logs = [];
        if (this.logs) {
            logs.push({
                type: "timeline",
                entry: this.logs.start,
                value: toRaw(this.logs),
            });
        }
        if (this.localChannel) {
            logs.push(this.buildSnapshot());
        }
        if (logs.length || download) {
            window.navigator.serviceWorker?.controller?.postMessage({
                name: SW_MESSAGE_TYPE.POST_RTC_LOGS,
                logs,
                download,
            });
        }
    }

    buildSnapshot() {
        const server = {};
        if (this.connectionType === CONNECTION_TYPES.SERVER) {
            server.info = toRaw(this.serverInfo);
            server.state = this.sfuClient?.state;
            server.errors = this.sfuClient?.errors.map((error) => error.message);
        }
        const sessions = this.localChannel.rtc_session_ids.map((session) => {
            const sessionInfo = {
                id: session.id,
                channelMemberId: session.channel_member_id?.id,
                state: session.connectionState,
                audioError: session.audioError,
                videoError: session.videoError,
                sfuConsumers: this.network?.getSfuConsumerStats(session.id),
            };
            if (session.eq(this.selfSession)) {
                sessionInfo.isSelf = true;
            }
            const audioEl = session.audioElement;
            if (audioEl) {
                sessionInfo.audio = {
                    state: audioEl.readyState,
                    muted: audioEl.muted,
                    paused: audioEl.paused,
                    networkState: audioEl.networkState,
                };
            }
            const peer = this.p2pService?.peers.get(session.id);
            if (peer) {
                sessionInfo.peer = {
                    id: peer.id,
                    state: peer.connection.connectionState,
                    iceState: peer.connection.iceConnectionState,
                };
            }
            return sessionInfo;
        });
        return {
            type: "snapshot",
            entry: new Date().toISOString(),
            value: {
                server,
                sessions,
                connectionType: this.connectionType,
                fallback: this.fallbackMode,
            },
        };
    }

    async ping() {
        const data = await rpc(
            "/discuss/channel/ping",
            {
                channel_id: this.localChannel.id,
                check_rtc_session_ids: this.localChannel.rtc_session_ids.map(
                    (session) => session.id
                ),
                rtc_session_id: this.localSession.id,
            },
            { silent: true }
        );
        this.store.insert(data);
    }

    disconnect(session) {
        const downloadTimeout = this.downloadTimeouts.get(session.id);
        if (downloadTimeout) {
            clearTimeout(downloadTimeout);
            this.downloadTimeouts.delete(session.id);
        }
        this.removeCallNotification("raise_hand_" + session.id);
        session.raisingHand = undefined;
        session.logStep = undefined;
        session.audioError = undefined;
        session.videoError = undefined;
        session.connectionState = undefined;
        session.isTalking = false;
        session.mainVideoStreamType = undefined;
        this.removeAudioFromSession(session);
        this.removeVideoFromSession(session);
        this.p2pService?.removePeer(session.id);
        this.log(session, "peer removed", { step: "peer removed" });
    }

    clear() {
        if (this.localChannel) {
            for (const session of this.localChannel.rtc_session_ids) {
                this.removeAudioFromSession(session);
                this.removeVideoFromSession(session);
                session.isTalking = false;
            }
        }
        this.exitFullscreen();
        this._remotelyHostedSessionId = undefined;
        this._remotelyHostedChannelId = undefined;
        window.clearTimeout(this._crossTabTimeoutId);
        this.cleanups.splice(0).forEach((cleanup) => cleanup());
        window.clearTimeout(this.sfuTimeout);
        this.sfuClient = undefined;
        this.network = undefined;
        this.can_record_audio = false;
        this.can_record_transcription = false;
        this.can_record_video = false;
        this.recordingRequest = null;
        this.audioContext?.close();
        this.recordingState = {
            audio: false,
            transcription: false,
            video: false,
        };
        this.audioContext = undefined;
        this._p2pRecoveryCount = 0;
        this.micRequestId++;
        this.micMuteToRestore = undefined;
        this.cancelPttMutedWarningTimeout();
        this.closeCallPermissionDialog?.();
        this.updateAndBroadcastDebounce?.cancel();
        this.disconnectAudioMonitor?.();
        this.disconnectMicAudioTrackListeners?.();
        this.micAudioTrack?.stop();
        this.screenAudioTrack?.stop();
        this.audioTrack?.stop();
        this.cameraTrack?.stop();
        this.screenTrack?.stop();
        this.fallbackMode = undefined;
        this.isPipMode = false;
        this.isMeetingReadyBannerDismissed = false;
        closeStream(this.sourceCameraStream);
        this.sourceCameraStream = null;
        closeStream(this.sourceScreenStream);
        this.sourceScreenStream = null;
        if (this.blurManager) {
            this.blurManager.close();
            this.blurManager = undefined;
        }
        this.update({
            audioTrack: undefined,
            cameraTrack: undefined,
            connectionType: undefined,
            disconnectAudioMonitor: undefined,
            disconnectMicAudioTrackListeners: undefined,
            fallbackMode: false,
            isSendingCamera: false,
            isSendingScreen: false,
            isMicAudioTrackMuted: false,
            isCallPermissionDialogOpen: false,
            isMicrophonePermissionWarningDismissed: false,
            isFullscreenHintDismissed: false,
            isPttMutedWarningDismissed: false,
            localChannel: undefined,
            localSession: undefined,
            micAudioTrack: undefined,
            screenAudioTrack: undefined,
            screenTrack: undefined,
            serverInfo: undefined,
            showPttMutedWarning: false,
            showTalkWhileMutedSuggestion: false,
            updateAndBroadcastDebounce: undefined,
        });
        this.pip?.close();
    }

    /**
     * @param {Boolean} is_deaf
     */
    async setDeaf(is_deaf) {
        this.updateAndBroadcast({ is_deaf });
        for (const session of this.localChannel.rtc_session_ids) {
            if (!session.audioElement) {
                continue;
            }
            session.audioElement.muted = is_deaf || session.isLocallyMuted;
        }
        await this.refreshMicAudioStatus();
    }

    async setOutputDevice(deviceId) {
        const promises = [];
        for (const session of this.localChannel.rtc_session_ids) {
            if (!session.audioElement) {
                continue;
            }
            promises.push(session.audioElement.setSinkId(deviceId));
        }
        await Promise.all(promises);
    }

    /**
     * @param {Boolean} is_muted
     */
    async setMute(is_muted) {
        this.updateAndBroadcast({ is_muted });
        await this.refreshMicAudioStatus();
    }

    /**
     * @param {Boolean} raise
     */
    async raiseHand(raise) {
        if (this.isRemote) {
            this._remoteAction({ raisingHand: raise });
            return;
        }
        if (!this.localSession || !this.localChannel) {
            return;
        }
        this.localSession.raisingHand = raise ? new Date() : undefined;
        await this._updateInfo();
    }

    /**
     * @param {boolean} isTalking
     */
    async setTalking(isTalking) {
        if (!this.localSession || isTalking === this.localSession.isTalking) {
            return;
        }
        this.localSession.isTalking = isTalking;
        if (!this.localSession.isMute) {
            this.pttExtension.notifyIsTalking(isTalking);
            await this.refreshMicAudioStatus();
        }
    }

    /**
     * Applies blur effect to a video stream using BlurManager.
     *
     * @param {MediaStream} videoStream - input video stream.
     * @returns {BlurManager} - BlurManager instance.
     */
    applyBlurEffect(videoStream) {
        return new BlurManager(videoStream, {
            backgroundBlur: this.store.settings.backgroundBlurAmount,
            edgeBlur: this.store.settings.edgeBlurAmount,
        });
    }

    /**
     * @param {string} type
     * @param {ContextOptions & ToggleVideoOptions} [options]
     */
    async toggleVideo(type, options = {}) {
        if (this.isRemote) {
            this.notification.add(UNAVAILABLE_AS_REMOTE, {
                type: "warning",
            });
            return;
        }
        if (!this.localChannel?.id) {
            return;
        }
        switch (type) {
            case "camera": {
                if (!this.cameraTrack && this.shouldShowMediaPermissionDialog("camera")) {
                    this.showMediaPermissionDialog("camera", { options });
                    return;
                }
                const track = this.cameraTrack;
                const isSendingCamera = options.force ?? !this.isSendingCamera;
                this.isSendingCamera = false;
                if (
                    (await this.setVideo(track, type, {
                        activateVideo: isSendingCamera,
                        rootRef: options.rootRef,
                        refreshStream: options.refreshStream,
                        sourceWindow: options.sourceWindow,
                    })) === false
                ) {
                    return;
                }
                break;
            }
            case "screen": {
                const track = this.screenTrack;
                const isSendingScreen = options.force ?? !this.isSendingScreen;
                this.isSendingScreen = false;
                await this.setVideo(track, type, {
                    activateVideo: isSendingScreen,
                    sourceWindow: options.sourceWindow,
                });
                break;
            }
        }
        if (!this.localSession) {
            return;
        }
        switch (type) {
            case "camera": {
                this.removeVideoFromSession(this.localSession, {
                    type: "camera",
                    cleanup: false,
                });
                if (this.cameraTrack) {
                    this.updateStream(this.localSession, this.cameraTrack);
                }
                // broadcast the new state right away: updating the upload waits
                // on the peer connections, and a peer that never completes its
                // handshake must not block the flag for everyone else
                this.updateAndBroadcast({
                    is_camera_on: !!this.isSendingCamera,
                });
                break;
            }
            case "screen": {
                if (!this.screenTrack) {
                    this.removeVideoFromSession(this.localSession, {
                        type: "screen",
                        cleanup: false,
                    });
                } else {
                    this.updateStream(this.localSession, this.screenTrack);
                }
                this.updateAndBroadcast({
                    is_screen_sharing_on: !!this.isSendingScreen,
                });
                break;
            }
        }
        const updatedTrack = type === "camera" ? this.cameraTrack : this.screenTrack;
        await this.network?.updateUpload(type, updatedTrack);
    }

    /**
     * @param {object} data
     * @param {boolean} [data.is_camera_on]
     * @param {boolean} [data.is_screen_sharing_on]
     * @param {boolean} [data.is_muted]
     * @param {boolean} [data.is_deaf]
     */
    updateAndBroadcast(data) {
        this._updateRemoteTabs({ [this.localSession.id]: data });
        assignDefined(this.localSession, data);
        this.updateAndBroadcastDebounce?.();
    }

    /**
     * Sets the enabled property of the local microphone audio track based on the
     * current session state. And notifies peers of the new audio state.
     */
    async refreshMicAudioStatus() {
        if (!this.micAudioTrack) {
            return;
        }
        this.micAudioTrack.enabled = !this.localSession.isMute && this.localSession.isTalking;
        this._updateInfo();
    }

    /**
     * Resolves to false when a newer camera request replaced this one.
     *
     * @param {MediaStreamTrack} track
     * @param {String} type 'camera' or 'screen'
     * @param {ContextOptions & SetVideoOptions} [options]
     */
    async setVideo(track, type, options = {}) {
        const cameraRequestId = type === "camera" ? ++this.cameraRequestId : undefined;
        const stopVideo = () => {
            if (track) {
                track.stop();
            }
            switch (type) {
                case "camera": {
                    this.cameraTrack = undefined;
                    closeStream(this.sourceCameraStream);
                    this.sourceCameraStream = null;
                    break;
                }
                case "screen": {
                    this.screenTrack = undefined;
                    closeStream(this.sourceScreenStream);
                    this.sourceScreenStream = null;
                    if (this.screenAudioTrack) {
                        this.screenAudioTrack = undefined;
                        this.updateAudioTrack();
                    }
                    break;
                }
            }
        };
        if (!options.activateVideo) {
            if (type === "screen") {
                this.soundEffects.play("screen-sharing");
            }
            if (type === "camera" && this.blurManager) {
                this.blurManager.close();
                this.blurManager = undefined;
            }
            stopVideo();
            return;
        }
        /** @type {MediaStream} */
        let sourceStream;
        const sourceWindow = options.sourceWindow ?? window;
        try {
            if (type === "camera") {
                if (this.sourceCameraStream && !options.refreshStream) {
                    sourceStream = this.sourceCameraStream;
                } else {
                    closeStream(this.sourceCameraStream);
                    this.sourceCameraStream = null;
                    sourceStream = await sourceWindow.navigator.mediaDevices.getUserMedia({
                        video: this.store.settings.cameraConstraints,
                    });
                }
            }
            if (type === "screen") {
                if (this.sourceScreenStream) {
                    sourceStream = this.sourceScreenStream;
                } else {
                    let controller = {};
                    try {
                        controller = new window.CaptureController();
                        controller.setFocusBehavior("no-focus-change");
                    } catch {
                        console.warn("CaptureController not supported");
                    }
                    sourceStream = await sourceWindow.navigator.mediaDevices.getDisplayMedia({
                        video: SCREEN_CONFIG,
                        audio: true,
                        controller,
                    });
                }
                this.soundEffects.play("screen-sharing");
            }
        } catch {
            if (type === "camera" && cameraRequestId !== this.cameraRequestId) {
                return false;
            }
            this.showMediaUnavailableWarning(
                {
                    camera: type === "camera",
                    screen: type === "screen",
                },
                options
            );
            stopVideo();
            return;
        }
        if (type === "camera" && cameraRequestId !== this.cameraRequestId) {
            closeStream(sourceStream);
            return false;
        }
        if (!this.selfSession) {
            closeStream(sourceStream);
            return;
        }
        let outputTrack = sourceStream ? sourceStream.getVideoTracks()[0] : undefined;
        const screenAudioTrack = sourceStream ? sourceStream.getAudioTracks()[0] : undefined;
        if (outputTrack) {
            outputTrack.addEventListener("ended", async () => {
                await this.toggleVideo(type, { force: false });
            });
            if (type === "camera" && isMobileOS()) {
                const settings = outputTrack.getSettings();
                if (settings?.facingMode) {
                    this.store.settings.cameraFacingMode = settings.facingMode;
                } else if (!this.store.settings.cameraFacingMode) {
                    this.store.settings.cameraFacingMode = "user";
                }
            }
        }
        if (this.store.settings.useBlur && type === "camera") {
            this.blurManager?.close();
            this.blurManager = undefined;
            let blurManager;
            try {
                blurManager = this.applyBlurEffect(sourceStream);
                this.blurManager = blurManager;
                const blurredStream = await blurManager.stream;
                outputTrack = blurredStream.getVideoTracks()[0];
            } catch (_e) {
                if (cameraRequestId === this.cameraRequestId) {
                    this.notification.add(_e.message, { type: "warning" });
                    this.store.settings.useBlur = false;
                }
                outputTrack = sourceStream.getVideoTracks()[0];
            }
            if (cameraRequestId !== this.cameraRequestId) {
                blurManager?.close();
                if (toRaw(this.blurManager) === blurManager) {
                    this.blurManager = undefined;
                }
                // a reused source stream is still owned by the current camera
                if (sourceStream !== this.sourceCameraStream) {
                    closeStream(sourceStream);
                }
                return false;
            }
        } else if (!this.store.settings.useBlur && type === "camera") {
            this.blurManager?.close();
            this.blurManager = undefined;
        }
        switch (type) {
            case "camera": {
                Object.assign(this, {
                    cameraTrack: outputTrack,
                    isSendingCamera: Boolean(outputTrack),
                    sourceCameraStream: sourceStream,
                });
                break;
            }
            case "screen": {
                Object.assign(this, {
                    isScreenTrackPaused: false,
                    isSendingScreen: Boolean(outputTrack),
                    screenAudioTrack: screenAudioTrack,
                    screenTrack: outputTrack,
                    sourceScreenStream: sourceStream,
                });
                break;
            }
        }
        if (this.screenAudioTrack) {
            this.updateAudioTrack();
        }
    }

    async updateAudioTrack() {
        const { micAudioTrack, screenAudioTrack } = this;
        if (!micAudioTrack && !screenAudioTrack) {
            return;
        }
        if (micAudioTrack && screenAudioTrack) {
            await this.audioContext?.close();
            this.audioContext = undefined;
            this.audioContext = new AudioContext();
            const micSource = this.audioContext.createMediaStreamSource(
                new MediaStream([micAudioTrack])
            );
            const screenSource = this.audioContext.createMediaStreamSource(
                new MediaStream([screenAudioTrack])
            );
            const destination = this.audioContext.createMediaStreamDestination();
            micSource.connect(destination);
            screenSource.connect(destination);
            this.audioTrack = destination.stream.getAudioTracks()[0];
        } else {
            this.audioTrack = micAudioTrack ?? screenAudioTrack;
            this.audioContext?.close();
            this.audioContext = undefined;
        }
        await this.network?.updateUpload("audio", this.audioTrack);
    }

    /**
     * @param {Object} param0
     * @param {boolean} [param0.force]
     * @param {ContextOptions} [options]
     */
    async resetMicAudioTrack({ force = false }, options = {}) {
        const micRequestId = ++this.micRequestId;
        const wasMuted = this.micMuteToRestore ?? Boolean(this.localSession?.is_muted);
        this.micMuteToRestore = undefined;
        this.disconnectMicAudioTrackListeners?.();
        this.micAudioTrack?.stop();
        this.micAudioTrack = undefined;
        this.isMicAudioTrackMuted = false;
        if (this.audioTrack !== this.screenAudioTrack) {
            this.audioTrack?.stop();
        }
        this.audioTrack = undefined;
        if (!this.localChannel) {
            return;
        }
        if (this.localSession) {
            this.setMute(true);
        }
        if (force) {
            this.micMuteToRestore = wasMuted;
            let micAudioTrack;
            try {
                const audioStream = await window.navigator.mediaDevices.getUserMedia({
                    audio: this.store.settings.audioConstraints,
                });
                micAudioTrack = audioStream.getAudioTracks()[0];
                if (micRequestId !== this.micRequestId) {
                    micAudioTrack.stop();
                    return;
                }
                this.micMuteToRestore = undefined;
                if (this.localSession) {
                    this.setMute(wasMuted);
                }
            } catch {
                if (micRequestId !== this.micRequestId) {
                    return;
                }
                this.micMuteToRestore = undefined;
                this.showMediaUnavailableWarning({ microphone: true }, options);
                this.updateAudioTrack();
                return;
            }
            if (!this.localSession) {
                // The getUserMedia promise could resolve when the call is ended
                // in which case the track is no longer relevant.
                micAudioTrack.stop();
                return;
            }
            micAudioTrack.addEventListener("ended", async () => {
                // this mostly happens when the user retracts microphone permission.
                await this.resetMicAudioTrack({ force: false });
                this.setMute(true);
            });
            micAudioTrack.enabled = !this.localSession.isMute && this.localSession.isTalking;
            this.micAudioTrack = micAudioTrack;
            this.setupMicAudioTrackListeners();
            this.linkVoiceActivationDebounce();
            this.updateAudioTrack();
        } else {
            this.updateAudioTrack();
        }
    }

    setupMicAudioTrackListeners() {
        if (!this.micAudioTrack) {
            this.isMicAudioTrackMuted = false;
            return;
        }
        const syncMutedState = () => {
            this.isMicAudioTrackMuted = this.micAudioTrack.muted;
        };
        const disconnectMute = subscribe(this.micAudioTrack, "mute", syncMutedState);
        const disconnectUnmute = subscribe(this.micAudioTrack, "unmute", syncMutedState);
        this.disconnectMicAudioTrackListeners = () => {
            disconnectMute();
            disconnectUnmute();
        };
        syncMutedState();
    }

    /**
     * Updates the talking volume for a session if the change exceeds the delta threshold,
     * avoiding unnecessary reactive re-renders for insignificant volume fluctuations.
     * @param {import("models").RtcSession} session
     * @param {number} volume volume in [0, 1]
     * @param {number} [delta] minimum change required to trigger an update
     */
    updateTalkingVolume(session, volume, delta = 0.05) {
        if (Math.abs(volume - session?.talkingVolume) > delta) {
            session.talkingVolume = volume;
        }
    }

    /**
     * Keeps the talking volume of a remote session up to date with its audio stream.
     *
     * @param {import("models").RtcSession} session
     * @param {MediaStream} audioStream
     * @returns {() => void} stops the monitoring, even when its setup is still pending
     */
    monitorRemoteAudio(session, audioStream) {
        const abortController = new AbortController();
        monitorAudio(audioStream.getAudioTracks()[0], {
            onTic: (volume) => this.updateTalkingVolume(session, volume),
            signal: abortController.signal,
        }).catch(() => {
            // ignore monitor setup failures.
        });
        return () => {
            abortController.abort();
            session.talkingVolume = 0;
        };
    }

    /**
     * Updates the way broadcast of the local audio track is handled,
     * attaches an audio monitor for voice activation if necessary.
     */
    async linkVoiceActivation() {
        this.disconnectAudioMonitor?.();
        if (!this.localSession) {
            return;
        }
        if (!this.localChannel || !this.micAudioTrack) {
            this.localSession.isTalking = false;
            await this.refreshMicAudioStatus();
            return;
        }
        const abortController = new AbortController();
        this.disconnectAudioMonitor = () => abortController.abort();
        try {
            await monitorAudio(this.micAudioTrack, {
                onThreshold: this.store.settings.usePushToTalk
                    ? undefined
                    : async (isAboveThreshold) => this.setTalking(isAboveThreshold),
                onTic: (volume) => this.updateTalkingVolume(this.localSession, volume),
                volumeThreshold: this.store.settings.voiceActivationThreshold,
                signal: abortController.signal,
            });
            if (abortController.signal.aborted) {
                return;
            }
        } catch {
            /**
             * The browser is probably missing audioContext,
             * in that case, voice activation is not enabled
             * and the microphone is always 'on'.
             */
            this.notification.add(_t("Your browser does not support voice activation"), {
                type: "warning",
            });
            this.disableTalkWhileMutedSuggestion();
            this.localSession.isTalking = true;
        }
        await this.refreshMicAudioStatus();
    }

    notifyServerDisconnect() {
        this.log(this.localSession, "self session deleted by the server, ending call", {
            important: true,
        });
        this.notification.add(_t("Disconnected from the call by the server"), {
            type: "warning",
        });
    }

    formatInfo() {
        this.localSession.is_camera_on = Boolean(this.cameraTrack);
        this.localSession.is_screen_sharing_on = Boolean(this.screenTrack);
        return this.localSession.info;
    }

    /**
     * @param {import("models").RtcSession} session
     * @param {MediaStreamTrack} track
     * @param {Object} [parm1]
     * @param {boolean} [parm1.mute]
     * @param {VideoType} [parm1.videoType]
     */
    async updateStream(session, track, { mute, videoType } = {}) {
        const stream = new window.MediaStream();
        stream.addTrack(track);
        if (track.kind === "audio") {
            const audioElement = session.audioElement || new window.Audio();
            audioElement.srcObject = stream;
            audioElement.load();
            audioElement.muted = mute || session.isLocallyMuted;
            audioElement.volume = session.getEffectiveVolume();
            // Using both autoplay and play() as safari may prevent play() outside of user interactions
            // while some browsers may not support or block autoplay.
            audioElement.autoplay = true;
            session.audioElement = audioElement;
            session.audioStream = stream;
            session.is_muted = false;
            session.isTalking = false;
            await session.playAudio();
        }
        if (track.kind === "video") {
            videoType = videoType
                ? videoType
                : track.id === this.cameraTrack?.id
                ? "camera"
                : "screen";
            session.videoStreams.set(videoType, stream);
            this.updateActiveSession(session, videoType, { addVideo: true });
        }
    }

    /**
     * @param {import("models").RtcSession} session
     * @param {Object} [param1]
     * @param {import("@mail/discuss/call/common/rtc_service").VideoType} [param1.type]
     * @param {boolean} [param1.cleanup] when removing streams from the local session, we may still want to keep
     * them alive, set to false to prevent the streams from being closed.
     */
    removeVideoFromSession(session, { type, cleanup = true } = {}) {
        if (type) {
            this.updateActiveSession(session, type);
            if (cleanup) {
                closeStream(session.videoStreams.get(type));
            }
            session.videoStreams.delete(type);
            if (
                this.selfSession.videoStreams.size === 0 &&
                this.selfSession.eq(this.localChannel.activeRtcSession)
            ) {
                this.localChannel.activeRtcSession = undefined;
            }
        } else {
            if (cleanup) {
                for (const stream of session.videoStreams.values()) {
                    closeStream(stream);
                }
            }
            session.videoStreams.clear();
        }
    }
    /**
     * @param {import("models").RtcSession} session
     */
    removeAudioFromSession(session) {
        session.talkingVolume = 0;
        closeStream(session.audioStream);
        if (session.audioElement) {
            session.audioElement.pause();
            try {
                session.audioElement.srcObject = undefined;
            } catch {
                // ignore error during remove, the value will be overwritten at next usage anyway
            }
        }
        session.audioStream = undefined;
    }

    /**
     * @param {import("models").RtcSession} session
     * @param {VideoType} [videoType]
     * @param {Object} [parm2]
     * @param {boolean} [parm2.addVideo]
     */
    updateActiveSession(session, videoType, { addVideo = false } = {}) {
        const activeRtcSession = this.localChannel.activeRtcSession;
        if (addVideo) {
            if (videoType === "screen") {
                if (this.localChannel.pinnedRtcSession) {
                    // A manual pin owns the main window; don't let a new screenshare steal focus.
                    return;
                }
                this.localChannel.activeRtcSession = session;
                session.mainVideoStreamType = videoType;
                // A new screenshare takes over the main window. In the tiled/sidebar layouts switch
                // to the sidebar so the shared screen is highlighted with participants stacked beside
                // it (auto already does this via Call.resolvedCallLayout; spotlight keeps its single
                // focused tile).
                const layout = this.store.settings.callLayout;
                if (layout === CALL_GRID_LAYOUT.TILED || layout === CALL_GRID_LAYOUT.SIDEBAR) {
                    this.store.settings.callLayout = CALL_GRID_LAYOUT.SIDEBAR;
                }
                return;
            }
            if (activeRtcSession && session.hasVideo && !session.isMainVideoStreamActive) {
                session.mainVideoStreamType = videoType;
            }
            return;
        }
        if (!activeRtcSession || activeRtcSession.notEq(session)) {
            return;
        }
        if (activeRtcSession.isMainVideoStreamActive) {
            if (videoType === session.mainVideoStreamType) {
                if (videoType === "screen") {
                    session.mainVideoStreamType = "camera";
                } else if (
                    this.actionsStack.includes("camera-on") &&
                    this.actionsStack.includes("share-screen")
                ) {
                    session.mainVideoStreamType = "screen";
                }
            }
        }
    }

    /**
     * @param {import("models").RtcSession} rtcSession
     * @param {Object} [param1]
     * @param {number} [param1.viewCountIncrement=0] can be a negative value to decrement
     */
    updateVideoDownload(rtcSession, { viewCountIncrement = 0 } = {}) {
        rtcSession.videoComponentCount += viewCountIncrement;
        const downloadTimeout = this.downloadTimeouts.get(rtcSession.id);
        if (downloadTimeout) {
            this.downloadTimeouts.delete(rtcSession.id);
            window.clearTimeout(downloadTimeout);
        }
        if (rtcSession.videoComponentCount > 0) {
            this.network?.updateDownload(rtcSession.id, {
                camera: true,
                screen: true,
            });
        } else {
            /**
             * We wait a bit before pausing a download to avoid flickering, if the user stops downloading and starts again
             * soon after, it is not worth pausing the download.
             */
            this.downloadTimeouts.set(
                rtcSession.id,
                window.setTimeout(() => {
                    this.downloadTimeouts.delete(rtcSession.id);
                    this.network?.updateDownload(rtcSession.id, {
                        camera: false,
                        screen: false,
                    });
                }, 1000)
            );
        }
    }
}

Rtc.register();

export const rtcService = {
    dependencies: ["mail.store"],
    /**
     * @param {import("@web/env").OdooEnv} env
     * @param {import("services").ServiceFactories} services
     */
    start(env, services) {
        const store = services["mail.store"];
        const rtc = store.rtc;
        const pttExtension = usePlugin(PttExtensionPlugin);
        pttExtension.rtc = rtc;
        rtc.pttExtension = pttExtension;
        usePlugin(CallInvitationsPlugin);
        rtc.pip = usePlugin(PipPlugin);
        rtc.onChange(
            () => [rtc.pip.isActive()],
            function onChangePipMode(isPipMode) {
                if (!isPipMode) {
                    if (rtc.viewToRestore !== VIEW_TO_RESTORE.NONE && rtc.channel) {
                        rtc.enterFullscreen();
                    }
                    rtc.viewToRestore = VIEW_TO_RESTORE.NONE;
                    rtc.channel?.openChatWindow();
                }
                rtc.isPipMode = isPipMode;
                rtc._postToTabs({
                    type: CROSS_TAB_HOST_MESSAGE.PIP_CHANGE,
                    changes: { isPipMode },
                });
            },
            { immediate: true, initialRun: false }
        );
        rtc.onChange(
            () => [store.meetingViewOpened],
            function onChangeMeetingViewOpened(meetingViewOpened) {
                if (!meetingViewOpened) {
                    rtc.channel?.resetCallFocus();
                }
            },
            { immediate: true, initialRun: false }
        );
        rtc.dialog = usePlugin(DialogPlugin);
        rtc.fullscreen = usePlugin(MailFullscreenPlugin);
        rtc.onChange(
            () => [rtc.fullscreen.id()],
            function onChangeFullscreen(fullscreenId) {
                const wasFullscreen = rtc.isFullscreen;
                rtc.isFullscreen = fullscreenId === CALL_FULLSCREEN_ID;
                if (
                    rtc.screenTrack &&
                    rtc.displaySurface !== "browser" &&
                    fullscreenId === CALL_FULLSCREEN_ID
                ) {
                    rtc.setScreenTrackPaused(true);
                } else if (!rtc.isFullscreen) {
                    if (wasFullscreen && rtc.screenTrack) {
                        rtc.setScreenTrackPaused(false);
                    }
                }
            },
            { immediate: true, initialRun: false }
        );
        rtc.mediaPermissionsPromise = Promise.all([
            window.navigator.permissions
                ?.query({ name: "microphone" })
                .then((status) => {
                    rtc.microphonePermission = status.state;
                    status.onchange = () => (rtc.microphonePermission = status.state);
                })
                .catch(() => {}),
            window.navigator.permissions
                ?.query({ name: "camera" })
                .then((status) => {
                    rtc.cameraPermission = status.state;
                    status.onchange = () => (rtc.cameraPermission = status.state);
                })
                .catch(() => {}),
        ]);
        rtc.p2pService = usePlugin(DiscussP2PPlugin).p2p;
        rtc.p2pService.acceptOffer = async (id, sequence) => {
            const session = await store["discuss.channel.rtc.session"].getWhenReady(Number(id));
            /**
             * We only accept offers for new connections (higher sequence),
             * or offers that renegotiate an existing connection (same sequence).
             */
            return sequence >= session?.sequence;
        };
        const bus = usePlugin(BusPlugin);
        bus.subscribe("discuss.channel.rtc.session/sfu_hot_swap", async ({ serverInfo }) => {
            if (!rtc.localSession) {
                return;
            }
            if (rtc.serverInfo?.channelUUID === serverInfo.channelUUID) {
                // we clear peers as inbound p2p connections may still be active
                rtc.p2pService.removeALlPeers();
                // no reason to swap if the server is the same, if at some point we want to force a swap
                // there should be an explicit flag in the event payload.
                return;
            }
            rtc.serverInfo = serverInfo;
            await rtc._initConnection();
        });
        bus.subscribe("discuss.channel.rtc.session/ended", ({ sessionId }) => {
            if (rtc.localSession?.id === sessionId) {
                rtc.notifyServerDisconnect();
                rtc.endCall();
            }
        });
        bus.subscribe("discuss.channel.rtc.session/update_and_broadcast", (payload) => {
            const { store_data, channelId } = payload;
            /**
             * If this event comes from the channel of the current call, information is shared in real time
             * through the peer to peer connection. So we do not use this less accurate broadcast.
             */
            if (channelId !== rtc.channel?.id) {
                rtc.store.insert(store_data);
            }
        });
        /**
         * Attempts to play RTC medias when a user shows signs of presence (interaction with the page) as
         * they cannot be played on windows that have not been interacted with.
         */
        usePlugin(PresencePlugin).bus.addEventListener(
            "presence",
            () => {
                env.bus.trigger("RTC-SERVICE:PLAY_MEDIA");
            },
            { once: true }
        );
        return rtc;
    },
};

registry.category("services").add("discuss.rtc", rtcService);
