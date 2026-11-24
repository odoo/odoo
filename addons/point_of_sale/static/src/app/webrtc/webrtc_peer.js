import { WebRtcHeartbeat } from "@point_of_sale/app/webrtc/webrtc_heartbeat";
import { WebRtcIceRestart } from "@point_of_sale/app/webrtc/webrtc_ice_restart";
import { WebRtcTrickle } from "@point_of_sale/app/webrtc/webrtc_trickle";

// STUN servers
const ICE_SERVERS = [{ urls: ["stun:stun1.l.google.com:19302", "stun:stun2.l.google.com:19302"] }];

/**
 * One connection to another device: its RTCPeerConnection, its data channel
 * and the heartbeat on it. Reports its events to the plugin, which decides
 * what to do with them (retry, close...).
 */
export class WebRtcPeer {
    closed = false;
    channel = null;
    // Offer whose answer is applied: another answer to it is ignored.
    answeredAttempt = null;
    // Connected at least once: worth an ICE restart when it breaks.
    wasConnected = false;
    iceRestart = new WebRtcIceRestart();

    /**
     * @param {Object} params
     * @param {string} params.id - id of the other device
     * @param {number} params.attempt - number of the offer of the connection
     * @param {import("./logs/webrtc_logger").WebRtcLogger} params.logger
     * @param {(state: string) => void} params.onStateChange
     * @param {() => void} params.onOpen
     * @param {(message: Object) => void} params.onMessage - except the heartbeat
     * @param {(reason: string) => void} params.onBroken - channel closed or
     *  silent: the connection must be rebuilt
     * @param {(candidates: RTCIceCandidateInit[]) => void} params.onCandidates -
     *  network candidates found, to send to the other device
     */
    constructor({ id, attempt, logger, onStateChange, onOpen, onMessage, onBroken, onCandidates }) {
        Object.assign(this, {
            id,
            attempt,
            logger,
            onStateChange,
            onOpen,
            onMessage,
            onBroken,
            onCandidates,
        });
        this.pc = new RTCPeerConnection({ iceServers: ICE_SERVERS });
        this.pc.onconnectionstatechange = () => this.onStateChange(this.pc.connectionState);
        this.trickle = new WebRtcTrickle({ pc: this.pc, onCandidates });
        this.pc.onicecandidate = ({ candidate }) => this.trickle.onLocalCandidate(candidate);
        this.heartbeat = new WebRtcHeartbeat({
            id,
            logger,
            isCurrent: (channel) => this.isCurrent(channel),
            onSilent: () => this.onBroken("no heartbeat"),
        });
    }

    /**
     * Creates the data channel and the offer.
     *
     * @returns {Promise<RTCSessionDescriptionInit>}
     */
    async createOffer() {
        this.setChannel(this.pc.createDataChannel("pos"));
        await this.pc.setLocalDescription(await this.pc.createOffer());
        return this.pc.localDescription.toJSON();
    }

    /**
     * Creates an offer that restarts ICE on this connection: a new network
     * path, same data channel.
     *
     * @returns {Promise<RTCSessionDescriptionInit>}
     */
    async createRestartOffer() {
        this.trickle.hold();
        this.pc.restartIce();
        await this.pc.setLocalDescription(await this.pc.createOffer());
        return this.pc.localDescription.toJSON();
    }

    /**
     * Applies a restart offer of the other device, answered by
     * `createRestartAnswer`.
     *
     * @param {RTCSessionDescriptionInit} offer
     * @returns {Promise<void>}
     */
    applyRestartOffer(offer) {
        this.trickle.hold();
        return this.pc.setRemoteDescription(offer);
    }

    /**
     * Creates and sets the answer to the last restart offer.
     *
     * @param {() => boolean} isStale - the offer was replaced
     * @returns {Promise<RTCSessionDescriptionInit|null>} null if stale
     */
    async createRestartAnswer(isStale) {
        const answer = await this.pc.createAnswer();
        if (isStale()) {
            return null;
        }
        await this.pc.setLocalDescription(answer);
        return isStale() ? null : this.pc.localDescription.toJSON();
    }

    /**
     * Applies the offer of the other device and creates the answer.
     *
     * @param {RTCSessionDescriptionInit} offer
     * @returns {Promise<RTCSessionDescriptionInit>}
     */
    async createAnswer(offer) {
        this.pc.ondatachannel = ({ channel }) => this.setChannel(channel);
        await this.pc.setRemoteDescription(offer);
        await this.pc.setLocalDescription(await this.pc.createAnswer());
        return this.pc.localDescription.toJSON();
    }

    /**
     * Applies the answer of the other device.
     *
     * @param {RTCSessionDescriptionInit} answer
     * @returns {Promise<void>}
     */
    applyAnswer(answer) {
        return this.pc.setRemoteDescription(answer);
    }

