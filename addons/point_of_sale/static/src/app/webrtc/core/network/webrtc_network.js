import { signal } from "@odoo/owl";
import { uuidv4 } from "@point_of_sale/utils";
import { WebRtcRetries } from "@point_of_sale/app/webrtc/core/utils/webrtc_retry";
import { WebRtcAnnouncer } from "@point_of_sale/app/webrtc/core/network/webrtc_announcer";
import { WebRtcLogger } from "@point_of_sale/app/webrtc/logs/webrtc_logger";
import { WebRtcPeer } from "@point_of_sale/app/webrtc/core/peer/webrtc_peer";

// Timeouts
const ATTEMPT_TIMEOUT = 15000;
const RESTART_DELAY = 5000;

// Ids of the last messages handled, to ignore their other copies
const MAX_HANDLED_IDS = 500;

/**
 * Peer-to-peer connections (WebRTC data channels) between devices, the server
 * only relaying the signaling. A subclass names its `Signaling` and `Relay`.
 * Flows and edge cases: https://drive.google.com/file/d/1oOsk3Ntvg2agq1es6q8xlqVrJdNOBOZS/view?usp=sharing
 */
export class WebRtcNetwork {
    /** @type {typeof import("./webrtc_signaling").WebRtcSignaling} */
    static Signaling = null;
    /** @type {typeof import("./webrtc_relay").WebRtcRelay | null} */
    static Relay = null;
    // Whether the broadcasts sent before any device is heard from wait for one.
    static waitForDevices = false;

    peerStates = signal.Map(new Map());

    /**
     * @param {Object} params
     * @param {import("@bus/services/bus_plugin").BusPlugin} params.bus
     * @param {WebRtcLogger} [params.logger]
     */
    constructor({ bus, logger = new WebRtcLogger() }) {
        this.bus = bus;
        this.logger = logger;
        this.id = this.generateId();
        this.previousIds = new Set();
        this.started = false;
        this.stopped = false;
        /** @type {Map<string, WebRtcPeer>} */
        this.peers = new Map();
        // Ids of the devices heard from whose channel isn't open: the relay
        // sends to them.
        this.unreachable = new Set();
        this.lastAttempt = 0;
        this.retries = new WebRtcRetries();
        /** @type {Map<string, (message: Object, peerId: string) => void>} */
        this.messageHandlers = new Map();
        this.handledMessageIds = new Set();
        this.addMessageHandler("bye", (message, peerId) => this.onByeMessage(peerId));
        this.addMessageHandler("text", (message, peerId) => this.onTextMessage(message, peerId));

        const { Signaling, Relay } = this.constructor;
        if (!Signaling) {
            throw new Error("WebRTC: a network must define its signaling");
        }
        this.signaling = new Signaling({
            bus,
            logger,
            getId: () => this.id,
            onSignal: (message) => this.onSignal(message),
        });
        this.relay = Relay
            ? new Relay({
                  bus,
                  logger,
                  getId: () => this.id,
                  isOwnId: (id) => this.isOwnId(id),
                  onMessage: (from, message) => this.onRelayMessage(from, message),
                  held: this.constructor.waitForDevices,
              })
            : null;
        this.announcer = new WebRtcAnnouncer({
            signal: (message) => this.signal(message),
            logger: this.logger,
        });

        this.listeners = new AbortController();
        const options = { signal: this.listeners.signal };
        window.addEventListener("pagehide", () => this.stop("pagehide"), options);
        window.addEventListener("pageshow", ({ persisted }) => persisted && this.resume(), options);
        document.addEventListener("visibilitychange", () => this.onVisibilityChange(), options);
        bus.addEventListener("BUS:DISCONNECT", () => this.announcer.onBusDisconnected(), options);
        bus.addEventListener("BUS:RECONNECT", () => this.onBusConnected(), options);
        bus.addEventListener("BUS:CONNECT", () => this.onBusConnected(), options);
    }

    /**
     * Joins the network: starts the relay (if any), listens to the signaling
     * and announces this device, even without WebRTC.
     *
     * @param {Object} params - passed to the relay and the signaling
     */
    start(params) {
        this.relay?.start(params);
        if (!this.canConnect()) {
            this.logger.log("lifecycle", "WebRTC not supported by this browser");
        }
        this.started = true;
        this.signaling.start(params);
        this.announcer.tryAnnounce();
    }

