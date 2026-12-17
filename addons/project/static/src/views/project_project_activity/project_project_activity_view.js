import { ActivityViewPlugin } from "@mail/views/web/activity/activity_view";

import { ProjectActivityModel } from "./project_project_activity_model";
import { viewRegistry } from "@web/views/view_plugin";

export class ProjectProjectActivityViewPlugin extends ActivityViewPlugin {
    static Model = ProjectActivityModel;
}

viewRegistry.add("project_project_activity", ProjectProjectActivityViewPlugin);
