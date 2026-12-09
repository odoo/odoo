// Ids of the last messages handled, to ignore their other copies
const MAX_HANDLED_IDS = 500;

/**
 * The handlers of the messages received from the other devices, by type: each
 * message is handled once, whether it came over WebRTC or through the relay.
 */
export class WebRtcMessages {
    handlers = new Map();
    handledIds = new Set();

    /**
     * @param {Object} params
     * @param {import("@point_of_sale/app/webrtc/logs/webrtc_logger").WebRtcLogger} params.logger
     */
    constructor({ logger }) {
        this.logger = logger;
        this.addHandler("text", (message, peerId) => this.onTextMessage(message, peerId));
    }

    /**
     * Registers `handler` for the messages of type `type`.
     * The handler must check the payload of the message.
     *
     * @param {string} type
     * @param {(message: Object, peerId: string) => void} handler
     */
    addHandler(type, handler) {
        if (this.handlers.has(type)) {
            throw new Error(`WebRTC: a handler already exists for "${type}"`);
        }
        this.handlers.set(type, handler);
    }

    /**
     * Handles a message received from `peerId`, once per `messageId` (another
     * copy is ignored), without its `messageId`.
     *
     * @param {string} peerId
     * @param {Object} message - with a string `type`, heartbeat excluded
     */
    handle(peerId, { messageId, ...message }) {
        if (messageId !== undefined) {
            if (this.handledIds.has(messageId)) {
                this.logger.log("message", `ignored copy of "${message.type}"`, peerId);
                return;
            }
            this.remember(messageId);
        }
        const handler = this.handlers.get(message.type);
        if (!handler) {
            this.logger.log("message", `ignored "${message.type}": no handler`, peerId);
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
    remember(messageId) {
        this.handledIds.add(messageId);
        if (this.handledIds.size > MAX_HANDLED_IDS) {
            const [oldest] = this.handledIds;
            this.handledIds.delete(oldest);
        }
    }

    /**
     * Logs a debug text message received from `peerId`.
     *
     * @param {Object} message
     * @param {string} peerId
     */
    onTextMessage(message, peerId) {
        if (typeof message.text !== "string") {
            this.logger.log("message", "ignored invalid text", peerId);
            return;
        }
        this.logger.log("message", `received ${this.logger.describeMessage(message)}`, peerId);
    }
}
