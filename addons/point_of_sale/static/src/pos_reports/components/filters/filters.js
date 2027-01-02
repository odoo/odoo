import { Component, proxy, usePlugin } from "@odoo/owl";
import { deserializeDateTime, formatDate, serializeDateTime } from "@web/core/l10n/dates";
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

        const options = this.report.options();
        const tz = this.report.tz;
        const dateFrom = options.date_from && deserializeDateTime(options.date_from, { tz });
        this.state = proxy({
            selectedDateFilter: options.date_range_type,
            currentDate: dateFrom,
            customDateFrom: dateFrom,
            customDateTo: options.date_to && deserializeDateTime(options.date_to, { tz }),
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
            ...this.getFiltersByType("extra_option").map(({ key, label, no_reload }) => ({
                name: label,
                active: !!options[key],
                onSelect: () =>
                    this.report.applyFilters({ [key]: !options[key] }, { reload: !no_reload }),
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
                return `${formatDate(this.state.customDateFrom)} - ${formatDate(
                    this.state.customDateTo
                )}`;
            default:
                return formatDate(dt);
        }
    }

    async selectDateFilter(key) {
        await this.applyNewPeriod(key, DateTime.now().setZone(this.report.tz));
    }

    async selectNewPeriod(filter, direction) {
        await this.applyNewPeriod(
            filter.key,
            this.state.currentDate.plus({ [filter.key]: direction })
        );
    }

    async applyNewPeriod(key, date) {
        this.state.selectedDateFilter = key;
        this.state.currentDate = date;
        await this.report.applyFilters({
            date_range_type: key,
            date_from: serializeDateTime(date.startOf(key)),
            date_to: serializeDateTime(date.endOf(key)),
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
        // The picker uses the browser timezone: keep the picked day, but in the report timezone.
        const inReportTz = (date) => date.setZone(this.report.tz, { keepLocalTime: true });
        await this.report.applyFilters({
            date_range_type: "custom",
            date_from: serializeDateTime(inReportTz(customDateFrom).startOf("day")),
            date_to: serializeDateTime(inReportTz(customDateTo).endOf("day")),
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
