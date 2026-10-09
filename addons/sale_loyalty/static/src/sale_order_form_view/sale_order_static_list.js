import { SaleOrderFormStaticList } from "@sale/model/static_list";
import { patch } from "@web/core/utils/patch";

patch(SaleOrderFormStaticList.prototype, {
    shouldPropagateQuantity(line, sectionRecord) {
        return super.shouldPropagateQuantity(line, sectionRecord) && !line.data.is_reward_line;
    },
});
