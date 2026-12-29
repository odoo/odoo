/** @odoo-module */

import { on } from "@odoo/hoot-dom";
import { proxy, signal, t, untrack } from "@odoo/owl";
import { _cleanupDOM, _defineRootNode } from "@web/../lib/hoot-dom/helpers/dom";
import { _cleanupEvents, _enableEventLogs } from "@web/../lib/hoot-dom/helpers/events";
import {
    _cleanupTime,
    _discardTimers,
    _setDefaultWaitTimeout,
    _setFrameRate,
    _setupTime,
} from "@web/../lib/hoot-dom/helpers/time";
import { exposeHelpers, isInstanceOf, isIterable } from "@web/../lib/hoot-dom/hoot_dom_utils";
import {
    CASE_EVENT_TYPES,
    Callbacks,
    HootError,
    INCLUDE_LEVEL,
    Markup,
    STORAGE,
    T_NULL,
    TestReporting,
    batch,
    ensureArray,
    ensureError,
    formatHumanReadable,
    formatTechnical,
    formatTime,
    isLabel,
    normalize,
    parseQuery,
    storageGet,
    storageSet,
    stringify,
} from "../hoot_utils";
import { cleanupAnimations } from "../mock/animation";
import { cleanupDate } from "../mock/date";
import { internalRandom } from "../mock/math";
import { T_PLATFORM, cleanupNavigator } from "../mock/navigator";
import { cleanupNetwork, throttleNetwork } from "../mock/network";
import {
    cleanupWindow,
    getViewPortHeight,
    getViewPortWidth,
    mockTouch,
    setupWindow,
} from "../mock/window";
import { EXCLUDE_PREFIX, FILTER_KEYS, getConfigValues, makeConfigManager } from "./config";
import { makeExpect } from "./expect";
import { FixtureManager } from "./fixture";
import { logger } from "./logger";
import { Suite, suiteError } from "./suite";
import { Tag, getTagSimilarities, getTags } from "./tag";
import { Test, testError } from "./test";
import { createUrlFromId, getJobFilterName } from "./url";

// Import all helpers for debug mode
import * as _hootDom from "@odoo/hoot-dom";
import * as _animation from "../mock/animation";
import * as _date from "../mock/date";
import * as _math from "../mock/math";
import * as _navigator from "../mock/navigator";
import * as _network from "../mock/network";
import * as _notification from "../mock/notification";
import * as _window from "../mock/window";

const { isPrevented, mockPreventDefault } = _window;

/**
 * @typedef {{
 *  readonly config: (config: JobConfig) => CurrentConfigurators;
 *  readonly debug: () => CurrentConfigurators;
 *  readonly multi: (count: number) => CurrentConfigurators;
 *  readonly only: () => CurrentConfigurators;
 *  readonly skip: () => CurrentConfigurators;
 *  readonly tags: (...tags: string[]) => CurrentConfigurators;
 *  readonly timeout: (ms: number) => CurrentConfigurators;
 *  readonly todo: () => CurrentConfigurators;
 * }} CurrentConfigurators
 *
 * @typedef {{
 *  count: number;
 *  message: string;
 *  name: string;
 * }} GlobalIssueReport
 *
 * @typedef {import("./config").HootConfig} HootConfig
 *
 * @typedef {Suite | Test} Job
 *
 * @typedef {import("./job").JobConfig} JobConfig
 *
 * @typedef {import("./config").SearchFilter} SearchFilter
 */

/**
 * @template T
 * @typedef {(payload: T) => MaybePromise<any>} Callback
 */

/**
 * @template {unknown[]} T
 * @typedef {import("../hoot_utils").DropFirst} DropFirst
 */

/**
 * @template T
 * @typedef {T | PromiseLike<T>} MaybePromise
 */

//-----------------------------------------------------------------------------
// Global
//-----------------------------------------------------------------------------

const {
    clearTimeout,
    console: { error: $error },
    EventTarget,
    indexedDB,
    Map,
    Math: { abs: $abs, floor: $floor },
    Number: { parseFloat: $parseFloat },
    Object: {
        assign: $assign,
        defineProperty: $defineProperty,
        entries: $entries,
        freeze: $freeze,
        keys: $keys,
        values: $values,
    },
    performance,
    Promise,
    removeEventListener,
    Set,
    setTimeout,
    window,
} = globalThis;
/** @type {Performance["now"]} */
const $now = performance.now.bind(performance);

//-----------------------------------------------------------------------------
// Types
//-----------------------------------------------------------------------------

const T_PRESET = t.object({
    icon: t.string().optional(),
    label: t.string(),
    platform: T_PLATFORM.optional(),
    size: t.tuple([t.number(), t.number()]).optional(),
    tags: t.array(t.string()).optional(),
    touch: t.boolean().optional(),
});

//-----------------------------------------------------------------------------
// Internal
//-----------------------------------------------------------------------------

/**
 * Jobs are kept until the end of the run: finished ones share a single aborted
 * controller instead of keeping their own.
 *
 * @param {Job} job
 */
function abortJob(job) {
    job._controller?.abort();
    job._controller = abortedController;
}

/**
 * Claims the next index of the jobs shared by the given shard, and returns it
 * along with the shared job IDs if `jobIds` are given. The first runner to
 * claim an index stores its own job IDs as the shared ones. IndexedDB serializes
 * concurrent read-write transactions on a same store, even across processes.
 *
 * @param {IDBDatabase} db
 * @param {string} shard
 * @param {string[] | null} jobIds
 * @returns {Promise<[number, string[] | null]>}
 */
function claimShardIndex(db, shard, jobIds) {
    /** @type {PromiseWithResolvers<[number, string[] | null]>} */
    const { promise, reject, resolve } = Promise.withResolvers();
    const transaction = db.transaction("shards", "readwrite");
    const store = transaction.objectStore("shards");
    const indexRequest = store.get(shard);
    indexRequest.onsuccess = () => store.put((indexRequest.result || 0) + 1, shard);
    let jobIdsRequest = null;
    if (jobIds) {
        const jobIdsKey = `${shard}:jobs`;
        jobIdsRequest = store.get(jobIdsKey);
        jobIdsRequest.onsuccess = () => {
            if (!jobIdsRequest.result) {
                store.put(jobIds, jobIdsKey);
            }
        };
    }
    transaction.oncomplete = () =>
        resolve([indexRequest.result || 0, jobIdsRequest && (jobIdsRequest.result || jobIds)]);
    transaction.onabort = () => reject(transaction.error);
    return promise;
}

/**
 * @param {Job[]} jobs
 */
function filterReady(jobs) {
    return jobs.filter((job) => {
        if (job instanceof Suite) {
            job.setCurrentJobs(filterReady(job.currentJobs));
            return job.currentJobs.length;
        }
        return job.run;
    });
}

/**
 * @param {Record<string, number>} values
 */
function formatIncludes(values) {
    return $entries(values)
        .filter(([, value]) => $abs(value) === INCLUDE_LEVEL.url)
        .map(([id, value]) => (value >= 0 ? id : `${EXCLUDE_PREFIX}${id}`));
}

/**
 * @param {import("./expect").Assertion[]} assertions
 */
function formatAssertions(assertions) {
    const lines = [];
    for (const { additionalMessage, failedDetails, label, message, number } of assertions) {
        const formattedMessage = message.map((part) => (isLabel(part) ? part[0] : String(part)));
        if (additionalMessage) {
            formattedMessage.push(`(${additionalMessage})`);
        }
        lines.push(`\n${number}. [${label}] ${formattedMessage.join(" ")}`);
        if (failedDetails) {
            for (const detail of failedDetails) {
                if (Markup.isMarkup(detail, "group")) {
                    lines.push(
                        `${number}.${detail.groupIndex}. (${formatHumanReadable(detail.content)})`
                    );
                    continue;
                }
                let [key, value] = detail;
                if (Markup.isMarkup(key)) {
                    key = key.content;
                }
                if (Markup.isMarkup(value)) {
                    if (value.type === "technical") {
                        continue;
                    }
                    value = value.content;
                }
                lines.push(`> ${key} ${formatTechnical(value)}`);
            }
        }
    }
    return lines;
}

