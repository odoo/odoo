import { registry } from "@web/core/registry";
import { graphView } from "@web/views/graph/graph_view";

export const eventSaleReportGraphView = {
    ...graphView,
    buttonTemplate: "event_sale.EventSaleReportGraphView.Buttons",
};

registry.category("views").add("event_sale_report_graph", eventSaleReportGraphView);
