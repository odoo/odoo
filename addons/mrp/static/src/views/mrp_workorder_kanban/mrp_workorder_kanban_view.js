/** @odoo-module **/

import { registry } from "@web/core/registry";
import { kanbanView } from "@web/views/kanban/kanban_view";
import { MrpWorkorderKanbanRenderer } from "./mrp_workorder_kanban_renderer";
import { MrpWorkorderKanbanModel } from "./mrp_workorder_kanban_model";

export const mrpWorkorderKanbanView = {
    ...kanbanView,
    Model: MrpWorkorderKanbanModel,
    Renderer: MrpWorkorderKanbanRenderer,
};

registry.category("views").add("mrp_workorder_kanban", mrpWorkorderKanbanView);