    /**
     * Whether this device can connect over WebRTC (the browser supports it).
     *
     * @returns {boolean}
     */
    canConnect() {
        return Boolean(window.RTCPeerConnection);
    }

    /**
     * Leaves the network for good and removes its listeners.
     */
    destroy() {
        this.stop("destroyed");
        this.listeners.abort();
    }

    /**
     * Whether this device joined the network.
     *
     * @returns {boolean}
     */
    get isStarted() {
        return this.started;
    }

    /**
     * A new id for this device.
     *
     * @returns {string}
     */
    generateId() {
        return uuidv4();
    }

    /**
     * Whether `id` is the id of this device, current or previous.
     *
     * @param {string} id
     * @returns {boolean}
     */
    isOwnId(id) {
        return id === this.id || this.previousIds.has(id);
    }

    /**
     * Joins again with a new id when the page comes back from the
     * back/forward cache, as leaving it closed the connections.
     */
    resume() {
        if (!this.started) {
            return;
        }
        this.stopped = false;
        // The other devices would ignore an announce from the old id.
        this.previousIds.add(this.id);
        this.id = this.generateId();
        this.logger.log(
            "lifecycle",
            `restored from the back/forward cache, new id ${this.logger.shortId(this.id)}`
        );
        this.announcer.tryAnnounce();
    }

    /**
     * Announces this device again when its page is shown: while hidden (e.g.
     * a frozen background tab), the other devices may have given up on it.
     */
    onVisibilityChange() {
        if (!this.started || this.stopped || document.visibilityState !== "visible") {
            return;
        }
        this.logger.log("lifecycle", "page visible again");
        this.announcer.tryAnnounce();
    }

    /**
     * The network is back: flushes the relayed messages, announces again if
     * needed, forgets the devices given up and restarts the broken connections.
     */
    onBusConnected() {
        this.relay?.flush();
        if (!this.started || this.stopped) {
            return;
        }
        this.announcer.onBusConnected();
        for (const [peerId, retry] of this.retries) {
            if (!retry.exhausted) {
                continue;
            }
            if (retry.timer.isPending) {
                // An attempt started after giving up keeps its timeout.
                retry.failures = 0;
            } else {
                this.resetRetries(peerId);
            }
        }
        for (const [peerId, peer] of this.peers) {
            if (["disconnected", "failed"].includes(peer.pc.connectionState)) {
                this.restart(peerId);
            }
        }
    }

    /**
     * Leaves the network: says bye to the connected devices and closes all
     * the connections. Called when the page is hidden or the network destroyed.
     *
     * @param {string} reason - logged
     */
    stop(reason) {
        this.stopped = true;
        this.logger.log("lifecycle", `stopped: ${reason}`);
        this.announcer.stop();
        for (const peerId of this.retries.keys()) {
            this.resetRetries(peerId);
        }
        for (const [peerId, peer] of this.peers) {
            if (peer.isOpen) {
                peer.sendBye();
            }
            this.closePeer(peerId, "stopped");
        }
    }

    /**
     * Sends `message` ({ type, ... }) to every device with an open channel,
     * then through the relay (if any) to the other devices, each receiving it once.
     *
     * @param {Object} message
     * @param {Object} [options]
     * @param {boolean} [options.relay=true] - false to only send over WebRTC
     * @param {boolean} [options.replacePending=false] - true to drop the
     *  messages of the same type still waiting to be relayed
     */
    broadcast(message, { relay = true, replacePending = false } = {}) {
        message = { ...message, messageId: uuidv4() };
        const description = this.logger.describeMessage(message);
        const reached = [];
        for (const [peerId, peer] of this.peers) {
            if (!peer.isOpen) {
                const channel = peer.channel;
                const state = channel ? `channel ${channel.readyState}` : "no channel";
                const to = this.logger.shortId(peerId);
                this.logger.log("message", `not sent ${description} to ${to}: ${state}`, peerId);
                continue;
            }
            if (peer.send(message)) {
                reached.push(peerId);
            }
        }
        if (relay && this.relay && (this.relay.held || this.shouldRelay(reached))) {
            this.relay.send(message, reached, { replacePending });
        }
    }

