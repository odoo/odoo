/** @odoo-module **/

import { Component, onMounted, onWillUnmount, useState, useSubEnv } from "@odoo/owl";
import { registries, stores, helpers, components } from "@odoo/o-spreadsheet";
import { useService } from "@web/core/utils/hooks";
import { user } from "@web/core/user";
import { patch } from "@web/core/utils/patch";

// Titles are already displayed in each reference panel's accessible heading.
// The native chart, its data provider, tooltips and drill callbacks are retained.
patch(components.ChartJsComponent.prototype, {
    createChart(runtime) {
        if (this.env.eidReferenceBoard && runtime.chartJsConfig.options.plugins?.title) {
            runtime.chartJsConfig.options.plugins.title.display = false;
        }
        return super.createChart(runtime);
    },
    updateChartJs(runtime) {
        if (this.env.eidReferenceBoard && runtime.chartJsConfig.options.plugins?.title) {
            runtime.chartJsConfig.options.plugins.title.display = false;
        }
        return super.updateChartJs(runtime);
    },
});

/** A compact presentation of the SAME native Spreadsheet model and figures. */
export class EnterpriseReferenceBoard extends Component {
    static template = "enterprise_intelligence_dashboard.ReferenceBoard";
    static props = { model: Object };

    setup() {
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = useState({ revision: 0, tablesLoading: true });
        const provider = stores.useStoreProvider();
        provider.inject(stores.ModelStore, this.props.model);
        useSubEnv({
            model: this.props.model,
            isDashboard: () => this.props.model.getters.isDashboard(),
            openSidePanel: () => {},
            eidReferenceBoard: true,
        });
        this.onModelUpdate = () => { this.state.revision += 1; };
        onMounted(async () => {
            this.props.model.on("update", this, this.onModelUpdate);
            await Promise.allSettled((this.presentation.tables || []).map((table) =>
                this.props.model.getters.getPivot(table.pivotId).load()
            ));
            this.state.tablesLoading = false;
        });
        onWillUnmount(() => this.props.model.off("update", this, this.onModelUpdate));
    }

    get presentation() {
        // Reading the counter makes formula/source updates reactive in this view.
        void this.state.revision;
        return this.props.model.getters.getEidPresentation?.() || {};
    }

    get isArabic() { return user.context.lang?.startsWith("ar"); }

    get labels() {
        return this.isArabic ? {
            alerts: "التنبيهات والاستثناءات", live: "مصادر Odoo المباشرة", source: "عرض السجلات",
            clear: "لا توجد استثناءات في النطاق", loading: "جارٍ تحميل المصدر", unavailable: "غير متاح",
            error: "تعذر قراءة المصدر", empty: "لا توجد سجلات ضمن الفلاتر الحالية", details: "تفاصيل السجلات",
            methodology: "منهجية القياس", currency: "عملة الشركة", count: "سجل", percent: "%",
        } : {
            alerts: "Alerts & exceptions", live: "Live Odoo sources", source: "See records",
            clear: "No exceptions in scope", loading: "Loading source", unavailable: "N/A",
            error: "Source unavailable", empty: "No records match the current filters", details: "Source details",
            methodology: "Measurement policy", currency: "Company currency", count: "records", percent: "%",
        };
    }

    get topMetrics() {
        return (this.presentation.top || []).map((index) => this.presentation.metrics[index]).filter(Boolean);
    }

    get bottomMetrics() {
        return (this.presentation.bottom || []).map((index) => this.presentation.metrics[index]).filter(Boolean);
    }

    get topStyle() {
        const count = this.topMetrics.length;
        return `--eid-kpi-columns:${Math.max(1, count)};direction:${this.isArabic ? 'rtl' : 'ltr'};`;
    }

    get bottomStyle() { return `--eid-kpi-columns:${Math.max(1, this.bottomMetrics.length)};direction:${this.isArabic ? 'rtl' : 'ltr'};`; }

    cell(metric) {
        void this.state.revision;
        if (!metric || metric.unavailable || !Number.isInteger(metric.row) || metric.row < 1) {
            return { value: null, text: "N/A", status: "unavailable", message: metric?.definition || "" };
        }
        try {
            const cell = this.props.model.getters.getEvaluatedCell({ sheetId: "data", col: 1, row: metric.row - 1 });
            if (cell.type === "error") {
                return { value: null, text: cell.value === "#LOADING" ? "…" : "N/A", status: "error", message: cell.message || this.labels.error };
            }
            if (cell.type === "empty" || cell.value === undefined || cell.value === null || cell.value === false) {
                return { value: null, text: "…", status: "loading", message: this.labels.loading };
            }
            return { value: cell.value, text: cell.formattedValue ?? String(cell.value), status: cell.value === "N/A" ? "unavailable" : "ready", message: metric.definition || "" };
        } catch (error) {
            return { value: null, text: "N/A", status: "error", message: error.message || this.labels.error };
        }
    }

    unit(metric) {
        if (metric.unit === "currency") {
            try {
                const value = this.props.model.getters.getEvaluatedCell({ sheetId: "dashboard", col: 6, row: 4 }).value;
                return value && !String(value).startsWith("__") ? String(value) : this.labels.currency;
            } catch { return this.labels.currency; }
        }
        if (this.isArabic) return ({ percent: "", count: "سجل", days: "يوم", ratio: "مرة", quantity: "وحدة متجانسة" })[metric.unit] ?? metric.unit ?? "";
        return metric.unit === "percent" ? "" : (metric.unit === "count" ? this.labels.count : metric.unit || "");
    }

