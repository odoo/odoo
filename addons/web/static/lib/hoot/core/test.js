/** @odoo-module */

import { markup, reactive } from "@odoo/owl";
import { HootError, stringify } from "../hoot_utils";
import { Job } from "./job";
import { Tag } from "./tag";

/**
 * @template T
 * @typedef {T | PromiseLike<T>} MaybePromise
 */

//-----------------------------------------------------------------------------
// Global
//-----------------------------------------------------------------------------

const {
    Object: { freeze: $freeze },
} = globalThis;

//-----------------------------------------------------------------------------
// Internal
//-----------------------------------------------------------------------------

/**
 * Amount of failed runs of a same test for which all details are kept.
 */
const MAX_DETAILED_FAILURES = 10;
const SHARED_LOGS = $freeze({});
const SHARED_RESULTS = $freeze([]);

//-----------------------------------------------------------------------------
// Exports
//-----------------------------------------------------------------------------

/**
 * @param {Pick<Test, "name" | "parent">} test
 * @returns {HootError}
 */
export function testError({ name, parent }, ...message) {
    const parentString = parent ? ` (in suite ${stringify(parent.name)})` : "";
    return new HootError(
        `error while registering test ${stringify(name)}${parentString}: ${message.join("\n")}`,
        { level: "critical" }
    );
}

export class Test extends Job {
    static SKIPPED = 0;
    static PASSED = 1;
    static FAILED = 2;
    static ABORTED = 3;

    detailedFailures = 0;
    /** @type {() => MaybePromise<void> | null} */
    fn = null;
    formatted = false;
    logs = reactive({
        error: 0,
        warn: 0,
    });
    /** @type {import("./expect").CaseResult[]} */
    results = reactive([]);
    /** @type {() => MaybePromise<void> | null} */
    run = null;
    runFnString = "";
    status = Test.SKIPPED;

    get code() {
        if (!this.formatted) {
            this.formatted = true;
            this.runFnString = this.formatFunctionSource(this.runFnString);
            if (window.Prism) {
                const highlighted = window.Prism.highlight(
                    this.runFnString,
                    Prism.languages.javascript,
                    "javascript"
                );
                this.runFnString = markup(highlighted);
            }
        }
        return this.runFnString;
    }

    get duration() {
        return this.results.reduce((acc, result) => acc + result.duration, 0);
    }

    /** @returns {import("./expect").CaseResult | null} */
    get lastResults() {
        return this.results.at(-1);
    }

    /**
     * Whether any run of the test has failed (or has been aborted).
     */
    get hasFailed() {
        return this.status === Test.FAILED || this.status === Test.ABORTED;
    }

    cleanup() {
        this.fn = null;
        this.run = null;
    }

    /**
     * @param {string} stringFn
     */
    formatFunctionSource(stringFn) {
        let modifiers = "";
        let startingLine = 0;
        if (this.name) {
            for (const tag of this.tags) {
                if (this.parent.tags.includes(tag)) {
                    continue;
                }
                switch (tag.key) {
                    case Tag.TODO:
                    case Tag.DEBUG:
                    case Tag.SKIP:
                    case Tag.ONLY: {
                        modifiers += `.${tag.key}`;
                        break;
                    }
                }
            }

            startingLine++;
            stringFn = `test${modifiers}(${stringify(this.name)}, ${stringFn});`;
        }

        const lines = stringFn.split("\n");

        let toTrim = null;
        for (let i = startingLine; i < lines.length; i++) {
            if (!lines[i].trim()) {
                continue;
            }
            const [, whiteSpaces] = lines[i].match(/^(\s*)/);
            if (toTrim === null || whiteSpaces.length < toTrim) {
                toTrim = whiteSpaces.length;
            }
        }
        if (toTrim) {
            for (let i = startingLine; i < lines.length; i++) {
                lines[i] = lines[i].slice(toTrim);
            }
        }

        return lines.join("\n");
    }

    minimize() {
        super.minimize();

        this.setRunFn(null);
        this.runFnString = "";
        this.logs = SHARED_LOGS;
        this.results = SHARED_RESULTS;
    }

    /**
     * Releases what is not needed from the last results when they are about to be
     * superseded by another run, for the memory not to grow with the amount of runs.
     *
     * @param {boolean} headless whether results can be discarded altogether, since
     *  they are not displayed
     */
    releaseLastResults(headless) {
        if (headless) {
            this.results.length = 0;
            return;
        }
        const { lastResults } = this;
        if (lastResults.pass || this.detailedFailures >= MAX_DETAILED_FAILURES) {
            lastResults.minimize();
        } else {
            this.detailedFailures++;
        }
    }

    /**
     * Each run has its own `run` function, as it is used to identify the current run
     * (e.g. to have one mock server per run). It must not refer to the previous one:
     * everything associated to it would be retained.
     */
    reset() {
        const { fn } = this;
        this.run = fn ? async () => fn() : null;
    }

    /**
     * @param {() => MaybePromise<void>} fn
     */
    setRunFn(fn) {
        this.fn = fn;
        this.reset();
        if (fn) {
            this.formatted = false;
            this.runFnString = fn.toString();
        }
    }
}
