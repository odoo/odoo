// @odoo-module ignore
/**
 * Diagnostic page of the local storage of the PoS (/pos/storage/check, see
 * views/pos_storage_check.xml): can this browser run it, and which registers keep their data
 * on this device.
 *
 * A native module, outside of any bundle: it works even when the PoS bundle does not load.
 * It runs the storage worker in check mode, on a test pool of its own. It lists and deletes
 * the folders of the registers, and opens the database of a register only before deleting
 * it, to know whether something still waits to be sent to the server.
 */
import { Endpoint } from "../protocol/endpoint.js";
import { deserializeError, StorageError } from "../protocol/errors.js";

const WORKER_URL = "/pos/storage/worker/db_worker.js";
const START_TIMEOUT = 30_000;
const REGISTERS_DIRECTORY = ".pos-storage";
const CHECK_DIRECTORY = ".pos-storage-check";
/** Oldest versions with synchronous OPFS access in a worker */
const MINIMUM_VERSIONS = { Chrome: [108], Safari: [16, 4], Firefox: [111] };

/** The message of the page for `key` ({0}, {1}... replaced by `values`), translated */
function message(key, ...values) {
    const text = document.getElementById(`msg-${key}`)?.content.textContent ?? key;
    return text.replace(/\{(\d+)\}/g, (_match, index) => values[index] ?? "");
}

/** The message of the page for an error of the storage, by its code */
function errorMessage(error) {
    if (document.getElementById(`msg-error-${error.code}`)) {
        return message(`error-${error.code}`);
    }
    return message("error", error.code || error.name, error.message);
}

/** Shows the result of a check: its state ("ok", "fail" or "info") and its detail */
function show(check, state, detail) {
    const row = document.querySelector(`[data-check="${check}"]`);
    row.dataset.state = state;
    row.querySelector(".detail").textContent = detail;
}

/** e.g. "12 KB", "3.4 MB" */
function formatSize(bytes) {
    if (bytes < 1024 * 1024) {
        return `${Math.ceil(bytes / 1024)} KB`;
    }
    return `${(bytes / 1024 / 1024).toFixed(bytes < 100 * 1024 * 1024 ? 1 : 0)} MB`;
}

/** The browser of a user agent and its version ({ name, version: [major, minor] }), or null */
function parseBrowser(userAgent) {
    const patterns = [
        ["Firefox", /Firefox\/(\d+)\.(\d+)/],
        // Edge, Opera, Samsung Internet...: Chromium, with its version
        ["Chrome", /Chrom(?:e|ium)\/(\d+)\.(\d+)/],
        // On iOS, every browser is Safari underneath
        ["Safari", /Version\/(\d+)(?:\.(\d+))?.*Safari/],
    ];
    for (const [name, pattern] of patterns) {
        const match = userAgent.match(pattern);
        if (match) {
            return { name, version: [Number(match[1]), Number(match[2] || 0)] };
        }
    }
    return null;
}

/** Whether this version ([major, minor]) is older than the minimum */
const isOlder = ([major, minor], [minMajor, minMinor = 0]) =>
    major < minMajor || (major === minMajor && minor < minMinor);

/** Whether the version of the browser is recent enough: a hint only */
function checkBrowser() {
    const browser = parseBrowser(navigator.userAgent);
    if (!browser) {
        return show("browser", "info", message("browser-unknown"));
    }
    const minimum = MINIMUM_VERSIONS[browser.name];
    const version = browser.version.join(".");
    if (isOlder(browser.version, minimum)) {
        return show(
            "browser",
            "fail",
            message("browser-old", browser.name, version, minimum.join("."))
        );
    }
    show("browser", "ok", message("browser", browser.name, version));
}

/**
 * Starts the storage worker, in check mode by default.
 *
 * @param {string} [query] of its URL: "check=1", or "db=...&config=..." for a register
 * @returns {Promise<{ worker: Worker, endpoint: Endpoint, info: Object }>} once ready, or
 *     a StorageError
 */
function startCheckWorker(query = "check=1") {
    const worker = new Worker(`${WORKER_URL}?${query}`, {
        type: "module",
        name: "pos-storage-check",
    });
    const endpoint = new Endpoint(worker);
    return new Promise((resolve, reject) => {
        const fail = (error) => {
            clearTimeout(timer);
            endpoint.close(error);
            worker.terminate();
            reject(error);
        };
        const timer = setTimeout(() => fail(new StorageError("start_timeout")), START_TIMEOUT);
        worker.addEventListener("error", () => fail(new StorageError("worker_failed")));
        endpoint.handle("ready", (info) => {
            clearTimeout(timer);
            resolve({ worker, endpoint, info });
        });
        endpoint.handle("failed", ({ error }) => fail(deserializeError(error)));
    });
}

/** Whether the browser lets this site use OPFS (it may deny it, e.g. in private browsing) */
async function checkOpfs() {
    if (typeof navigator.storage?.getDirectory !== "function") {
        show("opfs", "fail", message("opfs-fail"));
        show("allowed", "fail", message("skipped"));
        return false;
    }
    show("opfs", "ok", message("opfs-ok"));
    try {
        await navigator.storage.getDirectory();
    } catch (error) {
        show("allowed", "fail", errorMessage(new StorageError("storage_denied", error.message)));
        return false;
    }
    show("allowed", "ok", message("allowed-ok"));
    return true;
}

