import { after } from "@odoo/hoot";
import * as spreadsheet from "@odoo/o-spreadsheet";
import { patch } from "@web/core/utils/patch";
import { spreadsheetLinkMenuCellService } from "@spreadsheet/ir_ui_menu/index";

const { urlRegistry } = spreadsheet.registries;

// The service puts its env in the global url registry
// FIXME: from saas-19.4, this can be put directly in the `spreadsheetLinkMenuCellService`
// definition as a "CLEANUP" step, and once supported it can be an `onWillDestroy`.
patch(spreadsheetLinkMenuCellService, {
    start() {
        const content = { ...urlRegistry.content };
        after(() => {
            urlRegistry.content = content;
        });
        return super.start(...arguments);
    },
});
