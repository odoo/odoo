import { patch } from "@web/core/utils/patch";

// Fake WebRTC browser objects: no network, the test drives the candidates and states.

class FakeDataChannel {
    readyState = "connecting";
    onopen = null;
    onmessage = null;
    onerror = null;
    onclose = null;
    // Messages sent, parsed, heartbeat included.
    sent = [];
    // False: the other device stopped answering (crashed, frozen, network down).
    answerPings = true;

    /**
     * Like the real one: fails unless the channel is open. Pongs at once: on the
     * mocked clock, a later pong would always miss the heartbeat timeout.
     */
    send(data) {
        if (this.readyState !== "open") {
            throw new DOMException("The data channel is not open.", "InvalidStateError");
        }
        const message = JSON.parse(data);
        this.sent.push(message);
        if (message.type === "ping" && this.answerPings) {
            this.receive({ type: "pong" });
        }
    }

    /**
     * Messages sent, without the heartbeat (pings and pongs), nor the
     * `messageId` of the broadcasts (random, checked apart with `sent`).
     */
    get messages() {
        return this.sent
            .filter((message) => !["ping", "pong"].includes(message.type))
            .map(({ messageId, ...message }) => message);
    }

    get pings() {
        return this.sent.filter((message) => message.type === "ping").length;
    }

    close() {
        this.readyState = "closed";
    }

    /** Simulates the channel opening (both sides connected). */
    open() {
        this.readyState = "open";
        this.onopen?.();
    }

    /** Simulates a message sent by the other device, dropped unless open. */
    receive(message) {
        this.receiveRaw(JSON.stringify(message));
    }

    /** Simulates data sent by the other device, valid or not. */
    receiveRaw(data) {
        if (this.readyState === "open") {
            this.onmessage?.({ data });
        }
    }

    /** Simulates the channel closed by the other side, or broken. */
    closeFromOtherSide() {
        this.readyState = "closed";
        this.onclose?.();
    }
}

/**
 * A candidate as the browser reports it, with more properties than the 4
 * sent to the other device.
 *
 * @param {number} index - makes the candidate unique
 * @param {Object} [values] - to override the defaults
 */
export function fakeCandidate(index, values = {}) {
    const address = `192.168.1.${index}`;
    const port = 50000 + index;
    return {
        candidate: `candidate:${index} 1 udp 2122260223 ${address} ${port} typ host`,
        sdpMid: "0",
        sdpMLineIndex: 0,
        address,
        port,
        protocol: "udp",
        type: "host",
        ...values,
    };
}

/**
 * The candidate `fakeCandidate(index)` as sent between the devices.
 *
 * @param {number} index
 * @param {string} [ufrag] - of the description it is for: "ufrag" for the
 *  first one, see `FakeRTCPeerConnection`
 */
export function sentCandidate(index, ufrag = "ufrag") {
    const { candidate, sdpMid, sdpMLineIndex } = fakeCandidate(index);
    return { candidate, sdpMid, sdpMLineIndex, usernameFragment: ufrag };
}

/**
 * The sdp of a fake description, with its ICE ufrag, like a real one.
 *
 * @param {string} text
 * @param {string} [ufrag]
 */
export function fakeSdp(text, ufrag = "ufrag") {
    return `${text}\na=ice-ufrag:${ufrag}`;
}

/**
 * A peer connection without network: the test emits the candidates and sets the state.
 * Like the real one, it chains its operations, checks the signaling states and ufrags.
 */
export class FakeRTCPeerConnection {
    // Hold the operations until released
    static holdLocalDescription = false;
    static holdCreateAnswer = false;
    // Operation pending at `close`: "reject" or "hang" (browsers differ)
    static pendingWhenClosed = "reject";

    connectionState = "new";
    signalingState = "stable";
    localDescription = null;
    remoteDescription = null;
    onconnectionstatechange = null;
    ondatachannel = null;
    onicecandidate = null;
    // Channel created by this side.
    channel = null;
    closed = false;
    // Set while held: lets the operation go on
    releaseLocalDescription = null;
    releaseCreateAnswer = null;
    // Called once a local description is set, e.g. to close at that moment
    onLocalDescriptionSet = null;
    // Candidates of the other device, added in order.
    remoteCandidates = [];
    // ICE restart
    iceRestartPending = false;
    iceRestarts = 0;
    ufrags = 0;
    answeredUfrag = undefined;
    // Chain of the operations asked so far
    operations = Promise.resolve();

    /**
     * Runs `operation` after the previous ones, failing if closed by then.
     *
     * @param {() => Promise<any>} operation
     * @returns {Promise<any>}
     */
    chain(operation) {
        this.checkNotClosed();
        const result = this.operations.then(async () => {
            await this.checkStillOpen();
            return operation();
        });
        this.operations = result.catch(() => {});
        return result;
    }

    createDataChannel() {
        this.checkNotClosed();
        this.channel = new FakeDataChannel();
        return this.channel;
    }

    /** Like the real one: the next offer restarts ICE. */
    restartIce() {
        if (!this.closed) {
            this.iceRestartPending = true;
        }
    }

    /** The ICE ufrag of the next generation. */
    newUfrag() {
        this.ufrags++;
        return this.ufrags === 1 ? "ufrag" : `ufrag-${this.ufrags}`;
    }

    async createOffer({ iceRestart = false } = {}) {
        return this.chain(async () => {
            const localUfrag = this.ufragOf(this.localDescription?.sdp);
            if (localUfrag && (iceRestart || this.iceRestartPending)) {
                this.iceRestarts++;
                return { type: "offer", sdp: fakeSdp("fake restart offer", this.newUfrag()) };
            }
            return { type: "offer", sdp: fakeSdp("fake offer", localUfrag ?? this.newUfrag()) };
        });
    }

