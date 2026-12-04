import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { onMounted, onWillUnmount, useState } from "@odoo/owl";
import { SpreadsheetDashboardAction } from "@spreadsheet_dashboard/bundle/dashboard_action/dashboard_action";

export class EnterpriseIntelligenceAction extends SpreadsheetDashboardAction {
    static template = "enterprise_intelligence_dashboard.CommandCenter";
    static path = "intelligence";
    static displayName = _t("Enterprise Intelligence");

    setup() {
        super.setup();
        this.notification = useService("notification");
        this.userName = user.name;
        this.eid = useState({ autoRefresh: true, requestedAt: null, fullscreen: false });
        onMounted(() => {
            this.refreshTimer = setInterval(() => {
                if (this.eid.autoRefresh && !document.hidden) {
                    this.refreshSources();
                }
            }, 60000);
        });
        onWillUnmount(() => clearInterval(this.refreshTimer));
    }

    get companyName() {
        return user.activeCompanies[0].name;
    }

    get dashboardDirection() {
        return user.context.lang?.startsWith("ar") ? "rtl" : "ltr";
    }

    get dashboardButton() {
        // These reviewed templates are code-owned. Native editable/personal
        // dashboard creation belongs to a separately approved builder phase.
        return undefined;
    }

    getDashboardGroups() {
        const allowed = this.props.action.params?.eid_dashboard_ids || [];
        return super.getDashboardGroups().map((group) => ({
            ...group, dashboards: group.dashboards.filter((d) => allowed.includes(d.data.id)),
        })).filter((group) => group.dashboards.length);
    }

    refreshSources() {
        const dashboard = this.loader.getActiveDashboard();
        if (dashboard?.model) {
            // Native data-provider owns async loading and displays source errors.
            dashboard.model.dispatch("REFRESH_ALL_DATA_SOURCES");
            this.eid.requestedAt = new Date().toLocaleTimeString();
        }
    }

    async toggleFullscreen() {
        try {
            if (document.fullscreenElement) {
                await document.exitFullscreen();
            } else {
                await document.querySelector(".o_eid_command_center").requestFullscreen();
            }
        } catch {
            this.notification.add(_t("Full screen is unavailable in this browser."), { type: "warning" });
        }
    }
}

registry.category("actions").add("enterprise_intelligence_dashboard", EnterpriseIntelligenceAction, { force: true });
