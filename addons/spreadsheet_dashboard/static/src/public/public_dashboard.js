import { Component, onWillStart, proxy, t, usePlugin, useProps } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

import { useSpreadsheetNotificationPlugin } from "@spreadsheet/hooks";

import { Model, Spreadsheet } from "@odoo/o-spreadsheet";

import { registry } from "@web/core/registry";
import { DebugModePlugin } from "@web/core/debug_mode_plugin";
import { _t } from "@web/core/l10n/translation";

const VISIBLE_VALUES_LIMIT = 5;

export class PublicDashboard extends Component {
    static template = "spreadsheet_dashboard.PublicDashboard";
    static components = { Spreadsheet };
    props = useProps({
        dataUrl: t.string(),
        mode: t.string().optional(),
    });

    debugMode = usePlugin(DebugModePlugin);

    setup() {
        useSpreadsheetNotificationPlugin();
        this.http = useService("http");
        this.state = proxy({
            isFilterShown: false,
            expandedFilterIds: [],
        });
        onWillStart(async () => {
            await this.createModel();
        });
    }

    get showFilterButton() {
        return this.globalFilters.length > 0 && !this.state.isFilterShown;
    }

    get globalFilters() {
        if (!this.data.globalFilters || this.data.globalFilters.length === 0) {
            return [];
        }
        return this.data.globalFilters.filter((filter) => filter.facet || filter.value);
    }

    async createModel() {
        this.data = await this.http.get(this.props.dataUrl);
        this.model = new Model(
            this.data,
            {
                mode: "dashboard",
                custom: {
                    env: this.env,
                },
            },
            this.data.revisions || []
        );
        if (this.debugMode.isActive()) {
            window.o_spreadsheet.__DEBUG__ = window.o_spreadsheet.__DEBUG__ || {};
            window.o_spreadsheet.__DEBUG__.model = this.model;
        }
    }

    toggleGlobalFilters() {
        this.state.isFilterShown = !this.state.isFilterShown;
    }

    getVisibleValues(filter) {
        const values = filter.facet.values;
        if (this.state.expandedFilterIds.includes(filter.id)) {
            return values;
        }
        return values.slice(0, VISIBLE_VALUES_LIMIT);
    }

    getShowMoreLabel(count) {
        return _t("Show %(count)s more", { count });
    }

    showAllValues(filterId) {
        this.state.expandedFilterIds.push(filterId);
    }
}

registry
    .category("public_components")
    .add("spreadsheet_dashboard.PublicDashboard", PublicDashboard);
