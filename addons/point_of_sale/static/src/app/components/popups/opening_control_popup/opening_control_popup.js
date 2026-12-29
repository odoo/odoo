import { useService } from "@web/core/utils/hooks";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { MoneyDetailsPopup } from "@point_of_sale/app/components/popups/money_details_popup/money_details_popup";
import { Component, proxy, useProps, t } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { Dialog } from "@web/core/dialog/dialog";
import { ConnectionLostError } from "@web/core/network/rpc";
import { CashInput } from "@point_of_sale/app/components/inputs/input/cash_input/cash_input";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

class CustomDialog extends Dialog {
    onEscape() {}
}

export class OpeningControlPopup extends Component {
    static template = "point_of_sale.OpeningControlPopup";
    static components = { Dialog: CustomDialog, CashInput };
    props = useProps({
        close: t.function(),
    });

    setup() {
        this.moneyDetails = null;
        this.pos = usePos();
        this.dialog = useService("dialog");
        const initialOpeningCash = this.pos.accessRight.canSeeExpectedCash
            ? this.pos.config._last_opening_balance || 0
            : 0;
        this.state = proxy({
            notes: "",
            openingCash: this.pos.formatCurrency(
                initialOpeningCash,
                this.pos.config.currency_id.id,
                { noSymbol: true }
            ),
        });
        this.ui = this.pos.ui;
        this.ordersByPreset = this.pos.config._order_count_by_preset || [];
    }
    get orderCount() {
        return this.ordersByPreset.reduce((total, preset) => total + preset.count, 0);
    }
    async confirm() {
        // queue only when known offline, so the reconnect loop is sure to replay it
        const queue = this.pos.data.network.offline;
        try {
            await this.pos.data.callRelated(
                "pos.session",
                "set_opening_control",
                [
                    this.pos.session.id,
                    this.pos.parseCurrency(this.state.openingCash),
                    this.state.notes,
                ],
                {},
                queue
            );
        } catch (error) {
            if (error instanceof ConnectionLostError) {
                this.dialog.add(AlertDialog, {
                    title: _t("Connection Lost"),
                    body: _t("The register cannot be opened while offline. Please try again."),
                });
                return;
            }
            return this.pos.reloadIfSessionDeleted(error);
        }
        this.pos.session.state = "opened";
        this.props.close();
    }
    async openDetailsPopup() {
        const action = _t("Cash control - opening");
        await this.pos.openCashbox(action);
        this.dialog.add(MoneyDetailsPopup, {
            moneyDetails: this.moneyDetails,
            action: action,
            getPayload: (payload) => {
                if (payload) {
                    const { total, moneyDetails, moneyDetailsNotes } = payload;
                    this.state.openingCash = this.pos.formatCurrency(
                        total,
                        this.pos.config.currency_id.id,
                        {
                            noSymbol: true,
                        }
                    );
                    if (moneyDetailsNotes) {
                        this.state.notes = moneyDetailsNotes;
                    }
                    this.moneyDetails = moneyDetails;
                }
            },
            context: "Opening",
        });
    }
    handleInputChange() {
        if (!this.pos.isValidFloat(this.state.openingCash)) {
            return;
        }
        this.state.notes = "";
    }
    handleInputBlur() {
        const parsed = this.pos.parseCurrency(this.state.openingCash);
        this.state.openingCash = this.pos.formatCurrency(parsed, this.pos.config.currency_id.id, {
            noSymbol: true,
        });
    }
    get cashMethodCount() {
        return this.pos.config.payment_method_ids.filter((pm) => pm.type === "cash").length;
    }
}
