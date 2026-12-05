import { Component, t, useProps } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";

export const DATE_OPTIONS = [
    { id: "last_7_days", label: _t("Last 7 days"), periodDays: 7 },
    { id: "last_30_days", label: _t("Last 30 days"), periodDays: 30 },
    { id: "last_90_days", label: _t("Last 90 days"), periodDays: 90 },
    { id: "last_365_days", label: _t("Last 365 days"), periodDays: 365 },
];

/**
 * Period of the sale banners: sets the `period_days` parameter of the
 * banner, which is given to its `data_method`.
 */
export class DateFilterButton extends Component {
    static template = "sale.DateFilterButton";
    static components = { Dropdown, DropdownItem };
    props = useProps({
        readonly: t.boolean().optional(),
        record: t.object().optional(),
    });

    get dateFilters() {
        return DATE_OPTIONS;
    }

    get selectedDateFilter() {
        return DATE_OPTIONS.find((option) => option.periodDays === this.env.banner.params.period_days);
    }

    select(dateFilter) {
        return this.env.banner.setParam("period_days", dateFilter.periodDays);
    }
}

registry.category("view_widgets").add("sale_date_filter", { component: DateFilterButton });
