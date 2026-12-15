import { KanbanRenderer } from "@web/views/kanban/kanban_renderer";
import { MrpProductionKanbanHeader } from "./mrp_production_kanban_header";
import { MrpProductionKanbanRecord } from "./mrp_production_kanban_record";

export class MrpProductionKanbanRenderer extends KanbanRenderer {
    static components = {
        ...KanbanRenderer.components,
        KanbanHeader: MrpProductionKanbanHeader,
        KanbanRecord: MrpProductionKanbanRecord,
    };

    isMovableField(field) {
        return field.name === "date_start" || super.isMovableField(field);
    }

    async sortRecordDrop(dataRecordId, params) {
        await super.sortRecordDrop(dataRecordId, params);
        // date_start changed server side, which impacts other fields (e.g. is_delayed)
        await this.props.list.model.load();
    }
}
