/** @odoo-module */

import { after, defineTags, describe, expect, getCurrent, test } from "@odoo/hoot";
import { Component, onMounted, xml } from "@odoo/owl";
import { logger } from "../../core/logger";
import { Runner } from "../../core/runner";
import { Suite } from "../../core/suite";
import { undefineTags } from "../../core/tag";
import { generateHash } from "../../hoot_utils";
import { mountForTest, parseUrl } from "../local_helpers";

/**
 * @param {string} name full name of a job, with an optional exclude prefix
 */
function getJobFilter(name) {
    return name.startsWith("-") ? `-${generateHash(name.slice(1))}` : generateHash(name);
}

/**
 * @param {Partial<typeof import("../../core/config").DEFAULT_CONFIG>} [config]
 */
function makeTestRunner(config) {
    const runner = new Runner(config);
    after(() => undefineTags(runner.tags.keys()));
    return runner;
}

/**
 * Replaces the given logger method to register its messages as steps.
 *
 * @param {"logGlobal" | "warn"} method
 */
function stepLogs(method) {
    const original = logger[method];
    logger[method] = (message) => expect.step(message);
    after(() => (logger[method] = original));
}

/**
 * @param {string[]} names full names of the jobs, with an optional exclude prefix
 * @param {Partial<typeof import("../../core/config").DEFAULT_CONFIG>} [params]
 */
async function getFilteredTestNames(names, params) {
    const runner = makeTestRunner({ ...params, id: names.map(getJobFilter) });
    const { tests } = await runner.dryRun(() => {
        runner.describe("@addon/a", () => {
            runner.test("first, with -commas & 'quotes'", () => {});
            runner.test("second 👹", () => {});
        });
        runner.describe("@addon/b", () => {
            runner.test("third", () => {});
        });
    });
    return tests.map((test) => test.name);
}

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

    test("rejects unknown included jobs in headless mode", async () => {
        const headless = { headless: true };

        await expect(
            getFilteredTestNames(["@addon/a", "@addon/typo", "@typo"], headless)
        ).rejects.toThrow(
            `no suite or test found for: "${generateHash("@addon/typo")}", "${generateHash(
                "@typo"
            )}"`
        );

        // Unknown excluded jobs are ignored
        expect(await getFilteredTestNames(["@addon/b", "-@addon/typo"], headless)).toEqual([
            "third",
        ]);
    });

    test("ignores unknown included jobs outside of headless mode", async () => {
        stepLogs("warn");

        expect(await getFilteredTestNames(["@addon/b", "@typo"])).toEqual(["third"]);
        expect.verifySteps([
            `Test runner did not find job with ID "${generateHash(
                "@typo"
            )}": it has been removed from the URL`,
        ]);
    });

    test("reports included jobs that are not run", async () => {
        const message = `Included but not run because of other filters or tags: "@addon/b"`;
        const filters = ["@addon/a/second 👹", "@addon/b", "-@addon/b/third"];
        stepLogs("logGlobal");
        stepLogs("warn");

        expect(await getFilteredTestNames(filters)).toEqual(["second 👹"]);
        expect.verifySteps([message]);

        expect(await getFilteredTestNames(filters, { headless: true })).toEqual(["second 👹"]);
        expect.verifySteps([message]);

        // Jobs that are not explicitly included are not reported
        expect(await getFilteredTestNames(["@addon/a"])).toHaveLength(2);
        expect(await getFilteredTestNames(["@addon", "-@addon/b"])).toHaveLength(2);
        expect.verifySteps([]);
    });

    test("does not run other jobs when included ones are skipped in headless mode", async () => {
        const runner = makeTestRunner({
            headless: true,
            id: [generateHash("@addon/skipped")],
        });
        const { tests } = await runner.dryRun(() => {
            runner.describe("@addon/skipped", () => {
                runner.test.skip("first", () => {});
            });
            runner.describe("@addon/other", () => {
                runner.test("second", () => {});
            });
        });

        expect(tests).toEqual([]);
    });

    test("runs jobs following skipped ones in headless mode", async () => {
        const runner = makeTestRunner({ headless: true });
        const describeFile = () =>
            runner.describe("@addon/file", () => {
                runner.test.skip("skipped test", () => {});
                runner.describe.skip("skipped suite", () => {
                    runner.test("in skipped suite", () => {});
                });
                runner.test("first", () => {});
                runner.describe("suite", () => {
                    runner.test("second", () => {});
                });
            });

        const { tests } = await runner.dryRun(describeFile);

        expect(runner.suiteStack).toEqual([]);
        expect(tests.map((test) => test.fullName)).toEqual([
            "@addon/file/first",
            "@addon/file/suite/second",
        ]);
        expect(describeFile().currentJobs).toHaveLength(2);
        expect(tests.every((test) => test.run)).toBe(true);
    });

    // ! WARNING: the following 3 tests need to be run sequentially to work.
    /** @type {import("../../core/test").Test[]} */
    const finishedTests = [];
    test("finished jobs share the same aborted signal: with signal", () => {
        const currentTest = getCurrent().test;
        finishedTests.push(currentTest);

        expect(currentTest.abortSignal.aborted).toBe(false);
    });
    test("finished jobs share the same aborted signal: without signal", () => {
        finishedTests.push(getCurrent().test);

        expect(finishedTests).toHaveLength(2);
    });
    test("finished jobs share the same aborted signal: check", () => {
        const [withSignal, withoutSignal] = finishedTests;

        expect(withSignal.abortSignal.aborted).toBe(true);
        expect(withoutSignal.abortSignal).toBe(withSignal.abortSignal);
    });
});
