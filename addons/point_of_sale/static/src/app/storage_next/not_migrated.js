/**
 * Reports the flows that the new storage architecture does not handle yet.
 *
 * In "new" mode, a flow that is not migrated stores nothing locally: it is reported once
 * per page load in the console.
 */

const CONSOLE_STYLE = "color: #b26b00; font-weight: bold";

/** @type {Set<string>} flows already reported */
const reported = new Set();

/**
 * @param {string} flow name of the flow, as in storage_next/flows/ (e.g. "orders")
 * @param {string} [detail] what is not done, for the first report of this flow
 */
export function notMigrated(flow, detail = "") {
    if (reported.has(flow)) {
        return;
    }
    reported.add(flow);
    console.warn(
        `%c[PoS storage: new]%c Flow "${flow}" is not migrated: ${
            detail || "nothing is stored locally"
        }`,
        CONSOLE_STYLE,
        ""
    );
}

/** For tests only: every flow is reported again. */
export function resetNotMigrated() {
    reported.clear();
}
