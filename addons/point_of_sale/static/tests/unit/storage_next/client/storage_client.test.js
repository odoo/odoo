import { describe, expect, mockWorker, test } from "@odoo/hoot";
import { advanceTime, tick } from "@odoo/hoot-mock";
import { patch } from "@web/core/utils/patch";
import {
    START_TIMEOUT,
    startStorage,
    StorageClient,
} from "@point_of_sale/app/storage_next/client/storage_client";
import { Endpoint } from "@point_of_sale/app/storage_next/protocol/endpoint";
import { serializeError, StorageError } from "@point_of_sale/app/storage_next/protocol/errors";

describe.current.tags("headless");

/**
 * The test plays the worker: `onStart` gets an Endpoint on its side, as db_worker.js does.
 *
 * @param {(endpoint: Endpoint, worker: Object) => void} onStart
 */
function mockStorageWorker(onStart) {
    mockWorker((worker) => {
        expect.step(worker.url);
        onStart(new Endpoint(worker._messageChannel.port2), worker);
    });
}

test("resolves with a client once the worker is ready", async () => {
    mockStorageWorker((endpoint) => {
        endpoint.handle("status", () => ({ sqliteVersion: "3.54.1" }));
        endpoint.notify("ready", { sqliteVersion: "3.54.1" });
    });
    const storage = await startStorage({ db: "pos_20k", config: 3 });
    expect(storage).toBeInstanceOf(StorageClient);
    expect(await storage.request("status")).toEqual({ sqliteVersion: "3.54.1" });
    expect.verifySteps(["/pos/storage/worker/db_worker.js?db=pos_20k&config=3"]);

    storage.stop();
    expect((await storage.request("status").catch((e) => e)).code).toBe("closed");
});

test("fails with the error of the worker", async () => {
    mockStorageWorker((endpoint) => {
        const error = new StorageError("already_open", "Open in another tab");
        endpoint.notify("failed", { error: serializeError(error, "open_failed") });
    });
    const error = await startStorage({ db: "pos_20k", config: 3 }).catch((e) => e);
    expect(error).toBeInstanceOf(StorageError);
    expect(error.code).toBe("already_open");
    expect(error.message).toBe("Open in another tab");
    expect.verifySteps(["/pos/storage/worker/db_worker.js?db=pos_20k&config=3"]);
});

test("fails with worker_failed when the worker cannot run", async () => {
    mockStorageWorker((_endpoint, worker) => {
        // As the browser does for a 404 or a broken import
        setTimeout(() => worker.dispatchEvent(new ErrorEvent("error", { message: "" })));
    });
    const result = startStorage({ db: "pos_20k", config: 3 }).catch((e) => e);
    await tick();
    const error = await result;
    expect(error.code).toBe("worker_failed");
    expect(error.message).toInclude("/pos/storage/worker/db_worker.js");
    expect.verifySteps(["/pos/storage/worker/db_worker.js?db=pos_20k&config=3"]);
});

test("fails with start_timeout when the worker never answers", async () => {
    mockStorageWorker(() => {});
    let error = null;
    startStorage({ db: "pos_20k", config: 3 }).catch((e) => (error = e));
    await advanceTime(START_TIMEOUT - 1);
    expect(error).toBe(null);
    await advanceTime(1);
    expect(error.code).toBe("start_timeout");
    expect.verifySteps(["/pos/storage/worker/db_worker.js?db=pos_20k&config=3"]);
});

test("a worker that stops once ready fails the requests waiting for a reply", async () => {
    patch(console, { warn: (message) => expect.step(message) });
    let stopWorker;
    mockStorageWorker((endpoint, worker) => {
        // Never answers: the worker stops while the request waits
        endpoint.handle("status", () => new Promise(() => {}));
        stopWorker = () => worker.dispatchEvent(new ErrorEvent("error", { message: "crashed" }));
        endpoint.notify("ready", { sqliteVersion: "3.54.1" });
    });
    const storage = await startStorage({ db: "pos_20k", config: 3 });
    const waiting = storage.request("status").catch((e) => e);
    await tick();
    stopWorker();
    const error = await waiting;
    expect(error.code).toBe("worker_failed");
    // The next requests fail at once
    expect((await storage.request("status").catch((e) => e)).code).toBe("worker_failed");
    expect.verifySteps([
        "/pos/storage/worker/db_worker.js?db=pos_20k&config=3",
        "[PoS storage: new] The storage worker stopped:",
    ]);
});
