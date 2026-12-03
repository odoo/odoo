import { _t } from "@web/core/l10n/translation";
import { Component, proxy, useProps, t, usePlugin } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { useService } from "@web/core/utils/hooks";
import { useTrackedAsync } from "@point_of_sale/app/hooks/hooks";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { isValidEmail, isValidPhone } from "@point_of_sale/utils";
import { PosOrder } from "@point_of_sale/app/models/pos_order";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";

export class SendReceiptPopup extends Component {
    static template = "point_of_sale.SendReceiptPopup";
    static components = { Dialog };
    props = useProps({
        order: t.instanceOf(PosOrder),
        close: t.function(),
    });

    setup() {
        this.pos = usePos();
        this.ui = this.pos.ui;
        this.dialog = useService("dialog");
        this.notification = usePlugin(NotificationPlugin);
        const partner = this.order.getPartner();
        const email = partner?.invoice_emails || partner?.email || "";
        this.state = proxy({
            email: email,
            phone: partner?.phone || "",
        });
        if (partner?.phone && this.showPhoneInput()) {
            this.loadFormattedPhone(partner);
        }
        this.sendReceipt = useTrackedAsync(this._sendReceiptToCustomer.bind(this));
    }

    async loadFormattedPhone(partner) {
        const result = await this.pos.data.silentCall("res.partner", "read", [
            [partner.id],
            ["phone_formatted"],
        ]);
        const formattedPhone = result[0]?.phone_formatted;
        if (formattedPhone && this.state.phone === partner.phone) {
            this.state.phone = formattedPhone;
        }
    }

    actionSendReceiptOnEmail() {
        this.sendReceipt.call({
            action: "action_send_receipt",
            destination: this.state.email,
            name: "Email",
        });
    }

    get title() {
        return _t("Send receipt");
    }

    get order() {
        return this.props.order;
    }

    get isValidEmail() {
        return isValidEmail(this.state.email);
    }

    get isValidPhone() {
        return isValidPhone(this.state.phone);
    }

    async _sendReceiptToCustomer({ action, destination }) {
        if (!this.order.isSynced) {
            this.dialog.add(ConfirmationDialog, {
                title: _t("Unsynced order"),
                body: _t(
                    "This order is not yet synced to server. Make sure it is synced then try again."
                ),
                showReloadButton: true,
            });
            return Promise.reject();
        }

        try {
            await this.pos.data.call("pos.order", action, [[this.order.id], destination]);

            const successMessage = this.order.is_singly_invoiced
                ? _t("Receipt and invoice sent successfully")
                : _t("Receipt sent successfully");

            this.notification.add(successMessage, { type: "success" });
            this.props.close();
        } catch (error) {
            this.notification.add(_t("Sending failed. Please try again."), {
                type: "danger",
            });
            throw error;
        }
    }

    get sendList() {
        const list = [
            {
                inputClass: "send-receipt-email-input",
                buttons: [
                    {
                        click: () => this.actionSendReceiptOnEmail(),
                        status:
                            this.sendReceipt.lastArgs?.[0]?.name == "Email" &&
                            this.sendReceipt.status,
                        icon: "send",
                        iconClass: "oi-filled",
                        disabled: () => !this.isValidEmail,
                    },
                ],
                placeholder: _t("Email"),
                model: "email",
                show: () => true,
            },
            {
                inputClass: "send-receipt-phone-input",
                buttons: [],
                placeholder: _t("Phone"),
                model: "phone",
                show: () => this.showPhoneInput(),
            },
        ];
        return list;
    }

    showPhoneInput() {
        return false;
    }
}
