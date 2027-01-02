import { registry } from "@web/core/registry";
import { hrTimesheetGraphView } from "../timesheet_graph/timesheet_graph_view";
import { TimesheetAnalysisGraphModel } from "./timesheet_analysis_graph_model";

export const timesheetAnalysisGraphView = {
    ...hrTimesheetGraphView,
    Model: TimesheetAnalysisGraphModel,
};

registry.category("views").add("timesheet_analysis_graph_view", timesheetAnalysisGraphView);
