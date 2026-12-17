/** @odoo-module */

import {
    Deferred,
    advanceTime,
    after,
    animationFrame,
    describe,
    expect,
    microTick,
    runAllTimers,
    test,
    tick,
    waitUntil,
} from "@odoo/hoot";
import {
    _discardTimers,
    _getDefaultWaitTimeout,
    _setFrameRate,
} from "@web/../lib/hoot-dom/helpers/time";
import { parseUrl } from "../local_helpers";

// timeout of 1 second to ensure all timeouts are actually mocked
describe.timeout(1_000);
describe(parseUrl(import.meta.url), () => {
    test("advanceTime", async () => {
        expect.assertions(8);

        await advanceTime(5_000);

        const timeoutId = window.setTimeout(() => expect.step("timeout"), "2000");
        const intervalId = window.setInterval(() => expect.step("interval"), 3_000);
        const animationHandle = window.requestAnimationFrame((delta) => {
            expect(delta).toBeGreaterThan(5_000);
            expect.step("animation");
        });

        expect(timeoutId).toBeGreaterThan(0);
        expect(intervalId).toBeGreaterThan(0);
        expect(animationHandle).toBeGreaterThan(0);
        expect.verifySteps([]);

        await advanceTime(10_000); // 10 seconds

        expect.verifySteps(["animation", "timeout", "interval", "interval", "interval"]);

        await advanceTime(10_000);

        expect.verifySteps(["interval", "interval", "interval"]);

        window.clearInterval(intervalId);

        await advanceTime(10_000);

        expect.verifySteps([]);
    });

    test("Deferred", async () => {
        const def = new Deferred();

        def.then(() => expect.step("resolved"));

        expect.step("before");

        def.resolve(14);

        expect.step("after");

        await expect(def).resolves.toBe(14);

        expect.verifySteps(["before", "after", "resolved"]);
    });

    test("tick", async () => {
        let count = 0;

        const nextTickPromise = tick().then(() => ++count);

        expect(count).toBe(0);

        await expect(nextTickPromise).resolves.toBe(1);

        expect(count).toBe(1);
    });

    test("runAllTimers", async () => {
        expect.assertions(4);

        window.setTimeout(() => expect.step("timeout"), 1e6);
        window.requestAnimationFrame((delta) => {
            expect(delta).toBeGreaterThan(1);
            expect.step("animation");
        });

        expect.verifySteps([]);

        const ms = await runAllTimers();

        expect(ms).toBeCloseTo(1e6, { margin: 10 });
        expect.verifySteps(["animation", "timeout"]);
    });

    test("waitUntil: already true", async () => {
        const promise = waitUntil(() => "some value").then((value) => {
            expect.step("resolved");
            return value;
        });

        expect.verifySteps([]);
        expect(promise).toBeInstanceOf(Promise);

        await microTick();

        expect.verifySteps(["resolved"]);
        await expect(promise).resolves.toBe("some value");
    });

    test("waitUntil: rejects", async () => {
        await expect(waitUntil(() => false, { timeout: 0 })).rejects.toThrow();
    });

    test("waitUntil: lazy", async () => {
        let returnValue = "";
        const promise = waitUntil(() => returnValue).then((v) => expect.step(v));

        expect.verifySteps([]);
        expect(promise).toBeInstanceOf(Promise);

        await animationFrame();
        await animationFrame();

        expect.verifySteps([]);

        returnValue = "test";

        await animationFrame();

        expect.verifySteps(["test"]);
    });

    test("waitUntil: cancelled waits never settle", async () => {
        waitUntil(() => false, { timeout: 0 }).then(
            () => expect.step("resolved"),
            () => expect.step("rejected")
        );

        await microTick();
        _discardTimers();
        await animationFrame();
        await animationFrame();

        expect.verifySteps([]);
    });

    test("waitUntil: checks over several frames when the browser is blocked", async () => {
        // The first check of the loop blocks the main thread past the timeout,
        // as on an overloaded machine: the wait must go on for a few frames.
        let calls = 0;
        const promise = waitUntil(
            () => {
                calls++;
                if (calls === 2) {
                    const end = performance.now() + 100;
                    while (performance.now() < end) {
                        // block the main thread
                    }
                }
                return calls >= 4;
            },
            { timeout: 50 }
        );

        await expect(promise).resolves.toBe(true);
    });

    test("waitUntil: lasts the whole timeout when frames are faster", async () => {
        // At 1 fps, the timeout is reached in 1 frame, but the browser renders
        // its frames much faster: the wait must still last the whole timeout.
        _setFrameRate(1);
        after(() => _setFrameRate(60));

        const start = performance.now();

        await expect(waitUntil(() => false, { timeout: 100 })).rejects.toThrow();

        expect(performance.now() - start).toBeGreaterThan(99);
    });

    test("waitUntil: default timeout is derived from the test timeout", () => {
        expect(_getDefaultWaitTimeout()).toBe(666);
    });

    test.timeout(3_000);
    test("waitUntil: default timeout follows the timeout of a single test", () => {
        expect(_getDefaultWaitTimeout()).toBe(2_000);
    });
});
