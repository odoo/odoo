import { ProductProduct } from "@point_of_sale/app/models/product_product";
import { patch } from "@web/core/utils/patch";

patch(ProductProduct.prototype, {
    get selfImageUrl() {
        return this.product_tmpl_id.image_128
            ? `/web/image/product.product/${this.id}/image_512?unique=${this.write_date}`
            : this.product_tmpl_id.selfImageUrl;
    },
});
