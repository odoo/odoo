import { patch } from "@web/core/utils/patch";
import { stripMarkersDeep } from "../core/markers";
import { translateMode } from "../core/mode";
import { whenModuleLoaded } from "../core/module_utils";

// The o-spreadsheet library is waited for, not imported.
// This file is also in the bundle of the unit tests, where spreadsheet includes its bundle.
// That bundle only loads o-spreadsheet for the tests of the addons using it.
whenModuleLoaded("@odoo/o-spreadsheet", patchSpreadsheet);

/**
 * @param {typeof import("@odoo/o-spreadsheet")} spreadsheet
 */
function patchSpreadsheet({ CorePlugin, CoreViewPlugin, Model, UIPlugin }) {
    // The plugins the export calls: only these classes extend BasePlugin, which isn't exported.
    const isPlugin = (handler) =>
        handler instanceof CorePlugin ||
        handler instanceof CoreViewPlugin ||
        handler instanceof UIPlugin;
    /** The plugins whose export already removes the markers. */
    const strippingPlugins = new WeakSet();

    /**
     * Spreadsheet exports leave the page (XLSX downloads, shared dashboards),
     * so remove the markers from their data. Exporting doesn't even work with them.
     * Sheet names are cut to the 31 characters allowed by Excel,
     * which may split a marker in invalid UTF-16 (e.g. the "Active Filters" sheet added
     * when sharing a dashboard).
     * The data is stripped after the export step of the last plugin. Its wrapper is installed once
     * and never removed, so that exports running at the same time don't undo each other's.
     */
    patch(Model.prototype, {
        async exportXLSX() {
            const last = this.handlers.findLast(isPlugin);
            if (last && !strippingPlugins.has(last)) {
                strippingPlugins.add(last);
                const exportForExcel = last.exportForExcel;
                last.exportForExcel = async function (data) {
                    await exportForExcel.call(this, data);
                    if (translateMode.active) {
                        Object.assign(data, stripMarkersDeep(data));
                    }
                };
            }
            return super.exportXLSX(...arguments);
        },
    });
}
