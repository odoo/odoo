/** @odoo-module */

import { after, defineTags, describe, expect, getCurrent, test } from "@odoo/hoot";
import { Component, onMounted, xml } from "@odoo/owl";
import { FILTER_SCHEMA } from "../../core/config";
import { logger } from "../../core/logger";
import { Suite } from "../../core/suite";
import { generateHash } from "../../hoot_utils";
import { makeTestRunner, mountForTest, parseUrl } from "../local_helpers";

const JOBS = [{ id: "a" }, { id: "b" }, { id: "c" }];

/**
 * @param {import("../../core/runner").Runner} runner
 * @param {{ id: string }[]} jobs
 */
async function collectJobIds(runner, jobs) {
    const jobIds = [];
    for await (const job of runner.claimJobs(jobs)) {
        jobIds.push(job.id);
    }
    return jobIds;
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
 * @param {string[]} filters job IDs or names, as given in the URL
 * @param {Partial<import("../../core/config").HootConfig>} [params]
 */
async function getFilteredTestNames(filters, params) {
    const runner = makeTestRunner({ ...params, id: FILTER_SCHEMA.id.parse(filters) });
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
        await prom; // crash and end the test
    });

    test("claims all jobs without shard", async () => {
        const runnerA = makeTestRunner();
        const runnerB = makeTestRunner();

        expect(await collectJobIds(runnerA, JOBS)).toEqual(["a", "b", "c"]);
        expect(await collectJobIds(runnerB, JOBS)).toEqual(["a", "b", "c"]);
    });

    test("ignores shard outside of headless mode", async () => {
        const shard = `runner-test-${Date.now()}`;
        const runnerA = makeTestRunner({ shard });
        const runnerB = makeTestRunner({ shard });

        expect(await collectJobIds(runnerA, JOBS)).toEqual(["a", "b", "c"]);
        expect(await collectJobIds(runnerB, JOBS)).toEqual(["a", "b", "c"]);
    });

    test("dry run returns the biggest suites first in a shard", async () => {
        /**
         * @param {import("../../core/runner").Runner} runner
         */
        function describeSuites(runner) {
            runner.describe("small", () => {
                runner.test("test 1", () => {});
            });
            runner.describe("big", () => {
                runner.test("test 2", () => {});
                runner.test("test 3", () => {});
            });
        }

        const runner = makeTestRunner();
        const shardRunner = makeTestRunner({ headless: true, shard: "dry-run-test" });
        const { suites } = await runner.dryRun(() => describeSuites(runner));
        const { suites: shardSuites } = await shardRunner.dryRun(() => describeSuites(shardRunner));

        expect(suites.map((suite) => suite.name)).toEqual(["small", "big"]);
        expect(shardSuites.map((suite) => suite.name)).toEqual(["big", "small"]);
    });

    test("can filter jobs by full name", async () => {
        const first = "first, with -commas & 'quotes'";
        const second = "second 👹";

        expect(await getFilteredTestNames(["@addon"])).toEqual([first, second, "third"]);
        expect(await getFilteredTestNames(["@addon/a"])).toEqual([first, second]);
        expect(await getFilteredTestNames([`@addon/a/${first}`])).toEqual([first]);
        expect(await getFilteredTestNames([`@addon/a/${second}`])).toEqual([second]);
        expect(await getFilteredTestNames(["-@addon/a"])).toEqual(["third"]);
        expect(await getFilteredTestNames(["@addon/a", `-@addon/a/${first}`])).toEqual([second]);
    });

    test("can filter jobs by a mix of IDs and full names", async () => {
        expect(
            await getFilteredTestNames([
                generateHash("@addon"),
                "-@addon/b",
                `-${generateHash("@addon/a/second 👹")}`,
            ])
        ).toEqual(["first, with -commas & 'quotes'"]);
    });

    test("resolves full names to IDs in URL filters", () => {
        const id = generateHash("@addon/a");
        const { parse } = FILTER_SCHEMA.id;

        expect(parse(["@addon/a", "-@addon/a", id, `-${id}`])).toEqual([
            id,
            `-${id}`,
            id,
            `-${id}`,
        ]);
    });

    test("rejects unknown included jobs in headless mode", async () => {
        const headless = { headless: true };

        await expect(
            getFilteredTestNames(["@addon/a", "deadbeef", "c0ffee00"], headless)
        ).rejects.toThrow(`no suite or test found for: "deadbeef", "c0ffee00"`);

        // Unknown excluded jobs are ignored
        expect(await getFilteredTestNames(["@addon/b", "-@addon/typo"], headless)).toEqual([
            "third",
        ]);
    });

    test("ignores unknown included jobs outside of headless mode", async () => {
        stepLogs("warn");

        expect(await getFilteredTestNames(["@addon/b", "deadbeef"])).toEqual(["third"]);
        expect.verifySteps([
            `Test runner did not find job "deadbeef": it has been removed from the URL`,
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
            id: FILTER_SCHEMA.id.parse(["@addon/skipped"]),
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

    test("claims each job once across runners of the same shard", async () => {
        // Shards persist in the browser profile: they must be unique
        const shard = `runner-test-${Date.now()}`;
        const runnerA = makeTestRunner({ headless: true, shard });
        const runnerB = makeTestRunner({ headless: true, shard });

        // Runners may order their jobs differently: the first one to claim wins
        const jobIds = await Promise.all([
            collectJobIds(runnerA, JOBS),
            collectJobIds(runnerB, JOBS.toReversed()),
        ]);

        expect(jobIds.flat().sort()).toEqual(["a", "b", "c"]);
    });

    test("rejects different jobs across runners of the same shard", async () => {
        const shard = `runner-test-${Date.now()}`;
        const runnerA = makeTestRunner({ headless: true, shard });
        const runnerB = makeTestRunner({ headless: true, shard });

        const claimsA = runnerA.claimJobs(JOBS);
        await claimsA.next();
        after(() => claimsA.return());

        await expect(collectJobIds(runnerB, JOBS.slice(1))).rejects.toThrow(
            `runners of shard "${shard}" have different jobs`
        );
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
