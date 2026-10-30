import { Plugin, signal, useConfig, usePlugin, t, proxy } from "@odoo/owl";
import { serializeDateTime } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { ORM } from "@web/core/orm_plugin";
import { formatCurrency } from "@web/core/currency";
import { formatFloat, roundDecimals } from "@web/core/utils/numbers";
import { UIPlugin } from "@web/core/ui/ui_plugin";
import { user } from "@web/core/user";
import { download } from "@web/core/network/download";
import { omit } from "@web/core/utils/objects";
import { KeepLast } from "@web/core/utils/concurrency";

const { DateTime } = luxon;

/**
 * Other modules add components here to show extra content in a report.
 * Each one says which report, where in it, and what component to show.
 *
 * Example:
 *     reportExtensionRegistry.add("my_key", {
 *         handler: "pos.sales.detail.report",
 *         slot: SLOT_REPORT_HEADER,
 *         component: MyComponent,
 *     });
 */
export const reportExtensionRegistry = registry.category("pos_report_extensions");

reportExtensionRegistry.addValidation(
    t.object({
        handler: t.string(),
        slot: t.string(),
        component: t.function(),
    })
);

export const SLOT_LINE_NAME = "TreeNode.name";
export const SLOT_REPORT_HEADER = "PosReport.header";

/**
 * Holds the state of an open POS report: its filters, its lines and the
 * calls to load, unfold and export it. Components get it with usePosReport.
 */
export class PosReportPlugin extends Plugin {
    orm = usePlugin(ORM);
    ui = usePlugin(UIPlugin);
    action = useConfig("action", t.object());

    reportId = this.action.context?.report_id;
    meta = signal(null);
    options = signal({});
    state = proxy({ sections: [] });
    keepLast = new KeepLast();
    sessionOptionsKey = `pos.report:${this.reportId}:${user.activeCompany.id}`;

    get sections() {
        return this.state.sections || [];
    }

    /** Return components registered for this report handler and display slot. */
    getExtensions(slot) {
        const handler = this.meta()?.handler;
        if (!handler) {
            return [];
        }
        return reportExtensionRegistry
            .getAll()
            .filter((extension) => extension.handler === handler && extension.slot === slot);
    }

    saveSessionOptions() {
        if (this.action.context.ignore_session) {
            return;
        }
        window.sessionStorage.setItem(this.sessionOptionsKey, JSON.stringify(this.options()));
    }

    /** Load the report name and filters, then set the starting filter values. */
    async loadReportInfo() {
        const info = await this.orm.call("pos.report", "get_report_info", [[this.reportId]]);
        this.meta.set({
            id: info.id,
            name: info.name,
            handler: info.handler,
            filters: info.filters || [],
        });

        await this._initializeFilters();

        // Restore the filters used last time in this browser tab, except the ones the action sets itself.
        if (!this.action.context.ignore_session) {
            const savedOptions = JSON.parse(window.sessionStorage.getItem(this.sessionOptionsKey));
            const defaults = this.action.context.default_filters || {};
            this.options.set({
                ...this.options(),
                ...omit(savedOptions || {}, ...Object.keys(defaults)),
            });
        }
    }

    async _initializeFilters() {
        const defaults = this.action.context.default_filters || {};
        for (const filter of this.meta().filters || []) {
            if (filter.key in defaults) {
                this.options.set({ ...this.options(), [filter.key]: defaults[filter.key] });
            } else if (filter.type === "date_range") {
                this._initDateFilter(filter);
            } else if (filter.type === "multi_select") {
                this.options.set({ ...this.options(), [filter.key]: [] });
            } else if (filter.type === "single_select") {
                this.options.set({ ...this.options(), [filter.key]: false });
            }
        }
    }

    _initDateFilter(filter) {
        const { from, to } = this.getDateRange(filter.default);
        this.options.set({
            ...this.options(),
            date_from: serializeDateTime(from),
            date_to: serializeDateTime(to),
        });
    }

    getDateRange(type, date = DateTime.now()) {
        const unit = type === "year" ? "year" : "month";
        return { from: date.startOf(unit), to: date.endOf(unit) };
    }

    setReportData(data) {
        this.meta.set({
            ...this.meta(),
            name: data.report_name,
            currency: data.currency,
            extensionData: data.extension_data || {},
        });
    }

    /** Format a value for display according to its column type. */
    formatValue(value, type, { digits, uom } = {}) {
        if (value === null || value === undefined) {
            return "";
        }
        const currency = this.meta().currency || {};
        switch (type) {
            case "monetary":
                return formatCurrency(value, currency.id);
            case "float":
                return formatFloat(value, { digits: [69, currency.decimal_places] });
            case "integer":
                return formatFloat(value, { digits: [69, 0] });
            case "quantity": {
                const precision = digits ?? 2;
                const quantity = formatFloat(roundDecimals(value, precision), {
                    digits: [69, Math.max(1, precision)],
                    minDigits: 1,
                });
                return uom ? `${quantity} ${uom}` : quantity;
            }
            default:
                return String(value);
        }
    }

