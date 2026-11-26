/**
 * Call `callback` with the exports of an Odoo module once it is loaded.
 * This is for modules of addons this one doesn't depend on (it only depends on web).
 * They can't be imported, as they may be missing, or loaded later (lazy bundles).
 *
 * @param {string} name e.g. "@html_editor/fields/html_field"
 * @param {(module: object) => void} callback
 */
export function whenModuleLoaded(name, callback) {
    const loaded = odoo.loader.modules.get(name);
    if (loaded) {
        callback(loaded);
        return;
    }
    odoo.loader.bus.addEventListener("module-started", function onStarted({ detail }) {
        if (detail.moduleName === name) {
            odoo.loader.bus.removeEventListener("module-started", onStarted);
            callback(detail.module);
        }
    });
}
