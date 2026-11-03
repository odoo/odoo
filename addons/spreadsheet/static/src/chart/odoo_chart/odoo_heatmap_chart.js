import { chartHelpers, registries } from "@odoo/o-spreadsheet";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";

const {
    chartTypeRegistry,
    chartDataSourceRegistry,
    chartComponentRegistry,
    chartSidePanelComponentRegistry,
    chartSubtypeRegistry,
} = registries;

const HeatmapChart = chartTypeRegistry.get("heatmap");

const OdooHeatmapChart = {
    sequence: 120,
    allowedDefinitionKeys: [
        ...HeatmapChart.allowedDefinitionKeys.filter((key) => !["xRange", "yRange", "sizeRange"].includes(key)),
        "dataSource",
    ],
    fromStrDefinition(definition) {
        return definition;
    },
    toStrDefinition(definition) {
        return definition;
    },
    validateDefinition() {
        return "Success";
    },
    transformDefinition(definition) {
        return definition;
    },
    updateRanges(definition) {
        return definition;
    },
    duplicateInDuplicatedSheet(definition) {
        return definition;
    },
    copyInSheetId: (definition) => definition,
    getContextCreation(definition) {
        return definition;
    },
    getDefinitionFromContextCreation(context, dataSourceBuilder) {
        return {
            background: context.background,
            title: context.title || { text: "" },
            type: "odoo_heatmap",
            dataSource: dataSourceBuilder.fromContextCreation(context),
            legendPosition: context.legendPosition ?? "none",
            colorScale: context.colorScale,
            missingValueColor: context.missingValueColor,
            axesDesign: context.axesDesign,
            showValues: context.showValues,
            humanize: context.humanize,
            annotationText: context.annotationText,
            annotationLink: context.annotationLink,
        };
    },
    getDefinitionForExcel: () => undefined,
    getFormulas: () => [],
    getRuntime(getters, definition, dataSourceExtractor, sheetId, eventHandlers, colorTheme) {
        const { labelValues, dataSetsValues } = dataSourceExtractor.extractData();
        const rows = [];
        const columns = [];
        const values = [];

        for (let i = 0; i < labelValues.length; i++) {
            for (const dataSet of dataSetsValues) {
                if (!dataSet.domains[i].length) {
                    continue;
                }
                rows.push({ value: dataSet.label });
                columns.push(labelValues[i]);
                values.push(dataSet.data[i]);
            }
        }

        const heatmapGetters = Object.create(getters);
        heatmapGetters.getVisibleRangeValues = (rangeValues) => rangeValues;
        const heatmapDefinition = {
            ...definition,
            type: "heatmap",
            xRange: columns,
            yRange: rows,
            sizeRange: values,
            dataSetsHaveTitle: false,
        };

        const chartData = chartHelpers.getHeatmapChartData(
            heatmapDefinition,
            heatmapGetters,
            colorTheme
        );
        const { labels, datasets } = chartHelpers.getColorGridChartDatasetAndLabels(
            heatmapDefinition,
            chartData
        );

        return {
            chartJsConfig: {
                type: "calendar",
                data: { labels, datasets },
                options: {
                    ...chartHelpers.CHART_COMMON_OPTIONS,
                    indexAxis: "x",
                    layout: chartHelpers.getColorGridChartLayout(heatmapDefinition, chartData),
                    scales: chartHelpers.getColorGridChartScales(heatmapDefinition, datasets, chartData),
                    plugins: {
                        title: chartHelpers.getChartTitle(
                            { ...heatmapDefinition, legendPosition: "none" },
                            getters
                        ),
                        legend: { display: false },
                        tooltip: chartHelpers.getColorGridChartTooltip(heatmapDefinition, chartData),
                        chartShowValuesPlugin: chartHelpers.getColorGridChartShowValues(
                            heatmapDefinition,
                            chartData
                        ),
                        chartColorScalePlugin: chartHelpers.getColorScaleLegend(
                            heatmapDefinition,
                            chartData
                        ),
                        background: { color: chartData.background },
                    },
                    ...eventHandlers,
                },
            },
        };
    },
};

chartTypeRegistry.add("odoo_heatmap", OdooHeatmapChart);
chartComponentRegistry.add("odoo_heatmap", chartComponentRegistry.get("heatmap"));
chartSidePanelComponentRegistry.add("odoo_heatmap", chartSidePanelComponentRegistry.get("heatmap"));
chartSubtypeRegistry.add("odoo_heatmap", {
    displayName: _t("Odoo Heatmap"),
    chartSubtype: "odoo_heatmap",
    chartType: "odoo_heatmap",
    category: "misc",
    preview: "o-spreadsheet-ChartPreview.HEATMAP_CHART",
});

patch(chartDataSourceRegistry.get("none"), {
    fromExternalDefinition() {
        return undefined;
    },
});