/**
 * Opens the database holding the state of shards, shared with all same-origin
 * pages.
 *
 * @returns {Promise<IDBDatabase>}
 */
function openShardDatabase() {
    /** @type {PromiseWithResolvers<IDBDatabase>} */
    const { promise, reject, resolve } = Promise.withResolvers();
    const openRequest = indexedDB.open("hoot_shards");
    openRequest.onerror = () => reject(openRequest.error);
    openRequest.onupgradeneeded = () => openRequest.result.createObjectStore("shards");
    openRequest.onsuccess = () => resolve(openRequest.result);
    return promise;
}

/**
 * Sorts the given suites by descending amount of the given tests they contain.
 *
 * @param {Suite[]} suites
 * @param {Test[]} tests
 */
function sortByTestCount(suites, tests) {
    /** @type {Map<Suite, number>} */
    const testCounts = new Map(suites.map((suite) => [suite, 0]));
    for (const test of tests) {
        for (const job of test.path) {
            if (testCounts.has(job)) {
                testCounts.set(job, testCounts.get(job) + 1);
            }
        }
    }
    suites.sort((a, b) => testCounts.get(b) - testCounts.get(a));
}

/**
 * @param {Test} test
 * @param {boolean} shouldSuppress
 */
function handleConsoleIssues(test, shouldSuppress) {
    if (shouldSuppress && test.config.todo) {
        return logger.setIssueLevel("suppressed");
    } else {
        const cleanups = [];
        if (isInstanceOf(globalThis.console, EventTarget)) {
            cleanups.push(
                on(globalThis.console, "error", () => untrack(() => test.logs.error++)),
                on(globalThis.console, "warn", () => untrack(() => test.logs.warn++))
            );
        }

        return function offConsoleEvents() {
            while (cleanups.length) {
                cleanups.pop()();
            }
        };
    }
}

/**
 * First step to be applied on a job. Typically: resets the abort controller if
 * it has already been aborted (= the job is run again), and call the "before"
 * callback of each job tag.
 *
 * The controller is otherwise kept as-is, as it may have been acquired while
 * defining the job (e.g. listeners added by modules loaded in a suite).
 *
 * @param {Job} job
 */
function jobFirstBeforeStep(job) {
    if (job._controller?.signal.aborted) {
        job._controller = null;
    }
    for (const tag of job.tags) {
        tag.before?.(job);
    }
}

/**
 * Last step to be applied on a job. Typically: call the "after" callback of
 * each job tag.
 *
 * @param {Job} job
 */
function jobLastAfterStep(job) {
    for (const tag of job.tags) {
        tag.after?.(job);
    }
}

/**
 * @template T
 * @param {T[]} array
 */
function shuffle(array) {
    const copy = [...array];
    let randIndex;
    for (let i = 0; i < copy.length; i++) {
        randIndex = $floor(internalRandom() * copy.length);
        [copy[i], copy[randIndex]] = [copy[randIndex], copy[i]];
    }
    return copy;
}

/**
 * @param {Event} ev
 */
function warnUserEvent(ev) {
    if (!ev.isTrusted) {
        return;
    }

    logger.global.warn(
        `User event detected: "${ev.type}"\n\n`,
        `This kind of interaction can interfere with the current test and should be avoided.`
    );

    removeEventListener(ev.type, warnUserEvent);
}

const WARNINGS = {
    viewport: "Viewport size does not match the expected size for the current preset",
    tagNames:
        "The following tag names are very similar to each other and may be confusing for other developers:",
};
const RESIZE_OBSERVER_MESSAGE = "ResizeObserver loop completed with undelivered notifications";
/**
 * Share of a test's timeout given by default to DOM waits ('waitUntil' and
 * derived helpers), so that a failing wait is reported before the test itself
 * times out.
 */
const WAIT_TIMEOUT_RATIO = 2 / 3;
const abortedController = new AbortController();
abortedController.abort();
const handledErrors = new WeakSet();
/** @type {string | null} */
let lastPresetWarn = null;

//-----------------------------------------------------------------------------
// Exports
//-----------------------------------------------------------------------------

export class Runner {
    static URL_SPEC = 1;
    static TAG_SPEC = 2;
    static PRESET_SPEC = 3;

    // Properties
    aborted = false;
    currentTest = signal(null, { type: t.or([t.instanceOf(Test), T_NULL]) });
    /** @type {boolean | Test | Suite} */
    debug = false;
    dry = false;
    /** @type {ReturnType<typeof makeExpect>[0]} */
    expect;
    /** @type {ReturnType<typeof makeExpect>[1]} */
    expectHooks;
    /** List of IDs of tests that have failed (previously AND during this run) */
    failedIds = signal.Set(new Set(storageGet(STORAGE.failed)), { type: t.string() });
    /** List of suites that will be run (only available after {@link Runner.start}) */
    filteredSuites = signal.Array([], { type: t.instanceOf(Suite) });
    /** List of tests that will be run (only available after {@link Runner.start}) */
    filteredTests = signal.Array([], { type: t.instanceOf(Test) });
    /** List of tests that have been run */
    finishedTests = signal.Set(new Set(), { type: t.instanceOf(Test) });
    fixture = new FixtureManager(this);
    /**
     * @type {Record<string, GlobalIssueReport>}
     */
    globalErrors = {};
    /**
     * @type {Record<string, GlobalIssueReport>}
     */
    globalWarnings = {};
    headless = false;
    /**
     * Dictionnary containing whether a job is included or excluded from the
     * current run. Values are numbers defining priority:
     *  - 0: inherits inclusion status from parent object
     *  - +1/-1: included/excluded by URL
     *  - +2/-2: included/excluded by explicit test tag (readonly)
     *  - +3/-3: included/excluded by preset (readonly)
     * @type {Record<"id" | "tag", Record<string, number>>}
     */
    includeSpecs = {
        id: {},
        tag: {},
    };
    presets = signal.Map(new Map([["", { label: "No preset" }]]), {
        keyType: t.string(),
        valueType: T_PRESET,
    });
    reporting = new TestReporting();
    /** @type {Suite[]} */
    rootSuites = signal.Array([], { type: t.instanceOf(Suite) });
    /**
     * Pool of jobs shared with other runners: only used in headless mode, as
     * the jobs claimed by other runners are not run, and hence not shown in the
     * UI of this one.
     */
    shard = "";
    /** @type {Map<string, Suite>} */
    suites = new Map();
    /** @type {Suite[]} */
    suiteStack = [];
    status = signal("ready", { type: t.selection(["ready", "running", "done"]) });
    /** @type {Map<string, Tag>} */
    tags = new Map();
    /** @type {Map<string, Test>} */
    tests = new Map();
    /** @type {import("../hoot_utils").QueryPart[]} */
    queryExclude = [];
    /** @type {import("../hoot_utils").QueryPart[]} */
    queryInclude = [];
    totalTime = "n/a";

    /**
     * @type {boolean}
     */
    get hasFilter() {
        for (const includeValues of $values(this.includeSpecs)) {
            if ($keys(includeValues).length > 0) {
                return true;
            }
        }
        return false;
    }

    /**
     * @type {boolean}
     */
    get hasRemovableFilter() {
        return this._removableFilterCount > 0;
    }

    // Private properties

    /**
     * @private
     */
    _callbacks = new Callbacks();
    /**
     * @private
     * @type {Job[]}
     */
    _currentJobs = [];
    /**
     * @private
     */
    _failed = 0;
    /**
     * @private
     */
    _includeFilterCount = 0;
    /**
     * @private
     * @type {(() => MaybePromise<void>)[]}
     */
    _missedCallbacks = [];
    /**
     * @private
     */
    _populateState = false;
    /**
     * @private
     */
    _prepared = false;
    /**
     * @private
     * @type {() => void}
     */
    _pushPendingTest = () => {};
    /**
     * @private
     * @type {(test: Test) => void}
     */
    _pushTest = () => {};
    /**
     * @private
     */
    _removableFilterCount = 0;
    /**
     * @private
     */
    _started = false;
    /**
     * @private
     */
    _startTime = 0;
    /**
     * @private
     * @type {null | (value?: any) => any}
     */
    _resolveCurrent = null;

