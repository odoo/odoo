import { PosOrderline } from "@point_of_sale/app/models/pos_order_line";
import { formatMonetary } from "@web/views/fields/formatters";
import { patch } from "@web/core/utils/patch";
import { parseFloat } from "@web/views/fields/parsers";
import { accountTaxHelpers } from "@account/helpers/account_tax";

patch(PosOrderline.prototype, {
    get orderDisplayProductName() {
        if (this.config.default_product_id.id === this.product_id.id) {
            return {
                name: this.sale_order_line_id.name,
                attributeString: "",
            };
        }
        return super.orderDisplayProductName;
    },

    get saleDetails() {
        let down_payment_details = [];

        // FIXME: This is a hack to handle the case where the down_payment_details is a stringified JSON.
        try {
            down_payment_details = JSON.parse(this.down_payment_details);
        } catch {
            down_payment_details = this.down_payment_details;
        }
        return down_payment_details?.map?.((detail) => ({
            product_uom_qty: detail.product_uom_qty,
            product_name: detail.product_name,
            total: formatMonetary(detail.total, { currencyId: this.currency.id }),
        }));
    },
    getTaxesBeforeFiscalPosition() {
        // The taxes of the sale order line, they may differ from the product ones
        const taxes = super.getTaxesBeforeFiscalPosition(...arguments);
        return taxes && this.sale_order_line_id ? this.sale_order_line_id.tax_ids : taxes;
    },
    setUnitPrice(price) {
        if (!this.sale_order_line_id) {
            return super.setUnitPrice(price);
        }
        // Keep the full unit price of the sale order line, as the sale order doesn't round it
        this.price_unit = (isNaN(price) ? parseFloat("" + price) : Number(price)) || 0;
    },
    getBaseLine(opts = {}) {
        const extraTaxData = this.extra_tax_data;
        const quantity = "quantity" in opts ? opts.quantity : this.getQuantity();
        const storedQty = extraTaxData?.quantity;
        const signFlipped = storedQty && quantity && Math.sign(storedQty) !== Math.sign(quantity);
        if (signFlipped) {
            return super.getBaseLine({
                ...opts,
                extra_tax_data:
                    accountTaxHelpers.reverse_quantity_base_line_extra_tax_data(extraTaxData),
            });
        }
        return super.getBaseLine(opts);
    },
});
