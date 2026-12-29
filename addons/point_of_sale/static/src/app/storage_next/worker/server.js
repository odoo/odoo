// @odoo-module ignore
/**
 * Calls to the Odoo server made by the worker itself, for what must not go through the page
 * (see download.js). The session cookie goes with them, as with those of the page; the
 * service worker of the PoS leaves them alone.
 */
import { StorageError } from "../protocol/errors.js";

/** ms before a call without answer is given up */
const TIMEOUT = 60_000;
/** Code of the JSON-RPC error of Odoo when the user is not logged in any more */
const SESSION_EXPIRED = 100;

/**
 * Calls a method of a model, as the orm service of the page does.
 *
 * @param {string} model
 * @param {string} method
 * @param {any[]} args
 * @param {Object} [context] the one of the user: language, companies...
 * @returns {Promise<any>} what the method returns, or a StorageError: "offline" (no answer, or
 *     not one of Odoo, e.g. of a proxy), "session_expired", "server_error" (its message)
 */
export async function callServer(model, method, args, context = {}) {
    let answer;
    try {
        const response = await fetch(`/web/dataset/call_kw/${model}/${method}`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                jsonrpc: "2.0",
                method: "call",
                params: { model, method, args, kwargs: { context } },
            }),
            signal: AbortSignal.timeout(TIMEOUT),
        });
        answer = await response.json();
    } catch (error) {
        throw new StorageError("offline", `${model}.${method}: ${error.message}`);
    }
    if (answer.error) {
        const { code, message, data } = answer.error;
        throw new StorageError(
            code === SESSION_EXPIRED ? "session_expired" : "server_error",
            `${model}.${method}: ${data?.message || message}`
        );
    }
    return answer.result;
}