    /**
     * Whether a broadcast must also go through the relay: when a connected,
     * connecting or unreachable device wasn't `reached` over WebRTC.
     *
     * @param {string[]} reached
     * @returns {boolean}
     */
    shouldRelay(reached) {
        return (
            reached.length < this.peers.size ||
            [...this.unreachable].some((id) => !reached.includes(id))
        );
    }

    // ----- Signaling ----- //

    /**
     * Sends a signaling message through the server (patched by the tours).
     *
     * @param {Object} message - { type, to?, ... }, without `from`
     * @returns {Promise<void>}
     */
    signal(message) {
        return this.signaling.send(message);
    }

    /**
     * Logs that the signaling message `what` from `from` was ignored.
     *
     * @param {string} what
     * @param {string} from
     * @param {string} reason
     */
    logIgnored(what, from, reason) {
        const text = `ignored ${what} from ${this.logger.shortId(from)}: ${reason}`;
        this.logger.log("signal", text, from);
    }

    /**
     * Handles a signaling message for this device. Its sender gets the
     * broadcasts through the relay until its channel opens.
     *
     * @param {Object} message - { type, from, to?, ... }
     */
    onSignal(message) {
        if (this.stopped) {
            return;
        }
        if (!this.peers.get(message.from)?.isOpen) {
            this.addUnreachable(message.from);
        }
        switch (message.type) {
            case "announce":
                return this.onAnnounce(message);
            case "offer":
                return this.onOffer(message);
            case "answer":
                return this.onAnswer(message);
            case "candidates":
                return this.onCandidates(message);
        }
    }

    /**
     * Another device is here: the smaller id sends the offer, the bigger one
     * announces back. A connected device reconnects only if it lost it.
     *
     * @param {Object} message
     * @param {string} message.from
     * @param {string} [message.to] - set if only for this device
     */
    onAnnounce({ from, to }) {
        const peer = this.peers.get(from);
        const pc = peer?.pc;
        if (pc && to && this.id < from && peer.wasConnected) {
            // The other device lost the connection: a restart can't work.
            this.logger.log("peer", "the other device lost the connection", from);
            this.resetRetries(from);
            this.connect(from);
            return;
        }
        if (pc) {
            this.logIgnored("announce", from, `existing connection (${pc.connectionState})`);
            return;
        }

        // Smaller id: send the offer. A directed announce is a retry, keep its failures.
        if (this.id < from) {
            if (!to) {
                this.resetRetries(from);
            }
            this.connect(from);
        }

        // The newcomer has the smaller id: it sends the offer.
        else if (!to) {
            this.resetRetries(from);
            this.announceTo(from);
        }
    }

    /**
     * Asks `peerId` (smaller id) to send an offer; retried if none comes in time.
     *
     * @param {string} peerId
     */
    announceTo(peerId) {
        if (this.canConnect()) {
            this.setAttemptTimeout(peerId, "no offer");
        }
        this.signal({ type: "announce", to: peerId }).catch((error) =>
            this.logger.logError("Failed to announce", error, peerId)
        );
    }

    /**
     * Opens a new connection to `peerId` by sending it an offer.
     * Only the smaller id of the pair calls it.
     *
     * @param {string} peerId
     * @returns {Promise<void>}
     */
    async connect(peerId) {
        if (!this.canConnect()) {
            // Can't offer: ask for one, so that the other device relays to this one.
            this.announceTo(peerId);
            return;
        }
        this.closePeer(peerId, "replaced");
        this.logger.log("peer", "creating offer", peerId);
        this.setAttemptTimeout(peerId, "no answer");
        let peer = null;
        try {
            const attempt = ++this.lastAttempt;
            peer = this.createPeer(peerId, attempt);
            const sdp = await peer.createOffer();
            if (peer.closed) {
                return;
            }
            await this.signal({ type: "offer", to: peerId, attempt, sdp });
            peer.trickle.start();
        } catch (error) {
            if (peer?.closed) {
                return;
            }
            this.logger.logError("Failed to send the offer", error, peerId);
            this.closeAndRetry(peerId, "offer failed");
        }
    }

