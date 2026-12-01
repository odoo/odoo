import { Dialog } from "@web/core/dialog/dialog";
import { Component, useProps, t } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { formatDateTime } from "@web/core/l10n/dates";
import { BadgeTag } from "@web/core/tags_list/badge_tag";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { formatMonetary } from "@web/views/fields/formatters";
import { useService } from "@web/core/utils/hooks";
import { PosOrder } from "@point_of_sale/app/models/pos_order";

const STATES = {
    draft: { label: _t("New"), color: 2 },
    paid: { label: _t("Paid"), color: 4 },
    done: { label: _t("Posted"), color: 10 },
    cancel: { label: _t("Cancelled"), color: 9 },
};

export class OrderDetailsDialog extends Component {
    static components = { Dialog, BadgeTag };
    static template = "point_of_sale.OrderDetailsDialog";
    props = useProps({
        order: t.instanceOf(PosOrder),
        editPayment: t.function(),
        close: t.function(),
    });

    setup() {
        this.pos = usePos();
        this.states = STATES;
        this.ui = useService("ui");
    }

    get title() {
        return _t("Order Details: ") + this.props.order.tracking_number;
    }

    formatDateTime(dt) {
        return formatDateTime(dt);
    }

    formatCurrency(amount) {
        return formatMonetary(amount, { currencyId: this.props.order.currency.id });
    }

    getOrderFields() {
        const order = this.props.order;
        return [
            {
                id: "session",
                label: _t("Session"),
                value: order.session_id?.name,
                condition: !!order.session_id?.name,
            },
            {
                id: "origin",
                label: _t("Origin"),
                value: _t("Point of Sale"),
                condition: order.source === "pos",
            },
            {
                id: "order_reference",
                label: _t("Order Reference"),
                value: order.name,
                condition: !!order.name,
            },
            {
                id: "receipt_number",
                label: _t("Receipt Number"),
                value: order.pos_reference,
                condition: !!order.pos_reference,
            },
            {
                id: "served_by",
                label: _t("Served By"),
                value: order.user_id?.name,
                condition: !!order.user_id?.name,
            },
            {
                id: "customer",
                label: _t("Customer"),
                value: order.partner_id?.name,
                condition: !!order.partner_id?.name,
            },
            {
                id: "order_time",
                label: _t("Order Time"),
                value: this.formatDateTime(order.date_order),
                condition: !!order.date_order,
            },
        ];
    }

    getCustomerFields() {
        const order = this.props.order;
        const partner = order.partner_id;
        let address = "";
        let name = order.floatingOrderName;
        let email = order.email;
        let phone = order.mobile;
        if (partner) {
            address = [
                partner.street,
                partner.street2,
                partner.zip && partner.city,
                partner.country_id?.name,
            ]
                .filter(Boolean)
                .join(", ");
            name = partner.name || name;
            email ||= partner.email;
            phone ||= partner.phone;
        }
        return [
            { id: "name", label: _t("Name"), value: name, condition: !!name },
            { id: "email", label: _t("Email"), value: email, condition: !!email },
            { id: "phone", label: _t("Phone"), value: phone, condition: !!phone },
            { id: "address", label: _t("Address"), value: address, condition: !!address },
        ];
    }
}
