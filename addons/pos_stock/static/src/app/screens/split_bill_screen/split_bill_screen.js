import { patch } from "@web/core/utils/patch";
import { SplitBillScreen } from "@point_of_sale/app/screens/split_bill_screen/split_bill_screen";

patch(SplitBillScreen.prototype, {
    _prepareSplitLineValues(line, split) {
        const values = super._prepareSplitLineValues(...arguments);
        // line.raw carries pack_lot_ids: created as-is, the new line would reconnect the
        // original's lots and leave the rest with none. A serial identifies one unit, so
        // move one per split unit; a lot covers the whole line, so copy its name.
        if (line.product_id.tracking === "serial") {
            values.pack_lot_ids = line.pack_lot_ids
                .slice(0, this.qtyTracker[line.uuid])
                .map((lot) => ["link", lot]);
        } else if (line.product_id.tracking === "lot") {
            values.pack_lot_ids = line.pack_lot_ids.map((lot) => [
                "create",
                { lot_name: lot.lot_name },
            ]);
        }
        return values;
    },
});