    /**
     * @param {Partial<HootConfig>} urlParams
     */
    constructor(urlParams) {
        /** @type {ReturnType<makeConfigManager>} */
        this.config = makeConfigManager(urlParams);

        // Main test methods
        this.describe = this._addConfigurators(this.addSuite, () => this.suiteStack.at(-1));
        this.test = this._addConfigurators(this.addTest, false);

        // Headless cannot be configured while running since it retains much less
        // information/state that cannot be retrieved after construction.
        this.headless = this.config.headless();
        if (this.headless) {
            this.shard = this.config.shard();
        } else {
            this.globalErrors = proxy(this.globalErrors);
            this.globalWarnings = proxy(this.globalWarnings);
            this.reporting = proxy(this.reporting);
            for (const [key, value] of $entries(this.includeSpecs)) {
                this.includeSpecs[key] = proxy(value);
            }

            [this._pushTest, this._pushPendingTest] = batch((test) =>
                this.finishedTests().add(test)
            );
        }

        [this.expect, this.expectHooks] = makeExpect({ headless: this.headless });

        // Debug
        this.debug = Boolean(this.config.debugTest());

        // Text filter
        if (this.config.filter()) {
            for (const queryPart of parseQuery(this.config.filter())) {
                if (queryPart.exclude) {
                    this.queryExclude.push(queryPart);
                } else {
                    this.queryInclude.push(queryPart);
                }
            }
            this._filterCount += this.queryInclude.length;
            this._includeFilterCount += this.queryInclude.length;
        }

        // Jobs (suites or tests)
        if (this.config.id()?.length) {
            this._include(this.includeSpecs.id, this.config.id(), INCLUDE_LEVEL.url);
        }

        // Tags
        if (this.config.tag()?.length) {
            this._include(this.includeSpecs.tag, this.config.tag(), INCLUDE_LEVEL.url);
        }

        if (this.config.networkDelay()) {
            const values = this.config
                .networkDelay()
                .split("-")
                .map((val) => $parseFloat(val) || 0);
            throttleNetwork(...values);
        }

        // Random seed
        if (this.config.random()) {
            internalRandom.seed = this.config.random();
        }

        this._handleError = this._handleError.bind(this);

        on(window, "error", this._handleError);
        on(window, "unhandledrejection", this._handleError);
    }

    /**
     * @param {JobConfig} config
     * @param {string | Iterable<string>} name
     * @param {(() => void) | string} fn
     */
    addSuite(config, name, fn) {
        if (!name) {
            throw new HootError(`a suite name must not be empty, got ${name}`, {
                level: "critical",
            });
        }
        const names = ensureArray(name).flatMap((n) => normalize(n).split("/").filter(Boolean));
        const [suiteName, ...otherNames] = names;
        if (names.length > 1) {
            let targetSuite;
            this.addSuite([], suiteName, () => {
                targetSuite = this.addSuite(config, otherNames, fn);
            });
            return targetSuite;
        }
        const parentSuite = this.suiteStack.at(-1);
        if (typeof fn !== "function") {
            throw suiteError(
                { name: suiteName, parent: parentSuite },
                `expected second argument to be a function and got ${String(fn)}`
            );
        }
        if (this.status() === "running") {
            throw suiteError(
                { name: suiteName, parent: parentSuite },
                `cannot add a suite after the test runner started`
            );
        }
        let suite = new Suite(parentSuite, suiteName, config);
        const originalSuite = this.suites.get(suite.id);
        if (originalSuite) {
            suite = originalSuite;
        } else {
            this.suites.set(suite.id, suite);
            if (parentSuite) {
                parentSuite.addJob(suite);
                suite.reporting = new TestReporting(parentSuite.reporting);
            } else {
                this.rootSuites().push(suite);
                suite.reporting = new TestReporting(this.reporting);
            }
            if (!this.headless) {
                suite.reporting = proxy(suite.reporting);
            }
        }

        this._applyTagModifiers(suite);
        if (suite.config.skip && this.headless) {
            // Do not register skipped jobs in headless
            return this._erase(suite, true);
        }

        this.suiteStack.push(suite);

        let error, result;
        if (!this._prepared || suite.currentJobs.length) {
            try {
                result = fn();
            } catch (err) {
                if (err instanceof HootError) {
                    throw err;
                } else {
                    error = err;
                }
            }
        }
        this.suiteStack.pop();
        if (error) {
            throw suiteError(suite, error);
        } else if (result !== undefined) {
            throw suiteError(suite, `the suite function cannot return a value`);
        }

        return suite;
    }

    /**
     * @param {JobConfig} config
     * @param {string} name
     * @param {() => void | PromiseLike<void>} fn
     */
    addTest(config, name, fn) {
        if (!name) {
            throw new HootError(`a test name must not be empty, got ${name}`, {
                level: "critical",
            });
        }
        const parentSuite = this.suiteStack.at(-1);
        if (!parentSuite) {
            throw testError({ name, parent: null }, `cannot register a test outside of a suite.`);
        }
        if (typeof fn !== "function") {
            throw testError(
                { name, parent: parentSuite },
                `expected second argument to be a function and got ${String(fn)}`
            );
        }
        if (this.status() === "running") {
            throw testError(
                { name, parent: parentSuite },
                `cannot add a test after the test runner started.`
            );
        }
        const runFn = this.dry ? null : fn;
        let test = new Test(parentSuite, name, config);
        if (!this.headless) {
            test.logs = proxy(test.logs);
        }
        const originalTest = this.tests.get(test.id);
        if (originalTest && !originalTest.isMinimized) {
            if (this.dry || originalTest.run) {
                throw testError(
                    test,
                    `a test with that name already exists in the suite ${stringify(
                        parentSuite.name
                    )}`
                );
            }
            test = originalTest;
        } else {
            if (!this.dry && this._prepared) {
                return null;
            }
            parentSuite.addJob(test);
            this.tests.set(test.id, test);
        }

        test.setRunFn(runFn);

        this._applyTagModifiers(test);
        if (test.config.skip && this.headless) {
            // Do not register skipped jobs in headless
            return this._erase(test, true);
        }

        return test;
    }

    /**
     * Registers a callback that will be executed at the end of the current test
     * entity:
     * - inside of a test: executed at the end of the *current* test, after all
     *  assertions have been completed;
     * - inside of a suite: executed at the end of the *current* suite, after all
     *  tests have been run. Note that neither "after" nor "before" callbacks will
     *  be called if the suite is empty (= no tests to run);
     * - outside of a suite: executed at the end of *every* suite
     *
     * Warning: given callbacks are called in *reversed* order (= last callback
     * first).
     *
     * @param {...Callback<Job>} callbacks
     */
    after(...callbacks) {
        const { suite, test } = this.getCurrent();
        if (test) {
            for (const callback of callbacks) {
                suite.callbacks.add("after-test", callback, true);
            }
        } else {
            const callbackRegistry = suite ? suite.callbacks : this._callbacks;
            for (const callback of callbacks) {
                callbackRegistry.add("after-suite", callback);
            }
        }
    }

    /**
     * @param {...Callback<never>} callbacks
     */
    afterAll(...callbacks) {
        for (const callback of callbacks) {
            this._callbacks.add("after-all", callback);
        }
    }

    /**
     * Registers a callback that will be executed at the end of each test in the
     * current test entity:
     * - inside of a suite: executed for all tests in the *current* suite;
     * - outside of a suite: executed for every single test accross *all* suites.
     *
     * Warning: given callbacks are called in *reversed* order (= last callback
     * first).
     *
     * @param {...Callback<Test>} callbacks
     */
    afterEach(...callbacks) {
        const { suite, test } = this.getCurrent();
        if (test) {
            throw testError(test, `cannot call hook "afterEach" inside of a test`);
        }
        const callbackRegistry = suite ? suite.callbacks : this._callbacks;
        for (const callback of callbacks) {
            callbackRegistry.add("after-test", callback);
        }
    }

    /**
     * @param {...Callback<Test>} callbacks
     */
    afterPostTest(...callbacks) {
        for (const callback of callbacks) {
            this._callbacks.add("after-post-test", callback);
        }
    }

