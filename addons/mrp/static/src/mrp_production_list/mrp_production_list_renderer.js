import { MrpLoadSamplesListRenderer } from "@mrp/views/mrp_load_samples/mrp_load_samples_views";

export class MrpProductionListRenderer extends MrpLoadSamplesListRenderer {
    get canResequenceRows() {
        // Allow resequencing under strict conditions (all of them fulfilled by default when opening the view)
        const { isGrouped, orderBy } = this.props.list;
        const [first, second] = orderBy;
        return (
            this.props.list.canResequence() &&
            !this.props.readonly &&
            !isGrouped &&
            first?.name === "date_start" &&
            first.asc &&
            second?.name === "sequence" &&
            second.asc
        );
    }

    async sortDrop(dataRowId, params) {
        await super.sortDrop(dataRowId, params);
        // date_start changed server side, which impacts other fields (e.g. is_delayed)
        await this.props.list.model.load();
    }
}
