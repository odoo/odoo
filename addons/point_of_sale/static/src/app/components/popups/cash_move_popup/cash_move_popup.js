import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { Component, onWillStart, proxy, useProps, t } from "@odoo/owl";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { CashMoveListPopup } from "@point_of_sale/app/components/popups/cash_move_popup/cash_move_list_popup/cash_move_list_popup";
import { Dialog } from "@web/core/dialog/dialog";
import { useAsyncLockedMethod } from "@point_of_sale/app/hooks/hooks";
import { makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { NumberPopup } from "@point_of_sale/app/components/popups/number_popup/number_popup";
import { CashInput } from "@point_of_sale/app/components/inputs/input/cash_input/cash_input";
import { logPosMessage } from "@point_of_sale/app/utils/pretty_console_log";

const { DateTime } = luxon;

export class CashMovePopup extends Component {
    static template = "point_of_sale.CashMovePopup";
    static components = { Dialog, CashInput };
    props = useProps({
        confirmKey: t.string().optional(),
        close: t.function(),
        getPayLoad: t.function().optional(),
    });
    setup() {
        super.setup();
        this.notification = useService("notification");
        this.pos = usePos();
        this.dialog = useService("dialog");
        this.state = proxy({
            /** @type {'in'|'out'} */
            type: "out",
            amount: "",
            reason: "",
            cashMoves: [],
        });
        this.confirm = useAsyncLockedMethod(this.confirm.bind(this));
        this.ui = this.pos.ui;
        onWillStart(() => {
            this.loadCashMoves();
        });
    }

    get partnerId() {
        return this.pos.user.partner_id.id;
    }

    async loadCashMoves() {
        try {
            this.state.cashMoves = await this.pos.data.call("pos.session", "get_cash_in_out_list", [
                this.pos.session.id,
            ]);
        } catch (e) {
            logPosMessage(e);
        }
    }

    getMessage(formattedAmount) {
        return `${_t("Cash")} ${_t(this.state.type)} - ${_t("Amount")}: ${formattedAmount}`;
    }

    async confirm() {
        const amount = this.pos.parseCurrency(this.state.amount);
        const formattedAmount = this.pos.formatCurrency(amount);
        if (!amount) {
            this.notification.add(_t("Cash in/out of %s is ignored.", formattedAmount));
            return this.props.close();
        }

        const type = this.state.type;
        const reason = this.state.reason.trim();

        await this.pos.data.call(
            "pos.session",
            "try_cash_in_out",
            this._prepareTryCashInOutPayload(type, amount, reason, this.partnerId),
            this._getCashInOutExtraParams(),
            true
        );
        await this.pos.logEmployeeMessage(this.getMessage(formattedAmount), "CASH_DRAWER_ACTION");
        const order = this.pos.models["pos.order"].create({
            session_id: this.pos.session,
            company_id: this.pos.company,
            config_id: this.pos.config,
            user_id: this.pos.user,
            ticket_code: "",
            tracking_number: "",
            sequence_number: 0,
            pos_reference: "",
            state: "cancel", // transient receipt-only order, must never reach IndexedDB
        });
        await this.pos.ticketPrinter.printCashMoveReceipt({
            ...this.getMoveReceiptProps(formattedAmount),
            order,
        });
        this.pos.models["pos.order"].delete(order);
        this.props.close();
        this.notification.add(
            _t("Successfully made a cash %s of %s.", type, formattedAmount),
            3000
        );
    }
    getMoveReceiptProps(formattedAmount) {
        return {
            reason: this.state.reason.trim(),
            translatedType: _t(this.state.type),
            formattedAmount,
        };
    }
    onClickButton(type) {
        this.state.type = type;
        this.inputRef?.()?.focus();
    }
    format(value) {
        return this.pos.isValidFloat(value)
            ? this.pos.formatCurrency(this.pos.parseCurrency(value))
            : "";
    }
    _prepareTryCashInOutPayload(type, amount, reason, partnerId) {
        return [[this.pos.session.id], type, amount, reason, partnerId];
    }
    _getCashInOutExtraParams() {
        return {};
    }
    isValidAmount(value) {
        return this.pos.isValidFloat(value) && this.pos.parseCurrency(value) >= 0;
    }
    isValidCashMove() {
        return this.isValidAmount(this.state.amount) && this.state.reason.trim() !== "";
    }
    async openDetails() {
        this.dialog.add(CashMoveListPopup, {
            cashMoves: this.state.cashMoves.map((m) => ({
                ...m,
                date: DateTime.fromSQL(m.date, { zone: "UTC" }).setZone("local"),
            })),
            partnerId: this.partnerId,
            onDelete: (id) => {
                this.state.cashMoves = this.state.cashMoves.filter((cm) => cm.id !== id);
            },
        });
    }
    async openNumpadDialog() {
        if (!this.ui.isSmall()) {
            return;
        }

        const result = await makeAwaitable(this.dialog, NumberPopup, {
            title: _t("Amount"),
            startingValue: this.state.amount,
        });

        if (result) {
            this.state.amount = result;
        }
    }
    handleAmountBlur() {
        this.state.amount = this.pos.formatCurrency(
            this.pos.parseCurrency(this.state.amount),
            this.pos.config.currency_id.id,
            { noSymbol: true }
        );
    }
}