    /**
     * Answers the offer of `from`, closing any previous connection to it,
     * unless the offer restarts it.
     *
     * @param {Object} message
     * @param {string} message.from
     * @param {number} message.attempt - number of the offer
     * @param {boolean} [message.restart] - restarts ICE on the connection
     * @param {RTCSessionDescriptionInit} message.sdp
     * @returns {Promise<void>}
     */
    async onOffer({ from, attempt, restart, sdp }) {
        if (!this.canConnect()) {
            this.logIgnored("offer", from, "WebRTC not supported");
            return;
        }
        if (restart) {
            return this.onRestartOffer({ from, attempt, sdp });
        }
        this.retries.get(from)?.timer.clear();
        this.closePeer(from, "replaced");
        this.logger.log("peer", "creating answer", from);
        let peer = null;
        try {
            peer = this.createPeer(from, attempt);
            const answer = await peer.createAnswer(sdp);
            if (peer.closed) {
                return;
            }
            // Before sending: the other device may connect before the request returns.
            this.setAttemptTimeout(from, "not connected");
            await this.signal({ type: "answer", to: from, attempt, sdp: answer });
            peer.trickle.start();
        } catch (error) {
            if (peer?.closed) {
                return;
            }
            this.logger.logError("Failed to send the answer", error, from);
            // Else the next announce of the other device would be ignored.
            this.retries.get(from)?.timer.clear();
            this.closePeer(from, "answer failed");
        }
    }

    /**
     * Applies the answer of `from` to the current offer, then waits for the
     * connection. Ignored if it answers another offer; retried if invalid.
     *
     * @param {Object} message
     * @param {string} message.from
     * @param {number} message.attempt - number of the offer it answers
     * @param {RTCSessionDescriptionInit} message.sdp
     * @returns {Promise<void>}
     */
    async onAnswer({ from, attempt, sdp }) {
        const peer = this.peers.get(from);
        const pc = peer?.pc;
        let reason = null;
        if (!pc) {
            reason = "no connection";
        } else if (attempt !== peer.attempt) {
            reason = `old attempt (${attempt}, current ${peer.attempt})`;
        } else if (pc.signalingState !== "have-local-offer") {
            reason = `no offer pending (${pc.signalingState})`;
        } else if (peer.answeredAttempt === attempt) {
            reason = "already answered";
        }
        if (reason) {
            this.logIgnored("answer", from, reason);
            return;
        }
        // Once connected, the answers are only for restarts.
        const isRestart = peer.wasConnected;
        peer.answeredAttempt = attempt;
        if (isRestart) {
            // The heartbeat closes it if it doesn't come back.
            peer.iceRestart.retry.timer.clear();
        } else {
            this.setAttemptTimeout(from, "not connected");
        }
        try {
            await peer.applyAnswer(sdp);
            // The state may not change if the connection still worked.
            if (isRestart && !peer.closed && peer.attempt === attempt) {
                peer.iceRestart.inProgress = false;
            }
        } catch (error) {
            if (!peer.closed) {
                this.logger.logError("Failed to apply the answer", error, from);
                this.closeAndRetry(from, "invalid answer");
            }
        }
    }

    /**
     * Adds the network candidates of `from` to the current connection.
     * Ignored if they are for another attempt.
     *
     * @param {Object} message
     * @param {string} message.from
     * @param {number} message.attempt - number of the offer they are for
     * @param {RTCIceCandidateInit[]} message.candidates
     */
    onCandidates({ from, attempt, candidates }) {
        const peer = this.peers.get(from);
        let reason = null;
        if (!peer) {
            reason = "no connection";
        } else if (attempt !== peer.attempt) {
            reason = `old attempt (${attempt}, current ${peer.attempt})`;
        }
        if (reason) {
            this.logIgnored("candidates", from, reason);
            return;
        }
        peer.addCandidates(candidates);
    }

    /**
     * Sends network candidates of `peer` to the other device. A failure is
     * only logged: the attempt times out.
     *
     * @param {WebRtcPeer} peer
     * @param {RTCIceCandidateInit[]} candidates
     */
    sendCandidates(peer, candidates) {
        const message = { type: "candidates", to: peer.id, attempt: peer.attempt, candidates };
        this.signal(message).catch((error) => {
            if (!peer.closed) {
                this.logger.logError("Failed to send candidates", error, peer.id);
            }
        });
    }

