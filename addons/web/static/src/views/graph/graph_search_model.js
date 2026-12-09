import { SearchModel } from "@web/search/search_model";

export class GraphSearchModel extends SearchModel {
    _getSearchItemGroupBys(activeItem, { forIrFilter } = {}) {
        const { searchItemId } = activeItem;
        const { context, type } = this.searchItems[searchItemId];
        if (!forIrFilter && type === "favorite" && context.graph_groupbys) {
            return context.graph_groupbys;
        }
        return super._getSearchItemGroupBys(...arguments);
    }
}
