import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { onMounted, onWillUnmount, useState } from "@odoo/owl";
import { SpreadsheetDashboardAction } from "@spreadsheet_dashboard/bundle/dashboard_action/dashboard_action";
import { EnterpriseReferenceBoard as ReferenceBoard } from "./reference_board";

export class EnterpriseIntelligenceAction extends SpreadsheetDashboardAction {
    static template = "enterprise_intelligence_dashboard.CommandCenter";
    static path = "intelligence";
    static displayName = _t("Enterprise Intelligence");
    static components = { ...SpreadsheetDashboardAction.components, ReferenceBoard };

    setup() {
        super.setup();
        this.notification = useService("notification");
        this.menuService = useService("menu");
        this.userName = user.name;
        this.eid = useState({ autoRefresh: true, requestedAt: null, sourceView: false, appMenuOpen: false });
        onMounted(() => {
            document.body.classList.add("o_eid_active");
            this.refreshTimer = setInterval(() => {
                if (this.eid.autoRefresh && !document.hidden) {
                    this.refreshSources();
                }
            }, 60000);
        });
        onWillUnmount(() => {
            clearInterval(this.refreshTimer);
            document.body.classList.remove("o_eid_active");
        });
    }

    get companyName() {
        return user.activeCompanies[0].name;
    }

    get dashboardDirection() {
        return user.context.lang?.startsWith("ar") ? "rtl" : "ltr";
    }

    label(en, ar) { return this.dashboardDirection === "rtl" ? ar : en; }

    get boardTitle() {
        const d = this.loader.getActiveDashboard();
        return d?.model?.getters.getEidPresentation?.()?.title || d?.data.name || this.label("Enterprise Intelligence", "مركز القيادة الذكية");
    }

    get navigationItems() {
        const names = [
            ["Executive", "نظرة عامة", "fa-th-large"], ["Sales", "المبيعات", "fa-shopping-cart"],
            ["Collections", "التحصيل", "fa-database"], ["Inventory", "المخزون", "fa-cubes"],
            ["Warehouses", "المستودعات", "fa-building-o"], ["Procurement", "المشتريات", "fa-truck"],
            ["Profitability", "الربحية", "fa-bar-chart"],
        ];
        return this.getDashboardGroups().filter(g => g.id !== "favorites").flatMap(g => g.dashboards).map(d => {
            const index = (this.props.action.params?.eid_dashboard_ids || []).indexOf(d.data.id);
            const name = names[index] || [d.data.name, d.data.name, "fa-table"];
            return { ...d.data, label: this.label(name[0], name[1]), icon: name[2] };
        });
    }

    get companies() { return user.allowedCompanies; }
    get companyId() { return user.activeCompany.id; }
    changeCompany(ev) { return user.activateCompanies([Number(ev.target.value)], { includeChildCompanies: false, reload: true }); }
    openProfile() { return this.actionService.doAction("base.action_res_users_my"); }
    async selectApp(app) { this.eid.appMenuOpen = false; await this.menuService.selectMenu(app); }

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
