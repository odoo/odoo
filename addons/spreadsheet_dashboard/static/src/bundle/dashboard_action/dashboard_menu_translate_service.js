import { registry } from "@web/core/registry";
import { registries } from "@odoo/o-spreadsheet";
import { usePlugin } from "@odoo/owl";

import { SpreadsheetLinkMenuCellPlugin } from "@spreadsheet/ir_ui_menu/spreadsheet_link_plugin";
import { dynamicSpreadsheetTranslate } from "@spreadsheet/o_spreadsheet/translation";

const { urlRegistry } = registries;

export const dashboardMenuTranslateService = {
    dependencies: ["spreadsheet_dashboard_loader"],
    start(env, { spreadsheet_dashboard_loader: dashboardLoader }) {
        // The links must be registered before being wrapped below: depend on the plugin
        // explicitly rather than relying on the plugins/services start order.
        usePlugin(SpreadsheetLinkMenuCellPlugin);
        for (const key of urlRegistry.getKeys()) {
            const linkSpec = urlRegistry.get(key);

            urlRegistry.replace(key, {
                ...linkSpec,
                // Override createLink to translate the label
                createLink(url, label) {
                    const dashboard = dashboardLoader.getActiveDashboard();
                    const translatedLabel = dashboard
                        ? dynamicSpreadsheetTranslate(dashboard.translationNamespace, label)
                        : label;
                    return linkSpec.createLink(url, translatedLabel);
                },
            });
        }
    },
};

registry
    .category("services")
    .add("spreadsheet_dashboard_menu_translate", dashboardMenuTranslateService);