    // ----- ICE restart ----- //

    /**
     * Whether this device restarts the connection to `peerId` when it breaks:
     * it was connected, and this device sends the offers (smaller id).
     *
     * @param {string} peerId
     * @returns {boolean}
     */
    canRestart(peerId) {
        return this.id < peerId && Boolean(this.peers.get(peerId)?.wasConnected);
    }

    /**
     * Restarts ICE on the connection to `peerId`, keeping its data channel.
     * Only the smaller id calls it, once at a time.
     *
     * @param {string} peerId
     * @returns {Promise<void>}
     */
    async restart(peerId) {
        const peer = this.peers.get(peerId);
        if (!peer || peer.iceRestart.inProgress || !this.canRestart(peerId)) {
            return;
        }
        peer.iceRestart.timer.clear();
        peer.iceRestart.inProgress = true;
        const attempt = ++this.lastAttempt;
        peer.attempt = attempt;
        this.logger.log("peer", `restarting (attempt ${attempt})`, peerId);
        // Restarts again if no answer comes in time.
        peer.iceRestart.retry.timer.set(RESTART_DELAY, () => this.restartAgain(peerId));
        // Replaced by another restart or connection meanwhile: stop there.
        const isStale = () => peer.closed || peer.attempt !== attempt;
        try {
            const sdp = await peer.createRestartOffer();
            if (isStale()) {
                return;
            }
            await this.signal({ type: "offer", to: peerId, attempt, restart: true, sdp });
            if (!isStale()) {
                peer.trickle.start();
            }
        } catch (error) {
            if (isStale()) {
                return;
            }
            this.logger.logError("Failed to send the restart offer", error, peerId);
            const delay = peer.iceRestart.retry.fail();
            if (delay === null) {
                // The heartbeat closes it if it doesn't come back.
                const failures = peer.iceRestart.retry.failures;
                this.logger.log("peer", `gave up restarting after ${failures} attempts`, peerId);
                peer.iceRestart.retry.reset();
                peer.iceRestart.inProgress = false;
                return;
            }
            this.logger.log("peer", `restarting again in ${delay / 1000} s`, peerId);
            peer.iceRestart.retry.timer.set(delay, () => this.restartAgain(peerId));
        }
    }

    /**
     * Replaces the restart in progress: its offer failed or got no answer.
     *
     * @param {string} peerId
     */
    restartAgain(peerId) {
        const peer = this.peers.get(peerId);
        if (!peer) {
            return;
        }
        peer.iceRestart.inProgress = false;
        this.restart(peerId);
    }

    /**
     * Answers the restart offer of `from`, keeping the data channel. Without a
     * connection, asks for a new one; ignored if older than the current attempt.
     *
     * @param {Object} message
     * @param {string} message.from
     * @param {number} message.attempt - number of the restart offer
     * @param {RTCSessionDescriptionInit} message.sdp
     * @returns {Promise<void>}
     */
    async onRestartOffer({ from, attempt, sdp }) {
        const peer = this.peers.get(from);
        if (!peer) {
            this.logIgnored("restart offer", from, "no connection");
            this.announceTo(from);
            return;
        }
        if (attempt < peer.attempt) {
            this.logIgnored("restart offer", from, `old attempt ${attempt}`);
            return;
        }
        peer.attempt = attempt;
        this.logger.log("peer", `answering the restart (attempt ${attempt})`, from);
        // Replaced by a newer offer or connection meanwhile: stop there.
        const isStale = () => peer.closed || peer.attempt !== attempt;
        let answer = null;
        try {
            await peer.applyRestartOffer(sdp);
            if (isStale()) {
                return;
            }
            answer = await peer.createRestartAnswer(isStale);
            if (!answer) {
                return;
            }
        } catch (error) {
            if (isStale()) {
                return;
            }
            this.logger.logError("Failed to answer the restart", error, from);
            this.closeAndRetry(from, "restart failed");
            return;
        }

        try {
            await this.signal({ type: "answer", to: from, attempt, sdp: answer });
        } catch (error) {
            // Keep the connection: the other device restarts again without an answer.
            if (!isStale()) {
                this.logger.logError("Failed to send the restart answer", error, from);
            }
            return;
        }
        if (!isStale()) {
            peer.trickle.start();
        }
    }

