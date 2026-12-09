import { formatDate } from "@web/core/l10n/dates";
import { formatFloat } from "@web/views/fields/formatters";
import { Component, markup, signal, t, useProps, usePlugin } from "@odoo/owl";
import { ORM } from "@web/core/orm_plugin";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";
import { LeadDaysWidget } from "@stock/widgets/json_widget";
import { usePopover } from "@web/core/popover/popover_hook";

export class ForecastedHeader extends Component {
    static template = "stock.ForecastedHeader";
    props = useProps({
        docs: t.object(),
        openView: t.function(),
    });

    setup() {
        this.orm = usePlugin(ORM);
        this.action = usePlugin(ActionPlugin);
        this.popover = usePopover(LeadDaysWidget, { position: "bottom" });
        this.leadTimeRef = signal.ref();
        this._formatFloat = (num) => formatFloat(num, { digits: [0, this.props.docs.precision] });
    }

    openPopover() {
        if (!this.popover.isOpen()) {
            this.popover.open(this.leadTimeRef(), { leadDaysDescription: this.leadTime.details });
        }
    }

    async _onClickInventory(){
        const productIds = this.props.docs.product_variants_ids;
        const action = await this.orm.call('product.product', 'action_open_quants', [productIds]);
        if (action.help) {
            action.help = markup(action.help);
        }
        return this.action.doAction(action);
    }

    get products() {
        return this.props.docs.product;
    }

    get leadTime() {
        if (!this.products || this.products.length === 0) {
            return null;
        }
        const productsArray = Object.values(this.products || {});
        const leadTime = productsArray.reduce((minProduct, p) => {
            if (
            !minProduct ||
            (p.leadtime && p.leadtime.total_delay < (minProduct.leadtime?.total_delay ?? Infinity))
            ) {
            return p;
            }
            return minProduct;
        }, null).leadtime;
        const today = luxon.DateTime.now();
        leadTime.today = formatDate(today);
        leadTime.earliestPossibleArrival = formatDate(today.plus({ days: leadTime.total_delay }));
        return leadTime;
    }

    get leadTimeShort() {
        let short = " " + (this.leadTime.total_delay) + " days";
        if (this.leadTime.total_delay != 0) {
            short += " (" + this.leadTime.earliestPossibleArrival + ")";
        }
        return short;
    }

    get quantityOnHand() {
        return Object.values(this.products).reduce((sum, product) => sum + product.quantity_on_hand, 0);
    }

    get incomingQty() {
        return Object.values(this.products).reduce((sum, product) => sum + product.incoming_qty, 0);
    }

    get outgoingQty() {
        return Object.values(this.products).reduce((sum, product) => sum + product.outgoing_qty, 0);
    }

    get virtualAvailable() {
        return Object.values(this.products).reduce((sum, product) => sum + product.virtual_available, 0);
    }

    get uom() {
        return Object.values(this.products)[0].uom;
    }
}
