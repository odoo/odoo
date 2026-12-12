import { ActivityViewPlugin } from "@mail/views/web/activity/activity_view";
import { CrmControlPanel } from "@crm/views/crm_control_panel";
import { CrmSearchModel } from "@crm/views/crm_search_model";
import { viewRegistry } from "@web/views/view_plugin";

export class CrmActivityViewPlugin extends ActivityViewPlugin {
    static ControlPanel = CrmControlPanel;
    static SearchModel = CrmSearchModel;
}

viewRegistry.add("crm_activity", CrmActivityViewPlugin);