/** Starts the worker on the test pool, writes and reads with SQLite, then deletes the pool */
async function checkSqlite() {
    const start = performance.now();
    let started;
    try {
        started = await startCheckWorker();
    } catch (error) {
        show("worker", "fail", errorMessage(error));
        show("sqlite", "fail", message("skipped"));
        return false;
    }
    show("worker", "ok", message("worker-ok", Math.round(performance.now() - start)));
    const { worker, endpoint, info } = started;
    let ok = true;
    try {
        const { rows, writeMs, readMs } = await endpoint.request("selftest");
        show("sqlite", "ok", message("sqlite-ok", info.sqliteVersion, rows, writeMs, readMs));
    } catch (error) {
        show("sqlite", "fail", errorMessage(error));
        ok = false;
    }
    endpoint.close();
    worker.terminate();
    try {
        await removeDirectory(CHECK_DIRECTORY);
    } catch {
        // Still held: the next check empties it when it opens it
    }
    return ok;
}

/**
 * Removes a folder at the root of OPFS. Its files may stay held for a moment by a worker that
 * was just terminated: tried again for 2 s.
 */
async function removeDirectory(name, parent = null) {
    parent ||= await navigator.storage.getDirectory();
    for (let waited = 0; ; waited += 100) {
        try {
            await parent.removeEntry(name, { recursive: true });
            return;
        } catch (error) {
            if (error.name === "NotFoundError") {
                return;
            }
            if (waited >= 2000) {
                throw error;
            }
            await new Promise((resolve) => setTimeout(resolve, 100));
        }
    }
}

/** The space this site uses, and the space the browser allows it */
async function checkSpace() {
    try {
        const { usage, quota } = await navigator.storage.estimate();
        show("space", "info", message("space", formatSize(usage), formatSize(quota)));
    } catch {
        show("space", "info", message("space-unknown"));
    }
}

/** Whether the browser keeps the data of this site under storage pressure; asks for it */
async function checkPersistent() {
    if (typeof navigator.storage?.persisted !== "function") {
        return show("persistent", "info", message("persistent-no"));
    }
    const persisted = await navigator.storage.persisted();
    // Safari grants it to a web app added to the home screen only, never to a tab
    const safari = parseBrowser(navigator.userAgent)?.name === "Safari";
    show(
        "persistent",
        persisted ? "ok" : "info",
        message(persisted ? "persistent-ok" : safari ? "persistent-safari" : "persistent-no")
    );
    const button = document.getElementById("persist");
    button.hidden = persisted;
    button.onclick = async () => {
        if (await navigator.storage.persist()) {
            show("persistent", "ok", message("persistent-ok"));
            button.hidden = true;
        } else {
            show("persistent", "info", message("persistent-refused"));
        }
    };
}

/** Whether the service worker of the PoS is installed (it is, after a first load) */
async function checkServiceWorker() {
    if (!("serviceWorker" in navigator)) {
        return show("service_worker", "fail", message("service_worker-fail"));
    }
    const registration = await navigator.serviceWorker.getRegistration("/pos/");
    show(
        "service_worker",
        registration ? "ok" : "info",
        message(registration ? "service_worker-ok" : "service_worker-later")
    );
}

/**
 * The registers whose database is on this device.
 *
 * @returns {Promise<{ db: string, config: string, size: number, inUse: boolean }[]>}
 */
async function listRegisters() {
    let pools;
    try {
        pools = await (
            await navigator.storage.getDirectory()
        ).getDirectoryHandle(REGISTERS_DIRECTORY);
    } catch {
        return [];
    }
    const registers = [];
    for await (const [db, dbHandle] of pools.entries()) {
        if (dbHandle.kind !== "directory") {
            continue;
        }
        for await (const [config, configHandle] of dbHandle.entries()) {
            if (configHandle.kind === "directory") {
                registers.push({ db, config, ...(await measure(configHandle)) });
            }
        }
    }
    return registers.sort((a, b) => a.db.localeCompare(b.db) || a.config - b.config);
}

/** The size of the files of a pool, and whether an open register holds them */
async function measure(directory) {
    let size = 0;
    let inUse = false;
    for await (const handle of directory.values()) {
        if (handle.kind === "directory") {
            const inner = await measure(handle);
            size += inner.size;
            inUse ||= inner.inUse;
            continue;
        }
        size += (await handle.getFile()).size;
        inUse ||= await isHeld(handle);
    }
    return { size, inUse };
}

/**
 * Whether a worker holds the file (the pool of a register open in a tab). Reading its size
 * still works then, but not writing to it: a writer is opened, and dropped at once.
 */
async function isHeld(fileHandle) {
    if (typeof fileHandle.createWritable !== "function") {
        return false;
    }
    try {
        const writable = await fileHandle.createWritable({ keepExistingData: true });
        await writable.abort();
        return false;
    } catch (error) {
        return error.name === "NoModificationAllowedError";
    }
}

