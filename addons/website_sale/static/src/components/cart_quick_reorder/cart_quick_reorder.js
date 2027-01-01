import {
    Component,
    onWillStart,
    providePlugins,
    proxy,
    signal,
    t,
    useListener,
    useOnChange,
    useProps,
    usePlugin,
} from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { KeepLast } from "@web/core/utils/concurrency";
import { session } from "@web/session";
import { OrderHistoryLine } from "./order_history_line/order_history_line";
import { CartPlugin } from "@website_sale/services/cart_plugin";

export class CartQuickReorder extends Component {
    static template = "website_sale.CartQuickReorder";
    static components = { OrderHistoryLine };
    props = useProps({ templateData: t.object() });
    offCanvasRef = signal.ref();

    setup() {
        providePlugins([CartPlugin]);
        this.cart = usePlugin(CartPlugin);
        // The order history is only loaded when the sidebar opens: `null` until then
        this.state = proxy({ orderHistory: null });
        this.isOpen = false;
        this.keepLast = new KeepLast();
        onWillStart(async () => await this.cart.loadCart());

        useListener(this.offCanvasRef, "show.bs.offcanvas", () => {
            this.isOpen = true;
            this.loadOrderHistory();
        });
        useListener(this.offCanvasRef, "hidden.bs.offcanvas", () => {
            this.isOpen = false;
        });
        // The order history leaves out the products of the cart: load it again when they change
        // while the sidebar is open, i.e. after a reorder, and close it once it's empty.
        useOnChange(
            () => [...(this.cart.state.lines.product_ids ?? [])],
            () => {
                if (this.isOpen) {
                    this.loadOrderHistory({ closeIfEmpty: true });
                }
            },
            { initialRun: false }
        );
    }

    /**
     * Whether the customer has no order history to reorder from: the public users, and the
     * customers without confirmed orders.
     *
     * @returns {Boolean}
     */
    get isDisabled() {
        return session.is_public || !this.cart.state.has_order_history;
    }

    get quickReorderTooltip() {
        if (session.is_public) {
            return _t("Login to reorder");
        } else if (!this.cart.state.has_order_history) {
            return this.noHistoryMessage;
        }
        return "";
    }

    get noHistoryMessage() {
        return _t("No previous products available for reorder.");
    }

    /**
     * Load the order history of the customer, without the products of the cart.
     *
     * @param {Object} [options]
     * @param {Boolean} [options.closeIfEmpty=false] - Whether to close the sidebar if the order
     *      history is empty, e.g. once its last product was reordered.
     * @returns {Promise<void>}
     */
    async loadOrderHistory({ closeIfEmpty = false } = {}) {
        const { order_history } = await this.keepLast.add(this.cart.fetchOrderHistory());
        this.state.orderHistory = order_history;
        if (closeIfEmpty && !order_history.length) {
            Offcanvas.getInstance(this.offCanvasRef())?.hide();
        }
    }
}
