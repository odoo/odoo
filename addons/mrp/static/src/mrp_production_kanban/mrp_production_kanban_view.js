import { registry } from "@web/core/registry";
import { kanbanView } from "@web/views/kanban/kanban_view";
import { MrpProductionModel } from "@mrp/mrp_production_list/mrp_production_model";
import { MrpProductionKanbanRenderer } from "./mrp_production_kanban_renderer";

export const mrpProductionKanbanView = {
    ...kanbanView,
    Model: MrpProductionModel,
    Renderer: MrpProductionKanbanRenderer,
};

registry.category("views").add("mrp_production_kanban", mrpProductionKanbanView);