    /**
     * Registers a callback that will be executed at the start of the current test
     * entity:
     *
     * - inside of a test: executed at the start of the *current* test, before any
     *  assertion have been completed;
     *
     * - inside of a suite: executed at the start of the *current* suite, before any
     *  test is run. Note that neither "before" nor "before" callbacks will be called
     *  if the suite is empty (= no tests to run);
     *
     * - outside of a suite: executed at the start of *every* suite
     *
     * @param {...Callback<Job>} callbacks
     */
    before(...callbacks) {
        const { suite, test } = this.getCurrent();
        if (test) {
            for (const callback of callbacks) {
                suite.callbacks.add("after-test", callback(test), true);
            }
        } else {
            const callbackRegistry = suite ? suite.callbacks : this._callbacks;
            for (const callback of callbacks) {
                callbackRegistry.add("before-suite", callback);
            }
        }
    }

    /**
     * @param {...Callback<never>} callbacks
     */
    beforeAll(...callbacks) {
        for (const callback of callbacks) {
            this._callbacks.add("before-all", callback);
        }
    }

    /**
     * Registers a callback that will be executed at the start of each test in the
     * current test entity:
     *
     * - inside of a suite: executed for all tests in the *current* suite;
     *
     * - outside of a suite: executed for every single test accross *all* suites.
     *
     * @param {...Callback<Test>} callbacks
     */
    beforeEach(...callbacks) {
        const { suite, test } = this.getCurrent();
        if (test) {
            throw testError(test, `cannot call hook "beforeEach" inside of a test`);
        }
        const callbackRegistry = suite ? suite.callbacks : this._callbacks;
        for (const callback of callbacks) {
            callbackRegistry.add("before-test", callback);
        }
    }

    checkPresetForViewPort() {
        const presetId = this.config.preset();
        const preset = this.presets().get(presetId);
        if (!preset?.size) {
            return true;
        }
        const innerWidth = getViewPortWidth();
        const innerHeight = getViewPortHeight();
        const [width, height] = preset.size;
        if (width === innerWidth && height === innerHeight) {
            lastPresetWarn = null;
            delete this.globalWarnings[WARNINGS.viewport];
        } else {
            if (lastPresetWarn !== presetId) {
                this._handleGlobalWarning(WARNINGS.viewport);
                logger.global.warn(
                    WARNINGS.viewport,
                    `\n> expected:`,
                    width,
                    "x",
                    height,
                    `\n> current:`,
                    innerWidth,
                    "x",
                    innerHeight,
                    `\n\nHint: you can use the "device toolbar" in your devtools to manually set the size of your viewport`
                );
            }
            lastPresetWarn = presetId;
            return false;
        }
        return true;
    }

    /**
     * Yields the given jobs to run. If a "shard" is used, they are shared with
     * all other runners having the same "shard": each job is only yielded by the
     * first runner claiming it, in the order of the first runner to claim one.
     *
     * @template {Job} T
     * @param {T[]} jobs
     * @returns {AsyncGenerator<T, void>}
     */
    async *claimJobs(jobs) {
        if (!this.shard) {
            yield* jobs;
            return;
        }
        const jobsById = new Map(jobs.map((job) => [job.id, job]));
        const db = await openShardDatabase();
        try {
            let [index, sharedJobIds] = await claimShardIndex(db, this.shard, [...jobsById.keys()]);
            if (
                sharedJobIds.length !== jobsById.size ||
                !sharedJobIds.every((id) => jobsById.has(id))
            ) {
                throw new HootError(`runners of shard "${this.shard}" have different jobs`, {
                    level: "critical",
                });
            }
            while (index < sharedJobIds.length) {
                yield jobsById.get(sharedJobIds[index]);
                [index] = await claimShardIndex(db, this.shard, null);
            }
        } finally {
            db.close();
        }
    }

    /**
     * @template {(previous: any, ...args: any[]) => any} T
     * @param {T} instanceGetter
     * @param {() => any} [afterCallback]
     * @returns {(...args: DropFirst<Parameters<T>>) => ReturnType<T>}
     */
    createJobScopedGetter(instanceGetter, afterCallback) {
        /**
         * @this {Runner}
         * @type {(...args: DropFirst<Parameters<T>>) => ReturnType<T>}
         */
        function getInstance(...args) {
            if (this.dry) {
                return memoized(...args);
            }

            const currentJob = this.currentTest() || this.suiteStack.at(-1) || this;
            if (!instances.has(currentJob)) {
                const parentInstance = [...instances.values()].at(-1);
                instances.set(currentJob, instanceGetter(parentInstance, ...args));

                if (canCallAfter) {
                    this.after(function instanceGetterCleanup() {
                        instances.delete(currentJob);
                        canCallAfter = false;
                        afterCallback?.();
                        canCallAfter = true;
                    });
                }
            }

            return instances.get(currentJob);
        }

        /** @type {(...args: DropFirst<Parameters<T>>) => ReturnType<T>} */
        function memoized(...args) {
            if (!memoizedCalled) {
                memoizedCalled = true;
                memoizedValue = instanceGetter(null, ...args);
            }
            return memoizedValue;
        }

        /** @type {Map<Job, Parameters<T>[0]>} */
        const instances = new Map();
        let canCallAfter = true;
        let memoizedCalled = false;
        let memoizedValue;

        this.after(() => instances.clear());

        return getInstance.bind(this);
    }

    /**
     * @param {string} key
     * @param {typeof T_PRESET} preset
     */
    definePreset(key, preset) {
        this.presets().set(key, preset);
    }

    /**
     * Registers the jobs defined in the given callback without running them, and
     * returns the ones that would be run.
     *
     * If a "shard" is used, the suites are returned biggest first: they are
     * meant to be claimed in that order by the runners sharing them, and leaving
     * the small ones for the end evens out their finishing times.
     *
     * @param {() => Promise<void>} callback
     */
    async dryRun(callback) {
        if (this.status() !== "ready") {
            throw new HootError("cannot run a dry run after the test runner started", {
                level: "global",
            });
        }
        if (this._prepared) {
            throw new HootError("cannot run a dry run: runner has already been prepared", {
                level: "global",
            });
        }

        this.dry = true;

        await callback();

        const result = this._prepareRunner();
        if (this.shard) {
            sortByTestCount(result.suites, result.tests);
        }

        this.dry = false;

        return result;
    }

    /**
     * @template {keyof Runner} T
     * @param {T} name
     * @returns {Runner[T]}
     */
    exposeRuntimeHook(name) {
        return {
            [name](...callbacks) {
                if (this.dry) {
                    return;
                }
                const last = callbacks.at(-1);
                const options = last && typeof last === "object" ? callbacks.pop() : {};
                if (!this.suiteStack.length && !options.global) {
                    throw new HootError(`cannot call "${name}" callback outside of a suite`, {
                        level: "critical",
                    });
                }
                return this[name](...callbacks);
            },
        }[name].bind(this);
    }

    /**
     * @returns {{
     *  suite: Suite | null;
     *  test: Test | null;
     * }}
     */
    getCurrent() {
        return {
            suite: this.suiteStack.at(-1) || null,
            test: this.currentTest(),
        };
    }

    /**
     * @param {SearchFilter} type
     * @param {string} id
     * @param {number} value
     */
    include(type, id, value) {
        this._include(this.includeSpecs[type], [id], value);
        this._updateConfigFromSpecs();
    }

    manualStart() {
        this._canStartDef ||= Promise.withResolvers();
        this._canStartDef.resolve(true);
    }

    /**
     * Registers callbacks that will be executed when an error occurs during the
     * execution of the test runner.
     *
     * If called within a test, the given callbacks will only be called once.
     *
     * @param {...Callback<ErrorEvent | PromiseRejectionEvent>} callbacks
     */
    onError(...callbacks) {
        const { suite, test } = this.getCurrent();
        const callbackRegistry = suite ? suite.callbacks : this._callbacks;
        for (const callback of callbacks) {
            callbackRegistry.add("error", callback, Boolean(test));
        }
    }

    /**
     * @param {Partial<Record<SearchFilter, Iterable<string>>>} specs
     */
    simplifyUrlIds(specs) {
        if (!specs) {
            return {};
        }
        const ids = {};
        let items = 0;
        if (specs.id) {
            for (const id of ensureArray(specs.id)) {
                items++;
                ids[id] = INCLUDE_LEVEL.url;
            }
        }
        if (items > 1) {
            this._simplifyIncludeSpecs(ids);
        }
        return {
            ...specs,
            id: $keys(ids),
        };
    }

