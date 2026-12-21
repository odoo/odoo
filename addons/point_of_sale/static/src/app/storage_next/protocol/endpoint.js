/**
 * One side of the dialogue between the page and the storage worker: the page holds one on
 * its Worker, the worker one on its global object. Modelled on the Endpoint of VoIP.
 *
 * Loaded by the page as an Odoo module and by the worker as a native ES module: nothing in
 * protocol/ imports anything out of this folder. No Promise.withResolvers: the worker is not
 * transpiled, and it must run on Safari 16.4.
 */
import { deserializeError, serializeError, StorageError } from "./errors.js";

/**
 * @typedef {Object} Message what crosses postMessage: a request ("req"), its reply ("res"),
 *     or an event ("evt")
 * @property {"req"|"res"|"evt"} type
 * @property {number} [id] of a request and of its reply
 * @property {string} [op] of a request or an event
 * @property {any} [data] of a request or an event, or of a reply if `ok`
 * @property {boolean} [ok] of a reply
 * @property {import("./errors.js").SerializedError} [error] of a reply if not `ok`
 */

/**
 * @typedef {Object} Port a Worker on the page side, the global object in the worker
 * @property {(message: Message) => void} postMessage
 * @property {(type: "message", listener: (event: MessageEvent) => void) => void} addEventListener
 * @property {(type: "message", listener: (event: MessageEvent) => void) => void} removeEventListener
 * @property {() => void} [start] of a MessagePort
 */

/** One side of the messages between the page and the storage worker */
export class Endpoint {
    /** @type {?StorageError} what its requests fail with, once closed */
    _closeError = null;
    /** @type {Map<string, Function>} one handler per op, for requests and events alike */
    _handlers = new Map();
    _nextId = 1;
    /** @type {Map<number, { resolve: Function, reject: Function }>} */
    _pending = new Map();
    _port;
    _listener = (event) => this._onMessage(event.data);

    /**
     * @param {Port} port
     */
    constructor(port) {
        this._port = port;
        port.addEventListener("message", this._listener);
        port.start?.();
    }

    /**
     * Stops listening, and fails the requests still waiting for their reply. Closing it again
     * keeps the first error.
     *
     * @param {StorageError} [error] what its requests fail with
     */
    close(error = new StorageError("closed", "The local storage is closed")) {
        if (this._closeError) {
            return;
        }
        this._closeError = error;
        this._port.removeEventListener("message", this._listener);
        for (const { reject } of this._pending.values()) {
            reject(error);
        }
        this._pending.clear();
    }

    /**
     * Answers the requests, or receives the events, of an op. For an event, what the handler
     * returns is ignored, and its errors do not reach the sender.
     *
     * @param {string} op
     * @param {(data: any) => any} handler
     */
    handle(op, handler) {
        if (this._handlers.has(op)) {
            throw new Error(`The op "${op}" already has a handler`);
        }
        this._handlers.set(op, handler);
    }

    /**
     * @param {string} op
     * @param {Object} [data={}]
     */
    notify(op, data = {}) {
        if (!this._closeError) {
            this._port.postMessage({ type: "evt", op, data });
        }
    }

    /**
     * @param {string} op
     * @param {Object} [data={}]
     * @returns {Promise<any>} what the handler of the other side returns, or a StorageError
     */
    request(op, data = {}) {
        if (this._closeError) {
            return Promise.reject(this._closeError);
        }
        const id = this._nextId++;
        return new Promise((resolve, reject) => {
            this._pending.set(id, { resolve, reject });
            try {
                // Throws a DataCloneError for what cannot cross (functions, DOM nodes...)
                this._port.postMessage({ type: "req", id, op, data });
            } catch (error) {
                this._pending.delete(id);
                reject(error);
            }
        });
    }

    /** Dispatches a message of the other side: a request, a reply or an event */
    _onMessage(message) {
        switch (message?.type) {
            case "req":
                this._onRequest(message);
                break;
            case "res":
                this._onReply(message);
                break;
            case "evt":
                this._handlers.get(message.op)?.(message.data);
                break;
        }
    }

    /** Settles the request waiting for this reply */
    _onReply({ id, ok, data, error }) {
        const request = this._pending.get(id);
        if (!request) {
            return;
        }
        this._pending.delete(id);
        if (ok) {
            request.resolve(data);
        } else {
            request.reject(deserializeError(error));
        }
    }

    /** Runs the handler of a request, and replies with what it returns, or its error */
    async _onRequest({ id, op, data }) {
        let reply;
        try {
            const handler = this._handlers.get(op);
            if (!handler) {
                throw new StorageError("unknown_op", `Unknown operation "${op}"`);
            }
            reply = { ok: true, data: await handler(data) };
        } catch (error) {
            if (!(error instanceof StorageError)) {
                // Unexpected: the whole error (stack, cause) in the console of this side
                console.error(error);
            }
            reply = { ok: false, error: serializeError(error, "internal_error") };
        }
        if (this._closeError) {
            return;
        }
        try {
            this._port.postMessage({ type: "res", id, ...reply });
        } catch (error) {
            // The result cannot cross (DataCloneError): the request must still get a reply
            console.error(error);
            this._port.postMessage({
                type: "res",
                id,
                ok: false,
                error: serializeError(error, "internal_error"),
            });
        }
    }
}
