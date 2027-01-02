import { RelationalModel } from "@web/model/relational_model/relational_model";
import { DynamicRecordList } from "@web/model/relational_model/dynamic_record_list";

class MrpWorkorderDynamicRecordList extends DynamicRecordList {
    get context() {
        return { ...super.context, ...this.movedWorkorderContext };
    }

    async _resequence(originalList, resModel, movedIds, targetId) {
        this.movedWorkorderContext = {
            moved_workorder_ids: originalList.filter((r) => movedIds.includes(r.id)).map((r) => r.resId),
            moved_after_workorder_id: originalList.find((r) => r.id === targetId)?.resId || false,
        };
        try {
            return await super._resequence(originalList, resModel, movedIds, targetId);
        } finally {
            delete this.movedWorkorderContext;
        }
    }
}

export class MrpWorkorderKanbanModel extends RelationalModel {
    static DynamicRecordList = MrpWorkorderDynamicRecordList;
}
