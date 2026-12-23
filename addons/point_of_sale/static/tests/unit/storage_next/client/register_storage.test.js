import { beforeEach, describe, expect, mockWorker, test } from "@odoo/hoot";
import { advanceTime, tick } from "@odoo/hoot-mock";
import { patch } from "@web/core/utils/patch";
import { allowTranslations } from "@web/../tests/web_test_helpers";
import {
    precacheStorageFiles,
    requestPersistence,
    RETRY_DELAY,
    RETRY_DURATION,
    startRegisterStorage,
} from "@point_of_sale/app/storage_next/client/register_storage";
import { StorageClient } from "@point_of_sale/app/storage_next/client/storage_client";
import { Endpoint } from "@point_of_sale/app/storage_next/protocol/endpoint";
import { serializeError, StorageError } from "@point_of_sale/app/storage_next/protocol/errors";

describe.current.tags("headless");

const READY = { sqliteVersion: "3.54.1", schema: { version: 1, reset: true } };
const notification = {
    add: (message, { title }) => expect.step(`notification: ${title}: ${message}`),
};

/**
 * The test plays the workers: each start gets the next answer of `answers` (the last one
 * repeats), "ready" or an error code.
 */
function mockStorageWorkers(answers) {
    let started = 0;
    mockWorker((worker) => {
        const answer = answers[Math.min(started++, answers.length - 1)];
        expect.step(`worker ${answer}`);
        const endpoint = new Endpoint(worker._messageChannel.port2);
        if (answer === "ready") {
            endpoint.notify("ready", READY);
        } else {
            const error = serializeError(new StorageError(answer, answer), "open_failed");
            endpoint.notify("failed", { error });
        }
    });
}

/** Lets the retries run, as long as they last */
async function runRetries() {
    for (let waited = 0; waited <= RETRY_DURATION; waited += RETRY_DELAY) {
        await tick();
        await advanceTime(RETRY_DELAY);
    }
    await tick();
}

beforeEach(() => {
    // The messages of the notifications go through _t
    allowTranslations();
    // The real browser of the tests: already persistent, so the start asks nothing and says
    // nothing more (see the tests of requestPersistence below)
    if (navigator.storage) {
        patch(navigator.storage, { persisted: async () => true });
    }
    patch(console, {
        // The duration varies: "Ready in N ms"
        info: (message) =>
            expect.step(`info: ${message.replace(/%c/g, "").replace(/\d+ ms/, "N ms")}`),
        warn: (message) => expect.step(`warn: ${message.replace(/%c/g, "")}`),
    });
});

test("ready: one line in the console", async () => {
    mockStorageWorkers(["ready"]);
    const storage = await startRegisterStorage({ db: "pos_20k", config: 3, notification });
    expect(storage).toBeInstanceOf(StorageClient);
    expect(storage.info).toEqual(READY);
    expect.verifySteps([
        "worker ready",
        "info: [PoS storage: new] Ready in N ms: SQLite 3.54.1, schema v1 (created)",
    ]);
});

test("already_open on a reload: tried again until the previous page lets it go", async () => {
    mockStorageWorkers(["already_open", "already_open", "ready"]);
    const result = startRegisterStorage({ db: "pos_20k", config: 3, notification });
    await runRetries();
    expect(await result).toBeInstanceOf(StorageClient);
    expect.verifySteps([
        "worker already_open",
        "worker already_open",
        "worker ready",
        "info: [PoS storage: new] Ready in N ms: SQLite 3.54.1, schema v1 (created)",
    ]);
});

test("already_open for good: a notification after 2 s, and no client", async () => {
    mockStorageWorkers(["already_open"]);
    const result = startRegisterStorage({ db: "pos_20k", config: 3, notification });
    await runRetries();
    expect(await result).toBe(null);
    const attempts = RETRY_DURATION / RETRY_DELAY + 1;
    expect.verifySteps([
        ...Array(attempts).fill("worker already_open"),
        "warn: [PoS storage: new] The local storage could not start (already_open):",
        "notification: Local storage unavailable: This register is already open in another tab or window of this browser.",
    ]);
});

