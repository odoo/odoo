import { ActivityViewPlugin } from "@mail/views/web/activity/activity_view";

import { ProjectTaskControlPanel } from "../project_task_control_panel/project_task_control_panel";
import { ProjectTaskActivityModel } from "./project_task_activity_model";
import { viewRegistry } from "@web/views/view_plugin";

export class ProjectTaskActivityViewPlugin extends ActivityViewPlugin {
    static ControlPanel = ProjectTaskControlPanel;
    static Model = ProjectTaskActivityModel;
}

viewRegistry.add("project_task_activity", ProjectTaskActivityViewPlugin);
