// ! WARNING: this module cannot depend on modules not ending with ".hoot" (except libs) !

import { unmockedOrm } from "@web/../tests/_framework/module_set.hoot";

/**
 * Receipt templates fetched from the server, kept for the whole test run:
 * ".hoot" modules are evaluated once, whereas the data modules calling this
 * are evaluated again for each test file.
 *
 * @type {Map<string, Promise<string>>} xmlid -> combined arch
 */
const archByXmlId = new Map();

/**
 * @param {string[]} xmlIds
 * @param {typeof unmockedOrm} [orm] only meant to be replaced in tests
 * @returns {Promise<{ key: string, _template: string }[]>}
 */
export function loadQwebTemplates(xmlIds, orm = unmockedOrm) {
    const missing = xmlIds.filter((key) => !archByXmlId.has(key));
    if (missing.length) {
        const idByKeyPromise = orm(
            "ir.ui.view",
            "search_read",
            [[["key", "in", missing]], ["key"]],
            {}
        ).then((views) => Object.fromEntries(views.map(({ id, key }) => [key, id])));
        for (const key of missing) {
            const archPromise = idByKeyPromise.then((idByKey) =>
                orm("ir.ui.view", "get_combined_arch", [[idByKey[key]]], {})
            );
            // Do not keep a failed fetch: let the next caller retry it
            archPromise.catch(() => {
                if (archByXmlId.get(key) === archPromise) {
                    archByXmlId.delete(key);
                }
            });
            archByXmlId.set(key, archPromise);
        }
    }
    // Fresh records for each caller, so that test files stay isolated
    return Promise.all(xmlIds.map(async (key) => ({ key, _template: await archByXmlId.get(key) })));
}