    /** Load the report data for the current filters and return its sections. */
    async fetchReportData() {
        // Only the latest load is applied, so a slow older response cannot overwrite newer filters.
        const data = await this.keepLast.add(
            this.orm.call("pos.report", "get_report_data", [[this.reportId]], {
                options: { ...this.options() },
            })
        );
        this.setReportData(data);
        return data.sections || [];
    }

    /** Load the report and its lines for the current filters. */
    async loadReport() {
        await this.loadReportInfo();
        const sections = await this.fetchReportData();
        if (this.options().unfold_all) {
            this._markExpanded(sections);
        }
        this.state.sections = sections;
    }

    /** Resolve option references in filter domains, skipping empty selections. */
    getFilterDomain(filter) {
        const options = this.options();
        const domain = [];

        for (const [field, operator, value] of filter.domain || []) {
            const isOptionReference = typeof value === "string" && value in options;
            if (isOptionReference) {
                const optionValue = options[value];
                if (Array.isArray(optionValue) ? optionValue.length : optionValue) {
                    domain.push([
                        field,
                        operator,
                        ["in", "not in"].includes(operator) && !Array.isArray(optionValue)
                            ? [optionValue]
                            : optionValue,
                    ]);
                }
            } else {
                domain.push([field, operator, value]);
            }
        }

        return domain;
    }

    /** Reload filtered data while preserving section expansion. */
    async applyFilters(newOptions = {}) {
        const previousOptions = this.options();
        const options = { ...previousOptions, ...newOptions };
        for (const filter of this.meta().filters) {
            if (!filter.domain) {
                continue;
            }

            const parentChanged = filter.domain.some(
                ([, , key]) =>
                    typeof key === "string" &&
                    key in newOptions &&
                    JSON.stringify(newOptions[key]) !== JSON.stringify(previousOptions[key])
            );

            // Reset dependent selections unless the caller supplies a replacement.
            if (parentChanged && !(filter.key in newOptions)) {
                options[filter.key] = filter.type === "multi_select" ? [] : false;
            }
        }
        this.options.set(options);
        this.saveSessionOptions();

        // Preserve expanded state per section using composite key
        const foldabilityByKey = {};
        for (const section of this.sections) {
            const key = section.section_id + "_" + (section.record_id ?? "");
            foldabilityByKey[key] = section.foldability;
        }

        const newSections = await this.fetchReportData();
        if (this.options().unfold_all) {
            this._markExpanded(newSections);
            this.state.sections = newSections;
            return;
        }

        // Restore expanded state from previous sections.
        // Backend already includes children for default-expanded sections.
        for (const section of newSections) {
            const key = section.section_id + "_" + (section.record_id ?? "");
            if (foldabilityByKey[key] !== undefined) {
                section.foldability = foldabilityByKey[key];
            }
            // Clear children for non-expanded sections
            if (section.foldability !== "expanded") {
                section.lines = [];
            }
        }

        this.state.sections = newSections;
        await Promise.all(
            this.state.sections
                .filter((s) => s.foldability === "expanded" && !s.lines?.length)
                .map((s) => this.unfoldLine(s.section_id, s))
        );
    }

    async unfoldAll() {
        const shouldUnfold = !this.options().unfold_all;
        this.options.set({ ...this.options(), unfold_all: shouldUnfold });
        this.saveSessionOptions();

        const newSections = await this.fetchReportData();
        if (shouldUnfold) {
            this._markExpanded(newSections);
        }

        this.state.sections = newSections;
    }

    _markExpanded(lines = []) {
        for (const line of lines) {
            if (line.foldability === "static") {
                continue;
            }
            line.foldability = "expanded";
            if (line.lines?.length) {
                this._markExpanded(line.lines);
            }
        }
    }

    toggleUnfold(line) {
        if (line.foldability === "expanded") {
            this.foldLine(line);
        } else {
            return this.unfoldLine(line.section_id, line);
        }
    }

    /** Fetch direct children using the line record as the parent context. */
    async unfoldLine(sectionId, line) {
        const data = await this.orm.call("pos.report", "get_unfold_data", [[this.reportId]], {
            options: { ...this.options(), record_id: line.record_id ?? null },
            section_id: sectionId,
        });
        line.lines = data.lines || [];
        line.foldability = "expanded";
    }

    foldLine(line) {
        line.foldability = "collapsed";
        line.lines = [];

        if (this.options().unfold_all) {
            this.options.set({ ...this.options(), unfold_all: false });
            this.saveSessionOptions();
        }
    }

    /** Download the report with the current filters, as a PDF or XLSX file. */
    async exportReport(format) {
        try {
            this.ui.block();
            const url = "/pos_reports";
            const data = {
                report_id: this.reportId,
                export_format: format,
                options: JSON.stringify({
                    ...this.options(),
                    // A download does not send the user context, so pass the selected companies.
                    allowed_company_ids: user.context.allowed_company_ids,
                }),
            };

            await download({ url, data });
        } finally {
            this.ui.unblock();
        }
    }
}

export function usePosReport() {
    return usePlugin(PosReportPlugin);
}
