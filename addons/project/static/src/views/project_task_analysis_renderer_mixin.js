import { browser } from "@web/core/browser/browser";
import { Domain } from "@web/core/domain";

export const ProjectTaskAnalysisRendererMixin = (T) => class ProjectTaskAnalysisRendererMixin extends T {
    openView(domain, views, context) {
        const showSubtasks = JSON.parse(browser.localStorage.getItem("showSubtasks") || "false");
        if (!showSubtasks) {
            context.show_task_options = false;
        }
        for (const leaf of domain) {
            if (Array.isArray(leaf) && leaf[0] === "task_id") {
                leaf[0] = "id";
            } else if (Array.isArray(leaf) && leaf[0] === "stage_name") {
                leaf[0] = leaf[2] === false ? "stage_id" : "stage_id.name";
            }
        }
        const fieldsNotInBaseModel = ["nbr", "rating_last_value", "rating_avg", "delay_endings_days", "time_spent"];
        const newDomain = Domain.and([
            Domain.removeDomainLeaves(domain, fieldsNotInBaseModel),
            [["project_id", "!=", false]],
        ]).toList();

        this.actionService.doAction({
            context,
            domain: newDomain,
            name: "Tasks",
            res_model: "project.task",
            target: "current",
            type: "ir.actions.act_window",
            views,
        }, {
            viewType: "list",
        });
    }
}