    async createAnswer() {
        return this.chain(async () => {
            if (FakeRTCPeerConnection.holdCreateAnswer) {
                await new Promise((resolve) => (this.releaseCreateAnswer = resolve));
                this.releaseCreateAnswer = null;
                await this.checkStillOpen();
            }
            this.checkSignalingState("create an answer", ["have-remote-offer"]);
            // First answer, or the other device restarted ICE: new ufrag.
            const remoteUfrag = this.ufragOf(this.remoteDescription.sdp);
            let ufrag = this.ufragOf(this.localDescription?.sdp);
            if (!ufrag || remoteUfrag !== this.answeredUfrag) {
                ufrag = this.newUfrag();
            }
            this.answeredUfrag = remoteUfrag;
            return { type: "answer", sdp: fakeSdp("fake answer", ufrag) };
        });
    }

    async setLocalDescription(description) {
        return this.chain(async () => {
            if (FakeRTCPeerConnection.holdLocalDescription) {
                await new Promise((resolve) => (this.releaseLocalDescription = resolve));
                this.releaseLocalDescription = null;
                await this.checkStillOpen();
            }
            if (description.type === "offer") {
                this.checkSignalingState("set a local offer", ["stable", "have-local-offer"]);
                this.iceRestartPending = false;
            } else {
                this.checkSignalingState("set a local answer", ["have-remote-offer"]);
            }
            this.localDescription = { ...description, toJSON: () => ({ ...description }) };
            this.signalingState = description.type === "offer" ? "have-local-offer" : "stable";
            this.onLocalDescriptionSet?.();
        });
    }

    /** Stricter than a browser: no remote offer while a local one is pending. */
    async setRemoteDescription(description) {
        return this.chain(async () => {
            if (description.type === "offer") {
                this.checkSignalingState("set a remote offer", ["stable", "have-remote-offer"]);
            } else {
                this.checkSignalingState("set a remote answer", ["have-local-offer"]);
            }
            this.remoteDescription = description;
            this.signalingState = description.type === "offer" ? "have-remote-offer" : "stable";
        });
    }

    async addIceCandidate(candidate) {
        return this.chain(async () => {
            if (!this.remoteDescription) {
                throw new DOMException("No remote description.", "InvalidStateError");
            }
            const ufrag = this.ufragOf(this.remoteDescription.sdp);
            // Like a browser: a candidate without ufrag is for the current one.
            if (
                ufrag &&
                candidate.usernameFragment != null &&
                candidate.usernameFragment !== ufrag
            ) {
                throw new DOMException(
                    `Unknown ufrag (${candidate.usernameFragment}).`,
                    "OperationError"
                );
            }
            this.remoteCandidates.push(candidate);
        });
    }

    /**
     * @param {string} action
     * @param {string[]} states - where `action` is allowed
     */
    checkSignalingState(action, states) {
        if (!states.includes(this.signalingState)) {
            throw new DOMException(
                `Can't ${action} in state ${this.signalingState}.`,
                "InvalidStateError"
            );
        }
    }

    /** For an operation asked before `close`: see `pendingWhenClosed`. */
    async checkStillOpen() {
        if (this.closed && FakeRTCPeerConnection.pendingWhenClosed === "hang") {
            await new Promise(() => {});
        }
        this.checkNotClosed();
    }

    checkNotClosed() {
        if (this.closed) {
            throw new DOMException("The peer connection is closed.", "InvalidStateError");
        }
    }

    /**
     * Simulates the browser finding a candidate (`null`: end of gathering),
     * for the local description set last.
     *
     * @param {Object|null} candidate - see `fakeCandidate`
     */
    emitCandidate(candidate) {
        if (this.closed) {
            return;
        }
        if (candidate && !("usernameFragment" in candidate)) {
            const usernameFragment = this.ufragOf(this.localDescription?.sdp) ?? null;
            candidate = { ...candidate, usernameFragment };
        }
        this.onicecandidate?.({ candidate });
    }

    /** Like the real one: closing doesn't trigger `onconnectionstatechange`. */
    close() {
        this.closed = true;
        this.connectionState = "closed";
        this.signalingState = "closed";
    }

    /**
     * Simulates the other device's data channel arriving, in the browser's
     * order: connected, channel, "open" event.
     *
     * @returns {FakeDataChannel}
     */
    receiveChannel() {
        if (this.connectionState !== "connected") {
            this.setConnectionState("connected");
        }
        const channel = new FakeDataChannel();
        channel.readyState = "open";
        this.ondatachannel?.({ channel });
        if (channel.readyState === "open") {
            channel.onopen?.();
        }
        return channel;
    }

    /** Any state can follow any other: the order differs between browsers. */
    setConnectionState(state) {
        this.connectionState = state;
        this.onconnectionstatechange?.();
    }

    ufragOf(sdp) {
        return sdp?.match(/a=ice-ufrag:(\S+)/)?.[1];
    }
}

/**
 * Replaces the sound and the notifications of the device synchronisation by
 * fakes. Like the real service, closing a notification calls its `onClose`.
 *
 * @param {Object} deviceSync
 * @returns {{ open: Set<number>, playing: string|null, stopped: string[] }}
 *  ids of the orders with an open notification, sound playing, sounds stopped
 */
export function fakeNotifications(deviceSync) {
    const state = { open: new Set(), playing: null, stopped: [] };
    patch(deviceSync, {
        sound: {
            play: (sound) => (state.playing = sound),
            stop: (sound) => {
                state.stopped.push(sound);
                state.playing = null;
            },
        },
        notification: {
            add: (orderId, options) => {
                state.open.add(orderId);
                return () => state.open.delete(orderId) && options.onClose?.();
            },
        },
    });
    return state;
}
