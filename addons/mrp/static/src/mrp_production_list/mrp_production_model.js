import { DynamicRecordList } from "@web/model/relational_model/dynamic_record_list";
import { RelationalModel } from "@web/model/relational_model/relational_model";

class MrpProductionRecordList extends DynamicRecordList {
    get context() {
        return { ...super.context, resequence_moved_ids: this.movedResIds };
    }

    _resequence(originalList, resModel, movedIds, _targetId) {
        const [groupBy] = this.model.root.groupBy;
        if (!groupBy || groupBy.startsWith("date_start")) {
            this.movedResIds = originalList.filter((r) => movedIds.includes(r.id)).map((r) => r.resId);
        }
        return super._resequence(...arguments);
    }
}

export class MrpProductionModel extends RelationalModel {
    static DynamicRecordList = MrpProductionRecordList;
}