    /**
     * Boot function starting all registered tests and suites.
     *
     * The returned promise is resolved after all tests (and teardowns) have been
     * executed. Its value is an object containing the list of tests and suites
     * that have been run.
     *
     * An optional "dry" option can be passed to the function to only prepare the
     * list of tests and suites that will be run, without actually running them.
     * It will then reset all tests' run functions to allow them to be registered
     * again with the actual run functions.
     *
     * @param {...Job} jobs
     */
    async start(...jobs) {
        jobs = jobs.filter(Boolean);
        if (!this._started) {
            this._started = true;
            this._prepareRunner();
            await this._setupStart();
        } else if (!jobs.length) {
            throw new HootError("cannot start test runner: runner has already started", {
                level: "global",
            });
        }

        if (this.status() === "done") {
            return false;
        }

        if (jobs.length) {
            this._currentJobs = filterReady(jobs);
        }

        if (this._canStartDef) {
            await this._canStartDef.promise;
        }

        // Setup fixture
        _defineRootNode(this.fixture.getFixture);

        if (!this.debug) {
            // Warn user events
            this.afterAll(
                on(window, "pointermove", warnUserEvent),
                on(window, "pointerdown", warnUserEvent),
                on(window, "keydown", warnUserEvent)
            );
        }

        this.status.set("running");
        this._startTime ||= $now();

        let job = this._nextJob(jobs);
        while (job && this.status() === "running") {
            const callbackChain = this._getCallbackChain(job);
            if (job instanceof Suite) {
                // Case: suite
                // -----------

                /** @type {Suite} */
                const suite = job;
                if (!suite.config.skip && suite.currentJobs.length) {
                    if (suite.currentJobIndex <= 0) {
                        // before suite code
                        this.suiteStack.push(suite);

                        jobFirstBeforeStep(suite);
                        await this._callbacks.call("before-suite", suite, this._handleError);
                        await suite.callbacks.call("before-suite", suite, this._handleError);
                    }
                    if (suite.currentJobIndex >= suite.currentJobs.length) {
                        // after suite code
                        this.suiteStack.pop();

                        await this._execAfterCallback(async () => {
                            abortJob(suite);
                            await suite.callbacks.call("after-suite", suite, this._handleError);
                            await this._callbacks.call("after-suite", suite, this._handleError);
                            jobLastAfterStep(suite);
                        });

                        logger.logSuite(suite);

                        suite.runCount++;
                        if (suite.willRunAgain()) {
                            suite.reset();
                            continue;
                        } else if (this.headless) {
                            this._erase(suite);
                        } else {
                            suite.cleanup();
                        }
                    }
                } else if (this.headless) {
                    this._erase(suite);
                } else {
                    suite.minimize();
                }
                job = this._nextJob(jobs, job);
                continue;
            }

            // Case: test
            // ----------

            /** @type {Test} */
            const test = job;
            if (test.config.skip) {
                // Skipped test
                this._pushTest(test);
                test.setRunFn(null);
                test.parent.reporting.add({ skipped: +1, tests: +1 });
                job = this._nextJob(jobs, job);
                continue;
            }

            logger.logTest(test);

            // Suppress console errors and warnings if test is in "todo" mode
            // (and not in debug).
            const restoreConsole = handleConsoleIssues(test, !this.debug);

            const timeout = $floor(test.config.timeout || this.config.timeout());
            _setDefaultWaitTimeout(timeout && !this.debug ? timeout * WAIT_TIMEOUT_RATIO : 0);

            // Before test
            this.currentTest.set(test);
            this.expectHooks.before(test);
            for (const callbackRegistry of [...callbackChain].reverse()) {
                await callbackRegistry.call("before-test", test, this._handleError);
            }

            let timeoutId = 0;

            // ! The following assignment should stay in the `start` function to
            // ! keep the smallest stack trace possible:
            // !    Runner.start() > Test.run() > Error
            const testPromise = Promise.resolve(test.run());
            const timeoutPromise = new Promise((resolve, reject) => {
                this._resolveCurrent = resolve;
                if (timeout && !this.debug) {
                    // Set timeout
                    timeoutId = setTimeout(() => {
                        const msg = `test ${stringify(
                            test.name
                        )} timed out after ${timeout} milliseconds`;
                        reject(new HootError(msg));
                    }, timeout);
                }
            }).then(() => {
                this.aborted = true;
                this.debug = false; // Remove debug mode to let the runner stop
            });

            // Run test
            await Promise.race([testPromise, timeoutPromise])
                .catch(this._handleError)
                .finally(() => {
                    // Prevent pending waits from resuming the test once it has
                    // ended, e.g. after timing out
                    _discardTimers();
                    this._resolveCurrent = null;

                    if (timeoutId) {
                        clearTimeout(timeoutId);
                    }
                });

            // After test
            const { lastResults } = test;
            await this._execAfterCallback(async () => {
                for (const callbackRegistry of callbackChain) {
                    await callbackRegistry.call("after-test", test, this._handleError);
                }
            });

            restoreConsole();

            // Log test errors and increment counters
            this.expectHooks.after(this);
            if (!lastResults.pass) {
                this._failed++;

                const failReasons = [];
                const failedAssertions = lastResults
                    .events()
                    .filter(
                        (event) => event.type & CASE_EVENT_TYPES.assertion.value && !event.pass
                    );
                if (failedAssertions.length) {
                    const s = failedAssertions.length === 1 ? "" : "s";
                    failReasons.push(
                        `\nFailed assertion${s}:`,
                        ...formatAssertions(failedAssertions)
                    );
                }
                if (lastResults.currentErrors.length) {
                    const s = lastResults.currentErrors.length === 1 ? "" : "s";
                    failReasons.push(
                        `\nError${s} during test:`,
                        ...lastResults.currentErrors.map((error) => `\n${error.message}`)
                    );
                }
                logger.global.error(
                    [`Test ${stringify(test.fullName)} failed:`, ...failReasons].join("\n")
                );

                if (!this.aborted) {
                    if (this._failed === 1) {
                        // On first failed test: reset the "failed IDs" list
                        this.failedIds().clear();
                    }
                    this.failedIds().add(test.id);
                    storageSet(STORAGE.failed, [...this.failedIds()]);
                }
            } else if (this.failedIds().has(test.id)) {
                this.failedIds().delete(test.id);
                storageSet(STORAGE.failed, [...this.failedIds()]);
            }

            await this._callbacks.call("after-post-test", test, this._handleError);

            this._pushTest(test);
            this.totalTime = formatTime($now() - this._startTime);
            test.runCount++;

            if (this.debug) {
                return new Promise(() => {});
            }
            if (this.config.bail() && this._failed >= this.config.bail()) {
                return this.stop();
            }

            if (test.willRunAgain()) {
                test.reset();
            } else if (this.headless) {
                this._erase(test);
            } else {
                test.cleanup();
            }
            if (test.runCount < (test.config.multi || 0)) {
                continue;
            }

            job = this._nextJob(jobs, job);
        }

        if (this.status() === "done") {
            return false;
        }

        this._pushPendingTest();

        if (!this.debug) {
            if (jobs.length) {
                this.status.set("ready");
            } else {
                await this.stop();
            }
        }

        return true;
    }

