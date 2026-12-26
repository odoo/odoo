import { patch } from "@web/core/utils/patch";
import { ControlButtons } from "@point_of_sale/app/screens/product_screen/control_buttons/control_buttons";
import { SelectCreateDialog } from "@web/views/view_dialogs/select_create_dialog";
import { _t } from "@web/core/l10n/translation";

patch(ControlButtons.prototype, {
    onClickQuotation() {
        const context = this.getSaleOrderCreateDialogContext();
        let domain = this.getSaleOrderCreateDialogDomain();
        this.dialog.add(SelectCreateDialog, {
            resModel: "sale.order",
            title: _t("Quotation/Order"),
            noCreate: true,
            multiSelect: false,
            domain,
            context: context,
            onSelected: async (resIds) => {
                await this.pos.onClickSaleOrder(resIds[0]);
            },
        });
    },

    getSaleOrderCreateDialogContext() {
        const context = {};
        if (this.partner) {
            context["search_default_partner_id"] = this.partner.id;
        }
        return context;
    },

    getSaleOrderCreateDialogDomain() {
        let domain = [
            ["state", "!=", "cancel"],
            ["invoice_status", "!=", "invoiced"],
            ["currency_id", "=", this.pos.currency.id],
            // A down payment still has to be deducted when settling the order, and
            // amount_unpaid is floored at 0 so zero/negative orders must be kept too
            "|",
            "|",
            ["amount_unpaid", ">", 0],
            ["amount_total", "<=", 0],
            [
                "order_line",
                "any",
                [
                    ["is_downpayment", "=", true],
                    ["qty_to_invoice", "<", 0],
                ],
            ],
        ];
        const saleOrderIds = this.pos
            .getOrder()
            ?.lines?.map((l) => l.sale_order_origin_id?.id)
            .filter(Boolean);
        if (saleOrderIds?.length) {
            domain = [...domain, ["id", "not in", saleOrderIds]];
        }
        return domain;
    },

});
