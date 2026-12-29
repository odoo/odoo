/**
 * Page side of the local storage: starts the storage worker of a register and sends it
 * requests. Flows talk to the worker through this client only.
 */
import { Endpoint } from "@point_of_sale/app/storage_next/protocol/endpoint";
import { deserializeError, StorageError } from "@point_of_sale/app/storage_next/protocol/errors";

export const WORKER_URL = "/pos/storage/worker/db_worker.js";

/**
 * The URL of the worker of a register: the service worker keeps it as such.
 *
 * @param {Object} params
 * @param {string} params.db name of the Odoo database
 * @param {number} params.config id of the pos.config
 * @returns {string}
 */
export function getWorkerUrl({ db, config }) {
    return `${WORKER_URL}?${new URLSearchParams({ db, config })}`;
}
/** ms to wait for the first event of the worker */
export const START_TIMEOUT = 30_000;

/** The storage worker of a register, once its database is open */
export class StorageClient {
    _endpoint;
    _worker;

    /**
     * @param {Worker} worker
     * @param {Endpoint} endpoint
     * @param {{ sqliteVersion: string, schema: { version: number, reset: boolean } }} info
     *     what the worker said once ready (see worker/db_worker.js)
     */
    constructor(worker, endpoint, info) {
        this._worker = worker;
        this._endpoint = endpoint;
        this.info = info;
    }

    /**
     * @param {string} op e.g. "write_records" (see worker/db_worker.js)
     * @param {Object} [data]
     * @returns {Promise<any>} the reply of the worker, or a StorageError
     */
    request(op, data) {
        return this._endpoint.request(op, data);
    }

    /**
     * Receives an event of the worker, once ready (e.g. "catalog_changed").
     *
     * @param {string} op one handler per op
     * @param {(data: any) => void} handler
     */
    on(op, handler) {
        this._endpoint.handle(op, handler);
    }

    /** Ends the worker, which releases the database for another tab */
    stop() {
        this._endpoint.close();
        this._worker.terminate();
    }
}

/**
 * Starts the storage worker of a register, and waits until its database is open.
 *
 * @param {Object} params
 * @param {string} params.db name of the Odoo database
 * @param {number} params.config id of the pos.config
 * @returns {Promise<StorageClient>} or a StorageError: "opfs_unsupported", "bad_request",
 *     "already_open", "storage_denied", "open_failed" (from the worker), "worker_failed" (the
 *     worker could not run), "start_timeout"
 */
export function startStorage({ db, config }) {
    const url = getWorkerUrl({ db, config });
    // The name tells its messages apart in the console of the browser
    const worker = new Worker(url, { type: "module", name: "pos-storage" });
    const endpoint = new Endpoint(worker);
    return new Promise((resolve, reject) => {
        const onError = (event) => {
            fail(
                new StorageError(
                    "worker_failed",
                    event.message || `The storage worker could not run (${WORKER_URL})`
                )
            );
        };
        const timer = setTimeout(() => {
            fail(
                new StorageError(
                    "start_timeout",
                    `No answer of the storage worker in ${START_TIMEOUT} ms`
                )
            );
        }, START_TIMEOUT);
        const settle = () => {
            clearTimeout(timer);
            worker.removeEventListener("error", onError);
        };
        const fail = (error) => {
            settle();
            endpoint.close(error);
            worker.terminate();
            reject(error);
        };
        worker.addEventListener("error", onError);
        endpoint.handle("ready", (info) => {
            settle();
            // From now on, an error that reaches the page means the worker stopped: the
            // requests waiting for a reply fail, and the next ones too, rather than waiting
            // forever (the writes of the flows would stop behind them)
            worker.addEventListener("error", (event) => {
                const error = new StorageError(
                    "worker_failed",
                    event.message || `The storage worker stopped (${WORKER_URL})`
                );
                console.warn("[PoS storage: new] The storage worker stopped:", error);
                endpoint.close(error);
            });
            resolve(new StorageClient(worker, endpoint, info));
        });
        endpoint.handle("failed", ({ error }) => fail(deserializeError(error)));
    });
}