    async stop() {
        this._currentJobs = [];
        this.status.set("done");

        if (this._resolveCurrent) {
            this._resolveCurrent();

            // `stop` will be called again after test has been resolved.
            return false;
        }

        while (this._missedCallbacks.length) {
            await this._missedCallbacks.shift()();
        }

        await this._callbacks.call("after-all", this, logger.error);

        if (this.headless) {
            // Log root suite results in headless
            const restoreLogLevel = logger.setLogLevel("suites");
            for (const suite of this.suites.values()) {
                if (!suite.parent) {
                    logger.logSuite(suite);
                }
            }
            restoreLogLevel();
        }

        const { passed, failed, assertions } = this.reporting;
        if (failed > 0) {
            const errorMessage = ["Some tests failed: see above for details"];
            if (this.headless) {
                const ids = this.simplifyUrlIds({ id: this.failedIds() });
                const link = createUrlFromId(ids, { debug: true });
                // Tweak parameters to make debugging easier
                link.searchParams.set("debug", "assets");
                link.searchParams.delete("headless");
                link.searchParams.delete("loglevel");
                link.searchParams.delete("timeout");
                errorMessage.push(`Failed tests link: ${link.toString()}`);
            }
            // Use console.dir for this log to appear on runbot sub-builds page
            logger.logGlobal(
                `Failed ${failed} tests (${passed} passed, total time: ${this.totalTime})`
            );
            // Do not use logger to not apply the [HOOT] prefix and allow the CI
            // to stop the test run browser.
            $error(errorMessage.join("\n"));
        } else {
            // Use console.dir for this log to appear on runbot sub-builds page
            logger.logGlobal(
                `Passed ${passed} tests (${assertions} assertions, total time: ${this.totalTime})`
            );
            // This statement acts as a success code for the server to know when
            // all suites have passed.
            logger.logRun("Test suite succeeded");
        }

        logger.setIssueLevel("critical"); // Goes back to critical mode after a test run

        return false;
    }

    /**
     * Enriches the given function with test modifiers, which are:
     * - `debug`: only run in debug mode
     * - `only`: only run this test/suite
     * - `skip`: skip this test/suite
     * - `todo`: mark this test/suite as todo
     * - `tags`: add tags to this test/suite
     *
     * @template {(...args: any[]) => any} T
     * @template {false | () => Job} C
     * @param {T} fn
     * @param {C} getCurrent
     * @returns {typeof configurableFn}
     */
    _addConfigurators(fn, getCurrent) {
        /**
         * @typedef {((...args: DropFirst<Parameters<T>>) => Configurators) & Configurators} ConfigurableFunction
         *
         * @typedef {{
         *  readonly debug: ConfigurableFunction;
         *  readonly only: ConfigurableFunction;
         *  readonly skip: ConfigurableFunction;
         *  readonly todo: ConfigurableFunction;
         *  readonly config: (...configs: JobConfig[]) => Configurators;
         *  readonly current: C extends false ? never : Configurators;
         *  readonly multi: (count: number) => Configurators;
         *  readonly tags: (...tagNames: string[]) => Configurators;
         *  readonly timeout: (ms: number) => Configurators;
         * }} Configurators
         */

        // GETTER MODIFIERS

        /** @type {Configurators["current"]} */
        const current = getCurrent && (() => this._createCurrentConfigurators(getCurrent));

        /** @type {Configurators["debug"]} */
        function debug() {
            tags("debug");
            return configurableFn;
        }

        /** @type {Configurators["only"]} */
        function only() {
            tags("only");
            return configurableFn;
        }

        /** @type {Configurators["skip"]} */
        function skip() {
            tags("skip");
            return configurableFn;
        }

        /** @type {Configurators["todo"]} */
        function todo() {
            tags("todo");
            return configurableFn;
        }

        // FUNCTION MODIFIERS

        /**
         * Modifies the current test/suite configuration.
         *
         * - `timeout`: sets the timeout for the current test/suite;
         * - `multi`: sets the number of times the current test/suite will be run.
         *
         * @type {Configurators["config"]}
         * @example
         *  // Will timeout each of its tests after 10 seconds
         *  describe.config({ timeout: 10_000 });
         *  describe("Expensive tests", () => { ... });
         * @example
         *  // Will be run 100 times
         *  test.config({ multi: 100 });
         *  test("non-deterministic test", async () => { ... });
         */
        function config(...configs) {
            $assign(currentConfig, ...configs);
            return configurators;
        }

        /** @type {Configurators["multi"]} */
        function multi(count) {
            currentConfig.multi = count;
            return configurators;
        }

        /**
         * Adds tags to the current test/suite.
         *
         * Tags can be a string, a list of strings, or a spread of strings.
         *
         * @type {Configurators["tags"]}
         * @example
         *  // Will be tagged with "desktop" and "ui"
         *  test.tags("desktop", "ui");
         *  test("my test", () => { ... });
         * @example
         *  test.tags("mobile");
         *  test("my mobile test", () => { ... });
         */
        function tags(...tagNames) {
            currentConfig.tags.push(...getTags(tagNames));
            return configurators;
        }

        /** @type {Configurators["timeout"]} */
        function timeout(ms) {
            currentConfig.timeout = ms;
            return configurators;
        }

        /** @type {ConfigurableFunction} */
        function configurableFn(...args) {
            const jobConfig = { ...currentConfig };
            currentConfig = { tags: [] };
            return boundFn(jobConfig, ...args);
        }

        const boundFn = fn.bind(this);

        const configuratorGetters = { debug, only, skip, todo };
        const configuratorMethods = { config, multi, tags, timeout };
        if (current) {
            configuratorGetters.current = current;
        }
        /** @type {Configurators} */
        const configurators = { ...configuratorGetters, ...configuratorMethods };

        for (const [key, getter] of $entries(configuratorGetters)) {
            $defineProperty(configurableFn, key, { get: getter });
        }
        for (const [key, getter] of $entries(configuratorMethods)) {
            $defineProperty(configurableFn, key, { value: getter });
        }

        /** @type {{ tags: Tag[], [key: string]: any }} */
        let currentConfig = { tags: [] };
        return configurableFn;
    }

    /**
     * @param {Job} job
     */
    _applyTagModifiers(job) {
        let shouldSkip = false;
        let [ignoreSkip] = this._getExplicitIncludeStatus(job);
        for (const tag of job.tags) {
            this.tags.set(tag.id, tag);
            switch (tag.name) {
                case Tag.DEBUG:
                    if (typeof this.debug !== "boolean" && this.debug !== job) {
                        throw new HootError(
                            `cannot set multiple tests or suites as "debug" at the same time`,
                            { level: "critical" }
                        );
                    }
                    this.debug = job;
                // Falls through
                case Tag.ONLY:
                    if (!this.dry) {
                        logger.global.warn(
                            `${stringify(job.fullName)} is marked as ${stringify(
                                tag.name
                            )}. This is not suitable for CI`
                        );
                    }
                    this._include(this.includeSpecs.id, [job.id], INCLUDE_LEVEL.tag);
                    ignoreSkip = true;
                    break;
                case Tag.SKIP:
                    shouldSkip = true;
                    break;
                case Tag.TODO:
                    job.config.todo = true;
                    break;
            }
        }

        if (shouldSkip) {
            if (ignoreSkip) {
                logger.global.warn(
                    `${stringify(
                        job.fullName
                    )} is marked as skipped but explicitly included: "skip" modifier has been ignored`
                );
            } else {
                job.config.skip = true;
            }
        }
    }

    /**
     * @param {() => Job} getCurrent
     */
    _createCurrentConfigurators(getCurrent) {
        /**
         * @param {JobConfig} config
         */
        function configureCurrent(config) {
            getCurrent().configure(config);

            return currentConfigurators;
        }

        /**
         * @param {...string} tagNames
         */
        const addTagsToCurrent = (...tagNames) => {
            const current = getCurrent();
            current.configure({ tags: getTags(tagNames) });
            this._applyTagModifiers(current);

            return currentConfigurators;
        };

        /** @type {CurrentConfigurators} */
        const currentConfigurators = $freeze({
            config: configureCurrent,
            debug: () => addTagsToCurrent("debug"),
            multi: (count) => configureCurrent({ multi: count }),
            only: () => addTagsToCurrent("only"),
            skip: () => addTagsToCurrent("skip"),
            tags: addTagsToCurrent,
            timeout: (ms) => configureCurrent({ timeout: ms }),
            todo: () => addTagsToCurrent("todo"),
        });

        return currentConfigurators;
    }

    /**
     * @param {Job} job
     * @param {boolean} [canEraseParent]
     */
    _erase(job, canEraseParent = false) {
        if (job instanceof Suite) {
            if (!job.reporting.failed) {
                this.suites.delete(job.id);
            }
        } else {
            if (job.results().every((result) => result.pass)) {
                this.tests.delete(job.id);
            }
        }
        job.minimize();
        if (canEraseParent && job.parent) {
            const jobIndex = job.parent.jobs.indexOf(job);
            if (jobIndex >= 0) {
                job.parent.jobs.splice(jobIndex, 1);
            }
            // Suites in the stack may still register other jobs
            if (!job.parent.jobs.length && !this.suiteStack.includes(job.parent)) {
                this._erase(job.parent);
            }
        }
        return job;
    }

