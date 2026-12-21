/**
 * Errors of the local storage, as they cross between the worker and the page.
 *
 * Loaded by the page as an Odoo module and by the worker as a native ES module: nothing in
 * protocol/ imports anything out of this folder.
 */

/**
 * @typedef {Object} SerializedError what crosses postMessage instead of an Error
 * @property {string} code
 * @property {string} name of the original error, e.g. "TypeError"
 * @property {string} message
 */

/**
 * An error the page can react to: `code` is stable (e.g. "already_open"), `message` is for
 * developers.
 */
export class StorageError extends Error {
    /**
     * @param {string} code
     * @param {string} [message=code]
     */
    constructor(code, message = code) {
        super(message);
        this.name = "StorageError";
        this.code = code;
    }
}

/**
 * @param {unknown} error
 * @param {string} fallbackCode for an error that is not a StorageError (e.g. "internal_error")
 * @returns {SerializedError}
 */
export function serializeError(error, fallbackCode) {
    if (!(error instanceof Error)) {
        return { code: fallbackCode, name: "Error", message: String(error) };
    }
    return {
        code: error instanceof StorageError ? error.code : fallbackCode,
        name: error.name,
        message: error.message,
    };
}

/**
 * Keeps the name of the original error, so that e.g. a TypeError of the worker can still be
 * told apart.
 *
 * @param {SerializedError} error
 * @returns {StorageError}
 */
export function deserializeError({ code, name, message }) {
    const error = new StorageError(code, message);
    error.name = name;
    return error;
}
