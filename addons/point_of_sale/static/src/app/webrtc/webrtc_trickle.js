// Signaling (also checked by the server)
const MAX_CANDIDATES = 20;

/**
 * The network candidates found by the browser for a peer: kept until its
 * offer or answer is sent, then sent as they come.
 */
export class WebRtcTrickle {
    closed = false;
    trickling = false;
    /** @type {RTCIceCandidateInit[]} */
    pendingCandidates = [];

    /**
     * @param {Object} params
     * @param {RTCPeerConnection} params.pc
     * @param {(candidates: RTCIceCandidateInit[]) => void} params.onCandidates -
     *  network candidates found, to send to the other device
     */
    constructor({ pc, onCandidates }) {
        Object.assign(this, { pc, onCandidates });
    }

    /**
     * Keeps a network candidate found by the browser until `start`, then
     * sends it right away.
     *
     * @param {RTCIceCandidate|null} candidate - null or empty: the end of the
     *  candidates, not sent
     */
    onLocalCandidate(candidate) {
        if (this.closed || !candidate?.candidate) {
            return;
        }
        const init = {
            candidate: candidate.candidate,
            sdpMid: candidate.sdpMid ?? null,
            sdpMLineIndex: candidate.sdpMLineIndex ?? null,
            usernameFragment: candidate.usernameFragment ?? null,
        };
        if (this.trickling) {
            if (this.isCurrentCandidate(init)) {
                this.onCandidates([init]);
            }
        } else {
            this.pendingCandidates.push(init);
        }
    }

    /**
     * Keeps the next candidates until `start`: they are for an ICE restart,
     * whose offer or answer must reach the other device first.
     */
    hold() {
        this.trickling = false;
        this.pendingCandidates = [];
    }

    /**
     * Sends the candidates found so far, then the next ones as they come.
     * Called once the offer or answer is sent, so that it arrives first.
     */
    start() {
        if (this.closed || this.trickling) {
            return;
        }
        this.trickling = true;
        const candidates = this.pendingCandidates.filter((c) => this.isCurrentCandidate(c));
        this.pendingCandidates = [];
        for (let i = 0; i < candidates.length; i += MAX_CANDIDATES) {
            this.onCandidates(candidates.slice(i, i + MAX_CANDIDATES));
        }
    }

    /**
     * Whether `candidate` is of the current ICE generation, not of one
     * replaced by a restart.
     *
     * @param {RTCIceCandidateInit} candidate
     * @returns {boolean}
     */
    isCurrentCandidate(candidate) {
        const ufrag = this.pc.localDescription?.sdp.match(/a=ice-ufrag:(\S+)/)?.[1];
        return !ufrag || !candidate.usernameFragment || candidate.usernameFragment === ufrag;
    }

    /**
     * Drops the pending candidates and ignores the next ones.
     */
    close() {
        this.closed = true;
        this.pendingCandidates = [];
    }
}
