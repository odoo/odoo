import { SearchModel } from "@web/search/search_model";

export class PivotSearchModel extends SearchModel {
    _getSearchItemGroupBys(activeItem, { forIrFilter } = {}) {
        const { searchItemId } = activeItem;
        const { context, type } = this.searchItems[searchItemId];
        if (!forIrFilter && type === "favorite" && context.pivot_row_groupby) {
            return context.pivot_row_groupby;
        }
        return super._getSearchItemGroupBys(...arguments);
    }
}
