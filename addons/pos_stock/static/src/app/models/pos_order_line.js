import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { formatFloat, range } from "@web/core/utils/numbers";
import { PosOrderline } from "@point_of_sale/app/models/pos_order_line";

patch(PosOrderline.prototype, {
    get pickingType() {
        return this.models["stock.picking.type"].getFirst();
    },

    getPackLotLinesToEdit(isAllowOnlyOneLot) {
        const currentPackLotLines = this.pack_lot_ids;
        let nExtraLines = Math.abs(this.qty) - currentPackLotLines.length;
        nExtraLines = Math.ceil(nExtraLines);
        nExtraLines = nExtraLines > 0 ? nExtraLines : 1;
        const tempLines = currentPackLotLines
            .map((lotLine) => ({
                id: lotLine.id,
                text: lotLine.lot_name,
            }))
            .concat(range(nExtraLines).map(() => ({ text: "" })));
        return isAllowOnlyOneLot ? [tempLines[0]] : tempLines;
    },

    // What if a number different from 1 (or -1) is specified
    // to an orderline that has product tracked by lot? Lot tracking (based
    // on the current implementation) requires that 1 item per orderline is
    // allowed.
    async editPackLotLines(editedPackLotLines) {
        if (!editedPackLotLines) {
            return;
        }
        this.setPackLotLines(editedPackLotLines);
        this.order_id.selectOrderline(this);
    },

    setPackLotLines({ modifiedPackLotLines, newPackLotLines, setQuantity = true }) {
        const lotLinesToRemove = [];

        for (const lotLine of this.pack_lot_ids) {
            const modifiedLotName = modifiedPackLotLines[lotLine.id];
            if (modifiedLotName) {
                lotLine.lot_name = modifiedLotName;
            } else {
                lotLinesToRemove.push(lotLine);
            }
        }

        // Remove those that needed to be removed.
        for (const lotLine of lotLinesToRemove) {
            lotLine.delete();
        }

        for (const newLotLine of newPackLotLines) {
            this.models["pos.pack.operation.lot"].create({
                lot_name: newLotLine.lot_name,
                pos_order_line_id: this,
            });
        }

        // Set the qty of the line based on number of pack lots.
        if (!this.product_id.to_weight && setQuantity && this.product_id.tracking === "serial") {
            this.setQuantityByLot();
        }
    },

    recomputeUnitPrice() {
        const productTemplate = this.product_id.product_tmpl_id;
        if (this.isLotTracked()) {
            const related_lines = [];
            const price = productTemplate.getPrice(
                this.order_id.pricelist_id,
                this.getQuantity(),
                this.getPriceExtra(),
                false,
                this.product_id,
                this,
                related_lines
            );
            related_lines
                .filter((line) => line.price_type === "original")
                .forEach((line) => line.setUnitPrice(price));
        } else {
            super.recomputeUnitPrice();
        }
    },

    setQuantityByLot() {
        var valid_lots_quantity = this.pack_lot_ids.length;
        if (this.qty < 0) {
            valid_lots_quantity = -valid_lots_quantity;
        }
        this.setQuantity(valid_lots_quantity, !!this.combo_parent_id);
    },

    hasValidProductLot() {
        const valid_product_lot = this.pack_lot_ids;
        if (this.product_id.tracking === "lot" && valid_product_lot.length > 1) {
            const lotsQty = [...this.getQtyByLotName().values()].reduce((sum, qty) => sum + qty, 0);
            return this.models["decimal.precision"]
                .find((dp) => dp.name === "Product Unit")
                .equal(lotsQty, Math.abs(this.qty));
        }
        const lotsRequired = this.product_id.tracking == "serial" ? Math.abs(this.qty) : 1;
        return lotsRequired === valid_product_lot.length;
    },

    canBeMergedWith(orderline) {
        const canBeMergedWith = super.canBeMergedWith(orderline);
        const getLotName = (line) => line.pack_lot_ids[0]?.lot_name;
        return (
            canBeMergedWith && (!this.isLotTracked() || getLotName(this) === getLotName(orderline))
        );
    },

    isLotTracked() {
        return (
            this.product_id.tracking === "lot" &&
            (this.pickingType.use_create_lots || this.pickingType.use_existing_lots)
        );
    },

    merge(orderline) {
        super.merge(orderline);
        // Merge pack_lot_ids uniquely to avoid duplicates
        const existingLotNames = new Set(this.pack_lot_ids.map((l) => l.lot_name));
        const uniqueNewLots = orderline.pack_lot_ids.filter(
            (lot) => !existingLotNames.has(lot.lot_name)
        );
        this.update({
            pack_lot_ids: [["link", ...uniqueNewLots]],
        });
    },

    // Same rule as pos.order.line._get_qty_by_lot_name
    getQtyByLotName() {
        let qtyLeft = Math.abs(this.qty);
        const qtyByLotName = new Map();
        for (const packLot of this.pack_lot_ids) {
            if (!packLot.lot_name) {
                continue;
            }
            const lotQty = Math.min(
                this.product_id.tracking === "serial" ? 1 : packLot.qty || qtyLeft,
                qtyLeft
            );
            qtyByLotName.set(packLot.lot_name, (qtyByLotName.get(packLot.lot_name) || 0) + lotQty);
            qtyLeft -= lotQty;
        }
        return qtyByLotName;
    },

    get packLotLines() {
        return this.getPackLotLines();
    },

    getPackLotLines({ showRefunded = false } = {}) {
        const trackingStr = this.product_id.tracking === "lot" ? _t("Lot") : _t("SN");
        if (this.product_id.tracking !== "lot" || !(this.pack_lot_ids?.length > 1)) {
            return this.pack_lot_ids?.map((l) => `${trackingStr} ${l.lot_name}`);
        }
        const refundedQtyByLotName = showRefunded ? this.getRefundedQtyByLotName() : new Map();
        return [...this.getQtyByLotName()].map(([lotName, qty]) => {
            const lotLine = `${trackingStr} ${lotName} × ${this.formatLotQty(qty)}`;
            const refundedQty = refundedQtyByLotName.get(lotName);
            if (!refundedQty) {
                return lotLine;
            }
            return `${lotLine} ${_t("(%(qty)s refunded)", {
                qty: this.formatLotQty(refundedQty),
            })}`;
        });
    },

    getRefundedQtyByLotName() {
        const refundedQtyByLotName = new Map();
        for (const refundLine of this.refund_orderline_ids || []) {
            if (refundLine.order_id?.state === "cancel") {
                continue;
            }
            for (const [lotName, qty] of refundLine.getQtyByLotName()) {
                refundedQtyByLotName.set(lotName, (refundedQtyByLotName.get(lotName) || 0) + qty);
            }
        }
        return refundedQtyByLotName;
    },

    formatLotQty(qty) {
        const { digits } = this.models["decimal.precision"].find(
            (dp) => dp.name === "Product Unit"
        );
        return formatFloat(qty, { digits: [69, digits], trailingZeros: false });
    },
});