    // ----- Candidates ----- //

    /**
     * Adds the candidates of the other device. A failure is only logged: the
     * other candidates may still work.
     *
     * @param {RTCIceCandidateInit[]} candidates
     */
    addCandidates(candidates) {
        for (const candidate of candidates) {
            this.pc.addIceCandidate(candidate).catch((error) => {
                if (!this.closed) {
                    this.logger.logError("Failed to add a candidate", error, this.id);
                }
            });
        }
    }

    /**
     * Uses `channel` to talk to the other device: starts the heartbeat once
     * open, and passes the received messages to the plugin.
     *
     * @param {RTCDataChannel} channel
     */
    setChannel(channel) {
        if (this.closed) {
            return;
        }
        this.channel = channel;
        channel.onopen = () => this.onChannelOpen(channel);
        channel.onmessage = ({ data }) => this.onChannelMessage(channel, data);
        channel.onerror = ({ error }) => this.onChannelError(error);
        channel.onclose = () => this.onChannelClose();
    }

    /**
     * Called when `channel` opens: tells the plugin and starts the heartbeat.
     *
     * @param {RTCDataChannel} channel
     */
    onChannelOpen(channel) {
        this.logger.log("channel", "open", this.id);
        this.onOpen();
        this.heartbeat.start(channel);
    }

    /**
     * Handles the data received on `channel`: answers the heartbeat, passes
     * the other valid messages to the plugin.
     *
     * @param {RTCDataChannel} channel
     * @param {string} data
     */
    onChannelMessage(channel, data) {
        // Sent before its channel was replaced: must not affect the new one.
        if (!this.isCurrent(channel)) {
            return;
        }
        // Even an invalid message shows that the other device is there.
        this.heartbeat.resetSilenceTimer(channel);
        const message = this.parseMessage(data);
        if (!message) {
            const from = this.logger.shortId(this.id);
            this.logger.log("message", `ignored invalid message from ${from}`, this.id);
            return;
        }
        switch (message.type) {
            case "ping":
                this.heartbeat.send(channel, "pong");
                return;
            case "pong":
                return;
            default:
                this.onMessage(message);
        }
    }

    /**
     * Logs an error of the channel, which closes it right after.
     *
     * @param {Error} error
     */
    onChannelError(error) {
        this.logger.logError("Channel error", error, this.id);
    }

    /**
     * Called when the channel closes without a "bye" first: it broke.
     */
    onChannelClose() {
        this.onBroken("channel closed");
    }

    /**
     * Whether `channel` is still the one of this open connection, and not a
     * replaced one whose events must be ignored.
     *
     * @param {RTCDataChannel} channel
     * @returns {boolean}
     */
    isCurrent(channel) {
        return !this.closed && this.channel === channel;
    }

    /**
     * Whether the data channel is open, to send messages on it.
     *
     * @returns {boolean}
     */
    get isOpen() {
        return this.channel?.readyState === "open";
    }

    /**
     * Sends `message` ({ type, ... }) to the other device. A failure is only
     * logged.
     *
     * @param {Object} message
     */
    send(message) {
        const description = this.logger.describeMessage(message);
        try {
            this.channel.send(JSON.stringify(message));
        } catch (error) {
            this.logger.logError(`Failed to send ${description}`, error, this.id);
            return;
        }
        const to = this.logger.shortId(this.id);
        this.logger.log("message", `sent ${description} to ${to}`, this.id);
    }

    /**
     * Tells the other device that this one leaves, so that it doesn't try to
     * reconnect.
     */
    sendBye() {
        try {
            this.channel.send(JSON.stringify({ type: "bye" }));
        } catch (error) {
            this.logger.logError("Failed to say bye", error, this.id);
        }
    }

    /**
     * Closes the connection for good, without reporting it to the plugin.
     */
    close() {
        this.closed = true;
        this.heartbeat.stop();
        this.iceRestart.stop();
        this.trickle.close();
        this.pc.onconnectionstatechange = null;
        this.pc.onicecandidate = null;
        if (this.channel) {
            this.channel.onclose = null;
            this.channel.onerror = null;
            this.channel.close();
        }
        this.pc.close();
    }

    /**
     * Parses a received message: JSON with a string `type`
     *
     * @param {string} data - received on a data channel
     * @returns {Object|null} the message, or null if it isn't a valid one
     */
    parseMessage(data) {
        let message;
        try {
            message = JSON.parse(data);
        } catch {
            return null;
        }
        if (typeof message?.type !== "string") {
            return null;
        }
        if (message.type === "text" && typeof message.text !== "string") {
            return null;
        }
        return message;
    }
}