    alertClass(alert) {
        const cell = this.cell(alert);
        if (alert.severity === "info" && cell.status === "ready") return "is-info";
        return cell.status === "ready" && typeof cell.value === "number"
            ? (cell.value > 0 ? "has-exception" : "is-clear") : "is-unavailable";
    }

    metricStatusText(metric) {
        const status = this.cell(metric).status;
        if (status === "error") return this.labels.error;
        if (status === "loading") return this.labels.loading;
        if (status === "unavailable") return this.isArabic ? "يتطلب بيانات إضافية" : "Additional inputs required";
        return this.isArabic ? "بيانات أودو الفعلية" : "Actual Odoo data";
    }

    alertDetail(alert) {
        const cell = this.cell(alert);
        if (cell.status !== "ready") return cell.message || this.labels.unavailable;
        if (alert.severity === "info") return alert.detail;
        return typeof cell.value === "number" && cell.value <= 0 ? this.labels.clear : alert.detail;
    }

    figure(index) {
        const id = this.presentation.charts?.[index];
        return this.props.model.getters.getFigures("dashboard").find((figure) => figure.id === id);
    }

    figureComponent(figure) { return registries.figureRegistry.get(figure.tag).Component; }

    panelIcon(panel) {
        if (panel.kind === "gauge") return "fa fa-tachometer";
        if (panel.kind === "table") return "fa fa-table";
        if (panel.kind === "unavailable") return "fa fa-info-circle";
        return this.figure(panel.chartIndex)?.data?.type === "odoo_pie" ? "fa fa-pie-chart" : "fa fa-bar-chart";
    }

    gaugeMetric(panel) { return this.presentation.metrics[panel.metricIndex]; }
    gaugeArc(panel) {
        const value = this.cell(this.gaugeMetric(panel)).value;
        return `${typeof value === 'number' && value >= 0 && value <= 1 ? value * 100 : 0} 100`;
    }

    chartEmpty(index) {
        void this.state.revision;
        try {
            const figure = this.figure(index);
            const chartId = this.props.model.getters.getChartIdFromFigureId(figure.id);
            const runtime = this.props.model.getters.getChartRuntime(chartId);
            return !runtime.chartJsConfig.data.datasets.some(dataset => dataset.data.length);
        } catch { return false; }
    }

    panelTable(panel) {
        return (this.presentation.tables || [])[panel.tableIndex || 0];
    }

    tableData(table) {
        void this.state.revision;
        if (!table) return { headers: [], rows: [], status: "empty" };
        try {
            const pivot = this.props.model.getters.getPivot(table.pivotId);
            const error = pivot.assertIsValid({ throwOnError: false });
            if (error) return { headers: [], rows: [], status: this.state.tablesLoading ? "loading" : "error" };
            const columns = pivot.getCollapsedTableStructure().getPivotCells({
                displayColumnHeaders: false, displayTotals: false, displayMeasuresRow: true,
            });
            const format = (result) => helpers.formatValue(result.value, { format: result.format, locale: this.props.model.getters.getLocale() });
            const rows = [];
            const height = columns[0]?.length || 0;
            for (let row = 0; row < Math.min(height, 6); row++) {
                const cells = [];
                let domainArgs = [];
                for (let col = 0; col < Math.min(columns.length, 5); col++) {
                    const cell = columns[col][row];
                    if (cell.type === "HEADER") {
                        cells.push(format(pivot.getPivotHeaderValueAndFormat(cell.domain)));
                        domainArgs = cell.domain;
                    } else if (cell.type === "VALUE") {
                        cells.push(format(pivot.getPivotCellValueAndFormat(cell.measure, cell.domain)));
                        domainArgs = cell.domain;
                    } else if (cell.type === "MEASURE_HEADER") {
                        cells.push(String(pivot.getPivotMeasureValue(cell.measure, cell.domain).value));
                    } else cells.push("");
                }
                if (row === 0) rows.push({ cells, domainArgs, isHeader: true });
                else if (domainArgs.length && cells.some((value) => value !== "")) rows.push({ cells, domainArgs, isHeader: false });
            }
            return { headers: [], rows, status: rows.some((r) => !r.isHeader) ? "ready" : "empty" };
        } catch {
            return { headers: [], rows: [], status: this.state.tablesLoading ? "loading" : "error" };
        }
    }

    async drill(pivotId, title, domainArgs = []) {
        if (!pivotId) return;
        try {
            const pivot = this.props.model.getters.getPivot(pivotId);
            await pivot.load();
            const definition = this.props.model.getters.getPivotCoreDefinition(pivotId);
            const domain = pivot.getPivotCellDomain(domainArgs);
            if (!domain) return;
            await this.action.doAction({ type: "ir.actions.act_window", name: title, res_model: definition.model,
                views: [[false, "list"], [false, "form"]], target: "current", domain, context: definition.context || {} });
        } catch (error) {
            this.notification.add(error.message || this.labels.error, { type: "warning" });
        }
    }
}