/**
 * What the database of a register still has to send to the server, read by the storage
 * worker of the register, stopped right after.
 *
 * @returns {Promise<{ orders: number, outbox: number } | { code: "in_use"|"damaged"|"unchecked" }>}
 *     "damaged": SQLite cannot open the database, nothing can be recovered from it;
 *     "unchecked": the check itself failed (the worker did not start or answer): what the
 *     database holds is unknown
 */
async function readPending(db, config) {
    let started;
    try {
        started = await startCheckWorker(new URLSearchParams({ db, config }).toString());
    } catch (error) {
        if (error.code === "already_open") {
            return { code: "in_use" };
        }
        return { code: error.code === "open_failed" ? "damaged" : "unchecked" };
    }
    try {
        return await started.endpoint.request("pending");
    } catch {
        return { code: "unchecked" };
    } finally {
        started.endpoint.close();
        started.worker.terminate();
    }
}

/** ms to wait for the worker of readPending to release the files of the register */
const RELEASE_TIMEOUT = 3000;

/**
 * Deletes the database of a register on this device; its data is loaded again from the
 * server the next time it opens. Refused while the register is open in a tab, while orders
 * or calls queued offline still wait to be sent (they would be lost), or when what it holds
 * cannot be checked. A database SQLite cannot open is deleted: nothing can be recovered.
 *
 * @returns {Promise<{ ok: boolean, code?: "in_use"|"pending"|"unchecked", orders?: number,
 *     outbox?: number }>}
 */
async function resetRegister(db, config) {
    const pending = await readPending(db, config);
    if (pending.code === "in_use" || pending.code === "unchecked") {
        return { ok: false, code: pending.code };
    }
    if (pending.orders || pending.outbox) {
        return { ok: false, code: "pending", orders: pending.orders, outbox: pending.outbox };
    }
    const root = await navigator.storage.getDirectory();
    const dbHandle = await (
        await root.getDirectoryHandle(REGISTERS_DIRECTORY)
    ).getDirectoryHandle(db);
    // The worker of readPending has just stopped: its files may take a moment to be released
    for (let waited = 0; ; waited += 100) {
        try {
            await dbHandle.removeEntry(config, { recursive: true });
            break;
        } catch (error) {
            if (error.name === "NotFoundError") {
                return { ok: true };
            }
            const held =
                error.name === "NoModificationAllowedError" ||
                error.name === "InvalidModificationError";
            if (!held) {
                throw error;
            }
            if (waited >= RELEASE_TIMEOUT) {
                return { ok: false, code: "in_use" };
            }
            await new Promise((resolve) => setTimeout(resolve, 100));
        }
    }
    // The folder of the database goes with its last register
    const left = await dbHandle.keys().next();
    if (left.done) {
        await removeDirectory(db, await root.getDirectoryHandle(REGISTERS_DIRECTORY));
    }
    return { ok: true };
}

/** The table of the registers on this device, with a reset button each */
async function renderRegisters() {
    const registers = await listRegisters();
    const table = document.getElementById("registers");
    document.getElementById("registers-empty").hidden = registers.length > 0;
    table.hidden = !registers.length;
    const rows = registers.map(({ db, config, size, inUse }) => {
        const row = document.createElement("tr");
        for (const text of [db, config, inUse ? message("register-in-use") : formatSize(size)]) {
            row.append(Object.assign(document.createElement("td"), { textContent: text }));
        }
        const button = Object.assign(document.createElement("button"), {
            type: "button",
            textContent: message("register-reset"),
            onclick: async () => {
                if (!window.confirm(message("register-confirm", db, config))) {
                    return;
                }
                const result = await resetRegister(db, config);
                const failure = { pending: "register-pending", unchecked: "register-unchecked" };
                const status = result.ok
                    ? "register-done"
                    : failure[result.code] || "register-locked";
                document.getElementById("registers-message").textContent = message(
                    status,
                    db,
                    config,
                    result.orders,
                    result.outbox
                );
                await renderRegisters();
            },
        });
        const actions = Object.assign(document.createElement("td"), { className: "actions" });
        actions.append(button);
        row.append(actions);
        return row;
    });
    table.querySelector("tbody").replaceChildren(...rows);
}

/** Runs every check, then shows the summary */
async function run() {
    checkBrowser();
    const secure = window.isSecureContext;
    show("secure", secure ? "ok" : "fail", message(secure ? "secure-ok" : "secure-fail"));
    let ok = secure && (await checkOpfs());
    if (ok) {
        ok = await checkSqlite();
    } else {
        show("worker", "fail", message("skipped"));
        show("sqlite", "fail", message("skipped"));
    }
    await Promise.all([checkSpace(), checkPersistent(), checkServiceWorker(), renderRegisters()]);
    // The browser version is a hint: what decides is whether SQLite ran
    const summary = document.getElementById("summary");
    summary.dataset.state = ok ? "ok" : "fail";
    summary.textContent = message(ok ? "summary-ok" : "summary-fail");
    return ok;
}

// For the tests, and for a look from the console
window.storageCheck = { done: run(), listRegisters, resetRegister };
