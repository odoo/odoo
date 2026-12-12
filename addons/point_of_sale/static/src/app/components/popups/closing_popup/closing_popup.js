import { Dialog } from "@web/core/dialog/dialog";
import { SaleDetailsButton } from "@point_of_sale/app/components/navbar/sale_details_button/sale_details_button";
import { ConfirmationDialog, AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { MoneyDetailsPopup } from "@point_of_sale/app/components/popups/money_details_popup/money_details_popup";
import { useService } from "@web/core/utils/hooks";
import { Component, proxy, useProps, t } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { useAsyncLockedMethod } from "@point_of_sale/app/hooks/hooks";
import { ask, makeAwaitable } from "@point_of_sale/app/utils/make_awaitable_dialog";
import { PaymentMethodBreakdown } from "@point_of_sale/app/components/payment_method_breakdown/payment_method_breakdown";
import { CashInput } from "@point_of_sale/app/components/inputs/input/cash_input/cash_input";

const { DateTime } = luxon;

export class ClosePosPopup extends Component {
    static components = { SaleDetailsButton, Dialog, PaymentMethodBreakdown, CashInput };
    static template = "point_of_sale.ClosePosPopup";
    props = useProps({
        orders_details: t.object(),
        opening_notes: t.string(),
        default_cash_details: t.object(),
        non_cash_payment_methods: t.array(t.object()),
        is_manager: t.boolean(),
        amount_authorized_diff: t.or([t.number(), t.literal(null)]),
        close: t.function(),
    });

    setup() {
        this.pos = usePos();
        this.report = useService("report");
        this.dialog = useService("dialog");
        this.ui = this.pos.ui;
        this.state = proxy(this.getInitialState());
        this.confirm = useAsyncLockedMethod(this.confirm.bind(this));
    }
    get cashMoveData() {
        const { total, moves } = this.props.default_cash_details.moves.reduce(
            (acc, move, i) => {
                acc.total += move.amount;
                acc.moves.push({
                    id: i,
                    name: move.name,
                    amount: move.amount,
                });
                return acc;
            },
            { total: 0, moves: [] }
        );
        return { total, moves };
    }
    get orderForNextDays() {
        const today = DateTime.now();
        return this.pos.models["pos.order"].filter(
            (o) => o.lines.length > 0 && o.preset_time > today && o.state === "draft"
        ).length;
    }
    get paymentMethods() {
        const paymentMethods = [...this.props.non_cash_payment_methods].sort(
            (a, b) => a.editable - b.editable // Move editable payment methods to the end
        );
        const cashDetails = this.props.default_cash_details;
        if (!Object.keys(cashDetails).length) {
            return paymentMethods;
        }

        // To ensure the cash payment info is always on the left side of the bottom row
        if (paymentMethods.length % 2 === 0 || this.ui.isSmall()) {
            paymentMethods.push(cashDetails);
        } else {
            paymentMethods.splice(-1, 0, cashDetails);
        }
        return paymentMethods;
    }
    get cashTransactionSummary() {
        const paymentAmount = this.props.default_cash_details.payment_amount;
        const { total: statementAmount, moves } = this.cashMoveData;
        const transactionList = [
            {
                // Payments should be last in the list, and it
                // will be replaced with per employee payments in pos_hr
                id: 1,
                name: _t("Payments"),
                amount: paymentAmount,
            },
        ];
        if (statementAmount) {
            transactionList.unshift({
                id: 0,
                name: _t("Cash in/out"),
                amount: statementAmount,
                subTransactions: moves,
            });
        }
        return {
            total: statementAmount + paymentAmount,
            list: transactionList,
        };
    }
    async cashMove() {
        await this.pos.cashMove();
        this.dialog.closeAll();
        this.pos.closeSession();
    }
    getInitialState() {
        const initialState = {
            opening_notes: this.props.opening_notes,
            closing_notes: "",
            payments: {},
        };
        if (this.pos.config.cash_control) {
            const defaultCash = this.props.default_cash_details;
            initialState.payments[defaultCash.id] = {
                counted: this.pos.formatCurrency(
                    defaultCash.amount,
                    this.pos.config.currency_id.id,
                    {
                        noSymbol: true,
                    }
                ),
            };
        }
        this.props.non_cash_payment_methods.forEach((pm) => {
            initialState.payments[pm.id] = {
                counted: this.pos.formatCurrency(pm.amount || 0, this.pos.config.currency_id.id, {
                    noSymbol: true,
                }),
            };
        });
        return initialState;
    }
    async confirm() {
        if (!this.pos.config.cash_control || this.pos.currency.isZero(this.getMaxDifference())) {
            await this.closeSession();
            return;
        }
        if (this.hasUserAuthority()) {
            const response = await ask(this.dialog, {
                title: _t("Payments Difference"),
                body: _t(
                    "The money counted doesn't match what we expected. Want to log the difference for the books?"
                ),
                confirmLabel: _t("Proceed Anyway"),
                cancelLabel: _t("Discard"),
            });
            if (response) {
                return this.closeSession();
            }
            return;
        }
        this.dialog.add(ConfirmationDialog, {
            title: _t("Payments Difference"),
            body: _t(
                "The maximum difference allowed is %s.\nPlease contact your manager to accept the closing difference.",
                this.pos.formatCurrency(this.props.amount_authorized_diff)
            ),
        });
    }
    async cancel() {
        if (this.canCancel()) {
            this.props.close();
        }
    }
    canConfirm() {
        return Object.values(this.state.payments)
            .map((v) => v.counted)
            .every(this.pos.isValidFloat);
    }
    async openDetailsPopup() {
        const action = _t("Cash control - closing");
        await this.pos.openCashbox(action);
        this.dialog.add(MoneyDetailsPopup, {
            moneyDetails: this.moneyDetails,
            action: action,
            getPayload: (payload) => {
                const { total, moneyDetailsNotes, moneyDetails } = payload;
                this.state.payments[this.props.default_cash_details.id].counted =
                    this.pos.formatCurrency(total, this.pos.config.currency_id.id, {
                        noSymbol: true,
                    });
                if (moneyDetailsNotes) {
                    this.state.closing_notes = moneyDetailsNotes;
                }
                this.moneyDetails = moneyDetails;
            },
            context: "Closing",
        });
    }
    async downloadSalesReport() {
        return this.report.doAction("point_of_sale.sale_details_report", [this.pos.session.id]);
    }
    setManualCashInput(amount) {
        if (this.pos.isValidFloat(amount) && this.moneyDetails) {
            this.state.closing_notes = "";
            this.moneyDetails = null;
        }
    }
    handleCashCountBlur() {
        const counted = this.state.payments[this.props.default_cash_details.id].counted;
        this.setManualCashInput(counted);
        const parsed = this.pos.parseCurrency(counted);
        const currency = this.pos.formatCurrency(parsed, this.pos.config.currency_id.id, {
            noSymbol: true,
        });
        this.state.payments[this.props.default_cash_details.id].counted = currency;
    }
    handlePaymentCountBlur(paymentId) {
        const counted = this.state.payments[paymentId].counted;
        if (!this.pos.isValidFloat(counted)) {
            return;
        }
        const parsed = this.pos.parseCurrency(counted);
        this.state.payments[paymentId].counted = this.pos.formatCurrency(
            parsed,
            this.pos.config.currency_id.id,
            {
                noSymbol: true,
            }
        );
    }
    getDifference(paymentId) {
        const counted = this.state.payments[paymentId].counted;
        if (!this.pos.isValidFloat(counted)) {
            return NaN;
        }
        const expectedAmount =
            paymentId === this.props.default_cash_details?.id
                ? this.props.default_cash_details.amount
                : this.props.non_cash_payment_methods.find((pm) => pm.id === paymentId).amount;

        return this.pos.parseCurrency(counted) - expectedAmount;
    }

    parseValidCounted(counted) {
        return this.pos.isValidFloat(counted) ? this.pos.parseCurrency(counted) : 0;
    }

    getMaxDifference() {
        return Math.max(
            ...Object.keys(this.state.payments).map((id) =>
                Math.abs(this.getDifference(parseInt(id)))
            )
        );
    }
    hasUserAuthority() {
        return this.props.is_manager || this.allowedDifference();
    }
    allowedDifference() {
        return (
            this.props.amount_authorized_diff == null ||
            this.getMaxDifference() <= this.props.amount_authorized_diff
        );
    }
    canCancel() {
        return true;
    }
    async closeSession() {
        this.pos.accessRight.resetCashier();
        // If there are orders in the db left unsynced, we try to sync.
        const syncSuccess = await this.pos.pushOrdersWithClosingPopup();
        if (!syncSuccess) {
            return;
        }

        try {
            const context = {
                device_identifier: this.pos.device.identifier,
            };
            const amountByPaymentMethod = Object.entries(this.state.payments).reduce(
                (acc, [id, { counted }]) => {
                    acc[id] = this.pos.parseCurrency(counted);
                    return acc;
                },
                {}
            );
<<<<<<< d1bacda8be7d3eff121bff6d429fadc6f78366e6
            const response = await this.pos.data.call(
                "pos.session",
                "close_session_from_ui",
                [
                    this.pos.session.id,
                    amountByPaymentMethod,
                    this.state.opening_notes,
                    this.state.closing_notes,
                ],
                { context }
            );
||||||| c136c5a7bb737bf033146bc89a7639a723040ba9
            const response = await this.pos.data.call(
                "pos.session",
                "close_session_from_ui",
                [this.pos.session.id, amountByPaymentMethod],
                { context }
            );
=======
            let response;
            this.ui.block();
            try {
                response = await this.pos.data.call(
                    "pos.session",
                    "close_session_from_ui",
                    [this.pos.session.id, amountByPaymentMethod],
                    { context }
                );
            } finally {
                this.ui.unblock();
            }
>>>>>>> 19d8a9717d5931d96527b9a93503217328b1dc3d
            if (!response.status) {
                return this.handleClosingError(response);
            }

            this.pos.session.state = "closed";
            try {
                await this.pos.ticketPrinter.printSaleDetailsReceipt({ download: true });
            } finally {
                this.pos.router.close();
            }
        } finally {
            localStorage.removeItem(`pos.session.${odoo.pos_config_id}`);
        }
    }
    async handleClosingError(response) {
        if (response.type === "session_already_closed") {
            return await makeAwaitable(
                this.dialog,
                AlertDialog,
                {
                    title: _t("Session Already Closed"),
                    body: response.message,
                },
                {
                    onClose: () => {
                        window.location.reload();
                    },
                }
            );
        } else if (response.type === "draft_orders") {
            return await makeAwaitable(this.dialog, ConfirmationDialog, {
                title: response.title || "Oh snap !",
                body: response.message,
                confirmLabel: _t("Review Orders"),
                cancelLabel: _t("Cancel Orders"),
                confirm: () => {
                    if (!response.redirect) {
                        this.props.close();
                        this.pos.navigate("TicketScreen");
                    }
                },
                cancel: async () => {
                    if (!response.redirect) {
                        const now = DateTime.now();
                        const ordersDraft = this.pos.models["pos.order"].filter(
                            (o) => !o.finalized && !(o.preset_time && o.preset_time > now)
                        );
                        await this.pos.deleteOrders(ordersDraft, response.open_order_ids);
                        this.closeSession();
                    }
                },
                dismiss: async () => {},
            });
        }
    }
}
