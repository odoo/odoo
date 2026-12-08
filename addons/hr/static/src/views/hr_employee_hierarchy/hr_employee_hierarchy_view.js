import { viewRegistry } from "@web/views/view_plugin";

import { HierarchyViewPlugin } from "@web_hierarchy/hierarchy_view";
import { HrEmployeeHierarchyRenderer } from "./hr_employee_hierarchy_renderer";
import { HrEmployeeHierarchyModel } from "./hr_employee_hierarchy_model";

export class HrEmployeeHierarchyViewPlugin extends HierarchyViewPlugin {
    Model = HrEmployeeHierarchyModel;
    Renderer = HrEmployeeHierarchyRenderer;
}

viewRegistry.add("hr_employee_hierarchy", HrEmployeeHierarchyViewPlugin);