test("opfs_unsupported: no retry, the browser is too old", async () => {
    mockStorageWorkers(["opfs_unsupported"]);
    expect(await startRegisterStorage({ db: "pos_20k", config: 3, notification })).toBe(null);
    expect.verifySteps([
        "worker opfs_unsupported",
        "warn: [PoS storage: new] The local storage could not start (opfs_unsupported):",
        "notification: Local storage unavailable: This browser is too old for the local storage of the PoS: Chrome 108, Safari 16.4 or Firefox 111 at least.",
    ]);
});

test("storage_denied: no retry, private browsing or site data blocked", async () => {
    mockStorageWorkers(["storage_denied"]);
    expect(await startRegisterStorage({ db: "pos_20k", config: 3, notification })).toBe(null);
    expect.verifySteps([
        "worker storage_denied",
        "warn: [PoS storage: new] The local storage could not start (storage_denied):",
        "notification: Local storage unavailable: This browser denies the local storage to this site (private browsing, or site data blocked). Use a normal window, and allow the data of this site.",
    ]);
});

test("any other error: no retry, its code in the notification", async () => {
    mockStorageWorkers(["open_failed"]);
    expect(await startRegisterStorage({ db: "pos_20k", config: 3, notification })).toBe(null);
    expect.verifySteps([
        "worker open_failed",
        "warn: [PoS storage: new] The local storage could not start (open_failed):",
        "notification: Local storage unavailable: The local storage of the PoS could not start (open_failed).",
    ]);
});

test("the files of the worker are given to the service worker to keep", async () => {
    const serviceWorker = {
        ready: Promise.resolve({ active: { postMessage: (message) => expect.step(message) } }),
    };
    const files = [
        "/pos/storage/lib/index.mjs",
        "/pos/storage/worker/db_worker.js",
        "/pos/storage/worker/sqlite.js",
    ];
    precacheStorageFiles({ db: "pos_20k", config: 3, files }, serviceWorker);
    await tick();
    expect.verifySteps([
        {
            urlsToCache: [
                "/pos/storage/lib/index.mjs",
                // The worker is kept with the URL the PoS starts it with
                "/pos/storage/worker/db_worker.js?db=pos_20k&config=3",
                "/pos/storage/worker/sqlite.js",
            ],
        },
    ]);
    // No service worker (unsupported, or not registered yet): nothing to do
    precacheStorageFiles({ db: "pos_20k", config: 3, files }, undefined);
});

/** A StorageManager answering persisted() and persist(), which records the calls */
function fakeStorageManager({ persisted, granted }) {
    return {
        persisted: async () => {
            expect.step("persisted");
            return persisted;
        },
        persist: async () => {
            expect.step("persist");
            return granted;
        },
    };
}

test("persistent storage: already granted, nothing asked", async () => {
    expect(await requestPersistence(fakeStorageManager({ persisted: true }))).toBe(true);
    expect.verifySteps(["persisted"]);
});

test("persistent storage: asked, and granted", async () => {
    expect(await requestPersistence(fakeStorageManager({ persisted: false, granted: true }))).toBe(
        true
    );
    expect.verifySteps(["persisted", "persist"]);
});

test("persistent storage: refused, said in the console", async () => {
    expect(await requestPersistence(fakeStorageManager({ persisted: false, granted: false }))).toBe(
        false
    );
    expect.verifySteps([
        "persisted",
        "persist",
        "info: [PoS storage: new] Storage not persistent: the browser may clear the data of this site (see /pos/storage/check)",
    ]);
});

test("persistent storage: a browser without it", async () => {
    expect(await requestPersistence(null)).toBe(null);
    expect(await requestPersistence({})).toBe(null);
});
