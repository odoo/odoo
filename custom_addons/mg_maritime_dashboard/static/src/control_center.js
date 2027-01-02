/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";

export class MaritimeControlCenter extends Component {
    static template = "mg_maritime_dashboard.ControlCenter";
    static props = { ...standardActionServiceProps };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = useState({ loading: true, data: null, error: false });
        this.cards = [
            { key: "fleet", label: _t("Vessels in view"), icon: "fa-ship", tone: "navy", detail: _t("Active vessel records") },
            { key: "available", label: _t("Available now"), icon: "fa-anchor", tone: "teal", detail: _t("Recorded operational status") },
            { key: "executing", label: _t("Voyages in execution"), icon: "fa-compass", tone: "blue", detail: _t("In progress or suspended") },
            { key: "due", label: _t("Certificates due soon"), icon: "fa-certificate", tone: "gold", detail: _t("Company alert horizon") },
            { key: "expired", label: _t("Expired certificates"), icon: "fa-exclamation-triangle", tone: "red", detail: _t("Past recorded validity date") },
        ];
        this.links = [
            { key: "fleet", title: _t("Vessel Register"), subtitle: _t("Identity, ownership and technical profile"), icon: "fa-ship" },
            { key: "voyages", title: _t("Voyage Control"), subtitle: _t("Plans, events and operational progress"), icon: "fa-compass" },
            { key: "ports", title: _t("Ports and Terminals"), subtitle: _t("Company-controlled maritime locations"), icon: "fa-map-marker" },
            { key: "certificates", title: _t("Vessel Certificates"), subtitle: _t("Validity dates and supporting evidence"), icon: "fa-certificate" },
        ];
        onWillStart(() => this.load());
    }

    async load() {
        this.state.loading = true;
        this.state.error = false;
        try {
            this.state.data = await this.orm.call("mg.maritime.dashboard", "get_snapshot", []);
        } catch {
            this.state.error = true;
            this.notification.add(_t("The maritime workspace could not be loaded. Check your access or retry."), { type: "danger" });
        } finally {
            this.state.loading = false;
        }
    }

    async openMetric(key) {
        const action = await this.orm.call("mg.maritime.dashboard", "get_drilldown_action", [key]);
        await this.action.doAction(action);
    }

    async openConfiguration() {
        const action = await this.orm.call("mg.maritime.dashboard", "get_configuration_action", []);
        await this.action.doAction(action);
    }

    openVoyage(id) {
        return this.action.doAction({ type: "ir.actions.act_window", res_model: "mg.voyage", res_id: id,
            views: [[false, "form"]], target: "current" });
    }

    formatDate(value) {
        return value ? formatDateTime(deserializeDateTime(value)) : "—";
    }

    get companyNames() {
        return this.state.data.companies.map((company) => company.name).join(" · ");
    }
}

registry.category("actions").add("mg_maritime_dashboard.control_center", MaritimeControlCenter);
