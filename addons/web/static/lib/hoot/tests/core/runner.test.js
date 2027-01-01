/** @odoo-module */

import { after, defineTags, describe, expect, test } from "@odoo/hoot";
import { Component, onMounted, xml } from "@odoo/owl";
import { mountForTest, parseUrl } from "../local_helpers";

import { CaseResult } from "../../core/expect";
import { Runner } from "../../core/runner";
import { Suite } from "../../core/suite";
import { undefineTags } from "../../core/tag";
import { Test } from "../../core/test";

/**
 * @param {ConstructorParameters<typeof Runner>[0]} [config]
 */
const makeTestRunner = (config) => {
    const runner = new Runner(config);
    after(() => undefineTags(runner.tags.keys()));
    return runner;
};

/**
 * Returns a runner that can be started within a test: it does not interfere with
 * the hooks, storage and result logs of the main runner.
 *
 * @param {ConstructorParameters<typeof Runner>[0]} [config]
 */
const makeStartableRunner = (config) => {
    const runner = makeTestRunner(config);
    runner.state.failedIds = new Set();
    runner._setupStart = () => {};
    runner.stop = () => {
        runner.state.status = "done";
    };
    return runner;
};

describe(parseUrl(import.meta.url), () => {
    test("can register suites", () => {
        const runner = makeTestRunner();
        runner.describe("a suite", () => {});
        runner.describe("another suite", () => {});

        expect(runner.suites).toHaveLength(2);
        expect(runner.tests).toHaveLength(0);
        for (const suite of runner.suites.values()) {
            expect(suite).toMatch(Suite);
        }
    });

    test("can register nested suites", () => {
        const runner = makeTestRunner();
        runner.describe(["a", "b", "c"], () => {});

        expect([...runner.suites.values()].map((s) => s.name)).toEqual(["a", "b", "c"]);
    });

    test("can register tests", () => {
        const runner = makeTestRunner();
        runner.describe("suite 1", () => {
            runner.test("test 1", () => {});
        });
        runner.describe("suite 2", () => {
            runner.test("test 2", () => {});
            runner.test("test 3", () => {});
        });

        expect(runner.suites).toHaveLength(2);
        expect(runner.tests).toHaveLength(3);
    });

    test("should not have duplicate suites", () => {
        const runner = makeTestRunner();
        runner.describe(["parent", "child a"], () => {});
        runner.describe(["parent", "child b"], () => {});

        expect([...runner.suites.values()].map((suite) => suite.name)).toEqual([
            "parent",
            "child a",
            "child b",
        ]);
    });

    test("can refuse standalone tests", async () => {
        const runner = makeTestRunner();
        expect(() =>
            runner.test([], "standalone test", () => {
                expect(true).toBe(false);
            })
        ).toThrow();
    });

    test("can register test tags", async () => {
        const runner = makeTestRunner();
        runner.describe("suite", () => {
            for (let i = 1; i <= 10; i++) {
                // 10
                runner.test.tags(`Tag-${i}`);
            }

            runner.test("tagged test", () => {});
        });

        expect(runner.tags).toHaveLength(10);
        expect(runner.tests.values().next().value.tags).toHaveLength(10);
    });

    test("can define exclusive test tags", async () => {
        expect.assertions(3);

        defineTags(
            {
                name: "a",
                exclude: ["b"],
            },
            {
                name: "b",
                exclude: ["a"],
            }
        );

        const runner = makeTestRunner();
        runner.describe("suite", () => {
            runner.test.tags("a");
            runner.test("first test", () => {});

            runner.test.tags("b");
            runner.test("second test", () => {});

            runner.test.tags("a", "b");
            expect(() => runner.test("third test", () => {})).toThrow(`cannot apply tag "b"`);

            runner.test.tags("a", "c");
            runner.test("fourth test", () => {});
        });

        expect(runner.tests).toHaveLength(3);
        expect(runner.tags).toHaveLength(3);
    });

    test("multi test: hooks are called for each run", async () => {
        const runner = makeStartableRunner();
        const suite = runner.describe("suite", () => {
            runner.before(() => {
                expect.step("before");
                return () => expect.step("before cleanup");
            });
            runner.beforeEach(() => expect.step("beforeEach"));
            runner.afterEach(() => expect.step("afterEach"));

            runner.test.multi(2);
            runner.test("test", () => {
                runner.after(() => expect.step("after test"));
                expect.step("test");
                runner.expect(true).toBe(true);
            });
        });

        await runner.start(suite);

        expect.verifySteps([
            "before",
            ...["beforeEach", "test", "after test", "afterEach"],
            ...["beforeEach", "test", "after test", "afterEach"],
            "before cleanup",
        ]);
    });

    test("multi suite: nested suites are run once per run of their parent", async () => {
        const runner = makeStartableRunner();
        let runs = 0;
        const addTest = (name) =>
            runner.test(name, () => {
                if (++runs > 10) {
                    runner.state.status = "done"; // Prevents infinite loops
                }
                expect.step(name);
                runner.expect(true).toBe(true);
            });

        runner.describe.multi(2);
        const suite = runner.describe("parent", () => {
            runner.before(() => expect.step("before parent"));
            runner.after(() => expect.step("after parent"));

            runner.describe("child 1", () => {
                runner.after(() => expect.step("after child 1"));

                addTest("test 1");
            });
            runner.describe.multi(2);
            runner.describe("child 2", () => {
                addTest("test 2");
            });
        });

        await runner.start(suite);

        expect.verifySteps([
            ...["before parent", "test 1", "after child 1", "test 2", "test 2", "after parent"],
            ...["before parent", "test 1", "after child 1", "test 2", "test 2", "after parent"],
        ]);
    });

    test("multi suite: tests are cleaned up after the last run", async () => {
        const runner = makeStartableRunner({ headless: true });
        runner.describe.multi(2);
        const suite = runner.describe("suite", () => {
            runner.test("test", () => {
                expect.step(runner.tests.size);
                runner.expect(true).toBe(true);
            });
        });

        await runner.start(suite);

        expect.verifySteps([1, 1]);
        expect(runner.tests).toHaveLength(0);
        expect(runner.suites).toHaveLength(0);
    });

    test("multi test: each run is identified by its own function", async () => {
        const runner = makeStartableRunner();
        const runFns = new Set();
        let multiTest;
        const suite = runner.describe("suite", () => {
            runner.test.multi(3);
            multiTest = runner.test("test", () => {
                runFns.add(multiTest.run);
                runner.expect(true).toBe(true);
            });
        });

        await runner.start(suite);

        expect(runFns).toHaveLength(3);
        // Bound functions would retain the previous ones
        expect([...runFns].some((fn) => fn.name.startsWith("bound"))).toBe(false);
        expect(multiTest.run).toBe(null);
        expect(multiTest.fn).toBe(null);
    });

    test("multi test: only the outcome of superseded runs is kept", async () => {
        const runner = makeStartableRunner();
        let multiTest;
        const suite = runner.describe("suite", () => {
            runner.test.multi(3);
            multiTest = runner.test("test", () => {
                runner.expect(true).toBe(true);
            });
        });

        await runner.start(suite);

        const { results } = multiTest;
        expect(results.map((result) => result.pass)).toEqual([true, true, true]);
        expect(results.map((result) => result.events.length)).toEqual([0, 0, 1]);
        expect(results.map((result) => result.isMinimized)).toEqual([true, true, false]);
    });

    test("multi test: results are not stacked in headless", async () => {
        const runner = makeStartableRunner({ headless: true });
        let multiTest;
        const suite = runner.describe("suite", () => {
            runner.test.multi(3);
            multiTest = runner.test("test", () => {
                expect.step(multiTest.results.length);
                runner.expect(true).toBe(true);
            });
        });

        await runner.start(suite);

        expect.verifySteps([1, 1, 1]);
        expect(runner.reporting.passed).toBe(3);
    });

    test("details of failed runs are kept up to a limit", () => {
        const failingTest = new Test(null, "test", {});
        for (let i = 0; i < 12; i++) {
            const result = new CaseResult(failingTest);
            result.pass = false;
            result.events.push({});
            failingTest.results.push(result);
            failingTest.releaseLastResults(false);
        }

        const { results } = failingTest;
        expect(results).toHaveLength(12);
        expect(results.filter((result) => result.isMinimized)).toHaveLength(2);
        expect(results.every((result) => !result.pass)).toBe(true);
    });

    test("failed ID is kept when a later run of the test passes", async () => {
        const runner = makeStartableRunner();
        let failingTest;
        const suite = runner.describe("suite", () => {
            failingTest = runner.test("test", () => {
                runner.expect(true).toBe(true);
            });
        });
        // Simulates a previous failed run
        failingTest.status = Test.FAILED;
        runner.state.failedIds.add(failingTest.id);

        await runner.start(suite);

        expect(failingTest.lastResults.pass).toBe(true);
        expect([...runner.state.failedIds]).toEqual([failingTest.id]);
    });

    test("multi config: all root suites are run again on each pass", async () => {
        const runner = makeStartableRunner({ multi: 2 });
        for (const name of ["suite 1", "suite 2"]) {
            runner.describe(name, () => {
                runner.before(() => expect.step(`before ${name}`));
                runner.describe("nested", () => {
                    runner.test("test", () => {
                        expect.step(`test ${name}`);
                        runner.expect(true).toBe(true);
                    });
                });
            });
        }

        await runner.start();

        expect.verifySteps([
            ...["before suite 1", "test suite 1", "before suite 2", "test suite 2"],
            ...["before suite 1", "test suite 1", "before suite 2", "test suite 2"],
        ]);
        expect(runner.reporting.passed).toBe(4);
        expect(runner.state.status).toBe("done");
    });

    test("multi config: execution order is kept on each pass", async () => {
        const runner = makeStartableRunner({ headless: true, multi: 2, order: "lifo" });
        for (const name of ["suite 1", "suite 2"]) {
            runner.describe(name, () => {
                for (const testName of ["a", "b"]) {
                    runner.test(testName, () => {
                        expect.step(`${name}/${testName}`);
                        runner.expect(true).toBe(true);
                    });
                }
            });
        }

        await runner.start();

        expect.verifySteps([
            ...["suite 2/b", "suite 2/a", "suite 1/b", "suite 1/a"],
            ...["suite 2/b", "suite 2/a", "suite 1/b", "suite 1/a"],
        ]);
        expect(runner.suites).toHaveLength(0);
    });

    test("multi config: registered suites are run again after a dry run", async () => {
        const runner = makeStartableRunner({ headless: true, multi: 3 });
        const registerSuite = (name) =>
            runner.describe(name, () => {
                if (!runner.dry) {
                    // Same as exported hooks, which are ignored in dry runs
                    runner.before(() => expect.step(`before ${name}`));
                }
                runner.describe("nested", () => {
                    runner.test("test", () => {
                        expect.step(`test ${name}`);
                        runner.expect(true).toBe(true);
                    });
                });
            });

        await runner.dryRun(() => {
            registerSuite("suite 1");
            registerSuite("suite 2");
        });

        let hasNextPass = true;
        while (hasNextPass) {
            await runner.start(registerSuite("suite 1"));
            await runner.start(registerSuite("suite 2"));
            expect.step("end of pass");
            hasNextPass = runner.nextPass();
        }

        const passSteps = [
            ...["before suite 1", "test suite 1"],
            ...["before suite 2", "test suite 2"],
            "end of pass",
        ];
        expect.verifySteps([...passSteps, ...passSteps, ...passSteps]);
        expect(runner.reporting.passed).toBe(6);
        expect(runner.tests).toHaveLength(0);
    });

    test("multi config: no more passes once the runner has been stopped", async () => {
        const runner = makeStartableRunner({ multi: 2 });
        const suite = runner.describe("suite", () => {
            runner.test("test", () => {
                expect.step("test");
                runner.expect(true).toBe(true);
            });
        });

        await runner.start(suite);
        runner.stop();

        expect(runner.nextPass()).toBe(false);
        expect.verifySteps(["test"]);
    });

    test("same error reported twice is only handled once", async () => {
        const { warn } = console;
        console.warn = (...msg) => expect.step(msg.join(" "));
        after(() => {
            console.warn = warn;
        });

        class Boom extends Component {
            static props = {};
            static template = xml`<div />`;

            setup() {
                onMounted(() => {
                    throw new Error("boom");
                });
            }
        }

        expect.errors(1);
        expect.verifyErrors([]);
        expect.verifySteps([]);

        const prom = mountForTest(Boom);

        await expect.waitForErrors(["boom"]);
        expect.verifySteps(["[Owl] Unhandled error. Destroying the root component"]);

        await prom; // crash and end the test
    });
});
