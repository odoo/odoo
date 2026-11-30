import { t } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { CartLine } from "@website_sale/components/cart_lines/cart_line/cart_line";

patch(CartLine, {
    cartLineProps: {
        ...CartLine.cartLineProps,
        show_coupon_code: t.boolean().optional(false),
        // Only for the lines showing their coupon code.
        coupon_code: t.string().optional(),
        coupon_expiration_date: t.or([t.string(), t.literal(false)]).optional(),
        // Only for the reward lines.
        reward_type: t.string().optional(),
    },
});
