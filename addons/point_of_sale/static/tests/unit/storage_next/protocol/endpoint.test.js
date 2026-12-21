import { beforeEach, describe, expect, test } from "@odoo/hoot";
import { tick } from "@odoo/hoot-mock";
import { patch } from "@web/core/utils/patch";
import { Endpoint } from "@point_of_sale/app/storage_next/protocol/endpoint";
import { StorageError } from "@point_of_sale/app/storage_next/protocol/errors";

describe.current.tags("headless");

/** Two endpoints talking to each other, as the page and the worker */
function connect() {
    const { port1, port2 } = new MessageChannel();
    return { page: new Endpoint(port1), worker: new Endpoint(port2) };
}

beforeEach(() => {
    // An unexpected error is shown in the console of the side that handles the request
    patch(console, { error: (error) => expect.step(`console.error: ${error.message}`) });
});

test("a request gets what the handler of the other side returns", async () => {
    const { page, worker } = connect();
    worker.handle("sum", ({ a, b }) => a + b);
    worker.handle("later", async ({ value }) => value);
    expect(await page.request("sum", { a: 1, b: 2 })).toBe(3);
    expect(await page.request("later", { value: "done" })).toBe("done");
    // Several requests at once: each gets its own reply
    expect(
        await Promise.all([
            page.request("sum", { a: 1, b: 1 }),
            page.request("sum", { a: 2, b: 2 }),
        ])
    ).toEqual([2, 4]);
});

test("a StorageError crosses with its code", async () => {
    const { page, worker } = connect();
    worker.handle("open", () => {
        throw new StorageError("already_open", "Open in another tab");
    });
    const error = await page.request("open").catch((e) => e);
    expect(error).toBeInstanceOf(StorageError);
    expect(error.code).toBe("already_open");
    expect(error.message).toBe("Open in another tab");
    expect.verifySteps([]);
});

test("an unexpected error crosses as internal_error, with its name and message", async () => {
    const { page, worker } = connect();
    worker.handle("broken", () => {
        throw new TypeError("x is undefined");
    });
    const error = await page.request("broken").catch((e) => e);
    expect(error).toBeInstanceOf(StorageError);
    expect(error.code).toBe("internal_error");
    expect(error.name).toBe("TypeError");
    expect(error.message).toBe("x is undefined");
    expect.verifySteps(["console.error: x is undefined"]);
});

test("a request of an unknown op fails", async () => {
    const { page } = connect();
    const error = await page.request("missing").catch((e) => e);
    expect(error.code).toBe("unknown_op");
    expect.verifySteps([]);
});

test("a result that cannot cross still gets a reply", async () => {
    const { port1, port2 } = new MessageChannel();
    const page = new Endpoint(port1);
    // The mocked ports of the tests pass objects as they are: copy them, as real ones do
    const worker = new Endpoint({
        postMessage: (message) => port2.postMessage(structuredClone(message)),
        addEventListener: port2.addEventListener.bind(port2),
        removeEventListener: port2.removeEventListener.bind(port2),
        start: () => port2.start(),
    });
    worker.handle("function", () => () => {});
    const error = await page.request("function").catch((e) => e);
    expect(error.code).toBe("internal_error");
    expect(error.name).toBe("DataCloneError");
    expect.verifySteps([`console.error: ${error.message}`]);
});

test("an event reaches the handler of its op, without reply", async () => {
    const { page, worker } = connect();
    page.handle("ready", (data) => expect.step(`ready ${data.sqliteVersion}`));
    worker.notify("ready", { sqliteVersion: "3.54.1" });
    worker.notify("unhandled");
    await tick();
    expect.verifySteps(["ready 3.54.1"]);
});

test("one handler per op", () => {
    const { page } = connect();
    page.handle("ready", () => {});
    expect(() => page.handle("ready", () => {})).toThrow(`The op "ready" already has a handler`);
});

test("closing fails the requests in progress and the next ones", async () => {
    const { page, worker } = connect();
    worker.handle("slow", () => new Promise(() => {}));
    const pending = page.request("slow").catch((e) => e);
    page.close(new StorageError("worker_failed"));
    expect((await pending).code).toBe("worker_failed");
    // The first error is kept
    page.close();
    expect((await page.request("slow").catch((e) => e)).code).toBe("worker_failed");
    // Nothing goes out once closed
    worker.handle("ping", () => expect.step("ping"));
    page.notify("ping");
    await tick();
    expect.verifySteps([]);
});
