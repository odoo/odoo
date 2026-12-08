import { KanbanRenderer } from "@web/views/kanban/kanban_renderer";
import { MrpProductionKanbanHeader } from "./mrp_production_kanban_header";
import { MrpProductionKanbanRecord } from "./mrp_production_kanban_record";

export class MrpProductionKanbanRenderer extends KanbanRenderer {
    static components = {
        ...KanbanRenderer.components,
        KanbanHeader: MrpProductionKanbanHeader,
        KanbanRecord: MrpProductionKanbanRecord,
    };
}
