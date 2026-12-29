import { Component, t, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class AccountDashboardKpiCard extends Component {
    static template = "account.AccountDashboardKpiCard";

    props = useProps({
        card: t.object(),
    });

    setup() {
        this.action = useService("action");
    }

    onClick() {
        const { card } = this.props;
        if (card.is_invoice_layout_card) {
            return this.action.doAction(card.action_id, {
                onClose: () => this.env.bannerModel.load(),
            });
        }
        return this.action.doAction(card.action_id);
    }
}

registry.category("view_widgets").add("account_dashboard_kpi_card", {
    component: AccountDashboardKpiCard,
    extractProps: (widgetInfo, dynamicInfo, { card }) => ({ card }),
});
