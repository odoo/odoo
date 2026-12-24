import { ProductTemplate } from "@point_of_sale/app/models/product_template";
import { patch } from "@web/core/utils/patch";

patch(ProductTemplate.prototype, {
    get selfImageUrl() {
        if (!this.image_128) {
            return this.config.module_pos_restaurant
                ? "/pos_self_order/static/img/restaurant_placeholder.png"
                : "/pos_self_order/static/img/retail_placeholder.png";
        }
        return `/web/image/product.template/${this.id}/image_512?unique=${this.write_date}`;
    },

    get isConfigurableForSelfOrder() {
        if (this.config.self_ordering_mode !== "kiosk") {
            return this.isConfigurable();
        }
        return this.attribute_line_ids.some(
            (a) =>
                a.product_template_value_ids.length > 1 || a.attribute_id.display_type === "multi"
        );
    },

    showComboSelectionPage() {
        const selectedCombos = [];
        for (const combo of this.combo_ids) {
            const { combo_item_ids } = combo;
            if (
                combo_item_ids.length > 1 ||
                combo.qty_max > 1 ||
                combo_item_ids[0]?.product_id?.isConfigurableForSelfOrder
            ) {
                return { show: true, selectedCombos: [] };
            }
            selectedCombos.push({
                combo_item_id: combo_item_ids[0],
                qty: 1,
                configuration: {
                    attribute_custom_values: [],
                    attribute_value_ids: [],
                    price_extra: 0,
                },
            });
        }
        return { show: false, selectedCombos };
    },
});
