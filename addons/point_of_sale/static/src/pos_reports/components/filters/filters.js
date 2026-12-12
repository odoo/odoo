import { Component, proxy, usePlugin } from "@odoo/owl";
import { deserializeDateTime, serializeDateTime } from "@web/core/l10n/dates";
import { _t } from "@web/core/l10n/translation";
import { DateTimeInput } from "@web/core/datetime/datetime_input";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { NamePlugin } from "@web/core/name_plugin";
import { MultiRecordSelector } from "@web/core/record_selectors/multi_record_selector";
import { RecordSelector } from "@web/core/record_selectors/record_selector";
import { useAsyncComputed } from "@web/core/utils/hooks";
import { usePosReport } from "../../pos_report_plugin";

const { DateTime } = luxon;

export class PosReportFilters extends Component {
    static template = "point_of_sale.PosReportFilters";
    static components = {
        DateTimeInput,
        Dropdown,
        DropdownItem,
        MultiRecordSelector,
        RecordSelector,
    };

    setup() {
        this.report = usePosReport();
        const hiddenFilters = this.report.action.context.hidden_filters || [];
        this.filters = (this.report.meta()?.filters || []).filter(
            (filter) => !hiddenFilters.includes(filter.key)
        );

        const options = this.report.options() || {};
        const currentDate = options.date_from
            ? deserializeDateTime(options.date_from)
            : DateTime.now();

        this.state = proxy({
            selectedDateFilter:
                options.date_range_type ||
                this.getFiltersByType("date_range")[0]?.default ||
                "month",
            currentDate,
            customDateFrom: options.date_from
                ? deserializeDateTime(options.date_from)
                : DateTime.now().startOf("month"),
            customDateTo: options.date_to
                ? deserializeDateTime(options.date_to)
                : DateTime.now().endOf("month"),
        });

        // Names of the selected records, shown on the single select filter buttons.
        const namePlugin = usePlugin(NamePlugin);
        this.filterNames = useAsyncComputed(
            async () => {
                const options = this.report.options();
                const names = {};
                for (const filter of this.getFiltersByType("single_select")) {
                    const id = options[filter.key];
                    if (id && filter.model) {
                        const displayNames = await namePlugin.loadDisplayNames(filter.model, [id]);
                        names[filter.key] = displayNames[id];
                    }
                }
                return names;
            },
            { initial: {} }
        );
    }

    getFiltersByType(type) {
        return this.filters.filter((filter) => filter.type === type);
    }

    get extraOptions() {
        const options = this.report.options();
        return [
            {
                name: _t("Unfold All"),
                active: !!options.unfold_all,
                onSelect: () => this.report.unfoldAll(),
            },
            ...this.getFiltersByType("extra_option").map(({ key, label }) => ({
                name: label,
                active: !!options[key],
                onSelect: () => this.report.applyFilters({ [key]: !options[key] }),
            })),
        ];
    }

    getFilterButtonLabel(filter) {
        const name = this.filterNames()[filter.key];
        return name ? `${filter.label}: ${name}` : filter.label;
    }

    get availableDateFilters() {
        return [
            { key: "month", label: _t("Month") },
            { key: "year", label: _t("Year") },
        ];
    }

    getDateDescription(key = this.state.selectedDateFilter) {
        const dt = this.state.currentDate;
        switch (key) {
            case "month":
                return dt.toFormat("MMM yyyy");
            case "year":
                return dt.toFormat("yyyy");
            case "custom":
                return `${this.state.customDateFrom.toFormat(
                    "dd MMM yyyy"
                )} - ${this.state.customDateTo.toFormat("dd MMM yyyy")}`;
            default:
                return dt.toFormat("dd MMM yyyy");
        }
    }

    async selectDateFilter(key) {
        this.state.selectedDateFilter = key;
        this.state.currentDate = DateTime.now();

        const { from, to } = this.report.getDateRange(key, this.state.currentDate);

        await this.report.applyFilters({
            date_range_type: key,
            date_from: serializeDateTime(from),
            date_to: serializeDateTime(to),
        });
    }

    async selectNewPeriod(filter, direction) {
        const amountMap = {
            month: { months: direction },
            year: { years: direction },
        };

        this.state.currentDate = this.state.currentDate.plus(amountMap[filter.key]);
        this.state.selectedDateFilter = filter.key;

        const { from, to } = this.report.getDateRange(filter.key, this.state.currentDate);

        await this.report.applyFilters({
            date_range_type: filter.key,
            date_from: serializeDateTime(from),
            date_to: serializeDateTime(to),
        });
    }

    setCustomDateFrom(dateFrom) {
        this.state.customDateFrom = dateFrom;
        this.applyCustomDates();
    }

    setCustomDateTo(dateTo) {
        this.state.customDateTo = dateTo;
        this.applyCustomDates();
    }

    async applyCustomDates() {
        const { customDateFrom, customDateTo } = this.state;

        if (!customDateFrom || !customDateTo) {
            return;
        }

        this.state.selectedDateFilter = "custom";
        await this.report.applyFilters({
            date_range_type: "custom",
            date_from: serializeDateTime(customDateFrom.startOf("day")),
            date_to: serializeDateTime(customDateTo.endOf("day")),
        });
    }

    getMultiRecordSelectorProps(filter) {
        return {
            resModel: filter.model,
            domain: this.report.getFilterDomain(filter),
            resIds: this.report.options()[filter.key] || [],
            placeholder: _t("All"),
            update: async (ids) => {
                await this.report.applyFilters({
                    [filter.key]: ids,
                });
            },
        };
    }

    getRecordSelectorProps(filter) {
        const value = this.report.options()[filter.key];
        return {
            resModel: filter.model,
            domain: this.report.getFilterDomain(filter),
            resId: value || false,
            placeholder: _t("All"),
            update: async (id) => {
                await this.report.applyFilters({
                    [filter.key]: id || false,
                });
            },
        };
    }
}
