import { Component, onWillStart, providePlugins, proxy, t, useProps, usePlugin } from "@odoo/owl";
import { location } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { CartPlugin } from "@website_sale/js/cart_plugin";

export class CartTotal extends Component {
    static template = "website_sale.CartTotal";
    props = useProps({
        templateData: t.object(),
        fromConfirmationPage: t.boolean(),
        hidePromotions: t.boolean(),
    });
    notifications = usePlugin(NotificationPlugin);

    setup() {
        providePlugins([CartPlugin]);
        this.cart = usePlugin(CartPlugin);
        this.state = proxy({
            promoCode: "",
        });
        this.promoInputLabel = _t("Discount code...");
        onWillStart(
            async () =>
                await this.cart.loadCart({ fromConfirmationPage: this.props.fromConfirmationPage })
        );
    }

    get data() {
        return this.cart.state.totals;
    }

    /**
     * Whether the untaxed amount of the order should be shown.
     *
     * @returns {Boolean}
     */
    get showUntaxedAmount() {
        return this.data.show_untaxed_amount;
    }

    /**
     * Whether the tax amounts of the order should be shown.
     *
     * @returns {Boolean}
     */
    get showTaxLines() {
        return this.data.show_tax_lines;
    }

    /**
     * Whether the total amount of the order should be shown.
     *
     * @returns {Boolean}
     */
    get showTotal() {
        return this.data.show_total;
    }

    updatePromoCode(value) {
        this.state.promoCode = value;
    }

    async applyPromoCode() {
        const data = await rpc("/shop/code/apply", {
            code: this.state.promoCode,
        });
        if (data.message) {
            this.notifications.add(data.message, {
                type: data.success ? "success" : "danger",
            });
        }
        if (data.success) {
            if (data.cart_data.currency_id !== this.cart.state.currency_id) {
                // The rest of the page, e.g. the express checkout, is still in the old currency
                location.reload();
                return;
            }
            await this.cart.refreshCart(data);
        }
        this.state.promoCode = "";
    }
}
