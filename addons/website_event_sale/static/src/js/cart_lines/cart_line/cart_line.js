import { t } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { CartLine } from "@website_sale/js/cart_lines/cart_line/cart_line";

patch(CartLine, {
    cartLineProps: {
        ...CartLine.cartLineProps,
        // The lines sold with an event ticket follow its attendees: they can't be removed alone.
        is_sold_with_event_ticket: t.boolean().optional(false),
    },
});