    /**
     * Executes a given callback when not in debug mode.
     * @param {() => Promise<void>} callback
     */
    async _execAfterCallback(callback) {
        if (this.debug) {
            this._missedCallbacks.push(callback);
        } else {
            await callback();
        }
    }

    /**
     * @param {Job} job
     * @returns {Callbacks[]}
     */
    _getCallbackChain(job) {
        const chain = [];
        while (job) {
            if (job instanceof Suite) {
                chain.push(job.callbacks);
            }
            job = job.parent;
        }
        chain.push(this._callbacks);
        return chain;
    }

    /**
     * @param {Job} job
     */
    _getExplicitIncludeStatus(job) {
        const explicitInclude = this.includeSpecs.id[job.id] || 0;
        return [explicitInclude > 0, explicitInclude < 0];
    }

    /**
     * @param {Record<string, number>} values
     * @param {Iterable<string>} ids
     * @param {number} includeLevel
     * @param {boolean} [noIncrement]
     */
    _include(values, ids, includeLevel, noIncrement = false) {
        const isRemovable = $abs(includeLevel) === INCLUDE_LEVEL.url;
        const shouldInclude = !!includeLevel;
        let applied = 0;
        for (const id of ids) {
            let idLevel = includeLevel;
            let nId = normalize(id.toLowerCase());
            if (nId.startsWith(EXCLUDE_PREFIX)) {
                nId = nId.slice(EXCLUDE_PREFIX.length);
                if (idLevel > 0) {
                    idLevel *= -1;
                }
            }
            const previousValue = values[nId] || 0;
            const wasRemovable = $abs(previousValue) === INCLUDE_LEVEL.url;
            if (wasRemovable) {
                applied++;
            }
            if (shouldInclude) {
                if (previousValue === idLevel) {
                    continue;
                }
                values[nId] = idLevel;
                if (noIncrement) {
                    continue;
                }
                if (previousValue <= 0 && idLevel > 0) {
                    this._includeFilterCount++;
                } else if (previousValue > 0 && idLevel <= 0) {
                    this._includeFilterCount--;
                }
                if (!wasRemovable && isRemovable) {
                    this._removableFilterCount++;
                } else if (wasRemovable && !isRemovable) {
                    this._removableFilterCount--;
                }
            } else {
                delete values[nId];
                if (noIncrement) {
                    continue;
                }
                if (previousValue > 0) {
                    this._includeFilterCount--;
                }
                if (wasRemovable) {
                    this._removableFilterCount--;
                }
            }
        }
        return applied;
    }

    /**
     * @param {Job} job
     * @returns {boolean | null}
     */
    _isImplicitlyExcluded(job) {
        // By tag name
        for (const [tagName, status] of $entries(this.includeSpecs.tag)) {
            if (status < 0 && job.tags.some((tag) => tag.name === tagName)) {
                return true;
            }
        }

        // By text filter
        if (this.queryExclude.length && this.queryExclude.some((qp) => qp.matchValue(job.key))) {
            return true;
        }

        return false;
    }

    /**
     * @param {Job} job
     * @returns {boolean | null}
     */
    _isImplicitlyIncluded(job) {
        // By tag name
        for (const [tagName, status] of $entries(this.includeSpecs.tag)) {
            if (status > 0 && job.tags.some((tag) => tag.name === tagName)) {
                return true;
            }
        }

        // By text filter
        if (this.queryInclude.length && this.queryInclude.every((qp) => qp.matchValue(job.key))) {
            return true;
        }

        return false;
    }

    /**
     * @param {Job[]} jobs
     * @param {Job} [job]
     */
    _nextJob(jobs, job) {
        this.currentTest.set(null);
        if (job) {
            const sibling = job.currentJobs?.[job.currentJobIndex++];
            if (sibling) {
                return sibling;
            }
            const parent = job.parent;
            if (parent && (!jobs.length || jobs.some((j) => parent.path.includes(j)))) {
                return parent;
            }
        }
        const index = this._currentJobs.findIndex(Boolean);
        if (index >= 0) {
            return this._currentJobs.splice(index, 1)[0];
        }
        return null;
    }

    /**
     * @param {Job[]} jobs
     * @param {boolean} [implicitInclude] fallback include value for sub-jobs
     * @returns {Job[]}
     */
    _prepareJobs(jobs, implicitInclude = !this._includeFilterCount) {
        if (typeof this.debug !== "boolean") {
            // Special case: test (or suite with 1 test) with "debug" tag
            let debugTest = this.debug;
            while (debugTest instanceof Suite) {
                if (debugTest.jobs.length > 1) {
                    logger.global.warn(
                        `debugging a suite with ${debugTest.jobs.length} jobs: only the first one will be run`
                    );
                }
                debugTest = debugTest.jobs[0];
            }

            if (this._populateState) {
                this.filteredTests().push(debugTest);
            }

            const jobs = debugTest.path;
            for (let i = 0; i < jobs.length - 1; i++) {
                const suite = jobs[i];
                suite.setCurrentJobs([jobs[i + 1]]);
                if (this._populateState) {
                    this.filteredSuites().push(suite);
                }
            }
            return [jobs[0]];
        }

        const filteredJobs = jobs.filter((job) => {
            // Priority 1: explicit include or exclude (URL or special tag)
            const [explicitInclude, explicitExclude] = this._getExplicitIncludeStatus(job);
            if (explicitExclude) {
                return false;
            }

            // Priority 2: implicit exclude
            if (!explicitInclude && this._isImplicitlyExcluded(job)) {
                return false;
            }

            // Priority 3: implicit include
            let included = explicitInclude || implicitInclude || this._isImplicitlyIncluded(job);
            if (job instanceof Suite) {
                // For suites: included if at least 1 included job
                job.setCurrentJobs(this._prepareJobs(job.jobs, included));
                included = Boolean(job.currentJobs.length);

                if (included && this._populateState) {
                    this.filteredSuites().push(job);
                }
            } else if (included && this._populateState) {
                this.filteredTests().push(job);
            }
            return included;
        });

        switch (this.config.order()) {
            case "fifo": {
                return filteredJobs;
            }
            case "lifo": {
                return filteredJobs.reverse();
            }
            case "random": {
                return shuffle(filteredJobs);
            }
        }
    }