    // ----- Retries ----- //

    /**
     * Gives up the attempt to connect to `peerId` and tries again later,
     * unless it was the last attempt; relayed to meanwhile.
     *
     * @param {string} peerId
     * @param {string} reason - logged
     */
    closeAndRetry(peerId, reason) {
        this.closePeer(peerId, reason);
        this.addUnreachable(peerId);
        const retry = this.retries.getOrCreate(peerId);
        const delay = retry.fail();
        if (delay === null) {
            // Keep the count: no more retries until it announces itself to all.
            this.logger.log("peer", `gave up after ${retry.failures} attempts`, peerId);
            retry.timer.clear();
            this.peerStates().delete(peerId);
            return;
        }
        this.logger.log("peer", `${reason}, retrying in ${delay / 1000} s`, peerId);
        this.peerStates().set(peerId, "reconnecting");
        retry.timer.set(delay, () => this.retry(peerId));
    }

    /**
     * Relays the next broadcasts to `peerId` until its channel opens or it
     * leaves, and releases the held ones.
     *
     * @param {string} peerId
     */
    addUnreachable(peerId) {
        if (this.unreachable.has(peerId)) {
            return;
        }
        this.unreachable.add(peerId);
        this.relay?.release();
        this.onUnreachable(peerId);
    }

    /**
     * Called when `peerId` is heard from without an open channel.
     *
     * @param {string} peerId
     */
    onUnreachable(peerId) {}

    /**
     * Fails the attempt to connect to `peerId` (closed and retried) if the
     * current step isn't done within `ATTEMPT_TIMEOUT`.
     *
     * @param {string} peerId
     * @param {string} reason - logged if it times out
     */
    setAttemptTimeout(peerId, reason) {
        this.retries
            .getOrCreate(peerId)
            .timer.set(ATTEMPT_TIMEOUT, () => this.closeAndRetry(peerId, reason));
    }

    /**
     * Tries again to connect to `peerId`, from the side that starts it: an
     * offer from the smaller id, an announce from the bigger one.
     *
     * @param {string} peerId
     */
    retry(peerId) {
        if (this.id < peerId) {
            this.connect(peerId);
        } else {
            this.announceTo(peerId);
        }
    }

    /**
     * Forgets the attempts to connect to `peerId`: it is connected, gone, or
     * announced itself again.
     *
     * @param {string} peerId
     */
    resetRetries(peerId) {
        this.retries.forget(peerId);
        // No more "reconnecting" for a device without a connection.
        if (!this.peers.has(peerId)) {
            this.peerStates().delete(peerId);
        }
    }

    // ----- Peers ----- //

    /**
     * Creates the connection to `peerId`, wired to the network, and makes it
     * the current one.
     *
     * @param {string} peerId
     * @param {number} attempt - number of the offer
     * @returns {WebRtcPeer}
     */
    createPeer(peerId, attempt) {
        const peer = new WebRtcPeer({
            id: peerId,
            attempt,
            logger: this.logger,
            onStateChange: (state) => this.onPeerStateChange(peerId, state),
            onOpen: () => this.onPeerOpen(peer),
            onMessage: (message) => this.onPeerMessage(peerId, message),
            onBroken: (reason) => this.closeAndRetry(peerId, reason),
            onCandidates: (candidates) => this.sendCandidates(peer, candidates),
        });
        this.peers.set(peerId, peer);
        this.peerStates().set(peerId, peer.pc.connectionState);
        return peer;
    }

    /**
     * Follows the state of the connection to `peerId`: resets the retries once
     * connected with an open channel, restarts or retries it when it breaks.
     *
     * @param {string} peerId
     * @param {RTCPeerConnectionState} state
     */
    onPeerStateChange(peerId, state) {
        this.peerStates().set(peerId, state);
        this.logger.log("state", state, peerId);
        const peer = this.peers.get(peerId);
        if (state !== "disconnected") {
            peer.iceRestart.timer.clear();
        }
        if (state === "connected") {
            peer.wasConnected = true;
            peer.iceRestart.onConnected();
            if (peer.isOpen) {
                this.resetRetries(peerId);
            }
        }
        if (
            state === "disconnected" &&
            this.canRestart(peerId) &&
            !peer.iceRestart.timer.isPending
        ) {
            peer.iceRestart.timer.set(RESTART_DELAY, () => this.restart(peerId));
        } else if (state === "failed") {
            if (this.canRestart(peerId)) {
                this.restart(peerId);
            } else if (!peer.wasConnected) {
                this.closeAndRetry(peerId, "failed");
            }
            // Else wait for the other device to restart it.
        }
    }

