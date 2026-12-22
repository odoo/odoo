/**
 * Starts the storage worker of the register, in "new" mode, when the PoS loads.
 */
import { _t } from "@web/core/l10n/translation";
import { startStorage } from "@point_of_sale/app/storage_next/client/storage_client";

const CONSOLE_STYLE = "color: #b26b00; font-weight: bold";
/**
 * On a reload, the worker of the page that goes away may still hold the database for a
 * moment: "already_open" is tried again, for 2 s (ms).
 */
export const RETRY_DELAY = 200;
export const RETRY_DURATION = 2000;

/**
 * Never rejects: the PoS goes on without its local storage, and says so.
 *
 * @param {Object} params
 * @param {string} params.db name of the Odoo database
 * @param {number} params.config id of the pos.config
 * @param {Object} params.notification the notification service
 * @returns {Promise<?import("./storage_client").StorageClient>} null when it could not start
 */
export async function startRegisterStorage({ db, config, notification }) {
    const start = performance.now();
    let error;
    for (let waited = 0; ; waited += RETRY_DELAY) {
        try {
            const storage = await startStorage({ db, config });
            const { sqliteVersion, schema } = storage.info;
            console.info(
                `%c[PoS storage: new]%c Ready in ${Math.round(performance.now() - start)} ms: ` +
                    `SQLite ${sqliteVersion}, schema v${schema.version} ` +
                    `(${schema.reset ? "created" : "reopened"})`,
                CONSOLE_STYLE,
                ""
            );
            return storage;
        } catch (e) {
            error = e;
            if (error.code !== "already_open" || waited >= RETRY_DURATION) {
                break;
            }
            await new Promise((resolve) => setTimeout(resolve, RETRY_DELAY));
        }
    }
    // A warning, not an error: the PoS goes on online, as when nothing is stored locally
    console.warn(
        `%c[PoS storage: new]%c The local storage could not start (${error.code}):`,
        CONSOLE_STYLE,
        "",
        error
    );
    notification.add(getUserMessage(error), {
        title: _t("Local storage unavailable"),
        type: "warning",
        sticky: true,
    });
    return null;
}

/** The message of the notification, for the cashier, of this error of the storage */
function getUserMessage(error) {
    switch (error.code) {
        case "already_open":
            return _t("This register is already open in another tab or window of this browser.");
        case "storage_denied":
            return _t(
                "This browser denies the local storage to this site (private browsing, or site data blocked). Use a normal window, and allow the data of this site."
            );
        case "opfs_unsupported":
            return _t(
                "This browser is too old for the local storage of the PoS: Chrome 108, Safari 16.4 or Firefox 111 at least."
            );
        default:
            return _t("The local storage of the PoS could not start (%s).", error.code);
    }
}