    _prepareRunner() {
        if (this._prepared) {
            return {};
        }
        this._prepared = true;

        const presetId = this.config.preset();
        if (presetId) {
            const preset = this.presets().get(presetId);
            if (!preset) {
                throw new HootError(`unknown preset: "${presetId}"`, {
                    level: "critical",
                });
            }
            if (preset.tags?.length) {
                this._include(this.includeSpecs.tag, preset.tags, INCLUDE_LEVEL.preset);
            }
            if (typeof preset.touch === "boolean") {
                this.beforeEach(() => mockTouch(preset.touch));
            }
            this.checkPresetForViewPort();
        }

        // Cleanup invalid IDs and tags from URL
        const hasChanged = this._simplifyIncludeSpecs(this.includeSpecs.id);
        if (hasChanged) {
            this._updateConfigFromSpecs();
        }

        // Cleanup invalid tests from storage
        const failedIds = [...this.failedIds()];
        const existingFailed = failedIds.filter((id) => this.tests.has(id));
        if (existingFailed.length !== failedIds.length) {
            this.failedIds.set(new Set(existingFailed));
            storageSet(STORAGE.failed, existingFailed);
        }

        // Check tags similarities
        const similarities = getTagSimilarities();
        if (similarities.length) {
            this._handleGlobalWarning(
                WARNINGS.tagNames + similarities.map((s) => `\n- ${s.map(stringify).join(" / ")}`)
            );
            logger.global.warn(WARNINGS.tagNames, similarities);
        }

        this._populateState = true;
        this._currentJobs = this._prepareJobs(this.rootSuites());
        this._populateState = false;

        if (!this.filteredTests().length) {
            logger.logGlobal(`no tests to run`);
        }

        const includedSuites = new Set(this.filteredSuites());
        const includedTests = new Set(this.filteredTests());

        // Report jobs explicitly included by the URL but excluded from the run
        const excludedNames = $entries(this.includeSpecs.id)
            .filter(([, value]) => value === INCLUDE_LEVEL.url)
            .map(([id]) => this.suites.get(id) || this.tests.get(id))
            .filter((job) => !includedSuites.has(job) && !includedTests.has(job))
            .map((job) => stringify(job.fullName));
        if (excludedNames.length) {
            // Not a warning in headless: the server includes whole addons, some of
            // which do not have tests for the current preset
            const log = this.headless ? logger.logGlobal : logger.warn;
            log(
                `Included but not run because of other filters or tags: ${excludedNames.join(", ")}`
            );
        }

        // Reduce non-included suites & tests info to a minimum
        for (const suite of this.suites.values()) {
            if (!includedSuites.has(suite)) {
                if (this.headless) {
                    this._erase(suite, true);
                } else {
                    suite.minimize();
                }
            }
        }
        for (const test of this.tests.values()) {
            if (!includedTests.has(test)) {
                if (this.headless) {
                    this._erase(test, true);
                } else {
                    test.minimize();
                }
            }
        }

        if (this.headless) {
            this.rootSuites().length = 0;
            this.filteredSuites().length = 0;
            this.filteredTests().length = 0;
        }

        // Register default hooks
        this.beforeEach(jobFirstBeforeStep, this.fixture.setup, setupWindow, _setupTime);
        this.afterEach(
            jobLastAfterStep,
            this.fixture.cleanup,
            cleanupAnimations,
            cleanupWindow,
            cleanupNetwork,
            cleanupNavigator,
            _cleanupEvents,
            _cleanupDOM,
            cleanupDate,
            _cleanupTime,
            abortJob
        );

        return {
            suites: [...includedSuites],
            tests: [...includedTests],
        };
    }

    /**
     * @param {Error | ErrorEvent | PromiseRejectionEvent} ev
     */
    _handleError(ev) {
        if (this.config.notrycatch()) {
            return;
        }
        const error = ensureError(ev);
        if (isInstanceOf(ev, Event)) {
            // Ignore abort errors
            if (ev.type === "unhandledrejection" && error.name === "AbortError") {
                return ev.preventDefault();
            }
        } else {
            ev = new ErrorEvent("error", { error });
        }
        if (handledErrors.has(error)) {
            // Already handled
            return ev.preventDefault();
        }
        handledErrors.add(error);

        mockPreventDefault(ev);

        if (error.message.includes(RESIZE_OBSERVER_MESSAGE)) {
            // Stop event
            ev.stopImmediatePropagation();
            if (ev.bubbles) {
                ev.stopPropagation();
            }
            return ev.preventDefault();
        }

        if (this.currentTest()) {
            // Handle the error in the current test
            const handled = this._handleErrorInTest(ev, error);
            if (handled) {
                if (!(error instanceof HootError)) {
                    ev.preventDefault();
                }
                return;
            }
        } else {
            this._handleGlobalError(ev, error);
        }

        // Prevent error event
        ev.preventDefault();

        // Log error
        if (error.level) {
            const restoreLogger = logger.setIssueLevel(error.level);
            // Stringify global errors to avoid logging whole tracebacks on CI
            logger.error(error.level === "global" ? String(error) : error);
            restoreLogger();
        } else {
            logger.error(error);
        }
    }

    /**
     * @param {ErrorEvent | PromiseRejectionEvent} ev
     * @param {Error} error
     */
    _handleErrorInTest(ev, error) {
        for (const callbackRegistry of this._getCallbackChain(this.currentTest())) {
            callbackRegistry.callSync("error", ev, logger.error);
            if (isPrevented(ev)) {
                // Prevented in tests
                return true;
            }
        }

        return this.expectHooks.error(error);
    }

    /**
     * @param {ErrorEvent | PromiseRejectionEvent} ev
     * @param {Error} error
     */
    _handleGlobalError(ev, error) {
        const key = String(error);
        if (this.globalErrors[key]) {
            this.globalErrors[key].count++;
        } else {
            this.globalErrors[key] = {
                count: 1,
                message: error.message,
                name: error.constructor.name || error.name,
            };
        }
        return false;
    }

    /**
     * @param {string} message
     */
    _handleGlobalWarning(message) {
        const key = message;
        if (this.globalWarnings[key]) {
            this.globalWarnings[key].count++;
        } else {
            this.globalWarnings[key] = {
                count: 1,
                message,
                name: this.config.fun() ? "warming" : "warning",
            };
        }
        return false;
    }

    async _setupStart() {
        if (this.config.manual()) {
            this._canStartDef ||= Promise.withResolvers();
        }

        // Config log
        const table = getConfigValues(this.config);
        for (const key of FILTER_KEYS) {
            if (isIterable(table[key])) {
                table[key] = `[${[...table[key]].join(", ")}]`;
            }
        }
        logger.group("Configuration (click to expand)", () => {
            logger.table(table);
        });
        logger.logRun("Starting test suites");
        logger.setIssueLevel("trace");

        // Adjust debug mode if more or less than 1 test will be run
        if (this.debug) {
            const activeSingleTests = this.filteredTests().filter(
                (test) => !test.config.skip && !test.config.multi
            );
            if (activeSingleTests.length !== 1) {
                logger.global.warn(
                    `Disabling debug mode: ${activeSingleTests.length} tests will be run`
                );
                this.config.debugTest.set(false);
                this.debug = false;
            } else {
                const nameSpace = exposeHelpers(
                    _hootDom,
                    _animation,
                    _date,
                    _math,
                    _navigator,
                    _network,
                    _notification,
                    _window,
                    {
                        __debug__: this,
                        getFixture: this.fixture.getFixture,
                    }
                );
                logger.setLogLevel("debug");
                logger.logDebug(
                    `Debug mode is active: Hoot helpers available from \`window.${nameSpace}\``
                );
            }
        }

        _enableEventLogs(logger.canLog("debug"));
        _setFrameRate(this.config.fps());

        await this._callbacks.call("before-all", this, logger.error);
    }

    /**
     * @param {Runner["includeSpecs"]["id"]} idSpecs
     */
    _simplifyIncludeSpecs(idSpecs) {
        let hasChanged = false;
        let remaining = $keys(idSpecs);
        /** @type {string[]} */
        const unknownNames = [];
        while (remaining.length) {
            const id = remaining.shift();
            const value = idSpecs[id];
            if ($abs(value) !== INCLUDE_LEVEL.url) {
                continue;
            }
            const item = this.suites.get(id) || this.tests.get(id);
            if (!item) {
                const couldRemove = this._include(idSpecs, [id], 0);
                if (value > 0) {
                    // Only report not-found *included* jobs
                    const name = stringify(getJobFilterName(id));
                    if (this.headless) {
                        unknownNames.push(name);
                    } else {
                        const consequence = couldRemove
                            ? "removed from the URL"
                            : "ignored from the current run";
                        logger.warn(
                            `Test runner did not find job ${name}: it has been ${consequence}`
                        );
                    }
                }
                hasChanged = true;
            }
            if (!item?.parent || item.parent.jobs.length < 1) {
                // No parent or no need to simplify
                continue;
            }
            const siblingIds = item.parent.jobs.map((job) => job.id);
            if (siblingIds.every((siblingId) => idSpecs[siblingId] === INCLUDE_LEVEL.url)) {
                remaining = remaining.filter((id) => !siblingIds.includes(id));
                this._include(idSpecs, [item.parent.id], INCLUDE_LEVEL.url, true);
                this._include(idSpecs, siblingIds, 0, true);
                hasChanged = true;
            }
        }
        if (unknownNames.length) {
            // Ignoring them could result in running all tests, if there are no
            // other filters
            throw new HootError(`no suite or test found for: ${unknownNames.join(", ")}`, {
                level: "critical",
            });
        }
        return hasChanged;
    }

    _updateConfigFromSpecs() {
        for (const type of FILTER_KEYS) {
            if (type === "filter") {
                continue;
            }
            this.config[type].set(formatIncludes(this.includeSpecs[type]));
        }
    }
}