    /**
     * Called when the data channel of `peer` opens.
     *
     * @param {WebRtcPeer} peer
     */
    onPeerOpen(peer) {
        this.resetRetries(peer.id);
        this.unreachable.delete(peer.id);
    }

    /**
     * Registers `handler` for the data channel messages of type `type`.
     * The handler must check the payload of the message.
     *
     * @param {string} type
     * @param {(message: Object, peerId: string) => void} handler
     */
    addMessageHandler(type, handler) {
        if (this.messageHandlers.has(type)) {
            throw new Error(`WebRTC: a handler already exists for "${type}"`);
        }
        this.messageHandlers.set(type, handler);
    }

    /**
     * Handles a message received from `peerId` on the data channel, once per
     * `messageId` (another copy is ignored), without its `messageId`.
     *
     * @param {string} peerId
     * @param {Object} message - with a string `type`, heartbeat excluded
     */
    onPeerMessage(peerId, { messageId, ...message }) {
        if (messageId !== undefined) {
            if (this.handledMessageIds.has(messageId)) {
                const from = this.logger.shortId(peerId);
                this.logger.log(
                    "message",
                    `ignored copy of a message of type "${message.type}" from ${from}`,
                    peerId
                );
                return;
            }
            this.rememberHandledMessage(messageId);
        }
        const handler = this.messageHandlers.get(message.type);
        if (!handler) {
            const from = this.logger.shortId(peerId);
            this.logger.log(
                "message",
                `ignored message of type "${message.type}" from ${from}`,
                peerId
            );
            return;
        }
        // One feature's bug must not break the channel for the others.
        try {
            handler(message, peerId);
        } catch (error) {
            const text = `Failed to handle the message of type "${message.type}"`;
            this.logger.logError(text, error, peerId);
        }
    }

    /**
     * Remembers that the message `messageId` was handled, forgetting the
     * oldest one beyond `MAX_HANDLED_IDS`.
     *
     * @param {string} messageId
     */
    rememberHandledMessage(messageId) {
        this.handledMessageIds.add(messageId);
        if (this.handledMessageIds.size > MAX_HANDLED_IDS) {
            const [oldest] = this.handledMessageIds;
            this.handledMessageIds.delete(oldest);
        }
    }

    /**
     * Handles a message relayed by the server from the device `from`.
     *
     * @param {string} from
     * @param {Object} message - with a string `type`
     */
    onRelayMessage(from, message) {
        // Only about the WebRTC connection.
        if (message.type === "bye") {
            const text = `ignored relayed bye from ${this.logger.shortId(from)}`;
            this.logger.log("message", text, from);
            return;
        }
        this.onPeerMessage(from, message);
    }

    /**
     * Forgets `peerId`, which left on purpose.
     *
     * @param {string} peerId
     */
    onByeMessage(peerId) {
        this.closePeer(peerId, "left");
        this.resetRetries(peerId);
    }

    /**
     * Logs a debug text message received from `peerId`.
     *
     * @param {Object} message
     * @param {string} peerId
     */
    onTextMessage(message, peerId) {
        const from = this.logger.shortId(peerId);
        if (typeof message.text !== "string") {
            this.logger.log("message", `ignored invalid text message from ${from}`, peerId);
            return;
        }
        this.logger.log(
            "message",
            `received ${this.logger.describeMessage(message)} from ${from}`,
            peerId
        );
    }

    /**
     * Closes the connection to `peerId`, if any, and forgets it. Doesn't
     * touch the retries.
     *
     * @param {string} peerId
     * @param {string} reason - logged
     */
    closePeer(peerId, reason) {
        const peer = this.peers.get(peerId);
        if (!peer) {
            return;
        }
        this.logger.log("peer", `closed: ${reason}`, peerId);
        this.peers.delete(peerId);
        this.peerStates().delete(peerId);
        peer.close();
    }
}
